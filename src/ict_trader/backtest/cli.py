"""``ict-trader backtest`` CLI sub-command stub.

The CLI surface is owned by INN-LEAD-CLI (M2 INN-135). This module exposes a
minimal entry function that future ``ict-trader backtest`` wiring can call
without re-deriving option parsing here. It intentionally raises
``NotImplementedError`` for unwired flags so that callers see an explicit
boundary rather than a partially-correct run.
"""

from __future__ import annotations

import argparse
import sys
from collections.abc import Sequence
from pathlib import Path

from .config import BacktestConfig


def build_parser() -> argparse.ArgumentParser:
    """Build the argparse subparser for the ``backtest`` command."""

    parser = argparse.ArgumentParser(
        prog="ict-trader backtest",
        description="Run a deterministic ICT backtest and emit an HTML report.",
    )
    parser.add_argument(
        "fixture",
        type=Path,
        help="Path to the closed-bar fixture (parquet/csv/jsonl).",
    )
    parser.add_argument("--start", required=True, help="Start date (ISO).")
    parser.add_argument("--end", required=True, help="End date (ISO).")
    parser.add_argument(
        "--instrument",
        required=True,
        help="Instrument symbol (e.g. MNQ).",
    )
    parser.add_argument(
        "--output",
        type=Path,
        default=Path("reports/backtest.html"),
        help="HTML report output path.",
    )
    return parser


def run_cli(argv: Sequence[str] | None = None) -> int:
    """Backtest CLI entry — currently a stub.

    The real wiring (loading fixtures, choosing setup models, picking the bias
    payload provider) lands with INN-LEAD-CLI. We expose the parser here so
    that command discovery, ``--help``, and integration tests can confirm the
    sub-command exists without yet executing the harness from the shell.
    """

    parser = build_parser()
    args = parser.parse_args(argv)
    sys.stderr.write(
        "[backtest] CLI wiring is owned by INN-LEAD-CLI (M2 INN-135).\n"
        f"[backtest] would run {args.instrument} {args.start}→{args.end} "
        f"on {args.fixture} → {args.output}\n"
    )
    raise NotImplementedError(
        "ict-trader backtest CLI is wired by INN-LEAD-CLI; use "
        "BacktestRunner directly until that lands."
    )


def make_default_config(
    *,
    start: str,
    end: str,
    instrument: str,
) -> BacktestConfig:
    """Helper used by the future CLI to build a default ``BacktestConfig``."""

    from datetime import date as _date

    return BacktestConfig(
        start_date=_date.fromisoformat(start),
        end_date=_date.fromisoformat(end),
        instrument=instrument,
    )


__all__ = ["build_parser", "make_default_config", "run_cli"]
