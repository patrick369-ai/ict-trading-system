"""Alembic env.py — async-aware, asyncpg-backed.

Per ``docs/m2/storage_layer_contract.md`` §4.2:

- ``DATABASE_URL`` env var is the canonical source for the connection
  string (so service operators control credentials via env, not yaml).
- The URL is normalized to the asyncpg driver (``postgresql+asyncpg://``).
- ``run_migrations_online()`` runs synchronously inside an async runner via
  ``connection.run_sync(do_migrations)``.
- Auto-generate is disabled at the policy level (spec §11 item 12);
  ``target_metadata`` is exposed only so ``alembic stamp`` / introspection
  helpers can read the schema namespace.
"""

from __future__ import annotations

import asyncio
import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import pool
from sqlalchemy.engine import Connection
from sqlalchemy.ext.asyncio import async_engine_from_config

from ict_trader.storage.models import Base

config = context.config

if config.config_file_name is not None:
    fileConfig(config.config_file_name)


def _normalize_to_asyncpg(url: str) -> str:
    """Force the URL onto the asyncpg driver so engine creation matches prod."""
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    if url.startswith("postgres://"):
        return url.replace("postgres://", "postgresql+asyncpg://", 1)
    return url


def _resolve_url() -> str:
    raw = os.environ.get("DATABASE_URL") or config.get_main_option("sqlalchemy.url")
    if not raw or raw.startswith("driver://"):
        raise RuntimeError(
            "DATABASE_URL env var must be set for alembic migrations "
            "(see docs/m2/storage_layer_contract.md §4.2 / §9)",
        )
    return _normalize_to_asyncpg(raw)


target_metadata = Base.metadata


def run_migrations_offline() -> None:
    """Render SQL without a live DB connection.

    Useful for ``alembic upgrade head --sql`` previews. The SQL emitted is
    PostgreSQL-flavored; raw ``op.execute(...)`` snippets that depend on
    TimescaleDB / pgvector simply pass through.
    """
    url = _resolve_url().replace("postgresql+asyncpg://", "postgresql://", 1)
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        dialect_opts={"paramstyle": "named"},
        compare_type=True,
    )

    with context.begin_transaction():
        context.run_migrations()


def do_run_migrations(connection: Connection) -> None:
    context.configure(
        connection=connection,
        target_metadata=target_metadata,
        compare_type=True,
        render_as_batch=False,
    )
    with context.begin_transaction():
        context.run_migrations()


async def run_async_migrations() -> None:
    section = config.get_section(config.config_ini_section, {})
    section["sqlalchemy.url"] = _resolve_url()
    connectable = async_engine_from_config(
        section,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
        future=True,
    )
    try:
        async with connectable.connect() as connection:
            await connection.run_sync(do_run_migrations)
    finally:
        await connectable.dispose()


def run_migrations_online() -> None:
    asyncio.run(run_async_migrations())


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
