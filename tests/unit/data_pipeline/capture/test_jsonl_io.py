"""JSONL writer / reader for recorded-live capture files.

Per spec §2.6 + §10.1 acceptance: round-trip with single line, empty file,
schema mismatch fail-closed; Decimal serialized as string; ts_utc as RFC3339
with the ``Z`` suffix.
"""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path

import pytest

from ict_trader.data_pipeline.capture.jsonl_io import (
    read_capture_jsonl,
    write_capture_jsonl,
)
from ict_trader.data_pipeline.capture.schema import (
    CaptureFormatError,
    RecordedLiveCaptureRow,
)
from ict_trader.data_pipeline.models import Timeframe

_TS0 = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)


def _row(seq: int = 0) -> RecordedLiveCaptureRow:
    return RecordedLiveCaptureRow.model_validate(
        {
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
    )


def test_round_trip_single_line(tmp_path: Path) -> None:
    rows = [_row(0)]
    path = tmp_path / "single.jsonl"
    assert write_capture_jsonl(rows, path) == 1
    assert list(read_capture_jsonl(path)) == rows


def test_round_trip_multiple_lines(tmp_path: Path) -> None:
    rows = [_row(i) for i in range(20)]
    path = tmp_path / "multi.jsonl"
    assert write_capture_jsonl(rows, path) == 20
    assert list(read_capture_jsonl(path)) == rows


def test_empty_file_yields_nothing(tmp_path: Path) -> None:
    path = tmp_path / "empty.jsonl"
    path.write_text("", encoding="utf-8")
    assert list(read_capture_jsonl(path)) == []


def test_writing_empty_iterable_produces_zero_byte_file(tmp_path: Path) -> None:
    path = tmp_path / "empty.jsonl"
    assert write_capture_jsonl(iter([]), path) == 0
    assert path.exists()
    assert path.read_text(encoding="utf-8") == ""
    assert list(read_capture_jsonl(path)) == []


def test_blank_lines_skipped(tmp_path: Path) -> None:
    """Trailing newline + accidental blank lines are tolerated by the reader."""
    rows = [_row(i) for i in range(3)]
    path = tmp_path / "blanks.jsonl"
    write_capture_jsonl(rows, path)
    contents = path.read_text(encoding="utf-8")
    path.write_text(f"\n{contents}\n\n", encoding="utf-8")
    assert list(read_capture_jsonl(path)) == rows


def test_decimal_written_as_string(tmp_path: Path) -> None:
    """Spec §2.6: Decimal serialized as string to defeat IEEE-754 drift."""
    path = tmp_path / "decimals.jsonl"
    write_capture_jsonl([_row(0)], path)
    [line] = path.read_text(encoding="utf-8").splitlines()
    payload = json.loads(line)
    assert payload["open"] == "24487.25"
    assert payload["volume"] == "5238"
    assert isinstance(payload["open"], str)


def test_ts_utc_serialized_as_rfc3339_z(tmp_path: Path) -> None:
    path = tmp_path / "ts.jsonl"
    write_capture_jsonl([_row(0)], path)
    [line] = path.read_text(encoding="utf-8").splitlines()
    payload = json.loads(line)
    assert payload["ts_utc"].endswith("Z")
    assert "+00:00" not in payload["ts_utc"]


def test_optional_metadata_round_trip(tmp_path: Path) -> None:
    row = RecordedLiveCaptureRow.model_validate(
        {
            "symbol": "NQ 06-26",
            "timeframe": Timeframe.M1,
            "ts_utc": _TS0,
            "open": Decimal("1"),
            "high": Decimal("1"),
            "low": Decimal("1"),
            "close": Decimal("1"),
            "volume": None,
            "is_closed": True,
            "sequence_number": 0,
            "source_id": "src",
            "received_at_utc": _TS0 + timedelta(milliseconds=42),
            "capture_run_id": "11111111-2222-3333-4444-555555555555",
            "vendor_raw_ref": "capture://x",
            "dataset_id": "ds-1",
        }
    )
    path = tmp_path / "meta.jsonl"
    write_capture_jsonl([row], path)
    [out] = list(read_capture_jsonl(path))
    assert out == row
    assert out.received_at_utc == row.received_at_utc
    assert out.volume is None


def test_optional_fields_omitted_when_none(tmp_path: Path) -> None:
    """A capture without metadata serializes without those keys at all —
    not as ``"capture_run_id": null`` — to keep JSONL fixtures small and to
    let pydantic apply default ``None`` symmetrically."""
    path = tmp_path / "min.jsonl"
    write_capture_jsonl([_row(0)], path)
    [line] = path.read_text(encoding="utf-8").splitlines()
    payload = json.loads(line)
    assert "received_at_utc" not in payload
    assert "capture_run_id" not in payload
    assert "vendor_raw_ref" not in payload
    assert "dataset_id" not in payload
    # ``volume`` is required-key but optional-value; it stays present as null.
    assert payload["volume"] == "5238"


def test_malformed_json_raises(tmp_path: Path) -> None:
    path = tmp_path / "broken.jsonl"
    path.write_text('{"symbol": "NQ"\n', encoding="utf-8")
    with pytest.raises(CaptureFormatError, match="not valid JSON"):
        list(read_capture_jsonl(path))


def test_schema_mismatch_extra_field_raises(tmp_path: Path) -> None:
    """``extra="forbid"`` propagates from the schema through the reader."""
    path = tmp_path / "extra.jsonl"
    payload = {
        "symbol": "NQ",
        "timeframe": "1m",
        "ts_utc": "2026-03-20T13:30:00Z",
        "open": "1",
        "high": "1",
        "low": "1",
        "close": "1",
        "volume": "1",
        "is_closed": True,
        "sequence_number": 0,
        "source_id": "src",
        "vendor_secret_payload": "leak",
    }
    path.write_text(json.dumps(payload) + "\n", encoding="utf-8")
    with pytest.raises(CaptureFormatError, match="failed schema validation"):
        list(read_capture_jsonl(path))


def test_schema_mismatch_missing_required_raises(tmp_path: Path) -> None:
    path = tmp_path / "missing.jsonl"
    path.write_text(json.dumps({"symbol": "NQ"}) + "\n", encoding="utf-8")
    with pytest.raises(CaptureFormatError, match="failed schema validation"):
        list(read_capture_jsonl(path))


def test_schema_mismatch_top_level_array_raises(tmp_path: Path) -> None:
    path = tmp_path / "array.jsonl"
    path.write_text("[]\n", encoding="utf-8")
    with pytest.raises(CaptureFormatError, match="must be a JSON object"):
        list(read_capture_jsonl(path))


def test_reader_missing_file_raises(tmp_path: Path) -> None:
    with pytest.raises(FileNotFoundError):
        list(read_capture_jsonl(tmp_path / "ghost.jsonl"))
