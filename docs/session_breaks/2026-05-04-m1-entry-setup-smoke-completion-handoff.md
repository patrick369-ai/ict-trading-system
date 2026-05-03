# M1 Entry Setup Smoke Completion Handoff

Activity Actor: Main Session Codex

Timestamp: 2026-05-04T02:07:58+08:00 / 2026-05-04 02:07:58 CST

Current main before archive commit: `3bb68a0` (`Add entry setup smoke acceptance gate`)

## Scope

第十二批目标是快速打通 repo-local Unicorn / OTE entry setup 完整链路，并保持 offline / deterministic / local fixture 边界。

- `Main Session Codex`: 总架构、职责边界、Multica 调度、review、merge、归档。
- `ict-architecture-lead`: `INN-69`，planning / governance / no-go guard，不改 production code。
- `ict-trading-flow`: `INN-70`，runner-based smoke CLI，合入 `main@1c603a9`。
- `ict-market-structure`: `INN-71`，fixture / snapshot / contract read-only boundary review，结论 no CCR required。
- `ict-qa-replay`: `INN-72`，acceptance gate、runbook、scenario 收口，合入 `main@3bb68a0`。

## Runtime Entry

本地未 editable install 时使用：

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

或先安装 editable package：

```bash
python -m pip install -e .
python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
```

Expected happy-path summary:

- `failure_stage: null`
- `skip_reason: null`
- `setup_decision_status: confirmed`
- `risk_status: approved`
- `order_status: ready`
- `execution_status: filled`
- `position_status: open`
- non-empty `review_id`
- all audit stages pass

## Verification

Completed verification:

```bash
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup unicorn --compact
PYTHONPATH=src python -m ict_trader.replay.entry_setup_smoke --setup ote --compact
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/unit/replay/test_bar_driven_runner.py tests/unit/trading_flow/test_unicorn_flow.py tests/unit/trading_flow/test_ote_flow.py
python -m pytest tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m pytest tests/unit/replay/test_entry_setup_smoke.py tests/acceptance/test_m1_entry_setup_smoke_gate.py
python -m compileall src/ict_trader/replay tests/acceptance/test_m1_entry_setup_smoke_gate.py
```

Results:

- Unit focused replay / trading flow command: 44 passed, 1 existing `asyncio_mode` warning.
- Acceptance entry setup smoke gate: 2 passed, 1 existing `asyncio_mode` warning.
- Combined entry setup smoke + acceptance command: 6 passed, 1 existing `asyncio_mode` warning.
- Compileall passed.

## No-Go

This handoff does not authorize:

- live feed
- Databento implementation
- broker integration
- external API or external LLM calls
- credentials, tokens, or secrets
- real order submission

True realtime K-line input remains a separate design / implementation stream. HTF / bias / narrative / orderflow semantics remain constrained by current offline fixture readiness and must not be inferred from M1-only smoke success.

## Next Recommendation

The next optimal batch should stay ordered:

1. Connect available historical slices into a controlled replay provider where contract-compatible.
2. Design a read-only realtime candle ingestion adapter separately with future cloud/container deployment requirements.
3. Expand negative fixtures to cover failure-stage attribution across `[data]`, `[snapshot]`, `[plan]`, `[setup]`, `[risk]`, `[order]`, `[execution]`, `[position]`, and `[review]`.

Do not activate live / broker scope until a separate user decision and explicit work order exist.
