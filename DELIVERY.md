# ClawHunt pid 1930 交付正文：会员空间平台 · 问题改写

## 0. 订单与交付物

- 订单：pid 1930，标题【S3-KB-017】会员空间平台 · 问题改写：多轮指代补全与同义词扩展
- 类别 / 难度：ml / medium
- 交付渠道：platform_only；返修额度 0/3；本单为首次交付
- 交付仓库（public）：https://github.com/liaoyuqing/clawhunt-1930-kb-rewrite
- 实现与证据提交：仓库 main 分支 HEAD；提交前已确认本地 HEAD 与远端 main 一致、推送后工作区无未提交改动

交付物清单：

1. 改写模块：`api/app/kb/schema.py`、`api/app/kb/rewrite.py`、`api/app/kb/synonyms.yaml`
2. 提示词模板 v1：`prompts/kb_rewrite/v1.md`（首行 `prompt_version: kb.rewrite.v1`）
3. 30 组虚构多轮样例与期望结果：`tests/fixtures/rewrite/s01.json` 至 `tests/fixtures/rewrite/s30.json`
4. 测试：`tests/test_rewrite.py`、`tests/test_ac3_scope.py`、`tests/test_recall.py`
5. 对比报告：`docs/checks/recall-comparison.md`（附逐组明细 `docs/checks/recall-comparison.csv`）
6. 机器可读证据：`docs/checks/ac-states.log`、`docs/checks/pytest-exitcodes.txt`、`docs/checks/test-rewrite.log`、`docs/checks/scope-invariance.log`、`docs/checks/test-recall.log`、`docs/checks/l0-record-sample.json`

## 1. 依赖与运行环境

- 运行环境：Python 3.11（本机实测 3.11.9），pytest 8.3.4。
- 依赖（`requirements.txt`）：pydantic>=2.0、jsonschema>=4.0、PyYAML>=6.0、SQLAlchemy>=2.0、pytest>=8.0。
- 安装与运行：

```bash
pip install -r requirements.txt
python scripts/run_checks.py
```

- 预期输出：三组 pytest 全部通过、退出码均为 0；脚本随后打印召回率汇总与记录统计，并把证据写入 `docs/checks/`。

**模型网关说明（如实）**：本交付环境中 S5-GW 模型网关未连通，因此全部测试与对比使用接口桩 `tests/fixtures/gw_stub.py`。网关调用点固定为 `gateway.complete(prompt, timeout_ms=...)`，提示词模板、超时（默认 800 ms，可用环境变量 `REWRITE_TIMEOUT_MS` 覆盖）与回退策略均为生产形态，接真实网关时只需注入实现同一接口的调用方，无需改动模块。

**账号与权限**：无外部账号、无第三方境外数据发送 SDK；全部样例与语料均为虚构，不含任何真实个人、机构或业务主体信息。

## 2. 逐条复现

### AC1 输出全部通过 JSON Schema 校验，校验失败与超时都走回退

- **入口 / 输入**：`api/app/kb/schema.py`（`REWRITE_SCHEMA`，JSON Schema draft 2020-12，`additionalProperties=false`）与 `api/app/kb/rewrite.py`；输入为 30 组样例 `tests/fixtures/rewrite/s01.json` 至 `tests/fixtures/rewrite/s30.json` 的网关输出，以及 4 类异常网关（非法 JSON、Schema 不合法、超时、网关异常）。
- **操作**：在仓库根执行 `python scripts/run_checks.py`（其中以 `pytest tests/test_rewrite.py` 运行）。
- **预期结果**：30/30 组网关输出通过 JSON Schema 校验；校验失败回退 `schema_invalid`、超时回退 `timeout`、网关异常回退 `gateway_error`，回退一律返回原问题 + 空关键词且不抛异常。
- **实测结果**：139 个用例通过，退出码 0；30/30 组通过校验；回退原因覆盖 `timeout`、`schema_invalid`、`gateway_error` 三类。
- **证据文件**：`docs/checks/test-rewrite.log`、`docs/checks/ac-states.log`。

### AC2 30 组样例上使用改写后的检索召回率@10 不低于不改写

- **入口 / 输入**：`tests/fixtures/recall_compare.py` 与两种互不相同的确定性检索实现 `tests/fixtures/retrievers.py`（词元重叠计数、带语料 IDF 的 BM25），二者都基于 `tests/fixtures/retriever_stub.py` 的虚构语料；输入为 30 组样例，每组含原始问题、改写后问题与相关文档。
- **操作**：`python scripts/run_checks.py`（其中以 `pytest tests/test_recall.py` 运行）。
- **预期结果**：改写臂（改写后问题 + 同义词扩展关键词）的召回率@10 不低于不改写臂（原始问题），且两种检索实现各自独立成立。
- **实测结果**：top_k=10，两种检索实现各 30 组。词元重叠：改写 30/30、不改写 10/30；BM25：改写 30/30、不改写 10/30。合计 60 条记录全部满足改写后不低于不改写，合计召回率 0.3333 → 1.0。检索实现只接收查询与可见范围，不含任何标注输入，相关文档仅用于事后判分。
- **证据文件**：`docs/checks/recall-comparison.csv`、`docs/checks/recall-comparison.md`、`docs/checks/ac-states.log`。

