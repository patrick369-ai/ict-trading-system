# ADR-008: ProjectX Gateway 作为 Stage C/D Broker 候选(prop firm 路径)

**状态**: **Proposed (Draft)** — pending Patrick decision (路径选择 + CCR-draft-PX-1 选项)
**日期**: 2026-05-06
**决策人**: Patrick
**Drafted by**: ict-broker-research (Multica agent),作为 INN-139 调研产物
**Activity Actor**: ict-broker-research
**Approved By**: (pending)
**Related**:
  - INN-139 调研 issue
  - `docs/m2/external_platforms/projectx_gateway_research.md` (本 ADR 的事实依据,1399 行 findings doc)
  - `instructions/ADR-001-revised.md` v2 (现 broker 路线图,本 ADR 可能 supersede / 平行)
  - `docs/ADR/006-execution-report-paper-sim-boundary.md` (CCR-0002 execution boundary)
  - `docs/ADR/007-broker-execution-projection-boundary.md` (CCR-0003 broker projection 边界)
  - `docs/m1/contracts.md` §6.4 OrderIntent / §6.5 ExecutionReport / §6.5.1 broker projection / §6.5.2 post-fill monitor / §7.1 PositionState

---

## Context(背景)

### 为什么提这个 ADR

- ADR-001 v2 当前 Stage C 假设 **Phase 13: TradovateBrokerAdapter**(self-funded retail futures 路径)。
- **2026-05-06 INN-139** 完成 ProjectX Gateway(TopstepX 实例)文档调研,产出 1399 行 findings doc(GO-WITH-CAVEAT 结论)。
- ProjectX 是 prop firm 评估 / funded-account 平台 API gateway,**不是 retail broker** — 业务模式与 Tradovate 不同(prop firm 资金 + split + 评估规则 vs self-funded full P&L)。
- Patrick 需要决策: ICT 项目 Stage C/D 走 prop firm 路径(ProjectX/TopstepX)还是 self-funded 路径(Tradovate),还是两者并存。

### 约束条件

- contracts.md §6.5.1 broker projection boundary 已 frozen — broker-native shape 不进 core contract,只通过 `ExecutionReport(source="broker")` projection 暴露。**任何 broker 切换都不应改 contract,只在 adapter 层吃**。
- contracts.md §6.5.2 PostFillBarStepMonitor 是 M2 spec patch(closed-bar driven exit),与 broker 无关 — broker 只是 fill executor。
- ADR-001 v2 Phase 12 上云硬约束: VPS 运行,要求 broker adapter 不依赖 GUI 自动化(Tradovate 与 ProjectX 都满足,TV UI 不满足 — 已有结论)。
- contracts.md §6.4 `OrderIntent.time_in_force: str` 字段在 ProjectX 路径下没有原生映射(DOC-GAP-14)→ 需要 CCR-draft-PX-1。

### 与 IMPLEMENTATION_PLAN 的关系

- `IMPLEMENTATION_PLAN.md` Part 4 Phase 13 当前写的是 "Tradovate"。本 ADR 不直接改 plan;若 Patrick 选路径 (A) 完全替换,则同步起 ADR-001 v3 + plan revision。

---

## Decision(决策草案 — pending Patrick)

**Conditional decision tree(本 draft 把三个分支都列,Patrick 在审阅时选一个,其他两个删除):**

### 分支 (A): **ProjectX 替代 Tradovate** 作为 Stage C/D 主 broker(prop firm 路径)

- 同步起 ADR-001 v3 supersede v2,改 Phase 13 为 ProjectX。
- Tradovate 不再是计划项;Stage B(Internal Paper Broker)仍保留作为离线回放 / 单元测试 fixture。
- 增加新 broker kind: `broker.active = projectx` 在 `config/broker.yaml`。
- Patrick 业务上承诺走 prop firm funded-account 模式(评估通过后用 TopstepX 资金,接受 split 与评估规则)。

### 分支 (B): **保留 Tradovate**,本 ADR archived(NO-GO at this layer)

- ADR-001 v2 不变。
- 本 ADR 改 Status: Rejected,归档到 `docs/ADR/archive/008-projectx-broker-stage-c-rejected.md`。
- Findings doc 仍保留作为参考(标记为 informational)。
- **下一步**: 派 Tradovate 同等深度调研 issue。

