# M2 Review Engine v1 Spec — DailyReview + PostTradeReview + TradeJournalRepo + Phase 11+ feedback loop

- Activity Actor: `ict-architecture-lead`
- Approved By: User (wave-3 派单 2026-05-07 + Patrick anti-laziness 守则 lock 2026-05-07 + 自主运行授权)
- Dispatched by: Main Session Claude (备用账号)
- Issue: `INN-176` `[M2][Design]_ArchLead_ReviewEngine_SpecV1`
- Current task time: 2026-05-07 07:54:58 CST / `2026-05-07T07:54:58+08:00`
- Source / 强制阅读输入：
  - `knowledge/sops/review/daily_review.yaml`（DAILY_REVIEW_SOP v1.0；业务规则源；本 spec 只读消费、不重述、不简化、不改业务步骤数）
  - `knowledge/sops/review/post_trade_review.yaml`（POST_TRADE_REVIEW_SOP v1.0；同上）
  - `src/ict_trader/trade_manager/models.py`（`PositionLifecycle` / `PositionState` / `TradeReview` v0；本 spec 把 `TradeReview` 升级到 v1 走 §10 CCR-0013）
  - `src/ict_trader/trade_manager/lifecycle.py`（`build_trade_review_skeleton` / position state machine；本 spec 锁 `ReviewEngine` 与 `lifecycle` 协作边界）
  - `docs/m1/contracts.md` §5.0 / §5.1 `MarketNarrative` / §5.2 `TradingPlan` / §6.1 `SetupDecision` / §6.2 `TradeCandidate` / §6.3 `RiskDecision` / §6.4 `OrderIntent` / §6.5 `ExecutionReport` / §7.1 / §7.1.1 / §7.2 `TradeReview`（review 链路上下游 entity 全部由该 contract 锁，本 spec 只在 §7.2 `TradeReview` 加 5 字段走 CCR-0013，其它一字不动）
  - `docs/m1/contract_change_requests.md` §10–§14（`CCR-0006`…`CCR-0010` 已 Accepted 模式）；§15–§16（`CCR-0011` / `CCR-0012` Proposed 模式）；本 spec §10 起 `CCR-0013` (TradeReview 字段扩) + §11 `CCR-0014` (DailyReviewReport / PostTradeReviewReport contract 入册)
  - `docs/bounded_contexts.md` §12 Review Context（responsibility / 拥有的模型 / 输入 / 输出）；本 spec 是 §12 的物理化
  - `docs/m2/bias_layer_contract.md` v0.1（4 bias engine + Narrative aggregator 形态；本 spec §9 Phase 11+ feedback loop 通过 `BiasFeedbackProvider` 注入 LessonLabel summary 到 daily / weekly bias prompt，不修改 bias engine ABC / aggregator 公式）
  - `docs/m2/llm_provider_contract.md` v0.1（`LLMClient.complete(...)` 入口、`model_tier` 约束、Redis response cache 行为、retry / fallback 语义；本 spec 复用 `model_tier=post_trade_review` / `model_tier=weekly_review` 现有路由 + 新增 `model_tier=daily_review`）
  - `docs/m2/scheduler_layer_contract.md` v0 §2.2（`daily_review` cron `0 16 * * *` / `weekly_review` cron `0 17 * * 5` 已锁 + `PendingHandler` 占位）/ §3.5 `JobHandler` Protocol；本 spec §12 落 `daily_review` / `weekly_review` / `post_trade_review` 三 handler 形态
  - `docs/m2/storage_layer_contract.md` v0 §2.2（`audit_log` JSONB context / `trade_history` / `position_lifecycle` / `llm_call_log` 已锁）；本 spec §6 新增 2 张 PG 表 `post_trade_reviews` / `daily_reviews` 走 storage CCR draft（§11.2 cross-spec drift flag — 由 storage spec owner 在 follow-up PR 锁 schema migration）
  - `docs/m2/notification_layer_contract.md` v0 §3.3（`event_kind` 命名约束 + `daily_pnl_summary` 已锁）；本 spec §13 新增 3 个 event_kind: `daily_review_completed` / `daily_review_failed` / `post_trade_review_failed`（cross-spec drift flag — notification spec owner 自决是否在 yaml `urgency_routing` 加默认 entry，本 spec 不私改）
  - `docs/m2/cli_layer_contract.md` v0（`ict-trader review` subcommand 暂未存在；本 spec §11.4 cross-spec drift flag 提请 CLI spec 在 v0.1 加 `ict-trader review post-trade <trade_id>` / `ict-trader review daily <date>` / `ict-trader review backfill <date_range>`）
  - `docs/m2/risk_layer_contract.md` v1 §4 Daily Loss Governor / §5 Consecutive Loss Cooldown（`daily_pnl_state` / `loss_streak_state` PG 表是 review 输入之一 — `DailyReviewReport.daily_pnl` 与 `daily_pnl_state.realized_pnl` 必须 reconcile，否则 review 抛 reconciliation warning）
  - `instructions/SOUL.md` §⓪ "atom_minimalism" / "stillness is king"（review 是 quality 信号 + 反思层，不参与下一笔 trade 的 emit gate；Phase 11+ 反馈是 bias prompt 增强，不是 setup 自动屏蔽）
  - `instructions/Project_Memory_and_Strategy.md` Phase 11+ feedback loop（journal label → bias engine prompt 增强）路线图条目（本 spec 是该 loop 的 spec 化锚点）
  - `knowledge/conflicts.md` 未对 review 层产生冲突锁条目，本 spec 不引用
- Investigation baseline: `1e4086b M2 INN-167 [B5][QA] Bias backtest harness — tests/harness/bias/ replay runner + 80% gate + fixture skeleton (#113)`
- Status: Draft v1 for `INN-176`. spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW，wave-4 trading-flow impl：R1 / R2 / R3 / R4 4 个 sub-issue，详 §12）。

Revision history:

- v1 (2026-05-07 07:55 CST)：初版 spec。锁定 `ReviewEngine` 公共 API（`run_post_trade_review(trade_id) -> PostTradeReviewReport` / `run_daily_review(date) -> DailyReviewReport` / `run_weekly_review(week_anchor) -> WeeklyReviewReport`，weekly defer 业务规则但 API shape 同时落地避免 v1.1 再改 Protocol），物理化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` Pydantic v2 schema，锁 `TradeJournalRepo` + 2 张 PG 表（`post_trade_reviews` / `daily_reviews`）schema 与索引，锁 `BiasFeedbackProvider` + `LessonLabelSummary` Phase 11+ feedback loop 形态（窗口 / 字段 / 注入点 / 失败兜底），起草 `CCR-0013`（`TradeReview` 字段扩 5 项：`outcome` / `lesson_labels` / `setup_quality_score` / `bias_alignment_ex_post` / `harness_label`）与 `CCR-0014`（contract 化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` + 引入 `LessonLabelTaxonomy v1`）。Activity Actor: `ict-architecture-lead`；Approved By: User (wave-3 派单 + anti-laziness 守则 + 自主运行授权 2026-05-07)；Dispatched by: Main Session Claude (备用账号)。

---

## 0. Patrick anti-laziness pledge (echo verbatim per CLAUDE.md 2026-05-07 lock)

> 我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
> 每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
> 我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。

本 spec 是 spec-only PR，**不写 src/ impl**；上述 pledge 适用本 spec 范围内的 spec / contract / CCR 起草工作 — 即不允许 spec 文本里出现 "TBD" / "Out of scope (decide later)" 占位假装锁定，每条 invariant / 字段 / state transition / acceptance 必须有明确归属、明确语义、明确归因到 source ref。本 spec 涉及 weekly review API shape 的"业务规则 defer"是显式 trade-off（§1.2.1 / §3.3）而**不是**懒得写 — Protocol shape 同时落地避免 v1.1 二次破坏性接口变更，业务规则在 weekly engine 接 ready 后单独 INN-EXEC 实施。EXEC 落地 PR 由 trading-flow 在 wave-4 INN-EXEC 严格按本 spec 实施，pledge 同步 echo。

---

## 1. 范围与不变量

本文是 Review Engine v1 的跨 context contract — 把 review 从 v0 "`build_trade_review_skeleton(...)` 产 `TradeReview` 骨架占位、字段半空、无 LLM、无持久化、无 daily 聚合" 升级到 v1 "`ReviewEngine` 8 method 全实现 + LLM hybrid 反思 + `TradeJournalRepo` 双表持久化 + Phase 11+ feedback loop 给 bias prompt 注入 lesson 摘要"。spec 不替代 `docs/m1/contracts.md`（domain contract owner 不在本 spec — `TradeReview` 字段扩 5 项走 §10 `CCR-0013`，新增 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` 走 §11 `CCR-0014`，不私改 `contracts.md`），不替代 `knowledge/sops/review/{daily_review,post_trade_review}.yaml`（业务规则是 Patrick 产品决策，本 spec 只 spec engine wiring 不 spec 业务），不替代 `docs/m2/llm_provider_contract.md`（LLM transport / cache / fallback 由其锁，本 spec 只声明 caller intent + 调用 shape），不替代 `docs/m2/scheduler_layer_contract.md`（cron 表 + `JobHandler` Protocol 由其锁，本 spec 只声明 handler 业务形态）。

Review 是 **closure + reflection + feedback** 复合 layer — 它消费 closed trade 全 chain（`TradingPlan` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` / `MarketNarrative`）+ daily 聚合数据，输出 `PostTradeReviewReport` / `DailyReviewReport` 实体（含执行品质 / bias accuracy / lesson labels / next-day focus / harness label），持久化到 `TradeJournalRepo` 双表，并通过 `BiasFeedbackProvider` 把过去 N 天 lesson 摘要注入到下游 daily / weekly bias prompt。它不创造新 atom，不替 setup_engine 改判定，不替 bias_engine 改方向，不参与下一笔 trade 的 emit gate（atom_minimalism / "stillness is king"）。任何修改 `ReviewEngine` 公共 API / `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` schema / `TradeJournalRepo` 表 schema / `BiasFeedbackProvider` 注入合约的变更必须先走 CCR；调整 review prompt 文本 / lesson_label taxonomy 内值 / 业务步数（SOP yaml 改）属于 Patrick 产品域，不在本 spec 治理范围。

### 1.1 In-range（v1）

1. **`ReviewEngine` 8 method 锁定**（`src/ict_trader/review_engine/engine.py`，新建）：
   - `run_post_trade_review(trade_id, *, correlation_id=None) -> PostTradeReviewReport`（异步 IO，触发：position closed / sl_hit / tp_hit / eod_force_close / cancelled / invalidated 后，由 `trade_manager` 或 paper-run runner 调）
   - `run_daily_review(date, *, correlation_id=None) -> DailyReviewReport`（异步 IO，触发：scheduler `daily_review` cron `0 16 * * *` ET）
   - `run_weekly_review(week_anchor, *, correlation_id=None) -> WeeklyReviewReport`（异步 IO，触发：scheduler `weekly_review` cron `0 17 * * 5` ET；v1 API shape 锁，业务规则 defer 到 `INN-trade-review-weekly` follow-up）
   - `backfill_post_trade_review(trade_id_range, *, force=False) -> list[PostTradeReviewReport]`（运维接口；historical position 补 review，跳过已存在除非 `force=True`）
   - `backfill_daily_review(date_range, *, force=False) -> list[DailyReviewReport]`（同上）
   - `_compute_post_trade_metrics(closure_chain) -> PostTradeMetrics`（私有；step 1-3 code-deterministic 计算）
   - `_compute_daily_metrics(date, post_trade_reviews) -> DailyMetrics`（私有；step 1-4 + step 6 code-deterministic 计算）
   - `_render_review_prompt(metrics, sop_step) -> tuple[str, str]`（私有；prompt 模板渲染）

   8 method 全是 instance method（engine 是 stateful：构造时持有 `LLMClient` / `TradeJournalRepo` / `BiasFeedbackProvider` / repo dependencies / config）。Public 4 method 全 `async def`，私有 3 + render 1 method 是 sync pure compute。

2. **5 个 `Report` Pydantic v2 schema 全锁**（`src/ict_trader/review_engine/models.py`，新建）：`PostTradeMetrics` / `DailyMetrics` / `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport`。每个 `model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)`。字段集合 §4 / §5 锁，向后兼容增量字段加默认值。新增 `Report` schema 通过 §11 `CCR-0014` 入 `contracts.md` §7.3 / §7.4 / §7.5。

3. **`TradeReview` v1 字段扩 5 项**（走 §10 `CCR-0013` Proposed → Accepted 后由 wave-4 trading-flow EXEC R1 patch `src/ict_trader/trade_manager/models.py`）：
   - `outcome: TradeOutcome | None`（默认 None；`TradeOutcome = StrEnum("win", "loss", "breakeven", "invalidated", "cancelled")`）
   - `lesson_labels: list[str]`（默认 `default_factory=list`；taxonomy 由 `LessonLabelTaxonomy v1` 锁，详 §8.4）
   - `setup_quality_score: Decimal | None`（默认 None；`Decimal("0.0")` ≤ x ≤ `Decimal("1.0")`，`compute_setup_quality_score` 由 `_compute_post_trade_metrics` step 1 产）
   - `bias_alignment_ex_post: BiasAlignmentExPost | None`（默认 None；`BiasAlignmentExPost = StrEnum("aligned", "partially_aligned", "misaligned", "n_a")`）
   - `harness_label: str | None`（默认 None；自由文本，由 `_compute_post_trade_metrics` step 5 LLM 产；用作 backtest replay 回放分类标签 — `"unicorn_at_h4_bsl_clean_partial_fill"` / `"ote_62_into_session_high_full_stop"`）

4. **`TradeJournalRepo` 锁定**（`src/ict_trader/storage/trade_journal_repo.py`，新建；新增 2 张 PG 表 `post_trade_reviews` / `daily_reviews`，schema §6 锁，迁移由 storage spec owner 在 follow-up PR 落 Alembic migration — §11.2 cross-spec drift flag）：
   - `append_post_trade_review(report: PostTradeReviewReport) -> None`
   - `fetch_post_trade_review(trade_id: UUID) -> PostTradeReviewReport | None`（idempotency 查询）
   - `fetch_post_trade_reviews_by_date(date: date) -> list[PostTradeReviewReport]`（daily review 聚合输入）
   - `append_daily_review(report: DailyReviewReport) -> None`
   - `fetch_daily_review(date: date) -> DailyReviewReport | None`
   - `fetch_daily_reviews_in_range(start: date, end: date) -> list[DailyReviewReport]`（weekly review 聚合 + Phase 11+ feedback 取 lesson 窗口）
   - `fetch_recent_lesson_labels(window_days: int, *, anchor: date) -> LessonLabelSummary`（Phase 11+ feedback 唯一读接口；详 §9）

5. **LLM-driven review prompt 模板锁定**（`src/ict_trader/review_engine/prompts/{post_trade_review_v0.md, daily_review_v0.md, weekly_review_v0.md}`，新建）：每个模板按 SOP yaml `decision_steps[executor_hint=llm]` 步骤组织（post_trade SOP step 4 反思生成；daily SOP step 5 模式发现）。模板 §7 锁结构 + JSON 输出 schema 约束。weekly_review_v0.md 为 stub（API shape 锁，prompt 内容 follow-up 由 `INN-trade-review-weekly` 落）。

