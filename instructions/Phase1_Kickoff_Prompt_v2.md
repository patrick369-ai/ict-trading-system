# ICT Trading System — Phase 1 Kickoff Prompt v2

> **使用说明**(给 Patrick 看,不是给 agent 看)
>
> **变更**:v2 推翻 v1 的"Internal Paper Broker"策略,改为"TV UI Paper Broker(Phase 1-2 PILOT)→ Internal Paper Broker(Phase 3)→ Tradovate(Phase 13)"三段式。
>
> **前置**:
> 1. gstack `/plan-eng-review` 已验证可用
> 2. 两份新 ADR 已 Patrick 审阅通过(ADR-001 v2 + ADR-004)
> 3. Patrick 已确认:MCP server 路径 `/home/patrick/tradingview-mcp/src/server.js`
> 4. Patrick 已确认:`place_order.js` 拷贝到项目 `src/ict_trader/adapters/broker/js/` 后不再和上游同步
>
> **使用**:把下面 "PROMPT 开始" 到 "PROMPT 结束" 之间的内容发给 Claude Code(在 ict-trading-system 仓库根)

---

## === PROMPT 开始 ===

# 任务:启动 Phase 1 — 数据管道 + TV UI Paper Broker(revised)

## 上下文

Phase 0 已完成:133 文件 / 3 commits / DoD 13/15 / Gemini smoke test PASSED / gstack 可用 / 3 ADR 已落地。

**Phase 1 路线发生变更**:

原计划(v1):Phase 1 实现 "Internal Paper Broker"(纯代码撮合)。

新计划(v2):利用 Patrick 已验证的 **TradingView UI 自动化 Paper Trading**(`place_order.js` + tradingview-mcp),作为 Phase 1-2 PILOT 的 paper broker。纯代码撮合延后到 Phase 3。

两份新 ADR(Patrick 已审阅通过,随本 prompt 附):
- **ADR-001 v2**(修订版):Broker Adapter 三段式策略
- **ADR-004**(新):TradingView MCP 使用边界

## 你的身份与核心原则

你是项目的资深工程师。核心原则(延续 Phase 0 CLAUDE.md):

1. **baseline 不擅改**:IMPLEMENTATION_PLAN.md 和 L2_TO_L3_METHODOLOGY.md 的修改必须 Patrick 批准
2. **先读后做**:Stage A 先读文档建立上下文,摘要确认后才能推进
3. **7 步方法论**:涉及代码实现的子任务遵循 `/plan-eng-review` → 实现 → `/review` 流程
4. **宁可多问,不要猜**:ADR 有歧义、架构有不确定 → 停下来问 Patrick
5. **阶段性汇报**:每个 Stage 结束主动汇报 + 等确认再推进,不要一口气跑到底

## Phase 1 目标

实现:
1. **BrokerAdapter 抽象层 + 三个实现的预留位**(Phase 1 只实现 TV UI)
2. **Python ↔ MCP JSON-RPC client**(复用 Patrick 已有的 Node tradingview-mcp 服务)
3. **TVPaperBrokerAdapter**(通过 MCP + CDP 调 place_order.js)
4. **市场数据 pipeline**:从 TV MCP 拉 OHLCV + 多时间框架聚合
5. **Parquet 持久化 + 历史回填**
6. **Redis 状态 schema**
7. **E2E 联调 + 24h 压力测试**(PILOT 级别,不苛求)

## Phase 1 DoD(硬门槛)

- [ ] `pytest tests/` 全绿,单元测试覆盖 25+ 订单 adapter 边界
- [ ] `mypy src/` + `ruff check src/` 无 error
- [ ] **能完成端到端下单闭环**:
      Python 代码调 `tv_paper_broker.place_order(...)` → TV Desktop 真实出现 bracket order → TV 成交后 Python 代码能读到持仓
- [ ] **CDP host IP 自动检测**(WSL 重启不 break)
- [ ] 历史数据能回填到 Parquet(NQ 或 MNQ 最近 5 交易日 1m)
- [ ] Redis schema 文档完整,所有 key 通过常量函数生成
- [ ] 24h 测试:连接断开重连、TV 单次弹窗不 crash 整个系统
- [ ] gstack `/review` 无 CRITICAL issue

