# M2 INN-L4 Bias Expansion + Narrative Aggregator Spec Handoff (`INN-143`)

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Issue: `INN-143` `[M2][LEAD][L4] Bias expansion + Narrative aggregator spec — Weekly+Session+Intraday+Daily 聚合 MarketNarrative`
- Branch: `agent/ict-architecture-lead/6bf6e94f`
- Baseline: `74bc229 M2 INN-142 [LEAD][L3] Risk Manager v1 + dead_man_switch v0 spec (#87)`
- Current task time confirmed: 2026-05-06 18:21:25 CST / `2026-05-06T18:21:25+08:00` / `2026-05-06T10:21:25Z`
- Status: spec drafted, ready for review/merge

---

## 1. 交付物

### 1.1 主交付

- `docs/m2/bias_layer_contract.md` — Bias 4 engine + Narrative aggregator 跨 context contract，2137 行（参 risk 2074 / confluence 1648 / notification 1250 / cli 986；bias 4 engine + aggregator 复杂度合理高于 risk）。
- 本 handoff 文档。

### 1.2 不在交付域（守住边界）

- ❌ 不改 `src/` 任何代码（bias_engine / narrative / planning 全 read-only）
- ❌ 不改 `knowledge/sops/bias/*.yaml` 业务规则（SOP 是 Patrick 产品决策，本 spec 只 spec engine 不 spec 业务）
- ❌ 不改 `docs/m1/contracts.md`（CCR draft 起草在 spec §17，正式 CCR 由 Main Session Claude 在 B4 EXEC 时提交）
- ❌ 不改其他 spec（confluence / storage / cli / notification / scheduler / risk / llm / recorded_live / pda 全 read-only；本 spec §18 仅 flag drift，由对应 spec owner 在 B1/B2/B3/B4 EXEC 同 PR patch）
- ❌ 不开 EXEC issue（B1 / B2 / B3 / B4 / B5 issue 由 Main Session Claude 在本 spec PR review/merge 后创建 + assign）
- ❌ 不实现 Monthly bias engine（defer 到 v0.1+；spec §0 / §19.1）
- ❌ 不实现 backtest harness 自身（L5 后续；spec §12 仅预留接口）
- ❌ 不动 `daily_bias.py` 现状（B4 EXEC 同 PR 走 §3.3 微调加 3 个 header 字段；不重写 LLM prompt / 不动 Pydantic schema 业务字段）
- ❌ 不动 `planning/` 业务模块（aggregator → narrative → planning 接入是 B4 EXEC 工作）

---

## 2. Self-question — LEAD 必答 4 题

### 2.1 production-grade?

**答：是。** 三个子问题分别答：

#### 2.1.1 4 engine 输出 schema 是否足够 deterministic?

✅ 是。每个 engine 的 `<XxxBias>Output` Pydantic class 锁 `extra="forbid", frozen=True, validate_assignment=True`（spec §2.3）；LLM 必须返回严格 JSON 匹配 schema；解析失败 → engine fail-safe 到 NEUTRAL output + warnings（per `daily.py:276-298` 现有 `_parse_response` 模式）。post-process 路径（如 `confidence < threshold` 强制 `matched_weekly_profile = UNKNOWN`，per spec §4.3）确保 LLM hallucinate 边界场景仍被防御性拒绝。output 携带 `engine_name` / `engine_version` / `generated_at` 由 wiring 填，不让 LLM 自填（防 hallucinate version）。

每个 engine 输出字段的语义在 §4.3 / §5.3 / §6.3 完整列表，`MatchedDailyProfile` (intraday SOP 3 类 + NO_MATCH) 通过 §6.5 物理映射回 contract `DailyProfile` (T1..T8) — 这是 SOP 业务标签 ↔ contract enum 的唯一接缝，单独 testable，避免 enum 漂移。

#### 2.1.2 Narrative aggregator 怎么处理 bias 之间冲突 / 缺失?

✅ 完整覆盖。spec §7.4 / §7.5 锁了 5 项算法：

