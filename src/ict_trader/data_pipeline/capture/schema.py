"""Pydantic v2 schema for one closed-bar row of a recorded-live capture file.

Per ``docs/m2/recorded_live_data_contract.md`` §2.2 / §2.3 / §2.4: every row
written to a Parquet/JSONL capture file MUST validate as
:class:`RecordedLiveCaptureRow`. The 5 validators below pin §2.7 fail-closed
invariants to a single per-row decision: timezone-aware UTC, closed bars only,
OHLC sanity, non-negative volume, non-empty identifiers.

Cross-row invariants (strictly increasing ``ts_utc`` / ``sequence_number``,
session calendar gap detection, dedup, revised-bar conflict) are enforced at
the writer / importer layer (parquet_io / jsonl_io for monotonicity, RL2
import_tool for the rest) — not here.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..models import Timeframe


class CaptureFormatError(ValueError):
    """Raised when capture-file content violates §2.4 / §2.5 / §2.6 schema rules."""


class CaptureMonotonicityError(CaptureFormatError):
    """Raised when ``ts_utc`` is not strictly increasing across rows in a writer."""


class RecordedLiveCaptureRow(BaseModel):
    """One closed-bar row from a recorded-live capture file.

    Frozen + ``extra="forbid"``: a capture-instance is forbidden from emitting
    undeclared fields, and downstream readers cannot mutate after parse.
    """

    model_config = ConfigDict(extra="forbid", frozen=True)

    symbol: str = Field(min_length=1)
    timeframe: Timeframe
    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal | None = None
    is_closed: bool
    sequence_number: int = Field(ge=0)
    source_id: str = Field(min_length=1)

    received_at_utc: datetime | None = None
    capture_run_id: str | None = None
    vendor_raw_ref: str | None = None
    dataset_id: str | None = None

    @field_validator("ts_utc")
    @classmethod
    def _ts_utc_must_be_aware_utc(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("ts_utc must be timezone-aware UTC (offset 0)")
        return value.astimezone(UTC)

    @field_validator("received_at_utc")
    @classmethod
    def _received_at_utc_must_be_aware_utc(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() != timedelta(0):
            raise ValueError("received_at_utc must be timezone-aware UTC (offset 0)")
        return value.astimezone(UTC)

    @field_validator("is_closed")
    @classmethod
    def _must_be_closed(cls, value: bool) -> bool:
        if not value:
            raise ValueError(
                "is_closed must be True — open / forming bars are forbidden in capture files"
            )
        return value

    @field_validator("volume")
    @classmethod
    def _volume_non_negative(cls, value: Decimal | None) -> Decimal | None:
        if value is not None and value < 0:
            raise ValueError(f"volume must be >= 0 when present, got {value}")
        return value

    @model_validator(mode="after")
    def _ohlc_sanity(self) -> Self:
        body_max = max(self.open, self.low, self.close)
        body_min = min(self.open, self.high, self.close)
        if self.high < body_max:
            raise ValueError(
                f"high {self.high} must be >= max(open, low, close) = {body_max}"
            )
        if self.low > body_min:
            raise ValueError(
                f"low {self.low} must be <= min(open, high, close) = {body_min}"
            )
        return self
