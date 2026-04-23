# ADR-002: 历史 / 实时数据源 — TV MCP(Phase 1-11)→ Databento / Tradovate(Phase 12+)

**Status**: Accepted (Revised v2)
**Date**: 2026-04-24
**Supersedes**: ADR-002 v1 (tvdatafeed/polygon → Databento, 2026-04-23)
**Related**: ADR-001 v2 (Broker Adapter), ADR-004 (TradingView MCP 使用边界)

---

## Context

Phase 1-2 需要的数据量:**NQ + GC 过去 3-6 个月 1 分钟 K 线**,用于:

- Phase 1 数据管道压力测试 / 聚合结果对照 TV 图表
- Phase 2 FVG PILOT 的 100+ 样本 sanity check(ICT 可视化审阅)
- Phase 3 核心 PDA 每个 30-50 样本复核
- 后续 Structure / Entry Model 都需要回放历史数据
- **新增**(相对 v1):Phase 1-11 的**实时** K 线数据,用于 Phase 2 PILOT "实时 FVG 识别"场景

需求画像:

- **精度**:至少 1m OHLCV
- **准确性**:官方交易所数据,非合成
- **成本**:Phase 1-11 阶段不想在数据上花钱
- **时间轴**:至少覆盖最近 6 个月
- **合约处理**:能明确区分 front-month,配合 ADR-003 rollover 策略

### v1 决策回顾(已推翻)

ADR-002 v1 决定:
- 段 1 (Phase 1-2):tvdatafeed 或 polygon.io 免费 tier
- 段 2 (Phase 3+):Databento 正式订阅

### 为什么推翻

Phase 0 收尾引入两个关键事实,改变了 v1 的前提:

1. **Patrick 的 TV UI 自动化已打通,`tradingview-mcp` 可用**(参见 ADR-001 v2 + ADR-004):
   - MCP 的 `data_get_ohlcv` 工具可以直接拉 TV 图表上的历史 OHLCV
   - **零额外成本**(复用 Patrick 已付 TV 订阅)
   - 数据质量是 TV 官方交付数据,与 Patrick 人眼看图时的数据同源
   - 合规性落在 "personal / research use" 范围(详见 ADR-004 §Consequences §2)
2. **Phase 1-11 阶段同时需要历史 + 实时数据**,而不只是历史:
   - v1 只讨论了历史数据,实时数据留白
   - TV MCP 通过 `data_get_ohlcv` 周期轮询最新 bar,可以同时承担**历史 + 实时**两条路径
   - `DataSource` 抽象 interface 一次设计到位(`get_historical_ohlcv` + `subscribe_realtime`),Phase 13 切 Tradovate 时,subscribe_realtime 实现改为真实 WebSocket 推送,interface 不变

v1 的 tvdatafeed 路径更有吃亏:
- 违反 TV ToS(非官方 scraper,TV 明确禁止)
- 依赖 TV web session token,易失效
- 数据与 TV Desktop 图表可能有微差,与 Phase 2 PILOT "代码 vs Pine 指标对齐度" 校验有冲突

---

## Decision

### 段 1 — Phase 1 ~ Phase 11 收尾(本地阶段):TradingView MCP

- 历史 OHLCV 数据源:通过 `data_get_ohlcv` MCP 工具拉 NQ / GC / ES 等合约
- 实时 OHLCV 数据源:通过周期性调用 `data_get_ohlcv` 拉取最新 bar(轮询间隔:1m K 线 10-30 秒一次,由 Phase 1 Stage C 实时信号识别延迟预算决定)
- 数据存储:Parquet 本地缓存(`data/historical/<symbol>/<tf>/YYYY-MM.parquet`)
- 消费抽象:`DataSource` Protocol(`get_historical_ohlcv` + `subscribe_realtime`),`TVMCPDataSource` 为首个实现

### 段 2 — Phase 11 收尾 / Phase 12 前:数据源迁移(硬门槛)

