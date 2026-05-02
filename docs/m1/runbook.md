# M1 Replay Runbook

Date: 2026-05-02

Status: Draft v4 through `INN-32`; broker projection readiness rules added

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

Broker projection contract review gate:

- `INN-32` / `CCR-0003` 是文档治理 gate，没有 broker adapter runtime command。
- Future broker adapter implementation issue 必须先新增 fake / local adapter projection tests，再接任何 real paper / live broker。

Replay observability gate:

```bash
pytest tests/acceptance/test_m1_replay_observability_gate.py
```

Structured narrative / plan gate:

```bash
pytest tests/acceptance/test_m1_structured_narrative_plan_gate.py
```

Fifth-batch planned local data gate, after the corresponding backlog issue is explicitly activated:

```bash
pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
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
| `[plan]` | `TradingPlanBuildResult.status`、`MarketNarrative`、`TradingPlan` 是否存在，方向、setup allow-list、session、`draw_on_liquidity` 是否可解析。 |
| `[setup]` | `SetupDecision` 是否 fail-closed 或 confirmed，evidence refs 是否可解析。 |
| `[risk]` | `RiskDecision` 状态、rejection reasons、position sizing。 |
| `[order]` | `OrderIntent` 是否只在 approved risk 后进入 `ready` / `submitted`。 |
| `[execution]` | `ExecutionReport` / simulated fill 是否只来自 approved ready `OrderIntent`，以及 fill 是否能追溯到 order 和 risk。第四批 `INN-27` 在 `CCR-0002` 后引入。 |
| `[position]` | `PositionState` lifecycle、open guard、时间字段和 `OrderIntent` traceability。 |
| `[review]` | `TradeReview` skeleton 的 plan / setup / candidate / risk / order / position 引用链。 |

定位原则：

- `[data]` 失败先检查 deterministic fixture source，不接外部数据源临时补洞。
- `[snapshot]` 失败先检查 `tests/fixtures/`，不要读取 legacy detector 私有结构补洞。
- `[plan]` 失败先检查 deterministic profile / narrative builder、`TradingPlanBuildResult.rejection_reasons` 或 fixture 的 `TradingPlan` 输入，不让 setup 直接读取 narrative 文本。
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

## 5. Local Historical Market Data Source

`INN-31` 的本地 historical ingestion 来源是：

```text
tests/fixtures/replay_data/local_historical_manifest.json
```

manifest v1 只允许本地 JSON / CSV candle files：

```text
LocalHistoricalCandleSource
  -> LocalHistoricalCandleDataset
  -> CandleSeries
  -> tests/fixtures/m1_unicorn_replay.py 或 tests/fixtures/m1_ote_replay.py
  -> MarketStructureEvent.raw_ref(candle_series)
  -> build_market_state_snapshot(...)
```

必填 metadata：

- `source_id`
- `dataset_id`
- `symbol`
- `timeframe`
- `timestamp_timezone="UTC"`
- `session.name`
- `session.timezone`
- `as_of`
- `data_watermark`
- `files[*].path`
- `files[*].path` 必须相对 manifest 目录，不能用 absolute path 或 `..` 逃逸。

校验规则：

- timestamp 必须是 timezone-aware UTC，不允许静默转换非 UTC 时间。
- candle timestamp 必须严格递增，不允许乱序或重复。
- `high >= open/low/close` 且 `low <= open/high/close`。
- row-level `symbol` / `timeframe` 若存在，必须匹配 dataset metadata。
- `data_watermark` 不得早于最新 candle timestamp，也不得晚于 `as_of`。
- 所有 local ingestion data quality error 必须 fail closed，并由
  `LocalHistoricalDataError` 输出 `[data]` 前缀。

运行：

```bash
pytest tests/unit/data_pipeline/test_local_historical_source.py
pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

该 gate 不访问 TradingView、MCP、live feed、broker feed、外部数据库或网络下载。

## 6. Broker Projection Readiness

