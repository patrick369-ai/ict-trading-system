"""``ict-trader db-init`` — idempotent DB schema initializer.

Per ``docs/m2/cli_layer_contract.md`` §2.6.

Five-step sequence:

1. Load ``StorageConfig`` from ``config_dir / system.yaml``.
2. ``alembic upgrade head`` via the programmatic API
   (``alembic.command.upgrade``) — avoids PATH dependency on the
   ``alembic`` console script.
3. Verify required PG extensions (``timescaledb``, ``vector``).
4. Verify the hypertable ``market_data_candles`` exists.
5. Verify code-side alembic head matches the DB-side head.

``--skip-smoke`` runs only step 2; otherwise step 3-5 must all pass.

Exit code matrix (per spec §2.6):

- ``0``: all steps green; JSON status line emitted to stdout.
- ``1``: any step failed; structured error JSON emitted to stderr.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from pathlib import Path
from typing import Any

import typer

logger = logging.getLogger("ict_trader.cli.db_init")


def _load_storage_config(config_dir: Path) -> Any:
    from ict_trader.storage import StorageConfig

    return StorageConfig.from_yaml(config_dir / "system.yaml")


def _alembic_config_factory(storage_cfg: Any, migrations_dir: Path) -> Any:
    """Build an Alembic ``Config`` pointed at our ``migrations/`` directory."""

    from alembic.config import Config

    cfg = Config()
    cfg.set_main_option("script_location", str(migrations_dir))
    cfg.set_main_option(
        "sqlalchemy.url", storage_cfg.sync_database_url()
    )
    return cfg


def _resolve_migrations_dir() -> Path:
    """Pick the ``migrations/`` directory matching the current process."""

    candidates = (
        Path.cwd() / "migrations",
        Path(__file__).resolve().parents[4] / "migrations",
    )
    for candidate in candidates:
        if candidate.is_dir():
            return candidate
    raise FileNotFoundError(
        "alembic migrations directory not found; expected one of "
        f"{[str(c) for c in candidates]}",
    )


def _alembic_upgrade(alembic_cfg: Any) -> None:
    from alembic import command

    command.upgrade(alembic_cfg, "head")


async def _verify_extensions(storage_cfg: Any) -> dict[str, bool]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(storage_cfg.resolved_database_url(), future=True)
    expected = ("timescaledb", "vector")
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT extname FROM pg_extension WHERE extname = ANY(:names)"
                ),
                {"names": list(expected)},
            )
            installed = {row[0] for row in result.all()}
    finally:
        await engine.dispose()
    return {ext: ext in installed for ext in expected}


async def _verify_hypertables(storage_cfg: Any) -> list[str]:
    from sqlalchemy import text
    from sqlalchemy.ext.asyncio import create_async_engine

    engine = create_async_engine(storage_cfg.resolved_database_url(), future=True)
    try:
        async with engine.connect() as conn:
            result = await conn.execute(
                text(
                    "SELECT hypertable_name FROM timescaledb_information.hypertables"
                )
            )
            return [row[0] for row in result.all()]
    finally:
        await engine.dispose()


def _alembic_head_match(storage_cfg: Any, alembic_cfg: Any) -> tuple[str, str | None, bool]:
    from alembic.runtime.migration import MigrationContext
    from alembic.script import ScriptDirectory
    from sqlalchemy import create_engine

    code_head = ScriptDirectory.from_config(alembic_cfg).get_current_head() or ""
    engine = create_engine(storage_cfg.sync_database_url(), future=True)
    try:
        with engine.connect() as conn:
            ctx = MigrationContext.configure(conn)
            db_head = ctx.get_current_revision()
    finally:
        engine.dispose()
    return code_head, db_head, code_head == db_head and bool(code_head)


def run_db_init(
    *,
    config_dir: Path,
    skip_smoke: bool = False,
    storage_config_loader: Any | None = None,
    alembic_upgrade_fn: Any | None = None,
    extensions_probe: Any | None = None,
    hypertables_probe: Any | None = None,
    head_match_probe: Any | None = None,
    migrations_dir_factory: Any | None = None,
) -> tuple[int, dict[str, Any]]:
    """Run the 5-step db-init sequence; return ``(exit_code, payload)``.

    Each probe is injectable so unit tests can run the whole sequence
    without booting PostgreSQL. The Typer callback wires real probes
    by default and never injects.
    """

    payload: dict[str, Any] = {"status": "pending", "steps": {}}

    storage_loader = storage_config_loader or _load_storage_config
    try:
        storage_cfg = storage_loader(config_dir)
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step1_storage_config_load_failed: {exc}"
        return 1, payload
    payload["steps"]["1_storage_config"] = "ok"

    migrations_dir_fn = migrations_dir_factory or _resolve_migrations_dir
    try:
        migrations_dir = migrations_dir_fn()
        alembic_cfg = _alembic_config_factory(storage_cfg, migrations_dir)
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step2_alembic_config_failed: {exc}"
        return 1, payload

    upgrade_fn = alembic_upgrade_fn or _alembic_upgrade
    try:
        upgrade_fn(alembic_cfg)
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step2_alembic_upgrade_failed: {exc}"
        return 1, payload
    payload["steps"]["2_alembic_upgrade"] = "ok"

    if skip_smoke:
        payload["status"] = "ok"
        payload["skip_smoke"] = True
        return 0, payload

    ext_probe = extensions_probe or _verify_extensions
    try:
        extensions = asyncio.run(ext_probe(storage_cfg))
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step3_extension_probe_failed: {exc}"
        return 1, payload
    payload["extensions"] = extensions
    if not all(extensions.get(ext, False) for ext in ("timescaledb", "vector")):
        payload["status"] = "error"
        payload["error"] = (
            f"step3_extensions_missing extensions={extensions}"
        )
        return 1, payload
    payload["steps"]["3_extensions"] = "ok"

    htables_probe = hypertables_probe or _verify_hypertables
    try:
        hypertables = asyncio.run(htables_probe(storage_cfg))
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step4_hypertable_probe_failed: {exc}"
        return 1, payload
    payload["hypertables"] = hypertables
    if "market_data_candles" not in hypertables:
        payload["status"] = "error"
        payload["error"] = (
            f"step4_hypertable_market_data_candles_missing hypertables={hypertables}"
        )
        return 1, payload
    payload["steps"]["4_hypertable"] = "ok"

    head_probe = head_match_probe or _alembic_head_match
    try:
        code_head, db_head, ok = head_probe(storage_cfg, alembic_cfg)
    except Exception as exc:
        payload["status"] = "error"
        payload["error"] = f"step5_head_match_probe_failed: {exc}"
        return 1, payload
    payload["alembic_head"] = code_head
    payload["alembic_head_db"] = db_head
    if not ok:
        payload["status"] = "error"
        payload["error"] = (
            f"step5_head_mismatch code={code_head!r} db={db_head!r}"
        )
        return 1, payload
    payload["steps"]["5_head_match"] = "ok"

    payload["status"] = "ok"
    return 0, payload


def run(
    config_dir: Path = typer.Option(
        Path("config"),
        "--config-dir",
        help="Config directory containing system.yaml.",
    ),
    skip_smoke: bool = typer.Option(
        False,
        "--skip-smoke",
        help="Run alembic upgrade only; skip extension / hypertable / head verification.",
    ),
) -> None:
    """Initialize the database schema (alembic upgrade + smoke checks)."""

    exit_code, payload = run_db_init(
        config_dir=config_dir, skip_smoke=skip_smoke
    )
    out = sys.stdout if exit_code == 0 else sys.stderr
    json.dump(payload, out, sort_keys=True)
    out.write("\n")
    raise typer.Exit(code=exit_code)


__all__ = ["run", "run_db_init"]
