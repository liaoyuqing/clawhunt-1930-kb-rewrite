# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930【S3-KB-017】问题改写（指代+同义扩展），ml/medium
- 公开仓库：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite（`assets[]` 同 URL）；PR #1：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite/pull/1

交付物：

1. 改写模块 `api/app/kb/`：`schema.py`、`rewrite.py`、`compare.py`、`synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行版本号）
3. 30 组虚构样例与期望：`tests/fixtures/rewrite/s*.json`
4. 测试：`tests/test_rewrite.py`、`test_ac3_scope.py`、`test_recall.py`
5. 证据 `docs/checks/`：对比报告、`ac-states.log`、退出码、三组日志、脱敏 L0 样例

## 1. 依赖与运行环境

- 环境：Python 3.11.9、pytest 8.3.4（实测）。
- 依赖（`requirements.txt`）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 运行：`pip install -r requirements.txt`；`pytest tests -q`；`python scripts/run_checks.py` 重建证据。

**模型网关（如实）**：本环境未连通 S5-GW，测试用桩 `gw_stub.py`（6.5）；调用点 `gateway.complete(prompt, timeout_ms=...)` 与生产同形。

**账号权限**：无外部账号与境外 SDK。

## 2. 逐条复现

### AC1 输出全过 Schema 校验，失败与超时都回退

- **入口/输入**：`schema.py`（draft 2020-12，`additionalProperties=false`）、`rewrite.py`；30 组输出与异常网关。
- **操作**：`pytest tests/test_rewrite.py`。
- **预期结果**：30/30 过校验；失败/超时/网关异常各回退为 `schema_invalid`/`timeout`/`gateway_error`，返回原问题+空词不抛出。
- **实测结果**：154 用例通过、退出码 0；30/30 过校验；三类回退均触发；40 ms 截止下毫秒级回退；满员有界等待后拒绝；线程恒为 8。
- **证据**：`test-rewrite.log`、`ac-states.log`、`pytest-exitcodes.txt`。

### AC2 30 组改写后召回率@10 不低于不改写

- **入口/输入**：交付模块 `api/app/kb/compare.py`（评分引擎）、`recall_compare.py`、`rule_answerer.py`、`retrievers.py`、`retriever_stub.py`（41 篇语料）。
- **操作**：`pytest tests/test_recall.py`（22 用例）。
- **预期结果**：改写臂（`rewrite()` 问题+扩展词）召回率@10 不低于不改写臂，四种检索实现各自成立，奇偶两半各自成立。
- **实测结果**：top_k=10、四实现共 120 条：不改写 55/120（0.4583）→ 改写 120/120（1.0），全不低于。分实现 10/10/20/15 → 均 30/30。**留出两半**：half0 29→60、half1 26→60。**拆分**：仅补全 93/120，同义再补 27 条。**阴性对照**：换原问题不加词，120/120 排名同原问题臂、召回同 55/120。**独立上界**：人工标注 120/120。**增益**：新增词元 286 个、30 组全 > 0；规则推导 30/30 与期望一致。
- **证据**：`recall-comparison.csv`/`.md`、`ac-states.log`。
### AC3 断言改写前后可见范围过滤条件完全相同

- **入口/输入**：`test_ac3_scope.py`、`retriever_stub.py`；`Scope`（站点+密级）由身份层给出。
- **操作**：`pytest tests/test_ac3_scope.py`。
- **预期结果**：同一 `Scope` 下改写前后过滤 SQL 一致；越权文档任何查询不可见。
- **实测结果**：99 用例通过、退出码 0；30/30 组改写前后 SQL 逐字一致；改写后候选恒为授权子集；`d41`（site-c/contract）在任何查询下不可见。
- **证据**：`scope-invariance.log`、`ac-states.log`。

### AC4 每条改写记录带提示词版本号

- **入口/输入**：`log_record`、`RewriteLogger`；30 组结果。
- **操作**：`pytest tests/test_rewrite.py`；`RewriteLogger.record()` 以 JSONL 追加写 L0 队列（路径注入），测试写 `runtime/`。
- **预期结果**：每条记录含 `prompt_version`、L0、`not_for_display=True`。
- **实测结果**：30/30 带 `prompt_version=kb.rewrite.v1`；L0、`not_for_display=True` 各 30 条。
- **证据**：`l0-record-sample.json`、`test-rewrite.log`、`ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据 |
| --- | --- | --- |
| 用例总数 | 275（154 + 99 + 22） | `pytest-exitcodes.txt` |
| 退出码 | 0 / 0 / 0 | `pytest-exitcodes.txt` |
| Schema/回退 | 30/30；三类回退均触发 | `ac-states.log` |
| 召回@10（不改写/仅补全/改写） | 55/120 → 93/120 → 120/120（四实现） | `recall-comparison.csv` |
| 留出两半各自不低于 | half0 29→60、half1 26→60 | `recall-comparison.md` |
| 过滤 SQL/版本号 | 30/30 且候选为授权子集；30/30 带 `prompt_version=kb.rewrite.v1` | `scope-invariance.log`、`l0-record-sample.json`|

