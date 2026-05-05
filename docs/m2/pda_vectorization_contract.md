# M2 Stream B — PDA Vectorization + Backtest Harness Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 directive：Stream B 拆单独 issue, 委派单独 agent 进行纠偏, 不影响主链路)
- Dispatched by: Main Session Claude (INN-125)
- Date: 2026-05-06 (CST 00:32; UTC 16:32 / 2026-05-05)
- Status: Draft v0 spec for `INN-125` (Stream B kickoff, INN-EXEC drafts inside §8)
- Baseline commit: `c156b06` `M2 tech stack v2 — PostgreSQL + pgvector + PDA numpy/pandas vectorization (#66)`
- Scope: spec-only；contract patch never modifies `docs/m1/contracts.md` 现有 M1 surface
- Stream lock: 本文 + 后续 INN-EXEC 实施域 = `src/ict_trader/pda_engine/<detector>.py` (append `scan_closed_bars_batch`) + 新 `src/ict_trader/numerical/` + 新 `src/ict_trader/backtest/` + `tests/`；与 Stream A 主链路写域 disjoint

---

## §1 Range / Non-Goals

### 1.1 In-Scope

| 域 | 内容 |
|---|---|
| Detector batch backends | 现有 13 个 detector 全部增配 `scan_closed_bars_batch`：FVG / IFVG / BPR / OrderBlock / BreakerBlock / OTEZone / StructureEvent (MSS+BOS) / LiquiditySweep / CISD / Displacement / LiquidityPool (BSL+SSL) / EqualLevels (EQH+EQL) / OpeningGap (NWOG+NDOG) |
| Numerical layer | 新 `src/ict_trader/numerical/` 模块：`candles_to_arrays` 标准化转换 + 共享 vectorized helpers (`rolling_max` / `rolling_min` / `find_swing_points` / `displacement_flag` 等) |
| Backtest harness | 新 `src/ict_trader/backtest/` 模块：`BacktestRunner` + `BacktestReport` + jinja2/plotly HTML 输出；复用现有 M1 contract 链路（snapshot → plan → setup → candidate → risk → order → execution → position → review） |
| Equivalence acceptance | 新 `tests/acceptance/test_pda_streaming_batch_equivalence.py`：≥ 3 fixtures × 13 detector，sorted output 对比 |
| Performance acceptance | 1 年 1m NQ data (~98k bars) batch ≤ 1s/detector 上限；streaming live path 不退化 |
| INN-EXEC 切分草案 | 4 个 EXEC issue draft（B1a / B1b / B1c / B1d），由 Main Session Claude 创建并 dispatch |

### 1.2 Out-of-Scope（绝对禁止越权）

| 域 | 理由 |
|---|---|
| 修改 detector 业务语义 / 几何判据 | streaming live path 必须 byte-identical；任何业务变化 → blocker |
| 修改现有 `scan_closed_bars` 方法 | live runner 用此路径，不动 |
| 修改 `docs/m1/contracts.md` | 向量化是实施层优化，不动 contract surface；MarketStructureEvent / MarketStateSnapshot 字段不变 |
| 修改 `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / 任何 ADR | Stream B 不动战略 / 锁定决议 |
| 修改 Stream A 写域：`execution_engine/` / `trade_manager/` / `replay/runner.py` / `replay/closed_bar_adapter.py` / `adapters/` / `bias_engine/` / `planning/` / `risk_engine/` / `order_engine/` / `setup_engine/` / `entry_engine/` / `market_state/` / `market_structure/` | Stream A/B 写域 disjoint，由 INN-125 issue body 锁定 |
| 接 broker / 真实 LLM call / live order | backtest harness 用 fake/recorded payload + DeterministicPaperSimExecutor |
| 引入新 setup model / 扩 PDA atom 集 / 修改 7-类 atom taxonomy（Decision #27） | 业务面冻结；本批次纯实施层优化 |
| 引入 vectorbt / backtesting.py / zipline | 与现有 contract layer 冲突；自研 lightweight runner 复用 M1 contract |
| 引入 Polars | pandas 够；未来真有 perf 瓶颈再切（DataFrame 接口相近，不破坏 contract） |

---

## §2 Dual-Mode Architecture

### 2.1 双模 Backend 接口

每个 detector 在自身 module 内提供两个 backend，**共享业务规则 docstring**（Pine 行号 / Decision 锁），实施时禁止描述漂移。

**Streaming live mode**（现状不动）：

```python
class FVGDetector:
    def scan_closed_bars(self, bars: list[Candle]) -> list[FVG]: ...
```

- 输入：`list[Candle]`（Decimal 字段；UTC-aware datetime；is_closed=True 已上游 filter）
- 输出：`list[<DetectorEntity>]`（Pydantic 模型，UUID id，state machine 终态）
- 调用方：`M1DetectorStack.scan_closed_bars` → snapshot hydration → `M1BarDrivenRunner` live path
- 性能预期：~ms-级 / bar；增量 / O(B × F) 在 1 bar/min 实时充裕

**Batch backtest mode**（新增）：

```python
class FVGDetector:
    def scan_closed_bars_batch(
        self,
        arrays: dict[str, np.ndarray],
        **config_overrides: Any,
    ) -> pd.DataFrame: ...
