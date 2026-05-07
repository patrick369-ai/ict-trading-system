"""Typer CLI entry point — ``ict-trader`` console script.

Per ``docs/m2/cli_layer_contract.md`` §2.1 / §8.1.

Module-level ``app`` is the singleton consumed by
``[project.scripts] ict-trader = "ict_trader.cli:app"``. The 5 v0
subcommands (``paper-run`` / ``replay`` / ``status`` / ``bias`` /
``db-init``) are registered here; their callbacks live in
:mod:`ict_trader.cli.commands.*`. No subcommand body executes at import
time — every side effect (PG bind, scheduler start, FastAPI bind, network
IO) is deferred to the callback so ``ict-trader --help`` works on a host
that has not yet booted Postgres (per spec §1.3.10 invariant).
"""

from __future__ import annotations

import typer

from ict_trader.cli import import_tool as import_tool_cmd
from ict_trader.cli.commands import (
    bias as bias_cmd,
)
from ict_trader.cli.commands import (
    db_init as db_init_cmd,
)
from ict_trader.cli.commands import (
    paper_run as paper_run_cmd,
)
from ict_trader.cli.commands import (
    replay as replay_cmd,
)
from ict_trader.cli.commands import (
    status as status_cmd,
)

app = typer.Typer(
    name="ict-trader",
    help="ICT Trading System — production paper-trading daemon + ops CLI.",
    no_args_is_help=True,
    add_completion=False,
)

app.command("paper-run")(paper_run_cmd.run)
app.command("replay")(replay_cmd.run)
app.command("status")(status_cmd.run)
app.command("bias")(bias_cmd.run)
app.command("db-init")(db_init_cmd.run)
app.command("replay-import")(import_tool_cmd.run)


def main() -> None:
    """Entry point invoked by ``ict-trader`` console script."""

    app()


__all__ = ["app", "main"]
