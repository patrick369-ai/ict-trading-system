# M1 Acceptance Scenarios

Date: 2026-05-06

Status: Draft v32 through `INN-126`; M2 INN-EXEC-B post-fill bar-step monitor acceptance recorded on top of `INN-122` (PR #64) and twenty-first-batch source-agnostic closed-bar entry closure

本文记录 M1 replay acceptance scenario。Multica issue 可以说明任务状态，但可复用的验收口径必须回写到仓库。

## M1-RP-001 Unicorn Detector To Snapshot Gate

### Purpose

验证 Unicorn M1 所需的 detector contract-visible evidence 可以稳定进入 `MarketStateSnapshot`，且 snapshot-visible refs 全部可解析。

### Scope

本阶段只覆盖 PR #2 / `INN-11` 后的 gate：

```text
detector output -> MarketStructureEvent -> MarketStateSnapshot
```

不覆盖 `setup`、`risk`、`order`、`position`、`review`。完整 Unicorn trade lifecycle 依赖 `INN-14` Trading Flow contract 和实现。

### Command

```bash
pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py
```

### Fixture

Fixture: `tests/fixtures/m1_unicorn_replay.py`

该 fixture 使用 contract-visible API 构造：

- `MarketStructureEvent`
- `EntityRef`
- `MarketStateSnapshot`
- `build_market_state_snapshot`

不得读取 legacy detector 私有结构来让验收通过。

### Required Evidence

Unicorn M1 detector output 必须包含：

- `fvg`
- `breaker_block` 或 `order_block`
- `mss` 或 `bos`
- `displacement`
- `liquidity_sweep`
- `bsl`
- `ssl`

### Failure Stages

当前 acceptance gate 使用两个 focused tests 定位失败：

- `projection`: detector contract-visible evidence 缺失、状态不成立，或 replay `source_refs` 不可解析。
- `snapshot`: `build_market_state_snapshot` 生成的 `MarketStateSnapshot` 缺少 required refs、存在 `build_warnings`，或 snapshot-visible refs 不可解析。

`liquidity_sweep` 自身应保持 `confirmed`；被 sweep 消费的 `bsl` / `ssl` source pool 应表达为 `consumed` recent evidence。若 snapshot 需要 `nearest_bsl` / `nearest_ssl`，必须使用独立的 active liquidity pool，不得把已被 sweep 消费的 pool 同时当作 nearest active liquidity。

后续 lifecycle replay gate 必须继续把失败归因到：

```text
detector / snapshot / setup / risk / order / position / review
```

## M1-RP-002 Unicorn Full Flow Replay Gate

### Purpose

验证第一阶段 `MarketStateSnapshot` fixture 可以作为 Trading Flow 输入，确定性跑通：

```text
MarketStateSnapshot + TradingPlan
  -> SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
```

### Scope

本阶段覆盖 `setup`、`risk`、`order` gate，不覆盖 broker submission、`PositionState` 或 `TradeReview`。

测试只消费 contract-visible API：

- `MarketStateSnapshot`
- `TradingPlan`
- `run_unicorn_trading_flow`
- `SetupDecision`
- `TradeCandidate`
- `RiskDecision`
- `OrderIntent`

不得读取 `pda_engine` 或 detector 私有模型，也不得为了测试通过修改 production flow 语义。

### Command

```bash
pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py
```

### Scenarios

- bullish happy path: `SetupDecision.confirmed`、`TradeCandidate`、`RiskDecision.approved`、`OrderIntent.ready`。
- no-plan fail closed: 不生成 `SetupDecision`、`TradeCandidate`、`RiskDecision` 或 `OrderIntent`。
- empty-direction plan fail closed: 生成 `not_applicable` `SetupDecision`，不得生成 `TradeCandidate` 或 order。
- risk reject: 允许生成 `TradeCandidate`，但 `RiskDecision.rejected` 时不得生成 `ready` / `submitted` `OrderIntent`。

### Failure Stages

Acceptance 断言消息必须用以下阶段前缀定位失败：

```text
[detector] / [snapshot] / [setup] / [risk] / [order]
```

## M1-RP-003 Unicorn Lifecycle Replay Gate

### Purpose

验证现有 Unicorn replay fixture 可以从 detector-visible evidence 一路跑到 `PositionState`
和 `TradeReview`，并在 replay acceptance 中定位 `position` / `review` 阶段失败。

### Scope

本阶段覆盖完整 M1 Unicorn replay gate：

```text
detector output
  -> MarketStructureEvent
  -> MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> PositionState
  -> TradeReview
```

不提交真实 broker order，不引入 `ExecutionReport` contract，不读取 legacy detector 私有结构。
`PositionState` / `TradeReview` 只通过 `src/ict_trader/trade_manager/` 的公开 lifecycle helper
构建。

### Command

```bash
pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py
```

### Fixture

Fixture: `tests/fixtures/m1_unicorn_replay.py`

该 gate 复用 M1 Unicorn bullish replay fixture，并只消费 contract-visible API：

- `MarketStructureEvent`
- `MarketStateSnapshot`
- `TradingPlan`
- `SetupDecision`
- `TradeCandidate`
- `RiskDecision`
- `OrderIntent`
- `PositionState`
- `TradeReview`

### Scenarios

- bullish lifecycle happy path: `OrderIntent.ready` 进入 `planned -> submitted -> open -> closed`
  `PositionState`，并生成可追溯完整链路的 `TradeReview` skeleton。
- risk reject fail closed: `RiskDecision.rejected` / `OrderIntent.rejected` 只能生成
  `PositionState.invalidated`，不得进入 `open`。
- review traceability guard: `TradeReview` 不接受断开的
  `PositionState -> OrderIntent` 引用链。

### Failure Stages

Acceptance 断言消息必须用以下阶段前缀定位失败：

```text
[detector] / [snapshot] / [setup] / [risk] / [order] / [position] / [review]
```

`[position]` 用于定位 `PositionState` 状态转换、open guard、时间字段和
`OrderIntent` 追溯失败。`[review]` 用于定位 `TradeReview` skeleton 的 plan / setup /
candidate / risk / order / position 引用链失败。

## M1-RP-004 OTE Lifecycle Replay Gate

### Purpose

验证 OTE 作为 M1 第二候选 setup 时，可以从 contract-visible replay fixture 跑通：

```text
MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision(OTE)
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> PositionState
  -> TradeReview
```

### Scope

本阶段覆盖 OTE replay acceptance gate，不提交真实 broker order，不引入 paper broker、
外部行情源或 data ingestion pipeline。测试只消费 contract-visible API：

- `MarketStructureEvent`
- `MarketStateSnapshot`
- `TradingPlan`
- `run_ote_trading_flow`
- `SetupDecision`
- `TradeCandidate`
- `RiskDecision`
- `OrderIntent`
- `PositionState`
- `TradeReview`

不得读取 `pda_engine`、legacy `OTEEntryDetector` 私有结构或 detector 私有模型来让验收通过。

### Command

```bash
pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py
```

### Fixture

Fixture: `tests/fixtures/m1_ote_replay.py`

该 fixture 使用 public contract 构造 OTE replay 所需的最小证据：

- `ote_zone`
- `fvg` 或 `order_block` 反应区
- `mss` 或 `bos`
- 目标流动性 `bsl` / `ssl`
- 可选的 `liquidity_sweep` / `displacement` traceability evidence

### Scenarios

- bullish lifecycle happy path: `SetupDecision(OTE).confirmed`、`TradeCandidate`、
  `RiskDecision.approved`、`OrderIntent.ready`，并进入 `planned -> submitted -> open -> closed`
  `PositionState`，最终生成 `TradeReview` skeleton。
- no-plan fail closed: 缺 `TradingPlan` 时不得生成 setup、candidate、risk 或 order。
- risk reject fail closed: `RiskDecision.rejected` / `OrderIntent.rejected` 只能生成
  `PositionState.invalidated`，不得进入 `open`。
- review traceability guard: `TradeReview` 不接受断开的
  `PositionState -> OrderIntent` 引用链。

### Failure Stages

Acceptance 断言消息必须用以下阶段前缀定位失败：

```text
[snapshot] / [plan] / [setup] / [risk] / [order] / [position] / [review]
```

`[snapshot]` 用于定位 replay fixture、snapshot build warning、snapshot-visible refs 和
OTE 所需 contract evidence。`[plan]` 用于定位 `TradingPlan` 缺失、方向、setup allow-list、
session 和 `draw_on_liquidity` 解析问题。后续阶段沿用 Unicorn lifecycle gate 的语义。

## Fourth-Batch Gates

第四批 gates 已由 `INN-25`、`INN-27`、`INN-28` 实现；`INN-26` 的
`CCR-0002` 已 accepted 并写入 `ExecutionReport` contract。第四批最终
`pytest tests/acceptance` 为 22 passed。

### M1-RP-005 Deterministic Replay Data Hydration Gate

Related issue: `INN-25`

Purpose:

验证本地、可版本化、无网络依赖的 replay data source 可以 hydrate Unicorn / OTE replay 输入，并继续生成 contract-visible `MarketStateSnapshot`。

### Command

```bash
pytest tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
```

### Fixture Source

Fixture source: `tests/fixtures/replay_data/m1_replay_candles.json`

Hydration path:

```text
LocalReplayCandleFixtureSource
  -> ReplayCandleFixture
  -> CandleSeries
  -> recent_candles on Unicorn / OTE fixture builders
  -> MarketStructureEvent.raw_ref(candle_series)
  -> MarketStateSnapshot
```

The fixture source is a versioned local JSON file and must not read TradingView,
MCP, live feed, broker feed or an external database.

Target flow:

```text
local replay candle fixture
  -> Candle / CandleSeries
  -> MarketStructureEvent
  -> MarketStateSnapshot
  -> existing Unicorn / OTE lifecycle gates
```

Failure stages must include:

```text
[data] / [snapshot] / [plan] / [setup] / [risk] / [order] / [position] / [review]
```

### Scenarios

- Unicorn happy path: local replay candle source hydrates `CandleSeries`, builds
  `MarketStateSnapshot`, and reaches `TradeReview` through the existing Unicorn lifecycle flow.
- OTE happy path: local replay candle source hydrates `CandleSeries`, builds
  `MarketStateSnapshot`, and reaches `TradeReview` through the existing OTE lifecycle flow.

### Failure Stages

- `[data]`: local JSON fixture source, scenario lookup, deterministic `CandleSeries`,
  candle source tags and `MarketStructureEvent.raw_ref` traceability.
- `[snapshot]`: snapshot build warnings, `recent_candles` hydration, latest price,
  required evidence and snapshot-visible `EntityRef` resolution.
- `[plan]`: `TradingPlan` symbol, setup allow-list, direction and `draw_on_liquidity`.
- `[setup]` / `[risk]` / `[order]` / `[position]` / `[review]`: same lifecycle
  semantics as `M1-RP-003` and `M1-RP-004`.

Forbidden:

- 不依赖 TradingView、MCP、live feed、broker feed 或外部数据库。
- 不读取 legacy detector 私有结构绕过 `MarketStateSnapshot`。
- 不改变 setup / risk / order / position 业务语义。

### M1-RP-006 Paper-Sim Execution Gate

Related issues: `INN-26`, `INN-27`

Activation gate:

- `CCR-0002` has been Accepted after user business decision and `Main Session Codex` integration review.
- `INN-25` deterministic replay data source is complete; implementation must use it.
- `INN-27` must not introduce execution fields outside the accepted contract.

Purpose:

在 `CCR-0002` 被接受后，验证 internal deterministic paper-sim execution 能把 approved `OrderIntent` 转成 accepted execution report / simulated fill，并进入 `PositionState` 与 `TradeReview`。

Target flow:

```text
MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> ExecutionReport / simulated fill
  -> PositionState
  -> TradeReview
```

Failure stages must include:

```text
[data] / [snapshot] / [plan] / [setup] / [risk] / [order] / [execution] / [position] / [review]
```

Command:

```bash
pytest tests/acceptance/test_m1_paper_sim_execution_gate.py
```

Scenarios:

- Unicorn happy path: deterministic replay `CandleSeries` touches `OrderIntent.entry_price`, producing `ExecutionReport.status="filled"` with `source="paper_sim"`, then `PositionState.open` and `TradeReview`.
- OTE happy path: same paper-sim execution path through the OTE contract-facing flow.
- risk reject fail closed: `RiskDecision.rejected` / `OrderIntent.rejected` produces `ExecutionReport.status="rejected"` and `PositionState.invalidated`, without fill fields or open position.

Required execution assertions after `CCR-0002` acceptance:

- `[execution]` accepts only `RiskDecision.approved` plus `OrderIntent.ready`.
- `[execution]` produces `ExecutionReport.status="filled"` for the happy path.
- `ExecutionReport.source` must be `paper_sim` for internal deterministic paper-sim, not `broker`.
- `ExecutionReport.order_intent_id`, `symbol`, `side`, `filled_at`, `filled_quantity`, and `avg_fill_price` must be internally consistent with `OrderIntent`.
- `PositionState.open` / `partial` must be driven by filled / partially filled `ExecutionReport`, with `lifecycle_events` containing an `execution_report` ref.
- `TradeReview` must remain traceable to plan, setup, candidate, risk, order, execution report, and position.

Forbidden:

- 不接 TV paper broker、live broker、Tradovate 或外部 broker API。
- 不把 fill 语义塞进 `OrderIntent.status`。
- 不允许 rejected risk / rejected order 生成 filled 或 open position。

### M1-RP-007 Replay Observability Gate

Related issue: `INN-28`

Purpose:

验证 Unicorn / OTE / paper-sim replay gate 能输出稳定、可断言的阶段摘要或 trace 对象，用于 issue review 和失败归因。

Command:

```bash
pytest tests/acceptance/test_m1_replay_observability_gate.py
```

Acceptance surface:

- `ReplayAuditSummary` 是当前 gate 的稳定输出对象。
- `ReplayStageSummary.stage` 使用与 acceptance failure prefix 一致的阶段名。
- `ReplayStageSummary.status` 只表达 observability surface 是否捕获该阶段，不改变交易业务状态。
- 业务状态保留在 `subject_status`，例如 `SetupDecision.status`、`RiskDecision.status`、`OrderIntent.status`、`ExecutionReport.status` 和 `PositionState.status`。

Required trace coverage:

- replay data source / fixture id
- snapshot id and build warnings
- plan id and allowed setup / direction
- setup decision id and status
- candidate id
- risk decision id and status
- order intent id and status
- execution report id and status, when `CCR-0002` is accepted
- position state id and status
- trade review id

Failure stages:

```text
[data] / [snapshot] / [plan] / [setup] / [risk] / [order] / [execution] / [position] / [review]
```

Scenarios:

- Unicorn lifecycle replay produces `ReplayAuditSummary` with pass summaries for `[data]`、`[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[position]`、`[review]` and `not_applicable` for `[execution]`.
- OTE lifecycle replay produces the same stable stage summary shape.
- Paper-sim replay produces `[execution]` summary with `ExecutionReport.id`、`status` and `source="paper_sim"` while preserving the same plan / setup / risk / order / position / review trace ids.

Forbidden:

- 不接外部日志平台、metrics backend、broker telemetry 或通知系统。
- 不调用 LLM 生成复盘解释。
- 不把 observability summary 写成 LLM 解释、broker telemetry 或 live monitoring。

## Fifth-Batch Gates

第五批只允许可离线复现的 gate。`INN-30` 已实现 structured narrative / plan gate；
后续 backlog issue 未经用户批准并由 `Main Session Codex` 切到 `todo` 前，不启动实现 Agent。

第五批不引入外部 LLM 调用、外部行情源、TV paper broker、live broker、外部 broker API
或真实订单。若实现发现 `contracts.md` 字段不足，必须先提交 CCR。

### M1-RP-008 Structured Narrative / Plan Gate

Related issue: `INN-30`

Purpose:

验证 deterministic profile / narrative builder 可以从 `MarketStateSnapshot` 和 explicit profile
inputs 生成 valid `MarketNarrative` / `TradingPlan`，并在不可交易输入下 fail closed。

Target flow:

```text
MarketStateSnapshot + explicit profile inputs
  -> WeeklyProfile / DailyProfile / SessionState / MarketRegime
  -> MarketNarrative
  -> TradingPlanBuildResult
  -> TradingPlan
  -> existing Unicorn / OTE setup, risk, order, execution gates
```

Command:

```bash
pytest tests/acceptance/test_m1_structured_narrative_plan_gate.py
```

Required scenarios:

- valid profile / narrative input produces a `TradingPlan` usable by Unicorn and OTE replay fixtures.
- accepted `TradingPlanBuildResult` includes `status="accepted"`、`MarketNarrative` and `TradingPlan`.
- missing direction, unresolved `draw_on_liquidity`, unsupported setup, or conflicting profile input rejects with `status="rejected"` and reasons.
- rejected plan build must not produce setup, candidate, risk, order, execution, position, or review artifacts.

Forbidden:

- 不调用外部 LLM、MCP、知识库或 prompt orchestration。
- 不让 LLM 文本绕过 structured validation。
- 不改变 setup / risk / order / execution 语义来适配 narrative builder。

### M1-RP-009 Local Historical Market Data Ingestion Gate

Related issue: `INN-31`

Purpose:

验证本地 historical market data source / manifest 可以确定性生成 canonical `CandleSeries`，并把
data quality errors 明确归因到 `[data]`。

Expected command after implementation:

```bash
pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

Fixture source:

```text
tests/fixtures/replay_data/local_historical_manifest.json
  -> tests/fixtures/replay_data/local_historical_unicorn.json
  -> tests/fixtures/replay_data/local_historical_ote.csv
  -> tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv
```

`INN-55` adds a small versioned real historical slice for `NQ 06-26` 1m. It is derived from
the user-provided raw CSV with SHA256
`3a3c83102c8923eac0c3939fc69b33099d166b1a35bb103213abc6fd8018700d`; the full raw file and
full canonical CSV are not committed. The canonical timestamp policy is
`America/New_York` wall-clock bar close/end label minus one minute, converted to UTC
open-time `ts_utc`. The committed slice covers `2026-03-20T13:30:00+00:00` through
`2026-03-20T13:49:00+00:00` and must remain strictly 1m continuous; gaps are not silently
filled.

Hydration path:

```text
LocalHistoricalCandleSource
  -> LocalHistoricalCandleDataset
  -> CandleSeries
  -> Unicorn / OTE replay fixture builders
  -> MarketStructureEvent.raw_ref(candle_series)
  -> MarketStateSnapshot
  -> lifecycle replay gates
```

Manifest v1 requires:

- `source_id`
- `datasets[*].dataset_id`
- `datasets[*].symbol`
- `datasets[*].timeframe`
- `datasets[*].timestamp_timezone="UTC"`
- `datasets[*].session.name`
- `datasets[*].session.timezone`
- `datasets[*].as_of`
- `datasets[*].data_watermark`
- `datasets[*].files[*].path`
- optional `datasets[*].files[*].format` of `json` or `csv`

`files[*].path` must be relative to the manifest directory and must not escape it.
`data_watermark` must be no earlier than the latest candle timestamp and no later than `as_of`.

Required scenarios:

- local JSON / CSV / manifest source hydrates `CandleSeries` and drives Unicorn / OTE replay gates.
- user `NQ 06-26` real-data small slice hydrates canonical `CandleSeries` with `UTC` open-time
  timestamps, `America/New_York` session metadata, strict 1m ordering, OHLCV, closed bars,
  source tags and `data_watermark`.
- invalid OHLC, missing fields, unordered timestamps, symbol / timeframe mismatch, or timezone metadata errors fail closed.
- data source path remains versioned and local; no network access is required.

Failure stages:

- `[data]`: local manifest parse / lookup, file format, required candle fields, UTC timestamp,
  monotonic timestamp order, OHLC legality, symbol / timeframe consistency, session metadata,
  data watermark and `CandleSeries` source tags / raw refs.
- `[snapshot]`: snapshot build warnings, latest price, `recent_candles` hydration and
  snapshot-visible `EntityRef` resolution.
- `[setup]` / `[risk]` / `[order]` / `[position]` / `[review]`: same lifecycle semantics
  as `M1-RP-003` and `M1-RP-004`.

Forbidden:

- 不接 live TradingView、MCP 实时源、broker feed、外部数据库或网络下载。
- 不把 `INN-55` small slice 解释为 live feed、broker 接入或完整 backtest 数据集。
- 不绕过 `MarketStateSnapshot` 读取 detector 私有状态。
- 不引入 full backtest engine。

### M1-RP-010 Broker Projection Contract Review Gate

Related issue: `INN-32`

Purpose:

验证 future broker adapter 在进入 M1 core 前只能输出 `ExecutionReport(source="broker")`
projection，不能让 Trading Flow、`PositionState` 或 `TradeReview` 依赖 adapter-local broker models。

Scope:

本 gate 是 contract / ADR review gate，不实现 broker adapter，不接 TV paper broker、Tradovate、
live broker、external API、token、secret 或真实订单。

Accepted contract assertions after `CCR-0003`:

- 当前 `ExecutionReport.source="broker"` 足够；M1 不新增 broker-specific fields。
- Future broker adapter local `BrokerOrder` / `OrderResponse` / broker event 必须投影为
  `ExecutionReport` 后才能进入 M1 core。
- `source="broker"` report 必须携带 `raw_ref`，指向 adapter-local sanitized evidence。
- Raw broker payload、DOM text、adapter dict、native broker IDs 和 broker state machine 不得进入
  `OrderIntent`、`PositionState` 或 `TradeReview`。
- Future implementation issue 必须先用 fake / local adapter evidence tests 验证 projection，再考虑任何
  real paper / live broker integration。

Future implementation expected test coverage:

- approved `RiskDecision` + `OrderIntent.ready/submitted` gate。
- rejected / accepted / partially_filled / filled / cancelled / expired status mapping。
- broker projection `raw_ref` required and raw payload leak guards。
- filled / partially filled broker `ExecutionReport` 才能驱动 `PositionState.open` / `partial`。

Forbidden:

- 不把 broker adapter implementation、external API 或真实订单作为本 gate 的通过条件。
- 不用 broker raw payload 填充 M1 contract fields。
- 不新增 `ExecutionReport` 字段来绕过 `CCR-0003`。

### M1-RP-011 Fifth-Batch Regression / Readiness Matrix

Related issue: `INN-33`

Purpose:

在 fifth-batch narrative / data ingestion / broker projection CCR 完成后，提供一组本地可运行的
focused regression commands 和 readiness criteria，用于判断是否可以进入外部 LLM、外部行情源或
broker adapter 的下一阶段。

Command:

```bash
python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Fast acceptance-only command:

```bash
python -m pytest tests/acceptance
```

Required coverage:

- existing M1 acceptance gates: Unicorn、OTE、deterministic data、paper-sim execution、replay observability。
- fifth-batch narrative / plan gate。
- fifth-batch local historical data ingestion gate。
- `INN-32` / `CCR-0003` broker projection CCR 结论、activation gate 和 blocker 状态。
- stage matrix covering `[data]`、`[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[execution]`、`[position]`、`[review]` and observability.

Required readiness criteria:

- external LLM issue can only move from `backlog` to `todo` after the deterministic structured narrative / plan gate passes locally, and the new issue keeps LLM output behind structured validation with fake / recorded local responses first.
- external market data issue can only move from `backlog` to `todo` after local historical ingestion gates pass locally, and the new issue proves adapter output becomes canonical `CandleSeries` with `[data]` fail-closed errors before any live source.
- broker adapter issue can only move from `backlog` to `todo` after `CCR-0003` / ADR-007 is visible, paper-sim execution gates pass locally, and the new issue starts with fake / local adapter evidence projection tests into `ExecutionReport(source="broker")`.

Acceptance assertions:

- the regression command runs without external LLM, live feed, broker feed, external database, broker account, token, secret or real order access.
- every readiness blocker maps to a bounded context stage or to a CCR requirement.
- `CCR-0003` remains Accepted: no broker-specific `ExecutionReport` fields are required for M1, but broker adapter implementation remains blocked until fake / local projection tests and a separate issue exist.
- rejected / failed readiness must not be worked around by changing production trading semantics.

Forbidden:

- 不把 readiness gate 绑定到外部服务。
- 不用 live broker / live feed / external LLM 作为通过条件。
- 不修改 production flow 语义来让 regression matrix 通过。

### M1-RP-012 Sixth-Batch Boundary / Readiness Gates

Related issues: `INN-35`, `INN-36`, `INN-37`, `INN-38`

Purpose:

在 fifth-batch readiness guard 之后，验证下一组外部依赖边界只能先通过本地、fake / recorded、
可复现的 acceptance gates 进入 M1。`INN-35` 已补齐 fake / recorded LLM response boundary
gate；`INN-36` 已补齐 recorded external market data import gate；`INN-37` 已补齐 fake broker
projection gate；`INN-38` 统一收口 focused regression matrix 和下一阶段 activation guard。

`INN-35` command:

```bash
pytest tests/unit/adapters/test_llm_recorded_response.py tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

Implemented gates:

- `INN-35`: fake / recorded external LLM response -> structured validator ->
  `ProfileNarrativeInput` -> `MarketNarrative` -> `TradingPlanBuildResult`，then existing
  Unicorn / OTE setup -> risk -> order -> paper-sim execution gates。
- `INN-36`: recorded external market data payload -> source-specific parser / normalizer ->
  canonical `CandleSeries` -> `MarketStateSnapshot` / replay gate。Implemented command:
  `pytest tests/acceptance/test_m1_recorded_external_market_data_import_gate.py`。
- `INN-37`: fake adapter-local broker evidence -> `ExecutionReport(source="broker")`
  projection -> `PositionState` / `TradeReview` traceability。Implemented command:
  `pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py`。
- `INN-38`: focused regression matrix and activation runbook covering the new gates and existing
  M1 lifecycle.

`INN-38` focused readiness command:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Required readiness criteria:

- `INN-35` must prove LLM output cannot bypass `ProfileNarrativeInput` /
  `TradingPlanBuildResult` validation. Missing fields, directional conflict, unparseable /
  unresolved DOL and `unknown` profile values must reject with auditable reasons. Rejected plan
  builds must not produce setup / candidate / risk / order objects.
- `INN-36` must prove recorded external data becomes canonical `CandleSeries` and invalid source
  data fails closed with `[data]` attribution before detector / snapshot consumption.
- `INN-37` must prove broker adapter-local evidence is only visible to M1 core through
  `ExecutionReport(source="broker")`, with `raw_ref` pointing to sanitized adapter-local evidence.
- `INN-38` must keep the regression command local and deterministic, and must state go / no-go
  criteria before any true external dependency is considered.

Acceptance assertions:

- No gate requires external LLM provider availability, live TradingView, MCP realtime, broker feed,
  external database, broker account, token, secret or real order access.
- No gate changes `MarketNarrative`, `TradingPlan`, `CandleSeries`, `MarketStateSnapshot` or
  `ExecutionReport` contract fields without a prior CCR.
- No gate lets free-form model text, source-specific raw bars, broker-native status or adapter raw
  payload enter Trading Flow / Position / Review as contract-visible business facts.
- Every failure maps to `[data]`, `[snapshot]`, `[plan]`, `[setup]`, `[risk]`, `[order]`,
  `[execution]`, `[position]`, `[review]`, observability, or a CCR blocker.

Forbidden:

- 不把第六批 acceptance 绑定到真实 external LLM、live feed、broker feed、TV paper broker、
  Tradovate、live broker、external API、token、secret 或真实订单。
- 不用本地 fake / recorded gate 伪装成已经完成真实外部服务集成。
- 不修改 production trading semantics 来让 readiness 通过。

### M1-RP-013 Recorded External Market Data Import Gate

Related issue: `INN-36`

Purpose:

验证本地 recorded external market data payload 可以先通过 source-specific parser / normalizer
变成 canonical `CandleSeries`，再进入现有 Unicorn / OTE replay gate。该 gate 只证明
recorded import boundary，不授权 live feed、MCP realtime、broker feed、外部数据库、网络下载
或 credentials。

Command:

```bash
pytest tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

Fixture source:

```text
tests/fixtures/replay_data/recorded_external_manifest.json
  -> tests/fixtures/replay_data/recorded_external_unicorn.json
  -> tests/fixtures/replay_data/recorded_external_ote.csv
  -> tests/fixtures/replay_data/recorded_external_es_5m_rollover.json
```

Hydration path:

```text
RecordedExternalCandleSource
  -> RecordedExternalCandleDataset
  -> CandleSeries
  -> Unicorn / OTE replay fixture builders
  -> MarketStructureEvent.raw_ref(candle_series)
  -> MarketStateSnapshot
  -> lifecycle replay gates
```

Manifest v1 requires:

- `source_id`
- `datasets[*].dataset_id`
- `datasets[*].external_source="tradingview_recorded_export"`
- `datasets[*].source_schema="tradingview_ohlcv_v1"`
- `datasets[*].symbol`
- `datasets[*].timeframe`
- `datasets[*].timestamp_timezone="UTC"`
- `datasets[*].session.name`
- `datasets[*].session.timezone`
- `datasets[*].as_of`
- `datasets[*].data_watermark`
- `datasets[*].files[*].path`
- optional `datasets[*].files[*].format` of `json` or `csv`
- optional `datasets[*].files[*].source_schema="tradingview_ohlcv_v1"`

Recorded payloads must stay local and versioned. `files[*].path` must be relative to the
manifest directory and must not escape it. `data_watermark` must be no earlier than the latest
closed candle timestamp and no later than `as_of`.

Required scenarios:

- recorded JSON / CSV payload hydrates `CandleSeries` and drives Unicorn / OTE replay gates.
- `INN-41` matrix extension covers at least two symbols and two timeframes while each
  dataset hydrates as an isolated canonical `CandleSeries`.
- `INN-41` session rollover fixture crosses the local `America/New_York` session date
  boundary while keeping UTC timestamps, closed bars and watermark boundaries deterministic.
- invalid source, malformed bar, timezone mismatch, non-monotonic timestamp, open bar, or
  watermark mismatch fail closed.
- all data quality errors use `[data]` attribution before detector / snapshot consumption.

Failure stages:

- `[data]`: recorded manifest parse / lookup, source schema, required raw bar fields, UTC
  timestamp, monotonic timestamp order, OHLC legality, symbol / timeframe consistency,
  closedness, session metadata, data watermark and `CandleSeries` source tags / raw refs.
- `[snapshot]`: snapshot build warnings, latest price, `recent_candles` hydration and
  snapshot-visible `EntityRef` resolution.
- `[setup]` / `[risk]` / `[order]` / `[position]` / `[review]`: same lifecycle semantics
  as `M1-RP-003` and `M1-RP-004`.

Forbidden:

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、网络下载或 credentials。
- 不绕过 `CandleSeries` 或 `MarketStateSnapshot` 把 source-specific raw bars 喂给 setup /
  risk / order。
- 不改变 `CandleSeries`、`MarketStateSnapshot`、detector、setup、risk、order、position 或
  review 语义来让 recorded import gate 通过。

### M1-RP-014 Fake Broker Adapter Evidence Projection Gate

Related issue: `INN-37`

Purpose:

验证 fake adapter-local broker evidence 可以在不接真实 broker 的前提下，确定性投影为
contract-visible `ExecutionReport(source="broker")`，并驱动 `PositionState` / `TradeReview`
traceability。

Command:

```bash
pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

Target flow:

```text
OrderIntent + approved RiskDecision
  -> fake adapter-local broker evidence
  -> ExecutionReport(source="broker", raw_ref=adapter-local evidence ref)
  -> PositionState
  -> TradeReview
```

Required scenarios:

- approved `RiskDecision` + `OrderIntent.ready/submitted` can project local fake broker fill evidence into `ExecutionReport(source="broker")`.
- accepted / confirmed evidence maps to `ExecutionReport.status="accepted"` and must not open position.
- filled / partially filled evidence maps to `filled` / `partially_filled` with fill fields and drives `PositionState.open` / `partial`.
- cancelled / expired evidence carries no fill fields and must not open position.
- rejected / ambiguous evidence maps fail-closed to `rejected` with `rejection_reasons` and must not be projected as fill.
- `raw_ref.context="broker_adapter"` and `raw_ref.kind` points to adapter-local sanitized evidence.
- raw broker payload sentinels, native order IDs, DOM text and adapter-private state do not appear in `OrderIntent`, `ExecutionReport` contract fields outside `raw_ref`, `PositionState` or `TradeReview`.

Failure stages:

- `[risk]`: non-approved `RiskDecision` must fail closed before fill projection.
- `[order]`: only `OrderIntent.ready` / `submitted` can enter broker projection.
- `[execution]`: evidence status mapping, `source="broker"`, `raw_ref`, fill fields and leak guard.
- `[position]`: only filled / partially filled broker `ExecutionReport` can open / partial position.
- `[review]`: review traceability remains through `PositionState.lifecycle_events` and `execution_report` ref.

Forbidden:

- 不接 TV paper broker、Tradovate、live broker、external API、broker feed、token、secret、
  account permission、验证码或真实订单。
- 不新增 broker-specific `ExecutionReport` fields。
- 不把 broker native status、native order ID、DOM text、adapter raw dict 或 raw payload 写入
  Trading Flow、`PositionState` 或 `TradeReview`。

### M1-RP-015 Sixth-Batch Focused Regression Readiness Gate

Related issue: `INN-38`

Purpose:

在 `INN-35` / `INN-36` / `INN-37` 均完成后，提供一个本地、确定性、无外部依赖的 regression
matrix，用于判断第六批 boundary gates 是否保留 M1 主链路 coverage，并给出下一阶段
go / no-go。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Required coverage:

- `[data]`: deterministic replay data、local historical ingestion、recorded external market data import、
  manifest / payload quality fail-closed。
- `[snapshot]`: `CandleSeries` hydrated `recent_candles`、`MarketStructureEvent.raw_ref`、
  `MarketStateSnapshot` build warnings and visible ref resolution。
- `[plan]`: deterministic structured profile input、fake / recorded LLM response validation、
  `TradingPlanBuildResult.accepted` / `rejected` and rejected-plan no-flow guard。
- `[setup]`: Unicorn / OTE `SetupDecision` and `TradeCandidate` from contract-visible snapshot and plan。
- `[risk]`: approved / rejected `RiskDecision` and no-order guard。
- `[order]`: `OrderIntent.ready` only after approved risk; rejected risk does not create submitted order。
- `[execution]`: paper-sim `ExecutionReport(source="paper_sim")` and fake broker
  `ExecutionReport(source="broker")` projection, including `raw_ref` and leak guards。
- `[position]`: planned / submitted / open / partial / closed / invalidated `PositionState`
  transitions driven only by valid order / execution evidence。
- `[review]`: `TradeReview` traceability to plan、setup、candidate、risk、order、execution and position。
- observability: `ReplayAuditSummary` stage summaries and trace ids remain stable.

Acceptance assertions:

- The command must not require external LLM provider availability, live TradingView, MCP realtime,
  broker feed, external database, broker account, token, secret, captcha, broker permission or real order access.
- `INN-35` output enters M1 only through `ProfileNarrativeInput` / `MarketNarrative` /
  `TradingPlanBuildResult`; free-form model text cannot become executable trading input.
- `INN-36` output enters M1 only as canonical `CandleSeries`; source-specific recorded raw bars cannot
  bypass `[data]` quality checks or `MarketStateSnapshot`.
- `INN-37` output enters M1 only as `ExecutionReport(source="broker")`; adapter-local broker models,
  native status, DOM text, native IDs and raw payload stay behind `raw_ref`.
- Any contract field gap blocks on CCR; tests must not be made green by changing production trading semantics.

Go / no-go after this gate:

- Go: plan a separate, user-approved issue for the next offline adapter boundary only if this command passes
  and the issue keeps fake / recorded evidence ahead of any true external dependency.
- No-go: real external LLM calls, live / network market data, TV paper broker, Tradovate, live broker,
  external API / feed, token / secret handling, broker account permissions and real orders remain outside
  the current readiness gate and require separate user approval, issue, branch and guard.

### M1-RP-016 LLM Multi-Response Fixture Gate

Related issue: `INN-40`

Purpose:

在 `INN-35` 的 fake / recorded response boundary 基础上，验证 provider-agnostic prompt / response
envelope、多条 recorded response fixture 和 rejection taxonomy 可以保持 deterministic `[plan]`
fail-closed 行为。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

Provider-agnostic local envelope fields:

- `RecordedLLMNarrativePrompt`: `schema_version`、`prompt_id`、`snapshot_id`、`created_at`、
  `response_schema_version`、`purpose`、`allowed_setups`、`allowed_sessions`。不包含可执行
  prompt text。
- `RecordedLLMNarrativeResponse`: `schema_version`、`source`、`response_id`、可选
  `prompt_id` / `prompt_schema_version`、`snapshot_id`、`captured_at` 和结构化 `profile`。
- 如果提供 prompt envelope，response 必须匹配 prompt id、prompt schema、response schema
  和 snapshot id；response / prompt / profile 时间不得早于 `MarketStateSnapshot.data_watermark`。

Rejection taxonomy:

| Code | Covers |
| --- | --- |
| `recorded_llm.schema_invalid` | missing / unsupported envelope schema、extra free-form fields、invalid typed payload |
| `recorded_llm.envelope_mismatch` | prompt / response / snapshot id 或 schema mismatch |
| `recorded_llm.stale_envelope` | prompt、response 或 profile 时间早于 snapshot watermark |
| `recorded_llm.profile_required` / `recorded_llm.profile_unknown` / `recorded_llm.profile_invalid` | required profile fields、`unknown` profile、structured profile validation |
| `recorded_llm.direction_invalid` / `recorded_llm.direction_conflict` | missing / neutral direction 或 profile / session direction conflict |
| `recorded_llm.dol_invalid` / `recorded_llm.dol_unresolved` | unparseable DOL 或无法在 snapshot 中解析 / 执行 |
| `recorded_llm.setup_allowlist` | `allowed_setups` 不满足 required setup |
| `recorded_llm.session_invalid` / `recorded_llm.regime_invalid` / `recorded_llm.plan_invalid` | builder fail-closed 的 session、regime 或其他 plan boundary failure |

Required scenarios:

- accepted recorded response 只能通过 `ProfileNarrativeInput` / `MarketNarrative` /
  `TradingPlanBuildResult` 进入 `TradingPlan`。
- schema missing、direction conflict、unknown profile、unresolvable DOL、unsupported setup、
  stale / mismatched envelope 必须被归入稳定 rejection taxonomy。
- rejected plan 不得产生 `SetupDecision`、`TradeCandidate`、`RiskDecision` 或 `OrderIntent`。
- prompt text、free-form model text 和 raw provider metadata 不得成为 executable trading input。

Forbidden:

- 不调用 external LLM provider、MCP、知识库或 provider SDK。
- 不要求 API key、token、secret、prompt cache、provider retry 或 fallback。
- 不新增 narrative / plan contract 字段；字段不足先提交 CCR。

### M1-RP-017 Recorded Market Data Matrix Gate

Related issue: `INN-41`

Purpose:

在 `INN-36` recorded external import boundary 基础上，验证 multi-symbol、multi-timeframe、
session rollover 和 source manifest compatibility 都能在本地 recorded payload 中保持 `[data]`
fail-closed。

Command:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

Fixture source:

```text
tests/fixtures/replay_data/recorded_external_manifest.json
  -> m1-unicorn-bullish-detector-snapshot-gate: MNQ 1m JSON
  -> m1-ote-bullish-lifecycle-replay-gate: MNQ 1m CSV
  -> m1-es-5m-session-rollover-matrix: ES 5m JSON crossing NY local midnight
```

Required scenarios:

- recorded manifest matrix 可生成 canonical `CandleSeries` per symbol / timeframe。
- multi-symbol / multi-timeframe datasets 保持独立 `source_id`、`CandleSeries.symbol`、
  `CandleSeries.timeframe`、`Candle.raw` 和 source tag。
- symbol / timeframe mismatch、unsupported schema、mismatched source metadata、non-UTC
  timestamp、non-monotonic bars、open bar、session metadata / rollover mismatch 和 watermark
  mismatch 必须 fail closed，并带 `[data]` 前缀。
- ES 5m rollover fixture 必须在 session timezone 内跨 local session date boundary，但
  `ts_utc` 仍保持 timezone-aware UTC 且严格递增。
- Unicorn 和 OTE recorded datasets 继续通过 `MarketStateSnapshot` 驱动现有 replay gate。
- source-specific raw bars 不得绕过 `CandleSeries` / `MarketStateSnapshot` 进入 setup、risk、order、
  execution、position 或 review。

Forbidden:

- 不接 live TradingView、MCP realtime、broker feed、外部数据库、网络下载或 pagination backfill。
- 不新增 realtime streaming、Parquet production storage 或全量 backtest engine。
- 不新增 `CandleSeries` / `MarketStateSnapshot` contract 字段；字段不足先提交 CCR。

### M1-RP-018 Fake Broker Lifecycle Guard

Related issue: `INN-42`

Purpose:

在 `INN-37` fake broker projection gate 基础上，验证 fake adapter-local lifecycle evidence 的
non-fill statuses、single-report partial fill、`raw_ref` traceability 和 raw payload leak guard。

Command:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

Required scenarios:

- `accepted` / `rejected` / `cancelled` / `expired` report 不携带 fill fields，不得打开
  `PositionState`。
- `rejected` report 必须有 `rejection_reasons`。
- `filled` / single-report `partially_filled` report 的 fill fields 符合 `ExecutionReport`
  validation；`partially_filled` quantity 必须大于 0 且小于 `OrderIntent.quantity`，否则 fail closed。
- 每个 `ExecutionReport(source="broker")` 必须携带 sanitized adapter evidence `raw_ref`，当前
  accepted context 为 `broker_adapter`。
- `filled` / `partially_filled` 通过 `execution_report` ref 进入 position / review traceability；
  non-fill / rejected path 也必须保留 `execution_report` lifecycle ref 以便复盘。
- raw payload、native broker id、DOM text 和 adapter dict 不出现在 `OrderIntent`、`ExecutionReport`
  contract fields outside `raw_ref`、`PositionState` 或 `TradeReview`。

Forbidden:

- 不接 TV paper broker、Tradovate、live broker、external API、broker account、token、secret 或真实订单。
- 不新增 `unknown` status、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle、
  account sync 或 reconciliation 字段；需要时先提交 CCR。

### M1-RP-019 Seventh-Batch Focused Regression Readiness Gate

Related issue: `INN-43`

Purpose:

在 `INN-40` / `INN-41` / `INN-42` 均完成并 merge 后，提供一个本地、确定性、无外部依赖的第七批
focused regression matrix，并给出下一阶段 go / no-go。该 gate 只收口 QA / replay / regression
readiness，不扩展 production flow 语义或 M1 contract。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Required coverage:

- `[data]`: `INN-41` recorded market data matrix、multi-symbol / multi-timeframe manifest、
  session rollover、closed bar 和 watermark fail-closed。
- `[snapshot]`: recorded / local `CandleSeries` hydration、`MarketStructureEvent.raw_ref`、
  `MarketStateSnapshot` build warnings 和 snapshot-visible ref resolution。
- `[plan]`: `INN-40` LLM multi-response fixture、provider-agnostic envelope、stable rejection
  taxonomy、`TradingPlanBuildResult.accepted` / `rejected` 和 rejected-plan no-flow guard。
- `[setup]` / `[risk]` / `[order]`: Unicorn / OTE `SetupDecision`、`TradeCandidate`、
  `RiskDecision`、`OrderIntent` 的既有 fail-closed 语义。
- `[execution]`: `INN-42` fake broker non-fill lifecycle、single-report partial fill guard、
  `raw_ref.context="broker_adapter"` 和 raw payload / native id / DOM leak guard。
- `[position]` / `[review]`: filled / partially filled broker report 才能 open / partial；
  non-fill / rejected broker report 不得打开 position，但必须保留 `execution_report` traceability。
- observability: `ReplayAuditSummary` stage summaries and trace ids remain stable.

Latest local verification:

```text
2026-05-03 12:43 CST / 2026-05-03T04:43Z activation session:
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
171 passed, 1 warning
```

The accepted warning is the existing
`PytestConfigWarning: Unknown config option: asyncio_mode` local environment warning.

Go / no-go:

- Go: only to another fake / recorded / local evidence issue if this command passes and no CCR is open.
  The new issue must have separate user approval, issue, branch, owner, write scope, forbidden scope
  and activation guard.
- No-go: real external LLM calls、live / network data、TV paper broker、Tradovate、live broker、
  external API / feed、token / secret handling、broker account permissions and real orders still require
  separate user approval, issue, branch and guard.

### M1-RP-020 Offline LLM Orchestration Harness Gate

Related issue: `INN-45`

Purpose:

在 `INN-40` fake / recorded LLM multi-response fixture 基础上，验证 offline prompt / response
orchestration harness 可以确定性消费本地 envelope，并继续把 accepted / rejected path 限定在
既有 planning boundary 内。该 gate 只证明本地 orchestration harness，不授权 external LLM
provider、MCP、知识库、provider SDK、token、secret、prompt cache、retry 或 fallback。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

Target flow:

```text
RecordedLLMNarrativePrompt + RecordedLLMNarrativeResponse[]
  -> offline orchestration harness
  -> ProfileNarrativeInput / MarketNarrative / TradingPlanBuildResult
  -> accepted TradingPlan or stable recorded_llm.* rejection taxonomy
```

Required scenarios:

- local prompt / response envelopes are processed in deterministic response order.
- accepted response enters M1 only through `ProfileNarrativeInput` / `MarketNarrative` /
  `TradingPlanBuildResult`.
- rejected response aggregates stable `recorded_llm.*` taxonomy and does not produce
  `SetupDecision`, `TradeCandidate`, `RiskDecision`, `OrderIntent` or `ExecutionReport`.
- prompt text、free-form model text、raw provider metadata、provider credential 和 prompt cache
  不得成为 executable trading input。

Failure stages:

- `[plan]`: prompt / response envelope、orchestration order、schema、taxonomy、profile、
  direction、DOL、setup allow-list、session / regime or builder rejection.
- `[setup]`: only after an accepted `TradingPlan` enters the existing Unicorn / OTE setup flow.

Forbidden:

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库或任何 external LLM API。
- 不要求 API key、token、secret、prompt cache、provider retry、provider fallback 或网络。
- 不新增 `ProfileNarrativeInput`、`MarketNarrative` 或 `TradingPlan` contract 字段；字段不足先提交 CCR。

### M1-RP-021 Recorded Vendor Data Normalization Gate

Related issue: `INN-46`

Purpose:

在 `INN-41` recorded market data matrix 基础上，验证 recorded vendor payload alias、columnar
format、nested metadata 和 manifest containment guard 仍能确定性 normalize 为 canonical
`CandleSeries`。该 gate 只证明本地 recorded vendor normalization，不授权 live feed、MCP
realtime、broker feed、vendor API、外部数据库、network download、credentials 或 vendor account。

Command:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

Fixture source:

```text
tests/fixtures/replay_data/recorded_vendor_manifest.json
  -> tests/fixtures/replay_data/recorded_vendor_columnar_mnq_1m.json
```

Target flow:

```text
RecordedExternalCandleSource
  -> recorded vendor payload parser / normalizer
  -> canonical CandleSeries
  -> MarketStateSnapshot hydration / replay gate
```

Required scenarios:

- columnar vendor payload and `data` / `rows` aliases normalize to canonical candles.
- nested metadata, timeframe aliases and field aliases are resolved explicitly.
- resolved manifest path containment rejects absolute path、`..` escape and symlink escape.
- unsupported schema、mismatched metadata、non-UTC timestamp、non-monotonic bars、open bar、
  malformed OHLC、watermark mismatch and missing required fields fail closed with `[data]`.
- normalized vendor dataset can drive existing snapshot / replay data gate without live / network dependency.

Failure stages:

- `[data]`: manifest schema、vendor payload parsing、alias normalization、resolved path
  containment、timezone、watermark、closedness、symbol / timeframe mismatch and `CandleSeries` source tags.
- `[snapshot]`: canonical `CandleSeries` is valid but snapshot hydration、recent candles or
  snapshot-visible refs fail.

Forbidden:

- 不接 live TradingView、MCP realtime、broker feed、vendor API、外部数据库、network download、
  pagination backfill 或 credentials。
- 不绕过 `CandleSeries` 或 `MarketStateSnapshot` 把 vendor raw bars 喂给 setup / risk / order。
- 不新增 `CandleSeries`、manifest、session metadata 或 `MarketStateSnapshot` contract 字段；
  字段不足先提交 CCR。

### M1-RP-022 Fake Broker Command Lifecycle Projection Gate

Related issue: `INN-47`

Purpose:

在 `INN-42` fake broker lifecycle guard 基础上，验证 fake adapter-local command request /
accepted / rejected lifecycle evidence 可以投影为 `ExecutionReport(source="broker")` 或 fail
closed，并继续保持 `OrderIntent`、`PositionState`、`TradeReview` 不接触 broker raw payload
或 native broker details。

Command:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

Target flow:

```text
approved RiskDecision + OrderIntent.ready/submitted
  -> fake adapter-local command evidence
  -> ExecutionReport(source="broker", raw_ref=adapter-local sanitized evidence)
  -> PositionState / TradeReview traceability
```

Required scenarios:

- fake command requested evidence fail-closes to rejected broker `ExecutionReport`.
- fake command accepted evidence maps to accepted report and must not open `PositionState`.
- fake command rejected evidence maps to rejected report and must keep sanitized rejection reason.
- evidence status / kind mismatch fails closed.
- rejected risk、draft order 或 cancelled intent 不得产生 filled report。
- raw payload、native order id、account id、DOM text、adapter dict 和 adapter state 不出现在
  contract-facing objects outside sanitized `raw_ref`.

Failure stages:

- `[order]`: `RiskDecision` or `OrderIntent` does not satisfy projection preconditions.
- `[execution]`: fake command evidence、status mapping、`ExecutionReport` validation、
  `raw_ref` or leak guard fails.
- `[position]`: command accepted / rejected / non-fill report opens a position.
- `[review]`: review traceability cannot resolve order / execution / position chain.

Forbidden:

- 不接 TV paper broker、Tradovate、live broker、external broker API、broker account、token、
  secret、broker permission 或真实订单。
- 不新增 native broker id、unknown native status、multi-fill ledger、replace / OCO / bracket
  lifecycle、account sync 或 reconciliation 字段；字段不足先提交 CCR。

### M1-RP-023 Eighth-Batch Focused Regression Readiness Gate

Related issue: `INN-48`

Purpose:

在 `INN-45` / `INN-46` / `INN-47` 均完成并 merge 后，提供一个本地、确定性、无外部依赖的
第八批 focused regression matrix，并给出下一阶段 go / no-go。该 gate 只收口 QA / replay /
regression readiness，不扩展 production flow 语义或 M1 contract。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Required coverage:

- `[data]`: `INN-46` recorded vendor payload normalization、columnar / alias payload、nested
  metadata、manifest containment、watermark、closed bar 和 recorded external matrix fail-closed。
- `[snapshot]`: recorded / vendor / local `CandleSeries` hydration、`MarketStructureEvent.raw_ref`、
  `MarketStateSnapshot` build warnings 和 snapshot-visible ref resolution。
- `[plan]`: `INN-45` offline LLM orchestration harness、`INN-40` envelope / taxonomy、
  `TradingPlanBuildResult.accepted` / `rejected` and rejected-plan no-flow guard。
- `[setup]` / `[risk]` / `[order]`: Unicorn / OTE `SetupDecision`、`TradeCandidate`、
  `RiskDecision`、`OrderIntent` 的既有 fail-closed 语义。
- `[execution]`: `INN-47` fake broker command lifecycle projection、`INN-42` non-fill /
  partial lifecycle、`raw_ref.context="broker_adapter"` 和 raw payload / native id / DOM leak guard。
- `[position]` / `[review]`: filled / partially filled broker report 才能 open / partial；
  non-fill、command accepted、command rejected broker report 不得打开 position，但必须保留
  `execution_report` traceability。
- observability: `ReplayAuditSummary` stage summaries and trace ids remain stable.

Latest local verification:

```text
2026-05-03 13:54 CST / 2026-05-03T05:54Z activation session:
python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q
186 passed, 1 warning
```

The accepted warning is the existing
`PytestConfigWarning: Unknown config option: asyncio_mode` local environment warning.

Acceptance assertions:

- The command must not require external LLM provider availability、live TradingView、MCP realtime、
  broker feed、external database、broker account、vendor account、token、secret、captcha、
  broker permission or real order access.
- `INN-45` output enters M1 only through structured planning validation; prompt text or
  free-form model text cannot become executable trading input.
- `INN-46` output enters M1 only as canonical `CandleSeries`; vendor raw bars cannot bypass
  `[data]` quality checks or `MarketStateSnapshot`.
- `INN-47` output enters M1 only as `ExecutionReport(source="broker")`; adapter-local broker models,
  native status、native IDs、account IDs、DOM text and raw payload stay behind sanitized `raw_ref`.
- Any contract field gap blocks on CCR; tests must not be made green by changing production
  trading semantics.

Go / no-go:

- Go: only to another fake / recorded / local evidence issue if this command passes and no CCR is open.
  The new issue must have separate user approval, issue, branch, owner, write scope, forbidden scope
  and activation guard.
- No-go: real external LLM calls、live / network data、TV paper broker、Tradovate、live broker、
  external API / feed、token / secret handling、vendor account、broker account permissions and
  real orders still require separate user approval, issue, branch and guard.

### M1-RP-024 Offline Provider Preflight / Redaction Gate

Related issue: `INN-50`

Purpose:

在 `INN-45` offline orchestration harness 基础上，验证 fake provider request preflight 和
redaction gate 保持 deterministic `[plan]` fail-closed，不调用 external LLM provider、不读取
token / secret，也不让 provider-only payload 进入 executable planning input。

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

Target flow:

```text
fake provider request
  -> offline provider preflight / redaction
  -> RecordedLLMNarrativePrompt + RecordedLLMNarrativeResponse[]
  -> ProfileNarrativeInput / MarketNarrative / TradingPlanBuildResult
  -> accepted TradingPlan or stable recorded_llm.* rejection taxonomy
```

Required scenarios:

- accepted fake provider request must use `network_access=False` and a valid
  `OFFLINE_LLM_REDACTION_SENTINEL`.
- expected response ids must match local response fixture order before plan validation runs.
- provider request prompt / response schema mismatch must fail closed at `[plan]`.
- forbidden provider-only fields, credentials and unredacted sentinel values must not echo in
  rejection reasons or contract-facing planning objects.
- rejected preflight must not produce `SetupDecision`, `TradeCandidate`, `RiskDecision`,
  `OrderIntent` or `ExecutionReport`.

Forbidden:

- 不调用 Anthropic、Gemini、OpenAI、MCP、知识库、provider SDK 或任何 external LLM API。
- 不要求 API key、token、secret、account、billing、prompt cache、retry、fallback 或网络。
- 不新增 `ProfileNarrativeInput`、`MarketNarrative` 或 `TradingPlan` contract 字段；字段不足先提交 CCR。

### M1-RP-025 Recorded Session Continuity / Snapshot Hydration Gate

Related issue: `INN-51`

Purpose:

在 `INN-46` recorded vendor normalization gate 基础上，验证 recorded multi-session payload、
session continuity、duplicate timestamp guard 和 snapshot hydration 能继续保持 `[data]` /
`[snapshot]` fail-closed。该 gate 只证明本地 recorded data readiness，不授权 live feed、
MCP realtime、broker feed、vendor API、外部数据库或 network download。

Command:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
```

Fixture source:

```text
tests/fixtures/replay_data/recorded_external_manifest.json
  -> m1-mnq-1m-multi-session-continuity-gate
```

Required scenarios:

- multi-session recorded dataset hydrates canonical `CandleSeries` with stable symbol,
  timeframe, source id, source tags and timezone-aware UTC candle timestamps.
- session continuity must match timeframe step; gaps and duplicate timestamps fail closed with
  `[data]`.
- data watermark must be no earlier than the latest closed candle and no later than `as_of`.
- local session dates must cross the configured session timezone boundary while UTC timestamps
  remain strictly increasing.
- `MarketStateSnapshot.recent_candles`, latest price and `MarketStructureEvent.raw_ref` must hydrate
  from the canonical `CandleSeries`.
- recorded raw bars must not bypass `CandleSeries` / `MarketStateSnapshot` into setup、risk、order、
  execution、position or review.

Forbidden:

- 不接 live TradingView、MCP realtime、broker feed、vendor API、外部数据库、network download、
  pagination backfill 或 credentials。
- 不新增 `CandleSeries`、manifest、session metadata 或 `MarketStateSnapshot` contract 字段；
  字段不足先提交 CCR。

### M1-RP-026 Fake Broker Idempotency / Out-of-Order Command Guard

Related issue: `INN-52`

Purpose:

在 `INN-47` fake broker command lifecycle gate 基础上，验证 fake adapter-local duplicate fill /
partial evidence 和 out-of-order terminal command evidence 不会重复投影 broker report、重复打开
position，或让 late fill 覆盖 terminal cancel / reject / expire。

Command:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

Target flow:

```text
approved RiskDecision + OrderIntent.ready/submitted
  -> fake adapter-local duplicate / out-of-order evidence
  -> one ExecutionReport(source="broker") or fail-closed terminal report
  -> idempotent PositionState / TradeReview traceability
```

Required scenarios:

- duplicate filled broker evidence must project one filled `ExecutionReport` and one open
  `PositionState` lifecycle ref.
- duplicate partially filled evidence must project one partial report and one partial position
  lifecycle ref.
- out-of-order cancelled / rejected / expired terminal evidence must prevent late fill projection,
  carry the terminal evidence `raw_ref`, and keep position closed / cancelled / invalidated.
- raw payload、native broker id、account id、DOM text 和 adapter state must not leak into
  `OrderIntent`、`ExecutionReport` outside `raw_ref`、`PositionState` or `TradeReview`.
- rejected risk、draft order、cancelled intent and non-projectable order statuses must not produce
  filled broker reports.

Forbidden:

- 不接 TV paper broker、Tradovate、live broker、external broker API、broker account、token、
  secret、broker permission 或真实订单。
- 不新增 native broker id、unknown native status、multi-fill ledger、replace / OCO / bracket
  lifecycle、account sync 或 reconciliation 字段；字段不足先提交 CCR。

### M1-RP-027 Ninth-Batch Focused Regression Readiness Gate

Related issue: `INN-53`

Purpose:

在 `INN-50` / `INN-51` / `INN-52` 均完成并 merge 后，提供一个本地、确定性、无外部依赖的
第九批 focused regression matrix，并给出下一阶段 go / no-go。该 gate 只收口 QA / replay /
regression readiness，不扩展 production flow 语义或 M1 contract。

Activation guard:

- `INN-50` / `INN-51` / `INN-52` must be complete and in review / merged.
- `Main Session Codex` must confirm branch、write scope、forbidden scope、open CCR and latest
  main commit before activation.
- Any contract field gap blocks on CCR; QA matrix must not work around contract insufficiency.

Command:

```bash
python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

Required coverage:

- `[data]`: `INN-51` recorded session continuity、duplicate timestamp guard、multi-session
  manifest、watermark、closed bar and recorded vendor matrix fail-closed.
- `[snapshot]`: recorded / vendor / local `CandleSeries` hydration、recent candles、latest price、
  `MarketStructureEvent.raw_ref`、`MarketStateSnapshot` build warnings and snapshot-visible ref resolution.
- `[plan]`: `INN-50` offline provider preflight / redaction、`INN-45` orchestration、`INN-40`
  envelope / taxonomy、`TradingPlanBuildResult.accepted` / `rejected` and rejected-plan no-flow guard.
- `[setup]` / `[risk]` / `[order]`: Unicorn / OTE `SetupDecision`、`TradeCandidate`、
  `RiskDecision`、`OrderIntent` existing fail-closed semantics.
- `[execution]`: `INN-52` duplicate / out-of-order broker evidence guard、`INN-47` fake command
  lifecycle projection、`INN-42` non-fill / partial lifecycle、`raw_ref.context="broker_adapter"`
  and raw payload / native id / DOM leak guard.
- `[position]` / `[review]`: filled / partially filled broker report can open / partial exactly
  once; non-fill、terminal cancel / reject / expire and duplicate evidence must not duplicate or
  incorrectly open position, while preserving `execution_report` traceability.
- observability: `ReplayAuditSummary` stage summaries and trace ids remain stable.

Latest local verification:

```text
2026-05-03 15:13 CST / 2026-05-03T07:13Z activation session:
python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance -q
204 passed, 1 warning
```

The accepted warning is the existing
`PytestConfigWarning: Unknown config option: asyncio_mode` local environment warning.

Acceptance assertions:

- The command must not require external LLM provider availability、live TradingView、MCP realtime、
  broker feed、external database、broker account、vendor account、token、secret、captcha、
  broker permission or real order access.
- `INN-50` output enters M1 only through structured provider preflight and planning validation;
  prompt text, provider metadata or unredacted provider fields cannot become executable trading input.
- `INN-51` output enters M1 only as canonical `CandleSeries`; recorded raw bars cannot bypass
  `[data]` quality checks or `MarketStateSnapshot`.
- `INN-52` output enters M1 only as `ExecutionReport(source="broker")`; duplicate and terminal
  evidence must remain idempotent and adapter-local broker details stay behind sanitized `raw_ref`.
- Any contract field gap blocks on CCR; tests must not be made green by changing production
  trading semantics.

Go / no-go:

- Go: only to another fake / recorded / local evidence issue if this command passes and no CCR is open.
  The new issue must have separate user approval, issue, branch, owner, write scope, forbidden scope
  and activation guard.
- No-go: real external LLM calls、live / network data、TV paper broker、Tradovate、live broker、
  external API / feed、token / secret handling、vendor account、broker account permissions and
  real orders still require separate user approval, issue, branch and guard.

### M1-RP-028 User NQ Real Historical Slice Gate

Related issue: `INN-55`

Purpose:

把用户提供的 `NQ 06-26` 1m 真实历史数据以 small slice 形式纳入 M1 local replay
acceptance。该 gate 只证明 versioned local fixture 可以 hydrate 为 canonical `CandleSeries`；
不代表 live feed、broker feed、外部 API、paper broker 或真实订单接入。

Command:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_source.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

Fixture:

```text
tests/fixtures/replay_data/local_historical_manifest.json
  dataset_id: m1-user-nq-06-26-1m-realdata-slice
  -> tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv
```

Data policy:

- Raw source SHA256:
  `3a3c83102c8923eac0c3939fc69b33099d166b1a35bb103213abc6fd8018700d`.
- Canonical timestamp policy:
  `America/New_York` wall-clock bar close/end label -> minus one minute -> UTC open
  `ts_utc`.
- Slice window:
  `2026-03-20T13:30:00+00:00` through `2026-03-20T13:49:00+00:00`.
- `data_watermark` equals the latest closed candle timestamp:
  `2026-03-20T13:49:00+00:00`.
- The slice must be strictly 1m continuous; if a future real-data fixture crosses a gap, it
  must fail or be represented explicitly, not silently filled.

Required assertions:

- `symbol="NQ 06-26"` and `timeframe="1m"` hydrate into canonical `CandleSeries`.
- `session.name="CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL"` and
  `session.timezone="America/New_York"` hydrate from manifest metadata.
- All candles carry
  `source="local_historical:m1-local-historical-candles-v1:m1-user-nq-06-26-1m-realdata-slice"`.
- First / last OHLCV values and closed-bar flags match the committed slice.
- No production trading flow, detector, risk, order, position or review semantics are changed.

### M1-RP-029 Tenth-Batch Bar-Driven Replay Readiness Gate

Related issue: `INN-61`

Purpose:

在 `INN-58` local historical bar stream、`INN-59` `M1BarDrivenRunner` 和 `INN-60`
snapshot / detector boundary review 完成后，收口第十批本地、确定性、bar-driven replay
acceptance。该 gate 验证版本化 local historical closed bars 可以逐根进入 runner，并继续复用
existing snapshot / plan / setup / risk / order / execution / position / review / audit 链路。

Activation guard:

- `INN-57` governance ledger merged as `main@fb9782c`.
- `INN-58` local historical bar stream merged as `main@299fb04`.
- `INN-59` `M1BarDrivenRunner` merged as `main@6c15ce0`.
- `INN-60` read-only snapshot / detector boundary review complete, no CCR.
- `Main Session Codex` rechecked current working tree, forbidden scope and open CCR state before
  moving `INN-61` to `todo`.

Focused command:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_replay_observability_gate.py
```

Target flow:

```text
LocalHistoricalBarStream
  -> closed Candle stream
  -> M1BarDrivenRunner
  -> injected contract-visible MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision / TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> deterministic paper-sim ExecutionReport
  -> PositionState
  -> TradeReview
  -> ReplayAuditSummary
```

Required coverage:

- `[data]`: local historical manifest、closed-bar policy、strict timestamp ordering、duplicate
  guard、watermark and source traceability.
- `[snapshot]`: provider `None` / exception / contract mismatch, snapshot symbol / timeframe
  guard and `build_warnings` fail-closed.
- `[plan]`: missing plan and plan / snapshot symbol mismatch fail before setup.
- `[setup]`: `SetupDecision.not_applicable` or missing `TradeCandidate` stops before risk / order.
- `[risk]`: `RiskDecision.rejected` keeps order / execution / position fail-closed and traceable.
- `[order]`: non-ready `OrderIntent` cannot produce filled execution or open position.
- `[execution]`: deterministic paper-sim is the only allowed execution path in this runner gate;
  executor errors or non-fill statuses localize to `[execution]`.
- `[position]`: `PositionState` lifecycle builder errors or non-open / non-partial / non-closed
  states localize to `[position]`.
- `[review]`: `TradeReview` skeleton builder errors or broken traceability localize to `[review]`.
- `observability`: `ReplayAuditSummary` remains stable and artifact-friendly.

Runner / audit localization rule:

`M1BarDrivenCandleResult.failure_stage` and `skip_reason` are the authoritative fail-closed
localization fields for runner orchestration. `ReplayAuditSummary` remains an observability
summary based on object presence and each object's own `subject_status`; it does not infer all
runner contract failures. Therefore a runner failure can have a captured summary stage, for
example a snapshot object whose summary status is `pass` while `failure_stage="snapshot"` because
the runner detected a symbol mismatch. Conversely a rejected risk path can have
`summary.stage("risk").status="pass"` and `subject_status="rejected"` because the rejection object
was correctly captured. Tests must assert both surfaces when ambiguity is possible.

Forbidden:

- 不接 live feed、MCP realtime、broker feed、TV paper broker、Tradovate、external API、
  external database、external LLM、credentials、broker account、trading permission 或真实订单。
- 不修改 production trading semantics、domain naming 或 cross-context contract 字段来让测试通过。
- 不从 raw local bars 直接生成 order；必须经过 `MarketStateSnapshot`、`TradingPlan`、
  `SetupDecision`、`RiskDecision` 和 `OrderIntent`。
- 不把 fake / recorded / local deterministic evidence 写成 live capability。

Go / no-go:

- Go: 若 focused command 通过且无 open CCR，第十批 bar-driven replay 可作为下一阶段
  offline / deterministic readiness baseline。
- No-go: 任何 live market data、broker、external API、token、secret、account permission 或
  real order 工作仍需要单独 issue、明确 user approval、activation guard 和 contract review。

### M1-RP-030 Offline HTF / Multi-Timeframe Fixture Aggregation Policy Gate

Related issue: `INN-64`

Purpose:

在第十批 `M1BarDrivenRunner` baseline 之上，先把 offline HTF /
multi-timeframe fixture policy 明确为 data gate，而不是 trading semantics。该 gate 只证明
本地、确定性、source-traceable M1 closed bars 在完整 bucket 上可以生成 M5 / M15 / H1
`Candle` evidence，并可以通过现有 `MarketStateSnapshot.recent_candles` /
`timeframe_states` contract 被消费。它不声明 H4 / D1、HTF bias、narrative、DOL 或
H1/H4 orderflow 已经可交易。

Command:

```bash
python -m pytest tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py
```

Fixture source:

```text
tests/fixtures/m1_htf_replay.py
  source_id: m1-offline-htf-fixtures-v1
  dataset_id: m1-offline-mnq-1m-htf-aggregation-policy-gate
```

Fixture policy:

- M5 / M15 / H1 bars are generated by deterministic aggregation from a fully closed, strictly
  continuous synthetic M1 fixture window. Each generated HTF candle keeps `raw` traceability to the
  input `CandleSeries.id`, source id, target timeframe, required M1 count and bucket end.
- H4 / D1 remain explicit no-go for deterministic M1 aggregation until a separate session /
  calendar policy is accepted or a versioned recorded HTF fixture is introduced.
- The existing `m1-user-nq-06-26-1m-realdata-slice` remains a 20-row local real-data slice. It may
  support M5 and limited M15 evidence, but it is not enough to prove H1 closed buckets and must not
  be relabeled as full HTF readiness.
- No full raw user CSV or full canonical CSV is committed for this gate.

Required assertions:

- M1 -> M5 / M15 / H1 aggregation only succeeds when every target bucket has the exact required
  closed M1 count and the bucket end is no later than `as_of`.
- Mixed symbol、mixed timeframe、duplicate timestamp、out-of-order timestamp、1m gap、partial target
  bucket、open candle、mixed source tag and future leakage all fail closed with `[data]`.
- `build_market_state_snapshot` can hydrate existing `recent_candles` and `timeframe_states` for
  M1 / M5 / M15 / H1 without adding contract fields.
- H4 / D1 are absent from generated `recent_candles` and raise a `[data]` no-go failure if requested.

Forbidden:

- 不接 live feed、MCP realtime、broker feed、TradingView paper broker、Tradovate、external API、
  external database、external LLM、credentials、broker account、trading permission 或真实订单。
- 不修改 setup、detector、risk、order、execution、position、review 或 runner semantics。
- 不新增 `CandleSeries`、`MarketStateSnapshot`、`TimeframeState`、`TradingPlan` 或 runner result
  contract 字段；字段不足先提交 CCR。

### M1-RP-031 Eleventh-Batch HTF Bar-Driven Regression Readiness Gate

Related issue: `INN-67`

Purpose:

在 `INN-64` offline HTF fixture policy、`INN-65` snapshot / plan wiring review 和
`INN-66` runner fail-closed gates 完成后，提供第十一批最终 regression readiness gate。
该 gate 只证明 offline / deterministic M1 closed-bar replay 可以把 M5 / M15 / H1 fixture
evidence 带入 `M1BarDrivenRunner` 的 snapshot / plan / setup / risk / order / execution /
position / review / observability 链路。它不是 production implementation issue，也不声明 true
HTF bias、H4 / D1、live feed、broker 或外部 LLM readiness。

Focused command:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/unit/replay/test_bar_driven_runner.py tests/unit/planning/test_builder.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/trade_manager/test_paper_sim_execution.py tests/unit/trade_manager/test_lifecycle.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py tests/acceptance/test_m1_replay_observability_gate.py
```

Target flow:

```text
local / recorded M1 closed bars
  -> explicit offline HTF fixture policy gate
  -> MarketStateSnapshot.recent_candles / timeframe_states hydration
  -> structured TradingPlan provider with profile / narrative evidence
  -> M1BarDrivenRunner required_snapshot_timeframes
  -> SetupDecision / TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> deterministic paper-sim ExecutionReport
  -> PositionState
  -> TradeReview
  -> ReplayAuditSummary
```

Required coverage:

- `[data]`: local historical closed-bar stream and offline HTF M5 / M15 / H1 aggregation policy;
  H4 / D1 remain no-go without accepted calendar policy or versioned recorded HTF fixture.
- `[snapshot]`: required M1 / M5 / M15 / H1 `recent_candles` and `timeframe_states`; missing,
  stale, open, future-leaking, duplicate, unsorted, wrong-symbol or wrong-timeframe candles fail
  closed before plan provider.
- `[plan]`: structured `ProfileNarrativeInput` / `MarketNarrative` can produce a
  `TradingPlan` with `narrative_id` and snapshot-visible DOL; empty directions,
  `no_trade_conditions`, missing / unresolved / non-confirmed / wrong-family DOL fail closed
  before setup.
- `[setup]` / `[risk]` / `[order]`: existing Unicorn / OTE flow tests remain the contract source
  for setup confirmation, candidate generation, risk approval / rejection and order readiness.
- `[execution]`: deterministic paper-sim remains the only execution path in this gate; non-fill or
  executor error localizes to `[execution]`.
- `[position]` / `[review]`: execution-driven lifecycle and review traceability remain covered by
  runner and trade manager tests.
- `observability`: `ReplayAuditSummary` stays artifact-friendly and must not replace
  `M1BarDrivenCandleResult.failure_stage` / `skip_reason` as the authoritative runner
  localization surface.

Readiness matrix distinction:

- M1-only orchestration readiness: Go when the focused command passes locally, no open CCR exists,
  and all failure stages are localized through public contract objects.
- Offline HTF fixture readiness: Go only for M5 / M15 / H1 deterministic aggregation from complete,
  continuous, closed local M1 buckets.
- True HTF context readiness: No-go for H4 / D1, true HTF bias, HTF narrative, DOL, H1 / H4
  orderflow, session / calendar policy and live data until separate contract / fixture work is
  accepted.

Forbidden:

- 不接 live feed、MCP realtime、broker feed、TradingView paper broker、Tradovate、external API、
  external database、external LLM、credentials、broker account、trading permission 或真实订单。
- 不把 synthetic HTF fixture、small local real-data slice 或 recorded payload relabel 成 true HTF
  market context、live feed 或 full backtest readiness。
- 不修改 detector、snapshot、setup、risk、order、execution、position、review 或 runner production
  semantics 来让 readiness command 通过。
- 不新增 cross-context contract 字段；字段不足必须提交 Contract Change Request。

### M1-RP-032 Unicorn / OTE Entry Setup Smoke Acceptance Gate

Related issue: `INN-72`

Purpose:

在 `INN-70` smoke CLI implementation 和 `INN-71` snapshot / fixture boundary Go 之后，验证
Unicorn 与 OTE 两条本地离线 entry setup smoke command 能输出 machine-readable summary，
并真实跑到 deterministic paper-sim execution、`PositionState` 和 `TradeReview`。

Focused commands:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py
```

如果当前 environment 已经 editable install 本 repo，也可以直接运行：

```bash
python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

Target flow:

```text
repo-local closed M1 fixture
  -> M1BarDrivenRunner
  -> public MarketStateSnapshot provider
  -> public TradingPlan provider
  -> SetupDecision / TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> deterministic paper-sim ExecutionReport
  -> PositionState
  -> TradeReview
  -> EntrySetupSmokeSummary JSON
```

Required summary fields:

- `setup`
- `scenario_id`
- `failure_stage`
- `skip_reason`
- `setup_decision_status`
- `candidate_id`
- `risk_status`
- `order_status`
- `execution_status`
- `position_status`
- `review_id`
- `audit_stage_statuses`

Required happy-path evidence:

- Unicorn and OTE each emit exactly one JSON object on stdout.
- `failure_stage` and `skip_reason` are `null`.
- `setup_decision_status="confirmed"` and `candidate_id` is present.
- `risk_status="approved"` and `order_status="ready"`.
- `execution_status="filled"` from deterministic paper-sim, not a broker or live adapter.
- `position_status="open"` under the current lifecycle contract.
- `review_id` is present, proving the chain reached `TradeReview`.
- `audit_stage_statuses` contains data / snapshot / plan / setup / risk / order / execution /
  position / review, and all statuses are `pass`.

Fixture / boundary requirements:

- Unicorn smoke must continue to consume snapshot-visible refs from public
  `MarketStateSnapshot` / `TradingPlan` providers and public replay fixtures.
- OTE smoke must continue to consume contract-facing PDA / LIQUIDITY / KEY_LEVEL evidence plus
  the existing `STRUCTURE:mss|bos` requirement. This is current contract semantics, not a CCR.
- No detector private model, legacy `pda_engine` private state, live feed, broker feed or raw
  adapter payload may be read to make the summary pass.

Failure stages:

- `data`: fixture candle source, closedness, order, symbol / timeframe or local path failed.
- `snapshot`: `MarketStateSnapshot` hydration, refs, recent candles, timeframe states or build
  warnings failed.
- `plan`: `TradingPlan` direction, allow-list, DOL, no-trade condition or session input failed.
- `setup`: Unicorn / OTE `SetupDecision` failed before candidate / risk.
- `risk`: `RiskDecision` rejected or missing.
- `order`: `OrderIntent` missing / not ready after approved risk.
- `execution`: deterministic paper-sim non-fill / expired / errored.
- `position`: position lifecycle failed to consume filled execution.
- `review`: `TradeReview` skeleton traceability failed.

Forbidden:

- 不接 live feed、Databento、broker、external API、external LLM、credentials、account、
  trading permission 或真实订单。
- 不修改 detector、snapshot、setup、risk、order、execution、position、review 或 runner semantics
  来让 smoke pass。
- 不伪造 success：若 fixture 导致 execution expired 或 fail-closed，必须保留真实
  `failure_stage` / `skip_reason`。
- 不新增 cross-context contract 字段；字段不足先提交 Contract Change Request。

### M1-RP-033 Real Historical Setup Validation Acceptance Gate

Related issues: `INN-77`, `INN-79`, `INN-80`, `INN-81`, `INN-82`

Purpose:

在 `INN-79` detector-backed `MarketStateSnapshot` default、`INN-80` public
`DeterministicTradingPlanProvider` 和 `INN-81` explicit `--plan-source structured` 合入后，收口
真实历史 M1 K 线最小验证链：

```text
local_historical closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> none / structured TradingPlan source
  -> M1BarDrivenRunner
  -> fail-closed stage summary
```

该 gate 证明 sanitized real-data slice 可以进入 detector-backed snapshot hydration；它仍不证明
真实 K 线已经可以生成 executable setup、realtime feed、Databento、broker 或生产交易 readiness。

Focused commands:

```bash
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Manual CLI probes:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source none --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id missing-realdata-slice --compact
```

All real-data probes are expected to exit `1`; the JSON summary is the acceptance surface.
Default real-data no longer fails at `[snapshot]`: it hydrates a detector-backed snapshot and then
fails at `[plan]` because no `TradingPlan` source is wired. The structured plan probe also fails at
`[setup]`: the public provider accepts snapshot-visible BSL / SSL DOL evidence, but setup validation
rejects `MarketStateSnapshot.structure_map.current_direction is not directional`.

Required evidence:

- Existing repo-local Unicorn / OTE fixture smoke still reaches `TradeReview` with
  `failure_stage=null`, `replay_source_kind="fixture"`, `snapshot_source="fixture"` and
  `plan_source="fixture"`.
- Repo-local Unicorn / OTE fixture smoke with `--plan-source structured` still reaches review and
  exposes `plan_provider="ict_trader.planning.DeterministicTradingPlanProvider"`,
  `plan_build_status="accepted"` and empty `plan_rejection_reasons`.
- Real-data source metadata is surfaced: `replay_source_kind="local_historical"`,
  `replay_provider="ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"`,
  `replay_source_id="m1-local-historical-candles-v1"`, versioned manifest path, dataset id and
  sanitized slice path.
- Default real-data setup validation uses `snapshot_source="detector"`,
  `snapshot_provider="ict_trader.market_state.build_detector_backed_snapshot"`,
  `plan_source="none"` and fails at `failure_stage="plan"` with
  `skip_reason="[plan] TradingPlan is required"`.
- Real-data plus `--plan-source structured` uses the same detector snapshot and public plan
  provider, exposes `plan_build_status="accepted"` and empty `plan_rejection_reasons`, then fails at
  `failure_stage="setup"` with
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- The structured real-data probe must leave `candidate_id`, `risk_status`, `order_status`,
  `execution_status`, `position_status` and `review_id` empty; no downstream object is produced.
- Explicit `--snapshot-source none` fails at `[snapshot]`; missing dataset id fails at `[data]`.
- `[setup]` negative coverage is now expressed both through the real-data structured CLI probe and
  through the public `M1BarDrivenRunner` contract with a fixture plan allowlist mismatch.
- `audit_stage_subject_statuses["data"]="local_historical"` distinguishes the local historical
  replay provider from repo-local fixture smoke and from realtime feed.
- `audit_stage_statuses["setup"]="pass"` in the structured real-data probe is object capture, not
  business success; business boundary is `failure_stage="setup"`, `[setup]` `skip_reason`,
  `audit_stage_subject_statuses["setup"]="not_applicable"` and missing downstream objects.

Boundary requirements:

- User-provided historical input profile remains distinct from the repo sanitized fixture slice:
  repo stores only `tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv`
  plus manifest metadata, not the full raw user file.
- `local_historical` is a local replay provider, not realtime feed, Databento, TradingView realtime,
  broker feed or backtest engine.
- `snapshot_source="detector"` is now the default for `local_historical`; `snapshot_source="none"`
  remains an explicit snapshot-negative probe; `snapshot_source="fixture"` is explicit fixture/manual
  snapshot evidence only.
- `plan_source="none"` remains the default for `local_historical`; `plan_source="structured"` is a
  deterministic public provider path that may accept only snapshot-visible DOL evidence; it must not
  invent narrative evidence from raw candles.
- Detector-backed snapshot currently proves closed-candle BSL / SSL DOL evidence hydration and
  structured plan acceptance. It still does not prove sufficient directional structure for executable
  setup validation.

Forbidden:

- 不把 local historical candle ingestion 或 detector snapshot hydration 写成 realtime production
  setup generation。
- 不接 live feed、Databento、broker、external API、external LLM、credentials、account、
  trading permission 或真实订单。
- 不修改 `M1BarDrivenRunner`、`MarketStateSnapshot`、`TradingPlan`、`SetupDecision` 或 shared
  result contract 来让 real-data gate pass。
- 不用 fixture/manual snapshot、manual plan 或 structured provider fallback 冒充真实
  detector-backed setup readiness。

### M1-RP-034 Real Historical Evidence To Setup-Stage Validation Gate

Related issues: `INN-83`, `INN-84`, `INN-85`, `INN-86`, `INN-87`

Purpose:

第十五批的 acceptance 目标是在 `M1-RP-033` 基础上，验证真实 closed candles 产生的
snapshot-visible DOL evidence 能被 public structured plan provider 接受，并继续推进到
setup-stage validation。当前真实边界是 setup-stage fail-closed；不能用 hard-coded DOL 或
fixture/manual path 伪造 positive。

Target chain:

```text
local_historical closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible liquidity / key-level / DOL evidence
  -> structured TradingPlan source
  -> entry_setup_smoke setup-stage summary or specific fail-closed reason
```

Target smoke probes after `INN-84` / `INN-85` / `INN-86`:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

Required evidence after `INN-87`:

- Existing repo-local Unicorn / OTE fixture smoke still reaches `TradeReview`.
- Fixture + structured plan provider still reaches review with accepted plan metadata.
- Local historical default `plan_source="none"` remains fail-closed at `[plan]`.
- Local historical + detector snapshot + structured plan reaches `[setup]` for Unicorn and OTE with
  `plan_build_status="accepted"` and empty `plan_rejection_reasons`.
- The current business boundary is `failure_stage="setup"` and
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- `audit_stage_statuses["setup"]="pass"` only means object capture; it does not mean setup business
  success.
- `audit_stage_subject_statuses["setup"]="not_applicable"` plus null `candidate_id`,
  `risk_status`, `order_status`, `execution_status`, `position_status` and `review_id` proves no
  downstream trade object is produced.
- Negative cases cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`.
- Summary metadata distinguishes `local_historical`, detector snapshot, structured plan, fixture /
  manual source, and realtime / live / broker no-go.

Boundary requirements:

- `INN-84` evidence refs must use existing public `MarketStructureEvent`, `MarketStateSnapshot` and
  `EntityRef` semantics unless a CCR is accepted first.
- `INN-85` must only consume structured profile / narrative input and snapshot-visible DOL; raw
  candles alone remain insufficient for executable `TradingPlan`.
- `INN-86` must not implement detector or plan provider behavior; it only wires reviewed providers
  into the existing smoke path.
- `INN-87` must not modify production semantics to make acceptance pass.

Forbidden:

- 不把 local historical validation 写成 realtime feed、Databento、full backtest、broker 或
  production readiness。
- 不接 external API / LLM、credentials、account permission、trading permission 或真实订单。
- 不读取或提交 full raw user CSV。
- 不硬编码 DOL，不把 fixture/manual snapshot、manual plan 或 fallback provider 冒充真实
  detector-backed setup readiness。

### M1-RP-035 Real Historical Direction And Setup Evidence To Review Gate

Related issues: `INN-88`, `INN-89`, `INN-90`, `INN-91`, `INN-92`, `INN-94`, `INN-95`,
`INN-96`, `INN-98`

Purpose:

第十六批的 acceptance 目标是在 `M1-RP-034` 当前边界基础上，验证真实 closed candles 产生的
public directional structure 是否能进入 `MarketStateSnapshot.structure_map.current_direction`。
第十七批在该边界上继续验证 explicit setup evidence datasets 是否能经 detector-backed
snapshot + structured plan 推进到 `TradeReview`，同时保留默认 20-row dataset 和旧 bearish MSS
slice 的 negative boundary。

Current starting boundary:

```text
local_historical sanitized NQ 06-26 1m real-data slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible BSL / SSL DOL evidence
  -> structured TradingPlan accepted
  -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

Target chain:

```text
local_historical closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL evidence
  -> snapshot-visible directional structure evidence
  -> structured TradingPlan accepted
  -> Unicorn / OTE setup flow
  -> candidate / risk / order / execution / position / review or specific fail-closed reason
```

Default old-slice smoke probes after `INN-89` / `INN-90` review and `INN-91` activation:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

Directional dataset smoke probes:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
```

Setup evidence dataset smoke probes after `INN-94` / `INN-95` / `INN-96`:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
```

`INN-89` introduced the explicit sanitized directional candidate dataset
`m1-user-nq-06-26-1m-realdata-bearish-mss-slice` at
`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv`.
It remains an opt-in dataset id; the default 20-row dataset is not silently replaced.

`INN-94` introduced two opt-in sanitized setup evidence datasets from the same user-provided raw
`NQ_06-26_1M.csv`. The raw `Timestamp` is treated as `America/New_York` close label, so repo
fixture `ts_utc` stores close label minus one minute, converted to UTC open time.

- `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice` stores 21 closed candles at
  `2026-03-20T01:05:00Z` -> `2026-03-20T01:25:00Z`
  (`2026-03-19 21:06:00 EDT` -> `21:26:00 EDT` close labels). It reaches `TradeReview` for
  Unicorn with bearish `current_direction`, confirmed bearish `fvg`, `order_block`, `mss`,
  `displacement`, prior bullish `liquidity_sweep`, and bearish `ssl` DOL.
- `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice` stores 31 closed candles at
  `2026-03-20T01:38:00Z` -> `2026-03-20T02:08:00Z`
  (`2026-03-19 21:39:00 EDT` -> `22:09:00 EDT` close labels). It reaches `TradeReview` for
  OTE with bearish `current_direction`, confirmed bearish `ote_zone`, overlapping bearish `fvg`,
  confirmed bearish `mss`, and bearish `ssl` DOL.

Focused closure regression after `INN-98`:

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Required evidence after `INN-98`:

- Existing repo-local Unicorn / OTE fixture smoke still reaches `TradeReview`.
- The fifteenth-batch 20-row real-data dataset known boundary remains explainable unless
  Main Session Codex explicitly accepts a default dataset change. Current default remains
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- Any new directional candidate dataset is versioned in the local historical manifest and remains a
  sanitized small slice, not a full raw user CSV.
- The explicit bearish MSS dataset reaches detector-backed snapshot and accepted structured plan,
  then fails closed at setup-specific evidence gaps:
  Unicorn lacks `confirmed bullish/bearish fvg` and `confirmed prior liquidity_sweep`; OTE lacks
  `confirmed ote_zone` and `confirmed fvg or order_block overlapping ote_zone`.
- The explicit setup evidence datasets reach `candidate / risk / order / execution / position /
  review` using detector-backed snapshot plus structured plan; they are not default data and do not
  change the documented negative boundary for the older directional MSS slice.
- `current_direction` evidence, if present, is traceable to closed candles and public detector /
  snapshot evidence such as directional MSS / BOS / continuation / shift refs. It must not be
  inferred from plan direction, setup expectations, fixture id or test name.
- `structured` plan acceptance remains based on snapshot-visible DOL evidence and does not imply
  setup business success.
- Setup-stage object capture is distinguished from executable setup outcome; `failure_stage`,
  `skip_reason`, `audit_stage_subject_statuses` and downstream object presence are authoritative.
- Negative cases cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`. If the chain reaches
  candidate / risk / order / execution / position / review, missing / rejected downstream stages
  must receive corresponding focused assertions.
- Summary metadata continues to identify `local_historical`, detector snapshot, structured plan,
  fixture / manual sources and realtime / live / broker no-go.

Boundary requirements:

- `INN-89` may profile the original user file read-only, but the repo may only store sanitized
  minimal slices and manifest metadata.
- `INN-90` must stay inside existing public `MarketStructureEvent`, `MarketStateSnapshot`,
  `StructureMap.current_direction` and `EntityRef` semantics unless a CCR is accepted first.
- `INN-91` must not implement detector or plan provider behavior; it only wires reviewed data /
  snapshot capabilities into the existing smoke path and reports the farthest reached stage.
- `INN-92` must not modify production semantics to make acceptance pass.
- `INN-94` must only provide sanitized setup evidence slices / manifest / focused acceptance and
  must not modify detector, snapshot, setup, planning, risk, order, position or broker semantics.
- `INN-95` must only expose detector / snapshot public evidence path and must not implement setup
  evaluator, plan provider, runner, risk / order / position or hard-coded fixture outcomes.
- `INN-96` must consume only public `MarketStateSnapshot` evidence plus `TradingPlan`; it must not
  read detector private state, infer setup from raw candles / fixture id / test name, or bypass
  `RiskDecision`.
- `INN-98` only closes QA acceptance / runbook / regression. It must not change production
  semantics, contract, or dataset default selection.

Forbidden:

- 不把 local historical validation 写成 realtime feed、Databento、full backtest、broker 或
  production readiness。
- 不接 external API / LLM、credentials、account permission、trading permission 或真实订单。
- 不读取、移动、改写或提交 full raw user CSV。
- 不硬编码 direction、DOL、MSS / BOS、setup allow-list、risk decision、order intent 或 downstream
  lifecycle。
- 不用 explicit setup evidence datasets 静默替换 default 20-row dataset。
- 不把 fixture/manual snapshot、manual plan、plan direction 或 fallback provider 冒充真实
  detector-backed directional setup readiness。

### M1-RP-036 Closed-Bar Source Envelope / Pseudo-Live Equivalence / Multisymbol Boundary Gate

Related issues: `INN-102`, `INN-103`, `INN-104`, `INN-105`, `INN-106`, `INN-107`

Purpose:

第十九批的 acceptance 目标是在第十八批多品种 closed-bar / pseudo-live baseline 上，收口
data-facing closed-bar envelope、runner-facing pseudo-live equivalence、Structure / Planning
consumer boundary、NQ / ES / YM non-regression 和 `CCR-0004` no-go metadata。该 gate 不接
realtime feed、recorded-live network capture、Databento、broker、credentials 或真实订单。

Target chain:

```text
local_historical / recorded local closed CandleSeries
  -> ClosedBarSourceStream / ClosedBarSourceStep
  -> M1ClosedBarInput subset
  -> M1BarDrivenRunner.run_pseudo_live()
  -> MarketStateSnapshot provider
  -> structured TradingPlan provider
  -> setup / risk / order / execution / position / review
```

Focused closure command:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_recorded_external_source.py tests/unit/replay/test_bar_driven_runner.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/unit/planning tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py tests/acceptance/test_m1_replay_observability_gate.py -q
```

`INN-107` verification on 2026-05-04 22:10 CST /
2026-05-04T22:10:28+08:00: this command passed with `168 passed, 1 warning`。保留的
warning 是既有 `PytestConfigWarning: Unknown config option: asyncio_mode`。

Required evidence:

- `ClosedBarSourceStep` / `ClosedBarSourceStream` is the data-facing envelope. It carries
  `sequence`, `candle`, `source_id`, `source_path`, `dataset_id`, `series_id`,
  `series_source_id`, `data_watermark` and `as_of`。`M1ClosedBarInput` consumes only the
  runner-facing subset: `sequence`, `candle`, `data_watermark`, `as_of`。
- Closed-bar sources fail closed at `[data]` for open bars by default, conflicting duplicates,
  non-monotonic sequence, stale / future watermark, `as_of` before bar close and unknown session
  gaps without an accepted session calendar.
- Exact duplicate skip is explicit source policy; conflicting duplicates still fail closed.
- `M1BarDrivenRunner.run_pseudo_live()` accepts only closed bars into history. Forming bars,
  duplicate bars and malformed step metadata do not advance history.
- Snapshot watermark and snapshot `as_of` must match the current closed-bar boundary. Lookahead
  snapshots fail before `TradingPlan` is requested.
- NQ explicit Unicorn / OTE setup evidence datasets have pseudo-live final-boundary equivalence with
  direct batch `process_candle()`, ignoring object ids / generated non-business ids only.
- Structure keeps `require_contiguous_timestamps=True` by default. A gap can only be consumed after
  the data/session boundary explicitly accepts it; if continuity is relaxed, an explicit
  `tick_size` is required and Structure still does not infer point value, mini / micro equivalence
  or session calendar from symbol / timestamps.
- Planning only builds plans from structured `ProfileNarrativeInput` / `MarketNarrative`,
  snapshot-visible DOL evidence, caller-injected session and explicit allowed setup / direction.
  It does not infer executable `TradingPlan` from raw candles, dataset id, fixture id, instrument
  name or Structure private state.
- NQ explicit setup evidence datasets may reach `candidate / risk / order / execution / position /
  review` through detector-backed snapshot plus structured plan. This remains offline local
  historical closed-bar replay evidence, not production readiness.
- ES / YM explicit smoke datasets may reach `data/snapshot/plan` and must stop at
  `[setup] MarketStateSnapshot.structure_map.current_direction is not directional` until separate
  setup evidence exists. ES / YM smoke is not setup / review readiness.
- `CCR-0004` remains `Proposed`; registry / calendar production implementation is not accepted by
  this gate.

Failure stages:

- `[data]`: source envelope construction, open bar, duplicate, sequence, UTC identity, watermark,
  `as_of`, unknown session gap and source traceability failures.
- `[snapshot]`: snapshot provider missing, unresolved refs, symbol/timeframe mismatch, stale
  required timeframe, snapshot watermark lookahead or snapshot `as_of` before current bar close.
- `[plan]`: missing `TradingPlan`, no-trade plan, unresolved / non-confirmed / wrong-family DOL,
  empty direction, symbol mismatch, session rejection or structured input rejection.
- `[setup]`: setup evidence gap, current direction absent, allowed setup mismatch, or ES / YM smoke
  boundary. Object capture does not mean business success.
- `[risk]` / `[order]` / `[execution]` / `[position]` / `[review]`: same downstream semantics as
  `M1-RP-006` / `M1-RP-007`; downstream objects must not exist when upstream stage fails closed.

Forbidden:

- 不接 realtime feed、recorded-live network capture、Databento implementation、TradingView
  realtime、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API /
  LLM、credentials、account permission、trading permission 或真实订单。
- 不实现 authoritative instrument registry、session calendar、holiday / maintenance / rollover
  production logic while `CCR-0004` remains `Proposed`。
- 不默认 NQ / MNQ、ES / MES、YM / MYM 或其他 mini / micro contracts equivalent。
- 不从 raw candles、instrument name、dataset id、fixture id、test name、plan direction 或 setup
  allow-list 直接生成 detector evidence、`TradingPlan`、`SetupDecision`、`TradeCandidate`,
  `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` or `TradeReview`。
- 不复制、移动、改写或提交完整 NQ / ES / YM raw user CSV；repo 只保留 sanitized minimal slices /
  manifests。
- 不把 ES / YM smoke 写成 setup / review readiness；不把 NQ explicit setup evidence 写成
  realtime、live、broker、full backtest 或 production readiness。

### M1-RP-037 NQ / ES / YM Real Setup Evidence Acceleration Closure Gate

Related issues: `INN-108`, `INN-109`, `INN-110`, `INN-111`, `INN-112`, `INN-113`

Purpose:

第二十批的 acceptance 目标是在第十九批 closed-bar envelope / pseudo-live boundary 之上，收口
NQ / ES / YM 真实 setup evidence 加速路径。该 gate 只证明 repo-local sanitized closed-bar
datasets 可以通过 detector-backed snapshot、structured plan、Unicorn / OTE setup、risk、order、
paper-sim execution、position 和 review skeleton 的离线 replay；不证明 realtime、live、broker、
production readiness 或 full backtest readiness。

Target chain:

```text
explicit local_historical sanitized closed-bar setup evidence dataset
  -> ClosedBarSourceStream / M1ClosedBarInput
  -> detector-backed MarketStateSnapshot
  -> structured TradingPlan
  -> Unicorn / OTE SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> paper-sim ExecutionReport
  -> PositionState
  -> TradeReview skeleton
```

Raw data profile recorded by `INN-109`:

| Raw file | Lines / data rows | Fields | Raw timestamp range | UTC open range | Quality summary |
| --- | --- | --- | --- | --- | --- |
| `/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv` | 88,980 / 88,979 | `Timestamp,Open,High,Low,Close,Volume,Symbol` | `2025-12-17 18:01:00`..`2026-03-20 16:59:00` | `2025-12-17T23:00:00Z`..`2026-03-20T20:58:00Z` | duplicate UTC ts=0; continuity gaps=74; segments=75; max contiguous segment=1,380 bars |
| `/mnt/c/Users/Patrick/Downloads/ES_06-26_1M.csv` | 88,986 / 88,985 | same | same | same | duplicate UTC ts=0; continuity gaps=68; segments=69; max contiguous segment=1,380 bars |
| `/mnt/c/Users/Patrick/Downloads/YM_06-26_1M.csv` | 88,122 / 88,121 | same | same | same | duplicate UTC ts=0; continuity gaps=834; segments=835; max contiguous segment=1,380 bars |

Timezone / close-label conclusion:

- Raw `Timestamp` is treated as `America/New_York` close label.
- Repo-local sanitized fixtures store `ts_utc = raw Timestamp - 1 minute`, converted to UTC open
  timestamp.
- Manifest `session.name` remains `CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL`.
- Full raw CSV files are not committed; repo only stores sanitized minimal slices and manifest
  metadata.

Sanitized setup evidence datasets:

| Dataset id | Symbol | Rows | UTC open range | Setup families | Farthest stage |
| --- | --- | --- | --- | --- | --- |
| `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice` | `NQ 06-26` | 21 closed candles | `2026-03-20T01:05:00Z`..`2026-03-20T01:25:00Z` | Unicorn | review |
| `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice` | `NQ 06-26` | 31 closed candles | `2026-03-20T01:38:00Z`..`2026-03-20T02:08:00Z` | OTE | review |
| `m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | `ES 06-26` | 31 closed candles | `2025-12-18T01:34:00Z`..`2025-12-18T02:04:00Z` | Unicorn / OTE | review |
| `m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | `YM 06-26` | 31 closed candles | `2025-12-18T02:10:00Z`..`2025-12-18T02:40:00Z` | Unicorn / OTE | review |

Focused closure command:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

Latest `INN-113` local verification during the 2026-05-04 23:01 CST session: this command passed
with `120 passed, 1 warning`。保留的 warning 是既有
`PytestConfigWarning: Unknown config option: asyncio_mode`。

Manual recovery probes:

```bash
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
```

Observed manual probe result:

- All six probes returned exit code `0` with `failure_stage=null`,
  `setup_decision_status="confirmed"`, `risk_status="approved"`, `order_status="ready"`,
  `execution_status="filled"`, `position_status="open"` and a `review_id`.
- Acceptance coverage additionally parameterizes `batch` and `pseudo_live` runner modes for the
  NQ / ES / YM explicit setup evidence datasets; runner-level direct batch vs pseudo-live final
  business boundary equivalence is asserted without comparing generated object ids.

Negative boundary probes that must remain explicit:

```bash
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
```

Observed negative result:

- All three probes returned exit code `1` at `failure_stage="setup"` with
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- `candidate_id`, `risk_status`, `order_status`, `execution_status`, `position_status` and
  `review_id` remained null. `audit_stage_statuses["setup"]="pass"` only means setup object capture;
  business outcome is governed by `failure_stage`, `skip_reason`, `flow_rejection_reasons`,
  `audit_stage_subject_statuses` and downstream object presence.

Required evidence:

- NQ explicit setup evidence datasets continue to reach review through detector-backed snapshot and
  structured plan.
- ES / YM new explicit setup evidence datasets reach review for both Unicorn and OTE in `batch` and
  `pseudo_live`; previous ES / YM smoke datasets remain setup-negative smoke only.
- `MarketStateSnapshot.current_direction`, setup evidence and DOL must be traceable to public
  detector / snapshot evidence, not raw candles, dataset id, fixture id, test name, plan direction
  or setup allow-list.
- Structured plan acceptance remains based on snapshot-visible DOL evidence and caller-injected
  setup / direction; it does not prove setup success by itself.
- `CCR-0004` remains `Proposed`; this gate does not accept or implement authoritative instrument
  registry, session calendar, rollover, holiday / maintenance gap or point-value production
  contracts.

Failure stages:

- `[data]`: closed-bar stream, row/schema, UTC timestamp identity, duplicate, continuity, watermark,
  `as_of`, source traceability or unknown session gap failures.
- `[snapshot]`: detector-backed snapshot build failure, stale / lookahead snapshot boundary,
  unresolved refs, symbol/timeframe mismatch or public evidence projection failure.
- `[plan]`: structured provider rejection, missing / unresolved / wrong-family DOL, empty direction,
  no-trade plan, symbol mismatch or session rejection.
- `[setup]`: missing setup evidence, non-directional snapshot, setup allow-list mismatch or retained
  default / smoke negative boundary.
- `[risk]` / `[order]` / `[execution]` / `[position]` / `[review]`: downstream lifecycle failure
  after a confirmed setup; no downstream object may exist when an upstream stage fails closed.

Forbidden:

- 不接 realtime feed、recorded-live capture、Databento、TradingView realtime、MCP realtime、
  broker feed、TV paper broker、Tradovate、live broker、external API / LLM、credentials、account
  permission、trading permission 或真实订单。
- 不提交完整 NQ / ES / YM raw CSV；不读取 raw CSV 作为 acceptance runtime 依赖。
- 不实现 `CCR-0004` 所描述的 registry / calendar / rollover / point-value production contract。
- 不默认 NQ / MNQ、ES / MES、YM / MYM 或其他 mini / micro contracts equivalent。
- 不从 raw candles、instrument name、dataset id、fixture id、test name、plan direction 或 setup
  allow-list 直接生成 detector evidence、`TradingPlan`、`SetupDecision`、`TradeCandidate`,
  `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` or `TradeReview`。
- 不把 offline closed-bar review reachability 写成 realtime、live、broker、full backtest 或
  production readiness。

### M1-RP-038 Quasi-Realtime Closed-Bar Entry Planning Gate

Related issues: `INN-114`, `INN-115`, `INN-116`, `INN-117`

Status at 2026-05-05 09:34 CST: closure recorded. `INN-114` was merged at `feef83a`,
`INN-115` was merged at `fe7d8f7`, and `INN-116` completed as a read-only local data inventory.
`INN-117` was activated but the assigned QA agent failed before work because of a Multica runtime
usage-limit error; Main Session Codex performed only the narrow QA closure and did not expand
runtime scope.

Purpose:

第二十一批的 acceptance 目标是在第二十批 NQ / ES / YM explicit setup evidence direct /
`pseudo_live` baseline 上，规划并验证 source-agnostic closed-bar entry boundary。该 gate 只证明
future recorded-live / realtime adapter 如果能产出 normalized closed `Candle` 或
`ClosedBarSourceStep`，就可以复用现有 `ClosedBarSourceStep` / `M1ClosedBarInput` /
`M1BarDrivenRunner.run_pseudo_live()` 边界；它不证明真实 realtime feed、Databento、broker、full
backtest、production trading 或 account readiness。

Target chain:

```text
fake / iterator / async closed-bar producer
  -> ClosedBarSourceStep / ClosedBarSourceStream
  -> M1ClosedBarInput
  -> M1BarDrivenRunner.run_pseudo_live()
  -> detector-backed MarketStateSnapshot
  -> structured TradingPlan
  -> setup / risk / order / paper-sim / position / review
```

Activation order:

```text
INN-114 Lead governance / contract guard
  -> INN-115 Flow fake / source-agnostic closed-bar bridge
  -> INN-116 Data/QA local multisymbol inventory
  -> INN-117 QA closure / runbook / regression matrix
```

`INN-115` and `INN-116` may run in parallel after `INN-114` because their write scopes are
separate. `INN-117` must wait for Main Session Codex to review / merge or explicitly record blockers
for `INN-114`, `INN-115` and `INN-116`.

Final acceptance surface:

- `INN-115` added iterator and async `Candle` feed helpers that emit existing
  `ClosedBarSourceStep`, map to existing `M1ClosedBarInput`, and enter
  `M1BarDrivenRunner.run_pseudo_live()` / `run_pseudo_live_async()` without changing runner
  business semantics.
- Flow negative coverage includes an open / forming bar default fail-closed path and explicit
  `open_bar_policy="skip"` behavior where skipped updates do not advance runner sequence.
- Source-agnostic `ClosedBarSourceStream` coverage preserves ES explicit setup evidence reaching
  `TradeReview`, and the full focused regression matrix keeps NQ / ES / YM explicit setup evidence
  covered.
- `INN-116` recorded local data inventory and fixture candidate boundary only: NQ / ES / YM raw
  M1 files exist locally; MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL target raw files were
  not present under `/mnt/c/Users/Patrick/Downloads/`.
- Final focused regression command is recorded in `docs/m1/runbook.md`; latest result is
  `123 passed` with no `asyncio_mode` warning in the active environment.
- `pytest-asyncio` environment handling belongs to QA/reporting. If `asyncio_mode` warning
  reappears, the expected resolution is to report missing `pytest-asyncio` / environment mismatch,
  not to remove pytest config or weaken async tests.

Contract / CCR guard:

- No new CCR is required if `INN-115` through `INN-117` reuse `Candle`, `CandleSeries`,
  `ClosedBarSourceStep`, `ClosedBarSourceStream`, `M1ClosedBarInput`,
  `M1BarDrivenRunner`, `M1BarDrivenCandleResult`, `EntrySetupSmokeSummary`,
  `ReplayAuditSummary`, `MarketStateSnapshot`, `TradingPlan`, `SetupDecision`,
  `TradeCandidate`, `RiskDecision`, `OrderIntent`, `ExecutionReport`, `PositionState` and
  `TradeReview`.
- Flow remains inside current contract only while the async / iterator bridge is adapter-local or
  helper-local and emits existing closed-bar steps / inputs.
- Submit blocker / CCR before adding public source state, realtime adapter state, reconnect
  checkpoint, correction / revision model, alternate watermark semantics, provider signature,
  summary field, failure-stage enum or contract-facing adapter diagnostics.
- `CCR-0004` remains `Proposed`; this gate does not accept or implement authoritative instrument
  registry, session calendar, rollover, holiday / maintenance gap, tick-size default or point-value
  production contracts.

Go / no-go:

- Flow go: fake closed-bar bridge to existing runner boundary, no public contract change, no live
  endpoint.
- Flow no-go: any public contract extension, realtime adapter lifecycle state, alternate watermark
  semantics or live / broker dependency.
- Data/QA go: read-only local data inventory and candidate recommendation.
- Data/QA no-go: full raw CSV commit, user file mutation, mini / micro default equivalence,
  production registry/session acceptance or runtime implementation.
- QA closure go: after upstream review / merge or blocker, update evidence and regression.
- QA closure no-go: if upstream blocker exists, close with blocker/deferred policy rather than
  manufacturing readiness.

Forbidden:

- 不接 realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / LLM、
  credentials、account permission、trading permission 或真实订单。
- 不提交 full raw NQ / ES / YM / MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL CSV，
  不读取 raw CSV 作为 acceptance runtime 依赖。
- 不实现 `CCR-0004` 所描述的 registry / calendar / rollover / point-value production contract。
- 不默认 NQ / MNQ、ES / MES、YM / MYM 或其他 mini / micro contracts equivalent。
- 不从 raw candles、adapter diagnostics、instrument name、dataset id、fixture id、test name、
  plan direction 或 setup allow-list 直接生成 detector evidence、`TradingPlan`,
  `SetupDecision`, `TradeCandidate`, `RiskDecision`, `OrderIntent`, `ExecutionReport`,
  `PositionState` or `TradeReview`。
- 不把 fake async bridge、local historical、repo-local fixture、pseudo-live 或 offline closed-bar
  reachability 写成 realtime、live、broker、full backtest 或 production readiness。

### M1-RP-039 M2 INN-EXEC-B Post-Fill Bar-Step Monitor Acceptance Gate

Related issues: `INN-121` (spec), `INN-122` (implementation, PR #64), `INN-126` (this gate).

Purpose:

为 `docs/m1/contracts.md` §6.5.2 `PostFillBarStepMonitor` 与 §7.1.1 post-fill
`PositionState` 转移落地 acceptance / replay regression / runbook 验收。
gate 必须真喂 closed bar 走完整 paper-sim post-fill 路径，
断言每根 bar 产出的 exit `ExecutionReport` 全字段、转移后的 `PositionState`、
以及累积 `realized_pnl`，并把 §6.5.2.5 fail-closed table 至少 6 项展开为
`pytest.raises` 与 runner-level `[data]` / `[position]` skip_reason。

Scope:

```text
closed Candle stream (in-memory fixture)
  -> M1BarDrivenRunner.run with FixedPostFillFlowRunner stub (one Unicorn entry on bar 0)
  -> DeterministicPaperSimExecutor entry fill -> ExecutionReport(intent_phase=entry)
  -> PostFillBarStepMonitor.evaluate per closed bar (cross-bar state via _OpenPositionsState)
  -> apply_execution_report_to_position_state -> PositionState(open / partial / closed)
  -> §7.1.1 deterministic realized_pnl
```

不覆盖：detector evidence path、TradingPlan provider、Setup / Risk / Order
business semantics（沿用 entry-only gate `M1-RP-006`），broker / TV paper /
external API / external LLM / live feed / real orders、trailing SL（M2 spec
默认 disabled，需要 future CCR）。

Command (single line, no external dependency):

```bash
PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py tests/unit/trade_manager/test_lifecycle_post_fill.py tests/unit/replay/test_post_fill_runner.py tests/acceptance/test_m1_paper_sim_execution_gate.py tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_ote_lifecycle_replay_gate.py -q
```

Latest local verification on 2026-05-06 00:39 CST / 2026-05-05 16:39 UTC:
`39 passed in 0.83s`，0 warnings。

Fixture:

- `tests/fixtures/m1_post_fill_replay.py`：合成 closed-bar candles + fixed-flow
  stub + runner factory。`PostFillEntryPlan` 默认 MNQ side=BUY、entry=100、
  stop=95、tp1=110、tp2=120、quantity=4，与 `INN-122` 单测保持一致。
- 不引入新 raw CSV，不读 detector 私有结构、broker 状态、external feed。

Scenarios (priority §6.5.2.4):

- `test_post_fill_bullish_sl_hit_closes_position_with_negative_pnl`：bar 0
  入场，bar 1 `bar.low ≤ stop` → exit `ExecutionReport(sl_hit, FILLED,
  qty=4, price=stop, triggered_by=bar1)`、PositionState `open → closed`、
  `realized_pnl = 4 * (95 - 100) * +1 * 2 = -40`。
- `test_post_fill_bullish_tp1_then_tp2_closes_position_with_summed_pnl`：
  bar 1 `bar.high ≥ tp1` → `tp1_hit, PARTIALLY_FILLED, qty=2`，PositionState
  `open → partial`，`realized_pnl=40`；bar 2 `tp2_hit, FILLED, qty=2`，
  PositionState `partial → closed`，`realized_pnl=120`。`lifecycle_events`
  按 `reported_at` 升序保存 tp1 → tp2 顺序。
- `test_post_fill_bullish_tp1_then_sl_trim_closes_remainder`：bar 1 TP1
  partial 后剩仓 2，bar 2 `bar.low ≤ stop` → `sl_hit, FILLED, qty=2`，
  PositionState `partial → closed`，`realized_pnl=20`。验证 §7.1.1
  PARTIAL → CLOSED 路径不卡。
- `test_post_fill_eod_force_close_uses_bar_close_price`：bar 1 在 NY 15:55
  ET 边界、未触 SL/TP → `eod_force_close, FILLED, qty=4`，
  `avg_fill_price = bar.close`（§6.5.2.6 例外），`realized_pnl=24`。
- `test_post_fill_same_bar_sl_and_tp_envelope_picks_sl_first`：bar 1
  `bar.high ≥ tp1` 且 `bar.low ≤ stop` → conservative pessimistic 锁定
  SL 优先，仅产 `sl_hit`，TP1 在本 bar 一律忽略（仓已平）。

Scenarios (fail-closed §6.5.2.5)：

- `test_post_fill_open_bar_after_entry_routes_to_data_failure_stage`：
  bar 1 `is_closed=False` → runner 在 `process_candle` 入口拦截，
  `failure_stage="data"`、`skip_reason="[data] Candle.is_closed is False"`，
  cross-bar state 不被污染。
- `test_post_fill_malformed_high_low_envelope_routes_to_position_failure_stage`：
  bar 1 `bar.high < bar.low` → monitor `_validate_bar` raise，runner 在
  `_apply_post_fill_monitor` 捕获并映射到 `failure_stage="position"`、
  `skip_reason="[position] post-fill monitor raised ValueError: ... cannot be less than ..."`。
- `test_post_fill_monitor_rejects_open_bar`：直接调用 `monitor.evaluate(bar, [view])`
  with `bar.is_closed=False` → `pytest.raises(ValueError, match="is_closed=True")`。
- `test_post_fill_monitor_rejects_naive_ts_utc`：`bar.ts_utc` 不是 timezone-aware UTC →
  `pytest.raises(ValueError, match="timezone-aware")`。
- `test_post_fill_monitor_rejects_symbol_mismatch`：`OrderIntent.symbol != bar.symbol` →
  `pytest.raises(ValueError, match="must match Candle.symbol")`。
- `test_post_fill_monitor_rejects_closed_position_state`：view 持有 CLOSED
  PositionState → `pytest.raises(ValueError, match="open/partial PositionState")`。
- `test_post_fill_monitor_rejects_overfilled_exit_view`：`exit_filled_total >
  entry_filled_quantity` → `pytest.raises(ValueError, match="cannot exceed
  entry_filled_quantity")`。
- `test_post_fill_monitor_rejects_trailing_active_without_ccr`：
  `trailing_active=True`（无 CCR）→ `pytest.raises(ValueError, match="trailing
  SL is disabled in M2")`。
- `test_post_fill_monitor_rejects_high_below_low_envelope`：直接调用 monitor，
  `bar.high < bar.low` → `pytest.raises(ValueError, match="cannot be less than")`，
  作为 runner-mapped `[position]` 路径之外的 monitor 内部不变量保护。

Failure stages:

Acceptance 断言消息使用 `[execution]` / `[position]` / `[data]` 前缀。`[execution]`
定位 exit `ExecutionReport` 字段（`intent_phase` / `exit_reason` / `status` /
`filled_quantity` / `avg_fill_price` / `triggered_by` / `filled_at` / `fees` /
`slippage` / `source`）；`[position]` 定位 §7.1.1 转移与 `realized_pnl`、
`closed_at`；`[data]` 用于 runner 入口的 forming-bar 拒绝。

Forbidden:

- 不修改 `src/ict_trader/` 任何业务代码、`docs/m1/contracts.md` §6.5.2 / §7.1.1。
- 不修改 `tests/unit/trade_manager/test_lifecycle_post_fill.py` 或
  `tests/unit/replay/test_post_fill_runner.py`（INN-122 单测）。
- 不修改 sample fixtures `tests/fixtures/m1_unicorn_replay.py` /
  `tests/fixtures/m1_ote_replay.py` / `tests/fixtures/m1_replay_data.py`。
- 不引入新 raw CSV 或 fixture replay_data 文件。
- 不用 mock 替换 `PostFillBarStepMonitor`、`DeterministicPaperSimExecutor` 或
  `apply_execution_report_to_position_state`；不用 `mark_position_closed()` 绕过
  exit `ExecutionReport` 驱动的 `PositionState` 转移；不在 fixture 里反向
  §6.5.2.4 conservative pessimistic 优先级。
- 不启用 trailing SL（M2 spec 默认 disabled，需 future CCR 扩 metadata）。
- 不接 live broker / TV paper broker / Tradovate / external API / external LLM /
  credentials / account permission / trading permission 或真实订单。
