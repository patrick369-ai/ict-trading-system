"""INN-185 — Storage A4 acceptance scenarios (real PG).

Five mandatory scenarios from INN-185 issue body covering the v0
storage layer end-to-end (5 repos + migration + health), per
``docs/m2/storage_layer_contract.md`` §10.4 acceptance:

1. ``test_market_data_candles_repo_acceptance`` — bulk insert is
   hypertable-friendly, ``ON CONFLICT DO NOTHING`` makes retries
   idempotent, ``fetch_range`` honours ``[start, end)``, and
   ``latest_ts`` reports the most recent ``ts_utc`` per source.
2. ``test_trade_history_repo_acceptance`` — entry + exit
   ``ExecutionReport`` round-trip preserves ``triggered_by`` JSONB,
   ``rejection_reasons`` JSONB array, and TIMESTAMPTZ UTC offsets.
3. ``test_position_lifecycle_repo_acceptance`` — three ordered state
   transitions for one ``PositionState`` round-trip with running PnL +
   chronological ``fetch_by_position`` ordering.
4. ``test_audit_log_and_llm_call_log_repos_acceptance`` — multi-stage
   audit trail tied by ``correlation_id``, stage / since filtering, and
   LLM telemetry append + redacted ``error_message``.
5. ``test_migration_roundtrip_and_health_acceptance`` — Alembic
   ``upgrade head`` lands extensions + 6 tables + hypertable +
   compression / retention policies; ``downgrade base`` returns the
   schema to empty; ``check_db_health`` reports ``is_healthy=True``
   afterwards. Gated on ``requires_timescaledb`` because the in-house
   ``pgvector/pgvector:pg17`` image does not ship the timescaledb
   extension; spec §7.2 explicitly documents this gating.

Per scheduler / storage spec, ``error_message`` MUST NOT carry api keys
— scenario 4 also asserts the redaction helper scrubs the substring
before persistence, so a leaked secret cannot survive a storage
round-trip.
"""

from __future__ import annotations

import asyncio
import datetime as dt
import os
from collections.abc import Iterator
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.execution_engine.models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from ict_trader.market_structure.models import EntityRef
from ict_trader.order_engine.models import OrderSide
from ict_trader.storage.health import check_db_health
from ict_trader.storage.repositories import (
    AuditLogRepo,
    LLMCallLogRepo,
    MarketDataCandlesRepo,
    PositionLifecycleRepo,
    TradeHistoryRepo,
)
from ict_trader.storage.types import (
    AuditLogEntry,
    LLMCallLogEntry,
    PositionLifecycleEvent,
    redact_secret_substrings,
)
from tests.acceptance.storage.conftest import (
    AcceptanceStorageEngine,
)


def _utc_now() -> dt.datetime:
    return dt.datetime.now(dt.UTC)


# ---------------------------------------------------------------------------
# Scenario 1 — market_data_candles repo
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_market_data_candles_repo_acceptance(
    pg_storage: AcceptanceStorageEngine,
) -> None:
    """``MarketDataCandlesRepo`` bulk insert is idempotent + range-correct.

    Spec §3.3 + §3.5 + §10.2 acceptance: ``insert_many`` honours
    ``INSERT ... ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO
    NOTHING`` so a retry of overlapping captures cannot crash on
    duplicate keys; ``fetch_range`` returns the half-open ``[start, end)``
    slice; ``latest_ts`` reports the most recent ``ts_utc`` per source.
    """

    base = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    source_id = "local_historical_nq_06_26_1m_realdata"
    candles = [
        Candle(
            symbol="NQ",
            timeframe=Timeframe.M1,
            ts_utc=base + dt.timedelta(minutes=i),
            open=Decimal("100.0"),
            high=Decimal("101.0"),
            low=Decimal("99.0"),
            close=Decimal(f"{100 + i}"),
            volume=Decimal("10.0"),
        )
        for i in range(5)
    ]

    async with pg_storage.session_factory() as session, session.begin():
        repo = MarketDataCandlesRepo(session)
        first = await repo.insert_many(candles, source_id=source_id)
        assert first == 5

    # Re-insert the same batch: ON CONFLICT DO NOTHING swallows duplicates.
    async with pg_storage.session_factory() as session, session.begin():
        repo = MarketDataCandlesRepo(session)
        retry = await repo.insert_many(candles, source_id=source_id)
        assert retry == 0

    # fetch_range respects the half-open semantic.
    async with pg_storage.session_factory() as session:
        repo = MarketDataCandlesRepo(session)
        slice_ = await repo.fetch_range(
            symbol="NQ",
            timeframe=Timeframe.M1,
            start=base,
            end=base + dt.timedelta(minutes=3),
            source_id=source_id,
        )
    assert [c.ts_utc for c in slice_] == [
        base,
        base + dt.timedelta(minutes=1),
        base + dt.timedelta(minutes=2),
    ]
    for got in slice_:
        assert got.ts_utc.tzinfo is not None
        assert got.ts_utc.utcoffset() == dt.timedelta(0)

    async with pg_storage.session_factory() as session:
        repo = MarketDataCandlesRepo(session)
        latest = await repo.latest_ts(
            symbol="NQ", timeframe=Timeframe.M1, source_id=source_id
        )
        missing = await repo.latest_ts(
            symbol="ES", timeframe=Timeframe.M1, source_id=source_id
        )
    assert latest == base + dt.timedelta(minutes=4)
    assert missing is None


