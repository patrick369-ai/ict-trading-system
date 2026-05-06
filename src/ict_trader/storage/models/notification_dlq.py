"""``notification_dlq`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.2.

Schema only in v0; the Feishu worker that writes to this table lands with
``INN-notification`` (a separate scope). The schema reservation lives here
so the migration history covers it from day one.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import DateTime, Index, Integer, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class NotificationDLQORM(Base):
    __tablename__ = "notification_dlq"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    event_kind: Mapped[str] = mapped_column(String, nullable=False)
    urgency: Mapped[str] = mapped_column(String, nullable=False)

    payload: Mapped[dict[str, Any]] = mapped_column(JSONB_VARIANT, nullable=False)

    error_class: Mapped[str | None] = mapped_column(String, nullable=True)
    error_message: Mapped[str | None] = mapped_column(String, nullable=True)

    attempt_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default="0",
    )

    last_attempted_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    resolved_at: Mapped[dt.datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    enqueued_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index(
            "ix_notification_dlq_event_kind_enqueued_at",
            "event_kind",
            "enqueued_at",
        ),
        Index(
            "ix_notification_dlq_resolved_at_enqueued_at",
            "resolved_at",
            "enqueued_at",
        ),
    )


__all__ = ["NotificationDLQORM"]
