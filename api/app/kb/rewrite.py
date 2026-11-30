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
# call's prompt alive.  The pool is therefore fixed:
#
#  * WORKER_COUNT long-lived worker threads are started once and reused, so a
#    call never creates a thread and a burst costs no thread churn;
#  * _INFLIGHT holds one permit per worker.  The caller takes it, the worker
#    gives it back only when the gateway really returns, so the number of busy
#    workers is exactly the number of held permits.  When every permit is held
#    by a call that already missed its deadline, new calls are refused and fall
#    back instead of piling up behind an upstream that has stopped answering.
WORKER_COUNT = 8
MAX_INFLIGHT = WORKER_COUNT

# Busy workers still inside the gateway after their caller gave up.
GRAVEYARD_LIMIT = WORKER_COUNT

# Under load a caller may briefly wait for a free worker, but only within a small
# fixed slice so the wait can never eat the whole deadline.
SLOT_WAIT_MS = 50

_INFLIGHT = threading.BoundedSemaphore(WORKER_COUNT)
_JOBS: "queue.Queue" = queue.Queue()
_LOCK = threading.Lock()
_STUCK = 0
_POOL_STARTED = False


class _Job:
    """One gateway call handed to a pool worker."""

    __slots__ = ("gateway", "prompt", "timeout_ms", "box", "done", "abandoned", "counted")

    def __init__(self, gateway: Any, prompt: str, timeout_ms: int) -> None:
        self.gateway = gateway
        self.prompt = prompt
        self.timeout_ms = timeout_ms
        # The worker only ever writes this box and the caller only reads it once
        # done is set, so no field can be observed half-written.
        self.box: "queue.Queue" = queue.Queue(maxsize=1)
        self.done = threading.Event()
        self.abandoned = False
        self.counted = False


def _worker_loop() -> None:
    """Long-lived worker: serve one job at a time until the pool is torn down."""
    global _STUCK
    while True:
        job = _JOBS.get()
        if job is None:  # shutdown sentinel
            return
        with _LOCK:
            # The caller already gave up while this job sat in the queue: running
            # it would burn a gateway call nobody waits for, so drop it here.
            skip = job.abandoned
        if not skip:
            try:
                job.box.put_nowait(
                    ("value", job.gateway.complete(job.prompt, timeout_ms=job.timeout_ms))
                )
            except BaseException as exc:  # re-raised on the caller thread
                job.box.put_nowait(("error", exc))
        # The worker gives the permit back, not the caller, and only now: a hung
        # call keeps its worker counted as busy for as long as it is stuck.
        with _LOCK:
            if job.counted and job.abandoned:
                _STUCK = max(0, _STUCK - 1)
        _INFLIGHT.release()
        job.done.set()


def _ensure_pool() -> None:
    """Start the fixed pool exactly once for the process."""
    global _POOL_STARTED
    with _LOCK:
        if _POOL_STARTED:
            return
        for _ in range(WORKER_COUNT):
            threading.Thread(target=_worker_loop, name="kb-rewrite-gw", daemon=True).start()
        _POOL_STARTED = True


def prune_hung() -> int:
    """Busy workers whose caller already gave up (for metrics and tests)."""
    with _LOCK:
        return _STUCK


def abandoned() -> int:
    """Alias kept for callers that read the abandoned count."""
    return prune_hung()


def call_with_deadline(gateway: Any, prompt: str, timeout_ms: int) -> str:
    """Run the gateway call on a pooled worker and wait with a deadline.

    The gateway is given its own timeout_ms as a courtesy, but this local wait is
    what actually enforces the deadline: the call cannot block the request path,
    whatever the gateway does.  A caller at most waits SLOT_WAIT_MS for a free
    worker and then refuses, so load causes a bounded delay rather than dropping
    every call the moment the pool is busy.  If every worker is stuck in the
    gateway the call is refused immediately and falls back.
    """
    global _STUCK
    _ensure_pool()
    if not _INFLIGHT.acquire(timeout=min(timeout_ms, SLOT_WAIT_MS) / 1000.0):
        raise GatewayTimeout("gateway workers are all stuck in the gateway")
    job = _Job(gateway, prompt, timeout_ms)
    _JOBS.put(job)
    deadline = time.monotonic() + timeout_ms / 1000.0
    finished = job.done.wait(max(0.0, deadline - time.monotonic()))
    if not finished:
        # Mark the call abandoned unless its result arrived in the same instant,
        # so the worker either decrements the count or this call uses the result.
        with _LOCK:
            if job.done.is_set():
                finished = True
            else:
                job.abandoned = True
                job.counted = True
                _STUCK += 1
    if not finished:
        raise GatewayTimeout("gateway exceeded " + str(timeout_ms) + " ms")
    kind, payload = job.box.get_nowait()
    if kind == "error":
        raise payload
    return payload

def in_flight() -> int:
    """Number of gateway workers currently busy (for metrics and tests)."""
    return WORKER_COUNT - _INFLIGHT._value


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