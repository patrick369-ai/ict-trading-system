# M2 INN-121 — Post-Fill Bar-Step SL/TP Monitor Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Dispatched by: `Main Session Claude`
- Project: M2 (`b43e74d9-1cee-40f0-b499-2ea983622ecd`)
- Issue: `INN-121` (`8d6e10f2-fe6f-42b7-a5d2-56b4f57bd996`)
- Branch: `m2-inn-121-post-fill-bar-step-monitor-spec`
- Baseline: `73a501c` (`Fix RiskDecision sizing — multiply by point_value, floor to int contracts (#59)`)
- Current task time confirmed: `2026-05-05 23:25:39 CST` / `2026-05-05T23:25:39+08:00`
- 范围:**只做 contract spec patch + 执行 issue draft**，不写任何 src/ tests/ 业务代码。

## 0. Self-Question 回答（来自 Patrick 2026-05-05 reinforcement）

**Q1：当前实现是否满足 Unicorn + OTE 的完整链路？**

不满足。Entry 端从 `MarketStructureEvent → MarketStateSnapshot → TradingPlan → SetupDecision → TradeCandidate → RiskDecision → OrderIntent → ExecutionReport(filled) → PositionState(open)` 完整跑通；但 **post-fill** 阶段在 contract 主链路上**完全缺位**：

- `DeterministicPaperSimExecutor.execute()` 单次调用只做 entry：candle window 内有 entry touch → `FILLED`；否则 → `EXPIRED`。**没有任何 SL / TP / trailing / EOD 评估**（`src/ict_trader/execution_engine/paper_sim.py:60-96`）。
- `M1BarDrivenRunner.process_candle()` 每根 bar 重新跑 setup/risk/order/executor 全链路，但**不持有跨 bar 的 open position**；持仓建好之后，下一根 bar 不会被 monitor 看见（`src/ict_trader/replay/runner.py:387-409`）。
- `tests/acceptance/test_m1_paper_sim_execution_gate.py:171-176`：测试用 `mark_position_closed(opened, closed_at=..., realized_pnl=Decimal("0"))` 手工 fabricate close。这就是 issue 描述的"fixture-driven outcome"。
- `setup_engine/engine.py::SetupStateEngine` 实现了完整的 bar-step SL/TP（`_step_filled` 行 209–261；EOD 在 `step` 行 89–113），但它产出的是 `SetupTransitionEvent` / `SimulatedTrade`，**不是** `ExecutionReport`，未接进 contract 主链路。它是 legacy / parallel 引擎，与 paper-sim path 双轨并存。

**Q2：只做这两个 setup（Unicorn / OTE），作为量化系统是否已完整？**

不算。"机械、可复现、二值化、纪律预置"是 SOUL 的入门门槛——出场判定如果由 fixture 给，就只满足"入场可机械"，不满足"出场可机械"。补完 §6.5.2 / §7.1.1 之后，Unicorn / OTE 单笔 paper trade 才能在 contract 路径上从入场跑到出场再跑到 review。后续扩 setup 模型、扩 instrument、扩 HTF context、未来接 broker，都建立在"post-fill 已可机械执行"这块基础砖之上。本 spec 不补它，任何 setup 数都没意义。

**Q3：本 spec 落地后，是否让"入场 / 出场 / 风控判定更机械、更可复现、更接近实盘"？**

是。

- 现状：出场是测试 fixture 一次性给的 outcome（`mark_position_closed(... realized_pnl=0)`），生产路径裸奔。
- 落地后：每根 closed bar 触发 `PostFillBarStepMonitor.evaluate(bar, open_positions)`，产出带 `intent_phase="exit"`、`exit_reason ∈ {sl_hit, tp1_hit, tp2_hit, trailing_sl, eod_force_close}`、`triggered_by=EntityRef(kind="candle", ...)` 的 `ExecutionReport`，并由 `apply_execution_report_to_position_state` 驱动 `PositionState` `open / partial → closed`。
- 同 bar 多触发优先级 spec 锁定（SL > TP1 > TP2 > Trailing > EOD），同 bar SL+TP 同时被 high/low 包络命中时 conservative pessimistic（先 SL）—— 与 `setup_engine/engine.py` 现行行为对齐，避免双轨分叉。
- fail-closed 边界明确：`bar.is_closed=False` / 缺 high/low / SL 缺失 / target_prices 空 / symbol mismatch / 累积超额平仓 / trailing 未走 CCR → raise，不允许静默通过。
- 不接 live tick / 实时 / broker；source 严格限 `paper_sim` 或 `replay`，broker post-fill projection 留 future CCR。未来真接 broker 时 `intent_phase` / `exit_reason` / `triggered_by` 三字段语义不变，只把 `source` 切到 `broker` 即可，不会破坏现有 contract。

