# 交付正文点名路径 ↔ 终态仓库实际路径（第 3 轮）

核对方式：在干净导出树 `clean-r6` 上执行 `python -c "from pathlib import Path; [print(p) for p in sorted(...)]"`
得到全部 blob 路径，再与交付正文（`DELIVERY.md`，与 `delivery/solutions/Kestrel/1930-v3.md` 逐字节相同）
点名的每个路径逐条比对。缺少的路径优先补文件，其次才改正文；本轮 0 缺失。

| 正文位置 | 正文写法 | 仓库实际路径 | 结论 |
| --- | --- | --- | --- |
| §0 交付物① | 评分引擎 `api/app/kb/compare.py` | `api/app/kb/compare.py` | 一致 |
| §0 交付物① | 改写入口 `api/app/kb/rewrite.py` | `api/app/kb/rewrite.py` | 一致（本轮改为按任务隔离容量） |
| §0 交付物① | 校验 `api/app/kb/schema.py` | `api/app/kb/schema.py` | 一致 |
| §0 交付物① | 同义词表 `api/app/kb/synonyms.yaml` | `api/app/kb/synonyms.yaml` | 一致 |
| §0 交付物② | 提示词模板 `prompts/kb_rewrite/v1.md` | `prompts/kb_rewrite/v1.md` | 一致 |
| §0 交付物③ | 30 组样例 `tests/fixtures/rewrite/s01.json`…`s30.json` | 同名 30 个文件 | 一致 |
| §0 交付物④ | 静态 ground truth `tests/fixtures/rewrite/expected/s01.expected.json`…`s30.expected.json` | 同名 30 个文件 | 一致（本轮新增） |
| §0 交付物⑤ | `tests/test_rewrite.py` | `tests/test_rewrite.py` | 一致 |
| §0 交付物⑤ | `tests/test_ac3_scope.py` | `tests/test_ac3_scope.py` | 一致 |
| §0 交付物⑤ | `tests/test_recall.py` | `tests/test_recall.py` | 一致 |
| §0 交付物⑤ | `tests/fixtures/recall_compare.py` | `tests/fixtures/recall_compare.py` | 一致（本轮改为只读冻结记录） |
| §0 交付物⑤ | `tests/fixtures/rule_answerer.py` | `tests/fixtures/rule_answerer.py` | 一致（只用于代词补全单测，不进 AC2） |
| §0 交付物⑤ | `tests/fixtures/retrievers.py` | `tests/fixtures/retrievers.py` | 一致 |
| §0 交付物⑤ | `tests/fixtures/retriever_stub.py` | `tests/fixtures/retriever_stub.py` | 一致 |
| §0 交付物⑤ | `tests/fixtures/gw_stub.py` | `tests/fixtures/gw_stub.py` | 一致 |
| §0 交付物⑤ | 根目录 `conftest.py` | `conftest.py` | 一致 |
| §0 交付物⑥ | `scripts/run_checks.py` | `scripts/run_checks.py` | 一致 |
| §0 交付物⑥ | `scripts/anon_access.py` | `scripts/anon_access.py` | 一致 |
| §0 交付物⑥ | `docs/checks/ac-states.log` | `docs/checks/ac-states.log` | 一致 |
| §0 交付物⑥ | `docs/checks/recall-comparison.md`、`.csv` | 同名 | 一致 |
| §0 交付物⑥ | `docs/checks/test-run.log` | `docs/checks/test-run.log` | 一致 |
| §0 交付物⑥ | `docs/checks/test-rewrite.log`、`test-recall.log`、`scope-invariance.log` | 同名 | 一致 |
| §0 交付物⑥ | `docs/checks/anon-access.log` | `docs/checks/anon-access.log` | 一致 |
| §0 交付物⑥ | `docs/checks/ac2-honesty.md` | `docs/checks/ac2-honesty.md` | 一致 |
| §0 交付物⑥ | `docs/checks/path-map-r1.md`（本文件） | `docs/checks/path-map-r1.md` | 一致 |
| §0 交付物⑥ | `docs/checks/ac2-recompute-r1.log` | `docs/checks/ac2-recompute-r1.log` | 一致 |
| §1 依赖 | `requirements.txt` | `requirements.txt` | 一致 |

结论：正文点名的 27 类路径在终态树里全部存在，缺失 0 项。
旧基线提交 747ca722 的树里缺 `api/app/kb/compare.py` 与 `tests/fixtures/rule_answerer.py`，
这两项已在此后的提交中补齐；本表核对对象是平台读取的终态树，不是 747ca722。