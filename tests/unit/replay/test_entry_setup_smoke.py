"""Focused tests for the local entry setup smoke command."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

from ict_trader.replay.entry_setup_smoke import (
    EntrySetup,
    EntrySetupPlanSource,
    EntrySetupReplaySource,
    EntrySetupSnapshotSource,
    run_entry_setup_smoke,
)
from tests.fixtures.m1_replay_data import (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH,
    M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
)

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
def test_entry_setup_smoke_structured_plan_source_uses_public_provider(
    setup: EntrySetup,
) -> None:
    summary = run_entry_setup_smoke(
        setup,
        plan_source=EntrySetupPlanSource.STRUCTURED,
    )

    assert summary.plan_source == EntrySetupPlanSource.STRUCTURED
    assert summary.plan_provider == "ict_trader.planning.DeterministicTradingPlanProvider"
    assert summary.plan_source_id == f"{summary.scenario_id}:structured-profile-input:{setup.value}"
    assert summary.plan_build_status == "accepted"
    assert summary.plan_rejection_reasons == []
    assert summary.failure_stage is None
    assert summary.skip_reason is None
    assert summary.setup_decision_status == "confirmed"
    assert summary.candidate_id is not None
    assert summary.risk_status == "approved"
    assert summary.order_status == "ready"
    assert summary.execution_status == "filled"
    assert summary.position_status == "open"
    assert summary.review_id is not None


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


def test_entry_setup_smoke_realdata_replay_uses_detector_snapshot_and_fails_without_plan() -> None:
    summary = run_entry_setup_smoke(
        EntrySetup.UNICORN,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
    )

    assert summary.replay_source_kind == EntrySetupReplaySource.LOCAL_HISTORICAL
    assert (
        summary.replay_provider
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary.replay_source_id == "m1-local-historical-candles-v1"
    assert summary.replay_source_path == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary.manifest_path == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary.data_slice_id == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary.data_slice_paths == (
        str(
            M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
            / "local_historical_nq_06_26_1m_realdata_slice.csv"
        ),
    )
    assert summary.snapshot_source == EntrySetupSnapshotSource.DETECTOR
    assert summary.snapshot_provider == "ict_trader.market_state.build_detector_backed_snapshot"
    assert summary.snapshot_source_id == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary.snapshot_source_path == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary.plan_source == EntrySetupPlanSource.NONE
    assert summary.plan_provider is None
    assert summary.symbol == "NQ 06-26"
    assert summary.as_of is not None
    assert summary.failure_stage == "plan"
    assert summary.skip_reason == "[plan] TradingPlan is required"
    assert summary.setup_decision_status is None
    assert summary.candidate_id is None
    assert summary.audit_stage_statuses["data"] == "pass"
    assert summary.audit_stage_subject_statuses["data"] == "local_historical"
    assert summary.audit_stage_statuses["snapshot"] == "pass"
    assert summary.audit_stage_statuses["plan"] == "missing"
    assert summary.audit_stage_subject_statuses["snapshot"] == "ready"


@pytest.mark.parametrize("setup", (EntrySetup.UNICORN, EntrySetup.OTE))
def test_entry_setup_smoke_realdata_structured_plan_fails_closed_at_setup(
    setup: EntrySetup,
) -> None:
    summary = run_entry_setup_smoke(
        setup,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        plan_source=EntrySetupPlanSource.STRUCTURED,
    )

    assert summary.replay_source_kind == EntrySetupReplaySource.LOCAL_HISTORICAL
    assert summary.snapshot_source == EntrySetupSnapshotSource.DETECTOR
    assert summary.snapshot_provider == "ict_trader.market_state.build_detector_backed_snapshot"
    assert summary.plan_source == EntrySetupPlanSource.STRUCTURED
    assert summary.plan_provider == "ict_trader.planning.DeterministicTradingPlanProvider"
    assert (
        summary.plan_source_id
        == f"{M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID}:structured-profile-input:{setup.value}"
    )
    assert summary.plan_build_status == "accepted"
    assert summary.plan_rejection_reasons == []
    assert summary.symbol == "NQ 06-26"
    assert summary.as_of is not None
    assert summary.failure_stage == "setup"
    assert (
        summary.skip_reason
        == "[setup] MarketStateSnapshot.structure_map.current_direction is not directional"
    )
    assert summary.setup_decision_status == "not_applicable"
    assert summary.candidate_id is None
    assert summary.risk_status is None
    assert summary.order_status is None
    assert summary.execution_status is None
    assert summary.position_status is None
    assert summary.review_id is None
    assert summary.flow_rejection_reasons == [
        "MarketStateSnapshot.structure_map.current_direction is not directional"
    ]
    assert summary.audit_stage_statuses["data"] == "pass"
    assert summary.audit_stage_statuses["snapshot"] == "pass"
    assert summary.audit_stage_statuses["plan"] == "pass"
    assert summary.audit_stage_statuses["setup"] == "pass"
    assert summary.audit_stage_statuses["risk"] == "missing"
    assert summary.audit_stage_statuses["order"] == "missing"
    assert summary.audit_stage_subject_statuses["data"] == "local_historical"
    assert summary.audit_stage_subject_statuses["snapshot"] == "ready"
    assert summary.audit_stage_subject_statuses["plan"] == "ready"
    assert summary.audit_stage_subject_statuses["setup"] == "not_applicable"


@pytest.mark.parametrize(
    ("setup", "expected_rejection_reasons"),
    (
        (
            EntrySetup.UNICORN,
            [
                "confirmed bullish/bearish fvg",
                "confirmed prior liquidity_sweep",
            ],
        ),
        (
            EntrySetup.OTE,
            [
                "confirmed ote_zone",
                "confirmed fvg or order_block overlapping ote_zone",
            ],
        ),
    ),
)
def test_entry_setup_smoke_realdata_directional_dataset_reaches_setup_evidence_gap(
    setup: EntrySetup,
    expected_rejection_reasons: list[str],
) -> None:
    summary = run_entry_setup_smoke(
        setup,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        dataset_id=M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
        snapshot_source=EntrySetupSnapshotSource.DETECTOR,
        plan_source=EntrySetupPlanSource.STRUCTURED,
    )

    assert summary.replay_source_kind == EntrySetupReplaySource.LOCAL_HISTORICAL
    assert summary.data_slice_id == M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID
    assert summary.data_slice_paths == (
        str(
            M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
            / "local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv"
        ),
    )
    assert summary.snapshot_source == EntrySetupSnapshotSource.DETECTOR
    assert summary.snapshot_provider == "ict_trader.market_state.build_detector_backed_snapshot"
    assert summary.snapshot_source_id == M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID
    assert summary.snapshot_source_path == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary.plan_source == EntrySetupPlanSource.STRUCTURED
    assert summary.plan_provider == "ict_trader.planning.DeterministicTradingPlanProvider"
    assert summary.plan_source_id == (
        f"{M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID}:"
        f"structured-profile-input:{setup.value}"
    )
    assert summary.plan_build_status == "accepted"
    assert summary.plan_rejection_reasons == []
    assert summary.symbol == "NQ 06-26"
    assert summary.as_of is not None
    assert summary.failure_stage == "setup"
    assert summary.skip_reason == f"[setup] {'; '.join(expected_rejection_reasons)}"
    assert summary.setup_decision_status == "not_applicable"
    assert summary.candidate_id is None
    assert summary.risk_status is None
    assert summary.order_status is None
    assert summary.execution_status is None
    assert summary.position_status is None
    assert summary.review_id is None
    assert summary.flow_rejection_reasons == expected_rejection_reasons
    assert summary.audit_stage_statuses["data"] == "pass"
    assert summary.audit_stage_statuses["snapshot"] == "pass"
    assert summary.audit_stage_statuses["plan"] == "pass"
    assert summary.audit_stage_statuses["setup"] == "pass"
    assert summary.audit_stage_statuses["risk"] == "missing"
    assert summary.audit_stage_statuses["order"] == "missing"
    assert summary.audit_stage_subject_statuses["data"] == "local_historical"
    assert summary.audit_stage_subject_statuses["snapshot"] == "ready"
    assert summary.audit_stage_subject_statuses["plan"] == "ready"
    assert summary.audit_stage_subject_statuses["setup"] == "not_applicable"


def test_entry_setup_smoke_realdata_replay_can_disable_detector_snapshot() -> None:
    summary = run_entry_setup_smoke(
        EntrySetup.UNICORN,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        snapshot_source=EntrySetupSnapshotSource.NONE,
    )

    assert summary.snapshot_source == EntrySetupSnapshotSource.NONE
    assert summary.snapshot_provider is None
    assert summary.as_of is None
    assert summary.failure_stage == "snapshot"
    assert summary.skip_reason == "[snapshot] snapshot provider returned None"
    assert summary.audit_stage_statuses["snapshot"] == "missing"


def test_entry_setup_smoke_realdata_fixture_snapshot_fails_closed_without_plan() -> None:
    summary = run_entry_setup_smoke(
        EntrySetup.UNICORN,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        snapshot_source=EntrySetupSnapshotSource.FIXTURE,
        plan_source=EntrySetupPlanSource.NONE,
    )

    assert summary.replay_source_kind == EntrySetupReplaySource.LOCAL_HISTORICAL
    assert summary.snapshot_source == EntrySetupSnapshotSource.FIXTURE
    assert summary.snapshot_provider is not None
    assert summary.snapshot_source_id == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert summary.snapshot_source_path == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary.plan_source == EntrySetupPlanSource.NONE
    assert summary.plan_provider is None
    assert summary.symbol == "NQ 06-26"
    assert summary.failure_stage == "plan"
    assert summary.skip_reason == "[plan] TradingPlan is required"
    assert summary.audit_stage_statuses["snapshot"] == "pass"
    assert summary.audit_stage_statuses["plan"] == "missing"


def test_entry_setup_smoke_realdata_bad_dataset_fails_closed_at_data() -> None:
    summary = run_entry_setup_smoke(
        EntrySetup.UNICORN,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        dataset_id="missing-realdata-slice",
    )

    assert summary.failure_stage == "data"
    assert summary.skip_reason is not None
    assert summary.skip_reason.startswith("[data]")
    assert "missing-realdata-slice" in summary.skip_reason
    assert summary.replay_source_id == "local_historical:unloaded"
    assert summary.data_slice_id == "missing-realdata-slice"
    assert summary.audit_stage_statuses["data"] == "fail"
    assert summary.audit_stage_statuses["snapshot"] == "missing"


def test_entry_setup_smoke_realdata_detector_gap_fails_closed_at_data(
    tmp_path: Path,
) -> None:
    manifest_path = _write_gapped_local_historical_manifest(tmp_path)

    summary = run_entry_setup_smoke(
        EntrySetup.UNICORN,
        replay_source=EntrySetupReplaySource.LOCAL_HISTORICAL,
        manifest_path=manifest_path,
        dataset_id="unit-gapped-detector-snapshot",
    )

    assert summary.failure_stage == "data"
    assert summary.skip_reason is not None
    assert summary.skip_reason.startswith("[data]")
    assert "continuity gap" in summary.skip_reason
    assert summary.replay_source_id == "unit-local-historical-candles-v1"
    assert summary.data_slice_id == "unit-gapped-detector-snapshot"
    assert summary.snapshot_source == EntrySetupSnapshotSource.DETECTOR
    assert summary.snapshot_provider == "ict_trader.market_state.build_detector_backed_snapshot"
    assert summary.snapshot_source_id == "unit-gapped-detector-snapshot"
    assert summary.audit_stage_statuses["data"] == "fail"
    assert summary.audit_stage_statuses["snapshot"] == "missing"
    assert summary.audit_stage_subject_statuses["data"] == "local_historical"


def test_entry_setup_smoke_cli_local_historical_outputs_fail_closed_json() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ict_trader.replay.entry_setup_smoke",
            "--setup",
            "unicorn",
            "--replay-source",
            "local_historical",
            "--compact",
        ],
        cwd=REPO_ROOT,
        env=_pythonpath_env(),
        check=False,
        capture_output=True,
        text=True,
    )

    payload = json.loads(completed.stdout)

    assert completed.returncode == 1
    assert completed.stderr == ""
    assert payload["replay_source_kind"] == "local_historical"
    assert payload["data_slice_id"] == M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID
    assert payload["snapshot_source"] == "detector"
    assert payload["plan_source"] == "none"
    assert payload["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    assert payload["as_of"] is not None
    assert payload["failure_stage"] == "plan"
    assert payload["skip_reason"] == "[plan] TradingPlan is required"


def test_entry_setup_smoke_cli_accepts_explicit_directional_dataset_id() -> None:
    completed = subprocess.run(
        [
            sys.executable,
            "-m",
            "ict_trader.replay.entry_setup_smoke",
            "--setup",
            "unicorn",
            "--replay-source",
            "local_historical",
            "--snapshot-source",
            "detector",
            "--plan-source",
            "structured",
            "--dataset-id",
            M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
            "--compact",
        ],
        cwd=REPO_ROOT,
        env=_pythonpath_env(),
        check=False,
        capture_output=True,
        text=True,
    )

    payload = json.loads(completed.stdout)

    assert completed.returncode == 1
    assert completed.stderr == ""
    assert payload["data_slice_id"] == M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID
    assert payload["snapshot_source"] == "detector"
    assert payload["plan_source"] == "structured"
    assert payload["plan_build_status"] == "accepted"
    assert payload["failure_stage"] == "setup"
    assert payload["skip_reason"] == (
        "[setup] confirmed bullish/bearish fvg; confirmed prior liquidity_sweep"
    )


def _pythonpath_env() -> dict[str, str]:
    env = os.environ.copy()
    pythonpath = [str(REPO_ROOT / "src"), str(REPO_ROOT)]
    if env.get("PYTHONPATH"):
        pythonpath.append(env["PYTHONPATH"])
    env["PYTHONPATH"] = os.pathsep.join(pythonpath)
    return env


def _write_gapped_local_historical_manifest(tmp_path: Path) -> Path:
    data_path = tmp_path / "gapped_candles.csv"
    data_path.write_text(
        "\n".join(
            [
                "symbol,timeframe,ts_utc,open,high,low,close,volume,is_closed",
                "MNQ,1m,2026-05-01T13:30:00+00:00,100.00,101.00,99.00,100.50,10,true",
                "MNQ,1m,2026-05-01T13:32:00+00:00,100.50,102.00,100.00,101.50,11,true",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    manifest_path = tmp_path / "local_historical_manifest.json"
    manifest_path.write_text(
        json.dumps(
            {
                "version": 1,
                "source_id": "unit-local-historical-candles-v1",
                "datasets": [
                    {
                        "dataset_id": "unit-gapped-detector-snapshot",
                        "symbol": "MNQ",
                        "timeframe": "1m",
                        "timestamp_timezone": "UTC",
                        "session": {
                            "name": "NY",
                            "timezone": "America/New_York",
                        },
                        "as_of": "2026-05-01T13:33:00+00:00",
                        "data_watermark": "2026-05-01T13:32:00+00:00",
                        "files": [
                            {
                                "path": data_path.name,
                                "format": "csv",
                            }
                        ],
                    }
                ],
            },
            indent=2,
            sort_keys=True,
        )
        + "\n",
        encoding="utf-8",
    )
    return manifest_path
