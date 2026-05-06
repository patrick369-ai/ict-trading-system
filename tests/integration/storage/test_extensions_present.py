"""``timescaledb`` + ``vector`` extension presence after ``alembic upgrade head``.

Per ``docs/m2/storage_layer_contract.md`` §7.2 + INN-129 acceptance.
"""

from __future__ import annotations

import asyncio

import pytest
from alembic import command

from tests.integration.storage.conftest import _to_asyncpg_dsn

pytestmark = pytest.mark.requires_timescaledb


async def _fetch_extensions(dsn: str) -> set[str]:
    import asyncpg  # type: ignore[import-untyped]

    conn = await asyncpg.connect(dsn=dsn)
    try:
        rows = await conn.fetch(
            "SELECT extname FROM pg_extension "
            "WHERE extname IN ('timescaledb', 'vector')",
        )
    finally:
        await conn.close()
    return {row["extname"] for row in rows}


def test_extensions_present_after_upgrade(
    alembic_config: object,
    database_url: str,
    clean_schema: None,
) -> None:
    command.upgrade(alembic_config, "head")  # type: ignore[arg-type]

    dsn = _to_asyncpg_dsn(database_url)
    extensions = asyncio.run(_fetch_extensions(dsn))

    assert "timescaledb" in extensions, (
        "TimescaleDB extension must be enabled after migration 0001 "
        "(see storage_layer_contract.md §4.3)"
    )
    assert "vector" in extensions, (
        "pgvector extension must be enabled after migration 0001 "
        "(see storage_layer_contract.md §4.3)"
    )
