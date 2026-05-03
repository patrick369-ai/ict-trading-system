"""Acceptance gates for the local Unicorn / OTE entry setup smoke CLI."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from uuid import UUID

import pytest

REPO_ROOT = Path(__file__).resolve().parents[2]

REQUIRED_SUMMARY_FIELDS = {
    "setup",
    "scenario_id",
    "failure_stage",
    "skip_reason",
    "setup_decision_status",
    "candidate_id",
    "risk_status",
    "order_status",
    "execution_status",
    "position_status",
    "review_id",
    "audit_stage_statuses",
}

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

EXPECTED_SUBJECT_STATUSES = {
    "data": "fixture",
    "snapshot": "ready",
    "plan": "ready",
    "setup": "confirmed",
    "risk": "approved",
    "order": "ready",
    "execution": "filled",
    "position": "open",
    "review": "pending_review",
}


@pytest.mark.parametrize("setup", ("unicorn", "ote"))
def test_entry_setup_smoke_cli_reaches_trade_review_with_machine_summary(setup: str) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ict_trader.replay.entry_setup_smoke",
            "--setup",
            setup,
            "--compact",
        ],
        cwd=REPO_ROOT,
        env=_pythonpath_env(),
        check=True,
        capture_output=True,
        text=True,
    )

    assert completed.stderr == "", "[review] smoke CLI must emit machine-readable JSON only"
    summary = _load_single_json_object(completed.stdout)

    assert REQUIRED_SUMMARY_FIELDS <= set(summary), "[review] smoke summary missing required fields"
    assert summary["setup"] == setup, "[setup] summary setup must match CLI input"
    assert summary["scenario_id"], "[data] scenario_id is required for replay traceability"
    assert summary["failure_stage"] is None, "[review] happy-path smoke must not hide failure_stage"
    assert summary["skip_reason"] is None, "[review] happy-path smoke must not hide skip_reason"
    assert summary["setup_decision_status"] == "confirmed", "[setup] SetupDecision must confirm"
    assert _is_uuid(summary["candidate_id"]), "[setup] candidate_id must be a stable UUID"
    assert summary["risk_status"] == "approved", "[risk] RiskDecision must approve happy path"
    assert summary["order_status"] == "ready", "[order] OrderIntent must be ready after risk approval"
    assert summary["execution_status"] == "filled", "[execution] paper-sim must fill happy path"
    assert summary["position_status"] == "open", "[position] current lifecycle must open position"
    assert _is_uuid(summary["review_id"]), "[review] TradeReview id must be present"

    audit_statuses = summary["audit_stage_statuses"]
    assert set(audit_statuses) == EXPECTED_AUDIT_STAGES, "[review] audit stages changed"
    assert all(status == "pass" for status in audit_statuses.values()), (
        "[review] happy-path audit stages must all pass"
    )

    subject_statuses = summary.get("audit_stage_subject_statuses", {})
    assert subject_statuses == EXPECTED_SUBJECT_STATUSES, "[review] audit subject statuses changed"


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
