"""Unit tests for ``build_metrics_app``.

Per ``docs/m2/cli_layer_contract.md`` §4.2 — covers
- Prometheus content-type + 200 status,
- isolated registry lets tests assert specific metrics surface,
- non-``/metrics`` paths return 404,
- default registry path scrapes the global ``prometheus_client.REGISTRY``.
"""

from __future__ import annotations

import httpx
import pytest
from prometheus_client import REGISTRY, CollectorRegistry, Counter

from ict_trader.api.metrics_app import build_metrics_app

_ASGI_TRANSPORT_BASE = "http://testserver"


@pytest.mark.asyncio
async def test_metrics_endpoint_returns_prometheus_text_format() -> None:
    registry = CollectorRegistry()
    Counter("api_unit_test_total", "Test counter", registry=registry).inc(3)
    app = build_metrics_app(registry=registry)

    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/metrics")

    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    assert "version=" in resp.headers["content-type"]
    body = resp.text
    assert "api_unit_test_total 3.0" in body


@pytest.mark.asyncio
async def test_metrics_app_404_for_other_paths() -> None:
    registry = CollectorRegistry()
    app = build_metrics_app(registry=registry)
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        resp = await client.get("/health")
    assert resp.status_code == 404


@pytest.mark.asyncio
async def test_metrics_app_uses_default_registry_when_none_given() -> None:
    counter_name = "api_unit_test_default_registry_total"
    counter = Counter(counter_name, "Default-registry counter")
    try:
        counter.inc(2)
        app = build_metrics_app()
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
        ) as client:
            resp = await client.get("/metrics")
        assert resp.status_code == 200
        assert f"{counter_name} 2.0" in resp.text
    finally:
        REGISTRY.unregister(counter)


@pytest.mark.asyncio
async def test_metrics_app_disables_openapi_surfaces() -> None:
    app = build_metrics_app(registry=CollectorRegistry())
    async with httpx.AsyncClient(
        transport=httpx.ASGITransport(app=app), base_url=_ASGI_TRANSPORT_BASE
    ) as client:
        for path in ("/docs", "/redoc", "/openapi.json"):
            resp = await client.get(path)
            assert resp.status_code == 404, path
