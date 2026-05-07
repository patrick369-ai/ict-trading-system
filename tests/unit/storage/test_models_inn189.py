"""Smoke tests for the five INN-189 contract entity ORM tables.

The unit tests use SQLite-in-memory per spec §7.1 — declarative model
metadata must apply cleanly so ``Base.metadata.create_all`` succeeds.
The Pydantic ``Row`` mirrors must reject naive datetimes and accept the
documented happy-path payload.
"""

from __future__ import annotations

from datetime import UTC, datetime
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import create_engine
from sqlalchemy.engine import Engine

from ict_trader.storage.models import (
    AccountStateORM,
    AccountStateRow,
    Base,
    DailyPnLStateORM,
    DailyPnLStateRow,
    ExecutionReportORM,
    ExecutionReportRow,
    RiskDecisionORM,
    RiskDecisionRow,
    SetupDecisionORM,
    SetupDecisionRow,
)


@pytest.fixture
def sqlite_engine() -> Engine:
    engine: Engine = create_engine("sqlite:///:memory:", future=True)
    Base.metadata.create_all(engine)
    try:
        return engine
    finally:
        # Engine is disposed by GC at fixture scope end; tests share it.
        pass


def test_metadata_includes_inn189_tables(sqlite_engine: Engine) -> None:
    del sqlite_engine
    table_names = set(Base.metadata.tables)
    assert {
        "account_state",
        "risk_decision",
        "daily_pnl_state",
        "setup_decisions",
        "execution_report",
    } <= table_names


def test_account_state_orm_has_expected_columns() -> None:
    cols = {c.name for c in AccountStateORM.__table__.columns}
    assert {
        "id",
        "account_currency",
        "account_equity",
        "daily_loss_state",
        "consecutive_loss_streak",
        "cooldown_state",
        "dead_man_state",
        "snapshot_at",
    } <= cols


def test_account_state_row_rejects_naive_datetime() -> None:
    with pytest.raises(ValueError, match="timezone-aware"):
        AccountStateRow(
            account_currency="USD",
            account_equity=Decimal("100000"),
            daily_loss_state="ok",
            daily_loss_pct_realized=Decimal("0"),
            last_session_open_equity=Decimal("100000"),
            consecutive_loss_streak=0,
            cooldown_state="inactive",
            dead_man_state="ok",
            dead_man_last_check_at=datetime(2026, 5, 7, 13, 0),  # naive!
            open_positions_count=0,
            current_concurrent_risk_amount=Decimal("0"),
            snapshot_at=datetime(2026, 5, 7, 13, 0, tzinfo=UTC),
        )


def test_risk_decision_row_round_trip_shape() -> None:
    row = RiskDecisionRow(
        candidate_id=uuid4(),
        status="approved",
        decided_at=datetime(2026, 5, 7, 13, 0, tzinfo=UTC),
        rejection_reasons=[],
        notes=["risk_engine_version=v1.0"],
        account_risk_pct=Decimal("1.0"),
        position_size=Decimal("3"),
        max_loss_amount=Decimal("750"),
        risk_engine_version="v1.0",
    )
    assert row.status == "approved"
    assert row.notes == ["risk_engine_version=v1.0"]


def test_daily_pnl_state_row_defaults() -> None:
    row = DailyPnLStateRow(
        session_open_at=datetime(2026, 5, 7, 10, 0, tzinfo=UTC),
        session_open_equity=Decimal("100000"),
        risk_engine_version="v1.0",
    )
    assert row.daily_loss_state == "ok"
    assert row.realized_pnl_amount == Decimal("0")
    assert row.closed_position_count == 0


def test_setup_decision_row_round_trip_shape() -> None:
    row = SetupDecisionRow(
        snapshot_id=uuid4(),
        plan_id=uuid4(),
        setup_model="OTE",
        status="confirmed",
        direction="long",
        decided_at=datetime(2026, 5, 7, 13, 0, tzinfo=UTC),
        evidence=[{"kind": "order_block", "id": str(uuid4())}],
        invalidation=[],
        explain=["sweep + cisd"],
    )
    assert row.setup_model == "OTE"
    assert row.evidence[0]["kind"] == "order_block"


def test_execution_report_row_round_trip_shape() -> None:
    row = ExecutionReportRow(
        order_intent_id=uuid4(),
        symbol="NQ",
        side="buy",
        status="filled",
        source="paper_sim",
        intent_phase="entry",
        reported_at=datetime(2026, 5, 7, 13, 0, tzinfo=UTC),
        filled_at=datetime(2026, 5, 7, 13, 0, tzinfo=UTC),
        filled_quantity=Decimal("3"),
        avg_fill_price=Decimal("18000.5"),
    )
    assert row.intent_phase == "entry"
    assert row.filled_quantity == Decimal("3")


def test_orm_smoke_create_all_drops(sqlite_engine: Engine) -> None:
    """The ``create_all`` already ran in the fixture — drop + recreate works."""

    Base.metadata.drop_all(sqlite_engine)
    Base.metadata.create_all(sqlite_engine)

    # Every INN-189 ORM is in metadata by name.
    for orm in (
        AccountStateORM,
        RiskDecisionORM,
        DailyPnLStateORM,
        SetupDecisionORM,
        ExecutionReportORM,
    ):
        assert orm.__tablename__ in Base.metadata.tables
