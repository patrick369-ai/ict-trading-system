"""FVG Detector — Pine→Python translation (v3, Decision #26 / ADR-005).

**Pine source**: `/mnt/e/ICT Trading Workshop/fvg_pine_indicator_with_ts.pinescript`
(twingall, Mozilla Public License 2.0, modified 2026-04-25 to expose ts label
markers for time-window-precise alignment).

**Translation correspondence** (Pine → Python):

| Pine line | Pine code | Python equivalent | Comment |
|---|---|---|---|
| 44 | `low[3] > high[1]` | `left.low > right.high` | bearish FVG (Down FVG) |
| 49 | `high[3] < low[1]` | `left.high < right.low` | bullish FVG (Up FVG) |
| 42-43 | `dnCE / upCE` mid | `(top + bottom) / 2` (FVG.ce property) | 50% Consequent Encroachment |
| 66-69 | `extendAndRemoveBx` mitigation loop | `_advance_state` + `_full_fill` | wick crosses opposite edge |
| 67 | `useBodies` toggle for body-mitigation | `_body_closes_through` (always-on for INVERTED) | v3 keeps INVERTED state for body-close-through (richer than Pine's binary mitigation) |

**Pine canonical → project enhancements** (preserved from v2,Decision #21/#22/#23
锁定原则;Decision #26 schema保留):

1. **Session-break exclusion** (`_crosses_session_break`):Pine 不区分 NWOG/NDOG
   vs intraday FVG;ICT canonical 区分(conflicts.md #032 lock)。跨 session-break
   的几何缺口归 Phase 5 NWOG/NDOG detector 识别,FVG detector 排除。
2. **Min-size guard** (`min_size_ticks=1`):防 sub-tick 浮点 noise(Pine 隐式靠 TF
   分辨率,Python 端显式)。
3. **State machine 4 states** (ACTIVE / TESTED / MITIGATED / INVERTED):Pine 仅
   active/mitigated 二态,我们扩为四态(v2 schema 资产保留;TESTED = wick 进入,
   MITIGATED = wick 触反向边,INVERTED = body close 反向穿过 → IFVG spawn)。
4. **Quality flags** (strength / has_displacement / htf_aligned / in_killzone):
   Decision #21 / #25 锁定 — emit 时 detector 内填,downstream phase 回填
   None 字段;不作 emit gate。

**与既有 v2 等价性**:v2 from-scratch 实现的 formation 几何与 Pine line 44/49 完全等价
(只是当时未显式标 Pine 源);Pine alignment 92.75%(twingall benchmark,2026-04-25
commit `d2e10cc`)。v3 显式锚 Pine 源 + 保留 v2 schema/state-machine/quality flags
全部不变 → 测试套(30 case) 应继续 100% pass。

Not in this module:
    - NWOG / NDOG / settlement-gap detection (Phase 5 — distinct PDAs)
    - event emission (Phase 5 SOP wraps)
    - Killzone / HTF bias filtering (Phase 5/7)
    - realtime streaming (Phase 5 wires `Aggregator.update_realtime` in)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle, Timeframe
from .base import PDAInputError
from .models import FVG, FVGDirection, FVGState, FVGStrength

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Detector config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class FVGConfig:
    """FVG detector knobs. Defaults pulled from fair_value_gap.yaml parameters."""

    min_size_ticks: int = 1  # geometry guard against zero-tick / sub-tick noise
    atr_period: int = 14  # displacement quality flag window
    displacement_multiplier: Decimal = Decimal("1.5")  # conflicts #022 locked


# ---------------------------------------------------------------------------
# Public detector
# ---------------------------------------------------------------------------


class FVGDetector:
    """Scans a closed-bar series and returns every geometric FVG + quality flags."""

    def __init__(self, tick_size: Decimal, config: FVGConfig | None = None) -> None:
        if tick_size <= 0:
            raise PDAInputError(f"tick_size must be positive, got {tick_size}")
        self._tick_size = tick_size
        self._config = config or FVGConfig()

    # ---- formation + state ----

    def scan_closed_bars(self, bars: list[Candle]) -> list[FVG]:
        """Per design doc v3 §3.1-3.2."""
        if not bars:
            return []
        _assert_single_series(bars)

        # ATR-14 incrementally (§3.3 has_displacement modifier).
        atrs = _compute_atr(bars, self._config.atr_period)

        # Pass 1: detect FVGs at each i (0 < i < len-1).
        raw_fvgs: list[FVG] = []
        for i in range(1, len(bars) - 1):
            fvg = self._try_form(bars, i, atrs[i])
            if fvg is not None:
                raw_fvgs.append(fvg)

        if not raw_fvgs:
            return []

        # Pass 2: advance state by walking subsequent bars over each FVG.
        # This is O(F * B_remaining) but both are small in practice.
        for fvg_idx, fvg in enumerate(raw_fvgs):
            mid_i = _bar_index_by_ts(bars, fvg.mid_ts)
            current = fvg
            for j in range(mid_i + 2, len(bars)):
                bar = bars[j]
                current = self._advance_state(current, bar)
                if current.state in {FVGState.INVERTED}:
                    break  # IFVG spawn handled by IFVGDetector — terminal here
            raw_fvgs[fvg_idx] = current

        return raw_fvgs

    # ---- formation helper ----

    def _try_form(self, bars: list[Candle], i: int, atr_i: Decimal | None) -> FVG | None:
        # Pine indexing convention(Pine line 44/49):current bar K[i+1],lookback
        # [3]=K_LEFT / [2]=K_MID / [1]=K_RIGHT. Python iterates by mid index `i`,
        # left=bars[i-1] / right=bars[i+1]. Geometric judgments are equivalent.
        left, mid, right = bars[i - 1], bars[i], bars[i + 1]

        # Project enhancement (NOT in Pine twingall):session-break exclusion.
        # Pine 不区分 NWOG/NDOG vs intraday FVG;但 ICT canonical 区分
        # (conflicts.md #032 lock):跨 session-break 的几何缺口由 Phase 5
        # NWOG/NDOG detector 识别,不是 FVG。本 detector 排除路由,不丢失。
        if _crosses_session_break(left, right, mid.timeframe):
            return None

        # === Pine line 49 (Up FVG / Bullish): high[3] < low[1] ===
        if left.high < right.low:
            direction = FVGDirection.BULLISH
            top, bottom = right.low, left.high
        # === Pine line 44 (Down FVG / Bearish): low[3] > high[1] ===
        elif left.low > right.high:
            direction = FVGDirection.BEARISH
            top, bottom = left.low, right.high
        else:
            return None

        # Min-size geometry guard (§3.1 #1) — keeps zero-tick / sub-tick noise out.
        if (top - bottom) < self._config.min_size_ticks * self._tick_size:
            return None

        # Body shape is intentionally NOT a rejection condition.
        # Per Patrick 2026-04-25 directive: FVG is a pure geometric pattern.
        # Doji-mid bars still emit; they surface as `has_displacement=False`
        # and `strength=weak` so downstream consumers can grade them.

        return FVG(
            symbol=mid.symbol,
            timeframe=mid.timeframe,
            direction=direction,
            left_ts=left.ts_utc,
            mid_ts=mid.ts_utc,
            right_ts=right.ts_utc,
            top=top,
            bottom=bottom,
            state=FVGState.ACTIVE,
            state_history=[(FVGState.ACTIVE, right.ts_utc)],
            strength=_classify_strength(left, mid, right),
            has_displacement=_displacement_flag(mid, atr_i, self._config.displacement_multiplier),
            htf_aligned=None,  # Phase 7 backfills
            in_killzone=None,  # Phase 5 backfills
        )

    # ---- state advance helper ----

    def _advance_state(self, fvg: FVG, bar: Candle) -> FVG:
        """Apply one closed bar to the FVG; no-op if terminal."""
        if fvg.state in {FVGState.INVERTED}:
            return fvg

        # 1. INVERTED check first (beats MITIGATED in a single bar).
        if _body_closes_through(bar, fvg):
            return fvg.transition(FVGState.INVERTED, bar.ts_utc)

        # 2. MITIGATED check — full fill touches the opposite edge.
        if _full_fill(bar, fvg):
            if fvg.state == FVGState.ACTIVE:
                return fvg.transition(FVGState.MITIGATED, bar.ts_utc)
            if fvg.state == FVGState.TESTED:
                return fvg.transition(FVGState.MITIGATED, bar.ts_utc)

        # 3. TESTED — touched but not fully filled, not inverted.
        if fvg.state == FVGState.ACTIVE and _touches_gap(bar, fvg):
            return fvg.transition(FVGState.TESTED, bar.ts_utc)

        return fvg


# ---------------------------------------------------------------------------
# Geometry primitives
# ---------------------------------------------------------------------------


def _touches_gap(bar: Candle, fvg: FVG) -> bool:
    """Bar wick enters [bottom, top] but does not cross the opposite edge.

    Project addition (Pine doesn't have TESTED state — Pine binary mitigation
    via line 70 `hiLo * m > price * m` collapses TESTED into mitigation).
    v3 保留 TESTED 作为 v2 schema 资产 (state machine 4 状态)。
    """
    return bar.low <= fvg.top and bar.high >= fvg.bottom


def _full_fill(bar: Candle, fvg: FVG) -> bool:
    """Wick touches the opposite edge (bullish: low ≤ bottom / bearish: high ≥ top).

    Pine line 70 等价(`hiLo * m > price * m` 当 CEcond=false 即 full-fill mode):
    - bullish: hiLo=high (or max(open,close) if useBodies),m=-1,price=bx.bottom
      → `high * -1 > bottom * -1` 即 `high < bottom`?这不对。
    - 实际 Pine 逻辑反向:`hiLo*m > price*m` 当 m=+1 (bearish) 时即 `low > top`?也不对。
    - 重读 Pine line 68: `int m = isBull ? 1 : -1`;line 69 `hiLo` 是 high (bullish)
      或 low (bearish)。line 70 `hiLo*m > price*m`:
      - bullish (m=1):`high > price` 即 high 触 box.top (即 FVG 上沿,bullish FVG.top = right.low)
        → 等价 wick 反向触 mitigation
      - bearish (m=-1):`-low > -price` 即 `low < price`(price=bx.bottom,bearish FVG.bottom = right.high)
        → 等价 wick 反向触 mitigation
    - Pine `useBodies=false` 默认用 wick → 我们 v3 同。
    - Pine `CEcond=true` 默认用 CE 而非 box.top/bottom 作 price → v3 不采纳(我们用 full-fill)。
      v2/v3 选择保留 full-fill 而非 CE-mitigation 是 v2 schema 决定(TESTED → MITIGATED 区分)。
    """
    if fvg.direction == FVGDirection.BULLISH:
        return bar.low <= fvg.bottom
    return bar.high >= fvg.top


def _body_closes_through(bar: Candle, fvg: FVG) -> bool:
    """ICT rule (Patrick Q4 2026-04-25): close past the reverse edge → INVERTED.

    Pine doesn't have INVERTED state(Pine 移除即结束,无 IFVG 派生概念)。
    v3 保留作 v2 schema 资产 + IFVG 派生触发器(Decision #23 OB 三部分定义中
    body-close-through 概念跨 PDA 通用)。

    Bullish FVG inverts when bar.close < FVG.bottom(close 实体穿过反向边)。
    Wick alone does NOT trigger(wick excursion is a test, not acceptance)。
    """
    if fvg.direction == FVGDirection.BULLISH:
        return bar.close < fvg.bottom
    return bar.close > fvg.top


# ---------------------------------------------------------------------------
# Quality modifiers
# ---------------------------------------------------------------------------


def _classify_strength(left: Candle, mid: Candle, right: Candle) -> FVGStrength:
    """Per YAML strength_grades (docs_extraction/ict_pd_arrays.md NEW)."""
    mid_body_top = max(mid.open, mid.close)
    mid_body_bottom = min(mid.open, mid.close)
    left_top = left.high
    left_bottom = left.low

    mid_in_left = (mid_body_top <= left_top) and (mid_body_bottom >= left_bottom)
    if mid_in_left:
        return FVGStrength.WEAK

    # Mid broke past left; check if right is inside mid.
    mid_top = mid.high
    mid_bottom = mid.low
    right_in_mid = (right.high <= mid_top) and (right.low >= mid_bottom)
    if right_in_mid:
        return FVGStrength.QUIETLY_STRONG

    return FVGStrength.EXCEPTIONAL


def _displacement_flag(mid: Candle, atr: Decimal | None, multiplier: Decimal) -> bool | None:
    """True when mid bar's range >= multiplier * ATR14. None when ATR unavailable."""
    if atr is None:
        return None
    return (mid.high - mid.low) >= (atr * multiplier)


