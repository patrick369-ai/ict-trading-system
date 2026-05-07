"""Confluence engine v0.2 — 7 outer calculator + 3 timing inner.

Per `docs/m2/confluence_layer_contract.md` §4A.

Each calculator is a pure function — no I/O, no `time.now`, no random. Identical
inputs ⇒ identical Decimal output. Caller `ConfluenceEngine.evaluate(...)` aggregates
calculator results into the final `ConfluenceScore`.

Each calculator returns ``CalculatorResult(subscore, evidence, notes)``;
``subscore is None`` ⇒ degraded dim (does not contribute to weighted aggregation
but is recorded in `ConfluenceScore.degraded_dimensions`).
``subscore Decimal[0, 1]`` ⇒ valid dim.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from decimal import Decimal
from typing import TYPE_CHECKING
from uuid import UUID

from ..bias_engine.daily import DailyBiasOutput
from ..core import SetupModel
from ..data_pipeline.models import Timeframe
from ..entry_engine.models import Setup
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import (
    Direction,
    EntityRef,
    EventStatus,
    MarketStructureEvent,
    PriceZone,
)
from ..planning.models import MarketNarrative
from .config import (
    BiasAlignmentConfig,
    EcProximityConfig,
    EventConfluenceConfig,
    GeometryConfig,
    HtfPdaOverlapConfig,
    KeyLevelProximityConfig,
    KillzoneTierConfig,
    MacroWindowConfig,
    PdZoneConfig,
    TimingContextConfig,
)
from .models import TimingContextInnerDimension

if TYPE_CHECKING:
    from ..time_engine.models import TimingContext


_QUANTIZE = Decimal("0.0001")
_PDA_EVENT_TYPES: frozenset[str] = frozenset({"fvg", "order_block", "breaker_block", "bpr"})
_KEY_LEVEL_ATTRIBUTES: frozenset[str] = frozenset({"PWH", "PWL", "PMH", "PML", "PDH", "PDL"})
_EVENT_TYPES_FOR_CONFLUENCE: frozenset[str] = frozenset(
    {
        "liquidity_sweep",
        "mss",
        "displacement",
        "bos",
        "cisd",
        "inducement",
        "inducement_swept",
    }
)


@dataclass(frozen=True, slots=True)
class CalculatorResult:
    """One calculator's return shape."""

    subscore: Decimal | None
    evidence: list[EntityRef] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)


@dataclass(frozen=True, slots=True)
class TimingCalculatorResult:
    """Timing context calculator — adds the 3 inner subscore breakdown."""

    subscore: Decimal | None
    evidence: list[EntityRef] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)
    inner_subscores: dict[TimingContextInnerDimension, Decimal | None] = field(default_factory=dict)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_QUANTIZE)


def _zones_overlap(a: PriceZone, b: PriceZone) -> bool:
    """Closed-interval overlap test on two price zones."""
    return not (a.top < b.bottom or b.top < a.bottom)


def _resolve_event(snapshot: MarketStateSnapshot, ref: EntityRef) -> MarketStructureEvent | None:
    return snapshot.resolve_ref(ref)


def _setup_entry_zone(setup: Setup, snapshot: MarketStateSnapshot) -> PriceZone | None:
    """Reconstruct the setup entry zone from supporting atoms.

    Returns the price_zone of the highest-priority supporting atom (FVG / OTE
    zone / Breaker / Order Block). Returns None when no zone is available.
    """
    role_priority = ("fvg", "ote_zone", "breaker", "breaker_block", "order_block")
    for role in role_priority:
        atom_id = setup.supporting_atom_refs.get(role)
        if atom_id is None:
            continue
        for ev in (*snapshot.active_events, *snapshot.recent_events):
            if ev.id == atom_id and ev.price_zone is not None:
                return ev.price_zone
    return None


# ---------------------------------------------------------------------------
# 4A.1 — HTF PDA Overlap
# ---------------------------------------------------------------------------


