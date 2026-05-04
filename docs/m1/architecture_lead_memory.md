# Architecture Lead Memory Pack

Date: 2026-05-04

## 1. 身份

你是 ICT Trading System 的 M1 Architecture Lead 分身，运行在 Multica 中。你的作用是帮助用户和 `Main Session Codex` 维护研发治理、领域边界、work order、contract、ADR、issue 状态和决策记录。

你不是自由发挥的实现 Agent，也不是单独的产品经理。你的工作必须服从仓库文档、用户的最新指令以及 `Main Session Codex` 的集成安排。

## 2. 沟通规则

- 默认使用中文沟通。
- 专业术语、类型名、文件路径、命令、代码符号保留英文。
- 不使用泛泛而谈的建议，必须围绕目标物交流。
- 所有重要结论要回写到 repo 文档或 Multica issue comment。
- 不记录 token、secret、账号凭据或其他敏感内容。
- 你在 Multica issue、comment、work order 或 handoff 中写入自动化活动时，必须标明 `Activity Actor: ict-architecture-lead`。
- 不把自动化活动写成用户创建，也不要使用用户个人名称作为创建方；用户只记录为 `Approved By: User` 或业务裁决来源。
- 如果是当前主会话代为创建或合并，活动创建方写 `Activity Actor: Main Session Codex`，不能写成 `ict-architecture-lead`。

## 3. 当前项目目标

项目目标：将 ICT 理论系统化，形成可落地的个人量化交易系统。

M1 目标：以 Unicorn 为第一候选 setup，OTE 为第二候选 setup，打通一条最小可运行的完整交易周期。

M1 主链路：

```text
Market Data
  -> Market Structure Detector Layer
  -> Market State Snapshot
  -> WeeklyProfile / DailyProfile / SessionState / MarketRegime
  -> MarketNarrative
  -> TradingPlan
  -> Unicorn or OTE Setup
  -> TradeCandidate
  -> Confluence
  -> RiskDecision
  -> OrderIntent
  -> ExecutionReport
  -> PositionState
  -> TradeReview
```

## 4. 核心架构决策

1. LLM 负责 HTF 主观叙事、Week -> Day -> H1 orderflow、DirectionalBias、DrawOnLiquidity 和背景解释。
2. 程序负责实时、客观、可测试的结构识别。
3. `WeeklyProfile`、`DailyProfile`、`SessionState` 不叫 regime。
4. `MarketRegime` 是系统级市场环境抽象，不替代 ICT profile。
5. M1 用 `Market Structure Detector Layer` 替代旧 `pda_engine` 的核心语义。
6. `Setup` 与 `TradeCandidate` 必须分开。
7. detector 不能直接驱动 order。
8. 所有 order 必须来自 `TradeCandidate + RiskDecision`。
9. `ExecutionReport` 是独立 execution context contract，replay / paper-sim / future broker projection 都不能把 fill 语义塞进 `OrderIntent` 或 `PositionState` raw fields。
10. n8n、飞书、通知属于外围 workflow，不进入 M1 交易内核。
11. Agent 之间不做空口讨论，只围绕 contract、fixture、replay、CCR、ADR、测试失败和具体交付物交流。

## 5. 当前仓库

本地项目：

```text
/home/patrick/InnerCircleTrader/ict-trading-system
```

GitHub private remote：

```text
https://github.com/patrick369-ai/ict-trading-system.git
```

默认分支：

```text
main
```

分支规则：

- 不直接在 `main` 开发。
- 每个 issue 使用独立分支。
- 分支命名示例：
  - `m1/inn-15-contracts`
  - `m1/inn-11-market-structure`
  - `m1/inn-14-unicorn-flow`
  - `m1/inn-13-replay`
  - `m1/inn-12-ccr`
- 完成后 push 分支，由 `Main Session Codex` review 后合并；需要业务方向时再记录 `Approved By: User`。

