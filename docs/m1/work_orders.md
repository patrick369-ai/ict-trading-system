# M1 Work Orders

Date: 2026-05-01

Status: Draft v1 for `INN-20`

本文把 Multica issue 转成可执行 work order。Multica 负责派发和状态跟踪，仓库文档负责事实来源。

Update 2026-05-01:

- 第一批主链路 work orders `INN-15`、`INN-11`、`INN-13`、`INN-14`、`INN-12` 已集成到 `main@80450b16256f03724377b7d3c67fdd7c5709a6ef` 并在 Multica 标记为 done。
- 第二批 work orders `INN-17`、`INN-18`、`INN-19` 已集成到 `main@fef291019dc5f65cf42092b2082b850a1ce2bead` 并在 Multica 标记为 done。
- 第三批 work orders 已创建为 backlog：`INN-21` plan input boundary、`INN-22` OTE minimal flow、`INN-23` OTE replay gate + runbook。
- 第三批 issue 只有在 Patrick / 主架构师确认后才分配执行 Agent 并从 backlog 切到 todo，避免自动触发实现 Agent。

## 1. Branch Rules

当前 M1 不直接在 `main` 开发。每个 issue 使用独立分支，完成后进入 review，再由 Patrick / 主架构师合并。

分支命名：

```text
m1-inn-15-contracts
m1-inn-11-market-structure
m1-inn-14-unicorn-flow
m1-inn-13-replay
m1-inn-12-ccr
m1-inn-17-position-review-lifecycle
m1-inn-18-lifecycle-replay-gate
m1-inn-19-planning-entry-cleanup
m1-inn-20-third-batch-work-orders
m1-inn-21-plan-input-boundary
m1-inn-22-ote-min-flow
m1-inn-23-ote-replay-runbook
```

如果远端和本地 Git ref namespace 明确支持目录型分支，也可以使用 `m1/inn-15-contracts` 这种形式。当前本地执行分支使用 hyphen form，便于 CLI 和 Multica issue ID 对齐。

每个分支必须满足：

- 只修改 issue 负责范围内的文件。
- 需要改 contract 时先提交 CCR，不能直接私改。
- 交付时说明测试命令和结果。
- 交付后在对应 Multica issue 留中文摘要。

## 2. Shared Acceptance

所有 M1 issue 必须满足：

- 领域命名符合 `docs/domain_dictionary.md`。
- 边界符合 `docs/bounded_contexts.md`。
- 跨 context 对象符合 `docs/m1/contracts.md`。
- Agent 协作符合 `docs/m1/agent_collaboration_model.md`。
- 不能新增 detector 直接下单、setup 直接下单或绕过 risk 的路径。

## 3. Work Order INN-16

Title: `[M1][LEAD] 架构 Lead 工作台账与决策同步`

Owner: Architecture Lead / 主架构师

Branch: `m1-inn-16-lead-ledger` 或当前治理分支

### 3.1 Goal

维护 M1 架构台账、决策、Multica issue 状态、work order 和 handoff，使 Patrick 可以从 Multica 和仓库恢复上下文。

### 3.2 Write Scope

- `docs/m1/`
- `docs/session_breaks/`
- Multica issue comments / status

### 3.3 Forbidden

- 不替执行 Agent 直接改实现代码。
- 不把未裁决想法写成 contract 事实。
- 不记录 token、secret 或验证码。

### 3.4 Acceptance

- 关键决策有仓库文档记录。
- Multica issue 状态与仓库事实不冲突。
- 下一次 session 可以从最新 session break 恢复。

## 4. Work Order INN-15

Title: `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot`

Owner: Architecture Lead + `ict-market-structure`

Branch: `m1-inn-15-contracts`

### 4.1 Goal

定义 detector layer 输出契约和 `MarketStateSnapshot` 初版，形成 Trading Flow、QA Replay 和后续实现 Agent 的共同输入。

