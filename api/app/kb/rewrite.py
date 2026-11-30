"""KB question rewrite: multi-turn coreference completion + synonym expansion.

Public entry point:

    rewrite(question, history) -> RewriteResult

The result carries standalone_question and keywords.  The model gateway
(S5-GW) is called through an injectable gateway object so the module can run
against a stub; the prompt template lives in prompts/kb_rewrite/v1.md and is
versioned by its first line (prompt_version: kb.rewrite.v1).

Failure policy (acceptance criterion 1): a gateway timeout (default 800 ms,
overridable with the REWRITE_TIMEOUT_MS environment variable) or a payload
that fails JSON Schema validation makes the module fall back to the original
question with an empty keyword list and a fallback_reason.  Fallback never
raises.
"""
from __future__ import annotations

import contextvars
import logging
import json
import os
import queue
import re
import threading
import time
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Dict, Iterable, List, Mapping, Optional, Sequence, Union

import yaml

from .schema import SchemaValidationError, validate_rewrite_output

# Default gateway deadline in milliseconds.
DEFAULT_TIMEOUT_MS = 800

# Maximum number of recent dialogue rounds fed to the prompt.
RECENT_ROUNDS = 3

# The schema caps the keyword list at 6; the contract keeps it as given.
CONTRACT_MAX_KEYWORDS = 6

_PROMPT_VERSION_RE = re.compile(r"^\s*prompt_version:\s*(\S+)\s*$", re.MULTILINE)

REPO_ROOT = Path(__file__).resolve().parents[3]
DEFAULT_PROMPT_PATH = REPO_ROOT / "prompts" / "kb_rewrite" / "v1.md"
DEFAULT_SYNONYMS_PATH = Path(__file__).resolve().parent / "synonyms.yaml"

# Fallback is a product requirement (the user still gets an answer), but a
# silent fallback would hide a broken gateway, so every fallback is also counted
# and logged at WARNING level for operations.
_LOGGER = logging.getLogger("kb.rewrite")
_FALLBACK_COUNTS = contextvars.ContextVar("kb_rewrite_fallback_counts")
FALLBACK_TIMEOUT = "timeout"
FALLBACK_SCHEMA = "schema_invalid"
FALLBACK_GATEWAY = "gateway_error"


class RewriteError(Exception):
    """Base error for the rewrite module."""


class GatewayTimeout(RewriteError):
    """The model gateway did not answer within the deadline."""


class GatewayError(RewriteError):
    """The model gateway failed for a non-timeout reason."""


@dataclass(frozen=True)
class Turn:
    """One dialogue message."""

    role: str
    text: str


@dataclass
class RewriteResult:
    """Outcome of a rewrite call."""

    standalone_question: str
    keywords: List[str]
    no_change: bool
    fallback_reason: Optional[str]
    latency_ms: int
    prompt_version: str

    def as_dict(self) -> Dict[str, Any]:
        return {
            "standalone_question": self.standalone_question,
            "keywords": list(self.keywords),
            "no_change": self.no_change,
            "fallback_reason": self.fallback_reason,
            "latency_ms": self.latency_ms,
            "prompt_version": self.prompt_version,
        }

    def log_record(self, ts: str) -> Dict[str, Any]:
        """L0 review-queue record.  Never contains the raw dialogue history."""
        return {
            "ts": ts,
            "level": "L0",
            "not_for_display": True,
            "prompt_version": self.prompt_version,
            "standalone_question": self.standalone_question,
            "keywords": list(self.keywords),
            "fallback_reason": self.fallback_reason,
            "latency_ms": self.latency_ms,
        }


def load_prompt_version(path: Union[str, Path] = DEFAULT_PROMPT_PATH) -> str:
    """Read prompt_version from the first matching line of the template."""
    text = Path(path).read_text(encoding="utf-8")
    match = _PROMPT_VERSION_RE.search(text)
    if not match:
        raise RewriteError("提示词模板缺少 prompt_version 行: " + str(path))
    return match.group(1)


def load_synonyms(path: Union[str, Path] = DEFAULT_SYNONYMS_PATH) -> Dict[str, List[str]]:
    """Load the synonym table as term -> [same-level synonyms]."""
    raw = yaml.safe_load(Path(path).read_text(encoding="utf-8")) or {}
    groups = raw.get("groups") or []
    mapping: Dict[str, List[str]] = {}
    for group in groups:
        terms = [str(t) for t in (group.get("terms") or [])]
        for term in terms:
            mapping[term] = [other for other in terms if other != term]
    return mapping


