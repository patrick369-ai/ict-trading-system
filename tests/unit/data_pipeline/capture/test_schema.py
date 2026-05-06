"""Per-row fail-closed coverage for ``RecordedLiveCaptureRow``.

Maps to ``docs/m2/recorded_live_data_contract.md`` §2.4: every §2.7 invariant
the schema can enforce on a single row is locked here. Cross-row invariants
(monotonic ts_utc, dedup, gap, symbol/timeframe consistency across a stream)
live in ``test_parquet_io.py`` / ``test_jsonl_io.py`` because they only mean
something across a sequence of rows.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta, timezone
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.capture.schema import RecordedLiveCaptureRow
from ict_trader.data_pipeline.models import Timeframe

_TS = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)


def _row(**overrides: object) -> RecordedLiveCaptureRow:
    base: dict[str, object] = {
        "symbol": "NQ 06-26",
        "timeframe": Timeframe.M1,
        "ts_utc": _TS,
        "open": Decimal("24487.25"),
        "high": Decimal("24491.25"),
        "low": Decimal("24422.25"),
        "close": Decimal("24424.00"),
        "volume": Decimal("5238"),
        "is_closed": True,
        "sequence_number": 0,
        "source_id": "local_historical_nq_06_26_1m_realdata",
    }
    base.update(overrides)
    return RecordedLiveCaptureRow.model_validate(base)


def test_happy_path_round_trip_preserves_all_fields() -> None:
    received_at = _TS + timedelta(milliseconds=42)
    row = _row(
        received_at_utc=received_at,
        capture_run_id="11111111-2222-3333-4444-555555555555",
        vendor_raw_ref="capture://shard-3/offset-128",
        dataset_id="ds-001",
    )
    assert row.symbol == "NQ 06-26"
    assert row.timeframe is Timeframe.M1
    assert row.ts_utc == _TS
    assert row.received_at_utc == received_at
    assert row.is_closed is True
    assert row.sequence_number == 0


def test_extra_fields_forbidden() -> None:
    """§2.4 ``extra="forbid"`` — capture instance cannot smuggle undeclared fields."""
    with pytest.raises(ValidationError, match="extra"):
        RecordedLiveCaptureRow.model_validate(
            {
                "symbol": "NQ 06-26",
                "timeframe": "1m",
                "ts_utc": _TS,
                "open": Decimal("1"),
                "high": Decimal("1"),
                "low": Decimal("1"),
                "close": Decimal("1"),
                "is_closed": True,
                "sequence_number": 0,
                "source_id": "x",
                "vendor_secret_payload": "should_be_rejected",
            }
        )


def test_ts_utc_must_be_timezone_aware() -> None:
    naive = datetime(2026, 3, 20, 13, 30)
    with pytest.raises(ValidationError, match="ts_utc must be timezone-aware UTC"):
        _row(ts_utc=naive)


def test_ts_utc_must_be_utc_offset_zero() -> None:
    eastern = timezone(timedelta(hours=-4))
    with pytest.raises(ValidationError, match="ts_utc must be timezone-aware UTC"):
        _row(ts_utc=datetime(2026, 3, 20, 9, 30, tzinfo=eastern))


def test_received_at_utc_must_be_utc_when_present() -> None:
    eastern = timezone(timedelta(hours=-4))
    with pytest.raises(ValidationError, match="received_at_utc must be timezone-aware UTC"):
        _row(received_at_utc=datetime(2026, 3, 20, 9, 30, tzinfo=eastern))


def test_received_at_utc_optional() -> None:
    row = _row()
    assert row.received_at_utc is None


def test_is_closed_must_be_true() -> None:
    """§2.7 closedness — open / forming bars must never reach a capture file."""
    with pytest.raises(ValidationError, match="is_closed must be True"):
        _row(is_closed=False)


def test_high_below_close_rejected() -> None:
    with pytest.raises(ValidationError, match=r"high .* must be >= max"):
        _row(high=Decimal("24400"), close=Decimal("24500"))


def test_low_above_open_rejected() -> None:
    """``low`` exceeds open / close while staying below high — only the
    ``low <= min(open, high, close)`` rule should fire."""
    with pytest.raises(ValidationError, match=r"low .* must be <= min"):
        _row(
            open=Decimal("24400"),
            high=Decimal("24500"),
            close=Decimal("24400"),
            low=Decimal("24450"),
        )


def test_high_below_low_rejected_via_ohlc_sanity() -> None:
    with pytest.raises(ValidationError):
        _row(high=Decimal("24400"), low=Decimal("24500"))


def test_volume_negative_rejected() -> None:
    with pytest.raises(ValidationError, match="volume must be >= 0"):
        _row(volume=Decimal("-1"))


def test_volume_zero_allowed() -> None:
    row = _row(volume=Decimal("0"))
    assert row.volume == Decimal("0")


def test_volume_optional() -> None:
    row = _row(volume=None)
    assert row.volume is None


def test_sequence_number_negative_rejected() -> None:
    with pytest.raises(ValidationError):
        _row(sequence_number=-1)


def test_symbol_empty_rejected() -> None:
    with pytest.raises(ValidationError):
        _row(symbol="")


def test_source_id_empty_rejected() -> None:
    with pytest.raises(ValidationError):
        _row(source_id="")


def test_frozen_model_disallows_mutation() -> None:
    row = _row()
    with pytest.raises(ValidationError):
        row.symbol = "OTHER"


def test_timeframe_string_coerced_to_enum() -> None:
    row = _row(timeframe="1m")
    assert row.timeframe is Timeframe.M1


def test_decimal_string_input_round_trips() -> None:
    """Capture files JSONL-encode Decimal as string; the schema must accept that."""
    row = RecordedLiveCaptureRow.model_validate(
        {
            "symbol": "NQ 06-26",
            "timeframe": "1m",
            "ts_utc": _TS,
            "open": "24487.25",
            "high": "24491.25",
            "low": "24422.25",
            "close": "24424.00",
            "volume": "5238",
            "is_closed": True,
            "sequence_number": 0,
            "source_id": "local_historical_nq_06_26_1m_realdata",
        }
    )
    assert row.open == Decimal("24487.25")
    assert row.volume == Decimal("5238")
