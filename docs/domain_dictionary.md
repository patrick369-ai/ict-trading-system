# ICT Trading System 领域字典 v0

> 本文用于统一业务语言和工程边界。
> 目标读者：业务架构师、领域架构师、量化研究员、工程实施者。
> M1 目标：以 Unicorn / OTE 为候选 setup，跑通一个完整、可解释、可复盘、可仿真的交易闭环雏形。

---

## 0. 纠偏背景与原因

当前项目已经完成了大量 ICT 概念资产、Pine→Python detector、Pydantic 状态机、Daily Bias v0、Unicorn/OTE Setup v0、Setup Simulator。它的问题不在于没有代码，而在于：

1. **概念识别强，交易主链路弱**
   代码已经能识别很多 FVG、OB、Breaker、MSS/BOS、Liquidity Sweep、BPR、OTEZone 等市场结构，但这些结构还没有被系统化地组织成 TradingPlan、TradeCandidate、RiskDecision、OrderIntent、Position、Review。

2. **代码模块命名沿用了早期概念堆叠，而非运行时业务职责**
   例如 `pda_engine` 当前不只包含 PDA，也包含 structure event、liquidity event、key level、opening gap 等。这个名字已经无法准确表达它的真实职责。

3. **项目容易从“看到形态”直接跳到“准备交易”**
   这是自动交易系统中最大的业务风险。ICT 交易需要先有 profile / narrative / plan / confluence / risk，再进入 order 和 position。

4. **团队需要先统一语言，否则后续实现会各说各话**
   `Profile`、`Regime`、`Bias`、`Setup`、`Candidate`、`Order`、`Trade` 等词必须有明确边界。

因此，M1 的核心纠偏方向是：

> 从“ICT 形态识别库”提拉为“以一个 setup 为牵引的完整交易系统雏形”。

---

## 1. M1 架构命名决策

### 1.1 `pda_engine` 在 M1 中直接替换为 Market Structure Detector Layer

M1 不再把 `pda_engine` 作为长期业务名称保留。

目标语义：

> `Market Structure Detector Layer` 负责从行情中识别客观市场事实，包括 PDA、行情动作事件、流动性价位、关键价位、session gap 等。

目标代码命名建议：

```text
src/ict_trader/market_structure/
```

建议子域：

```text
market_structure/
  models.py              # 统一市场结构模型导出
  base.py                # detector protocol
  pda/                   # FVG / IFVG / OB / Breaker / BPR / OpeningGap / OTEZone
  action_events/         # MSS / BOS / CISD / Displacement / LiquiditySweep
  liquidity/             # BSL / SSL / EQH / EQL / DOL候选
  key_levels/            # CE / MT / PremiumDiscount / DealingRange 等
```

迁移原则：

- M1 允许通过兼容 re-export 保持旧 import 暂时可用。
- 新代码必须使用 `market_structure` 语义。
- `pda_engine` 只能作为过渡 compatibility layer，不能继续承载新领域对象。
- 文档、测试、M1 runner 使用新命名。

### 1.2 Profile 与 Regime 的命名口径

不把 Weekly、Daily、Session 都叫 `Regime`。

命名规则：

- `WeeklyProfile`：ICT 周级展开模板。
- `DailyProfile`：ICT 日级展开模板。
- `SessionState`：盘中 session 状态。
- `MarketRegime`：系统综合 profile、session、orderflow、liquidity 后判断出的市场环境。

关系：

```text
WeeklyProfile
DailyProfile
SessionState
H1/H4 Orderflow
Liquidity Context
        ↓
MarketRegime
        ↓
TradingPlan
        ↓
TradeCandidate / Confluence / Risk
```

### 1.3 Setup 与 TradeCandidate 必须分开

- `Setup`：EntryModel 在市场结构中发现的结构化入场机会。
- `TradeCandidate`：Setup 经过 TradingPlan、MarketRegime、Confluence 包装后的候选交易。

任何实现不得从 `Setup` 直接生成 broker order。

正确链路：

```text
Setup
  → TradeCandidate
  → RiskDecision
  → OrderIntent
  → BrokerOrder
  → Fill
  → Position
  → Trade
  → TradeReview
```

