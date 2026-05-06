"""Storage healthcheck helper.

Per ``docs/m2/storage_layer_contract.md`` §8.1 + ``docs/m2/cli_layer_contract.md``
§4.3, the storage layer exposes a snapshot the CLI ``/health`` endpoint maps
1:1 onto the ``database`` segment of its JSON response. The endpoint itself
lands in INN-EXEC-CLI2; this module is the helper INN-EXEC-A3 ships so that
batch can wire in without re-implementing PG probes.

The snapshot covers four sub-checks:

1. Reachability — ``SELECT 1`` succeeded within the timeout budget.
2. Extension presence — ``timescaledb`` and ``vector`` both installed
   (per spec §1.1 storage class invariants).
3. Alembic head match — the ``alembic_version`` row in the DB equals the
   code-side head revision (the daemon refuses to serve traffic when this
   diverges, per spec §4.6 + §9.1 ``head_revision_required``).
4. Connection pool stats — used / configured size, useful both for the
   ``/health`` JSON and the prometheus ``db_connection_pool_size`` Gauge
   in :mod:`ict_trader.storage.metrics`.

The function intentionally does not register prometheus metrics itself —
those land at the CLI ``/metrics`` mounting point (per spec §10.3 and the
note in :mod:`ict_trader.storage.metrics`).
"""

from __future__ import annotations

import asyncio
import time
from collections.abc import Sequence
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import text
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncConnection, AsyncEngine

DEFAULT_EXPECTED_EXTENSIONS: tuple[str, ...] = ("timescaledb", "vector")
DEFAULT_HEALTHCHECK_TIMEOUT_SECONDS: float = 5.0


class StorageHealthSnapshot(BaseModel):
    """Cross-stage storage health summary.

    Field semantics are locked by ``storage_layer_contract.md`` §8.1 +
    §10.3 acceptance. ``alembic_head_match`` and ``reachable`` are
    derived eagerly so the CLI ``/health`` endpoint (INN-EXEC-CLI2) can
    map field-by-field without re-deriving anything.
    """

    model_config = ConfigDict(frozen=True)

    is_healthy: bool
    reachable: bool
    latency_ms: int | None = None
    connection_pool_in_use: int = 0
    connection_pool_max: int = 0
    extensions_present: dict[str, bool] = Field(default_factory=dict)
    alembic_head: str | None = None
    expected_alembic_head: str
    alembic_head_match: bool
    error: str | None = None


def get_expected_alembic_head() -> str:
    """Resolve the code-side alembic head revision from ``migrations/``.

    Reads ``alembic.script.ScriptDirectory`` so the value automatically
    follows new migrations as they land in ``migrations/versions/``;
    callers (daemon startup, ``check_db_health``) get a single source of
    truth.

    Raises ``RuntimeError`` if the migrations directory cannot be located
    or has no head revision — both are ``head_revision_required=true``
    failure modes per spec §9.1, never silently masked.
    """

    from alembic.config import Config
    from alembic.script import ScriptDirectory

    candidates = (
        Path(__file__).resolve().parents[3] / "migrations",
        Path.cwd() / "migrations",
    )
    migrations_dir = next((p for p in candidates if p.is_dir()), None)
    if migrations_dir is None:
        raise RuntimeError(
            "alembic migrations directory not found; expected one of: "
            f"{[str(c) for c in candidates]}",
        )

    cfg = Config()
    cfg.set_main_option("script_location", str(migrations_dir))
    script = ScriptDirectory.from_config(cfg)
    head = script.get_current_head()
    if head is None:
        raise RuntimeError(
            f"alembic ScriptDirectory at {migrations_dir} has no head revision",
        )
    return head


async def _probe_select_1(conn: AsyncConnection) -> bool:
    result = await conn.execute(text("SELECT 1"))
    return bool(result.scalar_one() == 1)


async def _probe_extensions(
    conn: AsyncConnection, names: Sequence[str]
) -> dict[str, bool]:
    if not names:
        return {}
    result = await conn.execute(
        text(
            "SELECT extname FROM pg_extension WHERE extname = ANY(:names)",
        ),
        {"names": list(names)},
    )
    installed = {row[0] for row in result.all()}
    return {name: name in installed for name in names}


