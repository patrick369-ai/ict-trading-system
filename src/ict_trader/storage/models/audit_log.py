"""``audit_log`` ORM model.

Schema spec: ``docs/m2/storage_layer_contract.md`` §2.2.

Cross-stage decision trace + JSONB ``context``. Per spec invariant 5,
``context`` carries semi-structured trace, not whole contract entities.
"""

from __future__ import annotations

import datetime as dt
import uuid
from typing import Any

from sqlalchemy import DateTime, Index, String, func
from sqlalchemy.orm import Mapped, mapped_column

from ict_trader.storage.models._compat import GUID, JSONB_VARIANT
from ict_trader.storage.models.base import Base


class AuditLogORM(Base):
    __tablename__ = "audit_log"

    id: Mapped[uuid.UUID] = mapped_column(GUID(), primary_key=True)
    stage: Mapped[str] = mapped_column(String, nullable=False)
    subject_kind: Mapped[str] = mapped_column(String, nullable=False)
    subject_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    outcome: Mapped[str] = mapped_column(String, nullable=False)
    failure_reason: Mapped[str | None] = mapped_column(String, nullable=True)

    context: Mapped[dict[str, Any]] = mapped_column(
        JSONB_VARIANT,
        nullable=False,
        default=dict,
        server_default="{}",
    )

    correlation_id: Mapped[uuid.UUID | None] = mapped_column(GUID(), nullable=True)

    recorded_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
    )

    inserted_at: Mapped[dt.datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    __table_args__ = (
        Index("ix_audit_log_stage_recorded_at", "stage", "recorded_at"),
        Index("ix_audit_log_subject_id", "subject_id"),
        Index("ix_audit_log_correlation_id", "correlation_id"),
    )


__all__ = ["AuditLogORM"]