---

## 执行流程

### Stage A: 读文档 + baseline 冲突修复 + place_order.js 迁移

#### A1. 读文档(每次新对话必做)

按顺序读:
1. `CLAUDE.md`(项目根)
2. `docs/IMPLEMENTATION_PLAN.md`(特别 Part 2.3.2 / Part 4 Phase 1)
3. `docs/L2_TO_L3_METHODOLOGY.md`
4. **ADR-001 v2(随本 prompt 附,下方完整粘贴)**
5. **ADR-004(随本 prompt 附,下方完整粘贴)**
6. `docs/ADR/002-historical-data-source.md`(原始版本,A3 会修订)
7. `docs/ADR/003-contract-rollover-strategy.md`
8. `knowledge/README.md` + `knowledge/events.yaml`

读完后给 Patrick 一份 "Phase 1 v2 理解确认摘要":
- 用 3-5 句话复述 Phase 1 v2 的新路线(对比 v1 的变化)
- 列出 DoD 8 条
- 列出已识别的风险点(至少 3 个)
- 列出需要 Patrick 澄清的问题(如有)

**等 Patrick 确认后才进 A2。**

#### A2. baseline 冲突修复

Phase 0 遗留任务。修复 IMPLEMENTATION_PLAN 与新 ADR 的冲突。

**修改** `docs/IMPLEMENTATION_PLAN.md`:

1. Part 5 ADR-006(原文 "TV Paper Trader 先"):替换为简短说明 + "详见 docs/ADR/001-broker-adapter-choice.md"(权威源是 ADR-001 v2)
2. Part 4 Phase 1 任务表:
   - 原 "TradingView Paper Trader Adapter" → "TV UI Paper Broker Adapter (via MCP)"
   - 新增任务:"Python ↔ MCP JSON-RPC client"
   - 新增任务:"place_order.js 迁移 + 版本控制"
3. Part 4 Phase 3:添加任务 "Internal Paper Broker 实现(纯代码撮合)"
4. Part 4 Phase 13:维持 "Tradovate adapter 实现"
5. 顶部版本号 v1.0 → v1.1
6. 末尾 "版本历史" 追加:
   ```
   v1.1(2026-04-23):ADR-001 升级到 v2(TV UI Paper → Internal Paper → Tradovate 三段式),
                    新增 ADR-004(TradingView MCP 使用边界)。
                    Part 4 Phase 1/3/13 任务表相应调整。
   ```

**创建** `docs/CHANGELOG.md`(如不存在):

```markdown
# Changelog

## [v1.1] - 2026-04-23

### Changed
- ADR-001 升级到 v2(三段式 broker 策略)
- Phase 1 任务表:引入 TV UI Paper Broker + MCP client

### Added
- ADR-004: TradingView MCP 使用边界

### Archived
- `docs/ADR/archive/001-broker-adapter-choice-v1.md`

## [v1.0] - 2026-04-20

### Added
- 初始 IMPLEMENTATION_PLAN.md + L2_TO_L3_METHODOLOGY.md
- ADR-001 v1, ADR-002, ADR-003
```

**创建** `docs/ADR/` 下新文件:
- `docs/ADR/001-broker-adapter-choice.md`(覆盖为 v2 内容,见本 prompt 附件)
- `docs/ADR/archive/001-broker-adapter-choice-v1.md`(移动原 v1 内容到这里)
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`(内容见本 prompt 附件)

**Git commit**(独立提交,不和代码混):
```
baseline: bump to v1.1 - ADR-001 revised + ADR-004 new

- Phase 1 strategy: TV UI Paper Broker (MCP) → Internal (Phase 3) → Tradovate (Phase 13)
- ADR-004 defines TradingView MCP usage boundaries
- v1 ADR-001 archived
```

汇报后等 Patrick 确认,进 A3。

#### A3. ADR-002 修订 + place_order.js 迁移

**A3.1 修订 ADR-002(数据源)**

原 ADR-002 写 "tvdatafeed / polygon → Databento"。现在要改为"TV MCP → Databento"。

修订 `docs/ADR/002-historical-data-source.md`:

新状态:`Status: Accepted (Revised v2)`

核心决策:
```
Phase 1-11(本地阶段):通过 TradingView MCP 的 data_get_ohlcv 拉 OHLCV,
                    复用 Patrick 已有 TV 订阅,零额外成本。
