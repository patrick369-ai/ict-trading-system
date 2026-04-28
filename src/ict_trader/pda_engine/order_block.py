"""Order Block Detector v3 — Pine→Python translation from LuxAlgo ICT Concepts.

Pine source URL: https://www.tradingview.com/v/ib4uqBJx/
Pine author:     © LuxAlgo (Pine Wizard)
Pine license:    CC BY-NC-SA 4.0
                 https://creativecommons.org/licenses/by-nc-sa/4.0/

This Python translation is **derivative work** under CC BY-NC-SA 4.0:
- BY (Attribution):    LuxAlgo authored the original Pine logic
- NC (Non-Commercial): For Patrick's personal quant trading system only;
                       NOT for commercial sale / SaaS / public distribution
- SA (Share-Alike):    This Python file is also CC BY-NC-SA 4.0

If this project ever pivots to commercial use, this file MUST be rewritten
(find alternative Pine source under MIT/Apache/MPL or write from-scratch).

------------------------------------------------------------------------------
**v3 (Decision #26 / ADR-005,2026-04-29):Pine→Python via LuxAlgo ICT Concepts**

LuxAlgo 是**candle-based ICT canonical 实现**(Decision #24 悖论解除条件确认 —
LuxAlgo "ICT Concepts" ≠ LuxAlgo "SMC";后者 swing-based 与 ICT canon 不一致,
本指标用 candle-based + walk-back find lowest body K,与 ICT 教学一致)。

**LuxAlgo OB 形成判据**(Pine line ~750-840):

```pine
[top, btm] = swings(length)  // length=10 default,N-bar pivot detection

if showOB and per
    if close > top.y and not top.crossed   // BOS-like trigger:close 突破最近 swing high
        top.crossed := true
        minima = max[1]   // max = useBody ? max(close, open) : high
        maxima = min[1]   // min = useBody ? min(close, open) : low
        loc = time[1]
        for i = 1 to (n - top.x)-1                   // walk back from current to swing high
            minima := math.min(min[i], minima)        # find lowest body K
            maxima := minima == min[i] ? max[i] : maxima
            loc := minima == min[i] ? time[i] : loc
        bullish_ob.unshift(ob.new(maxima, minima, loc))  # OB top=maxima, btm=minima
```

**翻译规则(Pine → v2 schema)**:

| Pine 概念 | v2 schema 字段 | 备注 |
|---|---|---|
| OB single candle (lowest body K) | cluster_size=1, cluster_first_ts=cluster_last_ts | LuxAlgo 不用 cluster,单 K |
| useBody=true (default) | use body high/low (max/min(open,close)) | 与 LuxAlgo 默认一致 |
| top.y trigger swing high | swing_high price → 用作 displacement anchor 替代 | swing structure 触发 OB(BOS event 派生) |
| close > top.y | displacement_bar 是 close > swing_high 的 K | displacement 隐式由 swing close-through 表达 |
| element.breaker = true | OBState.BROKEN(state machine 终态) | OB → Breaker 转换 = OBState.BROKEN |

**保留 v2 schema 资产**(Decision #21/#23/#25/#26 锁定原则):

- Pydantic OrderBlock model 不变(v3 内部用 cluster_size=1 单 K 模式适配)
- State machine 4 状态(ACTIVE/TESTED/VALIDATED/BROKEN)
- Quality flags(swept_liquidity_before / cluster_truncated_at_data_start /
  had_stop_hunt_through_ob / htf_aligned / at_htf_pda / in_killzone /
  displacement_left_fvg / displacement_size_atr_multiple)— Decision #21 不作 emit gate
- formation_type 默认 UNCLASSIFIED(Decision #019-r1,Phase 4 MSS detector 回填)
- model_validator 强制 swept_liquidity_before ↔ sweep_ts/sweep_swing_price 一致
- Pine 不显式 sweep,所以 swept_liquidity_before 默认 False(Phase 4 LS detector 上线后回填真值)

**与 v2 from-scratch 实现差异点**(testing impact)**:

| 维度 | v2 from-scratch | v3 LuxAlgo 翻译 |
|---|---|---|
| Trigger | displacement_bar.close > cluster_last.open | close > swing_high (BOS-like) |
| OB candle | cluster (1-N consecutive opposing-close) | single K (walk-back find lowest body) |
| OB.high/low | max(K.high)/min(K.low) over cluster | max(o,c)/min(o,c) of single K (useBody=true) |
| Anchor for displacement | cluster_last.open | swing_high.price |
| Displacement detector dependency | required | n/a (LuxAlgo inline,生成 synthetic Displacement) |
| Sweep detection | 30-bar lookback simplified | n/a (Phase 4 LS detector 上线后回填) |
| State machine | unchanged | unchanged |

**测试 impact**:既有 32 OB 测试中,~15-20 个测试基于 v2 cluster+displacement 假设
构造,v3 LuxAlgo 触发不同 → 部分需要重新设计。test_order_block.py 同步 v3 重写。

Not in this module:
    - real LiquiditySweepDetector (Phase 4)
    - real CISDDetector (Phase 4)
    - real MSSDetector (Phase 4 — drives formation_type backfill)
    - event emission (Phase 5 SOP wraps)
    - Killzone / HTF flags (Phase 5/7 backfill)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal
from typing import NamedTuple
from uuid import uuid4

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    FVGDirection,
    OBFormationType,
    OBState,
    OrderBlock,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class OrderBlockConfig:
    """LuxAlgo ICT Concepts default parameters.

    - swing_length: Pine `length=10` default (swings() function pivot lookback)
    - use_body: Pine `useBody=true` default (use body high/low instead of wick)
    """

    swing_length: int = 10
    use_body: bool = True


# ---------------------------------------------------------------------------
# Internal types
# ---------------------------------------------------------------------------


class SwingPoint(NamedTuple):
    """Pine `top` / `btm` swing point.

    Pine line ~155-170 `swings()` function returns (top, btm) tuple with
    .y (price) / .x (bar_index) / .crossed (bool flag tracking break).
    """

    idx: int  # bar index of the swing K
    price: Decimal
    direction: FVGDirection  # BULLISH = swing high, BEARISH = swing low


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class OrderBlockDetector:
    """LuxAlgo ICT Concepts candle-based OB detector.

    Pipeline:
        1. Detect swing highs/lows via N-bar pivot (length=10 default)
        2. For each bar, check if close > most recent uncrossed swing high
           (or close < most recent uncrossed swing low) → BOS-like trigger
        3. On trigger:walk back from trigger bar to swing K, find lowest
           (highest) body K within that range → OB candle
        4. Emit OrderBlock with cluster_size=1, single K geometry
        5. Walk subsequent bars to advance state machine
    """

    def __init__(
        self,
        config: OrderBlockConfig | None = None,
        # Backwards-compat for v2 test fixtures passing displacement_config; ignored in v3.
        displacement_config: object | None = None,
    ) -> None:
        self._config = config or OrderBlockConfig()
        # displacement_config kept as parameter for v2 test fixture compatibility,
        # but LuxAlgo v3 doesn't use a separate Displacement detector.
        _ = displacement_config

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, bars: list[Candle]) -> list[OrderBlock]:
        if not bars:
            return []
        _assert_single_series(bars)

        # Step 1: detect all swings via N-bar pivot.
        swings_high, swings_low = _detect_swings(bars, self._config.swing_length)

        # Step 2: scan bars looking for swing close-through triggers.
        # Track which swings have been "crossed" to avoid double emission.
        crossed_swings: set[int] = set()  # set of swing.idx already triggered

        raw_obs: list[OrderBlock] = []
        for i in range(1, len(bars)):
            cur = bars[i]

            # Bullish OB: close > most recent uncrossed swing high above current bar.
            for swing in _find_active_swings(swings_high, i, crossed_swings):
                if cur.close > swing.price:
                    crossed_swings.add(swing.idx)
                    ob_candle_idx = _walk_back_lowest_body(
                        bars, swing.idx, i, self._config.use_body
                    )
                    if ob_candle_idx is not None:
                        ob = _emit_ob_bullish(bars, ob_candle_idx, i, self._config.use_body, swing)
                        raw_obs.append(ob)
                    break  # one OB per bar per direction

            # Bearish OB: close < most recent uncrossed swing low below current bar.
            for swing in _find_active_swings(swings_low, i, crossed_swings):
                if cur.close < swing.price:
                    crossed_swings.add(swing.idx)
                    ob_candle_idx = _walk_back_highest_body(
                        bars, swing.idx, i, self._config.use_body
                    )
                    if ob_candle_idx is not None:
                        ob = _emit_ob_bearish(bars, ob_candle_idx, i, self._config.use_body, swing)
                        raw_obs.append(ob)
                    break

        if not raw_obs:
            return []

        # Step 3: advance state machine over subsequent bars per OB.
        out: list[OrderBlock] = []
        for ob in raw_obs:
            disp_idx = _bar_index_at(bars, ob.displacement_bar_ts)
            if disp_idx is None:
                out.append(ob)
                continue
            current = ob
            for j in range(disp_idx + 1, len(bars)):
                current = self._advance_state(current, bars[j])
                if current.state in {OBState.BROKEN, OBState.VALIDATED}:
                    break
            out.append(current)
        return out

    # ---- state machine --------------------------------------------------

    def _advance_state(self, ob: OrderBlock, bar: Candle) -> OrderBlock:
        """v2 state machine retained (Decision #25 整改 3 — MITIGATED 已删).

        Transitions:
            ACTIVE → TESTED   (price wick enters [OB.low, OB.high])
            ACTIVE → BROKEN   (close-through, rare)
            TESTED → VALIDATED (close ≥ anchor + size*continuation_pct)
            TESTED → BROKEN   (close-through after retest)

        Stop hunt: wick pierces opposite edge but body closes back inside →
        state stays + had_stop_hunt_through_ob=True (monotonic).
        """
        if ob.state in {OBState.VALIDATED, OBState.BROKEN}:
            return ob

        # 1. BROKEN check first (close decisive).
        broken = bar.close < ob.low if ob.direction == FVGDirection.BULLISH else bar.close > ob.high
        if broken:
            return ob.transition(OBState.BROKEN, bar.ts_utc)

        # Stop hunt detection.
        if ob.direction == FVGDirection.BULLISH:
            stop_hunt = bar.low < ob.low and bar.close >= ob.low
        else:
            stop_hunt = bar.high > ob.high and bar.close <= ob.high

        # 2. ACTIVE → TESTED — wick enters cluster.
        if ob.state == OBState.ACTIVE and bar.low <= ob.high and bar.high >= ob.low:
            new_ob = ob.transition(OBState.TESTED, bar.ts_utc)
            if stop_hunt and not new_ob.had_stop_hunt_through_ob:
                new_ob = new_ob.model_copy(update={"had_stop_hunt_through_ob": True})
            return new_ob

        # 3. TESTED → VALIDATED — close past anchor by 50% of OB.size.
        if ob.state == OBState.TESTED:
            if stop_hunt and not ob.had_stop_hunt_through_ob:
                ob = ob.model_copy(update={"had_stop_hunt_through_ob": True})
            anchor = ob.cluster_last_open
            travelled = (
                bar.close - anchor if ob.direction == FVGDirection.BULLISH else anchor - bar.close
            )
            if travelled >= ob.size * Decimal("0.5"):
                return ob.transition(OBState.VALIDATED, bar.ts_utc)

        return ob


# ---------------------------------------------------------------------------
# Pine swings() translation
# ---------------------------------------------------------------------------


def _detect_swings(bars: list[Candle], length: int) -> tuple[list[SwingPoint], list[SwingPoint]]:
    """Pine `swings(length)` translation (line ~155-170).

    Pine logic:
        upper = ta.highest(len)
        lower = ta.lowest(len)
        os := high[len] > upper ? 0 : low[len] < lower ? 1 : os
        if os == 0 and os[1] != 0: top := swing.new(high[length], bar_index[length])
        if os == 1 and os[1] != 1: btm := swing.new(low[length], bar_index[length])

    Returns (swing_highs, swing_lows) lists of SwingPoint, ordered by idx ASC.
    """
    swings_high: list[SwingPoint] = []
    swings_low: list[SwingPoint] = []
    if len(bars) < length * 2 + 1:
        return swings_high, swings_low

    os = 0  # 0 = looking for swing high, 1 = looking for swing low (Pine convention)
    prev_os = 0
    for k in range(length, len(bars)):
        # Pine: upper = ta.highest(len) — highest of last `len` bars (including current).
        upper = max(b.high for b in bars[k - length + 1 : k + 1])
        lower = min(b.low for b in bars[k - length + 1 : k + 1])

        # Pine: os := high[len] > upper ? 0 : low[len] < lower ? 1 : os
        # Pine [len] means N bars ago,即 bars[k - length].
        if k - length >= 0:
            past_high = bars[k - length].high
            past_low = bars[k - length].low
            if past_high > upper:
                os = 0
            elif past_low < lower:
                os = 1

        # Pine: if os == 0 and os[1] != 0:emit swing high at bars[k - length]
        if os == 0 and prev_os != 0 and k - length >= 0:
            swings_high.append(
                SwingPoint(
                    idx=k - length,
                    price=bars[k - length].high,
                    direction=FVGDirection.BULLISH,
                )
            )
        if os == 1 and prev_os != 1 and k - length >= 0:
            swings_low.append(
                SwingPoint(
                    idx=k - length,
                    price=bars[k - length].low,
                    direction=FVGDirection.BEARISH,
                )
            )
        prev_os = os

    return swings_high, swings_low


def _find_active_swings(
    swings: list[SwingPoint], current_idx: int, crossed: set[int]
) -> list[SwingPoint]:
    """Yield uncrossed swings before current_idx, most-recent-first (Pine semantics)."""
    return [s for s in reversed(swings) if s.idx < current_idx and s.idx not in crossed]


# ---------------------------------------------------------------------------
# Pine walk-back find lowest/highest body K
# ---------------------------------------------------------------------------


def _walk_back_lowest_body(
    bars: list[Candle], swing_idx: int, trigger_idx: int, use_body: bool
) -> int | None:
    """Pine line ~770-783 — find lowest body K from trigger_idx-1 walking back to swing_idx+1.

    ```pine
    minima = max[1]   // bars[trigger_idx - 1] body high
    for i = 1 to (n - top.x)-1
        minima := math.min(min[i], minima)
        loc := minima == min[i] ? time[i] : loc
    ```

    Equivalent: scan range [swing_idx, trigger_idx-1] for K with lowest body bottom
    (`min(open, close)` if use_body else `low`).
    """
    if trigger_idx <= swing_idx + 1:
        return None
    best_idx = trigger_idx - 1
    best_low = _body_low(bars[best_idx], use_body)
    for k in range(trigger_idx - 1, swing_idx, -1):
        candidate = _body_low(bars[k], use_body)
        if candidate < best_low:
            best_low = candidate
            best_idx = k
    return best_idx


def _walk_back_highest_body(
    bars: list[Candle], swing_idx: int, trigger_idx: int, use_body: bool
) -> int | None:
    """Bearish mirror of `_walk_back_lowest_body` — find highest body K."""
    if trigger_idx <= swing_idx + 1:
        return None
    best_idx = trigger_idx - 1
    best_high = _body_high(bars[best_idx], use_body)
    for k in range(trigger_idx - 1, swing_idx, -1):
        candidate = _body_high(bars[k], use_body)
        if candidate > best_high:
            best_high = candidate
            best_idx = k
    return best_idx


def _body_low(bar: Candle, use_body: bool) -> Decimal:
    """Pine `min = useBody ? mn : low` where `mn = math.min(open, close)`."""
    return min(bar.open, bar.close) if use_body else bar.low


def _body_high(bar: Candle, use_body: bool) -> Decimal:
    """Pine `max = useBody ? mx : high` where `mx = math.max(open, close)`."""
    return max(bar.open, bar.close) if use_body else bar.high


# ---------------------------------------------------------------------------
# Emit OB (single-K mode adapted to v2 schema)
# ---------------------------------------------------------------------------


def _emit_ob_bullish(
    bars: list[Candle],
    ob_candle_idx: int,
    trigger_idx: int,
    use_body: bool,
    swing: SwingPoint,
) -> OrderBlock:
    """Build bullish OrderBlock from LuxAlgo single-K identification.

    v2 schema mapping (Decision #26 schema-retained):
        - cluster_size = 1 (LuxAlgo single K)
        - cluster_first_ts == cluster_last_ts (single K)
        - high = max(open, close) of OB candle (when use_body=True)
        - low = min(open, close) of OB candle
        - cluster_last_open = OB candle's open (= displacement anchor in v2 sense)
        - displacement_bar_ts = trigger bar ts (close > swing_high)
        - displacement_bar_close = trigger bar close
        - displacement_id = synthetic uuid (LuxAlgo inline,no separate Displacement entity)
        - swept_liquidity_before = False (LuxAlgo doesn't detect sweep separately;
          Phase 4 LiquiditySweepDetector backfills)
        - cluster_truncated_at_data_start = (ob_candle_idx == 0)
        - formation_type = UNCLASSIFIED (Phase 4 MSS detector backfills via
          Decision #019-r1 BOS/MSS-context backfill logic)
    """
    ob_bar = bars[ob_candle_idx]
    trigger_bar = bars[trigger_idx]

    return OrderBlock(
        symbol=ob_bar.symbol,
        timeframe=ob_bar.timeframe,
        direction=FVGDirection.BULLISH,
        formation_type=OBFormationType.UNCLASSIFIED,
        cluster_first_ts=ob_bar.ts_utc,
        cluster_last_ts=ob_bar.ts_utc,
        cluster_size=1,
        high=_body_high(ob_bar, use_body),
        low=_body_low(ob_bar, use_body),
        cluster_last_open=ob_bar.open,
        displacement_id=uuid4(),
        displacement_bar_ts=trigger_bar.ts_utc,
        displacement_bar_close=trigger_bar.close,
        state=OBState.ACTIVE,
        state_history=[(OBState.ACTIVE, trigger_bar.ts_utc)],
        # Quality flags — LuxAlgo doesn't fill these; Phase 4/5/7 backfill.
        swept_liquidity_before=False,
        sweep_ts=None,
        sweep_swing_price=None,
        cluster_truncated_at_data_start=(ob_candle_idx == 0),
    )


def _emit_ob_bearish(
    bars: list[Candle],
    ob_candle_idx: int,
    trigger_idx: int,
    use_body: bool,
    swing: SwingPoint,
) -> OrderBlock:
    """Build bearish OrderBlock — mirror of `_emit_ob_bullish`."""
    ob_bar = bars[ob_candle_idx]
    trigger_bar = bars[trigger_idx]

    return OrderBlock(
        symbol=ob_bar.symbol,
        timeframe=ob_bar.timeframe,
        direction=FVGDirection.BEARISH,
        formation_type=OBFormationType.UNCLASSIFIED,
        cluster_first_ts=ob_bar.ts_utc,
        cluster_last_ts=ob_bar.ts_utc,
        cluster_size=1,
        high=_body_high(ob_bar, use_body),
        low=_body_low(ob_bar, use_body),
        cluster_last_open=ob_bar.open,
        displacement_id=uuid4(),
        displacement_bar_ts=trigger_bar.ts_utc,
        displacement_bar_close=trigger_bar.close,
        state=OBState.ACTIVE,
        state_history=[(OBState.ACTIVE, trigger_bar.ts_utc)],
        swept_liquidity_before=False,
        sweep_ts=None,
        sweep_swing_price=None,
        cluster_truncated_at_data_start=(ob_candle_idx == 0),
    )


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _bar_index_at(bars: list[Candle], ts: object) -> int | None:
    for idx, b in enumerate(bars):
        if b.ts_utc == ts:
            return idx
    return None


def _assert_single_series(bars: list[Candle]) -> None:
    symbol = bars[0].symbol
    timeframe = bars[0].timeframe
    for i, b in enumerate(bars):
        if b.symbol != symbol:
            raise PDAInputError(f"bars[{i}] symbol={b.symbol!r} != expected {symbol!r}")
        if b.timeframe != timeframe:
            raise PDAInputError(
                f"bars[{i}] timeframe={b.timeframe.value} != expected {timeframe.value}"
            )
