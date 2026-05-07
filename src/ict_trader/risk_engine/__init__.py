"""Risk Engine public API.

Two coexisting surfaces:

* v0 / M1 strict-reject path:
    ``RiskDecision`` / ``RiskDecisionStatus`` value objects + the
    ``evaluate_trade_candidate`` evaluator (per ``contracts.md`` §6.3.1).
* v1 R1 soft-cap sizing path (issue INN-173, Patrick 弹性原则):
    ``SizingEngine`` + ``DynamicSize`` consume ``ConfluenceScore`` and an
    ``R1AccountState`` and return a frozen ``DynamicSize`` carrying every
    multiplicative factor and the final integer position size. Soft layers
    (``daily_loss_governor`` / ``cooldown`` / ``multi_setup_budget``) only
    shrink size, never reject. ``RiskV1ConfigLoader`` provides hot-reload.
"""

from .cooldown import (
    CooldownScaleDecision,
    CooldownState,
    compute_cooldown_scale,
)
from .daily_loss_governor import (
    GovernorScaleDecision,
    GovernorState,
    compute_governor_scale,
)
from .evaluator import evaluate_trade_candidate
from .models import RiskDecision, RiskDecisionStatus
from .multi_setup_budget import (
    MultiSetupBudgetDecision,
    MultiSetupBudgetState,
    compute_multi_setup_scale,
)
from .r1_config import (
    DEFAULT_CONFIG_VERSION,
    CooldownConfig,
    DailyLossGovernorConfig,
    MultiSetupBudgetConfig,
    RiskV1Config,
    RiskV1ConfigError,
    RiskV1ConfigLoader,
    RiskV1ConfigVersionMismatch,
)
from .r1_sizing import (
    DynamicSize,
    DynamicSizeStatus,
    R1AccountState,
    SizingEngine,
)

__all__ = [
    "DEFAULT_CONFIG_VERSION",
    "CooldownConfig",
    "CooldownScaleDecision",
    "CooldownState",
    "DailyLossGovernorConfig",
    "DynamicSize",
    "DynamicSizeStatus",
    "GovernorScaleDecision",
    "GovernorState",
    "MultiSetupBudgetConfig",
    "MultiSetupBudgetDecision",
    "MultiSetupBudgetState",
    "R1AccountState",
    "RiskDecision",
    "RiskDecisionStatus",
    "RiskV1Config",
    "RiskV1ConfigError",
    "RiskV1ConfigLoader",
    "RiskV1ConfigVersionMismatch",
    "SizingEngine",
    "compute_cooldown_scale",
    "compute_governor_scale",
    "compute_multi_setup_scale",
    "evaluate_trade_candidate",
]
