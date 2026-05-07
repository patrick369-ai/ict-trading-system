"""Unit tests for ``make_uvicorn_server``.

Per ``docs/m2/cli_layer_contract.md`` §4.5 — verifies the locked
uvicorn config (lifespan off, access_log off, asyncio loop, graceful
shutdown budget) and port validation.
"""

from __future__ import annotations

import pytest
from fastapi import FastAPI

from ict_trader.api.server_factory import make_uvicorn_server


def test_server_factory_locks_uvicorn_config() -> None:
    app = FastAPI()
    server = make_uvicorn_server(app, host="127.0.0.1", port=12345)
    cfg = server.config
    assert cfg.host == "127.0.0.1"
    assert cfg.port == 12345
    assert cfg.lifespan == "off"
    assert cfg.access_log is False
    assert cfg.loop == "asyncio"
    assert cfg.timeout_graceful_shutdown == 2


def test_server_factory_rejects_invalid_port() -> None:
    app = FastAPI()
    with pytest.raises(ValueError, match="port must be in"):
        make_uvicorn_server(app, host="127.0.0.1", port=0)
    with pytest.raises(ValueError, match="port must be in"):
        make_uvicorn_server(app, host="127.0.0.1", port=70000)


def test_server_factory_accepts_custom_graceful_shutdown() -> None:
    app = FastAPI()
    server = make_uvicorn_server(
        app, host="127.0.0.1", port=12346, graceful_shutdown_seconds=5.0
    )
    assert server.config.timeout_graceful_shutdown == 5
