# M1 Sixteenth-Batch QA Closure Handoff

Activity Actor: ict-qa-replay

Time confirmed: 2026-05-04T20:03:09+08:00 / 2026-05-04 20:03:09 CST

Issue: `INN-92`

Baseline: `de89691` (`Lock real K-line directional setup boundary`)

## QA Boundary

第十六批真实 K 线 direction evidence -> setup flow 已收口到：

```text
explicit local_historical bearish MSS dataset
  -> closed Candle stream
  -> detector-backed MarketStateSnapshot
  -> snapshot-visible DOL + directional MSS evidence
  -> structured TradingPlan accepted
  -> setup-stage fail-closed on setup-specific missing evidence
```

Default fifteenth-batch 20-row dataset 未被静默替换，仍保持：

```text
[setup] MarketStateSnapshot.structure_map.current_direction is not directional
```

新 dataset:

- `dataset_id=m1-user-nq-06-26-1m-realdata-bearish-mss-slice`
- `data_slice_path=tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv`
- `snapshot_source=detector`
- `plan_source=structured`
- `as_of=2026-03-20T14:18:00Z`

Unicorn / OTE 的新边界均为 `failure_stage="setup"`、`setup_decision_status="not_applicable"`。
`audit_stage_statuses["setup"]="pass"` 只表示 SetupDecision object capture；业务失败以
`failure_stage`、`skip_reason`、`flow_rejection_reasons`、
`audit_stage_subject_statuses["setup"]="not_applicable"` 和下游对象缺失为准。

Current setup evidence gaps:

- Unicorn: `[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep`
- OTE: `[setup] confirmed ote_zone; confirmed fvg or order_block overlapping ote_zone`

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
python -m pytest tests/unit/replay/test_entry_setup_smoke.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/acceptance/test_m1_real_historical_setup_validation_gate.py
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --replay-source local_historical --dataset-id m1-user-nq-06-26-1m-realdata-bearish-mss-slice --snapshot-source detector --plan-source structured --compact
```

Observed local results:

- `tests/unit/replay/test_entry_setup_smoke.py -q`: `17 passed`, existing `asyncio_mode` warning.
- `tests/acceptance/test_m1_entry_setup_smoke_gate.py -q`: `2 passed`, existing `asyncio_mode` warning.
- `tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q`: `13 passed`, existing `asyncio_mode` warning.
- `git diff --check`: passed.
- Unicorn / OTE explicit directional dataset CLI probes both exited `1` with
  `failure_stage="setup"` and no downstream candidate / risk / order / execution / position /
  review objects.
