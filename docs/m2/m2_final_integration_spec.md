# M2 Final Integration Spec — wave 1+2+3+4 Contract View + paper-live MVP Readiness

- Activity Actor: `ict-architecture-lead`
- Approved By: User (M2 paper-live readiness 收尾 2026-05-07 + idle agent 利用)
- Dispatched by: Main Session Claude
- Issue: `INN-187` `[M2][Design]_ArchLead_M2Integration_FinalSpecReadiness`
- Current task time: 2026-05-07 20:21:13 CST / `2026-05-07T20:21:13+08:00`
- Investigation baseline: `932e2d6 M2 INN-181 [Implement] RecordedLive RL2/RL3 — import_tool CLI + RecordedLiveCandleSource + pacing engine (trading-flow) (#137)`
- Status: Draft v1 for `INN-187`. spec-only；不写 src/，不动已 merged spec（只引用 + 整合）。

Revision history:

- v1 (2026-05-07 20:21 CST)：初版整合 spec。锁定 wave 1+2+3+4 contract layer 整合 view、8 步链路 contract 引用、组件集成图（text-based）、M2 已实施 vs Phase 11+ paper-live 上线 readiness matrix、open CCR 总结（CCR-0004 / CCR-0005 / CCR-0011 / CCR-0012 / CCR-0013 / CCR-0014）、Decision #21 / #26 / #27 + Patrick 弹性原则 + harness 范式 final lock。本 spec **不**改 8 步链路任一 source spec，**不**起新 CCR，**不**起 wave 5 EXEC issue。Activity Actor: `ict-architecture-lead`；Approved By: User；Dispatched by: Main Session Claude。

---

## 0. Patrick anti-laziness pledge (echo verbatim per CLAUDE.md 2026-05-07 lock)

> 我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
> 每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
> 我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。

本 spec 是 spec-only PR，**不写 src/ impl**；本 pledge 适用本 spec 范围内的整合 / 引用 / readiness matrix 起草工作 — 即不允许 spec 文本里出现 "TBD" / "Out of scope (decide later)" 占位假装锁定，每条 contract 引用必须有 PR # + commit hash audit trail，每条 readiness 项必须明确归位（已实施 / Phase 11+ deferred / blocker），每条 open CCR 必须明确 status 与 unblock condition。本 spec 不偷懒做"难做的部分"——不简化 readiness matrix、不把 80%Gate fixture 静默标 "complete"、不替 Phase 11+ 决策"先放着"、不绕过 Decision #21 / #26 / #27 / 弹性原则 / harness 范式 final lock 的整合归纳。

---

## 1. 范围与不变量

### 1.1 In-range（本 spec）

1. **Contract layer 整合 view**：把 wave 1+2+3+4 期间 merged 的 8 步链路（narrative → HTF → orderflow → PDA → entry → setup → trade → review）每一步对应的 contract spec、PR #、commit hash 落到 §3 audit trail 表，给后续 Phase 11+ 上线决策做 ground。
2. **8 步链路 contract layer 引用** —— 不重述 spec 内容，只列每步的 spec 路径 + key sections + PR # + merge commit。
3. **组件集成图（text-based）** —— BrokerAdapter Protocol + ConfluenceEngine + Risk v1 + ReviewEngine + RecordedLiveCandleSource + systemd 6 个组件在单进程 paper-live daemon 内的依赖关系 + 数据流向 + bar-close 触发链 + dead-man 触发链 + cron 触发链 全部 text 化。
4. **M2 已实施 vs Phase 11+ readiness matrix** —— 把 wave 1+2+3+4 期间已 merged 的 30 个 EXEC issue + 6 个 LEAD spec issue 落 readiness 状态，明确：（a）已实施已 acceptance；（b）已 merged 但 acceptance pending；（c）Phase 11+ deferred（含 80%Gate fixture / live broker / 24h SD2 / Type=notify systemd v0.1 / ADR-008 ProjectX D1-D4 等）；（d）blocker 项 + 解锁路径。
5. **CCR 状态总结** —— 6 个 CCR（CCR-0004 / CCR-0005 / CCR-0011 / CCR-0012 / CCR-0013 / CCR-0014）当前 status + open path + unblock condition；Accepted 5 个（CCR-0006 .. CCR-0010）一并列入历史档案。
6. **Decision #21 / #26 / #27 + Patrick 弹性原则 + harness 范式 final lock 总览** —— 把散在 8 步链路 spec、CCR、`instructions/SOUL.md`、`instructions/Project_Memory_and_Strategy.md`、`docs/m1/contract_change_requests.md` §17 中的"识别/质量分离铁则"、"Pine→Python detector pivot"、"Taxonomy v2.1 五层架构 + 7 类 ~50 atoms"、"弹性原则" 与 "harness 范式 = self-report DoD ✅ 必须能 PM 复跑" 这五条 cross-cutting 原则汇总锁定，给 Phase 11+ EXEC reviewer 一处可查。
7. **Phase 11+ paper-live 上线 readiness checklist** —— 把"24h paper-live 真上线"前必须 close 的项（含 80%Gate fixture / SD2 24h dry-run / Phase 11+ go/no-go criteria / ProjectX caveat mitigation 等）落到 §10 checklist，明确 owner / blocker / target wave。

### 1.2 Out-of-range（本 spec **不**做）

