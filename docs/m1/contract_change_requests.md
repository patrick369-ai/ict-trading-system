# M1 Contract Change Requests

Date: 2026-05-07 (v0.2 confluence draft)

Status: Draft v10; `INN-102` prepared `CCR-0004` for decision; `INN-155` prepared `CCR-0005` (HTF Authority + atom quality_flag backfill) draft; open CCR: `CCR-0004`, `CCR-0005`

本文集中记录 M1 contract 的变更请求。任何影响 `docs/m1/contracts.md` 的字段、状态、边界、对象关系或跨 context 数据流的修改，都必须先进入本文件。

## 1. Process

1. 发起人新增 CCR，状态设为 `Proposed`。
2. Architecture Lead 检查影响范围和不变量。
3. 用户业务裁决和 `Main Session Codex` 集成确认后，CCR 状态设为 `Accepted`、`Rejected` 或 `Deferred`。
4. `Accepted` 后同步修改 `contracts.md`、相关 work order、测试或 ADR。
5. 执行 Agent 只能在 `Accepted` 后实现 contract 变更。

## 2. Status Values

| Status | Meaning |
| --- | --- |
| `Proposed` | 已提出，未裁决。 |
| `Accepted` | 已接受，必须同步 contracts / tests / work orders。 |
| `Rejected` | 不采用，保留理由。 |
| `Deferred` | 暂不处理，等待更多实现证据或用户业务裁决。 |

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
| `CCR-0002` | Define ExecutionReport and paper-sim fill boundary | Accepted | `INN-26`, `INN-27`, `INN-28` | 主架构师于 2026-05-01 裁决接受最小 `ExecutionReport` contract；`INN-27` 已按该 contract 完成 paper-sim execution，`INN-28` 已完成 observability gate。 |
| `CCR-0003` | Broker adapter projection into ExecutionReport | Accepted | `INN-32`, future broker adapter issue | 接受最小 broker projection contract：现有 `ExecutionReport.source="broker"` 足够；不新增字段；raw broker payload 只能留在 adapter-local evidence，通过 `raw_ref` 引用。 |
| `CCR-0004` | Instrument registry and session calendar for multi-symbol detector defaults | Proposed | `INN-100`, `INN-102` | Decision-ready shape drafted by `INN-102`; 多品种 detector 默认 `tick_size`、session gap、rollover / holiday gap 不能由 Structure layer 猜测；需要 contract-facing registry/calendar 输入。 |
| `CCR-0005` | HTF Authority — Confluence Engine 单一 HTF score owner + atom `htf_aligned` / `at_htf_pda` 回补归属 | Proposed | `INN-155`, future `INN-155-C1` / `INN-155-C2` | Patrick 2026-05-06 22:30 CST 决断锁；ConfluenceEngine v0.2 是 HTF score 单一 owner（不新建独立 HTFEngine），同时拥有 atom `MarketStructureEvent.htf_aligned` / `.at_htf_pda` 字段回补 ownership；`docs/m2/confluence_layer_contract.md` v0.2 §1.3.11 partial supersede（engine 允许写 atom 2 字段）。详见本文 §11。 |

当前 open CCR：`CCR-0004`。`INN-32` 已接受 `CCR-0003`；第七批至第十三批已在现有 contract 内作为 fake / recorded / local / local historical evidence gate 完成。`INN-78` 对 `local_historical` / future `recorded-live` / future realtime candle adapter 的 closed candle stream 语义做 contract clarification，不新增字段、状态、对象或跨 context 数据流，因此不需要新 CCR。`INN-102` 仅把 `CCR-0004` 推进到可裁决状态；在用户 / `Main Session Codex` 裁决前，状态仍为 `Proposed`，执行 Agent 不得把 registry / calendar 对象写成已接受 contract。

第九批的 CCR 触发条件：

- `INN-50`: 如果需要新增 contract-facing prompt metadata、provider status、provider diagnostics、narrative field、plan field 或 rejection status，先提交 CCR。
- `INN-51`: 如果需要新增 `CandleSeries` 字段、manifest contract、session metadata 语义、snapshot candle window 字段或 detector-visible data contract，先提交 CCR。
- `INN-52`: 如果需要 `unknown` broker state、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle、account sync、reconciliation 或修改 `ExecutionReport` status semantics，先提交 CCR。
- `INN-53`: 如果 QA matrix 发现 contract 不足，不能用测试或 runbook 绕过，必须先提交 CCR 并等待裁决。

第十四批 / future realtime candle adapter 的 CCR 触发条件：

- 需要新增或修改 `Candle`、`CandleSeries`、`MarketStateSnapshot`、`TimeframeState`,
  `MarketNarrative`, `TradingPlan`, `M1BarDrivenCandleResult`, `ReplayAuditSummary`,
  `ExecutionReport`, `PositionState` 或 `TradeReview` 的字段 / 状态 / 验证语义。
- 需要引入 contract-facing realtime adapter state、reconnect checkpoint、correction / revision
  model、unknown gap state、sequence checkpoint、new watermark model 或 session calendar object。
- 需要改变 `M1BarDrivenRunner` provider signature、failure-stage enum、runner result envelope 或
  plan provider contract。
- 需要允许 raw vendor payload、adapter diagnostics、detector private state、free-text narrative、
  broker evidence 或 unresolved refs 进入 core M1 contracts。
- 需要让 raw real M1 candles 直接生成 executable `TradingPlan`、`TradeCandidate`、`RiskDecision`
  或 `OrderIntent`。