Phase 11 收尾 / Phase 12 前:完成数据源迁移到 Databento 或 Tradovate 历史数据,
                          TV MCP 退出生产数据源路径。

Rejected:
- tvdatafeed(违 TV ToS,不稳定)
- polygon 付费 plan($99+/月,Phase 1-11 阶段不必要)

Revisit Trigger:
- Phase 2 PILOT 完成:评估 TV MCP 数据可靠性
- Phase 7 前:评估是否需要更长历史数据做 Bias LLM prompt 训练
- Phase 11 收尾:硬门槛,必须迁移到生产数据源
```

记录到 `CHANGELOG.md`,作为 v1.1 的一部分。

**A3.2 迁移 place_order.js**

从 `/home/patrick/ICT_Advisor/paper_trader/scripts/place_order.js` 拷贝到:
```
src/ict_trader/adapters/broker/js/place_order.js
```

**注意**:
- 顶部加注释说明来源和版本:
  ```javascript
  // Source: copied from Patrick's TV UI automation toolkit (2026-04-23)
  // Validated: BTC + MNQ on 2026-04-19
  // Divergence policy: this copy is project-owned. Changes do NOT sync back upstream.
  // Reference: ADR-001 v2, ADR-004
  ```
- 不要改任何逻辑,只加注释
- 放入 git,独立提交:
  ```
  adapter(broker): import place_order.js from upstream
  ```

**A3.3 准备 MCP server 配置**

创建 `config/tradingview.yaml`:
```yaml
tradingview_mcp:
  # tradingview-mcp Node server 绝对路径
  server_path: /home/patrick/tradingview-mcp/src/server.js

  # Node 命令
  node_command: node

  # CDP 连接 — WSL → Windows 宿主机
  cdp:
    # host 留空,运行时自动检测(WSL 重启后 IP 可能变化)
    host: null
    port: 9222
    # 自动检测 fallback 顺序
    host_detect_strategies:
      - "ip route show | grep default"  # WSL 推荐方式
      - "cat /etc/resolv.conf | grep nameserver"  # fallback

  # JSON-RPC 超时
  call_timeout_seconds: 30

  # 连接重试
  max_reconnect_attempts: 3
  reconnect_delay_seconds: 2

  # 订单轮询(A+C 混合策略)
  order_polling:
    # 下单后立即密集轮询,直到持仓出现或超时
    intensive_interval_seconds: 0.5
    intensive_timeout_seconds: 10
    # 后台对账 task 周期
    reconcile_interval_seconds: 30
```

**等 Patrick 确认 A1+A2+A3 都 OK 后进 Stage B。**

---

### Stage B: BrokerAdapter + MCP Client + TV UI Adapter

这是 Phase 1 核心,严格按 L2→L3 方法论走。

#### B1. `/plan-eng-review` 阶段

调用 gstack:

```
/plan-eng-review

任务:实现 BrokerAdapter 抽象层 + TVPaperBrokerAdapter(via MCP)

上下文:
- IMPLEMENTATION_PLAN.md Part 2.3.2 定义 BrokerAdapter 契约
- ADR-001 v2:Phase 1-2 PILOT 用 TV UI,Phase 3 切 Internal,Phase 13 切 Tradovate
- ADR-004:MCP 使用边界
- Patrick 已有 place_order.js(项目路径:src/ict_trader/adapters/broker/js/place_order.js)
- 现有调用链:Python → MCPClient (stdio) → Node tradingview-mcp → CDP :9222 → TV Desktop

产出 docs/design/broker_adapter_design.md,必须包含:

1. BrokerAdapter Protocol 完整定义
   - place_order / cancel_order / get_positions / get_orders / flatten_all / health_check
   - 同步 / 异步签名
   - 异常类型

