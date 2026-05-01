"""Unit tests for local deterministic replay candle fixture source."""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime
from decimal import Decimal

import pytest

from ict_trader.data_pipeline import (
    Candle,
    CandleSeries,
    LocalReplayCandleFixtureSource,
    OHLCVQuery,
    ReplayFixtureScenarioNotFoundError,
    Timeframe,
)
from tests.fixtures.m1_replay_data import M1_REPLAY_CANDLE_FIXTURE_PATH
from tests.fixtures.m1_unicorn_replay import SCENARIO_ID as UNICORN_SCENARIO_ID


def test_replay_fixture_source_hydrates_deterministic_candle_series() -> None:
    source = LocalReplayCandleFixtureSource(M1_REPLAY_CANDLE_FIXTURE_PATH)

    first = source.load_fixture(UNICORN_SCENARIO_ID)
    second = source.load_fixture(UNICORN_SCENARIO_ID)

    assert first.source_id == "m1-deterministic-replay-candles-v1"
    assert first.series.id == second.series.id
    assert first.series.symbol == "MNQ"
    assert first.series.timeframe == Timeframe.M1
    assert first.series.source_id == f"{first.source_id}:{UNICORN_SCENARIO_ID}"
    assert first.series.candles[0].source == (
        f"replay_fixture:{first.source_id}:{UNICORN_SCENARIO_ID}"
    )
    assert first.as_of == datetime(2026, 5, 1, 13, 39, tzinfo=UTC)
    assert first.data_watermark == datetime(2026, 5, 1, 13, 38, tzinfo=UTC)
    assert [candle.close for candle in first.series.candles][-1] == Decimal("18418.25")


def test_replay_fixture_source_implements_historical_query_for_bound_scenario() -> None:
    source = LocalReplayCandleFixtureSource(
        M1_REPLAY_CANDLE_FIXTURE_PATH,
        scenario_id=UNICORN_SCENARIO_ID,
    )

    candles = asyncio.run(
        source.get_historical_ohlcv(OHLCVQuery(symbol="MNQ", timeframe=Timeframe.M1, count=2))
    )

    assert [candle.ts_utc.minute for candle in candles] == [34, 35]
    assert [candle.close for candle in candles] == [Decimal("18413.75"), Decimal("18418.25")]


def test_replay_fixture_source_requires_scenario_id_for_multi_scenario_file() -> None:
    source = LocalReplayCandleFixtureSource(M1_REPLAY_CANDLE_FIXTURE_PATH)

    with pytest.raises(ReplayFixtureScenarioNotFoundError, match="scenario_id is required"):
        source.load_fixture()


def test_candle_series_rejects_mixed_symbol_or_timeframe() -> None:
    ts = datetime(2026, 5, 1, 13, 30, tzinfo=UTC)
    candle = Candle(
        symbol="ES",
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal("100"),
        high=Decimal("101"),
        low=Decimal("99"),
        close=Decimal("100.5"),
    )

    with pytest.raises(ValueError, match="outside 'MNQ'"):
        CandleSeries(
            source_id="unit",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            candles=(candle,),
        )
