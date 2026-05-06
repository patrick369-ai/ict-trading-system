"""``PgQueueWorker`` — async consumer loop for ``notification_queue``.

Per ``docs/m2/notification_layer_contract.md`` §4.

Lifecycle:

- :meth:`from_config` builds a worker from a validated
  :class:`NotificationConfig`. ``adapter_registry=None`` is allowed and
  triggers :func:`build_adapter_registry`, matching the CLI lifecycle
  wire from ``cli_layer_contract.md`` §3.4 / spec §10.6.
- :meth:`start` spawns the run-forever task (idempotent — repeated
  calls return without spawning a second loop).
- :meth:`shutdown` flips the shutdown event; with ``drain=True`` it
  awaits the in-flight batch dispatch + claim release.

Send-loop semantics (spec §4.7):

- ``OK`` → ``mark_sent`` + audit ``pass``.
- ``TRANSIENT_FAILURE`` and ``retry_count + 1 < max_retry`` →
  ``mark_pending_for_retry`` (bump count, schedule next attempt).
- ``TRANSIENT_FAILURE`` and ``retry_count + 1 >= max_retry`` →
  treat as ``PERMANENT_FAILURE`` (DLQ transition).
- ``PERMANENT_FAILURE`` → INSERT into ``notification_dlq`` + DELETE
  from ``notification_queue`` in one transaction.

Per-row finalization runs in its own transaction so a single bad row
does not roll back the whole batch.
"""

from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import socket
import time
import uuid
from collections.abc import Sequence
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from ict_trader.notification.audit import record_notification_event
from ict_trader.notification.backoff import compute_next_retry_at
from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.channels.registry import (
    ChannelAdapterRegistry,
    build_adapter_registry,
)
from ict_trader.notification.repository import (
    NotificationQueueORM,
    NotificationQueueRepo,
)
from ict_trader.notification.types import (
    NotificationMessage,
)
from ict_trader.storage.db import StorageEngine, transactional_session
from ict_trader.storage.models.notification_dlq import NotificationDLQORM

if TYPE_CHECKING:
    from ict_trader.notification.config import NotificationConfig
    from ict_trader.notification.metrics import NotificationMetrics

__all__ = ["PgQueueWorker"]


_logger = logging.getLogger("ict_trader.notification.worker")
_ERROR_MESSAGE_TRUNCATE = 512
_AUDIT_QUEUE_SUBJECT = "notification_queue"
_AUDIT_DLQ_SUBJECT = "notification_dlq"


