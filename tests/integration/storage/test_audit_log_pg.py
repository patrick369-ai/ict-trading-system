"""``AuditLogRepo`` PG-specific integration.

Per ``docs/m2/storage_layer_contract.md`` §7.2.

Covers:

- JSONB ``context`` round-trip with mixed scalar / nested dict / list payload.
- ``TIMESTAMPTZ`` ``recorded_at`` round-trip preserves UTC.
- ``fetch_by_stage`` honors ``since`` cutoff against real PG planner.
- ``fetch_by_correlation`` returns chronological order.
- Null ``subject_id`` round-trips to ``None``.
"""

from __future__ import annotations

import datetime as dt
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.repositories import AuditLogRepo
from ict_trader.storage.types import AuditLogEntry

pytestmark = pytest.mark.requires_timescaledb


@pytest.mark.asyncio
async def test_jsonb_context_round_trip_with_mixed_payload(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    context = {
        "score": 7,
        "notes": "ICT confluence",
        "filters": {"london_session": True, "displacement": False},
        "tags": ["bos", "fvg"],
    }
    entry = AuditLogEntry(
        stage="setup",
        subject_kind="setup_decision",
        subject_id=uuid4(),
        outcome="pass",
        context=context,
        correlation_id=correlation_id,
        recorded_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )

    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert len(fetched) == 1
    assert fetched[0].context == context


@pytest.mark.asyncio
async def test_recorded_at_preserves_utc_offset(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    recorded_at = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    entry = AuditLogEntry(
        stage="risk",
        subject_kind="risk_decision",
        outcome="pass",
        correlation_id=correlation_id,
        recorded_at=recorded_at,
    )
    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert fetched[0].recorded_at == recorded_at
    assert fetched[0].recorded_at.tzinfo is not None
    assert fetched[0].recorded_at.utcoffset() == dt.timedelta(0)


@pytest.mark.asyncio
async def test_fetch_by_stage_honors_since_cutoff(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = AuditLogRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    entries = [
        AuditLogEntry(
            stage="risk",
            subject_kind="risk_decision",
            outcome="pass",
            recorded_at=base + dt.timedelta(seconds=i),
        )
        for i in range(4)
    ]
    for e in entries:
        await repo.append(e)
    await session.commit()

    cutoff = base + dt.timedelta(seconds=2)
    recent = await repo.fetch_by_stage("risk", since=cutoff)
    assert len(recent) == 2
    assert all(e.recorded_at >= cutoff for e in recent)
    # newest first
    assert recent[0].recorded_at == base + dt.timedelta(seconds=3)


@pytest.mark.asyncio
async def test_fetch_by_correlation_orders_chronologically(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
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
async def test_null_subject_id_round_trips_as_none(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = AuditLogRepo(session)
    correlation_id = uuid4()
    entry = AuditLogEntry(
        stage="data",
        subject_kind="snapshot",
        subject_id=None,
        outcome="info",
        correlation_id=correlation_id,
        recorded_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
    )
    await repo.append(entry)
    await session.commit()

    fetched = await repo.fetch_by_correlation(correlation_id)
    assert fetched[0].subject_id is None
