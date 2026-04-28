# Design: Order Block Detector (Phase 3)

**Status**: v2 — Patrick 2026-04-27 整改(reversal/continuation 分类延后 + state machine 简化 + sweep 改 quality flag + 架构级 quality flag 填充时序)
**Date**: 2026-04-27 (v2);2026-04-26 (v1)
**Scope**: Phase 3 任务 #3(IMPLEMENTATION_PLAN v1.4)
**L2 source**: `knowledge/concepts/pda/order_block.yaml` v1.2 + `knowledge/concepts/structure/cisd.yaml` + `knowledge/concepts/structure/displacement.yaml` v1.2
**Conflict refs**: #005 (OB ↔ CISD 二元论 lock), #019 (OB validation lock), **#019-r1** (reversal/continuation 分类修订 lock), #022 (Displacement 纯几何 lock)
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
from pydantic import BaseModel, Field, computed_field, model_validator

from .displacement import Direction  # 复用


class OBFormationType(StrEnum):
    UNCLASSIFIED = "unclassified"   # Phase 3 默认 — Phase 4 MSS 上线后回填
    REVERSAL = "reversal"           # Phase 4 回填(displacement 反向 LTF 趋势)
    CONTINUATION = "continuation"   # Phase 4 回填(displacement 同向 LTF 趋势)


class OBState(StrEnum):
    ACTIVE    = "active"      # 形成即 active(emit 默认)
    TESTED    = "tested"      # 价格回踩到 OB 区间
    VALIDATED = "validated"   # 回踩后反应延续(entry 候选,Phase 6 用)
    BROKEN    = "broken"      # 实体收盘反向穿越 OB,失效

    # Phase 3 不实现:
    # MITIGATED — 真正的 OB 消化判定移到 Phase 5/6(用 OB.state + age 判断)
    # NULLIFIED — Phase 9 Lec 14 RB tap-back 处理


class OrderBlock(BaseModel):
    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: Direction              # bullish / bearish

    # Phase 3 默认 UNCLASSIFIED;Phase 4 MSS detector 上线后按 displacement 方向 vs LTF 趋势回填
    formation_type: OBFormationType = OBFormationType.UNCLASSIFIED

    # OB 几何 = cluster 边界
    cluster_first_ts: datetime        # cluster 第一根反向 K 的 ts
    cluster_last_ts: datetime         # cluster 最后一根反向 K 的 ts
    cluster_size: int                 # 多少根反向 K (1-N)

    high: Decimal                     # max(所有 cluster K 的 high)
    low: Decimal                      # min(所有 cluster K 的 low)
    cluster_last_open: Decimal        # cluster 最后一根 K 的 open (= displacement anchor)

    # 关联事件
    # 注:swept_liquidity_before=False 时 sweep_ts 与 sweep_swing_price 必须均为 None(validator 强制)
    sweep_ts: datetime | None = None       # liquidity sweep 触发 ts (无 sweep 时 None)
    sweep_swing_price: Decimal | None = None   # 被扫的 swing 极值
    displacement_id: UUID             # 关联 Displacement.id (Phase 3 detector 集成)
    displacement_bar_ts: datetime
    displacement_bar_close: Decimal

    state: OBState = OBState.ACTIVE
    state_history: list[tuple[OBState, datetime]] = []

    # Quality flags (Decision #21, 不影响 emit)
    # 消费方约定 (§3.8 架构级 convention):None = 未知 (尚未由对应 phase 回填),不可当 False 处理
    htf_aligned: bool | None = None        # Phase 7 Bias 填
    at_htf_pda: bool | None = None         # Phase 5 Confluence 填
    in_killzone: bool | None = None        # Phase 5 时间引擎填
    displacement_left_fvg: bool | None = None  # 同帧 FVG detector 检查
    swept_liquidity_before: bool = False   # quality flag (Phase 3 简化检测;True 时 sweep_ts/sweep_swing_price 必有值)
    displacement_size_atr_multiple: Decimal | None = None  # 信息性

    # cluster + state machine quality flags
    cluster_truncated_at_data_start: bool = False  # cluster 反推到数据窗起点 (§3.2)
    had_stop_hunt_through_ob: bool = False         # bar 穿底但 close 收回 (§3.5 stop hunt)

    @model_validator(mode='after')
    def _validate_sweep_consistency(self) -> 'OrderBlock':
        """整改 4: swept_liquidity_before 与 sweep_ts/sweep_swing_price 必须语义一致."""
        if self.swept_liquidity_before:
            if self.sweep_ts is None or self.sweep_swing_price is None:
                raise ValueError(
                    "swept_liquidity_before=True requires sweep_ts and sweep_swing_price"
                )
        else:
            if self.sweep_ts is not None or self.sweep_swing_price is not None:
                raise ValueError(
                    "swept_liquidity_before=False forbids sweep_ts/sweep_swing_price"
                )
        return self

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
- `formation_type` Phase 3 默认 **UNCLASSIFIED**,Phase 4 MSS detector 上线后回填
- 不可在 Phase 3 内变更(emit 即 UNCLASSIFIED,直到 Phase 4 回填一次性切到 reversal/continuation)
- 没有 `formed` state(Q4 简化:emit 即 active);没有 `mitigated`(整改 3 删除,移到 Phase 5/6 用 state+age 判断);没有 `nullified`(Q5 延后,Phase 9)
- Pydantic validator 保证 `swept_liquidity_before` ↔ `sweep_ts`/`sweep_swing_price` 语义一致

