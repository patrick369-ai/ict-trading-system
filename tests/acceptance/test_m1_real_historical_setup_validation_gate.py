"""Acceptance gate for real historical candle setup validation boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest

from tests.fixtures.m1_replay_data import (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
)

REPO_ROOT = Path(__file__).resolve().parents[2]
REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_nq_06_26_1m_realdata_slice.csv"
)

EXPECTED_AUDIT_STAGES = {
    "data",
    "snapshot",
    "plan",
    "setup",
    "risk",
    "order",
    "execution",
    "position",
    "review",
}


@pytest.mark.parametrize("setup", ("unicorn", "ote"))
def test_repo_fixture_setup_smoke_still_reaches_review(setup: str) -> None:
    completed = _run_cli("--setup", setup, "--compact")
    summary = _load_single_json_object(completed.stdout)

    assert summary["replay_source_kind"] == "fixture", "[data] expected repo fixture source"
    assert summary["snapshot_source"] == "fixture", "[snapshot] expected fixture snapshot source"
    assert summary["plan_source"] == "fixture", "[plan] expected fixture TradingPlan source"
    assert summary["failure_stage"] is None, "[review] fixture smoke must remain happy path"
    assert summary["skip_reason"] is None, "[review] fixture smoke must not hide a skip reason"
    assert summary["setup_decision_status"] == "confirmed", "[setup] setup must confirm"
    assert _is_uuid(summary["candidate_id"]), "[setup] candidate_id must be a UUID"
    assert summary["risk_status"] == "approved", "[risk] risk must approve"
    assert summary["order_status"] == "ready", "[order] order must be ready"
    assert summary["execution_status"] == "filled", "[execution] paper sim must fill"
    assert summary["position_status"] == "open", "[position] position must open"
    assert _is_uuid(summary["review_id"]), "[review] review_id must be a UUID"
    assert set(summary["audit_stage_statuses"]) == EXPECTED_AUDIT_STAGES
    assert all(status == "pass" for status in summary["audit_stage_statuses"].values())


@pytest.mark.parametrize("setup", ("unicorn", "ote"))
def test_repo_fixture_structured_plan_source_reaches_review(setup: str) -> None:
    completed = _run_cli("--setup", setup, "--plan-source", "structured", "--compact")
    summary = _load_single_json_object(completed.stdout)

    assert (
        summary["snapshot_source"] == "fixture"
    ), "[snapshot] fixture snapshot source remains explicit"
    assert summary["plan_source"] == "structured", "[plan] structured plan source must be explicit"
    assert (
        summary["plan_provider"] == "ict_trader.planning.DeterministicTradingPlanProvider"
    ), "[plan] deterministic public provider must be wired"
    assert (
        summary["plan_build_status"] == "accepted"
    ), "[plan] structured provider must accept fixture"
    assert summary["plan_rejection_reasons"] == [], "[plan] accepted plan must have no rejections"
    assert summary["failure_stage"] is None, "[review] structured fixture smoke must reach review"
    assert summary["setup_decision_status"] == "confirmed", "[setup] setup must confirm"
    assert _is_uuid(summary["candidate_id"]), "[setup] candidate_id must be a UUID"
    assert summary["risk_status"] == "approved", "[risk] risk must approve"
    assert summary["order_status"] == "ready", "[order] order must be ready"
    assert summary["execution_status"] == "filled", "[execution] paper sim must fill"
    assert summary["position_status"] == "open", "[position] position must open"
    assert _is_uuid(summary["review_id"]), "[review] review_id must be a UUID"


def test_real_historical_replay_hydrates_detector_snapshot_and_fails_closed_at_plan() -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_realdata_source_metadata(summary)
    assert (
        summary["snapshot_source"] == "detector"
    ), "[snapshot] default real-data source is detector"
    assert (
        summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    ), "[snapshot] detector-backed snapshot provider must be wired"
    assert summary["snapshot_source_id"] == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "none", "[plan] default real-data plan source is none"
    assert summary["plan_provider"] is None, "[plan] no manual TradingPlan provider is wired"
    assert summary["as_of"] is not None, "[snapshot] detector snapshot must expose as_of"
    assert summary["failure_stage"] == "plan", "[plan] expected fail-closed stage"
    assert summary["skip_reason"] == "[plan] TradingPlan is required"
    assert summary["setup_decision_status"] is None, "[setup] setup must not run without snapshot"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist without snapshot"
    assert summary["risk_status"] is None, "[risk] risk must not run without plan"
    assert summary["order_status"] is None, "[order] order must not run without plan"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"

    audit_statuses = summary["audit_stage_statuses"]
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] plan remains unavailable"
    assert summary["audit_stage_subject_statuses"]["data"] == "local_historical"
    assert summary["audit_stage_subject_statuses"]["snapshot"] == "ready"


def test_real_historical_replay_with_structured_plan_fails_closed_on_snapshot_evidence() -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--plan-source",
        "structured",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_realdata_source_metadata(summary)
    assert summary["snapshot_source"] == "detector", "[snapshot] real-data source is detector"
    assert (
        summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    ), "[snapshot] detector-backed snapshot provider must be wired"
    assert summary["plan_source"] == "structured", "[plan] structured source must be explicit"
    assert (
        summary["plan_provider"] == "ict_trader.planning.DeterministicTradingPlanProvider"
    ), "[plan] deterministic public provider must be wired"
    assert summary["plan_build_status"] == "rejected", "[plan] provider must reject missing DOL"
    assert summary["plan_rejection_reasons"] == [
        "MarketNarrative.draw_on_liquidity is required"
    ]
    assert summary["failure_stage"] == "plan", "[plan] expected fail-closed stage"
    assert summary["skip_reason"] == "[plan] MarketNarrative.draw_on_liquidity is required"
    assert (
        summary["setup_decision_status"] is None
    ), "[setup] setup must not run after rejected plan"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist after rejected plan"
    assert summary["risk_status"] is None, "[risk] risk must not run after rejected plan"
    assert summary["order_status"] is None, "[order] order must not run after rejected plan"

    audit_statuses = summary["audit_stage_statuses"]
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] rejected plan remains unavailable"


def test_real_historical_fixture_snapshot_fails_closed_at_missing_plan() -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--snapshot-source",
        "fixture",
        "--plan-source",
        "none",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_realdata_source_metadata(summary)
    assert summary["snapshot_source"] == "fixture", "[snapshot] snapshot source must be explicit"
    snapshot_provider = summary["snapshot_provider"]
    assert isinstance(snapshot_provider, str), "[snapshot] snapshot provider must be named"
    assert snapshot_provider.endswith(".build_snapshot")
    assert summary["snapshot_source_id"] == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "none", "[plan] plan source must be explicit"
    assert summary["plan_provider"] is None, "[plan] no TradingPlan provider is wired"
    assert summary["symbol"] == "NQ 06-26", "[snapshot] snapshot must reflect the real slice symbol"
    assert summary["failure_stage"] == "plan", "[plan] expected fail-closed stage"
    assert summary["skip_reason"] == "[plan] TradingPlan is required"
    assert summary["setup_decision_status"] is None, "[setup] setup must not run without plan"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist without plan"
    assert summary["risk_status"] is None, "[risk] risk must not run without plan"
    assert summary["order_status"] is None, "[order] order must not run without plan"

    audit_statuses = summary["audit_stage_statuses"]
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] fixture snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] missing plan must be explicit"
    assert summary["audit_stage_subject_statuses"]["data"] == "local_historical"
    assert summary["audit_stage_subject_statuses"]["snapshot"] == "ready"


def _assert_realdata_source_metadata(summary: dict[str, object]) -> None:
    assert summary["replay_source_kind"] == "local_historical"
    assert (
        summary["replay_provider"]
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary["replay_source_id"] == "m1-local-historical-candles-v1"
    assert summary["replay_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["manifest_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["data_slice_id"] == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary["data_slice_paths"] == [str(REALDATA_SLICE_PATH)]
    assert summary["symbol"] == "NQ 06-26"


def _run_cli(*args: str, expected_returncode: int = 0) -> subprocess.CompletedProcess[str]:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ict_trader.replay.entry_setup_smoke",
            *args,
        ],
        cwd=REPO_ROOT,
        env=_pythonpath_env(),
        check=False,
        capture_output=True,
        text=True,
    )
    assert completed.returncode == expected_returncode, completed.stderr or completed.stdout
    assert completed.stderr == "", "[review] smoke CLI must emit JSON only on stdout"
    return completed


def _pythonpath_env() -> dict[str, str]:
    env = os.environ.copy()
    pythonpath = [str(REPO_ROOT / "src"), str(REPO_ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return env


def _load_single_json_object(stdout: str) -> dict[str, object]:
    parsed = json.loads(stdout)
    assert isinstance(parsed, dict), "[review] smoke CLI stdout must be one JSON object"
    return parsed


def _is_uuid(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True
