# ICT Trading System Bounded Contexts

## 1. 纠偏背景

当前项目已经沉淀了一批 ICT 概念、SOP、检测器和流水线代码，但早期实现更像由单一 CC Agent 持续推进的功能堆叠：领域概念、技术分层、运行编排、交易动作和复盘语义交织在一起，导致后续实现者容易出现三类问题：

- 把 ICT 术语当作代码模块名直接套用，边界不清。例如 `pda_engine` 同时可能被理解为 FVG/OB 检测、市场结构识别、交易信号生成或 setup 组成要素。
- 把主观推理和客观结构识别混在同一链路里。HTF 叙事需要 LLM 异步推理，实时检测必须由程序确定性输出，两者的时效性、可测试性、失败模式都不同。
- 把 setup、entry model、trade candidate、order intent 混成一个“信号”。这会让系统无法解释为什么交易、无法复盘哪个环节失效，也无法逐步扩展更多 setup。

因此 M1 的核心不是继续横向增加更多概念，而是先建立边界清晰的领域上下文，并围绕 Unicorn 或 OTE 打通一条端到端交易主链路。

M1 的目标链路：

`Market Data -> Market Structure Detector Layer -> Market State Snapshot -> Profile / Regime / Narrative -> Trading Plan -> Setup -> Trade Candidate -> Confluence -> Risk -> Order -> Position -> Review`

## 2. 上下文总览

| Bounded Context | 核心责任 | M1 优先级 | 主要输出 |
| --- | --- | --- | --- |
| Market Data | 获取、标准化、缓存 K 线和回放数据 | P0 | `CandleSeries`, `MarketDataEvent` |
| Market Structure Detector | 确定性识别市场结构和 PDA | P0 | `StructureEvent`, `PDAEvent`, `LiquidityEvent` |
| Market State | 聚合多周期结构状态 | P0 | `MarketStateSnapshot` |
| Profile & Regime | 抽象 weekly/daily/session/profile 与市场背景 | P0 | `WeeklyProfile`, `DailyProfile`, `SessionState`, `MarketRegime` |
| Narrative | LLM 负责 HTF 背景叙事和推理解释 | P0 | `MarketNarrative`, `DirectionalBias`, `DrawOnLiquidity` |
| Trading Plan | 把背景、偏向、风险和可交易窗口转成计划 | P0 | `TradingPlan` |
| Setup | 判断某个 setup 是否成立 | P0 | `SetupSignal`, `SetupDecision` |
| Entry Model | 从 setup 中形成可执行交易候选 | P0 | `TradeCandidate` |
| Confluence | 对交易候选做一致性评分和过滤 | P1 | `ConfluenceScore` |
| Risk | 账户风险、单笔风险、失效条件和仓位计算 | P0 | `RiskDecision`, `PositionSizing` |
| Order | 将候选交易转成订单意图 | P0 | `OrderIntent` |
| Execution Adapter | 对接 paper/live/replay 执行环境 | P1 | `ExecutionReport` |
| Position Management | 管理持仓生命周期 | P1 | `PositionState`, `TradeLifecycleEvent` |
| Review | 复盘交易、setup、计划和执行偏差 | P1 | `TradeReview`, `SetupReview` |
| Workflow / Notification | 编排任务、通知和人机协同 | P2 | `WorkflowEvent`, `NotificationMessage` |

P0 是 M1 必须打通的主链路；P1 是 M1 可以先做最小闭环但不必完备扩展的部分；P2 不进入交易内核，先作为外围能力设计。

## 3. Market Data Context

**责任**

Market Data 负责提供系统认可的行情事实，不负责判断交易含义。它的输出必须可回放、可测试、可追踪。

**拥有的模型**

- `Symbol`
- `Timeframe`
- `Candle`
- `CandleSeries`
- `MarketDataEvent`
- `ReplayCursor`

**输入**

- TradingView、CSV、数据库、回放文件或未来 broker feed。

**输出**

- 标准化后的 K 线序列。
- 增量行情事件。
- 回放进度和数据质量事件。

**不负责**

- 不判断 FVG、OB、MSS、BOS。
- 不生成交易信号。
- 不调用 LLM 做市场解释。

**当前项目对应**

- `src/ict_trader/data_pipeline/`
- `src/ict_trader/adapters/`

**M1 动作**

