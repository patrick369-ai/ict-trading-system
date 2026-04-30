# HANDOFF — ict-trading-system

> **For the next agent picking up this project**: read this file first, then follow `CLAUDE.md` MANDATORY FIRST READ.

## Current state (2026-04-30 — **Sprint 3.4 全收口**)

> **下一步**(待 Patrick 决议):
> Sprint 3.4 setup 端到端管线收口完成 — Setup ARMED → state machine 推进 → P&L
> simulation 全栈 green。Sprint 4 候选三选一:
> 1. **Phase 5 Confluence Engine v0** — concept 类目 5 维评分骨架(conflicts #039 锁过设计约束),
>    把 atom 库存→bias→entry candidate 串成"打分 + 选最强"的 deciding layer(预计 2-3 天)
> 2. **Sprint 4.A:Setup state machine v1** — 接 LTF CISD trigger(SOP step 7)替代 v0 instant-fill;
>    bias-flip INVALIDATED 真接 daily_bias_engine signal;risk gate(max_concurrent / per_trade_risk)
>    enforcement;~3 天
> 3. **第三个 entry model** — Silver Bullet 或 ICT 2022 Model(扩 entry 库存,验证 atom 类目消费契约 #039
>    在第三模型上的稳定性);~2 天
>
> 我默认推 **(1) Confluence Engine v0** — atom 13 个 + entry 2 个 + bias engine 1 个齐了,
> 缺 deciding layer 才能走完"输入 → 决策 → 输出"完整 loop;Setup state machine v1 / 第三 entry
> model 都是已有路径的延伸,Confluence 是新角色。

> **HEAD commit**: Sprint 3.4 全收口 commit(`git log --oneline -1` 看)
> **Sprint 3.4 进度**:A ✅ + B ✅ + C ✅(E2E pipeline,3 测试) + D ✅(conflicts #040 + HANDOFF + memory)
> **测试**: 392 passed(386 unit + 3 E2E + 3 non-TV integration);TV-broker 3 environmental skip
> **mypy --strict**: clean (full repo)
> **ruff**: All checks passed

> **Sprint 3.4 浮现的"上下游问题"**(已留痕 `conflicts.md #040`):
> 1. **ARMED INVALIDATED 判据误触发** — passive limit-order 语义锁定:ARMED 只通过 tap-fill
>    / EXPIRED 退出;close-past-SL 不是 invalidation 信号(post-fill 才适用)。Bias-flip
>    INVALIDATED 路径留 enum 不接代码,v1 接 bias engine 时 wire。Patrick "早打通早发现"纪律印证。
> 2. **Multi-setup 同 bar fill 资金竞争**(隐含约束)— v0 dict 插入序决定 emit 顺序;v1 Risk
>    Manager(Phase 10)显式化 policy。本 sprint 不修。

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

## Patrick audit (2026-04-29) — 实施完整度盘点

Patrick 临关 session 前问:**"叙事部分做了么?SOP 部分做了么?concepts 目录里所有 entities 都实现了么?"** 关键 audit,**新会话续接后第一件事**就是把这个回应给 Patrick(或如他直接告知方向,跳过)。

### 盘点结果(2026-04-29)

**总览**:concepts 49 yaml / sops 31 yaml / 已实现 detector 13 个

#### Layer 1 Atoms(detector 实施度 ≈ 13/49 = 27%)

✅ **已实现**(13 个,全部 Sprint 1.A + Sprint 2 + Sprint 3.1+3.2):
- Gap 类:FVG, IFVG, BPR, OpeningGap (NWOG+NDOG)
- Delivery 类:OrderBlock, BreakerBlock
- External Liquidity 类:LiquidityPool (BSL+SSL), EqualLevels (EQH+EQL)
- Key Level 类:OTEZone
- Event 类:Displacement, StructureEvent (MSS+BOS), LiquiditySweep, CISD

❌ **未实现**(36 个 yaml,按重要性分):

| 类别 | 未实现 atom | 优先级 |
|------|------------|--------|
| **narrative**(7/7 全没做)| daily_candle_theory, mmbm, mmsm, mmxm, power_of_3, weekly_profile, weekly_range_profile | **大部分 LLM 驱动**,不走 detector 路径,等 Phase 7 v1 实施(weekly_profile 已被 daily_bias prompt v0 隐式部分消费)|
| **delivery 余下 3** | mitigation_block, propulsion_block, rejection_block | yaml 都标 tier2 deferred,Phase 6 Entry 时按需做 |
| **event 余下 3** | inducement, smt_divergence, swing_point(独立 atom) | swing_point 实际通过 `_swings.py` 提供;inducement / smt_divergence 是 Phase 5 Confluence 增强 |
| **external_liq 余下 3** | draw_on_liquidity (DOL), htf_key_levels, m90_high_low | DOL 是 Phase 5 Confluence 派生(非独立 detector);htf_key_levels Phase 5;m90 是 Phase 5 cycle 派生 |
| **gap 余下 5** | ny_opening_gap (scaffold 待 Patrick 澄清), rth_opening_gap, suspension_block, volume_imbalance, liquidity_void | rth_opening_gap / volume_imbalance / suspension_block 可加;liquidity_void 是 Phase 5 派生 |
| **key_level 余下 8** | ce, dealing_range, ipda_lookback, mean_threshold, nmo, premium_discount, rth_open, true_day_open | **大部分是属性/派生**(CE / MT 是 FVG 上的 property,已有);dealing_range / premium_discount 是 Phase 5 Confluence 派生;nmo / true_day_open / rth_open / ipda_lookback 是时间锚 calendar 派生 |
| **meta**(2/2 没做)| dxy_external_reference, intermarket_analysis | Phase 7 LLM Bias 增强用 |
| **time**(2/2 没做)| killzone, macro_window | calendar 派生,Phase 5 time engine 实施(`in_killzone` quality flag 现在 Phase 7 prompt 用) |

**结论**:已实现的 13 个是项目核心几何 + 事件 detector(系统跑端到端的最小集);未实现的 36 个分两类 — (a)派生层(应在 Phase 5 Confluence / Phase 7 Bias 实施)(b) 自构层尚未 trigger 的 atoms(等下游 Engine 真要消费时才推)。这是 atom_minimalism 的体现:不预实施未消费的 atom。

#### Layer 3 SOPs(实施度 ≈ 1/31 = 3%)

✅ **已实现**(1 个):
- `bias/daily_bias.yaml` → Sprint 1.B `bias_engine/daily.py` LLM v0

❌ **未实现**(30 个):
- **全部 entry**(8 个):ict_2022, ifvg, osok, ote, silver_bullet, turtle_soup, unicorn, venom — Phase 6 Entry Models 启动后做
- **全部 management**(3 个):position_sizing, risk_gate, trade_management — Phase 10 Risk
- **全部 review**(2 个):daily_review, post_trade_review — Phase 11+
- **bias 余下 4 个**:weekly, monthly, session, intraday_profile — Phase 7 LLM v1
- **analysis 13 个 大部分**:cisd_detection / displacement_detection / dxy_filter / economic_calendar_scan / htf_pda_detection / ipda_lookback / key_level_marking / liquidity_sweep_detection / mmxm_phase_tracking / mss_detection / smt_divergence / trading_plan_synthesis / wick_gradient — Phase 5 Confluence Engine 包装这些 SOPs

**结论**:SOPs 实施度低是预期的 — Phase 5 (Confluence) / Phase 6 (Entry) / Phase 7 v1 (Bias) / Phase 10 (Risk) / Phase 11+ (Review) 还没启动。SOP yaml = 数据(规则声明),Engine = 代码(规则执行器)— 当前只有 daily_bias_engine 一个 Engine 实例。

#### Layer 4 Engines(实施度 ≈ 2/8 ≈ 25%)

✅ **已实现**:
- `pda_engine/`(13 detector + models + base)
- `bias_engine/daily.py`(Sprint 1.B v0)

❌ **空骨架 / 未启动**:
- `confluence_engine/`(空 __init__.py)— **Sprint 3.3 下一步启动**
- `entry_engine/`(空)— Phase 6
- `risk_engine/`(空)— Phase 10
- `structure_engine/` / `liquidity_engine/` / `orderflow_engine/`(空)— 这三个我怀疑命名重复,应合到 `pda_engine` 或 `confluence_engine`,需 Patrick review
- `order_engine/` / `trade_manager/` / `dead_man_switch/`(空)— Phase 8-10 实盘管理
- `scheduler/` / `notification/`(空)— Phase 11+ 运维

### 下一步建议(待 Patrick 决议)

**A. 继续按 Sprint 3.3 Phase 5 Confluence Engine v0 推**(我之前推荐) — 这是 atom 库存的下游消费者,启动后系统首次端到端可跑(13 个 atom → confluence score → bias → entry candidate 的雏形)。

**B. 先扫荡 Layer 1 atom 余下高价值原子** — RTH Opening Gap / Volume Imbalance / Suspension Block / Killzone(time atom)各 0.5 天,补齐 atom 库存。

**C. 先做 Phase 7 LLM v1** — Weekly Bias / Session Bias / 80% 硬闸 backtest harness,差异化层加固。

**我默认 A**(端到端可跑里程碑最重要;Layer 1 缺的 atom 都是派生类,等下游真需要再做不晚)。

---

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
8. ✅ **Sprint 3.1 完成**:LiquiditySweep event detector 派生于 LiquidityPool.SWEPT(commit `9327e1b`,21/21 测试,Stop Hunt 分类 had_reversal: bool quality flag)
9. ✅ **Sprint 3.2 完成**:CISD event detector 派生于 IFVG(commit `503c3fb`,18/18 测试,sensitive_price = parent IFVG.bottom/.top)
10. ✅ **Backup mechanism 完成**:4h shift_handoff + nightly_backup → E:/ICT_Backup/InnerCircleTrader/<YYYYMMDD>/(commit `f8e3288`)+ crontab 注册 + CLAUDE.md MFR step 0 + memory `feedback_handoff_discipline` + BACKUP_RECOVERY.md
11. ✅ **Patrick audit 三问已回应**(2026-04-30):叙事 0/7 全 LLM 驱动留 Phase 7 v1 / SOP 1/31 因 Engine 大半未启 / atom 13/49 = atom_minimalism 体现(派生 + 未消费层)
12. ✅ **Sprint 3.3.A 完成**(commit `9c4cb9a`):entry_engine 脚手架(Setup/SetupModel/SetupQualityFlags/SetupState + AtomSnapshot + EntryDetectorProtocol)+ Unicorn detector v0(Breaker ∩ FVG overlap,emit ARMED,confluence sweep/MSS/displacement 走 quality flag);39 测试(16 setup + 23 Unicorn)
13. ✅ **Sprint 3.3.B 完成**(commit `66100da`):OTE detector v0(OTEZone + FVG/OB confluence,entry=0.705 sweet_spot,SL=leg_start_price±5 ticks,emit ARMED);22 测试。复用 Unicorn helpers
14. ✅ **Sprint 3.4.A 完成**(本 WIP commit):setup_engine SetupStateEngine 跨 bar 推进 ARMED→TRIGGERED→FILLED→CLOSED/EXPIRED;tap-fill / SL / TP1 partial / TP2 / EOD ADR-009;20 测试。**上下游问题 #1 浮现:ARMED INVALIDATED 误触发已修复。**
15. ✅ **Sprint 3.4.B 完成**(本 WIP commit):SetupSimulator + SimulationReport;P&L points/ticks/dollars(InstrumentSpec MNQ default);partial-weighted;13 测试
16. ✅ **Sprint 3.4.C 完成**(本 commit):E2E pytest pipeline `tests/integration/test_e2e_setup_pipeline.py`
    — 3 场 bullish/bearish/neutral 全 pass;200 bar MNQ 5m;同 fixture 与 unit 测试共用;Unicorn TP2 close +
    OTE 远离价格 EXPIRED + neutral bias 0 trade
17. ✅ **Sprint 3.4.D 完成**(本 commit):conflicts.md #040 留痕 ARMED INVALIDATED 误触发(passive limit-
    order 语义锁) + multi-setup 同 bar 资金竞争(v1 Risk Manager 显式化) + Sprint 3.4 永久教训四条
    (pre-fill / post-fill 显式分相;孤立单测 ≠ pipeline;passive 语义不只对 ARMED;arch surface 比 code 长寿)
18. Sprint 4:Phase 6 v1(Setup state machine v1 + LTF CISD trigger)+ 第三个 entry model + Confluence Engine v0 — ~2 周
19. Sprint 5+:Phase 10 Risk Manager + Phase 11+ 上线 + Paper Trading — ~5 周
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
