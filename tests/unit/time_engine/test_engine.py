"""TimeEngine.evaluate — killzone / macro / blackout / anchor distance.

All test timestamps are expressed in UTC; conversion to America/New_York is
the engine's responsibility. Reference dates:

    - 2026-05-07 (Thursday, EDT, UTC-4)        → DST-active mid-week
    - 2026-05-09 (Saturday, EDT, UTC-4)        → weekend RTH check
    - 2026-03-08 (Sunday, DST spring-forward)  → 02:00 EDT skipped
    - 2026-11-01 (Sunday, DST fall-back)       → 01:00 EST repeated
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.time_engine import (
    AnchorPrices,
    InstrumentClass,
    KillzoneTier,
    TimeEngine,
    TimeEngineError,
)


def _utc(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def _et(et_year: int, et_month: int, et_day: int, et_hour: int, et_minute: int) -> datetime:
    """Return UTC datetime corresponding to a wall-clock America/New_York time
    during EDT (UTC-4). Use only for DST-active dates (mid-March to early Nov)."""
    base = datetime(et_year, et_month, et_day, 0, 0, tzinfo=UTC)
    return base + timedelta(hours=et_hour + 4, minutes=et_minute)


def test_evaluate_naive_ts_raises(engine: TimeEngine) -> None:
    with pytest.raises(TimeEngineError):
        engine.evaluate(datetime(2026, 5, 7, 13, 30), instrument="MNQ")


def test_evaluate_ny_am_index_killzone_at_0930_et(engine: TimeEngine) -> None:
    """Index NY AM = 08:30-11:30 ET; 09:30 EDT (Thu) → tier=NY_AM."""
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.NY_AM
    assert ctx.active_killzone_id == "NY_AM_KZ_INDEX"
    assert ctx.instrument_class is InstrumentClass.INDEX


def test_evaluate_ny_am_fx_killzone_at_0700_et(engine: TimeEngine) -> None:
    """FX NY AM = 07:00-10:00 ET; 07:00 EDT (Thu) → tier=NY_AM, id=FX variant."""
    ts = _et(2026, 5, 7, 7, 0)
    ctx = engine.evaluate(ts, instrument="EURUSD")
    assert ctx.in_killzone is KillzoneTier.NY_AM
    assert ctx.active_killzone_id == "NY_AM_KZ_FX"
    assert ctx.instrument_class is InstrumentClass.FX


def test_evaluate_index_at_0700_et_no_index_killzone(engine: TimeEngine) -> None:
    """Index instrument at 07:00 ET → no NY_AM (Index starts 08:30); also no
    other instrument-class=all KZ active at 07:00 ET (London Open ends 05:00)."""
    ts = _et(2026, 5, 7, 7, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is None
    assert ctx.active_killzone_id is None


def test_evaluate_asia_killzone_at_2000_et(engine: TimeEngine) -> None:
    """Asia KZ 19:00-21:00 ET (instrument_class=all); index Thu 20:00 EDT."""
    ts = _et(2026, 5, 7, 20, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.ASIA
    assert ctx.active_killzone_id == "ASIA_KZ"


def test_evaluate_london_open_killzone_at_0230_et(engine: TimeEngine) -> None:
    """London Open KZ 02:00-05:00 ET; 02:30 EDT → tier=LONDON_OPEN."""
    ts = _et(2026, 5, 7, 2, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.LONDON_OPEN


def test_evaluate_overlap_resolved_by_importance_ny_am_wins(engine: TimeEngine) -> None:
    """At 11:00 ET both NY_AM_INDEX (highest) and LONDON_CLOSE_KZ (medium)
    are active for an index instrument → NY_AM wins."""
    ts = _et(2026, 5, 7, 11, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.NY_AM
    assert ctx.active_killzone_id == "NY_AM_KZ_INDEX"


def test_evaluate_london_close_after_ny_am_ends(engine: TimeEngine) -> None:
    """At 11:30 ET NY_AM_INDEX has ended (half-open [start,end)); LONDON_CLOSE
    still active 10:00-12:00 → tier=LONDON_CLOSE."""
    ts = _et(2026, 5, 7, 11, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.LONDON_CLOSE


def test_evaluate_ny_pm_killzone_at_1400_et(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 14, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.NY_PM


def test_evaluate_dead_zone_at_0530_et(engine: TimeEngine) -> None:
    """05:30 ET is between London Open (ends 05:00) and London Close (starts 10:00)."""
    ts = _et(2026, 5, 7, 5, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is None
    assert ctx.active_killzone_id is None
    assert "kz_dead_zone" in ctx.quality_flags


def test_evaluate_macro_950_active(engine: TimeEngine) -> None:
    """09:50 ET MACRO_950 = highest-importance macro; 10:00 ET MACRO_950 still
    active (window 09:50-10:10)."""
    ts = _et(2026, 5, 7, 10, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_macro is True
    assert ctx.active_macro_id == "MACRO_950"


def test_evaluate_macro_overlap_picks_highest_importance(engine: TimeEngine) -> None:
    """At 11:50 ET both NY_LUNCH_MACRO_1150 (medium) and LUNCH_HOUR_MACRO_2026
    (low) fire → medium wins."""
    ts = _et(2026, 5, 7, 11, 50)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_macro is True
    assert ctx.active_macro_id == "NY_LUNCH_MACRO_1150"


def test_evaluate_no_macro_outside_window(engine: TimeEngine) -> None:
    """16:30 ET is outside every macro window."""
    ts = _et(2026, 5, 7, 16, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_macro is False
    assert ctx.active_macro_id is None


def test_evaluate_lunch_blackout_fires_in_window(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 12, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_lunch_blackout is True
    assert "lunch_blackout" in ctx.quality_flags


def test_evaluate_lunch_blackout_off_outside_window(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 14, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_lunch_blackout is False


def test_evaluate_distance_to_nmo_after_midnight(engine: TimeEngine) -> None:
    """09:30 EDT (Thu) → 9.5 hours after 00:00 EDT today."""
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.distance_to_nmo == timedelta(hours=9, minutes=30)


def test_evaluate_distance_to_true_day_open_after_18_et(engine: TimeEngine) -> None:
    """20:00 ET → 2 hours after today's 18:00 TDO."""
    ts = _et(2026, 5, 7, 20, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.distance_to_true_day_open == timedelta(hours=2)


def test_evaluate_distance_to_true_day_open_before_18_et(engine: TimeEngine) -> None:
    """09:30 ET (Thu) → 15.5 hours after yesterday's 18:00 TDO."""
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.distance_to_true_day_open == timedelta(hours=15, minutes=30)


def test_evaluate_distance_to_rth_open_zero_at_market_open(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.distance_to_rth_open == timedelta(0)


def test_evaluate_distance_to_rth_open_weekend_uses_friday(engine: TimeEngine) -> None:
    """Saturday 12:00 ET → most recent RTH = Friday 09:30."""
    # 2026-05-09 = Saturday (Thu+2)
    ts = _et(2026, 5, 9, 12, 0)
    ctx = engine.evaluate(ts, instrument="MNQ")
    expected = timedelta(days=1, hours=2, minutes=30)
    assert ctx.distance_to_rth_open == expected


def test_evaluate_rth_open_distance_for_fx_instrument_is_none(engine: TimeEngine) -> None:
    """RTH_OPEN anchor.instrument_class=index → FX instrument gets None."""
    ts = _et(2026, 5, 7, 14, 0)
    ctx = engine.evaluate(ts, instrument="EURUSD")
    assert ctx.distance_to_rth_open is None
    # NMO and TDO should still be populated (instrument_class=all)
    assert ctx.distance_to_nmo is not None
    assert ctx.distance_to_true_day_open is not None


def test_evaluate_dst_spring_forward_continuity(engine: TimeEngine) -> None:
    """2026-03-08 spring-forward: at 02:00 EST clock jumps to 03:00 EDT, so
    local 02:00-02:59 don't exist. 07:30 UTC = 03:30 EDT (post-transition)
    falls in London Open KZ (02:00-05:00); engine handles the boundary."""
    ts = datetime(2026, 3, 8, 7, 30, tzinfo=UTC)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is KillzoneTier.LONDON_OPEN


def test_evaluate_dst_fall_back_continuity(engine: TimeEngine) -> None:
    """2026-11-01 transition: at 02:00 EDT clock falls back to 01:00 EST.
    13:00 UTC = 08:00 EST (post-transition). NMO anchor = 00:00 ET on Nov 1
    (still EDT since 00:00-01:00 EDT precedes the fold) -> 04:00 UTC.
    Expected NMO distance = 13:00 UTC - 04:00 UTC = 9 h."""
    ts = datetime(2026, 11, 1, 13, 0, tzinfo=UTC)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is None
    assert ctx.distance_to_nmo == timedelta(hours=9)


def test_evaluate_determinism_same_input_same_output(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    a = engine.evaluate(ts, instrument="MNQ")
    b = engine.evaluate(ts, instrument="MNQ")
    assert a == b


def test_evaluate_quality_flags_include_kz_and_macro_tags(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 50)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert "kz_ny_am" in ctx.quality_flags
    assert "kz_id_NY_AM_KZ_INDEX" in ctx.quality_flags
    assert "in_macro" in ctx.quality_flags
    assert "macro_id_MACRO_950" in ctx.quality_flags
    # flags are deterministic / sorted
    assert ctx.quality_flags == sorted(ctx.quality_flags)


def test_evaluate_dead_zone_emits_flag(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 5, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert "kz_dead_zone" in ctx.quality_flags


def test_evaluate_unknown_instrument_uses_index_default(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="ZZZNOTREAL")
    assert ctx.instrument_class is InstrumentClass.INDEX
    assert ctx.in_killzone is KillzoneTier.NY_AM


def test_evaluate_ipda_lookback_default_emitted(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.ipda_lookback_trading_days == 20


def test_evaluate_with_prices_computes_ticks(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate_with_prices(
        ts,
        instrument="MNQ",
        current_price=Decimal("18000.50"),
        anchor_prices=AnchorPrices(
            nmo_price=Decimal("17995.00"),
            true_day_open_price=Decimal("17990.00"),
            rth_open_price=Decimal("18000.50"),
            tick_size=Decimal("0.25"),
        ),
    )
    assert ctx.distance_to_nmo_ticks == Decimal("22.0000")
    assert ctx.distance_to_true_day_open_ticks == Decimal("42.0000")
    assert ctx.distance_to_rth_open_ticks == Decimal("0.0000")


def test_evaluate_with_prices_missing_anchor_yields_none_ticks(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate_with_prices(
        ts,
        instrument="MNQ",
        current_price=Decimal("18000.00"),
        anchor_prices=AnchorPrices(
            nmo_price=None,
            true_day_open_price=None,
            rth_open_price=Decimal("18000.00"),
            tick_size=Decimal("0.25"),
        ),
    )
    assert ctx.distance_to_nmo_ticks is None
    assert ctx.distance_to_true_day_open_ticks is None
    assert ctx.distance_to_rth_open_ticks == Decimal("0.0000")


def test_evaluate_with_prices_non_positive_tick_size_raises(engine: TimeEngine) -> None:
    ts = _et(2026, 5, 7, 9, 30)
    with pytest.raises(TimeEngineError):
        engine.evaluate_with_prices(
            ts,
            instrument="MNQ",
            current_price=Decimal("18000.00"),
            anchor_prices=AnchorPrices(tick_size=Decimal("0")),
        )


def test_evaluate_with_prices_fx_rth_ticks_is_none(engine: TimeEngine) -> None:
    """FX instrument has RTH timedelta=None → ticks must also be None even
    if caller injects a price (engine respects domain semantics)."""
    ts = _et(2026, 5, 7, 9, 30)
    ctx = engine.evaluate_with_prices(
        ts,
        instrument="EURUSD",
        current_price=Decimal("1.1000"),
        anchor_prices=AnchorPrices(
            rth_open_price=Decimal("1.0900"),
            tick_size=Decimal("0.0001"),
        ),
    )
    assert ctx.distance_to_rth_open is None
    assert ctx.distance_to_rth_open_ticks is None


def test_evaluate_does_not_hard_gate_outside_killzone(engine: TimeEngine) -> None:
    """Patrick 弹性原则: dead zone returns valid TimingContext with None tier;
    callers MUST be able to consume this without crashing — engine never
    raises on 'no killzone active'."""
    ts = _et(2026, 5, 7, 5, 30)  # dead zone
    ctx = engine.evaluate(ts, instrument="MNQ")
    assert ctx.in_killzone is None
    assert ctx.in_macro is False
    # All time-anchor distances still populated
    assert ctx.distance_to_nmo is not None
    assert ctx.distance_to_true_day_open is not None
    assert ctx.distance_to_rth_open is not None
