# M2 INN-L3 Risk v1 Spec Handoff (`INN-142`)

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Issue: `INN-142` `[M2][LEAD][L3] Risk Manager v1 + dead_man_switch spec — sizing + daily loss + cooldown + multi-setup + 兜底强平`
- Branch: `agent/ict-architecture-lead/e342d62c`
- Baseline: `0ec9a5e M2 INN-138 [LEAD] Confluence Engine v0 spec — 5 维评分 deciding layer (#85)`
- Current task time confirmed: 2026-05-06 17:55:30 CST / `2026-05-06T09:55:30Z`
- Status: spec drafted, ready for review/merge

---

## 1. 交付物

### 1.1 主交付

- `docs/m2/risk_layer_contract.md` — Risk Manager v1 + dead_man_switch v0 跨 context contract，2074 行（参 confluence 1648 / notification 1250 / cli 986；risk 复杂度高，五件套各自展开 worked example + boundary + state machine 合理覆盖）。
- 本 handoff 文档。

### 1.2 不在交付域（守住边界）

- ❌ 不改 `src/` 任何代码（risk_engine / dead_man_switch / order_engine / setup_engine 全 read-only）。
- ❌ 不改 `docs/m1/contracts.md`（CCR draft 起草在 spec §17，正式 CCR 由 Main Session Claude 在 R2 EXEC 时提交）。
- ❌ 不改其他 spec（confluence / storage / cli / notification / scheduler 全 read-only；本 spec §16 仅 flag drift，由对应 spec owner 在 R1/R2/R3 EXEC 同 PR patch）。
- ❌ 不开 EXEC issue（R1 / R2 / R3 issue 由 Main Session Claude 在本 spec PR review/merge 后创建 + assign）。
- ❌ 不实现 trailing SL（defer 到 v1.1；contracts §6.5.2.2 已 disabled，contract 已留 placeholder）。
- ❌ 不实现 broker-side dead-man heartbeat（defer 到 Stage C；v0 仅 client-side polling）。

---

## 2. Self-question — LEAD 必答 4 题

### 2.1 production-grade?

**答：是。** 三个子问题分别答：

#### 2.1.1 sizing 算法是否 paper + future live 通用?

✅ 是。`contracts.md` §6.3.1 公式（`floor(account_equity * max_risk_pct_per_trade / 100 / (sl_distance_points * point_value))`）已是 account_equity-driven，paper-run daemon 当前从 yaml 配置 + closed PnL 累加更新 `account_equity`；Stage C broker live 切换后**不**改公式，只把 `account_equity` 数据源从 caller config 切到 `BrokerAdapter.fetch_account_snapshot()`。`point_value` registry 由 `CCR-0004` 治理 — paper / live 共享。

#### 2.1.2 cooldown 状态是否 PG 持久化?

✅ 是（v1 锁 PG schema shape；R1 EXEC 落 fallback path）。spec §4.3 / §5.7 锁两张新表 `daily_pnl_state` + `loss_streak_state` 完整 schema；R1 EXEC 落地时如果 storage CCR 还未 accept，走 in-memory + 启动时从 `trade_history` / closed `PositionState` 重算（fallback 过渡，不 block 在 storage CCR）；storage CCR accept 后 R1 follow-up PR 切到 PG read。**daemon restart 不丢状态** — 这是 production-grade 关键。

#### 2.1.3 dead-man 触发条件是否可观测?

✅ 是。Prometheus 指标 `dead_man_triggered_total{reason}`（5 个 reason 各自 counter） + structlog `event="risk.dead_man.fired"` + audit_log `severity="critical"` + notification 飞书 critical 路由。上线后 ops 看 dashboard counter 应保持 0；任一 reason 计数变非 0 = 系统级告警（per spec §13.5）。

### 2.2 加速产品?

**答：是 — paper-live blocker。** 

