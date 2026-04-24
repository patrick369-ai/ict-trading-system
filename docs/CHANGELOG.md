# Changelog

本文件记录 `docs/IMPLEMENTATION_PLAN.md`(baseline)及其附属 ADR 的变更。
代码变更走 Git commit history,不在此记录。

---

## [Unreleased] - ADR-001 v2.1 - 2026-04-24

### Changed
- `docs/ADR/001-broker-adapter-choice.md` v2.1:追加 **Shared-Account Safety Policy** Implementation Note。由 Phase 1 Stage B4 smoke 暴露的 `cancelAllTVOrders()` 误伤 Patrick 手动挂单事故驱动,明文要求所有 BrokerAdapter 实现的 `cancel_order` / `flatten_all` / `close_position` 必须 scope 到 adapter 自身登记的订单,不允许扫全账户。Phase 13 Tradovate ADR 继承。非接口变更,不升 IMPLEMENTATION_PLAN 主版本。

---

## [v1.2] - 2026-04-24

### Changed
- `docs/IMPLEMENTATION_PLAN.md` Part 2.3.2 Broker Abstraction:原 6 方法 code block(含 `connect` / `get_market_data`)被替换为精简说明 + 指向 ADR-001 v2 + `src/ict_trader/adapters/broker/base.py` 权威源。实际 contract 为 9 方法(place_order / cancel_order / get_positions / get_orders / flatten_all / health_check + modify_order / partial_close / close_position)+ `BrokerCapabilities`。市场数据已脱钩到独立 `DataSource` 抽象(见 ADR-002 v2)。

### Rationale
Phase 1 Stage B 实现完成后发现 baseline 与 ADR-001 v2 / 代码的接口表述不一致。采用 Part 5 ADR-006 的 supersede pattern(精简说明 + 指针),避免 baseline 绑死 interface 细节后在 Phase 6 等扩展时出现双份漂移。

---

## [v1.1] - 2026-04-24

### Changed
- ADR-001 升级到 v2(三段式 broker 策略):Phase 1-2 PILOT 用 **TV UI Paper Broker (via MCP)**;Phase 3 切 **Internal Paper Broker**(纯代码撮合);Phase 13 切 **Tradovate**
- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 1 任务表:引入 MCP client + TV UI Paper Adapter + place_order.js 迁移
- `docs/IMPLEMENTATION_PLAN.md` Part 4 Phase 3 任务表:新增 "Internal Paper Broker 实现(纯代码撮合)"
- `docs/IMPLEMENTATION_PLAN.md` Part 5 ADR-006 标记为 **SUPERSEDED**,指向 ADR-001 v2

### Added
- `docs/ADR/001-broker-adapter-choice.md` 替换为 v2 内容(Revised)
- `docs/ADR/004-tradingview-mcp-usage-boundary.md`(新 ADR:TradingView MCP 使用边界)
- `docs/CHANGELOG.md`(本文件)

### Archived
- `docs/ADR/archive/001-broker-adapter-choice-v1.md`(v1 原 Internal Paper Broker from Phase 1 的决策被推翻)

### Revised (A3 批次)
- `docs/ADR/002-historical-data-source.md` 升到 v2:Phase 1-11 本地阶段主数据源切到 **TradingView MCP**(复用 ADR-004 的 MCP 基础设施,零额外成本)。v1 的 tvdatafeed 路径拒绝(ToS + 稳定性)。Phase 11 收尾为硬门槛,必须迁移到 Databento 或 Tradovate。ADR-002 v2 直接覆盖文件,v1 历史通过 git history 查。

### Unchanged
- `docs/ADR/003-contract-rollover-strategy.md`(不受本次 bump 影响)

---

## [v1.0] - 2026-04-23

### Added
- 初始 `docs/IMPLEMENTATION_PLAN.md`(11 Part,含 15 阶段实施计划 + 10 ADR + 12 风险登记)
- 初始 `docs/L2_TO_L3_METHODOLOGY.md`(7 步流程 + DoD + 10 大陷阱 + 决策树)
- 初始 `docs/CODING_STANDARDS.md`(从 IMPLEMENTATION_PLAN Part 3.2/3.3/3.4 提炼)
- 初始 `docs/ADR/000-adr-template.md`
- ADR-001 v1(自建 Paper Broker for Phase 1-11 → Tradovate Phase 13) — 已于 v1.1 推翻
- ADR-002(历史数据源:tvdatafeed/polygon → Databento)
- ADR-003(合约 rollover 策略:单源 → 双源 → 自动 rollover)
