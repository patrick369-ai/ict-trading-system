"""OpeningGap (NWOG + NDOG) unit tests — Sprint 2.2.

Per knowledge/concepts/gap/{nwog,ndog}.yaml + atom_minimalism rule:
    - NWOG: gap >= 24h between consecutive bars (Fri close → Sun open)
    - NDOG: gap > 30min and < 24h (e.g., 17:00 → 18:00 ET daily)
    - State machine ACTIVE → FILLED only
    - Direction: BULLISH (gap up) / BEARISH (gap down)
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Candle, Timeframe
from ict_trader.pda_engine import (
    FVGDirection,
    IllegalOpeningGapTransitionError,
    OpeningGap,
    OpeningGapDetector,
    OpeningGapState,
    OpeningGapType,
    PDAInputError,
)

_T0 = datetime(2026, 4, 24, 21, 0, tzinfo=UTC)  # arbitrary anchor


def _bar(
    *,
    ts: datetime,
    o: str,
    h: str,
    low: str,
    c: str,
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> Candle:
    return Candle(
        symbol=symbol,
        timeframe=tf,
        ts_utc=ts,
        open=Decimal(o),
        high=Decimal(h),
        low=Decimal(low),
        close=Decimal(c),
        volume=Decimal("10"),
    )


def _det() -> OpeningGapDetector:
    return OpeningGapDetector()


# ---------------------------------------------------------------------------
# Detection — NDOG (1-hour daily gap)
# ---------------------------------------------------------------------------


def test_t1_ndog_one_hour_gap_emits() -> None:
    """17:00 → 18:00 ET (1h gap, < 24h) → NDOG."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),  # prev_close=101
        _bar(ts=_T0 + timedelta(hours=1), o="103", h="105", low="102", c="104"),  # next_open=103
    ]
    gaps = _det().scan_closed_bars(bars)
    assert len(gaps) == 1
    g = gaps[0]
    assert g.gap_type == OpeningGapType.NDOG
    assert g.direction == FVGDirection.BULLISH  # 103 > 101
    assert g.top == Decimal("103")
    assert g.bottom == Decimal("101")


def test_t2_nwog_weekend_gap_emits() -> None:
    """Fri 17:00 → Sun 18:00 ET (~49h, ≥ 24h) → NWOG."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=49), o="98", h="100", low="97", c="99"),
    ]
    gaps = _det().scan_closed_bars(bars)
    assert len(gaps) == 1
    g = gaps[0]
    assert g.gap_type == OpeningGapType.NWOG
    assert g.direction == FVGDirection.BEARISH  # next_open=98 < prev_close=101
    assert g.top == Decimal("101")
    assert g.bottom == Decimal("98")


def test_t3_intra_session_no_gap_emits() -> None:
    """Bars 5 min apart (intra-session) → no gap detected."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(minutes=5), o="103", h="104", low="102", c="103"),
    ]
    assert _det().scan_closed_bars(bars) == []


def test_t4_zero_gap_no_emit() -> None:
    """Session break with prev_close == next_open → no PDA."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="101", h="103", low="100", c="102"),  # equal
    ]
    assert _det().scan_closed_bars(bars) == []


def test_t5_gap_at_24h_threshold_classified_as_nwog() -> None:
    """Gap exactly 24h → NWOG (boundary inclusive)."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=24), o="105", h="106", low="104", c="105"),
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.gap_type == OpeningGapType.NWOG


def test_t6_gap_below_threshold_ndog() -> None:
    """Gap of 23h59m → NDOG (still under 24h)."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=23, minutes=59), o="105", h="106", low="104", c="105"),
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.gap_type == OpeningGapType.NDOG


# ---------------------------------------------------------------------------
# State machine — ACTIVE → FILLED
# ---------------------------------------------------------------------------


def test_t7_active_when_no_fill() -> None:
    """No subsequent bar overlaps gap zone → ACTIVE."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="105", h="106", low="104", c="105"),  # gap [101, 105]
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=5), o="106", h="107", low="105.5", c="106.5"
        ),  # above gap
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=10), o="106.5", h="108", low="106", c="107"
        ),  # above gap
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.state == OpeningGapState.ACTIVE
    assert g.filled_ts is None


def test_t8_filled_on_bar_overlap() -> None:
    """Subsequent bar enters gap zone → FILLED."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),  # close=101
        _bar(
            ts=_T0 + timedelta(hours=1), o="105", h="106", low="104", c="105"
        ),  # open=105 → gap [101, 105]
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=5), o="105", h="106", low="103", c="103.5"
        ),  # low=103 in gap, close=103.5 in gap
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.state == OpeningGapState.FILLED
    assert g.filled_ts == bars[2].ts_utc
    assert g.filled_by_bar_close is True  # close=103.5 inside [101, 105]


def test_t9_filled_body_outside() -> None:
    """Wick into gap, body close outside → FILLED, filled_by_bar_close=False."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="105", h="106", low="104", c="105"),  # gap [101, 105]
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=5), o="105", h="106", low="103", c="105.5"
        ),  # wick=103 in, close=105.5 outside (> top)
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.state == OpeningGapState.FILLED
    assert g.filled_by_bar_close is False


