# M2 INN-138 Confluence Engine v0 spec — handoff (五维 deciding layer + setup 集成)

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Patrick 锁 deciding-layer 在 setup → candidate 之间)
- Dispatched by: Main Session Claude
- Current task time: 2026-05-06 17:31:46 CST / `2026-05-06T17:31:46+08:00`
- Issue: `INN-138`（Multica issue id `25217e21-3466-49ce-9f3b-b77b04d93b48`）
- Branch: `agent/ict-architecture-lead/df7d0902`
- Output: `docs/m2/confluence_layer_contract.md` v0（1648 行）+ 本 handoff
- Status: spec drafted；status = `in_review` 等 Main Session review/merge → dispatch INN-EXEC C1 / C2

---

## 1. Self-question 4 答（LEAD 必须先答）

### Q1 — production-grade?（5 维公式是否可解释 / 可回测 / 可单元测?权重是产品决策还是数据驱动?）

**答**：production-grade。

- **可解释**：5 维按 `conflicts.md` #039 锁的 concept 类目映射（gap+delivery+key_level → geometry / event → event_confluence / external_liq → liquidity_proximity / bias+narrative → bias_alignment / time+meta → timing_context）。每维都对应 ICT Top-Down 主链路（per `SOUL.md` §⓪："HTF Bias → Daily Profile → Session → Killzone → HTF PD Array → LTF CISD/MSS → Entry"）的具体一层 — 不是凭空 5 维。
- **可回测**：spec §11.4 acceptance 要求复用既有 `tests/integration/test_e2e_setup_pipeline.py` fixture 跑历史 ≥10 个 setup，断言 score 分布 + FAILED 比例 + 排序 deterministic。Confluence 是纯 sync 算（无 LLM / 无随机），同 input 100 次 100 次同 output（per §1.3 不变量 #10）。
- **可单元测**：spec §11.1 列 9 个 unit test 文件 + property-based hypothesis test（§11.2）；coverage 期望 ≥ 90%（§11.5）。每个 calculator 独立可测（不耦合 engine），engine 的 aggregate 公式独立可测（不耦合 calculator）。
- **权重是 yaml-driven 不是数据-driven 不是 hardcoded**：v0 等权 0.20 是"无先验"假设，由实盘 retro 决定要不要调（典型微调："event_confluence 0.20 → 0.25 + timing 0.20 → 0.15"，yaml 改后重启 daemon 生效）。理由（spec §2.4 trade-off）：
  - 产品决策（锁阈值 / 锁 reject）走 risk_engine v1 + CCR；本 spec 只锁 advisory
  - 数据决策（ML-driven weights）走 v3+；v0 没 backtest 数据集
  - 等权是 yaml default 而不是代码 default — 改 yaml 不动代码不动 engine_version

**production-grade** ✅

### Q2 — 加速产品?（paper-live 上线必备 — 没它,setup quality flag 永远是个 dict）

**答**：是 blocker，paper-live 上线必备。

- 现状（per `entry_engine/candidates.py:77` Unicorn / `:126` OTE）：`confluence_score=Decimal("1.0")` **硬编码**，没 producer。`Setup.quality_flags` 是 `dict` 形态散乱信息（per `entry_engine/models.py:61-98` SetupQualityFlags 7 个字段大半 None），下游 risk_engine 没法拿单一可比较的标量。
- 落 v0 后：每个 candidate 有 `Decimal[0, 1]` 可解释打分；多 setup 同 bar 时按 score 降序排序（spec §8）；retro 时按 score bucket 看实盘 outcome → 数据驱动权重微调。
- 没它的代价：
  - 同 bar Unicorn + OTE 出 → arbitrary order 吃 risk budget（dict-insert 顺序）
  - 实盘后没办法 "按 score 看哪个 bucket 输了" — 因为没 score
  - paper-live runbook 没法告诉 ops "这个 setup 为什么进 / 为什么没进" — 没 deciding 留痕

**加速产品** ✅

### Q3 — 终态 vs 偷懒?（v0 不要求 13 atom 全消费;5 维骨架 + setup hook + RiskDecision 消费是终态形态）

**答**：终态形态 v0。