---

## 2. 顶层领域分层

### 2.1 Market Data Layer

职责：

- 接收、标准化、聚合、存储行情数据。
- 支持实时数据和 replay 数据。

核心对象：

- `Candle`
- `Timeframe`
- `MarketDataSeries`
- `DataSource`
- `ReplayStream`

不负责：

- 不识别 setup。
- 不判断 bias。
- 不做风控。

### 2.2 Market Structure Detector Layer

职责：

- 从 K 线和 session/calendar context 中识别客观市场结构。
- 输出市场事实，不输出交易决策。

核心对象：

- `PDA`
- `ActionEvent`
- `LiquidityLevel`
- `KeyLevel`
- `MarketStructureSnapshot`

典型实现：

- FVG / IFVG / OB / Breaker / BPR / OTEZone。
- MSS / BOS / CISD / Displacement / LiquiditySweep。
- BSL / SSL / EQH / EQL。
- NWOG / NDOG / opening gap。

不负责：

- 不生成 TradingPlan。
- 不决定是否交易。
- 不计算 position size。

### 2.3 Narrative & Regime Layer

职责：

- 解释 HTF 市场背景。
- 判断 WeeklyProfile、DailyProfile、SessionState、MarketRegime。
- 输出结构化叙事和方向倾向。

核心对象：

- `WeeklyProfile`
- `DailyProfile`
- `SessionState`
- `MarketRegime`
- `MarketNarrative`
- `DirectionalBias`
- `DrawOnLiquidity`

LLM 参与：

- 可以参与 narrative、profile、regime 判断。
- LLM 输出必须结构化，必须被程序校验。

不负责：

- 不直接生成订单。
- 不绕过 RiskDecision。

### 2.4 Planning Layer

职责：

- 把 profile、regime、narrative、bias、DOL、风险预算组织成可执行交易计划。

核心对象：

- `TradingPlan`
- `AllowedSetup`
- `NoTradeCondition`
- `RiskBudget`
- `PlanInvalidation`

不负责：

- 不识别市场结构。
- 不提交 broker order。

### 2.5 Opportunity Layer

职责：

- 根据 MarketStateSnapshot 和 TradingPlan 发现交易机会。
- 对 setup 做共振评分和冲突处理。

核心对象：

- `EntryModel`
- `Setup`
- `TradeCandidate`
- `ConfluenceScore`
- `CandidateDecision`

### 2.6 Risk & Execution Layer

职责：

- 判断候选交易是否允许执行。
- 生成订单意图。
- 管理订单、成交、持仓、退出。

核心对象：

- `RiskDecision`
- `OrderIntent`
- `BrokerOrder`
- `Fill`
- `Position`
- `Trade`

### 2.7 Review Layer

职责：

- 对交易进行归因和复盘。
- 评估 plan、regime、setup、risk、execution 是否正确。

核心对象：

- `TradeReview`
- `DailyReview`
- `ModelPerformance`
- `RuleAdherence`

---

## 3. 核心领域字典

### 3.1 Candle

标准 OHLCV K 线。

归属：Market Data Layer。
实时性：实时 / 历史。
说明：所有 detector 的基础输入。

### 3.2 PDA

Price Delivery Array，价格交付结构区域。

语义：

- 市场留下的结构性价格区域。
- 是市场事实，不是交易信号。

例子：

- `FVG`
- `IFVG`
- `OrderBlock`
- `BreakerBlock`
- `BPR`
- `OpeningGap`
- `OTEZone`

归属：Market Structure Detector Layer。
实时性：实时 / replay。

禁止混淆：

- PDA 不是 Setup。
- PDA 不是 Entry Signal。

### 3.3 ActionEvent

行情动作事件。

语义：

- 表示价格对结构、流动性或关键价位发生了动作。
- 它描述“发生了什么”，不描述“是否交易”。

例子：

- `MSS`
- `BOS`
- `CISD`
- `Displacement`
- `LiquiditySweep`

归属：Market Structure Detector Layer。
实时性：实时。

### 3.4 LiquidityLevel

