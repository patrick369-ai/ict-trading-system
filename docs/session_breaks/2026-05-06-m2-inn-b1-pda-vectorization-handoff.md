# M2 INN-125 PDA Vectorization + Backtest Harness Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 directive：Stream B 拆单独 issue, 委派单独 agent 进行纠偏, 不影响主链路, 独立优化)
- Dispatched by: Main Session Claude
- Issue: `INN-125 [M2][LEAD][Stream-B] PDA vectorization + backtest harness spec`
- Branch: `m2-inn-b1-pda-vectorization-spec`
- Baseline: `c156b06` `M2 tech stack v2 — PostgreSQL + pgvector + PDA numpy/pandas vectorization (#66)`
- Current task time: `2026-05-06T00:32:17+08:00` / 2026-05-06 00:32:17 CST
- Scope: spec-only（contract patch + INN-EXEC drafts）；不触 src 业务代码、不创建执行 issue、不修改 contracts.md / SOUL / Project_Memory / conflicts / ADR

Revision history:

- v0 (2026-05-06 00:32 CST)：初版 spec。`docs/m2/pda_vectorization_contract.md` §1-§10 + 4 个 INN-EXEC draft（B1a/B1b/B1c/B1d）。Self-question 三问全部回答。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1. 双模等价性怎么 enforce？streaming 与 batch 输出 100% 一致的 acceptance test 怎么设计？

**3 层 enforce**（见 spec §2.3 + §6）：

**层 1：业务规则单一来源（detector docstring）**

每个 detector 已有 Pine line 引用 + Decision 锁的 docstring（FVG line 44/49 / OB Pine swings(length) / Displacement Decision #022 close-through-anchor 等）。INN-EXEC-B1b 实施时**禁止改动业务规则文字描述**；streaming impl 与 batch impl 共享同一段 docstring，分叉即 PR review 失败。

**层 2：canonicalize + sort 比对算法**

```python
streaming_canon = sorted([_canonicalize(e) for e in streaming_out], key=primary_key)
batch_canon = sorted([_canonicalize_record(r) for r in batch_df.to_dict("records")], key=primary_key)
assert streaming_canon == batch_canon
```

`primary_key` 锁为 `(symbol, timeframe, event_type, formed_at_ns, direction, top, bottom)`，equal keys 不允许 collision；`_canonicalize` drop UUID `id`、Decimal price→float quantize(8 dp)、datetime→int64 ns、StateEnum→str、`raw` vendor metadata→drop。**严格 ==**，无 ε 容差，1 ULP 差异 = 真分叉。

**层 3：state machine 同终态强校验**

streaming state 是逐 bar evolve 后的终态；batch 必须计算 entity 在全 history 应用后的 final state（不只是 formation）。state_history 也要双模一致，序列化为 `state_history_json` 字段一比一 == 比对。任何 state 终态差异 = 真分叉，blocker；不允许"调整 ε 让 test 过"。

**fixture 要求**：每个 detector ≥ 3 fixture（bullish / bearish / neutral-or-empty），优先复用 `tests/fixtures/replay_data/` 已有 sanitized NQ / ES / YM slices；不够时新建 `tests/fixtures/numerical/<scenario>.parquet`。

**失败裁决树**：equivalence 失败时先 root-cause 是哪边对：streaming 错（业务 bug 长期没被发现） → 升级 CCR（contract-affecting）；batch 错 → 修 batch；不允许调整 ε 让 test 过。

---

### Q2. batch backend 是否会引入语义漂移（fixture 的 floating-point 精度差异 / sort 顺序 / time zone 处理）？

**会有 3 类潜在漂移源；spec 全部锁住**：

**A. Decimal → float64 精度漂移**

CME 主流 instrument tick_size ∈ [0.01, 0.25]（NQ=0.25 / ES=0.25 / CL=0.01 / 6E=0.00005）；spec §3.1 锁 8 dp quantize（`Decimal.quantize(Decimal("0.00000001"))` → `float()`）。8 dp 远低于最小 tick_size 4 个数量级，无精度损失。

emit-time 回写：`float_to_decimal(price_f64, tick_size_dec)` 用 `ROUND_HALF_EVEN`（与 Pydantic v2 默认一致），quantize 到 tick_size，避免 `0.249999...` 视觉损失。spec §3.3 锁住此桥接。

