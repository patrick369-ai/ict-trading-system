# M2 Charter Draft

Activity Actor: `ict-architecture-lead`

Approved By: User (pending)

Dispatched by: Main Session Claude

Issue: `INN-120` `[M1→M2][LEAD] M1 Acceptance Declaration + M2 Charter Draft`

Branch: `agent/ict-architecture-lead/47366cb8`

Baseline: `5424d11` / functional baseline `955bec5`

Current task time confirmed: 2026-05-05 22:12:00 CST / `2026-05-05T22:12:00+08:00`

Status: Draft — 候选池中性评估，**Lead 不预设主推方向**，最终 M2 scope 由 User 拍板。

---

## 1. Context: M1 Done, What's Next?

引自 `docs/m1/agent_collaboration_model.md` §5（项目验收口径，未改写）：

```text
- 能在 replay 环境中复现一笔完整 Unicorn trade lifecycle。
- 每一笔交易能追溯到 TradingPlan。
- 每一个 setup decision 能追溯到 detector 输出。
- 每一个 order intent 都来自 TradeCandidate + RiskDecision。
- 每一次 replay 都能生成 review skeleton。
```

详细 evidence trail 见 `docs/m1/m1_acceptance_declaration.md` §2 Evidence Matrix +
§3 NQ Unicorn / §4 NQ OTE evidence trail。本文档假设 User 已读过该 declaration 并即将
裁决 M1 done，再据此选定 M2 scope；**如果 User 决定 M1 not yet**，本文档应作废重写。

M1 边界已明确 carry-out 的 future scope（详见 declaration §5 Out-of-Scope）：

- multi-symbol production 路径与 `CCR-0004` (Proposed)
- live broker / Tradovate / external LLM / live feed
- Phase 5 Confluence Engine v0
- Phase 7 LLM Bias v1（Weekly / Session / Intraday + 80% 硬闸 backtest harness）
- Phase 10 Risk Manager v1（sizing / 止损 / cooldown / dead-man switch）
- recorded-live capture adapter / future realtime adapter
- `pda_engine` legacy → `market_structure` / Decision #26 Pine→Python translation 的全栈完成

这些条目共同构成 M2 候选池的来源；本文档把它们与 `HANDOFF.md` Phase 1-15 路线图、
`Project_Memory_and_Strategy.md` 决议 #26 / #27、`SOUL.md`「使命」与「唯一判断准则」
对齐后，整理成中性候选名单。

---

## 2. M2 Charter Approach

**Lead 不预设 M2 主推方向**。Charter 阶段的产出是候选池 + 评估矩阵，让 User 在拍板时
看到「每个候选要解决什么 / 做完它系统离实盘更近多少 / 它会动哪些 contract / 风险在哪」。

候选池策略：

- 每个候选都对应 `HANDOFF.md` Phase 1-15 路线图中**已识别但未启动的明确 Phase**，或
  M1 declaration §5 中 carry-out 的 future scope，不引入新方向。
- 评估只看四个维度：**One-line scope / SOUL alignment / Estimated scope / Dependencies / Risks**，
  外加 **Out-of-Scope** 防 scope 爆。
- **不写「我建议 / 我推荐 / 我认为 X 最重要」**；候选间不做大小排序，只在 §4 矩阵中
  给客观度量。
- **不假设 User 的业务方向**：multi-symbol vs live broker vs LLM bias v1 vs Risk Manager v1
  各有合理理由，由 User 自己排序。
- 候选执行 issue（INN-121+）**不在本 charter 内创建**；M2 scope 拍板后，由
  Main Session Claude 单独执行 activation guard。

判断每个候选时使用的对齐准则（来自 `instructions/SOUL.md`）：

> 做完这件事，量化系统的入场 / 出场 / 风控判定，是否变得更机械、更可复现、更接近实盘？

候选给出 1-3 句 SOUL alignment 时围绕这个问题作答；不写「值得研究 / 看起来不错 / 很有意思」。