流动性价位。

语义：

- 价格可能 draw to 或 sweep 的目标价位。

例子：

- BSL / SSL
- EQH / EQL
- PDH / PDL
- PWH / PWL
- NWOG CE / NDOG CE

归属：Market Structure Detector Layer / Planning Layer。

### 3.5 WeeklyProfile

ICT 周级市场展开模板。

语义：

- 描述本周可能如何展开。
- 是 ICT 原生 profile 语境，不是量化综合 regime。

例子：

- weekly expansion
- weekly reversal
- weekly consolidation
- seek previous week high
- seek previous week low

归属：Narrative & Regime Layer。
实时性：低频，周末或周一生成，每天轻量更新。

### 3.6 DailyProfile

ICT 日级市场展开模板。

语义：

- 描述今天可能如何展开。
- 例如 trend day、range day、NY reversal、manipulation then expansion。

归属：Narrative & Regime Layer。
实时性：盘前生成，盘中可确认、失效、重分类。

建议生命周期：

```text
PLANNED → CONFIRMING → CONFIRMED → INVALIDATED / RECLASSIFIED → EXPIRED
```

### 3.7 SessionState

盘中 session 状态。

语义：

- 描述 Asia / London / NY 当前已经发生了什么。

例子：

- Asia range formed
- London sellside sweep completed
- NY AM expansion active
- Lunch consolidation
- PM reversal candidate

归属：Narrative & Regime Layer / Market Structure Detector Layer 的交界。
实时性：半实时。

命名原因：

- 不叫 `SessionRegime`，因为 session 状态更短周期、更事件驱动。

### 3.8 MarketRegime

市场环境。

语义：

- 系统综合 WeeklyProfile、DailyProfile、SessionState、HTF orderflow、liquidity context 后，对当前市场行为模式的结构化判断。
- 它是量化系统消费 ICT profile 的上层抽象。

例子：

- `REVERSAL_AFTER_LIQUIDITY_SWEEP`
- `BULLISH_TREND_EXPANSION`
- `BEARISH_TREND_EXPANSION`
- `RANGE_BOUND`
- `NEWS_DRIVEN_UNCERTAIN`
- `LOW_QUALITY_NO_TRADE`

归属：Narrative & Regime Layer。
实时性：盘前生成，盘中可被关键事件更新。

影响：

- allowed setups
- no-trade conditions
- ConfluenceScore
- session priority
- setup weighting

禁止混淆：

- MarketRegime 不是 DirectionalBias。
- MarketRegime 不是 Setup。

### 3.9 MarketNarrative

市场叙事。

语义：

- LLM 对 Week → Day → H1/H4 orderflow 的解释。
- 必须包含结构化摘要，而不是只有自然语言。

核心字段建议：

- `summary`
- `weekly_context`
- `daily_context`
- `h1_orderflow`
- `key_levels`
- `confirmation_conditions`
- `invalidation_conditions`
- `warnings`

归属：Narrative & Regime Layer。
实时性：异步，盘前和关键事件后刷新。

### 3.10 DirectionalBias

方向倾向。

语义：

- 当前更偏 bullish、bearish 或 neutral。

枚举：

- `BULLISH`
- `BEARISH`
- `NEUTRAL`

归属：Narrative & Regime Layer / Planning Layer。

禁止混淆：

- DirectionalBias 不等于 MarketRegime。

### 3.11 DrawOnLiquidity

流动性吸引目标，ICT 语境中的 DOL。

语义：

- 当前价格最可能 draw to 的主要流动性目标。

归属：Narrative & Regime Layer / Planning Layer。

规则：

- LLM 可以选择 DOL。
- DOL 候选必须来自已知 LiquidityLevel。
- 禁止 LLM 编造不存在的价格目标。

### 3.12 TradingPlan

交易计划。

语义：

- 把 profile、regime、narrative、bias、DOL、风险预算、允许 setup、禁止条件组织成一个可执行计划。

归属：Planning Layer。
实时性：盘前生成，盘中可版本化修订。

核心字段建议：