```

- 输入：`arrays` = `candles_to_arrays(bars)` 标准化后的 numpy dict（见 §3.1）
- 输出：`pd.DataFrame` (schema 见 §4 per-detector)；columns 一律 lower_snake_case；price columns 为 float64 (锁 8 位小数 quantize)；ts columns 为 int64 ns
- 调用方：`BacktestRunner` (§5)；不进 live runner
- 性能预期：1 年 1m bar (~98k) ≤ 1s/detector

### 2.2 Detector 间依赖图（双模均沿用）

`M1DetectorStack.scan_closed_bars` 现状（streaming）流程：

```text
bars → FVGDetector.scan_closed_bars → fvgs
fvgs (state==INVERTED) → IFVGDetector.from_inverted_fvg → ifvgs
fvgs + bars → BPRDetector.scan_closed_bars → bprs
bars → LiquidityPoolDetector.scan_closed_bars → liquidity_pools
liquidity_pools + bars → LiquiditySweepDetector.scan_closed_bars → liquidity_sweeps
liquidity_pools + tick_size → EqualLevelsDetector.scan_closed_bars → equal_levels
bars → StructureEventDetector.scan_closed_bars → structure_events
bars → OrderBlockDetector.scan_closed_bars → order_blocks
order_blocks + structure_events → backfill_ob_formation_type → order_blocks (enriched)
order_blocks + bars → BreakerDetector.derive_from_obs → breakers
breakers + structure_events + bars → backfill_breaker_mss_confirmed → breakers (enriched)
bars → OTEZoneDetector.scan_closed_bars → ote_zones
bars → OpeningGapDetector.scan_closed_bars → opening_gaps
ifvgs → CISDDetector.scan_closed_bars → cisds
bars → DisplacementDetector.find_validated → displacements
all entities → project_legacy_events → MarketStructureEvent[] (sorted by time/family/type)
```

Batch mode 沿用相同依赖图，但 entity 在 backend 内部以 DataFrame 形式传递；对外 batch backend 仍可独立调用（`FVGDetector.scan_closed_bars_batch(arrays) -> fvg_df`）。Backtest harness 一次性串完整 graph 后产出 events DataFrame。

### 2.3 Equivalence Invariant（架构锁）

```text
def equivalence_invariant(detector, fixture_bars, fixture_inputs):
    streaming_out = detector.scan_closed_bars(fixture_bars, *fixture_inputs)
    arrays = candles_to_arrays(fixture_bars)
    batch_df = detector.scan_closed_bars_batch(arrays, *fixture_inputs_arrays(fixture_inputs))
    streaming_records = sorted(
        [_canonicalize(e) for e in streaming_out],
        key=primary_key,
    )
    batch_records = sorted(
        batch_df.to_dict("records"),
        key=primary_key,
    )
    assert streaming_records == batch_records  # excluding UUID `id`, ms-level ts noise
```

- **`primary_key`** 锁定为 `(symbol, timeframe, event_type, formed_at_ns, direction, top_or_level, bottom_or_level)`；equal keys 不允许在同一 fixture 出现（违反就是真分叉）
- **`_canonicalize`** 规则：drop UUID `id`；Decimal price → float64 quantize(8 decimal places)；datetime → int64 ns；StateEnum → string value；UUID `EntityRef.id` → drop（cross-detector reference 用 `(kind, formed_at_ns)` 复合键代替）
- **ε 容差**：price 严格 ==（quantize 后）；ts 严格 ==；quality_flags 严格 ==
- **不豁免** `state`：streaming state machine 终态 必须 与 batch 计算的"对每个 entity 应用全 history 后的 state"完全一致（见 §4 per-detector state machine vectorization）

### 2.4 Why Two Backends（不一步到位 batch only）

1. **Live runner 真实增量**：1 bar/min 来一根新 bar，重跑全 history batch 是浪费；streaming 增量 O(F × ΔB) 远低于 batch O(F × B)。
2. **Streaming live path 已稳定 + 测试覆盖**：13 个 detector 的 unit test 套（`tests/unit/pda/test_*.py`）已锁住 streaming 行为；retrofit batch 不动 streaming 是最低风险路径。
3. **双 backend 各自 simple**：streaming 内部 state machine 朴素；batch 内部 vectorized formation + state propagation 朴素；equivalence test 锁住语义不分叉。
4. **与现有 setup_engine 双轨经验一致**：legacy `SetupStateEngine` vs M1 paper-sim 双路径已验证可管理。

---

## §3 Numerical Module (`src/ict_trader/numerical/`)

### 3.1 `candles_to_arrays(bars: list[Candle]) -> dict[str, np.ndarray]`

```text
inputs:
  bars: list[Candle]  # tz-aware UTC, is_closed=True, mono increasing ts_utc, single (symbol, timeframe)

returns:
  {
    "open":      np.ndarray (dtype=float64, shape=(N,)),
    "high":      np.ndarray (dtype=float64, shape=(N,)),
    "low":       np.ndarray (dtype=float64, shape=(N,)),
    "close":     np.ndarray (dtype=float64, shape=(N,)),
    "volume":    np.ndarray (dtype=float64, shape=(N,)),
    "ts_utc_ns": np.ndarray (dtype=int64,   shape=(N,)),
    "is_closed": np.ndarray (dtype=bool,    shape=(N,)),
    # meta (scalar):
    "symbol":         str,
    "timeframe":      str (Timeframe.value),
    "tick_size":      float64,
    "tick_size_dec":  Decimal,   # for back-conversion when emit-time
  }
