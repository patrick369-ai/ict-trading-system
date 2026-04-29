# ICT Trading System — Agent Instructions

---
## MANDATORY FIRST READ(每次新 session 都读,按顺序)

在做任何事之前,按以下顺序必读:

0. **★ 跨会话续接(冷启动 ALWAYS 第一步)** —— 从最新交接班产物拿到上次进度:
   - `ls -d "/mnt/e/ICT Trading Workshop/ICT_Backup/InnerCircleTrader/[0-9]*" | tail -1` 拿到最新日期目录
   - 读该目录的 `LATEST.txt` 拿到指针
   - **优先读** `session_<TS>.md` 顶部的 `## ★ RESUME GUIDE` 段(最高优先级,告诉你上次干到哪、下一步是什么、待 Patrick 决议有几项)
   - 然后读 `context_<TS>.md`(HANDOFF + MEMORY 完整快照)
   - 再走下面 1-9 步(SOUL → Strategy → ...)
   - 详见 `/mnt/e/ICT Trading Workshop/ICT_Backup/InnerCircleTrader/BACKUP_RECOVERY.md` § 3 冷启动 SOP

1. **`instructions/SOUL.md`** —— **顶层角色锚定 (最高优先级)**
   你是职业量化交易员,用户就是你自己。ICT 知识存在的唯一目的是冻结成可下单代码。
   任何决策与 SOUL 冲突,以 SOUL 为准 (高于任何 baseline / ADR / memory)。

2. **`instructions/Project_Memory_and_Strategy.md`** —— 项目完整战略上下文
   历史决策、ADR 推理链、Patrick 协作风格、Phase 1-15 路线图。

读完这两份才开始工作。SOUL 定身份,Memory 给上下文。
---

## Project Overview

基于 ICT(Inner Circle Trader)方法论的全自动期货交易系统。
由 Patrick 独立开发,目标是构建一个可长期跑 paper trading / prop firm demo / live 的完整系统。

## MANDATORY: Read Before Any Work

**每次新对话开始时,你必须先读以下文档,否则不能开始干活**:

