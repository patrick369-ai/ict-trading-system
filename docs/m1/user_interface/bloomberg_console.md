# M1 Bloomberg Console Design

Date: 2026-05-03 23:00:25 CST

Issue: `INN-62`

Activity Actor: `ict-architecture-lead`

Status: Draft v0 for UI read-model and static console prototype

## 1. Scope

本文定义 Bloomberg 风格 DataOverview Console 的 M1 设计口径、交易观测指标和前端 read-model。它不是 M1 交易内核 contract，不改变 `MarketStateSnapshot`、`TradingPlan`、`TradeCandidate`、`RiskDecision`、`OrderIntent`、`ExecutionReport`、`PositionState` 或 `TradeReview` 的现有语义。

Console 只能消费由后端 projection 层整理出的 `M1DashboardState`。如果后续发现 UI 需要新增 core contract 字段，必须先提交 CCR，不允许为了 dashboard 展示直接改交易主链路。

## 2. Console Layout

Bloomberg 风格的第一版 Console 采用高密度单屏工作台：

| Region | Purpose | Source |
| --- | --- | --- |
| Function Bar | symbol、mode、clock、account、latency、boundary | system status / session metadata |
| KPI Strip | account、PnL、risk limit、margin、open heat | account projection / paper-sim or broker projection |
| Market State | latest price、timeframe orderflow、active PDA/liquidity/structure events | `MarketStateSnapshot` projection |
| Narrative / Plan | `WeeklyProfile`、`DailyProfile`、`SessionState`、`MarketRegime`、bias、DOL | `MarketNarrative` / `TradingPlan` projection |
| Setup Matrix | Unicorn / OTE readiness、killzone attribution、confluence | `SetupDecision` / `TradeCandidate` projection |
| Risk / Execution | risk approval、order intent、execution report、position state | `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` |
| PnL / Performance | day/week/month PnL、R multiple、PF、expectancy、drawdown | `TradeReview` / account projection |
| Blotter / Alerts | fills、trade reviews、warnings、offline boundary alerts | execution / review / replay observability |

## 3. Must Metrics

这些指标是第一版 Console 的必需项。没有真实 broker 或 live data 授权时，字段仍可由 replay、internal paper-sim 或 fake broker projection 填充；UI 必须明确显示 source boundary。

| Category | Metric | Field | Calculation / Definition | Primary Source |
| --- | --- | --- | --- | --- |
| Account | Net Liquidation Value | `account.net_liquidation_value` | account equity + open position marked value | account projection |
| Account | Day PnL | `account.day_pnl.realized`, `account.day_pnl.unrealized` | realized + unrealized PnL for current trading day | execution / position projection |
| Account | Period PnL | `performance.period_pnl` | D/W/M/Q/Y realized + unrealized PnL buckets | trade review ledger |
| Account | Buying Power | `account.buying_power` | available buying power or deterministic paper-sim allowance | account projection |
| Account | Margin Used % | `account.margin_used_pct` | used margin / available margin | account projection |
| Risk | Open Heat | `risk.open_heat_r` | sum of open position risk expressed in R | `PositionState` + risk budget |
| Risk | Per-trade Risk | `risk.per_trade_risk` | planned risk per active candidate / position | `RiskDecision` |
| Risk | Daily Loss Limit Usage | `risk.daily_loss_limit_pct_used` | abs(day loss) / allowed daily loss | risk budget |
| Risk | Current Drawdown | `risk.current_drawdown_pct` | current equity below prior equity high | equity curve |
| Risk | Max Drawdown | `risk.max_drawdown_pct` | peak-to-trough drawdown over selected range | equity curve |
| Risk | Trailing Drawdown | `risk.trailing_drawdown_pct_used` | prop-firm style trailing DD usage | account projection |
| Performance | Win Rate | `performance.win_rate` | winning trades / closed trades | `TradeReview` |
| Performance | Profit Factor | `performance.profit_factor` | gross win / gross loss | `TradeReview` |
| Performance | Expectancy | `performance.expectancy_r`, `performance.expectancy_value` | average R and value per trade | `TradeReview` |
| Performance | Average Win / Loss | `performance.average_win_r`, `performance.average_loss_r` | average realized R by result | `TradeReview` |
| Performance | Realized RR | `performance.realized_rr` | average win size / average loss size | `TradeReview` |
| Performance | Trade Count | `performance.trade_count` | closed trades in selected range | `TradeReview` |
| ICT Attribution | Setup Performance | `ict_attribution.setup_buckets` | N / WR / PF / expectancy by setup type | setup + review projection |
| ICT Attribution | Killzone Performance | `ict_attribution.killzone_buckets` | N / WR / PnL / expectancy by killzone | session state + review |
| ICT Attribution | HTF Bias Hit Rate | `ict_attribution.htf_bias_hit_rate` | narrative bias vs actual delivery outcome | narrative + review |
| ICT Attribution | Stop Hit Rate | `ict_attribution.stop_hit_rate` | stopped trades / trades, optionally by setup | position / review |
| Execution | Slippage Per Fill | `execution_quality.slippage_ticks` | fill price - intended price, in ticks | `ExecutionReport` |
| Execution | Commission / Fees | `execution_quality.fees` | execution fees and commission | execution projection |
| Execution | MAE / MFE | `execution_quality.mae_r`, `execution_quality.mfe_r` | max adverse / favorable excursion in R | position lifecycle |
| Position | Per-symbol Position | `positions[*]` | symbol, direction, contracts, average price, stop, target, R | `PositionState` |

