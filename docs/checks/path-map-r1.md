# 交付正文点名路径 ↔ 终态仓库实际路径（rework-1）

核对方式：在干净克隆 `.git`（`origin/main`）上执行 `git ls-tree -r --name-only HEAD`，
与交付正文（`DELIVERY.md`，与 1930-v2.md 逐字节相同）点名的每个路径逐条比对。

| 正文位置 | 正文写法 | 仓库实际路径 | 结论 |
| --- | --- | --- | --- |
| §0 交付物① | 改写模块 `api/app/kb/rewrite.py` | `api/app/kb/rewrite.py` | 一致 |
| §0 交付物① | 改写模块 `api/app/kb/schema.py` | `api/app/kb/schema.py` | 一致 |
| §0 交付物① | 改写模块 `api/app/kb/synonyms.yaml` | `api/app/kb/synonyms.yaml` | 一致 |
| §0 交付物① | 改写模块 `api/app/kb/__init__.py` | `api/app/kb/__init__.py` | 一致 |
| §0 交付物① | 评分引擎 `api/app/kb/compare.py` | `api/app/kb/compare.py`（218 行，被 `tests/fixtures/recall_compare.py` import） | 一致 |
| §0 交付物② | 提示词模板 `prompts/kb_rewrite/v1.md` | `prompts/kb_rewrite/v1.md` | 一致 |
| §0 交付物③ | 30 组样例 `tests/fixtures/rewrite/s01.json`…`s30.json` | 同名 30 个文件 | 一致 |
| §0 交付物④ | `tests/test_rewrite.py` | `tests/test_rewrite.py` | 一致 |
| §0 交付物④ | `tests/test_ac3_scope.py` | `tests/test_ac3_scope.py` | 一致 |
| §0 交付物④ | `tests/test_recall.py` | `tests/test_recall.py` | 一致 |
| §2 AC2 入口 | 夹具 `tests/fixtures/recall_compare.py` | `tests/fixtures/recall_compare.py` | 一致 |
| §2 AC2 入口 | 夹具 `tests/fixtures/rule_answerer.py` | `tests/fixtures/rule_answerer.py` | 一致（买方驳回所指的旧名已不存在，仓库内无该文件） |
| §2 AC2 入口 | 夹具 `tests/fixtures/retrievers.py` | `tests/fixtures/retrievers.py` | 一致 |
| §2 AC2 入口 | 夹具 `tests/fixtures/retriever_stub.py` | `tests/fixtures/retriever_stub.py` | 一致 |
| §2 AC1 网关 | 桩 `tests/fixtures/gw_stub.py` | `tests/fixtures/gw_stub.py` | 一致 |
| §1 运行 | `scripts/run_checks.py` | `scripts/run_checks.py` | 一致 |
| §4 匿名复核 | `scripts/anon_access.py` | `scripts/anon_access.py`（rework-1 扩展为逐文件 + PR 头） | 一致 |
| §3 证据 | `docs/checks/ac-states.log` | 同名 | 一致 |
| §3 证据 | `docs/checks/test-run.log` | 同名（rework-1 新增） | 一致 |
| §3 证据 | `docs/checks/recall-comparison.md`、`.csv` | 同名 | 一致 |
| §3 证据 | `docs/checks/ac2-recompute-r1.log` | 同名（rework-1 新增） | 一致 |
| §3 证据 | `docs/checks/path-map-r1.md`（本文件） | 同名（rework-1 新增） | 一致 |
| §4 匿名复核 | `docs/checks/anon-access.log` | 同名 | 一致 |
| §1 依赖 | `requirements.txt` | `requirements.txt` | 一致 |
| §5 说明 | `README.md`、`DELIVERY.md`、`conftest.py` | 同名 | 一致 |

结论：正文点名的 25 类路径全部在 `origin/main` 的树里存在，README 汇总为 61 个 blob。
提交 747ca722 的树里缺 `api/app/kb/compare.py` 与 `tests/fixtures/rule_answerer.py`，
这两项由后续提交与 rework-1 补齐；本表核对对象是 reviewer 实际读取的终态树，不是 747ca722。
