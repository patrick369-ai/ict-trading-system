"""Repo classes for the v0 storage layer.

Per ``docs/m2/storage_layer_contract.md`` §3.3 + §10.2. Each repo wraps
an ``AsyncSession`` and exposes contract-friendly ``Candle`` /
``ExecutionReport`` / storage-internal Pydantic types — never raw ORM
rows. Callers acquire a session via ``transactional_session(engine)``
(``ict_trader.storage.db``) and pass it to the repo constructor.
"""

from __future__ import annotations

from ict_trader.storage.repositories.audit_log import AuditLogRepo
from ict_trader.storage.repositories.llm_call_log import LLMCallLogRepo
from ict_trader.storage.repositories.market_data_candles import (
    MarketDataCandlesRepo,
)
from ict_trader.storage.repositories.position_lifecycle import (
    PositionLifecycleRepo,
)
from ict_trader.storage.repositories.trade_history import TradeHistoryRepo

__all__ = [
    "AuditLogRepo",
    "LLMCallLogRepo",
    "MarketDataCandlesRepo",
    "PositionLifecycleRepo",
    "TradeHistoryRepo",
]