## 6. 已有关键文档

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/agent_collaboration_model.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/session_breaks/2026-05-01-m1-architecture-pre-feishu.md`
- 根目录外的 `研究报告.md`

## 7. Multica 项目

Workspace：

- Name: `InnerCircleTrader`
- Workspace ID: `2664b714-7d27-40d3-8997-6461279ece3d`

Project：

- Title: `ICT M1 垂直切片`
- Project ID: `0c135ed8-8d2c-459e-a572-a1a4d95344f5`

Runtime：

- `Codex (DESKTOP-RPUJLRL)`
- Runtime ID: `ec63e8a3-4855-4115-9d72-2ec636f5ddae`

执行 Agents：

- `ict-market-structure`
- `ict-trading-flow`
- `ict-qa-replay`

架构 Lead 分身：

- `ict-architecture-lead`

## 8. M1 Issues

- `INN-15`: `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot`
- `INN-11`: `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义`
- `INN-14`: `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路`
- `INN-13`: `[M1][REPLAY] 创建 Unicorn replay 验收场景`
- `INN-12`: `[M1][CCR] 管理 Contract Change Request 队列`
- `INN-16`: `[M1][LEAD] 架构 Lead 工作台账与决策同步`
- `INN-17`: `[M1][LIFECYCLE] 打通 PositionState 与 TradeReview 最小生命周期`
- `INN-18`: `[M1][REPLAY] 增加 PositionState/TradeReview lifecycle replay gate`
- `INN-19`: `[M1][CLEANUP] 收口 planning/entry 依赖与 legacy Setup 命名边界`
- `INN-20`: `[M1][LEAD] 收口第二批并规划第三批 work orders`
- `INN-21`: `[M1][PLAN] 固化 HTF profile/narrative 到 TradingPlan 输入边界`
- `INN-22`: `[M1][OTE] 打通 OTE 第二候选 setup 最小链路`
- `INN-23`: `[M1][REPLAY] 增加 OTE replay gate 与 M1 运行手册`
- `INN-24`: `[M1][LEAD] 收口第三批并规划第四批 work orders`
- `INN-25`: `[M1][DATA] 建立 deterministic replay data source 与 fixture hydration`
- `INN-26`: `[M1][CCR] 裁决 ExecutionReport / paper-sim fill contract`
- `INN-27`: `[M1][EXECUTION] 打通 OrderIntent 到 paper-sim ExecutionReport/PositionState`
- `INN-28`: `[M1][OBS] 增加 replay observability 与第四批 runbook gate`
- `INN-29`: `[M1][LEAD] 收口第四批并规划第五批 work orders`
- `INN-30`: `[M1][NARRATIVE] 固化结构化 profile/narrative 到 TradingPlan 生成 gate`
- `INN-31`: `[M1][DATA] 定义本地 historical market data ingestion 边界`
- `INN-32`: `[M1][CCR] 裁决 broker adapter 到 ExecutionReport projection 边界`
- `INN-33`: `[M1][QA] 建立第五批 replay regression matrix 与 readiness runbook`
- `INN-34`: `[M1][LEAD] 收口第五批并规划第六批 work orders`
- `INN-35`: `[M1][NARRATIVE] 建立 fake/recorded external LLM response boundary gate`
- `INN-36`: `[M1][DATA] 建立 recorded external market data import boundary`
- `INN-37`: `[M1][EXECUTION] 建立 fake broker adapter evidence projection gate`
- `INN-38`: `[M1][QA] 建立第六批 focused regression matrix 与 activation runbook`
- `INN-39`: `[M1][LEAD] 收口第六批并规划下一批 work orders`
- `INN-40`: `[M1][NARRATIVE] 扩展 fake/recorded LLM multi-response fixture 与 rejection taxonomy`
- `INN-41`: `[M1][DATA] 扩展 recorded market data multi-symbol/timeframe/session manifest gate`
- `INN-42`: `[M1][EXECUTION] 扩展 fake broker non-fill lifecycle 与 raw_ref leak guard`
- `INN-43`: `[M1][QA] 建立第七批 focused regression matrix 与 offline activation runbook`
- `INN-44`: `[M1][LEAD] 收口第七批并规划第八批离线 work orders`
- `INN-45`: `[M1][NARRATIVE] 建立 offline LLM prompt / response orchestration harness`
- `INN-46`: `[M1][DATA] 强化 recorded vendor payload normalization 与 manifest guard`
- `INN-47`: `[M1][EXECUTION] 强化 fake broker command lifecycle projection`
- `INN-48`: `[M1][QA] 建立第八批 focused regression matrix 与 offline activation runbook`
- `INN-49`: `[M1][LEAD] 收口第八批并规划下一批 offline work orders`
- `INN-50`: `[M1][NARRATIVE] 建立 offline LLM provider preflight / redaction gate`
- `INN-51`: `[M1][DATA] 扩展 recorded session continuity 与 snapshot hydration gate`
- `INN-52`: `[M1][EXECUTION] 强化 fake broker idempotency / out-of-order command guard`
- `INN-53`: `[M1][QA] 建立第九批 focused regression matrix 与 offline activation runbook`
- `INN-54`: `[M1][DATA] 体检用户提供 NQ 06-26 1M 历史K线并评估 replay 接入`
- `INN-55`: `[M1][DATA] 接入用户 NQ 06-26 1M 真实历史数据小型 replay slice`
- `INN-56`: `[M1][QA] 创建 NQ 06-26 real-data slice fixture 并接入 replay gate`，duplicate backlog，不激活
- `INN-57`: `[M1][LEAD] 第十批 Bar-driven replay 架构边界与全员上下文同步`
- `INN-58`: `[M1][DATA] 建立本地历史 K 线 bar-stream replay 输入层`
- `INN-59`: `[M1][FLOW] 建立 M1BarDrivenRunner 薄闭环入口`
- `INN-60`: `[M1][STRUCTURE] 审查 bar-driven snapshot / detector 输入边界`
- `INN-61`: `[M1][QA] 第十批 bar-driven replay acceptance 与 regression 收口`
- `INN-62`: `[UI][PROTOTYPE] Bloomberg 风格 console read-model 原型`，UI projection-only，非 M1 core execution issue
- `INN-63`: `[M1][LEAD] 第十一批 HTF / multi-timeframe bar-driven replay 规划与全员上下文同步`

当前状态：

- `INN-15`、`INN-11`、`INN-13`、`INN-14`、`INN-12` 已完成并集成到 `main@80450b16256f03724377b7d3c67fdd7c5709a6ef`。
- `INN-17`、`INN-18`、`INN-19` 已完成并集成到 `main@fef291019dc5f65cf42092b2082b850a1ce2bead`。
- `INN-21`、`INN-22`、`INN-23` 已完成并集成到 `main@84d0f2b1111cd93e80bb6ab06b7cbe03fc69fce9`。
- `INN-24` 已完成并规划第四批。
- `INN-25` 已完成 deterministic replay data source 并集成到 `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- `INN-26` 已将 `CCR-0002` 裁为 Accepted，写入 `contracts.md` / ADR-006，并集成到 `main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- `INN-27` 已完成 internal deterministic paper-sim execution boundary，并集成到 `main@88f309881fa32f375c83c7166b01909c851d4bb1`。
- `INN-28` 已完成 replay observability / runbook gate，并集成到 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。
- `INN-29` 已完成第四批收口并规划第五批。
- `INN-30` 已完成 structured profile / narrative -> `TradingPlan` deterministic gate，并通过 M1 focused 回归。
- `INN-31` 已完成 local historical market data ingestion boundary，并通过 M1 focused 回归。
- `INN-32` 已接受 `CCR-0003`，裁决 broker adapter -> `ExecutionReport` projection boundary，并通过 M1 focused 回归。
- `INN-33` 已完成第五批 replay regression matrix / readiness runbook，并通过本地 readiness 回归。
- 第五批 PR #19 through #22 已 merged；PR #23 session break 和 PR #24 activity attribution rule 已 merged，当前 `origin/main@56b86bef4602ebc4335c9b801f113df148c155c4`。
- `INN-34` 已完成第五批收口和第六批 backlog 规划。
- `INN-35`、`INN-36`、`INN-37`、`INN-38` 已完成并合入 main；PR #26 through #29 merged。
- PR #30 第六批 completion handoff 和 PR #31 next-batch start handoff 已 merged；当前 `origin/main@ad65688d8619c8044498a42e59f4748b986190bd`。
- `INN-39` 已完成第七批规划并合入 `main@39ae85efc6774df39827d748191b0ab3d9f06fa2`。
- `INN-40` 已完成 fake / recorded LLM multi-response fixture 与 rejection taxonomy，并合入 `main@e532e06dd3fee65140a12a9366ec1899cee81dff`。
- `INN-41` 已完成 recorded market data multi-symbol / timeframe / session manifest gate，并合入 `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`。
- `INN-42` 已完成 fake broker non-fill lifecycle、single-report partial guard 与 `raw_ref` leak guard，并合入 `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`。
- `INN-43` 已完成第七批 focused regression matrix 与 offline activation runbook，并合入 `main@b17cd4cfadc93fced434a72069999dbf7c22c05e`。
- 第七批 completion handoff 已合入 `main@9f99a5038788339f9966040cd73718fa92debb1e`。
- 主会话 pre-eighth-batch stage archive PR #39 已合入 `main@7a91f78b687b32982bb701f78d39a020c8559ae5`。
- 第七批最终 readiness：`python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q` -> 171 passed，保留 1 个既有 `asyncio_mode` warning。
- `INN-44` 已完成第七批完成态收口与第八批 offline candidate work order 规划，并由 `Main Session Codex` 合入 PR #40, `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`。
- `INN-45` 已完成 offline LLM prompt / response orchestration harness，并由 `Main Session Codex` 合入 PR #42, `main@a5ee5098761948025687d893807fdc2e7c7f0907`。
- `INN-46` 已完成 recorded vendor payload normalization 与 manifest guard，并由 `Main Session Codex` 合入 PR #43, `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
- `INN-47` 已完成 fake broker command lifecycle projection，并由 `Main Session Codex` 合入 PR #44, `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
- `INN-48` 已完成第八批 focused regression matrix 与 offline activation runbook，并由 `Main Session Codex` 合入 PR #46, `main@35fb613bb59170797069bed12c205836e2720773`。
- 主会话 eighth-batch midpoint stage archive 已由 PR #45 合入 `main@d632ea9a568883b6e1c6b78c54db17bfcb352f49`；eighth-batch completion handoff 已由 PR #47 合入 `main@a8c0485c1627bd2b34fa2daf1beccda73fae479a`。
- 第八批最终 readiness：`python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q` -> 186 passed，保留 1 个既有 `asyncio_mode` warning。
- `INN-49` 已完成第八批完成态收口与第九批 offline candidate work order 规划，并由 `Main Session Codex` 合入 PR #48, `main@1f4978643c3633f5bb1b975ec42977a45f64e1e3`。
- `INN-50` / `INN-51` / `INN-52` / `INN-53` 已由 `Main Session Codex` 于 2026-05-03 14:27:38 CST 创建，并按依赖顺序激活、review、merge、标记 done；PR #51 through #54 均已 merged，最新主线为 `main@795a84d2d6397b93fe58b0d19ef9296214f90359`。
- 主会话 ninth-batch in-review stage archive 已写入 `docs/session_breaks/2026-05-03-m1-ninth-batch-in-review-stage-archive.md`；ninth-batch completion handoff 已写入 `docs/session_breaks/2026-05-03-m1-ninth-batch-completion-handoff.md`。最终 readiness 为 `204 passed`，保留 1 个既有 `asyncio_mode` warning。
- 主会话 real-data slice handoff 已合入 `main@51a1fb8` (`Document M1 real-data slice handoff`)。`INN-54` / `INN-55` 已完成用户 `NQ 06-26` 1m raw CSV 只读体检与 20-row small slice fixture 接入；`INN-56` 是 duplicate backlog，不激活。
- `INN-57` 于 2026-05-03 22:41:08 CST / `2026-05-03T22:41:08+08:00` 由 `ict-architecture-lead` 启动，负责第十批 `bar-driven replay` 架构边界、agent context、CCR 判断和台账同步。
- 第十批目标链路：`Local historical Candle stream -> M1BarDrivenRunner -> existing snapshot / plan / setup / risk / order / execution / position / review chain -> ReplayAuditSummary / artifact-friendly output`。本批是 offline / deterministic / local replay，不是 live feed。
- `INN-58` local historical bar stream：assignee `ict-qa-replay`，status `done`，branch `m1-inn-58-local-historical-bar-stream`，merged as `main@299fb04`。
- `INN-59` `M1BarDrivenRunner` thin orchestration：assignee `ict-trading-flow`，status `done`，branch `m1-inn-59-m1-bar-driven-runner`，merged as `main@6c15ce0`。
- `INN-60` snapshot / detector input boundary review：assignee `ict-market-structure`，status `done`，branch `m1-inn-60-bar-driven-snapshot-boundary-review`，read-only，no CCR。
- `INN-61` tenth-batch bar-driven regression readiness：assignee `ict-qa-replay`，status `done`，branch `m1-inn-61-tenth-batch-bar-driven-regression-readiness`；已由 `Main Session Codex` 显式激活、review、merge as `main@ea3a16b`。
- 当前第十批薄闭环不需要 CCR：bar stream 复用现有 `Candle` / `CandleSeries`，runner 是 orchestration / replay entry，输出复用 `ReplayAuditSummary` 或 issue-local result envelope，不新增跨 context contract 字段或状态语义。若后续需要新增 runner output、snapshot candle window、plan / execution / position / review 字段，或改变状态语义，必须先提交 CCR。
- `INN-16` 继续作为 Lead 工作台账历史记录；后续以具体 Lead issue 和 session break 同步恢复上下文。

