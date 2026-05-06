"""Deterministic synthetic candle fixtures for streaming/batch equivalence.

Per ``docs/m2/pda_vectorization_contract.md`` §6.2 + §8.4: the equivalence
acceptance suite needs ≥ 3 fixtures (small / medium / large) covering
bullish-dominant, bearish-dominant, and mixed (multi-event) scenarios. These
fixtures are seeded deterministically so CI runs are byte-for-byte stable.

The fixtures are NOT part of the M1 contract surface; they are private to
``tests/acceptance/test_pda_streaming_batch_equivalence.py``.
"""

from __future__ import annotations

import random
from datetime import UTC, datetime, timedelta
from decimal import Decimal

from ict_trader.data_pipeline.models import Candle, Timeframe

_SYMBOL = "MNQ"
_TIMEFRAME = Timeframe.M1
_TICK = Decimal("0.25")
_BASE_PRICE = Decimal("18400.00")
_T0 = datetime(2026, 4, 25, 13, 0, tzinfo=UTC)


def _quantize_to_tick(price: Decimal) -> Decimal:
    ratio = (price / _TICK).quantize(Decimal("1"))
    return (ratio * _TICK).quantize(Decimal("0.00000001"))


def _candle(idx: int, o: Decimal, h: Decimal, low: Decimal, c: Decimal) -> Candle:
    o_q = _quantize_to_tick(o)
    h_q = _quantize_to_tick(h)
    low_q = _quantize_to_tick(low)
    c_q = _quantize_to_tick(c)
    high_q = max(h_q, o_q, c_q)
    bottom_q = min(low_q, o_q, c_q)
    return Candle(
        symbol=_SYMBOL,
        timeframe=_TIMEFRAME,
        ts_utc=_T0 + timedelta(minutes=idx),
        open=o_q,
        high=high_q,
        low=bottom_q,
        close=c_q,
        volume=Decimal("100"),
    )


def _walk(
    *,
    n_bars: int,
    seed: int,
    drift_per_bar: Decimal,
    volatility: Decimal,
    start_price: Decimal | None = None,
    inject_session_break_at: int | None = None,
) -> list[Candle]:
    """Deterministic seeded random walk producing a single-series candle list.

    The walk emits ticked OHLC bars with a configurable drift + volatility.
    Optionally injects a session-break gap (long ts gap) at a given index so
    OpeningGap detection has signal.
    """

    rng = random.Random(seed)
    bars: list[Candle] = []
    price = start_price or _BASE_PRICE
    ts_step = timedelta(minutes=1)
    cur_ts = _T0
    for i in range(n_bars):
        if inject_session_break_at is not None and i == inject_session_break_at:
            cur_ts = cur_ts + timedelta(hours=18)
        else:
            cur_ts = cur_ts + ts_step if i > 0 else cur_ts

        body = Decimal(str(rng.uniform(-1.0, 1.0))) * volatility + drift_per_bar
        wick_up = Decimal(str(rng.uniform(0.0, 1.0))) * volatility
        wick_dn = Decimal(str(rng.uniform(0.0, 1.0))) * volatility

        open_p = price
        close_p = price + body
        high_p = max(open_p, close_p) + wick_up
        low_p = min(open_p, close_p) - wick_dn

        bar = Candle(
            symbol=_SYMBOL,
            timeframe=_TIMEFRAME,
            ts_utc=cur_ts,
            open=_quantize_to_tick(open_p),
            high=_quantize_to_tick(high_p),
            low=_quantize_to_tick(low_p),
            close=_quantize_to_tick(close_p),
            volume=Decimal("100"),
        )
        bars.append(bar)
        price = close_p
    return bars


def small_bullish_fixture() -> list[Candle]:
    """30-bar bullish-dominant series with a hand-crafted FVG + OB anchor.

    Bars 0-9 sit in a tight bullish base; bar 10 jumps into a clear 3-bar
    bullish FVG (left.high < right.low); bars 11-19 trend up (sweep BSL); bars
    20-29 retrace partway into the FVG, exercising state propagation.
    """

    bars: list[Candle] = []
    # Base — slow drift up.
    for i in range(10):
        p = _BASE_PRICE + Decimal("0.50") * Decimal(i)
        bars.append(_candle(i, p, p + Decimal("0.50"), p - Decimal("0.25"), p + Decimal("0.25")))
    # 3-bar bullish FVG (i=10 left, i=11 mid, i=12 right):
    # left.high = 18406, right.low = 18408 → 2-pt FVG (top=18408, bottom=18406).
    bars.append(_candle(10, Decimal("18404.50"), Decimal("18406.00"), Decimal("18404.50"), Decimal("18405.50")))
    bars.append(_candle(11, Decimal("18406.00"), Decimal("18408.50"), Decimal("18406.00"), Decimal("18408.25")))
    bars.append(_candle(12, Decimal("18408.00"), Decimal("18412.00"), Decimal("18408.00"), Decimal("18411.50")))
    # Continued bullish leg (sweep prior swing high 18408 already).
    for i, p in enumerate(
        [Decimal("18412"), Decimal("18414"), Decimal("18416"), Decimal("18418"), Decimal("18420"), Decimal("18419"), Decimal("18421"), Decimal("18420.50")],
        start=13,
    ):
        bars.append(_candle(i, p, p + Decimal("1.0"), p - Decimal("0.50"), p + Decimal("0.50")))
    # Retrace into FVG (touches 18407, then back up).
    for i, p in enumerate(
        [Decimal("18419"), Decimal("18415"), Decimal("18411"), Decimal("18408"), Decimal("18407"), Decimal("18409"), Decimal("18411"), Decimal("18413"), Decimal("18415")],
        start=21,
    ):
        bars.append(_candle(i, p, p + Decimal("0.50"), p - Decimal("0.50"), p + Decimal("0.25")))
    return bars[:30]


