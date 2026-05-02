# M1 Replay Runbook

Date: 2026-05-01

Status: Draft v2 through `INN-28`

本文记录 M1 replay gate 的常用运行方式、失败阶段定位和 Multica issue 状态恢复规则。
仓库文档是领域事实来源；Multica issue 只承载任务状态和交付沟通。

## 1. 必读约束

执行 M1 replay / QA 任务前必须先读：

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/agent_collaboration_model.md`
- `docs/m1/contracts.md`
- `docs/m1/acceptance_scenarios.md`
- 当前 issue 对应的 `docs/m1/work_orders.md` 条目

禁止为了让测试通过而改变领域命名、业务语义或跨 context contract。若验收场景需要
contract 变更，先提交 Contract Change Request。

## 2. Gate 命令

Unicorn detector -> snapshot gate:

```bash
pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py
```

Unicorn setup -> order gate:

```bash
pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py
```

Unicorn lifecycle gate:

```bash
pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py
```

OTE lifecycle gate:

```bash
pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py
```

Deterministic replay data hydration gate:

```bash
pytest tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
```

Paper-sim execution gate:

```bash
pytest tests/acceptance/test_m1_paper_sim_execution_gate.py
```

Fourth-batch planned gates:

Replay observability gate:

```bash
pytest tests/acceptance/test_m1_replay_observability_gate.py
```

全部 M1 acceptance gates:

```bash
pytest tests/acceptance
```

相关 focused 回归:

```bash
pytest tests/unit/trading_flow/test_ote_flow.py
pytest tests/unit/trading_flow/test_unicorn_flow.py
pytest tests/unit/trade_manager/test_lifecycle.py
pytest tests/unit/trade_manager/test_paper_sim_execution.py
pytest tests/unit/planning
```

## 3. 失败阶段定位

Replay acceptance 的断言消息必须带阶段前缀，便于定位责任边界。

| Prefix | 负责定位 |
| --- | --- |
| `[data]` | 本地 replay data source、fixture hydration、`Candle` / `CandleSeries` 输入是否确定性可复现。 |
| `[projection]` | detector output 是否投影成 contract-visible `MarketStructureEvent`。当前只用于 Unicorn detector gate。 |
| `[snapshot]` | replay fixture、`MarketStateSnapshot` build warning、snapshot-visible refs、required evidence。 |
| `[plan]` | `TradingPlan` 是否存在，方向、setup allow-list、session、`draw_on_liquidity` 是否可解析。 |
| `[setup]` | `SetupDecision` 是否 fail-closed 或 confirmed，evidence refs 是否可解析。 |
| `[risk]` | `RiskDecision` 状态、rejection reasons、position sizing。 |
| `[order]` | `OrderIntent` 是否只在 approved risk 后进入 `ready` / `submitted`。 |
| `[execution]` | `ExecutionReport` / simulated fill 是否只来自 approved ready `OrderIntent`，以及 fill 是否能追溯到 order 和 risk。第四批 `INN-27` 在 `CCR-0002` 后引入。 |
| `[position]` | `PositionState` lifecycle、open guard、时间字段和 `OrderIntent` traceability。 |
| `[review]` | `TradeReview` skeleton 的 plan / setup / candidate / risk / order / position 引用链。 |

定位原则：

- `[data]` 失败先检查 deterministic fixture source，不接外部数据源临时补洞。
- `[snapshot]` 失败先检查 `tests/fixtures/`，不要读取 legacy detector 私有结构补洞。
- `[plan]` 失败先检查 plan builder 或 fixture 的 `TradingPlan` 输入，不让 setup 直接读取 narrative 文本。
- `[setup]` 失败先检查 `setup_engine` 的 fail-closed 条件和 evidence refs。
- `[risk]` 失败先检查 `RiskBudget`、account equity、open positions 和 daily loss 输入。
- `[order]` 失败先检查 `RiskDecision` 与 `OrderIntent` traceability，不绕过 risk 生成 order。
- `[execution]` 失败先检查 accepted `ExecutionReport` contract 和 paper-sim executor，不把 fill 语义塞进 `OrderIntent`。
- `[position]` / `[review]` 失败先检查 `trade_manager` lifecycle helper，不新增 broker / paper execution contract。

### 3.1 Replay Observability Summary

`INN-28` 新增的观测面是 `ReplayAuditSummary`，由
`ict_trader.replay.build_replay_audit_summary(...)` 生成。它只汇总 acceptance
排障所需 trace，不改变任何交易对象或业务状态。

读取方式：

- `summary.stage_statuses()`：快速看每个阶段是否被 summary 捕获。
- `summary.stage("data").trace_ids`：读取 `replay_source_id`、`replay_scenario_id` 和 `candle_series_id`。
- `summary.stage("snapshot").subject_id` / `notes`：读取 `MarketStateSnapshot.id` 和 `build_warnings`。
- `summary.stage("plan").trace_ids`：读取 `TradingPlan.id`、allowed setup 和 direction。
- `summary.stage("setup").subject_status` / `trace_ids["candidate_id"]`：读取 `SetupDecision.status` 和 `TradeCandidate.id`。
- `summary.stage("risk").subject_status`：读取 `RiskDecision.status`。
- `summary.stage("order").subject_status`：读取 `OrderIntent.status`。
- `summary.stage("execution").subject_status`：paper-sim path 读取 `ExecutionReport.status`；legacy lifecycle path 应为 `not_applicable`。
- `summary.stage("position").subject_status`：读取 `PositionState.status`。
- `summary.stage("review").subject_id`：读取 `TradeReview.id`。

注意：`ReplayStageSummary.status` 只说明 observability summary 是否捕获阶段；真实业务状态在
`subject_status`。例如 `[risk]` 阶段可以被捕获为 `pass`，同时
`subject_status="rejected"`，这代表风控拒绝被正确追踪，不代表风控通过。

## 4. Deterministic Replay Data Source

`INN-25` 的本地行情来源是：

```text
tests/fixtures/replay_data/m1_replay_candles.json
```

公开 hydration path：

```text
LocalReplayCandleFixtureSource
  -> ReplayCandleFixture
  -> CandleSeries
  -> tests/fixtures/m1_unicorn_replay.py 或 tests/fixtures/m1_ote_replay.py
  -> MarketStructureEvent.raw_ref(candle_series)
  -> build_market_state_snapshot(...)
