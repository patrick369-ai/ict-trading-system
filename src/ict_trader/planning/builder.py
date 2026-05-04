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
    ProfileNarrativeInput,
    RiskBudget,
    SessionPermission,
    TradingPlan,
    TradingPlanBuildResult,
    WeeklyProfile,
)


def build_trading_plan_from_profile_inputs(
    *,
    snapshot: MarketStateSnapshot,
    profile_input: ProfileNarrativeInput,
    risk_budget: RiskBudget,
    allowed_setups: Iterable[SetupModel],
    current_session: str,
    allowed_sessions: Iterable[str],
    required_setups: Iterable[SetupModel] | None = None,
    trading_date: date | None = None,
    invalidation_rules: Iterable[str] | None = None,
    created_at: datetime | None = None,
) -> TradingPlanBuildResult:
    """Build narrative and plan from explicit deterministic profile inputs.

    This is the local M1 gate for replay fixtures and manual structured input.
    It does not call an LLM and does not infer missing directional conclusions.
    """

    rejection_reasons: list[str] = []
    warnings = list(profile_input.warnings)

    _validate_profile_input_boundary(profile_input, rejection_reasons)
    if rejection_reasons:
        return TradingPlanBuildResult(
            rejection_reasons=rejection_reasons,
            warnings=warnings,
        )

    directional_bias = profile_input.directional_bias
    if directional_bias is None:
        raise AssertionError("missing directional_bias should have been rejected")

    narrative = MarketNarrative(
        snapshot_id=snapshot.id,
        generated_at=profile_input.generated_at or snapshot.as_of,
        directional_bias=directional_bias,
        draw_on_liquidity=profile_input.draw_on_liquidity,
        confidence=profile_input.confidence,
        weekly_profile=profile_input.weekly_profile,
        daily_profile=profile_input.daily_profile,
        session_state=profile_input.session_state,
        market_regime=profile_input.market_regime,
        reasoning=profile_input.reasoning,
        invalidation_notes=list(profile_input.invalidation_notes),
        warnings=warnings,
    )

    plan_result = build_trading_plan_from_narrative(
        snapshot=snapshot,
        narrative=narrative,
        risk_budget=risk_budget,
        allowed_setups=allowed_setups,
        current_session=current_session,
        allowed_sessions=allowed_sessions,
        required_setups=required_setups,
        trading_date=trading_date,
        invalidation_rules=invalidation_rules,
        created_at=created_at,
    )
    return TradingPlanBuildResult(
        narrative=narrative,
        plan=plan_result.plan,
        rejection_reasons=list(plan_result.rejection_reasons),
        warnings=list(plan_result.warnings),
    )