- 固化 `CandleSeries` 作为所有 detector 的唯一输入格式。
- 保留 TradingView 适配器，但 M1 主链路优先支持本地历史数据或 replay，减少外部依赖对闭环的影响。

## 4. Market Structure Detector Context

**责任**

这个上下文是 M1 的关键纠偏点。它替代旧的 `pda_engine` 命名，负责用程序确定性识别 ICT 客观结构，包括但不限于 FVG、OB、liquidity pool、liquidity sweep、MSS、BOS/BSS、displacement、swing point。

建议目标包名：

- `src/ict_trader/market_structure/`

旧 `pda_engine` 在 M1 中不再作为核心语义存在，最多保留兼容 re-export。

**拥有的模型**

- `SwingPoint`
- `StructureEvent`
- `PDAEvent`
- `FairValueGap`
- `OrderBlock`
- `LiquidityPool`
- `LiquiditySweep`
- `MarketStructureShift`
- `BreakOfStructure`
- `Displacement`

**输入**

- `CandleSeries`
- detector 配置。

**输出**

- 带时间、价格、方向、级别、可信度和失效条件的结构事件。

**不负责**

- 不决定是否交易。
- 不生成 `TradingPlan`。
- 不直接下单。
- 不替 LLM 写 HTF 叙事。

**当前项目对应**

- `src/ict_trader/pda_engine/`
- `src/ict_trader/orderflow_engine/`
- `src/ict_trader/structure_engine/`
- `src/ict_trader/liquidity_engine/`

这些目录当前语义被拆散，M1 应收敛到一个 detector layer，再在内部按 detector 类型分模块。

**M1 动作**

- 把 FVG/OB/structure/liquidity 统一纳入 `market_structure`。
- 输出统一事件协议，供 `MarketStateSnapshot` 聚合。
- 先实现 Unicorn/OTE 需要的最小 detector 集合，不追求完整 ICT 百科化覆盖。

## 5. Market State Context

**责任**

Market State 把多周期 detector 事件聚合成系统当前可消费的市场状态。它是实时程序世界和异步叙事世界之间的接口。

**拥有的模型**

- `MarketStateSnapshot`
- `TimeframeState`
- `OrderflowState`
- `LiquidityMap`
- `StructureMap`

**输入**

- M/W/D/H1/M15/M5/M1 等不同周期的结构事件。
- 最新 candles。

**输出**

- 给 setup、plan、LLM narrative 使用的结构化 snapshot。

**不负责**

- 不做自然语言推理。
- 不决定账户风险。
- 不管理订单和持仓。

**当前项目对应**

- 目前缺少清晰独立边界，相关能力散落在 `bias_engine`、`setup_engine`、`pda_engine` 等目录。

**M1 动作**

- 新增或明确一个 snapshot 聚合层。
- 所有 setup 只消费 snapshot，不直接读取低层 detector 的零散结果。

## 6. Profile & Regime Context

**责任**

weekly profile、daily profile、session state 是 ICT 语境下的周期模板和时段状态；`MarketRegime` 是系统为了量化和调度引入的上层抽象。二者不能混为一谈。

**命名把关**

- `WeeklyProfile`：ICT 周线背景模板，不叫 weekly regime。
- `DailyProfile`：ICT 日内交付模板，不叫 daily regime。
- `SessionState`：Asia/London/NY 等 session 的状态，不叫 session regime。
- `MarketRegime`：系统级市场环境标签，例如 trending、ranging、news-driven、delivery-to-premium/discount 等。

**拥有的模型**

- `WeeklyProfile`
- `DailyProfile`
- `SessionState`
- `MarketRegime`
- `ProfileHypothesis`

**输入**

- `MarketStateSnapshot`
- session calendar
- HTF OHLC
- 重要经济事件，可后置。

**输出**

- 当前市场处于什么 profile 假设下。
- 当前 regime 对 setup 是否友好。
- session 内允许观察或交易的窗口。

**不负责**

- 不独立生成交易。
- 不替代 setup 判断。
- 不直接管理风险。

**当前项目对应**

- `knowledge/concepts/narrative/`
- `knowledge/sops/analysis/`
- `bias_engine` 中的部分偏向逻辑。

**M1 动作**

- 先实现枚举化 profile/state/regime，允许人工或 LLM 写入。
- 不急于建立复杂 regime classifier，避免在主链路未打通前陷入模型泛化问题。