1. **directional_bias 选择**（§7.4.2）：按 `intraday > session > daily > weekly` 优先级 walk，pick 第一个 NON-NEUTRAL + confidence ≥ `min_directional_confidence` (默认 0.45)；rationale 在 §7.4.1（lower-TF 已显式 consume HTF SOP，已 reconcile 过 HTF context）；trade-off 也写明（intraday LLM hallucinate 风险 → §7.4.4 disagreement penalty 缓解）。
2. **confidence aggregation**（§7.4.3）：geometric_mean over 4 layer，disagreement layer 走 `1 - confidence` 反向 penalty；最后 cap by chosen source confidence；公式合理（multiplicative penalty 让单层 disagreement 拉低更多，符合不确定性传播）。
3. **weekly_profile / daily_profile / session_state / market_regime 派生**（§7.4.5-7.4.8）：每个字段唯一来源锁定（weekly_profile 仅来自 weekly engine；daily_profile 主 intraday、fallback daily 走 §6.5 mapping；market_regime 从 daily.expected_day_type + weekly.current_price_position + chosen_direction + confidence 派生）。
4. **DOL hierarchy**（§7.10）：4 layer DOL stack，HTF→LTF 排序，dedupe by tick proximity；intraday 没显式 DOL → 用 daily 作 proxy + warning。
5. **missing input fail-closed**（§7.5）：required_engines_per_window 表（Mon 不同时段 + Tue-Fri 不同时段）锁 required 集合；缺失 → aggregator return None → planning fail-closed。

LLM 失败 fail-closed 还是 fallback?

✅ **per-engine fail-soft + aggregator fail-closed** 二层架构（§9）：

- 单 engine LLM chain exhausted → engine return NEUTRAL output + warnings（fail-safe，per `daily.py` 现有模式）
- aggregator 视 NEUTRAL output 为 missing source；判定 required engine 缺失 → return None → caller fail-closed（不 build plan）
- last-known-good fallback：caller scheduler 责任在 engine 失败后传入 cached 上一周期的 output 作为 LKG；LKG > stale threshold（默认 7d for weekly）→ 触发 critical alert + 仍 fail-closed

这条链是显式的，不允许任一层用 silent default 假装拿到了 bias（spec §1.3.4 不变量）。

#### 2.1.3 paper-live 能否真跑通这条 narrative 链路?

✅ 是。当前阻塞点：

- 现状只有 `daily_bias.py` 360 LOC LLM-backed engine + `daily_bias_v0.md` prompt，weekly / session / intraday 4 个 SOP yaml 都已存在但**没 engine**（spec §3.1 已确认调研）
- `Narrative` 模块完全不存在（`src/ict_trader/narrative/` 没目录）
- `MarketNarrative` 在 `planning/models.py` 已定义（per contracts.md §5.1），但当前没 producer—— `M1 可以用现有 DailyBiasOutput 临时映射` 的临时桥也没 wire（per contracts.md §A 工作记录第 937 行）

本 spec 锁定 5 件套（4 engine + 1 aggregator）实施路径：

- B1（FLOW）：Weekly engine + 共同 BiasEngine ABC + prompt + unit test
- B2（FLOW）：Session engine + prompt + unit test
- B3（FLOW）：Intraday engine + prompt + unit test + llm spec routing 表 patch
- B4（FLOW）：Narrative aggregator + planning hook + daily.py header 微调 + MarketNarrative CCR + scheduler cron entry patch
- B5（QA）：4 engine + aggregator integration + recorded LLM acceptance

5 个 INN-EXEC issue 串行（`ict-trading-flow` agent `max_concurrent_tasks=1`），dependency graph 清晰；每个 PR 写域 disjoint。

### 2.2 加速产品?

**答：是 — paper-live blocker。**

paper-live MVP 真跑通需要 narrative producer：