2. 核心 Pydantic 数据结构
   - Order / OrderSide / OrderType / OrderStatus / OrderResponse
   - Position / PositionSide
   - Trade / Fill
   - Account / Balance

3. MCPClient 设计
   - Python 进程 spawn Node MCP server 子进程
   - stdio JSON-RPC 协议实现
   - 连接管理(spawn / health check / 重连 / 关闭)
   - CDP host IP 自动检测

4. TVPaperBrokerAdapter 设计
   - place_order.js 注入方式(每次 inline 还是预加载)
   - local_id ↔ TV 持仓的映射机制(因 TV UI 不返回 order ID)
   - 订单状态机:SUBMITTED → CONFIRMED → FILLED | REJECTED | CANCELLED
   - 轮询策略(A+C):密集轮询 + 后台对账
   - 失败重试和降级行为

5. 边界条件清单(至少 25 条),例如:
   - 下单 submit 点击成功但订单实际未进
   - TV 弹确认框 / toast
   - 账号被 logout
   - 网络抖动导致 CDP 断开
   - 同一 symbol 多笔并发订单
   - 下完单立即查持仓(race condition)
   - TV Desktop 进程崩溃
   - Node MCP server 崩溃
   - place_order.js 语法错误 / 执行异常
   - 读持仓时 TV UI 处于加载中
   - 中文 locale 依赖失败
   - CDP host IP 漂移
   - ...

6. 单元测试矩阵(至少 25 case,对应上面边界)
   - 用 MCPClient mock 测 TVPaperBrokerAdapter
   - 用 Node server mock 测 MCPClient

7. 性能预算
   - 下单延迟 < 2s(含 TV UI 响应)
   - 查持仓延迟 < 500ms
   - 心跳间隔 30s

8. 与 Internal / Tradovate 未来 adapter 的兼容性约束(interface 不变)
```

产出 design doc 交 Patrick 审阅。

**Patrick 必须认真审这份 design doc**,因为它是 Phase 1 最重要的设计,影响整个项目后续订单逻辑。审通过后进 B2。

#### B2. 实现代码

按 design doc 实现。按以下顺序:

1. `src/ict_trader/adapters/broker/models.py` — Pydantic 数据结构
2. `src/ict_trader/adapters/broker/base.py` — BrokerAdapter Protocol + 异常类型
3. `src/ict_trader/adapters/mcp/client.py` — Python MCP client
4. `src/ict_trader/adapters/mcp/host_detect.py` — CDP host IP 自动检测
5. `src/ict_trader/adapters/broker/tv_paper.py` — TVPaperBrokerAdapter
6. `src/ict_trader/adapters/broker/factory.py` — 根据 config 选择 adapter(预留 internal / tradovate)
7. 单元测试 `tests/unit/adapters/` 全套(覆盖 25+ case)
8. 集成测试 `tests/integration/test_tv_paper_broker_e2e.py`(需 TV Desktop 在线,用 pytest marker 标记)

每写完一个文件跑 mypy + ruff,保持绿色。

#### B3. `/review` 阶段

代码完成后跑 gstack:

```
/review

审查目标:src/ict_trader/adapters/ + tests/unit/adapters/
设计依据:docs/design/broker_adapter_design.md
核心关注:订单状态机完整性、MCP 连接管理、边界条件覆盖
```

修复所有 CRITICAL。WARNING 按判断。MINOR 记 TODO。

#### B4. 端到端 smoke test(需 Patrick 协作)

这一步需要 Patrick 的 TV Desktop 开机 + 登录 + `place_order.js` 可注入的浏览器标签存在。

跑 `tests/integration/test_tv_paper_broker_e2e.py`:
- 下一笔 MNQ 的 bracket order(用很小的 qty,很远的 TP/SL 避免意外成交)
- 验证 TV UI 真实出现订单
- `cancel_all_orders()` 清理
- 验证订单消失

Patrick 在 TV UI 侧肉眼观察是否一切正常。

#### B5. DoD 校验

- [ ] pytest tests/unit/adapters/ 100% 通过
- [ ] 单元测试覆盖 design doc 的 25+ case
- [ ] mypy src/ict_trader/adapters/ 无 error
- [ ] ruff check 无 warning
- [ ] 端到端 smoke test:TV 真实下单 + 取消闭环 OK
- [ ] CDP host IP 自动检测:WSL `wsl --shutdown && wsl` 后仍能重连
- [ ] 下单延迟 benchmark:平均 < 2 秒
- [ ] /review 无 CRITICAL
- [ ] Git commit 格式统一

汇报后等 Patrick 确认进 Stage C。

---

### Stage C: 市场数据 Pipeline + TV MCP DataSource(含实时)

#### C1. `/plan-eng-review`

```
任务:实现数据源抽象 + TV MCP 数据源(历史 + 实时)+ 多时间框架聚合 + Redis 缓存

