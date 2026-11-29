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

import atexit
import concurrent.futures
import contextvars
import logging
import json
import os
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


# A worker thread cannot be killed from outside in Python, so the only sound
# defence against a gateway that hangs is to bound how many such threads may
# exist.  The pool fixes the thread count; the semaphore refuses new work while
# every worker is busy, so a hung gateway costs at most MAX_INFLIGHT threads and
# callers still get an immediate fallback instead of queueing behind it.
MAX_INFLIGHT = 8
_EXECUTOR = concurrent.futures.ThreadPoolExecutor(
    max_workers=MAX_INFLIGHT, thread_name_prefix="kb-rewrite-gw"
)
_INFLIGHT = threading.BoundedSemaphore(MAX_INFLIGHT)


def call_with_deadline(gateway: Any, prompt: str, timeout_ms: int) -> str:
    """Enforce the deadline locally, independent of the gateway's cooperation.

    The gateway call runs on a bounded worker pool and the caller waits at most
    timeout_ms for it, so a gateway that ignores its own deadline cannot block
    the request path.  When the pool is saturated the call is refused outright:
    threads are capped, the worker slot is only released when the gateway
    actually returns, and the caller falls back either way.
    """
    if not _INFLIGHT.acquire(blocking=False):
        raise GatewayTimeout("gateway call pool saturated")
    # The slot is released on the caller thread as soon as the call returns, so
    # the caller's own wait is always covered by the slot.  Only when the caller
    # gives up on a hung gateway does ownership move to the done callback, which
    # releases the slot when that worker really finishes.
    handed_off = False
    try:
        try:
            future = _EXECUTOR.submit(gateway.complete, prompt, timeout_ms=timeout_ms)
        except RuntimeError as exc:  # executor already shut down
            raise GatewayError("gateway executor unavailable") from exc
        try:
            return future.result(timeout=timeout_ms / 1000.0)
        except concurrent.futures.TimeoutError as exc:
            future.cancel()
            handed_off = True
            future.add_done_callback(lambda _: _INFLIGHT.release())
            raise GatewayTimeout("gateway exceeded " + str(timeout_ms) + " ms") from exc
    finally:
        if not handed_off:
            _INFLIGHT.release()


def shutdown_gateway_pool(wait: bool = False) -> None:
    """Release the worker pool at application shutdown.

    A long-running service should call this from its lifespan hook; it is also
    registered with atexit so a plain process exits without lingering threads.
    Calls made after shutdown fall back with 'gateway_error' instead of raising.
    """
    _EXECUTOR.shutdown(wait=wait)


atexit.register(shutdown_gateway_pool)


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


class RewriteLogger:
    """Append L0 review-queue records as JSONL.  Never stores the raw history."""

    def __init__(self, path: Union[str, Path]) -> None:
        self.path = Path(path)

    def record(self, result: RewriteResult, ts: str) -> Dict[str, Any]:
        payload = result.log_record(ts)
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(payload, ensure_ascii=False) + "\n")
        return payload