1. **不写 src/** —— 本 spec 是 contract integration view，不实施任何代码。
2. **不动已 merged spec** —— 8 步链路 source spec（bias / confluence / risk / review / broker / recorded-live / systemd / scheduler / storage / notification / cli / llm / pda / entry-protocol / bias-harness）只引用 + 整合，不修改其字段、状态、不变量、CCR draft。
3. **不起新 wave 5 EXEC issue** —— EXEC 派单由 Main Session Claude 在本 spec PR review/merge 后另起 batch；本 spec 仅在 §10 readiness checklist 标 "Phase 11+ 上线前必须 close" 的项作为 ready-state 提醒，不替 Main Session Claude 拍板派单顺序。
4. **不起新 CCR** —— 任何会改 contract 字段 / 状态 / 跨 context 数据流的需求归 Phase 11+ 处理，由对应 layer 的 LEAD spec PR 起 CCR；本 spec 不绕过该治理路径。
5. **不替 Patrick / Main Session Claude 拍板 Phase 11+ go/no-go** —— readiness matrix 是事实陈述（已实施 / Phase 11+ / blocker），不是产品决策；何时 paper-live 真上线、是否在 80%Gate fail 时跳过 gate、是否提前接 ProjectX live broker，全部由 Patrick / Main Session Claude 决议。
6. **不替 6 个 future entry detector （SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG） impl 落地** —— 这些 detector 的 src/ impl 是 wave-3+ trading-flow 后续 INN-EXEC 派单范围（per `entry_model_protocol_v1.md` §1.2.1），不在本 spec scope；只在 readiness matrix 标 "Phase 11+ 待派"。
7. **不重述 SOP yaml 业务规则** —— `knowledge/sops/entry/{unicorn,ote,silver_bullet,ict_2022,osok,turtle_soup,venom,ifvg}.yaml` / `knowledge/sops/review/*.yaml` 是 Patrick 产品域，本 spec 只声明 "yaml = 数据 / Engine = 代码" 的 Decision #27 边界，不重述步骤 / parameters。
8. **不替 risk v1.1 / confluence v1 / weekly review v1 业务规则锁** —— 这三处由对应 LEAD spec v1.1 / v1 升级时拍板，本 spec 仅在 readiness matrix 标 "Phase 11+ defer"。
9. **不引入新 cross-spec drift flag** —— 本 spec 引用现有 spec 的 §X cross-spec drift flag 段，不新增本 spec 自己的 drift flag。

### 1.3 不变量

1. **Source spec 是事实来源**：本 spec 任一 contract 字段 / 状态 / 不变量 / CCR / readiness 项与 source spec 不一致时，**source spec 优先**；本 spec 错误以本 spec 后续修订收口，不允许靠改 source spec 让本 spec "对得上"。
2. **PR # + commit hash audit trail 不可省略**：§3 audit trail 中每条 wave entry 必须含 PR # + merge commit short hash + spec ref（spec 文件路径）三件套；缺一项即 fail（自我 lint 用 §11.2 harness 验证语句）。
3. **8 步链路顺序 frozen**：`narrative → HTF → orderflow → PDA → entry → setup → trade → review` 的步骤数 / 步骤名 / 步骤间方向 frozen；任何修改（含合并 / 拆分步骤、更名）必须先在 `docs/m1/contracts.md` + 对应 LEAD spec 起 CCR。本 spec 锁该 8 步是 wave 1-4 完成态视角的标准链路。
4. **No-go 不变量**：以下"未 approve" 边界仍生效，本 spec 不解锁、不弱化、不假设可暗中 unblock：
   - 真实 external LLM call（生产 paper-live 走 recorded-LLM；live LLM 待 Phase 11+ + cost budget LEAD batch）
   - TV UI Adapter / Tradovate / ProjectX live broker （paper-sim 走 Stage B；live 走 Stage C/D + ADR-001 v2 + ADR-008 D1-D4 决议）
   - 真实 broker account 凭据 / 真实订单 / 实盘交易权限
   - 全 raw vendor CSV / 全 raw broker payload / 全 vendor SDK 依赖 进 git
   - Redis cache / Redis pubsub / Redis queue / 跨进程协调 （per v4 drop-Redis directive，MVP 单进程 PG durable queue + asyncio in-process pubsub）
   - LLM-driven setup invalidation / detector 内嵌 LLM call / risk-by-LLM 自由 reasoning
   - Setup invalidate by risk reject（per `conflicts.md` #040 — passive limit-order 语义）
   - score 写回 setup emit gate / atom mutation by 非 ConfluenceEngine layer
5. **Activity Attribution 强制**：本 PR / comment / handoff 全部标 `Activity Actor: ict-architecture-lead`；Patrick 记 `Approved By: User (M2 paper-live readiness 收尾 2026-05-07)`；Main Session Claude 记 `Dispatched by: Main Session Claude`；不允许写成"用户创建"或匿名。
6. **harness 范式 final lock**：self-report DoD ✅ 不等于 acceptance；任何已实施 EXEC 的 self-report 必须能由 PM 在 fresh checkout + 同 commit hash 复跑同样命令得同样数字结果；本 spec §11.2 给整合层级的"PM 可复跑命令" + 期望 file 个数 + 期望 line 段长度作为本 spec 自身的 harness 锚点。
7. **不破坏 frozen contract**：本 spec 整合视角不替任何已 frozen 的 contract entity（Setup / SetupDecision / TradeCandidate / RiskDecision / OrderIntent / ExecutionReport / PositionState / TradeReview / MarketStateSnapshot / MarketStructureEvent / MarketNarrative / TradingPlan / Candle / CandleSeries）改字段 / 状态 / 验证语义。

---

## 2. 8 步链路 contract layer 整合 view

### 2.1 Step 1 — `narrative` (Bias narrative aggregator → MarketNarrative)

- **Source spec**：`docs/m2/bias_layer_contract.md` v0.1（§4 Weekly / §5 Session / §6 Intraday / §7 Narrative Aggregator / §17 CCR drafts → CCR-0008 / 0009 / 0010 已 Accepted by INN-153）
- **Owner contract entity**：`MarketNarrative`（`src/ict_trader/planning/models.py::MarketNarrative` v0.1，含 v0 4 字段 + CCR-0008/0009/0010 新增 `dol_hierarchy` / `evidence` / `aggregator_warnings` / `engine_versions` / `aggregator_version`）
- **Producer**：`NarrativeAggregator`（`src/ict_trader/narrative/`）+ 4 bias engine（`WeeklyBiasEngine` / `SessionBiasEngine` / `IntradayBiasEngine` / `DailyBiasEngine`）
- **Consumer (downstream)**：Step 2 HTF orderflow + Step 5 entry detector + Step 7 risk v1（v1 read `directional_bias` + `confidence`）+ Step 8 review engine（PostTradeReview bias accuracy 复查 + Phase 11+ feedback loop 注 `BiasFeedbackProvider.LessonLabelSummary`）
- **Frozen invariants**：narrative 是 LLM-derived（recorded LLM v0；live LLM Phase 11+ defer）；engine_version / aggregator_version 写入 ledger；frozen 后不重算（per CCR-0010）。

### 2.2 Step 2 — `HTF`（HTF authority via ConfluenceEngine v0.2 + HTF PDA overlap atom）

- **Source spec**：`docs/m2/confluence_layer_contract.md` v0.2（§2A 7 维 weighted 中 LocationGroup `htf_pda_overlap` / `key_level_proximity` / `pd_zone` 三 outer dim；§2C HTF Authority — Confluence Engine 是 HTF score 单一 owner，per CCR-0005 Proposed）
- **Atoms**：`HTFPDAOverlap` detector（PR #109）+ `DealingRange` + Premium/Discount detector（PR #119）+ atom evidence schema
- **HTF Authority directive**：CCR-0005 Proposed — 不新建独立 HTFEngine；ConfluenceEngine v0.2 同时拥有 atom `MarketStructureEvent.htf_aligned` / `.at_htf_pda` 字段回补 ownership（per v0.2 §6.5）。
- **Consumer**：Step 5 entry detector（HTF alignment 进 SetupQualityFlags `bias_aligned` 通用字段）+ Step 6 confluence scoring（LocationGroup 0.30 outer weight）+ Step 7 risk v1（advisory only — 不 gate；per `risk_layer_contract.md` v1 §3.5 / §7）
- **Frozen invariants**：HTF score 在 ARMED bar 算一次 frozen；SetupStateMachine v1 步进不重算；权重调整 yaml-only 不 bump engine_version（per v0.2 §13）。

### 2.3 Step 3 — `orderflow` (IntradayBiasEngine + SessionBiasEngine bar-step orderflow narrative)

- **Source spec**：`docs/m2/bias_layer_contract.md` v0.1 §5 SessionBias / §6 IntradayBias —— 两 engine 在 NY-tier / session-tier 把 orderflow narrative（含 sweep / displacement / structural shift）压成 directional bias + confidence 的字段。
- **Cron 触发**（per `scheduler_layer_contract.md` §2.2）：
  - `daily_bias` → `0 0 * * *` ET
  - `session_bias` → `0 2 * * *`、`0 7 * * *`、`0 13 * * *` ET
  - `intraday_bias` → 每 closed bar bar-close in-process callback（`engine_event_callback`）
- **Cross-engine versioning** 走 CCR-0010 `engine_versions: dict[str, str]`（Accepted by INN-153）。
- **Consumer**：Step 1 NarrativeAggregator 把四 tier 收敛成 `MarketNarrative`；Step 5 entry detector 通过 `MarketNarrative.directional_bias` 过 emit gate（per `entry_model_protocol_v1.md` v1 `bias_aligned` invariant）。

### 2.4 Step 4 — `PDA` (PDA detector layer + numpy/pandas vectorization + atom output)

- **Source spec**：`docs/m2/pda_vectorization_contract.md`（PR #70）+ 7 类 ~50 atom yaml under `knowledge/concepts/{gap,delivery,key_level,external_liq,event,narrative,time,meta}/*.yaml`（per Decision #27 Taxonomy v2.1）
- **Atoms produced**：13 现役 atom（FVG / IFVG / BPR / OpeningGap / OB / Breaker / LiquiditySweep / CISD / MSS / Displacement / SwingPoint / LiquidityPool BSL/SSL / EqualLevels EQH/EQL / OTEZone）+ wave-3 新增 `HTFPDAOverlap` (PR #109) / `Inducement` (PR #104) / `SMTDivergence` (PR #112) / `DealingRange + PD` (PR #119)
- **Streaming/batch dual-mode**（per `pda_vectorization_contract.md`）：streaming detector 喂 `paper-run` daemon；batch backend 喂 backtest harness（per `bias_backtest_harness_contract.md` v1）。两 backend 行为 byte-equivalent（per INN-141 PR #99 acceptance）。
- **Consumer**：Step 2 HTF (`HTFPDAOverlap` atom) + Step 5 entry detector (gap / delivery / key_level atom 进 `detect()` emit gate per Decision #21) + Step 6 confluence scoring (event / external_liq / key_level / narrative / time atom 进 evidence subscore)。

### 2.5 Step 5 — `entry` (EntryModelProtocol v1 + 8-model entry detector)

- **Source spec**：`docs/m2/entry_model_protocol_v1.md` v1.1（§2 Protocol 9 method / §3 Setup schema / §4 8 个 `<Model>SpecificFlags` / §6 Setup state machine v1）
- **Wave 2 实施**：Unicorn v1 (PR #126 `e6059f3`) + OTE v1 (PR #127 `ab1deb8`) + SetupStateMachine v1 (PR #128 `29a4df0`)
- **Wave 3+ 待实施 6 detector**（per `entry_model_protocol_v1.md` §1.2.1）：SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG —— Phase 11+ defer，依赖 CCR-0011 (`SetupModel` enum 扩 2→8) + CCR-0012 (`Setup.specific_flags` discriminated union) Accepted。
- **Decision #21 物理化**：geometric / temporal precondition 是 emit gate；`SetupQualityFlags`（通用 5 字段）+ `<Model>SpecificFlags`（模型私有）**不参与** `detect()` emit gate，只承载 quality 信号供下游 confluence / risk / review 消费。
- **Consumer**：Step 6 SetupStateMachine v1 步进 ARMED → TRIGGERED → FILLED；Step 7 risk v1 评估；Step 8 review engine post-trade 复查。

### 2.6 Step 6 — `setup` (SetupStateMachine v1 + ConfluenceEngine v0.2 + TradeCandidate)

- **Source spec**：`docs/m2/confluence_layer_contract.md` v0.2 + `entry_model_protocol_v1.md` v1.1 §6 state machine + `docs/m1/contracts.md` §6.1 SetupDecision / §6.2 TradeCandidate
- **State machine v1 transition**：`ARMED → TRIGGERED → FILLED → CLOSED` 或 `ARMED → INVALIDATED` （bias-flip / structural break） / `ARMED → EXPIRED`（per `entry_model_protocol_v1.md` §6 + `conflicts.md` #040 — risk reject **不**回写 INVALIDATED）。
- **TradeCandidate 写入**：`build_unicorn_trade_candidate` / `build_ote_trade_candidate` 接受 `confluence_score: Decimal | None` keyword-only 参数（per CCR-0007 Accepted formalization）；orchestrator 在 builder 之前调 `ConfluenceEngine.score()` 计算 → 传入 builder。
- **多 setup same-bar 资金竞争**：orchestrator 按 `confluence_score` 降序送 risk（per `confluence_layer_contract.md` v0.2 §8 + `risk_layer_contract.md` v1 §7）；`max_concurrent_risk_pct: Decimal("5.0")` 默认上限 enforce。
- **Consumer**：Step 7 risk v1 评估每条 candidate；Step 8 review engine post-trade 复查 setup_quality_score。

### 2.7 Step 7 — `trade` (Risk v1 + OrderIntent + paper-sim ExecutionReport + PositionState)

- **Source spec**：`docs/m2/risk_layer_contract.md` v1（§2 RiskBudget + AccountState / §3 Sizing / §4 Daily Loss Governor / §5 Cooldown / §6 dead_man_switch v0 / §7 Multi-setup competition / §10 RiskEngine.evaluate API） + `docs/m2/broker_adapter_scope_v1.md` v0 + `docs/m1/contracts.md` §6.4 OrderIntent / §6.5 ExecutionReport / §6.5.2 Post-Fill Bar-Step Monitoring / §6.6 PositionState
- **Wave 2 实施**：Risk v1 R1 sizing (PR #129 `84c159d`) + R2 dead-man + R3 portfolio aggregator (PR #130 `e3d1e2a`) + R3 acceptance (PR #131 `1f766f0`)
- **Wave 3 实施**：BrokerAdapter Protocol 9 method (`PaperSimBrokerAdapter` PR #103 `64ac548`) + multi-instrument capability matrix (per `broker_adapter_scope_v1.md` §3) + TVPaper completeness (PR #132 `d2432b3`)
- **dead-man v0 5 类触发**（per `risk_layer_contract.md` v1 §6.2）：（a）SL price 越界（broker stage C only，v0 paper-sim 不会发生）；（b）OrderIntent.quantity vs RiskDecision.position_size 不一致；（c）daemon heartbeat dead `>120s`；（d）scheduler tick stuck `>180s`；（e）PG dead `>60s`。CCR-0006 已 Accepted — `ExecutionExitReason.dead_man_triggered` 正式枚举值。
- **paper-sim ExecutionReport 路径**（per `contracts.md` §6.5.1 Broker Projection Boundary + INN-122 PR #64 post-fill bar-step monitor）：OrderIntent → paper-sim 撮合 → entry phase ExecutionReport → PostFillBarStepMonitor 监 SL/TP/EOD → exit phase ExecutionReport → PositionState 状态机。
- **Frozen invariants**：v1 永不返回违反单笔 risk budget 的 position_size（floor rounding + property test）；`RiskDecision.status != "approved"` 不得生成 `OrderIntent.status in {"ready", "submitted"}`；risk reject **不**回写 `Setup.state=INVALIDATED`（per `conflicts.md` #040）；dead-man 强平产 `intent_phase="exit"` ExecutionReport 走 PostFillBarStepMonitor 既有 exit phase 路径。

### 2.8 Step 8 — `review` (ReviewEngine v1 + PostTradeReview + DailyReview + WeeklyReview + Phase 11+ feedback loop)

- **Source spec**：`docs/m2/review_engine_spec.md` v1（§2 ReviewEngine 8 method / §4 PostTradeReviewReport schema / §5 DailyReviewReport schema / §6 TradeJournalRepo PG schema / §9 Phase 11+ feedback loop / §10 CCR-0013 Proposed / §11 CCR-0014 Proposed）
- **Wave 4 实施**：ReviewEngine v1 + TradeJournalRepo (PR #133 `6a9983b`)
- **Trigger paths**（per `scheduler_layer_contract.md` §2.2）：
  - `post_trade_review` → 由 `trade_manager` / `paper-run` 在 `position closed` / `sl_hit` / `tp_hit` / `eod_force_close` / `cancelled` / `invalidated` 时调
  - `daily_review` → cron `0 16 * * *` ET
  - `weekly_review` → cron `0 17 * * 5` ET（v1 API shape 锁，业务规则 defer 到 `INN-trade-review-weekly` follow-up）
- **Phase 11+ feedback loop**：`BiasFeedbackProvider.get_lesson_label_summary(target_engine, anchor, window_days) -> LessonLabelSummary`；下游 daily / weekly bias prompt 注入 "## 最近 N 日 lesson 摘要" 段；fail-open（feedback fetch 失败 → bias engine 走 baseline prompt）。
- **CCR-0013 Proposed**：`TradeReview` 字段扩 5 项（`outcome` / `lesson_labels` / `setup_quality_score` / `bias_alignment_ex_post` / `harness_label`）。
- **CCR-0014 Proposed**：contract 化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` + 引入 `LessonLabelTaxonomy v1`。

### 2.9 链路收尾 / cross-cutting layer

- **Storage**（`docs/m2/storage_layer_contract.md` v0）：PG 16 + TimescaleDB extension + pgvector 单 instance；hypertable 7d compress / 5y retention；`market_data_candles` / `trade_history` / `position_lifecycle` / `daily_pnl_state` / `loss_streak_state` / `notification_queue` / `notification_dlq` / `audit_log` / `llm_call_log` / `scheduler_jobstore` / `post_trade_reviews` / `daily_reviews`（最后 2 张 review spec follow-up 落 Alembic migration）。
- **Scheduler**（`docs/m2/scheduler_layer_contract.md` v0）：APScheduler 3 AsyncIOScheduler + PG jobstore + 8 job（`daily_bias` / `session_bias` / `orderflow` / `ny_flatten` / `daily_review` / `weekly_review` / `health_check` / `cost_report`）。
- **Notification**（`docs/m2/notification_layer_contract.md` v0）：PG durable queue + Feishu webhook + DLQ；`event_kind` 含 `dead_man_triggered` / `daily_pnl_summary` / `daily_review_completed` / `daily_review_failed` / `post_trade_review_failed`。
- **CLI / API**（`docs/m2/cli_layer_contract.md` v0）：Typer 5 subcommand（`paper-run` / `replay` / `status` / `scheduler-run` / `bias`）+ FastAPI `/metrics` `/health` `/version`；wave-4 实施（PR #182 done）。
- **LLM Provider**（`docs/m2/llm_provider_contract.md` v0.1）：DeepSeek v4-pro primary + Anthropic + Gemini fallback；recorded LLM v0；live LLM Phase 11+。
- **Recorded-Live Data**（`docs/m2/recorded_live_data_contract.md` v0）：Parquet primary + JSONL fallback；3 pacing mode (`real_time` / `accelerated` / `as_fast_as_possible`)；wave-4 RL2/RL3 已实施（PR #137 / `932e2d6`）。
- **systemd**（`docs/m2/systemd_and_paper_live_acceptance_contract.md` v0）：单 unit `ict-trader.service` + `Type=simple` v0 / `Type=notify` v0.1；wave-4 SD1 unit + install script smoke (PR #134 `7291162`)。
- **Bias Backtest Harness**（`docs/m2/bias_backtest_harness_contract.md` v1）：4 engine per-spec wire + seed fixture (PR #136 `7745ad2`)；80%Gate fixture / `INN-183 [Testing]_QaReplay_BiasHarness_80PercentGate` 已 Cancelled（per Patrick 2026-05-07 决断 — 不阻塞 paper-live 上线，gate 在 Phase 11+ 上线后由真实 paper trading data 提供 fixture）。

---

## 3. Wave 1+2+3+4 Audit Trail

下表按 wave 时间顺序列每条 EXEC / LEAD merge entry。每行三件套：`identifier` + `PR #` + `merge commit short hash`。每条 entry 引用本 spec §2 步骤号 / §4 组件号。

### 3.1 Wave 1 — M2 charter + 基础设施 spec + post-fill monitor + DeepSeek + LLM/PDA/Storage/Notification/Scheduler/CLI/Recorded-Live LEAD spec + Notification/Scheduler/Storage/CLI EXEC

| Issue | PR # | Merge commit | spec / 组件 | 步骤 |
| --- | --- | --- | --- | --- |
| `INN-120` | (in_review) | — | M1 Acceptance Declaration + M2 Charter Draft | charter |
| `INN-121` | #60 | `676dc6d` | Post-fill bar-step SL/TP monitor LEAD spec | Step 7 |
| `INN-122` | #64 | `a74eca2` | Post-fill bar-step monitor FLOW impl | Step 7 |
| `INN-123` | #63 | `f6d9f37` | DeepSeek v4 pro LLM provider LEAD spec | LLM |
| `INN-124` | #67 | `4e81ffa` | DeepSeek v4 pro LLM provider impl | LLM |
| `INN-125` | #70 | `fda46d6` | PDA vectorization + backtest harness LEAD spec | Step 4 |
| `INN-126` | #71 | `39f07de` | Post-fill bar-step monitor M1 acceptance + replay regression | Step 7 |
| `INN-127` | #72 | `05d4f2f` | Storage layer LEAD spec | Storage |
| `INN-128` | #73 | `dd3c6a9` | numerical/ helpers + candles_to_arrays | Step 4 |
| `INN-129` | #78 | `62f44f1` | Storage A1 — PG schema + extensions + hypertable + Alembic init + docker | Storage |
| `INN-130` | #75 | `8f025f0` | Redis layer LEAD spec（v4 drop-Redis 后保留作 future ref） | (DROPPED MVP) |
| `INN-131` | #79 | `a64d770` | PDA batch backends — append-only `scan_closed_bars_batch` (13 detectors) | Step 4 |
| `INN-132` | #74 | `2fdd489` | Recorded-Live data adapter LEAD spec | Recorded-Live |
| `INN-133` | #76 | `8c80c07` | Scheduler layer LEAD spec | Scheduler |
| `INN-134` | #81 | `97f3364` | Storage A2 — 5 v0 repos + types | Storage |
| `INN-135` | #80 | `b47e8e4` | CLI layer LEAD spec | CLI |
| `INN-136` | #84 | `a020fdb` | Backtest harness runner + HTML report | Step 4 |
| `INN-137` | #82 | `74fcc2f` | Notification layer LEAD spec | Notification |
| `INN-138` | #85 | `0ec9a5e` | Confluence Engine v0 LEAD spec — 5 维评分 deciding layer | Step 6 |
| `INN-139` | #86 | `6bbf151` | ProjectX Gateway research findings + ADR-008 draft | (Stage C/D defer) |
| `INN-140` | #88 | `472503d` | Storage A3 — docker compose + scripts + config + health + metrics | Storage |
| `INN-141` | #99 | `b3684df` | PDA streaming/batch equivalence + perf + sample report tests | Step 4 |
| `INN-142` | #87 | `74bc229` | Risk Manager v1 + dead_man_switch v0 LEAD spec | Step 7 |
| `INN-143` | #91 | `60e9ae7` | Bias expansion + Narrative aggregator LEAD spec | Step 1 / 3 |
| `INN-144` | #89 | `372101f` | liquidity_pool batch backend column alignment FIX (INN-141 blocker) | Step 4 |
| `INN-145` | #90 | `64107f6` | Scheduler S1 skeleton — JobRegistry + 3 v0 handlers (v4 drop-Redis form) | Scheduler |
| `INN-146` | #92 | `f8cacd6` | Typer CLI app + 5 subcommand skeleton + lifespan + Typer testing | CLI |
| `INN-147` | #94 | `d07a865` | Bias 80% accuracy backtest harness LEAD spec | Step 1 / Bias Harness |
| `INN-148` | #95 | `cd6f879` | Scheduler S2 — AsyncIOSchedulerService + PG jobstore + listeners + metrics (v4 form) | Scheduler |
| `INN-149` | #96 | `09ab376` | systemd unit + paper-live 24h e2e acceptance LEAD spec | systemd |
| `INN-150` | #100 | `2e860ed` | Notification N1 — PG durable queue + worker + Feishu adapter + 7 unit test files | Notification |
| `INN-151` | #98 | `5341950` | Recorded-live capture format — Pydantic schema + Parquet/JSONL IO + sample fixture | Recorded-Live |

Wave 1 收尾时 `origin/main` 状态见 PR #102 `11bbd68 backup-account overnight kickoff handoff` baseline。

### 3.2 Wave 2 — drift consolidation + broker spec/impl + confluence spec/impl + entry-protocol spec + atom expansion

| Issue | PR # | Merge commit | spec / 组件 | 步骤 |
| --- | --- | --- | --- | --- |
| `INN-152` | (smoke only) | — | Daemon spawn credential smoke test — backup account verification | (smoke) |
| `INN-153` | #105 | `b246f4b` | drift-consol — v4 drop-Redis fold-in + 5 CCR Accepted (CCR-0006/0007/0008/0009/0010) + enum 合并 + SetupQualityFlags 隔离 directive | cross-cutting |
| `INN-154` | #106 | `bb1d711` | BrokerAdapter scope expand — multi-instrument + 3 profile + CandleSource Protocol LEAD spec | Step 7 / Broker |
| `INN-155` | #108 | `4807e00` | Confluence v0.2 — 7 维 weighted + SetupQualityTier + HTF Authority + atom quality_flag backfill LEAD spec | Step 2 / 6 |
| `INN-156` | #104 | `a0c1795` | Inducement detector — ICT canonical event atom | Step 4 |
| `INN-157` | #109 | `b6d7aaf` | HTF PDA multi-timeframe overlap detector — Confluence LocationScore core input | Step 2 / 4 |
| `INN-158` | #103 | `64ac548` | PaperSimBrokerAdapter — BrokerAdapter Protocol 9 method + multi-instrument | Step 7 / Broker |
| `INN-159` | #110 | `ae72fc6` | TimeEngine v1 — TimingContext (killzone/macro/anchors) for confluence input | Step 2 / 6 |
| `INN-160` | #114 | `c0d7b61` | WeeklyBiasEngine v0.1 — narrative aggregator's HTF tier | Step 1 / 3 |
| `INN-161` | #117 | `56c0695` | SessionBiasEngine v0.1 — narrative aggregator's session tier | Step 1 / 3 |
| `INN-162` | #121 | `27b4cca` | IntradayBiasEngine — narrative aggregator's NY-tier (4-tier chain) | Step 1 / 3 |
| `INN-163` | #122 | `c8e03bc` | NarrativeAggregator — pure-function 4-tier bias convergence | Step 1 |
| `INN-164` | #112 | `af15184` | SMT Divergence detector — ICT canonical intermarket event | Step 4 |
| `INN-165` | #119 | `44c337f` | DealingRange + PD detector — manual PM rebase W2-07 | Step 2 / 4 |
| `INN-166` | #111 + #116 | `550c37f` + `3f35b66` | EntryModelProtocol v1 spec + CCR-0011/0012 draft + v1.1 explicit W1-01 isolation enforcement | Step 5 |
| `INN-167` | #113 | `1e4086b` | Bias backtest harness — tests/harness/bias/ replay runner + 80% gate + fixture skeleton | Bias Harness |

### 3.3 Wave 3 — Confluence v0.2 impl + Entry v1 impl + Setup state machine v1 + Risk v1 R1/R2/R3 + TVPaper completeness + Review LEAD spec

| Issue | PR # | Merge commit | spec / 组件 | 步骤 |
| --- | --- | --- | --- | --- |
| `INN-168` | #118 | `33b0f0a` | Notification N1 acceptance — 5 scenarios + real-PG worker drive + Feishu real-send blocker | Notification |
| `INN-169` | #124 | `c3fb159` | ConfluenceEngine v0.2 implementation — 7-dim weighted + SetupQualityTier + atom quality_flag backfill | Step 2 / 6 |
| `INN-170` | #126 | `e6059f3` | Unicorn Entry Model v1 — soft-confluence quality flags + UnicornSpecificFlags isolation | Step 5 |
| `INN-171` | #127 | `ab1deb8` | OTE Entry Model v1 — soft-confluence quality flags + OTESpecificFlags isolation | Step 5 |
| `INN-172` | #128 | `29a4df0` | SetupStateMachineV1 — LTF CISD trigger + bias-flip invalidation | Step 5 / 6 |
| `INN-173` | #129 | `84c159d` | Risk v1 R1 — DynamicSize + soft governor / cooldown / multi-setup budget | Step 7 |
| `INN-174` | #130 | `e3d1e2a` | Risk v1 R2 dead-man + R3 portfolio aggregator | Step 7 |
| `INN-175` | #132 | `d2432b3` | TVPaperBrokerAdapter completeness — structured get_positions / two-phase flatten_all / richer health_check | Step 7 / Broker |
| `INN-176` | #120 | `afb9389` | ReviewEngine v1 LEAD spec — DailyReview + PostTradeReview + TradeJournalRepo + Phase 11+ feedback loop | Step 8 |
| `INN-177` | #125 | `23834d4` | Confluence v0.2 acceptance — 5 scenarios + 200-bar MNQ M5 fixture | Step 2 / 6 / QA |
| `INN-178` | #131 | `1f766f0` | Risk v1 R3 acceptance — 5 scenarios + paper-sim flatten_all | Step 7 / QA |

### 3.4 Wave 4 — ReviewEngine impl + systemd SD1 + RecordedLive RL2/RL3 + CLI FastAPI + Bias harness 4-spec wire + Storage A4 / Scheduler S3 acceptance

| Issue | PR # | Merge commit | spec / 组件 | 步骤 |
| --- | --- | --- | --- | --- |
| `INN-179` | #133 | `6a9983b` | ReviewEngine v1 + TradeJournalRepo | Step 8 |
| `INN-180` | #134 | `7291162` | systemd unit + install script + smoke test | systemd |
| `INN-181` | #137 | `932e2d6` | RecordedLive RL2/RL3 — import_tool CLI + RecordedLiveCandleSource + pacing engine | Recorded-Live |
| `INN-182` | (PR pending) | `8548148` | CLI2 FastAPI /metrics /health /version | CLI |
| `INN-183` | (cancelled) | — | BiasHarness 80%Gate — Phase 11+ defer per Patrick 2026-05-07 决断 | (deferred) |
| `INN-184` | (blocked) | — | E2E SD2 PaperLive 24h dryrun — 等 80%Gate cancel + dispatch | (blocked) |
| `INN-185` | #123 | `3999833` | Storage A4 + Scheduler S3 acceptance — 5+5 scenarios | Storage / Scheduler / QA |
| `INN-186` | #136 | `7745ad2` | Bias harness 4-spec wire + seed fixtures | Step 1 / Bias Harness |
| `INN-187` | (本 PR) | (待 merge) | M2 Final Integration Spec + paper-live readiness（本 spec） | integration |
| `INN-188` | (in_progress) | — | Power of 3 / AMD phase tracking detector — Narrative atom 扩展 | Step 4 (wave-5 candidate) |

Wave 4 期间 main session config 切换：PR #135 `84544b4 [M2][config] Switch DeepSeek model map to v4-pro (Patrick 2026-05-07)` —— DeepSeek 模型映射切换到 v4-pro 正式型号，影响 LLM 层调用（per `llm_provider_contract.md` v0.1 §4 routing）。

### 3.5 Audit trail 自检语句

reviewer 可在 fresh checkout + `origin/main@932e2d6`（INN-187 baseline）下执行以下命令复跑获得同样 entry 数：

```bash
git log --oneline | grep -E "^[0-9a-f]{7} M2 INN-(12[0-6]|129|13[0-9]|14[0-9]|15[0-9]|16[0-9]|17[0-9]|18[0-6])" | wc -l
# expected: 30 entries (wave 1 + 2 + 3 + 4 EXEC merged into main; LEAD spec PR 也含其中)
```

---

## 4. 组件集成图（text-based）

### 4.1 Daemon 进程内组件依赖（单进程 asyncio + uvloop）

```text
                    paper-run daemon (Typer entry, asyncio+uvloop)
                                    │
                ┌───────────────────┼─────────────────────────────┐
                │                   │                             │
                ▼                   ▼                             ▼
          AsyncIOScheduler    BarCloseDispatcher           FastAPI (HTTP)
          (APScheduler 3,    (in-process callback,         ─ /metrics scrape
           PG jobstore)       ClosedBarSource → engines)    ─ /health probe
                │                   │                       ─ /version
                │                   │
        ┌───────┼─────────┐         │
        ▼       ▼         ▼         ▼
  daily_bias  session_  orderflow  intraday_bias
  (cron 0 0  bias       (15 min)   (every closed bar)
   * * *)    (cron x3)
        │       │         │         │
        └───────┴────┬────┴─────────┘
                     ▼
              NarrativeAggregator (4-tier convergence)
                     │
                     ▼  MarketNarrative (frozen w/ engine_versions, dol_hierarchy, evidence,
                                         aggregator_warnings, aggregator_version)
                     │
   ┌─────────────────┴──────────────────┐
   ▼                                    ▼
TradingPlan provider             ConfluenceEngine v0.2
(structured plan from            (HTF Authority — 7 维 weighted scoring,
 narrative + DOL hierarchy)       LocationGroup 0.30 / event 0.20 / bias 0.20 /
   │                              geometry 0.15 / timing 0.15)
   │                                    │ (回补 atom MarketStructureEvent.htf_aligned / .at_htf_pda)
   ▼                                    │
EntryEngine Router (per symbol × per model)
   │                                    │
   ├─ UnicornEntryDetector v1 ─────────►│
   ├─ OTEEntryDetector v1 ─────────────►│
   ├─ (SilverBullet v1 — Phase 11+)     │
   ├─ (ICT2022 v1 — Phase 11+)          │
   ├─ (OSOK v1 — Phase 11+, weekly)     │
   ├─ (TurtleSoup v1 — Phase 11+)       │
   ├─ (Venom v1 — Phase 11+)            │
   └─ (IFVG v1 — Phase 11+)             │
         │                              ▼
         │                       ConfluenceScore (frozen w/ tier, weights, evidence)
         ▼                              │
   SetupStateMachine v1                 │
   (ARMED → TRIGGERED → FILLED          │
    → CLOSED, with INVALIDATED /        │
    EXPIRED branches)                   │
         │                              │
         ▼                              │
   build_*_trade_candidate(setup, ..., confluence_score=score.total_score)
         │
         ▼
   TradeCandidate (frozen)
         │  multi-setup same-bar → 按 confluence_score 降序 sort
         ▼
   RiskEngine v1.evaluate(candidate, snapshot, account_state, current_open_positions)
   ─ R1 sizing：account_equity * max_risk_pct_per_trade / sl_distance / point_value (floor)
   ─ R2 dead_man_switch v0：5 trigger (heartbeat / quantity_mismatch / scheduler / pg / sl_breach)
   ─ R3 portfolio aggregator + max_concurrent_risk_pct 5% 上限
   ─ daily_loss_governor (SOUL 3% default) + consecutive_loss_cooldown (3 streak / 60 min)
         │
         ▼
   RiskDecision (approved / rejected / needs_review, frozen)
         │  (advisory only — confluence_score 写 RiskDecision.notes)
         ▼
   build_order_intent(decision, candidate)
         │
         ▼
   OrderIntent (frozen, status="ready")
         │
         ▼
   BrokerAdapter (per `broker_adapter_scope_v1.md` 9-method Protocol + capability matrix)
   ─ paper-sim profile (Stage B)：InternalPaperBrokerAdapter (multi-instrument capable)
   ─ tv-mcp profile (Stage A)：TVPaperBrokerAdapter (single-instrument)
   ─ external profile (Stage C/D, defer)：Tradovate / ProjectX (per ADR-001 v2 + ADR-008)
         │
         ├─ entry phase ExecutionReport (frozen)
         │
         ▼
   PostFillBarStepMonitor (per closed bar, monitor SL / TP1 / TP2 / EOD / dead_man)
         │
         ├─ exit phase ExecutionReport (frozen w/ exit_reason ∈
         │     {sl_hit, tp1_hit, tp2_hit, trailing_sl, eod_force_close, dead_man_triggered})
         │
         ▼
   PositionState lifecycle (open → partial → closed)
         │
         ▼
   ReviewEngine v1
   ─ run_post_trade_review(trade_id) → PostTradeReviewReport (frozen)
   ─ run_daily_review(date) → DailyReviewReport (frozen, cron 0 16 * * *)
   ─ run_weekly_review(week_anchor) → WeeklyReviewReport (cron 0 17 * * 5, defer 业务规则)
         │
         ├─ TradeJournalRepo (PG: post_trade_reviews / daily_reviews 双表)
         ├─ NotificationProducer (event_kind={daily_review_completed, daily_review_failed,
         │                                      post_trade_review_failed, dead_man_triggered, ...})
         └─ BiasFeedbackProvider (Phase 11+)
                │
                ▼  inject "## 最近 N 日 lesson 摘要" into next daily/weekly bias prompt
            (best-effort, fail-open)
```

### 4.2 数据存储路径

```text
PG (PostgreSQL 16 + TimescaleDB extension + pgvector)
  ├─ market_data_candles           (TimescaleDB hypertable, 7d compress / 5y retention)
  │      ← RecordedLiveCandleSource.import_tool (Parquet/JSONL bulk insert)
  │      → RecordedLiveCandleSource.read (replay → ClosedBarSourceStep envelope)
  ├─ trade_history                  (OLTP, append-only ledger)
  ├─ position_lifecycle             (OLTP)
  ├─ daily_pnl_state                (Risk v1 R1 daily loss governor state)
  ├─ loss_streak_state              (Risk v1 R1 consecutive loss cooldown state)
  ├─ notification_queue             (PG durable queue, SELECT FOR UPDATE SKIP LOCKED)
  ├─ notification_dlq               (fail-N-retries dead letter queue)
  ├─ audit_log                      (JSONB context, all stages)
  ├─ llm_call_log                   (LLM provider / model / tokens / cost / latency)
  ├─ scheduler_jobstore             (APScheduler 3 SQLAlchemyJobStore)
  ├─ post_trade_reviews             (Review v1, schema in review_engine_spec.md §6.1)
  ├─ daily_reviews                  (Review v1, schema in review_engine_spec.md §6.2)
  └─ pgvector embeddings            (Phase 11+ RAG / similar-trade retrieval, defer)

filesystem
  ├─ data/recorded_live_captures/<source_id>/<symbol>/<timeframe>/<YYYY-MM-DD>.{parquet,jsonl}
  └─ tests/fixtures/replay_data/local_historical_*.csv (sanitized M1 acceptance fixture only)
```

### 4.3 触发链 / 时序

```text
─── bar-close 触发链（毫秒级 in-process callback）─────────
  ClosedBarSource emit closed Candle
    → BarCloseDispatcher (engine_event_callback per scheduler v4)
        → IntradayBiasEngine.update (M5/M15 closed bar)
        → NarrativeAggregator.recompute (4-tier merge)
        → 全 PDA detectors.scan_closed_bars (streaming backend)
        → EntryEngine Router.detect → SetupStateMachine.step
        → ConfluenceEngine.score → build_trade_candidate
        → RiskEngine.evaluate
        → BrokerAdapter.place_order (if approved)
        → PostFillBarStepMonitor.check (open positions)

─── cron 触发链（APScheduler 3 PG jobstore, ET timezone）─
  0 0  * * *  → daily_bias        (LLM call recorded → MarketNarrative weekly+daily tier)
  0 2  * * *  → session_bias      (Asia / London / NY-AM / NY-PM session boundaries)
  0 7  * * *  → session_bias
  0 13 * * *  → session_bias
  */15 * * * * → orderflow         (15min snapshot, narrative reconvene)
  55 15 * * 1-5 → ny_flatten       (NY 15:55 ET force-flatten if config'd)
  0 16 * * *  → daily_review      (after 15:55 NY close, ReviewEngine.run_daily_review)
  0 17 * * 5  → weekly_review     (Friday 17:00 ET, defer 业务规则)
  * * * * *   → health_check       (per-minute scheduler heartbeat)
  0 0 1 * *   → cost_report        (monthly LLM cost report)

─── dead-man 触发链（client-side heartbeat polling, 15s interval v0）─
  paper-run daemon main loop tick
    → DeadManSwitch.evaluate(daemon_state, open_positions, last_heartbeat_at, ...)
        ├─ trigger A: SL price 越界 (broker stage C only, paper-sim 不适用)
        ├─ trigger B: OrderIntent.quantity != RiskDecision.position_size
        ├─ trigger C: heartbeat dead > 120s
        ├─ trigger D: scheduler tick stuck > 180s
        └─ trigger E: PG dead > 60s (重连失败累计)
    → 任一 trigger fire → force_close_all_positions(reason)
        → 每个 open/partial position → PostFillBarStepMonitor exit phase ExecutionReport
              w/ exit_reason="dead_man_triggered" (per CCR-0006 Accepted)
        → NotificationProducer event_kind="dead_man_triggered" (critical)
        → audit_log dead_man_trigger_reason ∈
              {heartbeat_dead, quantity_mismatch, scheduler_stuck, pg_dead, sl_breached}
```

### 4.4 systemd 进程托管层

```text
─── systemd unit (system-level, ict-trader.service) ───
  Type=simple v0 / Type=notify v0.1 (defer)
  User=ict-trader (non-root, --system --no-create-home --shell /usr/sbin/nologin)
  Restart=on-failure + RestartSec=5 + StartLimitBurst=5 + StartLimitIntervalSec=600
  KillSignal=SIGTERM + TimeoutStopSec=30s (CLI 内 budget 5s)
  StandardOutput=journal + StandardError=journal + SyslogIdentifier=ict-trader
  EnvironmentFile=/etc/ict-trader/env (mode 0640 root:ict-trader)
  hardening: NoNewPrivileges + ProtectSystem=full + ProtectHome=true + PrivateTmp=true
             + ProtectKernelTunables + ProtectControlGroups + RestrictAddressFamilies
             + LockPersonality + MemoryDenyWriteExecute
  resources: LimitNOFILE=65536 + MemoryMax=2G + TasksMax=512
  WantedBy=multi-user.target

─── ops 命令（runbook §8）───
  sudo bash scripts/install_systemd.sh           # idempotent install
  sudo systemctl daemon-reload && enable ict-trader.service
  sudo systemctl start ict-trader
  journalctl -u ict-trader -f                    # 实时 log
  curl http://localhost:9091/health              # external probe (200 healthy / 503 down)
  curl http://localhost:9090/metrics             # Prometheus scrape
```

---

## 5. M2 已实施 vs Phase 11+ Readiness Matrix

下表把 wave 1+2+3+4 期间产出落到三档：（A）已实施 + acceptance pass；（B）已 merged 但 acceptance pending；（C）Phase 11+ defer / blocker；（D）Cancelled。

### 5.1 Step 1-4 narrative + HTF + orderflow + PDA

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| MarketNarrative v0.1 schema (含 CCR-0008/0009/0010 字段) | wave-1/2 | A | INN-153 PR #105 + INN-163 PR #122 |
| WeeklyBiasEngine v0.1 | wave-2 | A | INN-160 PR #114 |
| SessionBiasEngine v0.1 | wave-2 | A | INN-161 PR #117 |
| IntradayBiasEngine | wave-2 | A | INN-162 PR #121 |
| DailyBiasEngine v0.1 (recorded-LLM) | wave-1 | A | DeepSeek primary 已切 v4-pro (PR #135) |
| NarrativeAggregator (4-tier convergence) | wave-2 | A | INN-163 PR #122 |
| Bias backtest harness runner + seed fixture | wave-2 → wave-4 | A | INN-167 PR #113 + INN-186 PR #136 |
| Bias 80% accuracy gate (real fixture-driven) | wave-4 | C | INN-183 已 Cancelled (Patrick 2026-05-07 决断 — 不阻塞 paper-live；gate 由真实 paper trading data feed 提供 fixture) |
| HTF PDA multi-timeframe overlap detector | wave-2 | A | INN-157 PR #109 |
| TimeEngine v1 (TimingContext) | wave-2 | A | INN-159 PR #110 |
| ConfluenceEngine v0.2 HTF Authority | wave-3 | A | INN-169 PR #124 + INN-177 PR #125 acceptance |
| Inducement detector | wave-2 | A | INN-156 PR #104 |
| SMT Divergence detector | wave-2 | A | INN-164 PR #112 |
| DealingRange + PD detector | wave-2 | A | INN-165 PR #119 |
| Power of 3 / AMD phase detector | wave-5 candidate | C | INN-188 in_progress (新增 narrative atom，wave-5 EXEC) |
| 13 atom streaming/batch dual-mode | wave-1 | A | INN-131 PR #79 + INN-141 PR #99 + INN-144 PR #89 |

### 5.2 Step 5-6 entry + setup

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| EntryModelProtocol v1 spec (9 method, 8 SetupModel, Setup.specific_flags discriminated union) | wave-2 | A | INN-166 PR #111 + #116 (v1.1 explicit isolation) |
| Unicorn Entry Model v1 impl | wave-3 | A | INN-170 PR #126 |
| OTE Entry Model v1 impl | wave-3 | A | INN-171 PR #127 |
| SilverBullet Entry Model v1 impl | Phase 11+ | C | depend on CCR-0011/0012 Accepted + wave-3+ trading-flow EXEC |
| ICT2022 Entry Model v1 impl | Phase 11+ | C | 同上 |
| OSOK Entry Model v1 impl (weekly mode) | Phase 11+ | C | 同上 + scheduler weekly trigger 集成 |
| TurtleSoup Entry Model v1 impl | Phase 11+ | C | 同上 |
| Venom Entry Model v1 impl | Phase 11+ | C | 同上 |
| IFVG Entry Model v1 impl | Phase 11+ | C | 同上 |
| SetupStateMachine v1 (ARMED→TRIGGERED→FILLED+INVALIDATED+EXPIRED) | wave-3 | A | INN-172 PR #128 |
| ConfluenceEngine v0.2 7-dim weighted + SetupQualityTier + atom quality_flag backfill | wave-3 | A | INN-169 PR #124 + INN-177 PR #125 |

### 5.3 Step 7 trade (Risk + Order + Execution + Position)

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| Risk v1 R1 sizing + soft governor + cooldown + multi-setup budget | wave-3 | A | INN-173 PR #129 |
| Risk v1 R2 dead_man_switch v0 (5 trigger client-side) | wave-3 | A | INN-174 PR #130 |
| Risk v1 R3 portfolio aggregator (max_concurrent_risk_pct 5% 上限) | wave-3 | A | INN-174 PR #130 + INN-178 PR #131 acceptance |
| `ExecutionExitReason.dead_man_triggered` enum value | wave-2 | A | CCR-0006 Accepted by INN-153 PR #105 |
| BrokerAdapter Protocol 9 method + capabilities matrix | wave-1/2 | A | INN-154 PR #106 spec + INN-158 PR #103 PaperSim impl |
| TVPaperBrokerAdapter completeness (Stage A) | wave-3 | A | INN-175 PR #132 |
| External BrokerAdapter (Tradovate / ProjectX, Stage C/D) | Phase 11+ | C | depend on ADR-001 v2 + ADR-008 D1-D4 决议 + Patrick 拍板 + live broker 凭据 |
| Post-fill bar-step SL/TP/EOD/trailing monitor | wave-1 | A | INN-121 PR #60 spec + INN-122 PR #64 impl + INN-126 PR #71 acceptance |
| Risk v1.1 weekly DD + per-instrument override + trailing SL | Phase 11+ | C | per `risk_layer_contract.md` v1 §1.2 defer list |
| Risk v1 confluence-driven threshold reject | Phase 11+ | C | per `risk_layer_contract.md` v1 §1.2 + confluence v1 联合 LEAD spec |

### 5.4 Step 8 review

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| ReviewEngine v1 spec (8 method) | wave-3 | A | INN-176 PR #120 |
| ReviewEngine v1 impl + TradeJournalRepo + 2 PG 表 | wave-4 | A | INN-179 PR #133 |
| run_post_trade_review (8 SOP step + LLM step 4) | wave-4 | A | included in INN-179 |
| run_daily_review (8 SOP step + LLM step 5) | wave-4 | A | included in INN-179 |
| run_weekly_review API shape (defer 业务规则) | wave-4 | C | API stub locked, business rules → `INN-trade-review-weekly` Phase 11+ |
| Phase 11+ feedback loop wiring (BiasFeedbackProvider injection into bias prompts) | Phase 11+ | C | review v1 已搭好 hook；下游 bias engine prompt patch 待 wave-5+ |
| LessonLabelTaxonomy v1 (CCR-0014 Proposed) | Phase 11+ | C | depend on CCR-0014 Accepted + product 决议 lesson 维度 |
| TradeReview 字段扩 5 项 (CCR-0013 Proposed) | Phase 11+ | C | depend on CCR-0013 Accepted + trading-flow EXEC R1 patch |

### 5.5 Cross-cutting 基础设施

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| Storage A1 PG schema + TimescaleDB hypertable + pgvector + Alembic | wave-1 | A | INN-129 PR #78 |
| Storage A2 v0 5 repos + types | wave-1 | A | INN-134 PR #81 |
| Storage A3 docker compose + scripts + config + health + metrics | wave-1 | A | INN-140 PR #88 |
| Storage A4 acceptance | wave-4 | A | INN-185 PR #123 |
| Scheduler S1 skeleton + 3 v0 handlers (v4 drop-Redis form) | wave-1 | A | INN-145 PR #90 |
| Scheduler S2 AsyncIOScheduler + PG jobstore + listeners + metrics | wave-1 | A | INN-148 PR #95 |
| Scheduler S3 acceptance | wave-4 | A | INN-185 PR #123 |
| Notification N1 PG durable queue + Feishu + DLQ + 7 unit test | wave-1 | A | INN-150 PR #100 |
| Notification N1 acceptance (5 scenarios + real-PG worker drive) | wave-2 | A (with caveat) | INN-168 PR #118 — Feishu real-send blocker 已记录到 acceptance（不影响 functional acceptance pass） |
| CLI Typer + 5 subcommand skeleton + lifespan | wave-1 | A | INN-146 PR #92 |
| CLI FastAPI /metrics /health /version | wave-4 | A | INN-182 (`8548148`) |
| LLM provider chain (DeepSeek v4-pro primary + Anthropic + Gemini fallback) | wave-1 | A | INN-123 PR #63 spec + INN-124 PR #67 impl + PR #135 v4-pro switch |
| Live LLM call (production paper-live) | Phase 11+ | C | recorded-LLM v0; cost budget gate 待 LEAD batch |
| RecordedLive RL1 capture format Parquet/JSONL | wave-1 | A | INN-151 PR #98 |
| RecordedLive RL2/RL3 import_tool + Source + 3 pacing mode | wave-4 | A | INN-181 PR #137 |
| RecordedLive RL4 acceptance + chaos + sample import + replay equivalence | wave-4 | B | acceptance scenario 5 已 spec'd in `recorded_live_data_contract.md` §7；具体 PR # 是否单独切出由 wave-5 Main Session Claude 编排（当前 RL2/RL3 PR #137 已含部分 unit test） |
| systemd unit + install script + smoke test | wave-4 | A | INN-180 PR #134 |
| systemd Type=notify v0.1 升级 (sd_notify) | Phase 11+ | C | per `systemd_and_paper_live_acceptance_contract.md` v0 §1.2 defer |
| Paper-live e2e SD2 24h dryrun (5 scenario acceptance) | wave-4+ | C | INN-184 blocked — 等 80%Gate Cancelled 决议 → Phase 11+ open |
| Bias Backtest Harness 4-spec wire + seed fixtures | wave-4 | A | INN-186 PR #136 |
| Bias 80% accuracy gate (real-fixture pass) | Phase 11+ | D | INN-183 cancelled per Patrick 2026-05-07 — gate 在 paper-live 上线后由真实 trading data 提供 fixture |

### 5.6 Decision-only / governance items

| 项 | wave | 状态 | 说明 |
| --- | --- | --- | --- |
| M2 Charter | wave-1 | B (in_review) | INN-120 |
| Production tech stack v4 (drop Redis from MVP) | wave-1 | A | `production_tech_stack.md` v4 (PR #77) |
| drift consolidation v4 (5 CCR Accepted + enum 合并 + SetupQualityFlags 隔离 directive) | wave-2 | A | INN-153 PR #105 |
| ProjectX Gateway research + ADR-008 draft | wave-1 | A (research only) | INN-139 PR #86; D1-D4 mitigations Phase 11+ |
| ADR-001 v2 (Stage A/B/C/D + Shared-Account Safety Policy) | M1 era | A (frozen) | 引用基线 |

---

## 6. CCR 状态总结

### 6.1 Accepted (历史档案)

| ID | Title | Accepted 时机 |
| --- | --- | --- |
| `CCR-0000` | Establish M1 contract baseline | M1 era |
| `CCR-0001` | Solidify plan input boundary | M1 era |
| `CCR-0002` | Define ExecutionReport and paper-sim fill boundary | M1 era |
| `CCR-0003` | Broker adapter projection into ExecutionReport | M1 era |
| `CCR-0006` | `ExecutionExitReason.dead_man_triggered` enum value | INN-153 PR #105 (2026-05-06) |
| `CCR-0007` | `TradeCandidate.confluence_score` producer formalization | INN-153 PR #105 (2026-05-06) |
| `CCR-0008` | `MarketNarrative.dol_hierarchy: list[DOLEntry]` | INN-153 PR #105 (2026-05-06) |
| `CCR-0009` | `MarketNarrative.evidence: list[EntityRef]` | INN-153 PR #105 (2026-05-06) |
| `CCR-0010` | `MarketNarrative.aggregator_warnings + engine_versions + aggregator_version` | INN-153 PR #105 (2026-05-06) |

### 6.2 Open / Proposed (Phase 11+ 上线决策依赖项)

| ID | Title | Status | Unblock condition | Source spec |
| --- | --- | --- | --- | --- |
| `CCR-0004` | InstrumentRegistry + SessionCalendar for multi-symbol detector defaults | Proposed | User / Main Session Claude 裁决 — multi-instrument 真上线前必须 Accept；可与 Step 7 BrokerAdapter multi-instrument profile 同 batch | `INN-100` / `INN-102` (M1 baseline) |
| `CCR-0005` | HTF Authority — Confluence Engine 单一 HTF score owner + atom `htf_aligned` / `at_htf_pda` 回补归属 | Proposed | Patrick 2026-05-06 22:30 CST 已决断锁；CCR formalization 在 Confluence v0.2 spec PR #108 内的 §17.2；Accept 后 partial supersede `confluence_layer_contract.md` v0.2 §1.3.11 | `INN-155`, future `INN-155-C1` / `INN-155-C2` |
| `CCR-0011` | `SetupModel` enum 扩 2→8（新增 SILVER_BULLET / ICT_2022 / OSOK / TURTLE_SOUP / VENOM / IFVG） | Proposed | EntryModelProtocol v1 spec (`INN-166`) review + User/Main Session Claude 同 batch 决议 CCR-0012；Accept 后 6 detector EXEC 才能立项 | `INN-166`, future EXEC E1 / E3-E8 |
| `CCR-0012` | `Setup.specific_flags: SpecificFlags \| None` discriminated union + SetupQualityFlags 通用化 | Proposed | 同 CCR-0011 batch；Accept 后 trading-flow EXEC E1 落 SetupQualityFlags 删 3 model-specific 字段 + 8 个 `<Model>SpecificFlags` schema | `INN-166` (W1-01 §17.4 directive 上游已 Accepted) |
| `CCR-0013` | `TradeReview` 字段扩 5 项（`outcome` / `lesson_labels` / `setup_quality_score` / `bias_alignment_ex_post` / `harness_label`） | Proposed | ReviewEngine v1 spec (`INN-176`) review + User/Main Session Claude 决议；Accept 后 trading-flow EXEC R1 patch `src/ict_trader/trade_manager/models.py::TradeReview` | `INN-176`, future trading-flow EXEC R1 |
| `CCR-0014` | contract 化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` + 引入 `LessonLabelTaxonomy v1` | Proposed | 同 CCR-0013 batch；Accept 后 contracts.md §7.3 / §7.4 / §7.5 入 Report 实体 + LessonLabelTaxonomy v1 字段集合锁 | `INN-176` |

**LEAD recommendation**：6 个 open CCR 在 paper-live 真上线前应分两 batch 决议：

- **Batch 1**（paper-live MVP 前，wave-5）：CCR-0011 + CCR-0012 + CCR-0013 + CCR-0014（entry detector 8 model + review entity contract）— 这四个一起 Accept 才能让 Phase 11+ entry detector 6 model + review v1 完整数据流跑通。
- **Batch 2**（paper-live multi-instrument 升级前）：CCR-0004 + CCR-0005（multi-instrument registry + HTF Authority formal lock）— 单 NQ instrument 跑通后，加 MNQ / ES / 金属组前必须 Accept。

### 6.3 Rejected / Deferred

无。所有当前 open CCR 状态均为 `Proposed`，无 `Rejected` / `Deferred`。

---

## 7. Decision #21 / #26 / #27 + Patrick 弹性原则 + harness 范式 final lock

本节把散在 8 步链路 spec / `instructions/SOUL.md` / `instructions/Project_Memory_and_Strategy.md` / `docs/m1/contract_change_requests.md` §17 / `knowledge/conflicts.md` 的五条 cross-cutting 原则汇总锁定。

### 7.1 Decision #21 — 识别 / 质量分离铁则

- **来源**：`instructions/Project_Memory_and_Strategy.md` Decision 21；`knowledge/conflicts.md` #039 (concept 类目 = atom 在下游 Engine 的消费契约)；`docs/m2/confluence_layer_contract.md` v0.2 §1.3.2；`docs/m2/risk_layer_contract.md` v1 §1.3.2；`docs/m2/entry_model_protocol_v1.md` v1.1 §1.3.2。
- **物理化锁**：
  - **Detector / Setup emit gate**：geometric / temporal precondition only（gap / delivery / event / external_liq atom 进 emit gate）；**`SetupQualityFlags` 与 `<Model>SpecificFlags` 不参与 emit gate**。
  - **Confluence Engine**：deciding layer，不创造 atom，不写 SetupDecision.status。`confluence_score` 不影响 setup 是否 emit；只影响 multi-setup 资金竞争 sort 与 `RiskDecision.notes` advisory。
  - **Risk Engine**：safety / discipline layer，不替 setup_engine 改"是否成立"，不替 confluence 改"是否值得交易"；只在已成立 + 已打分基础上机械 enforce 1% / 3% / 1:2 RR / streak / dead-man。
  - **Review Engine**：closure + reflection + feedback layer，**不**参与下一笔 trade 的 emit gate（"stillness is king"）；Phase 11+ feedback 通过 lesson summary 注入 bias prompt 增强，不是 setup 自动屏蔽。
- **violation 检测**：任何把 quality_flag 倒挂回 emit gate / 把 confluence_score 倒挂回 setup emit / 把 risk reject 倒挂回 setup invalidate 的实现 = bug，CR 必须 reject。

### 7.2 Decision #26 — Pine→Python detector 翻译路径（战略 pivot）

- **来源**：`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`；`instructions/Project_Memory_and_Strategy.md` Decision 26；`docs/PINE_TO_PYTHON_METHODOLOGY.md`；`docs/PINE_INDICATOR_INVENTORY.md`；`docs/ADR/ADR-005-pine-to-python-translation-policy.md`。
- **物理化锁**：
  - Phase 2-4 全部 detector 实施走 Pine→Python 翻译路径（Pine candidate inventory → cross-check → Python detector v3 redo via Pine source）。
  - **不**回到 from-scratch detector 路径（Patrick 拒绝沉没成本）。
  - Phase 5+ 自构层（SOP / Entry Model / Confluence / Risk Manager）才走 from-scratch L2_TO_L3_METHODOLOGY 7-step。
- **状态**：Phase 2/3 已完成 detector v3 redo via Pine（13 atom 进现役 + wave-2 4 atom 扩展）；Phase 4 未起步（仍 sub-atom 治理待 Phase 11+）。

### 7.3 Decision #27 — Taxonomy v2.1 五层架构 + 7 类 ~50 atoms

- **来源**：`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`；`knowledge/GLOSSARY.md` v2.0；`instructions/Project_Memory_and_Strategy.md` Decision 27。
- **物理化锁**：
  - **5 层架构**：Atoms（concept yaml）→ Detectors（Python class，scan closed bar emit `MarketStructureEvent`）→ SOPs（yaml 知识）→ Engines（Python code）→ System（runtime app）。
  - **7 类 atom 目录**（替代旧 `pda/ liquidity/ structure/ bias/`）：`gap/ delivery/ key_level/ external_liq/ event/ narrative/ time/ meta/`。
  - **SOP yaml = 数据，Engine = 代码，二者两层不要混淆**：Engine 消费 SOP 而不是把 SOP 业务规则硬编码进 Engine class。
  - 跨层引用矩阵：Atoms 不依赖 Detectors / SOPs / Engines；Detectors 只读 Atoms；SOPs 只读 Atoms；Engines 读 Atoms / SOPs / Detector outputs；System 编排所有 Engine。
- **当前 corpus 实施**：13 现役 atom + 4 wave-2 扩展 atom（HTFPDAOverlap / Inducement / SMTDivergence / DealingRange-PD）= 17 atom；5 类目录已建（gap / delivery / event / external_liq / key_level / narrative / time）；narrative atom（DOL / dealing_range / premium_discount / killzone / macro_window / NWOG-NDOG / Power-of-3-AMD）扩展由 wave-5 INN-188 起步。

### 7.4 Patrick 弹性原则

- **来源**：`instructions/SOUL.md` §⓪ "纪律预置 = 引擎出厂默认 1% / 3% / 1:2 RR"；§⓪ 工程能力 "唯一出口链路：tv_symbol → tv_ohlcv → 算法判定 → tv_place_order"；2026-05-07 anti-laziness pledge lock。
- **物理化锁**：
  - **纪律预置 ≠ 每单现场商量**：风控参数（`max_risk_pct_per_trade=1.0` / `max_daily_loss_pct=3.0` / `consecutive_loss_streak_threshold=3` / `cooldown_minutes=60` / `max_concurrent_risk_pct=5.0`）是 Engine 出厂默认 + 机械化 enforce，不允许 caller 在某单破例放宽。
  - **弹性 = Layer 边界清晰 + 失败兜底**：每层 fail-closed（needs_review / rejected / degraded）而不是 silent fall-back；review 与 feedback 是 fail-open（fetch fail → baseline prompt），保证主链路不阻塞。
  - **anti-laziness pledge**：每个字段、每个分支、每个 quality flag 真实实现 + 测试覆盖；不允许 TODO / FIXME / pass placeholder / Ellipsis / NotImplementedError / 注释里写"this would handle X" / `assert True` 单测。
  - **harness 范式**：self-report DoD ✅ 必须能 PM 在 fresh checkout 同 commit hash 下复跑同样命令得同样数字结果。

### 7.5 harness 范式 final lock

- **来源**：CLAUDE.md 强制自我守则 (Patrick lock 2026-05-07)；`docs/m2/bias_backtest_harness_contract.md` v1 §1.3 reproducibility invariant。
- **物理化锁（每个 EXEC PR 落地必须满足）**：
  1. PR body 顶部 echo 完整 anti-laziness pledge（原文，不许改写）。
  2. 提供 PM 可复跑命令（含具体 pytest target / harness command），命令必须能在 fresh checkout + 同 commit hash 下产同样数字结果（test 数 / passed 数 / fail 数 / acceptance 度量）。
  3. 不允许 self-report DoD ✅ 但实际未跑过 harness 验证。
  4. 不允许最小化 cover 表面 case，跳过 quality flag 边界 / state machine 全路径 / Decision #21 边界。
  5. 如真无法在本 issue scope 内完成某项，必须 raise blocker / CCR 升级到 Main Session Claude，不在代码里留占位假装做完。
- **violation 后果**：PM review reject + agent 替换警告。
- **本 spec 自身的 harness 锚点**：见 §11.2。

### 7.6 Activity Attribution final lock

- 每个 issue / comment / handoff / PR body 必须明确 `Activity Actor: <agent name>`；用户记 `Approved By: User`；不写成"用户创建"。
- historical Codex-era activity 保持 `Main Session Codex`；2026-05-05 起新活动写 `Main Session Claude`。
- 本 spec 严守 `Activity Actor: ict-architecture-lead` + `Approved By: User (M2 paper-live readiness 收尾 2026-05-07)` + `Dispatched by: Main Session Claude`。

---

## 8. Cross-spec drift flag

本 spec 是整合 view，不引入新 drift flag。下表只汇总现有 spec 已 flag 但 Phase 11+ 才会动手 close 的 drift，便于 reviewer 一处可查。本 spec **不**私改任何 spec；下面每条 drift 只标"由谁负责 close + 何时 close"。

| Drift | Source spec | Owner | 何时 close |
| --- | --- | --- | --- |
| `risk_params.yaml` SOUL 1%/3% vs `Project_Memory_and_Strategy.md` Part 5.4 历史 2.0%/25.0% | `risk_layer_contract.md` v1 §16.9 | trading-flow EXEC R1 已 close (PR #129 yaml 重写) | 已收口 |
| Storage spec 新增 `daily_pnl_state` / `loss_streak_state` / `post_trade_reviews` / `daily_reviews` Alembic migration | `risk_layer_contract.md` v1 §16；`review_engine_spec.md` §11.2 | storage spec follow-up CCR + Alembic migration PR | wave-5 起 |
| Notification spec yaml `urgency_routing` 加 `daily_review_completed` / `daily_review_failed` / `post_trade_review_failed` / `dead_man_triggered` 默认 entry | `notification_layer_contract.md` §12 + `review_engine_spec.md` §13；`risk_layer_contract.md` v1 §17 | notification spec owner | Phase 11+ 上线前 |
| CLI spec 新增 `ict-trader review post-trade <trade_id>` / `ict-trader review daily <date>` / `ict-trader review backfill <date_range>` 入口 | `review_engine_spec.md` §11.4 | CLI spec owner | Phase 11+ wave-5 |
| `confluence_layer_contract.md` v0.2 §1.3.11 partial supersede by CCR-0005 | `confluence_layer_contract.md` v0.2 §17.2 | confluence spec owner (CCR-0005 Accept 后 spec patch) | CCR-0005 Accepted 同 PR |
| ProjectX D1-D4 mitigation spec entries (sandbox / time_in_force / heartbeat / customTag etc.) | `docs/ADR/ADR-008-projectx-broker-stage-c.md` §IM-1..IM-10 | broker-research / future Stage C INN-EXEC | Phase 11+ Stage C 上线前 |
| `bias_layer_contract.md` v0.1 §17 CCR draft → CCR-0008/0009/0010 Accepted 已 fold-in | `bias_layer_contract.md` v0.1 §17 | already closed by INN-153 | 已收口 |

---

## 9. Phase 11+ go / no-go 决策依赖

下表汇总 paper-live 24h 真上线（systemd-managed 单 NQ instrument paper-sim）的 go / no-go 决策依赖项。所有项必须由 Patrick / Main Session Claude 拍板，本 spec 仅陈述事实。

| 决策项 | 当前事实 | go 条件 | 决策方 |
| --- | --- | --- | --- |
| paper-live 上线 wave-5 启动 | 30 EXEC + 6 LEAD spec merged；CCR-0006..0010 Accepted；CCR-0011/0012/0013/0014 Proposed | （a）CCR Batch-1 (CCR-0011/12/13/14) Accepted；（b）SD2 24h dryrun pass；（c）`ict-trader paper-run --instrument NQ` smoke test 单跑 ≥4h 无 daemon crash | Patrick / Main Session Claude |
| 80%Gate fixture 必须 pass | INN-183 cancelled by Patrick 2026-05-07 | 跳过 80%Gate（用真实 paper trading 1 周 data 做 ex-post fixture，绕过 cold-start gate） | Patrick (2026-05-07 已决断跳过) |
| live LLM (production paper-live) 替换 recorded-LLM | recorded-LLM v0；DeepSeek v4-pro primary chain ready | （a）cost budget LEAD batch + 月度 budget 上限 + `cost_report` cron 接通；（b）prompt cache 接 multi-process 阶段后再启用（v4 drop-Redis 后 cache hit 0% 不接） | Patrick / Main Session Claude |
| Tradovate / ProjectX live broker (Stage C/D) | ADR-001 v2 Stage A/B/C/D 路线 + ADR-008 D1-D4 draft | （a）ADR-008 D1-D4 Accept；（b）Tradovate / ProjectX 凭据 + sandbox 验证 + 24h Stage C demo dryrun；（c）broker-side dead-man heartbeat 接通 | Patrick (broker 实盘审批) |
| multi-instrument 升级（NQ → +MNQ / ES / 金属组） | BrokerCapabilities `supports_multi_instrument` 字段已加；PaperSimBrokerAdapter multi-instrument 已实施 | （a）CCR-0004 (InstrumentRegistry + SessionCalendar) Accepted；（b）`risk_params.yaml` per-instrument override 设计（risk v1.1）；（c）NQ paper-live 跑 ≥2 周稳定后再扩 | Patrick / Main Session Claude |
| Type=notify systemd v0.1 升级 | v0 `Type=simple` 接受 5~10s race window | sd_notify 库依赖 + daemon `READY=1` 接通 + acceptance 验证 race 闭合 | systemd spec owner |
| weekly review v1 业务规则 | API shape 已锁，business rules defer | `INN-trade-review-weekly` LEAD spec 立项 + Patrick 拍板 weekly metric 集合 | Patrick / Main Session Claude |
| 6 个 future entry detector (SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG) impl | spec ready (entry_model_protocol_v1 v1.1)；CCR-0011/0012 Proposed | CCR-0011/0012 Accepted + 各 SOP yaml mature + trading-flow wave-5+ EXEC 派单（每个独立 INN-EXEC） | Main Session Claude |

---

## 10. Phase 11+ paper-live 上线 readiness checklist

以下 checklist 是 paper-live 24h 真上线前必须 close 的项。每项含 owner + 当前 status + unblock condition。**本 spec 不替 Main Session Claude 派单顺序拍板，只列事实**。

```text
[A] Contract 层（CCR Accept 必须先于 EXEC）
  [ ] CCR-0011 Accepted (SetupModel enum 扩 2→8)         — owner: Main Session Claude / Patrick
  [ ] CCR-0012 Accepted (Setup.specific_flags discriminated union + SetupQualityFlags 通用化)
                                                            — owner: Main Session Claude / Patrick
  [ ] CCR-0013 Accepted (TradeReview 字段扩 5 项)         — owner: Main Session Claude / Patrick
  [ ] CCR-0014 Accepted (PostTradeReview/Daily/Weekly Report contract 化 + LessonLabelTaxonomy v1)
                                                            — owner: Main Session Claude / Patrick

[B] Schema 层（Storage Alembic migration）
  [ ] storage Alembic add `daily_pnl_state` table         — owner: trading-flow EXEC R1 follow-up
  [ ] storage Alembic add `loss_streak_state` table       — owner: trading-flow EXEC R1 follow-up
  [ ] storage Alembic add `post_trade_reviews` table      — owner: trading-flow EXEC review v1 follow-up
  [ ] storage Alembic add `daily_reviews` table           — owner: 同上

[C] Engine 层（CCR Accepted 后 EXEC 即可启动）
  [ ] trading-flow EXEC R1 patch TradeReview 5 字段       — depend on CCR-0013 Accepted
  [ ] trading-flow EXEC E1 patch SetupQualityFlags 删 3 字段 + 8 SpecificFlags schema
                                                            — depend on CCR-0011 + CCR-0012 Accepted

[D] Acceptance / harness 层
  [x] Storage A4 acceptance (5+5 scenarios)               — INN-185 done
  [x] Risk v1 R3 acceptance (5 scenarios + paper-sim flatten_all)
                                                            — INN-178 done
  [x] Confluence v0.2 C2 acceptance (5 scenarios + 200-bar MNQ M5 fixture)
                                                            — INN-177 done
  [x] Notification N1 acceptance (5 scenarios + real-PG worker drive)
                                                            — INN-168 done (Feishu real-send blocker noted)
  [x] Bias harness 4-spec wire + seed fixtures             — INN-186 done
  [-] Bias 80% accuracy gate                               — INN-183 Cancelled per Patrick decision
  [ ] SD2 paper-live 24h dryrun (5 scenario, systemd-managed)
                                                            — INN-184 blocked, unblock 在 80%Gate Cancelled +
                                                              Phase 11+ open 后

[E] systemd / 部署层
  [x] systemd unit + install_systemd.sh + smoke test       — INN-180 done
  [ ] systemd Type=notify v0.1 升级（race window 5~10s 闭合） — Phase 11+ defer
  [ ] /etc/ict-trader/env 模板 ops 手动填 secret + 0640 权限 — install script 已生成模板，ops 实操

[F] LLM / Recorded-Live 层
  [x] DeepSeek v4-pro 切换                                — PR #135 done
  [x] RecordedLive RL2/RL3 import_tool + Source + 3 pacing mode
                                                            — INN-181 done
  [ ] live LLM cost budget gate + 月度 budget 上限 cron     — Phase 11+ LEAD batch
  [ ] real Feishu webhook URL 配置（取消 N1 acceptance 的 real-send blocker）
                                                            — ops 配置（Feishu admin 提供 webhook URL）

[G] 6 个 future entry detector
  [ ] SilverBullet detector v1 impl                       — depend on CCR-0011/0012 + wave-5+ EXEC
  [ ] ICT2022 detector v1 impl                            — 同上
  [ ] OSOK detector v1 impl (weekly mode + LTF Model 子委托)
                                                            — 同上 + scheduler weekly trigger 集成
  [ ] TurtleSoup detector v1 impl                         — 同上
  [ ] Venom detector v1 impl                              — 同上
  [ ] IFVG detector v1 impl                               — 同上

[H] Phase 11+ feedback loop
  [ ] BiasFeedbackProvider injection into daily_bias prompt
                                                            — review v1 已搭好 hook，下游 bias prompt patch 待 wave-5+
  [ ] BiasFeedbackProvider injection into weekly_bias prompt
                                                            — 同上
  [ ] LessonLabelTaxonomy v1 字段集合锁定                 — depend on CCR-0014 Accepted
```

`[x]` = 已 close；`[-]` = Cancelled（Patrick 决断）；`[ ]` = open / pending。

---

## 11. 验收 / Acceptance & harness 验证

### 11.1 issue DoD 自检

| DoD 项 | 状态 | 落点 |
| --- | --- | --- |
| `m2_final_integration_spec.md` 完整 | ✅ | 本文件，§0–§11 锁全 |
| 8 链路 ref | ✅ | §2.1–§2.8 |
| readiness matrix | ✅ | §5.1–§5.6 |
| open CCR 总结 | ✅ | §6.1–§6.3 |
| Phase 11+ checklist | ✅ | §10 [A]–[H] |
| 引用 PR # + commit hash 形成 audit trail | ✅ | §3.1–§3.5 |
| Activity Attribution | ✅ | header + §1.3.5 + §7.6 |
| anti-laziness pledge echo | ✅ | §0 |
| 不写 src/ | ✅ | spec-only PR |
| 不动已 merged spec（只引用 + 整合） | ✅ | 仅引用，无 source spec patch |
| 不起新 wave 5 EXEC issue | ✅ | §1.2.3 显式 out-of-range |
| 不起新 CCR | ✅ | §1.2.4 显式 out-of-range |
| 无 TODO/FIXME/pass/Ellipsis/NotImplementedError 占位 | ✅ | §11.2 harness 验证 |

### 11.2 PM-reproducible harness 验证

PM / reviewer 在 fresh checkout 切到本 PR branch 后执行以下命令应得期望数字 / 期望文本结果：

```bash
# 1. spec 文件存在
test -f docs/m2/m2_final_integration_spec.md && echo "EXIST" || echo "MISSING"
# expected: EXIST

# 2. 无 actual code-style placeholder。本 spec 是 doc-only，不允许 Python 占位 pattern 出现。
#    Self-reference（本节描述用文字提到 placeholder 的字样）必须先被 grep -v 滤掉；
#    其余任何匹配视为真实占位，必须修订。
grep -nE "(pass[[:space:]]*#[[:space:]]*placeholder|raise[[:space:]]+NotImplementedError|^[[:space:]]*#[[:space:]]*TODO:|^[[:space:]]*#[[:space:]]*FIXME:)" docs/m2/m2_final_integration_spec.md \
  | grep -v "harness-meta-self-reference"
# expected: (no output, exit 1) — 任何匹配视为真实占位，必须修订
# harness-meta-self-reference: 本行是描述自身，不视为占位

# 3. 8 步链路全部锁定（narrative / HTF / orderflow / PDA / entry / setup / trade / review）
grep -cE "^### 2\.[1-8] Step" docs/m2/m2_final_integration_spec.md
# expected: 8

# 4. CCR 6 项 open + 5 项 Accepted 引用
grep -cE "CCR-00(04|05|06|07|08|09|10|11|12|13|14)" docs/m2/m2_final_integration_spec.md
# expected: ≥ 22 (each CCR id mentioned ≥ 2 次：表头 + body)

# 5. wave audit trail 4 batch 全锁
grep -cE "^### 3\.[1-4] Wave" docs/m2/m2_final_integration_spec.md
# expected: 4

# 6. PR # + commit hash 三件套（audit trail 至少 30 条）
grep -cE "\| #[0-9]+\s*\|\s*\`[0-9a-f]{7}\`" docs/m2/m2_final_integration_spec.md
# expected: ≥ 30

# 7. Phase 11+ readiness checklist [A]-[H] 8 个 section
grep -cE "^\[[A-H]\] " docs/m2/m2_final_integration_spec.md
# expected: 8

# 8. anti-laziness pledge 三句原文存在
grep -cE "我不会偷懒" docs/m2/m2_final_integration_spec.md
# expected: ≥ 1
grep -cE "我提交的代码必须能通过 PM 复跑" docs/m2/m2_final_integration_spec.md
# expected: ≥ 1

# 9. Activity Attribution 三项
grep -cE "Activity Actor: \`ict-architecture-lead\`" docs/m2/m2_final_integration_spec.md
# expected: ≥ 1
grep -cE "Approved By: User" docs/m2/m2_final_integration_spec.md
# expected: ≥ 1
grep -cE "Dispatched by: Main Session Claude" docs/m2/m2_final_integration_spec.md
# expected: ≥ 1

# 10. wave audit trail entry count（INN-12x..18x M2 merged into main，含 squash merge + 个别历史 squash 前 commit）
git log --oneline | grep -cE "M2 INN-(12[0-6]|129|13[0-9]|14[0-9]|15[0-9]|16[0-9]|17[0-9]|18[0-6])"
# expected: ≥ 30 (under origin/main@932e2d6 baseline；当前实测 48，含部分 issue 多 commit；
#           数字会随后续 PR merge 增加，下限不破即可)
```

reviewer 跑完上述 10 步全 pass = 本 spec 通过 harness 验证；任一 step fail = LEAD 的 self-report DoD 必须重做（per §7.5 harness 范式 final lock）。

### 11.3 Cross-link 检查

本 spec 引用以下 source spec / 文件，reviewer 可逐项确认引用路径有效：

```bash
for f in \
  docs/m2/bias_layer_contract.md \
  docs/m2/confluence_layer_contract.md \
  docs/m2/risk_layer_contract.md \
  docs/m2/review_engine_spec.md \
  docs/m2/broker_adapter_scope_v1.md \
  docs/m2/recorded_live_data_contract.md \
  docs/m2/systemd_and_paper_live_acceptance_contract.md \
  docs/m2/scheduler_layer_contract.md \
  docs/m2/storage_layer_contract.md \
  docs/m2/notification_layer_contract.md \
  docs/m2/cli_layer_contract.md \
  docs/m2/llm_provider_contract.md \
  docs/m2/pda_vectorization_contract.md \
  docs/m2/entry_model_protocol_v1.md \
  docs/m2/bias_backtest_harness_contract.md \
  docs/m2/production_tech_stack.md \
  docs/m2/architecture_questions_2026_05_05.md \
  docs/m1/contracts.md \
  docs/m1/contract_change_requests.md \
  docs/m1/architecture_lead_memory.md \
  docs/m1/agent_collaboration_model.md \
  docs/bounded_contexts.md \
  docs/domain_dictionary.md \
  instructions/SOUL.md \
  instructions/Project_Memory_and_Strategy.md \
  knowledge/conflicts.md \
  knowledge/GLOSSARY.md \
; do
  test -f "$f" && echo "[OK] $f" || echo "[MISSING] $f"
done
```

每行应输出 `[OK]`；任一 `[MISSING]` = 引用路径过期，本 spec 必须修订。

---

## 12. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (M2 paper-live readiness 收尾 2026-05-07 + idle agent 利用)
- Dispatched by: Main Session Claude
- Issue: `INN-187` `[M2][Design]_ArchLead_M2Integration_FinalSpecReadiness`
- Branch: `agent/ict-architecture-lead/973edda0`
- Baseline: `932e2d6 M2 INN-181 [Implement] RecordedLive RL2/RL3 — import_tool CLI + RecordedLiveCandleSource + pacing engine (trading-flow) (#137)`
- Current task time: 2026-05-07 20:21:13 CST / `2026-05-07T20:21:13+08:00`
