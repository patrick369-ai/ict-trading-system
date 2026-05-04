# M1 Twentieth-Batch Setup Evidence QA Closure Handoff

Activity Actor: ict-qa-replay

Time confirmed: 2026-05-04T23:01:51+08:00 / 2026-05-04 23:01:51 CST

Issue: `INN-113`

Current branch: `agent/ict-qa-replay/ec7f1644`

Current main baseline at checkout: `1b8383f` (`Wire ES YM setup evidence replay gates`)

## Scope

本 handoff 收口第二十批真实 setup evidence 加速路径。变更只限 QA acceptance、runbook 和
session break 文档；未修改 detector、snapshot、setup evaluator、TradingPlan provider、risk、
order、position、review production semantics，未新增 data slices，未读取 raw CSV。

本批能力仍是 offline local historical closed-bar replay / pseudo-live replay，不是 realtime、
live、broker、production readiness 或 full backtest readiness。

## Upstream Status

| Issue | Owner | Closure evidence |
| --- | --- | --- |
| `INN-108` | `ict-architecture-lead` | 第二十批治理与依赖顺序完成；`CCR-0004` 仍为 `Proposed`。 |
| `INN-109` | `ict-qa-replay` / Data | NQ / ES / YM raw profile 完成；ES / YM sanitized setup evidence candidate slices 已 data-only 合入；未提交完整 raw CSV。 |
| `INN-110` | `ict-trading-flow` | `entry_setup_smoke --runner-mode pseudo_live` 与 direct batch vs pseudo-live final business boundary helper 可用。 |
| `INN-111` | `ict-market-structure` | ES / YM detector-backed `MarketStateSnapshot` public evidence 足够，Structure 侧 setup evidence gap 为 none。 |
| `INN-112` | `ict-trading-flow` | ES / YM new setup evidence slices 已接入 Unicorn / OTE smoke path；`batch` 与 `pseudo_live` 均到 review。 |
| `INN-113` | `ict-qa-replay` | 本 QA closure 更新 `acceptance_scenarios`、`runbook` 和本 handoff。 |

## Data Profile

Raw profile facts from `INN-109`:

| Raw file | Lines / data rows | Raw timestamp range | UTC open range | Continuity summary |
| --- | --- | --- | --- | --- |
| `/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv` | 88,980 / 88,979 | `2025-12-17 18:01:00`..`2026-03-20 16:59:00` | `2025-12-17T23:00:00Z`..`2026-03-20T20:58:00Z` | duplicate UTC ts=0; continuity gaps=74; segments=75; max contiguous segment=1,380 bars |
| `/mnt/c/Users/Patrick/Downloads/ES_06-26_1M.csv` | 88,986 / 88,985 | same | same | duplicate UTC ts=0; continuity gaps=68; segments=69; max contiguous segment=1,380 bars |
| `/mnt/c/Users/Patrick/Downloads/YM_06-26_1M.csv` | 88,122 / 88,121 | same | same | duplicate UTC ts=0; continuity gaps=834; segments=835; max contiguous segment=1,380 bars |

Raw fields are `Timestamp,Open,High,Low,Close,Volume,Symbol`. Raw `Timestamp` is treated as
`America/New_York` close label; repo sanitized `ts_utc` stores close label minus one minute,
converted to UTC open timestamp. Manifest session remains `CME_GLOBEX_ET_DISPLAY_CLOSE_LABEL`.

Repo-local setup evidence slices:

| Dataset id | Symbol | Rows | UTC open range | Setup families | Farthest stage |
| --- | --- | --- | --- | --- | --- |
| `m1-user-nq-06-26-1m-realdata-unicorn-setup-evidence-slice` | `NQ 06-26` | 21 | `2026-03-20T01:05:00Z`..`2026-03-20T01:25:00Z` | Unicorn | review |
| `m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice` | `NQ 06-26` | 31 | `2026-03-20T01:38:00Z`..`2026-03-20T02:08:00Z` | OTE | review |
| `m1-user-es-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | `ES 06-26` | 31 | `2025-12-18T01:34:00Z`..`2025-12-18T02:04:00Z` | Unicorn / OTE | review |
| `m1-user-ym-06-26-1m-realdata-unicorn-ote-setup-evidence-slice` | `YM 06-26` | 31 | `2025-12-18T02:10:00Z`..`2025-12-18T02:40:00Z` | Unicorn / OTE | review |

## Integrated Capability

- NQ explicit Unicorn / OTE setup evidence datasets continue to reach review through
  `local_historical -> detector-backed MarketStateSnapshot -> structured TradingPlan`.
- ES / YM new explicit setup evidence datasets reach review for both Unicorn and OTE in `batch` and
  `pseudo_live` runner modes.
- Direct batch vs pseudo-live final business boundary equivalence is covered by unit regression,
  ignoring generated object ids and other non-business random values.
- Old default NQ 20-row dataset and ES / YM smoke datasets still stop at
  `[setup] MarketStateSnapshot.structure_map.current_direction is not directional` and produce no
  downstream trade objects.
- `CCR-0004` remains `Proposed`; no registry / session calendar / rollover / point-value production
  contract is accepted by this closure.

## Verification

```text
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
120 passed, 1 existing asyncio_mode warning
```

Manual positive probes:

- NQ Unicorn explicit setup evidence: exit `0`, `failure_stage=null`, `setup_decision_status=confirmed`,
  `risk_status=approved`, `order_status=ready`, `execution_status=filled`, `position_status=open`,
  `review_id` present.
- NQ OTE explicit setup evidence: same result.
- ES Unicorn / OTE setup evidence with `--runner-mode pseudo_live`: both reached review.
- YM Unicorn / OTE setup evidence with `--runner-mode pseudo_live`: both reached review.

Manual negative probes:

- Default NQ real-data slice, ES smoke slice and YM smoke slice all returned exit `1` with
  `failure_stage="setup"` and
  `skip_reason="[setup] MarketStateSnapshot.structure_map.current_direction is not directional"`.
- No candidate / risk / order / execution / position / review objects were produced for those
  negative probes.

## Boundaries

No-go remains:

- realtime feed, recorded-live capture, Databento implementation, TradingView realtime, MCP
  realtime, broker feed, TV paper broker, Tradovate, live broker, external API / LLM, credentials,
  account permission, trading permission or real orders.
- authoritative instrument registry / session calendar / rollover / holiday / maintenance /
  point-value production implementation while `CCR-0004` is still `Proposed`.
- default mini / micro equivalence, point value inference, session gap guessing or raw timestamp
  heuristics in Structure / Planning / QA.
- full raw NQ / ES / YM CSV in repo.
- treating offline closed-bar review reachability as production readiness.

## Resume Notes

Resume from `main@1b8383f` plus this QA closure branch. If future work needs registry / calendar
facts, resolve `CCR-0004` first and update `docs/m1/contracts.md` before implementation. QA should
continue to record farthest stage and failure-stage localization instead of changing production
semantics to make a replay pass.
