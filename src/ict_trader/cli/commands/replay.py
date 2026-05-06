"""``ict-trader replay`` — one-shot fixture replay.

Per ``docs/m2/cli_layer_contract.md`` §2.3.

The subcommand is a wiring shell over the existing
``ict_trader.replay.entry_setup_smoke.run_entry_setup_smoke`` runner.
It does not start the scheduler / FastAPI / notification worker — only
the storage engine + the bar-driven runner. The fixture argument
accepts either an entry-setup alias (``unicorn`` / ``ote``) or a path
to a fixture file; aliases map directly to the smoke runner's setup
choice.
"""

from __future__ import annotations

import json
import logging
import sys
from pathlib import Path
from typing import Any

import typer

logger = logging.getLogger("ict_trader.cli.replay")


VALID_MODES = {"pseudo-live", "batch"}
ALIAS_TO_SETUP = {
    "unicorn": "unicorn",
    "ote": "ote",
}


def _resolve_runner() -> Any:
    """Late-import the smoke runner so unit tests can monkey-patch."""

    from ict_trader.replay import entry_setup_smoke

    return entry_setup_smoke.run_entry_setup_smoke


def _resolve_fixture(fixture: str) -> tuple[str, str]:
    """Map fixture argument to (setup, source_kind).

    Returns ``(setup, source_kind)`` where ``source_kind`` is
    ``"alias"`` for known aliases and ``"path"`` when a file path is
    provided. Unknown aliases that look like paths but do not exist are
    rejected so operators do not silently get the wrong fixture.
    """

    key = fixture.strip().lower()
    if key in ALIAS_TO_SETUP:
        return ALIAS_TO_SETUP[key], "alias"
    if Path(fixture).exists():
        # When a file path is provided, infer the entry setup by
        # filename heuristic; downstream runner ultimately consumes a
        # named setup, so we still need a one-of-{unicorn, ote} pick.
        lowered = fixture.lower()
        if "unicorn" in lowered:
            return "unicorn", "path"
        if "ote" in lowered:
            return "ote", "path"
        raise typer.BadParameter(
            f"Cannot infer setup from fixture path {fixture!r}; "
            "use 'unicorn' / 'ote' alias.",
        )
    raise typer.BadParameter(
        f"Unknown fixture {fixture!r}; expected one of "
        f"{sorted(ALIAS_TO_SETUP)} or a path to a fixture file.",
    )


def run(
    fixture: str = typer.Argument(..., help="Fixture path or alias (unicorn / ote)."),
    instrument: str = typer.Option(
        "NQ", "--instrument", help="Instrument symbol (default NQ)."
    ),
    mode: str = typer.Option(
        "pseudo-live",
        "--mode",
        help="Replay mode (pseudo-live | batch).",
    ),
    output_dir: Path | None = typer.Option(
        None,
        "--output-dir",
        help="Optional artifact output directory.",
    ),
    compact: bool = typer.Option(
        False, "--compact", help="Emit one-line JSON summary."
    ),
) -> None:
    """Run a fixture through the M1 bar-driven replay runner."""

    if mode not in VALID_MODES:
        raise typer.BadParameter(
            f"--mode must be one of {sorted(VALID_MODES)}; got {mode!r}",
        )

    setup, source_kind = _resolve_fixture(fixture)
    logger.info(
        "replay_starting fixture=%s setup=%s source_kind=%s instrument=%s mode=%s",
        fixture,
        setup,
        source_kind,
        instrument,
        mode,
    )

    if output_dir is not None:
        output_dir.mkdir(parents=True, exist_ok=True)

    runner_fn = _resolve_runner()
    runner_mode = "batch" if mode == "batch" else "pseudo_live"
    summary = runner_fn(setup, runner_mode=runner_mode)

    payload = summary.model_dump(mode="json") if hasattr(summary, "model_dump") else summary
    if isinstance(payload, dict):
        payload.setdefault("instrument", instrument)
        payload.setdefault("fixture", fixture)
    json.dump(payload, sys.stdout, indent=None if compact else 2, sort_keys=True)
    sys.stdout.write("\n")

    failure_stage = (
        getattr(summary, "failure_stage", None)
        if not isinstance(summary, dict)
        else summary.get("failure_stage")
    )
    raise typer.Exit(code=0 if failure_stage is None else 1)


__all__ = ["ALIAS_TO_SETUP", "VALID_MODES", "run"]
