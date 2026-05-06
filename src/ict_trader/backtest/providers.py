"""Snapshot and plan providers for the M2 backtest harness.

These adapters implement the ``SnapshotProvider`` / ``PlanProvider`` protocols
already consumed by ``M1BarDrivenRunner``. They are the only seam the harness
exposes around the live runner — the runner itself is reused unchanged
(``ict-trader-flow`` never modifies replay/runner internals).
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterable
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from pathlib import Path
from typing import Protocol

from ..data_pipeline.models import Candle, Timeframe
from ..market_state import (
    MarketStateSnapshot,
    SnapshotRefResolutionError,
    build_market_state_snapshot,
)
from ..market_state.hydration import (
    DetectorBackedSnapshotConfig,
    build_detector_backed_snapshot,
)
from ..market_structure.detector_stack import M1DetectorStackConfig
from ..market_structure.models import MarketStructureEvent
from ..planning.builder import build_trading_plan_from_narrative
from ..planning.models import (
    MarketNarrative,
    RiskBudget,
    SessionPermission,
    SessionState,
    TradingPlan,
)
from .config import BacktestConfig

BiasPayloadProvider = Callable[[date, str], MarketNarrative | None]


def _timeframe_delta(timeframe: Timeframe) -> timedelta:
    return timedelta(seconds=timeframe.seconds())


@dataclass(frozen=True)
class BatchSnapshotProvider:
    """``SnapshotProvider`` that builds a snapshot for each closed bar.

    The provider is a thin adapter over the existing public hydration entry
    point (``build_detector_backed_snapshot``). It does not modify or wrap
    detector internals — every event the snapshot exposes is computed via the
    same public detector graph the live path already uses, but invoked once
    per closed bar over the cumulative replay history.

    Backtest callers can override the per-bar event source by passing
    ``precomputed_events_by_close``; this is the seam B1d will use to wire the
    INN-131 ``scan_closed_bars_batch`` graph output (or fixture events) into
    the harness without touching this class.
    """

    detector_config: M1DetectorStackConfig | None = None
    recent_candle_limit: int = 500
    precomputed_events_by_close: dict[datetime, tuple[MarketStructureEvent, ...]] | None = None

    def __call__(
        self,
        candle: Candle,
        closed_candles: tuple[Candle, ...],
    ) -> MarketStateSnapshot | None:
        if self.precomputed_events_by_close is not None:
            close_at = candle.ts_utc + _timeframe_delta(candle.timeframe)
            events = self.precomputed_events_by_close.get(close_at)
            if events is None:
                return None
            try:
                return build_market_state_snapshot(
                    symbol=candle.symbol,
                    as_of=close_at,
                    base_timeframe=candle.timeframe,
                    data_watermark=candle.ts_utc,
                    events=events,
                    recent_candles={
                        candle.timeframe: list(closed_candles)[-self.recent_candle_limit:]
                    },
                )
            except SnapshotRefResolutionError:
                return None

        config = DetectorBackedSnapshotConfig(
            detector_config=self.detector_config,
            recent_candle_limit=self.recent_candle_limit,
        )
        try:
            return build_detector_backed_snapshot(closed_candles, config=config)
        except SnapshotRefResolutionError:
            return None


@dataclass(frozen=True)
class FakeBiasProvider:
    """Deterministic ``BiasPayloadProvider`` returning one fixed narrative.

    The same narrative is returned for every (date, symbol) pair, with
    ``snapshot_id`` and ``generated_at`` re-stamped in
    :class:`BatchPlanProvider` once a snapshot is in hand. Use for pure-geometry
    regression tests where bias isn't the variable under test.
    """

    narrative: MarketNarrative

    def __call__(self, trading_date: date, symbol: str) -> MarketNarrative | None:
        return self.narrative


@dataclass(frozen=True)
class RecordedBiasProvider:
    """``BiasPayloadProvider`` that loads narratives from a JSONL fixture.

    Each line is a ``MarketNarrative.model_dump_json()`` payload. Lookup is
    keyed by ``(trading_date, symbol)`` against the fixture's
    ``generated_at.date()`` and ``snapshot_id`` symbol fields, with a fallback
    to the last narrative seen for that symbol on or before the requested date.
    """

    fixture_path: Path
    narratives_by_symbol_date: dict[tuple[str, date], MarketNarrative] = field(
        default_factory=dict
    )

    @classmethod
    def from_path(cls, fixture_path: Path, symbol: str) -> RecordedBiasProvider:
        if not fixture_path.exists():
            raise FileNotFoundError(f"recorded bias fixture not found: {fixture_path}")
        narratives_by_symbol_date: dict[tuple[str, date], MarketNarrative] = {}
        with fixture_path.open("r", encoding="utf-8") as fh:
            for raw_line in fh:
                line = raw_line.strip()
                if not line:
                    continue
                payload = json.loads(line)
                narrative = MarketNarrative.model_validate(payload)
                narratives_by_symbol_date[(symbol, narrative.generated_at.date())] = narrative
        return cls(
            fixture_path=fixture_path,
            narratives_by_symbol_date=narratives_by_symbol_date,
        )

    def __call__(self, trading_date: date, symbol: str) -> MarketNarrative | None:
        direct = self.narratives_by_symbol_date.get((symbol, trading_date))
        if direct is not None:
            return direct
        same_symbol = sorted(
            (
                key_date
                for (sym, key_date) in self.narratives_by_symbol_date
                if sym == symbol and key_date <= trading_date
            ),
        )
        if not same_symbol:
            return None
        latest_date = same_symbol[-1]
        return self.narratives_by_symbol_date[(symbol, latest_date)]


class _AllowedSessionResolver(Protocol):
    def __call__(self, snapshot_as_of: datetime) -> str: ...


def _default_session_resolver(snapshot_as_of: datetime) -> str:
    """Default session label — the harness does not gate by clock."""

    return "NY"


@dataclass(frozen=True)
class BatchPlanProvider:
    """``PlanProvider`` that derives a ``TradingPlan`` from a bias payload.

    For each snapshot, the provider asks ``bias_payload_provider`` for a
    ``MarketNarrative``, re-stamps it against the snapshot identity, then
    delegates to the existing ``build_trading_plan_from_narrative`` builder.
    No business code is duplicated here — the provider is purely a wiring
    adapter between the harness and the planning layer.
    """

    bias_payload_provider: BiasPayloadProvider
    config: BacktestConfig
    session_resolver: Callable[[datetime], str] = _default_session_resolver
    allowed_sessions: tuple[str, ...] = ("NY",)

    def __call__(self, snapshot: MarketStateSnapshot) -> TradingPlan | None:
        trading_date = snapshot.as_of.date()
        narrative = self.bias_payload_provider(trading_date, snapshot.symbol)
        if narrative is None:
            return None

        rebound_narrative = narrative.model_copy(
            update={
                "snapshot_id": snapshot.id,
                "generated_at": snapshot.as_of,
            }
        )

        risk_budget = RiskBudget(
            max_risk_pct_per_trade=self.config.risk_per_trade_pct,
            max_daily_loss_pct=self.config.max_daily_loss_pct,
            max_open_positions=self.config.max_open_positions,
            allow_new_positions=True,
        )

        result = build_trading_plan_from_narrative(
            snapshot=snapshot,
            narrative=rebound_narrative,
            risk_budget=risk_budget,
            allowed_setups=self.config.setup_models,
            current_session=self.session_resolver(snapshot.as_of),
            allowed_sessions=self.allowed_sessions,
            trading_date=trading_date,
            created_at=snapshot.as_of,
        )
        return result.plan


def make_session_state(
    *,
    session: str,
    permission: SessionPermission = SessionPermission.ALLOWED,
    direction: object | None = None,
    reason: str = "",
) -> SessionState:
    """Convenience builder for session state in fixture-driven harness setups."""

    payload: dict[str, object] = {
        "session": session,
        "permission": permission,
        "reason": reason,
    }
    if direction is not None:
        payload["direction"] = direction
    return SessionState.model_validate(payload)


def precompute_events_by_close(
    bars: Iterable[Candle],
) -> dict[datetime, tuple[MarketStructureEvent, ...]]:
    """Run the public detector graph once per closed bar.

    Returns a mapping ``close_at -> events`` consumable by
    :class:`BatchSnapshotProvider` via ``precomputed_events_by_close``. The
    helper is opt-in: when callers want strict streaming-equivalent semantics,
    they pre-compute once at construction so the runner gets stable per-bar
    snapshots without re-running detectors. Callers willing to swap in INN-131
    batch detector graph output later can substitute their own mapping; the
    snapshot provider does not care how the events were produced.
    """

    bar_list = list(bars)
    out: dict[datetime, tuple[MarketStructureEvent, ...]] = {}
    for index in range(len(bar_list)):
        history = tuple(bar_list[: index + 1])
        last = history[-1]
        if not last.is_closed:
            continue
        try:
            snapshot = build_detector_backed_snapshot(history)
        except SnapshotRefResolutionError:
            continue
        close_at = last.ts_utc + _timeframe_delta(last.timeframe)
        out[close_at] = (
            *snapshot.active_events,
            *snapshot.recent_events,
        )
    return out


__all__ = [
    "BatchPlanProvider",
    "BatchSnapshotProvider",
    "BiasPayloadProvider",
    "FakeBiasProvider",
    "RecordedBiasProvider",
    "make_session_state",
    "precompute_events_by_close",
]
