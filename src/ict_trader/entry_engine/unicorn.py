"""Unicorn Entry Model — v1 (M2 INN-170 wave-3).

ICT Unicorn = Breaker Block + FVG geometric overlap, retested as entry zone.

SOP source: ``knowledge/sops/entry/unicorn.yaml`` (7-step detection_sequence).
ICT canonical: ICT 5 Entry Models p10-15 + Advanced ICT Concepts Ch 22.

v0 contract (Patrick 2026-04-29 lock — Sprint 3.3 ARMED-only emit) is
preserved verbatim with the **INN-199 弹性原则 amendment (2026-05-08 lock)**:
ARMED triggers iff Breaker∩FVG geometric overlap ≥ ``min_overlap_ticks``
**in the atom geometry direction** (Breaker.direction == FVG.direction).
The daily bias is no longer a hard gate — NEUTRAL bias still emits ARMED
setups; bias becomes a soft quality flag (``SetupQualityFlags.bias_aligned``
three-valued: True / False / None) and ``ConfluenceEngine.bias_alignment``
weighs it via the score, never via reject. v1 adds **soft confluence
quality flags only** — none of the new flags gates ARMED formation
(Patrick 弹性原则).

v1 additions (per W1-01 directive + W2-08 EntryModelProtocol spec §3 / §4):

    - Model-specific quality fields move from ``SetupQualityFlags`` into
      ``UnicornSpecificFlags`` (per W2-08 spec §3.2 / §4.1). The generic
      ``SetupQualityFlags`` keeps only universal fields (bias_aligned,
      htf_narrative_clear, near_dol, killzone, news_blackout).

    - Four new soft-confluence flags on ``UnicornSpecificFlags`` populated
      from ``AtomSnapshot``:

        * ``prior_inducement_swept`` — a SWEPT ``Inducement`` matching the
          setup direction lies inside the lookback window before
          ``BreakerBlock.formed_ts``. None when no Inducement layer fed.
        * ``in_killzone_tier`` — pass-through of
          ``snapshot.timing_context.in_killzone`` (``KillzoneTier`` or
          None). None when no ``TimingContext`` provided. NOT a gate —
          any KZ tier or no tier still emits.
        * ``smt_divergence_present`` — a ``SMTDivergence`` matching the
          setup direction lies in the lookback window before
          ``BreakerBlock.formed_ts``. None when no SMT layer fed.
        * ``at_htf_pda_overlap`` — an ACTIVE ``HTFPDAOverlap`` covers the
          computed entry price. None when no overlap layer fed.

    - ARMED state machine, geometric trigger, trade arithmetic (entry / SL
      / TP1 / TP2), and supporting-atom-ref discipline are unchanged.

Quality flags (Decision #21 — never gate emit):
    - ``had_recent_sweep``: CLASSIFIED LiquiditySweep with had_reversal=True
      in the lookback window before Breaker formed
    - ``had_recent_mss``: MSS StructureEvent in matching direction in
      lookback window before Breaker formed
    - ``had_recent_displacement``: Displacement in matching direction in
      lookback window before Breaker formed
    - ``breaker_mss_confirmed``: pass-through of BreakerBlock.mss_confirmed
    - ``htf_narrative_clear``: bias.confidence ≥ ``min_bias_confidence``
    - ``near_dol``: distance to bias.draw_on_liquidity_target within
      ``near_dol_overlap_multiple`` * overlap_size_ticks (heuristic until
      ATR ships)
    - v1: ``prior_inducement_swept`` / ``in_killzone_tier`` /
      ``smt_divergence_present`` / ``at_htf_pda_overlap`` (see above)

Trade arithmetic (unchanged from v0):
    - ``entry_price`` = overlap CE = (overlap_high + overlap_low) / 2
    - ``sl_price``    = overlap_extreme +/- sl_buffer_ticks
    - ``tp1_price``   = nearest opposing LiquidityPool / EqualLevels (None
                        when no opposing structure exists)
    - ``tp2_price``   = bias.draw_on_liquidity_target when on protective
                        side, else entry +/- fallback_rr * risk

NOT in v1 (留 v2 / 后续 EXEC):
    - SOP step 7 LTF CISD trigger judgement (we emit ARMED, downstream
      Order Engine evaluates trigger)
    - State-machine evolution (TRIGGERED / EXPIRED / INVALIDATED)
    - max_sl_points clamp (Phase 10 risk gate)
    - ConfluenceEngine integration (W3-01 EXEC consumes ``specific_flags``
      via the deciding-layer score, not the entry-model trigger path)
    - Killzone hard gate (Patrick lock — soft confluence only)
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
    HTFPDAOverlap,
    HTFPDAOverlapState,
    Inducement,
    InducementState,
    LiquidityPool,
    LiquidityPoolState,
    LiquiditySweep,
    LiquiditySweepState,
    SMTDivergence,
    StructureEvent,
    StructureEventState,
    StructureEventType,
)
from ..time_engine.models import KillzoneTier
from .base import AtomSnapshot, EntryDetectorError
from .models import Setup, SetupModel, SetupQualityFlags, UnicornSpecificFlags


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


def _bias_aligned(bias_direction: BiasDirection, target_dir: FVGDirection) -> bool | None:
    """Three-valued bias-aligned quality flag (Decision #25 + INN-199 lock).

    NEUTRAL bias yields None (no alignment information — soft confluence,
    NOT a reject). Otherwise, True iff the bias direction matches the setup
    direction derived from atom geometry.
    """
    if bias_direction == BiasDirection.NEUTRAL:
        return None
    return _BIAS_TO_DIRECTION[bias_direction] == target_dir


class UnicornEntryDetector:
    """Stateless Unicorn entry detector — see module docstring for contract."""

    def __init__(self, config: UnicornEntryConfig | None = None) -> None:
        self._cfg = config or UnicornEntryConfig()

    def detect(
        self,
        snapshot: AtomSnapshot,
        bias: DailyBiasOutput,
    ) -> list[Setup]:
        # INN-199 弹性原则 (2026-05-08 lock): no NEUTRAL hard gate. Setup
        # direction comes from atom geometry; bias becomes a quality flag.
        setups: list[Setup] = []
        for target_dir in (FVGDirection.BULLISH, FVGDirection.BEARISH):
            active_breakers = [
                b
                for b in snapshot.breakers
                if b.direction == target_dir
                and b.state in (BreakerState.FORMED, BreakerState.TESTED)
            ]
            if not active_breakers:
                continue

            active_fvgs = [
                f
                for f in snapshot.fvgs
                if f.direction == target_dir and f.state == FVGState.ACTIVE
            ]
            if not active_fvgs:
                continue

            self._validate_snapshot_consistency(snapshot, active_breakers, active_fvgs)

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

        bias_aligned_flag = _bias_aligned(bias.bias_direction, target_dir)
        if bias_aligned_flag is None:
            bias_explain = (
                f"Bias direction {bias.bias_direction.value} — soft confluence, "
                "bias_aligned=None (Decision #25 None ≠ False; INN-199 弹性原则)"
            )
        elif bias_aligned_flag is True:
            bias_explain = (
                f"Bias direction {bias.bias_direction.value} matches setup direction "
                f"{target_dir.value} (bias_aligned=True)"
            )
        else:
            bias_explain = (
                f"Bias direction {bias.bias_direction.value} opposes setup direction "
                f"{target_dir.value} (bias_aligned=False — soft confluence, still ARMED)"
            )

        explain: list[str] = [
            (
                f"Step 5: Breaker {breaker.id} (dir={target_dir.value}, "
                f"state={breaker.state.value}) active"
            ),
            (
                f"Step 4: FVG {fvg.id} (dir={target_dir.value}) overlaps Breaker "
                f"by {overlap_ticks} ticks"
            ),
            (
                f"Step 6: overlap zone [{overlap_low} .. {overlap_high}] "
                f"≥ min_overlap_ticks={self._cfg.min_overlap_ticks}"
            ),
            bias_explain,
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

        prior_inducement_swept = self._prior_inducement_swept(snapshot, target_dir, breaker)
        smt_divergence_present = self._smt_divergence_present(snapshot, target_dir, breaker)
        at_htf_pda_overlap = self._at_htf_pda_overlap(snapshot, entry)
        in_killzone_tier = (
            snapshot.timing_context.in_killzone if snapshot.timing_context is not None else None
        )

        if prior_inducement_swept is True:
            explain.append("v1 confluence: prior_inducement_swept=True")
        if smt_divergence_present is True:
            explain.append("v1 confluence: smt_divergence_present=True")
        if at_htf_pda_overlap is True:
            explain.append("v1 confluence: at_htf_pda_overlap=True")
        if in_killzone_tier is not None:
            explain.append(f"v1 confluence: in_killzone_tier={in_killzone_tier.value}")

        near_dol_flag = self._near_dol_flag(
            entry=entry,
            overlap_ticks=overlap_ticks,
            bias=bias,
        )

        quality = SetupQualityFlags(
            bias_aligned=bias_aligned_flag,
            htf_narrative_clear=bias.confidence >= self._cfg.min_bias_confidence,
            near_dol=near_dol_flag,
        )

        specific = UnicornSpecificFlags(
            overlap_size_ticks=overlap_ticks,
            had_recent_sweep=had_sweep,
            had_recent_mss=had_mss,
            had_recent_displacement=had_disp,
            breaker_mss_confirmed=breaker.mss_confirmed,
            prior_inducement_swept=prior_inducement_swept,
            in_killzone_tier=in_killzone_tier,
            smt_divergence_present=smt_divergence_present,
            at_htf_pda_overlap=at_htf_pda_overlap,
        )

        refs: dict[str, UUID] = {"breaker": breaker.id, "fvg": fvg.id}
        if had_sweep is True:
            refs["sweep"] = _last_relevant_sweep_id(snapshot, target_dir, breaker)
        if had_mss is True:
            refs["mss"] = _last_relevant_mss_id(snapshot, target_dir, breaker)
        if prior_inducement_swept is True:
            refs["inducement"] = _last_relevant_inducement_id(snapshot, target_dir, breaker)
        if smt_divergence_present is True:
            refs["smt_divergence"] = _last_relevant_smt_id(snapshot, target_dir, breaker)
        if at_htf_pda_overlap is True:
            refs["htf_pda_overlap"] = _enclosing_htf_pda_overlap_id(snapshot, entry)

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
            specific_flags=specific,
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

    def _prior_inducement_swept(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        breaker: BreakerBlock,
    ) -> bool | None:
        """v1 quality flag — was a directional Inducement swept before Breaker formed?

        Three-valued (Decision #21):
            None  — no Inducement layer fed into the snapshot
            True  — at least one SWEPT Inducement matching ``target_dir`` has
                    its sweep ts (or minor swing ts when SWEPT) inside the
                    lookback window before ``breaker.formed_ts``
            False — Inducements exist but none match (wrong direction, not
                    SWEPT, or outside the lookback)
        """
        if not snapshot.inducements:
            return None
        for ind in snapshot.inducements:
            if ind.direction != target_dir:
                continue
            if ind.state != InducementState.SWEPT:
                continue
            sweep_ts = ind.swept_ts if ind.swept_ts is not None else ind.minor_swing_ts
            if _within_lookback(sweep_ts, breaker.formed_ts, self._cfg.confluence_lookback_minutes):
                return True
        return False

    def _smt_divergence_present(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        breaker: BreakerBlock,
    ) -> bool | None:
        """v1 quality flag — does an SMT Divergence point at the same direction?

        Soft confluence: PENDING and CONFIRMED both count (CONFIRMED is the
        ideal anchor; PENDING still telegraphs intermarket asymmetry that
        downstream scoring may weigh). Three-valued:
            None  — no SMT layer fed
            True  — at least one matching-direction SMT in the lookback
            False — SMT atoms exist but none match
        """
        if not snapshot.smt_divergences:
            return None
        for smt in snapshot.smt_divergences:
            if smt.direction != target_dir:
                continue
            anchor_ts = smt.confirmed_ts if smt.confirmed_ts is not None else smt.primary_swing_b_ts
            if _within_lookback(
                anchor_ts, breaker.formed_ts, self._cfg.confluence_lookback_minutes
            ):
                return True
        return False

    def _at_htf_pda_overlap(
        self,
        snapshot: AtomSnapshot,
        entry: Decimal,
    ) -> bool | None:
        """v1 quality flag — does the entry price sit inside an active overlap?

        Three-valued:
            None  — no HTF PDA overlap layer fed
            True  — at least one ACTIVE overlap covers ``entry`` (inclusive)
            False — overlaps exist but none cover the entry price
        """
        if not snapshot.htf_pda_overlaps:
            return None
        for ov in snapshot.htf_pda_overlaps:
            if ov.state != HTFPDAOverlapState.ACTIVE:
                continue
            if ov.price_zone.bottom <= entry <= ov.price_zone.top:
                return True
        return False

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


def _last_relevant_inducement_id(
    snapshot: AtomSnapshot,
    target_dir: FVGDirection,
    breaker: BreakerBlock,
) -> UUID:
    """Most-recent SWEPT inducement matching direction inside the lookback."""
    relevant: list[Inducement] = [
        ind
        for ind in snapshot.inducements
        if ind.direction == target_dir
        and ind.state == InducementState.SWEPT
        and _within_lookback(
            ind.swept_ts if ind.swept_ts is not None else ind.minor_swing_ts,
            breaker.formed_ts,
            60,
        )
    ]
    relevant.sort(
        key=lambda ind: ind.swept_ts if ind.swept_ts is not None else ind.minor_swing_ts,
        reverse=True,
    )
    return relevant[0].id


def _last_relevant_smt_id(
    snapshot: AtomSnapshot,
    target_dir: FVGDirection,
    breaker: BreakerBlock,
) -> UUID:
    """Most-recent matching-direction SMT inside the lookback (CONFIRMED preferred)."""
    relevant: list[SMTDivergence] = [
        smt
        for smt in snapshot.smt_divergences
        if smt.direction == target_dir
        and _within_lookback(
            smt.confirmed_ts if smt.confirmed_ts is not None else smt.primary_swing_b_ts,
            breaker.formed_ts,
            60,
        )
    ]
    relevant.sort(
        key=lambda smt: (
            smt.confirmed_ts is not None,
            smt.confirmed_ts if smt.confirmed_ts is not None else smt.primary_swing_b_ts,
        ),
        reverse=True,
    )
    return relevant[0].id


def _enclosing_htf_pda_overlap_id(
    snapshot: AtomSnapshot,
    entry: Decimal,
) -> UUID:
    """First ACTIVE overlap covering ``entry`` (deterministic per snapshot order)."""
    for ov in snapshot.htf_pda_overlaps:
        if ov.state != HTFPDAOverlapState.ACTIVE:
            continue
        if ov.price_zone.bottom <= entry <= ov.price_zone.top:
            return ov.id
    raise EntryDetectorError(
        "no enclosing ACTIVE HTFPDAOverlap for entry — caller invariant broken"
    )


__all__ = ["UnicornEntryConfig", "UnicornEntryDetector"]


# Re-export for convenience (so detector module owns its dependency surface).
_ = (
    Displacement,
    StructureEvent,
    LiquiditySweep,
    LiquidityPool,
    EqualLevels,
    FVG,
    BreakerBlock,
    HTFPDAOverlap,
    Inducement,
    KillzoneTier,
)