---

## 3. M2 Scope Candidates

候选编号仅作引用，不暗示优先级。所有候选 inherit M1 的 no-go: **不接 live LLM、live feed、
broker、external API、token、secret、real orders**，除非候选明确在 scope 内显式开此口子并附
配套 issue + 用户批准 + Main Session Claude activation。

### M2-Candidate-A: Multi-symbol production path (CCR-0004 + InstrumentMetadata + ES / YM 入产)

- **One-line scope**: 把 `CCR-0004` (`InstrumentMetadata` / `SessionCalendar` / `RolloverBoundary` / `GapClassification`) 从 `Proposed` 推到 `Accepted`，并在 Market Data / Market Structure / Market State / Trading Flow / QA 五个 context 内落地最小可消费的 contract 实现，使 ES / YM 等品种能进入 production replay 路径而不是只跑 sanitized smoke slice。
- **Source roadmap**: `docs/m1/contract_change_requests.md` §7 CCR-0004; `docs/m1/work_orders.md` §55 INN-102 / §56 INN-108 / §57 INN-114 governance trail; `HANDOFF.md` Phase 1（数据管道）+ Phase 13（Broker 切 Tradovate）的多品种基础。
- **SOUL alignment**: 多品种 `tick_size` / session calendar / rollover boundary 由 contract-visible registry 决定，而不是 Structure layer 用 price increment / symbol substring 猜测，可复现性提升；它让"哪个品种、哪个 session、哪种 gap 是合法 vs 异常"机械化，**接近实盘**。但它不直接让单笔交易判定更机械——这是基础工程而非交易判定增强。
- **Estimated scope**: 中（多 context contract + provider + 多品种 fixture）。CCR 决议本身较小，落地 5 个 context 的 minimum-acceptable shape 是工作量大头。
- **Dependencies**: M1 done；CCR-0004 决议；user 是否提供（read-only profile）authoritative session calendar 数据来源；future ES / YM realdata slice 的 sanitized 边界（不允许全 raw CSV）。
- **Risks**: registry shape 一旦 accept 就会 lock-in；mini ↔ micro equivalent 这类业务问题如果不在 CCR 内显式 hold，下游会再次出现 "ES vs MES 是否互通" 之类边界 ambiguity。
- **Out-of-Scope**: 不接 live data feed、不实现 authoritative production calendar 服务（接受 versioned local snapshot 即可）、不允许同时升级 detector 内部判据（保留在 Pine→Python 路径）。

### M2-Candidate-B: Phase 5 Confluence Engine v0

- **One-line scope**: 起草 `confluence_engine` 的 5 维评分骨架，让 atom 层（13 个 detector）+ DOL / KZ / HTF / setup evidence 的组合能输出 `ConfluenceScore`，作为 `TradeCandidate` 与 `RiskDecision` 之间的可解释 deciding layer。
- **Source roadmap**: `HANDOFF.md` 顶部 "Sprint 4 候选三选一" 第 1 项；`Project_Memory_and_Strategy.md` Decision #27 Layer 3 SOPs（analysis 段）；`knowledge/conflicts.md #039` 设计约束锁；`HANDOFF.md` Layer 4 Engines §"❌ 空骨架 / 未启动 → confluence_engine"。
- **SOUL alignment**: 当前 setup → candidate → risk → order 的链路里，`confluence_score` 字段在 contract §6.2 中存在但没有 producer；Confluence v0 让 setup quality 与 trade decision 由可计分的 atom 组合产生而不是 quality_flags dict，**入场判定更机械**。但风险是 v0 评分公式仍是产品决策，不能由 SOP yaml 完全覆盖。
- **Estimated scope**: 中（v0 不要求 13 个 atom 全消费，但 5 维评分 + 测试 + setup integration 必须齐全）。
- **Dependencies**: M1 done；不需要 multi-symbol；不需要 live broker；可与 Candidate-A 并行（不冲突 contract surface）。
- **Risks**: 评分维度选择是产品决策；如果 v0 评分公式没有外部 backtest 验证，可能成为 detector 之上的"看起来很对但永远不验证"的 dead layer。
- **Out-of-Scope**: 不实现 Phase 7 LLM Bias v1、不实现 Risk Manager v1、不改 detector 内部判据、不接 live feed、不替换 `quality_flags` 现有字段。

