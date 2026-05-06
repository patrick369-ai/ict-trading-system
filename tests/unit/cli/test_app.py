"""Typer ``app`` registration tests.

Per ``docs/m2/cli_layer_contract.md`` §6.1 — verifies the 5 v0
subcommands are wired and ``--help`` works for each without triggering
import-time side effects.
"""

from __future__ import annotations

from typer.testing import CliRunner

from ict_trader.cli import app

runner = CliRunner()


def test_app_help_lists_five_subcommands() -> None:
    result = runner.invoke(app, ["--help"])
    assert result.exit_code == 0
    for name in ("paper-run", "replay", "status", "bias", "db-init"):
        assert name in result.stdout, f"{name} missing from --help output"


def test_paper_run_help() -> None:
    result = runner.invoke(app, ["paper-run", "--help"])
    assert result.exit_code == 0
    assert "--instrument" in result.stdout
    assert "--mode" in result.stdout
    assert "--config-dir" in result.stdout


def test_replay_help() -> None:
    result = runner.invoke(app, ["replay", "--help"])
    assert result.exit_code == 0
    assert "--instrument" in result.stdout
    assert "--mode" in result.stdout
    assert "--output-dir" in result.stdout


def test_status_help() -> None:
    result = runner.invoke(app, ["status", "--help"])
    assert result.exit_code == 0
    assert "--symbol" in result.stdout
    assert "--limit" in result.stdout
    assert "--output" in result.stdout


def test_bias_help() -> None:
    result = runner.invoke(app, ["bias", "--help"])
    assert result.exit_code == 0
    assert "--symbol" in result.stdout
    assert "--force-rerun" in result.stdout


def test_db_init_help() -> None:
    result = runner.invoke(app, ["db-init", "--help"])
    assert result.exit_code == 0
    assert "--config-dir" in result.stdout
    assert "--skip-smoke" in result.stdout


def test_app_main_callable() -> None:
    """``main`` must be callable without bind side effects when no args."""

    from ict_trader.cli import main

    assert callable(main)
