# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930【S3-KB-017】会员空间平台 · 问题改写（多轮指代补全与同义词扩展）；ml / medium；platform_only；返修 0/3
- 公开仓库：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite；main 分支 HEAD 与远端 tree 哈希一致、工作区干净

交付物清单：

1. 改写模块（`api/app/kb/`）：`schema.py`、`rewrite.py`、`synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行 `prompt_version: kb.rewrite.v1`）
3. 30 组虚构多轮样例与期望结果：`tests/fixtures/rewrite/s01.json`…`s30.json`
4. 测试：`tests/test_rewrite.py`、`test_ac3_scope.py`、`test_recall.py`
5. 对比报告与机器可读证据（`docs/checks/`）：`recall-comparison.md`/`.csv`、`ac-states.log`、`pytest-exitcodes.txt`、三份 pytest 日志、`l0-record-sample.json`

## 1. 依赖与运行环境

- 运行环境：Python 3.11.9、pytest 8.3.4（实测）。
- 依赖（`requirements.txt`）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 运行：`pip install -r requirements.txt` 后 `python -m pytest tests -q`（全量）；`python scripts/run_checks.py` 跑三组 pytest 并重建 `docs/checks/` 全部证据。

**模型网关（如实）**：本环境未连通 S5-GW，测试用桩 `gw_stub.py`。调用点固定为 `gateway.complete(prompt, timeout_ms=...)`；超时（默认 800 ms，`REWRITE_TIMEOUT_MS` 可覆盖）与回退均为生产形态，接真实网关只需注入同接口实现。

**账号与权限**：无外部账号、无境外数据 SDK；样例与语料均虚构，不含真实个人、机构或主体信息。

## 2. 逐条复现

### AC1 输出全部通过 JSON Schema 校验，校验失败与超时都走回退

- **入口 / 输入**：`schema.py`（`REWRITE_SCHEMA`，draft 2020-12，`additionalProperties=false`）与 `rewrite.py`；30 组样例输出 + 4 类异常网关（非法 JSON、Schema 不合法、超时、网关异常）。
- **操作**：仓库根 `python -m pytest tests/test_rewrite.py`。
- **预期结果**：30/30 组过校验；校验失败 / 超时 / 网关异常分别回退 `schema_invalid`、`timeout`、`gateway_error`，回退返回原问题 + 空关键词且不抛异常。
- **实测结果**：146 用例通过、退出码 0；30/30 过校验；三类回退均触发；挂起网关（睡眠 2 s）在 100 ms 截止下毫秒级回退，池满时直接拒绝而非排队。
- **证据文件**：`test-rewrite.log`、`ac-states.log`、`pytest-exitcodes.txt`。

### AC2 30 组样例上使用改写后的检索召回率@10 不低于不改写

- **入口 / 输入**：`recall_compare.py`（对比）、`rule_rewriter.py`（规则答案）、`retrievers.py`（重叠与 BM25）、`retriever_stub.py`（41 篇虚构语料）；30 组样例。
- **操作**：`python -m pytest tests/test_recall.py`。
- **预期结果**：改写臂（`rewrite()` 推导的问题 + 扩展关键词）召回率@10 不低于不改写臂，两实现各自成立。
- **实测结果**：top_k=10、两实现各 30 组，改写 30/30 vs 不改写 10/30（重叠与 BM25 皆然），60 条全不低于，召回率 0.3333 → 1.0；推导 30/30 与期望一致，期望仅作事后判定。
- **证据文件**：`recall-comparison.csv`、`recall-comparison.md`、`ac-states.log`。

### AC3 测试断言改写前后可见范围过滤条件完全相同

- **入口 / 输入**：`test_ac3_scope.py` 与 `retriever_stub.py`；`Scope`（站点集合 + 允许密级）由身份层给出。
- **操作**：`python -m pytest tests/test_ac3_scope.py`。
- **预期结果**：同一 `Scope` 下改写前后编译出的过滤 SQL 文本完全一致；越权文档任意查询都不可见。
- **实测结果**：96 个用例通过、退出码 0；30/30 组改写前后 SQL 文本逐字一致；越权文档 `d41`（site-c / contract）在 3 组查询下均不可见。
- **证据文件**：`scope-invariance.log`、`ac-states.log`。

### AC4 每条改写记录都带提示词版本号

- **入口 / 输入**：`RewriteResult.log_record` 与 `RewriteLogger`；输入 30 组改写结果。
- **操作**：`python -m pytest tests/test_rewrite.py`。`RewriteLogger.record()` 以 JSONL 追加写 L0 复核队列（每行一条，路径由调用方注入，生产接队列存储）；测试实例写 `runtime/`（`.gitignore` 排除，含问句故不公开），仓库另存脱敏样例 `l0-record-sample.json`。
- **预期结果**：每条记录均含 `prompt_version`，级别 L0，`not_for_display=True`，且不含原始对话历史。
- **实测结果**：30/30 条带 `prompt_version=kb.rewrite.v1`；L0 与 `not_for_display=True` 各 30 条；记录无历史原文片段。
- **证据文件**：`l0-record-sample.json`、`test-rewrite.log`、`ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据文件 |
| --- | --- | --- |
| 测试用例总数 | 252（146 + 96 + 10） | `pytest-exitcodes.txt` |
| 三组 pytest 退出码 | 0 / 0 / 0 | `pytest-exitcodes.txt` |
| Schema 校验 / 回退覆盖 | 30/30；三类回退均触发 | `ac-states.log` |
| 召回率@10 改写/不改写 | 60/60 vs 20/60（两实现均 30/30 vs 10/30） | `recall-comparison.csv` |
| 过滤 SQL 一致 / 记录带版本号 | 30/30；30/30 带 `prompt_version=kb.rewrite.v1`（真实记录不入库） | `scope-invariance.log`、`l0-record-sample.json` |

