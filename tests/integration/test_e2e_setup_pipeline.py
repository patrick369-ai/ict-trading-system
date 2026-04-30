"""E2E pipeline test — Sprint 3.4.C.

Wires the four production layers together in one run:

    AtomSnapshot (synth via tests/unit/entry/_fixtures.py)
        ↓ entry_engine.detect (Unicorn + OTE)
    list[Setup, state=ARMED]
        ↓ SetupSimulator.run + ~200-bar candle stream
    SimulationReport (trades, P&L, exit reasons)

Three scenarios cover the three bias outcomes:
    - bullish bias → Unicorn fills+closes (TP2), OTE far below price → EXPIRED
    - bearish bias → mirror
    - neutral bias → both detectors return [] → 0 trades, no crash

Asserts (Sprint 3.4.C goals):
    1. No crash anywhere along the pipeline
    2. SimulationReport populated correctly (bar_count, setup_count, trades)
    3. Bullish/bearish: ≥1 closed trade with positive P&L (TP2 path)
    4. Both: P&L points and dollars (via InstrumentSpec) computed
    5. Neutral: zero setups → empty report

The test consciously uses the SAME fixture builders the unit tests use, so
the E2E exercises the production atom shapes — no shadow factories that
could drift from production contracts.
"""

from __future__ import annotations

from decimal import Decimal

from ict_trader.bias_engine.daily import BiasDirection
from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.entry_engine import (
    AtomSnapshot,
    OTEEntryDetector,
    Setup,
    SetupState,
    UnicornEntryDetector,
)
from ict_trader.pda_engine.models import (
    FVGDirection,
    LiquidityPoolType,
)
from ict_trader.setup_engine import (
    InstrumentSpec,
    SetupSimulator,
    SimulationReport,
    TransitionReason,
)
from tests.unit.entry import _fixtures as fx

SYMBOL = "MNQ"
TF = Timeframe.M5
TOTAL_BARS = 200  # HANDOFF spec — covers fill, partial, full close, EOD horizon


# ---------------------------------------------------------------------------
# Pipeline driver — one helper, three scenarios
# ---------------------------------------------------------------------------


def _detect_armed_setups(
    snapshot: AtomSnapshot,
    bias_direction: BiasDirection,
) -> list[Setup]:
    """Run both v0 entry detectors on one snapshot. Order is stable so
    the report's trade ordering is deterministic across runs."""
    bias = (
        fx.daily_bias(direction=bias_direction, dol=Decimal("17880"))
        if bias_direction == BiasDirection.BEARISH
        else fx.daily_bias(direction=bias_direction)
    )
    setups: list[Setup] = []
    setups.extend(UnicornEntryDetector().detect(snapshot, bias))
    setups.extend(OTEEntryDetector().detect(snapshot, bias))
    return setups


def _run_pipeline(
    snapshot: AtomSnapshot,
    bias_direction: BiasDirection,
    candles: list[Candle],
) -> tuple[list[Setup], SimulationReport]:
    setups = _detect_armed_setups(snapshot, bias_direction)
    report = SetupSimulator(instrument=InstrumentSpec()).run(setups=setups, candles=candles)
    return setups, report


# ---------------------------------------------------------------------------
# Candle helpers
# ---------------------------------------------------------------------------


def _candle(
    *,
    m: int,
    o: Decimal,
    h: Decimal,
    low: Decimal,
    c: Decimal,
) -> Candle:
    return Candle(
        symbol=SYMBOL,
        timeframe=TF,
        ts_utc=fx.ts(m),
        open=o,
        high=h,
        low=low,
        close=c,
    )


def _flat(*, m: int, mid: Decimal, span: Decimal = Decimal("2")) -> Candle:
    """Tight-range filler bar — used after the action so the stream length
    matches HANDOFF's 200-bar spec without disturbing the closed positions."""
    return _candle(m=m, o=mid, h=mid + span, low=mid - span, c=mid)


def _pad_with_flat(
    bars: list[Candle], *, target_count: int, mid: Decimal, start_minute: int
) -> list[Candle]:
    """Append flat-range filler until the stream reaches ``target_count`` bars."""
    minute = start_minute
    while len(bars) < target_count:
        bars.append(_flat(m=minute, mid=mid))
        minute += 5
    return bars


# ---------------------------------------------------------------------------
# Bullish scenario atoms + candle stream
# ---------------------------------------------------------------------------


