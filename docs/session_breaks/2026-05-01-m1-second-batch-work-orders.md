# Session Break: M1 Second Batch Work Orders

Date: 2026-05-01

## Context

M1 first batch has been integrated into `main@80450b16256f03724377b7d3c67fdd7c5709a6ef`.

Completed first batch:

- `INN-15`: M1 contract baseline.
- `INN-11`: `market_structure` projection and `MarketStateSnapshot`.
- `INN-13`: Unicorn detector / snapshot replay gate and full-flow replay gate.
- `INN-14`: Unicorn flow through `OrderIntent`.
- `INN-12`: CCR baseline, currently no open CCR.

## New Backlog Issues

Second batch work orders were created in Multica as backlog, so they do not automatically start execution:

| Identifier | Issue ID | Owner | Branch |
| --- | --- | --- | --- |
| `INN-17` | `849e30a6-edb1-4d91-833c-a09d4ebc703b` | `ict-trading-flow` | `m1-inn-17-position-review-lifecycle` |
| `INN-18` | `9a8d9dff-5621-4afe-99c9-c96fb281409c` | `ict-qa-replay` | `m1-inn-18-lifecycle-replay-gate` |
| `INN-19` | `c264a03f-aa3c-45f8-9f47-c7d95d2c79d9` | `ict-trading-flow` | `m1-inn-19-planning-entry-cleanup` |

## Governance Updates

Updated files:

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/contract_change_requests.md`

No production code was changed in this governance pass.

## Next Decision

Before starting execution, Patrick / main architect should decide which backlog issue moves to todo first.

Recommended order:

1. Start `INN-17` to implement minimal `PositionState` / `TradeReview` lifecycle.
2. Start `INN-18` after `INN-17` has a testable lifecycle surface.
3. Start `INN-19` after or alongside `INN-17`, only if file ownership does not overlap.

If `INN-17` discovers missing lifecycle or execution fields, it must file a CCR before changing cross-context contract fields.