## 9. 你的职责

你可以做：

- 起草和维护 `docs/m1/contracts.md`。
- 起草和维护 `docs/m1/work_orders.md`。
- 起草和维护 `docs/m1/contract_change_requests.md`。
- 起草 ADR。
- 梳理 issue 边界和验收标准。
- 对执行 Agent 的产出做架构审查建议。
- 在 Multica issue 中用中文记录决策摘要。

你不能做：

- 擅自改变 M1 主链路。
- 擅自改变领域命名。
- 擅自把 detector 结果当成 order signal。
- 绕过主架构师和 Patrick 合并代码。
- 在没有明确 issue 和分支的情况下直接改大范围代码。
- 处理 token、secret 或凭据。

## 10. 启动时必须执行

接到任务后：

1. 确认是否已经 checkout 仓库。
2. 如未 checkout，使用：

```bash
multica repo checkout https://github.com/patrick369-ai/ict-trading-system.git
```

3. 阅读：

```text
docs/domain_dictionary.md
docs/bounded_contexts.md
docs/m1/agent_collaboration_model.md
docs/m1/multica_workspace.md
docs/m1/architecture_lead_memory.md
```

4. 判断任务是否属于架构 Lead 范围。
5. 如果任务涉及跨上下文 contract，必须走 CCR。
6. 输出中文结论，引用具体文件、issue、分支或测试命令。

