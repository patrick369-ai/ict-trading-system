# Session Break: M1 Real Data Slice Handoff

Date: 2026-05-03

Archive time: `2026-05-03T22:13:00+08:00` / `2026-05-03 22:13 CST`

Activity Actor: Main Session Codex

Approved By: User

## Resume Point

M1 remains in the offline, deterministic, local / fake / recorded evidence phase. The latest
integrated work adds the user's real historical `NQ 06-26` 1m data only as a small versioned
local replay slice.

Implementation commit before this archive commit:

```text
aa93b91 Add user NQ real-data replay slice
```

After this archive file is committed, resume from the latest `main` commit that includes this
session break.

## Multica Status

| Issue | Owner | Status | Notes |
| --- | --- | --- | --- |
| `INN-54` | `ict-qa-replay` | `done` | Read-only inspection of `/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv`. |
| `INN-55` | `ict-qa-replay` | `done` | Small real-data replay slice fixture integrated and verified. |
| `INN-56` | none | backlog duplicate | Duplicate auto-created from INN-54 follow-up; do not activate. |

`INN-55` agent run:

```text
bb47b655-0097-423b-b764-32d7314dabfc
```

The agent confirmed current time before work:

```text
2026-05-03T21:58:54+08:00 / 2026-05-03 21:58:54 CST
```

The agent's final issue comment confirmed no CCR was required.

## Data Policy

Raw user file:

```text
/mnt/c/Users/Patrick/Downloads/NQ_06-26_1M.csv
```

Raw file SHA256:

```text
3a3c83102c8923eac0c3939fc69b33099d166b1a35bb103213abc6fd8018700d
```

Raw file facts:

- CSV header: `Timestamp,Open,High,Low,Close,Volume,Symbol`
- Rows: 88,979 data rows.
- Symbol: `NQ 06-26`.
- Timestamp labels are treated as `America/New_York` wall-clock bar close / end labels, not UTC.
- Canonical `Candle.ts_utc` policy: close label minus one minute, then convert to UTC open time.

Repo-external corrected artifact used for sampling:

```text
/home/patrick/ict_data/m1/nq_06_26_1m_close_label/manifest.json
/home/patrick/ict_data/m1/nq_06_26_1m_close_label/nq_06_26_1m_canonical_open_ts.csv
/home/patrick/ict_data/m1/nq_06_26_1m_close_label/summary.json
```

Do not use the older repo-external artifact without the close-label minus-one-minute correction.

Committed fixture:

```text
tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv
```

Committed slice:

- Dataset id: `m1-user-nq-06-26-1m-realdata-slice`.
- Window: `2026-03-20T13:30:00+00:00` through `2026-03-20T13:49:00+00:00`.
- Size: 20 closed 1m bars.
- Slice SHA256: `e2e6f577ac6f9ec1a9b264968692b4f497bad5f9ab0406d9d7be5c280508fbd8`.
- Full raw CSV and full canonical CSV are not committed.

This fixture does not represent live feed, broker feed, external API, backtest engine, paper
broker, live broker, token / secret handling, account permission, captcha handling or real orders.

## Integrated Files

```text
docs/m1/acceptance_scenarios.md
docs/m1/runbook.md
tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
tests/fixtures/m1_replay_data.py
tests/fixtures/replay_data/local_historical_manifest.json
tests/fixtures/replay_data/local_historical_nq_06_26_1m_realdata_slice.csv
```

`M1-RP-028 User NQ Real Historical Slice Gate` was added after `M1-RP-027`, preserving scenario
number order.

## Verification

Agent worktree verification:

```text
git diff --check
python -m pytest tests/unit/data_pipeline/test_local_historical_source.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
18 passed, 1 warning

python -m pytest tests/unit/data_pipeline tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
55 passed, 1 warning
```

Main Session Codex re-ran the same focused checks after applying to `main`:

```text
git diff --cached --check
python -m pytest tests/unit/data_pipeline/test_local_historical_source.py tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
18 passed, 1 warning

python -m pytest tests/unit/data_pipeline tests/acceptance/test_m1_local_historical_data_ingestion_gate.py
55 passed, 1 warning
```

The warning is the known local `PytestConfigWarning: Unknown config option: asyncio_mode`.

## Feishu Progress

Bridge daemon was confirmed running before the progress push:

```text
Bridge status: running
channels: feishu
```

Main Session Codex sent a milestone card at `2026-05-03 22:09 CST`:

```text
message_id: om_x100b5041360cd0a8b229a91cc19768e
```

No existing Feishu configuration was edited.

## Next Step

Resume from the latest `main` commit that includes this session break. The next M1 work should use
the committed small slice as local replay evidence only. If broader real-data replay or a larger
historical dataset is needed, create a new Multica issue with separate owner, branch, write scope,
forbidden scope and explicit data policy.

Do not activate `INN-56`; it is a duplicate. Continue to keep live data, broker integration, external
API / feed, tokens, secrets and real order paths out of M1 unless the user gives separate explicit
approval and a new guarded issue is created.