v0 paper-run runner 当前能成单 / 平单（INN-121 `PostFillBarStepMonitor` 已 merge），但承诺的"1% 风控 / 3% 日止损 / 连亏冷静期 / dead-man 兜底"全是空壳：
- `risk_engine/evaluator.py` v0 minimum 仅做 `max_risk_pct_per_trade` 边界检查（如 risk_pct ≤ 0），不真正 drive sizing；当前 `OrderIntent.quantity` 怎么填靠 caller 自己决定。
- `dead_man_switch/__init__.py` 是 0 LOC stub — SL 失效 / daemon 异常时**没兜底强平**。
- `risk_params.yaml` 当前 `per_trade_risk_pct: 2.0` / `daily_loss_limit_pct: 25.0` 与 SOUL "1% / 3%" 锁**根本不一致**（§16.9 cross-spec drift）— 即使 v0 sizing 工作，跑出来的也不是 SOUL 纪律预置。

Patrick 不能"诚实地"宣布 paper-live 上线如果纪律预置不能机械化执行。Risk v1 是 paper-live readiness 的最后一块拼图（confluence v0 / notification / cli / storage / scheduler 已陆续就位）。

### 2.3 终态 vs 偷懒?

**答：v1 锁五件套 = 终态 v1 minimum；trailing SL / weekly DD / broker-side heartbeat / per-instrument override defer 到 v1.1+，spec 显式标 defer 不假装漏掉。**

- ✅ **v1 五件套全锁**：sizing 强制 enforce + daily loss governor + consecutive loss cooldown + multi-setup concurrent budget + dead_man_switch v0。每一件有 worked example + boundary + state machine（spec §3 / §4 / §5 / §6 / §7 详）。
- ✅ **defer 项显式列出**：spec §1.2 out-of-range 18 项 each 有"何时 v1.1 / 何时 v2 / 何时 Stage C"路径，不是"future TODO" 黑洞。例：trailing SL → v1.1 + `OrderIntent.metadata.trailing_policy` CCR；weekly DD → v1.1（"daily 跑稳即可加"）；broker-side heartbeat → Stage C broker spec CCR。
- ✅ **"难做的"没推 out-of-scope**：dead_man_switch 是最重的一块（5 触发条件 + force_close API + audit + notification + 状态机 + 持久化），spec 整个 §6 + §10.3 + §13 都覆盖；不是"留个 stub 等 R2 想"。
- ✅ **CCR draft 也起草**：spec §8.4 / §8.5.1 留 2 个 CCR draft 文本（RiskDecision 字段扩 + ExecutionExitReason 新增），不是"以后再说"。

### 2.4 我的 spec 是否过度?

**答：不过度，但有 1 个 LEAD trade-off 决策点 ops 可能反对。**

- ⚖️ **默认参数硬编码 vs config-driven**：LEAD 决定 **config-driven**（`config/risk_params.yaml`）。
  - 利：SOUL "纪律预置" 是 default，不是"每单现场商量"；yaml 让 Patrick + dev 不需改代码就能调（典型场景：早期 paper-live 阶段把 cooldown_minutes 从 60 试到 90 看效果）。
  - 弊：yaml 与 SOUL 必须双写防漂移（已有现成 drift — §16.9）；R1 EXEC 必须同步修 yaml + Project_Memory_and_Strategy.md，并加启动 fail-closed 校验（`risk_engine_version` 与 yaml 不一致就 fail）。
- ⚖️ **不扩 RiskDecision contract 字段**（§8.2）：LEAD 选 A（用 notes 字符串）。
  - 利：v1 不动 contracts.md / 不需 CCR / ledger schema 不变 / 下游零修改；R1 PR 表面小。
  - 弊：notes 是 list[str]，机器解析靠字符串前缀；ML / dashboard 多一道 parse；如果 v1.1 决定升 strong-typed，会有第二轮 CCR + 数据迁移（已写入的 RiskDecision 是 frozen，新字段对老 row 是 NULL）。
  - 反对路径：如果 ops / Main Session Claude 觉得 v1 就该 strong-typed → 在本 spec PR review 阶段 push back，LEAD 升 spec revision 直接落 §8.4 CCR draft。
- ⚖️ **`max_concurrent_risk_pct = 5.0`**（§7.2.1）：LEAD lock 5%，论据是 SOUL 1% × 5。
  - 反对路径：如果 ops 觉得 3% 更紧（与 daily loss 持平）→ yaml 调即可，不破 spec。

