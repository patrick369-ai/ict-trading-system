"""Re-export of the ``/metrics`` app builder.

The implementation lives in :mod:`ict_trader.api`; this module exposes
the same surface under :mod:`ict_trader.cli.observability` so the daemon
entry point can wire its observability endpoints from a CLI-namespaced
import path (per the package docstring).
"""

from __future__ import annotations

from ict_trader.api import build_metrics_app

__all__ = ["build_metrics_app"]
