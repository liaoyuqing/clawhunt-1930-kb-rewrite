# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930，标题【S3-KB-017】会员空间平台 · 问题改写：多轮指代补全与同义词扩展
- 类别 / 难度：ml / medium；渠道 platform_only；返修 0/3；首次交付
- 交付仓库（public）：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite
- 实现与证据提交：仓库 main 分支 HEAD；提交前已确认本地 HEAD 与远端 main 的 tree 哈希一致、工作区无未提交改动

交付物清单：

1. 改写模块：`api/app/kb/schema.py`、`rewrite.py`、`synonyms.yaml`（均在 `api/app/kb/`）
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行 `prompt_version: kb.rewrite.v1`）
3. 30 组虚构多轮样例与期望结果：`tests/fixtures/rewrite/s01.json` 至 `tests/fixtures/rewrite/s30.json`
4. 测试：`tests/test_rewrite.py`、`tests/test_ac3_scope.py`、`tests/test_recall.py`
5. 对比报告：`docs/checks/recall-comparison.md`（逐组明细 `docs/checks/recall-comparison.csv`）
6. 机器可读证据：`docs/checks/ac-states.log`、`docs/checks/pytest-exitcodes.txt`、`docs/checks/test-rewrite.log`、`docs/checks/scope-invariance.log`、`docs/checks/test-recall.log`、`docs/checks/l0-record-sample.json`

## 1. 依赖与运行环境

- 运行环境：Python 3.11（本机实测 3.11.9），pytest 8.3.4。
- 依赖（`requirements.txt`）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 安装与运行：`pip install -r requirements.txt` 后执行 `python scripts/run_checks.py`，该脚本跑三组 pytest 并生成 `docs/checks/` 全部证据。

**模型网关说明（如实）**：本交付环境未连通 S5-GW 网关，全部测试与对比用接口桩 `tests/fixtures/gw_stub.py`。调用点固定为 `gateway.complete(prompt, timeout_ms=...)`，超时（默认 800 ms，环境变量 `REWRITE_TIMEOUT_MS` 可覆盖）与回退策略均为生产形态；接真实网关只需注入同接口调用方，模块不改。

**账号与权限**：无外部账号、无境外数据发送 SDK；样例与语料均为虚构，不含任何真实个人、机构或主体信息。

## 2. 逐条复现

### AC1 输出全部通过 JSON Schema 校验，校验失败与超时都走回退

- **入口 / 输入**：`api/app/kb/schema.py`（`REWRITE_SCHEMA`，JSON Schema draft 2020-12，`additionalProperties=false`）与 `api/app/kb/rewrite.py`；输入为 30 组样例的网关输出，外加 4 类异常网关（非法 JSON、Schema 不合法、超时、网关异常）。
- **操作**：仓库根执行 `python scripts/run_checks.py`（内含 `pytest tests/test_rewrite.py`）。
- **预期结果**：30/30 组网关输出通过 Schema 校验；校验失败回退 `schema_invalid`、超时回退 `timeout`、网关异常回退 `gateway_error`，回退一律返回原问题 + 空关键词且不抛异常。
- **实测结果**：143 个用例通过、退出码 0；30/30 组通过校验；回退原因覆盖 `timeout`、`schema_invalid`、`gateway_error` 三类；挂起网关（忽略自身超时、睡眠 2 s）在 100 ms 截止下仍在毫秒级返回回退，由本地线程池兜底而非依赖网关。
- **证据文件**：`docs/checks/test-rewrite.log`、`docs/checks/ac-states.log`、`docs/checks/pytest-exitcodes.txt`。

### AC2 30 组样例上使用改写后的检索召回率@10 不低于不改写

- **入口 / 输入**：`tests/fixtures/recall_compare.py`、规则改写器 `tests/fixtures/rule_rewriter.py`、两种检索实现 `tests/fixtures/retrievers.py`（词元重叠、BM25），语料为 `tests/fixtures/retriever_stub.py` 的 41 篇虚构文档；输入为 30 组样例。
- **操作**：`python scripts/run_checks.py`（内含 `pytest tests/test_recall.py`）。
- **预期结果**：改写臂（规则推导的独立问题 + 同义词扩展关键词）召回率@10 不低于不改写臂（原始问题），两种实现各自成立。
- **实测结果**：改写臂由 `rule_rewriter.py` 现场推导（不读 `expected`，只用 `synonyms.yaml`）再经同义词扩展；top_k=10、两实现各 30 组：重叠改写 30/30 → 不改写 10/30，BM25 改写 30/30 → 不改写 10/30；60 条全部不低于，召回率 0.3333 → 1.0。推导结果 30/30 与期望一致，期望仅作事后判定。
- **证据文件**：`docs/checks/recall-comparison.csv`、`docs/checks/recall-comparison.md`、`docs/checks/ac-states.log`。

### AC3 测试断言改写前后可见范围过滤条件完全相同