### M2-Candidate-C: Phase 7 LLM Bias v1（Weekly / Session / Intraday + 80% 硬闸 backtest harness）

- **One-line scope**: 在 Daily Bias v0（M1 已完成）之上扩展 Weekly / Session / Intraday Bias engines，并落地 80% accuracy 硬闸 backtest harness 与 prompt regression matrix；continue 用 fake / recorded LLM payload 作 deterministic gate，真实 external LLM 仍 future。
- **Source roadmap**: `HANDOFF.md` Sprint 4 候选 / Phase 7 LLM Bias 与 Patrick review #5 项；`Project_Memory_and_Strategy.md` Phase 1-15 路线图 Phase 7；`HANDOFF.md` Layer 1 atoms - narrative 类（7/7 全 LLM 驱动留 v1）。
- **SOUL alignment**: Weekly / Session / Intraday Bias 决定 directional_bias / DOL / 12 种 weekly profile 输入，是 `MarketNarrative` 与 `TradingPlan` 的唯一权威；80% 硬闸 backtest 让 LLM 输出从"听起来对"变成"通过 reproducible accuracy gate"。**入场方向由可复现 backtest 验证**而不是 prompt 直觉，**接近实盘**。
- **Estimated scope**: 大（4 个 bias engine 不一定全做；80% 硬闸 backtest harness 是独立工程；prompt regression matrix 涉及 fixture 治理）。可拆 sub-candidate：C1 = Weekly Bias only + harness；C2 = Session / Intraday Bias；C3 = 80% 硬闸 harness only。
- **Dependencies**: M1 done；不需要 multi-symbol；fake / recorded payload 已在 `INN-45` / `INN-50` 落地，可以直接消费；real Anthropic key 仍为 future。
- **Risks**: prompt 与 fixture 互相耦合；harness 如果只跑 mock，long-term 会与真实 provider behavior 漂移；80% 这个数字本身是产品决策，需要 User 确认是否接受。
- **Out-of-Scope**: 不接 live LLM provider（除非 User 显式开口子）、不改 Daily Bias v0 prompt 边界、不动 paper-sim execution、不改 Risk Manager。

### M2-Candidate-D: Phase 10 Risk Manager v1（仓位 sizing / daily 止损 / 连亏冷静期 / dead-man switch）

- **One-line scope**: 把当前 minimum `RiskDecision` 升级为可配置的 v1 Risk Manager：`max_risk_pct_per_trade` 真正驱动 position size、`max_daily_loss_pct` 与 `consecutive_loss_streak` 触发 cooldown / no-trade、dead-man switch 在 stop loss 失效时强制平仓、multi-setup 同 bar 资金竞争从 dict-insert 顺序升级为显式 policy。
- **Source roadmap**: `HANDOFF.md` Sprint 4 候选 / Phase 10 Risk Manager；`Project_Memory_and_Strategy.md` Phase 1-15 路线图 Phase 10；`HANDOFF.md` `conflicts.md #040` Sprint 3.4 浮现的 multi-setup 同 bar fill 资金竞争隐含约束；`SOUL.md` "纪律预置 = 引擎出厂默认 1% / 3% / 1:2 RR"。
- **SOUL alignment**: 风控参数从 `RiskBudget` placeholder + minimum policy 升级为可计分、可拒绝、可冷静期触发的 v1，**风控判定更机械、更接近实盘**。这是 SOUL 工作权重表中 "ICT 理论 → 可下单引擎落地" 的核心一环。
- **Estimated scope**: 中-大（contract surface 较小，但 sizing / cooldown / dead-man switch / multi-setup policy 四件套各自有测试矩阵）。
- **Dependencies**: M1 done；不需要 multi-symbol；不需要 live broker；可与 Candidate-A / Candidate-B / Candidate-C 并行（不动同一 contract）。需要 User 确认默认风控参数（`SOUL.md` 写 1% / 3% / 1:2 RR，但 v1 是否完全延用是产品决策）。
- **Risks**: dead-man switch 与 paper-sim execution 的交互需要明确（paper-sim 没有真实订单，dead-man 是模拟还是真实关单？）；multi-setup policy 一旦 lock 会影响 Confluence Engine 设计。
- **Out-of-Scope**: 不接 live broker、不改 setup / candidate / OrderIntent contract（除非新增 fields，需 CCR）、不实现 trailing SL（M1 contract 已留 placeholder，但 v1 不要求 trailing），不替代 Confluence Engine。

