# Multica Workspace Registry

Date: 2026-05-01

## 1. Workspace

Multica workspace:

- Name: `InnerCircleTrader`
- Workspace ID: `2664b714-7d27-40d3-8997-6461279ece3d`

## 2. Project

M1 project:

- Title: `ICT M1 垂直切片`
- Project ID: `0c135ed8-8d2c-459e-a572-a1a4d95344f5`
- Status: `planned`

Project purpose:

```text
围绕 Unicorn setup 打通 Market Data -> Market Structure -> Market State -> Narrative/Plan -> Setup -> Entry -> Risk -> Order -> Position -> Review 的最小闭环。
```

## 3. Runtime

当前可用的 M1 执行 runtime：

- Runtime: `Codex (DESKTOP-RPUJLRL)`
- Runtime ID: `ec63e8a3-4855-4115-9d72-2ec636f5ddae`
- Provider: `codex`
- Mode: `local`
- Status: `online`

说明：

- 旧 Agent `Orion` 已归档，不再复用。
- 新 M1 Agent 全部绑定到新的 `codex` runtime。
- 每个 Agent 的 `max_concurrent_tasks` 设置为 `1`。

## 4. Agents

| Agent | ID | Scope |
| --- | --- | --- |
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | 架构治理、领域边界、contract、work order、ADR、CCR、issue 收口记录 |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | detector layer、结构事件、PDA/liquidity/MSS/BOS/displacement、snapshot 输入 |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | setup、entry、trade candidate、risk、order、position 最小闭环 |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | fixture、replay 验收、回归测试、失败定位 |

## 5. Initial Issues

| Identifier | Issue ID | Title | Intended Owner |
| --- | --- | --- | --- |
| `INN-16` | `52a0ac75-8768-4083-8ef5-d854ff15fd49` | `[M1][LEAD] 架构 Lead 工作台账与决策同步` | Architecture Lead / `ict-architecture-lead` |
| `INN-15` | `7a21fc17-8472-4130-ad7b-ecb6bbc9663a` | `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot` | Architecture Lead + `ict-market-structure` |
| `INN-11` | `76c02658-af76-47bc-a747-368034121b40` | `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义` | `ict-market-structure` |
| `INN-14` | `a0b3e618-1964-4777-8a00-acd6e4b7db3b` | `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路` | `ict-trading-flow` |
| `INN-13` | `0043a5b3-a9a2-426a-bcbb-c1b43695bc60` | `[M1][REPLAY] 创建 Unicorn replay 验收场景` | `ict-qa-replay` |
| `INN-12` | `9acde7ae-3fe9-45dc-9f80-9ab16731a0b0` | `[M1][CCR] 管理 Contract Change Request 队列` | Architecture Lead |

## 6. Assignment Gate

暂不自动分配实现类 issue 给 Agent，直到以下条件满足：

- 代码仓库能被 Multica 执行环境稳定访问。
- `docs/m1/contracts.md` 初版已创建并通过主架构师 review。
- `docs/m1/work_orders.md` 初版已创建并通过主架构师 review。
- 每个 Agent 的文件范围和禁止事项明确。

原因：

- Multica Agent 被分配 issue 后会自动开始执行。
- 早期 daemon 日志显示执行环境曾出现 `repos_available=0`，后续已通过 GitHub remote 降低该风险。
- 在 repo 访问方式确认前启动 Agent，容易生成没有代码上下文的执行记录。

例外：

- `ict-architecture-lead` 可以先被用于只读梳理、work order 起草和台账记录。
- 但它不是当前主会话本身，只是通过 `docs/m1/architecture_lead_memory.md` 移植了显式上下文的分身。

## 6.1 Branch Rules

当前 M1 不直接在 `main` 开发。每个 issue 使用独立分支：

```text
m1-inn-15-contracts
m1-inn-11-market-structure
m1-inn-14-unicorn-flow
m1-inn-13-replay
m1-inn-12-ccr
```

如果 Git ref namespace 明确支持目录型分支，可使用 `m1/inn-15-contracts` 形式。当前本地执行分支使用 hyphen form，便于 CLI 和 Multica issue ID 对齐。

## 7. Repository Access

当前本地项目路径：

```text
/home/patrick/InnerCircleTrader/ict-trading-system
```

当前状态：

- 项目是本地 git repo。
- 已新建 GitHub private remote：
  - Web URL: `https://github.com/patrick369-ai/ict-trading-system`
  - Git URL: `https://github.com/patrick369-ai/ict-trading-system.git`
- 本地 `main` 已跟踪 `origin/main`。
- Multica workspace 已绑定 repo：
  - URL: `https://github.com/patrick369-ai/ict-trading-system.git`
  - Description: `ICT Trading System repository for M1 vertical slice`
- Multica CLI 当前只暴露 `repo checkout <url>`，未看到 CLI 级 `repo add`。本次通过 workspace API 写入 `repos` 字段完成绑定。

待决策：

- 验证 Agent task 内 `multica repo checkout https://github.com/patrick369-ai/ict-trading-system.git` 可以成功创建 worktree。

建议优先级：

1. 优先让 Multica 使用 remote repo checkout。
2. 不建议让 Agent 长期直接改共享工作区，除非只做探索或只读分析。

## 8. Operational Rule

Multica 是任务和执行平台；仓库文档是领域事实来源。所有重要结论必须回写到 `docs/m1/`，不能只存在于 Multica issue 评论中。

## 9. Communication Language

M1 研发协作默认使用中文：

- Agent 角色说明使用中文。
- issue 描述和评论使用中文。
- 进度、blocker、review 结论使用中文。
- 专业术语、代码类型、文件路径、命令、领域对象名保留英文。

示例：

```text
中文表达：当前 `LiquiditySweep` 缺少 `confirmed_at`，导致 `SetupDecision` 无法区分候选状态和确认状态。
不要表达：I think sweep is good enough for setup.
```
