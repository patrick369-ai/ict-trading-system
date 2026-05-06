"""Displacement Detector (Phase 3, ahead of original Phase 4 plan).

Per docs/design/displacement.md v1 + conflicts.md #022 lock + Decision #23:
    - Pure-geometric judgement: ``displacement_bar.close`` crosses
      ``anchor_candle.open`` (no ATR thresholds, no body ratios)
    - (II) anchor-parametrized interface — caller passes anchor_resolver
    - State machine: DETECTED → VALIDATED / FADED
    - Reused by OrderBlockDetector (Phase 3) and Phase 4 MSS / CISD detectors

What this module is **not**:
    - Not a Phase 5 SOP wrapper (events emitted there, not here)
    - Not a quality engine (Killzone / HTF flags filled by Phase 5/7)
    - Not an entry trigger (Phase 6 Entry Models compose this with FVG/OB)


⚠️ Decision #26 / ADR-005 (2026-04-28 战略 pivot):
    本 detector 当前是 from-scratch 实现(canonical reference),Sprint 1.A
    将通过 Pine→Python 翻译 redo(v3)。schema (Pydantic / state machine /
    quality flags / validator / None convention) 保留作 adapter wrap 模板;
    测试套保留作 black-box behavioral specs。
    详见 docs/PINE_TO_PYTHON_METHODOLOGY.md + docs/PINE_INDICATOR_INVENTORY.md。
"""

from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field

from ..data_pipeline.models import Candle, Timeframe
from ._geometry import crosses_candle_open
from .base import PDAInputError
from .models import FVGDirection

# ---------------------------------------------------------------------------
# Types
# ---------------------------------------------------------------------------


class DisplacementState(StrEnum):
    """Per design doc §3.3."""

    DETECTED = "detected"  # close-through-anchor geometric event fired
    VALIDATED = "validated"  # follow-through confirmed
    FADED = "faded"  # price came back across anchor — Judas swing


_DISP_TRANSITIONS: dict[DisplacementState, frozenset[DisplacementState]] = {
    DisplacementState.DETECTED: frozenset({DisplacementState.VALIDATED, DisplacementState.FADED}),
    DisplacementState.VALIDATED: frozenset(),
    DisplacementState.FADED: frozenset(),
}


class IllegalDisplacementTransitionError(ValueError):
    """Tried to advance a Displacement past a terminal state or skip."""


# Resolver: given the bar series and the index of the candidate bar, return
# (anchor_ts, anchor_open). Allowed to return None when no valid anchor
# exists at this index.
AnchorResolver = Callable[[list[Candle], int], "tuple[datetime, Decimal] | None"]


class Displacement(BaseModel):
    """One observed close-through-anchor event with state lineage."""

    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection

    anchor_ts: datetime
    anchor_open: Decimal

    displacement_bar_ts: datetime
    displacement_bar_close: Decimal

    state: DisplacementState = DisplacementState.DETECTED
    state_history: list[tuple[DisplacementState, datetime]] = Field(default_factory=list)

    # Quality flags — Phase 5/7 backfill.
    in_killzone: bool | None = None
    htf_aligned: bool | None = None
    left_fvg: bool | None = None
    bar_size_atr_multiple: Decimal | None = None

    @staticmethod
    def check_transition(old: DisplacementState, new: DisplacementState) -> None:
        if old == new:
            return
        allowed = _DISP_TRANSITIONS[old]
        if new not in allowed:
            raise IllegalDisplacementTransitionError(
                f"illegal Displacement transition {old.value} -> {new.value}; "
                f"allowed from {old.value}: {sorted(s.value for s in allowed)}"
            )

    def transition(self, new: DisplacementState, ts: datetime) -> Displacement:
        self.check_transition(self.state, new)
        if new == self.state:
            return self
        data = self.model_dump()
        data["state"] = new
        data["state_history"] = [*self.state_history, (new, ts)]
        return Displacement(**data)


class DisplacementCandidate(BaseModel):
    """Anchor-agnostic raw event (used by ``scan`` for Confluence / debug)."""

    model_config = ConfigDict(frozen=True)

    bar_ts: datetime
    direction: FVGDirection
    bar_close: Decimal
    prev_bar_open: Decimal


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class DisplacementConfig:
    """Knobs for state-machine validation. Defaults are starting points;
    the OB Pine benchmark on Day 5 will calibrate."""

    validation_lookahead: int = 3
    validation_min_continuation_pct: Decimal = Decimal("0.5")


