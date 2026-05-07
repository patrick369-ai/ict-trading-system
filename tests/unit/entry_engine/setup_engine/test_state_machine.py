"""Tests for ``SetupStateMachineV1`` — INN-172.

Covers the v1 lifecycle:

    Registration / lifecycle plumbing
    ARMED → TRIGGERED via LTF CISD (Unicorn / OTE SOP step 7)
    No same-bar instant-fill (TRIGGERED → FILLED on next bar tap)
    ARMED → INVALIDATED via narrative bias-flip (knowledge/conflicts.md #040)
    Passive limit-order semantics (close-past-SL pre-fill ignored)
    EXPIRED on entry_wait_bars / triggered_wait_bars
    FILLED → CLOSED on SL / TP1 partial / TP2
    EOD force-close (ADR-009)
    Multi-setup independence
    Config validation
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import UUID, uuid4

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import (
    Setup,
    SetupModel,
    SetupQualityFlags,
    SetupState,
)
from ict_trader.entry_engine.setup_engine import (
    V1_EXIT_REASONS,
    SetupStateMachineV1,
    StateMachineV1Config,
    V1TransitionEvent,
    V1TransitionReason,
)
from ict_trader.market_structure.models import Direction
from ict_trader.pda_engine.models import CISD, CISDState, FVGDirection
from ict_trader.planning.models import MarketNarrative

SYMBOL = "MNQ"
TF = Timeframe.M5
LTF = Timeframe.M1
# NY-AM session, well before EOD 15:55
BASE_TS = datetime(2026, 4, 30, 14, 0, tzinfo=UTC)  # 10:00 ET (DST = ET-4)


def _ts(minutes_offset: int) -> datetime:
    return BASE_TS + timedelta(minutes=minutes_offset)


def _candle(
    *,
    offset: int,
    o: Decimal,
    h: Decimal,
    l: Decimal,  # noqa: E741 — `l` mirrors OHLC convention
    c: Decimal,
    tf: Timeframe = TF,
) -> Candle:
    return Candle(
        symbol=SYMBOL,
        timeframe=tf,
        ts_utc=_ts(offset),
        open=o,
        high=h,
        low=l,
        close=c,
    )


def _bullish_setup(
    *,
    entry: Decimal = Decimal("18000"),
    sl: Decimal = Decimal("17985"),
    tp1: Decimal | None = Decimal("18030"),
    tp2: Decimal | None = Decimal("18060"),
    formation_offset: int = -5,
) -> Setup:
    return Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=TF,
        direction=Direction.BULLISH,
        formation_ts=_ts(formation_offset),
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        supporting_atom_refs={"breaker": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["bullish test setup"],
    )


def _bearish_setup(
    *,
    entry: Decimal = Decimal("18000"),
    sl: Decimal = Decimal("18015"),
    tp1: Decimal | None = Decimal("17970"),
    tp2: Decimal | None = Decimal("17940"),
    formation_offset: int = -5,
) -> Setup:
    return Setup(
        model_name=SetupModel.OTE,
        symbol=SYMBOL,
        timeframe=TF,
        direction=Direction.BEARISH,
        formation_ts=_ts(formation_offset),
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        supporting_atom_refs={"ote_zone": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["bearish test setup"],
    )


def _cisd(
    *,
    direction: FVGDirection,
    sensitive: Decimal,
    trigger_offset: int,
    timeframe: Timeframe = LTF,
    symbol: str = SYMBOL,
) -> CISD:
    return CISD(
        parent_ifvg_id=uuid4(),
        symbol=symbol,
        timeframe=timeframe,
        direction=direction,
        trigger_bar_ts=_ts(trigger_offset),
        sensitive_price=sensitive,
        state=CISDState.ACTIVE,
        state_history=[(CISDState.ACTIVE, _ts(trigger_offset))],
    )


def _narrative(direction: Direction, *, confidence: float = 0.7) -> MarketNarrative:
    return MarketNarrative(
        snapshot_id=uuid4(),
        generated_at=BASE_TS,
        directional_bias=direction,
        confidence=confidence,
        reasoning="test narrative",
    )


# ---------------------------------------------------------------------------
# Registration / lifecycle plumbing (5)
# ---------------------------------------------------------------------------


def test_register_armed_setup_added_to_active() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    assert eng.get_active() == {s.id: SetupState.ARMED}


def test_register_rejects_non_armed_setup() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    closed = s.model_copy(update={"state": SetupState.CLOSED})
    with pytest.raises(ValueError, match="ARMED"):
        eng.register([closed])


def test_register_idempotent_on_id() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    eng.register([s])
    assert len(eng.get_active()) == 1


def test_get_active_returns_state_map() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    states = eng.get_active()
    assert isinstance(states, dict)
    assert states[s.id] == SetupState.ARMED


def test_all_transitions_aggregates_active_and_closed() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("17996"), h=Decimal("17999"), l=Decimal("17993"), c=Decimal("17997")
    )
    eng.step(bar=bar0, cisds=[cisd])
    assert len(eng.all_transitions()) == 1
    bar1 = _candle(
        offset=5, o=Decimal("17998"), h=Decimal("18005"), l=Decimal("17996"), c=Decimal("18002")
    )
    eng.step(bar=bar1)
    assert len(eng.all_transitions()) == 2


# ---------------------------------------------------------------------------
# ARMED → TRIGGERED via LTF CISD (10)
# ---------------------------------------------------------------------------


def test_armed_no_cisd_remains_armed() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_matching_cisd_triggers_bullish() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED
    assert events[0].from_state == SetupState.ARMED
    assert events[0].to_state == SetupState.TRIGGERED
    assert events[0].price_at_event == Decimal("17995")
    assert str(cisd.id) in events[0].note
    assert eng.get_active()[s.id] == SetupState.TRIGGERED


def test_armed_matching_cisd_triggers_bearish() -> None:
    eng = SetupStateMachineV1()
    s = _bearish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BEARISH, sensitive=Decimal("18005"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("17980"), h=Decimal("17985"), l=Decimal("17975"), c=Decimal("17978")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED
    assert eng.get_active()[s.id] == SetupState.TRIGGERED


def test_armed_cisd_wrong_symbol_no_trigger() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=0,
        symbol="ES",
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_cisd_wrong_direction_no_trigger() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    # Bearish CISD against a bullish setup — direction mismatch
    cisd = _cisd(direction=FVGDirection.BEARISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_cisd_same_timeframe_rejected_when_lower_required() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=0,
        timeframe=TF,  # same as setup TF — not a LOWER timeframe
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_cisd_higher_timeframe_rejected() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=0,
        timeframe=Timeframe.H1,
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []


def test_armed_cisd_same_timeframe_allowed_when_lower_disabled() -> None:
    cfg = StateMachineV1Config(cisd_require_lower_timeframe=False)
    eng = SetupStateMachineV1(cfg)
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=0,
        timeframe=TF,
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED


def test_armed_cisd_predates_formation_no_trigger() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup(formation_offset=0)  # formation at offset 0
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=-3,  # CISD fired BEFORE setup formed
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []


def test_armed_cisd_after_current_bar_no_trigger() -> None:
    """CISD with trigger_bar_ts in the future relative to the current bar
    must not be consumed (caller filtering safety net)."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17995"),
        trigger_offset=10,  # future
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []


