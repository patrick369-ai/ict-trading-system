# M1 Acceptance Declaration

Activity Actor: `ict-architecture-lead`

Approved By: User (pending)

Dispatched by: Main Session Claude

Issue: `INN-120` `[M1→M2][LEAD] M1 Acceptance Declaration + M2 Charter Draft`

Branch: `agent/ict-architecture-lead/47366cb8`

Baseline: `5424d11 Switch M1 agent runtime from Codex to Claude (#56)` /
last functional change `955bec5 Close twenty-first-batch closed-bar entry QA`

Current task time confirmed: 2026-05-05 22:12:00 CST / `2026-05-05T22:12:00+08:00`

Status: Draft — evidence trail collected by Lead；最终 acceptance 由 User 拍板。

---

## 1. Project Goal

引自 `docs/m1/agent_collaboration_model.md` §5（项目验收口径，未做任何措辞改写）：

```text
项目目标:
围绕 Unicorn setup 打通从历史行情 / replay 到 market structure、market state、
narrative/plan、setup、entry、risk、order、position、review 的最小闭环,
并保留 OTE 作为第二候选扩展点。

项目验收口径:
- 能在 replay 环境中复现一笔完整 Unicorn trade lifecycle。
- 每一笔交易能追溯到 TradingPlan。
- 每一个 setup decision 能追溯到 detector 输出。
- 每一个 order intent 都来自 TradeCandidate + RiskDecision。
- 每一次 replay 都能生成 review skeleton。
```

本文不改写、不重译、不补充以上 5 条；只为它们收集 evidence trail。

---

## 2. 5 Verification Criteria — Evidence Matrix

每个 cell 给 4 项：**acceptance test 路径 + run 命令 + 最新 pass 结果时间 + commit hash + relevant contract section**。

NQ Unicorn 与 NQ OTE 共用同一套 contract、同一份 fixture-per-setup，evidence 各自独立。