---

## 3. 检测算法

### 3.1 主流程(逐 bar 扫描)

```
对每根已闭合 bar K[i] (从 i=1 起):
  1. 检查 K[i] 是否构成有效 displacement (call DisplacementDetector)
     候选 anchor = 之前的 反向 K cluster
  2. 若 displacement 触发 → 反推识别 cluster (§3.2)
  3. 检查 sweep 是否前置 (§3.3) — 仅作 quality flag swept_liquidity_before,不影响 formation_type
  4. emit OrderBlock (state = ACTIVE,formation_type = UNCLASSIFIED)
  5. 后续 bar 推进 state machine (§3.5)
```

**关键不变量**:OB 的 `cluster_last_ts < displacement_bar_ts`,严格时序。

### 3.2 Cluster 识别算法

给定 displacement bar `K[i]`,反向追溯 cluster。整改 2:返回 `ClusterResult` NamedTuple,显式标记 `truncated_at_data_start`。

```python
from typing import NamedTuple


class ClusterResult(NamedTuple):
    first_idx: int
    last_idx: int
    cluster_K_list: list[tuple[int, Candle]]
    truncated_at_data_start: bool   # 反推到 j=0 仍未自然 break (数据窗边缘)


def _find_cluster(
    bars: list[Candle],
    displacement_idx: int,
    direction: Direction,
    cluster_max_size: int = 5,
) -> ClusterResult | None:
    """Walk backwards from displacement_bar to find consecutive
    opposing-close candles.

    For bullish OB (direction=BULLISH, displacement = up):
        opposing close = close < open (down-close)
    For bearish OB (direction=BEARISH, displacement = down):
        opposing close = close > open (up-close)

    Natural break conditions:
        (a) hit a same-direction-close candle
        (b) hit a doji (close == open) — Decision #21 严格排除
        (c) cluster_size >= cluster_max_size (default 5)

    若 loop 走到 bars[0] 仍没触发任一 break 条件 → cluster 被数据窗截断,
    返回时设 truncated_at_data_start=True (作 quality flag,仍 emit OB)。
    """
    cluster_K_list: list[tuple[int, Candle]] = []
    natural_break = False

    for j in range(displacement_idx - 1, -1, -1):
        K = bars[j]
        if direction == Direction.BULLISH:
            is_opposing = K.close < K.open
        else:
            is_opposing = K.close > K.open

        # Doji exclusion (Decision #21)
        if K.close == K.open:
            natural_break = True
            break
        # Same-direction K break
        if not is_opposing:
            natural_break = True
            break

        cluster_K_list.insert(0, (j, K))

        if len(cluster_K_list) >= cluster_max_size:
            natural_break = True
            break

    if not cluster_K_list:
        return None

    # If loop completed (j hit 0) without setting natural_break, cluster was truncated
    truncated = not natural_break

    return ClusterResult(
        first_idx=cluster_K_list[0][0],
        last_idx=cluster_K_list[-1][0],
        cluster_K_list=cluster_K_list,
        truncated_at_data_start=truncated,
    )
```

