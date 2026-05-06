# 2026-05-06 R1 — ProjectX Gateway Research Handoff

**Issue**: INN-139 — `[M2][RESEARCH][R1] ProjectX Gateway 文档调研`
**Activity Actor**: ict-broker-research (Multica agent ID `f256ac6b-071f-4e9e-ada9-5a3ab61fd2ba`)
**Approved By**: User (创建调研 issue 2026-05-06 17:35 CST)
**Dispatched by**: Main Session Claude
**Project**: M2 / external integration research

---

## Self-question 4 答(必读)

1. **真访问了 ProjectX 文档站点么?**
   ✅ 是。访问了 `gateway.docs.projectx.com` 全部 19 个公开 page + `api.topstepx.com/swagger/v1/swagger.json`(下载到 `/tmp/projectx_swagger.json`,46 KB,作为 ground truth)。每段引用都有 URL anchor;Docusaurus 与 swagger 不一致处显式标注(§4.2 contractId typing,§5.2 OrderType 漏 StopLimit)。完整 URL 清单见 findings doc Appendix D(34 个 URL)。

2. **mandatory 14 大段每段都覆盖了么?**
   ✅ §1 元数据 / §2 平台概览 / §3 Auth / §4 Market data / §5 Order entry / §6 撮合行为 / §7 风控限频 / §8 合约 spec / §9 对账 / §10 ICT 契约对照(字段级)/ §11 风险点(24 个 DOC-GAP) / §12 可行性结论 / §13 vs Tradovate 对照矩阵(16 个维度) / §14 后续工作建议。无段缺失。

3. **有没有把"难做的部分"悄悄略过?**
   ❌ 没有。WebSocket / SignalR 协议(§4 §realtime/),错误码矩阵(各 endpoint 独立枚举),rollover policy(§8.4),bracket same-bar 顺序不一致(§5.5 §6.6),server-side dead-man 缺失(§7.4),sandbox URL 缺失(§2.6),bar `t` 时间语义(DOC-GAP-7),TIF 字段缺失(DOC-GAP-14)— 全部在 §11 / §10 列出并给出 mitigation 路径。

4. **GO / GO-WITH-CAVEAT / NO-GO 结论有 evidence 支撑么?**
   ✅ **GO-WITH-CAVEAT**(findings doc §12.1)。7 个肯定理由 + 8 条 caveat,每条 cite 回 §X.X / DOC-GAP-N。无凭印象判断。**Patrick 拍板点**: §10.7 / §13 / §14。

---

## 时间锚

| 项 | 值 |
| --- | --- |
| 调研开始(本机 UTC) | 2026-05-06T09:35:31Z |
| 调研开始(Asia/Shanghai) | 2026-05-06 17:35:31 CST |
| 调研结束(本机 UTC) | 2026-05-06T09:48Z 附近 |

---

## 产物清单

1. `docs/m2/external_platforms/projectx_gateway_research.md` — Findings doc(1399 行,≥1000 行验收 ✅)。**主交付物**。
2. `docs/ADR/008-projectx-broker-stage-c.md` — ADR-008 draft(Status: Proposed,pending Patrick decision)。**条件性产出**(因结论是 GO-WITH-CAVEAT 而起)。**注**:issue 描述里写的是 `docs/m1/adr/` 或 `docs/m2/adr/`,实际仓库 ADR 约定是顶层 `docs/ADR/NNN-...`(参考 `docs/ADR/000-adr-template.md` + 已有 ADR-001..007),所以新 ADR 落 `docs/ADR/008-...` 与现有 numbering 接续。
3. 本 handoff doc — 你正在读。

---

## 一句话结论

**ProjectX Gateway 文档完整可对接,8 条 caveat 全部有 mitigation 路径**。1 项需要走 CCR 改 contract(`OrderIntent.time_in_force` 语义),其余在 ADR-008 内 spec。**核心选型问题超出本调研范围:Patrick 选 prop firm 路径(用 TopstepX 资金) → ProjectX 是合理 Stage C 候选;选 self-funded retail 路径(原 ADR-001 v2 假设) → Tradovate 仍合适**。

