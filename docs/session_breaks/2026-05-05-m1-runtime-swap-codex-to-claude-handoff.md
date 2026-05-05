# M1 Runtime Swap (Codex → Claude) Handoff

Date: 2026-05-05
Current time confirmed: 2026-05-05 17:36 CST / 2026-05-05T09:36:55Z

Activity Actor: Main Session Claude (接替 Main Session Codex；`Approved By: User`)

## Current Main

- Baseline before this swap handoff: `955bec5 Close twenty-first-batch closed-bar entry QA`
- 本 handoff 同 commit 落地 `docs/m1/multica_workspace.md` 的 runtime swap 文档与 attribution 调整。

## Why This Handoff Exists

Codex 订阅自 2026-05-12 09:10 起触发 usage limit（daemon log `WRN codex error notification ... You've hit your usage limit. Upgrade to Plus to continue using Codex`），Codex runtime 不再可用。User 在 2026-05-05 决定改由 Claude runtime 接管 M1 实施 / 治理 / QA / planning / market-structure 5 个 Agent，并在 Multica + 仓库文档同步登记主会话身份切换。本 handoff 记录这次切换的事实、验证与边界。

## What Changed

### Multica 侧（runtime + attribution metadata，未改 instructions）

- 5 个 M1 Agent 的 `runtime_id` 从 `ec63e8a3-4855-4115-9d72-2ec636f5ddae` (Codex) 切到 `b162d63e-d274-4448-8564-0088361eea4a` (Claude)：
  - `ict-architecture-lead` (`f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5`)
  - `ict-market-structure` (`b4672bd7-20ca-4251-a7ed-b4b60b1dc994`)
  - `ict-trading-flow` (`6a4997d6-d199-4e83-8224-03400c09467d`)
  - `ict-qa-replay` (`ce66be18-6280-4ff3-bce5-522892381f8e`)
  - `ict-planning` (`f10e37a6-24d2-402d-980e-c164a5cd9d39`)
- Agent 实例 ID、`instructions`、`description`、`max_concurrent_tasks=1` 全部未改动；只切 runtime 绑定。
- 操作前快照保存在 `/tmp/multica_agent_backup_20260505/<agent-id>.json`（5 份完整 JSON），便于回滚。
- Multica daemon 在 17:32 CST 重启一次以刷新 `exec.LookPath` cache（首跑失败 error `claude executable not found in $PATH`，根因是 daemon May 2 启动时 `claude` 二进制尚未 install；restart 后正常）。

### 仓库侧（`docs/m1/multica_workspace.md`）

- **Section 3 Runtime**：active 改为 `Claude (DESKTOP-RPUJLRL)` (`b162d63e-...`)；原 Codex runtime 标"已停用 / 保留 ID 以便回溯"。
- **Section 3.1 Runtime Swap Log**（新增）：完整切换记录，含时间、操作、责任主体、备份路径、smoke test 待办标记。
- **Section 6 Assignment Gate** 三处 forward-looking 规则：`Main Session Codex` → `Main Session Claude（自 2026-05-05 起接替 Main Session Codex）`。8 处历史叙事保留不动。
- **Section 6.1 Activity Attribution**：增加 `Main Session Claude` actor，原 `Main Session Codex` 标"用于 2026-05-05 之前历史活动"；执行 Agent 列表补 `ict-planning`。

## Verification

INN-118 smoke 任务（`b21ec989-6fd7-407a-ac61-09f081084fce`）派给 `ict-architecture-lead`，2026-05-05 17:32:52 → 17:34:17 完成，1m22s，11 tool call，read-only：

- ✅ Active runtime = Claude，model `claude-opus-4-7[1m]`，harness 自描述 "Claude Agent SDK"，环境无 Codex 字样。
- ✅ Section 3 / 3.1 swap log 时间戳 (`2026-05-05 17:13 CST / 09:13:39Z`) 与本次 update 一致。
- ✅ Agent instructions 与治理身份一致（中文沟通、英文术语、Runtime Coordination Rules 2026-05-03 在册）。
- ✅ 任务期间未触碰任何文件、未创建 branch、未改动 issue / CCR / autopilot；仅做标准工作流的 status 切换 + 一条 comment。
- ✅ Agent 注意到 working tree 中未提交的 `M docs/m1/multica_workspace.md`（Main Session Claude 待 commit 的内容），正确未触碰。

INN-118 已切 `done`，archived 入 in-flight 链路。

## Boundaries

- 本次只做 runtime 绑定切换 + 文档登记，**未改任何 detector / contract / setup / risk / order / execution / position / review 代码**。
- M1 主链路、bounded context 边界、CCR-0000 ~ CCR-0003 (Accepted) / CCR-0004 (Proposed) 状态均未变。
- Decision #21 / #25 / #26 / #27 + ADR-001 ~ ADR-007 全部继续生效，未做任何调整。
- 真实 external LLM、live / network market data、TV paper broker、Tradovate、live broker、token、secret、broker account、交易权限和真实订单仍未授权。
- Smoke 验证只覆盖 `ict-architecture-lead`（read-only governance role）。其余 4 个 Agent (`ict-market-structure` / `ict-trading-flow` / `ict-qa-replay` / `ict-planning`) 在 Claude runtime 上跑首个真实任务时仍需关注 instructions 的 codex-era 假设是否需要小调整。

## Known Limitations

1. `docs/m1/architecture_lead_memory.md` 与项目其他 codex-era memory pack 文档仍保留 Codex 身份引用（如 `Main Session Codex`）。这些是历史叙事，不影响新会话工作；如需更新统一指向 `Main Session Claude`，应作为独立 chore PR 单独走。
2. `docs/m1/multica_workspace.md` Section 4 Agents 表少 `ict-planning` 行（codex 时代遗留欠账，未在本次 swap commit 中补，避免本 commit scope 混乱）。下一次 chore commit 可补。
3. Multica daemon `exec.LookPath` 对新装的二进制不会动态 reload，需要 daemon restart。这是 multica 0.2.19 行为；后续若新增 runtime / 重装 CLI 工具，记得 `multica daemon restart`。

## Next Recommended Step

1. Main Session Claude 启动第二十二批 planning：创建 `INN-119 [M1][LEAD] 收口第二十一批并规划第二十二批 work orders`，assign 给 `ict-architecture-lead`，请其起草候选 work orders。
2. Lead 起草后由 Main Session Claude review，再由 User 裁决业务方向，最后单独创建执行 issue。
3. 第二十二批方向候选（待 Lead + User 确认）：
   - **A. CCR-0004 落地**：instrument registry / session calendar / rollover / tick-size production contract（目前 `Proposed`，阻塞多品种 detector 扩展）
   - **B. 数据层补齐**：INN-116 盘点的 MNQ / MES / MYM / GC / MGC / SI / SIL / CL / MCL 缺失 raw M1 文件
   - **C. recorded-live adapter 设计**：第二十一批的 closed-bar bridge 已经为 future recorded-live / realtime adapter 准备好接入边界；下一步可设计 recorded-live adapter 的 acceptance gate
   - 默认推 A（解锁多品种 + 满足下游所有 detector 对 contract-facing tick_size/gap_classification 的依赖）

## Cross-session handoff rules (per project bracket)

仍按 `HANDOFF.md` 永久铁律执行：commit before pause / 4h boundary、TaskCreate in-flight state mirror 到 HANDOFF.md "Open loop items"、pause 时 HANDOFF.md "Current state" 顶必含"下一步:<具体动作>"。本次 swap 期间无中断 / 无 4h 边界跨越，但仍记录留痕。