## 4. AC × 提案承诺 × 实际产物 × 证据路径

| AC | 提案承诺 | 实际产物 | 证据路径 |
| --- | --- | --- | --- |
| AC1 | 输出过 Schema；校验失败与超时回退 | `schema.py`、`rewrite.py` + 回退测试 | `docs/checks/test-rewrite.log`、`docs/checks/ac-states.log` |
| AC2 | 30 组样例改写后召回率@10 不低于不改写 | `recall_compare.py`、`rule_rewriter.py`、`retrievers.py`、`recall-comparison.md` | `docs/checks/recall-comparison.csv`、`docs/checks/ac-states.log` |
| AC3 | 改写前后可见范围过滤条件完全相同 | `tests/test_ac3_scope.py`、检索桩 `Scope` 过滤 | `docs/checks/scope-invariance.log`、`docs/checks/ac-states.log` |
| AC4 | 每条改写记录带提示词版本号 | `RewriteResult.log_record`、`RewriteLogger`、`l0-record-sample.json` | `docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log` |

## 5. 复现校验说明

- 匿名可访问性：不带凭据 GET 仓库页与 `DELIVERY.md`、`ac-states.log`、`recall-comparison.md` 网页视图均 200，标为 Public。
- 远端一致性：`git/ref/heads/main` 的 tree 哈希与本地 `HEAD^{tree}` 相同；57 个 blob 逐一比对字节与哈希，0 差异。
- 干净 clone：克隆本地副本到空目录执行 `python -m pytest tests`，252 passed、退出码 0，工作区无未提交改动。
- 证据口径：`ac-states.log` 字段固定为 `AC编号｜状态项｜期望值｜实测值｜证据文件`，数值由 `scripts/run_checks.py` 现算。
- 改写仅产检索查询：过滤由检索层按身份施加，`rewrite()` 无可见范围参数；改写臂经生产路径推导，检索只从语料与查询打分，标签仅用于事后判分。
- L0 记录按「不直接展示、不得对外发送」只在本地 `runtime/` 生成，仓库仅放脱敏样例。

## 6. 关键实现（正文自包含，可离线复现）

### 6.1 超时本地兜底 + Schema 回退（自守时、线程有界）