```

Conversion rules（精度锁）：

1. Decimal price → float64：先 `Decimal.quantize(Decimal("0.00000001"))`（8 位小数），再 `float()`。锁 8 dp 的原因：CME 主流 instrument tick_size ∈ [0.01, 0.25]（NQ=0.25、ES=0.25、CL=0.01、6E=0.00005）；8 dp 远低于最小 tick_size，避免精度损失。
2. datetime → int64 ns：`int(ts_utc.timestamp() * 1_000_000_000)`；要求 `ts_utc.tzinfo is not None and ts_utc.utcoffset() == timedelta(0)`，否则抛 `NumericalInputError`。
3. Volume: float64（accept 0 / 整数 / 小数）。
4. Symbol / Timeframe / tick_size: 从 `bars[0]` 抽取，校验全 bars 一致；mismatch 抛 `NumericalInputError`。
5. NaN forbidden：任何 input 出现 NaN（不是 None；Pydantic v2 已禁 NaN）则 fail closed。
6. 不丢 raw：`raw: dict | None` 字段不进 arrays（vectorization 不消费 vendor metadata）。

### 3.2 共享 Vectorized Helpers

| Helper | 签名 | 用途 |
|---|---|---|
| `rolling_max(arr, window)` | `np.ndarray, int -> np.ndarray` | Pine `ta.highest(len)` 等价；right-aligned；前 `window-1` 个为 NaN |
| `rolling_min(arr, window)` | `np.ndarray, int -> np.ndarray` | Pine `ta.lowest(len)` 等价 |
| `find_swing_points(highs, lows, length) -> tuple[np.ndarray, np.ndarray]` | swing_high_indices, swing_low_indices | `_swings.detect_swings` 的 vectorized 等价；返回 idx 数组（不返回 SwingPoint NamedTuple，调方按 idx 检索 prices） |
| `crosses_anchor(closes, anchor_prices, direction_flags)` | strict `>`（bullish）/ `<`（bearish）| `_geometry.crosses_candle_open` 等价 |
| `compute_atr(highs, lows, closes, period)` | True Range rolling mean → np.ndarray | streaming `_compute_atr` 等价；前 `period` 个为 NaN |
| `displacement_flag(highs, lows, atr, multiplier)` | `(high-low) >= atr * multiplier` boolean array | streaming `_displacement_flag` 等价；ATR=NaN 处理 → output=False（不是 None；DataFrame 用 nullable bool） |
| `quantize_to_ticks(prices, tick_size)` | `(np.ndarray, float) -> np.ndarray` | round-half-even 到最近 tick；对 fixture floating drift 防御性兜底 |

实施约束：
- 全部 helper 是 **pure function**，无 self / global state
- 全部 helper 不分配 list；只用 numpy primitives + 必要的 numpy 数组拷贝
- 全部 helper 用 numpy doctest 风格 docstring 锁示例（≥ 1 example case）

### 3.3 Decimal Precision Bridge

batch backend 输出 DataFrame 后 emit-time 回写 Pydantic entity 时，price float64 → Decimal：

```text
def float_to_decimal(price_f64: float, tick_size_dec: Decimal) -> Decimal:
    # quantize 到 tick_size (避免 0.249999... → "0.25" 的视觉损失)
    quantized = (Decimal(str(price_f64)) / tick_size_dec).quantize(Decimal("1"), ROUND_HALF_EVEN) * tick_size_dec
    return quantized
```

锁 `ROUND_HALF_EVEN`：与 Pydantic v2 / Decimal 默认一致；equivalence test 强校验"streaming Decimal == batch float→Decimal quantize"。

### 3.4 Module Layout

```text
src/ict_trader/numerical/
  __init__.py           # 公开 candles_to_arrays + helpers
  arrays.py             # candles_to_arrays + NumericalInputError + dtype constants
  rolling.py            # rolling_max / rolling_min / compute_atr
  swings.py             # find_swing_points (vectorized _swings translation)
  geometry.py           # crosses_anchor (vectorized _geometry translation)
  quality.py            # displacement_flag + quantize_to_ticks
  bridge.py             # float_to_decimal + reverse converters
```

---

## §4 Per-Detector Spec

每个 detector 一段。统一格式：(几何 / 状态机文字描述 + Pine line 锚点) → batch DataFrame schema → state machine vectorization 策略 → corner case。

### 4.1 FVGDetector

- **几何**：3-candle gap (Pine line 44/49)。bullish: `bars[i-1].high < bars[i+1].low`；bearish: `bars[i-1].low > bars[i+1].high`。
- **Project enhancements**（保持，Decision #21/#22/#26 锁）：session-break 排除（actual_gap > 2× tf.seconds() 排除）；min-size guard (`min_size_ticks * tick_size`)；4 状态 state machine ACTIVE/TESTED/MITIGATED/INVERTED；ATR-based displacement quality flag；strength classification (WEAK / QUIETLY_STRONG / EXCEPTIONAL)。
- **State machine vectorization**：
  - Pass 1（formation）：vectorized 比较 `highs[:-2]` vs `lows[2:]` → mask formation；session-break mask 用 `np.diff(ts_utc_ns)` > 2 × tf.seconds() × 1e9。
  - Pass 2（state propagation）：每个 FVG i 在 j > i+1 上向后扫，当前用 `np.searchsorted` + boolean mask 找首个触发条件 (TESTED / MITIGATED / INVERTED)；一定要先检 INVERTED（body close past reverse edge），否则 MITIGATED 优先。
  - 优化：state propagation 的"找首个触发"可用 `np.argmax(boolean_mask)` + 前缀 sentinel。
- **DataFrame schema**：

```text
fvg_df columns:
  symbol: str
  timeframe: str
  direction: str ("bullish"/"bearish")
  left_ts_ns: int64
  mid_ts_ns: int64
  right_ts_ns: int64
  top: float64
  bottom: float64
  state: str ("active"/"tested"/"mitigated"/"inverted")
  state_history_json: str  # JSON-serialized list[(state, ts_ns)] for round-trip
  strength: str ("weak"/"quietly_strong"/"exceptional")
  has_displacement: object (bool | None — pandas nullable BooleanDtype)
  htf_aligned: object (bool | None)
  in_killzone: object (bool | None)
