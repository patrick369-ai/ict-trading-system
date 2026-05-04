"""Deterministic TradingPlan providers with explicit source metadata."""

from __future__ import annotations

from collections.abc import Iterable
from dataclasses import dataclass
from datetime import date, datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID

from pydantic import BaseModel, ConfigDict, field_validator

from ..core import SetupModel
from ..market_state.models import MarketStateSnapshot
from ..market_structure.models import (
    Direction,
    EntityRef,
    EventFamily,
    EventStatus,
    MarketStructureEvent,
)
from .builder import build_trading_plan_from_narrative, build_trading_plan_from_profile_inputs
from .models import (
    MarketNarrative,
    ProfileNarrativeInput,
    RiskBudget,
    TradingPlan,
    TradingPlanBuildResult,
    TradingPlanBuildStatus,
)

_PROVIDER_NAME = "ict_trader.planning.DeterministicTradingPlanProvider"


class TradingPlanSourceKind(StrEnum):
    """Structured input categories allowed to produce deterministic plans."""

    PROFILE_NARRATIVE_INPUT = "profile_narrative_input"
    FIXTURE_PROFILE_INPUT = "fixture_profile_input"
    MARKET_NARRATIVE = "market_narrative"


class TradingPlanSourceMetadata(BaseModel):
    """Provider-local metadata proving where a generated plan came from."""

    model_config = ConfigDict(frozen=True)

    source_kind: TradingPlanSourceKind
    provider_name: str
    source_id: str
    source_path: str | None = None
    source_version: str | None = None
    snapshot_id: UUID | None = None
    narrative_id: UUID | None = None
    plan_id: UUID | None = None

    @field_validator("provider_name", "source_id")
    @classmethod
    def _require_non_empty_text(cls, value: str) -> str:
        stripped = value.strip()
        if not stripped:
            raise ValueError("TradingPlan source metadata text fields must be non-empty")
        return stripped

    @field_validator("source_path", "source_version")
    @classmethod
    def _optional_non_empty_text(cls, value: str | None) -> str | None:
        if value is None:
            return None
        stripped = value.strip()
        if not stripped:
            raise ValueError("TradingPlan source metadata optional text must be non-empty")
        return stripped


class TradingPlanProviderResult(BaseModel):
    """Traceable result emitted by a deterministic ``TradingPlan`` provider."""

    model_config = ConfigDict(frozen=True)

    source_metadata: TradingPlanSourceMetadata
    build_result: TradingPlanBuildResult

    @property
    def status(self) -> TradingPlanBuildStatus:
        status = self.build_result.status
        if status is None:
            raise AssertionError("TradingPlanBuildResult.status should be initialized")
        return status

    @property
    def accepted(self) -> bool:
        return self.build_result.accepted

    @property
    def rejected(self) -> bool:
        return self.build_result.rejected

    @property
    def plan(self) -> TradingPlan | None:
        return self.build_result.plan

    @property
    def narrative(self) -> MarketNarrative | None:
        return self.build_result.narrative

    @property
    def rejection_reasons(self) -> list[str]:
        return list(self.build_result.rejection_reasons)

    @property
    def warnings(self) -> list[str]:
        return list(self.build_result.warnings)


