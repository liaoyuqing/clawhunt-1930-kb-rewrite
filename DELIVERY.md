# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930【S3-KB-017】问题改写（指代+同义扩展）；ml/medium
- 公开仓库：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite；本地 HEAD 与远端 tree 哈希一致

交付物清单：

1. 改写模块 `api/app/kb/`：`schema.py`、`rewrite.py`、`synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行版本号）
3. 30 组虚构多轮样例与期望：`tests/fixtures/rewrite/s01.json`…`s30.json`
4. 测试：`tests/test_rewrite.py`、`test_ac3_scope.py`、`test_recall.py`
5. 证据（`docs/checks/`）：对比报告 `.md`/`.csv`、`ac-states.log`、`pytest-exitcodes.txt`、日志与脱敏 L0 样例

## 1. 依赖与运行环境

- 环境：Python 3.11.9、pytest 8.3.4（实测）。
- 依赖（`requirements.txt`）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 运行：`pip install -r requirements.txt`；`pytest tests -q`；`python scripts/run_checks.py` 重建证据。

**模型网关（如实）**：本环境未连通 S5-GW，测试用桩 `gw_stub.py`（6.5）；调用点 `gateway.complete(prompt, timeout_ms=...)`，超时与回退为生产形态。

**账号权限**：无外部账号与境外 SDK；数据全虚构。

## 2. 逐条复现

### AC1 输出全过 Schema 校验，校验失败与超时都回退

- **入口/输入**：`schema.py`（draft 2020-12，`additionalProperties=false`）、`rewrite.py`；30 组输出+4 类异常网关。
- **操作**：`pytest tests/test_rewrite.py`。
- **预期结果**：30/30 过校验；失败/超时/网关异常各回退 `schema_invalid`、`timeout`、`gateway_error`，均返回原问题+空词不抛异常。
- **实测结果**：153 用例通过、退出码 0；30/30 过校验；三类回退均触发；挂起网关 40 ms 截止下毫秒级回退；槽满有界等待后拒绝；断言确认运行期恒占一槽、跑完归还。
- **证据**：`test-rewrite.log`、`ac-states.log`、`pytest-exitcodes.txt`。

### AC2 30 组样例改写后召回率@10 不低于不改写

- **入口/输入**：`recall_compare.py`、`rule_rewriter.py`（6.5）、`retrievers.py`（重叠/BM25）、`retriever_stub.py`（41 篇语料）；30 组样例。
- **操作**：`pytest tests/test_recall.py`。
- **预期结果**：改写臂（`rewrite()` 问题+扩展关键词）召回率@10 不低于不改写臂，两实现各成立。
- **实测结果**：top_k=10、两实现各 30 组，交付口径（补全后问题+扩展词）30/30 vs 不改写 10/30，60 条全不低于，召回率 0.3333 → 1.0。**拆分**：仅补全 22/30，指代补全为主因、同义扩展再补 8 组；**分类别**指代 6/30 → 30/30、同义 4/20 → 20/20、不变 10/10 → 10/10（不变类 20 条仍在分母内）。**阴性对照**：改写臂换成原问题不加词，60/60 排名与原问题臂相同、召回同为 20/60 基线，故增益来自改写。**独立上界**：取人工标注（不经仓库代码）同为 60/60。**增益归因**：新增词元 286 个、30 组全 > 0；推导 30/30 与期望一致，期望仅事后判定。
- **证据**：`recall-comparison.csv`/`.md`、`ac-states.log`。

### AC3 断言改写前后可见范围过滤条件完全相同

- **入口/输入**：`test_ac3_scope.py`、`retriever_stub.py`；`Scope`（站点+允许密级）由身份层给出。
- **操作**：`pytest tests/test_ac3_scope.py`。
- **预期结果**：同一 `Scope` 下改写前后过滤 SQL 一致；越权文档任意查询不可见。
- **实测结果**：96 用例通过、退出码 0；30/30 组改写前后 SQL 逐字一致；越权文档 `d41`（site-c/contract）3 组查询均不可见。
- **证据**：`scope-invariance.log`、`ac-states.log`。

### AC4 每条改写记录带提示词版本号

- **入口/输入**：`log_record`、`RewriteLogger`；输入 30 组结果。
- **操作**：`pytest tests/test_rewrite.py`。`RewriteLogger.record()` 以 JSONL 追加写 L0 队列（路径调用方注入）；测试写已 gitignore 的 `runtime/`，仓库存脱敏样例。
- **预期结果**：每条记录含 `prompt_version`、L0、`not_for_display=True`，不含历史原文。
- **实测结果**：30/30 带 `prompt_version=kb.rewrite.v1`；L0、`not_for_display=True` 各 30 条；无历史原文。
- **证据**：`l0-record-sample.json`、`test-rewrite.log`、`ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据 |
| --- | --- | --- |
| 测试用例总数 | 267（153 + 96 + 18） | `pytest-exitcodes.txt` |
| 三组退出码 | 0 / 0 / 0 | `pytest-exitcodes.txt` |
| Schema/回退覆盖 | 30/30；三类回退均触发 | `ac-states.log` |
| 召回率@10 不改写/仅补全/补全+同义 | 20/60 → 44/60 → 60/60（两实现同） | `recall-comparison.csv` |
| 过滤 SQL/记录带版本 | 30/30；30/30 带 `prompt_version=kb.rewrite.v1`（真实记录不入库） | `scope-invariance.log`、`l0-record-sample.json` |