### 4.2 Inputs

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/contracts.md`
- `src/ict_trader/pda_engine/`
- `src/ict_trader/entry_engine/base.py`

### 4.3 Write Scope

- `docs/m1/contracts.md`
- `docs/m1/model_landing_plan.md`
- 代码迁移计划文档
- 必要时新增模型 skeleton，但需要先由主架构师确认

### 4.4 Forbidden

- 不让 Trading Flow 读取 detector 私有结构。
- 不把旧 `AtomSnapshot` 当作长期 contract 名称。
- 不把 detector event 直接称为 signal 或 order。

### 4.5 Acceptance

- `MarketStructureEvent` 包含 event family、event type、direction、status、时间、价格区域、source refs、quality flags。
- `MarketStateSnapshot` 能承载 Unicorn 所需 FVG、breaker、MSS/BOS、displacement、liquidity sweep、BSL/SSL。
- QA 可以基于 snapshot 写 replay fixture 断言。
- Flow 可以基于 snapshot + plan 生成或拒绝 `SetupDecision`。

## 5. Work Order INN-11

Title: `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义`

Owner: `ict-market-structure`

Branch: `m1-inn-11-market-structure`

### 5.1 Goal

建立 `src/ict_trader/market_structure/` layer，用统一事件协议包装或迁移现有 `pda_engine`、`structure_engine`、`liquidity_engine` 和相关 detector 输出。

### 5.2 Inputs

- `docs/m1/contracts.md`
- `src/ict_trader/pda_engine/`
- `src/ict_trader/structure_engine/`
- `src/ict_trader/liquidity_engine/`
- `tests/unit/pda/`

### 5.3 Write Scope

- `src/ict_trader/market_structure/`
- 必要的 compatibility re-export
- `tests/unit/market_structure/`

### 5.4 Forbidden

- 不实现 setup。
- 不生成 `TradeCandidate`。
- 不生成 `OrderIntent`。
- 不调用 LLM。

### 5.5 Acceptance

- 至少能把 M1 required event set 投影成 `MarketStructureEvent`。
- 旧 detector 测试不被破坏。
- 新测试覆盖 FVG、breaker、MSS/BOS、liquidity pool/sweep 的 event projection。
- 文档说明 legacy `pda_engine` 的兼容边界。

## 6. Work Order INN-14

Title: `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路`

Owner: `ict-trading-flow`

Branch: `m1-inn-14-unicorn-flow`

### 6.1 Goal

基于 `MarketStateSnapshot` 和 `TradingPlan`，确定性生成或拒绝 Unicorn `SetupDecision`，再形成 `TradeCandidate`、`RiskDecision` 和 `OrderIntent`。

### 6.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`

### 6.3 Write Scope

- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/` 或未来 `src/ict_trader/setups/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- 对应 tests

### 6.4 Forbidden

- 不直接读取 detector 私有结构。
- 不绕过 `TradingPlan`。
- 不绕过 `RiskDecision` 创建可提交订单。
- 不调用 LLM。

### 6.5 Acceptance

- 给定 fixture snapshot 和 plan，可稳定生成 `SetupDecision`。
- plan 不允许或 bias 为 neutral 时 fail closed。
- 风控拒绝时没有 `ready` / `submitted` `OrderIntent`。
- 输出对象能追溯到 evidence refs。

## 7. Work Order INN-13

Title: `[M1][REPLAY] 创建 Unicorn replay 验收场景`

Owner: `ict-qa-replay`

Branch: `m1-inn-13-replay`

### 7.1 Goal

建立一条 M1 replay acceptance scenario，覆盖 detector event、snapshot、setup、candidate、risk、order、position 和 review skeleton。

### 7.2 Inputs

- `docs/m1/contracts.md`
- `tests/integration/test_e2e_setup_pipeline.py`
- `tests/fixtures/`
- future `market_structure` projections

### 7.3 Write Scope

- `tests/`
- `tests/fixtures/`
- replay acceptance tooling
- `docs/m1/acceptance_scenarios.md`

### 7.4 Forbidden

- 不修改领域命名。
- 不为了通过测试而改变 business semantics。
- 不私改 contract 字段。

### 7.5 Acceptance

- 一条命令可运行 M1 replay acceptance。
- 失败输出能定位到 detector、snapshot、setup、risk、order、position 或 review。
- 至少覆盖 bullish Unicorn happy path 和 neutral no-trade path。

## 8. Work Order INN-12

Title: `[M1][CCR] 管理 Contract Change Request 队列`

Owner: Architecture Lead

Branch: `m1-inn-12-ccr`

### 8.1 Goal

集中管理跨 context contract 变更，避免执行 Agent 私改边界。

