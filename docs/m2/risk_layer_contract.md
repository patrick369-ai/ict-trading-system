# M2 Risk Manager v1 + dead_man_switch v0 Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Patrick 锁 "纪律预置 = 引擎出厂默认 1% / 3% / 1:2 RR"，per `instructions/SOUL.md` §⓪ 工程能力 + §⓪ 机械化信号识别原则 §4 "纪律预置")
- Dispatched by: Main Session Claude
- Issue: `INN-142` `[M2][LEAD][L3] Risk Manager v1 + dead_man_switch spec — sizing + daily loss + cooldown + multi-setup + 兜底强平`
- Source:
  - `docs/m1/contracts.md` §2.6 `RiskBudget` / §6.2 `TradeCandidate`（含 `confluence_score` 字段）/ §6.3 `RiskDecision` / §6.3.1 Sizing Algorithm（M2 minimum）/ §6.4 `OrderIntent` / §6.5 `ExecutionReport` / §6.5.2 Post-Fill Bar-Step Monitoring / §6.6 `PositionState` / §7.1.1 Post-Fill Position Transitions / §8 Forbidden Data Paths
  - `docs/m1/contract_change_requests.md`（CCR 治理基线，本 spec 仅起草 CCR draft，不私改 `contracts.md`）
  - `docs/bounded_contexts.md` §11 Risk / Order / Position
  - `docs/m2/confluence_layer_contract.md` §6.3 RiskDecision advisory（PR #85 `0ec9a5e`）/ §7 RiskDecision Consumer 行为 / §8 Multi-setup Same-bar Resource Competition / §8.6 Risk Manager v1 override 锁
  - `docs/m2/notification_layer_contract.md`（spec 形态参照；event_kind 锁 critical 路由）
  - `docs/m2/cli_layer_contract.md`（observability scrape 风格参照；`paper-run` daemon lifecycle）
  - `docs/m2/scheduler_layer_contract.md`（daily reset job lock — 06:00 ET 跨日 reset 锚点）
  - `docs/m2/storage_layer_contract.md`（`daily_pnl_state` / `loss_streak_state` 新表 schema 边界 — 本 spec 锁 shape，迁移由 storage spec follow-up CCR）
  - `instructions/SOUL.md` §⓪ 系统定位 "纪律预置 = 引擎出厂默认 1% / 3% / 1:2 RR"，§⓪ 机械化信号识别原则 §4 "纪律预置：风控参数是引擎出厂默认，不是每单现场商量"
  - `instructions/Project_Memory_and_Strategy.md` Decision 20 #8 "weekly/trailing DD 按建议 Phase 10 落地"，Part 5.4 风控默认值（`per_trade_risk_pct: 2.0` / `daily_loss_limit_pct: 25.0` 等 — 与 SOUL drift，本 spec §16.9 显式 flag）
  - `knowledge/conflicts.md` #040 "ARMED setup INVALIDATED 误触发"（passive limit-order 语义 — risk reject 不回写 setup invalidation；本 spec §1.3 / §9.3 锁定）
  - `src/ict_trader/risk_engine/evaluator.py`（v0 minimum policy，`evaluate_trade_candidate(...)` 现状 — read only baseline）
  - `src/ict_trader/risk_engine/models.py`（`RiskDecision` Pydantic v2 — read only baseline）
  - `src/ict_trader/dead_man_switch/__init__.py`（0 LOC stub，确认写域为空）
  - `src/ict_trader/execution_engine/post_fill_monitor.py`（SL/TP/EOD 触发链 — dead-man 与本模块互补）
  - `src/ict_trader/trade_manager/lifecycle.py`（`PositionState` 状态机 — dead-man `force_close` 需要走 `apply_execution_report_to_position_state` 而不是 `mark_position_closed` 直调）
- Investigation baseline: `0ec9a5e M2 INN-138 [LEAD] Confluence Engine v0 spec — 5 维评分 deciding layer (#85)`
- Current task time: 2026-05-06 17:55:30 CST / `2026-05-06T09:55:30Z`
- Status: Draft v1 for `INN-142`. Spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW，R1 + R2）/ `ict-qa-replay`（QA-replay，R3）。

Revision history:

- v1 (2026-05-06 17:55 CST)：初版 spec。锁定 v1 五件套 = position sizing v1 enforce + daily loss governor + consecutive loss cooldown + dead_man_switch v0（client-side 主动）+ multi-setup same-bar 资金竞争 policy（按 `confluence_score` 降序 + `max_concurrent_risk_pct` 上限）。出厂默认锁 SOUL `1% / 3% / 1:2 RR`（与 `config/risk_params.yaml` 现行 `2.0% / 25.0%` 显式 drift，本 spec §16.9 flag，由 Main Session Claude 在 R1 EXEC 落地时一并修正）。RiskDecision contract 字段不扩（只用 `notes` / `rejection_reasons` 既存字段；扩字段需求降级为 §17 CCR draft）。trailing SL **defer 到 v1.1**（`OrderIntent.metadata` CCR 未起草前 monitor 已 fail-closed，本 spec 不动）。broker-side heartbeat **defer 到 Stage C**（v0 仅 client-side polling；future broker 启用走 `BrokerAdapter` CCR）。spec §15 锁 INN-EXEC 三切分（R1 sizing + governor + cooldown + multi-setup policy + risk_engine 重构、R2 dead_man_switch impl + paper-sim integration、R3 acceptance + 状态机 / 触发链 regression）。spec §16 cross-spec drift flag list — `risk_params.yaml` ↔ SOUL drift / `contracts.md` §2.6 RiskBudget 字段是否扩 / `storage_layer_contract.md` 新增 `daily_pnl_state` + `loss_streak_state` 表 / `notification_layer_contract.md` 新增 `event_kind="dead_man_triggered"` / `scheduler_layer_contract.md` daily reset job / `confluence_layer_contract.md` §8.6 sort override 校验 — 不私改其他 spec，CCR 治理由 Main Session Claude。

---

本文是 Risk Manager v1 + dead_man_switch v0 跨 context contract — 把 "candidate 已具备 entry/SL/TP 算术 + confluence 已打分" 与 "OrderIntent ready 进入 paper-sim / future broker" 中间的 **风控强制层** 落成形：把 SOUL "1% per trade / 3% daily / 1:2 RR" 从 yaml 默认值升级为 *引擎出厂默认 + 强制 enforce* 的可计分、可拒绝、可冷静期触发、可兜底强平的 v1 Risk Manager。spec 不替代 `docs/m1/contracts.md`（domain contract owner 不在本 spec — `RiskDecision` / `RiskBudget` / `OrderIntent` / `ExecutionReport` 字段语义 §6.3 / §2.6 / §6.4 / §6.5 已锁，本 spec 仅锁 *谁在哪一步、按什么算法、读什么状态、写什么 RiskDecision / ExecutionReport*），不替代 `setup_engine` / `entry_engine` spec（Setup invalidation 走既有路径，per `conflicts.md` #040 — risk reject **不**回写 `Setup.state=INVALIDATED`），不替代 `confluence_layer_contract.md`（v0 advisory 行为本 spec §3.5 / §7 引用既存锁定，不替 confluence spec 锁阈值）。

Risk Manager 是 **safety / discipline layer** 而非 deciding layer — 它消费 evidence（candidate 已含的 entry/SL/TP/confluence_score + account_state + open_positions）+ governance state（daily_pnl / loss_streak / cooldown / dead_man_state），输出一个**对 candidate 是否能下单、按多少 size 下、是否触发兜底强平的强制裁决**；它不创造新 atom，不替 setup_engine 改变"是否成立"的判定，不替 confluence_engine 决定"是否值得交易的可解释打分"。它是 `entry_engine.candidates.build_*_trade_candidate` 输出 `TradeCandidate` 之后、`order_engine.build_order_intent` 进入 paper-sim 撮合之前的 **唯一硬闸**。SOUL "纪律预置" 在 Risk Manager 上的物理化：风控参数 = 引擎出厂默认（yaml + 代码双写防漂移）+ 机械化 enforce（每单算 sizing、每 close 算 daily PnL、每 streak 触发 cooldown、每 SL 失效触发 dead-man），不允许 "这一单破例放宽 risk"。

任何修改 `RiskEngine.evaluate()` / `DeadManSwitch.evaluate()` 接口签名或语义的变更必须先走 CCR；任何调整 `max_risk_pct_per_trade` / `max_daily_loss_pct` / `consecutive_loss_streak_threshold` / `cooldown_minutes` / `max_concurrent_risk_pct` / `dead_man_trigger_thresholds` 的 yaml-only 数值变更不需 CCR（落 `config/risk_params.yaml` 即可，但 `risk_engine_version` 需要按 §14 锁定的规则 bump）。新增 / 删除维度（从 5 件套变 4 件套 / 6 件套 — 例如把 weekly DD 加入 governor）必须 CCR + spec revision + 历史 RiskDecision 字段 frozen。

---

## 1. 范围与不变量

### 1.1 In-range（v1）

1. **Position sizing v1 强制 enforce**：`evaluate_trade_candidate` 把 `max_risk_pct_per_trade`（per `RiskBudget`）真正 drive 出 `position_size`，公式与 `contracts.md` §6.3.1 一致（`floor(account_equity * max_risk_pct_per_trade / 100 / (sl_distance_points * point_value))`）。v1 在公式之上叠加：（a）边界 `position_size = 0` → reject + `rejection_reasons` 显式标 `"position_size floored to 0"`；（b）`account_equity is None or <= 0` → `needs_review`（fail-closed，不静默用 default）；（c）`point_value` missing for 非-MNQ symbol → `needs_review`（CCR-0004 未 accept 前 caller 必须传 explicit point_value）；（d）rounding 用 `floor` 不是 `round`，避免超 risk budget。spec §3 详。
2. **Daily Loss Governor**：`max_daily_loss_pct: Decimal`（默认 `Decimal("3.0")` per SOUL）— 当日 realized PnL `<= -max_daily_loss_pct% * account_equity_at_session_open` 时，`AccountState.daily_loss_state = "breached"`，后续候选**全 reject** 直到下一交易日 06:00 ET reset（`scheduler_layer_contract.md` 锁 reset cron 锚点）。状态写入 PG `daily_pnl_state` 表（schema 由本 spec §4.3 锁 shape，迁移 PR 由 storage spec follow-up CCR；v1 R1 EXEC 不实施迁移，先 in-memory + 启动时从 `trade_history` / `closed PositionState.realized_pnl` 重算补偿）。spec §4 详。
3. **Consecutive Loss Cooldown**：`consecutive_loss_streak_threshold: int`（默认 `3` per `risk_params.yaml` 现行 + SOUL "纪律预置"）+ `cooldown_minutes: int`（默认 `60` per `risk_params.yaml` 现行）— 累计 `>= 3` 笔 realized loss（连续，未被任何 win 中断）→ `AccountState.cooldown_state = "active"`，后续候选**全 reject** 直到 `cooldown_until_at <= now`。状态写入 PG `loss_streak_state` 表（shape 由本 spec §5.7 锁；持久化由 storage spec follow-up CCR；v1 R1 先 in-memory + 启动时重算）。spec §5 详。
4. **dead_man_switch v0 客户端主动**：`DeadManSwitch.evaluate(daemon_state, open_positions, last_heartbeat_at, ...)` async pure function，由 `paper-run` daemon 主循环每 tick（默认 `health_check_interval_seconds=15`）调用一次。触发条件 5 类（per LEAD lock — 本 spec §6.2 详）：（a）SL price 越界（live tick 越过 SL 但 monitor 没能 fire — paper-sim 路径 v0 不会发生，broker stage C 才适用，v0 spec 留 placeholder）；（b）`OrderIntent.quantity` 与对应 `RiskDecision.position_size` 不一致（`evaluate_trade_candidate` 之后 quantity 被覆写）；（c）daemon `last_heartbeat_at` 距 now `> heartbeat_dead_after_seconds`（默认 `120s`）；（d）scheduler tick 卡住 `> scheduler_stuck_threshold_seconds`（默认 `180s`）；（e）PG 连接断 `> pg_dead_after_seconds`（默认 `60s`，重连失败累计）。触发后调 `force_close_all_positions(reason: str) -> list[ExecutionReport]`，每个 `open` / `partial` position 走 `PostFillBarStepMonitor` 同样的 paper-sim exit fill 路径生成 exit phase `ExecutionReport`（reason 不在 §6.5.2 既有枚举里 — 本 spec §17 CCR draft 提议新增 `ExecutionExitReason.dead_man_triggered`）。spec §6 详。
5. **Multi-setup Same-bar Resource Competition v1 policy**：`confluence_layer_contract.md` §8.2 已锁 "按 `confluence_score` 降序排序送 risk"。本 spec **不**修改排序（confluence v0 owns sort），但**新增**资金上限校验：`max_concurrent_risk_pct: Decimal`（默认 `Decimal("5.0")` per LEAD lock — 5 倍单笔 risk = 5% 总浮动暴露上限），当 `sum(approved_position_size_i * sl_distance_i * point_value_i) + new_candidate_max_loss > max_concurrent_risk_pct * account_equity` 时，new candidate 按 sort 顺序被 reject + `rejection_reasons=["max_concurrent_risk_pct exceeded"]`。spec §7 详。
6. **RiskEngine.evaluate() v1 API**：`async def evaluate(candidate, snapshot, account_state, current_open_positions) -> RiskDecision`。v0 同步 `evaluate_trade_candidate` 保留向后兼容（`risk_engine.evaluator.evaluate_trade_candidate` 不删，但 internally delegate to v1 path 在 R1 EXEC 完成 — caller migration 由 `paper-run` daemon 在 R1 EXEC 同 PR 完成）。`AccountState` 是新 dataclass（本 spec §10.2 锁 shape — `account_equity / account_currency / daily_loss_state / daily_loss_pct_realized / consecutive_loss_streak / cooldown_state / cooldown_until_at / dead_man_state / last_session_open_equity`）。spec §10 详。
7. **Failure semantics**：account_equity 异常 / point_value 不可得 / sl_distance <= 0 → `needs_review`（不 silent 默认值，不 reject — needs_review 让 ops 可看到 + 介入）；governance state 读 PG 失败（degraded）→ fail-closed reject + `rejection_reasons=["governance state unavailable"]`，不"乐观"放行；dead_man 触发 → `force_close_all_positions` 之后**所有**新候选 reject 直到 `dead_man_state="cleared"`（人工或重启 daemon 后 health-check 通过）。spec §9 详。
8. **Test 矩阵**：unit（sizing 公式 boundary：account_equity ∈ {0, 100, 100000, big}、sl_distance ∈ {0, 1, 100, big}、point_value ∈ {0, 2, 20}、size 上下边界）+ property-based（hypothesis：sizing 永远不超 max_risk、daily PnL 累加单调性、cooldown reset 边界）+ integration（multi-setup 同 bar resource competition + cooldown 状态机 + dead-man 触发链端到端）+ acceptance（M1 fixture 风格回放 ≥10 个历史 candidate 验证 v1 reject distribution 合理）。spec §12 详。
9. **Observability**：Prometheus metrics — `risk_decision_outcome_total{symbol,outcome}`（counter）+ `daily_loss_pct_current{symbol}`（gauge）+ `consecutive_loss_streak{symbol}`（gauge）+ `dead_man_triggered_total{reason}`（counter）+ `position_size_distribution{symbol,setup_model}`（histogram）+ `cooldown_active_minutes_remaining{symbol}`（gauge）。spec §13 详。
10. **Versioning**：`risk_engine_version: str` 写进 `RiskDecision.notes`（既存字段，无 contract 变更）— v1 锁 `"v1.0"`；公式 / 五件套集合 / 状态机变更必须 bump（`v1.1` / `v2.0`）；权重 / 默认值 yaml override 不 bump（运行时 tunable，但 reset 需要重启 daemon 或 hot-reload — v1 R1 决定 hot-reload 边界）。spec §14 详。
11. **CCR-free 增量空间**：调整 `config/risk_params.yaml` 默认值（`max_risk_pct_per_trade` / `max_daily_loss_pct` / `streak_threshold` / `cooldown_minutes` / `max_concurrent_risk_pct` / `dead_man_*` 阈值）不需 CCR；新增 metric label（如 `regime`）不需 CCR；新增 `RiskDecision.notes` 写入字段不需 CCR；`AccountState` 新增 keyword-only optional 字段（如 `weekly_loss_pct: Decimal | None = None` 留 v1.1 用）不需 CCR。

### 1.2 Out-of-range（v1 不做，需要后续 CCR / issue 推进）