### M2-Candidate-E: Live broker connection (Tradovate adapter, ADR-001 Stage C)

- **One-line scope**: 把 `BrokerAdapter` 从 fake / paper-sim 扩到 Tradovate（`ADR-001-revised.md` Stage C），具备 demo account 连通、`OrderIntent → ExecutionReport` 真实 projection、connection guard 与 reconnect policy；M1 期间 fake broker 路径继续保留作 deterministic baseline。
- **Source roadmap**: `Project_Memory_and_Strategy.md` Phase 1-15 路线图 Phase 13 Broker 切 Tradovate + ADR-001 Stage C；`HANDOFF.md` Phase 14 Demo Account 完整验证。
- **SOUL alignment**: live broker 是 SOUL 中"实盘是裁判"的最直接体现；`OrderIntent → ExecutionReport` 真实 projection 让风控 / 撮合 / 滑点 / 拒单等行为不再 mock，**最大幅度接近实盘**。但这同时引入最高风险：账户、资金、断网、监管、合规。
- **Estimated scope**: 大（broker SDK / OAuth / WebSocket / 风控对账 / reconnect / failure mode 的全套 contract + 测试 + demo account）。
- **Dependencies**: M1 done；user 显式开 live broker / token / secret no-go；demo account 凭据；Risk Manager v1（Candidate-D）建议先行，否则 live 路径上的 sizing / cooldown / dead-man switch 将不完整；CCR 必须先行（fake broker → live broker projection 的所有 contract delta）。
- **Risks**: token / secret 处理失误的 blast radius 极大；ADR-001 Stage C 升 Stage D（Tradovate live） 的边界一旦松，未来回退困难；demo account 行为与 live 仍存在差异。
- **Out-of-Scope**: 不直接上 live capital；不替代 paper-sim 路径（必须双轨）；不绕过 Risk Manager；不绕过 dead-man switch。

### M2-Candidate-F: Recorded-live capture adapter（capture 真实 OHLCV → deterministic replay）

