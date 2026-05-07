"""TimingContext + KillzoneWindow / MacroWindow / AvoidWindow validators."""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta

import pytest
from pydantic import ValidationError

from ict_trader.time_engine import (
    AvoidWindow,
    InstrumentClass,
    KillzoneTier,
    KillzoneWindow,
    MacroWindow,
    TimingContext,
)


def _ctx(**overrides: object) -> TimingContext:
    base: dict[str, object] = dict(
        ts=datetime(2026, 5, 7, 13, 30, tzinfo=UTC),
        instrument="MNQ",
        instrument_class=InstrumentClass.INDEX,
        in_killzone=KillzoneTier.NY_AM,
        active_killzone_id="NY_AM_KZ_INDEX",
        in_macro=False,
        active_macro_id=None,
        in_lunch_blackout=False,
        distance_to_nmo=timedelta(hours=9, minutes=30),
        distance_to_true_day_open=timedelta(hours=15, minutes=30),
        distance_to_rth_open=timedelta(0),
        ipda_lookback_trading_days=20,
        quality_flags=["kz_ny_am"],
    )
    base.update(overrides)
    return TimingContext(**base)  # type: ignore[arg-type]


def test_timing_context_valid_construction() -> None:
    ctx = _ctx()
    assert ctx.killzone_active is True
    assert ctx.in_killzone is KillzoneTier.NY_AM


def test_timing_context_naive_ts_raises() -> None:
    naive = datetime(2026, 5, 7, 13, 30)
    with pytest.raises(ValidationError):
        _ctx(ts=naive)


def test_timing_context_killzone_id_consistency_required() -> None:
    """`in_killzone is None` and `active_killzone_id is None` must agree."""
    with pytest.raises(ValidationError):
        _ctx(in_killzone=None, active_killzone_id="NY_AM_KZ_INDEX")
    with pytest.raises(ValidationError):
        _ctx(in_killzone=KillzoneTier.NY_AM, active_killzone_id=None)


def test_timing_context_macro_id_consistency_required() -> None:
    with pytest.raises(ValidationError):
        _ctx(in_macro=True, active_macro_id=None)
    with pytest.raises(ValidationError):
        _ctx(in_macro=False, active_macro_id="MACRO_950")


def test_timing_context_killzone_active_property_for_dead_zone() -> None:
    ctx = _ctx(in_killzone=None, active_killzone_id=None, quality_flags=["kz_dead_zone"])
    assert ctx.killzone_active is False


def test_timing_context_empty_instrument_raises() -> None:
    with pytest.raises(ValidationError):
        _ctx(instrument="   ")


def test_killzone_window_zero_duration_raises() -> None:
    with pytest.raises(ValidationError):
        KillzoneWindow(
            id="ZERO",
            tier=KillzoneTier.NY_AM,
            start_local=time(9, 30),
            end_local=time(9, 30),
        )


def test_macro_window_zero_duration_raises() -> None:
    with pytest.raises(ValidationError):
        MacroWindow(id="ZERO", start_local=time(9, 50), end_local=time(9, 50))


def test_avoid_window_zero_duration_raises() -> None:
    with pytest.raises(ValidationError):
        AvoidWindow(id="ZERO", start_local=time(12, 0), end_local=time(12, 0))


def test_timing_context_is_frozen() -> None:
    ctx = _ctx()
    with pytest.raises(ValidationError):
        # frozen=True → setattr raises pydantic ValidationError
        ctx.in_macro = True
