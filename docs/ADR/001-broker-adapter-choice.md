# ADR-001: Broker Adapter 选择 — 自建 Paper Broker 先行,Tradovate Phase 13 接入

**状态**:Accepted
**日期**:2026-04-23
**决策人**:Patrick

---

## Context(背景)

`IMPLEMENTATION_PLAN.md` Part 4.1 阶段 1 原方案是 "TradingView Paper Trader Adapter" 作为 Phase 1 的 broker 入口,Phase 13 切到 Tradovate。

实际考察后发现:

- **TradingView 没有公开的 Paper Trading REST/WebSocket API**。主流路径是 TV 图表 Webhook → 中继服务 → broker,绕行且实时性与对单逻辑都受限。
- Tradovate 也要等 Phase 13 才接入(需申请账户 + 合规流程)。
- Phase 1-11 需要一个**可快速迭代、完全可控、确定性高**的撮合终端,用来验证数据管道 / PDA / Structure / Entry / 风控 / 订单管理全链路。

同时,Phase 2 PILOT 起到 Phase 11 Paper Trading 的**所有测试、回放、sanity check** 都更希望撮合环境是"我们自己能注入任意历史数据 + 断言任意状态"的。

与本项目相关章节:

- `IMPLEMENTATION_PLAN.md` Part 2.3.2(Broker Abstraction)
- Part 4.1 阶段 1、阶段 11、阶段 13
- ADR-006(原计划 TV Paper 先,Tradovate 后)

## Decision(决策)

**Phase 1-11 自建 "Paper Broker"** 作为 `BrokerAdapter` 的内置实现:

- 撮合逻辑自持(fill 规则 / slippage 模型 / latency 模拟 / 部分成交 / 拒单 / 断连 可注入)
- 所有市场数据喂入既支持实时回放也支持历史数据
- 对外 `BrokerAdapter` 接口**与未来 Tradovate adapter 完全一致**,Phase 13 只替换实现类、config `broker.active` 切 `tradovate` 即可无缝切换

Phase 13 正式接入 Tradovate Demo,Phase 15 Live 上线。

`config/broker.yaml` 的 `active` 可选值变更:

```
active: paper_broker | tradovate   # 原 tradingview_paper 移除
```

## Rationale(理由)

- **迭代速度**:自建 Paper Broker 不依赖外部 API 稳定性,Phase 2-11 所有 sanity check / 回放 / 压力测试完全可控。
- **测试性**:可注入任意异常场景(断连、partial fill、reject、高滑点),Phase 10 Dead Man's Switch + `IMPLEMENTATION_PLAN.md` Part 8.5 混沌测试的硬性前置。
- **迁移零成本**:只要 `BrokerAdapter` interface 稳定,Phase 13 切 Tradovate 就是换一个实现类。这正是 Part 2.3 抽象层设计的初衷。
- **移除无谓中间层**:TradingView Paper 本质是一个"间接的 broker mock",还不如我们自己 mock 得透彻。
- **学习曲线平**:Tradovate 的 API 文档在 Phase 13 之前不需要学,节省前期精力。

## Alternatives Considered(备选方案)

### 方案 A:原计划 TradingView Paper Trader Adapter (Phase 1-11) → Tradovate (Phase 13)
- 优点:看起来接近真实 broker 行为;原 plan 已有章节
- 缺点:无公开 API,需搭建 Webhook 中继、忍受高延迟 + 模糊的撮合模型;调试成本高
- 为什么没选:API 不公开是硬阻塞,绕行方案的工程代价大于收益

### 方案 B:直接 Phase 1 就接 Tradovate Demo
- 优点:从头就是真实 broker 行为
- 缺点:申请账户 / 合规流程要卡住 Phase 1 开工;学习曲线陡峭;无法回放历史数据;任意场景注入难度大
- 为什么没选:Phase 1-11 的实验性极强,外部依赖会反复绊脚

### 方案 C:用开源 backtester(backtrader / zipline / vectorbt 等)当 Phase 1-11 的 broker mock
- 优点:现成轮子,社区成熟
- 缺点:**ICT 方法论对事件驱动 + 状态机**的要求和这些 backtester 的 bar-by-bar 循环模型不合拍;embed 它们会引入无关抽象
- 为什么没选:`IMPLEMENTATION_PLAN.md` ADR-004 明确"不做回测框架,Paper Trading 替代"

## Consequences(影响)

### 积极
- Phase 1 可以**立即启动**,无外部依赖阻塞
- `BrokerAdapter` interface 从第一天就是"可替换"设计,Phase 13 切 Tradovate 工作量低
- 混沌测试 / 异常场景从 Phase 1 就能编入单元测试 + 集成测试

### 消极 / 风险
- 自建 Paper Broker 的"撮合真实性"是个**持续校准项**:slippage 模型、latency 分布、partial fill 概率等默认值必须向真实 broker 对齐,否则 Phase 14 Demo 时会水土不服
- 缓解:Phase 13 接 Tradovate Demo 时做一次**跨 broker 行为对比**(同一 entry setup 在两边跑,校验差异 < 阈值),记入 Phase 13 DoD

### 对现有代码 / 计划的影响
- 需要小幅修订 `IMPLEMENTATION_PLAN.md` Part 4.1 阶段 1 / Part 2.3.2 / ADR-006 的文本(把 `tradingview_paper` 统一替换为 `paper_broker`)
  - **本 ADR 不自动修订 baseline**;等 Patrick 审核本 ADR 后,我们在后续一次性 bump baseline 到 v1.1 并记 CHANGELOG
- `config/broker.yaml` 的 `active` 默认值需从 `tradingview_paper` 改为 `paper_broker`;Phase 1 实施时同步
- Phase 13 原任务不变(实现 Tradovate adapter),但多了一项 "cross-broker behavior diff 验证"

## Implementation Notes(实施说明)

- `src/ict_trader/adapters/broker/base.py` 定义 Protocol / ABC(Part 2.3.2 已给出草图)
- `src/ict_trader/adapters/broker/paper_broker.py` 实现:
  - 撮合规则:市价立刻按 mid/ask/bid fill,限价在 price cross 后 fill
  - 可注入的 slippage(tick 数)、latency(毫秒)、reject 概率、partial fill 概率
  - 持仓与风控状态写 Redis,订单 history 写 SQLite
  - 能重放任意 parquet 历史数据
- `src/ict_trader/adapters/broker/tradovate.py` Phase 13 实现,同 interface
- 单元测试:paper_broker 的每个异常注入路径都有 case

## Revisit Trigger(重新评估条件)

- **Phase 13 跨 broker 对比** 发现 paper broker 行为与 Tradovate Demo 差异 > 5%(按 PnL / fill rate / slippage 分布衡量)→ 回头调整 paper broker 的默认参数
- Phase 15 Live 后,如发现 paper → demo → live 三层梯度有"未被模拟到"的行为(例如交易所 circuit breaker、限价单排队策略),考虑 paper broker v2
- 未来如果 TradingView 推出公开 Paper API 或 Tradovate 推出更简易的 demo 环境,重新评估是否值得直接接外部

## References(引用)

- `docs/IMPLEMENTATION_PLAN.md` Part 2.3.2 Broker Abstraction
- `docs/IMPLEMENTATION_PLAN.md` Part 4.1 阶段 1 / 阶段 11 / 阶段 13
- `docs/IMPLEMENTATION_PLAN.md` ADR-006(原计划 TV Paper 先)
- `docs/phase0_delivery_report.md` Section 6 Phase 1 前置决策
