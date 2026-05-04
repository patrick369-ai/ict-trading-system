# M1 Seventeenth-Batch Setup Evidence Planning Handoff

Activity Actor: ict-architecture-lead

Approved By: User

Time confirmed: 2026-05-04T20:17:13+08:00 / 2026-05-04 20:17:13 CST

Issue: `INN-93`

Baseline: `651f282` (`Close real K-line direction QA boundary`)

## Current Boundary

第十六批已把显式真实方向 dataset 推进到 setup-specific evidence gap：

```text
explicit local_historical bearish MSS dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL + directional MSS evidence
  -> structured TradingPlan accepted
  -> setup-stage fail-closed on missing setup-specific evidence
```

Default 20-row dataset 仍保持：

```text
[setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

Explicit directional dataset:

- `dataset_id=m1-user-nq-06-26-1m-realdata-bearish-mss-slice`
- `data_slice_path=tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv`

Current gaps:

- Unicorn: `[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep`
- OTE: `[setup] confirmed ote_zone; confirmed fvg or order_block overlapping ote_zone`

`audit_stage_statuses["setup"]="pass"` remains object capture only. Business result must be read from
`failure_stage`, `skip_reason`, `flow_rejection_reasons`, `audit_stage_subject_statuses`,
`setup_decision_status` and downstream object presence.

## Issue Split

- `INN-94` (`ict-qa-replay`): locate minimal real NQ setup evidence windows; submit sanitized slice,
  manifest and focused acceptance if valid. No detector/setup/planning/risk/order changes; no full raw
  CSV in repo.
- `INN-95` (`ict-market-structure`): expose FVG, `liquidity_sweep`, `order_block` and `ote_zone`
  evidence through detector-backed `MarketStateSnapshot` public surfaces. No setup evaluator,
  TradingPlan provider, runner, risk/order or hard-coded fixture outcomes.
- `INN-96` (`ict-trading-flow`): define Unicorn / OTE setup evaluator evidence contract and prepare
  fail-closed or downstream candidate/risk/order boundary. Consume only public snapshot evidence and
  `TradingPlan`; do not read detector private state or bypass `RiskDecision`.

There is no separate QA closure issue at this handoff. If the chain moves past `[setup]`, Main
Session Codex should create a follow-up QA acceptance / runbook closure issue before declaring the
batch complete.

## Acceptance

- Repo-local Unicorn / OTE fixture smoke must not regress.
- Dataset selection must be explicit; do not silently replace the default local historical dataset.
- Unicorn needs snapshot-visible confirmed direction-compatible `fvg` plus confirmed prior
  `liquidity_sweep`, both resolvable through `EntityRef`.
- OTE needs snapshot-visible active / confirmed `ote_zone` plus confirmed `fvg` or `order_block` with
  explainable price-zone overlap.
- New overlap relation fields, setup evidence statuses, provider signatures, failure-stage enums or
  summary fields require blocker / CCR before implementation.
- Only after a real or sanitized dataset produces `SetupDecision.status="confirmed"` may the team
  validate `TradeCandidate`, `RiskDecision`, `OrderIntent` and paper-sim lifecycle boundaries.

## No-Go

No realtime feed, Databento implementation, TradingView realtime, MCP realtime, broker feed, TV paper
broker, Tradovate, live broker, external API / LLM, credentials, account permission, trading
permission or real orders. No manual snapshot, manual plan, hard-coded evidence or fallback provider
may be used to bypass `[data]`, `[snapshot]`, `[plan]` or `[setup]` blockers.
