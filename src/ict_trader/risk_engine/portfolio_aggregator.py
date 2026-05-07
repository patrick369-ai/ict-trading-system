"""Risk Manager v1 R3 — PortfolioRiskAggregator (issue INN-174).

The aggregator unifies two source-of-truth surfaces for portfolio concurrent
risk:

* In-process trade-flow: ``PositionLifecycle`` constructed from open
  ``PositionState`` + ``OrderIntent`` pairs (R2 / R3 trade-flow side).
* Broker reconciliation: ``broker.PortfolioSummary`` returned by adapters
  that advertise ``supports_multi_instrument=True`` (W1-02 spec / W1-06
  paper-sim impl).

Both surfaces are converted into a common ``PortfolioRiskSnapshot`` shape
that the Risk Engine multi-setup budget gate consumes via
``R1AccountState.current_concurrent_risk_amount`` and that the dead-man
switch consumes when deciding whether ``flatten_all`` has work to do.

Scope (R3, INN-174):
  * Per-symbol breakdown (``risk_dollars`` + ``risk_pct`` + ``qty`` +
    ``open_leg_count`` + optional unrealized / realized PnL when known).
  * Total concurrent risk dollars and pct (vs. caller-supplied
    ``account_equity``).
  * Cross-validation between trade-flow + broker surfaces (``compare`` →
    ``PortfolioRiskComparison``).

Non-scope:
  * Sizing, governor, cooldown, dead-man state machines (kept in their own
    modules under R1 / R2).
  * Triggering ``flatten_all`` (dead-man switch's job; this module is
    pure-compute / read-only).

Determinism: every method is a pure function; the same inputs always
produce the same output. ``snapshot_at`` is caller-supplied so replay /
audit can pin the timestamp to a candle close rather than wall-clock.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from typing import TYPE_CHECKING

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..adapters.broker.models import PortfolioSummary, PositionSide

if TYPE_CHECKING:
    from ..trade_manager.models import PositionLifecycle


class PortfolioRiskSymbolRow(BaseModel):
    """Per-symbol row inside ``PortfolioRiskSnapshot``.

    ``risk_dollars`` mirrors ``broker.PerSymbolPortfolio.risk_dollars`` and
    ``trade_manager.PositionSymbolConcurrentRisk.risk_dollars`` so callers
    can substitute either surface. ``risk_pct`` is risk dollars divided by
    the snapshot's ``account_equity`` then multiplied by 100; it is
    ``Decimal("0")`` when the symbol carries no risk and never ``None``.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    qty: Decimal
    risk_dollars: Decimal
    risk_pct: Decimal
    open_leg_count: int
    unrealized_pnl: Decimal | None = None
    realized_pnl: Decimal | None = None

    @field_validator("symbol")
    @classmethod
    def _require_non_empty_symbol(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("PortfolioRiskSymbolRow.symbol must be non-empty")
        return value

    @field_validator("qty", "risk_dollars")
    @classmethod
    def _require_non_negative(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PortfolioRiskSymbolRow qty / risk_dollars must be non-negative"
            )
        return value

    @field_validator("risk_pct")
    @classmethod
    def _require_non_negative_pct(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PortfolioRiskSymbolRow.risk_pct must be non-negative"
            )
        return value

    @field_validator("open_leg_count")
    @classmethod
    def _require_non_negative_count(cls, value: int) -> int:
        if value < 0:
            raise ValueError(
                "PortfolioRiskSymbolRow.open_leg_count cannot be negative"
            )
        return value


class PortfolioRiskSnapshot(BaseModel):
    """Aggregated portfolio concurrent risk view shared by trade-flow + broker.

    The shape intentionally mirrors ``broker.PortfolioSummary`` so callers
    that already speak the broker surface can swap a
    ``PortfolioRiskSnapshot`` in without re-keying the field names. The
    extra fields here vs. the broker surface are:

    * ``account_equity`` — required, so ``risk_pct`` per row is meaningful.
    * ``per_symbol`` is keyed by symbol with rows holding pre-computed
      ``risk_pct`` (broker surface only carries dollars).
    * ``source`` — string tag identifying which underlying surface this
      snapshot came from (``"position_lifecycle"`` /
      ``"broker_portfolio_summary"``); useful for audit / cross-check.

    Determinism: ``per_symbol`` is sorted by symbol on construction.
    """

    model_config = ConfigDict(frozen=True)

    account_equity: Decimal
    total_risk_dollars: Decimal
    total_concurrent_risk_pct: Decimal
    open_position_count: int
    open_leg_count: int
    per_symbol: dict[str, PortfolioRiskSymbolRow] = Field(default_factory=dict)
    source: str
    snapshot_at: datetime
    total_unrealized_pnl: Decimal | None = None
    total_realized_pnl: Decimal | None = None

    @field_validator("account_equity")
    @classmethod
    def _require_positive_equity(cls, value: Decimal) -> Decimal:
        if value <= Decimal("0"):
            raise ValueError(
                "PortfolioRiskSnapshot.account_equity must be > 0"
            )
        return value

    @field_validator("total_risk_dollars", "total_concurrent_risk_pct")
    @classmethod
    def _require_non_negative_total(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PortfolioRiskSnapshot totals must be non-negative"
            )
        return value

    @field_validator("open_position_count", "open_leg_count")
    @classmethod
    def _require_non_negative_count(cls, value: int) -> int:
        if value < 0:
            raise ValueError(
                "PortfolioRiskSnapshot counts cannot be negative"
            )
        return value

    @field_validator("snapshot_at")
    @classmethod
    def _require_aware_snapshot(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError(
                "PortfolioRiskSnapshot.snapshot_at must be timezone-aware"
            )
        return value

    @field_validator("source")
    @classmethod
    def _require_known_source(cls, value: str) -> str:
        allowed = {"position_lifecycle", "broker_portfolio_summary"}
        if value not in allowed:
            raise ValueError(
                f"PortfolioRiskSnapshot.source must be one of {sorted(allowed)};"
                f" got {value!r}"
            )
        return value

    @model_validator(mode="after")
    def _validate_per_symbol(self) -> PortfolioRiskSnapshot:
        for symbol, row in self.per_symbol.items():
            if row.symbol != symbol:
                raise ValueError(
                    f"PortfolioRiskSnapshot.per_symbol key {symbol!r} does not "
                    f"match row.symbol {row.symbol!r}"
                )
        if self.open_position_count > self.open_leg_count:
            raise ValueError(
                "open_position_count cannot exceed open_leg_count"
            )
        # Sanity: total dollars / equity * 100 should match total pct (allowing
        # Decimal exact arithmetic). We require strict equality because every
        # input is Decimal-exact.
        expected_pct = (
            self.total_risk_dollars / self.account_equity * Decimal("100")
        )
        if expected_pct != self.total_concurrent_risk_pct:
            raise ValueError(
                "PortfolioRiskSnapshot.total_concurrent_risk_pct must equal "
                f"total_risk_dollars / account_equity * 100; expected {expected_pct} "
                f"got {self.total_concurrent_risk_pct}"
            )
        sum_dollars = sum(
            (row.risk_dollars for row in self.per_symbol.values()),
            Decimal("0"),
        )
        if sum_dollars != self.total_risk_dollars:
            raise ValueError(
                "PortfolioRiskSnapshot.total_risk_dollars must equal sum of "
                f"per_symbol.risk_dollars; expected {sum_dollars} got "
                f"{self.total_risk_dollars}"
            )
        return self

    def symbol_row(self, symbol: str) -> PortfolioRiskSymbolRow | None:
        """Return the row for ``symbol`` if present, else ``None``."""
        return self.per_symbol.get(symbol)


@dataclass(frozen=True, slots=True)
class PortfolioRiskComparison:
    """Result of cross-checking trade-flow vs. broker risk snapshots.

    ``risk_dollars_delta`` is ``trade_flow.total_risk_dollars -
    broker.total_risk_dollars`` (positive means trade-flow over-counts;
    negative means broker reports more risk than we tracked locally — that
    is the more dangerous direction and should usually trigger an audit
    log entry).

    ``per_symbol_deltas`` carries per-symbol deltas in the same direction;
    symbols present on only one side appear with the absent side counted
    as zero risk.
    """

    trade_flow: PortfolioRiskSnapshot
    broker: PortfolioRiskSnapshot
    risk_dollars_delta: Decimal
    risk_pct_delta: Decimal
    per_symbol_deltas: dict[str, Decimal]
    matches: bool


class PortfolioRiskAggregator:
    """Pure-function aggregator for portfolio concurrent risk views.

    Two factory entry points exist; both are pure / replay-safe:

    * ``from_position_lifecycle`` — trade-flow side; the ``account_equity``
      argument lets the aggregator stamp ``risk_pct`` per row.
    * ``from_portfolio_summary`` — broker side; converts the broker's
      ``PortfolioSummary`` directly. ``account_equity`` is required even
      when ``broker.total_concurrent_risk_pct`` is already populated so
      ``per_symbol[*].risk_pct`` is consistent.

    The class also exposes ``compare`` for trade-flow ↔ broker drift audit;
    it does not touch any I/O surface.
    """

    @staticmethod
    def from_position_lifecycle(
        lifecycle: PositionLifecycle,
        *,
        account_equity: Decimal,
        snapshot_at: datetime,
    ) -> PortfolioRiskSnapshot:
        if account_equity <= Decimal("0"):
            raise ValueError(
                "PortfolioRiskAggregator.from_position_lifecycle requires "
                f"account_equity > 0; got {account_equity}"
            )
        risk = lifecycle.get_portfolio_concurrent_risk()
        per_symbol: dict[str, PortfolioRiskSymbolRow] = {}
        for symbol in sorted(risk.per_symbol):
            row = risk.per_symbol[symbol]
            per_symbol[symbol] = PortfolioRiskSymbolRow(
                symbol=symbol,
                qty=row.remaining_quantity,
                risk_dollars=row.risk_dollars,
                risk_pct=(
                    row.risk_dollars / account_equity * Decimal("100")
                    if account_equity > Decimal("0")
                    else Decimal("0")
                ),
                open_leg_count=row.open_leg_count,
            )
        total_pct = (
            risk.total_risk_dollars / account_equity * Decimal("100")
        )
        return PortfolioRiskSnapshot(
            account_equity=account_equity,
            total_risk_dollars=risk.total_risk_dollars,
            total_concurrent_risk_pct=total_pct,
            open_position_count=risk.open_position_count,
            open_leg_count=risk.open_leg_count,
            per_symbol=per_symbol,
            source="position_lifecycle",
            snapshot_at=snapshot_at,
        )

    @staticmethod
    def from_portfolio_summary(
        summary: PortfolioSummary,
        *,
        account_equity: Decimal,
        snapshot_at: datetime | None = None,
    ) -> PortfolioRiskSnapshot:
        if account_equity <= Decimal("0"):
            raise ValueError(
                "PortfolioRiskAggregator.from_portfolio_summary requires "
                f"account_equity > 0; got {account_equity}"
            )
        per_symbol: dict[str, PortfolioRiskSymbolRow] = {}
        for symbol in sorted(summary.per_symbol):
            broker_row = summary.per_symbol[symbol]
            row_qty = (
                broker_row.qty
                if broker_row.side != PositionSide.FLAT
                else Decimal("0")
            )
            per_symbol[symbol] = PortfolioRiskSymbolRow(
                symbol=symbol,
                qty=row_qty,
                risk_dollars=broker_row.risk_dollars,
                risk_pct=broker_row.risk_dollars / account_equity * Decimal("100"),
                open_leg_count=broker_row.open_leg_count,
                unrealized_pnl=broker_row.unrealized_pnl,
                realized_pnl=broker_row.realized_pnl,
            )
        total_pct = summary.total_risk_dollars / account_equity * Decimal("100")
        # open_leg_count = sum of per-symbol open_leg_count (broker tracks
        # leg-level state per symbol; the broker's ``open_position_count``
        # already discounts FLAT rows so we mirror it here).
        leg_total = sum(
            (row.open_leg_count for row in per_symbol.values()),
            0,
        )
        resolved_at = snapshot_at if snapshot_at is not None else summary.snapshot_at
        return PortfolioRiskSnapshot(
            account_equity=account_equity,
            total_risk_dollars=summary.total_risk_dollars,
            total_concurrent_risk_pct=total_pct,
            open_position_count=summary.open_position_count,
            open_leg_count=leg_total,
            per_symbol=per_symbol,
            source="broker_portfolio_summary",
            snapshot_at=resolved_at,
            total_unrealized_pnl=summary.total_unrealized_pnl,
            total_realized_pnl=summary.total_realized_pnl,
        )

    @staticmethod
    def compare(
        trade_flow: PortfolioRiskSnapshot,
        broker: PortfolioRiskSnapshot,
    ) -> PortfolioRiskComparison:
        """Pure comparison; returns deltas and a match flag.

        The two snapshots must share the same ``account_equity`` — the
        method raises ``ValueError`` otherwise so callers cannot
        accidentally compare snapshots taken at different equity points.
        ``matches`` is ``True`` iff both totals and every per-symbol row
        agree to the last Decimal digit.
        """
        if trade_flow.account_equity != broker.account_equity:
            raise ValueError(
                "PortfolioRiskAggregator.compare requires equal account_equity; "
                f"trade_flow={trade_flow.account_equity} broker={broker.account_equity}"
            )
        if trade_flow.source != "position_lifecycle":
            raise ValueError(
                "compare expects trade_flow.source == 'position_lifecycle'; got "
                f"{trade_flow.source!r}"
            )
        if broker.source != "broker_portfolio_summary":
            raise ValueError(
                "compare expects broker.source == 'broker_portfolio_summary'; got "
                f"{broker.source!r}"
            )

        all_symbols = sorted(set(trade_flow.per_symbol) | set(broker.per_symbol))
        per_symbol_deltas: dict[str, Decimal] = {}
        for symbol in all_symbols:
            tf_row = trade_flow.symbol_row(symbol)
            bk_row = broker.symbol_row(symbol)
            tf_dollars = tf_row.risk_dollars if tf_row is not None else Decimal("0")
            bk_dollars = bk_row.risk_dollars if bk_row is not None else Decimal("0")
            per_symbol_deltas[symbol] = tf_dollars - bk_dollars

        risk_dollars_delta = (
            trade_flow.total_risk_dollars - broker.total_risk_dollars
        )
        risk_pct_delta = (
            trade_flow.total_concurrent_risk_pct
            - broker.total_concurrent_risk_pct
        )
        matches = (
            risk_dollars_delta == Decimal("0")
            and all(delta == Decimal("0") for delta in per_symbol_deltas.values())
        )
        return PortfolioRiskComparison(
            trade_flow=trade_flow,
            broker=broker,
            risk_dollars_delta=risk_dollars_delta,
            risk_pct_delta=risk_pct_delta,
            per_symbol_deltas=per_symbol_deltas,
            matches=matches,
        )


__all__ = [
    "PortfolioRiskAggregator",
    "PortfolioRiskComparison",
    "PortfolioRiskSnapshot",
    "PortfolioRiskSymbolRow",
]