1. **Trailing SL**：`contracts.md` §6.5.2.2 / `post_fill_monitor.py` 已 `trailing_active=True → fail-closed`；`OrderIntent.metadata` 新增 `trailing_policy` 字段需 CCR。本 spec **defer 到 v1.1**，risk_engine v1 不计算 / 不写 trailing 价。**rationale**：trailing 是 deciding layer 行为（"什么时候把 SL 推到 BE / 锁利"），不是 safety layer 行为；先把五件套 enforce 完，再讨论 trailing 的 deciding 公式。
2. **Broker-side dead-man heartbeat (Stage C)**：`BrokerAdapter` v0 fake → Tradovate live 切换在 ADR-001 Stage C；broker-side heartbeat（broker 在 N min 收不到 client heartbeat 自动 cancel all）走 broker spec CCR。本 spec v0 仅 client-side（client 主动平仓 paper-sim positions）。
3. **Live broker risk reconciliation**：`BrokerAdapter.fetch_account_snapshot()` 拉真实 `account_equity` / `realized_pnl` / `open_positions` 与 client 端 `AccountState` 对账；live 路径上 dead-man 必须是 broker authoritative，不是 client cache。**defer 到 Stage C** 与 broker spec 联合 CCR。
4. **Weekly / Monthly Drawdown Limits**：Patrick Decision 20 #8 "weekly/trailing DD 按建议 Phase 10 落地" — 本 spec v1 **仅锁 daily**；weekly / monthly DD 留 v1.1（一旦 daily governor 跑稳即可加）。
5. **Per-instrument / per-setup risk override**：v1 单一 `max_risk_pct_per_trade` 适用 all symbols / all setup_models；MNQ / NQ / 金属 / Unicorn vs OTE 差异化 risk 留 v1.1（典型："Unicorn 0.75% / OTE 1.25%"）。差异化需要 `RiskBudget` per-key 扩字段 → CCR。
6. **Multi-account / multi-strategy budget split**：v1 单账户单策略；多账户（prop firm + 自营）/ 多策略（ICT main + experimental）budget split 留 v2.0。
7. **Time-of-day / session-aware risk reduction**：v1 不在某 session（如 Asia low-vol）自动降 size / 拒单；需要 `time_engine/` 落地 + CCR。
8. **`RiskDecision.status="needs_review"` 工作流**：v1 写 `needs_review` 但**不**为 ops 提供恢复路径（"ops 看到后手动 approve 重发候选"）；v1 `needs_review` 视为 reject 等价 — 不下单，audit_log 留痕，由 retro 阶段人工分析。Workflow 自动化留 v1.1 / future ops UI。
9. **Risk explanation LLM 内嵌**：v1 不调 LLM 写 reject reason 自然语言版；`rejection_reasons` 是 enum-like 字符串列表（机器可解析）。LLM 内嵌（"用 Claude 把 reject reason 翻成 Patrick-readable 一句话"）留 v1.1，需 CCR + `llm_provider_contract.md` 配套。
10. **A/B testing harness for risk param tuning**：v1 不内嵌"半开 50% 候选用 1.5%、半开用 1%" online A/B 框架；权重调整走 yaml + 重启 daemon。Online A/B 留未来 ops tool。
11. **Confluence-driven risk gating（threshold-based reject）**：`confluence_layer_contract.md` §7.3 v1 演进留给"`confluence_score < threshold → reject`"；本 spec v1 **保留 advisory 行为**（`confluence_score` 写入 `RiskDecision.notes`，不参与 reject 判定）。Gating 是产品决策（"低分 setup 不交易"）— LEAD 评估：v1.1 与 confluence v1 spec revision 联合落地，本 spec 不替 confluence spec 锁阈值。spec §3.5 / §7 详。
12. **Cross-engine risk-confluence-bias 联合评分**：v1 不做 "confluence_score × bias_confidence × risk_size 联合调权"；`max_risk_pct_per_trade` 是 fixed yaml + 动态 daily_loss / cooldown reduce，不被 confluence / bias 反向 boost / shrink。
13. **Risk audit trail dedicated PG table**：`audit_log` 通用表 v0 已记 `stage="risk"`，per `storage_layer_contract.md`；本 spec v1 不新增 `risk_decision_log` 专表，复用 `audit_log` + structlog。专表留 v1.1（如果分析需求复杂到 audit_log JSON 不够用）。
14. **Backtest re-evaluate tool**：v1 不提供"用新 risk_engine_version 把历史 candidate 重打一遍"的工具；历史 RiskDecision 一旦写入 frozen（per `RiskDecision` model_config `frozen=True`）。版本对比由分析脚本临时跑（不在 spec scope）。
15. **Active position SL adjust by risk re-eval**：v1 不"已 open position 在 daily_loss 接近上限时把 SL 收紧锁利"；现有 SL 来自 `OrderIntent.stop_price` frozen，post-fill 走 `PostFillBarStepMonitor`。Active adjust 留 v1.1，需要 `OrderIntent.metadata` CCR。
16. **`force_close_all_positions` 选择性平仓**：v1 dead-man 触发后**强制全平**，不区分 "符合纪律的仓 vs 异常仓"；选择性留 v1.1（典型："只平 broker 接断时新建的仓"）。
17. **`RiskBudget` per-session override**（"London + NY AM 1%、Asia 0.5%"）：留 v1.1，需要 `RiskBudget` 结构扩字段 → CCR。
18. **Dynamic equity tracking from broker live snapshot**：v1 `account_equity` 由 caller 显式传入（`paper-run` daemon 启动时配置 + 持仓盈亏由 closed `PositionState.realized_pnl` 累加更新）；live broker snapshot 拉法留 Stage C。

### 1.3 不变量

1. **Safety / discipline layer，不是 deciding layer**：Risk Manager 的输出**对 candidate 是否能下单、按多少 size 下、是否触发兜底强平的强制裁决**；它**不**改 `Setup.state` / `SetupDecision.status`（per `conflicts.md` #040 — risk reject ≠ setup invalidate）、**不**改 `TradeCandidate.confluence_score`、**不**写新 `MarketStructureEvent`、**不**生成新 atom、**不**调 confluence engine 重打分、**不**改 paper-sim entry 撮合公式。
2. **Decision #21 物理化（per `Project_Memory_and_Strategy.md`）**：识别 / 质量分离铁则 — Risk 不替 detector 改"是否成立"，不替 setup 改"是否 emit"，不替 confluence 改"是否值得交易"；Risk 只做"在已成立 + 已打分基础上，机械执行 1% / 3% / 1:2 RR / streak cooldown / dead-man 五件套"。
3. **永不返回违反单笔风险预算的 `position_size`**：`floor` rounding 保证 `position_size * sl_distance_points * point_value <= max_loss_amount` 严格成立（property test 必须验证）；上溢 / 类型异常 → fail-closed `needs_review`，永不 silent fall-back 到默认 size。
4. **None / 0 / fail-closed 三态语义统一**：`status="approved"` 必含 `position_size > 0` + `account_risk_pct > 0` + `max_loss_amount > 0`；`status="rejected"` 必含 `rejection_reasons` 至少一条；`status="needs_review"` 必含 `rejection_reasons` 一条 + `notes` 一条解释（per `RiskDecision._validate_status_payload` 现有 model_validator）。`position_size = 0` **永不**写入 `approved` 决策；caller 看到 `approved` 必能信 `position_size > 0`。
5. **Frozen RiskDecision 一旦写入不变**：`RiskDecision` 在 candidate evaluation 时写入即 frozen（per `RiskDecision` model_config `frozen=True`）；后续 governance state 变化（streak 累加 / cooldown 触发 / dead-man fire）**不**回写已存 RiskDecision。新一根 bar / 新候选评估时读最新 governance state。
6. **`RiskDecision.status != "approved"` 不得生成 `OrderIntent.status in {"ready", "submitted"}`**（per `contracts.md` §6.4 / §6.5 现行铁则；本 spec 引用，不替 contracts.md 锁）。
7. **risk reject **不**回写 `Setup.state=INVALIDATED`**（per `conflicts.md` #040）。Setup 失效语义是 setup_engine 自己治理（passive limit-order 语义 + bias-flip），与 risk 拒绝独立。
8. **dead-man 强平产 `intent_phase="exit"` ExecutionReport**：走 `PostFillBarStepMonitor` 既有 exit phase 路径（per `contracts.md` §6.5.2.2）；新增 `ExecutionExitReason.dead_man_triggered` 由 §17 CCR 起草。在 CCR accept 之前，v0 R2 EXEC 临时复用 `eod_force_close` reason + `notes` 标 `dead_man_triggered=True`，保证 schema 不破。CCR accept 后 R2 EXEC follow-up PR 切换到正式枚举值。
9. **No detector / engine private structure**：Risk Engine **不**读 detector 内部私有结构（`_swings.py` / `_fvg_internal.py` / `pda_engine` 私有 dataclass）/ confluence engine 私有 weight cache / setup_engine 私有 state；只读 contract-level entity（`TradeCandidate` / `MarketStateSnapshot` / `RiskBudget` / `AccountState` / `PositionState` / `OrderIntent` / `ExecutionReport`）。
10. **Determinism**：相同输入（candidate + account_state + open_positions） → 相同输出。`decided_at` 是观测字段，不参与公式；replay 时 `decided_at` 由 caller 传 deterministic timestamp（同 `snapshot.as_of` 即可）。
11. **No write-back to setup / candidate / snapshot**：Risk Engine **不写**任何回 `MarketStateSnapshot` / `Setup` / `SetupDecision` / `TradeCandidate`；输出只有 `RiskDecision` 一个值对象 + `force_close_all_positions` 写 `ExecutionReport`（dead-man only）。
12. **Caller transparency**：调 `RiskEngine.evaluate()` 不要求 caller 知道 5 件套公式 / 阈值 / 状态机；engine 是"黑盒安全闸"，输入 4 个标准 entity → 输出 1 个 RiskDecision；公式 / 阈值升级不要求 caller 改代码。
13. **No backwards-incompatible signature changes without CCR**：`RiskEngine.evaluate(candidate, snapshot, account_state, current_open_positions) -> RiskDecision` 签名 v1 锁定；新增 keyword-only optional 参数（如 `correlation_id: str | None = None`）不需 CCR；新增 / 删除 positional 参数 / 新增 required keyword 参数 → CCR。
14. **`config/risk_params.yaml` 是 source of truth for default values**：v1 R1 EXEC 必须重写 `risk_params.yaml` shape 与本 spec §11 锁定一致；与 SOUL 默认值（1% / 3%）严格对齐；与 `instructions/Project_Memory_and_Strategy.md` Part 5.4 当前 `2.0% / 25.0%` 显式 drift（drift 是历史遗留，本 spec 一并修正 — 见 §16.9）。
15. **`risk_engine_version` 写入 ledger**：每个 RiskDecision 的 `notes` 字段必有一条 `risk_engine_version=<value>`（schema-stable string，e.g. `"v1.0"`）— 用于 ledger 回溯；版本 bump 规则见 §14。
16. **ICT canonical 操作语义对齐**：本 spec 的 cooldown / dead-man 设计**不与** `conflicts.md` #040 ARMED setup passive limit-order 语义冲突 — risk reject 是 *候选拒绝*，不是 *已挂单 invalidate*；cooldown 期间不发新候选，已 ARMED setup 走 `setup_engine` 自己的 lifecycle（fill 或 expire），cooldown 不强制 invalidate ARMED；dead-man 触发**仅强平 open / partial 持仓**（per `PositionState.status in {"open", "partial"}`），**不**强 invalidate ARMED setup（ARMED → 等 expire 或 bias-flip，per #040）。

---

## 2. RiskBudget v1 + AccountState 输入扩展

### 2.1 现状 `RiskBudget`（per `contracts.md` §2.6，引用不改）

```text
RiskBudget
  max_risk_pct_per_trade: Decimal
  max_daily_loss_pct: Decimal | None
  max_open_positions: int
  allow_new_positions: bool
```

`allow_new_positions=False` 时，Trading Flow 必须在生成 `TradeCandidate` 后由 risk layer 拒绝，不能绕过 risk 直接提交订单。

### 2.2 v1 不扩 `RiskBudget` contract — 由 `AccountState` 承担动态状态

**Trade-off 决策（LEAD 自定）**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 扩 `RiskBudget` 加 `consecutive_loss_streak_threshold` / `cooldown_minutes` / `max_concurrent_risk_pct` / `dead_man_*` | 字段集中，caller 一处传齐 | 改 `contracts.md` §2.6 → CCR；`RiskBudget` 是 *static policy*，不该塞动态参数 |
| B. 扩 `AccountState` 新对象（v1 选） | `RiskBudget` 保持 *static* 语义；动态 governance state 在 `AccountState`；v1 caller 传 2 个对象（policy + state）符合 governance / state 分层 | caller 多传一个对象；schema migration 由 R1 EXEC 一次落地 |
| C. 内嵌 `RiskEngine` 私有 state（DB/Redis 自取） | caller 最简 | engine 失去 stateless 特性；replay determinism 受损（DB 状态变 → 同输入异输出） |

**结论**：v1 走 B（扩 `AccountState`）。理由：
- `RiskBudget` 是 *policy*（"我每笔最多冒 1%"），`AccountState` 是 *state*（"我今天已亏 2.4%"）— 分层清晰，replay 时 caller 传同一个 `AccountState` 输入即可保证 determinism。
- `contracts.md` §2.6 不动 — CCR 可以零提（"`RiskBudget` 字段集合在 v1 仍是 4 个"）；`AccountState` 是 risk_engine package 内部 dataclass（`risk_engine.models.AccountState`），不入 `contracts.md` core。
- 如果 future v1.1 / v2 真要把 `consecutive_loss_streak_threshold` / `cooldown_minutes` 上升到 contract 级（multi-strategy 共享 policy），再走 CCR 扩 `RiskBudget`。

`RiskBudget.max_daily_loss_pct` 字段已存（v0 spec 已锁），v1 直接消费；不重命名为 `max_daily_loss_pct` 或新建字段。

### 2.3 `AccountState` shape（v1 锁，risk_engine package 内部）

```python
# src/ict_trader/risk_engine/models.py（v1 R1 EXEC 新增）
class AccountState(BaseModel):
    """Static + dynamic account state at evaluation time.

    Caller responsibility:
      - account_equity: live broker pull (Stage C) or paper-run config + closed PnL累加.
      - daily_loss_pct_realized: 当前会计日内已 realized PnL pct (negative when loss).
      - consecutive_loss_streak: 连续亏损笔数 (0 when no streak / win 中断).
      - cooldown_state / cooldown_until_at: 冷静期状态机 by §5.
      - dead_man_state: dead-man 状态 by §6.
      - last_session_open_equity: 当日 06:00 ET 开仓时 equity (governor reset 锚点).
    """
    model_config = ConfigDict(frozen=True)

    account_equity: Decimal
    account_currency: str = "USD"
    point_value: Decimal | None = None  # caller 不传 → engine 用 RiskBudget 默认 / fail-closed

    daily_loss_state: DailyLossState  # enum: "ok" | "breached"
    daily_loss_pct_realized: Decimal  # signed; negative on loss
    last_session_open_equity: Decimal  # 06:00 ET reset 锚

    consecutive_loss_streak: int
    cooldown_state: CooldownState  # enum: "inactive" | "active"
    cooldown_until_at: datetime | None

    dead_man_state: DeadManState  # enum: "ok" | "armed" | "fired" | "cleared"
    dead_man_last_check_at: datetime
    dead_man_last_reason: str | None

    open_positions_count: int  # 与 `current_open_positions` list 长度一致 (caller 校验)
    current_concurrent_risk_amount: Decimal  # 当前 open / partial 仓位 max_loss 累加
```

`AccountState` 是 frozen Pydantic v2，`RiskEngine.evaluate()` 不写回；caller (paper-run daemon / replay loop) 在每个 evaluate 调用前刷一份新实例。

### 2.4 不私改 `contracts.md`

`AccountState` **不**进 `docs/m1/contracts.md` core（保持 contracts.md 的 *跨 context entity* 性质 — `AccountState` 是 risk_engine 内部 state object，不被 setup_engine / order_engine / execution_engine 直接消费）。
- 如未来需要 `bounded_contexts.md` §11 显式列出 `AccountState`，由本 spec PR 同 commit 加一段引用即可（不需 CCR）。
- 如 v2 把 `AccountState` 上升到 contract 级（broker / paper-sim 共享）→ CCR。

---

## 3. Position Sizing 算法 v1

### 3.1 公式复述（per `contracts.md` §6.3.1，本 spec 不替 contracts.md 锁）

```text
max_loss_amount     = account_equity * (max_risk_pct_per_trade / 100)
sl_distance_points  = abs(entry_price - stop_price)        # = TradeCandidate.risk_per_unit
sl_dollar_per_unit  = sl_distance_points * point_value     # account currency at risk per 1 contract
position_size       = floor(max_loss_amount / sl_dollar_per_unit)   # integer contracts, ≥ 0
```

铁则（与 contracts.md §6.3.1 一字不差）：
- `position_size` 必须是 **integer contracts**（`floor`），不是点数 / ratio / dollar amount。
- 计算必须乘 `point_value`（账户货币 per point per contract）；不乘 = 数学错误。
- `position_size = 0` → `RiskDecision.status = "rejected"`，`rejection_reasons` 含 `"position_size floored to 0"`。
- `point_value` 由调用方显式提供（`InstrumentMetadata` registry 由 `CCR-0004` 治理）；CCR 未 accept 前 evaluator 接受 caller 传入或回落到内置 default（MNQ `Decimal("2")`）。
- `max_loss_amount` 字段为 account-currency 美元数；不是 ratio / not pct。

### 3.2 v1 在公式之上的 enforcement

v1 R1 EXEC 实施时**必须**叠加以下边界检查（在 v0 `evaluate_trade_candidate` 现行 `account_equity / point_value` 检查之上）：

#### 3.2.1 输入 fail-closed 顺序（v1 锁，按优先级降序）