## 5. CCR-0002: Define ExecutionReport and paper-sim fill boundary

Status: Accepted

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-26`, `INN-27`, `INN-28`

### Request

定义 M1 paper-sim execution 的最小 contract，使 `OrderIntent` 可以通过 deterministic simulated fill 进入 `PositionState` 和 `TradeReview`，同时保留 future broker fill 的兼容空间。

本 CCR 只裁决跨 context contract，不实现 executor，不接 TV paper broker、live broker 或外部 broker API。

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
- `docs/ADR/006-execution-report-paper-sim-boundary.md`

影响不变量:

- `OrderIntent` 继续只表达内部订单意图，不表达成交。
- `ExecutionReport` / fill 成为 execution adapter 与 position lifecycle 之间的唯一成交事实。
- `PositionState` 不保存 broker 原始细节，只保存生命周期状态和对 execution event 的引用。
- `TradeReview` 必须能追溯到 plan、setup、candidate、risk、order、execution 和 position。

### Proposed Change

主架构师于 2026-05-01 裁决接受以下最小 contract。

#### ExecutionSource

```text
ExecutionSource
  "replay" | "paper_sim" | "broker"
```

语义:

- `replay`: legacy / historical replay helper 产生的 deterministic fill evidence，不代表 broker confirmation。
- `paper_sim`: internal deterministic paper-sim executor 产生的 simulated fill evidence。
- `broker`: future broker adapter projection，来源可以是 TV paper broker 或 live broker，但不得伪装成 `paper_sim`。

#### ExecutionReportStatus

```text
ExecutionReportStatus
  "accepted"
  "partially_filled"
  "filled"
  "cancelled"
  "rejected"
  "expired"
```

状态语义:

| Status | Meaning |
| --- | --- |
| `accepted` | execution boundary 接受了 `OrderIntent`，但尚无 fill。`accepted` 不等于 live broker confirmation，除非 `source="broker"` 且 `raw_ref` 指向 broker evidence。 |
| `partially_filled` | 已有一笔或多笔 fill，但累计数量小于 `OrderIntent.quantity`。M1 paper-sim 可不实现 partial，但字段为 future broker 预留。 |
| `filled` | `OrderIntent` 的 entry quantity 已完成 fill，可驱动 `PositionState.open`。 |
| `cancelled` | intent 已在 fill 前取消。M1 中不得打开 position。 |
| `rejected` | execution boundary 拒绝该 intent，必须记录 `rejection_reasons`。 |
| `expired` | intent 到期或 deterministic replay 窗口结束仍未 fill。不得打开 position。 |

#### ExecutionReport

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

Validation rules:

- `reported_at` 必须是 timezone-aware UTC `datetime`；`filled_at` 非空时也必须是 timezone-aware UTC `datetime`。
- `ExecutionReport.order_intent_id` 必须匹配 `OrderIntent.id`。
- `ExecutionReport.symbol` / `side` 必须匹配 `OrderIntent.symbol` / `side`。
- `status in {"filled", "partially_filled"}` 时，`filled_at`、`filled_quantity` 和 `avg_fill_price` 必须存在，且 `filled_quantity > 0`。
- `status="filled"` 时，M1 entry fill 的 `filled_quantity` 必须等于 `OrderIntent.quantity`。
- `status="partially_filled"` 时，`filled_quantity` 必须大于 `0` 且小于 `OrderIntent.quantity`。
- `status in {"accepted", "cancelled", "rejected", "expired"}` 时，M1 不允许携带 fill；`filled_at`、`filled_quantity`、`avg_fill_price` 必须为 `None`。
- `status="rejected"` 时，`rejection_reasons` 不得为空。
- `source in {"replay", "paper_sim"}` 时，`raw_ref` 不能指向 live broker confirmation；如记录内部 event，只能使用 `context="execution"` 的 `EntityRef`。
- `source="broker"` 时，`raw_ref` 可以指向 adapter-visible `BrokerOrder` / broker event projection，但不得让 adapter 私有对象进入 `PositionState`。

引用关系:

- `ExecutionReport` 引用 `OrderIntent`，不直接引用 `TradeCandidate` 或 `RiskDecision`；这些通过 `OrderIntent.candidate_id` 和 `OrderIntent.risk_decision_id` 追溯。
- `PositionState.order_intent_id` 保持不变。由 `ExecutionReport` 驱动 open / partial / close 的 `PositionState.lifecycle_events` 必须包含 `EntityRef(kind="execution_report", context="execution", id=ExecutionReport.id)`。
- `PositionState.avg_entry_price` 必须来自 entry fill 的 `avg_fill_price`，不能重新使用 `OrderIntent.entry_price` 伪造成交。
- `TradeReview` 在 paper-sim / broker path 中通过 `position_state_id -> PositionState.lifecycle_events` 追溯 `ExecutionReport`；本 CCR 不新增 `TradeReview` 字段。

禁止路径:

- `ExecutionReport.status` 不得替代 `OrderIntent.status`。
- 未经 approved `RiskDecision` 的 `OrderIntent` 不得进入 fill。
- replay / paper-sim fill 不得伪装成 live broker confirmation。
- `PositionState.open` 不得绕过 filled `ExecutionReport`。
- `PositionState` 不得保存 broker 原始 response、DOM text、adapter raw dict 或 execution-only 字段。
- `OrderIntent` 不得新增 `filled_at`、`fill_price`、`broker_ref`、`slippage`、`fees` 等成交字段。
- `adapters/broker.models.Order` / `OrderResponse` 不得直接作为 M1 contract 暴露给 Trading Flow；只能投影成 `ExecutionReport`。

### Compatibility

该变更向后兼容现有 replay gate:

- 当前 `PositionState` helper 可以继续支持无 `ExecutionReport` 的 legacy replay skeleton。
- Unicorn / OTE lifecycle replay gate 不需要因本 CCR 立即改写。
- `INN-27` 的 paper-sim gate 必须使用 accepted `ExecutionReport` contract，不得沿用 legacy helper 直接 open position。
- 现有 `adapters/broker.models.Order` 可继续作为 adapter-local broker order model；future broker integration 只需新增 projection 到 `ExecutionReport`，不要求改 adapter protocol。
- `INN-25` 已完成 deterministic replay data source；`INN-27` 已按本 contract 完成 internal paper-sim execution。

### Test Plan

- unit tests:
  - approved `RiskDecision` + `OrderIntent.ready` 可以产生 `ExecutionReport.filled`。
  - rejected / needs_review `RiskDecision` 不得产生 filled report。
  - `OrderIntent.rejected` / `cancelled` / `draft` 不得产生 filled report 或 open position。
  - `accepted` / `cancelled` / `expired` report 不得打开 `PositionState`。
  - filled / partially filled report 的 `filled_quantity`、`avg_fill_price`、`filled_at` 校验一致。
  - `PositionState.lifecycle_events` 包含 `execution_report` ref。
- acceptance tests:
  - Unicorn / OTE paper-sim replay gate 增加 `[execution]` 阶段。
  - `[execution]` 后续失败不能归咎到 `[order]`，除非 `OrderIntent` / `RiskDecision` traceability 本身断开。
- traceability tests:
  - `TradeReview` 可追溯 `ExecutionReport`、`OrderIntent`、`RiskDecision`、`TradeCandidate`、`SetupDecision`、`TradingPlan`。
  - paper-sim `source` 不被误标为 `broker`。

### Decision

Accepted by 主架构师 on 2026-05-01.

裁决边界:

- `ExecutionReport` 是独立 execution context contract；`OrderIntent` 继续只表达内部订单意图，`ExecutionReport.status` 不替代 `OrderIntent.status`。
- M1 最小字段采用本 CCR 的 `ExecutionReport` 字段，不引入独立 `ExecutionFill` contract。
- `accepted` 只是 execution adapter / paper executor 接受，不足以打开 `PositionState`。
- 只有 `filled` / `partially_filled` 且有 `filled_at`、`filled_quantity`、`avg_fill_price` 才能驱动 open / partial position。
- `INN-27` 只能使用 `source in {"replay", "paper_sim"}`；`broker` 仅作 future compatibility，不接外部 broker。
- `PositionState` 在 `INN-26` 不新增字段；paper-sim 路径通过 `lifecycle_events` 追加 `EntityRef(kind="execution_report", context="execution", id=report_id)` 建立追溯。
- 禁止把 fill price、slippage、fees、broker ack 塞进 `OrderIntent` 或绕过 approved `RiskDecision`。

## 6. CCR-0003: Broker adapter projection into ExecutionReport

Status: Accepted

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-32`, future broker adapter implementation issue

