# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-28 — OB v2 整改完成,等 Patrick final pass + 选定代码漂移路径)

- **Phase**: 3 — Order Block detector 实施完成,Patrick OB 整体 review 完成 → v2 整改产出(Decision #25 / conflicts #019-r1)
- **Phase 2 PILOT**: ✅ Pine alignment 92.75%, Decision #21 锁定(commit `d2e10cc`)
- **Phase 3 progress**:
  - ✅ Displacement detector (commit `f248c38`) — 19 tests + (II) anchor-parametrized
  - ✅ Order Block detector (commit `bcae61b`) — 30 tests + 4 variants + state machine(基于 v1 spec)
  - ✅ L4 demo schema bridge — 4/4 eligible OB → valid Order
  - ✅ Patrick OB 整体 review(2026-04-27)→ v2 整改产出:doc/yaml/conflicts.md 三件套 + 修改清单(uncommitted)
  - ⏳ **Patrick final pass v2 doc + 选定代码漂移处理路径(A/B/C)**
  - ⏳ Patrick 视觉 sanity check(原 v1 输出仍可用,整改不动几何识别)
  - ⏳ **Phase 3 next**: Breaker → Propulsion → Unicorn → OTE(等 OB v2 final pass)
- **OB v2 整改要点**(Decision #25 / conflicts #019-r1):
  - reversal/continuation 分类延后 Phase 4(formation_type=UNCLASSIFIED 默认)
  - `_find_cluster` 加 `truncated_at_data_start`
  - 删除 OBState.MITIGATED(stop hunt 误判)+ 新增 `had_stop_hunt_through_ob` quality flag
  - `sweep_strength: Decimal` → `swept_liquidity_before: bool` + Pydantic validator
  - 架构级 quality flag 填充时序 convention(§3.8,推广所有 PDA)
  - 测试矩阵 30 → 32(+T31 +T32 +T20b -T21,T20 修)
- **代码漂移**:v2 spec 与现 commit 已经领先,未追改 `models.py` / `order_block.py` / `test_order_block.py` / `visualize_ob.py`
- **Pine benchmark 路径调整**(Decision #24):LuxAlgo SMC 口径不匹配 ICT-canonical candle-OB,Phase 3 跳 Pine benchmark 70% 硬闸,改 L4 + 视觉 sanity
- **Sync channel**: `E:\ICT Trading Workshop\` (WSL `/mnt/e/ICT Trading Workshop/`)

## Where to look for identity + context

1. **`instructions/SOUL.md`** — top priority, agent is a professional quant trader / system user
2. **`instructions/Project_Memory_and_Strategy.md`** — 21 decisions with rationale + history (latest = #21 FVG identification/quality split)
3. **`CLAUDE.md`** — mandatory first-read ordering
4. **`docs/IMPLEMENTATION_PLAN.md` v1.3** — 15-phase roadmap + ADR references
5. **`docs/design/fvg_detector.md` v4** — current Phase 2 design artifact (with §3.7 铁则 + §15 Pine 矩阵)

## Decision #21/#23/#24/#25 铁则(跨 detector 适用)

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

1. **★ Patrick OB v2 final pass + 选定代码漂移路径**(本次 session 阻塞项)
   - Review:`/mnt/e/ICT Trading Workshop/{order_block_design.md, order_block.yaml, conflicts.md, OB_Remediation_v2_Checklist.md}`
   - 决定:(A) doc-only follow-up / (B) 立即代码层一并改 / (C) 先用现 v1 视觉 sanity 通过再切代码 → 我倾向 C → A
   - 决定:commit 拆 2 份(doc + yaml/conflicts.md)还是 3 份(分 design 多次 commit)
2. **Patrick 视觉 sanity check** — Phase 3.OB L4 demo 输出 + OB 6 TF HTML(整改不动几何识别,v1 输出仍有效)
3. Phase 3 next:**Breaker detector**(下一 PDA)— 等 OB v2 final pass + 代码漂移处理后启动;起点是 `knowledge/concepts/pda/breaker_block.yaml` 可翻译性诊断
4. (备用)若视觉 sanity 不过 → 回 Phase 3.OB 修 detector(主要可能是 cluster 算法 / sweep 简化版调整)
5. Phase 4 上线后回头切 OB sweep 真版(简化版替换);Phase 4 MSS 上线后做 formation_type 回填(Decision #25 / #019-r1 §3.7)
6. M3 数据漂移(可选追溯) — TV 图表合约月份 vs MCP 拉取的 `MNQ1!` 是否同一月,1.25 tick 差从哪来
7. Patrick review #5 ★ Daily Bias 80%+ 硬闸 → Phase 7 知识 base 已沉淀(commit `7d5ab82`),3 项 OPEN_QUESTIONS 待答(`/mnt/e/ICT Trading Workshop/知识沉淀_OPEN_QUESTIONS.md`)
8. Observer Batch 1 五条:O-1.1/O-1.5 待 Patrick 决策是否升 ADR-011/012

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
| FVG / IFVG detector | `src/ict_trader/pda_engine/fvg.py` |
| Order Block detector | `src/ict_trader/pda_engine/order_block.py` (v1 spec — v2 漂移待追改) |
| Displacement detector | `src/ict_trader/pda_engine/displacement.py` |
| Detector data structures | `src/ict_trader/pda_engine/models.py` (OB 字段 v2 漂移待追改) |
| OB design doc | `docs/design/order_block.md` v2 |
| OB L2 yaml | `knowledge/concepts/pda/order_block.yaml` v1.2 |
| FVG/IFVG state machine 单测 | `tests/unit/pda/test_fvg.py` (30 cases) |
| OB 单测 | `tests/unit/pda/test_order_block.py` (30 cases — v1 spec,v2 应 32) |
| Pine benchmark | `tools/pine_benchmark_compare.py` |
| 6 TF 可视化 | `tools/visualize_pda.py` (FVG), `tools/visualize_ob.py` (OB) |
| OB inspect / top-N 工具 | `scripts/ob_inspect.py`, `scripts/ob_top_n_coords.py` (一次性诊断脚本,2026-04-27 新增) |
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