```python
MAX_INFLIGHT = 8          # 线程硬上限；Python 不能外部杀线程，只能限量
_EXECUTOR = ThreadPoolExecutor(max_workers=MAX_INFLIGHT, thread_name_prefix='kb-rewrite-gw')
_INFLIGHT = threading.BoundedSemaphore(MAX_INFLIGHT)

def call_with_deadline(gateway, prompt, timeout_ms):
    if not _INFLIGHT.acquire(blocking=False):     # 池满即拒绝，不排队
        raise GatewayTimeout('gateway call pool saturated')
    try:
        future = _EXECUTOR.submit(gateway.complete, prompt, timeout_ms=timeout_ms)
    except RuntimeError as exc:
        _INFLIGHT.release()
        raise GatewayError('gateway executor unavailable') from exc
    future.add_done_callback(lambda _: _INFLIGHT.release())   # 网关真返回才释放
    try:
        return future.result(timeout=timeout_ms / 1000.0)     # 本地等待上限
    except concurrent.futures.TimeoutError as exc:
        future.cancel()
        raise GatewayTimeout('gateway exceeded ' + str(timeout_ms) + ' ms') from exc

def _elapsed_ms(start):
    return max(0, int((time.monotonic() - start) * 1000))   # 时钟粗化也不出负值

def rewrite(question, history=None, *, gateway, timeout_ms=None):
    prompt_version = load_prompt_version(PROMPT_PATH)     # 模板首行 prompt_version
    deadline = resolve_timeout_ms(timeout_ms)              # 默认 800，环境变量可覆盖
    prompt = render_prompt(TEMPLATE, question, history, load_synonyms())
    started = time.monotonic()
    try:
        raw = call_with_deadline(gateway, prompt, deadline)
    except TimeoutError:
        return _fallback(question, 'timeout', _elapsed_ms(started), prompt_version)
    except Exception:
        return _fallback(question, 'gateway_error', _elapsed_ms(started), prompt_version)
    try:
        output = validate_rewrite_output(json.loads(raw))   # draft 2020-12
    except (json.JSONDecodeError, TypeError, SchemaValidationError):
        return _fallback(question, 'schema_invalid', _elapsed_ms(started), prompt_version)
    return RewriteResult(output.standalone_question, ...)

def _fallback(question, reason, latency_ms, prompt_version):   # 回退：原问题 + 空关键词
    return RewriteResult(question, [], no_change=True, fallback_reason=reason,
                         latency_ms=latency_ms, prompt_version=prompt_version)
```
回退体以入参 `question` 构造结果、关键词置空、不抛异常。Schema 必填 `standalone_question`（2–200 码点）与 `keywords`（1–8 项去重、每项 1–20 码点），`additionalProperties=false`。

### 6.2 规则改写器 + 两种检索实现

改写臂**走生产路径**：`derive_rewrite()` 直接调 `rewrite()`，渲染提示词、守时、Schema 校验与同义词扩展都走模块，只有「模型答案」由 `rule_rewriter.py` 三条可审规则产生（代词换为最近用户话的话题实体、费用问题并入动作、关键词取词表命中项），不读 `expected`。`retrievers.py` 只吃语料与查询词，签名无标注入口。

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

同义词表 `synonyms.yaml` 为 19 组同层词（节选）：`工位/座位/席位/办公位`、`会议室/洽谈室/会客室/洽谈间`、`容量/容纳人数/可容纳`、`收费/费用/价格`；刻意不收上下位词。

```python
class BM25Retriever:
    name = 'bm25'
    def __init__(self, k1=1.5, b=0.75):
        self._docs = {d['id']: set(tokenize(d['title'] + ' ' + d['text'])) for d in CORPUS}
        self._len = {i: len(t) for i, t in self._docs.items()}
        self._avgdl = sum(self._len.values()) / len(self._len)
        self._df = {}
        for tokens in self._docs.values():
            for t in tokens:
                self._df[t] = self._df.get(t, 0) + 1
        self._n, self.k1, self.b = len(self._docs), k1, b
    def _idf(self, t):
        df = self._df.get(t, 0)
        return math.log(1.0 + (self._n - df + 0.5) / (df + 0.5))
    def rank(self, query, scope, terms=(), top_k=10):
        q = set(tokenize(query))
        for t in terms:
            q |= set(tokenize(t))
        scored = []
        for d in CORPUS:
            if not scope.allows(d):
                continue                      # 可见范围只在检索层判定
            tokens, L = self._docs[d['id']], self._len[d['id']]
            s = sum(self._idf(t) * (self.k1 + 1.0)
                    / (1.0 + self.k1 * (1.0 - self.b + self.b * L / self._avgdl))
                    for t in q if t in tokens)
            if s > 0:
                scored.append((-s, d['id']))
        scored.sort()
        return [d for _, d in scored[:top_k]]
```

`OverlapRetriever` 是另一实现，**签名与返回类型完全一致**（`rank(query, scope, terms, top_k) -> List[str]`，元素为文档 id），只数词元交集，故两条文本路径互不复用。语料 41 篇虚构文档（d01–d40 属 site-a/site-b，d41 属 site-c、contract，作越权对照）；两实现各跑 30 组，均得出「改写后不低于不改写」。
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

AC3 判据即「同一 `scope` 下不同查询编译出的 SQL 文本逐字相同」；`rewrite()` 无 scope / site / classification 参数。

### 6.4 用例构成

252 = 146 + 96 + 10：test_rewrite 30 组 × 4 项（Schema、改写、L0 字段、不含历史）+ 26（含规则 30/30 复现、生产路径、标签独立性与线程饱和）；test_ac3_scope 30 × 3 + 6；test_recall 10。