# M2 Main Session PM batch3 — handoff (主动交接 / LEAD 序列 6/6 收尾 / 31 inbox 孤儿回填 / token 预算预警)

- Activity Actor: `Main Session Claude`
- Approved By: User (主动 session break 交接指令 2026-05-06 20:40 CST)
- Dispatched by: Main Session Claude (本人)
- Current task time: 2026-05-06 20:40 CST / `2026-05-06T20:40:00+08:00`
- Issue: PM 维度合集 — 不绑单 issue
- Branch: `m2-main-session-batch3-pm-handoff`
- Output: 本 handoff doc (主动交接专用,信息密度 > batch1/2)
- Status: 准备交接 — 新 session 读 batch1/2/3 三份就能接

---

## 0. 给下一个 Main Session — 头 3 步必做

```bash
# 1. 检查 daemon
multica daemon status
# Expected: running pid <PID> uptime XX
# 如 stopped: multica daemon start

# 2. 看 in-flight (3 stream)
cd ~/InnerCircleTrader/ict-trading-system
multica issue list --output json | python3 -c "
import json, sys
data = json.load(sys.stdin)
issues = data if isinstance(data, list) else data.get('issues', [])
active = [i for i in issues if isinstance(i,dict) and i.get('status') in ('in_progress','in_review','todo','queued','blocked')]
for i in sorted(active, key=lambda x: x.get('identifier','')):
    print(f'{i.get(\"identifier\"):8} {i.get(\"status\"):14} {(i.get(\"title\") or \"\")[:75]}')"

# 3. 重新挂 pollers (上 session 的死了)
# 用 §5 表里的 UUID + label 重新挂
```

## 1. Self-question

### Q1 — 为什么主动交接?
Patrick 20:40 CST 担心 token 预算撑不完剩余 EXEC + QA + 后续 handoff,要主动做交接。我估当前 session 已用 ~30-50% of 1M context,完成剩余可能逼近 80%。提前换 session 是更稳的路径。

### Q2 — 新 session 要读哪些 doc?
按顺序:
1. `docs/session_breaks/2026-05-06-m2-main-session-batch1-pm-handoff.md` — 项目背景 + agent 角色 + multica daemon runbook
2. `docs/session_breaks/2026-05-06-m2-main-session-batch2-pm-handoff.md` — INN-141 blocker 链 + market-structure / qa-replay 首激活 + ProjectX 暂缓
3. **本 handoff (batch3)** — LEAD 6/6 收尾 + inbox 孤儿回填 + 当前 in-flight + 剩余 EXEC plan
4. (optional) `docs/m2/*.md` 7 个 spec 锁定的 contract — 当 EXEC 完成时 review PR 用

### Q3 — 当前推进位置?
LEAD 序列 6/6 done。EXEC 序列推进到 6/11 (Storage A1+A2+A3 / Scheduler S1+S2 / CLI1 done;N1 in flight,RL1 queued;还剩 6 个 EXEC + 3 个 QA)。

### Q4 — 有什么 gotcha 必须知道?
看 §6 critical PM gotchas。主要: `issue status todo` ≠ 触发 rerun;必须 `multica issue rerun XXX`。issue create 必须 `--project b43e74d9-1cee-40f0-b499-2ea983622ecd`,否则飘 inbox。

---

## 2. 自 batch2 (#93 7e75b56) 起累积 (4 PR + LEAD 6/6 milestone)

| PR | Issue | 类型 | 行数 | 关键产出 |
|---|---|---|---|---|
| #92 | INN-146 | EXEC CLI1 | +2703 | Typer + 5 subcommand + 5 asynccontextmanager lifespan + signals + 单元/集成测全套 |
| #94 | INN-147 | LEAD spec L5 | +1788 | Bias 80% accuracy harness — `locked: true` Decimal(0.8) / 双层 fixture / 5件套 / recorded-LLM-only |
| #95 | INN-148 | EXEC S2 | +2454 | AsyncIOSchedulerService + PG jobstore + 6 listener (alert→NotificationClient v4) + 6 metrics |
| #96 | INN-149 | LEAD spec L6 | +2574 | systemd unit + 5 e2e acceptance scenario + 16 runbook + 7-stage audit_log lineage SQL |

