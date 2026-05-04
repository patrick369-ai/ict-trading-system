# M1 Sixteenth-Batch Direction Evidence Planning Handoff

Activity Actor: ict-architecture-lead

Time confirmed: 2026-05-04T19:30:55+08:00 / 2026-05-04 19:30:55 CST

Issue: `INN-88`

Baseline: `fd951ed` (`Close real K-line setup QA boundary`)

## Current Boundary

第十五批真实 K 线链路已收口到：

```text
local_historical sanitized NQ 06-26 1m real-data slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible BSL / SSL DOL evidence
  -> structured TradingPlan accepted
  -> [setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

下游 `TradeCandidate`、`RiskDecision`、`OrderIntent`、`ExecutionReport`、`PositionState` 和
`TradeReview` 均不产生。第十六批只处理 direction evidence -> setup flow 边界，不授权 live /
broker / external path。

## Issue Split

- `INN-89` (`ict-qa-replay`): 只读 profile 原始 NQ CSV，寻找最小 sanitized directional
  candidate window，并只提交 sanitized slice / manifest / fixture tests。
- `INN-90` (`ict-market-structure`): 在 existing public contract 内从 closed candles / detector
  output hydrate `MarketStateSnapshot.structure_map.current_direction`，或明确 blocker。
- `INN-91` (`ict-trading-flow`): 等 `INN-89` / `INN-90` review / merge 或 blocker 后串联
  Unicorn / OTE real-data smoke，报告最远 stage 或下一处 fail-closed reason。
- `INN-92` (`ict-qa-replay`): 等 `INN-91` 后收口 acceptance / runbook / regression 和 capability
  boundary。

## Dependency Order

1. `INN-89` and `INN-90` may run in parallel within local / sanitized / public-contract boundaries.
2. `INN-91` waits for both `INN-89` and `INN-90` review / merge or explicit blocker, and for any CCR
   decision if raised.
3. `INN-92` waits for `INN-91` review / merge or explicit blocker.
4. `Main Session Codex` keeps activation guard, review, merge and final go / no-go authority.

## Acceptance Boundary

- Repo-local Unicorn / OTE fixture smoke must not regress.
- The fifteenth-batch 20-row dataset known boundary remains explainable unless Main Session Codex
  explicitly accepts a default dataset change.
- New directional candidate data, if introduced, must be explicit by `dataset_id`, sanitized slice
  path, manifest metadata, `snapshot_source` and `plan_source`.
- Setup-stage object capture is not business success; use `failure_stage`, `skip_reason`,
  `audit_stage_subject_statuses` and downstream object presence as the authoritative boundary.
- Negative cases must cover `[data]`, `[snapshot]`, `[plan]` and `[setup]`; downstream stages need
  focused assertions if the chain reaches them.

## CCR And No-Go

No CCR is required at planning time if agents reuse existing `Candle`, `CandleSeries`,
`MarketStructureEvent`, `MarketStateSnapshot`, `StructureMap.current_direction`, `EntityRef`,
`MarketNarrative.draw_on_liquidity`, `TradingPlan`, `TradingPlanBuildResult`, `M1BarDrivenRunner`
and `EntrySetupSmokeSummary` semantics.

CCR / blocker is required before adding contract-facing fields / statuses, direction taxonomy,
confidence / ambiguity semantics, provider signatures, failure-stage enum values, runner summary
fields, realtime adapter states, session calendar semantics, or any raw vendor / detector private /
free-text / broker evidence path into core contracts.

No-go: no realtime feed, Databento implementation, broker, external API / LLM, credentials, account
permission, trading permission, real orders, full raw CSV in repo, hard-coded direction / DOL /
MSS-BOS / setup allow-list / risk decision / order intent, or production-readiness claim from local
historical validation.
