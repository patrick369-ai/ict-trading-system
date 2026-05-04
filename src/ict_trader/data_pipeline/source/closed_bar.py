"""Closed-bar source envelope shared by replay-capable market data sources."""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, TypeAlias
from uuid import UUID

from ..models import Candle, CandleSeries, Timeframe
from .base import DataSourceDataError


class ClosedBarSourceError(DataSourceDataError):
    """Raised when a source cannot emit contract-visible closed-bar steps."""

    def __init__(self, message: str) -> None:
        if not message.startswith("[data]"):
            message = f"[data] {message}"
        super().__init__(message)


ClosedBarFailurePolicy: TypeAlias = Literal["fail", "skip"]


@dataclass(frozen=True)
class ClosedBarSourceStep:
    """One data-facing closed-bar envelope before runner-specific mapping."""

    sequence: int
    candle: Candle
    source_id: str
    source_path: Path | None
    dataset_id: str
    series_id: UUID
    series_source_id: str
    data_watermark: datetime
    as_of: datetime


@dataclass(frozen=True)
class ClosedBarSourceStream:
    """Strict closed-bar step stream over one normalized ``CandleSeries``.

    The stream is intentionally source-agnostic: local historical fixtures,
    recorded-live captures and future realtime adapters can all map their
    accepted closed bars into this shape before a replay runner consumes them.
    Unknown timestamp gaps fail closed here until an accepted session-calendar
    contract can explain them.
    """

    source_id: str
    source_path: Path | None
    dataset_id: str
    as_of: datetime
    final_data_watermark: datetime
    series: CandleSeries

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
    ) -> ClosedBarSourceStream:
        watermark = final_data_watermark or series.candles[-1].ts_utc
        return cls(
            source_id=source_id or series.source_id,
            source_path=source_path,
            dataset_id=dataset_id or series.source_id,
            as_of=as_of or closed_bar_as_of(series.candles[-1]),
            final_data_watermark=watermark,
            series=series,
        )

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ClosedBarSourceError("closed-bar source_id is required")
        if not self.dataset_id.strip():
            raise ClosedBarSourceError("closed-bar dataset_id is required")
        _require_utc_datetime(self.as_of, "as_of")
        _require_utc_datetime(self.final_data_watermark, "final_data_watermark")
        if self.final_data_watermark > self.as_of:
            raise ClosedBarSourceError("closed-bar final_data_watermark cannot be later than as_of")
        if self.final_data_watermark < self.series.candles[-1].ts_utc:
            raise ClosedBarSourceError(
                "closed-bar final_data_watermark cannot be earlier than latest candle timestamp"
            )

    def iter_steps(
        self,
        *,
        open_bar_policy: ClosedBarFailurePolicy = "fail",
        duplicate_policy: ClosedBarFailurePolicy = "fail",
    ) -> Iterator[ClosedBarSourceStep]:
        """Yield strict, closed-only source steps with per-bar watermark/as_of."""

        _validate_policy(open_bar_policy, "open_bar_policy")
        _validate_policy(duplicate_policy, "duplicate_policy")

        sequence = 0
        previous_emitted_ts: datetime | None = None
        seen_closed: dict[tuple[str, Timeframe, datetime], Candle] = {}
        for candle in self.series.candles:
            _validate_candle_identity(self, candle)
            key = _candle_key(candle)
            if key in seen_closed:
                existing = seen_closed[key]
                if duplicate_policy == "skip" and candle == existing:
                    continue
                if duplicate_policy == "skip":
                    raise ClosedBarSourceError(
                        "closed-bar stream conflicting duplicate candle timestamp "
                        f"{candle.ts_utc.isoformat()}"
                    )
                raise ClosedBarSourceError(
                    "closed-bar stream duplicate candle timestamp " f"{candle.ts_utc.isoformat()}"
                )

            if not candle.is_closed:
                if open_bar_policy == "skip":
                    continue
                raise ClosedBarSourceError(
                    "closed-bar stream encountered open candle at "
                    f"{candle.ts_utc.isoformat()} for dataset {self.dataset_id!r}"
                )

            if candle.ts_utc > self.final_data_watermark:
                raise ClosedBarSourceError(
                    "closed-bar stream candle timestamp cannot be later than "
                    "final_data_watermark"
                )

            step_as_of = closed_bar_as_of(candle)
            if step_as_of > self.as_of:
                raise ClosedBarSourceError(
                    "closed-bar stream as_of cannot be earlier than Candle close "
                    f"{step_as_of.isoformat()}"
                )

            if previous_emitted_ts is not None:
                if candle.ts_utc <= previous_emitted_ts:
                    raise ClosedBarSourceError(
                        "closed-bar stream candles must be strictly increasing by ts_utc"
                    )
                expected_ts = previous_emitted_ts + timedelta(seconds=candle.timeframe.seconds())
                if candle.ts_utc != expected_ts:
                    raise ClosedBarSourceError(
                        "closed-bar stream continuity gap requires explicit session calendar "
                        f"between {previous_emitted_ts.isoformat()} and "
                        f"{candle.ts_utc.isoformat()}"
                    )

            seen_closed[key] = candle
            yield ClosedBarSourceStep(
                sequence=sequence,
                candle=candle,
                source_id=self.source_id,
                source_path=self.source_path,
                dataset_id=self.dataset_id,
                series_id=self.series.id,
                series_source_id=self.series.source_id,
                data_watermark=candle.ts_utc,
                as_of=step_as_of,
            )
            previous_emitted_ts = candle.ts_utc
            sequence += 1


def closed_bar_as_of(candle: Candle) -> datetime:
    """Return the earliest contract-visible observation time for a closed bar."""

    return candle.ts_utc + timedelta(seconds=candle.timeframe.seconds())


def _validate_policy(value: str, field_name: str) -> None:
    if value not in ("fail", "skip"):
        raise ClosedBarSourceError(f"unsupported closed-bar {field_name} {value!r}")


def _validate_candle_identity(stream: ClosedBarSourceStream, candle: Candle) -> None:
    if candle.symbol != stream.series.symbol:
        raise ClosedBarSourceError(
            "closed-bar stream candle symbol "
            f"{candle.symbol!r} does not match series symbol {stream.series.symbol!r}"
        )
    if candle.timeframe != stream.series.timeframe:
        raise ClosedBarSourceError(
            "closed-bar stream candle timeframe "
            f"{candle.timeframe.value!r} does not match series timeframe "
            f"{stream.series.timeframe.value!r}"
        )
    _require_utc_datetime(candle.ts_utc, "candle timestamp")


def _require_utc_datetime(value: datetime, field_name: str) -> None:
    if value.tzinfo is None or value.utcoffset() != timedelta(0):
        raise ClosedBarSourceError(f"closed-bar stream {field_name} must be timezone-aware UTC")


def _candle_key(candle: Candle) -> tuple[str, Timeframe, datetime]:
    return (candle.symbol, candle.timeframe, candle.ts_utc)


__all__ = [
    "ClosedBarFailurePolicy",
    "ClosedBarSourceError",
    "ClosedBarSourceStep",
    "ClosedBarSourceStream",
    "closed_bar_as_of",
]
