# Session Break: Multica Team Setup

Date: 2026-05-01

## 1. 本节点范围

本节点记录 M1 研发协作空间的搭建结果，包括 GitHub remote、Multica project、执行 Agent、Architecture Lead 分身、issue、中文沟通规范和分支治理原则。

## 2. GitHub Remote

项目本地原本是 git repo，但没有 remote。历史 `HANDOFF.md` 中也记录过：

```text
No git remote: 本项目无 GitHub origin; L3 灾备走 tarball
```

本节点已新建 GitHub private repo：

```text
https://github.com/patrick369-ai/ict-trading-system
```

Git remote：

```text
origin  https://github.com/patrick369-ai/ict-trading-system.git
```

当前状态：

- `main` 已跟踪 `origin/main`
- 本地与远程同步
- 最新已推送 commit：`2b5018d docs: register architecture lead shadow agent`

## 3. Multica Workspace

Workspace：

- Name: `InnerCircleTrader`
- Workspace ID: `2664b714-7d27-40d3-8997-6461279ece3d`

Project：

- Title: `ICT M1 垂直切片`
- Project ID: `0c135ed8-8d2c-459e-a572-a1a4d95344f5`

Runtime：

- Runtime: `Codex (DESKTOP-RPUJLRL)`
- Runtime ID: `ec63e8a3-4855-4115-9d72-2ec636f5ddae`

## 4. Agents

已归档旧 Agent：

- `Orion`

已创建新的 M1 Agents：

| Agent | ID | 职责 |
| --- | --- | --- |
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | 架构治理、领域边界、contract、work order、ADR、CCR、issue 收口 |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | detector layer、结构事件、PDA/liquidity/MSS/BOS/displacement、snapshot 输入 |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | setup、entry、candidate、risk、order、position 最小闭环 |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | fixture、replay 验收、回归测试、失败定位 |

说明：

- `ict-architecture-lead` 是主架构师的显式上下文分身，不是当前主会话本身。
- 它的记忆来自 `docs/m1/architecture_lead_memory.md`、repo 文档和 Multica issue/comment。
- 最终架构裁决仍由 Patrick 和当前主架构师确认。

## 5. Issues

当前初始 issues：

| Identifier | Issue ID | Title |
| --- | --- | --- |
| `INN-16` | `52a0ac75-8768-4083-8ef5-d854ff15fd49` | `[M1][LEAD] 架构 Lead 工作台账与决策同步` |
| `INN-15` | `7a21fc17-8472-4130-ad7b-ecb6bbc9663a` | `[M1][CONTRACT] 定义 MarketStructureEvent 与 MarketStateSnapshot` |
| `INN-11` | `76c02658-af76-47bc-a747-368034121b40` | `[M1][STRUCTURE] 用 market_structure 替代 pda_engine 语义` |
| `INN-14` | `a0b3e618-1964-4777-8a00-acd6e4b7db3b` | `[M1][FLOW] 打通 Unicorn 从 SetupDecision 到 OrderIntent 的交易链路` |
| `INN-13` | `0043a5b3-a9a2-426a-bcbb-c1b43695bc60` | `[M1][REPLAY] 创建 Unicorn replay 验收场景` |
| `INN-12` | `9acde7ae-3fe9-45dc-9f80-9ab16731a0b0` | `[M1][CCR] 管理 Contract Change Request 队列` |

## 6. 沟通规范

M1 研发协作默认使用中文：

- issue 标题和描述使用中文。
- issue comment 使用中文。
- Agent 状态汇报、blocker、review 结论使用中文。
- 专业术语、类型名、文件路径、命令、代码符号保留英文。

示例：

```text
当前 `LiquiditySweep` 缺少 `confirmed_at`，导致 `SetupDecision` 无法区分候选状态和确认状态。
```

## 7. 分支治理

原则：

- `main` 是稳定集成分支。
- Agent 不直接在 `main` 上开发。
- 每个 issue 使用独立分支。
- Agent 只在自己的分支提交。
- 主架构师 review 后再合并回 `main`。

推荐分支：

```text
m1/inn-16-lead-worklog
m1/inn-15-contracts
m1/inn-11-market-structure
m1/inn-14-unicorn-flow
m1/inn-13-replay
m1/inn-12-ccr
```

标准流程：

```bash
git checkout main
git pull origin main
git checkout -b m1/inn-xx-topic
# develop / test / commit
git push -u origin m1/inn-xx-topic
```

## 8. 当前 Gate

当前仍不建议立刻分配实现 issue 给执行 Agent，原因是 contract 和 work order 还未落地。

下一步应先完成：

1. `docs/m1/contracts.md`
2. `docs/m1/work_orders.md`
3. `docs/m1/contract_change_requests.md`
4. 第一个 issue 的分支策略和验收命令

完成后再把 `INN-15` 分配给合适角色。

## 9. 已推送文档

本节点相关文档：

- `docs/m1/agent_collaboration_model.md`
- `docs/m1/multica_workspace.md`
- `docs/m1/architecture_lead_memory.md`
- `docs/session_breaks/2026-05-01-multica-team-setup.md`

## 10. 下轮讨论入口

下轮可以进入：

- M1 contract 具体设计。
- work order 拆解。
- 分支和 PR 规范。
- 是否先由 `ict-architecture-lead` 起草 contracts/work_orders。
- 是否由当前主架构师先完成第一版 contract，再让 Agent review。