1. `risk_budget.allow_new_positions == False` → `rejected`，`rejection_reasons=["risk_budget.allow_new_positions is false"]`。
2. `risk_budget.max_open_positions <= 0` → `rejected`，`rejection_reasons=["risk_budget.max_open_positions is zero"]`。
3. `account_state.open_positions_count >= risk_budget.max_open_positions` → `rejected`，`rejection_reasons=["max_open_positions reached"]`。
4. `risk_budget.max_risk_pct_per_trade <= 0` → `rejected`，`rejection_reasons=["max_risk_pct_per_trade must be positive"]`。
5. **Daily loss governor**（§4）：`account_state.daily_loss_state == "breached"` → `rejected`，`rejection_reasons=["max_daily_loss_pct reached"]`。
6. **Consecutive loss cooldown**（§5）：`account_state.cooldown_state == "active"` AND `account_state.cooldown_until_at > now` → `rejected`，`rejection_reasons=["consecutive_loss_cooldown active"]`。
7. **dead_man state**（§6）：`account_state.dead_man_state in {"armed", "fired"}` → `rejected`，`rejection_reasons=["dead_man_state == <state>"]`。
8. `candidate.risk_per_unit <= 0` → `rejected`，`rejection_reasons=["candidate stop distance must be positive"]`。
9. `account_state.account_equity is None or <= 0` → `needs_review`，`rejection_reasons=["account_equity missing or non-positive"]` + `notes=["caller must supply positive equity (paper-run config or broker pull)"]`。
10. `effective_point_value <= 0`（after default 回落） → `needs_review`，`rejection_reasons=["point_value must be positive"]`。
11. **Multi-setup concurrent budget**（§7）：`account_state.current_concurrent_risk_amount + candidate_max_loss > max_concurrent_risk_pct * account_equity` → `rejected`，`rejection_reasons=["max_concurrent_risk_pct exceeded"]`。
12. 计算 sizing；`position_size <= 0` → `rejected`，`rejection_reasons=["position_size floored to 0 — risk budget too small for this SL distance"]`。
13. 否则 → `approved`，`position_size > 0` + `max_loss_amount > 0` + `account_risk_pct > 0` 全部填充。

注：1-7 是 *governance reject*（不算 sizing），8-12 是 *sizing fail-closed*。`needs_review` 只用于 9-10（input validity），不用于 11-12（policy violation）— policy 违反就是 reject，不让 ops 重发。

#### 3.2.2 Rounding 规则锁

`position_size` 用 `Decimal.quantize(Decimal("1"), rounding=ROUND_FLOOR)`（per v0 evaluator.py 现行实现）。**禁止** `ROUND_HALF_UP` / `ROUND_HALF_EVEN` / `int(...)` 转换 — `floor` 确保 `position_size * sl_dollar_per_unit <= max_loss_amount` 严格成立（property test 必须验证）。

边界：
- `max_loss_amount = 100`，`sl_dollar_per_unit = 30` → `raw_size = 3.333...` → `position_size = 3`；`actual_risk = 3 * 30 = 90 < 100` ✓。
- `max_loss_amount = 100`，`sl_dollar_per_unit = 100` → `raw_size = 1.0` → `position_size = 1`；`actual_risk = 100 = 100` ✓。
- `max_loss_amount = 100`，`sl_dollar_per_unit = 101` → `raw_size = 0.99` → `position_size = 0` → reject。
- `max_loss_amount = 99.99`，`sl_dollar_per_unit = 100` → `raw_size = 0.999` → `position_size = 0` → reject（不 round up to 1）。

### 3.3 Worked example — happy path (v1 SOUL default)

输入：
- `RiskBudget`: `max_risk_pct_per_trade=Decimal("1.0")`, `max_daily_loss_pct=Decimal("3.0")`, `max_open_positions=2`, `allow_new_positions=True`.
- `AccountState`: `account_equity=Decimal("100000")`, `account_currency="USD"`, `point_value=None`（→ default MNQ `Decimal("2")`），`daily_loss_state="ok"`, `daily_loss_pct_realized=Decimal("0")`, `consecutive_loss_streak=0`, `cooldown_state="inactive"`, `dead_man_state="ok"`, `open_positions_count=0`, `current_concurrent_risk_amount=Decimal("0")`.
- `TradeCandidate`: `entry_price=Decimal("18000")`, `stop_price=Decimal("17985")`, `risk_per_unit=Decimal("15")`, `target_prices=[Decimal("18030"), Decimal("18045")]`.

公式：
- `max_loss_amount = 100000 * 1.0 / 100 = 1000`
- `sl_distance_points = 15`
- `sl_dollar_per_unit = 15 * 2 = 30`
- `raw_size = 1000 / 30 = 33.333...`
- `position_size = floor(33.333) = 33`

输出 `RiskDecision`：
- `status="approved"`
- `position_size=Decimal("33")`
- `max_loss_amount=Decimal("1000")`
- `account_risk_pct=Decimal("1.0")`
- `notes=["risk_engine_version=v1.0", "point_value defaulted to MNQ Decimal('2'); pass explicit value for non-MNQ instruments (CCR-0004 pending)", "confluence_score=Decimal('0.78')"]`（confluence advisory note，仅在 candidate.confluence_score is not None 时写）

校验：`33 * 30 = 990 <= 1000` ✓（不超 budget，floor 留 $10 安全垫）。

### 3.4 Worked example — boundary cases

#### 3.4.1 SL 太宽 → size=0 reject

- `RiskBudget.max_risk_pct_per_trade=1.0`, `account_equity=10000`（小账户）
- `risk_per_unit=Decimal("250")`（250 点宽 SL）, `point_value=Decimal("2")`
- `max_loss_amount = 10000 * 1.0 / 100 = 100`
- `sl_dollar_per_unit = 250 * 2 = 500`
- `raw_size = 100 / 500 = 0.2`
- `position_size = floor(0.2) = 0` → reject。

输出：`status="rejected"`, `rejection_reasons=["position_size floored to 0 — risk budget too small for this SL distance"]`, `account_risk_pct=Decimal("1.0")`, `position_size=None`, `max_loss_amount=None`。

#### 3.4.2 account_equity 缺失 → needs_review

- `account_state.account_equity=None`
- 公式不算，直接走 §3.2.1 step 9 → `status="needs_review"`, `rejection_reasons=["account_equity missing or non-positive"]`, `notes=["risk_engine_version=v1.0", "caller must supply positive equity (paper-run config or broker pull)"]`。

#### 3.4.3 point_value 错误 → needs_review

- `account_state.point_value=Decimal("0")`（caller 显式传 0）
- 走 §3.2.1 step 10 → `status="needs_review"`, `rejection_reasons=["point_value must be positive"]`。

#### 3.4.4 SL = entry → distance=0 reject

- `entry_price=Decimal("18000")`, `stop_price=Decimal("18000")`, `risk_per_unit=Decimal("0")`
- 走 §3.2.1 step 8 → `status="rejected"`, `rejection_reasons=["candidate stop distance must be positive"]`。

#### 3.4.5 Big NQ trader override

- `account_state.point_value=Decimal("20")`（caller 显式传，big NQ）
- `risk_per_unit=Decimal("15")`, `account_equity=100000`, `max_risk_pct_per_trade=1.0`
- `max_loss_amount = 1000`
- `sl_dollar_per_unit = 15 * 20 = 300`
- `position_size = floor(1000 / 300) = 3`
- `actual_risk = 3 * 300 = 900 <= 1000` ✓

输出：`approved`，`position_size=Decimal("3")`。

### 3.5 Confluence 消费（advisory，不 gate）— v1 保留 v0 行为

`confluence_layer_contract.md` §7.1 已锁 v0 advisory：`risk_engine.evaluate_trade_candidate` 读 `candidate.confluence_score`，写入 `RiskDecision.notes`，不 gate。

v1 R1 EXEC **保留**该行为：
```python
# in RiskEngine.evaluate (v1)
notes: list[str] = [f"risk_engine_version={RISK_ENGINE_VERSION}"]
if candidate.confluence_score is None:
    notes.append("confluence: FAILED or not computed; advisory N/A")
else:
    notes.append(f"confluence_score={candidate.confluence_score}")
# v1: 不 gate；继续走 §3.2.1 fail-closed + sizing
```

**v1.1 演进路径**（不在本 spec scope，仅留 reference）：
- `risk_engine` v1.1 在 `risk_layer_contract.md` revision 锁 `confluence_threshold_reject: Decimal | None`（典型 `Decimal("0.3")`）+ `confluence_threshold_needs_review: Decimal | None`（典型 `Decimal("0.5")`）。
- 阈值 yaml-driven（`config/risk_params.yaml` 加 `confluence_thresholds:` 段），但首次启用 + 阈值首次设定必须 CCR。
- 启用后 `RiskDecision.status` mapping：`score >= 0.5 → approved`、`0.3 <= score < 0.5 → needs_review`、`< 0.3 → rejected`。
- 启用门槛：confluence v0 落地 ≥30 个交易日的 `confluence_score_distribution` histogram + 实盘 outcome correlation。

### 3.6 Sizing 是 pure compute，无 state machine

Sizing 本身不引入 state machine（不变量 6：`RiskDecision` frozen 写入即定）。governance state（daily_loss / streak / cooldown / dead_man）走各自 §4 / §5 / §6 状态机；sizing 公式只在 fail-closed 通过后调用一次。

---

## 4. Daily Loss Governor

### 4.1 状态枚举 + 不变量

```python
# src/ict_trader/risk_engine/models.py
class DailyLossState(StrEnum):
    OK = "ok"
    BREACHED = "breached"
```

不变量：
- `daily_loss_state` 在每个会计日（NY 06:00 ET 锚）开始时 reset 为 `"ok"`。
- 在某 closed `PositionState.realized_pnl` 累加触发 `daily_loss_pct_realized <= -max_daily_loss_pct` 后，**当 trading 日内不再回 `"ok"`**（即使后续 win 让累计 pct 回升 — 一旦 breach，当日内余下窗口冻结）。
- 跨会计日（06:00 ET tick） → `daily_loss_state="ok"` + `daily_loss_pct_realized=0` + `last_session_open_equity = current account_equity`。
- 不变量：`daily_loss_pct_realized` 是 *signed*（loss 时 negative），`max_daily_loss_pct` 是 *unsigned*（per `contracts.md` §2.6）；breach 判定用 `daily_loss_pct_realized <= -max_daily_loss_pct`（不是 `>= max_daily_loss_pct`）。

### 4.2 触发条件 + reset 边界

#### 4.2.1 触发（每个 closed PositionState 后由 caller 调）

```python
# in paper-run daemon (R1 EXEC pseudo-code)
async def on_position_closed(position: PositionState, account_state: AccountState) -> AccountState:
    new_realized_pnl_pct = (
        (account_state.daily_loss_pct_realized
         * account_state.last_session_open_equity / Decimal("100"))
        + position.realized_pnl
    ) / account_state.last_session_open_equity * Decimal("100")
    new_state = AccountState(
        ...,
        daily_loss_pct_realized=new_realized_pnl_pct,
        daily_loss_state=(
            DailyLossState.BREACHED
            if new_realized_pnl_pct <= -risk_budget.max_daily_loss_pct
            else account_state.daily_loss_state  # 一旦 breached 不回 ok
        ),
    )
    await persist_daily_pnl_state(new_state)  # PG `daily_pnl_state` table (§4.3)
    return new_state
```

#### 4.2.2 Reset 锚 — 06:00 ET

`scheduler_layer_contract.md` 锁定 06:00 ET 跨日 reset cron：
```yaml
# config/schedule.yaml (R1 EXEC 同 PR 增)
daily_reset:
  cron: "0 6 * * *"  # 06:00 ET (timezone: America/New_York)
  job: risk_engine.governor.reset_daily_loss_state
```

`reset_daily_loss_state(account_state, current_equity)`：
- 把 `last_session_open_equity = current_equity`
- 把 `daily_loss_pct_realized = Decimal("0")`
- 把 `daily_loss_state = DailyLossState.OK`
- **不**重置 `consecutive_loss_streak`（streak 是跨日 — 见 §5.3 LEAD lock：streak 不跨日 reset）。
- 持久化 `daily_pnl_state` 表（新 row + previous row 标 `closed_at = now()`）。

跨日**不**重置：
- `consecutive_loss_streak`（per §5.3 LEAD lock）
- `cooldown_state` / `cooldown_until_at`（cooldown 由 `now >= cooldown_until_at` 自然解除，不依赖跨日 tick）
- `dead_man_state`（dead-man 必须人工或 daemon 重启清除，不自动跨日清）

### 4.3 状态持久化 — PG `daily_pnl_state` 表 schema (本 spec 锁 shape)

```sql
-- migrations/<id>_create_daily_pnl_state.sql (由 storage spec follow-up CCR 落地)
CREATE TABLE daily_pnl_state (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    session_open_at TIMESTAMPTZ NOT NULL,           -- 06:00 ET reset 时刻
    session_close_at TIMESTAMPTZ,                   -- 下一个 06:00 ET tick 时填
    session_open_equity NUMERIC(20, 8) NOT NULL,
    daily_loss_pct_realized NUMERIC(10, 4) NOT NULL DEFAULT 0,
    daily_loss_state TEXT NOT NULL DEFAULT 'ok',    -- "ok" | "breached"
    breach_at TIMESTAMPTZ,                          -- 首次 breach 时刻 (NULL until breached)
    closed_position_count INT NOT NULL DEFAULT 0,
    realized_pnl_amount NUMERIC(20, 8) NOT NULL DEFAULT 0,
    risk_engine_version TEXT NOT NULL,              -- audit
    CONSTRAINT daily_pnl_state_unique_open UNIQUE (session_open_at)
);
CREATE INDEX idx_daily_pnl_state_session_open ON daily_pnl_state(session_open_at DESC);
```

#### 4.3.1 启动时重算（v1 R1 在 PG migration 完成前的 fallback path）

R1 EXEC 落地时如果 storage CCR 还未通过：daemon 启动时**不**读 PG `daily_pnl_state`，而是走"从 `trade_history` / `closed PositionState.realized_pnl` 重算当前会计日"路径：
```python
# fallback path (in-memory only; R1 EXEC 落)
async def rebuild_daily_state_from_trade_history(now_utc: datetime) -> AccountState:
    session_open_at = compute_ny_session_open(now_utc)  # 06:00 ET 本日 anchor
    closed_positions_today = await trade_history_repo.list_closed_since(session_open_at)
    realized_pnl_amount = sum(p.realized_pnl for p in closed_positions_today)
    realized_pnl_pct = realized_pnl_amount / config.last_session_open_equity * Decimal("100")
    return AccountState(
        ...,
        last_session_open_equity=config.last_session_open_equity,
        daily_loss_pct_realized=realized_pnl_pct,
        daily_loss_state=(
            DailyLossState.BREACHED
            if realized_pnl_pct <= -risk_budget.max_daily_loss_pct
            else DailyLossState.OK
        ),
    )
```

R1 EXEC 完成后 + storage CCR accept → R1 follow-up PR 切换到 PG read path。R1 EXEC 不 block 在 storage CCR。

### 4.4 Worked example — 03:00 ET 已亏 2.4%, 12:00 ET 再亏 0.6%, 14:30 ET 候选

时间线（NY ET）：
- 06:00 reset：`session_open_equity = 100000`, `daily_loss_pct_realized = 0`, `state = "ok"`.
- 09:00 closed loss = -$1500 → `realized_pct = -1.5%`, state remains `"ok"` (not breach).
- 11:00 closed loss = -$900 → `realized_pct = -2.4%`, state remains `"ok"`.
- 12:00 closed loss = -$700 → `realized_pct = -3.1%` (note: realized PnL 用真实 dollar / session_open_equity，跨笔累加)，**breach** (`-3.1% <= -3.0%`)，state = `"breached"`，`breach_at = 12:00 ET`.
- 14:30 new candidate evaluate → `account_state.daily_loss_state = "breached"` → §3.2.1 step 5 fire → `rejected`，`rejection_reasons=["max_daily_loss_pct reached"]`。
- 15:00 closed win = +$500 → `realized_pct = -2.6%`，state **remains** `"breached"` (不变量 4.1：一旦 breach 当日不回 ok)。
- 15:30 new candidate → still rejected.
- 06:00 next day reset → state = `"ok"`, `realized_pct = 0`, candidates can flow again.

### 4.5 State machine

```text
                  +-----------+
                  |  OK (init)|
                  +-----+-----+
                        |
                        | realized_pct <= -max_daily_loss_pct
                        v
                  +-----+-----+
                  | BREACHED  |
                  +-----+-----+
                        |
                        | (do NOT auto-recover within session even if subsequent wins)
                        |
                        | next 06:00 ET reset (scheduled)
                        v
                  +-----------+
                  |    OK     |
                  +-----------+
```

#### 4.5.1 转移触发器

| Event | From state | To state | Side effect |
| --- | --- | --- | --- |
| `on_position_closed(loss)` | OK | BREACHED (if `realized_pct <= -max_daily_loss_pct`) or OK | persist `daily_pnl_state` row |
| `on_position_closed(loss)` | BREACHED | BREACHED | persist updated `realized_pct` |
| `on_position_closed(win)` | OK | OK | persist updated `realized_pct` |
| `on_position_closed(win)` | BREACHED | BREACHED (frozen) | persist updated `realized_pct` |
| `daily_reset_cron (06:00 ET)` | OK | OK | new row in PG with `session_open_equity = current_equity` |
| `daily_reset_cron (06:00 ET)` | BREACHED | OK | previous row `closed_at = now`; new row |
| `dead_man_triggered` | * | * | governor 不变；dead-man 是 §6 独立闸 |

### 4.6 Reject 写法（`RiskDecision`）

`status="rejected"`, `rejection_reasons=["max_daily_loss_pct reached"]`, `notes=["risk_engine_version=v1.0", f"daily_loss_pct_realized={pct}", f"max_daily_loss_pct={budget_pct}", f"breach_at={breach_at_iso}"]`。