| 验收 # | 内容 | NQ Unicorn evidence | NQ OTE evidence |
| --- | --- | --- | --- |
| 1 | 能在 replay 环境中复现一笔完整 Unicorn trade lifecycle | `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review -v` <br> latest pass: 2026-05-05 22:13 CST (`13 passed in 1.29s` 内) <br> commit: `d7107d8 test: add M1 lifecycle replay gate`, baseline `955bec5` <br> contracts: §6.1 SetupDecision → §6.2 TradeCandidate → §6.3 RiskDecision → §6.4 OrderIntent → §6.5 ExecutionReport → §7.1 PositionState → §7.2 TradeReview | `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review -v` <br> latest pass: 2026-05-05 22:13 CST (4/4 OTE lifecycle passed) <br> commit: `438b235 test: add M1 OTE replay gate runbook`, baseline `955bec5` <br> contracts: §6.1–§7.2，OTE setup evidence §3.3 |
| 2 | 每一笔交易能追溯到 `TradingPlan` | `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review` (`_require_trade_review` 校验 `plan_id`、`setup_decision_id`、`candidate_id`、`risk_decision_id`、`order_intent_id` 五重 ref 一致) + `::test_lifecycle_review_rejects_broken_traceability_chain`（断 traceability 时 review 必须拒绝） + `tests/acceptance/test_m1_structured_narrative_plan_gate.py::test_unicorn_structured_narrative_plan_reaches_paper_sim_execution`（结构化 narrative → plan 路径） <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_structured_narrative_plan_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `d7107d8`, `8d87076 Add structured narrative plan gate` <br> contracts: §5.0 Profile/Regime Input Boundary, §5.2 TradingPlan, §6.1 SetupDecision.plan_id, §7.2 TradeReview.plan_id | `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` + `::test_lifecycle_ote_without_plan_fails_closed_before_setup_candidate_and_order` + `::test_lifecycle_ote_review_rejects_broken_traceability_chain` + `tests/acceptance/test_m1_structured_narrative_plan_gate.py::test_ote_structured_narrative_plan_reaches_paper_sim_execution` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_structured_narrative_plan_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `438b235`, `8d87076` <br> contracts: §5.0, §5.2, §6.1, §7.2 |
| 3 | 每一个 setup decision 能追溯到 detector 输出 | `tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py::test_projection_gate_exposes_unicorn_m1_detector_evidence` + `::test_snapshot_gate_builds_replay_ready_snapshot_with_resolvable_refs` + `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py` (`_assert_refs_resolve` + `_assert_snapshot_replay_ready` 强制 SetupDecision.evidence 中的 `EntityRef` 必须能在 `MarketStateSnapshot` 内解析回 detector emitted event) <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `259262a test: add M1 unicorn replay gate`, `d7107d8` <br> contracts: §3.1 Event Families, §3.2 M1 Required Event Set, §3.3 Unicorn / OTE Setup Evidence Requirements, §4.4 Ref Resolution Invariant, §6.1 SetupDecision.evidence | `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` (`_assert_refs_resolve`、`_unresolved_event_source_refs`、`_assert_plan_replay_ready`，setup evidence 包含 OTEZone / FVG / OB ref) + `tests/acceptance/test_m1_real_historical_setup_validation_gate.py::test_real_historical_setup_evidence_dataset_reaches_review[batch-ote-...NQ 06-26]` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `438b235`, `1b8383f Wire ES YM setup evidence replay gates` <br> contracts: §3.3 OTE evidence requirements, §4.4 Ref Resolution Invariant, §6.1 SetupDecision.evidence |
| 4 | 每一个 order intent 都来自 `TradeCandidate + RiskDecision` | `tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py::test_full_flow_bullish_unicorn_replay_reaches_ready_order` + `::test_full_flow_without_plan_fails_closed_before_candidate_and_order` + `::test_full_flow_empty_direction_plan_fails_closed_without_candidate_or_order` + `::test_full_flow_risk_reject_does_not_produce_ready_or_submitted_order` + `tests/acceptance/test_m1_paper_sim_execution_gate.py::test_unicorn_paper_sim_execution_reaches_trade_review` + `::test_paper_sim_rejects_risk_rejected_order_before_position_open` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py tests/acceptance/test_m1_paper_sim_execution_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `80450b1 test: add M1 unicorn full flow replay gate`, `88f3098 feat: add deterministic paper sim execution` <br> contracts: §6.2 TradeCandidate, §6.3 RiskDecision, §6.4 OrderIntent (`RiskDecision.status != "approved"` 时禁止 `ready` / `submitted`), §8 Forbidden Data Paths | `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_ote_risk_reject_replay_does_not_open_position` + `tests/acceptance/test_m1_paper_sim_execution_gate.py::test_ote_paper_sim_execution_reaches_trade_review` + 共用的 `test_paper_sim_rejects_risk_rejected_order_before_position_open` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_paper_sim_execution_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `438b235`, `88f3098` <br> contracts: §6.2–§6.4, §6.5 ExecutionReport, §8 |
| 5 | 每一次 replay 能生成 review skeleton | `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review` (`_require_trade_review` 校验 review 持有 plan/setup/candidate/risk/order ref) + `tests/acceptance/test_m1_replay_observability_gate.py::test_lifecycle_replay_gates_expose_stage_audit_summary[m1_unicorn_bullish_replay_fixture-UNICORN-run_unicorn_trading_flow]` + `::test_paper_sim_replay_gate_exposes_execution_audit_summary[...UNICORN...]` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_replay_observability_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `d7107d8`, `6c9d8a3 feat: add replay observability audit summary` <br> contracts: §7.2 TradeReview, ReplayAuditSummary stage subjects | `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` (`_require_trade_review`) + `tests/acceptance/test_m1_replay_observability_gate.py::test_lifecycle_replay_gates_expose_stage_audit_summary[m1_ote_bullish_replay_fixture-OTE-run_ote_trading_flow]` + `::test_paper_sim_replay_gate_exposes_execution_audit_summary[...OTE...]` <br> command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_replay_observability_gate.py -v` <br> latest pass: 2026-05-05 22:13 CST <br> commits: `438b235`, `6c9d8a3` <br> contracts: §7.2, ReplayAuditSummary stage subjects |

Aggregate run during this session:

```bash
PYTHONPATH=src:. python -m pytest tests/acceptance/ -v
```

- Result: `100 passed in 29.64s`
- Run time: 2026-05-05 22:13 CST
- Environment: system Python 3.13.12, pytest 9.0.2, pytest-asyncio 1.3.0, no `asyncio_mode` warning
- Branch baseline: `5424d11`（与 `origin/main` 一致）；最近一笔功能 commit `955bec5`

Runbook §2 readiness baseline command:

```bash
PYTHONPATH=src:. python -m pytest \
  tests/unit/data_pipeline/test_local_historical_bar_stream.py \
  tests/unit/replay/test_bar_driven_runner.py \
  tests/unit/replay/test_entry_setup_smoke.py \
  tests/unit/market_structure/test_detector_stack.py \
  tests/unit/market_state/test_detector_backed_hydration.py \
  tests/acceptance/test_m1_local_historical_data_ingestion_gate.py \
  tests/acceptance/test_m1_entry_setup_smoke_gate.py \
  tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