## 1. Step 1 — 现状调研

文件 / 行号引用以本 PR baseline `73a501c` 为准。

### 1.1 SetupStateEngine（legacy / parallel，非 contract path）

`src/ict_trader/setup_engine/engine.py`：

- `step(bar)` 行 82–123：advance 所有 active setups by one bar。EOD 优先；其后 per-setup `_step_one`。
- `_step_filled(active, bar)` 行 209–261：post-fill bar-step 检查
  - 行 213–225：SL hit（priority over TP same bar）→ FILLED → CLOSED, `TransitionReason.SL_HIT`
  - 行 227–244：TP1 hit (50% partial) → FILLED → FILLED, `TransitionReason.TP1_PARTIAL`
  - 行 246–258：TP2 hit → FILLED → CLOSED, `TransitionReason.TP2_HIT`
- 谓词 `_bar_hits_sl` / `_bar_hits_tp` 行 275–283：用 `bar.high`/`bar.low` 而非 `bar.close`。本 spec §6.5.2.6 沿用这一约束。

**发现**：`SetupStateEngine` 已经实现了"closed-bar SL/TP 机械识别"，但产出 `SetupTransitionEvent` / `SimulatedTrade`，没有任何接口接到 `ExecutionReport`、`PositionState` 或 `M1BarDrivenRunner`。`INN-EXEC-A` 不应直接 reuse 该引擎，但应保证语义不分叉（同 bar SL/TP 同时命中 → SL 先；TP1 partial 优先级；EOD ADR-009 边界 NY 15:55 ET）。

### 1.2 DeterministicPaperSimExecutor（entry-only，contract path）

`src/ict_trader/execution_engine/paper_sim.py`：

- `execute()` 行 33–96：单次调用，只看 entry
  - 先做 risk / order rejection 检查（行 50–58）
  - `_first_entry_touch` 行 174–189：在 candles 序列里找第一根 `low <= entry_price <= high` 的 candle，找到 → 用其 `ts_utc` 作 `filled_at`，`avg_fill_price = entry_price`；没找到 → `status=EXPIRED`。
- 没有任何 SL / TP / trailing / EOD 逻辑。
- 调用方 `runner.process_candle` 每根 bar 都把"history + current bar"作为 candles 全部传进来（runner 行 387–393）。runner 不持有跨 bar 的 open position；`paper_executor.execute` 每次调用都是新 entry attempt。

**发现**：当前 `DeterministicPaperSimExecutor` 的契约就是"entry phase 单次回报"，**没有**在合同上承诺 post-fill。新加的 `PostFillBarStepMonitor` 与 executor 是两个互补抽象，不要把 executor 改成 stateful。

### 1.3 trade_manager/lifecycle.py（PositionState transitions）

`src/ict_trader/trade_manager/lifecycle.py`：

- `apply_execution_report_to_position_state` 行 205–280：处理 ExecutionReport.status `accepted` / `filled` / `partially_filled` / `cancelled` / `rejected` / `expired`。**没有 exit semantics**，每个 status 都按"entry 阶段"语义处理（`filled` → 从 PLANNED/SUBMITTED 转 OPEN）。
- `mark_position_closed` 行 110–129：直接把 `OPEN` / `PARTIAL` 转 `CLOSED`，写 `closed_at` / `realized_pnl`。它**不验证**是否有对应 exit `ExecutionReport`，谁调用谁就能关。

