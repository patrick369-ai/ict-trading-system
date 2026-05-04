# M1 Nineteenth-Batch Closed-Bar QA Closure Handoff

Activity Actor: ict-qa-replay

Timestamp: 2026-05-04T22:05:29+08:00 / 2026-05-04 22:05:34 CST

Current branch: `agent/ict-qa-replay/c95c4a9c`

Current main baseline at checkout: `77b3a48` (`Advance closed-bar interface governance`)

## Scope

本 handoff 收口 `INN-107`：只更新 QA acceptance、runbook、regression matrix 和 capability
boundary。未修改 production semantics，未接 realtime feed、Databento、broker、credentials 或真实订单。

## Upstream Status

| Issue | Owner | Status at activation | Closure evidence |
| --- | --- | --- | --- |
| `INN-102` | `ict-architecture-lead` | done / merged | `CCR-0004` 已 decision-ready，但仍为 `Proposed`。 |
| `INN-103` | `ict-qa-replay` | done / merged | `ClosedBarSourceStep` / `ClosedBarSourceStream` envelope 与 `M1ClosedBarInput` 子集映射完成。 |
| `INN-104` | `ict-trading-flow` | done / merged | NQ Unicorn / OTE setup evidence pseudo-live final-boundary equivalence 与 no-lookahead guard 完成。 |
| `INN-105` | `ict-market-structure` | done / merged | Structure 默认不接受 unknown gap；configured gap requires explicit `tick_size`；不猜 point value / mini-micro / calendar。 |
| `INN-106` | `ict-planning` | done / merged | Planning 不从 raw candles、dataset id、instrument name 或 Structure private state 生成 executable plan。 |
| `INN-107` | `ict-qa-replay` | QA closure branch | 本 handoff、`runbook` 和 `acceptance_scenarios` 完成第十九批 QA closure。 |

## Integrated Capability

- Closed-bar source envelope now documents the source-facing step and runner-facing subset.
- Pseudo-live replay over NQ explicit setup evidence datasets matches direct batch replay at the
  final business boundary, excluding generated non-business ids.
- Unknown session gaps fail closed unless an accepted session calendar / registry boundary explains
  them.
- NQ explicit setup evidence datasets remain offline local historical evidence that can reach
  `TradeReview`.
- ES / YM explicit smoke datasets remain data/snapshot/plan smoke only and stop at setup due to
  non-directional `MarketStateSnapshot.structure_map.current_direction`.
- `CCR-0004` remains `Proposed`; no registry / session calendar production implementation is
  accepted by this closure.

## Verification

```text
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/data_pipeline/test_recorded_external_source.py tests/unit/replay/test_bar_driven_runner.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/unit/planning tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_recorded_external_market_data_import_gate.py tests/acceptance/test_m1_deterministic_replay_data_hydration_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py tests/acceptance/test_m1_replay_observability_gate.py -q
168 passed, 1 existing asyncio_mode warning
```

## Boundaries

No-go remains:

- realtime feed, recorded-live network capture, Databento implementation, TradingView realtime,
  MCP realtime, broker feed, TV paper broker, Tradovate, live broker, external API / LLM,
  credentials, account permission, trading permission or real orders.
- authoritative instrument registry / session calendar / rollover production implementation while
  `CCR-0004` is still `Proposed`.
- default mini / micro equivalence, point value inference, session gap guessing or raw timestamp
  heuristics in Structure / Planning / QA.
- full raw NQ / ES / YM CSV in repo.

## Resume Notes

Resume from this branch plus `main@77b3a48`. If future work needs registry / calendar facts, first
resolve `CCR-0004` and then update `docs/m1/contracts.md` before implementation. QA should continue
using failure-stage localization rather than changing production semantics to make a replay pass.
