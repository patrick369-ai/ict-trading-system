"""End-to-end pipeline test — replay vs ``LocalHistoricalCandleSource`` equivalence.

Per INN-181 DoD bullet "integration test: replay vs live 同 pipeline 跑通
(MNQ 5m 200 bar fixture)" + ``broker_adapter_scope_v1.md`` §1.3.8 same-source
invariant. The test:

1. Generates a deterministic 200-bar MNQ 5m series in memory.
2. Imports it via ``replay-import`` into a SQLite-backed
   ``MarketDataCandlesRepo`` (the same repo the production CLI uses;
   storage spec §7.1 accepts SQLite for unit / integration without a
   live PG).
3. Builds a :class:`RecordedLiveCandleSource` and a
   :class:`LocalHistoricalCandleSource` over the same series.
4. Drives both through the existing
   ``async_m1_closed_bar_inputs_from_source_steps`` adapter and asserts
   the per-bar :class:`M1ClosedBarInput` envelopes are byte-identical
   for every field that defines runner contract semantics.

A real ``M1BarDrivenRunner`` instantiation is heavy (it pulls
``setup_engine`` + ``flow`` + ``execution_engine`` etc.); same-pipeline
equivalence at the :class:`M1ClosedBarInput` boundary is sufficient to
prove "consumer-agnostic" because the runner consumes only that
envelope.
"""

from __future__ import annotations

from collections.abc import AsyncIterator
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from uuid import uuid4

import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import (
    AsyncSession,
    async_sessionmaker,
    create_async_engine,
)

from ict_trader.cli.import_tool import run_replay_import_async
from ict_trader.data_pipeline.capture import (
    RecordedLiveCaptureRow,
    write_capture_jsonl,
)
from ict_trader.data_pipeline.models import Candle, CandleSeries, Timeframe
from ict_trader.data_pipeline.recorded_live_source import (
    AsFastAsPossiblePacing,
    RecordedLiveCandleSource,
    RecordedLiveReplayConfig,
)
from ict_trader.data_pipeline.source.local_historical import LocalHistoricalBarStream
from ict_trader.replay.closed_bar_adapter import (
    async_m1_closed_bar_inputs_from_source_steps,
    m1_closed_bar_inputs_from_source_steps,
)
from ict_trader.storage.models import Base
from ict_trader.storage.repositories import AuditLogRepo, MarketDataCandlesRepo

# ---------------------------------------------------------------------------
# Fixture: 200-bar MNQ 5m deterministic synthetic series
# ---------------------------------------------------------------------------


SOURCE_ID = "mnq_06_26_5m_recorded_live_v1"
SYMBOL = "MNQ 06-26"


def _build_mnq_5m_200_bars() -> list[RecordedLiveCaptureRow]:
    """Deterministic 200-bar MNQ 5m capture rows for INN-181 acceptance."""

    base = datetime(2026, 3, 20, 13, 30, tzinfo=UTC)
    rows: list[RecordedLiveCaptureRow] = []
    price = Decimal("20000.00")
    for i in range(200):
        ts = base + timedelta(minutes=5 * i)
        # zig-zag price walk that always satisfies OHLC sanity
        delta = Decimal(str(((i % 7) - 3) * 0.25))
        open_p = price + delta
        close_p = open_p + Decimal("1.5")
        high_p = max(open_p, close_p) + Decimal("2.5")
        low_p = min(open_p, close_p) - Decimal("2.5")
        rows.append(
            RecordedLiveCaptureRow(
                symbol=SYMBOL,
                timeframe=Timeframe.M5,
                ts_utc=ts,
                open=open_p,
                high=high_p,
                low=low_p,
                close=close_p,
                volume=Decimal("1500"),
                is_closed=True,
                sequence_number=i,
                source_id=SOURCE_ID,
            )
        )
        price = close_p
    return rows


def _capture_rows_to_candles(
    rows: list[RecordedLiveCaptureRow],
) -> list[Candle]:
    return [
        Candle(
            symbol=r.symbol,
            timeframe=r.timeframe,
            ts_utc=r.ts_utc,
            open=r.open,
            high=r.high,
            low=r.low,
            close=r.close,
            volume=r.volume if r.volume is not None else Decimal(0),
            is_closed=True,
            source=f"local_historical:{SOURCE_ID}",
        )
        for r in rows
    ]


# ---------------------------------------------------------------------------
# SQLite session fixture (no docker)
# ---------------------------------------------------------------------------


@pytest_asyncio.fixture
async def sqlite_session() -> AsyncIterator[AsyncSession]:
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", future=True
    )
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    factory = async_sessionmaker(bind=engine, expire_on_commit=False)
    try:
        async with factory() as sess:
            yield sess
    finally:
        await engine.dispose()


# ---------------------------------------------------------------------------
# The acceptance test
# ---------------------------------------------------------------------------


