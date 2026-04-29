# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-29 — Sprint 1.A + 1.B + 2 全收口;atom 库存满,259/259 测试)

> **两个连续战略调整**:
> - **Decision #26**(2026-04-28):Pine→Python 全栈替代 from-scratch detector
> - **Decision #27**(2026-04-28):Taxonomy v2.1 重构 — 5 层架构 + 7 类 ~50 atoms + corpus 重组
> 详见 `/mnt/e/ICT Trading Workshop/{Decision_26_Strategic_Pivot_Master,Taxonomy_v2.1_Architecture_Layered}.md` + ADR-005 + IMPLEMENTATION_PLAN v1.6 + GLOSSARY v2.0。

- **Phase**: **战略 pivot 进行中**(Sprint 0 propagation + Sprint 1 启动准备)
- **Decision #26 状态**:Sprint 0 全局 propagation 进行中(本 commit 即落地)
- **保留资产**(沉没成本不是全部沉没):
  - Pydantic schema(OrderBlock / FVG / IFVG / Displacement / OBState / OBFormationType / state machine / quality flags / model_validator / None convention)
  - 62 单测(Phase 2 30 + Phase 3.OB v2 32)作 black-box behavioral specs
  - 知识库 yaml 概念定义 + ICT canonical reference
  - L4 schema bridge(`tools/ob_l4_demo.py` `_build_order_from_ob`)
  - Phase 0/1 全部基础设施(broker / data pipeline / TV MCP)
- **重做范围**(Sprint 1 启动):
  - `pda_engine/fvg.py` + `ifvg.py` v3 — Pine twingall(workshop pinescript 已有)
  - `pda_engine/order_block.py` v3 — 待 Patrick 协助挑 OB Pine 候选 ★
  - `pda_engine/displacement.py` v3 — 可能 absorb / 独立 Pine
- **加速计划**:
  - Sprint 1.A:Phase 2/3 redo + Phase 3 后续起手(~5-6 天)
  - Sprint 1.B(并行):Phase 7 Daily Bias LLM 启动(~3 天)
  - Sprint 2:Phase 3 后续 4 detectors + Phase 7 迭代
  - Sprint 3:Phase 4 全部 + Phase 5 Confluence v0
  - Sprint 4:Phase 6 Entry Models + Phase 5/7 完善
  - Sprint 5+:Phase 10 Risk + Paper Trading