def test_armed_cisd_far_proximity_no_trigger() -> None:
    """A CISD whose sensitive_price falls well outside the proximity
    window (cisd_proximity_factor * risk_per_unit) must not trigger."""
    eng = SetupStateMachineV1()
    # entry=18000, sl=17985 -> risk_per_unit = 15
    # default factor=1 -> proximity window = ±15 around entry = [17985, 18015]
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17900"),  # 100 below entry — outside ±15 window
        trigger_offset=0,
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert events == []


def test_armed_cisd_proximity_at_boundary_triggers() -> None:
    """Sensitive price exactly at the proximity boundary (entry - risk_per_unit)
    triggers (inclusive boundary)."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()  # risk_per_unit = 15
    eng.register([s])
    cisd = _cisd(
        direction=FVGDirection.BULLISH,
        sensitive=Decimal("17985"),  # exactly entry - 15
        trigger_offset=0,
    )
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED


def test_armed_first_matching_cisd_wins_over_subsequent() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd_a = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    cisd_b = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17988"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd_a, cisd_b])
    assert len(events) == 1
    assert str(cisd_a.id) in events[0].note


# ---------------------------------------------------------------------------
# No instant fill (4)
# ---------------------------------------------------------------------------


def test_armed_cisd_does_not_fill_same_bar_even_when_tap_present() -> None:
    """INN-172 scope: no instant-fill. Even when the CISD-bearing bar
    also taps entry_price, the same bar emits ONLY the
    ARMED → TRIGGERED transition; FILLED waits for the next bar."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()  # entry=18000
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    # Bar both taps entry (low <= entry <= high) AND has the CISD
    bar = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17995"), c=Decimal("18003")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED
    assert eng.get_active()[s.id] == SetupState.TRIGGERED  # not FILLED


