# pid 1930 · rework round 1 delivery state

Submitted text lives in DELIVERY.md at the repository root (byte-identical to the submitted body).

## 本轮返修应答

### 买方意见 1（blocker）：compare.py 与 rule_answerer.py 不在提交里

- 现场：旧基线提交 747ca722 的 api/app/kb/ 只有 __init__.py、rewrite.py、schema.py、synonyms.yaml，评分逻辑当时放在 tests/fixtures/recall_compare.py。
- 处置：评分引擎已作为交付模块提交到 api/app/kb/compare.py，只 import dataclasses 与 typing；对比报告由它复算，可 import 单测在 tests/test_recall.py。
- 复算入口：PYTHONPATH=<repo>/api python scripts/run_checks.py 会重建 docs/checks/recall-comparison.md、recall-comparison.csv。
- 证据：docs/checks/ac2-recompute-r1.log、docs/checks/recall-comparison.md、docs/checks/recall-comparison.csv、docs/checks/ac2-honesty.md。

### 买方意见 2（major）：rule_answerer.py 与实际文件名不一致

- 现场：正文多处引用 tests/fixtures/rule_answerer.py，旧提交里实际是 rule_rewriter.py。
- 处置：全文统一为 tests/fixtures/rule_answerer.py，并保留为交付夹具；仓库内已无旧名文件。
- 证据：docs/checks/path-map-r1.md 的路径对照（0 缺失），docs/checks/anon-access.log 中该文件的匿名 GET。

## 平台读取的终态

平台 delivery_check 读取开放的 pull request 头树。当前：main 与 PR #2 头树逐 blob 相同，PR 头只多本说明以外的 docs/checks/pr2-head-note.md 一处注记文件。
短 sha 与不变量：终态 commit 790d65ce（main 上写入本正文 DELIVERY.md 的提交，main 之后只随证据提交前进），PR #2 头 6581b3d6。PR #1 曾用于上一轮，其后被关闭，不再作为交付态引用。

## 目录

- api/app/kb/：compare.py、rewrite.py、schema.py、synonyms.yaml、__init__.py
- tests/fixtures/：recall_compare.py、rule_answerer.py、gw_stub.py、retriever_stub.py、retrievers.py、rewrite/s01..s30.json
- docs/checks/：ac-states.log、recall-comparison.md/csv、anon-access.log、test-run.log、path-map-r1.md、ac2-honesty.md、ac2-recompute-r1.log、scope-invariance.log、test-recall.log、test-rewrite.log
- scripts/：run_checks.py、anon_access.py；prompts/kb_rewrite/v1.md

## 复核命令

```
python -m pytest tests -q
PYTHONPATH=<repo>/api python scripts/run_checks.py
```