```

- **Corner cases**：
  - bars < 3 → empty DataFrame
  - tick_size <= 0 → `NumericalInputError`（与 streaming 一致）
  - dup ts → 由 `candles_to_arrays` 拒绝，不到 detector
  - 跨 NWOG/NDOG session-break → routed out（FVG 不识别）
  - left.high == right.low（边界） → 不形成（strict `<`）
  - body shape doji-mid 不拒绝（per Patrick 2026-04-25 directive）；strength=weak / has_displacement=False emit

### 4.2 IFVGDetector

- **几何**：每个 INVERTED FVG 派生 IFVG（state machine：FORMED → ACTIVE → TESTED → VALIDATED|FAILED）。
- **Streaming signature**：`from_inverted_fvg(parent: FVG, bars: list[Candle]) -> IFVG | None`（不是 `scan_closed_bars`）。
- **Batch signature**：`scan_closed_bars_batch(fvg_arrays: dict, bars_arrays: dict) -> pd.DataFrame`。`fvg_arrays` 是 FVG batch DataFrame 的 array view；只取 state == "inverted" 的子集。
- **State machine vectorization**：每个 IFVG 在 inversion bar 之后向后扫；TESTED = wick re-enters；VALIDATED = body close back through anchor；FAILED = stop_hunt_lookback 内 wick 触反向 + 未 close back。
- **DataFrame schema**：parent_fvg_primary_key + ifvg state + state_history。
- **Corner case**：`require_full_body_through` / `allow_wick_touch` config 必须 batch 与 streaming 同 default + 同语义。

### 4.3 BPRDetector

- **几何**：两个反向 FVG 重叠 → BPR (Balanced Price Range)。冲突 #004 lock：BPR = bullish FVG 与 bearish FVG 价格区间 overlap。
- **Streaming signature**：`scan_closed_bars(fvgs: list[FVG], bars: list[Candle]) -> list[BPR]`。
- **Batch signature**：`scan_closed_bars_batch(fvg_arrays: dict, bars_arrays: dict) -> pd.DataFrame`。
- **Vectorization**：双向 numpy outer-product 比较 fvg_top vs fvg_bottom 反向；mask `bullish_top >= bearish_bottom & bearish_top >= bullish_bottom` → BPR pairs。
- **State machine**：ACTIVE → TESTED（wick enters BPR zone）。
- **Corner case**：同 mid-bar 形成的 bullish/bearish FVG 不应配对成 BPR（业务上不通）；需要 `mid_ts_diff > 0` filter。

### 4.4 OrderBlockDetector

- **几何**：Pine swings(length=10) + body close-through + opposite candle anchor。
- **Helpers**：`_swings.detect_swings` + `_swings.find_active_swings`。
- **Vectorization**：
  - swing 检测用 §3.2 `find_swing_points`（vectorized rolling-max-with-lookback）
  - body close-through：`closes[i] > anchor_open` (bullish) / `<` (bearish)
  - active swings tracking：用 numpy boolean mask `crossed_swings_mask`，`np.argwhere` 取最近 K 个 uncrossed
- **DataFrame schema**：anchor_ts_ns, anchor_open, anchor_close, top, bottom, direction, formation_type (ENGULFING / BODY_CLOSE_THROUGH / SWING_BREAK), state (ACTIVE/TESTED/VALIDATED/BROKEN), state_history_json, swing_idx, breaker_origin_ref (None or BreakerBlock primary_key)
- **Corner case**：ranging market 出 0 swings；`swing_length=10` 默认（streaming + batch 一致）；`use_body=True` 默认。

### 4.5 BreakerDetector

- **几何**：BROKEN OrderBlock + 后续 MSS confirmation → BreakerBlock。
- **Streaming signature**：`derive_from_obs(obs: list[OrderBlock], bars: list[Candle]) -> list[BreakerBlock]`。
- **Batch signature**：`scan_closed_bars_batch(ob_arrays, bars_arrays) -> pd.DataFrame`。
- **Vectorization**：filter ob_state == "broken"；对每个 broken OB 在 break_ts 后 lookback 找 MSS confirmation。
- **State machine**：FORMED → TESTED → VALIDATED → INVALIDATED。
- **Backfill**：`backfill_breaker_mss_confirmed` 必须双模一致（pure helper 可直接 vectorized 重写或共享 streaming 实现 + 一次性应用到 batch DataFrame）。

### 4.6 OTEZoneDetector

- **几何**：swing leg + 0.62-0.79 fib 区间（sweet spot 0.705，Decision #024 OTE 百分比锁）。
- **Vectorization**：swing 用 §3.2；leg = (swing_low → swing_high) 或反向；fib 区间一次性 vectorized 计算 `low_price + leg_size * [0.62, 0.79]`。
- **DataFrame schema**：leg_start_ts_ns, leg_end_ts_ns, leg_start_price, leg_end_price, top (62%), bottom (79%), sweet_spot (70.5%), direction, state (ACTIVE/ENTERED), state_history_json。
- **Corner case**：leg_size 太小 → min_leg_size_ticks guard（与 streaming 一致）。

### 4.7 StructureEventDetector (MSS + BOS)

- **几何**：Pine swings(length) + active swing crossing → MSS / BOS 区分（按方向反转 vs 同向延续）。
- **Streaming**：单 detector 输出 `list[StructureEvent]`，`StructureEventType` 区分 MSS / BOS。
- **Batch DataFrame**：`event_type` column ∈ {"mss", "bos"}；direction；anchor_swing_ts_ns；break_ts_ns；break_close_price；state (DETECTED/VALIDATED/FAILED)。
- **Vectorization**：与 OrderBlock 共享 swing 检测；direction state tracking 用 numpy scan（`np.maximum.accumulate` 或显式 loop in numba 风格）。
- **Backfill**：`backfill_ob_formation_type(obs, structure_events)` 必须双模一致。

### 4.8 LiquiditySweepDetector

- **几何**：LiquidityPool wick swept + 后续反转分类（reversal_window_bars=10 内 close back）。
- **Streaming signature**：`scan_closed_bars(pools: list[LiquidityPool], bars: list[Candle]) -> list[LiquiditySweep]`。
- **Batch signature**：`scan_closed_bars_batch(pool_arrays, bars_arrays) -> pd.DataFrame`。
- **Vectorization**：每个 pool 在 swept_ts 后 reversal_window 内 boolean scan 寻找 close back；mask + argmax。
- **State machine**：ACTIVE → CLASSIFIED (reversal / continuation / unknown)。

### 4.9 CISDDetector

- **几何**：每个 IFVG 派生 CISD（Candle Inversion Shift Delivery，冲突 #005：CISD = IFVG 别名而非独立 atom）。
- **Streaming signature**：`scan_closed_bars(ifvgs: list[IFVG]) -> list[CISD]`。
- **Batch signature**：`scan_closed_bars_batch(ifvg_arrays) -> pd.DataFrame`。
- **Vectorization**：1:1 行变换；columns 重命名 + 加 quality flags。无 loop。
- **Corner case**：当且仅当 ifvg_state == "validated"；其他 state 不派生（与 streaming 一致）。

### 4.10 DisplacementDetector

- **几何**：close-through-anchor + ATR-based momentum（Decision #022 锁 close-through-anchor canonical 几何）。
- **Streaming methods**：`scan(bars, ...)` / `find_after(bars, start_ts, anchor_resolver, direction, max_lookahead)` / `find_validated(bars, window, end_ts)`。
- **Batch signature**：`scan_closed_bars_batch(bars_arrays, anchor_arrays?) -> pd.DataFrame`。`anchor_arrays` 可选；若 None 则 scan 全 history 上的所有 displacement candidate。
- **Vectorization**：
  - `crosses_candle_open` → §3.2 `crosses_anchor`
  - validation_lookahead （default 3）后续 bar 的 continuation pct check：vectorized window
- **State machine**：DETECTED → VALIDATED → FADED。

### 4.11 LiquidityPoolDetector (BSL + SSL)

- **几何**：Pine swings(length=3 default per `M1DetectorStackConfig.liquidity_swing_length`)；swing high → BSL pool；swing low → SSL pool。
- **Vectorization**：§3.2 swing detection；pool 转换是 1:1 行变换。
- **State machine**：ACTIVE → SWEPT。
- **DataFrame schema**：`pool_type` ∈ {"bsl", "ssl"}; price_level; swing_ts_ns; state; swept_ts_ns (or NaN-int64 sentinel)。

### 4.12 EqualLevelsDetector (EQH + EQL)

- **几何**：基于 LiquidityPool list，按 price 排序 + 容差聚合（price_tolerance + min_gap_bars + min_constituent_count）。
- **Streaming signature**：`scan_closed_bars(pools: list[LiquidityPool], bars: list[Candle]) -> list[EqualLevels]`。
- **Batch signature**：`scan_closed_bars_batch(pool_arrays, bars_arrays, tick_size) -> pd.DataFrame`。
- **Vectorization**：np.lexsort by (pool_type, price)；`np.diff(price) <= tolerance` boolean run；连续 run 长度 ≥ min_constituent_count 的归 cluster；min_gap_bars 用 ts_ns diff filter。
- **DataFrame schema**：cluster_id, level_type ("eqh"/"eql"), price, member_pool_keys (list-encoded JSON), state。

### 4.13 OpeningGapDetector (NWOG + NDOG)

- **几何**：相邻 closed bar 之间 timestamp gap > min_gap_seconds（30 min default）；> nwog_threshold_seconds（24h default） → NWOG，否则 NDOG。
- **Vectorization**：`np.diff(ts_utc_ns)` > min_gap_seconds * 1e9 → mask；price gap = `opens[i+1] - closes[i]`。
- **State machine**：ACTIVE → FILLED (后续 wick 回到 close[i] 价位)。
- **Corner case**：与 FVG `_crosses_session_break` 配合 — FVG 排除 session-break gap，OpeningGap 接住。

---

## §5 Backtest Harness (`src/ict_trader/backtest/`)

### 5.1 公开接口

```python
from ict_trader.backtest import BacktestRunner, BacktestReport, BacktestConfig

