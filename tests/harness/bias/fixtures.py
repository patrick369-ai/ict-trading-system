"""Fixture set loader — walks one engine's directory and yields triples.

Layout (per ``docs/m2/bias_backtest_harness_contract.md`` §2.1):

.. code-block:: text

    tests/fixtures/bias/<engine>/<scenario>/
      ├── input.json          # engine.run input (Pydantic dump)
      ├── recorded_llm.json   # sanitized LLM raw text payload
      └── ground_truth.yaml   # manual reviewer label

Any malformed triple (missing file / Pydantic ValidationError / unknown
ground-truth critical field name) becomes a :class:`FixtureLoadError`
which the runner records as a *blocker* (separate from accuracy fails:
spec §1.1.8 + §9.1).
"""

from __future__ import annotations

from collections.abc import Iterator
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ValidationError

from .ground_truth import BiasGroundTruth, load_ground_truth
from .protocol import BiasEngineSpec
from .recorded_llm import BiasRecordedLLM, load_recorded_llm

_INPUT_FILENAME = "input.json"
_RECORDED_LLM_FILENAME = "recorded_llm.json"
_GROUND_TRUTH_FILENAME = "ground_truth.yaml"


class FixtureLoadError(Exception):
    """One fixture is malformed; harness lists it under ``blocker_fixtures``."""

    def __init__(self, fixture_id: str, reason: str) -> None:
        super().__init__(f"{fixture_id}: {reason}")
        self.fixture_id = fixture_id
        self.reason = reason


@dataclass(frozen=True)
class BiasBacktestFixture:
    """Loaded triple: input + recorded LLM payload + ground-truth label.

    ``fixture_id`` is the ``<engine>/<scenario>`` path relative to the
    fixture root, e.g. ``daily/happy_t1_trend_bullish``. It appears in
    every report row so a CI red can be located in one grep.
    """

    fixture_id: str
    fixture_dir: Path
    input_data: BaseModel
    recorded_llm: BiasRecordedLLM
    ground_truth: BiasGroundTruth


@dataclass(frozen=True)
class BiasBacktestFixtureSet:
    """One engine's loaded fixtures + the blockers that couldn't load.

    Returned by :func:`load_engine_fixture_set`. The runner consumes
    ``fixtures`` for accuracy computation and surfaces ``blockers`` in
    the report's ``blocker_fixtures`` list — non-zero blockers cause
    harness exit non-zero even if accuracy ≥ threshold.
    """

    engine_name: str
    fixture_root: Path
    fixtures: tuple[BiasBacktestFixture, ...]
    blockers: tuple[FixtureLoadError, ...]


def load_engine_fixture_set(
    *,
    fixture_root: Path,
    engine_spec: BiasEngineSpec,
) -> BiasBacktestFixtureSet:
    """Walk every immediate subdirectory of ``fixture_root`` and load one fixture per dir.

    ``fixture_root`` should already be the per-engine directory (e.g.
    ``tests/fixtures/bias/daily``); the runner's CLI handles concatenating
    the parent path. Subdirectories whose names start with ``.`` (``.gitkeep``
    parent etc.) and any non-directory entries are skipped silently.
    """
    if not fixture_root.exists():
        raise FileNotFoundError(
            f"fixture root {fixture_root} does not exist; "
            f"create it with the canonical layout under "
            f"tests/fixtures/bias/<engine>/<scenario>/"
        )
    if not fixture_root.is_dir():
        raise NotADirectoryError(f"fixture root {fixture_root} is not a directory")

    fixtures: list[BiasBacktestFixture] = []
    blockers: list[FixtureLoadError] = []
    for scenario_dir in sorted(_iter_scenario_dirs(fixture_root)):
        fixture_id = f"{engine_spec.name}/{scenario_dir.name}"
        try:
            fixture = _load_one(
                fixture_id=fixture_id,
                scenario_dir=scenario_dir,
                engine_spec=engine_spec,
            )
        except FixtureLoadError as exc:
            blockers.append(exc)
            continue
        fixtures.append(fixture)
    return BiasBacktestFixtureSet(
        engine_name=engine_spec.name,
        fixture_root=fixture_root,
        fixtures=tuple(fixtures),
        blockers=tuple(blockers),
    )


def _iter_scenario_dirs(fixture_root: Path) -> Iterator[Path]:
    for entry in fixture_root.iterdir():
        if entry.name.startswith("."):
            continue
        if not entry.is_dir():
            continue
        yield entry


def _load_one(
    *,
    fixture_id: str,
    scenario_dir: Path,
    engine_spec: BiasEngineSpec,
) -> BiasBacktestFixture:
    input_path = scenario_dir / _INPUT_FILENAME
    recorded_path = scenario_dir / _RECORDED_LLM_FILENAME
    ground_truth_path = scenario_dir / _GROUND_TRUTH_FILENAME

    if not input_path.exists():
        raise FixtureLoadError(fixture_id, f"missing {_INPUT_FILENAME}")
    if not recorded_path.exists():
        raise FixtureLoadError(fixture_id, f"missing {_RECORDED_LLM_FILENAME}")
    if not ground_truth_path.exists():
        raise FixtureLoadError(fixture_id, f"missing {_GROUND_TRUTH_FILENAME}")

    try:
        input_text = input_path.read_text(encoding="utf-8")
        input_data = engine_spec.input_type.model_validate_json(input_text)
    except ValidationError as exc:
        raise FixtureLoadError(
            fixture_id,
            f"input.json failed {engine_spec.input_type.__name__} validation: "
            f"{exc.errors()[:3]}",
        ) from exc
    except (OSError, ValueError) as exc:
        raise FixtureLoadError(fixture_id, f"input.json read failed: {exc}") from exc

    try:
        recorded = load_recorded_llm(recorded_path)
    except (FileNotFoundError, ValueError) as exc:
        raise FixtureLoadError(fixture_id, f"recorded_llm.json: {exc}") from exc

    try:
        ground_truth = load_ground_truth(ground_truth_path)
    except (FileNotFoundError, ValueError) as exc:
        raise FixtureLoadError(fixture_id, f"ground_truth.yaml: {exc}") from exc

    if recorded.engine != engine_spec.name:
        raise FixtureLoadError(
            fixture_id,
            f"recorded_llm.engine={recorded.engine!r} but harness is "
            f"running engine={engine_spec.name!r}; fixture mis-filed",
        )
    if ground_truth.engine != engine_spec.name:
        raise FixtureLoadError(
            fixture_id,
            f"ground_truth.engine={ground_truth.engine!r} but harness is "
            f"running engine={engine_spec.name!r}; fixture mis-filed",
        )

    unknown_critical = [
        name
        for name in ground_truth.critical_fields
        if name not in engine_spec.output_type.model_fields
    ]
    if unknown_critical:
        raise FixtureLoadError(
            fixture_id,
            f"ground_truth.critical_fields {unknown_critical!r} are not "
            f"{engine_spec.output_type.__name__} fields; rename or remove",
        )

    return BiasBacktestFixture(
        fixture_id=fixture_id,
        fixture_dir=scenario_dir,
        input_data=input_data,
        recorded_llm=recorded,
        ground_truth=ground_truth,
    )


__all__ = [
    "BiasBacktestFixture",
    "BiasBacktestFixtureSet",
    "FixtureLoadError",
    "load_engine_fixture_set",
]
