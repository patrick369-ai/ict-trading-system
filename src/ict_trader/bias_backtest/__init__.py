"""Bias backtest harness CLI namespace (W2-09 BiasHarness production wiring).

Per ``docs/m2/bias_backtest_harness_contract.md`` §1.1.1 the harness
implementation lives under ``src/ict_trader/bias_backtest/``. Until the
runner / fixture / report modules are migrated wholesale from their
seed location at ``tests/harness/bias/`` (still owned by
``ict-qa-replay``), this package exposes a thin CLI shim that calls
into the existing harness so operators can run::

    python -m ict_trader.bias_backtest.cli --engine all \\
        --fixture-dir tests/fixtures/bias

without depending on the test tree directly being importable. The shim
adds the repository root to ``sys.path`` so the ``tests.harness.bias``
package resolves regardless of how the daemon was launched.
"""

from __future__ import annotations

from ict_trader.bias_backtest.cli import main, run

__all__ = ["main", "run"]
