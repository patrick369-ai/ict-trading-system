"""``make_uvicorn_server`` — uvicorn ``Server`` factory.

Per ``docs/m2/cli_layer_contract.md`` §4.5. Centralises the uvicorn
``Config`` choices the dual-port topology requires:

- ``log_config=None`` — daemon ``bootstrap_logging`` already wires
  stdout JSON logging; uvicorn's defaults would otherwise install a
  second handler chain.
- ``access_log=False`` — production silences per-request access logs
  (privacy + noise); request volume is already exposed by Prometheus
  histograms registered against the global REGISTRY.
- ``loop="asyncio"`` — the daemon is a single asyncio event loop;
  uvloop overlay is a future CCR (spec §1.2.15).
- ``lifespan="off"`` — FastAPI ``startup`` / ``shutdown`` events are
  disabled because component lifespans live at the daemon level via
  ``AsyncExitStack``; double-lifecycle is a known footgun.
- ``timeout_graceful_shutdown=2`` — matches spec §3.3 step 1 budget
  (2 seconds for FastAPI servers in the reverse shutdown sequence).

The factory accepts overrides for ``host`` / ``port`` only; other
fields are spec-locked and changing them needs a CCR.
"""

from __future__ import annotations

from fastapi import FastAPI
from uvicorn import Config, Server

DEFAULT_GRACEFUL_SHUTDOWN_SECONDS: float = 2.0


def make_uvicorn_server(
    app: FastAPI,
    *,
    host: str,
    port: int,
    graceful_shutdown_seconds: float = DEFAULT_GRACEFUL_SHUTDOWN_SECONDS,
) -> Server:
    """Build a uvicorn ``Server`` bound to ``host:port`` with locked config.

    The returned server is **not** started — caller schedules
    ``await server.serve()`` on the daemon event loop and toggles
    ``server.should_exit`` on shutdown.
    """

    if port < 1 or port > 65535:
        raise ValueError(f"port must be in [1, 65535] (got {port})")

    config = Config(
        app=app,
        host=host,
        port=port,
        log_config=None,
        access_log=False,
        loop="asyncio",
        lifespan="off",
        timeout_graceful_shutdown=int(graceful_shutdown_seconds),
    )
    return Server(config)


__all__ = [
    "DEFAULT_GRACEFUL_SHUTDOWN_SECONDS",
    "make_uvicorn_server",
]
