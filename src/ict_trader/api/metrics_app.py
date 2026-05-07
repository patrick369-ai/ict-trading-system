"""``/metrics`` Prometheus endpoint shell.

Per ``docs/m2/cli_layer_contract.md`` §4.2 — v0 mounts
``prometheus_client.make_asgi_app()`` at ``/metrics`` and exposes the
default process / GC collectors plus any ``Counter`` /
``Histogram`` / ``Gauge`` already registered against the global
``prometheus_client.REGISTRY`` by the storage and scheduler packages.
The CLI itself does not register new metric items — those land via
INN-LEAD-Observability batch (spec §1.2.8).

The factory accepts an optional ``CollectorRegistry`` so unit tests
can mount an isolated registry, but production callers always use the
default global registry to share state with
``ict_trader.storage.metrics`` / ``ict_trader.scheduler.metrics`` (per
spec §4.2 "shared single-process REGISTRY").
"""

from __future__ import annotations

from fastapi import FastAPI, Response
from prometheus_client import (
    CONTENT_TYPE_LATEST,
    REGISTRY,
    CollectorRegistry,
    generate_latest,
)


def build_metrics_app(*, registry: CollectorRegistry | None = None) -> FastAPI:
    """Return a FastAPI app exposing ``/metrics`` in Prometheus text format.

    ``registry=None`` defaults to ``prometheus_client.REGISTRY``
    (single-process global) so storage / scheduler metrics already
    registered there are scraped without extra wiring.

    The app disables OpenAPI surfaces (``docs_url`` / ``redoc_url`` /
    ``openapi_url``) — the endpoint speaks Prometheus, not REST, and
    keeps the response surface to ``GET /metrics`` only. Implemented as
    an explicit ``@app.get("/metrics")`` route (instead of a sub-app
    mount) so that scrapers hitting the bare ``/metrics`` path do not
    receive a 307 redirect to ``/metrics/``.
    """

    app = FastAPI(
        title="ICT Trader Metrics",
        version="0.1.0",
        docs_url=None,
        redoc_url=None,
        openapi_url=None,
    )
    target_registry = registry or REGISTRY

    @app.get("/metrics")
    def _scrape() -> Response:
        body = generate_latest(target_registry)
        return Response(content=body, media_type=CONTENT_TYPE_LATEST)

    return app


__all__ = ["build_metrics_app"]