---

## 关键发现 (TL;DR for Main Session Claude)

1. **ProjectX = 多租户 prop firm API gateway,不是直接 broker**。当前 `gateway.docs.projectx.com` 描述的是 TopstepX 实例(host `api.topstepx.com`)。Patrick 必须先在 TopstepX 拿 evaluation / funded account 才能用 API。
2. **没有独立 sandbox URL**,只有 `simulated: bool` 账户字段在 prod URL 上做隔离 → adapter 启动校验是硬门槛。
3. **没有 server-side dead-man switch** → Stage D 必须有进程外 watchdog。
4. **bracket 是 tick offset 而非绝对价**,且 same-bar SL+TP 顺序由市场决定 → 与 contracts.md §6.5.2.4 conservative pessimistic 不符。**ICT 策略:bracket 仅作 hard backstop,主路径走 PostFillBarStepMonitor**(已在 ADR-008 draft 内 spec)。
5. **PlaceOrder 没有 TIF 字段** → contracts.md §6.4 的 `OrderIntent.time_in_force` 走 CCR-draft-PX-1(选项 A vs B,Patrick 决)。
6. **API access 极可能是付费 subscription**(LoginErrorCode.ApiSubscriptionNotFound = 9)→ Patrick 先在 TopstepX 客户端确认实际价格 + 是否绑 funded account。
7. **支持的合约族**: NQ/MNQ/ES/MES/RTY/M2K/EMD/NKD + FX + crypto micros + 农产品 + 3M SOFR;**无 CL/GC/NG**(Stage D 想扩金属组会被挡)。
8. **OpenAPI swagger.json 是完整 ground truth**(46 KB),Docusaurus 文档站有少量不一致(retrieve-bars contractId 标 integer 实为 string;place-order OrderType 漏 StopLimit=3),adapter 实现以 swagger 为准。

---

## 决策树(供 Patrick 浏览)

```
Patrick 选哪条业务路径?
  │
  ├── (A) prop firm funded account(用 TopstepX 资金,split 收益)
  │       │
  │       └── 起 ADR-008 (本 draft);若同步 sunset Tradovate 计划 → 起 ADR-001 v3 supersede v2。
  │             所有 caveat 落 ADR / CCR-draft-PX-1。
  │             派 INN-EXEC-PX-A..I (Main Session 派 trading-flow agent,不由本调研开)。
  │
  ├── (B) self-funded retail futures(原 ADR-001 v2 Phase 13 路径)
  │       │
  │       └── 不需要立即起 ADR-008;本调研归档为参考。
  │             派一份 Tradovate 同等深度调研 issue(本 issue 不替代)。
  │
  └── (C) 并存 — Stage C/D 两条路并行
          │
          └── ADR-008 描述 ProjectX 作为 prop firm 路径候选,Tradovate 作为 self-funded 路径候选。
                broker.yaml 同时支持 active=projectx | tradovate | tv_paper | internal。
                CCR-draft-PX-1 仍要走(因为 ProjectX 路径会启用)。
```

**本调研 default recommendation**: **(C) 并存** — 因为 ICT 项目 M1/M2 现还在 Phase 1-2 PILOT,Stage C 落地前还有若干 milestone(M2 INN-121 monitor / paper-sim 闭环)要打通;**这段时间可以先 ADR-008 落地 ProjectX 作为 prop firm 路径候选,等 Patrick 完成 TopstepX onboarding 再切实 Stage C 启用**。如果 Patrick 后续放弃 prop firm 路径,ADR-008 archive 即可,无 sunk cost。

---

## CCR draft 列表(摘自 findings doc §10.7)

| ID | 是否真改 contracts.md | 决策 owner |
| --- | --- | --- |
| **CCR-draft-PX-1** | ✅ **改**(`OrderIntent.time_in_force` 选项 A 或 B) | Patrick + Main Session Claude(走 contract change request 流程) |
| CCR-draft-PX-2 | ❌ 落 ADR-008 spec(bracket 使用策略) | (ADR 内决) |
| CCR-draft-PX-3 | ❌ 落 ADR-008 spec(slippage 计算) | (ADR 内决) |
| CCR-draft-PX-4 | ❌ 落 ADR-008 spec(bar `t` 语义自检) | (ADR 内决) |
| CCR-draft-PX-5 | ❌ 落 ADR-008 spec(account_equity 来源)— 已在 §6.3.1 留口子 | (ADR 内决) |