@pytest.mark.asyncio
async def test_recorded_live_replay_matches_local_historical_pipeline(
    tmp_path: Path,
    sqlite_session: AsyncSession,
) -> None:
    """RL2 import + RL3 replay produces identical M1ClosedBarInput stream
    to ``LocalHistoricalBarStream`` for the same 200-bar MNQ 5m fixture."""

    rows = _build_mnq_5m_200_bars()

    # 1. Write JSONL capture file under the fixture directory and import
    fixture_dir = tmp_path / "fixture"
    fixture_dir.mkdir()
    write_capture_jsonl(rows, fixture_dir / "mnq_5m.jsonl")

    candles_repo = MarketDataCandlesRepo(sqlite_session)
    audit_repo = AuditLogRepo(sqlite_session)

    report = await run_replay_import_async(
        fixture_dir=fixture_dir,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    await sqlite_session.commit()
    assert report.exit_code == 0, report.error
    assert report.total_inserted == 200
    assert report.total_skipped == 0
    assert report.total_conflicts == 0

    # 2. Build RecordedLiveCandleSource over the imported PG-backed slice.
    cfg = RecordedLiveReplayConfig(
        source_id=SOURCE_ID,
        symbol=SYMBOL,
        timeframe=Timeframe.M5,
        start_ts=rows[0].ts_utc,
        end_ts=rows[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    recorded_source = RecordedLiveCandleSource(
        config=cfg, candles_repo=candles_repo
    )

    # 3. Build LocalHistoricalBarStream over the same series for parity.
    candles = _capture_rows_to_candles(rows)
    series = CandleSeries(
        id=uuid4(),
        source_id=f"local_historical:{SOURCE_ID}",
        symbol=SYMBOL,
        timeframe=Timeframe.M5,
        candles=tuple(candles),
    )
    final_watermark = candles[-1].ts_utc
    local_stream = LocalHistoricalBarStream(
        source_id=f"local_historical:{SOURCE_ID}",
        source_path=None,
        dataset_id=f"local_historical:{SOURCE_ID}",
        as_of=candles[-1].ts_utc + timedelta(minutes=5),
        final_data_watermark=final_watermark,
        series=series,
    )

    # 4. Drive both through the closed_bar_adapter — same pipeline.
    recorded_inputs = []
    async for step in async_m1_closed_bar_inputs_from_source_steps(
        recorded_source.iter_closed_bar_steps()
    ):
        recorded_inputs.append(step)

    local_inputs = list(
        m1_closed_bar_inputs_from_source_steps(local_stream.iter_closed_bar_steps())
    )

    assert len(recorded_inputs) == 200
    assert len(local_inputs) == 200

    for rec, loc in zip(recorded_inputs, local_inputs, strict=True):
        # The M1ClosedBarInput envelope is the runner contract
        assert rec.sequence == loc.sequence
        assert rec.candle.symbol == loc.candle.symbol
        assert rec.candle.timeframe == loc.candle.timeframe
        assert rec.candle.ts_utc == loc.candle.ts_utc
        assert rec.candle.open == loc.candle.open
        assert rec.candle.high == loc.candle.high
        assert rec.candle.low == loc.candle.low
        assert rec.candle.close == loc.candle.close
        assert rec.candle.volume == loc.candle.volume
        assert rec.candle.is_closed == loc.candle.is_closed
        assert rec.data_watermark == loc.data_watermark
        assert rec.as_of == loc.as_of


@pytest.mark.asyncio
async def test_recorded_live_idempotent_reimport_produces_no_duplicates(
    tmp_path: Path,
    sqlite_session: AsyncSession,
) -> None:
    """Second import of the same MNQ 5m 200-bar fixture must skip everything."""

    rows = _build_mnq_5m_200_bars()
    fixture_dir = tmp_path / "fixture"
    fixture_dir.mkdir()
    write_capture_jsonl(rows, fixture_dir / "mnq_5m.jsonl")

    candles_repo = MarketDataCandlesRepo(sqlite_session)
    audit_repo = AuditLogRepo(sqlite_session)

    first = await run_replay_import_async(
        fixture_dir=fixture_dir,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    await sqlite_session.commit()
    assert first.total_inserted == 200

    second = await run_replay_import_async(
        fixture_dir=fixture_dir,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    await sqlite_session.commit()
    assert second.exit_code == 0
    assert second.total_inserted == 0
    assert second.total_skipped == 200

    # Total rows stayed at 200
    fetched = await candles_repo.fetch_range(
        symbol=SYMBOL,
        timeframe=Timeframe.M5,
        start=rows[0].ts_utc,
        end=rows[-1].ts_utc + timedelta(microseconds=1),
        source_id=SOURCE_ID,
    )
    assert len(fetched) == 200


@pytest.mark.asyncio
async def test_recorded_live_replay_yields_200_bars_in_ts_order(
    tmp_path: Path,
    sqlite_session: AsyncSession,
) -> None:
    """RL3 replay sees PG rows in ``ts_utc ASC`` order regardless of insert order."""

    rows = _build_mnq_5m_200_bars()
    fixture_dir = tmp_path / "fixture"
    fixture_dir.mkdir()
    write_capture_jsonl(rows, fixture_dir / "mnq_5m.jsonl")

    candles_repo = MarketDataCandlesRepo(sqlite_session)
    audit_repo = AuditLogRepo(sqlite_session)

    await run_replay_import_async(
        fixture_dir=fixture_dir,
        candles_repo=candles_repo,
        audit_repo=audit_repo,
    )
    await sqlite_session.commit()

    cfg = RecordedLiveReplayConfig(
        source_id=SOURCE_ID,
        symbol=SYMBOL,
        timeframe=Timeframe.M5,
        start_ts=rows[0].ts_utc,
        end_ts=rows[-1].ts_utc,
        pacing=AsFastAsPossiblePacing(),
    )
    src = RecordedLiveCandleSource(config=cfg, candles_repo=candles_repo)
    seen_ts: list[datetime] = []
    async for step in src.iter_closed_bar_steps():
        seen_ts.append(step.candle.ts_utc)
    assert seen_ts == sorted(seen_ts)
    assert len(seen_ts) == 200
