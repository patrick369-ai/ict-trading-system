# Changelog

本文件记录 `docs/IMPLEMENTATION_PLAN.md`(baseline)及其附属 ADR 的变更。
代码变更走 Git commit history,不在此记录。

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