def contract_keywords(keywords: Iterable[str]) -> List[str]:
    """Keywords as the delivery contract carries them: at most 6, as given.

    This is the array-level rule the gateway answer is validated against (the
    schema caps keywords at 6).  It touches no model and no synonym table, so
    the two parts of the typed answer kept by the contract - the standalone
    question and these keywords - are exactly what a rewrite stores; the frozen
    record under tests/fixtures/rewrite/expected/ holds that pair plus the
    expanded list the retrievers are allowed to use.
    """
    out: List[str] = []
    for keyword in keywords:
        if keyword not in out:
            out.append(keyword)
    return out[:CONTRACT_MAX_KEYWORDS]


def expand_keywords(
    keywords: Iterable[str], synonyms: Mapping[str, Sequence[str]], limit: int = 8
) -> List[str]:
    """Append same-level synonyms for every keyword, de-duplicated, capped at limit."""
    expanded: List[str] = []
    for keyword in keywords:
        if keyword not in expanded:
            expanded.append(keyword)
        for synonym in synonyms.get(keyword, []):
            if synonym not in expanded:
                expanded.append(synonym)
    return expanded[:limit]


def normalize_history(history: Union[None, Iterable[Any], Mapping[str, str]]) -> List[Turn]:
    """Accept None, a list of dicts/Turn/strings, or a single message."""
    if history is None:
        return []
    if isinstance(history, Mapping):
        history = [history]
    if isinstance(history, (str, Turn)):
        history = [history]
    turns: List[Turn] = []
    for item in history:
        if isinstance(item, Turn):
            turns.append(item)
        elif isinstance(item, Mapping):
            turns.append(Turn(str(item.get("role", "user")), str(item.get("text", ""))))
        else:
            turns.append(Turn("user", str(item)))
    return turns


def select_recent_rounds(history: Iterable[Any], rounds: int = RECENT_ROUNDS) -> List[List[Turn]]:
    """Group the dialogue into rounds and keep the most recent rounds of them."""
    turns = normalize_history(history)
    grouped: List[List[Turn]] = []
    current: List[Turn] = []
    for turn in turns:
        if turn.role == "user" and current:
            grouped.append(current)
            current = []
        current.append(turn)
    if current:
        grouped.append(current)
    if rounds <= 0:
        return grouped
    return grouped[-rounds:]


def format_history(rounds: Sequence[Sequence[Turn]]) -> str:
    if not rounds:
        return "（无历史对话）"
    lines: List[str] = []
    for index, round_turns in enumerate(rounds, start=1):
        lines.append("第 " + str(index) + " 轮")
        for turn in round_turns:
            lines.append(turn.role + "：" + turn.text)
    return "\n".join(lines)


def render_prompt(
    template: str,
    question: str,
    history: Iterable[Any],
    synonyms: Mapping[str, Sequence[str]],
) -> str:
    history_text = format_history(select_recent_rounds(history))
    synonym_text = "、".join(sorted(synonyms.keys()))
    return (
        template.replace("{question}", question)
        .replace("{history}", history_text)
        .replace("{synonyms}", synonym_text)
    )


def _elapsed_ms(start: float) -> int:
    """Elapsed milliseconds, clamped at zero for clock coarsening."""
    return max(0, int((time.monotonic() - start) * 1000))


# A gateway call must never block the request path, but an upstream that never
# answers cannot be abandoned for free: the worker inside the gateway keeps that
# call's prompt alive until it returns.
#
# Each call therefore owns everything it needs: one worker thread created for it,
# its own deadline, its own result box, its own JobState record and its own lock.
# There is no process-wide semaphore and no process-wide counter, so one job can
# neither starve another nor book another job's timeout.  What still bounds the
# cost is the pool: while WORKER_COUNT calls are stuck, new calls are refused at
# once and fall back, instead of queueing behind an upstream that stopped answering.
WORKER_COUNT = 8

_REAPER = threading.Lock()
_LIVE = 0


