# Session Break: M1 Fifth-Batch Work Orders

Date: 2026-05-02

## Context

`INN-29` asked Architecture Lead to close the fourth M1 work order batch and plan the fifth batch.

Fourth batch has been merged to remote `main`:

| Issue | PR | Merge commit | Status |
| --- | --- | --- | --- |
| `INN-25` deterministic replay data source | #14 | `4623b5105cc6285bd1e8b000208b2aa8743c085b` | done |
| `INN-26` ExecutionReport / paper-sim fill CCR | #15 | `dba6e46fcd3e859ba500d7d8b53b8982c2bac931` | done |
| `INN-27` deterministic paper-sim execution | #16 | `88f309881fa32f375c83c7166b01909c851d4bb1` | done |
| `INN-28` replay observability / runbook gate | #17 | `6c9d8a378d1f93d330704e7fa4c4ea95e8e48578` | done |

Fourth-batch final focused verification:

- `pytest tests/acceptance` -> 22 passed.
- `pytest tests/unit/data_pipeline tests/unit/planning tests/unit/trading_flow tests/unit/trade_manager` -> 57 passed.
- `python -m compileall src/ict_trader/replay tests/acceptance/test_m1_replay_observability_gate.py` -> passed.
- Known environment limits remain: existing `asyncio_mode` warning; local environment lacks `ruff` / `mypy` / `black`.

## Fifth-Batch Decision

The fifth batch does not start external LLM calls, external market data, TV paper broker, live broker, or real order submission.

Start order:

1. `INN-30`: structured profile / narrative -> `TradingPlan` deterministic gate.
2. `INN-31`: local historical market data ingestion boundary, after `INN-30`.
3. `INN-32`: broker adapter -> `ExecutionReport` projection CCR, governance-only and no broker implementation.
4. `INN-33`: fifth-batch regression matrix and readiness runbook, last.

## Created Issues

| Issue | ID | Intended Owner | Branch | Status |
| --- | --- | --- | --- | --- |
| `INN-30` | `d540c537-3654-4c49-a039-dcd028d177f9` | `ict-trading-flow` | `m1-inn-30-structured-narrative-profile-gate` | backlog |
| `INN-31` | `32a6c417-3e98-4ad3-8a3c-f53b0b8529ac` | `ict-qa-replay` + `ict-market-structure` review | `m1-inn-31-market-data-ingestion-boundary` | backlog |
| `INN-32` | `ab1f01f8-9126-45b0-97b6-eb92b9b79e46` | Architecture Lead / `ict-architecture-lead` | `m1-inn-32-broker-execution-projection-ccr` | backlog |
| `INN-33` | `ec38d98c-a793-4723-b2eb-b59b047a0621` | `ict-qa-replay` | `m1-inn-33-fifth-batch-regression-readiness` | backlog |

Backlog assignment is not a start signal. Only Patrick / 主架构师 should move a fifth-batch issue to `todo`.

## Updated Documents

- `docs/m1/work_orders.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/m1/contract_change_requests.md`
- `docs/m1/model_landing_plan.md`
- `docs/m1/acceptance_scenarios.md`
- `docs/m1/runbook.md`

## Resume Notes

1. Before starting `INN-30`, confirm there is no open CCR affecting `MarketNarrative` / `TradingPlan`.
2. Do not start `INN-31` until `INN-30` has a stable narrative / plan gate.
3. `INN-32` may produce `CCR-0003`, but must not implement broker adapter code.
4. `INN-33` should read outcomes from `INN-30`, `INN-31`, and `INN-32` before locking the readiness matrix.