1. **planning 现状只能消费 `MarketNarrative`**（per `planning/builder.py:99-171` `build_trading_plan_from_narrative`）；narrative None → planning return rejected（per `flow.py:60-63` `if plan is None: return ... rejection_reasons=["TradingPlan is required"]`）。
2. **当前 narrative 产生路径**：唯一可能的桥是从 `DailyBiasOutput` 临时映射，但这个映射代码不存在；即使存在也只能给 `directional_bias` / `draw_on_liquidity` / `confidence` / `reasoning` 4 字段；`weekly_profile` / `daily_profile` / `session_state` / `market_regime` 这 4 个 planning §5.0 fail-closed 必需字段无源。
3. **planning §5.0 fail-closed 规则**：weekly_profile / daily_profile / session_state / market_regime 必须存在且非 UNKNOWN（per contracts.md §5.0），否则 plan rejected。即使 daily_bias 跑通，paper-live planning 仍然走 rejected → fail-closed → 永远不下单。
4. **本 spec 锁定**：weekly engine 产 `weekly_profile`（VII / IX / 等 12 种）；intraday engine 产 daily candle profile 3 类 + §6.5 映射回 T1..T8；session engine 产 session_state；aggregator §7.4.8 推导 market_regime 从 daily.expected_day_type + weekly.current_price_position 综合。
5. **结果**：B1 → B2 → B3 → B4 → B5 串行 ship 完成后，paper-live 第一次能跑出真 narrative → 真 plan → 真 setup → 真 risk → 真 order → broker / paper。

不 ship narrative 层 = paper-live 永远停留在 "rejected: TradingPlan is required"。Patrick 不能"诚实地"宣布 paper-live 上线如果 narrative 链路是空的。本 spec 是 paper-live MVP 的最大单一阻塞点。

### 2.3 终态 vs 偷懒?

**答：v0 锁五件套 = 终态 v0 minimum；monthly engine / backtest harness 自身 / LLM-internal scoring / multi-instrument 显式 defer 不假装漏掉。**

- ✅ **v0 4 engine + 1 aggregator 全锁**：weekly + session + intraday + daily（reuse）+ Narrative aggregator。每件有 worked example + Pydantic schema + LLM call shape + failure modes + cache key + observability + INN-EXEC 切分（spec §3 / §4 / §5 / §6 / §7 详）。
- ✅ **defer 项显式列出**：spec §1.2 out-of-range 11 项 each 有"何时 v0.1 / 何时 v1 / 何时 charter Candidate"路径，不是"future TODO"黑洞：
  - Monthly engine → v0.1+ INN-bias-monthly（理由 §0：v0 paper-live 周期内只 fire 1-3 次，对每日决策边际价值低；走 weekly self-jump approximation 路径）
  - Backtest harness 自身 → L5 spec（本 spec §12 仅预留 engine_version 接口）
  - LLM-internal narrative quality scoring → v1（v0 confidence 已是 quality proxy）
  - Multi-instrument narrative → M2 charter Candidate-D
  - Aggregator LLM 整合层 → v1+（v0 deterministic 纯函数，避免成本翻倍 + cache 失效 + 难复现）
- ✅ **"难做的"没推 out-of-scope**：
  - **Conflict resolution** 是最重的一块（4 layer 优先级 + confidence aggregation + disagreement penalty + missing-required fail-closed window 表 + DOL hierarchy + market_regime 推导），spec §7.4 + §7.5 + §7.10 + 三个 worked example（happy path / disagreement / fail-closed）完整覆盖；不是"留个 TODO 等 R2 想"。
  - **Failure semantics** 4 类（transient / non-transient / parse / hallucination）+ aggregator-level fail-closed + per-engine fail-soft，§9 完整列表 + caller responsibility 划分（caller scheduler 传 LKG，engine 自己 fail-safe，aggregator missing-required fail-closed）。
  - **§6.5 MatchedDailyProfile ↔ DailyProfile (T1..T8) 映射**：SOP 给 3 类 + bias direction 映射到 contract 8 类，是最容易"偷懒只锁 SOP enum 不映射回 contract"的点；本 spec 8 个 case 完整列表 + 在 aggregator 层而不在 engine 层做 mapping（让 engine 输出 SOP-native enum / 让 mapping 单独 testable）。
- ✅ **CCR draft 也起草**：spec §17 留 3 个 CCR draft（`MarketNarrative.dol_hierarchy` / `evidence` / `aggregator_warnings + engine_versions + aggregator_version`），不是"以后再说"。

### 2.4 我的 spec 是否过度?

**答：不过度，但有 3 个 LEAD trade-off 决策点 ops / Main Session Claude 可能反对。**