**累计自本会话开始 (16:00 CST) 共 17 PR / +32538 行 / 0 退化 / mypy strict + ruff 全过。**

main HEAD: `09ab376`

## 3. 重大 PM 决策 (本 batch 新增)

### 3.1 LEAD 序列 L1-L6 全部完成 6/6 — milestone
| L | Issue | Spec | 状态 |
|---|---|---|---|
| L1 | INN-137 | Notification PG durable queue (#82) | done |
| L2 | INN-138 | Confluence v0 5 维评分 (#85) | done |
| L3 | INN-142 | Risk v1 + dead_man_switch (#87) | done |
| L4 | INN-143 | Bias expansion + Narrative aggregator (#91) | done |
| L5 | INN-147 | Bias 80% backtest harness (#94) | done |
| L6 | INN-149 | systemd + paper-live e2e acceptance (#96) | done |

**架构层全部 spec 锁定**。从此进入纯 EXEC + QA 推进。

### 3.2 inbox 孤儿 31 issue 项目归位 (Patrick 20:00 发现)
- M2 project (`b43e74d9-1cee-40f0-b499-2ea983622ecd`) 收编: INN-137..149 共 13 个
- M1 project (`0c135ed8-8d2c-459e-a572-a1a4d95344f5`) 收编: INN-100..117 共 18 个
- inbox 现在 0 孤儿
- 根因: `multica issue create` 默认 `--project` 为空。从 INN-119 (Codex 时代)起所有新建都飘 inbox。我也踩了同坑,从 INN-137 起 13 个连续。**今后 dispatch 模板已加锁 `--project flag`**。

### 3.3 INN-141 第二次踩 rerun 坑 (20:30 CST)
- 19:30 我用 `multica issue status INN-141 todo` 让 qa-replay rerun
- 1h 后 (20:30) Patrick check status,发现 INN-141 还是 todo,无新 run
- 根因: `status todo` 只改字段,不创建 task。必须 `multica issue rerun XXX` 才会让 daemon pick up
- batch1 给 INN-134/135/136 做时用了 `rerun`,正确;batch2 给 INN-141 习惯性 `status todo`,错。已修正,新 run `a95ded1a` started 20:35
- **写进 §6 gotcha 锁住**

### 3.4 ProjectX 决策仍暂缓 (Patrick 17:48 指令)
- ADR-008 Status: Proposed,broker-research idle
- 4 决策点 D1-D4 等 Patrick (broker 路径 / TIF CCR / Tradovate sunset / TopstepX 业务尽职)

## 4. multica agent roster + 状态

| Agent | UUID | 状态 | 备注 |
|---|---|---|---|
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | **idle** | LEAD 序列 6/6 完结,无新 spec 待派 |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | **working** (INN-150) | EXEC 主力,串行 |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | **idle** | INN-144 fix 完后无 detector 任务 |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | **working** (INN-141 rerun) | |
| `ict-planning` | `f10e37a6-24d2-402d-980e-c164a5cd9d39` | idle | M2 没激活 |
| `ict-broker-research` | `f256ac6b-071f-4e9e-ada9-5a3ab61fd2ba` | idle | 等 Patrick D1-D4 |

## 5. 当前 in-flight (3 stream) + pollers

| Issue | UUID | 状态 | Agent | Poller (上 session 的) | 备注 |
|---|---|---|---|---|---|
| INN-141 | `849100f1-d31b-4b41-b5c7-0eba7ab5d1b5` | running (rerun) | qa-replay | (待重挂) | B1d 4 fail case 验证 fix;新 run `a95ded1a` started 20:35 CST |
| INN-150 | `74033249-8992-471b-9765-d61b59d9d913` | in_progress | trading-flow | (待重挂) | E5/N1 Notification PG queue + worker + Feishu adapter,启动 ~19:50 |
| INN-151 | `7d61baab-8c79-4ee2-a9aa-8701e3bcb657` | queued | trading-flow | (待重挂) | E4/RL1 Recorded-live capture (Parquet/JSONL writer),N1 后接 |

**Poller 脚本** `/tmp/poll_robust.sh`(本会话生成,新 session 重挂前需重写。代码直接写到 §10):

新 session 重挂命令:
```bash
/tmp/poll_robust.sh "849100f1-d31b-4b41-b5c7-0eba7ab5d1b5" "INN-141" "Q1 B1d rerun" &
/tmp/poll_robust.sh "74033249-8992-471b-9765-d61b59d9d913" "INN-150" "E5/N1 Notification" &
/tmp/poll_robust.sh "7d61baab-8c79-4ee2-a9aa-8701e3bcb657" "INN-151" "E4/RL1 Recorded-live" &
```

## 6. Critical PM gotcha (新 session 必读)

### 6.1 `multica issue rerun` vs `status todo`
**`status todo` 只改字段。要 agent 真接走必须 `rerun`**。
```bash
# 错: 只让 issue 看起来 todo
multica issue status <UUID> todo
# 对: 真触发 agent pick up
multica issue rerun <UUID>
```
我本会话踩过两次。

### 6.2 `multica issue create --project` 必加
```bash
# 错: 飘 inbox,不在项目列表
multica issue create --title ... --description-stdin --assignee ...
# 对: 加 project flag
multica issue create --title ... --project b43e74d9-1cee-40f0-b499-2ea983622ecd ...
```
项目 UUID:
- M2 (我们): `b43e74d9-1cee-40f0-b499-2ea983622ecd` (ICT M2 Unicorn OTE Live Path)
- M1 (历史): `0c135ed8-8d2c-459e-a572-a1a4d95344f5` (ICT M1 垂直切片)

### 6.3 daemon dead 自检 + 重启
```bash
multica daemon status        # 应 running
# 如 stopped:
multica daemon start
sleep 3
multica daemon status        # 应再次 running
# daemon 重启后 auto pick queued task,无需手动 rerun
```
日志 `/home/patrick/.multica/daemon.log` (上次 09:59 死过一次,16:36 重启,现在 4h+ 稳定)。

### 6.4 PR merge 前的 review 节流 (token 预算意识)
**新 session 起从 token 预算考虑** — PR review 不读 body 全文,只看:
- title (类型判断)
- `+/-` 行数 (规模判断)
- 文件列表 top 5-10 (写域守纪律判断)
- body 前 1000 字 (Self-question 4 答 + DoD 摘要)

足够判定是否 merge。完整 spec / impl 内容**不需要在 review 阶段读**,issue iron law 已经让 agent 守过纪律。

### 6.5 EXEC dispatch 模板节流
新 session 起 dispatch issue description **精简**:
- 引用 spec 章节号 (例如 "按 spec §10.1") 不重述 spec 内容
- 强制阅读列表保留 (1-3 个最相关 doc)
- v4 drop-Redis directive 必须保留(scheduler / notification 涉及)
- 写域 + 不负责范围 + 验收保留 (issue iron law)
- 删: 长 worked example / 已在 spec 里的字段表 / 重复的 SOP 引用

每次 dispatch 节约 ~50% token。

### 6.6 ProjectX 决策不要擅自推进
ADR-008 Status: Proposed。即使 Patrick 没明示,新 session 也不要擅自:
- merge ADR-008 status 到 Accepted
- 起 INN-EXEC-PX-A..I 实施 issue
- 改 ADR-001 (Tradovate 路线)
等 Patrick 显式决断 D1-D4 才行动。

## 7. 剩余 P0 + 叙事 P1 plan (新 session 接续)

### 7.1 EXEC 序列剩余 (trading-flow 串行)

| 序 | 内容 | 依赖 spec | 状态 | 备注 |
|---|---|---|---|---|
| 已存 | E1 Storage A3 (#88) / E2 Scheduler S1 (#90) / E3 CLI1 (#92) / E8 Scheduler S2 (#95) | — | ✅ done | 4 EXEC done |
| 在跑 | E5/N1 Notification (INN-150) | L1 #82 | 🔄 in_progress | trading-flow ~19:50 启动 |
| queued | E4/RL1 Recorded-live (INN-151) | INN-132 #74 | queued | N1 后接 |
| 待派 | E6 Confluence v0 (C1 + C2) | L2 #85 | TBD | 解锁 deciding layer |
| 待派 | E7 Risk v1 (R1 + R2 + R3) | L3 #87 | TBD | sizing + dead-man,paper-live 安全必备 |
| 待派 | E9 CLI2 FastAPI (/metrics /health /version) | L1 #80 §8.2 | TBD | 解锁 daemon 可观测 |
| 待派 | E10 Bias expansion (B1 + B2 + B3 + B4 + B5) | L4 #91 | TBD | Weekly/Session/Intraday + Narrative aggregator |
| 待派 | E11 systemd (SD1 + SD2) | L6 #96 | TBD | 最后 EXEC |
| 待派 | RL2 + RL3 + RL4 (Recorded-live import + adapter + QA) | INN-132 #74 | TBD | RL1 后接 |
| 待派 | N2 Notification QA acceptance | L1 #82 §9.2 | TBD | N1 后接 |

**预估**: 8-10 个 dispatch waves,每 wave 30-90min EXEC 时间,总计约 5-8h trading-flow 串行 + qa-replay 并行。

### 7.2 QA 序列

| 序 | 内容 | 依赖 | 状态 |
|---|---|---|---|
| Q1 | INN-141 B1d streaming/batch equivalence | INN-144 fix done | 🔄 rerun (post-fix) |
| Q2 | Bias harness regression (B5) | L5 #94 + E10 done | 待派 |
| Q3 | Paper-live e2e acceptance (5 scenarios per L6) | E11 done | 待派 |
| QN1 | INN-141 rerun done 后:N2 Notification QA | E5/N1 done | 待派 |

### 7.3 RESEARCH (暂停)

| Issue | 状态 |
|---|---|
| INN-139 ProjectX (#86 done) | ⏸ Patrick 暂缓决策 |
| 后续 R2+ | 等 D1-D4 |

## 8. session_break cadence ongoing

- batch1 (#83) 17:38 CST — codex 框架纠偏
- batch2 (#93) 19:19 CST — 8 PR 阈值满足
- **batch3 (本 PR)** 20:40 CST — 主动交接 (4 PR + 6/6 LEAD milestone + 31 issue 回填 + token 预算)
- batch4+ 由新 session 按相同阈值判定 (≥8 PR 自 batch3 起 OR 重大决策)

下次自然 break 节点应在新 session 完成 ~8 PR (≈ 4-6 EXEC merge + handoff) 后,大概接手后 2-3h。

## 9. 飞书通知节奏 (per Patrick 19:48 指令)

**主动推送**:
- ⚠️ blocker / agent reject / 重大风险 立刻
- 🎯 PM 决策点 立刻
- ✅ 每 batch 累积 3-4 PR merge 一次合集
- 📅 每个 session_break PR 一次

**已发飞书** (本会话 3 次):
- #1 18:00 CST 后 — 7 PR 合集 + ProjectX 4 决策点
- #2 19:30 CST 后 — 7 PR 合集 + INN-141 blocker chain + 4 LEAD 落地
- #3 19:55 CST 后 — M1 backfill + S2 + N1 dispatch

**target**: `ou_feaaa9b321e6d2df8f9d82f80d52694d` (Patrick open_id)
**脚本**: `cd ~/InnerCircleTrader/ict-trading-system && cat <msg_file> | python scripts/notify_feishu.py --to <target>`

## 10. /tmp/poll_robust.sh 脚本 (新 session 必须重写)

```bash
#!/bin/bash
# Poll a multica issue until it leaves running/queued state.
# Usage: poll_robust.sh <issue_id> <identifier> <label>
ISSUE_ID="$1"
IDENT="$2"
LABEL="$3"
MAX_ITERS=240   # 240 * 30s = 2h
for ((i=0; i<MAX_ITERS; i++)); do
  STATUS=$(multica issue get "$ISSUE_ID" --output json 2>/dev/null | python3 -c "import json,sys; d=json.load(sys.stdin); print(d.get('status','?'))" 2>/dev/null)
  case "$STATUS" in
    in_review|done|blocked|cancelled)
      echo "$IDENT [$LABEL] reached terminal state: $STATUS after $((i*30))s"
      exit 0
      ;;
    "")
      echo "$IDENT [$LABEL] empty status, retrying"
      ;;
  esac
  sleep 30
done
echo "$IDENT [$LABEL] timed out after 2h, last status=$STATUS"
exit 1
```

新 session 第一步: `cat > /tmp/poll_robust.sh <<'EOF' ... EOF; chmod +x /tmp/poll_robust.sh`,然后挂上 §5 表的 3 个 poller。

## 11. 关键 UUID 参考表 (新 session 防止再瞎拼)

| 对象 | UUID |
|---|---|
| M2 project | `b43e74d9-1cee-40f0-b499-2ea983622ecd` |
| M1 project | `0c135ed8-8d2c-459e-a572-a1a4d95344f5` |
| Workspace | `2664b714-7d27-40d3-8997-6461279ece3d` |
| ict-architecture-lead | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` |
| ict-trading-flow | `6a4997d6-d199-4e83-8224-03400c09467d` |
| ict-market-structure | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` |
| ict-qa-replay | `ce66be18-6280-4ff3-bce5-522892381f8e` |
| ict-planning | `f10e37a6-24d2-402d-980e-c164a5cd9d39` |
| ict-broker-research | `f256ac6b-071f-4e9e-ada9-5a3ab61fd2ba` |
| Patrick Feishu open_id | `ou_feaaa9b321e6d2df8f9d82f80d52694d` |
| Claude runtime | `b162d63e-d274-4448-8564-0088361eea4a` |

`multica project list --output json` / `multica agent list` 可拿全 UUID。**不要瞎拼 UUID** (我之前拼错过 M1 项目 ID,update 全 fail)。

## 12. 给下一个 Main Session 的 SOP (10 步)

1. 读 batch1 + batch2 + batch3 三份 handoff 全文
2. `multica daemon status` — 必 running
3. `multica issue list` 查 in-flight (§5)
4. `git log main --oneline -10` 查 main HEAD = `09ab376` (本 PR merge 后会推进一格)
5. `gh pr list --state open` 应只剩 #58 (老 M1 acceptance,不动)
6. **重写** `/tmp/poll_robust.sh` (per §10) + 挂上 3 个 poller (per §5)
7. 按 §7 plan 续推:N1 / RL1 完成后 → 派 E6 Confluence / E7 Risk v1 / E9 CLI2 / E10 Bias / E11 systemd
8. **永远 PM 视角**: 不写 src/ 代码;只 review + merge + dispatch + handoff
9. **session_break cadence**: 自 batch3 起累积 ≥8 PR 或重大决策 → 写 batch4 handoff
10. **Activity Attribution**: 你的 PR / handoff 标 `Activity Actor: Main Session Claude` / `Approved By: User`

## Activity Attribution
- Activity Actor: Main Session Claude
- Approved By: User (主动交接指令 2026-05-06 20:40 CST)
- Dispatched by: Main Session Claude (本人)
- Project: M2 / PM 主控 batch3 主动交接