### Request

裁决 future TV paper broker、internal paper broker adapter 或 external broker adapter 如何进入 M1 accepted `ExecutionReport` contract。

本 CCR 只定义 projection boundary，不实现 broker adapter，不接 TradingView paper broker、Tradovate、live broker 或任何外部 API，也不处理 token、secret、账号权限或真实订单。

### Reason

`CCR-0002` 已接受 `ExecutionReport`，并预留 `source="broker"`。但现有 adapter-local broker models 已包含 `Order`、`OrderResponse`、broker state machine、`raw` payload、DOM / UI 自动化结果和未来 native broker IDs。如果 implementation Agent 直接把这些模型暴露给 Trading Flow，或把 raw broker response 写入 `OrderIntent`、`PositionState`、`TradeReview`，会破坏 M1 主链路边界。

本 CCR 需要回答两个问题：

- 当前 `ExecutionReport.source="broker"` 是否足够。
- broker raw payload / broker order state 如何被引用，而不是泄露到 contract-facing models。

### Impact

影响 bounded contexts:

- Execution Adapter
- Order
- Position Management
- Review
- QA / Replay

影响文件和测试:

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`
- `docs/ADR/007-broker-execution-projection-boundary.md`
- future `src/ict_trader/adapters/broker/` implementation tests
- future projection tests around `src/ict_trader/execution_engine/`

影响不变量:

- `OrderIntent` 继续只表达 internal order intent，不保存 broker ack、native broker order id、fill price、fee、slippage 或 raw response。
- `ExecutionReport` 继续是进入 `PositionState` 的唯一 execution fact。
- `PositionState` / `TradeReview` 不保存 broker raw payload、DOM text、adapter dict 或 broker state machine。
- Trading Flow 不能依赖 `adapters/broker.models.Order`、`OrderResponse`、broker native status 或 adapter-private event。

### Proposed Change

Architecture Lead 于 2026-05-02 接受最小 broker projection boundary。

#### Decision Summary

现有 `ExecutionReport.source="broker"` 足够承载 M1 future broker projection；`ExecutionReport` 在 M1 不新增字段。

future broker adapter 可以在 adapter-local 层保留 broker order / response / event / raw payload / native ID，但进入 M1 主链路前必须投影为 contract-visible `ExecutionReport`。Trading Flow、Position Management 和 Review 只能消费 `ExecutionReport` 及其 `EntityRef`，不能读取 adapter-local broker models。

#### Projection Boundary

```text
OrderIntent + RiskDecision
  -> adapter-local BrokerOrder / OrderResponse / BrokerEvent
  -> ExecutionReport(source="broker")
  -> PositionState
  -> TradeReview
