"""Tests for ``ict-trader status`` subcommand."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager
from datetime import UTC, datetime
from decimal import Decimal
from typing import Any

import pytest
from typer.testing import CliRunner

from ict_trader.cli import app
from ict_trader.cli.commands import status as status_cmd

runner = CliRunner()


class _FakeTrade:
    def __init__(self, *, pnl: Decimal, reported_at: datetime) -> None:
        self.realized_pnl = pnl
        self.reported_at = reported_at

    def model_dump(self, *, mode: str = "python") -> dict[str, Any]:
        return {
            "realized_pnl": str(self.realized_pnl),
            "reported_at": self.reported_at.isoformat(),
        }


class _FakeTradeRepo:
    def __init__(self, trades: list[_FakeTrade]) -> None:
        self._trades = trades

    async def fetch_recent(self, *, symbol: str, limit: int) -> list[_FakeTrade]:
        return list(self._trades[:limit])


class _FakePositionRepo:
    async def fetch_open(self) -> list[Any]:
        return []


class _FakeSession:
    pass


def _patch_repos(
    monkeypatch: pytest.MonkeyPatch,
    *,
    trades: list[_FakeTrade] | None = None,
) -> None:
    """Patch storage.repositories module so collect_status sees fake repos."""

    import ict_trader.storage.repositories as repos_mod

    fake_trades = trades or []

    class _PositionStub:
        def __init__(self, _session: Any) -> None:
            pass

        async def fetch_open(self) -> list[Any]:
            return []

    class _TradeStub:
        def __init__(self, _session: Any) -> None:
            self._t = fake_trades

        async def fetch_recent(self, *, symbol: str, limit: int) -> list[_FakeTrade]:
            return list(self._t[:limit])

    monkeypatch.setattr(repos_mod, "PositionLifecycleRepo", _PositionStub)
    monkeypatch.setattr(repos_mod, "TradeHistoryRepo", _TradeStub)


@asynccontextmanager
async def _fake_session_cm() -> AsyncIterator[_FakeSession]:
    yield _FakeSession()


async def test_collect_status_with_factory(monkeypatch: pytest.MonkeyPatch) -> None:
    _patch_repos(
        monkeypatch,
        trades=[
            _FakeTrade(
                pnl=Decimal("123.45"),
                reported_at=datetime.now(tz=UTC),
            ),
        ],
    )
    payload = await status_cmd.collect_status(
        symbol="NQ",
        limit=5,
        open_session_factory=_fake_session_cm,
    )
    assert payload["symbol"] == "NQ"
    assert payload["limit"] == 5
    assert isinstance(payload["recent_trades"], list)
    assert payload["day_pnl_usd"] == "123.45"


def test_status_subcommand_json_output(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake_collect(**kwargs: Any) -> dict[str, Any]:
        return {
            "as_of": "2026-05-06T18:00:00+00:00",
            "symbol": kwargs["symbol"],
            "limit": kwargs["limit"],
            "open_positions": [],
            "recent_trades": [],
            "day_pnl_usd": "0",
        }

    monkeypatch.setattr(status_cmd, "collect_status", _fake_collect)

    result = runner.invoke(app, ["status", "--symbol", "ES", "--limit", "3", "--output", "json"])
    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["symbol"] == "ES"
    assert payload["limit"] == 3
    assert payload["day_pnl_usd"] == "0"


def test_status_subcommand_text_output(monkeypatch: pytest.MonkeyPatch) -> None:
    async def _fake_collect(**kwargs: Any) -> dict[str, Any]:
        return {
            "as_of": "2026-05-06T18:00:00+00:00",
            "symbol": kwargs["symbol"],
            "limit": kwargs["limit"],
            "open_positions": [],
            "recent_trades": [],
            "day_pnl_usd": "0",
        }

    monkeypatch.setattr(status_cmd, "collect_status", _fake_collect)
    result = runner.invoke(app, ["status"])
    assert result.exit_code == 0
    assert "open_positions=" in result.stdout
    assert "day_pnl_usd=" in result.stdout


def test_status_invalid_output_rejected() -> None:
    result = runner.invoke(app, ["status", "--output", "yaml"])
    assert result.exit_code != 0
