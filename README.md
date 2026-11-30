# pid 1930 · rework round 2 delivery state

提交正文在仓库根的 DELIVERY.md（与提交正文逐字节相同）。

## 本轮（第 3 轮）返修应答

### correctness：AC2 改为静态 ground truth

- 30 组样例的改写结果已冻结为 tests/fixtures/rewrite/expected/s01.expected.json … s30.expected.json
  （字段 id/category/source/standalone_question/keywords/model_keywords_superseded/expanded_only），
  一次录制、此后只读；对比与打分只读这批记录，测试期不调用 rule_answerer 或任何规则现场生成期望值。
- tests/fixtures/recall_compare.py 不再 import rule_answerer，也不再构造 RuleModelGateway；
  改写臂 = frozen_rewrite(sample)，逐字读出记录后再按 synonyms.yaml 扩展。
- tests/fixtures/rule_answerer.py 保留，只用于代词补全的独立单测；它与 AC2 解耦（谁读谁不读见正文 6.2）。

### reproducibility：对比报告由交付引擎按同一个静态口径复算

- 评分引擎是交付模块 api/app/kb/compare.py（只 import dataclasses 与 typing），
  对比报告 docs/checks/recall-comparison.md 与 .csv 由它渲染。
- 复算入口：PYTHONPATH=<repo>/api python scripts/run_checks.py（退出码 0 表示复算通过）。

### safety：按任务隔离的网关容量

- api/app/kb/rewrite.py 不再使用全局 BoundedSemaphore、全局队列与全局撮合计数：
  每次调用自建 JobState（自带锁、事件、结果位、放弃标记）与自己的 worker 线程，
  只有 WORKER_COUNT 这一把池锁保护「取容量/还容量」的临界区；超时即在本任务自己的记录里记账，
  容量要等 worker 真正返回才归还。
- 并发回归：并发提交多个会卡住的任务，断言超时后仍能受理新任务、各任务计数互不串号、容量最终归零
  （tests/test_rewrite.py）。

## 前一轮（第 2 轮）已闭合的两条意见

- blocker：评分引擎已提交为交付模块 api/app/kb/compare.py；旧基线提交 747ca722 的 api/app/kb/ 里确实没有它。
- major：夹具名统一为 tests/fixtures/rule_answerer.py，仓库内没有旧名文件。

## 目录

- api/app/kb/：compare.py、rewrite.py、schema.py、synonyms.yaml、__init__.py
- tests/fixtures/：recall_compare.py、rule_answerer.py、gw_stub.py、retriever_stub.py、retrievers.py、rewrite/s01..s30.json、rewrite/expected/s01..s30.expected.json
- docs/checks/：ac-states.log、recall-comparison.md/csv、anon-access.log、test-run.log、path-map-r1.md、ac2-honesty.md、ac2-recompute-r1.log、scope-invariance.log、test-recall.log、test-rewrite.log
- scripts/：run_checks.py、anon_access.py；prompts/kb_rewrite/v1.md；根目录 conftest.py（把仓库根与 api/ 加入 import 路径）

## 复核命令

```
python -m pytest tests -q
python scripts/run_checks.py
```
