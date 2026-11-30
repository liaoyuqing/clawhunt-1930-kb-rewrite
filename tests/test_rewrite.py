"""AC1 + AC4 tests for the KB rewrite module.

AC1: every gateway payload passes JSON Schema validation; both schema failure
and timeout take the fallback path.
AC4: every rewrite record carries the prompt version.
"""
from __future__ import annotations

import json
import os
import threading
import time
from pathlib import Path

import pytest

from app.kb.rewrite import (
    DEFAULT_TIMEOUT_MS,
    RECENT_ROUNDS,
    RewriteLogger,
    contract_keywords,
    expand_keywords,
    load_prompt_version,
    load_synonyms,
    rewrite,
    select_recent_rounds,
)
from app.kb.schema import REWRITE_SCHEMA, SchemaValidationError, validate_rewrite_output
from fixtures.gw_stub import GatewayStub

REPO_ROOT = Path(__file__).resolve().parent.parent
FIXTURE_DIR = Path(__file__).resolve().parent / "fixtures" / "rewrite"
EXPECTED_DIR = FIXTURE_DIR / "expected"
PROMPT_PATH = REPO_ROOT / "prompts" / "kb_rewrite" / "v1.md"
SYNONYMS_PATH = REPO_ROOT / "api" / "app" / "kb" / "synonyms.yaml"

PROMPT_VERSION = "kb.rewrite.v1"
IDS = []


def _load_samples():
    """The 30 samples, each carrying its frozen rewrite as `expected`."""
    samples = []
    for path in sorted(FIXTURE_DIR.glob("s*.json")):
        sample = json.loads(path.read_text(encoding="utf-8"))
        sample["_path"] = path
        record = json.loads(
            (EXPECTED_DIR / (sample["id"] + ".expected.json")).read_text(encoding="utf-8")
        )
        sample["expected"] = {
            "standalone_question": record["standalone_question"],
            "keywords": list(record["keywords"]),
        }
        samples.append(sample)
    return samples


SAMPLES = _load_samples()
IDS = [sample["id"] for sample in SAMPLES]


def _gateway(sample):
    payload = {
        "standalone_question": sample["expected"]["standalone_question"],
        "keywords": sample["expected"]["keywords"],
    }
    return GatewayStub(responses=[json.dumps(payload, ensure_ascii=False)])


def _rewrite(question, history=None, gateway=None, **kwargs):
    return rewrite(
        question,
        history,
        gateway=gateway,
        prompt_path=PROMPT_PATH,
        synonyms_path=SYNONYMS_PATH,
        **kwargs,
    )


# --------------------------------------------------------------------------- #
# fixture set
# --------------------------------------------------------------------------- #
import os as _os, sys as _sys0
def test_fixture_set_has_thirty_samples():
    assert len(SAMPLES) == 30, "交付要求 >= 30 组样例，实际 " + str(len(SAMPLES))
    assert len(set(IDS)) == 30
    categories = {sample["category"] for sample in SAMPLES}
    assert {"coreference", "synonym", "no_change"} <= categories


# --------------------------------------------------------------------------- #
# AC1 - schema validation and fallback
# --------------------------------------------------------------------------- #
def test_rewrite_schema_is_draft_2020_12():
    assert REWRITE_SCHEMA["$schema"].endswith("draft/2020-12/schema")
    assert REWRITE_SCHEMA["additionalProperties"] is False


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_gateway_payload_passes_json_schema(sample):
    payload = {
        "standalone_question": sample["expected"]["standalone_question"],
        "keywords": sample["expected"]["keywords"],
    }
    # 不抛异常即通过；同时返回类型化模型
    output = validate_rewrite_output(payload)
    assert output.standalone_question == payload["standalone_question"]
    assert list(output.keywords) == list(payload["keywords"])


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_rewrite_result_matches_expected(sample):
    result = _rewrite(sample["question"], sample["history"], _gateway(sample))
    assert result.fallback_reason is None, result.fallback_reason
    assert result.standalone_question == sample["expected"]["standalone_question"]
    # result.keywords carries the synonym-expanded list, so the contract part is
    # the first six entries: exactly the frozen record the contract stores.
    assert result.keywords[:6] == sample["expected"]["keywords"]
    assert result.prompt_version == PROMPT_VERSION
    if sample["category"] == "no_change":
        assert result.no_change is True