def compute_htf_pda_overlap(
    *,
    setup: Setup,
    snapshot: MarketStateSnapshot,
    narrative: MarketNarrative | None,
    cfg: HtfPdaOverlapConfig,
) -> CalculatorResult:
    """Count timeframes (M15/H1/H4) whose active PDA atoms overlap setup.entry_zone.

    overlap_count: 3 → 1.0; 2 → 0.7; 1 → 0.4; 0 → 0.1 (real "we looked, no overlap" signal).

    Degrade path: narrative is None or has no DOL hint → None.
    """
    if narrative is None:
        return CalculatorResult(None, [], ["htf_pda_overlap: no narrative"])

    dol_hint = getattr(narrative, "dol_hierarchy", None)
    has_dol = bool(dol_hint) or narrative.draw_on_liquidity is not None
    if not has_dol:
        return CalculatorResult(
            None, [], ["htf_pda_overlap: no narrative.dol_hierarchy or draw_on_liquidity"]
        )

    entry_zone = _setup_entry_zone(setup, snapshot)
    overlap_count = 0
    evidence: list[EntityRef] = [
        EntityRef(kind="market_narrative", id=narrative.id, context="planning")
    ]
    notes: list[str] = []

    for tf in cfg.htf_timeframes:
        tf_state = snapshot.timeframe_states.get(tf)
        if tf_state is None:
            notes.append(f"htf_pda_overlap: tf {tf.value} state missing")
            continue
        tf_overlapped = False
        for ref in tf_state.active_pda_refs:
            event = _resolve_event(snapshot, ref)
            if event is None:
                continue
            if event.event_type not in _PDA_EVENT_TYPES:
                continue
            if event.direction is not None and event.direction != setup.direction:
                continue
            if event.price_zone is None:
                continue
            if entry_zone is None or _zones_overlap(event.price_zone, entry_zone):
                tf_overlapped = True
                evidence.append(ref)
        if tf_overlapped:
            overlap_count += 1

    if overlap_count >= 3:
        sub = cfg.full_overlap_score
    elif overlap_count == 2:
        sub = cfg.two_tf_score
    elif overlap_count == 1:
        sub = cfg.one_tf_score
    else:
        sub = cfg.zero_tf_score

    notes.append(f"htf_pda_overlap_count={overlap_count}")
    return CalculatorResult(_quantize(sub), evidence, notes)


# ---------------------------------------------------------------------------
# 4A.2 — Key Level Proximity
# ---------------------------------------------------------------------------


def compute_key_level_proximity(
    *,
    setup: Setup,
    snapshot: MarketStateSnapshot,
    daily_bias: DailyBiasOutput | None,
    cfg: KeyLevelProximityConfig,
) -> CalculatorResult:
    """Distance from entry to nearest ICT key level (PDH/PDL/PWH/PWL/PMH/PML),
    normalized by ATR(H1). near (≤ 0.25 ATR) → 1.0; far (≥ 2.0 ATR) → 0.0.
    """
    candidates: list[Decimal] = []
    evidence: list[EntityRef] = []
    notes: list[str] = []

    # source 1: daily_bias.pdh_level / pdl_level (no UUID on DailyBiasOutput; we
    # record matches only in `notes`, not in evidence — daily_bias is not a
    # contract-level EntityRef in current models).
    if daily_bias is not None:
        for level_field in ("pdh_level", "pdl_level"):
            lvl = getattr(daily_bias, level_field, None)
            if lvl is not None:
                candidates.append(Decimal(str(lvl)))
                notes.append(f"key_level: daily_bias.{level_field}={lvl}")

    # source 2: snapshot.liquidity_map.draw_candidates with key-level attribute
    for ref in snapshot.liquidity_map.draw_candidates:
        event = _resolve_event(snapshot, ref)
        if event is None:
            continue
        attr = event.quality_flags.get("attribute")
        price = event.price_level
        if isinstance(attr, str) and attr in _KEY_LEVEL_ATTRIBUTES and price is not None:
            candidates.append(Decimal(str(price)))
            evidence.append(ref)

    if not candidates:
        return CalculatorResult(None, evidence, [*notes, "key_level_proximity: no candidates"])

    atr = _atr_for_timeframe(snapshot, cfg.atr_timeframe)
    if atr is None or atr <= 0:
        return CalculatorResult(
            None,
            evidence,
            [*notes, f"key_level_proximity: no ATR for tf {cfg.atr_timeframe.value}"],
        )

    distances = [abs(setup.entry_price - lvl) / atr for lvl in candidates]
    nearest = min(distances)
    if nearest <= cfg.too_close_atr_threshold:
        sub = Decimal("1.0")
    elif nearest >= cfg.too_far_atr_threshold:
        sub = Decimal("0.0")
    else:
        ratio = (cfg.too_far_atr_threshold - nearest) / (
            cfg.too_far_atr_threshold - cfg.too_close_atr_threshold
        )
        sub = ratio if ratio >= 0 else Decimal("0.0")

    return CalculatorResult(
        _quantize(sub),
        evidence,
        [*notes, f"nearest_key_level_atr={_quantize(nearest)}"],
    )


