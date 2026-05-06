"""Tests for ``ict-trader bias`` subcommand."""

from __future__ import annotations

import json
from typing import Any

import pytest
from typer.testing import CliRunner

from ict_trader.cli import app
from ict_trader.cli.commands import bias as bias_cmd

runner = CliRunner()


class _FakeBiasResult:
    def __init__(self, *, direction: str = "BULLISH", cache_hit: bool = False) -> None:
        self.bias_direction = direction
        self.cache_hit = cache_hit

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        return {"bias_direction": self.bias_direction, "cache_hit": self.cache_hit}


def _patch_run_once(monkeypatch: pytest.MonkeyPatch, result: Any) -> None:
    async def _run_once(*, symbol: str, force_rerun: bool) -> Any:
        assert symbol
        return result

    monkeypatch.setattr(bias_cmd, "_resolve_run_once", lambda: _run_once)


def test_bias_returns_json(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_run_once(monkeypatch, _FakeBiasResult())
    result = runner.invoke(app, ["bias", "--symbol", "NQ"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["bias_direction"] == "BULLISH"


def test_bias_force_rerun_flag(monkeypatch: pytest.MonkeyPatch) -> None:
    captured: dict[str, bool] = {}

    async def _run_once(*, symbol: str, force_rerun: bool) -> dict[str, Any]:
        captured["force_rerun"] = force_rerun
        return {"bias_direction": "NEUTRAL"}

    monkeypatch.setattr(bias_cmd, "_resolve_run_once", lambda: _run_once)
    result = runner.invoke(app, ["bias", "--force-rerun"])
    assert result.exit_code == 0
    assert captured["force_rerun"] is True


def test_bias_missing_run_once_returns_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    def _missing() -> Any:
        raise RuntimeError(
            "ict_trader.bias_engine.daily.run_once is not implemented yet"
        )

    monkeypatch.setattr(bias_cmd, "_resolve_run_once", _missing)
    result = runner.invoke(app, ["bias"])
    assert result.exit_code == 1


def test_bias_run_failure_returns_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _broken(*, symbol: str, force_rerun: bool) -> Any:
        raise RuntimeError("LLM provider chain exhausted")

    monkeypatch.setattr(bias_cmd, "_resolve_run_once", lambda: _broken)
    result = runner.invoke(app, ["bias"])
    assert result.exit_code == 1
