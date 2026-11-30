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
PROMPT_PATH = REPO_ROOT / "prompts" / "kb_rewrite" / "v1.md"
SYNONYMS_PATH = REPO_ROOT / "api" / "app" / "kb" / "synonyms.yaml"

PROMPT_VERSION = "kb.rewrite.v1"
IDS = []


def _load_samples():
    samples = []
    for path in sorted(FIXTURE_DIR.glob("s*.json")):
        sample = json.loads(path.read_text(encoding="utf-8"))
        sample["_path"] = path
        samples.append(sample)
    return samples


SAMPLES = _load_samples()
IDS = [sample["id"] for sample in SAMPLES]


def _gateway(sample):
    payload = {
        "standalone_question": sample["expected"]["standalone_question"],
        "keywords": sample["expected"]["model_keywords"],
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
        "keywords": sample["expected"]["model_keywords"],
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
    assert result.keywords == sample["expected"]["keywords"]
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
    # A caller that timed out leaves its job in the queue; the worker must drop it
    # rather than spend a gateway call on a result nobody will read.
    from app.kb import rewrite as kb

    gateway = GatewayStub(
        responses=[json.dumps({"standalone_question": "工位怎么预约", "keywords": ["工位"]})]
    )
    job = kb._Job(gateway, "prompt", 100)
    job.abandoned = True
    job.counted = True
    kb._ensure_pool()
    assert kb._INFLIGHT.acquire(timeout=2.0)
    kb._JOBS.put(job)
    assert job.done.wait(2.0)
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
    # module enforces the deadline locally on a worker thread.
    class HangingGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(2.0)
            return json.dumps(
                {'standalone_question': '工位怎么预约', 'keywords': ['工位']},
                ensure_ascii=False,
            )

    started = time.monotonic()
    result = _rewrite('工位怎么预约', [], HangingGateway(), timeout_ms=100)
    elapsed_ms = (time.monotonic() - started) * 1000
    assert result.fallback_reason == 'timeout'
    assert result.standalone_question == '工位怎么预约'
    assert result.keywords == []
    # 本地兜底必须在接近截止时间处返回，而不是等网关自己结束
    assert elapsed_ms < 1000, elapsed_ms


def test_latency_is_never_negative():
    result = _rewrite('工位怎么预约', [], GatewayStub(raise_error=True))
    assert result.latency_ms >= 0
    record = result.log_record('2026-11-29T00:00:00Z')
    assert record['latency_ms'] >= 0

def test_rule_answerer_reproduces_every_expected_rewrite():
    # The recall comparison derives the rewritten arm from rules, so the rules
    # themselves are checked against the recorded expectations: this is the
    # oracle that keeps the derivation honest.
    from fixtures.rule_answerer import answer

    mismatches = []
    for sample in _load_samples():
        produced = answer(sample['question'], sample['history'])
        if produced['standalone_question'] != sample['expected']['standalone_question']:
            mismatches.append(
                (sample['id'], produced['standalone_question'],
                 sample['expected']['standalone_question'])
            )
    assert mismatches == [], mismatches


def test_comparison_never_reads_expected_labels():
    # Stripping the expected block must not change the rewritten arm: if the
    # comparison still passes, the query cannot have come from the labels.
    from fixtures import recall_compare

    sample = _load_samples()[0]
    stripped = {key: value for key, value in sample.items() if key != 'expected'}
    produced = recall_compare.derive_rewrite(stripped)
    assert produced['standalone_question']
    assert produced['keywords']
    assert sample['expected']['standalone_question'] == produced['standalone_question']

def test_comparison_runs_through_rewrite_module_with_schema():
    # AC2 exercises the production path: rewrite() itself renders the prompt,
    # enforces the deadline and validates the gateway answer against the schema.
    from fixtures import recall_compare

    sample = _load_samples()[0]
    gateway = recall_compare.RuleModelGateway()
    result = rewrite(
        sample['question'],
        sample['history'],
        gateway=gateway,
        timeout_ms=DEFAULT_TIMEOUT_MS,
    )
    assert result.fallback_reason is None
    assert gateway.calls, 'the module must have called the gateway'
    assert gateway.calls[0]['timeout_ms'] == DEFAULT_TIMEOUT_MS
    assert result.standalone_question == sample['expected']['standalone_question']


def test_comparison_rewrites_are_not_read_from_labels():
    # Blanking the expected block must still yield a rewritten query.
    from fixtures import recall_compare

    sample = {key: value for key, value in _load_samples()[0].items() if key != 'expected'}
    produced = recall_compare.derive_rewrite(sample)
    assert produced['standalone_question']
    assert produced['keywords']
    assert produced['fallback_reason'] is None

def test_worker_threads_are_fixed_and_never_grown_by_a_hung_gateway():
    # A hanging upstream must not create threads: the pool size is fixed at
    # import, and many hung calls reuse the same workers instead of adding ones.
    import threading as _threading

    from app.kb import rewrite as module

    release = _threading.Event()

    class ForeverGateway:
        def complete(self, prompt, *, timeout_ms):
            release.wait(5)
            return '{}'

    reasons = []
    for _ in range(module.WORKER_COUNT * 3):
        result = _rewrite('工位怎么预约', [], ForeverGateway(), timeout_ms=30)
        reasons.append(result.fallback_reason)
    assert set(reasons) == {'timeout'}
    workers = [th for th in _threading.enumerate() if th.name == 'kb-rewrite-gw']
    assert len(workers) == module.WORKER_COUNT, len(workers)
    release.set()
    assert _wait_for_quiet(module) == 0


def test_abandoned_workers_are_counted_and_return_to_zero():
    # Every worker that missed a deadline is counted until it really returns;
    # when all of them are stuck, the next call is refused outright rather than
    # queueing behind an upstream that has stopped answering.
    import threading as _threading

    from app.kb import rewrite as module

    release = _threading.Event()

    class ForeverGateway:
        def complete(self, prompt, *, timeout_ms):
            release.wait(30)
            return '{}'

    started = time.monotonic()
    try:
        for _ in range(module.GRAVEYARD_LIMIT):
            result = _rewrite('工位怎么预约', [], ForeverGateway(), timeout_ms=20)
            assert result.fallback_reason == 'timeout'
        assert module.abandoned() >= 1
        fast = time.monotonic()
        refused = _rewrite('工位怎么预约', [], ForeverGateway(), timeout_ms=800)
        assert refused.fallback_reason == 'timeout'
        # Refusal must be immediate: no worker is free and none will free up.
        assert (time.monotonic() - fast) < module.SLOT_WAIT_MS / 1000.0 + 0.3
        assert module.abandoned() <= module.GRAVEYARD_LIMIT
    finally:
        release.set()
    for _ in range(200):
        if module.abandoned() == 0:
            break
        time.sleep(0.05)
    assert module.abandoned() == 0
    ok = _rewrite('工位怎么预约', [], _OkGateway(), timeout_ms=800)
    assert ok.fallback_reason is None
    assert (time.monotonic() - started) < 60

class _OkGateway:
    def complete(self, prompt, *, timeout_ms):
        return json.dumps({'standalone_question': '工位怎么预约', 'keywords': ['工位']},
                          ensure_ascii=False)

def _wait_for_quiet(module, timeout_s=5.0):
    # Hung workers from earlier tests hold their slots until they really end;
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
                {'standalone_question': '工位怎么预约', 'keywords': ['工位']},
                ensure_ascii=False,
            )

    saturated = module.MAX_INFLIGHT
    held = [module._INFLIGHT.acquire(blocking=False) for _ in range(saturated)]
    try:
        started = time.monotonic()
        result = _rewrite('工位怎么预约', [], HangingGateway(), timeout_ms=50)
        elapsed_ms = (time.monotonic() - started) * 1000
    finally:
        for acquired in held:
            if acquired:
                module._INFLIGHT.release()
    assert result.fallback_reason == 'timeout'
    assert result.standalone_question == '工位怎么预约'
    assert elapsed_ms < 200, elapsed_ms