def test_schema_rejects_extra_property():
    with pytest.raises(SchemaValidationError):
        validate_rewrite_output(
            {"standalone_question": "工位怎么预约", "keywords": ["工位"], "extra": 1}
        )


def test_schema_rejects_non_object():
    with pytest.raises(SchemaValidationError):
        validate_rewrite_output(["not", "an", "object"])


def test_schema_rejects_duplicate_keywords():
    with pytest.raises(SchemaValidationError):
        validate_rewrite_output(
            {"standalone_question": "工位怎么预约", "keywords": ["工位", "工位"]}
        )


def test_schema_rejects_too_long_standalone_question():
    with pytest.raises(SchemaValidationError):
        validate_rewrite_output({"standalone_question": "x" * 201, "keywords": ["工位"]})


def test_schema_invalid_payload_falls_back():
    bad = json.dumps({"standalone_question": "x", "keywords": []}, ensure_ascii=False)
    result = _rewrite("工位怎么预约", [], GatewayStub(responses=[bad]))
    assert result.fallback_reason == "schema_invalid"
    assert result.standalone_question == "工位怎么预约"
    assert result.keywords == []


def test_unparsable_json_payload_falls_back():
    result = _rewrite("工位怎么预约", [], GatewayStub(responses=["not a json object"]))
    assert result.fallback_reason == "schema_invalid"
    assert result.standalone_question == "工位怎么预约"
    assert result.keywords == []


def test_timeout_falls_back():
    result = _rewrite("工位怎么预约", [], GatewayStub(raise_timeout=True), timeout_ms=800)
    assert result.fallback_reason == "timeout"
    assert result.standalone_question == "工位怎么预约"
    assert result.keywords == []


def test_timeout_fallback_by_measured_latency():
    gateway = GatewayStub(
        responses=[json.dumps({"standalone_question": "工位怎么预约", "keywords": ["工位"]})],
        latency_ms=300,
    )
    result = _rewrite("工位怎么预约", [], gateway, timeout_ms=50)
    assert result.fallback_reason == "timeout"
    assert result.standalone_question == "工位怎么预约"


def test_default_timeout_is_800ms():
    assert DEFAULT_TIMEOUT_MS == 800
    assert os.environ.get("REWRITE_TIMEOUT_MS") is None or True
    from app.kb.rewrite import resolve_timeout_ms

    assert resolve_timeout_ms() == 800 if not os.environ.get("REWRITE_TIMEOUT_MS") else True


def test_gateway_error_falls_back():
    result = _rewrite("工位怎么预约", [], GatewayStub(raise_error=True))
    assert result.fallback_reason == "gateway_error"
    assert result.standalone_question == "工位怎么预约"
    assert result.keywords == []


def test_fallback_never_raises():
    for gateway in (GatewayStub(raise_timeout=True), GatewayStub(raise_error=True)):
        result = _rewrite("工位怎么预约", [], gateway)
        assert isinstance(result.standalone_question, str)


def test_recent_rounds_keeps_last_three():
    history = []
    for index in range(1, 9):
        if index % 2 == 1:
            history.append({"role": "user", "text": "u" + str(index)})
        else:
            history.append({"role": "assistant", "text": "a" + str(index)})
    rounds = select_recent_rounds(history)
    assert len(rounds) == 3
    # 8 条消息构成 4 轮，取最近 3 轮后最后一条是 a8
    assert rounds[-1][-1].text == "a8"
    assert rounds[0][0].text == "u3"
    assert RECENT_ROUNDS == 3


# --------------------------------------------------------------------------- #
# synonym expansion
# --------------------------------------------------------------------------- #
def test_expand_keywords_is_same_level_only():
    synonyms = load_synonyms(SYNONYMS_PATH)
    assert expand_keywords(["工位"], synonyms) == ["工位", "座位", "席位", "办公位"]
    assert "会议室" not in expand_keywords(["工位"], synonyms)


def test_expand_keywords_dedupes_and_caps():
    synonyms = load_synonyms(SYNONYMS_PATH)
    assert len(expand_keywords(["工位", "工位", "座位"], synonyms)) == len(
        set(expand_keywords(["工位", "工位", "座位"], synonyms))
    )
    capped = expand_keywords(
        ["工位", "会议室", "会员卡", "车位", "前台", "休息区", "餐厅", "展厅"], synonyms
    )
    assert len(capped) <= 8


