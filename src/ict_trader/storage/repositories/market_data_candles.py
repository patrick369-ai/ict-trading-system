"""``market_data_candles`` repo.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §3.5 + §10.2.

Hypertable-aware bulk insert with idempotent
``INSERT ... ON CONFLICT DO NOTHING`` semantics, plus time-range query
and per-source latest-ts probe (consumed by capture-import idempotency).

Insert paths:

- PostgreSQL (production): asyncpg ``COPY`` into a session-local temp
  table, then ``INSERT INTO market_data_candles SELECT ... FROM tmp ON
  CONFLICT DO NOTHING`` for idempotency. This satisfies the spec §10.2
  acceptance budget (1000 rows < 200ms on local docker PG).
- SQLite (unit tests): a single multi-row ``INSERT ... ON CONFLICT DO
  NOTHING`` per ``_CANDLE_INSERT_BATCH_SIZE`` chunk. Spec §7.1 accepts
  SQLite as the unit-test backend; hypertable / TIMESTAMPTZ / large-batch
  performance lives in the PG integration suite.

Note on signature: spec §3.3 lists ``insert_many(candles)`` without
``source_id`` / ``dataset_id``, but the schema (§2.1) marks ``source_id``
``NOT NULL`` and the M1 ``Candle`` Pydantic model (``data_pipeline.models``)
does not carry these fields — they live on
``CandleSeries`` / ``ClosedBarSourceStream``. To honor both invariants
without a CCR against the M1 contract, ``insert_many`` requires
``source_id`` (and accepts an optional ``dataset_id``) at call time. The
read-side signatures (``fetch_range`` / ``latest_ts``) match spec §3.3.
"""

from __future__ import annotations

from collections.abc import Iterable, Sequence
from datetime import datetime
from decimal import Decimal
from typing import Any

from sqlalchemy import CursorResult, select
from sqlalchemy.dialects.sqlite import insert as sqlite_insert
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.dml import Insert as InsertStmt

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.storage.models.market_data_candles import MarketDataCandleORM
from ict_trader.storage.types import ensure_utc_aware

_CANDLE_INSERT_BATCH_SIZE = 1000

_PG_COPY_COLUMNS = (
    "symbol",
    "timeframe",
    "ts_utc",
    "source_id",
    "open",
    "high",
    "low",
    "close",
    "volume",
    "dataset_id",
)


