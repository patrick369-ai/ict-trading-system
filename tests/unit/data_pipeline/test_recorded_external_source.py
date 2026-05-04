"""Unit tests for recorded external market data import boundary."""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import pytest

from ict_trader.data_pipeline import (
    OHLCVQuery,
    RecordedExternalCandleSource,
    RecordedExternalDataError,
    Timeframe,
)

REPLAY_DATA_DIR = Path(__file__).parents[2] / "fixtures" / "replay_data"


def test_recorded_external_json_payload_hydrates_canonical_candle_series(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(
        json.dumps(
            {
                "external_source": "tradingview_recorded_export",
                "source_schema": "tradingview_ohlcv_v1",
                "symbol": "MNQ",
                "interval": "1",
                "timezone": "UTC",
                "bars": [_row(30), _row(31, high="102", close="101.25")],
            }
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "json"}])

    source = RecordedExternalCandleSource(manifest_path)
    loaded = source.load_dataset()
    loaded_again = source.load_dataset()

    assert source.source_id == "unit-recorded-external"
    assert source.dataset_ids == ("unit-valid",)
    assert loaded.dataset_id == "unit-valid"
    assert loaded.external_source == "tradingview_recorded_export"
    assert loaded.source_schema == "tradingview_ohlcv_v1"
    assert loaded.session_name == "NY"
    assert loaded.session_timezone == "America/New_York"
    assert loaded.series.id == loaded_again.series.id
    assert loaded.series.symbol == "MNQ"
    assert loaded.series.timeframe == Timeframe.M1
    assert loaded.series.source_id == "unit-recorded-external:unit-valid"
    assert loaded.series.candles[-1].close == Decimal("101.25")
    assert (
        loaded.series.candles[0].source
        == "recorded_external:tradingview_recorded_export:unit-recorded-external:unit-valid"
    )
    assert loaded.series.candles[0].raw == {
        "manifest_source_id": "unit-recorded-external",
        "dataset_id": "unit-valid",
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "file_path": str(data_path),
        "row_index": 0,
    }

    candles = asyncio.run(
        source.get_historical_ohlcv(OHLCVQuery(symbol="MNQ", timeframe=Timeframe.M1, count=1))
    )
    assert [candle.close for candle in candles] == [Decimal("101.25")]


def test_recorded_external_csv_payload_hydrates_candle_series(tmp_path: Path) -> None:
    data_path = tmp_path / "recorded.csv"
    data_path.write_text(
        "\n".join(
            [
                "Ticker,Interval,Time,Open,High,Low,Close,Volume,Closed,Timezone",
                "MNQ,1,2026-05-01T13:30:00+00:00,100,101,99,100.5,10,true,UTC",
                "MNQ,1,2026-05-01T13:31:00+00:00,100.5,102,100,101.5,11,true,UTC",
            ]
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "csv"}])

    loaded = RecordedExternalCandleSource(manifest_path).load_dataset()

    assert len(loaded.series.candles) == 2
    assert loaded.series.candles[1].volume == Decimal("11")


def test_recorded_vendor_columnar_fixture_hydrates_canonical_candle_series() -> None:
    manifest_path = REPLAY_DATA_DIR / "recorded_vendor_manifest.json"

    loaded = RecordedExternalCandleSource(manifest_path).load_dataset(
        "m1-recorded-vendor-columnar-normalization"
    )

    assert loaded.source_id == "m1-recorded-vendor-normalization-v1"
    assert loaded.dataset_id == "m1-recorded-vendor-columnar-normalization"
    assert loaded.series.symbol == "MNQ"
    assert loaded.series.timeframe == Timeframe.M1
    assert loaded.data_watermark == loaded.series.candles[-1].ts_utc
    assert [candle.close for candle in loaded.series.candles] == [
        Decimal("18402.50"),
        Decimal("18404.25"),
        Decimal("18408.75"),
    ]
    assert all(candle.is_closed for candle in loaded.series.candles)
    assert (
        loaded.series.candles[0].source == "recorded_external:tradingview_recorded_export:"
        "m1-recorded-vendor-normalization-v1:m1-recorded-vendor-columnar-normalization"
    )
    assert loaded.series.candles[0].raw == {
        "manifest_source_id": "m1-recorded-vendor-normalization-v1",
        "dataset_id": "m1-recorded-vendor-columnar-normalization",
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "file_path": str(REPLAY_DATA_DIR / "recorded_vendor_columnar_mnq_1m.json"),
        "row_index": 0,
    }


