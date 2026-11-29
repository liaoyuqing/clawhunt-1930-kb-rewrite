# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930【S3-KB-017】问题改写（多轮指代补全与同义词扩展）；ml/medium；platform_only
- 公开仓库：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite；HEAD 与远端 tree 哈希一致

交付物清单：

1. 改写模块 `api/app/kb/`：`schema.py`、`rewrite.py`、`synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行 `prompt_version: kb.rewrite.v1`）
3. 30 组虚构多轮样例与期望：`tests/fixtures/rewrite/s01.json`…`s30.json`
4. 测试：`tests/test_rewrite.py`、`test_ac3_scope.py`、`test_recall.py`
5. 对比报告与证据（`docs/checks/`）：`recall-comparison.md`/`.csv`、`ac-states.log`、`pytest-exitcodes.txt`、三份日志与脱敏 L0 样例

## 1. 依赖与运行环境

- 运行环境：Python 3.11.9、pytest 8.3.4（实测）。
- 依赖（`requirements.txt`，实测可装）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 运行：`pip install -r requirements.txt`；`python -m pytest tests -q`；`python scripts/run_checks.py` 重建 `docs/checks/` 全部证据。

**模型网关（如实）**：本环境未连通 S5-GW，测试用桩 `gw_stub.py`；调用点固定为 `gateway.complete(prompt, timeout_ms=...)`，超时（默认 800 ms，`REWRITE_TIMEOUT_MS` 可覆盖）与回退为生产形态。

**账号与权限**：无外部账号与境外数据 SDK；样例语料均虚构。

## 2. 逐条复现

### AC1 输出全部通过 JSON Schema 校验，校验失败与超时都走回退

- **入口 / 输入**：`schema.py`（draft 2020-12，`additionalProperties=false`）与 `rewrite.py`；30 组输出 + 4 类异常网关。
- **操作**：仓库根 `python -m pytest tests/test_rewrite.py`。
- **预期结果**：30/30 过校验；校验失败 / 超时 / 网关异常分别回退 `schema_invalid`、`timeout`、`gateway_error`，回退返回原问题 + 空关键词、不抛异常。
- **实测结果**：151 用例通过、退出码 0；30/30 过校验；三类回退均触发；挂起网关在 40 ms 截止下毫秒级回退；槽满直接拒绝；断言确认网关运行期间恒占一槽、跑完归还、不泄漏。
- **证据文件**：`test-rewrite.log`、`ac-states.log`、`pytest-exitcodes.txt`。

### AC2 30 组样例上使用改写后的检索召回率@10 不低于不改写

- **入口 / 输入**：`recall_compare.py`、`rule_rewriter.py`（6.5）、`retrievers.py`（重叠与 BM25）、`retriever_stub.py`（41 篇虚构语料）；30 组样例。
- **操作**：`python -m pytest tests/test_recall.py`。
- **预期结果**：改写臂（`rewrite()` 推导的问题 + 扩展关键词）召回率@10 不低于不改写臂，两实现各自成立。
- **实测结果**：top_k=10、两实现各 30 组，交付口径（补全后问题 + 扩展关键词）30/30 vs 不改写 10/30，60 条全不低于，召回率 0.3333 → 1.0。**逐步拆开**：仅补全不带扩展词 22/30，说明指代补全是主因、同义扩展再补 8 组；**分类别**（每类含两实现）指代 6/30 → 30/30、同义 4/20 → 20/20、不变 10/10 → 10/10（不变类 20 条记录全在 60 行分母内）。**阴性对照**：改写输入换成原问题且不加词，60/60 组两臂排名完全相同。**增益归因**：新增词元 286 个、30 组全 > 0。推导 30/30 与期望一致，期望仅作事后判定。
- **证据文件**：`recall-comparison.csv`、`recall-comparison.md`、`ac-states.log`。

### AC3 测试断言改写前后可见范围过滤条件完全相同

- **入口/输入**：`test_ac3_scope.py`、`retriever_stub.py`；`Scope`（站点集合 + 允许密级）由身份层给出。
- **操作**：`python -m pytest tests/test_ac3_scope.py`。
- **预期结果**：同一 `Scope` 下改写前后过滤 SQL 文本完全一致；越权文档任意查询不可见。
- **实测结果**：96 个用例通过、退出码 0；30/30 组改写前后 SQL 文本逐字一致；越权文档 `d41`（site-c / contract）在 3 组查询下均不可见。
- **证据文件**：`scope-invariance.log`、`ac-states.log`。

### AC4 每条改写记录都带提示词版本号

- **入口 / 输入**：`RewriteResult.log_record` 与 `RewriteLogger`；输入 30 组改写结果。
- **操作**：`python -m pytest tests/test_rewrite.py`。`RewriteLogger.record()` 以 JSONL 追加写 L0 复核队列（路径调用方注入）；测试实例写 `runtime/`（已 gitignore），仓库另存脱敏样例。
- **预期结果**：每条记录均含 `prompt_version`，级别 L0，`not_for_display=True`，且不含原始对话历史。
- **实测结果**：30/30 条带 `prompt_version=kb.rewrite.v1`；L0 与 `not_for_display=True` 各 30 条；记录无历史原文片段。
- **证据文件**：`l0-record-sample.json`、`test-rewrite.log`、`ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据文件 |
| --- | --- | --- |
| 测试用例总数 | 262（151 + 96 + 15） | `pytest-exitcodes.txt` |
| 三组 pytest 退出码 | 0 / 0 / 0 | `pytest-exitcodes.txt` |
| Schema 校验 / 回退覆盖 | 30/30；三类回退均触发 | `ac-states.log` |
| 召回率@10 不改写/仅补全/补全+同义 | 20/60 → 44/60 → 60/60（两实现同） | `recall-comparison.csv` |
| 过滤 SQL 一致 / 记录带版本号 | 30/30；30/30 带 `prompt_version=kb.rewrite.v1`（真实记录不入库） | `scope-invariance.log`、`l0-record-sample.json` |