上下文:
- ADR-002 v2:Phase 1-11 用 TV MCP 拉 OHLCV
- ADR-004 更新:TV MCP 也作为 Phase 1-11 的实时 K 线数据源(轮询方式)
- Stage B 已建立 MCPClient,本 Stage 复用
- 需要从 TV MCP 读取 1m 历史 + 实时,内部聚合成 5m/15m/1H/4H/1D

产出 docs/design/data_pipeline_design.md:

1. DataSource Protocol 抽象
   - get_historical_ohlcv(symbol, timeframe, start, end) → list[Candle]
   - subscribe_realtime(symbol, timeframe) → async iterator[Candle]
     (Phase 1 实现基于轮询;Phase 13 Tradovate 实现改为真实 WebSocket 推送,interface 不变)
   - 异常类型

2. Candle / Tick / Timeframe Pydantic

3. TVMCPDataSource 实现
   - 复用 Stage B 的 MCPClient
   - 历史路径:通过 data_get_ohlcv 拉固定区间
   - 实时路径:通过 MCP streaming 或 周期性调用 data_get_ohlcv 拿最新 bar
     * 轮询间隔:1m 时间框架 10-30 秒一次
     * 增量逻辑:只返回"自上次以来新出现的 bar"
     * 去重和对齐
   - 数据校验(时间戳连续、OHLC 合法、volume >= 0)
   - 缓存策略(已拉过的不重复拉)

4. Aggregator
   - 1m → 5m / 15m / 1H / 4H / 1D
   - 跨日边界处理(ICT 特别关注 NY Open、London Open 等)
   - 对齐到 ICT 时区(session 定义)
   - 实时聚合:1m 新 bar 到达时,增量更新上层 tf 的最后一根(未完成 bar)

5. 边界条件清单(至少 25 条)
   - 周末断裂
   - 节假日
   - 盘前盘后时段
   - 数据缺失某几根
   - 跨时区聚合的 DST 切换
   - TV MCP 返回数据格式异常
   - 实时路径:轮询期间 TV 短暂无数据返回
   - 实时路径:新 bar 尚未完成(last bar 还在跳动)
   - 实时路径:MCP 连接中断后重连,如何补齐中间遗漏的 bar
   - ...

6. 单元测试矩阵 25+ case,包含历史 + 实时两条路径
```

#### C2. 实现

1. `src/ict_trader/data/models.py` — Candle / Tick / Timeframe
2. `src/ict_trader/data/source/base.py` — DataSource Protocol
3. `src/ict_trader/data/source/tv_mcp.py` — TVMCPDataSource(历史 + 实时)
4. `src/ict_trader/data/aggregator.py` — 多时间框架聚合(含实时增量)
5. `src/ict_trader/data/validator.py` — 数据校验
6. 单元测试

#### C3. `/review`

#### C4. DoD

- [ ] 能拉 MNQ 最近 5 交易日 1m 历史数据
- [ ] **能开启实时数据订阅**,5 分钟内至少收到 5 根新 1m bar
- [ ] 聚合结果与 TV 图表肉眼对照一致(抽查 5 根)
- [ ] 实时增量聚合:1m bar 到达时,5m/15m/1H 能看到对应的"最后一根 bar 更新"
- [ ] 数据校验能抓出异常(人工注入坏数据测)
- [ ] 单元测试覆盖 25+ 边界
- [ ] pytest / mypy / ruff 全绿

---

### Stage D: Parquet 持久化 + 历史回填工具

#### D1. `/plan-eng-review`

```
任务:Parquet 持久化 + 历史回填 CLI

