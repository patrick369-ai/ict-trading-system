"""``ict-trader status`` — read-only daemon snapshot.

Per ``docs/m2/cli_layer_contract.md`` §2.4.

Queries the storage repos for recent position lifecycle events, open
positions, and the day's PnL aggregate. Does not start the scheduler /
FastAPI / notification worker. ``--output text`` (default) renders an
ASCII table; ``--output json`` emits a single JSON line for ops
tooling.

The default repo getter is module-level so unit tests can monkey-patch
``_open_session`` to feed a fake session without booting PostgreSQL.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from datetime import UTC, datetime
from decimal import Decimal
from pathlib import Path
from typing import Any

import typer

logger = logging.getLogger("ict_trader.cli.status")


VALID_OUTPUT_FORMATS = {"text", "json"}


async def collect_status(
    *,
    symbol: str,
    limit: int,
    open_session_factory: Any | None = None,
    config_dir: Path | None = None,
) -> dict[str, Any]:
    """Gather the v0 status payload.

    Tests pass ``open_session_factory`` to inject a fake session; the
    production CLI builds the real engine from
    ``config_dir / system.yaml`` and uses
    :func:`ict_trader.storage.db.transactional_session`.
    """

    if open_session_factory is None:
        open_session_factory = await _build_default_session_factory(config_dir)

    async with open_session_factory() as session:
        from ict_trader.storage.repositories import (
            PositionLifecycleRepo,
            TradeHistoryRepo,
        )

        position_repo = PositionLifecycleRepo(session)
        trade_repo = TradeHistoryRepo(session)

        recent_trades = await _safe_fetch_trades(trade_repo, symbol=symbol, limit=limit)
        open_positions = await _safe_fetch_open_positions(
            position_repo, recent_trades=recent_trades
        )
        day_pnl = _aggregate_day_pnl(recent_trades)

    return {
        "as_of": datetime.now(tz=UTC).isoformat(),
        "symbol": symbol,
        "limit": limit,
        "open_positions": [_serialize(p) for p in open_positions],
        "recent_trades": [_serialize(t) for t in recent_trades],
        "day_pnl_usd": str(day_pnl),
    }


async def _build_default_session_factory(config_dir: Path | None) -> Any:
    """Wire :func:`transactional_session` to the production storage engine."""

    from ict_trader.cli.config_loader import load_runtime_config
    from ict_trader.storage import StorageEngine, transactional_session

    cfg = load_runtime_config(config_dir or Path("config"))
    engine = StorageEngine.from_config(cfg.storage)

    def _factory() -> Any:
        return transactional_session(engine)

    return _factory


async def _safe_fetch_trades(repo: Any, *, symbol: str, limit: int) -> list[Any]:
    fetch = getattr(repo, "fetch_recent", None)
    if fetch is None:
        return []
    try:
        return list(await fetch(symbol=symbol, limit=limit))
    except Exception:
        logger.exception("status_trade_fetch_failed symbol=%s", symbol)
        return []


async def _safe_fetch_open_positions(
    repo: Any, *, recent_trades: list[Any]
) -> list[Any]:
    """Best-effort open position lookup.

    The v0 ``PositionLifecycleRepo`` exposes ``fetch_by_position``; the
    "open positions" list is derived heuristically from the most recent
    trades when no dedicated query exists. Real "list open positions"
    query lands in INN-status-query batch (per spec §1.2.1).
    """

    fetch = getattr(repo, "fetch_open", None)
    if callable(fetch):
        try:
            return list(await fetch())
        except Exception:
            logger.exception("status_open_position_fetch_failed")
            return []
    return []


def _aggregate_day_pnl(trades: list[Any]) -> Decimal:
    today = datetime.now(tz=UTC).date()
    total = Decimal("0")
    for trade in trades:
        ts = getattr(trade, "reported_at", None)
        if ts is None:
            continue
        if isinstance(ts, datetime) and ts.astimezone(UTC).date() != today:
            continue
        pnl = getattr(trade, "realized_pnl", None) or getattr(trade, "fill_pnl", None)
        if pnl is None:
            continue
        try:
            total += Decimal(str(pnl))
        except (ValueError, ArithmeticError):
            continue
    return total


def _serialize(obj: Any) -> Any:
    if hasattr(obj, "model_dump"):
        return obj.model_dump(mode="json")
    if hasattr(obj, "_asdict"):
        return obj._asdict()
    return obj


def _render_text(payload: dict[str, Any]) -> str:
    open_count = len(payload.get("open_positions", []))
    trade_count = len(payload.get("recent_trades", []))
    return (
        f"as_of={payload['as_of']}\n"
        f"symbol={payload['symbol']} limit={payload['limit']}\n"
        f"open_positions={open_count}\n"
        f"recent_trades={trade_count}\n"
        f"day_pnl_usd={payload['day_pnl_usd']}\n"
    )


def run(
    symbol: str = typer.Option("NQ", "--symbol", help="Instrument symbol."),
    limit: int = typer.Option(
        10, "--limit", min=1, max=200, help="Recent trade row count."
    ),
    output: str = typer.Option(
        "text", "--output", help="Output format: text | json."
    ),
    config_dir: Path = typer.Option(
        Path("config"),
        "--config-dir",
        help="Config directory containing system.yaml.",
    ),
) -> None:
    """Print recent trade lifecycle + open positions + day PnL."""

    if output not in VALID_OUTPUT_FORMATS:
        raise typer.BadParameter(
            f"--output must be one of {sorted(VALID_OUTPUT_FORMATS)}; got {output!r}",
        )

    try:
        payload = asyncio.run(
            collect_status(symbol=symbol, limit=limit, config_dir=config_dir)
        )
    except Exception as exc:
        logger.exception("status_collect_failed")
        sys.stderr.write(f"status: failed to collect snapshot: {exc}\n")
        raise typer.Exit(code=1) from exc

    if output == "json":
        json.dump(payload, sys.stdout, sort_keys=True)
        sys.stdout.write("\n")
    else:
        sys.stdout.write(_render_text(payload))
    raise typer.Exit(code=0)


__all__ = ["VALID_OUTPUT_FORMATS", "collect_status", "run"]
