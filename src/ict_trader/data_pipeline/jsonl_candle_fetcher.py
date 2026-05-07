"""JSONL-backed :class:`CandleRangeFetcher` for the daemon's replay path.

Per ``docs/m2/cli_layer_contract.md`` §1.2.11 the daemon must drive the
same :class:`BarPipelineRunner` from either the live broker WS feed or a
recorded-live capture file. The PG-backed
:class:`MarketDataCandlesRepo` already satisfies the
:class:`CandleRangeFetcher` Protocol for the Postgres path; the daemon's
``--replay`` flag accepts a JSONL capture file directly so a fresh
session can be replayed without first importing it into PG (the
``replay-import`` CLI handles the durable case).

The fetcher reads a JSONL fixture written by :mod:`capture.jsonl_io`,
slices to the requested ``[start, end)`` half-open range (matching the
:class:`RecordedLiveCandleSource` adapter that adds 1µs to ``end_ts``),
filters by ``source_id`` when provided, and returns a list of
:class:`Candle` instances. ``symbol`` / ``timeframe`` filters are also
applied so a multi-symbol fixture (future) does not leak rows.

The fetcher additionally exposes :func:`longest_contiguous_range` so
callers can derive the longest gap-free slice of a fixture file, which
the daemon uses when its replay anchor would otherwise straddle a
session break (the recorded-live source fail-closes on ts gaps).
"""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from pathlib import Path

from .capture.jsonl_io import read_capture_jsonl
from .capture.schema import RecordedLiveCaptureRow
from .models import Candle, Timeframe


@dataclass(frozen=True)
class JsonlCandleFixtureSummary:
    """Summary of a JSONL capture file used for daemon replay anchoring."""

    path: Path
    symbol: str
    timeframe: Timeframe
    source_id: str
    total_rows: int
    first_ts: datetime
    last_ts: datetime
    longest_contiguous_start: datetime
    longest_contiguous_end: datetime
    longest_contiguous_count: int


class JsonlCandleRangeFetcher:
    """Read-only :class:`CandleRangeFetcher` backed by a JSONL capture.

    The full fixture is loaded once at construction (closing the file
    promptly); ``fetch_range`` then filters in memory. The fixtures the
    paper-run daemon consumes top out at ~1.4k rows per session so the
    in-memory cost is negligible compared to the IO simplification.
    """

    def __init__(self, path: Path | str) -> None:
        self._path = Path(path)
        self._rows: tuple[RecordedLiveCaptureRow, ...] = tuple(
            sorted(
                read_capture_jsonl(self._path),
                key=lambda row: row.ts_utc,
            )
        )
        if not self._rows:
            raise ValueError(
                f"jsonl capture {self._path} has no rows; refusing to wire as a bar source"
            )

    @property
    def path(self) -> Path:
        return self._path

    @property
    def rows(self) -> tuple[RecordedLiveCaptureRow, ...]:
        return self._rows

    def summary(self) -> JsonlCandleFixtureSummary:
        first = self._rows[0]
        last = self._rows[-1]
        contiguous_start, contiguous_end, contiguous_count = self.longest_contiguous_range()
        return JsonlCandleFixtureSummary(
            path=self._path,
            symbol=first.symbol,
            timeframe=first.timeframe,
            source_id=first.source_id,
            total_rows=len(self._rows),
            first_ts=first.ts_utc,
            last_ts=last.ts_utc,
            longest_contiguous_start=contiguous_start,
            longest_contiguous_end=contiguous_end,
            longest_contiguous_count=contiguous_count,
        )

    def longest_contiguous_range(self) -> tuple[datetime, datetime, int]:
        """Return ``(start_ts, end_ts, row_count)`` of the longest gap-free run.

        ``RecordedLiveCandleSource`` fail-closes on any ts gap that is
        not exactly one timeframe step; daemon replay therefore anchors
        the runner at the longest contiguous slice in the fixture so the
        ``/health`` watermark advances reliably.
        """

        best_start: datetime | None = None
        best_end: datetime | None = None
        best_count = 0
        run_start = self._rows[0].ts_utc
        run_count = 1
        prev_ts = run_start
        prev_tf_seconds = self._rows[0].timeframe.seconds()
        for row in self._rows[1:]:
            tf_seconds = row.timeframe.seconds()
            expected = prev_ts + timedelta(seconds=prev_tf_seconds)
            if row.timeframe.seconds() != prev_tf_seconds or row.ts_utc != expected:
                if run_count > best_count:
                    best_start = run_start
                    best_end = prev_ts
                    best_count = run_count
                run_start = row.ts_utc
                run_count = 1
            else:
                run_count += 1
            prev_ts = row.ts_utc
            prev_tf_seconds = tf_seconds
        if run_count > best_count:
            best_start = run_start
            best_end = prev_ts
            best_count = run_count
        assert best_start is not None and best_end is not None
        return best_start, best_end, best_count

    async def fetch_range(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]:
        """Return candles in the requested half-open slice ``[start, end)``."""

        return list(self._iter_filtered(symbol, timeframe, start, end, source_id))

    def _iter_filtered(
        self,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None,
    ) -> Iterable[Candle]:
        for row in self._rows:
            if row.symbol != symbol:
                continue
            if row.timeframe != timeframe:
                continue
            if row.ts_utc < start or row.ts_utc >= end:
                continue
            if source_id is not None and row.source_id != source_id:
                continue
            yield _row_to_candle(row, source_path=self._path)


def _row_to_candle(row: RecordedLiveCaptureRow, *, source_path: Path) -> Candle:
    """Convert a :class:`RecordedLiveCaptureRow` into a :class:`Candle`.

    ``Candle.source`` is set to the capture's ``source_id`` so downstream
    attribution stays intact; ``Candle.raw`` carries the capture file
    path + sequence_number so replay debugging can locate the
    originating row.
    """

    return Candle(
        symbol=row.symbol,
        timeframe=row.timeframe,
        ts_utc=row.ts_utc,
        open=row.open,
        high=row.high,
        low=row.low,
        close=row.close,
        volume=row.volume if row.volume is not None else Decimal(0),
        source=row.source_id,
        is_closed=row.is_closed,
        raw={
            "capture_path": str(source_path),
            "capture_sequence_number": row.sequence_number,
            "capture_run_id": row.capture_run_id,
        },
    )


__all__ = [
    "JsonlCandleFixtureSummary",
    "JsonlCandleRangeFetcher",
]
