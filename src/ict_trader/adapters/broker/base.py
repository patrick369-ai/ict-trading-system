"""BrokerAdapter Protocol — the 9-method contract every broker backend honors.

Signatures are FROZEN per ADR-001 v2 and Patrick's Phase 1 kickoff constraint #1.
Three backends live behind this Protocol over the life of the project:

    Phase 1-2  TVPaperBrokerAdapter   (TV UI via MCP + place_order.js)
    Phase 3+   InternalPaperBroker    (in-process matching engine)
    Phase 13+  TradovateBrokerAdapter (REST + WS)

Capability-gated methods (modify_order / partial_close / trailing features) are
advertised through the ``capabilities`` property; Phase 1 returns all False and
the corresponding methods raise ``NotImplementedError`` containing "Phase 6" so
the deferred-work marker is greppable.
"""

from __future__ import annotations

from abc import abstractmethod
from decimal import Decimal
from typing import Protocol, runtime_checkable
from uuid import UUID

from .models import (
    BrokerCapabilities,
    HealthStatus,
    Order,
    OrderResponse,
    Position,
)


class BrokerError(Exception):
    """Base class for all broker adapter failures."""


class BrokerConnectionError(BrokerError):
    """Transport layer failed (CDP disconnect, MCP stdio closed, HTTP 5xx, ...)."""


class BrokerOrderError(BrokerError):
    """Order submission or lifecycle operation failed (rejected, invalid params)."""


class BrokerCapabilityError(BrokerError, NotImplementedError):
    """Requested operation is not supported by this adapter; check capabilities first.

    Inherits both BrokerError (so adapter-level handlers catch it) and
    NotImplementedError (so Patrick's constraint #3 is satisfied grep-wise).
    """


@runtime_checkable
class BrokerAdapter(Protocol):
    """The 9-method BrokerAdapter contract. Signatures are locked."""

    @property
    @abstractmethod
    def capabilities(self) -> BrokerCapabilities: ...

    @abstractmethod
    async def place_order(self, order: Order) -> OrderResponse: ...

    @abstractmethod
    async def cancel_order(self, local_id: UUID) -> bool: ...

    @abstractmethod
    async def get_positions(self) -> list[Position]: ...

    @abstractmethod
    async def get_orders(self) -> list[Order]: ...

    @abstractmethod
    async def flatten_all(self, symbol: str | None = None) -> int: ...

    @abstractmethod
    async def health_check(self) -> HealthStatus: ...

    @abstractmethod
    async def modify_order(
        self,
        local_id: UUID,
        *,
        limit_price: Decimal | None = None,
        tp_price: Decimal | None = None,
        sl_price: Decimal | None = None,
        qty: Decimal | None = None,
    ) -> OrderResponse: ...

    @abstractmethod
    async def partial_close(self, symbol: str, qty: Decimal) -> int: ...

    @abstractmethod
    async def close_position(self, symbol: str) -> int: ...