def test_triggered_fills_on_next_bar_tap() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    # Bar 0: trigger only (no tap so we cleanly observe step boundary)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar0, cisds=[cisd])
    # Bar 1: taps entry → FILLED
    bar1 = _candle(
        offset=5, o=Decimal("18010"), h=Decimal("18012"), l=Decimal("17998"), c=Decimal("18001")
    )
    events = eng.step(bar=bar1)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.TAP_FILLED
    assert events[0].price_at_event == s.entry_price
    assert eng.get_active()[s.id] == SetupState.FILLED


def test_triggered_no_tap_remains_triggered() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar0, cisds=[cisd])
    # Bar 1: doesn't tap (price moved away above entry)
    bar1 = _candle(
        offset=5, o=Decimal("18030"), h=Decimal("18040"), l=Decimal("18025"), c=Decimal("18035")
    )
    events = eng.step(bar=bar1)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.TRIGGERED


def test_triggered_to_filled_emits_only_tap_filled() -> None:
    """Verify the v1 emit shape: TRIGGERED → FILLED is a single event
    with reason TAP_FILLED (no INSTANT_FILL legacy reason)."""
    eng = SetupStateMachineV1()
    s = _bearish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BEARISH, sensitive=Decimal("18005"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("17970"), h=Decimal("17975"), l=Decimal("17965"), c=Decimal("17968")
    )
    eng.step(bar=bar0, cisds=[cisd])
    bar1 = _candle(
        offset=5, o=Decimal("17995"), h=Decimal("18005"), l=Decimal("17990"), c=Decimal("18002")
    )
    events = eng.step(bar=bar1)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.TAP_FILLED
    assert events[0].from_state == SetupState.TRIGGERED
    assert events[0].to_state == SetupState.FILLED


# ---------------------------------------------------------------------------
# Bias-flip ARMED → INVALIDATED (6)
# ---------------------------------------------------------------------------


def test_armed_bias_flip_bullish_to_bearish_invalidates() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    narrative = _narrative(Direction.BEARISH)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, narrative=narrative)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.BIAS_FLIPPED
    assert events[0].from_state == SetupState.ARMED
    assert events[0].to_state == SetupState.INVALIDATED
    assert "narrative_bias=bearish" in events[0].note
    assert s.id not in eng.get_active()


def test_armed_bias_flip_bearish_to_bullish_invalidates() -> None:
    eng = SetupStateMachineV1()
    s = _bearish_setup()
    eng.register([s])
    narrative = _narrative(Direction.BULLISH)
    bar = _candle(
        offset=0, o=Decimal("17980"), h=Decimal("17985"), l=Decimal("17975"), c=Decimal("17978")
    )
    events = eng.step(bar=bar, narrative=narrative)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.BIAS_FLIPPED


