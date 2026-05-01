# M1 Contract Change Requests

Date: 2026-05-02

Status: Draft v1

本文集中记录 M1 contract 的变更请求。任何影响 `docs/m1/contracts.md` 的字段、状态、边界、对象关系或跨 context 数据流的修改，都必须先进入本文件。

## 1. Process

1. 发起人新增 CCR，状态设为 `Proposed`。
2. Architecture Lead 检查影响范围和不变量。
3. Patrick / 主架构师裁决为 `Accepted`、`Rejected` 或 `Deferred`。
4. `Accepted` 后同步修改 `contracts.md`、相关 work order、测试或 ADR。
5. 执行 Agent 只能在 `Accepted` 后实现 contract 变更。

## 2. Status Values

| Status | Meaning |
| --- | --- |
| `Proposed` | 已提出，未裁决。 |
| `Accepted` | 已接受，必须同步 contracts / tests / work orders。 |
| `Rejected` | 不采用，保留理由。 |
| `Deferred` | 暂不处理，等待更多实现证据或 Patrick 决策。 |

## 3. CCR Template

```markdown
## CCR-XXXX: Title

Status: Proposed

Owner:

Related Issues:

### Request

需要修改哪个 contract。

### Reason

为什么当前 contract 不足。

### Impact

影响哪些 bounded context、issue、tests。

### Proposed Change

新增、修改或删除哪些字段 / 状态 / 语义。

### Compatibility

是否破坏已有调用方。

### Test Plan

需要新增或调整哪些测试。

### Decision

Accepted / Rejected / Deferred，附理由。
```

## 4. Current Queue

| ID | Title | Status | Related Issues | Notes |
| --- | --- | --- | --- | --- |
| `CCR-0000` | Establish M1 contract baseline | Accepted | `INN-15`, `INN-11`, `INN-14`, `INN-13`, `INN-12` | 以 `docs/m1/contracts.md` v0 作为初始 contract。 |
| `CCR-0001` | Solidify plan input boundary | Accepted | `INN-21`, `INN-22`, `INN-23` | 将 `MarketNarrative.weekly_profile`、`daily_profile`、`session_state`、`market_regime` 收敛为结构化 contract input；新增 `build_trading_plan_from_narrative` fail-closed 边界，并要求 DOL ref 在 snapshot 内可解析。 |
| `CCR-0002` | Define ExecutionReport and paper-sim fill boundary | Proposed | `INN-26`, `INN-27`, `INN-28` | 第四批进入 paper-sim execution 前，需要裁决 `OrderIntent -> ExecutionReport / fill -> PositionState` contract，避免把 broker / replay fill 语义塞进 `OrderIntent` 或 `PositionState`。 |

当前 open CCR：`CCR-0002`。`INN-27` 不得在该 CCR 被接受或明确调整 scope 前启动。

## 5. CCR-0002: Define ExecutionReport and paper-sim fill boundary

Status: Proposed

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-26`, `INN-27`, `INN-28`

### Request

定义 M1 paper-sim execution 的最小 contract，使 `OrderIntent` 可以通过 deterministic simulated fill 进入 `PositionState` 和 `TradeReview`，同时保留 future broker fill 的兼容空间。

### Reason

当前 `PositionState` 可以表达 replay / paper lifecycle，但缺少独立 execution report / fill 对象。若实现 Agent 直接把 fill price、fill time、slippage、fee 或 broker ack 写进 `OrderIntent` / `PositionState`，会破坏 order intent、execution adapter 和 position lifecycle 的边界。

### Impact

影响 bounded contexts:

- Order
- Execution Adapter
- Position Management
- Review
- QA / Replay

影响文件和测试:

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `docs/m1/acceptance_scenarios.md`
- `src/ict_trader/order_engine/`
- future `src/ict_trader/execution/` 或 accepted target package
- `src/ict_trader/trade_manager/`
- `tests/unit/trade_manager/`
- `tests/acceptance/`

### Proposed Change

待 `INN-26` 裁决。最小候选方向：

```text
ExecutionReport
  id: UUID
  order_intent_id: UUID
  symbol: str
  side: "buy" | "sell"
  status: "accepted" | "filled" | "partially_filled" | "cancelled" | "rejected" | "expired"
  reported_at: datetime
  filled_at: datetime | None
  filled_quantity: Decimal | None
  avg_fill_price: Decimal | None
  fees: Decimal | None
  slippage: Decimal | None
  source: "replay" | "paper_sim" | "broker"
  rejection_reasons: list[str]
  raw_ref: EntityRef | None
```

禁止路径：

- `ExecutionReport.status` 不得替代 `OrderIntent.status`。
- 未经 approved `RiskDecision` 的 `OrderIntent` 不得进入 fill。
- replay / paper-sim fill 不得伪装成 live broker confirmation。
- `PositionState.open` 必须能追溯到 accepted / filled execution report。

### Compatibility

该变更应向后兼容现有 replay gate：当前 `PositionState` helper 可以继续支持无 `ExecutionReport` 的 legacy replay skeleton，但第四批 paper-sim gate 必须使用 accepted execution contract。

### Test Plan

- unit tests: approved ready order fills; rejected risk / rejected order does not fill; cancelled / expired report does not open position。
- acceptance tests: Unicorn / OTE paper-sim replay gate 增加 `[execution]` 阶段。
- traceability tests: `TradeReview` 可追溯 `ExecutionReport`、`OrderIntent`、`RiskDecision`、`TradeCandidate`、`SetupDecision`、`TradingPlan`。

### Decision

Pending Patrick / 主架构师裁决。

## 6. Deferred Questions

以下问题不是已提出的变更，只是后续实现可能触发 CCR 的观察点：

- `MarketStateSnapshot.recent_candles` 的最大窗口长度是否需要 contract 固定。
- legacy `entry_engine.Setup` 是继续保留兼容名，还是迁移为 `TradeCandidate`。
- `OrderIntent` 是否需要在 M1 明确 bracket order / OCO 结构。
- `PositionState.lifecycle_events` 是否需要固定 event kind / status 词表。
- `ExecutionReport` 的具体字段和 target package 等待 `CCR-0002` 裁决。
- `TradeReview.plan_adherence` 是否需要从自由文本收敛为 enum。
- `INN-22` 如发现 OTE 需要 `TradingPlan` 或 `MarketStateSnapshot` 新字段，必须先提出 CCR，不得在 OTE flow 中私加 contract。