`account_risk_pct` 仍写入（`= max_risk_pct_per_trade`）— 字段语义是 *budget pct*，不是 *will-be-applied pct*；reject 时也填，方便 ops 看 budget 当时是 1% / 2% etc.

---

## 5. Consecutive Loss Cooldown

### 5.1 状态枚举

```python
class CooldownState(StrEnum):
    INACTIVE = "inactive"
    ACTIVE = "active"
```

### 5.2 触发条件

```python
# in paper-run daemon
async def on_position_closed(position: PositionState, account_state: AccountState) -> AccountState:
    is_loss = position.realized_pnl < Decimal("0")
    new_streak = (
        account_state.consecutive_loss_streak + 1 if is_loss else 0
    )
    if new_streak >= risk_budget.consecutive_loss_streak_threshold:  # default 3
        cooldown_state = CooldownState.ACTIVE
        cooldown_until_at = position.closed_at + timedelta(
            minutes=risk_budget.cooldown_minutes  # default 60
        )
    else:
        cooldown_state = account_state.cooldown_state  # 不在 streak 阈值内不动
        cooldown_until_at = account_state.cooldown_until_at
    return AccountState(...,
        consecutive_loss_streak=new_streak,
        cooldown_state=cooldown_state,
        cooldown_until_at=cooldown_until_at,
    )
```

### 5.3 Reset 条件 — LEAD lock

**LEAD 决策（v1 锁）**：streak reset 锚 = **任意 1 笔 win**（不需要全平 / 不需要跨日）；cooldown_state 解除锚 = **`now >= cooldown_until_at`**（自然解除，与 streak 独立）。

**Trade-off**：
| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 1 笔 win → streak reset (v1 选) | 容忍 win-loss-loss-win 反复，不一棍打死 | win 不 reset cooldown_until_at（当前 cooldown 内 win 仍要等到时间到） |
| B. 跨日 reset streak | streak 与 daily 同步重置 | 11 PM 第 3 笔亏，11:01 PM 12 AM 跨日就清掉（太松） |
| C. cooldown_until_at 到 → reset streak | 时间锚单一 | streak 与 win-pattern 脱钩，win 也不重置 |

**结论**：选 A。理由：
- win 重置 streak 符合 SOUL "纪律预置"（连亏是行情节奏问题，1 笔 win 证明 setup 系统仍工作）。
- cooldown_until_at 不被 win reset — cooldown 一旦激活就吃满 60min，让交易员/系统真冷静（不让 lucky win 立刻重启）。
- streak count 在 cooldown active 期间继续累加（如果 cooldown 期间还有 closed loss — 罕见但可能：cooldown 期 ARMED setup 仍可在 cooldown 之前 fill，per §5.4），到下一次 streak 阈值再次触发时 cooldown_until_at extend。

### 5.4 cooldown_active 期间的语义

- **新候选**：全 reject（§3.2.1 step 6）。
- **已 ARMED setup**：不强 invalidate（per `conflicts.md` #040 — risk reject 不回写 setup invalidation）；ARMED 走 setup_engine 自己 lifecycle，可能仍在 cooldown 期内 fill（已 fill 的就走 PostFillBarStepMonitor 自然出场）。
- **已 open / partial position**：不强平（dead-man 才强平）；自然走 SL / TP / EOD 出场。
- **streak 计数**：cooldown 期内仍累加 closed loss（如果 ARMED 在 cooldown 之前 fill 后在 cooldown 期内 SL hit）。

`cooldown_minutes` 默认 60，per `risk_params.yaml` 现行 + LEAD review。

### 5.5 Worked example — 3 连亏触发 cooldown

时间线：
- 09:30 closed loss #1 → streak=1, cooldown=inactive.
- 10:15 closed loss #2 → streak=2, cooldown=inactive.
- 11:00 closed loss #3 → streak=3 (`>= threshold=3`), cooldown=ACTIVE, cooldown_until_at=12:00.
- 11:30 new candidate → §3.2.1 step 6 fire → rejected, `rejection_reasons=["consecutive_loss_cooldown active"]`, `notes=["risk_engine_version=v1.0", "cooldown_until_at=11:00 + 60min = 12:00 ET", "consecutive_loss_streak=3"]`.
- 12:00 cooldown 自然解除（`now >= cooldown_until_at`），但 streak 仍 = 3。
- 12:30 new candidate → §3.2.1 step 6 不再 fire（cooldown=inactive）→ 走 sizing → approved。
- 13:00 这单 closed win → streak=0（per §5.3 A 锁），cooldown=inactive。

### 5.6 State machine

```text
                  +------------+
                  | INACTIVE   |
                  | streak=N   |
                  +-----+------+
                        |
                        | new closed loss; if ++streak >= threshold:
                        v
                  +-----+------+
                  |  ACTIVE    |
                  | cooldown   |
                  | until=T+60 |
                  +-----+------+
                        |
                        | now >= cooldown_until_at (natural expire)
                        v
                  +-----+------+
                  | INACTIVE   |
                  | streak=N   |  (streak NOT reset by cooldown expiry)
                  +-----+------+
                        |
                        | closed win → streak=0
                        v
                  +-----+------+
                  | INACTIVE   |
                  | streak=0   |
                  +------------+
```

#### 5.6.1 转移触发器

| Event | From | To | Side effect |
| --- | --- | --- | --- |
| `on_position_closed(loss)` & `streak+1 < threshold` | INACTIVE | INACTIVE | streak += 1 |
| `on_position_closed(loss)` & `streak+1 >= threshold` | INACTIVE | ACTIVE | streak += 1; cooldown_until_at = closed_at + cooldown_minutes |
| `on_position_closed(loss)` | ACTIVE | ACTIVE | streak += 1; cooldown_until_at extended (if streak+1 >= threshold again) |
| `on_position_closed(win)` | INACTIVE | INACTIVE | streak = 0 |
| `on_position_closed(win)` | ACTIVE | ACTIVE | streak = 0 (cooldown_until_at unchanged — natural expire only) |
| `tick (now >= cooldown_until_at)` | ACTIVE | INACTIVE | cooldown_until_at = None |
| `tick (now < cooldown_until_at)` | ACTIVE | ACTIVE | no-op |

### 5.7 持久化 — PG `loss_streak_state` 表 schema (本 spec 锁 shape)

```sql
-- migrations/<id>_create_loss_streak_state.sql (由 storage spec follow-up CCR 落地)
CREATE TABLE loss_streak_state (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    consecutive_loss_streak INT NOT NULL DEFAULT 0,
    cooldown_state TEXT NOT NULL DEFAULT 'inactive',     -- "inactive" | "active"
    cooldown_until_at TIMESTAMPTZ,
    last_loss_at TIMESTAMPTZ,
    last_win_at TIMESTAMPTZ,
    last_event_position_state_id UUID,                   -- last on_position_closed reference
    risk_engine_version TEXT NOT NULL,
    updated_at TIMESTAMPTZ NOT NULL DEFAULT now()
);
-- 单 row 表（系统级 state）；用 SELECT ... FOR UPDATE 配合 idempotent upsert。
```

R1 EXEC 落地时如果 storage CCR 未 accept → 走 in-memory + 启动时从 `trade_history` / closed PositionState 序列重算（找到最后一个 win 之后的连续 loss 数 = streak；如果当前时间 > 最后一笔 loss + cooldown_minutes → cooldown=inactive，否则 active 并算 cooldown_until_at）。R1 EXEC 不 block 在 storage CCR。

---

## 6. dead_man_switch v0 模块

### 6.1 范围 / 非范围

In-range（v0）：
- **Client-side 主动 polling**：`paper-run` daemon 主循环每 `health_check_interval_seconds`（默认 15s）调一次 `DeadManSwitch.evaluate()`。
- 触发条件 5 类（§6.2 LEAD lock）。
- 触发后 `force_close_all_positions(reason: str) -> list[ExecutionReport]`：每个 `open` / `partial` `PositionState` 走 paper-sim exit fill 路径产 exit phase `ExecutionReport`，complete `PositionState.status=closed`。
- audit_log + notification critical（per `notification_layer_contract.md`，event_kind 锁 `dead_man_triggered`）。
- `dead_man_state` 持久化（PG 或 in-memory + 重算）。

Out-of-range（defer）：
- **Broker-side server heartbeat** (Stage C) — broker 在 N min 收不到 client heartbeat 自动 cancel all。`BrokerAdapter` v0 fake → Stage C live 切换走 broker spec CCR。
- **Live broker reconciliation** — dead-man 触发后从 broker 拉真实 `open_positions` snapshot，处理 client / broker 状态分叉；live 路径走 Stage C。
- **Selective force close**（"只平 X symbol / X strategy"）— v0 全平。
- **Auto-recover from `fired` state** — v0 触发后 `dead_man_state="fired"`，**不**自动回 `"ok"`；必须由 ops 重启 daemon（重启时 health-check 通过 → state="cleared"）或人工调 `clear_dead_man_state(operator_signature)` 手动清。

### 6.2 触发条件 list（LEAD lock，5 类）

| Reason | 触发条件 | 默认阈值 | v0 paper-sim 路径是否真触发 |
| --- | --- | --- | --- |
| `sl_breach_unfired` | live tick 越过 SL 但 monitor 没在该 bar 产 exit ExecutionReport（broker 路径才适用） | N/A | **v0 paper-sim 不触发**（paper-sim 路径 `PostFillBarStepMonitor` 在 closed bar 同步 fire；没有"越过未触发"场景）。v0 spec 写入触发条件 list 但 paper-sim 路径下永远 false；Stage C broker 路径才生效。R2 EXEC 仅落 placeholder + structlog warn |
| `quantity_mismatch` | `OrderIntent.quantity` 与对应 `RiskDecision.position_size` 不一致（说明 quantity 在 evaluate_trade_candidate 之后被覆写） | exact match required | v0 paper-sim 路径**会触发**（caller 失误 / orchestration 错路）→ 强平 |
| `daemon_heartbeat_dead` | `now - daemon.last_heartbeat_at > heartbeat_dead_after_seconds` | `120s` | v0 paper-sim 路径**会触发**（daemon hang / event loop block）→ 强平 |
| `scheduler_stuck` | 定时任务 tick 卡住超过阈值（per `scheduler_layer_contract.md` 提供 `last_tick_at` metric） | `180s` | v0 paper-sim 路径**会触发** |
| `pg_connection_dead` | PG 连接断超过阈值 + 重连失败累计 | `60s` | v0 paper-sim 路径**会触发**（如果 storage CCR 已 accept；CCR 未 accept 前 PG 不强依赖，本条件 placeholder） |

#### 6.2.1 condition 间的优先级

如果同 tick 多个条件满足，按以下 deterministic order fire（影响 audit_log 写哪个 reason）：

1. `quantity_mismatch`（最严重 — order 字段被改，是数据完整性问题）
2. `daemon_heartbeat_dead`（系统级失活）
3. `scheduler_stuck`（半失活）
4. `pg_connection_dead`（持久化失活）
5. `sl_breach_unfired`（极端 — broker only）

只 fire 一次，audit_log 写最高优先级 reason；其他条件作为 `notes` 写入 `ExecutionReport.notes`（exit phase 的 notes 字段，per §6.5.2 现有 schema — `ExecutionReport` 没有 notes 字段，本条改用 audit_log 的 `metadata` JSON 字段，per `storage_layer_contract.md`）。

### 6.3 `force_close_all_positions` API

```python
# src/ict_trader/dead_man_switch/__init__.py (R2 EXEC 落)
async def force_close_all_positions(
    reason: DeadManTriggerReason,
    open_positions: Iterable[OpenPositionView],
    *,
    triggered_at: datetime,
    raw_ref: EntityRef | None = None,
) -> list[ExecutionReport]:
    """Force-close all open/partial positions via paper-sim exit fill path.

    Each position emits one exit-phase ExecutionReport with:
      - intent_phase = "exit"
      - exit_reason = ExecutionExitReason.dead_man_triggered (CCR-pending; v0 placeholder = "eod_force_close" + audit_log.notes)
      - filled_quantity = remaining (entry_filled_quantity - exit_filled_total)
      - avg_fill_price = bar.close at triggered_at OR entry_price (fail-closed if no closed bar available)
      - filled_at = triggered_at
      - triggered_by = EntityRef pointing at dead_man trigger event audit_log row

    Caller responsibility:
      - Pass open_positions sorted by OrderIntent.id UUID ascending (deterministic).
      - Update PositionState via apply_execution_report_to_position_state (NOT mark_position_closed direct).
      - Write audit_log row with reason + correlation_id BEFORE force-closing.
      - Send critical notification AFTER force-closing.
    """
    reports: list[ExecutionReport] = []
    for view in sorted(open_positions, key=lambda v: v.order_intent.id):
        report = _build_force_close_exit_report(
            view=view,
            reason=reason,
            triggered_at=triggered_at,
            raw_ref=raw_ref,
        )
        reports.append(report)
    return reports
```

#### 6.3.1 强平价 (`avg_fill_price`)

LEAD 锁：
- 如果 daemon 有最近一根 closed bar（`paper-run` daemon 维护 `last_closed_bar_per_symbol` cache）→ `avg_fill_price = bar.close`（与 §6.5.2 `eod_force_close` 行为一致）。
- 如果没有最近 closed bar（极端 — daemon 启动时立刻 dead-man fire）→ `avg_fill_price = OrderIntent.entry_price`（fallback，避免 `None` 破 schema）；`audit_log` 标 `fallback_to_entry_price=True`。
- 不允许 `avg_fill_price=None`（exit phase ExecutionReport schema 要求 fill fields 非空）。

### 6.4 audit_log + notification critical

#### 6.4.1 audit_log

每次 dead_man fire 写一条 `audit_log` row（per `storage_layer_contract.md` 通用 audit_log 表）：
```python
await audit_log_repo.write(AuditLogEntry(
    stage="dead_man_switch",
    action="dead_man_triggered",
    correlation_id=correlation_id,
    metadata={
        "reason": reason.value,
        "all_satisfied_reasons": [r.value for r in all_fired_reasons],
        "triggered_at": triggered_at.isoformat(),
        "open_positions_count": len(open_positions),
        "force_close_reports_count": len(reports),
        "force_close_total_qty": str(sum(r.filled_quantity for r in reports)),
        "fallback_to_entry_price": fallback_used,
        "risk_engine_version": RISK_ENGINE_VERSION,
        "dead_man_engine_version": DEAD_MAN_VERSION,
    },
    severity="critical",
    timestamp=triggered_at,
))
```

#### 6.4.2 notification

每次 dead_man fire 触发 `notification_layer_contract.md` notification：
```python
await notification_queue.enqueue(NotificationEvent(
    event_kind="dead_man_triggered",  # 新 event_kind，cross-spec drift §16.7 flag
    severity="critical",
    payload={
        "reason": reason.value,
        "force_closed_positions": [
            {"symbol": r.symbol, "qty": str(r.filled_quantity), "exit_price": str(r.avg_fill_price)}
            for r in reports
        ],
        "triggered_at": triggered_at.isoformat(),
        "correlation_id": correlation_id,
    },
    routing="critical_only",  # 不走 normal queue, 直发飞书 critical 路由
))
```

`event_kind="dead_man_triggered"` 在 `notification_layer_contract.md` 当前枚举中**未列**（cross-spec drift §16.7 flag）；该新值由 Main Session Claude 在 R2 EXEC 落地时一并 patch notification spec（不需 CCR — `event_kind` 是开放枚举，per notification spec §X — 待核对）。

### 6.5 Worked example — quantity_mismatch fire

时间线：
- 13:00 daemon evaluate candidate → `RiskDecision.position_size = 33`。
- 13:00 caller bug：`OrderIntent.quantity = 100`（被错误覆写）。
- 13:00 paper-sim accept fill `OrderIntent.quantity=100`。
- 13:00:15 daemon health tick → `DeadManSwitch.evaluate()`：
  - 拉 open positions list；找到 `position(quantity=100)` 对应 `risk_decision(position_size=33)` → mismatch。
  - reason = `quantity_mismatch`。
- 13:00:15 daemon `force_close_all_positions(reason=quantity_mismatch)`：
  - 该 position remaining=100, exit_price=`last_closed_bar.close`（假设 18030）, side=BUY → realized_pnl = 100 * (18030 - 18000) * 2 = $6000（如果 close 时刻 PnL 正）。
  - 产 exit phase ExecutionReport `exit_reason=eod_force_close`（v0 placeholder）+ `notes=["dead_man_triggered=True", "trigger_reason=quantity_mismatch"]`（CCR pending）。
- 13:00:15 audit_log write `severity=critical`, `action=dead_man_triggered`.
- 13:00:15 notification queue enqueue `event_kind=dead_man_triggered`, `severity=critical`.
- 13:00:15 `account_state.dead_man_state = "fired"`.
- 13:00:30 next tick → new candidate evaluate → §3.2.1 step 7 fire → rejected `rejection_reasons=["dead_man_state == fired"]`.
- 后续直到 daemon 重启或人工 `clear_dead_man_state` 才能恢复。

### 6.6 Worked example — daemon heartbeat dead

时间线：
- 14:00:00 daemon main loop tick → `last_heartbeat_at = 14:00:00`.
- 14:00:01 daemon event loop block（典型：长 PG query + asyncio context switch 卡住）。
- 14:01:30 *仍 block*（90s）.
- 14:02:00 *仍 block*（120s）。**heartbeat_dead_after_seconds = 120**.
- 14:02:01 daemon 终于解除 block → 主循环 health tick → `now - last_heartbeat_at = 121s > 120s` → `daemon_heartbeat_dead` fire.
- 14:02:01 force-close all → audit + notification → `dead_man_state="fired"`.