6. **Phase 11+ feedback loop 锁定**（`src/ict_trader/review_engine/bias_feedback.py`，新建）：`BiasFeedbackProvider` 暴露 `get_lesson_label_summary(target_engine: str, anchor: date, window_days: int) -> LessonLabelSummary`；`LessonLabelSummary` 是 immutable Pydantic v2 entity，含 top-N lesson_label 频次 + 代表性 narrative 摘要文本（详 §9.2 / §9.3）。bias engine 通过 `model_tier="daily_bias"` / `"weekly_bias"` 调 LLM 时，prompt 包含 `## 最近 N 日 lesson 摘要` 段（由 `BiasFeedbackProvider` 渲染注入）。注入是 best-effort：feedback fetch 失败 → bias engine 走 baseline prompt（无 feedback 段），不阻塞 bias 产 narrative。

7. **状态机 & 幂等性**：`run_post_trade_review(trade_id)` 多次调以同一 `trade_id` 产**幂等**结果（PG `post_trade_reviews.trade_id` UNIQUE constraint + INSERT ... ON CONFLICT DO NOTHING；caller 拿现存 row + audit_log 记 `outcome="duplicate_skip"`）；同 `date` 同 `daily_reviews` 同规则。`backfill_*(... force=True)` 显式 DELETE + INSERT 回写新版本（覆写历史，记 `audit_log` `outcome="overwrite"` + `failure_reason=force_backfill`）。

8. **Failure semantics**：
   - LLM step 失败（`LLMClientError` chain exhausted）→ engine 不抛，`PostTradeReviewReport.lessons = []` + `warnings.append("llm_chain_exhausted")` + `lesson_labels = []` + `harness_label = None`，**code-computed metrics 字段全部正常返回**（执行品质 / bias accuracy / outcome 不依赖 LLM）。这是 fail-soft：review 仍 persist，只是缺反思段；下一日 daily review 仍可聚合。
   - chain 输入缺失（`PositionState` 找不到 / `TradingPlan` 找不到 / `MarketNarrative` 找不到）→ `run_post_trade_review` 抛 `ReviewInputMissingError`（spec-level），不 persist；scheduler / caller 兜底走 §13 notification `post_trade_review_failed`。
   - reconciliation drift（`DailyReviewReport.daily_pnl` ≠ `daily_pnl_state.realized_pnl`）→ engine 不抛，`warnings.append(f"pnl_drift:{actual}_vs_{expected}")` + `audit_log` outcome=`info` + `failure_reason="pnl_drift"`，仍 persist；运维通过 `audit_log` 检索定位。
   - `BiasFeedbackProvider` fetch 失败 → 见 §9.4 fail-open 路径，不阻塞 bias engine。

9. **Versioning**：`ReviewEngine.engine_version: str = "v1"`（写入每条 `PostTradeReviewReport.engine_version` / `DailyReviewReport.engine_version`）；prompt 改（文本 / step 调整 / JSON schema 演化）→ bump v1 → v1.1；`LessonLabelTaxonomy` 改 → 单独 `taxonomy_version` bump（详 §8.4）。

10. **Test 矩阵**：
    - unit：`_compute_post_trade_metrics` / `_compute_daily_metrics` 边界（perfect win / SL / partial fill / cancelled / invalidated / pnl_drift / missing chain / bias mismatch）；`TradeJournalRepo` fakeredis-style fakepg test（`pytest-postgresql` ephemeral PG）；`BiasFeedbackProvider` summary aggregation；fail-soft / fail-open 路径
    - property-based（hypothesis）：`PostTradeMetrics` 公式单调性（filled_quantity 增加 → realized_pnl 单调，actual_rr 公式 sign-correct）
    - integration：scheduler `daily_review` job 调 `ReviewEngine.run_daily_review` → 写 PG → `audit_log` 出现 `stage="review"` + `subject_kind="daily_review"` 一行；scheduler 重启后再次跑 same date 走 idempotency path（`outcome="duplicate_skip"`）
    - acceptance：recorded LLM payload 端到端 — given fixture trade closed @ TP1+SL → `PostTradeReviewReport.outcome="win"` / `actual_rr=1.0` / `lesson_labels=["partial_tp_management_clean"]`（fixture 锁 deterministic）
    - 详 §14

11. **Observability**：4 个 Counter + 2 个 Histogram + 1 个 Gauge + 5 类 structlog event + 4 类 audit_log event_kind（§13）。

12. **Config**：`config/system.yaml review` 块新增（§15）：`post_trade.model_tier` / `post_trade.timeout_seconds` / `daily.model_tier` / `daily.timeout_seconds` / `weekly.model_tier` / `weekly.timeout_seconds` / `feedback.window_days` / `feedback.top_n_labels` / `feedback.fail_open: bool` / `prompts.post_trade_path` / `prompts.daily_path` / `prompts.weekly_path`。

13. **Trigger 一致性**：`run_post_trade_review` 由 `trade_manager` 在 `mark_position_closed` / `mark_position_cancelled` / `mark_position_invalidated` lifecycle event 持久化后**异步**调用（`engine_event_callback(EngineEvent(kind="position_closed", ...))` → review job subscriber 调 engine）。**不**在 `lifecycle.py` 同步内嵌（review 是 IO-heavy，不允许阻塞 paper-run loop）。

### 1.2 Out-of-range（v1 不做，需要后续 CCR / issue 推进）

1. **`run_weekly_review` 业务规则实施**：v1 API shape 锁（method 签名 + `WeeklyReviewReport` schema 字段集），但 LLM prompt 文本 + step 1-N decision 公式留 stub（`weekly_review_v0.md` 是 placeholder header）；业务规则由 `INN-trade-review-weekly` follow-up 落。理由：weekly review SOP yaml v0 不在 `knowledge/sops/review/` （仅 `daily_review.yaml` + `post_trade_review.yaml`），先有 SOP yaml 再 spec engine 是必要顺序；本 spec 同时锁 API shape 是为避免 v1.1 二次接口变更（caller — scheduler / cli — 已经按 `run_weekly_review` 签名 wire）。

2. **Phase 11+ 自动 prompt 调权 / 动态 KPI**：v1 `BiasFeedbackProvider` 仅注入 lesson_label 摘要文本，不调整 bias engine prompt 权重 / 不动态启停 entry model / 不修改 SOP yaml。理由：自动调权属于 strategy-level governance，需要先 paper-live 跑稳 + 数据足量再决策；v1 是"被动反馈"层，主动调权留 v2.0+。

3. **Multi-instrument review**：v1 仅 NQ；review key 暂为 `post_trade_reviews.trade_id` / `daily_reviews.date`（单 instrument scope）。多 instrument 走 `daily_reviews.{date, symbol}` 复合主键属于 multi-instrument 扩展（M2 charter Candidate-D），不在本 spec 范围。

4. **Setup-level review (`SetupReview`) / Execution-level review (`ExecutionReview`)**：`docs/bounded_contexts.md` §12 列了 `SetupReview` / `ExecutionReview` / `PlanAdherence` / `Lesson` 4 个未来 entity，本 spec v1 **不**实现 — 它们是按 setup decision / execution report 维度的 review entity，与 `TradeReview` 的 trade 维度重叠 ≥ 80%；冗余 entity 增加维护成本。v1 把 setup quality / execution deviation / plan adherence 全部 fold 进 `PostTradeReviewReport.setup_quality_score` / `execution_deviation` / `plan_adherence_score` 字段（§4.2 锁 shape）；如未来确实需要 per-setup 跨 trade 聚合（如 "OTE 在 NY AM 的胜率"），由 analytics tool 跑 SQL 聚合 `post_trade_reviews` 表，不需要新 entity。`SetupReview` / `ExecutionReview` / `PlanAdherence` / `Lesson` 4 个 string-only mention 留 contract follow-up CCR（如真有需求再起）。

5. **复盘截图 (`ChartImage` / `screenshot_service`)**：`post_trade_review.yaml` `inputs.chart_snapshot: ChartImage` 字段在 v0 SOP 里定义 source 是 `screenshot_service`；本 spec **defer** chart_snapshot 接入到 v1.1 — 理由：screenshot service 是外部 module（headless-chrome / playwright），引入 dep 重；v1 review 的"反思"段在文字 prompt 内即可生成有价值的 lesson_labels，不强依赖图片。`PostTradeReviewReport.screenshot_path: str | None = None`（schema 留字段，v1 always None）；接入由 `INN-trade-review-screenshot` follow-up 落。

6. **Performance / 趋势分析**：v1 不做"OTE 模型 30 天滑窗胜率" / "killzone 分布" / "MFE/MAE 散点"等高级分析。这些是 BI / dashboard 层（`docs/m1/user_interface/bloomberg_console.md`），不是 review engine 层。analytics 层走单独 spec。

7. **Setup re-detect / counterfactual review**：v1 不提供 "用新 confluence 公式把历史 trade 重打分" / "假设当时执行更好的 SL，PnL 会如何" 工具。这些是 backtest harness L5 / counterfactual replay 工具的责任，不在 review engine 层。

8. **Review-driven SOP 自动修订**：v1 不提供 "lesson_labels 累计 > N 触发 SOP yaml mutation 提醒"。SOP 改是 Patrick 产品决策，自动化触发会越权。运维可以在 monthly review 跑 SQL 聚合手动看，触发改 SOP 是人工流程。

9. **Multi-LLM ensemble for review**：v1 `ReviewEngine` 单 LLM call 拿 reflection（per `llm_provider_contract.md` §5 fallback chain，但 single chain 一次响应）；不做 "Anthropic + DeepSeek + Gemini 各一次再 ensemble" 这种昂贵路径。如未来要 ensemble → 单独 model_tier `review_ensemble` + CCR + cost 评估。

10. **Streaming review output**：v1 LLM call 同步完整 JSON 响应（不 streaming）；review 没有 user-facing 即时输出需求。

11. **Review notification 完整 PnL 报表**：v1 `daily_review_completed` event 仅 enqueue 飞书通知 metadata（`{date, trade_count, daily_pnl, top_lesson_label}`），不在 message body 里塞 full report；full report 留在 PG `daily_reviews` 表，运维通过 cli `ict-trader review daily <date>` 拉取（cross-spec drift flag — §11.4）。

12. **历史 lesson_labels migration**：v1 不提供 "把过去 N 个 `TradeReview.lessons` 自然语言转 `lesson_labels`"工具；`CCR-0013` Accepted 后 `lesson_labels` 默认 `[]`，新 trade 自动有标签，老 trade 留空。如未来要 migration → 单独 INN-EXEC + LLM batch 跑。

13. **PG vector embedding for narrative similarity**：`storage_layer_contract.md` §2.3 已 defer `trade_narrative_embeddings` pgvector table；v1 review 不做 embedding。Cross-trade similarity / RAG 留 v2.0+。

14. **`TradeReview` 与 `PostTradeReviewReport` 双 entity 长期共存**：v1 设计 `TradeReview`（M1 contract）继续作为 "post-fill 链路 audit skeleton"（由 `build_trade_review_skeleton` 在 `position_closed` 同步产，不调 LLM，字段稀疏），`PostTradeReviewReport` 作为 "review engine 异步产 LLM-enriched 完整 report"（含 outcome / lesson_labels / harness_label 等 v1 新字段）。两者通过 `PostTradeReviewReport.trade_review_id: UUID` ↔ `TradeReview.id` 1:1 关联。这是有意识双 entity（不是"忘记合并"）：skeleton 同步 fail-closed cheap，full report 异步 LLM 失败容忍；强行合并会让 paper-run loop 阻塞在 LLM。v2.0+ 如证明双 entity 冗余可走 CCR 收敛。

15. **CSV / JSON export**：v1 不提供 `ict-trader review export` 离线导出；运维直接走 `psql -c "SELECT * FROM daily_reviews"` 即可。

16. **LLM JSON parse 严格 schema enforcement (genson / json-schema-validator)**：v1 用 Pydantic `model_validate_json` 兜底（per `daily.py:_parse_response` 模式）；不引入额外 JSON schema validator dep。LLM 如返回额外字段被 `extra="forbid"` reject → 走 fail-soft warnings 路径（§1.1.8）。

### 1.3 不变量

1. **Review 是 reflection + closure layer，不是 deciding layer**：`ReviewEngine` 输出 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` 实体；它**不**写 `SetupDecision.status`、**不**写 `TradeCandidate.confluence_score`、**不**写 `RiskDecision.status`、**不**写 `MarketNarrative.directional_bias`、**不**触发 `EngineEvent(kind="setup_armed" / "trade_executed" / ...)`。Phase 11+ feedback 是**只读消费**接口（`BiasFeedbackProvider.get_lesson_label_summary`），bias engine 自己决定怎么用 / 是否读 — review 不直接 push。

2. **不变 SOP yaml 业务规则**：`knowledge/sops/review/{daily_review,post_trade_review}.yaml` decision_steps 由 Patrick 锁；本 spec / engine / prompt 都不"简化 / 重述 / 改业务步骤数"；prompt 是 SOP `decision_steps[executor_hint=llm]` 的 LLM 导向化包装，不是 SOP rewrite。任一 EXEC PR 修改 SOP 业务规则触发 INVALID — 由 spec / contract 守门员（Main Session Claude）拒绝。

3. **atom_minimalism**：通用 `TradeReview.lesson_labels` 字段携带 trade 跨 model 通用的 lesson taxonomy（如 `"missed_killzone"` / `"ote_below_62"` / `"clean_partial_tp_mgmt"`）；不允许塞 model-specific noise（如 `"unicorn_fvg_overlap_8t_at_ote_79"` — 这种长字符串不是 lesson label，是 harness_label）。`harness_label` 是自由文本字段专门承载 model-specific replay 分类。

4. **None / empty / "n_a" 三态语义统一**（per Decision #21 + `feedback_quality_flag_none_convention`）：
   - `outcome: TradeOutcome | None` — `None` = review 失败 (LLM chain exhausted 或 chain 输入缺失但 review 仍 persist，rare)；`"win"` / `"loss"` / `"breakeven"` / `"invalidated"` / `"cancelled"` 是显式 5 态。
   - `bias_alignment_ex_post: BiasAlignmentExPost | None` — `None` = review 失败 / 字段未计算；`"n_a"` = trade 是 cancelled / invalidated 没真实方向可对齐 — 显式 5 态分清。
   - `lesson_labels: list[str]` — 空 list `[]` = LLM 说"无显著 lesson"；不允许混 None。
   - `setup_quality_score: Decimal | None` — `None` = setup chain missing 或 score 公式不可计算；不允许 0.0 替代 None。
   Consumer 比较必须 `is None` / `is "n_a"` 显式判断。

5. **Frozen Report 一旦写入不变**：`PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` 在 engine 产出时写入即 frozen（`model_config = ConfigDict(frozen=True)`）；后续修改只能通过 `backfill_*(force=True)` 显式覆写（产新 row + DELETE + INSERT，audit_log outcome=`overwrite`）。**不**支持 in-place mutate / `model_copy(update=...)` 写回 PG。

6. **Engine sync I/O boundary 锁**：`ReviewEngine` 4 个 public method 全 `async def`，内部按以下顺序：
   1. **fetch chain**（`fetch_position_state` / `fetch_trade_history` / `fetch_audit_log` 等 PG repo 调用 — async）
   2. **compute metrics**（pure code，sync）
   3. **render prompt**（pure code，sync）
   4. **call LLM**（`await llm_client.complete(...)` — async）
   5. **parse + assemble report**（pure code，sync）
   6. **persist + audit_log + emit event**（PG repo write + `engine_event_callback` — async）
   每步失败按 §1.1.8 各自语义处理。**禁止**步骤间 I/O 交错（如"边查 PG 边算 metrics"）— 复杂度爆炸 + replay 不 deterministic。

7. **Replay determinism**：给定同一 fixture（同一 trade chain + 同一 LLM recorded payload）→ engine 必须产 bit-for-bit 等同的 `PostTradeReviewReport` JSON（除 `id: UUID` / `reviewed_at: datetime` 两字段 caller 可注入 deterministic 值替换）。LLM call 通过 `recorded_response.RecordedResponseLLMClient`（per 现有 `daily.py` 测试模式）替换。

8. **No engine private structure leak**：`ReviewEngine` 只读 contract-level entity（`PositionState` / `TradingPlan` / `MarketNarrative` / `ExecutionReport` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent`，全部 from `docs/m1/contracts.md` 锁定的 Pydantic v2 model）；**不**读 `bias_engine` / `setup_engine` / `entry_engine` / `confluence_engine` / `risk_engine` 私有 dataclass / cache / 内部 state。

