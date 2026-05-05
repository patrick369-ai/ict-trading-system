# M1 Replay Runbook

Date: 2026-05-06

Status: Draft v32 through `INN-126`; M2 INN-EXEC-B post-fill bar-step monitor acceptance recorded on top of `INN-122` (PR #64) and the twenty-first-batch source-agnostic closed-bar entry closure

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

## 2. Gate 命令与 Regression Matrix

M2 `INN-EXEC-B` post-fill bar-step monitor acceptance (`INN-126`) activation route:

```text
INN-121 contract spec lock §6.5.2 / §7.1.1 (PR #60, merged)
  -> INN-122 INN-EXEC-A bar-step monitor implementation (PR #64, merged at a74eca2)
  -> INN-126 INN-EXEC-B acceptance + replay regression + runbook gate
```

Activation state at 2026-05-06 00:32 CST / 2026-05-05 16:32:50 UTC:

| Issue | Owner | Status | Runbook role |
| --- | --- | --- | --- |
| `INN-121` | `ict-architecture-lead` | done, merged at `676dc6d` (PR #60) | spec lock for §6.5.2 / §7.1.1; freezes WHAT for the monitor |
| `INN-122` | `ict-execution` | done, merged at `a74eca2` (PR #64) | `PostFillBarStepMonitor`, lifecycle exit-phase apply, runner cross-bar wiring |
| `INN-126` | `ict-qa-replay` | this issue | acceptance + replay regression + readiness command + failure-localization guidance |

`INN-126` does not modify `src/ict_trader/`. It only adds `tests/acceptance/`,
`tests/fixtures/m1_post_fill_replay.py`, runbook §2.1.5 / §3.9 / §8.11 sections
and the `M1-RP-005` acceptance scenario.

M2 INN-EXEC-B focused readiness command (single line, no external dependency):

```bash
PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py tests/unit/trade_manager/test_lifecycle_post_fill.py tests/unit/replay/test_post_fill_runner.py tests/acceptance/test_m1_paper_sim_execution_gate.py tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_ote_lifecycle_replay_gate.py -q
```

Latest local verification on 2026-05-06 00:39 CST / 2026-05-05 16:39 UTC:
`39 passed in 0.83s` with no warnings. Composition:

- `tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py` — new INN-126
  gate, 14 tests covering §6.5.2.4 priority matrix (SL hit / TP1 partial /
  TP1 → TP2 / TP1 → SL trim / EOD force close / same-bar SL+TP envelope) and
  §6.5.2.5 fail-closed table (≥ 6 items: open bar via runner [data] +
  direct monitor, malformed envelope via runner [position] + direct monitor,
  naive ts_utc, symbol mismatch, closed PositionState, exit overflow,
  trailing-active without CCR).
- `tests/unit/trade_manager/test_lifecycle_post_fill.py` — `INN-122`
  exit-phase lifecycle unit tests (TP1 partial, SL close, TP2 after TP1,
  EOD bar.close price, short-side direction sign, overflow guard,
  TP1-cannot-fully-close guard, idempotent apply, explicit point_value
  override, entry-phase regression guard).
- `tests/unit/replay/test_post_fill_runner.py` — `INN-122` cross-bar runner
  integration (cross-bar SL, TP1 → TP2, EOD, no-monitor regression).
- `tests/acceptance/test_m1_paper_sim_execution_gate.py` and
  `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py` /
  `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py` — entry-only paths
  must keep passing; `INN-126` must not regress `INN-25` /
  `INN-27` baseline.

Broader M2 INN-EXEC-B regression baseline (full suite) verified locally on
the same date as `815 passed in 43.60s`:

```bash
PYTHONPATH=src:. python -m pytest tests/acceptance tests/unit -q
```

Go / no-go:

- Go: closed-bar fixture-driven acceptance, `M1BarDrivenRunner` cross-bar
  state, deterministic `realized_pnl` per `trade_manager.lifecycle`,
  per-bar exit `ExecutionReport` 字段对齐到 `triggered_by` 指向触发 bar
  (`uuid5(NAMESPACE_URL, "candle:{symbol}:{timeframe.value}:{ts_utc.isoformat()}")`).
- No-go: 任何 `INN-126` 对 `src/ict_trader/` 业务代码的修改、对
  `docs/m1/contracts.md` §6.5.2 / §7.1.1 的私改、用 mock 替换
  `PostFillBarStepMonitor` 来"通过测试"、用 `mark_position_closed()`
  绕过 exit `ExecutionReport` 驱动的 `PositionState` 转移、接 live broker /
  TV paper broker / Tradovate / external API / token / secret，或把
  `INN-122` 引入的 `tests/unit/.../test_lifecycle_post_fill.py` /
  `test_post_fill_runner.py` 改写成 acceptance 替代品。

第二十一批 `INN-114` quasi-realtime closed-bar entry activation route:

```text
INN-114 Lead governance / contract guard
  -> INN-115 Flow fake / source-agnostic closed-bar bridge
  -> INN-116 Data/QA local multisymbol inventory
  -> INN-117 QA closure / runbook / regression matrix
```

Current closure state at 2026-05-05 09:34 CST:

| Issue | Owner | Status | Runbook role |
| --- | --- | --- | --- |
| `INN-114` | `ict-architecture-lead` | done, merged at `feef83a` | route, no-go, dependency order and CCR judgment |
| `INN-115` | `ict-trading-flow` | done, merged at `fe7d8f7` | source-agnostic iterator / async closed-bar feed into existing `ClosedBarSourceStep` / `M1ClosedBarInput` / `run_pseudo_live()` path |
| `INN-116` | `ict-qa-replay` / Data | done, read-only | local multisymbol M1 data inventory and fixture candidate boundary |
| `INN-117` | `ict-qa-replay` / Main Session fallback | closed by Main Session fallback | final acceptance / runbook / regression closure after QA agent run failed on Multica usage limit |

`INN-117` activation attempted at 2026-05-05 09:33 CST, but the assigned Multica QA agent failed
before work with a usage-limit runtime error. Main Session Codex performed only the narrow closure:
review upstream outcomes, run focused regression, update runbook / acceptance / work-order state,
and keep realtime / broker / production no-go intact.

Final twenty-first-batch focused regression command:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

Latest local verification during 2026-05-05 09:29 CST session: `123 passed in 37.14s`, with no
`asyncio_mode` unknown config warning after installing `pytest-asyncio 1.3.0` in the active Python
environment.

Additional `INN-115` review verification:

- `PYTHONPATH=src:. python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/data_pipeline/test_local_historical_bar_stream.py -q`
  -> `70 passed`
- `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py::test_real_historical_setup_evidence_dataset_reaches_review tests/acceptance/test_m1_entry_setup_smoke_gate.py -q`
  -> `14 passed`
- `python -m compileall -q src/ict_trader/data_pipeline src/ict_trader/replay tests/unit/replay/test_bar_driven_runner.py`
  -> passed
- pre-commit on `fe7d8f7`: ruff, ruff-format, mypy, whitespace, EOF, large-file and private-key
  hooks passed.

Flow go / no-go:

- Go: fake / in-memory async generator、iterator 或 helper 只要输出 existing
  `ClosedBarSourceStep` 或 mapped `M1ClosedBarInput`，并保持 closed-only、sequence、
  `data_watermark`、`as_of`、duplicate / stale 和 no-lookahead guard，即在现有 contract 内。
- No-go: 需要新增 public source state、realtime adapter state、provider signature、summary field、
  failure-stage enum、alternate watermark semantics 或 adapter diagnostics contract 时，停止并提交
  blocker / CCR 建议。

Data/QA go / no-go:

- Go: `INN-116` 只读 profile 本地多品种 M1 文件、记录 row count / time range / symbol fields /
  quality observations 和 fixture candidate boundary。
- No-go: 不提交 full raw CSV，不默认 mini / micro contracts equivalent，不接受 session calendar /
  rollover / holiday / maintenance gap 或 point-value production contract；这些仍属于 `CCR-0004`
  或 future issue。

QA closure gate:

- `INN-117` was held in backlog until Main Session confirmed `INN-114`, `INN-115` and `INN-116`
  outcomes. Its later activation failed before work on a Multica runtime usage-limit error, so
  Main Session handled only this documentation / regression closure. If a future upstream raises a
  contract blocker, QA records the blocker / deferred policy rather than manufacturing readiness.
- `pytest-asyncio` should remain installed in the local environment; if `asyncio_mode` warning
  reappears, report the missing plugin/environment mismatch rather than removing pytest config.

No-go summary for the whole batch:

- no realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / LLM、
  credentials、account permission、trading permission or real orders;
- no accepted `CCR-0004`; no authoritative instrument registry / session calendar / rollover /
  point-value production implementation;
- fake async bridge / local historical / pseudo-live evidence must not be written as realtime,
  live, broker, full backtest or production readiness.

第二十批 `INN-113` real setup evidence acceleration QA closure focused command:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

Latest post-fix verification of this surface during 2026-05-05 09:29 CST session:
the command passed with `123 passed` and no `asyncio_mode` warning. The older 2026-05-04
`120 passed, 1 warning` baseline reflected a missing `pytest-asyncio` plugin in the active
environment, not a reason to remove `[tool.pytest.ini_options].asyncio_mode`.

该 command 覆盖第二十批 closure surface：

- `ClosedBarSourceStream` / `M1ClosedBarInput` 对 NQ / ES / YM explicit setup evidence
  datasets 的 closed-bar replay path。
- `M1BarDrivenRunner.run_pseudo_live()` 与 direct batch final business boundary equivalence，
  包含 NQ 既有 Unicorn / OTE setup evidence 以及 ES / YM 新 Unicorn / OTE setup evidence
  datasets；比较时只忽略 generated object ids 等非业务随机字段。
- detector-backed `MarketStateSnapshot` public evidence：directional `mss`、`displacement`、
  confirmed `fvg`、`order_block`、`liquidity_sweep`、`ote_zone`、`ssl` DOL / target 和
  resolvable refs。
- structured `TradingPlan` provider 只消费 snapshot-visible DOL、caller-injected session、
  allowed setup / direction；不从 raw candles、dataset id、fixture id、instrument name 或
  Structure private state 反推 plan。
- Unicorn / OTE setup evidence 到 `SetupDecision.confirmed` 后，继续经过 `TradeCandidate`、
  `RiskDecision.approved`、`OrderIntent.ready`、paper-sim `ExecutionReport.filled`、
  `PositionState.open` 和 `TradeReview` skeleton。
- 旧 default NQ 20-row dataset 与 ES / YM smoke datasets 保留 `[setup]
  MarketStateSnapshot.structure_map.current_direction is not directional` negative boundary。

第二十批 manual CLI probes:

```bash
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --runner-mode pseudo_live --compact
```

Expected results:

- All explicit setup evidence probes return exit code `0` with `failure_stage=null`,
  `setup_decision_status="confirmed"`、`risk_status="approved"`、`order_status="ready"`、
  `execution_status="filled"`、`position_status="open"` and a `review_id`。
- NQ / ES / YM explicit setup evidence datasets are only offline closed-bar local historical
  evidence. They are not realtime, live, broker, production or full backtest readiness.

Negative probes that must remain in the regression surface:

```bash
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src:. python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
```

Expected negative results:

- All three probes return exit code `1` at `failure_stage="setup"` with
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`。
- No `candidate_id`, `risk_status`, `order_status`, `execution_status`, `position_status` or
  `review_id` is produced.

第二十批 data source profile and sanitized datasets:

| Symbol | Raw file | Raw rows | Sanitized setup evidence dataset id | Slice rows | Farthest stage |
| --- | --- | --- | --- | --- | --- |
| NQ | `/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv` | 88,979 | `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice` / `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice` | 21 / 31 | review |
| ES | `/mnt/c/Users/Patrick/Downloads/ES_06-26_1M.csv` | 88,985 | `m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | 31 | review |
| YM | `/mnt/c/Users/Patrick/Downloads/YM_06-26_1M.csv` | 88,121 | `m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | 31 | review |

Timezone / close-label policy: raw `Timestamp` is `America/New_York` close label; sanitized
`ts_utc` stores close label minus one minute converted to UTC open timestamp. Repo does not contain
full raw NQ / ES / YM CSV files, only sanitized minimal slices / manifest entries.

第二十批 focused regression matrix:

| Stage | Primary local command | Coverage | Failure owner / first check |
| --- | --- | --- | --- |
| data | `python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py` | NQ / ES / YM repo-local sanitized slices, manifest source traceability, closed-only stream, sequence, watermark and `as_of` | raw profile handoff, manifest dataset id, canonical UTC open timestamp, duplicate / continuity policy |
| replay / pseudo-live | `python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py` | `batch` vs `pseudo_live` final business boundary equivalence; malformed step / no-lookahead guards | `M1ClosedBarInput`, runner history boundary, snapshot watermark / `as_of` |
| snapshot / structure | `python -m pytest tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py` | detector-backed public evidence for direction, FVG, order block, MSS, displacement, liquidity sweep, OTE zone and DOL | detector stack config, public `MarketStructureEvent` refs, `MarketStateSnapshot` hydration |
| plan | `python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py` | structured plan from snapshot-visible DOL, explicit allowed setup / direction, no raw candle or dataset-id inference | `DeterministicTradingPlanProvider`, `TradingPlan.symbol`, DOL refs |
| setup through review | `python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py` | NQ / ES / YM explicit setup evidence reaches review; old default / smoke datasets stop before downstream trade objects | setup evidence, risk / order / execution / position / review traceability |

`CCR-0004` remains `Proposed` after `INN-113` closure. The accepted current boundary is:

- no authoritative instrument registry / session calendar / rollover production implementation;
- no default multi-symbol tick-size, point-value, mini / micro equivalence, holiday, maintenance or
  rollover policy beyond explicit local test config;
- no realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、external API / LLM、credentials、account
  permission、trading permission 或真实订单；
- no full raw NQ / ES / YM CSV in repo; only sanitized minimal local fixtures / manifests。

第十九批 `INN-107` closed-bar interface QA closure focused command:

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_recorded_external_source.py tests/unit/replay/test_bar_driven_runner.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/unit/planning tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py tests/acceptance/test_m1_replay_observability_gate.py -q
```

Latest `INN-107` local verification on 2026-05-04 22:10 CST /
2026-05-04T22:10:28+08:00: this command passed with `168 passed, 1 warning`。保留的
warning 是既有 `PytestConfigWarning: Unknown config option: asyncio_mode`。

该 command 覆盖第十九批 closure surface：

- `ClosedBarSourceStep` / `ClosedBarSourceStream` data-facing envelope，以及映射到
  runner-facing `M1ClosedBarInput` 的子集：`sequence`、`candle`、`data_watermark`、`as_of`。
- closed-only、strict sequence、duplicate fail / exact duplicate skip、conflicting duplicate fail、
  per-bar watermark、`as_of >= Candle close` 和 unknown session gap `[data]` fail-closed。
- `M1BarDrivenRunner.run_pseudo_live()` 对 NQ explicit Unicorn / OTE setup evidence datasets 的
  final-boundary equivalence；business boundary 与 direct batch `process_candle()` 一致，
  只忽略 object ids 等非业务随机字段。
- pseudo-live malformed step guard：forming bar、duplicate bar、sequence gap、stale
  `data_watermark`、`as_of` before close 和 snapshot watermark lookahead 均停在 `[data]` 或
  `[snapshot]`，不会进入 plan / setup / order flow。
- Structure consumer boundary：unknown timestamp gap 默认 fail closed；若上游显式放开已验证
  gap，Structure 需要 explicit `tick_size`，不从 gapped OHLC、symbol name、point value、
  mini / micro relation 或 calendar heuristic 猜测。
- Planning boundary：structured provider 只消费 explicit `ProfileNarrativeInput` /
  `MarketNarrative`、snapshot-visible DOL、allowed setup / direction 和 caller-injected session；
  不从 raw candles、dataset id、fixture id、instrument name 或 Structure private state 反推
  executable `TradingPlan`。
- NQ / ES / YM non-regression：NQ explicit setup evidence datasets 可到 `TradeReview`；ES / YM
  explicit smoke datasets 只证明 `data/snapshot/plan` 可达，并诚实停在
  `[setup] MarketStateSnapshot.structure_map.current_direction is not directional`。

第十九批 manual CLI probes:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-es-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-ym-06-26-1m-realdata-smoke-slice --snapshot-source detector --plan-source structured --compact
```

Expected results:

- NQ Unicorn / OTE explicit setup evidence probes return exit code `0` with
  `failure_stage=null`、`setup_decision_status="confirmed"`、`risk_status="approved"`、
  `order_status="ready"`、`execution_status="filled"`、`position_status="open"` and a
  `review_id`。
- ES / YM smoke probes return exit code `1` with `data/snapshot/plan` pass and
  `failure_stage="setup"`；它们 are not setup / review readiness。

第十九批 focused regression matrix:

| Stage | Primary local command | Coverage | Failure owner / first check |
| --- | --- | --- | --- |
| data | `python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | `ClosedBarSourceStream` envelope、closed-only、duplicate policy、per-bar watermark、`as_of`、source traceability、unknown session gap fail-closed | source manifest、canonical `CandleSeries`、UTC open timestamp、closedness、identity、watermark、gap policy |
| replay / pseudo-live | `python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/acceptance/test_m1_replay_observability_gate.py` | `M1ClosedBarInput` subset mapping、sequence guard、no-lookahead、final-boundary equivalence、audit localization | runner input contract、snapshot watermark / `as_of`、failure_stage vs audit summary |
| snapshot / structure | `python -m pytest tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py` | default continuity fail-closed、explicit configured gap with explicit `tick_size`、source ref audit、no symbol / calendar guessing | detector stack config、snapshot hydration、public refs、`CCR-0004` boundary |
| plan | `python -m pytest tests/unit/planning` | no NQ hard-code、no mini/micro equivalence、caller-injected session, DOL / direction / allow-list validation | structured input, snapshot-visible DOL, `TradingPlan.symbol` vs snapshot |
| setup through review | `python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py` | NQ setup evidence reaches review; default / bearish MSS negative boundaries preserved; ES / YM smoke stops before downstream trade objects | setup evidence, risk / order / execution / position / review traceability |

`CCR-0004` remains `Proposed` after `INN-107` closure. The accepted current boundary is:

- no authoritative instrument registry / session calendar / rollover production implementation yet;
- no default multi-symbol tick-size, point-value, mini / micro equivalence, holiday, maintenance or
  rollover policy beyond explicit local test config;
- no realtime feed、recorded-live network capture、Databento implementation、TradingView realtime、
  MCP realtime、broker feed、TV paper broker、Tradovate、external API / LLM、credentials、account
  permission、trading permission 或真实订单；
- no full raw NQ / ES / YM CSV in repo; only sanitized minimal local fixtures / manifests。

第十一批 `INN-67` final readiness 的默认本地回归命令：

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/unit/replay/test_bar_driven_runner.py tests/unit/planning/test_builder.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/trade_manager/test_paper_sim_execution.py tests/unit/trade_manager/test_lifecycle.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py tests/acceptance/test_m1_replay_observability_gate.py
```

该命令是第十一批 final readiness gate。它覆盖：

- local historical closed-bar stream 和 offline HTF M5 / M15 / H1 aggregation policy；
- `MarketStateSnapshot.recent_candles` / `timeframe_states` hydration；
- structured `ProfileNarrativeInput` / `MarketNarrative` -> `TradingPlan` provider；
- `M1BarDrivenRunner.required_snapshot_timeframes` fail-closed chain；
- `[data]`、`[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[execution]`、
  `[position]`、`[review]` and observability surfaces。

它仍只证明 M1-only offline orchestration readiness 和 M5 / M15 / H1 fixture readiness。
它不证明 true HTF bias / narrative / DOL、H1 / H4 orderflow、H4 / D1 readiness、live feed、
broker、external API、external LLM、credentials、accounts、trading permission 或真实订单。

Latest `INN-67` local verification on 2026-05-04 00:30 CST /
2026-05-03T16:30Z: this command passed with `95 passed, 1 warning`。保留的 warning 是既有
`PytestConfigWarning: Unknown config option: asyncio_mode`，不影响 M1 readiness 判定。

第十二批 `INN-72` entry setup smoke acceptance focused commands:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py
```

如果当前 Python environment 已经通过 editable install 暴露 `ict_trader` package，可以省略
`PYTHONPATH=src` 并直接运行：

```bash
python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

该 smoke command 只使用 repo-local offline fixture、`M1BarDrivenRunner`、public
`MarketStateSnapshot` / `TradingPlan` providers、deterministic paper-sim execution 和
`TradeReview` skeleton。它输出一个 machine-readable JSON summary；`failure_stage` 和
`skip_reason` 是 fail-closed localization 的权威字段，不能用 audit summary pass 状态伪造成
happy path。

第十四至十五批 real K-line validation focused commands:

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py
python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Manual CLI probes:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source none --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id missing-realdata-slice --compact
```

这些 `local_historical` probe 当前都应返回 exit code `1`，并输出一个 JSON summary。
默认真实历史 K 线路径现在会 hydrate detector-backed `MarketStateSnapshot`，然后因为
`plan_source="none"` 在 `failure_stage="plan"` fail closed。显式
`--plan-source structured` 会使用 public
`ict_trader.planning.DeterministicTradingPlanProvider`，当前真实 NQ 20-row detector snapshot
已经提供 snapshot-visible BSL / SSL DOL evidence，plan build 应为 `accepted`，但 Unicorn / OTE
仍在 `[setup]` fail closed：
`MarketStateSnapshot.structure_map.current_direction is not directional`。
显式 `--snapshot-source none` 保留 `[snapshot]` negative probe；missing dataset id 保留
`[data]` negative probe。该 gate 同时断言 repo-local Unicorn / OTE fixture smoke 与
fixture + structured plan source 仍然 happy path。

`INN-87` 证明 sanitized user NQ 真实历史小切片可以作为 local historical replay provider
被 CLI 读取，进入 detector-backed snapshot + structured plan，并在 setup boundary 诚实
fail closed。它不证明 raw full user file 已入库，不证明 detector evidence 足以生成 executable setup，不证明
full backtest、realtime feed、Databento、broker、external API / LLM、credentials、account、
trading permission 或真实订单。

第十六批 `INN-92` direction evidence focused commands:

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Manual CLI probes for the explicit directional dataset:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
```

Both directional dataset probes are expected to return exit code `1` with
`failure_stage="setup"`, `setup_decision_status="not_applicable"` and no `candidate_id`,
`risk_status`, `order_status`, `execution_status`, `position_status` or `review_id`.
The explicit dataset `m1-user-nq-06-26-1m-realdata-bearish-mss-slice` proves the chain can move
past `current_direction is not directional` into setup-specific evidence gaps:

- Unicorn: `[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep`.
- OTE: `[setup] confirmed ote_zone; confirmed fvg or order_block overlapping ote_zone`.

The default 20-row dataset remains a known boundary for the old fifteenth-batch case and is not
silently replaced. Passing `audit_stage_statuses["setup"]="pass"` still means SetupDecision object
capture only; business failure is expressed by `failure_stage`, `skip_reason`,
`flow_rejection_reasons`, `audit_stage_subject_statuses["setup"]="not_applicable"` and missing
downstream objects.

第十七批 `INN-98` setup evidence QA closure focused commands:

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

Latest `INN-98` local verification on 2026-05-04 21:02 CST /
2026-05-04T21:02:00+08:00: the first command passed with `34 passed, 1 warning`. The warning is
the existing `PytestConfigWarning: Unknown config option: asyncio_mode`.

Manual CLI recovery probes for the explicit opt-in setup evidence datasets:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice --snapshot-source detector --plan-source structured --compact
```

Both setup evidence probes are expected to return exit code `0` with `failure_stage=null`,
`setup_decision_status="confirmed"`, `risk_status="approved"`, `order_status="ready"`,
`execution_status="filled"`, `position_status="open"` and a `review_id`.

Regression probes that must keep the old negative boundaries explicit:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
```

The default 20-row dataset still returns exit code `1` at `[setup]` with
`MarketStateSnapshot.structure_map.current_direction is not directional`. The old explicit
bearish MSS dataset still returns exit code `1` at `[setup]`: Unicorn lacks confirmed FVG plus
prior `liquidity_sweep`; OTE lacks confirmed `ote_zone` plus overlapping FVG / `order_block`.
These negative boundaries are part of the acceptance surface and must not be hidden by switching
the default dataset.

第九批 historical readiness 的默认本地回归命令：

```bash
python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance
```

该命令覆盖 existing M1 acceptance gates、`INN-30` structured narrative / plan gate、
`INN-31` local historical ingestion gate、`INN-35` fake / recorded LLM boundary gate、
`INN-36` recorded external market data import gate、`INN-37` fake broker projection gate，
以及 `INN-40` LLM multi-response taxonomy、`INN-41` recorded market data matrix、
`INN-42` fake broker lifecycle guards、`INN-45` offline LLM orchestration harness、
`INN-46` recorded vendor payload normalization / manifest hardening、`INN-47` fake broker
command lifecycle projection、`INN-50` offline provider preflight / redaction gate、
`INN-51` recorded session continuity / snapshot hydration gate、`INN-52` fake broker
idempotency / out-of-order command guard、paper-sim execution / observability path。
它不得访问 TradingView、MCP、live feed、broker feed、external LLM、外部数据库、token、
secret 或真实订单权限。

Latest `INN-53` local verification on 2026-05-03 15:13 CST /
2026-05-03T07:13Z: this command passed with `204 passed, 1 warning`。保留的 warning 是既有
`PytestConfigWarning: Unknown config option: asyncio_mode`，不影响 M1 readiness 判定。

快速只跑 acceptance gates：

```bash
python -m pytest tests/acceptance
```

`INN-55` user NQ real-data slice focused check:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_source.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

该 check 只使用版本化本地 fixture：

```text
tests/fixtures/replay_data/local_historical_manifest.json
  dataset_id: m1-user-nq-06-26-1m-realdata-slice
  -> tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv
```

Boundary and data policy:

- 原始用户 CSV SHA256:
  `3a3c83102c8923eac0c3939fc69b33099d166b1a35bb103213abc6fd8018700d`。
- 不提交 full raw CSV 或 full canonical CSV；repo 只保留 20-row small slice。
- Canonical timestamp policy:
  `America/New_York` wall-clock bar close/end label -> minus one minute -> UTC open
  `ts_utc`。
- Slice window:
  `2026-03-20T13:30:00+00:00` through `2026-03-20T13:49:00+00:00`；
  `data_watermark=2026-03-20T13:49:00+00:00`。
- 该 fixture 不代表 live feed、broker feed、MCP realtime、external API、paper broker、
  broker account、trading permission 或真实订单接入。
- 真实数据 window 必须避免跨越已知缺口；验收断言 strict 1m continuity，不能静默补齐缺口。

`INN-61` tenth-batch bar-driven replay focused check:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_replay_observability_gate.py
```

该 check 覆盖：

- local historical closed-bar stream -> `M1BarDrivenRunner` -> existing snapshot / plan / setup /
  risk / order / deterministic paper-sim execution / position / review / audit。
- `[data]`、`[snapshot]`、`[plan]`、`[setup]`、`[risk]`、`[order]`、`[execution]`、
  `[position]`、`[review]` focused failure-stage localization。
- `M1BarDrivenCandleResult.failure_stage` / `skip_reason` 与 `ReplayAuditSummary` 的职责差异：
  runner fields 是 fail-closed localization；summary 只记录 object presence / `subject_status`
  / trace ids。

该 check 仍只使用本地版本化 fixture 和 deterministic paper-sim，不授权 live feed、MCP
realtime、broker feed、TV paper broker、Tradovate、external API、token、secret、broker account、
trading permission 或真实订单。

`INN-64` offline HTF / multi-timeframe fixture focused check:

```bash
python -m pytest tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py
```

该 check 只使用 `tests/fixtures/m1_htf_replay.py` 中的 synthetic local fixture policy：

- M5 / M15 / H1 只能由完整、连续、closed M1 buckets deterministic aggregation 生成。
- Mixed symbol / timeframe、duplicate、ordering、gap、partial bucket、open candle、mixed source
  tag 和 future leakage 必须在 `[data]` fail closed。
- H4 / D1 保持 no-go，直到单独 session / calendar policy 或 versioned recorded HTF fixture 被接受。
- `MarketStateSnapshot.recent_candles` / `timeframe_states` 只消费现有 `Candle` / `Timeframe`
  evidence，不新增 contract 字段。
- 不提交 full raw user CSV 或 full canonical CSV；该 gate 不授权 live feed、broker、external API、
  external LLM、credentials、account、trading permission 或真实订单。

第十一批 focused regression matrix：

| Stage | Primary local command | Coverage | Failure owner / first check |
| --- | --- | --- | --- |
| data | `python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py` | local historical closed-bar stream、`INN-55` user NQ real-data small slice、`INN-64` offline HTF M5 / M15 / H1 deterministic aggregation policy、closedness、strict ordering、bucket completeness、future leakage、H4 / D1 no-go | fixture source、manifest metadata、UTC timestamp、OHLC、closedness、symbol / timeframe、watermark、HTF bucket completeness、future leakage、`CandleSeries` source tags |
| snapshot | `python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py` | `MarketStateSnapshot` refs、M1 / M5 / M15 / H1 `recent_candles` / `timeframe_states` hydration、missing / stale / open / future-leaking / duplicate / unsorted / wrong-symbol / wrong-timeframe fail-closed before plan provider | snapshot builder、fixture evidence refs、required timeframe hydration、`TimeframeState.last_closed_candle_at` alignment、build warnings、snapshot-visible ref resolution |
| plan / narrative | `python -m pytest tests/unit/planning/test_builder.py tests/unit/replay/test_bar_driven_runner.py` | deterministic profile input、structured `MarketNarrative`、`TradingPlanBuildResult` accepted / rejected、runner plan provider with `narrative_id`、empty directions / no-trade / missing / unresolved / non-confirmed / wrong-family DOL fail closed before setup | profile input、builder rejection reasons、snapshot-visible DOL、plan provider boundary |
| setup | `python -m pytest tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/replay/test_bar_driven_runner.py` | Unicorn / OTE `SetupDecision` and `TradeCandidate`; runner stops before risk / order when setup is not applicable | setup fail-closed conditions、evidence refs、allowed setup |
| risk | `python -m pytest tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/replay/test_bar_driven_runner.py` | `RiskDecision.approved` / `rejected` and no-open guard | `RiskBudget`、account equity、open positions、daily loss inputs |
| order | `python -m pytest tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/replay/test_bar_driven_runner.py` | `OrderIntent.ready` only after approved risk; rejected / non-ready order cannot produce filled execution or open position | `RiskDecision` traceability、order factory guard |
| execution | `python -m pytest tests/unit/trade_manager/test_paper_sim_execution.py tests/unit/replay/test_bar_driven_runner.py` | deterministic `ExecutionReport(source="paper_sim")` fill / reject / expire; runner executor errors and non-fill statuses localize to `[execution]` | `ExecutionReport` contract、paper-sim executor、filled vs non-fill status |
| position | `python -m pytest tests/unit/trade_manager/test_lifecycle.py tests/unit/replay/test_bar_driven_runner.py` | `PositionState` planned / submitted / open / partial / closed / invalidated / cancelled; execution-driven open guard | lifecycle helper、execution report ref、open guard、partial quantity、non-fill status |
| review | `python -m pytest tests/unit/trade_manager/test_lifecycle.py tests/unit/replay/test_bar_driven_runner.py` | `TradeReview` skeleton traceability to plan / setup / candidate / risk / order / execution / position | review builder、position -> order link、execution report link、missing refs |
| observability | `python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/acceptance/test_m1_replay_observability_gate.py` | `ReplayAuditSummary` stable stage summaries and trace ids; runner `failure_stage` / `skip_reason` remain authoritative for fail-closed localization | summary builder、stage status vs subject status、runner localization fields |

Broker projection readiness is a contract / ADR review gate under `INN-32` / `CCR-0003`.
It has no live broker runtime command in M1. `INN-37` is the first allowed fake / local
adapter evidence projection gate and must stay offline before any real paper / live broker work.

第六批 completed gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| fake / recorded LLM narrative boundary | `INN-35` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | recorded response -> `ProfileNarrativeInput` -> `TradingPlanBuildResult`; no provider call; rejected plan stops before setup / risk / order |
| recorded external market data import | `INN-36` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | recorded payload -> canonical `CandleSeries`; invalid source / malformed bar / timezone / closedness / watermark failures keep `[data]` fail-closed |
| fake broker projection | `INN-37` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | fake adapter-local evidence -> `ExecutionReport(source="broker")`; `raw_ref` required; raw broker payload / native IDs / DOM text do not leak |
| sixth-batch regression readiness | `INN-38` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused regression matrix covering new gates plus existing M1 lifecycle、paper-sim execution、observability and fifth-batch readiness coverage |

`INN-35` / `INN-36` / `INN-37` remain local / recorded / fake only. Do not use live external
services as acceptance preconditions for these gates.

第七批 completed gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| LLM multi-response fixture / rejection taxonomy | `INN-40` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | multiple fake / recorded responses -> `ProfileNarrativeInput` -> `TradingPlanBuildResult`; stable rejection taxonomy; no provider call |
| recorded market data matrix | `INN-41` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | multi-symbol / multi-timeframe recorded payload -> canonical `CandleSeries`; session / watermark / manifest failures keep `[data]` fail-closed |
| fake broker lifecycle guards | `INN-42` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | fake adapter-local lifecycle evidence -> `ExecutionReport(source="broker")`; non-fill statuses do not open position; single-report partial quantity guard; `raw_ref.context="broker_adapter"` / leak guards |
| seventh-batch regression readiness | `INN-43` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covering `INN-40` / `INN-41` / `INN-42` plus sixth-batch M1 lifecycle / execution / observability coverage |

`INN-40` / `INN-41` / `INN-42` / `INN-43` remain fake / recorded / local only. Do not use
their passing state as authorization for real external LLM, live market data, broker feed,
paper broker, live broker, credentials or real orders.

第八批 completed gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| offline LLM orchestration harness | `INN-45` | `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | local prompt / response envelopes are evaluated in deterministic order; accepted responses project only through `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult`; rejected responses keep stable `recorded_llm.*` taxonomy and stop before setup / risk / order |
| recorded vendor payload normalization | `INN-46` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | local recorded vendor payloads, including columnar payloads and nested metadata, normalize to canonical `CandleSeries`; manifest path containment, aliases, watermark, UTC timestamp, closedness and metadata mismatch failures remain `[data]` fail-closed |
| fake broker command lifecycle projection | `INN-47` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | fake adapter-local command requested / accepted / rejected / cancelled / expired / filled evidence maps to `ExecutionReport(source="broker")` or fail-closed; rejected risk, draft order and cancelled intent cannot produce filled reports; raw payload and native broker details remain behind sanitized `raw_ref` |
| eighth-batch regression readiness | `INN-48` | `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covering `INN-45` / `INN-46` / `INN-47` plus seventh-batch M1 lifecycle / execution / observability coverage |

`INN-45` / `INN-46` / `INN-47` / `INN-48` remain fake / recorded / local only. Do not use
their passing state as authorization for real external LLM, live / network market data, MCP
realtime, broker feed, TV paper broker, Tradovate, live broker, external APIs, credentials,
vendor accounts or real orders.

第九批 completed gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| offline LLM provider preflight / redaction | `INN-50` | `python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | fake provider request preflight stays local; `network_access=False`; redaction sentinel is required; credentials / provider-only payload values do not echo into rejection reasons or executable planning input |
| recorded session continuity / snapshot hydration | `INN-51` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py` | multi-session recorded manifest hydrates canonical `CandleSeries`; session continuity gaps, duplicates and watermark mismatch fail closed at `[data]`; recent candles and raw refs hydrate into `MarketStateSnapshot` without live feed |
| fake broker idempotency / out-of-order command guard | `INN-52` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | duplicate fill / partial evidence projects one broker report and one position lifecycle ref; out-of-order terminal cancel / reject / expire evidence prevents late fill projection and keeps raw payload behind sanitized `raw_ref` |
| ninth-batch regression readiness | `INN-53` | `python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covering `INN-50` / `INN-51` / `INN-52` plus eighth-batch M1 lifecycle / execution / observability coverage |

`INN-50` / `INN-51` / `INN-52` / `INN-53` remain fake / recorded / local only. Do not use
their passing state as authorization for real external LLM, live / network market data, MCP
realtime, broker feed, TV paper broker, Tradovate, live broker, external APIs, credentials,
vendor accounts, broker accounts, trading permissions or real orders.

第十一批 offline HTF / multi-timeframe focused gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| offline HTF aggregation policy | `INN-64` | `python -m pytest tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py` | Synthetic local M1 closed bars deterministically aggregate only to complete M5 / M15 / H1 buckets; H4 / D1 stay no-go without accepted calendar policy or recorded fixture; mixed symbol / timeframe, duplicate, ordering, gap, partial bucket and future leakage fail closed at `[data]` |
| runner multi-timeframe fail-closed gates | `INN-66` | `python -m pytest tests/unit/replay/test_bar_driven_runner.py` | Required snapshot timeframes, stale / malformed HTF candles and plan DOL guards fail closed before setup; valid structured profile plan can run through deterministic paper-sim / position / review |
| eleventh-batch regression readiness | `INN-67` | `python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/unit/replay/test_bar_driven_runner.py tests/unit/planning/test_builder.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/trade_manager/test_paper_sim_execution.py tests/unit/trade_manager/test_lifecycle.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py tests/acceptance/test_m1_replay_observability_gate.py` | Final readiness matrix covers data, snapshot, plan, setup, risk, order, execution, position, review and observability surfaces while preserving M1-only / offline HTF fixture / true HTF context distinctions |

`INN-64` is a fixture / replay data policy gate only. `INN-67` is the final readiness matrix on top
of `INN-64` / `INN-66`; it does not authorize setup, detector, risk, order, execution, position,
review or runner semantics changes, and it does not authorize live feed, broker, external API,
external LLM, credentials, accounts, trading permissions or real orders.

第十二批 entry setup smoke focused gates:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| Unicorn / OTE smoke CLI implementation | `INN-70` | `PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact` and `PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact` | repo-local Unicorn / OTE fixture -> `M1BarDrivenRunner` -> public snapshot / plan providers -> setup / risk / order -> deterministic paper-sim -> position -> `TradeReview`; summary includes `failure_stage`, `skip_reason` and audit stage statuses |
| entry setup smoke acceptance | `INN-72` | `python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py` | both CLI invocations emit a single machine-readable JSON object with required fields, all audit stages present, `execution_status="filled"`, `position_status="open"` and non-empty `review_id` |

`INN-72` is a QA / replay acceptance gate only. It must not modify detector, snapshot, setup, risk,
order, execution, position, review or runner production semantics. It also does not authorize live
feed, Databento, broker, external API, external LLM, credentials, accounts, trading permissions or
real orders.

### 2.1 Sixth-Batch Go / No-Go

如果第六批 readiness command 本地通过，可以进入下一批 planning / issue drafting；这不是
真实外部服务授权。

Go:

- 可以为下一阶段创建单独 issue，继续从 fake / recorded provider response、recorded source
  payload 或 fake adapter-local evidence 开始。
- 每个下一阶段 issue 必须写明 owner、branch、write scope、forbidden scope、activation guard
  和失败阶段归因。
- 若需要新增 `MarketNarrative`、`TradingPlan`、`CandleSeries`、`MarketStateSnapshot`、
  `ExecutionReport`、`PositionState` 或 `TradeReview` 字段，先提交 CCR。

No-go:

- 真实 external LLM provider call、live / network market data、MCP realtime、broker feed、
  TV paper broker、Tradovate、live broker、external API、broker account、token、secret、
  captcha、交易权限和真实订单仍需单独 user approval、issue、branch 和 guard。
- 不允许把第六批 fake / recorded gate 写成真实外部依赖已接入。
- 不允许用 production flow 语义变更绕过 failing regression。

### 2.1.1 Seventh-Batch Offline Readiness

`INN-39` 规划的第七批已经按 activation order 完成，并由 `Main Session Codex` 在
2026-05-03 12:32:08 CST / 2026-05-03T04:32:08Z 确认依赖 merge 到 main 后启动 `INN-43`。
第七批仍不是外部真实服务授权。

Seventh-batch gates and evidence:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| LLM multi-response fixture / rejection taxonomy | `INN-40` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | multiple fake / recorded responses -> `ProfileNarrativeInput` -> `TradingPlanBuildResult`; stable rejection taxonomy; no provider call |
| recorded market data matrix | `INN-41` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | multi-symbol / multi-timeframe recorded payload -> canonical `CandleSeries`; session / watermark / manifest failures keep `[data]` fail-closed |
| fake broker lifecycle guards | `INN-42` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | fake adapter-local lifecycle evidence -> `ExecutionReport(source="broker")`; non-fill statuses do not open position; single-report partial quantity guard; `raw_ref.context="broker_adapter"` / leak guards |
| seventh-batch regression readiness | `INN-43` | `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covering `INN-40` / `INN-41` / `INN-42` plus sixth-batch M1 lifecycle / execution / observability coverage |

`INN-40` local taxonomy codes are stable `[plan]` triage prefixes:

```text
recorded_llm.schema_invalid
recorded_llm.envelope_mismatch
recorded_llm.stale_envelope
recorded_llm.profile_required
recorded_llm.profile_unknown
recorded_llm.profile_invalid
recorded_llm.direction_invalid
recorded_llm.direction_conflict
recorded_llm.dol_invalid
recorded_llm.dol_unresolved
recorded_llm.setup_allowlist
recorded_llm.session_invalid
recorded_llm.regime_invalid
recorded_llm.plan_invalid
```

这些 code 只用于 fake / recorded local LLM boundary 的可审查 rejection reason，不代表真实
external LLM provider 已接入。

Completion / verification:

- `INN-40`: PR #33 merged as `main@e532e06dd3fee65140a12a9366ec1899cee81dff`。
- `INN-41`: PR #34 merged as `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`。
- `INN-42`: PR #36 merged as `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`。
- `INN-43`: default readiness command verified locally on 2026-05-03 12:43 CST /
  2026-05-03T04:43Z with `171 passed, 1 warning`。

Go:

- 可以为下一阶段创建单独 issue，但必须继续从 fake / recorded / local evidence 开始。
- 新 issue 必须写明 owner、branch、write scope、forbidden scope、activation guard 和失败阶段归因。
- 若需要新增 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、`CandleSeries`、
  `MarketStateSnapshot`、`ExecutionReport`、`PositionState` 或 `TradeReview` 字段，先提交 CCR。

No-go remains:

- real external LLM provider calls
- live / network market data, MCP realtime, broker feed
- TV paper broker, Tradovate, live broker, external broker / market data API or feed
- token, secret, broker account, captcha, trading permission handling
- real orders

### 2.1.2 Eighth-Batch Offline Readiness

`INN-45` / `INN-46` / `INN-47` 已由 `Main Session Codex` review / merge 到
`main@fd07875de2df7ba9cf79c1190e34c6c8f443407a` 后启动 `INN-48`。第八批仍只证明
offline、deterministic、fake / recorded / local evidence readiness，不授权真实外部依赖。

Eighth-batch gates and evidence:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| offline LLM orchestration harness | `INN-45` | `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | fake / recorded prompt and response envelopes are processed locally in deterministic order; accepted output enters only through `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult`; rejected output stops before setup / risk / order / execution |
| recorded vendor payload normalization | `INN-46` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` | recorded vendor manifest and payload aliases normalize to canonical `CandleSeries`; unsupported schema, path escape, non-UTC / non-monotonic / open bar, malformed OHLC, metadata mismatch and watermark mismatch fail closed at `[data]` |
| fake broker command lifecycle projection | `INN-47` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | fake command requested / accepted / rejected / cancelled / expired / filled evidence projects to `ExecutionReport(source="broker")` or fail-closed; only approved `RiskDecision` plus `OrderIntent.ready` / `submitted` can enter projection; raw broker details do not leak |
| eighth-batch regression readiness | `INN-48` | `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covers `INN-45` / `INN-46` / `INN-47` plus existing Unicorn / OTE lifecycle, data, plan, risk, order, execution, position, review and observability coverage |

Completion / verification:

- `INN-45`: PR #42 merged as `main@a5ee5098761948025687d893807fdc2e7c7f0907`。
- `INN-46`: PR #43 merged as `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
- `INN-47`: PR #44 merged as `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
- `INN-48`: default readiness command verified locally on 2026-05-03 13:54 CST /
  2026-05-03T05:54Z with `186 passed, 1 warning`。

Go:

- 可以继续规划新的 fake / recorded / local evidence issue，但必须有单独 user approval、issue、
  branch、owner、write scope、forbidden scope 和 activation guard。
- 新 issue 仍必须从 structured validation、canonical `CandleSeries` 或
  `ExecutionReport(source="broker")` projection boundary 开始，不能直接接真实服务。
- 若需要新增 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、`CandleSeries`、
  `MarketStateSnapshot`、`ExecutionReport`、`PositionState` 或 `TradeReview` 字段，先提交 CCR。

No-go remains:

- real external LLM provider calls
- live / network data, MCP realtime, broker feed
- TV paper broker, Tradovate, live broker, external API / feed
- token / secret handling, vendor account, broker account, captcha, permissions
- real orders
- 把 `INN-45` / `INN-46` / `INN-47` 的 fake / recorded / local gate 写成真实外部依赖已接入

### 2.1.3 Ninth-Batch Offline Readiness

`INN-50` / `INN-51` / `INN-52` 已由 `Main Session Codex` review / merge 到
`main@88fe8edbc463c4e24596275b93acf1a526d28ca6` 后启动 `INN-53`。第九批仍只证明
offline、deterministic、fake / recorded / local evidence readiness，不授权真实外部依赖。

Ninth-batch activation guard for `INN-53`:

- `INN-50` / `INN-51` / `INN-52` 必须已经完成并进入 review / merged。
- `Main Session Codex` 必须重新确认 branch、write scope、forbidden scope、open CCR 和 latest main commit。
- 如任一交付发现 contract 不足，必须先提交 CCR，不能用 QA matrix 绕过。

Ninth-batch gates and evidence:

| Gate | Issue | Local command | Required offline evidence |
| --- | --- | --- | --- |
| offline LLM provider preflight / redaction | `INN-50` | `python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | fake provider preflight requires `network_access=False`, stable response fixture order and `OFFLINE_LLM_REDACTION_SENTINEL`; forbidden provider fields, credentials and unredacted values never echo into planning rejection reasons or executable input |
| recorded session continuity / snapshot hydration | `INN-51` | `python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py` | recorded multi-session fixture hydrates canonical `CandleSeries`; duplicate timestamps, session continuity gaps and watermark mismatch fail closed at `[data]`; snapshot recent candles, latest price and raw refs remain traceable |
| fake broker idempotency / out-of-order command guard | `INN-52` | `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` | duplicate filled / partial broker evidence is idempotent for report and position lifecycle refs; out-of-order terminal cancel / reject / expire evidence prevents late fill projection and keeps raw payload behind sanitized `raw_ref` |
| ninth-batch regression readiness | `INN-53` | `python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` | focused matrix covers `INN-50` / `INN-51` / `INN-52` plus existing Unicorn / OTE lifecycle, data, plan, risk, order, execution, position, review and observability coverage |

Completion / verification:

- `INN-50`: PR #51 merged as `main@95c1611167c1bbb372bf9e4c14edf02f6c40ffda`。
- `INN-51`: PR #52 merged as `main@20bd29dc71c0b26b257ccbadf468e190cb544c9a`。
- `INN-52`: PR #53 merged as `main@88fe8edbc463c4e24596275b93acf1a526d28ca6`。
- `INN-53`: default readiness command verified locally on 2026-05-03 15:13 CST /
  2026-05-03T07:13Z with `204 passed, 1 warning`。

Go:

- 可以继续规划新的 fake / recorded / local evidence issue，但必须有单独 user approval、issue、
  branch、owner、write scope、forbidden scope 和 activation guard。
- 新 issue 仍必须从 structured provider preflight、canonical `CandleSeries` 或
  `ExecutionReport(source="broker")` projection boundary 开始，不能直接接真实服务。
- 若需要新增 `ProfileNarrativeInput`、`MarketNarrative`、`TradingPlan`、`CandleSeries`、
  `MarketStateSnapshot`、`ExecutionReport`、`PositionState` 或 `TradeReview` 字段，先提交 CCR。

No-go remains:

- real external LLM provider calls
- live / network data, MCP realtime, broker feed
- TV paper broker, Tradovate, live broker, external API / feed
- token / secret handling, vendor account, broker account, captcha, permissions
- real orders
- 把 `INN-50` / `INN-51` / `INN-52` 的 fake / recorded / local gate 写成真实外部依赖已接入

### 2.1.4 Eleventh-Batch HTF Bar-Driven Offline Readiness

`INN-64` / `INN-66` 完成后，`INN-67` 只收口最终 readiness matrix。它不引入新的 production
semantics，不替代 future HTF context contract，也不授权真实外部依赖。

Eleventh-batch activation guard for `INN-67`:

- `INN-64` offline HTF fixture policy gate 已完成并合入主分支。
- `INN-65` snapshot / plan wiring review 无 CCR / blocker。
- `INN-66` runner multi-timeframe fail-closed gates 已完成并合入主分支。
- 开始 QA 前必须重新确认当前时间、latest main、open CCR state、write scope 和 forbidden scope。

Go:

- 可以把 M1 bar-driven replay 作为 offline / deterministic orchestration baseline 使用。
- 可以在后续单独 issue 中继续扩展 offline HTF fixture，但默认只允许 M5 / M15 / H1 来自完整、
  连续、closed local M1 buckets。
- 可以继续用 `M1BarDrivenRunner.required_snapshot_timeframes` 验证 snapshot / plan / setup /
  risk / order / execution / position / review fail-closed localization。
- 后续若需要新增 `CandleSeries`、`MarketStateSnapshot`、`TimeframeState`、`MarketNarrative`、
  `TradingPlan` 或 runner result 字段，先提交 CCR。

No-go remains:

- H4 / D1 deterministic aggregation，除非先接受 session / calendar policy 或 versioned recorded
  HTF fixture。
- true HTF bias、true HTF narrative、DOL readiness、H1 / H4 orderflow readiness、full backtest
  readiness 或 live market context readiness。
- live feed、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API、
  external database、external LLM、credentials、broker account、trading permission 或真实订单。
- 把 synthetic HTF fixture、small local real-data slice 或 recorded payload 写成 live capability。
- 用 production semantic change 绕过 failing regression matrix。

### 2.1.5 M2 INN-EXEC-B Post-Fill Bar-Step Monitor Acceptance Readiness

`INN-126` 是 M2 `INN-EXEC-B` 唯一的 acceptance / replay regression / runbook
batch。它在 `INN-121` spec 与 `INN-122` 实施基础上落地：closed-bar 驱动的
SL / TP1 / TP2 / EOD / same-bar 优先级路径、§7.1.1 PositionState 转移、§6.5.2.5
fail-closed table，以及 runner-level `[data]` / `[position]` skip_reason 路由。

完成态满足：

1. `tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py` 14 项断言
   覆盖 §6.5.2.4 优先级矩阵 6 个场景（SL hit、TP1 partial、TP1 → TP2
   full close、TP1 → SL trim、EOD force close、same-bar SL+TP envelope
   conservative pessimistic）和 §6.5.2.5 fail-closed table ≥ 6 项
   （open bar via runner [data]、malformed envelope via runner [position]、
   open bar direct monitor、naive ts_utc、symbol mismatch、closed PositionState、
   exit overflow、trailing-active without CCR，及 high<low envelope 直测）。
2. 每个 priority 场景断言 exit `ExecutionReport` 的 `intent_phase=exit`、
   `exit_reason`、`status`、`filled_quantity`、`avg_fill_price`、`triggered_by`
   指向 `uuid5(NAMESPACE_URL, "candle:{symbol}:{timeframe.value}:{ts_utc.isoformat()}")`
   且 `kind=candle` / `context=market_data`、`source=paper_sim`、`fees=0`、
   `slippage=0`、`reported_at >= filled_at`、`filled_at = bar.ts_utc + timeframe.seconds()`。
3. 每个 priority 场景断言 §7.1.1 转移：`status` 由 `open` 走到 `partial` /
   `closed`、`closed_at = ExecutionReport.filled_at`、`realized_pnl` 为
   `sum(filled_quantity * (avg_fill_price - avg_entry_price) * direction_sign * point_value)`，
   point_value 默认 MNQ `$2`。
4. fail-closed 场景必须断言失败阶段（`[data]` / `[position]`）和 `skip_reason`
   字符串前缀，禁止只断言"通过/不通过"；direct monitor 失败必须 `pytest.raises`
   带 spec-derived match string。
5. fixtures 完全 in-memory（no new raw CSV），`tests/fixtures/replay_data/`
   保持只读；`tests/fixtures/m1_post_fill_replay.py` 是新增 helper，复用
   M1 closed-bar / OrderIntent / RiskDecision / PositionState / TradingPlan
   public contracts，不读 detector 私有结构、broker、LLM 或 external API。
6. 不修改 `INN-122` 引入的 `tests/unit/trade_manager/test_lifecycle_post_fill.py`
   / `tests/unit/replay/test_post_fill_runner.py`。它们仍在 readiness command
   中作为 cross-check unit baseline。
7. 不修改 `tests/fixtures/m1_unicorn_replay.py` /
   `tests/fixtures/m1_ote_replay.py` / `tests/fixtures/m1_replay_data.py`
   及对应 sample CSV。`INN-126` 的 fixture 使用独立 fixed-flow stub 与
   合成 closed-bar，不污染 entry-only gate。

保持 `backlog` / blocked 的条件：

- 任何场景需要修改 `src/ict_trader/` 业务代码、`docs/m1/contracts.md` §6.5.2 /
  §7.1.1、detector / planning / setup_engine / risk / order / lifecycle /
  monitor / runner 实现来通过测试。
- 任何场景需要 mock `PostFillBarStepMonitor`、用 `mark_position_closed()`
  绕过 exit `ExecutionReport` 路径、或在 fixture 里反向 §6.5.2.4 conservative
  pessimistic 优先级。
- 任何场景需要 trailing SL 在 M2 spec 启用 / 真实 broker post-fill
  projection / live feed / TV paper broker / Tradovate / external API /
  external LLM / credentials / account permission / trading permission 或真实订单。
- 任何场景把 closed-bar fixture / pseudo-live evidence 写成 realtime / live /
  broker / production readiness。

Go / no-go:

- Go: deterministic closed-bar fixture（in-memory）-> `M1BarDrivenRunner.run`
  -> `paper_executor.execute` entry fill -> `PostFillBarStepMonitor.evaluate`
  -> `apply_execution_report_to_position_state` -> 断言 exit
  `ExecutionReport` + `PositionState` + `realized_pnl` 全字段。
- No-go: 接 broker / live feed / external API / LLM / credentials / 真实
  订单；改 `src/ict_trader/`；改 `docs/m1/contracts.md` §6.5.2 / §7.1.1；
  改 `tests/unit/.../test_lifecycle_post_fill.py` 或 `test_post_fill_runner.py`；
  改 sample fixtures `m1_unicorn_replay_fixture` / `m1_ote_replay_fixture`；
  在 fixture 中倒推 trigger 顺序绕过 §6.5.2.4 priority。

### 2.2 Individual Gate Commands

Unicorn detector -> snapshot gate:

```bash
python -m pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py
```

Unicorn setup -> order gate:

```bash
python -m pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py
```

Unicorn lifecycle gate:

```bash
python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py
```

OTE lifecycle gate:

```bash
python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py
```

Deterministic replay data hydration gate:

```bash
python -m pytest tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
```

Paper-sim execution gate:

```bash
python -m pytest tests/acceptance/test_m1_paper_sim_execution_gate.py
```

Broker projection contract review gate:

- `INN-32` / `CCR-0003` 是文档治理 gate，没有 broker adapter runtime command。
- `INN-37` 是第一个 fake / local broker projection runtime gate：

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

该 gate 必须通过后，才允许单独 issue 讨论任何 real paper / live broker work。

Replay observability gate:

```bash
python -m pytest tests/acceptance/test_m1_replay_observability_gate.py
```

Structured narrative / plan gate:

```bash
python -m pytest tests/acceptance/test_m1_structured_narrative_plan_gate.py
```

Fake / recorded LLM narrative boundary gate:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

INN-40 focused variant with planning builder coverage:

```bash
python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

INN-45 offline orchestration harness with planning builder coverage:

```bash
python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

INN-50 offline provider preflight / redaction focused gate:

```bash
python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py
```

Local historical data ingestion gate:

```bash
python -m pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

Bar-driven runner readiness gate:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py
```

Offline HTF / multi-timeframe fixture policy gate:

```bash
python -m pytest tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py
```

Eleventh-batch HTF bar-driven final readiness gate:

```bash
python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_offline_htf_aggregation_policy.py tests/unit/replay/test_bar_driven_runner.py tests/unit/planning/test_builder.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py tests/unit/trade_manager/test_paper_sim_execution.py tests/unit/trade_manager/test_lifecycle.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py tests/acceptance/test_m1_replay_observability_gate.py
```

Recorded external market data import gate:

```bash
python -m pytest tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

INN-46 recorded vendor normalization focused gate:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

INN-51 recorded session continuity / snapshot hydration focused gate:

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py
```

INN-47 fake broker command lifecycle focused gate:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

INN-52 fake broker idempotency / out-of-order command focused gate:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

全部 M1 acceptance gates:

```bash
python -m pytest tests/acceptance
```

相关 focused 回归:

```bash
python -m pytest tests/unit/trading_flow/test_ote_flow.py
python -m pytest tests/unit/trading_flow/test_unicorn_flow.py
python -m pytest tests/unit/trade_manager/test_lifecycle.py
python -m pytest tests/unit/trade_manager/test_paper_sim_execution.py
python -m pytest tests/unit/planning
```

## 3. 失败阶段定位

Replay acceptance 的断言消息必须带阶段前缀，便于定位责任边界。

| Prefix | 负责定位 |
| --- | --- |
| `[data]` | 本地 replay data source、recorded external / recorded vendor matrix、offline HTF fixture hydration、manifest containment、session continuity、duplicate timestamp、watermark、HTF bucket completeness、future leakage、`Candle` / `CandleSeries` 输入是否确定性可复现。 |
| `[projection]` | detector output 是否投影成 contract-visible `MarketStructureEvent`。当前只用于 Unicorn detector gate。 |
| `[snapshot]` | replay fixture、`MarketStateSnapshot` build warning、recent candles hydration、required M1 / M5 / M15 / H1 `timeframe_states`、latest price、snapshot-visible refs、required evidence。 |
| `[plan]` | recorded LLM prompt / response envelope、offline provider preflight、redaction sentinel、forbidden provider field suppression、offline orchestration response order、multi-response rejection taxonomy、`TradingPlanBuildResult.status`、`MarketNarrative`、`TradingPlan` 是否存在，方向、setup allow-list、session、`draw_on_liquidity` 是否可解析、confirmed 且来自 liquidity / key_level evidence。 |
| `[setup]` | `SetupDecision` 是否 fail-closed 或 confirmed，evidence refs 是否可解析。 |
| `[risk]` | `RiskDecision` 状态、rejection reasons、position sizing。 |
| `[order]` | `OrderIntent` 是否只在 approved risk 后进入 `ready` / `submitted`。 |
| `[execution]` | `ExecutionReport` / simulated fill 是否只来自 approved ready / submitted `OrderIntent`，fake broker command lifecycle、duplicate fill idempotency、out-of-order terminal command guard、non-fill、partial 和 raw-ref guards 是否符合 contract。第四批 `INN-27` 在 `CCR-0002` 后引入。 |
| `[position]` | `PositionState` lifecycle、open / partial guard、duplicate lifecycle ref guard、out-of-order terminal no-open guard、non-fill no-open guard、时间字段和 `OrderIntent` / `ExecutionReport` traceability。 |
| `[review]` | `TradeReview` skeleton 的 plan / setup / candidate / risk / order / execution / position 引用链。 |

定位原则：

- `[data]` 失败先检查 deterministic fixture source、recorded manifest / payload、offline HTF bucket completeness、vendor alias normalization、session continuity、watermark、resolved path containment 和 source tags，不接外部数据源临时补洞。
- `[snapshot]` 失败先检查 `tests/fixtures/`、recent candles、required timeframe state、latest price 和 snapshot-visible refs，不要读取 legacy detector 私有结构补洞。
- `[plan]` 失败先检查 recorded prompt / response envelope、provider preflight request、redaction sentinel、offline orchestration response order、taxonomy code、deterministic profile / narrative builder、`TradingPlanBuildResult.rejection_reasons`、DOL ref 或 fixture 的 `TradingPlan` 输入，不让 setup 直接读取 narrative 文本。
- `[setup]` 失败先检查 `setup_engine` 的 fail-closed 条件和 evidence refs。
- `[risk]` 失败先检查 `RiskBudget`、account equity、open positions 和 daily loss 输入。
- `[order]` 失败先检查 `RiskDecision` 与 `OrderIntent` traceability，不绕过 risk 生成 order。
- `[execution]` 失败先检查 accepted `ExecutionReport` contract、paper-sim executor、fake broker projection helper、fake command evidence、duplicate report key、out-of-order terminal evidence、`raw_ref` 和 filled vs non-fill status，不把 fill 语义塞进 `OrderIntent`。
- `[position]` / `[review]` 失败先检查 `trade_manager` lifecycle helper、idempotent lifecycle refs 和 `execution_report` refs，不新增 broker / paper execution contract。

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

### 3.2 M1BarDrivenRunner Failure Localization

`M1BarDrivenRunner` 的每根 bar 输出 `M1BarDrivenCandleResult`。排障时先看：

- `failure_stage`: runner 判定的 fail-closed 阶段，值域与 acceptance prefix 一致。
- `skip_reason`: 面向 QA 的阶段前缀说明，例如 `[snapshot] MarketStateSnapshot.symbol must
  match processed Candle.symbol`。
- `audit_summary`: artifact-friendly trace summary，继续按 object presence、object status 和
  trace ids 汇总。

不要只用 `ReplayAuditSummary.stage(...).status` 推断 runner 失败阶段。`ReplayAuditSummary`
可能已经捕获到对象，因此 stage summary 为 `pass`，但 runner 仍因 contract guard fail closed。
典型例子：

- snapshot 对象存在且无 `build_warnings`，summary 的 `[snapshot]` 为 `pass`；如果该
  `MarketStateSnapshot.symbol` 与当前 `Candle.symbol` 不一致，runner 必须返回
  `failure_stage="snapshot"` 和 `[snapshot]` `skip_reason`。
- `RiskDecision.rejected` 被正确生成时，summary 的 `[risk]` 为 `pass` 且
  `subject_status="rejected"`；runner 的 `failure_stage` 才说明该 bar 是否停止在 `[risk]`。
- paper-sim executor 抛错时，runner 返回 `failure_stage="execution"`；此时没有
  `ExecutionReport` 对象，summary 的 `[execution]` 可以是 `not_applicable`。

因此 INN-61 之后的 bar-driven regression 必须同时断言 runner localization fields 和
summary trace surface，避免把“对象被捕获”误读为“该阶段业务通过”。

### 3.3 Entry Setup Smoke Summary

`ict_trader.replay.entry_setup_smoke` 的 CLI stdout 必须是单个 JSON object，方便 QA、
runbook 和自动化 gate 读取。字段含义：

| Field | Meaning |
| --- | --- |
| `setup` | CLI 请求的 setup，当前只允许 `unicorn` 或 `ote`。 |
| `scenario_id` | repo-local replay fixture scenario id，用于定位具体 fixture。 |
| `failure_stage` | runner 判定的 fail-closed 阶段；happy path 必须是 `null`。 |
| `skip_reason` | 带 `[data]` / `[snapshot]` / `[plan]` / `[setup]` / `[risk]` / `[order]` / `[execution]` / `[position]` / `[review]` 前缀的失败原因；happy path 必须是 `null`。 |
| `setup_decision_status` | `SetupDecision.status`，happy path 为 `confirmed`。 |
| `candidate_id` | `TradeCandidate.id`，happy path 必须存在。 |
| `risk_status` | `RiskDecision.status`，happy path 为 `approved`。 |
| `order_status` | `OrderIntent.status`，happy path 为 `ready`。 |
| `execution_status` | deterministic paper-sim `ExecutionReport.status`，happy path 为 `filled`。 |
| `position_status` | 当前 lifecycle 的 `PositionState.status`，happy path 为 `open`。 |
| `review_id` | `TradeReview.id`，happy path 必须存在。 |
| `audit_stage_statuses` | `ReplayAuditSummary.stage_statuses()`，必须包含 data / snapshot / plan / setup / risk / order / execution / position / review。 |
| `audit_stage_subject_statuses` | 每个 audit stage 捕获的业务对象状态，排障时用于区分 summary presence 和真实业务状态。 |

常见 `failure_stage` 排查方式：

- `data`: 先看本地 fixture、closed candle、strict ordering、symbol / timeframe 和 source path。
- `snapshot`: 先看 `build_snapshot()`、`recent_candles`、`timeframe_states`、snapshot-visible refs 和 `build_warnings`。
- `plan`: 先看 `build_trading_plan()`、allowed directions、allowed setup、DOL ref、no-trade conditions 和 session。
- `setup`: 先看 Unicorn / OTE `SetupDecision` fail-closed conditions 与 evidence refs；OTE 仍需要现有 `STRUCTURE:mss|bos` evidence。
- `risk`: 先看 `RiskBudget`、account equity、open positions、daily loss 和 rejection reasons。
- `order`: 先看 `RiskDecision.approved` 是否真实存在，不能跳过 risk 生成 order。
- `execution`: 先看 deterministic paper-sim price path、entry touch、non-fill / expired status 和 executor errors。
- `position`: 先看 `ExecutionReport.filled`、position lifecycle guard 和 duplicate lifecycle refs。
- `review`: 先看 `TradeReview` skeleton 的 plan / setup / candidate / risk / order / execution / position traceability。

No-go:

- 不用 audit summary pass 状态掩盖 non-null `failure_stage`。
- 不把 `position_status="open"` 伪写成 closed；closed lifecycle 需要单独 fixture / contract 支撑。
- 不读取 detector private model、legacy `pda_engine` 私有结构或 raw adapter payload 来补 summary。
- 不接 live feed、Databento、broker、external API / LLM、credentials、account、trading
  permission 或 real orders。

### 3.4 Real Historical Entry Setup Validation Summary

`INN-87` 的 real historical gate 使用同一个 `EntrySetupSmokeSummary`，但语义不同：

```text
local historical sanitized real-data slice
  -> LocalHistoricalCandleSource.load_bar_stream
  -> M1BarDrivenRunner
  -> detector-backed MarketStateSnapshot by default
  -> none / structured TradingPlan source
  -> [plan] fail closed when plan_source=none
  -> [setup] fail closed when structured plan is accepted but setup is not directional
```

关键字段判读：

| Field | Expected current meaning |
| --- | --- |
| `replay_source_kind` | `local_historical`，说明 candle 来自 local historical replay provider，不是 repo fixture 或 realtime feed。 |
| `replay_provider` | `ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream`。 |
| `manifest_path` | Versioned repo manifest: `tests/fixtures/replay_data/local_historical_manifest.json`。 |
| `data_slice_id` | 默认仍是 `m1-user-nq-06-26-1m-realdata-slice`；setup evidence / bearish MSS datasets 必须通过 explicit `--dataset-id` opt in。 |
| `data_slice_paths` | Repo sanitized small-slice path；不是 full raw user CSV。 |
| `snapshot_source` | 默认 `detector`；`none` 是显式 snapshot-negative probe；`fixture` 只表示显式 fixture/manual snapshot source。 |
| `snapshot_provider` | 默认 `ict_trader.market_state.build_detector_backed_snapshot`。 |
| `plan_source` | 默认 `none`；`structured` 是 public deterministic provider path，不是 LLM 或 manual fixture。 |
| `plan_provider` | `structured` 时为 `ict_trader.planning.DeterministicTradingPlanProvider`。 |
| `plan_build_status` | `structured` real-data path 当前应为 `accepted`，说明 DOL evidence 已经被 structured provider 接受。 |
| `failure_stage` | 默认 real-data path 当前应为 `plan`；structured real-data path 当前应为 `setup`；显式 `snapshot_source=none` 时应为 `snapshot`；missing dataset 时应为 `data`。 |
| `skip_reason` | 必须带 `[data]`、`[snapshot]`、`[plan]` 或 `[setup]` 前缀，作为失败归因的权威字段。 |

能力边界：

- 可以验证真实历史 K 线的 manifest、UTC timestamp、OHLCV、closed-bar stream 和 source metadata
  能进入 replay summary。
- 可以验证 local historical default 会进入 detector-backed `MarketStateSnapshot`，但无 plan 时
  fail closed，不生成 `SetupDecision`、`TradeCandidate`、`RiskDecision`、`OrderIntent`、
  `ExecutionReport`、`PositionState` 或 `TradeReview`。
- 可以验证 structured plan source 通过 public provider 接受 snapshot-visible BSL / SSL DOL
  evidence，然后在 `[setup]` 因 `MarketStateSnapshot.structure_map.current_direction` 不可判定方向
  fail closed。
- 可以验证 `[data]`、`[snapshot]`、`[plan]`、`[setup]` negative stages；其中
  `audit_stage_statuses["setup"]="pass"` 只说明 setup object capture 完成，不等于业务通过。
- 不能声称 raw real M1 candles alone 已经可以生成 executable setup；业务边界必须看
  `failure_stage`、`skip_reason`、`audit_stage_subject_statuses` 和下游对象是否缺失。

距离 realtime candle adapter 的剩余 gap：

- 需要单独 realtime / recorded-live adapter contract，定义 candle closedness、sequence、
  watermark、symbol / session calendar、disconnect / duplicate / gap 处理。
- 需要增强 detector-backed `MarketStateSnapshot` generator，把 closed candles 转成足以解析
  DOL 和 setup evidence 的 structure / liquidity evidence，并通过 acceptance 覆盖。
- 需要让 `MarketStateSnapshot.structure_map.current_direction` 或等价 public evidence 达到 setup
  可判定方向；不能从 candles 直接合成 setup。
- 需要独立 live / broker / credentials / account / permission guard；`INN-87` 不授权这些范围。

### 3.5 Fifteenth-Batch Real K-Line Evidence Chain Activation Summary

`INN-83` records the next activation boundary for the current local historical path:

```text
local_historical sanitized NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL evidence
  -> structured TradingPlan source
  -> setup-stage smoke summary or specific fail-closed reason
```

Activation order:

1. `INN-84` (`ict-market-structure`) produces or rejects snapshot-visible liquidity / key-level /
   DOL evidence from real closed candles.
2. `INN-85` (`ict-planning`) consumes structured profile / narrative plus snapshot-visible DOL; it
   does not infer a plan directly from raw candles.
3. `INN-86` (`ict-trading-flow`) runs only after `INN-84` and `INN-85` are reviewed / merged or have
   explicit blockers, and wires the existing smoke path:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

4. `INN-87` (`ict-qa-replay`) runs last and closes acceptance / runbook / regression.

No-go for this batch:

- no realtime feed, Databento implementation, broker, external API / LLM, credentials, account
  permission, trading permission or real orders;
- no full raw user CSV in repo;
- no hard-coded DOL, manual plan, fixture/manual snapshot or fallback provider pretending to be
  detector-backed setup readiness;
- no contract changes without blocker / CCR.

Observed acceptance surface after `INN-87`: fixture Unicorn / OTE smoke still reaches review; local
historical default `plan_source="none"` remains `[plan]`; local historical + detector snapshot +
structured plan accepts BSL / SSL DOL evidence, reaches `[setup]`, and fail-closes because
`MarketStateSnapshot.structure_map.current_direction` is not directional. Negative stages cover
`[data]`, `[snapshot]`, `[plan]` and `[setup]`.

### 3.6 Sixteenth-Batch Real K-Line Direction Evidence Activation Summary

`INN-88` records the next activation boundary for the current local historical path:

```text
local_historical sanitized NQ 06-26 1m real-data slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible BSL / SSL DOL evidence
  -> structured TradingPlan accepted
  -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

Activation order:

1. `INN-89` (`ict-qa-replay`) profiles the original user NQ CSV read-only and may submit a minimal
   sanitized directional candidate slice / manifest / fixture tests. It does not modify detector or
   setup behavior.
2. `INN-90` (`ict-market-structure`) hydrates `MarketStateSnapshot.structure_map.current_direction`
   from closed candles / existing detector output inside public contracts, or files a precise
   blocker. It does not generate plan or setup.
3. `INN-91` (`ict-trading-flow`) runs only after `INN-89` and `INN-90` are reviewed / merged or have
   explicit blockers, then wires the existing smoke path:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

4. `INN-92` (`ict-qa-replay`) runs last and closes acceptance / runbook / regression.

If `INN-89` provides a new candidate dataset, use an explicit `--dataset-id <new-id>` or equivalent
configuration and record the manifest id / sanitized slice path. Do not silently replace the default
20-row dataset.

Expected acceptance surface after `INN-92`:

- fixture Unicorn / OTE smoke still reaches review;
- the fifteenth-batch 20-row real-data boundary remains explainable unless Main Session Codex
  accepts a default dataset change;
- local historical + detector snapshot + structured plan either reaches candidate / risk / order /
  execution / position / review, or fails closed with a more specific `[setup]` or downstream reason;
- negative stages cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`; if the chain reaches
  downstream objects, missing / rejected risk, order, execution, position or review states receive
  focused assertions;
- summary metadata distinguishes local historical, detector snapshot, structured plan, dataset id,
  fixture / manual source and realtime / live / broker no-go.

No-go for this batch:

- no realtime feed, Databento implementation, broker, external API / LLM, credentials, account
  permission, trading permission or real orders;
- no full raw user CSV in repo;
- no hard-coded direction, DOL, MSS / BOS, setup allow-list, risk decision, order intent or
  downstream lifecycle;
- no plan direction or fixture/manual snapshot pretending to be detector-backed directional setup
  readiness;
- no contract changes without blocker / CCR.

### 3.7 Seventeenth-Batch Real Setup Evidence QA Closure Summary

`INN-98` closes the seventeenth-batch acceptance / runbook boundary after `INN-94` / `INN-95` /
`INN-96` moved two explicit real-data setup evidence datasets past `[setup]`:

```text
explicit local_historical setup evidence dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL + directional + setup evidence
  -> structured TradingPlan accepted
  -> SetupDecision confirmed
  -> TradeCandidate
  -> RiskDecision approved
  -> OrderIntent ready
  -> paper-sim ExecutionReport filled
  -> PositionState open
  -> TradeReview skeleton
```

Recovery point:

- Unicorn dataset id:
  `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_unicorn_setup_evidence_slice.csv`),
  `as_of=2026-03-20T01:26:00Z`.
- OTE dataset id:
  `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_ote_setup_evidence_slice.csv`),
  `as_of=2026-03-20T02:09:00Z`.
- Both datasets are explicit opt-in `local_historical` manifest entries. They do not replace the
  default 20-row dataset and do not change the old bearish MSS negative boundary.

Observed acceptance surface after `INN-98`:

- repo-local Unicorn / OTE fixture smoke still reaches `TradeReview`;
- explicit setup evidence datasets reach review through detector snapshot plus structured plan;
- default 20-row real-data dataset remains `[setup] current_direction is not directional`;
- explicit bearish MSS dataset remains `[setup]` evidence-gap negative boundary for both Unicorn
  and OTE;
- no realtime feed, Databento, broker, external API / LLM, credentials, account permission,
  trading permission, full backtest or real order readiness is implied.

### 3.8 Twentieth-Batch NQ / ES / YM Setup Evidence QA Closure Summary

`INN-113` closes the twentieth-batch acceptance / runbook boundary after `INN-109` through
`INN-112` extended explicit real setup evidence beyond NQ and into ES / YM:

```text
explicit local_historical setup evidence dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> structured TradingPlan accepted
  -> SetupDecision confirmed
  -> TradeCandidate
  -> RiskDecision approved
  -> OrderIntent ready
  -> paper-sim ExecutionReport filled
  -> PositionState open
  -> TradeReview skeleton
```

Recovery point:

- NQ Unicorn dataset id:
  `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_unicorn_setup_evidence_slice.csv`),
  21 closed candles, `as_of=2026-03-20T01:26:00Z`.
- NQ OTE dataset id:
  `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_ote_setup_evidence_slice.csv`),
  31 closed candles, `as_of=2026-03-20T02:09:00Z`.
- ES Unicorn / OTE dataset id:
  `m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_es_06_26_1m_realdata_unicorn_ote_setup_evidence_slice.csv`),
  31 closed candles, `as_of=2025-12-18T02:05:00Z`.
- YM Unicorn / OTE dataset id:
  `m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice`
  (`tests/fixtures/replay_data/local_historical_ym_06_26_1m_realdata_unicorn_ote_setup_evidence_slice.csv`),
  31 closed candles, `as_of=2025-12-18T02:41:00Z`.

Observed acceptance surface after `INN-113`:

- NQ / ES / YM explicit setup evidence datasets reach `TradeReview` for their expected setup
  families with `failure_stage=null`.
- `tests/acceptance/test_m1_real_historical_setup_validation_gate.py` covers `batch` and
  `pseudo_live` runner modes for explicit setup evidence datasets.
- `tests/unit/replay/test_bar_driven_runner.py` covers direct batch vs `pseudo_live` final business
  boundary equivalence for NQ / ES / YM setup evidence paths.
- Old default NQ 20-row dataset and ES / YM smoke datasets remain `[setup] current_direction is not
  directional` negative boundaries and produce no downstream trade objects.
- `CCR-0004` remains `Proposed`; this closure does not accept registry / calendar / rollover /
  point-value production contracts.
- No realtime feed, Databento, broker, external API / LLM, credentials, account permission,
  trading permission, full backtest or real order readiness is implied.

### 3.9 M2 INN-EXEC-B Post-Fill Bar-Step Monitor Failure Localization

`INN-126` 把 `INN-122` `PostFillBarStepMonitor` 在 `M1BarDrivenRunner`
cross-bar path 上的失败定位归口到既有 `[data]` / `[execution]` / `[position]`
prefix。post-fill 链路上常见 fail-closed 路径与判读：

| 触发面 | 期望 `failure_stage` | 期望 `skip_reason` 前缀与片段 | 第一检查项 |
| --- | --- | --- | --- |
| `Candle.is_closed=False` 进入 runner（开盘 bar / forming bar） | `data` | `[data] Candle.is_closed is False` | 确认 `closed_bar_adapter` / pseudo-live producer 没有把 forming bar 写成 closed；不要在 monitor 层尝试容忍。 |
| `bar.high < bar.low` / `bar.high` / `bar.low` 缺失或非 finite Decimal（runner 路径） | `position` | `[position] post-fill monitor raised ValueError: Candle.high (...) cannot be less than Candle.low (...)` 等 | 看 fixture 是否手工伪造 bar；Pydantic Candle 已经强制 finite Decimal、必填 high/low，所以仅手工绕过 model 才会触发。 |
| `bar.ts_utc` 不是 timezone-aware UTC（直接调用 monitor） | n/a (raise) | `Candle.ts_utc must be timezone-aware` / `must be UTC` | fixture 应当统一用 `datetime(..., tzinfo=UTC)`。runner 入口由 Pydantic field validator 兜底。 |
| `OrderIntent.symbol != Candle.symbol`（caller 没按 symbol 分桶） | `position` | `[position] post-fill monitor raised ValueError: OrderIntent.symbol (...) must match Candle.symbol (...)` | runner / orchestration wrapper 必须按 symbol 分桶后再喂 monitor；跨 symbol 共用一个 `_OpenPositionsState` 是错误。 |
| `PositionState.status not in {open, partial}` 进入 view（caller 没及时收拢） | `position` | `[position] post-fill monitor raised ValueError: PostFillBarStepMonitor requires open/partial PositionState; got <status>` | `_OpenPositionsState.by_order_intent_id` 应该只保留 `open` / `partial`；CLOSED / INVALIDATED / CANCELLED 不进 view。 |
| `OrderIntent.stop_price is None` / `target_prices` 为空 | `position` | `[position] post-fill monitor raised ValueError: OrderIntent.stop_price is required ...` 等 | 通常先在 order_engine `_validate_ready_payload` 兜底；只有手工绕过 model 才会到达 monitor。 |
| 累积 exit `filled_quantity` 即将超过 entry filled total | `position` | `[position] post-fill monitor raised ValueError: cumulative exit filled_quantity would exceed entry filled total: entry=... cumulative_exit=...` | 检查 caller 维护的 `exit_filled_total`；同 bar 多 exit 必须按 §6.5.2.4 顺序排队，不允许并发覆盖。 |
| `OpenPositionView.trailing_active=True`（trailing 在 M2 默认 disabled） | `position` | `[position] post-fill monitor raised ValueError: trailing SL is disabled in M2; enabling trailing requires a CCR` | trailing policy 字段尚未走 CCR；fixture 里禁止直接置 `trailing_active=True`。 |
| Exit `ExecutionReport.intent_phase=exit` / `triggered_by` / `exit_reason` 与 spec 不一致 | `execution` | `[execution] ...` | 走 `ExecutionReport` Pydantic `_validate_status_payload`；不要在 fixture 里手工拼装 exit report 来"模拟"monitor 输出。 |

定位原则：

- post-fill 失败先看 runner `M1BarDrivenCandleResult.failure_stage` /
  `skip_reason`；不要只用 `audit_summary.stage(...).status` 判断。
- monitor 自身保持 stateless；caller（`M1BarDrivenRunner._OpenPositionsState`）
  负责按 `OrderIntent.id` 维护跨 bar 的 `exit_filled_total` / `tp1_partial_filled`。
- §6.5.2.4 conservative-pessimistic 同 bar SL 优先 TP 由 monitor 锁定，不
  允许 fixture 反向。验收 gate `tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py::test_post_fill_same_bar_sl_and_tp_envelope_picks_sl_first`
  是回归保护。
- §7.1.1 `closed_at = ExecutionReport.filled_at`（即 `bar.ts_utc + timeframe.seconds()`）
  与 `realized_pnl = sum(filled_quantity * (avg_fill_price - avg_entry_price) * direction_sign * point_value)`
  锁定。MNQ 默认 `point_value=$2`，其它 instrument 必须显式传 `point_value`。
- exit `ExecutionReport.triggered_by` 必须用 `EntityRef(kind="candle", context="market_data", id=uuid5(NAMESPACE_URL, "candle:{symbol}:{timeframe.value}:{ts_utc.isoformat()}"))`。
  fixture / runner 不得用其他 `id` 推导方式覆盖。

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
python -m pytest tests/unit/data_pipeline/test_local_historical_source.py
python -m pytest tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
```

该 gate 不访问 TradingView、MCP、live feed、broker feed、外部数据库或网络下载。

## 6. Recorded External Market Data Import Source

`INN-36` 的 recorded external market data 来源是：

```text
tests/fixtures/replay_data/recorded_external_manifest.json
```

manifest v1 只允许本地 recorded JSON / CSV payload files，当前 source-specific schema 为
`tradingview_ohlcv_v1`：

```text
RecordedExternalCandleSource
  -> RecordedExternalCandleDataset
  -> CandleSeries
  -> tests/fixtures/m1_unicorn_replay.py 或 tests/fixtures/m1_ote_replay.py
  -> MarketStructureEvent.raw_ref(candle_series)
  -> build_market_state_snapshot(...)
```

`INN-41` 在同一个 manifest 中扩展 offline matrix：

- `m1-unicorn-bullish-detector-snapshot-gate`: `MNQ` / `1m` / JSON。
- `m1-ote-bullish-lifecycle-replay-gate`: `MNQ` / `1m` / CSV。
- `m1-es-5m-session-rollover-matrix`: `ES` / `5m` / JSON；UTC timestamps 对应
  `America/New_York` local session date rollover，`data_watermark` 等于最新 closed candle。
- `m1-mnq-1m-multi-session-continuity-gate`: `MNQ` / `1m` / multi-session JSON；连续
  UTC candles 对应 `America/New_York` local session date rollover，用于验证 session continuity
  和 snapshot hydration。

`INN-46` 继续在本地 recorded boundary 内扩展 vendor normalization fixture：

```text
tests/fixtures/replay_data/recorded_vendor_manifest.json
  -> tests/fixtures/replay_data/recorded_vendor_columnar_mnq_1m.json
```

该 vendor fixture 覆盖 columnar payload、`data` / `rows` alias、nested metadata、
timeframe / field alias normalization，以及 manifest resolved-path containment / symlink escape
guard。它仍只输出 canonical `CandleSeries`，不把 source-specific raw bars 传给 detector /
snapshot / setup / risk / order。

必填 metadata：

- `source_id`
- `dataset_id`
- `external_source="tradingview_recorded_export"`
- `source_schema="tradingview_ohlcv_v1"`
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

- recorded bar timestamp 必须是 timezone-aware UTC，不允许静默转换非 UTC 时间。
- source metadata / row-level `timezone` 若存在，必须匹配 `timestamp_timezone="UTC"`。
- source metadata / row-level `symbol`、`timeframe` 和 `source_schema` 若存在，必须匹配
  dataset metadata。
- recorded bar timestamp 必须严格递增，不允许乱序或重复。
- recorded session continuity 必须匹配 timeframe step；gap 或 duplicate timestamp 必须 fail closed。
- `high >= open/low/close` 且 `low <= open/high/close`。
- recorded bar 必须是 closed bar；open / moving bar 必须 fail closed。
- `data_watermark` 不得早于最新 candle timestamp，也不得晚于 `as_of`。
- unsupported manifest schema、invalid session timezone、session rollover metadata mismatch、
  symbol / timeframe mismatch 和 watermark mismatch 都必须 fail closed。
- columnar payload、nested metadata 和 vendor field aliases 必须显式 normalize；unsupported
  aliases、missing required field、manifest path escape 或 symlink escape 必须 fail closed。
- multi-session fixture 必须可以 hydrate `MarketStateSnapshot.recent_candles`、latest price 和
  `MarketStructureEvent.raw_ref`，不得绕过 canonical `CandleSeries`。
- 所有 recorded external data quality error 必须 fail closed，并由
  `RecordedExternalDataError` 输出 `[data]` 前缀。

运行：

```bash
python -m pytest tests/unit/data_pipeline/test_recorded_external_source.py
python -m pytest tests/acceptance/test_m1_recorded_external_market_data_import_gate.py
```

该 gate 不访问 live TradingView、MCP realtime、broker feed、外部数据库、网络下载或
credentials；source-specific raw bars 不得绕过 `CandleSeries` / `MarketStateSnapshot`
进入 setup、risk、order、position 或 review。

## 7. Broker Projection Readiness

`INN-32` / `CCR-0003` 已接受 broker adapter -> `ExecutionReport` projection boundary。该结论不启动 broker adapter implementation，也不授权接 TV paper broker、Tradovate、live broker、external API、token、secret 或真实订单。

`INN-37` 的首个本地 fake gate:

```bash
python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py
```

该 gate 只验证 adapter-local fake evidence 可以投影为 `ExecutionReport(source="broker")`，
并通过 `raw_ref.context="broker_adapter"` 保留 traceability；不连接任何真实 broker。

`INN-42` 在同一 fake / local boundary 内扩展 lifecycle guards：accepted / confirmed /
cancelled / expired 不得打开 position；rejected / ambiguous 必须 fail closed 且保留
`rejection_reasons`；single-report `partially_filled` 必须满足 `0 < filled_quantity <
OrderIntent.quantity`。所有 broker-path `PositionState` / `TradeReview` traceability 仍只能通过
`ExecutionReport(source="broker")` 和 sanitized adapter `raw_ref`。

`INN-47` 继续在同一 fake / local boundary 内扩展 command lifecycle projection：adapter-local
`COMMAND_REQUESTED` evidence fail-closed 为 rejected broker `ExecutionReport`，`COMMAND_ACCEPTED`
映射 accepted，`COMMAND_REJECTED` 映射 rejected 且必须保留 sanitized rejection reason。
evidence status / kind mismatch 必须 fail closed。rejected risk、draft order 或 cancelled intent
不得生成 filled report；raw payload、native order id、account id、DOM text 和 adapter state 不得进入
contract-facing objects。

`INN-52` 继续在同一 fake / local boundary 内扩展 idempotency / out-of-order guard：duplicate
filled / partially filled evidence 只能产生一个 broker `ExecutionReport` 和一个 position
lifecycle ref；out-of-order terminal rejected / cancelled / expired evidence 必须阻止 late fill
projection，不得打开 position。该 guard 不引入 native broker id、multi-fill ledger、replace /
OCO / bracket lifecycle、account sync 或 reconciliation 字段。

Future broker adapter activation gate:

- `CCR-0003` / ADR-007 已合入主分支。
- 新 issue 明确 owner、branch、write scope、forbidden scope 和 target broker stage。
- 首个实现必须先用 fake / local adapter evidence tests 验证 projection。
- M1 core 只接收 `ExecutionReport(source="broker")`；不得让 Trading Flow、`PositionState` 或 `TradeReview` 依赖 `adapters/broker.models.Order`、`OrderResponse`、native broker status 或 raw payload。
- `source="broker"` report 必须携带 `raw_ref`，指向 adapter-local sanitized evidence。
- `PositionState.open` / `partial` 只能由 `filled` / `partially_filled` `ExecutionReport` 驱动。
- fake command requested / accepted / rejected 只表达 command lifecycle，不表达真实 broker
  connectivity、native broker id 或 live order status。
- duplicate filled / partially filled evidence 必须 idempotent；position lifecycle refs 不能重复应用。
- out-of-order terminal evidence 优先于 late fill，且 terminal report 的 `raw_ref` 必须指向 terminal evidence。
- single-report `partially_filled` 必须满足 `0 < filled_quantity < OrderIntent.quantity`；
  等于或超过 full quantity 的 partial evidence 必须 fail closed，不得打开 position。

Projection failure triage:

- `[execution]` rejected：先看 adapter projection 是否正确映射 explicit broker rejection / validation failure，并确认 `rejection_reasons` 非空。
- `[execution]` accepted：只说明 broker / adapter 接受或确认了订单但没有 fill，不得打开 position。
- `[execution]` expired / cancelled：不得携带 fill fields，不得打开 position。
- `[execution]` duplicate：不得重复生成 filled / partially filled report，也不得重复应用 lifecycle ref。
- `[execution]` out-of-order terminal：cancelled / rejected / expired terminal evidence 必须阻止 late fill projection。
- `[position]` open 出现在非 fill broker report 后，属于 contract violation。
- 发现需要 `unknown` state、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle 或 account sync 字段时，停止实现并提交新的 CCR。

## 8. 外部依赖 Readiness Guard

以下 guard 用于判断第九批之后的 external LLM、external market data 或 broker adapter
issue 是否可以从 `backlog` 提升到 `todo`。这些 guard 不是真实外部服务实现授权；它们只说明
最小前置条件，并且仍需单独 user approval、issue、branch 和 guard。

### 8.1 External LLM narrative / profile

可以考虑提升到 `todo` 的条件：

- `python -m pytest tests/unit/planning tests/acceptance/test_m1_structured_narrative_plan_gate.py` 本地通过。
- `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` 本地通过。
- `python -m pytest tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` 本地通过。
- `python -m pytest tests/unit/adapters/test_llm_provider_preflight.py tests/unit/adapters/test_llm_offline_orchestration.py tests/unit/adapters/test_llm_recorded_response.py tests/unit/planning tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` 本地通过。
- 新 issue 明确 LLM 只产生 structured narrative / profile candidate，不直接生成 `OrderIntent`。
- LLM output 必须先落到现有 `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult` validation path。
- 下一阶段仍必须先保留 fake / recorded local LLM multi-response fixture、provider-agnostic envelope
  和 offline orchestration harness；provider preflight 必须证明 `network_access=False`、redaction
  sentinel 和 forbidden field suppression；acceptance gate 不能依赖网络、token 或 provider availability。
- provider prompt、retry、成本控制、secret 读取和安全过滤写在 adapter / orchestration 边界，不进入 setup / risk / order；provider-only fields 不得进入 rejection reasons 或 executable input。
- 若需要新增 `MarketNarrative`、`TradingPlan` 或 profile fields，先提交 CCR。

保持 `backlog` / blocked 的条件：

- 计划让 LLM 文本绕过 `TradingPlanBuildResult` validation。
- 需要把 prompt chain、raw model response 或 provider metadata 写进 M1 core contract。
- 本地 deterministic narrative / plan gate 失败，或 rejected plan 仍能进入 setup / order。

### 8.2 External market data source

可以考虑提升到 `todo` 的条件：

- `python -m pytest tests/unit/data_pipeline tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py` 本地通过，并覆盖 `INN-41` multi-symbol / multi-timeframe / session rollover recorded matrix、`INN-46` recorded vendor payload normalization / manifest containment guard 和 `INN-51` multi-session continuity / snapshot hydration。
- 新 issue 明确 adapter 输出必须先标准化为 `CandleSeries`，再进入 detector / snapshot。
- 首个实现先使用 local recorded payload 或 fake source 测试 parsing、quality errors、timezone / session metadata、session rollover、continuity gaps、duplicate timestamps 和 watermarks。
- data quality error 必须继续 fail closed 并带 `[data]` 前缀。
- acceptance gate 不能依赖 live TradingView、MCP realtime、broker feed、外部数据库或网络下载。
- 若需要扩展 `CandleSeries`、session metadata 或 snapshot candle window contract，先提交 CCR。

保持 `backlog` / blocked 的条件：

- source adapter 输出绕过 `CandleSeries` 或直接喂给 setup / risk / order。
- invalid / unordered / non-UTC / mismatched data 被静默修正成可交易输入。
- gate 需要 live feed 或外部服务在线才能通过。

### 8.3 Broker adapter

`CCR-0003` 已 Accepted，`INN-37` 也已建立 fake / local adapter evidence projection tests。
当前 blocker 不是 `ExecutionReport.source="broker"` 字段不足；真正 blocker 是尚未有单独、
用户批准的 target broker implementation issue，也没有真实 broker / paper broker activation
guard。

可以考虑提升到 `todo` 的条件：

- `CCR-0003` / ADR-007 已在目标分支可见。
- `python -m pytest tests/unit/trade_manager/test_paper_sim_execution.py tests/acceptance/test_m1_paper_sim_execution_gate.py` 本地通过。
- `python -m pytest tests/unit/trade_manager/test_fake_broker_projection.py tests/acceptance/test_m1_fake_broker_projection_gate.py` 本地通过，并覆盖 `INN-42` non-fill lifecycle、partial quantity、`raw_ref` / leak guards、`INN-47` fake command requested / accepted / rejected lifecycle projection 和 `INN-52` duplicate / out-of-order terminal guards。
- 新 issue 明确 target broker stage、owner、write scope、forbidden scope，并禁止 token、secret、真实账户和真实订单。
- 下一阶段仍需先使用 fake / local adapter evidence，验证 `OrderIntent + RiskDecision -> ExecutionReport(source="broker")` projection。
- tests 必须覆盖 status mapping、fake command status / kind mismatch、duplicate idempotency、out-of-order terminal cancel / reject / expire before late fill、`raw_ref.context="broker_adapter"` 必填、raw payload leak guard、single-report partial quantity guard，以及只有 `filled` / `partially_filled` report 才能打开 / partial `PositionState`。

保持 `backlog` / blocked 的条件：

- implementation 想直接把 `adapters/broker.models.Order`、`OrderResponse`、native broker status 或 raw payload 给 Trading Flow / `PositionState` / `TradeReview` 消费。
- 需要 `unknown`、native broker id、multi-fill ledger、replace / OCO / bracket lifecycle 或 account sync 字段但尚未提交新的 CCR。
- acceptance 需要 TV paper broker、Tradovate、live broker、external API、token、secret 或真实订单权限。

### 8.4 Sixth-batch completion guard

第六批完成态应满足：

1. `INN-35`: fake / recorded external LLM response boundary 已证明 response 只能通过 structured validation 进入 plan。
2. `INN-36`: recorded external market data import 已证明 recorded payload 只能 normalize 为 `CandleSeries` 后进入 snapshot。
3. `INN-37`: fake broker adapter evidence projection 已证明 adapter-local evidence 只能投影成 `ExecutionReport(source="broker")` 后进入 position / review。
4. `INN-38`: sixth-batch regression readiness 必须最后运行，读取 `INN-35` / `INN-36` / `INN-37` 交付物，并给出下一阶段 go / no-go。

保持 `backlog` / blocked 的条件：

- 任一下一阶段 issue 需要 external LLM provider、live feed、broker feed、external database、broker account、token、secret 或真实订单作为 acceptance 条件。
- 任一下一阶段 issue 试图绕过 `ProfileNarrativeInput` / `CandleSeries` / `ExecutionReport` projection boundary。
- 任一下一阶段 issue 需要新增 contract 字段但没有先提交 CCR。

### 8.5 Seventh-batch completion guard

`INN-39` 已规划第七批，`INN-40` / `INN-41` / `INN-42` 已 merge，`INN-43` 最后运行
readiness command。该完成态只允许继续推进 fake / recorded / local evidence 的离线 readiness，
不是外部服务授权。

第七批完成态应满足：

1. `INN-40`: fake / recorded LLM multi-response fixture 和 rejection taxonomy，仍只能通过 `ProfileNarrativeInput` / `MarketNarrative` / `TradingPlanBuildResult`。
2. `INN-41`: recorded market data matrix，仍只能 normalize 为 canonical `CandleSeries` 后进入 snapshot。
3. `INN-42`: fake broker lifecycle guards，仍只能投影为 `ExecutionReport(source="broker")` 后进入 position / review。
4. `INN-43`: 第七批 focused regression matrix，最后运行并给出下一阶段 go / no-go。

保持 `backlog` / blocked 的条件：

- 任一第七批 issue 需要 external LLM provider、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API、broker account、token、secret 或真实订单作为 acceptance 条件。
- 任一第七批 issue 试图绕过 `ProfileNarrativeInput` / `CandleSeries` / `ExecutionReport` projection boundary。
- 任一第七批 issue 需要新增 contract 字段、native broker state、multi-fill ledger、replace / OCO / bracket lifecycle 或 account sync，但没有先提交 CCR。

### 8.6 Eighth-batch completion guard

`INN-44` 规划第八批，`INN-45` / `INN-46` / `INN-47` 已 merge，`INN-48` 最后运行
readiness command。该完成态只允许继续推进 fake / recorded / local evidence 的离线 readiness，
不是外部服务授权。

第八批完成态应满足：

1. `INN-45`: offline LLM orchestration harness 仍只能处理 fake / recorded local prompt /
   response envelope，并只能通过 `ProfileNarrativeInput` / `MarketNarrative` /
   `TradingPlanBuildResult` 进入 plan。
2. `INN-46`: recorded vendor payload normalization 仍只能输出 canonical `CandleSeries`，
   path containment、metadata、UTC timestamp、closedness 和 watermark failure 仍在 `[data]` fail closed。
3. `INN-47`: fake broker command lifecycle evidence 仍只能投影为
   `ExecutionReport(source="broker")` 或 fail closed，不能暴露 native broker id、raw payload、
   account id、DOM text 或 adapter dict。
4. `INN-48`: 第八批 focused regression matrix 最后运行并给出下一阶段 go / no-go。

保持 `backlog` / blocked 的条件：

- 任一第八批之后 issue 需要 external LLM provider、live / network market data、MCP realtime、
  broker feed、TV paper broker、Tradovate、live broker、external API、vendor account、
  broker account、token、secret、captcha、交易权限或真实订单作为 acceptance 条件。
- 任一第八批之后 issue 试图绕过 `ProfileNarrativeInput` / `CandleSeries` /
  `ExecutionReport` projection boundary。
- 任一第八批之后 issue 需要新增 narrative / plan / data / snapshot / broker / position /
  review contract 字段，或 native broker state、multi-fill ledger、replace / OCO / bracket
  lifecycle、account sync / reconciliation，但没有先提交 CCR。

### 8.7 Ninth-batch completion guard

`INN-49` 规划第九批，`INN-50` / `INN-51` / `INN-52` 已 merge，`INN-53` 最后运行
readiness command。该完成态只允许继续推进 fake / recorded / local evidence 的离线 readiness，
不是外部服务授权。

第九批完成态应满足：

1. `INN-50`: offline provider preflight / redaction gate 仍只能使用 fake provider request，
   `network_access=False`，并只能通过 `ProfileNarrativeInput` / `MarketNarrative` /
   `TradingPlanBuildResult` 进入 plan。
2. `INN-51`: recorded multi-session continuity / snapshot hydration 仍只能输出 canonical
   `CandleSeries`，session gap、duplicate timestamp、watermark 和 snapshot hydration failure
   仍在 `[data]` / `[snapshot]` fail closed。
3. `INN-52`: fake broker duplicate / out-of-order evidence 仍只能投影为
   `ExecutionReport(source="broker")` 或 fail closed；duplicate lifecycle refs 不得重复应用，
   terminal cancel / reject / expire 不得被 late fill 覆盖。
4. `INN-53`: 第九批 focused regression matrix 最后运行并给出下一阶段 go / no-go。

保持 `backlog` / blocked 的条件：

- 任一第九批之后 issue 需要 external LLM provider、live / network market data、MCP realtime、
  broker feed、TV paper broker、Tradovate、live broker、external API、vendor account、
  broker account、token、secret、captcha、交易权限或真实订单作为 acceptance 条件。
- 任一第九批之后 issue 试图绕过 `ProfileNarrativeInput` / `CandleSeries` /
  `ExecutionReport` projection boundary。
- 任一第九批之后 issue 需要新增 narrative / plan / data / snapshot / broker / position /
  review contract 字段，或 native broker state、multi-fill ledger、replace / OCO / bracket
  lifecycle、account sync / reconciliation，但没有先提交 CCR。

### 8.8 Eleventh-batch completion guard

第十一批完成态只允许继续推进 offline / deterministic HTF bar-driven readiness，不是 true HTF
context、live data、broker 或 external LLM 授权。

第十一批完成态应满足：

1. `INN-64`: M5 / M15 / H1 offline HTF fixture policy 仍只来自完整、连续、closed local M1
   buckets；H4 / D1 no-go 继续有效。
2. `INN-66`: `M1BarDrivenRunner.required_snapshot_timeframes` 对 snapshot / plan contract
   failure 保持 fail closed，且不改变 `SnapshotProvider`、`PlanProvider`、result envelope 或
   core contracts。
3. `INN-67`: focused readiness command 最后运行，并明确区分 M1-only orchestration readiness、
   offline HTF fixture readiness 和 true HTF context no-go。

保持 `backlog` / blocked 的条件：

- 任一后续 issue 需要 H4 / D1、session / calendar HTF policy、true HTF bias / narrative /
  DOL、H1 / H4 orderflow 或 full backtest readiness，但没有单独 contract / fixture acceptance。
- 任一后续 issue 需要 live feed、MCP realtime、broker feed、external API、external LLM、
  credentials、account、trading permission 或真实订单作为 acceptance 条件。
- 任一后续 issue 试图把 synthetic HTF fixture、small local real-data slice 或 recorded payload
  relabel 成 live capability。
- 任一后续 issue 需要新增 core contract 字段，但没有先提交 CCR。

### 8.9 Twelfth-batch entry setup smoke guard

第十二批 `INN-70` / `INN-71` / `INN-72` 只收口 Unicorn / OTE entry setup 的本地离线
smoke command 和 QA acceptance。它不是 live readiness、broker readiness 或 full backtest
readiness。

完成态应满足：

1. `INN-70`: `python -m ict_trader.replay.entry_setup_smoke --setup unicorn` 和
   `python -m ict_trader.replay.entry_setup_smoke --setup ote` 入口存在；在 source checkout 中可用
   `PYTHONPATH=src` 运行。
2. `INN-71`: 已确认 smoke boundary 只消费 `M1BarDrivenRunner`、public fixture、
   `MarketStateSnapshot` / `TradingPlan` provider 和 snapshot-visible refs；不需要 CCR。
3. `INN-72`: acceptance gate 验证 CLI stdout 是 machine-readable summary，字段完整，Unicorn
   / OTE happy path 均 `failure_stage=null`、`execution_status="filled"`、`review_id` 非空。

保持 no-go 的条件：

- 需要 live feed、Databento、broker、external API、external LLM、credentials、account、
  trading permission 或真实订单。
- 为了让 smoke pass 而修改 detector、snapshot、setup、risk、order、execution、position、
  review 或 runner semantics。
- 需要新增 `CandleSeries`、`MarketStateSnapshot`、`TradingPlan`、`ExecutionReport`、
  `PositionState`、`TradeReview` 或 runner summary contract 字段，但没有先提交 CCR。

### 8.10 Twenty-First-Batch Quasi-Realtime Closed-Bar Entry Guard

第 21 批 `INN-115` / `INN-116` / `INN-117` 只推进 source-agnostic closed-bar entry readiness。
它不是 live feed、recorded-live capture、Databento、broker、external API 或 production readiness
授权。

完成态应满足：

1. `INN-115`: fake / async / iterator closed-bar feed 进入现有 `ClosedBarSourceStep` /
   `M1ClosedBarInput` / `M1BarDrivenRunner.run_pseudo_live()` path；open / forming bar、duplicate /
   stale / malformed input 至少有一个 fail-closed negative；不新增 public contract。
2. `INN-116`: 本地多品种 M1 数据 inventory 只记录文件存在性、profile、candidate boundary 和
   缺口；不提交 full raw CSV，不默认 mini / micro equivalence。
3. `INN-117`: 最后更新 focused regression matrix、manual probes、negative probes 和 no-go
   metadata；NQ / ES / YM explicit setup evidence direct / pseudo-live 或新入口路径至少保留一个
   清晰验证面。

保持 `backlog` / blocked 的条件：

- 任一第 21 批 issue 需要真实 realtime feed、MCP realtime、TradingView realtime、Databento API、
  broker feed、external API / LLM、credentials、account permission、trading permission 或真实订单。
- 任一第 21 批 issue 需要新增 public contract 字段 / enum / status / provider signature、
  realtime adapter state、reconnect checkpoint、correction model 或 alternate watermark semantics。
- 任一第 21 批 issue 需要 authoritative registry / session calendar / rollover / point-value
  production contract；`CCR-0004` 仍未 accepted。
- 任一第 21 批 issue 把 fake async bridge、local historical、repo-local fixture 或 pseudo-live
  evidence 写成 realtime / live / broker / production readiness。

### 8.11 M2 INN-EXEC-B Post-Fill Bar-Step Monitor Acceptance Guard

`INN-126` 是 M2 `INN-EXEC-B` post-fill bar-step monitor 的 acceptance /
replay regression / runbook gate，不授权真实 broker、TV paper broker、
Tradovate、external API 或 production readiness。

完成态满足：

1. `tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py` 14 项 +
   `tests/fixtures/m1_post_fill_replay.py` 合成 closed-bar fixture 已落地，
   覆盖 §6.5.2.4 优先级矩阵 6 项与 §6.5.2.5 fail-closed table ≥ 6 项。
2. runbook §2 / §2.1.5 / §3.9 / §10 加入 readiness command、Go / No-Go、
   失败定位、forbidden 项；`docs/m1/acceptance_scenarios.md` 加入
   `M1-RP-005`。
3. `INN-126` 的 readiness command 单行可复现：
   `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py tests/unit/trade_manager/test_lifecycle_post_fill.py tests/unit/replay/test_post_fill_runner.py tests/acceptance/test_m1_paper_sim_execution_gate.py tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_ote_lifecycle_replay_gate.py -q`，本地验证 `39 passed in 0.83s`，0 warnings；
   全套 baseline `PYTHONPATH=src:. python -m pytest tests/acceptance tests/unit -q`
   验证 `815 passed in 43.60s`。

保持 `backlog` / blocked 的条件：

- `INN-126` 越界改 `src/ict_trader/`、`docs/m1/contracts.md` §6.5.2 / §7.1.1
  或 `INN-122` 引入的单测文件。
- `INN-126` 引入新 raw CSV、读取 detector 私有结构、用 mock 替换
  `PostFillBarStepMonitor`、用 `mark_position_closed()` 绕过 exit
  `ExecutionReport` 路径，或在 fixture 里反向 §6.5.2.4 优先级。
- `INN-126` 接 live broker / TV paper broker / Tradovate / external API /
  external LLM / credentials / account permission / trading permission 或真实订单。
- `INN-126` 启用 trailing SL（M2 spec 仍为 disabled，需要 future CCR 扩
  metadata）。

## 9. Issue 启动与恢复

第四批 completion record：

- `INN-25` 已合入 `main@4623b5105cc6285bd1e8b000208b2aa8743c085b`。
- `INN-26` / `CCR-0002` 已 accepted 并合入 `main@dba6e46fcd3e859ba500d7d8b53b8982c2bac931`。
- `INN-27` 已合入 `main@88f309881fa32f375c83c7166b01909c851d4bb1`。
- `INN-28` 已合入 `main@6c9d8a378d1f93d330704e7fa4c4ea95e8e48578`。
- 第四批最终 focused 验证：`pytest tests/acceptance` 22 passed；`pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` 57 passed；`python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` passed。保留既有 `asyncio_mode` warning，环境缺少 `ruff` / `mypy` / `black`。

第五批 readiness record：

- `INN-30` 已完成 structured profile / narrative -> `TradingPlan` deterministic gate。
- `INN-31` 已完成 local historical market data ingestion boundary。
- `INN-32` 已接受 `CCR-0003` broker adapter -> `ExecutionReport` projection boundary，不实现 broker adapter。
- `INN-33` 已建立第五批 focused regression matrix 与外部依赖 readiness guard。
- 第五批默认 readiness 验证：`python -m pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance` -> 103 passed。保留既有 `asyncio_mode` warning。

第六批 readiness record：

- `INN-34` 已规划第六批并创建 `INN-35` / `INN-36` / `INN-37` / `INN-38`。
- `INN-35` 已完成 fake / recorded LLM response -> structured plan gate，不调用外部 LLM；PR #26 merged。
- `INN-36` 已完成 recorded external market data -> `CandleSeries` gate，不接 live / network feed；PR #27 merged。
- `INN-37` 已完成 fake broker evidence -> `ExecutionReport(source="broker")` gate，不接 TV paper broker / Tradovate / live broker；PR #28 merged。
- `INN-38` 最后收口第六批 focused regression matrix、activation runbook 和下一阶段 go / no-go；默认命令是 `python -m pytest tests/unit/adapters/test_llm_recorded_response.py tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager tests/acceptance`，本地验证为 146 passed，保留 1 个既有 `asyncio_mode` warning。

第七批 readiness record：

- `INN-39` 已确认时间 `2026-05-03 11:39:56 CST / 2026-05-03T03:39:56Z`，规划第七批 offline gates。
- `INN-40` 已完成 fake / recorded LLM multi-response fixture 与 rejection taxonomy；PR #33 merged as `main@e532e06dd3fee65140a12a9366ec1899cee81dff`。
- `INN-41` 已完成 recorded market data multi-symbol / timeframe / session manifest gate；PR #34 merged as `main@970c3b0572cb11daf096f2e92a942c36da1f61e7`。
- `INN-42` 已完成 fake broker non-fill lifecycle、single-report partial guard 与 `raw_ref` leak guard；PR #36 merged as `main@e541835e370cfdef401fb3ecb9a8cbe0517e7cb8`。
- `INN-43` 在 `Main Session Codex` 于 2026-05-03 12:32:08 CST / 2026-05-03T04:32:08Z 确认 activation guard 后启动；默认 readiness command 于 2026-05-03 12:43 CST / 2026-05-03T04:43Z 本地验证为 171 passed，保留 1 个既有 `asyncio_mode` warning。
- 第七批不授权真实 external LLM、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、broker account、captcha、交易权限或真实订单。

第八批 readiness record：

- `INN-44` 已规划第八批 offline candidate work orders；PR #40 merged as `main@b4db3047a255f658c6b99fdcb8d1584245b02f2f`。
- `INN-45` 已完成 offline LLM prompt / response orchestration harness；PR #42 merged as `main@a5ee5098761948025687d893807fdc2e7c7f0907`。
- `INN-46` 已完成 recorded vendor payload normalization 与 manifest guard；PR #43 merged as `main@61ac636de77f65db1c642f8ebca954d1bae1ec1c`。
- `INN-47` 已完成 fake broker command lifecycle projection hardening；PR #44 merged as `main@fd07875de2df7ba9cf79c1190e34c6c8f443407a`。
- `INN-48` 于 2026-05-03 13:51:31 CST / 2026-05-03T05:51:31Z 确认最新时间后启动；默认 readiness command 于 2026-05-03 13:54 CST / 2026-05-03T05:54Z 本地验证为 186 passed，保留 1 个既有 `asyncio_mode` warning。
- 第八批不授权真实 external LLM、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、vendor account、broker account、captcha、交易权限或真实订单。

第九批 readiness record：

- `INN-49` 已规划第九批 offline candidate work orders；当前 open CCR：无。
- `INN-50` 已完成 offline LLM provider preflight / redaction gate；PR #51 merged as `main@95c1611167c1bbb372bf9e4c14edf02f6c40ffda`。
- `INN-51` 已完成 recorded session continuity / snapshot hydration gate；PR #52 merged as `main@20bd29dc71c0b26b257ccbadf468e190cb544c9a`。
- `INN-52` 已完成 fake broker idempotency / out-of-order command guard；PR #53 merged as `main@88fe8edbc463c4e24596275b93acf1a526d28ca6`。
- `INN-53` 于 2026-05-03 15:04:46 CST / 2026-05-03T07:04:46Z 确认最新时间后启动；默认 readiness command 于 2026-05-03 15:13 CST / 2026-05-03T07:13Z 本地验证为 204 passed，保留 1 个既有 `asyncio_mode` warning。
- 第九批不授权真实 external LLM、live / network market data、MCP realtime、broker feed、TV paper broker、Tradovate、live broker、external API / feed、token、secret、vendor account、broker account、captcha、交易权限或真实订单。

第五批启动 gate（历史记录）：

- `INN-30` 是第五批第一个实现 issue；启动前确认 branch `m1-inn-30-structured-narrative-profile-gate`、write scope 和 no external LLM 约束。
- `INN-31` 依赖 `INN-30` 稳定；只处理本地版本化 historical data ingestion，不接 live feed / MCP / broker feed / 外部数据库。
- `INN-32` 已接受 `CCR-0003`，只裁决 broker adapter -> `ExecutionReport` projection CCR / ADR，不实现 broker adapter。
- `INN-33` 最后启动，依赖 `INN-30` / `INN-31` 并读取 `INN-32` / `CCR-0003` 结论。
- 任何第五批 backlog issue 只有用户批准并由 `Main Session Codex` 完成编排确认后才能切到 `todo`；不要用 agent mention 启动。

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
multica issue comment add <issue-id> --content "Activity Actor: <agent-or-main-session>
Summary: <中文交付摘要>
Verification: <测试命令与结果>"
multica issue status <issue-id> in_review
```

阻塞时必须说明 blocker 并置为 blocked：

```bash
multica issue comment add <issue-id> --content "Activity Actor: <agent-or-main-session>
Blocker: <中文 blocker 摘要>
Needed Decision: <需要谁裁决或哪个 contract 缺口>"
multica issue status <issue-id> blocked
```

若测试失败来自当前改动，保持 `in_progress` 并修复。若失败来自上游 contract 缺口，不能私改
contract；应提交 CCR 或在 issue 评论中说明 blocker。

## 10. 禁止事项

- 不修改 production flow 语义来迁就 replay 测试。
- 不读取 `pda_engine`、legacy detector 或 private model 结构作为 M1 主链路输入。
- 不让 detector、setup 或 legacy `Setup` 直接生成可提交订单。
- 不绕过 `RiskDecision` 创建 `ready` / `submitted` `OrderIntent`。
- 不接真实 broker、paper broker、外部行情源或新增 data ingestion pipeline。
- `INN-30` 不得调用外部 LLM；只能做 deterministic structured profile / narrative builder 和 validation gate。
- `INN-31` 不得接外部行情源；只能做本地 historical data ingestion boundary。
- `INN-32` 不得实现 broker adapter；只能裁决 broker projection CCR / ADR。后续 broker adapter implementation 必须单独 issue 激活并遵守 `CCR-0003`。
- 真实 external LLM 调用、live / network market data、TV paper broker、Tradovate、live broker、external API / feed 和真实订单仍需单独 user approval、issue、branch 和 guard。
- `INN-35` 不得调用 external LLM；只能使用 fake / recorded local response 验证结构化 boundary。
- `INN-36` 不得接 live / network market data；只能使用本地 recorded payload。
- `INN-37` 不得接真实 broker；只能使用 fake adapter-local evidence 验证 `ExecutionReport(source="broker")` projection。
- `INN-38` 不得把外部服务作为 readiness gate 通过条件。
- `INN-40` 不得调用 external LLM；只能使用 fake / recorded local multi-response fixture 和 provider-agnostic envelope。
- `INN-41` 不得接 live / network market data；只能使用本地 recorded manifest matrix。
- `INN-42` 不得接真实 broker；只能使用 fake adapter-local lifecycle evidence 验证 broker projection guards。
- `INN-43` 不得把外部服务作为 readiness gate 通过条件，也不得为了通过 matrix 修改 production flow 语义。
- `INN-45` 不得调用 external LLM、provider SDK、MCP 或知识库；只能使用 fake / recorded local prompt / response envelope。
- `INN-46` 不得接 live / network market data、vendor API、外部数据库或下载型 backfill；只能使用本地 recorded vendor payload。
- `INN-47` 不得接真实 broker、TV paper broker、Tradovate、external API、account sync、native broker id contract、replace / OCO / bracket lifecycle 或真实订单；只能使用 fake adapter-local command evidence。
- `INN-48` 不得把第八批 fake / recorded / local gates 写成真实外部依赖已接入，也不得为了通过 matrix 修改 production flow 语义或 contract。
- `INN-50` 不得调用 external LLM、provider SDK、MCP 或知识库；只能使用 fake provider request 验证 offline preflight / redaction。
- `INN-51` 不得接 live / network market data、MCP realtime、broker feed、vendor API、外部数据库或下载型 backfill；只能使用本地 recorded multi-session payload。
- `INN-52` 不得接真实 broker、TV paper broker、Tradovate、external API、native broker id contract、multi-fill ledger、replace / OCO / bracket lifecycle、account sync / reconciliation 或真实订单；只能使用 fake adapter-local duplicate / out-of-order evidence。
- `INN-53` 不得把第九批 fake / recorded / local gates 写成真实外部依赖已接入，也不得为了通过 matrix 修改 production flow 语义或 contract。
- `INN-77` 不得把 sanitized real-data slice 写成 realtime feed、full backtest、detector-backed setup generation、broker readiness 或 production readiness；只能验证 local historical replay source metadata 和缺 snapshot / plan 时的 fail-closed behavior。
- `INN-89` 不得修改 detector、snapshot builder、planning、setup、risk、order、execution、position、broker 或 production code；只能提交 sanitized 小切片 / manifest / fixture tests，不提交 full raw CSV。
- `INN-90` 不得从 plan、setup 期望、fixture id 或测试名称倒推 `current_direction`；direction 必须来自 closed candles 和 public detector / snapshot evidence。
- `INN-91` 不得实现 detector / snapshot hydration / plan provider，不得用 plan direction 覆盖 snapshot direction，不得绕过 `RiskDecision`。
- `INN-92` 不得为了 acceptance 修改 production semantics，也不得把 local historical validation 写成 realtime / live / broker / production readiness。
- `INN-94` 不得修改 detector、snapshot builder、setup engine、TradingPlan、risk、order、position、broker 或 production semantics；只能提交 sanitized setup evidence slices / manifest / focused acceptance。
- `INN-95` 不得实现 setup evaluator、TradingPlan provider、risk / order / position、runner 或 hard-coded fixture outcome；只处理 detector / snapshot public evidence path。
- `INN-96` 不得读取 detector private state，不得从 raw candles、plan direction、fixture id 或测试名称倒推 setup，不得绕过 `RiskDecision`。
- `INN-98` 不得为了 closure 修改生产语义或 dataset 默认选择；只记录 acceptance、runbook、handoff 和 regression 结果。
- `INN-109` 不得复制、移动、改写或提交完整 NQ / ES / YM raw CSV；不得实现 detector、snapshot hydration、setup evaluator、TradingPlan provider、runner harness、risk / order / position / review。
- `INN-110` 不得读取 raw CSV 或创建 sanitized slices；只能强化 replay runner / pseudo-live harness，不得改 detector evidence、TradingPlan provider、setup evaluator、risk / order business semantics。
- `INN-111` 不得读取完整 raw CSV、创建 slices、实现 plan / setup / runner / risk / order / review，或从 symbol / timestamp 猜 session calendar、tick size、point value、mini / micro equivalence。
- `INN-112` 不得创建 data slices、读取 raw CSV、实现 detector / snapshot evidence、改 setup evaluator / plan provider / risk / order / position / review semantics；没有 accepted setup 不得产生 downstream objects。
- `INN-113` 不得修改 production semantics、制造 data / detector / flow evidence，或把 offline closed-bar validation 写成 realtime / live / broker / production readiness。
- `INN-114` 不得实现 Flow code、修改 detector / planning / risk / order / broker semantics，或把 `CCR-0004` 标记为 accepted。
- `INN-115` 不得调用 TradingView / MCP realtime、Databento API、broker feed、TV paper broker、Tradovate、external API / LLM、credential、account permission 或真实订单；不得新增 accepted public contract 字段 / enum / provider signature。
- `INN-116` 不得提交 full raw CSV、移动或改写用户原始文件、实现 detector / setup evaluator / runtime / registry / session calendar contract，或默认 mini / micro contracts equivalent。
- `INN-117` 不得提前激活，不得修改 production semantics，不得把 fake async / local historical / pseudo-live 写成 realtime production readiness，也不得接受或实现 `CCR-0004`。
- `INN-126` 不得修改 `src/ict_trader/` 任何业务代码、`docs/m1/contracts.md` §6.5.2 / §7.1.1、detector / planning / setup_engine / risk / order / lifecycle / monitor / runner 实现；不得动 `INN-122` 引入的 `tests/unit/trade_manager/test_lifecycle_post_fill.py` / `tests/unit/replay/test_post_fill_runner.py`；不得改 sample fixtures `m1_unicorn_replay_fixture` / `m1_ote_replay_fixture`；不得引入新 raw CSV；不得用 mock 替换 `PostFillBarStepMonitor`、用 `mark_position_closed()` 绕过 exit `ExecutionReport` 驱动的 `PositionState` 转移、或在 fixture 里反向 §6.5.2.4 conservative pessimistic 优先级；不得启用 trailing SL（M2 默认 disabled，需要 future CCR 扩 metadata）；不得接 live broker / TV paper broker / Tradovate / external API / external LLM / credentials / account permission / trading permission 或真实订单。
- 不在 wrap-up、感谢或普通回复中使用 agent mention，避免触发无意义循环。
