"""Local historical candle source backed by versioned JSON / CSV manifests."""

from __future__ import annotations

import csv
import json
from collections.abc import AsyncIterator, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any, Literal, TypeAlias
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
from .closed_bar import (
    ClosedBarFailurePolicy,
    ClosedBarSourceError,
    ClosedBarSourceStep,
    ClosedBarSourceStream,
    closed_bar_as_of,
)


class LocalHistoricalDataError(DataSourceDataError):
    """Raised when local historical market data cannot hydrate into candles."""

    def __init__(self, message: str) -> None:
        if not message.startswith("[data]"):
            message = f"[data] {message}"
        super().__init__(message)


class LocalHistoricalDatasetNotFoundError(LocalHistoricalDataError):
    """Raised when a requested local historical dataset is absent."""


@dataclass(frozen=True)
class LocalHistoricalCandleDataset:
    """Hydrated local historical candle dataset for one manifest entry."""

    source_id: str
    source_path: Path
    dataset_id: str
    as_of: datetime
    data_watermark: datetime
    session_name: str
    session_timezone: str
    series: CandleSeries


LocalHistoricalClosedBarPolicy: TypeAlias = Literal["fail", "skip"]


@dataclass(frozen=True)
class LocalHistoricalReplayBar(ClosedBarSourceStep):
    """One deterministic local historical replay step.

    ``data_watermark`` advances with the emitted candle, not the full dataset,
    so bar-driven replay consumers cannot observe future bars through metadata.
    """


@dataclass(frozen=True)
class LocalHistoricalBarStream:
    """Closed-bar-only deterministic stream over a local historical ``CandleSeries``."""

    source_id: str
    source_path: Path | None
    dataset_id: str
    as_of: datetime
    final_data_watermark: datetime
    series: CandleSeries
    closed_bar_policy: LocalHistoricalClosedBarPolicy = "fail"

    def __post_init__(self) -> None:
        if self.closed_bar_policy not in ("fail", "skip"):
            raise LocalHistoricalDataError(
                f"unsupported local historical closed_bar_policy {self.closed_bar_policy!r}"
            )
        if not self.source_id.strip():
            raise LocalHistoricalDataError("local historical bar stream source_id is required")
        if not self.dataset_id.strip():
            raise LocalHistoricalDataError("local historical bar stream dataset_id is required")
        _require_utc_stream_datetime(self.as_of, "as_of")
        _require_utc_stream_datetime(self.final_data_watermark, "final_data_watermark")
        if self.final_data_watermark > self.as_of:
            raise LocalHistoricalDataError(
                "local historical bar stream final_data_watermark cannot be later than as_of"
            )
        if self.final_data_watermark < self.series.candles[-1].ts_utc:
            raise LocalHistoricalDataError(
                "local historical bar stream final_data_watermark cannot be earlier than "
                "latest candle timestamp"
            )

    @classmethod
    def from_dataset(
        cls,
        dataset: LocalHistoricalCandleDataset,
        *,
        closed_bar_policy: LocalHistoricalClosedBarPolicy = "fail",
    ) -> LocalHistoricalBarStream:
        return cls(
            source_id=dataset.source_id,
            source_path=dataset.source_path,
            dataset_id=dataset.dataset_id,
            as_of=dataset.as_of,
            final_data_watermark=dataset.data_watermark,
            series=dataset.series,
            closed_bar_policy=closed_bar_policy,
        )

    @classmethod
    def from_series(
        cls,
        series: CandleSeries,
        *,
        source_id: str | None = None,
        dataset_id: str | None = None,
        as_of: datetime | None = None,
        final_data_watermark: datetime | None = None,
        source_path: Path | None = None,
        closed_bar_policy: LocalHistoricalClosedBarPolicy = "fail",
    ) -> LocalHistoricalBarStream:
        watermark = final_data_watermark or series.candles[-1].ts_utc
        return cls(
            source_id=source_id or series.source_id,
            source_path=source_path,
            dataset_id=dataset_id or series.source_id,
            as_of=as_of or closed_bar_as_of(series.candles[-1]),
            final_data_watermark=watermark,
            series=series,
            closed_bar_policy=closed_bar_policy,
        )

    def __iter__(self) -> Iterator[LocalHistoricalReplayBar]:
        return self.iter_bars()

    def iter_bars(self) -> Iterator[LocalHistoricalReplayBar]:
        previous_ts: datetime | None = None
        seen_ts: set[datetime] = set()
        sequence = 0
        for candle in self.series.candles:
            _validate_stream_candle(self, candle, previous_ts, seen_ts)
            previous_ts = candle.ts_utc
            seen_ts.add(candle.ts_utc)

            if not candle.is_closed:
                if self.closed_bar_policy == "skip":
                    continue
                raise LocalHistoricalDataError(
                    "local historical bar stream encountered open candle at "
                    f"{candle.ts_utc.isoformat()} for dataset {self.dataset_id!r}"
                )

            yield LocalHistoricalReplayBar(
                sequence=sequence,
                candle=candle,
                source_id=self.source_id,
                source_path=self.source_path,
                dataset_id=self.dataset_id,
                series_id=self.series.id,
                series_source_id=self.series.source_id,
                data_watermark=candle.ts_utc,
                as_of=closed_bar_as_of(candle),
            )
            sequence += 1

    def iter_candles(self) -> Iterator[Candle]:
        for bar in self.iter_bars():
            yield bar.candle

    def as_closed_bar_source_stream(self) -> ClosedBarSourceStream:
        return ClosedBarSourceStream(
            source_id=self.source_id,
            source_path=self.source_path,
            dataset_id=self.dataset_id,
            as_of=self.as_of,
            final_data_watermark=self.final_data_watermark,
            series=self.series,
        )

    def iter_closed_bar_steps(
        self,
        *,
        duplicate_policy: ClosedBarFailurePolicy = "fail",
    ) -> Iterator[ClosedBarSourceStep]:
        try:
            yield from self.as_closed_bar_source_stream().iter_steps(
                open_bar_policy=self.closed_bar_policy,
                duplicate_policy=duplicate_policy,
            )
        except ClosedBarSourceError as exc:
            raise LocalHistoricalDataError(str(exc)) from exc