- Result: `123 passed in 31.16s`
- Run time: 2026-05-05 22:14 CST
- 与 `INN-117` closure 中 Main Session Codex 记录一致，无 readiness 退化。

---

## 3. NQ Unicorn Acceptance Evidence Trail

### 3.1 Verification 1 — Complete lifecycle replay (NQ Unicorn)

- Test: `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review`
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review -v`
- 该 test 串起 detector events → `MarketStateSnapshot` → `TradingPlan` → `SetupDecision`(confirmed) → `TradeCandidate` → `RiskDecision`(approved) → `OrderIntent`(ready→submitted) → `PositionState`(planned→submitted→open→closed) → `TradeReview`，并断言每个 stage 输出非空、ref 可解析、direction 一致。
- 配合 `test_lifecycle_risk_reject_replay_does_not_open_position` 验证 risk 拒绝时不开仓；`test_lifecycle_review_rejects_broken_traceability_chain` 验证人为破坏 traceability 时 review 必须报错（fail-closed 反向证据）。
- Latest pass: 2026-05-05 22:13 CST
- Commit: `d7107d8 test: add M1 lifecycle replay gate`
- Contract section: `docs/m1/contracts.md` §6 Setup To Order Contracts + §7 Position And Review Contracts

### 3.2 Verification 2 — Trade traceable to `TradingPlan` (NQ Unicorn)

- Test: `test_lifecycle_bullish_unicorn_replay_reaches_trade_review` 中 `_require_trade_review` 显式断言 `TradeReview.plan_id == TradingPlan.id`、`TradeReview.setup_decision_id == SetupDecision.id`、`TradeReview.candidate_id == TradeCandidate.id`、`TradeReview.risk_decision_id == RiskDecision.id`、`TradeReview.order_intent_id == OrderIntent.id`。
- 反向 evidence：`test_lifecycle_review_rejects_broken_traceability_chain` 故意打断链路时 review 必须 fail。
- 结构化 narrative → plan 输入边界由 `tests/acceptance/test_m1_structured_narrative_plan_gate.py::test_unicorn_structured_narrative_plan_reaches_paper_sim_execution` 覆盖（fail-closed: profile/regime/session/DOL 缺失时不得生成 plan）。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_structured_narrative_plan_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `d7107d8`, `8d87076 Add structured narrative plan gate`
- Contracts: §5.0 Profile / Regime Input Boundary, §5.2 TradingPlan, §6.1 SetupDecision.plan_id, §7.2 TradeReview.plan_id

### 3.3 Verification 3 — Setup decision traceable to detector output (NQ Unicorn)

- Tests:
  - `tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py::test_projection_gate_exposes_unicorn_m1_detector_evidence`：要求 detector 输出包含 Unicorn 所需 `BreakerBlock` / `FVG` / `LiquiditySweep` / `Displacement` 等事件，且 source ref 全部能 resolve 回原 detector entity。
  - `::test_snapshot_gate_builds_replay_ready_snapshot_with_resolvable_refs`：`MarketStateSnapshot.active_events` / `recent_events` / `key_levels` 中所有 `EntityRef` 必须 resolvable。
  - `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py` `_assert_refs_resolve` + `_assert_snapshot_replay_ready` 保证 `SetupDecision.evidence` 内每个 `EntityRef` 能在当前 snapshot 内 resolve。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `259262a test: add M1 unicorn replay gate`, `d7107d8`
- Contracts: §3.1 Event Families, §3.2 M1 Required Event Set, §3.3 Unicorn / OTE Setup Evidence Requirements, §4.4 Ref Resolution Invariant, §6.1 SetupDecision.evidence

### 3.4 Verification 4 — Order intent from `TradeCandidate + RiskDecision` (NQ Unicorn)

- Tests:
  - `tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py::test_full_flow_bullish_unicorn_replay_reaches_ready_order` 验证正向链路。
  - `::test_full_flow_without_plan_fails_closed_before_candidate_and_order` 验证缺 plan 时不得有 candidate/order。
  - `::test_full_flow_empty_direction_plan_fails_closed_without_candidate_or_order` 验证 plan direction 为空时 fail-closed。
  - `::test_full_flow_risk_reject_does_not_produce_ready_or_submitted_order` 验证 risk reject 时禁止 `ready` / `submitted`。
  - `tests/acceptance/test_m1_paper_sim_execution_gate.py::test_unicorn_paper_sim_execution_reaches_trade_review` 验证 deterministic paper-sim execution 串通 OrderIntent → ExecutionReport → PositionState → TradeReview。
  - `::test_paper_sim_rejects_risk_rejected_order_before_position_open` 反向证据。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_full_flow_replay_gate.py tests/acceptance/test_m1_paper_sim_execution_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `80450b1 test: add M1 unicorn full flow replay gate`, `88f3098 feat: add deterministic paper sim execution`
- Contracts: §6.2 TradeCandidate, §6.3 RiskDecision, §6.4 OrderIntent (`RiskDecision.status != "approved"` 时禁止 ready / submitted), §6.5 ExecutionReport, §8 Forbidden Data Paths

### 3.5 Verification 5 — Replay generates review skeleton (NQ Unicorn)

- Tests:
  - `tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py::test_lifecycle_bullish_unicorn_replay_reaches_trade_review` 中 `_require_trade_review` 断言 review 字段齐全、ref 一致。
  - `tests/acceptance/test_m1_replay_observability_gate.py::test_lifecycle_replay_gates_expose_stage_audit_summary[m1_unicorn_bullish_replay_fixture-UNICORN-run_unicorn_trading_flow]` 验证 `ReplayAuditSummary` 在 lifecycle gate 上每个 stage（detector/snapshot/plan/setup/candidate/risk/order/position/review）都有 subject。
  - `::test_paper_sim_replay_gate_exposes_execution_audit_summary[...UNICORN...]` 同时覆盖 paper-sim execution 路径。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py tests/acceptance/test_m1_replay_observability_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `d7107d8`, `6c9d8a3 feat: add replay observability audit summary`
- Contracts: §7.2 TradeReview, ReplayAuditSummary stage subjects（runbook §2）

---

## 4. NQ OTE Acceptance Evidence Trail

### 4.1 Verification 1 — Complete lifecycle replay (NQ OTE)

- Test: `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review`
- 同 §3.1 结构，但 setup 模型为 `OTE`，依赖 OTEZone + FVG / OrderBlock overlap evidence。
- 反向覆盖：`test_lifecycle_ote_without_plan_fails_closed_before_setup_candidate_and_order` (无 plan 时 fail-closed)、`test_lifecycle_ote_risk_reject_replay_does_not_open_position`、`test_lifecycle_ote_review_rejects_broken_traceability_chain`。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST（4 个 OTE lifecycle 用例全 pass）
- Commit: `438b235 test: add M1 OTE replay gate runbook`
- Contracts: §6.1–§7.2，OTE setup evidence §3.3

### 4.2 Verification 2 — Trade traceable to `TradingPlan` (NQ OTE)

- `test_lifecycle_bullish_ote_replay_reaches_trade_review` 中 `_require_trade_review` 同样强制 plan / setup / candidate / risk / order 五重 ref 一致；`_assert_plan_replay_ready` 强制 `TradingPlan.allowed_setups` 含 `OTE`、`draw_on_liquidity` 必须可解析。
- 反向证据：`test_lifecycle_ote_without_plan_fails_closed_before_setup_candidate_and_order` 与 `test_lifecycle_ote_review_rejects_broken_traceability_chain`。
- 结构化 narrative → plan：`tests/acceptance/test_m1_structured_narrative_plan_gate.py::test_ote_structured_narrative_plan_reaches_paper_sim_execution`。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_structured_narrative_plan_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `438b235`, `8d87076`
- Contracts: §5.0, §5.2, §6.1, §7.2

### 4.3 Verification 3 — Setup decision traceable to detector output (NQ OTE)

- Tests:
  - `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` 中 `_assert_refs_resolve` + `_unresolved_event_source_refs` + `_assert_plan_replay_ready` 保证 setup evidence 中的 `OTEZone` / `FVG` / `OrderBlock` ref 能在 snapshot 内 resolve。
  - `tests/acceptance/test_m1_real_historical_setup_validation_gate.py::test_real_historical_setup_evidence_dataset_reaches_review[batch-ote-m1-user-nq-06-26-1m-realdata-ote-setup-evidence-slice-...NQ 06-26]` 在 NQ 06-26 sanitized OTE setup evidence slice 上做端到端复测。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py "tests/acceptance/test_m1_real_historical_setup_validation_gate.py::test_real_historical_setup_evidence_dataset_reaches_review" -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `438b235`, `1b8383f Wire ES YM setup evidence replay gates`（同一份测试支撑 NQ + ES + YM 多品种 setup evidence；NQ OTE 由 batch-ote-m1-user-nq-... 节段覆盖）
- Contracts: §3.3 OTE evidence requirements (snapshot-visible OTEZone + FVG/OB overlap), §4.4 Ref Resolution Invariant, §6.1 SetupDecision.evidence

### 4.4 Verification 4 — Order intent from `TradeCandidate + RiskDecision` (NQ OTE)

- Tests:
  - `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_ote_risk_reject_replay_does_not_open_position`：risk reject 直接终止链路，position 不开。
  - `tests/acceptance/test_m1_paper_sim_execution_gate.py::test_ote_paper_sim_execution_reaches_trade_review`：OTE paper-sim execution 路径覆盖 OrderIntent → ExecutionReport → PositionState → TradeReview。
  - 共用反向证据 `test_paper_sim_rejects_risk_rejected_order_before_position_open` 同时覆盖 OTE 路径（fixture 参数化）。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_paper_sim_execution_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `438b235`, `88f3098`
- Contracts: §6.2–§6.4, §6.5, §8

### 4.5 Verification 5 — Replay generates review skeleton (NQ OTE)

- Tests:
  - `tests/acceptance/test_m1_ote_lifecycle_replay_gate.py::test_lifecycle_bullish_ote_replay_reaches_trade_review` `_require_trade_review`。
  - `tests/acceptance/test_m1_replay_observability_gate.py::test_lifecycle_replay_gates_expose_stage_audit_summary[m1_ote_bullish_replay_fixture-OTE-run_ote_trading_flow]`。
  - `::test_paper_sim_replay_gate_exposes_execution_audit_summary[...OTE...]`。
- Command: `PYTHONPATH=src:. python -m pytest tests/acceptance/test_m1_ote_lifecycle_replay_gate.py tests/acceptance/test_m1_replay_observability_gate.py -v`
- Latest pass: 2026-05-05 22:13 CST
- Commits: `438b235`, `6c9d8a3`
- Contracts: §7.2 TradeReview, ReplayAuditSummary stage subjects

---

## 5. Out-of-Scope Items Carried to M2

以下条目**不属于 §5 5 条验收口径**；它们是 M1 在 `agent_collaboration_model.md` §5、`HANDOFF.md`、`docs/m1/architecture_lead_memory.md` §11 / §12 中明确列入 future scope 或 no-go 的内容，**不影响 M1 acceptance 判定**。

1. **Multi-symbol production path (ES / YM / 任何 mini ↔ micro 等价)**：当前仓库内 ES / YM 仅以 sanitized smoke / setup evidence slice 形式存在，由 `tests/acceptance/test_m1_local_historical_data_ingestion_gate.py` 与 `test_m1_real_historical_setup_validation_gate.py` 覆盖；authoritative `InstrumentMetadata` / `SessionCalendar` / `RolloverBoundary` 由 `CCR-0004` (Proposed) 治理，未 accept 前不构成 multi-symbol production readiness。
2. **Live broker / Tradovate / TV paper broker / external API / external LLM / live feed / MCP realtime / token / secret / 真实订单**：M1 全程 no-go，相关 fail-closed guard 已在 contract §8 与 work_orders.md 第 56 / 57 条 No-Go 段落明确。
3. **Phase 5 Confluence Engine v0**：`HANDOFF.md` 列为 Sprint 4 候选，从未进入 M1 主链路；Confluence layer 在 M1 中通过 `quality_flags` + setup evidence 简化承担。
4. **Phase 7 LLM Bias v1（Weekly / Session / Intraday + 80% 硬闸 backtest harness）**：M1 仅做 Daily Bias v0 (`bias_engine/daily.py`) + offline LLM orchestration harness (`INN-45` / `INN-50`)；weekly / session / intraday bias 与 80% accuracy gate 整体延 M2。
5. **Phase 10 Risk Manager v1（仓位 sizing 升级 / daily 止损 / 连亏冷静期 / dead man switch / trailing SL / multi-setup 同 bar 资金竞争）**：M1 risk layer 是最小决策；`HANDOFF.md` Open loop #19 与 `conflicts.md #040` 已记录 M2 显式化点。
6. **Recorded-live capture adapter**：closed candle stream contract §2.7 已写入 future `recorded-live` 与 future realtime adapter 的 read-only 边界，M1 仅实现 `local_historical`。
7. **Realtime / pseudo-live 真实经纪商对接、live order routing、capacity test、capital deployment**。
8. **`pda_engine` legacy → market_structure 完整重构 / Decision #26 Pine→Python 翻译完成**：M1 通过 contract §2.2 Legacy Status Mapping + Code Migration Notes §9 暂时桥接，未规定 detector 内部判据完成 redo。

