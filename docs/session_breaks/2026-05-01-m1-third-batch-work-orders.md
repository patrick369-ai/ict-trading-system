# Session Break: M1 Third Batch Work Orders

Date: 2026-05-01

## Context

`INN-20` asked Architecture Lead to close out the second M1 work order batch and plan the third batch.

Second batch is done and merged to:

```text
main@fef291019dc5f65cf42092b2082b850a1ce2bead
```

Completed:

- `INN-17`: `PositionState` / `TradeReview` minimal lifecycle.
- `INN-18`: lifecycle replay gate.
- `INN-19`: planning / entry dependency and legacy `Setup` boundary cleanup.

## Decision

Third batch should not jump directly to paper execution or data ingestion. The next constraints are inside the M1 core:

1. Stabilize HTF profile / narrative / `TradingPlan` input boundary.
2. Add OTE as the second candidate setup through the same contract-facing flow.
3. Add OTE replay acceptance and an M1 runbook.

Paper execution and data ingestion remain deferred until both Unicorn and OTE run through stable plan, setup, risk, order, position, and review gates.

## Third Batch Issues

All third batch issues are currently `backlog` and unassigned, so they do not trigger implementation agents.

| Issue | ID | Intended Owner | Branch | Status |
| --- | --- | --- | --- | --- |
| `INN-21` | `cf501af4-db8d-4637-86e1-9540c99650bc` | Architecture Lead + `ict-trading-flow` | `m1-inn-21-plan-input-boundary` | backlog |
| `INN-22` | `b41b6e27-01f7-4380-b891-d6b43c051399` | `ict-trading-flow` | `m1-inn-22-ote-min-flow` | backlog |
| `INN-23` | `707fed73-5b71-4da1-8aa2-f347ac3313b1` | `ict-qa-replay` | `m1-inn-23-ote-replay-runbook` | backlog |

## Updated Docs

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/model_landing_plan.md`

## Verification

- `pytest tests/acceptance tests/unit/entry tests/unit/market_state tests/unit/market_structure tests/unit/pda tests/unit/planning tests/unit/setup_engine tests/unit/trade_manager tests/unit/trading_flow tests/unit/test_sanity.py`
  - Result: 385 passed, 1 existing `asyncio_mode` warning.
- Full `pytest`
  - Result: 405 passed, 24 failed, 3 errors, 21 warnings.
  - Failure class: existing async / external integration environment issues, including unhandled `pytest.mark.asyncio` tests and TV MCP / paper broker integration tests. No production code was changed in `INN-20`.

## Resume Notes

Before starting any third batch implementation issue:

1. Confirm there is no open CCR in `docs/m1/contract_change_requests.md`.
2. Confirm intended owner and branch.
3. Assign the issue to the execution Agent only when Patrick / 主架构师 explicitly wants it started.
4. Change issue status from `backlog` to `todo` only after the scope and branch are confirmed.