9. **No LLM 内嵌业务判断 in `ReviewEngine` 之外**：`ReviewEngine` 是 review-stage 唯一允许调 LLM 的模块；`bias_engine` / `entry_engine` / `setup_engine` / `risk_engine` / `confluence_engine` 不读 review LLM 输出做业务判断（仅 bias engine 读 `BiasFeedbackProvider.get_lesson_label_summary` 摘要文本注 prompt — §9 唯一例外，且是 "best-effort 注入" 不是 "fail-closed 必读"）。

10. **No write-back to upstream entity**：engine 不写任何回 `TradingPlan` / `MarketNarrative` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState`；输出只有 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport`（含可选 `TradeReview` v1 字段更新 — patch 既存 `TradeReview` row 而非新建，per §10 CCR-0013 锁的 `model_copy(update={...})` semantics）。

11. **No backwards-incompatible signature changes without CCR**：8 method 签名 v1 锁定；新增 keyword-only optional 参数（如 `correlation_id: str | None = None` / `dry_run: bool = False`）不需 CCR；新增 / 删除 positional 参数 / 新增 required keyword 参数 → CCR。`PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` 字段新增 default optional → 不需 CCR；新增 required → CCR；删除字段 → CCR。

12. **`TradeReview.id` ↔ `PostTradeReviewReport.trade_review_id` 1:1 强一致性**：每个 `PostTradeReviewReport` 必填 `trade_review_id` 指向**已存在**的 `TradeReview.id`（`build_trade_review_skeleton` 在 `position_closed` 同步产，已 persist）；`run_post_trade_review` 第一步必须 `fetch_trade_review_by_position(position_state_id) -> TradeReview` — 缺则抛 `ReviewInputMissingError`。spec model_validator enforce `trade_review_id is not None`。

13. **Audit trail 必填**：每次 `run_*` 调用必须写至少 1 条 `audit_log` row（`stage="review"`，`subject_kind ∈ {"post_trade_review", "daily_review", "weekly_review"}`，`outcome ∈ {"pass", "fail", "skip", "info"}`）。fail-soft path（LLM chain exhausted）写 `outcome="info"` + `failure_reason="llm_chain_exhausted"`，不写 `outcome="fail"`（fail 留给 chain 输入缺失等真错误）。

14. **No I/O in `_compute_*` / `_render_*` private methods**：`_compute_post_trade_metrics` / `_compute_daily_metrics` / `_render_review_prompt` 全 sync + 无 I/O — 不调 LLM / DB / 网络 / 文件 / Redis；I/O 全部由 public method 编排。

15. **Engine 持有的 `TradeJournalRepo` / `LLMClient` / `BiasFeedbackProvider` 通过构造注入，不全局单例**：`ReviewEngine.__init__(*, llm_client, journal_repo, bias_feedback_provider, prompts_path, config)`；test 路径 mock 这 3 个 dep。production 路径由 `SchedulerDeps` / `paper-run` daemon factory 装配。

---

## 2. ReviewEngine Public API — 8 method 签名锁

### 2.1 `run_post_trade_review`

```python
async def run_post_trade_review(
    self,
    trade_id: UUID,
    *,
    correlation_id: UUID | None = None,
    dry_run: bool = False,
) -> PostTradeReviewReport: ...
```

参数：
- `trade_id: UUID` — 实质是 `PositionState.id`（v1 复用，因为 `TradeReview.position_state_id` 1:1）。caller 应已确认 `PositionState.status ∈ {closed, cancelled, invalidated}`；engine 内部再次校验，否则抛 `ReviewInputStateError`。
- `correlation_id: UUID | None` — 跨 stage 关联（与 `audit_log.correlation_id` 共用）；为 None 时 engine 自行生成。
- `dry_run: bool = False` — `True` 时跑全 pipeline 但**不** persist + 不 emit event；用于 cli debug。

返回：`PostTradeReviewReport`（schema §4.3）。

异常：
- `ReviewInputMissingError`：chain 任一 entity（`PositionState` / `TradeReview` / `TradingPlan` / `MarketNarrative` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / 至少一条 entry/exit `ExecutionReport`）找不到。
- `ReviewInputStateError`：`PositionState.status ∉ {closed, cancelled, invalidated}`。
- `ReviewPersistError`：PG 写失败（包装 SQLAlchemy 异常）。
- 不抛 `LLMClientError`（fail-soft 吞 → warnings）。

### 2.2 `run_daily_review`

```python
async def run_daily_review(
    self,
    date: date,
    *,
    correlation_id: UUID | None = None,
    dry_run: bool = False,
) -> DailyReviewReport: ...
```

参数：
- `date: date` — ET 交易日（不是 UTC 日；与 `daily_review.yaml trigger.timezone: America/New_York` 对齐）。caller（scheduler `daily_review` job @ 16:00 ET）传当日。
- 其余同 §2.1。

返回：`DailyReviewReport`（schema §5.3）。

异常：
- `ReviewInputMissingError`：当日 `daily_bias_snapshot` 找不到（必填）；当日 0 trade 时**不**抛（产 no_trade DailyReviewReport）。
- 其余同 §2.1。

### 2.3 `run_weekly_review`

```python
async def run_weekly_review(
    self,
    week_anchor: date,
    *,
    correlation_id: UUID | None = None,
    dry_run: bool = False,
) -> WeeklyReviewReport: ...
```

`week_anchor` 是 ET 周五交易日（与 `weekly_review` cron `0 17 * * 5` 对齐）；engine 内部按 ET 周一 → 周五窗口拉 daily_reviews。v1 实施 stub：第一版 `run_weekly_review` 返回 `WeeklyReviewReport(no_op=True, reason="weekly_review_v0_pending_INN-trade-review-weekly", ...)` + 跳过 LLM。schema 字段全锁（§5.4），业务规则在 follow-up 落。

### 2.4 `backfill_post_trade_review`

```python
async def backfill_post_trade_review(
    self,
    trade_id_range: Iterable[UUID],
    *,
    force: bool = False,
    correlation_id: UUID | None = None,
) -> list[PostTradeReviewReport]: ...
```

运维接口；`force=False` 时跳过 PG 已存在的（idempotency）；`force=True` 时 DELETE + 重写。批量调用每个 trade_id 顺序执行（不并行 — 防 LLM rate-limit），失败的 trade_id 进 result `warnings` 不抛错。

### 2.5 `backfill_daily_review`

```python
async def backfill_daily_review(
    self,
    date_range: tuple[date, date],
    *,
    force: bool = False,
    correlation_id: UUID | None = None,
) -> list[DailyReviewReport]: ...
```

同 §2.4，`date_range = (start_inclusive, end_inclusive)`。

### 2.6 `_compute_post_trade_metrics` (private, sync)

```python
def _compute_post_trade_metrics(
    self,
    chain: PostTradeReviewChain,
) -> PostTradeMetrics: ...
```

`PostTradeReviewChain` 是 sync `BaseModel` envelope（§3.1），承载 fetched chain。返回 `PostTradeMetrics`（§4.2）。pure compute，无 I/O。

### 2.7 `_compute_daily_metrics` (private, sync)

```python
def _compute_daily_metrics(
    self,
    date: date,
    daily_bias_snapshot: DailyBiasOutput,
    post_trade_reviews: list[PostTradeReviewReport],
    daily_pnl_state: DailyPnlState | None,
    actual_daily_range: Range | None,
    econ_events_today: list[NewsEvent],
) -> DailyMetrics: ...
```

返回 `DailyMetrics`（§5.2）。pure compute，无 I/O；`Range` / `NewsEvent` / `DailyPnlState` 类型 reuse 既有 contract entity（per `risk_layer_contract.md` §4 / data_pipeline / `MarketStateSnapshot`）。

### 2.8 `_render_review_prompt` (private, sync)

```python
def _render_review_prompt(
    self,
    metrics: PostTradeMetrics | DailyMetrics,
    *,
    sop_step: Literal["post_trade_step4", "daily_step5", "weekly_stub"],
) -> tuple[str, str]: ...
```

返回 `(system_block, user_block)` 二元组（per `LLMClient.complete` 入参）。pure compute；从 `prompts_path / "<sop>_v0.md"` 读取模板 + 渲染 metrics 进 user block。

---

## 3. PostTradeReviewChain & 输入聚合

### 3.1 `PostTradeReviewChain` envelope（engine 内部 entity，不出 contract 表面）

```python
class PostTradeReviewChain(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    position_state: PositionState
    trade_review_skeleton: TradeReview        # build_trade_review_skeleton 已产
    trading_plan: TradingPlan
    market_narrative: MarketNarrative
    setup_decision: SetupDecision
    trade_candidate: TradeCandidate
    risk_decision: RiskDecision
    order_intent: OrderIntent
    entry_execution_reports: list[ExecutionReport] = Field(min_length=1)  # 至少 1 条 entry phase 报告
    exit_execution_reports: list[ExecutionReport] = Field(default_factory=list)  # 0 条 = cancelled / invalidated 路径
    daily_bias_snapshot: DailyBiasOutput | None = None  # post_trade_review.yaml inputs.daily_bias_snapshot
    realized_pnl: Decimal | None = None  # 直接传或从 position_state 取
    actual_duration_bars: int | None = None  # post_trade_review.yaml inputs
    chart_snapshot: Path | None = None  # v1 always None per §1.2.5
```

### 3.2 Chain fetch 顺序 (engine 内部 step 0)

```python
async def _fetch_post_trade_chain(self, trade_id: UUID) -> PostTradeReviewChain:
    # 1. PositionState by id (= trade_id 别名)
    # 2. TradeReview skeleton by position_state_id
    # 3. OrderIntent by id (from TradeReview.order_intent_id)
    # 4. RiskDecision (from TradeReview.risk_decision_id)
    # 5. TradeCandidate (from TradeReview.candidate_id)
    # 6. SetupDecision (from TradeReview.setup_decision_id)
    # 7. TradingPlan (from TradeReview.plan_id)
    # 8. MarketNarrative (from TradingPlan.narrative_id)
    # 9. ExecutionReports (entry phase + exit phase) by order_intent_id
    # 10. DailyBiasOutput (from narrative.engine_versions["daily"] + date(snapshot generated_at))
    ...
```

每步 fail-fast（找不到即 `ReviewInputMissingError`）；输入是 raw IDs，不做"猜测 / 兜底"路径。

### 3.3 DailyReviewChain 输入

```python
class DailyReviewChain(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    date: date  # ET 交易日
    daily_bias_snapshot: DailyBiasOutput  # required
    post_trade_reviews: list[PostTradeReviewReport]  # 当日所有；可空（no_trade day）
    daily_pnl_state: DailyPnlState | None  # per risk_layer_contract.md §4.3
    actual_daily_range: Range | None  # 当日实际 high/low
    dol_targets_achievement: dict[str, bool]  # per daily_review.yaml inputs.dol_targets_achievement
    econ_events_today: list[NewsEvent]
    weekly_tracking_input: WeeklyTrackingDelta | None  # daily_review.yaml step 6 累积输入；可空（首日）
```

`WeeklyTrackingDelta` 是 v1 引入的累积 entity（§5.5）；以 daily_reviews 表为 source of truth，scheduler `weekly_review` job 拉 5 个 daily_review aggregate。

---

## 4. PostTradeReviewReport & PostTradeMetrics schema（v1 锁）

### 4.1 `TradeOutcome` / `BiasAlignmentExPost` / `ChecklistOutcome` 三个 enum

```python
class TradeOutcome(StrEnum):
    WIN = "win"
    LOSS = "loss"
    BREAKEVEN = "breakeven"
    INVALIDATED = "invalidated"
    CANCELLED = "cancelled"


class BiasAlignmentExPost(StrEnum):
    ALIGNED = "aligned"           # 实际方向与 narrative.directional_bias 同向 + 覆盖 DOL
    PARTIALLY_ALIGNED = "partially_aligned"  # 同向但未覆盖 DOL / 反向但属预期 retracement
    MISALIGNED = "misaligned"     # 实际反方向且违反 narrative
    N_A = "n_a"                   # cancelled / invalidated 无方向可判


class ChecklistOutcome(StrEnum):
    ALL_PASS = "all_pass"         # A+ 8 点全过
    PARTIAL = "partial"           # 1-3 点未过但仍执行
    BYPASSED = "bypassed"          # ≥ 4 点未过仍执行（违反 SOP，需关注）
    NOT_APPLICABLE = "not_applicable"  # cancelled / invalidated trade 无 checklist 要核对
```

3 个 enum 定义在 `src/ict_trader/review_engine/models.py`，复用即可。

### 4.2 `PostTradeMetrics` (engine 内部，code-deterministic)

```python
class PostTradeMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # --- step 1 (post_trade_review.yaml decision_steps[0]): checklist 执行度 ---
    checklist_outcome: ChecklistOutcome
    checklist_passed_items: int = Field(ge=0, le=8)  # A+ 8 点 SOP 锁
    checklist_failed_items: list[str] = Field(default_factory=list)  # e.g. ["killzone_miss", "bias_misalign"]

    # --- step 2: 计算执行品质 ---
    entry_deviation_ticks: int | None  # actual entry vs candidate entry_price，符号约定 + 表示劣 -表示优
    actual_rr: Decimal | None  # realized_pnl / risk_amount；breakeven=0；loss<0；win>0
    planned_rr: Decimal | None  # 来自 TradeCandidate target / risk
    rr_delta: Decimal | None  # actual_rr - planned_rr
    sl_deviation_ticks: int | None  # actual SL fill vs planned SL
    tp_deviation_ticks: int | None  # actual TP fill vs planned TP（含 partial）

    # --- step 3: bias 吻合度 ---
    bias_alignment_ex_post: BiasAlignmentExPost
    htf_narrative_match: bool | None  # narrative.reasoning 大方向是否兑现；None=cancelled

    # --- 通用 outcome ---
    outcome: TradeOutcome
    realized_pnl: Decimal
    setup_quality_score: Decimal | None  # 公式 §4.5
```

