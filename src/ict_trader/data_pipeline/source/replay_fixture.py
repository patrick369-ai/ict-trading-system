"""Local deterministic replay candle fixture source."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal
from pathlib import Path
from uuid import NAMESPACE_URL, uuid5

from pydantic import (
    BaseModel,
    ConfigDict,
    Field,
    ValidationError,
    field_validator,
    model_validator,
)

from ..models import Candle, CandleSeries, OHLCVQuery, Timeframe
from .base import DataSourceDataError


class ReplayFixtureSourceError(DataSourceDataError):
    """Raised when a local replay fixture source cannot hydrate candles."""


class ReplayFixtureScenarioNotFoundError(ReplayFixtureSourceError):
    """Raised when a requested replay scenario is absent from the fixture source."""


@dataclass(frozen=True)
class ReplayCandleFixture:
    """Hydrated candle fixture for one deterministic replay scenario."""

    source_id: str
    source_path: Path
    scenario_id: str
    as_of: datetime
    data_watermark: datetime
    series: CandleSeries


class LocalReplayCandleFixtureSource:
    """Read-only ``DataSource`` backed by a versioned local JSON fixture file."""

    def __init__(self, path: Path | str, *, scenario_id: str | None = None) -> None:
        self.path = Path(path)
        self.scenario_id = scenario_id
        self._fixture_file = _load_fixture_file(self.path)

    @property
    def source_id(self) -> str:
        return self._fixture_file.source_id

    @property
    def scenario_ids(self) -> tuple[str, ...]:
        return tuple(scenario.scenario_id for scenario in self._fixture_file.scenarios)

    def for_scenario(self, scenario_id: str) -> LocalReplayCandleFixtureSource:
        return LocalReplayCandleFixtureSource(self.path, scenario_id=scenario_id)

    def load_fixture(self, scenario_id: str | None = None) -> ReplayCandleFixture:
        scenario = self._scenario(scenario_id)
        series_id = uuid5(
            NAMESPACE_URL,
            ":".join(
                [
                    self.source_id,
                    scenario.scenario_id,
                    scenario.symbol,
                    scenario.timeframe.value,
                ]
            ),
        )
        candles = tuple(
            Candle(
                symbol=scenario.symbol,
                timeframe=scenario.timeframe,
                ts_utc=row.ts_utc,
                open=row.open,
                high=row.high,
                low=row.low,
                close=row.close,
                volume=row.volume,
                source=f"replay_fixture:{self.source_id}:{scenario.scenario_id}",
                is_closed=row.is_closed,
                raw={
                    "fixture_source_id": self.source_id,
                    "scenario_id": scenario.scenario_id,
                    "row_index": idx,
                },
            )
            for idx, row in enumerate(scenario.candles)
        )
        series = CandleSeries(
            id=series_id,
            source_id=f"{self.source_id}:{scenario.scenario_id}",
            symbol=scenario.symbol,
            timeframe=scenario.timeframe,
            candles=candles,
        )
        return ReplayCandleFixture(
            source_id=self.source_id,
            source_path=self.path,
            scenario_id=scenario.scenario_id,
            as_of=scenario.as_of,
            data_watermark=scenario.data_watermark,
            series=series,
        )

    async def get_historical_ohlcv(self, query: OHLCVQuery) -> list[Candle]:
        fixture = self.load_fixture()
        series = fixture.series
        if query.symbol != series.symbol:
            raise ReplayFixtureSourceError(
                f"scenario {fixture.scenario_id!r} symbol {series.symbol!r} "
                f"does not match query symbol {query.symbol!r}"
            )
        if query.timeframe != series.timeframe:
            raise ReplayFixtureSourceError(
                f"scenario {fixture.scenario_id!r} timeframe {series.timeframe.value!r} "
                f"does not match query timeframe {query.timeframe.value!r}"
            )
        candles = list(series.candles)
        if query.end_utc is not None:
            candles = [candle for candle in candles if candle.ts_utc <= query.end_utc]
        if query.count < len(candles):
            candles = candles[-query.count :]
        return candles

    def subscribe_realtime(self, symbol: str, timeframe: Timeframe) -> AsyncIterator[Candle]:
        raise ReplayFixtureSourceError("local replay fixture source is historical-only")

    def _scenario(self, scenario_id: str | None) -> _ReplayFixtureScenario:
        requested = scenario_id or self.scenario_id
        if requested is None:
            if len(self._fixture_file.scenarios) != 1:
                raise ReplayFixtureScenarioNotFoundError(
                    "scenario_id is required when fixture source contains multiple scenarios"
                )
            return self._fixture_file.scenarios[0]

        for scenario in self._fixture_file.scenarios:
            if scenario.scenario_id == requested:
                return scenario
        raise ReplayFixtureScenarioNotFoundError(
            f"scenario {requested!r} not found in {self.path}"
        )


class _ReplayCandleRow(BaseModel):
    model_config = ConfigDict(frozen=True)

    ts_utc: datetime
    open: Decimal
    high: Decimal
    low: Decimal
    close: Decimal
    volume: Decimal = Decimal(0)
    is_closed: bool = True

    @field_validator("ts_utc")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("replay candle timestamp must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_ohlc(self) -> _ReplayCandleRow:
        if self.high < max(self.open, self.close, self.low):
            raise ValueError("replay candle high must be >= open/low/close")
        if self.low > min(self.open, self.close, self.high):
            raise ValueError("replay candle low must be <= open/high/close")
        return self


class _ReplayFixtureScenario(BaseModel):
    model_config = ConfigDict(frozen=True)

    scenario_id: str
    symbol: str
    timeframe: Timeframe
    as_of: datetime
    data_watermark: datetime
    candles: tuple[_ReplayCandleRow, ...] = Field(min_length=1)

    @field_validator("as_of", "data_watermark")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("replay fixture datetimes must be timezone-aware")
        return value

    @model_validator(mode="after")
    def _validate_scenario(self) -> _ReplayFixtureScenario:
        previous_ts: datetime | None = None
        seen_ts: set[datetime] = set()
        for row in self.candles:
            if row.ts_utc in seen_ts:
                raise ValueError(
                    f"scenario {self.scenario_id!r} has duplicate candle timestamp "
                    f"{row.ts_utc}"
                )
            if previous_ts is not None and row.ts_utc < previous_ts:
                raise ValueError(f"scenario {self.scenario_id!r} candles must be sorted")
            seen_ts.add(row.ts_utc)
            previous_ts = row.ts_utc
        return self


class _ReplayFixtureFile(BaseModel):
    model_config = ConfigDict(frozen=True)

    version: int
    source_id: str
    scenarios: tuple[_ReplayFixtureScenario, ...] = Field(min_length=1)

    @model_validator(mode="after")
    def _validate_fixture_file(self) -> _ReplayFixtureFile:
        if self.version != 1:
            raise ValueError(f"unsupported replay fixture version {self.version}")
        scenario_ids = [scenario.scenario_id for scenario in self.scenarios]
        duplicates = sorted(
            scenario_id for scenario_id in set(scenario_ids) if scenario_ids.count(scenario_id) > 1
        )
        if duplicates:
            raise ValueError(f"duplicate replay scenario ids: {duplicates}")
        return self


def _load_fixture_file(path: Path) -> _ReplayFixtureFile:
    try:
        payload = json.loads(path.read_text(encoding="utf-8"))
    except OSError as exc:
        raise ReplayFixtureSourceError(f"cannot read replay fixture source {path}: {exc}") from exc
    except json.JSONDecodeError as exc:
        raise ReplayFixtureSourceError(f"invalid replay fixture JSON in {path}: {exc}") from exc

    if not isinstance(payload, dict):
        raise ReplayFixtureSourceError(f"replay fixture source {path} must contain a JSON object")

    try:
        return _ReplayFixtureFile.model_validate(payload)
    except ValidationError as exc:
        raise ReplayFixtureSourceError(f"invalid replay fixture source {path}: {exc}") from exc


__all__ = [
    "LocalReplayCandleFixtureSource",
    "ReplayCandleFixture",
    "ReplayFixtureScenarioNotFoundError",
    "ReplayFixtureSourceError",
]