def test_armed_neutral_narrative_does_not_invalidate() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    narrative = _narrative(Direction.NEUTRAL, confidence=0.0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, narrative=narrative)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_aligned_narrative_does_not_invalidate() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    narrative = _narrative(Direction.BULLISH)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, narrative=narrative)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_no_narrative_does_not_invalidate() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, narrative=None)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_bias_flip_wins_over_coincident_cisd() -> None:
    """When both an opposing-bias narrative AND a matching CISD arrive
    on the same bar, BIAS_FLIPPED wins (passive ARMED is killed by
    external signal first)."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    narrative = _narrative(Direction.BEARISH)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd], narrative=narrative)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.BIAS_FLIPPED
    assert events[0].to_state == SetupState.INVALIDATED


def test_triggered_bias_flip_does_not_invalidate() -> None:
    """v1 scope locks bias-flip to ARMED only — TRIGGERED setups
    proceed to fill or expire on their own deadline regardless of a
    later bias flip (Risk Manager territory)."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar0, cisds=[cisd])
    assert eng.get_active()[s.id] == SetupState.TRIGGERED
    # Now flip bias on next bar — TRIGGERED should be unaffected.
    narrative = _narrative(Direction.BEARISH)
    bar1 = _candle(
        offset=5, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar1, narrative=narrative)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.TRIGGERED


# ---------------------------------------------------------------------------
# Passive #040 semantics — close-past-SL pre-fill is NOT invalidation (3)
# ---------------------------------------------------------------------------


def test_armed_no_invalidate_on_close_past_sl_bullish() -> None:
    """conflicts.md #040: ARMED is a passive limit-order; SL only
    applies post-fill. A bar whose close drops below SL while ARMED
    must NOT invalidate the setup — even if the bar is wildly far from
    the entry zone."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()  # entry=18000, sl=17985
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("17990"), h=Decimal("17995"), l=Decimal("17970"), c=Decimal("17975")
    )
    events = eng.step(bar=bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_no_invalidate_on_close_past_sl_bearish() -> None:
    eng = SetupStateMachineV1()
    s = _bearish_setup()  # entry=18000, sl=18015
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("18010"), h=Decimal("18030"), l=Decimal("18005"), c=Decimal("18025")
    )
    events = eng.step(bar=bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_close_past_sl_then_cisd_still_triggers() -> None:
    """After a close-past-SL bar (which #040 says is benign for ARMED),
    a subsequent matching CISD bar must still trigger the setup
    normally — passive timeout is the only ARMED→ closing path beyond
    bias flip."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    bar0 = _candle(
        offset=0, o=Decimal("17990"), h=Decimal("17995"), l=Decimal("17970"), c=Decimal("17975")
    )
    eng.step(bar=bar0)
    # Subsequent bar: matching CISD at proximity, no tap
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=5)
    bar1 = _candle(
        offset=5, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar1, cisds=[cisd])
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.LTF_CISD_TRIGGERED


# ---------------------------------------------------------------------------
# EXPIRED on entry_wait_bars / triggered_wait_bars (3)
# ---------------------------------------------------------------------------


def test_armed_expires_after_entry_wait_bars() -> None:
    cfg = StateMachineV1Config(entry_wait_bars=3)
    eng = SetupStateMachineV1(cfg)
    s = _bullish_setup()
    eng.register([s])
    events: list[V1TransitionEvent] = []
    for i in range(3):
        bar = _candle(
            offset=i,
            o=Decimal("18020"),
            h=Decimal("18025"),
            l=Decimal("18018"),
            c=Decimal("18022"),
        )
        events = eng.step(bar=bar)
    assert events[-1].reason == V1TransitionReason.EXPIRED_NO_TRIGGER
    assert events[-1].to_state == SetupState.EXPIRED
    assert s.id not in eng.get_active()


def test_triggered_expires_after_triggered_wait_bars() -> None:
    cfg = StateMachineV1Config(entry_wait_bars=20, triggered_wait_bars=2)
    eng = SetupStateMachineV1(cfg)
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar0, cisds=[cisd])
    # 2 bars without tap → TRIGGERED → EXPIRED
    last_events: list[V1TransitionEvent] = []
    for i in range(1, 3):
        bar = _candle(
            offset=5 * i,
            o=Decimal("18030"),
            h=Decimal("18040"),
            l=Decimal("18025"),
            c=Decimal("18035"),
        )
        last_events = eng.step(bar=bar)
    assert last_events[-1].reason == V1TransitionReason.EXPIRED_NO_TRIGGER
    assert last_events[-1].from_state == SetupState.TRIGGERED
    assert last_events[-1].to_state == SetupState.EXPIRED


