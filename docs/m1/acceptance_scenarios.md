# M1 Acceptance Scenarios

Date: 2026-05-01

Status: Draft v0 for `INN-13`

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
