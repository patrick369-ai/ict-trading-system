# M1 Acceptance Declaration + M2 Charter Draft Handoff

Activity Actor: `ict-architecture-lead`

Approved By: User (pending)

Dispatched by: Main Session Claude

Issue: `INN-120` `[M1→M2][LEAD] M1 Acceptance Declaration + M2 Charter Draft`

Branch: `agent/ict-architecture-lead/47366cb8`

Baseline: `5424d11 Switch M1 agent runtime from Codex to Claude (#56)` /
last functional change `955bec5 Close twenty-first-batch closed-bar entry QA`

Current task time confirmed: 2026-05-05 22:12:00 CST / `2026-05-05T22:12:00+08:00`

Status: Draft — 等 Main Session Claude review；Lead 不替 User 宣布 M1 done，不预设 M2 主推方向。

---

## 1. 事实记录

- 收到 `INN-120` 任务时 status `todo`，Lead 切到 `in_progress`，没有 prior comment。
- Lead 读取必读输入：`docs/m1/architecture_lead_memory.md`（含 §13 INN-78 / §14 INN-83 / §15 INN-88 / §16 INN-93 governance trail）、`docs/m1/multica_workspace.md`（含 §3.1 Runtime Swap Log 2026-05-05 17:13 CST Codex→Claude）、`docs/m1/agent_collaboration_model.md` §5（5 条验收口径权威）、`instructions/SOUL.md`（"接近实盘" 唯一判断准则）、`HANDOFF.md`（Phase 1-15 路线图 + Sprint 4 候选 + atom 实施盘点）、`instructions/Project_Memory_and_Strategy.md` 决议 #21 / #26 / #27（识别/质量分离 + Pine→Python pivot + Taxonomy v2.1 5 层架构）。
- 读取 `docs/m1/contracts.md`（v0 + INN-15 / INN-21 / INN-26 / INN-32 / INN-78 / INN-96 / INN-101 / INN-103）、`docs/m1/contract_change_requests.md`（CCR-0002 Accepted / CCR-0003 Accepted / CCR-0004 Proposed）、`docs/m1/work_orders.md`（最新 §57 INN-114 closure 至 `feef83a` / `fe7d8f7` / `955bec5`）、`docs/m1/runbook.md`（v31 + post-pytest-asyncio fix）。
- Acceptance test 实跑结果：
  - `PYTHONPATH=src:. python -m pytest tests/acceptance/ -v` → `100 passed in 29.64s`，2026-05-05 22:13 CST。
  - Runbook §2 readiness baseline → `123 passed in 31.16s`，2026-05-05 22:14 CST，无 `asyncio_mode` warning（`pytest-asyncio 1.3.0` 已装）。
- Evidence 收集结果（详见 `docs/m1/m1_acceptance_declaration.md`）：5 条验收口径在 NQ Unicorn + NQ OTE 上各有 4 项 evidence（test path / command / pass time / commit hash / contract section），10 个 cells 全部 evidence 齐全。
- 起草交付物：
  - `docs/m1/m1_acceptance_declaration.md`（新文件，§1 Project Goal / §2 Evidence Matrix / §3 NQ Unicorn / §4 NQ OTE / §5 Out-of-Scope to M2 / §6 Open Loops Within M1 / §7 Acceptance Recommendation by User）。
  - `docs/m2/m2_charter_draft.md`（新文件 + 新目录，§1 Context / §2 Charter Approach / §3 8 候选 A–H / §4 Evaluation Matrix / §5 Decision Required from User）。
  - `docs/session_breaks/2026-05-05-m1-acceptance-and-m2-charter-handoff.md`（本文件）。

## 2. 候选总览（不预设主推方向）

| Candidate | One-line scope |
| --- | --- |
| A | Multi-symbol production path（CCR-0004 + InstrumentMetadata + ES / YM 入产） |
| B | Phase 5 Confluence Engine v0（5 维评分骨架 + setup deciding layer） |
| C | Phase 7 LLM Bias v1（Weekly / Session / Intraday + 80% 硬闸 backtest harness） |
| D | Phase 10 Risk Manager v1（sizing / 止损 / cooldown / dead-man switch / multi-setup policy） |
| E | Live broker connection（Tradovate adapter，ADR-001 Stage C） |
| F | Recorded-live capture adapter（capture → versioned local replay） |
| G | DOL Provider hardening + Phase 5 Confluence 派生原子最小集 |
| H | Decision #26 Pine→Python detector redo 收口 |

