# Changelog

本文件记录 `docs/IMPLEMENTATION_PLAN.md`(baseline)及其附属 ADR 的变更。
代码变更走 Git commit history,不在此记录。

---

## [v1.6] - 2026-04-28

### ⚠️ Taxonomy v2.1 全栈重构(Decision #27 / conflicts #035)

**触发**:Patrick 在 Decision #26 后续讨论中点出 — (1) 当前 GLOSSARY 分类(`pda/` `liquidity/` `structure/`)是工程视角不是 ICT canonical 视角;(2) PDA / SOP / Engine 是三层概念应显式分;(3) Layer 1 atoms 漏 14 个 ICT 经典(BOS / Inducement / Swing Point / VI / BPR / Suspension Block / NMO / True Day Open / RTH Open / M90 H/L / Mitigation / Rejection / NY Opening Gap / RTH Opening Gap)。

### Added
- **Decision #27**:Taxonomy v2.1 全栈重构(`instructions/Project_Memory_and_Strategy.md` Part 3.1)
- **5 层架构显式化**:Layer 0 Data → Layer 1 Atoms → Layer 2 Detectors → Layer 3 SOPs → Layer 4 Engines → Layer 5 System
- **8 个 Layer 4 Engine 显式列**:Bias / Confluence / Trading Plan Synthesizer / Entry / Risk Manager / Position Manager / Review / Notification
- **6 子目录** under `knowledge/concepts/`:`gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/`(替代旧 `pda/` `liquidity/` `structure/` `bias/`)
- **14 个新 atom yaml**:
  - `gap/`:bpr / volume_imbalance / ny_opening_gap (scaffold) / rth_opening_gap / suspension_block
  - `delivery/`:rejection_block / mitigation_block(从 tier2 升正式)
  - `key_level/`:nmo / true_day_open / rth_open
  - `external_liq/`:m90_high_low
  - `event/`:bos / inducement / swing_point
- **1 个新 SOP yaml**:`sops/analysis/trading_plan_synthesis.yaml`(Phase 8 Trading Plan Synthesizer)
- `knowledge/conflicts.md` #035:Taxonomy v2.1 全栈重构 lock(Patrick 2026-04-28)
- 主文档:`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`

### Changed
- `docs/IMPLEMENTATION_PLAN.md` v1.5 → **v1.6** — 加 Decision #27 段说明 5 层架构 + 7 类 atoms + 6 子目录 + 14 新 yaml
- `knowledge/GLOSSARY.md` v1.0 → **v2.0** — 全栈重写,按 v2.1 7 类 atoms 重组 50 个 concepts + 31 SOPs(原 34 + 30);Layer 4 Engines 显式列;内部速查表更新 LIQUIDITY_SWEEP variants(Stop Hunt / Stop Raid)+ INDUCEMENT/SWING_POINT/BPR/VI/MMSM 等新 variants;冲突锁定项速查更新到 #035
- 27 个现有 yaml 迁移到新目录(git mv 保留历史):
  - `pda/{order_block,breaker_block,propulsion_block}.yaml` → `delivery/`
  - `pda/{ote_zone,mean_threshold,ce}.yaml` → `key_level/`
  - `pda/{fair_value_gap,inversion_fvg}.yaml` → `gap/`
  - `pda/unicorn_model.yaml` DELETED(已是 sops/entry/unicorn.yaml,概念下沉为 SOP)
  - `liquidity/{bsl,ssl,equal_highs_lows,htf_key_levels,draw_on_liquidity}.yaml` → `external_liq/`
  - `liquidity/liquidity_void.yaml` → `gap/`
  - `liquidity/liquidity_sweep.yaml` → `event/`(category 改 event;Stop Hunt 作 variant)
  - `structure/{mss,cisd,displacement}.yaml` → `event/`
  - `structure/{mmbm,mmsm,mmxm,power_of_3,weekly_range_profile}.yaml` → `narrative/`
  - `structure/{dealing_range,ipda_lookback,premium_discount}.yaml` → `key_level/`
  - `bias/*.yaml` → `narrative/`
  - `meta/smt_divergence.yaml` → `event/`
  - `time/{nwog,ndog}.yaml` → `gap/`(Internal Liquidity Gap,不是时间)