config = BacktestConfig(
    start_date=date(2025, 1, 1),
    end_date=date(2025, 12, 31),
    instrument="MNQ",
    timeframe=Timeframe.M1,
    setup_models=[SetupModel.UNICORN, SetupModel.OTE],
    account_equity=Decimal("100000"),
    risk_per_trade_pct=Decimal("0.5"),
    max_open_positions=1,
    fixture_provider=...,            # 离线 closed-bar provider（local_historical / recorded-live）
    bias_payload_provider=...,       # 推断 LLM bias 的 fake / recorded provider（不接 live LLM）
    detector_stack_config=...,       # M1DetectorStackConfig (swing length 等)
)
report = BacktestRunner(config).run()
report.write_html("reports/backtest_2025_mnq.html")
```

### 5.2 内部架构（复用 M1 contract）

**关键设计决策（Self-question §1.3 答案）**：复用现有 `M1BarDrivenRunner` 契约，**不另起一套**。

```text
BacktestRunner.run():
  1. fixture_provider → list[Candle]（整段 history 一次性 load）
  2. arrays = candles_to_arrays(bars)
  3. 一次性跑 batch detector graph（§2.2 依赖图）→ events_df (events for ALL bars)
  4. 构造 BatchSnapshotProvider(events_df, recent_bars_window) — 实现 SnapshotProvider Protocol
     - 给每根 bar t：从 events_df where formed_at_ns <= t_ns 抽取 active_events / recent_events，hydrate MarketStateSnapshot
     - hydrate 复用 market_state.builders.hydrate_snapshot_from_events（现有，不改）
  5. 构造 fixture-driven PlanProvider(bias_payload_provider) — 实现 PlanProvider Protocol
     - 给每根 bar t：拉 fake/recorded LLM bias payload → MarketNarrative → TradingPlan
     - 复用 planning.flow 现有 builder
  6. M1BarDrivenRunner(snapshot_provider=BatchSnapshotProvider, plan_provider=...) — 现有 runner 不改
  7. runner.run(bars) → list[M1BarDrivenCandleResult]
  8. aggregate to BacktestReport
