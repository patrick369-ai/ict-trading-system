"""Tests for ``ict-trader replay`` subcommand wiring."""

from __future__ import annotations

import json
from typing import Any

import pytest
from typer.testing import CliRunner

from ict_trader.cli import app
from ict_trader.cli.commands import replay as replay_cmd

runner = CliRunner()


class _FakeSummary:
    def __init__(self, *, failure_stage: str | None = None) -> None:
        self.failure_stage = failure_stage

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        return {"failure_stage": self.failure_stage, "setup": "unicorn"}


def _patch_runner(monkeypatch: pytest.MonkeyPatch, summary: _FakeSummary) -> None:
    def fake_resolve_runner() -> Any:
        def _runner(setup: str, *, runner_mode: str) -> _FakeSummary:
            assert setup in ("unicorn", "ote")
            assert runner_mode in ("batch", "pseudo_live")
            return summary

        return _runner

    monkeypatch.setattr(replay_cmd, "_resolve_runner", fake_resolve_runner)


def test_replay_alias_unicorn_succeeds(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary())
    result = runner.invoke(app, ["replay", "unicorn", "--mode", "pseudo-live"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["setup"] == "unicorn"
    assert payload["instrument"] == "NQ"
    assert payload["fixture"] == "unicorn"


def test_replay_alias_ote_batch_mode(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary())
    result = runner.invoke(app, ["replay", "ote", "--mode", "batch"])
    assert result.exit_code == 0


def test_replay_invalid_mode_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary())
    result = runner.invoke(app, ["replay", "unicorn", "--mode", "live"])
    assert result.exit_code != 0


def test_replay_unknown_fixture_rejected(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary())
    result = runner.invoke(app, ["replay", "totally-bogus"])
    assert result.exit_code != 0


def test_replay_failure_stage_returns_exit_1(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary(failure_stage="setup"))
    result = runner.invoke(app, ["replay", "unicorn"])
    assert result.exit_code == 1


def test_replay_compact_emits_one_line(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_runner(monkeypatch, _FakeSummary())
    result = runner.invoke(app, ["replay", "unicorn", "--compact"])
    assert result.exit_code == 0
    body_lines = [line for line in result.stdout.splitlines() if line.strip()]
    assert len(body_lines) == 1