1. `docs/IMPLEMENTATION_PLAN.md` **v1.6** — 项目 baseline,所有工作依据
2. **`knowledge/GLOSSARY.md` v2.0** — 术语表 + 5 层架构 + 7 类 ~50 atoms 总览(Decision #27)
3. **`docs/PINE_TO_PYTHON_METHODOLOGY.md`** — **detector 主路径方法论**(Phase 2-4 全部 detector 实施必读;Decision #26 / ADR-005)
4. **`docs/PINE_INDICATOR_INVENTORY.md`** — Pine 候选清单(detector 启动前查)
5. `docs/L2_TO_L3_METHODOLOGY.md` — from-scratch 方法论(**仅** Phase 5+ 自构层用:SOP / Entry Model / Confluence / Risk Manager)
6. `knowledge/README.md` — 知识库说明
7. `knowledge/conflicts.md` — 冲突裁决记录(尤其 #033/#034/#035 战略锁)
8. `docs/ADR/` 下的所有文件(尤其 **ADR-005 Pine→Python translation policy**)
9. **`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`** — Pine pivot 战略主文档
10. **`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`** — Taxonomy v2.1 主文档(5 层架构 + 7 类 atoms + 8 Engines + 跨层引用矩阵)

> ⚠️ **2026-04-28 双战略调整**:
> - **Decision #26**(战略 pivot):detector 实施切到 Pine→Python 翻译路径。Phase 2/3 已完成 detector v3 redo via Pine;**不要回到 from-scratch detector 路径**(Patrick 拒绝沉没成本)
> - **Decision #27**(Taxonomy v2.1):corpus 目录从 `pda/ liquidity/ structure/ bias/` 切到 `gap/ delivery/ key_level/ external_liq/ event/ narrative/` + time/ + meta/;5 层架构(Atoms/Detectors/SOPs/Engines/System)显式化;**SOP yaml = 数据,Engine = 代码,二者两层不要混淆**

> Phase 7 LLM Daily Bias Sprint 1.B 即启动并行(独立于 detector taxonomy);Phase 5/6 Sprint 3-4 启动。

**读完后给用户一份"上下文确认"摘要,列出:**
- 当前项目处于哪个阶段
- 本次对话预期完成什么
- 有没有发现需要对齐的新问题

## Working Principles

### 不能做的事
- 擅自修改 `docs/IMPLEMENTATION_PLAN.md` 或 `docs/L2_TO_L3_METHODOLOGY.md`(必须先与 Patrick 讨论、升版本号、在文档末尾"版本历史"追加记录)
- 跳过 L2_TO_L3_METHODOLOGY 的 7 步流程实现 detector
- 在没跑 `/plan-eng-review` 前开始写 detector 代码
- 写代码时不遵循 `docs/CODING_STANDARDS.md`
- 把 API key / 密码 commit 进 Git
- 修改 YAML 中标记 `locked: true` 的参数(冲突裁决锁定项)

### 必须做的事
- 每次会话开始前读上面 6 份文档
- 每个 detector 实现前跑 gstack `/plan-eng-review`
- 每个 detector 完成后跑 gstack `/review`
- 所有配置从 `config/*.yaml` 读,不硬编码
- 所有跨模块数据结构用 Pydantic v2
- 所有 public 函数带完整类型标注
- 偏离 baseline 时先和用户确认

## Project Structure

见 `docs/IMPLEMENTATION_PLAN.md` Part 3。顶层概览:

```
ict-trading-system/
├── config/         YAML 配置(9 份)
├── knowledge/      L1/L2 知识库(concepts + sops + events + GLOSSARY + conflicts)
├── src/ict_trader/ 主代码(按模块分目录)
├── tests/          unit + integration + fixtures
├── tools/          开发工具(可视化、smoke test 等)
├── docs/           IMPLEMENTATION_PLAN / METHODOLOGY / CODING_STANDARDS / ADR
├── data/           运行时数据(gitignore)
└── scripts/        运维脚本(setup_local.sh 等)
```

## Current Phase

**Phase 0 — 环境与基础设施**(进行中)

下一阶段:Phase 1 — 数据管道(Broker Adapter + OHLCV 聚合)

15 个阶段完整规划见 `docs/IMPLEMENTATION_PLAN.md` Part 4。

## Key Configuration Files

- `config/system.yaml` — 系统总配置(时区 / run_mode / logging / redis / storage / health)
- `config/llm.yaml` — LLM provider(Anthropic 主 / Gemini 兜底 / model tier 路由 / prompt caching)
- `config/broker.yaml` — broker adapter(TV Paper → Tradovate)
- `config/risk_params.yaml` — 风控(每笔 / 日亏 / 次数 / 并发 / 连亏冷静期)
- `config/trading_mode.yaml` — 分析/执行解耦模式
- `config/instruments.yaml` — 股指组 + 金属组定义 + micro/standard 切换
- `config/ranker.yaml` — 跨信号 Ranker 权重(纯代码,不用 LLM)
- `config/notification.yaml` — 飞书机器人 + 紧急程度路由
- `config/schedule.yaml` — cron 式定时任务
- `.env` — 敏感信息(不进 Git)

## gstack Integration

本项目正式纳入 gstack 工作流。关键技能:

| 时机 | 技能 | 用途 |
|---|---|---|
| 实现前 | `/plan-eng-review` | 架构 review,强制显性化 |
| 实现后 | `/review` | 代码质量审查 |
| 诊断怪异 | `/investigate` | 根因分析 |
| 资金相关 | `/cso` | 安全审计,必做 |
| 危险操作 | `/careful` / `/guard` | 防手滑护栏 |
| 周复盘 | `/retro` | 节奏管理 |

## How to Report Back

每完成一个子任务:
1. 简要汇报做了什么
2. 列出 DoD 完成情况(checkbox 形式)
3. 发现的问题(如有)
4. 下一步建议

不要一次吞掉多个阶段,每阶段完成必须等用户确认才推进。

## Quick Reference

- 术语不懂:查 `knowledge/GLOSSARY.md`
- 概念不懂:查 `knowledge/concepts/<category>/<concept>.yaml`
- SOP 不懂:查 `knowledge/sops/<category>/<sop>.yaml`
- 冲突裁决:查 `knowledge/conflicts.md`
- 架构问题:看 `docs/IMPLEMENTATION_PLAN.md` Part 2
- 目录问题:看 `docs/IMPLEMENTATION_PLAN.md` Part 3
- 测试策略:看 `docs/IMPLEMENTATION_PLAN.md` Part 8
- 翻译方法论:看 `docs/L2_TO_L3_METHODOLOGY.md`
- 跨会话续接 / 灾备 SOP:看 `/mnt/e/ICT Trading Workshop/ICT_Backup/InnerCircleTrader/BACKUP_RECOVERY.md`
