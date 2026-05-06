# ADR-001: Broker Adapter 选择(修订 v2)

**Status**: Accepted (Revised, supersedes v1)
**Date**: 2026-04-23
**Supersedes**: ADR-001 v1 (Internal Paper Broker from Phase 1)
**Related**: ADR-004 (TradingView MCP 使用边界), IMPLEMENTATION_PLAN.md Part 2.3.2, Part 4 Phase 1/3/13

---

## Context

本项目需要一个 Broker Adapter 抽象层,用于:
- Phase 1 ~ Phase 11:paper trading 验证阶段
- Phase 13+:接入真实 broker(Tradovate)

Broker Adapter 的核心要求(来自 IMPLEMENTATION_PLAN.md Part 2.3.2):
- 统一 interface(place_order / cancel_order / get_positions / flatten_all 等)
- 替换时业务代码零改动
- 支持订单状态机

### v1 决策回顾(已推翻)

ADR-001 v1 决定 "Phase 1 起即自建 Internal Paper Broker(纯代码撮合)"。

### 为什么推翻

Patrick 在 Phase 0 前已独立打通 **TradingView Desktop Paper Trading 的 UI 自动化**:

- `place_order.js` (151 行 JS),提供:
  - `placeTVBracketOrder(direction, limitPrice, qty, tpPrice, slPrice)`
  - `cancelAllTVOrders()`
  - `readTVPositions()`
  - `readTVOrders()`
  - `checkTVTrading()` health check
- 技术路径:`Python → tradingview-mcp (Node, CDP client) → TradingView Desktop (Chrome DevTools on :9222) → 页面 JS`
- 已在 BTC + MNQ 两个品种上验证(2026-04-19)
- 使用 React native setter 绕过 synthetic events,用 `data-name` 定位按钮(TV build 稳定性较好)

这意味着:
- Phase 1 不需要立刻写撮合逻辑就能跑通端到端下单
- 真实市场数据 + 真实 paper broker 反馈,比纯代码模拟更接近实盘
- 零额外成本(复用 Patrick 已有的 TradingView 订阅)

### 同时要诚实面对的 gap

TV UI 自动化的**生产级 gap**(具体评估见 Patrick 2026-04-23 技术讨论):

1. 点击 submit 后只有 `ok: true`,无 TV 分配的订单 ID
2. 订单状态变化要轮询 UI 读取,非事件驱动
3. `readTVPositions` 目前返回原始字符串,解析脆弱
4. 依赖中文 locale、硬编码屏幕坐标
5. TV Desktop 崩溃 / 自动升级 / 弹窗会中断流程
6. 无法在 Phase 12+ VPS 部署(VPS 没法运行 TV Desktop)

---

## Decision

**采用分阶段策略**:

### Stage A — Phase 1 ~ Phase 2 PILOT(当前阶段):TV UI Paper Adapter

- BrokerAdapter 抽象 interface 正式定义(src/ict_trader/adapters/broker/base.py)
- 第一个实现:`TVPaperBrokerAdapter`,通过 MCP 直连方式调用 Patrick 的 `place_order.js`
- 订单 ID 由本地生成(uuid),维护 local_id ↔ TV 持仓的映射
- 不要求完整生产级稳定性,PILOT 验证够用

### Stage B — Phase 3 起:Internal Paper Broker(平行开发)

- 新增实现:`InternalPaperBrokerAdapter`,纯代码撮合
- 撮合参数(滑点、延迟等)参考 Phase 1-2 PILOT 积累的真实数据
- Phase 3 开发,Phase 4 切入生产路径
- TV UI Adapter 保留为可选验证工具

### Stage C — Phase 13+:Tradovate

- 新增实现:`TradovateBrokerAdapter`
- Internal Paper Broker 可继续保留用于离线回放

### 切换机制

通过 `config/broker.yaml` 一行配置切换:

```yaml
broker:
  active: tv_paper  # tv_paper | internal_paper | tradovate
```

业务代码完全不感知具体 adapter。

---

## Consequences

### 积极影响