```

Rules:

- `OrderIntent` 只有在 `RiskDecision.status="approved"` 且 `OrderIntent.status in {"ready", "submitted"}` 时才能进入 broker adapter projection path。
- Adapter-local models 可以存在于 `src/ict_trader/adapters/broker/` 或 future broker-specific package 内，但不得成为 M1 contract-facing API。
- `ExecutionReport` 是 broker adapter 对 M1 core 的唯一回报对象。
- M1 consumer 只能根据 `ExecutionReport.status`、fill fields、`rejection_reasons` 和 `raw_ref` 做 traceability，不得解析 broker-native status。
- Future streaming order event、multi-fill ledger、replace / OCO / bracket lifecycle 或 broker account sync 需要独立 CCR；不得在 implementation issue 中私加字段。

#### Field Mapping

| `ExecutionReport` field | Broker projection rule |
| --- | --- |
| `id` | M1 projection report UUID，由 execution / projection layer 生成。 |
| `order_intent_id` | 必须等于来源 `OrderIntent.id`。 |
| `symbol` / `side` | 必须等于来源 `OrderIntent.symbol` / `OrderIntent.side`，不得使用 broker raw payload 覆盖。 |
| `status` | 由 adapter-local broker state 投影到 accepted `ExecutionReportStatus`，见下表。 |
| `source` | 必须为 `broker`。TV paper broker、Tradovate 或 future broker 都不得伪装成 `paper_sim`。 |
| `reported_at` | projection 生成或 broker event 被确认的 UTC aware `datetime`。 |
| `filled_at` | 仅 `filled` / `partially_filled` 可填写，必须来自 broker fill evidence。 |
| `filled_quantity` | 仅 `filled` / `partially_filled` 可填写；`filled` 必须等于 M1 entry quantity，partial 规则沿用 `CCR-0002`。 |
| `avg_fill_price` | 仅 `filled` / `partially_filled` 可填写，必须来自 broker fill evidence 或 adapter 明确计算出的 average fill。 |
| `fees` / `slippage` | 仅有 broker evidence 或 adapter deterministic calculation 时填写；缺失用 `None`，不得猜测。 |
| `rejection_reasons` | `rejected` 必填；应使用 contract-readable reason，不嵌入 raw payload。 |
| `raw_ref` | `source="broker"` 必填，指向 adapter-local sanitized evidence record，不能直接内嵌 raw broker payload。 |

#### Status Mapping

| Adapter-local evidence | `ExecutionReport.status` | Notes |
| --- | --- | --- |
| adapter validation failure、broker explicit reject、`OrderResponse.accepted=False` | `rejected` | `rejection_reasons` 必填。 |
| broker / adapter accepted submission but no fill evidence yet | `accepted` | 不足以打开 `PositionState`；TV UI click accepted 不等于 fill。 |
| broker order confirmed / resting, no fill yet | `accepted` | M1 不新增 `confirmed` status；order-resting 细节留在 adapter-local evidence。 |
| cumulative fill quantity `> 0` 且 `< OrderIntent.quantity` | `partially_filled` | M1 consumer 可进入 `PositionState.partial`；multi-fill ledger 后置。 |
| cumulative entry fill quantity `== OrderIntent.quantity` | `filled` | 可驱动 `PositionState.open`。 |
| broker confirms cancel before fill | `cancelled` | 不得打开 position。 |
| time-in-force / execution window expired without fill | `expired` | 不得打开 position。 |
| transport error or ambiguous broker state | no fill projection; or `rejected` / `expired` only when adapter has enough evidence | 不得投影为 `filled`；若需要 `unknown` / reconciliation state，必须走 future CCR。 |

#### Raw Payload Reference Rules

- `source="broker"` 的 `ExecutionReport.raw_ref` 必须存在。
- `raw_ref.context` 使用 `broker_adapter`，或使用 future CCR / ADR 明确接受的 broker adapter evidence context。
- `raw_ref.kind` 使用稳定 projection evidence 名称，例如 `broker_submission`、`broker_order`、`broker_order_event`、`broker_fill`、`broker_rejection`。
- `raw_ref.id` 是 adapter-local sanitized evidence record 的 UUID；broker-native order id、account id、DOM selector、raw response dict 或 raw text 不进入 `EntityRef` 字段。
- Raw payload 可以留在 adapter-local log / evidence store，但 M1 core 只能保存 `raw_ref`。如果未来需要长期审计存储格式，另开 ADR / CCR。

#### Error State Rules

- explicit broker rejection 使用 `status="rejected"`，并记录 human-readable `rejection_reasons`。
- no fill before order validity window 使用 `status="expired"`。
- broker cancel confirmation 使用 `status="cancelled"`。
- connection failure、poll timeout、DOM ambiguity 或 native API timeout 不得被伪造成 fill；若 adapter 无法确认终态，应 fail closed，并在 future implementation issue 中记录 adapter-local diagnostic，不进入 `PositionState.open`。

#### Future Broker Adapter Activation Gate

任何后续 broker adapter implementation issue 只有在以下条件同时满足后才能从 backlog 提升：

- `CCR-0003` / ADR-007 已合入主分支。
- issue 明确 owner、branch、write scope、forbidden scope 和 target broker stage。
- 首个实现必须先用 fake / local adapter evidence 测试 projection，不接真实账户、token、secret 或 live order。
- tests 必须覆盖 `OrderIntent + RiskDecision` gate、status mapping、`raw_ref` 必填、raw payload 不泄露、`PositionState` 只由 filled / partially filled `ExecutionReport` 驱动。
- 若 implementation 发现需要 `unknown`、native broker id、multi-fill ledger、order replace、OCO / bracket state 或 account sync 字段，必须先提交新的 CCR。

### Compatibility

该变更向后兼容当前 M1:

- 不新增 `ExecutionReport` 字段，不修改 production execution / broker / trade manager 代码。
- `source="paper_sim"` gates 保持现状，`DeterministicPaperSimExecutor` 语义不变。
- `source="replay"` / `source="paper_sim"` 的 `raw_ref` 规则沿用 `CCR-0002`。
- 现有 `adapters/broker.models.Order` / `OrderResponse` 可以继续作为 adapter-local model，但 future M1 core 不得直接依赖它们。
- `PositionState` / `TradeReview` 不新增字段，继续通过 `PositionState.lifecycle_events` 追溯 `ExecutionReport`。

### Test Plan

Future broker adapter implementation issue 必须新增或调整:

- projection unit tests:
  - approved `RiskDecision` + `OrderIntent.ready/submitted` 才能进入 broker projection path。
  - adapter validation reject / broker reject -> `ExecutionReport.status="rejected"`，且 `rejection_reasons` 非空。
  - adapter accepted / confirmed without fill -> `accepted`，不打开 `PositionState`。
  - partial / full fill -> `partially_filled` / `filled`，fill fields 与 `OrderIntent.quantity` 一致。
  - cancel / expiry -> `cancelled` / `expired`，不携带 fill fields。
  - `source="broker"` report 必须有 `raw_ref`，且 `raw_ref.context="broker_adapter"` 或 accepted equivalent。
- leak guard tests:
  - `OrderIntent` 不出现 broker ack、native broker order id、raw dict、fee、slippage 或 fill fields。
  - `PositionState` 不出现 broker raw response、DOM text、adapter state machine 或 native broker IDs。
  - `TradeReview` 只通过 position lifecycle trace `ExecutionReport`，不直接保存 broker payload。
- acceptance / readiness:
  - 在接任何真实外部 broker 前，先以 fake adapter evidence 跑通 broker projection -> `ExecutionReport` -> `PositionState` 的 local gate。

### Decision

Accepted by Architecture Lead on 2026-05-02 for user / `Main Session Codex` review.

裁决边界:

- `ExecutionReport.source="broker"` 足够，M1 不新增 broker-specific contract fields。
- `raw_ref` 是 broker raw / native evidence 的唯一 contract-visible 引用；raw payload 不得进入 `OrderIntent`、`PositionState` 或 `TradeReview`。
- `adapters/broker.models.Order`、`OrderResponse`、native broker state machine 和 DOM / API payload 都是 adapter-local，不是 M1 core contract。
- Future broker adapter implementation issue 仍保持独立 activation gate；本 CCR 不授权接 TV paper broker、Tradovate、live broker、外部 API、token、secret 或真实订单。
- 若 future implementation 需要更细状态或多笔成交 ledger，必须提交新的 CCR，不能在 adapter issue 中私加字段。

## 7. CCR-0004: Instrument registry and session calendar for multi-symbol detector defaults

Status: Proposed

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-100`, `INN-102`, `INN-103`, `INN-105`

