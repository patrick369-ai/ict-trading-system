"""ORM declarative models for the storage layer.

Schema contract: ``docs/m2/storage_layer_contract.md`` §2.

Tables:

- ``market_data_candles``  — TimescaleDB hypertable (closed OHLCV bars).
- ``trade_history``        — entry / exit ``ExecutionReport`` archive.
- ``position_lifecycle``   — ``PositionState`` state-machine events.
- ``audit_log``            — cross-stage decision trace + JSONB context.
- ``llm_call_log``         — ``llm_provider_contract.md`` §7 telemetry.
- ``notification_dlq``     — Feishu push dead-letter (schema only in v0).
- ``account_state``        — risk_layer §2.3 governance snapshot (INN-189).
- ``risk_decision``        — risk_layer §10 evaluate result archive (INN-189).
- ``daily_pnl_state``      — risk_layer §4.3 governor state (INN-189).
- ``setup_decisions``      — ``SetupDecision`` archive (INN-189).
- ``execution_report``     — typed mirror of ``trade_history`` for
                             analytics (parallel append-only audit
                             copy; consolidation pending storage CCR,
                             flagged in INN-189 PR body).

ORM models are decoupled from contract entities; mapping to / from
``Candle`` / ``ExecutionReport`` / ``PositionState`` / ``AuditLogEntry`` /
``LLMCallLogEntry`` / ``MarketStructureEvent`` / ``RiskDecision`` /
``SetupDecision`` / ``AccountState`` happens in the repo layer
(INN-EXEC-A2 + follow-up CCR). The ``market_data_candles`` table is
declared as a plain PG table here; the hypertable transformation is
performed by Alembic migration ``0002`` per spec §3.5.
"""

from __future__ import annotations

from ict_trader.storage.models.account_state import AccountStateORM, AccountStateRow
from ict_trader.storage.models.audit_log import AuditLogORM
from ict_trader.storage.models.base import Base
from ict_trader.storage.models.daily_pnl_state import DailyPnLStateORM, DailyPnLStateRow
from ict_trader.storage.models.execution_report import (
    ExecutionReportORM,
    ExecutionReportRow,
)
from ict_trader.storage.models.llm_call_log import LLMCallLogORM
from ict_trader.storage.models.market_data_candles import MarketDataCandleORM
from ict_trader.storage.models.notification_dlq import NotificationDLQORM
from ict_trader.storage.models.position_lifecycle import PositionLifecycleORM
from ict_trader.storage.models.risk_decision import RiskDecisionORM, RiskDecisionRow
from ict_trader.storage.models.setup_decisions import (
    SetupDecisionORM,
    SetupDecisionRow,
)
from ict_trader.storage.models.trade_history import TradeHistoryORM

__all__ = [
    "AccountStateORM",
    "AccountStateRow",
    "AuditLogORM",
    "Base",
    "DailyPnLStateORM",
    "DailyPnLStateRow",
    "ExecutionReportORM",
    "ExecutionReportRow",
    "LLMCallLogORM",
    "MarketDataCandleORM",
    "NotificationDLQORM",
    "PositionLifecycleORM",
    "RiskDecisionORM",
    "RiskDecisionRow",
    "SetupDecisionORM",
    "SetupDecisionRow",
    "TradeHistoryORM",
]