### AC3 测试断言改写前后可见范围过滤条件完全相同

- **入口 / 输入**：`tests/test_ac3_scope.py` 与检索桩 `tests/fixtures/retriever_stub.py`；`Scope` 由身份层给出，`build_scope_statement` 只依赖 `scope`。
- **操作**：`python scripts/run_checks.py`（其中以 `pytest tests/test_ac3_scope.py` 运行）。
- **预期结果**：同一 `Scope` 下，改写前后编译出的过滤 SQL 文本完全一致；越权文档在任意查询下都不可见。
- **实测结果**：96 个用例通过，退出码 0；30/30 组样例改写前后 SQL 文本一致；越权文档 `d41`（site-c / contract）在 3 组查询下均不可见。
- **证据文件**：`docs/checks/scope-invariance.log`、`docs/checks/ac-states.log`。

### AC4 每条改写记录都带提示词版本号

- **入口 / 输入**：`api/app/kb/rewrite.py` 的 `RewriteResult.log_record` 与 `RewriteLogger`；输入为 30 组样例的改写结果。
- **操作**：`python scripts/run_checks.py`（其中以 `pytest tests/test_rewrite.py` 运行）；30 条真实记录只写入本地 `runtime/` 目录（该目录被 `.gitignore` 排除、不发布），仓库内只保留脱敏后的结构样例 `docs/checks/l0-record-sample.json`。
- **预期结果**：每条改写记录均含 `prompt_version`，级别为 L0，`not_for_display=True`，且不含原始对话历史。
- **实测结果**：30/30 条记录带 `prompt_version=kb.rewrite.v1`，级别 L0 共 30 条、`not_for_display` 共 30 条。
- **证据文件**：`docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log`、`docs/checks/ac-states.log`。

## 3. 真实实测值汇总

| 项目 | 实测值 | 证据文件 |
| --- | --- | --- |
| 测试用例总数 | 245（test_rewrite 139、test_ac3_scope 96、test_recall 10） | `docs/checks/pytest-exitcodes.txt` |
| 三组 pytest 退出码 | 0 / 0 / 0 | `docs/checks/pytest-exitcodes.txt` |
| 网关输出 Schema 校验 | 30/30 通过 | `docs/checks/test-rewrite.log` |
| 回退原因覆盖 | timeout、schema_invalid、gateway_error | `docs/checks/ac-states.log` |
| 改写臂召回率@10 | 60/60 条记录（overlap 30/30、bm25 30/30） | `docs/checks/recall-comparison.csv` |
| 不改写臂召回率@10 | 20/60 条记录（两种实现各 10/30） | `docs/checks/recall-comparison.csv` |
| 改写前后过滤 SQL 一致 | 30/30 | `docs/checks/scope-invariance.log` |
| 改写记录带提示词版本号 | 30/30（prompt_version=kb.rewrite.v1；真实记录不入库，仓库存结构样例） | `docs/checks/l0-record-sample.json` |

## 4. AC × 提案承诺 × 实际产物 × 证据路径

| AC | 提案承诺 | 实际产物 | 证据路径 |
| --- | --- | --- | --- |
| AC1 | 输出过 Schema；校验失败与超时回退 | `api/app/kb/schema.py`、`api/app/kb/rewrite.py` + 回退测试 | `docs/checks/test-rewrite.log`、`docs/checks/ac-states.log` |
| AC2 | 30 组样例改写后召回率@10 不低于不改写 | `tests/fixtures/recall_compare.py`、`tests/fixtures/retrievers.py`、`docs/checks/recall-comparison.md` | `docs/checks/recall-comparison.csv`、`docs/checks/ac-states.log` |
| AC3 | 改写前后可见范围过滤条件完全相同 | `tests/test_ac3_scope.py`、检索桩 `Scope` 过滤 | `docs/checks/scope-invariance.log`、`docs/checks/ac-states.log` |
| AC4 | 每条改写记录带提示词版本号 | `RewriteResult.log_record`、`RewriteLogger`、`docs/checks/l0-record-sample.json` | `docs/checks/l0-record-sample.json`、`docs/checks/test-rewrite.log` |

## 5. 复现校验说明

