"""TimeEngine v1 — config-driven killzone / macro / time-anchor evaluator.

Public surface (per `docs/m2/confluence_layer_contract.md` §4A.7 timing_context
calculator input contract):

    >>> from ict_trader.time_engine import TimeEngine, CalendarConfig
    >>> engine = TimeEngine(CalendarConfig.from_yaml("config/calendar.yaml"))
    >>> ctx = engine.evaluate(ts=datetime(..., tzinfo=UTC), instrument="MNQ")
    >>> ctx.in_killzone, ctx.in_macro, ctx.distance_to_nmo
"""

from .engine import (
    AnchorPrices,
    CalendarConfig,
    TimeEngine,
    TimeEngineError,
)
from .models import (
    AvoidWindow,
    InstrumentClass,
    IpdaLookbackConfig,
    KillzoneTier,
    KillzoneWindow,
    MacroWindow,
    TimeAnchor,
    TimingContext,
)

__all__ = [
    "AnchorPrices",
    "AvoidWindow",
    "CalendarConfig",
    "InstrumentClass",
    "IpdaLookbackConfig",
    "KillzoneTier",
    "KillzoneWindow",
    "MacroWindow",
    "TimeAnchor",
    "TimeEngine",
    "TimeEngineError",
    "TimingContext",
]
