"""Unit tests for :class:`RecordedLiveReplayConfig` (§4.1)."""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.data_pipeline.recorded_live_source import (
    AcceleratedPacing,
    AsFastAsPossiblePacing,
    RealTimePacing,
    RecordedLiveDataError,
    RecordedLiveReplayConfig,
)


def _ts(year: int, month: int, day: int, hour: int = 0, minute: int = 0) -> datetime:
    return datetime(year, month, day, hour, minute, tzinfo=UTC)


def test_config_minimal_construct_ok() -> None:
    cfg = RecordedLiveReplayConfig(
        source_id="local_historical_nq_06_26_1m_realdata",
        symbol="NQ 06-26",
        timeframe=Timeframe.M1,
        start_ts=_ts(2026, 3, 20, 13, 30),
        end_ts=_ts(2026, 3, 20, 13, 50),
        pacing=AsFastAsPossiblePacing(),
    )
    assert cfg.capture_run_id is None
    assert isinstance(cfg.pacing, AsFastAsPossiblePacing)


def test_config_capture_run_id_round_trip() -> None:
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ 06-26",
        timeframe=Timeframe.M5,
        start_ts=_ts(2026, 3, 20, 13, 30),
        end_ts=_ts(2026, 3, 20, 14, 30),
        pacing=AcceleratedPacing(accel_factor=Decimal("60")),
        capture_run_id="cap-run-001",
    )
    assert cfg.capture_run_id == "cap-run-001"


def test_config_rejects_naive_start_ts() -> None:
    with pytest.raises(RecordedLiveDataError, match="start_ts"):
        RecordedLiveReplayConfig(
            source_id="src",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            start_ts=datetime(2026, 3, 20, 13, 30),
            end_ts=_ts(2026, 3, 20, 13, 50),
            pacing=RealTimePacing(),
        )


def test_config_rejects_naive_end_ts() -> None:
    with pytest.raises(RecordedLiveDataError, match="end_ts"):
        RecordedLiveReplayConfig(
            source_id="src",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            start_ts=_ts(2026, 3, 20, 13, 30),
            end_ts=datetime(2026, 3, 20, 13, 50),
            pacing=RealTimePacing(),
        )


def test_config_rejects_non_utc_offset() -> None:
    with pytest.raises(RecordedLiveDataError):
        RecordedLiveReplayConfig(
            source_id="src",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            start_ts=datetime(
                2026,
                3,
                20,
                13,
                30,
                tzinfo=timezone(timedelta(hours=8)),
            ),
            end_ts=_ts(2026, 3, 20, 13, 50),
            pacing=RealTimePacing(),
        )


def test_config_rejects_start_after_end() -> None:
    with pytest.raises(RecordedLiveDataError, match="cannot be after"):
        RecordedLiveReplayConfig(
            source_id="src",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            start_ts=_ts(2026, 3, 20, 13, 51),
            end_ts=_ts(2026, 3, 20, 13, 50),
            pacing=RealTimePacing(),
        )


def test_config_allows_start_equal_end() -> None:
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        start_ts=_ts(2026, 3, 20, 13, 30),
        end_ts=_ts(2026, 3, 20, 13, 30),
        pacing=RealTimePacing(),
    )
    assert cfg.start_ts == cfg.end_ts


def test_config_rejects_blank_source_id() -> None:
    with pytest.raises(RecordedLiveDataError, match="source_id"):
        RecordedLiveReplayConfig(
            source_id="   ",
            symbol="MNQ",
            timeframe=Timeframe.M1,
            start_ts=_ts(2026, 3, 20),
            end_ts=_ts(2026, 3, 20),
            pacing=RealTimePacing(),
        )


def test_config_rejects_blank_symbol() -> None:
    with pytest.raises(RecordedLiveDataError, match="symbol"):
        RecordedLiveReplayConfig(
            source_id="src",
            symbol="",
            timeframe=Timeframe.M1,
            start_ts=_ts(2026, 3, 20),
            end_ts=_ts(2026, 3, 20),
            pacing=RealTimePacing(),
        )


def test_accelerated_pacing_rejects_zero_factor() -> None:
    with pytest.raises(RecordedLiveDataError, match="accel_factor"):
        AcceleratedPacing(accel_factor=Decimal(0))


def test_accelerated_pacing_rejects_negative_factor() -> None:
    with pytest.raises(RecordedLiveDataError, match="accel_factor"):
        AcceleratedPacing(accel_factor=Decimal("-1.5"))


def test_accelerated_pacing_accepts_fractional_factor() -> None:
    p = AcceleratedPacing(accel_factor=Decimal("0.5"))
    assert p.accel_factor == Decimal("0.5")


def test_config_is_frozen() -> None:
    cfg = RecordedLiveReplayConfig(
        source_id="src",
        symbol="MNQ",
        timeframe=Timeframe.M1,
        start_ts=_ts(2026, 3, 20),
        end_ts=_ts(2026, 3, 20),
        pacing=RealTimePacing(),
    )
    with pytest.raises((AttributeError, TypeError)):
        cfg.symbol = "NQ"  # type: ignore[misc, assignment, unused-ignore]
