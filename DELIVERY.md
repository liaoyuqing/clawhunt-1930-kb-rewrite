# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930【S3-KB-017】问题改写（指代+同义扩展），ml/medium
- 公开仓库：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite（`assets[]` 同 URL）；PR #1：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite/pull/1

交付物：

1. 改写模块 `api/app/kb/`：`schema.py`、`rewrite.py`、`synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行版本号）
3. 30 组虚构样例与期望：`tests/fixtures/rewrite/s01.json`…`s30.json`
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

- **入口/输入**：`schema.py`（draft 2020-12，`additionalProperties=false`）、`rewrite.py`；30 组输出+异常网关。
- **操作**：`pytest tests/test_rewrite.py`。
- **预期结果**：30/30 过校验；失败/超时/网关异常各回退 `schema_invalid`、`timeout`、`gateway_error`，均返回原问题+空词不抛出。
- **实测结果**：154 用例通过、退出码 0；30/30 过校验；三类回退均触发；40 ms 截止下毫秒级回退；槽满有界等待后拒绝；挂起线程封顶与清零通过。
- **证据**：`test-rewrite.log`、`ac-states.log`、`pytest-exitcodes.txt`。

### AC2 30 组改写后召回率@10 不低于不改写

- **入口/输入**：`recall_compare.py`、`rule_answerer.py`、`retrievers.py`、`retriever_stub.py`（41 篇语料）。
- **操作**：`pytest tests/test_recall.py`。
- **预期结果**：改写臂（`rewrite()` 问题+扩展词）召回率@10 不低于不改写臂，三种检索实现各自成立。
- **实测结果**：top_k=10、三实现各 30 组共 90 条：不改写 40/90（0.4444）→ 改写 90/90（1.0），全不低于。分实现：重叠 10/30、BM25 10/30、软匹配 20/30 均→30/30。**拆分**：仅补全 70/90，指代补全为主因、同义再补 20 条。**阴性对照**：改写臂换原问题不加词，90/90 排名同原问题臂、召回同 40/90 基线。**独立上界**：人工标注（不经仓库代码）90/90。**增益**：新增词元 286 个、30 组全 > 0；规则推导 30/30 与期望一致。
- **证据**：`recall-comparison.csv`/`.md`、`ac-states.log`。

### AC3 断言改写前后可见范围过滤条件完全相同

- **入口/输入**：`test_ac3_scope.py`、`retriever_stub.py`；`Scope`（站点+密级）由身份层给出。
- **操作**：`pytest tests/test_ac3_scope.py`。
- **预期结果**：同一 `Scope` 下改写前后过滤 SQL 一致；越权文档任何查询不可见。
- **实测结果**：99 用例通过、退出码 0；30/30 组改写前后 SQL 逐字一致；改写后候选恒为授权集子集；`d41`（site-c/contract）在任何查询下不可见。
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
| 用例总数 | 272（154 + 99 + 19） | `pytest-exitcodes.txt` |
| 退出码 | 0 / 0 / 0 | `pytest-exitcodes.txt` |
| Schema/回退 | 30/30；三类回退均触发 | `ac-states.log` |
| 召回@10 不改写/仅补全/补全+同义 | 40/90 → 70/90 → 90/90（三实现） | `recall-comparison.csv` |
| 过滤 SQL/版本号 | 30/30 且候选为授权子集；30/30 带 `prompt_version=kb.rewrite.v1` | `scope-invariance.log`、`l0-record-sample.json`|

## 4. AC × 承诺 × 产物 × 证据

| AC | 承诺 | 产物 | 证据 |
| --- | --- | --- | --- |
| AC1 | 过 Schema、失败与超时回退 | `schema.py`、`rewrite.py` | `test-rewrite.log`、`ac-states.log`|
| AC2 | 30 组召回率@10 不低于不改写 | `recall_compare.py`、`rule_answerer.py`、`retrievers.py` | `recall-comparison.csv`、`ac-states.log`|
| AC3 | 改写前后过滤条件相同 | `test_ac3_scope.py`、`Scope` | `scope-invariance.log`、`ac-states.log`|
| AC4 | 每条记录带版本号 | `log_record`、`RewriteLogger` | `l0-record-sample.json`、`test-rewrite.log`|

## 5. 复现校验说明

- 匿名（无 token）：仓库元信息与 `DELIVERY.md`、`ac-states.log`、`recall-comparison.md`、提示词、`rewrite.py` 均 200（`anon-access.log`）；远端 tree=本地 `HEAD^{tree}`。
- 干净 clone：空目录克隆后跑 `pytest`，272 passed、退出码 0、树干净。
- 证据口径：`ac-states.log` 五字段，实测数值。
- 改写只产检索查询，过滤由检索层按身份施加；检索只吃语料与查询词，标签仅事后判分。L0「不直接展示、不得外发」，只落本地 `runtime/`，仓库存脱敏样例。

## 6. 关键实现（自包含）

### 6.1 关键代码（符号均已定义）

```python
@dataclass
class RewriteResult:                      # 成功与回退同一类型
    standalone_question: str; keywords: List[str]; no_change: bool
    fallback_reason: Optional[str]; latency_ms: int; prompt_version: str
