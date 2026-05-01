"""Planning layer public API for M1."""

from importlib import import_module
from typing import Any

from .models import MarketNarrative, RiskBudget, TradingPlan

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "UnicornTradingFlowResult": (".flow", "UnicornTradingFlowResult"),
    "run_unicorn_trading_flow": (".flow", "run_unicorn_trading_flow"),
}


def __getattr__(name: str) -> Any:
    if name not in _LAZY_EXPORTS:
        raise AttributeError(f"module {__name__!r} has no attribute {name!r}")
    module_name, attr_name = _LAZY_EXPORTS[name]
    value = getattr(import_module(module_name, __name__), attr_name)
    globals()[name] = value
    return value

__all__ = [
    "MarketNarrative",
    "RiskBudget",
    "TradingPlan",
    "UnicornTradingFlowResult",
    "run_unicorn_trading_flow",
]
