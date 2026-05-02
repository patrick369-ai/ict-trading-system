"""Unit tests for local historical market data ingestion boundary."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ict_trader.data_pipeline import (
    LocalHistoricalCandleSource,
    LocalHistoricalDataError,
    OHLCVQuery,
    Timeframe,
)


def test_local_historical_json_manifest_hydrates_canonical_candle_series(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(
        json.dumps(
            {
                "symbol": "MNQ",
                "timeframe": "1m",
                "candles": [_row(30), _row(31, high="102", close="101.25")],
            }
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "json"}])

    source = LocalHistoricalCandleSource(manifest_path)
    loaded = source.load_dataset()
    loaded_again = source.load_dataset()

    assert source.source_id == "unit-local-historical"
    assert source.dataset_ids == ("unit-valid",)
    assert loaded.dataset_id == "unit-valid"
    assert loaded.session_name == "NY"
    assert loaded.session_timezone == "America/New_York"
    assert loaded.series.id == loaded_again.series.id
    assert loaded.series.symbol == "MNQ"
    assert loaded.series.timeframe == Timeframe.M1
    assert loaded.series.source_id == "unit-local-historical:unit-valid"
    assert loaded.series.candles[-1].close == Decimal("101.25")
    assert loaded.series.candles[0].source == "local_historical:unit-local-historical:unit-valid"

    candles = asyncio.run(
        source.get_historical_ohlcv(OHLCVQuery(symbol="MNQ", timeframe=Timeframe.M1, count=1))
    )
    assert [candle.close for candle in candles] == [Decimal("101.25")]


def test_local_historical_csv_manifest_hydrates_candle_series(tmp_path: Path) -> None:
    data_path = tmp_path / "candles.csv"
    data_path.write_text(
        "\n".join(
            [
                "symbol,timeframe,ts_utc,open,high,low,close,volume,is_closed",
                "MNQ,1m,2026-05-01T13:30:00+00:00,100,101,99,100.5,10,true",
                "MNQ,1m,2026-05-01T13:31:00+00:00,100.5,102,100,101.5,11,true",
            ]
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "csv"}])

    loaded = LocalHistoricalCandleSource(manifest_path).load_dataset()

    assert len(loaded.series.candles) == 2
    assert loaded.series.candles[1].volume == Decimal("11")


def test_local_historical_source_fails_closed_on_missing_candle_field(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    row = _row(30)
    row.pop("close")
    data_path.write_text(json.dumps({"candles": [row]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "close" in str(exc.value)


def test_local_historical_source_fails_closed_on_unordered_timestamps(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(31), _row(30)]), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(LocalHistoricalDataError, match=r"^\[data\].*strictly increasing"):
        LocalHistoricalCandleSource(manifest_path).load_dataset()


def test_local_historical_source_fails_closed_on_invalid_ohlc(tmp_path: Path) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30, high="100", close="101")]), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "high" in str(exc.value)


def test_local_historical_source_fails_closed_on_symbol_or_timeframe_mismatch(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30, symbol="ES")]), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(LocalHistoricalDataError, match=r"^\[data\].*dataset symbol"):
        LocalHistoricalCandleSource(manifest_path).load_dataset()


def test_local_historical_source_fails_closed_on_timeframe_mismatch(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30, timeframe="5m")]), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(LocalHistoricalDataError, match=r"^\[data\].*dataset timeframe"):
        LocalHistoricalCandleSource(manifest_path).load_dataset()


def test_local_historical_source_fails_closed_on_timezone_metadata_error(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30)]), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"timestamp_timezone": "America/New_York"},
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path)

    assert str(exc.value).startswith("[data]")
    assert "timestamp_timezone" in str(exc.value)


def test_local_historical_source_fails_closed_on_path_outside_manifest_dir(
    tmp_path: Path,
) -> None:
    manifest_path = _write_manifest(tmp_path, files=[{"path": "../outside.json"}])

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "must stay under manifest directory" in str(exc.value)


def test_local_historical_source_fails_closed_on_data_watermark_before_latest_candle(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30), _row(31)]), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={
            "data_watermark": datetime(2026, 5, 1, 13, 30, tzinfo=UTC).isoformat()
        },
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "data_watermark" in str(exc.value)


def test_local_historical_source_fails_closed_on_data_watermark_after_as_of(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "candles.json"
    data_path.write_text(json.dumps([_row(30)]), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={
            "data_watermark": datetime(2026, 5, 1, 13, 33, tzinfo=UTC).isoformat()
        },
    )

    with pytest.raises(LocalHistoricalDataError) as exc:
        LocalHistoricalCandleSource(manifest_path)

    assert str(exc.value).startswith("[data]")
    assert "data_watermark" in str(exc.value)


def _row(
    minute: int,
    *,
    symbol: str = "MNQ",
    timeframe: str = "1m",
    high: str = "101",
    close: str = "100.5",
) -> dict[str, str]:
    return {
        "symbol": symbol,
        "timeframe": timeframe,
        "ts_utc": f"2026-05-01T13:{minute:02d}:00+00:00",
        "open": "100",
        "high": high,
        "low": "99",
        "close": close,
        "volume": "10",
    }


def _write_manifest(
    tmp_path: Path,
    *,
    files: list[dict[str, str]],
    dataset_overrides: dict[str, Any] | None = None,
) -> Path:
    dataset = {
        "dataset_id": "unit-valid",
        "symbol": "MNQ",
        "timeframe": "1m",
        "timestamp_timezone": "UTC",
        "session": {"name": "NY", "timezone": "America/New_York"},
        "as_of": datetime(2026, 5, 1, 13, 32, tzinfo=UTC).isoformat(),
        "data_watermark": datetime(2026, 5, 1, 13, 31, tzinfo=UTC).isoformat(),
        "files": files,
    }
    if dataset_overrides:
        dataset.update(dataset_overrides)
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "source_id": "unit-local-historical",
                "datasets": [dataset],
            }
        ),
        encoding="utf-8",
    )
    return manifest_path
