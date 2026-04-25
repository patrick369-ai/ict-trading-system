# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-25 12:17, post-Patrick-feedback)

- **Phase**: 2 PILOT. Code complete (30 unit + 46 total green). Awaiting Pine benchmark live-run.
- **Sync channel**: `E:\ICT Trading Workshop\` (WSL `/mnt/e/ICT Trading Workshop/`) — Patrick 直接指定的异步沟通目录
- **Patrick feedback received**: 8 项决策已落地到 `docs/PATRICK_REVIEW_RESPONSE_2026-04-25.md` + memory 决策 20
- **Only blocker for Phase 2 PILOT pass**: Patrick 配合在 TV 加载 twingall FVG 指标,我跑 `python tools/pine_benchmark_compare.py`

## Where to look for identity + context

1. **`instructions/SOUL.md`** — top priority, agent is a professional quant trader / system user
2. **`instructions/Project_Memory_and_Strategy.md`** — all 17 decisions with rationale + history
3. **`CLAUDE.md`** — mandatory first-read ordering
4. **`docs/IMPLEMENTATION_PLAN.md` v1.3** — 15-phase roadmap + ADR references
5. **`docs/design/fvg_detector.md` v3** — current Phase 2 design artifact

## Active cron jobs (session-local; re-create on new session)

- Observer hourly check: `CronCreate cron="7 * * * *" prompt="hourly observer routine"`
  - Reads `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log` latest batch
  - Appends `【实施者批注】` to any uncommented observations
  - Sends Feishu brief via `scripts/notify_feishu.py --to ou_feaaa9b3...`

## Disaster recovery

- **L1 session loss**: re-read this file + MANDATORY FIRST READ, continue
- **L2 WSL reboot**: same
- **L3 Host down**: `C:\Users\Patrick\Desktop\ICT_Backup\` nightly tarball rehydrates

## Open loop items

1. Patrick review FVG design doc v3 + decide D1-D8 (design doc §11)
2. Patrick review Observer Batch 1 5 items (Observe.log lines 52-320), give next-day decisions
3. Based on decisions, potentially open ADR-011 + ADR-012, update baseline v1.3 → v1.4
4. ~~tools/fvg_l4_demo.py, tools/visualize_pda.py, tools/pine_benchmark_compare.py~~ **DONE** (commit `de0b69c`)
5. Run Pine benchmark (requires Patrick loading twingall indicator on TV chart):
   `python tools/pine_benchmark_compare.py --symbol MNQ1! --tf 5m --count 500`
6. Patrick open Plotly HTML (most recent in `data/viz/`) for visual sanity check
7. Discuss the 81%-inversion finding below — likely needs detector rule tightening
8. PILOT passes → commit + §10 YAML reconcile + baseline bump

## ⚠ Phase 2 calibration finding (2026-04-25 02:30, flagged for Patrick decision)

Ran `tools/fvg_l4_demo.py --live-only --count 500` on MNQ1! 1m (really 300
bars ≈ 5 hours delivered by TV). Output:

- **37 FVG** detected / **30 IFVG** spawned / **81% inversion rate**

This is almost certainly too loose. Root cause hypotheses:

1. **Timeframe too low** — 1m has noise; Patrick typically reads 5m / 15m FVGs.
   ICT trader intuition says inversion should be rare high-quality signal,
   not majority behavior.
2. **close-through rule too permissive** — `bar.close < fvg.bottom` triggers
   even on a single-bar spike that doesn't represent "change of state of
   delivery". Alternative: require (a) body_top fully below, OR (b) also
   flag `had_displacement_on_invert=True` as hard filter, OR (c) require
   2 consecutive closes past.
3. **MNQ futures noise** — continuous contract rollover / off-hours thin
   volume producing false inversions.

Patrick needs to decide next-day:
- Raise TF to 5m as Phase 2 minimum? (Aligns with baseline task table
  "NQ 过去 1 个月 5m 数据 sanity check" original intent.)
- Tighten inversion rule with body-or-displacement gate?
- Or keep loose and let Pine benchmark + visual sanity check tell us how off
  we are from twingall's indicator?

**Recommendation**: Run Pine benchmark first on 5m (not 1m). If code vs
Pine diverges a lot on 5m too, tighten rule. If 5m is close, the issue
was just 1m noise and we document "PILOT is 5m+ timeframe scope".

**UPDATE 2026-04-25 02:40 — ran 5m × 500 live**: 58 FVG, 48 inverted = 83%.
Essentially same rate as 1m (81%). **Confirms the issue is detector rule,
not timeframe**. Recommended fix (awaiting Patrick's call):

- Tighten INVERTED trigger to require BOTH `close < bottom` AND inverting
  bar displacement (high-low ≥ 1.5 × ATR14). This matches Patrick's Q4
  phrasing "实体填补并 displacement(close 突破)" more literally —
  displacement *and* close through, not just close through.
- Code diff size: ~10 lines in `pda_engine/fvg.py::_body_closes_through`.
- Re-test gate: inversion rate should drop to ~20-30% on 5m if the rule
  is right. If still > 50% → revisit (maybe require 2 consecutive closes,
  or the classic "body fully past the edge").

## Last known-good environment

- Python 3.12 in `.venv/`
- `ruff check src tests` → clean
- `mypy src/ tests/` → clean
- `pytest -m "not requires_tv"` → 46/46 pass
- Pre-commit hooks install pytest stubs + pydantic; cache at `~/.cache/pre-commit/`
