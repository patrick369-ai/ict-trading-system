"""TradingPlan builder from structured narrative/profile input."""

from __future__ import annotations

from collections.abc import Iterable
from datetime import date, datetime
from decimal import Decimal

from ..core import SetupModel
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
)
from .models import (
    DailyProfile,
    MarketNarrative,
    MarketRegime,
    RiskBudget,
    SessionPermission,
    TradingPlan,
    TradingPlanBuildResult,
    WeeklyProfile,
)


def build_trading_plan_from_narrative(
    *,
    snapshot: MarketStateSnapshot,
    narrative: MarketNarrative,
    risk_budget: RiskBudget,
    allowed_setups: Iterable[SetupModel],
    current_session: str,
    allowed_sessions: Iterable[str],
    trading_date: date | None = None,
    invalidation_rules: Iterable[str] | None = None,
    created_at: datetime | None = None,
) -> TradingPlanBuildResult:
    """Build or refuse an executable ``TradingPlan`` from verified inputs.

    This boundary consumes only contract-visible ``MarketStateSnapshot`` and
    structured ``MarketNarrative`` fields. It does not inspect detector-private
    models or free-form LLM text.
    """

    setup_list = list(allowed_setups)
    session_list = list(allowed_sessions)
    rejection_reasons: list[str] = []
    warnings = list(narrative.warnings)

    if narrative.snapshot_id != snapshot.id:
        rejection_reasons.append("MarketNarrative.snapshot_id does not match snapshot.id")
    if not setup_list:
        rejection_reasons.append("allowed_setups is empty")
    if not session_list:
        rejection_reasons.append("allowed_sessions is empty")

    _validate_profile_boundary(narrative, rejection_reasons)
    _validate_direction_boundary(narrative, rejection_reasons)
    _validate_session_boundary(
        narrative=narrative,
        current_session=current_session,
        allowed_sessions=session_list,
        rejection_reasons=rejection_reasons,
    )
    _validate_regime_boundary(narrative, rejection_reasons)

    plan_dol = _resolve_draw_on_liquidity(snapshot, narrative, rejection_reasons)
    if rejection_reasons:
        return TradingPlanBuildResult(
            rejection_reasons=rejection_reasons,
            warnings=warnings,
        )

    direction = narrative.directional_bias
    if direction == Direction.NEUTRAL:
        raise AssertionError("neutral narrative should have been rejected")

    plan = TradingPlan(
        symbol=snapshot.symbol,
        trading_date=trading_date or snapshot.as_of.date(),
        narrative_id=narrative.id,
        allowed_directions=[direction],
        allowed_setups=setup_list,
        allowed_sessions=session_list,
        draw_on_liquidity=plan_dol,
        risk_budget=risk_budget,
        invalidation_rules=list(invalidation_rules or narrative.invalidation_notes),
        created_at=created_at or narrative.generated_at,
    )
    return TradingPlanBuildResult(plan=plan, warnings=warnings)


def _validate_profile_boundary(
    narrative: MarketNarrative,
    rejection_reasons: list[str],
) -> None:
    if narrative.weekly_profile is None or narrative.weekly_profile == WeeklyProfile.UNKNOWN:
        rejection_reasons.append("MarketNarrative.weekly_profile is required")
    if narrative.daily_profile is None or narrative.daily_profile == DailyProfile.UNKNOWN:
        rejection_reasons.append("MarketNarrative.daily_profile is required")


def _validate_direction_boundary(
    narrative: MarketNarrative,
    rejection_reasons: list[str],
) -> None:
    if narrative.directional_bias == Direction.NEUTRAL:
        rejection_reasons.append("MarketNarrative.directional_bias is neutral")


def _validate_session_boundary(
    *,
    narrative: MarketNarrative,
    current_session: str,
    allowed_sessions: list[str],
    rejection_reasons: list[str],
) -> None:
    if not current_session.strip():
        rejection_reasons.append("current_session is required")
        return
    if current_session not in allowed_sessions:
        rejection_reasons.append(
            f"current session {current_session} is not allowed by allowed_sessions"
        )

    state = narrative.session_state
    if state is None:
        rejection_reasons.append("MarketNarrative.session_state is required")
        return
    if state.session != current_session:
        rejection_reasons.append("SessionState.session does not match current_session")
    if state.permission != SessionPermission.ALLOWED:
        rejection_reasons.append(f"SessionState.permission is {state.permission.value}")
    rejection_reasons.extend(f"session_no_trade: {reason}" for reason in state.no_trade_reasons)

    if state.direction is None:
        rejection_reasons.append("SessionState.direction is required")
    elif state.direction == Direction.NEUTRAL:
        rejection_reasons.append("SessionState.direction is neutral")
    elif state.direction != narrative.directional_bias:
        rejection_reasons.append("SessionState.direction conflicts with narrative bias")


def _validate_regime_boundary(
    narrative: MarketNarrative,
    rejection_reasons: list[str],
) -> None:
    if narrative.market_regime is None or narrative.market_regime == MarketRegime.UNKNOWN:
        rejection_reasons.append("MarketNarrative.market_regime is required")
    elif narrative.market_regime == MarketRegime.NO_TRADE:
        rejection_reasons.append("MarketNarrative.market_regime is no_trade")


def _resolve_draw_on_liquidity(
    snapshot: MarketStateSnapshot,
    narrative: MarketNarrative,
    rejection_reasons: list[str],
) -> EntityRef | None:
    target = narrative.draw_on_liquidity
    if target is None:
        rejection_reasons.append("MarketNarrative.draw_on_liquidity is required")
        return None

    if isinstance(target, EntityRef):
        event = snapshot.resolve_ref(target)
        if event is None:
            rejection_reasons.append(
                "MarketNarrative.draw_on_liquidity EntityRef cannot be resolved in snapshot"
            )
            return None
        if not _is_executable_dol_event(event, narrative.directional_bias):
            rejection_reasons.append(
                "MarketNarrative.draw_on_liquidity must reference confirmed liquidity/key_level"
            )
            return None
        return target

    event = _resolve_decimal_target(snapshot, target)
    if event is None:
        rejection_reasons.append(
            "MarketNarrative.draw_on_liquidity Decimal cannot be traced to snapshot liquidity/key_level"
        )
        return None
    if not _is_executable_dol_event(event, narrative.directional_bias):
        rejection_reasons.append(
            "MarketNarrative.draw_on_liquidity Decimal source is not executable"
        )
        return None
    return event.ref


def _resolve_decimal_target(
    snapshot: MarketStateSnapshot,
    target: Decimal,
) -> MarketStructureEvent | None:
    matches = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.family in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}
        and _event_has_price(event, target)
    ]
    if not matches:
        return None
    return max(matches, key=lambda event: event.confirmed_at or event.formed_at)


def _event_has_price(event: MarketStructureEvent, target: Decimal) -> bool:
    if event.price_level == target:
        return True
    zone = event.price_zone
    return zone is not None and target in {zone.top, zone.bottom, zone.ce}


def _is_executable_dol_event(event: MarketStructureEvent, direction: Direction) -> bool:
    if event.status != EventStatus.CONFIRMED:
        return False
    if event.family not in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}:
        return False
    return event.direction is None or event.direction == direction


__all__ = ["build_trading_plan_from_narrative"]