- ⚖️ **优先级 `intraday > session > daily > weekly` vs HTF Top-Down**（§7.4.1）：LEAD 决定 **lower-TF 优先**。
  - 利：lower-TF engine 已显式 consume HTF SOP（per yaml `depends_on_sops`），其结论已经 reconcile 过 HTF；当下交易决策应取最近时刻的综合判断；与 SOUL `narrative is authority for direction` 不矛盾（narrative 是 4 个 bias output 的综合，不是单层）。
  - 弊：与 SOUL `⓪ Top-Down 分析链 (HTF Bias → ...)` 字面顺序反向；ops 可能从字面理解觉得"HTF 应该 win"。
  - 反对路径：如果 ops / Main Session Claude 觉得 v0 就该 HTF 优先 → 在本 spec PR review 阶段 push back，LEAD 升 spec revision 把默认改为 `weekly > daily > session > intraday`。yaml `bias.aggregator.priority_order` 是可调的，运行时不需改代码。
  - 缓解：§7.4.4 disagreement penalty 让 chosen layer 与其他 disagree 时 confidence 降级（geometric_mean over inverted disagreement），让 risk 层用低仓位执行。

- ⚖️ **不在 v0 引入 Aggregator LLM 二次综合**（§1.2.6）：LEAD 选 deterministic pure function。
  - 利：可复现 / 可 backtest / 0 LLM cost / Pydantic 校验严格 / 形态简单。
  - 弊：narrative.reasoning 是 4 段拼接，不是流畅的单段叙事；下游 ops / 人工 review 看会觉得"4 段太碎"。
  - 反对路径：如果 ops 觉得 v0 必须有流畅 narrative → 在本 spec PR review 阶段 push back，LEAD 加 §7.6 `narrative_smooth_compose_optional: bool = false` 配置项，B4 EXEC 加可选 LLM 综合段（不动主路径）。

- ⚖️ **Monthly engine defer 而 weekly 走 self-jump approximation**（§0 + §4.4）：LEAD 决定 monthly defer，weekly prompt 在 `monthly_bias=None` 时自跑 IPDA approximation。
  - 利：v0 5 件套已经够大；多 1 个 engine 让 INN-EXEC 时长 +30%；monthly 在 paper-live MVP 周期内 fire 频率太低，边际价值低；weekly 自跑 approximation cap confidence 0.7 是合理 fallback。
  - 弊：weekly engine prompt 多一段"monthly_bias=None → self-jump"逻辑，prompt 复杂度上升；weekly cap 0.7 在某些 strong-trend 场景可能限制 narrative confidence inflation 到合理水平。
  - 反对路径：如果 Patrick 觉得 monthly 不能 defer → 在本 spec PR review 阶段 push back，LEAD 加 §6 章节 monthly engine spec（结构与 weekly 对称），延伸 INN-EXEC 切分加 B0 (monthly) → B1 → ...。

Spec 长度 2137 行：bias 5 件套（4 engine + aggregator）各自展开 worked example + boundary + state machine 是 risk 5 件套规模 + 1；参考 risk 2074 / confluence 1648 / notification 1250 / cli 986；bias 复杂度（4 个 LLM-backed engine + 1 个 deterministic aggregator + cross-mapping + conflict resolution + fail-closed window）合理高于 risk（risk v1 是单一 deciding layer）。长度合理，不是 padding。

---

## 3. 现状调研（spec 落笔前的 baseline 验证）

### 3.1 已实现 baseline（不动，仅 read）