class JobState:
    """One gateway call.  Owned by exactly one caller thread and one worker."""

    __slots__ = (
        "prompt", "timeout_ms", "gateway", "result", "error", "event",
        "lock", "state", "abandoned_ms", "counted", "retired", "reserved",
    )

    def __init__(self, prompt: str, timeout_ms: int, gateway: Any) -> None:
        self.prompt = prompt
        self.timeout_ms = timeout_ms
        self.gateway = gateway
        # The worker writes result/error, then sets event; the caller reads them
        # only after event is set, so neither can be seen half-written.
        self.event = threading.Event()
        self.result: Optional[str] = None
        self.error: Optional[BaseException] = None
        # Guards the four bookkeeping fields of THIS job, and nothing else.
        self.lock = threading.Lock()
        self.state = "queued"
        self.abandoned_ms: Optional[int] = None
        self.counted = False
        self.retired = False
        # Set under the pool lock when this job takes its capacity unit.
        self.reserved = False

    def snapshot(self) -> Dict[str, Any]:
        with self.lock:
            return {
                "state": self.state,
                "abandoned_ms": self.abandoned_ms,
                "counted": self.counted,
                "timeout_ms": self.timeout_ms,
                "finished": self.event.is_set(),
            }


def _run_job(job: JobState) -> None:
    """Worker side: answer this job, then give its capacity back."""
    global _LIVE
    try:
        with job.lock:
            skip = job.state == "abandoned"
            if not skip:
                job.state = "running"
        if not skip:
            try:
                job.result = job.gateway.complete(job.prompt, timeout_ms=job.timeout_ms)
            except BaseException as exc:  # re-raised on the caller's thread
                job.error = exc
    finally:
        with job.lock:
            if job.state in ("queued", "running"):
                job.state = "finished"
            # Only a job that booked a unit may retire one, and only once: the
            # flag is read and cleared under the job's own lock, so the same unit
            # can never be booked twice.
            retire = job.reserved and not job.retired
            job.retired = True
        job.event.set()
        # Capacity is returned only now: a stuck call counts as busy until it ends.
        if retire:
            with _REAPER:
                _LIVE -= 1


def prune_hung() -> int:
    """Live capacity, i.e. workers still inside a gateway call (metrics/tests)."""
    with _REAPER:
        return _LIVE


def abandoned() -> int:
    """Alias kept for callers that read the abandoned count."""
    return prune_hung()


def call_with_deadline(gateway: Any, prompt: str, timeout_ms: int) -> str:
    """Run one gateway call on its own worker, under its own deadline.

    The gateway gets its own timeout_ms as a courtesy, but this local wait is what
    enforces the deadline: the call cannot block the request path, whatever the
    gateway does.  When every worker is busy the call is refused at once, before
    any capacity is taken.  Deadline, result box and abandoned mark all belong to
    this job alone.
    """
    global _LIVE
    with _REAPER:
        if _LIVE >= WORKER_COUNT:
            raise GatewayTimeout("all " + str(WORKER_COUNT) + " gateway workers are busy")
        job = JobState(prompt, timeout_ms, gateway)
        # The reservation is booked against this job at the same instant it is
        # taken, under the pool lock, so a refused call books nothing and no
        # other call can ever retire this unit.
        job.reserved = True
        _LIVE += 1
    threading.Thread(target=_run_job, args=(job,), name="kb-rewrite-gw", daemon=True).start()
    finished = job.event.wait(timeout_ms / 1000.0)
    if not finished:
        with job.lock:
            # The worker may have finished in the same instant; only a job still
            # unfinished here is booked abandoned, once, by its own caller.
            if not job.event.is_set():
                job.state = "abandoned"
                job.counted = True
                job.abandoned_ms = timeout_ms
        finished = job.event.is_set()
    if not finished:
        raise GatewayTimeout("gateway exceeded " + str(timeout_ms) + " ms")
    if job.error is not None:
        raise job.error
    return job.result or ""

def in_flight() -> int:
    """Gateway calls currently live: one worker per call (metrics and tests)."""
    with _REAPER:
        return _LIVE


def fallback_counts() -> Dict[str, int]:
    """Snapshot of fallback reasons observed in this context (for metrics)."""
    return dict(_FALLBACK_COUNTS.get({}))


def _note_fallback(reason: str) -> None:
    # contextvars keeps the counter per request instead of a shared global,
    # so concurrent requests cannot race on it.
    counts = dict(_FALLBACK_COUNTS.get({}))
    counts[reason] = counts.get(reason, 0) + 1
    _FALLBACK_COUNTS.set(counts)
    _LOGGER.warning("kb rewrite fell back to the original question: %s", reason)


def _fallback(
    question: str, reason: str, latency_ms: int, prompt_version: str
) -> RewriteResult:
    _note_fallback(reason)
    return RewriteResult(
        standalone_question=question,
        keywords=[],
        no_change=False,
        fallback_reason=reason,
        latency_ms=latency_ms,
        prompt_version=prompt_version,
    )


