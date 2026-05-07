"""``python -m ict_trader.bias_backtest.cli`` — production entry to BiasHarness.

The harness runner itself is implemented at ``tests/harness/bias/`` per
``docs/m2/bias_backtest_harness_contract.md`` §1.1.1 (seeded by
ict-qa-replay in INN-186). This CLI shim mirrors that runner under the
``ict_trader.bias_backtest`` namespace so the production package
exposes a stable entry point usable from systemd timers, ad-hoc ops
runs, or PR CI without re-importing the test tree from arbitrary CWDs.

The shim adds the repository root (the directory containing
``src/``) to ``sys.path`` once, then delegates argument parsing and
execution to ``tests.harness.bias.runner.main``. Re-implementing the
runner here would clone documented behaviour and create a second
source of truth that drifts from the spec.

The convenience flag ``--engine all`` expands to the five registered
engines (``daily,weekly,session,intraday,aggregator``) before delegation
so the directive in INN-189 is honored verbatim.
"""

from __future__ import annotations

import sys
from pathlib import Path

__all__ = ["main", "run"]


def _ensure_harness_on_path() -> None:
    """Add the repo root to ``sys.path`` so ``tests.harness.bias`` resolves.

    The package layout puts production code under ``src/`` and the
    harness under ``tests/`` — both are siblings of the repo root. This
    function walks up from the current file until it finds a directory
    containing both ``src`` and ``tests`` and prepends it to
    ``sys.path``. Idempotent: re-runs detect the entry and no-op.
    """

    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "src").is_dir() and (candidate / "tests").is_dir():
            target = str(candidate)
            if target not in sys.path:
                sys.path.insert(0, target)
            return


def _expand_engine_alias(argv: list[str]) -> list[str]:
    """Expand ``--engine all`` into the explicit comma-separated list.

    The downstream harness CLI accepts any subset of registered engines;
    the ``all`` alias keeps INN-189's directive working without forcing
    operators to remember the order or hand-maintain the list.
    """

    out: list[str] = []
    skip_next = False
    for index, token in enumerate(argv):
        if skip_next:
            skip_next = False
            continue
        if token == "--engine" and index + 1 < len(argv) and argv[index + 1] == "all":
            out.extend(["--engine", "daily,weekly,session,intraday,aggregator"])
            skip_next = True
            continue
        if token == "--engine=all":
            out.append("--engine=daily,weekly,session,intraday,aggregator")
            continue
        out.append(token)
    return out


def main(argv: list[str] | None = None) -> int:
    """Entry-point invoked by ``python -m ict_trader.bias_backtest.cli``."""

    _ensure_harness_on_path()
    from tests.harness.bias.runner import main as harness_main

    raw_argv = sys.argv[1:] if argv is None else list(argv)
    expanded = _expand_engine_alias(raw_argv)
    return harness_main(expanded)


def run() -> None:
    """Convenience wrapper for ``[project.scripts]`` style entry points."""

    raise SystemExit(main())


if __name__ == "__main__":  # pragma: no cover - module entry
    raise SystemExit(main())
