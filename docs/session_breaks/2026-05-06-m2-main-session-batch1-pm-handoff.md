# M2 Main Session PM batch1 — handoff (P0 + 叙事 P1 排序 + dispatch kickoff + broker research agent setup)

- Activity Actor: `Main Session Claude`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST;ProjectX 调研 + 新增 broker-research agent 通过 2026-05-06 17:35 CST;session_break 框架纠偏 2026-05-06 17:38 CST)
- Dispatched by: Main Session Claude (本人)
- Current task time: 2026-05-06 17:38:33 CST / `2026-05-06T17:38:33+08:00`
- Issue: 多 issue 并发推进 (本 handoff 是 PM 维度合集,不绑单 issue)
- Branch: `m2-main-session-batch1-pm-handoff`
- Output: 本 handoff doc
- Status: in-flight 跟踪文档 — 4 stream 满载,等 poller 终态通知

---

## 1. Self-question (Main Session 必须先答)

### Q1 — 我是 PM 主控,这次 session 没擅自越权写 src/ 代码吧?

**答**:守住了。本 session 我只做:
- multica issue dispatch (`issue create` / `issue status todo` / `issue rerun`)
- spec PR review (gh pr view / 拉文件读)
- spec PR merge (gh pr merge --squash)
- 创建新 agent (`agent create` for `ict-broker-research`)
- 写本 handoff doc

**没**写过任何 `src/` 文件。code 全部由 trading-flow / market-structure 在 multica 执行;spec 全部由 architecture-lead 在 multica 执行。

### Q2 — session_break 框架我搞错了一次,纠正了么?

**答**:纠正了。Patrick 17:35 CST 指出我把 session_state 写到 sandbox `/home/patrick/cc_takeover/SESSION_STATE.md` 是错的——应该 follow codex 框架,写到 repo `docs/session_breaks/YYYY-MM-DD-<topic>-handoff.md`。