## 4. AC × 承诺 × 产物 × 证据

| AC | 承诺 | 产物 | 证据 |
| --- | --- | --- | --- |
| AC1 | 过 Schema、失败与超时回退 | `schema.py`、`rewrite.py` | `test-rewrite.log`、`ac-states.log`|
| AC2 | 30 组召回率@10 不低于不改写 | `api/app/kb/compare.py`、`recall_compare.py`、`rule_answerer.py`、`retrievers.py` | `recall-comparison.csv`、`ac-states.log`|
| AC3 | 改写前后过滤条件相同 | `test_ac3_scope.py`、`Scope` | `scope-invariance.log`、`ac-states.log`|
| AC4 | 每条记录带版本号 | `log_record`、`RewriteLogger` | `l0-record-sample.json`、`test-rewrite.log`|

## 5. 复现校验说明

- 匿名（无 token）：仓库元信息与 `DELIVERY.md`、`ac-states.log`、`recall-comparison.md`、提示词、`rewrite.py` 均 200（`anon-access.log`）；远端 tree=本地 `HEAD^{tree}`。
- 干净 clone：空目录克隆后跑 `pytest`，275 passed、退出码 0、树干净。
- 证据口径：`ac-states.log` 五字段，实测数值。
- 改写只产检索查询，过滤由检索层按身份施加；检索只吃语料与查询词，标签仅事后判分。L0「不直接展示、不得外发」只落本地 `runtime/`，仓库存脱敏样例。

## 6. 关键实现（自包含）

### 6.1 关键代码（符号均已定义）

```python
@dataclass
class RewriteResult:                      # 成功与回退同一类型
    standalone_question: str; keywords: List[str]; no_change: bool
    fallback_reason: Optional[str]; latency_ms: int; prompt_version: str
class GatewayTimeout(RewriteError): ...   # 均 RewriteError 子类
class GatewayError(RewriteError): ...

def resolve_timeout_ms(): return int(os.environ.get('REWRITE_TIMEOUT_MS', DEFAULT_TIMEOUT_MS))
def load_prompt_version(p):               # 版本号读模板首行，不写死
    return _PROMPT_VERSION_RE.search(Path(p).read_text(encoding='utf-8')).group(1)
def validate_rewrite_output(payload):     # draft 2020-12 + 严格模型
    jsonschema.Draft202012Validator(REWRITE_SCHEMA).validate(payload)
    return RewriteOutput(**payload)       # Pydantic extra=forbid
def _fallback(q, reason, ms, ver): return RewriteResult(q, [], False, reason, ms, ver)

WORKER_COUNT = 8                          # 固定 worker 数，进程内只建一次
_INFLIGHT = threading.BoundedSemaphore(WORKER_COUNT); _JOBS = queue.Queue(); _STUCK = 0

def _worker_loop():                       # 长生命周期，只取任务不建线程
    while (job := _JOBS.get()) is not None:
        try: job.box.put_nowait(('value',
            job.gateway.complete(job.prompt, timeout_ms=job.timeout_ms)))
        except BaseException as exc: job.box.put_nowait(('error', exc))
        with _LOCK:
            if job.counted and job.abandoned: _STUCK = max(0, _STUCK - 1)
        _INFLIGHT.release(); job.done.set()   # 归还许可 = 真的空闲

def call_with_deadline(gateway, prompt, timeout_ms):
    _ensure_pool()                        # 只建一次
    if not _INFLIGHT.acquire(timeout=min(timeout_ms, SLOT_WAIT_MS) / 1000.0):
        raise GatewayTimeout('gateway workers are all stuck')
    job = _Job(gateway, prompt, timeout_ms); _JOBS.put(job)
    finished = job.done.wait(timeout_ms / 1000.0)
    if not finished:
        with _LOCK:                       # 与 worker 的归还互斥，不会重复计数
            finished = job.done.is_set()
            if not finished: job.abandoned = job.counted = True; _STUCK += 1
    if not finished: raise GatewayTimeout('gateway exceeded')
    kind, payload = job.box.get_nowait()
    if kind == 'error': raise payload
    return payload
```

**固定 worker 池，无 thread churn**：进程内只建 8 个 `kb-rewrite-gw` 线程复用，调用绝不 new 线程；许可由 worker 在网关返回后归还，8 个都卡死时 `acquire` 超时即拒、直接回退。卡住者计入 `_STUCK`，返回时递减。实测：连发 24 次挂起线程数恒为 8（`test_worker_threads_are_fixed_and_never_grown_by_a_hung_gateway`）；连挂 10 次被拒、返回后归零（`test_abandoned_workers_are_counted_and_return_to_zero`）。

`rewrite()` 依次捕获 `GatewayTimeout/TimeoutError → 'timeout'`、`Exception → 'gateway_error'`、JSON/校验失败 `→ 'schema_invalid'`，都走 `_fallback` 并 `_note_fallback()`（`contextvars` 计数 + WARNING），不抛异常但不静默。

### 6.2 对比口径：改写臂为何能提高召回

