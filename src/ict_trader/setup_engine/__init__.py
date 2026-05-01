"""Setup Engine — Sprint 3.4 stateful Setup state machine + simulator.

Bridges the gap between ``entry_engine`` (stateless detector emitting ARMED
Setup) and a real Order Engine. This module:

    1. Tracks ARMED Setup across bars (SetupStateEngine — stateful)
    2. Advances state via bar-by-bar evaluation (ARMED → TRIGGERED → FILLED
       → CLOSED / EXPIRED / INVALIDATED)
    3. Emits SetupTransitionEvent for audit + replay
    4. Aggregates closed setups into SimulatedTrade with P&L

v0 simplifications (留 v1):
    - Trigger = price tap (candle range overlaps entry_price); LTF CISD
      validation deferred to v1
    - Fill = instant at entry_price, slippage=0, fee=0
    - Same-bar TP+SL ambiguity → SL takes precedence (conservative)
    - Bias flip INVALIDATED — bias is fixed input per simulation run for v0
    - Risk gate (1% per trade / 3% daily / max_concurrent) — recorded but
      not enforced; Phase 10 Risk Manager owns enforcement
"""

from .engine import SetupStateEngine, SetupStateEngineConfig
from .models import (
    EXIT_REASONS,
    InstrumentSpec,
    SetupDecision,
    SetupDecisionStatus,
    SetupTransitionEvent,
    SimulatedTrade,
    TransitionReason,
)
from .simulator import SetupSimulator, SimulationReport

__all__ = [
    "EXIT_REASONS",
    "InstrumentSpec",
    "SetupSimulator",
    "SetupDecision",
    "SetupDecisionStatus",
    "SetupStateEngine",
    "SetupStateEngineConfig",
    "SetupTransitionEvent",
    "SimulatedTrade",
    "SimulationReport",
    "TransitionReason",
]