PnL / RR / quality_score 计算公式 §4.5 / §4.6 锁。

### 4.3 `PostTradeReviewReport` (engine output，frozen，public contract via CCR-0014)

```python
class PostTradeReviewReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)

    # --- identification ---
    id: UUID = Field(default_factory=uuid4)
    trade_review_id: UUID  # 1:1 with TradeReview.id (M1 contract entity)
    position_state_id: UUID
    trade_id: UUID  # alias for position_state_id; convenience for journal queries
    plan_id: UUID
    setup_decision_id: UUID
    candidate_id: UUID
    risk_decision_id: UUID
    order_intent_id: UUID
    symbol: str
    review_date: date  # = position_state.closed_at.date() in ET
    reviewed_at: datetime  # UTC-aware
    correlation_id: UUID

    # --- engine-computed (PostTradeMetrics flatten) ---
    outcome: TradeOutcome
    realized_pnl: Decimal
    actual_rr: Decimal | None
    planned_rr: Decimal | None
    rr_delta: Decimal | None
    setup_quality_score: Decimal | None
    bias_alignment_ex_post: BiasAlignmentExPost
    checklist_outcome: ChecklistOutcome
    checklist_passed_items: int
    checklist_failed_items: list[str]
    entry_deviation_ticks: int | None
    sl_deviation_ticks: int | None
    tp_deviation_ticks: int | None
    htf_narrative_match: bool | None

    # --- LLM-produced (step 4 反思) ---
    reflection_highlights: list[str] = Field(default_factory=list)  # 执行亮点
    reflection_errors: list[str] = Field(default_factory=list)  # 错误模式
    reflection_improvements: list[str] = Field(default_factory=list)  # 下次改进
    lesson_labels: list[str] = Field(default_factory=list)  # taxonomy labels per §8.4
    harness_label: str | None = None  # 自由文本 backtest replay 分类

    # --- screenshot (v1 always None per §1.2.5) ---
    screenshot_path: str | None = None

    # --- audit / observability ---
    engine_version: str = "v1"
    taxonomy_version: str  # e.g. "v1"; per §8.4
    llm_provider: str | None  # last successful LLMResponse.provider; None when chain exhausted
    llm_model_tier: str = "post_trade_review"
    llm_response_cache_hit: bool = False
    warnings: list[str] = Field(default_factory=list)
```

向后兼容增量字段加默认值。本 schema 通过 §11 `CCR-0014` 入 `contracts.md` §7.3。

### 4.4 字段不变量 (model_validator)

- `outcome == "cancelled"` ⟹ `realized_pnl == 0` 且 `actual_rr is None` 且 `bias_alignment_ex_post == "n_a"` 且 `checklist_outcome == "not_applicable"`。
- `outcome == "invalidated"` ⟹ `realized_pnl == 0` 且 `bias_alignment_ex_post == "n_a"`。
- `outcome == "win"` ⟹ `realized_pnl > 0` 且 `actual_rr > 0`。
- `outcome == "loss"` ⟹ `realized_pnl < 0` 且 `actual_rr < 0`。
- `outcome == "breakeven"` ⟹ `realized_pnl == 0` 且 `actual_rr == 0`。
- `0 ≤ checklist_passed_items ≤ 8`。
- `setup_quality_score is not None` ⟹ `0 ≤ setup_quality_score ≤ 1`。
- `lesson_labels` 全部值必须在 `LessonLabelTaxonomy v1` 集合内（§8.4 锁 ~30 个）；越界值抛 ValueError。
- `taxonomy_version` 必填且匹配 `^v\d+(\.\d+)?$` regex。

### 4.5 Setup quality score 公式（v1 锁，6 component 加权）

```text
setup_quality_score = w1 * htf_authority + w2 * bias_alignment_score + w3 * checklist_score
                    + w4 * killzone_in + w5 * dol_distance_score + w6 * confluence_score_normalized

其中：
- htf_authority           ∈ {0.0, 0.5, 1.0}    来源：HTF PDA at_htf_pda 字段
- bias_alignment_score    ∈ {0.0, 0.5, 1.0}    来源：bias_alignment_ex_post 三态映射 (misaligned=0, partially=0.5, aligned=1)
- checklist_score         ∈ [0.0, 1.0]          = checklist_passed_items / 8
- killzone_in             ∈ {0.0, 1.0}          来源：candidate.evidence killzone flag
- dol_distance_score      ∈ [0.0, 1.0]          = clamp(1 - abs(realized_pnl_in_R - planned_dol_in_R) / 2.0, 0, 1)
- confluence_score_normalized ∈ [0.0, 1.0]      = trade_candidate.confluence_score (already normalized) 或 0.0 if None

权重锁（v1 baseline）：
- w1 = 0.25, w2 = 0.20, w3 = 0.15, w4 = 0.10, w5 = 0.15, w6 = 0.15
- 总和 = 1.00
- 调权属于业务调优，不需 CCR；改 v1 → v1.1 spec revision 同步更新本节
```

cancelled / invalidated trade `setup_quality_score = None`（无意义）。

### 4.6 actual_rr 公式（与 lifecycle.py `_exit_pnl_increment` 一致）

```text
risk_amount = abs(order_intent.entry_price - order_intent.stop_loss_price)
              * order_intent.quantity * point_value
actual_rr = realized_pnl / risk_amount   if risk_amount > 0 else None
planned_rr = (target_prices[-1] - entry_price) / abs(entry_price - stop_loss_price)
              * direction_sign     # 取最远 TP 作为 planned baseline
rr_delta = actual_rr - planned_rr
```

`point_value` 复用 `lifecycle.py _DEFAULT_POINT_VALUE_MNQ = Decimal("2")` 常量；非 MNQ instrument 由 caller 注入（v1 单 instrument 不暴露此 path）。

### 4.7 entry / SL / TP deviation 公式

```text
entry_deviation_ticks = round((avg_entry_price - candidate.entry_price) / tick_size * direction_sign)
sl_deviation_ticks    = round((sl_fill_price - planned_sl_price) / tick_size * direction_sign)
                        # 仅 outcome=loss 时计算，否则 None
tp_deviation_ticks    = round((tp_fill_price - planned_tp1_price) / tick_size * direction_sign)
                        # 仅 outcome=win 且 ≥ 1 个 exit_reason in {tp1_hit, tp2_hit} 时计算
```

`tick_size` 默认 `Decimal("0.25")` (NQ)；多 instrument 走 `instrument_registry`（CCR-0004 pending；v1 review 走默认值）。

---

## 5. DailyReviewReport & DailyMetrics schema（v1 锁）

### 5.1 `BiasAccuracy` enum

```python
class BiasAccuracy(StrEnum):
    CORRECT = "correct"           # 实际方向 == bias_direction
    PARTIALLY_CORRECT = "partially_correct"  # 方向部分对 / 半天对
    INCORRECT = "incorrect"       # 实际方向相反
    UNKNOWN = "unknown"           # 当日无 narrative 或 narrative=NEUTRAL
```

per `daily_review.yaml output_schema.daily_bias_accuracy`。

### 5.2 `DailyMetrics` (engine 内部，code-deterministic)

```python
class DailyMetrics(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    # --- step 1: 交易汇总 ---
    trade_count: int = Field(ge=0)
    win_count: int = Field(ge=0)
    loss_count: int = Field(ge=0)
    breakeven_count: int = Field(ge=0)
    invalidated_count: int = Field(ge=0)
    cancelled_count: int = Field(ge=0)
    win_rate: Decimal | None  # win / (win+loss); None if win+loss=0
    daily_pnl: Decimal  # sum of realized_pnl
    entry_model_breakdown: dict[str, dict[str, int | Decimal]]  # {"UNICORN": {"count": 2, "pnl": ...}, ...}

    # --- step 2: DOL 达成度 ---
    dol_targets_achievement: dict[str, bool]
    primary_dol_hit: bool | None  # daily_bias_snapshot.draw_on_liquidity_target reached
    secondary_dol_hits: list[str] = Field(default_factory=list)  # subset of dol_hierarchy keys

    # --- step 3: bias 准确度 ---
    bias_accuracy: BiasAccuracy
    bias_direction_planned: BiasDirection  # from daily_bias_snapshot.bias_direction
    bias_direction_realized: BiasDirection  # 由 actual_daily_range close vs open 推

    # --- step 4: session 行为 ---
    session_pnl_breakdown: dict[str, Decimal]  # {"london": +X, "ny_am": -Y, "ny_pm": +Z}
    matched_daily_profile: ExpectedDayType | None  # ExpectedDayType(T1..T8) match
    matched_weekday_behavior: str  # 自由文本 e.g. "monday_low_then_reverse"

    # --- reconciliation ---
    pnl_reconciliation_drift: Decimal | None  # daily_pnl - daily_pnl_state.realized_pnl; non-None warning
```

### 5.3 `DailyReviewReport` (engine output，frozen，public contract via CCR-0014)

```python
class DailyReviewReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)

    # --- identification ---
    id: UUID = Field(default_factory=uuid4)
    date: date
    reviewed_at: datetime
    correlation_id: UUID

    # --- engine-computed (DailyMetrics flatten) ---
    trade_count: int
    win_count: int
    loss_count: int
    breakeven_count: int
    invalidated_count: int
    cancelled_count: int
    win_rate: Decimal | None
    daily_pnl: Decimal
    daily_bias_accuracy: BiasAccuracy
    bias_direction_planned: BiasDirection
    bias_direction_realized: BiasDirection
    primary_dol_hit: bool | None
    dol_targets_achievement: dict[str, bool]
    matched_daily_profile: ExpectedDayType | None
    matched_weekday_behavior: str
    session_pnl_breakdown: dict[str, Decimal]
    entry_model_breakdown: dict[str, dict[str, int | Decimal]]
    pnl_reconciliation_drift: Decimal | None

    # --- LLM-produced (step 5 模式发现) ---
    matched_expected_profile: bool | None  # 今日是否符合 narrative 预期 profile
    repeated_error_scenarios: list[str] = Field(default_factory=list)  # 反复错误的场景
    next_day_focus: str = ""  # 下一日观察点
    key_observations: list[str] = Field(default_factory=list)  # zh; SOP `output_schema.key_observations`
    aggregated_lesson_labels: list[str] = Field(default_factory=list)  # 当日 top-N lesson labels (取自 PostTradeReviewReport)

    # --- audit / observability ---
    engine_version: str = "v1"
    taxonomy_version: str
    llm_provider: str | None
    llm_model_tier: str = "daily_review"
    llm_response_cache_hit: bool = False
    warnings: list[str] = Field(default_factory=list)

    # --- weekly aggregation accumulator (per daily_review.yaml step 6) ---
    weekly_tracking_delta: WeeklyTrackingDelta  # 当日累积到 weekly review 输入
```

向后兼容增量字段加默认值。本 schema 通过 §11 `CCR-0014` 入 `contracts.md` §7.4。

### 5.4 `WeeklyReviewReport` (engine output，v1 stub)

```python
class WeeklyReviewReport(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid", validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    week_anchor: date  # ET Friday
    week_start: date  # = week_anchor - 4 days (Mon)
    week_end: date  # = week_anchor (Fri)
    reviewed_at: datetime
    correlation_id: UUID

    # v1: stub fields, business rules deferred to INN-trade-review-weekly
    no_op: bool = False
    no_op_reason: str | None = None  # e.g. "weekly_review_v0_pending"

    # 形态预留 (v1.1+ 落业务规则后填):
    weekly_pnl: Decimal = Decimal("0")
    weekly_trade_count: int = 0
    weekly_win_rate: Decimal | None = None
    weekly_bias_accuracy: BiasAccuracy = BiasAccuracy.UNKNOWN
    aggregated_lesson_labels: list[str] = Field(default_factory=list)
    next_week_focus: str = ""
    key_observations: list[str] = Field(default_factory=list)

    engine_version: str = "v1"
    taxonomy_version: str = "v1"
    llm_provider: str | None = None
    llm_model_tier: str = "weekly_review"
    llm_response_cache_hit: bool = False
    warnings: list[str] = Field(default_factory=list)
```

v1 EXEC：`run_weekly_review` 直接返回 `WeeklyReviewReport(no_op=True, no_op_reason="weekly_review_v0_pending_INN-trade-review-weekly", week_anchor=..., week_start=..., week_end=..., reviewed_at=now_utc(), correlation_id=...)`，不调 LLM，不写 `weekly_reviews` PG 表（§6 不锁 weekly 表，留 v1.1 schema migration）。

### 5.5 `WeeklyTrackingDelta` (daily_review.yaml step 6 累积输入)

```python
class WeeklyTrackingDelta(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    date: date
    weekday: int  # 0-4 = Mon-Fri (ET)
    daily_pnl: Decimal
    trade_count: int
    win_count: int
    bias_correct: bool | None  # daily_bias_accuracy in {CORRECT, PARTIALLY_CORRECT}
    primary_dol_hit: bool | None
    matched_daily_profile: ExpectedDayType | None
    top_lesson_label: str | None  # 当日 lesson_labels 频次第一
```

每个 `DailyReviewReport.weekly_tracking_delta` 字段写入；`run_weekly_review` 通过 `fetch_daily_reviews_in_range(week_start, week_end)` 拉 5 个并按 `weekly_tracking_delta` 聚合。

---

## 6. TradeJournalRepo PG schema（v1 锁；migration 由 storage spec owner follow-up）

### 6.1 `post_trade_reviews` 表

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | `PostTradeReviewReport.id` |
| `trade_review_id` | `UUID` | NOT NULL, UNIQUE, indexed | 1:1 → `TradeReview.id` |
| `position_state_id` | `UUID` | NOT NULL, indexed | = `trade_id` (alias) |
| `trade_id` | `UUID` | NOT NULL, UNIQUE, indexed | idempotency 主键 |
| `plan_id` | `UUID` | NOT NULL, indexed | |
| `setup_decision_id` | `UUID` | NOT NULL, indexed | |
| `candidate_id` | `UUID` | NOT NULL, indexed | |
| `risk_decision_id` | `UUID` | NOT NULL | |
| `order_intent_id` | `UUID` | NOT NULL, indexed | |
| `symbol` | `TEXT` | NOT NULL, indexed | |
| `review_date` | `DATE` | NOT NULL, indexed | ET trading day |
| `reviewed_at` | `TIMESTAMPTZ` | NOT NULL | UTC-aware |
| `correlation_id` | `UUID` | NOT NULL, indexed | |
| `outcome` | `TEXT` | NOT NULL | enum `TradeOutcome` 值 |
| `realized_pnl` | `NUMERIC(20, 8)` | NOT NULL | |
| `actual_rr` | `NUMERIC(20, 8)` | NULL allowed | |
| `planned_rr` | `NUMERIC(20, 8)` | NULL allowed | |
| `rr_delta` | `NUMERIC(20, 8)` | NULL allowed | |
| `setup_quality_score` | `NUMERIC(5, 4)` | NULL allowed | 0.0000–1.0000 |
| `bias_alignment_ex_post` | `TEXT` | NOT NULL | enum |
| `checklist_outcome` | `TEXT` | NOT NULL | enum |
| `checklist_passed_items` | `INTEGER` | NOT NULL | |
| `checklist_failed_items` | `JSONB` | NOT NULL DEFAULT '[]' | `list[str]` |
| `entry_deviation_ticks` | `INTEGER` | NULL allowed | |
| `sl_deviation_ticks` | `INTEGER` | NULL allowed | |
| `tp_deviation_ticks` | `INTEGER` | NULL allowed | |
| `htf_narrative_match` | `BOOLEAN` | NULL allowed | |
| `reflection_highlights` | `JSONB` | NOT NULL DEFAULT '[]' | `list[str]` |
| `reflection_errors` | `JSONB` | NOT NULL DEFAULT '[]' | |
| `reflection_improvements` | `JSONB` | NOT NULL DEFAULT '[]' | |
| `lesson_labels` | `JSONB` | NOT NULL DEFAULT '[]' | `list[str]` (taxonomy values) |
| `harness_label` | `TEXT` | NULL allowed | 自由文本 |
| `screenshot_path` | `TEXT` | NULL allowed | v1 always NULL |
| `engine_version` | `TEXT` | NOT NULL | e.g. `"v1"` |
| `taxonomy_version` | `TEXT` | NOT NULL | e.g. `"v1"` |
| `llm_provider` | `TEXT` | NULL allowed | `LLMResponse.provider`；NULL = chain exhausted |
| `llm_model_tier` | `TEXT` | NOT NULL DEFAULT 'post_trade_review' | |
| `llm_response_cache_hit` | `BOOLEAN` | NOT NULL DEFAULT FALSE | |
| `warnings` | `JSONB` | NOT NULL DEFAULT '[]' | |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() | |