- **One-line scope**: 把 closed candle stream contract §2.7 中的 future `recorded-live` 边界落地为最小可消费的 capture adapter：从 live data adapter 截取 normalized closed candles + adapter diagnostics，存为 versioned local capture，replay 路径只读，不发 live 网络调用。这是 `local_historical sanitized slice` 与 `future realtime candle adapter` 之间的 stepping stone。
- **Source roadmap**: `docs/m1/contracts.md` §2.7 Closed Candle Stream（future `recorded-live`）；`HANDOFF.md` Phase 1 数据管道 + Phase 12 上云 + Phase 13 broker；`docs/m1/architecture_lead_memory.md` §13 INN-78 Closed Candle Stream Governance。
- **SOUL alignment**: 比 sanitized 20-row slice 更接近真实 vendor / adapter 行为（含 reconnect、duplicate、revised closed bars 等 corner case），**让 replay 与实盘的差距更小**；同时 deterministic 仍能保留，因为是 versioned capture。
- **Estimated scope**: 中（capture format + dedup / revision policy + acceptance gate；不涉及 live trading）。
- **Dependencies**: M1 done；可在 Candidate-A multi-symbol 之前或之后；不需要 broker；建议在 Candidate-E live broker 之前完成，可先于 live 路径暴露 vendor corner case。
- **Risks**: capture 文件大小 / 版本治理 / 用户 raw CSV 处理边界（参考 `INN-54` / `INN-55` 已建立的 read-only profile + sanitized slice 规则）；recorded-live 与 future realtime adapter 之间如果不显式分层，capture replay 会被错认成 realtime readiness。
- **Out-of-Scope**: 不接 live feed / network；不实现 future realtime candle adapter；不允许提交 full raw CSV；不接 broker / external LLM。

### M2-Candidate-G: DOL Provider Hardening + Phase 5 Confluence 派生原子最小集

- **One-line scope**: 在 `MarketNarrative.draw_on_liquidity` 已有的 `Decimal ↔ EntityRef` 回溯校验（commit `60fc76d Tighten structured plan DOL evidence validation`）基础上，新增一个 explicit DOL provider，把 `htf_key_levels` / `m90_high_low` / `dealing_range` / `premium_discount` / `liquidity_void` 这些 Phase 5 派生 atom 从 `HANDOFF.md` "Phase 5 Confluence 派生" 列入实施；它们是 setup quality 的 evidence 输入，不是 deciding layer。
- **Source roadmap**: `HANDOFF.md` "Layer 1 Atoms 已实现 13 / 49"；`HANDOFF.md` Layer 1 未实现 36 个分布；`docs/m1/contracts.md` §3.3 setup evidence; `Project_Memory_and_Strategy.md` Decision #21 / #27 永久原则。
- **SOUL alignment**: DOL 与派生 key level 让 setup evidence 更精细化，**入场 evidence 解释力提升**；但它本身不增加 deciding layer，不直接驱动 candidate / risk / order。它是 Confluence v0 的输入半成品。
- **Estimated scope**: 小-中（每个派生 atom 半天到 1 天；DOL provider hardening 较小）。
- **Dependencies**: M1 done；不冲突 Candidate-A / B / D；与 Candidate-B Confluence v0 互为前后置（先做 G 让 B 有更多输入；先做 B 让 G 有消费方）。
- **Risks**: 如果 G 单独做、不接 B / D，派生 atom 容易变成 "做完没人消费" 的 dead atoms；这正是 `HANDOFF.md` `atom_minimalism` 警告的反例。
- **Out-of-Scope**: 不实现 Phase 5 Confluence 评分；不改 detector 内部判据；不接 LLM；不改 risk / order。

### M2-Candidate-H: Decision #26 Pine→Python detector redo 收口（M1 内未完成的 detector 内部判据）