def _compute_atr(bars: list[Candle], period: int) -> list[Decimal | None]:
    """Simple ATR — True Range rolling mean. Returns per-bar list aligned to input."""
    if len(bars) < period + 1:
        return [None] * len(bars)

    true_ranges: list[Decimal] = []
    prev_close: Decimal | None = None
    for bar in bars:
        if prev_close is None:
            tr = bar.high - bar.low
        else:
            tr = max(
                bar.high - bar.low,
                abs(bar.high - prev_close),
                abs(bar.low - prev_close),
            )
        true_ranges.append(tr)
        prev_close = bar.close

    atrs: list[Decimal | None] = [None] * len(bars)
    for i in range(period - 1, len(bars)):
        window = true_ranges[i - period + 1 : i + 1]
        atrs[i] = sum(window, Decimal(0)) / Decimal(period)
    return atrs


# ---------------------------------------------------------------------------
# Input invariants
# ---------------------------------------------------------------------------


def _assert_single_series(bars: list[Candle]) -> None:
    symbol = bars[0].symbol
    timeframe = bars[0].timeframe
    for i, b in enumerate(bars):
        if b.symbol != symbol:
            raise PDAInputError(f"bars[{i}] symbol={b.symbol!r} != expected {symbol!r}")
        if b.timeframe != timeframe:
            raise PDAInputError(
                f"bars[{i}] timeframe={b.timeframe.value} != expected {timeframe.value}"
            )


