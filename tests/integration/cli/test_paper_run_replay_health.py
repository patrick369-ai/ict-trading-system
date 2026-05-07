"""Integration test: replay daemon advances /health bar_pipeline watermark.

Per INN-192 acceptance: the daemon, started with a JSONL recorded-live
capture, must drive the bar pipeline runner so that
``GET /health -> bar_pipeline.last_watermark`` returns a non-null
timestamp string (not ``null``).

The test exercises the full FastAPI surface via :class:`TestClient`
(no external HTTP / port binding required) using mock storage and
scheduler so PostgreSQL is not in the dependency loop.
"""

from __future__ import annotations

import asyncio
import json
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from ict_trader.api import build_health_app
from ict_trader.cli.commands import paper_run


def _row(sequence: int, ts: datetime) -> dict[str, object]:
    return {
        "symbol": "NQ 06-26",
        "timeframe": "1m",
        "ts_utc": ts.isoformat().replace("+00:00", "Z"),
        "open": "24617.75",
        "high": "24620",
        "low": "24616",
        "close": "24617.25",
        "volume": "111",
        "is_closed": True,
        "sequence_number": sequence,
        "source_id": "local_historical_nq_06_26_1m_full_session",
    }


@pytest.fixture
def replay_fixture(tmp_path: Path) -> Path:
    base = datetime(2026, 3, 19, 22, 1, tzinfo=UTC)
    rows = [_row(i, base + timedelta(minutes=i)) for i in range(8)]
    path = tmp_path / "nq_session.jsonl"
    path.write_text(
        "\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n",
        encoding="utf-8",
    )
    return path


class _FakeStorage:
    """Mock ``StorageEngine`` shape — engine=None ⇒ degraded segment."""

    engine = None

    async def healthcheck(self) -> bool:
        return True

    async def aclose(self) -> None:
        pass


class _FakeScheduler:
    running = True

    async def start(self) -> None:
        pass

    async def shutdown(self, *, wait: bool = True) -> None:
        pass

    def list_jobs(self) -> list[object]:
        return []


async def test_replay_daemon_health_last_watermark_is_advanced(
    replay_fixture: Path,
) -> None:
    """``/health`` returns a real ``last_watermark`` after the runner drains."""

    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=replay_fixture,
    )
    shutdown_event = asyncio.Event()
    dead_man = paper_run._build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=datetime.now(UTC),
    )
    health_deps = paper_run.build_health_deps(
        storage=_FakeStorage(),
        scheduler=_FakeScheduler(),
        notification_worker=None,
        bar_pipeline_runner=runner,
        dead_man_loop=dead_man,
    )
    app = build_health_app(health_deps)
    client = TestClient(app)

    await runner.start()
    try:
        for _ in range(200):
            if runner.last_watermark is not None:
                break
            await asyncio.sleep(0.01)
    finally:
        await runner.shutdown()

    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["bar_pipeline"]["wired"] is True
    assert payload["bar_pipeline"]["last_watermark"] is not None
    expected_last = datetime(2026, 3, 19, 22, 8, tzinfo=UTC)
    parsed = datetime.fromisoformat(
        payload["bar_pipeline"]["last_watermark"].replace("Z", "+00:00")
    )
    assert parsed == expected_last


async def test_replay_daemon_health_dead_man_segment_wired(
    replay_fixture: Path,
) -> None:
    """``/health`` ``dead_man`` segment reports ``wired=true`` once the loop is built."""

    runner = paper_run._build_bar_pipeline_runner(
        _config=None,  # type: ignore[arg-type]
        replay_path=replay_fixture,
    )
    shutdown_event = asyncio.Event()
    dead_man = paper_run._build_dead_man_loop(
        shutdown_event=shutdown_event,
        started_at_utc=datetime.now(UTC),
    )
    # Drive a single tick so last_heartbeat_at is populated.
    await dead_man.tick_once()

    health_deps = paper_run.build_health_deps(
        storage=_FakeStorage(),
        scheduler=_FakeScheduler(),
        notification_worker=None,
        bar_pipeline_runner=runner,
        dead_man_loop=dead_man,
    )
    app = build_health_app(health_deps)
    client = TestClient(app)
    response = client.get("/health")
    assert response.status_code == 200
    payload = response.json()
    assert payload["dead_man"]["wired"] is True
    assert payload["dead_man"]["last_heartbeat_at"] is not None
