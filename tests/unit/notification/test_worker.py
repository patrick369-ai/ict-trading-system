"""``PgQueueWorker`` dispatch + finalize paths (spec §4.7).

SQLite cannot exercise ``SELECT ... FOR UPDATE SKIP LOCKED`` semantics
(spec §8.2 disclaimer) — these tests focus on the OK / transient /
permanent finalize SQL and the OK→sent / transient→pending+retry /
permanent→DLQ table moves. Multi-worker concurrency is INN-EXEC-N2's
integration-test responsibility.
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from typing import Any

import pytest
import sqlalchemy as sa

from ict_trader.notification.channels.base import (
    NotificationChannelAdapter,
    SendOutcome,
    SendResult,
)
from ict_trader.notification.channels.registry import ChannelAdapterRegistry
from ict_trader.notification.client import NotificationClient
from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.metrics import NotificationMetrics
from ict_trader.notification.repository import (
    NotificationQueueORM,
    NotificationQueueRepo,
)
from ict_trader.notification.types import (
    NotificationEnqueueRequest,
    NotificationMessage,
    NotificationStatus,
    NotificationUrgency,
)
from ict_trader.notification.worker import PgQueueWorker
from ict_trader.storage.db import transactional_session
from ict_trader.storage.models.notification_dlq import NotificationDLQORM

_OCCURRED_AT = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


class _FakeAdapter:
    def __init__(
        self,
        outcomes: list[SendOutcome] | SendOutcome,
        *,
        error_class: str | None = None,
        error_message: str | None = None,
    ) -> None:
        self.calls: list[NotificationMessage] = []
        self._error_class = error_class
        self._error_message = error_message
        if isinstance(outcomes, SendOutcome):
            self._outcomes: list[SendOutcome] = [outcomes]
        else:
            self._outcomes = list(outcomes)
        self.channel = "feishu"

    async def send(self, message: NotificationMessage) -> SendResult:
        self.calls.append(message)
        outcome = self._outcomes.pop(0) if self._outcomes else SendOutcome.OK
        return SendResult(
            outcome=outcome,
            error_class=self._error_class,
            error_message=self._error_message,
        )

    async def aclose(self) -> None:
        return None


def _registry(adapter: NotificationChannelAdapter) -> ChannelAdapterRegistry:
    registry = ChannelAdapterRegistry()
    registry.register(adapter)
    return registry


async def _enqueue(
    storage_engine: Any,
    config: NotificationConfig,
    *,
    idempotency_key: str = "setup_armed:abc",
    urgency: NotificationUrgency = NotificationUrgency.WARNING,
    max_retry: int | None = None,
) -> NotificationMessage:
    client = NotificationClient(storage=storage_engine, config=config)
    request = NotificationEnqueueRequest(
        event_kind="setup_armed",
        urgency=urgency,
        payload={"setup_id": "abc"},
        idempotency_key=idempotency_key,
        occurred_at=_OCCURRED_AT,
        max_retry=max_retry,
    )
    await client.enqueue(request)
    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        message = await repo.fetch_by_idempotency_key(idempotency_key)
    assert message is not None
    return message


@pytest.mark.asyncio
async def test_dispatch_ok_marks_row_sent(
    storage_engine: Any,
    notification_config: NotificationConfig,
    isolated_metrics: NotificationMetrics,
) -> None:
    message = await _enqueue(storage_engine, notification_config)
    adapter = _FakeAdapter(SendOutcome.OK)
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(adapter),
        metrics=isolated_metrics,
    )
    await worker._dispatch_batch([message])

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        updated = await repo.get(message.id)
    assert updated is not None
    assert updated.status is NotificationStatus.SENT
    assert updated.last_attempted_at is not None
    assert updated.claimed_at is None


@pytest.mark.asyncio
async def test_dispatch_transient_below_max_retry_reschedules(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    message = await _enqueue(storage_engine, notification_config, max_retry=3)
    adapter = _FakeAdapter(
        SendOutcome.TRANSIENT_FAILURE,
        error_class="ReadTimeout",
        error_message="timed out",
    )
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(adapter),
    )
    await worker._dispatch_batch([message])

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        updated = await repo.get(message.id)
    assert updated is not None
    assert updated.status is NotificationStatus.PENDING
    assert updated.retry_count == 1
    assert updated.last_error_class == "ReadTimeout"
    assert updated.next_retry_at > _OCCURRED_AT
    backoff_first = notification_config.worker.backoff_seconds_table[0]
    assert updated.next_retry_at - updated.last_attempted_at <= timedelta(
        seconds=backoff_first + 1,
    )


@pytest.mark.asyncio
async def test_dispatch_transient_at_max_retry_routes_to_dlq(
    storage_engine: Any,
    notification_config: NotificationConfig,
    sqlite_engine: Any,
) -> None:
    message = await _enqueue(storage_engine, notification_config, max_retry=1)
    adapter = _FakeAdapter(
        SendOutcome.TRANSIENT_FAILURE,
        error_class="ReadTimeout",
        error_message="timed out",
    )
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(adapter),
    )
    await worker._dispatch_batch([message])

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        leftover = await repo.get(message.id)
    assert leftover is None

    async with sqlite_engine.connect() as conn:
        result = await conn.execute(
            sa.select(NotificationDLQORM).where(
                NotificationDLQORM.event_kind == "setup_armed",
            ),
        )
        dlq_rows = list(result.mappings())
    assert len(dlq_rows) == 1
    dlq = dlq_rows[0]
    assert dlq["error_class"] == "ReadTimeout"
    assert dlq["urgency"] == "warning"
    assert dlq["attempt_count"] == 1


@pytest.mark.asyncio
async def test_dispatch_permanent_routes_to_dlq(
    storage_engine: Any,
    notification_config: NotificationConfig,
    sqlite_engine: Any,
) -> None:
    message = await _enqueue(storage_engine, notification_config, max_retry=3)
    adapter = _FakeAdapter(
        SendOutcome.PERMANENT_FAILURE,
        error_class="FeishuClientHTTP",
        error_message="HTTP 404",
    )
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(adapter),
    )
    await worker._dispatch_batch([message])

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        leftover = await repo.get(message.id)
    assert leftover is None

    async with sqlite_engine.connect() as conn:
        result = await conn.execute(
            sa.select(NotificationDLQORM).where(
                NotificationDLQORM.event_kind == "setup_armed",
            ),
        )
        dlq_rows = list(result.mappings())
    assert len(dlq_rows) == 1
    assert dlq_rows[0]["error_class"] == "FeishuClientHTTP"


@pytest.mark.asyncio
async def test_uncaught_adapter_exception_is_treated_as_transient(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    class BoomAdapter:
        channel = "feishu"

        async def send(self, message: NotificationMessage) -> SendResult:
            del message
            raise RuntimeError("kaboom")

        async def aclose(self) -> None:
            return None

    message = await _enqueue(storage_engine, notification_config, max_retry=3)
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(BoomAdapter()),
    )
    await worker._dispatch_batch([message])

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        updated = await repo.get(message.id)
    assert updated is not None
    assert updated.retry_count == 1
    assert updated.last_error_class == "RuntimeError"


@pytest.mark.asyncio
async def test_finalize_observes_metrics(
    storage_engine: Any,
    notification_config: NotificationConfig,
    isolated_metrics: NotificationMetrics,
) -> None:
    message = await _enqueue(storage_engine, notification_config)
    adapter = _FakeAdapter(SendOutcome.OK)
    worker = PgQueueWorker(
        storage=storage_engine,
        config=notification_config,
        adapter_registry=_registry(adapter),
        metrics=isolated_metrics,
    )
    await worker._dispatch_batch([message])

    samples = next(iter(isolated_metrics.send_outcome_total.collect())).samples
    ok_samples = [
        s
        for s in samples
        if s.name == "notification_send_outcome_total"
        and s.labels.get("outcome") == "ok"
    ]
    assert ok_samples
    assert any(s.value == 1.0 for s in ok_samples)


@pytest.mark.asyncio
async def test_run_forever_drains_a_single_pending_row(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    """Smoke: full run loop processes a row and exits on shutdown."""

    cfg = notification_config.model_copy(deep=True)
    cfg.worker.poll_interval_seconds = 0.05
    cfg.worker.batch_size = 4

    message = await _enqueue(storage_engine, cfg)
    adapter = _FakeAdapter(SendOutcome.OK)
    worker = PgQueueWorker(
        storage=storage_engine,
        config=cfg,
        adapter_registry=_registry(adapter),
    )
    await worker.start()
    # Poll until the row is marked sent (bounded so the test never hangs).
    import asyncio

    for _ in range(50):
        async with transactional_session(storage_engine) as session:
            repo = NotificationQueueRepo(session)
            updated = await repo.get(message.id)
        if updated is not None and updated.status is NotificationStatus.SENT:
            break
        await asyncio.sleep(0.05)
    await worker.shutdown(drain=True, timeout=2.0)
    assert worker.running is False
    assert updated is not None
    assert updated.status is NotificationStatus.SENT


@pytest.mark.asyncio
async def test_from_config_builds_default_registry_when_none_passed(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    worker = PgQueueWorker.from_config(
        notification_config,
        storage=storage_engine,
    )
    assert worker.running is False
    # The default registry should expose the feishu channel.
    adapter = worker._registry.get("feishu")
    assert adapter.channel == "feishu"


def _payload_columns_match_metadata() -> None:
    """Sanity: ORM model columns we touch in _finalize actually exist."""

    columns = {col.name for col in NotificationQueueORM.__table__.columns}
    for required in (
        "status",
        "retry_count",
        "next_retry_at",
        "last_error_class",
        "last_error_message",
        "last_attempted_at",
        "claimed_at",
        "claimed_by",
    ):
        assert required in columns, required
