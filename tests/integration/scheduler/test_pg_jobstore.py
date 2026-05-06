"""Integration tests for the APScheduler ``SQLAlchemyJobStore`` against PG.

Per ``docs/m2/scheduler_layer_contract.md`` §6.2 the integration suite
covers behaviour ``MemoryJobStore`` cannot reproduce:

- ``SQLAlchemyJobStore`` startup table creation + reconnect / drop.
- Restart recovery: start scheduler -> schedule cron one minute later
  -> stop after 30s -> restart 5s later -> coalesce-resume once.

Activation: ``TIMESCALEDB_AVAILABLE=1`` + ``DATABASE_URL`` set (the
existing storage container - see ``docker/postgres-compose.yaml``).

The marker function ``_record_marker`` is module-level so APScheduler's
default pickle round-trip can resolve it after restart.
"""

from __future__ import annotations

import asyncio
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest
import sqlalchemy as sa
from apscheduler.executors.asyncio import AsyncIOExecutor
from apscheduler.jobstores.sqlalchemy import SQLAlchemyJobStore
from apscheduler.schedulers.asyncio import AsyncIOScheduler
from apscheduler.triggers.date import DateTrigger

pytestmark = pytest.mark.requires_postgres


def _record_marker(path: str) -> None:
    """Picklable handler — appends a single byte to ``path`` per call.

    Using ``open(..., "ab")`` keeps the test idempotent across the
    coalesce semantics: the size of the file is the number of times the
    handler ran.
    """

    Path(path).parent.mkdir(parents=True, exist_ok=True)
    with Path(path).open("ab") as fh:
        fh.write(b".")


@pytest.mark.asyncio
async def test_jobstore_creates_apscheduler_table_on_start(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
) -> None:
    scheduler = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    scheduler.start()
    try:
        engine = sa.create_engine(jobstore_url)
        with engine.connect() as conn:
            row = conn.execute(
                sa.text(
                    "SELECT 1 FROM information_schema.tables "
                    "WHERE table_name = 'apscheduler_jobs'"
                )
            ).fetchone()
        engine.dispose()
        assert row is not None, "apscheduler_jobs table not created on start"
    finally:
        scheduler.shutdown(wait=False)


@pytest.mark.asyncio
async def test_jobs_persist_across_scheduler_restart(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
    tmp_path: Path,
) -> None:
    marker_path = str(tmp_path / "persisted.bin")

    first = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    first.start()
    try:
        run_at = datetime.now(UTC) + timedelta(hours=1)
        first.add_job(
            func=_record_marker,
            trigger=DateTrigger(run_date=run_at),
            args=[marker_path],
            id="persist_check",
            coalesce=True,
            misfire_grace_time=600,
            replace_existing=True,
        )
        assert first.get_job("persist_check") is not None
    finally:
        first.shutdown(wait=False)

    second = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    second.start()
    try:
        loaded = second.get_job("persist_check")
        assert loaded is not None, "job not recovered from PG jobstore"
        assert loaded.id == "persist_check"
    finally:
        second.shutdown(wait=False)


@pytest.mark.asyncio
async def test_coalesce_recovery_executes_once_after_restart(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
    tmp_path: Path,
) -> None:
    """Spec §6.2 restart-recovery acceptance — compressed timing for CI.

    Compressed shape:
    - schedule a one-shot DateTrigger 5s in the future
    - shutdown the scheduler before the trigger fires
    - sleep past the trigger time
    - restart the scheduler with the same jobstore
    - APScheduler coalesces the missed run and ``_record_marker`` runs once
    """

    marker_path = str(tmp_path / "coalesce_marker.bin")
    run_at = datetime.now(UTC) + timedelta(seconds=5)

    first = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    first.start()
    try:
        first.add_job(
            func=_record_marker,
            trigger=DateTrigger(run_date=run_at),
            args=[marker_path],
            id="recover_once",
            coalesce=True,
            misfire_grace_time=120,
            replace_existing=True,
        )
    finally:
        # Shutdown immediately to ensure the trigger has not fired yet.
        first.shutdown(wait=False)

    # Wait past the trigger time so the missed run becomes a misfire-eligible
    # candidate when the next scheduler picks it up.
    await asyncio.sleep(7.0)

    second = AsyncIOScheduler(
        jobstores={"default": SQLAlchemyJobStore(url=jobstore_url)},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    second.start()
    try:
        # Give the executor a few seconds to dispatch the coalesced run.
        for _ in range(20):
            await asyncio.sleep(0.5)
            if Path(marker_path).exists() and Path(marker_path).stat().st_size > 0:
                break
        assert Path(marker_path).exists(), "missed job did not coalesce-execute"
        size = Path(marker_path).stat().st_size
        # ``coalesce=True`` collapses any number of missed runs into one
        # invocation; size MUST be exactly 1.
        assert size == 1, f"expected exactly one coalesced run, got {size}"
    finally:
        second.shutdown(wait=False)
        # Drain the executor's pending coroutine so pytest-asyncio doesn't
        # complain about lingering tasks.
        await asyncio.sleep(0.2)


@pytest.mark.asyncio
async def test_async_scheduler_service_lists_eight_jobs_against_pg(
    jobstore_url: str,
    clean_apscheduler_jobs: None,
    deps_factory_pg,  # type: ignore[no-untyped-def]
) -> None:
    """``AsyncIOSchedulerService.from_config`` end-to-end against real PG."""

    from ict_trader.scheduler.service import AsyncIOSchedulerService

    deps = deps_factory_pg()
    AsyncIOSchedulerService._reset_for_test()
    service = AsyncIOSchedulerService.from_config(
        deps=deps,
        jobstore_url=jobstore_url,
    )
    try:
        await service.start()
        jobs = service.list_jobs()
        assert len(jobs) == 8
        pending = {j.job_id for j in jobs if j.is_pending_handler}
        assert pending == {
            "session_bias",
            "orderflow",
            "daily_review",
            "weekly_review",
            "cost_report",
        }
    finally:
        await service.shutdown(wait=False)
        AsyncIOSchedulerService._reset_for_test()
