"""``PositionLifecycleRepo`` PG-specific integration.

Per ``docs/m2/storage_layer_contract.md`` §7.2.

Covers:

- JSONB ``notes`` round-trip (nested dicts).
- ``TIMESTAMPTZ`` ``transition_at`` round-trip preserves UTC.
- Chronological ordering uses real PG B-tree.
- ``Decimal`` realized PnL columns preserve precision (``NUMERIC(20,8)``).
- Multi-position isolation via composite-index path.
"""

from __future__ import annotations

import datetime as dt
from decimal import Decimal
from typing import cast
from uuid import uuid4

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.storage.repositories import PositionLifecycleRepo
from ict_trader.storage.types import PositionLifecycleEvent

pytestmark = pytest.mark.requires_timescaledb


@pytest.mark.asyncio
async def test_append_and_fetch_round_trip_in_pg(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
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
        realized_pnl_delta=Decimal("-50.12345678"),
        realized_pnl_running=Decimal("-50.12345678"),
        transition_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
        notes={"trigger_bar": "candle-id", "metric": {"slippage": "0.25"}},
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert len(fetched) == 1
    assert fetched[0] == event


@pytest.mark.asyncio
async def test_jsonb_notes_round_trip_with_nested_payload(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    notes: dict[str, object] = {
        "exit_reason": "tp1_hit",
        "fill_metrics": {"slippage": "0.5", "fees": "0.10"},
        "tags": ["scaled_out", "tp1"],
    }
    event = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        from_status="open",
        to_status="partial",
        event_kind="tp1_hit",
        transition_at=dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC),
        notes=notes,
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert fetched[0].notes == notes


@pytest.mark.asyncio
async def test_transition_at_preserves_utc_offset(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    transition_at = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    event = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=uuid4(),
        symbol="NQ",
        from_status="open",
        to_status="closed",
        event_kind="sl_hit",
        transition_at=transition_at,
    )

    await repo.append_transition(event)
    await session.commit()

    fetched = await repo.fetch_by_position(position_state_id)
    assert fetched[0].transition_at == transition_at
    assert fetched[0].transition_at.tzinfo is not None
    assert fetched[0].transition_at.utcoffset() == dt.timedelta(0)


@pytest.mark.asyncio
async def test_chronological_order_in_pg(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = PositionLifecycleRepo(session)
    position_state_id = uuid4()
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    transitions = [
        ("planned", "submitted", "submitted", base),
        ("submitted", "open", "entry_filled", base + dt.timedelta(minutes=1)),
        ("open", "closed", "tp1_hit", base + dt.timedelta(minutes=10)),
    ]
    for from_, to_, kind, ts in reversed(transitions):
        await repo.append_transition(
            PositionLifecycleEvent(
                position_state_id=position_state_id,
                order_intent_id=uuid4(),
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
async def test_fetch_isolates_per_position(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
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
    assert [e.position_state_id for e in only_a] == [pid_a]
