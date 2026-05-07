"""Real-PG + real-LLM fixtures for the SD2 paper-live e2e acceptance suite.

Per ``docs/m2/systemd_and_paper_live_acceptance_contract.md`` §6 + the
PM rerun directive (issue INN-184 trigger comment 4e113080, 2026-05-07
22:40 CST):

- The daemon under test is the real ``ict-trader paper-run`` process,
  spawned via ``subprocess.Popen``. The sandbox does not expose
  ``systemctl`` to the test runner, so kill -9 / SIGTERM / process-exit
  invariants exercise the same fail-modes systemd hooks observe in
  production (``Restart=on-failure`` / ``KillSignal=SIGTERM`` /
  ``TimeoutStopSec=30s`` are spec §2.2 unit-file fields verified by
  SD1's ``systemd-analyze verify`` track, not duplicated here).

- LLM calls are real: bias_engine 4-tier + ReviewEngine + Confluence
  HTF Authority follow the ``config/llm.yaml`` provider chain
  (DeepSeek v4-pro primary → Anthropic Sonnet → Anthropic Opus →
  Gemini fallback). The ``recorded_response.py`` short-circuit is
  forbidden by the PM directive; scenarios that need LLM output
  trigger real provider calls and persist ``llm_call_log`` rows
  (``message_id`` + ``cost_usd`` + token usage from INN-193).

- PG persistence reuses the in-house ``multica-postgres-1`` container
  (``pgvector/pgvector:pg17``) on the same DSN pattern that INN-185
  storage A4 + INN-178 risk R3 + INN-168 notification N1 adopted.
  Tables are created via ``Base.metadata.create_all`` so the
  acceptance suite is independent of the TimescaleDB-only Alembic
  migrations.

Activation knobs
----------------

- ``ICT_E2E_PG_DSN`` — asyncpg-style URL (default
  ``postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay``).
- ``ICT_E2E_PG_DSN_SYNC`` — sync psycopg2-style URL (auto-derived from
  the asyncpg DSN when unset; used by APScheduler PG jobstore).
- ``ICT_E2E_REQUIRE_REAL_LLM`` — ``1`` (default) requires the LLM
  provider env (``ANTHROPIC_API_KEY`` / ``DEEPSEEK_API_KEY`` /
  ``GEMINI_API_KEY``) to be set; scenarios that need real LLM skip
  with a clear reason if not. Set to ``0`` only for daemon-lifecycle
  smoke tests that do not exercise an LLM-bound scheduler job.
- ``ICT_E2E_REPLAY_FIXTURE`` — JSONL fixture path
  (default ``tests/fixtures/recorded_live/nq_06_26_full_session.jsonl``).
  The 1m capture spans ~24h of NQ 06-26 closed bars per W4-03 RL3.
- ``ICT_E2E_EVIDENCE_DIR`` — destination for per-scenario JSON evidence
  files (default ``tests/acceptance/e2e/evidence/``).
"""

from __future__ import annotations