class DisplacementDetector:
    """Anchor-parametrized detector per design doc §3.2.

    Three public methods:
      * ``find_after`` — primary; OB / MSS / CISD pass an anchor_resolver
      * ``scan`` — anchor-agnostic raw candidate stream (Phase 5 Confluence)
      * ``find_validated`` — historical query (Phase 6 Entry Models)
    """

    def __init__(self, config: DisplacementConfig | None = None) -> None:
        self._config = config or DisplacementConfig()

    # -- primary interface ------------------------------------------------

    def find_after(
        self,
        bars: list[Candle],
        start_ts: datetime,
        anchor_resolver: AnchorResolver,
        direction: FVGDirection,
        max_lookahead: int = 10,
    ) -> Displacement | None:
        """Find first close-through-anchor displacement after ``start_ts``.

        Returns the Displacement at the right state (DETECTED / VALIDATED /
        FADED) per the configured validation lookahead, or None if no
        candidate found within ``max_lookahead`` bars.

        ``anchor_resolver(bars, candidate_idx)`` returns (anchor_ts,
        anchor_open) or None to skip that candidate.
        """
        if not bars:
            return None
        _assert_single_series(bars)

        start_idx = self._first_index_after(bars, start_ts)
        if start_idx is None:
            return None

        end_idx = min(start_idx + max_lookahead, len(bars))
        for i in range(start_idx, end_idx):
            anchor = anchor_resolver(bars, i)
            if anchor is None:
                continue
            anchor_ts, anchor_open = anchor
            bar = bars[i]
            if not crosses_candle_open(bar, anchor_open, direction):
                continue

            disp = Displacement(
                symbol=bar.symbol,
                timeframe=bar.timeframe,
                direction=direction,
                anchor_ts=anchor_ts,
                anchor_open=anchor_open,
                displacement_bar_ts=bar.ts_utc,
                displacement_bar_close=bar.close,
                state=DisplacementState.DETECTED,
                state_history=[(DisplacementState.DETECTED, bar.ts_utc)],
            )
            return self._advance_validation(disp, bars, i)

        return None

    def scan(self, bars: list[Candle]) -> list[DisplacementCandidate]:
        """Anchor-agnostic raw stream — anchor defaults to prev bar's open.

        Phase 5 Confluence subscribes to this for "did anything move today?"
        scoring; not for OB-style precise identification.
        """
        if len(bars) < 2:
            return []
        _assert_single_series(bars)
        out: list[DisplacementCandidate] = []
        for i in range(1, len(bars)):
            prev = bars[i - 1]
            cur = bars[i]
            if cur.close > prev.open:
                out.append(
                    DisplacementCandidate(
                        bar_ts=cur.ts_utc,
                        direction=FVGDirection.BULLISH,
                        bar_close=cur.close,
                        prev_bar_open=prev.open,
                    )
                )
            elif cur.close < prev.open:
                out.append(
                    DisplacementCandidate(
                        bar_ts=cur.ts_utc,
                        direction=FVGDirection.BEARISH,
                        bar_close=cur.close,
                        prev_bar_open=prev.open,
                    )
                )
        return out

    def find_validated(
        self,
        bars: list[Candle],
        window: timedelta,
        end_ts: datetime | None = None,
    ) -> list[Displacement]:
        """Phase 6 Entry Model interface: list VALIDATED displacements
        whose displacement_bar fell inside ``[end_ts - window, end_ts]``
        (default end_ts = last bar).

        Anchor here is the previous bar's open (matches ``scan`` defaults).
        Detectors that need a domain-specific anchor should call
        ``find_after`` themselves.
        """
        if not bars:
            return []
        _assert_single_series(bars)
        cutoff_end = end_ts if end_ts is not None else bars[-1].ts_utc
        cutoff_start = cutoff_end - window

        out: list[Displacement] = []
        for i in range(1, len(bars)):
            cur = bars[i]
            if cur.ts_utc < cutoff_start or cur.ts_utc > cutoff_end:
                continue
            prev = bars[i - 1]
            for direction in (FVGDirection.BULLISH, FVGDirection.BEARISH):
                if not crosses_candle_open(cur, prev.open, direction):
                    continue
                disp = Displacement(
                    symbol=cur.symbol,
                    timeframe=cur.timeframe,
                    direction=direction,
                    anchor_ts=prev.ts_utc,
                    anchor_open=prev.open,
                    displacement_bar_ts=cur.ts_utc,
                    displacement_bar_close=cur.close,
                    state=DisplacementState.DETECTED,
                    state_history=[(DisplacementState.DETECTED, cur.ts_utc)],
                )
                advanced = self._advance_validation(disp, bars, i)
                if advanced.state == DisplacementState.VALIDATED:
                    out.append(advanced)
        return out

    # -- internals --------------------------------------------------------

    def _advance_validation(
        self, disp: Displacement, bars: list[Candle], displacement_idx: int
    ) -> Displacement:
        """Advance DETECTED to VALIDATED or FADED based on lookahead bars.

        Validated when subsequent bars travel ≥ continuation_pct of the
        initial displacement distance in the same direction. Faded when
        a subsequent bar's close crosses the anchor in reverse direction.
        Otherwise stays DETECTED (data window cut short).
        """
        cfg = self._config
        anchor_open = disp.anchor_open
        initial_distance = abs(disp.displacement_bar_close - anchor_open)
        if initial_distance == 0:
            return disp  # zero displacement not possible given strict crosses
        target_distance = initial_distance * (Decimal(1) + cfg.validation_min_continuation_pct)

        end_idx = min(displacement_idx + 1 + cfg.validation_lookahead, len(bars))
        for j in range(displacement_idx + 1, end_idx):
            future = bars[j]

            # FADED: close crossed back past anchor in reverse.
            reversed_dir = (
                FVGDirection.BEARISH
                if disp.direction == FVGDirection.BULLISH
                else FVGDirection.BULLISH
            )
            if crosses_candle_open(future, anchor_open, reversed_dir):
                return disp.transition(DisplacementState.FADED, future.ts_utc)

            # VALIDATED: continued in original direction past target.
            travelled = abs(future.close - anchor_open)
            same_side = (
                future.close > anchor_open
                if disp.direction == FVGDirection.BULLISH
                else future.close < anchor_open
            )
            if same_side and travelled >= target_distance:
                return disp.transition(DisplacementState.VALIDATED, future.ts_utc)

        return disp  # data window exhausted, leave DETECTED

    @staticmethod
    def _first_index_after(bars: list[Candle], start_ts: datetime) -> int | None:
        for idx, b in enumerate(bars):
            if b.ts_utc >= start_ts:
                return idx
        return None


