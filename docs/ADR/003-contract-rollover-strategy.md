# ADR-003: 合约月份 Rollover 策略 — 阶段递进(单源 → 双源)

**状态**:Accepted
**日期**:2026-04-23
**决策人**:Patrick

---

## Context(背景)

期货品种(NQ / GC / ES / CL / SI 等)按月份交割,每个合约有固定到期日。"连续数据"与"当期合约数据"是两种根本不同的视角:

- **当期合约(front-month)**:每个时间点只有一个合约的 OHLCV;切换时有价格跳跃。**贴近交易实际行为**(实际下单的永远是具体合约月)
- **连续合约(continuous futures, adjusted)**:通过 back-adjust 或 ratio-adjust 消除换月跳跃,形成连续时间序列。**适合 HTF 分析**(Monthly / Weekly / Daily Bias 看长期结构),但"价格"和实际不一致

ICT 方法论的典型需求:

- **HTF bias / Weekly range profile / IPDA Lookback (20/40/60 day)**:需要跨换月的连续视角。否则每 3 个月一次的 roll 会制造"伪 MSS / 伪 liquidity sweep"
- **LTF entry 模型 (Unicorn / OTE / Silver Bullet 等)**:只在**当前交易的那个合约**上识别 PDA / 下单;HTF 连续数据在这里反而不对

另外,`IMPLEMENTATION_PLAN.md` Part 1.3 指定 NQ / GC 两组,默认微型合约(MNQ / MGC),规格差异通过 config 抽象。

需回答的工程问题:

- **Phase 1-2** 开发时,1m 数据对应的合约是哪一个?
- **Phase 3+** 当 HTF 扫描需要看过去 60 天,跨两次 roll,怎么处理?
- **Phase 11+** Paper Trading 实跑时,什么时候切到下一个合约?

## Decision(决策)

**分三段 rollover 策略**:

### 段 1:Phase 1-3(单数据源,当期合约,周期受限)

- 只用**当期合约**(front-month)的数据
- 回填 / 回放 / PILOT / 核心 PDA sanity check 都限制在**单合约有效期内**(通常 3 个月内)
- 遇到 roll 边界,**不跨越**;sanity check 只看当前合约月的数据段
- `data/historical/<symbol>_<tf>_<contract_month>.parquet` 命名中带 contract_month(例 `NQ_1m_2026M06.parquet` 表示 NQ June 2026 合约)

### 段 2:Phase 4-5 开始(双数据源并行)

- **HTF 数据流(1H / 4H / D / W / M)**:切到**连续合约** (continuous, back-adjusted),供 IPDA Lookback / Weekly Profile / Monthly Bias / MMXM 阶段追踪
- **LTF 数据流(1m / 5m / 15m)**:保持**当期合约**,供 Displacement / CISD / MSS / Entry Model 等识别
- 两条流在 Redis / Parquet 中分区存储,key 明确区分(例 `candle:NQ:continuous:D:latest` vs `candle:NQ:2026M09:1m:latest`)
- Entry Model 下单永远用 LTF 流对应的**具体合约月**

### 段 3:Phase 11+ Paper Trading / Live(自动 rollover)

- **Rollover 触发条件**(满足任一即切):
  - **时间触发**:距离当前合约到期日 **< 5 个交易日**
  - **流动性触发**:下一月合约的 Open Interest 超过当月合约(CME 官方"roll"的行业惯例)
- 切换动作:
  - 当日收盘后切 data subscription
  - 已有持仓不自动 roll(MVP 阶段:到期前由 user 手动决定;Phase 14+ 可扩展)
  - 飞书通知"roll 已完成,新合约 = XXX"
- Rollover 过程中**不开新仓**(10 分钟窗口),避免 slippage

## Rationale(理由)

- **Phase 1-3 限制在单合约**:避免在"方法论还没 PILOT 成"的阶段就处理跨月复杂度 — 先把 FVG / OB / Displacement 在一个合约月内 sanity check 通过,再考虑跨月
- **HTF 用连续、LTF 用当期**是**行业通行做法**,ICT 体系的 Weekly Profile / Monthly Bias 本质是长期结构,连续才不失真;但"看到 FVG 就下单"必须落在实际合约
- **5 个交易日 / OI 转移 的双触发** 是 CME 期货交易者的通用阈值,比单一时间触发更贴合实际 liquidity
- **持仓不自动 roll(MVP)**:持仓 roll 是一个独立的风控决策点,自动化它会掩盖 ICT 持仓逻辑的问题。MVP 先手动,Phase 15 Live 稳定后再考虑自动 roll

## Alternatives Considered(备选方案)

### 方案 A:全程只用连续合约数据
- 优点:最简单,无 rollover 逻辑
- 缺点:**LTF 入场价格不真实**(back-adjust 后的价格不等于实际合约可下单价);订单管理会混乱
- 为什么没选:ICT 入场对价格精度的要求高,连续数据在 LTF 上不能用