**注意**:cluster 必须**全部连续**反向 K — 中间夹一根同向 K 就 break。`truncated_at_data_start` 写入 OrderBlock 同名 quality flag(§3.6)。

### 3.3 Sweep 检测(quality flag,不影响 formation_type)

Phase 3 OB detector **不依赖 sweep 区分 reversal/continuation**(Patrick 2026-04-27 决策,见 conflicts.md #019-r1)。
Sweep 检测仅用于填 quality flag `swept_liquidity_before: bool`。

```python
def _has_sweep_before(
    bars: list[Candle],
    cluster_first_idx: int,
    direction: Direction,
    lookback: int = 30,
) -> tuple[bool, datetime | None, Decimal | None]:
    """简化 sweep 检测: cluster 前 lookback 根 bar 内是否有 swing H/L 被穿过.

    Phase 3 简化算法 (Phase 4 LiquiditySweepDetector 上线后切真版):
      1. 在 cluster 前 lookback 根 bar 找 3-bar swing pivots
      2. 检查任一 pivot 是否在 cluster 之前被 K.low (bullish) / K.high (bearish) 穿越
      3. 返回 (有无 sweep, sweep 触发 ts, 被扫的 swing 价位)

    返回 (False, None, None) 表示无 sweep 前置;
    返回 (True, sweep_ts, swing_price) 表示有 sweep,写入 OB 对应字段。
    """
    # ... ~30 行实现
```

**Phase 3 简化版 vs 真版差异**:
- 简化版只看价格穿越 swing pivot;真版还要看流动性"质量"(等量积累、tap-and-reject pattern 等)
- Phase 4 上线 LiquiditySweepDetector 后,本函数替换为调用真 detector
- 简化版可能漏识别复杂 sweep(如 sweep-and-reverse-twice);Phase 3 PILOT 接受这个精度

**与 v1 的语义差异**:v1 用 `_has_sweep_before` 决定 `formation_type`(REVERSAL / CONTINUATION),v2 改为只填 `swept_liquidity_before` quality flag,`formation_type` 在 Phase 3 永远是 UNCLASSIFIED,Phase 4 MSS detector 上线后按 displacement 方向 vs LTF 趋势回填(§3.7)。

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

### 3.5 OB 状态机(Phase 3 简化版)

整改 3:**删除 MITIGATED 状态**(Patrick 2026-04-27 决策)。原因:`bar.low ≤ OB.low → MITIGATED` 把 stop hunt 误标——bar 穿底但 close 反弹回 OB 内是 ICT 视角的 stop hunt(应保留 TESTED),不是"OB 完全消化"。真正的 OB 消化判定移到 Phase 5/6,用 `OB.state + age` 判断("老 OB 还在 TESTED 没转 VALIDATED 也没转 BROKEN" = 已消化)。

```
ACTIVE    ──价格触及 [OB.low, OB.high]──> TESTED
ACTIVE    ──实体收盘反向穿越 OB────────> BROKEN  (rare, 无 retest 直接破)
TESTED    ──价格沿 OB 方向延续 ≥ continuation_pct──> VALIDATED
TESTED    ──实体收盘反向穿越 OB────────> BROKEN
```

**进入 TESTED**:`bar.low ≤ OB.high AND bar.high ≥ OB.low`(任意触及 cluster 范围内)

**进入 VALIDATED**:在 TESTED 后 N 根 bar(默认 N=3)内,价格沿原 OB 方向延续 ≥ `continuation_pct`(默认 50%)。N / continuation_pct 沿用 displacement.yaml 默认。

**进入 BROKEN**:
- bullish OB:`bar.close < OB.low`
- bearish OB:`bar.close > OB.high`

**终态**:VALIDATED / BROKEN(均不再转换)

**注**:Phase 3 不实现 MITIGATED 状态。
- 触及 OB 底部不立即标 MITIGATED(避免误判 stop hunt)
- 真正的 OB 消化判定 = `OB.state == TESTED` + age 超过 N 根 bar 仍未 VALIDATED 也未 BROKEN
- Phase 5 Confluence 引擎 / Phase 6 Entry SOP 自己根据上述判据过滤老 OB
- Phase 4+ 如需精确 MITIGATED 状态,补 ADR-005 单独决策

**特殊场景**:
- bar 穿到 OB.low 之下但 close 反弹回 OB 内(stop hunt)→ 保持 TESTED,quality flag `had_stop_hunt_through_ob = True`
- 一根 bar 同时满足 TESTED + BROKEN(open 在 OB 内,close 反向穿越)→ 优先 BROKEN(close 决定)

VALIDATED 是 Phase 6 Entry Model 的目标 state(说明这条 OB 是真有效 setup)。

### 3.6 Quality flags 计算

| Flag | 计算方式 | 谁填 |
|---|---|---|
| `htf_aligned` | None(Phase 7 backfill) | Phase 7 Bias 引擎 |
| `at_htf_pda` | None(Phase 5 backfill) | Phase 5 Confluence 引擎 |
| `in_killzone` | None(Phase 5 backfill) | Phase 5 时间引擎 |
| `displacement_left_fvg` | 检查 displacement_bar 是否触发 FVG(同帧 FVGDetector 调用) | OB detector inline |
| `swept_liquidity_before` | `_has_sweep_before` 返回 bool | OB detector inline |
| `displacement_size_atr_multiple` | `displacement_bar.range / ATR14` | OB detector inline(信息性) |
| `cluster_truncated_at_data_start` | `_find_cluster` 返回的 truncated_at_data_start | OB detector inline |
| `had_stop_hunt_through_ob` | bar.low < OB.low 但 bar.close ≥ OB.low(bullish);镜像 bearish | OB detector inline,state machine 推进时填 |

注:`sweep_strength`(原 v1)已删除,改为 `swept_liquidity_before` bool(整改 4)。`sweep_ts` / `sweep_swing_price` 仍保留作 Phase 5/6 confluence 计算用,与 `swept_liquidity_before` 由 Pydantic validator 强制语义一致(§2)。

### 3.7 Phase 4 formation_type 回填路径

Phase 3 emit OB 时 `formation_type=UNCLASSIFIED`。Phase 4 MSS detector 上线后,反向回填的逻辑:

```
对每个 OB.state in {ACTIVE, TESTED}:
  在 OB.displacement_bar_ts 前 N 根 bar 范围内,
  调用 MSSDetector.find_recent_structure_state(window) 判断:
    - LTF 当时是 bullish trend, OB.direction = bullish (displacement up) → CONTINUATION
    - LTF 当时是 bullish trend, OB.direction = bearish (displacement down) → REVERSAL
    - LTF 当时是 bearish trend, OB.direction = bullish (displacement up) → REVERSAL
    - LTF 当时是 bearish trend, OB.direction = bearish (displacement down) → CONTINUATION
  否则保持 UNCLASSIFIED
```

回填触发时机:Phase 4 上线后,启动时一次性扫所有 ACTIVE/TESTED OB 完成回填,之后新 emit 的 OB 在 Phase 5 NEW_BAR_CLOSED 事件管线里同步分类。

**Phase 6 Entry SOP 约束**:在 Phase 4 MSS 上线之前,Phase 6 Entry Model 不应根据 `formation_type` 区分入场策略(避免 UNCLASSIFIED 状态导致策略漂移)。Phase 4 完成后再启用差异化策略。

### 3.8 Quality flag 填充时序与消费方约定(架构级 convention)

OB 在 Phase 3 emit 时,以下字段为 None / UNCLASSIFIED / False(默认值):

| 字段 | Phase 3 默认 | 谁负责回填 | 何时回填 |
|---|---|---|---|
| `formation_type` | UNCLASSIFIED | Phase 4 MSS Detector | MSS detector 启动时一次性 + NEW_BAR_CLOSED 增量 |
| `htf_aligned` | None | Phase 7 Bias 引擎 | BIAS_UPDATED 事件 |
| `at_htf_pda` | None | Phase 5 Confluence 引擎 | NEW_BAR_CLOSED 事件 |
| `in_killzone` | None | Phase 5 时间引擎 | NEW_BAR_CLOSED 事件 |

**回填范围**:每次回填扫描所有 `state in {ACTIVE, TESTED}` 的 OB(终态 VALIDATED/BROKEN 不回填,因为已不影响后续决策)。

**消费方约定(Phase 6 Entry / Phase 10 Risk Manager 等)**:

读到 quality flag 为 None / UNCLASSIFIED 时,**按"未知"处理,不能假设 False/True 或某个具体分类**:

- ✅ 正确:`if ob.htf_aligned is True:`(显式判 True)
- ❌ 错误:`if ob.htf_aligned:`(None 会被当 False)
- ❌ 错误:`if not ob.htf_aligned:`(False 和 None 行为不同)

**显式记录在 Pydantic 字段 description 中,让消费方知道 None 是有意义的**(不是 default)。

**架构推广**:本约定适用于 Phase 3 起所有 PDA detector(Breaker / Propulsion / Unicorn / OTE),不只是 OB。Phase 3.Breaker 等后续 detector 沿用此 convention。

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

### State machine(整改 3 后:8 case)
20. ACTIVE → TESTED:bar.low touches OB.high 但没穿 OB.low → TESTED
21. ACTIVE → 仍 ACTIVE 或 TESTED(bar.low ≤ OB.low + bar.close < OB.low)→ BROKEN
    (bar 穿底但 close 反弹回 OB 内 → TESTED + had_stop_hunt_through_ob=True;见 case #28b)
22. TESTED → VALIDATED:retest 后 3 根 bar 同向延续 ≥ 50%
23. TESTED → BROKEN:bar.close < OB.low(bullish)→ 失效
~~24. MITIGATED 终态~~(整改 3 删除:Phase 3 不实现 MITIGATED 状态)
25. BROKEN 终态
26. VALIDATED 后价格继续走:不回 BROKEN(VALIDATED 是终态 — 信号已发出)
27. ACTIVE 直接 BROKEN(罕见,没 retest 直接破)→ 标 quality flag `unusual_break=True`
28. 同一根 bar 同时满足 TESTED + BROKEN(spike 行为)→ 优先 BROKEN(close 决定)
28b. bar 穿到 OB.low 之下但 close 反弹回 OB 内(bullish stop hunt)→ TESTED + had_stop_hunt_through_ob=True
     (镜像:bar 穿到 OB.high 之上但 close 回到 OB 内,bearish stop hunt → TESTED + had_stop_hunt_through_ob=True)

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

### 6.1 Unit(目标 32 case,对应 §4)

每条 edge case 一个测试。测试结构借鉴 `tests/unit/pda/test_fvg.py`:
- `_bar()` helper 构造 Candle
- `_setup_bullish_ob_series()` / `_setup_bearish_ob_series()` 模板序列
- 每 case 用最小输入(3-10 根 bar)

**整改后增删**(v1 30 → v2 32):
- **新增 T31**:cluster 反推到 `bars[0]` 仍未自然 break → emit OB,quality flag `cluster_truncated_at_data_start=True`(整改 2)
- **新增 T32**:Pydantic validator 强制 sweep 字段一致性 — `swept_liquidity_before=True` 但 `sweep_ts=None` → ValidationError;`swept_liquidity_before=False` 但 `sweep_swing_price` 有值 → ValidationError(整改 4)
- **修改 T20**:加 stop hunt 子 case
- **新增 T20b**:bar 穿底但 close 反弹 → TESTED + `had_stop_hunt_through_ob=True`(整改 3)
- **删除 T21**:ACTIVE → MITIGATED 测试(MITIGATED 状态已删除)

净增:+1(T31)+1(T32)+1(T20b)-1(T21)= **+2,共 32 case**。具体测试编号请实施时整理保持顺序。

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

- ❌ Reversal vs Continuation `formation_type` 实际分类 — Phase 4(MSS detector 上线后回填,§3.7)
- ❌ `mitigated` 状态(整改 3:Phase 3 删除,真正 OB 消化判定移到 Phase 5/6 用 state+age)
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
| D7 | reversal vs continuation 区分关键 | **Phase 3 不分类**(全部 UNCLASSIFIED),Phase 4 MSS detector 上线后按 LTF 趋势 vs displacement 方向回填(§3.7,conflicts.md #019-r1) |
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
| Phase 5 Confluence Engine | mt / state / quality flags(读时按 None=未知,§3.8) | 计算入场点 confluence 分 |
| Phase 6 Unicorn Entry | OB + Breaker overlap 检测,formation_type 必须非 UNCLASSIFIED | trigger validation |
| Phase 6 OTE Entry | mt / displacement_size_atr_multiple,显式判 None | OTE zone 锚定 |
| Phase 10 Risk Manager | high / low / mt / open_entry_price / cluster_last_open | SL/TP 计算 |

**Phase 6 Entry 的额外约束**(§3.7 重申):

```
Phase 4 MSS detector 上线之前,Phase 6 Entry SOP 不应根据 formation_type 区分入场策略
(因 Phase 3 emit 全部 UNCLASSIFIED)。Phase 4 完成后再启用差异化策略。
```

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

- 所有图上明显的 OB 形态(反向 K cluster + displacement)是否被识别
- 有无明显误识别(显然不是 OB 的位置)
- `formation_type` 全部为 `UNCLASSIFIED` 是预期行为(Phase 3 不分类,见 §3.7)

这是 Phase 3.OB 收口的最后软 gate(类比 Phase 2 视觉 sanity check)。

---

## 版本历史

- v1 (2026-04-26): 初版,Day 1 Phase 3 启动产物
- v2 (2026-04-27): Patrick OB 整体 review 整改产物
  - 整改 1(CRITICAL):reversal/continuation 分类延后 Phase 4(formation_type 默认 UNCLASSIFIED,sweep 改 quality flag)— §2/3.1/3.3/3.7/8/10/11.2/13;关联 conflicts.md #019-r1
  - 整改 2(CRITICAL):`_find_cluster` 加 `truncated_at_data_start` 显式标记,返回 NamedTuple — §2/3.2/3.6/6.1
  - 整改 3(WARNING):删除 MITIGATED 状态,Phase 5/6 用 state+age 判断;新增 `had_stop_hunt_through_ob` quality flag — §2/3.5/3.6/4/6.1
  - 整改 4(WARNING):`sweep_strength` 改为 `swept_liquidity_before` bool;Pydantic validator 强制与 sweep_ts/sweep_swing_price 一致 — §2/3.6/6.1
  - 整改 5(架构):新增 §3.8 quality flag 填充时序与消费方约定(None = 未知,显式判 True;架构推广至所有 PDA detector)


---

## ⚠️ Decision #26 战略 pivot 收口注 (2026-04-28)

**本设计文档作为 from-scratch 路径的历史产物保留**(canonical reference)。

**Decision #26 / ADR-005 后,detector 内部判据将走 Pine→Python 翻译路径**:
- 本文档定义的 schema(Pydantic / state machine / quality flags / model_validator / None convention)**保留作 Pine 翻译版的 adapter wrap 模板**
- 测试套作 black-box behavioral specs 保留
- detector 内部判据 Sprint 1.A v3 redo via Pine 翻译

**新方法论**:见 `docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`

**ICT canon primacy 仍是最高约束**(Decision #26.H):Pine 翻译版与 ICT canon 偏离时 → adapter 层修正 + `conflicts.md` 留痕。
