"""SMT Divergence Detector — ICT canonical intermarket event atom.

Per knowledge/concepts/event/smt_divergence.yaml v2.0 + atom_minimalism rule.

Pine source: NONE — Pine 社区无成熟跨市场 SMT divergence 翻译候选(主流 SMC
指标都是单 instrument 内部 divergence,非 ICT 跨市场语义)。本 detector 走
ICT canonical from-scratch 路径,只复用 LuxAlgo Pine ``swings(length)`` 翻译
产物 ``_swings.detect_swings``(已在 ``_swings.py`` 标注 LuxAlgo CC BY-NC-SA
4.0 来源),与 StructureEvent / OB / LP / Inducement detectors 共用同一
swing 识别。

------------------------------------------------------------------------------
**M2 / INN-164(2026-05-07):SMT Divergence = primary 创新极值 + secondary 未确认**

ICT canonical 定义(Index 轨,本项目主路径 NQ vs ES):

- **Bearish SMT**: primary 创 HH(``primary_b > primary_a``)而 secondary 未
  创 HH(``secondary_b ≤ secondary_a``) → smart money 在 primary 端制造假
  突破诱导多头 → 后续 primary 大概率反转下行。``direction = BEARISH``。
- **Bullish SMT**: primary 创 LL(``primary_b < primary_a``)而 secondary
  未创 LL(``secondary_b ≥ secondary_a``) → 后续 primary 大概率反转上行。
  ``direction = BULLISH``。

视觉示例(bearish SMT,NQ vs ES):

    primary (NQ):    HH₁ ─── (HL) ─── HH₂  (primary_b > primary_a)
                                       │
    secondary (ES):  HH₁ ─── (HL) ─── LH₂  (secondary_b ≤ secondary_a)
                                       │
                              divergence emit (PENDING)

**Detection algorithm**:

1. 输入两组 ``Candle``(``primary_bars``, ``secondary_bars``),要求两侧
   single-symbol single-timeframe + timeframe 一致 + 双侧 symbol 互异。
2. 双侧分别 ``detect_swings(bars, swing_length)`` → swings_high / swings_low。
3. 对每个方向(BEARISH 用 swings_high,BULLISH 用 swings_low),walk
   primary 的连续 swing 对 ``(primary_a, primary_b)``:
    a. primary 严格创新极值 — 否则 skip。
    b. 在 primary 序列内 idx ∈ (primary_a, primary_b) 找反方向 swing
       (BEARISH: 找最深的 swing low;BULLISH: 找最高的 swing high)→
       ``primary_opposing``。如缺失,skip(无 confirmation anchor)。
    c. secondary 端按 ts 配对 ``primary_a → secondary_a``、
       ``primary_b → secondary_b``,要求 ``|ts diff| / timeframe ≤
       pairing_window_bars``,且 ``secondary_b.idx > secondary_a.idx``。
    d. secondary 失败确认(BEARISH: ``secondary_b ≤ secondary_a``;
       BULLISH: ``secondary_b ≥ secondary_a``)→ emit
       ``SMTDivergence(state=PENDING)``;``pairing_offset_bars`` 内联记录。
4. PENDING → CONFIRMED 转移:walk primary bars after ``primary_b.idx``,首个
   ``bar.close`` 越过 ``primary_opposing.price``(BEARISH: ``close <`` opposing
   low;BULLISH: ``close >`` opposing high)→ CONFIRMED 终态。
5. Dedupe by ``(primary_swing_a_idx, primary_swing_b_idx, direction)`` —
   detector 内不会重复触发同一 swing pair。

**Decision #21 separation**:
    identification = swing-pair 几何 + close-through confirmation;
    quality flags(``correlation_coefficient`` / ``htf_aligned`` / ``in_killzone``)
    只用于 Phase 5+ scoring。

**Not in this module**:
    - CISD 同向 confluence(Phase 5 SOP composes)
    - HTF / killzone flags(Phase 5/7 backfill)
    - DXY / Rates 反相关轨(YAML variants 标注 detector_status: deferred)
    - ConfluenceEngine 集成(波 3 EXEC,本 issue 不做)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

from ..data_pipeline.models import Candle
from ._swings import SwingPoint, detect_swings
from .base import PDAInputError
from .models import (
    FVGDirection,
    SMTDivergence,
    SMTDivergenceState,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class SMTDivergenceConfig:
    """Detector parameters.

    - swing_length: Pine ``swings(length)`` 共享参数,与 OB / StructureEvent
      / LiquidityPool / Inducement detectors 一致(默认 10)。本 detector
      测试默认 3 以便短 bar 序列也能形成 swing。
    - pairing_window_bars: primary swing 与 secondary swing 配对的最大 bar
      距离。配对距离 = ``|primary_swing_ts - secondary_swing_ts| /
      timeframe.seconds()``(同步 timeframe 下通常等于 idx 差)。默认 5。
    """

    swing_length: int = 10
    pairing_window_bars: int = 5


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class SMTDivergenceDetector:
    """SMT Divergence event detector — Index track scope.

    Pipeline:
        1. Validate single-series invariants on both inputs + matching tf +
           distinct symbols.
        2. detect_swings(primary_bars, swing_length) /
           detect_swings(secondary_bars, swing_length).
        3. For each direction (BEARISH via swings_high / BULLISH via swings_low),
           walk consecutive primary swing pairs (primary_a, primary_b):
            a. primary strictly makes new extreme — else skip.
            b. find primary_opposing swing in (primary_a, primary_b) — else skip.
            c. pair secondary_a / secondary_b within pairing_window_bars (ts).
            d. secondary fails confirmation — emit SMTDivergence(PENDING).
        4. Walk primary bars after primary_b — first close past primary_opposing
           price → transition to CONFIRMED.
        5. Dedupe by (primary_a_idx, primary_b_idx, direction).
    """

    def __init__(self, config: SMTDivergenceConfig | None = None) -> None:
        self._config = config or SMTDivergenceConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(
        self,
        primary_bars: list[Candle],
        secondary_bars: list[Candle],
    ) -> list[SMTDivergence]:
        """Compose SMT events from primary + secondary bars.

        Args:
            primary_bars: closed bars of the market that *makes* the divergent
                extreme (typically NQ in the Index track). Must be
                single-symbol / single-timeframe.
            secondary_bars: closed bars of the market that *fails to confirm*
                (typically ES). Must be single-symbol / single-timeframe and
                share the timeframe with ``primary_bars``. Symbol must differ
                from ``primary_bars``'.

        Returns:
            list of ``SMTDivergence`` ordered by ``primary_swing_b_idx`` ASC,
            with secondary tie-break on ``primary_swing_a_idx``.
        """
        if not primary_bars or not secondary_bars:
            return []
        _assert_single_series(primary_bars, label="primary")
        _assert_single_series(secondary_bars, label="secondary")
        if primary_bars[0].timeframe != secondary_bars[0].timeframe:
            raise PDAInputError(
                f"primary timeframe {primary_bars[0].timeframe.value!r} != "
                f"secondary timeframe {secondary_bars[0].timeframe.value!r}; "
                f"SMT requires aligned timeframe"
            )
        if primary_bars[0].symbol == secondary_bars[0].symbol:
            raise PDAInputError(
                f"primary_symbol == secondary_symbol == "
                f"{primary_bars[0].symbol!r}; SMT requires distinct markets"
            )

        primary_highs, primary_lows = detect_swings(primary_bars, self._config.swing_length)
        secondary_highs, secondary_lows = detect_swings(
            secondary_bars, self._config.swing_length
        )
        if not primary_highs and not primary_lows:
            return []

        events: list[SMTDivergence] = []
        seen: set[tuple[int, int, FVGDirection]] = set()

        # BEARISH SMT — primary HH unconfirmed by secondary.
        events.extend(
            self._scan_direction(
                direction=FVGDirection.BEARISH,
                primary_swings=primary_highs,
                secondary_swings=secondary_highs,
                primary_opposing_pool=primary_lows,
                primary_bars=primary_bars,
                secondary_bars=secondary_bars,
                seen=seen,
            )
        )
        # BULLISH SMT — primary LL unconfirmed by secondary.
        events.extend(
            self._scan_direction(
                direction=FVGDirection.BULLISH,
                primary_swings=primary_lows,
                secondary_swings=secondary_lows,
                primary_opposing_pool=primary_highs,
                primary_bars=primary_bars,
                secondary_bars=secondary_bars,
                seen=seen,
            )
        )
        events.sort(key=lambda e: (e.primary_swing_b_idx, e.primary_swing_a_idx))
        return events

    # ---- internals ------------------------------------------------------

    def _scan_direction(
        self,
        *,
        direction: FVGDirection,
        primary_swings: list[SwingPoint],
        secondary_swings: list[SwingPoint],
        primary_opposing_pool: list[SwingPoint],
        primary_bars: list[Candle],
        secondary_bars: list[Candle],
        seen: set[tuple[int, int, FVGDirection]],
    ) -> list[SMTDivergence]:
        if len(primary_swings) < 2:
            return []
        out: list[SMTDivergence] = []
        for i in range(1, len(primary_swings)):
            primary_a = primary_swings[i - 1]
            primary_b = primary_swings[i]

            if not _is_new_extreme(direction, primary_a.price, primary_b.price):
                continue

            primary_opposing = _find_primary_opposing(
                direction=direction,
                pool=primary_opposing_pool,
                left_idx=primary_a.idx,
                right_idx=primary_b.idx,
            )
            if primary_opposing is None:
                continue

            paired = self._pair_secondary(
                primary_a=primary_a,
                primary_b=primary_b,
                primary_bars=primary_bars,
                secondary_bars=secondary_bars,
                secondary_swings=secondary_swings,
            )
            if paired is None:
                continue
            secondary_a, secondary_b = paired

            if _secondary_confirmed(direction, secondary_a.price, secondary_b.price):
                continue

            key = (primary_a.idx, primary_b.idx, direction)
            if key in seen:
                continue
            seen.add(key)

            divergence = self._build_divergence(
                direction=direction,
                primary_a=primary_a,
                primary_b=primary_b,
                primary_opposing=primary_opposing,
                secondary_a=secondary_a,
                secondary_b=secondary_b,
                primary_bars=primary_bars,
                secondary_bars=secondary_bars,
            )
            divergence = self._advance_to_confirmed(divergence, primary_bars)
            out.append(divergence)
        return out

    def _pair_secondary(
        self,
        *,
        primary_a: SwingPoint,
        primary_b: SwingPoint,
        primary_bars: list[Candle],
        secondary_bars: list[Candle],
        secondary_swings: list[SwingPoint],
    ) -> tuple[SwingPoint, SwingPoint] | None:
        if len(secondary_swings) < 2:
            return None
        tf_seconds = primary_bars[0].timeframe.seconds()
        window_seconds = self._config.pairing_window_bars * tf_seconds

        primary_a_ts = primary_bars[primary_a.idx].ts_utc
        primary_b_ts = primary_bars[primary_b.idx].ts_utc

        secondary_a = _closest_secondary_swing(
            primary_ts=primary_a_ts,
            secondary_swings=secondary_swings,
            secondary_bars=secondary_bars,
            window_seconds=window_seconds,
        )
        if secondary_a is None:
            return None
        # secondary_b must be a DIFFERENT swing strictly after secondary_a.
        secondary_b = _closest_secondary_swing(
            primary_ts=primary_b_ts,
            secondary_swings=secondary_swings,
            secondary_bars=secondary_bars,
            window_seconds=window_seconds,
            min_idx_exclusive=secondary_a.idx,
        )
        if secondary_b is None:
            return None
        return secondary_a, secondary_b

    def _build_divergence(
        self,
        *,
        direction: FVGDirection,
        primary_a: SwingPoint,
        primary_b: SwingPoint,
        primary_opposing: SwingPoint,
        secondary_a: SwingPoint,
        secondary_b: SwingPoint,
        primary_bars: list[Candle],
        secondary_bars: list[Candle],
    ) -> SMTDivergence:
        return SMTDivergence(
            primary_symbol=primary_bars[0].symbol,
            secondary_symbol=secondary_bars[0].symbol,
            timeframe=primary_bars[0].timeframe,
            direction=direction,
            primary_swing_a_idx=primary_a.idx,
            primary_swing_a_ts=primary_bars[primary_a.idx].ts_utc,
            primary_swing_a_price=primary_a.price,
            primary_swing_b_idx=primary_b.idx,
            primary_swing_b_ts=primary_bars[primary_b.idx].ts_utc,
            primary_swing_b_price=primary_b.price,
            secondary_swing_a_idx=secondary_a.idx,
            secondary_swing_a_ts=secondary_bars[secondary_a.idx].ts_utc,
            secondary_swing_a_price=secondary_a.price,
            secondary_swing_b_idx=secondary_b.idx,
            secondary_swing_b_ts=secondary_bars[secondary_b.idx].ts_utc,
            secondary_swing_b_price=secondary_b.price,
            primary_opposing_swing_idx=primary_opposing.idx,
            primary_opposing_swing_ts=primary_bars[primary_opposing.idx].ts_utc,
            primary_opposing_swing_price=primary_opposing.price,
            state=SMTDivergenceState.PENDING,
            state_history=[
                (SMTDivergenceState.PENDING, primary_bars[primary_b.idx].ts_utc)
            ],
            pairing_offset_bars=abs(primary_b.idx - secondary_b.idx),
        )

    def _advance_to_confirmed(
        self, divergence: SMTDivergence, primary_bars: list[Candle]
    ) -> SMTDivergence:
        """Walk primary bars after primary_b — first close past opposing → CONFIRMED.

        BEARISH (HH unconfirmed): primary close < opposing_low.price → confirmed.
        BULLISH (LL unconfirmed): primary close > opposing_high.price → confirmed.
        """
        opposing_price = divergence.primary_opposing_swing_price
        for j in range(divergence.primary_swing_b_idx + 1, len(primary_bars)):
            bar = primary_bars[j]
            if divergence.direction == FVGDirection.BEARISH:
                if bar.close < opposing_price:
                    return divergence.transition(
                        SMTDivergenceState.CONFIRMED,
                        bar.ts_utc,
                        confirmed_ts=bar.ts_utc,
                        confirmed_bar_close=bar.close,
                        confirmed_by_bar_close=True,
                        confirmed_within_n_bars=j - divergence.primary_swing_b_idx,
                    )
            else:  # BULLISH
                if bar.close > opposing_price:
                    return divergence.transition(
                        SMTDivergenceState.CONFIRMED,
                        bar.ts_utc,
                        confirmed_ts=bar.ts_utc,
                        confirmed_bar_close=bar.close,
                        confirmed_by_bar_close=True,
                        confirmed_within_n_bars=j - divergence.primary_swing_b_idx,
                    )
        return divergence


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_single_series(bars: list[Candle], *, label: str) -> None:
    symbol = bars[0].symbol
    timeframe = bars[0].timeframe
    for i, b in enumerate(bars):
        if b.symbol != symbol:
            raise PDAInputError(
                f"{label}_bars[{i}] symbol={b.symbol!r} != expected {symbol!r}"
            )
        if b.timeframe != timeframe:
            raise PDAInputError(
                f"{label}_bars[{i}] timeframe={b.timeframe.value} != "
                f"expected {timeframe.value}"
            )


def _is_new_extreme(direction: FVGDirection, price_a: Decimal, price_b: Decimal) -> bool:
    """primary_b strictly extends past primary_a in the divergent direction."""
    if direction == FVGDirection.BEARISH:
        return price_b > price_a  # new HH
    return price_b < price_a  # new LL


def _secondary_confirmed(
    direction: FVGDirection, price_a: Decimal, price_b: Decimal
) -> bool:
    """Did secondary STRICTLY make the same new extreme as primary?

    If yes → no SMT (secondary confirmed primary).
    """
    if direction == FVGDirection.BEARISH:
        return price_b > price_a  # secondary also made HH
    return price_b < price_a  # secondary also made LL


def _find_primary_opposing(
    *,
    direction: FVGDirection,
    pool: list[SwingPoint],
    left_idx: int,
    right_idx: int,
) -> SwingPoint | None:
    """Find the primary opposing swing strictly between (left_idx, right_idx).

    BEARISH: opposing = swing low → pick the LOWEST (deepest) low in the window.
    BULLISH: opposing = swing high → pick the HIGHEST (tallest) high in the window.

    Returns None if no opposing swing exists in the window.
    """
    candidates = [s for s in pool if left_idx < s.idx < right_idx]
    if not candidates:
        return None
    if direction == FVGDirection.BEARISH:
        return min(candidates, key=lambda s: s.price)
    return max(candidates, key=lambda s: s.price)


def _closest_secondary_swing(
    *,
    primary_ts: datetime,
    secondary_swings: list[SwingPoint],
    secondary_bars: list[Candle],
    window_seconds: int,
    min_idx_exclusive: int | None = None,
) -> SwingPoint | None:
    """Closest secondary swing within ts-window of primary_ts (optional idx gate)."""
    best: SwingPoint | None = None
    best_distance: float | None = None
    for s in secondary_swings:
        if min_idx_exclusive is not None and s.idx <= min_idx_exclusive:
            continue
        s_ts = secondary_bars[s.idx].ts_utc
        delta_seconds = abs((s_ts - primary_ts).total_seconds())
        if delta_seconds > window_seconds:
            continue
        if best_distance is None or delta_seconds < best_distance:
            best = s
            best_distance = delta_seconds
    return best


__all__ = [
    "SMTDivergenceConfig",
    "SMTDivergenceDetector",
]
