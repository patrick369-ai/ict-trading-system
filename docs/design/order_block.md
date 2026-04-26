# Design: Order Block Detector (Phase 3)

**Status**: Draft v1 — Day 1 Phase 3 OB 启动产物
**Date**: 2026-04-26
**Scope**: Phase 3 任务 #3(IMPLEMENTATION_PLAN v1.4)
**L2 source**: `knowledge/concepts/pda/order_block.yaml` v1.1 + `knowledge/concepts/structure/cisd.yaml` + `knowledge/concepts/structure/displacement.yaml` v1.2
**Conflict refs**: #005 (OB ↔ CISD 二元论 lock), #019 (OB validation lock), #022 (Displacement 纯几何 lock)
**Decision refs**: #21(识别/质量分离铁则), #23(OB 三部分定义 + Displacement detector 化)

---

## 0. Phase 3 第一个 PDA — 验证 Decision #21 推广性

OB 是 Phase 3 的 PILOT-of-PILOT。Phase 2 PILOT 用 FVG 验证了 L2→L3 翻译方法论。OB 验证两件新事:

1. **Decision #21 推广性** — 识别/质量分离原则在 OB(三部分构成性条件)上仍能站得住吗?
2. **多 detector 协同** — OB 调用 Displacement detector + (简化版) sweep 检测,验证 detector 间的接口契约能否干净

**Phase 3 PILOT 通过判据**:
- OB Pine alignment ≥ 70%(LuxAlgo SMC 基准)
- L4 demo schema bridge:OB → Order Pydantic 全跑通
- 单测 30+ 绿
- 与 Displacement detector 集成无接口 bug

如果这三条全过,Phase 3 后续 4 个 PDA(Breaker / Propulsion / Unicorn / OTE)沿同一模板批量推。

---

## 1. L2 YAML 权威性 + Decision #23 直接定义

YAML v1.1 锁定了 OB 的形成定义(Patrick 2026-04-26 直接定义):

```
OB 形成 = (1) Liquidity sweep [reversal_ob 必需 / continuation_ob 不必需]
        + (2) 反向 K cluster (1-N 根连续同色 close, 方向与后续 displacement 反向)
        + (3) Displacement: displacement_bar.close 穿过 cluster 最后一根 K 的 open
```