**发现**：`INN-EXEC-A` 必须扩 `apply_execution_report_to_position_state`：当入站 `ExecutionReport.intent_phase="exit"` 时，按 `exit_reason` 与 `filled_quantity` 累加规则做 `OPEN → PARTIAL`（TP1）或 `OPEN/PARTIAL → CLOSED`（SL/TP2/Trailing/EOD），并写入 `realized_pnl`、`closed_at`。`mark_position_closed` 保留作为低层 helper，但 paper-sim 主路径必须走新分支。

### 1.4 M1BarDrivenRunner（runner 不持有 open positions）

`src/ict_trader/replay/runner.py`：

- `process_candle` 行 249–490：每根 bar 跑 snapshot → plan → flow → executor → position → review。
- 行 387–409：`paper_executor.execute(order_intent, risk_decision, candles=closed_candles, reported_at=snapshot.as_of)` —— 注意 candles 是 history+current 全集，但 executor 自己只判 entry。
- `M1BarDrivenCandleResult` 行 113–132：每根 bar 输出一个 envelope，**没有**任何持仓状态聚合字段（`active_positions` / `open_position_views` 都没有）。
- 行 153：`@dataclass(frozen=True)`：runner 本身 stateless 的；持仓状态需要一个新的"runner state"或外部 caller 状态来跨 bar 持有。

**发现**：`INN-EXEC-A` 需要在 runner（或一个 thin orchestration wrapper）里加 cross-bar state：上一根 bar 跑完产生的 OPEN/PARTIAL `PositionState` + 关联 `OrderIntent` / `RiskDecision` 必须在下一根 bar 进入 monitor。runner 本体可能需要从 `frozen=True` dataclass 调整到持有 state 的形态，或者在 `M1BarDrivenRunner.run_pseudo_live` / `run` 内引入一个 `_OpenPositionsState` 对象。具体方案由 `INN-EXEC-A` 确定。

### 1.5 acceptance test 现状

`tests/acceptance/test_m1_paper_sim_execution_gate.py`：

- 行 156–161：调用 `executor.execute()` 一次。
- 行 162–169：得到 `FILLED` ExecutionReport，`build_position_state_from_execution_report` → OPEN。
- **行 171–176：`mark_position_closed(opened, closed_at=snapshot.as_of + 5min, realized_pnl=0)` —— 手工 fabricate close**。
- 行 178–197：build review skeleton，断言 `report.ref` 仍在 `position.lifecycle_events`。

**发现**：当前 paper-sim gate 不验证"出场是否被某根 closed bar 真正触发"。`INN-EXEC-B` 要新增 acceptance：用 fixture 构造"entry 后第 N 根 bar 触 SL"或"entry 后第 N 根 bar 触 TP1, 第 M 根 bar 触 TP2"等场景，断言每个 exit `ExecutionReport` 的 `exit_reason` / `triggered_by` / `filled_quantity` / 转移后的 `PositionState.status` / `realized_pnl` 都符合 §6.5.2 / §7.1.1。

### 1.6 OrderIntent / Setup 字段对齐

- `OrderIntent.stop_price: Decimal` 与 `OrderIntent.target_prices: list[Decimal]` 已存在（`src/ict_trader/order_engine/models.py:45-46`）；spec §6.5.2 直接复用，不需新字段。
- `Setup.sl_price` / `tp1_price` / `tp2_price`（`src/ict_trader/entry_engine/models.py:122-124`）：内部 entry-engine 用，monitor 不应直接读它们（不跨 context）。monitor 必须从 `OrderIntent.stop_price` / `target_prices[0]` / `target_prices[1]` 读取。
- 没有 `OrderIntent.expires_at` 字段；§6.5.2.5 表中"`expires_at` 已早于 bar.ts_utc"是 future-proofing 描述，当前 monitor 只需对 trailing 做强制 disabled。

## 2. Step 2 — Spec Patch 摘要

`docs/m1/contracts.md` 新增两个小节：

### §6.5.2 Post-Fill Bar-Step Monitoring

