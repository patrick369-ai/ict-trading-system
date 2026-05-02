"""Broker adapters — abstract Protocol + Phase 1 TV paper implementation."""

from .base import (
    BrokerAdapter,
    BrokerCapabilityError,
    BrokerConnectionError,
    BrokerError,
    BrokerOrderError,
)
from .evidence import FakeBrokerEvidence, FakeBrokerEvidenceKind, FakeBrokerEvidenceStatus
from .factory import build_tv_paper_adapter, create_broker, load_tv_config
from .models import (
    BrokerCapabilities,
    HealthStatus,
    IllegalStatusTransitionError,
    Order,
    OrderResponse,
    OrderSide,
    OrderStatus,
    OrderType,
    Position,
    PositionSide,
)
from .tv_paper import TVAdapterConfig, TVPaperBrokerAdapter

__all__ = [
    "BrokerAdapter",
    "BrokerCapabilities",
    "BrokerCapabilityError",
    "BrokerConnectionError",
    "BrokerError",
    "BrokerOrderError",
    "FakeBrokerEvidence",
    "FakeBrokerEvidenceKind",
    "FakeBrokerEvidenceStatus",
    "HealthStatus",
    "IllegalStatusTransitionError",
    "Order",
    "OrderResponse",
    "OrderSide",
    "OrderStatus",
    "OrderType",
    "Position",
    "PositionSide",
    "TVAdapterConfig",
    "TVPaperBrokerAdapter",
    "build_tv_paper_adapter",
    "create_broker",
    "load_tv_config",
]