def _bar_index_by_ts(bars: list[Candle], ts: object) -> int:
    for idx, b in enumerate(bars):
        if b.ts_utc == ts:
            return idx
    raise PDAInputError(f"ts {ts!r} not found in bars")


# ---------------------------------------------------------------------------
# Session-break (placeholder for Phase 5 Killzone / session engine)
# ---------------------------------------------------------------------------


def _crosses_session_break(left: Candle, right: Candle, tf: Timeframe) -> bool:
    """Detect whether the geometric gap between LEFT and RIGHT bars spans a
    session boundary (weekly / daily settlement break).

    This is NOT a "filter for NWOG / NDOG" — those are independent PDAs with
    their own anchors (NWOG: Fri 16:59 → Sun 18:00; NDOG: 17:00 → 18:00 ET)
    and their own detector (Phase 5 Liquidity engine). What this helper tells
    the FVG detector is: "the geometric space between these two bars wasn't
    left by intra-session displacement, so it isn't an FVG. If it's anything,
    it's a settlement gap — let Phase 5 classify it."

    Heuristic: if the actual time gap between LEFT.close_ts and RIGHT.open_ts
    exceeds 2 * tf.seconds() (normally exactly tf.seconds()), a session break
    occurred. Phase 5 will replace this with session-engine-aware logic that
    knows the exact CME RTH/ETH boundaries.
    """
    expected_gap = tf.seconds()
    actual_gap = int((right.ts_utc - left.ts_utc).total_seconds())
    return actual_gap > 2 * expected_gap