## 7. Narrative Context

**责任**

Narrative 由 LLM 负责，处理主观性强、跨周期、需要解释的 HTF 背景分析。它不是实时 detector，也不是交易执行器。

**拥有的模型**

- `MarketNarrative`
- `DirectionalBias`
- `DrawOnLiquidity`
- `NarrativeConfidence`
- `InvalidationNarrative`

**输入**

- `MarketStateSnapshot`
- `WeeklyProfile`, `DailyProfile`, `SessionState`, `MarketRegime`
- SOP 和知识库。

**输出**

- Week -> Day -> H1 orderflow 叙事。
- 偏向、多空理由、目标流动性、失效条件。
- 给 `TradingPlan` 的结构化结论。

**不负责**

- 不直接识别 tick 级实时信号。
- 不直接下单。
- 不绕过程序 detector。

**当前项目对应**

- `knowledge/`
- `bias_engine/`
- 未来 LLM orchestration。

**M1 动作**

- Narrative 输出必须结构化，不只是一段文字。
- 允许 M1 用人工输入或固定 fixture 模拟 LLM 输出，先打通链路。

## 8. Trading Plan Context

**责任**

Trading Plan 是从“市场背景”到“今天怎么交易”的桥。它把 narrative、profile、regime、risk policy 转换成具体计划。

**拥有的模型**

- `TradingPlan`
- `TradePremise`
- `AllowedSetup`
- `TradingWindow`
- `InvalidationRule`
- `NoTradeCondition`

**输入**

- `MarketNarrative`
- `MarketRegime`
- `Profile` 和 `SessionState`
- risk policy。

**输出**

- 允许观察哪些 setup。
- 什么时间段允许交易。
- 期望 draw on liquidity。
- 不交易条件和失效条件。

**不负责**

- 不识别 FVG/OB。
- 不做订单执行。
- 不复盘单笔交易。

**当前项目对应**

- 当前缺少清晰的 plan 层，容易从 bias 直接跳到 setup。

**M1 动作**

- 新增最小 `TradingPlan` 模型。
- Unicorn/OTE setup 必须先匹配 plan，不能裸跑。

## 9. Setup Context

**责任**

Setup 判断某个交易模式是否在当前市场状态和交易计划下成立。M1 候选是 Unicorn 和 OTE。

**拥有的模型**

- `SetupDefinition`
- `SetupObservation`
- `SetupSignal`
- `SetupDecision`
- `SetupInvalidation`

**输入**

- `MarketStateSnapshot`
- `TradingPlan`
- 相关结构事件。

**输出**

- setup 是否成立。
- setup 成立的证据链。
- setup 的失效条件。

**不负责**

- 不直接计算最终仓位。
- 不代表已经可以下单。
- 不管理成交后的持仓。

**当前项目对应**

- `src/ict_trader/setup_engine/`

**M1 动作**

- 先选 Unicorn 作为第一条主链路更合适，因为它天然依赖 FVG、MSS/displacement、liquidity sweep 等 detector，可以倒逼 detector layer 成型。
- OTE 可作为第二候选，适合验证 retracement、premium/discount、fib zone 和 HTF bias 的一致性。

## 10. Entry Model Context

**责任**

Entry Model 把 setup 判断进一步转成可执行的交易候选。它需要明确入场触发、止损、目标、失效、时间窗口。

**拥有的模型**

- `EntryTrigger`
- `EntryModel`
- `TradeCandidate`
- `StopModel`
- `TargetModel`

**输入**

- `SetupDecision`
- latest candles
- market state
- trading plan。

**输出**

- `TradeCandidate`

**不负责**

- 不代表一定下单。
- 不负责账户级风险许可。

**当前项目对应**

- `src/ict_trader/entry_engine/`

**M1 动作**

- 明确 `Setup` 与 `TradeCandidate` 分离。
- Unicorn M1 只做一种入场模型，先跑通，不做多种 entry variant。

## 11. Risk / Order / Position Contexts

这三个上下文在 M1 可以实现为轻量链路，但语义必须分开。

