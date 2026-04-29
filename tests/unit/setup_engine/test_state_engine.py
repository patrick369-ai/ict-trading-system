"""Tests for SetupStateEngine — Sprint 3.4.A.

Covers the full state-machine grammar:
    ARMED → TRIGGERED → FILLED → CLOSED  (happy path tap-fill-TP2)
    ARMED → EXPIRED                       (entry_wait_bars elapsed)
    ARMED → INVALIDATED                   (close past SL pre-trigger)
    FILLED → FILLED                       (TP1 partial)
    FILLED → CLOSED                       (SL / TP2 / EOD)

v0 invariants:
    - Same-bar SL+TP → SL takes precedence (conservative)
    - TRIGGERED → FILLED happens same bar as ARMED → TRIGGERED (instant fill)
    - EOD = NY 15:55 ET (ADR-009)
"""

from __future__ import annotations

from datetime import UTC, datetime, time, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import (
    Setup,
    SetupModel,
    SetupQualityFlags,
    SetupState,
)
from ict_trader.pda_engine.models import FVGDirection
from ict_trader.setup_engine import (
    SetupStateEngine,
    SetupStateEngineConfig,
    TransitionReason,
)

SYMBOL = "MNQ"
TF = Timeframe.M5
# Bar timestamps in NY-AM session (well before EOD 15:55)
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
) -> Candle:
    return Candle(
        symbol=SYMBOL,
        timeframe=TF,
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
) -> Setup:
    return Setup(
        model_name=SetupModel.UNICORN,
        symbol=SYMBOL,
        timeframe=TF,
        direction=FVGDirection.BULLISH,
        formation_ts=_ts(-5),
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
) -> Setup:
    return Setup(
        model_name=SetupModel.OTE,
        symbol=SYMBOL,
        timeframe=TF,
        direction=FVGDirection.BEARISH,
        formation_ts=_ts(-5),
        entry_price=entry,
        sl_price=sl,
        tp1_price=tp1,
        tp2_price=tp2,
        supporting_atom_refs={"ote_zone": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["bearish test setup"],
    )


# ---------------------------------------------------------------------------
# Registration / lifecycle plumbing
# ---------------------------------------------------------------------------


def test_register_armed_setup_added_to_active() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    assert eng.get_active() == {s.id: SetupState.ARMED}


def test_register_rejects_non_armed_setup() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    # Pydantic frozen — must construct already-CLOSED via model_copy
    closed = s.model_copy(update={"state": SetupState.CLOSED})
    with pytest.raises(ValueError, match="ARMED"):
        eng.register([closed])


def test_register_idempotent_on_id() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    eng.register([s])  # second register no-op
    assert len(eng.get_active()) == 1


# ---------------------------------------------------------------------------
# ARMED step transitions
# ---------------------------------------------------------------------------


def test_armed_no_tap_remains_armed() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    # Bar entirely above entry zone, doesn't touch entry_price
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    events = eng.step(bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_tap_triggers_and_fills_same_bar_bullish() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()  # entry=18000, sl=17985
    eng.register([s])
    # Bar low 17995 < entry 18000 < high 18005 → tap
    bar = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17995"), c=Decimal("18003")
    )
    events = eng.step(bar)
    assert len(events) == 2
    assert events[0].reason == TransitionReason.TAP_TRIGGERED
    assert events[1].reason == TransitionReason.INSTANT_FILL
    assert events[0].from_state == SetupState.ARMED
    assert events[0].to_state == SetupState.TRIGGERED
    assert events[1].from_state == SetupState.TRIGGERED
    assert events[1].to_state == SetupState.FILLED
    assert eng.get_active()[s.id] == SetupState.FILLED


def test_armed_tap_triggers_bearish_mirror() -> None:
    eng = SetupStateEngine()
    s = _bearish_setup()  # entry=18000, sl=18015
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("17998"), h=Decimal("18005"), l=Decimal("17995"), c=Decimal("17997")
    )
    events = eng.step(bar)
    assert len(events) == 2
    assert eng.get_active()[s.id] == SetupState.FILLED


def test_armed_expires_after_entry_wait_bars() -> None:
    cfg = SetupStateEngineConfig(entry_wait_bars=3)
    eng = SetupStateEngine(cfg)
    s = _bullish_setup()
    eng.register([s])
    # 3 bars never tap (all above entry)
    for i in range(3):
        bar = _candle(
            offset=i,
            o=Decimal("18020"),
            h=Decimal("18025"),
            l=Decimal("18018"),
            c=Decimal("18022"),
        )
        events = eng.step(bar)
    assert events[-1].reason == TransitionReason.EXPIRED_NO_TRIGGER
    assert events[-1].to_state == SetupState.EXPIRED
    assert s.id not in eng.get_active()