- **入口 / 输入**：`tests/test_ac3_scope.py` 与检索桩 `tests/fixtures/retriever_stub.py`；`Scope`（站点集合 + 允许密级）由身份层给出。
- **操作**：`python scripts/run_checks.py`（内含 `pytest tests/test_ac3_scope.py`）。
- **预期结果**：同一 `Scope` 下改写前后编译出的过滤 SQL 文本完全一致；越权文档任意查询下都不可见。
- **实测结果**：96 个用例通过、退出码 0；30/30 组样例改写前后 SQL 文本逐字一致；越权文档 `d41`（site-c / contract）在 3 组查询下均不在结果中。
- **证据文件**：`docs/checks/scope-invariance.log`、`docs/checks/ac-states.log`。

### AC4 每条改写记录都带提示词版本号

- **入口 / 输入**：`api/app/kb/rewrite.py` 的 `RewriteResult.log_record` 与 `RewriteLogger`；输入为 30 组改写结果。
- **操作**：`python scripts/run_checks.py`（内含 `pytest tests/test_rewrite.py`）；30 条真实记录只写本地 `runtime/`（`.gitignore` 排除、不发布），仓库仅留脱敏样例 `docs/checks/l0-record-sample.json`。
- **预期结果**：每条记录均含 `prompt_version`，级别 L0，`not_for_display=True`，且不含原始对话历史。
- **实测结果**：30/30 条记录带 `prompt_version=kb.rewrite.v1`；L0 共 30 条、`not_for_display=True` 共 30 条；记录中无任何历史原文片段。
- **证据文件**：`docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log`、`docs/checks/ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据文件 |
| --- | --- | --- |
| 测试用例总数 | 249（test_rewrite 143、test_ac3_scope 96、test_recall 10） | `docs/checks/pytest-exitcodes.txt` |
| 三组 pytest 退出码 | 0 / 0 / 0 | `docs/checks/pytest-exitcodes.txt` |
| 网关输出 Schema 校验 | 30/30 通过 | `docs/checks/test-rewrite.log` |
| 回退原因覆盖 | timeout、schema_invalid、gateway_error | `docs/checks/ac-states.log` |
| 改写臂召回率@10 | 60/60 条记录（overlap 30/30、bm25 30/30） | `docs/checks/recall-comparison.csv` |
| 不改写臂召回率@10 | 20/60 条记录（两种实现各 10/30） | `docs/checks/recall-comparison.csv` |
| 改写前后过滤 SQL 一致 | 30/30 | `docs/checks/scope-invariance.log` |
| 改写记录带提示词版本号 | 30/30（prompt_version=kb.rewrite.v1；真实记录不入库） | `docs/checks/l0-record-sample.json` |

## 4. AC × 提案承诺 × 实际产物 × 证据路径

| AC | 提案承诺 | 实际产物 | 证据路径 |
| --- | --- | --- | --- |
| AC1 | 输出过 Schema；校验失败与超时回退 | `api/app/kb/schema.py`、`api/app/kb/rewrite.py` + 回退测试 | `docs/checks/test-rewrite.log`、`docs/checks/ac-states.log` |
| AC2 | 30 组样例改写后召回率@10 不低于不改写 | `tests/fixtures/recall_compare.py`、`rule_rewriter.py`、`retrievers.py`、`docs/checks/recall-comparison.md` | `docs/checks/recall-comparison.csv`、`docs/checks/ac-states.log` |
| AC3 | 改写前后可见范围过滤条件完全相同 | `tests/test_ac3_scope.py`、检索桩 `Scope` 过滤 | `docs/checks/scope-invariance.log`、`docs/checks/ac-states.log` |
| AC4 | 每条改写记录带提示词版本号 | `RewriteResult.log_record`、`RewriteLogger`、`docs/checks/l0-record-sample.json` | `docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log` |

## 5. 复现校验说明

- 匿名可访问性实测：不带凭据 GET 仓库页及 `DELIVERY.md`、`docs/checks/ac-states.log`、`docs/checks/recall-comparison.md` 网页视图均 200，标为 Public。
- 远端一致性实测：`git/ref/heads/main` 指向的提交，其 tree 哈希与本地 `HEAD^{tree}` 完全相同；56 个 blob 逐一比对字节与哈希，全部一致、0 差异。
- 干净 clone 实测：克隆本地仓库副本到空目录执行 `python -m pytest tests`，249 passed、退出码 0，克隆后工作区无未提交改动。
- 证据口径：`docs/checks/ac-states.log` 字段固定为 `AC编号｜状态项｜期望值｜实测值｜证据文件`；所有数值由 `scripts/run_checks.py` 现算，未手工填写。
- 改写仅产检索查询：可见范围过滤由检索层按用户身份施加，`rewrite()` 不接收也不修改可见范围参数；改写臂由规则现场推导，两种检索只从语料与查询词打分，标签仅在排序后用于判分。
- 改写记录属 L0 复核队列数据，按「不直接展示、不得对外发送」只落本地 `runtime/`（git 忽略），仓库仅放脱敏结构样例验证字段。

## 6. 关键实现（正文自包含，可离线复现）

### 6.1 超时本地兜底 + Schema 回退

截止时间由模块自身强制，不依赖网关配合：网关不守时，请求线程也不会被拖死。

```python
def call_with_deadline(gateway, prompt, timeout_ms):
    future = _EXECUTOR.submit(gateway.complete, prompt, timeout_ms=timeout_ms)
    try:
        return future.result(timeout=timeout_ms / 1000.0)   # 本地等待上限
    except concurrent.futures.TimeoutError as exc:
        future.cancel()
        raise GatewayTimeout('gateway exceeded ' + str(timeout_ms) + ' ms') from exc

