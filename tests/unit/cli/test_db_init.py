"""Tests for ``ict-trader db-init`` subcommand.

Per ``docs/m2/cli_layer_contract.md`` §2.6 — exit code matrix across
the 5 steps with all probes injected so PostgreSQL is not required.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest
from typer.testing import CliRunner

from ict_trader.cli import app
from ict_trader.cli.commands import db_init as db_init_cmd
from ict_trader.cli.commands.db_init import run_db_init

runner = CliRunner()


class _StubStorage:
    def resolved_database_url(self) -> str:
        return "postgresql+asyncpg://stub/db"

    def sync_database_url(self) -> str:
        return "postgresql://stub/db"


def _stub_storage_loader(_path: Path) -> _StubStorage:
    return _StubStorage()


def _stub_migrations_dir() -> Path:
    return Path("/tmp/migrations")


def _stub_alembic_upgrade(_cfg: Any) -> None:
    return None


async def _ext_ok(_cfg: Any) -> dict[str, bool]:
    return {"timescaledb": True, "vector": True}


async def _ext_missing_vector(_cfg: Any) -> dict[str, bool]:
    return {"timescaledb": True, "vector": False}


async def _hypertables_ok(_cfg: Any) -> list[str]:
    return ["market_data_candles"]


async def _hypertables_missing(_cfg: Any) -> list[str]:
    return ["something_else"]


def _head_ok(_storage: Any, _alembic_cfg: Any) -> tuple[str, str | None, bool]:
    return ("0004_add_retention_policy", "0004_add_retention_policy", True)


def _head_mismatch(_storage: Any, _alembic_cfg: Any) -> tuple[str, str | None, bool]:
    return ("0004", "0001", False)


def test_run_db_init_all_green(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )
    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_stub_alembic_upgrade,
        extensions_probe=_ext_ok,
        hypertables_probe=_hypertables_ok,
        head_match_probe=_head_ok,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 0
    assert payload["status"] == "ok"
    assert payload["steps"] == {
        "1_storage_config": "ok",
        "2_alembic_upgrade": "ok",
        "3_extensions": "ok",
        "4_hypertable": "ok",
        "5_head_match": "ok",
    }
    assert payload["alembic_head"] == "0004_add_retention_policy"


def test_run_db_init_alembic_failure(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )

    def _broken(_cfg: Any) -> None:
        raise RuntimeError("alembic boom")

    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_broken,
        extensions_probe=_ext_ok,
        hypertables_probe=_hypertables_ok,
        head_match_probe=_head_ok,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 1
    assert payload["status"] == "error"
    assert "step2_alembic_upgrade_failed" in payload["error"]


def test_run_db_init_extension_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )
    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_stub_alembic_upgrade,
        extensions_probe=_ext_missing_vector,
        hypertables_probe=_hypertables_ok,
        head_match_probe=_head_ok,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 1
    assert "step3_extensions_missing" in payload["error"]


def test_run_db_init_hypertable_missing(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )
    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_stub_alembic_upgrade,
        extensions_probe=_ext_ok,
        hypertables_probe=_hypertables_missing,
        head_match_probe=_head_ok,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 1
    assert "step4_hypertable_market_data_candles_missing" in payload["error"]


def test_run_db_init_head_mismatch(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )
    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_stub_alembic_upgrade,
        extensions_probe=_ext_ok,
        hypertables_probe=_hypertables_ok,
        head_match_probe=_head_mismatch,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 1
    assert "step5_head_mismatch" in payload["error"]


def test_run_db_init_skip_smoke(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        db_init_cmd, "_alembic_config_factory", lambda *_a, **_k: object()
    )
    exit_code, payload = run_db_init(
        config_dir=Path("config"),
        skip_smoke=True,
        storage_config_loader=_stub_storage_loader,
        alembic_upgrade_fn=_stub_alembic_upgrade,
        migrations_dir_factory=_stub_migrations_dir,
    )
    assert exit_code == 0
    assert payload["status"] == "ok"
    assert payload["skip_smoke"] is True
    assert "extensions" not in payload


def test_db_init_subcommand_exit_code_propagates(monkeypatch: pytest.MonkeyPatch) -> None:
    def _fake_run_db_init(*, config_dir: Path, skip_smoke: bool) -> tuple[int, dict[str, Any]]:
        return 1, {"status": "error", "error": "synthetic"}

    monkeypatch.setattr(db_init_cmd, "run_db_init", _fake_run_db_init)
    result = runner.invoke(app, ["db-init"])
    assert result.exit_code == 1
