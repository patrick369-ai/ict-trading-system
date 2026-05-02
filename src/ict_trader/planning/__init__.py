"""Planning layer public API for M1."""

from importlib import import_module
from typing import Any

from .builder import build_trading_plan_from_narrative, build_trading_plan_from_profile_inputs
from .models import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    SessionState,
    TradingPlan,
    TradingPlanBuildResult,
    TradingPlanBuildStatus,
    WeeklyProfile,
)

_LAZY_EXPORTS: dict[str, tuple[str, str]] = {
    "OTETradingFlowResult": (".flow", "OTETradingFlowResult"),
    "UnicornTradingFlowResult": (".flow", "UnicornTradingFlowResult"),
    "run_ote_trading_flow": (".flow", "run_ote_trading_flow"),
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
    "DailyProfile",
    "MarketNarrative",
    "MarketRegime",
    "ProfileNarrativeInput",
    "RiskBudget",
    "SessionPermission",
    "SessionState",
    "TradingPlan",
    "TradingPlanBuildResult",
    "TradingPlanBuildStatus",
    "OTETradingFlowResult",
    "UnicornTradingFlowResult",
    "WeeklyProfile",
    "build_trading_plan_from_narrative",
    "build_trading_plan_from_profile_inputs",
    "run_ote_trading_flow",
    "run_unicorn_trading_flow",
]