## 4. AC × 承诺 × 产物 × 证据

| AC | 提案承诺 | 实际产物 | 证据路径 |
| --- | --- | --- | --- |
| AC1 | 输出过 Schema；校验失败与超时回退 | `schema.py`、`rewrite.py` + 回退测试 | `docs/checks/test-rewrite.log`、`docs/checks/ac-states.log` |
| AC2 | 30 组样例改写后召回率@10 不低于不改写 | `recall_compare.py`、`rule_rewriter.py`、`retrievers.py`、`recall-comparison.md` | `docs/checks/recall-comparison.csv`、`docs/checks/ac-states.log` |
| AC3 | 改写前后可见范围过滤条件完全相同 | `tests/test_ac3_scope.py`、检索桩 `Scope` 过滤 | `docs/checks/scope-invariance.log`、`docs/checks/ac-states.log` |
| AC4 | 每条改写记录带提示词版本号 | `RewriteResult.log_record`、`RewriteLogger`、`l0-record-sample.json` | `docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log` |

## 5. 复现校验说明

- 匿名访问：仓库页与 `DELIVERY.md`、`ac-states.log`、`recall-comparison.md` 均 200、标 Public。
- 远端一致：`git/ref/heads/main` 的 tree 哈希与本地 `HEAD^{tree}` 相同；57 个 blob 逐一比对，0 差异。
- 干净 clone：克隆到空目录跑 `pytest`，262 passed、退出码 0，`git status` 干净。
- 证据口径：`ac-states.log` 字段为 `AC编号｜状态项｜期望值｜实测值｜证据文件`，数值由 `run_checks.py` 现算。
- 改写只产检索查询：过滤由检索层按身份施加；检索只吃语料与查询词，标签仅事后判分。
- L0 记录按「不直接展示、不得外发」只落本地 `runtime/`，仓库仅放脱敏样例。

## 6. 关键实现（自包含）

