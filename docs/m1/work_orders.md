# M1 Work Orders

Date: 2026-05-01

Status: Draft v0

本文把 Multica issue 转成可执行 work order。Multica 负责派发和状态跟踪，仓库文档负责事实来源。

Update 2026-05-01:

- 第一批主链路 work orders `INN-15`、`INN-11`、`INN-13`、`INN-14`、`INN-12` 已集成到 `main@80450b16256f03724377b7d3c67fdd7c5709a6ef` 并在 Multica 标记为 done。
- 第二批 work orders 已创建为 backlog：`INN-17` lifecycle、`INN-18` lifecycle replay gate、`INN-19` planning / entry cleanup。
- 第二批 issue 只有在 Patrick / 主架构师确认后才从 backlog 切到 todo，避免自动触发执行 Agent。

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

第二批建议启动顺序：

1. `INN-17` 先补 `PositionState` / `TradeReview` lifecycle。
2. `INN-18` 在 `INN-17` 可测试后补 lifecycle replay gate。
3. `INN-19` 可与 `INN-17` 串行或短并行，但不得与 lifecycle issue 修改同一文件；主要收口 planning / entry dependency 和 legacy `Setup` 兼容边界。

## 10. Work Order INN-17

Title: `[M1][LIFECYCLE] 打通 PositionState 与 TradeReview 最小生命周期`

Owner: `ict-trading-flow`

Issue ID: `849e30a6-edb1-4d91-833c-a09d4ebc703b`

Status: backlog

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

Status: backlog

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

Status: backlog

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
