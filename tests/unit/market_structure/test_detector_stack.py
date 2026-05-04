"""Focused tests for M1 detector stack input compatibility."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.market_structure import (
    EventStatus,
    M1DetectorStackConfig,
    MarketStructureInputError,
    infer_tick_size,
    scan_closed_candles_to_market_structure_events,
)

_T0 = datetime(2026, 5, 1, 13, 0, tzinfo=UTC)


def test_infer_tick_size_uses_ohlc_prices_not_symbol_name() -> None:
    bars = [
        _bar(0, "30.000", "30.010", "29.995", "30.005", symbol="SIL 07-26"),
        _bar(1, "30.005", "30.015", "30.000", "30.010", symbol="SIL 07-26"),
    ]

    assert infer_tick_size(bars) == Decimal("0.005")


def test_stack_defaults_to_rejecting_unknown_timestamp_gap() -> None:
    with pytest.raises(MarketStructureInputError, match="continuity gap"):
        scan_closed_candles_to_market_structure_events(_ym_session_gap_bars())


def test_stack_rejects_configured_gap_without_explicit_tick_size() -> None:
    with pytest.raises(MarketStructureInputError, match="tick_size is required"):
        scan_closed_candles_to_market_structure_events(
            _ym_session_gap_bars(),
            config=M1DetectorStackConfig(require_contiguous_timestamps=False),
        )


def test_stack_accepts_configured_data_verified_gap_for_non_nq_symbol() -> None:
    events = scan_closed_candles_to_market_structure_events(
        _ym_session_gap_bars(),
        config=M1DetectorStackConfig(
            tick_size=Decimal("1"),
            require_contiguous_timestamps=False,
        ),
    )

    opening_gaps = [event for event in events if event.event_type == "opening_gap"]
    assert len(opening_gaps) == 1
    opening_gap = opening_gaps[0]
    assert opening_gap.symbol == "YM 06-26"
    assert opening_gap.status == EventStatus.CONFIRMED
    assert opening_gap.quality_flags["gap_type"] == "ndog"
    assert opening_gap.price_zone is not None
    assert opening_gap.price_zone.top == Decimal("110")
    assert opening_gap.price_zone.bottom == Decimal("102")


def _ym_session_gap_bars() -> list[Candle]:
    return [
        _bar(0, "100", "101", "99", "100", symbol="YM 06-26"),
        _bar(1, "100", "102", "100", "101", symbol="YM 06-26"),
        _bar(2, "101", "103", "101", "102", symbol="YM 06-26"),
        _bar(40, "110", "112", "110", "111", symbol="YM 06-26"),
        _bar(41, "111", "113", "111", "112", symbol="YM 06-26"),
        _bar(42, "112", "114", "112", "113", symbol="YM 06-26"),
    ]


def _bar(
    minute: int,
    open_: str,
    high: str,
    low: str,
    close: str,
    *,
    symbol: str,
    timeframe: Timeframe = Timeframe.M1,
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=timeframe,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=Decimal("10"),
    )