| 模块 | 现状 | 行数 | v0 是否动 |
| --- | --- | --- | --- |
| `src/ict_trader/bias_engine/daily.py` | LLM-backed daily engine v0，Sprint 1.B Phase 7 已 merge | 332 | B4 微调 +30 LOC（加 3 个 header 字段）；不重写 LLM prompt / 不改业务字段 |
| `src/ict_trader/bias_engine/prompts/daily_bias_v0.md` | daily prompt v0 | 110 | 不动 |
| `src/ict_trader/bias_engine/__init__.py` | 公共 export | 少 | B4 加 weekly / session / intraday + aggregator export |
| `src/ict_trader/bias_engine/weekly.py` | **不存在** | 0 | B1 新建 |
| `src/ict_trader/bias_engine/session.py` | **不存在** | 0 | B2 新建 |
| `src/ict_trader/bias_engine/intraday.py` | **不存在** | 0 | B3 新建 |
| `src/ict_trader/narrative/` | **不存在** | 0 | B4 新建（aggregator 主模块） |
| `src/ict_trader/planning/models.py` | `MarketNarrative` Pydantic + `WeeklyProfile` (12 种) + `DailyProfile` (T1..T8) + `SessionState` + `MarketRegime` 枚举 | 277 | B4 加 4 字段（CCR）：`dol_hierarchy` / `evidence` / `aggregator_warnings` / `engine_versions` / `aggregator_version` |
| `src/ict_trader/planning/builder.py` | narrative 消费者 + plan 构造 | 428 | 不动（向后兼容；新字段默认值不破坏现有行为） |
| `src/ict_trader/planning/flow.py` | trading_flow 编排 | 156 | 不动 |
| `src/ict_trader/planning/provider.py` | DeterministicTradingPlanProvider | 435 | 不动 |
| `knowledge/sops/bias/daily_bias.yaml` | daily SOP 业务规则 | 263 | 不动（业务规则是 Patrick 产品决策） |
| `knowledge/sops/bias/weekly_bias.yaml` | weekly SOP | 194 | 不动 |
| `knowledge/sops/bias/session_bias.yaml` | session SOP | 167 | 不动 |
| `knowledge/sops/bias/intraday_profile_bias.yaml` | intraday profile SOP | 170 | 不动 |
| `knowledge/sops/bias/monthly_bias.yaml` | monthly SOP（v0 不实施） | 165 | 不动 |
| `config/system.yaml` | 系统总配置 | (unknown) | B1/B2/B3/B4 各加 `bias.<engine>` / `bias.aggregator` 子块 |
| `config/schedule.yaml` | cron 表 | (unknown) | B4 加 `weekly_bias` cron `0 18 * * 0` ET + `intraday_profile_bias` cron `0 7 * * *` ET |

### 3.2 上下游 spec baseline（read only）

| Spec | merged at | 与 bias v0 的关系 |
| --- | --- | --- |
| `docs/m1/contracts.md` §5.0 / §5.1 / §5.2 | M1 baseline | bias v0 引用，不修改；§17 CCR draft only（B4 同 PR 提交 CCR） |
| `docs/m2/llm_provider_contract.md` v0.1 | INN-123 (b... 之前) | 引用 LLM transport / cache / fallback / structured log；B3 同 PR patch §4.1 routing 表加 `intraday_bias` |
| `docs/m2/scheduler_layer_contract.md` v0 | INN-133 (8c80c07) | 引用 cron / JobHandler Protocol / `JobContext` / `JobResult`；B4 同 PR patch §2.2 加 weekly + intraday cron entry |
| `docs/m2/storage_layer_contract.md` v0 | INN-127 (97f3364) | bias output / aggregator output 走 `LLMCallLogRepo` + `audit_log`；不新增 PG 表（v0.1+ 走 storage CCR） |
| `docs/m2/confluence_layer_contract.md` v0 | INN-138 (0ec9a5e) | confluence 子分 `bias_alignment` / `liquidity_proximity` / `timing_context` 已读 narrative.directional_bias / .confidence / .draw_on_liquidity / .session_state；本 spec 新增字段（dol_hierarchy / aggregator_warnings）confluence v0.2 / v1 可消费，§18.3 cross-flag |
| `docs/m2/notification_layer_contract.md` v0 | INN-137 (74fcc2f) | 新增 4 个 event_kind（bias.engine.fail_safe / narrative.fail_closed / narrative.disagreement / bias.weekly.lkg_stale），§18.5 cross-flag |
| `docs/m2/cli_layer_contract.md` v0 | INN-135 (b47e8e4) | cli `bias` subcommand 扩展支持 `--engine {weekly,daily,session,intraday}` + `--force`，§18.6 cross-flag |
| `docs/m2/risk_layer_contract.md` v1 | INN-142 (74bc229) | risk v1 advisory 已读 narrative.directional_bias / confidence；本 spec 新增字段不破坏 risk 现有读取，risk v1.1 可考虑根据 `aggregator_warnings` 降仓位，§18.7 cross-flag |
| `docs/m2/recorded_live_data_contract.md` v0 | INN-130 (2fdd489) | 不直接关联 |
| `docs/m2/redis_layer_contract.md` v0 | INN-130 (8f025f0) | 引用 Redis cache namespace `cache:other:bias:` / `cache:other:narrative:` |
| `instructions/SOUL.md` | (历史固定) | "narrative is authority for direction" 锁；本 spec §1.3.9 / §7.4.1 反复申明 |
| `knowledge/conflicts.md` #039 | (历史 lock) | atom 类目锁不影响本 spec；narrative 是产生 evidence list 的 producer，detector entity 集成 v0.1+ |

