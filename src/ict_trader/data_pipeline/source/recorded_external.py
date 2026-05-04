"""Recorded external market data source backed by local versioned payloads."""

from __future__ import annotations

import csv
import json
from collections.abc import AsyncIterator, Iterable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal
from uuid import NAMESPACE_URL, uuid5
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from ..models import Candle, CandleSeries, OHLCVQuery, Timeframe
from .base import DataSourceDataError
from .closed_bar import ClosedBarSourceStream

_SOURCE_SCHEMA = "tradingview_ohlcv_v1"
_JSON_ROW_KEYS = ("bars", "candles", "data", "rows")
_COLUMNAR_REQUIRED_KEYS = ("t", "o", "h", "l", "c")
_COLUMNAR_OPTIONAL_KEYS = ("v", "volume", "Volume")
_COLUMNAR_CLOSED_KEYS = ("is_closed", "closed", "Closed", "confirmed", "Confirmed")
_METADATA_OBJECT_KEYS = ("metadata", "meta")


class RecordedExternalDataError(DataSourceDataError):
    """Raised when recorded external market data cannot hydrate into candles."""

    def __init__(self, message: str) -> None:
        if not message.startswith("[data]"):
            message = f"[data] {message}"
        super().__init__(message)


class RecordedExternalDatasetNotFoundError(RecordedExternalDataError):
    """Raised when a requested recorded external dataset is absent."""


@dataclass(frozen=True)
class RecordedExternalCandleDataset:
    """Hydrated recorded external candle dataset for one manifest entry."""

    source_id: str
    source_path: Path
    dataset_id: str
    external_source: str
    source_schema: str
    as_of: datetime
    data_watermark: datetime
    session_name: str
    session_timezone: str
    series: CandleSeries


class RecordedExternalCandleSource:
    """Read-only ``DataSource`` for local recorded external market data payloads."""

    def __init__(self, manifest_path: Path | str, *, dataset_id: str | None = None) -> None:
        self.manifest_path = Path(manifest_path)
        self.dataset_id = dataset_id
        self._manifest = _load_manifest(self.manifest_path)

    @property
    def source_id(self) -> str:
        return self._manifest.source_id

    @property
    def dataset_ids(self) -> tuple[str, ...]:
        return tuple(dataset.dataset_id for dataset in self._manifest.datasets)

    def for_dataset(self, dataset_id: str) -> RecordedExternalCandleSource:
        return RecordedExternalCandleSource(self.manifest_path, dataset_id=dataset_id)

    def load_dataset(self, dataset_id: str | None = None) -> RecordedExternalCandleDataset:
        dataset = self._dataset(dataset_id)
        rows = _load_dataset_rows(self.manifest_path.parent, dataset)
        candles = _rows_to_candles(
            rows,
            source_id=self.source_id,
            dataset_id=dataset.dataset_id,
            external_source=dataset.external_source,
            source_schema=dataset.source_schema,
            symbol=dataset.symbol,
            timeframe=dataset.timeframe,
        )
        _validate_timestamps(dataset, candles)

        series = _build_candle_series(
            source_id=self.source_id,
            dataset_id=dataset.dataset_id,
            external_source=dataset.external_source,
            symbol=dataset.symbol,
            timeframe=dataset.timeframe,
            candles=candles,
        )
        if dataset.data_watermark < series.candles[-1].ts_utc:
            raise RecordedExternalDataError(
                f"dataset {dataset.dataset_id!r} data_watermark cannot be earlier than "
                "latest candle timestamp"
            )
        return RecordedExternalCandleDataset(
            source_id=self.source_id,
            source_path=self.manifest_path,
            dataset_id=dataset.dataset_id,
            external_source=dataset.external_source,
            source_schema=dataset.source_schema,
            as_of=dataset.as_of,
            data_watermark=dataset.data_watermark,
            session_name=dataset.session.name,
            session_timezone=dataset.session.timezone,
            series=series,
        )

    def load_closed_bar_source_stream(
        self,
        dataset_id: str | None = None,
    ) -> ClosedBarSourceStream:
        dataset = self.load_dataset(dataset_id)
        return ClosedBarSourceStream(
            source_id=dataset.source_id,
            source_path=dataset.source_path,
            dataset_id=dataset.dataset_id,
            as_of=dataset.as_of,
            final_data_watermark=dataset.data_watermark,
            series=dataset.series,
        )

    async def get_historical_ohlcv(self, query: OHLCVQuery) -> list[Candle]:
        loaded = self.load_dataset()
        series = loaded.series
        if query.symbol != series.symbol:
            raise RecordedExternalDataError(
                f"dataset {loaded.dataset_id!r} symbol {series.symbol!r} does not match "
                f"query symbol {query.symbol!r}"
            )
        if query.timeframe != series.timeframe:
            raise RecordedExternalDataError(
                f"dataset {loaded.dataset_id!r} timeframe {series.timeframe.value!r} does "
                f"not match query timeframe {query.timeframe.value!r}"
            )
        candles = list(series.candles)
        if query.end_utc is not None:
            candles = [candle for candle in candles if candle.ts_utc <= query.end_utc]
        if query.count < len(candles):
            candles = candles[-query.count :]
        return candles

    def subscribe_realtime(self, symbol: str, timeframe: Timeframe) -> AsyncIterator[Candle]:
        raise RecordedExternalDataError("recorded external candle source is historical-only")

    def _dataset(self, dataset_id: str | None) -> _RecordedExternalDatasetManifest:
        requested = dataset_id or self.dataset_id
        if requested is None:
            if len(self._manifest.datasets) != 1:
                raise RecordedExternalDatasetNotFoundError(
                    "dataset_id is required when recorded external manifest contains "
                    "multiple datasets"
                )
            return self._manifest.datasets[0]

        for dataset in self._manifest.datasets:
            if dataset.dataset_id == requested:
                return dataset
        raise RecordedExternalDatasetNotFoundError(
            f"dataset {requested!r} not found in {self.manifest_path}"
        )