### 8.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- implementation blocker
- replay acceptance failures

### 8.3 Write Scope

- `docs/m1/contract_change_requests.md`
- 相关 ADR
- 接受后同步更新 `contracts.md` 和受影响 issue

### 8.4 Forbidden

- 不接受没有影响范围的字段新增。
- 不接受为了快速通过单个测试而破坏主链路不变量。

### 8.5 Acceptance

- 每个 accepted / rejected / deferred 变更有理由。
- 受影响 work order 和测试有同步说明。
- 没有实现 Agent 直接私改 contract。

## 9. Launch Sequence

第一批已完成：

1. `INN-15` contract baseline。
2. `INN-12` CCR baseline。
3. `docs/m1/model_landing_plan.md`。
4. `INN-11` market_structure projection。
5. `INN-13` detector / snapshot replay gate 与 full-flow replay gate。
6. `INN-14` Unicorn trading flow 到 `OrderIntent`。

第二批已完成：

1. `INN-17` 补齐 `PositionState` / `TradeReview` 最小 lifecycle。
2. `INN-18` 补齐 lifecycle replay gate。
3. `INN-19` 收口 planning / entry dependency 和 legacy `Setup` 兼容边界。

第三批启动顺序：

1. `INN-21` 先固化 HTF profile / narrative / `TradingPlan` 输入边界。
2. `INN-22` 在 `INN-21` 后接入 OTE 第二候选 setup 最小链路。
3. `INN-23` 在 `INN-22` 后补 OTE replay gate 与 M1 runbook。

本批暂不启动 paper execution 或 data ingestion。原因是当前 M1 更需要先稳定 plan 输入边界与第二候选 setup 的可验收链路；外部 broker / data dependency 后置，避免在核心 contract 尚未稳定时扩大故障面。

## 10. Work Order INN-17

Title: `[M1][LIFECYCLE] 打通 PositionState 与 TradeReview 最小生命周期`

Owner: `ict-trading-flow`

Issue ID: `849e30a6-edb1-4d91-833c-a09d4ebc703b`

Status: done

Branch: `m1-inn-17-position-review-lifecycle`

### 10.1 Goal

在 M1 Unicorn flow 已能生成 `OrderIntent` 的基础上，补齐最小 `PositionState` 与 `TradeReview` lifecycle，使 replay / paper 环境可以表达从订单意图到持仓状态再到复盘骨架的闭环。

### 10.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `tests/fixtures/m1_unicorn_replay.py`

### 10.3 Write Scope

- `src/ict_trader/trade_manager/`
- 必要的 lifecycle model / factory
- 对应 unit tests

### 10.4 Forbidden

- 不提交真实 broker order。
- 不改变 detector、setup、candidate、risk、order contract。
- 不绕过 `OrderIntent` 或 `RiskDecision` 创建持仓。
- 不实现复杂绩效归因。

### 10.5 Acceptance

- `OrderIntent.ready` 可以进入 planned / submitted / open / closed lifecycle。
- `OrderIntent.rejected` 或 non-approved risk 不得生成 open position。
- `TradeReview` 必须能追溯 `TradingPlan`、`SetupDecision`、`TradeCandidate`、`RiskDecision`、`OrderIntent` 和 `PositionState`。
- 如发现 contract 字段不足，必须先提交 CCR，不得在实现里私加跨 context 字段。

## 11. Work Order INN-18

Title: `[M1][REPLAY] 增加 PositionState/TradeReview lifecycle replay gate`

Owner: `ict-qa-replay`

Issue ID: `9a8d9dff-5621-4afe-99c9-c96fb281409c`

Status: done

Branch: `m1-inn-18-lifecycle-replay-gate`

### 11.1 Goal

在现有 Unicorn full-flow replay gate 基础上，新增 lifecycle replay gate，覆盖 `OrderIntent -> PositionState -> TradeReview`，让 M1 replay 能定位 position / review 阶段失败。

### 11.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- `tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py`
- `tests/fixtures/m1_unicorn_replay.py`
- `INN-17` lifecycle 实现交付物

### 11.3 Write Scope

- `tests/acceptance/`
- `tests/fixtures/`
- `docs/m1/acceptance_scenarios.md`

### 11.4 Forbidden

- 不修改领域命名。
- 不为了通过测试而改变 business semantics。
- 不私改 `PositionState` / `TradeReview` contract。

