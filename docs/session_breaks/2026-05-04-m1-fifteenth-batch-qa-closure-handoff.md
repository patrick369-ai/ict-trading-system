# M1 Fifteenth-Batch QA Closure Handoff

Activity Actor: ict-qa-replay

Time confirmed: 2026-05-04T19:06:59+08:00 / 2026-05-04 19:06:59 CST

Issue: `INN-87`

Baseline: `origin/main@7650cd9` (`Capture real setup boundary in entry smoke`)

## QA Boundary

第十五批真实 K 线链路当前收口为：

```text
local_historical NQ 06-26 1m 20-row slice
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible confirmed BSL / SSL DOL evidence
  -> structured TradingPlan provider accepted
  -> setup-stage fail-closed
```

Unicorn / OTE structured real-data smoke 的业务边界不是 `audit_stage_statuses["setup"]="pass"`。
该字段只说明 setup stage object capture 已完成。业务边界必须以
`failure_stage="setup"`、`skip_reason`、`audit_stage_subject_statuses["setup"]="not_applicable"`
以及下游对象缺失为准。

当前 fail-closed reason:

```text
[setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

`candidate_id`、`risk_status`、`order_status`、`execution_status`、`position_status` 和
`review_id` 均不产生。

## QA Scope

本次只收口 acceptance、runbook、acceptance scenarios、work orders 和 handoff；未修改
production semantics、detector、snapshot hydration、plan provider、flow wiring、shared contract
或 broker / realtime / external path。

No-go 保留：不接 realtime feed、Databento、broker、external API / LLM、credentials、account
permission、trading permission 或真实订单。

## Focused Verification

```bash
python -m pytest tests/unit/replay/test_entry_setup_smoke.py -q
python -m pytest tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py -q
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py -q
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --snapshot-source detector --plan-source structured --compact
```

Observed local results:

- `tests/unit/replay/test_entry_setup_smoke.py -q`: `14 passed`, existing `asyncio_mode` warning.
- `tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py -q`:
  `37 passed`, existing `asyncio_mode` warning.
- `tests/acceptance/test_m1_entry_setup_smoke_gate.py -q`: `2 passed`, existing
  `asyncio_mode` warning.
- `tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q`: `11 passed`, existing
  `asyncio_mode` warning.
- Combined entry + real historical acceptance: `13 passed`, existing `asyncio_mode` warning.
- Unicorn / OTE structured real-data CLI probes both exited `1` with `failure_stage="setup"`.
