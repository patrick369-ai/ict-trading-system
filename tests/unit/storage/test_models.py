"""ORM model field sanity (SQLite in-memory backend).

Per ``docs/m2/storage_layer_contract.md`` §7.1: unit tests use SQLite
in-memory for ORM mapping + table schema sanity. Hypertable / JSONB
indexing / TIMESTAMPTZ / pgvector behavior is exercised in the
integration suite (§7.2) — those concerns are out of scope here.
"""

from __future__ import annotations

import datetime as dt
import uuid
from collections.abc import Iterator
from decimal import Decimal

import pytest
from sqlalchemy import Table, create_engine
from sqlalchemy.engine import Engine
from sqlalchemy.orm import DeclarativeBase, Session

from ict_trader.storage.models import (
    AuditLogORM,
    Base,
    LLMCallLogORM,
    MarketDataCandleORM,
    NotificationDLQORM,
    PositionLifecycleORM,
    TradeHistoryORM,
)

EXPECTED_TABLES = {
    "market_data_candles",
    "trade_history",
    "position_lifecycle",
    "audit_log",
    "llm_call_log",
    "notification_dlq",
    # INN-189 contract entity tables (storage CCR pending — see PR body).
    "account_state",
    "risk_decision",
    "daily_pnl_state",
    "setup_decisions",
    "execution_report",
}


@pytest.fixture
def sqlite_engine() -> Iterator[Engine]:
    engine: Engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    try:
        yield engine
    finally:
        Base.metadata.drop_all(engine)
        engine.dispose()


def _table(model: type[DeclarativeBase]) -> Table:
    table = Base.metadata.tables[model.__tablename__]
    assert isinstance(table, Table)
    return table


def _index_names(model: type[DeclarativeBase]) -> set[str]:
    return {idx.name for idx in _table(model).indexes if idx.name is not None}


def test_metadata_lists_all_tables() -> None:
    # The review_engine package and other modules register additional
    # ORMs on the same ``Base.metadata`` when imported. Use a subset
    # check so test ordering does not turn the assertion flaky; the
    # storage-package contract is "every table in EXPECTED_TABLES is
    # present", not "no other ORM is registered globally".
    assert EXPECTED_TABLES.issubset(set(Base.metadata.tables))


def test_market_data_candles_pk_columns() -> None:
    pk_cols = [col.name for col in _table(MarketDataCandleORM).primary_key.columns]
    assert pk_cols == ["symbol", "timeframe", "ts_utc", "source_id"]


def test_market_data_candles_required_columns_not_null() -> None:
    cols = {col.name: col for col in _table(MarketDataCandleORM).columns}
    for required in (
        "symbol",
        "timeframe",
        "ts_utc",
        "source_id",
        "open",
        "high",
        "low",
        "close",
    ):
        assert cols[required].nullable is False, required
    assert cols["volume"].nullable is True
    assert cols["dataset_id"].nullable is True


def test_trade_history_indexes() -> None:
    names = _index_names(TradeHistoryORM)
    assert {
        "ix_trade_history_order_intent_id",
        "ix_trade_history_symbol_reported_at",
        "ix_trade_history_reported_at",
    }.issubset(names)


def test_position_lifecycle_indexes() -> None:
    names = _index_names(PositionLifecycleORM)
    assert {
        "ix_position_lifecycle_position_state_transition_at",
        "ix_position_lifecycle_order_intent_id",
        "ix_position_lifecycle_symbol_transition_at",
        "ix_position_lifecycle_execution_report_id",
    }.issubset(names)


def test_audit_log_indexes() -> None:
    names = _index_names(AuditLogORM)
    assert {
        "ix_audit_log_stage_recorded_at",
        "ix_audit_log_subject_id",
        "ix_audit_log_correlation_id",
    }.issubset(names)


def test_llm_call_log_indexes() -> None:
    names = _index_names(LLMCallLogORM)
    assert {
        "ix_llm_call_log_provider_recorded_at",
        "ix_llm_call_log_model_tier_recorded_at",
        "ix_llm_call_log_correlation_id",
    }.issubset(names)


def test_notification_dlq_indexes() -> None:
    names = _index_names(NotificationDLQORM)
    assert {
        "ix_notification_dlq_event_kind_enqueued_at",
        "ix_notification_dlq_resolved_at_enqueued_at",
    }.issubset(names)


