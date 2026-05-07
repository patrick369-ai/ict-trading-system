# Bias backtest harness fixture schema (v0.1)

Owner: `ict-qa-replay`. Spec: `docs/m2/bias_backtest_harness_contract.md` §2.

This directory holds the per-engine fixture sets consumed by
`python -m tests.harness.bias.runner`. Each fixture is a triple under
`<engine>/<scenario>/`:

```
tests/fixtures/bias/
├── SCHEMA.md                       # this file
├── manifest.template.json          # template manifest (copy + populate when freezing)
├── daily/
│   ├── .gitkeep
│   └── example_happy_t1_trend_bullish/
│       ├── input.json              # DailyBiasInput.model_dump_json()
│       ├── recorded_llm.json       # sanitized LLM raw text + meta
│       └── ground_truth.yaml       # manual reviewer label
├── weekly/.gitkeep                 # B1 — wired when WeeklyBiasInput / Output land
├── session/.gitkeep                # B2
├── intraday/.gitkeep               # B3
└── aggregator/.gitkeep             # B4 — different shape (5-tuple)
```

## Production fixture targets (v0)

Per spec §2.6 stratification + Patrick lock:

| Engine | minimum count | mix |
| --- | --- | --- |
| daily | ≥ 50 | happy ≥20, boundary ≥15, edge ≥10, failure ≥5 |
| weekly | ≥ 50 | same |
| session | ≥ 50 | same |
| intraday | ≥ 50 | same |
| aggregator | ≥ 30 | happy_aligned ≥12, disagreement ≥8, fail_closed ≥6, dol_stack ≥4, regime_drift ≥2 |

These counts are **targets**; data collection is wallclock-slow QA work
explicitly out-of-scope for `INN-167` (the harness landing issue). The
`example_*` directory under each engine carries one canonical fixture so
the harness can be smoke-tested before production fixtures land.

## `input.json` shape

JSON dump of the engine's input Pydantic model (e.g. `DailyBiasInput`).
The harness loader passes the file's text to
`engine_spec.input_type.model_validate_json(text)`; any Pydantic
validation error becomes a fixture-level **blocker** (not a fixture
fail), per spec §1.1.8.

Authoring tip: build the input in a Python REPL, then
`print(my_input.model_dump_json(indent=2))` and paste into the file.

## `recorded_llm.json` shape

Sanitized recorded LLM payload. Schema version
`m2.bias_harness.recorded_llm.v1`. Required fields:

| field | notes |
| --- | --- |
| `schema_version` | must equal `m2.bias_harness.recorded_llm.v1` |
| `engine` | must match the parent directory name |
| `scenario` | must match the fixture directory name |
| `model_tier_at_record` | one of `daily_bias` / `weekly_bias` / `session_bias` / `intraday_bias` |
| `tier_short_at_record` | `sonnet` / `opus` / `haiku` |
| `provider_at_record` | `deepseek` / `anthropic_primary` / `anthropic_backup` / `gemini` |
| `model_at_record` | concrete provider model id (e.g. `deepseek-chat`) |
| `recorded_at` | ISO-8601 timezone-aware (e.g. `2026-05-10T12:34:00+00:00`) |
| `recorded_by` | reviewer identifier — usually `QA-Patrick` or an agent id |
| `raw_text` | non-empty raw LLM response string (may contain ` ```json ` fences; harness re-uses engine `_extract_json_blob`) |
| `input_tokens_at_record` | optional int |
| `output_tokens_at_record` | optional int |
| `sanitization_notes` | required list (use `[]` if "no modification required") |

Sanitization rules (spec §2.7) — reviewer must verify before commit:

1. No real-world PnL or position history in `narrative_reason` etc.
2. No API key / secret / internal prompt revision id in `raw_text`.
3. No real client / firm / instrument routing detail.
4. No future-dated leak of unmerged plans.

## `ground_truth.yaml` shape

Reviewer-authored manual label. Schema version
`m2.bias_harness.ground_truth.v1`. The 80% gate uses
`critical_fields` only; `soft_fields` flow into the report's per-fixture
detail and may drive substring containment / range checks but never fail
the gate.

```yaml
schema_version: m2.bias_harness.ground_truth.v1
engine: daily                         # must match directory
scenario: happy_t1_trend_bullish      # must match directory
labeled_at: "2026-05-12T09:00:00+08:00"
labeled_by: Patrick
label_method: manual                  # v0 only allows "manual" (spec §2.5)
critical_fields:
  bias_direction: BULLISH
  expected_day_type: T1_TREND_BULLISH_OLHC
soft_fields:
  confidence_min: 0.6
  confidence_max: 0.85
  draw_on_liquidity_target: "18250.00"
rationale: >
  Mon Tue continuation; weekly profile VII midweek rally;
  daily trend bullish per OLHC structure.
expected_failure_kind: null
```

For an `expected_failure_kind` fixture (e.g. LLM returns malformed
JSON), set `critical_fields: {}` and put a substring of the warning tag
in `expected_failure_kind` (e.g. `"parse_error"`). The harness will pass
the fixture iff the engine returned `bias_direction=NEUTRAL` AND emitted
a warning containing that substring (case-insensitive).

## Critical fields locked per engine (spec §4.2)

These are loaded from `tests/harness/bias/registry.py`. Changes require
a CCR + spec revision:

| Engine | Critical fields |
| --- | --- |
| daily | `bias_direction`, `expected_day_type` |
| weekly | `bias_direction`, `matched_weekly_profile`, `current_price_position` |
| session | `bias_direction`, `session` |
| intraday | `bias_direction`, `matched_daily_profile`, `recommended_entry_models` |

Today only `daily` is wired (the other rows are placeholders pending
B1-B4 merge — the harness will reject `--engine weekly|session|intraday`
until they land).

## Failure semantics (spec §9.1)

* Engine returns `NEUTRAL` (parse fail / chain exhausted) on a happy
  fixture → fixture **fail**.
* Engine returns `NEUTRAL` + matching warning tag on a failure fixture →
  fixture **pass**.
* Fixture's `input.json` / `recorded_llm.json` / `ground_truth.yaml`
  malformed → **blocker** (separate from accuracy fails; ALWAYS exits
  the harness non-zero, even if accuracy ≥ threshold).
* `ground_truth.yaml` declares a critical field name that isn't on the
  engine output → **blocker** (catches a typo before it silently passes).

## CLI entry

```bash
python -m tests.harness.bias.runner \
    --engine daily \
    --fixture-dir tests/fixtures/bias \
    --report-out reports/bias_backtest/$(date -u +%Y%m%dT%H%M%S).json
```

Exit codes: 0 = pass, 1 = below 80% gate, 2 = blocker fixture present.