| Context | 核心问题 | 输入 | 输出 |
| --- | --- | --- | --- |
| Risk | 这笔交易能不能做，做多大 | `TradeCandidate`, account state, risk policy | `RiskDecision`, `PositionSizing` |
| Order | 要向执行层表达什么订单意图 | `TradeCandidate`, `RiskDecision` | `OrderIntent` |
| Position | 成交后这笔交易处于什么生命周期 | `ExecutionReport`, market events | `PositionState`, lifecycle events |

**当前项目对应**

- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- `src/ict_trader/trade_manager/`
- `src/ict_trader/adapters/`

**M1 动作**

- Risk 先实现单笔固定风险百分比、最大亏损、最大并发持仓、禁止交易条件。
- Order 先输出 paper/replay 可消费的 `OrderIntent`。
- Position 先做最小状态机：planned、submitted、open、partial、closed、cancelled、invalidated。

## 12. Review Context

**责任**

Review 不只是记录盈亏，而是回答：这笔交易是否符合 plan，setup 是否有效，执行是否偏离，风险是否合规，后续是否应该调整模型。

**拥有的模型**

- `TradeReview`
- `SetupReview`
- `ExecutionReview`
- `PlanAdherence`
- `Lesson`

**输入**

- `TradingPlan`
- `SetupDecision`
- `TradeCandidate`
- `RiskDecision`
- `OrderIntent`
- `PositionState`
- 实际行情后续发展。

**输出**

- 可检索复盘记录。
- setup 统计。
- 错误归因。

**当前项目对应**

- `knowledge/sops/review/`
- 代码层缺少完整复盘上下文。

**M1 动作**

- 每次 replay 或 paper trade 都生成一条 review skeleton。
- 先覆盖合规性和链路完整性，不急于做复杂绩效归因。

## 13. Workflow / Notification Context

**责任**

Workflow / Notification 是外围编排和人机协同能力，不应进入交易内核。n8n、飞书、Telegram、Discord 等都属于这个上下文。

**n8n 评估**

n8n 对 M1 内核没有决定性效率提升，但对外围流程有价值：

- 交易计划生成后推送给用户确认。
- 重要 setup 触发后发送通知。
- 收盘后自动触发 review。
- 把 LLM narrative、交易记录、复盘材料归档到外部知识库。

M1 建议先不要把 n8n 引入核心链路。更合理的方式是先定义 `WorkflowEvent`，让系统内核只发布事件，后续由 n8n 或其他 bridge 消费。

**当前项目对应**

- `src/ict_trader/scheduler/`
- `src/ict_trader/notification/`

**M1 动作**

- 只定义事件边界，不绑定具体 IM 或 workflow 平台。
- 飞书通信能力暂停，不作为当前 M1 内核依赖。

## 14. 推荐代码分层

建议 M1 后逐步收敛到以下语义结构：

```text
src/ict_trader/
  market_data/
  market_structure/
  market_state/
  profile/
  narrative/
  planning/
  setups/
    unicorn/
    ote/
  entry/
  confluence/
  risk/
  orders/
  execution/
  positions/
  review/
  workflow/
  shared/
```

迁移不需要一次性大改目录。M1 的优先级是先建立新边界和模型，再逐步把旧目录挂接或迁移。

## 15. M1 实施顺序

1. 建立 `market_structure` 事件协议，替代 `pda_engine` 的核心语义。
2. 建立 `MarketStateSnapshot`，承接 detector 输出。
3. 建立 `Profile / Regime / Narrative / TradingPlan` 的结构化模型。
4. 选择 Unicorn 作为第一条 setup 主链路，OTE 作为第二候选。
5. 将 setup 输出转成 `TradeCandidate`。
6. 接入最小 risk/order/position/review。
7. 用 replay 跑通一笔完整交易周期。
8. 再决定是否扩展 OTE、更多 detector、n8n 或 IM 通知。

## 16. 架构验收标准

M1 不是以“目录是否漂亮”验收，而是以业务链路是否自洽验收：

- 任意一笔交易都能追溯到 `MarketNarrative` 和 `TradingPlan`。
- 任意 setup 都能追溯到 detector 输出的客观结构证据。
- 任意订单都来自 `TradeCandidate + RiskDecision`，不能由 detector 直接触发。
- 任意持仓都有生命周期状态和失效条件。
- 任意复盘都能回答是 plan、setup、entry、risk、execution 还是 management 出现偏差。

如果上述问题能被系统回答，才说明 ICT 理论开始被系统化，而不是只做了一组指标或信号检测器。