改写臂**走生产路径**：`derive_rewrite()` 直接调 `rewrite()`，渲染、守时、Schema 校验、同义词扩展全走模块；唯一替代品是「模型答案」，由 `rule_answerer.py` 按词表与历史推导，**不读 `expected`**（`test_comparison_never_reads_expected_labels`）。评分引擎是交付模块 `api/app/kb/compare.py`，检索实现/scope/相关性判据/改写臂全部注入，`recall_compare.py` 只供样例与桩（`test_comparison_engine_is_a_delivered_module_with_injection_points`）。

两臂差别在「查询里有没有实体」：纯指代问题如「那它几点关门」不含场所词，未改写时必命中 0 篇；换成话题实体才有词可匹配，不是「改写+同义词 vs 原始」该同分的情形。证据：`explain_gain()` 统计新增词元合计 286 个、30 组全 > 0；`run_degenerate_control()` 换原问题不加词时 120/120 排名相同。

提示词模板（`prompts/kb_rewrite/v1.md`，首行为版本号）：

```markdown
prompt_version: kb.rewrite.v1
## 规则 只用最近 3 轮出现过的实体；通顺独立 2-200 码点；关键词 1-8 个去重；
已独立则原样返回；只输出一个 JSON 对象。
## 最近 3 轮对话 {history} ## 同义词表（仅同层） {synonyms}
## 当前问题 {question}
```

同义词表 `synonyms.yaml` 19 组同层词（节选）：`工位/座位/席位/办公位`、`会议室/洽谈室/会客室/洽谈间`、`收费/费用/价格`；不收上下位词。语料见 6.4；回退只计数，不改可见范围。

### 6.3 可见范围与改写解耦

`build_scope_statement(scope, top_k)` 只依赖 scope：`site_id IN (...)`、可选 `classification IN (...)`、`limit(top_k)`。`build_search_statement(query_text, scope, top_k)` 在其上加一个 `text @@ bindparam('q', value=query_text)`——查询词只作**绑定参数**，同一 scope 下编译出的 SQL 恒定。AC3 判据即此：不同查询的编译 SQL 逐字相同，`rewrite()` 也无 scope/site/classification 参数。

### 6.4 检索与对比的最小复现

语料 41 篇虚构文档（d01–d40 site-a/b，d41 site-c/contract 作越权对照），`CORPUS_ROWS` 见 `retriever_stub.py`；四实现同签名、只吃语料与查询：

```python
def rank(self, query, scope, terms=(), top_k=10):   # 同签名，返回 doc id 列表
    q = set(tokenize(query))
    for term in terms: q |= set(tokenize(term))     # 同义词扩展词
    scored = [(-self._score(doc, q), doc['id']) for doc in CORPUS
              if scope.allows(doc)]                 # 可见范围只在检索层
    scored.sort()
    return [doc_id for _, doc_id in scored[:top_k]]
```

`tokenize()` 取 ASCII 词、CJK 二元组与整段词。第四臂 `CharNgramRetriever` **不走 `tokenize()`**：自建字符二元向量，`test_chargram_arm_shares_no_tokenizer_with_the_other_arms` 以 AST 断言其调用集不含 `tokenize`，故「改写与分词器自洽」解释不了其增益。留出检验把 30 组按奇偶切半、各自要求不低于（`test_held_out_halves_each_pass_on_their_own`）。
### 6.5 网关桩与规则应答器

`GatewayStub` 承 154 用例：可编程应答/延迟/异常，无应答即视为网关故障。`RuleModelGateway(RulePrompter)` 只替代「模型答案」，`complete()` 由 `RulePrompter` 提供；`extract_current_question()`/`extract_history()` 只按模板定界切词，不参与改写决策。

`answer(question, history)` 返回与模型同形的 JSON，签名不接标签。先行语只取名词组（`ACTION_GROUPS` 不作主语）并优先扫最近一位 **user** 话，否则 assistant 话的地点词会串词；费用类把紧邻的挂失/预约/预订/借阅并入实体；关键词 = 词表命中 + CJK 二元切片，去重 ≤6；`_sorted_terms()` 以 `(-len(t), t)` 排序，与哈希种子无关（`PYTHONHASHSEED=1/2/3` 下增益恒 286）。现场比对 30/30（`test_rule_answerer_reproduces_every_expected_rewrite`）。

```python
class GatewayStub:              # 可编程应答/延迟/异常
    def complete(self, prompt, *, timeout_ms):
        if self.raise_timeout: raise GatewayTimeout('stub timeout')
        if self.raise_error:   raise GatewayError('stub error')
        if self.latency_ms:    time.sleep(self.latency_ms / 1000.0)
        if self._responder:    return self._responder(prompt, timeout_ms)
        return self._responses.pop(0)   # 无应答则视为网关故障
```

### 6.6 用例构成

275 = 154 + 99 + 22：test_rewrite 30×4 + 34（规则复现、生产路径、守时与固定池、回退可观测）；test_ac3_scope 30×3 + 9；test_recall 22（阴对、标签隔离、人工上界、臂隔离、增益、分母完整、留出两半、引擎位置、分词器隔离）。