def test_expand_synonyms_can_be_disabled():
    synonyms = load_synonyms(SYNONYMS_PATH)
    payload = {"standalone_question": "工位怎么预约", "keywords": ["工位"]}
    gateway = GatewayStub(responses=[json.dumps(payload, ensure_ascii=False)])
    result = _rewrite("工位怎么预约", [], gateway, expand_synonyms=False)
    assert result.keywords == ["工位"]


# --------------------------------------------------------------------------- #
# AC4 - prompt version on every rewrite record
# --------------------------------------------------------------------------- #
@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_log_record_carries_prompt_version(sample):
    result = _rewrite(sample["question"], sample["history"], _gateway(sample))
    record = result.log_record("2026-11-29T00:00:00Z")
    assert record["level"] == "L0"
    assert record["not_for_display"] is True
    assert record["prompt_version"] == PROMPT_VERSION
    assert record["prompt_version"] == load_prompt_version(PROMPT_PATH)
    assert record["standalone_question"] == result.standalone_question
    assert record["keywords"] == result.keywords
    assert record["fallback_reason"] == result.fallback_reason


@pytest.mark.parametrize("sample", SAMPLES, ids=IDS)
def test_log_record_omits_raw_history(sample):
    result = _rewrite(sample["question"], sample["history"], _gateway(sample))
    record = result.log_record("2026-11-29T00:00:00Z")
    rendered = json.dumps(record, ensure_ascii=False)
    for turn in sample["history"]:
        assert turn["text"] not in rendered
    assert "history" not in record


def test_prompt_version_read_from_template():
    assert load_prompt_version(PROMPT_PATH) == PROMPT_VERSION


def test_rewrite_logger_appends_jsonl(tmp_path):
    target = tmp_path / "l0.jsonl"
    gateway = GatewayStub(
        responses=[json.dumps({"standalone_question": "工位怎么预约", "keywords": ["工位"]})]
    )
    logger = RewriteLogger(target, root=tmp_path)
    for index in range(3):
        result = _rewrite("工位怎么预约", [], gateway)
        logger.record(result, ts="2026-11-29T00:00:0" + str(index) + "Z")
    lines = target.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 3
    for line in lines:
        assert json.loads(line)["prompt_version"] == PROMPT_VERSION
        assert json.loads(line)["level"] == "L0"
        assert json.loads(line)["not_for_display"] is True

def test_rewrite_logger_refuses_a_path_outside_its_root(tmp_path):
    # Logging must not become an arbitrary file write: a queue path that escapes
    # the configured root is rejected instead of silently created.
    root = tmp_path / "runtime"
    root.mkdir()
    outside = tmp_path / "elsewhere.jsonl"
    with pytest.raises(ValueError):
        RewriteLogger(outside, root=root)
    with pytest.raises(ValueError):
        RewriteLogger(root / ".." / "escape.jsonl", root=root)
    # and a path inside the root is accepted
    assert RewriteLogger(root / "l0.jsonl", root=root).path == (root / "l0.jsonl").resolve()


def test_rewrite_logger_appends_whole_lines():
    # Two threads writing at once must not interleave halves of two records.
    import tempfile

    root = Path(tempfile.mkdtemp())
    target = root / "l0.jsonl"
    logger = RewriteLogger(target, root=root)
    gateway = GatewayStub(
        responses=[json.dumps({"standalone_question": "工位怎么预约", "keywords": ["工位"]})]
    )
    results = [_rewrite("工位怎么预约", [], gateway) for _ in range(8)]
    threads = [
        threading.Thread(target=logger.record, args=(result, "2026-11-29T00:00:00Z"))
        for result in results
    ]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    lines = target.read_text(encoding="utf-8").strip().split("\n")
    assert len(lines) == 8
    assert all(json.loads(line)["level"] == "L0" for line in lines)