import contextlib
import dataclasses
import datetime as dt
import json
import os
import shutil
import socket
import subprocess
import textwrap
import time
import uuid
from collections.abc import AsyncIterator, Callable, Iterator
from pathlib import Path
from typing import IO

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import text
from sqlalchemy.ext.asyncio import (
    AsyncEngine,
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.storage.models import Base

DEFAULT_DSN = (
    "postgresql+asyncpg://multica:multica@localhost:5432/ict_qa_replay"
)
DEFAULT_REPLAY = Path("tests/fixtures/recorded_live/nq_06_26_full_session.jsonl")
DEFAULT_EVIDENCE_DIR = Path("tests/acceptance/e2e/evidence")
DSN_ENV_VAR = "ICT_E2E_PG_DSN"
SYNC_DSN_ENV_VAR = "ICT_E2E_PG_DSN_SYNC"
REPLAY_ENV_VAR = "ICT_E2E_REPLAY_FIXTURE"
EVIDENCE_ENV_VAR = "ICT_E2E_EVIDENCE_DIR"
REQUIRE_LLM_ENV_VAR = "ICT_E2E_REQUIRE_REAL_LLM"
SKIP_REASON_PG = (
    f"{DSN_ENV_VAR} unreachable; SD2 e2e acceptance needs the "
    "multica-postgres docker container running (default DSN matches "
    "INN-185 / INN-178 / INN-168). See tests/acceptance/e2e/conftest.py."
)
SKIP_REASON_REPLAY = (
    f"{REPLAY_ENV_VAR} fixture missing; expected the 1m JSONL capture "
    "produced by INN-181 RL2/RL3 + PR #143."
)
SKIP_REASON_REAL_LLM = (
    "Real-LLM env missing (need at least one of ANTHROPIC_API_KEY / "
    "DEEPSEEK_API_KEY / GEMINI_API_KEY). PM directive 2026-05-07 22:05 "
    "CST forbids recorded_response.py short-circuit, so scenarios that "
    "drive bias/review LLM calls skip with this reason rather than "
    "fall through a stubbed provider."
)

# Tables managed by Base.metadata.create_all in this suite. Order matters
# only for TRUNCATE: child tables before parents so FK references do not
# fight us. Using TRUNCATE ... CASCADE keeps the order forgiving.
_E2E_TABLES = (
    "audit_log",
    "llm_call_log",
    "trade_history",
    "position_lifecycle",
    "risk_decision",
    "setup_decisions",
    "execution_report",
    "account_state",
    "daily_pnl_state",
    "notification_dlq",
    "market_data_candles",
)


def _resolved_dsn() -> str:
    return os.environ.get(DSN_ENV_VAR, DEFAULT_DSN).strip() or DEFAULT_DSN


def _resolved_sync_dsn() -> str:
    sync = os.environ.get(SYNC_DSN_ENV_VAR, "").strip()
    if sync:
        return sync
    async_dsn = _resolved_dsn()
    # Crude async→sync swap; matches the pattern used elsewhere.
    return async_dsn.replace("+asyncpg", "+psycopg2")


def _resolved_replay_path() -> Path:
    raw = os.environ.get(REPLAY_ENV_VAR, "").strip()
    if raw:
        return Path(raw)
    return DEFAULT_REPLAY


def _resolved_evidence_dir() -> Path:
    raw = os.environ.get(EVIDENCE_ENV_VAR, "").strip()
    if raw:
        return Path(raw)
    return DEFAULT_EVIDENCE_DIR


def _real_llm_env_present() -> bool:
    if os.environ.get(REQUIRE_LLM_ENV_VAR, "1").strip() == "0":
        return True
    keys = ("ANTHROPIC_API_KEY", "DEEPSEEK_API_KEY", "GEMINI_API_KEY")
    return any(os.environ.get(k, "").strip() for k in keys)


async def _ping(engine: AsyncEngine) -> bool:
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
    except Exception:
        return False
    return True


# ---------------------------------------------------------------------------
# Session-level: detect required ports, locate the daemon CLI binary.
# ---------------------------------------------------------------------------


def _free_port() -> int:
    """Return an OS-assigned free TCP port for the daemon under test."""

    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as sock:
        sock.bind(("127.0.0.1", 0))
        return int(sock.getsockname()[1])


@pytest.fixture(scope="session")
def repo_root() -> Path:
    """Repo root — the ``src/`` + ``tests/`` siblings that hold the codebase."""

    here = Path(__file__).resolve()
    for candidate in here.parents:
        if (candidate / "src").is_dir() and (candidate / "tests").is_dir():
            return candidate
    raise RuntimeError(
        "could not resolve repo root from tests/acceptance/e2e/conftest.py"
    )


@pytest.fixture(scope="session")
def ict_trader_cli() -> str:
    """Path to the ``ict-trader`` console script. Skip the suite if absent."""

    binary = shutil.which("ict-trader")
    if binary is None:
        pytest.skip(
            "`ict-trader` console script not on PATH — SD2 e2e suite needs "
            "`pip install -e .` against the workdir before running."
        )
    return binary


@pytest.fixture(scope="session")
def replay_fixture_path(repo_root: Path) -> Path:
    """The 24h NQ 1m JSONL fixture that the daemon replays during scenarios."""

    raw = _resolved_replay_path()
    candidate = raw if raw.is_absolute() else (repo_root / raw)
    if not candidate.exists():
        pytest.skip(SKIP_REASON_REPLAY + f" (resolved path: {candidate})")
    return candidate


@pytest.fixture(scope="session")
def evidence_dir(repo_root: Path) -> Path:
    """Directory where per-scenario evidence JSON is dumped."""

    raw = _resolved_evidence_dir()
    candidate = raw if raw.is_absolute() else (repo_root / raw)
    candidate.mkdir(parents=True, exist_ok=True)
    return candidate


@pytest.fixture(scope="session")
def real_llm_available() -> bool:
    """Whether the sandbox has at least one real LLM provider key set."""

    return _real_llm_env_present()


# ---------------------------------------------------------------------------
# PG fixtures — bootstrap tables + truncate before/after each test.
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def pg_engine_session() -> AsyncIterator[AsyncEngine]:
    """Per-test PG engine — bootstrap tables, then dispose at teardown.

    Function-scoped (rather than session-scoped) so each test runs in
    its own asyncio event loop without dragging connection state from
    a different loop — pytest-asyncio creates a new loop per function
    and asyncpg connections are pinned to the loop they were created
    on. Bootstrap DDL is idempotent (``Base.metadata.create_all``) so
    the per-test cost is small (~30ms) compared to the daemon boot
    overhead the scenarios incur anyway.
    """

    dsn = _resolved_dsn()
    engine = create_async_engine(dsn, future=True, pool_pre_ping=True)
    if not await _ping(engine):
        await engine.dispose()
        pytest.skip(SKIP_REASON_PG)

    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)

    try:
        yield engine
    finally:
        await engine.dispose()


