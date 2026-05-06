"""CLI sub-command stub tests."""

from __future__ import annotations

from datetime import date

import pytest

from ict_trader.backtest.cli import build_parser, make_default_config, run_cli


def test_parser_accepts_required_flags() -> None:
    parser = build_parser()
    namespace = parser.parse_args(
        [
            "fixture.parquet",
            "--start",
            "2025-01-01",
            "--end",
            "2025-12-31",
            "--instrument",
            "MNQ",
            "--output",
            "out/report.html",
        ]
    )
    assert namespace.instrument == "MNQ"
    assert namespace.start == "2025-01-01"
    assert str(namespace.output) == "out/report.html"


def test_make_default_config_round_trips_iso_dates() -> None:
    config = make_default_config(
        start="2025-01-01",
        end="2025-06-30",
        instrument="MNQ",
    )
    assert config.start_date == date(2025, 1, 1)
    assert config.end_date == date(2025, 6, 30)
    assert config.instrument == "MNQ"


def test_run_cli_raises_not_implemented_until_inn_lead_cli_lands() -> None:
    with pytest.raises(NotImplementedError, match="INN-LEAD-CLI"):
        run_cli(
            [
                "fixture.parquet",
                "--start",
                "2025-01-01",
                "--end",
                "2025-12-31",
                "--instrument",
                "MNQ",
            ]
        )