`INN-32` / `CCR-0003` 已接受 broker adapter -> `ExecutionReport` projection boundary。该结论不启动 broker adapter implementation，也不授权接 TV paper broker、Tradovate、live broker、external API、token、secret 或真实订单。

Future broker adapter activation gate:

- `CCR-0003` / ADR-007 已合入主分支。
- 新 issue 明确 owner、branch、write scope、forbidden scope 和 target broker stage。
- 首个实现必须先用 fake / local adapter evidence tests 验证 projection。
- M1 core 只接收 `ExecutionReport(source="broker")`；不得让 Trading Flow、`PositionState` 或 `TradeReview` 依赖 `adapters/broker.models.Order`、`OrderResponse`、native broker status 或 raw payload。
- `source="broker"` report 必须携带 `raw_ref`，指向 adapter-local sanitized evidence。
- `PositionState.open` / `partial` 只能由 `filled` / `partially_filled` `ExecutionReport` 驱动。

Projection failure triage:

- `[execution]` rejected：先看 adapter projection 是否正确映射 explicit broker rejection / validation failure，并确认 `rejection_reasons` 非空。
- `[execution]` accepted：只说明 broker / adapter 接受或确认了订单但没有 fill，不得打开 position。
- `[execution]` expired / cancelled：不得携带 fill fields，不得打开 position。
- `[position]` open 出现在非 fill broker report 后，属于 contract violation。
- 发现需要 `unknown` state、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle 或 account sync 字段时，停止实现并提交新的 CCR。

## 7. Issue 启动与恢复

第四批 completion record：

- `INN-25` 已合入 `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- `INN-26` / `CCR-0002` 已 accepted 并合入 `main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- `INN-27` 已合入 `main@88f309881fa32f375c83c7166b01909c851d4bb1`。
- `INN-28` 已合入 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。
- 第四批最终 focused 验证：`pytest tests/acceptance` 22 passed；`pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` 57 passed；`python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` passed。保留既有 `asyncio_mode` warning，环境缺少 `ruff` / `mypy` / `black`。

第五批启动 gate：

- `INN-30` 是第五批第一个实现 issue；启动前确认 branch `m1-inn-30-structured-narrative-profile-gate`、write scope 和 no external LLM 约束。
- `INN-31` 依赖 `INN-30` 稳定；只处理本地版本化 historical data ingestion，不接 live feed / MCP / broker feed / 外部数据库。
- `INN-32` 已接受 `CCR-0003`，只裁决 broker adapter -> `ExecutionReport` projection CCR / ADR，不实现 broker adapter。
- `INN-33` 最后启动，依赖 `INN-30` / `INN-31` 并读取 `INN-32` / `CCR-0003` 结论。
- 任何第五批 backlog issue 只有 Patrick / 主架构师确认后才能切到 `todo`；不要用 agent mention 启动。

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

## 8. 禁止事项

- 不修改 production flow 语义来迁就 replay 测试。
- 不读取 `pda_engine`、legacy detector 或 private model 结构作为 M1 主链路输入。
- 不让 detector、setup 或 legacy `Setup` 直接生成可提交订单。
- 不绕过 `RiskDecision` 创建 `ready` / `submitted` `OrderIntent`。
- 不接真实 broker、paper broker、外部行情源或新增 data ingestion pipeline。
- `INN-30` 不得调用外部 LLM；只能做 deterministic structured profile / narrative builder 和 validation gate。
- `INN-31` 不得接外部行情源；只能做本地 historical data ingestion boundary。
- `INN-32` 不得实现 broker adapter；只能裁决 broker projection CCR / ADR。后续 broker adapter implementation 必须单独 issue 激活并遵守 `CCR-0003`。
- 外部 LLM 调用、TV paper broker、live broker、external market-data ingestion 和真实订单继续后置到第五批之后。
- 不在 wrap-up、感谢或普通回复中使用 agent mention，避免触发无意义循环。
