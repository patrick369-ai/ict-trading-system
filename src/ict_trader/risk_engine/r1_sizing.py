"""Risk Manager v1 R1 — DynamicSize + SizingEngine (issue INN-173).

Patrick 弹性原则 (lock 2026-05-07):

    DynamicSize formula:
        effective_risk_pct =
            per_trade_risk_pct
            * confluence_total_score        ([0, 1])
            * tier_size_multiplier          ([0, 1])
            * governor_scale                ({1, 0.5})
            * cooldown_scale                ({1, 0.7})
            * multi_setup_budget_scale      ({1, 0.5})

    The result is then clipped to ``per_trade_hard_cap_pct`` (the only hard
    line in this layer beyond the dead-man-switch handled in R2).

    position_size = floor(account_equity * effective_risk_pct / 100
                          / (sl_distance_points * point_value))

The engine never rejects on policy alone — soft throttles only shrink. The
single fail-closed cases that produce ``status="invalid_input"`` are:
  * sl_distance <= 0 (TradeCandidate arithmetic guarantees this is impossible
    once validated, but we double-check defensively)
  * account_equity <= 0
  * point_value <= 0 and not resolvable from config
  * confluence_score.total_score is None (FAILED outcome) — the contract
    says FAILED → tier == REJECT (multiplier=0), so the math collapses to
    zero size; we still return an explicit ``confluence_failed`` status so
    the orchestrator can audit-log the reason without inferring it.

A position_size of 0 is a *valid output* (status == "ok", just shrunk to
zero by the soft factors). Out-of-scope here: producing a RiskDecision —
that's the orchestrator's job (R1 issue: out-of-scope per "不引入 hard
reject"). DynamicSize carries every intermediate factor so the orchestrator
can build whatever audit/notes payload it likes.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import ROUND_FLOOR, Decimal
from enum import StrEnum
from uuid import UUID

from ..confluence_engine.models import ConfluenceScore, ConfluenceScoreOutcome
from ..entry_engine.models import TradeCandidate
from .cooldown import CooldownScaleDecision, compute_cooldown_scale
from .daily_loss_governor import GovernorScaleDecision, compute_governor_scale
from .multi_setup_budget import MultiSetupBudgetDecision, compute_multi_setup_scale
from .r1_config import RiskV1Config


class DynamicSizeStatus(StrEnum):
    """Outcome classification of a single SizingEngine.compute call."""

    OK = "ok"
    INVALID_INPUT = "invalid_input"
    CONFLUENCE_FAILED = "confluence_failed"


@dataclass(frozen=True, slots=True)
class R1AccountState:
    """Minimal account state required by the R1 SizingEngine.

    Fields are aligned with ``risk_layer_contract.md`` §10.2 ``AccountState``,
    but only the subset R1 reads is required. The orchestrator may carry a
    richer object (dead_man_state etc.) and adapt it down to this shape on
    the way in.

    ``daily_loss_pct_realized_abs``: absolute (unsigned) realized loss pct
    inside the current ICT trading day. The contract field is *signed*
    (negative on loss); this dataclass stores the absolute value because the
    governor compares against an unsigned threshold. The caller normalizes.
    """

    account_equity: Decimal
    daily_loss_pct_realized_abs: Decimal
    consecutive_loss_streak: int
    current_concurrent_risk_amount: Decimal
    point_value: Decimal | None = None

    def __post_init__(self) -> None:
        if self.account_equity <= Decimal("0"):
            raise ValueError(
                f"R1AccountState.account_equity must be > 0; got {self.account_equity}"
            )
        if self.daily_loss_pct_realized_abs < Decimal("0"):
            raise ValueError(
                f"R1AccountState.daily_loss_pct_realized_abs must be >= 0;"
                f" got {self.daily_loss_pct_realized_abs}"
            )
        if self.consecutive_loss_streak < 0:
            raise ValueError(
                f"R1AccountState.consecutive_loss_streak must be >= 0;"
                f" got {self.consecutive_loss_streak}"
            )
        if self.current_concurrent_risk_amount < Decimal("0"):
            raise ValueError(
                f"R1AccountState.current_concurrent_risk_amount must be >= 0;"
                f" got {self.current_concurrent_risk_amount}"
            )
        if self.point_value is not None and self.point_value <= Decimal("0"):
            raise ValueError(
                f"R1AccountState.point_value must be > 0 when set; got {self.point_value}"
            )


@dataclass(frozen=True, slots=True)
class DynamicSize:
    """Frozen value object produced by ``SizingEngine.compute``.

    Carries every multiplicative factor and the final integer position size
    so the orchestrator can write an audit-grade RiskDecision without
    re-deriving any number.
    """

    candidate_id: UUID
    status: DynamicSizeStatus

    base_risk_pct: Decimal
    confluence_score_factor: Decimal
    tier_multiplier: Decimal
    governor_scale: Decimal
    cooldown_scale: Decimal
    multi_setup_scale: Decimal

    pre_cap_effective_risk_pct: Decimal
    effective_risk_pct: Decimal
    hard_cap_clipped: bool

    max_loss_amount: Decimal
    sl_dollar_per_contract: Decimal
    raw_size: Decimal
    position_size: Decimal

    point_value: Decimal
    governor_decision: GovernorScaleDecision
    cooldown_decision: CooldownScaleDecision
    multi_setup_decision: MultiSetupBudgetDecision

    config_version: str
    computed_at: datetime
    notes: tuple[str, ...]

    @property
    def is_actionable(self) -> bool:
        """True when status is ok *and* position_size > 0."""
        return self.status == DynamicSizeStatus.OK and self.position_size > Decimal("0")


class SizingEngine:
    """R1 sizing engine.

    Stateless: every call takes a config + state + candidate + score and
    produces a frozen DynamicSize. The same input always produces the same
    output (replay determinism).

    Hot-reload integration: the engine holds a ``RiskV1Config`` snapshot
    captured at construction. Callers driving hot-reload should obtain the
    fresh config from ``RiskV1ConfigLoader.current()`` and pass it to
    ``compute(... config=...)`` if they need per-call freshness; otherwise
    instantiate a new SizingEngine after each reload.
    """

    def __init__(self, config: RiskV1Config) -> None:
        self._config = config

    @property
    def config(self) -> RiskV1Config:
        return self._config

    def compute(
        self,
        *,
        candidate: TradeCandidate,
        score: ConfluenceScore,
        account_state: R1AccountState,
        decided_at: datetime,
        config: RiskV1Config | None = None,
    ) -> DynamicSize:
        cfg = config or self._config

        if decided_at.tzinfo is None or decided_at.utcoffset() is None:
            raise ValueError("decided_at must be timezone-aware")

        point_value = self._resolve_point_value(candidate.symbol, account_state, cfg)

        sl_distance = candidate.risk_per_unit
        if sl_distance <= Decimal("0"):
            return self._invalid(
                candidate=candidate,
                score=score,
                account_state=account_state,
                point_value=point_value if point_value is not None else Decimal("0"),
                cfg=cfg,
                decided_at=decided_at,
                reason=f"sl_distance must be > 0; got {sl_distance}",
            )

        if point_value is None or point_value <= Decimal("0"):
            resolved_pv = point_value if point_value is not None else Decimal("0")
            return self._invalid(
                candidate=candidate,
                score=score,
                account_state=account_state,
                point_value=resolved_pv,
                cfg=cfg,
                decided_at=decided_at,
                reason=(
                    f"point_value unresolved for symbol {candidate.symbol!r};"
                    " caller must supply via R1AccountState.point_value"
                    " or config.point_value_defaults"
                ),
            )

        # Confluence factors. FAILED outcome → confluence_failed status; no
        # sizing math runs.
        if score.outcome == ConfluenceScoreOutcome.FAILED or score.total_score is None:
            return self._confluence_failed(
                candidate=candidate,
                score=score,
                account_state=account_state,
                point_value=point_value,
                cfg=cfg,
                decided_at=decided_at,
            )

        confluence_factor = score.total_score
        tier_multiplier = score.tier_size_multiplier

        # Governor + cooldown depend only on account state and config.
        governor_decision = compute_governor_scale(
            account_state.daily_loss_pct_realized_abs,
            cfg.daily_loss_governor,
        )
        cooldown_decision = compute_cooldown_scale(
            account_state.consecutive_loss_streak,
            cfg.cooldown,
        )

        # Multi-setup scale uses the *base* tentative max-loss (i.e. before
        # any quality / governor / cooldown shrink), so the projected
        # exposure is invariant w.r.t. the soft scales themselves — that
        # keeps the soft layers commutative and avoids feedback loops.
        tentative_max_loss = (
            account_state.account_equity * cfg.per_trade_risk_pct / Decimal("100")
        )
        multi_setup_decision = compute_multi_setup_scale(
            current_concurrent_risk_amount=account_state.current_concurrent_risk_amount,
            candidate_tentative_max_loss=tentative_max_loss,
            account_equity=account_state.account_equity,
            config=cfg.multi_setup_budget,
        )

        pre_cap_effective_risk_pct = (
            cfg.per_trade_risk_pct
            * confluence_factor
            * tier_multiplier
            * governor_decision.scale
            * cooldown_decision.scale
            * multi_setup_decision.scale
        )

        if pre_cap_effective_risk_pct > cfg.per_trade_hard_cap_pct:
            effective_risk_pct = cfg.per_trade_hard_cap_pct
            hard_cap_clipped = True
        else:
            effective_risk_pct = pre_cap_effective_risk_pct
            hard_cap_clipped = False

        max_loss = account_state.account_equity * effective_risk_pct / Decimal("100")
        sl_dollar_per_contract = sl_distance * point_value
        raw_size = (
            max_loss / sl_dollar_per_contract
            if sl_dollar_per_contract > Decimal("0")
            else Decimal("0")
        )
        position_size = raw_size.quantize(Decimal("1"), rounding=ROUND_FLOOR)

        notes: list[str] = [
            f"risk_v1_config_version={cfg.config_version}",
            f"per_trade_risk_pct={cfg.per_trade_risk_pct}",
            f"confluence_total_score={confluence_factor}",
            f"tier={score.tier.value} multiplier={tier_multiplier}",
            governor_decision.note,
            cooldown_decision.note,
            multi_setup_decision.note,
            f"pre_cap_effective_risk_pct={pre_cap_effective_risk_pct}",
            f"effective_risk_pct={effective_risk_pct} hard_cap_clipped={hard_cap_clipped}",
            f"point_value={point_value}",
        ]

        return DynamicSize(
            candidate_id=candidate.id,
            status=DynamicSizeStatus.OK,
            base_risk_pct=cfg.per_trade_risk_pct,
            confluence_score_factor=confluence_factor,
            tier_multiplier=tier_multiplier,
            governor_scale=governor_decision.scale,
            cooldown_scale=cooldown_decision.scale,
            multi_setup_scale=multi_setup_decision.scale,
            pre_cap_effective_risk_pct=pre_cap_effective_risk_pct,
            effective_risk_pct=effective_risk_pct,
            hard_cap_clipped=hard_cap_clipped,
            max_loss_amount=max_loss,
            sl_dollar_per_contract=sl_dollar_per_contract,
            raw_size=raw_size,
            position_size=position_size,
            point_value=point_value,
            governor_decision=governor_decision,
            cooldown_decision=cooldown_decision,
            multi_setup_decision=multi_setup_decision,
            config_version=cfg.config_version,
            computed_at=decided_at,
            notes=tuple(notes),
        )

    @staticmethod
    def _resolve_point_value(
        symbol: str,
        account_state: R1AccountState,
        cfg: RiskV1Config,
    ) -> Decimal | None:
        if account_state.point_value is not None:
            return account_state.point_value
        return cfg.point_value_defaults.get(symbol)

    @staticmethod
    def _zero_decision_triplet(
        cfg: RiskV1Config,
        account_state: R1AccountState,
    ) -> tuple[GovernorScaleDecision, CooldownScaleDecision, MultiSetupBudgetDecision]:
        gov = compute_governor_scale(
            account_state.daily_loss_pct_realized_abs, cfg.daily_loss_governor
        )
        cd = compute_cooldown_scale(account_state.consecutive_loss_streak, cfg.cooldown)
        ms = compute_multi_setup_scale(
            current_concurrent_risk_amount=account_state.current_concurrent_risk_amount,
            candidate_tentative_max_loss=Decimal("0"),
            account_equity=account_state.account_equity,
            config=cfg.multi_setup_budget,
        )
        return gov, cd, ms

    def _invalid(
        self,
        *,
        candidate: TradeCandidate,
        score: ConfluenceScore,
        account_state: R1AccountState,
        point_value: Decimal,
        cfg: RiskV1Config,
        decided_at: datetime,
        reason: str,
    ) -> DynamicSize:
        gov, cd, ms = self._zero_decision_triplet(cfg, account_state)
        return DynamicSize(
            candidate_id=candidate.id,
            status=DynamicSizeStatus.INVALID_INPUT,
            base_risk_pct=cfg.per_trade_risk_pct,
            confluence_score_factor=score.total_score or Decimal("0"),
            tier_multiplier=score.tier_size_multiplier,
            governor_scale=gov.scale,
            cooldown_scale=cd.scale,
            multi_setup_scale=ms.scale,
            pre_cap_effective_risk_pct=Decimal("0"),
            effective_risk_pct=Decimal("0"),
            hard_cap_clipped=False,
            max_loss_amount=Decimal("0"),
            sl_dollar_per_contract=Decimal("0"),
            raw_size=Decimal("0"),
            position_size=Decimal("0"),
            point_value=point_value,
            governor_decision=gov,
            cooldown_decision=cd,
            multi_setup_decision=ms,
            config_version=cfg.config_version,
            computed_at=decided_at,
            notes=(f"invalid_input: {reason}",),
        )

    def _confluence_failed(
        self,
        *,
        candidate: TradeCandidate,
        score: ConfluenceScore,
        account_state: R1AccountState,
        point_value: Decimal,
        cfg: RiskV1Config,
        decided_at: datetime,
    ) -> DynamicSize:
        gov, cd, ms = self._zero_decision_triplet(cfg, account_state)
        return DynamicSize(
            candidate_id=candidate.id,
            status=DynamicSizeStatus.CONFLUENCE_FAILED,
            base_risk_pct=cfg.per_trade_risk_pct,
            confluence_score_factor=Decimal("0"),
            tier_multiplier=score.tier_size_multiplier,
            governor_scale=gov.scale,
            cooldown_scale=cd.scale,
            multi_setup_scale=ms.scale,
            pre_cap_effective_risk_pct=Decimal("0"),
            effective_risk_pct=Decimal("0"),
            hard_cap_clipped=False,
            max_loss_amount=Decimal("0"),
            sl_dollar_per_contract=Decimal("0"),
            raw_size=Decimal("0"),
            position_size=Decimal("0"),
            point_value=point_value,
            governor_decision=gov,
            cooldown_decision=cd,
            multi_setup_decision=ms,
            config_version=cfg.config_version,
            computed_at=decided_at,
            notes=(
                "confluence_failed: ConfluenceScore.outcome=FAILED or total_score is None;"
                " sizing collapses to 0",
            ),
        )


__all__ = [
    "DynamicSize",
    "DynamicSizeStatus",
    "R1AccountState",
    "SizingEngine",
]