处理:
- ✅ `rm /home/patrick/cc_takeover/SESSION_STATE.md` (清理 sandbox)
- ✅ 本 handoff 写到 `docs/session_breaks/2026-05-06-m2-main-session-batch1-pm-handoff.md` (codex 框架)
- ✅ 上 PR 走正常 review/merge 流程 (与 `2026-05-06-m2-overnight-kickoff.md` PR #68 / `2026-05-05-m1-runtime-swap-codex-to-claude-handoff.md` PR #56 保持一致)
- 调整后续 cadence: session_break 是**事件驱动 + ~2h 上限**,不是定时器驱动;每完成有意义的批次 (3-4 PR merge 或重大决策) 写一次,不空写

### Q3 — 整体 P0 + 叙事 P1 排序计划是否清晰可恢复?

**答**:是。本 handoff §6 P0 + 叙事 P1 plan 有完整的 LEAD/EXEC/QA 三序列表,新 session 接手能直接续上。每条标识都有 issue 编号或 TBD 标记 + 依赖关系。

### Q4 — multica daemon 凌晨 09:59 死过一次,现在有没有 runbook?

**答**:本 handoff §7 已写诊断 + 重启 runbook。daemon 死了表现是 5 个 agent 全 idle 但 queued task 不动;重启命令 `multica daemon start`,日志 `/home/patrick/.multica/daemon.log`,健康检查 `multica daemon status` (应 `running` 而非 `stopped`)。

---

## 2. 项目当前状态 (2026-05-06 17:38 CST)

- **Repo**: `~/InnerCircleTrader/ict-trading-system` (GitHub `patrick369-ai/ict-trading-system`)
- **Phase**: M2 (M1 acceptance done;charter draft 在 PR #58 open;v4 tech stack drop-Redis 已锁)
- **Multica Workspace**: `2664b714-7d27-40d3-8997-6461279ece3d` (InnerCircleTrader)
- **Multica daemon**: pid 23413 running since 16:36 CST today (重启于凌晨 09:59 死后)
- **Main Session**: Claude (我),持久 jsonl 在 `/home/patrick/.claude/projects/-home-patrick-cc-takeover/145b7b8c-5b0b-47ab-8a98-7b32cadb7b07.jsonl`

### 2.1 main 分支最近 5 commit

```
74fcc2f Draft notification layer spec for M2 INN-137 (#82)
97f3364 Implement storage layer A2 — 5 v0 repos + types (INN-134) (#81)
b47e8e4 Draft CLI layer spec for M2 INN-135 (#80)
a64d770 M2 INN-131 [B1b] PDA batch backends (13 detectors) (#79)
8c80c07 Draft scheduler layer spec for M2 INN-133 (#76)
```

### 2.2 Multica Agent roster

| Agent | UUID | 角色 | 状态 |
|---|---|---|---|
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | spec / contract / ADR / CCR | working (INN-138) |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | setup → entry → candidate → risk → order → position 业务链路 | working (INN-136) |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | detector 层 (MSS/BOS/PDA/liquidity/displacement) | idle |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | fixture / replay / e2e acceptance / 回归 | idle |
| `ict-planning` | `f10e37a6-24d2-402d-980e-c164a5cd9d39` | M2 暂未激活 | idle |
| **`ict-broker-research`** (NEW 2026-05-06 17:35) | `f256ac6b-071f-4e9e-ada9-5a3ab61fd2ba` | 外部交易平台 / 数据源 / Broker API 文档调研 (read-only,产出 findings doc + ADR draft;不写 src/) | working (INN-139) |

---

## 3. 本 session 已完成 (PM 操作记录)

### 3.1 诊断 + 重启 multica daemon (16:00-16:36)
- 上次 session (b7d74327...) 凌晨 09:59 退出后 daemon 跟着死;5 个 agent 全 idle 但 INN-134/135/136 queued run 死等 14h
- `multica daemon status` → stopped;`multica daemon start` 重启 daemon (pid 23413)
- daemon 一回来立刻 pick task,进度恢复

### 3.2 Re-run 3 个 stuck issue
- `multica issue rerun` × 3 → INN-134 / INN-135 / INN-136 都拿到新 queued run,daemon 接走

### 3.3 Merge 3 个 PR
| PR | Issue | 内容 | merged commit |
|---|---|---|---|
| #80 | INN-135 | CLI Layer spec (Typer + 5 subcommand + dual-port + systemd template) 1246 行 | `b47e8e4` |
| #81 | INN-134 | Storage A2 5 repo + types + 5 单测 + 5 集成测 2813 行 | `97f3364` |
| #82 | INN-137 | Notification PG durable queue spec 1554 行 | `74fcc2f` |

### 3.4 Dispatch 新 batch
| Issue | UUID | Agent | 内容 |
|---|---|---|---|
| INN-137 | `01365fe5-7360-458c-9c6b-d085a8528970` | architecture-lead | L1 Notification spec → done & merged |
| **INN-138** | `25217e21-3466-49ce-9f3b-b77b04d93b48` | architecture-lead | **L2 Confluence v0 spec (5 维评分)** in_progress |
| **INN-139** | `50442924-9534-45c2-8f5e-3d4b83e097c1` | broker-research (NEW) | **R1 ProjectX Gateway 文档调研** in_progress |

### 3.5 新增 agent
- `ict-broker-research` 创建 — 见 §2.2 表
- 角色边界: read-only 调研外部交易平台 / 数据源 / Broker API 文档,产出 findings doc + ADR draft,**不写 src/ 代码 / 不接 live API / 不动 contracts.md**
- instruction 与 lead 同纪律框架: 不越权 / 不偷懒 / Multica-only 沟通 / Activity Attribution / Self-question gate

### 3.6 关键决策记录
- **PR #80 merge** — CLI Lead 守纪律没越权改其他 spec,把 v4 drop-Redis 引发的 4 项 cross-spec drift flag 给我;我决定后续就近修不打断 EXEC
- **PR #82 merge** — Notification spec 用双表方案 (新建 `notification_queue` + 复用既存 `notification_dlq`),`SELECT ... FOR UPDATE SKIP LOCKED` worker 模型,Feishu 4xx-DLQ 5xx-retry 失败语义,6 项 metrics 锁定
- **session_break 框架纠正** (Patrick 17:35 CST) — 不再写 sandbox,follow codex 框架到 `docs/session_breaks/`

---

## 4. 当前 in-flight (3 stream 满载)

| Issue | UUID | 状态 | Agent | 内容 |
|---|---|---|---|---|
| INN-136 | `f6267026-cea0-4562-ad09-c8ca2b07a026` | in_progress | trading-flow | B1c Backtest harness runner + HTML report |
| INN-138 | `25217e21-3466-49ce-9f3b-b77b04d93b48` | in_progress | architecture-lead | L2 Confluence Engine v0 spec |
| INN-139 | `50442924-9534-45c2-8f5e-3d4b83e097c1` | in_progress | broker-research | R1 ProjectX Gateway 调研 |

---

## 5. 活跃 background pollers

| Poller ID | 监听 | 终态触发动作 |
|---|---|---|
| `b44x66zyv` | INN-136 | task-notification → review PR → merge → dispatch E1 Storage A3 |
| `be3t5cyzv` | INN-138 | task-notification → review spec PR → merge → dispatch L3 Risk v1 spec |
| `bwzpfung2` | INN-139 | task-notification → review research PR → 和 Patrick 一起 review GO/NO-GO 结论 → 决定是否走 ADR |

(早期 poller `bxltc8jq0` INN-134 / `b2zycoeaw` INN-135 / `bhxzpo6w0` INN-137 已完成 — fired by terminal state)

Poller 脚本: `/tmp/poll_robust.sh <issue_uuid> <ident> <label>` (本 session 即时生成,新 session 接手要重写)

---

## 6. 全量 P0 + 叙事 P1 排序计划 (Patrick 授权 2026-05-06 16:55 CST)

### 排序原则

1. **每条 EXEC 前必有 LEAD spec** (Patrick 硬规)
2. **关键路径优先** — unicorn+ote paper-live 完整跑起来需要的最小集
3. **并发最大化** — LEAD 写 spec 同时 EXEC 在落地,qa-replay 后段并行,broker-research 独立线
4. **CCR 先走** — 涉及 contract 变更的 (Risk v1 / Bias expansion / Notification 重写) 都先 spec

### 6.1 LEAD 序列 (architecture-lead 串行)

| 序 | Issue 标识 | 内容 | 状态 |
|---|---|---|---|
| L1 | INN-137 | Notification PG durable queue spec | ✅ done (merged `74fcc2f`) |
| L2 | INN-138 | Confluence engine v0 spec (5 维评分) | 🔄 in_progress |
| L3 | TBD | Risk Manager v1 + dead_man_switch spec | 待派 (L2 done 后) |
| L4 | TBD | Bias expansion spec (Weekly/Session/Intraday + Narrative aggregator) | 待派 |
| L5 | TBD | Bias 80% accuracy backtest harness spec | 待派 (L4 done 后) |
| L6 | TBD | E2E paper-live integration + systemd spec | 待派 (E11 done 后) |
| L7 | (夹带) | v4 cross-spec drift CCR (scheduler/storage/redis/notification.yaml) | 后续就近修 |

### 6.2 EXEC 序列 (trading-flow 主力,串行)

| 序 | Issue 标识 | 内容 | 依赖 | 状态 |
|---|---|---|---|---|
| 已存 | INN-134 | Storage A2 5 repo | INN-129 (A1 done) | ✅ done (`97f3364`) |
| 在跑 | INN-136 | B1c Backtest harness | INN-131 (B1b done) | 🔄 in_progress |
| E1 | TBD | Storage A3 caller wiring | INN-134 | 待派 (INN-136 done 后) |
| E2 | TBD | Scheduler S1 skeleton | INN-133 spec (done) | 待派 |
| E3 | TBD | CLI1 Typer + 5 subcommand + lifespan | E1 + E2 + #80 spec | 待派 |
| E4 | TBD | Recorded-live capture adapter impl | INN-132 spec (done) + E1 | 待派 |
| E5 | TBD | Notification impl (N1 + N2) | L1 + E1 | 待派 |
| E6 | TBD | Confluence v0 impl | L2 | 待派 |
| E7 | TBD | Risk v1 + dead_man_switch impl | L3 + E2 | 待派 |
| E8 | TBD | Scheduler S2 real jobs wiring | E2 + E7 + 现有 bias engine | 待派 |
| E9 | TBD | CLI2 FastAPI /metrics /health /version | E3 + E8 | 待派 |
| E10 | TBD | Bias expansion impl (Weekly/Session/Intraday + Narrative) | L4 + LLM provider | 待派 |
| E11 | TBD | systemd unit + install script | E9 | 待派 |

### 6.3 QA 序列 (qa-replay)

| 序 | Issue 标识 | 内容 | 依赖 | 状态 |
|---|---|---|---|---|
| Q1 | TBD | B1d Backtest regression gate | INN-136 | 待派 (INN-136 done 后) |
| Q2 | TBD | Bias harness regression | L5 + E10 | 待派 |
| Q3 | TBD | Paper-live e2e acceptance (unicorn + ote 24h) | E11 | 待派 |

### 6.4 RESEARCH 序列 (broker-research,独立线)

| 序 | Issue 标识 | 内容 | 状态 |
|---|---|---|---|
| R1 | INN-139 | ProjectX Gateway 文档调研 + ICT 契约对照 | 🔄 in_progress |
| R2+ | (TBD) | 后续根据 R1 结论决定 — 可能 Tradovate 二次调研 / 其他平台 / NO-GO 不开后续 | 待 R1 出结论 |

---

## 7. multica daemon 故障 runbook

**症状**:
- `multica issue rerun` 后 status 还是 queued,等 30+s 不变 running
- `multica agent list` 5 个 agent 全 `idle / local`
- 之前 in_progress 的 task 突然不动

**诊断**:
```bash
multica daemon status
# Expected: "Daemon: running (pid <PID>, uptime <T>)"
# If "Daemon: stopped" → daemon 死了
ps -p <PID>  # 确认 PID 存在
tail -50 /home/patrick/.multica/daemon.log  # 看最后日志,死前一刻是否有 error
```

**重启**:
```bash
multica daemon start
sleep 3
multica daemon status  # 应显示 running
# daemon 自动 register runtime + pick queued task
# 不需要手动 rerun queued issue,daemon 自动捡
```

**Phantom task 清理**: daemon 重启时可能 pick up 已 done issue 的旧 queued task。让 agent 跑一下会自然 reject (1-2 min)。占用 agent 时长可接受,不需要干预。

---

## 8. 上次会话 (2026-05-05 ~ 2026-05-06 02:00) 关键决策回顾

- **v4 tech stack drop Redis** (PR #77 `2f103d4`):用户灵魂拷问"redis 引入目的"触发,自纠偏。
  - Notification → PG durable queue (`SELECT FOR UPDATE SKIP LOCKED`) 替代
  - Scheduler→engine → in-process asyncio callback 替代
  - LLM response cache → 不引 (hit 率 0%,Anthropic 自带 prompt cache 够)
  - Cross-process state → 单进程 asyncio 不需要
- **DeepSeek v4 pro 引入** (INN-123/124):primary LLM,Anthropic fallback
- **PDA 13 detector 向量化** (INN-128/131):numpy + pandas batch backend `scan_closed_bars_batch`,与 streaming live 双模等价
- **Storage = PG 16 + TimescaleDB + pgvector** (INN-127/129):INN-127 spec done,INN-129 A1 schema/migration done
- 详见 `docs/session_breaks/2026-05-06-m2-overnight-kickoff.md` 及当晚的 spec handoff

---

## 9. 后续 PM 自动节奏 (本 session 不间断或新 session 续接)

1. **INN-138 终态** → review L2 Confluence spec PR → merge → 派 L3 Risk v1 spec
2. **INN-136 终态** → review B1c PR → merge → trading-flow 接 E1 Storage A3 caller wiring + qa-replay 派 Q1
3. **INN-139 终态** → review R1 ProjectX research PR → 与 Patrick 共识 GO/NO-GO → 决定是否走 ADR
4. **L3 终态** → 派 L4 Bias expansion spec
5. **L4 终态** → 派 L5 Bias backtest harness spec
6. ...链式推进直到 E11 + Q3 全部完成 (paper-live unicorn+ote e2e 跑通)

预估 P0 + 叙事 P1 全 done: **12-16 小时纯工程**(双 stream 并行 + 我 review/merge 时间不计)。

---

## 10. 给下一个 Main Session 的接手指南

1. **先读本 handoff** 全文
2. **检查 daemon**: `multica daemon status` — stopped 就 `multica daemon start`
3. **检查 in-flight**: `multica issue list --output json | python3 -c '...'` 过滤 `in_progress` / `todo` / `queued`
4. **检查 main 分支**: `git log main --oneline -10`,看最近哪些 PR merged
5. **检查 open PRs**: `gh pr list --state open` — 待 review/merge 的
6. **重新挂 pollers** — 旧 session pollers 已死,从 §4 in-flight 表里挑 issue UUID 重写 `/tmp/poll_robust.sh` 挂上 (本 session 内没存 poller 脚本到 repo,新 session 要现写)
7. **按 §6 plan 续推** — LEAD/EXEC/QA/RESEARCH 四序列继续 dispatch
8. **永远 PM 视角**: 不写 src/ 代码,只 review + merge + dispatch + 写 handoff
9. **session_break cadence**: 事件驱动 + ~2h 上限,follow codex 框架到 `docs/session_breaks/`,**不写 sandbox 文件**
10. **Activity Attribution**: 你的 PR / comment / handoff 必须标 `Activity Actor: Main Session Claude`,user 标 `Approved By: User`

---

## Activity Attribution
- Activity Actor: Main Session Claude
- Approved By: User (2026-05-06 16:00-17:38 CST 本 session 全段授权)
- Dispatched by: Main Session Claude (本人)
- Project: M2 / PM 主控 batch1
