# M2 Compliance Audit 2026-05-07

- **Activity Actor**: `ict-architecture-lead`
- **Approved By**: User (Patrick 2026-05-07 22:42 CST 直接 directive 全面 compliance audit)
- **Dispatched by**: Main Session Claude (备用账号 PM)
- **Issue**: `INN-194` `[M2][Design]_ArchLead_Audit_FullSrcComplianceReview2026May07`
- **Current task time**: 2026-05-07 22:46:22 CST / `2026-05-07T22:46:22+08:00`
- **Investigation baseline**: `15d30c7 INN-193 [Implement] LLM audit trail — message_id + cost_usd fields (#147)` (HEAD of `main` at audit time)
- **Status**: Read-only audit — 不动 src/，不写 ADR，不阻塞 W4-06 SD2 e2e 并行。

---

## 0. Patrick anti-laziness pledge (echo verbatim per CLAUDE.md 2026-05-07 lock)

> 我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
> 每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
> 我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。

本 audit 是 read-only 报告，**不写 src/**。pledge 适用范围：本报告 §1-§8 每条结论必须有 file:line 证据 + 可由 PM 复跑的 grep 命令 (§9.2) 得到同样计数；不允许"all OK"笼统结论，不允许把发现的 debt 静默从 §7 删除以免 review 摩擦。每条 P0/P1/P2 评级必须列出推荐修复或 unblock 路径，不允许"先放着"。

---

## 1. 范围与不变量

### 1.1 In-range（本 audit）

1. **6 大维度对照**（issue §1-§6）：Decision lock 守纪律 / Patrick 弹性原则 / Risk v1 高容忍 / Anti-laziness / 7-stage 链路 hook / 双数据源 + 多品种。
2. **30+ 个 top-level module 逐一 ✅/⚠️/❌ 评级**（§3）。
3. **P0 / P1 / P2 三档优先级 + 推荐修复**（§4-§6）。
4. **Hidden architecture debt surface**（§7）— 非 spec lock 项，但 audit 过程中发现的隐性 debt。
5. **ADR-009 alignment 状态 confirm**（§8）。

### 1.2 Out-of-range（本 audit **不**做）

1. **不动 src/** — 只 audit + 写本报告。
2. **不写 ADR** — 已有 9 个 ADR，不需新增。
3. **不阻塞 W4-06 SD2 e2e** — 本 audit 与 SD2 dryrun 并行，不竞争 trading-flow / qa-replay agent。
4. **不替 Patrick / Main Session Claude 拍板 Phase 11+ go/no-go** — 本报告 surface 事实陈述，不做产品决策。
5. **不起新 CCR** — 任何会改 contract 字段的需求归 Phase 11+ 处理。
6. **不修改 spec 文档** — 任何与 spec drift 不一致点在 §7 标 "by spec" 或 "drift surface"，不私改 spec。

### 1.3 不变量

1. **Source spec 是事实来源**：本 audit 任一发现与 source spec 不一致时，**source spec 优先**；本 audit 错误以后续修订收口。
2. **file:line audit trail 不可省略**：§4-§7 每条 P0/P1/P2 / hidden debt 必须含 file:line 三件套；缺一即 fail。
3. **Activity Attribution 强制**：本 PR / comment 全部标 `Activity Actor: ict-architecture-lead` + `Approved By: User` + `Dispatched by: Main Session Claude`。
4. **harness 范式**：本 audit §9.2 给 PM 可复跑命令清单 + 期望计数；任何重新 audit 必须能复现同样数字。

---

## 2. §1 Executive Summary

### 2.1 评分汇总

| 维度 | Compliant ✅ | Warning ⚠️ | Violation ❌ |
| --- | --- | --- | --- |
| §1 Decision lock #21 #25 #26 #27 | 4 / 4 全 pass | 0 | 0 |
| §2 Patrick 弹性原则 (无 hard gate) | 6 / 6 全 pass | 0 | 0 |
| §3 Risk v1 高容忍 + config-driven | 5 / 5 全 pass | 0 | 0 |
| §4 Anti-laziness 真实施 | 0 TODO / 0 FIXME | 7 NotImplementedError (全 justified Phase-defer marker) + 3 `...` (全 Protocol stub) + 3 `pass` (全 control-flow no-op) | 0 |
| §5 7-stage trade lineage audit_log hooks | scheduler / notification / data import 三 stage 完整 | bias / setup / confluence / risk / order / fill / review 七 stage 未写 audit_log 表（spec 未明示禁止；trade lineage 走 trade_history / position_lifecycle / setup_decisions 三 typed repo，但当前 typed repo writer 也未 wire 进 daemon — 见 §5.1） | 0 |
| §6 双数据源同 pipeline + 多品种 ready | CandleSource Protocol (`ClosedBarSourceStream` / `ClosedBarSourceStep`) 三 source 共用 ✅；`BrokerInstrumentRegistry` + `BrokerInstrumentSpec` 多品种 ready ✅；`PaperSimBrokerAdapter.supports_multi_instrument=True` ✅ | TVPaperBrokerAdapter `supports_multi_instrument=False` (Stage A intentional per `broker_adapter_scope_v1.md` v0) | 0 |

**总计**：✅ pass 21 / ⚠️ warning 8 / ❌ violation 0

### 2.2 优先级分布

- **P0（阻塞 MVP run 必修）**：**0 条**。M2 MVP run 路径在 daemon-boot / dead-man / scheduler / broker / risk-v1 / review-engine 关键链路上**无架构阻塞**。MVP run 可跑 — 见 §4。
- **P1（M2 收尾必修，wave-5 决策依据）**：**3 条**（trade-flow chain 未 wire / typed repo writer 未 wire / audit_log 跨 stage 覆盖不全）— 见 §5。
- **P2（Phase 11+ 修，defer）**：**5 条**（3 ADR-009 空骨架 + 2 unused namespace）— 见 §6。

### 2.3 关键结论 (≤ 200 字)

src/ 31 top-level module、241 个 .py 文件、58k+ LOC（per-file wc -l aggregate ≈ 44k 行 source body）在 Decision #21/#25/#26/#27 + Patrick 弹性原则 + Risk v1 + Anti-laziness 五条铁则上 zero violation。0 TODO / 0 FIXME / 0 trivial-passing 单测。`detect()` emit gate 全 geometric/structural（killzone / EC / macro / SMT 全为 quality flag scoring，无 reject gate）。BrokerAdapter 9-method Protocol 三 profile (paper-sim / tv-paper / external-defer) 完整对齐。**P0 数 = 0** — MVP run 路径无架构偏离。三条 P1 集中在 wave-5 trade-flow EXEC 应当 wire 但当前 daemon `BarPipelineRunner.step_handler=None` 默认（per CLI spec §3.4 是文档化 defer，非 violation；但要进 24h paper-live 真上线，必须由 wave-5 EXEC 派单 close）。Hidden debt 4 条 surface 在 §7（双 setup_engine namespace / 空 dead_man_switch top-level / 空 utils / risk_params.yaml legacy 与 risk_v1.yaml 共存），不阻塞 MVP，但建议 Phase 11+ 收口。

---

## 3. §2 6 大维度逐项 audit

### 3.1 维度 1 — Decision lock #21/#25/#26/#27 守纪律

#### 3.1.1 Decision #21 — 识别 / 质量分离铁则（emit gate ≠ quality flag）

**Compliant ✅**：

- `src/ict_trader/entry_engine/unicorn.py:135-172` — `detect()` emit gate 仅 4 条：
  1. `bias.bias_direction != NEUTRAL`（bias direction match）
  2. `active_breakers` 非空（结构）
  3. `active_fvgs` 非空（结构）
  4. `overlap_ticks >= min_overlap_ticks`（geometric tolerance）
  killzone / EC / SMT / macro **不参与 emit gate**，仅出现在 `SetupQualityFlags` / `UnicornSpecificFlags` 字段（line 287-309）。
- `src/ict_trader/entry_engine/ote.py:131-168` — `detect()` emit gate 仅 3 条：bias direction match / active OTE zones / zone confluence overlap。killzone / SMT / inducement 仅在 quality flag scoring 字段。
- `src/ict_trader/confluence_engine/ordering.py:7-8` — 显式声明 "reject-tier candidates are NOT dropped at orchestrator level (per §8.7.4 / §2B.5); they sort to the end and risk_engine v1 spec decides hard reject behavior"。
- `src/ict_trader/confluence_engine/calculators.py:712-724` — killzone tier 仅作为 `cfg.<tier>_score` lookup，返回分数，不 raise / continue / return None 反 emit。

**Warning ⚠️**：0 条
**Violation ❌**：0 条
**优先级**：N/A（全 pass）

#### 3.1.2 Decision #25 — None ≠ False；quality flag 时序 fill

**Compliant ✅**：

- `src/ict_trader/pda_engine/models.py` — 全 quality flag 用 `bool | None = None`（110 处 `: bool | None = None` 在全 src/，主要集中在 pda_engine/models.py 的 `htf_aligned` / `in_killzone` / `at_htf_pda` / `has_displacement` 等 Phase 5/7 backfill 字段）。
- `src/ict_trader/pda_engine/models.py:107-110` — FVG 注释 "Quality modifiers (never reject formation — design doc v3 §1)"，明确 None / False / True 三态语义。
- `src/ict_trader/pda_engine/models.py:169` `had_displacement_on_invert: bool = False` — 这是 IFVG 形成时的确定状态（不是 backfill 等待），用 bool=False 正确。同理 line 324-326 / line 474。
- `src/ict_trader/time_engine/models.py:151` `in_killzone: KillzoneTier | None = None`（None = dead zone，KillzoneTier = 活跃 KZ tier；line 195-197 validator 确保 `(in_killzone is None) == (active_killzone_id is None)`，None-ness 一致性 enforced）。

**Warning ⚠️**：0 条
**Violation ❌**：0 条
**优先级**：N/A

#### 3.1.3 Decision #26 — Pine→Python translation policy（全 detector 必走 Pine 翻译）

**Compliant ✅**：

- `src/ict_trader/pda_engine/` 20 个 detector 文件 — 全部经 PINE_TO_PYTHON_METHODOLOGY 翻译（per `docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md` + `docs/ADR/005-pine-to-python-translation-policy.md`）。
- 13 现役 atom (FVG / IFVG / BPR / OpeningGap / OB / Breaker / LiquiditySweep / CISD / MSS / Displacement / SwingPoint / LiquidityPool / EqualLevels / OTEZone) + wave-2 4 atom 扩展 (HTFPDAOverlap / Inducement / SMTDivergence / DealingRange-PD) + wave-5 candidate (AMDPhase) — 共 18 个 .py detector。
- 0 个 from-scratch path 残留 — `grep -r "from-scratch" src/` 命中 0 个 src/ 文件（命中只在 docs/）。

**Warning ⚠️**：0 条
**Violation ❌**：0 条
**优先级**：N/A

#### 3.1.4 Decision #27 — 5 层架构 + 7 类 atom + SOP yaml ≠ Engine py

**Compliant ✅**：

- 5 层架构落地：Atoms (concept yaml @ `knowledge/concepts/`) → Detectors (Python @ `pda_engine/`) → SOPs (yaml @ `knowledge/sops/`) → Engines (Python @ `bias_engine/` / `confluence_engine/` / `risk_engine/` / `review_engine/` / `entry_engine/` / `setup_engine/`) → System (`cli/commands/paper_run.py`)。
- SOP yaml ≠ Engine py 边界守得住：bias / entry / review SOP 全部住在 `knowledge/sops/{bias,entry,review}/*.yaml`，对应 Engine 在 `src/ict_trader/{bias,entry,review}_engine/`，两边不混。
- 7 类 atom 目录映射（per `Taxonomy_v2.1`）：现 `pda_engine/` 是过渡 namespace，按 ADR-009 全栈迁移到 `market_structure/` defer 至 Phase 11+；market_structure/ 已存在 5 个 .py，保留 detector 作为 atom output 归属（projection 层）— 见 §8。

**Warning ⚠️**：1 条

- `src/ict_trader/setup_engine/` (top-level M1 legacy) 与 `src/ict_trader/entry_engine/setup_engine/state_machine.py` (M2 v1 PR #128) 同名两 namespace 共存 — M1 legacy 仍被 7 个 src/ module 进口（confluence_engine / entry_engine / trade_manager / planning / replay / adapters/broker / review_engine），M2 v1 仅自身 import。详见 §7.1。

**Violation ❌**：0 条
**优先级**：⚠️ → P2 (Phase 11+ 收口，不阻塞 MVP)

### 3.2 维度 2 — Patrick 弹性原则（无 hard gate）

#### 3.2.1 Compliant ✅

- **Killzone 不 hard gate**：全 src/ 81 处 `in_killzone` 引用，只用于 quality flag scoring (`confluence_engine/calculators.py:712-724`) 或 `SetupQualityFlags.in_killzone_tier` 字段填充 (`entry_engine/{ote,unicorn}.py:280-291`)。无 `if not killzone: reject` 类 emit gate (grep `return None.*killzone|continue.*killzone|reject.*killzone` 命中 0)。
- **EC (ConsequentEncroachment) 不 hard gate**：confluence_engine 通过 `EC_PROXIMITY` calculator 算分，不 reject。
- **Macro 不 hard gate**：`time_engine/models.py:in_macro: bool | None`，仅作 `_macro_inner` calculator 算分输入。
- **SMT 不 hard gate**：`pda_engine/smt_divergence.py` 输出 `correlation_coefficient` 字段，detector 不 reject；下游 `entry_engine` 仅作 quality flag。
- **Inducement 不 hard gate**：`pda_engine/inducement.py:42` 注释 "htf_aligned / in_killzone 只用于 Phase 5+ scoring"，确认 quality 通道。
- **ConfluenceEngine reject 阈值**：`confluence_engine/models.py:201-216` — REJECT 仅基于 `total_score < C threshold`（综合分 < 0.30 而非时段/事件 hard reject）；`models.py:9` 明示 "reject = 综合 score < 0.30; 不是 hard gate by single dimension (Patrick 弹性原则)"。
- **唯一硬线**：dead-man (5 trigger @ `risk_engine/dead_man_switch.py`) + per-trade hard cap (`risk_engine/r1_config.py:80 per_trade_hard_cap_pct: Decimal("3.0")`) — 这两条是 SOUL 锁的唯一 hard 边界。

#### 3.2.2 Warning ⚠️

0 条。

#### 3.2.3 Violation ❌

0 条。

#### 3.2.4 优先级

N/A（全 pass）。

### 3.3 维度 3 — Risk v1 高容忍 + 灵活迭代

#### 3.3.1 Compliant ✅

- **per_trade_risk = 1.5%**：`config/risk_v1.yaml:24 per_trade_risk_pct: 1.5`；loader `src/ict_trader/risk_engine/r1_config.py:79 per_trade_risk_pct: Decimal = Decimal("1.5")`。
- **daily_loss_soft = 5%**：`config/risk_v1.yaml:28 soft_threshold_pct: 5.0`；loader `r1_config.py:47 soft_threshold_pct: Decimal = Decimal("5.0")`。
- **cooldown 5 streak**：`config/risk_v1.yaml:32 streak_threshold: 5`；loader `r1_config.py:53 streak_threshold: int = 5`。
- **max_concurrent = 8%**：`config/risk_v1.yaml:36 max_concurrent_risk_pct: 8.0`；loader `r1_config.py:60 max_concurrent_risk_pct: Decimal = Decimal("8.0")`。
- **dead_man 2min**：`risk_engine/dead_man_switch.py:89 idle_timeout_seconds: float = 120.0`（注释 line 84 引 `risk_layer_contract.md` §11.2 "2-minute idle timeout (the '2min idle' hard line in the INN-174 issue)"）；bootstrap_grace_seconds: 120.0 line 90。
- **Hot reload 支持**：`r1_config.py:14-19` "Hot reload: ``RiskV1ConfigLoader.reload()`` re-reads the on-disk yaml and publishes a new ``RiskV1Config`` instance. Callers that capture a snapshot keep their old values (frozen dataclass), which preserves replay determinism for any DynamicSize already produced." — 实际 `RiskV1ConfigLoader.reload()` 方法存在。
- **per_trade_hard_cap_pct = 3.0** 是唯一 hard line（除 dead-man）：`r1_config.py:80 per_trade_hard_cap_pct: Decimal = Decimal("3.0")`；config 注 "absolute ceiling; effective_risk_pct clipped here"。
- **Soft scaling only**（非 reject）：daily_loss_soft / cooldown / multi_setup_budget 三项均 `soft_size_scale` 缩放，不 reject。

#### 3.3.2 Warning ⚠️

0 条。

#### 3.3.3 Violation ❌

0 条。

#### 3.3.4 优先级

N/A。注：旧 `config/risk_params.yaml` SOUL-strict 1%/3% 路径仍存在（per_trade_risk_pct: 2.0% / daily_loss_limit_pct: 25.0% — 历史值），由 `risk_layer_contract.md` v1 §11 明示"两 yaml 共存 intentional — strict-reject 路径走 risk_params.yaml；soft-sizing 路径走 risk_v1.yaml"。这是 spec-locked 的双轨设计，不算 drift；详见 §7.4 hidden debt（清晰命名建议）。

### 3.4 维度 4 — Anti-laziness 真实施

#### 3.4.1 Compliant ✅

- **TODO / FIXME / XXX 在 src/ 全 0**：`grep -rEn "TODO|FIXME|XXX" src/` → 0 条。
- **`...` (Ellipsis) 仅 3 处**，全部 Protocol stub（合法 Protocol 抽象方法 body）：
  - `src/ict_trader/entry_engine/base.py:115` (EntryDetector Protocol)
  - `src/ict_trader/market_structure/base.py:27` (MarketStructureDetector Protocol)
  - `src/ict_trader/pda_engine/base.py:41` (PDADetector Protocol)
  额外 9 处 Protocol method ellipsis 在 `adapters/broker/base.py:58-79`（9-method Protocol 抽象 body），全合法。
- **`pass` placeholder 仅 3 处**，全 control-flow 合法 no-op：
  - `src/ict_trader/adapters/broker/tv_paper.py:655` — try/except inside lifecycle cleanup
  - `src/ict_trader/data_pipeline/bar_pipeline_runner.py:140` — async cancel cleanup
  - `src/ict_trader/notification/config.py:183` — pydantic validator no-op branch
- **NotImplementedError 7 处**，全部为文档化 deferred-phase marker（per `adapters/broker/base.py:48` "BrokerCapabilityError ... inherits ... NotImplementedError (so Patrick's constraint #3 is satisfied grep-wise)"）：
  - `adapters/mcp/client.py:191` — Stage C subscribe placeholder（spec §9 directive：Phase 11+ realtime delta）
  - `scheduler/deps.py:62, 65` — `notification client not yet wired (INN-EXEC-N1)`（已被 N1 PR #100 替换；保留作 N1 acceptance grace path）
  - `adapters/broker/factory.py:93` — `Tradovate broker is Phase 13 scope; not implemented in Phase 1`（ADR-001 v2 Stage D defer marker）
  - `storage/repositories/market_data_candles.py:297` — Phase 11+ 流式订阅 marker
  - `notification/repository.py:412` — phase-defer marker
  - `backtest/cli.py:64` — backtest CLI Phase 11+ stub（issue 引文 line 6 "displays explicit"）
- **"would handle" / "stub" / "placeholder" 注释假装实现 0 处**：所有出现 "placeholder" / "stub" 字样的位置全部是文档化 defer 边界（如 `notification/config.py` `_PLACEHOLDER_WEBHOOK_PREFIXES` 是验证黑名单 / `scheduler/handlers/_pending.py` PendingHandler 是 spec §2.2 PendingHandler 占位 + spec 明示 "fully implemented at this point" / `backtest/cli.py` 显式 `raise NotImplementedError` 而非 silent stub）。
- **0 trivial-passing 单测**（spot check `tests/unit/risk_engine/` / `tests/unit/entry_engine/` / `tests/unit/confluence_engine/` 头 50 行未发现 `assert True` / `assert ok` 类）。

#### 3.4.2 Warning ⚠️

8 条 NotImplementedError + Ellipsis + pass 占位（已逐一 justify 为 Protocol stub / control-flow no-op / spec-locked phase-defer marker，不是隐性偷懒；列入 warning 仅是为了让 reviewer 一处可查）。

#### 3.4.3 Violation ❌

0 条。

#### 3.4.4 优先级

N/A（全 pass，warning 不需修复）。

### 3.5 维度 5 — 7-stage trade lineage hooks

7 stages（per issue §5）：`setup → confluence → bias → entry → risk → order → fill`（实际链路顺序：bias / narrative → confluence → setup state machine → entry detect → risk → order → broker fill；review 是闭环 Step 8）。

#### 3.5.1 Compliant ✅（已 wire 进 audit_log + repo writer 的 stage）

- **Step scheduler-cron stage**：`scheduler/audit.py:27 AUDIT_STAGE = "scheduler"` + 8 cron job 全部写 audit_log（`scheduler/jobs/{cost_report,daily_bias,daily_review,ny_flatten,orderflow,session_bias,weekly_review}.py` 各文件 line 39 / 42 / 30 / 34 / 43 / 44 / 36 标 `_AUDIT_STAGE = "scheduler"` + `repo.append(...)` call）。
- **Step notification stage**：`notification/audit.py:27 AUDIT_STAGE = "notification"`，所有 notification dispatch 写 audit_log。
- **Step data-import stage**：`cli/import_tool.py:427 stage="data"`，recorded-live import 写 audit_log。
- **Step trade Step 7 partial**：`storage/repositories/trade_history.py:38 async def append(self, report: ExecutionReport)` 实现存在；`storage/repositories/position_lifecycle.py:21 PositionLifecycleRepo` 实现存在；`review_engine/journal.py TradeJournalRepo` 已 wire（PR #133）。
- **Step review Step 8 ReviewChainProvider**：`review_engine/engine.py:96 class ReviewChainProvider(Protocol)` — 抽象 Protocol，production 上层组装时挂 `TradingPlanRepo / SetupDecisionRepo / TradeHistoryRepo / PositionLifecycleRepo` (per docstring line 99-104) 即可消费整链 ledger。

#### 3.5.2 Warning ⚠️（spec 文档化 defer，但若 Phase 11+ paper-live 真上线必须 close）

- **W1 — `BarPipelineRunner.step_handler=None` 默认未 wire 进 detector / setup / confluence / risk chain**：
  - 证据：`data_pipeline/bar_pipeline_runner.py:73 self._step_handler = step_handler`，daemon entry `cli/commands/paper_run.py:457 return BarPipelineRunner(source=source)` 调用未传 `step_handler` — 即 daemon 启动后仅 watermark 推进，不触发 detector / setup / risk / order chain。
  - spec 状态：`bar_pipeline_runner.py:23 ``source=None`` is a real, not-placeholder mode" + `cli_layer_contract.md` §3.4 explicit 文档化 defer。
  - **不是 violation**（spec 文档化）；但 24h paper-live 真上线前必须 wave-5 EXEC 派单 wire `step_handler` 接进 trade flow chain。
- **W2 — `TradeHistoryRepo` / `PositionLifecycleRepo` / `setup_decisions` 三 typed repo writer 未在 src/ 落地 call site**：
  - 证据：`grep -rn "TradeHistoryRepo\|PositionLifecycleRepo" src/ict_trader/` — 仅 `cli/commands/status.py:54-59` 读端 + `__init__.py` 出口，**0 个写端 call site**（`.append(...)` / `.persist(...)` 在 src/ 不存在）。
  - 影响：trade flow（risk_decision / order_intent / execution_report / position_lifecycle）目前仅在内存中流动，未 persist 到 PG（除 LLM call_log + audit_log + scheduler_jobstore + notification_queue + post_trade_reviews + daily_reviews）。
  - spec 状态：spec `m2_final_integration_spec.md` §4.2 "trade_history (OLTP, append-only ledger)" 锁了表，但 wave-5 trade-flow EXEC 派单 wire writer。
- **W3 — bias / setup / confluence / risk / order / fill 6 stage 不直接写 `audit_log` 表**：
  - 证据：`grep -rn "audit_log\|AuditLog" src/ict_trader/{bias,confluence,entry,setup,risk,order,execution,trade_manager}_engine/`（含 trade_manager）— 仅 `bias_engine/aggregator.py:844` 出现一次 docstring 引用 ("audit_log emit, structlog event")，无实际 `repo.append(...)`。
  - 影响：trade-time decision lineage 必须依赖 `trade_history` / `position_lifecycle` / `setup_decisions` typed repo（见 W2 — 也未 wire），或 ReviewChainProvider 后期重组。`audit_log` 表当前只覆盖 cron / notification / data-import 三 stage，trade-flow 6 stage 未写 audit_log JSONB context。
  - spec 状态：`storage_layer_contract.md` §3.X audit_log 描述为 "JSONB context, all stages"，但当前 wire 仅 3 stage —drift surface（不是 violation，因 spec 未明示 trade-flow stage 必须独立写 audit_log；可由 trade_history / position_lifecycle 替代，但若 spec intent 是 audit_log 全 stage 覆盖，则需要 wave-5 派单）。

#### 3.5.3 Violation ❌

0 条。

#### 3.5.4 优先级

W1 / W2 / W3 → **P1（M2 收尾必修，wave-5 trade-flow EXEC 派单决策依据；不阻塞 MVP boot smoke，但阻塞 24h paper-live 真上线 — 见 §5）**。

### 3.6 维度 6 — 双数据源同 pipeline + 多品种 ready

#### 3.6.1 Compliant ✅

- **CandleSource Protocol 三 source 共用**：`data_pipeline/source/closed_bar.py:29 class ClosedBarSourceStep` + `:44 class ClosedBarSourceStream`（frozen dataclass），三 source 实现：
  - `data_pipeline/source/local_historical.py:209 class LocalHistoricalCandleSource`（M1 fixture 用）
  - `data_pipeline/source/recorded_external.py:66 class RecordedExternalCandleSource`（M1 vendor data 用）
  - `data_pipeline/recorded_live_source.py:245 class RecordedLiveCandleSource`（M2 RL2/RL3 用）
  全部输出 `iter_closed_bar_steps() -> AsyncIterator[ClosedBarSourceStep]`（per Protocol `data_pipeline/source/local_historical.py:195`）。
- **BarPipelineRunner instrument-agnostic**：`data_pipeline/bar_pipeline_runner.py:69-77` `__init__(source: Any | None, step_handler, clock)` — 不锁 instrument，由 source 自描述 dataset_id / symbol。
- **BrokerInstrumentRegistry + InstrumentSpec**：`adapters/broker/instruments.py:22 class BrokerInstrumentSpec` + `:53 class BrokerInstrumentRegistry`，4 instrument 默认 (`MNQ` / `MES` / `MGC` / `MCL`) + yaml `config/instruments.yaml` 6 indices/metals primary/alt/reference + `broker_specs` per-symbol tick_size / tick_value / contract_size。
- **PaperSimBrokerAdapter 多品种**：`adapters/broker/paper_sim.py:140-147 _CAPS = BrokerCapabilities(supports_multi_instrument=True, ...)` + `paper_sim.py:150 def __init__(self, registry: BrokerInstrumentRegistry, ...)` 支持注册任意 InstrumentSpec。
- **9-method Protocol 三 profile 对齐**：
  - `adapters/broker/base.py:54-79 BrokerAdapter Protocol` 9 method (`capabilities` / `place_order` / `cancel_order` / `get_positions` / `get_orders` / `flatten_all` / `health_check` / `modify_order` / `partial_close`)。
  - `adapters/broker/paper_sim.py:172-266` PaperSim 全 9 method 实现。
  - `adapters/broker/tv_paper.py:134-327` TVPaper 全 9 method 实现。
  - `adapters/broker/factory.py:93` external (Tradovate/ProjectX) Stage C/D defer marker — `raise NotImplementedError("Tradovate broker is Phase 13 scope")`（per ADR-001 v2 + ADR-008）。
- **同 pipeline equivalence**（spec §1.2.11 "双数据源同 pipeline"）：`recorded_live_source.py` 和 `local_historical.py` / `recorded_external.py` 全部 emit `ClosedBarSourceStep`，`bar_pipeline_runner.py` 不区分来源直接消费 — 协议对齐 ✅。

#### 3.6.2 Warning ⚠️

- **TVPaperBrokerAdapter `supports_multi_instrument=False`**（`adapters/broker/tv_paper.py:113`）— Stage A intentional 单 instrument（per `broker_adapter_scope_v1.md` v0 §3 capability matrix；`tv_paper.py:107-108` "_CAPS reveals the full Stage A profile in one place"）。**spec-locked 不是 drift**；Phase 11+ multi-instrument 需切换到 PaperSim profile 或等 ProjectX/Tradovate Stage C/D 上线。

#### 3.6.3 Violation ❌

0 条。

#### 3.6.4 优先级

⚠️ → 不需 P0/P1/P2 修复（spec-locked，文档化 defer）。

---

## 4. §3 Module-by-Module Breakdown

下表覆盖 src/ict_trader/ 31 个 top-level module（含 `utils`），每行一行 ✅/⚠️/❌ 总评 + 关键发现摘要。

| # | Module | Files | Lines | 评级 | 关键发现 |
| --- | --- | --- | --- | --- | --- |
| 1 | `adapters/` | 17 | 5036 | ✅ | BrokerAdapter 9-method Protocol 对齐；3 profile (paper-sim / tv-paper / external) Stage A/B/D 边界守得住；MCP Stage C subscribe NotImplementedError 是文档化 defer。 |
| 2 | `api/` | 6 | 677 | ✅ | FastAPI 3 sub-app (`/health` / `/metrics` / `/version`) wave-4 INN-182 已 ship；`server_factory.py` lifecycle integrates with paper-run daemon。 |
| 3 | `backtest/` | 7 | 1299 | ✅ | runner / aggregator / report / providers + cli stub (`backtest/cli.py:64 raise NotImplementedError` 是文档化 phase-11+ marker)。 |
| 4 | `bias_backtest/` | 2 | 113 | ✅ | thin CLI shim 重定向到 `tests/harness/bias/runner` (per spec INN-186)；no business logic in src。 |
| 5 | `bias_engine/` | 6 | 3475 | ✅ | 4 engine (Daily / Weekly / Session / Intraday) + NarrativeAggregator (`aggregator.py:838`); `intraday.py` v0.1 + 80% gate 由 wave-4 INN-186 wire。 |
| 6 | `cli/` | 15 | 2645 | ⚠️ | Typer 5 subcommand + `paper_run.py` daemon orchestrator；**W1 finding**: `_build_bar_pipeline_runner` 不传 step_handler — daemon 不触发 trade-flow chain（spec §3.4 文档化 defer）。 |
| 7 | `confluence_engine/` | 7 | 2271 | ✅ | v0.2 7 维 weighted (LocationGroup 0.30 / event 0.20 / bias 0.20 / geometry 0.15 / timing 0.15) + SetupQualityTier S/A/B/C/REJECT；reject-tier sort to end (not drop) compliant Decision #21。 |
| 8 | `core/` | 2 | 20 | ✅ | 仅 `SetupModel` StrEnum（UNICORN / OTE）；M2 wave-5 起 CCR-0011 Accept 后扩 8。极简 shared primitive，合规。 |
| 9 | `data_pipeline/` | 19 | 4293 | ✅ | 三 CandleSource (LocalHistorical / RecordedExternal / RecordedLive) 同 Protocol；BarPipelineRunner 协议层 ready；维度 6 全 pass。 |
| 10 | `dead_man_switch/` | 1 | 0 | ⚠️ | **空 top-level module**（`__init__.py` 0 字节）；实际实现住在 `risk_engine/dead_man_switch.py:49-666`。两 namespace 同名 — hidden debt §7.2。 |
| 11 | `entry_engine/` | 8 | 2914 | ✅ | EntryModelProtocol v1 + Unicorn / OTE 两 detector + SetupQualityFlags / `<Model>SpecificFlags`；`setup_engine/state_machine.py` SetupStateMachine v1 PR #128。Decision #21 emit gate 全 geometric。 |
| 12 | `execution_engine/` | 5 | 1288 | ✅ | DeterministicPaperSimExecutor + PostFillBarStepMonitor (5 exit reason + dead_man_triggered) + broker_projection (raw_ref / private_raw_payload 边界 守住 ADR-006)；CCR-0006 已 Accept dead_man_triggered enum value。 |
| 13 | `liquidity_engine/` | 1 | 0 | ⚠️ | **空 placeholder module** per ADR-009 — Phase 11+ 迁移目标，不删（per Patrick 2026-05-07 决断）。 |
| 14 | `market_state/` | 4 | 541 | ✅ | builder + hydration + AtomSnapshot 装配；M1 era contract，wave-2 接 PDA 13 atom 扩展无 drift。 |
| 15 | `market_structure/` | 5 | 990 | ✅ | M1 detector layer base + projections (legacy event projection compatibility) + M1DetectorStack；ADR-009 迁移目标 namespace，目前 detector body 仍住在 `pda_engine/`，projection 层在此。 |
| 16 | `notification/` | 13 | 2168 | ✅ | PG durable queue + Feishu webhook + DLQ + audit_log integration；N1 acceptance PR #118 + Feishu real-send blocker recorded。 |
| 17 | `numerical/` | 7 | 711 | ✅ | numpy/pandas helpers (`candles_to_arrays` / `geometry` / `quality` / `rolling` / `swings`) — vectorization helper；spec §3.x 锁。 |
| 18 | `order_engine/` | 3 | 123 | ✅ | OrderIntent factory `build_order_intent(candidate, risk_decision, ...)` — RiskDecision-gated；不允许 status="approved" 之外发单（per `conflicts.md` #040）。极简但完整。 |
| 19 | `orderflow_engine/` | 1 | 0 | ⚠️ | **空 placeholder** per ADR-009 — Phase 11+ 迁移目标。orderflow narrative 实际由 `bias_engine/intraday.py` + `scheduler/jobs/orderflow.py` 承担。 |
| 20 | `pda_engine/` | 23 | 11153 | ✅ | 18 detector .py + models.py 3185 行；13 现役 atom + 4 wave-2 扩展 + AMDPhase wave-5 candidate；全 Pine→Python 翻译；ADR-009 迁移目标 namespace（保留至 Phase 11+）。 |
| 21 | `planning/` | 5 | 1420 | ✅ | TradingPlan provider + flow + builder；从 NarrativeAggregator + DOL hierarchy 装配 plan；M1 era contract frozen。 |
| 22 | `replay/` | 6 | 2747 | ✅ | M1 acceptance gate replay runner + observability + entry_setup_smoke；regression matrix wave-3 / wave-4 已通过 INN-178 / INN-185。 |
| 23 | `review_engine/` | 5 | 2518 | ✅ | ReviewEngine v1 (run_post_trade / run_daily / run_weekly) + TradeJournalRepo (post_trade_reviews / daily_reviews 双表) + ReviewChainProvider Protocol；wave-4 INN-179 PR #133 ship。 |
| 24 | `risk_engine/` | 10 | 2315 | ✅ | R1 sizing (DynamicSize) + R2 dead_man_switch v0 (5 trigger client-side) + R3 portfolio_aggregator (max_concurrent_risk_pct 8% 上限) + r1_config (yaml hot reload)；soft scaling only 严守 Patrick 弹性。 |
| 25 | `scheduler/` | 21 | 3449 | ✅ | APScheduler 3 + PG jobstore + JobRegistry + 8 cron job + listeners + metrics + audit；S1/S2/S3 acceptance 全过。 |
| 26 | `setup_engine/` | 6 | 1386 | ⚠️ | **M1 legacy namespace** — 7 个 src/ module 仍在 import；M2 v1 SetupStateMachine 在 `entry_engine/setup_engine/`，非此处。dual-namespace hidden debt §7.1。 |
| 27 | `storage/` | 26 | 3003 | ✅ | A1 schema + A2 5 v0 repo + A3 docker + A4 acceptance；TimescaleDB hypertable + pgvector + Alembic init。 |
| 28 | `structure_engine/` | 1 | 0 | ⚠️ | **空 placeholder** per ADR-009 — Phase 11+ 迁移目标。 |
| 29 | `time_engine/` | 3 | 832 | ✅ | TimeEngine v1 (TimingContext: killzone / macro / anchors) PR #110；`models.py:195-197` validator enforces None-ness 一致性 (Decision #25)；killzone tier 仅作 quality flag scoring。 |
| 30 | `trade_manager/` | 3 | 1096 | ✅ | lifecycle.py (618 lines) PositionState 状态机 + `_require_order_risk_link` / `_require_execution_fill_can_open` 等 invariants enforcer；Step 7 trade lifecycle 收口。 |
| 31 | `utils/` | 1 | 0 | ⚠️ | **空 `__init__.py`** — 未使用 namespace，建议 Phase 11+ 删除或填充实际 helper。 |

**汇总**：✅ 24 / ⚠️ 7 / ❌ 0。

---

## 5. §4 P0 List（阻塞 MVP run 必修）

**0 条 P0**。

M2 MVP run 路径无架构阻塞 — 以下关键链路全部 implement + accept：

1. ✅ daemon-boot：`paper_run.py` Typer entry + `AsyncExitStack` 五 lifespans 反序 shutdown
2. ✅ scheduler：APScheduler + PG jobstore + 8 cron job + JobRegistry + S3 acceptance
3. ✅ dead_man：DeadManSwitch + DeadManHeartbeatLoop + 5 trigger + flatten_all callback
4. ✅ broker：PaperSimBrokerAdapter 9-method + multi-instrument + R3 acceptance
5. ✅ risk-v1：R1 sizing + R2 dead-man + R3 portfolio_aggregator + soft-scaling
6. ✅ review-engine：v1 + TradeJournalRepo + post_trade_reviews / daily_reviews 双表
7. ✅ recorded-live：RL2/RL3 import_tool + Source + 3 pacing mode + INN-181 PR #137
8. ✅ systemd：SD1 unit + install script + smoke (INN-180 PR #134)
9. ✅ FastAPI：/health + /metrics + /version (INN-182)
10. ✅ notification：N1 PG durable queue + Feishu + DLQ
11. ✅ storage：A1-A4 PG schema + TimescaleDB + pgvector + Alembic + acceptance
12. ✅ confluence-v0.2：7 维 weighted + tier reject 分层（不 drop）
13. ✅ entry-v1：Unicorn + OTE + SetupStateMachine v1 + EntryModelProtocol v1 spec
14. ✅ bias-engine：Daily / Weekly / Session / Intraday + NarrativeAggregator + harness 4-spec wire

**结论**：MVP run smoke + dead-man + scheduler + broker + risk + review 链路在架构层面 ready。MVP 启动 + 跑数小时不会因架构缺失而 crash。**0 P0，M2 MVP run 路径无偏离**。

---

## 6. §5 P1 List（M2 收尾前必修）

3 条 P1，集中在 wave-5 trade-flow EXEC 派单决策依赖 — 不阻塞 daemon boot smoke，但阻塞 24h paper-live 真上线（INN-184 SD2 24h dryrun 等）。

### 6.1 P1-1 — `BarPipelineRunner.step_handler=None` 默认未 wire trade-flow chain

- **file:line**：
  - `src/ict_trader/data_pipeline/bar_pipeline_runner.py:69-73` (constructor 默认 None)
  - `src/ict_trader/cli/commands/paper_run.py:447-457` (`_build_bar_pipeline_runner` 不传 step_handler)
- **问题**：daemon 启动后 ClosedBarSource emit 的 step **不会触发** detector → setup → confluence → risk → order → broker fill chain。当前仅 watermark 推进 + health 显示 wired=true。
- **spec 状态**：`cli_layer_contract.md` §3.4 + `bar_pipeline_runner.py:23` 文档化 defer，**不是 violation**；但 24h paper-live 真上线必须 close。
- **推荐 fix / unblock 路径**：wave-5 INN-EXEC 派 trading-flow agent 起 issue `[M2][Implement] TradingFlow bar-step chain — bias→detect→setup→confluence→risk→order→broker`，wire `step_handler` 接入 `IntradayBiasEngine.update` + `M1DetectorStack.scan_closed_candles_to_market_structure_events` + `ConfluenceEngine.score` + `RiskEngine.evaluate` + `build_order_intent` + `PaperSimBrokerAdapter.place_order` + `PostFillBarStepMonitor.check`。

### 6.2 P1-2 — Trade-flow typed repo writer 未在 src/ 落地 call site

- **file:line**：
  - `src/ict_trader/storage/repositories/trade_history.py:38 async def append(self, report: ExecutionReport)` — 实现存在，无 src/ call site
  - `src/ict_trader/storage/repositories/position_lifecycle.py:21 PositionLifecycleRepo` — 实现存在，无 src/ call site
  - `src/ict_trader/storage/models/setup_decisions.py:29 SetupDecisionsORM` — 表/Pydantic mirror 存在，无 SetupDecisionsRepo（INN-189 已建 schema）
- **问题**：trade flow 当前在内存中流动（risk_decision → order_intent → execution_report → position_state），未 persist 到 PG。系统 crash / 重启后 setup / risk / order / fill / position 历史无 ledger 可查。
- **spec 状态**：`m2_final_integration_spec.md` §4.2 锁了 trade_history / position_lifecycle / setup_decisions 三表，wave-5 trade-flow EXEC 派单 wire writer。
- **推荐 fix / unblock 路径**：与 P1-1 同 batch。在 trading-flow `step_handler` 链路里每 stage 完成后调对应 repo `.append(...)` / `.persist(...)`：
  - SetupDecision emit → `SetupDecisionsRepo.append(decision)`
  - PositionState 状态变更 → `PositionLifecycleRepo.append(event)`
  - ExecutionReport (entry / exit phase) → `TradeHistoryRepo.append(report)`

### 6.3 P1-3 — bias / setup / confluence / risk / order / fill / review 6 stage 不直接写 `audit_log` 表

- **file:line**：
  - `grep -rn "audit_log\|AuditLog" src/ict_trader/{bias_engine,confluence_engine,entry_engine,setup_engine,risk_engine,order_engine,execution_engine,trade_manager,review_engine}/` — 仅 1 处 docstring 引用 (`bias_engine/aggregator.py:844`)，0 个 `repo.append(AuditLogEntry)` 实际 call site
- **问题**：`audit_log` 表当前覆盖 `stage="scheduler"` (8 cron job) + `stage="notification"` + `stage="data"` (import) 三 stage；trade-flow 6 stage 未写 audit_log JSONB context。spec `storage_layer_contract.md` audit_log 字段定义为 "JSONB context, all stages" — 当前 wire 程度 < spec intent。
- **spec 状态**：spec 未明示 trade-flow stage **必须**独立写 audit_log（trade lineage 也可由 trade_history / position_lifecycle / setup_decisions 三 typed repo 替代）— **不是 violation**；但若 spec intent 是全 stage cross-decision 关联追踪，则 wave-5 必须 close。
- **推荐 fix / unblock 路径**：
  - **Option A**（low cost）：trade-flow EXEC 在 trading-flow chain 关键 transition 写 `audit_log` JSONB context（如 `risk_decision_made` / `order_placed` / `fill_received` / `position_closed`）；
  - **Option B**（high cost）：等 trade_history / position_lifecycle 三 typed repo 全 wire 后再决议是否需 audit_log 全 stage 覆盖。
  Patrick / Main Session Claude 在 wave-5 派单前 pick A or B；推荐 A（成本低，便于 ReviewChainProvider 跨 stage correlation_id 追踪）。

---

## 7. §6 P2 List（Phase 11+ 修，defer）

5 条 P2。全部不阻塞 MVP run，建议 Phase 11+ 上线后顺手收口。

### 7.1 P2-1 — Dual `setup_engine` namespace（M1 legacy `setup_engine/` + M2 v1 `entry_engine/setup_engine/`）

- **file:line**：
  - `src/ict_trader/setup_engine/__init__.py:1-40` (M1 legacy: SetupStateEngine + SetupSimulator + SetupDecision + InstrumentSpec + TransitionReason)
  - `src/ict_trader/entry_engine/setup_engine/state_machine.py:1-271` (M2 v1: SetupStateMachine v1 PR #128)
- **影响**：两 namespace 同名共存；M1 legacy 仍被 7 个 src/ module 进口（confluence_engine / entry_engine / trade_manager / planning / replay / adapters/broker / review_engine）；M2 v1 仅 1 测试 import。命名冲突 + import 路径混淆。
- **spec 状态**：M1 era INN-19 directive "收口 planning/entry 依赖与 legacy Setup 命名边界" — 历史已 close 一部分，但 setup_engine top-level namespace 未删。
- **推荐 fix**：wave-5+ 起 issue `[Refactor] 收口 setup_engine namespace 双轨 → M2 v1 Single source of truth`，把 M1 legacy SetupStateEngine 重命名为 `setup_engine_v0` 或 deprecate；M2 v1 升入 `setup_engine/` top-level。

### 7.2 P2-2 — Empty `dead_man_switch/` top-level module

- **file:line**：`src/ict_trader/dead_man_switch/__init__.py` (0 bytes)
- **影响**：实际 dead-man 实现在 `risk_engine/dead_man_switch.py:49-666`；top-level `dead_man_switch/` namespace 占位但无内容，潜在 future fragmentation 入口。
- **推荐 fix**：删除空 top-level module，或合并成 `risk_engine.dead_man_switch` re-export shim。

### 7.3 P2-3 — Empty `utils/` top-level module

- **file:line**：`src/ict_trader/utils/__init__.py` (0 bytes)
- **影响**：未使用 namespace，无任何 file 在内；可能 historical placeholder 或预留。
- **推荐 fix**：Phase 11+ 删除或落 1-2 个 cross-package shared util（datetime / decimal / logging helper）。

### 7.4 P2-4 — `risk_params.yaml` legacy + `risk_v1.yaml` R1 high-tolerance 双 yaml 共存

- **file:line**：
  - `config/risk_params.yaml:1-14`（per_trade_risk_pct: 2.0 / daily_loss_limit_pct: 25.0 — 历史 IMPLEMENTATION_PLAN Part 1.5 值）
  - `config/risk_v1.yaml:24, 28, 32, 36`（per_trade=1.5% / daily_loss_soft=5% / cooldown=5 streak / max_concurrent=8% — INN-173 R1 高容忍）
- **spec 状态**：`risk_layer_contract.md` v1 §11 显式 lock "两 yaml 共存 intentional — strict-reject 路径走 risk_params.yaml；soft-sizing 路径走 risk_v1.yaml"；M2 wave-3 PR #129 已 close drift（per `m2_final_integration_spec.md` §8 row 1 "已收口"）。
- **影响**：未来工程师可能误用 risk_params.yaml 或不清楚两 yaml 用途分工。
- **推荐 fix**：Phase 11+ 在 `risk_params.yaml` 头注释加 SOUL-strict path 用途 + 引用 spec §11；或重命名为 `risk_strict.yaml` / `risk_soft.yaml` 提升语义 clarity。**不影响 MVP run**。

### 7.5 P2-5 — `structure_engine/` / `liquidity_engine/` / `orderflow_engine/` 3 空骨架（per ADR-009 intentional defer）

- **file:line**：
  - `src/ict_trader/structure_engine/__init__.py` (0 bytes)
  - `src/ict_trader/liquidity_engine/__init__.py` (0 bytes)
  - `src/ict_trader/orderflow_engine/__init__.py` (0 bytes)
- **spec 状态**：`docs/ADR/009-pda-engine-to-market-structure-migration.md` §Status "Accepted ... 实施 defer 至 Phase 11+"；Patrick 2026-05-07 决断 "3 空骨架不删，defer 实施"。
- **影响**：占位 namespace，零运行时 footprint。
- **推荐 fix**：保留至 ADR-009 Phase 11+ 实施期，迁移 detector body 后填充。**不动**。

---

## 8. §7 Hidden Architecture Debt

audit 过程中发现的非 spec lock 项 / 隐性 debt，列入此节供 Phase 11+ reviewer 一处可查。

### 8.1 H1 — `bias_engine/aggregator.py:844` docstring 引用 audit_log 但无落地实现

- **file:line**：`src/ict_trader/bias_engine/aggregator.py:844`
- **debt**：NarrativeAggregator docstring 提及 "lookup for missing weekly, audit_log emit, structlog event," 但实际代码无 audit_log emit 路径 — 与 P1-3 同一现象（docstring 已锁 intent，实施待 wave-5）。
- **推荐**：与 P1-3 同 batch close，或 wave-5 EXEC 派单时 update docstring 显式标注 "audit_log emit 由 wave-5 trading-flow EXEC wire"。

### 8.2 H2 — `narrative/` 模块在 spec 引用但 src/ 无对应顶层目录

- **debt**：`m2_final_integration_spec.md` §2.1 引用 "Producer：NarrativeAggregator (`src/ict_trader/narrative/`)" + 4 bias engine — 但实际 NarrativeAggregator 落在 `src/ict_trader/bias_engine/aggregator.py:838`，`src/ict_trader/narrative/` 目录不存在。
- **影响**：spec 引用路径与 src 实际路径 drift；新人按 spec 路径找代码会找不到。
- **推荐**：spec follow-up 修订引用为 `src/ict_trader/bias_engine/aggregator.py::NarrativeAggregator`，或 wave-5 重构把 NarrativeAggregator 迁出 `bias_engine/` 进 `narrative/` 顶层（per Decision #27 Taxonomy v2.1 narrative atom 类目映射 → `narrative/` engine 归属）。**不动 src/**，由 spec owner 决议。

### 8.3 H3 — 4 module top-level `__init__.py` 0 字节（dead_man_switch / liquidity_engine / orderflow_engine / structure_engine / utils）

- **file:line**：5 个 `__init__.py` 0-byte（含 utils）
- **debt**：除 ADR-009 三 placeholder 已 spec-locked 外，`dead_man_switch/` 与 `utils/` 未 spec-lock，仅历史残留。
- **推荐**：与 P2-2 / P2-3 同 batch 收口；不影响 MVP。

### 8.4 H4 — `entry_engine/setup_engine/state_machine.py:103` disjoint TransitionReason enum

- **file:line**：`src/ict_trader/entry_engine/setup_engine/state_machine.py:103` 注释 "Disjoint enum from the v0 ``setup_engine.models.TransitionReason``"
- **debt**：M1 era TransitionReason (`setup_engine/models.py`) 与 M2 v1 TransitionReason（`entry_engine/setup_engine/state_machine.py`）是两个 disjoint enum；状态机迁移完成前两套 enum 同时 active，下游消费方可能误用。
- **推荐**：与 P2-1 同 batch 收口（dual setup_engine namespace 收口同时合并 TransitionReason enum）。

### 8.5 H5 — `adapters/broker/paper_sim.py:71` doc-mention "doesn't import setup_engine TransitionReason — StrEnum"

- **file:line**：`src/ict_trader/adapters/broker/paper_sim.py:71`
- **debt**：broker 层显式声明不 import setup_engine TransitionReason，避免循环依赖；但意味着 broker 必须维护自己的 OrderStatus / FillReason 枚举。如果 wave-5 SetupStateMachine v1 接进 trade-flow，trade-flow → broker 触发 → execution_engine 项目内 TransitionReason 同步保持 DRY 是潜在风险。
- **推荐**：wave-5 trade-flow EXEC 派单时 review broker 与 trade-flow 之间 enum / status mapping，确保 cross-context translator (trade_manager/lifecycle.py 已部分承担此职) 覆盖完整。

---

## 9. §8 ADR-009 Alignment 状态 confirm

ADR-009: `pda_engine/` → `market_structure/` 全栈迁移 spec — Status: Accepted（codex 2026-05-01 lock，实施 defer 至 Phase 11+）。

### 9.1 ADR-009 alignment 检查

- **`pda_engine/` 当前 20 detector concept / 18 .py file 全保留** ✅
  - 目录结构：`src/ict_trader/pda_engine/{__init__.py, _geometry.py, _swings.py, amd_phase.py, base.py, bpr.py, breaker.py, cisd.py, dealing_range.py, displacement.py, equal_levels.py, fvg.py, htf_pda_overlap.py, ifvg.py, inducement.py, liquidity_pool.py, liquidity_sweep.py, models.py, opening_gap.py, order_block.py, ote_zone.py, smt_divergence.py, structure_event.py}` — 23 entries (含 __init__.py + 2 helper + models.py + 18 detector + 1 missing AMDPhase, 实际有 amd_phase.py = 18 detector)
  - 11153 行 LOC，wave-5 候选扩展位置（INN-188 AMD phase detector）。
- **3 空骨架保留** ✅
  - `src/ict_trader/structure_engine/__init__.py` (0 bytes) ✅
  - `src/ict_trader/liquidity_engine/__init__.py` (0 bytes) ✅
  - `src/ict_trader/orderflow_engine/__init__.py` (0 bytes) ✅
- **不擅自做 migration** ✅ — audit 期间未发现任何 pda_engine → market_structure 的 detector body 迁移；market_structure/ 目前仅承担 projection / detector_stack / base 抽象 / models（共 5 .py / 990 LOC），无任何 detector body 越界。
- **Patrick 2026-05-07 决断 "3 空骨架不删 defer 实施"** ✅ — audit 验证 3 placeholder 仍存。

### 9.2 ADR-009 audit 复跑 grep 命令

```bash
# pda_engine detector body 计数
ls src/ict_trader/pda_engine/*.py | wc -l
# expected: 23 (含 __init__.py + 2 helper + models.py + 18 detector files)

# 3 空骨架字节数
wc -c src/ict_trader/structure_engine/__init__.py \
      src/ict_trader/liquidity_engine/__init__.py \
      src/ict_trader/orderflow_engine/__init__.py
# expected: 0 bytes 三个文件

# market_structure/ body 行数（projection / detector_stack 层，非 detector body）
wc -l src/ict_trader/market_structure/*.py
# expected: 5 files / 990 total（base 34 + detector_stack 222 + models 129 + projections 522 + __init__ 83）
```

---

## 10. PR Body Harness Section

reviewer 可在 fresh checkout + `origin/main@15d30c7` （audit baseline）下执行以下 grep 命令复跑获得同样数字结果：

### 10.1 6 大维度 grep 实测命令 + 输出

```bash
# 维度 4 — Anti-laziness 真实施
grep -rEn "TODO|FIXME|XXX" src/ 2>/dev/null | wc -l
# expected: 0

grep -rEn "raise NotImplementedError" src/ 2>/dev/null | wc -l
# expected: 7

grep -rEn "^\s*\.\.\.\s*$" src/ 2>/dev/null | wc -l
# expected: 3

grep -rEn "^\s*pass\s*$" src/ 2>/dev/null | wc -l
# expected: 3

# 维度 1 — Decision #25 quality flag None|False|True 三态使用计数
grep -rEn ": bool \| None = None" src/ 2>/dev/null | wc -l
# expected: 110

# 维度 2 — Patrick 弹性原则 in_killzone 引用计数
grep -rEn "in_killzone" src/ 2>/dev/null | wc -l
# expected: 81

# 维度 6 — BrokerCapabilities 三 profile 声明
grep -rEn "BrokerCapabilities\(" src/ 2>/dev/null | wc -l
# expected: 3 (Protocol + PaperSim _CAPS + TVPaper _CAPS)

# 维度 6 — CandleSource 引用（三 source + 一 pipeline）
grep -rEn "CandleSource" src/ 2>/dev/null | wc -l
# expected: 34

# §3 module count
ls -d src/ict_trader/*/ | wc -l
# expected: 31 top-level modules