**B. ATR / rolling-mean / sum 累积浮点漂移**

streaming `_compute_atr` 用 `Decimal` 累加除法；batch 用 numpy `cumsum / period`。**最坏 1 ULP 差异**。

策略：
- ATR 仅作为 `has_displacement` quality flag 的 input（per FVG `_displacement_flag`）；boolean output 对 ε 不敏感（除非 atr × multiplier 卡在边界）
- spec §6.4 不接受任何浮点 ε 容差 → 用 fixture 设计回避边界（fixture 验证时 ATR × multiplier 与 (high-low) 差距 ≥ 1 个 tick）
- 若 fixture 卡边界：等价 test 会暴露这是真分叉的细节，blocker 反推业务定义模糊（"什么是 displacement" 实际有边界争议）→ 走 CCR

**C. Sort order 漂移**

DataFrame 默认按 row insertion order；list 按 emit order。两者不一致时假阳性 fail。spec §6.3 一律对两边 sort by `primary_key`（`formed_at_ns, family, event_type, top, bottom, direction`）。equal primary_key 不应共存，若出现说明 detector 业务上有未识别的并发事件 → 走 CCR。

**D. Timezone / ts handling 漂移**

`candles_to_arrays` (§3.1) 强校验 `ts_utc.tzinfo is not None and ts_utc.utcoffset() == timedelta(0)`，否则抛 `NumericalInputError` fail-closed。tz-naive / 非 UTC tz 在 boundary 就拒绝，不进 batch。`Candle` 模型本身是 tz-aware UTC（`data_pipeline/models.py` 已固定）。session-break 排除（FVG `_crosses_session_break`）双模都基于 ts_utc_ns diff > 2 × tf.seconds() × 1e9，无时区计算，几何上无漂移可能。

**E. NaN / nullable handling**

input NaN 在 `candles_to_arrays` 直接拒绝（spec §3.1 #5）。output nullable bool（`htf_aligned` / `in_killzone` / `has_displacement` 可能是 None）用 `pd.BooleanDtype()` extension；equivalence 比较时 `pd.NA == None` 走 canonical 转换（None → None），不会假阳性。

**F. Sort-stability for IFVG / Breaker / Sweep / EqualLevels 等依赖式 detector**

依赖图 §2.2：FVG → IFVG / BPR；OB → Breaker；Pool → Sweep + EqualLevels；StructureEvent ↔ OB backfill。任何上游 sort 漂移会传播到下游。spec §6.3 要求**每一级**都用 primary_key sort，不依赖前一级输出顺序。

**结论：漂移源全部识别 + 全部锁；equivalence test 是检测漂移的硬闸**。

---

### Q3. backtest harness 是否复用现有 `M1BarDrivenRunner` 的契约（`MarketStateSnapshot` / `TradingPlan` / `SetupDecision` / ...）还是另起一套？

**完全复用，绝不另起**。spec §5.2 锁定。

**复用项**（M1 contract 不动）：
- 数据契约：`Candle` / `MarketStructureEvent` / `EntityRef` / `EventStatus` / `MarketStateSnapshot` / `LiquidityMap` / `StructureMap`
- 计划契约：`MarketNarrative` / `TradingPlan` / `WeeklyProfile` / `DailyProfile` / `SessionState` / `MarketRegime`
- Setup → Order 链：`SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` / `TradeReview`
- 编排：`M1BarDrivenRunner`（Protocol-injected `SnapshotProvider` / `PlanProvider` / `TradingFlowRunner` — Backtest 只换 provider）
- 执行：`DeterministicPaperSimExecutor` / `PostFillBarStepMonitor` / `apply_execution_report_to_position_state` / `build_trade_review_skeleton`

**新增项**（仅 backtest 私有，不进 contract layer）：
- `BatchSnapshotProvider`：从预计算 events_df 派发到 per-bar `MarketStateSnapshot`（实现 `SnapshotProvider` Protocol）
- `BatchPlanProvider`：从 `bias_payload_provider` 派发到 per-bar `TradingPlan`（实现 `PlanProvider` Protocol）
- `RecordedBiasProvider` / `FakeBiasProvider`：deterministic LLM bias，不接 live LLM
- `BacktestRunner` / `BacktestConfig` / `BacktestReport` Pydantic models（backtest scope-private）