@pytest_asyncio.fixture
async def pg_truncate(pg_engine_session: AsyncEngine) -> AsyncIterator[AsyncEngine]:
    """Truncate every e2e table before yielding so each scenario is hermetic.

    APScheduler manages its own ``apscheduler_jobs`` table; scenario 2
    deletes that one explicitly when it needs a clean jobstore.
    """

    async with pg_engine_session.begin() as conn:
        for tbl in _E2E_TABLES:
            await conn.execute(text(f"TRUNCATE {tbl} RESTART IDENTITY CASCADE"))
        await conn.execute(
            text("DROP TABLE IF EXISTS apscheduler_jobs")
        )
    yield pg_engine_session
    async with pg_engine_session.begin() as conn:
        for tbl in _E2E_TABLES:
            await conn.execute(text(f"TRUNCATE {tbl} CASCADE"))


@pytest_asyncio.fixture
async def pg_session(pg_truncate: AsyncEngine) -> AsyncIterator[AsyncSession]:
    factory: async_sessionmaker[AsyncSession] = async_sessionmaker(
        bind=pg_truncate,
        expire_on_commit=False,
    )
    async with factory() as session:
        yield session


# ---------------------------------------------------------------------------
# Daemon subprocess fixtures.
# ---------------------------------------------------------------------------


@dataclasses.dataclass
class DaemonHandle:
    """A live ``ict-trader paper-run`` subprocess + its bound ports + log path."""

    proc: subprocess.Popen[bytes]
    metrics_port: int
    health_port: int
    log_path: Path
    log_file: IO[bytes]
    env: dict[str, str]
    started_at: dt.datetime

    @property
    def health_url(self) -> str:
        return f"http://127.0.0.1:{self.health_port}/health"

    @property
    def metrics_url(self) -> str:
        return f"http://127.0.0.1:{self.metrics_port}/metrics"

    @property
    def version_url(self) -> str:
        return f"http://127.0.0.1:{self.health_port}/version"