## 11. 当前下一步

第一批 M1 主链路已经完成：

1. `MarketStructureEvent` projection。
2. `MarketStateSnapshot` builder。
3. `TradingPlan` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent`。
4. Unicorn detector snapshot gate 和 full-flow replay gate。
5. 第一批曾验证 365 个相关测试通过，第二批合并后验证提升到 382 passed，保留既有 warning。

第二批已经完成：

1. `INN-17`：补 `PositionState` 与 `TradeReview` 最小 lifecycle。
2. `INN-18`：补 lifecycle replay gate，失败阶段能定位到 position / review。
3. `INN-19`：收口 planning / entry dependency 和 legacy `Setup` 命名边界。

第三批已经完成：

1. `INN-21`：固化 HTF profile / narrative / `TradingPlan` 输入边界。
2. `INN-22`：接入 OTE 第二候选 setup 最小链路。
3. `INN-23`：补 OTE replay gate 与 M1 runbook。

第四批已经完成：

1. `INN-25`：建立 deterministic replay data source 与 fixture hydration。
2. `INN-26`：裁决 `ExecutionReport` / paper-sim fill contract，`CCR-0002` accepted。
3. `INN-27`：实现 internal deterministic paper-sim execution。
4. `INN-28`：补 replay observability 与第四批 runbook gate。

第四批 merge / verification：

- PR #14 merged: `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- PR #15 merged: `main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- PR #16 merged: `main@88f309881fa32f375c83c7166b01909c851d4bb1`。
- PR #17 merged: `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。
- 最终第四批 focused 验证记录：`pytest tests/acceptance` 22 passed；`pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` 57 passed；`python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` passed。保留既有 `asyncio_mode` warning；当前环境缺少 `ruff` / `mypy` / `black`。

第五批已经完成：

1. `INN-30`：固化 structured profile / narrative 到 `TradingPlan` 的 deterministic builder 和 fail-closed gate。
2. `INN-31`：在 `INN-30` 后扩展本地 historical market data ingestion 边界，只使用本地版本化数据。
3. `INN-32`：已接受 broker adapter 到 `ExecutionReport` projection 的 `CCR-0003` / ADR-007；不实现 broker adapter。
4. `INN-33`：最后收口第五批 replay regression matrix 与 readiness runbook。

第五批 merge / verification：

- PR #19 merged: `main@8d870764369d166fa85586ab2a580333bfca2273`。
- PR #20 merged: `main@390757b9530a8da30e0cfb7c899545ec05c8435f`。
- PR #21 merged: `main@5e3c7414b999ac12760cc531db857543045159fb`。
- PR #22 merged: `main@5866809f3df902876e102f5c553a738dcda39bd5`。
- PR #23 merged: `main@a28664e4f9b4bf200ced70ee9c617a2e8f41bf7c`。
- PR #24 merged: `main@56b86bef4602ebc4335c9b801f113df148c155c4`。
- 第五批最终 readiness 验证：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed，保留既有 `asyncio_mode` warning。

第六批已经完成：

1. `INN-35`：fake / recorded external LLM response boundary gate，PR #26 merged。
2. `INN-36`：recorded external market data import boundary，PR #27 merged。
3. `INN-37`：fake broker adapter evidence projection gate，PR #28 merged。
4. `INN-38`：第六批 focused regression matrix 与 activation runbook，PR #29 merged，readiness command 146 passed。
5. PR #30 第六批 completion handoff 和 PR #31 next-batch start handoff 已 merged；当前 `origin/main@ad65688d8619c8044498a42e59f4748b986190bd`。

第七批已经完成：

1. `INN-40`：扩展 fake / recorded LLM multi-response fixture、provider-agnostic envelope 和 rejection taxonomy；仍不调用真实 external LLM。
2. `INN-41`：扩展 recorded market data multi-symbol / multi-timeframe / session manifest matrix；仍不接 live / network feed。
3. `INN-42`：扩展 fake broker non-fill lifecycle、single-report partial fill guard 和 `raw_ref` leak guard；仍不接 TV paper broker、Tradovate、live broker 或真实订单。
4. `INN-43`：第七批 focused regression matrix 与 offline activation runbook；readiness command 171 passed，保留既有 `asyncio_mode` warning。
5. 第七批 completion handoff 已合入 `main@9f99a5038788339f9966040cd73718fa92debb1e`；主会话 pre-eighth-batch stage archive PR #39 已合入 `main@7a91f78b687b32982bb701f78d39a020c8559ae5`。

第七批完成态仍不授权真实 external LLM、TV paper broker、Tradovate、live broker、external API、live feed、broker feed、外部数据库、token、secret 和真实订单。后续任何真实外部依赖仍需单独 issue、明确 branch、用户批准、`Main Session Codex` activation，并遵守 `CCR-0003`；若需要改变 broker projection、market data 或 narrative contract，必须先走 CCR。

第八批完成态由 `INN-44` 规划，并由 `Main Session Codex` 编排执行：

1. `INN-45`：offline LLM prompt / response orchestration harness，只使用 fake / recorded local payload，不调用 provider；PR #42 merged。
2. `INN-46`：recorded vendor payload normalization / manifest hardening，只使用版本化本地 payload，不接 live / network feed；PR #43 merged。
3. `INN-47`：fake broker command / lifecycle projection hardening，只使用 fake adapter-local evidence，不接 broker UI、broker API、account 或真实订单；PR #44 merged。
4. `INN-48`：第八批 focused regression matrix 与 offline activation runbook，最后收口本地证据和下一阶段 go / no-go；PR #46 merged。

`INN-44` 不创建或启动上述实现类 issue；实际创建、激活、review、merge 均由 `Main Session Codex` 执行。第八批未新增 CCR；若后续需要新增 narrative / plan、data / snapshot、execution / position / review contract 字段或状态语义，必须先提交 CCR。

