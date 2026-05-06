"""``AuditLogRepo`` unit smoke (SQLite in-memory).

Per ``docs/m2/storage_layer_contract.md`` §7.1.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.storage.models import Base
from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry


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
async def test_append_and_fetch_by_correlation_round_trip(
    session: AsyncSession,
) -> None:
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    entry = AuditLogEntry(
        stage="setup",
        subject_kind="setup_decision",
        subject_id=uuid4(),
        outcome="pass",
        context={"reason": "ICT confluence", "score": 7},
        correlation_id=correlation_id,
        recorded_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert len(fetched) == 1
    assert fetched[0] == entry


@pytest.mark.asyncio
async def test_fetch_by_correlation_orders_chronologically(
    session: AsyncSession,
) -> None:
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    for stage, offset in (("plan", 2), ("setup", 0), ("risk", 1)):
        await repo.append(
            AuditLogEntry(
                stage=stage,
                subject_kind=f"{stage}_decision",
                outcome="pass",
                correlation_id=correlation_id,
                recorded_at=base + dt.timedelta(seconds=offset),
            ),
        )
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert [e.stage for e in fetched] == ["setup", "risk", "plan"]


@pytest.mark.asyncio
async def test_fetch_by_stage_returns_newest_first_with_limit(
    session: AsyncSession,
) -> None:
    repo = AuditLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    for i in range(4):
        await repo.append(
            AuditLogEntry(
                stage="risk",
                subject_kind="risk_decision",
                outcome="pass",
                recorded_at=base + dt.timedelta(seconds=i),
            ),
        )
    await session.commit()

    recent = await repo.fetch_by_stage("risk", since=base, limit=2)
    assert len(recent) == 2
    assert recent[0].recorded_at > recent[1].recorded_at
    assert recent[0].recorded_at == base + dt.timedelta(seconds=3)


@pytest.mark.asyncio
async def test_fetch_by_stage_respects_since_cutoff(session: AsyncSession) -> None:
    repo = AuditLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    await repo.append(
        AuditLogEntry(
            stage="plan",
            subject_kind="trading_plan",
            outcome="info",
            recorded_at=base,
        ),
    )
    await repo.append(
        AuditLogEntry(
            stage="plan",
            subject_kind="trading_plan",
            outcome="info",
            recorded_at=base + dt.timedelta(hours=1),
        ),
    )
    await session.commit()

    cutoff = base + dt.timedelta(minutes=30)
    fetched = await repo.fetch_by_stage("plan", since=cutoff)
    assert len(fetched) == 1
    assert fetched[0].recorded_at >= cutoff


@pytest.mark.asyncio
async def test_default_context_round_trips_as_empty_dict(
    session: AsyncSession,
) -> None:
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    entry = AuditLogEntry(
        stage="data",
        subject_kind="snapshot",
        outcome="info",
        correlation_id=correlation_id,
        recorded_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert fetched[0].context == {}
