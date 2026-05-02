# ADR-006: ExecutionReport 与 paper-sim fill 边界

**状态**: Accepted
**日期**: 2026-05-01
**决策人**: Patrick / 主架构师
**Related**: `CCR-0002`, `INN-26`, `INN-27`, `INN-28`, ADR-001, ADR-004

---

## Context

M1 已经打通:

```text
MarketStateSnapshot
  -> TradingPlan
  -> SetupDecision
  -> TradeCandidate
  -> RiskDecision
  -> OrderIntent
  -> PositionState
  -> TradeReview
```

现有 `PositionState` lifecycle helper 可以支持 replay skeleton，但没有独立的 execution report / fill contract。第四批准备进入 internal deterministic paper-sim execution，如果实现 Agent 直接把 `fill_price`、`filled_at`、`fees`、`slippage` 或 broker ack 塞进 `OrderIntent` / `PositionState`，会破坏 Order、Execution Adapter、Position Management 和 Review 的边界。

ADR-001 已接受分阶段 broker 策略: TV UI paper adapter 是 pilot，后续需要 internal paper broker，再到 future broker adapter。M1 当前不应接 TV paper broker 或 live broker，而应先固化可离线复现的 execution contract。

## Decision

主架构师于 2026-05-01 接受 `CCR-0002` 的最小 contract:

- 新增 contract-facing `ExecutionReport`，作为 `OrderIntent` 到 `PositionState` 的唯一成交事实。
- `ExecutionReport.source` 区分 `replay`、`paper_sim`、`broker`，禁止 replay / paper-sim fill 伪装成 broker confirmation。
- `OrderIntent` 继续只表达内部订单意图，不新增成交字段。
- `PositionState` 继续保存 position lifecycle，不保存 broker raw payload；由 `lifecycle_events` 追溯 `ExecutionReport`。
- paper-sim / broker path 的 `TradeReview` 必须能追溯 `ExecutionReport`。
- `INN-27` 只能在 `INN-25` 已完成且本 contract 更新合入后启动。

Accepted field surface:

```text
ExecutionReport
  id: UUID
  order_intent_id: UUID
  symbol: str
  side: "buy" | "sell"
  status: "accepted" | "filled" | "partially_filled" | "cancelled" | "rejected" | "expired"
  source: "replay" | "paper_sim" | "broker"
  reported_at: datetime
  filled_at: datetime | None
  filled_quantity: Decimal | None
  avg_fill_price: Decimal | None
  fees: Decimal | None
  slippage: Decimal | None
  rejection_reasons: list[str]
  raw_ref: EntityRef | None
```

`PositionState` 在 `INN-26` 不新增字段。Paper-sim 路径通过 `PositionState.lifecycle_events` 追加 `EntityRef(kind="execution_report", context="execution", id=report_id)` 建立追溯。

## Rationale

该方案保留了 M1 主链路的职责边界:

- `OrderIntent` 回答“系统想提交什么订单”。
- `ExecutionReport` 回答“执行边界实际接受、拒绝或成交了什么”。
- `PositionState` 回答“成交事实如何改变持仓生命周期”。
- `TradeReview` 回答“plan / setup / risk / order / execution / position 是否可复盘”。

分离 `ExecutionReport` 还能让 internal paper-sim 与 future broker adapter 共用一套 projection contract。TV paper broker、internal simulator、Tradovate 等实现可以保留 adapter-local 原始对象，但对 M1 主链路只暴露 `ExecutionReport`。

## Alternatives Considered

### 方案 A: 把 fill 字段直接加到 OrderIntent

优点: 实现短期最少。

缺点:

- 混淆 order intent 与 execution fact。
- 容易让 `OrderIntent.status` 演变成 broker state machine。
- replay / paper / broker 的成交来源无法区分。

拒绝原因: 破坏 `OrderIntent` 只来自 `TradeCandidate + RiskDecision` 的 contract 语义。

### 方案 B: 把 fill 字段直接加到 PositionState

优点: `trade_manager` 可以少接一个对象。

缺点:

- `PositionState` 会同时承载 position lifecycle 和 broker execution payload。
- future broker adapter raw response 容易泄露进 position contract。
- Review 无法单独定位 `[execution]` 阶段失败。

拒绝原因: 破坏 Execution Adapter 与 Position Management 的边界。

### 方案 C: 直接复用 adapters/broker.models.Order

优点: 已有模型和状态机。

缺点:

- `adapters/broker.models.Order` 是 adapter-local broker order，不是 M1 contract。
- TV UI、internal paper-sim、future broker 的 raw 字段和状态细节不同。
- Trading Flow 会被迫理解 broker adapter 私有语义。

拒绝原因: M1 contract 应该是 broker projection，不应暴露 adapter 私有模型。

## Consequences

### 积极

- paper-sim execution 有清晰 `[execution]` failure stage。
- replay fill、internal paper-sim fill 和 future broker fill 来源可区分。
- `PositionState.open` 可以追溯到 filled `ExecutionReport`，不再只依赖 `OrderIntent.ready`。
- future broker adapter 只需投影到 `ExecutionReport`，不需要改 Trading Flow 主链路。

### 消极 / 风险

- `INN-27` 需要新增 execution contract model / helper，而不能只复用现有 lifecycle helper。
- `TradeReview` 不新增字段，execution traceability 通过 `position_state_id -> PositionState.lifecycle_events` 建立；实现和测试必须持有对应 `PositionState` 对象才能完整验证。
- partial fill / partial cancel 先被限制在 future CCR 范围，M1 paper-sim 不一次性覆盖完整 broker 生命周期。

### 对现有代码 / 计划的影响

- `docs/m1/contracts.md` 已新增 `ExecutionReport` accepted contract。
- `src/ict_trader/order_engine/` 不应新增成交字段。
- `src/ict_trader/trade_manager/` 后续需要从 `ExecutionReport` 驱动 `PositionState` open path。
- `tests/acceptance` 后续新增 paper-sim gate，失败前缀包含 `[execution]`。

## Implementation Notes

`INN-27` 的推荐落地边界:

- 新增 `src/ict_trader/execution/` 或由 accepted contract 指定的 target package。
- 定义 `ExecutionReportStatus`、`ExecutionSource`、`ExecutionReport`。
- deterministic paper-sim executor 只接受 approved `RiskDecision` 与 `OrderIntent.ready`。
- filled entry report 驱动 `PositionState.open`，并在 `lifecycle_events` 中写入 `EntityRef(kind="execution_report", context="execution", id=...)`。
- legacy Unicorn / OTE lifecycle replay gate 可继续使用现有 helper；paper-sim gate 必须使用 `ExecutionReport`。

## References

- `docs/m1/contract_change_requests.md#5-ccr-0002-define-executionreport-and-paper-sim-fill-boundary`
- `docs/m1/work_orders.md#19-work-order-inn-26`
- `docs/m1/acceptance_scenarios.md#m1-rp-006-paper-sim-execution-gate`
- `docs/ADR/001-broker-adapter-choice.md`
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`
