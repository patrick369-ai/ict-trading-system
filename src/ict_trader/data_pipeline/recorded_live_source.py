"""Recorded-live replay candle source — INN-181 RL3 of M2 Stream A.

Per ``docs/m2/recorded_live_data_contract.md`` §4 / §5 / §9 + INN-154
``broker_adapter_scope_v1.md`` §5: this module owns the replay-side
candle source that reads already-imported closed bars out of the
``market_data_candles`` hypertable (or any
:class:`CandleRangeFetcher`-conforming repo) and yields
:class:`ClosedBarSourceStep` envelopes that plug straight into
``M1BarDrivenRunner.run_pseudo_live_async`` via the existing
``async_m1_closed_bar_inputs_from_source_steps`` adapter.

The five public surfaces:

- :class:`RecordedLiveReplayConfig` — frozen ``(source_id, symbol,
  timeframe, [start_ts, end_ts], pacing, capture_run_id?)`` parameter
  bundle (§4.1).
- :class:`RecordedLivePacing` union — ``RealTimePacing`` /
  ``AcceleratedPacing(accel_factor)`` / ``AsFastAsPossiblePacing`` (§4.2).
- :class:`PacingClock` Protocol + :class:`RealPacingClock` — monotonic
  clock + async sleep abstraction so unit tests can drive deterministic
  pacing without real wall-clock waits (§4.6).
- :class:`ReplayControl` — asyncio Event-driven pause / cancel +
  fast-forward signal (§4.5).
- :class:`RecordedLiveCandleSource` — frozen dataclass implementing
  ``iter_closed_bar_steps`` and conforming to :class:`ClosedBarSource`
  (§9.2). One ``async for step in source.iter_closed_bar_steps()``
  yields the slice in PG ``ts_utc ASC`` order, advancing
  ``data_watermark`` per bar so consumers cannot see future bars
  through metadata.

Same-source invariant (broker-spec §1.3.8): the per-bar
:class:`ClosedBarSourceStep` envelope produced for a given
``(source_id, symbol, timeframe, start_ts, end_ts, capture_run_id)`` is
byte-identical across the three pacing modes — only wall-clock differs.
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import AsyncIterator
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import NAMESPACE_URL, UUID, uuid5

from .models import Candle, Timeframe
from .source.base import DataSourceDataError
from .source.closed_bar import ClosedBarSourceStep, closed_bar_as_of


class RecordedLiveDataError(DataSourceDataError):
    """Raised when recorded-live replay cannot emit a closed-bar step.

    Carries the ``[data]`` prefix per :class:`DataSourceDataError`
    convention so caller stages can distinguish data-side fail-closed
    from broker / execution failures.
    """

    def __init__(self, message: str) -> None:
        if not message.startswith("[data]"):
            message = f"[data] {message}"
        super().__init__(message)


# ---------------------------------------------------------------------------
# Pacing
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RealTimePacing:
    """Throttle each bar to the original wall-clock gap (1m bar = 60s sleep)."""


@dataclass(frozen=True)
class AcceleratedPacing:
    """Throttle to ``original_gap / accel_factor`` (e.g. ``60`` = 60x replay)."""

    accel_factor: Decimal

    def __post_init__(self) -> None:
        if self.accel_factor <= 0:
            raise RecordedLiveDataError(
                f"AcceleratedPacing accel_factor must be > 0 (got {self.accel_factor})"
            )


@dataclass(frozen=True)
class AsFastAsPossiblePacing:
    """No sleep — equivalent to ``LocalHistoricalBarStream`` replay speed."""


RecordedLivePacing = RealTimePacing | AcceleratedPacing | AsFastAsPossiblePacing


@runtime_checkable
class PacingClock(Protocol):
    """Monotonic clock + async sleep abstraction for deterministic pacing tests."""

    def monotonic(self) -> float: ...

    async def sleep(self, seconds: float) -> None: ...


class RealPacingClock:
    """Default :class:`PacingClock` backed by ``time.monotonic`` + ``asyncio.sleep``."""

    def monotonic(self) -> float:
        return time.monotonic()

    async def sleep(self, seconds: float) -> None:
        if seconds <= 0:
            return
        await asyncio.sleep(seconds)


# ---------------------------------------------------------------------------
# Replay control signals
# ---------------------------------------------------------------------------


@dataclass
class ReplayControl:
    """Replay control signals — pause / cancel / fast-forward (§4.5).

    The source checks ``cancel_event`` / ``pause_event`` at every bar
    boundary. ``fast_forward_to`` is a one-way ratchet: setting an
    earlier value than the current threshold raises.
    """

    pause_event: asyncio.Event = field(default_factory=asyncio.Event)
    cancel_event: asyncio.Event = field(default_factory=asyncio.Event)
    fast_forward_to: datetime | None = None

    def set_fast_forward(self, ts_utc: datetime) -> None:
        """Set ``fast_forward_to`` — must be UTC and monotonic-increasing."""

        if ts_utc.tzinfo is None or ts_utc.utcoffset() != timedelta(0):
            raise RecordedLiveDataError(
                "fast_forward_to must be timezone-aware UTC"
            )
        if self.fast_forward_to is not None and ts_utc < self.fast_forward_to:
            raise RecordedLiveDataError(
                "fast_forward_to cannot move backwards: "
                f"{ts_utc.isoformat()} < {self.fast_forward_to.isoformat()}"
            )
        self.fast_forward_to = ts_utc


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordedLiveReplayConfig:
    """Frozen replay parameter bundle (§4.1).

    ``start_ts`` / ``end_ts`` are inclusive; both must be timezone-aware
    UTC. ``capture_run_id`` is an optional filter when the same
    ``(source_id, symbol, timeframe)`` covers multiple capture runs and
    the caller wants to replay one specific run.
    """

    source_id: str
    symbol: str
    timeframe: Timeframe
    start_ts: datetime
    end_ts: datetime
    pacing: RecordedLivePacing
    capture_run_id: str | None = None

    def __post_init__(self) -> None:
        if not self.source_id.strip():
            raise RecordedLiveDataError("source_id is required")
        if not self.symbol.strip():
            raise RecordedLiveDataError("symbol is required")
        for label, value in (("start_ts", self.start_ts), ("end_ts", self.end_ts)):
            if value.tzinfo is None or value.utcoffset() != timedelta(0):
                raise RecordedLiveDataError(
                    f"{label} must be timezone-aware UTC"
                )
        if self.start_ts > self.end_ts:
            raise RecordedLiveDataError(
                f"start_ts {self.start_ts.isoformat()} cannot be after end_ts "
                f"{self.end_ts.isoformat()}"
            )


# ---------------------------------------------------------------------------
# Repo Protocol — keeps the source decoupled from MarketDataCandlesRepo
# ---------------------------------------------------------------------------


@runtime_checkable
class CandleRangeFetcher(Protocol):
    """Read-only candle slice fetcher — structural Protocol that
    :class:`ict_trader.storage.repositories.MarketDataCandlesRepo`
    already satisfies.

    Declared here so unit tests can stand up an in-memory fake without
    touching PostgreSQL, and so the source has zero compile-time
    dependency on the storage package.
    """

    async def fetch_range(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]: ...


# ---------------------------------------------------------------------------
# ClosedBarSource Protocol — broker-spec §9.2 / §5.2
# ---------------------------------------------------------------------------


@runtime_checkable
class ClosedBarSource(Protocol):
    """Source abstraction — yields contract-visible closed-bar steps.

    Per ``recorded_live_data_contract.md`` §9.2 +
    ``broker_adapter_scope_v1.md`` §5.2: the unique consumer-side entry
    point for any candle source (local-historical, recorded-live,
    future live broker WS). Consumer code (``M1BarDrivenRunner`` /
    paper-sim / setup engine) MUST NOT type-narrow against the concrete
    implementation — only ``iter_closed_bar_steps()`` is contract.
    """

    def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]: ...


# ---------------------------------------------------------------------------
# RecordedLiveCandleSource
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class RecordedLiveCandleSource:
    """Replay one PG-backed capture slice as ``ClosedBarSourceStep`` stream.

    Same envelope shape as :class:`LocalHistoricalReplayBar` so the
    existing ``async_m1_closed_bar_inputs_from_source_steps`` adapter in
    ``replay/closed_bar_adapter.py`` plugs in unchanged. The source is
    PG-backed and read-only; replay does not write back to
    ``market_data_candles`` (single-direction data flow per spec §1.3.7).
    """

    config: RecordedLiveReplayConfig
    candles_repo: CandleRangeFetcher
    pacing_clock: PacingClock = field(default_factory=RealPacingClock)
    control: ReplayControl | None = None

    async def iter_closed_bar_steps(self) -> AsyncIterator[ClosedBarSourceStep]:
        """Yield closed-bar steps for the configured slice with pacing applied.

        Fail-closed cases (§4.4):

        - DB connection / query error → :class:`RecordedLiveDataError`
        - 0-row range → :class:`RecordedLiveDataError`
        - ts gap → :class:`RecordedLiveDataError`
        - cancel event mid-replay → graceful stop
        - symbol / timeframe mismatch in fetched rows → :class:`RecordedLiveDataError`
        """

        candles = await self._fetch_candles()
        self._validate_continuity(candles)

        dataset_id, series_id, series_source_id = self._identifiers()

        wall_anchor_monotonic = self.pacing_clock.monotonic()
        wall_anchor_bar_ts: datetime | None = None
        for sequence, candle in enumerate(candles):
            if self.control is not None and self.control.cancel_event.is_set():
                return

            if self.control is not None:
                while self.control.pause_event.is_set():
                    if self.control.cancel_event.is_set():
                        return
                    await self.pacing_clock.sleep(0.01)

            if self._fast_forward_skip(candle):
                wall_anchor_bar_ts = None
                wall_anchor_monotonic = self.pacing_clock.monotonic()
                continue

            wall_anchor_monotonic, wall_anchor_bar_ts = await self._apply_pacing(
                candle=candle,
                wall_anchor_monotonic=wall_anchor_monotonic,
                wall_anchor_bar_ts=wall_anchor_bar_ts,
            )

            yield ClosedBarSourceStep(
                sequence=sequence,
                candle=candle,
                source_id=self.config.source_id,
                source_path=None,
                dataset_id=dataset_id,
                series_id=series_id,
                series_source_id=series_source_id,
                data_watermark=candle.ts_utc,
                as_of=closed_bar_as_of(candle),
            )

    async def _fetch_candles(self) -> list[Candle]:
        try:
            candles = await self.candles_repo.fetch_range(
                symbol=self.config.symbol,
                timeframe=self.config.timeframe,
                start=self.config.start_ts,
                end=self.config.end_ts + timedelta(microseconds=1),
                source_id=self.config.source_id,
            )
        except RecordedLiveDataError:
            raise
        except Exception as exc:
            raise RecordedLiveDataError(
                f"recorded-live repo fetch failed: {exc}"
            ) from exc

        if not candles:
            raise RecordedLiveDataError(
                "recorded-live capture not found for "
                f"({self.config.source_id!r}, {self.config.symbol!r}, "
                f"{self.config.timeframe.value!r}) in range "
                f"[{self.config.start_ts.isoformat()}, "
                f"{self.config.end_ts.isoformat()}]"
            )
        return candles

    def _validate_continuity(self, candles: list[Candle]) -> None:
        timeframe_seconds = self.config.timeframe.seconds()
        previous_ts: datetime | None = None
        for candle in candles:
            if candle.symbol != self.config.symbol:
                raise RecordedLiveDataError(
                    "recorded-live candle symbol "
                    f"{candle.symbol!r} does not match config symbol "
                    f"{self.config.symbol!r}"
                )
            if candle.timeframe != self.config.timeframe:
                raise RecordedLiveDataError(
                    "recorded-live candle timeframe "
                    f"{candle.timeframe.value!r} does not match config "
                    f"timeframe {self.config.timeframe.value!r}"
                )
            if previous_ts is not None:
                if candle.ts_utc <= previous_ts:
                    raise RecordedLiveDataError(
                        "recorded-live candles must be strictly increasing "
                        f"by ts_utc; got {candle.ts_utc.isoformat()} after "
                        f"{previous_ts.isoformat()}"
                    )
                expected_ts = previous_ts + timedelta(seconds=timeframe_seconds)
                if candle.ts_utc != expected_ts:
                    raise RecordedLiveDataError(
                        "recorded-live ts gap requires explicit session "
                        "calendar between "
                        f"{previous_ts.isoformat()} and "
                        f"{candle.ts_utc.isoformat()}"
                    )
            previous_ts = candle.ts_utc

    def _identifiers(self) -> tuple[str, UUID, str]:
        capture_token = self.config.capture_run_id or "all"
        dataset_id = (
            f"{self.config.source_id}:{self.config.symbol}:"
            f"{self.config.timeframe.value}:{capture_token}"
        )
        series_id = uuid5(
            NAMESPACE_URL,
            ":".join(
                [
                    self.config.source_id,
                    dataset_id,
                    self.config.symbol,
                    self.config.timeframe.value,
                ]
            ),
        )
        series_source_id = f"{self.config.source_id}:{capture_token}"
        return dataset_id, series_id, series_source_id

    def _fast_forward_skip(self, candle: Candle) -> bool:
        if self.control is None or self.control.fast_forward_to is None:
            return False
        return candle.ts_utc < self.control.fast_forward_to

    async def _apply_pacing(
        self,
        *,
        candle: Candle,
        wall_anchor_monotonic: float,
        wall_anchor_bar_ts: datetime | None,
    ) -> tuple[float, datetime]:
        if isinstance(self.config.pacing, AsFastAsPossiblePacing):
            anchor_ts = wall_anchor_bar_ts or candle.ts_utc
            return wall_anchor_monotonic, anchor_ts

        if wall_anchor_bar_ts is None:
            return self.pacing_clock.monotonic(), candle.ts_utc

        elapsed_replay_seconds = (candle.ts_utc - wall_anchor_bar_ts).total_seconds()
        if isinstance(self.config.pacing, AcceleratedPacing):
            elapsed_replay_seconds = elapsed_replay_seconds / float(
                self.config.pacing.accel_factor
            )

        target_monotonic = wall_anchor_monotonic + elapsed_replay_seconds
        sleep_s = target_monotonic - self.pacing_clock.monotonic()
        if sleep_s > 0:
            await self.pacing_clock.sleep(sleep_s)
        return wall_anchor_monotonic, wall_anchor_bar_ts


def build_recorded_live_source(
    *,
    config: RecordedLiveReplayConfig,
    candles_repo: CandleRangeFetcher,
    pacing_clock: PacingClock | None = None,
    control: ReplayControl | None = None,
) -> RecordedLiveCandleSource:
    """Stable factory per ``recorded_live_data_contract.md`` §5.

    CLI / runner glue uses this so future call-site refactors don't
    break the public surface; the constructor is private to the
    dataclass.
    """

    return RecordedLiveCandleSource(
        config=config,
        candles_repo=candles_repo,
        pacing_clock=pacing_clock if pacing_clock is not None else RealPacingClock(),
        control=control,
    )


__all__ = [
    "AcceleratedPacing",
    "AsFastAsPossiblePacing",
    "CandleRangeFetcher",
    "ClosedBarSource",
    "PacingClock",
    "RealPacingClock",
    "RealTimePacing",
    "RecordedLiveCandleSource",
    "RecordedLiveDataError",
    "RecordedLivePacing",
    "RecordedLiveReplayConfig",
    "ReplayControl",
    "build_recorded_live_source",
]
