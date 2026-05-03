# M1 Real Historical Setup Validation Handoff

Activity Actor: Main Session Codex

Timestamp: 2026-05-04T03:13:59+08:00 / 2026-05-04 03:13:59 CST

Current main before archive commit: `8225c34` (`Add real historical setup validation acceptance`)

## Scope

本阶段完成第十三批真实历史 K 线 setup validation 收口。主 session 只承担总架构、Multica 调度、review、merge 和归档；具体 acceptance / runbook 产物由 `ict-qa-replay` 在 `INN-77` 中完成。

## Multica Status

| Issue | Owner | Status | Evidence |
| --- | --- | --- | --- |
| `INN-74` | `ict-qa-replay` | `done` | 用户 Windows Downloads 原始 NQ 文件已 read-only profile；repo 只保留 sanitized real-data slice / manifest。 |
| `INN-75` | `ict-market-structure` | `done` | Boundary review confirmed real M1 candles alone cannot produce detector-backed `MarketStateSnapshot` / `TradingPlan`. |
| `INN-76` | `ict-trading-flow` | `done` | `entry_setup_smoke --replay-source local_historical` 合入 `main@4d3fdd8`。 |
| `INN-77` | `ict-qa-replay` | `done` | Real historical setup validation acceptance gate and docs merged as `main@8225c34` after Main Session review. |

`INN-77` agent run:

```text
f110da03-b4d1-4a6f-a46f-39278e654813
```

Agent confirmed current time before work:

```text
2026-05-04T03:01:46+08:00 / 2026-05-04 03:01:46 CST
```

## Integrated Files

```text
docs/m1/acceptance_scenarios.md
docs/m1/runbook.md
docs/m1/work_orders.md
tests/acceptance/test_m1_real_historical_setup_validation_gate.py
```

## Current Capability

The repo can now verify that the sanitized user NQ `NQ 06-26` M1 slice enters `entry_setup_smoke` through the local historical replay provider and surfaces source metadata in the summary.

Current expected real-data behavior is intentionally fail-closed:

- Default `--replay-source local_historical` exits `1` at `failure_stage="snapshot"` with `skip_reason="[snapshot] snapshot provider returned None"`.
- Explicit `--snapshot-source fixture --plan-source none` exits `1` at `failure_stage="plan"` with `skip_reason="[plan] TradingPlan is required"`.
- Repo-local Unicorn / OTE fixture smoke still reaches review as the happy path.

This does not prove realtime feed readiness, Databento integration, broker readiness, full backtest coverage, detector-generated snapshot, executable plan generation, credentials, account permission or real order submission.

## Main Verification

Main Session Codex re-ran verification after applying the `INN-77` agent diff to main:

```text
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
4 passed, 1 existing asyncio_mode warning

python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
6 passed, 1 existing asyncio_mode warning

python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
14 passed, 1 existing asyncio_mode warning

python -m pytest tests/acceptance
74 passed, 1 existing asyncio_mode warning

python -m compileall -q src/ict_trader/replay tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py
passed
```

`ruff` is still unavailable in the current local Python environment.

## Next Gap

The next implementation batch should not jump directly to live trading. The remaining ordered gaps are:

1. Realtime / recorded-live candle adapter contract: closedness, sequencing, watermark, reconnect, duplicate / gap handling and session calendar.
2. Detector-backed `MarketStateSnapshot` hydration from closed real candles.
3. Accepted `TradingPlan` / narrative provider path; raw M1 candles cannot directly create a plan.
4. Separate broker / execution / account permission guards only after explicit user approval and guarded work orders.

Resume from the latest main commit that includes this session break. Keep Multica role boundaries unchanged: main session coordinates and reviews; implementation agents own their scoped issues.