1. **Phase 1 工作量下降**:不需要在 PILOT 阶段就写完整撮合逻辑
2. **真实反馈**:PILOT 阶段用真实 TV 撮合,数据更可信
3. **零成本**:复用已有 TV 订阅
4. **Patrick 已有代码不浪费**:`place_order.js` 直接纳入项目
5. **架构无缝**:BrokerAdapter interface 从 Phase 1 就是抽象的,Stage B/C 切换零业务改动

### 负面影响 / 要接受的风险

1. **Phase 1-2 PILOT 稳定性不如纯代码**:TV UI 可能因弹窗、DOM 变化失败
   - 缓解:A+C 混合轮询(下单后密集轮询 + 后台对账)
   - 缓解:Phase 3 切 Internal Paper Broker 前不承担 24 小时无人值守责任

2. **Phase 3 切 Internal 时,Phase 1-2 的部分测试需要重跑**
   - 缓解:BrokerAdapter interface 统一,单元测试可复用,只换实现

3. **TV UI 自动化长期维护成本**:TV 更新可能 break DOM 选择器
   - 缓解:Patrick 已持有 `place_order.js` 作为项目 asset,改动受控
   - 缓解:Phase 3 后 TV UI 不再是生产路径

4. **Phase 12 VPS 部署前必须完成切换到 Internal Paper Broker**
   - 硬约束:VPS 不运行 TV Desktop
   - 时间节点:Phase 11 收尾前 Internal Paper Broker 必须就位

### 不在本 ADR 范围

- TradingView MCP 的使用边界 → 见 ADR-004
- TV UI 具体的 JS / DOM 细节 → 见 Phase 1 实现文档
- Internal Paper Broker 的撮合算法设计 → Phase 3 kickoff 前补 ADR

---

## Alternatives Considered

### 备选 1:v1 原案(Phase 1 起即 Internal Paper Broker)

**拒绝理由**:Patrick 已有可工作的 TV UI 代码。跳过 PILOT 阶段直接写撮合逻辑,相当于浪费已有投入 + 延迟 Phase 2 PILOT 的验证节奏。

### 备选 2:TV UI Adapter 用到 Phase 13 切 Tradovate(跳过 Internal)

**拒绝理由**:
- 24 小时无人值守生产场景下 TV UI 稳定性风险过高
- Phase 12 上云后 VPS 无法跑 TV Desktop
- Internal Paper Broker 价值不止于 Paper 阶段 — 可用于离线回放、单元测试、端到端测试 fixture

### 备选 3:半自动模式(TV UI 作为信号执行器,人确认)

**拒绝理由**:
- 违反 IMPLEMENTATION_PLAN 的 "半自动 / 无人值守可切换" 设计目标
- 仅作为兜底模式保留,不作为主架构

---

## Implementation Notes

### Phase 1 Stage B 细节

见 Phase1_Kickoff_Prompt.md Stage B,要点:

1. BrokerAdapter Protocol + Pydantic models 先定
2. MCPClient(Python ↔ MCP stdio JSON-RPC 客户端)
3. TVPaperBrokerAdapter 实现
4. `place_order.js` 拷贝到 `src/ict_trader/adapters/broker/js/place_order.js`(版本控制)
5. CDP host IP 检测机制(WSL 重启后 IP 可能变化)
6. 订单轮询:A + C 策略(下单后密集轮询 + 后台对账 task)

### Shared-Account Safety Policy (added 2026-04-24 post-B4)

**背景**:Phase 1-2 PILOT 期间,TVPaperBrokerAdapter 直接驱动 Patrick 已登录的真实 TV Paper Trading 账户 UI。该账户同时承载 Patrick 手动下单 + 系统下单。B4 smoke 时原版 `cancelAllTVOrders()` 用 `[aria-label="取消"]` 扫全 DOM,误取消了 Patrick 的手动挂单。

**Policy**:**任何 BrokerAdapter 实现,当其驱动的 broker 账户可能被 operator 同时手动操作时,`cancel_order` / `flatten_all` / `close_position` 必须 scope 到"adapter 自己登记的订单"**。不允许"扫整个账户的 pending 订单并全部取消"。

