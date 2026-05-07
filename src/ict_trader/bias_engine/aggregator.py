"""Narrative Aggregator — M2 INN-163 v0.1.

Pure-function aggregator that converges 4 bias-engine outputs (daily,
weekly, session, intraday) into a single ``MarketNarrative`` per
``docs/m2/bias_layer_contract.md`` §7. Implementation collapsed into a
single module per the INN-163 issue's "唯一 scope" directive
(``src/ict_trader/bias_engine/aggregator.py``); spec §7.1 sketches a
multi-file split (priority / dol_hierarchy / confidence / regime /
models) but the issue narrows the writable surface to a single file —
the algorithmic contracts (§7.4 / §7.5 / §7.6 / §7.10) are honoured
identically.

Pipeline summary (per spec §7.3):

    1. Caller (scheduler / cli / paper-run) supplies the 4 latest
       bias outputs (any may be ``None`` = engine missing) plus a
       ``current_ts`` (UTC-aware) + ``snapshot_id`` + ``instrument``.
    2. ``required_engines(current_ts)`` decides which subset must be
       present given the calendar weekday + ET window (§7.5 table).
       Missing required → return ``None`` (fail-closed; planning skips
       plan build).
    3. ``resolve_directional_bias`` walks priority order
       ``intraday > session > daily > weekly`` (§7.4.2). First
       non-NEUTRAL output with confidence ≥ ``min_directional_confidence``
       wins. All other engines that disagree contribute warnings
       (``"<engine>_disagrees:<dir>"``) for risk-side downstream.
    4. ``resolve_confidence`` is a geometric mean of contributing
       confidences with disagreement-inversion penalty + cap by chosen
       source (§7.4.3 — geometric chosen so disagreement is
       multiplicative, not additive).
    5. ``resolve_weekly_profile`` / ``resolve_daily_profile`` /
       ``resolve_session_state`` / ``resolve_market_regime`` derive
       the narrative tag fields (§7.4.5-§7.4.8). The intraday
       ``MatchedDailyProfile`` → ``DailyProfile`` mapping table from
       §6.5 is encoded in ``_INTRADAY_TO_DAILY_PROFILE``.
    6. ``resolve_dol_hierarchy`` stacks Draw-on-Liquidity targets in
       HTF→LTF order (§7.10). Intraday lacks an explicit DOL field so
       we proxy from daily.draw_on_liquidity_target with a warning.
       Optional dedupe by tick proximity (1.25 NQ points = 5 ticks).
    7. ``compose_reasoning`` concatenates each engine's narrative_reason
       under a section header (§7.6). No second-pass LLM (§1.2.6).
    8. ``MarketNarrative`` is constructed with all CCR-0008 / CCR-0009
       / CCR-0010 fields populated:
         - dol_hierarchy: list[DOLEntry]
         - evidence: [] (v0 — detector wiring deferred to v0.1+)
         - aggregator_warnings: list[str]
         - engine_versions: dict[str, str]
         - aggregator_version: "v0.1"

Determinism guarantees (per spec §1.3.8):
    - No I/O (no Redis, no LLM, no PG)
    - No randomness (all stable sorts on string keys / enum order)
    - No time dependency beyond caller-supplied ``current_ts``
    - Same 4 inputs + ``current_ts`` → byte-identical narrative
      (modulo the auto-generated ``MarketNarrative.id`` UUID; caller
      can pin via ``MarketNarrative(id=..., ...)`` if reproducible
      replay is required)

Versioning (spec §13.2): ``aggregator_version`` bumps on conflict
resolution / formula change; bump rules in §13.3.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from uuid import UUID
from zoneinfo import ZoneInfo

from ..market_structure.models import Direction, EntityRef
from ..planning.models import (
    DailyProfile,
    DOLEntry,
    MarketNarrative,
    MarketRegime,
    SessionPermission,
    SessionState,
    WeeklyProfile,
)
from .daily import BiasDirection, DailyBiasOutput, ExpectedDayType
from .intraday import (
    IntradayBiasOutput,
    MatchedDailyProfile,
)
from .session import SessionBiasOutput
from .weekly import (
    WeeklyBiasOutput,
    WeeklyPricePosition,
    WeeklyProfileID,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Version + identity constants
# ---------------------------------------------------------------------------

AGGREGATOR_VERSION = "v0.1"

# Spec §7.4.1 default priority order (Patrick lock; yaml override
# allowed but default unchanged without spec revision).
_DEFAULT_PRIORITY_ORDER: tuple[str, ...] = ("intraday", "session", "daily", "weekly")

# Spec §7.4.2 default min directional confidence threshold.
_DEFAULT_MIN_DIRECTIONAL_CONFIDENCE = 0.45

# Spec §7.4.8 — confidence floor below which market_regime degrades to
# NO_TRADE (planning §5.0 fail-closed will then reject).
_REGIME_NO_TRADE_CONFIDENCE_FLOOR = 0.4

# Spec §7.10 — proximity threshold for DOL stack dedupe (NQ tick = 0.25;
# 5 ticks = 1.25 points).
_DOL_DEDUPE_TICK_THRESHOLD = Decimal("1.25")

# Spec §7.6 — reasoning truncation per-engine ceiling when total > 8000.
_REASONING_PER_ENGINE_TRUNCATE = 1500
_REASONING_TOTAL_THRESHOLD = 8000


# ---------------------------------------------------------------------------
# AggregatorConfig
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AggregatorConfig:
    """Tunable aggregator parameters; defaults match spec §14.1.

    A frozen dataclass (not Pydantic) since these are caller-side
    runtime knobs not subject to Pydantic v2 round-trip / serialization.
    Caller (scheduler / paper-run) constructs once at boot and passes
    the same instance into every ``aggregate(...)`` call.
    """

    priority_order: tuple[str, ...] = _DEFAULT_PRIORITY_ORDER
    min_directional_confidence: float = _DEFAULT_MIN_DIRECTIONAL_CONFIDENCE
    dol_dedupe_tick_threshold: Decimal = _DOL_DEDUPE_TICK_THRESHOLD
    reasoning_per_engine_truncate: int = _REASONING_PER_ENGINE_TRUNCATE
    reasoning_total_threshold: int = _REASONING_TOTAL_THRESHOLD
    regime_no_trade_confidence_floor: float = _REGIME_NO_TRADE_CONFIDENCE_FLOOR

    # Required-engine windows (spec §7.5 — `tue_fri_07_17` etc.). Frozenset
    # so the dataclass stays hashable. The default sketches the §7.5
    # algorithm; downstream callers usually leave this alone.
    required_engines_mon_pre_open: frozenset[str] = field(
        default_factory=lambda: frozenset({"weekly"})
    )
    required_engines_mon_06_07: frozenset[str] = field(
        default_factory=lambda: frozenset({"weekly", "daily"})
    )
    required_engines_mon_07_12: frozenset[str] = field(
        default_factory=lambda: frozenset({"weekly", "daily", "intraday", "session"})
    )
    required_engines_tue_fri_06_07: frozenset[str] = field(
        default_factory=lambda: frozenset({"daily"})
    )
    required_engines_tue_fri_07_17: frozenset[str] = field(
        default_factory=lambda: frozenset({"daily", "intraday", "session"})
    )
    required_engines_default: frozenset[str] = field(
        default_factory=lambda: frozenset({"daily"})
    )

    def __post_init__(self) -> None:
        if set(self.priority_order) != {"intraday", "session", "daily", "weekly"}:
            raise ValueError(
                "AggregatorConfig.priority_order must be a permutation of "
                "{'intraday', 'session', 'daily', 'weekly'}; got "
                f"{self.priority_order!r}"
            )
        if not 0.0 <= self.min_directional_confidence <= 1.0:
            raise ValueError(
                "AggregatorConfig.min_directional_confidence must be in [0, 1]"
            )
        if not 0.0 <= self.regime_no_trade_confidence_floor <= 1.0:
            raise ValueError(
                "AggregatorConfig.regime_no_trade_confidence_floor must be in [0, 1]"
            )


# ---------------------------------------------------------------------------
# Direction + enum mappings (compile-time)
# ---------------------------------------------------------------------------

# Spec §7.4.2 — BiasDirection (engine envelope) → Direction (planning).
# The two enums share semantic meaning but use different string casing
# (``BULLISH`` vs ``bullish``); this dict is the single bridge.
_BIAS_TO_DIRECTION: dict[BiasDirection, Direction] = {
    BiasDirection.BULLISH: Direction.BULLISH,
    BiasDirection.BEARISH: Direction.BEARISH,
    BiasDirection.NEUTRAL: Direction.NEUTRAL,
}

# Spec §3.3 — daily engine ``ExpectedDayType`` ↔ ``DailyProfile`` (T1..T8
# + UNKNOWN). Daily uses ``T1_TREND_BULLISH`` / ``T7_RANGE_OR_INSIDE``
# / ``T8_MIDDAY_REVERSAL`` whereas planning uses
# ``T1_TREND_BULLISH_OLHC`` / ``T7_RANGE_OR_INSIDE_DAY`` /
# ``T8_REVERSAL_DAY_MIDDAY_PIVOT``. Explicit mapping avoids the
# reflection-based coercion (``DailyProfile(daily.expected_day_type.value)``)
# from spec §7.4.6 quietly raising on the rename mismatch.
_DAILY_EXPECTED_TO_PROFILE: dict[ExpectedDayType, DailyProfile] = {
    ExpectedDayType.T1_TREND_BULLISH: DailyProfile.T1_TREND_BULLISH_OLHC,
    ExpectedDayType.T2_TREND_BEARISH: DailyProfile.T2_TREND_BEARISH_OHLC,
    ExpectedDayType.T3_NY_REVERSAL_BULLISH: DailyProfile.T3_NY_REVERSAL_BULLISH,
    ExpectedDayType.T4_NY_REVERSAL_BEARISH: DailyProfile.T4_NY_REVERSAL_BEARISH,
    ExpectedDayType.T5_NY_MANIPULATION_BULLISH: DailyProfile.T5_NY_MANIPULATION_BULLISH,
    ExpectedDayType.T6_NY_MANIPULATION_BEARISH: DailyProfile.T6_NY_MANIPULATION_BEARISH,
    ExpectedDayType.T7_RANGE_OR_INSIDE: DailyProfile.T7_RANGE_OR_INSIDE_DAY,
    ExpectedDayType.T8_MIDDAY_REVERSAL: DailyProfile.T8_REVERSAL_DAY_MIDDAY_PIVOT,
    ExpectedDayType.UNKNOWN: DailyProfile.UNKNOWN,
}


# Spec §6.5 — intraday ``MatchedDailyProfile`` x ``Direction`` →
# ``DailyProfile``. ``NO_MATCH`` and ``NEUTRAL`` directions both map to
# ``T7_RANGE_OR_INSIDE_DAY`` per the table's last 2 rows.
def _map_intraday_to_daily_profile(
    matched: MatchedDailyProfile,
    direction: Direction,
) -> DailyProfile:
    """Apply spec §6.5 mapping table: (MatchedDailyProfile, Direction)
    → DailyProfile.

    NO_MATCH (any direction) and NEUTRAL (any matched profile) both
    yield ``T7_RANGE_OR_INSIDE_DAY`` per spec §6.5 row "NO_MATCH 或
    bias NEUTRAL". The T8 row ("当 daily.expected_day_type == T8")
    is handled by ``resolve_daily_profile`` because it requires the
    daily output, which this helper does not see.
    """
    if matched == MatchedDailyProfile.NO_MATCH or direction == Direction.NEUTRAL:
        return DailyProfile.T7_RANGE_OR_INSIDE_DAY

    if matched == MatchedDailyProfile.LONDON_REV_NY_CONT:
        if direction == Direction.BULLISH:
            return DailyProfile.T1_TREND_BULLISH_OLHC
        return DailyProfile.T2_TREND_BEARISH_OHLC
    if matched == MatchedDailyProfile.NY_REVERSAL_PROFILE:
        if direction == Direction.BULLISH:
            return DailyProfile.T3_NY_REVERSAL_BULLISH
        return DailyProfile.T4_NY_REVERSAL_BEARISH
    if matched == MatchedDailyProfile.NY_MANIPULATION_PROFILE:
        if direction == Direction.BULLISH:
            return DailyProfile.T5_NY_MANIPULATION_BULLISH
        return DailyProfile.T6_NY_MANIPULATION_BEARISH

    return DailyProfile.UNKNOWN


# ---------------------------------------------------------------------------
# Window helpers (spec §7.5)
# ---------------------------------------------------------------------------


def _et_window_minutes(ts: datetime) -> int:
    """Convert ``ts`` (UTC-aware) to America/New_York and return the
    minute-of-day (0..1439). Caller ``required_engines`` uses this as
    the partition key against the §7.4.4 table.
    """
    et = ts.astimezone(ZoneInfo("America/New_York"))
    return et.hour * 60 + et.minute


def _et_weekday(ts: datetime) -> int:
    """ET-localized weekday (Mon=0, Sun=6) for the §7.5 table partition.

    Using ET-local weekday matters for the 17:00 ET Asia-session
    boundary (UTC 21:00-22:00 may already be the next ET day depending
    on DST). The spec defines required-engine windows in ET, not UTC.
    """
    return ts.astimezone(ZoneInfo("America/New_York")).weekday()


def _required_engines(current_ts: datetime, config: AggregatorConfig) -> frozenset[str]:
    """Spec §7.5 required-engine set keyed on (weekday, ET-window).

    Sat/Sun fall through to ``required_engines_default`` (``{daily}``)
    as a defensive fallback — caller scheduler should not invoke the
    aggregator on weekends per spec §7.5 constraint, but the function
    must still be defined for property-based tests that explore the
    full input space.
    """
    weekday = _et_weekday(current_ts)
    minutes = _et_window_minutes(current_ts)

    if weekday == 0:  # Mon
        if 0 <= minutes < 6 * 60:
            return config.required_engines_mon_pre_open
        if 6 * 60 <= minutes < 7 * 60:
            return config.required_engines_mon_06_07
        if 7 * 60 <= minutes < 12 * 60:
            return config.required_engines_mon_07_12
        # Mon afternoon falls through to the Tue-Fri 07-17 path below
    if 0 <= weekday <= 4:
        if 6 * 60 <= minutes < 7 * 60:
            return config.required_engines_tue_fri_06_07
        if 7 * 60 <= minutes < 17 * 60:
            return config.required_engines_tue_fri_07_17

    return config.required_engines_default


# ---------------------------------------------------------------------------
# Bias source projection
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class _BiasSource:
    """Internal projection of one engine's output into the fields the
    aggregator algorithms care about (direction + confidence + version).

    Wrapping in a tiny dataclass means the priority / confidence /
    disagreement helpers don't have to special-case ``DailyBiasOutput``
    (which lacks the ``engine_version`` field that the other 3 carry —
    see spec §3.3 microadjustments deferred to a follow-up issue) vs
    the other engine envelopes.
    """

    name: str
    direction: BiasDirection | None
    confidence: float | None
    engine_version: str | None
    raw: object | None  # WeeklyBiasOutput | DailyBiasOutput | SessionBiasOutput | IntradayBiasOutput | None

    @property
    def is_present(self) -> bool:
        return self.raw is not None

    @property
    def is_neutral_or_missing(self) -> bool:
        if self.raw is None:
            return True
        return self.direction == BiasDirection.NEUTRAL


def _project_daily(daily: DailyBiasOutput | None) -> _BiasSource:
    if daily is None:
        return _BiasSource("daily", None, None, None, None)
    # Daily envelope predates the §2.5 wiring fields (spec §3.3 microadjust
    # deferred); fall back to "v0" so engine_versions dict carries the
    # daily slot anyway.
    version = getattr(daily, "engine_version", "v0")
    return _BiasSource("daily", daily.bias_direction, daily.confidence, version, daily)


def _project_weekly(weekly: WeeklyBiasOutput | None) -> _BiasSource:
    if weekly is None:
        return _BiasSource("weekly", None, None, None, None)
    return _BiasSource(
        "weekly", weekly.bias_direction, weekly.confidence, weekly.engine_version, weekly
    )


def _project_session(session: SessionBiasOutput | None) -> _BiasSource:
    if session is None:
        return _BiasSource("session", None, None, None, None)
    return _BiasSource(
        "session", session.bias_direction, session.confidence, session.engine_version, session
    )


def _project_intraday(intraday: IntradayBiasOutput | None) -> _BiasSource:
    if intraday is None:
        return _BiasSource("intraday", None, None, None, None)
    return _BiasSource(
        "intraday",
        intraday.bias_direction,
        intraday.confidence,
        intraday.engine_version,
        intraday,
    )


# ---------------------------------------------------------------------------
# Sub-resolvers (kept module-private so the public surface is the
# single ``NarrativeAggregator.aggregate`` entry point per spec §7.3)
# ---------------------------------------------------------------------------


def _resolve_directional_bias(
    sources_by_name: dict[str, _BiasSource],
    config: AggregatorConfig,
) -> tuple[Direction, str | None, list[str]]:
    """Spec §7.4.2 — walk priority order, pick first non-NEUTRAL with
    confidence ≥ ``min_directional_confidence``. Append disagreement
    warnings for every other present non-NEUTRAL engine that disagrees.

    Returns ``(direction, chosen_source_name, warnings)``.
    ``chosen_source_name`` is ``None`` iff all engines were
    missing / NEUTRAL / below threshold.
    """
    warnings: list[str] = []
    chosen_source: str | None = None
    chosen_direction: BiasDirection | None = None

    for source_name in config.priority_order:
        bias = sources_by_name.get(source_name)
        if bias is None or bias.raw is None or bias.direction is None or bias.confidence is None:
            continue
        if bias.direction == BiasDirection.NEUTRAL:
            continue
        if bias.confidence < config.min_directional_confidence:
            warnings.append(
                f"{source_name}_below_threshold:conf={bias.confidence:.2f}"
            )
            continue
        chosen_source = source_name
        chosen_direction = bias.direction
        break

    if chosen_source is None or chosen_direction is None:
        warnings.append("no_directional_consensus")
        return Direction.NEUTRAL, None, warnings

    # Disagreement penalty — sweep all other present non-NEUTRAL sources
    for source_name in config.priority_order:
        if source_name == chosen_source:
            continue
        bias = sources_by_name.get(source_name)
        if bias is None or bias.raw is None or bias.direction is None:
            continue
        if bias.direction == BiasDirection.NEUTRAL:
            continue
        if bias.direction != chosen_direction:
            warnings.append(
                f"{source_name}_disagrees:{bias.direction.value.lower()}"
            )

    return _BIAS_TO_DIRECTION[chosen_direction], chosen_source, warnings


def _resolve_confidence(
    sources_by_name: dict[str, _BiasSource],
    chosen_source: str | None,
    chosen_direction: Direction,
) -> float:
    """Spec §7.4.3 — geometric mean of contributing confidences with
    disagreement-inversion penalty + cap by chosen source.

    Disagreement contributes ``max(0.05, 1 - confidence)`` (inverted —
    a confident disagree pushes the geometric mean DOWN harder than a
    weak disagree). Floor 0.01 inside the product keeps numerical
    underflow at bay. Final value capped by chosen-source confidence
    so two opposing sources cannot inflate above the primary signal.
    """
    if chosen_source is None or chosen_direction == Direction.NEUTRAL:
        return 0.0

    contributing: list[float] = []
    for bias in sources_by_name.values():
        if bias.raw is None or bias.direction is None or bias.confidence is None:
            continue
        if bias.direction == BiasDirection.NEUTRAL:
            continue
        agrees = _BIAS_TO_DIRECTION[bias.direction] == chosen_direction
        if agrees:
            contributing.append(bias.confidence)
        else:
            contributing.append(max(0.05, 1.0 - bias.confidence))

    if not contributing:
        return 0.0

    product = 1.0
    for c in contributing:
        product *= max(0.01, c)
    geo_mean: float = product ** (1.0 / len(contributing))

    chosen_bias = sources_by_name.get(chosen_source)
    chosen_confidence = (
        chosen_bias.confidence if chosen_bias is not None and chosen_bias.confidence is not None
        else 0.0
    )
    return min(geo_mean, chosen_confidence)


def _resolve_weekly_profile(weekly: WeeklyBiasOutput | None) -> WeeklyProfile | None:
    """Spec §7.4.5 — weekly_profile is sourced solely from weekly engine.

    Returns ``None`` when weekly is missing (so the narrative just omits
    weekly_profile) and ``WeeklyProfile.UNKNOWN`` when weekly emitted
    UNKNOWN explicitly (so downstream knows weekly ran but matched
    nothing). The two cases differ semantically: missing = no signal,
    UNKNOWN = signal of "no profile match".
    """
    if weekly is None:
        return None
    if weekly.matched_weekly_profile == WeeklyProfileID.UNKNOWN:
        return WeeklyProfile.UNKNOWN
    # WeeklyProfileID and WeeklyProfile share string values verbatim by
    # spec §4.3 — value-based coercion is safe.
    return WeeklyProfile(weekly.matched_weekly_profile.value)


def _resolve_daily_profile(
    intraday: IntradayBiasOutput | None,
    daily: DailyBiasOutput | None,
    chosen_direction: Direction,
) -> DailyProfile | None:
    """Spec §7.4.6 — intraday primary; daily.expected_day_type fallback.

    Special case: when daily explicitly emits T8 (midday reversal,
    catalyst-driven), daily wins over intraday's matched profile per
    spec §6.5 last row. Otherwise intraday's matched profile (mapped
    via §6.5 table) wins; if intraday is missing or NO_MATCH the
    daily.expected_day_type fallback applies.
    """
    if (
        daily is not None
        and daily.expected_day_type == ExpectedDayType.T8_MIDDAY_REVERSAL
    ):
        return DailyProfile.T8_REVERSAL_DAY_MIDDAY_PIVOT

    if intraday is not None and intraday.matched_daily_profile != MatchedDailyProfile.NO_MATCH:
        return _map_intraday_to_daily_profile(
            intraday.matched_daily_profile, chosen_direction
        )

    if daily is not None and daily.expected_day_type != ExpectedDayType.UNKNOWN:
        return _DAILY_EXPECTED_TO_PROFILE.get(daily.expected_day_type, DailyProfile.UNKNOWN)

    if intraday is None and daily is None:
        return None

    return DailyProfile.UNKNOWN


def _resolve_session_state(
    session: SessionBiasOutput | None,
    chosen_direction: Direction,
) -> SessionState | None:
    """Spec §7.4.7 — session_state authority defers to aggregator
    direction so planning §5.1 SessionState.direction == narrative
    .directional_bias invariant always holds.

    NEUTRAL session bias → BLOCKED permission + direction None.
    Otherwise ALLOWED with the aggregator's chosen direction (NOT the
    session's own direction — matters when intraday overrides session
    via §7.4.2 priority).
    """
    if session is None:
        return None

    if session.bias_direction == BiasDirection.NEUTRAL:
        permission = SessionPermission.BLOCKED
        direction = None
    else:
        permission = SessionPermission.ALLOWED
        direction = chosen_direction if chosen_direction != Direction.NEUTRAL else None
        if direction is None:
            permission = SessionPermission.BLOCKED

    no_trade_reasons = [w for w in session.warnings if w.startswith("no_trade")]
    return SessionState(
        session=session.session.value,
        permission=permission,
        direction=direction,
        reason=session.expansion_expectation[:200],
        no_trade_reasons=no_trade_reasons,
    )


def _resolve_market_regime(
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    intraday: IntradayBiasOutput | None,
    chosen_direction: Direction,
    confidence: float,
    config: AggregatorConfig,
) -> MarketRegime:
    """Spec §7.4.8 — derive M1 contract MarketRegime from bias chain.

    Confidence floor (default 0.4) guards: below floor → NO_TRADE
    (planning §5.0 will then fail-closed). Above floor we walk
    intraday catalyst → daily T1/T2 trend (with weekly premium /
    discount nudge) → daily T7 ranging → fallback UNKNOWN.
    """
    if confidence < config.regime_no_trade_confidence_floor:
        return MarketRegime.NO_TRADE

    if (
        intraday is not None
        and intraday.matched_daily_profile == MatchedDailyProfile.NY_REVERSAL_PROFILE
    ):
        return MarketRegime.NEWS_DRIVEN

    if daily is not None and daily.expected_day_type in {
        ExpectedDayType.T1_TREND_BULLISH,
        ExpectedDayType.T2_TREND_BEARISH,
    }:
        if weekly is not None:
            if weekly.current_price_position == WeeklyPricePosition.PREMIUM:
                if chosen_direction == Direction.BEARISH:
                    return MarketRegime.DELIVERY_TO_DISCOUNT
                return MarketRegime.TRENDING
            if weekly.current_price_position == WeeklyPricePosition.DISCOUNT:
                if chosen_direction == Direction.BULLISH:
                    return MarketRegime.DELIVERY_TO_PREMIUM
                return MarketRegime.TRENDING
        return MarketRegime.TRENDING

    if daily is not None and daily.expected_day_type == ExpectedDayType.T7_RANGE_OR_INSIDE:
        return MarketRegime.RANGING

    return MarketRegime.UNKNOWN


def _extract_dol(
    source_name: str,
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    session: SessionBiasOutput | None,
) -> EntityRef | Decimal | None:
    """Pull the Draw-on-Liquidity target out of one engine's envelope.

    Intraday is intentionally absent — the v0 IntradayBiasOutput has no
    explicit DOL field per spec §6.3. The caller (``resolve_dol_hierarchy``)
    proxies the intraday slot from daily.draw_on_liquidity_target and
    records a warning per spec §7.10 constraint.
    """
    if source_name == "weekly" and weekly is not None:
        return weekly.primary_dol
    if source_name == "daily" and daily is not None:
        return daily.draw_on_liquidity_target
    if source_name == "session" and session is not None:
        return session.session_dol
    return None


def _to_decimal(target: EntityRef | Decimal) -> Decimal | None:
    """Reduce a DOL target to a plain ``Decimal`` for proximity dedupe.

    EntityRef-typed DOLs (where the target points at a structured
    detector entity rather than a raw price) cannot be deduped by
    proximity — the caller treats those as already-distinct stack
    entries.
    """
    if isinstance(target, Decimal):
        return target
    return None


def _resolve_dol_hierarchy(
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    session: SessionBiasOutput | None,
    intraday: IntradayBiasOutput | None,
    sources_by_name: dict[str, _BiasSource],
    config: AggregatorConfig,
) -> tuple[EntityRef | Decimal | None, list[DOLEntry], list[str]]:
    """Spec §7.10 — stack DOL targets HTF→LTF, dedupe by proximity.

    Returns ``(primary_dol, stacked_entries, warnings)``. Primary DOL is
    the first stack entry (highest TF that has a target). Stacked
    entries are sorted weekly→intraday so risk / setup can iterate
    HTF first when picking TPs.
    """
    warnings: list[str] = []
    candidates: list[DOLEntry] = []

    htf_order = ("weekly", "daily", "session", "intraday")
    for source_name in htf_order:
        bias = sources_by_name.get(source_name)
        if bias is None or bias.raw is None or bias.confidence is None:
            continue

        target: EntityRef | Decimal | None
        if source_name == "intraday":
            target = daily.draw_on_liquidity_target if daily is not None else None
            if target is None:
                continue
            warnings.append("intraday_dol_proxied_from_daily")
        else:
            target = _extract_dol(source_name, weekly, daily, session)
            if target is None:
                continue

        candidates.append(
            DOLEntry(
                source_engine=source_name,
                target=target,
                confidence=bias.confidence,
                rank=0,
            )
        )

    if not candidates:
        return None, [], warnings

    deduped = _dedupe_dol_entries(candidates, config.dol_dedupe_tick_threshold)
    primary = candidates[0].target
    return primary, deduped, warnings


def _dedupe_dol_entries(
    candidates: list[DOLEntry],
    tick_threshold: Decimal,
) -> list[DOLEntry]:
    """Collapse Decimal-valued DOLs that fall within ``tick_threshold``
    of an earlier kept entry. EntityRef-valued targets are kept verbatim
    (no semantic equivalence to compare).

    Stable: the first occurrence (HTF) wins; LTF entries within the
    threshold are dropped because they'd point to the same liquidity
    pool.
    """
    if not candidates:
        return []

    kept: list[DOLEntry] = []
    kept_decimals: list[Decimal] = []

    for entry in candidates:
        decimal_target = _to_decimal(entry.target)
        if decimal_target is None:
            kept.append(entry)
            continue
        if any(abs(decimal_target - prev) <= tick_threshold for prev in kept_decimals):
            continue
        kept.append(entry)
        kept_decimals.append(decimal_target)

    return kept


def _compose_reasoning(
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    session: SessionBiasOutput | None,
    intraday: IntradayBiasOutput | None,
    config: AggregatorConfig,
) -> str:
    """Spec §7.6 — concatenate each present engine's narrative_reason
    under a section header. No second-pass LLM; pure string assembly.

    Truncates per-engine to ``reasoning_per_engine_truncate`` chars
    (default 1500) when total would exceed
    ``reasoning_total_threshold`` (default 8000). Adds a
    ``[truncated]`` suffix on each truncated section so downstream
    can spot the budget cap.
    """
    parts: list[tuple[str, str]] = []
    if weekly is not None:
        parts.append(
            (
                f"## WEEKLY (v{weekly.engine_version}, conf={weekly.confidence:.2f})",
                weekly.narrative_reason,
            )
        )
    if daily is not None:
        version = getattr(daily, "engine_version", "v0")
        parts.append(
            (
                f"## DAILY (v{version}, conf={daily.confidence:.2f})",
                daily.narrative_reason,
            )
        )
    if session is not None:
        parts.append(
            (
                f"## SESSION-{session.session.value} (v{session.engine_version}, "
                f"conf={session.confidence:.2f})",
                session.narrative_reason,
            )
        )
    if intraday is not None:
        parts.append(
            (
                f"## INTRADAY (v{intraday.engine_version}, "
                f"conf={intraday.confidence:.2f})",
                intraday.narrative_reason,
            )
        )

    if not parts:
        return ""

    total_len = sum(len(header) + len(body) for header, body in parts)
    if total_len > config.reasoning_total_threshold:
        truncated_parts: list[tuple[str, str]] = []
        for header, body in parts:
            if len(body) > config.reasoning_per_engine_truncate:
                body = body[: config.reasoning_per_engine_truncate] + "\n[truncated]"
            truncated_parts.append((header, body))
        parts = truncated_parts

    return "\n\n".join(f"{header}\n{body}" for header, body in parts)


def _gather_invalidation_notes(
    intraday: IntradayBiasOutput | None,
    weekly: WeeklyBiasOutput | None,
) -> list[str]:
    """Aggregate invalidation notes from contributing engines.

    Intraday's ``unified_invalidation`` is the v0 primary source per
    spec §6.3. Weekly contributes its caution_days (date strings) as
    additional notes so risk knows when to expect HTF inflection.
    """
    notes: list[str] = []
    if intraday is not None and intraday.unified_invalidation:
        notes.append(intraday.unified_invalidation)
    if weekly is not None and weekly.caution_days:
        for caution_date in weekly.caution_days:
            notes.append(f"weekly_caution_day:{caution_date}")
    return notes


def _gather_engine_warnings(
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    session: SessionBiasOutput | None,
    intraday: IntradayBiasOutput | None,
) -> list[str]:
    """Concatenate per-engine warnings into the narrative-level
    ``warnings`` field, namespaced by engine so downstream can route
    on the prefix.

    Aggregator-internal warnings (disagreement / fail-closed near-miss /
    DOL proxy) flow into ``aggregator_warnings`` instead — see
    ``MarketNarrative`` CCR-0010 schema split.
    """
    warnings: list[str] = []
    for source_name, source in [
        ("weekly", weekly),
        ("daily", daily),
        ("session", session),
        ("intraday", intraday),
    ]:
        if source is None:
            continue
        for w in source.warnings:
            warnings.append(f"{source_name}:{w}")
    return warnings


def _engine_versions(sources: list[_BiasSource]) -> dict[str, str]:
    """CCR-0010 ``engine_versions`` dict — only present engines emit
    a slot. Missing engines get NO key so backtest harness can detect
    coverage gaps via ``set(narrative.engine_versions) ==
    {expected engines}`` invariant (spec §11.2 property test).
    """
    return {
        source.name: source.engine_version
        for source in sources
        if source.is_present and source.engine_version is not None
    }


# ---------------------------------------------------------------------------
# Public entry point
# ---------------------------------------------------------------------------


class NarrativeAggregator:
    """Pure-function aggregator: 4 bias outputs → ``MarketNarrative``.

    Construction is cheap (just stores config); the hot path is
    ``aggregate(...)`` which is sync, deterministic, and side-effect
    free per spec §1.3.8. Caller-side concerns (Redis last-known-good
    lookup for missing weekly, audit_log emit, structlog event,
    Prometheus counter increment) live in the scheduler / cli handler;
    the aggregator only sees Pydantic objects in / Pydantic object out.

    Public surface:
        - ``aggregator.aggregate(daily_bias=, weekly_bias=, session_bias=,
            intraday_bias=, current_ts=, snapshot_id=, instrument=)``
          → ``MarketNarrative | None`` (None == fail-closed)
    """

    aggregator_version: str = AGGREGATOR_VERSION

    def __init__(self, *, config: AggregatorConfig | None = None) -> None:
        self._config = config or AggregatorConfig()

    @property
    def config(self) -> AggregatorConfig:
        return self._config

    def aggregate(
        self,
        *,
        daily_bias: DailyBiasOutput | None,
        weekly_bias: WeeklyBiasOutput | None,
        session_bias: SessionBiasOutput | None,
        intraday_bias: IntradayBiasOutput | None,
        current_ts: datetime,
        snapshot_id: UUID,
        instrument: str = "NQ",
    ) -> MarketNarrative | None:
        """Aggregate the 4 bias-engine outputs into one MarketNarrative.

        Args:
            daily_bias / weekly_bias / session_bias / intraday_bias: each
                may be ``None`` (engine absent) or a NEUTRAL fail-safe
                envelope (engine ran but couldn't produce a directional
                signal — treated equivalently to absent per §1.3.4).
            current_ts: caller-side current timestamp; UTC-aware
                required.
            snapshot_id: detector / market-state snapshot the upstream
                bias engines consumed; written to ``MarketNarrative
                .snapshot_id`` for planning §5.1 cross-check.
            instrument: optional informational tag (default "NQ"); v0
                does not branch on it but kept for v0.1 multi-instrument
                narrative (spec §19.4 Charter-D defer).

        Returns:
            ``MarketNarrative`` when at least one required engine for
            ``current_ts``'s window is present, OR ``None`` (fail-closed)
            otherwise. Caller must treat ``None`` as planning §5.0
            rejection.

        Raises:
            ValueError: when ``current_ts`` is not UTC-aware (spec §1.3.6).
        """
        if current_ts.tzinfo is None or current_ts.utcoffset() is None:
            raise ValueError("aggregate(current_ts=...) must be timezone-aware")

        # 1. Project each engine envelope into a uniform _BiasSource view
        sources_list = [
            _project_intraday(intraday_bias),
            _project_session(session_bias),
            _project_daily(daily_bias),
            _project_weekly(weekly_bias),
        ]
        sources_by_name = {s.name: s for s in sources_list}

        # 2. Required-engine fail-closed check (§7.5)
        required = _required_engines(current_ts, self._config)
        present_or_directional = {
            name
            for name, source in sources_by_name.items()
            if source.is_present and source.direction != BiasDirection.NEUTRAL
        }
        missing_required = required - present_or_directional
        if missing_required:
            logger.info(
                "narrative.fail_closed: required=%s missing=%s current_ts=%s",
                sorted(required),
                sorted(missing_required),
                current_ts.isoformat(),
            )
            return None

        # 3. Resolve directional bias (§7.4.2)
        chosen_direction, chosen_source, dir_warnings = _resolve_directional_bias(
            sources_by_name, self._config
        )
        aggregator_warnings = list(dir_warnings)

        # 4. Resolve confidence (§7.4.3)
        confidence = _resolve_confidence(sources_by_name, chosen_source, chosen_direction)

        # 5. Resolve narrative tag fields (§7.4.5-§7.4.8)
        weekly_profile = _resolve_weekly_profile(weekly_bias)
        daily_profile = _resolve_daily_profile(intraday_bias, daily_bias, chosen_direction)
        session_state = _resolve_session_state(session_bias, chosen_direction)
        market_regime = _resolve_market_regime(
            weekly_bias, daily_bias, intraday_bias, chosen_direction, confidence, self._config
        )

        # 6. DOL hierarchy (§7.10)
        primary_dol, dol_hierarchy, dol_warnings = _resolve_dol_hierarchy(
            weekly_bias, daily_bias, session_bias, intraday_bias, sources_by_name, self._config
        )
        aggregator_warnings.extend(dol_warnings)

        # 7. Reasoning compose (§7.6)
        reasoning = _compose_reasoning(
            weekly_bias, daily_bias, session_bias, intraday_bias, self._config
        )

        # 8. Build narrative
        return MarketNarrative(
            snapshot_id=snapshot_id,
            generated_at=current_ts,
            directional_bias=chosen_direction,
            draw_on_liquidity=primary_dol,
            confidence=confidence,
            weekly_profile=weekly_profile,
            daily_profile=daily_profile,
            session_state=session_state,
            market_regime=market_regime,
            reasoning=reasoning,
            invalidation_notes=_gather_invalidation_notes(intraday_bias, weekly_bias),
            warnings=_gather_engine_warnings(
                weekly_bias, daily_bias, session_bias, intraday_bias
            ),
            dol_hierarchy=dol_hierarchy,
            evidence=[],
            aggregator_warnings=aggregator_warnings,
            engine_versions=_engine_versions(sources_list),
            aggregator_version=self.aggregator_version,
        )


# ---------------------------------------------------------------------------
# Test-introspection exports
# ---------------------------------------------------------------------------
#
# The sub-resolvers below are exported under leading-underscore names so
# they remain visibly private at the package boundary while still being
# directly testable from ``tests/unit/bias/test_narrative_aggregator.py``.
# They are NOT part of the long-term public API — caller code should
# only ever interact with ``NarrativeAggregator.aggregate``.

__all__ = [
    "AGGREGATOR_VERSION",
    "AggregatorConfig",
    "NarrativeAggregator",
]


class _Internals:
    """Package-internal handle to module-level resolvers for tests.

    Wrapping in a class (vs re-exporting raw functions) lets tests
    reference ``_Internals.resolve_directional_bias`` etc. with
    type-checker visibility while signalling "do not call from
    application code".
    """

    bias_to_direction = staticmethod(lambda b: _BIAS_TO_DIRECTION[b])
    project_daily = staticmethod(_project_daily)
    project_weekly = staticmethod(_project_weekly)
    project_session = staticmethod(_project_session)
    project_intraday = staticmethod(_project_intraday)
    map_intraday_to_daily_profile = staticmethod(_map_intraday_to_daily_profile)
    et_window_minutes = staticmethod(_et_window_minutes)
    et_weekday = staticmethod(_et_weekday)
    required_engines = staticmethod(_required_engines)
    resolve_directional_bias = staticmethod(_resolve_directional_bias)
    resolve_confidence = staticmethod(_resolve_confidence)
    resolve_weekly_profile = staticmethod(_resolve_weekly_profile)
    resolve_daily_profile = staticmethod(_resolve_daily_profile)
    resolve_session_state = staticmethod(_resolve_session_state)
    resolve_market_regime = staticmethod(_resolve_market_regime)
    resolve_dol_hierarchy = staticmethod(_resolve_dol_hierarchy)
    dedupe_dol_entries = staticmethod(_dedupe_dol_entries)
    compose_reasoning = staticmethod(_compose_reasoning)
    gather_invalidation_notes = staticmethod(_gather_invalidation_notes)
    gather_engine_warnings = staticmethod(_gather_engine_warnings)
    engine_versions = staticmethod(_engine_versions)
    daily_expected_to_profile = _DAILY_EXPECTED_TO_PROFILE
    bias_direction_map = _BIAS_TO_DIRECTION
    default_priority_order = _DEFAULT_PRIORITY_ORDER
    default_min_directional_confidence = _DEFAULT_MIN_DIRECTIONAL_CONFIDENCE
    regime_no_trade_confidence_floor = _REGIME_NO_TRADE_CONFIDENCE_FLOOR
    dol_dedupe_tick_threshold = _DOL_DEDUPE_TICK_THRESHOLD
    reasoning_per_engine_truncate = _REASONING_PER_ENGINE_TRUNCATE
    reasoning_total_threshold = _REASONING_TOTAL_THRESHOLD