# ---------------------------------------------------------------------------
# Scenario 2 — trade_history repo
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_trade_history_repo_acceptance(
    pg_storage: AcceptanceStorageEngine,
) -> None:
    """``TradeHistoryRepo`` round-trips entry + exit ``ExecutionReport``.

    Spec §3.3 + §10.2 acceptance: ``triggered_by`` JSONB, ``raw_ref``
    JSONB, ``rejection_reasons`` JSONB array and TIMESTAMPTZ
    ``reported_at`` / ``filled_at`` survive the contract → table →
    contract round-trip without alteration.
    """

    base = dt.datetime(2026, 5, 6, 13, 30, tzinfo=dt.UTC)
    order_intent_id = uuid4()
    triggered_by = EntityRef(kind="candle", id=uuid4(), context="market_data")
    raw_ref = EntityRef(kind="execution_report", id=uuid4(), context="paper_sim")

    entry = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.BUY,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=base,
        filled_at=base,
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("18000.25"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        rejection_reasons=[],
        raw_ref=raw_ref,
        intent_phase=ExecutionIntentPhase.ENTRY,
    )
    exit_ = ExecutionReport(
        order_intent_id=order_intent_id,
        symbol="NQ",
        side=OrderSide.SELL,
        status=ExecutionReportStatus.FILLED,
        source=ExecutionSource.PAPER_SIM,
        reported_at=base + dt.timedelta(minutes=5),
        filled_at=base + dt.timedelta(minutes=5),
        filled_quantity=Decimal("1"),
        avg_fill_price=Decimal("17995.00"),
        fees=Decimal("0"),
        slippage=Decimal("0"),
        intent_phase=ExecutionIntentPhase.EXIT,
        exit_reason=ExecutionExitReason.SL_HIT,
        triggered_by=triggered_by,
    )

    async with pg_storage.session_factory() as session, session.begin():
        repo = TradeHistoryRepo(session)
        await repo.append(entry)
        await repo.append(exit_)

    async with pg_storage.session_factory() as session:
        repo = TradeHistoryRepo(session)
        rows = await repo.fetch_by_order_intent(order_intent_id)
        recent = await repo.fetch_recent(symbol="NQ", limit=5)

    assert [r.intent_phase for r in rows] == [
        ExecutionIntentPhase.ENTRY,
        ExecutionIntentPhase.EXIT,
    ]
    assert rows[0].raw_ref == raw_ref
    assert rows[1].triggered_by == triggered_by
    assert rows[1].exit_reason is ExecutionExitReason.SL_HIT
    assert rows[1].avg_fill_price == Decimal("17995.00")
    for got in rows:
        assert got.reported_at.tzinfo is not None
        assert got.reported_at.utcoffset() == dt.timedelta(0)
    # fetch_recent is ordered newest first (descending reported_at).
    assert [r.intent_phase for r in recent] == [
        ExecutionIntentPhase.EXIT,
        ExecutionIntentPhase.ENTRY,
    ]