- **One-line scope**: 把 `Project_Memory_and_Strategy.md` Decision #26 列出的 Phase 2/3 + Phase 3 后续 4 个 + Phase 4 全部 5 个 detector，从 from-scratch 路径全栈 redo via Pine→Python，与 ICT canonical Pine 翻译对齐，按 `docs/PINE_TO_PYTHON_METHODOLOGY.md` + ADR-005 锁定。这是 M1 期间放着不动、靠 contract §2.2 Legacy Status Mapping 暂时桥接的项。
- **Source roadmap**: `Project_Memory_and_Strategy.md` Decision #26 / Decision #27；`docs/m1/contracts.md` §2.2 Legacy Status Mapping + §9 Code Migration Notes；`HANDOFF.md` "保留资产 / Sprint 1 redo via Pine"。
- **SOUL alignment**: detector 内部判据 redo 让 detector 与 Pine 社区基准 / ICT canonical reference 对齐，**结构识别更可复现**；但它是 commodity layer（HANDOFF "差异化预算审计" 警告），不是 deciding / risk / live 直接增量。
- **Estimated scope**: 大（覆盖 4-5 个 detector + Pine alignment benchmark + adapter 包装；Decision #26 master doc 估 ~2 周全栈 redo）。
- **Dependencies**: M1 done；用户协助 Pine 候选挑选（Decision #26 列了 OB Pine 候选风险）；不与 multi-symbol / Confluence / Risk / live broker 冲突。
- **Risks**: detector redo 期间双轨维护；Pine 翻译路径与 ICT canon 偶尔冲突时的 adapter 决策；如果 M2 主推方向是 deciding / live / risk，H 会与差异化预算冲突（HANDOFF Sprint 3.4 永久教训四条之一）。
- **Out-of-Scope**: 不修改 contract §2 / §3 / §4 / §5 / §6 / §7（ev status mapping 表格除外，需要 CCR）；不改 setup / risk / order；不接 live；不替换 SOP / Engine。

---

## 4. Evaluation Matrix

各候选客观度量；**不评分、不排序、不预设 User 倾向**。"Suggested Order" 列只表达若干候选间的
依赖偏序（A before B 不等于 A 比 B 重要），User 可自行打散。

| Candidate | Estimated Scope | SOUL Alignment（"接近实盘"维度） | 关键 Dependencies | 主要 Risks | Suggested Order Notes |
| --- | --- | --- | --- | --- | --- |
| A. Multi-symbol (CCR-0004) | 中 | 多品种 contract metadata 取代 heuristics → 可复现 | M1 done; CCR-0004 decision; sanitized session calendar 数据 | mini ↔ micro 等价问题如不显式 hold 会反复出现 | 与 B / C / D / G 不冲突；建议**先于 E live broker**（live 多品种风险更高） |
| B. Confluence Engine v0 | 中 | setup quality 由可计分的 atom 组合产生 → 入场判定更机械 | M1 done; 不依赖 multi-symbol | v0 评分公式难以独立验证 | 与 G 互为前后置；不与 A / D 冲突 |
| C. LLM Bias v1 + 80% 硬闸 | 大 | bias / DOL 来源由 reproducible backtest 验证 → 接近实盘 | fake/recorded LLM 已在 `INN-45/50` 落地；real provider 可仍 future | prompt × fixture 耦合；80% 数字是产品决策 | 可与 A / D 并行；与 B 在 narrative → plan 接口轻冲突，需联合 review |
| D. Risk Manager v1 | 中-大 | 风控参数从 placeholder 变成强制 enforcement → 接近实盘 | M1 done; 默认风控参数确认 | dead-man switch 与 paper-sim 交互；multi-setup policy lock-in | 建议**先于 E live broker**；不与 A / B / C 冲突 |
| E. Live broker (Tradovate) | 大 | live 路径 = "实盘是裁判" 的直接体现 → 最大化接近实盘 | M1 done; user 显式开 live no-go; demo account; 建议先 D | token/secret blast radius 极大；ADR-001 Stage 升级难回退 | 建议在 D 之后；CCR 必须先行；与 F 互补但不强依赖 |
| F. Recorded-live adapter | 中 | replay 包含真实 vendor corner case → 比 sanitized slice 接近实盘 | M1 done; sanitized capture 边界 | capture 文件治理；recorded-live 误读为 realtime readiness | 建议**先于 E live broker**；与 A / B / C / D 不冲突 |
| G. DOL Provider hardening + 派生 atom 最小集 | 小-中 | setup evidence 解释力提升 → 入场 evidence 更精细 | M1 done; 不冲突 A / B / D | 派生 atom 单独做无消费方 = dead atoms | 与 B 互为前后置；可作为 B 的 enabler |
| H. Decision #26 detector redo 收口 | 大 | detector 与 Pine canonical 对齐 → 结构识别可复现 | M1 done; user 协助 Pine 候选挑选 | 双轨维护；与 deciding / live / risk 抢差异化预算 | 与 A / B / C / D / E / F / G 都不直接冲突，但**与 SOUL "差异化预算" 警告冲突** |