- **5 维骨架** — 终态。增 / 删维度走 CCR（spec §17.1）。
- **setup hook** — 终态。`entry_engine.candidates.build_*_trade_candidate` 加 keyword-only `confluence_score=` 参数，与既存 `project_setup_to_trade_candidate(confluence_score=...)` 形态完全一致。
- **RiskDecision advisory 消费** — v0 终态。v1 threshold gating 走 risk_layer_contract spec + CCR（不在本 spec scope）。
- **Multi-setup 同 bar 资金竞争 by score DESC** — 终态。risk Manager v1 可 override（spec §8.6）。
- **13 atom 全消费不要求** — per `conflicts.md` #039 实测：Unicorn 用 7 类 atom，OTE 用 6 类，**消费集合是 setup-model 决定的**。v0 公式只引用 setup_model 在 ARMED 时实际依赖的 atom + 通用 atom（liquidity_pool / equal_levels）。其余 atom（IFVG / CISD / BPR / OpeningGap / Displacement 独立）走 graceful-degrade（subscore 不消费 → 不计入 evidence 也不扣分）。
- **不偷懒**：所有维度有公式 + 有 worked example（spec §4.7-4.9 三个完整算例）+ 有 Degrade 路径 + 有单测覆盖 + 有 acceptance 验收点。timing_context 在 v0 大概率 degrade（killzone None / session None）是诚实承认 `time_engine/` 没启动，不是偷懒 — spec §1.2 out-of-range #2 显式标 "派生 atom 留 M2 Candidate-G/K"。

**终态形态** ✅

### Q4 — 我的 spec 是否过度?（评分公式细节锁不锁?权重是否硬编码 vs config-driven?）

**答**：不过度。

- **公式细节锁**：spec §4 锁 5 个 calculator 各自公式 + 5 个 worked example（§4.7-4.9）。理由：公式是 spec 的硬骨干 — 不锁 caller 没办法 reason about score；不锁则 EXEC 实施时每个 calculator 都有自由度 → 实施 drift。
- **权重 yaml-driven 不 hardcoded**：v0 等权 yaml default，改 yaml 不动代码、不 bump engine_version。锁路径不锁数值。
- **5 维定义锁**：增 / 删维度 → CCR（防止 Engine 行为漂移）。
- **subscore 公式细节里没锁的部分** yaml-driven — 典型："weight_per_event 表 default 数值 (0.30 / 0.30 / 0.20 / 0.10 / 0.10)"、"rr_target_min/max 默认 2.0 / 5.0" — 都在 `config/confluence.yaml` 调即可。
- **calculator 内部细节**（如 component A/B/C 怎么聚成单 dim subscore）spec §4.1-§4.5 锁了"分项思路"但没锁字面公式（"component aggregate within dim 用算术平均不是加权"）— 这是 implementation 细节，calculator 重构不 bump engine_version（spec §13.1 第五条）。
- **不锁的**：
  - tick_size 默认值（caller 传 InstrumentSpec 即覆盖 yaml default `0.25`）
  - 派生 atom 实施细节（DOL / killzone / dealing_range 各自 atom yaml + detector — 留 v1）
  - per-symbol weights（v0 单一表，v1 加 `weights_by_symbol`）
  - LLM-derived score 内嵌（v0 不用 LLM）
- **锁的 boundary** = "怎么算 + 怎么集成 + 怎么消费"
- **不锁的** = "具体调多少 + 派生 atom 怎么落地 + LLM 怎么内嵌"

**不过度** ✅（spec 是 corpus 锚定的物理化，不是凭空规约）

---

## 2. 现状调研

### 2.1 输入文档读取（spec source 段已逐项列）