class PgQueueWorker:
    """Single async loop that drains ``notification_queue``."""

    def __init__(
        self,
        *,
        storage: StorageEngine,
        config: NotificationConfig,
        adapter_registry: ChannelAdapterRegistry,
        metrics: NotificationMetrics | None = None,
        worker_id: str | None = None,
    ) -> None:
        self._storage = storage
        self._config = config
        self._registry = adapter_registry
        self._metrics = metrics
        self._worker_id = worker_id or _default_worker_id()
        self._shutdown = asyncio.Event()
        self._running = False
        self._task: asyncio.Task[None] | None = None
        self._last_drain_at: datetime | None = None

    @classmethod
    def from_config(
        cls,
        config: NotificationConfig,
        *,
        storage: StorageEngine,
        adapter_registry: ChannelAdapterRegistry | None = None,
        metrics: NotificationMetrics | None = None,
        worker_id: str | None = None,
    ) -> PgQueueWorker:
        """Construct a worker from validated config (spec §4.1 / §10.6).

        Per cross-spec drift §10.6 the registry parameter is optional —
        the CLI lifecycle wire pre-dates ``ChannelAdapterRegistry`` and
        passes only ``config + storage``. ``None`` falls back to
        :func:`build_adapter_registry`.
        """

        registry = adapter_registry or build_adapter_registry(config)
        return cls(
            storage=storage,
            config=config,
            adapter_registry=registry,
            metrics=metrics,
            worker_id=worker_id,
        )

    @property
    def running(self) -> bool:
        return self._running

    @property
    def last_drain_at(self) -> datetime | None:
        return self._last_drain_at

    async def start(self) -> None:
        """Spawn the run-forever task; idempotent."""

        if self._running:
            return
        self._shutdown.clear()
        self._running = True
        if self._metrics is not None:
            self._metrics.set_worker_running(True)
        self._task = asyncio.create_task(self.run_forever())

    async def shutdown(self, *, drain: bool = True, timeout: float = 30.0) -> None:
        """Stop accepting claims; optionally await the in-flight dispatch."""

        self._shutdown.set()
        task = self._task
        if task is None:
            self._running = False
            if self._metrics is not None:
                self._metrics.set_worker_running(False)
            return

        if drain:
            try:
                await asyncio.wait_for(task, timeout=timeout)
            except TimeoutError:
                _logger.warning(
                    "notification_worker_shutdown_timeout",
                    extra={"timeout": timeout},
                )
                task.cancel()
                with contextlib.suppress(asyncio.CancelledError, Exception):
                    await task
        else:
            task.cancel()
            with contextlib.suppress(asyncio.CancelledError, Exception):
                await task

        self._running = False
        self._last_drain_at = datetime.now(UTC)
        if self._metrics is not None:
            self._metrics.set_worker_running(False)

    async def run_forever(self) -> None:
        """Internal claim → dispatch → sleep loop (spec §4.2)."""

        while not self._shutdown.is_set():
            try:
                claimed = await self._claim_batch()
                if not claimed:
                    await self._sleep_for_poll_interval()
                    continue
                await self._dispatch_batch(claimed)
            except asyncio.CancelledError:
                raise
            except Exception as exc:
                _logger.error(
                    "notification_worker_loop_error",
                    extra={
                        "exc_class": type(exc).__name__,
                        "exc": repr(exc)[:_ERROR_MESSAGE_TRUNCATE],
                    },
                )
                await self._sleep_for_poll_interval()

    async def _claim_batch(self) -> list[NotificationMessage]:
        async with transactional_session(self._storage) as session:
            repo = NotificationQueueRepo(session)
            return await repo.claim_batch(
                worker_id=self._worker_id,
                batch_size=self._config.worker.batch_size,
                now=datetime.now(UTC),
            )

    async def _dispatch_batch(self, batch: Sequence[NotificationMessage]) -> None:
        for message in batch:
            adapter = self._registry.get(message.channel)
            outcome_result = await self._invoke_adapter(adapter, message)
            await self._finalize(message, outcome_result)

    async def _invoke_adapter(
        self,
        adapter: NotificationChannelAdapter,
        message: NotificationMessage,
    ) -> SendResult:
        started = time.monotonic()
        try:
            result = await adapter.send(message)
        except Exception as exc:
            _logger.warning(
                "notification_adapter_uncaught_exception",
                extra={
                    "channel": message.channel,
                    "event_kind": message.event_kind,
                    "exc_class": type(exc).__name__,
                },
            )
            result = SendResult(
                outcome=SendOutcome.TRANSIENT_FAILURE,
                error_class=type(exc).__name__,
                error_message=repr(exc)[:_ERROR_MESSAGE_TRUNCATE],
            )
        elapsed = max(0.0, time.monotonic() - started)
        if self._metrics is not None:
            self._metrics.observe_send(
                message,
                outcome=result.outcome.value,
                elapsed_seconds=elapsed,
            )
        return result

    async def _finalize(
        self,
        message: NotificationMessage,
        result: SendResult,
    ) -> None:
        now = datetime.now(UTC)
        outcome = result.outcome

        if outcome is SendOutcome.OK:
            await self._finalize_ok(message, attempted_at=now)
            return

        if outcome is SendOutcome.PERMANENT_FAILURE:
            await self._finalize_dlq(
                message,
                attempted_at=now,
                error_class=result.error_class,
                error_message=result.error_message,
                failure_reason="permanent_failure",
            )
            return

        next_retry_count = message.retry_count + 1
        if next_retry_count >= message.max_retry:
            await self._finalize_dlq(
                message,
                attempted_at=now,
                error_class=result.error_class,
                error_message=result.error_message,
                failure_reason="max_retry_exhausted",
            )
            return

        # ``compute_next_retry_at`` uses the pre-bump count as the table
        # index per spec §4.5 (1st failure → table[0], 2nd → table[1], …).
        next_retry_at = compute_next_retry_at(
            now,
            message.retry_count,
            self._config.worker.backoff_seconds_table,
        )
        await self._finalize_retry(
            message,
            retry_count=next_retry_count,
            attempted_at=now,
            next_retry_at=next_retry_at,
            error_class=result.error_class,
            error_message=result.error_message,
        )

    async def _finalize_ok(
        self,
        message: NotificationMessage,
        *,
        attempted_at: datetime,
    ) -> None:
        async with transactional_session(self._storage) as session:
            repo = NotificationQueueRepo(session)
            await repo.mark_sent(message.id, attempted_at=attempted_at)

        await record_notification_event(
            storage_engine=self._storage,
            subject_kind=_AUDIT_QUEUE_SUBJECT,
            outcome="pass",
            correlation_id=message.id,
            subject_id=message.id,
            context={
                "event_kind": message.event_kind,
                "urgency": message.urgency.value,
                "channel": message.channel,
                "attempt": message.retry_count + 1,
            },
        )

    async def _finalize_retry(
        self,
        message: NotificationMessage,
        *,
        retry_count: int,
        attempted_at: datetime,
        next_retry_at: datetime,
        error_class: str | None,
        error_message: str | None,
    ) -> None:
        truncated_error = (
            error_message[:_ERROR_MESSAGE_TRUNCATE] if error_message else None
        )
        async with transactional_session(self._storage) as session:
            repo = NotificationQueueRepo(session)
            await repo.mark_pending_for_retry(
                message.id,
                retry_count=retry_count,
                next_retry_at=next_retry_at,
                attempted_at=attempted_at,
                error_class=error_class,
                error_message=truncated_error,
            )

        if self._metrics is not None:
            self._metrics.observe_retry(message)

        await record_notification_event(
            storage_engine=self._storage,
            subject_kind=_AUDIT_QUEUE_SUBJECT,
            outcome="fail",
            correlation_id=message.id,
            subject_id=message.id,
            failure_reason="transient_failure",
            context={
                "event_kind": message.event_kind,
                "urgency": message.urgency.value,
                "channel": message.channel,
                "attempt": retry_count,
                "error_class": error_class,
                "error_message": truncated_error,
                "next_retry_at": next_retry_at.isoformat(),
            },
        )

    async def _finalize_dlq(
        self,
        message: NotificationMessage,
        *,
        attempted_at: datetime,
        error_class: str | None,
        error_message: str | None,
        failure_reason: str,
    ) -> None:
        truncated_error = (
            error_message[:_ERROR_MESSAGE_TRUNCATE] if error_message else None
        )
        attempt_count = message.retry_count + 1

        async with transactional_session(self._storage) as session:
            dlq_row = NotificationDLQORM(
                id=uuid.uuid4(),
                event_kind=message.event_kind,
                urgency=message.urgency.value,
                payload=dict(message.payload),
                error_class=error_class,
                error_message=truncated_error,
                attempt_count=attempt_count,
                last_attempted_at=attempted_at,
                enqueued_at=message.enqueued_at,
            )
            session.add(dlq_row)
            repo = NotificationQueueRepo(session)
            await repo.delete(message.id)

        await record_notification_event(
            storage_engine=self._storage,
            subject_kind=_AUDIT_DLQ_SUBJECT,
            outcome="fail",
            correlation_id=message.id,
            subject_id=message.id,
            failure_reason=failure_reason,
            context={
                "event_kind": message.event_kind,
                "urgency": message.urgency.value,
                "channel": message.channel,
                "final_attempt_count": attempt_count,
                "error_class": error_class,
                "error_message": truncated_error,
            },
        )

    async def _sleep_for_poll_interval(self) -> None:
        try:
            await asyncio.wait_for(
                self._shutdown.wait(),
                timeout=self._config.worker.poll_interval_seconds,
            )
        except TimeoutError:
            return


def _default_worker_id() -> str:
    return f"{socket.gethostname()}:{os.getpid()}"


# Re-exported so the worker test fixture can import the ORM symbol via
# ``ict_trader.notification.worker`` without needing to know about the
# storage / notification ORM split.
__all__ = ["NotificationQueueORM", "PgQueueWorker"]