def test_armed_expires_separate_from_triggered_deadline() -> None:
    """ARMED uses entry_wait_bars; once TRIGGERED switches to
    triggered_wait_bars. The two deadlines are independent counters."""
    cfg = StateMachineV1Config(entry_wait_bars=4, triggered_wait_bars=4)
    eng = SetupStateMachineV1(cfg)
    s = _bullish_setup()
    eng.register([s])
    # 3 bars ARMED without CISD (still under entry_wait_bars)
    for i in range(3):
        bar = _candle(
            offset=i,
            o=Decimal("18020"),
            h=Decimal("18025"),
            l=Decimal("18018"),
            c=Decimal("18022"),
        )
        eng.step(bar=bar)
    assert eng.get_active()[s.id] == SetupState.ARMED
    # Now trigger via CISD — moves to TRIGGERED with fresh counter
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=3)
    bar3 = _candle(
        offset=3, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar3, cisds=[cisd])
    assert eng.get_active()[s.id] == SetupState.TRIGGERED
    # 3 bars TRIGGERED without tap (under triggered_wait_bars=4) — still TRIGGERED
    for i in range(4, 7):
        bar = _candle(
            offset=i,
            o=Decimal("18030"),
            h=Decimal("18040"),
            l=Decimal("18025"),
            c=Decimal("18035"),
        )
        eng.step(bar=bar)
    assert eng.get_active()[s.id] == SetupState.TRIGGERED
    # 4th bar without tap → EXPIRED
    bar7 = _candle(
        offset=7, o=Decimal("18030"), h=Decimal("18040"), l=Decimal("18025"), c=Decimal("18035")
    )
    events = eng.step(bar=bar7)
    assert events[-1].reason == V1TransitionReason.EXPIRED_NO_TRIGGER
    assert events[-1].from_state == SetupState.TRIGGERED


# ---------------------------------------------------------------------------
# FILLED → CLOSED post-fill (6)
# ---------------------------------------------------------------------------


def _arm_trigger_fill(eng: SetupStateMachineV1, s: Setup) -> None:
    """Helper: drive a setup ARMED → TRIGGERED → FILLED via standard sequence."""
    cisd_dir = FVGDirection.BULLISH if s.direction == Direction.BULLISH else FVGDirection.BEARISH
    sensitive = (
        s.entry_price - Decimal("5") if s.direction == Direction.BULLISH else s.entry_price + Decimal("5")
    )
    cisd = _cisd(direction=cisd_dir, sensitive=sensitive, trigger_offset=0)
    if s.direction == Direction.BULLISH:
        bar0 = _candle(
            offset=0,
            o=Decimal("18020"),
            h=Decimal("18025"),
            l=Decimal("18018"),
            c=Decimal("18022"),
        )
        bar1 = _candle(
            offset=5,
            o=Decimal("18002"),
            h=Decimal("18005"),
            l=Decimal("17999"),
            c=Decimal("18003"),
        )
    else:
        bar0 = _candle(
            offset=0,
            o=Decimal("17980"),
            h=Decimal("17985"),
            l=Decimal("17975"),
            c=Decimal("17978"),
        )
        bar1 = _candle(
            offset=5,
            o=Decimal("17998"),
            h=Decimal("18001"),
            l=Decimal("17995"),
            c=Decimal("17997"),
        )
    eng.step(bar=bar0, cisds=[cisd])
    eng.step(bar=bar1)


def test_filled_sl_hit_closes_bullish() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()  # sl=17985
    eng.register([s])
    _arm_trigger_fill(eng, s)
    assert eng.get_active()[s.id] == SetupState.FILLED
    bar2 = _candle(
        offset=10, o=Decimal("18000"), h=Decimal("18002"), l=Decimal("17980"), c=Decimal("17990")
    )
    events = eng.step(bar=bar2)
    sl_events = [e for e in events if e.reason == V1TransitionReason.SL_HIT]
    assert len(sl_events) == 1
    assert sl_events[0].to_state == SetupState.CLOSED


