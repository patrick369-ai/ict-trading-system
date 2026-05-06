"""``check_db_health`` snapshot tests with a faked async engine.

Per ``docs/m2/storage_layer_contract.md`` §10.3 acceptance, the health
helper has to model four degradation modes — healthy / extension missing
/ alembic head mismatch / DB unreachable — without hitting a real
PostgreSQL. The tests use a small typed fake (``_FakeAsyncEngine``) that
honors only the subset of :class:`AsyncEngine` that ``health.py`` calls,
so type-checkers stay happy via ``cast``.
"""

from __future__ import annotations

import asyncio
from collections.abc import AsyncIterator, Mapping, Sequence
from contextlib import asynccontextmanager
from typing import Any, cast

import pytest
from pydantic import ValidationError
from sqlalchemy.exc import OperationalError
from sqlalchemy.ext.asyncio import AsyncEngine

from ict_trader.storage.health import (
    StorageHealthSnapshot,
    check_db_health,
)

EXPECTED_HEAD = "0004_add_retention_policy"


class _FakeResult:
    def __init__(
        self,
        *,
        scalar: Any | None = None,
        rows: Sequence[tuple[Any, ...]] | None = None,
    ) -> None:
        self._scalar = scalar
        self._rows = list(rows or [])

    def scalar_one(self) -> Any:
        return self._scalar

    def scalar_one_or_none(self) -> Any:
        return self._scalar

    def all(self) -> list[tuple[Any, ...]]:
        return list(self._rows)


class _FakeConn:
    def __init__(
        self,
        *,
        responses: Mapping[str, _FakeResult],
        raise_on: Mapping[str, BaseException] | None = None,
        execute_delay: float = 0.0,
    ) -> None:
        self._responses = responses
        self._raise_on = dict(raise_on or {})
        self._delay = execute_delay

    async def execute(
        self, stmt: Any, params: Mapping[str, Any] | None = None
    ) -> _FakeResult:
        if self._delay:
            await asyncio.sleep(self._delay)
        sql = str(stmt)
        for needle, exc in self._raise_on.items():
            if needle in sql:
                raise exc
        for needle, result in self._responses.items():
            if needle in sql:
                return result
        raise AssertionError(f"unexpected SQL in fake: {sql!r}")


class _FakePool:
    def __init__(self, *, checkedout: int = 0, size: int = 0) -> None:
        self._checkedout = checkedout
        self._size = size

    def checkedout(self) -> int:
        return self._checkedout

    def size(self) -> int:
        return self._size


class _FakeAsyncEngine:
    def __init__(
        self,
        *,
        conn: _FakeConn,
        pool: _FakePool,
        connect_raises: BaseException | None = None,
    ) -> None:
        self._conn = conn
        self.pool = pool
        self._connect_raises = connect_raises

    @asynccontextmanager
    async def connect(self) -> AsyncIterator[_FakeConn]:
        if self._connect_raises is not None:
            raise self._connect_raises
        yield self._conn


def _healthy_responses(
    *,
    extensions: Sequence[str] = ("timescaledb", "vector"),
    alembic_head: str | None = EXPECTED_HEAD,
) -> dict[str, _FakeResult]:
    responses: dict[str, _FakeResult] = {
        "SELECT 1": _FakeResult(scalar=1),
        "pg_extension": _FakeResult(rows=[(name,) for name in extensions]),
    }
    if alembic_head is not None:
        responses["alembic_version"] = _FakeResult(scalar=alembic_head)
    return responses


def _engine_from(conn: _FakeConn, pool: _FakePool | None = None) -> AsyncEngine:
    """Cast helper so test code can pass the fake to ``check_db_health``."""

    fake = _FakeAsyncEngine(conn=conn, pool=pool or _FakePool(checkedout=2, size=5))
    return cast(AsyncEngine, fake)


@pytest.mark.asyncio
async def test_healthy_snapshot_when_all_subprobes_pass() -> None:
    conn = _FakeConn(responses=_healthy_responses())
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )

    assert isinstance(snapshot, StorageHealthSnapshot)
    assert snapshot.is_healthy is True
    assert snapshot.reachable is True
    assert snapshot.latency_ms is not None
    assert snapshot.latency_ms >= 0
    assert snapshot.connection_pool_in_use == 2
    assert snapshot.connection_pool_max == 5
    assert snapshot.extensions_present == {"timescaledb": True, "vector": True}
    assert snapshot.alembic_head == EXPECTED_HEAD
    assert snapshot.expected_alembic_head == EXPECTED_HEAD
    assert snapshot.alembic_head_match is True
    assert snapshot.error is None