注意：v0 检测是 *self-check*（daemon 自己发现自己卡过）— 真正的 daemon 完全死透是 daemon 起不来 / 进程退出，v0 不解决（需要 systemd watchdog / external monitor，留 v1.1 / Stage C）。本条件捕捉的是 *daemon 部分活但卡住超阈值* 场景。

### 6.7 State machine — `dead_man_state`

```python
class DeadManState(StrEnum):
    OK = "ok"               # 正常运行
    ARMED = "armed"         # 触发条件首次满足 (warning, 不 fire); v0 不实现 ARMED, 留 placeholder
    FIRED = "fired"         # 已触发 force-close，所有新候选 reject
    CLEARED = "cleared"     # 人工 / 重启清除后；与 OK 等价但保留历史标记
```

```text
                  +-----+
                  | OK  |  (init / daemon restart with health-check pass)
                  +--+--+
                     |
                     | trigger_condition fires
                     v
                  +--+--+
                  |FIRED|
                  +--+--+
                     |
                     | clear_dead_man_state(operator) OR daemon restart with health-check pass
                     v
                  +--+--+
                  |CLEARED| (audit-trail flag) → next tick → OK
                  +-----+
```

v0 不实现 `ARMED`（per LEAD：five reasons 触发即 fire，不留 grace period）；`ARMED` 是 placeholder 给 v1.1 用（典型："scheduler_stuck 90s ARMED warn → 180s FIRED"）。

### 6.8 v1.1 / Stage C broker-side heartbeat（defer，留 reference）

Stage C 启用 Tradovate live broker 时，broker 端支持 server-side dead-man：
- Client 每 N s 发 heartbeat；broker 收不到 N min → cancel all open orders + flatten positions.
- Client-side 与 broker-side 双轨：client-side 为 *fast detection* + paper-sim 路径；broker-side 为 *authoritative* + live 路径。
- 二者状态对账：broker fired 但 client 未 fire → audit log warning + reconcile；client fired 但 broker 仍有 open order → broker side re-fire。

详细在 v1.1 / Stage C `broker_layer_contract.md` 落，本 spec 不替 broker spec 锁。

---

## 7. Multi-setup Same-bar Resource Competition

### 7.1 现状 — confluence v0 已锁排序

`docs/m2/confluence_layer_contract.md` §8.2 已锁：当一根 closed bar 同时产 ≥2 条 `TradeCandidate`，orchestrator 按 `confluence_score` **降序**排序后送 risk_engine（`None` 排最后；同分用 `setup.formation_ts` ASC + `setup_decision_id` UUID lex 兜底 deterministic）。

本 spec **不**修改排序规则（confluence v0 owns sort）；`risk_engine` 按 caller 给的顺序逐个 evaluate。

### 7.2 v1 新增资金上限校验 — `max_concurrent_risk_pct`

#### 7.2.1 LEAD lock

`max_concurrent_risk_pct: Decimal = Decimal("5.0")`（默认 5%，= 5 倍单笔 1% risk = 5 个并发 1% 仓的浮动总暴露上限）。

**Trade-off 决策**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. `max_open_positions` 数量上限（v0 现行） | 简单；与 `RiskBudget` 现有字段一致 | 不限金额：3 个仓 SL 各 $5000 = $15000 ≠ 3% per_trade × 3 = 3% (取决于 size) |
| B. `max_concurrent_risk_pct = 5%` (v1 选) | 真实金额上限；与 SOUL "纪律预置" 对齐 (1% × 5 = 5%, 跑 5 笔 worst case 全亏 = -5%) | 计算稍复杂；需要 `current_concurrent_risk_amount` cache |
| C. `max_concurrent_risk_pct = max_daily_loss_pct (3%)` | 严格 (worst case 全亏不破日上限) | 太紧，实战不允许 ≥4 笔并发；ICT 多 setup 同 bar 出常态 |

**结论**：选 B。理由：
- v0 `max_open_positions: int` 保留作 *count cap*，但**不**作为唯一 budget 闸 — count 可能 = 2 但单笔 size 远大（SL 宽 / size 算大）的情况下仍超 budget。
- 5% 是 SOUL 1% × 5 的物理化（worst case 5 笔全亏 = -5% intra-day 但**不**触发 daily breach -3% 唯一情况是某些笔已 close win — 实际 worst case 是 -5% close 后吃满 daily breach -3% — 二者协同：5% 浮动 + 3% breach = 多策略 / 多 setup 同时活的纪律边界）。
- 5% 给 5 个 1% setup 同 bar 出的最大并发；超过 → 后续按 sort 顺序 reject。

#### 7.2.2 计算 `candidate_max_loss`

```python
candidate_max_loss = candidate.risk_per_unit * point_value * proposed_position_size
                  ≈ account_equity * max_risk_pct_per_trade / 100
```

由 §3 sizing 公式：candidate_max_loss ≈ `1% × account_equity`（精确到 floor 余量）。

`current_concurrent_risk_amount` 由 caller 维护（每个 fill / partial / close 后更新）：
```python
current_concurrent_risk_amount = sum(
    pos.entry_filled_quantity * abs(order.entry_price - order.stop_price) * point_value
    for pos in open_partial_positions
)
```

#### 7.2.3 校验位置（在 §3.2.1 step 11）

```python
# in RiskEngine.evaluate (after sizing computed)
new_concurrent_total = account_state.current_concurrent_risk_amount + candidate_max_loss_amount
budget_cap = account_state.account_equity * risk_budget.max_concurrent_risk_pct / Decimal("100")
if new_concurrent_total > budget_cap:
    return RiskDecision(
        candidate_id=candidate.id,
        status=RiskDecisionStatus.REJECTED,
        decided_at=ts,
        rejection_reasons=["max_concurrent_risk_pct exceeded"],
        account_risk_pct=risk_budget.max_risk_pct_per_trade,
        notes=[
            f"risk_engine_version={RISK_ENGINE_VERSION}",
            f"current_concurrent_risk_amount={account_state.current_concurrent_risk_amount}",
            f"candidate_max_loss_amount={candidate_max_loss_amount}",
            f"budget_cap={budget_cap}",
            f"max_concurrent_risk_pct={risk_budget.max_concurrent_risk_pct}",
        ],
    )
```

### 7.3 Worked example — 3 candidates, budget 不够

输入（假设 account_equity=100000, max_risk_pct_per_trade=1%, max_concurrent_risk_pct=5%）：
- bar 14:30 ET 同时出 4 条 `TradeCandidate`：
  - C1: confluence_score=0.85, candidate_max_loss=$1000
  - C2: confluence_score=0.72, candidate_max_loss=$1000
  - C3: confluence_score=0.65, candidate_max_loss=$1000
  - C4: confluence_score=0.48, candidate_max_loss=$1000
- 当前 open positions: 2 笔，`current_concurrent_risk_amount = $2000`.
- budget_cap = 100000 × 5% = $5000.

orchestrator 按 confluence_score DESC 送 risk：
1. C1 evaluate: `2000 + 1000 = 3000 <= 5000` ✓ → approved. `current_concurrent_risk_amount` 更新为 $3000.
2. C2 evaluate: `3000 + 1000 = 4000 <= 5000` ✓ → approved. → $4000.
3. C3 evaluate: `4000 + 1000 = 5000 <= 5000` ✓ → approved. → $5000.
4. C4 evaluate: `5000 + 1000 = 6000 > 5000` ✗ → **rejected**, `rejection_reasons=["max_concurrent_risk_pct exceeded"]`.

边界：第 3 个候选 ≤= cap 时仍 approve（`<=` 而非 `<`）。

注意：confluence_score 高的先吃 budget — 即使 score 0.85 的 SL 比 score 0.65 的宽，先到先得。如果想让 *risk-amount-aware* 排序（"低 risk amount 优先"）→ 留 v1.1 / confluence v1。

### 7.4 与 confluence v0 §8.6 sort override 的关系

`confluence_layer_contract.md` §8.6 留 hook："未来 Risk Manager v1 可能在自己的 spec 锁更复杂的资金分配（'R 等比拆分'/ 'highest-conviction 全吃'），那时 sort 规则可能由 risk Manager spec override。"

本 spec **不** override confluence v0 sort（保持 confluence_score DESC + ties tie-break）。如果 future 改 *risk-amount-aware* sort（"低 max_loss 优先"）或 *equal-split sort*（"按 budget cap 等比拆分 size 而不是 first-in-first-fill"），写在 v1.1 spec revision，需 CCR + confluence spec 联合 review。

---

## 8. RiskDecision Contract 升级路径

### 8.1 现状 v0 字段评估

`contracts.md` §6.3 现有字段：
```text
RiskDecision
  id: UUID
  candidate_id: UUID
  status: "approved" | "rejected" | "needs_review"
  decided_at: datetime
  rejection_reasons: list[str]
  account_risk_pct: Decimal | None
  position_size: Decimal | None
  max_loss_amount: Decimal | None
  notes: list[str]
```

v1 五件套需要表达：
| Need | 已有字段满足？ | LEAD 评估 |
| --- | --- | --- |
| sizing 结果（`position_size` / `account_risk_pct` / `max_loss_amount`） | YES | 字段已存，无需扩 |
| daily_loss_breach 标记 | NO（但可写 `rejection_reasons=["max_daily_loss_pct reached"]` + `notes`） | LEAD：用 `notes` 即可 — 见 §8.3 |
| cooldown 状态 / cooldown_until_at | NO | LEAD：用 `notes` 即可 — 见 §8.3 |
| dead_man 触发标记 | NO | LEAD：dead-man 不写 RiskDecision（dead-man 写 ExecutionReport + audit_log），所以 RiskDecision 不需要这个字段；候选在 dead-man 期间 reject 时用 `notes=["dead_man_state=fired"]` |
| streak 计数 | NO | LEAD：用 `notes` 即可 |
| confluence_score 引用 | NO（但 candidate.confluence_score 可读） | LEAD：用 `notes`（confluence v0 spec 已锁此行为） |

### 8.2 v1 lock：不扩 `RiskDecision` contract 字段

**LEAD 决策（v1 锁）**：v1 **不**扩 `contracts.md` §6.3 RiskDecision 字段；governance 维度（cooldown / streak / daily_loss / dead_man）全用既存 `rejection_reasons`（机器解析）+ `notes`（人/ML 解析）。

**Trade-off**：
| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 不扩字段 (v1 选)，用 notes | 零 contract churn；零 CCR；ledger schema 不变；下游 paper-sim / order_engine 零修改 | notes 是 list[str] free-form，机器解析靠字符串前缀（"daily_loss_pct_realized=…" / "cooldown_until_at=…"）；ML / dashboard 解析时多一道 parse |
| B. 扩字段：`cooldown_state` / `daily_loss_state` / `streak_count` / `dead_man_state` enum | 强类型；仪表盘直接消费 | 改 contracts.md → CCR；下游 PositionState / TradeReview / audit ledger 跟改；schema migration；R1 EXEC + storage CCR + multiple downstream PR |
| C. 扩字段：`risk_governance_state: RiskGovernanceState` 子 dataclass | 一次扩一个嵌套对象，未来加字段不再 churn contract surface | 仍是 contracts.md CCR；overengineering — v1 还没用上的字段 |

**结论**：选 A。理由：
- v1 是首次落地，确切语义还要在 R2/R3 EXEC + 早期 paper-live 跑几周后才稳；strong-typed 字段过早 lock 反而造成 v1.1 二次 CCR。
- `notes` 字段已存且是 `list[str]` — 可写多条带前缀的 key=value 字符串（"daily_loss_pct_realized=-2.4"），dashboard 用正则或 split 解析；后续若稳定再 CCR 升 strong-typed。
- ML / retro 分析不在 v1 scope（per §1.2 out-of-range #9）— notes 里的字符串足够人工 retro。
- 减小 v1 PR 表面 — R1 EXEC PR 不 touch contracts.md，CCR governance 解耦。

### 8.3 `RiskDecision.notes` 写入约定（v1 锁，无 contract 变更）

每条 RiskDecision 的 `notes` 必须包含以下条目（按写入顺序）：

```python
notes = [
    f"risk_engine_version={RISK_ENGINE_VERSION}",
    # confluence advisory (per confluence v0 §7)
    f"confluence_score={candidate.confluence_score}" if candidate.confluence_score is not None
        else "confluence: FAILED or not computed; advisory N/A",
    # daily_loss state
    f"daily_loss_state={account_state.daily_loss_state.value}",
    f"daily_loss_pct_realized={account_state.daily_loss_pct_realized}",
    # cooldown state
    f"cooldown_state={account_state.cooldown_state.value}",
    *([f"cooldown_until_at={account_state.cooldown_until_at.isoformat()}"]
      if account_state.cooldown_state == CooldownState.ACTIVE else []),
    f"consecutive_loss_streak={account_state.consecutive_loss_streak}",
    # dead_man state
    f"dead_man_state={account_state.dead_man_state.value}",
    # concurrent budget
    f"current_concurrent_risk_amount={account_state.current_concurrent_risk_amount}",
    f"max_concurrent_risk_pct={risk_budget.max_concurrent_risk_pct}",
    # point_value 来源
    f"point_value_source={'caller_explicit' if account_state.point_value is not None else 'default_MNQ'}",
    f"effective_point_value={effective_point_value}",
]
```

下游解析（dashboard / retro 脚本）：
```python
def parse_notes(notes: list[str]) -> dict[str, str]:
    return {n.split("=", 1)[0]: n.split("=", 1)[1] for n in notes if "=" in n}
```

### 8.4 CCR draft（如果未来 v1.1 决定扩字段，本 spec 留草稿）

**CCR-PROPOSAL: RiskDecision governance fields**（**不**在本 spec PR 提交，仅留草稿，v1.1 决议时正式起草）：

```text
PROPOSAL: 扩 docs/m1/contracts.md §6.3 RiskDecision:
  - daily_loss_state: "ok" | "breached" | None
  - cooldown_state: "inactive" | "active" | None
  - cooldown_until_at: datetime | None
  - consecutive_loss_streak: int | None
  - dead_man_state: "ok" | "armed" | "fired" | "cleared" | None

Reason: v1 governance state 当前全靠 RiskDecision.notes 字符串前缀写入；
ML / retro 分析需要 strong-typed schema。

Risks:
  - Schema migration on RiskDecision PG/JSON serialization
  - Downstream consumers (paper-sim / order_engine / TradeReview) 不应消费这些字段
    (dead_man_state 是系统级 state, 不是某个 RiskDecision 的属性) — 字段语义需明确
    "本 RiskDecision 写入时刻的 governance 快照"
  - 若 v1.1 加 weekly DD / per-instrument override → 字段集合可能再变

Status: Draft (v1 暂不提交; v1.1 决议时再正式提)
```

### 8.5 不扩 OrderIntent / ExecutionReport 字段 — 但留一个 CCR draft 给 dead-man exit reason

`ExecutionExitReason` 当前枚举（per `contracts.md` §6.5.2.2）：
```text
sl_hit | tp1_hit | tp2_hit | trailing_sl | eod_force_close
```

dead-man 强平产 exit phase ExecutionReport 时**没有合适枚举值**。LEAD 评估：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 复用 `eod_force_close` + 在 audit_log 标 dead_man_triggered | 零 contract churn (v0) | exit_reason 失真 (15:55 vs dead-man 是不同语义) |
| B. 新增 `ExecutionExitReason.dead_man_triggered` (CCR) | 语义正确；audit / retro 直接消费 | 改 contracts.md §6.5.2.2 → CCR；TradeReview / dashboard 同改 |

**LEAD lock**：R2 EXEC 落地时**先用 A**（v0 不破 schema），同 PR 起草 **CCR-PROPOSAL: ExecutionExitReason.dead_man_triggered**（draft 见下），CCR accept 后 R2 follow-up PR 切到 B。

#### 8.5.1 CCR draft — `ExecutionExitReason.dead_man_triggered`

```text
PROPOSAL: 扩 docs/m1/contracts.md §6.5.2.2 ExecutionExitReason 枚举:
  Add value: "dead_man_triggered"
  Trigger condition: dead_man_switch fires; force_close_all_positions emits 
    one exit-phase ExecutionReport per open/partial position with this reason.
  Filled price semantics: bar.close at triggered_at (if last_closed_bar 
    cached; else fallback to OrderIntent.entry_price; never None).
  Filled_quantity: full remaining (entry_filled_quantity - exit_filled_total).
  Status: must be "filled" (never partially_filled — dead-man is full close).
  Triggered_by: EntityRef pointing at audit_log row id (kind="audit_log", 
    context="dead_man_switch").

Reason: dead-man exit reason is currently being smuggled in via eod_force_close 
+ audit_log notes. ML / retro / dashboard analyses need explicit signal.

Risks:
  - PostFillBarStepMonitor test fixtures with eod_force_close need not change
    (bar-step monitor doesn't fire dead_man_triggered).
  - PositionState §7.1.1 mapping table needs row added for dead_man_triggered.
  - TradeReview retro tooling needs reason taxonomy update.

Status: Draft (R2 EXEC 同 PR 起草; spec accept 后 follow-up PR 切换)
```

---

## 9. Failure Semantics

### 9.1 Fail-closed inputs

