# M1 Agent Collaboration Model

## 1. 目的

本文定义 ICT Trading System 在 M1 阶段如何使用 Multica 组织研发协作。目标不是扩大 Agent 数量，而是把“一个 Agent 职责糅杂推进”的模式，纠偏为小团队、强边界、可验收的工程实施方式。

Multica 在这里承担研发协作控制台的职责：

- 分配任务。
- 跟踪状态。
- 记录讨论。
- 暴露 blocker。
- 保存执行历史。
- 触发本地 coding agent 执行。

仓库文档仍然是领域和架构的事实来源：

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`
- `docs/m1/agent_collaboration_model.md`
- 后续的 `docs/m1/contracts.md`
- 后续的 `docs/m1/acceptance_scenarios.md`
- 后续的 ADR 和 Contract Change Request 记录。

## 2. 基本原则

### 2.0 默认沟通语言

M1 研发小组默认使用中文沟通，包括：

- Multica issue 标题和描述。
- issue 评论。
- Agent 状态汇报。
- blocker 说明。
- Contract Change Request。
- Review 结论。

专业术语、领域对象、代码符号、类型名、目录名和测试命令保留英文，例如 `MarketStructureEvent`、`MarketStateSnapshot`、`TradingPlan`、`TradeCandidate`、`OrderIntent`。

原则是：业务解释、协作过程、决策理由用中文；代码契约和专业名词保持英文一致性。

### 2.1 Multica 是协作平台，不是架构来源

Multica issue 可以承载任务、评论和执行状态，但不能作为领域语义的最终来源。任何影响领域语言、边界、接口契约、验收标准的结论，都必须回写到仓库文档。

### 2.2 Agent 不能自由改领域模型

Agent 可以在自己的任务范围内实现代码，但不能自行修改以下内容：

- bounded context 的职责边界。
- 核心领域命名。
- 跨模块接口契约。
- M1 主链路顺序。
- setup 与 trade candidate 的语义关系。
- detector 与 order 之间的隔离原则。

如确实需要修改，必须提交 Contract Change Request。

### 2.3 沟通必须围绕目标物

Agent 之间不做空口讨论，只围绕可检查、可版本化、可验收的目标物沟通。

允许的沟通目标物包括：

- 接口契约。
- 领域模型。
- replay fixture。
- acceptance scenario。
- 测试失败。
- blocker。
- Contract Change Request。
- ADR。

不接受的沟通方式：

- “我感觉这里可以交易。”
- “这个结构看起来不错。”
- “我先按自己的理解做。”
- “以后再补字段。”

必须转换为对象化表达：

- 哪个模型字段不够。
- 哪个状态不可判定。
- 哪个 fixture 不能复现。
- 哪个 acceptance scenario 失败。
- 哪个 contract 需要变更。

### 2.4 Multica 活动归因

新建 Multica issue、issue comment、session break、work order 或状态恢复记录时，必须把活动创建方写清楚，不使用用户个人名称作为自动化活动作者。

允许的活动创建方只有以下几类：

- `Activity Actor: Main Session Codex`：当前主会话在做编排、review、merge、归档、状态同步或代写工作单。
- `Activity Actor: ict-architecture-lead`：Multica 架构 Lead 分身产出的治理、work order、CCR、ADR 或台账活动。
- `Activity Actor: ict-market-structure`、`ict-trading-flow`、`ict-qa-replay`：对应执行 Agent 的交付、blocker 或测试结果活动。
- `Approved By: User`：只用于记录用户明确批准、业务裁决或方向选择；不能替代 `Activity Actor`。

活动记录中不要写成“用户创建”“Patrick 创建”或“Patrick / 主架构师创建”。如果主会话根据用户指令代为创建 issue 或评论，应写成：

```text
Activity Actor: Main Session Codex
Approved By: User
```

如果 `ict-architecture-lead` 自己在 Multica 内生成 Lead 台账或 work order，应写成：

```text
Activity Actor: ict-architecture-lead
```

## 3. M1 研发小组

M1 阶段建议只使用三个执行 Agent，加上一个架构 Lead。人数不宜更多。

| 角色 | 建议 Multica Agent / Assignee | 核心职责 | 不负责 |
| --- | --- | --- | --- |
| Main Session Architecture / Domain Lead | `Main Session Codex` | 领域边界、命名、主链路、契约裁决整理、集成验收、PR review / merge | 不直接承包所有实现 |
| Architecture Lead Shadow | `ict-architecture-lead` | Multica 内的架构治理分身，维护 contract、work order、ADR、CCR、issue 台账 | 不替代用户业务裁决和主会话集成职责 |
| Market Structure Agent | `ict-market-structure` | detector layer、结构事件、PDA/liquidity/MSS/BOS 输出、snapshot 输入 | 不生成交易计划，不下单 |
| Trading Flow Agent | `ict-trading-flow` | setup、entry、trade candidate、risk、order、position 最小闭环 | 不定义 detector 语义，不绕过 risk |
| QA / Replay Agent | `ict-qa-replay` | fixture、replay、端到端验收、回归测试 | 不改变领域模型，不替业务决策 |

LLM narrative、n8n、飞书、通知、外部知识库暂不单独设 Agent。它们属于外围协同能力，等待 M1 主链路稳定后再拆分。

`ict-architecture-lead` 是主会话架构上下文在 Multica 内的显式分身，不是当前主会话本身。它的记忆来源是 `docs/m1/architecture_lead_memory.md`、仓库文档和 Multica issue/comment。最终业务方向由用户裁决，集成与合并由 `Main Session Codex` 负责确认。

## 4. 协作目标物

### 4.1 领域事实目标物

| 文件 | 作用 |
| --- | --- |
| `docs/domain_dictionary.md` | 统一领域语言，定义概念含义 |
| `docs/bounded_contexts.md` | 定义上下文边界、责任、输入输出 |
| `docs/m1/agent_collaboration_model.md` | 定义 Agent 协作规则 |

### 4.2 即将补齐的执行目标物

| 文件 | 作用 |
| --- | --- |
| `docs/m1/contracts.md` | 定义跨上下文接口契约 |
| `docs/m1/work_orders.md` | 定义 M1 任务拆分、Owner、范围和验收 |
| `docs/m1/acceptance_scenarios.md` | 定义 replay 验收场景 |
| `docs/m1/contract_change_requests.md` | 记录契约变更请求 |
| `docs/m1/adr/` | 记录关键架构决策 |

### 4.3 代码级目标物

M1 的核心接口对象：

- `MarketStructureEvent`
- `PDAEvent`
- `LiquidityEvent`
- `MarketStateSnapshot`
- `WeeklyProfile`
- `DailyProfile`
- `SessionState`
- `MarketRegime`
- `MarketNarrative`
- `TradingPlan`
- `SetupDecision`
- `TradeCandidate`
- `ConfluenceScore`
- `RiskDecision`
- `OrderIntent`
- `PositionState`
- `TradeReview`

Agent 之间真正交流的是这些对象的语义、字段、状态和测试表现。

## 5. Multica Project 设计

建议建立一个 Multica project：

```text
ICT M1 垂直切片
```

项目目标：

```text
围绕 Unicorn setup 打通从历史行情 / replay 到 market structure、market state、narrative/plan、setup、entry、risk、order、position、review 的最小闭环，并保留 OTE 作为第二候选扩展点。
```

项目验收口径：

- 能在 replay 环境中复现一笔完整 Unicorn trade lifecycle。
- 每一笔交易能追溯到 `TradingPlan`。
- 每一个 setup decision 能追溯到 detector 输出。
- 每一个 order intent 都来自 `TradeCandidate + RiskDecision`。
- 每一次 replay 都能生成 review skeleton。

## 6. 初始 Issue 列表

### 6.1 `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot`

Owner：Architecture Lead + Market Structure Agent

目标：

- 定义 detector layer 对外事件协议。
- 定义 `MarketStateSnapshot` 的最小字段。
- 明确 confirmed/candidate/invalidated 等状态语义。

输入：

- `docs/domain_dictionary.md`
- `docs/bounded_contexts.md`

输出：

- `docs/m1/contracts.md`
- 初始代码模型或迁移计划。

验收：

- Trading Flow 不需要读取低层 detector 私有结构。
- QA 可以基于 snapshot 写 replay 断言。

### 6.2 `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义`

Owner：Market Structure Agent

目标：

- 将旧 `pda_engine` 的核心语义迁移到 `market_structure`。
- 建立 FVG、OB、liquidity sweep、MSS/BOS/BSS、displacement 的统一事件输出。
- 保留必要兼容层，但不再把 `pda_engine` 作为 M1 核心命名。

允许范围：

- `src/ict_trader/market_structure/`
- 必要的兼容 re-export。
- 对应 tests。

禁止事项：

- 不实现 setup。
- 不生成 order。
- 不调用 LLM。

验收：

- detector 输出统一事件协议。
- 单元测试覆盖关键结构事件。

### 6.3 `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路`

Owner：Trading Flow Agent

目标：

- 基于 `MarketStateSnapshot` 和 `TradingPlan` 判断 Unicorn setup。
- 输出 `SetupDecision`。
- 生成 `TradeCandidate`。
- 通过最小 risk policy 生成 `RiskDecision`。
- 生成 `OrderIntent`。

允许范围：

- `src/ict_trader/setup_engine/` 或未来 `src/ict_trader/setups/`
- `src/ict_trader/entry_engine/`
- `src/ict_trader/risk_engine/`
- `src/ict_trader/order_engine/`
- 对应 tests。

禁止事项：

- 不直接读取 detector 私有数据。
- 不绕过 `TradingPlan`。
- 不绕过 `RiskDecision` 直接产生订单。

验收：

- 给定 fixture snapshot 和 trading plan，能稳定生成或拒绝 trade candidate。
- 风控拒绝时不得生成可提交订单。

### 6.4 `[M1][REPLAY] 创建 Unicorn replay 验收场景`

Owner：QA / Replay Agent

目标：

- 构造或选择一段行情 fixture。
- 覆盖 detector -> snapshot -> setup -> candidate -> risk -> order -> position -> review。
- 建立 M1 端到端验收测试。

允许范围：

- `tests/`
- `fixtures/` 或项目现有测试数据目录。
- replay 相关工具。

禁止事项：

- 不修改领域命名。
- 不为通过测试而改变业务语义。

验收：

- 一条命令可以跑通 M1 replay 验收。
- 失败时能定位断在 detector、snapshot、setup、risk、order、position 还是 review。

### 6.5 `[M1][CCR] 管理 Contract Change Request 队列`

Owner：Architecture Lead

目标：

- 所有跨上下文变更都先进入 CCR。
- 由架构 Lead 裁决是否接受。
- 接受后更新 `contracts.md`、必要 ADR 和相关 issue。

验收：

- 没有 Agent 直接私改跨模块 contract。
- 重要变更有记录、有理由、有影响范围。

## 7. Issue 模板

每个 Multica issue 必须包含以下结构：

```markdown
## 目标

