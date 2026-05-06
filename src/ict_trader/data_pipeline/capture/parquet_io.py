"""Parquet writer / reader for recorded-live capture files.

Per ``docs/m2/recorded_live_data_contract.md`` §2.5: Parquet is the primary
on-disk format. Decimal128(20, 8) for OHLCV (aligns with storage layer
``NUMERIC(20, 8)``); timestamp[ns, UTC] for ``ts_utc`` / ``received_at_utc``.

Writer enforces strictly increasing ``ts_utc`` across rows — non-monotonic
input raises (no implicit reordering, per spec). Reader yields rows sorted by
``ts_utc`` ascending and validates the column-set against the expected schema
before per-row Pydantic validation.
"""

from __future__ import annotations

from collections.abc import Iterable, Iterator
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq

from .schema import (
    CaptureFormatError,
    CaptureMonotonicityError,
    RecordedLiveCaptureRow,
)

_DECIMAL_PRECISION = 20
_DECIMAL_SCALE = 8
_DECIMAL_QUANTUM = Decimal(1).scaleb(-_DECIMAL_SCALE)

_PARQUET_SCHEMA = pa.schema(
    [
        pa.field("symbol", pa.string(), nullable=False),
        pa.field("timeframe", pa.string(), nullable=False),
        pa.field("ts_utc", pa.timestamp("ns", tz="UTC"), nullable=False),
        pa.field("open", pa.decimal128(_DECIMAL_PRECISION, _DECIMAL_SCALE), nullable=False),
        pa.field("high", pa.decimal128(_DECIMAL_PRECISION, _DECIMAL_SCALE), nullable=False),
        pa.field("low", pa.decimal128(_DECIMAL_PRECISION, _DECIMAL_SCALE), nullable=False),
        pa.field("close", pa.decimal128(_DECIMAL_PRECISION, _DECIMAL_SCALE), nullable=False),
        pa.field("volume", pa.decimal128(_DECIMAL_PRECISION, _DECIMAL_SCALE), nullable=True),
        pa.field("is_closed", pa.bool_(), nullable=False),
        pa.field("sequence_number", pa.int64(), nullable=False),
        pa.field("source_id", pa.string(), nullable=False),
        pa.field("received_at_utc", pa.timestamp("ns", tz="UTC"), nullable=True),
        pa.field("capture_run_id", pa.string(), nullable=True),
        pa.field("vendor_raw_ref", pa.string(), nullable=True),
        pa.field("dataset_id", pa.string(), nullable=True),
    ]
)

_EXPECTED_FIELD_NAMES = {f.name for f in _PARQUET_SCHEMA}


def write_capture_parquet(rows: Iterable[RecordedLiveCaptureRow], path: Path) -> int:
    """Persist capture rows to ``path`` as Parquet. Returns the row count.

    Raises :class:`CaptureMonotonicityError` if ``ts_utc`` is not strictly
    increasing across the stream. The writer never reorders.
    """

    materialized: list[RecordedLiveCaptureRow] = []
    previous_ts = None
    for row in rows:
        if previous_ts is not None and row.ts_utc <= previous_ts:
            raise CaptureMonotonicityError(
                f"ts_utc must be strictly increasing; row {len(materialized)} has "
                f"ts_utc={row.ts_utc.isoformat()} after {previous_ts.isoformat()}"
            )
        previous_ts = row.ts_utc
        materialized.append(row)

    table = _rows_to_table(materialized)
    path.parent.mkdir(parents=True, exist_ok=True)
    pq.write_table(table, path)
    return len(materialized)


def read_capture_parquet(path: Path) -> Iterator[RecordedLiveCaptureRow]:
    """Yield capture rows from ``path`` sorted by ``ts_utc`` ascending.

    Raises :class:`CaptureFormatError` on schema mismatch (missing / extra
    columns) and on per-row Pydantic validation failure.
    """

    if not path.exists():
        raise FileNotFoundError(f"Capture parquet not found: {path}")
    try:
        table = pq.read_table(path)
    except (pa.ArrowInvalid, pa.ArrowIOError, OSError) as exc:
        raise CaptureFormatError(f"Failed to read parquet {path}: {exc}") from exc

    _validate_schema_columns(table.schema)
    table = table.sort_by([("ts_utc", "ascending")])

    for record in table.to_pylist():
        try:
            yield RecordedLiveCaptureRow.model_validate(record)
        except Exception as exc:
            raise CaptureFormatError(f"Row failed schema validation: {exc}") from exc


def _validate_schema_columns(actual: pa.Schema) -> None:
    actual_names = {f.name for f in actual}
    missing = _EXPECTED_FIELD_NAMES - actual_names
    extra = actual_names - _EXPECTED_FIELD_NAMES
    if missing:
        raise CaptureFormatError(f"Parquet missing required fields: {sorted(missing)}")
    if extra:
        raise CaptureFormatError(f"Parquet has unknown fields: {sorted(extra)}")


def _rows_to_table(rows: list[RecordedLiveCaptureRow]) -> pa.Table:
    columns: dict[str, list[object]] = {
        "symbol": [r.symbol for r in rows],
        "timeframe": [r.timeframe.value for r in rows],
        "ts_utc": [r.ts_utc for r in rows],
        "open": [_quantize(r.open) for r in rows],
        "high": [_quantize(r.high) for r in rows],
        "low": [_quantize(r.low) for r in rows],
        "close": [_quantize(r.close) for r in rows],
        "volume": [_quantize(r.volume) if r.volume is not None else None for r in rows],
        "is_closed": [r.is_closed for r in rows],
        "sequence_number": [r.sequence_number for r in rows],
        "source_id": [r.source_id for r in rows],
        "received_at_utc": [r.received_at_utc for r in rows],
        "capture_run_id": [r.capture_run_id for r in rows],
        "vendor_raw_ref": [r.vendor_raw_ref for r in rows],
        "dataset_id": [r.dataset_id for r in rows],
    }
    return pa.Table.from_pydict(columns, schema=_PARQUET_SCHEMA)


def _quantize(value: Decimal) -> Decimal:
    return value.quantize(_DECIMAL_QUANTUM)