class _RecordedExternalSessionMetadata(BaseModel):
    model_config = ConfigDict(frozen=True)

    name: str
    timezone: str

    @field_validator("name")
    @classmethod
    def _require_name(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("session name is required")
        return value

    @field_validator("timezone")
    @classmethod
    def _validate_timezone(cls, value: str) -> str:
        try:
            _ = ZoneInfo(value)
        except ZoneInfoNotFoundError as exc:
            raise ValueError(f"unknown session timezone {value!r}") from exc
        return value


class _RecordedExternalDataFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    format: Literal["json", "csv"] | None = None
    source_schema: Literal["tradingview_ohlcv_v1"] | None = None

    @field_validator("path")
    @classmethod
    def _require_path(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("recorded external data file path is required")
        return value


class _RecordedExternalDatasetManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset_id: str
    external_source: Literal["tradingview_recorded_export"]
    source_schema: Literal["tradingview_ohlcv_v1"]
    symbol: str
    timeframe: Timeframe
    timestamp_timezone: str = "UTC"
    session: _RecordedExternalSessionMetadata
    as_of: datetime
    data_watermark: datetime
    files: tuple[_RecordedExternalDataFile, ...] = Field(min_length=1)

    @field_validator("dataset_id", "symbol")
    @classmethod
    def _require_non_empty(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("value is required")
        return value

    @field_validator("timestamp_timezone")
    @classmethod
    def _require_utc_timezone(cls, value: str) -> str:
        if value != "UTC":
            raise ValueError("timestamp_timezone must be UTC")
        return value

    @field_validator("as_of", "data_watermark")
    @classmethod
    def _require_utc_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("dataset datetimes must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def _validate_watermark(self) -> _RecordedExternalDatasetManifest:
        if self.data_watermark > self.as_of:
            raise ValueError("data_watermark cannot be later than as_of")
        return self


class _RecordedExternalManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int
    source_id: str
    datasets: tuple[_RecordedExternalDatasetManifest, ...] = Field(min_length=1)

    @field_validator("source_id")
    @classmethod
    def _require_source_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_id is required")
        return value

    @model_validator(mode="after")
    def _validate_manifest(self) -> _RecordedExternalManifest:
        if self.version != 1:
            raise ValueError(f"unsupported recorded external manifest version {self.version}")
        dataset_ids = [dataset.dataset_id for dataset in self.datasets]
        duplicates = sorted(
            dataset_id for dataset_id in set(dataset_ids) if dataset_ids.count(dataset_id) > 1
        )
        if duplicates:
            raise ValueError(f"duplicate recorded external dataset ids: {duplicates}")
        return self


class _RecordedExternalBarRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str | None = None
    timeframe: Timeframe | None = None
    source_timezone: str | None = None
    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal(0)
    is_closed: bool = True

    @field_validator("source_timezone")
    @classmethod
    def _require_utc_source_timezone(cls, value: str | None) -> str | None:
        if value is not None and value != "UTC":
            raise ValueError("source timezone must match UTC")
        return value

    @field_validator("ts_utc")
    @classmethod
    def _require_utc_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("recorded external bar timestamp must be timezone-aware UTC")
        return value

    @field_validator("is_closed")
    @classmethod
    def _require_closed_bar(cls, value: bool) -> bool:
        if value is not True:
            raise ValueError("recorded external bars must be closed")
        return value

    @model_validator(mode="after")
    def _validate_ohlc(self) -> _RecordedExternalBarRow:
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("recorded external bar high must be >= open/low/close")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("recorded external bar low must be <= open/high/close")
        if self.volume < Decimal(0):
            raise ValueError("recorded external bar volume must be non-negative")
        return self


@dataclass(frozen=True)
class _LoadedRecordedExternalRow:
    file_path: Path
    row_index: int
    row: _RecordedExternalBarRow


def _load_manifest(path: Path) -> _RecordedExternalManifest:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RecordedExternalDataError(
            f"cannot read recorded external manifest {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise RecordedExternalDataError(
            f"invalid recorded external manifest JSON in {path}: {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise RecordedExternalDataError(
            f"recorded external manifest {path} must contain a JSON object"
        )

    try:
        return _RecordedExternalManifest.model_validate(payload)
    except ValidationError as exc:
        raise RecordedExternalDataError(
            f"invalid recorded external manifest {path}: {exc}"
        ) from exc


def _load_dataset_rows(
    manifest_dir: Path, dataset: _RecordedExternalDatasetManifest
) -> tuple[_LoadedRecordedExternalRow, ...]:
    rows: list[_LoadedRecordedExternalRow] = []
    for file_entry in dataset.files:
        file_path = _resolve_data_file_path(manifest_dir, file_entry.path)
        file_format = file_entry.format or _infer_format(file_path)
        source_schema = file_entry.source_schema or dataset.source_schema
        if source_schema != dataset.source_schema:
            raise RecordedExternalDataError(
                f"data file {file_path} source_schema {source_schema!r} does not match "
                f"dataset source_schema {dataset.source_schema!r}"
            )
        if file_format == "json":
            rows.extend(_load_json_rows(file_path, dataset))
        elif file_format == "csv":
            rows.extend(_load_csv_rows(file_path, source_schema))
        else:
            raise RecordedExternalDataError(
                f"unsupported recorded external data file format {file_format!r}"
            )
    return tuple(rows)


def _resolve_data_file_path(manifest_dir: Path, file_path: str) -> Path:
    path = Path(file_path)
    if path.is_absolute() or ".." in path.parts:
        raise RecordedExternalDataError(
            f"recorded external data file path {file_path!r} must stay under manifest directory"
        )
    manifest_root = manifest_dir.resolve()
    resolved_path = (manifest_dir / path).resolve()
    try:
        resolved_path.relative_to(manifest_root)
    except ValueError as exc:
        raise RecordedExternalDataError(
            f"recorded external data file path {file_path!r} must stay under manifest directory"
        ) from exc
    return resolved_path


def _infer_format(path: Path) -> Literal["json", "csv"]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    raise RecordedExternalDataError(f"cannot infer recorded external data file format from {path}")


def _load_json_rows(
    path: Path, dataset: _RecordedExternalDatasetManifest
) -> list[_LoadedRecordedExternalRow]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise RecordedExternalDataError(
            f"cannot read recorded external data file {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise RecordedExternalDataError(
            f"invalid recorded external data JSON in {path}: {exc}"
        ) from exc

    if isinstance(payload, dict):
        _validate_file_metadata(path, payload, dataset)
        raw_rows = _extract_json_rows(path, payload)
    else:
        raw_rows = payload

    if not isinstance(raw_rows, list):
        raise RecordedExternalDataError(
            f"recorded external JSON file {path} must contain a bars array"
        )
    return _validate_rows(path, raw_rows, dataset.source_schema)


def _load_csv_rows(path: Path, source_schema: str) -> list[_LoadedRecordedExternalRow]:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise RecordedExternalDataError(
            f"cannot read recorded external data file {path}: {exc}"
        ) from exc

    reader = csv.DictReader(raw_text.splitlines())
    if reader.fieldnames is None:
        raise RecordedExternalDataError(f"recorded external CSV file {path} is missing a header")
    return _validate_rows(path, list(reader), source_schema)


def _validate_file_metadata(
    path: Path,
    payload: dict[str, Any],
    dataset: _RecordedExternalDatasetManifest,
) -> None:
    external_source = _metadata_value(payload, ("external_source", "source"))
    if external_source is not None and external_source != dataset.external_source:
        raise RecordedExternalDataError(
            f"data file {path} external_source {external_source!r} does not match dataset "
            f"external_source {dataset.external_source!r}"
        )
    source_schema = _metadata_value(payload, ("source_schema", "schema"))
    if source_schema is not None and source_schema != dataset.source_schema:
        raise RecordedExternalDataError(
            f"data file {path} source_schema {source_schema!r} does not match dataset "
            f"source_schema {dataset.source_schema!r}"
        )
    symbol = _metadata_value(payload, ("symbol", "ticker", "Ticker"))
    if symbol is not None and symbol != dataset.symbol:
        raise RecordedExternalDataError(
            f"data file {path} symbol {symbol!r} does not match dataset symbol "
            f"{dataset.symbol!r}"
        )
    timeframe = _normalize_timeframe_value(
        _metadata_value(payload, ("timeframe", "interval", "resolution"))
    )
    if timeframe is not None and timeframe != dataset.timeframe.value:
        raise RecordedExternalDataError(
            f"data file {path} timeframe {timeframe!r} does not match dataset timeframe "
            f"{dataset.timeframe.value!r}"
        )
    timezone = _metadata_value(payload, ("timezone", "timestamp_timezone"))
    if timezone is not None and timezone != dataset.timestamp_timezone:
        raise RecordedExternalDataError(
            f"data file {path} timezone {timezone!r} does not match dataset "
            f"timestamp_timezone {dataset.timestamp_timezone!r}"
        )


def _metadata_value(payload: dict[str, Any], keys: tuple[str, ...]) -> Any | None:
    for key in keys:
        value = payload.get(key)
        if value is not None and not isinstance(value, dict | list):
            return value
    for metadata_key in _METADATA_OBJECT_KEYS:
        metadata = payload.get(metadata_key)
        if not isinstance(metadata, dict):
            continue
        for key in keys:
            value = metadata.get(key)
            if value is not None and not isinstance(value, dict | list):
                return value
    return None


def _extract_json_rows(path: Path, payload: dict[str, Any]) -> Any:
    for row_key in _JSON_ROW_KEYS:
        raw_rows = payload.get(row_key)
        if raw_rows is not None:
            return raw_rows
    return _columnar_rows_from_payload(path, payload)


def _columnar_rows_from_payload(path: Path, payload: dict[str, Any]) -> list[dict[str, Any]] | None:
    if not all(key in payload for key in _COLUMNAR_REQUIRED_KEYS):
        return None

    status = payload.get("s")
    if status is not None and str(status).lower() != "ok":
        raise RecordedExternalDataError(
            f"recorded external columnar JSON file {path} has non-ok vendor status {status!r}"
        )

    columns = {
        key: _require_columnar_list(path, key, payload[key]) for key in _COLUMNAR_REQUIRED_KEYS
    }
    row_count = len(columns["t"])
    if row_count == 0:
        raise RecordedExternalDataError(f"recorded external columnar JSON file {path} has no bars")
    for key, values in columns.items():
        if len(values) != row_count:
            raise RecordedExternalDataError(
                f"recorded external columnar JSON file {path} column {key!r} length "
                "does not match timestamp column length"
            )

    volume_values = _first_columnar_values(path, payload, _COLUMNAR_OPTIONAL_KEYS, row_count)
    closed_values = _first_columnar_values(path, payload, _COLUMNAR_CLOSED_KEYS, row_count)
    rows: list[dict[str, Any]] = []
    for index in range(row_count):
        row: dict[str, Any] = {
            "time": columns["t"][index],
            "open": columns["o"][index],
            "high": columns["h"][index],
            "low": columns["l"][index],
            "close": columns["c"][index],
        }
        if volume_values is not None:
            row["volume"] = volume_values[index]
        if closed_values is not None:
            row["is_closed"] = closed_values[index]
        rows.append(row)
    return rows


def _first_columnar_values(
    path: Path,
    payload: dict[str, Any],
    keys: tuple[str, ...],
    expected_count: int,
) -> list[Any] | None:
    for key in keys:
        if key not in payload:
            continue
        values = _require_columnar_list(path, key, payload[key])
        if len(values) != expected_count:
            raise RecordedExternalDataError(
                f"recorded external columnar JSON file {path} column {key!r} length "
                "does not match timestamp column length"
            )
        return values
    return None


def _require_columnar_list(path: Path, key: str, value: Any) -> list[Any]:
    if not isinstance(value, list):
        raise RecordedExternalDataError(
            f"recorded external columnar JSON file {path} column {key!r} must be an array"
        )
    return value


def _validate_rows(
    path: Path, raw_rows: Iterable[Any], source_schema: str
) -> list[_LoadedRecordedExternalRow]:
    rows: list[_LoadedRecordedExternalRow] = []
    for index, raw_row in enumerate(raw_rows):
        if not isinstance(raw_row, dict):
            raise RecordedExternalDataError(
                f"recorded external data row {index} in {path} must be an object"
            )
        try:
            row = _coerce_recorded_bar(raw_row, source_schema)
        except ValidationError as exc:
            raise RecordedExternalDataError(
                f"invalid recorded external data row {index} in {path}: {exc}"
            ) from exc
        rows.append(_LoadedRecordedExternalRow(file_path=path, row_index=index, row=row))
    if not rows:
        raise RecordedExternalDataError(f"recorded external data file {path} has no bars")
    return rows


def _coerce_recorded_bar(raw_row: dict[str, Any], source_schema: str) -> _RecordedExternalBarRow:
    if source_schema != _SOURCE_SCHEMA:
        raise RecordedExternalDataError(
            f"unsupported recorded external source_schema {source_schema!r}"
        )

    values: dict[str, Any] = {}
    _put_if_present(values, "symbol", raw_row, ("symbol", "ticker", "Symbol", "Ticker"))
    _put_if_present(
        values,
        "timeframe",
        raw_row,
        ("timeframe", "interval", "resolution", "Timeframe", "Interval", "Resolution"),
        transform=_normalize_timeframe_value,
    )
    _put_if_present(
        values,
        "source_timezone",
        raw_row,
        ("timezone", "timestamp_timezone", "Timezone", "TimestampTimezone", "tz", "Tz"),
    )
    _put_if_present(
        values,
        "ts_utc",
        raw_row,
        ("ts_utc", "timestamp", "time", "Time", "datetime", "Datetime", "DateTime", "t"),
        transform=_coerce_timestamp_value,
    )
    _put_if_present(values, "open", raw_row, ("open", "Open", "o", "O"))
    _put_if_present(values, "high", raw_row, ("high", "High", "h", "H"))
    _put_if_present(values, "low", raw_row, ("low", "Low", "l", "L"))
    _put_if_present(values, "close", raw_row, ("close", "Close", "c", "C"))
    _put_if_present(values, "volume", raw_row, ("volume", "Volume", "v", "V"))
    _put_if_present(
        values,
        "is_closed",
        raw_row,
        (
            "is_closed",
            "closed",
            "Closed",
            "confirmed",
            "Confirmed",
            "is_final",
            "IsFinal",
            "final",
            "Final",
        ),
    )
    return _RecordedExternalBarRow.model_validate(values)


def _put_if_present(
    values: dict[str, Any],
    target_key: str,
    raw_row: dict[str, Any],
    source_keys: tuple[str, ...],
    *,
    transform: Any | None = None,
) -> None:
    for source_key in source_keys:
        if source_key in raw_row and raw_row[source_key] not in (None, ""):
            value = raw_row[source_key]
            values[target_key] = transform(value) if transform is not None else value
            return


def _normalize_timeframe_value(value: Any) -> str | None:
    if value is None:
        return None
    if isinstance(value, Timeframe):
        return value.value
    text = str(value).strip()
    if not text:
        return None
    normalized = text.lower()
    return {
        "1": Timeframe.M1.value,
        "1m": Timeframe.M1.value,
        "1min": Timeframe.M1.value,
        "1 minute": Timeframe.M1.value,
        "5": Timeframe.M5.value,
        "5m": Timeframe.M5.value,
        "5min": Timeframe.M5.value,
        "5 minutes": Timeframe.M5.value,
        "15": Timeframe.M15.value,
        "15m": Timeframe.M15.value,
        "15min": Timeframe.M15.value,
        "15 minutes": Timeframe.M15.value,
        "60": Timeframe.H1.value,
        "1h": Timeframe.H1.value,
        "1 hour": Timeframe.H1.value,
        "240": Timeframe.H4.value,
        "4h": Timeframe.H4.value,
        "4 hours": Timeframe.H4.value,
        "d": Timeframe.D1.value,
        "1d": Timeframe.D1.value,
        "1 day": Timeframe.D1.value,
    }.get(normalized, text)


def _coerce_timestamp_value(value: Any) -> Any:
    if isinstance(value, datetime):
        return value
    if isinstance(value, int | float | Decimal) and not isinstance(value, bool):
        timestamp = Decimal(str(value))
        if abs(timestamp) >= Decimal("1000000000000000"):
            timestamp = timestamp / Decimal("1000000000")
        elif abs(timestamp) >= Decimal("1000000000000"):
            timestamp = timestamp / Decimal("1000")
        return datetime.fromtimestamp(float(timestamp), tz=UTC)
    return value


def _rows_to_candles(
    rows: tuple[_LoadedRecordedExternalRow, ...],
    *,
    source_id: str,
    dataset_id: str,
    external_source: str,
    source_schema: str,
    symbol: str,
    timeframe: Timeframe,
) -> tuple[Candle, ...]:
    candles: list[Candle] = []
    for loaded in rows:
        row = loaded.row
        if row.symbol is not None and row.symbol != symbol:
            raise RecordedExternalDataError(
                f"row {loaded.row_index} in {loaded.file_path} symbol {row.symbol!r} does "
                f"not match dataset symbol {symbol!r}"
            )
        if row.timeframe is not None and row.timeframe != timeframe:
            raise RecordedExternalDataError(
                f"row {loaded.row_index} in {loaded.file_path} timeframe "
                f"{row.timeframe.value!r} does not match dataset timeframe {timeframe.value!r}"
            )
        candles.append(
            Candle(
                symbol=symbol,
                timeframe=timeframe,
                ts_utc=row.ts_utc,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
                source=f"recorded_external:{external_source}:{source_id}:{dataset_id}",
                is_closed=row.is_closed,
                raw={
                    "manifest_source_id": source_id,
                    "dataset_id": dataset_id,
                    "external_source": external_source,
                    "source_schema": source_schema,
                    "file_path": str(loaded.file_path),
                    "row_index": loaded.row_index,
                },
            )
        )
    return tuple(candles)


def _validate_timestamps(
    dataset: _RecordedExternalDatasetManifest,
    candles: tuple[Candle, ...],
) -> None:
    expected_step = timedelta(seconds=dataset.timeframe.seconds())
    previous_ts: datetime | None = None
    seen_ts: set[datetime] = set()
    for candle in candles:
        if candle.ts_utc in seen_ts:
            raise RecordedExternalDataError(
                f"dataset {dataset.dataset_id!r} has duplicate candle timestamp "
                f"{candle.ts_utc.isoformat()}"
            )
        if previous_ts is not None and candle.ts_utc <= previous_ts:
            raise RecordedExternalDataError(
                f"dataset {dataset.dataset_id!r} bars must be strictly increasing by ts_utc"
            )
        if previous_ts is not None and candle.ts_utc - previous_ts != expected_step:
            raise RecordedExternalDataError(
                f"dataset {dataset.dataset_id!r} session continuity gap mismatch between "
                f"{previous_ts.isoformat()} and {candle.ts_utc.isoformat()}; expected "
                f"{dataset.timeframe.value} candle step"
            )
        seen_ts.add(candle.ts_utc)
        previous_ts = candle.ts_utc


def _build_candle_series(
    *,
    source_id: str,
    dataset_id: str,
    external_source: str,
    symbol: str,
    timeframe: Timeframe,
    candles: tuple[Candle, ...],
) -> CandleSeries:
    series_id = uuid5(
        NAMESPACE_URL, ":".join([source_id, external_source, dataset_id, symbol, timeframe.value])
    )
    try:
        return CandleSeries(
            id=series_id,
            source_id=f"{source_id}:{dataset_id}",
            symbol=symbol,
            timeframe=timeframe,
            candles=candles,
        )
    except ValueError as exc:
        raise RecordedExternalDataError(
            f"dataset {dataset_id!r} cannot hydrate CandleSeries: {exc}"
        ) from exc


__all__ = [
    "RecordedExternalCandleDataset",
    "RecordedExternalCandleSource",
    "RecordedExternalDataError",
    "RecordedExternalDatasetNotFoundError",
]