### 分支 (C): **并存** — ProjectX 与 Tradovate 双 candidate(推荐)

- ADR-001 v2 不变;**本 ADR 作为补充**,描述 ProjectX 作为 prop firm 路径 Stage C 候选。
- `config/broker.yaml` 同时支持 `broker.active in {tv_paper, internal, tradovate, projectx}` 四个值。
- Stage C 最先实现哪个由 Patrick 在 INN-EXEC dispatch 时决定;两条路径 adapter 都按 `BrokerAdapter` Protocol 落地,业务代码零改动。
- CCR-draft-PX-1 仍要走(因为 ProjectX 路径会启用)。

**本 draft 的 default recommendation 是 (C) 并存**,因为:

- Stage C 实际启用还有几步(M2 INN-121 monitor 闭环 / paper-sim acceptance)。
- 这段时间正好可以让 Patrick 完成 TopstepX onboarding(KYC / evaluation / API subscription 实测价格),信息齐了再决定哪条路径先 turn-on。
- 如果 Patrick 后续放弃 prop firm 路径,本 ADR archive 即可,无 sunk cost(adapter 代码尚未起,只 ADR + CCR draft)。

---

## Rationale(理由)

### 为什么本 draft 推荐 (C) 并存

1. **决策延后成本低**: 本 ADR 落地不强制立刻写 ProjectX adapter 代码;只锁定"如果走 ProjectX,我们用 ProjectX 这种方式接"的 spec。Patrick 可以等 TopstepX 业务条款确认后再 turn-on。
2. **architectural 不变**: contracts.md §6.5.1 broker projection 边界本就支持多 vendor adapter 并存;ADR-001 v2 Stage A/B/C 设计也是 multiple-adapter-by-config-switch。新增 ProjectX 不破坏现有设计。
3. **风险分散**: Tradovate 与 ProjectX 都依赖外部 vendor;两条都 specced 出来,vendor outage 时可切换(虽然账户底层不可互通)。
4. **business model 不锁死**: Patrick 在 prop firm vs self-funded 之间可能演化(例如先做 prop firm 评估练手 + 自筹账户做长线);两条路 adapter 都在,演化时 zero adapter rewrite。

### Trade-off

- **多一个 adapter** = 多一份 维护成本(测试 / 升级 / 文档)。
- **CCR-draft-PX-1 即使分支 (C) 也要走**(`OrderIntent.time_in_force` 语义),不能把它推到"等真正启用 ProjectX 再走"。
- **Stage D readiness checklist 多一份**: ProjectX dead-man watchdog / prop firm 风控 mirror / sandbox 隔离校验 三项是 ProjectX 独有,Stage D 启用前必须做。
- 若 Patrick 业务上明确不走 prop firm,(B) 比 (C) 干净。

---

## Alternatives Considered(备选方案)

### 方案 A: ProjectX **完全替代** Tradovate

- 优点:
  - 单一外部 broker 路径,维护成本低。
  - 如果 Patrick 业务上确定走 prop firm,(A) 是最简洁的方向。
  - prop firm 评估 + funded 入金额低,资金风险显著小于 self-funded retail。
- 缺点:
  - 与 ADR-001 v2 当前路线偏离(v2 假设 self-funded retail)。
  - 如果 Patrick 后续放弃 prop firm 想切回 retail,要重写 broker 路径。
  - prop firm 评估规则强加于 trading(max trailing drawdown / consistency rule)— ICT 风控要 mirror,impl 复杂度上升。
- 为什么没选作 default(但仍为 Patrick 可选): 业务模式锁死太早,选项被剪。

### 方案 B: **保留 Tradovate**,ADR-008 拒绝

- 优点:
  - ADR-001 v2 不动,IMPLEMENTATION_PLAN 不动。
  - 维持 self-funded retail 路径,P&L 全自留。
  - Tradovate 文档生态成熟(changelog / status page / community)。
- 缺点:
  - 失去 prop firm 路径选项,Patrick 想做 funded-account 评估时要重新调研。
  - findings doc 沉没成本(38 KB 调研产物变 informational,不直接 actionable)。
- 为什么没选: 等于关掉一条业务路径,现阶段没必要。

### 方案 C: **并存**(本 draft 推荐 default)