# ---------------------------------------------------------------------------
# Scenario 3 — position_lifecycle repo
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_position_lifecycle_repo_acceptance(
    pg_storage: AcceptanceStorageEngine,
) -> None:
    """``PositionLifecycleRepo`` round-trips a 3-step lifecycle.

    Spec §2.2 + §3.3: state transitions with running PnL, JSONB ``notes``,
    and ``transition_at`` TIMESTAMPTZ ordering survive the round-trip.
    """

    position_state_id = uuid4()
    order_intent_id = uuid4()
    base = dt.datetime(2026, 5, 6, 14, 0, tzinfo=dt.UTC)

    entry_filled = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=order_intent_id,
        symbol="NQ",
        from_status="submitted",
        to_status="open",
        event_kind="entry_filled",
        execution_report_id=uuid4(),
        realized_pnl_delta=Decimal("0"),
        realized_pnl_running=Decimal("0"),
        transition_at=base,
        notes={"avg_fill_price": "18000.25"},
    )
    tp1_hit = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=order_intent_id,
        symbol="NQ",
        from_status="open",
        to_status="partial",
        event_kind="tp1_hit",
        execution_report_id=uuid4(),
        realized_pnl_delta=Decimal("125.50"),
        realized_pnl_running=Decimal("125.50"),
        transition_at=base + dt.timedelta(minutes=15),
        notes={"tp_level": 1},
    )
    sl_close = PositionLifecycleEvent(
        position_state_id=position_state_id,
        order_intent_id=order_intent_id,
        symbol="NQ",
        from_status="partial",
        to_status="closed",
        event_kind="trailing_sl",
        execution_report_id=uuid4(),
        realized_pnl_delta=Decimal("-25.25"),
        realized_pnl_running=Decimal("100.25"),
        transition_at=base + dt.timedelta(minutes=42),
        notes={"trail_distance_ticks": 8},
    )

    async with pg_storage.session_factory() as session, session.begin():
        repo = PositionLifecycleRepo(session)
        for event in (entry_filled, tp1_hit, sl_close):
            await repo.append_transition(event)

    async with pg_storage.session_factory() as session:
        repo = PositionLifecycleRepo(session)
        rows = await repo.fetch_by_position(position_state_id)

    assert [row.event_kind for row in rows] == [
        "entry_filled",
        "tp1_hit",
        "trailing_sl",
    ]
    assert [row.to_status for row in rows] == ["open", "partial", "closed"]
    assert rows[-1].realized_pnl_running == Decimal("100.25")
    assert rows[1].notes == {"tp_level": 1}
    for row in rows:
        assert row.transition_at.tzinfo is not None
        assert row.transition_at.utcoffset() == dt.timedelta(0)


# ---------------------------------------------------------------------------
# Scenario 4 — audit_log + llm_call_log repos
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_audit_log_and_llm_call_log_repos_acceptance(
    pg_storage: AcceptanceStorageEngine,
) -> None:
    """Cross-stage audit trail + LLM telemetry with redaction.

    Spec §2.2 + §3.3 + §10.2: ``AuditLogRepo`` queries by stage / since
    and by ``correlation_id`` correctly thread multi-stage decisions.
    ``LLMCallLogRepo.append`` writes one row, ``error_message`` MUST not
    carry api keys (use ``redact_secret_substrings`` before persistence).
    """

    correlation_id = uuid4()
    base = _utc_now() - dt.timedelta(minutes=10)
    fresh_floor = base - dt.timedelta(minutes=1)

    audit_rows = [
        AuditLogEntry(
            stage="setup",
            subject_kind="setup_decision",
            subject_id=uuid4(),
            outcome="pass",
            correlation_id=correlation_id,
            recorded_at=base,
            context={"step": "narrative"},
        ),
        AuditLogEntry(
            stage="risk",
            subject_kind="risk_decision",
            subject_id=uuid4(),
            outcome="pass",
            correlation_id=correlation_id,
            recorded_at=base + dt.timedelta(seconds=10),
            context={"step": "risk_check"},
        ),
        AuditLogEntry(
            stage="order",
            subject_kind="order_intent",
            subject_id=uuid4(),
            outcome="fail",
            failure_reason="capacity_breached",
            correlation_id=correlation_id,
            recorded_at=base + dt.timedelta(seconds=20),
            context={"step": "order_dispatch"},
        ),
    ]

    async with pg_storage.session_factory() as session, session.begin():
        audit_repo = AuditLogRepo(session)
        for entry in audit_rows:
            await audit_repo.append(entry)

    async with pg_storage.session_factory() as session:
        audit_repo = AuditLogRepo(session)
        thread = await audit_repo.fetch_by_correlation(correlation_id)
        order_stage = await audit_repo.fetch_by_stage(
            "order", since=fresh_floor, limit=10
        )

    assert [row.stage for row in thread] == ["setup", "risk", "order"]
    assert thread[-1].outcome == "fail"
    assert thread[-1].failure_reason == "capacity_breached"
    assert len(order_stage) == 1
    assert order_stage[0].correlation_id == correlation_id

    secret = "sk-anthropic-XXXXXXXX-DEADBEEFCAFE"
    raw_message = (
        "RuntimeError: provider rejected request "
        f"(authorization=Bearer {secret})"
    )
    redacted = redact_secret_substrings(raw_message, [secret])
    assert redacted is not None
    assert secret not in redacted

    log_entry = LLMCallLogEntry(
        event="llm.call_failed",
        provider="anthropic",
        model="claude-opus-4-1-20250805",
        model_tier="daily_bias",
        tier_short="opus",
        input_tokens=1500,
        output_tokens=0,
        prompt_cache_hit=False,
        response_cache_hit=False,
        latency_ms=320,
        attempt=2,
        fallback_index=1,
        error_class="LLMTransientError",
        error_message=redacted,
        correlation_id=correlation_id,
        recorded_at=base + dt.timedelta(seconds=30),
    )

    async with pg_storage.session_factory() as session, session.begin():
        llm_repo = LLMCallLogRepo(session)
        await llm_repo.append(log_entry)

    async with pg_storage.session_factory() as session:
        llm_repo = LLMCallLogRepo(session)
        anthropic_rows = await llm_repo.fetch_by_provider(
            "anthropic", since=fresh_floor, limit=10
        )

    assert len(anthropic_rows) == 1
    persisted = anthropic_rows[0]
    assert persisted.model_tier == "daily_bias"
    assert persisted.tier_short == "opus"
    assert persisted.attempt == 2
    assert persisted.fallback_index == 1
    persisted_error = persisted.error_message or ""
    assert secret not in persisted_error
    assert "***REDACTED***" in persisted_error
    assert persisted.recorded_at.tzinfo is not None
    assert persisted.recorded_at.utcoffset() == dt.timedelta(0)