def _wait_for_http(url: str, *, timeout: float, expect_status: tuple[int, ...] = (200,)) -> bool:
    """Poll ``url`` until it returns one of ``expect_status`` or timeout elapses."""

    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        try:
            resp = httpx.get(url, timeout=2.0)
        except (httpx.HTTPError, OSError):
            time.sleep(0.25)
            continue
        if resp.status_code in expect_status:
            return True
        time.sleep(0.25)
    return False


def _spawn_daemon(
    *,
    repo_root: Path,
    ict_trader_cli: str,
    replay_path: Path | None,
    duration: float | None,
    log_path: Path,
    extra_env: dict[str, str] | None = None,
) -> DaemonHandle:
    """Spawn ``ict-trader paper-run`` with isolated metrics/health ports.

    The daemon inherits ``os.environ`` (so .env-loaded LLM + PG creds
    flow through) plus a per-spawn override of ``ICT_METRICS_PORT`` /
    ``ICT_HEALTH_PORT`` to avoid port collisions when scenarios run
    back-to-back. Each spawn gets its own log file so post-mortem
    inspection can grep journalctl-equivalent stdout/stderr.
    """

    metrics_port = _free_port()
    health_port = _free_port()
    while health_port == metrics_port:
        health_port = _free_port()

    env = dict(os.environ)
    env.setdefault("DATABASE_URL", _resolved_dsn())
    env.setdefault("POSTGRES_PASSWORD", "multica")
    env["ICT_METRICS_PORT"] = str(metrics_port)
    env["ICT_HEALTH_PORT"] = str(health_port)
    env.setdefault("ICT_LOG_FORMAT", "text")
    if extra_env:
        env.update(extra_env)

    cmd = [ict_trader_cli, "paper-run", "--config-dir", str(repo_root / "config")]
    if replay_path is not None:
        cmd += ["--replay", str(replay_path)]
    if duration is not None:
        cmd += ["--duration", str(duration)]

    log_path.parent.mkdir(parents=True, exist_ok=True)
    log_file = log_path.open("wb", buffering=0)

    proc = subprocess.Popen(
        cmd,
        cwd=str(repo_root),
        env=env,
        stdout=log_file,
        stderr=subprocess.STDOUT,
    )

    return DaemonHandle(
        proc=proc,
        metrics_port=metrics_port,
        health_port=health_port,
        log_path=log_path,
        log_file=log_file,
        env=env,
        started_at=dt.datetime.now(dt.UTC),
    )


def _terminate_daemon(handle: DaemonHandle, *, timeout: float = 10.0) -> int:
    """Best-effort graceful SIGTERM, then SIGKILL fallback. Returns exit code."""

    try:
        if handle.proc.poll() is None:
            handle.proc.terminate()
            try:
                handle.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                handle.proc.kill()
                handle.proc.wait(timeout=5.0)
    finally:
        with contextlib.suppress(Exception):
            handle.log_file.close()
    return handle.proc.returncode if handle.proc.returncode is not None else -1


@pytest.fixture
def spawn_daemon(
    repo_root: Path,
    ict_trader_cli: str,
    evidence_dir: Path,
) -> Iterator[Callable[..., DaemonHandle]]:
    """Factory fixture: spawn one or more daemons; teardown cleans them up.

    Yields a callable so individual scenarios can decide cwd / replay /
    duration. Every daemon spawned during the test is recorded and
    terminated in teardown so a flaky scenario cannot leak processes.
    """

    spawned: list[DaemonHandle] = []

    def _factory(
        *,
        replay_path: Path | None = None,
        duration: float | None = None,
        log_name: str = "daemon.log",
        extra_env: dict[str, str] | None = None,
    ) -> DaemonHandle:
        log_path = evidence_dir / log_name
        handle = _spawn_daemon(
            repo_root=repo_root,
            ict_trader_cli=ict_trader_cli,
            replay_path=replay_path,
            duration=duration,
            log_path=log_path,
            extra_env=extra_env,
        )
        spawned.append(handle)
        return handle

    try:
        yield _factory
    finally:
        for handle in spawned:
            _terminate_daemon(handle, timeout=8.0)