**具体要求**:
- `cancel_order(local_id)`:按 adapter 记录的订单属性(symbol + limit_price + qty,或 native broker order id)精确定位,只动目标订单
- `flatten_all(symbol=None)`:遍历 adapter 自己的 `_orders` 活跃订单,逐个调用精准 cancel;symbol 参数用于二次过滤,不改变"只动 adapter 自己订单"这一硬约束
- `close_position(symbol)`:同上;Phase 1 TV 偷懒方案下通过 flatten_all(symbol) 实现是可以的,前提是 flatten_all 本身已遵守本 policy

**Phase 跨阶段适用范围**:
- Phase 1-2:TV UI(本 ADR)— 必须遵守
- Phase 3:InternalPaperBroker — 账户隔离,约束自然成立
- Phase 13:Tradovate — 如果使用 demo account 且 Patrick 同时手动交易,**必须继承本 policy**,在 Phase 13 kickoff ADR(ADR-006)里明文写出,否则实现者容易按"interface 语义 = 清全账户"直接实现,复发 B4 事故的真钱版本

**TV UI 的额外变体**:共享资源不只是账户,还包括**图表状态**。TVMCPDataSource.subscribe_realtime 开启时会 chart_set_symbol / chart_set_timeframe 到订阅目标;Patrick 启用订阅后手动切图表会被下一轮 poll 改回。未来改进方向:用 `tab_new` 开独立 TV tab 做数据路径,不抢占 Patrick 当前 tab(Stage C-agg / Stage D 评估)。

### 何时回顾此 ADR

| 触发条件 | 动作 |
|---|---|
| Phase 2 PILOT 完成 | 评估 TV UI 稳定性数据,决定 Phase 3 是否按时切 Internal |
| Phase 3 kickoff 前 | 写 ADR-005 记录 Internal Paper Broker 撮合算法决策 |
| Phase 11 收尾前 | 检查 Internal Paper Broker 是否完全取代 TV UI |
| Phase 12 上云前 | 硬门槛:TV UI 必须已退出生产路径 |
| Phase 13 切 Tradovate | 写 ADR-006 记录 Tradovate 接入决策 |
| TV 发生破坏性 UI 更新 | 临时 hotfix,不改本 ADR |

---

## Related

- ADR-004: TradingView MCP 使用边界(数据源、PILOT 验证工具、非生产路径)
- ADR-002: 历史数据源(revised, 本阶段也通过 TV MCP 拉 OHLCV)
- ADR-003: 合约 rollover 策略(不受本 ADR 影响)

---

## Changelog

- 2026-04-23 v2 — 推翻 v1,改为 TV UI Adapter PILOT → Internal Paper Broker(Phase 3)→ Tradovate(Phase 13)
- 2026-04-24 v2.1 — 追加 Implementation Notes 的 "Shared-Account Safety Policy" 节。由 B4 smoke 暴露的 cancelAllTVOrders 误伤 Patrick 手动挂单事故驱动。Phase 13 Tradovate ADR 必须继承。非接口变更,不升大版本。
- 2026-05-07 v2.2 — `BrokerCapabilities` 扩三字段 (`supports_multi_instrument` / `supports_concurrent_orders` / `max_concurrent_positions`) + 第 10 method `get_portfolio_summary() -> PortfolioSummary`(capability-gated)+ 三个 profile (`paper-sim` / `tv-mcp` / `external`) capability matrix。9-method Protocol 签名仍然 frozen,本次只**追加** capability 字段与新方法 + 锁定三 profile spec。详见 `docs/m2/broker_adapter_scope_v1.md`(INN-154,Activity Actor: ict-architecture-lead,Approved By: User 2026-05-06 22:30 CST broker 自研 + multi-instrument 决断)。同步把"链路同源"不变量与 `ClosedBarSource` Protocol 收口规则锁进 broker scope spec(消费方对 historical / recorded-live / future live 三 source 不区分)。非接口破坏性变更,不升大版本。
- 原 v1 归档于 `docs/ADR/archive/001-broker-adapter-choice-v1.md`(建议 agent Phase 1 kickoff 时归档)
