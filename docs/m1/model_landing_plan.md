# M1 Code Model Landing Plan

Date: 2026-05-02

Status: Draft v3 through `INN-29`

本文把 `docs/m1/contracts.md` 转成代码落地顺序。它不是 implementation spec 的替代品，而是给 `INN-11`、`INN-14`、`INN-13` 避免写偏的工程边界。

## 1. Goal

M1 代码落地目标是先建立稳定 contract model 和 projection layer，再迁移实现逻辑。

正确顺序：

```text
legacy detector output
  -> market_structure projection
  -> MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> PositionState
  -> TradeReview
```

禁止顺序：

```text
legacy detector output
  -> Setup
  -> OrderIntent
```

## 2. Target Packages

### 2.1 `src/ict_trader/market_structure/`

Owner: `INN-11`

Purpose: 替代 `pda_engine` 作为 M1 detector layer 对外语义。

Initial files:

```text
market_structure/
  __init__.py
  models.py
  projections.py
```

`models.py` owns:

- `Direction`
- `EventStatus`
- `EventFamily`
- `EntityRef`
- `PriceZone`
- `MarketStructureEvent`

`projections.py` owns:

- legacy `FVG` -> `MarketStructureEvent`
- legacy `BreakerBlock` -> `MarketStructureEvent`
- legacy `StructureEvent` -> `MarketStructureEvent`
- legacy `Displacement` -> `MarketStructureEvent`
- legacy `LiquidityPool` -> `MarketStructureEvent`
- legacy `LiquiditySweep` -> `MarketStructureEvent`

Rules:

- 不移动旧 detector 文件。
- 不破坏 `ict_trader.pda_engine` import。
- 新 M1 tests 和 docs 使用 `market_structure` 命名。
- Projection 只做字段映射，不重新检测市场结构。

### 2.2 `src/ict_trader/market_state/`

Owner: `INN-11` initial skeleton, `INN-13` replay fixture validation

Purpose: 聚合多个 `MarketStructureEvent` 成 `MarketStateSnapshot`。

Initial files:

```text
market_state/
  __init__.py
  models.py
  builder.py
```

`models.py` owns:

- `TimeframeState`
- `LiquidityMap`
- `StructureMap`
- `MarketStateSnapshot`

`builder.py` owns:

- minimal deterministic snapshot builder
- no LLM call
- no setup detection
- no order logic

Rules:

- `MarketStateSnapshot` 可以包含 recent candles，但不能让 consumer 读取 detector 私有状态。
- builder 可以先支持 M1 required event set，不需要覆盖全部 ICT concept。

### 2.3 `src/ict_trader/planning/`

Owner: `INN-14` prep

Purpose: 承接 narrative / plan / risk budget 的结构化输入。

Initial files:

```text
planning/
  __init__.py
  models.py
```

`models.py` owns:

- `RiskBudget`
- `MarketNarrative`
- `TradingPlan`

Compatibility:

- `DailyBiasOutput` 暂时可以映射成 `MarketNarrative`。
- M1 可以用 fixture 或人工输入 plan，不要求先实现完整 LLM pipeline。

### 2.4 Existing Flow Packages

Owner: `INN-14`

Use existing packages first:

```text
setup_engine/
entry_engine/
risk_engine/
order_engine/
trade_manager/
```

Recommended additions:

- `setup_engine/models.py` 增加或迁移 `SetupDecision`
- `entry_engine/models.py` 保留 legacy `Setup`，新增 adapter 到 `TradeCandidate`
- `risk_engine/models.py` 增加 `RiskDecision`
- `order_engine/models.py` 增加 `OrderIntent`
- `trade_manager/models.py` 或 future `positions/` 增加 `PositionState`

Rules:

- 不在 `entry_engine` 直接生成 ready / submitted order。
- 风控拒绝时，`order_engine` 只能产生 `draft` / `rejected`，不能产生可提交订单。
- 迁移期允许 legacy `Setup` 存在，但文档和新 tests 必须表达 `SetupDecision -> TradeCandidate`。

Compatibility boundary for `INN-19`:

