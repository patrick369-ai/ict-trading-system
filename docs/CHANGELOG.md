# Changelog

本文件记录 `docs/IMPLEMENTATION_PLAN.md`(baseline)及其附属 ADR 的变更。
代码变更走 Git commit history,不在此记录。

---

## [v1.4] - 2026-04-25

### Phase 2 PILOT 收口 + Phase 3 启动

**核心变更**:Phase 2 PILOT 全 gate 通过, baseline bump v1.3 → v1.4, Phase 3 进入 ACTIVE。

### Changed
- `docs/IMPLEMENTATION_PLAN.md` Phase 2 任务表:全部 [x] 标完成,加"收口结论 (Decision #22, 2026-04-25)"段
- `docs/IMPLEMENTATION_PLAN.md` 版本历史尾追加 v1.4 摘要

### Added (Phase 2 锁定项)
- **Decision #21**:FVG / PDA 识别 = 纯几何 + session-break,质量 = flag(`instructions/Project_Memory_and_Strategy.md`)
- **Decision #22**:Phase 2 PILOT 收口 + Phase 3 启动(本 Changelog 即留痕)
- `knowledge/conflicts.md` #031:doji filter 移除 lock(无 ICT 依据)
- `knowledge/conflicts.md` #032:FVG vs NWOG/NDOG 概念分层 lock
- `knowledge/conflicts.md` #029 状态:未 lock → **locked**(Pine 92.75% 验证 + Decision #20 项 #2 选项 b)
- 跨会话 memory `feedback_fvg_identification_vs_quality.md` — 永久铁则
- `knowledge/concepts/pda/fair_value_gap.yaml` v1.0 → v1.1
- `docs/design/fvg_detector.md` v3 → v4(§3.7 铁则 + §15 Pine 矩阵)
- `tools/fvg_l4_demo.py` v4(schema bridge 验证)
- `scripts/diff_*.py` + `scripts/diag_pine_*.py` + `scripts/visualize_diffs.py`(Pine 比对/差异分析工具集)

### Phase 2 验证指标(commits `d2e10cc` + `3227ff3`)
- 30/30 PDA 单测绿
- Pine 基准 alignment 92.75%(70% 硬闸 PASS, margin 22.75pp)
- L4 demo schema bridge 7/7 eligible FVGs → valid `Order`
- Inversion rate 78.8%(规则属性,Phase 5/6/7 下游消费时按 quality flag 过滤)

### Rationale
Pine 基准跑出 83.8% 后逐个 review missed cases,M1 case 暴露我自加的 `min_body_ratio=0.5` doji filter 无 ICT 依据。Patrick 顺势锁定永久原则(Decision #21),并连带纠偏 NWOG/NDOG 概念分层(避免 Phase 2 / Phase 5 边界混淆)。删除 doji filter 后 alignment 升到 92.75%,远超硬闸,Phase 2 PILOT 全 gate 通过。

### Phase 3 启动范围(参考 `docs/IMPLEMENTATION_PLAN.md` Part 4.3 阶段 3)
- 新增:Internal Paper Broker(纯代码撮合,新 `adapters/broker/internal_paper.py`)
- 5 个 PDA detectors(每个走完整 design doc + 30+ tests + Pine sanity 流程):
  - Order Block(`order_block.yaml` → `order_block.py`)
  - Breaker Block(`breaker_block.yaml` → `breaker.py`)
  - Propulsion Block(`propulsion_block.yaml` → `propulsion_block.py`,mean_threshold 已锁 0.5)
  - Unicorn Model(`unicorn_model.yaml` → `unicorn.py`,复合 = Breaker + FVG)
  - OTE Zone(`ote_zone.yaml` → `ote_zone.py`)
- 全部沿用 Decision #21 铁则:识别 = 纯几何 / 状态条件,质量 = flag
- 全部跑 Pine 基准对齐(若 Pine 社区有等价指标)

---

## [v1.3] - 2026-04-24

### Changed
- **Phase 2 scope 扩展到 FVG + IFVG 完整实现**。原 v1.0-v1.2 `docs/IMPLEMENTATION_PLAN.md` Part 4.3 把 Inversion FVG 归到 Phase 3;本版本移到 Phase 2,和 FVG 一起聚焦完整实现(含完整状态机)。Phase 3 任务表同步移除 "Inversion FVG" 项,DoD 从 6 个 PDA 改为 5 个。
- **Phase 2 sanity check 数据窗口口径放宽**:从 "NQ 过去 1 个月 5m" 改为 "Stage C 能拉到的短窗口高分辨率 + 人眼审视",不足再回补 Stage D。对应 memory 决策 13 Phase 1 最小交付收口。
- **Phase 2 任务表前置两个步骤**:(1) FVG + IFVG YAML 可翻译性诊断(kickoff 第一动作);(2) Pine indicator benchmark 选定(ADR-004 §Decision.4 对齐度参照物)。

### Rationale
Patrick 节奏偏好 "每个概念一次做完,不拆散" — PILOT 里 FVG / IFVG 分开会导致 Phase 2 验证 "半个" 方法论,Phase 3 再回来补 IFVG 会打断 FVG 的完整状态机 review。一次做完 scope 更清晰。

---

## [Unreleased] - 2026-04-25 (自主运行夜班)

### Added
- `instructions/SOUL.md` — Patrick 重装 agent 身份:**职业量化交易员 / 系统用户**,最高优先级,覆盖 baseline / ADR / memory 任何冲突。ICT 知识存在的唯一目的是冻结成 Python 代码。禁讲课、禁百科式穷举、禁架构洁癖;使命是 L0→L4 工程路径 + 顶层 Top-Down 交易决策链。
- `docs/design/fvg_detector.md` v3 — Phase 2 PILOT 设计 (SOUL 对齐 + Observer Batch 1 吸收)
- `src/ict_trader/pda_engine/` — FVG + IFVG detector 核心代码(30 unit tests + 3 tools: `fvg_l4_demo` / `visualize_pda` / `pine_benchmark_compare`)
- `HANDOFF.md` (per-project) + `InnerCircleTrader/HANDOFF/` — 跨项目容灾基础设施:snapshot.sh + nightly_backup.sh + OS cron 03:17
- `scripts/send_for_review.py` + `scripts/notify_feishu.py` — doc review handoff + Feishu push

### Changed
- `CLAUDE.md` MANDATORY FIRST READ 排序:SOUL.md 第 1 位(最高),Memory 第 2 位
- `instructions/Project_Memory_and_Strategy.md` 前言加 SOUL 优先级声明;Part 3.1 新增决策 16-17

### Decisions (memory Part 3.1)
- 决策 16:建议前必须过"五熔炉全局检查"(SOUL / baseline / ADR / 已有工具 / 当前 Phase 目的)。Patrick 明确指令 > SOUL 示例数值。
- 决策 17:Observer 日志交互规范 + 每小时 cron + Feishu brief。

### Notable PILOT finding
- L4 活线 smoke 揭示 **81% / 83% FVG inversion rate**(1m 和 5m 两档一致),证明是 detector close-through 规则偏松,非 TF 问题。建议加 displacement gate,待 Patrick 次日决策(见 ict-trading-system/HANDOFF.md)。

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
