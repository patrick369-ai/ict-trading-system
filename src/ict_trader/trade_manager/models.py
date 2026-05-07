"""M1 position and trade review contract models.

The module also exposes the M2 R3 portfolio aggregation surface
(``PositionLifecycle`` / ``PositionLifecycleEntry`` / ``PositionPortfolioConcurrentRisk``)
used by the Risk Engine multi-setup budget input + dead-man switch flatten
trigger. The aggregation is strict-pure: every entry pre-resolves
``point_value`` and ``stop_price`` so ``get_portfolio_concurrent_risk()`` is a
no-arg, deterministic call that can be replayed for the same input.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..market_structure.models import EntityRef
from ..order_engine.models import OrderSide


class PositionStatus(StrEnum):
    PLANNED = "planned"
    SUBMITTED = "submitted"
    OPEN = "open"
    PARTIAL = "partial"
    CLOSED = "closed"
    CANCELLED = "cancelled"
    INVALIDATED = "invalidated"


class PositionState(BaseModel):
    """Current replay/paper position state derived from an ``OrderIntent``."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    order_intent_id: UUID
    symbol: str
    status: PositionStatus
    opened_at: datetime | None = None
    closed_at: datetime | None = None
    avg_entry_price: Decimal | None = None
    realized_pnl: Decimal | None = None
    lifecycle_events: list[EntityRef] = Field(default_factory=list)

    @field_validator("opened_at", "closed_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime | None) -> datetime | None:
        if value is None:
            return None
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("PositionState datetime fields must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_state_payload(self) -> PositionState:
        if self.status in {
            PositionStatus.OPEN,
            PositionStatus.PARTIAL,
            PositionStatus.CLOSED,
        }:
            if self.opened_at is None:
                raise ValueError(f"{self.status.value} PositionState requires opened_at")
            if self.avg_entry_price is None:
                raise ValueError(f"{self.status.value} PositionState requires avg_entry_price")

        if self.status == PositionStatus.CLOSED and self.closed_at is None:
            raise ValueError("closed PositionState requires closed_at")

        if self.status in {PositionStatus.OPEN, PositionStatus.PARTIAL} and self.closed_at:
            raise ValueError(f"{self.status.value} PositionState cannot include closed_at")

        if (
            self.opened_at is not None
            and self.closed_at is not None
            and self.closed_at < self.opened_at
        ):
            raise ValueError("PositionState.closed_at cannot be before opened_at")
        return self


class TradeReview(BaseModel):
    """Minimal review skeleton with full M1 traceability."""

    model_config = ConfigDict(frozen=True)

    id: UUID = Field(default_factory=uuid4)
    position_state_id: UUID
    plan_id: UUID
    setup_decision_id: UUID
    candidate_id: UUID
    risk_decision_id: UUID
    order_intent_id: UUID
    reviewed_at: datetime
    plan_adherence: str
    setup_quality_notes: list[str] = Field(default_factory=list)
    execution_notes: list[str] = Field(default_factory=list)
    risk_notes: list[str] = Field(default_factory=list)
    lessons: list[str] = Field(default_factory=list)

    @field_validator("reviewed_at")
    @classmethod
    def _require_aware_reviewed_at(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("reviewed_at must be timezone-aware")
        return value

    @field_validator("plan_adherence")
    @classmethod
    def _require_plan_adherence_text(cls, value: str) -> str:
        if not value.strip():
            raise ValueError("plan_adherence must be a non-empty string")
        return value


class PositionLifecycleEntry(BaseModel):
    """One open / partial position contributing to portfolio concurrent risk.

    Each entry pins to one ``OrderIntent`` (entry / stop / qty / side) plus the
    ``PositionState`` it produced. The fields needed to compute concurrent risk
    are pre-resolved by the caller (Risk Engine integration / paper-run
    daemon) so ``risk_dollars`` and ``get_portfolio_concurrent_risk`` are pure
    no-arg lookups: ``abs(entry_price - stop_price) * remaining_quantity *
    point_value``. ``remaining_quantity = entry_filled_quantity -
    exit_filled_quantity`` and is required to be strictly positive — closed
    positions must be filtered out by the caller before constructing the
    snapshot.
    """

    model_config = ConfigDict(frozen=True)

    position_state_id: UUID
    order_intent_id: UUID
    symbol: str
    side: OrderSide
    entry_price: Decimal
    stop_price: Decimal
    entry_filled_quantity: Decimal
    exit_filled_quantity: Decimal = Decimal("0")
    point_value: Decimal

    @field_validator("symbol")
    @classmethod
    def _require_non_empty_symbol(cls, value: str) -> str:
        if not value or not value.strip():
            raise ValueError("PositionLifecycleEntry.symbol must be non-empty")
        return value

    @field_validator("entry_price", "stop_price")
    @classmethod
    def _require_finite_price(cls, value: Decimal) -> Decimal:
        if not value.is_finite():
            raise ValueError("PositionLifecycleEntry prices must be finite Decimals")
        return value

    @field_validator("entry_filled_quantity")
    @classmethod
    def _require_positive_entry_qty(cls, value: Decimal) -> Decimal:
        if value <= Decimal("0"):
            raise ValueError(
                "PositionLifecycleEntry.entry_filled_quantity must be > 0"
            )
        return value

    @field_validator("exit_filled_quantity")
    @classmethod
    def _require_non_negative_exit_qty(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PositionLifecycleEntry.exit_filled_quantity cannot be negative"
            )
        return value

    @field_validator("point_value")
    @classmethod
    def _require_positive_point_value(cls, value: Decimal) -> Decimal:
        if value <= Decimal("0"):
            raise ValueError("PositionLifecycleEntry.point_value must be > 0")
        return value

    @model_validator(mode="after")
    def _validate_quantities(self) -> PositionLifecycleEntry:
        if self.exit_filled_quantity > self.entry_filled_quantity:
            raise ValueError(
                "PositionLifecycleEntry.exit_filled_quantity cannot exceed "
                "entry_filled_quantity"
            )
        if self.exit_filled_quantity == self.entry_filled_quantity:
            raise ValueError(
                "PositionLifecycleEntry remaining_quantity must be > 0; the "
                "caller must filter out closed positions before snapshotting"
            )
        if self.entry_price == self.stop_price:
            raise ValueError(
                "PositionLifecycleEntry.entry_price cannot equal stop_price; "
                "risk_dollars would collapse to 0 — caller passed an invalid "
                "OrderIntent"
            )
        return self

    @property
    def remaining_quantity(self) -> Decimal:
        return self.entry_filled_quantity - self.exit_filled_quantity

    @property
    def risk_dollars(self) -> Decimal:
        """Worst-case dollar loss if the SL fires now: ``abs(entry - sl) * qty * point_value``."""
        return (
            abs(self.entry_price - self.stop_price)
            * self.remaining_quantity
            * self.point_value
        )


class PositionSymbolConcurrentRisk(BaseModel):
    """Per-symbol breakdown row inside ``PositionPortfolioConcurrentRisk``.

    Mirrors the shape of ``broker.PerSymbolPortfolio`` so a Risk Engine can
    consume both surfaces uniformly when feeding the multi-setup budget gate.
    """

    model_config = ConfigDict(frozen=True)

    symbol: str
    risk_dollars: Decimal
    remaining_quantity: Decimal
    open_leg_count: int

    @field_validator("risk_dollars", "remaining_quantity")
    @classmethod
    def _require_non_negative(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PositionSymbolConcurrentRisk values must be non-negative"
            )
        return value

    @field_validator("open_leg_count")
    @classmethod
    def _require_non_negative_count(cls, value: int) -> int:
        if value < 0:
            raise ValueError(
                "PositionSymbolConcurrentRisk.open_leg_count cannot be negative"
            )
        return value


class PositionPortfolioConcurrentRisk(BaseModel):
    """Aggregated portfolio concurrent risk view.

    Consumed by:
      * Risk Engine multi-setup budget — ``total_risk_dollars`` feeds
        ``R1AccountState.current_concurrent_risk_amount``.
      * Dead-man switch — ``open_position_count`` decides whether
        ``flatten_all`` has work to do.
      * Portfolio aggregator (R3) — provides the source-of-truth before
        cross-checking against ``broker.PortfolioSummary``.

    ``per_symbol`` is keyed by symbol with values guaranteed to match their
    ``symbol`` field. The mapping is sorted on construction for deterministic
    iteration / serialization.
    """

    model_config = ConfigDict(frozen=True)

    total_risk_dollars: Decimal
    open_leg_count: int
    open_position_count: int
    per_symbol: dict[str, PositionSymbolConcurrentRisk] = Field(default_factory=dict)

    @field_validator("total_risk_dollars")
    @classmethod
    def _require_non_negative_total(cls, value: Decimal) -> Decimal:
        if value < Decimal("0"):
            raise ValueError(
                "PositionPortfolioConcurrentRisk.total_risk_dollars cannot be negative"
            )
        return value

    @field_validator("open_leg_count", "open_position_count")
    @classmethod
    def _require_non_negative_count(cls, value: int) -> int:
        if value < 0:
            raise ValueError(
                "PositionPortfolioConcurrentRisk counts cannot be negative"
            )
        return value

    @model_validator(mode="after")
    def _validate_per_symbol(self) -> PositionPortfolioConcurrentRisk:
        for symbol, row in self.per_symbol.items():
            if row.symbol != symbol:
                raise ValueError(
                    f"PositionPortfolioConcurrentRisk.per_symbol key {symbol!r} "
                    f"does not match row.symbol {row.symbol!r}"
                )
        if self.open_position_count > self.open_leg_count:
            raise ValueError(
                "open_position_count cannot exceed open_leg_count"
            )
        return self

    def risk_pct_of(self, account_equity: Decimal) -> Decimal:
        """Return ``total_risk_dollars / account_equity * 100`` as Decimal."""
        if account_equity <= Decimal("0"):
            raise ValueError(
                f"account_equity must be > 0 to compute risk pct; got {account_equity}"
            )
        return self.total_risk_dollars / account_equity * Decimal("100")


class PositionLifecycle(BaseModel):
    """Snapshot of all open / partial positions at a deterministic moment.

    The snapshot is the trade-flow side counterpart to the broker's
    ``PortfolioSummary`` — it owns the same per-symbol breakdown but is
    derived from in-process ``PositionState`` + ``OrderIntent`` data rather
    than from a broker reconciliation pull. The Risk Engine R3 layer can
    cross-validate the two surfaces (broker vs. trade-flow) before sizing
    the next candidate; the dead-man switch consumes the same surface to
    decide whether ``flatten_all`` has work to do.

    The class is immutable. ``entries`` is held as a tuple to lock ordering
    and prevent accidental mutation; the constructor preserves caller-
    supplied order so callers driving deterministic replay can pass entries
    sorted by ``order_intent_id`` and the resulting structure round-trips
    losslessly.
    """

    model_config = ConfigDict(frozen=True)

    entries: tuple[PositionLifecycleEntry, ...] = ()

    @model_validator(mode="after")
    def _validate_entries(self) -> PositionLifecycle:
        seen_intents: set[UUID] = set()
        seen_states: set[UUID] = set()
        for entry in self.entries:
            if entry.order_intent_id in seen_intents:
                raise ValueError(
                    f"PositionLifecycle.entries contains duplicate order_intent_id "
                    f"{entry.order_intent_id}"
                )
            if entry.position_state_id in seen_states:
                raise ValueError(
                    f"PositionLifecycle.entries contains duplicate position_state_id "
                    f"{entry.position_state_id}"
                )
            seen_intents.add(entry.order_intent_id)
            seen_states.add(entry.position_state_id)
        return self

    @property
    def is_empty(self) -> bool:
        return len(self.entries) == 0

    def symbols(self) -> tuple[str, ...]:
        """Return the sorted unique symbols carried by this snapshot."""
        return tuple(sorted({entry.symbol for entry in self.entries}))

    def entries_for(self, symbol: str) -> tuple[PositionLifecycleEntry, ...]:
        """Return entries belonging to ``symbol`` in caller-supplied order."""
        return tuple(entry for entry in self.entries if entry.symbol == symbol)

    def get_portfolio_concurrent_risk(self) -> PositionPortfolioConcurrentRisk:
        """Compute total + per-symbol concurrent risk dollars. Pure function.

        Per-symbol risk = sum of ``entry.risk_dollars`` across the symbol's
        open legs; total = sum across symbols. ``open_position_count`` is the
        number of distinct symbols carrying non-zero risk; ``open_leg_count``
        is the total number of entries (legs). The returned mapping is sorted
        by symbol for deterministic iteration / hashing.
        """

        per_symbol_legs: dict[str, list[PositionLifecycleEntry]] = {}
        for entry in self.entries:
            per_symbol_legs.setdefault(entry.symbol, []).append(entry)

        per_symbol: dict[str, PositionSymbolConcurrentRisk] = {}
        total_risk = Decimal("0")
        for symbol in sorted(per_symbol_legs):
            legs = per_symbol_legs[symbol]
            symbol_risk = sum((leg.risk_dollars for leg in legs), Decimal("0"))
            symbol_qty = sum((leg.remaining_quantity for leg in legs), Decimal("0"))
            per_symbol[symbol] = PositionSymbolConcurrentRisk(
                symbol=symbol,
                risk_dollars=symbol_risk,
                remaining_quantity=symbol_qty,
                open_leg_count=len(legs),
            )
            total_risk += symbol_risk

        open_position_count = sum(
            1 for row in per_symbol.values() if row.risk_dollars > Decimal("0")
        )

        return PositionPortfolioConcurrentRisk(
            total_risk_dollars=total_risk,
            open_leg_count=len(self.entries),
            open_position_count=open_position_count,
            per_symbol=per_symbol,
        )

    @classmethod
    def from_entries(
        cls, entries: Mapping[UUID, PositionLifecycleEntry] | list[PositionLifecycleEntry] | tuple[PositionLifecycleEntry, ...],
    ) -> PositionLifecycle:
        """Build from a mapping or sequence; sequence ordering is preserved.

        Mapping input is sorted by key (``UUID``) so the resulting tuple is
        deterministic across runs. The validator still enforces uniqueness of
        ``order_intent_id`` and ``position_state_id`` after construction.
        """
        if isinstance(entries, Mapping):
            ordered = tuple(entries[k] for k in sorted(entries))
        else:
            ordered = tuple(entries)
        return cls(entries=ordered)


__all__ = [
    "PositionLifecycle",
    "PositionLifecycleEntry",
    "PositionPortfolioConcurrentRisk",
    "PositionState",
    "PositionStatus",
    "PositionSymbolConcurrentRisk",
    "TradeReview",
]