### 6.1 关键代码（与仓库一致，符号均已定义）

`api/app/kb/rewrite.py` 顶部导入 `threading`，并定义结果对象、异常基类与本地守时：

```python
@dataclass
class RewriteResult:                      # 回退与成功共用同一结果类型
    standalone_question: str
    keywords: List[str]
    no_change: bool
    fallback_reason: Optional[str]
    latency_ms: int
    prompt_version: str

class RewriteError(Exception): ...
class GatewayTimeout(RewriteError): ...
class GatewayError(RewriteError): ...

MAX_INFLIGHT = 8          # 线程硬上限；线程不可终止，只能限量
_INFLIGHT = threading.BoundedSemaphore(MAX_INFLIGHT)

def call_with_deadline(gateway, prompt, timeout_ms):
    if not _INFLIGHT.acquire(blocking=False):      # 槽满即拒绝，不排队
        raise GatewayTimeout('gateway call pool saturated')
    outcome = {}
    def worker():                                  # 每次调用一个 daemon 线程
        try:
            outcome['value'] = gateway.complete(prompt, timeout_ms=timeout_ms)
        except BaseException as exc:
            outcome['error'] = exc
        finally:
            _INFLIGHT.release()                   # 槽位存活到网关真正返回为止
    thread = threading.Thread(target=worker, name='kb-rewrite-gw', daemon=True)
    thread.start()
    thread.join(timeout_ms / 1000.0)              # 本地守时，不依赖网关配合
    if thread.is_alive():
        raise GatewayTimeout('gateway exceeded')
    if 'error' in outcome:
        raise outcome['error']
    return outcome['value']

def _fallback(question, reason, latency_ms, prompt_version):   # 原问题 + 空关键词
    return RewriteResult(question, [], False, reason, latency_ms, prompt_version)
```

**无共享线程池**：带 `submit()` 排队时第 9 个请求会先阻塞，800 ms 上限就名不副实；故每次调用现场起 daemon 线程、调用方 `join(timeout)`，没有可排队的队列，超时判定先于任何等待。线程不可从外部终止，故 `_INFLIGHT` 封顶 8，槽位由工作线程在网关真正返回时释放。

`rewrite()` 由 `load_prompt_version()` 读模板首行版本号（不写死），`resolve_timeout_ms()` 取 800 ms 或 `REWRITE_TIMEOUT_MS`；依次 `except GatewayTimeout / TimeoutError → 'timeout'`、`except Exception → 'gateway_error'`、`json.loads` 或 `validate_rewrite_output` 失败 `→ 'schema_invalid'`，三条路径都调 `_fallback` 并 `_note_fallback()`（`contextvars` 计数 + WARNING 日志），回退不抛异常但不静默。延迟取 `max(0, ...)`。Schema 必填 `standalone_question`（2–200 码点）与 `keywords`（1–8 项去重、每项 1–20 码点），`additionalProperties=false`。

### 6.2 对比口径：改写臂为何能提高召回

改写臂**走生产路径**：`derive_rewrite()` 直接调 `rewrite()`，渲染提示词、守时、Schema 校验、同义词扩展全走模块；唯一替代品是「模型答案」，由 `rule_rewriter.py` 按 `synonyms.yaml` 与对话历史推导，**不读 `expected`**（对应测试 `test_comparison_never_reads_expected_labels`）。

两臂差别就在「查询里有没有实体」：纯指代问题如「那它几点关门」不含场所词，未改写时算不出交集，必命中 0 篇；把代词换成话题实体后才有词可匹配。这不是「改写+同义词 vs 原始」该同分的情形：差别源自原始查询缺实体，不是同义词本身。证据：`explain_gain()` 逐组统计新增词元，30 组合计 286 个且全部 > 0；`run_degenerate_control()` 把改写臂输入换成原问题且不加词，60/60 组两臂排名完全相同，故差异确实由改写产生。

提示词模板（`prompts/kb_rewrite/v1.md`，版本号在首行）：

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

