"""Unit tests for INN-64 offline HTF aggregation policy gates."""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.data_pipeline import AggregationError, Candle, CandleSeries, Timeframe
from tests.fixtures.m1_htf_replay import (
    OFFLINE_HTF_FIXTURE_POLICY,
    aggregate_offline_m1_to_closed_htf,
    build_offline_htf_m1_candle_series,
)


def test_offline_policy_aggregates_full_m1_window_to_m5_m15_and_h1() -> None:
    series = build_offline_htf_m1_candle_series()

    m5 = aggregate_offline_m1_to_closed_htf(series, Timeframe.M5)
    m15 = aggregate_offline_m1_to_closed_htf(series, Timeframe.M15)
    h1 = aggregate_offline_m1_to_closed_htf(series, Timeframe.H1)

    assert len(m5.candles) == 12
    assert len(m15.candles) == 4
    assert len(h1.candles) == 1
    assert m5.timeframe == Timeframe.M5
    assert m15.timeframe == Timeframe.M15
    assert h1.timeframe == Timeframe.H1
    assert all(candle.is_closed for candle in [*m5.candles, *m15.candles, *h1.candles])

    first_m5 = m5.candles[0]
    assert first_m5.ts_utc == datetime(2026, 5, 1, 13, 0, tzinfo=UTC)
    assert first_m5.open == Decimal("10000")
    assert first_m5.high == Decimal("10006")
    assert first_m5.low == Decimal("9997")
    assert first_m5.close == Decimal("10004.5")
    assert first_m5.volume == Decimal("510")

    h1_bar = h1.candles[0]
    assert h1_bar.open == Decimal("10000")
    assert h1_bar.high == Decimal("10061")
    assert h1_bar.low == Decimal("9997")
    assert h1_bar.close == Decimal("10059.5")
    assert h1_bar.volume == Decimal("7770")
    assert h1_bar.raw is not None
    assert h1_bar.raw["aggregation_policy"] == OFFLINE_HTF_FIXTURE_POLICY[Timeframe.H1]
    assert h1_bar.raw["input_series_id"] == str(series.id)
    assert h1_bar.raw["required_m1_bars"] == 60


@pytest.mark.parametrize("target_tf", [Timeframe.H4, Timeframe.D1])
def test_offline_policy_keeps_h4_d1_as_explicit_no_go(target_tf: Timeframe) -> None:
    series = build_offline_htf_m1_candle_series()

    with pytest.raises(AggregationError) as exc:
        aggregate_offline_m1_to_closed_htf(series, target_tf)

    assert str(exc.value).startswith("[data]")
    assert "no-go" in str(exc.value)
    assert OFFLINE_HTF_FIXTURE_POLICY[target_tf].startswith("no_go")


def test_offline_policy_rejects_mixed_symbol_before_aggregation() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:5])
    candles[2] = candles[2].model_copy(update={"symbol": "ES"})

    with pytest.raises(AggregationError, match="mixed symbol"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def test_offline_policy_rejects_mixed_timeframe_before_aggregation() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:5])
    candles[2] = candles[2].model_copy(update={"timeframe": Timeframe.M5})

    with pytest.raises(AggregationError, match="mixed timeframe"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def test_offline_policy_rejects_duplicate_m1_timestamp() -> None:
    source = list(build_offline_htf_m1_candle_series().candles[:5])
    candles = [source[0], source[1], source[1], source[3], source[4]]

    with pytest.raises(AggregationError, match="duplicate M1 candle timestamp"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def test_offline_policy_rejects_out_of_order_m1_timestamp() -> None:
    source = list(build_offline_htf_m1_candle_series().candles[:5])
    candles = [source[1], source[0], *source[2:]]

    with pytest.raises(AggregationError, match="strictly increasing"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def test_offline_policy_rejects_1m_gap_before_target_bucketing() -> None:
    source = list(build_offline_htf_m1_candle_series().candles[:6])
    candles = [source[0], source[1], *source[3:]]

    with pytest.raises(AggregationError, match="1m continuity gap"):
        aggregate_offline_m1_to_closed_htf(_series(candles), Timeframe.M5)


def test_offline_policy_rejects_partial_target_bucket() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:4])

    with pytest.raises(AggregationError, match="partial 5m bucket"):
        aggregate_offline_m1_to_closed_htf(
            _series(candles),
            Timeframe.M5,
            as_of=datetime(2026, 5, 1, 13, 5, tzinfo=UTC),
        )


def test_offline_policy_rejects_future_leakage_against_as_of() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:5])

    with pytest.raises(AggregationError, match="future leakage"):
        aggregate_offline_m1_to_closed_htf(
            _series(candles),
            Timeframe.M5,
            as_of=datetime(2026, 5, 1, 13, 4, tzinfo=UTC),
        )


def test_offline_policy_rejects_open_m1_candle() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:5])
    candles[4] = candles[4].model_copy(update={"is_closed": False})

    with pytest.raises(AggregationError, match="open M1 candle"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def test_offline_policy_rejects_mixed_source_tags() -> None:
    candles = list(build_offline_htf_m1_candle_series().candles[:5])
    candles[4] = candles[4].model_copy(update={"source": "local_fixture:other"})

    with pytest.raises(AggregationError, match="mixed source tags"):
        aggregate_offline_m1_to_closed_htf(_unsafe_series(candles), Timeframe.M5)


def _series(candles: list[Candle]) -> CandleSeries:
    return CandleSeries(
        source_id="unit-offline-htf",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=tuple(candles),
    )


def _unsafe_series(candles: list[Candle]) -> CandleSeries:
    return CandleSeries.model_construct(
        id=uuid4(),
        source_id="unit-offline-htf",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        candles=tuple(candles),
    )