class GatewayTimeout(RewriteError): ...   # RewriteError 子类
class GatewayError(RewriteError): ...

def resolve_timeout_ms(): return int(os.environ.get('REWRITE_TIMEOUT_MS', DEFAULT_TIMEOUT_MS))
def load_prompt_version(p):               # 版本号读模板首行，不写死
    return _PROMPT_VERSION_RE.search(Path(p).read_text(encoding='utf-8')).group(1)
def validate_rewrite_output(payload):     # draft 2020-12 + 严格模型
    jsonschema.Draft202012Validator(REWRITE_SCHEMA).validate(payload)
    return RewriteOutput(**payload)       # Pydantic extra=forbid

MAX_INFLIGHT = GRAVEYARD_LIMIT = 8   # 在飞、挂起线程上限
SLOT_WAIT_MS = 50                   # 槽满最多等这一小段
_INFLIGHT = threading.BoundedSemaphore(MAX_INFLIGHT)
_HUNG = []                          # 错过截止的 worker，按存活裁剪

def call_with_deadline(gateway, prompt, timeout_ms):
    if prune_hung() >= GRAVEYARD_LIMIT:   # 上游不回，不再起线程
        raise GatewayTimeout('gateway calls abandoned without returning')
    deadline = time.monotonic() + timeout_ms / 1000.0
    if not _INFLIGHT.acquire(timeout=min(timeout_ms, SLOT_WAIT_MS) / 1000.0):
        raise GatewayTimeout('gateway call pool saturated')
    box = queue.Queue(maxsize=1)  # 只写一次，无跨线程读改写
    def worker():                 # 每次调用一个 daemon 线程
        try: box.put_nowait(('value', gateway.complete(prompt, timeout_ms=timeout_ms)))
        except BaseException as exc: box.put_nowait(('error', exc))
        finally: _INFLIGHT.release()  # 槽位存活到网关真正返回
    thread = threading.Thread(target=worker, name='kb-rewrite-gw', daemon=True)
    thread.start()
    thread.join(max(0.0, deadline - time.monotonic()))   # 本地守时
    if thread.is_alive():                              # 记账，真结束才裁掉
        with _HUNG_LOCK: _HUNG.append(thread)
        raise GatewayTimeout('gateway exceeded')
    kind, payload = box.get_nowait()
    if kind == 'error': raise payload   # 普通 raise，不用生成器表达式
    return payload

def _fallback(q, reason, ms, ver): return RewriteResult(q, [], False, reason, ms, ver)
```

**无共享池，挂起线程双重封顶**：`submit()` 排队会让第 9 个请求先阻塞，故每调用起 daemon 线程、调用方 `join(deadline)`。线程不可终止，故 `_INFLIGHT` 限在飞 8；错过截止者与 `_HUNG` 比对存活、满 8 即拒绝（直接回退），返回后清零。实测 24 次挂起在飞 ≤ 8（`test_hung_gateway_threads_are_hard_capped`）；连挂 10 次被拒、返回后归零（`test_abandoned_workers_are_bounded_and_pruned`）。

`rewrite()` 依次捕获 `GatewayTimeout/TimeoutError → 'timeout'`、`Exception → 'gateway_error'`、JSON/校验失败 `→ 'schema_invalid'`，都走 `_fallback` 并 `_note_fallback()`（`contextvars` 计数 + WARNING），不抛异常但不静默；延迟取 `max(0, ...)`。

### 6.2 对比口径：改写臂为何能提高召回

改写臂**走生产路径**：`derive_rewrite()` 直接调 `rewrite()`，渲染、守时、Schema 校验、同义词扩展全走模块；唯一替代品是「模型答案」，由 `rule_answerer.py` 按词表与历史推导，**不读 `expected`**（`test_comparison_never_reads_expected_labels`）。

两臂差别在「查询里有没有实体」：纯指代问题如「那它几点关门」不含场所词，未改写时必命中 0 篇；换成话题实体才有词可匹配，不是「改写+同义词 vs 原始」该同分的情形。证据：`explain_gain()` 统计新增词元合计 286 个、30 组全 > 0；`run_degenerate_control()` 换原问题不加词时 60/60 排名相同。

提示词模板（`prompts/kb_rewrite/v1.md`，首行为版本号）：

```markdown
prompt_version: kb.rewrite.v1
## 规则 只用最近 3 轮出现过的实体不臆造；通顺独立 2-200 码点；关键词 1-8 个
去重、每个 1-20 码点；已独立则原样返回；只输出一个 JSON 对象。
## 最近 3 轮对话 {history}   ## 同义词表（仅同层） {synonyms}   ## 当前问题 {question}
```

同义词表 `synonyms.yaml` 19 组同层词（节选）：`工位/座位/席位/办公位`、`会议室/洽谈室/会客室/洽谈间`、`容量/容纳人数/可容纳`、`收费/费用/价格`；不收上下位词。检索语料见 6.4；回退只计数，不改可见范围。

### 6.3 可见范围与改写解耦

```python
def build_scope_statement(scope, top_k=10):     # 只依赖 scope
    stmt = select(kb_doc.c.id, kb_doc.c.title).where(
        kb_doc.c.site_id.in_(sorted(scope.site_ids)))
    if scope.allowed_classes:
        stmt = stmt.where(kb_doc.c.classification.in_(sorted(scope.allowed_classes)))
    return stmt.limit(top_k)

