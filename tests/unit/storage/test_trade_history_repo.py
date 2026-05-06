"""``TradeHistoryRepo`` unit smoke (SQLite in-memory).

Per ``docs/m2/storage_layer_contract.md`` §7.1. Covers:

- entry-phase ``ExecutionReport`` round-trip.
- exit-phase round-trip preserves ``triggered_by`` (JSONB EntityRef).
- ``fetch_by_order_intent`` returns both phases ordered by ``reported_at``.
- ``fetch_recent`` newest-first with limit.
- rejected ``ExecutionReport`` round-trip preserves ``rejection_reasons``
  + ``raw_ref``.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from decimal import Decimal
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import OrderSide
from ict_trader.storage.models import Base
from ict_trader.storage.repositories import TradeHistoryRepo


@pytest_asyncio.fixture
async def session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine("sqlite+aiosqlite:///:memory:", future=True)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with factory() as sess:
            yield sess
    finally:
        await engine.dispose()


def _entry_report(order_intent_id: object, *, reported_at: dt.datetime) -> ExecutionReport:
    return ExecutionReport(
        order_intent_id=order_intent_id,  # type: ignore[arg-type]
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


def _exit_report(
    order_intent_id: object,
    *,
    reported_at: dt.datetime,
    triggered_by: EntityRef,
) -> ExecutionReport:
    return ExecutionReport(
        order_intent_id=order_intent_id,  # type: ignore[arg-type]
        symbol="NQ",
        side=OrderSide.SELL,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=reported_at,
        filled_at=reported_at,
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("17995.00"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.EXIT,
        exit_reason=ExecutionExitReason.SL_HIT,
        triggered_by=triggered_by,
    )


@pytest.mark.asyncio
async def test_entry_report_round_trip(session: AsyncSession) -> None:
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    report = _entry_report(
        order_intent_id,
        reported_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append(report)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    assert len(fetched) == 1
    assert fetched[0].id == report.id
    assert fetched[0].intent_phase is ExecutionIntentPhase.ENTRY


@pytest.mark.asyncio
async def test_exit_report_preserves_triggered_by(session: AsyncSession) -> None:
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    triggered_by = EntityRef(kind="candle", id=uuid4(), context="market_data")
    report = _exit_report(
        order_intent_id,
        reported_at=dt.datetime(2026, 5, 6, 12, 5, tzinfo=dt.UTC),
        triggered_by=triggered_by,
    )

    await repo.append(report)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    assert len(fetched) == 1
    assert fetched[0].triggered_by == triggered_by
    assert fetched[0].exit_reason is ExecutionExitReason.SL_HIT


@pytest.mark.asyncio
async def test_fetch_by_order_intent_orders_by_reported_at(
    session: AsyncSession,
) -> None:
    repo = TradeHistoryRepo(session)
    order_intent_id = uuid4()
    triggered_by = EntityRef(kind="candle", id=uuid4(), context="market_data")
    entry = _entry_report(
        order_intent_id,
        reported_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )
    exit_ = _exit_report(
        order_intent_id,
        reported_at=dt.datetime(2026, 5, 6, 12, 5, tzinfo=dt.UTC),
        triggered_by=triggered_by,
    )

    # Insert exit first to confirm sort order doesn't depend on insertion order.
    await repo.append(exit_)
    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_order_intent(order_intent_id)
    phases = [r.intent_phase for r in fetched]
    assert phases == [ExecutionIntentPhase.ENTRY, ExecutionIntentPhase.EXIT]


@pytest.mark.asyncio
async def test_fetch_recent_returns_newest_first_with_limit(
    session: AsyncSession,
) -> None:
    repo = TradeHistoryRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    for i in range(3):
        await repo.append(
            _entry_report(uuid4(), reported_at=base + dt.timedelta(minutes=i)),
        )
    await session.commit()

    recent = await repo.fetch_recent(symbol="NQ", limit=2)
    assert len(recent) == 2
    assert recent[0].reported_at > recent[1].reported_at
    assert recent[0].reported_at == base + dt.timedelta(minutes=2)


@pytest.mark.asyncio
async def test_rejected_report_preserves_rejection_reasons_and_raw_ref(
    session: AsyncSession,
) -> None:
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
    assert len(fetched) == 1
    assert fetched[0].rejection_reasons == ["margin_insufficient", "session_closed"]
    assert fetched[0].raw_ref == raw_ref
