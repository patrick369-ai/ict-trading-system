"""Acceptance gate for real historical candle setup validation boundaries."""

from __future__ import annotations

import json
import os
import subprocess
import sys
from pathlib import Path
from typing import cast
from uuid import UUID

import pytest

from ict_trader.core import SetupModel
from ict_trader.replay.observability import ReplayStage
from ict_trader.replay.runner import M1BarDrivenReplayMetadata, M1BarDrivenRunner
from ict_trader.setup_engine.models import SetupDecisionStatus
from tests.fixtures.m1_replay_data import (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH,
    M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
    M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID,
    M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
    M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
    M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
)
from tests.fixtures.m1_unicorn_replay import m1_unicorn_bullish_replay_fixture

REPO_ROOT = Path(__file__).resolve().parents[2]
REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent / "local_historical_nq_06_26_1m_realdata_slice.csv"
)
ES_REALDATA_SMOKE_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_es_06_26_1m_realdata_smoke_slice.csv"
)
YM_REALDATA_SMOKE_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_ym_06_26_1m_realdata_smoke_slice.csv"
)
BEARISH_MSS_REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_nq_06_26_1m_realdata_bearish_mss_slice.csv"
)
UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_nq_06_26_1m_realdata_unicorn_setup_evidence_slice.csv"
)
OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_nq_06_26_1m_realdata_ote_setup_evidence_slice.csv"
)
ES_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_es_06_26_1m_realdata_unicorn_ote_setup_evidence_slice.csv"
)
YM_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH = (
    M1_LOCAL_HISTORICAL_MANIFEST_PATH.parent
    / "local_historical_ym_06_26_1m_realdata_unicorn_ote_setup_evidence_slice.csv"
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
    assert str(summary["replay_provider"]).startswith(
        "tests.fixtures."
    ), "[data] repo fixture provider must remain explicit"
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
    audit_statuses = _audit_stage_statuses(summary)
    assert set(audit_statuses) == EXPECTED_AUDIT_STAGES
    assert all(status == "pass" for status in audit_statuses.values())
    _assert_no_live_readiness_claims(summary)


@pytest.mark.parametrize("setup", ("unicorn", "ote"))
def test_repo_fixture_structured_plan_source_reaches_review(setup: str) -> None:
    completed = _run_cli("--setup", setup, "--plan-source", "structured", "--compact")
    summary = _load_single_json_object(completed.stdout)

    assert summary["replay_source_kind"] == "fixture", "[data] structured fixture uses repo data"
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
    _assert_no_live_readiness_claims(summary)


def test_real_historical_bad_dataset_fails_closed_at_data() -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--dataset-id",
        "missing-realdata-slice",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    assert summary["replay_source_kind"] == "local_historical"
    assert (
        summary["replay_provider"]
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary["replay_source_id"] == "local_historical:unloaded"
    assert summary["manifest_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["data_slice_id"] == "missing-realdata-slice"
    assert summary["data_slice_paths"] == []
    assert summary["snapshot_source"] == "detector", "[snapshot] default source remains detector"
    assert summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    assert summary["snapshot_source_id"] == "missing-realdata-slice"
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "none", "[plan] no plan source is wired after data failure"
    assert summary["plan_provider"] is None
    assert summary["failure_stage"] == "data", "[data] expected fail-closed stage"
    assert str(summary["skip_reason"]).startswith("[data]")
    assert "missing-realdata-slice" in str(summary["skip_reason"])
    _assert_downstream_not_run(summary)

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "fail", "[data] bad dataset must fail"
    assert audit_statuses["snapshot"] == "missing", "[snapshot] must not run after data failure"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "unloaded"
    _assert_no_live_readiness_claims(summary)


def test_real_historical_snapshot_none_fails_closed_at_snapshot() -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--snapshot-source",
        "none",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_realdata_source_metadata(summary)
    assert summary["snapshot_source"] == "none", "[snapshot] none source must be explicit"
    assert summary["snapshot_provider"] is None
    assert summary["snapshot_source_id"] is None
    assert summary["snapshot_source_path"] is None
    assert summary["plan_source"] == "none", "[plan] default real-data plan source is none"
    assert summary["plan_provider"] is None
    assert summary["as_of"] is None, "[snapshot] no snapshot means no as_of"
    assert summary["failure_stage"] == "snapshot", "[snapshot] expected fail-closed stage"
    assert summary["skip_reason"] == "[snapshot] snapshot provider returned None"
    _assert_downstream_not_run(summary)

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "missing", "[snapshot] none source must be missing"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] is None
    _assert_no_live_readiness_claims(summary)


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
    assert summary["setup_decision_status"] is None, "[setup] setup must not run without plan"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist without plan"
    assert summary["risk_status"] is None, "[risk] risk must not run without plan"
    assert summary["order_status"] is None, "[order] order must not run without plan"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] plan remains unavailable"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    _assert_no_live_readiness_claims(summary)


@pytest.mark.parametrize(
    ("dataset_id", "symbol", "expected_path"),
    (
        (
            M1_USER_ES_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
            "ES 06-26",
            ES_REALDATA_SMOKE_SLICE_PATH,
        ),
        (
            M1_USER_YM_06_26_REALDATA_SMOKE_SLICE_DATASET_ID,
            "YM 06-26",
            YM_REALDATA_SMOKE_SLICE_PATH,
        ),
    ),
)
def test_es_ym_real_historical_smoke_datasets_hydrate_detector_snapshot_and_stop_at_plan(
    dataset_id: str,
    symbol: str,
    expected_path: Path,
) -> None:
    completed = _run_cli(
        "--setup",
        "unicorn",
        "--replay-source",
        "local_historical",
        "--dataset-id",
        dataset_id,
        "--snapshot-source",
        "detector",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_index_smoke_realdata_source_metadata(summary, dataset_id, symbol, expected_path)
    assert summary["snapshot_source"] == "detector", "[snapshot] real-data source is detector"
    assert (
        summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    ), "[snapshot] detector-backed snapshot provider must be wired"
    assert summary["snapshot_source_id"] == dataset_id
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "none", "[plan] default ES/YM smoke plan source is none"
    assert summary["plan_provider"] is None, "[plan] no manual TradingPlan provider is wired"
    assert summary["as_of"] == "2026-03-20T13:50:00Z"
    assert summary["failure_stage"] == "plan", "[plan] expected fail-closed stage"
    assert summary["skip_reason"] == "[plan] TradingPlan is required"
    assert summary["setup_decision_status"] is None, "[setup] setup must not run without plan"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist without plan"
    assert summary["risk_status"] is None, "[risk] risk must not run without plan"
    assert summary["order_status"] is None, "[order] order must not run without plan"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] ES/YM smoke slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] plan remains unavailable"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    _assert_no_live_readiness_claims(summary)


