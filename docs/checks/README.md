# 证据索引（docs/checks/）

本目录是 pid 1930 交付的全部证据（机器可读日志与人工复核记录）。
`ac-states.log`、`test-rewrite.log`、`scope-invariance.log`、`test-recall.log`、`pytest-exitcodes.txt`、
`recall-comparison.csv`、`recall-comparison.md`、`l0-record-sample.json`、`anon-access.log` 由 `python scripts/run_checks.py` 现算写出；
其余三项是第 1 次返修（rework-1）在干净克隆上补跑与补写的复核记录。

| 文件 | 内容 | 对应验收 |
| --- | --- | --- |
| `ac-states.log` | 固定字段台账（AC编号｜状态项｜期望值｜实测值｜证据文件） | AC1–AC4 |
| `test-rewrite.log` | `pytest tests/test_rewrite.py` 输出与退出码 | AC1、AC4 |
| `scope-invariance.log` | `pytest tests/test_ac3_scope.py` 输出与退出码 | AC3 |
| `test-recall.log` | `pytest tests/test_recall.py` 输出与退出码 | AC2 |
| `pytest-exitcodes.txt` | 三组测试的真实退出码 | AC1–AC4 |
| `test-run.log` | 干净克隆上全量 `pytest tests` 的原始输出（用例数与退出码） | AC1–AC4 |
| `recall-comparison.csv` | 逐组召回@10 明细（含分臂与检索实现） | AC2 |
| `recall-comparison.md` | 召回对比报告（汇总表、增益归因、阴性对照），由交付模块 `api/app/kb/compare.py` 生成 | AC2 |
| `ac2-recompute-r1.log` | 两次独立干净克隆复算 AC2 对比报告的原始输出（rework-1） | AC2 |
| `l0-record-sample.json` | L0 改写记录的脱敏结构样例 | AC4 |
| `anon-access.log` | 不带 token 的匿名访问实测结果（逐文件 + PR 头） | 仓库公开性 |
| `path-map-r1.md` | 正文点名路径 ↔ 终态仓库实际路径对照表（rework-1） | 全部交付物 |

## 复现方式

```
pip install -r requirements.txt
python -m pytest tests -q
python scripts/run_checks.py
```

日志里的耗时已归一化，克隆到任意目录重跑不会使工作树变脏；用例数、退出码为实测原值。
`scripts/anon_access.py` 不带任何 token；匿名接口额度用完时它以退出码 3 跳过，不改写已提交的 `anon-access.log`。
