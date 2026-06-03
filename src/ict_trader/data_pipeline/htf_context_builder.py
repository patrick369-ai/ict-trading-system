"""HTF context construction for the daemon-mode bias chain.

Per INN-200 — the bar pipeline used to ship empty ``DailyBiasInput`` (no
D1/H4/H1, no pools, no FVG/OB) which forced the LLM to fall safe to
NEUTRAL. This module is the missing builder: it aggregates rolling M1
bars into D1/H4/H1/M15 closed-bar series, projects PDA / liquidity /
order-block atoms into the bias-engine snapshot shapes, derives the
PDH / PDL / PWH / PWL key levels and the IPDA 20-day range, and
materialises the four ``*BiasInput`` payloads the engines consume.

Design constraints honoured:

- Pure functions / single stateful aggregator (``HTFCandleAggregator``).
  No I/O, no time dependency beyond caller-supplied wall-clock — every
  builder is deterministic given the same inputs.
- Zero detector private-data leakage: pools / FVGs / OBs are read off
  the public ``AtomSnapshot`` (built upstream by
  ``MarketStructureDetectorPool``), so the trading-flow context boundary
  in ``docs/m1/agent_collaboration_model.md`` §6.1 stays intact.
- Graceful degradation: every helper accepts thin inputs and emits
  whatever it can (empty list / ``None``) rather than raising. The
  bias engines themselves enforce minimum thresholds and fall safe to
  NEUTRAL when the input is too thin (Decision #21 fail-safe).
- Decimal preserved: every aggregation goes through Decimal arithmetic
  to avoid floating-point drift on price levels that downstream Risk
  / OrderManager will compare with ``==`` against the broker's tick
  grid.
"""

from __future__ import annotations

from collections import deque
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from typing import ClassVar
from zoneinfo import ZoneInfo

from ..bias_engine.daily import (
    DailyBiasInput,
    FVGSnapshot,
    LiquidityPoolSnapshot,
    OBSnapshot,
)
from ..bias_engine.intraday import (
    IntradayBiasInput,
    SessionEnum,
    SessionSummary,
    WeekdayEnum,
)
from ..bias_engine.session import (
    SessionBiasInput,
    SessionEnum as _SessionEnumForSession,
    SessionSummary as _SessionSummaryForSession,
)
from ..bias_engine.weekly import (
    EqualLevel,
    IPDAState,
    WeeklyBiasInput,
    WeeklyPricePosition,
)
from ..entry_engine.base import AtomSnapshot
from ..pda_engine.models import (
    FVGDirection,
    FVGState,
    LiquidityPoolState,
    LiquidityPoolType,
    OBState,
)
from .aggregator import update_realtime
from .models import Candle, Timeframe

_NY_TZ = ZoneInfo("America/New_York")

# ICT killzone-aware session boundaries (ET, minutes-of-day).  Asia spans
# the day boundary (18:00 → 02:00 next day); the helper handles the
# wraparound by checking the lower bound first.
_SESSION_WINDOWS_ET: tuple[tuple[SessionEnum, int, int], ...] = (
    (SessionEnum.LONDON, 2 * 60, 7 * 60),
    (SessionEnum.NY_AM, 7 * 60, 12 * 60),
    (SessionEnum.NY_PM, 12 * 60, 17 * 60),
    # Asia handled separately because of the 18:00 → 02:00 wrap.
)
_ASIA_START_MIN_ET = 18 * 60  # 18:00 ET start
_ASIA_END_MIN_ET = 2 * 60  # 02:00 ET next day end

_WEEKDAY_BY_ISO: dict[int, WeekdayEnum] = {
    0: WeekdayEnum.MON,
    1: WeekdayEnum.TUE,
    2: WeekdayEnum.WED,
    3: WeekdayEnum.THU,
    4: WeekdayEnum.FRI,
}


# ---------------------------------------------------------------------------
# HTF candle aggregator
# ---------------------------------------------------------------------------