@pytest.mark.parametrize("setup", ("unicorn", "ote"))
def test_real_historical_replay_with_structured_plan_fails_closed_at_setup(
    setup: str,
) -> None:
    completed = _run_cli(
        "--setup",
        setup,
        "--replay-source",
        "local_historical",
        "--snapshot-source",
        "detector",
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
    assert (
        summary["plan_source_id"]
        == f"{M1_USER_NQ_06_26_REALDATA_SLICE_DATASET_ID}:structured-profile-input:{setup}"
    )
    assert summary["plan_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_build_status"] == "accepted", "[plan] provider must accept DOL evidence"
    assert summary["plan_rejection_reasons"] == [], "[plan] accepted plan must have no rejection"
    assert summary["failure_stage"] == "setup", "[setup] expected fail-closed stage"
    assert (
        summary["skip_reason"]
        == "[setup] MarketStateSnapshot.structure_map.current_direction is not directional"
    )
    assert (
        summary["setup_decision_status"] == "not_applicable"
    ), "[setup] rejection must be object-captured"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist after setup rejection"
    assert summary["risk_status"] is None, "[risk] risk must not run after setup rejection"
    assert summary["order_status"] is None, "[order] order must not run after setup rejection"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"
    assert summary["flow_rejection_reasons"] == [
        "MarketStateSnapshot.structure_map.current_direction is not directional"
    ]

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "pass", "[plan] structured plan must be captured"
    assert audit_statuses["setup"] == "pass", "[setup] object capture does not mean business pass"
    assert audit_statuses["risk"] == "missing", "[risk] risk must not run after setup rejection"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    assert audit_subject_statuses["plan"] == "ready"
    assert audit_subject_statuses["setup"] == "not_applicable"
    _assert_no_live_readiness_claims(summary)


@pytest.mark.parametrize(
    ("setup", "expected_rejection_reasons"),
    (
        (
            "unicorn",
            [
                "confirmed bullish/bearish fvg",
                "confirmed prior liquidity_sweep",
            ],
        ),
        (
            "ote",
            [
                "confirmed ote_zone",
                "confirmed fvg or order_block overlapping ote_zone",
            ],
        ),
    ),
)
def test_real_historical_directional_dataset_reaches_setup_evidence_gap(
    setup: str,
    expected_rejection_reasons: list[str],
) -> None:
    completed = _run_cli(
        "--setup",
        setup,
        "--replay-source",
        "local_historical",
        "--dataset-id",
        M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID,
        "--snapshot-source",
        "detector",
        "--plan-source",
        "structured",
        "--compact",
        expected_returncode=1,
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_bearish_mss_realdata_source_metadata(summary)
    assert summary["snapshot_source"] == "detector", "[snapshot] real-data source is detector"
    assert (
        summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    ), "[snapshot] detector-backed snapshot provider must be wired"
    assert summary["snapshot_source_id"] == M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "structured", "[plan] structured source must be explicit"
    assert (
        summary["plan_provider"] == "ict_trader.planning.DeterministicTradingPlanProvider"
    ), "[plan] deterministic public provider must be wired"
    assert (
        summary["plan_source_id"] == f"{M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID}:"
        f"structured-profile-input:{setup}"
    )
    assert summary["plan_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_build_status"] == "accepted", "[plan] provider must accept DOL evidence"
    assert summary["plan_rejection_reasons"] == [], "[plan] accepted plan must have no rejection"
    assert summary["as_of"] == "2026-03-20T14:18:00Z"
    assert summary["failure_stage"] == "setup", "[setup] expected fail-closed stage"
    assert summary["skip_reason"] == f"[setup] {'; '.join(expected_rejection_reasons)}"
    assert (
        summary["setup_decision_status"] == "not_applicable"
    ), "[setup] rejection must be object-captured"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist after setup rejection"
    assert summary["risk_status"] is None, "[risk] risk must not run after setup rejection"
    assert summary["order_status"] is None, "[order] order must not run after setup rejection"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"
    assert summary["flow_rejection_reasons"] == expected_rejection_reasons

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] directional slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] detector snapshot must load"
    assert audit_statuses["plan"] == "pass", "[plan] structured plan must be captured"
    assert audit_statuses["setup"] == "pass", "[setup] object capture does not mean business pass"
    assert audit_statuses["risk"] == "missing", "[risk] risk must not run after setup rejection"
    assert audit_statuses["order"] == "missing", "[order] order must not run after setup rejection"
    assert (
        audit_statuses["execution"] == "not_applicable"
    ), "[execution] execution remains not applicable without order"
    assert audit_statuses["position"] == "missing", "[position] position must not open"
    assert audit_statuses["review"] == "missing", "[review] review must not be created"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    assert audit_subject_statuses["plan"] == "ready"
    assert audit_subject_statuses["setup"] == "not_applicable"
    _assert_no_live_readiness_claims(summary)


