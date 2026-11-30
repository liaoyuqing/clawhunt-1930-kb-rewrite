"""Programmable stub for the S5-GW model gateway.

The real gateway is not available yet, so tests and the recall comparison run
against this stub.  It can be programmed with a latency, a canned response
queue, a responder callable, or an exception, which is what the fallback tests
need.
"""
from __future__ import annotations

import json
import time
from typing import Callable, Dict, List, Optional


class GatewayTimeout(TimeoutError):
    """Raised by the stub to simulate a gateway timeout.

    Subclasses the built-in TimeoutError so the rewrite module maps it to the
    timeout fallback regardless of which exception object is raised.
    """


class GatewayError(Exception):
    """Raised by the stub to simulate a non-timeout gateway failure."""


class GatewayStub:
    """Canned-response gateway stub."""

    def __init__(
        self,
        responses: Optional[List[str]] = None,
        responder: Optional[Callable[[str, int], str]] = None,
        latency_ms: int = 0,
        raise_timeout: bool = False,
        raise_error: bool = False,
    ) -> None:
        self._responses: List[str] = list(responses or [])
        self._responder = responder
        self.latency_ms = latency_ms
        self.raise_timeout = raise_timeout
        self.raise_error = raise_error
        self.calls: List[Dict] = []

    def complete(self, prompt: str, *, timeout_ms: int) -> str:
        self.calls.append({"prompt": prompt, "timeout_ms": timeout_ms})
        if self.raise_timeout:
            raise GatewayTimeout("stub timeout")
        if self.raise_error:
            raise GatewayError("stub error")
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000.0)
        if self._responder is not None:
            return self._responder(prompt, timeout_ms)
        if not self._responses:
            raise GatewayError("stub has no canned response")
        return self._responses.pop(0)


def extract_current_question(prompt: str) -> Optional[str]:
    """Pull the current question out of the rendered prompt template."""
    marker = "## 当前问题"
    index = prompt.find(marker)
    if index < 0:
        return None
    tail = prompt[index + len(marker):].strip()
    if not tail:
        return None
    return tail.split("\n")[0].strip()


def extract_history(prompt: str) -> List[Dict]:
    """Rebuild the dialogue turns from the rendered prompt (stub only)."""
    marker = "## 最近 3 轮对话"
    start = prompt.find(marker)
    if start < 0:
        return []
    end = prompt.find("## 同义词表", start)
    block = prompt[start + len(marker): end if end > 0 else len(prompt)]
    turns: List[Dict] = []
    for line in block.splitlines():
        text = line.strip()
        for role in ("user", "assistant"):
            prefix = role + "："
            if text.startswith(prefix):
                turns.append({"role": role, "text": text[len(prefix):].strip()})
    return turns


class FixtureGateway:
    """Gateway stub that answers with the expected output of a sample.

    Used by the recall comparison: S5-GW is not available, so the stub returns
    the fixture's expected rewrite, exactly as a mock model would.
    """

    def __init__(
        self,
        expected_by_question: Dict[str, Dict],
        latency_ms: int = 0,
        missing: str = "schema_invalid",
    ) -> None:
        self._expected = expected_by_question
        self.latency_ms = latency_ms
        self.missing = missing
        self.calls: List[Dict] = []

    def complete(self, prompt: str, *, timeout_ms: int) -> str:
        self.calls.append({"prompt": prompt, "timeout_ms": timeout_ms})
        if self.latency_ms:
            time.sleep(self.latency_ms / 1000.0)
        question = extract_current_question(prompt)
        expected = self._expected.get(question or "")
        if expected is None:
            raise GatewayError("no fixture for question: " + repr(question))
        return json.dumps(expected, ensure_ascii=False)