Spec 长度 2074 行：risk 是 deciding/safety layer，五件套各自 ~150-300 行 worked example + boundary + state machine 合理；framework + API + test + observability + INN-EXEC 切分 + cross-spec drift ~ 500 行。参考 confluence 1648 / cli 986 / notification 1250；risk 复杂度更高，长度合理。

---

## 3. 现状调研（spec 落笔前的 baseline 验证）

### 3.1 已实现 baseline（不动，仅 read）

| 模块 | 现状 | 行数 | v1 是否动 |
| --- | --- | --- | --- |
| `src/ict_trader/risk_engine/evaluator.py` | v0 minimum policy（`evaluate_trade_candidate`） | 128 | R1 改：保留向后兼容签名，internally delegate to `RiskEngine.evaluate()` |
| `src/ict_trader/risk_engine/models.py` | `RiskDecision` Pydantic v2 frozen + `RiskDecisionStatus` StrEnum | 53 | R1 改：扩 `AccountState` / `DailyLossState` / `CooldownState` / `DeadManState`；不动 `RiskDecision` |
| `src/ict_trader/dead_man_switch/__init__.py` | 0 LOC stub | 0 | R2 落地：从 0 落到完整模块（DeadManSwitch class + force_close_all_positions API + 5 触发条件） |
| `src/ict_trader/execution_engine/post_fill_monitor.py` | M2 INN-121 已 merge SL/TP/EOD bar-step monitor | 405 | 不动；R2 复用 `OpenPositionView` + exit phase ExecutionReport 路径 |
| `src/ict_trader/trade_manager/lifecycle.py` | 完整 PositionState 状态机 + apply_execution_report_to_position_state | 618 | 不动；R2 dead-man force-close 走 `apply_execution_report_to_position_state` 而不是 `mark_position_closed` |
| `config/risk_params.yaml` | v0 历史值（2.0% / 25.0% / 3 / 60min） | 9 | R1 改：重写 v1 shape 与 SOUL 对齐 |

### 3.2 上下游 spec baseline（read only）

| Spec | merged at | 与 risk v1 的关系 |
| --- | --- | --- |
| `docs/m1/contracts.md` §6.3 / §6.3.1 / §2.6 | M1 baseline | risk v1 引用，不修改；CCR draft only |
| `docs/m1/contracts.md` §6.5.2 PostFillBarStepMonitor | INN-121 (5424d11) | dead-man force-close 走 exit phase ExecutionReport 路径；CCR draft 加 `ExecutionExitReason.dead_man_triggered` |
| `docs/m1/contracts.md` §7.1.1 Post-Fill Position Transitions | INN-121 | dead-man force-close 走 `apply_execution_report_to_position_state` 复用 |
| `docs/m2/confluence_layer_contract.md` §7 / §8 | INN-138 (0ec9a5e) | risk v1 保留 advisory；保持 confluence_score DESC 排序；§16.3-16.4 cross-flag |
| `docs/m2/notification_layer_contract.md` | INN-137 (74fcc2f) | R2 同 PR patch event_kind 新增 4 个；§16.7 cross-flag |
| `docs/m2/cli_layer_contract.md` | INN-135 (b47e8e4) | R2 同 PR patch §3.4 paper-run lifecycle 加 dead-man tick；§16.6 cross-flag |
| `docs/m2/scheduler_layer_contract.md` | INN-133 (8c80c07) | R1 同 PR patch 加 06:00 ET daily reset cron entry；§16.8 cross-flag |
| `docs/m2/storage_layer_contract.md` | INN-127 (97f3364) | follow-up CCR 落 `daily_pnl_state` + `loss_streak_state` PG 表迁移；R1 EXEC 走 fallback path 不 block |
| `instructions/SOUL.md` | (历史固定) | 1% / 3% / 1:2 RR 锁；不动 |
| `instructions/Project_Memory_and_Strategy.md` Part 5.4 | (历史) | drift（2.0% / 25.0%）；R1 EXEC 修正 |
| `knowledge/conflicts.md` #040 | 2026-04-30 lock | risk reject ≠ setup INVALIDATED；spec §1.3 不变量 16 + §5.4 cooldown 期间 ARMED 不强 invalidate 都对齐此 lock |