def build_trading_plan_from_narrative(
    *,
    snapshot: MarketStateSnapshot,
    narrative: MarketNarrative,
    risk_budget: RiskBudget,
    allowed_setups: Iterable[SetupModel],
    current_session: str,
    allowed_sessions: Iterable[str],
    required_setups: Iterable[SetupModel] | None = None,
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
    required_setup_list = list(required_setups or [])
    rejection_reasons: list[str] = []
    warnings = list(narrative.warnings)

    if narrative.snapshot_id != snapshot.id:
        rejection_reasons.append("MarketNarrative.snapshot_id does not match snapshot.id")
    if not setup_list:
        rejection_reasons.append("allowed_setups is empty")
    if not session_list:
        rejection_reasons.append("allowed_sessions is empty")
    _validate_required_setups(
        allowed_setups=setup_list,
        required_setups=required_setup_list,
        rejection_reasons=rejection_reasons,
    )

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
            narrative=narrative,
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
    return TradingPlanBuildResult(narrative=narrative, plan=plan, warnings=warnings)


def _validate_profile_input_boundary(
    profile_input: ProfileNarrativeInput,
    rejection_reasons: list[str],
) -> None:
    if profile_input.directional_bias is None:
        rejection_reasons.append("ProfileNarrativeInput.directional_bias is required")

    directional_bias = profile_input.directional_bias
    implied_directions = _profile_implied_directions(profile_input)
    if directional_bias in {Direction.BULLISH, Direction.BEARISH}:
        for field_name, implied in implied_directions:
            if implied != directional_bias:
                rejection_reasons.append(
                    f"ProfileNarrativeInput.{field_name} conflicts with directional_bias"
                )
    elif directional_bias is None and _has_conflicting_implied_directions(implied_directions):
        rejection_reasons.append("ProfileNarrativeInput profiles imply conflicting directions")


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


def _validate_required_setups(
    *,
    allowed_setups: list[SetupModel],
    required_setups: list[SetupModel],
    rejection_reasons: list[str],
) -> None:
    missing = [setup for setup in required_setups if setup not in allowed_setups]
    if missing:
        missing_values = ", ".join(setup.value for setup in missing)
        rejection_reasons.append(f"allowed_setups missing required setup(s): {missing_values}")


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
        rejection_reason = _dol_event_rejection_reason(
            event,
            narrative.directional_bias,
            subject="MarketNarrative.draw_on_liquidity",
        )
        if rejection_reason is not None:
            rejection_reasons.append(rejection_reason)
            return None
        return target

    event, rejection_reason = _resolve_decimal_target(
        snapshot,
        target,
        narrative.directional_bias,
    )
    if event is None:
        rejection_reasons.append(
            rejection_reason
            or (
                "MarketNarrative.draw_on_liquidity Decimal cannot be traced "
                "to snapshot liquidity/key_level"
            )
        )
        return None
    return event.ref


def _resolve_decimal_target(
    snapshot: MarketStateSnapshot,
    target: Decimal,
    direction: Direction,
) -> tuple[MarketStructureEvent | None, str | None]:
    matches = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.family in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}
        and _event_has_price(event, target)
    ]
    if not matches:
        return None, None

    executable_matches = [event for event in matches if _is_executable_dol_event(event, direction)]
    if executable_matches:
        return max(
            executable_matches,
            key=lambda event: event.confirmed_at or event.formed_at,
        ), None

    latest_match = max(matches, key=lambda event: event.confirmed_at or event.formed_at)
    return None, _dol_event_rejection_reason(
        latest_match,
        direction,
        subject="MarketNarrative.draw_on_liquidity Decimal source",
    )


def _event_has_price(event: MarketStructureEvent, target: Decimal) -> bool:
    if event.price_level == target:
        return True
    zone = event.price_zone
    return zone is not None and target in {zone.top, zone.bottom, zone.ce}


def _is_executable_dol_event(event: MarketStructureEvent, direction: Direction) -> bool:
    return (
        _dol_event_rejection_reason(
            event,
            direction,
            subject="MarketNarrative.draw_on_liquidity",
        )
        is None
    )


def _dol_event_rejection_reason(
    event: MarketStructureEvent,
    direction: Direction,
    *,
    subject: str,
) -> str | None:
    if event.status != EventStatus.CONFIRMED:
        return _non_executable_reason(
            subject,
            "must reference confirmed liquidity/key_level",
        )
    if event.family not in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}:
        return _non_executable_reason(
            subject,
            "must reference liquidity/key_level",
        )
    if event.direction is not None and event.direction != direction:
        return _non_executable_reason(
            subject,
            "direction conflicts with directional_bias",
        )
    return None


def _non_executable_reason(subject: str, detail: str) -> str:
    if subject.endswith("Decimal source"):
        return f"{subject} is not executable: {detail}"
    return f"{subject} {detail}"


def _profile_implied_directions(
    profile_input: ProfileNarrativeInput,
) -> list[tuple[str, Direction]]:
    out: list[tuple[str, Direction]] = []
    for field_name, value in (
        ("weekly_profile", profile_input.weekly_profile),
        ("daily_profile", profile_input.daily_profile),
        ("market_regime", profile_input.market_regime),
    ):
        implied = _implied_direction(value)
        if implied is not None:
            out.append((field_name, implied))
    return out


def _has_conflicting_implied_directions(
    implied_directions: list[tuple[str, Direction]],
) -> bool:
    directions = {direction for _, direction in implied_directions}
    return len(directions) > 1


def _implied_direction(
    value: WeeklyProfile | DailyProfile | MarketRegime | None,
) -> Direction | None:
    if value is None:
        return None
    if value == MarketRegime.DELIVERY_TO_PREMIUM:
        return Direction.BULLISH
    if value == MarketRegime.DELIVERY_TO_DISCOUNT:
        return Direction.BEARISH
    if "BULLISH" in value.value:
        return Direction.BULLISH
    if "BEARISH" in value.value:
        return Direction.BEARISH
    return None


__all__ = [
    "build_trading_plan_from_narrative",
    "build_trading_plan_from_profile_inputs",
]
