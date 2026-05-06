"""``ict-trader bias`` — one-shot daily bias smoke run.

Per ``docs/m2/cli_layer_contract.md`` §2.5.

Wires to ``ict_trader.bias_engine.daily.run_once`` if/when that
function is wired in (per the issue brief — current
:mod:`ict_trader.bias_engine.daily` exposes :class:`DailyBiasEngine`
but not yet a ``run_once`` helper). Missing target raises a clear
error and returns exit code ``1``; the unit tests cover both the
success path (with a mock ``run_once``) and the missing-target path.
"""

from __future__ import annotations

import asyncio
import json
import logging
import sys
from typing import Any

import typer

logger = logging.getLogger("ict_trader.cli.bias")


def _resolve_run_once() -> Any:
    """Return ``bias_engine.daily.run_once`` or raise a clear error.

    Lazy import + ``getattr`` so the ``--help`` path does not fail when
    the function is not yet implemented (per spec §1.3.10
    no-import-side-effects invariant).
    """

    from ict_trader.bias_engine import daily as daily_mod

    fn = getattr(daily_mod, "run_once", None)
    if fn is None:
        raise RuntimeError(
            "ict_trader.bias_engine.daily.run_once is not implemented yet — "
            "wire it in via the bias engine spec before invoking the CLI.",
        )
    return fn


def run(
    symbol: str = typer.Option("NQ", "--symbol", help="Instrument symbol."),
    force_rerun: bool = typer.Option(
        False,
        "--force-rerun",
        help="Bypass LLM cache (force a fresh provider call).",
    ),
) -> None:
    """Trigger one Daily Bias inference run and print its JSON output."""

    try:
        run_once = _resolve_run_once()
    except RuntimeError as exc:
        logger.error("bias_run_once_missing reason=%s", exc)
        sys.stderr.write(f"bias: {exc}\n")
        raise typer.Exit(code=1) from exc

    try:
        result = asyncio.run(run_once(symbol=symbol, force_rerun=force_rerun))
    except Exception as exc:
        logger.exception("bias_run_failed symbol=%s", symbol)
        sys.stderr.write(f"bias: run failed: {exc}\n")
        raise typer.Exit(code=1) from exc

    if hasattr(result, "model_dump"):
        payload = result.model_dump(mode="json")
    elif isinstance(result, dict):
        payload = result
    else:
        payload = {"result": str(result)}

    json.dump(payload, sys.stdout, sort_keys=True)
    sys.stdout.write("\n")
    raise typer.Exit(code=0)


__all__ = ["run"]
