# Session Break: M1 Contract Baseline

Date: 2026-05-01

## 1. 当前状态

本次会话已从最新 session break 和 Multica 台账恢复上下文，并在独立治理分支上起草 M1 contract baseline。

当前分支：

```text
m1-inn-15-contracts
```

## 2. 已完成文档

新增：

- `docs/m1/contracts.md`
- `docs/m1/work_orders.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/model_landing_plan.md`

更新：

- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`

## 3. 关键决策

- M1 当前不直接在 `main` 开发。
- 当前本地分支命名使用 `m1-inn-XX-slug` hyphen form。
- `MarketStructureEvent` 是 detector layer 对外统一 event envelope。
- `MarketStateSnapshot` 是 setup / flow / replay 消费 detector 输出的唯一入口。
- `SetupDecision` 与 `TradeCandidate` 在 contract 中分开。
- `OrderIntent` 必须来自 `TradeCandidate + RiskDecision`。
- contract 变更统一进入 `docs/m1/contract_change_requests.md`。
- 代码落地顺序是 legacy detector output -> market_structure projection -> MarketStateSnapshot -> TradingPlan -> SetupDecision -> TradeCandidate -> RiskDecision -> OrderIntent。
- Multica workspace 已绑定 repo：`https://github.com/patrick369-ai/ict-trading-system.git`。
- `EventStatus` 已补 legacy `pda_engine` state mapping。
- `MarketStateSnapshot` 已补 ref-resolution invariant。

## 4. 下一步

建议下一步：

1. Review `docs/m1/contracts.md`。
2. Review `docs/m1/work_orders.md`。
3. 在 Multica 中同步 `INN-15` 和 `INN-16` 进展。
4. 通过 review 后启动 `INN-11` market_structure projection。
5. `INN-13` replay skeleton 可在 contract 稳定后并行。
6. `INN-14` trading flow 等 `MarketStateSnapshot` 初版稳定后启动。

## 5. 验证

已运行：

```text
git diff --check
```

结果：通过，无 whitespace error。
