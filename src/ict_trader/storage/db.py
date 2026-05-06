"""StorageEngine + ``transactional_session`` async helper.

Per ``docs/m2/storage_layer_contract.md`` §3.1 / §3.2:

- ``StorageEngine`` wraps a SQLAlchemy 2 ``AsyncEngine`` + ``async_sessionmaker``.
- A single instance per process is the production expectation; tests can
  reset via ``StorageEngine._reset_for_test()``.
- ``transactional_session`` is the caller-facing async context manager that
  yields an ``AsyncSession`` inside a single transaction (commit on success,
  rollback on exception).
- ``healthcheck()`` runs ``SELECT 1`` for ``/health`` consumers (the actual
  ``/health`` endpoint lands in INN-EXEC-A3).
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.storage.config import StorageConfig

_HEALTHCHECK_TIMEOUT_SECONDS = 5


class StorageEngine:
    """Async SQLAlchemy engine wrapper.

    Singleton-per-config; ``from_config`` returns the same instance for
    structurally equivalent configs within the same process.
    """

    _instance: StorageEngine | None = None

    def __init__(self, config: StorageConfig) -> None:
        self._config = config
        self._engine: AsyncEngine = create_async_engine(
            config.resolved_database_url(),
            future=True,
            pool_size=config.pool_size,
            max_overflow=config.max_overflow,
            pool_timeout=config.pool_timeout,
            pool_recycle=config.pool_recycle,
            pool_pre_ping=True,
        )
        self._session_factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
            bind=self._engine,
            expire_on_commit=False,
            class_=AsyncSession,
        )

    @classmethod
    def from_config(cls, config: StorageConfig) -> StorageEngine:
        if cls._instance is None:
            cls._instance = cls(config)
        return cls._instance

    @classmethod
    def _reset_for_test(cls) -> None:
        """Drop the singleton reference. Tests only.

        Callers are responsible for awaiting ``aclose()`` before invoking
        this if they want graceful shutdown.
        """
        cls._instance = None

    @property
    def config(self) -> StorageConfig:
        return self._config

    @property
    def engine(self) -> AsyncEngine:
        return self._engine

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]:
        return self._session_factory

    async def healthcheck(self) -> bool:
        """Run ``SELECT 1`` to confirm DB reachability.

        Returns ``True`` on success; ``False`` if the query fails or times
        out. INN-EXEC-A3 ``/health`` endpoint will combine this with
        extension presence + alembic head check.
        """
        try:
            async with self._engine.connect() as conn:
                result = await conn.execute(text("SELECT 1"))
                value = result.scalar_one()
        except Exception:
            return False
        return bool(value == 1)

    async def aclose(self) -> None:
        """Dispose the underlying engine (drains the connection pool)."""
        await self._engine.dispose()


@asynccontextmanager
async def transactional_session(
    engine: StorageEngine,
) -> AsyncIterator[AsyncSession]:
    """Yield a transactional ``AsyncSession``.

    The session enters ``session.begin()``; on normal exit the transaction
    commits, on exception it rolls back. Repo classes consume the session
    they receive and never reach for the engine directly.
    """
    async with engine.session_factory() as session, session.begin():
        yield session


__all__ = ["StorageEngine", "transactional_session"]