要求:
- Parquet 目录结构约定
- 增量写入(不重写已有数据)
- 查询 API(symbol/timeframe/date range)
- 历史回填 CLI 工具

产出 docs/design/parquet_storage_design.md
```

#### D2. 实现

1. `src/ict_trader/data/storage/parquet.py`
2. `tools/backfill_historical.py` — CLI

目录约定:
```
data/historical/
  <symbol>/
    <timeframe>/
      YYYY-MM.parquet
```

#### D3. `/review`

#### D4. DoD

- [ ] 回填 MNQ 最近 5 交易日 1m 数据
- [ ] 重新跑回填不重复写
- [ ] 10 万行查询 < 1 秒
- [ ] 磁盘占用合理

---

### Stage E: Redis 状态 Schema

#### E1. 设计 `docs/design/redis_schema.md`

定义所有 Redis key 规范,至少包含:

```
# 市场数据
candle:{symbol}:{tf}:latest         — 最新一根
market:tick:{symbol}                — 最新 tick (Phase 3+)

# Broker 状态
broker:account:balance              — 账户余额
broker:positions:{symbol}           — 当前持仓
broker:orders:active                — 活跃订单
broker:orders:pending:{local_id}    — 待确认订单

# 系统
system:heartbeat                    — 主系统心跳
broker:heartbeat                    — broker adapter 心跳
mcp:heartbeat                       — MCP client 心跳

# 后续 Phase 预留
bias:*      # Phase 7
pda:*       # Phase 2+
signals:*   # Phase 6+
trades:*    # Phase 10
```

每个 key 有:schema(JSON 结构)、TTL、读写方。

#### E2. 实现

1. `src/ict_trader/core/redis_client.py` — 统一 Redis 访问层
2. `src/ict_trader/core/redis_keys.py` — 所有 key 常量 + 生成函数
3. `src/ict_trader/core/state.py` — 高层 state API

#### E3. `/review`

#### E4. DoD

- [ ] 所有 Redis key 通过 redis_keys.py 生成,无硬编码
- [ ] State API 完整类型标注
- [ ] 并发写测试:10 个 async task 同时写无竞态

---

### Stage F: E2E 联调 + 24h 压力测试

#### F1. E2E 集成测试

`tests/integration/test_phase1_e2e.py`:
- 启动 TVMCPDataSource,拉最近 100 根 MNQ 1m
- 启动 TVPaperBrokerAdapter
- 下 1 笔测试 bracket(很小 qty,远价格避免意外成交)
- Redis 状态验证
- 取消订单
- 清理

#### F2. 24 小时压力测试

Patrick 自己跑一次:
- 系统连续跑 24 小时
- 每 5 分钟拉一次 MNQ 1m,写 Parquet + Redis
- 每 30 分钟做一次 broker health check
- 监控:内存、CPU、文件句柄、Redis 连接数
- 模拟:WSL 断网 1 分钟、TV Desktop 重启一次

观察是否有内存泄漏、资源泄漏、无法恢复的异常。

#### F3. Phase 1 交付报告

`docs/phase1_delivery_report.md`:

```markdown
# Phase 1 Delivery Report

## DoD 校验
- [✓/✗] 8 条 DoD 逐条

## 新增文件清单
...

## 核心组件状态
- MCPClient: status
- TVPaperBrokerAdapter: status
- TVMCPDataSource: status
- Aggregator: status
- Parquet storage: status
- Redis state layer: status

## 24h 测试结果
- uptime
- 内存趋势
- 异常次数
- 自动恢复次数

## 发现的问题 / 已知限制
...

