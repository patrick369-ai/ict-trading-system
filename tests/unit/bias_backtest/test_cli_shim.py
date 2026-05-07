"""Unit tests for the ``ict_trader.bias_backtest.cli`` shim."""

from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout

import pytest

from ict_trader.bias_backtest import cli


def test_engine_alias_expands_all_to_explicit_list() -> None:
    expanded = cli._expand_engine_alias(["--engine", "all", "--fixture-dir", "x"])
    assert expanded == [
        "--engine",
        "daily,weekly,session,intraday,aggregator",
        "--fixture-dir",
        "x",
    ]


def test_engine_alias_passthrough_for_explicit_engine() -> None:
    expanded = cli._expand_engine_alias(["--engine", "daily", "--fixture-dir", "x"])
    assert expanded == ["--engine", "daily", "--fixture-dir", "x"]


def test_cli_help_does_not_raise_module_not_found() -> None:
    """``--help`` proves the harness module is importable from the CLI shim."""

    stdout = io.StringIO()
    stderr = io.StringIO()
    with pytest.raises(SystemExit) as exc_info:
        with redirect_stdout(stdout), redirect_stderr(stderr):
            cli.main(["--help"])
    # ``argparse --help`` exits with code 0.
    assert exc_info.value.code == 0
    output = stdout.getvalue() + stderr.getvalue()
    assert "Bias backtest harness" in output