def test_recorded_external_dataset_maps_to_closed_bar_source_steps(tmp_path: Path) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(
        json.dumps({"bars": [_row(30), _row(31, high="102", close="101.25")]}),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "json"}])

    stream = RecordedExternalCandleSource(manifest_path).load_closed_bar_source_stream()
    steps = list(stream.iter_steps())

    assert stream.source_id == "unit-recorded-external"
    assert stream.dataset_id == "unit-valid"
    assert [step.sequence for step in steps] == [0, 1]
    assert [step.data_watermark for step in steps] == [
        datetime(2026, 5, 1, 13, 30, tzinfo=UTC),
        datetime(2026, 5, 1, 13, 31, tzinfo=UTC),
    ]
    assert [step.as_of for step in steps] == [
        datetime(2026, 5, 1, 13, 31, tzinfo=UTC),
        datetime(2026, 5, 1, 13, 32, tzinfo=UTC),
    ]
    assert all(step.source_id == stream.source_id for step in steps)
    assert all(step.dataset_id == stream.dataset_id for step in steps)
    assert all(step.series_id == stream.series.id for step in steps)


def test_recorded_vendor_data_rows_payload_normalizes_alias_fields(tmp_path: Path) -> None:
    data_path = tmp_path / "vendor_rows.json"
    data_path.write_text(
        json.dumps(
            {
                "external_source": "tradingview_recorded_export",
                "source_schema": "tradingview_ohlcv_v1",
                "metadata": {"symbol": "MNQ", "timeframe": "1min", "timezone": "UTC"},
                "data": [
                    {
                        "datetime": "2026-05-01T13:30:00+00:00",
                        "o": "100",
                        "h": "101",
                        "l": "99",
                        "c": "100.5",
                        "v": "10",
                        "confirmed": True,
                    },
                    {
                        "datetime": "2026-05-01T13:31:00+00:00",
                        "o": "100.5",
                        "h": "102",
                        "l": "100",
                        "c": "101.5",
                        "v": "11",
                        "confirmed": True,
                    },
                ],
            }
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "json"}])

    loaded = RecordedExternalCandleSource(manifest_path).load_dataset()

    assert [candle.close for candle in loaded.series.candles] == [
        Decimal("100.5"),
        Decimal("101.5"),
    ]
    assert loaded.series.candles[1].volume == Decimal("11")


def test_recorded_vendor_columnar_payload_fails_closed_on_column_length_mismatch(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "vendor_columnar.json"
    data_path.write_text(
        json.dumps(
            {
                "external_source": "tradingview_recorded_export",
                "source_schema": "tradingview_ohlcv_v1",
                "metadata": {"symbol": "MNQ", "interval": "1", "timezone": "UTC"},
                "s": "ok",
                "t": [
                    "2026-05-01T13:30:00+00:00",
                    "2026-05-01T13:31:00+00:00",
                ],
                "o": ["100", "100.5"],
                "h": ["101", "102"],
                "l": ["99", "100"],
                "c": ["100.5"],
            }
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name, "format": "json"}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "column" in str(exc.value)


def test_recorded_external_manifest_matrix_requires_dataset_id_and_preserves_isolation(
    tmp_path: Path,
) -> None:
    mnq_path = tmp_path / "mnq_1m.json"
    mnq_path.write_text(
        json.dumps({"bars": [_row(30), _row(31, high="102", close="101.25")]}),
        encoding="utf-8",
    )
    es_path = tmp_path / "es_5m_rollover.json"
    es_path.write_text(
        json.dumps(
            {
                "external_source": "tradingview_recorded_export",
                "source_schema": "tradingview_ohlcv_v1",
                "symbol": "ES",
                "interval": "5",
                "timezone": "UTC",
                "bars": [
                    _row(
                        55,
                        symbol="ES",
                        interval="5",
                        timestamp="2026-05-02T03:55:00+00:00",
                        open="5210.00",
                        high="5213.25",
                        low="5208.50",
                        close="5212.00",
                    ),
                    _row(
                        0,
                        symbol="ES",
                        interval="5",
                        timestamp="2026-05-02T04:00:00+00:00",
                        open="5212.00",
                        high="5215.50",
                        low="5210.75",
                        close="5214.25",
                    ),
                ],
            }
        ),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(
        tmp_path,
        datasets=[
            _manifest_dataset(
                dataset_id="unit-mnq-1m",
                files=[{"path": mnq_path.name, "format": "json"}],
            ),
            _manifest_dataset(
                dataset_id="unit-es-5m-rollover",
                symbol="ES",
                timeframe="5m",
                session={"name": "NY_PM_ROLLOVER", "timezone": "America/New_York"},
                as_of=datetime(2026, 5, 2, 4, 10, tzinfo=UTC),
                data_watermark=datetime(2026, 5, 2, 4, 0, tzinfo=UTC),
                files=[{"path": es_path.name, "format": "json"}],
            ),
        ],
    )

    source = RecordedExternalCandleSource(manifest_path)

    assert source.dataset_ids == ("unit-mnq-1m", "unit-es-5m-rollover")
    with pytest.raises(RecordedExternalDataError) as exc:
        source.load_dataset()
    assert "dataset_id is required" in str(exc.value)

    mnq = source.load_dataset("unit-mnq-1m")
    es = source.load_dataset("unit-es-5m-rollover")

    assert mnq.series.symbol == "MNQ"
    assert mnq.series.timeframe == Timeframe.M1
    assert mnq.series.candles[-1].close == Decimal("101.25")
    assert es.series.symbol == "ES"
    assert es.series.timeframe == Timeframe.M5
    assert es.session_name == "NY_PM_ROLLOVER"
    assert es.series.source_id == "unit-recorded-external:unit-es-5m-rollover"
    assert {candle.symbol for candle in es.series.candles} == {"ES"}
    assert {candle.timeframe for candle in es.series.candles} == {Timeframe.M5}

    candles = asyncio.run(
        source.for_dataset("unit-es-5m-rollover").get_historical_ohlcv(
            OHLCVQuery(symbol="ES", timeframe=Timeframe.M5, count=1)
        )
    )
    assert [candle.close for candle in candles] == [Decimal("5214.25")]

    with pytest.raises(RecordedExternalDataError) as query_exc:
        asyncio.run(
            source.for_dataset("unit-es-5m-rollover").get_historical_ohlcv(
                OHLCVQuery(symbol="MNQ", timeframe=Timeframe.M5, count=1)
            )
        )
    assert "symbol" in str(query_exc.value)


def test_recorded_external_source_fails_closed_on_invalid_external_source(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30)]}), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"external_source": "live_tradingview_feed"},
    )

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path)

    assert str(exc.value).startswith("[data]")
    assert "external_source" in str(exc.value)