```

**复用项**（现有契约 / 模型不动）：
- `MarketStateSnapshot` / `MarketStructureEvent` / `EntityRef` / `EventStatus`
- `TradingPlan` / `MarketNarrative` / `WeeklyProfile` / `DailyProfile` / `SessionState` / `MarketRegime`
- `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` / `TradeReview`
- `M1BarDrivenRunner` (Protocol-injected providers — Backtest 只换 provider，不动 runner)
- `DeterministicPaperSimExecutor` / `PostFillBarStepMonitor` / `apply_execution_report_to_position_state` 等执行 / 仓位机
- `project_legacy_events` (legacy entity → MarketStructureEvent envelope)

**新增项**（仅 backtest 私有）：
- `BatchSnapshotProvider`：从预计算 events_df 派发到 per-bar snapshot
- `BatchPlanProvider`：从 bias_payload_provider 派发到 per-bar TradingPlan
- `BacktestRunner` / `BacktestReport` / `BacktestConfig` Pydantic models

### 5.3 BacktestReport 输出

```text
BacktestReport
  config: BacktestConfig
  daily_pnl: pd.DataFrame  # date, gross_pnl, net_pnl, num_trades, win_count
  equity_curve: pd.Series  # ts → cumulative equity (intraday)
  trades: pd.DataFrame     # entry_ts, exit_ts, side, entry_price, exit_price, qty, pnl_dollars, pnl_R, exit_reason
  metrics:
    total_trades: int
    win_rate: float
    avg_R: float
    max_dd_pct: float
    max_dd_dollars: float
    sharpe_proxy: float       # daily_pnl.mean() / daily_pnl.std() * sqrt(252)
    profit_factor: float
    expectancy_R: float
  warnings: list[str]  # snapshot-build warnings, missing fixture days, bias_payload_provider misses
```

### 5.4 HTML Report

- jinja2 template `src/ict_trader/backtest/templates/report.html.j2`
- plotly figures：
  1. Equity curve (line chart, intraday + daily marker)
  2. Daily PnL (bar chart, color coded gain/loss)
  3. Trade-by-trade R distribution (histogram)
  4. Drawdown curve (filled area)
  5. PnL by setup model (grouped bar)
- 不引入 dashboards / live updating；纯静态 HTML，浏览器双击打开。
- 报告头部含 `BacktestConfig.json()` snapshot（reproducibility）+ git_sha + numpy/pandas version。

### 5.5 LLM / Broker 不接

- LLM bias 走 `bias_payload_provider`，类型 = `Callable[[date, str], MarketNarrative]`，约束：deterministic、纯函数、不发网络请求。允许两种实现：
  - `RecordedBiasProvider(fixture_path)`：从 jsonl fixture 读取（INN-45/INN-50 已有 vcrpy recording 模式可借鉴）
  - `FakeBiasProvider(default_narrative)`：固定 bias，用于纯几何回归测试
- Broker：复用 `DeterministicPaperSimExecutor`（现有），永远不接 broker SDK / live order。

---

## §6 Equivalence Acceptance

### 6.1 测试位置

`tests/acceptance/test_pda_streaming_batch_equivalence.py`

### 6.2 Fixture 要求

每个 detector ≥ 3 个 fixture，覆盖：
1. **Bullish-dominant**：明确 bullish FVG / OB / OTE / MSS 等成立
2. **Bearish-dominant**：对称
3. **Neutral / range / no-event**：不形成；空输出对比
4. （可选）**Stress**：1 周连续 1m bar (~7200 bars) NQ slice，包含 session-break / 节假日 gap / displacement / sweep 多事件混杂

Fixture 来源优先级：
- 优先复用 `tests/fixtures/replay_data/` 已有的 sanitized NQ / ES / YM slices
- 不够时新建 `tests/fixtures/numerical/<scenario>.parquet`（不进 contract layer，acceptance-private）

### 6.3 比对算法

```python
def assert_equivalent(detector_name, fixture_bars, fixture_inputs, **detector_kwargs):
    detector = build_detector(detector_name, **detector_kwargs)
    streaming_out = detector.scan_closed_bars(fixture_bars, *fixture_inputs)

    arrays = candles_to_arrays(fixture_bars)
    array_inputs = [_to_arrays(x) for x in fixture_inputs]
    batch_df = detector.scan_closed_bars_batch(arrays, *array_inputs, **detector_kwargs)

    streaming_canon = sorted(
        [_canonicalize(e) for e in streaming_out],
        key=primary_key,
    )
    batch_canon = sorted(
        [_canonicalize_record(r, detector_name) for r in batch_df.to_dict("records")],
        key=primary_key,
    )

    assert len(streaming_canon) == len(batch_canon), \
        f"{detector_name}: count mismatch {len(streaming_canon)} vs {len(batch_canon)}"
    for s, b in zip(streaming_canon, batch_canon, strict=True):
        assert s == b, f"{detector_name}: record mismatch\n  streaming: {s}\n  batch:     {b}"
