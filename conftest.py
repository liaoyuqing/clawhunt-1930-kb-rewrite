"""Make the repository root, the api package root and the tests folder
importable for the test suite."""
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
for candidate in (ROOT, ROOT / "api", ROOT / "tests"):
    if str(candidate) not in sys.path:
        sys.path.insert(0, str(candidate))
import time as _time

import pytest as _pytest


@_pytest.fixture(autouse=True)
def _wait_for_gateway_idle():
    """Start and end every test with no live gateway call.

    A call that missed its deadline keeps its worker until the worker really
    returns, so a hung gateway from one test can otherwise still hold capacity
    while the next test runs.  Waiting for the pool to drain at both ends keeps
    every test's measurement its own.
    """
    from app.kb import rewrite as _kb

    def _drain(timeout_s=10.0):
        deadline = _time.monotonic() + timeout_s
        while _time.monotonic() < deadline:
            if _kb.in_flight() == 0:
                return
            _time.sleep(0.02)

    _drain()
    yield
    _drain()