| Input case | Behavior |
| --- | --- |
| `account_state.account_equity` is None | `needs_review` + `rejection_reasons=["account_equity missing or non-positive"]` |
| `account_state.account_equity <= 0` | 同上 |
| `account_state.point_value` is None and candidate.symbol not in MNQ-default whitelist | `needs_review` + `rejection_reasons=["point_value required for non-MNQ instrument"]` |
| `account_state.point_value <= 0` | `needs_review` + `rejection_reasons=["point_value must be positive"]` |
| `risk_budget.max_risk_pct_per_trade <= 0` | `rejected` + `rejection_reasons=["max_risk_pct_per_trade must be positive"]` |
| `candidate.risk_per_unit <= 0` | `rejected` + `rejection_reasons=["candidate stop distance must be positive"]` |
| `candidate.entry_price <= 0` or `candidate.stop_price <= 0` | `needs_review` + `rejection_reasons=["entry/stop price must be positive"]`（防 broker / paper-sim 失误） |
| `candidate.target_prices` empty | `rejected` + `rejection_reasons=["candidate target_prices required"]`（与 PostFillBarStepMonitor 对齐 — 没 TP 不能后续 monitor） |

### 9.2 reject vs needs_review 语义

| Case | Status | 含义 |
| --- | --- | --- |
| Policy violation (cooldown / daily_loss / max_open / dead_man / max_concurrent) | `rejected` | 业务规则拒绝；ops 不要重发候选 — 等下一次合规窗口 |
| Input validity failure (account_equity / point_value missing / negative) | `needs_review` | 系统配置 / 数据问题；ops 修复后**可以**重发候选 |
| Sizing math reject (`position_size = 0`) | `rejected` | 该 candidate 在当前 risk budget 不可行（SL 太宽 / equity 太小）；不要重发同一候选；可调 budget 或等待更紧 SL setup |
| Confluence score gating fail (v1.1+) | `rejected` (< low threshold) or `needs_review` (low ≤ score < high) | v1 advisory only — v1 不会发生；留 reference |

### 9.3 dead-man trigger vs reject 区别

- **reject**：`RiskDecision.status="rejected"` — 单个 candidate 被拒，不开仓（不影响已 open positions）。
- **dead-man trigger**：`AccountState.dead_man_state="fired"` — 系统级 fire force-close 所有 open / partial positions + 后续候选全 reject 直到 cleared。

二者协同：dead-man fire 后所有候选 `rejected`，但 reject 的 `rejection_reasons[0] == "dead_man_state == fired"`（明确标）；不同于一般 cooldown / daily_loss reject。

### 9.4 Storage / DB connection failure

- PG `daily_pnl_state` / `loss_streak_state` 读取失败 → 走 §4.3.1 / §5.7 fallback path（从 trade_history 重算）；如重算也失败（trade_history 读取也 fail）→ daemon 启动 fail-closed（拒绝 transition into "ready to evaluate candidates" 状态），write critical alert。
- 评估 candidate 时 PG 写入 RiskDecision / audit_log 失败 → fail-closed reject + `rejection_reasons=["governance state persistence unavailable"]`，不"乐观"放行。

### 9.5 Replay determinism

`RiskEngine.evaluate()` 是 pure function：相同输入（candidate + risk_budget + account_state + current_open_positions） → 相同输出。`decided_at` 由 caller 传 deterministic timestamp（同 `snapshot.as_of` 即可）；engine 不调 `datetime.now()`（除非 caller 传 None — fallback to UTC now，但 replay 不应走该路径）。

`force_close_all_positions` 也是 pure：相同输入（reason + open_positions + triggered_at）→ 相同输出。

---

## 10. API 形态

### 10.1 `RiskEngine.evaluate()` v1 签名

```python
# src/ict_trader/risk_engine/engine.py (v1 R1 EXEC 新建)
class RiskEngine:
    """Production-grade risk gate. v1 spec lock — see docs/m2/risk_layer_contract.md."""

    def __init__(self, config: RiskEngineConfig) -> None:
        self.config = config
        self.version = RISK_ENGINE_VERSION

    async def evaluate(
        self,
        candidate: TradeCandidate,
        snapshot: MarketStateSnapshot,
        account_state: AccountState,
        current_open_positions: Iterable[OpenPositionView],
        *,
        risk_budget: RiskBudget,
        decided_at: datetime | None = None,
        correlation_id: str | None = None,
    ) -> RiskDecision:
        """Evaluate a TradeCandidate against v1 5-piece policy.

        See docs/m2/risk_layer_contract.md §1 for invariants and §3 / §4 / §5 / 
        §6 / §7 for individual gate semantics. Returns a frozen RiskDecision.
        """
        ...
```

签名不变量：
- **async**（v1.1 / Stage C broker reconciliation 可能 await broker calls；v1 internal pure compute，但接口锁 async 防 future churn）。
- `current_open_positions` 是 `OpenPositionView` 复用 `execution_engine.post_fill_monitor.OpenPositionView`（避免重复定义）。
- `risk_budget` keyword-only（caller 显式传，不靠 `account_state` 内嵌）。
- `correlation_id` keyword-only optional — caller 传 trace id（paper-run loop 同 bar 同 correlation_id），engine 不消费但写入 `notes`。

### 10.2 `AccountState` shape（详细）

见 §2.3。

### 10.3 `DeadManSwitch.evaluate()` API

```python
# src/ict_trader/dead_man_switch/__init__.py (R2 EXEC 新建)
class DeadManSwitch:
    """Client-side dead-man switch v0. Polls daemon health every health_check_interval_seconds."""

    def __init__(self, config: DeadManSwitchConfig) -> None:
        self.config = config
        self.version = DEAD_MAN_VERSION

    async def evaluate(
        self,
        daemon_state: DaemonState,
        open_positions: Iterable[OpenPositionView],
        *,
        now: datetime,
    ) -> DeadManCheckResult:
        """Check 5 trigger conditions; return DeadManCheckResult (no side effect)."""
        ...

    async def force_close_all_positions(
        self,
        reason: DeadManTriggerReason,
        open_positions: Iterable[OpenPositionView],
        *,
        triggered_at: datetime,
        last_closed_bar_per_symbol: dict[str, Candle],
        raw_ref: EntityRef | None = None,
    ) -> list[ExecutionReport]:
        """Emit exit-phase ExecutionReport for each open/partial position. Pure function."""
        ...
```

`DeadManCheckResult`：
```python
@dataclass(frozen=True)
class DeadManCheckResult:
    fired_reasons: list[DeadManTriggerReason]  # ordered by priority §6.2.1
    primary_reason: DeadManTriggerReason | None  # = fired_reasons[0] if any
    all_satisfied: list[DeadManTriggerReason]  # all matched, not just primary
    next_check_due_at: datetime  # = now + health_check_interval_seconds
```

caller pattern：
```python
# in paper-run daemon health tick
check = await dead_man_switch.evaluate(daemon_state, open_positions, now=now)
if check.primary_reason is not None:
    # write audit log first
    await audit_log_repo.write(...)
    # force close
    reports = await dead_man_switch.force_close_all_positions(
        check.primary_reason, open_positions, triggered_at=now, last_closed_bar_per_symbol=...
    )
    # apply each report to PositionState
    for report in reports:
        await position_repo.apply_execution_report(report, ...)
    # send notification
    await notification_queue.enqueue(...)
    # update AccountState
    account_state = account_state.copy(update={"dead_man_state": DeadManState.FIRED, ...})
```

### 10.4 sync vs async

- `RiskEngine.evaluate()` — async（per §10.1 explanation）。
- `DeadManSwitch.evaluate()` — async（v1.1 broker reconciliation 需 await）。
- `force_close_all_positions` — async（写 audit_log + position_repo 是 I/O）。
- pure compute helpers (`_compute_sizing`, `_check_concurrent_budget`, `_check_cooldown`) — sync（engine 内部 pure 函数）。

### 10.5 不感知 setup_engine / order_engine / detector

`RiskEngine` 只 import：
- `..entry_engine.models.TradeCandidate`
- `..planning.models.RiskBudget`
- `..market_state.models.MarketStateSnapshot`（仅读 candidate-pinned timestamp / symbol，不读 detector 内部）
- `..execution_engine.post_fill_monitor.OpenPositionView`
- `.models.{RiskDecision, AccountState, DailyLossState, CooldownState, DeadManState, ...}`

**禁止** import：
- `..pda_engine.*`（detector 私有）
- `..setup_engine.engine.*`（state machine 私有）
- `..order_engine.*`（risk 在 order 之前）
- `..adapters.broker.*`（Stage C 才接）
- `..llm_provider.*`（v1 不调 LLM）

### 10.6 `OpenPositionView` 复用

R1 EXEC **不**新建 `RiskOpenPositionView`，复用 `execution_engine.post_fill_monitor.OpenPositionView`（per `contracts.md` §6.5.2.3 现有 dataclass）。
- `execution_engine` 已 export；`risk_engine` 直接 import。
- 避免重复定义；语义一致（"open / partial 持仓的公共快照"）。
- 如未来 risk-specific 字段（如 `realized_pnl_so_far`）需要扩 → 在 `OpenPositionView` 加 keyword-only optional 字段（不破 execution_engine 现有 caller）。

---

## 11. Config — `config/risk_params.yaml` v1 shape

### 11.1 现状（v0，由 SOUL drift）

```yaml
# config/risk_params.yaml (v0 现行)
risk:
  per_trade_risk_pct: 2.0           # ← SOUL says 1.0
  daily_loss_limit_pct: 25.0        # ← SOUL says 3.0
  daily_max_trades: 3
  max_concurrent_positions: 2
  consecutive_loss_cooldown:
    enabled: true
    after_losses: 3
    cooldown_minutes: 60
```

**Cross-spec drift**（§16.9 详）：
- SOUL 锁 1% / 3%；现行 yaml 是 2% / 25%。这是历史遗留（早期 IMPLEMENTATION_PLAN Part 1.5 默认值）。
- v1 R1 EXEC 必须**重写** yaml 与 SOUL 对齐 + 加新字段。

### 11.2 v1 锁定 shape

```yaml
# config/risk_params.yaml (v1 R1 EXEC 重写)
risk:
  # SOUL lock: 1% per trade / 3% daily / 1:2 RR (ICT 纪律预置)
  max_risk_pct_per_trade: 1.0       # 单笔风险 (per RiskBudget.max_risk_pct_per_trade)
  max_daily_loss_pct: 3.0           # 日累计 realized PnL 下限 (signed; 写正数, engine 内部转 -3.0)

  # v1 multi-setup same-bar concurrent budget
  max_concurrent_risk_pct: 5.0      # = 5 倍单笔 = 5 个并发 1% 仓 (LEAD lock)

  # max open positions count cap (v0 carry-over; 与 max_concurrent_risk_pct 协同)
  max_open_positions: 5             # int cap; 超出此数即使预算够也不开
  daily_max_trades: 10              # int cap; 超出此数即使前面 win 也不开 (含 win 在内)

  # RR ratio (advisory only in v1 — TradeCandidate.target_prices 已锁 1:2 RR via setup_engine)
  min_rr_ratio: 2.0                 # SOUL lock; v1 advisory 写 notes (如果首 TP < 2× SL distance 则警告)

  # Consecutive loss cooldown
  consecutive_loss_cooldown:
    enabled: true
    streak_threshold: 3             # >= 3 连亏触发
    cooldown_minutes: 60            # 触发后冷静 60min
    reset_on_win: true              # win 即 streak=0 (LEAD lock; per §5.3)

  # Daily reset anchor
  daily_reset:
    timezone: "America/New_York"
    reset_time: "06:00"             # 06:00 ET (per scheduler spec)

  # Point value defaults (CCR-0004 pending; v1 仍是 caller 显式传 + MNQ default)
  point_value_defaults:
    MNQ: 2.0
    NQ: 20.0
    MES: 5.0
    ES: 50.0
    MYM: 0.5
    YM: 5.0
    # 其他 symbol caller 必须显式传; CCR-0004 accept 后切到 InstrumentMetadata registry

  # Dead-man switch
  dead_man_switch:
    enabled: true
    health_check_interval_seconds: 15   # daemon poll cadence
    heartbeat_dead_after_seconds: 120
    scheduler_stuck_threshold_seconds: 180
    pg_dead_after_seconds: 60
    sl_breach_unfired_check: false      # v0 paper-sim disabled; Stage C broker enables
    auto_recover: false                 # v0 fired 状态人工 / 重启清除

  # Risk engine versioning
  risk_engine_version: "v1.0"
  dead_man_engine_version: "v0.1"

  # Logging / observability
  observability:
    metrics_enabled: true
    structured_log_level: "INFO"
    audit_log_severity_default: "info"
    audit_log_severity_dead_man: "critical"
```

### 11.3 `!env` override

R1 EXEC 支持 `!env` YAML tag（per `system.yaml` 现有 pattern）：
```yaml
risk:
  max_risk_pct_per_trade: !env RISK_PER_TRADE_PCT?1.0      # default 1.0 if env not set
  max_daily_loss_pct: !env RISK_DAILY_LOSS_PCT?3.0
  dead_man_switch:
    enabled: !env DEAD_MAN_ENABLED?true
```

### 11.4 Hot reload 边界

R1 EXEC 锁定（v1 hot-reload 限制）：
- ✅ `max_risk_pct_per_trade` / `max_daily_loss_pct` / `max_concurrent_risk_pct` / `streak_threshold` / `cooldown_minutes`：可 hot-reload（`paper-run reload` CLI 触发）。新值仅作用于 *新候选评估*，不回填已写 RiskDecision。
- ❌ `dead_man_switch.enabled`：**不**支持 hot-reload；启停 dead-man 需重启 daemon（safety-first — hot toggle 风险大）。
- ❌ `daily_reset.timezone` / `daily_reset.reset_time`：**不**支持 hot-reload；需重启（reset cron 已 schedule，避免 mid-day re-anchor）。
- ❌ `risk_engine_version`：**不**支持 hot-reload；版本字段写入 RiskDecision，hot-reload 会让 ledger 同 risk session 出现两个 version。

### 11.5 SOUL 默认 vs 现行 yaml drift（§16.9 cross-flag）

| Param | SOUL | risk_params.yaml v0 | v1 lock | 修正路径 |
| --- | --- | --- | --- | --- |
| max_risk_pct_per_trade | 1.0 | 2.0 (per_trade_risk_pct) | 1.0 | R1 EXEC yaml 重写 |
| max_daily_loss_pct | 3.0 | 25.0 (daily_loss_limit_pct) | 3.0 | R1 EXEC yaml 重写 |
| min_rr_ratio | 2.0 | (无字段) | 2.0 (advisory) | R1 EXEC yaml 加字段 |
| streak_threshold | (未明锁) | 3 | 3 | 不变 |
| cooldown_minutes | (未明锁) | 60 | 60 | 不变 |
| max_concurrent_risk_pct | (未明锁; LEAD lock 5.0) | (无字段) | 5.0 | R1 EXEC yaml 加字段 |

R1 EXEC 同 PR：
- 重写 `config/risk_params.yaml` 与 v1 lock 对齐。
- 同步更新 `instructions/Project_Memory_and_Strategy.md` Part 5.4 风控默认值段（2.0 → 1.0, 25.0 → 3.0）。
- 同步更新 `docs/IMPLEMENTATION_PLAN.md` Part 1.5（如有 1.5 段提到默认值）— LEAD 评估不必动 IMPLEMENTATION_PLAN（baseline 文档，per CLAUDE.md），改 Project_Memory_and_Strategy.md 即可。
- audit_log warning 在启动时 yaml 与 spec 锁不一致时 fail-closed（防回退）。

---

## 12. Test 策略

### 12.1 Unit（必须，R1 EXEC 落）

#### 12.1.1 Sizing 公式 boundary

```python
# tests/unit/risk_engine/test_sizing_boundary.py
@pytest.mark.parametrize("equity,risk_pct,sl,pv,expected_size,expected_status", [
    (Decimal("100000"), Decimal("1.0"), Decimal("15"), Decimal("2"), Decimal("33"), "approved"),
    (Decimal("100000"), Decimal("1.0"), Decimal("250"), Decimal("2"), None, "rejected"),  # size=0
    (Decimal("10000"), Decimal("1.0"), Decimal("100"), Decimal("2"), None, "rejected"),  # size=0 boundary
    (Decimal("100000"), Decimal("1.0"), Decimal("0"), Decimal("2"), None, "rejected"),  # SL=0
    (Decimal("100000"), Decimal("1.0"), Decimal("15"), Decimal("20"), Decimal("3"), "approved"),  # big NQ
    (None, Decimal("1.0"), Decimal("15"), Decimal("2"), None, "needs_review"),  # equity missing
    (Decimal("0"), Decimal("1.0"), Decimal("15"), Decimal("2"), None, "needs_review"),  # equity=0
    (Decimal("100000"), Decimal("0"), Decimal("15"), Decimal("2"), None, "rejected"),  # risk_pct=0
])
async def test_sizing_boundary(equity, risk_pct, sl, pv, expected_size, expected_status):
    ...
```

#### 12.1.2 Daily loss state machine

```python
# tests/unit/risk_engine/test_daily_loss_governor.py
async def test_breach_triggered_at_3pct():
    # 累加 -3.1% closed pnl → state="breached"
    ...
async def test_breach_frozen_within_session():
    # breach 后 win → state remains "breached" until next 06:00 ET reset
    ...
async def test_reset_cron_clears_state():
    # 06:00 ET reset → state="ok", session_open_equity = current
    ...
async def test_breach_threshold_boundary():
    # -3.0% (==) → breach; -2.99% → not breach
    ...
```

#### 12.1.3 Cooldown state machine