class HTFCandleAggregator:
    """Maintain rolling D1 / H4 / H1 / M15 bars from streamed M1 bars.

    The aggregator stores a bounded deque of CLOSED HTF bars per
    timeframe plus the in-progress ("current") bucket. Callers query
    via :meth:`series` which returns closed bars only by default, or
    closed+current when an open bar should still feed the LLM context.

    Rollover semantics: when an arriving M1 bar's bucket key differs
    from the current bucket, the old bucket is materialised as a
    closed Candle (``is_closed=True``) and pushed to the deque before
    the new bucket starts.
    """

    _MAXLEN_BY_TIMEFRAME: ClassVar[dict[Timeframe, int]] = {
        Timeframe.D1: 30,
        Timeframe.H4: 60,
        Timeframe.H1: 120,
        Timeframe.M15: 200,
    }

    def __init__(self) -> None:
        self._closed: dict[Timeframe, deque[Candle]] = {
            tf: deque(maxlen=cap) for tf, cap in self._MAXLEN_BY_TIMEFRAME.items()
        }
        self._current: dict[Timeframe, Candle | None] = {
            tf: None for tf in self._MAXLEN_BY_TIMEFRAME
        }

    def feed(self, m1: Candle, *, now_utc: datetime | None = None) -> None:
        """Apply one M1 bar to D1 / H4 / H1 / M15 buckets."""
        if m1.timeframe != Timeframe.M1:
            raise ValueError(
                f"HTFCandleAggregator.feed expects M1 bar, got {m1.timeframe.value}"
            )
        wall = now_utc or datetime.now(tz=UTC)
        for tf in self._MAXLEN_BY_TIMEFRAME:
            previous = self._current[tf]
            updated = update_realtime(previous, m1, tf, now_utc=wall)
            if previous is not None and updated.ts_utc != previous.ts_utc:
                # Bucket rolled over; freeze the previous bucket as closed.
                self._closed[tf].append(previous.model_copy(update={"is_closed": True}))
            self._current[tf] = updated

    def series(
        self,
        tf: Timeframe,
        *,
        include_current: bool = True,
        max_count: int | None = None,
    ) -> list[Candle]:
        """Return closed (+ optional current) HTF bars in chronological order."""
        bars: list[Candle] = list(self._closed[tf])
        if include_current and self._current[tf] is not None:
            bars.append(self._current[tf])  # type: ignore[arg-type]
        if max_count is not None and len(bars) > max_count:
            bars = bars[-max_count:]
        return bars

    def weekly_series(self, *, max_count: int = 12) -> list[Candle]:
        """Aggregate D1 closed (+current) bars into ISO-week bars.

        Used by the weekly bias engine which expects ``≥10`` weekly
        candles in the input. With only ~1 day of fixture data the
        result is empty / 1 entry; the engine then short-circuits to
        NEUTRAL (insufficient_weekly_history) per spec §4.7.
        """
        d1_series = self.series(Timeframe.D1, include_current=True)
        if not d1_series:
            return []
        groups: dict[tuple[int, int], list[Candle]] = {}
        order: list[tuple[int, int]] = []
        for bar in d1_series:
            iso = bar.ts_utc.isocalendar()
            key = (iso.year, iso.week)
            if key not in groups:
                groups[key] = []
                order.append(key)
            groups[key].append(bar)
        weekly: list[Candle] = []
        for key in order:
            weekly.append(_combine_to_htf(groups[key], target_tf_seconds=7 * 86400))
        if max_count > 0 and len(weekly) > max_count:
            weekly = weekly[-max_count:]
        return weekly