def medium_mixed_fixture() -> list[Candle]:
    """100-bar bull-then-bear walk with a session-break gap.

    Phase 1 (0-34): bullish drift, multiple swings -> BSL pools.
    Phase 2 (35): session break (18-hour gap) -> NWOG / NDOG.
    Phase 3 (36-69): bearish leg with sweeps + IFVG candidates.
    Phase 4 (70-99): tight range, no-event coverage.
    """

    phase1 = _walk(
        n_bars=35,
        seed=2026_05_06,
        drift_per_bar=Decimal("0.6"),
        volatility=Decimal("1.2"),
    )
    last_phase1 = phase1[-1].close

    phase2 = _walk(
        n_bars=35,
        seed=2026_05_07,
        drift_per_bar=Decimal("-0.7"),
        volatility=Decimal("1.4"),
        start_price=last_phase1 - Decimal("3.0"),
        inject_session_break_at=0,
    )

    phase3 = _walk(
        n_bars=30,
        seed=2026_05_08,
        drift_per_bar=Decimal("0.0"),
        volatility=Decimal("0.40"),
        start_price=phase2[-1].close,
    )
    bars = [*phase1, *phase2, *phase3]
    # Re-anchor timestamps after the gap to make sure phase2/3 ts_utc are
    # strictly increasing relative to phase1 (phase2[0] already shifted by
    # 18 hours via inject_session_break_at).
    fixed: list[Candle] = []
    cur_ts = _T0
    last_ts = _T0 - timedelta(minutes=1)
    for i, bar in enumerate(bars):
        if i == 0:
            cur_ts = bar.ts_utc
        else:
            # Preserve the 18-hour gap between phase1 and phase2.
            if i == len(phase1):
                cur_ts = last_ts + timedelta(hours=18)
            else:
                cur_ts = last_ts + timedelta(minutes=1)
        fixed.append(
            Candle(
                symbol=_SYMBOL,
                timeframe=_TIMEFRAME,
                ts_utc=cur_ts,
                open=bar.open,
                high=bar.high,
                low=bar.low,
                close=bar.close,
                volume=bar.volume,
            )
        )
        last_ts = cur_ts
    return fixed


def large_oscillating_fixture() -> list[Candle]:
    """250-bar oscillating series - three swing waves, no session breaks.

    Designed to trigger swing-based detectors (LiquidityPool, Sweep, OTE,
    StructureEvent, OB) plus FVG-derivative detectors (IFVG, BPR, CISD).
    """

    bars: list[Candle] = []
    # Three sine-like waves of ~80 bars each.
    rng = random.Random(2026_06_01)
    cur_ts = _T0
    price = _BASE_PRICE
    for i in range(250):
        wave = i // 80
        phase = (i % 80) / 80.0
        # alternate up / down legs.
        sign = 1 if wave % 2 == 0 else -1
        drift = Decimal(str(sign * (0.5 + (1.5 if 0.2 < phase < 0.6 else 0.0))))
        noise = Decimal(str(rng.uniform(-0.6, 0.6)))
        body = drift + noise
        wick_up = Decimal(str(rng.uniform(0.0, 0.8)))
        wick_dn = Decimal(str(rng.uniform(0.0, 0.8)))

        open_p = price
        close_p = price + body
        high_p = max(open_p, close_p) + wick_up
        low_p = min(open_p, close_p) - wick_dn

        bar = Candle(
            symbol=_SYMBOL,
            timeframe=_TIMEFRAME,
            ts_utc=cur_ts,
            open=_quantize_to_tick(open_p),
            high=_quantize_to_tick(high_p),
            low=_quantize_to_tick(low_p),
            close=_quantize_to_tick(close_p),
            volume=Decimal("100"),
        )
        bars.append(bar)
        price = close_p
        cur_ts += timedelta(minutes=1)
    return bars


FIXTURES: dict[str, list[Candle]] = {}


def get_fixture(name: str) -> list[Candle]:
    """Return a cached deterministic fixture by name.

    Names: ``small_bullish``, ``medium_mixed``, ``large_oscillating``.
    """

    if name not in FIXTURES:
        if name == "small_bullish":
            FIXTURES[name] = small_bullish_fixture()
        elif name == "medium_mixed":
            FIXTURES[name] = medium_mixed_fixture()
        elif name == "large_oscillating":
            FIXTURES[name] = large_oscillating_fixture()
        else:
            raise KeyError(f"unknown equivalence fixture: {name!r}")
    return FIXTURES[name]


__all__ = [
    "FIXTURES",
    "get_fixture",
    "large_oscillating_fixture",
    "medium_mixed_fixture",
    "small_bullish_fixture",
]
