# M1 Twenty-Second-Batch Planning Handoff

Date: 2026-05-05
Current time confirmed: 2026-05-05 21:16:58 CST / `2026-05-05T21:16:58+08:00`

Activity Actor: `ict-architecture-lead`
Approved By: User
Dispatched by: `Main Session Claude`

## Current Main

- Baseline before this planning handoff: `5424d11 Switch M1 agent runtime from Codex to Claude (#56)`.
- Twenty-first-batch governance / Flow / QA closure commits sit at `feef83a` / `fe7d8f7` / `955bec5`.
- Planning branch: `m1-inn-119-twenty-second-batch-planning`.

## Why This Handoff Exists

`INN-119` 是治理 / planning issue，不是实施授权。它收口第二十一批 + Codex→Claude runtime 接管，并起草第二十二批候选 work orders。本 handoff 把 planning 结论与 open loop 一次性交给 `Main Session Claude` 与 User 做激活裁决。

## Twenty-First Batch + Runtime Swap Closure (Recap)

| Issue | Status | Owner | Closure |
| --- | --- | --- | --- |
| `INN-114` | `done` | `ict-architecture-lead` | merged at `feef83a Plan quasi-realtime closed-bar entry route` |
| `INN-115` | `done` | `ict-trading-flow` | merged at `fe7d8f7 Bridge closed-bar feeds into pseudo-live runner` |
| `INN-116` | `done` | `ict-qa-replay` | read-only inventory accepted; no repo commit |
| `INN-117` | `done` | `ict-qa-replay` (Multica usage-limit) → `Main Session Codex` fallback | merged at `955bec5 Close twenty-first-batch closed-bar entry QA` |
| `INN-118` | `done` | `ict-architecture-lead` | runtime swap smoke (read-only, 1m22s, 11 tools) |
| Runtime swap | done | `Main Session Claude`（`Approved By: User`） | PR #56 merged at `5424d11 Switch M1 agent runtime from Codex to Claude` |

新能力：source-agnostic closed-bar entry bridge：

```text
iterator / async Candle feed
  -> ClosedBarSourceStep
  -> M1ClosedBarInput
  -> M1BarDrivenRunner.run_pseudo_live() / run_pseudo_live_async()
  -> existing detector snapshot / structured plan / setup / risk / order / paper-sim / position / review path
```

Readiness baseline 命令（`docs/m1/runbook.md` §2，未变）：

```bash
PYTHONPATH=src:. python -m pytest tests/unit/data_pipeline/test_local_historical_bar_stream.py tests/unit/replay/test_bar_driven_runner.py tests/unit/replay/test_entry_setup_smoke.py tests/unit/market_structure/test_detector_stack.py tests/unit/market_state/test_detector_backed_hydration.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py tests/acceptance/test_m1_entry_setup_smoke_gate.py tests/acceptance/test_m1_real_historical_setup_validation_gate.py -q
```

最近一次跑通：`123 passed in 37.14s`（2026-05-05 09:29 CST，post `pytest-asyncio 1.3.0` install），无 `asyncio_mode` 未知配置警告。

接管事实：5 个 M1 Agent（`ict-architecture-lead` / `ict-market-structure` / `ict-trading-flow` / `ict-qa-replay` / `ict-planning`）的 `runtime_id` 由 Codex (`ec63e8a3-...`) 切到 Claude (`b162d63e-...`)。Agent 实例 ID、`instructions`、`description`、`max_concurrent_tasks=1` 全部未改动。

## Open Loops Carried Into Twenty-Second Batch

1. **`docs/m1/multica_workspace.md` §4 Agents 表**缺 `ict-planning` 行（runtime swap session break Known Limitations 已登记，留作后续 chore 同步）。
2. **`docs/m1/agent_collaboration_model.md` §2.4 / §3** 仍以 `Main Session Codex` 为唯一主会话 actor、§3 表只列 3 个执行 Agent。
3. **`docs/m1/architecture_lead_memory.md`** §1 / §7 仍写 Codex 主会话与 Codex runtime；记忆包整体 frozen 在 `INN-93` (sixteenth batch) 之前，未补 `INN-100` ~ `INN-118` closure。
4. **`CCR-0004`** 仍 `Proposed`。决议 ready shape 由 `INN-102` 起草完毕（`docs/m1/contract_change_requests.md` §7），但 User 业务裁决与 `Main Session` 集成确认未完成。
5. **多品种 raw M1 数据缺口**：`/mnt/c/Users/Patrick/Downloads/` 仅存在 `NQ` / `ES` / `YM` 1m raw CSV；MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL 未提供。CCR-0004 落地前不允许默认 mini / micro 等价。
6. **Recorded-live / realtime adapter contract** 未设计；第二十一批 closed-bar bridge 已为 future capture 准备好接入边界，但 contract-facing 描述空白。

