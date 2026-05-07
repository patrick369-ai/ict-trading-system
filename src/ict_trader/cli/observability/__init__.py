"""CLI observability package — wraps the FastAPI ``/health`` and ``/metrics`` apps.

Per ``docs/m2/cli_layer_contract.md`` §4 the daemon hosts two
distinct ASGI surfaces (Prometheus scrape on ``ICT_METRICS_PORT`` and
ops liveness on ``ICT_HEALTH_PORT``). The concrete app builders live in
:mod:`ict_trader.api`; this CLI-side package offers a stable
``ict_trader.cli.observability`` import path so that the daemon entry
point and ops tooling do not couple to the deeper ``api`` namespace.

The submodules are intentionally thin re-exports — re-implementing the
FastAPI surface here would clone documented behaviour and create a
second source of truth.
"""

from __future__ import annotations

from ict_trader.cli.observability.health import (
    HealthDeps,
    build_health_app,
    build_version_app,
)
from ict_trader.cli.observability.metrics import build_metrics_app

__all__ = [
    "HealthDeps",
    "build_health_app",
    "build_metrics_app",
    "build_version_app",
]