- §6.5.2.1：Range / Non-Goals。Out-of-range 明列：real-time tick、live broker / TV paper / Tradovate / external API、新 setup model、修改 detector / snapshot / plan / setup_engine / risk / order 语义。
- §6.5.2.2：`ExecutionReport` 增 3 个 fields：`intent_phase ∈ {"entry","exit"}`（默认 `"entry"`）、`exit_reason: ExecutionExitReason | None`、`triggered_by: EntityRef | None`。`ExecutionExitReason` 为封闭枚举 `{sl_hit, tp1_hit, tp2_hit, trailing_sl, eod_force_close}`。historical reports 默认 `entry_phase="entry"` 自动兼容。Validation rules 列全（entry phase 禁有 reason/triggered_by；exit phase 必有；exit phase status 限 `{filled, partially_filled}`；exit `filled_quantity` 是本次扣减量；source 限 `paper_sim` / `replay`）。
- §6.5.2.3：`PostFillBarStepMonitor` 接口。`evaluate(bar, open_positions) -> list[ExecutionReport]`。Stateless monitor，caller 暴露 `OpenPositionView`（含"该仓 TP1 是否 partial"等已知事实）。Inputs invariants 全列。
- §6.5.2.4：Trigger priority `SL > TP1 > TP2 > Trailing update > EOD`。Same-bar SL+TP 同时命中 → conservative pessimistic（先 SL）。同一仓最多一份 full close + 零或一份 TP1 partial。Cross-position 顺序按 `OrderIntent.id` UUID 升序。
- §6.5.2.5：Fail-closed 表（9 项），所有都 raise，不得 try/except 静默忽略。
- §6.5.2.6：Boundaries：monitor 不读 detector 私有 / snapshot / plan；不创建 OrderIntent / candidate / setup decision / risk decision；不 call LLM / broker / external API。SL / TP 包络判定用 high/low（不用 close）；exit `avg_fill_price` 用触发价（`stop_price` / `target_prices[i]`），EOD 例外用 `bar.close`。

### §7.1.1 Post-Fill Position Transitions

- 触发表：`tp1_hit` 驱动 `open → partial`；`sl_hit / tp2_hit / trailing_sl / eod_force_close` 驱动 `open / partial → closed`。
- 不变量：
  - `OPEN/PARTIAL → CLOSED` 必须由 exit `ExecutionReport` 驱动；`mark_position_closed()` 直接调用仅允许在 entry-only 历史 fixture 与 INN-EXEC-B 对照组中存在，不得在 paper-sim runner 主路径出现。
  - exit `filled_quantity` 累计必须等于 entry filled total，mismatch fail-closed。
  - `realized_pnl` deterministic 公式（partial.qty * (exit_price - avg_entry_price) * direction_sign * point_value 之和），EOD 例外用 `bar.close`。
  - `closed_at = exit ExecutionReport.filled_at`（即 `bar.ts_utc + timeframe.seconds()`）。
  - `lifecycle_events` 追加保留 `reported_at` 升序，同 bar 多 exit 按 §6.5.2.4 优先级追加。
- `TradeReview.execution_notes` 在 paper-sim post-fill 闭环中必须列每个 exit `ExecutionReport.id` + `exit_reason`。

### CCR 判断

本 issue 直接落 spec patch（issue 描述允许）；不需要单独走 CCR。如果 `INN-EXEC-A` 实施时发现需要：

- 把 trailing 从"M2 默认 disabled"切到 "trailing_policy 字段进 OrderIntent.metadata"，**必须**先提 CCR。
- 把 broker post-fill projection 加到 §6.5.2.2 source 允许列表，**必须**先提 CCR。
- 修改 `PositionState` 字段 / 状态枚举，**必须**先提 CCR。
- 修改 `ExecutionReport.status` 枚举（不是新加可选字段），**必须**先提 CCR。

## 3. Step 3 — 执行 Issue Draft（不创建，由 Main Session Claude 创建）

下列两条 issue 由 Main Session Claude 在本 PR review / merge 后创建并 activate；`ict-architecture-lead` 不创建、不 dispatch、不切状态。

---

### 3.1 INN-EXEC-A draft