UNIQUE constraints：`(trade_id)`, `(trade_review_id)`. 索引：`(symbol, review_date DESC)`, `(plan_id)`, `(correlation_id)`, `(outcome, review_date DESC)`, `(setup_decision_id)`, `(review_date DESC)`.

### 6.2 `daily_reviews` 表

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | |
| `date` | `DATE` | NOT NULL, UNIQUE, indexed | ET trading day; idempotency key |
| `reviewed_at` | `TIMESTAMPTZ` | NOT NULL | |
| `correlation_id` | `UUID` | NOT NULL, indexed | |
| `trade_count` | `INTEGER` | NOT NULL | |
| `win_count` | `INTEGER` | NOT NULL | |
| `loss_count` | `INTEGER` | NOT NULL | |
| `breakeven_count` | `INTEGER` | NOT NULL DEFAULT 0 | |
| `invalidated_count` | `INTEGER` | NOT NULL DEFAULT 0 | |
| `cancelled_count` | `INTEGER` | NOT NULL DEFAULT 0 | |
| `win_rate` | `NUMERIC(5, 4)` | NULL allowed | |
| `daily_pnl` | `NUMERIC(20, 8)` | NOT NULL | |
| `daily_bias_accuracy` | `TEXT` | NOT NULL | enum |
| `bias_direction_planned` | `TEXT` | NOT NULL | enum BiasDirection |
| `bias_direction_realized` | `TEXT` | NOT NULL | enum BiasDirection |
| `primary_dol_hit` | `BOOLEAN` | NULL allowed | |
| `dol_targets_achievement` | `JSONB` | NOT NULL DEFAULT '{}' | `dict[str, bool]` |
| `matched_daily_profile` | `TEXT` | NULL allowed | enum ExpectedDayType |
| `matched_weekday_behavior` | `TEXT` | NOT NULL DEFAULT '' | |
| `session_pnl_breakdown` | `JSONB` | NOT NULL DEFAULT '{}' | `dict[str, Decimal]` |
| `entry_model_breakdown` | `JSONB` | NOT NULL DEFAULT '{}' | nested dict |
| `pnl_reconciliation_drift` | `NUMERIC(20, 8)` | NULL allowed | |
| `matched_expected_profile` | `BOOLEAN` | NULL allowed | LLM-produced |
| `repeated_error_scenarios` | `JSONB` | NOT NULL DEFAULT '[]' | LLM-produced |
| `next_day_focus` | `TEXT` | NOT NULL DEFAULT '' | LLM-produced |
| `key_observations` | `JSONB` | NOT NULL DEFAULT '[]' | LLM-produced; zh |
| `aggregated_lesson_labels` | `JSONB` | NOT NULL DEFAULT '[]' | top-N from PostTradeReview labels |
| `weekly_tracking_delta` | `JSONB` | NOT NULL | shape per §5.5 |
| `engine_version` | `TEXT` | NOT NULL | |
| `taxonomy_version` | `TEXT` | NOT NULL | |
| `llm_provider` | `TEXT` | NULL allowed | |
| `llm_model_tier` | `TEXT` | NOT NULL DEFAULT 'daily_review' | |
| `llm_response_cache_hit` | `BOOLEAN` | NOT NULL DEFAULT FALSE | |
| `warnings` | `JSONB` | NOT NULL DEFAULT '[]' | |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() | |

UNIQUE constraints：`(date)`. 索引：`(reviewed_at DESC)`, `(daily_bias_accuracy, date DESC)`, `(date DESC, daily_pnl)`.

### 6.3 `weekly_reviews` 表 (defer 到 v1.1)

v1 不锁；`run_weekly_review` 走 stub path 不写表。schema migration 由 `INN-trade-review-weekly` follow-up 落。

### 6.4 Migration 责任 (cross-spec drift flag)

- `storage_layer_contract.md` v0 §2.2 当前未列 `post_trade_reviews` / `daily_reviews` 两表；本 spec §11.2 `CCR-0014` Accepted 后由 storage spec owner 在 `INN-storage` 后续 PR 把 schema migrate 到 `alembic/versions/00XX_review_engine.py`。
- 本 spec EXEC（trading-flow R1）实施时**不**新建 alembic migration；走 storage spec owner 落锚后再 wire `TradeJournalRepo` 到真实 PG schema。中间 EXEC 周期使用 SQLite in-memory test 跑（`test_trade_journal_repo.py` 用 fakepg / pytest-postgresql）。

### 6.5 `TradeJournalRepo` API 锁定

```python
class TradeJournalRepo:
    """Async PG repo for review engine outputs.

    v1 锁 7 method；INN-EXEC R1 落实施。Repo 不持有 engine；只持有 session。
    Caller 通过 `transactional_session` 注入。
    """

    def __init__(self, session: AsyncSession) -> None: ...

    async def append_post_trade_review(
        self, report: PostTradeReviewReport,
    ) -> None:
        """INSERT ... ON CONFLICT (trade_id) DO NOTHING; raise on other DB errors."""

    async def fetch_post_trade_review(
        self, trade_id: UUID,
    ) -> PostTradeReviewReport | None: ...

    async def fetch_post_trade_reviews_by_date(
        self, date: date,
    ) -> list[PostTradeReviewReport]:
        """Order by reviewed_at ASC; used by daily_review aggregation."""

    async def append_daily_review(
        self, report: DailyReviewReport,
    ) -> None:
        """INSERT ... ON CONFLICT (date) DO NOTHING."""

    async def fetch_daily_review(
        self, date: date,
    ) -> DailyReviewReport | None: ...

    async def fetch_daily_reviews_in_range(
        self, start: date, end: date,
    ) -> list[DailyReviewReport]:
        """Inclusive range; order by date ASC."""

    async def fetch_recent_lesson_labels(
        self, *, anchor: date, window_days: int,
    ) -> LessonLabelSummary:
        """Aggregate lesson_labels frequency over (anchor - window_days, anchor].
        Returns LessonLabelSummary (per §9.2)."""
```

idempotent overwrite（`backfill_*(force=True)`）通过 caller 先调 raw `DELETE FROM post_trade_reviews WHERE trade_id = :trade_id` 再调 `append_*`；repo API 不直接暴露 `delete_*` 防止误用。

---

## 7. LLM Prompt Template 形态

### 7.1 `post_trade_review_v0.md` 模板结构（system block 部分）

```markdown
# ICT Post-Trade Review — Step 4 反思生成 (LLM)

## 角色

你是一位 ICT 方法论的资深复盘师。你正在为一笔已结束的 NQ 交易做 hybrid 复盘的"反思生成"段（SOP `POST_TRADE_REVIEW_SOP` v1.0 step 4）。前三步（checklist 执行度 / 执行品质 / bias 吻合度）已由代码确定性算出，本步只产出三类自然语言反思 + 一组 lesson_labels + 一个 harness_label。

## SOP 锁定

- 业务 SOP：`knowledge/sops/review/post_trade_review.yaml` v1.0
- decision_steps[3].name = "反思生成 (hybrid LLM)"
- decision_steps[3].logic = "LLM 根据数据生成: 执行亮点 / 错误模式 / 下次改进"

## 输入：本次 trade 全 chain (JSON)

(由 user block 提供)

## 输出 schema (严格)

返回 ONLY 一个 JSON 对象，匹配以下 Pydantic schema。**不允许 prose**。

```json
{
  "reflection_highlights": ["..."],   // ≤ 5 项；执行亮点
  "reflection_errors": ["..."],       // ≤ 5 项；错误模式
  "reflection_improvements": ["..."], // ≤ 5 项；下次改进
  "lesson_labels": ["..."],           // ⊆ LessonLabelTaxonomy v1 (见下节)
  "harness_label": "..."              // 自由文本，1 行；≤ 100 字符
}
```

## LessonLabelTaxonomy v1 (锁定 32 值)

(完整列表见 §8.4，prompt 内嵌列出)

## 反思约束（atom_minimalism + Decision #21）

- highlights / errors / improvements 是 trade 维度反思，不评论 narrative 对错（narrative 对错由 daily_review LLM step 5 处理）。
- lesson_labels 必须取自 taxonomy；越界值 reject。
- harness_label 是 backtest replay 分类，包含 entry_model + key geometry + outcome 主轴；e.g. "ote_62_into_ny_am_high_clean_partial_then_sl"。
```

user block per call 渲染：

```markdown
## 本次 trade chain (JSON)

```json
{
  "post_trade_metrics": {<flat PostTradeMetrics>},
  "trade_chain": {
    "trading_plan": {<flat>},
    "narrative": {<flat>},
    "setup_decision": {<flat>},
    "trade_candidate": {<flat>},
    "risk_decision": {<flat>},
    "order_intent": {<flat>},
    "execution_reports": [<entry + exit>],
    "position_state": {<final state>}
  },
  "daily_bias_snapshot": {<flat>}
}
```

仅返回 JSON 对象匹配 schema。
```

### 7.2 `daily_review_v0.md` 模板结构（system block）

```markdown
# ICT Daily Review — Step 5 模式发现 (LLM)

## 角色

你是一位 ICT 方法论的资深复盘师。你正在为一个 ET 交易日做 hybrid 复盘的"模式发现"段（SOP `DAILY_REVIEW_SOP` v1.0 step 5）。前 4 步（交易汇总 / DOL 达成度 / Bias 准确度 / Session 行为）已由代码确定性算出，本步只产出 4 类自然语言模式发现 + 当日 top-N lesson_labels 聚合。

## SOP 锁定

- 业务 SOP：`knowledge/sops/review/daily_review.yaml` v1.0
- decision_steps[4].name = "模式发现 (LLM)"
- decision_steps[4].logic = "今日是否符合预期 profile / 反复错误的场景 / 下一日观察点"

## 输入：当日 metrics + 当日 PostTradeReviewReport list (JSON)

(由 user block 提供)

## 输出 schema (严格)

返回 ONLY 一个 JSON 对象：

```json
{
  "matched_expected_profile": true | false | null,  // narrative 预期是否兑现
  "repeated_error_scenarios": ["..."],              // ≤ 5 项；反复错误的场景
  "next_day_focus": "...",                          // 一段话；下一日观察点
  "key_observations": ["..."],                      // ≤ 7 项；中文观察点
  "aggregated_lesson_labels": ["..."]               // ≤ 5 项；从当日 trade lesson_labels 频次取 top-N
}
```

## 模式发现约束

- key_observations 必须中文，专业术语 / 价位 / DOL 名称保留英文。
- aggregated_lesson_labels 取自当日 trade 的 lesson_labels 频次最高的 ≤ 5 项；不能引入新 label（taxonomy 之外）。
- next_day_focus 必须 actionable（如 "明日 NY AM open 关注 PDH 上方流动性扫荡"），不要泛泛"继续观察"。
```

user block per call 渲染：

```markdown
## 当日 metrics + trade reviews (JSON)

```json
{
  "date": "2026-05-07",
  "daily_metrics": {<flat DailyMetrics>},
  "daily_bias_snapshot": {<flat DailyBiasOutput>},
  "post_trade_reviews": [<flat PostTradeReviewReport list>]
}
```

仅返回 JSON 对象匹配 schema。
```

### 7.3 `weekly_review_v0.md` (v1 stub)

只保留 header（`# ICT Weekly Review — Stub for v1`），body 注释 `<!-- INN-trade-review-weekly TBD -->` 但**不**作为占位假装实现 — `_render_review_prompt(sop_step="weekly_stub")` 直接 raise `WeeklyReviewStubError("weekly_review prompt not yet specified")`，由 `run_weekly_review` 兜底走 §5.4 stub return path（不调 prompt render）。

### 7.4 Prompt parse fail-safe

`ReviewEngine` 复用 `bias_engine/daily.py:_parse_response` + `_extract_json_blob` 同款 fail-safe：剥 ```json``` fence + 取首 `{` 末 `}` 子串 + `model_validate_json`。Parse 失败 → `warnings.append(f"parse_error:{exc.errors()[:3]}")` + 反思字段全空 list / lesson_labels = [] / harness_label = None；不抛错。

### 7.5 Prompt versioning

`engine_version="v1"` 与 prompt 文件名 `<sop>_v0.md` 解耦（`engine_version` 是 engine 公式版本，`prompt_path` 是文本文件版本）。改 prompt → 新文件 `<sop>_v0_1.md` + config 切换 path + `engine_version` bump 到 `v1.1`。同 prompt + 同 engine_version → 同确定输出（per replay determinism §1.3.7）。

---

## 8. LessonLabelTaxonomy v1 (锁定)

### 8.1 设计原则

- **可枚举**：v1 锁 32 个标签，覆盖 ICT trade 反思的高频维度（execution / bias / killzone / dol / setup / trade_management / news / discipline）；少于 32 = 太粗，多于 64 = LLM 难选。
- **正交**：每个标签描述一个独立维度；不允许"composite labels"（如 `"missed_killzone_and_bias_misalign"` — 该 trade 应分别打 `missed_killzone` + `bias_misalign_executed`）。
- **可引用**：每个标签是 `^[a-z][a-z0-9_]{0,63}$` regex 合法字符串，可直接 grep / SQL filter。
- **持续可演化**：taxonomy v1 → v1.1 加 / 删标签必须 spec revision + `taxonomy_version` bump；不需 CCR（taxonomy 是 review-internal vocabulary，未跨 context；CCR 仅在 contract layer 锁的字段集变化时才需要 — 现 `lesson_labels: list[str]` 字段本身不变，只是允许集变）。

### 8.2 v1 锁定的 32 值