@pytest.mark.asyncio
async def test_unhealthy_when_pgvector_extension_missing() -> None:
    conn = _FakeConn(
        responses=_healthy_responses(extensions=("timescaledb",)),
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is True
    assert snapshot.alembic_head_match is True
    assert snapshot.extensions_present == {
        "timescaledb": True,
        "vector": False,
    }
    assert snapshot.is_healthy is False
    assert snapshot.error is None


@pytest.mark.asyncio
async def test_unhealthy_when_alembic_head_diverges() -> None:
    conn = _FakeConn(
        responses=_healthy_responses(alembic_head="0001_init_extensions_and_schema"),
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is True
    assert snapshot.alembic_head == "0001_init_extensions_and_schema"
    assert snapshot.alembic_head_match is False
    assert snapshot.is_healthy is False


@pytest.mark.asyncio
async def test_unhealthy_when_alembic_version_table_is_missing() -> None:
    """Brand-new DB before migration: ``alembic_version`` doesn't exist
    yet, the probe must return None and is_healthy must drop."""

    base_responses = _healthy_responses()
    base_responses.pop("alembic_version", None)
    conn = _FakeConn(
        responses=base_responses,
        raise_on={
            "alembic_version": OperationalError(
                statement="select alembic_version", params=None, orig=Exception()
            )
        },
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is True
    assert snapshot.alembic_head is None
    assert snapshot.alembic_head_match is False
    assert snapshot.is_healthy is False


@pytest.mark.asyncio
async def test_unreachable_when_engine_connect_raises() -> None:
    conn = _FakeConn(responses={})
    fake_engine = _FakeAsyncEngine(
        conn=conn,
        pool=_FakePool(checkedout=0, size=5),
        connect_raises=OSError("connection refused"),
    )
    snapshot = await check_db_health(
        cast(AsyncEngine, fake_engine),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is False
    assert snapshot.is_healthy is False
    assert snapshot.error is not None
    assert "OSError" in snapshot.error
    # Pool stats still surface from the engine even when SQL probes fail.
    assert snapshot.connection_pool_max == 5


@pytest.mark.asyncio
async def test_unreachable_when_select_1_raises_sqlalchemy_error() -> None:
    conn = _FakeConn(
        responses={},
        raise_on={
            "SELECT 1": OperationalError(
                statement="SELECT 1", params=None, orig=Exception()
            )
        },
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is False
    assert snapshot.is_healthy is False
    assert snapshot.error is not None
    assert "SQLAlchemy" in snapshot.error


@pytest.mark.asyncio
async def test_timeout_marks_snapshot_unhealthy() -> None:
    """When SQL probes exceed the timeout, the snapshot must come back
    with ``is_healthy=False`` and an error mentioning the timeout — not
    an unhandled :class:`asyncio.TimeoutError` propagating to the caller."""

    conn = _FakeConn(
        responses=_healthy_responses(),
        execute_delay=0.5,
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
        timeout_seconds=0.05,
    )
    assert snapshot.is_healthy is False
    assert snapshot.error is not None
    assert "timeout" in snapshot.error


@pytest.mark.asyncio
async def test_pool_stats_reflect_engine_pool() -> None:
    conn = _FakeConn(responses=_healthy_responses())
    pool = _FakePool(checkedout=4, size=10)
    snapshot = await check_db_health(
        _engine_from(conn, pool=pool),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.connection_pool_in_use == 4
    assert snapshot.connection_pool_max == 10


@pytest.mark.asyncio
async def test_extensions_with_custom_expected_set() -> None:
    """Caller can scope the probe to additional extensions; missing
    ones must show up in ``extensions_present`` as False rather than
    being dropped silently."""

    conn = _FakeConn(
        responses={
            "SELECT 1": _FakeResult(scalar=1),
            "pg_extension": _FakeResult(rows=[("timescaledb",), ("vector",)]),
            "alembic_version": _FakeResult(scalar=EXPECTED_HEAD),
        },
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
        expected_extensions=("timescaledb", "vector", "pg_stat_statements"),
    )
    assert snapshot.extensions_present == {
        "timescaledb": True,
        "vector": True,
        "pg_stat_statements": False,
    }
    assert snapshot.is_healthy is False


@pytest.mark.asyncio
async def test_snapshot_is_frozen() -> None:
    conn = _FakeConn(responses=_healthy_responses())
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    with pytest.raises(ValidationError):
        snapshot.is_healthy = False


@pytest.mark.asyncio
async def test_returns_snapshot_even_when_select_1_returns_unexpected_value() -> None:
    """If the DB ever returns something other than 1 from SELECT 1 we
    treat the link as unreachable; defense against caching middleware
    or proxy swapping out the result."""

    conn = _FakeConn(
        responses={
            "SELECT 1": _FakeResult(scalar=99),
            "pg_extension": _FakeResult(rows=[("timescaledb",), ("vector",)]),
            "alembic_version": _FakeResult(scalar=EXPECTED_HEAD),
        },
    )
    snapshot = await check_db_health(
        _engine_from(conn),
        expected_alembic_head=EXPECTED_HEAD,
    )
    assert snapshot.reachable is False
    assert snapshot.is_healthy is False