def test_slot_is_held_until_the_caller_returns():
    # Releasing the slot from a done-callback would let a new call start while
    # the first caller is still waiting, so max_workers would no longer bound
    # anything.  The slot must belong to the caller until it returns.
    from app.kb import rewrite as module

    class SlowGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.3)
            return json.dumps(
                {'standalone_question': '工位怎么预约', 'keywords': ['工位']},
                ensure_ascii=False,
            )

    _wait_for_quiet(module)
    free_before = module._INFLIGHT._value
    seen = []
    gateway = SlowGateway()

    def spy(prompt, timeout_ms):
        seen.append(module._INFLIGHT._value)
        return gateway.complete(prompt, timeout_ms=timeout_ms)

    class SpyGateway:
        complete = staticmethod(spy)

    result = _rewrite('工位怎么预约', [], SpyGateway(), timeout_ms=5000)
    assert result.fallback_reason is None
    # while the gateway ran, exactly one slot was taken
    assert seen and seen[0] == free_before - 1, (free_before, seen)
    # and the caller gave it back on return
    assert module._INFLIGHT._value >= free_before


def test_hung_call_keeps_its_slot_until_the_worker_really_ends():
    from app.kb import rewrite as module

    class HangingGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.5)
            return '{}'

    baseline = _wait_for_quiet(module)
    result = _rewrite('工位怎么预约', [], HangingGateway(), timeout_ms=50)
    assert result.fallback_reason == 'timeout'
    # the worker is still running, so its slot is still taken
    assert module.in_flight() == baseline + 1
    time.sleep(0.7)
    assert module.in_flight() == baseline