- 优点:
  - architectural 弹性最高;两条路径都 spec 好,选哪个由 config 切。
  - 决策延后成本低;Patrick 可以并行做 TopstepX onboarding 与 Tradovate 开户。
  - 信息收集期间不丢选项。
- 缺点:
  - 双 adapter 维护成本(主要落在 INN-EXEC 阶段)。
  - CCR-draft-PX-1 即使现在不写 ProjectX adapter 也要走 contract change(因为 spec 锁定行为)。
- 为什么 default: 选项最大化,sunk cost 最小化。

---

## Consequences(影响)

### 积极

- broker 选型上**不被业务模式提前锁死**(分支 C)。
- contracts.md §6.5.1 broker projection 边界证明设计弹性 — 同一份 ExecutionReport schema 可以承载 TV paper / internal sim / Tradovate / ProjectX 四种 source。
- 若 Patrick 启用 prop firm 路径,资金风险显著降低(评估账户 ~$100-300 入金 vs Tradovate retail $5k-25k 入金常态)。
- ProjectX `Contract.tickValue` / `tickSize` 直接给 → 我们 `point_value` 自动推导,补完 contracts.md §6.3.1 "caller 必须显式传值"的工程痛点。

### 消极 / 风险

- 维度增加: Stage C/D 测试矩阵从 (TV paper × Internal × Tradovate) 扩到 + ProjectX,QA 工作量提升。
- ProjectX 文档 8 条 caveat 全部要在 adapter 实现时 mitigate(详见 findings doc §11):
  - **CAVEAT-1**: 无独立 sandbox URL → 启动校验硬门槛
  - **CAVEAT-2**: TIF 字段缺失 → CCR-draft-PX-1
  - **CAVEAT-3**: bracket 是 tick offset 且 same-bar 顺序由市场决定 → bracket 仅作 backstop
  - **CAVEAT-4**: 无 server-side dead-man → Stage D 进程外 watchdog
  - **CAVEAT-5**: 必须先成为 TopstepX 客户(评估 + funded)→ Patrick 业务侧投入
  - **CAVEAT-6**: API 极可能是 paid subscription → Patrick 自查实价
  - **CAVEAT-7**: 多档 TP 不能用原生 bracket → M2 monitor 路径已设计
  - **CAVEAT-8**: bar `t` 时间语义未文档化 → adapter 启动自检
- 与 prop firm 业务条款绑定: TopstepX 改规则会直接影响 ICT 项目可用性(supplier 风险)。

### 对现有代码 / 计划的影响

- **不需要立刻改 `docs/IMPLEMENTATION_PLAN.md`** 在分支 (C) 下;Phase 13 表述维持 Tradovate,本 ADR 是补充。**分支 (A) 下需要改 plan + ADR-001 v3**。
- **不需要改 contracts.md §6.5 / §6.5.1 / §6.5.2**:broker projection boundary 与 PostFillBarStepMonitor 已经覆盖 ProjectX 语义。
- **必须走 CCR-draft-PX-1**:`OrderIntent.time_in_force: str` 行为澄清(选项 A 或 B,见 findings doc §10.7)。
- **不需要改 src/ict_trader/adapters/broker/base.py** 9-method Protocol — ProjectX 9 个方法都能实现:
  - `place_order`: PlaceOrderRequest
  - `cancel_order`: CancelOrderRequest
  - `get_positions`: SearchOpenPositionRequest
  - `get_orders`: SearchOpenOrderRequest
  - `flatten_all`: 遍历 positions → closeContract per contract
  - `health_check`: GET /api/Status/ping + SignalR 连通校验
  - `modify_order`: ModifyOrderRequest(注:ProjectX 不能改 type/TIF,只能改 size/price)
  - `partial_close`: partialCloseContract
  - `close_position`: closeContract
- **新增测试需求**:
  - ProjectX adapter unit test(mock httpx + mock SignalR)
  - `OrderSide` truth-table test(0=Bid=buy 反直觉)
  - `OrderType` truth-table test(包括 swagger ground-truth 的 StopLimit=3,Docusaurus 漏掉的)
  - bracket tick-offset 计算 unit test(精度 + rounding)
  - HalfTrade VWAP 自算 + voided=true 处理 test
  - bar `t` open-time normalization adapter self-test(impl 阶段经验确认)