Quality flags(Decision #21):
- `htf_aligned` / `at_htf_pda` / `in_killzone` / `displacement_left_fvg` / `sweep_strength` / `displacement_size_atr_multiple`

**本 doc 不 override yaml**,只翻译。Decision #23 已经把 yaml 改干净。

---

## 2. 数据结构(Pydantic)

```python
from enum import StrEnum
from datetime import datetime
from decimal import Decimal
from uuid import UUID, uuid4
from pydantic import BaseModel, Field, computed_field

from .displacement import Direction  # 复用


class OBFormationType(StrEnum):
    REVERSAL = "reversal"        # sweep 必需
    CONTINUATION = "continuation"  # sweep 非必需(趋势内 OB)


class OBState(StrEnum):
    ACTIVE    = "active"      # 形成即 active(Q4 = formed 状态省略)
    TESTED    = "tested"      # 价格回踩到 OB 区间
    VALIDATED = "validated"   # 回踩后反应延续 (entry 候选)
    MITIGATED = "mitigated"   # 回踩到反向边界, OB 完全填充
    BROKEN    = "broken"      # 实体收盘反向穿越 OB, 失效
    # NULLIFIED 留 Phase 9 Lec 14 RB tap-back 处理


class OrderBlock(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: Direction              # bullish / bearish
    formation_type: OBFormationType   # reversal / continuation

    # OB 几何 = cluster 边界
    cluster_first_ts: datetime        # cluster 第一根反向 K 的 ts
    cluster_last_ts: datetime         # cluster 最后一根反向 K 的 ts
    cluster_size: int                 # 多少根反向 K (1-N)

    high: Decimal                     # max(所有 cluster K 的 high)
    low: Decimal                      # min(所有 cluster K 的 low)
    cluster_last_open: Decimal        # cluster 最后一根 K 的 open (= displacement anchor)

    # 关联事件
    sweep_ts: datetime | None         # liquidity sweep 触发 ts (continuation_ob = None)
    sweep_swing_price: Decimal | None # 被扫的 swing 极值
    displacement_id: UUID             # 关联 Displacement.id (Phase 3 detector 集成)
    displacement_bar_ts: datetime
    displacement_bar_close: Decimal

    state: OBState = OBState.ACTIVE
    state_history: list[tuple[OBState, datetime]] = []

    # Quality flags (Decision #21, 不影响 emit)
    htf_aligned: bool | None = None        # Phase 7 Bias 填
    at_htf_pda: bool | None = None         # Phase 5 Confluence 填
    in_killzone: bool | None = None        # Phase 5 时间引擎填
    displacement_left_fvg: bool | None = None  # 同帧 FVG detector 检查
    sweep_strength: Decimal | None = None  # sweep 距离 (信息性)
    displacement_size_atr_multiple: Decimal | None = None  # 信息性

    @computed_field
    @property
    def mt(self) -> Decimal:
        """Mean Threshold = (high + low) / 2 — 最重要反应位."""
        return (self.high + self.low) / Decimal(2)

    @computed_field
    @property
    def size(self) -> Decimal:
        return self.high - self.low

    @computed_field
    @property
    def open_entry_price(self) -> Decimal:
        """Open entry mode: cluster 最后一根 K 的 open ± 3 ticks (Phase 6 Entry SOP 用)."""
        return self.cluster_last_open
```

**设计决定**:
- 用 cluster 边界 `[low, high]` 而不是单根 K 边界(支持 1-N 根 cluster)
- `cluster_last_open` 单独存(displacement anchor,Phase 6 Entry 也用)
- `displacement_id` 关联 `Displacement` 实体,审计 / 回放友好
- `formation_type` 是 emit 时确定的硬属性(reversal vs continuation),不可后续转换
- 没有 `formed` state(Q4 简化:emit 即 active);没有 `nullified`(Q5 延后)

---

## 3. 检测算法

### 3.1 主流程(逐 bar 扫描)

```
对每根已闭合 bar K[i] (从 i=1 起):
  1. 检查 K[i] 是否构成有效 displacement (call DisplacementDetector)
     候选 anchor = 之前的 反向 K cluster
  2. 若 displacement 触发 → 反推识别 cluster (§3.2)
  3. 检查 sweep 前置 (§3.3)
     - 找到 → formation_type = REVERSAL
     - 没找到 → formation_type = CONTINUATION
  4. emit OrderBlock (state = ACTIVE)
  5. 后续 bar 推进 state machine (§3.5)
```

**关键不变量**:OB 的 `cluster_last_ts < displacement_bar_ts`,严格时序。

### 3.2 Cluster 识别算法

给定 displacement bar `K[i]`,反向追溯 cluster:

```python
def _find_cluster(bars, displacement_idx, direction):
    """Walk backwards from displacement_bar to find all consecutive
    opposing-close candles. Returns (first_idx, last_idx, cluster_K_list).

    For bullish OB (direction=BULLISH, displacement = up):
        opposing close = close < open (down-close)
    For bearish OB (direction=BEARISH, displacement = down):
        opposing close = close > open (up-close)

    Stop when:
        (a) hit a same-direction-close candle
        (b) hit a doji (close == open) — Decision #21 严格排除
        (c) cluster_size >= cluster_max_size (default 5)
        (d) hit start of bars
    """
    cluster_K_list = []
    for j in range(displacement_idx - 1, -1, -1):
        K = bars[j]
        if direction == Direction.BULLISH:
            is_opposing = K.close < K.open
        else:
            is_opposing = K.close > K.open
        if not is_opposing or K.close == K.open:
            break
        cluster_K_list.insert(0, (j, K))
        if len(cluster_K_list) >= cluster_max_size:
            break
    if not cluster_K_list:
        return None
    return cluster_K_list[0][0], cluster_K_list[-1][0], cluster_K_list
```

**注意**:cluster 必须**全部连续**反向 K — 中间夹一根同向 K 就 break。

### 3.3 Sweep 简化版判据(Phase 3 内联,Phase 4 切真版)

```python
def _has_sweep_before(
    bars, cluster_first_idx, direction, lookback=30
) -> tuple[bool, datetime | None, Decimal | None]:
    """简化 sweep 检测: cluster 前 lookback 根 bar 内是否有 swing H/L 被穿过.

    Bullish OB scenario (cluster = down-close, displacement up):
        反向找扫 SSL: 是否有 swing low 被某根 K 的 low 穿过, 然后价格反向?
    Bearish OB:
        是否有 swing high 被某根 K 的 high 穿过, 然后反向?

    Phase 3 简化算法 (Phase 4 LiquiditySweepDetector 上线后切真版):
      1. 在 cluster 前 lookback 根 bar 找 swing pivots (3-bar swing)
      2. 检查是否任一 pivot 在 cluster 之前被 K.low (bullish) / K.high (bearish) 穿越
      3. 穿越后是否反向 (即 cluster 形成本身就是反向证据)
    """
    # ... 实现细节略, ~50 行
```

**简化版 vs 真版差异**:
- 简化版只看价格穿越 swing pivot;真版还要看流动性"质量"(等量积累、tap-and-reject pattern 等)
- 简化版可能漏识别复杂 sweep(如 sweep-and-reverse-twice);Phase 4 真版补
- Phase 3 PILOT 接受简化版的精度(≥ 70% Pine alignment 即可)

### 3.4 Displacement 检测(调用 DisplacementDetector)

```python
# OB detector 持有 displacement detector 实例
self._disp_det = DisplacementDetector(
    validation_lookahead=3,
    validation_min_continuation_pct=Decimal("0.5"),
)

# 对每根 bar K[i] 检查是否构成 displacement
# anchor = 候选 cluster 的最后一根 K 的 open
# 但这是个 chicken-egg: 不知道 cluster 就不知道 anchor,
# 不知道 anchor 就不知道是不是 displacement.

# 解决方案: 反过来扫描 —
#   先按 K[i].close vs K[i-1].open 判 raw close-through 候选
#   再反推 cluster
#   最后 displacement detector.find_after 验证 + state 推进
```

具体顺序:
1. `K[i].close > K[i-1].open` (bullish raw candidate) — 几何前哨
2. 反推 cluster:`_find_cluster(bars, i, Direction.BULLISH)`(§3.2)
3. 用 cluster 最后 K 的 open 作真 anchor,调 `disp_det.find_after(start_ts=cluster_last.ts, anchor_resolver=lambda ...: cluster_last.open, direction=BULLISH, max_lookahead=1)`
4. find_after 返回 Displacement(state DETECTED → 后续 bar 推进 VALIDATED/FADED)
5. emit OrderBlock(关联 Displacement.id)

### 3.5 OB 状态机

```
ACTIVE    ──价格触及 [low, high]──> TESTED
ACTIVE    ──价格直接穿到反向边界──> MITIGATED  (跳过 TESTED)
TESTED    ──价格从 OB 反应 + 同向延续──> VALIDATED  (Phase 6 Entry 候选)
TESTED    ──价格继续穿到反向边界──> MITIGATED
TESTED    ──实体收盘反向穿越 OB──> BROKEN
ACTIVE    ──实体收盘反向穿越 OB──> BROKEN  (rare, 没 retest 直接破)
```

**进入 TESTED**:`bar.low <= OB.high AND bar.high >= OB.low`(任意触及 cluster 范围)
**进入 VALIDATED**:在 TESTED 后 N 根 bar 内,价格沿原 OB 方向移动 ≥ continuation_pct(类似 Displacement state machine)
**进入 MITIGATED**:`bar 触及反向边界`(bullish: `bar.low <= OB.low`;bearish: `bar.high >= OB.high`)
**进入 BROKEN**:`bar.close 反向穿过 OB`(bullish: `bar.close < OB.low`)

VALIDATED 是 Phase 6 Entry Model 的目标 state(说明这条 OB 是真有效 setup)。

### 3.6 Quality flags 计算

| Flag | 计算方式 | 谁填 |
|---|---|---|
| `htf_aligned` | None(Phase 7 backfill) | Phase 7 Bias 引擎 |
| `at_htf_pda` | None(Phase 5 backfill) | Phase 5 Confluence 引擎 |
| `in_killzone` | None(Phase 5 backfill) | Phase 5 时间引擎 |
| `displacement_left_fvg` | 检查 displacement_bar 是否触发 FVG(同帧 FVGDetector 调用) | OB detector inline |
| `sweep_strength` | sweep 价格距离(`abs(swept_swing - cluster_first.high)`)| OB detector inline(reversal_ob)|
| `displacement_size_atr_multiple` | `displacement_bar.range / ATR14` | OB detector inline(信息性)|

---

## 4. Edge cases 清单(28 条,驱动单测)

### Cluster 识别(8)
1. Single-K cluster(最常见):displacement 前正好 1 根反向 K → cluster_size=1
2. 5-K cluster:连续 5 根 down-close → bullish OB cluster
3. cluster 中间夹 1 根同向 K → cluster 在该处截断,只取后段
4. cluster 中间夹 doji → cluster 截断(Decision #21 严格)
5. cluster 长度超过 cluster_max_size(默认 5)→ 只取最后 N 根
6. 数据窗起点正好是 cluster 第一根 → cluster 完整,正常 emit
7. 数据窗起点截断 cluster → 标 quality flag `cluster_truncated=True`,仍 emit
8. displacement 前没有反向 K(直接同向连续)→ 不形成 OB

### Displacement 接口(6)
9. displacement detector 返回 None(没 close-through)→ 不形成 OB
10. displacement state = DETECTED(还没 validated)→ OB 仍 emit,记录 displacement_id,后续 displacement 转 FADED 时 OB 标 quality flag(Phase 5/6 决定是否过滤)
11. displacement 跨 session-break → displacement detector 返回 None(默认排除),OB 不形成
12. displacement bar 是数据窗末尾 → displacement state DETECTED,OB emit
13. displacement bar.close 等于 cluster_last.open → 严格 `>` / `<`,不触发
14. displacement bar 是大 wick(大 range / 小 body)→ 仍 emit(Decision #21 不加 size 阈值)

### Sweep 检测(reversal_ob, 5)
15. cluster 前 lookback 内有 swing low 被穿(bullish 场景)→ formation_type=REVERSAL
16. cluster 前 lookback 内无 swing 被穿 → formation_type=CONTINUATION
17. swing 被穿但价格立即继续穿(没反转 form cluster)→ 不算有效 sweep,formation_type=CONTINUATION
18. lookback 边界:lookback=30 时第 31 根之前的 sweep 不算
19. swing 检测 3-bar pivot 算法:high[i] > high[i-1] AND high[i] > high[i+1] = bearish swing high

### State machine(8)
20. ACTIVE → TESTED:bar.low touches OB.high 但没穿 OB.low → TESTED
21. ACTIVE → MITIGATED:bar.low ≤ OB.low(bullish)→ 跳过 TESTED
22. TESTED → VALIDATED:retest 后 3 根 bar 同向延续 ≥ 50%
23. TESTED → BROKEN:bar.close < OB.low(bullish)→ 失效
24. MITIGATED 终态:不再转其他 state
25. BROKEN 终态
26. VALIDATED 后价格继续走:不回 BROKEN(VALIDATED 是终态 — 信号已发出)
27. ACTIVE 直接 BROKEN(罕见,没 retest 直接破)→ 标 quality flag `unusual_break=True`
28. 同一根 bar 同时满足 TESTED + BROKEN(spike 行为)→ 优先 BROKEN(close 决定)

### 通用(1)
29. ATR 不可用(前 14 根)→ `displacement_size_atr_multiple = None`,OB 仍 emit

---

## 5. 模块布局

```
src/ict_trader/pda_engine/
  _geometry.py          # 已建 (displacement design §5)
  displacement.py       # 已建 (displacement design §5)
  order_block.py        # 本 doc — Pydantic 模型 + OrderBlockDetector
  models.py             # 已有, 加 OBFormationType / OBState 等 enum
  base.py               # 已有 PDAInputError + Direction
```

`OrderBlockDetector` 持有 `DisplacementDetector` 实例(组合关系,不继承)。

---

## 6. 测试矩阵

### 6.1 Unit(目标 30 case,对应 §4)

每条 edge case 一个测试。测试结构借鉴 `tests/unit/pda/test_fvg.py`:
- `_bar()` helper 构造 Candle
- `_setup_bullish_ob_series()` / `_setup_bearish_ob_series()` 模板序列
- 每 case 用最小输入(3-10 根 bar)

### 6.2 集成测试(OB ↔ Displacement)

- `test_ob_calls_displacement_detector_correctly`:OB detector 调用 disp.find_after() 时传入正确的 anchor_resolver,验证结果
- `test_ob_displacement_id_links`:OB.displacement_id 必须等于 disp 返回的 Displacement.id
- `test_ob_displacement_state_propagation`:displacement state DETECTED → VALIDATED,OB 不变;displacement state FADED,OB 标 quality flag

### 6.3 Pine benchmark(LuxAlgo SMC)

- 等 Patrick 在 TV 加载 LuxAlgo SMC + 我做 +ts label fork 暴露 OB 时间戳
- 跑 `tools/pine_benchmark_compare.py` 改造的 `pine_benchmark_compare_ob.py`(或加 OB 模式)
- 硬闸 alignment ≥ 70%
- 数据窗:MNQ1! 5m × 500 bars(与 FVG benchmark 同口径)

### 6.4 Sanity check(L4 demo)

- L4 demo `tools/fvg_l4_demo.py` 加 OB 接入分支(或新建 `tools/ob_l4_demo.py`)
- 每条 OB → BrokerAdapter `Order` 映射(entry=MT,SL=外极值+2 ticks,TP=1:2 RR)
- 7+ eligible(ACTIVE/TESTED)OB → valid Order 通过

---

## 7. 性能预算

- 单根 K 线检测 < 5ms(包含 cluster 反推 + displacement 调用 + sweep 简化)
- 500 bars 批量 scan < 200ms
- displacement detector 调用是 hot path — find_after 内部 lookahead ≤ 5

---

## 8. Out-of-bounds(Phase 3 不做)

- ❌ `nullified` 状态(Lec 14 RB tap-back)— Phase 9 处理
- ❌ `formed` 候选状态(Q4 简化,emit 即 active)
- ❌ Validated OB / Mitigation Block / Rejection Block / Reclaimed OB / Vacuum Block — tier2 / Phase 9
- ❌ 真版 LiquiditySweepDetector — Phase 4
- ❌ 真版 CISDDetector — Phase 4
- ❌ Killzone / HTF 自动填 — Phase 5/7
- ❌ Pine 投影(写 OB Pine 指标)— ADR-004 "TV 非生产路径"
- ❌ 实时增量 detector — Phase 5 wires

---

## 9. Acceptance(Phase 3.OB 子 DoD)

- 30+ unit tests 100% pass
- 集成测试 OB ↔ Displacement 全过(§6.2)
- Pine benchmark alignment ≥ 70%(LuxAlgo SMC,§6.3)
- L4 demo 跑通,7+ eligible OB → valid Order(§6.4)
- mypy --strict 无 error
- ruff check 无 warning
- 性能预算达标(§7)
- design doc(本 doc) `/review` 等价路径(诊断 v3 + 本 doc 已 cover)

---

## 10. 决策点清单(开发前 final check)

| # | 决策 | 当前定 |
|---|---|---|
| D1 | `cluster_max_size` 默认 | **5**(yaml v1.1)|
| D2 | sweep `lookback` bars | **30**(经验起始)|
| D3 | swing pivot 算法(简化版)| **3-bar swing** (`high[i] > high[i±1]`)|
| D4 | TESTED → VALIDATED 阈值 | 沿用 displacement 的 `validation_lookahead=3 / continuation_pct=0.5` |
| D5 | open_entry_offset_ticks 默认 | **3**(yaml v1.1,Phase 6 Entry SOP 用)|
| D6 | sl_buffer_ticks 默认 | **2**(yaml v1.1,Phase 6 Entry SOP 用)|
| D7 | reversal vs continuation 区分关键 | **sweep 是否存在**(§3.3 简化版判定)|
| D8 | doji-cluster 处理 | **截断**(Decision #21 严格,不算 cluster 一部分)|

D1-D3 默认值会在 Pine benchmark 验证后微调。

---

## 11. L4 接入视角

### 11.1 OB 在 Top-Down 链条的位置

```
HTF Bias (Phase 7)
  ↓
HTF PDA Detection SOP (Phase 5)
  ↓ (识别 HTF OB / FVG / Breaker)
Confluence Engine (Phase 5)
  ↓ (打分: HTF aligned + Killzone + sweep strength + ...)
Entry Model (Phase 6: Unicorn / 2022 / OTE)
  ↓ (用 LTF OB 触发入场)
Risk Manager (Phase 10)
  ↓
BrokerAdapter (Phase 1/3)
  ↓
Order
```

### 11.2 输出给谁消费

| Consumer | 用什么字段 | 何时 |
|---|---|---|
| Phase 5 HTF_PDA_DETECTION_SOP | OrderBlock 全字段 + state | 每 NEW_BAR_CLOSED |
| Phase 5 Confluence Engine | mt / state / quality flags | 计算入场点 confluence 分 |
| Phase 6 Unicorn Entry | OB + Breaker overlap 检测 | trigger validation |
| Phase 6 OTE Entry | mt / displacement_size_atr_multiple | OTE zone 锚定 |
| Phase 10 Risk Manager | high / low / mt / open_entry_price / cluster_last_open | SL/TP 计算 |

### 11.3 Phase 3 L4 闭环(Day 6)

`tools/fvg_l4_demo.py` 已经验证 FVG → Order 的 schema bridge。Day 6 加:

```python
def _build_order_from_ob(ob: OrderBlock) -> Order:
    """OB → BrokerAdapter Order. Phase 6 Unicorn Entry 会按更复杂规则替代."""
    side = OrderSide.BUY if ob.direction == Direction.BULLISH else OrderSide.SELL
    entry = ob.mt  # MT entry mode (default)
    sl_buffer = Decimal("0.50")  # 2 ticks for MNQ
    if ob.direction == Direction.BULLISH:
        sl = ob.low - sl_buffer
        tp = entry + (entry - sl) * Decimal(2)  # 1:2 RR
    else:
        sl = ob.high + sl_buffer
        tp = entry - (sl - entry) * Decimal(2)
    return Order(
        symbol=ob.symbol,
        side=side,
        order_type=OrderType.LIMIT,
        qty=Decimal(1),
        limit_price=entry,
        sl_price=sl,
        tp_price=tp,
    )
```

L4 acceptance:eligible(ACTIVE / TESTED)OBs ≥ 5 个 → 全部映射成 valid Order,7/7 通过率(类比 FVG)。

### 11.4 Event 化(Phase 5 包装)

- Phase 3 OB detector 是纯函数:`scan_closed_bars(bars) -> list[OrderBlock]`,**不 emit event**
- Phase 5 SOP 包装:`OB_FORMED` event(`events.yaml` 已注册);Phase 5 SOP 调 detector 后对比旧 state,emit `OB_TESTED` / `OB_VALIDATED` / `OB_BROKEN`
- 同 FVG 处理(Phase 2 design doc v4 §12.4)

---

## 12. 动手前的 gate(Day 2-6 实施顺序)

D1-D8 定调后,按顺序实施:

**Day 2**(Displacement 先做,OB 调它)
1. `pda_engine/_geometry.py::crosses_candle_open()` + 2 测试
2. `pda_engine/displacement.py` Pydantic 模型 + DisplacementDetector + 15 测试
3. mypy / ruff 全过

**Day 3-4**(OB 主实现)
4. `pda_engine/order_block.py` Pydantic 模型(OrderBlock + OBState + OBFormationType)
5. `OrderBlockDetector` _find_cluster + _has_sweep_before + scan_closed_bars
6. State machine 转换
7. Quality flag 填(displacement_left_fvg 调 FVGDetector)

**Day 5**(测试 + Pine benchmark)
8. 30 unit tests + 集成测试 OB ↔ Displacement
9. LuxAlgo SMC Pine fork(等 Patrick 在 TV 加载)
10. `tools/pine_benchmark_compare.py` 改造支持 OB 模式
11. 跑 benchmark,目标 ≥ 70% alignment

**Day 6**(L4 demo + 收口)
12. `tools/fvg_l4_demo.py` 加 OB 分支(或独立 `ob_l4_demo.py`)
13. 跑 L4 验证 schema bridge
14. commit + Decision #24 留痕(Phase 3.OB 完成 + Phase 3.Breaker 启动)

---

## 13. Patrick 视觉 sanity check(软 gate)

L4 demo 输出后,Patrick 看一份 6 TF HTML(类比 Phase 2 viz_pda)— 重点看:
- 真 reversal_ob 是否都被识别(图上"扫流后反向"位置)
- continuation_ob 是否被合理识别(趋势内)
- 有无明显误识别(显然不是 OB 的位置)

这是 Phase 3.OB 收口的最后软 gate(类比 Phase 2 视觉 sanity check)。

---

## 版本历史

- v1 (2026-04-26): 初版,Day 1 Phase 3 启动产物