### 3.3 5 件套现状审计

| 5 件套 | 现状 | v0 落地路径 |
| --- | --- | --- |
| Weekly Bias engine | 0 LOC，不存在 | B1 新建 ~400 LOC（input + output + engine.run + post_process + cache_key） + prompt ~150 LOC + unit test ~300 LOC + 3 fixture |
| Session Bias engine | 0 LOC | B2 新建 ~350 LOC + prompt ~120 LOC + unit ~250 LOC + 3 fixture |
| Intraday Bias engine | 0 LOC | B3 新建 ~400 LOC + prompt ~150 LOC + unit ~300 LOC + 3 fixture |
| Daily Bias engine | 332 LOC，已存在 | B4 微调 +30 LOC（加 3 个 header 字段 + wiring 填值） |
| Narrative Aggregator | 0 LOC | B4 新建 ~600 LOC（aggregator + priority + dol_hierarchy + confidence + regime + models）+ planning patch ~50 LOC + property test ~200 LOC + integration ~200 LOC |

总实施量预估 ~3000 LOC（含 prompt + test + fixture），分 5 个 PR 串行。

---

## 4. 与 planning 集成路径

### 4.1 narrative 流向

```
4 engine (weekly / daily / session / intraday)
        ↓ each output XxxBiasOutput
NarrativeAggregator.aggregate(...)   <- sync 纯函数
        ↓ MarketNarrative (or None if fail-closed)
caller scheduler / cli writes Redis cache:other:narrative:<date>:<window> TTL 4h
        ↓
trading flow (paper-run / replay / cli paper-run)
        ↓
DeterministicTradingPlanProvider.from_narrative(narrative, snapshot, ...) (待 wire；现有 provider 接 ProfileNarrativeInput 或 MarketNarrative)
        ↓
planning.builder.build_trading_plan_from_narrative(...)
        ↓ TradingPlan (or rejected)
run_unicorn_trading_flow / run_ote_trading_flow
        ↓
SetupDecision → TradeCandidate → RiskDecision → OrderIntent → broker / paper
```

### 4.2 planning hook 改动（B4 EXEC 范围）

- `MarketNarrative` 加 4 字段（CCR §17）
- `DeterministicTradingPlanProvider` 加 `from_aggregated_narrative(narrative)` factory（不破坏现有 `from_profile_input` / `from_market_narrative` 路径；新增的更显式表达"narrative 来自 aggregator，不是 fixture"）
- `planning/builder.py` 不动（已经接受 `MarketNarrative` 直接入 builder）
- `planning/flow.py` 不动（`run_unicorn_trading_flow(snapshot, plan)` 接口稳定）
- caller 改造（属于 INN-EXEC paper-run / cli scope，不在本 spec / B4 范围）：
  - paper-run daemon 在每 cron tick 调 4 个 engine + aggregator + 写 Redis；planning 在 setup_engine 入口前 read narrative cache
  - cli `ict-trader bias --aggregate` 显式调 aggregator 一次，输出 narrative 到 stdout / 写 Redis

### 4.3 aggregator 调用时刻

scheduler 在以下时刻调 aggregator：

- 每个 engine cron 完成后（weekly Sun 18:00 / daily 00:00 / session at killzone / intraday 07:00）
- cli `--aggregate` 显式

aggregator 自身不需要 cron entry（它是 sync 纯函数 + 无 I/O；caller 各自决定调用时机；不存在"aggregator scheduled job"）。

---

## 5. Dispatch 建议（Main Session Claude）

### 5.1 INN-EXEC issue 拆分

按 spec §15 锁的 5 个 sub-issue 串行 dispatch：