```python
# tests/unit/risk_engine/test_cooldown_state_machine.py
async def test_3_consecutive_losses_trigger_cooldown():
    ...
async def test_win_resets_streak():
    ...
async def test_cooldown_natural_expiry():
    # cooldown_until_at <= now → state="inactive", streak unchanged
    ...
async def test_cooldown_extension_on_4th_loss_during_cooldown():
    # cooldown active 期间又 closed loss → streak=4, cooldown_until_at extended
    ...
async def test_streak_does_not_reset_across_session():
    # 06:00 ET reset 不动 streak
    ...
```

#### 12.1.4 Dead-man trigger conditions

```python
# tests/unit/dead_man_switch/test_trigger_conditions.py
async def test_quantity_mismatch_fires():
    ...
async def test_heartbeat_dead_fires():
    ...
async def test_scheduler_stuck_fires():
    ...
async def test_pg_dead_fires():
    ...
async def test_sl_breach_unfired_paper_sim_never_fires():
    # paper-sim 路径下永不 fire (broker only)
    ...
async def test_priority_order():
    # 多条件同时满足时按 §6.2.1 priority order
    ...
async def test_force_close_emits_exit_reports():
    # force_close_all_positions 产 N 份 exit phase ExecutionReport (one per open position)
    ...
async def test_force_close_uses_last_closed_bar():
    # avg_fill_price = bar.close 优先;无 bar 时 fallback to entry_price
    ...
async def test_dead_man_state_transition():
    # OK → FIRED → CLEARED → OK
    ...
```

#### 12.1.5 Multi-setup concurrent budget

```python
# tests/unit/risk_engine/test_multi_setup_competition.py
async def test_concurrent_budget_first_in_first_out():
    # 4 candidates (sorted by confluence_score DESC); first 3 approved, 4th reject "max_concurrent_risk_pct exceeded"
    ...
async def test_concurrent_budget_at_cap_boundary():
    # cumulative == cap → approve; cumulative > cap → reject
    ...
async def test_concurrent_budget_existing_positions_count():
    # current_concurrent_risk_amount=$3000, cap=$5000, candidate_max_loss=$1000 → approve;
    # next candidate $1000 → approve (=$5000 == cap); next candidate $1 → reject
    ...
```

#### 12.1.6 Confluence advisory (v1 carry-over from v0)

```python
async def test_confluence_score_written_to_notes():
    # candidate.confluence_score = 0.78 → notes contain "confluence_score=0.78"
    ...
async def test_confluence_none_written_to_notes():
    # candidate.confluence_score = None → notes contain "confluence: FAILED or not computed; advisory N/A"
    ...
async def test_confluence_score_does_not_gate():
    # v1: 即使 confluence_score=0.05 也 approved (advisory only)
    ...
```

### 12.2 Property-based（hypothesis，R1 EXEC 落）

```python
# tests/property/risk_engine/test_sizing_invariants.py
from hypothesis import given, strategies as st
from decimal import Decimal

@given(
    equity=st.decimals(min_value=Decimal("100"), max_value=Decimal("10000000"), places=2),
    risk_pct=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("10.0"), places=2),
    sl=st.decimals(min_value=Decimal("0.01"), max_value=Decimal("1000"), places=2),
    pv=st.decimals(min_value=Decimal("0.5"), max_value=Decimal("100"), places=2),
)
async def test_sizing_never_exceeds_max_loss(equity, risk_pct, sl, pv):
    """Property: position_size * sl * pv <= account_equity * risk_pct / 100 (strict)."""
    decision = await risk_engine.evaluate(...)
    if decision.status == "approved":
        actual_risk = decision.position_size * sl * pv
        max_loss = equity * risk_pct / Decimal("100")
        assert actual_risk <= max_loss

@given(losses=st.lists(st.decimals(min_value=Decimal("-1000"), max_value=Decimal("0"))))
async def test_daily_loss_pct_monotonic_non_increasing(losses):
    """Property: cumulating losses → daily_loss_pct_realized monotonic decreasing."""
    ...

@given(...)
async def test_cooldown_until_at_only_extends(...):
    """Property: cooldown_until_at can extend during cooldown but never recede."""
    ...

@given(...)
async def test_force_close_exit_qty_equals_remaining(...):
    """Property: force_close exit phase ExecutionReport.filled_quantity == 
    OpenPositionView.entry_filled_quantity - exit_filled_total."""
    ...
```

### 12.3 Integration（R1 + R2 EXEC 落）

```python
# tests/integration/risk_engine/test_5_piece_pipeline.py
async def test_e2e_setup_to_order_with_risk_v1():
    """End-to-end: setup_engine → confluence_engine → entry_engine.candidates → 
    risk_engine v1 → order_engine. Verify approved RiskDecision drives OrderIntent.quantity 
    correctly; rejected decision blocks order.status=ready."""
    ...

async def test_multi_setup_same_bar_competition():
    """4 setups same bar → confluence sort → risk evaluate → first 3 approved, 4th rejected 
    'max_concurrent_risk_pct exceeded'."""
    ...

async def test_3_consecutive_losses_blocks_4th_candidate():
    """3 closed losses → cooldown active → 4th candidate rejected 'consecutive_loss_cooldown active'; 
    wait 60min → cooldown inactive → 5th candidate approved."""
    ...

async def test_daily_loss_breach_blocks_remainder_of_session():
    """Cumulate -3.1% PnL → state=breached → all subsequent candidates rejected; 
    06:00 ET reset → candidates resume."""
    ...

async def test_dead_man_force_close_chain():
    """Inject quantity_mismatch → DeadManSwitch.evaluate fires → force_close_all_positions emits 
    N exit ExecutionReport → apply_execution_report_to_position_state closes N PositionState → 
    audit_log written → notification enqueued → next candidate rejected 'dead_man_state == fired'."""
    ...
```

### 12.4 Acceptance（R3 EXEC 落，QA-replay）

```python
# tests/acceptance/risk_engine/test_v1_acceptance.py
async def test_acceptance_NQ_unicorn_replay_with_v1_risk():
    """Replay M1 NQ Unicorn fixture with risk_engine v1; verify:
    - position_size > 0 across all approved decisions
    - max_loss <= 1% account_equity strict
    - confluence_score persisted in notes
    - no governance reject in baseline fixture (clean session)
    """
    ...

async def test_acceptance_synthetic_3_loss_streak_triggers_cooldown():
    """Synthetic fixture: 3 closed losses within 30min → cooldown active for 60min → 
    candidates blocked → cooldown expires → candidates resume."""
    ...

async def test_acceptance_dead_man_quantity_mismatch_chain():
    """Synthetic fixture: paper-sim accept fill with quantity != position_size → 
    DeadManSwitch fires → force-close → audit + notification verified."""
    ...

async def test_acceptance_06_00_ET_daily_reset():
    """Synthetic fixture: breach -3.1% at 14:00 ET → all candidates rejected → 
    cron tick 06:00 ET next day → state reset → candidates resume."""
    ...
```

### 12.5 Coverage 期望

- Unit: 100% statement coverage on `risk_engine/` + `dead_man_switch/`（pure compute paths 完全可达）。
- Property: ≥4 invariants（sizing / daily_loss / cooldown / force_close）。
- Integration: ≥5 scenarios（happy path + 4 governance gates）。
- Acceptance: ≥4 scenarios（M1 fixture replay + 3 synthetic governance triggers）。
- Total v1 test count target: ≥40 (unit) + ≥4 (property) + ≥5 (integration) + ≥4 (acceptance) = ≥53 tests.

---

## 13. Observability

### 13.1 Prometheus metrics（R1 EXEC 落，参 `cli_layer_contract.md` §X scrape 风格）

```python
# src/ict_trader/risk_engine/metrics.py (R1 EXEC 落)
from prometheus_client import Counter, Gauge, Histogram

RISK_DECISION_OUTCOME_TOTAL = Counter(
    "risk_decision_outcome_total",
    "Risk evaluation outcome by symbol and outcome status",
    labelnames=["symbol", "setup_model", "outcome"],  # outcome ∈ approved|rejected|needs_review
)

DAILY_LOSS_PCT_CURRENT = Gauge(
    "daily_loss_pct_current",
    "Current daily realized PnL pct (signed; negative on loss) per symbol/account",
    labelnames=["symbol"],
)

CONSECUTIVE_LOSS_STREAK = Gauge(
    "consecutive_loss_streak",
    "Current consecutive loss streak count",
    labelnames=["symbol"],
)

COOLDOWN_ACTIVE_MINUTES_REMAINING = Gauge(
    "cooldown_active_minutes_remaining",
    "Minutes remaining until cooldown_until_at; 0 when inactive",
    labelnames=["symbol"],
)

DEAD_MAN_TRIGGERED_TOTAL = Counter(
    "dead_man_triggered_total",
    "Cumulative dead-man fire events by reason",
    labelnames=["reason"],  # quantity_mismatch | daemon_heartbeat_dead | scheduler_stuck | pg_dead | sl_breach_unfired
)

POSITION_SIZE_DISTRIBUTION = Histogram(
    "position_size_distribution",
    "Approved position sizes (integer contracts) by symbol/setup_model",
    labelnames=["symbol", "setup_model"],
    buckets=(1, 2, 3, 5, 10, 20, 50, 100, 250),
)

RISK_DECISION_LATENCY_SECONDS = Histogram(
    "risk_decision_latency_seconds",
    "Latency of RiskEngine.evaluate() per call",
    labelnames=["outcome"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0),
)

CONCURRENT_RISK_PCT_CURRENT = Gauge(
    "concurrent_risk_pct_current",
    "Current concurrent risk amount as pct of account_equity",
)
```

### 13.2 Histogram 解读 (dashboard 期望)

- `position_size_distribution{symbol="MNQ",setup_model="UNICORN"}` p50 应在 `account_equity * 1% / (avg_SL_distance * 2)` 附近；p95 ≤ 5× p50（防 size 飙升 bug）。
- `risk_decision_latency_seconds` p99 < 50ms（pure compute，no I/O；如 PG 写在 critical path 则 p99 < 200ms）。
- `dead_man_triggered_total{reason="*"}` rate 在生产环境应 = 0；非 0 = 系统级告警。

### 13.3 Structured logging（structlog）

```python
# every RiskEngine.evaluate(): one log line
logger.info(
    "risk.evaluated",
    candidate_id=str(candidate.id),
    setup_model=setup.setup_model.value,
    symbol=candidate.symbol,
    outcome=decision.status.value,
    position_size=str(decision.position_size) if decision.position_size else None,
    rejection_reasons=decision.rejection_reasons,
    confluence_score=str(candidate.confluence_score) if candidate.confluence_score else None,
    daily_loss_pct=str(account_state.daily_loss_pct_realized),
    consecutive_loss_streak=account_state.consecutive_loss_streak,
    cooldown_state=account_state.cooldown_state.value,
    dead_man_state=account_state.dead_man_state.value,
    correlation_id=correlation_id,
    risk_engine_version=RISK_ENGINE_VERSION,
)

# every DeadManSwitch fire: one log line at WARN level
logger.warning(
    "risk.dead_man.fired",
    primary_reason=primary_reason.value,
    all_satisfied=[r.value for r in all_satisfied],
    open_positions_count=len(open_positions),
    force_close_count=len(reports),
    triggered_at=triggered_at.isoformat(),
    correlation_id=correlation_id,
    dead_man_engine_version=DEAD_MAN_VERSION,
)
```

### 13.4 audit_log（per `storage_layer_contract.md` 通用 audit_log 表）

每个 RiskDecision 同步写一条 `audit_log` row：
```python
await audit_log_repo.write(AuditLogEntry(
    stage="risk",
    action=f"risk_decision_{decision.status.value}",
    correlation_id=correlation_id,
    metadata={
        "candidate_id": str(candidate.id),
        "outcome": decision.status.value,
        "position_size": str(decision.position_size) if decision.position_size else None,
        "rejection_reasons": decision.rejection_reasons,
        "notes": decision.notes,
    },
    severity="info" if decision.status == "approved" else "warning",
    timestamp=decision.decided_at,
))
```

dead-man fire 写 `severity="critical"`（per §6.4.1）。

### 13.5 Notification（per `notification_layer_contract.md`）

- `dead_man_triggered` event_kind → `severity="critical"` → 飞书 critical 路由（不入 normal queue 排队，立即推送）。
- `daily_loss_breached` event_kind → `severity="warning"` → normal queue（5min 内推送）— 让 ops 知道当日已 breach。
- `cooldown_activated` event_kind → `severity="info"` → normal queue。
- `risk_engine_version_mismatch`（启动时 yaml ↔ spec 锁版本不一致）→ `severity="critical"` → 飞书 critical 路由 + daemon fail-closed startup。

新 event_kind（`dead_man_triggered` / `daily_loss_breached` / `cooldown_activated` / `risk_engine_version_mismatch`）由本 spec 起草，notification spec follow-up patch 落（不需 CCR — `event_kind` 是开放枚举，per notification spec — §16.7 cross-spec drift flag）。

---

## 14. Versioning

### 14.1 `risk_engine_version` 字符串约定

- v1 锁定 `"v1.0"`。
- 五件套公式或不变量任一变更 → bump major（`"v2.0"`）。
- 阈值 / 默认值 yaml-only 变更 → 不 bump。
- 五件套之外新增维度（如 weekly DD）→ bump minor（`"v1.1"`）。
- 修 bug（如 `floor` rounding 错） → bump patch（`"v1.0.1"`）。

### 14.2 `dead_man_engine_version`

独立版本（dead-man 独立模块，不绑 risk_engine）：
- v0 锁 `"v0.1"`。
- 触发条件集合变更 → bump major。
- 阈值 / 优先级调整 → bump minor。
- 修 bug → bump patch。

### 14.3 `risk_engine_version_pin` 校验

paper-run daemon 启动时校验 `config/risk_params.yaml` 的 `risk_engine_version` 与代码 `RISK_ENGINE_VERSION` 常量一致；不一致 → fail-closed startup + critical notification。这防止 yaml 改了 version 但代码未升 / 反之。

### 14.4 历史 RiskDecision frozen

`RiskDecision` model_config `frozen=True`（v0 已锁）；写入即不可变。版本字段 `notes[0]` 永不回填。版本对比由 retro / dashboard 解析 `notes` 字符串前缀。

### 14.5 Version compare 工具留 future

v1 不提供"用 v2 重新跑历史 v1 RiskDecision 看哪些会变"的工具；retro 阶段由分析脚本临时实现。

---

## 15. INN-EXEC 切分

### 15.1 切分原则

- **R1 = FLOW (sizing + governor + cooldown + multi-setup policy + risk_engine 重构)**：核心 risk_engine 重写 v1，落 sizing fail-closed + daily loss governor + cooldown state machine + multi-setup concurrent budget + RiskDecision.notes 写入约定 + risk_params.yaml v1 重写 + RiskEngine.evaluate() async API + 全 unit + property test。
- **R2 = FLOW (dead_man_switch impl + paper-sim integration + notification + audit_log wire)**：dead_man_switch v0 模块从 0 LOC stub 落到完整 5 触发条件 + force_close_all_positions API + paper-run daemon 集成 + audit_log + notification + dead_man_state 持久化（in-memory + 重算 fallback；storage CCR 后切 PG）+ 全 unit + integration test。
- **R3 = QA (integration + acceptance + 状态机 / 触发链 regression)**：跑 acceptance 矩阵，含 M1 NQ Unicorn fixture 回放 + 3 套 synthetic governance 触发 fixture（cooldown / daily_loss / dead-man）；写 acceptance 测试 + regression baseline；产出"v1 paper-live readiness report"。

### 15.2 R1 详细切分（FLOW，`ict-trading-flow`）

#### 15.2.1 R1 issue 描述（参考，由 Main Session Claude 在 dispatch 时填）

```text
## 目标
按 docs/m2/risk_layer_contract.md v1 spec 落地 Risk Manager v1 五件套核心 (sizing 强制 enforce / daily loss governor / consecutive loss cooldown / multi-setup concurrent budget / RiskDecision.notes 写入约定)。本 issue 不涉及 dead_man_switch (R2 owns) 也不涉及 acceptance fixture (R3 owns)。

## 输入 (强制阅读)
1. docs/m2/risk_layer_contract.md §1-§5, §7-§9, §10.1-§10.2, §11, §13.1-§13.4, §14
2. docs/m1/contracts.md §2.6 / §6.3 / §6.3.1
3. docs/m2/confluence_layer_contract.md §7 / §8 (confluence advisory + sort 协同)
4. src/ict_trader/risk_engine/evaluator.py (read only baseline)
5. src/ict_trader/risk_engine/models.py (read only baseline)
6. config/risk_params.yaml (要重写)

## 写域
- src/ict_trader/risk_engine/engine.py (新建; RiskEngine class)
- src/ict_trader/risk_engine/models.py (扩 AccountState / DailyLossState / CooldownState / DeadManState enum; 不动 RiskDecision)
- src/ict_trader/risk_engine/governor.py (新建; daily loss + cooldown 状态机 helpers)
- src/ict_trader/risk_engine/evaluator.py (改; v0 evaluate_trade_candidate internally delegate to RiskEngine.evaluate)
- src/ict_trader/risk_engine/metrics.py (新建; Prometheus metrics)
- config/risk_params.yaml (重写; SOUL 1% / 3% 对齐)
- instructions/Project_Memory_and_Strategy.md Part 5.4 (修正 default value drift)
- tests/unit/risk_engine/* (新建; 全部 unit)
- tests/property/risk_engine/* (新建; ≥4 properties)

## 不负责
- ❌ src/ict_trader/dead_man_switch/* (R2 owns)
- ❌ paper-run daemon 集成 (R2 owns; R1 仅 risk_engine 自己 unit + property)
- ❌ audit_log / notification 实际写入 (R2 owns; R1 stub interface)
- ❌ acceptance 测试 (R3 owns)
- ❌ docs/m1/contracts.md 改字段 (CCR draft only, 不私改)
- ❌ docs/m2/confluence_layer_contract.md 改 (引用既有锁)
- ❌ docs/m2/storage_layer_contract.md 改 (CCR draft 留 follow-up)
- ❌ docs/m2/notification_layer_contract.md 改 event_kind 枚举 (R2 owns)

## 验收
- 所有 §12.1 unit + §12.2 property test 通过
- pytest -q 通过率 100%
- mypy --strict 通过
- ruff check 通过
- config/risk_params.yaml 与 §11.2 lock 一字对齐
- RiskEngine.evaluate() 签名与 §10.1 一字对齐
- AccountState shape 与 §2.3 一字对齐
- Project_Memory_and_Strategy.md Part 5.4 default values 与 SOUL (1% / 3%) 对齐
- v0 evaluate_trade_candidate 仍可调 (向后兼容 — caller migration 在 R1 同 PR 完成 paper-run daemon)

## Activity Attribution
- Activity Actor: ict-trading-flow
- Approved By: User (P0 + 叙事 P1 排序通过)
- Dispatched by: Main Session Claude
```