- 所有数值均由 `scripts/run_checks.py` 在仓库根实际执行得到，脚本先跑三组 pytest 再生成证据，未手工填写任何结果。
- `docs/checks/ac-states.log` 字段固定为 `AC编号｜状态项｜期望值｜实测值｜证据文件`，与正文逐条一致。
- 改写结果仅用于检索查询；可见范围过滤由检索层按用户身份施加，改写模块不接收、不修改任何可见范围参数。
- 对比所用的两种检索实现都只从语料文本与查询词打分，函数签名不含任何相关性标注入口；相关文档仅在排序完成后用于计算命中，因此不存在按期望答案硬编码命中的可能。
- 改写记录属 L0 复核队列数据，按“不直接展示、不得对外发送”的要求只落本地 `runtime/` 目录（git 忽略），公开仓库仅放一份脱敏结构样例用于验证字段。
- 公开可访问性已实测：未登录（不带任何凭据）读取仓库元信息返回 200、`private=false`、默认分支 `main`；同样匿名读取 `DELIVERY.md` 与 `docs/checks/ac-states.log` 均返回 200 并取回正文。
- 干净 clone 实测：从公开仓库重新 `git clone` 到空目录，执行 `python -m pytest tests`，实测 245 passed、退出码 0，克隆后工作区无未提交改动。
- 一致性实测：本地 `HEAD` 的 tree 与远端 `main` 最新提交的 tree 完全相同（同一 tree 哈希），即提交内容与实测内容为同一份字节。
- 所有用例数与退出码均可在 `docs/checks/pytest-exitcodes.txt` 与三份 pytest 日志中复核；脚本本身随仓库发布。

## 6. 关键实现（正文自包含）

### 6.1 入口与回退 `api/app/kb/rewrite.py`

```python
def rewrite(question, history=None, *, gateway, prompt_path=None,
            synonyms_path=None, timeout_ms=None, expand_synonyms=True):
    prompt_version = load_prompt_version(prompt_path or DEFAULT_PROMPT_PATH)
    deadline = resolve_timeout_ms(timeout_ms)     # 默认 800ms，可由环境变量覆盖
    synonyms = load_synonyms(synonyms_path or DEFAULT_SYNONYMS_PATH)
    prompt = render_prompt(template, question, history, synonyms)   # 最近 3 轮
    started = time.monotonic()
    try:
        raw = gateway.complete(prompt, timeout_ms=deadline)
    except TimeoutError:
        return _fallback(question, 'timeout', _elapsed_ms(started), prompt_version)
    except Exception:
        return _fallback(question, 'gateway_error', _elapsed_ms(started), prompt_version)
    latency_ms = _elapsed_ms(started)
    if latency_ms > deadline:                     # 实测耗时兜底
        return _fallback(question, 'timeout', latency_ms, prompt_version)
    try:
        payload = json.loads(raw)
    except (json.JSONDecodeError, TypeError):
        return _fallback(question, 'schema_invalid', latency_ms, prompt_version)
    try:
        output = validate_rewrite_output(payload)  # JSON Schema draft 2020-12
    except SchemaValidationError:
        return _fallback(question, 'schema_invalid', latency_ms, prompt_version)
    keywords = expand_keywords(output.keywords, synonyms) if expand_synonyms else output.keywords
    return RewriteResult(output.standalone_question, keywords, ...)
```

回退体以入参 `question` 构造结果、关键词置空且不抛异常，所以所有回退路径都返回原问题。校验 Schema 定义在 `api/app/kb/schema.py`：对象、必填 `standalone_question`（2–200 码点）与 `keywords`（1–8 项、去重、每项 1–20 码点），`additionalProperties=false`。

### 6.2 同义词扩展与 L0 记录

```python
def expand_keywords(keywords, synonyms, limit=8):
    expanded = []
    for keyword in keywords:
        if keyword not in expanded: expanded.append(keyword)
        for synonym in synonyms.get(keyword, []):    # 仅同层，无上下位扩展
            if synonym not in expanded: expanded.append(synonym)
    return expanded[:limit]

def log_record(self, ts):
    return {'ts': ts, 'level': 'L0', 'not_for_display': True,
            'prompt_version': self.prompt_version,     # AC4：每条记录都带
            'standalone_question': self.standalone_question,
            'keywords': list(self.keywords),
            'fallback_reason': self.fallback_reason,
            'latency_ms': self.latency_ms}              # 不含原始对话历史
```

### 6.3 可见范围与改写解耦 `tests/fixtures/retriever_stub.py`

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

查询词以绑定参数注入，故同一 `scope` 下任意查询编译出的 SQL 文本完全相同，这就是 AC3 的断言判据；`rewrite()` 签名中不存在 scope / site / classification 参数。

### 6.4 用例构成（245 = 139 + 96 + 10）

- `tests/test_rewrite.py` 139：30 组样例 ×（Schema 校验 + 改写结果比对 + L0 记录字段 + 记录不含历史）= 120，加 19 个独立用例。
- `tests/test_ac3_scope.py` 96：30 组样例 × 3 项过滤不变性断言 = 90，加 6 个越权与不可变性用例。
- `tests/test_recall.py` 10：双实现各自达标、检索签名无标注入口、负向对照、证据写出等。