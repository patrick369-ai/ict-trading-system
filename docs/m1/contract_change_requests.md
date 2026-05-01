# M1 Contract Change Requests

Date: 2026-05-01

Status: Draft v0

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

当前没有 open CCR。

## 5. Deferred Questions

以下问题不是已提出的变更，只是后续实现可能触发 CCR 的观察点：

- `MarketStateSnapshot.recent_candles` 的最大窗口长度是否需要 contract 固定。
- legacy `entry_engine.Setup` 是继续保留兼容名，还是迁移为 `TradeCandidate`。
- `OrderIntent` 是否需要在 M1 明确 bracket order / OCO 结构。
- `PositionState.lifecycle_events` 是否需要固定 event kind / status 词表。
- 是否需要在 `PositionState` 前新增独立 `ExecutionReport` contract，避免把 broker / replay fill 语义塞进 `OrderIntent`。
- `TradeReview.plan_adherence` 是否需要从自由文本收敛为 enum。
- `INN-22` 如发现 OTE 需要 `TradingPlan` 或 `MarketStateSnapshot` 新字段，必须先提出 CCR，不得在 OTE flow 中私加 contract。
