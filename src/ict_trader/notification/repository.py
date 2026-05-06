"""Internal PG repo for the notification queue.

Per ``docs/m2/notification_layer_contract.md`` §9.1 this module is
explicitly *internal* — callers consume :class:`NotificationClient` /
:class:`PgQueueWorker` and never reach the repo / ORM directly.

Cross-dialect notes:

- Production runs PostgreSQL: ``INSERT ... ON CONFLICT DO NOTHING
  RETURNING id`` (asyncpg dialect) lets dedup land atomically at the
  DB layer (spec §3.4 / §1.3.6).
- Unit tests use SQLite-in-memory + ``aiosqlite``: SQLite ≥ 3.35 also
  honours ``ON CONFLICT DO NOTHING RETURNING``, so the SQLAlchemy 2
  ``sqlite.insert`` and ``postgresql.insert`` factories produce
  semantically equivalent statements.
- ``SELECT ... FOR UPDATE SKIP LOCKED`` is PostgreSQL-only; on SQLite
  ``with_for_update(skip_locked=True)`` is silently dropped, which is
  fine because the integration suite (per spec §8.3) is the contract
  surface for multi-worker concurrency, not the unit tests.

The notification ORM lives on its own ``DeclarativeBase`` rather than
on the storage layer's shared ``Base``: spec §9.1 forbids touching
``src/ict_trader/storage/`` (and the matching ``test_metadata_lists_all_six_tables``
asserts on an exact 6-table set), so a sibling metadata keeps the
boundary clean while still being trivially mountable via
``NotificationBase.metadata.create_all`` in test fixtures.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Sequence
from typing import Any

from sqlalchemy import (
    DateTime,
    Index,
    Integer,
    String,
    Text,
    delete,
    func,
    select,
    update,
)
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.engine import Dialect
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column

from ict_trader.notification.types import (
    NotificationMessage,
    NotificationStatus,
    NotificationUrgency,
)
from ict_trader.storage.models._compat import GUID, JSONB_VARIANT

__all__ = [
    "NotificationBase",
    "NotificationQueueORM",
    "NotificationQueueRepo",
]


class NotificationBase(DeclarativeBase):
    """Notification-layer-private declarative base.

    Kept separate from ``ict_trader.storage.models.Base`` per spec §9.1
    write-domain rules (storage module is read-only for this issue).
    """


class NotificationQueueORM(NotificationBase):
    """ORM mapping for the ``notification_queue`` table (migration 0005)."""

    __tablename__ = "notification_queue"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    event_kind: Mapped[str] = mapped_column(Text, nullable=False)
    urgency: Mapped[str] = mapped_column(Text, nullable=False)
    channel: Mapped[str] = mapped_column(Text, nullable=False)
    payload: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )
    idempotency_key: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        unique=True,
    )
    occurred_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    enqueued_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    next_retry_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )
    max_retry: Mapped[int] = mapped_column(Integer, nullable=False)
    status: Mapped[str] = mapped_column(
        Text,
        nullable=False,
        default="pending",
        server_default="pending",
    )
    claimed_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    claimed_by: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_error_class: Mapped[str | None] = mapped_column(String, nullable=True)
    last_error_message: Mapped[str | None] = mapped_column(String, nullable=True)
    last_attempted_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )

    __table_args__ = (
        Index(
            "ix_notification_queue_status_next_retry",
            "status",
            "next_retry_at",
        ),
        Index(
            "ix_notification_queue_event_kind_enqueued",
            "event_kind",
            "enqueued_at",
        ),
        Index(
            "ix_notification_queue_status_claimed",
            "status",
            "claimed_at",
        ),
    )


class NotificationQueueRepo:
    """Internal data-access object for ``notification_queue`` rows.

    Not part of the public notification API; consumed only by
    :class:`ict_trader.notification.client.NotificationClient` and
    :class:`ict_trader.notification.worker.PgQueueWorker`.
    """

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_or_dedup(
        self,
        *,
        new_id: uuid.UUID,
        event_kind: str,
        urgency: NotificationUrgency,
        channel: str,
        payload: dict[str, Any],
        idempotency_key: str,
        occurred_at: dt.datetime,
        enqueued_at: dt.datetime,
        next_retry_at: dt.datetime,
        max_retry: int,
    ) -> tuple[uuid.UUID, bool]:
        """Insert a new queue row; on idempotency conflict return existing id.

        Returns ``(notification_id, accepted)`` — ``accepted=True`` if a
        new row was inserted, ``False`` if dedup hit (caller maps that
        to ``NotificationEnqueueResult.dedup=True`` per spec §3.4 step 5).
        """

        dialect_insert = _dialect_insert(self._session.bind.dialect)
        stmt = (
            dialect_insert(NotificationQueueORM)
            .values(
                id=new_id,
                event_kind=event_kind,
                urgency=urgency.value,
                channel=channel,
                payload=dict(payload),
                idempotency_key=idempotency_key,
                occurred_at=occurred_at,
                enqueued_at=enqueued_at,
                next_retry_at=next_retry_at,
                retry_count=0,
                max_retry=max_retry,
                status=NotificationStatus.PENDING.value,
            )
            .on_conflict_do_nothing(index_elements=["idempotency_key"])
            .returning(NotificationQueueORM.id)
        )
        result = await self._session.execute(stmt)
        inserted_id = result.scalar_one_or_none()
        if inserted_id is not None:
            return _coerce_uuid(inserted_id), True

        existing = await self._session.execute(
            select(NotificationQueueORM.id).where(
                NotificationQueueORM.idempotency_key == idempotency_key,
            ),
        )
        existing_id = existing.scalar_one()
        return _coerce_uuid(existing_id), False

    async def get(self, notification_id: uuid.UUID) -> NotificationMessage | None:
        """Return the row for ``notification_id`` or ``None`` if absent."""

        result = await self._session.execute(
            select(NotificationQueueORM).where(
                NotificationQueueORM.id == notification_id,
            ),
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return _row_to_message(row)

    async def claim_batch(
        self,
        *,
        worker_id: str,
        batch_size: int,
        now: dt.datetime,
    ) -> list[NotificationMessage]:
        """Atomically claim up to ``batch_size`` pending rows.

        On PostgreSQL this issues ``SELECT ... FOR UPDATE SKIP LOCKED``
        followed by an ``UPDATE`` flipping ``status`` → ``claimed`` and
        stamping ``claimed_at`` / ``claimed_by``. On SQLite (unit tests)
        ``with_for_update`` is a no-op; the same SQL still works
        sequentially because tests run a single worker.
        """

        select_stmt = (
            select(NotificationQueueORM.id)
            .where(
                NotificationQueueORM.status == NotificationStatus.PENDING.value,
                NotificationQueueORM.next_retry_at <= now,
            )
            .order_by(
                NotificationQueueORM.next_retry_at.asc(),
                NotificationQueueORM.enqueued_at.asc(),
            )
            .limit(batch_size)
            .with_for_update(skip_locked=True)
        )
        select_result = await self._session.execute(select_stmt)
        ids = [_coerce_uuid(row[0]) for row in select_result.all()]
        if not ids:
            return []

        await self._session.execute(
            update(NotificationQueueORM)
            .where(NotificationQueueORM.id.in_(ids))
            .values(
                status=NotificationStatus.CLAIMED.value,
                claimed_at=now,
                claimed_by=worker_id,
            ),
        )
        fetched = await self._session.execute(
            select(NotificationQueueORM)
            .where(NotificationQueueORM.id.in_(ids))
            .order_by(
                NotificationQueueORM.next_retry_at.asc(),
                NotificationQueueORM.enqueued_at.asc(),
            ),
        )
        return [_row_to_message(row) for row in fetched.scalars().all()]

    async def mark_sent(
        self,
        notification_id: uuid.UUID,
        *,
        attempted_at: dt.datetime,
    ) -> None:
        """Flip ``status`` → ``sent`` and clear claim fields."""

        await self._session.execute(
            update(NotificationQueueORM)
            .where(NotificationQueueORM.id == notification_id)
            .values(
                status=NotificationStatus.SENT.value,
                last_attempted_at=attempted_at,
                claimed_at=None,
                claimed_by=None,
                last_error_class=None,
                last_error_message=None,
            ),
        )

    async def mark_pending_for_retry(
        self,
        notification_id: uuid.UUID,
        *,
        retry_count: int,
        next_retry_at: dt.datetime,
        attempted_at: dt.datetime,
        error_class: str | None,
        error_message: str | None,
    ) -> None:
        """Bump retry counter and re-arm ``next_retry_at`` for the next poll."""

        await self._session.execute(
            update(NotificationQueueORM)
            .where(NotificationQueueORM.id == notification_id)
            .values(
                status=NotificationStatus.PENDING.value,
                retry_count=retry_count,
                next_retry_at=next_retry_at,
                last_attempted_at=attempted_at,
                last_error_class=error_class,
                last_error_message=error_message,
                claimed_at=None,
                claimed_by=None,
            ),
        )

    async def delete(self, notification_id: uuid.UUID) -> None:
        """Remove the row (used by the DLQ-transition path)."""

        await self._session.execute(
            delete(NotificationQueueORM).where(
                NotificationQueueORM.id == notification_id,
            ),
        )

    async def count_pending(self) -> int:
        """Return ``COUNT(*) WHERE status='pending'`` for metric Gauges."""

        return await self._count_with_status(NotificationStatus.PENDING)

    async def count_claimed(self) -> int:
        """Return ``COUNT(*) WHERE status='claimed'`` for diagnostics."""

        return await self._count_with_status(NotificationStatus.CLAIMED)

    async def fetch_by_idempotency_key(
        self,
        idempotency_key: str,
    ) -> NotificationMessage | None:
        """Return the row for ``idempotency_key`` or ``None`` if absent."""

        result = await self._session.execute(
            select(NotificationQueueORM).where(
                NotificationQueueORM.idempotency_key == idempotency_key,
            ),
        )
        row = result.scalar_one_or_none()
        if row is None:
            return None
        return _row_to_message(row)

    async def list_pending(
        self,
        *,
        limit: int = 100,
    ) -> Sequence[NotificationMessage]:
        """Return up to ``limit`` pending rows ordered by ``next_retry_at``.

        Diagnostic helper; production callers should always go through
        :meth:`claim_batch` to avoid double-dispatch.
        """

        result = await self._session.execute(
            select(NotificationQueueORM)
            .where(
                NotificationQueueORM.status == NotificationStatus.PENDING.value,
            )
            .order_by(
                NotificationQueueORM.next_retry_at.asc(),
                NotificationQueueORM.enqueued_at.asc(),
            )
            .limit(limit),
        )
        return [_row_to_message(row) for row in result.scalars().all()]

    async def _count_with_status(self, status: NotificationStatus) -> int:
        result = await self._session.execute(
            select(func.count())
            .select_from(NotificationQueueORM)
            .where(NotificationQueueORM.status == status.value),
        )
        scalar = result.scalar_one()
        return int(scalar)


def _dialect_insert(dialect: Dialect) -> Any:
    """Pick the dialect-specific ``insert(...)`` factory.

    Both ``postgresql.insert`` and ``sqlite.insert`` expose
    ``on_conflict_do_nothing`` + ``RETURNING``; the rest of the
    SQLAlchemy generic ``insert`` does not.
    """

    if dialect.name == "postgresql":
        return pg_insert
    if dialect.name == "sqlite":
        return sqlite_insert
    raise NotImplementedError(
        f"notification queue requires PostgreSQL or SQLite dialect "
        f"(got {dialect.name!r}); see notification_layer_contract.md §8",
    )


def _row_to_message(row: NotificationQueueORM) -> NotificationMessage:
    return NotificationMessage(
        id=_coerce_uuid(row.id),
        event_kind=row.event_kind,
        urgency=NotificationUrgency(row.urgency),
        channel=_coerce_channel(row.channel),
        payload=dict(row.payload) if row.payload else {},
        idempotency_key=row.idempotency_key,
        occurred_at=_ensure_utc_aware(row.occurred_at),
        enqueued_at=_ensure_utc_aware(row.enqueued_at),
        next_retry_at=_ensure_utc_aware(row.next_retry_at),
        retry_count=row.retry_count,
        max_retry=row.max_retry,
        status=NotificationStatus(row.status),
        claimed_at=_ensure_utc_aware_optional(row.claimed_at),
        claimed_by=row.claimed_by,
        last_error_class=row.last_error_class,
        last_error_message=row.last_error_message,
        last_attempted_at=_ensure_utc_aware_optional(row.last_attempted_at),
    )


def _coerce_uuid(value: Any) -> uuid.UUID:
    if isinstance(value, uuid.UUID):
        return value
    return uuid.UUID(str(value))


def _coerce_channel(value: str) -> Any:
    """Pydantic validates the ``Literal['feishu']`` constraint downstream."""

    return value


def _ensure_utc_aware(value: dt.datetime) -> dt.datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=dt.UTC)
    return value


def _ensure_utc_aware_optional(value: dt.datetime | None) -> dt.datetime | None:
    return None if value is None else _ensure_utc_aware(value)