- `entry_engine.models.Setup` 和 `entry_engine.base.AtomSnapshot` 仅作为 pre-M1 detector compatibility surface 保留，不是 M1 可下单信号。
- legacy `Setup` 只能在已有 `TradingPlan` 与 `confirmed SetupDecision` 后，通过 adapter 投影为 `TradeCandidate`。
- `entry_engine.__init__` 不应 eager import legacy detector modules，避免 `planning` / M1 flow 读取 detector 私有 schema。
- contract-facing flow modules 不允许 import `pda_engine`；旧 `entry_engine.unicorn` / `entry_engine.ote` 若继续存在，只能作为兼容 detector，不进入 `TradingPlan -> SetupDecision -> TradeCandidate -> RiskDecision -> OrderIntent` 主链路。

## 3. Legacy Mapping

| Legacy type | Target event | Family | Notes |
| --- | --- | --- | --- |
| `FVG` | `MarketStructureEvent(event_type="fvg")` | `pda` | `top/bottom/ce` -> `PriceZone` |
| `BreakerBlock` | `MarketStructureEvent(event_type="breaker_block")` | `pda` | status from state |
| `OrderBlock` | `MarketStructureEvent(event_type="order_block")` | `pda` | can support OTE confluence |
| `StructureEvent` | `MarketStructureEvent(event_type="mss"|"bos")` | `structure` | `trigger_bar_ts` -> `confirmed_at` |
| `Displacement` | `MarketStructureEvent(event_type="displacement")` | `structure` | close-through-anchor event |
| `LiquidityPool` | `MarketStructureEvent(event_type="bsl"|"ssl")` | `liquidity` | `price` -> `price_level` |
| `LiquiditySweep` | `MarketStructureEvent(event_type="liquidity_sweep")` | `liquidity` | source ref parent pool |
| `OTEZone` | `MarketStructureEvent(event_type="ote_zone")` | `pda` | second setup candidate |

State mapping must follow `docs/m1/contracts.md#22-eventstatus`. `INN-11` implementation must not introduce a new status mapping locally. Any unsupported legacy state must become a CCR before code changes.

## 4. Implementation Phases

### Phase 0: Contract Baseline

Current branch: `m1-inn-15-contracts`