```
Title: [M2][FLOW] Post-fill bar-step SL/TP monitor 实施
Project: M2 (b43e74d9-1cee-40f0-b499-2ea983622ecd)
Owner: ict-trading-flow
Branch: m2-inn-exec-a-post-fill-bar-step-monitor
Baseline: 本 PR (m2-inn-121) merge 后的 main HEAD

## 目标

按 docs/m1/contracts.md §6.5.2 与 §7.1.1 spec，实施 PostFillBarStepMonitor、扩展 ExecutionReport / lifecycle、把 monitor 接进 M1BarDrivenRunner（或 runner 上的 thin orchestration wrapper）。让 paper-sim 路径单笔 Unicorn / OTE trade 真正在 contract 路径上从入场走到出场。

## 输入（必读，不允许跳）

1. docs/m1/contracts.md §6.5 / §6.5.1 / §6.5.2（NEW）/ §7.1 / §7.1.1（NEW）/ §2.7
2. docs/m1/architecture_lead_memory.md（边界）
3. instructions/SOUL.md §⓪ 工程能力（实盘是裁判）+ §⓪ 机械化信号识别（二值化 / 可复现）
4. src/ict_trader/execution_engine/paper_sim.py（entry executor 现状，不要改 entry 语义）
5. src/ict_trader/execution_engine/models.py（ExecutionReport schema 当前位置）
6. src/ict_trader/trade_manager/lifecycle.py（apply_execution_report_to_position_state 现状）
7. src/ict_trader/replay/runner.py（M1BarDrivenRunner 与 _PseudoLiveRunState 现状）
8. src/ict_trader/setup_engine/engine.py（语义对照参考；不直接 reuse）
9. src/ict_trader/order_engine/models.py（OrderIntent.stop_price / target_prices）

## 任务

1. 扩 ExecutionReport：
   - 新加 fields `intent_phase`、`exit_reason`、`triggered_by`，按 §6.5.2.2 写 validators。
   - 默认值保证历史 entry-only 报告自动兼容 (`intent_phase="entry"`)。
   - 不修改 `status` 枚举值集合；不新增 `OrderIntent` 字段；不改 PositionState 字段。
2. 实现 PostFillBarStepMonitor（execution_engine 内新文件，建议 `post_fill_monitor.py`）：
   - stateless `evaluate(bar, open_positions) -> list[ExecutionReport]`。
   - 优先级 SL > TP1 > TP2 > Trailing(disabled) > EOD；同 bar SL+TP 同时命中 → 先 SL。
   - 所有 fail-closed case 必须 raise；不允许 try/except 把 invariant 违反吞掉。
   - 触发价用 stop_price / target_prices[i]；EOD 用 bar.close。
3. 扩 trade_manager.lifecycle.apply_execution_report_to_position_state：
   - 当 ExecutionReport.intent_phase="exit"：按 exit_reason 走 OPEN→PARTIAL（tp1_hit）或 OPEN/PARTIAL→CLOSED（其余）。
   - 累加 realized_pnl，按 §7.1.1 公式。
   - 校验累计 exit filled_quantity 不超 entry filled total，超额 fail-closed。
   - 校验 closed_at == exit.filled_at。
4. 把 monitor 接进 M1BarDrivenRunner：
   - runner（或 thin wrapper）持有 cross-bar 的 OPEN/PARTIAL position views。
   - 每根 closed bar：先跑现有 entry 链路（snapshot→plan→flow→entry executor→build position）；entry 闭环结束后，把 currently OPEN/PARTIAL 仓位（含本 bar 新开仓）喂给 monitor。
   - 把 monitor 产出的 exit ExecutionReports 用 apply_execution_report_to_position_state 应用到对应 PositionState。
   - 每根 bar 的 M1BarDrivenCandleResult 必须能列出本 bar 产生的所有 ExecutionReport（entry + exits）与对应 PositionState 终态。
5. 不动 detector / setup_engine pre-fill 逻辑 / planning / risk / order_engine。

## 负责范围（write scope）

- `src/ict_trader/execution_engine/`（新加 post_fill_monitor.py；扩 ExecutionReport schema）
- `src/ict_trader/trade_manager/lifecycle.py`（扩 exit phase 处理）
- `src/ict_trader/replay/runner.py` 或新 `src/ict_trader/replay/post_fill_orchestration.py`（cross-bar 持仓 state）
- `tests/unit/`（覆盖 monitor 触发优先级、fail-closed、lifecycle 转移、deterministic exit ExecutionReport）

## 不负责范围（forbidden）

- 不改 detector / structure_engine / market_state / planning / setup_engine / risk_engine / order_engine 语义。
- 不改 contracts.md（除非走 CCR）。
- 不接 live broker / TV paper / Tradovate / external API / token / secret / 真实订单。
- 不读 detector 私有结构、不读 snapshot 内部 state、不调 LLM。
- 不写 acceptance / regression / runbook（归 INN-EXEC-B）。
- 不创建新 setup model；不扩 PDA / atom；不引入 trailing_policy 字段（disabled by default，启用走 CCR）。
- 不动 mark_position_closed 直接调用的 entry-only 历史 fixture，但 paper-sim runner 主路径必须改走 exit ExecutionReport。

## 交付物

- src 修改 + 单元测试（含 monitor 触发矩阵 + lifecycle 扩展 + runner cross-bar state）
- PR 描述列出：触发优先级测试、conservative pessimistic 同 bar SL+TP 测试、超额平仓 fail-closed 测试、EOD force-close 测试、TP1 之后再 TP2 / SL 的 happy path 测试。
- 不动 acceptance / runbook（QA 由 INN-EXEC-B 收口）。

## 验收标准

- 新加 ExecutionReport fields 通过 contracts.md §6.5.2.2 validators。
- monitor 单测覆盖 §6.5.2.4 优先级表 + §6.5.2.5 fail-closed 表所有 case。
- runner cross-bar 集成测：构造 entry 后第 N 根 bar 触 SL / 触 TP1+TP2 / EOD 各一例，断言 PositionState 终态、realized_pnl、lifecycle_events 顺序。
- mypy / 现有 unit + acceptance 全部 pass，不退化。
- 不引入新 contract 字段（除 §6.5.2.2 三个）。

## 契约变更

不允许新走 CCR；spec 已由 INN-121 落地。如发现 §6.5.2 / §7.1.1 不足以闭合实施（例如 trailing_policy 必须现在就启用），暂停并提 blocker，由 Main Session Claude 决策是否走 CCR。

## Activity Attribution

- Activity Actor: ict-trading-flow（实施时）
- Approved By: User
- Dispatched by: Main Session Claude
```