def _combine_to_htf(bars: list[Candle], *, target_tf_seconds: int) -> Candle:
    """Combine consecutive bars into one synthetic HTF bar.

    Used for weekly aggregation (weekly Timeframe is not in the
    ``Timeframe`` enum so we synthesise one with ``Timeframe.D1``
    wrapper but ``volume`` aggregated; downstream LLM only reads
    OHLCV).
    """
    assert bars, "_combine_to_htf requires non-empty bars"
    sorted_bars = sorted(bars, key=lambda c: c.ts_utc)
    first = sorted_bars[0]
    return Candle(
        symbol=first.symbol,
        timeframe=Timeframe.D1,  # weekly carrier — engine reads OHLCV only
        ts_utc=first.ts_utc,
        open=first.open,
        high=max(b.high for b in sorted_bars),
        low=min(b.low for b in sorted_bars),
        close=sorted_bars[-1].close,
        volume=sum((b.volume for b in sorted_bars), Decimal(0)),
        source=first.source,
        is_closed=all(b.is_closed for b in sorted_bars),
    )


# ---------------------------------------------------------------------------
# Atom → bias-input snapshot projections
# ---------------------------------------------------------------------------


def project_pool_snapshots(
    atoms: AtomSnapshot,
) -> tuple[list[LiquidityPoolSnapshot], list[LiquidityPoolSnapshot]]:
    """Split AtomSnapshot.liquidity_pools into (BSL, SSL) compact snapshots.

    Filters to ACTIVE pools only — SWEPT pools have already been
    consumed and are not "active draw-on liquidity" anymore.
    """
    bsl: list[LiquidityPoolSnapshot] = []
    ssl: list[LiquidityPoolSnapshot] = []
    for pool in atoms.liquidity_pools:
        if pool.state != LiquidityPoolState.ACTIVE:
            continue
        snap = LiquidityPoolSnapshot(
            pool_type=pool.pool_type.value.upper(),
            price=pool.price,
            formed_ts=pool.swing_ts,
            swept=pool.state != LiquidityPoolState.ACTIVE,
        )
        if pool.pool_type == LiquidityPoolType.BSL:
            bsl.append(snap)
        else:
            ssl.append(snap)
    return bsl, ssl


def project_active_fvgs(atoms: AtomSnapshot) -> list[FVGSnapshot]:
    """Project ACTIVE FVGs into bias-input snapshots."""
    out: list[FVGSnapshot] = []
    for fvg in atoms.fvgs:
        if fvg.state != FVGState.ACTIVE:
            continue
        out.append(
            FVGSnapshot(
                direction=fvg.direction.value,
                high=fvg.top,
                low=fvg.bottom,
                formed_ts=fvg.right_ts,
                state=fvg.state.value,
                timeframe=fvg.timeframe.value,
            )
        )
    return out


def project_active_obs(atoms: AtomSnapshot) -> list[OBSnapshot]:
    """Project entry-positive OBs (ACTIVE / TESTED) into bias-input snapshots."""
    out: list[OBSnapshot] = []
    for ob in atoms.order_blocks:
        if ob.state in (OBState.BROKEN, OBState.VALIDATED):
            continue
        out.append(
            OBSnapshot(
                direction=ob.direction.value,
                high=ob.high,
                low=ob.low,
                formed_ts=ob.cluster_last_ts,
                state=ob.state.value,
                timeframe=ob.timeframe.value,
            )
        )
    return out


# ---------------------------------------------------------------------------
# Key levels (PDH / PDL / PWH / PWL) + IPDA derivation
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class KeyLevels:
    """Prior-day / prior-week high / low anchors used by every bias engine."""

    pdh: Decimal | None
    pdl: Decimal | None
    pwh: Decimal | None
    pwl: Decimal | None


