"""Parquet writer / reader for recorded-live capture files.

Covers §2.5 invariants: monotonic ``ts_utc``, decimal128(20, 8) precision,
schema mismatch fail-closed, round-trip equivalence (including optional
metadata), empty-file behavior, and the §10.1 acceptance perf gate (1000 rows
< 200ms).
"""

from __future__ import annotations

import time
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest

from ict_trader.data_pipeline.capture.parquet_io import (
    read_capture_parquet,
    write_capture_parquet,
)
from ict_trader.data_pipeline.capture.schema import (
    CaptureFormatError,
    CaptureMonotonicityError,
    RecordedLiveCaptureRow,
)
from ict_trader.data_pipeline.models import Timeframe

_TS0 = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)


def _row(seq: int, *, with_metadata: bool = False) -> RecordedLiveCaptureRow:
    payload: dict[str, object] = {
        "symbol": "NQ 06-26",
        "timeframe": Timeframe.M1,
        "ts_utc": _TS0 + timedelta(minutes=seq),
        "open": Decimal("24487.25"),
        "high": Decimal("24491.25"),
        "low": Decimal("24422.25"),
        "close": Decimal("24424.00"),
        "volume": Decimal("5238"),
        "is_closed": True,
        "sequence_number": seq,
        "source_id": "local_historical_nq_06_26_1m_realdata",
    }
    if with_metadata:
        payload.update(
            received_at_utc=_TS0 + timedelta(minutes=seq, milliseconds=42),
            capture_run_id="11111111-2222-3333-4444-555555555555",
            vendor_raw_ref="capture://shard/offset",
            dataset_id="ds-test",
        )
    return RecordedLiveCaptureRow.model_validate(payload)


def test_round_trip_required_fields_only(tmp_path: Path) -> None:
    rows = [_row(i) for i in range(20)]
    path = tmp_path / "capture.parquet"

    written = write_capture_parquet(rows, path)
    assert written == 20
    assert path.exists()

    round_tripped = list(read_capture_parquet(path))
    assert round_tripped == rows


def test_round_trip_with_optional_metadata(tmp_path: Path) -> None:
    rows = [_row(i, with_metadata=True) for i in range(5)]
    path = tmp_path / "capture.parquet"

    write_capture_parquet(rows, path)
    round_tripped = list(read_capture_parquet(path))
    assert round_tripped == rows


def test_volume_null_round_trips(tmp_path: Path) -> None:
    rows = [
        RecordedLiveCaptureRow.model_validate(
            {
                "symbol": "NQ 06-26",
                "timeframe": Timeframe.M1,
                "ts_utc": _TS0,
                "open": Decimal("24487.25"),
                "high": Decimal("24491.25"),
                "low": Decimal("24422.25"),
                "close": Decimal("24424.00"),
                "volume": None,
                "is_closed": True,
                "sequence_number": 0,
                "source_id": "src",
            }
        )
    ]
    path = tmp_path / "capture.parquet"
    write_capture_parquet(rows, path)
    [out] = list(read_capture_parquet(path))
    assert out.volume is None


def test_writer_rejects_non_monotonic_ts(tmp_path: Path) -> None:
    rows = [_row(0), _row(2), _row(1)]
    with pytest.raises(CaptureMonotonicityError, match="strictly increasing"):
        write_capture_parquet(rows, tmp_path / "bad.parquet")


def test_writer_rejects_duplicate_ts(tmp_path: Path) -> None:
    """Same ts twice — strictly increasing means equal is also rejected."""
    rows = [_row(0), _row(0)]
    with pytest.raises(CaptureMonotonicityError):
        write_capture_parquet(rows, tmp_path / "dup.parquet")