## 4. AC × 承诺 × 产物 × 证据

| AC | 承诺 | 产物 | 证据 |
| --- | --- | --- | --- |
| AC1 | 过 Schema、失败与超时回退 | `schema.py`、`rewrite.py` | `test-rewrite.log`、`ac-states.log` |
| AC2 | 30 组召回率@10 不低于不改写 | `recall_compare.py`、`rule_rewriter.py`、`retrievers.py` | `recall-comparison.csv`、`ac-states.log` |
| AC3 | 改写前后过滤条件相同 | `test_ac3_scope.py`、`Scope` | `scope-invariance.log`、`ac-states.log` |
| AC4 | 每条记录带版本号 | `log_record`、`RewriteLogger` | `l0-record-sample.json`、`test-rewrite.log` |

## 5. 复现校验说明

- 匿名访问：仓库页、`DELIVERY.md`、`ac-states.log`、`recall-comparison.md` 均 200、Public；远端 main 的 tree = 本地 `HEAD^{tree}`，57 个 blob 逐一比对 0 差异。
- 干净 clone：克隆到空目录跑 `pytest`，267 passed、退出码 0、`git status` 干净。
- 证据口径：`ac-states.log` 五字段 `AC编号｜状态项｜期望值｜实测值｜证据文件`，数值现算。
- 改写只产检索查询，过滤由检索层按身份施加；检索只吃语料与查询词，标签仅事后判分。
- L0 记录按「不直接展示、不得外发」只落本地 `runtime/`，仓库仅脱敏样例。

## 6. 关键实现（自包含）

### 6.1 关键代码（符号均已定义）

```python
@dataclass
class RewriteResult:                        # 成功与回退同一类型
    standalone_question: str; keywords: List[str]; no_change: bool
    fallback_reason: Optional[str]; latency_ms: int; prompt_version: str
class GatewayTimeout(RewriteError): ...     # RewriteError 子类
class GatewayError(RewriteError): ...

def resolve_timeout_ms(): return int(os.environ.get('REWRITE_TIMEOUT_MS', DEFAULT_TIMEOUT_MS))
def load_prompt_version(p):                  # 版本号读模板首行，不写死
    return _PROMPT_VERSION_RE.search(Path(p).read_text(encoding='utf-8')).group(1)
def validate_rewrite_output(payload):        # schema.py：draft 2020-12 + 严格模型
    jsonschema.Draft202012Validator(REWRITE_SCHEMA).validate(payload)
    return RewriteOutput(**payload)          # Pydantic extra=forbid

MAX_INFLIGHT = 8          # 线程硬上限；线程不可终止，只能限量
SLOT_WAIT_MS = 50         # 槽满时最多等这一小段，不影响 800 ms 上限
_INFLIGHT = threading.BoundedSemaphore(MAX_INFLIGHT)

def call_with_deadline(gateway, prompt, timeout_ms):
    deadline = time.monotonic() + timeout_ms / 1000.0
    if not _INFLIGHT.acquire(timeout=min(timeout_ms, SLOT_WAIT_MS) / 1000.0):
        raise GatewayTimeout('gateway call pool saturated')
    box = queue.Queue(maxsize=1)          # 只写一次的队列，无跨线程读改写
    def worker():                         # 每次调用一个 daemon 线程
        try: box.put_nowait(('value', gateway.complete(prompt, timeout_ms=timeout_ms)))
        except BaseException as exc: box.put_nowait(('error', exc))
        finally: _INFLIGHT.release()      # 槽位存活到网关真正返回为止
    thread = threading.Thread(target=worker, name='kb-rewrite-gw', daemon=True)
    thread.start()
    thread.join(max(0.0, deadline - time.monotonic()))   # 本地守时，不依赖网关
    if thread.is_alive(): raise GatewayTimeout('gateway exceeded')
    kind, payload = box.get_nowait()
    return payload if kind == 'value' else (_ for _ in ()).throw(payload)


def _fallback(q, reason, ms, ver): return RewriteResult(q, [], False, reason, ms, ver)  # 原问题+空词
```

**无共享线程池，线程可封顶**：带 `submit()` 排队时第 9 个请求先阻塞，800 ms 上限名不副实；故每调用起 daemon 线程、调用方 `join(deadline)`，无可排队队列。线程不可终止，故 `_INFLIGHT` 封顶 8、槽位在网关真正返回时释放；daemon 不阻止进程退出。槽满等待有界（≤50 ms），结果经只写一次队列交付。实测 24 次挂起调用后线程数仍 ≤ 8（`test_hung_gateway_threads_are_hard_capped`）。

