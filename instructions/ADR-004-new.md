# ADR-004: TradingView MCP 使用边界

**Status**: Accepted
**Date**: 2026-04-23
**Related**: ADR-001 v2 (Broker Adapter), ADR-002 (数据源), ADR-003 (rollover)

---

## Context

项目需要:
1. **Paper broker**:Phase 1-2 PILOT 阶段的下单执行
2. **历史 OHLCV 数据**:PILOT 阶段 FVG detector 验证用
3. **可视化 sanity check 工具**:Phase 2 PILOT 阶段代码 vs Pine 指标交叉对齐

Patrick 本地已具备:
- TradingView Desktop(付费订阅,Windows 端)
- tradingview-mcp server(`/home/patrick/tradingview-mcp/`,Node 进程)
- 经 CDP :9222 连接 TV Desktop,78 个 MCP 工具可用

这带来一个选择:**TradingView MCP 在项目中的使用边界在哪?**

---

## Decision

### 纳入使用(Phase 1 开始)

**1. Paper broker 下单执行(Phase 1-2 PILOT)**
- 通过 `ui_evaluate` MCP 工具注入 Patrick 的 `place_order.js`
- 实现见 ADR-001 v2

**2. 历史 OHLCV 数据源(Phase 1-11 本地阶段)**
- 通过 `data_get_ohlcv` 拉取 NQ / GC 等合约历史数据
- 替代付费 Polygon / Databento(ADR-002 相应修订)

**3. 实时 K 线数据(Phase 1-11 本地阶段)**
- 通过 MCP 的 streaming 能力 或 周期性调用 `data_get_ohlcv` 获取最近 K 线
- 轮询间隔参考:1m K 线 10-30 秒轮询一次(具体由 Phase 1 Stage C 实时信号识别的延迟预算决定)
- 作为 PILOT 阶段的"实时数据源",让 Phase 2 PILOT 不仅能跑历史回放,还能跑"实时 FVG 识别"
- 限制:底层基于 DOM 轮询,非真正 WebSocket tick。Phase 13 切 Tradovate 后改为真实 broker 推送
- DataSource 抽象 interface 覆盖 `get_historical_ohlcv` + `subscribe_realtime`,Phase 1 实现基于轮询,Phase 13 切推送

**4. Phase 2 PILOT 可视化 sanity check(PILOT 关键价值)**
- 在 TV 里运行现成 Pine 指标(如社区的 FVG / OB 指标)
- 通过 `data_get_pine_lines` / `data_get_pine_labels` 读出指标绘制的价位
- 与自建代码识别结果**对齐度**作为 PILOT 质量硬指标
- 对齐度 < 70% → 停止 PILOT,回头调整 design doc

### 明确排除使用(不纳入生产路径)

**1. VPS 生产部署(Phase 12+)**
- Phase 12 上云前 MCP / TV 路径**必须完全退出生产**
- 理由:VPS 无法稳定运行 TV Desktop
- 硬门槛,无例外

**2. LLM 路径的决策调用**
- 即使 MCP 支持 LLM-driven 工具调用,生产路径不使用
- 理由:业务代码依赖确定性,LLM 路径引入不可预测性
- 例外:开发阶段 debug(Patrick 在 Claude Code 里手动用 MCP 做探索性分析)

**3. 自动化 Pine Script 编译 / 部署**
- MCP 的 pine_* 工具仅开发探索用,不纳入 CI/CD
- 理由:Pine 脚本在本项目中是"对照指标",非代码资产

**4. Tick 级市场数据**
- MCP 路径无法提供真正 tick 级数据(底层是 DOM 轮询)
- 本项目 ICT 方法论基于 1m+ K 线,tick 级非必要
- 如 Phase 15+ 策略需要 tick 级,必须切专业数据源

---

## Consequences

### 积极影响

1. **成本最小化**:复用 Patrick 已有 TV 订阅 + MCP 基础设施,Phase 1-11 零额外数据订阅费
2. **PILOT 阶段 sanity check 优雅**:Phase 2 代码 vs Pine 指标对齐度可量化,方法论验证极其干净
3. **数据质量高**:NQ / GC 走的是 Patrick 实盘交易时看的同一份数据,回测 ↔ 实战一致性好
4. **Phase 1 启动快**:不卡在数据源订阅、API key 申请

### 负面影响 / 要接受的风险

1. **Phase 12 上云前必须完成数据源迁移**
   - 工作量:写新的数据源 adapter(Tradovate / Databento),重跑数据管道 E2E 测试
   - 时间:Phase 11 内完成
   - 对策:BrokerAdapter + DataSource 都是抽象 interface,切换只换实现

2. **TradingView ToS 灰色地带**
   - `tradesdontlie/tradingview-mcp` README 明确警告:"Programmatic consumption of TradingView data may conflict with their Terms of Use"
   - 本项目**非商业、非数据转售**,属于"personal / research" 用途,符合 MCP 项目作者的使用边界描述
   - 对策:Phase 12 前切换到合规数据源(Databento / 真实 broker);Phase 1-11 PILOT 阶段接受该风险