### 11.5 Acceptance

- 一条命令可以运行 detector / snapshot / setup / risk / order / position / review 的完整 replay gate。
- 断言失败信息必须能区分 `[position]` 与 `[review]` 阶段。
- replay 不读取 legacy detector 私有结构，也不构造 contract 外字段。

## 12. Work Order INN-19

Title: `[M1][CLEANUP] 收口 planning/entry 依赖与 legacy Setup 命名边界`

Owner: `ict-trading-flow`

Issue ID: `c264a03f-aa3c-45f8-9f47-c7d95d2c79d9`

Status: done

Branch: `m1-inn-19-planning-entry-cleanup`

### 12.1 Goal

在第一批 M1 主链路合入后，清理 planning / setup / entry / order 之间的依赖和命名边界，确保新代码继续以 `TradingPlan -> SetupDecision -> TradeCandidate -> RiskDecision -> OrderIntent` 为唯一主链路。

### 12.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `docs/m1/model_landing_plan.md`
- `src/ict_trader/planning/`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/order_engine/`
- 现有 unit / acceptance tests

### 12.3 Write Scope

- dependency import audit
- legacy `entry_engine.Setup` compatibility 边界说明或 adapter tests
- planning / entry / setup 相关 unit tests
- 必要的小范围文档更新

### 12.4 Forbidden

- 不改 `MarketStructureEvent` 或 `MarketStateSnapshot` contract。
- 不新增 setup model。
- 不新增 broker execution 能力。
- 不做大目录迁移。

### 12.5 Acceptance

- `entry_engine` 不直接读取 detector 私有模型。
- `entry_engine` 不创建 `ready` / `submitted` `OrderIntent`。
- `setup_engine` 不绕过 `TradingPlan`。
- 现有 M1 replay gates 继续通过。

## 13. Work Order INN-20

Title: `[M1][LEAD] 收口第二批并规划第三批 work orders`

Owner: Architecture Lead

Issue ID: `fa081673-26c5-4d12-85ca-41b49479c816`

Status: in_review

Branch: `m1-inn-20-third-batch-work-orders`

### 13.1 Goal

更新第二批完成状态，裁决第三批 M1 work orders，并把第三批 issue 保持在 backlog，不自动触发实现 Agent。

### 13.2 Write Scope

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/model_landing_plan.md`
- `docs/session_breaks/`
- Multica issue comments / status

### 13.3 Forbidden

- 不改生产代码。
- 不直接启动第三批实现 Agent。
- 不私改跨 context contract；如第三批实施中需要 contract 变化，先记录 CCR / ADR。

### 13.4 Acceptance

- `INN-17`、`INN-18`、`INN-19` 在台账中标记 done。
- 第三批 work orders 明确 owner、branch、write scope、forbidden scope、验收标准和启动顺序。
- 如创建第三批 issues，状态保持 backlog。
- 在 `INN-20` 写回中文决策摘要和验证结果。

## 14. Work Order INN-21

Title: `[M1][PLAN] 固化 HTF profile/narrative 到 TradingPlan 输入边界`

Owner: Architecture Lead + `ict-trading-flow`

Issue ID: `cf501af4-db8d-4637-86e1-9540c99650bc`

Status: backlog

Branch: `m1-inn-21-plan-input-boundary`

### 14.1 Goal

在扩展 OTE 或 paper execution 前，先固化 `WeeklyProfile`、`DailyProfile`、`SessionState`、`MarketRegime`、`MarketNarrative` 到 `TradingPlan` 的输入边界，让 setup flow 只消费可校验的 plan，不直接读取 LLM 文本或 detector 私有状态。

### 14.2 Inputs

- `docs/m1/contracts.md`
- `docs/bounded_contexts.md`
- `docs/domain_dictionary.md`
- `src/ict_trader/planning/`
- `src/ict_trader/market_state/`
- `tests/unit/planning/`
- 现有 Unicorn replay gates

### 14.3 Write Scope

- 明确 profile / narrative / plan 的 contract-facing 字段和 fail-closed 规则。
- 必要的 `planning` model / builder / validation tests。
- 必要的小范围文档更新。

### 14.4 Forbidden