# ---------------------------------------------------------------------------
# Batch backend (M2 Stream B / INN-EXEC-B1b — append-only per spec §4.1)
# ---------------------------------------------------------------------------
#
# Streaming ``scan_closed_bars`` above is unchanged. The ``scan_closed_bars_batch``
# method below is the numpy/pandas path consumed by ``BacktestRunner`` (INN-B1c)
# and the equivalence acceptance suite (INN-B1d). Business rules (Pine line
# 44/49 formation; 4-state machine ACTIVE→TESTED→MITIGATED→INVERTED; ATR-based
# displacement; strength classification) are mirrored from the streaming
# implementation byte-for-byte at the rule level — no rule changes here, see
# ``docs/m2/pda_vectorization_contract.md`` §4.1.

import json as _json  # noqa: E402
from typing import Any as _Any  # noqa: E402

import numpy as _np  # noqa: E402
import pandas as _pd  # type: ignore[import-untyped]  # noqa: E402

from ..numerical import compute_atr as _compute_atr_batch  # noqa: E402

_NS_PER_SECOND = 1_000_000_000


def _fvg_empty_df() -> _pd.DataFrame:
    """Return the empty FVG batch DataFrame with locked column dtypes."""
    df = _pd.DataFrame(
        {
            "symbol": _pd.Series(dtype="string"),
            "timeframe": _pd.Series(dtype="string"),
            "direction": _pd.Series(dtype="string"),
            "left_ts_ns": _pd.Series(dtype="int64"),
            "mid_ts_ns": _pd.Series(dtype="int64"),
            "right_ts_ns": _pd.Series(dtype="int64"),
            "top": _pd.Series(dtype="float64"),
            "bottom": _pd.Series(dtype="float64"),
            "state": _pd.Series(dtype="string"),
            "state_history_json": _pd.Series(dtype="string"),
            "strength": _pd.Series(dtype="string"),
            "has_displacement": _pd.array([], dtype="boolean"),
            "htf_aligned": _pd.array([], dtype="boolean"),
            "in_killzone": _pd.array([], dtype="boolean"),
        }
    )
    return df


