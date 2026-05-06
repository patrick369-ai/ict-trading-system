"""``MarketDataCandlesRepo`` unit smoke (SQLite in-memory).

Per ``docs/m2/storage_layer_contract.md`` §7.1: SQLite is fine for ORM
mapping + repo CRUD; hypertable / TIMESTAMPTZ / JSONB-specific behavior
lives in the integration suite (§7.2). This file covers:

- bulk ``insert_many`` round-trip with ``Candle`` <-> ORM mapping.
- idempotent insert (``ON CONFLICT DO NOTHING`` parity on SQLite).
- ``fetch_range`` ordering + bounds + ``source_id`` filter.
- ``latest_ts`` per partition.
- ``insert_many`` empty input + missing ``source_id`` guard.
"""

from __future__ import annotations

import datetime as dt
from collections.abc import AsyncIterator
from decimal import Decimal

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.storage.models import Base
from ict_trader.storage.repositories import MarketDataCandlesRepo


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


def _candle(symbol: str, ts: dt.datetime, close: str = "100.0") -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=Timeframe.M1,
        ts_utc=ts,
        open=Decimal("100.0"),
        high=Decimal("101.0"),
        low=Decimal("99.0"),
        close=Decimal(close),
        volume=Decimal("10.0"),
    )


@pytest.mark.asyncio
async def test_insert_many_round_trip(session: AsyncSession) -> None:
    repo = MarketDataCandlesRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    candles = [
        _candle("NQ", base + dt.timedelta(minutes=i), close=f"{100 + i}")
        for i in range(5)
    ]

    inserted = await repo.insert_many(
        candles,
        source_id="local_historical_nq_06_26_1m_realdata",
        dataset_id="nq_06_26_1m",
    )
    await session.commit()
    assert inserted == 5

    fetched = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=base,
        end=base + dt.timedelta(minutes=10),
    )
    assert len(fetched) == 5
    assert [c.close for c in fetched] == [Decimal(str(100 + i)) for i in range(5)]


@pytest.mark.asyncio
async def test_insert_many_is_idempotent_on_conflict(session: AsyncSession) -> None:
    repo = MarketDataCandlesRepo(session)
    ts = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    candle = _candle("NQ", ts)

    first = await repo.insert_many([candle], source_id="src-A")
    second = await repo.insert_many([candle], source_id="src-A")
    await session.commit()
    assert first == 1
    assert second == 0  # ON CONFLICT DO NOTHING

    rows = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=ts,
        end=ts + dt.timedelta(minutes=1),
    )
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_fetch_range_filters_by_source_id(session: AsyncSession) -> None:
    repo = MarketDataCandlesRepo(session)
    ts = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    candle = _candle("NQ", ts)

    await repo.insert_many([candle], source_id="src-A")
    await repo.insert_many([candle], source_id="src-B")
    await session.commit()

    all_rows = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=ts,
        end=ts + dt.timedelta(minutes=1),
    )
    assert len(all_rows) == 2

    src_a_rows = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=ts,
        end=ts + dt.timedelta(minutes=1),
        source_id="src-A",
    )
    assert len(src_a_rows) == 1


@pytest.mark.asyncio
async def test_latest_ts_returns_per_partition_max(session: AsyncSession) -> None:
    repo = MarketDataCandlesRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    candles = [_candle("NQ", base + dt.timedelta(minutes=i)) for i in range(3)]

    await repo.insert_many(candles, source_id="src-A")
    await session.commit()

    latest = await repo.latest_ts(
        symbol="NQ",
        timeframe=Timeframe.M1,
        source_id="src-A",
    )
    assert latest == base + dt.timedelta(minutes=2)

    none_for_other = await repo.latest_ts(
        symbol="NQ",
        timeframe=Timeframe.M1,
        source_id="src-B",
    )
    assert none_for_other is None


@pytest.mark.asyncio
async def test_insert_many_empty_input_and_validates_source_id(
    session: AsyncSession,
) -> None:
    repo = MarketDataCandlesRepo(session)
    assert await repo.insert_many([], source_id="src-A") == 0

    candle = _candle("NQ", dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC))
    with pytest.raises(ValueError, match="source_id"):
        await repo.insert_many([candle], source_id="")