- **对 `tv_paper.py` / `factory.py` 不动**;只新增 `projectx.py` 和 factory 注册一个 `kind="projectx"` 分支。

---

## Implementation Notes(实施说明 — 供 INN-EXEC dispatch 参考)

> ⚠️ 本节是 spec 层面的 implementation guide,**本 ADR draft 不写代码**;由 Main Session Claude 在 ADR approved 后派 trading-flow agent 走 INN-EXEC-PX-A..I 系列 issue 实施。

### IM-1. Adapter spec 锁定项(本 ADR 的 contract;不动 contracts.md)

#### IM-1.1 Bracket 使用策略(CCR-draft-PX-2)

- entry place 时**仍提交** `stopLossBracket` 作为 hard backstop(防 monitor 挂或网络断)。
  - `ticks = round((entry_price - stop_price) / contract.tickSize)` for long;reverse for short。
  - 必须 round to nearest tick;floor/ceil 都会扭曲 RiskDecision sizing 假设。
- **不提交** `takeProfitBracket`(M2 多档 TP 走 PostFillBarStepMonitor)。
- exit phase 一律由 monitor 触发 `closeContract` / `partialCloseContract` 或反向 Stop order(IM-1.5)。
- 同根 bar broker bracket 与 monitor 同时触发: 以 monitor 决议为准,broker 端实际 fill 进 reconciliation diff,在 TradeReview.execution_notes 标注。

#### IM-1.2 Slippage 计算(CCR-draft-PX-3)

- `ExecutionReport.slippage = avg_fill_price - submit_reference_price`
- `submit_reference_price` 取自 SignalR `GatewayQuote` 在 submit 时刻 cache:
  - Limit order: 取 limit price
  - Market order: 取 (best_bid + best_ask) / 2
  - Quote stale (e.g. 断流) 或 unavailable: slippage = None(不编造 0)

#### IM-1.3 Bar `t` 时间语义校准(CCR-draft-PX-4)

- adapter 启动时跑 self-test:对 NQ 1m 已知时点 bar(取最近一根,或 fixture),验证 `t` 是 open-time 还是 close-time。
- 若是 close-time → adapter 在 normalize 时减 `timeframe.seconds()` 投影到 open-time。
- raw_ref evidence 记录 `vendor_ts_kind = "open" | "close"` 作为审计字段(sanitized,不进 contract field)。
- contracts.md §2.7 closedness 不变量本就要求 adapter 兜底,这条不改 contract。

#### IM-1.4 `account_equity` 来源(CCR-draft-PX-5)

- contracts.md §6.3.1 已留口子("live broker 接入后从 broker account snapshot 拉")。
- ProjectX `TradingAccountModel.balance` 是 broker 端值。
- adapter 提供 `get_account_equity() -> Decimal`,从 `searchAccounts` 抽 `balance`。
- RiskEngine spec: 优先用 broker pull,caller 可 explicit override(prop firm "trading equity" ≠ "balance",未来扩)。
- 不改 contract 字段;落 RiskEngine impl 阶段。

#### IM-1.5 Exit 路径选择: closeContract vs reverse Stop order

- M2 INN-121 PostFillBarStepMonitor 触发 SL/TP 时:
  - **First choice**: 反向 Stop order via PlaceOrderRequest(精确控制 stop trigger price,与 monitor 决策一致)
  - **Fallback**: closeContract(market exit;有滑点,但保证 close)
  - adapter 试 First,3 次失败 / 超时 → 自动 fallback 走 closeContract,在 ExecutionReport.raw_ref 标 `exit_method=fallback_market`。
- partial close: `partialCloseContract` 对应 monitor 的 TP1 hit + remaining size > 0 场景。

### IM-2. Auth 与 token 管理

- `loginKey` 路径只读 `userName + apiKey`;启动时一次,token 缓存进程内(不持久化)。
- `validate` 自动续期: 每 ~20h 一次主动续(留 4h margin),不等 401。
- 收到 HTTP 401 / OrderStatus.Suspended → 一次自动 `loginKey` 重登 + retry once(不允许 loop)。
- 进程退出: best-effort `logout`。
- 所有 token / api_key **绝不写 log / panic stack trace**(CSO 审计前置,见 IM-7)。