| label | 维度 | 含义 |
| --- | --- | --- |
| `entry_clean_at_plan` | execution | entry 严格按 candidate.entry_price 触发 |
| `entry_chasing` | execution | entry 偏离 candidate > 5 ticks 追单 |
| `entry_premature` | execution | 未到 setup armed 状态就入场 |
| `entry_late_after_displacement` | execution | displacement 后追入，错失 OTE 区 |
| `sl_hit_clean` | execution | SL 严格按 plan 触发，无滑点 / 无 manual |
| `sl_widened_during_trade` | execution | 交易中 SL 被 manual 加宽，违反 SOP |
| `tp1_partial_clean` | trade_management | TP1 部分平仓干净，runner 跑 TP2 |
| `tp1_skipped_into_full_stop` | trade_management | 未在 TP1 部分平，全部抗到 SL |
| `trailing_sl_too_tight` | trade_management | 追停过紧，被噪声扫掉 runner |
| `eod_force_close_loss` | trade_management | 16:00 强平在亏损位 |
| `eod_force_close_profit` | trade_management | 16:00 强平在浮盈位 |
| `bias_aligned_executed` | bias | 与 narrative 同向且执行 |
| `bias_misalign_executed` | bias | 反 narrative 入场（counter-trend） |
| `bias_neutral_executed` | bias | narrative=NEUTRAL 仍入场（违反 SOP "stillness is king"） |
| `htf_narrative_match` | bias | HTF 预期兑现 |
| `htf_narrative_miss` | bias | HTF 预期未兑现 |
| `killzone_in` | killzone | 入场在 killzone 窗口内 |
| `killzone_miss` | killzone | 入场在 killzone 之外 |
| `dol_primary_hit` | dol | primary DOL 被触及 |
| `dol_primary_miss` | dol | primary DOL 未达 |
| `dol_secondary_hit` | dol | secondary DOL 触及 |
| `setup_a_plus_clean` | setup | A+ checklist 8 点全过 |
| `setup_a_plus_partial` | setup | A+ checklist ≤ 7 点过仍执行 |
| `setup_overlap_thin` | setup | FVG / OB overlap 薄，强行执行 |
| `setup_at_ote_sweet_spot` | setup | OTE 79% 范围内入场 |
| `setup_below_ote_62` | setup | 未到 OTE 62 早入 |
| `news_blackout_violated` | news | 高影响新闻窗口内仍入场 |
| `news_avoided_correctly` | news | 高影响新闻提前停手 |
| `discipline_overtrading` | discipline | 当日 trade 数超阈值（≥ 4） |
| `discipline_revenge_trading` | discipline | 亏损后立即报复入场 |
| `discipline_paused_on_dlg` | discipline | Daily Loss Governor 触发后暂停 |
| `discipline_paused_on_streak` | discipline | Consecutive Loss Cooldown 触发后暂停 |

### 8.3 LLM 选择约束

prompt §7.1 system block 内嵌完整 taxonomy 列表 + 一句话约束："仅从 taxonomy 选 ≤ 5 个最贴本次 trade 的 label。该 trade 不在某维度命中任何 label 时跳过该维度，不强凑。"

### 8.4 Taxonomy versioning + extension

- v1 → v1.1：加 / 删 label，更新 `taxonomy_version="v1.1"`。`PostTradeReviewReport.taxonomy_version` 字段记录写入时版本。analytics 跨版本聚合 时 group by taxonomy_version。
- 加 label 不破：旧 trade `lesson_labels` 仍在旧 taxonomy 内，反序列化通过；新 trade 可用新值。
- 删 label：禁止 hard delete；从 v1.1 起 `<label> NOT IN allowed_set` validator 禁用，但旧记录保持原值（backward read 兼容）。
- model_validator (v1) 在 PostTradeReviewReport 构造时校验 `lesson_labels ⊆ TAXONOMY_V1`；违反 raise `ValueError("invalid lesson_label: ...")` — 防 LLM 幻觉污染 PG。

---

## 9. Phase 11+ Feedback Loop (`BiasFeedbackProvider`)

### 9.1 设计原则

`docs/bounded_contexts.md` §12 锁 review responsibility = "回答这笔交易是否符合 plan ... 后续是否应该调整模型"；Phase 11+ 的 "调整模型" 在 v1 物理化为 **被动反馈**：review engine 不直接改 bias engine prompt / 公式 / 权重，但暴露**只读**接口给 bias engine 在 prompt render 时**自愿**读取。这是 atom_minimalism + "narrative is authority for direction" 的同时化 — review 不抢 narrative 决策权，但提供 lesson 摘要让 narrative 自检。

### 9.2 `LessonLabelSummary` Pydantic v2 entity

```python
class LessonLabelSummary(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    target_engine: Literal["daily_bias", "weekly_bias", "session_bias", "intraday_bias"]
    anchor_date: date
    window_days: int = Field(ge=1, le=90)
    sample_count: int = Field(ge=0)  # 窗口内 PostTradeReview 数量
    top_labels: list[LessonLabelFrequency]  # 频次降序，≤ top_n_labels (config)
    aggregated_observations: list[str]  # 取自 daily_reviews.key_observations top-N (合并去重)
    feedback_version: str  # = engine_version；caller 用于 cache invalidation
    rendered_at: datetime
```

```python
class LessonLabelFrequency(BaseModel):
    model_config = ConfigDict(frozen=True, extra="forbid")

    label: str  # taxonomy value
    count: int
    pct_of_window: Decimal  # count / sample_count * 100
    top_harness_examples: list[str] = Field(max_length=3)  # 代表性 harness_label 摘抄
```

### 9.3 Provider API

```python
class BiasFeedbackProvider:
    """Read-only provider exposing lesson_label aggregates from TradeJournalRepo
    to bias engine prompt renderers. Best-effort: fetch failures fail-open."""

    def __init__(
        self,
        *,
        journal_repo: TradeJournalRepo,
        config: BiasFeedbackConfig,  # window_days / top_n_labels / fail_open
    ) -> None: ...

    async def get_lesson_label_summary(
        self,
        *,
        target_engine: Literal["daily_bias", "weekly_bias", "session_bias", "intraday_bias"],
        anchor: date,
        window_days: int | None = None,  # default = config.window_days
    ) -> LessonLabelSummary | None:
        """Fetch lesson_labels frequency over (anchor - window_days, anchor].
        Returns None on fetch failure when config.fail_open is True;
        raises BiasFeedbackError when fail_open=False."""
```

`window_days` 默认值 (per §15 config)：
- `daily_bias` → 7 days
- `session_bias` → 7 days
- `intraday_bias` → 3 days
- `weekly_bias` → 30 days

`top_n_labels` 默认 5.

### 9.4 Bias engine prompt 注入合约

`bias_engine/{daily,weekly,session,intraday}.py` 在 prompt render 时**自愿**调 `BiasFeedbackProvider.get_lesson_label_summary(target_engine=..., anchor=...)`：

```python
async def _render_prompt(self, input_data: ...) -> tuple[str, str]:
    template = self._load_template()

    # Phase 11+ feedback injection (best-effort)
    feedback_block = ""
    if self._bias_feedback_provider is not None:
        summary = await self._bias_feedback_provider.get_lesson_label_summary(
            target_engine="daily_bias",
            anchor=input_data.current_ts.date(),
        )
        if summary is not None and summary.sample_count > 0:
            feedback_block = self._render_feedback_block(summary)

    user_block = (
        ...
        + (f"\n\n## 最近 {summary.window_days} 日 lesson 摘要\n\n{feedback_block}" if feedback_block else "")
        + ...
    )
    return template, user_block
```

`_render_feedback_block(summary)` 输出格式（v1 锁，markdown）：

```markdown
- 样本：过去 7 日 12 笔 trade
- Top lesson_labels：
  - `bias_misalign_executed` (33%) — 例：ote_62_into_ny_am_high_clean_partial_then_sl
  - `killzone_miss` (25%) — 例：unicorn_at_h4_bsl_outside_killzone_chase_loss
  - `tp1_skipped_into_full_stop` (17%) — 例：unicorn_clean_arm_runner_full_stop
- 关键观察：
  - 周一开盘易反向扫 PDH，需谨慎
  - NY AM open 30min 内 entry 命中率 < 40%
```

### 9.5 Bias engine 不变量

- bias engine **可以**选择不调 `BiasFeedbackProvider`（构造参数 `bias_feedback_provider: BiasFeedbackProvider | None = None`），向后兼容 v0 bias engine。
- bias engine 不能因 feedback fetch 失败而 fail-closed bias output；feedback 是 prompt 增强，不是必填输入。
- bias engine **不**在 LLM call 之外读 feedback 做业务判断（如 "如果 bias_misalign_executed > 50% 就强行 NEUTRAL bias"）— 这违反 SOUL "narrative is authority"。
- `BiasFeedbackProvider.config.fail_open: bool` 默认 `True`；test path 可设 `False` 强制 fail-closed 验证 lifecycle。

### 9.6 Cache 行为

- `LessonLabelSummary` 本身可被 caller cache（同 anchor + 同 window_days + 同 target_engine 同结果），但 v1 不在 provider 层内置 cache（PG 查询本身不重，每次走 PG）。Future v1.1 如证 PG 是 hot path 可加 Redis cache (key `cache:other:bias_feedback:{target_engine}:{anchor}:{window_days}` TTL 1h)。

### 9.7 Cross-engine drift flag

- `bias_layer_contract.md` v0.1 §6 prompts 路径 当前 NOT 包含 feedback block 渲染逻辑；本 spec §11.3 cross-spec drift flag 提请 bias spec owner 在 v0.2 (或并入 INN-176 拉的 follow-up) 加 §6.X "Phase 11+ feedback injection" 段，落 `_render_feedback_block` + `bias_feedback_provider` 注入合约。本 spec EXEC R3 同步落 bias 4 engine 的 prompt render 改造（不改业务公式 / 不改 ABC method 签名 — 只在 prompt 文本渲染里加 feedback_block 段）。

---

## 10. CCR-0013 Draft：`TradeReview` 字段扩 5 项

```markdown
## CCR-0013: `TradeReview` 字段扩 5 项 (`outcome` / `lesson_labels` / `setup_quality_score` / `bias_alignment_ex_post` / `harness_label`)

Status: Proposed

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-176`, future EXEC `R1` (trading-flow review_engine impl)

Current task time: 2026-05-07 07:55 CST / `2026-05-07T07:55:00+08:00`

### Request

`docs/m1/contracts.md` §7.2 `TradeReview` 增加 5 字段（`src/ict_trader/trade_manager/models.py::TradeReview` 同步）：

```text
TradeReview
  ...既有字段不动...
  outcome: TradeOutcome | None                # default None
  lesson_labels: list[str]                    # default []
  setup_quality_score: Decimal | None         # default None；0.0–1.0
  bias_alignment_ex_post: BiasAlignmentExPost | None  # default None
  harness_label: str | None                   # default None
```

3 个新 enum (`TradeOutcome` / `BiasAlignmentExPost` / `ChecklistOutcome`) 定义在 `src/ict_trader/review_engine/models.py`，由 `TradeReview` 通过 `from ..review_engine.models import TradeOutcome, BiasAlignmentExPost` 引用（M1 contract 模块允许引 review_engine sub-module — 与 `narrative` / `confluence` 引用模式同）。

### Reason

- `outcome`：`TradeReview` v0 没有显式 trade outcome 字段，`plan_adherence: str` 是自由文本，下游统计无法 SQL group。`PostTradeReviewReport.outcome` 已锁 enum，但 review skeleton（同步产）也需要 outcome 以让 paper-run loop 不依赖异步 review engine 即拿到结果。
- `lesson_labels`：Phase 11+ feedback 必须从 `TradeReview` SQL group 取 lesson_label 频次（v1 通过 join `post_trade_reviews.lesson_labels` 同等可取，但 `TradeReview` 是 contract entity ranks 优先 — analytics 走 contract entity 不走 engine output 表是 long-term 解耦）。
- `setup_quality_score`：confluence v1 / risk v1.1 / backtest harness L5 都需要 trade-by-trade quality score 统计；`TradeReview.setup_quality_notes: list[str]` 是自由文本无法聚合。
- `bias_alignment_ex_post`：daily_review.yaml step 3 与 post_trade_review.yaml step 3 的核心字段；缺则 daily_review 跨 trade 聚合 bias accuracy 必须重新跑 LLM。
- `harness_label`：backtest replay 必填的"分类轴"；contract 化便于跨 engine 共用（confluence harness / setup harness / risk harness 都可消费）。

### Impact

影响 bounded contexts: Review / Bias / Confluence / Risk Manager / Backtest Harness / Trade Manager.

影响文件和测试:
- `docs/m1/contracts.md` §7.2 (本 CCR Accepted 同 PR 加 5 字段)
- `src/ict_trader/trade_manager/models.py::TradeReview` (R1 EXEC patch)
- `src/ict_trader/trade_manager/lifecycle.py::build_trade_review_skeleton` (R1 EXEC: 5 字段默认 None / [])
- `src/ict_trader/review_engine/engine.py::ReviewEngine.run_post_trade_review` (R1 EXEC: post-LLM 用 `model_copy(update={...})` patch existing TradeReview row — 通过 trade_manager repo)
- `docs/m2/review_engine_spec.md` §10 (mark Accepted)
- `docs/m2/bias_layer_contract.md` (cross-spec drift flag — bias engine 通过 `BiasFeedbackProvider` 间接消费 `lesson_labels`，bias spec v0.2 落)

### Proposed Change

5 字段：

- `outcome: TradeOutcome | None`：default None；`TradeOutcome` enum 5 值。
- `lesson_labels: list[str]`：default `default_factory=list`；元素受 `LessonLabelTaxonomy v1` 约束（model_validator）。
- `setup_quality_score: Decimal | None`：default None；`Decimal("0")` ≤ x ≤ `Decimal("1")`。
- `bias_alignment_ex_post: BiasAlignmentExPost | None`：default None；enum 4 值。
- `harness_label: str | None`：default None；max_length=200。

`TradeReview.model_config = ConfigDict(frozen=True)` 不变；R1 EXEC patch 通过 `model_copy(update={...})` 产新 row 替既存 row（PG `UPDATE trade_reviews SET ... WHERE id = :id`）。`TradeReview.id` 不变（同 entity lifecycle 全程一 id）。

### Compatibility

- 5 字段全部带默认值；既存历史 `TradeReview` 反序列化无影响。
- 既存 `build_trade_review_skeleton` 调用方（`runner` / `paper-sim` / fixture）不需改 caller 代码 — 5 字段默认 None / []。
- 既存 `TradeReview.lessons: list[str]` 字段 (自由文本中文) v1 保留共存（与 `lesson_labels: list[str]` 是不同语义：`lessons` 是中文反思自然语言，`lesson_labels` 是英文 taxonomy enum），不冗余、不破坏。
- v0 `plan_adherence: str` 字段保留，不被 `outcome` 替代（前者是字符串描述，后者是离散 enum；并存）。

### Test Plan

