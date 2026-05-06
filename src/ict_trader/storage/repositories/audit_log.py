"""``audit_log`` repo.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §10.2.

Cross-stage decision trace store. ``context`` is JSONB-backed
semi-structured trace; per spec invariant 5 callers MUST NOT pack whole
contract entities into it (use specific fields / refs instead).
"""

from __future__ import annotations

from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.models.audit_log import AuditLogORM
from ict_trader.storage.types import AuditLogEntry, ensure_utc_aware


class AuditLogRepo:
    """Append-only ``audit_log`` repo with stage / correlation queries."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, entry: AuditLogEntry) -> None:
        """Insert one audit row."""

        row = AuditLogORM(**self._entry_to_row(entry))
        self._session.add(row)
        await self._session.flush()

    async def fetch_by_correlation(
        self,
        correlation_id: UUID,
    ) -> list[AuditLogEntry]:
        """Return all entries sharing one ``correlation_id`` (chronological)."""

        stmt = (
            select(AuditLogORM)
            .where(AuditLogORM.correlation_id == correlation_id)
            .order_by(AuditLogORM.recorded_at.asc())
        )
        result = await self._session.execute(stmt)
        return [self._row_to_entry(row) for row in result.scalars().all()]

    async def fetch_by_stage(
        self,
        stage: str,
        *,
        since: datetime,
        limit: int = 100,
    ) -> list[AuditLogEntry]:
        """Return entries for one stage with ``recorded_at >= since`` (newest first)."""

        if limit <= 0:
            return []
        stmt = (
            select(AuditLogORM)
            .where(
                AuditLogORM.stage == stage,
                AuditLogORM.recorded_at >= since,
            )
            .order_by(AuditLogORM.recorded_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._row_to_entry(row) for row in result.scalars().all()]

    @staticmethod
    def _entry_to_row(entry: AuditLogEntry) -> dict[str, Any]:
        return {
            "id": entry.id,
            "stage": entry.stage,
            "subject_kind": entry.subject_kind,
            "subject_id": entry.subject_id,
            "outcome": entry.outcome,
            "failure_reason": entry.failure_reason,
            "context": dict(entry.context),
            "correlation_id": entry.correlation_id,
            "recorded_at": entry.recorded_at,
        }

    @staticmethod
    def _row_to_entry(row: AuditLogORM) -> AuditLogEntry:
        return AuditLogEntry(
            id=row.id,
            stage=row.stage,
            subject_kind=row.subject_kind,
            subject_id=row.subject_id,
            outcome=row.outcome,
            failure_reason=row.failure_reason,
            context=dict(row.context) if row.context else {},
            correlation_id=row.correlation_id,
            recorded_at=ensure_utc_aware(row.recorded_at),
        )


__all__ = ["AuditLogRepo"]