@dataclass(frozen=True)
class DeterministicTradingPlanProvider:
    """Build ``TradingPlan`` from explicit profile/narrative inputs only."""

    source_metadata: TradingPlanSourceMetadata
    risk_budget: RiskBudget
    allowed_setups: tuple[SetupModel, ...]
    current_session: str
    allowed_sessions: tuple[str, ...]
    required_setups: tuple[SetupModel, ...] = ()
    profile_input: ProfileNarrativeInput | None = None
    narrative: MarketNarrative | None = None
    trading_date: date | None = None
    invalidation_rules: tuple[str, ...] = ()
    created_at: datetime | None = None

    def __post_init__(self) -> None:
        has_profile_input = self.profile_input is not None
        has_narrative = self.narrative is not None
        if has_profile_input == has_narrative:
            raise ValueError(
                "DeterministicTradingPlanProvider requires exactly one "
                "ProfileNarrativeInput or MarketNarrative"
            )

        if has_profile_input and self.source_metadata.source_kind not in {
            TradingPlanSourceKind.PROFILE_NARRATIVE_INPUT,
            TradingPlanSourceKind.FIXTURE_PROFILE_INPUT,
        }:
            raise ValueError(
                "ProfileNarrativeInput provider requires profile input source metadata"
            )
        if has_narrative and (
            self.source_metadata.source_kind != TradingPlanSourceKind.MARKET_NARRATIVE
        ):
            raise ValueError("MarketNarrative provider requires market narrative metadata")

    @classmethod
    def from_profile_input(
        cls,
        *,
        profile_input: ProfileNarrativeInput,
        risk_budget: RiskBudget,
        allowed_setups: Iterable[SetupModel],
        current_session: str,
        allowed_sessions: Iterable[str],
        source_id: str,
        source_path: str | None = None,
        source_version: str | None = None,
        source_kind: TradingPlanSourceKind = TradingPlanSourceKind.PROFILE_NARRATIVE_INPUT,
        provider_name: str = _PROVIDER_NAME,
        required_setups: Iterable[SetupModel] | None = None,
        trading_date: date | None = None,
        invalidation_rules: Iterable[str] | None = None,
        created_at: datetime | None = None,
    ) -> DeterministicTradingPlanProvider:
        """Create a provider from explicit ``ProfileNarrativeInput``."""

        return cls(
            source_metadata=TradingPlanSourceMetadata(
                source_kind=source_kind,
                provider_name=provider_name,
                source_id=source_id,
                source_path=source_path,
                source_version=source_version,
            ),
            risk_budget=risk_budget,
            allowed_setups=tuple(allowed_setups),
            current_session=current_session,
            allowed_sessions=tuple(allowed_sessions),
            required_setups=tuple(required_setups or ()),
            profile_input=profile_input,
            trading_date=trading_date,
            invalidation_rules=tuple(invalidation_rules or ()),
            created_at=created_at,
        )

    @classmethod
    def from_narrative(
        cls,
        *,
        narrative: MarketNarrative,
        risk_budget: RiskBudget,
        allowed_setups: Iterable[SetupModel],
        current_session: str,
        allowed_sessions: Iterable[str],
        source_id: str,
        source_path: str | None = None,
        source_version: str | None = None,
        provider_name: str = _PROVIDER_NAME,
        required_setups: Iterable[SetupModel] | None = None,
        trading_date: date | None = None,
        invalidation_rules: Iterable[str] | None = None,
        created_at: datetime | None = None,
    ) -> DeterministicTradingPlanProvider:
        """Create a provider from an already structured ``MarketNarrative``."""

        return cls(
            source_metadata=TradingPlanSourceMetadata(
                source_kind=TradingPlanSourceKind.MARKET_NARRATIVE,
                provider_name=provider_name,
                source_id=source_id,
                source_path=source_path,
                source_version=source_version,
            ),
            risk_budget=risk_budget,
            allowed_setups=tuple(allowed_setups),
            current_session=current_session,
            allowed_sessions=tuple(allowed_sessions),
            required_setups=tuple(required_setups or ()),
            narrative=narrative,
            trading_date=trading_date,
            invalidation_rules=tuple(invalidation_rules or ()),
            created_at=created_at,
        )

    def build(self, snapshot: MarketStateSnapshot) -> TradingPlanProviderResult:
        """Return a traceable build result without hiding fail-closed reasons."""

        build_result = self._build_plan(snapshot)
        build_result = self._fail_closed_on_plan_boundary(snapshot, build_result)
        metadata = self._metadata_for(snapshot, build_result)
        return TradingPlanProviderResult(
            source_metadata=metadata,
            build_result=build_result,
        )

    def __call__(self, snapshot: MarketStateSnapshot) -> TradingPlan | None:
        """Runner-compatible provider interface."""

        return self.build(snapshot).plan

    def _build_plan(self, snapshot: MarketStateSnapshot) -> TradingPlanBuildResult:
        if self.profile_input is not None:
            return build_trading_plan_from_profile_inputs(
                snapshot=snapshot,
                profile_input=self.profile_input,
                risk_budget=self.risk_budget,
                allowed_setups=self.allowed_setups,
                current_session=self.current_session,
                allowed_sessions=self.allowed_sessions,
                required_setups=self.required_setups,
                trading_date=self.trading_date,
                invalidation_rules=self.invalidation_rules,
                created_at=self.created_at,
            )
        if self.narrative is None:
            raise AssertionError("provider narrative should have been initialized")
        return build_trading_plan_from_narrative(
            snapshot=snapshot,
            narrative=self.narrative,
            risk_budget=self.risk_budget,
            allowed_setups=self.allowed_setups,
            current_session=self.current_session,
            allowed_sessions=self.allowed_sessions,
            required_setups=self.required_setups,
            trading_date=self.trading_date,
            invalidation_rules=self.invalidation_rules,
            created_at=self.created_at,
        )

    def _fail_closed_on_plan_boundary(
        self,
        snapshot: MarketStateSnapshot,
        build_result: TradingPlanBuildResult,
    ) -> TradingPlanBuildResult:
        plan = build_result.plan
        if plan is None:
            return build_result

        rejection_reasons = validate_trading_plan_snapshot_boundary(plan, snapshot)
        if not rejection_reasons:
            return build_result
        return TradingPlanBuildResult(
            narrative=build_result.narrative,
            rejection_reasons=rejection_reasons,
            warnings=build_result.warnings,
        )

    def _metadata_for(
        self,
        snapshot: MarketStateSnapshot,
        build_result: TradingPlanBuildResult,
    ) -> TradingPlanSourceMetadata:
        narrative = build_result.narrative
        plan = build_result.plan
        return self.source_metadata.model_copy(
            update={
                "snapshot_id": snapshot.id,
                "narrative_id": narrative.id if narrative is not None else None,
                "plan_id": plan.id if plan is not None else None,
            }
        )