---

## 6. Open Loops Within M1 Scope That Don't Block Acceptance

以下属于 M1 范围但**对 §5 5 条验收口径无 blocking**；可作为 M1 收官 chore，也可由 User 决定整体延 M2：

1. **`asyncio_mode` warning 历史记录**：早期 readiness baseline 记录为 "1 warning"，源自缺装 `pytest-asyncio`；当前环境 `pytest-asyncio 1.3.0` 已装，本次 100 acceptance + 123 readiness 均为 0 warning。建议（由 User 拍板）：(a) 维持现状，runbook 记录已是事实陈述；(b) 在 runbook §2 顶部加一段 "post-fix baseline" 显式说明，便于 archive。
2. **`docs/m1/runbook.md` 重述顺序**：runbook 现在仍以最新批次（第二十一批 closed-bar entry）开头，向下回溯到第五 / 第六 / 第七 / ... 批；M1 acceptance 后是否要调换为 "M1 5 条验收 → 各批次 closure"、为 M2 留出新条目入口位，由 User 与 Main Session Claude 决定，不属于 Lead 单方面变更。
3. **`docs/m1/work_orders.md` final closure note**：work_orders.md 已积累到 §57 INN-114；建议在 M1 done 时由 Main Session Claude 追加一节 "M1 Acceptance Closure Index"，引用本文件并不重写已 closure batch。Lead 不替主会话动手，留待 User 决定时机。
4. **DOL provider hardening (`MarketNarrative.draw_on_liquidity` `Decimal` ↔ `EntityRef` 回溯严格化)**：`docs/m1/contracts.md` §5.0 / §5.1 / §5.2 已要求 `Decimal` DOL 必须能回溯到 snapshot 来源，并由 `60fc76d Tighten structured plan DOL evidence validation` 落地；如果 User 希望在 M1 内进一步 hardening（增加 strict provider mode），属可选 chore，否则延 M2。
5. **Bloomberg console UI projector 实现**：`INN-62` 仅交付 read-model schema + HTML prototype；真正的 dashboard projector / live view 为 future，与 M1 5 条口径独立。
6. **`pda_engine` legacy 命名收口（contract §9 Code Migration Notes）**：legacy `entry_engine.Setup` / `pda_engine` 命名清理列在 contract §9 与 contract_change_requests.md §8 Deferred Questions；M1 不要求改名，是 M2 整理项。