| Order | Issue | Owner (impl) | 写域 | 依赖 |
| --- | --- | --- | --- | --- |
| 1 | `[M2][B1] Weekly Bias engine + 共同 BiasEngine ABC + prompt + unit test` | `ict-trading-flow` | bias_engine/_base.py + weekly.py + prompts/weekly_bias_v0.md + system.yaml bias.weekly + unit test + 3 fixture | 本 spec PR merge |
| 2 | `[M2][B2] Session Bias engine + prompt + unit test` | `ict-trading-flow` | bias_engine/session.py + prompt + system.yaml bias.session + unit test + fixture | B1 merge |
| 3 | `[M2][B3] Intraday Bias engine + prompt + llm spec routing 表 patch + unit test` | `ict-trading-flow` | bias_engine/intraday.py + prompt + system.yaml bias.intraday + llm_provider_contract.md §4.1 表 patch + unit test + fixture | B2 merge |
| 4 | `[M2][B4] Narrative aggregator + planning hook + MarketNarrative CCR + scheduler cron entry patch` | `ict-trading-flow` | narrative/* 新模块 + daily.py 微调 + planning/models.py CCR + contracts.md §5.1 patch + schedule.yaml + scheduler spec §2.2 patch + system.yaml bias.aggregator + unit + property test | B3 merge |
| 5 | `[M2][B5] Bias chain QA — 4 engine + aggregator integration + recorded LLM acceptance` | `ict-qa-replay` | tests/integration/* + tests/acceptance/test_paper_live_with_narrative.py | B4 merge |

每个 sub-issue 走 codex 时代标准模式：**FLOW impl → Main Session review → QA acceptance → merge**。

### 5.2 并行情况

`ict-trading-flow` agent `max_concurrent_tasks=1`，B1 / B2 / B3 / B4 串行；B5 由 `ict-qa-replay` 接，独立 agent 可并行（但只能在 B4 merge 后开）。

### 5.3 与正在跑的其他 batch 的关系

- 本 spec 写域与 `INN-142` Risk v1 spec / `INN-138` Confluence v0 spec / `INN-137` Notification spec / `INN-135` CLI spec / `INN-134` Storage A2 / `INN-133` Scheduler spec **disjoint**。
- 实施期 `INN-RX` (Risk v1 R1/R2/R3 EXEC) 与本 spec INN-EXEC B1/B2/B3 可在 `ict-trading-flow` agent 上交错串行（每个 agent task 完成后 dispatch 下一个）。Main Session Claude 责任：dispatch 顺序合理、dependency-aware，不同时 schedule 两个 task 给同一 agent。
- `INN-138` Confluence 已 merge；`INN-142` Risk v1 spec 已 merge；本 spec INN-EXEC 与 Risk v1 R1/R2 EXEC 串行。

---

## 6. CCR 起草（B4 EXEC 同 PR 提交）

### 6.1 MarketNarrative.dol_hierarchy

```diff
 ## 5.1 MarketNarrative

 ```text
 MarketNarrative
   id: UUID
   snapshot_id: UUID
   generated_at: datetime
   directional_bias: "bullish" | "bearish" | "neutral"
   draw_on_liquidity: EntityRef | Decimal | None
+  dol_hierarchy: list[DOLEntry]
   confidence: float
   weekly_profile: WeeklyProfile | None
   daily_profile: DailyProfile | None
   session_state: SessionState | None
   market_regime: MarketRegime | None
   reasoning: str
   invalidation_notes: list[str]
   warnings: list[str]
+  aggregator_warnings: list[str]
+  evidence: list[EntityRef]
+  engine_versions: dict[str, str]
+  aggregator_version: str
 ```

+`DOLEntry`:
+```text
+DOLEntry
+  source_engine: "weekly" | "daily" | "session" | "intraday"
+  target: EntityRef | Decimal
+  confidence: float
+  rank: int (0 = primary)
+```
```

理由：见 spec §17.1 / §17.2 / §17.3。

### 6.2 默认值兼容性

新增字段都有默认值（list / dict / str）；现有 fixture / 反序列化路径不破坏。

---

## 7. Risk / open question

- ❓ Q：weekly cron 时刻 yaml 写"Sun 18:00 ET"，但 scheduler spec §2.2 当前没 weekly_bias entry。**B4 EXEC 要在 schedule.yaml + scheduler spec §2.2 同 PR patch 加 cron `0 18 * * 0` ET**。如 scheduler spec owner 同 PR review 时拒绝 cross-spec patch → 升 CCR 单独 issue。Main Session Claude 在 B4 dispatch 时应明确这个 cross-spec 范围。

- ❓ Q：intraday cron `0 7 * * *` ET 与 session cron `0 7 * * *` ET 同时刻同 cron；scheduler `JobRegistry` 是否允许两个 job 同 schedule。检查 scheduler spec §2.1 `JobRegistry.register(name, handler)` —— `name` unique 约束 ensures 两个 job 是不同 entry，独立调度，不冲突。**OK，但 B4 EXEC 实测时验证两 job 在同一 trigger 时刻并发触发的 race（max_instances=1 各自独立，handler 互不感知）**。

- ❓ Q：aggregator 在 caller scheduler 哪个 job handler 内调用？v0 答：每个 engine handler 完成后，handler 自己调 aggregator，写 narrative 到 Redis。这意味着每个 engine cron tick 都触发一次 aggregator。但 aggregator pure function 成本极低（无 LLM / 无 I/O），多调几次无害。可在 B4 EXEC 决定是否单独 `narrative_aggregator` job（不推荐：增加 cron 复杂度 + 时序耦合）。

- ❓ Q：LKG (last-known-good) 路径：caller scheduler 在 engine 失败后传入 LKG cached output 给 aggregator。LKG lookup 是 caller 责任（spec §1.3.7 / §1.3.8 不变量 — engine / aggregator 不读 Redis）。**B4 EXEC 在 scheduler handler / cli 实施 LKG read 路径，§14 yaml `bias.aggregator.last_known_good_lookup_seconds: 604800` 是 stale threshold**。

- ❓ Q：DOL hierarchy intraday 没显式 DOL 字段，用 daily.draw_on_liquidity_target proxy。如未来 v0.1 给 intraday engine 加 DOL 字段（合理推测），CCR 触发；本 spec §17 不预先开 intraday DOL 字段（避免 v0 schema 过度膨胀）。

- ❓ Q：intraday engine `recommended_entry_models: list[str]` 字段元素必须 ∈ {"UNICORN", "OTE"} (v0 setup 集合)；如未来扩 setup 集合（v0.1+ NY_REVERSAL_MODEL 等），CCR 触发；本 spec §6.3 锁 v0 集合。

---

## 8. Acceptance gate（spec PR review）

确认以下条件都满足后 Main Session Claude 在 review PR 时可 merge：

- [x] `docs/m2/bias_layer_contract.md` 存在且 ≥ 1500 行（实际 2137 行）
- [x] 4 个 bias engine + Narrative aggregator 每个有 worked example + Pydantic schema + LLM call shape（spec §3 / §4 / §5 / §6 / §7）
- [x] Conflict resolution 优先级 LEAD 锁 + worked example（§7.4 / §7.7 / §7.8 / §7.9）
- [x] Failure semantics 4 类失败路径明确（§9）
- [x] §15 INN-EXEC 切分 + dependency graph
- [x] §18 cross-spec drift flag（contracts / scheduler / confluence / llm / notification / cli / risk / storage 8 项）
- [x] §17 CCR drafts (3 项)
- [x] handoff doc Self-question 4 答 + 现状调研 + dispatch 建议 + 与 planning 集成路径
- [x] spec / handoff 时间一致 (`2026-05-06T18:21:25+08:00` / `2026-05-06T10:21:25Z`)
- [x] Activity Actor: `ict-architecture-lead` 标注

---

## 9. 后续节奏

1. 本 spec PR merge
2. Main Session Claude dispatch B1（Weekly Bias engine + ABC）→ ict-trading-flow impl → review → merge
3. B2 → B3 → B4 → B5 顺序 dispatch（每个 merge 后下一个 dispatch；ict-trading-flow `max_concurrent_tasks=1` 自动 enforce）
4. B5 merge 后 paper-live narrative 链路 ready；paper-run daemon 第一次能跑出真 narrative → 真 plan → 真 trade
5. 同期 Patrick 决议 monthly engine 是否 v0.1+ 入排队（spec §0 / §19.1 已 default defer）
6. v0.1 后续考虑：Aggregator LLM 二次综合 / Multi-instrument narrative / detector evidence wiring（CCR §17.2 evidence 字段）

end of handoff.