def _bullish_snapshot() -> AtomSnapshot:
    """Bull-bias layout (prices in points, MNQ-shaped):
    Breaker [17995, 18005] ∩ FVG [18000, 18010]
        → Unicorn overlap [18000, 18005] → entry=18002.5, sl=17999
    OTE leg 17900→18020 → sweet_spot=17935.4 (price never reaches → EXPIRED)
    OB [17925, 17945] supplies OTE confluence
    BSL pool 18080 above entry → Unicorn TP1
    Bias DOL 18100 (default fixture) → Unicorn TP2 (DOL > entry, protective)
    """
    return fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BULLISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
            ),
        ],
        fvgs=[
            fx.fvg(
                direction=FVGDirection.BULLISH,
                top=Decimal("18010"),
                bottom=Decimal("18000"),
            ),
        ],
        obs=[
            fx.order_block(
                direction=FVGDirection.BULLISH,
                high=Decimal("17945"),
                low=Decimal("17925"),
            ),
        ],
        otes=[
            fx.ote_zone(
                direction=FVGDirection.BULLISH,
                leg_start_price=Decimal("17900"),
                leg_end_price=Decimal("18020"),
            ),
        ],
        pools=[
            fx.liquidity_pool(
                pool_type=LiquidityPoolType.BSL,
                price=Decimal("18080"),
            ),
        ],
    )


def _bullish_candles() -> list[Candle]:
    """Choreographed 200-bar stream:
    bar 0-2 (m=0..10): hover above Unicorn entry, no tap
    bar 3 (m=15):     dip taps entry 18002.5 → ARMED→TRIGGERED→FILLED
    bar 4-5:          climb, bar 5 spikes to TP1 18080 → 50% partial
    bar 6-7:          continue, bar 7 spikes to TP2 18100 → CLOSED (TP2_HIT)
    bar 8-14:         filler holding 18105 (OTE still ARMED, expires at bar 15)
    bar 15+:          filler — OTE EXPIRED, both setups inactive
    """
    bars: list[Candle] = []
    # 0-2: above entry, no tap
    bars.append(
        _candle(
            m=0, o=Decimal("18020"), h=Decimal("18025"), low=Decimal("18015"), c=Decimal("18022")
        )
    )
    bars.append(
        _candle(
            m=5, o=Decimal("18020"), h=Decimal("18024"), low=Decimal("18016"), c=Decimal("18018")
        )
    )
    bars.append(
        _candle(
            m=10, o=Decimal("18016"), h=Decimal("18020"), low=Decimal("18011"), c=Decimal("18015")
        )
    )
    # 3: tap entry 18002.5 (low=18000)
    bars.append(
        _candle(
            m=15, o=Decimal("18012"), h=Decimal("18014"), low=Decimal("18000"), c=Decimal("18008")
        )
    )
    # 4: pause above entry
    bars.append(
        _candle(
            m=20, o=Decimal("18008"), h=Decimal("18030"), low=Decimal("18005"), c=Decimal("18025")
        )
    )
    # 5: spike to TP1 18080
    bars.append(
        _candle(
            m=25, o=Decimal("18028"), h=Decimal("18085"), low=Decimal("18025"), c=Decimal("18075")
        )
    )
    # 6: hold above TP1
    bars.append(
        _candle(
            m=30, o=Decimal("18075"), h=Decimal("18095"), low=Decimal("18070"), c=Decimal("18090")
        )
    )
    # 7: spike to TP2 18100 (DOL)
    bars.append(
        _candle(
            m=35, o=Decimal("18090"), h=Decimal("18105"), low=Decimal("18088"), c=Decimal("18102")
        )
    )
    return _pad_with_flat(bars, target_count=TOTAL_BARS, mid=Decimal("18102"), start_minute=40)


# ---------------------------------------------------------------------------
# Bearish scenario — mirror image
# ---------------------------------------------------------------------------


def _bearish_snapshot() -> AtomSnapshot:
    """Bear-bias layout — mirror of bullish:
    Breaker [17995, 18005] ∩ FVG [17990, 18000]
        → Unicorn overlap [17995, 18000] → entry=17997.5, sl=18001
    OTE leg 18100→17980 → sweet_spot=18064.6 (price never reaches → EXPIRED)
    OB bearish [18055, 18075] for OTE confluence
    SSL pool 17920 below entry → Unicorn TP1
    Bias DOL 17880 (override) → Unicorn TP2 (DOL < entry, protective)
    """
    return fx.snapshot(
        breakers=[
            fx.breaker(
                direction=FVGDirection.BEARISH,
                top=Decimal("18005"),
                bottom=Decimal("17995"),
            ),
        ],
        fvgs=[
            fx.fvg(
                direction=FVGDirection.BEARISH,
                top=Decimal("18000"),
                bottom=Decimal("17990"),
            ),
        ],
        obs=[
            fx.order_block(
                direction=FVGDirection.BEARISH,
                high=Decimal("18075"),
                low=Decimal("18055"),
            ),
        ],
        otes=[
            fx.ote_zone(
                direction=FVGDirection.BEARISH,
                leg_start_price=Decimal("18100"),
                leg_end_price=Decimal("17980"),
            ),
        ],
        pools=[
            fx.liquidity_pool(
                pool_type=LiquidityPoolType.SSL,
                price=Decimal("17920"),
            ),
        ],
    )