## Phase 2 前置准备
- [ ] 选定 PILOT PDA(default FVG)
- [ ] 评估是否需要先跑 Pine 对照指标的可视化验证
```

---

## 严格禁止的行为

- ❌ 跳过 `/plan-eng-review` 直接写代码
- ❌ 跳过 `/review` 直接报完成
- ❌ 擅自修改 IMPLEMENTATION_PLAN / L2_TO_L3_METHODOLOGY(Stage A2 的修改 Patrick 已批准,其他不允许)
- ❌ 擅自修改 place_order.js(只加头部注释,不改逻辑)
- ❌ 把 CDP host IP / API key / secret 硬编码进代码
- ❌ 订单状态机跳步(不能 SUBMITTED 直接 → FILLED,必须经过 CONFIRMED)
- ❌ 设计 doc 边界 < 25 case 就开始写代码

## 遇到问题的处理

1. **design doc 有争议** → Patrick 决策
2. **place_order.js 需要改** → 停,找 Patrick 讨论
3. **TV UI 发生变化,DOM 选择器失效** → 记录问题,Phase 1 先标 known issue,不阻塞
4. **CDP 连不上** → 检查 host IP 检测逻辑;Patrick 确认 TV Desktop 是否开了 `--remote-debugging-port=9222`
5. **长时间无响应用户** → 暂停,不要激进推进

## 进度汇报格式

每个 Stage 完成后:

```
Stage X 完成报告

新增 / 修改文件:
- ...

DoD 状态:
- [✓/✗] ...

测试:
- pytest: N passed / N failed
- mypy: 0 errors
- ruff: 0 issues
- /review: [CRITICAL: N / WARNING: N / MINOR: N]

Git commits:
- [sha] <message>
- [sha] <message>

已识别风险 / 需关注:
- ...

下一步:等 Patrick 确认进 Stage Y / 继续 Stage X 的 subtask
```

---

## 附件:两份新 ADR 完整内容

### 附件 1: ADR-001 v2 完整内容

[Stage A2 会把这部分内容落地到 `docs/ADR/001-broker-adapter-choice.md`]

> 内容参见随本 prompt 提供的 `ADR-001-revised.md`

### 附件 2: ADR-004 完整内容

[Stage A2 会把这部分内容落地到 `docs/ADR/004-tradingview-mcp-usage-boundary.md`]

> 内容参见随本 prompt 提供的 `ADR-004-new.md`

---

## 开始执行

从 Stage A1 开始,读文档后给 Patrick 理解确认摘要,等确认再推进。

如果对本 prompt 有任何歧义,**现在问 Patrick**,不要带着疑问开工。

## === PROMPT 结束 ===

---

## 附录:给 Patrick 的使用指引

### 发给 agent 前要确认的 4 件事

1. **两份 ADR 你已经读过 + 满意**
2. **place_order.js 的源路径**(你上次没明确,agent A3 会问;建议你现在就告诉我,我加进 prompt)
3. **CDP host IP 自动检测**:你 WSL 里当前 `ip route show | grep default` 能拿到 Windows 宿主机 IP 吗?如果你用其他方式检测,告诉我改 prompt
4. **24h 测试的节奏**:你是在工作日跑,还是周末跑?如果跑出问题,你有时间在 Phase 1 内修吗?

### agent 会打断你的几个点

- **A1 后**:读完文档的理解摘要,你审
- **A2 后**:baseline 改动和 ADR 落地,你快速看一眼 commit
- **A3 后**:ADR-002 v2 你审 + place_order.js 位置你确认
- **B1 后**:broker_adapter_design.md **认真审**(最重要)
- **B4 后**:端到端 smoke test,你眼睛看着 TV UI
- **C1 / D1 / E1 后**:各 design doc 你审
- **F2**:24h 测试你自己跑

### 预计 Phase 1 工期

- 原 v1 估计:1-2 周
- v2 估计:**5-9 天**(少了 Internal Paper Broker 的撮合逻辑开发)

### Phase 1 完成后的标志

你能:
```bash
python -m ict_trader.tools.smoke_test_broker
# → 真实在 TV 上下 1 笔 MNQ bracket order
# → 立刻取消
# → 全程 Python 代码驱动,你不用点鼠标

python -m ict_trader.tools.backfill --symbol MNQ --days 5
# → 拉最近 5 天 1m 数据入 Parquet
```

这是 Phase 2 FVG PILOT 的地基。

---

## 版本

- v2 — 2026-04-23,基于 ADR-001 v2 + ADR-004 重写
- v1 归档(作废)— 2026-04-23,Internal Paper Broker 路线