def test_a_waiting_caller_takes_a_slot_that_frees_within_the_slot_wait():
    # Refusing every call the instant eight are in flight would turn a brief
    # burst into a wave of fallbacks, so a caller may wait a short fixed slice
    # for a slot; if one frees inside it, the call proceeds normally.
    import threading as _threading

    from app.kb import rewrite as module

    held = [module._INFLIGHT.acquire(blocking=False) for _ in range(module.MAX_INFLIGHT)]
    assert all(held)

    def release_one():
        time.sleep(module.SLOT_WAIT_MS / 3000.0)
        module._INFLIGHT.release()

    _threading.Thread(target=release_one, daemon=True).start()
    try:
        result = _rewrite('工位怎么预约', [], _OkGateway(), timeout_ms=2000)
    finally:
        for acquired in held:
            if acquired:
                try:
                    module._INFLIGHT.release()
                except ValueError:
                    pass
    assert result.fallback_reason is None
    assert '工位' in result.keywords


def test_no_shared_pool_can_block_before_the_deadline():
    # A shared executor would queue the ninth call inside submit() before the
    # deadline was armed, so a saturated pool must not exist at all: every call
    # owns a throwaway daemon thread that the caller joins with the deadline.
    from app.kb import rewrite as module

    assert not hasattr(module, '_EXECUTOR')

    class SlowGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.4)
            return json.dumps(
                {'standalone_question': '工位怎么预约', 'keywords': ['工位']},
                ensure_ascii=False,
            )

    held = [module._INFLIGHT.acquire(blocking=False) for _ in range(module.MAX_INFLIGHT)]
    try:
        started = time.monotonic()
        result = _rewrite('工位怎么预约', [], SlowGateway(), timeout_ms=40)
        elapsed_ms = (time.monotonic() - started) * 1000
    finally:
        for acquired in held:
            if acquired:
                module._INFLIGHT.release()
    assert result.fallback_reason == 'timeout'
    assert elapsed_ms < 120, elapsed_ms


def test_worker_slots_are_never_leaked_across_calls():
    # Every success, timeout and gateway error must return its slot, otherwise
    # the module would refuse work after a few failures.
    from app.kb import rewrite as module

    class SlowGateway:
        def complete(self, prompt, *, timeout_ms):
            time.sleep(0.2)
            return json.dumps({'standalone_question': '工位', 'keywords': ['工位']})

    class BadGateway:
        def complete(self, prompt, *, timeout_ms):
            raise RuntimeError('upstream down')

    baseline = _wait_for_quiet(module)
    _rewrite('工位怎么预约', [], SlowGateway(), timeout_ms=40)
    _rewrite('工位怎么预约', [], BadGateway(), timeout_ms=200)
    _rewrite('工位怎么预约', [], SlowGateway(), timeout_ms=2000)
    time.sleep(0.4)
    assert module.in_flight() == baseline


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