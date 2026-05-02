# ADR-007: Broker adapter 到 ExecutionReport 的 projection 边界

**状态**: Accepted
**日期**: 2026-05-02
**决策人**: Architecture Lead / Patrick 与主架构师 review
**Related**: `CCR-0003`, `INN-32`, ADR-001, ADR-006

---

## Context

ADR-001 接受了分阶段 broker adapter 策略：TV UI paper adapter 作为 pilot，后续 internal paper broker，再到 Tradovate / live broker。ADR-006 / `CCR-0002` 已接受 `ExecutionReport` 作为 `OrderIntent` 到 `PositionState` 的唯一 execution fact，并预留 `source="broker"`。

当前风险在于 future broker adapter implementation 可能直接把 adapter-local `Order` / `OrderResponse`、native broker order id、DOM text、raw response dict 或 broker state machine 暴露给 M1 Trading Flow、`PositionState` 或 `TradeReview`。这会破坏 M1 主链路的 contract 边界。

## Decision

接受 `CCR-0003` 的最小 broker projection boundary：

- 现有 `ExecutionReport.source="broker"` 足够，M1 不新增 broker-specific `ExecutionReport` 字段。
- Future broker adapter 只能把 adapter-local broker order / response / event 投影成 `ExecutionReport` 后进入 M1 core。
- Broker raw payload、native broker IDs、DOM text、adapter dict 和 broker state machine 只能保留在 adapter-local evidence 中；M1 core 只通过 `ExecutionReport.raw_ref` 引用。
- `OrderIntent`、`PositionState`、`TradeReview` 不保存 broker raw payload 或 broker-native status。
- Future implementation 必须先用 fake / local adapter evidence 测试 projection，不得在本 ADR 下直接接真实 broker、token、secret 或真实订单。

## Rationale

该方案保留 ADR-006 的执行边界，同时给 ADR-001 的 future broker stages 留出实现空间：

- `OrderIntent` 继续回答“系统准备提交什么”。
- adapter-local broker models 回答“具体 broker / UI / API 如何表达订单状态”。
- `ExecutionReport` 回答“进入 M1 core 的 execution fact 是什么”。
- `PositionState` 和 `TradeReview` 只依赖 contract-facing execution fact，不依赖 broker implementation details。

不新增字段是有意选择：M1 现阶段只需要接受、拒绝、取消、过期、部分成交和成交事实。Native broker id、multi-fill ledger、order replace、OCO / bracket lifecycle、account sync 和 reconciliation 都不是 `INN-32` 范围。

## Alternatives Considered

### 方案 A: 直接暴露 `adapters/broker.models.Order`

优点：短期实现少一层 mapping。

缺点：Trading Flow 会依赖 adapter-private state machine；TV UI、internal paper broker、Tradovate 的 native fields 会污染 M1 core。

拒绝原因：破坏 ADR-006 的 `ExecutionReport` 边界。

### 方案 B: 给 `ExecutionReport` 新增 `broker_order_id` / `broker_status`

优点：调试 broker integration 时直观。

缺点：会把 broker-native identity 和 state 固化为 M1 contract，后续不同 broker 的语义差异会持续扩散。

拒绝原因：当前可由 adapter-local evidence + `raw_ref` 满足 traceability；字段新增没有 M1 必要性。

### 方案 C: 新增 `ExecutionFill` / broker event ledger

优点：更接近真实 broker event stream。

缺点：超出 M1 最小闭环；会提前引入 multi-fill、replace、cancel / partial cancel、account sync 等复杂状态。

拒绝原因：M1 先保留 `ExecutionReport` projection；event ledger 等待 future CCR。

## Consequences

### 积极

- Future broker adapter 与 M1 Trading Flow 解耦。
- `source="paper_sim"` 现有 gates 不受影响。
- raw broker payload 不进入 `OrderIntent` / `PositionState` / `TradeReview`。
- 后续 adapter implementation 有明确 activation gate 和 projection tests。

### 消极 / 风险

- 初次 broker integration 需要额外 mapping / evidence store，而不能直接复用 raw adapter models。
- `accepted` 仍承载 submitted / confirmed-without-fill 的 contract-facing non-fill 状态；如果后续需要区分 resting、working、replaced、unknown，需要新的 CCR。
- `raw_ref` 只给 traceability，不定义长期审计存储格式；审计 store 后续需单独设计。

### 对现有代码 / 计划的影响

- 不修改 production broker / execution / trade manager 代码。
- `docs/m1/contracts.md` 增加 broker projection rules，不新增字段。
- `docs/m1/contract_change_requests.md` 记录 `CCR-0003` Accepted。
- Future broker adapter implementation issue 仍需单独创建、激活和验收。

## Implementation Notes

Future implementation issue 必须至少覆盖：

- adapter-local evidence -> `ExecutionReport(source="broker")` mapping tests。
- `raw_ref` 必填且只指向 sanitized adapter evidence。
- `RiskDecision.approved` + `OrderIntent.ready/submitted` gate。
- rejected / accepted / partially_filled / filled / cancelled / expired status mapping。
- leak guard：`OrderIntent`、`PositionState`、`TradeReview` 不包含 raw broker payload 或 native broker IDs。

## References

- `docs/m1/contract_change_requests.md#6-ccr-0003-broker-adapter-projection-into-executionreport`
- `docs/m1/contracts.md#651-broker-projection-boundary`
- `docs/ADR/001-broker-adapter-choice.md`
- `docs/ADR/006-execution-report-paper-sim-boundary.md`