### Request

为多品种 closed-bar detector / snapshot path 定义 contract-facing instrument registry 与 session calendar 输入边界，使 `tick_size`、session gap、holiday gap、maintenance break 和 contract rollover boundary 不再由 Market Structure layer 使用 price heuristics 或 timestamp heuristics 猜测。

本 CCR 不要求 Structure layer 实现 data source、raw CSV fixture、risk/order/broker/live adapter，也不要求接入 tick/intrabar 数据。

### Reason

`INN-100` 审查发现当前 Structure stack 没有 NQ/MNQ symbol hard-code，也不使用 point value；但存在两个 contract 缺口：

- `M1DetectorStackConfig.tick_size` 若未显式传入，会从 observed OHLC price increments 推断。该推断对 NQ/ES/MNQ/MES 等常见 0.25 tick 数据通常可用，但对 `YM/MYM`、`GC/MGC`、`SI/SIL`、`CL/MCL` 或低波动切片可能过宽或过窄。
- 合法 session / holiday / maintenance / rollover gap 与缺失 bar gap 在 detector 输入中形态相同。Structure layer 只能检查单 symbol/timeframe、closed、UTC、排序、去重，不能自行判断哪个 gap 合法。

如果没有 registry/calendar contract，Structure layer 只能保留 fail-closed 默认，或要求调用方显式传入 local detector config；这不足以成为多品种默认行为。

### Impact

影响 bounded contexts:

- Market Data
- Market Structure Detector
- Market State
- QA / Replay

影响文件和测试:

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `docs/m1/acceptance_scenarios.md`
- future data/session calendar provider
- future detector-backed snapshot provider tests
- future ES/YM/GC/SI/CL replay gates

影响不变量:

- Market Structure 继续只输出客观 detector events，不生成 setup / plan / risk / order。
- `Candle` / `CandleSeries` 是否新增字段需要由 Architecture Lead 裁决；Structure Agent 不私加。
- Unknown timestamp gap 继续 fail closed，除非 data/session boundary 已经用 contract-visible metadata 解释。