def resolve_timeout_ms(timeout_ms: Optional[int] = None) -> int:
    if timeout_ms is not None:
        return int(timeout_ms)
    env = os.environ.get("REWRITE_TIMEOUT_MS")
    if env:
        return int(env)
    return DEFAULT_TIMEOUT_MS


def rewrite(
    question: str,
    history: Union[None, Iterable[Any], Mapping[str, str]] = None,
    *,
    gateway: Any,
    prompt_path: Union[str, Path, None] = None,
    synonyms_path: Union[str, Path, None] = None,
    timeout_ms: Optional[int] = None,
    expand_synonyms: bool = True,
) -> RewriteResult:
    """Rewrite question using the last 3 dialogue rounds.

    gateway must expose complete(prompt, *, timeout_ms) -> str and return the
    raw model text.  The module never touches any visibility scope: the
    rewritten text is only a retrieval query.
    """
    prompt_file = Path(prompt_path) if prompt_path else DEFAULT_PROMPT_PATH
    prompt_version = load_prompt_version(prompt_file)
    deadline = resolve_timeout_ms(timeout_ms)
    synonyms = load_synonyms(synonyms_path) if synonyms_path else load_synonyms(DEFAULT_SYNONYMS_PATH)

    template = prompt_file.read_text(encoding="utf-8")
    prompt = render_prompt(template, question, history, synonyms)

    started = time.monotonic()
    try:
        raw = call_with_deadline(gateway, prompt, deadline)
    except GatewayTimeout:
        return _fallback(question, FALLBACK_TIMEOUT, _elapsed_ms(started), prompt_version)
    except TimeoutError:
        # A gateway stub or a real HTTP client raises the built-in TimeoutError;
        # both mean the deadline was exceeded.
        return _fallback(question, FALLBACK_TIMEOUT, _elapsed_ms(started), prompt_version)
    except RewriteError:
        return _fallback(question, FALLBACK_GATEWAY, _elapsed_ms(started), prompt_version)
    except Exception:
        return _fallback(question, FALLBACK_GATEWAY, _elapsed_ms(started), prompt_version)

    # Measured elapsed time is clamped at zero so a coarsened monotonic clock
    # can never produce a negative latency in a log record.
    latency_ms = max(0, _elapsed_ms(started))
    if latency_ms > deadline:
        return _fallback(question, FALLBACK_TIMEOUT, latency_ms, prompt_version)

    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return _fallback(question, FALLBACK_SCHEMA, latency_ms, prompt_version)

    try:
        output = validate_rewrite_output(payload)
    except SchemaValidationError:
        return _fallback(question, FALLBACK_SCHEMA, latency_ms, prompt_version)

    keywords = expand_keywords(output.keywords, synonyms) if expand_synonyms else list(output.keywords)
    return RewriteResult(
        standalone_question=output.standalone_question,
        keywords=keywords,
        no_change=(output.standalone_question == question),
        fallback_reason=None,
        latency_ms=latency_ms,
        prompt_version=prompt_version,
    )


# The review-queue path is configuration, not user input, but a path that
# escapes the configured root would let a caller turn logging into an arbitrary
# file write.  Every record is therefore confined to the root, resolved first so
# ".." and symlinks cannot walk out of it.
DEFAULT_LOG_ROOT = REPO_ROOT / "runtime"
_LOG_LOCK = threading.Lock()


class RewriteLogger:
    """Append L0 review-queue records as JSONL, confined to a configured root.

    Never stores the raw history: only the rewritten query, the keywords and the
    prompt version reach the queue, and the queue is the local review file.
    """

    def __init__(self, path: Union[str, Path], root: Union[str, Path, None] = None) -> None:
        self.root = Path(root or os.environ.get("REWRITE_LOG_ROOT") or DEFAULT_LOG_ROOT).resolve()
        resolved = Path(path).resolve()
        if resolved != self.root and self.root not in resolved.parents:
            raise ValueError("rewrite log path escapes its configured root")
        self.path = resolved

    def record(self, result: RewriteResult, ts: str) -> Dict[str, Any]:
        payload = result.log_record(ts)
        line = json.dumps(payload, ensure_ascii=False) + "\n"
        with _LOG_LOCK:  # one append per record, never an interleaved line
            self.path.parent.mkdir(parents=True, exist_ok=True)
            with self.path.open("a", encoding="utf-8") as handle:
                handle.write(line)
        return payload