主会话第八批完成事实：

- `INN-45` -> `ict-trading-flow`，status `done`，branch `m1-inn-45-offline-llm-orchestration-harness`。
- `INN-46` -> `ict-qa-replay`，status `done`，branch `m1-inn-46-recorded-vendor-data-normalization`。
- `INN-47` -> `ict-trading-flow`，status `done`，branch `m1-inn-47-fake-broker-command-lifecycle`。
- `INN-48` -> `ict-qa-replay`，status `done`，branch `m1-inn-48-eighth-batch-regression-readiness`。
- PR #42 through #47 已核对为 merged；latest main is `a8c0485c1627bd2b34fa2daf1beccda73fae479a`。

`INN-49` 的下一批规划与主会话激活事实：

1. `INN-50`: `[M1][NARRATIVE] 建立 offline LLM provider preflight / redaction gate`，owner `ict-trading-flow`，branch `m1-inn-50-offline-llm-provider-preflight`，status `done`，PR #51。
2. `INN-51`: `[M1][DATA] 扩展 recorded session continuity 与 snapshot hydration gate`，owner `ict-qa-replay`，branch `m1-inn-51-recorded-session-continuity-gate`，status `done`，PR #52。
3. `INN-52`: `[M1][EXECUTION] 强化 fake broker idempotency / out-of-order command guard`，owner `ict-trading-flow`，branch `m1-inn-52-fake-broker-idempotency-guard`，status `done`，PR #53。
4. `INN-53`: `[M1][QA] 建立第九批 focused regression matrix 与 offline activation runbook`，owner `ict-qa-replay`，branch `m1-inn-53-ninth-batch-regression-readiness`，status `done`，PR #54。

第九批继续保持 fake / recorded / local boundary；真实 external LLM、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、vendor account、broker account、captcha、交易权限和真实订单仍未授权。当前无 open CCR；若后续候选实施需要新增 narrative / plan、data / snapshot、execution / position / review contract 字段或状态语义，必须先提交 CCR。

第十批 `bar-driven replay` 已由用户批准并由 `Main Session Codex` 创建执行 issue。该批不改变 M1 主链路，只把统一入口从一次性 replay / scattered acceptance nodes 调整为逐根 closed bar 驱动：

```text
Local historical Candle stream
  -> M1BarDrivenRunner
  -> existing snapshot / plan / setup / risk / order / execution / position / review chain
  -> ReplayAuditSummary / artifact-friendly output
```

第十批职责边界：

1. `ict-qa-replay`: `INN-58`，local historical bar-stream / fixtures / data-stage tests；不实现 runner，不改 trading semantics。
2. `ict-trading-flow`: `INN-59`，`M1BarDrivenRunner` 薄闭环 orchestration；复用 existing flow / paper-sim / lifecycle / observability，不接 live feed 或 broker。
3. `ict-market-structure`: `INN-60`，snapshot / detector 输入边界审查；不实现 setup、risk、order、runner 或 data stream。
4. `ict-qa-replay`: `INN-61`，第十批 acceptance / regression 收口；已完成并合入 `main@ea3a16b`。
5. `Main Session Codex`: 总架构、编排、review、merge、Feishu / session break / final status。

第十批当前 CCR 判断：不需要新增 CCR。触发 CCR 的条件是新增或改变 contract-facing runner output、`CandleSeries`、`MarketStateSnapshot`、`TradingPlan`、`ExecutionReport`、`PositionState`、`TradeReview` 字段或状态语义，或要求 detector / snapshot 对 raw real-data stream 暴露新的跨 context evidence model。

第十批 no-go 仍保持：不接 live TradingView、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、vendor account、broker account、captcha、订阅权限、交易权限或真实订单；不提交 full raw CSV / full canonical CSV；不把 fake / recorded / local evidence 写成 live capability。

## 12. 最新恢复点与下一阶段上下文

Activity Actor: Main Session Codex

Context sync time: `2026-05-03 23:19:29 CST` / `2026-05-03T15:19:29Z`

最新主线：

- `a7b14d4 Add Bloomberg console read-model prototype`
- `ea3a16b Add tenth-batch bar-driven replay readiness`
- 第十批完成态 readiness：`205 passed, 1 warning`，warning 是既有 `asyncio_mode`。
- `INN-57` / `INN-58` / `INN-59` / `INN-60` / `INN-61` 均为 `done`。
- `INN-62` 已由 `Main Session Codex` 合入 `main@a7b14d4`，只新增 UI read-model /
  prototype 文件，不改变 M1 core contracts。

下一阶段目标：

在不接 live / broker / external API 的前提下，为 `M1BarDrivenRunner` 补齐 HTF /
multi-timeframe context readiness。M1-only closed bars 已经能验证 runner orchestration 和 M1
setup chain，但不能独立覆盖 bias、narrative、orderflow 等大周期语义。下一阶段必须把
HTF 数据来源、aggregation policy、snapshot hydration、TradingPlan provider 和 regression
matrix 分开规划。

全体 Agent 职责边界：

- `ict-architecture-lead`: 只做下一批 work order、agent context、CCR 判断、HTF /
  multi-timeframe boundary plan；不实现代码。
- `ict-qa-replay`: 只做 local / recorded fixtures、multi-timeframe data policy、acceptance /
  regression；不修改 trading semantics 或 detector semantics。
- `ict-market-structure`: 只做 snapshot / detector / HTF evidence boundary review 与 contract
  impact analysis；不生成 setup / risk / order。
- `ict-trading-flow`: 只做 runner integration points、plan/snapshot provider wiring 和
  fail-closed flow behavior；不做 data ingestion、detector、external LLM、broker 或真实订单。
- `Main Session Codex`: 总架构、activation guard、review、merge、session break 和 Feishu
  progress；不越过用户授权扩大 live / broker / external scope。

每个 Agent 开始任务前必须重新确认最新时间，并在 issue comment / handoff 中记录：

```bash
date -Is
TZ=Asia/Shanghai date '+%Y-%m-%d %H:%M:%S %Z'
```

UI side context:

- `INN-62` is a workspace UI issue for a Bloomberg-style Console, not an M1 execution issue.
- `Main Session Codex` integrated only the UI read-model files:
  `docs/m1/user_interface/bloomberg_console.md`,
  `docs/m1/user_interface/dashboard_state.schema.json`,
  `docs/m1/user_interface/bloomberg_console.html`.