def test_filled_sl_hit_closes_bearish() -> None:
    eng = SetupStateMachineV1()
    s = _bearish_setup()  # sl=18015
    eng.register([s])
    _arm_trigger_fill(eng, s)
    bar2 = _candle(
        offset=10, o=Decimal("18000"), h=Decimal("18020"), l=Decimal("17998"), c=Decimal("18016")
    )
    events = eng.step(bar=bar2)
    sl_events = [e for e in events if e.reason == V1TransitionReason.SL_HIT]
    assert len(sl_events) == 1


def test_filled_tp1_partial_keeps_filled_state() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()  # tp1=18030, tp2=18060
    eng.register([s])
    _arm_trigger_fill(eng, s)
    bar2 = _candle(
        offset=10, o=Decimal("18010"), h=Decimal("18035"), l=Decimal("18008"), c=Decimal("18025")
    )
    events = eng.step(bar=bar2)
    partials = [e for e in events if e.reason == V1TransitionReason.TP1_PARTIAL]
    assert len(partials) == 1
    assert eng.get_active()[s.id] == SetupState.FILLED


def test_filled_tp2_closes_after_partial() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    _arm_trigger_fill(eng, s)
    # Bar 2: tap TP1 only
    bar2 = _candle(
        offset=10, o=Decimal("18010"), h=Decimal("18035"), l=Decimal("18008"), c=Decimal("18025")
    )
    eng.step(bar=bar2)
    # Bar 3: tap TP2
    bar3 = _candle(
        offset=15, o=Decimal("18040"), h=Decimal("18065"), l=Decimal("18038"), c=Decimal("18055")
    )
    events = eng.step(bar=bar3)
    tp2_events = [e for e in events if e.reason == V1TransitionReason.TP2_HIT]
    assert len(tp2_events) == 1
    assert s.id not in eng.get_active()


def test_filled_no_tp1_skips_partial_emit() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup(tp1=None, tp2=Decimal("18060"))
    eng.register([s])
    _arm_trigger_fill(eng, s)
    bar2 = _candle(
        offset=10, o=Decimal("18020"), h=Decimal("18065"), l=Decimal("18018"), c=Decimal("18055")
    )
    events = eng.step(bar=bar2)
    partials = [e for e in events if e.reason == V1TransitionReason.TP1_PARTIAL]
    assert partials == []
    tp2 = [e for e in events if e.reason == V1TransitionReason.TP2_HIT]
    assert len(tp2) == 1


def test_filled_sl_priority_over_tp_same_bar() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    _arm_trigger_fill(eng, s)
    # Bar sweeps both SL low and TP1 high
    bar2 = _candle(
        offset=10, o=Decimal("18000"), h=Decimal("18035"), l=Decimal("17980"), c=Decimal("18020")
    )
    events = eng.step(bar=bar2)
    closing = [e for e in events if e.to_state == SetupState.CLOSED]
    assert len(closing) == 1
    assert closing[0].reason == V1TransitionReason.SL_HIT


# ---------------------------------------------------------------------------
# EOD force-close ADR-009 (4)
# ---------------------------------------------------------------------------


def _eod_bar(*, o: Decimal, h: Decimal, l: Decimal, c: Decimal) -> Candle:  # noqa: E741
    eod_ts = datetime(2026, 4, 30, 19, 55, tzinfo=UTC)  # 15:55 ET (DST)
    return Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=eod_ts,
        open=o,
        high=h,
        low=l,
        close=c,
    )


def test_eod_force_closes_filled_setups() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    _arm_trigger_fill(eng, s)
    eod = _eod_bar(o=Decimal("18010"), h=Decimal("18012"), l=Decimal("18008"), c=Decimal("18011"))
    events = eng.step(bar=eod)
    eod_events = [e for e in events if e.reason == V1TransitionReason.EOD_FORCE_CLOSE]
    assert len(eod_events) == 1
    assert eod_events[0].to_state == SetupState.CLOSED
    assert eod_events[0].price_at_event == Decimal("18011")