def _elapsed_ms(start):
    return max(0, int((time.monotonic() - start) * 1000))   # 时钟粗化也不出负值
```

```python
def rewrite(question, history=None, *, gateway, timeout_ms=None, **kw):
    prompt_version = load_prompt_version(...)      # 从模板首行解析
    deadline = resolve_timeout_ms(timeout_ms)      # 默认 800ms
    started = time.monotonic()
    try:
        raw = call_with_deadline(gateway, prompt, deadline)
    except TimeoutError:
        return _fallback(question, 'timeout', _elapsed_ms(started), prompt_version)
    except Exception:
        return _fallback(question, 'gateway_error', _elapsed_ms(started), prompt_version)
    if _elapsed_ms(started) > deadline:
        return _fallback(question, 'timeout', _elapsed_ms(started), prompt_version)
    try:
        payload = json.loads(raw)
        output = validate_rewrite_output(payload)  # JSON Schema draft 2020-12
    except (json.JSONDecodeError, TypeError, SchemaValidationError):
        return _fallback(question, 'schema_invalid', _elapsed_ms(started), prompt_version)
    return RewriteResult(output.standalone_question, ...)
```

回退体以入参 `question` 构造结果、关键词置空且不抛异常。Schema：必填 `standalone_question`（2–200 码点）与 `keywords`（1–8 项去重、每项 1–20 码点），`additionalProperties=false`。

### 6.2 规则改写器 + 两种检索实现

改写臂不抄标签：`rule_rewriter.py` 用三条规则现场推导（代词替换为最近用户话的话题实体、费用问题并入动作、关键词取词表命中项）；`retrievers.py` 只吃语料与查询词，签名无标注入口。

```python
class BM25Retriever:
    name = 'bm25'
    def __init__(self, k1=1.5, b=0.75):
        self._docs = {d['id']: set(tokenize(d['title'] + ' ' + d['text'])) for d in CORPUS}
        self._len = {i: len(t) for i, t in self._docs.items()}
        self._avgdl = sum(self._len.values()) / len(self._len)
        self._df = {}
        for tokens in self._docs.values():
            for t in tokens: self._df[t] = self._df.get(t, 0) + 1
        self._n = len(self._docs); self.k1 = k1; self.b = b
    def _idf(self, t):
        df = self._df.get(t, 0)
        return math.log(1.0 + (self._n - df + 0.5) / (df + 0.5))
    def rank(self, query, scope, terms=(), top_k=10):
        q = set(tokenize(query))
        for t in terms: q |= set(tokenize(t))
        scored = []
        for d in CORPUS:
            if not scope.allows(d): continue          # 可见范围只在检索层判定
            tokens, L = self._docs[d['id']], self._len[d['id']]
            s = 0.0
            for t in q:
                if t not in tokens: continue
                s += self._idf(t) * (self.k1 + 1.0) / (1.0 + self.k1 * (1.0 - self.b + self.b * L / self._avgdl))
            if s > 0: scored.append((-s, d['id']))
        scored.sort()
        return [d for _, d in scored[:top_k]]
```

另一种实现 `OverlapRetriever` 只数词元交集；语料为 41 篇虚构文档（d01–d40 属 site-a/site-b，d41 属 site-c、classification=contract，作越权对照）。两种实现跑同一批 30 组样例，各自独立得出「改写后不低于不改写」。

### 6.3 可见范围与改写解耦

```python
def build_scope_statement(scope, top_k=10):        # 只依赖 scope
    stmt = select(kb_doc.c.id, kb_doc.c.title)
    stmt = stmt.where(kb_doc.c.site_id.in_(sorted(scope.site_ids)))
    if scope.allowed_classes:
        stmt = stmt.where(kb_doc.c.classification.in_(sorted(scope.allowed_classes)))
    return stmt.limit(top_k)

def build_search_statement(query_text, scope, top_k=10):
    stmt = build_scope_statement(scope, top_k)
    return stmt.where(kb_doc.c.text.op('@@') == bindparam('rewrite_query', value=query_text))
```

查询词以绑定参数注入，故同一 `scope` 下任意查询编译出的 SQL 文本完全相同——这就是 AC3 的断言判据；`rewrite()` 签名中不存在 scope / site / classification 参数。

### 6.4 用例构成

249 = 143 + 96 + 10：test_rewrite 为 30 组 × 4 项（Schema、改写、L0 字段、不含历史）+ 23（含规则改写器 30/30 复现与标签独立性）；test_ac3_scope 为 30 × 3 项过滤不变性 + 6；test_recall 为 10。