- unit: `TradeReview(outcome=TradeOutcome.WIN, lesson_labels=["entry_clean_at_plan"], setup_quality_score=Decimal("0.85"), bias_alignment_ex_post=BiasAlignmentExPost.ALIGNED, harness_label="ote_62_clean")` Pydantic 通过。
- unit: `lesson_labels=["invalid_label"]` 抛 ValueError (taxonomy violation)。
- unit: `setup_quality_score=Decimal("1.5")` 抛 ValueError (超 [0,1] 边界)。
- unit: existing fixture `build_trade_review_skeleton(...)` 兼容性 — 不传 5 新字段时仍构造成功。
- integration: R1 EXEC 端到端 — `run_post_trade_review` 内 `model_copy(update={...})` 把 5 字段写回 PG `trade_reviews` 表 (M1 contract entity persisted via existing repo path)。
- acceptance: `tests/acceptance/` 既有 paper-sim fixture 通过 — 5 字段默认值不破现有 skeleton 行为。

### Decision

Pending Architecture Lead / Main Session Claude review 2026-05-07. Rationale: 5 字段都是 review v1 / Phase 11+ feedback / backtest harness L5 共需 contract 锚点；不 Accept = 4 个下游 spec / engine 失锚 +重复跑 LLM 算同一字段。建议同 PR 一起 Accept CCR-0013 + CCR-0014（review 双件套），避免 schema 多次迁移。
```

---

## 11. CCR-0014 Draft：contract 化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport`

```markdown
## CCR-0014: contract 化 `PostTradeReviewReport` / `DailyReviewReport` / `WeeklyReviewReport` + 引入 `LessonLabelTaxonomy v1`

Status: Proposed

Owner: Architecture Lead / `ict-architecture-lead`

Related Issues: `INN-176`, future EXEC `R1` / `R2` / `R3` / `R4`

### Request

`docs/m1/contracts.md` §7 增加 3 个新 contract entity：

- §7.3 `PostTradeReviewReport` (schema per `review_engine_spec.md` §4.3)
- §7.4 `DailyReviewReport` (schema per `review_engine_spec.md` §5.3)
- §7.5 `WeeklyReviewReport` (schema per `review_engine_spec.md` §5.4)

同时 §2.X 增加 `LessonLabelTaxonomy v1` enum-like vocabulary（仅在 review_engine 内部 enforce，不进 contracts.md primitive 段；spec §8 锁 32 值）。

### Reason

- 3 个 Report entity 是 review_engine v1 的 public output，跨 4+ context（Review / Bias / Confluence / Risk Manager / Backtest Harness / Trade Manager），不放 contract 层 = 后续每个 consumer 各自硬编码字段。
- `LessonLabelTaxonomy` 是 review-internal vocabulary，不算跨 context contract（仅在 `TradeReview.lesson_labels` / `PostTradeReviewReport.lesson_labels` 字段集合内 enforce），所以**不**进 contracts.md 主表，但本 CCR 提请 `architecture_lead_memory.md` 加一句 reference link 到 `review_engine_spec.md §8`，让 future spec owner 知道在哪查 taxonomy。

### Impact

影响 bounded contexts: Review / Bias / Confluence / Risk Manager / Backtest Harness / Trade Manager / Storage.

影响文件和测试:
- `docs/m1/contracts.md` §7.3 / §7.4 / §7.5 (本 CCR Accepted 同 PR 加 3 entity schema)
- `docs/m1/architecture_lead_memory.md` 加 LessonLabelTaxonomy v1 reference link
- `src/ict_trader/review_engine/models.py` (R1 EXEC: 实施 3 entity Pydantic v2)
- `src/ict_trader/storage/trade_journal_repo.py` (R1 EXEC: 实施 7 method API)
- `docs/m2/storage_layer_contract.md` §2.2 (cross-spec drift flag — storage spec owner 在 follow-up PR 加 2 张表 schema migration: `post_trade_reviews` / `daily_reviews`)
- `docs/m2/review_engine_spec.md` §11 (mark Accepted)

### Proposed Change

详 `review_engine_spec.md` §4.3 / §5.3 / §5.4 完整 schema。`contracts.md` §7.3 / §7.4 / §7.5 仅写字段 + 类型 + 不变量 (model_validator) 摘要，business semantics 引用 `review_engine_spec.md` 主体。

向后兼容 — 3 entity 全新 (现 `contracts.md` §7 仅 `PositionState` + `TradeReview`)。

### Compatibility

- 全新 entity，不破现有 caller。
- v0 `TradeReview` 保留共存（per CCR-0013 上下文 — `TradeReview` 是同步 skeleton，`PostTradeReviewReport` 是异步 LLM-enriched full report，1:1 关联通过 `PostTradeReviewReport.trade_review_id`）。
- `LessonLabelTaxonomy v1` 32 值通过 spec § 8 锁；taxonomy bump (v1 → v1.1) 不需 CCR (review-internal vocabulary 演化空间)。

### Test Plan

- unit: 3 entity Pydantic 构造 / model_validator 边界（`outcome="cancelled"` ⟹ `realized_pnl=0` 等不变量）。
- unit: `lesson_labels` taxonomy enforcement (`LessonLabelTaxonomy v1` 32 值集合外 reject)。
- integration: R1 EXEC 端到端 — fixture trade chain → `ReviewEngine.run_post_trade_review` → `PostTradeReviewReport` schema 验证 + PG round-trip。
- integration: daily_review fixture 端到端。
- acceptance: weekly_review stub path 返回 `WeeklyReviewReport(no_op=True, ...)` 不抛异常。

### Decision

Pending Architecture Lead / Main Session Claude review 2026-05-07. Rationale: 3 entity 是 review_engine v1 公共 surface；不 Accept = engine PR 把 entity 写在 review_engine package 内部，上游 consumer (bias_feedback / cli / scheduler) 跨 package import private structure，违反 §1.3.8 不变量 "不读私有 dataclass"。建议同 PR + CCR-0013 一起 Accept。
```

### 11.1 同一 PR 落地 CCR-0013 + CCR-0014 的理由

- 两个 CCR 互相依赖：`TradeReview.lesson_labels` 字段需要 `LessonLabelTaxonomy v1` enforce，taxonomy 在 `review_engine_spec` 锁；`PostTradeReviewReport.trade_review_id` 需要 `TradeReview` 已扩展。分批 Accept 会造成中间状态字段不一致。
- 与 `CCR-0006…CCR-0010` 同 PR 落地模式一致（per `INN-153 [drift-consol]` 2026-05-06）。

### 11.2 Cross-spec drift flag — Storage layer

`storage_layer_contract.md` v0 §2.2 当前未列 `post_trade_reviews` / `daily_reviews` 两表。本 spec EXEC R1 完成后，由 storage spec owner 在 `INN-storage-review-tables` follow-up issue（属于 storage scope）加 §2.2.X review tables 段 + alembic migration `00XX_review_engine_tables.py`。本 spec 先在 R1 EXEC 用 `pytest-postgresql` ephemeral PG 跑 schema bootstrap (raw `CREATE TABLE`)，待 storage spec follow-up merge 后切换到正式 alembic-managed schema。

### 11.3 Cross-spec drift flag — Bias layer

`bias_layer_contract.md` v0.1 §6 prompts 路径未含 feedback block 注入。本 spec §9.7 / EXEC R3 同步落 bias 4 engine 的 prompt render 改造（不改业务公式 / 不改 ABC method 签名）。bias spec owner 可在 follow-up patch 把 `_render_feedback_block` 形态 mark 进 §6.X 让该改造合规化。

### 11.4 Cross-spec drift flag — CLI layer

`cli_layer_contract.md` v0 当前未有 `ict-trader review` subcommand。本 spec EXEC R4 提请 CLI spec owner 加：

- `ict-trader review post-trade <trade_id> [--force]` — 调 `ReviewEngine.run_post_trade_review`
- `ict-trader review daily <date> [--force]` — 调 `ReviewEngine.run_daily_review`
- `ict-trader review backfill --type {post-trade,daily} --range <start>..<end> [--force]`

本 spec EXEC R4 在 cli spec owner accept 前先在 `ict-trader admin review-*` 子命令落 (admin namespace 已存在)，随后 cli spec v0.1 PR 一起把 admin subcommand 提升为 main `review` subcommand。

### 11.5 Cross-spec drift flag — Notification layer

`notification_layer_contract.md` v0 §3.3 已锁 `daily_pnl_summary` event_kind producer = scheduler `daily_review` job。本 spec 增加 3 个新 event_kind：

- `daily_review_completed` — `urgency = info`；payload `{date, trade_count, daily_pnl, top_lesson_label}`
- `daily_review_failed` — `urgency = warning`；payload `{date, error_class, error_message}`
- `post_trade_review_failed` — `urgency = warning`；payload `{trade_id, error_class, error_message}`

`daily_pnl_summary` 与 `daily_review_completed` 不重复：前者 paper-run loop 实时发送（不依赖 review engine），后者 review engine 完成后发送（含 LLM 生成的 top_lesson_label 摘要）。本 spec EXEC R2 落 enqueue 调用；notification spec owner 可在 follow-up 把 3 个新 event_kind 加进 `urgency_routing` yaml 默认 entry。

### 11.6 Cross-spec drift flag — Scheduler layer

`scheduler_layer_contract.md` v0 §2.2 已锁 `daily_review` cron `0 16 * * *` ET / `weekly_review` cron `0 17 * * 5` ET + `PendingHandler` 占位。本 spec EXEC R2 替换占位为真实 handler；scheduler spec owner 不需改 spec（per scheduler spec §2.2 "一旦下游 engine ready ... 不需要 改 schedule.yaml"）。新增：`post_trade_review` 不走 scheduler cron（事件驱动 by `EngineEvent(kind="position_closed")`），不在 scheduler v0 v0 yaml 中。

---

## 12. INN-EXEC 切分 (4 sub-issue)

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW），按以下 4 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 12.1 R1：Review Engine core + TradeJournalRepo + 3 Report entity + CCR-0013 / CCR-0014 落地

写域：
- `src/ict_trader/review_engine/__init__.py` (新建)
- `src/ict_trader/review_engine/engine.py` (新建；`ReviewEngine` 8 method 实现 — `run_post_trade_review` + `run_daily_review` + `run_weekly_review` (stub) + 2 backfill + 3 私有)
- `src/ict_trader/review_engine/models.py` (新建；3 enum + 3 Report + 2 Metrics + `PostTradeReviewChain` + `DailyReviewChain` + `WeeklyTrackingDelta`)
- `src/ict_trader/review_engine/exceptions.py` (新建；`ReviewInputMissingError` / `ReviewInputStateError` / `ReviewPersistError` / `WeeklyReviewStubError`)
- `src/ict_trader/review_engine/prompts/post_trade_review_v0.md` (新建)
- `src/ict_trader/review_engine/prompts/daily_review_v0.md` (新建)
- `src/ict_trader/review_engine/prompts/weekly_review_v0.md` (新建；header-only stub)
- `src/ict_trader/storage/trade_journal_repo.py` (新建；`TradeJournalRepo` 7 method)
- `src/ict_trader/storage/models/review_tables.py` (新建；ORM declarative for `post_trade_reviews` + `daily_reviews`；R1 直接 `CREATE TABLE` via repo bootstrap，正式 alembic migration 走 §11.2 cross-spec drift flag follow-up)
- `src/ict_trader/trade_manager/models.py` (CCR-0013 patch — `TradeReview` 加 5 字段 + `LessonLabelTaxonomy v1` validator)
- `src/ict_trader/trade_manager/lifecycle.py` (`build_trade_review_skeleton` 默认 5 字段 None / [])
- `docs/m1/contracts.md` §7.2 (CCR-0013 同 PR 加 5 字段) / §7.3 / §7.4 / §7.5 (CCR-0014 同 PR 加 3 entity)
- `docs/m1/contract_change_requests.md` §17 / §18 (CCR-0013 / CCR-0014 入 Accepted 状态)
- `tests/unit/review_engine/` (新建)
- `tests/unit/storage/test_trade_journal_repo.py` (新建)
- `tests/integration/review_engine/` (新建；recorded LLM payload + pytest-postgresql)
- `tests/acceptance/review/` (新建)
- `pyproject.toml` (确认 `pytest-postgresql` 已存在；如缺，加 `pytest-postgresql>=5.0` 进 `dev` extra)

依赖：本 spec PR review/merge 后启动。

DoD：
- `pytest tests/unit/review_engine/ tests/unit/storage/test_trade_journal_repo.py tests/integration/review_engine/ tests/acceptance/review/` 全 pass。
- `mypy --strict src/ict_trader/review_engine src/ict_trader/storage/trade_journal_repo.py` pass。
- `ruff check src/ict_trader/review_engine src/ict_trader/storage/trade_journal_repo.py` pass。
- `tests/acceptance/` 既有 paper-sim fixture 不退化。
- recorded LLM payload acceptance：fixture trade chain (NQ unicorn 一笔 win + 一笔 SL) → `ReviewEngine.run_post_trade_review` → `PostTradeReviewReport` 输出 deterministic（除 `id` / `reviewed_at`）。
- harness verification report 写到 R1 完成 comment（per CLAUDE.md harness 范式）：unit pytest 数字 + mypy + ruff 输出 + behavioral harness scenarios。