| 文档 | 读到什么关键点 | 落到 spec 哪段 |
| --- | --- | --- |
| `docs/m1/contracts.md` §6.1 / §6.2 / §6.3 | `confluence_score: Decimal | None` placeholder 已存于 `TradeCandidate`；`SetupDecision` / `RiskDecision` consumer 边界明确 | §1 / §3 / §6 / §7 |
| `docs/bounded_contexts.md` §9 / §10 / §11 | Setup Context / Entry Model Context / Risk Context 责任边界；Setup 不直接计算最终仓位、不代表已经可以下单 | §1.3 不变量 / §6 / §7 |
| `instructions/Project_Memory_and_Strategy.md` Decision #21 / #27 | 识别 / 质量分离铁则；Taxonomy v2.1 五层架构 + 7 类 ~50 atoms；SOP yaml = 数据，Engine = 代码 | §1.3 不变量 / §2 五维设计源 |
| `knowledge/conflicts.md` #039 | concept 类目 = atom 在下游 Engine 的"消费契约"；5 维度对应 7 类目角色聚类（gap+delivery+key_level → trigger / event → quality / external_liq → target / bias+narrative → direction / time+meta → quality） | §2.1 / §2.2 / §2.3（**核心源**） |
| `HANDOFF.md` "Phase 5 Confluence" 段 | atom 库存 → bias → entry candidate 串成"打分 + 选最强"的 deciding layer；Confluence Engine 是 Sprint 3.4 后的下一步 | §1 范围 / §6.4 |
| `instructions/SOUL.md` §⓪ | "唯一出口链路：tv_symbol → tv_ohlcv → 算法判定 → tv_place_order"；A+ Checklist 可计分入场确认；Top-Down 主链路七层 | §1.3 不变量 / §2.3 |
| `src/ict_trader/setup_engine/engine.py` | `SetupStateEngine` step() 是 stateful state machine driver，输入 ARMED Setup + bar，输出 SetupTransitionEvent；不经手 TradeCandidate | §6.4（"step() 不调 confluence" 锁定） |
| `src/ict_trader/setup_engine/models.py` | `SetupDecision` Pydantic 模型 + `EXIT_REASONS`；setup_decision_id / plan_id / snapshot_id 是 ledger 三元组 | §3.1 ConfluenceScore 字段 |
| `src/ict_trader/entry_engine/candidates.py` | **`build_unicorn_trade_candidate`:77 / `build_ote_trade_candidate`:126 硬编码 `confluence_score=Decimal("1.0")`** — 是没 producer 时的占位；`project_setup_to_trade_candidate` 已有 `confluence_score=` keyword 参数 | §6.2 builder 改造 / §15.1 cross-spec drift flag |
| `src/ict_trader/entry_engine/models.py` | `Setup.quality_flags.bias_aligned / killzone / overlap_size_ticks` 字段；`TradeCandidate.confluence_score: Decimal | None` 字段 frozen | §3.1 / §4.1 / §4.5 |
| `src/ict_trader/market_state/models.py` | `MarketStateSnapshot.{liquidity_map, structure_map, active_events, recent_events}`；`LiquidityMap.nearest_bsl / .nearest_ssl / .draw_candidates` | §4.3 / §9.1 atom 消费清单 |
| `src/ict_trader/planning/models.py` | `MarketNarrative.directional_bias / draw_on_liquidity / confidence / session_state`；`TradingPlan.draw_on_liquidity / allowed_directions` | §4.3 / §4.4 / §4.5 |
| `src/ict_trader/bias_engine/daily.py` | `DailyBiasOutput.directional_bias / confidence / draw_on_liquidity_target / narrative_reason`（v0 不消费 narrative_reason） | §4.4 / §1.2 out-of-range #3 |
| `src/ict_trader/confluence_engine/__init__.py` | **0 LOC stub**，确认写域为空 | §1 in-range / §14.2 C1 scope |
| `docs/m2/notification_layer_contract.md` | spec 形态参照（1250 行）；§1.3 不变量风格 / §INN-EXEC 切分风格 / §Cross-spec drift 风格 | spec 整体形态 |
| `docs/m2/cli_layer_contract.md` | observability scrape 风格参照；prometheus_client metric 命名 | §12 metrics |

### 2.2 关键 finding：`confluence_score=Decimal("1.0")` 硬编码

- 位置：`src/ict_trader/entry_engine/candidates.py:77`（Unicorn）/ `:126`（OTE）
- 含义：Sprint 3.3 写 builder 时，因为没 producer，临时用 `Decimal("1.0")` 兜底（让 `TradeCandidate.confluence_score: Decimal | None` 字段非 None）
- 风险：下游如果 v0 拿来当真分用 → 全部 setup 都 1.0 → 排序失效 → "deciding layer 假装存在但实际没 deciding"
- 治理：本 spec §6.2 锁 EXEC C1 改 builder 加 keyword-only `confluence_score=None` 参数（默认 None）；orchestrator 调 `ConfluenceEngine.score()` 拿真 score 后传入

### 2.3 关键 finding：5 维 ≠ 凭空设计

`conflicts.md` #039 已经把"凭空 5 维"质疑 + Sprint 3.3 实测后的 5 维 = concept 类目 8→5 聚类 锁定。本 spec §2.3 把 5 vs 6 vs 7 vs 13 维 trade-off 显式化，确认 5 维是 corpus 锚定的物理化（Decision #21 / Decision #27 / #039 三层证据链）。

### 2.4 关键 finding：13 atom 不要求全消费

