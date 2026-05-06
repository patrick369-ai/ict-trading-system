"""Inducement Detector — ICT canonical event atom.

Per knowledge/concepts/event/inducement.yaml v2.0 + atom_minimalism rule.

Pine source: NONE — Pine 社区无成熟 Inducement 翻译候选(Drevax IDM /
LuxAlgo SMC Inducement 与 ICT canonical 语义有出入)。本 detector 走 ICT
canonical from-scratch 路径,只复用 LuxAlgo Pine ``swings(length)`` 翻译产物
``_swings.detect_swings``(已在 ``_swings.py`` 标注 LuxAlgo CC BY-NC-SA 4.0
来源),与 StructureEvent / OB / LP detectors 共用同一 swing 识别。

------------------------------------------------------------------------------
**M2 / INN-156(2026-05-06):Inducement = 反方向 minor swing 诱饵**

ICT canonical 定义:在已确立的 HH/HL(bullish)或 LL/LH(bearish)主结构链路
下,smart money 会在反向扫掠 true HTF liquidity 之前先制造一个反方向 minor
swing 把 retail 诱入错误方向(止损 / 顺势开反向单),其 stop pool 成为后续
反转动作的 fuel。

视觉示例(long setup):

    HH₁ - HL₁ - HH₂ - HL₂ - [induced LL] - 反转扫 BSL
                              ↑
                          Inducement

**Detection algorithm**:

1. 输入 bars + 一组 ``StructureEvent``(parent main structure)。
2. 对每个 parent ``StructureEvent``:
    a. 确定 key level — bullish parent → 该 trigger 之前最近的 swing low(HL);
       bearish parent → 该 trigger 之前最近的 swing high(LH)。
    b. 在 ``parent.trigger_bar_ts`` 之后的反方向 swing 中,挑选首个严格突破
       key level 的 swing(bullish: price < HL - min_break_ticks;bearish:
       price > LH + min_break_ticks)→ 即 Inducement candidate。
3. 发射 ``Inducement(state=PENDING)``。
4. 走 candidate 之后的 bars,首个 wick 越过 ``minor_swing_price``(bullish:
   ``bar.low < minor``;bearish:``bar.high > minor``)→ 转 SWEPT。
5. 同 ``minor_swing_idx`` 多 parent 触发时去重(保留最早 parent 的 emit)。

**Decision #21 separation**:
    identification = swing geometry(parent + key-level break);
    quality flags(``magnitude_atr`` / ``swept_within_n_bars`` /
    ``htf_aligned`` / ``in_killzone``)只用于 Phase 5+ scoring。

**Not in this module**:
    - ATR magnitude(Phase 4 ATR 计算 backfill)
    - HTF / killzone flags(Phase 5/7 backfill)
    - Confluence with subsequent same-direction MSS(Phase 5 SOP composes)
    - Pine alignment(Inducement 在 Pine 社区无成熟翻译候选,from-scratch 路径)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from ._swings import SwingPoint, detect_swings
from .base import PDAInputError
from .models import (
    FVGDirection,
    Inducement,
    InducementState,
    StructureEvent,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class InducementConfig:
    """Detector parameters.

    - swing_length: Pine ``swings(length)`` 共享参数,与 OB / StructureEvent /
      LiquidityPool detectors 一致(默认 10)。本 detector 测试默认 3 以便短
      bar 序列也能形成 swing。
    - min_break_ticks: minor swing 突破 key level 的最小绝对距离。0 = 任意严
      格突破;调高可过滤边界擦边的 marginal break。
    """

    swing_length: int = 10
    min_break_ticks: Decimal = Decimal("0")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class InducementDetector:
    """Inducement event detector.

    Pipeline:
        1. detect_swings(bars, swing_length) → (swings_high, swings_low)
        2. For each parent StructureEvent (sorted by trigger_bar_ts ASC):
            a. resolve key level (HL for bullish, LH for bearish)
            b. find first counter-direction swing AFTER trigger that
               strictly breaks the key level
            c. emit Inducement(PENDING)
        3. Walk bars after the minor swing — first wick beyond
           ``minor_swing_price`` → transition to SWEPT.
        4. Deduplicate by (minor_swing_idx, direction) — keep earliest parent.
    """

    def __init__(self, config: InducementConfig | None = None) -> None:
        self._config = config or InducementConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(
        self,
        bars: list[Candle],
        structure_events: list[StructureEvent],
    ) -> list[Inducement]:
        """Compose Inducement events from bars + parent StructureEvents.

        Args:
            bars: closed bars (single symbol/timeframe).
            structure_events: parent ``StructureEvent`` entities (typically
                from ``StructureEventDetector``). Both MSS and BOS qualify as
                parents — their ``direction`` field anchors the main move.

        Returns:
            list of ``Inducement`` ordered by ``minor_swing_idx`` ASC.
        """
        if not bars or not structure_events:
            return []
        _assert_single_series(bars)

        swings_high, swings_low = detect_swings(bars, self._config.swing_length)
        if not swings_high and not swings_low:
            return []

        ts_to_idx: dict[object, int] = {b.ts_utc: i for i, b in enumerate(bars)}

        # Process events in chronological order so duplicate (minor_swing_idx,
        # direction) keep the earliest parent.
        events_sorted = sorted(structure_events, key=lambda e: e.trigger_bar_ts)

        inducements: list[Inducement] = []
        seen: set[tuple[int, FVGDirection]] = set()

        for ev in events_sorted:
            trigger_idx = ts_to_idx.get(ev.trigger_bar_ts)
            if trigger_idx is None:
                continue

            candidate = self._find_inducement_for_event(
                ev=ev,
                trigger_idx=trigger_idx,
                bars=bars,
                swings_high=swings_high,
                swings_low=swings_low,
            )
            if candidate is None:
                continue

            key = (candidate.minor_swing_idx, candidate.direction)
            if key in seen:
                continue
            seen.add(key)

            candidate = self._advance_to_swept(candidate, bars)
            inducements.append(candidate)

        inducements.sort(key=lambda ind: ind.minor_swing_idx)
        return inducements

    # ---- internals ------------------------------------------------------

    def _find_inducement_for_event(
        self,
        *,
        ev: StructureEvent,
        trigger_idx: int,
        bars: list[Candle],
        swings_high: list[SwingPoint],
        swings_low: list[SwingPoint],
    ) -> Inducement | None:
        min_break = self._config.min_break_ticks

        if ev.direction == FVGDirection.BULLISH:
            # HL = most recent swing low BEFORE trigger_idx.
            prior = [s for s in swings_low if s.idx < trigger_idx]
            if not prior:
                return None
            key_swing = prior[-1]
            # Counter-direction (swing low) AFTER trigger that breaks HL.
            for s in swings_low:
                if s.idx <= trigger_idx:
                    continue
                if s.price < key_swing.price - min_break:
                    return self._build_inducement(
                        parent_event=ev,
                        bars=bars,
                        minor_swing_idx=s.idx,
                        minor_swing_price=s.price,
                        key_swing_idx=key_swing.idx,
                        key_swing_price=key_swing.price,
                    )
            return None

        # BEARISH parent.
        prior = [s for s in swings_high if s.idx < trigger_idx]
        if not prior:
            return None
        key_swing = prior[-1]
        for s in swings_high:
            if s.idx <= trigger_idx:
                continue
            if s.price > key_swing.price + min_break:
                return self._build_inducement(
                    parent_event=ev,
                    bars=bars,
                    minor_swing_idx=s.idx,
                    minor_swing_price=s.price,
                    key_swing_idx=key_swing.idx,
                    key_swing_price=key_swing.price,
                )
        return None

    def _build_inducement(
        self,
        *,
        parent_event: StructureEvent,
        bars: list[Candle],
        minor_swing_idx: int,
        minor_swing_price: Decimal,
        key_swing_idx: int,
        key_swing_price: Decimal,
    ) -> Inducement:
        minor_bar = bars[minor_swing_idx]
        key_bar = bars[key_swing_idx]
        return Inducement(
            parent_structure_event_id=parent_event.id,
            symbol=minor_bar.symbol,
            timeframe=minor_bar.timeframe,
            direction=parent_event.direction,
            minor_swing_idx=minor_swing_idx,
            minor_swing_ts=minor_bar.ts_utc,
            minor_swing_price=minor_swing_price,
            key_level_swing_idx=key_swing_idx,
            key_level_swing_ts=key_bar.ts_utc,
            key_level_price=key_swing_price,
            state=InducementState.PENDING,
            state_history=[(InducementState.PENDING, minor_bar.ts_utc)],
            is_below_key_level=True,  # hard rule guarantees strict break
        )

    def _advance_to_swept(
        self, inducement: Inducement, bars: list[Candle]
    ) -> Inducement:
        """Walk bars after the minor swing — first wick beyond level → SWEPT.

        BULLISH (induced LL): bar.low < minor_swing_price → swept.
        BEARISH (induced HH): bar.high > minor_swing_price → swept.

        ``swept_by_bar_close`` records whether the bar's close also crossed
        (richer info for Phase 5+ wick-only-vs-body discrimination).
        ``swept_within_n_bars`` = swept_idx - minor_swing_idx (always > 0).
        """
        for j in range(inducement.minor_swing_idx + 1, len(bars)):
            bar = bars[j]
            if inducement.direction == FVGDirection.BULLISH:
                if bar.low < inducement.minor_swing_price:
                    return inducement.transition(
                        InducementState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close < inducement.minor_swing_price,
                        swept_within_n_bars=j - inducement.minor_swing_idx,
                    )
            else:  # BEARISH
                if bar.high > inducement.minor_swing_price:
                    return inducement.transition(
                        InducementState.SWEPT,
                        bar.ts_utc,
                        swept_ts=bar.ts_utc,
                        swept_by_bar_close=bar.close > inducement.minor_swing_price,
                        swept_within_n_bars=j - inducement.minor_swing_idx,
                    )
        return inducement


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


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