### 3.3 五件套现状审计

| 五件套 | 现状 | v1 落地路径 |
| --- | --- | --- |
| Position sizing | v0 公式齐备（contracts §6.3.1 + evaluator.py），但 fail-closed 路径只覆盖 4 项（risk_pct ≤ 0 / max_open / max_daily_loss / candidate stop ≤ 0），缺 governance state（cooldown / streak / dead_man / concurrent budget）gate | R1 EXEC：在 fail-closed 顺序 §3.2.1 之间插入 step 5/6/7/11 |
| Daily loss governor | yaml 字段已存（`daily_loss_limit_pct: 25.0`），但**没有状态机** — evaluator.py 现行只读 `current_daily_loss_pct: Decimal = Decimal("0")` 默认值，不真正累加 / breach 不冻结 | R1 EXEC：落 §4 状态机 + governor.py helpers |
| Consecutive loss cooldown | yaml 字段已存（`consecutive_loss_cooldown` 段），但**完全没接** — evaluator.py 没读这些字段，cooldown 没 enforce | R1 EXEC：落 §5 状态机 + cooldown helpers |
| Multi-setup same-bar competition | 现行靠 dict-insert 顺序（per `conflicts.md` #040 教训段 + confluence v0 §8.1 调研），confluence v0 已锁排序但**没加资金 cap** | R1 EXEC：落 §7 max_concurrent_risk_pct 校验（confluence sort 不动） |
| dead_man_switch | 0 LOC stub | R2 EXEC：从 0 落到完整模块（5 触发 + force_close + 状态机 + 持久化） |

---

## 4. Dispatch 建议（由 Main Session Claude 决策）

### 4.1 R1 / R2 / R3 切分（详 spec §15）

```text
R1 (FLOW: ict-trading-flow)
  - risk_engine 重构 v1 (sizing + governor + cooldown + multi-setup)
  - risk_params.yaml + Project_Memory_and_Strategy.md Part 5.4 修正
  - scheduler_layer_contract.md patch (daily reset cron entry)
  - 全 unit + property test (≥40 + ≥4)
  Estimated: 1.5-2 dev-days; 单 PR ≥40 文件改 / 新建

  ↓ merge gate

R2 (FLOW: ict-trading-flow)
  - dead_man_switch v0 完整实现 (5 触发 + force_close + 状态机 + audit + notification)
  - paper-run daemon 集成
  - notification_layer_contract.md patch (event_kind +4)
  - cli_layer_contract.md patch (§3.4 lifecycle)
  - CCR draft 起草 ExecutionExitReason.dead_man_triggered
  - 全 unit + integration test
  Estimated: 1-1.5 dev-days; 单 PR ≥30 文件

  ↓ merge gate

R3 (QA-replay: ict-qa-replay)
  - acceptance fixture 4 套 (NQ Unicorn fixture replay + 3 synthetic governance)
  - regression baseline
  - paper-live readiness report (docs/m2/risk_v1_paper_live_readiness_report.md)
  - architecture_lead_memory.md "v1 risk readiness" 段
  Estimated: 0.5-1 dev-day
```

### 4.2 Dispatch 顺序约束

- R1 必须先 merge 才能 dispatch R2（R2 集成依赖 R1 的 RiskEngine 接口 + AccountState）。
- R2 必须先 merge 才能 dispatch R3（R3 acceptance 依赖完整的 risk_engine + dead_man_switch）。
- R3 完成后由 User 拍板"v1 risk on paper-live"。

### 4.3 与其他 M2 stream 的协同

R1 阶段需要锁定：
- ❗ **不能与其他 M2 stream（如 storage A2 / cli / notification / scheduler）在 `risk_params.yaml` / `Project_Memory_and_Strategy.md` / `scheduler_layer_contract.md` 同时改** — Main Session Claude 在 dispatch R1 前应 drain 邻近 stream merge queue，或显式 sequence。
- R3 完成后可与 storage CCR follow-up（迁移 `daily_pnl_state` + `loss_streak_state`）/ notification CCR follow-up（event_kind 强类型化）等并行。