def derive_key_levels(
    *,
    d1_series: list[Candle],
    weekly_series: list[Candle],
    now_utc: datetime,
) -> KeyLevels:
    """Pull PDH / PDL from the most-recent CLOSED D1; PWH / PWL from the
    most-recent CLOSED weekly bar (ISO).

    "Prior" means the bar BEFORE the bar containing ``now_utc`` — i.e.
    yesterday for PDH/PDL, last calendar week for PWH/PWL. When the
    series is short we degrade to ``None`` rather than reaching into
    the in-progress bar (which would mis-describe "prior" semantically).
    """
    today_floor = datetime(
        now_utc.year, now_utc.month, now_utc.day, tzinfo=now_utc.tzinfo or UTC
    )
    pdh: Decimal | None = None
    pdl: Decimal | None = None
    for bar in reversed(d1_series):
        if bar.ts_utc < today_floor:
            pdh = bar.high
            pdl = bar.low
            break

    iso = now_utc.isocalendar()
    cur_week = (iso.year, iso.week)
    pwh: Decimal | None = None
    pwl: Decimal | None = None
    for bar in reversed(weekly_series):
        b_iso = bar.ts_utc.isocalendar()
        if (b_iso.year, b_iso.week) < cur_week:
            pwh = bar.high
            pwl = bar.low
            break
    return KeyLevels(pdh=pdh, pdl=pdl, pwh=pwh, pwl=pwl)


def derive_ipda_state(
    *,
    d1_series: list[Candle],
    current_price: Decimal,
    lookback: int = 20,
) -> IPDAState:
    """Compute the 20-day IPDA range required by the weekly engine input.

    Semantics match ``WeeklyBiasInput.ipda_20_day_state`` — high / low
    over the trailing ``lookback`` D1 bars (capped at what we have),
    midline, quartiles, and price-position label. With fewer than two
    D1 bars we degrade gracefully: range_high / low collapse to the
    only bar and quartiles re-use the midline so downstream Pydantic
    validation still passes.
    """
    if not d1_series:
        # Fully degenerate fallback — caller (build_weekly_bias_input)
        # uses the current_price itself so the engine always receives a
        # validatable IPDAState.
        return IPDAState(
            range_high=current_price,
            range_low=current_price,
            eq=current_price,
            quartile_25=current_price,
            quartile_75=current_price,
            current_price=current_price,
            position=WeeklyPricePosition.EQUILIBRIUM,
        )
    window = d1_series[-lookback:]
    range_high = max(b.high for b in window)
    range_low = min(b.low for b in window)
    eq = (range_high + range_low) / Decimal(2)
    span = range_high - range_low
    quartile_25 = range_low + span * Decimal("0.25")
    quartile_75 = range_low + span * Decimal("0.75")
    if current_price >= quartile_75:
        position = WeeklyPricePosition.PREMIUM
    elif current_price <= quartile_25:
        position = WeeklyPricePosition.DISCOUNT
    else:
        position = WeeklyPricePosition.EQUILIBRIUM
    return IPDAState(
        range_high=range_high,
        range_low=range_low,
        eq=eq,
        quartile_25=quartile_25,
        quartile_75=quartile_75,
        current_price=current_price,
        position=position,
    )


# ---------------------------------------------------------------------------
# Session boundary helpers
# ---------------------------------------------------------------------------


def derive_session(now_utc: datetime) -> SessionEnum:
    """Return the ICT killzone-aware session tag for the given UTC time."""
    et = now_utc.astimezone(_NY_TZ)
    minutes = et.hour * 60 + et.minute
    if minutes >= _ASIA_START_MIN_ET or minutes < _ASIA_END_MIN_ET:
        return SessionEnum.ASIA
    for label, start_min, end_min in _SESSION_WINDOWS_ET:
        if start_min <= minutes < end_min:
            return label
    # NY 17:00 → 18:00 has no killzone (post-NY-PM, pre-Asia); collapse to NY_PM
    # so the engine still has a label rather than raising.
    return SessionEnum.NY_PM


