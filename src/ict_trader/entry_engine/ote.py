"""OTE (Optimal Trade Entry) Model — v1 (M2 INN-171 wave-3).

ICT OTE = retracement into 62%-79% Fib of a swing leg, validated by an
inside-zone FVG / OB at the 70.5% golden pocket.

SOP source: ``knowledge/sops/entry/ote.yaml`` (6-step detection_sequence).
ICT canonical: ICT 5 Entry Models p20-24 + cpm_01 70.5% authoritative entry.
Fib bounds locked at [0.62, 0.79] per conflicts.md #024.

v0 contract (Patrick 2026-04-29 lock — Sprint 3.3 ARMED-only emit) is
preserved verbatim with the **INN-199 弹性原则 amendment (2026-05-08 lock)**:
ARMED triggers iff active OTEZone overlaps ≥ ``min_zone_overlap_ticks``
of an active matching-direction FVG / OB. The setup direction comes from
``OTEZone.direction`` (atom geometry); the daily bias is no longer a hard
gate — NEUTRAL bias still emits, and bias becomes a soft quality flag
(``SetupQualityFlags.bias_aligned`` three-valued: True / False / None).
v1 adds **soft confluence quality flags only** — none of the new flags
gates ARMED formation (Patrick 弹性原则).

v1 additions (per W1-01 directive + W2-08 EntryModelProtocol spec §3 / §4):

    - Model-specific quality fields move from ``SetupQualityFlags`` into
      ``OTESpecificFlags`` (per W2-08 spec §3.2 / §4.1 + W1-01 §17.4).
      ``SetupQualityFlags`` keeps only universal fields (bias_aligned,
      htf_narrative_clear, near_dol, killzone, news_blackout) — OTE no
      longer populates ``overlap_size_ticks`` / ``dealing_range_clear`` /
      ``entered_at_sweet_spot`` on the generic shape.

    - Four new soft-confluence flags on ``OTESpecificFlags`` populated
      from ``AtomSnapshot``:

        * ``prior_inducement_swept`` — a SWEPT ``Inducement`` matching
          the setup direction lies inside the lookback window before
          ``OTEZone.leg_end_ts``. None when no Inducement layer fed.
        * ``in_killzone_tier`` — pass-through of
          ``snapshot.timing_context.in_killzone`` (``KillzoneTier`` or
          None). None when no ``TimingContext`` provided. NOT a gate —
          any KZ tier or no tier still emits.
        * ``smt_divergence_present`` — a ``SMTDivergence`` matching the
          setup direction is anchored in the lookback window before
          ``OTEZone.leg_end_ts``. None when no SMT layer fed.
        * ``at_htf_pda_overlap`` — an ACTIVE ``HTFPDAOverlap`` covers
          the OTE sweet-spot entry price. None when no overlap layer fed.

    - ARMED state machine, geometric trigger (OTEZone ∩ FVG/OB overlap),
      trade arithmetic (entry / SL / TP1 / TP2), and supporting-atom-ref
      discipline are unchanged.

Quality flags (Decision #21 — never gate emit):
    - ``had_recent_mss``: a same-direction MSS event in the lookback
      window after OTE leg formed (SOP step 2 displacement-shift evidence)
    - ``had_recent_sweep``: opposite-direction LiquiditySweep with
      had_reversal=True before OTE leg_start_ts
    - ``htf_narrative_clear``: bias.confidence ≥ ``min_bias_confidence``
    - ``dealing_range_clear``: True when an active OTEZone exists (OTEZone
      implies a complete swing-leg pair, which IS the dealing range)
    - ``entered_at_sweet_spot``: None at ARMED emit (v1+ backfills True/False
      when actual fill price hit 0.705 within tolerance)
    - ``near_dol``: distance from entry to bias.DOL within heuristic
    - v1: ``prior_inducement_swept`` / ``in_killzone_tier`` /
      ``smt_divergence_present`` / ``at_htf_pda_overlap`` (see above)

Trade arithmetic (unchanged from v0):
    - ``entry_price`` = OTEZone.sweet_spot_price (0.705 cpm_01 lock)
    - ``sl_price``    = leg_start_price ± sl_buffer_ticks
                        (1.0 Fib extreme — beyond invalidation)
    - ``tp1_price``   = nearest opposing LiquidityPool / EqualLevels
    - ``tp2_price``   = bias.DOL on protective side, else fallback RR

NOT in v1 (留 v2 / 后续 EXEC):
    - SOP step 5 explicit "enter with narrative" wait-for-tap (we emit
      ARMED, downstream judges fill)
    - State-machine TRIGGERED / EXPIRED / INVALIDATED transitions
    - Killzone / news hard gate (Patrick lock — soft confluence only)
    - Explicit DealingRange atom (OTEZone implies it)
    - ConfluenceEngine integration (W3-01 EXEC consumes ``specific_flags``
      via the deciding-layer score, not the entry-model trigger path)
"""

