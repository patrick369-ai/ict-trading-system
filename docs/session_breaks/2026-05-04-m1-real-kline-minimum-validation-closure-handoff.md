# Session Break: M1 Real K-Line Minimum Validation Closure Handoff

Activity Actor: Main Session Codex

Archive time: 2026-05-04 09:58 CST / `2026-05-04T09:58:00+08:00`

Current main after archive start: `528090e` (`Close real K-line validation QA gate`)

## Completed Scope

This archive closes the `INN-78` through `INN-82` real K-line minimum validation batch.

Completed Multica issues:

- `INN-78`: closed candle stream governance documented by `ict-architecture-lead`, merged after Main Session review as `50b0c7d`.
- `INN-79`: detector-backed real historical snapshot hydration by `ict-market-structure`, merged as `9bfaef2`.
- `INN-80`: deterministic public plan provider by `ict-planning`, merged as `a97f5ca`.
- `INN-81`: explicit structured plan source wiring in entry setup smoke by `ict-trading-flow`, merged as `e686559`.
- `INN-82`: QA acceptance / runbook closure by `ict-qa-replay`, merged as `528090e`.

## Current Chain

The current validated offline chain is:

```text
local_historical sanitized NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> none / structured TradingPlan source
  -> M1BarDrivenRunner / entry_setup_smoke
  -> explicit fail-closed stage summary
```

Current true-data behavior:

- Default `local_historical` uses `snapshot_source="detector"` and hydrates a detector-backed `MarketStateSnapshot`.
- Default `plan_source="none"` fails closed at `[plan] TradingPlan is required`.
- `--plan-source structured` uses public `ict_trader.planning.DeterministicTradingPlanProvider`.
- The real NQ 20-row detector snapshot currently lacks resolvable `MarketNarrative.draw_on_liquidity`, so structured plan rejects at `[plan] MarketNarrative.draw_on_liquidity is required`.
- Repo-local Unicorn / OTE fixture paths still reach review, including fixture + structured plan source.

## QA Coverage

Current acceptance coverage includes:

- repo-local Unicorn / OTE fixture happy path;
- fixture + structured plan provider happy path;
- local historical `[data]` negative for missing dataset;
- explicit `--snapshot-source none` `[snapshot]` negative;
- default local historical `[plan]` negative;
- local historical + structured provider `[plan]` rejection for missing DOL;
- contract-level `[setup]` negative through public `M1BarDrivenRunner` allowlist mismatch.

Main Session verification after `INN-82` merge:

```bash
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
python -m pytest tests/acceptance -q
python -m compileall -q tests/acceptance/test_m1_real_historical_setup_validation_gate.py
git diff --check
```

Results:

- `10 passed`, `12 passed`, and `80 passed` respectively.
- Compileall passed.
- `git diff --check` passed.
- The only warning is the existing `PytestConfigWarning: Unknown config option: asyncio_mode`.

## No-Go Boundary

This batch does not prove or authorize:

- realtime feed readiness;
- Databento production integration;
- broker, external API / LLM, credentials, account permission or real orders;
- full backtest readiness;
- executable setup generation from raw real candles alone.

Fixture/manual snapshot or plan sources must remain explicit and cannot be described as detector or production readiness.

## Next Recommendation

The next best implementation batch should target the evidence gap blocking real setup validation:

1. Expand detector-backed snapshot evidence from real closed candles so liquidity / DOL refs are snapshot-visible and resolvable.
2. Add a structured narrative / plan provider path that can accept or reject real snapshots without inventing DOL.
3. Only after snapshot and plan evidence are accepted, re-run entry setup smoke to see whether Unicorn / OTE can reach `[setup]` or fail closed with a more specific setup reason.

Realtime / recorded-live adapter design remains a separate future batch. It should stay read-only and container/cloud-deployable, with explicit closed candle sequence, watermark, duplicate, reconnect, gap and session calendar policy.