class LocalHistoricalCandleSource:
    """Read-only ``DataSource`` for versioned local historical candle manifests."""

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

    def for_dataset(self, dataset_id: str) -> LocalHistoricalCandleSource:
        return LocalHistoricalCandleSource(self.manifest_path, dataset_id=dataset_id)

    def load_dataset(self, dataset_id: str | None = None) -> LocalHistoricalCandleDataset:
        dataset = self._dataset(dataset_id)
        rows = _load_dataset_rows(self.manifest_path.parent, dataset)
        candles = _rows_to_candles(
            rows,
            source_id=self.source_id,
            dataset_id=dataset.dataset_id,
            symbol=dataset.symbol,
            timeframe=dataset.timeframe,
        )
        _validate_timestamps(dataset, candles)

        series = _build_candle_series(
            source_id=self.source_id,
            dataset_id=dataset.dataset_id,
            symbol=dataset.symbol,
            timeframe=dataset.timeframe,
            candles=candles,
        )
        if dataset.data_watermark < series.candles[-1].ts_utc:
            raise LocalHistoricalDataError(
                f"dataset {dataset.dataset_id!r} data_watermark cannot be earlier than "
                "latest candle timestamp"
            )
        return LocalHistoricalCandleDataset(
            source_id=self.source_id,
            source_path=self.manifest_path,
            dataset_id=dataset.dataset_id,
            as_of=dataset.as_of,
            data_watermark=dataset.data_watermark,
            session_name=dataset.session.name,
            session_timezone=dataset.session.timezone,
            series=series,
        )

    def load_bar_stream(
        self,
        dataset_id: str | None = None,
        *,
        closed_bar_policy: LocalHistoricalClosedBarPolicy = "fail",
    ) -> LocalHistoricalBarStream:
        return LocalHistoricalBarStream.from_dataset(
            self.load_dataset(dataset_id),
            closed_bar_policy=closed_bar_policy,
        )

    def load_closed_bar_source_stream(
        self,
        dataset_id: str | None = None,
    ) -> ClosedBarSourceStream:
        return self.load_bar_stream(dataset_id).as_closed_bar_source_stream()

    async def get_historical_ohlcv(self, query: OHLCVQuery) -> list[Candle]:
        loaded = self.load_dataset()
        series = loaded.series
        if query.symbol != series.symbol:
            raise LocalHistoricalDataError(
                f"dataset {loaded.dataset_id!r} symbol {series.symbol!r} does not match "
                f"query symbol {query.symbol!r}"
            )
        if query.timeframe != series.timeframe:
            raise LocalHistoricalDataError(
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
        raise LocalHistoricalDataError("local historical candle source is historical-only")

    def _dataset(self, dataset_id: str | None) -> _HistoricalDatasetManifest:
        requested = dataset_id or self.dataset_id
        if requested is None:
            if len(self._manifest.datasets) != 1:
                raise LocalHistoricalDatasetNotFoundError(
                    "dataset_id is required when local historical manifest contains "
                    "multiple datasets"
                )
            return self._manifest.datasets[0]

        for dataset in self._manifest.datasets:
            if dataset.dataset_id == requested:
                return dataset
        raise LocalHistoricalDatasetNotFoundError(
            f"dataset {requested!r} not found in {self.manifest_path}"
        )


class _HistoricalSessionMetadata(BaseModel):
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


class _HistoricalDataFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    path: str
    format: Literal["json", "csv"] | None = None

    @field_validator("path")
    @classmethod
    def _require_path(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("data file path is required")
        return value


class _HistoricalDatasetManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    dataset_id: str
    symbol: str
    timeframe: Timeframe
    timestamp_timezone: str = "UTC"
    session: _HistoricalSessionMetadata
    as_of: datetime
    data_watermark: datetime
    files: tuple[_HistoricalDataFile, ...] = Field(min_length=1)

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
    def _validate_watermark(self) -> _HistoricalDatasetManifest:
        if self.data_watermark > self.as_of:
            raise ValueError("data_watermark cannot be later than as_of")
        return self


class _HistoricalManifest(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int
    source_id: str
    datasets: tuple[_HistoricalDatasetManifest, ...] = Field(min_length=1)

    @field_validator("source_id")
    @classmethod
    def _require_source_id(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("source_id is required")
        return value

    @model_validator(mode="after")
    def _validate_manifest(self) -> _HistoricalManifest:
        if self.version != 1:
            raise ValueError(f"unsupported local historical manifest version {self.version}")
        dataset_ids = [dataset.dataset_id for dataset in self.datasets]
        duplicates = sorted(
            dataset_id for dataset_id in set(dataset_ids) if dataset_ids.count(dataset_id) > 1
        )
        if duplicates:
            raise ValueError(f"duplicate local historical dataset ids: {duplicates}")
        return self


class _HistoricalCandleRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    symbol: str | None = None
    timeframe: Timeframe | None = None
    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal(0)
    is_closed: bool = True

    @field_validator("ts_utc")
    @classmethod
    def _require_utc_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("candle timestamp must be timezone-aware UTC")
        return value

    @model_validator(mode="after")
    def _validate_ohlc(self) -> _HistoricalCandleRow:
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("candle high must be >= open/low/close")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("candle low must be <= open/high/close")
        if self.volume < Decimal(0):
            raise ValueError("candle volume must be non-negative")
        return self


@dataclass(frozen=True)
class _LoadedHistoricalRow:
    file_path: Path
    row_index: int
    row: _HistoricalCandleRow


def _load_manifest(path: Path) -> _HistoricalManifest:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise LocalHistoricalDataError(
            f"cannot read local historical manifest {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise LocalHistoricalDataError(
            f"invalid local historical manifest JSON in {path}: {exc}"
        ) from exc

    if not isinstance(payload, dict):
        raise LocalHistoricalDataError(
            f"local historical manifest {path} must contain a JSON object"
        )

    try:
        return _HistoricalManifest.model_validate(payload)
    except ValidationError as exc:
        raise LocalHistoricalDataError(f"invalid local historical manifest {path}: {exc}") from exc


def _load_dataset_rows(
    manifest_dir: Path, dataset: _HistoricalDatasetManifest
) -> tuple[_LoadedHistoricalRow, ...]:
    rows: list[_LoadedHistoricalRow] = []
    for file_entry in dataset.files:
        file_path = _resolve_data_file_path(manifest_dir, file_entry.path)
        file_format = file_entry.format or _infer_format(file_path)
        if file_format == "json":
            rows.extend(_load_json_rows(file_path, dataset))
        elif file_format == "csv":
            rows.extend(_load_csv_rows(file_path))
        else:
            raise LocalHistoricalDataError(
                f"unsupported local historical data file format {file_format!r}"
            )
    return tuple(rows)


def _resolve_data_file_path(manifest_dir: Path, file_path: str) -> Path:
    path = Path(file_path)
    if path.is_absolute() or ".." in path.parts:
        raise LocalHistoricalDataError(
            f"local historical data file path {file_path!r} must stay under manifest directory"
        )
    return manifest_dir / path


def _infer_format(path: Path) -> Literal["json", "csv"]:
    suffix = path.suffix.lower()
    if suffix == ".json":
        return "json"
    if suffix == ".csv":
        return "csv"
    raise LocalHistoricalDataError(f"cannot infer data file format from {path}")


def _load_json_rows(path: Path, dataset: _HistoricalDatasetManifest) -> list[_LoadedHistoricalRow]:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise LocalHistoricalDataError(
            f"cannot read local historical data file {path}: {exc}"
        ) from exc
    except json.JSONDecodeError as exc:
        raise LocalHistoricalDataError(
            f"invalid local historical data JSON in {path}: {exc}"
        ) from exc

    if isinstance(payload, dict):
        _validate_file_metadata(path, payload, dataset)
        raw_rows = payload.get("candles")
    else:
        raw_rows = payload

    if not isinstance(raw_rows, list):
        raise LocalHistoricalDataError(
            f"local historical JSON file {path} must contain a candles array"
        )
    return _validate_rows(path, raw_rows)


def _load_csv_rows(path: Path) -> list[_LoadedHistoricalRow]:
    try:
        raw_text = path.read_text(encoding="utf-8")
    except OSError as exc:
        raise LocalHistoricalDataError(
            f"cannot read local historical data file {path}: {exc}"
        ) from exc

    reader = csv.DictReader(raw_text.splitlines())
    if reader.fieldnames is None:
        raise LocalHistoricalDataError(f"local historical CSV file {path} is missing a header")
    return _validate_rows(path, list(reader))


def _validate_file_metadata(
    path: Path,
    payload: dict[str, Any],
    dataset: _HistoricalDatasetManifest,
) -> None:
    symbol = payload.get("symbol")
    if symbol is not None and symbol != dataset.symbol:
        raise LocalHistoricalDataError(
            f"data file {path} symbol {symbol!r} does not match dataset symbol "
            f"{dataset.symbol!r}"
        )
    timeframe = payload.get("timeframe")
    if timeframe is not None and timeframe != dataset.timeframe.value:
        raise LocalHistoricalDataError(
            f"data file {path} timeframe {timeframe!r} does not match dataset timeframe "
            f"{dataset.timeframe.value!r}"
        )


def _validate_rows(path: Path, raw_rows: Iterable[Any]) -> list[_LoadedHistoricalRow]:
    rows: list[_LoadedHistoricalRow] = []
    for index, raw_row in enumerate(raw_rows):
        if not isinstance(raw_row, dict):
            raise LocalHistoricalDataError(
                f"local historical data row {index} in {path} must be an object"
            )
        try:
            row = _HistoricalCandleRow.model_validate(raw_row)
        except ValidationError as exc:
            raise LocalHistoricalDataError(
                f"invalid local historical data row {index} in {path}: {exc}"
            ) from exc
        rows.append(_LoadedHistoricalRow(file_path=path, row_index=index, row=row))
    if not rows:
        raise LocalHistoricalDataError(f"local historical data file {path} has no candles")
    return rows


def _rows_to_candles(
    rows: tuple[_LoadedHistoricalRow, ...],
    *,
    source_id: str,
    dataset_id: str,
    symbol: str,
    timeframe: Timeframe,
) -> tuple[Candle, ...]:
    candles: list[Candle] = []
    for loaded in rows:
        row = loaded.row
        if row.symbol is not None and row.symbol != symbol:
            raise LocalHistoricalDataError(
                f"row {loaded.row_index} in {loaded.file_path} symbol {row.symbol!r} does "
                f"not match dataset symbol {symbol!r}"
            )
        if row.timeframe is not None and row.timeframe != timeframe:
            raise LocalHistoricalDataError(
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
                source=f"local_historical:{source_id}:{dataset_id}",
                is_closed=row.is_closed,
                raw={
                    "manifest_source_id": source_id,
                    "dataset_id": dataset_id,
                    "file_path": str(loaded.file_path),
                    "row_index": loaded.row_index,
                },
            )
        )
    return tuple(candles)


def _validate_timestamps(
    dataset: _HistoricalDatasetManifest,
    candles: tuple[Candle, ...],
) -> None:
    previous_ts: datetime | None = None
    seen_ts: set[datetime] = set()
    for candle in candles:
        if candle.ts_utc in seen_ts:
            raise LocalHistoricalDataError(
                f"dataset {dataset.dataset_id!r} has duplicate candle timestamp "
                f"{candle.ts_utc.isoformat()}"
            )
        if previous_ts is not None and candle.ts_utc <= previous_ts:
            raise LocalHistoricalDataError(
                f"dataset {dataset.dataset_id!r} candles must be strictly increasing by ts_utc"
            )
        seen_ts.add(candle.ts_utc)
        previous_ts = candle.ts_utc


def _build_candle_series(
    *,
    source_id: str,
    dataset_id: str,
    symbol: str,
    timeframe: Timeframe,
    candles: tuple[Candle, ...],
) -> CandleSeries:
    series_id = uuid5(NAMESPACE_URL, ":".join([source_id, dataset_id, symbol, timeframe.value]))
    try:
        return CandleSeries(
            id=series_id,
            source_id=f"{source_id}:{dataset_id}",
            symbol=symbol,
            timeframe=timeframe,
            candles=candles,
        )
    except ValueError as exc:
        raise LocalHistoricalDataError(
            f"dataset {dataset_id!r} cannot hydrate CandleSeries: {exc}"
        ) from exc


def _require_utc_stream_datetime(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise LocalHistoricalDataError(
            f"local historical bar stream {field_name} must be timezone-aware UTC"
        )


def _validate_stream_candle(
    stream: LocalHistoricalBarStream,
    candle: Candle,
    previous_ts: datetime | None,
    seen_ts: set[datetime],
) -> None:
    if candle.symbol != stream.series.symbol:
        raise LocalHistoricalDataError(
            "local historical bar stream candle symbol "
            f"{candle.symbol!r} does not match series symbol {stream.series.symbol!r}"
        )
    if candle.timeframe != stream.series.timeframe:
        raise LocalHistoricalDataError(
            "local historical bar stream candle timeframe "
            f"{candle.timeframe.value!r} does not match series timeframe "
            f"{stream.series.timeframe.value!r}"
        )
    if candle.ts_utc.tzinfo is None or candle.ts_utc.utcoffset() != timedelta(0):
        raise LocalHistoricalDataError(
            "local historical bar stream candle timestamp must be timezone-aware UTC"
        )
    if candle.ts_utc in seen_ts:
        raise LocalHistoricalDataError(
            "local historical bar stream duplicate candle timestamp " f"{candle.ts_utc.isoformat()}"
        )
    if previous_ts is not None and candle.ts_utc <= previous_ts:
        raise LocalHistoricalDataError(
            "local historical bar stream candles must be strictly increasing by ts_utc"
        )
    if candle.ts_utc > stream.final_data_watermark:
        raise LocalHistoricalDataError(
            "local historical bar stream candle timestamp cannot be later than "
            "final_data_watermark"
        )


__all__ = [
    "LocalHistoricalBarStream",
    "LocalHistoricalCandleDataset",
    "LocalHistoricalCandleSource",
    "LocalHistoricalClosedBarPolicy",
    "LocalHistoricalDataError",
    "LocalHistoricalDatasetNotFoundError",
    "LocalHistoricalReplayBar",
]
