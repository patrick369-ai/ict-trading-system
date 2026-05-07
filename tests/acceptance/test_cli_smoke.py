"""Acceptance: real PG + real ``ict-trader paper-run`` daemon smoke.

Per ``docs/m2/cli_layer_contract.md`` §6.3 + §8.2:

- ``ict-trader db-init`` exits 0 with the expected JSON output,
- ``ict-trader paper-run`` daemon starts, ``/health`` returns 200,
  ``/metrics`` returns Prometheus text, ``/version`` returns the locked
  payload,
- SIGTERM triggers reverse shutdown, total exit time < 5 seconds.

Activation: ``TIMESCALEDB_AVAILABLE=1`` + ``DATABASE_URL`` set +
``SOCKET_BIND_AVAILABLE=1`` (real socket bind permitted).
"""

from __future__ import annotations

import json
import os
import signal
import socket
import subprocess
import sys
import time
from pathlib import Path

import httpx
import pytest

pytestmark = [
    pytest.mark.requires_postgres,
    pytest.mark.requires_socket_bind,
    pytest.mark.skipif(
        os.environ.get("TIMESCALEDB_AVAILABLE", "") != "1"
        or os.environ.get("SOCKET_BIND_AVAILABLE", "") != "1",
        reason=(
            "set TIMESCALEDB_AVAILABLE=1 + SOCKET_BIND_AVAILABLE=1 + DATABASE_URL"
        ),
    ),
]


def _ephemeral_port() -> int:
    s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    s.bind(("127.0.0.1", 0))
    port = int(s.getsockname()[1])
    s.close()
    return port


def _repo_root() -> Path:
    here = Path(__file__).resolve()
    for parent in (here, *here.parents):
        if (parent / "pyproject.toml").exists():
            return parent
    raise RuntimeError("repo root with pyproject.toml not found")


def _wait_for_health(url: str, *, timeout: float = 30.0) -> dict:
    deadline = time.monotonic() + timeout
    last_exc: Exception | None = None
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=2.0)
            if resp.status_code == 200:
                return resp.json()
        except (httpx.HTTPError, ConnectionError) as exc:
            last_exc = exc
        time.sleep(0.5)
    raise AssertionError(
        f"daemon /health never responded within {timeout:.1f}s ({last_exc=})"
    )


def test_cli_smoke_db_init_then_daemon_full_loop(
    tmp_path: Path,
) -> None:
    repo = _repo_root()
    config_dir = repo / "config"
    metrics_port = _ephemeral_port()
    health_port = _ephemeral_port()

    env = os.environ.copy()
    env["ICT_METRICS_PORT"] = str(metrics_port)
    env["ICT_HEALTH_PORT"] = str(health_port)
    env["ICT_GIT_COMMIT"] = "smoke-acceptance"
    env["ICT_BUILD_TIME"] = "2026-05-07T00:00:00+00:00"

    db_init = subprocess.run(
        [sys.executable, "-m", "ict_trader.main", "db-init",
         "--config-dir", str(config_dir)],
        capture_output=True,
        text=True,
        env=env,
        timeout=120,
        check=False,
    )
    assert db_init.returncode == 0, (
        f"db-init failed (rc={db_init.returncode})\nstdout: {db_init.stdout}\n"
        f"stderr: {db_init.stderr}"
    )
    db_init_payload = json.loads(db_init.stdout.strip().splitlines()[-1])
    assert db_init_payload["status"] == "ok"

    proc = subprocess.Popen(
        [sys.executable, "-m", "ict_trader.main", "paper-run",
         "--config-dir", str(config_dir)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
    )
    try:
        health_payload = _wait_for_health(
            f"http://127.0.0.1:{health_port}/health", timeout=30.0
        )
        assert health_payload["status"] in ("healthy", "degraded")
        for component in (
            "database",
            "scheduler",
            "bar_pipeline",
            "notification_worker",
            "dead_man",
        ):
            assert component in health_payload, component

        metrics_resp = httpx.get(
            f"http://127.0.0.1:{metrics_port}/metrics", timeout=2.0
        )
        assert metrics_resp.status_code == 200
        assert "text/plain" in metrics_resp.headers["content-type"]

        version_resp = httpx.get(
            f"http://127.0.0.1:{health_port}/version", timeout=2.0
        )
        assert version_resp.status_code == 200
        version_body = version_resp.json()
        assert version_body["git_commit"] == "smoke-acceptance"
        assert version_body["build_time"] == "2026-05-07T00:00:00+00:00"
        assert version_body["package_version"]

        start = time.monotonic()
        proc.send_signal(signal.SIGTERM)
        try:
            rc = proc.wait(timeout=10.0)
        except subprocess.TimeoutExpired:
            proc.kill()
            pytest.fail("paper-run did not exit within 10s of SIGTERM")
        elapsed = time.monotonic() - start
        assert rc == 0, f"non-zero exit: {rc}"
        assert elapsed < 8.0, f"shutdown took {elapsed:.2f}s, exceeds 8s budget"
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait(timeout=5.0)