---

## 7. Acceptance Recommendation

**由 User 拍板**。

Lead 提交事实，不替 User 宣布 M1 done。

User 决议时建议核对：

- §2 Evidence Matrix 的 5 × {NQ Unicorn, NQ OTE} = 10 cells 是否 4 项 evidence 齐全（acceptance test 路径 + run 命令 + 最新 pass 时间 + commit hash + contract section）。
- §5 中的 Out-of-Scope 项目是否符合 User 心目中的 M1 边界；若有 User 认为应纳入 M1 的项目，应回到 §5 / §6 重新归类，**不是修改 §2**。
- §6 中的 Open Loops 是否需要在 User 宣布 M1 done 之前先收口；若需要，请明确指派 owner / batch / branch。
- 是否同意：M1 acceptance declaration 形成后，由 Main Session Claude 起草 M1 Closure session break，并由 Lead 在 `docs/m1/work_orders.md` 末尾追加 "M1 Acceptance Closure Index"。

User 可能的决议形态（仅供参考，不预设倾向）：

- **A. M1 done**：5 条验收口径在 NQ Unicorn + NQ OTE 上 evidence 齐全，§5 Out-of-Scope 与 §6 Open Loops 全部接受作为 M2 / chore；进入 M2 charter 决议（见 `docs/m2/m2_charter_draft.md`）。
- **B. M1 done with chore**：先收口 §6 中某几项（例如 runbook 重述顺序、work_orders.md closure index、DOL hardening），再宣布 M1 done。
- **C. M1 not done yet**：User 指出某条 §5 Out-of-Scope 项目应被纳入 M1 5 条验收（这种情况 Lead 会重新提交 evidence 并补 work order，不在本 declaration 范围内自行调整）。

Activity Attribution:

- Activity Actor: `ict-architecture-lead`
- Approved By: User (pending)
- Dispatched by: Main Session Claude
