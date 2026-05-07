"""Unit tests for :class:`JsonlCandleRangeFetcher`."""

from __future__ import annotations

import json
from datetime import UTC, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from textwrap import dedent

import pytest

from ict_trader.data_pipeline.jsonl_candle_fetcher import (
    JsonlCandleFixtureSummary,
    JsonlCandleRangeFetcher,
)
from ict_trader.data_pipeline.models import Timeframe


def _row(
    *,
    sequence: int,
    ts: datetime,
    symbol: str = "NQ 06-26",
    source_id: str = "local_historical_nq_06_26_1m_full_session",
) -> dict[str, object]:
    return {
        "symbol": symbol,
        "timeframe": "1m",
        "ts_utc": ts.isoformat().replace("+00:00", "Z"),
        "open": "24617.75",
        "high": "24620",
        "low": "24616",
        "close": "24617.25",
        "volume": "111",
        "is_closed": True,
        "sequence_number": sequence,
        "source_id": source_id,
    }


def _write_jsonl(path: Path, rows: list[dict[str, object]]) -> None:
    path.write_text(
        "\n".join(json.dumps(row, separators=(",", ":")) for row in rows) + "\n",
        encoding="utf-8",
    )


@pytest.fixture
def session_fixture(tmp_path: Path) -> Path:
    """Synthesize a 6-row JSONL fixture with one mid-file gap."""

    base = datetime(2026, 3, 19, 20, 59, tzinfo=UTC)
    rows = [
        _row(sequence=0, ts=base),
        _row(sequence=1, ts=base + timedelta(minutes=1)),
        # Gap (61 min)
        _row(sequence=2, ts=base + timedelta(minutes=62)),
        _row(sequence=3, ts=base + timedelta(minutes=63)),
        _row(sequence=4, ts=base + timedelta(minutes=64)),
        _row(sequence=5, ts=base + timedelta(minutes=65)),
    ]
    path = tmp_path / "nq_session.jsonl"
    _write_jsonl(path, rows)
    return path


def test_fetcher_loads_jsonl_rows(session_fixture: Path) -> None:
    fetcher = JsonlCandleRangeFetcher(session_fixture)

    assert len(fetcher.rows) == 6
    summary = fetcher.summary()
    assert isinstance(summary, JsonlCandleFixtureSummary)
    assert summary.symbol == "NQ 06-26"
    assert summary.timeframe is Timeframe.M1
    assert summary.source_id == "local_historical_nq_06_26_1m_full_session"
    assert summary.total_rows == 6


def test_fetcher_picks_longest_contiguous_segment(session_fixture: Path) -> None:
    fetcher = JsonlCandleRangeFetcher(session_fixture)
    summary = fetcher.summary()

    assert summary.longest_contiguous_count == 4
    assert summary.longest_contiguous_start == datetime(
        2026, 3, 19, 22, 1, tzinfo=UTC
    )
    assert summary.longest_contiguous_end == datetime(
        2026, 3, 19, 22, 4, tzinfo=UTC
    )


async def test_fetcher_fetch_range_filters_by_window(session_fixture: Path) -> None:
    fetcher = JsonlCandleRangeFetcher(session_fixture)
    start = datetime(2026, 3, 19, 22, 1, tzinfo=UTC)
    end = datetime(2026, 3, 19, 22, 4, tzinfo=UTC) + timedelta(microseconds=1)

    candles = await fetcher.fetch_range(
        symbol="NQ 06-26",
        timeframe=Timeframe.M1,
        start=start,
        end=end,
    )

    assert [c.ts_utc for c in candles] == [
        datetime(2026, 3, 19, 22, 1, tzinfo=UTC),
        datetime(2026, 3, 19, 22, 2, tzinfo=UTC),
        datetime(2026, 3, 19, 22, 3, tzinfo=UTC),
        datetime(2026, 3, 19, 22, 4, tzinfo=UTC),
    ]
    assert candles[0].open == Decimal("24617.75")
    assert candles[0].is_closed is True
    assert candles[0].source == "local_historical_nq_06_26_1m_full_session"
    assert candles[0].raw is not None
    assert candles[0].raw["capture_path"] == str(session_fixture)


async def test_fetcher_fetch_range_filters_mismatched_symbol(
    session_fixture: Path,
) -> None:
    fetcher = JsonlCandleRangeFetcher(session_fixture)
    start = datetime(2026, 3, 19, 22, 1, tzinfo=UTC)
    end = datetime(2026, 3, 19, 22, 5, tzinfo=UTC)

    other = await fetcher.fetch_range(
        symbol="ES 06-26",
        timeframe=Timeframe.M1,
        start=start,
        end=end,
    )
    assert other == []


def test_fetcher_rejects_empty_jsonl(tmp_path: Path) -> None:
    path = tmp_path / "empty.jsonl"
    path.write_text("", encoding="utf-8")
    with pytest.raises(ValueError, match="has no rows"):
        JsonlCandleRangeFetcher(path)


async def test_fetcher_handles_real_recorded_live_fixture() -> None:
    """Smoke test against the merged W4-fixture file (1381 NQ bars)."""

    fixture = Path("tests/fixtures/recorded_live/nq_06_26_full_session.jsonl")
    if not fixture.exists():
        pytest.skip(f"recorded-live fixture missing: {fixture}")
    fetcher = JsonlCandleRangeFetcher(fixture)
    summary = fetcher.summary()

    assert summary.total_rows == 1381
    assert summary.symbol == "NQ 06-26"
    assert summary.timeframe is Timeframe.M1
    assert summary.longest_contiguous_count >= 1300

    # Spot-check fetch_range over the longest contiguous slice
    start = summary.longest_contiguous_start
    end = start + timedelta(minutes=4)
    candles = await fetcher.fetch_range(
        symbol=summary.symbol,
        timeframe=summary.timeframe,
        start=start,
        end=end,
    )
    assert len(candles) == 4
    assert candles[0].ts_utc == start


def test_fixture_index_pin(session_fixture: Path) -> None:
    """Pin the textual format the fetcher expects (regression guard)."""

    text = session_fixture.read_text(encoding="utf-8")
    expected_first = dedent(
        """\
        {"symbol":"NQ 06-26","timeframe":"1m","ts_utc":"2026-03-19T20:59:00Z","open":"24617.75","high":"24620","low":"24616","close":"24617.25","volume":"111","is_closed":true,"sequence_number":0,"source_id":"local_historical_nq_06_26_1m_full_session"}
        """
    )
    assert text.startswith(expected_first.strip())