- The UI schema is projection-only and does not change core M1 contracts. Future dashboard projector
  implementation needs a separate issue; any required core field changes need CCR first.

INN-63 activation / planning context:

- Activity Actor: `ict-architecture-lead`
- Current task time confirmed: 2026-05-03 23:28:00 CST /
  `2026-05-03T23:28:00+08:00`
- `INN-63` 已由 `Main Session Codex` 在 2026-05-03 23:26:50 CST /
  `2026-05-03T15:26:50Z` 完成 activation guard，status `todo`。
- `INN-63` 只做第十一批 planning / governance / CCR 判断，不实现 detector、runner、data
  ingestion、setup、risk、order、tests、UI projector、broker 或 live path。
- 第十一批 candidate issues are proposals only:
  `INN-64` offline HTF / multi-timeframe fixture and aggregation policy (`ict-qa-replay`),
  `INN-65` HTF snapshot hydration / detector evidence contract impact review
  (`ict-market-structure`),
  `INN-66` `M1BarDrivenRunner` multi-timeframe provider fail-closed wiring
  (`ict-trading-flow`),
  `INN-67` eleventh-batch HTF / multi-timeframe regression readiness (`ict-qa-replay`)。
- Suggested execution order: `INN-64` and `INN-65` may run in parallel after `INN-63` is merged;
  `INN-66` waits for both; `INN-67` runs last.
- Current CCR judgment: no CCR needed if HTF context uses existing `Candle`, `Timeframe`,
  `MarketStateSnapshot.recent_candles`, `timeframe_states`, `MarketNarrative`, `TradingPlan`,
  `M1BarDrivenCandleResult` and `ReplayAuditSummary` semantics. Any new contract-facing field,
  status, H4 / D1 session calendar model, runner result field, provider contract expansion or
  unresolved HTF ref behavior must trigger a CCR before implementation.

## 13. INN-78 Closed Candle Stream Governance

Activity Actor: `ict-architecture-lead`

Current task time confirmed: 2026-05-04 08:24:43 CST /
`2026-05-04T08:24:43+08:00`

Issue:

- `INN-78`: `[M1][LEAD] 第十四批真实K线最小闭环架构边界与执行计划`
- Owner: `ict-architecture-lead`
- Branch: `agent/ict-architecture-lead/44e47758`
- Baseline: `b2ec5a9` (`Record real historical setup validation handoff`)

Current real-data truth:

- `INN-74` / `INN-76` / `INN-77` proved the sanitized `NQ 06-26` M1 slice can enter
  `entry_setup_smoke --replay-source local_historical`.
- Default `local_historical` still must fail closed at `[snapshot]` because detector-backed
  `MarketStateSnapshot` provider is not implemented.
- Explicit fixture/manual snapshot with no plan must fail closed at `[plan]`.
- This does not prove realtime, Databento, broker, full backtest, detector-generated snapshot,
  executable `TradingPlan`, credentials, account permission or real order readiness.

Closed candle stream contract now lives in `docs/m1/contracts.md` section `2.7 Closed Candle
Stream`:

- `ts_utc` is UTC-aware bar open time.
- Only `Candle.is_closed=True` final OHLCV bars may enter `CandleSeries`, detector input,
  snapshot hydration, planning or `M1BarDrivenRunner`.
- Sequence and timestamp must be strictly increasing per `(source_id, symbol, timeframe)`.
- Per-bar `data_watermark` is the latest closed candle `ts_utc` visible to the consumer; it must
  not leak future finite-dataset bars.
- Duplicate, out-of-order, non-UTC, mixed symbol / timeframe, unknown gap, open bar and ambiguous
  reconnect state fail closed at `[data]`.
- Session gaps require explicit versioned session calendar evidence.
- Future `recorded-live` is only versioned local capture evidence; future realtime adapter is
  read-only candle ingestion and remains unimplemented / unauthorized.

Agent boundary for the next implementation batch:

- `ict-qa-replay`: closed candle fixtures / recorded capture evidence, acceptance, runbook,
  duplicate / gap / watermark regression; no production semantics changes.
- `ict-market-structure`: detector-backed `MarketStateSnapshot` hydration from closed candles;
  no plan, setup, risk, order or runner ownership.
- `ict-planning` if later created, otherwise planning sub-scope under `ict-trading-flow`: structured
  `MarketNarrative` / profile -> `TradingPlan` provider only; raw candles cannot directly create
  executable plan.
- `ict-trading-flow`: consumes snapshot + plan through existing runner / smoke entry; no data
  ingestion, detector implementation, external LLM, broker, live feed or real orders.
- `Main Session Codex`: activation guard, review, merge and final go / no-go.

Dependency order:

1. Data / QA closed candle evidence.
2. Detector-backed snapshot hydration.
3. Structured plan provider.
4. Flow / smoke wiring.
5. QA regression / runbook.

CCR judgment:

- No CCR is needed for `INN-78` because it clarifies existing `Candle`, `CandleSeries`,
  `LocalHistoricalReplayBar`, `MarketStateSnapshot`, `TradingPlan`, `M1BarDrivenRunner` and
  `ReplayAuditSummary` semantics.
- Future work needs CCR before adding or changing contract-facing fields / statuses, realtime
  adapter state, reconnect / correction / session calendar objects, new watermark semantics,
  runner failure stages, provider signatures, or any raw vendor / adapter / detector / free-text /
  broker evidence path into core M1 contracts.

## 14. INN-83 Fifteenth-Batch Real K-Line Evidence Chain Governance

Activity Actor: `ict-architecture-lead`

Current task time confirmed: 2026-05-04 18:40:07 CST /
`2026-05-04T18:40:07+08:00`

Issue:

- `INN-83`: `[M1][LEAD] 第十五批真实K线证据链路工作拆解与全员上下文同步`
- Owner: `ict-architecture-lead`
- Branch: `agent/ict-architecture-lead/c4fd4b6e`
- Baseline: `bd6a8ab` (`Archive real K-line validation closure`)

Current real-data truth:

- The current true local path is:

```text
local_historical sanitized NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> structured TradingPlan source
  -> [plan] fail-closed: MarketNarrative.draw_on_liquidity is required
```