# ---------------------------------------------------------------------------
# Evidence helpers — used by scenarios to write per-test JSON evidence.
# ---------------------------------------------------------------------------


@pytest.fixture
def write_evidence(evidence_dir: Path) -> Callable[[str, dict[str, object]], Path]:
    """Return a callable that dumps a JSON evidence file under ``evidence_dir``.

    Each scenario calls ``write_evidence("scenario_X", payload)`` to save
    a stable, machine-readable record of what it observed (assertion
    counts, query results, daemon timings). The acceptance markdown
    builder reads these files in PR section 4.
    """

    def _write(name: str, payload: dict[str, object]) -> Path:
        target = evidence_dir / f"{name}.json"
        body = {
            "scenario": name,
            "captured_at": dt.datetime.now(dt.UTC).isoformat(),
            **payload,
        }
        target.write_text(json.dumps(body, indent=2, default=str), encoding="utf-8")
        return target

    return _write


@pytest.fixture
def correlation_id() -> str:
    """A stable per-test correlation_id so audit_log lookups can scope cleanly."""

    return str(uuid.uuid4())


# ---------------------------------------------------------------------------
# Test schedule yaml — fires bias/review jobs every minute so a 90s
# scenario hits at least one real-LLM-bound scheduler tick.
# ---------------------------------------------------------------------------


_TEST_SCHEDULE_YAML = textwrap.dedent(
    """\
    schedule:
      # Acceptance e2e schedule overrides — fire LLM-bound jobs every minute
      # so a 60-120s scenario reliably hits at least one real LLM call.
      # The production cron lives in config/schedule.yaml; do not commit
      # this acceptance override into the repo's canonical config.
      daily_bias:    "* * * * *"
      session_bias:  "* * * * *"
      orderflow:     "* * * * *"
      ny_flatten:    "55 15 * * 1-5"
      daily_review:  "* * * * *"
      weekly_review: "0 17 * * 5"
      health_check:  "* * * * *"
      cost_report:   "0 0 1 * *"
    """
)


@pytest.fixture
def fast_schedule_dir(repo_root: Path, tmp_path: Path) -> Path:
    """Build a temp config dir with an aggressive schedule.yaml for LLM tests.

    Copies the real config dir then overwrites ``schedule.yaml`` so the
    daemon registers all 8 jobs but fires the LLM-bound ones every
    minute. Other configs (system / risk / broker / llm) are unchanged.
    """

    src_config = repo_root / "config"
    dst_config = tmp_path / "config_fast"
    shutil.copytree(src_config, dst_config)
    schedule_path = dst_config / "schedule.yaml"
    schedule_path.write_text(_TEST_SCHEDULE_YAML, encoding="utf-8")
    return dst_config


# ---------------------------------------------------------------------------
# Markers used by the test module.
# ---------------------------------------------------------------------------


def pytest_configure(config: pytest.Config) -> None:
    config.addinivalue_line(
        "markers",
        "requires_postgres: SD2 acceptance scenario; needs multica-postgres-1.",
    )
    config.addinivalue_line(
        "markers",
        "requires_real_llm: SD2 acceptance scenario; needs at least one real "
        "LLM provider key (PM directive forbids recorded short-circuit).",
    )
    config.addinivalue_line(
        "markers",
        "acceptance_e2e: SD2 paper-live e2e acceptance scenario.",
    )


__all__ = [
    "DEFAULT_DSN",
    "DEFAULT_EVIDENCE_DIR",
    "DEFAULT_REPLAY",
    "DSN_ENV_VAR",
    "EVIDENCE_ENV_VAR",
    "REPLAY_ENV_VAR",
    "REQUIRE_LLM_ENV_VAR",
    "SKIP_REASON_PG",
    "SKIP_REASON_REAL_LLM",
    "SKIP_REASON_REPLAY",
    "DaemonHandle",
]