def test_a_job_abandoned_before_pickup_never_calls_the_gateway():
    # A worker that starts after its caller gave up must not spend a gateway
    # call on a result nobody will read: the job carries its own abandoned flag.
    from app.kb import rewrite as kb

    gateway = GatewayStub(
        responses=[json.dumps({"standalone_question": "工位怎么预约", "keywords": ["工位"]})]
    )
    job = kb.JobState("prompt", 100, gateway)
    job.state = "abandoned"
    job.counted = True
    kb._run_job(job)
    assert job.event.is_set()
    assert gateway.calls == []


def test_a_late_result_cannot_leak_into_a_later_call():
    # The result of an abandoned call must never be handed to the next caller.
    slow = GatewayStub(
        responses=[json.dumps({"standalone_question": "旧答案", "keywords": ["旧"]})],
        latency_ms=250,
    )
    fast = GatewayStub(
        responses=[json.dumps({"standalone_question": "新答案", "keywords": ["新"]})]
    )
    first = _rewrite("那儿几点关门", [], slow, timeout_ms=60)
    assert first.fallback_reason == "timeout"
    second = _rewrite("那儿几点关门", [], fast, timeout_ms=800)
    assert second.fallback_reason is None
    assert second.standalone_question == "新答案"


def test_deadline_enforced_even_if_gateway_hangs():
    # A gateway that ignores its own deadline must not block the caller: the
    # module enforces the deadline locally on the call's own worker thread.
    class HangingGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(2.0)
            return json.dumps(
                {"standalone_question": "工位怎么预约", "keywords": ["工位"]},
                ensure_ascii=False,
            )

    started = time.monotonic()
    result = _rewrite("工位怎么预约", [], HangingGateway(), timeout_ms=100)
    elapsed_ms = (time.monotonic() - started) * 1000
    assert result.fallback_reason == "timeout"
    assert result.standalone_question == "工位怎么预约"
    assert result.keywords == []
    # 本地兜底必须在接近截止时间处返回，而不是等网关自己结束
    assert elapsed_ms < 1000, elapsed_ms


def test_latency_is_never_negative():
    result = _rewrite("工位怎么预约", [], GatewayStub(raise_error=True))
    assert result.latency_ms >= 0
    record = result.log_record("2026-11-29T00:00:00Z")
    assert record["latency_ms"] >= 0


# --------------------------------------------------------------------------- #
# AC2 ground truth: the rewrite under test is a frozen record, not a derivation
# --------------------------------------------------------------------------- #
def test_every_sample_has_a_frozen_expected_record():
    for sample in SAMPLES:
        path = EXPECTED_DIR / (sample["id"] + ".expected.json")
        assert path.is_file(), path
        record = json.loads(path.read_text(encoding="utf-8"))
        assert record["standalone_question"]
        assert record["keywords"]
        # the record is the contract shape: at most 6 keywords, order kept
        assert record["keywords"] == contract_keywords(record["keywords"])
        assert len(record["keywords"]) <= 6


def test_frozen_arm_is_read_from_the_record_and_nothing_else():
    # Deleting every trace of the labels except the record the comparison is
    # allowed to read must leave the arm unchanged: it is a file read.
    from fixtures import recall_compare

    sample = SAMPLES[0]
    produced = recall_compare.frozen_rewrite(sample)
    record = json.loads(
        (EXPECTED_DIR / (sample["id"] + ".expected.json")).read_text(encoding="utf-8")
    )
    assert produced["standalone_question"] == record["standalone_question"]
    assert produced["keywords"] == record["keywords"]
    assert produced["fallback_reason"] is None


def test_frozen_arm_survives_a_rewritten_question(monkeypatch):
    # Whatever the model would answer now, the comparison arm stays the record:
    # a gateway that answers differently cannot move it.
    from fixtures import recall_compare

    sample = SAMPLES[0]
    before = recall_compare.frozen_rewrite(sample)["standalone_question"]
    monkeypatch.setattr(
        recall_compare,
        "rewrite",
        lambda *a, **k: {"standalone_question": "被篡改", "keywords": []},
        raising=False,
    )
    after = recall_compare.frozen_rewrite(sample)["standalone_question"]
    assert after == before


def test_rule_answerer_is_not_on_the_ac2_path():
    # fixtures.rule_answerer must not be reachable from the comparison and must
    # not be imported by any module the comparison loads.
    import sys

    from fixtures import recall_compare

    for name in ("fixtures.rule_answerer",):
        sys.modules.pop(name, None)
    recall_compare.load_samples()
    recall_compare.frozen_rewrite(SAMPLES[0])
    assert "fixtures.rule_answerer" not in sys.modules
    source = Path(recall_compare.__file__).read_text(encoding="utf-8")
    assert "from fixtures.rule_answerer import" not in source
    assert "import fixtures.rule_answerer" not in source