def validate_trading_plan_snapshot_boundary(
    plan: TradingPlan,
    snapshot: MarketStateSnapshot,
) -> list[str]:
    """Return fail-closed reasons for plan fields visible to setup/flow."""

    rejection_reasons: list[str] = []
    if plan.symbol != snapshot.symbol:
        rejection_reasons.append("TradingPlan.symbol must match MarketStateSnapshot.symbol")
    if not plan.allowed_directions:
        rejection_reasons.append("TradingPlan.allowed_directions is required")
    if plan.no_trade_conditions:
        rejection_reasons.append("TradingPlan.no_trade_conditions must be empty")

    dol_error = _plan_draw_on_liquidity_error(plan, snapshot)
    if dol_error is not None:
        rejection_reasons.append(dol_error)
    return rejection_reasons


def _plan_draw_on_liquidity_error(
    plan: TradingPlan,
    snapshot: MarketStateSnapshot,
) -> str | None:
    target = plan.draw_on_liquidity
    if target is None:
        return "TradingPlan.draw_on_liquidity is required"

    event: MarketStructureEvent | None
    if isinstance(target, EntityRef):
        event = snapshot.resolve_ref(target)
        if event is None:
            return "TradingPlan.draw_on_liquidity EntityRef cannot be resolved in snapshot"
    else:
        event, rejection_reason = _resolve_plan_decimal_target(
            snapshot,
            target,
            plan.allowed_directions,
        )
        if event is None:
            return rejection_reason or (
                "TradingPlan.draw_on_liquidity Decimal cannot be traced to "
                "snapshot liquidity/key_level"
            )

    return _plan_dol_event_error(event, plan.allowed_directions)


def _resolve_plan_decimal_target(
    snapshot: MarketStateSnapshot,
    target: Decimal,
    allowed_directions: Iterable[Direction],
) -> tuple[MarketStructureEvent | None, str | None]:
    matches = [
        event
        for event in [*snapshot.active_events, *snapshot.recent_events]
        if event.family in {EventFamily.LIQUIDITY, EventFamily.KEY_LEVEL}
        and _event_has_price(event, target)
    ]
    if not matches:
        return None, None

    executable_matches = [
        event for event in matches if _plan_dol_event_error(event, allowed_directions) is None
    ]
    if executable_matches:
        return max(
            executable_matches,
            key=lambda event: event.confirmed_at or event.formed_at,
        ), None

    latest_match = max(matches, key=lambda event: event.confirmed_at or event.formed_at)
    return None, _plan_dol_event_error(
        latest_match,
        allowed_directions,
        subject="TradingPlan.draw_on_liquidity Decimal source",
    )


def _event_has_price(event: MarketStructureEvent, target: Decimal) -> bool:
    if event.price_level == target:
        return True
    zone = event.price_zone
    return zone is not None and target in {zone.top, zone.bottom, zone.ce}


def _plan_dol_event_error(
    event: MarketStructureEvent,
    allowed_directions: Iterable[Direction],
    *,
    subject: str = "TradingPlan.draw_on_liquidity",
) -> str | None:
    direction_list = list(allowed_directions)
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
    if event.direction is not None and event.direction not in direction_list:
        return _non_executable_reason(
            subject,
            "direction conflicts with allowed_directions",
        )
    return None


def _non_executable_reason(subject: str, detail: str) -> str:
    if subject.endswith("Decimal source"):
        return f"{subject} is not executable: {detail}"
    return f"{subject} {detail}"


__all__ = [
    "DeterministicTradingPlanProvider",
    "TradingPlanProviderResult",
    "TradingPlanSourceKind",
    "TradingPlanSourceMetadata",
    "validate_trading_plan_snapshot_boundary",
]