@pytest.mark.parametrize(
    ("setup", "dataset_id", "expected_path", "expected_as_of", "expected_symbol"),
    (
        (
            "unicorn",
            M1_USER_NQ_06_26_UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            UNICORN_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2026-03-20T01:26:00Z",
            "NQ 06-26",
        ),
        (
            "ote",
            M1_USER_NQ_06_26_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2026-03-20T02:09:00Z",
            "NQ 06-26",
        ),
        (
            "unicorn",
            M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            ES_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2025-12-18T02:05:00Z",
            "ES 06-26",
        ),
        (
            "ote",
            M1_USER_ES_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            ES_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2025-12-18T02:05:00Z",
            "ES 06-26",
        ),
        (
            "unicorn",
            M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            YM_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2025-12-18T02:41:00Z",
            "YM 06-26",
        ),
        (
            "ote",
            M1_USER_YM_06_26_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_DATASET_ID,
            YM_UNICORN_OTE_SETUP_EVIDENCE_REALDATA_SLICE_PATH,
            "2025-12-18T02:41:00Z",
            "YM 06-26",
        ),
    ),
)
@pytest.mark.parametrize("runner_mode", ("batch", "pseudo_live"))
def test_real_historical_setup_evidence_dataset_reaches_review(
    setup: str,
    dataset_id: str,
    expected_path: Path,
    expected_as_of: str,
    expected_symbol: str,
    runner_mode: str,
) -> None:
    completed = _run_cli(
        "--setup",
        setup,
        "--replay-source",
        "local_historical",
        "--dataset-id",
        dataset_id,
        "--snapshot-source",
        "detector",
        "--plan-source",
        "structured",
        "--runner-mode",
        runner_mode,
        "--compact",
    )
    summary = _load_single_json_object(completed.stdout)

    _assert_setup_evidence_realdata_source_metadata(
        summary,
        dataset_id,
        expected_path,
        expected_symbol,
    )
    assert summary["snapshot_source"] == "detector", "[snapshot] real-data source is detector"
    assert (
        summary["snapshot_provider"] == "ict_trader.market_state.build_detector_backed_snapshot"
    ), "[snapshot] detector-backed snapshot provider must be wired"
    assert summary["snapshot_source_id"] == dataset_id
    assert summary["snapshot_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_source"] == "structured", "[plan] structured source must be explicit"
    assert (
        summary["plan_provider"] == "ict_trader.planning.DeterministicTradingPlanProvider"
    ), "[plan] deterministic public provider must be wired"
    assert summary["plan_source_id"] == f"{dataset_id}:structured-profile-input:{setup}"
    assert summary["plan_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["plan_build_status"] == "accepted", "[plan] provider must accept DOL evidence"
    assert summary["plan_rejection_reasons"] == [], "[plan] accepted plan must have no rejection"
    assert summary["as_of"] == expected_as_of
    assert summary["failure_stage"] is None, "[review] setup evidence slice must reach review"
    assert summary["skip_reason"] is None, "[review] confirmed setup must not hide skip reason"
    assert summary["setup_decision_status"] == "confirmed", "[setup] setup must confirm"
    assert _is_uuid(summary["candidate_id"]), "[setup] candidate_id must be a UUID"
    assert summary["risk_status"] == "approved", "[risk] risk must approve"
    assert summary["order_status"] == "ready", "[order] order must be ready"
    assert summary["execution_status"] == "filled", "[execution] paper sim must fill"
    assert summary["position_status"] == "open", "[position] position must open"
    assert _is_uuid(summary["review_id"]), "[review] review_id must be a UUID"
    assert summary["flow_rejection_reasons"] == []

    audit_statuses = _audit_stage_statuses(summary)
    assert set(audit_statuses) == EXPECTED_AUDIT_STAGES
    assert all(status == "pass" for status in audit_statuses.values())
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    assert audit_subject_statuses["plan"] == "ready"
    assert audit_subject_statuses["setup"] == "confirmed"
    assert audit_subject_statuses["risk"] == "approved"
    assert audit_subject_statuses["order"] == "ready"
    assert audit_subject_statuses["execution"] == "filled"
    assert audit_subject_statuses["position"] == "open"
    assert audit_subject_statuses["review"] == "pending_review"
    _assert_no_live_readiness_claims(summary)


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

    audit_statuses = _audit_stage_statuses(summary)
    assert audit_statuses["data"] == "pass", "[data] real-data slice must load"
    assert audit_statuses["snapshot"] == "pass", "[snapshot] fixture snapshot must load"
    assert audit_statuses["plan"] == "missing", "[plan] missing plan must be explicit"
    audit_subject_statuses = _audit_stage_subject_statuses(summary)
    assert audit_subject_statuses["data"] == "local_historical"
    assert audit_subject_statuses["snapshot"] == "ready"
    _assert_no_live_readiness_claims(summary)


def test_public_runner_plan_allowlist_mismatch_fails_closed_at_setup() -> None:
    fixture = m1_unicorn_bullish_replay_fixture()
    final_candle = fixture.candle_series.candles[-1]
    fixture_snapshot = fixture.build_snapshot()

    runner = M1BarDrivenRunner(
        snapshot_provider=lambda candle, closed_candles: fixture_snapshot
        if candle.ts_utc == final_candle.ts_utc
        else None,
        plan_provider=lambda snapshot: fixture.build_trading_plan(
            snapshot,
            allowed_setups=[SetupModel.OTE],
        ),
        replay_metadata=M1BarDrivenReplayMetadata(
            replay_source_id=fixture.replay_source_id,
            replay_scenario_id=fixture.replay_scenario_id,
            replay_source_path=str(fixture.replay_source_path),
            candle_series_id=fixture.candle_series.id,
        ),
        setup_model=SetupModel.UNICORN,
    )

    result = runner.process_candle(
        final_candle,
        history=fixture.candle_series.candles[:-1],
    )

    assert result.failure_stage == ReplayStage.SETUP, "[setup] expected fail-closed stage"
    assert result.skip_reason is not None
    assert result.skip_reason.startswith("[setup]")
    assert "TradingPlan.allowed_setups does not include UNICORN" in result.skip_reason
    assert result.snapshot == fixture_snapshot, "[snapshot] fixture snapshot must load"
    assert result.plan is not None, "[plan] fixture plan must load before setup rejection"
    assert result.setup_decision is not None, "[setup] rejection must be traceable"
    assert result.setup_decision.status == SetupDecisionStatus.NOT_APPLICABLE
    assert result.trade_candidate is None, "[setup] no candidate after setup rejection"
    assert result.risk_decision is None, "[risk] risk must not run after setup rejection"
    assert result.order_intent is None, "[order] order must not run after setup rejection"
    assert result.execution_report is None, "[execution] execution must not run"
    assert result.position_state is None, "[position] position must not open"
    assert result.trade_review is None, "[review] review must not be created"
    assert result.audit_summary.stage("data").subject_status == "fixture"
    assert result.audit_summary.stage("snapshot").subject_status == "ready"
    assert result.audit_summary.stage("plan").subject_status == "ready"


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


def _assert_bearish_mss_realdata_source_metadata(summary: dict[str, object]) -> None:
    assert summary["replay_source_kind"] == "local_historical"
    assert (
        summary["replay_provider"]
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary["replay_source_id"] == "m1-local-historical-candles-v1"
    assert summary["replay_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["manifest_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["data_slice_id"] == M1_USER_NQ_06_26_BEARISH_MSS_REALDATA_SLICE_DATASET_ID
    assert summary["data_slice_paths"] == [str(BEARISH_MSS_REALDATA_SLICE_PATH)]
    assert summary["symbol"] == "NQ 06-26"


def _assert_setup_evidence_realdata_source_metadata(
    summary: dict[str, object],
    dataset_id: str,
    expected_path: Path,
    expected_symbol: str,
) -> None:
    assert summary["replay_source_kind"] == "local_historical"
    assert (
        summary["replay_provider"]
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary["replay_source_id"] == "m1-local-historical-candles-v1"
    assert summary["replay_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["manifest_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["data_slice_id"] == dataset_id
    assert summary["data_slice_paths"] == [str(expected_path)]
    assert summary["symbol"] == expected_symbol


def _assert_index_smoke_realdata_source_metadata(
    summary: dict[str, object],
    dataset_id: str,
    symbol: str,
    expected_path: Path,
) -> None:
    assert summary["replay_source_kind"] == "local_historical"
    assert (
        summary["replay_provider"]
        == "ict_trader.data_pipeline.LocalHistoricalCandleSource.load_bar_stream"
    )
    assert summary["replay_source_id"] == "m1-local-historical-candles-v1"
    assert summary["replay_source_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["manifest_path"] == str(M1_LOCAL_HISTORICAL_MANIFEST_PATH)
    assert summary["data_slice_id"] == dataset_id
    assert summary["data_slice_paths"] == [str(expected_path)]
    assert summary["symbol"] == symbol


def _assert_downstream_not_run(summary: dict[str, object]) -> None:
    assert summary["setup_decision_status"] is None, "[setup] setup must not run"
    assert summary["candidate_id"] is None, "[setup] candidate must not exist"
    assert summary["risk_status"] is None, "[risk] risk must not run"
    assert summary["order_status"] is None, "[order] order must not run"
    assert summary["execution_status"] is None, "[execution] execution must not run"
    assert summary["position_status"] is None, "[position] position must not open"
    assert summary["review_id"] is None, "[review] review must not be created"


def _assert_no_live_readiness_claims(summary: dict[str, object]) -> None:
    source_fields = {
        "replay_source_kind",
        "replay_provider",
        "snapshot_source",
        "snapshot_provider",
        "plan_source",
        "plan_provider",
    }
    forbidden_markers = ("realtime", "live", "broker", "databento")
    for field in source_fields:
        value = summary.get(field)
        if value is None:
            continue
        lowered = str(value).lower()
        assert not any(
            marker in lowered for marker in forbidden_markers
        ), f"[data] {field} must not claim realtime/live/broker readiness"


def _audit_stage_statuses(summary: dict[str, object]) -> dict[str, object]:
    value = summary["audit_stage_statuses"]
    assert isinstance(value, dict), "[review] audit_stage_statuses must be an object"
    return cast(dict[str, object], value)


def _audit_stage_subject_statuses(summary: dict[str, object]) -> dict[str, object]:
    value = summary["audit_stage_subject_statuses"]
    assert isinstance(value, dict), "[review] audit_stage_subject_statuses must be an object"
    return cast(dict[str, object], value)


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
    return cast(dict[str, object], parsed)


def _is_uuid(value: object) -> bool:
    if not isinstance(value, str):
        return False
    try:
        UUID(value)
    except ValueError:
        return False
    return True