per #039 Sprint 3.3 实测 — Unicorn 用 7 类 atom，OTE 用 6 类，**setup-model 决定消费集合**。v0 spec 拒绝 "13 atom 全打 1 分" 路径（spec §2.3 选项 B 反对理由：维度共线 + setup-model 不公平）。

### 2.5 关键 finding：v0 timing_context 大概率 degrade

`time_engine/` 未启动（HANDOFF.md 列空骨架 / 未启动），killzone / macro_window / NWOG/NDOG 等派生 atom 都没 detector。v0 timing_context 子分公式靠 `Setup.quality_flags.killzone`（None 常态）+ `MarketNarrative.session_state`（v0 narrative 是 deterministic，session_state 大概率有值）。预期 outcome：`DEGRADED` 比例 ≥ 50%（spec §11.4 acceptance "FAILED 比例 ≤ 30%" 留 buffer）。

---

## 3. Spec 内容速览

| 章节 | 内容要点 | 行数 |
| --- | --- | --- |
| 头部 + revision history | source 段 + v0 起步说明 | 1-30 |
| §1 范围与不变量 | in-range 13 项 / out-of-range 14 项 / 不变量 13 条 | 31-150+ |
| §2 五维评分骨架 | 设计源 #039 / 五维定义表 / 5-vs-6-vs-7-vs-13 trade-off / 权重 yaml-driven trade-off + default yaml shape | 150-340 |
| §3 Data Model + API | `ConfluenceScore` Pydantic 模型 / `ConfluenceEngine` class signature / API 形态决策 6 项 | 340-470 |
| §4 五维评分公式 | 5 个 calculator 各自公式 + 3 个 worked example（happy / degrade / failed） | 470-790 |
| §5 Config | yaml shape / schema validation / hot-reload 不做 | 790-855 |
| §6 Setup / Entry 集成 | builder 改造 / orchestrator 调用骨架 / setup_engine.step() 不调 confluence | 855-940 |
| §7 RiskDecision Consumer | v0 advisory + trade-off / v1 演进 / 不 cascading invalidate | 940-1010 |
| §8 Multi-setup ordering | 现状 / v0 锁 DESC / 不 drop / risk Manager v1 override | 1010-1085 |
| §9 Atom Evidence 治理 | atom 消费清单表 / 不消费 atom / graceful-degrade / evidence 写回 ledger | 1085-1175 |
| §10 Failure Semantics | 5 类 failure mode / fail-soft / setup 仍可成 candidate / log + audit | 1175-1245 |
| §11 Test 策略 | unit (9 文件) / property (6 用例) / integration (3 用例) / acceptance | 1245-1340 |
| §12 Observability | 5 个 metric / dashboard 期望 / alerting / audit log | 1340-1395 |
| §13 Versioning | engine_version 约定 / pin 校验 / frozen / version compare | 1395-1430 |
| §14 INN-EXEC 切分 | C1 (FLOW) scope + DoD / C2 (QA-replay) scope + DoD / 依赖关系 / issue 模板 | 1430-1545 |
| §15 Cross-spec drift | 10 项 drift flag（不私改） | 1545-1600 |
| §16 已知未决项 | v1 candidates 10 项 / observability v1+ / methodology v1+ / 长尾 doc | 1600-1625 |
| §17 CCR 触发条件 | 13 项必 CCR / 7 项不需 CCR | 1625-1645 |
| §18 Sign-off | self-question 4 答 + 验收 self-check | 1645-1648 |

**Total**：1648 行（远超 issue 验收 ≥800 行门槛 — 但内容是 corpus 锚定 + worked example 完整 + INN-EXEC 切分明确，不是水分）。

---

## 4. Dispatch 建议（Main Session Claude 走这一步）

### 4.1 Spec PR review/merge 顺序

1. **本 spec PR**：spec-only，不带代码改动；`docs/m2/confluence_layer_contract.md` + 本 handoff
2. **Spec review**：Main Session Claude 走 ultrareview（如方便）+ Patrick 通过 → merge
3. **EXEC C1 issue 创建**：模板见 spec §14.5；Activity Actor: `ict-trading-flow`；指派 `ict-trading-flow` agent
4. **EXEC C2 issue 创建**：spec §14.3 锁 scope；Activity Actor: `ict-qa-replay`；指派 `ict-qa-replay` agent；**依赖 C1 PR merge**（先 C1 后 C2）
5. **Cross-spec drift 治理**（per spec §15）：
   - §15.10 work_orders.md 登记 — Main Session Claude 直接 update
   - §15.4 cli_layer_contract.md §3.4 paper-run lifecycle 加 confluence wire 一句 — Main Session Claude 评估是否走 LEAD 子 issue（建议起 `[M2][LEAD][L?] cli paper-run lifecycle update`）
   - §15.2 risk_layer_contract spec 未写 — Main Session Claude 评估是否在本周开 LEAD 起 risk spec
   - §15.8 contracts.md §6.2 producer 备注 — 评估是否 CCR

