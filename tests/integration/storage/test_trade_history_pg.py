"""``TradeHistoryRepo`` PG-specific integration.

Per ``docs/m2/storage_layer_contract.md`` §7.2 + §10.2 acceptance.

Covers:

- entry + exit ``ExecutionReport`` round-trip with JSONB ``triggered_by``
  preserved verbatim (spec §10.2 acceptance).
- ``TIMESTAMPTZ`` ``reported_at`` / ``filled_at`` round-trip preserves UTC.
- ``rejection_reasons`` JSONB array round-trip.
- ``raw_ref`` JSONB EntityRef round-trip.
- ``fetch_recent`` ordering on real PG B-tree.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest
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
from ict_trader.storage.repositories import TradeHistoryRepo

pytestmark = pytest.mark.requires_timescaledb


@pytest.mark.asyncio
async def test_entry_then_exit_round_trip_preserves_triggered_by(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    triggered_by = EntityRef(kind="candle", id=uuid4(), context="market_data")

    entry = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.BUY,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=base,
        filled_at=base,
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("18000.25"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.ENTRY,
    )
    exit_ = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.SELL,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=base + dt.timedelta(minutes=5),
        filled_at=base + dt.timedelta(minutes=5),
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("17995.00"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.EXIT,
        exit_reason=ExecutionExitReason.SL_HIT,
        triggered_by=triggered_by,
    )

    await repo.append(entry)
    await repo.append(exit_)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    assert len(fetched) == 2
    assert fetched[0].intent_phase is ExecutionIntentPhase.ENTRY
    assert fetched[1].intent_phase is ExecutionIntentPhase.EXIT
    assert fetched[1].triggered_by == triggered_by
    assert fetched[1].exit_reason is ExecutionExitReason.SL_HIT


@pytest.mark.asyncio
async def test_timestamptz_columns_round_trip_aware_utc(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    reported_at = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    report = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.BUY,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=reported_at,
        filled_at=reported_at,
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("18000.25"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.ENTRY,
    )

    await repo.append(report)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    assert len(fetched) == 1
    assert fetched[0].reported_at == reported_at
    assert fetched[0].reported_at.tzinfo is not None
    assert fetched[0].reported_at.utcoffset() == dt.timedelta(0)
    assert fetched[0].filled_at == reported_at


@pytest.mark.asyncio
async def test_rejection_reasons_jsonb_round_trip(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    raw_ref = EntityRef(kind="broker_order", id=uuid4(), context="broker_adapter")
    report = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.BUY,
        status=ExecutionReportStatus.REJECTED,
        source=ExecutionSource.BROKER,
        reported_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
        rejection_reasons=["margin_insufficient", "session_closed"],
        raw_ref=raw_ref,
        intent_phase=ExecutionIntentPhase.ENTRY,
    )

    await repo.append(report)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    assert fetched[0].rejection_reasons == [
        "margin_insufficient",
        "session_closed",
    ]
    assert fetched[0].raw_ref == raw_ref


@pytest.mark.asyncio
async def test_fetch_recent_orders_by_reported_at_desc(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = TradeHistoryRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    for i in range(3):
        await repo.append(
            ExecutionReport(
                order_intent_id=uuid4(),
                symbol="NQ",
                side=OrderSide.BUY,
                status=ExecutionReportStatus.FILLED,
                source=ExecutionSource.PAPER_SIM,
                reported_at=base + dt.timedelta(minutes=i),
                filled_at=base + dt.timedelta(minutes=i),
                filled_quantity=Decimal("1"),
                avg_fill_price=Decimal("18000.25"),
                fees=Decimal("0"),
                slippage=Decimal("0"),
                intent_phase=ExecutionIntentPhase.ENTRY,
            ),
        )
    await session.commit()

    recent = await repo.fetch_recent(symbol="NQ", limit=2)
    assert len(recent) == 2
    assert recent[0].reported_at == base + dt.timedelta(minutes=2)
    assert recent[1].reported_at == base + dt.timedelta(minutes=1)


@pytest.mark.asyncio
async def test_pk_uniqueness_enforced_in_pg(pg_session: object) -> None:
    """Inserting the same ``ExecutionReport.id`` twice must fail.

    The contract entity carries a UUID PK; spec §2.2 maps it to
    ``trade_history.id PK``. Real PG enforces the unique constraint;
    SQLite would too, but this test pins the PG flavor of the failure.
    """

    from sqlalchemy.exc import IntegrityError

    session = cast(AsyncSession, pg_session)
    repo = TradeHistoryRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    report_id = uuid4()
    report = ExecutionReport(
        id=report_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        side=OrderSide.BUY,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=base,
        filled_at=base,
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("18000.25"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.ENTRY,
    )

    await repo.append(report)
    await session.commit()

    with pytest.raises(IntegrityError):
        await repo.append(report)
        await session.commit()
    await session.rollback()