def test_market_data_candle_round_trip(sqlite_engine: Engine) -> None:
    ts = dt.datetime(2026, 5, 6, 12, 0, tzinfo=dt.UTC)
    with Session(sqlite_engine) as session:
        candle = MarketDataCandleORM(
            symbol="NQ",
            timeframe="1m",
            ts_utc=ts,
            source_id="local_historical_nq_06_26_1m_realdata",
            open=Decimal("18000.25"),
            high=Decimal("18010.50"),
            low=Decimal("17995.00"),
            close=Decimal("18005.75"),
            volume=Decimal("1234.5"),
            dataset_id="nq_06_26_1m",
        )
        session.add(candle)
        session.commit()

        fetched = session.get(
            MarketDataCandleORM,
            ("NQ", "1m", ts, "local_historical_nq_06_26_1m_realdata"),
        )
        assert fetched is not None
        assert fetched.close == Decimal("18005.75")


def test_trade_history_round_trip_jsonb_fields(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        report_id = uuid.uuid4()
        triggered_by = {
            "kind": "candle",
            "context": "market_data",
            "id": str(uuid.uuid4()),
        }
        report = TradeHistoryORM(
            id=report_id,
            order_intent_id=uuid.uuid4(),
            symbol="NQ",
            side="buy",
            intent_phase="exit",
            status="filled",
            source="paper_sim",
            exit_reason="sl_hit",
            triggered_by=triggered_by,
            reported_at=dt.datetime(2026, 5, 6, 13, 0, tzinfo=dt.UTC),
            filled_at=dt.datetime(2026, 5, 6, 13, 0, tzinfo=dt.UTC),
            filled_quantity=Decimal("1"),
            avg_fill_price=Decimal("18000.25"),
            fees=Decimal("0"),
            slippage=Decimal("0"),
            rejection_reasons=[],
        )
        session.add(report)
        session.commit()

        fetched = session.get(TradeHistoryORM, report_id)
        assert fetched is not None
        assert fetched.exit_reason == "sl_hit"
        assert fetched.triggered_by == triggered_by
        assert fetched.rejection_reasons == []


def test_position_lifecycle_default_notes_are_serializable(
    sqlite_engine: Engine,
) -> None:
    with Session(sqlite_engine) as session:
        event_id = uuid.uuid4()
        event = PositionLifecycleORM(
            id=event_id,
            position_state_id=uuid.uuid4(),
            order_intent_id=uuid.uuid4(),
            symbol="NQ",
            from_status="open",
            to_status="closed",
            event_kind="sl_hit",
            execution_report_id=uuid.uuid4(),
            realized_pnl_delta=Decimal("-100.0"),
            realized_pnl_running=Decimal("-100.0"),
            transition_at=dt.datetime(2026, 5, 6, 13, 0, tzinfo=dt.UTC),
            notes={"trigger_bar": "candle-id", "exit_reason": "sl_hit"},
        )
        session.add(event)
        session.commit()

        fetched = session.get(PositionLifecycleORM, event_id)
        assert fetched is not None
        assert fetched.notes["exit_reason"] == "sl_hit"
        assert fetched.to_status == "closed"


def test_llm_call_log_defaults_for_attempt_and_fallback(
    sqlite_engine: Engine,
) -> None:
    with Session(sqlite_engine) as session:
        log_id = uuid.uuid4()
        entry = LLMCallLogORM(
            id=log_id,
            event="llm.call",
            provider="anthropic",
            model="claude-opus-4-7",
            model_tier="weekly_bias",
            tier_short="opus",
            recorded_at=dt.datetime(2026, 5, 6, 14, 0, tzinfo=dt.UTC),
        )
        session.add(entry)
        session.commit()

        fetched = session.get(LLMCallLogORM, log_id)
        assert fetched is not None
        assert fetched.attempt == 1
        assert fetched.fallback_index == 0
        assert fetched.response_cache_hit is False


def test_audit_log_default_context(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        entry_id = uuid.uuid4()
        entry = AuditLogORM(
            id=entry_id,
            stage="setup",
            subject_kind="setup_decision",
            subject_id=uuid.uuid4(),
            outcome="pass",
            recorded_at=dt.datetime(2026, 5, 6, 15, 0, tzinfo=dt.UTC),
        )
        session.add(entry)
        session.commit()

        fetched = session.get(AuditLogORM, entry_id)
        assert fetched is not None
        assert fetched.context == {}


def test_notification_dlq_round_trip(sqlite_engine: Engine) -> None:
    with Session(sqlite_engine) as session:
        item_id = uuid.uuid4()
        item = NotificationDLQORM(
            id=item_id,
            event_kind="setup_armed",
            urgency="high",
            payload={"setup_id": "abc", "msg": "test"},
            attempt_count=2,
            enqueued_at=dt.datetime(2026, 5, 6, 16, 0, tzinfo=dt.UTC),
        )
        session.add(item)
        session.commit()

        fetched = session.get(NotificationDLQORM, item_id)
        assert fetched is not None
        assert fetched.payload == {"setup_id": "abc", "msg": "test"}
        assert fetched.attempt_count == 2