def _bearish_candles() -> list[Candle]:
    """Mirror choreography:
    0-2: hover below Unicorn entry 17997.5
    3:   tap entry (high spike) → FILLED
    4:   pause
    5:   slam to TP1 17920 → 50% partial
    6:   hold below TP1
    7:   slam to TP2 17880 → CLOSED
    8+:  filler at 17878 (OTE EXPIRED at bar 15)
    """
    bars: list[Candle] = []
    bars.append(
        _candle(
            m=0, o=Decimal("17985"), h=Decimal("17990"), low=Decimal("17980"), c=Decimal("17988")
        )
    )
    bars.append(
        _candle(
            m=5, o=Decimal("17988"), h=Decimal("17992"), low=Decimal("17985"), c=Decimal("17990")
        )
    )
    bars.append(
        _candle(
            m=10, o=Decimal("17990"), h=Decimal("17995"), low=Decimal("17988"), c=Decimal("17992")
        )
    )
    # 3: tap entry 17997.5 (high=18000)
    bars.append(
        _candle(
            m=15, o=Decimal("17993"), h=Decimal("18000"), low=Decimal("17988"), c=Decimal("17990")
        )
    )
    bars.append(
        _candle(
            m=20, o=Decimal("17990"), h=Decimal("17995"), low=Decimal("17970"), c=Decimal("17975")
        )
    )
    # 5: slam to TP1 17920
    bars.append(
        _candle(
            m=25, o=Decimal("17975"), h=Decimal("17978"), low=Decimal("17915"), c=Decimal("17925")
        )
    )
    bars.append(
        _candle(
            m=30, o=Decimal("17925"), h=Decimal("17930"), low=Decimal("17905"), c=Decimal("17910")
        )
    )
    # 7: slam to TP2 17880
    bars.append(
        _candle(
            m=35, o=Decimal("17910"), h=Decimal("17912"), low=Decimal("17875"), c=Decimal("17885")
        )
    )
    return _pad_with_flat(bars, target_count=TOTAL_BARS, mid=Decimal("17885"), start_minute=40)


# ---------------------------------------------------------------------------
# Tests
# ---------------------------------------------------------------------------


def test_e2e_bullish_pipeline_emits_trades_and_closes() -> None:
    setups, report = _run_pipeline(
        _bullish_snapshot(),
        BiasDirection.BULLISH,
        _bullish_candles(),
    )

    # Both detectors found something
    assert len(setups) >= 2, f"expected ≥2 ARMED setups (Unicorn + OTE), got {len(setups)}"
    assert all(s.state == SetupState.ARMED for s in setups)
    assert all(s.direction == FVGDirection.BULLISH for s in setups)

    # Pipeline ran the full bar stream
    assert report.bar_count == TOTAL_BARS
    assert report.setup_count == len(setups)

    # ≥1 trade closed (Unicorn TP2 path); OTE far below price → EXPIRED
    assert report.closed_count >= 1, "Unicorn setup should fill+close"
    assert report.expired_count >= 1, "OTE setup with entry far from price should expire"

    # Profit sanity — TP2 path → positive P&L
    assert report.total_pnl_points > Decimal(0)
    assert report.win_count >= 1
    assert report.total_pnl_dollars is not None
    assert report.total_pnl_dollars > Decimal(0)

    # Exit reason breakdown surfaces TP2 close
    exit_breakdown = report.exit_reason_breakdown
    assert exit_breakdown.get(TransitionReason.TP2_HIT.value, 0) >= 1


def test_e2e_bearish_pipeline_mirror() -> None:
    setups, report = _run_pipeline(
        _bearish_snapshot(),
        BiasDirection.BEARISH,
        _bearish_candles(),
    )

    assert len(setups) >= 2
    assert all(s.direction == FVGDirection.BEARISH for s in setups)
    assert all(s.state == SetupState.ARMED for s in setups)

    assert report.bar_count == TOTAL_BARS
    assert report.closed_count >= 1
    assert report.expired_count >= 1

    assert report.total_pnl_points > Decimal(0)
    assert report.total_pnl_dollars is not None and report.total_pnl_dollars > Decimal(0)
    assert report.exit_reason_breakdown.get(TransitionReason.TP2_HIT.value, 0) >= 1


def test_e2e_neutral_bias_yields_no_trades() -> None:
    """NEUTRAL bias short-circuits both detectors before any geometry check.
    The pipeline still steps every bar (no crash) but emits an empty report.
    """
    setups, report = _run_pipeline(
        _bullish_snapshot(),  # atoms present, but bias gates them out
        BiasDirection.NEUTRAL,
        _bullish_candles(),
    )

    assert setups == []
    assert report.bar_count == TOTAL_BARS
    assert report.setup_count == 0
    assert report.trades == []
    assert report.closed_count == 0
    assert report.expired_count == 0
    assert report.invalidated_count == 0
    assert report.total_pnl_points == Decimal(0)
    assert report.total_pnl_dollars is None
    assert report.win_rate is None