候选间的依赖偏序（仅是依赖，不是优先级）：

```text
G  -> B   (Confluence v0 消费 G 派生原子)
D  -> E   (Risk Manager v1 是 live broker 的前置安全网)
F  -> E   (recorded-live 让 live 接入前能看到 vendor corner case)
A  -> ES/YM live readiness   (multi-symbol 实盘前的 instrument metadata 基础)
A,B,C,D,F,G,H 之间无强依赖   (可任意排列)
```

---

## 5. Decision Required from User

User 在裁决 M2 scope 时需明确以下几项，每一项 Lead 都不替 User 拍板：

1. **M1 acceptance**：根据 `docs/m1/m1_acceptance_declaration.md` §7 形态 A / B / C 中的哪一种宣布 M1 done（或 not yet）。本 charter draft 假设 User 选择 A 或 B；如果是 C，本 charter 应作废重写。
2. **M2 scope 主推方向**：从 §3 Candidate A–H 中选择 1-2 个作为 M2 第一波 scope；若选 ≥3 个并行，需要明确人手 / 时间 / Risk Manager 是否先行。Lead 不预设主推方向。
3. **Live broker / live LLM / live feed 边界**：Candidate-E / Candidate-C 的某些 sub-step 涉及 live 资源，必须由 User 显式批准 token / secret / live 方向才能进入 M2 work order；M1 期间所有 live no-go 默认延续到 M2，**除非 User 在本决议中明确开口子**。
4. **CCR-0004 决议**：`docs/m1/contract_change_requests.md` §7 当前为 `Proposed`。若 M2 选 Candidate-A，必须由 User + Architecture Lead 联合裁决该 CCR；若 M2 不选 A，CCR-0004 可继续保持 Proposed，但需明确暂不进入 M2 implementation。
5. **M1 Open Loop 处理**（见 declaration §6）：runbook 重述顺序、work_orders.md closure index、DOL provider hardening、Bloomberg console UI projector、`pda_engine` legacy 命名收口 等是否要在宣布 M1 done 之前先收口；若延 M2，应明确归到 §3 哪个候选下。
6. **M2 governance setup**：M2 第一批 work order issue（INN-121+）由谁创建？Lead 默认建议 Main Session Claude，根据 User 选定的 candidate 与依赖偏序按批次活化；Lead 自己不创建 INN-121+，本 charter 也不创建。
7. **Activity attribution & 协作模型**：M2 阶段是否仍沿用当前 5-agent 协作模型（`ict-architecture-lead` / `ict-market-structure` / `ict-trading-flow` / `ict-qa-replay` / `ict-planning`）；若 M2 涉及 live broker / live LLM，是否需要新增专职 agent。这属于治理决议，由 User 与 Main Session Claude 协商。

User 在做决议时可使用以下 checklist 形态（仅供参考，不预设答案）：

- [ ] M1 done? A / B / C
- [ ] M2 scope: ___________________________________
- [ ] Live broker / live LLM / live feed 边界: ___________________________________
- [ ] CCR-0004 决议: Accept / Defer / Reject + reason
- [ ] M1 Open Loop 处理: 哪些先收口、哪些延 M2
- [ ] M2 governance: INN-121+ 创建方; agent roster 调整 yes/no
- [ ] 是否同意 Main Session Claude 起草 M1 Closure session break + work_orders.md closure index
- [ ] 是否同意本 charter 进入 `docs/m2/` 作为 M2 治理事实来源（即使 M2 scope 还未拍板）

Activity Attribution:

- Activity Actor: `ict-architecture-lead`
- Approved By: User (pending)
- Dispatched by: Main Session Claude