本 issue 要改变或交付的具体目标物。

## 输入

- 相关文档
- 相关代码
- 相关 fixture

## 负责范围

允许修改的目录或文件。

## 不负责范围

明确禁止修改或不处理的内容。

## 交付物

- 代码
- 文档
- 测试
- 迁移说明

## 验收标准

- 可执行命令
- 业务验收条件
- 不变量

## 契约变更

是否允许提出 contract change request；默认不允许直接修改 contract。
```

## 8. Contract Change Request 模板

```markdown
## 请求

需要修改哪个 contract。

## 原因

为什么当前 contract 不足。

## 影响范围

影响哪些 bounded context。

## 建议变更

新增、修改或删除哪些字段 / 状态 / 语义。

## 兼容性

是否破坏已有调用方。

## 测试

需要新增或调整哪些测试。

## 决策

Accepted / Rejected / Deferred。
```

## 9. 状态流

Multica issue 使用以下状态：

```text
backlog -> todo -> in_progress -> blocked -> in_review -> done
```

状态含义：

- `backlog`：已记录，未进入 M1 当前执行。
- `todo`：M1 当前准备执行。
- `in_progress`：Agent 正在执行。
- `blocked`：缺少契约、数据、权限或用户决策。
- `in_review`：Agent 已交付，等待架构 Lead 审核。
- `done`：已通过验收并回写必要文档。

## 10. 并发规则

为了降低冲突，M1 初期最多允许两个实现 Agent 并行：

- Market Structure Agent 可以先行定义 detector 输出。
- QA / Replay Agent 可以并行准备 fixture 和验收框架。
- Trading Flow Agent 必须等 `MarketStateSnapshot` 初版稳定后再大规模实现。

禁止多个 Agent 同时修改同一文件或同一 contract。

## 11. 集成规则

所有 Agent 产出进入 review 后，由架构 Lead 做四类检查：

- 领域语义检查：是否符合 `domain_dictionary.md`。
- 边界检查：是否符合 `bounded_contexts.md`。
- 契约检查：是否符合 `contracts.md`。
- 验收检查：是否能通过 M1 replay 或相关单元测试。

没有通过这四类检查的工作不能进入 `done`。

## 12. 当前启动顺序

建议按以下顺序启用 Multica：

1. 建立 Project：`ICT M1 垂直切片`。
2. 创建三个执行 Agent：`ict-market-structure`、`ict-trading-flow`、`ict-qa-replay`。
3. 创建初始五个 issue。
4. 先把 `[M1][CONTRACT]` 置为 `todo` 或 `in_progress`。
5. 暂不让多个 Agent 同时执行代码改造，先完成 contract 和 replay 场景骨架。

这能保证 Multica 放大的是执行力，而不是放大混乱。
