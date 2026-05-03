"""M1 offline HTF / multi-timeframe fixture acceptance gate.

Run with:
    pytest tests/acceptance/test_m1_offline_htf_multitimeframe_fixture_gate.py
"""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline import AggregationError, Timeframe
from ict_trader.market_state import build_market_state_snapshot
from tests.fixtures.m1_htf_replay import (
    OFFLINE_HTF_AGGREGATED_TIMEFRAMES,
    OFFLINE_HTF_AGGREGATION_AS_OF,
    OFFLINE_HTF_FIXTURE_POLICY,
    OFFLINE_HTF_NO_GO_TIMEFRAMES,
    aggregate_offline_m1_to_closed_htf,
    build_offline_htf_m1_candle_series,
    build_offline_htf_recent_candles,
)


def test_offline_htf_policy_hydrates_snapshot_recent_candles_without_contract_changes() -> None:
    series = build_offline_htf_m1_candle_series()
    recent_candles = build_offline_htf_recent_candles(series)
    snapshot = build_market_state_snapshot(
        symbol=series.symbol,
        as_of=OFFLINE_HTF_AGGREGATION_AS_OF,
        base_timeframe=Timeframe.M1,
        data_watermark=series.candles[-1].ts_utc,
        events=(),
        recent_candles=recent_candles,
    )

    expected_keys = {Timeframe.M1, *OFFLINE_HTF_AGGREGATED_TIMEFRAMES}
    if set(recent_candles) != expected_keys:
        _fail("data", f"unexpected offline HTF recent_candles keys: {set(recent_candles)}")
    if any(timeframe in recent_candles for timeframe in OFFLINE_HTF_NO_GO_TIMEFRAMES):
        _fail("data", "H4 / D1 must not be synthesized by deterministic M1 aggregation")
    if snapshot.build_warnings:
        _fail("snapshot", f"snapshot build_warnings must stay empty: {snapshot.build_warnings}")
    if snapshot.recent_candles != recent_candles:
        _fail("snapshot", "snapshot recent_candles did not preserve offline HTF fixture output")
    if set(snapshot.timeframe_states) != expected_keys:
        _fail("snapshot", f"snapshot timeframe_states missing HTF keys: {snapshot.timeframe_states}")
    if snapshot.latest_price != Decimal("10059.5"):
        _fail("snapshot", "latest_price must still come from the base M1 candle series")

    expected_counts = {
        Timeframe.M1: 60,
        Timeframe.M5: 12,
        Timeframe.M15: 4,
        Timeframe.H1: 1,
    }
    for timeframe, expected_count in expected_counts.items():
        candles = snapshot.recent_candles[timeframe]
        if len(candles) != expected_count:
            _fail("data", f"{timeframe.value} expected {expected_count} candles, got {len(candles)}")
        if any(not candle.is_closed for candle in candles):
            _fail("data", f"{timeframe.value} contains open candles")
        for candle in candles:
            bucket_end = candle.ts_utc + timedelta(seconds=timeframe.seconds())
            if bucket_end > OFFLINE_HTF_AGGREGATION_AS_OF:
                _fail("data", f"{timeframe.value} candle leaks future bucket ending {bucket_end}")

    if snapshot.timeframe_states[Timeframe.H1].last_closed_candle_at != snapshot.recent_candles[
        Timeframe.H1
    ][-1].ts_utc:
        _fail("snapshot", "H1 TimeframeState did not hydrate from HTF recent_candles")


def test_offline_htf_policy_fails_data_stage_before_snapshot_on_partial_h1_bucket() -> None:
    series = build_offline_htf_m1_candle_series().model_copy(
        update={"candles": build_offline_htf_m1_candle_series().candles[:20]}
    )

    with pytest.raises(AggregationError) as exc:
        aggregate_offline_m1_to_closed_htf(series, Timeframe.H1)

    message = str(exc.value)
    if not message.startswith("[data]"):
        _fail("data", f"partial H1 bucket failure must be localized to [data]: {message}")
    if "partial 1h bucket" not in message:
        _fail("data", f"partial H1 failure did not expose bucket reason: {message}")


@pytest.mark.parametrize("timeframe", sorted(OFFLINE_HTF_NO_GO_TIMEFRAMES, key=lambda tf: tf.value))
def test_offline_htf_policy_keeps_h4_d1_no_go_until_separate_calendar_policy(
    timeframe: Timeframe,
) -> None:
    series = build_offline_htf_m1_candle_series()

    with pytest.raises(AggregationError) as exc:
        aggregate_offline_m1_to_closed_htf(series, timeframe)

    message = str(exc.value)
    if not message.startswith("[data]"):
        _fail("data", f"H4 / D1 no-go failure must be localized to [data]: {message}")
    if OFFLINE_HTF_FIXTURE_POLICY[timeframe] != (
        "no_go_without_session_calendar_policy_or_recorded_fixture"
    ):
        _fail("data", f"{timeframe.value} policy must remain explicit no-go")


def _fail(stage: str, message: str) -> None:
    raise AssertionError(f"[{stage}] {message}")