3. **TV Desktop 稳定性依赖**
   - TV 崩溃 / 自动升级 / 账号 logout 会中断项目的数据管道和 paper broker
   - 对策:Phase 1 Stage C(数据管道)设计 fallback 和重连逻辑,Phase 2 PILOT 不追求 24h 连续运行

4. **CDP Host IP 漂移(WSL 特有)**
   - WSL 连 Windows 宿主机 IP(示例 172.19.32.1)可能重启后变化
   - 对策:Phase 1 Stage B 增加 host IP 自动检测逻辑,不硬编码

### 不在本 ADR 范围

- TV UI Paper Broker 的具体订单状态机设计 → ADR-001 v2 / Phase 1 实现
- 历史数据的 Parquet 持久化设计 → Phase 1 Stage D
- Phase 12 切换数据源的具体 ADR → Phase 11 kickoff 前补写

---

## Alternatives Considered

### 备选 1:完全不使用 TradingView MCP

**拒绝理由**:Patrick 已有的 TV UI 自动化代码价值大;PILOT 阶段"代码 vs Pine 指标"对齐度验证的工具价值独特。

### 备选 2:只用 MCP 做可视化验证,不用作 broker 和数据源

**拒绝理由**:Patrick 已验证 MCP 做 paper broker 可行(ADR-001 v2),额外工作量小。数据源同理 — 免费、质量高、接入简单,没理由额外付费。

### 备选 3:MCP 路径延续到 Phase 12+(尝试 VPS 跑 TV Desktop)

**拒绝理由**:
- TV Desktop 的云端部署反模式(图形化 app 跑无头环境)
- 维护成本高
- 违反 Broker Adapter / DataSource 抽象的初衷

---

## Revisit Triggers

| 触发条件 | 动作 |
|---|---|
| Phase 2 PILOT 完成 | 评估 MCP 路径稳定性、对齐度指标、发现的问题 |
| Phase 3 开始 | 补写 Internal Paper Broker ADR,TV UI 退出生产 broker 路径 |
| Phase 11 收尾 | 硬门槛检查:数据源是否已完成迁移 |
| Phase 12 上云前 | 硬门槛检查:TV / MCP 已完全退出生产 |
| TV 发生重大 UI 改版 | 临时 hotfix `place_order.js`,不改本 ADR |
| TradingView ToS 发生重大变更(项目向下游扩展时) | 重新评估本 ADR 的合规性 |

---

## Implementation Notes

### Phase 1 Stage B 和 Stage C 使用 MCP 的两条路径

**路径 1:Paper Broker 路径(Stage B)**
```
Python TVPaperBrokerAdapter
  → Python MCPClient (stdio JSON-RPC)
  → Node tradingview-mcp (spawn 子进程)
  → CDP :9222
  → TV Desktop (Windows)
  → 执行 place_order.js
```

**路径 2:数据源路径(Stage C)**
```
Python TVDataSource
  → Python MCPClient (复用 Stage B 建立的连接)
  → Node tradingview-mcp
  → CDP :9222
  → TV Desktop
  → data_get_ohlcv 工具 / data_get_pine_lines 等
```

两条路径**共享**一个 MCPClient 实例,避免重复 spawn Node 进程。

### 关键文件位置(Phase 1 建立)

```
ict-trading-system/
├── src/ict_trader/adapters/
│   ├── broker/
│   │   ├── tv_paper.py
│   │   └── js/
│   │       └── place_order.js  ← 从 Patrick 仓库拷贝过来,纳入版本控制
│   ├── data_source/
│   │   └── tv_mcp.py
│   └── mcp/
│       └── client.py  ← 共享 MCP client
└── config/
    └── tradingview.yaml  ← MCP server 路径、CDP host、超时等
```

### place_order.js 的演进策略

- Patrick 本人 TV UI 自动化工作室的 `place_order.js` 不再改(Patrick 已确认)
- **项目内的 copy 可独立演进**,以工程定制改造为目的
- 任何修改必须在 PR 中说明原因,不做上游同步

---

## Related Files

Phase 1 kickoff 后将创建:
- `docs/ADR/001-broker-adapter-choice.md`(替换 v1)
- `docs/ADR/archive/001-broker-adapter-choice-v1.md`(v1 归档)
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`(本 ADR)
- `src/ict_trader/adapters/mcp/client.py`(本 ADR 实现)
- `src/ict_trader/adapters/broker/tv_paper.py`(ADR-001 v2 实现)
- `src/ict_trader/adapters/data_source/tv_mcp.py`(数据源实现)

---

## Changelog

- 2026-04-23 v1 — 初版,基于 Phase 0 收尾讨论 + Patrick 2026-04-23 TV UI 验证结果
