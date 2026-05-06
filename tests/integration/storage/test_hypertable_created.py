"""``market_data_candles`` is registered as a TimescaleDB hypertable.

Per ``docs/m2/storage_layer_contract.md`` §4.4 + §7.2 + INN-129 acceptance.
"""

from __future__ import annotations

import asyncio
from typing import Any

import pytest
from alembic import command

from tests.integration.storage.conftest import _to_asyncpg_dsn

pytestmark = pytest.mark.requires_timescaledb

EXPECTED_HYPERTABLE = "market_data_candles"
EXPECTED_CHUNK_INTERVAL_MICROSECONDS = 7 * 24 * 60 * 60 * 1_000_000  # 7 days


async def _fetch_hypertable_metadata(dsn: str) -> dict[str, Any] | None:
    import asyncpg  # type: ignore[import-untyped]

    conn = await asyncpg.connect(dsn=dsn)
    try:
        row = await conn.fetchrow(
            "SELECT hypertable_name, num_dimensions "
            "FROM timescaledb_information.hypertables "
            "WHERE hypertable_name = $1",
            EXPECTED_HYPERTABLE,
        )
        if row is None:
            return None
        chunk_interval = await conn.fetchval(
            "SELECT integer_interval "
            "FROM timescaledb_information.dimensions "
            "WHERE hypertable_name = $1 AND column_name = 'ts_utc'",
            EXPECTED_HYPERTABLE,
        )
        time_interval = await conn.fetchval(
            "SELECT time_interval "
            "FROM timescaledb_information.dimensions "
            "WHERE hypertable_name = $1 AND column_name = 'ts_utc'",
            EXPECTED_HYPERTABLE,
        )
        return {
            "hypertable_name": row["hypertable_name"],
            "num_dimensions": row["num_dimensions"],
            "integer_interval": chunk_interval,
            "time_interval": time_interval,
        }
    finally:
        await conn.close()


async def _compression_enabled(dsn: str) -> bool:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        row = await conn.fetchrow(
            "SELECT compress, compress_segmentby, compress_orderby "
            "FROM timescaledb_information.compression_settings "
            "WHERE hypertable_name = $1 "
            "LIMIT 1",
            EXPECTED_HYPERTABLE,
        )
        if row is None:
            row = await conn.fetchrow(
                "SELECT segmentby AS compress_segmentby, orderby AS compress_orderby "
                "FROM timescaledb_information.compression_settings "
                "WHERE hypertable_name = $1 "
                "LIMIT 1",
                EXPECTED_HYPERTABLE,
            )
        return row is not None
    finally:
        await conn.close()


async def _retention_policy_present(dsn: str) -> bool:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        row = await conn.fetchrow(
            "SELECT j.proc_name "
            "FROM timescaledb_information.jobs j "
            "WHERE j.hypertable_name = $1 "
            "  AND j.proc_name = 'policy_retention'",
            EXPECTED_HYPERTABLE,
        )
        return row is not None
    finally:
        await conn.close()


def test_hypertable_created_after_upgrade(
    alembic_config: object,
    database_url: str,
    clean_schema: None,
) -> None:
    command.upgrade(alembic_config, "head")  # type: ignore[arg-type]

    dsn = _to_asyncpg_dsn(database_url)
    metadata = asyncio.run(_fetch_hypertable_metadata(dsn))
    assert metadata is not None, (
        f"{EXPECTED_HYPERTABLE} must appear in "
        "timescaledb_information.hypertables after migration 0002 "
        "(see storage_layer_contract.md §4.4)"
    )
    assert metadata["hypertable_name"] == EXPECTED_HYPERTABLE
    assert metadata["num_dimensions"] >= 1

    assert asyncio.run(_compression_enabled(dsn)), (
        "compression must be enabled by migration 0003 "
        "(see storage_layer_contract.md §4.5)"
    )
    assert asyncio.run(_retention_policy_present(dsn)), (
        "retention policy must be added by migration 0004 "
        "(see storage_layer_contract.md §4.5)"
    )