class MarketDataCandlesRepo:
    """Hypertable-aware bulk insert + time-range query."""

    def __init__(self, session: AsyncSession) -> None:
        self._session = session

    async def insert_many(
        self,
        candles: Iterable[Candle],
        *,
        source_id: str,
        dataset_id: str | None = None,
    ) -> int:
        """Bulk-insert closed bars; returns rows inserted (excludes conflicts).

        Idempotent: on PostgreSQL uses
        ``INSERT ... ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO NOTHING``
        (spec §3.5) so retries / overlapping captures cannot crash on
        duplicate keys. The SQLite fallback uses ``OR IGNORE`` for parity
        in unit tests.

        Batches at ``_CANDLE_INSERT_BATCH_SIZE`` rows per statement; each
        batch is a single round trip, hypertable-friendly. Empty input
        is a no-op (returns 0).
        """

        if not source_id or not source_id.strip():
            raise ValueError("source_id is required for market_data_candles inserts")

        materialized: Sequence[Candle] = tuple(candles)
        if not materialized:
            return 0

        rows = [
            self._candle_to_row(candle, source_id=source_id, dataset_id=dataset_id)
            for candle in materialized
        ]

        bind = self._session.get_bind()
        if bind.dialect.name == "postgresql":
            return await self._insert_many_pg_copy(rows)
        return await self._insert_many_via_dml(rows)

    async def _insert_many_via_dml(self, rows: Sequence[dict[str, Any]]) -> int:
        """Multi-row ``INSERT ... ON CONFLICT DO NOTHING`` (SQLite + fallback)."""

        inserted = 0
        for batch_start in range(0, len(rows), _CANDLE_INSERT_BATCH_SIZE):
            batch = rows[batch_start : batch_start + _CANDLE_INSERT_BATCH_SIZE]
            stmt = self._idempotent_insert_stmt(batch)
            result = await self._session.execute(stmt)
            cursor_result = result if isinstance(result, CursorResult) else None
            row_count = cursor_result.rowcount if cursor_result is not None else 0
            inserted += row_count if row_count and row_count > 0 else 0
        return inserted

    async def _insert_many_pg_copy(self, rows: Sequence[dict[str, Any]]) -> int:
        """Hypertable-friendly fast path: ``COPY`` into a temp table, then ``INSERT ... ON CONFLICT DO NOTHING``.

        asyncpg ``copy_records_to_table`` skips the per-row prepared
        statement overhead; the follow-up ``INSERT ... SELECT`` preserves
        the idempotency contract from spec §3.5.
        """

        from sqlalchemy import text as sql_text

        records: list[tuple[Any, ...]] = [
            tuple(row[col] for col in _PG_COPY_COLUMNS) for row in rows
        ]

        connection = await self._session.connection()
        raw_dbapi = await connection.get_raw_connection()
        asyncpg_conn = raw_dbapi.driver_connection
        if asyncpg_conn is None:
            # Driver doesn't expose asyncpg — fall back to SQL DML.
            return await self._insert_many_via_dml(rows)

        await self._session.execute(
            sql_text(
                "CREATE TEMP TABLE IF NOT EXISTS _market_data_candles_stage ("
                "  symbol TEXT NOT NULL,"
                "  timeframe TEXT NOT NULL,"
                "  ts_utc TIMESTAMPTZ NOT NULL,"
                "  source_id TEXT NOT NULL,"
                "  open NUMERIC(20, 8) NOT NULL,"
                "  high NUMERIC(20, 8) NOT NULL,"
                "  low NUMERIC(20, 8) NOT NULL,"
                "  close NUMERIC(20, 8) NOT NULL,"
                "  volume NUMERIC(20, 8),"
                "  dataset_id TEXT"
                ") ON COMMIT DROP",
            ),
        )
        await self._session.execute(
            sql_text("TRUNCATE _market_data_candles_stage"),
        )

        await asyncpg_conn.copy_records_to_table(
            "_market_data_candles_stage",
            records=records,
            columns=list(_PG_COPY_COLUMNS),
        )

        result = await self._session.execute(
            sql_text(
                "INSERT INTO market_data_candles ("
                "  symbol, timeframe, ts_utc, source_id,"
                "  open, high, low, close, volume, dataset_id"
                ") "
                "SELECT symbol, timeframe, ts_utc, source_id, "
                "  open, high, low, close, volume, dataset_id "
                "FROM _market_data_candles_stage "
                "ON CONFLICT (symbol, timeframe, ts_utc, source_id) "
                "DO NOTHING",
            ),
        )
        cursor_result = result if isinstance(result, CursorResult) else None
        row_count = cursor_result.rowcount if cursor_result is not None else 0
        return row_count if row_count and row_count > 0 else 0

    async def fetch_range(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        start: datetime,
        end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]:
        """Return closed bars in ``[start, end)`` ordered by ``ts_utc`` ascending.

        ``source_id=None`` returns rows across all sources for the
        symbol+timeframe slice. The hypertable index on ``ts_utc`` (with
        ``symbol`` / ``timeframe`` partitioning) handles this query plan
        in production; the unit-test SQLite path falls back to a B-tree
        scan, which is fine for the small fixtures used there.
        """

        if start >= end:
            return []

        stmt = (
            select(MarketDataCandleORM)
            .where(
                MarketDataCandleORM.symbol == symbol,
                MarketDataCandleORM.timeframe == timeframe.value,
                MarketDataCandleORM.ts_utc >= start,
                MarketDataCandleORM.ts_utc < end,
            )
            .order_by(MarketDataCandleORM.ts_utc.asc())
        )
        if source_id is not None:
            stmt = stmt.where(MarketDataCandleORM.source_id == source_id)

        result = await self._session.execute(stmt)
        return [self._row_to_candle(row) for row in result.scalars().all()]

    async def latest_ts(
        self,
        *,
        symbol: str,
        timeframe: Timeframe,
        source_id: str,
    ) -> datetime | None:
        """Return the most recent ``ts_utc`` for the partition or ``None``."""

        stmt = (
            select(MarketDataCandleORM.ts_utc)
            .where(
                MarketDataCandleORM.symbol == symbol,
                MarketDataCandleORM.timeframe == timeframe.value,
                MarketDataCandleORM.source_id == source_id,
            )
            .order_by(MarketDataCandleORM.ts_utc.desc())
            .limit(1)
        )
        result = await self._session.execute(stmt)
        value = result.scalar_one_or_none()
        if value is None:
            return None
        return ensure_utc_aware(value)

    @staticmethod
    def _candle_to_row(
        candle: Candle,
        *,
        source_id: str,
        dataset_id: str | None,
    ) -> dict[str, Any]:
        return {
            "symbol": candle.symbol,
            "timeframe": candle.timeframe.value,
            "ts_utc": candle.ts_utc,
            "source_id": source_id,
            "open": candle.open,
            "high": candle.high,
            "low": candle.low,
            "close": candle.close,
            "volume": candle.volume,
            "dataset_id": dataset_id,
        }

    @staticmethod
    def _row_to_candle(row: MarketDataCandleORM) -> Candle:
        return Candle(
            symbol=row.symbol,
            timeframe=Timeframe(row.timeframe),
            ts_utc=ensure_utc_aware(row.ts_utc),
            open=row.open,
            high=row.high,
            low=row.low,
            close=row.close,
            volume=row.volume if row.volume is not None else Decimal(0),
        )

    def _idempotent_insert_stmt(
        self,
        rows: Sequence[dict[str, Any]],
    ) -> InsertStmt:
        """Build an ``INSERT ... ON CONFLICT DO NOTHING`` for the SQLite path.

        The PostgreSQL path uses ``COPY`` + ``INSERT ... SELECT`` (see
        ``_insert_many_pg_copy``), so this helper only needs to cover the
        unit-test SQLite backend (spec §7.1).
        """

        bind = self._session.get_bind()
        dialect_name = bind.dialect.name
        index_elements = ["symbol", "timeframe", "ts_utc", "source_id"]
        if dialect_name == "sqlite":
            sqlite_stmt = sqlite_insert(MarketDataCandleORM).values(list(rows))
            stmt: InsertStmt = sqlite_stmt.on_conflict_do_nothing(
                index_elements=index_elements,
            )
            return stmt
        raise NotImplementedError(
            f"market_data_candles repo DML fallback does not support dialect {dialect_name!r}",
        )


__all__ = ["MarketDataCandlesRepo"]
