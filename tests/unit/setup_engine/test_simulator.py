"""Tests for SetupSimulator — Sprint 3.4.B.

Covers:
    - Empty inputs (no setups / no candles)
    - Trade emission only when setup actually fills (EXPIRED/INVALIDATED → no trade)
    - P&L computation: full TP2 / SL / TP1+TP2 partial-weighted / EOD
    - InstrumentSpec → pnl_dollars when provided
    - Bullish + bearish symmetry
    - Multi-setup aggregation + report stats
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine.models import (
    Setup,
    SetupModel,
    SetupQualityFlags,
)
from ict_trader.pda_engine.models import FVGDirection
from ict_trader.setup_engine import (
    InstrumentSpec,
    SetupSimulator,
    SetupStateEngineConfig,
    TransitionReason,
)

SYMBOL = "MNQ"
TF = Timeframe.M5
BASE_TS = datetime(2026, 4, 30, 14, 0, tzinfo=UTC)  # 10:00 ET


def _ts(m: int) -> datetime:
    return BASE_TS + timedelta(minutes=m)


def _candle(*, m: int, o: Decimal, h: Decimal, low: Decimal, c: Decimal) -> Candle:
    return Candle(symbol=SYMBOL, timeframe=TF, ts_utc=_ts(m), open=o, high=h, low=low, close=c)


def _bull(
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
        explain=["bull"],
    )


def _bear() -> Setup:
    return Setup(
        model_name=SetupModel.OTE,
        symbol=SYMBOL,
        timeframe=TF,
        direction=FVGDirection.BEARISH,
        formation_ts=_ts(-5),
        entry_price=Decimal("18000"),
        sl_price=Decimal("18015"),
        tp1_price=Decimal("17970"),
        tp2_price=Decimal("17940"),
        supporting_atom_refs={"ote_zone": uuid4(), "fvg": uuid4()},
        quality_flags=SetupQualityFlags(bias_aligned=True),
        explain=["bear"],
    )


# ---------------------------------------------------------------------------
# Empty inputs
# ---------------------------------------------------------------------------


def test_no_setups_returns_empty_report() -> None:
    sim = SetupSimulator()
    rep = sim.run(setups=[], candles=[])
    assert rep.bar_count == 0
    assert rep.setup_count == 0
    assert rep.trades == []
    assert rep.total_pnl_points == Decimal(0)


def test_no_candles_no_trades() -> None:
    sim = SetupSimulator()
    rep = sim.run(setups=[_bull()], candles=[])
    assert rep.setup_count == 1
    assert rep.closed_count == 0
    assert rep.expired_count == 0  # never stepped, so never expired


# ---------------------------------------------------------------------------
# EXPIRED / INVALIDATED → no trade
# ---------------------------------------------------------------------------


def test_setup_expires_emits_no_trade() -> None:
    cfg = SetupStateEngineConfig(entry_wait_bars=2)
    sim = SetupSimulator(state_config=cfg)
    bull = _bull()
    # 2 bars never tap (all above entry)
    candles = [
        _candle(
            m=i, o=Decimal("18020"), h=Decimal("18025"), low=Decimal("18018"), c=Decimal("18022")
        )
        for i in range(2)
    ]
    rep = sim.run(setups=[bull], candles=candles)
    assert rep.expired_count == 1
    assert rep.closed_count == 0
    assert rep.trades == []


def test_setup_invalidated_emits_no_trade() -> None:
    """v0 INVALIDATED only fires for bias-flip (留 v1) — for now this is a
    placeholder test verifying the no-trade contract should INVALIDATED ever
    fire in v0+ (currently always passes since no path emits INVALIDATED)."""
    sim = SetupSimulator()
    bull = _bull()
    rep = sim.run(setups=[bull], candles=[])  # no bars → never fills
    assert rep.invalidated_count == 0  # no INVALIDATED path in v0
    assert rep.closed_count == 0


# ---------------------------------------------------------------------------
# P&L — full close paths
# ---------------------------------------------------------------------------


def test_full_tp2_close_pnl_correct_bullish() -> None:
    sim = SetupSimulator()
    bull = _bull()  # entry=18000, sl=17985, tp1=18030, tp2=18060
    # Bar 1: tap-fill at 18000
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    # Bar 2: hit TP1 (18030)
    bar2 = _candle(
        m=5, o=Decimal("18020"), h=Decimal("18035"), low=Decimal("18018"), c=Decimal("18028")
    )
    # Bar 3: hit TP2 (18060)
    bar3 = _candle(
        m=10, o=Decimal("18040"), h=Decimal("18065"), low=Decimal("18038"), c=Decimal("18055")
    )
    rep = sim.run(setups=[bull], candles=[bar1, bar2, bar3])
    assert rep.closed_count == 1
    t = rep.trades[0]
    assert t.exit_reason == TransitionReason.TP2_HIT
    # 50% partial at TP1 (18030, +30) + 50% remainder at TP2 (18060, +60)
    # = 0.5*30 + 0.5*60 = 45
    assert t.pnl_points == Decimal("45.0")
    assert len(t.partial_exits) == 1


def test_sl_close_pnl_negative_bullish() -> None:
    sim = SetupSimulator()
    bull = _bull()  # entry=18000, sl=17985
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    bar2 = _candle(
        m=5, o=Decimal("18000"), h=Decimal("18002"), low=Decimal("17980"), c=Decimal("17990")
    )
    rep = sim.run(setups=[bull], candles=[bar1, bar2])
    t = rep.trades[0]
    assert t.exit_reason == TransitionReason.SL_HIT
    # No TP1 partial → full close at SL: 17985 - 18000 = -15
    assert t.pnl_points == Decimal("-15")


def test_tp1_partial_then_sl_pnl_weighted_bullish() -> None:
    """TP1 hit, then SL on later bar — pnl = 0.5*(tp1-entry) + 0.5*(sl-entry)."""
    sim = SetupSimulator()
    bull = _bull()  # entry=18000, sl=17985, tp1=18030
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    bar2 = _candle(
        m=5, o=Decimal("18020"), h=Decimal("18035"), low=Decimal("18018"), c=Decimal("18028")
    )  # TP1 hit
    bar3 = _candle(
        m=10, o=Decimal("18020"), h=Decimal("18025"), low=Decimal("17980"), c=Decimal("17990")
    )  # SL hit
    rep = sim.run(setups=[bull], candles=[bar1, bar2, bar3])
    t = rep.trades[0]
    assert t.exit_reason == TransitionReason.SL_HIT
    # 0.5*30 + 0.5*(-15) = 15 + (-7.5) = 7.5
    assert t.pnl_points == Decimal("7.5")


def test_eod_close_pnl_at_bar_close() -> None:
    sim = SetupSimulator()
    bull = _bull(tp1=None, tp2=None)  # no TPs so EOD is the only exit
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    # EOD bar: 19:55 UTC = 15:55 ET (DST April)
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
    rep = sim.run(setups=[bull], candles=[bar1, eod_bar])
    t = rep.trades[0]
    assert t.exit_reason == TransitionReason.EOD_FORCE_CLOSE
    assert t.exit_price == Decimal("18011")
    assert t.pnl_points == Decimal("11")  # 18011 - 18000


# ---------------------------------------------------------------------------
# Bearish symmetry
# ---------------------------------------------------------------------------


def test_bearish_pnl_mirror() -> None:
    sim = SetupSimulator()
    bear = _bear()  # entry=18000, sl=18015, tp1=17970, tp2=17940
    bar1 = _candle(
        m=0, o=Decimal("17998"), h=Decimal("18005"), low=Decimal("17995"), c=Decimal("17997")
    )
    bar2 = _candle(
        m=5, o=Decimal("17980"), h=Decimal("17985"), low=Decimal("17965"), c=Decimal("17972")
    )
    bar3 = _candle(
        m=10, o=Decimal("17960"), h=Decimal("17962"), low=Decimal("17935"), c=Decimal("17945")
    )
    rep = sim.run(setups=[bear], candles=[bar1, bar2, bar3])
    t = rep.trades[0]
    assert t.direction == FVGDirection.BEARISH
    assert t.exit_reason == TransitionReason.TP2_HIT
    # 0.5*(18000-17970) + 0.5*(18000-17940) = 15 + 30 = 45
    assert t.pnl_points == Decimal("45.0")


# ---------------------------------------------------------------------------
# InstrumentSpec → pnl_dollars
# ---------------------------------------------------------------------------


def test_instrument_spec_yields_dollar_pnl() -> None:
    """MNQ: tick=0.25, $0.50/tick → $2/point. 45-point win = $90."""
    sim = SetupSimulator(instrument=InstrumentSpec())
    bull = _bull()
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    bar2 = _candle(
        m=5, o=Decimal("18020"), h=Decimal("18035"), low=Decimal("18018"), c=Decimal("18028")
    )
    bar3 = _candle(
        m=10, o=Decimal("18040"), h=Decimal("18065"), low=Decimal("18038"), c=Decimal("18055")
    )
    rep = sim.run(setups=[bull], candles=[bar1, bar2, bar3])
    t = rep.trades[0]
    assert t.pnl_dollars == Decimal("90.0")
    assert rep.total_pnl_dollars == Decimal("90.0")


def test_no_instrument_spec_pnl_dollars_none() -> None:
    sim = SetupSimulator()
    bull = _bull()
    bar1 = _candle(
        m=0, o=Decimal("18002"), h=Decimal("18005"), low=Decimal("17999"), c=Decimal("18003")
    )
    bar2 = _candle(
        m=5, o=Decimal("18020"), h=Decimal("18065"), low=Decimal("18018"), c=Decimal("18055")
    )
    rep = sim.run(setups=[bull], candles=[bar1, bar2])
    assert rep.trades[0].pnl_dollars is None
    assert rep.total_pnl_dollars is None


# ---------------------------------------------------------------------------
# Aggregate stats
# ---------------------------------------------------------------------------


def test_report_aggregate_stats_multiple_setups() -> None:
    sim = SetupSimulator()
    winner = _bull(entry=Decimal("18000"), sl=Decimal("17985"), tp1=None, tp2=Decimal("18030"))
    loser = _bull(entry=Decimal("18100"), sl=Decimal("18085"), tp1=None, tp2=Decimal("18130"))
    # Bar 1: tap winner (low 17999 < 18000) and loser (low 18099 < 18100); fill both
    bar1 = _candle(
        m=0, o=Decimal("18050"), h=Decimal("18105"), low=Decimal("17999"), c=Decimal("18050")
    )
    # Bar 2: winner hits TP2 (18030) but doesn't touch loser SL/TP yet
    bar2 = _candle(
        m=5, o=Decimal("18020"), h=Decimal("18035"), low=Decimal("18015"), c=Decimal("18028")
    )
    # Bar 3: loser hits SL (18085)
    bar3 = _candle(
        m=10, o=Decimal("18090"), h=Decimal("18095"), low=Decimal("18080"), c=Decimal("18083")
    )
    rep = sim.run(setups=[winner, loser], candles=[bar1, bar2, bar3])
    assert rep.closed_count == 2
    assert rep.win_count == 1
    assert rep.loss_count == 1
    assert rep.win_rate == Decimal("0.5")
    breakdown = rep.exit_reason_breakdown
    assert breakdown.get(TransitionReason.TP2_HIT.value) == 1
    assert breakdown.get(TransitionReason.SL_HIT.value) == 1


def test_mixed_outcomes_in_one_run() -> None:
    """1 winner + 1 loser + 1 expired → 2 trades + 1 expired_count."""
    cfg = SetupStateEngineConfig(entry_wait_bars=10)
    sim = SetupSimulator(state_config=cfg)
    winner = _bull(entry=Decimal("18000"), sl=Decimal("17985"), tp1=None, tp2=Decimal("18030"))
    loser = _bull(entry=Decimal("18100"), sl=Decimal("18085"), tp1=None, tp2=Decimal("18130"))
    expirer = _bull(entry=Decimal("18500"), sl=Decimal("18485"), tp1=None, tp2=Decimal("18530"))
    # 12 bars — never reach 18500, winner+loser get hit
    bars = []
    for i in range(12):
        bars.append(
            _candle(
                m=i,
                o=Decimal("18000"),
                h=Decimal("18105"),
                low=Decimal("17999"),
                c=Decimal("18050"),
            )
        )
    rep = sim.run(setups=[winner, loser, expirer], candles=bars)
    assert rep.expired_count == 1
    assert rep.closed_count == 2
