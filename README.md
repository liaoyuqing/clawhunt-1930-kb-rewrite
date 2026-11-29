# clawhunt-1930-kb-rewrite

ClawHunt pid 1930 交付物：会员空间平台 · 问题改写（多轮指代补全 + 同义词扩展）。

## 功能

`rewrite(question, history) -> {standalone_question, keywords[]}`

- 取最近 3 轮对话，把指代（它 / 这个 / 那儿）补全为可独立理解的问题；
- 按同义词表对关键词做**同层**扩展（词表见 `api/app/kb/synonyms.yaml`，可配置）；
- 通过模型网关 S5-GW 调用，网关以可注入的 `gateway.complete(prompt, *, timeout_ms)` 接口接入；
- 提示词模板 `prompts/kb_rewrite/v1.md`，首行 `prompt_version: kb.rewrite.v1` 版本化；
- 输出经 JSON Schema（draft 2020-12）校验；超时（默认 800 ms）或校验失败一律回退为原问题，不抛异常；
- 改写只产出检索用查询串与关键词，**不接触可见范围过滤**；可见范围由检索层按用户身份施加；
- 改写记录以 L0 级别写入复核队列，`not_for_display=True`，不直接展示、不对外发送。

## 依赖与运行环境

- Python 3.11（实测 3.11.9）
- 依赖见 `requirements.txt`：pydantic、jsonschema、PyYAML、SQLAlchemy、pytest
- 无第三方境外数据发送 SDK；模型网关在本环境不可达，测试与对比使用接口桩 `tests/fixtures/gw_stub.py`，提示词模板、超时与回退逻辑均为生产形态。

```bash
pip install -r requirements.txt
python scripts/run_checks.py
```

预期输出：三组 pytest 全部通过，退出码 0；脚本打印退出码、召回率汇总与记录统计，并生成 `docs/checks/` 下的全部证据文件。

## 目录结构

```
api/app/kb/            改写模块（schema.py、rewrite.py、synonyms.yaml）
prompts/kb_rewrite/    提示词模板 v1
tests/                 测试与虚构样例
tests/fixtures/        检索桩、网关桩、同义词扩展、召回对比
scripts/run_checks.py  一键跑测试并生成机器可读证据
docs/checks/           证据目录（日志、对比报告、AC 台账、L0 记录）
```

## 验收标准对照

| AC | 判据 | 证据 |
| --- | --- | --- |
| AC1 | 输出全部通过 JSON Schema；校验失败与超时都走回退 | `docs/checks/test-rewrite.log`、`docs/checks/ac-states.log` |
| AC2 | 30 组样例上改写后召回率@10 不低于不改写（两种独立检索实现各测一遍） | `docs/checks/recall-comparison.csv`、`docs/checks/recall-comparison.md` |
| AC3 | 改写前后可见范围过滤条件完全相同 | `docs/checks/scope-invariance.log`、`docs/checks/ac-states.log` |
| AC4 | 每条改写记录都带提示词版本号 | `docs/checks/l0-record-sample.json`、`docs/checks/ac-states.log` |

详细复现步骤见仓库根目录 `DELIVERY.md`。