CCR 触发条件 (R1)：
- 不允许 在 `ReviewEngine` 内绕过 `TradeJournalRepo` 直接走 SQLAlchemy raw query — 必须走 repo API。
- 不允许 在 `ReviewEngine` 内调 LLM 之外的外部 IO（除 `TradeJournalRepo`）。
- 不允许 修改 `MarketNarrative` / `TradingPlan` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` — 只读消费。

### 12.2 R2：Scheduler handler + Notification enqueue

写域：
- `src/ict_trader/scheduler/jobs/daily_review.py` (新建；替换 `PendingHandler`)
- `src/ict_trader/scheduler/jobs/weekly_review.py` (新建；替换 `PendingHandler` — v1 跑 stub return)
- `src/ict_trader/scheduler/jobs/__init__.py` (registry 加 wiring)
- `src/ict_trader/trade_manager/lifecycle.py` (在 `mark_position_closed` / `mark_position_cancelled` / `mark_position_invalidated` 后异步 emit `EngineEvent(kind="position_closed", ...)` 触发 review engine 调用 — 由 paper-run runner 通过 `engine_event_callback` 串接)
- `src/ict_trader/runner/post_trade_review_subscriber.py` (新建；订阅 `EngineEvent(kind="position_closed")` 调 `ReviewEngine.run_post_trade_review` — async fire-and-forget with task tracking)
- `src/ict_trader/notification/event_kinds.py` (加 3 个新 event_kind 常量)
- `tests/unit/scheduler/jobs/test_daily_review.py` / `test_weekly_review.py` (新建)
- `tests/unit/runner/test_post_trade_review_subscriber.py` (新建)
- `tests/integration/scheduler/test_daily_review_integration.py` (新建；docker timescaledb-ha + freezegun + scheduler restart recovery)

依赖：R1 review/merge 后启动。

DoD：scheduler `daily_review` cron 真实触发 `ReviewEngine.run_daily_review` 端到端；`engine_event_callback` 链路 trace 通过；3 个 event_kind enqueue 到 PG `notifications` 队列；harness verification 写到 R2 完成 comment。

### 12.3 R3：Bias engine `BiasFeedbackProvider` 注入 + bias 4 engine prompt 改造

写域：
- `src/ict_trader/review_engine/bias_feedback.py` (新建；`BiasFeedbackProvider` + `LessonLabelSummary` + `LessonLabelFrequency` + `BiasFeedbackConfig`)
- `src/ict_trader/bias_engine/daily.py` (改 prompt render — 加 `_render_feedback_block` + `bias_feedback_provider: BiasFeedbackProvider | None` 构造参数；不改 LLM 业务逻辑)
- `src/ict_trader/bias_engine/weekly.py` / `session.py` / `intraday.py` 同上 (3 engine 一并改；如 weekly / session / intraday EXEC 当前未 ready，由 bias engine EXEC owner 在 R3 之前 ready，否则只先 patch `daily.py` + spec 注 weekly / session / intraday 在 ready 后 follow-up)
- `tests/unit/review_engine/test_bias_feedback.py` (新建)
- `tests/integration/review_engine/test_phase11_feedback_loop.py` (新建；端到端：trade 写完 → daily_review 写完 → 下一日 daily_bias 调用 `BiasFeedbackProvider` → prompt 含 feedback_block；recorded LLM payload + fakeredis)

依赖：R1 + R2 review/merge 后启动。bias 4 engine R3 改造对 weekly / session / intraday R3 时机视该 engine 自身 ready 状态。

DoD：daily_bias prompt 真实包含 feedback_block（基于过去 7 日 lesson_labels 频次）；fail-open 验证（journal_repo down → daily_bias 仍产 narrative）；harness verification 写到 R3 完成 comment。

### 12.4 R4：CLI `review` subcommand + admin path

写域：
- `src/ict_trader/cli/admin/review_post_trade.py` (新建)
- `src/ict_trader/cli/admin/review_daily.py` (新建)
- `src/ict_trader/cli/admin/review_backfill.py` (新建)
- `src/ict_trader/cli/__main__.py` (admin subcommand registry 加 wiring)
- `tests/integration/cli/test_review_admin.py` (新建)

依赖：R1 review/merge 后启动（不依赖 R2 / R3）。

DoD：3 个 cli 命令本地 e2e 跑通（`pytest tests/integration/cli/test_review_admin.py` pass）；harness verification 写到 R4 完成 comment。

### 12.5 总并行图

```
R1 (engine + repo + 3 entity + CCR)
 ├── R2 (scheduler + notification + subscriber)        [需 R1 merge]
 ├── R3 (bias_feedback + 4 engine prompt patch)        [需 R1 + R2 merge]
 └── R4 (cli admin)                                    [需 R1 merge，不需 R2 / R3]
```

R2 / R3 / R4 不并行写同一文件；R1 完成后并行起 R2 + R4，R3 等 R2 (scheduler 已能 trigger daily_review) merge 再起。

---

## 13. Observability

### 13.1 Counter / Histogram / Gauge

| metric | type | labels | 说明 |
| --- | --- | --- | --- |
| `review_engine_run_total` | Counter | `{kind, outcome}` | `kind ∈ {post_trade, daily, weekly}`；`outcome ∈ {success, fail_input_missing, fail_input_state, fail_persist, llm_chain_exhausted, parse_error, idempotent_skip, overwrite, no_op}` |
| `review_engine_lesson_labels_total` | Counter | `{label, taxonomy_version}` | 累计 lesson_label 频次 |
| `review_engine_pnl_drift_total` | Counter | — | DailyReview 与 daily_pnl_state reconciliation drift 出现次数 |
| `review_engine_bias_feedback_fetch_total` | Counter | `{target_engine, outcome}` | `outcome ∈ {success, fail_open, fail_closed_error}` |
| `review_engine_run_latency_seconds` | Histogram | `{kind, outcome}` | end-to-end 时延 |
| `review_engine_llm_latency_seconds` | Histogram | `{kind, outcome}` | LLM call 段时延 |
| `review_engine_journal_lag_seconds` | Gauge | `{kind}` | 当前 anchor 距最后一条 PG row `inserted_at` 的差（detect persistence stall） |

### 13.2 Structlog event

| event | 触发点 | 字段 |
| --- | --- | --- |
| `review_engine.start` | 每个 `run_*` 入口 | `kind` / `target_id` / `correlation_id` / `dry_run` |
| `review_engine.metrics_computed` | `_compute_*` 完成 | `kind` / `metrics_summary` (含 outcome / pnl) / `correlation_id` |
| `review_engine.llm_call` | LLM call 完成（成功 / 失败） | `kind` / `provider` / `latency_ms` / `response_cache_hit` / `correlation_id` |
| `review_engine.persisted` | PG write 完成 | `kind` / `report_id` / `inserted` (bool, false=duplicate) / `correlation_id` |
| `review_engine.bias_feedback` | `BiasFeedbackProvider.get_lesson_label_summary` 完成 | `target_engine` / `anchor` / `window_days` / `sample_count` / `outcome` |

### 13.3 audit_log event_kind

per `storage_layer_contract.md` §2.2 `audit_log` 表，每次 `run_*` 写至少 1 条：

| stage | subject_kind | outcome | failure_reason 例 |
| --- | --- | --- | --- |
| `review` | `post_trade_review` | `pass` / `fail` / `info` | `llm_chain_exhausted` / `pnl_drift` / `parse_error` |
| `review` | `daily_review` | 同上 | 同上 + `weekly_tracking_delta_compute_fail` |
| `review` | `weekly_review` | `info` (v1 always) | `weekly_review_v0_pending` |
| `review` | `bias_feedback` | `pass` / `info` | `fetch_fail_open` |

---

## 14. Test 矩阵

### 14.1 Unit

- `_compute_post_trade_metrics`：8 个边界 case
  - perfect win (TP1 partial + TP2 fill)
  - SL hit clean
  - SL with manual widening (sl_widened_during_trade label triggered)
  - eod_force_close in profit
  - eod_force_close in loss
  - cancelled before fill
  - invalidated after risk reject
  - partial fill with non-trivial slippage
- `_compute_daily_metrics`：5 个边界
  - 0 trade day
  - 4 trade mixed (2 win 1 loss 1 cancelled)
  - bias=NEUTRAL 强行执行
  - daily_pnl reconciliation drift
  - 跨 session pnl breakdown 正确
- `TradeJournalRepo`：7 method × idempotency / fetch / range / lesson_label_summary 6 case
- `BiasFeedbackProvider`：summary aggregation 4 case (empty / single label / mixed / fail-open)
- `_render_review_prompt`：3 sop_step × prompt 渲染输出 deterministic 验证 (snapshot test)
- 全 fail-soft 路径 (LLM exhausted / parse fail / pnl_drift / bias_feedback fetch fail)

### 14.2 Property-based (hypothesis)

- `actual_rr` 公式 sign-correctness：buy direction + realized_pnl > 0 ⟹ actual_rr > 0；sell direction + realized_pnl > 0 ⟹ actual_rr > 0。
- `outcome` 不变量：`outcome=cancelled ⟹ realized_pnl=0` 全集校验。
- `setup_quality_score` 单调性：固定其他 component，提高 checklist_passed_items → score 单调升。
- `LessonLabelSummary` aggregation 正确性：手动构造 N 个 PostTradeReviewReport → summary.top_labels 频次降序 + 总和 = sample_count。

### 14.3 Integration

- scheduler `daily_review` cron 触发 `ReviewEngine.run_daily_review` → PG `daily_reviews` 写入 + `audit_log` `stage=review` 出现 + freezegun 跨 16:00 ET trigger
- restart recovery：scheduler 杀掉 → 16:30 重启 → `daily_review` job misfire grace 1800s 内补跑 → idempotency path （skip already-existing date）
- `engine_event_callback` 端到端：trade_manager `mark_position_closed` → emit event → `post_trade_review_subscriber` 订阅 → `ReviewEngine.run_post_trade_review` 调用 → PG `post_trade_reviews` 写入 + `notification` enqueue `daily_pnl_summary` (从既有 path) + new `post_trade_review_failed` 仅在失败路径触发
- bias engine 端到端：trade 写完 → daily_review 写完 → 第二日 `DailyBiasEngine.run` → prompt 含 feedback_block + `BiasFeedbackProvider` `outcome=success` metric +1

### 14.4 Acceptance (recorded LLM payload)

- `tests/acceptance/review/test_post_trade_acceptance.py`：fixture chain (Unicorn TP1+SL win) + recorded `post_trade_review` LLM payload → `PostTradeReviewReport` 输出 deterministic（除 `id` / `reviewed_at`）。
- `tests/acceptance/review/test_daily_acceptance.py`：fixture 3 trade + recorded `daily_review` LLM payload → `DailyReviewReport` deterministic。
- `tests/acceptance/review/test_weekly_stub_acceptance.py`：调 `run_weekly_review` 返回 `WeeklyReviewReport(no_op=True, no_op_reason="weekly_review_v0_pending_INN-trade-review-weekly", ...)`。

---

## 15. Config

### 15.1 `config/system.yaml review` 块（v1 锁）

```yaml
review:
  post_trade:
    model_tier: post_trade_review     # per llm_provider_contract.md §4.1 (existing)
    timeout_seconds: 30               # per post_trade_review.yaml performance.max_execution_time_seconds
    prompt_path: src/ict_trader/review_engine/prompts/post_trade_review_v0.md
  daily:
    model_tier: daily_review          # NEW; needs llm_provider_contract.md §4.1 routing add (cross-spec drift flag — llm spec owner follow-up adds 'daily_review' tier with sonnet 24h cache TTL)
    timeout_seconds: 60               # per daily_review.yaml performance.max_execution_time_seconds
    prompt_path: src/ict_trader/review_engine/prompts/daily_review_v0.md
  weekly:
    model_tier: weekly_review         # per llm_provider_contract.md §4.1 (existing)
    timeout_seconds: 120
    prompt_path: src/ict_trader/review_engine/prompts/weekly_review_v0.md
  feedback:
    enabled: true
    fail_open: true                   # bias engine 不阻塞 on feedback fetch fail
    top_n_labels: 5
    window_days_per_engine:
      daily_bias: 7
      session_bias: 7
      intraday_bias: 3
      weekly_bias: 30
  taxonomy_version: v1                # 写入 PostTradeReviewReport / DailyReviewReport
  engine_version: v1
```

### 15.2 `model_tier=daily_review` 新增 (cross-spec drift flag — LLM provider spec)

`llm_provider_contract.md` §4.1 表当前未含 `daily_review` tier；本 spec 提请 LLM spec owner 在 v0.2 加：

| caller intent | tier short name | TTL | 语义 |
| --- | --- | --- | --- |
| `daily_review` | `sonnet` | 24h | 日复盘 step 5 模式发现 |

`weekly_review` / `post_trade_review` 已存在不动。

R1 EXEC 同 PR patch `config/llm.yaml caching.ttl_seconds_per_tier` 加 `daily_review: 86400` 一行 + `LLMConfig.routing` 加 `daily_review: sonnet` 一行（不改 `LLMClient.complete` 业务逻辑，只是配置数据扩展）。

---

## 16. 已知未决项 (out-of-scope，defer to future issue)

1. **Weekly review 业务规则**：v1 stub；由 `INN-trade-review-weekly` 单独 follow-up（前提：先有 `knowledge/sops/review/weekly_review.yaml` SOP yaml 锁业务规则）。
2. **Setup-level / Execution-level review entity** (`SetupReview` / `ExecutionReview` / `PlanAdherence` / `Lesson`)：v1 不实现，per §1.2.4。如 analytics 层证明确实需要 per-setup 跨 trade 聚合 → 单独 CCR + 新 entity。
3. **Chart snapshot integration**：v1 always None；由 `INN-trade-review-screenshot` follow-up 落（需先选 screenshot service 技术栈）。
4. **PG vector embedding for narrative similarity**：v2.0+；走 storage spec `pgvector` defer list (per `storage_layer_contract.md` §2.3)。
5. **Lesson label auto-curation / SOP 自动修订建议**：v1 不做（违反 atom_minimalism）；监控由 monthly review 跑 SQL 手动看。
6. **Multi-LLM ensemble for review**：v1 单 LLM call (走 fallback chain 但不 ensemble)；引入需新 `model_tier="review_ensemble"` + cost 评估 + CCR。
7. **Streaming review output**：v1 同步完整 JSON；不做 streaming。
8. **CSV / JSON export tool**：v1 不提供；运维直接 SQL。
9. **Multi-instrument review**：v1 单 NQ；多 instrument 走 M2 charter Candidate-D。
10. **Backtest re-review tool ("用 v1.1 engine 把过去 trade 重 review 一遍")**：v1 不做；frozen 写入 + version 字段已支持 caller 自助跑 backfill (force=True)。
11. **历史 `TradeReview.lessons` (中文自然语言) → `lesson_labels` migration**：v1 默认 []；如需要 batch migration 单独 INN-EXEC + LLM batch run。
12. **Performance / 趋势分析 dashboard**：BI 层职责 (per `docs/m1/user_interface/bloomberg_console.md`)，不是 review engine 层。
13. **Review-driven 自动 entry model 启停**：v2.0+；v1 严格 atom_minimalism + "narrative is authority"。
14. **Phase 11+ 自动 prompt 调权**：v2.0+；v1 仅 lesson 摘要文本注入。
15. **Cache stampede 保护**：v1 review 一天最多调一次 `daily_review` LLM (cron 单触发 + cache 24h)，无并发同 prompt 场景；future 多 instrument / 多窗口再加。

---

## 17. 不变量 quick-reference (审 spec 时回查)

1. `ReviewEngine` 不写 setup / candidate / risk / order / execution / position / narrative / plan 任何字段，只读消费。
2. `ReviewEngine` 输出 frozen Pydantic v2 entity，`backfill_*(force=True)` 是唯一覆写路径。
3. `TradeReview` (M1 contract skeleton) ↔ `PostTradeReviewReport` (engine output) 1:1，via `trade_review_id`。
4. Phase 11+ feedback 是被动 read-only 接口；bias engine 不阻塞 on feedback fetch fail。
5. LLM step 失败 fail-soft (warnings + 空 reflection)，code-computed metrics 字段必须正常返回。
6. chain 输入缺失 fail-fast (`ReviewInputMissingError`)；不 persist 部分结果。
7. `lesson_labels` 严格 ⊆ `LessonLabelTaxonomy v1` 32 值；taxonomy bump 走 spec revision，不需 CCR。
8. `TradeJournalRepo` 7 method 是与 review_engine 之外模块的唯一 PG 接触面；engine 不直接走 SQLAlchemy raw query。
9. `daily_review` 当日 0 trade 不抛错，产 no_trade DailyReviewReport。
10. `weekly_review` v1 只跑 stub return path；不调 LLM、不 persist；schema 字段全锁待 v1.1 落业务。
11. SOP yaml 业务规则不动；prompt 是 SOP step 4 / step 5 的 LLM 导向化包装，不改 step 数 / 决策语义。
12. `engine_version` / `taxonomy_version` 双轨独立 bump，写入每条 Report row。
13. `ReviewEngine` 8 method 签名 v1 锁；新增 keyword-only optional 不需 CCR；其他签名 / Report 字段集合变更 → CCR。
14. Chain 内 entity reference (`trade_review_id` / `position_state_id` / `plan_id` / `narrative_id` / ...) 跨 entity 必须 resolvable；missing → `ReviewInputMissingError`。
15. audit_log 必填：每个 `run_*` 调用至少 1 条 row 写 `stage="review"`。