async def _probe_alembic_head(conn: AsyncConnection) -> str | None:
    """Read the ``alembic_version.version_num`` row, if any.

    Missing row / missing table both return ``None`` rather than
    propagating, since "DB exists but migration never ran" is an
    expected state caught downstream by ``alembic_head_match`` going
    false (per spec §8.1).
    """

    try:
        result = await conn.execute(
            text("SELECT version_num FROM alembic_version LIMIT 1"),
        )
    except SQLAlchemyError:
        return None
    return result.scalar_one_or_none()


def _read_pool_stats(engine: AsyncEngine) -> tuple[int, int]:
    """Return ``(in_use, configured_size)`` for the engine's pool.

    Both values fall back to ``0`` when the underlying pool does not
    expose the matching method (``NullPool`` etc.); the caller treats
    this as a degraded-but-not-fatal observation.
    """

    pool = engine.pool
    checkedout = getattr(pool, "checkedout", None)
    size = getattr(pool, "size", None)
    in_use = checkedout() if callable(checkedout) else 0
    max_size = size() if callable(size) else 0
    return int(in_use), int(max_size)


async def check_db_health(
    engine: AsyncEngine,
    *,
    expected_alembic_head: str,
    expected_extensions: Sequence[str] = DEFAULT_EXPECTED_EXTENSIONS,
    timeout_seconds: float = DEFAULT_HEALTHCHECK_TIMEOUT_SECONDS,
) -> StorageHealthSnapshot:
    """Probe the storage backend and return a :class:`StorageHealthSnapshot`.

    The function is timeout-bounded (spec §3.1: 5s budget). On any
    transport / SQL / timeout failure it returns a snapshot with
    ``is_healthy=False`` and a non-null ``error`` rather than raising —
    callers (``/health`` endpoint, daemon startup gate) decide whether
    to log / alert / fail-closed.
    """

    pool_in_use, pool_max = _read_pool_stats(engine)

    reachable = False
    latency_ms: int | None = None
    extensions_present: dict[str, bool] = {ext: False for ext in expected_extensions}
    alembic_head: str | None = None
    error: str | None = None

    start = time.perf_counter()
    try:
        async with asyncio.timeout(timeout_seconds):
            async with engine.connect() as conn:
                reachable = await _probe_select_1(conn)
                latency_ms = int((time.perf_counter() - start) * 1000)
                extensions_present = await _probe_extensions(
                    conn, expected_extensions
                )
                alembic_head = await _probe_alembic_head(conn)
    except TimeoutError:
        error = f"timeout after {timeout_seconds:.1f}s"
        reachable = False
        if latency_ms is None:
            latency_ms = int((time.perf_counter() - start) * 1000)
    except SQLAlchemyError as exc:
        error = f"SQLAlchemyError: {exc.__class__.__name__}"
        reachable = False
    except OSError as exc:
        error = f"OSError: {exc.__class__.__name__}"
        reachable = False

    alembic_head_match = (
        alembic_head is not None and alembic_head == expected_alembic_head
    )
    is_healthy = (
        reachable
        and all(extensions_present.get(name, False) for name in expected_extensions)
        and alembic_head_match
    )

    return StorageHealthSnapshot(
        is_healthy=is_healthy,
        reachable=reachable,
        latency_ms=latency_ms,
        connection_pool_in_use=pool_in_use,
        connection_pool_max=pool_max,
        extensions_present=extensions_present,
        alembic_head=alembic_head,
        expected_alembic_head=expected_alembic_head,
        alembic_head_match=alembic_head_match,
        error=error,
    )


__all__ = [
    "DEFAULT_EXPECTED_EXTENSIONS",
    "DEFAULT_HEALTHCHECK_TIMEOUT_SECONDS",
    "StorageHealthSnapshot",
    "check_db_health",
    "get_expected_alembic_head",
]