def test_eod_expires_armed_setups() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    eod = _eod_bar(o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022"))
    events = eng.step(bar=eod)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.EOD_FORCE_CLOSE
    assert events[0].from_state == SetupState.ARMED
    assert events[0].to_state == SetupState.EXPIRED


def test_eod_expires_triggered_setups() -> None:
    """A TRIGGERED setup that hasn't filled by EOD must EXPIRE — no
    fill possible after market close."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar0, cisds=[cisd])
    assert eng.get_active()[s.id] == SetupState.TRIGGERED
    eod = _eod_bar(o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022"))
    events = eng.step(bar=eod)
    assert len(events) == 1
    assert events[0].reason == V1TransitionReason.EOD_FORCE_CLOSE
    assert events[0].from_state == SetupState.TRIGGERED
    assert events[0].to_state == SetupState.EXPIRED


def test_custom_eod_time_close() -> None:
    cfg = StateMachineV1Config(eod_close_time_ny=time(10, 30))
    eng = SetupStateMachineV1(cfg)
    s = _bullish_setup()
    eng.register([s])
    _arm_trigger_fill(eng, s)
    # 10:30 ET = 14:30 UTC during DST — but our BASE_TS is at 14:00 UTC = 10:00 ET,
    # so 14:30 UTC is offset = 30 minutes
    early_eod = Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=datetime(2026, 4, 30, 14, 30, tzinfo=UTC),
        open=Decimal("18010"),
        high=Decimal("18012"),
        low=Decimal("18008"),
        close=Decimal("18011"),
    )
    events = eng.step(bar=early_eod)
    eod_events = [e for e in events if e.reason == V1TransitionReason.EOD_FORCE_CLOSE]
    assert len(eod_events) == 1


# ---------------------------------------------------------------------------
# Multi-setup independence (3)
# ---------------------------------------------------------------------------


def test_multi_setup_step_independently() -> None:
    eng = SetupStateMachineV1()
    bull = _bullish_setup()  # entry=18000
    bear = _bearish_setup(
        entry=Decimal("18500"),
        sl=Decimal("18515"),
        tp1=Decimal("18470"),
        tp2=Decimal("18440"),
    )
    eng.register([bull, bear])
    bull_cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar, cisds=[bull_cisd])
    states = eng.get_active()
    assert states[bull.id] == SetupState.TRIGGERED
    assert states[bear.id] == SetupState.ARMED


def test_multi_setup_each_consumes_matching_cisd() -> None:
    eng = SetupStateMachineV1()
    bull = _bullish_setup()
    bear = _bearish_setup(
        entry=Decimal("18500"),
        sl=Decimal("18515"),
        tp1=Decimal("18470"),
        tp2=Decimal("18440"),
    )
    eng.register([bull, bear])
    bull_cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bear_cisd = _cisd(direction=FVGDirection.BEARISH, sensitive=Decimal("18505"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18250"), h=Decimal("18260"), l=Decimal("18240"), c=Decimal("18255")
    )
    eng.step(bar=bar, cisds=[bull_cisd, bear_cisd])
    assert eng.get_active()[bull.id] == SetupState.TRIGGERED
    assert eng.get_active()[bear.id] == SetupState.TRIGGERED


def test_multi_setup_bias_flip_only_invalidates_opposing() -> None:
    eng = SetupStateMachineV1()
    bull = _bullish_setup()
    bear = _bearish_setup(
        entry=Decimal("18500"),
        sl=Decimal("18515"),
        tp1=Decimal("18470"),
        tp2=Decimal("18440"),
    )
    eng.register([bull, bear])
    narrative = _narrative(Direction.BEARISH)  # invalidates bullish only
    bar = _candle(
        offset=0, o=Decimal("18250"), h=Decimal("18260"), l=Decimal("18240"), c=Decimal("18255")
    )
    events = eng.step(bar=bar, narrative=narrative)
    setup_ids = {e.setup_id for e in events}
    assert bull.id in setup_ids
    assert bear.id not in setup_ids
    assert bull.id not in eng.get_active()
    assert eng.get_active()[bear.id] == SetupState.ARMED


# ---------------------------------------------------------------------------
# closed_setups + transition history (2)
# ---------------------------------------------------------------------------


def test_closed_setups_after_invalidate() -> None:
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    narrative = _narrative(Direction.BEARISH)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar=bar, narrative=narrative)
    closed = eng.closed_setups()
    assert len(closed) == 1
    assert closed[0].state == SetupState.INVALIDATED
    assert closed[0].triggering_cisd_id is None


def test_full_happy_path_emits_canonical_sequence() -> None:
    """End-to-end: ARMED → TRIGGERED → FILLED → CLOSED via TP2."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar0 = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    bar1 = _candle(
        offset=5, o=Decimal("18010"), h=Decimal("18012"), l=Decimal("17998"), c=Decimal("18001")
    )
    bar2 = _candle(
        offset=10, o=Decimal("18020"), h=Decimal("18035"), l=Decimal("18018"), c=Decimal("18025")
    )
    bar3 = _candle(
        offset=15, o=Decimal("18040"), h=Decimal("18065"), l=Decimal("18038"), c=Decimal("18055")
    )
    eng.step(bar=bar0, cisds=[cisd])
    eng.step(bar=bar1)
    eng.step(bar=bar2)
    eng.step(bar=bar3)
    transitions = eng.all_transitions()
    reasons = [t.reason for t in transitions]
    assert reasons == [
        V1TransitionReason.LTF_CISD_TRIGGERED,
        V1TransitionReason.TAP_FILLED,
        V1TransitionReason.TP1_PARTIAL,
        V1TransitionReason.TP2_HIT,
    ]


