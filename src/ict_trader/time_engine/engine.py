"""TimeEngine v1 — config-driven killzone / macro / time-anchor evaluator.

`TimeEngine.evaluate(ts, instrument)` produces a per-bar `TimingContext`:
which killzone tier (if any) is active, which macro window (if any), the
NY Lunch blackout flag, and the timedelta from `ts` to the most-recent
prior NMO / TRUE_DAY_OPEN / RTH_OPEN anchor occurrence.

Patrick 弹性原则 (per `docs/m2/confluence_layer_contract.md` §2B.2):
the engine **never** hard-gates entry — it produces confluence input only.
None / dead zone / non-killzone is *information*, not a veto.

DST is handled by `zoneinfo.ZoneInfo("America/New_York")`; killzone times
are stored as wall-clock `time` objects and converted to absolute datetimes
at evaluate time. Tests cover spring-forward and fall-back transitions.
"""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import yaml

from .models import (
    AvoidWindow,
    InstrumentClass,
    IpdaLookbackConfig,
    KillzoneTier,
    KillzoneWindow,
    MacroWindow,
    TimeAnchor,
    TimingContext,
)

# Importance ordering — overlap resolution (e.g. London Close 10:00-12:00 ∩
# NY AM Index 08:30-11:30 → NY AM wins because importance=highest > medium).
_IMPORTANCE_RANK: dict[str, int] = {
    "lowest": 0,
    "low": 1,
    "medium": 2,
    "high": 3,
    "highest": 4,
}

# Anchor IDs used by the engine for time-anchor distance computation.
_ANCHOR_NMO = "NMO"
_ANCHOR_TDO = "TRUE_DAY_OPEN"
_ANCHOR_RTH = "RTH_OPEN"


class TimeEngineError(ValueError):
    """Raised on calendar-config or evaluate-input violations."""


@dataclass(frozen=True)
class AnchorPrices:
    """Optional price-anchor injection for `evaluate_with_prices`.

    Caller (orchestrator / replay loop) supplies the open price recorded at
    the most-recent NMO / TRUE_DAY_OPEN / RTH_OPEN anchor; the engine
    converts to ticks via `tick_size`. Missing anchors → None ticks-distance
    (degraded — NOT a fail-fast).
    """

    nmo_price: Decimal | None = None
    true_day_open_price: Decimal | None = None
    rth_open_price: Decimal | None = None
    tick_size: Decimal | None = None


