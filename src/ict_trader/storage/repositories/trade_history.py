"""``trade_history`` repo.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §10.2.

Persists every entry / exit ``ExecutionReport`` (one row per report).
Round-trips ``triggered_by`` / ``raw_ref`` ``EntityRef`` objects through
the JSONB columns so exit-phase consumers see the same evidence pointer
they supplied at write time.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import OrderSide
from ict_trader.storage.models.trade_history import TradeHistoryORM
from ict_trader.storage.types import ensure_utc_aware


class TradeHistoryRepo:
    """Append-only execution-report archive."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def append(self, report: ExecutionReport) -> None:
        """Insert one ``ExecutionReport`` row."""

        row = TradeHistoryORM(**self._report_to_row(report))
        self._session.add(row)
        await self._session.flush()

    async def fetch_by_order_intent(
        self,
        order_intent_id: UUID,
    ) -> list[ExecutionReport]:
        """Return all reports for one ``OrderIntent`` ordered by ``reported_at``."""

        stmt = (
            select(TradeHistoryORM)
            .where(TradeHistoryORM.order_intent_id == order_intent_id)
            .order_by(TradeHistoryORM.reported_at.asc())
        )
        result = await self._session.execute(stmt)
        return [self._row_to_report(row) for row in result.scalars().all()]

    async def fetch_recent(
        self,
        *,
        symbol: str,
        limit: int = 100,
    ) -> list[ExecutionReport]:
        """Return the most recent reports for one symbol (newest first)."""

        if limit <= 0:
            return []
        stmt = (
            select(TradeHistoryORM)
            .where(TradeHistoryORM.symbol == symbol)
            .order_by(TradeHistoryORM.reported_at.desc())
            .limit(limit)
        )
        result = await self._session.execute(stmt)
        return [self._row_to_report(row) for row in result.scalars().all()]

    @staticmethod
    def _report_to_row(report: ExecutionReport) -> dict[str, Any]:
        return {
            "id": report.id,
            "order_intent_id": report.order_intent_id,
            "symbol": report.symbol,
            "side": report.side.value,
            "intent_phase": report.intent_phase.value,
            "status": report.status.value,
            "source": report.source.value,
            "exit_reason": (
                report.exit_reason.value if report.exit_reason is not None else None
            ),
            "triggered_by": (
                _entity_ref_to_dict(report.triggered_by)
                if report.triggered_by is not None
                else None
            ),
            "reported_at": report.reported_at,
            "filled_at": report.filled_at,
            "filled_quantity": report.filled_quantity,
            "avg_fill_price": report.avg_fill_price,
            "fees": report.fees,
            "slippage": report.slippage,
            "rejection_reasons": list(report.rejection_reasons),
            "raw_ref": (
                _entity_ref_to_dict(report.raw_ref)
                if report.raw_ref is not None
                else None
            ),
        }

    @staticmethod
    def _row_to_report(row: TradeHistoryORM) -> ExecutionReport:
        triggered_by = (
            _dict_to_entity_ref(row.triggered_by)
            if row.triggered_by is not None
            else None
        )
        raw_ref = (
            _dict_to_entity_ref(row.raw_ref) if row.raw_ref is not None else None
        )
        return ExecutionReport(
            id=row.id,
            order_intent_id=row.order_intent_id,
            symbol=row.symbol,
            side=OrderSide(row.side),
            status=ExecutionReportStatus(row.status),
            source=ExecutionSource(row.source),
            reported_at=ensure_utc_aware(row.reported_at),
            filled_at=ensure_utc_aware(row.filled_at) if row.filled_at is not None else None,
            filled_quantity=row.filled_quantity,
            avg_fill_price=row.avg_fill_price,
            fees=row.fees,
            slippage=row.slippage,
            rejection_reasons=list(row.rejection_reasons),
            raw_ref=raw_ref,
            intent_phase=ExecutionIntentPhase(row.intent_phase),
            exit_reason=(
                ExecutionExitReason(row.exit_reason)
                if row.exit_reason is not None
                else None
            ),
            triggered_by=triggered_by,
        )


def _entity_ref_to_dict(ref: EntityRef) -> dict[str, str]:
    return {"kind": ref.kind, "id": str(ref.id), "context": ref.context}


def _dict_to_entity_ref(payload: dict[str, Any]) -> EntityRef:
    return EntityRef(
        kind=str(payload["kind"]),
        id=UUID(str(payload["id"])),
        context=str(payload["context"]),
    )


__all__ = ["TradeHistoryRepo"]
