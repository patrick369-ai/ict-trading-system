"""OTE (Optimal Trade Entry) Model — v0 (Sprint 3.3.B).

ICT OTE = retracement into 62%-79% Fib of a swing leg, validated by an
inside-zone FVG / OB at the 70.5% golden pocket.

SOP source: ``knowledge/sops/entry/ote.yaml`` (6-step detection_sequence).
ICT canonical: ICT 5 Entry Models p20-24 + cpm_01 70.5% authoritative entry.
Fib bounds locked at [0.62, 0.79] per conflicts.md #024.

v0 contract (per Patrick 2026-04-29 lock — Sprint 3.3 ARMED-only emit):
    Trigger (the geometry that warrants emit):
        1. ``OTEZone`` (state == ACTIVE) in bias direction
        2. ``FVG`` (state == ACTIVE) OR ``OrderBlock`` (state in {ACTIVE,
           TESTED}) overlaps the OTE zone (require_fvg_or_ob_confluence per
           SOP yaml)

    Quality flags (Decision #21 — never gate emit):
        - ``dol_clear``: bias.draw_on_liquidity_target is not None (SOP step 1
          is "must" but Decision #21 demotes quality to non-blocking — DOL
          missing only means tp2 falls back to RR)
        - ``htf_narrative_clear``: bias.confidence ≥ ``min_bias_confidence``
        - ``dealing_range_clear``: True when an active OTEZone exists
          (OTEZone implies a complete swing-leg pair, which IS the dealing
          range; v1 may add explicit DealingRange atom)
        - ``had_recent_mss``: a same-direction MSS event in the lookback
          window after OTE leg formed (SOP step 2 displacement-shift evidence)
        - ``had_recent_sweep``: opposite-direction LiquiditySweep with
          had_reversal=True in the lookback before OTE leg_end_ts
        - ``entered_at_sweet_spot``: None at ARMED emit (v1 backfills True
          when actual fill price hit the 70.5% level within tolerance)
        - ``near_dol``: distance from entry to bias.DOL within heuristic

    Trade arithmetic:
        - ``entry_price`` = OTEZone.sweet_spot_price (0.705 cpm_01 lock)
        - ``sl_price``    = leg_start_price ± sl_buffer_ticks
                            (1.0 Fib extreme — beyond invalidation)
        - ``tp1_price``   = nearest opposing LiquidityPool / EqualLevels
        - ``tp2_price``   = bias.DOL on protective side, else fallback RR

    NOT in v0 (留 v1):
        - SOP step 5 explicit "enter with narrative" wait-for-tap (we emit
          ARMED, downstream judges fill)
        - State-machine TRIGGERED / EXPIRED / INVALIDATED transitions
        - Killzone / news hard gate (time engine + news adapter ship later)
        - Explicit DealingRange atom (OTEZone implies it for v0)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from ..bias_engine.daily import BiasDirection, DailyBiasOutput
from ..pda_engine.models import (
    FVG,
    FVGDirection,
    FVGState,
    LiquidityPoolState,
    LiquiditySweepState,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    StructureEventState,
    StructureEventType,
)
from .base import AtomSnapshot, EntryDetectorError
from .models import Setup, SetupModel, SetupQualityFlags
from .unicorn import (
    _BIAS_TO_DIRECTION,
    _dol_on_protective_side,
    _is_opposing_eql,
    _is_opposing_pool,
    _within_lookback,
)


@dataclass(frozen=True, slots=True)
class OTEEntryConfig:
    """Tunable thresholds. Defaults track ``ote.yaml`` parameters section."""

    tick_size: Decimal = Decimal("0.25")
    sl_buffer_ticks: int = 5  # SOP yaml stop_loss.parameters.buffer_ticks=5
    fallback_rr: Decimal = Decimal("3.0")
    min_zone_overlap_ticks: int = 1  # FVG/OB must overlap OTE zone non-trivially
    confluence_lookback_minutes: int = 60
    min_bias_confidence: float = 0.6
    near_dol_overlap_multiple: int = 6


class OTEEntryDetector:
    """Stateless OTE entry detector — see module docstring for contract."""

    def __init__(self, config: OTEEntryConfig | None = None) -> None:
        self._cfg = config or OTEEntryConfig()

    def detect(
        self,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
    ) -> list[Setup]:
        if bias.bias_direction == BiasDirection.NEUTRAL:
            return []

        target_dir = _BIAS_TO_DIRECTION[bias.bias_direction]

        active_otes = [
            z
            for z in snapshot.ote_zones
            if z.direction == target_dir and z.state == OTEZoneState.ACTIVE
        ]
        if not active_otes:
            return []

        self._validate_snapshot_consistency(snapshot, active_otes)

        setups: list[Setup] = []
        for ote in active_otes:
            confluences = self._zone_confluences(ote, snapshot, target_dir)
            if not confluences:
                continue
            for kind, confluence_atom in confluences:
                setup = self._try_build(
                    ote=ote,
                    confluence_kind=kind,
                    confluence_atom=confluence_atom,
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
        otes: list[OTEZone],
    ) -> None:
        for z in otes:
            if z.symbol != snapshot.symbol:
                raise EntryDetectorError(
                    f"snapshot symbol {snapshot.symbol} != atom symbol {z.symbol}"
                )
            if z.timeframe != snapshot.timeframe:
                raise EntryDetectorError(
                    f"snapshot tf {snapshot.timeframe} != atom tf {z.timeframe}"
                )

    def _zone_confluences(
        self,
        ote: OTEZone,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
    ) -> list[tuple[str, FVG | OrderBlock]]:
        """Step 4: at least one active FVG or OB must overlap the OTE zone.

        Returns (kind, atom) pairs where kind ∈ {"fvg", "ob"} so the resulting
        Setup can record which atom drove the confluence."""
        out: list[tuple[str, FVG | OrderBlock]] = []
        for f in snapshot.fvgs:
            if f.direction != target_dir or f.state != FVGState.ACTIVE:
                continue
            if self._zones_overlap(ote.bottom, ote.top, f.bottom, f.top):
                out.append(("fvg", f))
        for ob in snapshot.order_blocks:
            if ob.direction != target_dir:
                continue
            if ob.state not in (OBState.ACTIVE, OBState.TESTED):
                continue
            if self._zones_overlap(ote.bottom, ote.top, ob.low, ob.high):
                out.append(("ob", ob))
        return out

    def _zones_overlap(
        self,
        a_low: Decimal,
        a_high: Decimal,
        b_low: Decimal,
        b_high: Decimal,
    ) -> bool:
        overlap_low = max(a_low, b_low)
        overlap_high = min(a_high, b_high)
        if overlap_high <= overlap_low:
            return False
        ticks = int((overlap_high - overlap_low) / self._cfg.tick_size)
        return ticks >= self._cfg.min_zone_overlap_ticks

    def _try_build(
        self,
        *,
        ote: OTEZone,
        confluence_kind: str,
        confluence_atom: FVG | OrderBlock,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
        target_dir: FVGDirection,
    ) -> Setup | None:
        entry = ote.sweet_spot_price
        sl_offset = self._cfg.tick_size * Decimal(self._cfg.sl_buffer_ticks)
        if target_dir == FVGDirection.BULLISH:
            sl = ote.leg_start_price - sl_offset  # below swing low
        else:
            sl = ote.leg_start_price + sl_offset  # above swing high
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
            f"Step 3: OTEZone {ote.id} (dir={target_dir.value}) active in bias direction",
            (
                f"Step 4: {confluence_kind.upper()} {confluence_atom.id} overlaps "
                f"OTE zone [{ote.bottom} .. {ote.top}]"
            ),
            f"Step 5: bias direction {bias.bias_direction.value} matches OTE direction",
            f"Entry = OTE sweet_spot 0.705 = {entry} (cpm_01 authoritative)",
            f"SL = leg_start ± {self._cfg.sl_buffer_ticks} ticks = {sl}",
            tp1_explain,
            tp2_explain,
        ]

        had_mss = self._had_recent_mss(snapshot, target_dir, ote)
        had_sweep = self._had_recent_sweep(snapshot, target_dir, ote)

        if had_mss is True:
            explain.append("Step 2 confluence: had_recent_mss=True (displacement shift)")
        if had_sweep is True:
            explain.append("Pre-leg confluence: had_recent_sweep=True (Stop Hunt)")

        dol = bias.draw_on_liquidity_target
        near_dol_flag: bool | None = None
        if dol is not None:
            zone_size = ote.top - ote.bottom
            threshold = (
                zone_size
                * Decimal(self._cfg.near_dol_overlap_multiple)
                / Decimal(self._cfg.sl_buffer_ticks)
                if zone_size > 0
                else Decimal(0)
            )
            near_dol_flag = abs(dol - entry) <= max(threshold, Decimal("1"))

        zone_size_ticks = int((ote.top - ote.bottom) / self._cfg.tick_size)

        quality = SetupQualityFlags(
            bias_aligned=True,
            htf_narrative_clear=bias.confidence >= self._cfg.min_bias_confidence,
            dealing_range_clear=True,  # OTEZone presence implies a swing-leg
            overlap_size_ticks=zone_size_ticks,
            near_dol=near_dol_flag,
        )

        refs: dict[str, UUID] = {"ote_zone": ote.id, confluence_kind: confluence_atom.id}
        if had_mss is True:
            refs["mss"] = self._last_relevant_mss_id(snapshot, target_dir, ote)
        if had_sweep is True:
            refs["sweep"] = self._last_relevant_sweep_id(snapshot, target_dir, ote)

        return Setup(
            model_name=SetupModel.OTE,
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
            if _is_opposing_eql(el, target_dir, entry):
                candidates.append(el.price_avg)
        if not candidates:
            return None, "TP1: no opposing liquidity → None"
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

    def _had_recent_mss(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> bool | None:
        """SOP step 2 displacement-shift evidence: MSS must fire AFTER the
        OTE leg completes (the shift confirms the new direction the OTE
        zone is trading into). Window: [leg_end_ts, snapshot_ts]."""
        relevant = [
            ev
            for ev in snapshot.structure_events
            if ev.event_type == StructureEventType.MSS
            and ev.direction == target_dir
            and ev.state in (StructureEventState.DETECTED, StructureEventState.VALIDATED)
            and ote.leg_end_ts <= ev.trigger_bar_ts <= snapshot.snapshot_ts
        ]
        if relevant:
            return True
        any_event = any(snapshot.structure_events)
        return False if any_event else None

    def _had_recent_sweep(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> bool | None:
        """ICT canonical: opposite-side liquidity sweep precedes the OTE leg
        (stop hunt creates the swing-low/high that anchors leg_start). Window:
        [leg_start_ts - lookback, leg_start_ts]."""
        relevant = [
            s
            for s in snapshot.liquidity_sweeps
            if s.state == LiquiditySweepState.CLASSIFIED
            and s.had_reversal is True
            and s.direction != target_dir
            and _within_lookback(
                s.swept_ts, ote.leg_start_ts, self._cfg.confluence_lookback_minutes
            )
        ]
        if relevant:
            return True
        any_sweep = any(
            s.state == LiquiditySweepState.CLASSIFIED for s in snapshot.liquidity_sweeps
        )
        return False if any_sweep else None

    def _last_relevant_mss_id(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> UUID:
        relevant = [
            ev
            for ev in snapshot.structure_events
            if ev.event_type == StructureEventType.MSS
            and ev.direction == target_dir
            and ote.leg_end_ts <= ev.trigger_bar_ts <= snapshot.snapshot_ts
        ]
        relevant.sort(key=lambda ev: ev.trigger_bar_ts, reverse=True)
        return relevant[0].id

    def _last_relevant_sweep_id(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> UUID:
        relevant = [
            s
            for s in snapshot.liquidity_sweeps
            if s.state == LiquiditySweepState.CLASSIFIED
            and s.had_reversal is True
            and s.direction != target_dir
            and _within_lookback(
                s.swept_ts, ote.leg_start_ts, self._cfg.confluence_lookback_minutes
            )
        ]
        relevant.sort(key=lambda s: s.swept_ts, reverse=True)
        return relevant[0].id


__all__ = ["OTEEntryConfig", "OTEEntryDetector"]