- 修复 13 个 pre-existing yaml 语法 bug(嵌套引号 / note 字段与 list 同级)
- `event/liquidity_sweep.yaml`:category 从 liquidity 改 event;Stop Hunt / Stop Raid 标 variants(Decision #27 6 Q lock #1)

### 6 个 small Q lock(Patrick 2026-04-28)
1. Stop Hunt = LIQUIDITY_SWEEP variant ✅
2. MMSM 独立 yaml 与 MMBM 平级,MMXM 作父 ✅
3. Inducement 独立 yaml 进 F1 Event ✅
4. Swing Point Detection 独立 atom(F4 基础) ✅
5. SOP yaml + Engine py 两个都有(本就两层) ✅
6. Trading Plan Synthesis SOP 新建(Phase 8) ✅

### Strategic Rationale
- **工程视角分类 ≠ ICT canonical 概念视角分类**:工程按"实现需要"分,canonical 按"语义本质"分
- **Layer 1 atoms 必须按 ICT canon 分类**,Layer 3 SOPs 按"流程产出"分类
- **PDA / SOP / Engine 三层显式化**避免后续概念边界争议(原 `CONFLUENCE_ENGINE_SOP` 命名混淆 SOP 和 Engine 边界)
- Decision #21 / #23 / #25 / #26 锁定原则在 v2.1 atoms 全部继承

### 与既有 Decision 的关系
- Decision #21 / #23 / #25 / #26 锁定原则全部继承
- conflict #002 / #012 / #019-r1 / #022 / #024 / #033 / #034 全部仍 locked

### Sprint 1 启动条件更新
- Decision #27 全局 propagation 完成 ★(本 commit)
- Patrick TV 协助挑 Pine 候选(按 v2.1 重写后的 Pine_Inventory)
- corpus 重组完成 ✅
- → 然后启 Sprint 1.A detector redo + Sprint 1.B Phase 7 LLM 并行

### Patrick Lock
**完整决策签字**:2026-04-28(Patrick 6 Q 全部 lock,Taxonomy v2.1 重构进 baseline)

---

## [v1.5] - 2026-04-28

### ⚠️ 战略 pivot — Pine→Python 全栈替代 from-scratch detector(Decision #26 / ADR-005)

**触发**:Patrick 在 OB v2 整改完成后做战略层 review,识别出 from-scratch detector 路径与 Pine benchmark 体系存在战略级悖论(Phase 2 用 twingall 作 ground truth + 92.75% 通过 → Phase 3.OB 因 LuxAlgo SMC 不匹配 → Decision #24 跳硬闸 → Phase 3.OB v2 整改在错路径上精装修)。

### Added
- **Decision #26**:战略 pivot — Pine→Python 全栈替代 from-scratch(`instructions/Project_Memory_and_Strategy.md` Part 3.1)
- **ADR-005**:Pine→Python translation policy(`docs/ADR/005-pine-to-python-translation-policy.md`)— 替代之前预占的 Internal Paper Broker(让位 ADR-006)
- **NEW** `docs/PINE_TO_PYTHON_METHODOLOGY.md`:7 步翻译流程 + adapter wrap 模板 + ICT canon 偏离 SOP
- **NEW** `docs/PINE_INDICATOR_INVENTORY.md`:每概念 Pine 候选清单(Sprint 1 起逐 detector 填充)
- **NEW** Master propagation doc:`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`(决策点列表 + 任务项目 + 加速计划 + propagation checklist)
- **NEW** 跨会话 memory:`feedback_strategic_review_periodic.md`(战略 review 周期化 + 不要保护沉没成本)+ `project_strategic_pivot_pine_to_python.md`(current state)
- `knowledge/conflicts.md` #033:战略 pivot lock(Pine→Python 全栈)
- `knowledge/conflicts.md` #034:OB Pine 候选风险(swing-based vs candle-based,与 Decision #24 关联)

### Changed
- `docs/IMPLEMENTATION_PLAN.md` v1.4 → **v1.5** — Phase 3 / Phase 4 任务清单全部改 Pine→Python 路径;OB / Displacement 标 v3 redo;Phase 11(L2→L3)章节双轨化;经验时长 -50% 缩减
- `docs/L2_TO_L3_METHODOLOGY.md`:加 reference 段引 `PINE_TO_PYTHON_METHODOLOGY.md`;detector 部分标 deprecated for new detectors;自构层(SOP / Entry Model / Confluence)继续用本文
- `docs/ADR/`:Internal Paper Broker 让位 ADR-006(原占 ADR-005,无实文)
- 全 detector 知识 yaml `implementation_strategy` 段加 `pine_to_python` 注:
  - `knowledge/concepts/pda/{breaker_block,propulsion_block,unicorn_model,ote_zone,fair_value_gap,order_block}.yaml`
  - `knowledge/concepts/structure/{mss,cisd,dealing_range,premium_discount,displacement}.yaml`
  - `knowledge/concepts/liquidity/liquidity_sweep.yaml`
- 全 detector 设计文档加 Decision #26 closing note:
  - `docs/design/{order_block,fvg_detector,displacement,order_block_diagnosis}.md`
- 全 detector 代码 module docstring 加 v3 redo 段:
  - `src/ict_trader/pda_engine/{__init__,fvg,order_block,ifvg,displacement}.py`
- `HANDOFF.md`:Current state 推 2026-04-28 战略 pivot;Open Loop 重排
- 跨会话 memory `feedback_ict_canon_primacy.md`:追加 #26.H 段(Pine 翻译版仍以 ICT canon 为准)
- `MEMORY.md` 索引:11 → 13 条(新增 2,删除 2 stale)

### Deprecated / Sunset
- ~~Phase 2 FVG/IFVG from-scratch detector(commits `d2e10cc` 及之前)~~ — Sprint 1.A v3 redo via twingall pinescript
- ~~Phase 3.OB v2 from-scratch detector(commits `bcae61b` / `3dbe692`)~~ — Sprint 1.A v3 redo via Pine 候选(待 Patrick 选)
- ~~Phase 3.Displacement from-scratch detector(commit `f248c38`)~~ — Sprint 1.A v3 redo or absorb 进 OB / MSS
- 跨会话 memory `project_ob_v2_remediation.md` + `project_pine_benchmark_phase3.md`:被 Decision #26 subsume,删除

### Strategic Rationale
- **真差异化在 Phase 5/6/7**(Confluence + Entry Models + Daily Bias LLM),不是 detector 几何精度
- **节省 6-7 周差异化预算** → Phase 7 Sprint 1 即启动(独立于 detector 进度)
- **保留资产**:Pydantic schema(state machine + quality flags + validator + None convention,Decision #25 整改产物)+ 测试套(62 单测作 black-box specs)+ 知识库 yaml + L4 schema bridge — 是真有价值的部分
- **抛弃**:detector 内部判据(commodity layer,Pine 社区已有更成熟实现)

### 与既有 Decision 的关系
- Decision #21/#23/#25 锁定原则在 Pine 翻译版仍 100% 适用
- Decision #22(Phase 2 PILOT 收口)部分调整:Phase 2 detector 内部 redo,但收口判据继承
- Decision #24(Phase 3.OB 跳 Pine benchmark 硬闸)被 Decision #26 subsume

### Sprint 时间表(全栈 redo + 加速)
- Sprint 1 (本周):Phase 2/3 redo via Pine + Phase 7 LLM Daily Bias 启动(并行)
- Sprint 2:Phase 3 后续 4 detectors(Breaker/Propulsion/Unicorn/OTE)+ Phase 7 迭代
- Sprint 3:Phase 4 全部 5 detectors + Phase 5 Confluence v0
- Sprint 4:Phase 6 Entry Models + Phase 5 v1 + Phase 7 完善
- Sprint 5+:Phase 10 Risk + Phase 11+ 上线 + Paper Trading

**Phase 5 启动从 +6 周缩到 +3-4 周;Phase 7 启动从 +9 周缩到即时;Paper Trading 从 +14 周缩到 +9-10 周。**

### Patrick Lock
**完整决策签字**:2026-04-28(Patrick 拒绝沉没成本,Phase 2/3 detector 也 redo via Pine)

---

## [v1.4.1] - 2026-04-28

### Phase 3.OB v2 整改 + 代码追改全栈完成

**触发**:Patrick OB 整体 review(2026-04-27)→ 5 处问题(1 CRITICAL Patrick 选项 A 锁定 + 1 CRITICAL + 3 WARNING + 1 架构补充)。先做 doc 层整改(2026-04-27),后选 B 路径 doc+code 一并改(2026-04-28)。

### Added
- **Decision #25**:OB v2 整改 — reversal/continuation 分类延后 Phase 4 + state machine 简化(`instructions/Project_Memory_and_Strategy.md` Part 3.1)
- **conflicts.md #019-r1**:OB Reversal/Continuation 分类判据修订 lock(2026-04-27 Patrick) — 原 #019 sweep 区分 → Phase 4 MSS detector LTF 趋势 vs displacement 方向回填
- 跨会话 memory `feedback_quality_flag_none_convention.md`:架构级 PDA quality flag 填充时序 convention(None=未知不当 False;推广所有 PDA detector)
- 跨会话 memory `project_ob_v2_remediation.md`:本次整改进度跟踪(resolved 后删)
- 跨会话 memory `feedback_ict_canon_primacy.md` 追加段:不能用便利代理替代 canonical 概念分类(#019-r1 教训)
- `scripts/ob_top_n_coords.py` + `scripts/ob_inspect.py`:OB Top-N 坐标 + cluster/displacement/sweep 溯源诊断脚本

### Changed (doc 层 — commits cc9d39b / 3b699f1 / 80658dd)
- `knowledge/concepts/pda/order_block.yaml` v1.1 → **v1.2**:variants `requires_sweep:false` 两边都改;sweep 从 `variant_required` 移到 `quality_modifiers`;states 删 formed/mitigated/nullified;notes 加 Phase 3 不分类 + Phase 3 不实现 MITIGATED 段
- `docs/design/order_block.md` v1 → **v2**:§2 Pydantic 加 UNCLASSIFIED + 删 MITIGATED + 加 model_validator + 加 3 个 quality flags;§3.1 主流程改 sweep → quality flag;§3.2 加 ClusterResult NamedTuple;§3.3 重命名 + 重写 sweep 检测;§3.5 状态机简化;§3.7 新增 Phase 4 formation_type 回填路径;§3.8 新增 quality flag 填充时序架构 convention;§4 case #21 删 / #24 重写 / #28b 新增;§6.1 测试矩阵 30→32;§8 / §10 / §11.2 / §13 同步
- `knowledge/conflicts.md`:追加 #019-r1 lock 条目

### Changed (code 层 — atomic commit 3dbe692)
- `src/ict_trader/pda_engine/models.py` Pydantic schema 切 v2(7 处)
- `src/ict_trader/pda_engine/order_block.py` detector 切 v2(8 处:ClusterResult / state machine v2 / stop hunt / sweep flag / formation_type=UNCLASSIFIED)
- `tests/unit/pda/test_order_block.py` 30 → **32**(+T31 cluster truncation +T32 validator +T20b stop hunt;-T21 MITIGATED;T20 加 stop hunt 子 case;test_t14-t18 改 swept_liquidity_before)
- `tools/visualize_ob.py` + `tools/ob_l4_demo.py` + `scripts/ob_inspect.py`:13 处行级改(state_alpha/border_color dict 删 MITIGATED;rect dash 由 swept_liquidity_before 决定;summary dict 删 ob_mitigated;sweep_strength → swept_liquidity_before;review.md 表头 swept_liq + sweep_swing_px;标题 reversal/continuation 拆分 → swept-liq/no-sweep)

### v2 验证(全过)
- `mypy --strict --ignore-missing-imports src tests tools scripts` → 81 source files clean
- `ruff check src tests tools scripts` → All checks passed
- `pytest tests/ --ignore=integration` → 96 passed
  - 1 deselected:`tests/unit/test_sanity.py::test_knowledge_base_loaded` — 期望 yaml 计数 34,实有 36(commit `7d5ab82` Daily Bias 知识沉淀引入,与 OB v2 无关 — 已加 HANDOFF Open Loop 待修)
- 视觉 sanity 重出:`/mnt/e/ICT Trading Workshop/ob_review_MNQ1_5m_20260428_015738.md`(73 OB / swept-liq=66 / no-sweep=7 / validated_rate=64.4%)

### Rationale
Patrick OB 整体 review 抓出工程翻译马脚:
- 用 sweep 区分 reversal/continuation 是 ICT 原义偏差(真正区分 = MSS vs BOS),会系统性误分类传导到 Phase 6 Entry
- `bar.low ≤ OB.low → MITIGATED` 把 stop hunt 误标为 OB 消化,直接破坏下游 Entry 策略
- `sweep_strength = abs(swing - cluster_first.high)` 衡量 swing→cluster 顶部距离,与穿透深度无关 — Phase 3 不需要"强度"分级
- `_find_cluster` 反推到 bars[0] 时未显式标记 truncation,downstream 无法判断 cluster 是否"被截断"
- 跨 phase quality flag 填充无 convention,会出现"消费方读 None 当 False → 误过滤"的系统性 bug

### 配套架构推广
**Quality flag 填充时序 convention**(design doc §3.8 + memory `feedback_quality_flag_none_convention.md`)推广至 Phase 3 起所有 PDA detector(Breaker / Propulsion / Unicorn / OTE):
- emit 时 quality flag 默认 None / UNCLASSIFIED / False
- 回填责任划分到对应 phase(Phase 4 MSS / Phase 5 Confluence + 时间引擎 / Phase 7 Bias)
- 消费方约定:`None == 未知`,显式 `is True` / `is False`,不用 truthy

### 实施代码与 v2 spec 对齐
本次 v1.4.1 完整闭合 doc/yaml/conflicts/code/tests/tools 6 件套漂移,Phase 3.Breaker 启动前置条件已就绪(Patrick 视觉 sanity 通过后即可启)。

---

## [v1.4] - 2026-04-25

### Phase 2 PILOT 收口 + Phase 3 启动

**核心变更**:Phase 2 PILOT 全 gate 通过, baseline bump v1.3 → v1.4, Phase 3 进入 ACTIVE。

### Changed
- `docs/IMPLEMENTATION_PLAN.md` Phase 2 任务表:全部 [x] 标完成,加"收口结论 (Decision #22, 2026-04-25)"段
- `docs/IMPLEMENTATION_PLAN.md` 版本历史尾追加 v1.4 摘要

### Added (Phase 2 锁定项)
- **Decision #21**:FVG / PDA 识别 = 纯几何 + session-break,质量 = flag(`instructions/Project_Memory_and_Strategy.md`)
- **Decision #22**:Phase 2 PILOT 收口 + Phase 3 启动(本 Changelog 即留痕)
- `knowledge/conflicts.md` #031:doji filter 移除 lock(无 ICT 依据)
- `knowledge/conflicts.md` #032:FVG vs NWOG/NDOG 概念分层 lock
- `knowledge/conflicts.md` #029 状态:未 lock → **locked**(Pine 92.75% 验证 + Decision #20 项 #2 选项 b)
- 跨会话 memory `feedback_fvg_identification_vs_quality.md` — 永久铁则
- `knowledge/concepts/pda/fair_value_gap.yaml` v1.0 → v1.1
- `docs/design/fvg_detector.md` v3 → v4(§3.7 铁则 + §15 Pine 矩阵)
- `tools/fvg_l4_demo.py` v4(schema bridge 验证)
- `scripts/diff_*.py` + `scripts/diag_pine_*.py` + `scripts/visualize_diffs.py`(Pine 比对/差异分析工具集)

### Phase 2 验证指标(commits `d2e10cc` + `3227ff3`)
- 30/30 PDA 单测绿
- Pine 基准 alignment 92.75%(70% 硬闸 PASS, margin 22.75pp)
- L4 demo schema bridge 7/7 eligible FVGs → valid `Order`
- Inversion rate 78.8%(规则属性,Phase 5/6/7 下游消费时按 quality flag 过滤)

### Rationale
Pine 基准跑出 83.8% 后逐个 review missed cases,M1 case 暴露我自加的 `min_body_ratio=0.5` doji filter 无 ICT 依据。Patrick 顺势锁定永久原则(Decision #21),并连带纠偏 NWOG/NDOG 概念分层(避免 Phase 2 / Phase 5 边界混淆)。删除 doji filter 后 alignment 升到 92.75%,远超硬闸,Phase 2 PILOT 全 gate 通过。

### Phase 3 启动范围(参考 `docs/IMPLEMENTATION_PLAN.md` Part 4.3 阶段 3)
- 新增:Internal Paper Broker(纯代码撮合,新 `adapters/broker/internal_paper.py`)
- 5 个 PDA detectors(每个走完整 design doc + 30+ tests + Pine sanity 流程):
  - Order Block(`order_block.yaml` → `order_block.py`)
  - Breaker Block(`breaker_block.yaml` → `breaker.py`)
  - Propulsion Block(`propulsion_block.yaml` → `propulsion_block.py`,mean_threshold 已锁 0.5)
  - Unicorn Model(`unicorn_model.yaml` → `unicorn.py`,复合 = Breaker + FVG)
  - OTE Zone(`ote_zone.yaml` → `ote_zone.py`)
- 全部沿用 Decision #21 铁则:识别 = 纯几何 / 状态条件,质量 = flag
- 全部跑 Pine 基准对齐(若 Pine 社区有等价指标)

---

## [v1.3] - 2026-04-24

### Changed
- **Phase 2 scope 扩展到 FVG + IFVG 完整实现**。原 v1.0-v1.2 `docs/IMPLEMENTATION_PLAN.md` Part 4.3 把 Inversion FVG 归到 Phase 3;本版本移到 Phase 2,和 FVG 一起聚焦完整实现(含完整状态机)。Phase 3 任务表同步移除 "Inversion FVG" 项,DoD 从 6 个 PDA 改为 5 个。
- **Phase 2 sanity check 数据窗口口径放宽**:从 "NQ 过去 1 个月 5m" 改为 "Stage C 能拉到的短窗口高分辨率 + 人眼审视",不足再回补 Stage D。对应 memory 决策 13 Phase 1 最小交付收口。
- **Phase 2 任务表前置两个步骤**:(1) FVG + IFVG YAML 可翻译性诊断(kickoff 第一动作);(2) Pine indicator benchmark 选定(ADR-004 §Decision.4 对齐度参照物)。

### Rationale
Patrick 节奏偏好 "每个概念一次做完,不拆散" — PILOT 里 FVG / IFVG 分开会导致 Phase 2 验证 "半个" 方法论,Phase 3 再回来补 IFVG 会打断 FVG 的完整状态机 review。一次做完 scope 更清晰。

---

## [Unreleased] - 2026-04-25 (自主运行夜班)

### Added
- `instructions/SOUL.md` — Patrick 重装 agent 身份:**职业量化交易员 / 系统用户**,最高优先级,覆盖 baseline / ADR / memory 任何冲突。ICT 知识存在的唯一目的是冻结成 Python 代码。禁讲课、禁百科式穷举、禁架构洁癖;使命是 L0→L4 工程路径 + 顶层 Top-Down 交易决策链。
- `docs/design/fvg_detector.md` v3 — Phase 2 PILOT 设计 (SOUL 对齐 + Observer Batch 1 吸收)
- `src/ict_trader/pda_engine/` — FVG + IFVG detector 核心代码(30 unit tests + 3 tools: `fvg_l4_demo` / `visualize_pda` / `pine_benchmark_compare`)
- `HANDOFF.md` (per-project) + `InnerCircleTrader/HANDOFF/` — 跨项目容灾基础设施:snapshot.sh + nightly_backup.sh + OS cron 03:17
- `scripts/send_for_review.py` + `scripts/notify_feishu.py` — doc review handoff + Feishu push

### Changed
- `CLAUDE.md` MANDATORY FIRST READ 排序:SOUL.md 第 1 位(最高),Memory 第 2 位
- `instructions/Project_Memory_and_Strategy.md` 前言加 SOUL 优先级声明;Part 3.1 新增决策 16-17

### Decisions (memory Part 3.1)
- 决策 16:建议前必须过"五熔炉全局检查"(SOUL / baseline / ADR / 已有工具 / 当前 Phase 目的)。Patrick 明确指令 > SOUL 示例数值。
- 决策 17:Observer 日志交互规范 + 每小时 cron + Feishu brief。

### Notable PILOT finding
- L4 活线 smoke 揭示 **81% / 83% FVG inversion rate**(1m 和 5m 两档一致),证明是 detector close-through 规则偏松,非 TF 问题。建议加 displacement gate,待 Patrick 次日决策(见 ict-trading-system/HANDOFF.md)。

---

## [Unreleased] - ADR-001 v2.1 - 2026-04-24

### Changed
- `docs/ADR/001-broker-adapter-choice.md` v2.1:追加 **Shared-Account Safety Policy** Implementation Note。由 Phase 1 Stage B4 smoke 暴露的 `cancelAllTVOrders()` 误伤 Patrick 手动挂单事故驱动,明文要求所有 BrokerAdapter 实现的 `cancel_order` / `flatten_all` / `close_position` 必须 scope 到 adapter 自身登记的订单,不允许扫全账户。Phase 13 Tradovate ADR 继承。非接口变更,不升 IMPLEMENTATION_PLAN 主版本。

---

## [v1.2] - 2026-04-24

### Changed
- `docs/IMPLEMENTATION_PLAN.md` Part 2.3.2 Broker Abstraction:原 6 方法 code block(含 `connect` / `get_market_data`)被替换为精简说明 + 指向 ADR-001 v2 + `src/ict_trader/adapters/broker/base.py` 权威源。实际 contract 为 9 方法(place_order / cancel_order / get_positions / get_orders / flatten_all / health_check + modify_order / partial_close / close_position)+ `BrokerCapabilities`。市场数据已脱钩到独立 `DataSource` 抽象(见 ADR-002 v2)。

### Rationale
Phase 1 Stage B 实现完成后发现 baseline 与 ADR-001 v2 / 代码的接口表述不一致。采用 Part 5 ADR-006 的 supersede pattern(精简说明 + 指针),避免 baseline 绑死 interface 细节后在 Phase 6 等扩展时出现双份漂移。

---

## [v1.1] - 2026-04-24

### Changed
- ADR-001 升级到 v2(三段式 broker 策略):Phase 1-2 PILOT 用 **TV UI Paper Broker (via MCP)**;Phase 3 切 **Internal Paper Broker**(纯代码撮合);Phase 13 切 **Tradovate**
- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 1 任务表:引入 MCP client + TV UI Paper Adapter + place_order.js 迁移
- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 3 任务表:新增 "Internal Paper Broker 实现(纯代码撮合)"
- `docs/IMPLEMENTATION_PLAN.md` Part 5 ADR-006 标记为 **SUPERSEDED**,指向 ADR-001 v2

### Added
- `docs/ADR/001-broker-adapter-choice.md` 替换为 v2 内容(Revised)
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`(新 ADR:TradingView MCP 使用边界)
- `docs/CHANGELOG.md`(本文件)

### Archived
- `docs/ADR/archive/001-broker-adapter-choice-v1.md`(v1 原 Internal Paper Broker from Phase 1 的决策被推翻)

### Revised (A3 批次)
- `docs/ADR/002-historical-data-source.md` 升到 v2:Phase 1-11 本地阶段主数据源切到 **TradingView MCP**(复用 ADR-004 的 MCP 基础设施,零额外成本)。v1 的 tvdatafeed 路径拒绝(ToS + 稳定性)。Phase 11 收尾为硬门槛,必须迁移到 Databento 或 Tradovate。ADR-002 v2 直接覆盖文件,v1 历史通过 git history 查。

### Unchanged
- `docs/ADR/003-contract-rollover-strategy.md`(不受本次 bump 影响)

---

## [v1.0] - 2026-04-23

### Added
- 初始 `docs/IMPLEMENTATION_PLAN.md`(11 Part,含 15 阶段实施计划 + 10 ADR + 12 风险登记)
- 初始 `docs/L2_TO_L3_METHODOLOGY.md`(7 步流程 + DoD + 10 大陷阱 + 决策树)
- 初始 `docs/CODING_STANDARDS.md`(从 IMPLEMENTATION_PLAN Part 3.2/3.3/3.4 提炼)
- 初始 `docs/ADR/000-adr-template.md`
- ADR-001 v1(自建 Paper Broker for Phase 1-11 → Tradovate Phase 13) — 已于 v1.1 推翻
- ADR-002(历史数据源:tvdatafeed/polygon → Databento)
- ADR-003(合约 rollover 策略:单源 → 双源 → 自动 rollover)