def test_t10_first_overlap_is_terminal() -> None:
    """Once FILLED (terminal), later bars don't change state."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="105", h="106", low="104", c="105"),
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=5), o="105", h="106", low="103", c="103"
        ),  # first fill
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=10), o="103", h="105", low="102", c="104.5"
        ),  # would re-fill
    ]
    g = _det().scan_closed_bars(bars)[0]
    assert g.filled_ts == bars[2].ts_utc  # not bars[3]


def test_t11_state_history_records_transition() -> None:
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="105", h="106", low="104", c="105"),
        _bar(ts=_T0 + timedelta(hours=1, minutes=5), o="105", h="106", low="103", c="103"),
    ]
    g = _det().scan_closed_bars(bars)[0]
    states = [s for s, _ in g.state_history]
    assert states == [OpeningGapState.ACTIVE, OpeningGapState.FILLED]


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t12_validator_rejects_top_le_bottom() -> None:
    with pytest.raises(ValidationError, match=r"top.*must be > bottom"):
        OpeningGap(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            gap_type=OpeningGapType.NDOG,
            direction=FVGDirection.BULLISH,
            prev_close_ts=_T0,
            prev_close_price=Decimal("100"),
            next_open_ts=_T0 + timedelta(hours=1),
            next_open_price=Decimal("100"),
            top=Decimal("100"),
            bottom=Decimal("100"),  # invalid
        )


def test_t13_validator_rejects_inconsistent_direction() -> None:
    """Direction must match gap sign."""
    with pytest.raises(ValidationError, match=r"direction.*inconsistent"):
        OpeningGap(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            gap_type=OpeningGapType.NDOG,
            direction=FVGDirection.BEARISH,  # inconsistent: 105 > 101 should be bullish
            prev_close_ts=_T0,
            prev_close_price=Decimal("101"),
            next_open_ts=_T0 + timedelta(hours=1),
            next_open_price=Decimal("105"),
            top=Decimal("105"),
            bottom=Decimal("101"),
        )


def test_t14_validator_rejects_top_bottom_mismatch() -> None:
    """top/bottom must equal max/min of prev_close, next_open."""
    with pytest.raises(ValidationError, match=r"top/bottom mismatch"):
        OpeningGap(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            gap_type=OpeningGapType.NDOG,
            direction=FVGDirection.BULLISH,
            prev_close_ts=_T0,
            prev_close_price=Decimal("101"),
            next_open_ts=_T0 + timedelta(hours=1),
            next_open_price=Decimal("105"),
            top=Decimal("110"),  # incorrect
            bottom=Decimal("101"),
        )


def test_t15_validator_filled_requires_filled_ts() -> None:
    with pytest.raises(ValidationError, match=r"state=FILLED requires filled_ts"):
        OpeningGap(
            symbol="MNQ",
            timeframe=Timeframe.M5,
            gap_type=OpeningGapType.NDOG,
            direction=FVGDirection.BULLISH,
            prev_close_ts=_T0,
            prev_close_price=Decimal("101"),
            next_open_ts=_T0 + timedelta(hours=1),
            next_open_price=Decimal("105"),
            top=Decimal("105"),
            bottom=Decimal("101"),
            state=OpeningGapState.FILLED,
        )


def test_t16_illegal_transition_filled_to_active() -> None:
    g = OpeningGap(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        gap_type=OpeningGapType.NDOG,
        direction=FVGDirection.BULLISH,
        prev_close_ts=_T0,
        prev_close_price=Decimal("101"),
        next_open_ts=_T0 + timedelta(hours=1),
        next_open_price=Decimal("105"),
        top=Decimal("105"),
        bottom=Decimal("101"),
        state=OpeningGapState.FILLED,
        filled_ts=_T0 + timedelta(hours=2),
        filled_by_bar_close=True,
        state_history=[
            (OpeningGapState.ACTIVE, _T0),
            (OpeningGapState.FILLED, _T0 + timedelta(hours=2)),
        ],
    )
    with pytest.raises(IllegalOpeningGapTransitionError):
        g.transition(OpeningGapState.ACTIVE, _T0 + timedelta(hours=3))


# ---------------------------------------------------------------------------
# Properties
# ---------------------------------------------------------------------------


def test_t17_ce_and_size() -> None:
    g = OpeningGap(
        symbol="MNQ",
        timeframe=Timeframe.M5,
        gap_type=OpeningGapType.NDOG,
        direction=FVGDirection.BULLISH,
        prev_close_ts=_T0,
        prev_close_price=Decimal("100"),
        next_open_ts=_T0 + timedelta(hours=1),
        next_open_price=Decimal("110"),
        top=Decimal("110"),
        bottom=Decimal("100"),
    )
    assert g.ce == Decimal("105")
    assert g.size == Decimal("10")


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_t18_empty_or_single_bar_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []
    assert _det().scan_closed_bars([_bar(ts=_T0, o="100", h="102", low="99", c="101")]) == []


def test_t19_mixed_symbols_raises() -> None:
    bars = [
        _bar(ts=_T0, o="100", h="101", low="99", c="100", symbol="MNQ"),
        _bar(ts=_T0 + timedelta(hours=1), o="100", h="101", low="99", c="99", symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(bars)


def test_t20_multiple_gaps_emit_all() -> None:
    """Multiple session-break gaps over a long bar series → multiple gaps."""
    bars = [
        _bar(ts=_T0, o="100", h="102", low="99", c="101"),
        _bar(ts=_T0 + timedelta(hours=1), o="103", h="104", low="102", c="103"),  # NDOG #1
        _bar(
            ts=_T0 + timedelta(hours=1, minutes=5), o="103", h="105", low="102", c="104"
        ),  # intra-session (< 30min from prev)
        _bar(
            ts=_T0 + timedelta(hours=27), o="108", h="110", low="107", c="109"
        ),  # NWOG (>24h from prev)
    ]
    gaps = _det().scan_closed_bars(bars)
    assert len(gaps) == 2
    assert {g.gap_type for g in gaps} == {OpeningGapType.NDOG, OpeningGapType.NWOG}