# ---------------------------------------------------------------------------
# Input invariants
# ---------------------------------------------------------------------------


def _assert_single_series(bars: list[Candle]) -> None:
    symbol = bars[0].symbol
    timeframe: Timeframe = bars[0].timeframe
    for i, b in enumerate(bars):
        if b.symbol != symbol:
            raise PDAInputError(f"bars[{i}] symbol={b.symbol!r} != expected {symbol!r}")
        if b.timeframe != timeframe:
            raise PDAInputError(
                f"bars[{i}] timeframe={b.timeframe.value} != expected {timeframe.value}"
            )


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.10)
# ---------------------------------------------------------------------------

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402


def _disp_empty_df() -> _pd.DataFrame:
    return _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "anchor_ts_ns": _pd.Series(dtype="int64"),
            "anchor_open": _pd.Series(dtype="float64"),
            "displacement_bar_ts_ns": _pd.Series(dtype="int64"),
            "displacement_bar_close": _pd.Series(dtype="float64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
        }
    )


def _disp_method_scan_closed_bars_batch(
    self: DisplacementDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.10.

    Default-anchor mode (anchor = previous bar's open) mirroring streaming
    ``find_validated`` / ``scan``. State propagation
    (DETECTED → VALIDATED / FADED) computed via the same
    ``validation_lookahead`` / ``validation_min_continuation_pct`` knobs.
    """
    cfg = self._config
    lookahead = int(config_overrides.get("validation_lookahead", cfg.validation_lookahead))
    min_cont_pct = float(
        config_overrides.get("validation_min_continuation_pct", cfg.validation_min_continuation_pct)
    )

    open_a = _np.asarray(arrays["open"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    n = int(close_a.shape[0])
    if n < 2:
        return _disp_empty_df()
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])

    rows: list[dict[str, _Any]] = []
    for i in range(1, n):
        prev_open = float(open_a[i - 1])
        cur_close = float(close_a[i])

        if cur_close > prev_open:
            direction = "bullish"
        elif cur_close < prev_open:
            direction = "bearish"
        else:
            continue

        anchor_open = prev_open
        initial_distance = abs(cur_close - anchor_open)
        target_distance = initial_distance * (1.0 + min_cont_pct)

        state = "detected"
        history: list[tuple[str, int]] = [(state, int(ts_ns_a[i]))]

        end_idx = min(i + 1 + lookahead, n)
        for j in range(i + 1, end_idx):
            future_close = float(close_a[j])
            # FADED: close crosses back past anchor in reverse direction.
            if direction == "bullish":
                reversed_cross = future_close < anchor_open
            else:
                reversed_cross = future_close > anchor_open
            if reversed_cross:
                state = "faded"
                history.append((state, int(ts_ns_a[j])))
                break
            travelled = abs(future_close - anchor_open)
            same_side = (
                future_close > anchor_open
                if direction == "bullish"
                else future_close < anchor_open
            )
            if same_side and travelled >= target_distance:
                state = "validated"
                history.append((state, int(ts_ns_a[j])))
                break

        rows.append(
            {
                "symbol": symbol,
                "timeframe": timeframe_s,
                "direction": direction,
                "anchor_ts_ns": int(ts_ns_a[i - 1]),
                "anchor_open": anchor_open,
                "displacement_bar_ts_ns": int(ts_ns_a[i]),
                "displacement_bar_close": cur_close,
                "state": state,
                "state_history_json": _json.dumps(history),
            }
        )

    if not rows:
        return _disp_empty_df()

    df = _pd.DataFrame(rows)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "anchor_ts_ns": "int64",
            "anchor_open": "float64",
            "displacement_bar_ts_ns": "int64",
            "displacement_bar_close": "float64",
            "state": "string",
            "state_history_json": "string",
        }
    )
    return df


DisplacementDetector.scan_closed_bars_batch = _disp_method_scan_closed_bars_batch  # type: ignore[attr-defined]