```

`_canonicalize` 字段一律：drop UUID `id`；Decimal price → float quantize(8 dp)；datetime → int64 ns；StateEnum → str；`raw` / vendor metadata → drop。

### 6.4 ε 容差

- price: **strict ==** （quantize 后）
- ts: **strict ==** （ns）
- bool / enum: **strict ==**
- quality_flags dict: **strict ==**（同 keys + 同 values）
- 无浮点 ε 容差；任何 1 ULP 差异 = 真分叉 = 修业务

### 6.5 失败时的判据

equivalence test 失败时，blocker 必须先停下来 root-cause 是哪边对：
- 若 streaming 对（已上线 + test 套覆盖），batch 错 → 修 batch
- 若 streaming 错（业务 bug 长期没被发现），batch 对 → 升级到 CCR，因为这是 contract-affecting bug
- 不允许 "调整 ε 容差让 test 过"

---

## §7 Performance Acceptance

### 7.1 Batch 性能预算

数据集：1 年 1m NQ 历史 = ~252 trading days × 23h × 60 = ~347,760 bars；如 ETH 全时段则 ~525,600 bars。spec 锁 1 年 1m ~98k bars 的 conservative 估算（RTH only）。

- **Per detector batch ≤ 1s** wall clock (cold run, no cache, single process)
- **Detector graph total batch ≤ 15s**（13 detector + backfill helpers）
- **Backtest harness end-to-end ≤ 60s**（含 snapshot/plan/setup/risk/order/exec/position/review 全链路 1-year × 1m × 1 instrument × 1 setup model）

### 7.2 Streaming 性能保护（regression bar）

streaming live path 不允许 perf 退化：
- 引入 numpy/pandas 后 streaming `scan_closed_bars` import 时间（cold import）允许 +500 ms（numpy 引入成本）
- `M1DetectorStack.scan_closed_bars` 跑 100 bars 的 wall clock 不允许 +5%
- live runner `process_candle` 单 bar 处理时间 不允许 +5%
- benchmark 测试 `tests/acceptance/test_streaming_perf_regression.py` 用 `pytest-benchmark` 记 baseline

### 7.3 measurement methodology

- benchmark 跑在单线程 CPython 3.12 + uvloop（pyproject 已锁）
- 用 `pytest-benchmark`（pyproject 已 dev dep）
- 不接 GPU / numba / cython（pure numpy + pandas）
- 不允许 multiprocessing（vectorization 应该在 numpy primitives 内部并行）

---

## §8 INN-EXEC 切分（Main Session 创建）

### 8.1 INN-EXEC-B1a [MARKET-STRUCTURE] numerical/ helpers + candles_to_arrays

- **写域**：`src/ict_trader/numerical/*.py` (新模块) + `tests/unit/numerical/*.py`
- **依赖加 deps**：`pyproject.toml` add `numpy>=1.26`, `pandas>=2.2`
- **DoD**：
  - `candles_to_arrays` 实现 + Decimal/datetime/NaN 边界 unit test
  - `rolling_max` / `rolling_min` / `compute_atr` / `find_swing_points` / `crosses_anchor` / `displacement_flag` / `quantize_to_ticks` 全部实现 + ≥ 3 unit test 每个 helper
  - `float_to_decimal` bridge + reverse + round-trip property test
  - mypy strict / ruff / 既有 unit pass
  - 不动 detector / stream A 任何文件
- **不范围**：不写 detector batch backend（在 B1b）；不接 backtest harness（在 B1c）

### 8.2 INN-EXEC-B1b [MARKET-STRUCTURE] PDA batch backends（13 detector）

- **写域**：`src/ict_trader/pda_engine/<detector>.py` **append-only** `scan_closed_bars_batch` 方法 + `tests/unit/pda/test_<detector>_batch.py`
- **依赖**：B1a merged
- **DoD**：
  - 13 detector 全部加 `scan_closed_bars_batch`（FVG / IFVG / BPR / OB / Breaker / OTEZone / StructureEvent / Sweep / CISD / Displacement / LiquidityPool / EqualLevels / OpeningGap）
  - 每个 detector ≥ 3 unit test 覆盖 batch backend（formation / state propagation / empty input / boundary）
  - **streaming `scan_closed_bars` 字面不动**：diff 必须 0 行（除新增 `scan_closed_bars_batch` 外）
  - mypy strict / ruff / 既有 unit pass
  - `backfill_ob_formation_type` / `backfill_breaker_mss_confirmed` 加 batch-DataFrame-aware 重载（保留 list-based 重载）
- **不范围**：不写 equivalence test（在 B1d）；不接 backtest harness（在 B1c）；不修改 detector 业务规则

### 8.3 INN-EXEC-B1c [MARKET-STRUCTURE] backtest harness runner + HTML report

- **写域**：`src/ict_trader/backtest/*.py` (新模块) + `src/ict_trader/backtest/templates/report.html.j2` + `tests/unit/backtest/*.py`
- **依赖**：B1b merged
- **依赖加 deps**：`pyproject.toml` add `jinja2>=3.1`, `plotly>=5.20`
- **DoD**：
  - `BacktestRunner` / `BacktestConfig` / `BacktestReport` 实现
  - `BatchSnapshotProvider` / `BatchPlanProvider` 实现 + 复用 `M1BarDrivenRunner` 不动
  - `RecordedBiasProvider` + `FakeBiasProvider` 实现
  - HTML report 生成（template + 5 plotly figures）
  - sample backtest 跑通：fixture = `tests/fixtures/replay_data/nq_slice_*.parquet`，输出 `BacktestReport` + HTML
  - mypy strict / ruff / unit pass
- **不范围**：不接 broker / live LLM；不动 Stream A；不动 M1BarDrivenRunner；不引入 perf 退化（B1d 验收）

### 8.4 INN-EXEC-B1d [QA] streaming/batch equivalence + perf acceptance + sample backtest report

- **写域**：`tests/acceptance/test_pda_streaming_batch_equivalence.py` + `tests/acceptance/test_streaming_perf_regression.py` + `tests/acceptance/test_backtest_sample_report.py` + `tests/fixtures/numerical/`（如需）
- **依赖**：B1b + B1c merged
- **DoD**：
  - 13 detector × 3 fixture × equivalence assertion 全 pass（§6.3 算法）
  - streaming perf regression test 用 baseline benchmark 锁 +5% 上限
  - backtest sample report test：用 fixture 跑全链路 → 校验 metrics 在合理区间（不锁绝对值，锁存在性 + dtype）
  - HTML report rendering smoke test
  - 任何 equivalence 失败 → blocker，不允许调整 ε
- **不范围**：不动 detector / numerical / backtest 实现（如需修改 → 退回上游 EXEC issue）

---

## §9 Risk + Open Questions

| 项 | 状态 | 处置 |
|---|---|---|
| Decimal → float64 精度 | 8 dp quantize lock + emit-time bridge | 已锁，acceptance 验证 |
| State machine vectorization 复杂度 | 每个 entity 在后续 bar 的状态扫描仍 O(F × B) → 仍快于 Python loop（numpy 常数），但不是真正 O(F+B) | 接受；perf gate 是 1s/detector 经验值，不是渐进复杂度 |
| Backfill helpers (OB.formation_type, Breaker.mss_confirmed) | streaming 是 list-based；batch 需要 DataFrame-aware 重载 | B1b 内同时实施两路重载，equivalence 验证 |
| 跨 detector 依赖（FVG → IFVG / BPR；OB → Breaker；Pool → Sweep + EqualLevels；StructureEvent ↔ OB backfill） | DataFrame chain 必须保序；any reorder 触发 equivalence fail | sort 锁 (formed_at_ns, family, event_type, top, bottom) |
| Pydantic v2 round-trip cost | 单元 emit 1 个 entity 用 BaseModel 构造 → batch 1万 entity × pydantic = 慢点 | 接受；emit 后 detector 输出仍是 DataFrame，pydantic 转换只在 contract boundary 一次 |
| `quality_flags` (htf_aligned / in_killzone) 由下游 phase 回填 | streaming 直接输出 None；batch 同 None；不影响 equivalence | 不变；下游 backfill 仍 list-based |
| nullable boolean in pandas | use `pd.BooleanDtype()` (pandas 2.x nullable extension dtype) | 文档 + acceptance 锁 dtype |
| numpy / pandas 引入 import 成本 | live runner cold-start +500ms 上限 | acceptance 测 |
| 未来 Polars 切换 | 单进程 trader scale 下 pandas 够；contract 层用 DataFrame 接口（columns + dtypes）让未来切 Polars 可行 | 不动；§7 注 |

---

## §10 References

- Issue: `INN-125 [M2][LEAD][Stream-B] PDA vectorization + backtest harness spec`
- Tech stack baseline: `docs/m2/production_tech_stack.md` §2.2.5 + §2.2.6 (`c156b06`)
- Architecture questions: `docs/m2/architecture_questions_2026_05_05.md`
- M1 contract: `docs/m1/contracts.md` §2 / §3 / §4
- Decision locks: `instructions/SOUL.md` §⓪；`knowledge/conflicts.md` #001-#025（特别 #022 Displacement 锁、#024 OTE 百分比锁、#019 OB+FVG 锁）；`docs/PINE_TO_PYTHON_METHODOLOGY.md` (Decision #26 / ADR-005)；Decision #21 / #25 / #27（atom taxonomy 5-layer + 7-class）
- Live path: `src/ict_trader/replay/runner.py` (`M1BarDrivenRunner`)
- Detector stack: `src/ict_trader/market_structure/detector_stack.py` (`M1DetectorStack`)
- Detector inventory:
  - `src/ict_trader/pda_engine/fvg.py` `FVGDetector`
  - `src/ict_trader/pda_engine/ifvg.py` `IFVGDetector`
  - `src/ict_trader/pda_engine/bpr.py` `BPRDetector`
  - `src/ict_trader/pda_engine/order_block.py` `OrderBlockDetector`
  - `src/ict_trader/pda_engine/breaker.py` `BreakerDetector`
  - `src/ict_trader/pda_engine/ote_zone.py` `OTEZoneDetector`
  - `src/ict_trader/pda_engine/structure_event.py` `StructureEventDetector` (MSS + BOS)
  - `src/ict_trader/pda_engine/liquidity_sweep.py` `LiquiditySweepDetector`
  - `src/ict_trader/pda_engine/cisd.py` `CISDDetector`
  - `src/ict_trader/pda_engine/displacement.py` `DisplacementDetector`
  - `src/ict_trader/pda_engine/liquidity_pool.py` `LiquidityPoolDetector` (BSL + SSL)
  - `src/ict_trader/pda_engine/equal_levels.py` `EqualLevelsDetector` (EQH + EQL)
  - `src/ict_trader/pda_engine/opening_gap.py` `OpeningGapDetector` (NWOG + NDOG)
- Helpers: `src/ict_trader/pda_engine/_swings.py` (Pine `swings(length)` translation, CC BY-NC-SA 4.0 derivative); `src/ict_trader/pda_engine/_geometry.py` (`crosses_candle_open`)

---

## Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick 2026-05-06 directive)
- Dispatched by: Main Session Claude
- Target reviewer: Main Session Claude (review the spec → sign off → dispatch INN-EXEC drafts to ict-market-structure / ict-qa-replay)
