"""Unicorn Entry Model — v0 (Sprint 3.3.A).

ICT Unicorn = Breaker Block + FVG geometric overlap, retested as entry zone.

SOP source: ``knowledge/sops/entry/unicorn.yaml`` (7-step detection_sequence).
ICT canonical: ICT 5 Entry Models p10-15 + Advanced ICT Concepts Ch 22.

v0 contract (per Patrick 2026-04-29 lock — Sprint 3.3 ARMED-only emit):
    Trigger (the geometry that warrants emit):
        1. ``BreakerBlock`` (state ∈ {FORMED, TESTED}) in bias direction
        2. ``FVG`` (state == ACTIVE) in bias direction
        3. Geometric overlap [max(bottom), min(top)] ≥ ``min_overlap_ticks``

    Quality flags (Decision #21 — never gate emit):
        - ``had_recent_sweep``: a CLASSIFIED LiquiditySweep with had_reversal=True
          fired in the lookback window before Breaker formed
        - ``had_recent_mss``: an MSS StructureEvent in matching direction fired
          in the lookback window before Breaker formed
        - ``had_recent_displacement``: a Displacement in matching direction fired
          in the lookback window before Breaker formed
        - ``breaker_mss_confirmed``: pass-through of BreakerBlock.mss_confirmed
        - ``htf_narrative_clear``: bias.confidence ≥ ``min_bias_confidence``
        - ``near_dol``: distance to bias.draw_on_liquidity_target within
          ``near_dol_atr_multiple`` * overlap_size_ticks (heuristic until ATR ships)

    Trade arithmetic:
        - ``entry_price`` = overlap CE = (overlap_high + overlap_low) / 2
        - ``sl_price``    = overlap_extreme +/- sl_buffer_ticks
        - ``tp1_price``   = nearest opposing LiquidityPool / EqualLevels (None
                            when no opposing structure exists)
        - ``tp2_price``   = bias.draw_on_liquidity_target when on protective
                            side, else entry +/- fallback_rr * risk

    NOT in v0 (留 v1):
        - SOP step 7 LTF CISD trigger judgement (we emit ARMED, downstream
          Order Engine evaluates trigger)
        - State-machine evolution (TRIGGERED / EXPIRED / INVALIDATED)
        - max_sl_points clamp (Phase 10 risk gate)
        - news_blackout / killzone hard gate (time engine + news adapter ship later)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from typing import Final
from uuid import UUID

from ..bias_engine.daily import BiasDirection, DailyBiasOutput
from ..pda_engine.displacement import Displacement, DisplacementState
from ..pda_engine.models import (
    FVG,
    BreakerBlock,
    BreakerState,
    EqualLevels,
    EqualLevelsState,
    FVGDirection,
    FVGState,
    LiquidityPool,
    LiquidityPoolState,
    LiquiditySweep,
    LiquiditySweepState,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)
from .base import AtomSnapshot, EntryDetectorError
from .models import Setup, SetupModel, SetupQualityFlags


@dataclass(frozen=True, slots=True)
class UnicornEntryConfig:
    """Tunable thresholds. Defaults track ``unicorn.yaml`` parameters
    section. tick_size is per-symbol (v0 default = MNQ 0.25 — caller
    overrides for ES / NQ / MGC / etc.)."""

    tick_size: Decimal = Decimal("0.25")
    min_overlap_ticks: int = 2  # SOP yaml min_overlap_ticks
    sl_buffer_ticks: int = 4  # SOP yaml buffer_ticks=2 + ATR*0.5 approx
    fallback_rr: Decimal = Decimal("3.0")  # SOP yaml fallback_rr
    confluence_lookback_minutes: int = 60  # window before Breaker.formed_ts
    min_bias_confidence: float = 0.6  # SOP precondition daily_bias.confidence >= 0.6
    near_dol_overlap_multiple: int = 6  # heuristic until ATR ships


_BIAS_TO_DIRECTION: Final[dict[BiasDirection, FVGDirection]] = {
    BiasDirection.BULLISH: FVGDirection.BULLISH,
    BiasDirection.BEARISH: FVGDirection.BEARISH,
}


class UnicornEntryDetector:
    """Stateless Unicorn entry detector — see module docstring for contract."""

    def __init__(self, config: UnicornEntryConfig | None = None) -> None:
        self._cfg = config or UnicornEntryConfig()

    def detect(
        self,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
    ) -> list[Setup]:
        if bias.bias_direction == BiasDirection.NEUTRAL:
            return []

        target_dir = _BIAS_TO_DIRECTION[bias.bias_direction]

        active_breakers = [
            b
            for b in snapshot.breakers
            if b.direction == target_dir and b.state in (BreakerState.FORMED, BreakerState.TESTED)
        ]
        if not active_breakers:
            return []

        active_fvgs = [
            f for f in snapshot.fvgs if f.direction == target_dir and f.state == FVGState.ACTIVE
        ]
        if not active_fvgs:
            return []

        self._validate_snapshot_consistency(snapshot, active_breakers, active_fvgs)

        setups: list[Setup] = []
        for breaker in active_breakers:
            for fvg in active_fvgs:
                setup = self._try_build(
                    breaker=breaker,
                    fvg=fvg,
                    snapshot=snapshot,
                    bias=bias,
                    target_dir=target_dir,
                )
                if setup is not None:
                    setups.append(setup)
        return setups

    # ------------------------------------------------------------------
    # Internals
    # ------------------------------------------------------------------

    def _validate_snapshot_consistency(
        self,
        snapshot: AtomSnapshot,
        breakers: list[BreakerBlock],
        fvgs: list[FVG],
    ) -> None:
        for b in breakers:
            if b.symbol != snapshot.symbol:
                raise EntryDetectorError(
                    f"snapshot symbol {snapshot.symbol} != atom symbol {b.symbol}"
                )
            if b.timeframe != snapshot.timeframe:
                raise EntryDetectorError(
                    f"snapshot tf {snapshot.timeframe} != atom tf {b.timeframe}"
                )
        for f in fvgs:
            if f.symbol != snapshot.symbol:
                raise EntryDetectorError(
                    f"snapshot symbol {snapshot.symbol} != atom symbol {f.symbol}"
                )
            if f.timeframe != snapshot.timeframe:
                raise EntryDetectorError(
                    f"snapshot tf {snapshot.timeframe} != atom tf {f.timeframe}"
                )

    def _try_build(
        self,
        *,
        breaker: BreakerBlock,
        fvg: FVG,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
        target_dir: FVGDirection,
    ) -> Setup | None:
        overlap_low = max(breaker.bottom, fvg.bottom)
        overlap_high = min(breaker.top, fvg.top)
        if overlap_high <= overlap_low:
            return None

        overlap_size = overlap_high - overlap_low
        overlap_ticks = int(overlap_size / self._cfg.tick_size)
        if overlap_ticks < self._cfg.min_overlap_ticks:
            return None

        entry = (overlap_high + overlap_low) / Decimal(2)
        sl_offset = self._cfg.tick_size * Decimal(self._cfg.sl_buffer_ticks)

        if target_dir == FVGDirection.BULLISH:
            sl = overlap_low - sl_offset
        else:
            sl = overlap_high + sl_offset
        risk = abs(entry - sl)

        tp1, tp1_explain = self._pick_tp1(
            target_dir=target_dir,
            entry=entry,
            snapshot=snapshot,
        )

        tp2, tp2_explain = self._pick_tp2(
            target_dir=target_dir,
            entry=entry,
            risk=risk,
            bias=bias,
        )

        explain: list[str] = [
            (
                f"Step 5: Breaker {breaker.id} (dir={target_dir.value}, "
                f"state={breaker.state.value}) active in bias direction"
            ),
            (
                f"Step 4: FVG {fvg.id} (dir={target_dir.value}) overlaps Breaker "
                f"by {overlap_ticks} ticks"
            ),
            (
                f"Step 6: overlap zone [{overlap_low} .. {overlap_high}] "
                f"≥ min_overlap_ticks={self._cfg.min_overlap_ticks}"
            ),
            f"Bias direction {bias.bias_direction.value} matches setup direction",
            tp1_explain,
            tp2_explain,
        ]

        had_sweep = self._had_recent_sweep(snapshot, target_dir, breaker)
        had_mss = self._had_recent_mss(snapshot, target_dir, breaker)
        had_disp = self._had_recent_displacement(snapshot, target_dir, breaker)

        if had_sweep is True:
            explain.append("Step 2 confluence: had_recent_sweep=True (Stop Hunt)")
        if had_mss is True:
            explain.append("Step 5 confluence: had_recent_mss=True")
        if had_disp is True:
            explain.append("Step 3 confluence: had_recent_displacement=True")

        near_dol_flag = self._near_dol_flag(
            entry=entry,
            overlap_ticks=overlap_ticks,
            bias=bias,
        )

        quality = SetupQualityFlags(
            bias_aligned=True,
            htf_narrative_clear=bias.confidence >= self._cfg.min_bias_confidence,
            overlap_size_ticks=overlap_ticks,
            near_dol=near_dol_flag,
        )

        refs: dict[str, UUID] = {"breaker": breaker.id, "fvg": fvg.id}
        if had_sweep is True:
            refs["sweep"] = _last_relevant_sweep_id(snapshot, target_dir, breaker)
        if had_mss is True:
            refs["mss"] = _last_relevant_mss_id(snapshot, target_dir, breaker)

        return Setup(
            model_name=SetupModel.UNICORN,
            symbol=snapshot.symbol,
            timeframe=snapshot.timeframe,
            direction=target_dir,
            formation_ts=snapshot.snapshot_ts,
            entry_price=entry,
            sl_price=sl,
            tp1_price=tp1,
            tp2_price=tp2,
            supporting_atom_refs=refs,
            quality_flags=quality,
            explain=explain,
        )

    def _pick_tp1(
        self,
        *,
        target_dir: FVGDirection,
        entry: Decimal,
        snapshot: AtomSnapshot,
    ) -> tuple[Decimal | None, str]:
        candidates: list[Decimal] = []
        for pool in snapshot.liquidity_pools:
            if pool.state != LiquidityPoolState.ACTIVE:
                continue
            if _is_opposing_pool(pool, target_dir, entry):
                candidates.append(pool.price)
        for el in snapshot.equal_levels:
            if el.state != EqualLevelsState.ACTIVE:
                continue
            if _is_opposing_eql(el, target_dir, entry):
                candidates.append(el.price_avg)
        if not candidates:
            return None, "TP1: no opposing liquidity → None (downstream may downweight)"
        tp1 = min(candidates) if target_dir == FVGDirection.BULLISH else max(candidates)
        return tp1, f"TP1: nearest opposing liquidity at {tp1}"

    def _pick_tp2(
        self,
        *,
        target_dir: FVGDirection,
        entry: Decimal,
        risk: Decimal,
        bias: DailyBiasOutput,
    ) -> tuple[Decimal | None, str]:
        dol = bias.draw_on_liquidity_target
        if dol is not None and _dol_on_protective_side(dol, entry, target_dir):
            return dol, f"TP2: bias DOL {dol}"
        fallback = (
            entry + self._cfg.fallback_rr * risk
            if target_dir == FVGDirection.BULLISH
            else entry - self._cfg.fallback_rr * risk
        )
        return (
            fallback,
            f"TP2: DOL missing/wrong-side → fallback {self._cfg.fallback_rr}R = {fallback}",
        )

    def _had_recent_sweep(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        breaker: BreakerBlock,
    ) -> bool | None:
        relevant = [
            s
            for s in snapshot.liquidity_sweeps
            if s.state == LiquiditySweepState.CLASSIFIED
            and s.had_reversal is True
            and s.direction != target_dir  # opposite-side sweep precedes reversal
            and _within_lookback(
                s.swept_ts, breaker.formed_ts, self._cfg.confluence_lookback_minutes
            )
        ]
        if relevant:
            return True
        any_sweep = any(
            s.state == LiquiditySweepState.CLASSIFIED
            and _within_lookback(
                s.swept_ts, breaker.formed_ts, self._cfg.confluence_lookback_minutes
            )
            for s in snapshot.liquidity_sweeps
        )
        return False if any_sweep else None

    def _had_recent_mss(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        breaker: BreakerBlock,
    ) -> bool | None:
        relevant = [
            ev
            for ev in snapshot.structure_events
            if ev.event_type == StructureEventType.MSS
            and ev.direction == target_dir
            and ev.state in (StructureEventState.DETECTED, StructureEventState.VALIDATED)
            and _within_lookback(
                ev.trigger_bar_ts, breaker.formed_ts, self._cfg.confluence_lookback_minutes
            )
        ]
        if relevant:
            return True
        any_event = any(snapshot.structure_events)
        return False if any_event else None

    def _had_recent_displacement(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        breaker: BreakerBlock,
    ) -> bool | None:
        relevant = [
            d
            for d in snapshot.displacements
            if d.direction == target_dir
            and d.state in (DisplacementState.DETECTED, DisplacementState.VALIDATED)
            and _within_lookback(
                d.displacement_bar_ts,
                breaker.formed_ts,
                self._cfg.confluence_lookback_minutes,
            )
        ]
        if relevant:
            return True
        any_disp = any(snapshot.displacements)
        return False if any_disp else None

    def _near_dol_flag(
        self,
        *,
        entry: Decimal,
        overlap_ticks: int,
        bias: DailyBiasOutput,
    ) -> bool | None:
        dol = bias.draw_on_liquidity_target
        if dol is None:
            return None
        threshold = (
            self._cfg.tick_size
            * Decimal(overlap_ticks)
            * Decimal(self._cfg.near_dol_overlap_multiple)
        )
        return abs(dol - entry) <= threshold


# ---------------------------------------------------------------------------
# Helpers (module-level pure functions — also used by OTE detector)
# ---------------------------------------------------------------------------


def _within_lookback(
    event_ts: object,
    anchor_ts: object,
    lookback_minutes: int,
) -> bool:
    from datetime import datetime as _dt

    if not isinstance(event_ts, _dt) or not isinstance(anchor_ts, _dt):
        return False
    delta = anchor_ts - event_ts
    seconds = delta.total_seconds()
    return 0 <= seconds <= lookback_minutes * 60


def _is_opposing_pool(pool: LiquidityPool, target_dir: FVGDirection, entry: Decimal) -> bool:
    """Bullish setup → opposing = BSL above entry (longs target buy-stops above).
    Bearish setup → opposing = SSL below entry (shorts target sell-stops below).

    We use pool.direction (BSL=BULLISH / SSL=BEARISH) matching target_dir
    because pool.direction encodes the side; pool above entry for bullish."""
    if pool.direction != target_dir:
        return False
    if target_dir == FVGDirection.BULLISH:
        return pool.price > entry
    return pool.price < entry


def _is_opposing_eql(el: EqualLevels, target_dir: FVGDirection, entry: Decimal) -> bool:
    if el.direction != target_dir:
        return False
    if target_dir == FVGDirection.BULLISH:
        return el.price_avg > entry
    return el.price_avg < entry


def _dol_on_protective_side(dol: Decimal, entry: Decimal, target_dir: FVGDirection) -> bool:
    if target_dir == FVGDirection.BULLISH:
        return dol > entry
    return dol < entry


def _last_relevant_sweep_id(
    snapshot: AtomSnapshot,
    target_dir: FVGDirection,
    breaker: BreakerBlock,
) -> UUID:
    relevant = [
        s
        for s in snapshot.liquidity_sweeps
        if s.state == LiquiditySweepState.CLASSIFIED
        and s.had_reversal is True
        and s.direction != target_dir
        and _within_lookback(s.swept_ts, breaker.formed_ts, 60)
    ]
    relevant.sort(key=lambda s: s.swept_ts, reverse=True)
    return relevant[0].id


def _last_relevant_mss_id(
    snapshot: AtomSnapshot,
    target_dir: FVGDirection,
    breaker: BreakerBlock,
) -> UUID:
    relevant = [
        ev
        for ev in snapshot.structure_events
        if ev.event_type == StructureEventType.MSS
        and ev.direction == target_dir
        and _within_lookback(ev.trigger_bar_ts, breaker.formed_ts, 60)
    ]
    relevant.sort(key=lambda ev: ev.trigger_bar_ts, reverse=True)
    return relevant[0].id


__all__ = ["UnicornEntryConfig", "UnicornEntryDetector"]


# Re-export for convenience (so detector module owns its dependency surface).
_ = (Displacement, StructureEvent, LiquiditySweep, LiquidityPool, EqualLevels, FVG, BreakerBlock)