---

### 3.2 INN-EXEC-B draft

```
Title: [M2][QA] Post-fill bar-step monitor acceptance + replay regression
Project: M2 (b43e74d9-1cee-40f0-b499-2ea983622ecd)
Owner: ict-qa-replay
Branch: m2-inn-exec-b-post-fill-monitor-acceptance
Baseline: INN-EXEC-A merge 后的 main HEAD（依赖 EXEC-A 完成）

## 目标

为 §6.5.2 / §7.1.1 spec 落地的实现（INN-EXEC-A 交付）补全 acceptance / replay / runbook gate：让 paper-sim 单笔 Unicorn / OTE trade 在 closed-bar 数据上从入场走到出场，断言 exit ExecutionReport 的 reason / triggered_by / filled_quantity / 转移后的 PositionState / realized_pnl 全部对得上。runbook 写明本 batch 的 readiness 命令与 fail-closed 判读。

## 输入

1. docs/m1/contracts.md §6.5.2 / §7.1.1（spec）
2. docs/m1/runbook.md §2 / §2.1.x / §3.x（现有 readiness 与 failure localization 风格）
3. docs/m1/acceptance_scenarios.md（在哪条加 post-fill 场景）
4. tests/acceptance/test_m1_paper_sim_execution_gate.py（现有 entry-only gate；需要扩补 / 新建 sibling 文件）
5. tests/acceptance/test_m1_unicorn_lifecycle_replay_gate.py / test_m1_ote_lifecycle_replay_gate.py
6. INN-EXEC-A 的实现 PR（确认 monitor / lifecycle / runner 接口）

## 任务

1. 加 acceptance：构造 closed-bar fixtures（建议 fixture 名 `m1_unicorn_post_fill_*` / `m1_ote_post_fill_*`）覆盖：
   - SL hit happy path（entry 后第 N 根 bar 触 SL）
   - TP1 partial → TP2 full close happy path
   - TP1 partial → 后续 SL trim（confirm partial 减仓后剩余仓位仍能被 SL 关）
   - EOD force close（entry 后未触 SL/TP，到 NY 15:55 ET 强平）
   - 同 bar SL+TP 同时被 high/low 包络命中 → conservative pessimistic 先 SL
   - fail-closed：bar.is_closed=False / 缺 OrderIntent.stop_price / 累积超额平仓 → runner 报 [execution] / [position] 阶段失败
2. 扩 docs/m1/runbook.md：
   - §2 加新的 readiness command 行；
   - §2.1.x 加本 batch Go / No-Go；
   - §3.x 加 "Post-Fill Monitor Failure Localization"，列每个 exit_reason 对应的判读路径。
3. 扩 docs/m1/acceptance_scenarios.md：在 paper-sim 章节后加 post-fill scenario 描述。
4. 不修改业务语义；不改 contract；不改任何 src/ 业务代码（只能改 tests/ + fixtures/ + docs/）。

## 负责范围（write scope）

- tests/acceptance/
- tests/fixtures/
- docs/m1/runbook.md
- docs/m1/acceptance_scenarios.md

## 不负责范围（forbidden）

- 不改 src/ict_trader/ 任何业务代码
- 不改 docs/m1/contracts.md（除非走 CCR）
- 不改 detector / planning / setup_engine / risk / order / lifecycle / monitor 实现（属 INN-EXEC-A 范围）
- 不接 live broker / 真实订单 / external API / token / secret
- 不为通过测试改 production semantics（即使 monitor 实现有 bug，也提 blocker，由 INN-EXEC-A 修，不要在测试里 hack）

## 交付物

- 新 acceptance file（建议 `tests/acceptance/test_m1_post_fill_bar_step_monitor_gate.py`）
- 新 fixtures（确定性 closed-bar；不引入新 raw CSV）
- runbook readiness command + Go/No-Go
- acceptance_scenarios.md post-fill 场景描述
- PR 描述含 readiness baseline（X passed, 0/1 warnings）

## 验收标准

- 所有新 acceptance 通过；既有 acceptance 不退化。
- runbook readiness command 可一行 reproduce。
- fail-closed 场景必须断言失败阶段（[execution] / [position]）和 skip_reason 字符串前缀，不只断言"通过/不通过"。
- 不出现 "test passes by mocking the monitor" —— 必须真喂 closed bar、真走 §6.5.2 / §7.1.1 路径。

## 契约变更

不允许新走 CCR。如发现 spec 不足以写出确定性测试，暂停并提 blocker，由 Main Session Claude 决策。

## Activity Attribution

- Activity Actor: ict-qa-replay（实施时）
- Approved By: User
- Dispatched by: Main Session Claude
```

---

## 4. Step 4 — PR / readiness

### 4.1 改动文件

- `docs/m1/contracts.md`：§6.5.1 之后新增 §6.5.2；§7.1 之后新增 §7.1.1。无 src / tests 修改。
- `docs/session_breaks/2026-05-05-m2-inn-121-post-fill-monitor-spec-handoff.md`：本文件。

### 4.2 readiness baseline

本 PR 不改任何代码，理论上 0 退化。建议 Main Session Claude 在 review / merge 前 sanity 跑一次 runbook §2 readiness command；如时间紧也可只跑 `pytest tests/unit/trade_manager tests/acceptance/test_m1_paper_sim_execution_gate.py`，确认仍 pass。本 spec 不改语义。

### 4.3 No-Go（保持不动）

不接 live tick、real-time、TV paper broker、Tradovate、live broker、external API、token、secret、broker account、captcha、交易权限、真实订单。本 spec 不引入 trailing 启用、不引入 broker post-fill projection、不引入新 setup model、不引入新 instrument metadata。

### 4.4 提交者 / Reviewer

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Dispatched by: `Main Session Claude`
- Reviewer: `Main Session Claude`