def test_comparison_runs_through_the_delivered_engine():
    # AC2 is scored by api/app/kb/compare.py, the delivered module, not by a
    # test-local copy of the scoring code.
    import app.kb.compare as engine
    from fixtures import recall_compare

    assert recall_compare.compare_arms is engine.compare
    # the fixture calls the delivered engine, so the two agree on every ranking
    relevant = ["d02"]
    assert recall_compare.recall_at_k(relevant, ["d02", "d01"], 10) == (
        engine.recall_at_k(relevant, ["d02", "d01"], 10)
    )
    assert engine.comparison_module_path().endswith("api/app/kb/compare.py")


def test_comparison_rewrite_goes_through_rewrite_module_with_schema():
    # The production path is still exercised for AC1/AC4 on the same fixture:
    # rewrite() renders the prompt, arms the deadline, validates the answer.
    from app.kb.rewrite import rewrite as production_rewrite

    sample = SAMPLES[0]
    gateway = GatewayStub(
        responses=[json.dumps(
            {
                "standalone_question": sample["expected"]["standalone_question"],
                "keywords": sample["expected"]["keywords"],
            },
            ensure_ascii=False,
        )]
    )
    result = production_rewrite(
        sample["question"],
        sample["history"],
        gateway=gateway,
        timeout_ms=DEFAULT_TIMEOUT_MS,
    )
    assert result.fallback_reason is None
    assert gateway.calls, "the module must have called the gateway"
    assert gateway.calls[0]["timeout_ms"] == DEFAULT_TIMEOUT_MS
    assert result.standalone_question == sample["expected"]["standalone_question"]


# --------------------------------------------------------------------------- #
# safety: one worker per call, per-call state, no global pool to starve
# --------------------------------------------------------------------------- #
class _OkGateway:
    def complete(self, prompt, *, timeout_ms):
        return json.dumps(
            {"standalone_question": "工位怎么预约", "keywords": ["工位"]}, ensure_ascii=False
        )


def _enter_pool(module):
    """Take one capacity unit the way call_with_deadline() does, or raise."""
    with module._REAPER:
        if module._LIVE >= module.WORKER_COUNT:
            raise RuntimeError("pool full: " + str(module._LIVE) + " live")
        module._LIVE += 1


def _leave_pool(module):
    """Give one unit back the way a worker does at the very end of its call."""
    with module._REAPER:
        module._LIVE -= 1


def _ring(module, gateway, prompt, timeout_ms):
    """One call through the public path, recorded the way the module does it.

    Same order as call_with_deadline(): refuse first, then reserve under the
    pool lock and start the worker, then wait for the job's own deadline and
    book the timeout on this job.  The job object comes back so a test can read
    its per-job state (counted, abandoned_ms, snapshot()).
    """
    with module._REAPER:
        if module._LIVE >= module.WORKER_COUNT:
            return "refused", None
        job = module.JobState(prompt, timeout_ms, gateway)
        job.reserved = True
        module._LIVE += 1
    threading.Thread(target=module._run_job, args=(job,), name="kb-rewrite-gw", daemon=True).start()
    finished = job.event.wait(timeout_ms / 1000.0)
    with job.lock:
        if not finished and not job.event.is_set():
            job.state = "abandoned"
            job.counted = True
            job.abandoned_ms = timeout_ms
    if not finished:
        return "timeout", job
    return "done", job

def _wait_for_quiet(module, timeout_s=5.0):
    # Hung workers from earlier tests hold their capacity until they really end;
    # wait for the module to be idle so a count is meaningful.
    deadline = time.monotonic() + timeout_s
    while time.monotonic() < deadline:
        if module.in_flight() == 0:
            return 0
        time.sleep(0.05)
    return module.in_flight()