### 4.2 EXEC C1 issue 描述（建议照搬 spec §14.5 模板）

```
## 目标
按 docs/m2/confluence_layer_contract.md §14.2 落 C1 — FLOW 切分。
spec PR 已 merge，本 issue 实施代码 + 单测 + property test。

## 输入（强制阅读）
1. docs/m2/confluence_layer_contract.md（v0 spec，全文 1648 行）
2. docs/m1/contracts.md §6.1 / §6.2 / §6.3
3. src/ict_trader/entry_engine/candidates.py（要改的文件）
4. src/ict_trader/entry_engine/models.py
5. src/ict_trader/market_state/models.py
6. src/ict_trader/planning/models.py
7. src/ict_trader/bias_engine/daily.py
8. knowledge/conflicts.md #039

## 写域
- src/ict_trader/confluence_engine/__init__.py（替换）
- src/ict_trader/confluence_engine/types.py（新建）
- src/ict_trader/confluence_engine/config.py（新建）
- src/ict_trader/confluence_engine/engine.py（新建）
- src/ict_trader/confluence_engine/metrics.py（新建）
- src/ict_trader/confluence_engine/calculators/__init__.py + 5 个 module（新建）
- src/ict_trader/entry_engine/candidates.py（改 build_*_trade_candidate 加 confluence_score 参数）
- config/confluence.yaml（新建）
- tests/unit/confluence_engine/* （新建 9 个 unit test 文件 + 1 个 property test）

## 不负责范围
- C2 scope（orchestrator wire / RiskDecision advisory / integration / acceptance / runbook / multi-setup ordering wire）
- risk_engine sizing 算法
- time_engine 实施
- 派生 atom（DOL / killzone / dealing_range）实施

## DoD
- pytest tests/unit/confluence_engine/ -v 全 green
- mypy src/ict_trader/confluence_engine/ clean
- ruff check src/ict_trader/confluence_engine/ clean
- entry_engine/candidates.py 现有 unit test 不 break
- config/confluence.yaml 落地 + from_yaml 单测过
- coverage ≥ 90%

## Activity Attribution
- Activity Actor: ict-trading-flow
- Approved By: User (本 spec PR merge 视为批准)
- Dispatched by: Main Session Claude
```

### 4.3 EXEC C2 issue 描述（建议）

```
## 目标
按 docs/m2/confluence_layer_contract.md §14.3 落 C2 — QA-replay 切分。
C1 PR 已 merge，本 issue 加 orchestrator wire + integration / acceptance + runbook。

## 输入（强制阅读）
1. docs/m2/confluence_layer_contract.md（v0 spec）
2. C1 实施 PR diff
3. docs/m2/cli_layer_contract.md §3.4 paper-run lifecycle
4. tests/integration/test_e2e_setup_pipeline.py（既存 fixture，acceptance 要 reuse）

## 写域
- src/ict_trader/trading_flow/（新模块或挂在既存 paper-run daemon）
- src/ict_trader/risk_engine/（v0 placeholder，仅写 evaluate_trade_candidate advisory）
- tests/integration/test_confluence_e2e.py（新建）
- tests/integration/test_e2e_setup_pipeline.py（增 confluence 断言）
- docs/m1/runbook.md（新增 §X "Confluence Engine v0" + §X "Multi-setup ordering"）

## 不负责范围
- risk_engine v1 threshold gating
- risk_engine 完整 sizing / max_concurrent / daily_loss
- time_engine 实施
- trading_flow 完整 daemon orchestration

## DoD
- pytest tests/integration/test_confluence_e2e.py -v 全 green
- pytest tests/integration/test_e2e_setup_pipeline.py -v 不 break
- Acceptance 跑历史 ≥10 个 setup，分布达到 spec §11.4 验收点
- runbook 段落落地

## Activity Attribution
- Activity Actor: ict-qa-replay
- Approved By: User (本 spec PR merge 视为批准)
- Dispatched by: Main Session Claude
- Dependencies: blocks until C1 EXEC PR merged
```

### 4.4 留给 Main Session Claude 的判断点

