# Session Break: M1 Fourth Batch Work Orders

Date: 2026-05-01

## Context

`INN-24` asked Architecture Lead to close out the third M1 work order batch and plan the fourth batch.

Third batch is done and merged to:

```text
main@84d0f2b1111cd93e80bb6ab06b7cbe03fc69fce9
```

Completed:

- `INN-21`: HTF profile / narrative to `TradingPlan` input boundary.
- `INN-22`: OTE second candidate setup minimal contract-facing flow.
- `INN-23`: OTE lifecycle replay gate and M1 runbook.

## Decision

Fourth batch should enter paper execution only through two safer prerequisites:

1. deterministic local replay data source / fixture hydration;
2. `ExecutionReport` / fill contract governance.

After those are stable, M1 can add internal deterministic paper-sim execution and then replay observability. External LLM narrative pipeline, TV paper broker, live broker, and external market-data ingestion remain deferred.

Open contract governance:

- `CCR-0002`: Define `ExecutionReport` and paper-sim fill boundary.
- `INN-27` must not start until `CCR-0002` is accepted or its scope is explicitly changed.

## Fourth Batch Issues

All fourth batch issues are currently `backlog` and unassigned, so they do not trigger implementation agents.

| Issue | ID | Intended Owner | Branch | Status |
| --- | --- | --- | --- | --- |
| `INN-25` | `1c6e9845-1ac3-4563-9356-981dd5004e9e` | `ict-qa-replay` + `ict-market-structure` review | `m1-inn-25-deterministic-replay-data` | backlog |
| `INN-26` | `c11836ae-209d-4b30-bd06-037d83c299b0` | Architecture Lead / `ict-architecture-lead` | `m1-inn-26-execution-report-ccr` | backlog |
| `INN-27` | `d4e35cb4-e4b9-45e1-87ab-ce049b7d3e53` | `ict-trading-flow` | `m1-inn-27-paper-sim-execution` | backlog |
| `INN-28` | `b8156c84-8c5b-4d25-b371-5c35288b26f6` | `ict-qa-replay` | `m1-inn-28-replay-observability-runbook` | backlog |

## Updated Docs

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/model_landing_plan.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

## Verification

Command:

```bash
python -m pytest tests/acceptance tests/unit/planning tests/unit/trading_flow tests/unit/entry tests/unit/setup_engine tests/unit/market_structure tests/unit/market_state tests/unit/pda tests/unit/trade_manager
```

Result:

```text
403 passed, 1 existing asyncio_mode warning
```

## Resume Notes

Before starting fourth batch:

1. Confirm the target issue remains `backlog` until Patrick / 主架构师 explicitly activates it.
2. `INN-25` and `INN-26` may start independently after confirmation.
3. Do not start `INN-27` until deterministic replay data exists and `CCR-0002` is accepted.
4. Do not start `INN-28` until paper-sim execution has a stable acceptance surface.
5. Do not use agent mention links in wrap-up comments.