- **硬约束**:Phase 12 上云前必须完成迁移。VPS 无法稳定运行 TV Desktop(ADR-001 v2 / ADR-004 都已明确)
- 候选:
  - **Databento**:按量付费,交易所官方数据,行业标准。Phase 11 前做一次小规模对比(同日期 NQ 1m,TV MCP vs Databento 差异 < 0.1% 价格层面)
  - **Tradovate 历史数据**:若 Phase 13 Tradovate adapter 同时覆盖历史 OHLCV 需求,合并采用以减一个外部依赖
- 迁移前需新增 ADR-002-R1 正式定稿具体方案

### Rejected

- **tvdatafeed**:违反 TV ToS,非官方 scraper,不稳定。v1 选它是历史遗留判断,v2 明确拒绝
- **polygon.io 付费 tier**:$29-99+ /月,Phase 1-11 阶段不必要(TV MCP 免费覆盖);Phase 12+ 若 Databento 成本过高再重新评估
- **yfinance / IBKR TWS**:1m 数据稀疏、延迟、非官方,不适合 ICT 精度

---

## Rationale

- **Phase 1 零成本启动**:TV MCP 复用已有基础设施,Patrick 无需在 Phase 0 结束后为数据源做任何采购决策
- **历史 + 实时统一路径**:`DataSource` interface 一次定义,两条路径共享一个 MCPClient(见 ADR-004 §Implementation Notes 两条路径)
- **PILOT 阶段数据一致性**:Phase 2 PILOT 的 "代码 vs Pine 指标对齐度" 校验(ADR-004 §Decision.4)要求代码侧用的 OHLCV 与 Pine 指标绘制用的 OHLCV 必须是同一份。只有 TV MCP 能保证这一点 — 外部数据源(如 Databento)在 PILOT 阶段就引入"数据源偏差"会毒化方法论验证
- **Phase 12 上云硬门槛强制按时迁移**:不给"一直留在 TV"的拖延空间,VPS 约束保证正式数据源在 Phase 11 前就位

---

## Alternatives Considered

### 方案 A:Phase 1 就订阅 Databento
- 优点:数据质量最高,一步到位,省一次迁移
- 缺点:前期成本 $100-300;PILOT 阶段代码 vs Pine 指标对齐度校验受数据源偏差干扰(Pine 拿 TV 数据、代码拿 Databento 数据)
- 为什么没选:过早优化 + PILOT 方法论验证会被污染

### 方案 B:保留 v1 的 tvdatafeed 路径(到 Phase 3)
- 优点:延续 v1 路径,少做一次 ADR
- 缺点:违反 TV ToS;稳定性差;和 ADR-004 的 TV MCP 使用边界冲突(两条"对 TV 的非官方访问"路径并存,增加维护成本)
- 为什么没选:合规 + 稳定性 + 与 ADR-004 一致性都不如 v2

### 方案 C:TV MCP 用到 Phase 15(Live 上线)
- 优点:极简架构,一直不换
- 缺点:VPS 无法运行 TV Desktop,Phase 12 硬死;ToS 风险随项目长期运行累积
- 为什么没选:Phase 12 是硬约束,不能推

### 方案 D:Phase 1 就做 "TV MCP 历史 + 未定实时源" 两路
- 优点:实时部分提前试第三方
- 缺点:Phase 1 还没 PILOT,不知道实时数据的精度和延迟需求;增加复杂度
- 为什么没选:依赖驱动原则,实时也先统一在 TV MCP 下,Phase 1 Stage C 实测后再评估

---

## Consequences

### 积极

- Phase 1 零数据成本,启动无摩擦
- PILOT 阶段代码 vs Pine 指标对齐度校验数据源一致,方法论验证干净
- `DataSource` interface 从 Phase 1 就是抽象的,段 2 迁移零业务改动
- 本地 Parquet 缓存让"TV MCP 短暂失效"变成非阻塞事件

### 消极 / 风险

