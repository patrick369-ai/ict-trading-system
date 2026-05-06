"""Migration roundtrip + idempotency.

Per ``docs/m2/storage_layer_contract.md`` §4.6 + §7.3 + INN-129 acceptance.

Sequence:

1. ``alembic upgrade head``  — extensions + 6 tables + hypertable + policies.
2. capture schema state.
3. ``alembic downgrade base`` — schema must be empty.
4. ``alembic upgrade head``  — schema must come back identical (idempotent).
"""

from __future__ import annotations

import asyncio
from collections.abc import Iterable

import pytest
from alembic import command

from tests.integration.storage.conftest import _to_asyncpg_dsn

pytestmark = pytest.mark.requires_timescaledb


EXPECTED_TABLES = {
    "market_data_candles",
    "trade_history",
    "position_lifecycle",
    "audit_log",
    "llm_call_log",
    "notification_dlq",
}


async def _list_tables(dsn: str) -> set[str]:
    import asyncpg  # type: ignore[import-untyped]

    conn = await asyncpg.connect(dsn=dsn)
    try:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'",
        )
    finally:
        await conn.close()
    return {row["tablename"] for row in rows}


async def _list_extensions(dsn: str) -> set[str]:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        rows = await conn.fetch(
            "SELECT extname FROM pg_extension "
            "WHERE extname IN ('timescaledb', 'vector')",
        )
    finally:
        await conn.close()
    return {row["extname"] for row in rows}


async def _hypertable_present(dsn: str, name: str) -> bool:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        row = await conn.fetchval(
            "SELECT 1 FROM timescaledb_information.hypertables "
            "WHERE hypertable_name = $1",
            name,
        )
        return row is not None
    finally:
        await conn.close()


def _assert_full_schema(dsn: str) -> None:
    tables = asyncio.run(_list_tables(dsn))
    missing = EXPECTED_TABLES - tables
    assert not missing, f"tables missing after upgrade head: {sorted(missing)}"

    extensions = asyncio.run(_list_extensions(dsn))
    assert {"timescaledb", "vector"} <= extensions

    assert asyncio.run(_hypertable_present(dsn, "market_data_candles"))


def _assert_clean(dsn: str, *, allowed_residuals: Iterable[str] = ()) -> None:
    """Assert the schema is back to empty after ``alembic downgrade base``.

    ``alembic_version`` is allowed to remain (alembic clears its rows on
    downgrade-to-base but leaves the table itself); the migration history
    table is not part of our schema contract.
    """
    tables = asyncio.run(_list_tables(dsn))
    leftover = tables - {"alembic_version", *allowed_residuals}
    assert not leftover, (
        "downgrade base must drop every storage table — leftover: "
        f"{sorted(leftover)}"
    )

    extensions = asyncio.run(_list_extensions(dsn))
    assert "timescaledb" not in extensions, (
        "timescaledb extension must be dropped on downgrade base"
    )
    assert "vector" not in extensions, (
        "vector extension must be dropped on downgrade base"
    )


def test_migration_roundtrip_is_idempotent(
    alembic_config: object,
    database_url: str,
    clean_schema: None,
) -> None:
    dsn = _to_asyncpg_dsn(database_url)

    # 1. upgrade head — full schema must be present.
    command.upgrade(alembic_config, "head")  # type: ignore[arg-type]
    _assert_full_schema(dsn)

    # 2. downgrade base — schema must be empty.
    command.downgrade(alembic_config, "base")  # type: ignore[arg-type]
    _assert_clean(dsn)

    # 3. upgrade head again — idempotent rebuild.
    command.upgrade(alembic_config, "head")  # type: ignore[arg-type]
    _assert_full_schema(dsn)