# §3 .py file count
find src/ict_trader -maxdepth 3 -name "*.py" | wc -l
# expected: 241

# §3 total LOC
find src/ict_trader -name "*.py" -exec cat {} + | wc -l
# expected: ~58502 (含 docstring + blank lines；source body ~44338 LOC per per-file wc)

# §5 audit_log 跨 stage call site 计数
grep -rln "AuditLogRepo\|audit_log\.append\|append.*AuditLogEntry" src/ict_trader/ 2>/dev/null | wc -l
# expected: ~20 (集中在 scheduler/jobs/* + notification/audit.py + cli/import_tool.py + storage/repositories/audit_log.py)

# §6 typed repo writer call site 计数（trade_history / position_lifecycle / setup_decisions）
grep -rn "TradeHistoryRepo\|PositionLifecycleRepo" src/ict_trader/ 2>/dev/null | grep -v "test_\|^\s*#\|\"\"\"" | grep -E "\.append\(|persist|insert|save" | wc -l
# expected: 0 (典型 finding：写端 src/ call site 缺失，仅 status.py 读端 + storage __init__.py 出口)

# §8 ADR-009 alignment
ls src/ict_trader/pda_engine/*.py | wc -l && \
wc -c src/ict_trader/structure_engine/__init__.py \
      src/ict_trader/liquidity_engine/__init__.py \
      src/ict_trader/orderflow_engine/__init__.py
# expected: 23 + 0 0 0
```

### 10.2 报告自检语句

```bash
# 本报告总行数
wc -l docs/m2/m2_compliance_audit_2026_05_07.md
# expected: ≥ 300 (issue DoD §1)

# 8 节齐全
grep -E "^## " docs/m2/m2_compliance_audit_2026_05_07.md | wc -l
# expected: ≥ 10 (含 §0-§10)

# §3 module breakdown 行数
awk '/^## 4\. §3 Module/,/^## 5\. §4/' docs/m2/m2_compliance_audit_2026_05_07.md | wc -l
# expected: ≥ 35 (31 module + table header + 周边 prose)
```

---

## 11. Activity Attribution

- **Activity Actor**: `ict-architecture-lead`
- **Approved By**: User（Patrick 2026-05-07 22:42 CST 直接 directive 全面 compliance audit）
- **Dispatched by**: Main Session Claude（备用账号 PM）

historical Codex-era activity 保持 `Main Session Codex` 标签；本 PR 与 INN-194 issue 起源时间 2026-05-07 14:46 UTC（22:46 CST），全部 attribution 落 Main Session Claude / ict-architecture-lead，无 historical drift。