def test_recorded_external_source_fails_closed_on_unsupported_manifest_schema(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30)]}), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"source_schema": "vendor_ohlcv_v9"},
    )

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path)

    assert str(exc.value).startswith("[data]")
    assert "source_schema" in str(exc.value)


def test_recorded_external_source_fails_closed_on_missing_candle_field(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    row = _row(30)
    row.pop("Close")
    data_path.write_text(json.dumps({"bars": [row]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "close" in str(exc.value)


def test_recorded_external_source_fails_closed_on_timezone_mismatch(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(
        json.dumps({"timezone": "America/New_York", "bars": [_row(30)]}),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "timezone" in str(exc.value)


def test_recorded_external_source_fails_closed_on_non_utc_timestamp(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(
        json.dumps({"bars": [_row(30, timestamp="2026-05-01T09:30:00-04:00")]}),
        encoding="utf-8",
    )
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "timezone-aware UTC" in str(exc.value)


@pytest.mark.parametrize(
    ("payload_overrides", "message_fragment"),
    [
        ({"symbol": "ES"}, "symbol"),
        ({"interval": "5"}, "timeframe"),
        ({"source_schema": "vendor_ohlcv_v9"}, "source_schema"),
    ],
)
def test_recorded_external_source_fails_closed_on_file_metadata_mismatch(
    tmp_path: Path,
    payload_overrides: dict[str, str],
    message_fragment: str,
) -> None:
    data_path = tmp_path / "recorded.json"
    payload = {
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "symbol": "MNQ",
        "interval": "1",
        "timezone": "UTC",
        "bars": [_row(30)],
    }
    payload.update(payload_overrides)
    data_path.write_text(json.dumps(payload), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert message_fragment in str(exc.value)


@pytest.mark.parametrize(
    ("row_overrides", "message_fragment"),
    [
        ({"symbol": "ES"}, "symbol"),
        ({"interval": "5"}, "timeframe"),
    ],
)
def test_recorded_external_source_fails_closed_on_row_symbol_or_timeframe_mismatch(
    tmp_path: Path,
    row_overrides: dict[str, str],
    message_fragment: str,
) -> None:
    data_path = tmp_path / "recorded.json"
    row = _row(30)
    row.update(row_overrides)
    data_path.write_text(json.dumps({"bars": [row]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert message_fragment in str(exc.value)


def test_recorded_external_source_fails_closed_on_non_monotonic_timestamps(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(31), _row(30)]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError, match=r"^\[data\].*strictly increasing"):
        RecordedExternalCandleSource(manifest_path).load_dataset()


def test_recorded_external_source_fails_closed_on_duplicate_timestamps(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30), _row(30)]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError, match=r"^\[data\].*duplicate"):
        RecordedExternalCandleSource(manifest_path).load_dataset()


def test_recorded_external_source_fails_closed_on_session_gap_mismatch(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30), _row(32)]}), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"data_watermark": datetime(2026, 5, 1, 13, 32, tzinfo=UTC).isoformat()},
    )

    with pytest.raises(RecordedExternalDataError, match=r"^\[data\].*session continuity"):
        RecordedExternalCandleSource(manifest_path).load_dataset()


def test_recorded_external_source_fails_closed_on_open_bar(tmp_path: Path) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30, closed=False)]}), encoding="utf-8")
    manifest_path = _write_manifest(tmp_path, files=[{"path": data_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "closed" in str(exc.value)


def test_recorded_external_source_fails_closed_on_data_watermark_before_latest_candle(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30), _row(31)]}), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"data_watermark": datetime(2026, 5, 1, 13, 30, tzinfo=UTC).isoformat()},
    )

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "data_watermark" in str(exc.value)