**为什么复用**：
1. M1BarDrivenRunner 是 frozen dataclass + Protocol injection 设计（`replay/runner.py:215-240`），完全 detector-agnostic / data-source-agnostic / strategy-agnostic。Backtest 是 "different provider, same runner" 的天然场景，没有 fork 理由。
2. M1 contract 是 13 个 detector + setup + risk + order + execution + position + review 全链路验收的事实来源。Backtest 用同 runner = 真在跑生产链路，不是模拟器。
3. Patrick 反复强调"避免 prototype → production 二次重写"。fork 一套 backtest-only contract = 必然要重写或永远不会 align。
4. backtest 和 paper 跑 / live 跑共享同一套 metrics / position lifecycle / sizing / risk gate → 跨模式可比性是 Phase 7 LLM Bias ground-truth labels 的前提。

**反向：backtest harness 的 setup link 必须复用而不是 mock**

Phase 7 LLM Daily Bias 80% 硬闸的 ground-truth labeling 依赖 backtest 跑通 → 必须复用真 setup_engine / risk_engine / order_engine / execution_engine。fake / mock 这条链路 = ground-truth 无意义。所以 backtest 不接 LLM 不接 broker，但 setup → order → execution 全是真实 M1 实现。

---

## 2. Spec 摘要

详见 `docs/m2/pda_vectorization_contract.md`。本节是高层 punch list。

### 2.1 §1 Range / Non-Goals

- **In**：13 detector batch backend；`numerical/` 模块；`backtest/` 模块；equivalence acceptance；perf acceptance；4 个 INN-EXEC draft
- **Out**：改 detector 业务语义 / 修改 streaming / 改 contracts.md / 改 SOUL / 改 ADR / 接 broker / 接 live LLM / 改 Stream A 任何写域

### 2.2 §2 Dual-Mode Architecture

- streaming `scan_closed_bars` 现状不动
- batch `scan_closed_bars_batch(arrays, **config) -> pd.DataFrame` 新增
- equivalence invariant：sort-by-primary-key 后 strict ==
- 不一步到位 batch only 的 4 个理由（live runner 增量优势 / streaming 已稳 / 双 backend 各 simple / 与 setup_engine 双轨经验一致）

### 2.3 §3 Numerical Module

- `candles_to_arrays`：Decimal→float64 8 dp quantize；datetime→int64 ns；NaN 拒绝；UTC-aware 强校验
- 共享 helpers：`rolling_max` / `rolling_min` / `compute_atr` / `find_swing_points` / `crosses_anchor` / `displacement_flag` / `quantize_to_ticks`
- emit-time bridge：`float_to_decimal(price, tick_size)` ROUND_HALF_EVEN

### 2.4 §4 Per-Detector Spec

13 detector 一段：FVG / IFVG / BPR / OrderBlock / BreakerBlock / OTEZone / StructureEvent (MSS+BOS) / LiquiditySweep / CISD / Displacement / LiquidityPool (BSL+SSL) / EqualLevels (EQH+EQL) / OpeningGap (NWOG+NDOG)。每段：几何 + Pine 锚点 + DataFrame schema + state machine vectorization 策略 + corner case。

### 2.5 §5 Backtest Harness

- `BacktestRunner.run()` 7 步：load fixture → arrays → batch detector graph → BatchSnapshotProvider → BatchPlanProvider → M1BarDrivenRunner.run() → BacktestReport
- 复用 M1 contract 全链路（详见 Q3 答案）
- HTML report：jinja2 + plotly，5 figures
- 不接 LLM / broker

### 2.6 §6 Equivalence Acceptance

- `tests/acceptance/test_pda_streaming_batch_equivalence.py`
- 13 detector × ≥ 3 fixture
- canonicalize + sort + strict ==
- 失败裁决树（streaming 错 / batch 错 / fixture 卡边界）

### 2.7 §7 Performance Acceptance

- batch ≤ 1s/detector（1 年 1m ~98k bars）
- detector graph total ≤ 15s
- backtest end-to-end ≤ 60s
- streaming live path 不退化（cold import +500ms 上限；per-bar +5% 上限）
- 用 pytest-benchmark；不接 GPU / numba / multiprocessing

