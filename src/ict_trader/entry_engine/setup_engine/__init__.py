"""Setup state-machine v1 package — INN-172.

Houses the canonical Sprint-M2 stateful Setup state-machine:
``SetupStateMachineV1`` lives in ``state_machine.py`` and replaces the
Sprint 3.4 v0 instant-fill shortcut with the full ICT lifecycle:

    ARMED → TRIGGERED via LTF CISD detector
    TRIGGERED → FILLED via subsequent-bar price tap (no instant-fill)
    FILLED → CLOSED on SL / TP1 partial / TP2 / EOD (ADR-009 NY 15:55 ET)
    ARMED → INVALIDATED on narrative bias-flip (per knowledge/
            conflicts.md #040 — external signal, not price)
    ARMED/TRIGGERED → EXPIRED on ``entry_wait_bars`` /
            ``triggered_wait_bars`` deadlines

The Sprint 3.4 v0 (``ict_trader.setup_engine``) remains intact for the
existing W1-06 paper-sim adapter (SetupSimulator). v1 emits its own
``V1TransitionEvent`` / ``V1TransitionReason`` so the two state
machines stay fully isolated until the simulator migration lands in a
later EXEC.
"""

from .state_machine import (
    V1_EXIT_REASONS,
    SetupStateMachineV1,
    StateMachineV1Config,
    V1TransitionEvent,
    V1TransitionReason,
)

__all__ = [
    "V1_EXIT_REASONS",
    "SetupStateMachineV1",
    "StateMachineV1Config",
    "V1TransitionEvent",
    "V1TransitionReason",
]