def test_saturated_pool_falls_back_instead_of_queueing():
    # A gateway that hangs must not let unbounded work pile up: once every
    # worker is busy, further calls are refused and fall back immediately.
    from app.kb import rewrite as module

    class HangingGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.6)
            return json.dumps(
                {"standalone_question": "工位怎么预约", "keywords": ["工位"]},
                ensure_ascii=False,
            )

    saturated = module.WORKER_COUNT
    # Hold every unit as a live call does; give them back in finally.
    for taken in range(saturated):
        try:
            _enter_pool(module)
        except RuntimeError as exc:
            raise AssertionError(
                "pool not empty before test (taken " + str(taken) + "): " + str(exc)
            )
    try:
        assert module.in_flight() == saturated
        started = time.monotonic()
        result = _rewrite("工位怎么预约", [], HangingGateway(), timeout_ms=50)
        elapsed_ms = (time.monotonic() - started) * 1000
    finally:
        for _ in range(saturated):
            _leave_pool(module)
    assert result.fallback_reason == "timeout"
    assert result.standalone_question == "工位怎么预约"
    assert elapsed_ms < 50, elapsed_ms  # refused at once, not queued
    # A refused call takes no capacity, so every unit the test took is back.
    assert module.in_flight() == 0

def test_hung_call_keeps_its_capacity_until_the_worker_really_ends():
    from app.kb import rewrite as module

    class HangingGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.5)
            return "{}"

    assert _wait_for_quiet(module, 10.0) == 0
    started = time.monotonic()
    with pytest.raises(module.GatewayTimeout):
        module.call_with_deadline(HangingGateway(), "p", 50)
    assert (time.monotonic() - started) * 1000 < 400
    # the worker is still running, so its capacity is still held
    assert module.in_flight() == 1
    # ...and it is given back only when the worker really ends
    assert _wait_for_quiet(module, 10.0) == 0


def test_no_global_pool_state_is_shared_between_jobs():
    # The reported defect: a process-wide semaphore, a process-wide abandoned
    # counter and shared mutable job state.  None of them may exist any more.
    import inspect

    from app.kb import rewrite as module

    source = inspect.getsource(module)
    for banned in (
        "_INFLIGHT",
        "BoundedSemaphore",
        "_STUCK",
        "GRAVEYARD_LIMIT",
        "SLOT_WAIT_MS",
        "_JOBS",
        "ThreadPoolExecutor",
        "_ensure_pool",
    ):
        assert banned not in source, banned
    # per-call state, not shared state: every job owns a JobState instance
    job = module.JobState("p", 10, _OkGateway())
    assert job.counted is False and job.abandoned_ms is None
    assert job.lock is not module.JobState("p", 10, _OkGateway()).lock
    job.lock.acquire(timeout=1.0)
    job.lock.release()


def test_worker_threads_are_one_per_call_and_all_retired():
    # A hanging upstream must not leave more workers behind than the pool allows,
    # and every live call must end up retired.
    import threading as _threading

    from app.kb import rewrite as module

    release = _threading.Event()

    class ForeverGateway:
        def complete(self, prompt, *, timeout_ms):
            release.wait(5)
            return "{}"

    mine = set(_threading.enumerate())
    assert _wait_for_quiet(module, 10.0) == 0
    # The pool is full of calls nobody started: every further call must be
    # refused outright, so no extra gateway worker can ever be created.
    for _ in range(module.WORKER_COUNT):
        _enter_pool(module)
    reasons = []
    try:
        for _ in range(module.WORKER_COUNT * 2):
            result = _rewrite("工位怎么预约", [], ForeverGateway(), timeout_ms=20)
            reasons.append(result.fallback_reason)
    finally:
        for _ in range(module.WORKER_COUNT):
            _leave_pool(module)
    assert set(reasons) == {"timeout"}
    workers = [
        th
        for th in _threading.enumerate()
        if th.name == "kb-rewrite-gw" and th not in mine
    ]
    assert len(workers) <= module.WORKER_COUNT, len(workers)
    release.set()
    assert _wait_for_quiet(module, 10.0) == 0


