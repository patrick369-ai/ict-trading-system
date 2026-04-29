"""CISD (Change in State of Delivery) unit tests — Sprint 3.2.

Per knowledge/concepts/event/cisd.yaml + atom_minimalism rule:
    - 1 IFVG → 1 CISD event entity (1:1 derivation, no aggregation)
    - 2-state lifecycle ACTIVE → CONFIRMED only
    - yaml's stop_raid / htf_level_tap / reversal_displacement → quality flags
"""

from __future__ import annotations

from datetime import UTC, datetime, timedelta
from decimal import Decimal
from uuid import uuid4

import pytest
from pydantic import ValidationError

from ict_trader.data_pipeline.models import Timeframe
from ict_trader.pda_engine import (
    CISD,
    IFVG,
    CISDConfig,
    CISDDetector,
    CISDState,
    FVGDirection,
    IFVGState,
    IllegalCISDTransitionError,
    PDAInputError,
)

_T0 = datetime(2026, 4, 29, 13, 0, tzinfo=UTC)


def _ifvg(
    *,
    direction: FVGDirection,
    top: str = "105",
    bottom: str = "100",
    formed_minute: int = 0,
    tf: Timeframe = Timeframe.M5,
    symbol: str = "MNQ",
) -> IFVG:
    return IFVG(
        parent_fvg_id=uuid4(),
        symbol=symbol,
        timeframe=tf,
        direction=direction,
        top=Decimal(top),
        bottom=Decimal(bottom),
        formed_ts=_T0 + timedelta(minutes=formed_minute * 5),
        state=IFVGState.FORMED,
        state_history=[(IFVGState.FORMED, _T0 + timedelta(minutes=formed_minute * 5))],
    )


def _det() -> CISDDetector:
    return CISDDetector()


# ---------------------------------------------------------------------------
# Detection (1:1 from IFVG)
# ---------------------------------------------------------------------------


def test_t1_bullish_ifvg_emits_bullish_cisd() -> None:
    """Bullish IFVG → 1 CISD with direction=BULLISH."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, top="105", bottom="100", formed_minute=5)
    cisds = _det().scan_closed_bars([ifvg])
    assert len(cisds) == 1
    c = cisds[0]
    assert c.direction == FVGDirection.BULLISH
    assert c.parent_ifvg_id == ifvg.id


def test_t2_bearish_ifvg_emits_bearish_cisd() -> None:
    """Bearish IFVG → 1 CISD with direction=BEARISH."""
    ifvg = _ifvg(direction=FVGDirection.BEARISH, top="110", bottom="105", formed_minute=5)
    cisds = _det().scan_closed_bars([ifvg])
    assert len(cisds) == 1
    assert cisds[0].direction == FVGDirection.BEARISH


def test_t3_one_to_one_no_aggregation() -> None:
    """Multiple IFVGs → multiple CISDs (1:1 mapping)."""
    ifvgs = [
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=5),
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=15),
        _ifvg(direction=FVGDirection.BEARISH, formed_minute=25),
    ]
    cisds = _det().scan_closed_bars(ifvgs)
    assert len(cisds) == 3
    parent_ids = {c.parent_ifvg_id for c in cisds}
    assert len(parent_ids) == 3


def test_t4_sort_by_trigger_bar_ts() -> None:
    """CISDs sorted by trigger_bar_ts ASC (deterministic ordering)."""
    ifvgs = [
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=20),
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=5),
        _ifvg(direction=FVGDirection.BEARISH, formed_minute=12),
    ]
    cisds = _det().scan_closed_bars(ifvgs)
    timestamps = [c.trigger_bar_ts for c in cisds]
    assert timestamps == sorted(timestamps)


def test_t5_trigger_bar_ts_matches_ifvg_formed_ts() -> None:
    """trigger_bar_ts = parent IFVG.formed_ts (the body-close-through bar)."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, formed_minute=8)
    cisd = _det().scan_closed_bars([ifvg])[0]
    assert cisd.trigger_bar_ts == ifvg.formed_ts


# ---------------------------------------------------------------------------
# Sensitive price geometry
# ---------------------------------------------------------------------------