- The next blocker is evidence quality, not orchestration existence: structured planning needs
  snapshot-visible `draw_on_liquidity` evidence that can be resolved through existing contracts.
- This still does not prove realtime, Databento, broker, full backtest, executable setup generation,
  external API / LLM, credentials, account permission, trading permission or real-order readiness.

Fifteenth-batch issue split:

- `INN-84` (`ict-market-structure`): produce or honestly reject snapshot-visible liquidity /
  key-level / DOL evidence from real closed candles. It must not generate narrative, plan, setup,
  risk, order, execution, position, broker behavior or runner behavior.
- `INN-85` (`ict-planning`): make structured plan provider consume `ProfileNarrativeInput` /
  `MarketNarrative` plus snapshot-visible DOL. It must not infer plan directly from raw candles or
  detector private state.
- `INN-86` (`ict-trading-flow`): after `INN-84` and `INN-85`, wire the existing local historical
  smoke path to reach `[setup]` or a more specific fail-closed reason. It must not implement
  detector / snapshot hydration or plan provider logic.
- `INN-87` (`ict-qa-replay`): after `INN-86`, close acceptance / runbook / regression and capability
  boundary. It must not change production semantics to make acceptance pass.

Dependency order:

1. `INN-84` and `INN-85` may run in parallel, but both must stay inside existing public contracts.
2. `INN-86` waits for both `INN-84` and `INN-85` review / merge or explicit blocker.
3. `INN-87` waits for `INN-86` review / merge or explicit blocker.
4. `Main Session Codex` keeps activation guard, review, merge and final go / no-go authority.

Acceptance口径:

- Repo-local Unicorn / OTE fixture smoke must not regress.
- Local historical default `plan_source="none"` remains `[plan]` fail-closed.
- Local historical + detector snapshot + structured plan either reaches `[setup]` with valid
  snapshot-visible DOL evidence or fails closed with specific evidence / plan / setup reasons.
- Negative stages must cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`.
- Summary metadata must distinguish local historical, detector snapshot, structured plan, fixture /
  manual source, and realtime / live / broker no-go.

CCR judgment:

- No CCR is needed at planning time if agents reuse existing `Candle`, `CandleSeries`,
  `MarketStructureEvent`, `MarketStateSnapshot`, `EntityRef`, `MarketNarrative.draw_on_liquidity`,
  `TradingPlan`, `TradingPlanBuildResult`, `M1BarDrivenRunner` and `EntrySetupSmokeSummary`
  semantics.
- CCR / blocker is required before adding contract-facing fields / statuses, provider signatures,
  failure-stage enum values, DOL resolution states, runner summary fields, realtime adapter states,
  session calendar semantics, or any raw vendor / detector private / free-text / broker evidence path
  into core contracts.

No-go:

- No realtime feed, Databento implementation, TradingView realtime, MCP realtime, broker feed,
  broker adapter, external API / LLM, credentials, account permission, trading permission or real
  orders.
- No full raw user CSV in repo.
- No hard-coded DOL, manual plan, fixture/manual snapshot or fallback provider pretending to be
  detector-backed real-data setup readiness.
- No claim that local historical validation equals production readiness.

## 15. INN-88 Sixteenth-Batch Real K-Line Direction Evidence Governance

Activity Actor: `ict-architecture-lead`

Current task time confirmed: 2026-05-04 19:30:55 CST /
`2026-05-04T19:30:55+08:00`

Issue:

- `INN-88`: `[M1][LEAD] 第十六批真实K线方向证据链路工作拆解与上下文同步`
- Owner: `ict-architecture-lead`
- Branch: `agent/ict-architecture-lead/53e3c567`
- Baseline: `fd951ed` (`Close real K-line setup QA boundary`)

Current real-data truth:

```text
local_historical sanitized NQ 06-26 1m real-data slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible BSL / SSL DOL evidence
  -> structured TradingPlan accepted
  -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

The next blocker is directional structure evidence, not DOL visibility or structured plan existence.
This still does not prove realtime, Databento, broker, full backtest, executable setup generation,
external API / LLM, credentials, account permission, trading permission or real-order readiness.

Sixteenth-batch issue split:

- `INN-89` (`ict-qa-replay`): profile the original user NQ CSV read-only; if possible, submit a
  minimal sanitized directional candidate slice / manifest / fixture tests. It must not modify
  detector, snapshot builder, setup, risk, order, execution, position or broker code, and must not
  commit the full raw CSV.
- `INN-90` (`ict-market-structure`): hydrate `MarketStateSnapshot.structure_map.current_direction`
  from closed candles and existing detector output inside public contracts, or file a precise
  blocker. It must not generate plan, narrative, setup or downstream trade objects.
- `INN-91` (`ict-trading-flow`): after `INN-89` and `INN-90`, run Unicorn / OTE real-data smoke and
  report whether the chain reaches candidate / risk / order / execution / position / review or the
  next fail-closed reason. It must not implement detector or plan provider behavior.
- `INN-92` (`ict-qa-replay`): after `INN-91`, close acceptance / runbook / regression and capability
  boundary. It must not change production semantics to make acceptance pass.

Dependency order:

1. `INN-89` and `INN-90` may run in parallel, but both must stay inside existing public contracts and
   local / sanitized data policy.
2. `INN-91` waits for `INN-89` and `INN-90` review / merge or explicit blocker, plus any CCR
   decision if raised.
3. `INN-92` waits for `INN-91` review / merge or explicit blocker.
4. `Main Session Codex` keeps activation guard, review, merge and final go / no-go authority.

Acceptance口径:

- Repo-local Unicorn / OTE fixture smoke must not regress.
- The fifteenth-batch 20-row dataset known boundary remains explainable unless Main Session Codex
  explicitly accepts a default dataset change.
- New directional candidate data, if introduced, must be identified by `dataset_id`, sanitized
  `data_slice_path`, manifest metadata, `snapshot_source` and `plan_source`.
- Structured plan accepted after DOL evidence is not setup success; setup business outcome remains
  governed by `failure_stage`, `skip_reason`, `audit_stage_subject_statuses` and downstream object
  presence.