**结论:严格阅读后,只有 1 项需要走 CCR**。其余 4 项是 adapter spec 决定,落 ADR-008 而不动 contract。

---

## INN-EXEC dispatch 建议(供 Main Session 派 trading-flow,**不由本调研开**)

按 ADR-008 approved 后顺序:

1. INN-EXEC-PX-A: `BrokerAdapter` Protocol scaffolding(`projectx.py` stub + `factory.py` 注册)
2. INN-EXEC-PX-B: REST client(token mgmt + 限频 token-bucket + 错误码翻译)
3. INN-EXEC-PX-C: SignalR client(双 hub + 自动重连)
4. INN-EXEC-PX-D: Order entry projection(side/type/size 映射 + bracket tick 计算 + customTag idempotency)
5. INN-EXEC-PX-E: Position/Trade reconciliation(HalfTrade VWAP + voided 处理)
6. INN-EXEC-PX-F: Closed-bar source adapter(`retrieveBars(includePartialBar=false)` + `t` 自检)
7. INN-EXEC-PX-G: Acceptance against simulated TopstepX account(**第一次 live API 调用前先跑 CSO 审计**)
8. INN-EXEC-PX-H: Dead-man watchdog(Stage D 入口前硬门槛)
9. INN-EXEC-PX-I: Stage D readiness 综合验收

**本 handoff 不开任何 INN-EXEC**。Main Session Claude 在 Patrick approve ADR-008 + CCR-draft-PX-1 后再派。

---

## 下一步(Main Session Claude 视角)

1. **优先**: 把 findings doc + ADR draft + 本 handoff 一起以 PR 提交 main(branch `agent/ict-broker-research/a9470801`)。我已经在仓库里准备好,等 Main Session 启动 PR 流程。**调研 agent 不直接 push main / 不直接 merge**(由 main session / Patrick 走 PR review)。
2. 把决策树展示给 Patrick(或交给他直接读 §13 / §14)。
3. 等 Patrick 拍板:
   - 路径 (A) / (B) / (C) 之一;
   - CCR-draft-PX-1 选项 A 还是 B;
   - 是否同时 sunset Tradovate(ADR-001 v3 修订)。
4. Patrick 拍板后 → ADR-008 改 Status: Accepted 或 Rejected(归档)→ 派 INN-EXEC-PX-A..I。

---

## 风险 / 限制(本调研自我评估)

- 本调研**没有发任何 live API 请求**,所以 (a) bar `t` open vs close-time 没经验确认(DOC-GAP-7 / CCR-draft-PX-4),(b) GatewayQuote.symbol 是 contractId 还是 symbolId 没经验确认(DOC-GAP-9),(c) 历史深度上限没测(DOC-GAP-8),(d) SignalR 连接限不知(DOC-GAP-23)。**这些都被显式标记**,impl 阶段必须经验性自检。
- 本调研只 deep-dive 了 ProjectX,**Tradovate 一栏是公开知识 ⚠️ 标注**,不是同等深度。Patrick 如要严格对照,需另派 Tradovate 调研。
- 本调研**没查 TopstepX 业务条款**(commission rate / split / 评估规则 / API subscription 价格 — Patrick 自查在 TopstepX 客户端 / 客服)。

---

## Attribution

- Activity Actor: `ict-broker-research` (Multica agent)
- Approved By: User (Patrick)
- Dispatched by: Main Session Claude
- 工作量: 约 35-40 分钟(包括 prerequisite 阅读 + 34 URL WebFetch + swagger.json 解析 + 1399 行 findings doc + ADR draft + 本 handoff)

---

## Changelog

- 2026-05-06 v0.1 — Initial handoff for INN-139 research outputs。Pending PR + Patrick decision。