class CalendarConfig:
    """In-memory calendar — validated on load, immutable thereafter."""

    __slots__ = (
        "_avoid_windows",
        "_default_class",
        "_instrument_classes",
        "_ipda",
        "_killzones",
        "_macros",
        "_time_anchors",
        "_tz",
    )

    def __init__(
        self,
        *,
        timezone: ZoneInfo,
        instrument_classes: Mapping[str, InstrumentClass],
        default_class: InstrumentClass,
        killzones: tuple[KillzoneWindow, ...],
        macros: tuple[MacroWindow, ...],
        avoid_windows: tuple[AvoidWindow, ...],
        time_anchors: tuple[TimeAnchor, ...],
        ipda: IpdaLookbackConfig,
    ) -> None:
        self._tz = timezone
        self._instrument_classes = dict(instrument_classes)
        self._default_class = default_class
        self._killzones = killzones
        self._macros = macros
        self._avoid_windows = avoid_windows
        self._time_anchors = time_anchors
        self._ipda = ipda

    @property
    def timezone(self) -> ZoneInfo:
        return self._tz

    @property
    def killzones(self) -> tuple[KillzoneWindow, ...]:
        return self._killzones

    @property
    def macros(self) -> tuple[MacroWindow, ...]:
        return self._macros

    @property
    def avoid_windows(self) -> tuple[AvoidWindow, ...]:
        return self._avoid_windows

    @property
    def time_anchors(self) -> tuple[TimeAnchor, ...]:
        return self._time_anchors

    @property
    def ipda(self) -> IpdaLookbackConfig:
        return self._ipda

    def classify_instrument(self, instrument: str) -> InstrumentClass:
        normalized = instrument.strip()
        if not normalized:
            raise TimeEngineError("instrument must be non-empty")
        return self._instrument_classes.get(normalized, self._default_class)

    @classmethod
    def from_yaml(cls, path: str | Path) -> CalendarConfig:
        yaml_path = Path(path)
        if not yaml_path.exists():
            raise TimeEngineError(f"calendar config not found: {yaml_path}")
        with yaml_path.open(encoding="utf-8") as fh:
            document = yaml.safe_load(fh)
        if not isinstance(document, Mapping):
            raise TimeEngineError(f"{yaml_path}: expected a mapping at top level")
        return cls.from_dict(document, source=str(yaml_path))

    @classmethod
    def from_dict(cls, document: Mapping[str, Any], *, source: str = "<dict>") -> CalendarConfig:
        tz_name = document.get("timezone", "America/New_York")
        if not isinstance(tz_name, str) or not tz_name.strip():
            raise TimeEngineError(f"{source}: timezone must be a non-empty string")
        tz = ZoneInfo(tz_name)

        ic_block = document.get("instrument_classes") or {}
        if not isinstance(ic_block, Mapping):
            raise TimeEngineError(f"{source}: instrument_classes must be a mapping")
        default_raw = ic_block.get("default", InstrumentClass.INDEX.value)
        try:
            default_class = InstrumentClass(default_raw)
        except ValueError as exc:
            raise TimeEngineError(
                f"{source}: instrument_classes.default invalid: {default_raw}",
            ) from exc
        classifications: dict[str, InstrumentClass] = {}
        raw_class_map = ic_block.get("classifications") or {}
        if not isinstance(raw_class_map, Mapping):
            raise TimeEngineError(
                f"{source}: instrument_classes.classifications must be a mapping",
            )
        for sym, ic_raw in raw_class_map.items():
            try:
                classifications[str(sym)] = InstrumentClass(ic_raw)
            except ValueError as exc:
                raise TimeEngineError(
                    f"{source}: instrument_classes.classifications[{sym}] invalid: {ic_raw}",
                ) from exc

        killzones = tuple(
            _parse_killzone(item, source=source) for item in document.get("killzones", [])
        )
        if not killzones:
            raise TimeEngineError(f"{source}: at least one killzone required")
        _check_unique_ids({k.id for k in killzones}, [k.id for k in killzones], source, "killzones")

        macros = tuple(_parse_macro(item, source=source) for item in document.get("macros", []))
        _check_unique_ids({m.id for m in macros}, [m.id for m in macros], source, "macros")

        avoid_windows = tuple(
            _parse_avoid_window(item, source=source) for item in document.get("avoid_windows", [])
        )
        _check_unique_ids(
            {a.id for a in avoid_windows}, [a.id for a in avoid_windows], source, "avoid_windows"
        )

        time_anchors = tuple(
            _parse_time_anchor(item, source=source) for item in document.get("time_anchors", [])
        )
        if not time_anchors:
            raise TimeEngineError(f"{source}: at least one time_anchor required")
        _check_unique_ids(
            {a.id for a in time_anchors}, [a.id for a in time_anchors], source, "time_anchors"
        )

        ipda_block = document.get("ipda") or {}
        if not isinstance(ipda_block, Mapping):
            raise TimeEngineError(f"{source}: ipda must be a mapping")
        try:
            ipda = IpdaLookbackConfig(
                default_lookback_trading_days=int(
                    ipda_block.get("default_lookback_trading_days", 20),
                ),
                cast_forward_max_days=int(ipda_block.get("cast_forward_max_days", 60)),
            )
        except (TypeError, ValueError) as exc:
            raise TimeEngineError(f"{source}: ipda block invalid: {exc}") from exc

        return cls(
            timezone=tz,
            instrument_classes=classifications,
            default_class=default_class,
            killzones=killzones,
            macros=macros,
            avoid_windows=avoid_windows,
            time_anchors=time_anchors,
            ipda=ipda,
        )