def test_recorded_external_source_fails_closed_on_data_watermark_after_as_of(
    tmp_path: Path,
) -> None:
    data_path = tmp_path / "recorded.json"
    data_path.write_text(json.dumps({"bars": [_row(30)]}), encoding="utf-8")
    manifest_path = _write_manifest(
        tmp_path,
        files=[{"path": data_path.name}],
        dataset_overrides={"data_watermark": datetime(2026, 5, 1, 13, 33, tzinfo=UTC).isoformat()},
    )

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path)

    assert str(exc.value).startswith("[data]")
    assert "data_watermark" in str(exc.value)


def test_recorded_external_source_fails_closed_on_manifest_symlink_escape(
    tmp_path: Path,
) -> None:
    outside_dir = tmp_path.parent / f"{tmp_path.name}_outside"
    outside_dir.mkdir(exist_ok=True)
    outside_path = outside_dir / "recorded.json"
    outside_path.write_text(json.dumps({"bars": [_row(30)]}), encoding="utf-8")
    link_path = tmp_path / "escape.json"
    try:
        link_path.symlink_to(outside_path)
    except OSError as os_error:
        pytest.skip(f"symlink guard cannot be exercised on this filesystem: {os_error}")
    manifest_path = _write_manifest(tmp_path, files=[{"path": link_path.name}])

    with pytest.raises(RecordedExternalDataError) as exc:
        RecordedExternalCandleSource(manifest_path).load_dataset()

    assert str(exc.value).startswith("[data]")
    assert "must stay under manifest directory" in str(exc.value)


def _row(
    minute: int,
    *,
    symbol: str = "MNQ",
    interval: str = "1",
    timestamp: str | None = None,
    open: str = "100",
    high: str = "101",
    low: str = "99",
    close: str = "100.5",
    closed: bool = True,
) -> dict[str, str | bool]:
    return {
        "Ticker": symbol,
        "Interval": interval,
        "Time": timestamp or f"2026-05-01T13:{minute:02d}:00+00:00",
        "Open": open,
        "High": high,
        "Low": low,
        "Close": close,
        "Volume": "10",
        "Closed": closed,
        "Timezone": "UTC",
    }


def _write_manifest(
    tmp_path: Path,
    *,
    files: list[dict[str, Any]] | None = None,
    dataset_overrides: dict[str, Any] | None = None,
    datasets: list[dict[str, Any]] | None = None,
) -> Path:
    manifest_datasets = datasets or [
        _manifest_dataset(files=files or [], overrides=dataset_overrides)
    ]
    manifest_path = tmp_path / "manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "source_id": "unit-recorded-external",
                "datasets": manifest_datasets,
            }
        ),
        encoding="utf-8",
    )
    return manifest_path


def _manifest_dataset(
    *,
    dataset_id: str = "unit-valid",
    symbol: str = "MNQ",
    timeframe: str = "1m",
    session: dict[str, str] | None = None,
    as_of: datetime = datetime(2026, 5, 1, 13, 32, tzinfo=UTC),
    data_watermark: datetime = datetime(2026, 5, 1, 13, 31, tzinfo=UTC),
    files: list[dict[str, Any]],
    overrides: dict[str, Any] | None = None,
) -> dict[str, Any]:
    dataset: dict[str, Any] = {
        "dataset_id": "unit-valid",
        "external_source": "tradingview_recorded_export",
        "source_schema": "tradingview_ohlcv_v1",
        "symbol": symbol,
        "timeframe": timeframe,
        "timestamp_timezone": "UTC",
        "session": session or {"name": "NY", "timezone": "America/New_York"},
        "as_of": as_of.isoformat(),
        "data_watermark": data_watermark.isoformat(),
        "files": files,
    }
    dataset["dataset_id"] = dataset_id
    if overrides:
        dataset.update(overrides)
    return dataset