`rewrite()` 依次 `except GatewayTimeout/TimeoutError → 'timeout'`、`except Exception → 'gateway_error'`、`json.loads` 或校验失败 `→ 'schema_invalid'`，三条都走 `_fallback` 并 `_note_fallback()`（`contextvars` 计数 + WARNING），回退不抛异常但不静默；延迟取 `max(0, ...)`。

### 6.2 对比口径：改写臂为何能提高召回

改写臂**走生产路径**：`derive_rewrite()` 直接调 `rewrite()`，渲染、守时、Schema 校验、同义词扩展全走模块；唯一替代品是「模型答案」，由 `rule_rewriter.py` 按词表与历史推导，**不读 `expected`**（`test_comparison_never_reads_expected_labels`）。

两臂差别在「查询里有没有实体」：纯指代问题如「那它几点关门」不含场所词，未改写时算不出交集、必命中 0 篇；换成话题实体后才有词可匹配。这不是「改写+同义词 vs 原始」该同分的情形：差别源自原始查询缺实体。证据：`explain_gain()` 统计新增词元 30 组合计 286 个且全 > 0；`run_degenerate_control()` 换成原问题不加词时 60/60 排名相同。

提示词模板（`prompts/kb_rewrite/v1.md`，首行为版本号）：

```markdown
prompt_version: kb.rewrite.v1
## 任务 结合最近对话把当前问题补全为独立检索问题，并给出检索关键词。
## 规则 1 只用最近 3 轮出现过的实体，不臆造；2 通顺独立、2-200 码点；
3 关键词 1-8 个去重、每个 1-20 码点；4 已独立则原样返回；5 只输出一个 JSON 对象。
## 最近 3 轮对话
{history}
## 同义词表（仅同层扩展）
{synonyms}
## 当前问题
{question}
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

AC3 判据：「同一 `scope` 下不同查询编译出的 SQL 逐字相同」；`rewrite()` 无 scope/site/classification 参数。


### 6.4 检索与对比的最小复现（离线可跑）

语料 41 篇虚构文档（d01–d40 site-a/b，d41 site-c/contract 作越权对照），`(id, site, 密级, 标题, 正文)` 见 `retriever_stub.py` 的 `CORPUS_ROWS`；两实现同签名、只吃语料与查询词：

```python
def rank(self, query, scope, terms=(), top_k=10):   # 两个实现同一签名，元素为 doc id
    q = set(tokenize(query))
    for term in terms: q |= set(tokenize(term))     # 同义词扩展词
    scored = []
    for doc in CORPUS:
        if not scope.allows(doc): continue           # 可见范围只在检索层判定
        score = self._score(doc, q)                  # 交集计数；bm25 用 IDF+长度归一
        if score > 0: scored.append((-score, doc['id']))
    scored.sort()
    return [doc_id for _, doc_id in scored[:top_k]]

```

`tokenize()` 取 ASCII 词、CJK 二元组与整段词。`recall_compare.py` 逐组调 `rewrite()`、两实现各 30 组，输出 CSV 与 Markdown；纯函数、无随机无网络。

### 6.5 网关桩 `tests/fixtures/gw_stub.py`

```python
class GatewayStub:                      # 承 153 个用例：可编程线索/延迟/异常
    def complete(self, prompt, *, timeout_ms):
        if self.raise_timeout: raise GatewayTimeout('stub timeout')
        if self.raise_error:   raise GatewayError('stub error')
        if self.latency_ms:    time.sleep(self.latency_ms / 1000.0)
        if self._responder:    return self._responder(prompt, timeout_ms)
        return self._responses.pop(0)     # 无应答则视为网关故障

class RuleModelGateway:                 # 只替代「模型答案」，其余走生产路径
    def complete(self, prompt, *, timeout_ms):
        q = extract_current_question(prompt)   # 从渲染后提示词取回当前问题
        h = extract_history(prompt)            # 与最近 3 轮
        return json.dumps(rewrite_offline(q, h))
```

### 6.6 规则改写器（现场可复现，不读期望）

- 规则：代词（这个/那个/它/那儿/该…）换为最近 user 话的话题实体；费用/押金把挂失/预约/预订/借阅并入实体；关键词取词表命中项 + CJK 二元切片（≤6）。`topic_entity()` 先扫 user 轮，`ACTION_GROUP_IDS`（booking…fee）不作代词主语；`_entities()` 以 `(-len(t), t)` 排序，与哈希种子无关（`PYTHONHASHSEED=1/2/3` 下增益恒 286）。只读历史、词表与当前问题；`test_rule_rewriter_reproduces_every_expected_rewrite` 现场比对 30/30。

### 6.7 用例构成

267 = 153 + 96 + 18：test_rewrite 30×4 + 33（规则复现、生产路径、无池守时、有界等待、线程封顶、回退可观测）；test_ac3_scope 30×3 + 6；test_recall 18（阴对=基线、标签隔离、人工上界、增益、分类别、中段臂、分母完整）。