### Proposed Change

新增或裁决一个最小 contract-facing metadata source。具体实现形态可以是 registry provider、
manifest extension、snapshot hydration config 或 Architecture Lead 后续裁决的等价 contract；但
contract 必须明确 owner 和消费者边界：

- Market Data / registry owner 负责 authoritative instrument metadata、calendar source、gap
  classification 和版本。
- Market Structure 只消费已解析的 `tick_size` 和已验证 gap policy，不从 symbol substring、
  price increments 或 raw timestamps 猜测业务事实。
- Planning / Trading Flow / QA 只能消费 public contract 结果，不把 raw candles、dataset id 或
  instrument name 直接转成 plan / setup / risk / order evidence。

最小 accepted shape 建议如下：

```text
InstrumentMetadata
  symbol: str
  canonical_symbol: str
  root_symbol: str | None
  contract_month: str | None
  contract_family: str | None
  contract_size_tier: "mini" | "micro" | "standard" | None
  equivalent_parent_symbol: str | None
  tick_size: Decimal
  point_value: Decimal | None
  exchange: str | None
  session_calendar_id: str | None
  registry_version: str

SessionCalendar
  id: str
  version: str
  name: str
  timezone: str
  valid_gap_reasons: list["session_boundary" | "holiday" | "maintenance" | "rollover"]

GapClassification
  reason: "active_session_missing_bar" | "session_boundary" | "holiday" | "maintenance" | "rollover" | "unknown"
  calendar_id: str
  calendar_version: str
  rule_id: str | None
  from_ts_utc: datetime
  to_ts_utc: datetime

RolloverBoundary
  root_symbol: str
  from_contract: str
  to_contract: str
  boundary_start_utc: datetime
  boundary_end_utc: datetime
  calendar_id: str
  rule_id: str
```

字段语义：

- `symbol` 是当前 stream / dataset 使用的交易品种标识；`canonical_symbol` 是 registry 内稳定
  identity，不允许由 Structure 通过字符串截断推断。
- `root_symbol` 表达合约家族根，例如 `NQ` / `ES` / `YM`；`contract_month` 表达具体合约月份，
  如果 dataset 只提供 root-level sanitized symbol，必须明确为 `None` 或 fixture-local metadata。
- `contract_size_tier` 和 `equivalent_parent_symbol` 只表达 mini / micro 关系，不代表可自动互换。
  是否允许跨 mini / micro 复用 setup、risk 或 liquidity evidence 需要 future business decision；
  M1 默认不自动等价。
- `tick_size` 是 Structure detector 的唯一 tick granularity 来源。若缺失，除非调用方显式传入
  local override，否则 fail closed；不再把 observed OHLC increment inference 作为多品种默认。
- `point_value` 供 future Risk / Order sizing 使用，不进入 Structure detector 计算。
- `SessionCalendar` 必须 versioned，并给出 timezone 和可接受 gap reason。`GapClassification`
  必须来自该 calendar / registry boundary，而不是 snapshot / plan / flow / QA 猜测。
- `RolloverBoundary` 只解释 contract transition gap，不授权 automatic rollover trading、
  contract selection、broker order routing 或 live feed behavior。
- `reason="unknown"` 或 `reason="active_session_missing_bar"` 时，closed-bar stream 必须 fail
  closed at `[data]`；unknown policy 不是 warning，也不能被 Structure / Flow 降级为 pass。

### Compatibility

向后兼容当前 M1：

- 现有 `M1DetectorStackConfig.tick_size` 继续可作为 local explicit override。
- 默认 `require_contiguous_timestamps=True` 继续 fail closed unknown gaps。
- 本 CCR 未被接受前，Structure layer 不应把 symbol root parsing、exchange calendar 或 point value 逻辑硬编码到 detector。
- 本 CCR 未被接受前，`INN-103` / `INN-105` 只能实现现有 contract 内的 closed-bar envelope
  mapping、fail-closed guard、audit / blocker tests；不得提交 authoritative registry / calendar
  production code。

### Test Plan

若 CCR 被接受，需要新增：

- registry/provider unit tests：覆盖 `NQ`, `MNQ`, `ES`, `MES`, `YM`, `MYM`, `GC`, `MGC`, `SI`, `SIL`, `CL`, `MCL` 的 `tick_size`。
- session calendar tests：合法 session / holiday / maintenance / rollover gap 通过，缺失 active-session bar 失败。
- detector-backed snapshot tests：多品种 closed-bar 输入不依赖 symbol substring parsing，不硬编码 ES/YM fixture outcome。
- fail-closed tests：缺 registry 或未知 gap reason 时不进入 setup/risk/order。
- cross-context tests：`point_value` 不进入 Structure detector 计算；mini / micro relation 不被
  自动当成同一 contract；rollover boundary 只解释 gap，不改变 dataset symbol identity。

### Decision

Pending Architecture Lead / user decision.

`INN-102` recommendation: keep status `Proposed` until explicit decision, but treat the above as the
minimum acceptable decision shape. Accepting less than this leaves at least one of `tick_size`,
`point_value`, contract family, mini / micro relation, session gap classification, rollover boundary
or unknown gap policy ambiguous, which would let Structure / Data / QA reintroduce local guessing.

## 11. CCR-0005: HTF Authority — Confluence Engine 单一 HTF score owner + atom quality_flag 回补归属