def _parse_time(value: Any, *, field: str, source: str) -> time:
    if isinstance(value, time):
        return value
    if isinstance(value, str):
        try:
            parts = value.split(":")
            if len(parts) == 2:
                hh, mm = (int(parts[0]), int(parts[1]))
                ss = 0
            elif len(parts) == 3:
                hh, mm, ss = (int(parts[0]), int(parts[1]), int(parts[2]))
            else:
                raise ValueError
            return time(hour=hh, minute=mm, second=ss)
        except (ValueError, TypeError) as exc:
            raise TimeEngineError(
                f"{source}: {field} not parseable as HH:MM[:SS]: {value}"
            ) from exc
    raise TimeEngineError(f"{source}: {field} must be HH:MM string, got {type(value).__name__}")


def _parse_killzone(item: Any, *, source: str) -> KillzoneWindow:
    if not isinstance(item, Mapping):
        raise TimeEngineError(f"{source}: killzone entry must be a mapping")
    return KillzoneWindow(
        id=str(item.get("id", "")),
        tier=KillzoneTier(item["tier"]),
        start_local=_parse_time(item.get("start"), field="killzone.start", source=source),
        end_local=_parse_time(item.get("end"), field="killzone.end", source=source),
        instrument_class=item.get("instrument_class", "all"),
        importance=item.get("importance", "medium"),
    )


def _parse_macro(item: Any, *, source: str) -> MacroWindow:
    if not isinstance(item, Mapping):
        raise TimeEngineError(f"{source}: macro entry must be a mapping")
    return MacroWindow(
        id=str(item.get("id", "")),
        start_local=_parse_time(item.get("start"), field="macro.start", source=source),
        end_local=_parse_time(item.get("end"), field="macro.end", source=source),
        instrument_class=item.get("instrument_class", "all"),
        importance=item.get("importance", "medium"),
    )


def _parse_avoid_window(item: Any, *, source: str) -> AvoidWindow:
    if not isinstance(item, Mapping):
        raise TimeEngineError(f"{source}: avoid_window entry must be a mapping")
    return AvoidWindow(
        id=str(item.get("id", "")),
        kind=item.get("kind", "lunch"),
        start_local=_parse_time(item.get("start"), field="avoid_window.start", source=source),
        end_local=_parse_time(item.get("end"), field="avoid_window.end", source=source),
    )


def _parse_time_anchor(item: Any, *, source: str) -> TimeAnchor:
    if not isinstance(item, Mapping):
        raise TimeEngineError(f"{source}: time_anchor entry must be a mapping")
    return TimeAnchor(
        id=str(item.get("id", "")),
        local_time=_parse_time(item.get("local_time"), field="anchor.local_time", source=source),
        weekday_only=bool(item.get("weekday_only", False)),
        instrument_class=item.get("instrument_class", "all"),
    )


def _check_unique_ids(seen: set[str], all_ids: list[str], source: str, label: str) -> None:
    if len(seen) != len(all_ids):
        dups = sorted({i for i in all_ids if all_ids.count(i) > 1})
        raise TimeEngineError(f"{source}: {label} duplicate ids: {dups}")


def _interval_contains(local_dt: datetime, start: time, end: time) -> bool:
    """Half-open [start, end) check on the local-time component.

    `start < end` → linear interval same day.
    `start > end` → wraps midnight, e.g. 19:00-21:00 wouldn't wrap; only
    relevant for hypothetical 22:00-02:00 windows. v1 supports both forms.
    """
    t = local_dt.timetz().replace(tzinfo=None)
    if start <= end:
        return start <= t < end
    # wraps midnight
    return t >= start or t < end


def _compatible(window_class: str, instrument_class: InstrumentClass) -> bool:
    if window_class == "all":
        return True
    return window_class == instrument_class.value