def session_window_utc_for(
    *,
    session: SessionEnum,
    reference_utc: datetime,
) -> tuple[datetime, datetime]:
    """Return the [start, end) UTC window of ``session`` containing
    ``reference_utc``.

    Asia is the wraparound case; we anchor on the ET date the session
    *started*. London / NY_AM / NY_PM are simple same-day windows.
    """
    et_ref = reference_utc.astimezone(_NY_TZ)
    if session == SessionEnum.ASIA:
        # If reference is at 19:00-23:59 ET, session started TODAY ET.
        # If at 00:00-01:59 ET, it started YESTERDAY ET.
        if et_ref.hour >= _ASIA_START_MIN_ET // 60:
            anchor_date = et_ref.date()
        else:
            anchor_date = (et_ref - timedelta(days=1)).date()
        start_et = datetime.combine(
            anchor_date, datetime.min.time(), tzinfo=_NY_TZ
        ).replace(hour=_ASIA_START_MIN_ET // 60)
        end_et = start_et + timedelta(hours=8)  # 18:00 ET → 02:00 ET next day
        return start_et.astimezone(UTC), end_et.astimezone(UTC)
    bounds = {
        SessionEnum.LONDON: (2, 7),
        SessionEnum.NY_AM: (7, 12),
        SessionEnum.NY_PM: (12, 17),
    }
    start_h, end_h = bounds[session]
    start_et = datetime.combine(
        et_ref.date(), datetime.min.time(), tzinfo=_NY_TZ
    ).replace(hour=start_h)
    end_et = datetime.combine(
        et_ref.date(), datetime.min.time(), tzinfo=_NY_TZ
    ).replace(hour=end_h)
    return start_et.astimezone(UTC), end_et.astimezone(UTC)


def build_session_summary_from_bars(
    *,
    bars: list[Candle],
    session: SessionEnum,
    end_utc: datetime,
) -> SessionSummary | None:
    """Compute OHLC + close_at for a session window from M1 bars.

    Returns ``None`` when no bars fall inside the window — the caller
    treats that as "first session boot" and short-circuits the engine
    via the ``previous_session_summary is None`` path.
    """
    start_utc, win_end = session_window_utc_for(
        session=session, reference_utc=end_utc - timedelta(minutes=1)
    )
    in_window = [b for b in bars if start_utc <= b.ts_utc < win_end]
    if not in_window:
        return None
    in_window.sort(key=lambda b: b.ts_utc)
    return SessionSummary(
        session=session,
        high=max(b.high for b in in_window),
        low=min(b.low for b in in_window),
        open=in_window[0].open,
        close=in_window[-1].close,
        closed_at=in_window[-1].ts_utc + timedelta(minutes=1),
        # Tags are detector-side; without a session-detector wired we
        # leave the lists empty (Pydantic accepts).  Downstream LLM
        # treats empty as "none reported" not "data missing".
        swept_liquidity=[],
        notable_structure=[],
    )


# ---------------------------------------------------------------------------
# *BiasInput builders
# ---------------------------------------------------------------------------


def build_daily_bias_input(
    *,
    candle: Candle,
    htf: HTFCandleAggregator,
    atoms: AtomSnapshot | None,
    weekly_bias_direction: object | None = None,
    weekly_bias_confidence: float | None = None,
) -> DailyBiasInput:
    """Materialise the real DailyBiasInput from the daemon's HTF state.

    All four core lists are populated from the aggregator (``d1_candles``
    capped at last 10, ``h4_candles`` last 30, ``h1_candles`` last 48 —
    plenty for the LLM prompt context budget). Pool / FVG / OB
    snapshots are projected from the atom-level snapshot so the LLM
    sees real PDA geometry.
    """
    d1 = htf.series(Timeframe.D1, include_current=True, max_count=10)
    h4 = htf.series(Timeframe.H4, include_current=True, max_count=30)
    h1 = htf.series(Timeframe.H1, include_current=True, max_count=48)
    weekly = htf.weekly_series(max_count=12)

    if atoms is not None:
        bsl, ssl = project_pool_snapshots(atoms)
        active_fvgs = project_active_fvgs(atoms)
        active_obs = project_active_obs(atoms)
    else:
        bsl, ssl, active_fvgs, active_obs = [], [], [], []

    levels = derive_key_levels(d1_series=d1, weekly_series=weekly, now_utc=candle.ts_utc)
    weekly_dir = weekly_bias_direction
    return DailyBiasInput(
        current_ts=candle.ts_utc,
        instrument=candle.symbol,
        d1_candles=d1,
        h4_candles=h4,
        h1_candles=h1,
        bsl_pools=bsl,
        ssl_pools=ssl,
        active_fvgs=active_fvgs,
        active_obs=active_obs,
        pdh=levels.pdh,
        pdl=levels.pdl,
        pwh=levels.pwh,
        pwl=levels.pwl,
        weekly_bias_direction=weekly_dir,  # type: ignore[arg-type]
        weekly_bias_confidence=weekly_bias_confidence,
    )


def build_weekly_bias_input(
    *,
    candle: Candle,
    htf: HTFCandleAggregator,
    atoms: AtomSnapshot | None,
) -> WeeklyBiasInput:
    """Materialise WeeklyBiasInput. Engine short-circuits when
    ``len(weekly_candles_10w) < MIN_WEEKLY_CANDLES`` (10), but the
    input is always validatable so the engine can audit-log a real
    short-circuit warning rather than crashing.
    """
    weekly = htf.weekly_series(max_count=12)
    daily = htf.series(Timeframe.D1, include_current=True, max_count=30)
    ipda = derive_ipda_state(d1_series=daily, current_price=candle.close)
    levels = derive_key_levels(
        d1_series=daily, weekly_series=weekly, now_utc=candle.ts_utc
    )
    eq_levels: list[EqualLevel] = []
    if atoms is not None:
        for eq in atoms.equal_levels:
            # ``EqualLevels`` atom is a cluster (≥2 same-direction pools);
            # bias-input EqualLevel keys on a single price + side. We project
            # the cluster's mean price + map direction (BULLISH=EQH above
            # market, BEARISH=EQL below).
            side = "EQH" if eq.direction == FVGDirection.BULLISH else "EQL"
            eq_levels.append(
                EqualLevel(side=side, price=eq.price_avg, formed_ts=eq.formed_ts)
            )
    return WeeklyBiasInput(
        current_ts=candle.ts_utc,
        instrument=candle.symbol,
        weekly_candles_10w=weekly,
        daily_candles_30d=daily,
        ipda_20_day_state=ipda,
        pmh=None,
        pml=None,
        pwh=levels.pwh,
        pwl=levels.pwl,
        current_nwog=None,
        recent_nwog_list=[],
        equal_levels=eq_levels,
    )


def build_session_bias_input(
    *,
    candle: Candle,
    htf: HTFCandleAggregator,
    m1_buffer: list[Candle],
    daily_bias: object | None,
) -> SessionBiasInput:
    """Materialise SessionBiasInput targeting the SESSION CONTAINING
    ``candle.ts_utc``. Caller (step_handler) gates by transition: only
    invoke once per (date, session) so the LLM is hit once per
    killzone.
    """
    session = derive_session(candle.ts_utc)
    m15 = htf.series(Timeframe.M15, include_current=True, max_count=120)
    # Previous session: derive by walking back one ICT killzone.
    prev_session = _previous_session(session)
    prev_summary = build_session_summary_from_bars(
        bars=m1_buffer, session=prev_session, end_utc=candle.ts_utc
    )
    # SessionBiasInput uses bias_engine.session's SessionEnum/SessionSummary
    # while everything else in this module uses bias_engine.intraday's
    # co-located copies (see intraday.py "co-location note" — pre-existing
    # tech-debt; both shapes are field-identical so a value-only round-trip
    # via model_dump preserves all fields).
    prev_summary_for_session: _SessionSummaryForSession | None = (
        _SessionSummaryForSession(**prev_summary.model_dump())
        if prev_summary is not None
        else None
    )
    return SessionBiasInput(
        current_ts=candle.ts_utc,
        instrument=candle.symbol,
        session_to_analyze=_SessionEnumForSession(session.value),
        m15_candles_24h=m15,
        previous_session_summary=prev_summary_for_session,
        liquidity_landscape={},
        swing_quality={},
        prior_session_character=None,
        daily_bias=daily_bias,  # type: ignore[arg-type]
        current_wick_gradient=None,
        news_events_next_3h=None,
    )


def build_intraday_bias_input(
    *,
    candle: Candle,
    htf: HTFCandleAggregator,
    m1_buffer: list[Candle],
    daily_bias: object | None,
    weekly_bias: object | None,
) -> IntradayBiasInput | None:
    """Materialise IntradayBiasInput when the London session has closed.

    Returns ``None`` when the daemon has not yet observed bars covering
    the London window — the engine requires
    ``london_session_summary`` and PDH/PDL/daily_open, which only
    materialise after London close.
    """
    london_summary = build_session_summary_from_bars(
        bars=m1_buffer, session=SessionEnum.LONDON, end_utc=candle.ts_utc
    )
    if london_summary is None:
        return None
    daily = htf.series(Timeframe.D1, include_current=True, max_count=30)
    weekly = htf.weekly_series(max_count=12)
    levels = derive_key_levels(
        d1_series=daily, weekly_series=weekly, now_utc=candle.ts_utc
    )
    if levels.pdh is None or levels.pdl is None:
        return None
    # Today's opening price = first M1 bar in the current NY date.
    ny_date = candle.ts_utc.astimezone(_NY_TZ).date()
    today_bars = [
        b for b in m1_buffer if b.ts_utc.astimezone(_NY_TZ).date() == ny_date
    ]
    if not today_bars:
        return None
    today_bars.sort(key=lambda b: b.ts_utc)
    daily_open = today_bars[0].open
    weekday = _WEEKDAY_BY_ISO.get(candle.ts_utc.astimezone(_NY_TZ).weekday())
    if weekday is None:
        # Sat/Sun — not a trading day; engine would short-circuit anyway.
        return None
    m15 = htf.series(Timeframe.M15, include_current=True, max_count=64)
    return IntradayBiasInput(
        current_ts=candle.ts_utc,
        instrument=candle.symbol,
        daily_bias=daily_bias,  # type: ignore[arg-type]
        weekly_bias=weekly_bias,  # type: ignore[arg-type]
        london_session_summary=london_summary,
        m15_candles_current_day=m15,
        pdh=levels.pdh,
        pdl=levels.pdl,
        daily_open=daily_open,
        day_of_week=weekday,
    )


def _previous_session(session: SessionEnum) -> SessionEnum:
    """ICT killzone predecessor table. Asia → NY_PM (across the
    midnight wrap), London → Asia, NY_AM → London, NY_PM → NY_AM.
    """
    return {
        SessionEnum.ASIA: SessionEnum.NY_PM,
        SessionEnum.LONDON: SessionEnum.ASIA,
        SessionEnum.NY_AM: SessionEnum.LONDON,
        SessionEnum.NY_PM: SessionEnum.NY_AM,
    }[session]


# ---------------------------------------------------------------------------
# Cache key helpers (caller-side; module-private to keep the deps tight)
# ---------------------------------------------------------------------------


def ny_date_for(ts_utc: datetime) -> date:
    """Return the trading date in NY timezone — used as the daily-bias cache key."""
    return ts_utc.astimezone(_NY_TZ).date()


def iso_week_for(ts_utc: datetime) -> tuple[int, int]:
    """Return (iso_year, iso_week) — used as the weekly-bias cache key."""
    iso = ts_utc.isocalendar()
    return iso.year, iso.week


__all__ = [
    "HTFCandleAggregator",
    "KeyLevels",
    "build_daily_bias_input",
    "build_intraday_bias_input",
    "build_session_bias_input",
    "build_session_summary_from_bars",
    "build_weekly_bias_input",
    "derive_ipda_state",
    "derive_key_levels",
    "derive_session",
    "iso_week_for",
    "ny_date_for",
    "project_active_fvgs",
    "project_active_obs",
    "project_pool_snapshots",
    "session_window_utc_for",
]