### 2.8 §8 INN-EXEC 切分（4 个 draft）

| INN-EXEC | 写域 | 依赖 | 主要 DoD |
|---|---|---|---|
| B1a [MARKET-STRUCTURE] numerical/ helpers + candles_to_arrays | `src/ict_trader/numerical/` 新模块 + `tests/unit/numerical/` | — | 7 helper + bridge + dtype lock + unit |
| B1b [MARKET-STRUCTURE] 13 detector batch backends | `src/ict_trader/pda_engine/<d>.py` append + `tests/unit/pda/test_<d>_batch.py` | B1a | 13 batch backend + streaming 字面不动 |
| B1c [MARKET-STRUCTURE] backtest harness runner + HTML | `src/ict_trader/backtest/` 新模块 + templates + `tests/unit/backtest/` | B1b | BacktestRunner + Provider + HTML + sample run |
| B1d [QA] equivalence + perf + sample report | `tests/acceptance/` | B1b + B1c | 13×3 equivalence pass + perf gate + sample report |

### 2.9 §9 Risk + Open Questions

9 项已识别 risk 全部 spec 内锁定处置（Decimal 精度 / state machine 复杂度 / backfill 双模 / dependency 图 sort / Pydantic round-trip / quality_flags 回填路径 / nullable bool dtype / numpy import 成本 / Polars 切换路径）。

---

## 3. INN-EXEC Drafts (Main Session 创建)

> 以下 4 段是 INN-EXEC issue body 的 starter；Main Session Claude 拷贝到 `multica issue create` 并按 dependency 顺序 dispatch。

### 3.1 INN-EXEC-B1a [MARKET-STRUCTURE] numerical/ helpers + candles_to_arrays

**Title**：`[M2][EXEC][Stream-B] numerical/ helpers + candles_to_arrays — INN-EXEC-B1a`

**Description**（要点）：
- 实施 `docs/m2/pda_vectorization_contract.md` §3 的 numerical module
- 写域：`src/ict_trader/numerical/*.py` (新模块)；`tests/unit/numerical/*.py`；`pyproject.toml` add `numpy>=1.26`, `pandas>=2.2`
- DoD：见 spec §8.1
- 不范围：detector batch backend / backtest harness（在 B1b/B1c）；任何 Stream A 写域
- 验收：mypy strict / ruff / 既有 unit pass + B1a unit pass
- Self-question：你的 helpers 是否能让 B1b 13 detector 直接复用而不重新造轮？ε 容差是不是已锁住？
- assignee：`ict-market-structure`
- spec：`docs/m2/pda_vectorization_contract.md` §3
- Activity Actor: `Main Session Claude` (创建)
- Approved By: User

### 3.2 INN-EXEC-B1b [MARKET-STRUCTURE] PDA batch backends（13 detector）

**Title**：`[M2][EXEC][Stream-B] PDA batch backends (13 detectors) — INN-EXEC-B1b`

**Description**（要点）：
- 实施 spec §4 per-detector batch backend
- 写域：`src/ict_trader/pda_engine/<detector>.py` **append-only** `scan_closed_bars_batch` 方法（FVG / IFVG / BPR / OB / Breaker / OTEZone / StructureEvent / Sweep / CISD / Displacement / LiquidityPool / EqualLevels / OpeningGap）；`tests/unit/pda/test_<detector>_batch.py`
- 依赖：B1a merged
- DoD：见 spec §8.2
- **关键约束**：streaming `scan_closed_bars` 字面不动（diff 必须 0 行除新增 batch 外）。任何 streaming 行为变化 → blocker。
- 不范围：equivalence test（B1d）；backtest harness（B1c）；修改 detector 业务规则（任何修改 → CCR）
- Self-question：state machine 终态是否双模一致？依赖图 sort 顺序是否双模一致？
- assignee：`ict-market-structure`
- spec：`docs/m2/pda_vectorization_contract.md` §4
- Activity Actor: `Main Session Claude` (创建)
- Approved By: User

### 3.3 INN-EXEC-B1c [MARKET-STRUCTURE] backtest harness runner + HTML report

