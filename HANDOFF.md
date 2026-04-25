# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-25 19:45, post-Pine-benchmark + Decision #21)

- **Phase**: 2 PILOT — Pine 基准硬闸 ✅ PASS (92.75%, margin 22.75pp)
- **Latest commit**: `d2e10cc` — pda: FVG detector v4 (Pine 闭环 + Decision #21)
- **PILOT 剩余 gate**(design doc §13):
  - L4 demo 跑通(`tools/fvg_l4_demo.py`,**进行中**)
  - 视觉 sanity check(6 TF HTML 已生成在 `data/viz_pda/`,等 Patrick 看)
- **Sync channel**: `E:\ICT Trading Workshop\` (WSL `/mnt/e/ICT Trading Workshop/`)

## Where to look for identity + context

1. **`instructions/SOUL.md`** — top priority, agent is a professional quant trader / system user
2. **`instructions/Project_Memory_and_Strategy.md`** — 21 decisions with rationale + history (latest = #21 FVG identification/quality split)
3. **`CLAUDE.md`** — mandatory first-read ordering
4. **`docs/IMPLEMENTATION_PLAN.md` v1.3** — 15-phase roadmap + ADR references
5. **`docs/design/fvg_detector.md` v4** — current Phase 2 design artifact (with §3.7 铁则 + §15 Pine 矩阵)

## Decision #21 铁则(本次会话锁定,跨 detector 适用)

> **FVG / PDA 识别 = 纯几何 + session-break。形态 / displacement / killzone / HTF / 位置全部是 quality flag,不是 emit 条件。**
> NWOG / NDOG 是独立 PDA(Phase 5),不是被 FVG detector "过滤"的 — 跨 session-break 几何空缺归属它们,**不丢失**。

任何"K 线形态过滤" / "displacement 必需" / "在 killzone 才识别"的 detector 代码必须先升 design doc + Memory 决策 + Patrick 签字才能加。详见:
- `~/.claude/projects/-home-patrick-InnerCircleTrader/memory/feedback_fvg_identification_vs_quality.md`(跨会话 memory)
- `instructions/Project_Memory_and_Strategy.md` Decision #21
- `docs/design/fvg_detector.md` §3.7

## Pine benchmark 当前对齐

- 工具:`tools/pine_benchmark_compare.py`
- 报告:`data/reports/pine_alignment_MNQ1_5m_20260425_192740.json`
- 数据:MNQ1! 5m, 500 bars (~26 hours), 67 Pine zones in window
- 结果:matched=64, missed=3, extras=2, **alignment 92.75%**, hard-gate 70% PASS
- 剩余 3 missed:2 个跨 17:00 ET 日结算(NDOG 范畴,Phase 5 识别);1 个 1.25-tick OHLCV 漂移(数据源差,detector 层无解)

## Disaster recovery

- **L1 session loss**: re-read this file + MANDATORY FIRST READ, continue
- **L2 WSL reboot**: same
- **L3 Host down**: `C:\Users\Patrick\Desktop\ICT_Backup\` nightly tarball (run by `~/InnerCircleTrader/HANDOFF/nightly_backup.sh`)
- **L4 Project corruption**: `~/InnerCircleTrader/HANDOFF/snapshot.sh` 产出 `.tar.gz` 到 `/mnt/c/Users/Patrick/Desktop/ICT_Backup/`

## Active cron jobs (session-local; re-create on new session)

- Observer hourly check: `CronCreate cron="7 * * * *" prompt="hourly observer routine"`
  - Reads `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log` latest batch
  - Appends `【实施者批注】` to any uncommented observations
  - Sends Feishu brief via `scripts/notify_feishu.py --to ou_feaaa9b3...`

## Open loop items

1. **L4 demo**(进行中) — 写 + 跑 `tools/fvg_l4_demo.py`,验证 detector 输出可驱动 paper-entry 链路
2. Patrick 视觉 sanity check 6 TF HTML(`data/viz_pda/`)— Daily / 4h / 1h / 15m / 5m / 1m 各一份,DST-aware NY ET
3. M3 数据漂移(可选追溯) — TV 图表合约月份 vs MCP 拉取的 `MNQ1!` 是否同一月,1.25 tick 差从哪来
4. Patrick review `docs/PATRICK_REVIEW_RESPONSE_2026-04-25.md` 8 项决策中标 ★ 的:Daily Bias 80%+ 硬闸 → Phase 7 知识 base 重建(Weekly Profile 12 分支 + Daily Candle Theory)
5. Observer Batch 1 五条:O-1.1/O-1.5 待 Patrick 决策是否升 ADR-011/012 + baseline v1.3 → v1.4
6. PILOT 全部 gate 通过后:§10 YAML reconcile + baseline bump(Phase 2 → Phase 3)

## Last known-good environment

- Python 3.12 in `.venv/`
- `ruff check src tests scripts tools` → clean
- `mypy --strict --ignore-missing-imports` (pre-commit hooks) → clean
- `pytest tests/unit/pda` → 30/30 pass
- `pytest tests/` → 49/49 unit + integration green; 3 TV broker e2e failures are environmental (UI element not found),与本次无关
- Pre-commit hooks install pytest stubs + pydantic;cache at `~/.cache/pre-commit/`

## Key technical landmarks

| Topic | File |
|---|---|
| Detector 主体 | `src/ict_trader/pda_engine/fvg.py` |
| Detector data structures | `src/ict_trader/pda_engine/models.py` |
| FVG/IFVG state machine 单测 | `tests/unit/pda/test_fvg.py` (30 cases) |
| Pine benchmark | `tools/pine_benchmark_compare.py` |
| 6 TF 可视化 | `tools/visualize_pda.py` |
| 差异分析工具集 | `scripts/diff_*.py`, `scripts/diag_pine_*.py`, `scripts/visualize_diffs.py` |
| BrokerAdapter | `src/ict_trader/adapters/broker/` |
| MCP client | `src/ict_trader/adapters/mcp/client.py` (16 MiB stdio buffer for verbose Pine pulls) |

## Glossary 速查

- **FVG** = Fair Value Gap;三 K 线几何空缺 imbalance PDA(Phase 2)
- **NWOG / NDOG** = New Week / New Day Opening Gap;周末/日结算 session 切换 gap PDA(Phase 5)
- **CE** = Consequent Encroachment;FVG 50% 中点
- **BISI / SIBI** = Buyside / Sellside Imbalance(FVG 方向变体)
- **IFVG** = Inverted FVG;原 FVG 被 body close-through 后的对偶结构
- **OB / Breaker / Unicorn** = 后续 Phase entries
- **DOL** = Draw on Liquidity;价格趋向的流动性目标