依赖偏序（不是优先级）：`G → B`、`D → E`、`F → E`、`A → ES/YM live`；其余两两不冲突。

## 3. Open loop / 等 User 决议项

1. **M1 acceptance 拍板**：宣布 M1 done（A）、先收 §6 Open Loops 后宣布 done（B）、还是 not yet（C）。本 charter 假设 A 或 B；C 时本 charter 作废重写。
2. **M2 scope 选定**：从 Candidate A–H 选 1-2 个作为 M2 第一波 scope。
3. **Live no-go 是否开口子**：Candidate-E / Candidate-C 涉及 live broker / live LLM；M1 默认 no-go 是否在 M2 显式开。
4. **CCR-0004 决议**：选 Candidate-A 时联合裁决；不选 A 则保持 `Proposed`，明确暂不进入 implementation。
5. **M1 Open Loop 收口归属**：runbook 重述顺序、work_orders.md closure index、DOL provider hardening、Bloomberg console UI projector、`pda_engine` legacy 命名收口 等；归 M1 chore 还是 M2 子项。
6. **M2 governance**：INN-121+ 创建方（建议 Main Session Claude）；agent roster 是否需要扩（live / LLM 专职）。
7. **本 charter 是否进入 `docs/m2/`**：即使 M2 scope 未拍板。

## 4. 不变量

- Lead 在 `INN-120` 内**不替 User 宣布 M1 done，不预设 M2 主推方向**；不修改任何 source code、acceptance test、unit test、fixture、contract、CCR、ADR、SOUL.md / Project_Memory_and_Strategy.md / conflicts.md，未创建 INN-121+ 执行 issue，未启动其他 agent，未触发 Multica autopilot。
- M1 期间所有 live no-go（live LLM、live feed、broker、external API、token、secret、real orders、full raw CSV）继续保留；M2 是否开口子由 User 在决议时显式裁决。
- `CCR-0004` 仍 `Proposed`；本 charter 不替 Architecture Lead + User 裁决该 CCR。
- `docs/m1/work_orders.md` 已积累至 §57 INN-114；本 PR 不改动该文件，等 M1 done 后由 Main Session Claude 在末尾追加 "M1 Acceptance Closure Index"。
- `docs/m1/runbook.md` 未在本 PR 改动；环境内 `pytest-asyncio 1.3.0` 已装，本次 100 acceptance + 123 readiness 均 0 warning，与 runbook §2 中 "post-fix" 表述一致。

## 5. 验证记录

- `PYTHONPATH=src:. python -m pytest tests/acceptance/ -v` → `100 passed in 29.64s`，2026-05-05 22:13 CST
- `PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q` → `123 passed in 31.16s`，2026-05-05 22:14 CST
- 环境：Python 3.13.12 (Anaconda), pytest 9.0.2, pytest-asyncio 1.3.0
- Branch tip：`5424d11`（与 `origin/main` 一致），functional baseline `955bec5`

## 6. 下一步

- Lead 提交本 PR `m1-acceptance-and-m2-charter-draft`，Reviewer Main Session Claude。
- 在 Multica issue `INN-120` 写完整 evidence summary + charter highlight + 等 User 决议 checklist 评论，并切到 `in_review`。
- Main Session Claude review 通过后由 User 决议 M1 done 形态（A / B / C）+ M2 scope；Lead 不在 review 期间继续编辑 M1 declaration 或 M2 charter，除非 review 反馈要求修订。
- Lead 不在本任务中创建 INN-121+ 执行 issue；M2 work order 起草留给后续单独 Lead issue。

Activity Attribution:

- Activity Actor: `ict-architecture-lead`
- Approved By: User (pending)
- Dispatched by: Main Session Claude
