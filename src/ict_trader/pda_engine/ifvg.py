"""IFVG Detector — Inversion FVG formation + state machine (v3).

Per docs/design/fvg_detector.md v4 §3.4-3.6.IFVGs are spawned when a parent
FVG enters INVERTED state (body close through).IFVGs inherit the parent's
geometric bounds but flip direction (parent bullish → IFVG bearish).

**Pine source relationship** (Decision #26 / ADR-005):

twingall pinescript(`/mnt/e/ICT Trading Workshop/fvg_pine_indicator_with_ts.pinescript`)
**不显式实现 IFVG 概念** — 仅通过 `useBodies` toggle (line 33) 切换 mitigation
模式为 body-close-through;Pine 把 inversion 收敛到 mitigation 内,无 IFVG
派生 entity。**IFVG 是 ICT canonical 概念**(advanced-ict-concepts-explained.md
Ch 24 + ICT 5 Entry Models p16-20),Pine 社区罕有独立指标。

v3 处理:
- IFVG **不走 Pine→Python translation** — 没 source-of-truth Pine 指标
- IFVG **作为项目自构 derived pattern** — spawn 触发器是 parent FVG 的 INVERTED state
  (FVG detector v3 已 Pine 锚定 line 44/49,负责检测 body close-through INVERTED);
  本 detector 接收 inverted FVG → rotate 出 IFVG entity
- IFVG 几何继承 parent FVG 的 [bottom, top](direction 翻转)
- IFVG 自身 state machine(FORMED → ACTIVE → TESTED → VALIDATED / FAILED)
  是 v2 schema 资产,沿用

**间接 Pine 锚定**:IFVG 几何来源仍是 Pine line 44/49(parent FVG)+
Pine line 67-70 mitigation 扩展(useBodies=true 即 body close)。FVG.INVERTED
触发器对应 Pine `useBodies=true` 模式 + 反向穿越,通过 parent FVG 触发 IFVG spawn。

Phase 2 limitations acknowledged in design doc:
    - had_stop_hunt_before uses a simplified swing-break proxy; Phase 4
      LiquiditySweepDetector replaces it.
    - No event emission (Phase 5 SOP responsibility).
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import (
    FVG,
    IFVG,
    FVGDirection,
    FVGState,
    IFVGState,
)

logger = logging.getLogger(__name__)


@dataclass(frozen=True)
class IFVGConfig:
    """IFVG-specific knobs. Defaults per inversion_fvg.yaml parameters."""

    require_full_body_through: bool = True
    allow_wick_touch: bool = False
    stop_hunt_lookback_bars: int = 50
    displacement_multiplier: Decimal = Decimal("1.5")
    atr_period: int = 14


class IFVGDetector:
    """Given a parent FVG reaching INVERTED and the series of bars that followed,
    produces an IFVG entity and advances its state.

    Typical caller (Phase 5 SOP or PILOT script):
        fvg_detector = FVGDetector(...)
        ifvg_detector = IFVGDetector(...)
        fvgs = fvg_detector.scan_closed_bars(bars)
        ifvgs = []
        for fvg in fvgs:
            if fvg.state == FVGState.INVERTED:
                ifvg = ifvg_detector.from_inverted_fvg(fvg, bars)
                if ifvg is not None:
                    ifvgs.append(ifvg)
    """

    def __init__(self, config: IFVGConfig | None = None) -> None:
        self._config = config or IFVGConfig()

    # ---- formation ----

    def from_inverted_fvg(self, parent: FVG, bars: list[Candle]) -> IFVG | None:
        """Build an IFVG from a parent FVG that reached INVERTED.

        Returns None if parent is not in INVERTED state or the triggering
        bar cannot be located. Also advances state through all bars after
        the formation timestamp.
        """
        if parent.state != FVGState.INVERTED:
            return None

        # Find the bar that triggered inversion — last history entry.
        inv_entries = [
            (state, ts) for state, ts in parent.state_history if state == FVGState.INVERTED
        ]
        if not inv_entries:
            return None
        formed_ts = inv_entries[-1][1]

        trigger_idx: int | None = None
        for i, bar in enumerate(bars):
            if bar.ts_utc == formed_ts:
                trigger_idx = i
                break
        if trigger_idx is None:
            return None

        trigger = bars[trigger_idx]
        ifvg_direction = (
            FVGDirection.BEARISH
            if parent.direction == FVGDirection.BULLISH
            else FVGDirection.BULLISH
        )

        had_displacement = _displacement_on_invert(
            trigger,
            bars[: trigger_idx + 1],
            self._config.atr_period,
            self._config.displacement_multiplier,
        )
        had_stop_hunt = _stop_hunt_proxy(
            bars[: trigger_idx + 1],
            self._config.stop_hunt_lookback_bars,
        )

        ifvg = IFVG(
            parent_fvg_id=parent.id,
            symbol=parent.symbol,
            timeframe=parent.timeframe,
            direction=ifvg_direction,
            top=parent.top,
            bottom=parent.bottom,
            formed_ts=formed_ts,
            state=IFVGState.FORMED,
            state_history=[(IFVGState.FORMED, formed_ts)],
            had_stop_hunt_before=had_stop_hunt,
            had_displacement_on_invert=bool(had_displacement),
            in_killzone=None,
            htf_aligned=None,
        )

        # Advance state over subsequent bars.
        for bar in bars[trigger_idx + 1 :]:
            ifvg = self._advance_state(ifvg, bar)
            if ifvg.state in {IFVGState.VALIDATED, IFVGState.FAILED}:
                break

        return ifvg

    # ---- state advance ----

    def _advance_state(self, ifvg: IFVG, bar: Candle) -> IFVG:
        if ifvg.state in {IFVGState.VALIDATED, IFVGState.FAILED}:
            return ifvg

        # FORMED → ACTIVE: a bar elapses after formation without re-entering.
        if ifvg.state == IFVGState.FORMED and not _touches_zone(bar, ifvg.top, ifvg.bottom):
            return ifvg.transition(IFVGState.ACTIVE, bar.ts_utc)

        # ACTIVE → TESTED: re-entry into the zone.
        if ifvg.state == IFVGState.ACTIVE and _touches_zone(bar, ifvg.top, ifvg.bottom):
            return ifvg.transition(IFVGState.TESTED, bar.ts_utc)

        # TESTED → VALIDATED or FAILED.
        if ifvg.state == IFVGState.TESTED:
            # FAILED: body closes back through the zone in parent's direction.
            # IFVG direction is opposite of parent; failure means going against
            # IFVG direction = returning to parent direction.
            if _body_closes_against(bar, ifvg):
                return ifvg.transition(IFVGState.FAILED, bar.ts_utc)
            # VALIDATED: bar exits the zone in IFVG direction with a "strong" move.
            # Phase 2 proxy: bar range larger than zone size indicates a decisive
            # exit. Phase 4 DisplacementDetector will replace this.
            if _exits_in_direction(bar, ifvg) and (bar.high - bar.low) >= ifvg.size:
                return ifvg.transition(IFVGState.VALIDATED, bar.ts_utc)

        return ifvg


# ---------------------------------------------------------------------------
# Geometry / quality helpers
# ---------------------------------------------------------------------------


def _touches_zone(bar: Candle, top: Decimal, bottom: Decimal) -> bool:
    return bar.low <= top and bar.high >= bottom


def _body_closes_against(bar: Candle, ifvg: IFVG) -> bool:
    """Close returns to parent FVG's original direction — IFVG FAILED trigger.

    Consistent with fvg._body_closes_through: we test ``bar.close`` against
    the reverse edge, not strict body containment. Wick alone doesn't flip
    an IFVG to FAILED.
    """
    if ifvg.direction == FVGDirection.BULLISH:
        # Bullish IFVG fails when price closes below its lower edge.
        return bar.close < ifvg.bottom
    # Bearish IFVG fails when price closes above its upper edge.
    return bar.close > ifvg.top


def _exits_in_direction(bar: Candle, ifvg: IFVG) -> bool:
    """Bar closes outside the zone in the IFVG's direction."""
    if ifvg.direction == FVGDirection.BULLISH:
        return bar.close > ifvg.top
    return bar.close < ifvg.bottom