### IM-3. SignalR 双 hub 连接

- User Hub: `https://rtc.topstepx.com/hubs/user?access_token=<JWT>`
  - SubscribeAccounts / SubscribeOrders(accountId) / SubscribePositions(accountId) / SubscribeTrades(accountId)
  - 事件 → adapter event queue → trading-flow consumer
- Market Hub: `https://rtc.topstepx.com/hubs/market?access_token=<JWT>`
  - SubscribeContractQuotes(contractId) / SubscribeContractTrades / SubscribeContractMarketDepth
  - 事件 → adapter event queue
- `withAutomaticReconnect` + `onreconnected` 重新订阅。
- 断连 watcher: 单次断连 < N 秒(可配)忽略;> N 秒 → trigger Stage D dead-man watchdog(IM-6)。
- adapter 必须订 `GatewayUserOrder` 而非仅靠 REST 轮询(因为 partial fill 没有独立 OrderStatus)。

### IM-4. REST client + 限频

- `httpx.AsyncClient` + bearer token middleware。
- token-bucket: `200 / 60s` 全局 + `50 / 30s` 历史专用桶(retrieveBars)。
- 429 收到: 指数 backoff 1/2/4/8s,3 次失败 → BrokerConnectionError。
- 错误码翻译表(完整,来自 swagger):
  - PlaceOrderErrorCode: AccountNotFound(1) / OrderRejected(2) / InsufficientFunds(3) / AccountViolation(4) / OutsideTradingHours(5) / OrderPending(6) / UnknownError(7) / ContractNotFound(8) / ContractNotActive(9) / AccountRejected(10)
  - 各 endpoint 错误码独立(详见 findings doc §3.2 §5.7 §5.8 §5.9 §5.10 §6 §7)。
  - AccountViolation / AccountRejected → 不重试,emit AppShutdown 级 alert。

### IM-5. customTag idempotency

- `customTag = OrderIntent.id.hex` (UUID4 hex 32 字符,远小于 swagger 无限制)。
- adapter 维护 in-flight set: customTag → in-flight (submit_at, status_after_submit)。
- 重复提交同 customTag 不会被 broker dedup → adapter 自管,**绝不允许同一 customTag 在 in-flight 期间被二次 place**。

### IM-6. Stage D dead-man watchdog(硬门槛)

- 进程外独立进程(非 ICT 主进程)定期检 ICT 主进程 health endpoint。
- 超过阈值(可配,默认 30s)无 heartbeat → 自动调用 `closeContract` 平所有 open positions(经过缓存的 API key,**不依赖主进程**)。
- watchdog **本身不调用 `placeOrder`**,只 close。
- 这是 Stage D **启用前必须** 的一个独立 INN-EXEC item(INN-EXEC-PX-H)。

### IM-7. CSO 审计前置(硬门槛)

- 第一次 live API 调用前(INN-EXEC-PX-G acceptance)必须跑一次 `/cso` 完整审计,确认:
  - API key 不在 .env 之外的地方泄漏
  - token 不写 log / not in panic trace / not in error message that can be propagated to UI
  - simulated / live 账户配置项强制启动校验(default to simulated;切 live 要 explicit env var + boot-time confirmation)
- CSO 审计是 ADR-008 spec 的不可妥协项。

### IM-8. Symbol mapping(连续合约 → ProjectX contractId)

- adapter 维护周期 refresh(每 60s 一次):POST /api/Contract/available {live: true} → cache `(symbolId → contractId, activeContract)`。
- ICT 连续符号(e.g. "NQ1!") → ProjectX 主力 contractId 映射:
  - 解析 ICT 符号到 ProjectX `symbolId` (e.g. "NQ" → "F.US.ENQ", "MNQ" → "F.US.MNQ"),映射表写在 adapter `_SYMBOL_MAP`。
  - 在 cache 中找 `symbolId == "F.US.ENQ" && activeContract == true` 的 contractId。
- Rollover detection: cache refresh 时检测 `activeContract` 切换 → emit ICT-internal `RolloverBoundary` event(给 ADR-003 路径用)。

### IM-9. SignalR vs REST: source of truth