Status: Proposed

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-155`, future `INN-155-C1`, `INN-155-C2`

### Request

裁决两件相关事：

1. **HTF Authority 归属**：HTF score（多周期 PDA 重叠 / Key Level proximity / Premium-Discount zone）由谁拥有 — 独立 HTFEngine 模块 vs ConfluenceEngine 内含 vs Narrative Aggregator 内含？
2. **atom `htf_aligned` / `at_htf_pda` 字段回补归属**：`pda_engine/models.py` 各 atom 已存在 `htf_aligned: bool | None = None  # Phase 7 Bias backfill` / `at_htf_pda: bool | None = None  # Phase 5 Confluence backfill` 字段（codex 时期占位），但 v0 阶段未实施；现需要锁定回补 owner 与回补路径（in-memory vs Redis pubsub）。

本 CCR 与 `docs/m2/confluence_layer_contract.md` v0.2 升级（INN-155）配套；spec PR (`[M2][confluence-spec] v0.2`) 已落 §2C / §6.5 / §17.2 章节，本 CCR 锁 contract-level 决议。

### Reason

Patrick 2026-05-06 22:30 CST 决断锁 ICT 框架"位置 > 事件 > 叙事 > 几何 > 时间上下文"权重顺序 + 7 维 weighted Confluence 评分。HTF score 是位置维度（最高优先级 0.30 group weight）的核心组成；如何归属影响：

- 独立 HTFEngine：与 narrative aggregator (4-tier weekly+daily+session+intraday) 职责重叠；下游 caller 需要 HTFEngine + ConfluenceEngine + Narrative Aggregator 三重调用，复杂度高
- ConfluenceEngine 内含：复用 narrative aggregator 输出（dol_hierarchy + engine_versions），caller 单次 `ConfluenceEngine.score()` 拿全集；HTF score 透出为 ConfluenceScore.subscores 中 LocationGroup 3 维（htf_pda_overlap / key_level_proximity / pd_zone）
- Narrative Aggregator 内含：违背 aggregator "纯方向 / DOL / profile 聚合，不打分" 不变量

atom quality_flag 回补：

- codex 时期标 "Phase 5/7 backfill"（注释挂 `pda_engine/models.py:107 / :316 / :470 / :610 / :766 / ...`）但实施未落地；v0 spec §1.3.11 锁 ConfluenceEngine 不写回 snapshot（防止边界泄漏）
- v0.2 升级要求 atom 含 HTF aligned 信号供下游 setup_engine / risk 消费；继续 None 等于永远不实施
- 写回路径选择影响 v4 drop-Redis directive（不能引入新 Redis pubsub）

### Impact

影响 bounded contexts:

- Confluence Engine (M2 §6.5 / §2C)
- Market Structure Detector (atom field semantics)
- Narrative producer (Bias engine, M2 §3.2-§7)
- Setup Context (consumer of atom HTF flags)
- Risk Context (consumer of atom HTF flags via candidate evidence)

影响文件和测试:

- `docs/m2/confluence_layer_contract.md` (v0.2 已 in-place 升级，本 CCR 同 PR 落)
- `docs/m2/bias_layer_contract.md` (consumer-side 引用 — narrative.dol_hierarchy / engine_versions 字段已 spec)
- `config/confluence_weights.yaml` (新建，本 PR 同 commit 落)
- future `src/ict_trader/confluence_engine/engine.py` (v0.2 EXEC C1 落)
- future `src/ict_trader/confluence_engine/calculators/htf_pda_overlap.py` / `key_level_proximity.py` / `pd_zone.py` (v0.2 EXEC C1 落)
- future `tests/unit/confluence_engine/test_atom_backfill.py` (v0.2 EXEC C1 落)
- future `tests/integration/test_confluence_v02_e2e.py` (v0.2 EXEC C2 落)
- `pda_engine/models.py` 各 atom 既存 `htf_aligned` / `at_htf_pda` 字段注释更新（"Phase 5/7 backfill" → "ConfluenceEngine v0.2+ backfill, see docs/m2/confluence_layer_contract.md §6.5"）

影响不变量:

- `docs/m2/confluence_layer_contract.md` v0 §1.3.11 "No write-back to snapshot / setup" — partial supersede（仅允许写 atom 2 字段，其余仍禁止）
- HTF score 单一 owner 不变量（其它 engine 不允许重新计算 HTF score）

### Proposed Change

#### A. HTF Authority — ConfluenceEngine 内含

锁定 **ConfluenceEngine 是 HTF score 单一 owner**：

- 不新建独立 `src/ict_trader/htf_engine/` 模块
- HTF score 由 ConfluenceEngine LocationGroup 3 outer 维度（`htf_pda_overlap` / `key_level_proximity` / `pd_zone`）实施，per `confluence_layer_contract.md` v0.2 §2A.2 / §4A.1-§4A.3
- ConfluenceScore 通过 `subscores` 暴露 LocationGroup 3 维 + `htf_authority_evidence` dict 记录每维实际看了哪些 narrative-derived HTF entity / atom（per §2C.3）
- 下游 setup / risk / order **不允许**直接消费 narrative 或 active_events 重算 HTF score；只能从 ConfluenceScore frozen 实体反查（per §2A.5 不变量 #17）

#### B. atom quality_flag 回补 — ConfluenceEngine ownership

锁定 **ConfluenceEngine 是 atom `htf_aligned` / `at_htf_pda` 字段回补单一 owner**：