## Twenty-Second-Batch Candidate Work Orders

5 个候选，覆盖治理 / flow / QA 三个写域。完整 §7 issue 模板字段、Intended Owner / Suggested Branch / Predicted Write Scope / Forbidden Scope / Open CCR Dependency 已写入 `docs/m1/work_orders.md` §58.4。

| 候选 | Title | Intended Owner | 主要写域 | Open CCR Dep |
| --- | --- | --- | --- | --- |
| `INN-120` | `[M1][CCR][CONTRACT] CCR-0004 决议与 InstrumentMetadata / SessionCalendar 最小 contract 落地` | `ict-architecture-lead` | 治理 (contracts / CCR / ADR / work_orders) | 本身即 CCR-0004 决议 |
| `INN-121` | `[M1][CONTRACT] Recorded-Live Adapter Acceptance Gate Contract 设计` | `ict-architecture-lead` | 治理 (contracts / acceptance_scenarios / 可能 CCR-0005) | 不依赖；可能 spawn CCR-0005 |
| `INN-122` | `[M1][QA] NQ/ES/YM closed-bar pseudo-live setup→review 真实证据覆盖固化` | `ict-qa-replay` | QA (tests / runbook / acceptance_scenarios / 可能 fixtures) | 不依赖 |
| `INN-123` | `[M1][LEAD] 治理文档 Claude-era 同步 chore` | `ict-architecture-lead` | 治理 (multica_workspace / agent_collaboration_model / architecture_lead_memory) | 不依赖 |
| `INN-124` | `[M1][PLANNING] Plan provider DOL resolution hardening` | `ict-planning` | flow / planning (`src/ict_trader/planning/` + tests) | 不依赖；contract 不足必须先提 CCR |

### Evaluation Matrix

| 候选 | 价值 | 风险 | 工时（人天） | 依赖 | 推荐顺序 |
| --- | --- | --- | --- | --- | --- |
| `INN-120` | 解锁多品种 detector 默认 + Risk / Order sizing 的 `point_value` + Structure 的 `tick_size` 默认 | 决议需 User 裁决；scope 易爆；ADR 与 contracts 同步成本 | 1.5 ~ 2 | 自包含 | **1** |
| `INN-122` | 锁定 ES / YM `pseudo_live` setup→review final boundary；regression 加固 | 可能暴露 contract 不足；新 sanitized fixture 边界小心 | 1.5 ~ 2 | 不依赖 | 2 |
| `INN-123` | 移除 codex-era 引用；新会话事实一致 | 多文件改动，文档冲突 | 0.5 ~ 1 | 不依赖 | 3 |
| `INN-121` | future capture / realtime adapter 进入 M1 的 contract-facing 边界 | 可能 spawn CCR-0005；过早做会与 CCR-0004 反复对齐 | 1.5 | 建议在 INN-120 后做 | 4 |
| `INN-124` | 减少 `[plan]` / `[setup]` fail-closed 噪音；多 entity types 准备好 | 易扩成 contract 变更（必须 CCR）；需新 fixture | 2 ~ 3 | INN-120 落地后语义更清晰 | 5 |

## Recommended Lead Direction

**Lead 推 `INN-120`（CCR-0004 决议 + InstrumentMetadata / SessionCalendar / GapClassification / RolloverBoundary 最小 contract 落地）作为第二十二批主推方向。**

理由（援引 SOUL 使命 / Patrick-locked 决策 / 当前 baseline 缺口）：