def _atr_for_timeframe(snapshot: MarketStateSnapshot, tf: Timeframe) -> Decimal | None:
    """Best-effort ATR(14) approximation from `recent_candles[tf]`.

    Returns None when no candles exist for the timeframe. Uses up to 14 most
    recent candles. The True Range definition (Wilder 1978) extended for the
    first bar uses high-low as TR (no prev close).
    """
    candles = snapshot.recent_candles.get(tf)
    if candles is None or len(candles) < 1:
        return None
    window = candles[-14:] if len(candles) >= 14 else candles
    trs: list[Decimal] = []
    prev_close: Decimal | None = None
    for c in window:
        if prev_close is None:
            tr = c.high - c.low
        else:
            tr = max(c.high - c.low, abs(c.high - prev_close), abs(c.low - prev_close))
        trs.append(tr)
        prev_close = c.close
    if not trs:
        return None
    total = sum(trs, Decimal("0"))
    return total / Decimal(len(trs))


# ---------------------------------------------------------------------------
# 4A.3 — PD Zone (Premium / Discount / Equilibrium)
# ---------------------------------------------------------------------------


def compute_pd_zone(
    *,
    setup: Setup,
    snapshot: MarketStateSnapshot,
    cfg: PdZoneConfig,
) -> CalculatorResult:
    """Premium/Discount/Equilibrium quadrant of the entry inside H4 dealing range.

    BULLISH expects discount (low pos) → high score.
    BEARISH expects premium (high pos) → high score.
    NEUTRAL direction → degrade None (per §4A.3).
    """
    dr = _derive_dealing_range(snapshot, cfg.dealing_range_tf)
    if dr is None:
        return CalculatorResult(None, [], ["pd_zone: no dealing range derivable"])
    low, high, dr_evidence = dr
    if high <= low:
        return CalculatorResult(None, dr_evidence, ["pd_zone: degenerate dealing range"])

    if setup.direction == Direction.NEUTRAL:
        return CalculatorResult(None, dr_evidence, ["pd_zone: NEUTRAL direction → degrade"])

    pos = (setup.entry_price - low) / (high - low)
    if setup.direction == Direction.BULLISH:
        sub = max(Decimal("0"), Decimal("1.0") - pos)
    else:
        sub = max(Decimal("0"), pos)

    sub = min(sub, Decimal("1.0"))
    return CalculatorResult(
        _quantize(sub),
        dr_evidence,
        [f"pd_zone_pos={_quantize(pos)}"],
    )