- **段 1 数据 vs 段 2 数据可能有微小差异** → 缓解:Phase 11 切换时做对比验证,差异 > 0.1%(价格)记 ADR 决定处理方式
- **TV MCP 依赖 TV Desktop 在线** → 缓解:Phase 1 Stage C 设计重连 / fallback 逻辑;Phase 2 PILOT 不追求 24h 连续
- **合规灰色** → 缓解:Phase 11 前切换到合规数据源;Phase 1-11 属 personal / research 用途(ADR-004 §Consequences §2)
- **Databento / Tradovate 选型在 Phase 11 前必做**,增加阶段性决策开销 → 接受;ADR-002-R1 预定为 Phase 11 kickoff 前置任务

### 对现有代码 / 计划的影响

- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 1 已在 v1.1 中引入 "历史数据回填(via TV MCP `data_get_ohlcv`,见 ADR-002 v2)" 任务
- Phase 1 Stage C 需要实现 `TVMCPDataSource.subscribe_realtime` 轮询逻辑
- Phase 11 kickoff 前新增 task:"签 ADR-002-R1 定稿数据源迁移方案"
- `pyproject.toml` 不需要新增数据源 SDK(TV MCP 走 stdio,非 Python 依赖)

---

## Implementation Notes

- `DataSource` Protocol 见 Phase 1 Stage C 设计文档 `docs/design/data_pipeline_design.md`
- `TVMCPDataSource` 复用 Stage B 建立的 `MCPClient` 实例(见 ADR-004 §Implementation Notes 两条路径共享一个 client)
- Parquet schema 固定:`symbol / timeframe / open / high / low / close / volume / ts_utc`,带 `source` 元数据字段(值:`tv_mcp` / `databento` / `tradovate`),便于段 2 迁移后追溯
- 目录约定:`data/historical/<symbol>/<timeframe>/YYYY-MM.parquet`
- 实时轮询增量逻辑:
  - 拉最新 N 根 bar,与本地已有对比,只写新 bar
  - 最后一根 bar 可能未 close,标记 `is_closed=false`,下一轮拉到时更新

---

## Revisit Triggers

| 触发条件 | 动作 |
|---|---|
| Phase 2 PILOT 完成 | 评估 TV MCP 数据可靠性、对齐度指标、实时延迟表现 |
| Phase 7 前 | 评估是否需要更长历史数据做 Bias LLM prompt / context 训练 |
| Phase 11 收尾 | **硬门槛**:签 ADR-002-R1,选定生产数据源(Databento 或 Tradovate)并完成迁移 |
| Phase 12 上云前 | **硬门槛**:TV MCP 必须已退出生产数据源路径 |
| TV MCP 在段 1 内长时间失效 | 立即评估切换到 polygon.io 免费 tier 作为临时 bridge,同步启动 ADR-002-R1 写作 |
| TradingView ToS 发生重大变更 | 重新评估段 1 合规风险,必要时提前切换 |

---

## References

- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 1 / Phase 11 / Phase 12 任务清单(v1.1)
- `docs/ADR/001-broker-adapter-choice.md`(v2,broker 侧同用 TV MCP)
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`(MCP 使用边界,Phase 12 硬门槛)
- `docs/ADR/003-contract-rollover-strategy.md`(合约 rollover,与数据源独立)
- `docs/phase0_delivery_report.md` Section 6 Phase 1 前置决策

---

## Changelog

- 2026-04-23 v1 — tvdatafeed/polygon 免费 tier(段 1)→ Databento 正式(段 2)
- 2026-04-24 v2 — TradingView MCP(Phase 1-11)→ Databento/Tradovate 迁移(Phase 11 收尾前硬门槛)。v1 的 tvdatafeed 路径拒绝(ToS 违反 + 稳定性);引入实时数据源决策(v1 只谈历史)。v1 未保留归档文件 — ADR-002 v2 直接覆盖 v1 文件,v1 历史可通过 git history 查 commit `894cdf7` 之前的版本。