Deliverables:

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/model_landing_plan.md`

### Phase 1: Event Projection

Branch: `m1-inn-11-market-structure`

Deliverables:

- `market_structure.models`
- `market_structure.projections`
- unit tests for projection from legacy detector objects

Acceptance:

- Does not break `tests/unit/pda/`.
- M1 required event set can be represented as `MarketStructureEvent`.
- Projection tests cover at least `confirmed`, `consumed`, and `invalidated` mappings from legacy detector states.

### Phase 2: Snapshot Builder

Branch: `m1-inn-11-market-structure` or follow-up branch if scope grows

Deliverables:

- `market_state.models`
- minimal deterministic builder
- fixture snapshot for Unicorn happy path and neutral no-trade path

Acceptance:

- Setup / flow tests can use `MarketStateSnapshot` without importing `pda_engine.models`.
- Every `EntityRef` exposed through snapshot maps resolves to an event in `active_events + recent_events`, or the builder fails / marks the snapshot not ready with `build_warnings`.

### Phase 3: Trading Flow

Branch: `m1-inn-14-unicorn-flow`

Deliverables:

- `TradingPlan` fixture
- `SetupDecision`
- `TradeCandidate`
- minimal `RiskDecision`
- minimal `OrderIntent`

Acceptance:

- plan disallow / neutral direction fail closed
- approved risk can produce ready order intent
- rejected risk cannot produce ready or submitted order intent

### Phase 4: Replay Acceptance

Branch: `m1-inn-13-replay`

Deliverables:

- `docs/m1/acceptance_scenarios.md`
- replay fixture
- one command for M1 acceptance scenario

Acceptance:

- failure location distinguishes detector, snapshot, setup, risk, order, position, review

### Phase 5: Lifecycle And Boundary Cleanup

Branches:

```text
m1-inn-17-position-review-lifecycle
m1-inn-18-lifecycle-replay-gate
m1-inn-19-planning-entry-cleanup
```

Deliverables:

- minimal `PositionState` lifecycle from `OrderIntent`
- minimal `TradeReview` skeleton linked to plan, setup, candidate, risk, order, and position
- lifecycle replay gate with position / review failure localization
- planning / entry / setup import boundary tests
- legacy `entry_engine.Setup` compatibility boundary

Acceptance:

- non-approved risk or rejected order intent cannot create open position
- replay gate covers order, position, and review stages
- contract-facing packages import without planning / order / risk cycles
- existing Unicorn detector snapshot and full-flow gates still pass

### Phase 6: Plan Input Boundary

Branch: `m1-inn-21-plan-input-boundary`

Deliverables:

- structure-to-plan input boundary for `WeeklyProfile`, `DailyProfile`, `SessionState`, `MarketRegime`, and `MarketNarrative`
- fail-closed `TradingPlan` validation or builder path
- unit tests for neutral / no-trade / unresolved DOL inputs

Acceptance:

- setup flow still consumes only `TradingPlan` and `MarketStateSnapshot`
- unresolved `draw_on_liquidity` cannot enter an executable plan
- existing Unicorn lifecycle replay gate still passes

### Phase 7: OTE Minimal Flow

Branch: `m1-inn-22-ote-min-flow`

Deliverables:

- contract-facing OTE `SetupDecision`
- OTE `TradeCandidate` builder or minimal adapter
- reuse of existing `RiskDecision` and `OrderIntent` gates
- unit tests for happy path and fail-closed paths

Acceptance:

- OTE uses `MarketStateSnapshot + TradingPlan`, not legacy detector private models
- missing `ote_zone` / target liquidity / allowed setup fails closed
- rejected risk cannot produce ready or submitted order intent

### Phase 8: OTE Replay And Runbook

Branch: `m1-inn-23-ote-replay-runbook`

Deliverables:

- OTE replay fixture
- OTE acceptance gate through `PositionState` and `TradeReview`
- M1 runbook for Unicorn / OTE gates and issue activation rules

Acceptance:

- one command runs the OTE lifecycle replay gate
- assertion prefixes distinguish snapshot, plan, setup, risk, order, position, and review
- no paper broker or data ingestion dependency is introduced in this phase

### Phase 9: Deterministic Replay Data Source

Branch: `m1-inn-25-deterministic-replay-data`

Deliverables:

- local deterministic replay candle fixture source
- fixture hydration path from `Candle` / `CandleSeries` to `MarketStructureEvent` / `MarketStateSnapshot`
- Unicorn and OTE replay inputs that do not depend on TradingView, MCP, live feed, or external storage
- acceptance docs for `[data]` / hydration failures

Acceptance:

- one command hydrates local replay inputs and keeps Unicorn / OTE lifecycle gates passing
- fixture source is versioned, deterministic, and network-free
- snapshot-visible refs still resolve through `active_events + recent_events`

### Phase 10: ExecutionReport Contract CCR

Branch: `m1-inn-26-execution-report-ccr`

Deliverables:

- `CCR-0002` for `ExecutionReport` / fill / paper-sim execution boundary
- decision on references among `OrderIntent`, `ExecutionReport`, `PositionState`, and `TradeReview`
- accepted `ExecutionReport` contract updates before implementation proceeds

Acceptance:

- implementation Agents do not invent execution fields locally
- `INN-25` is complete; `CCR-0002` is accepted; `INN-27` has landed the paper-sim execution path on the accepted contract
- replay fill and future broker fill compatibility is explicit

### Phase 11: Internal Paper-Sim Execution

Branch: `m1-inn-27-paper-sim-execution`

Deliverables:

- internal deterministic paper-sim executor
- approved `OrderIntent -> ExecutionReport / simulated fill -> PositionState` path
- unit tests for approved, rejected, cancelled, and no-fill / invalidated paths
- paper-sim acceptance gate with `[execution]` failure localization

Acceptance:

- only approved risk and ready order intent can enter simulated execution
- rejected risk / rejected intent cannot create a filled or open position
- `PositionState` and `TradeReview` remain traceable to plan, setup, candidate, risk, order, and execution

### Phase 12: Replay Observability

Branch: `m1-inn-28-replay-observability-runbook`

Deliverables:

- stable replay trace / audit summary for Unicorn, OTE, and paper-sim gates
- runbook updates for data, execution, position, and review failure triage
- issue activation guard for fourth-batch and later execution issues

Acceptance:

- replay gates expose stable stage summaries or trace objects
- failure prefixes cover `[data]` and `[execution]` without breaking existing prefixes
- no external logging platform, metrics backend, broker telemetry, or notification system is introduced

### Phase 13: Structured Narrative / Plan Gate

Branch: `m1-inn-30-structured-narrative-profile-gate`

Deliverables:

- deterministic profile / narrative builder or validator inside the `planning` boundary
- explicit `TradingPlanBuildResult` accepted / rejected output with reasons
- validation that `draw_on_liquidity` resolves to snapshot-visible liquidity evidence
- narrative / plan acceptance gate for Unicorn and OTE replay fixtures

Acceptance:

- no external LLM, prompt orchestration, MCP, or knowledge-base dependency
- invalid direction, unresolved DOL, unsupported setup, or conflicting profile inputs fail closed
- existing setup, risk, order, execution, position, and review semantics are unchanged

### Phase 14: Local Historical Market Data Ingestion

Branch: `m1-inn-31-market-data-ingestion-boundary`

Deliverables:

- local historical candle source / manifest / validation boundary
- deterministic conversion from versioned local JSON / CSV or equivalent fixture source to `CandleSeries`
- data quality validation for symbol, timeframe, timestamps, OHLC, timezone / session metadata, and data quality errors
- acceptance docs for local ingestion `[data]` failures

Acceptance:

- no live TradingView, MCP, broker feed, external database, or network download dependency
- invalid source data fails closed and does not become executable replay input
- Unicorn / OTE replay gates continue to consume contract-visible candle / snapshot APIs

### Phase 15: Broker Projection CCR

Branch: `m1-inn-32-broker-execution-projection-ccr`

Deliverables:

- `CCR-0003` for future broker adapter -> `ExecutionReport` projection boundary
- decision on whether current `ExecutionReport.source="broker"` is sufficient
- raw payload reference rules and adapter-local model isolation
- activation gate for any future broker adapter implementation issue

Acceptance:

- no TV paper broker, Tradovate, live broker, external API, token, secret, or real order handling
- future broker adapter can only project into `ExecutionReport`, not leak raw broker state into `OrderIntent` / `PositionState`
- if the CCR is Deferred / Rejected, implementation remains blocked

### Phase 16: Fifth-Batch Regression / Readiness

Branch: `m1-inn-33-fifth-batch-regression-readiness`

Deliverables:

- focused regression matrix for data, snapshot, plan / narrative, setup, risk, order, execution, position, review, and observability
- readiness criteria for external LLM, external market data, and broker adapter work
- runbook updates that record accepted warnings and known local environment limits

Acceptance:

- matrix runs locally without external services
- fifth-batch gates and existing M1 gates remain traceable by failure stage
- no production flow semantics are changed to make the matrix pass

## 5. Test Strategy

Initial tests should be small and contract-focused:

```text
tests/unit/market_structure/test_projections.py
tests/unit/market_state/test_snapshot_builder.py
tests/unit/planning/test_models.py
tests/unit/trading_flow/test_unicorn_flow.py
tests/integration/test_m1_unicorn_replay.py
```

Do not start with a broad end-to-end test that forces all packages to exist at once. Build contract confidence layer by layer, then wire replay.

## 6. Review Checklist

Before starting `INN-11`, verify:

- `MarketStructureEvent` can represent every required Unicorn event.
- `MarketStateSnapshot` has no order permission field.
- `TradingPlan` is mandatory before `SetupDecision`.
- `RiskDecision` gates `OrderIntent`.
- Legacy `pda_engine` remains import-compatible.
- Any field missing from contracts has a CCR instead of an ad hoc implementation.

Before starting fifth-batch implementation:

- `INN-30` starts first and must remain deterministic / local; no external LLM.
- `INN-31` starts after `INN-30`; no live feed, MCP, broker feed, external database, or network dependency.
- `INN-32` is governance-only; it has produced accepted `CCR-0003` and must not implement a broker adapter.
- `INN-33` starts last and should read the outcomes of `INN-30`, `INN-31`, and `INN-32` / `CCR-0003`.
- External LLM calls, TV paper broker, live broker, and external market-data ingestion remain out of scope.