def _derive_dealing_range(
    snapshot: MarketStateSnapshot,
    tf: Timeframe,
) -> tuple[Decimal, Decimal, list[EntityRef]] | None:
    """Derive (low, high, evidence) for the dealing range on `tf`.

    Strategy: prefer `tf_state.active_liquidity_refs` (BSL / SSL pools) for the
    extremes; fall back to `recent_candles[tf]` min/max.
    """
    tf_state = snapshot.timeframe_states.get(tf)
    evidence: list[EntityRef] = []
    high_candidate: Decimal | None = None
    low_candidate: Decimal | None = None

    if tf_state is not None:
        for ref in tf_state.active_liquidity_refs:
            event = _resolve_event(snapshot, ref)
            if event is None or event.price_level is None:
                continue
            attr = event.quality_flags.get("pool_type") or event.quality_flags.get("attribute")
            kind_marker = ""
            if isinstance(attr, str):
                kind_marker = attr.upper()
            event_marker = event.event_type.upper()
            is_high = "BSL" in kind_marker or "HIGH" in kind_marker or "BSL" in event_marker
            is_low = "SSL" in kind_marker or "LOW" in kind_marker or "SSL" in event_marker
            if not (is_high or is_low):
                continue
            evidence.append(ref)
            if is_high and (high_candidate is None or event.price_level > high_candidate):
                high_candidate = event.price_level
            if is_low and (low_candidate is None or event.price_level < low_candidate):
                low_candidate = event.price_level

    if high_candidate is None or low_candidate is None:
        candles = snapshot.recent_candles.get(tf)
        if candles:
            if low_candidate is None:
                low_candidate = min(c.low for c in candles)
            if high_candidate is None:
                high_candidate = max(c.high for c in candles)

    if high_candidate is None or low_candidate is None:
        return None
    return low_candidate, high_candidate, evidence


# ---------------------------------------------------------------------------
# 4A.4 — Event Confluence
# ---------------------------------------------------------------------------


def compute_event_confluence(
    *,
    setup: Setup,
    snapshot: MarketStateSnapshot,
    cfg: EventConfluenceConfig,
) -> CalculatorResult:
    """Sum weight_per_event for matched same-direction events ∈ active+recent
    within `recent_events_lookback_bars`. cap 1.0.
    """
    bar_seconds = setup.timeframe.seconds()
    lookback_seconds = cfg.recent_events_lookback_bars * bar_seconds

    evidence: list[EntityRef] = []
    matched_kinds: list[str] = []
    weight_sum = Decimal("0")
    seen_event_ids: set[UUID] = set()

    for event in (*snapshot.active_events, *snapshot.recent_events):
        if event.id in seen_event_ids:
            continue
        if event.event_type not in _EVENT_TYPES_FOR_CONFLUENCE:
            continue
        if event.direction is not None and event.direction != setup.direction:
            continue
        delta = (setup.formation_ts - event.formed_at).total_seconds()
        if delta < 0 or delta > lookback_seconds:
            continue

        key = _classify_event(event)
        if key is None:
            continue
        weight = cfg.weight_per_event.get(key)
        if weight is None:
            continue
        weight_sum += weight
        evidence.append(event.ref)
        matched_kinds.append(key)
        seen_event_ids.add(event.id)

    if not matched_kinds:
        return CalculatorResult(
            Decimal("0.0000"),
            evidence,
            ["event_confluence: no matching same-direction events in lookback"],
        )

    sub = min(weight_sum, Decimal("1.0"))
    return CalculatorResult(
        _quantize(sub),
        evidence,
        [f"event_confluence_kinds={sorted(set(matched_kinds))}"],
    )


def _classify_event(event: MarketStructureEvent) -> str | None:
    """Map an event into the yaml weight_per_event key, or None to skip."""
    et = event.event_type
    flags = event.quality_flags
    if et == "liquidity_sweep":
        if flags.get("had_reversal") is True:
            return "liquidity_sweep_with_reversal"
        return None
    if et == "inducement_swept":
        return "inducement_swept"
    if et == "inducement" and flags.get("swept") is True:
        return "inducement_swept"
    if et == "mss" and event.status == EventStatus.CONFIRMED:
        return "mss_confirmed_same_direction"
    if et == "displacement":
        return "displacement_recent"
    if et == "bos":
        return "bos_recent"
    if et == "cisd":
        return "cisd_present"
    return None


# ---------------------------------------------------------------------------
# 4A.5 — Bias Alignment (4-tier narrative aggregator coherence)
# ---------------------------------------------------------------------------