- **Phase 7 LLM Daily Bias 本周启动**(独立于 detector 进度,真差异化层最早触水)
- **Sync channel**: `E:\ICT Trading Workshop\` (WSL `/mnt/e/ICT Trading Workshop/`)
- **No git remote**:本项目无 GitHub origin;L3 灾备走 tarball (`/mnt/c/Users/Patrick/Desktop/ICT_Backup/`)

### Pivot 前完成的工作(保留资产 / Sprint 1 redo via Pine)
- ✅ Phase 2 FVG + IFVG detector (commit `d2e10cc`,Pine alignment 92.75% via twingall)— **schema/test 保留,detector 内部 v3 redo via Pine 翻译 twingall**
- ✅ Phase 3.OB + Displacement detector (commits `bcae61b` / `3dbe692` v2)— **schema/test 保留,detector 内部 v3 redo via Pine**
- ✅ Phase 1 broker / data pipeline / TV MCP — **全部保留,Phase 1 是真差异化层**
- ✅ Phase 0 infrastructure — 全部保留

## Where to look for identity + context

1. **`instructions/SOUL.md`** — top priority, agent is a professional quant trader / system user
2. **`instructions/Project_Memory_and_Strategy.md`** — 21 decisions with rationale + history (latest = #21 FVG identification/quality split)
3. **`CLAUDE.md`** — mandatory first-read ordering
4. **`docs/IMPLEMENTATION_PLAN.md` v1.3** — 15-phase roadmap + ADR references
5. **`docs/design/fvg_detector.md` v4** — current Phase 2 design artifact (with §3.7 铁则 + §15 Pine 矩阵)

## Decision #21/#23/#24/#25/#26/#27 铁则(跨 detector 适用)

> **Decision #26**(2026-04-28 战略 pivot):所有 detector 走 Pine→Python 翻译路径(包括已完成 Phase 2/3)。Phase 5/6/7 主线加速;Phase 7 LLM Daily Bias Sprint 1 即启动。详见 `/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md` + ADR-005 + `docs/PINE_TO_PYTHON_METHODOLOGY.md`。
>
> **Decision #27**(2026-04-28 Taxonomy v2.1):5 层架构(Atoms / Detectors / SOPs / Engines / System)+ 7 类 ~50 atoms 显式化;6 子目录(`gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/`)+ time/ + meta/;14 新 atom yaml + 1 SOP(trading_plan_synthesis);Stop Hunt 作 LS variant;MMSM 独立;Inducement / BOS / Swing Point 独立。详见 `/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md` + GLOSSARY v2.0 + IMPLEMENTATION_PLAN v1.6 + conflicts.md #035。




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

## Active cron jobs (system-level, persists across sessions, Asia/Shanghai)

| cron | command | purpose |
|------|---------|---------|
| `0 0,4,8,12,16,20 * * *` | `~/InnerCircleTrader/HANDOFF/shift_handoff.sh` | 4h 交接班(session/context/memory artifacts → E:/ICT_Backup/InnerCircleTrader/<YYYYMMDD>/);Feishu 推送通知 |
| `17 3 * * *` | `~/InnerCircleTrader/HANDOFF/nightly_backup.sh` | Nightly L3 灾备(全 repo + Feishu 凭证 tarball) |

**Logs**: `/tmp/shift_handoff.log` + `/tmp/nightly_backup.log`
**Manual force-run**: 直接调脚本(脚本支持 idempotent re-run)
**Documentation**: `/mnt/e/ICT Trading Workshop/ICT_Backup/InnerCircleTrader/BACKUP_RECOVERY.md`

### Cross-session handoff rules (永久铁律)
1. Commit before pause / 4h boundary(WIP commit OK,subject 前缀 `WIP:`)
2. Mirror TaskCreate in-flight state → HANDOFF.md "Open loop items"
3. Pause 时 HANDOFF.md "Current state" 顶必含"下一步:<具体动作>"

详见 memory `feedback_handoff_discipline.md`。

## Open loop items

1. ✅ **Sprint 1.A.1 完成**:FVG / IFVG v3 docstring + Pine line anchor 锚定(twingall MPL 2.0,commit 585c8af)
2. ✅ **Sprint 1.A.2 完成**:Order Block v3 LuxAlgo Pine→Python(commit 75d5068,18/18 测试)
3. ✅ **Sprint 1.A.3 完成**:Breaker via OB.breaker 派生路径(commit 465d632,21/21 测试,conflicts.md #036)
4. ✅ **Sprint 1.A.4 完成**:MSS + BOS combined detector via LuxAlgo Pine(commit 393a448,21/21 测试,conflicts.md #037)
   - 共享 `_swings.py` 与 OB detector 避免重复 swing scan
   - 2 个 backfill API:`backfill_ob_formation_type` + `backfill_breaker_mss_confirmed`
   - dir state machine validator 强制 MSS=reversal / BOS=continuation 语义一致性
5. ✅ **Sprint 1.A.5 完成**:BSL / SSL via 1:1 swing 映射(本 commit,20/20 测试,conflicts.md #038)
   - **Patrick 2026-04-29 双锁**:(a) 反 cluster aggregation,1 swing → 1 pool entity (b) 状态机仅 ACTIVE / SWEPT,无 tier
   - 单一 `LiquidityPool` model + `pool_type: BSL|SSL` enum + direction lock validator
   - `swept_by_bar_close: bool | None` quality flag 区分 wick-only-sweep vs body-close-through
   - EQH/EQL 留作独立 atom 后续 sprint(不嵌入 BSL 几何)
6. ✅ **Sprint 2 全收口**(本 commit,2026-04-29)— atom 库存 4 个新原子全部落地:
   - 2.1 BPR(FVG bullish ∩ FVG bearish overlap;`bpr.py`,20/20 测试)
   - 2.2 NWOG/NDOG(共享 OpeningGapDetector,timestamp gap 分类 24h 边界;`opening_gap.py`,20/20 测试)
   - 2.3 OTE Fib zone(swing-pair 62%-79% Fib 几何;ICT canonical Fib 锁;`ote_zone.py`,20/20 测试)
   - 2.4 EQH/EQL(LiquidityPool 集合上做聚类;Patrick BSL/SSL 锁要求独立 atom;`equal_levels.py`,23/23 测试)
   - **全部遵循 atom_minimalism**:1:1 entity per source unit;状态机 ≤ 2 状态;quality flag 暗记 subdivisions
7. ✅ **Sprint 1.B 完成**:Phase 7 Daily Bias LLM v0 — `LLMClient`(Anthropic 主+备 key + Gemini fallback,Pydantic v2 yaml config,prompt cache `cache_control` ephemeral,30s timeout × 3 retry,模型 tier 路由 daily_bias→sonnet)+ `DailyBiasEngine`(input/output Pydantic v2 模型 + Decision #21 trigger/quality 分离 + JSON-schema strict prompt + fail-safe NEUTRAL parsing)+ prompt v0(`prompts/daily_bias_v0.md`)+ 25 单测 mock 路径(NO real API);commit `6e413fb`。**v1 deferred**:keep_alive 4-min 轮询、weekly/session/intraday bias engines、80% 硬闸 backtest harness、Redis caching、飞书通知、prev-day stale fallback。
8. **★ 串行下一步 — Sprint 3 自构层**:Phase 4 余下 detector(LiquiditySweep / CISD)+ Phase 5 Confluence Engine v0 — ~1 周
9. Sprint 3:Phase 4 全部 detectors + Phase 5 Confluence Engine v0 — ~1 周
9. Sprint 4:Phase 6 Entry Models + Phase 5 v1 + Phase 7 完善 — ~2 周
10. Sprint 5+:Phase 10 Risk Manager + Phase 11+ 上线 + Paper Trading — ~5 周
11. ✅ **test_sanity yaml 计数 drift 修复**(本 commit):exact match → ≥ floor (49 concepts / 31 SOPs at present);Decision #27 corpus growth 友好
12. M3 数据漂移(可选追溯) — TV 图表合约月份 vs MCP 拉取的 `MNQ1!` 是否同一月,1.25 tick 差从哪来
13. Patrick review #5 ★ Daily Bias 80%+ 硬闸 — Phase 7 路径直接 cover;Sprint 1.B 启动后,3 项 OPEN_QUESTIONS 走 LLM prompt 验证
14. Observer Batch 1 五条:O-1.1/O-1.5 待 Patrick 决策是否升 ADR-011/012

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