def _classify_strength_batch(
    left_high: float,
    left_low: float,
    mid_open: float,
    mid_close: float,
    mid_high: float,
    mid_low: float,
    right_high: float,
    right_low: float,
) -> str:
    """Vectorized-friendly mirror of streaming ``_classify_strength``."""
    mid_body_top = max(mid_open, mid_close)
    mid_body_bottom = min(mid_open, mid_close)
    mid_in_left = mid_body_top <= left_high and mid_body_bottom >= left_low
    if mid_in_left:
        return "weak"
    right_in_mid = right_high <= mid_high and right_low >= mid_low
    if right_in_mid:
        return "quietly_strong"
    return "exceptional"


def _fvg_scan_closed_bars_batch(
    detector: FVGDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Implementation body (split out so the bound method stays small)."""
    from decimal import Decimal as _Decimal  # local to keep module top tidy

    cfg = detector._config
    min_size_ticks: int = int(config_overrides.get("min_size_ticks", cfg.min_size_ticks))
    atr_period: int = int(config_overrides.get("atr_period", cfg.atr_period))
    multiplier_dec: _Decimal = config_overrides.get(
        "displacement_multiplier", cfg.displacement_multiplier
    )
    multiplier = float(multiplier_dec)
    tick_size_override = arrays.get("tick_size")
    if tick_size_override is None:
        tick_size_f = float(detector._tick_size)
    else:
        tick_size_f = float(tick_size_override)
    if tick_size_f <= 0:
        raise PDAInputError(f"tick_size must be positive, got {tick_size_f!r}")

    high_a = _np.asarray(arrays["high"], dtype=_np.float64)
    low_a = _np.asarray(arrays["low"], dtype=_np.float64)
    open_a = _np.asarray(arrays["open"], dtype=_np.float64)
    close_a = _np.asarray(arrays["close"], dtype=_np.float64)
    ts_ns_a = _np.asarray(arrays["ts_utc_ns"], dtype=_np.int64)
    symbol = str(arrays["symbol"])
    timeframe_s = str(arrays["timeframe"])
    n = int(high_a.shape[0])
    if n < 3:
        return _fvg_empty_df()

    tf_seconds = Timeframe(timeframe_s).seconds()
    session_break_threshold_ns = 2 * tf_seconds * _NS_PER_SECOND

    atr = _compute_atr_batch(high_a, low_a, close_a, atr_period)

    min_size_f = float(min_size_ticks) * tick_size_f

    rows: list[dict[str, _Any]] = []
    for i in range(1, n - 1):
        left_high = float(high_a[i - 1])
        left_low = float(low_a[i - 1])
        right_high = float(high_a[i + 1])
        right_low = float(low_a[i + 1])
        mid_open = float(open_a[i])
        mid_close = float(close_a[i])
        mid_high = float(high_a[i])
        mid_low = float(low_a[i])

        actual_gap_ns = int(ts_ns_a[i + 1] - ts_ns_a[i - 1])
        if actual_gap_ns > session_break_threshold_ns:
            continue

        if left_high < right_low:
            direction = "bullish"
            top = right_low
            bottom = left_high
        elif left_low > right_high:
            direction = "bearish"
            top = left_low
            bottom = right_high
        else:
            continue

        if (top - bottom) < min_size_f:
            continue

        strength = _classify_strength_batch(
            left_high,
            left_low,
            mid_open,
            mid_close,
            mid_high,
            mid_low,
            right_high,
            right_low,
        )

        atr_i = float(atr[i])
        if _np.isnan(atr_i):
            has_disp: bool | None = None
        else:
            has_disp = bool((mid_high - mid_low) >= atr_i * multiplier)

        right_ts_ns = int(ts_ns_a[i + 1])
        state = "active"
        history: list[tuple[str, int]] = [(state, right_ts_ns)]
        for j in range(i + 2, n):
            cur_close = float(close_a[j])
            cur_high = float(high_a[j])
            cur_low = float(low_a[j])
            j_ts_ns = int(ts_ns_a[j])

            inverted = cur_close < bottom if direction == "bullish" else cur_close > top
            if inverted:
                state = "inverted"
                history.append((state, j_ts_ns))
                break

            if state in ("active", "tested"):
                full_fill = (
                    cur_low <= bottom if direction == "bullish" else cur_high >= top
                )
                if full_fill:
                    state = "mitigated"
                    history.append((state, j_ts_ns))
                    continue

            if state == "active":
                touches = cur_low <= top and cur_high >= bottom
                if touches:
                    state = "tested"
                    history.append((state, j_ts_ns))

        rows.append(
            {
                "symbol": symbol,
                "timeframe": timeframe_s,
                "direction": direction,
                "left_ts_ns": int(ts_ns_a[i - 1]),
                "mid_ts_ns": int(ts_ns_a[i]),
                "right_ts_ns": right_ts_ns,
                "top": float(top),
                "bottom": float(bottom),
                "state": state,
                "state_history_json": _json.dumps(history),
                "strength": strength,
                "has_displacement": has_disp,
                "htf_aligned": None,
                "in_killzone": None,
            }
        )

    if not rows:
        return _fvg_empty_df()

    df = _pd.DataFrame(rows)
    df = df.astype(
        {
            "symbol": "string",
            "timeframe": "string",
            "direction": "string",
            "left_ts_ns": "int64",
            "mid_ts_ns": "int64",
            "right_ts_ns": "int64",
            "top": "float64",
            "bottom": "float64",
            "state": "string",
            "state_history_json": "string",
            "strength": "string",
        }
    )
    df["has_displacement"] = _pd.array(
        [r["has_displacement"] for r in rows], dtype="boolean"
    )
    df["htf_aligned"] = _pd.array([None] * len(rows), dtype="boolean")
    df["in_killzone"] = _pd.array([None] * len(rows), dtype="boolean")
    return df


def _fvg_method_scan_closed_bars_batch(
    self: FVGDetector,
    arrays: dict[str, _Any],
    **config_overrides: _Any,
) -> _pd.DataFrame:
    """Batch backend per ``docs/m2/pda_vectorization_contract.md`` §4.1.

    Mirrors streaming ``scan_closed_bars`` semantics in numpy / pandas form:
    Pine line 44/49 formation, 4-state machine
    (ACTIVE→TESTED→MITIGATED→INVERTED with INVERTED priority over MITIGATED),
    session-break exclusion via ``ts_utc_ns`` diff, ATR(period) displacement
    flag, and strength classification.

    Args:
        arrays: numpy dict from ``ict_trader.numerical.candles_to_arrays``.
            Must include a ``tick_size`` scalar; if absent or None, the
            detector's instance ``tick_size`` is used.
        **config_overrides: optional ``FVGConfig`` field overrides
            (``min_size_ticks`` / ``atr_period`` / ``displacement_multiplier``).

    Returns:
        ``pd.DataFrame`` with locked schema per spec §4.1 (columns: symbol,
        timeframe, direction, left_ts_ns, mid_ts_ns, right_ts_ns, top, bottom,
        state, state_history_json, strength, has_displacement, htf_aligned,
        in_killzone).
    """
    return _fvg_scan_closed_bars_batch(self, arrays, **config_overrides)


FVGDetector.scan_closed_bars_batch = _fvg_method_scan_closed_bars_batch  # type: ignore[attr-defined]
