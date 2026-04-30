# Session Break: M1 Architecture Before Feishu Channel

Date: 2026-05-01

## 1. Session 边界

本存档记录飞书通信渠道讨论之前已经形成的 M1 架构共识。之后关于飞书、IM、n8n 或 workflow 的讨论，应视为外围协同能力，不改变当前 M1 交易内核的优先级。

用户明确表示不希望复用既有 `claude-to-im` skill 路径。因此当前 session break 的结论是：暂停飞书桥接，不把 IM 通道作为 M1 内核前置依赖。

## 2. 产品目标

项目目标是将 ICT 理论系统化，形成可落地的个人量化交易系统。系统既要尊重 ICT 的主观叙事和多周期推演，也要通过程序化检测、结构化计划、风控、订单、持仓和复盘完成可执行闭环。

M1 不追求一次性覆盖所有 ICT 概念，而是先围绕一个 setup 跑通完整交易周期。

候选 setup：

- Unicorn：M1 第一候选。
- OTE：M1 第二候选。

## 3. 核心分工原则

- LLM 负责主观叙事逻辑，包括 HTF 背景、Week -> Day -> H1 orderflow、偏向、draw on liquidity 和失效叙事。
- 程序负责客观实时检测，包括 FVG、OB、MSS、BOS/BSS、liquidity sweep、displacement、swing 等结构事件。
- Profile、Regime、Narrative、TradingPlan 是 setup 之前的上游业务语义，不能从 detector 直接跳到下单。
- Setup、Entry Model、TradeCandidate 必须拆开建模。
- Risk、Order、Position、Review 必须进入主链路，即使 M1 只做最小实现。

## 4. 关键命名决策

- `WeeklyProfile`：周线 ICT profile，不叫 weekly regime。
- `DailyProfile`：日内 ICT profile，不叫 daily regime。
- `SessionState`：交易时段状态，不叫 session regime。
- `MarketRegime`：系统级市场环境抽象。
- `MarketNarrative`：LLM 输出的结构化市场叙事。
- `TradingPlan`：从背景推演到可交易计划的业务承接层。
- `Setup`：交易模式成立判断。
- `TradeCandidate`：可提交给风控和订单层的交易候选。
- `Market Structure Detector Layer`：M1 替代 `pda_engine` 的核心检测层。

## 5. 已产生文档

- `docs/domain_dictionary.md`：领域语言字典，统一核心概念语义。
- `docs/bounded_contexts.md`：限界上下文、责任边界、输入输出和 M1 改造动作。
- `研究报告.md`：项目现状、核心目的、进展、架构与业务建模问题、M1 改造建议。

## 6. M1 主链路

```text
Market Data
  -> Market Structure Detector Layer
  -> Market State Snapshot
  -> WeeklyProfile / DailyProfile / SessionState / MarketRegime
  -> MarketNarrative
  -> TradingPlan
  -> Unicorn or OTE Setup
  -> TradeCandidate
  -> Confluence
  -> RiskDecision
  -> OrderIntent
  -> PositionState
  -> TradeReview
```

## 7. 对当前项目的判断

当前项目已经具备概念库、SOP、部分 detector、setup、entry、risk、adapter 和测试基础，但职责糅杂较重。主要问题不是“缺代码”，而是领域边界、主链路和业务语义尚未被稳定下来。

尤其需要纠偏的是：

- `pda_engine` 命名过窄且容易误导，应在 M1 被 `market_structure` 替代。
- `scenario` 这类泛化命名不够贴合 ICT 语境，profile/state/regime/narrative/plan 应分开。
- setup 不能直接等同于交易信号。
- detector 不能直接驱动 order。
- LLM narrative 不能混入实时检测层。

## 8. 下一轮研发组织建议

下一轮不建议继续只让一个 CC Agent 包揽所有工作。建议建立小型研发小组，但人数不要多，先保持 4 个角色即可：

- 架构 / 领域 Lead：负责边界、命名、模型、主链路、验收口径。
- Market Structure Agent：负责 detector layer、事件协议、snapshot 输入。
- Trading Flow Agent：负责 setup、entry、risk、order、position 的端到端链路。
- QA / Replay Agent：负责测试、fixture、replay、验收案例和回归保护。

LLM narrative、n8n、飞书、通知等先不单独设 Agent，除非进入具体实现阶段。M1 的核心是先跑通交易闭环，而不是扩大协同工具链。

## 9. 下一轮建议入口

下一轮应从 `docs/bounded_contexts.md` 和 `docs/domain_dictionary.md` 出发，先完成代码级迁移方案：

1. 盘点旧目录到新 bounded context 的映射。
2. 确认 M1 文件级改造范围。
3. 定义 `MarketStructureEvent` 和 `MarketStateSnapshot`。
4. 选择 Unicorn 的最小可运行规则。
5. 写 replay 验收路径。

只有这五件事明确后，再分配 Agent 进入实现。
