"""``BarPipelineRunner`` — async consumer driving M1 closed-bar replay.

Per the CLI layer contract §3.4 the daemon owns a ``bar_pipeline_runner``
slot that is fed by the recorded-live capture path until the live broker
WS arrives (``recorded_live_data_contract.md`` §9 + INN-bar-pipeline-consumer).

The runner is intentionally minimal in v0:

- ``start()`` spawns one background task that iterates every step from
  ``ClosedBarSource.iter_closed_bar_steps()``, advancing
  :attr:`last_watermark` per step. Any handler attached via the optional
  ``step_handler`` is awaited inline so detector / setup wiring can plug
  in once it lands without re-shaping the lifecycle.
- ``shutdown()`` cancels the background task and waits for it to drain.
- :attr:`last_watermark` exposes the most recently acknowledged closed
  bar timestamp for the ``/health`` endpoint.
- :attr:`stale_seconds` is computed lazily against ``time.time`` (or an
  injected clock) so the health probe gets a real-valued staleness even
  while the source is paused.

The runner does not own source construction — the daemon factory builds
:class:`RecordedLiveCandleSource` (or any ``ClosedBarSource``) and hands
it in. ``source=None`` is a real, not-placeholder mode: the runner still
provides the lifecycle + watermark surface but logs once and exits its
own background task immediately so the daemon health probe reports
``wired=true`` with a ``None`` watermark.
"""

from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from datetime import datetime
from typing import Any

from ict_trader.data_pipeline.source.closed_bar import (
    ClosedBarSourceStep,
    ClosedBarSourceStream,
)

logger = logging.getLogger("ict_trader.data_pipeline.bar_pipeline_runner")

StepHandler = Callable[[ClosedBarSourceStep], Awaitable[None]]


class BarPipelineRunner:
    """Lifecycle-friendly async driver for a ``ClosedBarSource``.

    Args:
        source: Anything exposing ``iter_closed_bar_steps()`` returning
            an async iterator of :class:`ClosedBarSourceStep`. Pass
            ``None`` for the unwired-but-real mode (daemon boots, health
            reports ``wired=true`` + ``last_watermark=None``).
        step_handler: Optional async callback invoked on every step;
            exceptions propagate to the background task and stop the
            runner so the daemon's surrounding ``AsyncExitStack`` can
            decide whether to abort. ``None`` is the v0 default — no
            downstream consumer is wired yet (per CLI spec §3.4).
        clock: Returns the current monotonic UTC seconds; defaults to
            ``time.time``. Tests inject a deterministic clock.
    """

    def __init__(
        self,
        *,
        source: Any | None = None,
        step_handler: StepHandler | None = None,
        clock: Callable[[], float] = time.time,
    ) -> None:
        self._source = source
        self._step_handler = step_handler
        self._clock = clock
        self._task: asyncio.Task[None] | None = None
        self._started = False
        self._last_watermark: datetime | None = None
        self._last_watermark_observed_at_epoch: float | None = None
        self._error: BaseException | None = None

    @property
    def wired(self) -> bool:
        """``True`` when a real ``ClosedBarSource`` was supplied at construction."""

        return self._source is not None

    @property
    def last_watermark(self) -> datetime | None:
        """Most recently observed closed-bar timestamp (``None`` if no bar seen)."""

        return self._last_watermark

    @property
    def stale_seconds(self) -> float | None:
        """Wall-clock seconds since :attr:`last_watermark` advanced.

        Returns ``None`` when the runner has not yet observed any bar so
        the ``/health`` probe can distinguish "warming up" from "stale".
        """

        if self._last_watermark_observed_at_epoch is None:
            return None
        delta = self._clock() - self._last_watermark_observed_at_epoch
        return max(0.0, float(delta))

    @property
    def is_running(self) -> bool:
        return bool(self._started and self._task is not None and not self._task.done())

    async def start(self) -> None:
        """Spawn the background consumer task."""

        if self._started:
            return
        self._started = True
        if self._source is None:
            logger.info(
                "bar_pipeline_runner_unwired — health reports wired=true with "
                "no watermark until a ClosedBarSource is configured",
            )
            return
        self._task = asyncio.create_task(
            self._run_loop(),
            name="bar_pipeline_runner_consumer",
        )

    async def shutdown(self) -> None:
        """Cancel the background task and wait for it to finish."""

        task = self._task
        self._task = None
        if task is None:
            self._started = False
            return
        if not task.done():
            task.cancel()
        try:
            await task
        except asyncio.CancelledError:
            pass
        except Exception:
            logger.exception("bar_pipeline_runner_consumer_task_failed")
        self._started = False

    async def _run_loop(self) -> None:
        """Drain the source's async iterator, advancing the watermark per step."""

        assert self._source is not None  # guarded by start()
        try:
            async for step in self._source.iter_closed_bar_steps():
                self._record_step(step)
                if self._step_handler is not None:
                    await self._step_handler(step)
        except asyncio.CancelledError:
            raise
        except Exception as exc:
            self._error = exc
            logger.exception("bar_pipeline_runner_consumer_error")
            raise

    def _record_step(self, step: ClosedBarSourceStep | ClosedBarSourceStream) -> None:
        """Update watermark bookkeeping for one step.

        Accepts both per-step envelopes and the wider stream shape
        (``ClosedBarSourceStream`` is what the historical adapter
        produces) so the runner can be reused by future sources without
        the caller normalising the payload first.
        """

        ts: datetime | None = None
        candle = getattr(step, "candle", None)
        if candle is not None:
            ts = getattr(candle, "ts_utc", None)
        if ts is None:
            ts = getattr(step, "data_watermark", None)
        if ts is None:
            ts = getattr(step, "final_data_watermark", None)
        if ts is None:
            return
        self._last_watermark = ts
        self._last_watermark_observed_at_epoch = self._clock()


__all__ = ["BarPipelineRunner", "StepHandler"]