def compute_bias_alignment(
    *,
    setup: Setup,
    narrative: MarketNarrative | None,
    cfg: BiasAlignmentConfig,
) -> CalculatorResult:
    """4-component aggregation:

    A — directional_bias same-direction (1.0 / 0.5 NEUTRAL / 0.0 opposite)
    B — confidence (linear ramp through low/high thresholds)
    C — 4-tier engine_versions coherence (n_tiers/4) — degrades None when bias
        aggregator (`bias_layer_contract.md` §17 CCR draft) hasn't shipped
        engine_versions field
    D — aggregator_warnings count (1 - 0.1 * n_warnings, clamped >= 0)
    """
    if narrative is None:
        return CalculatorResult(None, [], ["bias_alignment: no narrative"])

    notes: list[str] = []
    evidence = [EntityRef(kind="market_narrative", id=narrative.id, context="planning")]

    if narrative.directional_bias == Direction.NEUTRAL:
        a: Decimal | None = Decimal("0.5")
    elif narrative.directional_bias == setup.direction:
        a = Decimal("1.0")
    else:
        a = Decimal("0.0")

    conf = Decimal(str(narrative.confidence))
    low = cfg.bias_confidence_low_threshold
    high = cfg.bias_confidence_high_threshold
    if conf <= 0:
        b: Decimal | None = Decimal("0.0")
    elif conf < low:
        b = (conf / low) * Decimal("0.4")
    elif conf < high:
        b = Decimal("0.4") + ((conf - low) / (high - low)) * Decimal("0.4")
    elif conf >= Decimal("1.0"):
        b = Decimal("1.0")
    else:
        b = Decimal("0.8") + ((conf - high) / (Decimal("1.0") - high)) * Decimal("0.2")
    if b is not None and b > Decimal("1.0"):
        b = Decimal("1.0")

    engine_versions = getattr(narrative, "engine_versions", None) or {}
    aligned_tiers = [name for name in cfg.tier_priority if name in engine_versions]
    n_tiers = len(aligned_tiers)
    if n_tiers == 0:
        c: Decimal | None = None
    else:
        c = Decimal(n_tiers) / Decimal("4.0")
    notes.append(f"aligned_tiers={aligned_tiers}")

    warnings = getattr(narrative, "aggregator_warnings", None)
    if warnings is None:
        warnings = list(narrative.warnings)
    n_warn = len(warnings)
    d: Decimal | None = max(Decimal("0"), Decimal("1.0") - Decimal(str(n_warn)) * Decimal("0.1"))
    notes.append(f"warnings_count={n_warn}")

    parts = [x for x in (a, b, c, d) if x is not None]
    if not parts:
        return CalculatorResult(None, evidence, [*notes, "bias_alignment: all components None"])
    sub = sum(parts, Decimal("0")) / Decimal(len(parts))
    return CalculatorResult(_quantize(sub), evidence, notes)


# ---------------------------------------------------------------------------
# 4A.6 — Geometry
# ---------------------------------------------------------------------------


def compute_geometry(
    *,
    setup: Setup,
    snapshot: MarketStateSnapshot,
    cfg: GeometryConfig,
) -> CalculatorResult:
    """A (zone size sanity U-shape) + B (freshness ramp) + C (model-specific).

    Unicorn C: overlap_size_ticks tier (8+ → 1.0; 3+ → 0.7; 1+ → 0.4; 0 → 0.2)
    OTE     C: 0.705 sweet-spot proximity (deviation ≤ tight_band → 1.0; ≤ loose_band → 0.7; else 0.4)
    """
    notes: list[str] = []
    evidence: list[EntityRef] = []

    entry_zone = _setup_entry_zone(setup, snapshot)
    if entry_zone is None:
        return CalculatorResult(None, [], ["geometry: cannot derive entry_zone"])

    tick_size = cfg.default_tick_size
    if tick_size <= 0:
        return CalculatorResult(None, [], ["geometry: invalid tick_size"])
    zone_size_ticks = (entry_zone.top - entry_zone.bottom) / tick_size
    a = _zone_size_score(zone_size_ticks, cfg)
    notes.append(f"zone_size_ticks={_quantize(zone_size_ticks)}")

    b = _zone_freshness_score(setup, snapshot, cfg)
    notes.append(f"freshness_score={b}")

    c = _model_overlap_score(setup, cfg)
    notes.append(f"model_score={c}")

    parts = [x for x in (a, b, c) if x is not None]
    if not parts:
        return CalculatorResult(None, evidence, [*notes, "geometry: all components None"])
    sub = sum(parts, Decimal("0")) / Decimal(len(parts))
    return CalculatorResult(_quantize(sub), evidence, notes)