# ---------------------------------------------------------------------------
# Config + enum invariants (4)
# ---------------------------------------------------------------------------


def test_config_rejects_zero_entry_wait_bars() -> None:
    with pytest.raises(ValueError, match="entry_wait_bars"):
        StateMachineV1Config(entry_wait_bars=0)


def test_config_rejects_zero_triggered_wait_bars() -> None:
    with pytest.raises(ValueError, match="triggered_wait_bars"):
        StateMachineV1Config(triggered_wait_bars=0)


def test_config_rejects_invalid_partial_pct() -> None:
    with pytest.raises(ValueError, match="tp1_partial_pct"):
        StateMachineV1Config(tp1_partial_pct=Decimal("1.5"))
    with pytest.raises(ValueError, match="tp1_partial_pct"):
        StateMachineV1Config(tp1_partial_pct=Decimal("0"))


def test_config_rejects_zero_proximity_factor() -> None:
    with pytest.raises(ValueError, match="cisd_proximity_factor"):
        StateMachineV1Config(cisd_proximity_factor=Decimal("0"))


def test_v1_exit_reasons_membership() -> None:
    """V1_EXIT_REASONS must cover every closing transition reason but
    none of the non-terminal ones."""
    assert V1TransitionReason.SL_HIT in V1_EXIT_REASONS
    assert V1TransitionReason.TP2_HIT in V1_EXIT_REASONS
    assert V1TransitionReason.EOD_FORCE_CLOSE in V1_EXIT_REASONS
    assert V1TransitionReason.EXPIRED_NO_TRIGGER in V1_EXIT_REASONS
    assert V1TransitionReason.BIAS_FLIPPED in V1_EXIT_REASONS
    # Non-terminal reasons MUST NOT be in the closing set
    assert V1TransitionReason.LTF_CISD_TRIGGERED not in V1_EXIT_REASONS
    assert V1TransitionReason.TAP_FILLED not in V1_EXIT_REASONS
    assert V1TransitionReason.TP1_PARTIAL not in V1_EXIT_REASONS


def test_event_carries_bar_context() -> None:
    """Audit / replay: every emitted event records the bar's H/L/C."""
    eng = SetupStateMachineV1()
    s = _bullish_setup()
    eng.register([s])
    cisd = _cisd(direction=FVGDirection.BULLISH, sensitive=Decimal("17995"), trigger_offset=0)
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar=bar, cisds=[cisd])
    ev = events[0]
    assert ev.bar_high == Decimal("18025")
    assert ev.bar_low == Decimal("18018")
    assert ev.bar_close == Decimal("18022")
    assert ev.ts == bar.ts_utc
    assert isinstance(ev.id, UUID)
    assert isinstance(ev.setup_id, UUID)