def test_armed_no_invalidate_on_close_past_sl_bullish() -> None:
    """Sprint 3.4 上下游问题 #1: 早期 v0 把 'bar close past SL pre-fill' 当
    INVALIDATED trigger,但当 price 远离 entry 时会误触发(setup 是 passive
    limit-order,price 远离不应 invalidate)。ICT 实操语义:ARMED 只通过
    tap-fill 或 EXPIRED 退出;SL/TP 只在 fill 后生效。"""
    eng = SetupStateEngine()
    s = _bullish_setup()  # sl=17985, entry=18000
    eng.register([s])
    # Bar close 17975 < SL 17985 — old v0 would INVALIDATED, new v0 ignores
    bar = _candle(
        offset=0, o=Decimal("17990"), h=Decimal("17995"), l=Decimal("17970"), c=Decimal("17975")
    )
    events = eng.step(bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


def test_armed_no_invalidate_on_close_past_sl_bearish() -> None:
    eng = SetupStateEngine()
    s = _bearish_setup()  # sl=18015, entry=18000
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("18010"), h=Decimal("18030"), l=Decimal("18005"), c=Decimal("18025")
    )
    events = eng.step(bar)
    assert events == []
    assert eng.get_active()[s.id] == SetupState.ARMED


# ---------------------------------------------------------------------------
# FILLED step transitions — SL / TP1 partial / TP2
# ---------------------------------------------------------------------------


def test_filled_sl_hit_closes_bullish() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    # Bar 1: tap-fill
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    # Bar 2: low pierces SL 17985
    bar2 = _candle(
        offset=5, o=Decimal("18000"), h=Decimal("18002"), l=Decimal("17980"), c=Decimal("17990")
    )
    events = eng.step(bar2)
    sl_events = [e for e in events if e.reason == TransitionReason.SL_HIT]
    assert len(sl_events) == 1
    assert sl_events[0].to_state == SetupState.CLOSED


def test_filled_tp1_partial_keeps_filled_state() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()  # tp1=18030
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    # Bar 2: high pierces TP1
    bar2 = _candle(
        offset=5, o=Decimal("18010"), h=Decimal("18035"), l=Decimal("18008"), c=Decimal("18025")
    )
    events = eng.step(bar2)
    partials = [e for e in events if e.reason == TransitionReason.TP1_PARTIAL]
    assert len(partials) == 1
    # TP1 partial keeps FILLED (only 50% closed)
    assert eng.get_active()[s.id] == SetupState.FILLED


def test_filled_tp2_closes_after_partial() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()  # tp1=18030, tp2=18060
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    bar2 = _candle(
        offset=5, o=Decimal("18020"), h=Decimal("18035"), l=Decimal("18018"), c=Decimal("18028")
    )
    eng.step(bar2)
    bar3 = _candle(
        offset=10, o=Decimal("18040"), h=Decimal("18065"), l=Decimal("18038"), c=Decimal("18055")
    )
    events = eng.step(bar3)
    tp2_events = [e for e in events if e.reason == TransitionReason.TP2_HIT]
    assert len(tp2_events) == 1
    assert s.id not in eng.get_active()


def test_no_tp1_skips_partial_emit() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup(tp1=None, tp2=Decimal("18060"))
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    bar2 = _candle(
        offset=5, o=Decimal("18020"), h=Decimal("18065"), l=Decimal("18018"), c=Decimal("18055")
    )
    events = eng.step(bar2)
    partials = [e for e in events if e.reason == TransitionReason.TP1_PARTIAL]
    assert partials == []
    tp2 = [e for e in events if e.reason == TransitionReason.TP2_HIT]
    assert len(tp2) == 1


def test_sl_priority_over_tp_same_bar() -> None:
    """If a single bar hits both SL and TP, SL takes precedence (conservative
    fill model since intra-bar tick order is unknown)."""
    eng = SetupStateEngine()
    s = _bullish_setup()  # sl=17985, tp1=18030
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    # Bar 2 sweeps both SL low and TP1 high
    bar2 = _candle(
        offset=5, o=Decimal("18000"), h=Decimal("18035"), l=Decimal("17980"), c=Decimal("18020")
    )
    events = eng.step(bar2)
    closing = [e for e in events if e.to_state == SetupState.CLOSED]
    assert len(closing) == 1
    assert closing[0].reason == TransitionReason.SL_HIT


