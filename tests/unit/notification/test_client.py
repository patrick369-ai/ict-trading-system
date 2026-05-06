"""``NotificationClient`` enqueue / dedup / failure paths (spec §3.4)."""

from __future__ import annotations

from datetime import UTC, datetime
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from ict_trader.notification.client import NotificationClient
from ict_trader.notification.config import NotificationConfig
from ict_trader.notification.metrics import NotificationMetrics
from ict_trader.notification.repository import NotificationQueueRepo
from ict_trader.notification.types import (
    NotificationEnqueueRequest,
    NotificationStatus,
    NotificationUrgency,
)
from ict_trader.storage.db import transactional_session

_OCCURRED_AT = datetime(2026, 5, 6, 12, 0, tzinfo=UTC)


def _request(idempotency_key: str = "setup_armed:abc") -> NotificationEnqueueRequest:
    return NotificationEnqueueRequest(
        event_kind="setup_armed",
        urgency=NotificationUrgency.WARNING,
        payload={"setup_id": "abc"},
        idempotency_key=idempotency_key,
        occurred_at=_OCCURRED_AT,
    )


@pytest.mark.asyncio
async def test_enqueue_inserts_new_row_and_writes_audit(
    storage_engine: Any,
    notification_config: NotificationConfig,
    isolated_metrics: NotificationMetrics,
) -> None:
    client = NotificationClient(
        storage=storage_engine,
        config=notification_config,
        metrics=isolated_metrics,
    )
    result = await client.enqueue(_request())
    assert result.accepted is True
    assert result.dedup is False
    assert result.failure_reason is None

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        msg = await repo.fetch_by_idempotency_key("setup_armed:abc")
    assert msg is not None
    assert msg.event_kind == "setup_armed"
    assert msg.urgency is NotificationUrgency.WARNING
    assert msg.status is NotificationStatus.PENDING
    assert msg.max_retry == 3  # warning default per fixture


@pytest.mark.asyncio
async def test_second_enqueue_with_same_key_dedups(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    client = NotificationClient(storage=storage_engine, config=notification_config)
    first = await client.enqueue(_request())
    second = await client.enqueue(_request())
    assert first.accepted is True
    assert second.accepted is False
    assert second.dedup is True
    assert second.notification_id == first.notification_id

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        rows = await repo.list_pending(limit=10)
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_enqueue_uses_explicit_max_retry_when_provided(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    client = NotificationClient(storage=storage_engine, config=notification_config)
    request = _request().model_copy(update={"max_retry": 9})
    result = await client.enqueue(request)
    assert result.accepted is True

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        msg = await repo.fetch_by_idempotency_key(request.idempotency_key)
    assert msg is not None
    assert msg.max_retry == 9


@pytest.mark.asyncio
async def test_enqueue_uses_urgency_default_when_max_retry_omitted(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    client = NotificationClient(storage=storage_engine, config=notification_config)
    critical_request = NotificationEnqueueRequest(
        event_kind="position_sl_hit",
        urgency=NotificationUrgency.CRITICAL,
        payload={"position_id": "p1"},
        idempotency_key="position_sl_hit:p1",
        occurred_at=_OCCURRED_AT,
    )
    result = await client.enqueue(critical_request)
    assert result.accepted is True

    async with transactional_session(storage_engine) as session:
        repo = NotificationQueueRepo(session)
        msg = await repo.fetch_by_idempotency_key(critical_request.idempotency_key)
    assert msg is not None
    assert msg.max_retry == 6  # critical default per fixture


@pytest.mark.asyncio
async def test_enqueue_db_error_returns_failure_reason_without_raising(
    storage_engine: Any,
    notification_config: NotificationConfig,
    sqlite_engine: AsyncEngine,
    isolated_metrics: NotificationMetrics,
) -> None:
    """Force the repo INSERT into a SQLAlchemyError path and verify the
    client surfaces ``failure_reason`` rather than raising."""

    await sqlite_engine.dispose()  # subsequent transactions should fail

    client = NotificationClient(
        storage=storage_engine,
        config=notification_config,
        metrics=isolated_metrics,
    )
    result = await client.enqueue(_request())
    assert result.accepted is False
    assert result.dedup is False
    assert result.failure_reason is not None
    assert result.failure_reason.startswith("db_error: ")


@pytest.mark.asyncio
async def test_get_returns_none_for_unknown_id(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    from uuid import uuid4

    client = NotificationClient(storage=storage_engine, config=notification_config)
    assert await client.get(uuid4()) is None


@pytest.mark.asyncio
async def test_aclose_marks_client_closed(
    storage_engine: Any,
    notification_config: NotificationConfig,
) -> None:
    client = NotificationClient(storage=storage_engine, config=notification_config)
    await client.aclose()
    with pytest.raises(RuntimeError, match="closed"):
        await client.enqueue(_request())


@pytest.mark.asyncio
async def test_metrics_observe_enqueue_when_provided(
    storage_engine: Any,
    notification_config: NotificationConfig,
    isolated_metrics: NotificationMetrics,
) -> None:
    client = NotificationClient(
        storage=storage_engine,
        config=notification_config,
        metrics=isolated_metrics,
    )
    await client.enqueue(_request())
    samples = next(iter(isolated_metrics.enqueue_total.collect())).samples
    matched = [s for s in samples if s.name == "notification_enqueue_total"]
    assert any(
        s.labels.get("accepted") == "true" and s.value == 1.0 for s in matched
    )


# Defensive: ``OperationalError`` must keep the contract surface stable
# (the helper makes the test name self-documenting in failure output).
def _operational_error_class() -> type[Exception]:
    return OperationalError