def _zone_size_score(zone_size_ticks: Decimal, cfg: GeometryConfig) -> Decimal:
    narrow = Decimal(cfg.zone_too_narrow_ticks)
    wide = Decimal(cfg.zone_too_wide_ticks)
    if zone_size_ticks <= narrow or zone_size_ticks >= wide:
        return Decimal("0.3")
    mid = (narrow + wide) / Decimal("2")
    half = (wide - narrow) / Decimal("2")
    if half <= 0:
        return Decimal("0.3")
    deviation = abs(zone_size_ticks - mid) / half
    score = Decimal("1.0") - deviation * Decimal("0.5")
    return max(Decimal("0"), min(Decimal("1.0"), score))


def _zone_freshness_score(
    setup: Setup, snapshot: MarketStateSnapshot, cfg: GeometryConfig
) -> Decimal | None:
    fvg_id = setup.supporting_atom_refs.get("fvg")
    formed_at = None
    if fvg_id is not None:
        for ev in (*snapshot.active_events, *snapshot.recent_events):
            if ev.id == fvg_id:
                formed_at = ev.formed_at
                break
    if formed_at is None:
        return None
    bar_seconds = setup.timeframe.seconds()
    if bar_seconds <= 0:
        return None
    delta = (setup.formation_ts - formed_at).total_seconds()
    bars = Decimal(str(delta)) / Decimal(bar_seconds)
    if bars < 0:
        bars = Decimal("0")
    if bars >= cfg.freshness_max_bars_since_formed:
        return Decimal("0")
    return Decimal("1.0") - (bars / Decimal(cfg.freshness_max_bars_since_formed))


def _model_overlap_score(setup: Setup, cfg: GeometryConfig) -> Decimal | None:
    if setup.model_name == SetupModel.UNICORN:
        ticks = setup.quality_flags.overlap_size_ticks
        if ticks is None:
            return None
        if ticks >= 8:
            return Decimal("1.0")
        if ticks >= 3:
            return Decimal("0.7")
        if ticks >= 1:
            return Decimal("0.4")
        return Decimal("0.2")
    if setup.model_name == SetupModel.OTE:
        retrace = _ote_retrace_pct(setup)
        if retrace is None:
            return None
        deviation = abs(retrace - cfg.ote_sweet_spot)
        if deviation <= cfg.ote_tight_band:
            return Decimal("1.0")
        if deviation <= cfg.ote_loose_band:
            return Decimal("0.7")
        return Decimal("0.4")
    return None


def _ote_retrace_pct(setup: Setup) -> Decimal | None:
    """Read OTE retrace percentage from quality_flags.

    `SetupQualityFlags.entered_at_sweet_spot` is the v0 boolean proxy; True ⇒
    treat as exact 0.705; False ⇒ treat as 0.5 (off the sweet spot); None ⇒ None.
    """
    if setup.quality_flags.entered_at_sweet_spot is True:
        return Decimal("0.705")
    if setup.quality_flags.entered_at_sweet_spot is False:
        return Decimal("0.5")
    return None


# ---------------------------------------------------------------------------
# 4A.7 — Timing Context (3 inner sub-components)
# ---------------------------------------------------------------------------