- 回补由 `ConfluenceEngine.score()` 同 sync call 内完成（per `confluence_layer_contract.md` v0.2 §6.5）
- 回补路径 = **in-memory mutation**（直接 mutate atom 实例，atom dataclass mutable）；**不**走 Redis pubsub（per v4 drop-Redis directive）
- 回补阈值由 `config/confluence_weights.yaml.quality_flag_backfill:` 段 yaml-driven（default：`htf_aligned_threshold=0.6` / `at_htf_pda_when_overlap_count_ge=2`）；阈值变更不需 CCR（per §17.5 不需 CCR 增量空间）
- 同 snapshot 多次 score 必须 idempotent（写入相同 bool）；first-write-wins 兜底防 race
- 回补**不**写新 audit_log（已在 ConfluenceScore.htf_authority_evidence frozen 实体体现）

#### C. §1.3.11 不变量 partial supersede

`docs/m2/confluence_layer_contract.md` v0 §1.3.11 "Confluence Engine **不写**任何回 MarketStateSnapshot / Setup / SetupDecision" 在 v0.2 partial supersede：

> v0.2：Confluence Engine 仅允许写 `MarketStructureEvent` / atom 实例的 `htf_aligned` / `at_htf_pda` 两个字段；其余 snapshot / setup / decision 字段仍**不**允许写。

#### D. atom 字段注释更新

`pda_engine/models.py` 各 atom 内 `htf_aligned` / `at_htf_pda` 字段的"Phase 5/7 backfill"注释更新为：

```python
htf_aligned: bool | None = None  # ConfluenceEngine v0.2+ backfill (see docs/m2/confluence_layer_contract.md §6.5)
at_htf_pda: bool | None = None   # ConfluenceEngine v0.2+ backfill (see docs/m2/confluence_layer_contract.md §6.5)
```

注释更新由 v0.2 EXEC C1（FLOW Agent）在实施时同 PR 落，**不**算 contract 变更（仅 docstring）。

### Compatibility

向后兼容当前 M1 / v0：

- `ExecutionReport` / `OrderIntent` / `TradingPlan` / `MarketNarrative` 等核心 contract 字段**不**变
- `TradeCandidate.confluence_score: Decimal | None` 字段保持原义（0..1 归一化分数）；tier 由 caller 持 ConfluenceScore 实体读取，**不**新增 candidate 字段
- v0 frozen `ConfluenceScore`（如已有历史 score）不重算（per `docs/m2/confluence_layer_contract.md` v0 §13.3 frozen invariant）；v0.2 EXEC 落地后新 score 用 v0.2 schema
- `config/confluence.yaml` (v0) 归档 `.bak`；`config/confluence_weights.yaml` (v0.2) 新建 — yaml schema 完全重写，无 yaml-level 兼容性
- atom `htf_aligned` / `at_htf_pda` 字段在 v0 阶段一直 None，v0.2 后才有 backfill 值；下游消费方（如有）仍兼容 None 语义（`bool | None` 既存类型不变）

### Test Plan

v0.2 EXEC C1 落：

- unit tests:
  - `ConfluenceEngine.score()` 在 score 出口后回补 atom `htf_aligned` / `at_htf_pda` 到 active_events
  - 同 snapshot 多次 score idempotent（同 atom 多次写相同值）
  - bias_alignment subscore < 0.6 → atom.htf_aligned = False；≥ 0.6 → True
  - htf_pda_overlap_count >= 2 → atom.at_htf_pda = True；< 2 → False
  - bias_alignment subscore=None → atom.htf_aligned 保持 None（不强制写 False）
  - `quality_flag_backfill.enabled=False` → 不回补（atom 保持原状）
- integration tests:
  - end-to-end pipeline (Setup → Confluence → entry_engine.candidates) atom backfill 端到端断言（builder 看到 backfilled atom）
  - acceptance：multi-setup same-snapshot scenario 验证 atom backfill 一致性

### Decision

Pending Architecture Lead / Main Session Claude / user decision.

`INN-155` (LEAD) recommendation: Accept；理由：

- ConfluenceEngine 内含 HTF score 是 v0.2 升级的核心组件，独立 HTFEngine 与 narrative aggregator 职责重叠且增加 caller 复杂度；v0.2 7 维 + LocationGroup 3 outer 已在 spec 中物理化 HTF score
- atom backfill 由 ConfluenceEngine ownership 是最小代价（confluence 已读 narrative + active_events 全集）；in-memory mutation 路径对齐 v4 drop-Redis directive
- §1.3.11 partial supersede 仅放宽 2 字段写权限，其余仍锁；boundary 防漏明确（per `confluence_layer_contract.md` v0.2 §6.5.4）

如不 Accept，confluence v0.2 spec PR review 应同步标 v0.2 §2C / §6.5 / §17.2 章节为 Pending；EXEC C1 / C2 issue 不得开启。

---

## 8. Deferred Questions

以下问题不是已提出的变更，只是后续实现可能触发 CCR 的观察点：

- `MarketStateSnapshot.recent_candles` 的最大窗口长度是否需要 contract 固定。
- legacy `entry_engine.Setup` 是继续保留兼容名，还是迁移为 `TradeCandidate`。
- `OrderIntent` 是否需要在 M1 明确 bracket order / OCO 结构。
- `PositionState.lifecycle_events` 是否需要固定 event kind / status 词表。
- `TradeReview.plan_adherence` 是否需要从自由文本收敛为 enum。
- `INN-22` 如发现 OTE 需要 `TradingPlan` 或 `MarketStateSnapshot` 新字段，必须先提出 CCR，不得在 OTE flow 中私加 contract。