### 4.4 时序 vs 风险

- R1 EXEC 修 `risk_params.yaml` SOUL drift 是 *必须* 同 PR 完成 — 不能 R1 落代码先用 SOUL 1% / 3% 但 yaml 还是 2% / 25%（启动 fail-closed 校验也要 R1 同 PR 落）。
- R2 EXEC 集成 paper-run daemon dead-man tick 时，daemon 已有的 health check / scheduler tick / heartbeat 逻辑要复用而不是重写（避免双轨）。
- R3 acceptance 必须包含 "synthetic 3-loss-streak 触发 cooldown + cooldown_until_at 解除后 candidates resume" 完整链路 — 是 v1 上线的核心安全验证。

### 4.5 后续 v1.1 待办（不在本 spec 落地，仅留 reference 给 architecture_lead_memory.md R3 段）

- Trailing SL（+ `OrderIntent.metadata.trailing_policy` CCR）
- Weekly / monthly DD（governor 扩字段 + yaml shape 扩）
- Per-instrument / per-setup risk override（`RiskBudget` 扩字段 + CCR）
- Confluence-driven gating（`confluence_score < threshold → reject`，与 confluence v1 spec revision 联合 CCR）
- Broker-side dead-man heartbeat（Stage C + `BrokerAdapter` CCR）
- `RiskDecision` governance 字段 strong-typed 升级（§8.4 CCR draft）
- ML / retro 工具消费 `notes` 字符串前缀（v1.1 dashboard）
- Online A/B testing harness for risk param tuning

---

## 5. CCR drafts 清单

本 spec 起草 5 个 CCR drafts，**正式 CCR 提交由 Main Session Claude 在适当时机起草**：

| CCR draft | 触发时机 | 起草位置 |
| --- | --- | --- |
| `RiskDecision` governance fields 扩字段 | v1.1 决议 + ML/retro 开始消费 | spec §8.4 |
| `ExecutionExitReason.dead_man_triggered` 新增枚举 | R2 EXEC 落地后立即 | spec §8.5.1 |
| `RiskBudget` 扩字段（v2 multi-strategy） | v2 多策略落地时 | spec §17.3 |
| `OrderIntent.metadata.trailing_policy`（trailing SL） | v1.1 trailing SL 落地时 | spec §17.4 |
| Broker-side dead-man heartbeat | Stage C broker 切换 | spec §17.5 |

---

## 6. 验收 checklist（Main Session Claude review 时核对）

- [ ] spec ≥ 1000 行（实际 2074 行）
- [ ] 五件套（sizing / daily loss / streak / multi-setup / dead-man）每项有 worked example + boundary + state machine
- [ ] §15 INN-EXEC 切分（R1 / R2 / R3）已锁
- [ ] §16 cross-spec drift flag 完整列出（13 项）
- [ ] handoff doc 含 Self-question 4 答 + 现状调研 + dispatch 建议
- [ ] CCR drafts 起草（5 个，未私改 contracts.md）
- [ ] SOUL "1% / 3% / 1:2 RR" 锁在 §11.2 yaml shape
- [ ] Activity Attribution: `ict-architecture-lead`（不是 user 创建）
- [ ] 时间标注 2026-05-06 17:55:30 CST 已在 spec + handoff 首部
- [ ] 不改 src/ 任何代码 — `git diff origin/main..HEAD --stat` 应仅含 `docs/`

---

## 7. 时间戳

- 任务接收时间：2026-05-06 17:55:18 CST（issue 创建时间）
- 任务开工时间：2026-05-06 17:55:30 CST
- spec 完稿时间：2026-05-06 18:35 CST（估）
- handoff 完稿时间：2026-05-06 18:40 CST（估）

---

End of `docs/session_breaks/2026-05-06-m2-inn-l3-risk-v1-spec-handoff.md`.