### 方案 B:全程只用当期合约,接受 HTF 数据在 roll 边界有跳跃
- 优点:实现最直观
- 缺点:IPDA Lookback 60 day、Weekly Profile 多月分析会识别出**伪 MSS / 伪 liquidity sweep**(roll gap 看起来像 displacement);ICT 方法论核心的 HTF bias 会被毒化
- 为什么没选:方法论正确性优先于工程简单性

### 方案 C:Phase 1 就做双数据源
- 优点:一次到位
- 缺点:Phase 1-2 用不上 HTF,过度工程;连续合约的数据源选择 + back-adjust 方法本身就是决策点,塞进 Phase 1 会分散注意力
- 为什么没选:依赖驱动原则(Phase 1 只用当期够用)

### 方案 D:Rollover 完全手动
- 优点:最保守
- 缺点:Paper Trading 阶段 Patrick 需要在每个 roll 期亲自干预,违反"无人值守"原则
- 为什么没选:双触发自动 + "持仓不自动 roll" 已经给了足够安全边界

## Consequences(影响)

### 积极
- Phase 1-3 工作量被约束在"单合约内",降低早期复杂度
- Phase 4-5 引入 HTF 连续流时,段 1 的代码(LTF 当期流)不需要改
- Paper Trading 的自动 rollover 与实际交易者 roll 时机对齐,Phase 13 接 Tradovate 时行为一致

### 消极 / 风险
- 双数据源引入**数据一致性问题**:同一时刻 HTF 连续流的 "当前值" 可能和 LTF 当期流的 "当前值" 不一致(连续流经过 back-adjust)→ 缓解:两条流独立命名 + 清晰文档,禁止跨流做算术
- Rollover 期间"不开新仓"窗口有**机会成本**:实测可能错过少数高质量 setup → 接受(10 分钟/季度的成本很小)
- "持仓不自动 roll" 意味着 Phase 11+ Paper Trading 如果不盯,可能到期强平。Phase 0 阶段需提醒"每季度 roll 期看一眼持仓"

### 对现有代码 / 计划的影响
- `IMPLEMENTATION_PLAN.md` 原文未明确 rollover 策略,本 ADR 填空不与 baseline 冲突
- `config/instruments.yaml` 后续新增字段:`rollover.trigger_days_before_expiry: 5`、`rollover.oi_transfer_check: true`
- Phase 4 任务清单后续追加:"实现 HTF 连续流 + dual-feed 路由"
- Phase 11 任务清单后续追加:"rollover 自动化 + 飞书通知"
- `utils/` 下加 `contract_calendar.py`:给定 symbol 返回当前合约月 / 下一合约月 / 到期日

## Implementation Notes(实施说明)

- Phase 1 任务 `tools/backfill_historical.py` 下载时 CLI 强制带 `--contract-month 2026M06`
- 合约月份命名规范:CME 标准月代码(F=Jan, G=Feb, H=Mar, J=Apr, K=May, M=Jun, N=Jul, Q=Aug, U=Sep, V=Oct, X=Nov, Z=Dec)→ `NQM6` 表示 NQ June 2026(或 `NQ_2026M06` 便读版)
- 项目内部 canonical form 选**便读版**(`NQ_2026M06`),对外 API 调用转短码
- Phase 4 引入 `data_pipeline/feed_router.py` 管理 HTF / LTF 分流
- 测试:
  - Phase 1 单元测试:确保 loader 拒绝跨合约的数据
  - Phase 4 集成测试:dual-feed 场景下 HTF event / LTF event 时间对齐
  - Phase 11 集成测试:模拟 roll 前 7 天 → 5 天 → 0 天,验证 trigger 点 + 平仓窗口

## Revisit Trigger(重新评估条件)

- **Phase 4 启动前**:确认连续合约 back-adjust 算法(ratio vs difference)— 本 ADR 没指定,留给 Phase 4 ADR 补
- 实际 Paper Trading 发现 rollover 窗口错过太多 good setup(例 > 1 个/季度),评估缩短 "不开新仓窗口" 或细化 roll 时机
- Phase 15 Live 后 3 个月评估:是否要引入持仓自动 roll(spread order)
- 如果 CME 官方 roll 规则变化(例合约到期日调整),重看触发条件

## References(引用)

- `docs/IMPLEMENTATION_PLAN.md` Part 1.3 品种与分组 / Part 4 阶段规划
- `docs/phase0_delivery_report.md` Section 6 Phase 1 前置决策
- CME Group: https://www.cmegroup.com/markets/equities/nasdaq/e-mini-nasdaq-100.quotes.html(到期表 / OI 数据)
- `knowledge/sops/analysis/ipda_lookback.yaml`(20/40/60 day 回看使用 HTF 连续流)
