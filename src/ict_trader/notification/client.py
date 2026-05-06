"""``NotificationClient`` — async producer surface.

Per ``docs/m2/notification_layer_contract.md`` §3.4. The client wraps
the storage engine with an idempotent ``enqueue`` call:

1. Resolve ``max_retry`` (caller override > config default per urgency).
2. Compute ``next_retry_at = max(now, occurred_at + initial_delay_seconds)``.
3. ``INSERT ... ON CONFLICT DO NOTHING RETURNING id`` against the
   ``notification_queue`` table (handled inside :class:`NotificationQueueRepo`).
4. Hit → ``accepted=True`` + audit ``info`` row; conflict → ``accepted=False,
   dedup=True`` (no audit, per spec §3.4 step 5).
5. SQL exception → ``accepted=False, dedup=False, failure_reason="db_error: ..."``;
   the client never raises so callers can fall back to a fail-loud log
   without losing the call site (spec §1.3.4 critical-not-silent rule).
"""

from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from typing import TYPE_CHECKING

from sqlalchemy.exc import SQLAlchemyError

from ict_trader.notification.audit import record_notification_event
from ict_trader.notification.repository import NotificationQueueRepo
from ict_trader.notification.types import (
    NotificationEnqueueRequest,
    NotificationEnqueueResult,
    NotificationMessage,
    NotificationUrgency,
)
from ict_trader.storage.db import StorageEngine, transactional_session

if TYPE_CHECKING:
    from ict_trader.notification.config import NotificationConfig
    from ict_trader.notification.metrics import NotificationMetrics

__all__ = ["NotificationClient"]


_logger = logging.getLogger("ict_trader.notification.client")
_AUDIT_SUBJECT_KIND = "notification_queue"
_FAILURE_REASON_TRUNCATE = 256


class NotificationClient:
    """Async producer + dedup-aware lookup surface."""

    def __init__(
        self,
        *,
        storage: StorageEngine,
        config: NotificationConfig,
        metrics: NotificationMetrics | None = None,
    ) -> None:
        self._storage = storage
        self._config = config
        self._metrics = metrics
        self._closed = False

    async def enqueue(
        self,
        request: NotificationEnqueueRequest,
    ) -> NotificationEnqueueResult:
        """Insert a queue row (or detect dedup) for ``request``."""

        if self._closed:
            raise RuntimeError("NotificationClient is closed")

        max_retry = self._resolve_max_retry(request)
        now = datetime.now(UTC)
        next_retry_at = _compute_next_retry_at(
            now=now,
            occurred_at=request.occurred_at,
            initial_delay_seconds=request.initial_delay_seconds,
        )
        new_id = uuid.uuid4()

        try:
            async with transactional_session(self._storage) as session:
                repo = NotificationQueueRepo(session)
                notification_id, accepted = await repo.insert_or_dedup(
                    new_id=new_id,
                    event_kind=request.event_kind,
                    urgency=request.urgency,
                    channel=request.channel,
                    payload=request.payload,
                    idempotency_key=request.idempotency_key,
                    occurred_at=request.occurred_at,
                    enqueued_at=now,
                    next_retry_at=next_retry_at,
                    max_retry=max_retry,
                )
        except SQLAlchemyError as exc:
            _logger.warning(
                "notification_enqueue_db_error",
                extra={
                    "event_kind": request.event_kind,
                    "urgency": request.urgency.value,
                    "exc_class": type(exc).__name__,
                },
            )
            failure_result = NotificationEnqueueResult(
                notification_id=new_id,
                accepted=False,
                dedup=False,
                failure_reason=f"db_error: {type(exc).__name__}"[:_FAILURE_REASON_TRUNCATE],
            )
            self._observe_enqueue(request, failure_result)
            return failure_result

        result = NotificationEnqueueResult(
            notification_id=notification_id,
            accepted=accepted,
            dedup=not accepted,
        )
        self._observe_enqueue(request, result)

        if accepted:
            await record_notification_event(
                storage_engine=self._storage,
                subject_kind=_AUDIT_SUBJECT_KIND,
                outcome="info",
                correlation_id=notification_id,
                subject_id=notification_id,
                context={
                    "event_kind": request.event_kind,
                    "urgency": request.urgency.value,
                    "channel": request.channel,
                    "accepted": True,
                    "dedup": False,
                },
            )

        return result

    async def get(self, notification_id: uuid.UUID) -> NotificationMessage | None:
        """Read one row by id (diagnostic / runbook helper)."""

        async with transactional_session(self._storage) as session:
            repo = NotificationQueueRepo(session)
            return await repo.get(notification_id)

    async def aclose(self) -> None:
        """Mark the client closed; storage engine lifecycle is owned elsewhere."""

        self._closed = True

    # ------------------------------------------------------------------

    def _resolve_max_retry(self, request: NotificationEnqueueRequest) -> int:
        if request.max_retry is not None:
            return request.max_retry
        urgency: NotificationUrgency = request.urgency
        defaults = self._config.defaults.max_retry_by_urgency
        return defaults[urgency]

    def _observe_enqueue(
        self,
        request: NotificationEnqueueRequest,
        result: NotificationEnqueueResult,
    ) -> None:
        if self._metrics is None:
            return
        self._metrics.observe_enqueue(
            request_event_kind=request.event_kind,
            urgency=request.urgency,
            result=result,
        )


def _compute_next_retry_at(
    *,
    now: datetime,
    occurred_at: datetime,
    initial_delay_seconds: float,
) -> datetime:
    from datetime import timedelta

    earliest = occurred_at + timedelta(seconds=initial_delay_seconds)
    return max(now, earliest)
