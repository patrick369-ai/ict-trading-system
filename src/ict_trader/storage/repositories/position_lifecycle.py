"""``position_lifecycle`` repo.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §10.2.

Persists ``PositionState`` state-machine transitions as
``PositionLifecycleEvent`` rows (one row per transition).
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.models.position_lifecycle import PositionLifecycleORM
from ict_trader.storage.types import PositionLifecycleEvent, ensure_utc_aware


class PositionLifecycleRepo:
    """Append-only ``position_lifecycle`` repo."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append_transition(self, event: PositionLifecycleEvent) -> None:
        """Insert one lifecycle event."""

        row = PositionLifecycleORM(**self._event_to_row(event))
        self._session.add(row)
        await self._session.flush()

    async def fetch_by_position(
        self,
        position_state_id: UUID,
    ) -> list[PositionLifecycleEvent]:
        """Return all transitions for one ``PositionState`` ordered chronologically."""

        stmt = (
            select(PositionLifecycleORM)
            .where(PositionLifecycleORM.position_state_id == position_state_id)
            .order_by(PositionLifecycleORM.transition_at.asc())
        )
        result = await self._session.execute(stmt)
        return [self._row_to_event(row) for row in result.scalars().all()]

    @staticmethod
    def _event_to_row(event: PositionLifecycleEvent) -> dict[str, Any]:
        return {
            "id": event.id,
            "position_state_id": event.position_state_id,
            "order_intent_id": event.order_intent_id,
            "symbol": event.symbol,
            "from_status": event.from_status,
            "to_status": event.to_status,
            "event_kind": event.event_kind,
            "execution_report_id": event.execution_report_id,
            "realized_pnl_delta": event.realized_pnl_delta,
            "realized_pnl_running": event.realized_pnl_running,
            "transition_at": event.transition_at,
            "notes": dict(event.notes),
        }

    @staticmethod
    def _row_to_event(row: PositionLifecycleORM) -> PositionLifecycleEvent:
        return PositionLifecycleEvent(
            id=row.id,
            position_state_id=row.position_state_id,
            order_intent_id=row.order_intent_id,
            symbol=row.symbol,
            from_status=row.from_status,
            to_status=row.to_status,
            event_kind=row.event_kind,
            execution_report_id=row.execution_report_id,
            realized_pnl_delta=row.realized_pnl_delta,
            realized_pnl_running=row.realized_pnl_running,
            transition_at=ensure_utc_aware(row.transition_at),
            notes=dict(row.notes) if row.notes else {},
        )


__all__ = ["PositionLifecycleRepo"]
