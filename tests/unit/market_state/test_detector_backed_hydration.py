"""Detector-backed MarketStateSnapshot hydration tests."""

from __future__ import annotations

from datetime import timedelta
from decimal import Decimal

import pytest

from ict_trader.market_state import (
    build_detector_backed_snapshot,
    find_unresolved_snapshot_refs,
)
from ict_trader.market_structure import EventStatus, MarketStructureInputError
from tests.fixtures.m1_replay_data import (
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
    load_m1_local_historical_dataset,
)


def test_detector_backed_hydration_builds_realdata_snapshot_without_private_state() -> None:
    dataset = load_m1_local_historical_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    candles = dataset.series.candles

    snapshot = build_detector_backed_snapshot(candles)

    assert snapshot.symbol == "NQ 06-26"
    assert snapshot.as_of == candles[-1].ts_utc + timedelta(minutes=1)
    assert snapshot.data_watermark == candles[-1].ts_utc
    assert snapshot.latest_price == candles[-1].close
    assert snapshot.build_warnings == []
    assert find_unresolved_snapshot_refs(snapshot) == []
    assert snapshot.recent_candles[dataset.series.timeframe] == list(candles)

    event_types = {event.event_type for event in [*snapshot.active_events, *snapshot.recent_events]}
    assert "fvg" in event_types
    assert "displacement" in event_types
    assert "mss" not in event_types
    assert "bos" not in event_types
    assert "bsl" in event_types
    assert "ssl" in event_types
    assert "liquidity_sweep" not in event_types
    assert "breaker_block" not in event_types
    assert "ote_zone" not in event_types

    nearest_bsl_ref = snapshot.liquidity_map.nearest_bsl
    nearest_ssl_ref = snapshot.liquidity_map.nearest_ssl
    assert nearest_bsl_ref is not None
    assert nearest_ssl_ref is not None
    nearest_bsl = snapshot.resolve_ref(nearest_bsl_ref)
    nearest_ssl = snapshot.resolve_ref(nearest_ssl_ref)
    assert nearest_bsl is not None
    assert nearest_bsl.event_type == "bsl"
    assert nearest_bsl.status == EventStatus.CONFIRMED
    assert nearest_bsl.price_level == Decimal("24470")
    assert nearest_ssl is not None
    assert nearest_ssl.event_type == "ssl"
    assert nearest_ssl.status == EventStatus.CONFIRMED
    assert nearest_ssl.price_level == Decimal("24380")
    assert snapshot.liquidity_map.draw_candidates == [
        nearest_ssl.ref,
        nearest_bsl.ref,
    ]
    assert snapshot.timeframe_states[dataset.series.timeframe].active_liquidity_refs == [
        nearest_ssl.ref,
        nearest_bsl.ref,
    ]


def test_detector_backed_hydration_requires_closed_candles() -> None:
    with pytest.raises(ValueError, match="closed_candles is required"):
        build_detector_backed_snapshot([])


def test_detector_backed_hydration_rejects_unknown_timestamp_gap() -> None:
    dataset = load_m1_local_historical_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    candles = dataset.series.candles
    gapped = [*candles[:5], *candles[6:]]

    with pytest.raises(MarketStructureInputError, match="continuity gap"):
        build_detector_backed_snapshot(gapped)