- 不实现完整 LLM narrative pipeline。
- 不调用外部 LLM 或 broker。
- 不新增 setup model。
- 不改变 detector / snapshot contract，除非先提交并接受 CCR。

### 14.5 Acceptance

- `TradingPlan` 可以从结构化 narrative / profile 输入生成或拒绝。
- `draw_on_liquidity` 若为 `EntityRef` 必须能在 snapshot 中解析；无法解析时 fail closed。
- neutral / no-trade / session 不允许时不得进入 setup confirmation。
- 既有 Unicorn lifecycle replay gate 继续通过。

## 15. Work Order INN-22

Title: `[M1][OTE] 打通 OTE 第二候选 setup 最小链路`

Owner: `ict-trading-flow`

Issue ID: `b41b6e27-01f7-4380-b891-d6b43c051399`

Status: backlog

Branch: `m1-inn-22-ote-min-flow`

### 15.1 Goal

在 `TradingPlan` 输入边界稳定后，把 OTE 作为 M1 第二候选 setup 接入 contract-facing 主链路：

```text
MarketStateSnapshot + TradingPlan
  -> SetupDecision(OTE)
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
```

### 15.2 Inputs

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `src/ict_trader/setup_engine/`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/planning/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- existing legacy `entry_engine.ote` tests

### 15.3 Write Scope

- 新增 contract-facing OTE `SetupDecision` 判定。
- 新增 OTE `TradeCandidate` builder 或最小 adapter。
- 复用现有 `RiskDecision` 与 `OrderIntent` gate。
- 对应 unit tests。

### 15.4 Forbidden

- 不重写 legacy `OTEEntryDetector`。
- 不读取 `pda_engine` / detector 私有模型作为 M1 主链路输入。
- 不提交 paper / live broker order。
- 不改变 Unicorn flow 语义。
- 不改变 `MarketStructureEvent` 或 `MarketStateSnapshot` contract，除非先提交并接受 CCR。

### 15.5 Acceptance

- `TradingPlan.allowed_setups=[OTE]` 且 snapshot 含 `ote_zone`、反应区和目标流动性时，可生成 OTE `SetupDecision.confirmed`。
- 缺 plan、方向不允许、缺 `ote_zone` 或缺目标流动性时 fail closed。
- 风控拒绝时不得生成 `ready` / `submitted` `OrderIntent`。
- legacy `entry_engine.ote` 只能作为 compatibility，不成为可下单信号。
- 既有 Unicorn lifecycle replay gate 继续通过。

## 16. Work Order INN-23

Title: `[M1][REPLAY] 增加 OTE replay gate 与 M1 运行手册`

Owner: `ict-qa-replay`

Issue ID: `707fed73-5b71-4da1-8aa2-f347ac3313b1`

Status: backlog

Branch: `m1-inn-23-ote-replay-runbook`

### 16.1 Goal

在 OTE contract-facing flow 可运行后，补 OTE replay acceptance gate，并新增 M1 runbook，记录本阶段如何运行 Unicorn / OTE gates、如何判断失败阶段、如何恢复 issue 状态。

第三批在 paper execution / data ingestion / runbook 三者中选择 runbook：paper execution 和数据接入先后置，避免在 OTE 与 plan 输入边界稳定前扩大外部依赖。

### 16.2 Inputs

- `docs/m1/acceptance_scenarios.md`
- `docs/m1/work_orders.md`
- `tests/acceptance/`
- `tests/fixtures/`
- `INN-21` / `INN-22` 交付物

### 16.3 Write Scope

- OTE replay fixture。
- OTE acceptance gate。
- `docs/m1/acceptance_scenarios.md` 更新。
- 新增或更新 M1 runbook 文档。

### 16.4 Forbidden

- 不修改 production flow 语义来迁就测试。
- 不读取 legacy detector 私有结构。
- 不接真实 broker、paper broker 或外部行情源。
- 不新增 data ingestion pipeline。

### 16.5 Acceptance

- 一条命令可以运行 OTE replay gate，覆盖 `snapshot -> plan -> setup -> candidate -> risk -> order -> position -> review`。
- 断言失败信息必须能区分 `[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[position]`、`[review]`。
- runbook 记录 Unicorn / OTE gates、常用测试命令、issue 启动 gate 和禁止事项。
- 既有 Unicorn lifecycle replay gate 继续通过。