```

该 source 是本地 JSON fixture，不访问 TradingView、MCP、live feed、broker feed 或外部数据库。
Unicorn / OTE fixture builder 只能把它 hydrate 成 `CandleSeries` 和 snapshot-visible contract
对象，不得读取 legacy detector 私有状态绕过 `MarketStateSnapshot`。

## 5. Issue 启动与恢复

第四批启动 gate：

- `INN-25` deterministic replay data source 必须已合入并可运行。
- `CCR-0002` 必须 accepted。
- `INN-27` paper-sim execution gate 必须已有稳定 acceptance surface。
- 启动 `INN-28` 时只允许补 observability / runbook / acceptance 辅助断言，不触发外部 LLM、真实 broker、TV paper broker 或 metrics backend 工作。

启动 issue:

```bash
multica issue get <issue-id> --output json
multica issue status <issue-id> in_progress
multica issue comment list <issue-id> --output json
```

所有 Multica read 命令使用 `--output json`。如果仓库未 checkout，使用：

```bash
multica repo checkout https://github.com/patrick369-ai/ict-trading-system.git
```

完成时必须先发中文结果评论，再置为 review：

```bash
multica issue comment add <issue-id> --content "..."
multica issue status <issue-id> in_review
```

阻塞时必须说明 blocker 并置为 blocked：

```bash
multica issue comment add <issue-id> --content "..."
multica issue status <issue-id> blocked
```

若测试失败来自当前改动，保持 `in_progress` 并修复。若失败来自上游 contract 缺口，不能私改
contract；应提交 CCR 或在 issue 评论中说明 blocker。

## 6. 禁止事项

- 不修改 production flow 语义来迁就 replay 测试。
- 不读取 `pda_engine`、legacy detector 或 private model 结构作为 M1 主链路输入。
- 不让 detector、setup 或 legacy `Setup` 直接生成可提交订单。
- 不绕过 `RiskDecision` 创建 `ready` / `submitted` `OrderIntent`。
- 不接真实 broker、paper broker、外部行情源或新增 data ingestion pipeline。
- `INN-25` 已完成 deterministic replay data source；`INN-27` 不得在 `CCR-0002` contract 更新合入前启动。
- 外部 LLM narrative pipeline、TV paper broker、live broker 和 external market-data ingestion 继续后置到第四批之后。
- 不在 wrap-up、感谢或普通回复中使用 agent mention，避免触发无意义循环。