1. **是否本周开 risk_layer_contract spec LEAD 子 issue**（per §15.2）：本 spec §7 锁的 advisory 行为是 risk-spec 缺失下的兜底；如果 risk-spec 不开，C2 EXEC 落地的 advisory wire 会是 `risk_engine` 的第一段代码。建议：本周开 `[M2][LEAD][L?] risk_layer_contract.md v0 spec` issue 让 LEAD 起 risk spec。
2. **是否需要 CCR 给 contracts.md §6.2 加 producer 备注**（per §15.8）：轻微 drift。建议：v0 不 CCR；用 `evidence` ledger 回溯就够。
3. **是否要走 ultrareview**：spec 1648 行复杂度中等偏高（涉及 5 维公式 + 跨多 spec drift + INN-EXEC 切分），建议走一次 `/ultrareview` 或类似 cross-agent review；本 LEAD 自查认为已 production-grade。
4. **C1 / C2 是否需要 plan-eng-review**：spec §14 切分锁定后，C1 实施前可走一次 `/plan-eng-review`（CLAUDE.md "每个 detector 实现前跑 gstack /plan-eng-review"）；C2 是 wire 工作，可跳。
5. **work_orders.md 登记**（per §15.10）：spec PR merge 后由 Main Session Claude 登记 INN-138-C1 / INN-138-C2，引本 spec §14。

---

## 5. 时间线与下一步

- **2026-05-06 09:31 CST**：Main Session Claude 创建 INN-138 issue，分派给 ict-architecture-lead
- **2026-05-06 17:31 CST**：本 LEAD 完成 spec v0（1648 行）+ handoff（本文）
- **下一步**：
  1. 本 issue status → `in_review`
  2. Main Session Claude 拉取 spec PR review
  3. 通过后 merge → 起 EXEC C1 issue（per §4.2 模板）
  4. C1 PR merge 后起 EXEC C2 issue（per §4.3 模板）
  5. C2 PR merge 后 Patrick 评估是否进 paper-live wire（per `cli_layer_contract.md` §3.4）

---

## 6. LEAD 自查 — 角色边界与守住三铁则

per CLAUDE.md "ROLE DISCIPLINE — 2026-05-05 Patrick reinforcement"：

| 铁则 | 自查 | 备注 |
| --- | --- | --- |
| 不越权 | ✅ | 只写本 issue 锁的 `docs/m2/confluence_layer_contract.md` + 本 handoff；不动任何 src/ 代码、不动 contracts.md、不动其他 spec、不开 EXEC issue（spec §14 留给 Main Session Claude 开）、不私改 work_orders.md |
| 不偷懒 | ✅ | issue 验收 13 个核心要点全部覆盖（§Sign-off self-check）；spec ≥ 800 行（实际 1648）；INN-EXEC 切分锁 + Cross-spec drift 列；handoff Self-question 4 答完整；Multi-setup 排序锁；Atom 消费治理列；Failure semantics 5 类显式 |
| 沟通走 Multica | ✅ | 本任务无需 @ 其他 agent；spec PR review 由 Main Session Claude 拉；CCR 触发条件 spec §17 显式列；不假设其他 agent 自动看 |
| Activity Attribution | ✅ | spec 头部 + 本 handoff 头部都标 `Activity Actor: ict-architecture-lead`；spec §14.5 EXEC issue 模板预填 `Activity Actor: ict-trading-flow` / `ict-qa-replay` |
| 首步时间确认 | ✅ | 任务首步运行 `date -Is` + Shanghai TZ；spec / handoff 头部都写 `2026-05-06 17:31:46 CST` |

**Self-question before deliver**：
- "你的产出能否被 Main Session Claude 在 review 时一次过?" — 期望可以。Trade-off 显式化（spec §2.3 / §2.4 / §6.1 / §7.1 各自带选项 A/B/C/D 表 + 结论 + 理由）；INN-EXEC 切分边界清晰（C1 vs C2）；Cross-spec drift 不私改而是 flag。
- "验收标准的每条你都覆盖了么?" — Yes（§Sign-off self-check 列全部 13 项）。
- "有没有把'难做的部分'悄悄推到 Out-of-Scope?" — 没有。Out-of-range 列的全是真的 v0 不做的事（派生 atom / LLM 内嵌 / risk threshold / multi-TF）；公式 / 权重 / 集成 / advisory 全部在 in-range 落 spec。

---

**Spec status**：v0 Draft 完成，issue 转 `in_review` 待 Main Session Claude review/merge。