### 15.3 R2 详细切分（FLOW，`ict-trading-flow`）

#### 15.3.1 R2 issue 描述（参考）

```text
## 目标
按 docs/m2/risk_layer_contract.md v1 spec 落地 dead_man_switch v0 模块 + paper-run daemon 集成 + audit_log + notification wire。本 issue 依赖 R1 (RiskEngine 已落) merged。

## 输入 (强制阅读)
1. docs/m2/risk_layer_contract.md §6, §10.3-§10.6, §13.4-§13.5
2. src/ict_trader/dead_man_switch/__init__.py (0 LOC stub, 确认空白)
3. src/ict_trader/execution_engine/post_fill_monitor.py (复用 OpenPositionView + ExecutionReport 路径)
4. src/ict_trader/trade_manager/lifecycle.py (apply_execution_report_to_position_state 复用)
5. docs/m2/notification_layer_contract.md (event_kind 注册位置)
6. docs/m2/storage_layer_contract.md (audit_log 通用表)

## 写域
- src/ict_trader/dead_man_switch/__init__.py (从 0 LOC 落到完整模块; DeadManSwitch class + force_close_all_positions API + DeadManTriggerReason enum + DeadManCheckResult dataclass + DeadManSwitchConfig dataclass + DaemonState dataclass)
- src/ict_trader/dead_man_switch/triggers.py (新建; 5 触发条件 helper)
- src/ict_trader/dead_man_switch/metrics.py (新建; dead_man_triggered_total counter)
- src/ict_trader/cli/paper_run.py (集成 dead_man_switch 健康检查到主循环)
- docs/m2/notification_layer_contract.md (R2 同 PR patch event_kind 枚举注册新 4 个 — dead_man_triggered / daily_loss_breached / cooldown_activated / risk_engine_version_mismatch)
- tests/unit/dead_man_switch/* (新建; 5 触发 + force_close + 状态机)
- tests/integration/dead_man_switch/* (新建; paper-run E2E)

## 不负责
- ❌ R1 已落的 risk_engine (不动)
- ❌ acceptance fixture (R3 owns)
- ❌ docs/m1/contracts.md ExecutionExitReason 扩 (CCR draft 起草; v0 复用 eod_force_close + audit notes)
- ❌ live broker dead-man heartbeat (Stage C scope)
- ❌ PG daily_pnl_state / loss_streak_state 表迁移 (storage CCR follow-up)

## 验收
- 所有 §12.1.4 + §12.3 unit + integration test 通过
- pytest -q 通过率 100%
- mypy --strict 通过
- ruff check 通过
- DeadManSwitch.evaluate() 签名与 §10.3 一字对齐
- force_close_all_positions API 与 §6.3 一字对齐
- audit_log 写入 stage="dead_man_switch" + severity="critical"
- notification_queue enqueue event_kind="dead_man_triggered" + routing="critical_only"
- 5 触发条件全部覆盖单测
- CCR draft "ExecutionExitReason.dead_man_triggered" 已起草 (docs/m1/contract_change_requests.md 新增 §X)

## Activity Attribution
- Activity Actor: ict-trading-flow
- Approved By: User
- Dispatched by: Main Session Claude
```

### 15.4 R3 详细切分（QA-replay，`ict-qa-replay`）

#### 15.4.1 R3 issue 描述（参考）

```text
## 目标
按 docs/m2/risk_layer_contract.md v1 spec §12.4 落地 acceptance fixture + regression baseline + paper-live readiness report。本 issue 依赖 R1 + R2 merged。

## 输入 (强制阅读)
1. docs/m2/risk_layer_contract.md §12 (test 策略)
2. R1 + R2 落地的 risk_engine + dead_man_switch
3. tests/integration/test_e2e_setup_pipeline.py (M1 fixture 风格参照)
4. tests/acceptance/* (M1 acceptance 风格参照)

## 写域
- tests/acceptance/risk_engine/test_v1_acceptance.py (新建; 4 acceptance scenarios)
- tests/acceptance/risk_engine/fixtures/* (新建; synthetic 3-loss-streak / -3.1pct daily-breach / quantity-mismatch dead-man fixture)
- docs/m2/risk_v1_paper_live_readiness_report.md (新建; readiness 评估)
- docs/m1/architecture_lead_memory.md (R3 同 PR 加段 "v1 risk readiness")

## 不负责
- ❌ R1 / R2 代码改 (regression 发现 bug 升 blocker 给 R1 / R2 owner)
- ❌ live broker readiness (Stage C scope)
- ❌ docs/m1/m1_acceptance_declaration.md 改 (R3 not in scope)

## 验收
- 4 acceptance test (NQ Unicorn fixture replay + 3 synthetic governance) 全 pass
- regression baseline 提交 (test fixture + expected output JSON)
- paper-live readiness report 完成 (5 件套验证 + dead-man 验证 + cross-spec drift 已修)
- architecture_lead_memory.md 更新

## Activity Attribution
- Activity Actor: ict-qa-replay
- Approved By: User
- Dispatched by: Main Session Claude
```

### 15.5 切分依赖关系

```text
R1 (risk_engine 重构)
    |
    | (R1 merged before R2)
    v
R2 (dead_man_switch + paper-run integration)
    |
    | (R2 merged before R3)
    v
R3 (acceptance + readiness report)
    |
    v
M2 paper-live "v1 risk on" 上线 (User 拍板)
```

R1 + R2 不可并行：R2 集成依赖 R1 的 RiskEngine 接口 stable + AccountState 已建。

R1 阶段也不能 fully 并行其他 M2 stream（confluence / storage 等）— 因为 R1 改 `risk_params.yaml` 与 `Project_Memory_and_Strategy.md`，与其他 M2 stream 可能在同一文件冲突。Main Session Claude 在 dispatch R1 前清完邻近 stream merge queue。

R3 可在 R2 merged 后立刻并行 storage CCR / notification CCR follow-up。

---

## 16. Cross-spec Drift Flag（按 INN-135 / INN-137 / INN-138 模式只 flag 不私改）

### 16.1 `docs/m1/contracts.md` §6.3 RiskDecision 字段是否扩

**Drift**：v1 governance 状态（cooldown / daily_loss / streak / dead_man_state）当前全靠 `RiskDecision.notes` 字符串前缀写入；ML / retro / dashboard 解析需 strong-typed schema。

**v1 处理**：§8.2 LEAD lock — v1 不扩 contracts.md。
**Future**：v1.1 决议时正式起草 CCR-PROPOSAL（§8.4 已留 draft）。

### 16.2 `docs/m1/contracts.md` §2.6 RiskBudget 字段是否扩

**Drift**：`RiskBudget` 当前 4 字段（`max_risk_pct_per_trade` / `max_daily_loss_pct` / `max_open_positions` / `allow_new_positions`），不含 `consecutive_loss_streak_threshold` / `cooldown_minutes` / `max_concurrent_risk_pct`。

**v1 处理**：§2.2 LEAD lock — v1 不扩 RiskBudget；用 yaml + RiskEngineConfig（risk_engine package 内部）承载这些参数。`RiskBudget` 保持 *static policy contract*。
**Future**：v1.1 / v2 真要把这些参数共享到其他 context（如 broker side echo）→ CCR。

### 16.3 `docs/m2/confluence_layer_contract.md` §7.3 v1 advisory → gating

**Drift**：confluence v0 spec §7.3 留 "v1 risk_engine 引入 confluence_score < threshold → reject" 路径；本 spec v1 **保留 advisory** 行为，不 gate。

**v1 处理**：§3.5 LEAD lock — v1 advisory；gating 留 v1.1 + confluence v1 spec revision 联合 CCR。
**Future**：confluence v1 spec revision 时同步起草 risk v1.1 spec revision，二者必须同 PR / 同 CCR 落地（防 confluence v1 上 gating 但 risk v1 未读阈值）。

### 16.4 `docs/m2/confluence_layer_contract.md` §8.6 sort override 锁定

**Drift**：confluence v0 §8.6 留 hook："Risk Manager v1 可能 override sort"。

**v1 处理**：§7.4 LEAD lock — v1 **不** override；保持 confluence_score DESC + ties tie-break。
**Future**：v1.1 risk-amount-aware sort（"低 max_loss 优先"）或 equal-split sort（"等比拆分 size"）需要 CCR + confluence spec 联合 review。

### 16.5 `docs/m2/storage_layer_contract.md` 新增 PG 表

**Drift**：本 spec §4.3 + §5.7 锁两张新表 shape：
- `daily_pnl_state` (跨日 reset / breach 状态)
- `loss_streak_state` (单 row 系统级)

storage_layer_contract.md 当前不含这两表；PG migration 由 storage spec follow-up CCR 落。

**v1 处理**：本 spec 锁 shape；R1 EXEC 走 in-memory + trade_history 重算 fallback path（不 block 在 storage CCR）；storage CCR accept 后 R1 follow-up PR 切 PG read。

### 16.6 `docs/m2/cli_layer_contract.md` paper-run lifecycle dead-man wire

**Drift**：cli_layer_contract.md §3.4 paper-run lifecycle 当前不含 `dead_man_switch.evaluate()` 健康检查 tick。

**v1 处理**：R2 EXEC 同 PR patch cli_layer_contract.md §3.4 增加 dead-man tick + health_check_interval_seconds 段；不需 CCR（cli spec 由 cli_layer_contract.md owner 维护）。
**Cross-flag**：R2 PR 必须包含 cli spec 的 patch；reviewer 检查。

### 16.7 `docs/m2/notification_layer_contract.md` event_kind 新增

**Drift**：notification spec 当前 event_kind 枚举不含 `dead_man_triggered` / `daily_loss_breached` / `cooldown_activated` / `risk_engine_version_mismatch`。

**v1 处理**：R2 EXEC 同 PR patch notification spec 加这 4 个 event_kind + critical routing 配置；不需 CCR（event_kind 是开放枚举）。

### 16.8 `docs/m2/scheduler_layer_contract.md` daily reset cron

**Drift**：scheduler spec 不含 `risk_engine.governor.reset_daily_loss_state` 06:00 ET cron。

**v1 处理**：R1 EXEC 同 PR patch scheduler spec 加 cron entry；不需 CCR（cron job list 是开放注册表）。

### 16.9 `config/risk_params.yaml` ↔ SOUL drift（**最重要**）

**Drift**（§11.5 详）：
| Param | SOUL | yaml v0 | v1 lock |
| --- | --- | --- | --- |
| max_risk_pct_per_trade | 1.0 | 2.0 | 1.0 |
| max_daily_loss_pct | 3.0 | 25.0 | 3.0 |
| min_rr_ratio | 2.0 | (无) | 2.0 |
| max_concurrent_risk_pct | (LEAD lock 5.0) | (无) | 5.0 |

**v1 处理**：R1 EXEC 同 PR 重写 yaml + 修正 `Project_Memory_and_Strategy.md` Part 5.4。
**Critical**：这是 SOUL "纪律预置 = 引擎出厂默认" 的物理化 — 没修就等于 v1 上线但 yaml 还跑 2% / 25%，纪律预置失效。R1 PR review 时**必须**检查 yaml 数值。

### 16.10 `docs/m1/architecture_lead_memory.md` 新增段

**Drift**：architecture_lead_memory.md 不含 v1 risk 段。

**v1 处理**：R3 EXEC 同 PR 加段 "v1 risk readiness"，记录 5 件套上线时间 + 5 件套各自的 readiness check + 后续 v1.1 待办（trailing SL / weekly DD / per-instrument override / confluence gating）；不需 CCR。

### 16.11 `instructions/SOUL.md` 不动

SOUL 是 *agent 角色定位*，不是 spec — 不能由本 spec 修改。1% / 3% / 1:2 RR 已在 SOUL §⓪ 锁定，本 spec 仅引用。

### 16.12 `instructions/Project_Memory_and_Strategy.md` Part 5.4 修正

**Drift**：Part 5.4 "风控默认值" 段当前写 `per_trade_risk_pct: 2.0` / `daily_loss_limit_pct: 25.0`，与 SOUL drift。

**v1 处理**：R1 EXEC 同 PR 修正 Part 5.4 数值（2.0 → 1.0, 25.0 → 3.0）+ 加新参数（`max_concurrent_risk_pct` / `min_rr_ratio` / dead-man 段引用）；不动 Part 5.4 周边段（不动 IMPLEMENTATION_PLAN baseline）；不需 CCR（Project_Memory_and_Strategy.md 是 working memory，可由实现 Agent 修正既存数值 drift）。

### 16.13 `docs/IMPLEMENTATION_PLAN.md` 不动

IMPLEMENTATION_PLAN 是 *baseline*（per CLAUDE.md "不能擅自修改 docs/IMPLEMENTATION_PLAN.md"），本 spec 不动；如果 IMPLEMENTATION_PLAN Part 1.5 / Phase 10 段提到具体默认值与 v1 不一致 → R1 EXEC blocker，由 Main Session Claude 与 User 协商（升 IMPLEMENTATION_PLAN v1.7 还是仅在 Phase 10 实施段加 footnote）。

### 16.14 `knowledge/conflicts.md` 不新增 entry

**LEAD 评估**：本 spec **不**新建 conflicts entry。理由：v1 五件套是 SOUL + Phase 10 + Decision 20 #8 既定路径，没有"两个权威来源冲突"需要锁定。如果 R1 / R2 EXEC 实施时浮现新冲突（如 cooldown 边界 vs setup_engine ARMED 自然 fill 顺序），由 EXEC Agent 起 conflicts entry。

---

## 17. CCR 触发条件

本 spec 起草以下 CCR drafts；**正式 CCR 提交由 Main Session Claude 在适当时机起草**，不在本 spec PR 内。

### 17.1 CCR draft — `RiskDecision` governance fields 扩字段（§8.4）

何时升正式 CCR：v1.1 决议 + ML / retro 工具开始消费 governance 字段时。

### 17.2 CCR draft — `ExecutionExitReason.dead_man_triggered` 新增枚举值（§8.5.1）

何时升正式 CCR：R2 EXEC 落地后立即（v1 上线就需要正确的 exit reason 标记 retro）。

**Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0005`** in `docs/m1/contract_change_requests.md` §10. `contracts.md` §6.5.2.2 已加新枚举值；R2 EXEC follow-up PR 在 `src/ict_trader/execution_engine/models.py` 切换 placeholder (`eod_force_close` + audit notes) 到正式枚举值。

### 17.3 CCR draft — `RiskBudget` 扩字段（v2 / multi-strategy）

何时升正式 CCR：v2 引入多策略 / 多账户 + per-strategy / per-instrument override 时。

### 17.4 CCR draft — `OrderIntent.metadata.trailing_policy`（trailing SL 启用）

何时升正式 CCR：v1.1 trailing SL 落地时。本 spec v1 不起草，仅引用 `contracts.md` §6.5.2.2 / `post_fill_monitor.py` 已有 trailing_active fail-closed gate。

### 17.5 CCR draft — broker-side dead-man heartbeat（Stage C）

何时升正式 CCR：Stage C broker live 切换时，由 broker spec owner 起草。

### 17.6 不需要 CCR 的变更（参考）

- `config/risk_params.yaml` 数值（max_risk_pct_per_trade / max_daily_loss_pct / streak_threshold / cooldown_minutes / max_concurrent_risk_pct / dead_man 阈值）调整。
- `RiskDecision.notes` 写入新条目（前缀 schema 是开放约定）。
- 新增 metric label / structured log 字段。
- `RiskEngineConfig` keyword-only optional 字段加。
- `AccountState` keyword-only optional 字段加（仅 risk_engine 内部读）。

---

## 18. Sign-off

- spec 作者：`ict-architecture-lead`
- spec 评审：Main Session Claude（review/merge gate）
- spec 实施 dispatch：Main Session Claude（R1 / R2 / R3 issue 创建 + assign）
- spec 上线裁决：User（v1 paper-live "risk on" 拍板）

任何对本 spec 的 substantive 修改（不变量 / API / 公式 / 五件套范围 / yaml shape）必须先走 CCR；调整 §11 默认数值 / §13 metric label / §15 INN-EXEC 切分细节不需 CCR。

---

End of `docs/m2/risk_layer_contract.md` v1 (`INN-142`).