- `plan_id`
- `instrument`
- `valid_session`
- `weekly_profile`
- `daily_profile`
- `session_state`
- `market_regime`
- `market_narrative`
- `directional_bias`
- `draw_on_liquidity`
- `allowed_setups`
- `no_trade_conditions`
- `risk_budget`
- `invalidation_conditions`

### 3.13 MarketStateSnapshot

某一时刻的市场事实快照。

语义：

- 汇总当前已知 PDA、ActionEvent、LiquidityLevel、关键价位、session 状态。
- 它是程序可消费的市场事实对象。

归属：Market Structure Detector Layer / Market State Engine。
实时性：实时 / replay。

输入：

- candles
- detector outputs
- session/calendar context

输出给：

- Narrative Engine
- Planning Engine
- Entry Engine
- Confluence Engine
- Review Engine

禁止混淆：

- MarketStateSnapshot 不是 TradingPlan。
- MarketStateSnapshot 不包含交易许可。

### 3.14 EntryModel

入场模型。

语义：

- 一套明确的 setup 识别规则。

例子：

- `UNICORN`
- `OTE`
- `ICT_2022`
- `SILVER_BULLET`

归属：Opportunity Layer / Entry Engine。

### 3.15 Setup

结构化入场机会。

语义：

- EntryModel 在 MarketStateSnapshot 中检测到的入场结构。
- 包含 entry、SL、TP、supporting atoms、explain。

归属：Entry Engine。

状态：

- `ARMED`
- `TRIGGERED`
- `FILLED`
- `CLOSED`
- `EXPIRED`
- `INVALIDATED`

禁止混淆：

- Setup 不等于 TradeCandidate。
- Setup 不等于 OrderIntent。

### 3.16 TradeCandidate

候选交易。

语义：

- Setup 经过 TradingPlan、MarketRegime、Confluence 评估后的候选交易。
- 它是进入 RiskDecision 前的对象。

归属：Confluence Engine。

核心字段建议：

- `candidate_id`
- `setup`
- `trading_plan_id`
- `market_regime`
- `confluence_score`
- `conflicts`
- `evidence_refs`
- `candidate_decision`

状态：

- `PROPOSED`
- `APPROVED_FOR_RISK`
- `REJECTED_BY_CONFLUENCE`
- `STALE`

### 3.17 ConfluenceScore

共振评分。

语义：

- 对 TradeCandidate 的计划一致性、regime 一致性、结构质量、RR、DOL 接近度、冲突项进行评分。

归属：Confluence Engine。

M1 最小维度：

- `plan_alignment`
- `regime_alignment`
- `bias_alignment`
- `setup_quality`
- `rr_quality`
- `dol_alignment`
- `conflict_penalty`

要求：

- 每个分数必须有 reason。
- 禁止黑箱分数。

### 3.18 RiskDecision

风险决策。

语义：

- 判断 TradeCandidate 是否允许下单，以及允许多大风险。

归属：Risk Engine。

枚举：

- `APPROVED`
- `REJECTED`
- `REDUCED_SIZE`

核心字段建议：

- `candidate_id`
- `decision`
- `risk_amount`
- `position_size`
- `reasons`
- `blocking_rules`

禁止混淆：

- RiskDecision 不提交订单。

### 3.19 OrderIntent

订单意图。

语义：

- 系统准备提交给执行层的订单计划。
- 它是内部领域对象，不是 broker 返回对象。

归属：Order Engine。

核心字段建议：

- `intent_id`
- `candidate_id`
- `side`
- `order_type`
- `entry_price`
- `sl_price`
- `tp1_price`
- `tp2_price`
- `quantity`
- `time_in_force`

### 3.20 BrokerOrder

Broker / adapter 层订单。

语义：

- 已提交到 broker 或 adapter 后的订单状态。

归属：Execution Adapter。

状态：

- `PENDING_SUBMIT`
- `SUBMITTED`
- `CONFIRMED`
- `FILLED`
- `REJECTED`
- `CANCELLED`

注意：

- 当前项目已有 `Order` 模型，可视为 BrokerOrder。
- 后续命名应避免与 OrderIntent 混淆。

### 3.21 Fill