1. **SOUL 唯一判断准则**："做完这件事，量化系统的入场 / 出场 / 风控判定，是否变得更机械、更可复现、更接近实盘？" — CCR-0004 落地直接解锁 NQ / MNQ / ES / MES / YM / MYM / GC / MGC / SI / SIL / CL / MCL 多品种 detector 默认与 Risk / Order sizing 的 `point_value`，是从单品种 sanitized slice 走向 portfolio-level live trading 的最大门槛。
2. **SOUL §⓪ 工程能力**："唯一出口链路 `tv_symbol → tv_ohlcv → 算法判定 → tv_place_order`" 要求 instrument metadata 把 symbol 解析成 `tick_size` / `point_value`，否则 `risk_engine` 不能算 `position_size`、`order_engine` 不能生成 `OrderIntent.quantity`。
3. **Patrick-locked Decision #21**（FVG 识别 = 纯几何 + session-break，不依赖形态 / displacement / killzone / HTF / 位置）：当前 Structure layer 在多品种默认下只能 `observed OHLC price increments` 推断 `tick_size`，把价位作为业务特征猜测，与 #21 锁定 detector 行为相悖。CCR-0004 把识别完全解耦于 dataset 价位形态。
4. **当前 baseline 缺口**：`INN-116` 已盘点 MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL raw M1 文件缺失；但即使数据补齐，Structure / Planning / Risk 仍被 CCR-0004 卡住。继续 defer 等于让 multi-symbol 工作永远 push 不动。
5. **Decision #26 / #27 / ADR-005 / ADR-007 锁**：Pine→Python 翻译路径与 Taxonomy v2.1 都默认 detector 输出客观、与价位无关；CCR-0004 是把这条原则在 contract 层显式化的工程动作。

`INN-122`（NQ/ES/YM pseudo-live coverage）与 `INN-123`（governance chore）建议与 `INN-120` 并行（写域 disjoint，且不依赖 CCR-0004 决议结果）。`INN-121` / `INN-124` 留给第二轮，避免 `contracts.md` 同步冲突与 `InstrumentMetadata` 字段未定型时的反复改写。

## Activation Sequence

`Main Session Claude` review + User 裁决后建议顺序：

1. `INN-120`（CCR-0004 决议）。
2. `INN-122`（QA pseudo-live coverage）— 与 1 并行。
3. `INN-123`（governance chore）— 与 1 / 2 并行。
4. `INN-121`（recorded-live adapter contract）— 在 1 决议后启动。
5. `INN-124`（plan provider DOL hardening）— 在 1 决议后启动。

`INN-119` 不创建任何执行 issue。每个候选的实际 issue ID、branch、write scope、forbidden scope 与 activation guard 由 `Main Session Claude` 在 User 裁决后单独建立。

## Boundaries

- 本 handoff 与 PR `m1-inn-119-twenty-second-batch-planning` 不动 detector / setup / risk / order / execution / position / review 业务代码。
- 不动 `docs/m1/contracts.md` / `docs/m1/contract_change_requests.md`；CCR-0004 决议留给 `INN-120`。
- 不动 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / 任何 ADR。
- 不接 broker / live feed / TradingView realtime / MCP realtime / Databento / external API / token / secret / 真实订单。
- M1 主链路、bounded context 边界、CCR-0000 ~ CCR-0003 (Accepted) / CCR-0004 (Proposed) 状态均未变。

## Known Limitations

1. `docs/m1/architecture_lead_memory.md` 仍是 codex-era frozen pack（停在 `INN-93`）；记忆包同步留给候选 `INN-123`。
2. `docs/m1/multica_workspace.md` §4 / `docs/m1/agent_collaboration_model.md` §2.4 / §3 同步同样留给候选 `INN-123`。
3. CCR-0004 ready shape 已存在于 `docs/m1/contract_change_requests.md` §7，但本 handoff 不预先 accept；决议留给 `INN-120` + User 裁决。

## Next Recommended Step

1. `Main Session Claude` review PR `m1-inn-119-twenty-second-batch-planning`；reviewer 关注 candidate 完整性、写域 disjoint 性、Open CCR Dependency 准确性、推荐顺序合理性。
2. User 业务裁决：选 `INN-120` 优先 / 调整推荐顺序 / 调整候选范围。
3. `Main Session Claude` 在 User 裁决后单独创建执行 issue（INN-120 等），执行 activation guard，再切 `todo` / `in_progress`。
4. 候选实际启动前再次跑 readiness baseline 命令复核 `123 passed`。

## Cross-session handoff rules

仍按 `HANDOFF.md` 永久铁律执行：commit before pause / 4h boundary、in-flight state mirror 到 HANDOFF.md "Open loop items"、pause 时 HANDOFF.md "Current state" 顶必含"下一步:<具体动作>"。本次 planning 期间无中断 / 无 4h 边界跨越，仍记录留痕。
