"""FastAPI ``/metrics`` + ``/health`` + ``/version`` endpoint shells.

Per ``docs/m2/cli_layer_contract.md`` §4.

Three small ASGI surfaces wired by ``ict-trader paper-run`` daemon:

- ``build_metrics_app()`` — Prometheus scrape on
  ``ICT_METRICS_PORT`` (default 9090).
- ``build_health_app(deps)`` — ops / systemd liveness probe on
  ``ICT_HEALTH_PORT`` (default 9091).
- ``build_version_app(...)`` — package_version + git_commit + build_time
  read-only on ``ICT_HEALTH_PORT``.

The dual-port topology (spec §1.3.6) is enforced at the daemon
level by binding each FastAPI app to its own uvicorn ``Server``
instance via :func:`make_uvicorn_server`.
"""

from __future__ import annotations

from ict_trader.api.health_app import build_health_app
from ict_trader.api.health_deps import (
    BarPipelineHealth,
    DeadManHealth,
    HealthDeps,
    NotificationWorkerHealth,
    SchedulerHealth,
)
from ict_trader.api.metrics_app import build_metrics_app
from ict_trader.api.server_factory import (
    DEFAULT_GRACEFUL_SHUTDOWN_SECONDS,
    make_uvicorn_server,
)
from ict_trader.api.version_app import (
    VersionPayload,
    build_version_app,
    resolve_version_payload,
)

__all__ = [
    "DEFAULT_GRACEFUL_SHUTDOWN_SECONDS",
    "BarPipelineHealth",
    "DeadManHealth",
    "HealthDeps",
    "NotificationWorkerHealth",
    "SchedulerHealth",
    "VersionPayload",
    "build_health_app",
    "build_metrics_app",
    "build_version_app",
    "make_uvicorn_server",
    "resolve_version_payload",
]