成交事件。

语义：

- BrokerOrder 的成交回报。

归属：Execution Adapter / Trade Manager。

核心字段建议：

- `order_id`
- `fill_ts`
- `fill_price`
- `fill_qty`
- `fees`
- `slippage`

### 3.22 Position

持仓状态。

语义：

- 当前账户在某个 symbol 上的持仓。

归属：Position Manager。

禁止混淆：

- Position 不是 Trade。
- Position 可能由多个 order/fill 构成。

### 3.23 Trade

完整交易生命周期记录。

语义：

- 从进入到退出的一笔交易。
- 连接 setup、candidate、risk decision、order intent、fills、position changes、exit。

归属：Trade Manager。

### 3.24 TradeReview

单笔交易复盘。

语义：

- 对一笔 Trade 进行归因。

归属：Review Engine。

核心归因：

- plan 是否正确
- regime 是否正确
- bias 是否正确
- setup 是否有效
- risk 是否执行
- order 是否滑点
- position management 是否符合规则

---

## 4. 关键边界规则

### 4.1 LLM 与程序边界

LLM 负责：

- HTF narrative。
- WeeklyProfile / DailyProfile 的推理解释。
- MarketRegime 候选判断。
- TradingPlan 的解释部分。

程序负责：

- Candle 处理。
- Market structure detector。
- Setup 检测。
- Confluence 规则评分。
- RiskDecision。
- OrderIntent。
- Position lifecycle。
- Review 数据归因。

硬规则：

- LLM 输出必须结构化。
- LLM 不允许直接下单。
- LLM 不允许绕过 RiskDecision。

### 4.2 交易对象转换边界

唯一允许的主链路：

```text
MarketStateSnapshot
  → TradingPlan
  → Setup
  → TradeCandidate
  → RiskDecision
  → OrderIntent
  → BrokerOrder
  → Fill
  → Position
  → Trade
  → TradeReview
```

禁止：

- Setup 直接生成 BrokerOrder。
- MarketRegime 直接批准交易。
- PDA 直接成为 signal。

### 4.3 Profile / Regime / Bias 边界

- `WeeklyProfile` / `DailyProfile` 是 ICT 模板。
- `SessionState` 是盘中状态。
- `MarketRegime` 是综合市场环境。
- `DirectionalBias` 是方向。
- `DrawOnLiquidity` 是目标。

示例：

```text
WeeklyProfile = WEEKLY_SEEK_BUYSIDE
DailyProfile = NY_REVERSAL_BULLISH
SessionState = LONDON_SELLSIDE_SWEEP_COMPLETED
DirectionalBias = BULLISH
DrawOnLiquidity = PDH
MarketRegime = REVERSAL_AFTER_LIQUIDITY_SWEEP
```

---

## 5. M1 必须覆盖的领域对象

M1 必须建模或实现：

- `WeeklyProfile`
- `DailyProfile`
- `SessionState`
- `MarketRegime`
- `MarketNarrative`
- `DirectionalBias`
- `DrawOnLiquidity`
- `TradingPlan`
- `MarketStateSnapshot`
- `Setup`
- `TradeCandidate`
- `ConfluenceScore`
- `RiskDecision`
- `OrderIntent`
- `Position`
- `Trade`
- `TradeReview`

M1 可以暂缓：

- 真实 broker execution。
- n8n 进入交易内核。
- 多品种 portfolio risk。
- 全量 profile backtest calibration。
- 所有 entry model 横向扩展。

---

## 6. M1 结构纠偏执行原则

1. `pda_engine` 进入 M1 迁移范围，目标新语义为 `market_structure`。
2. 新代码不再往 `pda_engine` 增加新领域职责。
3. M1 可以保留 `pda_engine` compatibility re-export，降低迁移风险。
4. 文档、M1 runner、新测试优先使用 `market_structure` 命名。
5. 任何 setup 必须先经过 TradeCandidate 和 RiskDecision。
6. 所有决策对象必须保留 `reasons` / `explain`。
7. M1 replay 产物必须能保存完整 artifact：plan、state、candidate、risk、order intent、trade、review。
