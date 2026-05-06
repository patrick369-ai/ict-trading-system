"""``MarketDataCandlesRepo`` PG-specific integration.

Per ``docs/m2/storage_layer_contract.md`` §7.2 + §10.2 acceptance.

Covers behaviors that SQLite cannot reproduce:

- ``INSERT ... ON CONFLICT DO NOTHING`` true PG semantics (composite PK
  on hypertable).
- ``TIMESTAMPTZ`` round-trip preserves UTC offset.
- Hypertable-friendly bulk insert: 1000 rows < 200ms per spec §10.2
  acceptance.
- ``fetch_range`` `[start, end)` half-open semantics on real PG.
"""

from __future__ import annotations

import datetime as dt
import time
from decimal import Decimal
from typing import cast

import pytest
from sqlalchemy.ext.asyncio import AsyncSession

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.storage.repositories import MarketDataCandlesRepo

pytestmark = pytest.mark.requires_timescaledb

_BULK_INSERT_BUDGET_SECONDS = 0.2  # spec §10.2: 1000 rows < 200ms
_BULK_INSERT_ROWS = 1000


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
async def test_insert_many_round_trip_preserves_timestamptz(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = MarketDataCandlesRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    candles = [
        _candle("NQ", base + dt.timedelta(minutes=i), close=f"{100 + i}")
        for i in range(3)
    ]
    inserted = await repo.insert_many(
        candles,
        source_id="local_historical_nq_06_26_1m_realdata",
        dataset_id="nq_06_26_1m",
    )
    await session.commit()
    assert inserted == 3

    fetched = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=base,
        end=base + dt.timedelta(minutes=10),
    )
    assert len(fetched) == 3
    for got, expected in zip(fetched, candles, strict=True):
        # PG TIMESTAMPTZ keeps the UTC offset: tzinfo must be present and offset 0.
        assert got.ts_utc == expected.ts_utc
        assert got.ts_utc.tzinfo is not None
        assert got.ts_utc.utcoffset() == dt.timedelta(0)


@pytest.mark.asyncio
async def test_insert_many_on_conflict_do_nothing_in_pg(
    pg_session: object,
) -> None:
    session = cast(AsyncSession, pg_session)
    repo = MarketDataCandlesRepo(session)
    ts = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    candle = _candle("NQ", ts)

    first = await repo.insert_many([candle], source_id="src-A")
    second = await repo.insert_many([candle], source_id="src-A")
    await session.commit()

    assert first == 1
    assert second == 0

    rows = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=ts,
        end=ts + dt.timedelta(minutes=1),
    )
    assert len(rows) == 1


@pytest.mark.asyncio
async def test_bulk_insert_meets_acceptance_budget(
    pg_session: object,
) -> None:
    """spec §10.2: ``insert_many(1000)`` on local docker PG < 200ms."""

    session = cast(AsyncSession, pg_session)
    repo = MarketDataCandlesRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    candles = [
        _candle("NQ", base + dt.timedelta(minutes=i))
        for i in range(_BULK_INSERT_ROWS)
    ]
    started = time.perf_counter()
    inserted = await repo.insert_many(candles, source_id="src-bulk")
    await session.commit()
    elapsed = time.perf_counter() - started

    assert inserted == _BULK_INSERT_ROWS
    assert elapsed < _BULK_INSERT_BUDGET_SECONDS, (
        f"bulk insert of {_BULK_INSERT_ROWS} rows took {elapsed:.3f}s, "
        f"exceeds spec budget of {_BULK_INSERT_BUDGET_SECONDS}s"
    )


@pytest.mark.asyncio
async def test_fetch_range_is_half_open_in_pg(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
    repo = MarketDataCandlesRepo(session)
    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)

    candles = [_candle("NQ", base + dt.timedelta(minutes=i)) for i in range(3)]
    await repo.insert_many(candles, source_id="src-A")
    await session.commit()

    fetched = await repo.fetch_range(
        symbol="NQ",
        timeframe=Timeframe.M1,
        start=base,
        end=base + dt.timedelta(minutes=2),
    )
    # Half-open: includes minute 0 and 1, excludes minute 2.
    assert [c.ts_utc for c in fetched] == [
        base,
        base + dt.timedelta(minutes=1),
    ]


@pytest.mark.asyncio
async def test_latest_ts_returns_aware_utc_datetime(pg_session: object) -> None:
    session = cast(AsyncSession, pg_session)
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
    assert latest is not None
    assert latest.tzinfo is not None
    assert latest.utcoffset() == dt.timedelta(0)
