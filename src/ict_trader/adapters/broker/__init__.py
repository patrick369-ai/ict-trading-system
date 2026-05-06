"""Broker adapters — abstract Protocol + concrete TV-paper / paper-sim impls."""

from .base import (
    BrokerAdapter,
    BrokerCapabilityError,
    BrokerConnectionError,
    BrokerError,
    BrokerOrderError,
)
from .evidence import FakeBrokerEvidence, FakeBrokerEvidenceKind, FakeBrokerEvidenceStatus
from .factory import (
    build_paper_sim_adapter,
    build_tv_paper_adapter,
    create_broker,
    load_tv_config,
)
from .instruments import BrokerInstrumentRegistry, BrokerInstrumentSpec
from .models import (
    BrokerCapabilities,
    HealthStatus,
    IllegalStatusTransitionError,
    Order,
    OrderResponse,
    OrderSide,
    OrderStatus,
    OrderType,
    PerSymbolPortfolio,
    PortfolioSummary,
    Position,
    PositionSide,
)
from .paper_sim import CloseReason, PaperSimBrokerAdapter, PaperSimConfig
from .tv_paper import TVAdapterConfig, TVPaperBrokerAdapter

__all__ = [
    "BrokerAdapter",
    "BrokerCapabilities",
    "BrokerCapabilityError",
    "BrokerConnectionError",
    "BrokerError",
    "BrokerInstrumentRegistry",
    "BrokerInstrumentSpec",
    "BrokerOrderError",
    "CloseReason",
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
    "PaperSimBrokerAdapter",
    "PaperSimConfig",
    "PerSymbolPortfolio",
    "PortfolioSummary",
    "Position",
    "PositionSide",
    "TVAdapterConfig",
    "TVPaperBrokerAdapter",
    "build_paper_sim_adapter",
    "build_tv_paper_adapter",
    "create_broker",
    "load_tv_config",
]
