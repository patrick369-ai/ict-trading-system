# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-25, Claude Opus 4.7 autonomous run)

- **Phase**: 2 (FVG PILOT). Core detector implemented.
- **Last commit**: `38cfce6 pda: Phase 2 FVG+IFVG detector (30 tests green, per design doc v3)`
- **Design doc**: `docs/design/fvg_detector.md` v3 (on Patrick's desktop for review: `ICT_Reviews/`)
- **Awaiting Patrick decisions** on D1-D8 in design doc §11 + Observer Batch 1 items O-1.1 to O-1.5 (see `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log`)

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
2. Patrick review Observer Batch 1 5 items, give next-day decisions
3. Based on decisions, potentially open ADR-011 + ADR-012, update baseline v1.3 → v1.4
4. Implement `tools/visualize_pda.py` (Plotly overlay) + `tools/pine_benchmark_compare.py` + `tools/fvg_l4_demo.py` — all listed in design doc §13 steps 7-9
5. Run the 3-gate validation: 30 unit (done), Pine benchmark ≥ 70%, L4 demo runs
6. Patrick sanity check → PILOT ships

## Last known-good environment

- Python 3.12 in `.venv/`
- `ruff check src tests` → clean
- `mypy src/ tests/` → clean
- `pytest -m "not requires_tv"` → 46/46 pass
- Pre-commit hooks install pytest stubs + pydantic; cache at `~/.cache/pre-commit/`