**Title**：`[M2][EXEC][Stream-B] backtest harness runner + HTML report — INN-EXEC-B1c`

**Description**（要点）：
- 实施 spec §5 backtest harness
- 写域：`src/ict_trader/backtest/*.py` (新模块) + `src/ict_trader/backtest/templates/report.html.j2` + `tests/unit/backtest/*.py`；`pyproject.toml` add `jinja2>=3.1`, `plotly>=5.20`
- 依赖：B1b merged
- DoD：见 spec §8.3
- **关键约束**：复用现有 `M1BarDrivenRunner` + `MarketStateSnapshot` / `TradingPlan` / setup-order-execution-position-review 全链路；不另起 contract；不接 LLM 真实 call；不接 broker
- 不范围：Stream A 任何写域；改 M1BarDrivenRunner；改 detector / numerical
- Self-question：你新增的 BatchSnapshotProvider 是否真的实现 `SnapshotProvider` Protocol（contract 层 type check 通过）？
- assignee：`ict-market-structure`
- spec：`docs/m2/pda_vectorization_contract.md` §5
- Activity Actor: `Main Session Claude` (创建)
- Approved By: User

### 3.4 INN-EXEC-B1d [QA] streaming/batch equivalence + perf acceptance + sample backtest report

**Title**：`[M2][EXEC][Stream-B] equivalence + perf + sample backtest report — INN-EXEC-B1d`

**Description**（要点）：
- 实施 spec §6 + §7 acceptance
- 写域：`tests/acceptance/test_pda_streaming_batch_equivalence.py` + `tests/acceptance/test_streaming_perf_regression.py` + `tests/acceptance/test_backtest_sample_report.py` + `tests/fixtures/numerical/`（如需）
- 依赖：B1b + B1c merged
- DoD：见 spec §8.4
- **关键约束**：13 × 3 fixture × strict == 全 pass；任何失败 → blocker，不允许调整 ε；perf gate 用 pytest-benchmark
- 不范围：动 detector / numerical / backtest 实现（如需 → 退回上游 EXEC）
- Self-question：你的 fixture 是否已设计成"边界外"（atr × multiplier 与 (high-low) 差距 ≥ 1 tick）规避假阳性？
- assignee：`ict-qa-replay`
- spec：`docs/m2/pda_vectorization_contract.md` §6 + §7
- Activity Actor: `Main Session Claude` (创建)
- Approved By: User

---

## 4. Stream A / Stream B 锁

详见 issue body §"Stream B 强约束"。Main Session 在 dispatch 任何 INN-EXEC 前再核对一次：

- ✅ 写域 disjoint：Stream B 只写 `pda_engine/<d>.py` (append) + 新 `numerical/` + 新 `backtest/` + `tests/`
- ✅ Stream A 在 in-flight：INN-122 (post-fill flow impl)，INN-124 (DeepSeek FLOW) — 与本 spec 不冲突
- ✅ contract layer 不动：M1 `contracts.md` 不改；新文件是 `docs/m2/pda_vectorization_contract.md` 附加 doc，不替代
- ✅ ADR / SOUL / Project_Memory / conflicts 不动
- ✅ broker / live LLM / 真实订单 不接

---

## 5. 当前状态

- spec PR `m2-inn-b1-pda-vectorization-spec` 提交并切 `in_review`，等 Main Session Claude review
- 不创建 INN-EXEC 执行 issue（Main Session 责任）
- 任何 spec 反馈走 issue comment + 本 session_break revision history append

---

## 6. 后续节奏（Main Session Claude 责任）

1. review spec → sign off / 提反馈 / 起草 review checklist
2. 拷贝 §3.1-§3.4 INN-EXEC drafts 到 `multica issue create`，按 B1a → B1b → B1c → B1d dependency 顺序 dispatch
3. 监控 ict-market-structure / ict-qa-replay 串行执行
4. 任何 contract / Stream A 影响 → 立即 blocker + CCR

---

## Activity Attribution

- Activity Actor: `ict-architecture-lead` (本次 spec 起草)
- Approved By: User (Patrick 2026-05-06 directive)
- Dispatched by: Main Session Claude (INN-125)
- Target reviewer: Main Session Claude (review the spec PR → sign off → dispatch INN-EXEC drafts)