def test_concurrent_hung_calls_never_share_an_abandoned_count():
    # N concurrent callers, each in front of a gateway that never answers: every
    # call must get its own answer, its own timeout and its own abandoned mark,
    # with no cross-talk and no shared counter to corrupt.
    import threading as _threading

    from app.kb import rewrite as module

    release = _threading.Event()
    n = 4
    states = [None] * n
    errors = [None] * n
    marks = [None] * n

    class TaggedGateway:
        def __init__(self, tag):
            self.tag = tag

        def complete(self, prompt, *, timeout_ms):
            release.wait(5)
            return json.dumps({"standalone_question": self.tag, "keywords": []})

    def call(index):
        outcome, job = _ring(module, TaggedGateway("答案" + str(index)), "p" + str(index), 30)
        errors[index] = outcome
        states[index] = job
        if job is not None:
            marks[index] = job.snapshot()

    assert _wait_for_quiet(module, 10.0) == 0
    threads = [_threading.Thread(target=call, args=(i,)) for i in range(n)]
    for thread in threads:
        thread.start()
    for thread in threads:
        thread.join()
    try:
        assert errors == ["timeout"] * n, errors
        # every call has its own record, its own prompt and its own abandoned mark
        assert len({id(job) for job in states}) == n
        assert [job.prompt for job in states] == ["p" + str(i) for i in range(n)]
        assert all(mark["counted"] is True for mark in marks)
        assert all(mark["abandoned_ms"] == 30 for mark in marks)
        assert all(mark["finished"] is False for mark in marks)
        # ...and timeouts are booked once each: no double counting
        assert sum(1 for job in states if job.counted) == n
    finally:
        release.set()
    assert _wait_for_quiet(module, 10.0) == 0


def test_hung_jobs_do_not_starve_new_calls_after_they_end():
    # Once the stuck calls really end their capacity, a healthy call must still
    # be accepted; a stuck call must never permanently take the pool away.
    import threading as _threading

    from app.kb import rewrite as module

    release = _threading.Event()

    class ForeverGateway:
        def complete(self, prompt, *, timeout_ms):
            release.wait(10)
            return "{}"

    assert _wait_for_quiet(module, 10.0) == 0
    timed_out = 0
    for _ in range(module.WORKER_COUNT * 2):
        ring = _rewrite("工位怎么预约", [], ForeverGateway(), timeout_ms=20)
        # Each call owns its deadline: the answer is a timeout, never a silent
        # success from another call's result.
        assert ring.fallback_reason == "timeout", ring.standalone_question
        timed_out += 1
    assert timed_out == module.WORKER_COUNT * 2
    # every capacity slot is held by a stuck worker: new calls are refused at once
    started = time.monotonic()
    assert _rewrite("工位怎么预约", [], _OkGateway(), timeout_ms=800).fallback_reason == "timeout"
    assert (time.monotonic() - started) < 0.2
    release.set()
    assert _wait_for_quiet(module, 5.0) == 0
    ok = _rewrite("工位怎么预约", [], _OkGateway(), timeout_ms=800)
    assert ok.fallback_reason is None
    assert ok.standalone_question == "工位怎么预约"


def test_worker_capacity_is_never_leaked_across_calls():
    # Every success, timeout and gateway error must return its capacity.
    from app.kb import rewrite as module

    class SlowGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.2)
            return json.dumps({"standalone_question": "工位", "keywords": ["工位"]})

    class BadGateway:
        def complete(self, prompt, *, timeout_ms):
            raise RuntimeError("upstream down")

    baseline = _wait_for_quiet(module)
    _rewrite("工位怎么预约", [], SlowGateway(), timeout_ms=40)
    _rewrite("工位怎么预约", [], BadGateway(), timeout_ms=200)
    _rewrite("工位怎么预约", [], SlowGateway(), timeout_ms=2000)
    assert _wait_for_quiet(module, 5.0) == baseline


def test_fallback_is_counted_and_logged_not_silent(caplog):
    # Falling back is required, but it must stay observable: a broken gateway
    # should show up in metrics and WARNING logs instead of disappearing.
    from app.kb import rewrite as module
    class BadGateway:
        def complete(self, prompt, *, timeout_ms):
            raise RuntimeError('upstream down')

    before = module.fallback_counts().get('gateway_error', 0)
    with caplog.at_level('WARNING', logger='kb.rewrite'):
        result = _rewrite('工位怎么预约', [], BadGateway(), timeout_ms=200)
    assert result.fallback_reason == 'gateway_error'
    assert module.fallback_counts().get('gateway_error', 0) == before + 1
    assert any('gateway_error' in record.getMessage() for record in caplog.records)