from __future__ import annotations

from dataclasses import dataclass
from decimal import Decimal
from uuid import UUID

from ..bias_engine.daily import DailyBiasOutput
from ..pda_engine.models import (
    FVG,
    FVGDirection,
    FVGState,
    HTFPDAOverlapState,
    Inducement,
    InducementState,
    LiquidityPoolState,
    LiquiditySweepState,
    OBState,
    OrderBlock,
    OTEZone,
    OTEZoneState,
    SMTDivergence,
    StructureEventState,
    StructureEventType,
)
from .base import AtomSnapshot, EntryDetectorError
from .models import OTESpecificFlags, Setup, SetupModel, SetupQualityFlags
from .unicorn import (
    _bias_aligned,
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
        # INN-199 弹性原则 (2026-05-08 lock): no NEUTRAL hard gate. Setup
        # direction comes from OTEZone.direction; bias becomes a quality flag.
        active_otes = [z for z in snapshot.ote_zones if z.state == OTEZoneState.ACTIVE]
        if not active_otes:
            return []

        self._validate_snapshot_consistency(snapshot, active_otes)

        setups: list[Setup] = []
        for ote in active_otes:
            target_dir = ote.direction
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

        bias_aligned_flag = _bias_aligned(bias.bias_direction, target_dir)
        if bias_aligned_flag is None:
            bias_explain = (
                f"Step 5: bias direction {bias.bias_direction.value} — soft confluence, "
                "bias_aligned=None (Decision #25 None ≠ False; INN-199 弹性原则)"
            )
        elif bias_aligned_flag is True:
            bias_explain = (
                f"Step 5: bias direction {bias.bias_direction.value} matches OTE direction "
                f"{target_dir.value} (bias_aligned=True)"
            )
        else:
            bias_explain = (
                f"Step 5: bias direction {bias.bias_direction.value} opposes OTE direction "
                f"{target_dir.value} (bias_aligned=False — soft confluence, still ARMED)"
            )

        explain: list[str] = [
            f"Step 3: OTEZone {ote.id} (dir={target_dir.value}) active",
            (
                f"Step 4: {confluence_kind.upper()} {confluence_atom.id} overlaps "
                f"OTE zone [{ote.bottom} .. {ote.top}]"
            ),
            bias_explain,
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

        prior_inducement_swept = self._prior_inducement_swept(snapshot, target_dir, ote)
        smt_divergence_present = self._smt_divergence_present(snapshot, target_dir, ote)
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
            ote=ote,
            bias=bias,
        )

        zone_size_ticks = int((ote.top - ote.bottom) / self._cfg.tick_size)

        quality = SetupQualityFlags(
            bias_aligned=bias_aligned_flag,
            htf_narrative_clear=bias.confidence >= self._cfg.min_bias_confidence,
            near_dol=near_dol_flag,
        )

        specific = OTESpecificFlags(
            overlap_size_ticks=zone_size_ticks,
            dealing_range_clear=True,  # OTEZone presence implies a swing-leg
            entered_at_sweet_spot=None,  # backfilled at fill time (v1+ Order Engine)
            had_recent_sweep=had_sweep,
            had_recent_mss=had_mss,
            prior_inducement_swept=prior_inducement_swept,
            in_killzone_tier=in_killzone_tier,
            smt_divergence_present=smt_divergence_present,
            at_htf_pda_overlap=at_htf_pda_overlap,
        )

        refs: dict[str, UUID] = {"ote_zone": ote.id, confluence_kind: confluence_atom.id}
        if had_mss is True:
            refs["mss"] = self._last_relevant_mss_id(snapshot, target_dir, ote)
        if had_sweep is True:
            refs["sweep"] = self._last_relevant_sweep_id(snapshot, target_dir, ote)
        if prior_inducement_swept is True:
            refs["inducement"] = self._last_relevant_inducement_id(snapshot, target_dir, ote)
        if smt_divergence_present is True:
            refs["smt_divergence"] = self._last_relevant_smt_id(snapshot, target_dir, ote)
        if at_htf_pda_overlap is True:
            refs["htf_pda_overlap"] = self._enclosing_htf_pda_overlap_id(snapshot, entry)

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

    def _prior_inducement_swept(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> bool | None:
        """v1 quality flag — was a directional Inducement swept before the OTE
        leg completed?

        Three-valued (Decision #21):
            None  — no Inducement layer fed into the snapshot
            True  — at least one SWEPT Inducement matching ``target_dir`` has
                    its sweep ts (or minor swing ts when SWEPT) inside the
                    lookback window before ``ote.leg_end_ts``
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
            if _within_lookback(
                sweep_ts, ote.leg_end_ts, self._cfg.confluence_lookback_minutes
            ):
                return True
        return False

    def _smt_divergence_present(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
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
            anchor_ts = (
                smt.confirmed_ts if smt.confirmed_ts is not None else smt.primary_swing_b_ts
            )
            if _within_lookback(
                anchor_ts, ote.leg_end_ts, self._cfg.confluence_lookback_minutes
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
        ote: OTEZone,
        bias: DailyBiasOutput,
    ) -> bool | None:
        dol = bias.draw_on_liquidity_target
        if dol is None:
            return None
        zone_size = ote.top - ote.bottom
        threshold = (
            zone_size
            * Decimal(self._cfg.near_dol_overlap_multiple)
            / Decimal(self._cfg.sl_buffer_ticks)
            if zone_size > 0
            else Decimal(0)
        )
        return abs(dol - entry) <= max(threshold, Decimal("1"))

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

    def _last_relevant_inducement_id(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> UUID:
        relevant: list[Inducement] = [
            ind
            for ind in snapshot.inducements
            if ind.direction == target_dir
            and ind.state == InducementState.SWEPT
            and _within_lookback(
                ind.swept_ts if ind.swept_ts is not None else ind.minor_swing_ts,
                ote.leg_end_ts,
                self._cfg.confluence_lookback_minutes,
            )
        ]
        relevant.sort(
            key=lambda ind: ind.swept_ts if ind.swept_ts is not None else ind.minor_swing_ts,
            reverse=True,
        )
        return relevant[0].id

    def _last_relevant_smt_id(
        self,
        snapshot: AtomSnapshot,
        target_dir: FVGDirection,
        ote: OTEZone,
    ) -> UUID:
        relevant: list[SMTDivergence] = [
            smt
            for smt in snapshot.smt_divergences
            if smt.direction == target_dir
            and _within_lookback(
                smt.confirmed_ts if smt.confirmed_ts is not None else smt.primary_swing_b_ts,
                ote.leg_end_ts,
                self._cfg.confluence_lookback_minutes,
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
        self,
        snapshot: AtomSnapshot,
        entry: Decimal,
    ) -> UUID:
        for ov in snapshot.htf_pda_overlaps:
            if ov.state != HTFPDAOverlapState.ACTIVE:
                continue
            if ov.price_zone.bottom <= entry <= ov.price_zone.top:
                return ov.id
        raise EntryDetectorError(
            "no enclosing ACTIVE HTFPDAOverlap for entry — caller invariant broken"
        )


__all__ = ["OTEEntryConfig", "OTEEntryDetector"]
