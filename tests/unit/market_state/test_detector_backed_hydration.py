"""Detector-backed MarketStateSnapshot hydration tests."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.market_state import (
    DetectorBackedSnapshotConfig,
    build_detector_backed_snapshot,
    find_unresolved_snapshot_refs,
)
from ict_trader.market_structure import (
    Direction,
    EventStatus,
    M1DetectorStackConfig,
    MarketStructureEvent,
    MarketStructureInputError,
)
from tests.fixtures.m1_replay_data import (
    M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
    M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    load_m1_local_historical_dataset,
)

_T0 = datetime(2026, 5, 1, 13, 0, tzinfo=UTC)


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
    assert snapshot.structure_map.current_direction is None
    assert snapshot.structure_map.last_shift is None
    assert snapshot.structure_map.last_continuation is None
    assert snapshot.timeframe_states[dataset.series.timeframe].orderflow_direction is None


def test_detector_backed_hydration_uses_configured_public_mss_bos_for_direction() -> None:
    snapshot = build_detector_backed_snapshot(
        _mss_then_bos_bullish_bars(),
        config=DetectorBackedSnapshotConfig(
            detector_config=M1DetectorStackConfig(structure_swing_length=3)
        ),
    )

    visible_events = [*snapshot.active_events, *snapshot.recent_events]
    structure_events = [event for event in visible_events if event.event_type in {"mss", "bos"}]
    assert [event.event_type for event in structure_events[:2]] == ["mss", "bos"]
    assert snapshot.structure_map.current_direction == Direction.BULLISH
    assert snapshot.structure_map.last_shift is not None
    assert snapshot.structure_map.last_continuation is not None
    last_shift = snapshot.resolve_ref(snapshot.structure_map.last_shift)
    last_continuation = snapshot.resolve_ref(snapshot.structure_map.last_continuation)
    assert last_shift is not None
    assert last_shift.event_type == "mss"
    assert last_shift.direction == Direction.BULLISH
    assert last_shift.status == EventStatus.CONFIRMED
    assert last_shift.price_level == Decimal("120")
    assert last_shift.formed_at == _T0 + timedelta(minutes=8)
    assert last_shift.confirmed_at == last_shift.formed_at
    assert last_shift.quality_flags["prior_dir"] == "0"
    assert last_shift.quality_flags["new_dir"] == "1"
    assert last_shift.quality_flags["trigger_bar_close"] == Decimal("121")
    assert last_continuation is not None
    assert last_continuation.event_type == "bos"
    assert last_continuation.direction == Direction.BULLISH
    assert last_continuation.quality_flags["prior_dir"] == "1"
    assert last_continuation.quality_flags["new_dir"] == "1"
    timeframe_state = snapshot.timeframe_states[Timeframe.M1]
    assert timeframe_state.orderflow_direction == Direction.BULLISH
    assert timeframe_state.last_mss == last_shift.ref
    assert timeframe_state.last_bos == last_continuation.ref


def test_detector_backed_hydration_keeps_direction_empty_without_mss_or_bos() -> None:
    dataset = load_m1_local_historical_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)

    snapshot = build_detector_backed_snapshot(
        dataset.series.candles,
        config=DetectorBackedSnapshotConfig(
            detector_config=M1DetectorStackConfig(structure_swing_length=10)
        ),
    )

    event_types = {event.event_type for event in [*snapshot.active_events, *snapshot.recent_events]}
    assert "mss" not in event_types
    assert "bos" not in event_types
    assert snapshot.structure_map.current_direction is None
    assert snapshot.structure_map.last_shift is None
    assert snapshot.structure_map.last_continuation is None


@pytest.mark.parametrize(
    ("dataset_id", "symbol", "expected_as_of", "expected_target_ssl", "expected_ote_bottom"),
    (
        (
            M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            "ES 06-26",
            datetime(2025, 12, 18, 2, 5, tzinfo=UTC),
            Decimal("6832.5"),
            Decimal("6838.080"),
        ),
        (
            M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            "YM 06-26",
            datetime(2025, 12, 18, 2, 41, tzinfo=UTC),
            Decimal("48517"),
            Decimal("48550.04"),
        ),
    ),
)
def test_detector_backed_hydration_exposes_es_ym_setup_evidence_slices(
    dataset_id: str,
    symbol: str,
    expected_as_of: datetime,
    expected_target_ssl: Decimal,
    expected_ote_bottom: Decimal,
) -> None:
    dataset = load_m1_local_historical_dataset(dataset_id)

    snapshot = build_detector_backed_snapshot(dataset.series.candles)

    assert snapshot.symbol == symbol
    assert snapshot.as_of == expected_as_of
    assert snapshot.data_watermark == expected_as_of - timedelta(minutes=1)
    assert snapshot.build_warnings == []
    assert find_unresolved_snapshot_refs(snapshot) == []
    assert snapshot.structure_map.current_direction == Direction.BEARISH

    visible_events = [*snapshot.active_events, *snapshot.recent_events]
    shift = _latest_confirmed_event(visible_events, "mss", Direction.BEARISH)
    displacement = _latest_confirmed_event(visible_events, "displacement", Direction.BEARISH)
    fvg = _latest_confirmed_event(visible_events, "fvg", Direction.BEARISH)
    order_block = _latest_confirmed_event(visible_events, "order_block", Direction.BEARISH)
    sweep = _latest_confirmed_event(visible_events, "liquidity_sweep", Direction.BULLISH)
    ote_zone = _latest_confirmed_event(visible_events, "ote_zone", Direction.BEARISH)
    assert snapshot.liquidity_map.nearest_ssl is not None
    target_ssl = snapshot.resolve_ref(snapshot.liquidity_map.nearest_ssl)

    assert shift is not None
    assert snapshot.structure_map.last_shift == shift.ref
    assert shift.price_level is not None
    assert displacement is not None
    assert fvg is not None
    assert fvg.price_zone is not None
    assert fvg.ref in snapshot.structure_map.active_fvgs
    assert order_block is not None
    assert order_block.price_zone is not None
    assert order_block.ref in snapshot.structure_map.active_order_blocks
    assert sweep is not None
    assert sweep.price_level is not None
    assert sweep.ref in snapshot.liquidity_map.recently_swept
    assert target_ssl is not None
    assert target_ssl.event_type == "ssl"
    assert target_ssl.direction == Direction.BEARISH
    assert target_ssl.status == EventStatus.CONFIRMED
    assert target_ssl.price_level == expected_target_ssl

    assert ote_zone is not None
    assert ote_zone.price_zone is not None
    assert ote_zone.price_zone.bottom == expected_ote_bottom
    assert any(
        event.event_type in {"fvg", "order_block"}
        and event.direction == Direction.BEARISH
        and event.status == EventStatus.CONFIRMED
        and event.price_zone is not None
        and _zones_overlap(ote_zone, event)
        for event in visible_events
    )


def test_detector_backed_hydration_requires_closed_candles() -> None:
    with pytest.raises(ValueError, match="closed_candles is required"):
        build_detector_backed_snapshot([])


def test_detector_backed_hydration_rejects_unknown_timestamp_gap() -> None:
    dataset = load_m1_local_historical_dataset(M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID)
    candles = dataset.series.candles
    gapped = [*candles[:5], *candles[6:]]

    with pytest.raises(MarketStructureInputError, match="continuity gap"):
        build_detector_backed_snapshot(gapped)


def test_detector_backed_hydration_accepts_configured_data_verified_gap() -> None:
    candles = [
        _bar(0, "100", "101", "99", "100", symbol="YM 06-26"),
        _bar(1, "100", "102", "100", "101", symbol="YM 06-26"),
        _bar(2, "101", "103", "101", "102", symbol="YM 06-26"),
        _bar(40, "110", "112", "110", "111", symbol="YM 06-26"),
        _bar(41, "111", "113", "111", "112", symbol="YM 06-26"),
        _bar(42, "112", "114", "112", "113", symbol="YM 06-26"),
    ]

    snapshot = build_detector_backed_snapshot(
        candles,
        config=DetectorBackedSnapshotConfig(
            detector_config=M1DetectorStackConfig(
                tick_size=Decimal("1"),
                require_contiguous_timestamps=False,
            )
        ),
    )

    assert snapshot.symbol == "YM 06-26"
    assert snapshot.latest_price == Decimal("113")
    assert snapshot.recent_candles[Timeframe.M1] == candles
    opening_gap = next(
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.event_type == "opening_gap"
    )
    assert opening_gap.symbol == "YM 06-26"
    assert opening_gap.quality_flags["gap_type"] == "ndog"
    assert opening_gap.price_zone is not None
    assert opening_gap.price_zone.top == Decimal("110")
    assert opening_gap.price_zone.bottom == Decimal("102")


def test_detector_backed_hydration_rejects_configured_gap_without_tick_size() -> None:
    candles = [
        _bar(0, "100", "101", "99", "100", symbol="YM 06-26"),
        _bar(1, "100", "102", "100", "101", symbol="YM 06-26"),
        _bar(40, "110", "112", "110", "111", symbol="YM 06-26"),
    ]

    with pytest.raises(MarketStructureInputError, match="tick_size is required"):
        build_detector_backed_snapshot(
            candles,
            config=DetectorBackedSnapshotConfig(
                detector_config=M1DetectorStackConfig(require_contiguous_timestamps=False)
            ),
        )


def _bar(
    minute: int,
    open_: str,
    high: str,
    low: str,
    close: str,
    *,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=Timeframe.M1,
        ts_utc=_T0 + timedelta(minutes=minute),
        open=Decimal(open_),
        high=Decimal(high),
        low=Decimal(low),
        close=Decimal(close),
        volume=Decimal("10"),
    )


def _mss_then_bos_bullish_bars() -> list[Candle]:
    return [
        _bar(0, "110", "115", "110", "114"),
        _bar(1, "114", "118", "109", "117"),
        _bar(2, "117", "120", "115", "119"),
        _bar(3, "119", "120", "117", "118"),
        _bar(4, "118", "119", "111", "112"),
        _bar(5, "112", "113", "110", "111"),
        _bar(6, "111", "115", "110", "114"),
        _bar(7, "114", "118", "112", "117"),
        _bar(8, "117", "122", "116", "121"),
        _bar(9, "121", "125", "120", "124"),
        _bar(10, "124", "128", "123", "127"),
        _bar(11, "127", "130", "126", "129"),
        _bar(12, "129", "129", "124", "125"),
        _bar(13, "125", "126", "123", "124"),
        _bar(14, "124", "125", "122", "123"),
        _bar(15, "123", "131", "122", "131"),
    ]


def _latest_confirmed_event(
    events: list[MarketStructureEvent],
    event_type: str,
    direction: Direction,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in events
        if event.event_type == event_type
        and event.direction == direction
        and event.status == EventStatus.CONFIRMED
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _zones_overlap(left: MarketStructureEvent, right: MarketStructureEvent) -> bool:
    if left.price_zone is None or right.price_zone is None:
        return False
    return bool(
        min(left.price_zone.top, right.price_zone.top)
        > max(
            left.price_zone.bottom,
            right.price_zone.bottom,
        )
    )