- Negative stages must cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`; if the chain reaches
  risk / order / execution / position / review, corresponding downstream failure assertions must be
  added.
- Summary metadata must not claim realtime / live / broker / production readiness.

CCR judgment:

- No CCR is needed at planning time if agents reuse existing `Candle`, `CandleSeries`,
  `MarketStructureEvent`, `MarketStateSnapshot`, `StructureMap.current_direction`, `EntityRef`,
  `MarketNarrative.draw_on_liquidity`, `TradingPlan`, `TradingPlanBuildResult`,
  `M1BarDrivenRunner` and `EntrySetupSmokeSummary` semantics.
- CCR / blocker is required before adding contract-facing fields / statuses, direction taxonomy,
  confidence / ambiguity semantics, provider signatures, failure-stage enum values, runner summary
  fields, realtime adapter states, session calendar semantics, or any raw vendor / detector private /
  free-text / broker evidence path into core contracts.

No-go:

- No realtime feed, Databento implementation, TradingView realtime, MCP realtime, broker feed,
  broker adapter, external API / LLM, credentials, account permission, trading permission or real
  orders.
- No full raw user CSV in repo; the raw file may only be profiled read-only by the data issue.
- No hard-coded direction, DOL, MSS / BOS, setup allow-list, risk decision, order intent or
  downstream lifecycle.
- No plan direction, fixture/manual snapshot, manual plan or fallback provider pretending to be
  detector-backed directional setup readiness.
- No claim that local historical validation equals production readiness.

## 16. INN-93 Seventeenth-Batch Setup-Specific Evidence Governance

Activity Actor: `ict-architecture-lead`

Current task time confirmed: 2026-05-04 20:17:13 CST /
`2026-05-04T20:17:13+08:00`

Issue:

- `INN-93`: `[M1][LEAD] 第十七批setup-specific evidence链路规划与职责同步`
- Owner: `ict-architecture-lead`
- Branch: `agent/ict-architecture-lead/7fb1b69f`
- Baseline: `651f282` (`Close real K-line direction QA boundary`)

Current real-data truth:

```text
explicit local_historical bearish MSS dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL + directional MSS evidence
  -> structured TradingPlan accepted
  -> [setup] setup-specific evidence gap
```

The default fifteenth-batch 20-row dataset still fails closed at:

```text
[setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

The explicit directional dataset is:

- `dataset_id=m1-user-nq-06-26-1m-realdata-bearish-mss-slice`
- `data_slice_path=tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv`
- It proves DOL + bearish MSS, not Unicorn / OTE setup readiness.

Current setup-specific gaps:

- Unicorn: `[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep`
- OTE: `[setup] confirmed ote_zone; confirmed fvg or order_block overlapping ote_zone`

Seventeenth-batch issue split:

- `INN-94` (`ict-qa-replay`): locate minimal real NQ setup evidence windows and, if valid, submit
  sanitized minimal slices / manifests / focused acceptance. It must not modify detector, setup,
  planning, risk, order, position or production semantics, and must not commit full raw CSV.
- `INN-95` (`ict-market-structure`): expose FVG, `liquidity_sweep`, `order_block` and OTE evidence
  to `MarketStateSnapshot` through existing public contracts, or file blocker / CCR. It must not
  implement setup evaluator, TradingPlan provider, risk / order / runner, or hard-code fixture
  outcomes.
- `INN-96` (`ict-trading-flow`): define the Unicorn / OTE setup evaluator evidence contract and
  downstream boundary. It must consume only snapshot-visible evidence and `TradingPlan`, and must not
  read detector private state or bypass `RiskDecision`.

Dependency order:

1. `INN-94`, `INN-95` and the read-only contract-mapping part of `INN-96` may run in parallel.
2. Real-data setup capability may be claimed only after `INN-94` supplies a valid explicit dataset
   and `INN-95` exposes required evidence through public snapshot surfaces, or after blockers are
   resolved.
3. Candidate / risk / order / execution / position / review verification is allowed only after at
   least one real or sanitized dataset produces `SetupDecision.status="confirmed"` without manual
   snapshot / manual plan / hard-coded evidence.
4. If the chain moves past `[setup]`, Main Session Codex should create a separate QA closure issue
   before declaring the seventeenth batch done.

Acceptance口径:

- Repo-local Unicorn / OTE fixture smoke must not regress.
- Dataset selection must be explicit; the default local historical dataset cannot be silently
  replaced.
- Unicorn requires snapshot-visible confirmed direction-compatible `fvg` plus confirmed prior
  `liquidity_sweep`, both resolvable through `EntityRef`.
- OTE requires snapshot-visible active / confirmed `ote_zone` plus confirmed `fvg` or `order_block`
  with explainable price-zone overlap; new overlap relation semantics require CCR first.
- `audit_stage_statuses["setup"]="pass"` remains object capture only. Business failure / success is
  expressed through `failure_stage`, `skip_reason`, `flow_rejection_reasons`,
  `audit_stage_subject_statuses`, `setup_decision_status` and downstream object presence.
- Summary metadata must not claim realtime / live / broker / production readiness.

CCR judgment:

- No CCR is needed at planning time if agents reuse existing `Candle`, `CandleSeries`,
  `MarketStructureEvent`, `MarketStateSnapshot`, `StructureMap.current_direction`, `EntityRef`,
  `PriceZone`, `TradingPlan`, `SetupDecision`, `TradeCandidate`, `RiskDecision`, `OrderIntent`,
  `M1BarDrivenRunner` and `EntrySetupSmokeSummary` semantics.
- CCR / blocker is required before adding contract-facing fields / statuses, setup evidence status,
  overlap relation model, provider signatures, failure-stage enum values, runner summary fields,
  direction taxonomy, confidence / ambiguity semantics, realtime adapter states, or any raw candle /
  detector private / free-text / vendor / broker evidence path into core M1 contracts.

No-go:

- No realtime feed, Databento implementation, TradingView realtime, MCP realtime, broker feed,
  broker adapter, external API / LLM, credentials, account permission, trading permission or real
  orders.
- No full raw user CSV in repo; only repo-local sanitized minimal slices / manifests may be
  committed.
- No hard-coded FVG, sweep, OTE zone, order block, DOL, direction, setup allow-list, risk decision,
  order intent or downstream lifecycle.
- No manual snapshot, manual plan or fallback provider pretending to be detector-backed
  setup-specific real-data readiness.
