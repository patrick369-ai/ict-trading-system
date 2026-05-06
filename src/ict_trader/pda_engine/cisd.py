"""CISD Detector — Change in State of Delivery, derived from IFVG entities.

Per knowledge/concepts/event/cisd.yaml + atom_minimalism rule:
    CISD is a delivery-shift event;in our v0 derivation it's emitted
    1:1 from each IFVG entity (parent FVG body-closed-through = delivery
    direction switched). Composition over upstream IFVG output.

Atom minimalism (Patrick lock):
    - 1 IFVG → 1 CISD event entity
    - 2-state machine ACTIVE → CONFIRMED only
    - yaml's stop_raid / htf_level_tap / reversal_displacement preconditions
      → quality flags backfilled in Phase 5+ Confluence (NOT atom emit gates)

License: project default (composition over our own IFVG entities).

Direction:
    BULLISH IFVG → BULLISH CISD (delivery shifted from bearish to bullish)
    BEARISH IFVG → BEARISH CISD (delivery shifted from bullish to bearish)

Sensitive price (yaml: "该蜡烛的 opening price 成为敏感价位"):
    For a bullish CISD (parent FVG was bearish, body-closed-through upward):
        sensitive_price = parent IFVG.bottom (= original FVG bottom; price
        body-close-through this level marked the delivery shift)
    For a bearish CISD: sensitive_price = parent IFVG.top
    Phase 5+ Confluence uses sensitive_price as the OB open-entry anchor.

Not in this module:
    - had_stop_raid_before (Phase 5+ via LiquiditySweep timeline backfill)
    - at_htf_pda (Phase 5+ Confluence)
    - had_reversal_displacement (Phase 4 Displacement detector)
    - HTF / killzone flags (Phase 5/7)
    - IFVG-less CISD detection (yaml mentions OB-derived CISD; deferred)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass

from .base import PDAInputError
from .models import (
    CISD,
    IFVG,
    CISDState,
    FVGDirection,
)

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class CISDConfig:
    """Detector parameters (none configurable in v0 — pure derivation).

    Future v1 may add ``require_displacement_within_bars`` for stricter ICT
    canonical mode; v0 leaves displacement check to Phase 4 backfill.
    """


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class CISDDetector:
    """Emit CISD events from IFVG entities.

    Pipeline:
        1. For each IFVG → emit 1 CISD with mirrored direction
        2. sensitive_price = bottom (bullish CISD) or top (bearish CISD)
        3. trigger_bar_ts = IFVG.formed_ts (the body-close-through bar)
        4. State stays ACTIVE (Phase 5+ Confluence advances to CONFIRMED
           after quality flag chain backfill)
    """

    def __init__(self, config: CISDConfig | None = None) -> None:
        self._config = config or CISDConfig()

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(self, ifvgs: list[IFVG]) -> list[CISD]:
        """Compose CISD events from IFVG list.

        Args:
            ifvgs: IFVG entities (typically from IFVGDetector or upstream
                FVG.INVERTED transitions).

        Returns:
            list[CISD] sorted by trigger_bar_ts ASC for deterministic ordering.
        """
        if not ifvgs:
            return []

        _assert_single_series(ifvgs)

        cisds: list[CISD] = []
        for ifvg in ifvgs:
            sensitive_price = ifvg.bottom if ifvg.direction == FVGDirection.BULLISH else ifvg.top
            cisd = CISD(
                parent_ifvg_id=ifvg.id,
                symbol=ifvg.symbol,
                timeframe=ifvg.timeframe,
                direction=ifvg.direction,
                trigger_bar_ts=ifvg.formed_ts,
                sensitive_price=sensitive_price,
                state=CISDState.ACTIVE,
                state_history=[(CISDState.ACTIVE, ifvg.formed_ts)],
            )
            cisds.append(cisd)

        cisds.sort(key=lambda c: c.trigger_bar_ts)
        return cisds


# ---------------------------------------------------------------------------
# Helpers
# ---------------------------------------------------------------------------


def _assert_single_series(ifvgs: list[IFVG]) -> None:
    """All IFVG entities must share symbol + timeframe."""
    symbol = ifvgs[0].symbol
    timeframe = ifvgs[0].timeframe
    for i, x in enumerate(ifvgs):
        if x.symbol != symbol:
            raise PDAInputError(f"ifvgs[{i}] symbol={x.symbol!r} != expected {symbol!r}")
        if x.timeframe != timeframe:
            raise PDAInputError(
                f"ifvgs[{i}] timeframe={x.timeframe.value} != expected {timeframe.value}"
            )


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.9)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402


def _cisd_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "trigger_bar_ts_ns": _pd.Series(dtype="int64"),
            "sensitive_price": _pd.Series(dtype="float64"),
            "parent_ifvg_formed_ts_ns": _pd.Series(dtype="int64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
        }
    )


def _cisd_method_scan_closed_bars_batch(
    self: CISDDetector,
    ifvgs_batch: _pd.DataFrame,
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.9.

    1:1 IFVG → CISD row transform; sensitive_price = bottom for bullish CISD,
    top for bearish CISD. State stays ``active`` (downstream Confluence
    backfills CONFIRMED).
    """
    _ = self
    _ = config_overrides
    if ifvgs_batch.empty:
        return _cisd_empty_df()

    rows: list[dict[str, _Any]] = []
    for _, ifvg in ifvgs_batch.iterrows():
        direction = str(ifvg["direction"])
        sensitive = float(ifvg["bottom"]) if direction == "bullish" else float(ifvg["top"])
        formed_ts = int(ifvg["formed_ts_ns"])
        rows.append(
            {
                "symbol": str(ifvg["symbol"]),
                "timeframe": str(ifvg["timeframe"]),
                "direction": direction,
                "trigger_bar_ts_ns": formed_ts,
                "sensitive_price": sensitive,
                "parent_ifvg_formed_ts_ns": formed_ts,
                "state": "active",
                "state_history_json": _json.dumps([("active", formed_ts)]),
            }
        )

    df = _pd.DataFrame(rows)
    df = df.sort_values("trigger_bar_ts_ns").reset_index(drop=True)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "trigger_bar_ts_ns": "int64",
            "sensitive_price": "float64",
            "parent_ifvg_formed_ts_ns": "int64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    return df


CISDDetector.scan_closed_bars_batch = _cisd_method_scan_closed_bars_batch  # type: ignore[attr-defined]
