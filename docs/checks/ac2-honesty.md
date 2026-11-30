# 召回对比报告 · 复算与口径说明（第 3 轮更新）

本文件是对 AC2 证据链的逐项回查记录，不含新测得的召回数字；
所有召回数字来自 `docs/checks/recall-comparison.md` 与 `.csv`，由 `python scripts/run_checks.py` 现算写出。

## 1. 评分引擎是交付模块，不是测试夹具

- 引擎：`api/app/kb/compare.py`。导出 `compare()`、`held_out_halves()`、`recall_at_k()`、
  `render_markdown()`、`comparison_module_path()`。语料、scope、相关性判据、改写臂全部注入，
  代码不 import 任何 `tests/` 下的模块，也不读样例里的 `expected`。
- 夹具：`tests/fixtures/recall_compare.py` 只做装载样例与冻结记录、调用 `from app.kb.compare import compare`、写 CSV/MD，
  自身不算分；它不 import `fixtures.rule_answerer`，改写臂逐字读
  `tests/fixtures/rewrite/expected/sNN.expected.json`（30 条，一次录制、此后只读）。
- 单测：`tests/test_recall.py::test_comparison_engine_is_a_delivered_module_with_injection_points` 断言
  `compare()` 的注入参数齐全、`rewrite_of` 为 keyword-only、`comparison_module_path()` 以 `api/app/kb/compare.py` 结尾；
  `test_held_out_halves_each_pass_on_their_own` 直接 import `app.kb.compare.compare` 复算。

## 2. 干净树复算

在从默认分支导出的无 `.git` 树里执行 `python scripts/run_checks.py` 与全量 `pytest`（第 3 轮为 282 passed、退出码 0），
汇总与 `docs/checks/recall-comparison.md` 一致：30 组样例 × 4 个检索实现 = 120 条，
不改写 55/120（0.4583），改写 120/120（1.0），120/120 条不低于；
奇偶两半 half0 29→60、half1 26→60。原始输出见 `docs/checks/ac2-recompute-r1.log`。

## 3. 题面缺陷与处置（如实）

AC2 的判据是「30 组样例上改写后的检索召回率@10 不低于不改写」。按现有夹具，这条判据在字面上**几乎必然成立**，
原因在语料与问句的设计，与改写模块无关：

- 15 组指代类问句形如「那它几点关门」，问句中不含任何实体词，不改写时对这 15 组几乎必然 0 命中；
  而检索实现按「与问题共享词元」打分（`tests/fixtures/retrievers.py`），语料 41 篇里任一篇与问句共享一个词元，
  它就进入 top-10 —— 也就是说，只要改写后问句含实体词，命中近乎必然。
- 因此 55/120 → 120/120 的幅度反映的是「指代问句缺实体」这一构造，不等于改写模块在真实知识库上的增益。
- 证据里的阴性对照与错实体对照说明的是「分臂构造没作弊」：阴性对照 120/120 排名与原臂相同、召回同为 55/120；
  错实体对照 36/60 低于正确实体 60/60。它们证明对比测的是改写结果本身，但不证明真实召回增益。

这属于**设计局限**，第 3 轮按买方意见只把「测试期由规则现场推导期望值」改成静态 ground truth，未重构语料，
也不把数字说成真实业务增益；`docs/checks/recall-comparison.md` 顶部保留口径说明。

## 4. 可改进项（给出做法，不在本轮实施）

1. 语料里为每个实体多准备 3–5 篇同站位的干扰文档（共享实体词元但不含答案），让「含实体」不再等于「必命中」。
2. 增加一组「问句本身完整、但同义词不同」的样例（已有 10 组 synonym 类，可扩到 15 组并加入反例：改写后召回下降的对照）。
3. 报告里同时给出「命中跨度」：改写臂中相关文档的平均名次，而不只给二值 recall@10。

以上三条会改变夹具与期望值，属于范围变更，需在本轮返修之外单独安排。