"""Closed-bar source envelope shared by replay-capable market data sources."""

from __future__ import annotations

from collections.abc import AsyncIterable, AsyncIterator, Iterable, Iterator
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Literal, TypeAlias
from uuid import NAMESPACE_URL, UUID, uuid5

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


@dataclass
class _ClosedBarStepEmitter:
    source_id: str
    source_path: Path | None
    dataset_id: str
    series_id: UUID | None
    series_source_id: str | None
    open_bar_policy: ClosedBarFailurePolicy
    duplicate_policy: ClosedBarFailurePolicy
    sequence: int = 0
    symbol: str | None = None
    timeframe: Timeframe | None = None
    previous_emitted_ts: datetime | None = None
    seen_closed: dict[tuple[str, Timeframe, datetime], Candle] | None = None

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise ClosedBarSourceError("closed-bar source_id is required")
        if not self.dataset_id.strip():
            raise ClosedBarSourceError("closed-bar dataset_id is required")
        _validate_policy(self.open_bar_policy, "open_bar_policy")
        _validate_policy(self.duplicate_policy, "duplicate_policy")
        if self.seen_closed is None:
            self.seen_closed = {}

    def emit(self, candle: Candle) -> ClosedBarSourceStep | None:
        self._validate_identity(candle)
        key = _candle_key(candle)
        assert self.seen_closed is not None
        if key in self.seen_closed:
            existing = self.seen_closed[key]
            if self.duplicate_policy == "skip" and candle == existing:
                return None
            if self.duplicate_policy == "skip":
                raise ClosedBarSourceError(
                    "closed-bar feed conflicting duplicate candle timestamp "
                    f"{candle.ts_utc.isoformat()}"
                )
            raise ClosedBarSourceError(
                "closed-bar feed duplicate candle timestamp " f"{candle.ts_utc.isoformat()}"
            )

        if not candle.is_closed:
            if self.open_bar_policy == "skip":
                return None
            raise ClosedBarSourceError(
                "closed-bar feed encountered open candle at "
                f"{candle.ts_utc.isoformat()} for dataset {self.dataset_id!r}"
            )

        if self.previous_emitted_ts is not None:
            if candle.ts_utc <= self.previous_emitted_ts:
                raise ClosedBarSourceError(
                    "closed-bar feed candles must be strictly increasing by ts_utc"
                )
            expected_ts = self.previous_emitted_ts + timedelta(seconds=candle.timeframe.seconds())
            if candle.ts_utc != expected_ts:
                raise ClosedBarSourceError(
                    "closed-bar feed continuity gap requires explicit session calendar "
                    f"between {self.previous_emitted_ts.isoformat()} and "
                    f"{candle.ts_utc.isoformat()}"
                )

        step_as_of = closed_bar_as_of(candle)
        series_id = self._series_id(candle)
        step = ClosedBarSourceStep(
            sequence=self.sequence,
            candle=candle,
            source_id=self.source_id,
            source_path=self.source_path,
            dataset_id=self.dataset_id,
            series_id=series_id,
            series_source_id=self.series_source_id or f"{self.source_id}:{self.dataset_id}",
            data_watermark=candle.ts_utc,
            as_of=step_as_of,
        )
        self.seen_closed[key] = candle
        self.previous_emitted_ts = candle.ts_utc
        self.sequence += 1
        return step

    def _validate_identity(self, candle: Candle) -> None:
        _require_utc_datetime(candle.ts_utc, "candle timestamp")
        if self.symbol is None:
            self.symbol = candle.symbol
        elif candle.symbol != self.symbol:
            raise ClosedBarSourceError(
                "closed-bar feed candle symbol "
                f"{candle.symbol!r} does not match feed symbol {self.symbol!r}"
            )
        if self.timeframe is None:
            self.timeframe = candle.timeframe
        elif candle.timeframe != self.timeframe:
            raise ClosedBarSourceError(
                "closed-bar feed candle timeframe "
                f"{candle.timeframe.value!r} does not match feed timeframe "
                f"{self.timeframe.value!r}"
            )

    def _series_id(self, candle: Candle) -> UUID:
        if self.series_id is None:
            self.series_id = uuid5(
                NAMESPACE_URL,
                ":".join([self.source_id, self.dataset_id, candle.symbol, candle.timeframe.value]),
            )
        return self.series_id


def iter_closed_bar_source_steps_from_candles(
    candles: Iterable[Candle],
    *,
    source_id: str,
    dataset_id: str,
    series_id: UUID | None = None,
    series_source_id: str | None = None,
    source_path: Path | None = None,
    open_bar_policy: ClosedBarFailurePolicy = "fail",
    duplicate_policy: ClosedBarFailurePolicy = "fail",
) -> Iterator[ClosedBarSourceStep]:
    """Convert an iterator-style candle feed into source-visible closed-bar steps.

    The helper is intentionally metadata-light for future recorded-live or
    realtime adapters that can already produce normalized ``Candle`` values.
    It emits only accepted closed bars, so skipped forming updates do not
    advance the runner sequence.
    """

    emitter = _ClosedBarStepEmitter(
        source_id=source_id,
        source_path=source_path,
        dataset_id=dataset_id,
        series_id=series_id,
        series_source_id=series_source_id,
        open_bar_policy=open_bar_policy,
        duplicate_policy=duplicate_policy,
    )
    for candle in candles:
        step = emitter.emit(candle)
        if step is not None:
            yield step


async def async_iter_closed_bar_source_steps_from_candles(
    candles: AsyncIterable[Candle],
    *,
    source_id: str,
    dataset_id: str,
    series_id: UUID | None = None,
    series_source_id: str | None = None,
    source_path: Path | None = None,
    open_bar_policy: ClosedBarFailurePolicy = "fail",
    duplicate_policy: ClosedBarFailurePolicy = "fail",
) -> AsyncIterator[ClosedBarSourceStep]:
    """Async variant of ``iter_closed_bar_source_steps_from_candles``."""

    emitter = _ClosedBarStepEmitter(
        source_id=source_id,
        source_path=source_path,
        dataset_id=dataset_id,
        series_id=series_id,
        series_source_id=series_source_id,
        open_bar_policy=open_bar_policy,
        duplicate_policy=duplicate_policy,
    )
    async for candle in candles:
        step = emitter.emit(candle)
        if step is not None:
            yield step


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
    "async_iter_closed_bar_source_steps_from_candles",
    "closed_bar_as_of",
    "iter_closed_bar_source_steps_from_candles",
]