# ---------------------------------------------------------------------------
# Scenario 5 — migration roundtrip + health snapshot (TimescaleDB-only)
# ---------------------------------------------------------------------------


_TIMESCALEDB_ENV_VAR = "TIMESCALEDB_AVAILABLE"
_TIMESCALEDB_DATABASE_URL_ENV_VAR = "DATABASE_URL"
_REPO_ROOT = Path(__file__).resolve().parents[3]
_ALEMBIC_INI = _REPO_ROOT / "migrations" / "alembic.ini"

_EXPECTED_TABLES = {
    "market_data_candles",
    "trade_history",
    "position_lifecycle",
    "audit_log",
    "llm_call_log",
    "notification_dlq",
    "notification_queue",
}


def _timescaledb_enabled() -> bool:
    return os.environ.get(_TIMESCALEDB_ENV_VAR) == "1"


def _to_asyncpg(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return url
    if url.startswith("postgresql://"):
        return url.replace("postgresql://", "postgresql+asyncpg://", 1)
    return url


def _to_bare_asyncpg_dsn(url: str) -> str:
    if url.startswith("postgresql+asyncpg://"):
        return url.replace("postgresql+asyncpg://", "postgresql://", 1)
    return url


async def _wipe_schema(dsn: str) -> None:
    import asyncpg  # type: ignore[import-untyped]

    conn = await asyncpg.connect(dsn=dsn)
    try:
        timescaledb_present = await conn.fetchval(
            "SELECT 1 FROM pg_extension WHERE extname='timescaledb'"
        )
        candles_present = await conn.fetchval(
            "SELECT 1 FROM pg_tables WHERE tablename='market_data_candles'"
        )
        if timescaledb_present is not None and candles_present is not None:
            await conn.execute(
                "SELECT remove_compression_policy("
                "  'market_data_candles', if_exists => TRUE);"
            )
            await conn.execute(
                "SELECT remove_retention_policy("
                "  'market_data_candles', if_exists => TRUE);"
            )
        for table in (
            "notification_queue",
            "notification_dlq",
            "llm_call_log",
            "audit_log",
            "position_lifecycle",
            "trade_history",
            "market_data_candles",
            "alembic_version",
        ):
            await conn.execute(f"DROP TABLE IF EXISTS {table} CASCADE;")
        await conn.execute("DROP EXTENSION IF EXISTS vector;")
        await conn.execute("DROP EXTENSION IF EXISTS timescaledb CASCADE;")
        await conn.execute(
            "CREATE TABLE IF NOT EXISTS alembic_version ("
            "  version_num VARCHAR(255) NOT NULL,"
            "  CONSTRAINT alembic_version_pkc PRIMARY KEY (version_num)"
            ")"
        )
    finally:
        await conn.close()


async def _list_tables(dsn: str) -> set[str]:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        rows = await conn.fetch(
            "SELECT tablename FROM pg_tables WHERE schemaname = 'public'"
        )
    finally:
        await conn.close()
    return {row["tablename"] for row in rows}


async def _hypertable_present(dsn: str, name: str) -> bool:
    import asyncpg

    conn = await asyncpg.connect(dsn=dsn)
    try:
        row = await conn.fetchval(
            "SELECT 1 FROM timescaledb_information.hypertables "
            "WHERE hypertable_name = $1",
            name,
        )
        return row is not None
    finally:
        await conn.close()


@pytest.fixture
def alembic_database_url() -> str:
    if not _timescaledb_enabled():
        pytest.skip(
            f"{_TIMESCALEDB_ENV_VAR}!=1; the migration / health acceptance "
            "needs PostgreSQL with TimescaleDB + pgvector. Spec §7.2 "
            "documents this gating; spin up timescale/timescaledb-ha:pg16 "
            "via docker/postgres-compose.yaml."
        )
    raw = os.environ.get(_TIMESCALEDB_DATABASE_URL_ENV_VAR)
    if not raw:
        pytest.skip(
            f"{_TIMESCALEDB_DATABASE_URL_ENV_VAR} env var must be set when "
            f"{_TIMESCALEDB_ENV_VAR}=1 so alembic env.py can resolve the URL"
        )
    return _to_asyncpg(raw)


@pytest.fixture
def clean_alembic_schema(alembic_database_url: str) -> Iterator[None]:
    dsn = _to_bare_asyncpg_dsn(alembic_database_url)
    asyncio.run(_wipe_schema(dsn))
    yield
    asyncio.run(_wipe_schema(dsn))


def test_migration_roundtrip_and_health_acceptance(
    alembic_database_url: str,
    clean_alembic_schema: None,
) -> None:
    """Full Alembic + ``check_db_health`` end-to-end.

    Spec §4.6 + §7.3 + §8.1 acceptance:

    1. ``alembic upgrade head`` lands extensions + 6 tables + hypertable +
       compression / retention policies.
    2. ``check_db_health`` returns ``is_healthy=True`` with ``timescaledb``
       + ``vector`` ``True`` and ``alembic_head_match=True``.
    3. ``alembic downgrade base`` returns the schema to empty (no
       leftover tables / extensions outside of ``alembic_version``).
    4. ``alembic upgrade head`` re-applies cleanly (idempotent rebuild).
    """

    from alembic import command
    from alembic.config import Config as AlembicConfig
    from sqlalchemy.ext.asyncio import create_async_engine

    from ict_trader.storage.health import get_expected_alembic_head

    if not _ALEMBIC_INI.exists():
        pytest.fail(f"alembic.ini not found at {_ALEMBIC_INI}")

    previous = os.environ.get(_TIMESCALEDB_DATABASE_URL_ENV_VAR)
    os.environ[_TIMESCALEDB_DATABASE_URL_ENV_VAR] = alembic_database_url
    try:
        cfg = AlembicConfig(str(_ALEMBIC_INI))
        cfg.set_main_option("script_location", str(_ALEMBIC_INI.parent))
        bare_dsn = _to_bare_asyncpg_dsn(alembic_database_url)

        # Step 1 — upgrade head; full schema must materialise.
        command.upgrade(cfg, "head")
        tables = asyncio.run(_list_tables(bare_dsn))
        assert tables >= _EXPECTED_TABLES
        assert asyncio.run(_hypertable_present(bare_dsn, "market_data_candles"))

        # Step 2 — health snapshot reports green across all sub-checks.
        async def _probe() -> None:
            engine = create_async_engine(alembic_database_url, future=True)
            try:
                snapshot = await check_db_health(
                    engine,
                    expected_alembic_head=get_expected_alembic_head(),
                )
            finally:
                await engine.dispose()
            assert snapshot.reachable is True
            assert snapshot.extensions_present.get("timescaledb") is True
            assert snapshot.extensions_present.get("vector") is True
            assert snapshot.alembic_head_match is True
            assert snapshot.is_healthy is True
            assert snapshot.error is None

        asyncio.run(_probe())

        # Step 3 — downgrade base; only alembic_version may remain.
        command.downgrade(cfg, "base")
        leftover = asyncio.run(_list_tables(bare_dsn)) - {"alembic_version"}
        assert not leftover, (
            f"downgrade base must drop every storage table — leftover: "
            f"{sorted(leftover)}"
        )

        # Step 4 — upgrade head re-applies cleanly.
        command.upgrade(cfg, "head")
        rebuilt = asyncio.run(_list_tables(bare_dsn))
        assert rebuilt >= _EXPECTED_TABLES
    finally:
        if previous is None:
            os.environ.pop(_TIMESCALEDB_DATABASE_URL_ENV_VAR, None)
        else:
            os.environ[_TIMESCALEDB_DATABASE_URL_ENV_VAR] = previous


