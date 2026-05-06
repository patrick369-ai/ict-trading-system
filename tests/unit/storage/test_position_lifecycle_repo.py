"""``PositionLifecycleRepo`` unit smoke (SQLite in-memory).

Per ``docs/m2/storage_layer_contract.md`` §7.1.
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

from ict_trader.storage.models import Base
from ict_trader.storage.repositories import PositionLifecycleRepo
from ict_trader.storage.types import PositionLifecycleEvent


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


@pytest.mark.asyncio
async def test_append_and_fetch_round_trip(session: AsyncSession) -> None:
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    event = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        from_status="open",
        to_status="closed",
        event_kind="sl_hit",
        execution_report_id=uuid4(),
        realized_pnl_delta=Decimal("-50.0"),
        realized_pnl_running=Decimal("-50.0"),
        transition_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
        notes={"trigger_bar": "candle-id"},
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert len(fetched) == 1
    assert fetched[0] == event


@pytest.mark.asyncio
async def test_fetch_by_position_orders_chronologically(
    session: AsyncSession,
) -> None:
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    order_intent_id = uuid4()
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    transitions = [
        ("planned", "submitted", "submitted", base),
        ("submitted", "open", "entry_filled", base + dt.timedelta(minutes=1)),
        ("open", "closed", "tp1_hit", base + dt.timedelta(minutes=10)),
    ]
    # Insert out of order to confirm DB-side sort.
    for from_, to_, kind, ts in reversed(transitions):
        await repo.append_transition(
            PositionLifecycleEvent(
                position_state_id=position_state_id,
                order_intent_id=order_intent_id,
                symbol="NQ",
                from_status=from_,
                to_status=to_,
                event_kind=kind,
                transition_at=ts,
            ),
        )
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert [e.event_kind for e in fetched] == [
        "submitted",
        "entry_filled",
        "tp1_hit",
    ]


@pytest.mark.asyncio
async def test_first_transition_allows_null_from_status(
    session: AsyncSession,
) -> None:
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    event = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        from_status=None,
        to_status="planned",
        event_kind="planned",
        transition_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert len(fetched) == 1
    assert fetched[0].from_status is None
    assert fetched[0].to_status == "planned"


@pytest.mark.asyncio
async def test_default_notes_round_trip_as_empty_dict(
    session: AsyncSession,
) -> None:
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    event = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        from_status="open",
        to_status="closed",
        event_kind="sl_hit",
        transition_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert fetched[0].notes == {}


@pytest.mark.asyncio
async def test_fetch_by_position_isolates_other_positions(
    session: AsyncSession,
) -> None:
    repo = PositionLifecycleRepo(session)
    pid_a = uuid4()
    pid_b = uuid4()
    ts = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    for pid in (pid_a, pid_b):
        await repo.append_transition(
            PositionLifecycleEvent(
                position_state_id=pid,
                order_intent_id=uuid4(),
                symbol="NQ",
                from_status="open",
                to_status="closed",
                event_kind="sl_hit",
                transition_at=ts,
            ),
        )
    await session.commit()

    only_a = await repo.fetch_by_position(pid_a)
    assert len(only_a) == 1
    assert only_a[0].position_state_id == pid_a