## 4. Candidate Metrics

这些指标有价值，但建议等 replay / paper sample 足够后再进入默认首屏。

| Category | Candidate Metric | Reason |
| --- | --- | --- |
| Risk | Correlation-adjusted exposure | NQ / ES / YM 同向时需要合并风险口径，但 M1 尚未建立 portfolio correlation contract。 |
| Risk | Per-killzone risk budget usage | 可帮助限制 London / NY-AM 过度交易，依赖稳定 session attribution。 |
| Performance | Sharpe / Sortino / Calmar | 对日权益曲线有用，但早期样本少时容易误导。 |
| Performance | SQN / Kelly fraction | 适合作为研究统计，不适合作为自动 sizing 依据。 |
| ICT Attribution | PD Array reaction rate | 需要长期记录 FVG / OB / BPR / OTE 等触达与反应。 |
| ICT Attribution | Premium / Discount entry distribution | 对 OTE 和 dealing range 有价值，依赖更完整的 range projection。 |
| ICT Attribution | MSS confirmation lag | sweep 到 MSS 的 bar 数，可用于入场延迟校准。 |
| ICT Attribution | SMT reliability | 需要跨 symbol snapshot 和 review bucket。 |
| ICT Attribution | Confluence score vs outcome | 用于检验多因子评分是否真正增加 edge。 |
| Execution | Efficiency ratio | realized R / MFE R，用于衡量出场质量。 |
| Execution | Latency distribution | signal -> order -> execution 的毫秒链路，真实服务接入后再启用。 |
| Discipline | Override count | 记录人工干预自动系统次数，需单独 human action ledger。 |
| Discipline | Setup skip rate | setup confirmed 但未交易的比例，用于分析过滤逻辑。 |

## 5. Model Mapping

| UI Read-model Path | M1 Model / Context | Boundary Rule |
| --- | --- | --- |
| `market.snapshot_id` | `MarketStateSnapshot.id` | UI 不读取 detector private models。 |
| `market.active_events` | `MarketStructureEvent` projection | 只显示 snapshot-visible events。 |
| `plan.profile`, `plan.bias`, `plan.draw_on_liquidity` | `MarketNarrative` / `TradingPlan` | 不消费自由文本 LLM 输出。 |
| `setup_matrix[*]` | `SetupDecision` / `TradeCandidate` | setup readiness 不等于 order permission。 |
| `risk` | `RiskDecision` / `RiskBudget` | 所有 order 前必须显示 risk gate。 |
| `orders[*]` | `OrderIntent` | 只显示 intent 状态，不把它当 fill fact。 |
| `execution_reports[*]` | `ExecutionReport` | fill / reject / accepted 事实来自 execution context。 |
| `positions[*]` | `PositionState` | position 只能由 execution report 推动。 |
| `trade_blotter[*]` | `TradeReview` + execution trace | review 必须可追溯 plan / setup / risk / order / execution / position。 |
| `system_status.build_warnings` | replay / snapshot / projection warnings | warnings 必须显性展示，不能静默吞掉。 |

## 6. Alert Semantics

| Severity | UI Color | Trigger Examples |
| --- | --- | --- |
| `normal` | green / white | data fresh, risk within budget, setup observable but not armed |
| `watch` | cyan / amber | setup forming, killzone active, DOL near, plan accepted |
| `warn` | amber | data stale, drawdown usage above 50%, margin above 40%, unresolved snapshot warning |
| `critical` | red | daily loss limit near breach, trailing DD near breach, risk rejected, execution mismatch |

The Console must never hide `risk.rejected`, `execution_report.rejected`, `build_warnings`, stale data, or unauthorized live dependency status.

## 7. Refresh Cadence

M1 current state remains offline / deterministic unless separately authorized.

| Panel | Offline / Replay | Future Paper / Live Projection |
| --- | --- | --- |
| Account KPI | replay step | 1s |
| Positions | replay step | 250ms to 1s |
| Market State | replay step | per closed bar / tick projection |
| Setup / Plan | replay step | per snapshot / plan rebuild |
| Risk / Order / Execution | event-driven | event-driven |
| Blotter / Review | event-driven | event-driven |
| System Status | replay step | heartbeat 1s |

## 8. Delivered Files

- `docs/m1/user_interface/dashboard_state.schema.json`: `M1DashboardState` read-model schema.
- `docs/m1/user_interface/bloomberg_console.html`: standalone Bloomberg-style static prototype with embedded sample state.
- `docs/m1/user_interface/bloomberg_console.md`: design, metric口径 and boundary notes.
- `docs/m1/work_orders.md`: `INN-62` governance entry.

## 9. Next Implementation Boundary

Recommended next issue should be assigned by `Main Session Codex`, not auto-started by this Lead issue:

```text
[UI][PROJECTION] Build deterministic M1DashboardState projector from replay / paper-sim objects
```

Suggested write scope:

- `src/ict_trader/dashboard/`
- `tests/unit/dashboard/`
- optional fixture under `tests/fixtures/`

Forbidden scope:

- no live broker, no live feed, no external LLM call, no credentials
- no core contract change without CCR
- no order submission from dashboard state
