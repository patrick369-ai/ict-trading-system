"""Execution context contracts and deterministic paper-sim helpers."""

from .broker_projection import (
    project_fake_broker_evidence_sequence_to_execution_reports,
    project_fake_broker_evidence_to_execution_report,
)
from .models import (
    ExecutionExitReason,
    ExecutionIntentPhase,
    ExecutionReport,
    ExecutionReportStatus,
    ExecutionSource,
)
from .paper_sim import DeterministicPaperSimExecutor, simulate_paper_execution
from .post_fill_monitor import (
    OpenPositionView,
    PostFillBarStepMonitor,
    PostFillMonitorConfig,
)

__all__ = [
    "DeterministicPaperSimExecutor",
    "ExecutionExitReason",
    "ExecutionIntentPhase",
    "ExecutionReport",
    "ExecutionReportStatus",
    "ExecutionSource",
    "OpenPositionView",
    "PostFillBarStepMonitor",
    "PostFillMonitorConfig",
    "project_fake_broker_evidence_sequence_to_execution_reports",
    "project_fake_broker_evidence_to_execution_report",
    "simulate_paper_execution",
]