def build_search_statement(query_text, scope, top_k=10):
    # 查询词只作绑定参数，同一 scope 下编译 SQL 恒定
    return build_scope_statement(scope, top_k).where(
        kb_doc.c.text.op('@@') == bindparam('rewrite_query', value=query_text))
```

AC3 判据：同一 `scope` 下不同查询编译出的 SQL 逐字相同；`rewrite()` 无 scope/site/classification 参数。


### 6.4 检索与对比的最小复现

语料 41 篇虚构文档（d01–d40 site-a/b，d41 site-c/contract 作越权对照），`CORPUS_ROWS` 见 `retriever_stub.py`；三实现同签名、只吃语料与查询：

```python
def rank(self, query, scope, terms=(), top_k=10):  # 同签名，元素为 doc id
    q = set(tokenize(query))
    for term in terms: q |= set(tokenize(term))    # 同义词扩展词
    scored = []
    for doc in CORPUS:
        if not scope.allows(doc): continue          # 可见范围只在检索层
        score = self._score(doc, q)                 # 交集计数；bm25 用 IDF
        if score > 0: scored.append((-score, doc['id']))
    scored.sort()
    return [doc_id for _, doc_id in scored[:top_k]]
```

`tokenize()` 取 ASCII 词、CJK 二元组与整段词；`recall_compare.py` 逐组调 `rewrite()`。

### 6.5 网关桩 `gw_stub.py`

```python
class GatewayStub:              # 承 154 用例：可编程应答/延迟/异常
    def complete(self, prompt, *, timeout_ms):
        if self.raise_timeout: raise GatewayTimeout('stub timeout')
        if self.raise_error:   raise GatewayError('stub error')
        if self.latency_ms:    time.sleep(self.latency_ms / 1000.0)
        if self._responder:    return self._responder(prompt, timeout_ms)
        return self._responses.pop(0)   # 无应答则视为网关故障

class RuleModelGateway(RulePrompter):   # 只替代「模型答案」，其余走生产路径
    pass                                # complete() 由 RulePrompter 提供（6.6）
```

`extract_current_question()` / `extract_history()` 只按模板定界切出问题与最近 3 轮，不参与改写决策。

### 6.6 规则应答器 `rule_answerer.py`（可复现，不读期望）

`answer(question, history)` 返回与模型同形的 JSON；`RulePrompter.complete(prompt, *, timeout_ms)` 是网关形状对象，只把渲染后提示词交给 `answer()`，换真实 S5-GW 客户端时被测模块不改。要点：

- 先行语只取名词组（`ACTION_GROUPS` 不作主语），优先扫最近一位 **user** 话，否则 assistant 话的地点词会串词。
- 费用类（收费/手续费/费用/价格）把紧邻的挂失/预约/预订/借阅并入实体：费用挂动作而非场所。
- 关键词 = 词表命中 + CJK 二元切片，去重 ≤6；`_sorted_terms()` 以 `(-len(t), t)` 排序，与哈希种子无关（`PYTHONHASHSEED=1/2/3` 下增益恒 286）。
- `answer()` 签名恰为 `(question, history)`，不接标签；现场比对 30/30（`test_rule_answerer_reproduces_every_expected_rewrite`）。

### 6.7 用例构成

272 = 154 + 99 + 19：test_rewrite 30×4 + 34（规则复现、生产路径、守时与挂起封顶、回退可观测）；test_ac3_scope 30×3 + 9；test_recall 19（阴对=基线、标签隔离、人工上界、臂隔离、增益、分母完整）。