- 实时事件 source of truth: **SignalR `GatewayUserOrder` / `GatewayUserPosition` / `GatewayUserTrade`**(更早,精度高)。
- REST `searchOpen` / `Trade.search` 用于:
  - 启动时初始化(reconcile lost messages during downtime)
  - 周期对账(每 N 秒 vs SignalR 状态)
  - voided=true 复盘(SignalR 推送时 voided 不可回收,要 search 重读)

### IM-10. ExecutionReport projection 顺序

- `intent_phase="entry"`:
  1. PlaceOrderRequest 提交 → response.success=true → adapter mint `ExecutionReport(status="accepted", ...)` → emit
  2. SignalR `GatewayUserOrder.status==Open` 且 fillVolume==0 → 仍 `accepted`(更新 raw_ref evidence)
  3. fillVolume > 0 && < size → emit `ExecutionReport(status="partially_filled", filled_quantity, avg_fill_price, ...)`
  4. status==Filled → emit `ExecutionReport(status="filled", filled_quantity == OrderIntent.quantity, ...)` 终态
  5. status==Cancelled / Rejected / Expired → emit 对应终态
- `intent_phase="exit"`:
  - 由 PostFillBarStepMonitor 决策触发(see contracts.md §6.5.2),adapter 接到 monitor 的 exit intent → 走 IM-1.5 路径 → emit ExecutionReport with `intent_phase="exit", exit_reason, triggered_by`。

---

## 依赖项(Patrick 决议前置)

1. **路径选择**: 分支 (A) / (B) / (C),见 Decision 段。
2. **CCR-draft-PX-1**: `OrderIntent.time_in_force` 选项 A(adapter drop)或选项 B(改 contract enum)。
3. **TopstepX 业务尽职**(只在分支 A / C 下需要;Patrick 自查,不在调研范围):
   - API access 是否绑 funded account?evaluation 阶段是否有 API?subscription 月费?
   - commission rate / fee schedule 实际数字。
   - prop firm 评估规则(max position size / max daily loss / consistency rule)→ ICT RiskEngine 要 mirror。

---

## 决议后的 dispatch 路径

ADR-008 改 Status: Accepted 后,Main Session Claude 派(本调研不开 issue):

| INN-EXEC | 内容 | 前置 |
| --- | --- | --- |
| INN-EXEC-PX-A | adapter scaffolding + factory 注册 | ADR Accepted |
| INN-EXEC-PX-B | REST client + token mgmt + 限频 + 错误码翻译 | -A done |
| INN-EXEC-PX-C | SignalR 双 hub client | -A done |
| INN-EXEC-PX-D | Order entry projection + bracket + customTag | -B,-C done |
| INN-EXEC-PX-E | Position/Trade reconciliation + HalfTrade VWAP | -B,-C done |
| INN-EXEC-PX-F | Closed-bar source adapter + bar `t` 自检 | -B done |
| INN-EXEC-PX-G | simulated account acceptance(**第一次 live API**)+ CSO 审计 | -D,-E,-F done + Patrick 提供凭证 |
| INN-EXEC-PX-H | Stage D dead-man watchdog | -G done(Stage D 入口前) |
| INN-EXEC-PX-I | Stage D readiness 综合验收(latency / commission 实测 / prop firm 风控 mirror / 二次 CSO) | -H done |

---

## References(引用)

- INN-139 Multica issue: 调研 dispatch
- `docs/m2/external_platforms/projectx_gateway_research.md` — 1399 行 findings doc(本 ADR 的事实依据)
- `docs/session_breaks/2026-05-06-r1-projectx-gateway-research-handoff.md` — handoff doc
- ProjectX Gateway docs: https://gateway.docs.projectx.com/docs/intro/
- ProjectX OpenAPI swagger: https://api.topstepx.com/swagger/v1/swagger.json
- `instructions/ADR-001-revised.md` v2 — 现 broker 路线图
- `docs/ADR/006-execution-report-paper-sim-boundary.md` — CCR-0002
- `docs/ADR/007-broker-execution-projection-boundary.md` — CCR-0003
- `docs/m1/contracts.md` §6.4 / §6.5 / §6.5.1 / §6.5.2 / §7.1 / §7.2

---

## Changelog

- 2026-05-06 v0.1 — Initial draft by ict-broker-research(INN-139),pending Patrick decision on (A) / (B) / (C) + CCR-draft-PX-1 选项。Status: Proposed (Draft)。