def test_reader_sorts_unsorted_files_ascending(tmp_path: Path) -> None:
    """If a foreign tool produces a parquet without sort, the reader still
    yields ascending — spec §2.5 'reader yields by ts_utc ascending'."""
    rows = [_row(i) for i in range(5)]
    path = tmp_path / "foreign.parquet"

    table = pa.Table.from_pydict(
        {
            "symbol": [r.symbol for r in rows],
            "timeframe": [r.timeframe.value for r in rows],
            "ts_utc": [r.ts_utc for r in rows],
            "open": [r.open for r in rows],
            "high": [r.high for r in rows],
            "low": [r.low for r in rows],
            "close": [r.close for r in rows],
            "volume": [r.volume for r in rows],
            "is_closed": [r.is_closed for r in rows],
            "sequence_number": [r.sequence_number for r in rows],
            "source_id": [r.source_id for r in rows],
            "received_at_utc": [None] * 5,
            "capture_run_id": [None] * 5,
            "vendor_raw_ref": [None] * 5,
            "dataset_id": [None] * 5,
        },
        schema=pa.schema(
            [
                pa.field("symbol", pa.string(), nullable=False),
                pa.field("timeframe", pa.string(), nullable=False),
                pa.field("ts_utc", pa.timestamp("ns", tz="UTC"), nullable=False),
                pa.field("open", pa.decimal128(20, 8), nullable=False),
                pa.field("high", pa.decimal128(20, 8), nullable=False),
                pa.field("low", pa.decimal128(20, 8), nullable=False),
                pa.field("close", pa.decimal128(20, 8), nullable=False),
                pa.field("volume", pa.decimal128(20, 8), nullable=True),
                pa.field("is_closed", pa.bool_(), nullable=False),
                pa.field("sequence_number", pa.int64(), nullable=False),
                pa.field("source_id", pa.string(), nullable=False),
                pa.field("received_at_utc", pa.timestamp("ns", tz="UTC"), nullable=True),
                pa.field("capture_run_id", pa.string(), nullable=True),
                pa.field("vendor_raw_ref", pa.string(), nullable=True),
                pa.field("dataset_id", pa.string(), nullable=True),
            ]
        ),
    )
    # Write in reverse to verify reader still sorts ascending.
    pq.write_table(table.slice(0).take([4, 3, 2, 1, 0]), path)

    out = list(read_capture_parquet(path))
    ts_seq = [r.ts_utc for r in out]
    assert ts_seq == sorted(ts_seq)
    assert out == rows


def test_reader_rejects_missing_required_column(tmp_path: Path) -> None:
    path = tmp_path / "missing.parquet"
    pq.write_table(
        pa.table({"symbol": ["x"], "timeframe": ["1m"]}),
        path,
    )
    with pytest.raises(CaptureFormatError, match="missing required fields"):
        list(read_capture_parquet(path))


def test_reader_rejects_unknown_column(tmp_path: Path) -> None:
    rows = [_row(i) for i in range(2)]
    path = tmp_path / "extra.parquet"
    write_capture_parquet(rows, path)

    table = pq.read_table(path).append_column(
        "vendor_secret", pa.array(["leak", "leak"], type=pa.string())
    )
    pq.write_table(table, path)

    with pytest.raises(CaptureFormatError, match="unknown fields"):
        list(read_capture_parquet(path))


def test_empty_iterable_writes_zero_rows(tmp_path: Path) -> None:
    path = tmp_path / "empty.parquet"
    written = write_capture_parquet(iter([]), path)
    assert written == 0
    assert path.exists()
    assert list(read_capture_parquet(path)) == []


def test_reader_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        list(read_capture_parquet(tmp_path / "does_not_exist.parquet"))


def test_decimal_precision_preserved_at_8_decimal_places(tmp_path: Path) -> None:
    row = RecordedLiveCaptureRow.model_validate(
        {
            "symbol": "NQ 06-26",
            "timeframe": Timeframe.M1,
            "ts_utc": _TS0,
            "open": Decimal("12345.12345678"),
            "high": Decimal("12345.99999999"),
            "low": Decimal("12345.00000001"),
            "close": Decimal("12345.50000000"),
            "volume": Decimal("0.00000001"),
            "is_closed": True,
            "sequence_number": 0,
            "source_id": "x",
        }
    )
    path = tmp_path / "precision.parquet"
    write_capture_parquet([row], path)
    [out] = list(read_capture_parquet(path))
    assert out.open == Decimal("12345.12345678")
    assert out.high == Decimal("12345.99999999")
    assert out.low == Decimal("12345.00000001")
    assert out.close == Decimal("12345.50000000")
    assert out.volume == Decimal("0.00000001")


def test_round_trip_perf_gate_1000_rows_under_200ms(tmp_path: Path) -> None:
    """Spec §10.1 acceptance: Parquet round-trip 1000 行 < 200ms.

    Measured at steady state (after one warmup round-trip): pyarrow's first
    use in a process pays a ~300ms JIT/import cost that the spec's perf gate
    is not meant to capture — the gate targets per-batch import_tool cost.
    """
    rows = [_row(i) for i in range(1000)]
    warmup = tmp_path / "warmup.parquet"
    write_capture_parquet(rows, warmup)
    list(read_capture_parquet(warmup))

    path = tmp_path / "perf.parquet"
    start = time.perf_counter()
    write_capture_parquet(rows, path)
    out = list(read_capture_parquet(path))
    elapsed = time.perf_counter() - start

    assert len(out) == 1000
    assert out == rows
    assert elapsed < 0.200, f"round-trip 1000 rows took {elapsed*1000:.1f}ms (gate 200ms)"
