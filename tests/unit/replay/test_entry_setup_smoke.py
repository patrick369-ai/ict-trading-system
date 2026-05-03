"""Focused tests for the local entry setup smoke command."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ict_trader.replay.entry_setup_smoke import EntrySetup, run_entry_setup_smoke

REPO_ROOT = Path(__file__).resolve().parents[3]
EXPECTED_STAGES = {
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


@pytest.mark.parametrize("setup", (EntrySetup.UNICORN, EntrySetup.OTE))
def test_entry_setup_smoke_uses_runner_and_reaches_trade_review(setup: EntrySetup) -> None:
    summary = run_entry_setup_smoke(setup)

    assert summary.setup == setup
    assert summary.failure_stage is None
    assert summary.skip_reason is None
    assert summary.setup_decision_status == "confirmed"
    assert summary.candidate_id is not None
    assert summary.risk_status == "approved"
    assert summary.order_status == "ready"
    assert summary.execution_status == "filled"
    assert summary.position_status == "open"
    assert summary.review_id is not None
    assert summary.flow_rejection_reasons == []
    assert set(summary.audit_stage_statuses) == EXPECTED_STAGES
    assert all(status == "pass" for status in summary.audit_stage_statuses.values())


@pytest.mark.parametrize("setup", (EntrySetup.UNICORN, EntrySetup.OTE))
def test_entry_setup_smoke_cli_outputs_machine_readable_json(setup: EntrySetup) -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ict_trader.replay.entry_setup_smoke",
            "--setup",
            setup.value,
            "--compact",
        ],
        cwd=REPO_ROOT,
        env=_pythonpath_env(),
        check=True,
        capture_output=True,
        text=True,
    )

    payload = json.loads(completed.stdout)

    assert payload["setup"] == setup.value
    assert payload["failure_stage"] is None
    assert payload["skip_reason"] is None
    assert payload["setup_decision_status"] == "confirmed"
    assert payload["candidate_id"]
    assert payload["risk_status"] == "approved"
    assert payload["order_status"] == "ready"
    assert payload["execution_status"] == "filled"
    assert payload["position_status"] == "open"
    assert payload["review_id"]
    assert set(payload["audit_stage_statuses"]) == EXPECTED_STAGES


def _pythonpath_env() -> dict[str, str]:
    env = os.environ.copy()
    pythonpath = [str(REPO_ROOT / "src"), str(REPO_ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return env