def _previous_anchor_dt(
    *,
    local_now: datetime,
    anchor_local: time,
    weekday_only: bool,
    tz: ZoneInfo,
) -> datetime | None:
    """Return tz-aware datetime of most-recent occurrence of `anchor_local`
    at-or-before `local_now` (or None if `weekday_only` and no eligible day
    in the past 7 days — should never happen but guards against pathological
    config).
    """
    candidate_date = local_now.date()
    candidate_naive = datetime.combine(candidate_date, anchor_local)
    candidate = candidate_naive.replace(tzinfo=tz)
    # Rewind by one day if anchor is in the future relative to local_now.
    if candidate > local_now:
        candidate_date = candidate_date - timedelta(days=1)
        candidate = datetime.combine(candidate_date, anchor_local).replace(tzinfo=tz)

    if weekday_only:
        for _ in range(8):
            if candidate.weekday() < 5:  # Mon-Fri
                return candidate
            candidate_date = candidate_date - timedelta(days=1)
            candidate = datetime.combine(candidate_date, anchor_local).replace(tzinfo=tz)
        return None

    return candidate


class TimeEngine:
    """Stateless evaluator over `CalendarConfig`. Pure compute, no I/O.

    Construction:
        engine = TimeEngine(CalendarConfig.from_yaml("config/calendar.yaml"))

    Evaluation:
        ctx = engine.evaluate(ts=datetime(..., tzinfo=UTC), instrument="MNQ")

    Determinism:
        Same `(ts, instrument)` → same `TimingContext`. No randomness, no
        hidden mutable state. Replay-safe.
    """

    def __init__(self, calendar: CalendarConfig) -> None:
        self._calendar = calendar

    @property
    def calendar(self) -> CalendarConfig:
        return self._calendar

    def evaluate(self, ts: datetime, instrument: str) -> TimingContext:
        """Evaluate timing context for a tz-aware ts and instrument symbol."""
        if ts.tzinfo is None or ts.utcoffset() is None:
            raise TimeEngineError("ts must be timezone-aware")

        instrument_class = self._calendar.classify_instrument(instrument)
        local_dt = ts.astimezone(self._calendar.timezone)

        kz = self._active_killzone(local_dt, instrument_class)
        macro = self._active_macro(local_dt, instrument_class)
        in_lunch = self._in_lunch_blackout(local_dt)

        anchor_distances = self._anchor_distances(ts, local_dt, instrument_class)

        flags = self._build_quality_flags(
            kz=kz,
            macro=macro,
            in_lunch=in_lunch,
            instrument_class=instrument_class,
        )

        return TimingContext(
            ts=ts,
            instrument=instrument.strip(),
            instrument_class=instrument_class,
            in_killzone=kz.tier if kz is not None else None,
            active_killzone_id=kz.id if kz is not None else None,
            in_macro=macro is not None,
            active_macro_id=macro.id if macro is not None else None,
            in_lunch_blackout=in_lunch,
            distance_to_nmo=anchor_distances.get(_ANCHOR_NMO),
            distance_to_true_day_open=anchor_distances.get(_ANCHOR_TDO),
            distance_to_rth_open=anchor_distances.get(_ANCHOR_RTH),
            ipda_lookback_trading_days=self._calendar.ipda.default_lookback_trading_days,
            quality_flags=flags,
        )

    def evaluate_with_prices(
        self,
        ts: datetime,
        instrument: str,
        *,
        current_price: Decimal,
        anchor_prices: AnchorPrices,
    ) -> TimingContext:
        """Same as `evaluate` but also fills price-anchor `*_ticks` fields.

        `tick_size` must be supplied via `anchor_prices.tick_size`. When an
        individual anchor price is None, the corresponding `*_ticks` field
        stays None (graceful-degrade — the engine does NOT fabricate a
        price). When tick_size <= 0, raises `TimeEngineError`.
        """
        if anchor_prices.tick_size is None or anchor_prices.tick_size <= 0:
            raise TimeEngineError(
                f"anchor_prices.tick_size must be a positive Decimal, got {anchor_prices.tick_size}",
            )

        base = self.evaluate(ts, instrument)
        tick_size = anchor_prices.tick_size

        nmo_ticks = _ticks_distance(current_price, anchor_prices.nmo_price, tick_size)
        tdo_ticks = _ticks_distance(current_price, anchor_prices.true_day_open_price, tick_size)
        rth_ticks = _ticks_distance(current_price, anchor_prices.rth_open_price, tick_size)

        # RTH ticks only meaningful for index-class instruments per RTH_OPEN
        # weekday_only + instrument_class=index in calendar.yaml; if engine
        # already returned None timedelta, force ticks to None too.
        if base.distance_to_rth_open is None:
            rth_ticks = None
        if base.distance_to_nmo is None:
            nmo_ticks = None
        if base.distance_to_true_day_open is None:
            tdo_ticks = None

        return base.model_copy(
            update={
                "distance_to_nmo_ticks": nmo_ticks,
                "distance_to_true_day_open_ticks": tdo_ticks,
                "distance_to_rth_open_ticks": rth_ticks,
            },
        )

    def _active_killzone(
        self,
        local_dt: datetime,
        instrument_class: InstrumentClass,
    ) -> KillzoneWindow | None:
        candidates = [
            kz
            for kz in self._calendar.killzones
            if _compatible(kz.instrument_class, instrument_class)
            and _interval_contains(local_dt, kz.start_local, kz.end_local)
        ]
        if not candidates:
            return None
        # Highest importance wins; deterministic tiebreak by id.
        candidates.sort(key=lambda kz: (-_IMPORTANCE_RANK[kz.importance], kz.id))
        return candidates[0]

    def _active_macro(
        self,
        local_dt: datetime,
        instrument_class: InstrumentClass,
    ) -> MacroWindow | None:
        candidates = [
            m
            for m in self._calendar.macros
            if _compatible(m.instrument_class, instrument_class)
            and _interval_contains(local_dt, m.start_local, m.end_local)
        ]
        if not candidates:
            return None
        candidates.sort(key=lambda m: (-_IMPORTANCE_RANK[m.importance], m.id))
        return candidates[0]

    def _in_lunch_blackout(self, local_dt: datetime) -> bool:
        return any(
            aw.kind == "lunch" and _interval_contains(local_dt, aw.start_local, aw.end_local)
            for aw in self._calendar.avoid_windows
        )

    def _anchor_distances(
        self,
        ts: datetime,
        local_dt: datetime,
        instrument_class: InstrumentClass,
    ) -> dict[str, timedelta | None]:
        out: dict[str, timedelta | None] = {}
        tz = self._calendar.timezone
        for anchor in self._calendar.time_anchors:
            if not _compatible(anchor.instrument_class, instrument_class):
                out[anchor.id] = None
                continue
            prev_local = _previous_anchor_dt(
                local_now=local_dt,
                anchor_local=anchor.local_time,
                weekday_only=anchor.weekday_only,
                tz=tz,
            )
            if prev_local is None:
                out[anchor.id] = None
                continue
            out[anchor.id] = ts - prev_local.astimezone(ts.tzinfo)
        return out

    def _build_quality_flags(
        self,
        *,
        kz: KillzoneWindow | None,
        macro: MacroWindow | None,
        in_lunch: bool,
        instrument_class: InstrumentClass,
    ) -> list[str]:
        flags: list[str] = []
        if kz is not None:
            flags.append(f"kz_{kz.tier.value}")
            flags.append(f"kz_id_{kz.id}")
        else:
            flags.append("kz_dead_zone")
        if macro is not None:
            flags.append("in_macro")
            flags.append(f"macro_id_{macro.id}")
        if in_lunch:
            flags.append("lunch_blackout")
        flags.append(f"instrument_class_{instrument_class.value}")
        flags.sort()
        return flags


def _ticks_distance(
    current_price: Decimal,
    anchor_price: Decimal | None,
    tick_size: Decimal,
) -> Decimal | None:
    if anchor_price is None:
        return None
    raw = abs(current_price - anchor_price) / tick_size
    return raw.quantize(Decimal("0.0001"))


def _today_at_local(d: date, t: time, tz: ZoneInfo) -> datetime:
    """Local wall-clock helper — kept for potential future use; no-op today."""
    return datetime.combine(d, t).replace(tzinfo=tz)


__all__ = [
    "AnchorPrices",
    "CalendarConfig",
    "TimeEngine",
    "TimeEngineError",
]