同义词表 `synonyms.yaml` 共 19 组同层词（节选）：`工位/座位/席位/办公位`、`会议室/洽谈室/会客室/洽谈间`、`容量/容纳人数/可容纳`、`收费/费用/价格`；不收上下位词。检索与语料见 6.4。改写失败只回退并计数，不改可见范围。

### 6.3 可见范围与改写解耦

```python
def build_scope_statement(scope, top_k=10):        # 只依赖 scope
    stmt = select(kb_doc.c.id, kb_doc.c.title).where(
        kb_doc.c.site_id.in_(sorted(scope.site_ids)))
    if scope.allowed_classes:
        stmt = stmt.where(kb_doc.c.classification.in_(sorted(scope.allowed_classes)))
    return stmt.limit(top_k)

def build_search_statement(query_text, scope, top_k=10):
    # 查询词只作绑定参数，故同一 scope 下编译出的 SQL 文本恒定
    return build_scope_statement(scope, top_k).where(
        kb_doc.c.text.op('@@') == bindparam('rewrite_query', value=query_text))
```

AC3 判据即「同一 `scope` 下不同查询编译出的 SQL 逐字相同」；`rewrite()` 无 scope/site/classification 参数。


### 6.4 检索与对比的最小复现（AC2 可离线跑）

语料 41 篇虚构文档（d01–d40 属 site-a/site-b，d41 属 site-c/contract 作越权对照），每条 `(id, site, 密级, 标题, 正文)` 由 `tests/fixtures/retriever_stub.py` 的 `CORPUS_ROWS` 给出，可逐条核对。检索两个实现签名与返回一致（元素为 doc id），只吃语料与查询词：

```python
def rank(self, query, scope, terms=(), top_k=10):   # 两个实现同一签名，元素为 doc id
    q = set(tokenize(query))
    for term in terms:                     # 同义词扩展词
        q |= set(tokenize(term))
    scored = []
    for doc in CORPUS:
        if not scope.allows(doc):          # 可见范围只在检索层判定
            continue
        score = self._score(doc, q)        # overlap 数交集；bm25 用 IDF 与长度归一
        if score > 0:
            scored.append((-score, doc['id']))
    scored.sort()
    return [doc_id for _, doc_id in scored[:top_k]]

class RuleModelGateway:                     # 只替代「模型答案」，其余走生产路径
    def complete(self, prompt, *, timeout_ms):
        q = extract_current_question(prompt)   # 从渲染后的提示词取回当前问题
        h = extract_history(prompt)            # 与最近 3 轮
        return json.dumps(rewrite_offline(q, h))
```

`tokenize()` 取 ASCII 词、CJK 二元组与整段词（词表项在长句里也能一次命中）。对比脚本 `recall_compare.py` 逐组调 `rewrite()` 推导查询，对两实现各跑 30 组并输出 CSV 与 Markdown；均为纯函数，无随机无网络。

### 6.5 规则改写器（可现场复现，不读期望值）

- 规则：代词（这个/那个/它/那儿/该…）换为最近 user 话的话题实体；费用/押金把挂失/预约/预订/借阅并入实体；关键词取词表命中项 + CJK 二元切片（≤6）。`topic_entity()` 先扫 user 轮，`ACTION_GROUP_IDS`（booking…fee）不作代词主语，`_entities()` 以 `(-len(t), t)` 排序，故结果与哈希种子无关（`PYTHONHASHSEED=1/2/3` 下增益恒为 286）。

规则只读历史、`synonyms.yaml` 与当前问题；`test_rule_rewriter_reproduces_every_expected_rewrite` 现场比对 30/30，期望值非答案库。

### 6.6 用例构成

262 = 151 + 96 + 15：test_rewrite 30×4 + 31（规则复现、生产路径、标签独立、无池守时、槽位不泄漏、回退可观测）；test_ac3_scope 30×3 + 6；test_recall 15（阴性对照、增益来源、分类别、中段臂、分母完整）。