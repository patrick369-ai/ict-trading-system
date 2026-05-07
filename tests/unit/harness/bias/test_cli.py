"""CLI smoke tests for ``python -m tests.harness.bias.runner``.

We run the CLI in-process via :func:`tests.harness.bias.runner.main` so the
exit code can be asserted without spawning a subprocess. The fixture set
points at the example fixture under ``tests/fixtures/bias/daily/`` so the
CLI exercise is end-to-end (registry → DailyBiasEngine via recorded LLM).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from tests.harness.bias.runner import main

_REPO_ROOT = Path(__file__).resolve().parents[4]
_EXAMPLE_FIXTURE_ROOT = _REPO_ROOT / "tests" / "fixtures" / "bias"


@pytest.fixture
def _has_example_fixture() -> bool:
    return (_EXAMPLE_FIXTURE_ROOT / "daily" / "example_happy_t1_trend_bullish").is_dir()


def test_cli_rejects_unknown_engine(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "--engine",
                "totally_unknown_engine",
                "--fixture-dir",
                str(tmp_path),
            ]
        )
    assert "Unknown engine" in str(exc.value) or exc.value.code == 2


def test_cli_rejects_threshold_out_of_range(tmp_path: Path) -> None:
    with pytest.raises(SystemExit) as exc:
        main(
            [
                "--engine",
                "daily",
                "--fixture-dir",
                str(tmp_path),
                "--threshold",
                "1.5",
            ]
        )
    msg = str(exc.value)
    assert "threshold" in msg or exc.value.code != 0


def test_cli_runs_daily_against_example_fixture(
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    _has_example_fixture: bool,
) -> None:
    if not _has_example_fixture:
        pytest.skip("example fixture not present; CLI smoke needs the canonical sample")

    report_out = tmp_path / "report.json"
    rc = main(
        [
            "--engine",
            "daily",
            "--fixture-dir",
            str(_EXAMPLE_FIXTURE_ROOT),
            "--report-out",
            str(report_out),
        ]
    )
    captured = capsys.readouterr()
    assert report_out.exists()
    report = json.loads(report_out.read_text(encoding="utf-8"))
    assert report["harness_version"] == "v0.1"
    assert "daily" in report["engines"]
    daily = report["engines"]["daily"]
    assert daily["fixture_count"] >= 1
    # Single example fixture is happy-path → accuracy 1.0 → exit 0
    assert rc == 0
    assert daily["accuracy_gate_passed"] is True
    # The summary line goes to stderr; the JSON goes to stdout.
    assert "OVERALL" in captured.err


def test_cli_zero_blockers_when_engine_is_empty(tmp_path: Path) -> None:
    (tmp_path / "daily").mkdir()
    rc = main(
        [
            "--engine",
            "daily",
            "--fixture-dir",
            str(tmp_path),
        ]
    )
    # Empty engine fixture set → accuracy 0/0 = 0 → gate fail → exit 1.
    # No fixture-load blockers, so exit is 1 not 2.
    assert rc == 1


# INN-186 §1.3 — smoke each registered engine end-to-end against its seed
# fixture so a future registry regression (renamed critical field, missing
# adapter, MarketNarrative schema drift, recorded_llm tier removal) fails
# CI rather than waiting for the v0.1+ 50-fixture corpus to surface it.
_SEED_FIXTURES: tuple[tuple[str, str], ...] = (
    ("weekly", "example_failsafe_insufficient_history"),
    ("session", "example_failsafe_prior_session_missing"),
    ("intraday", "example_failsafe_insufficient_history"),
    ("aggregator", "example_happy_default_window_daily_only"),
)


@pytest.mark.parametrize(("engine", "scenario"), _SEED_FIXTURES)
def test_cli_runs_seed_fixture_per_engine(
    tmp_path: Path,
    engine: str,
    scenario: str,
) -> None:
    if not (_EXAMPLE_FIXTURE_ROOT / engine / scenario).is_dir():
        pytest.skip(f"seed fixture {engine}/{scenario} not present")

    report_out = tmp_path / "report.json"
    rc = main(
        [
            "--engine",
            engine,
            "--fixture-dir",
            str(_EXAMPLE_FIXTURE_ROOT),
            "--report-out",
            str(report_out),
        ]
    )
    assert report_out.exists()
    report = json.loads(report_out.read_text(encoding="utf-8"))
    summary = report["engines"][engine]
    assert summary["fixture_count"] >= 1
    assert summary["accuracy_gate_passed"] is True
    assert rc == 0