def compute_timing_context(
    *,
    setup: Setup,
    narrative: MarketNarrative | None,
    timing: TimingContext | None,
    cfg: TimingContextConfig,
    inner_weights: dict[TimingContextInnerDimension, Decimal],
    ec_distance_hours: Decimal | None = None,
) -> TimingCalculatorResult:
    """Aggregate 3 inner subscores into the outer timing_context subscore.

    macro_window weight default 0.50 / killzone_tier 0.33 / ec_proximity 0.17.
    Outer aggregation renormalizes across non-None inner subscores. All inner
    None → outer None graceful-degrade.
    """
    notes: list[str] = []

    m_inner = _macro_window_inner(timing, cfg.macro_window)
    notes.append(f"macro_inner={m_inner}")

    k_inner = _killzone_inner(setup, narrative, timing, cfg.killzone_tier)
    notes.append(f"killzone_inner={k_inner}")

    e_inner = _ec_proximity_inner(ec_distance_hours, cfg.ec_proximity)
    notes.append(f"ec_inner={e_inner}")

    inner: dict[TimingContextInnerDimension, Decimal | None] = {
        TimingContextInnerDimension.MACRO_WINDOW: m_inner,
        TimingContextInnerDimension.KILLZONE_TIER: k_inner,
        TimingContextInnerDimension.EC_PROXIMITY: e_inner,
    }
    valid_weight_sum = sum(
        (inner_weights[d] for d in inner if inner[d] is not None),
        Decimal("0"),
    )
    if valid_weight_sum <= 0:
        return TimingCalculatorResult(None, [], notes, inner)

    weighted = Decimal("0")
    for d, val in inner.items():
        if val is not None:
            weighted += inner_weights[d] * val
    outer = weighted / valid_weight_sum
    return TimingCalculatorResult(_quantize(outer), [], notes, inner)


def _macro_window_inner(
    timing: TimingContext | None, cfg: MacroWindowConfig
) -> Decimal | None:
    if timing is None:
        return cfg.unknown_score
    if timing.in_macro:
        return cfg.active_score
    return cfg.inactive_score


def _killzone_inner(
    setup: Setup,
    narrative: MarketNarrative | None,
    timing: TimingContext | None,
    cfg: KillzoneTierConfig,
) -> Decimal | None:
    if timing is not None and timing.in_killzone is not None:
        tier_value = timing.in_killzone.value
        if tier_value == "ny_am":
            return cfg.ny_am_score
        if tier_value in {"london_open", "london_close"}:
            return cfg.london_score
        if tier_value == "ny_pm":
            return cfg.ny_pm_score
        if tier_value == "asia":
            return cfg.asia_score

    # TimingContext present but no killzone → real "dead zone"
    if timing is not None and timing.in_killzone is None:
        return cfg.dead_zone_score

    # Fallback A: narrative session_state string match
    if narrative is not None and narrative.session_state is not None:
        session_label = narrative.session_state.session.lower()
        if "ny_am" in session_label or "ny am" in session_label or "morning" in session_label:
            return cfg.ny_am_score
        if "london" in session_label:
            return cfg.london_score
        if "ny_pm" in session_label or "ny pm" in session_label or "afternoon" in session_label:
            return cfg.ny_pm_score
        if "asia" in session_label:
            return cfg.asia_score

    # Fallback B: setup.quality_flags.killzone bool
    kz = setup.quality_flags.killzone
    if kz is True:
        return cfg.ny_am_score
    if kz is False:
        return cfg.dead_zone_score

    return cfg.unknown_score


def _ec_proximity_inner(
    distance_hours: Decimal | None, cfg: EcProximityConfig
) -> Decimal | None:
    if distance_hours is None:
        return cfg.unknown_score
    if distance_hours < 0:
        return cfg.very_near_score
    if distance_hours < cfg.near_hours_threshold:
        return cfg.very_near_score
    if distance_hours < cfg.medium_hours_threshold:
        return cfg.near_score
    if distance_hours < cfg.far_hours_threshold:
        return cfg.medium_score
    return cfg.far_score


__all__ = [
    "CalculatorResult",
    "TimingCalculatorResult",
    "compute_bias_alignment",
    "compute_event_confluence",
    "compute_geometry",
    "compute_htf_pda_overlap",
    "compute_key_level_proximity",
    "compute_pd_zone",
    "compute_timing_context",
]