# ---------------------------------------------------------------------------
# EOD force close (ADR-009)
# ---------------------------------------------------------------------------


def test_eod_force_closes_filled_setups() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    # EOD bar: 15:55 ET = 19:55 UTC during DST (April → ET-4)
    eod_ts = datetime(2026, 4, 30, 19, 55, tzinfo=UTC)
    eod_bar = Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=eod_ts,
        open=Decimal("18010"),
        high=Decimal("18012"),
        low=Decimal("18008"),
        close=Decimal("18011"),
    )
    events = eng.step(eod_bar)
    eod = [e for e in events if e.reason == TransitionReason.EOD_FORCE_CLOSE]
    assert len(eod) == 1
    assert eod[0].to_state == SetupState.CLOSED
    assert eod[0].price_at_event == Decimal("18011")  # closed at bar.close


def test_eod_expires_armed_setups() -> None:
    """ARMED at EOD without tap → expire (no fill possible after market close)."""
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    eod_ts = datetime(2026, 4, 30, 19, 55, tzinfo=UTC)
    eod_bar = Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=eod_ts,
        open=Decimal("18020"),
        high=Decimal("18025"),
        low=Decimal("18018"),
        close=Decimal("18022"),
    )
    events = eng.step(eod_bar)
    assert events[0].reason == TransitionReason.EOD_FORCE_CLOSE
    assert events[0].to_state == SetupState.EXPIRED


def test_custom_eod_time() -> None:
    cfg = SetupStateEngineConfig(eod_close_time_ny=time(10, 30))
    eng = SetupStateEngine(cfg)
    s = _bullish_setup()
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    # 10:30 ET = 14:30 UTC during DST
    eod_ts = datetime(2026, 4, 30, 14, 30, tzinfo=UTC)
    eod_bar = Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=eod_ts,
        open=Decimal("18010"),
        high=Decimal("18012"),
        low=Decimal("18008"),
        close=Decimal("18011"),
    )
    events = eng.step(eod_bar)
    assert any(e.reason == TransitionReason.EOD_FORCE_CLOSE for e in events)


# ---------------------------------------------------------------------------
# Multi-setup concurrency
# ---------------------------------------------------------------------------


def test_multiple_setups_step_independently() -> None:
    eng = SetupStateEngine()
    bull = _bullish_setup()  # entry=18000
    # Bear at distant entry so the bullish-tap bar doesn't accidentally
    # cross both entries simultaneously
    bear = _bearish_setup(
        entry=Decimal("18500"),
        sl=Decimal("18515"),
        tp1=Decimal("18470"),
        tp2=Decimal("18440"),
    )
    eng.register([bull, bear])
    # Bar taps bull entry (18000) only — far below bear entry (18500)
    bar = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar)
    states = eng.get_active()
    assert states[bull.id] == SetupState.FILLED
    assert states[bear.id] == SetupState.ARMED


def test_all_transitions_preserves_per_setup_order() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    bar1 = _candle(
        offset=0, o=Decimal("18002"), h=Decimal("18005"), l=Decimal("17999"), c=Decimal("18003")
    )
    eng.step(bar1)
    bar2 = _candle(
        offset=5, o=Decimal("18020"), h=Decimal("18065"), l=Decimal("18018"), c=Decimal("18055")
    )
    eng.step(bar2)
    transitions = eng.all_transitions()
    reasons = [t.reason for t in transitions]
    # Order: TAP_TRIGGERED, INSTANT_FILL, TP1_PARTIAL, TP2_HIT
    assert reasons == [
        TransitionReason.TAP_TRIGGERED,
        TransitionReason.INSTANT_FILL,
        TransitionReason.TP1_PARTIAL,
        TransitionReason.TP2_HIT,
    ]


def test_closed_setups_accessible_after_close() -> None:
    eng = SetupStateEngine()
    s = _bullish_setup()
    eng.register([s])
    # Force EXPIRED
    cfg = SetupStateEngineConfig(entry_wait_bars=1)
    eng = SetupStateEngine(cfg)
    eng.register([s])
    bar = _candle(
        offset=0, o=Decimal("18020"), h=Decimal("18025"), l=Decimal("18018"), c=Decimal("18022")
    )
    eng.step(bar)
    closed = eng.closed_setups()
    assert len(closed) == 1
    assert closed[0].state == SetupState.EXPIRED
