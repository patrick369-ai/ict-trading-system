"""``BacktestRunner`` — orchestrates the M1 contract chain in batch.

The runner is a thin facade over the existing ``M1BarDrivenRunner`` (see
``src/ict_trader/replay/runner.py``). It does not modify replay/runner code,
does not re-implement business semantics, and does not bypass any contract.
For each requested setup model, the same runner is invoked once per closed
bar; the resulting per-bar audit envelopes are aggregated into a single
``BacktestReport``.
"""

from __future__ import annotations

from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

from ..core import SetupModel
from ..data_pipeline.models import Candle, Timeframe
from ..execution_engine import (
    DeterministicPaperSimExecutor,
    PostFillBarStepMonitor,
    PostFillMonitorConfig,
)
from ..replay.runner import (
    M1BarDrivenCandleResult,
    M1BarDrivenReplayMetadata,
    M1BarDrivenRunner,
    PlanProvider,
    SnapshotProvider,
)
from .config import BacktestConfig
from .providers import (
    BatchPlanProvider,
    BatchSnapshotProvider,
    BiasPayloadProvider,
)
from .report import BacktestReport

FixtureProvider = Callable[[BacktestConfig], Sequence[Candle]]


@dataclass(frozen=True)
class BacktestRunResult:
    """Raw per-bar results before report aggregation."""

    config: BacktestConfig
    results_by_setup: dict[SetupModel, tuple[M1BarDrivenCandleResult, ...]]
    warnings: tuple[str, ...]


@dataclass(frozen=True)
class BacktestRunner:
    """Stateless backtest entrypoint.

    Callers supply either:
    1. an explicit ``Sequence[Candle]`` for ``run`` (preferred for tests), or
    2. a ``fixture_provider`` and ``run_from_fixture`` (for fixture-driven
       backtests where loading is delegated to a callable).

    Plan + snapshot providers are dependency-injected so that the harness can
    be paired with fixtures, recorded LLM bias, or future batch-graph snapshot
    pre-computation without modifying the runner. When omitted, the runner
    builds a default ``BatchSnapshotProvider`` (per-bar detector hydration via
    public ``build_detector_backed_snapshot``) and a ``BatchPlanProvider``
    around the supplied ``bias_payload_provider``.
    """

    config: BacktestConfig
    bias_payload_provider: BiasPayloadProvider | None = None
    snapshot_provider: SnapshotProvider | None = None
    plan_provider: PlanProvider | None = None
    flow_runner: Any | None = None
    paper_executor: DeterministicPaperSimExecutor | None = None
    post_fill_monitor: PostFillBarStepMonitor | None = None
    replay_source_id: str = "ict-trader-backtest"
    replay_scenario_id: str = "m2-backtest"
    replay_source_path: str = "memory"

    def run(self, bars: Sequence[Candle]) -> BacktestRunResult:
        bar_list = list(bars)
        warnings: list[str] = []
        if not bar_list:
            warnings.append("no candles supplied to BacktestRunner.run")
        _validate_window(bar_list, self.config, warnings)

        snapshot_provider = self.snapshot_provider or BatchSnapshotProvider(
            recent_candle_limit=self.config.recent_candle_limit,
        )
        plan_provider = self.plan_provider or self._default_plan_provider()

        results_by_setup: dict[SetupModel, tuple[M1BarDrivenCandleResult, ...]] = {}
        for setup_model in self.config.setup_models:
            runner = self._build_runner(
                setup_model=setup_model,
                snapshot_provider=snapshot_provider,
                plan_provider=plan_provider,
            )
            run_result = runner.run(bar_list)
            results_by_setup[setup_model] = run_result.results

        return BacktestRunResult(
            config=self.config,
            results_by_setup=results_by_setup,
            warnings=tuple(warnings),
        )

    def run_from_fixture(self, fixture_provider: FixtureProvider) -> BacktestRunResult:
        bars = fixture_provider(self.config)
        return self.run(bars)

    def run_to_report(self, bars: Sequence[Candle]) -> BacktestReport:
        result = self.run(bars)
        flat_results: list[M1BarDrivenCandleResult] = []
        for setup_model in self.config.setup_models:
            flat_results.extend(result.results_by_setup.get(setup_model, ()))
        return BacktestReport.from_results(
            config=self.config,
            results=flat_results,
            warnings=result.warnings,
        )

    def _default_plan_provider(self) -> PlanProvider:
        if self.bias_payload_provider is None:
            raise ValueError(
                "BacktestRunner requires either plan_provider or "
                "bias_payload_provider; both are missing"
            )
        return BatchPlanProvider(
            bias_payload_provider=self.bias_payload_provider,
            config=self.config,
        )

    def _build_runner(
        self,
        *,
        setup_model: SetupModel,
        snapshot_provider: SnapshotProvider,
        plan_provider: PlanProvider,
    ) -> M1BarDrivenRunner:
        metadata = M1BarDrivenReplayMetadata(
            replay_source_id=self.replay_source_id,
            replay_scenario_id=f"{self.replay_scenario_id}:{setup_model.value.lower()}",
            replay_source_path=self.replay_source_path,
        )
        return M1BarDrivenRunner(
            snapshot_provider=snapshot_provider,
            plan_provider=plan_provider,
            replay_metadata=metadata,
            setup_model=setup_model,
            paper_executor=self.paper_executor or DeterministicPaperSimExecutor(),
            post_fill_monitor=self.post_fill_monitor
            or PostFillBarStepMonitor(config=PostFillMonitorConfig()),
            point_value=self.config.point_value,
            account_equity=self.config.account_equity,
        )


def _validate_window(
    bars: list[Candle],
    config: BacktestConfig,
    warnings: list[str],
) -> None:
    if not bars:
        return
    first_ts = bars[0].ts_utc
    last_ts = bars[-1].ts_utc
    if first_ts.date() < config.start_date:
        warnings.append(
            f"first candle {first_ts.isoformat()} predates "
            f"BacktestConfig.start_date {config.start_date.isoformat()}"
        )
    if last_ts.date() > config.end_date:
        warnings.append(
            f"last candle {last_ts.isoformat()} exceeds "
            f"BacktestConfig.end_date {config.end_date.isoformat()}"
        )
    expected_tf: Timeframe = config.timeframe
    if any(candle.timeframe != expected_tf for candle in bars):
        warnings.append(
            f"candle timeframe(s) inconsistent with BacktestConfig.timeframe "
            f"{expected_tf.value}"
        )


__all__ = [
    "BacktestRunResult",
    "BacktestRunner",
    "FixtureProvider",
]