def test_t6_bullish_sensitive_price_is_bottom() -> None:
    """Bullish CISD: sensitive_price = parent IFVG.bottom (level body-closed-through)."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, top="105", bottom="100", formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    assert c.sensitive_price == Decimal("100")


def test_t7_bearish_sensitive_price_is_top() -> None:
    """Bearish CISD: sensitive_price = parent IFVG.top."""
    ifvg = _ifvg(direction=FVGDirection.BEARISH, top="110", bottom="105", formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    assert c.sensitive_price == Decimal("110")


# ---------------------------------------------------------------------------
# State machine
# ---------------------------------------------------------------------------


def test_t8_initial_state_active() -> None:
    """Newly-emitted CISD starts in ACTIVE state."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    assert c.state == CISDState.ACTIVE
    assert c.confirmed_ts is None


def test_t9_state_history_records_active() -> None:
    """state_history captures ACTIVE entry on emission."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    states = [s for s, _ in c.state_history]
    assert states == [CISDState.ACTIVE]


def test_t10_transition_to_confirmed_sets_ts() -> None:
    """Manual transition ACTIVE → CONFIRMED sets confirmed_ts."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    confirmed_at = _T0 + timedelta(minutes=30)
    c2 = c.transition(CISDState.CONFIRMED, confirmed_at)
    assert c2.state == CISDState.CONFIRMED
    assert c2.confirmed_ts == confirmed_at


# ---------------------------------------------------------------------------
# Pydantic validators
# ---------------------------------------------------------------------------


def test_t11_validator_confirmed_requires_confirmed_ts() -> None:
    """state=CONFIRMED requires confirmed_ts."""
    with pytest.raises(ValidationError, match=r"state=CONFIRMED requires confirmed_ts"):
        CISD(
            parent_ifvg_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            trigger_bar_ts=_T0,
            sensitive_price=Decimal("100"),
            state=CISDState.CONFIRMED,
            # missing confirmed_ts
        )


def test_t12_validator_active_forbids_confirmed_ts() -> None:
    """state=ACTIVE forbids confirmed_ts."""
    with pytest.raises(ValidationError, match=r"state=ACTIVE forbids confirmed_ts"):
        CISD(
            parent_ifvg_id=uuid4(),
            symbol="MNQ",
            timeframe=Timeframe.M5,
            direction=FVGDirection.BULLISH,
            trigger_bar_ts=_T0,
            sensitive_price=Decimal("100"),
            state=CISDState.ACTIVE,
            confirmed_ts=_T0,  # invalid
        )


def test_t13_illegal_transition_confirmed_to_active() -> None:
    c = CISD(
        parent_ifvg_id=uuid4(),
        symbol="MNQ",
        timeframe=Timeframe.M5,
        direction=FVGDirection.BULLISH,
        trigger_bar_ts=_T0,
        sensitive_price=Decimal("100"),
        state=CISDState.CONFIRMED,
        confirmed_ts=_T0 + timedelta(minutes=30),
        state_history=[
            (CISDState.ACTIVE, _T0),
            (CISDState.CONFIRMED, _T0 + timedelta(minutes=30)),
        ],
    )
    with pytest.raises(IllegalCISDTransitionError):
        c.transition(CISDState.ACTIVE, _T0 + timedelta(hours=1))


# ---------------------------------------------------------------------------
# Quality flags
# ---------------------------------------------------------------------------


def test_t14_quality_flags_default_none() -> None:
    """All quality flags default to None (pending Phase 5+/Phase 4 backfill)."""
    ifvg = _ifvg(direction=FVGDirection.BULLISH, formed_minute=5)
    c = _det().scan_closed_bars([ifvg])[0]
    assert c.had_stop_raid_before is None
    assert c.at_htf_pda is None
    assert c.had_reversal_displacement is None
    assert c.htf_aligned is None
    assert c.in_killzone is None


# ---------------------------------------------------------------------------
# Edge cases
# ---------------------------------------------------------------------------


def test_t15_empty_ifvgs_returns_empty() -> None:
    assert _det().scan_closed_bars([]) == []


def test_t16_mixed_symbols_raises() -> None:
    ifvgs = [
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=5, symbol="MNQ"),
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=10, symbol="ES"),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(ifvgs)


def test_t17_mixed_timeframes_raises() -> None:
    ifvgs = [
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=5, tf=Timeframe.M5),
        _ifvg(direction=FVGDirection.BULLISH, formed_minute=10, tf=Timeframe.M1),
    ]
    with pytest.raises(PDAInputError):
        _det().scan_closed_bars(ifvgs)


def test_t18_config_default() -> None:
    """Default config is constructible (no required parameters in v0)."""
    cfg = CISDConfig()
    det = CISDDetector(config=cfg)
    assert det is not None