def _displacement_on_invert(
    trigger: Candle, history: list[Candle], period: int, multiplier: Decimal
) -> bool:
    """Whether the trigger bar qualifies as displacement.

    Reuses the same 1.5x ATR rule as FVG quality (conflicts #022 locked).
    """
    if len(history) < period + 1:
        return False
    window = history[-(period + 1) :]
    prev_closes = [c.close for c in window[:-1]]
    trs: list[Decimal] = []
    for i in range(1, len(window)):
        tr = max(
            window[i].high - window[i].low,
            abs(window[i].high - prev_closes[i - 1]),
            abs(window[i].low - prev_closes[i - 1]),
        )
        trs.append(tr)
    if not trs:
        return False
    atr = sum(trs, Decimal(0)) / Decimal(len(trs))
    return (trigger.high - trigger.low) >= (atr * multiplier)


def _stop_hunt_proxy(history: list[Candle], lookback: int) -> bool | None:
    """Phase 2 simplified stop-hunt proxy.

    Returns True if within the lookback window a swing high/low was briefly
    breached then rejected (wick beyond, body pulling back). This is a crude
    approximation of Liquidity Sweep; Phase 4 LiquiditySweepDetector will
    replace.

    Returns None if history is shorter than the lookback window (insufficient
    data to judge; callers should treat None as "unknown" rather than False).
    """
    if len(history) < lookback + 3:
        return None

    window = history[-(lookback + 3) :]
    # Find pivot highs/lows (3-bar local extremum). If any were raided in the
    # last 10 bars, consider it a stop hunt.
    if len(window) < 10:
        return False

    recent = window[-10:]
    # For each recent bar, check if its wick extended beyond prior 20 bars' range
    # and then body pulled back.
    prior = window[:-10]
    if not prior:
        return False
    prior_high = max(b.high for b in prior)
    prior_low = min(b.low for b in prior)

    for bar in recent:
        wicked_above = bar.high > prior_high and max(bar.open, bar.close) <= prior_high
        wicked_below = bar.low < prior_low and min(bar.open, bar.close) >= prior_low
        if wicked_above or wicked_below:
            return True
    return False


def _validate_parent(parent: FVG) -> None:
    if parent.state != FVGState.INVERTED:
        raise PDAInputError(
            f"IFVGDetector.from_inverted_fvg requires parent.state=INVERTED, "
            f"got {parent.state.value}"
        )
