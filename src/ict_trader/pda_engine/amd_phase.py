"""AMD Phase Detector — Power of 3 (Accumulation → Manipulation → Distribution).

Per knowledge/concepts/narrative/power_of_3_amd.yaml v1.0 + power_of_3.yaml
(narrative concept;CLASSIC_AMD variant only). Pine source: NONE — Pine
社区无 PO3/AMD 阶段追踪成熟翻译候选,本 detector 走 ICT canonical from-scratch
路径。几何完全在 closed bar 上做 (acc 极值 / wick / close);不依赖 _swings
也不依赖其他 detector,与 Inducement / SMT / DealingRange 平行存在。

Detection algorithm
-------------------
Inputs:
    - ``bars`` : list[Candle], 单 symbol/timeframe, time-ordered, all closed.
    - ``cycle_anchors`` : list[AMDCycleAnchor], 每个 anchor 携带 anchor_idx +
      direction_hint (HTF bias)。

For each anchor (in chronological order):

    1. **Accumulation window**: bars in
       ``[anchor_idx + 1, anchor_idx + accumulation_lookback_bars]`` 必须存在
       且都 closed;若不足则 cycle 跳过 (上游可在下一根 bar 重试)。

    2. **Acc range**: 从 acc 窗 bars 取
            acc_high = max(b.high for b in window)
            acc_low  = min(b.low  for b in window)
       若 acc_high == acc_low (退化区间) → cycle 跳过。

    3. **Emit AMDPhase(state=ACCUMULATION)**: 此时 acc 区间已确立;
       state_history = [(ACCUMULATION, accumulation_end_ts)]。
       direction = anchor.direction_hint (HTF bias)。

    4. **Manipulation hunt**: 在 ``[accumulation_end_idx + 1,
       accumulation_end_idx + manipulation_max_bars]`` 范围内逐根 bar 找
       Judas Swing:

       - direction=BULLISH (real direction up):
            首根 bar.low <= acc_low - min_manipulation_depth
                AND bar.close >= acc_low (close 收回区间内)
            → MANIPULATION 触发。manipulation_extreme_price = bar.low;
              manipulation_depth = acc_low - bar.low (>= min_manipulation_depth)。

       - direction=BEARISH (real direction down):
            首根 bar.high >= acc_high + min_manipulation_depth
                AND bar.close <= acc_high
            → MANIPULATION 触发。manipulation_extreme_price = bar.high;
              manipulation_depth = bar.high - acc_high。

       若整个窗内未发现 Judas → cycle 停留在 ACCUMULATION 终态。

    5. **Distribution hunt**: 在 ``[manipulation_idx + 1, manipulation_idx +
       distribution_max_bars]`` 范围内找首根 bar 满足 body close-through:

       - direction=BULLISH: bar.close > acc_high → DISTRIBUTION。
       - direction=BEARISH: bar.close < acc_low → DISTRIBUTION。

       distribution_trigger_close = bar.close;
       manipulation_to_distribution_bars = distribution_idx - manipulation_idx;
       distribution_within_n_bars = distribution_idx - accumulation_end_idx。

       若整个窗内未发现 close-through → cycle 停留在 MANIPULATION 终态。

Decision #21 separation
-----------------------
identification (hard rule, 参与 emit / state 转换):
    - acc 区间不退化 (acc_high > acc_low)
    - manipulation hard rule = wick 越界 + close 收回 + 深度 >= min_manipulation_depth
    - distribution hard rule = close 越过 OPPOSITE bound

quality flags (post-emit / scoring layer, 不参与 emit 判定):
    - accumulation_range_size  (detector inline 填充)
    - manipulation_depth       (detector inline,MANIPULATION+ 后填充)
    - manipulation_to_distribution_bars (detector inline,DISTRIBUTION 后填充)
    - distribution_within_n_bars        (detector inline,DISTRIBUTION 后填充)
    - htf_aligned / in_killzone (Phase 5/7 backfill)

Not in this module
------------------
    - 日内 Morning-Lunch-PM (MLP) 版本 (Phase 7 LLM narrative engine 直接消费
      power_of_3.yaml 处理,不在 detector 层)
    - HTF bias 自动判定 (cycle anchor 的 direction_hint 由上游 time/bias engine
      提供;本 detector 只消费,per power_of_3.yaml 操作顺序步骤 1)
    - Killzone / ATR 等 quality flags backfill (Phase 5/7)
    - ConfluenceEngine / SetupStateMachine 集成 (Phase 5/6 后续单独)
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from decimal import Decimal

from ..data_pipeline.models import Candle
from .base import PDAInputError
from .models import AMDPhase, AMDPhaseState, FVGDirection

logger = logging.getLogger(__name__)


# ---------------------------------------------------------------------------
# Anchor + Config
# ---------------------------------------------------------------------------


@dataclass(frozen=True)
class AMDCycleAnchor:
    """Cycle anchor input for the AMD detector.

    ``anchor_idx`` selects the bar the cycle starts from (e.g. Midnight Open
    bar / Weekly Open bar / 4H candle open bar — the upstream time engine
    decides the semantics). ``direction_hint`` is the HTF bias that locks the
    cycle's real-distribution direction; per power_of_3.yaml operation order
    step 1, HTF Bias 必须先于 PO3 context 判定 (步骤 3) 确立,detector 因此
    将 direction 作为外部输入消费,而不在内部反推。
    """

    anchor_idx: int
    direction_hint: FVGDirection


@dataclass(frozen=True)
class AMDPhaseConfig:
    """Detector parameters.

    - accumulation_lookback_bars (default 20): acc 区间识别窗 (anchor+1 ..
      anchor+lookback 根 bars 的 high/low 取极值)。引用自
      power_of_3.yaml parameters.accumulation_lookback_bars。

    - manipulation_max_bars (default 12): acc 窗结束之后允许 Judas Swing
      出现的最大 bar 间距;超过则 cycle 不进入 MANIPULATION。

    - distribution_max_bars (default 24): manipulation 之后允许 Distribution
      触发的最大 bar 间距;超过则 cycle 停留在 MANIPULATION 终态。

    - min_manipulation_depth (default 0): manipulation 极值距 acc bound 的
      最小深度。0 = 任意 wick 越界即认;调高可过滤擦边 marginal Judas。
    """

    accumulation_lookback_bars: int = 20
    manipulation_max_bars: int = 12
    distribution_max_bars: int = 24
    min_manipulation_depth: Decimal = Decimal("0")


# ---------------------------------------------------------------------------
# Detector
# ---------------------------------------------------------------------------


class AMDPhaseDetector:
    """Power of 3 (AMD) phase tracking detector.

    Pipeline (per cycle anchor):
        1. validate acc window has enough closed bars
        2. compute acc_high / acc_low across the window
        3. emit AMDPhase(state=ACCUMULATION)
        4. walk forward up to ``manipulation_max_bars`` for a Judas wick
           that closes back inside the range — transition to MANIPULATION
        5. from manipulation, walk forward up to ``distribution_max_bars``
           for a body close past the OPPOSITE bound — transition to
           DISTRIBUTION
    """

    def __init__(self, config: AMDPhaseConfig | None = None) -> None:
        self._config = config or AMDPhaseConfig()
        if self._config.accumulation_lookback_bars < 1:
            raise ValueError(
                f"accumulation_lookback_bars "
                f"({self._config.accumulation_lookback_bars}) must be >= 1"
            )
        if self._config.manipulation_max_bars < 1:
            raise ValueError(
                f"manipulation_max_bars ({self._config.manipulation_max_bars}) "
                f"must be >= 1"
            )
        if self._config.distribution_max_bars < 1:
            raise ValueError(
                f"distribution_max_bars ({self._config.distribution_max_bars}) "
                f"must be >= 1"
            )
        if self._config.min_manipulation_depth < Decimal("0"):
            raise ValueError(
                f"min_manipulation_depth "
                f"({self._config.min_manipulation_depth}) must be >= 0"
            )

    # ---- public ---------------------------------------------------------

    def scan_closed_bars(
        self,
        bars: list[Candle],
        cycle_anchors: list[AMDCycleAnchor],
    ) -> list[AMDPhase]:
        """Compose AMDPhase entities from bars + cycle anchors.

        Args:
            bars: closed bars (single symbol/timeframe).
            cycle_anchors: anchors to evaluate. Order is normalised to
                ``anchor_idx`` ascending; out-of-range anchors are skipped.

        Returns:
            list of AMDPhase ordered by ``cycle_anchor_idx`` ASC. Anchors
            whose accumulation window cannot be filled (not enough closed
            bars after the anchor) are skipped silently.
        """
        if not bars or not cycle_anchors:
            return []
        _assert_single_series(bars)

        anchors_sorted = sorted(cycle_anchors, key=lambda a: a.anchor_idx)
        seen_anchors: set[int] = set()

        phases: list[AMDPhase] = []
        for anchor in anchors_sorted:
            if anchor.anchor_idx in seen_anchors:
                continue
            seen_anchors.add(anchor.anchor_idx)

            phase = self._evaluate_cycle(anchor=anchor, bars=bars)
            if phase is not None:
                phases.append(phase)

        phases.sort(key=lambda p: p.cycle_anchor_idx)
        return phases

    # ---- internals ------------------------------------------------------

    def _evaluate_cycle(
        self,
        *,
        anchor: AMDCycleAnchor,
        bars: list[Candle],
    ) -> AMDPhase | None:
        cfg = self._config

        if anchor.anchor_idx < 0 or anchor.anchor_idx >= len(bars):
            return None
        acc_start_idx = anchor.anchor_idx + 1
        acc_end_idx = anchor.anchor_idx + cfg.accumulation_lookback_bars
        if acc_end_idx >= len(bars):
            return None  # not enough closed bars after the anchor yet

        # Build the accumulation range over [acc_start_idx, acc_end_idx].
        acc_window = bars[acc_start_idx : acc_end_idx + 1]
        acc_high_bar_idx = acc_start_idx
        acc_low_bar_idx = acc_start_idx
        acc_high = acc_window[0].high
        acc_low = acc_window[0].low
        for offset, bar in enumerate(acc_window):
            real_idx = acc_start_idx + offset
            if bar.high > acc_high:
                acc_high = bar.high
                acc_high_bar_idx = real_idx
            if bar.low < acc_low:
                acc_low = bar.low
                acc_low_bar_idx = real_idx

        if acc_high <= acc_low:
            return None  # degenerate range — should not happen with real bars

        anchor_bar = bars[anchor.anchor_idx]
        accumulation_end_bar = bars[acc_end_idx]
        accumulation_range_size = acc_high - acc_low

        phase = AMDPhase(
            symbol=anchor_bar.symbol,
            timeframe=anchor_bar.timeframe,
            direction=anchor.direction_hint,
            cycle_anchor_idx=anchor.anchor_idx,
            cycle_anchor_ts=anchor_bar.ts_utc,
            acc_high=acc_high,
            acc_high_idx=acc_high_bar_idx,
            acc_high_ts=bars[acc_high_bar_idx].ts_utc,
            acc_low=acc_low,
            acc_low_idx=acc_low_bar_idx,
            acc_low_ts=bars[acc_low_bar_idx].ts_utc,
            accumulation_end_idx=acc_end_idx,
            accumulation_end_ts=accumulation_end_bar.ts_utc,
            state=AMDPhaseState.ACCUMULATION,
            state_history=[(AMDPhaseState.ACCUMULATION, accumulation_end_bar.ts_utc)],
            accumulation_range_size=accumulation_range_size,
        )

        phase = self._advance_to_manipulation(phase=phase, bars=bars)
        if phase.state == AMDPhaseState.MANIPULATION:
            phase = self._advance_to_distribution(phase=phase, bars=bars)
        return phase

    def _advance_to_manipulation(
        self,
        *,
        phase: AMDPhase,
        bars: list[Candle],
    ) -> AMDPhase:
        cfg = self._config
        start = phase.accumulation_end_idx + 1
        stop = min(
            phase.accumulation_end_idx + cfg.manipulation_max_bars,
            len(bars) - 1,
        )
        if start > stop:
            return phase

        for j in range(start, stop + 1):
            bar = bars[j]
            if phase.direction == FVGDirection.BULLISH:
                # Judas wicks acc_low; close must recover into the range.
                if (
                    bar.low <= phase.acc_low - cfg.min_manipulation_depth
                    and bar.close >= phase.acc_low
                ):
                    extreme = bar.low
                    depth = phase.acc_low - extreme
                    return phase.transition(
                        AMDPhaseState.MANIPULATION,
                        bar.ts_utc,
                        manipulation_idx=j,
                        manipulation_ts=bar.ts_utc,
                        manipulation_extreme_price=extreme,
                        manipulation_close=bar.close,
                        manipulation_depth=depth,
                    )
            else:  # BEARISH
                if (
                    bar.high >= phase.acc_high + cfg.min_manipulation_depth
                    and bar.close <= phase.acc_high
                ):
                    extreme = bar.high
                    depth = extreme - phase.acc_high
                    return phase.transition(
                        AMDPhaseState.MANIPULATION,
                        bar.ts_utc,
                        manipulation_idx=j,
                        manipulation_ts=bar.ts_utc,
                        manipulation_extreme_price=extreme,
                        manipulation_close=bar.close,
                        manipulation_depth=depth,
                    )
        return phase

    def _advance_to_distribution(
        self,
        *,
        phase: AMDPhase,
        bars: list[Candle],
    ) -> AMDPhase:
        cfg = self._config
        if phase.manipulation_idx is None:
            return phase
        start = phase.manipulation_idx + 1
        stop = min(
            phase.manipulation_idx + cfg.distribution_max_bars,
            len(bars) - 1,
        )
        if start > stop:
            return phase

        for j in range(start, stop + 1):
            bar = bars[j]
            crossed = (
                bar.close > phase.acc_high
                if phase.direction == FVGDirection.BULLISH
                else bar.close < phase.acc_low
            )
            if crossed:
                return phase.transition(
                    AMDPhaseState.DISTRIBUTION,
                    bar.ts_utc,
                    distribution_idx=j,
                    distribution_ts=bar.ts_utc,
                    distribution_trigger_close=bar.close,
                    manipulation_to_distribution_bars=j - phase.manipulation_idx,
                    distribution_within_n_bars=j - phase.accumulation_end_idx,
                )
        return phase


# ---------------------------------------------------------------------------
# Helpers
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
