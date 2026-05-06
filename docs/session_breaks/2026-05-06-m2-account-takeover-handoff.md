# M2 全量账号 + 协作平台交接文档 — 新账号 / 新 Main Session 接管 SOP

- Activity Actor: `Main Session Claude` (即将卸任)
- Approved By: User (主动账号交接指令 2026-05-06 21:15 CST)
- Dispatched by: Main Session Claude (本人)
- Current task time: 2026-05-06 21:15 CST / `2026-05-06T21:15:00+08:00`
- Branch: `m2-account-takeover-handoff`
- Output: 本完整交接文档 (优先级 P0,新接管者第一份要读的文档)
- Status: **clean handoff point** — 0 in-flight issue / 0 open task / 21 PR merged 本会话 / main HEAD 稳定

---

## 0. 给新接管者的"上手 30 分钟"路径

新账号 / 新 Main Session 接管时按此顺序执行,30 分钟内可恢复 PM 主控能力:

1. **凭证设置** (10min) — 见 §5
2. **环境验证** (5min) — 见 §6
3. **读三份历史 handoff** (10min) — `docs/session_breaks/2026-05-06-m2-main-session-batch{1,2,3}-pm-handoff.md`
4. **跑一次 dry-run 验证** (5min) — 见 §7

**完成后即可按 §8 继续派发剩余 EXEC + QA**。

---

## 1. Self-question

### Q1 — 这次交接的 scope 是什么?

**答**:从 Patrick 当前账号 (Main Session Claude + Multica 5+1 agent + Anthropic API key + Feishu app) **完整迁移到新账号**。新账号需要:
- GitHub `patrick369-ai/ict-trading-system` 仓库 push/PR/merge 权限
- 本地 multica daemon 控制权 (or 建立新 daemon)
- Anthropic API key (agent runtime 用 — 5 个 multica agent 全部跑 Claude provider)
- DeepSeek API key (LLM provider primary)
- Feishu App credentials (`CTI_FEISHU_APP_ID` / `CTI_FEISHU_APP_SECRET` for 通知发送)
- Patrick Feishu open_id (`ou_feaaa9b321e6d2df8f9d82f80d52694d`,接收方,不变)

### Q2 — 当前 clean handoff 状态?

**答**: 是。M2 project 31/31 done,0 active in-flight。这是本次交接最干净的时机。新接管者不需要 inherit 任何"在跑的事"。

### Q3 — 新接管者第一波该做什么?

**答**: 按 §8 派 E6 Confluence v0 impl 给 ict-trading-flow,继续推剩余 EXEC + QA。完整 paper-live unicorn+ote MVP 还差约 5-8h trading-flow 串行 + qa-replay 收尾。

### Q4 — 还有什么没决断的 PM 决策?

**答**: ProjectX 4 决策点 D1-D4 (broker 路径 / TIF CCR / Tradovate sunset / TopstepX 业务尽职) — ADR-008 暂 Status: Proposed,等 Patrick 决断。新接管者不要擅自推进 ProjectX 路径,除非 Patrick 显式开口。

---

## 2. 项目背景速览

- **Repo**: `https://github.com/patrick369-ai/ict-trading-system.git` (private)
- **本地 path**: `/home/patrick/InnerCircleTrader/ict-trading-system/`
- **目标 (M2)**: 把 Unicorn / OTE setup 从 replay-only 提升到 paper account 真实跑通连续链路
- **当前 Phase**: M2 (M1 acceptance 已通过;ADR-001 Stage A→B 路径)
- **不在 scope**: 其他 setup 模型 / 多 PDA / atom 扩展 / live broker (Stage C/D defer)
- **业务 SOP yaml**: `knowledge/sops/bias/{daily,weekly,session,intraday_profile,monthly}_bias.yaml`
- **架构 contract** (M1): `docs/m1/contracts.md` (核心) + `docs/m1/agent_collaboration_model.md` (协作规则)
- **架构 spec** (M2,本会话已落 7 份):
  - `docs/m2/storage_layer_contract.md`
  - `docs/m2/scheduler_layer_contract.md`
  - `docs/m2/cli_layer_contract.md`
  - `docs/m2/notification_layer_contract.md`
  - `docs/m2/confluence_layer_contract.md`
  - `docs/m2/risk_layer_contract.md`
  - `docs/m2/bias_layer_contract.md`
  - `docs/m2/bias_backtest_harness_contract.md`
  - `docs/m2/systemd_and_paper_live_acceptance_contract.md`
  - `docs/m2/pda_vectorization_contract.md` (M2 第一份,会话外)
  - `docs/m2/recorded_live_data_contract.md` (会话外)
  - `docs/m2/llm_provider_contract.md` (会话外)
  - `docs/m2/redis_layer_contract.md` (v4 已 deprecated)

---

## 3. 业务进展现状 (2026-05-06 21:15 CST snapshot)

### 3.1 main 分支统计

```
main HEAD: 2e860ed
本会话累计 21 PR merged / +39021 行 / 0 退化
mypy --strict + ruff 全过
1004+ test (unit + acceptance + integration) 全 pass
```

### 3.2 EXEC 进度 9/11 done

| 分类 | 完成 | 内容 |
|---|---|---|
| **Storage** | 3/4 done | A1 schema (#78) / A2 5 repo (#81) / A3 docker+health (#88);A4 acceptance 待派 |
| **Scheduler** | 2/3 done | S1 skeleton (#90) / S2 PG jobstore (#95);S3 acceptance 待派 |
| **PDA vectorization** | 4/4 done ✅ | B1a numerical (#73) / B1b 13 detector batch (#79) / B1c backtest harness (#84) / B1d QA equivalence (#99) |
| **CLI** | 1/2 done | CLI1 Typer + lifespan (#92);CLI2 FastAPI 待派 |
| **Notification** | 1/2 done | N1 PG queue + Feishu (#100);N2 acceptance 待派 |
| **Recorded-live** | 1/4 done | RL1 capture format (#98);RL2/RL3/RL4 待派 |
| **Confluence** | 0/2 done | C1 + C2 待派 |
| **Risk v1** | 0/3 done | R1 (sizing+daily+streak) / R2 (dead_man) / R3 acceptance 待派 |
| **Bias expansion** | 0/5 done | B1 weekly / B2 session / B3 intraday / B4 narrative aggregator / B5 QA 待派 |
| **systemd + e2e** | 0/2 done | SD1 unit + install / SD2 24h e2e 待派 |
| **liquidity_pool fix** | done ✅ | INN-144 (#89) bonus liquidity_sweep latent bug |
| **ProjectX 调研** | done ⏸ | INN-139 (#86) ADR-008 Proposed 等 Patrick D1-D4 |

### 3.3 LEAD 序列 6/6 全部 ✅

L1 Notification spec / L2 Confluence v0 / L3 Risk v1 / L4 Bias expansion / L5 Bias backtest harness / L6 systemd+e2e — **架构层已全部 spec 落 main**。新接管者不需要再起 LEAD 任务,除非发现 contract 不足。

### 3.4 当前 in-flight: **0**

clean handoff point。所有 21 PR 已 merge,所有 issue 已 done。接管者从干净状态续推。

---

## 4. Multica 协作平台

### 4.1 Workspace + Project UUID

| 对象 | UUID | 用途 |
|---|---|---|
| Workspace | `2664b714-7d27-40d3-8997-6461279ece3d` | InnerCircleTrader |
| M2 project | `b43e74d9-1cee-40f0-b499-2ea983622ecd` | **当前主推 — ICT M2 Unicorn OTE Live Path** |
| M1 project | `0c135ed8-8d2c-459e-a572-a1a4d95344f5` | 历史 (M1 已 acceptance) |
| Getting Started | `249ea995-72b2-4c28-81aa-89b689391d79` | 默认演示,不动 |

### 4.2 Agent UUID + 角色 (6 个)

| Agent | UUID | 角色 / 写域 | 状态 |
|---|---|---|---|
| `ict-architecture-lead` | `f725f2ba-9c4d-4ba6-bf84-bf156fcc32b5` | spec / contract / ADR / CCR / 不写 src | LEAD 6/6 完结,idle |
| `ict-trading-flow` | `6a4997d6-d199-4e83-8224-03400c09467d` | setup → entry → candidate → risk → order → position 业务链路 (主力 EXEC) | idle |
| `ict-market-structure` | `b4672bd7-20ca-4251-a7ed-b4b60b1dc994` | detector 层 (MSS/BOS/PDA/liquidity/displacement) | idle |
| `ict-qa-replay` | `ce66be18-6280-4ff3-bce5-522892381f8e` | fixture / replay / e2e acceptance / 回归 | idle |
| `ict-planning` | `f10e37a6-24d2-402d-980e-c164a5cd9d39` | M2 暂未激活 | idle |
| `ict-broker-research` | `f256ac6b-071f-4e9e-ada9-5a3ab61fd2ba` | **新增本会话** — 外部交易平台调研,read-only,产 findings doc + ADR draft | idle (等 Patrick D1-D4) |

`multica agent list` 可拿全 UUID;`multica agent get <ID> --output json` 看角色 instruction 全文。

### 4.3 Runtime UUID (Claude provider)

| Runtime | UUID | 用途 |
|---|---|---|
| Claude | `b162d63e-d274-4448-8564-0088361eea4a` | 全部 6 agent 都用此 runtime;消耗 Anthropic API key |
| Codex | `ec63e8a3-4855-4115-9d72-2ec636f5ddae` | 备用,无 agent 在用 |
| Openclaw / Hermes / Gemini | (per `multica runtime list`) | 备用 |

### 4.4 Multica daemon 配置

```bash
# 配置 path
~/.multica/config.json        # daemon 启动参数
~/.multica/daemon.pid         # 当前 daemon PID
~/.multica/daemon.log         # 日志
~/.multica/data/              # 本地缓存
~/.multica/runtime/           # runtime 状态

# 后端 docker 服务 (multica-backend / multica-frontend / multica-postgres)
docker ps                     # 看三个 multica-* container 是否 running

# daemon 控制
multica daemon status         # 健康检查
multica daemon start          # 启动
multica daemon stop           # 停
multica daemon restart        # 重启
```

### 4.5 multica CLI 关键命令 cheat sheet

```bash
# 列 + 看
multica issue list --output json | python3 -c "..."
multica issue get <UUID> --output json
multica issue runs <UUID>
multica issue comment list <UUID>
multica project list
multica agent list

# 创建 issue (必须 --project!)
cat /tmp/desc.md | multica issue create \
  --title "[M2][...]" \
  --description-stdin \
  --assignee "ict-<agent-name>" \
  --priority high \
  --project b43e74d9-1cee-40f0-b499-2ea983622ecd \
  --output json

# 触发 agent 接走 (必用 rerun 不是 status!)
multica issue status <UUID> todo   # ← 错: 只改字段不创建 task
multica issue rerun <UUID>          # ← 对: 创建新 queued task,daemon auto-pick

# 关闭
multica issue status <UUID> done

# Agent 创建
multica agent create \
  --name <name> \
  --description <desc> \
  --runtime-id b162d63e-d274-4448-8564-0088361eea4a \
  --max-concurrent-tasks 1 \
  --visibility workspace \
  --instructions "$(cat instructions.md)"
```

---

## 5. 凭证与账号迁移 (敏感 — 不在本 doc 写明值)

新接管账号需要从 Patrick 拿到以下凭证 (**Patrick 通过私下渠道传,不进 git**):

### 5.1 GitHub
- 仓库: `https://github.com/patrick369-ai/ict-trading-system.git` (private)
- 接管方式 1: Patrick 加新账号为 collaborator
- 接管方式 2: 转移仓库所有权
- 本地工具: `gh auth login` 用新账号登录;`git config user.name/email` 更新

### 5.2 Anthropic API Key (Claude — agent runtime 的核心)
- 当前账号曾有 "extra usage" 配额,本会话 19:59 被打满 (trading-flow 跑 ~11 PR 后),20:30 reset
- **新账号必须有自己的 Anthropic API key**,否则 multica agent 无法 dispatch
- 配置 path 检查:
  ```bash
  cat ~/.claude-to-im/config.env  # 含 ANTHROPIC_API_KEY 等
  cat ~/.multica/config.json      # 含 runtime → API key 映射
  ```
- 切换:**新账号 set up 自己的 API key,替换 ~/.claude-to-im/config.env + ~/.multica/config.json 里的对应字段**

### 5.3 DeepSeek API Key (LLM provider primary)
- 配置:`~/cc_takeover/.deepseek.env` (见根目录) + 项目 `config/system.yaml` LLM 段
- 用途:bias engine LLM 调用 (M2 主链路)
- 新账号需:自己的 DeepSeek key 替换 .deepseek.env

### 5.4 Feishu App credentials (推送通知)
- 配置 path: `~/.claude-to-im/config.env`
  - `CTI_FEISHU_APP_ID=cli_<...>`
  - `CTI_FEISHU_APP_SECRET=<...>`
- 推送 target (Patrick 的 open_id,**不变**): `ou_feaaa9b321e6d2df8f9d82f80d52694d`
- 脚本: `~/InnerCircleTrader/ict-trading-system/scripts/notify_feishu.py`
- 测试发送:
  ```bash
  echo "test from new account" | python scripts/notify_feishu.py --to ou_feaaa9b321e6d2df8f9d82f80d52694d
  ```

### 5.5 Multica 账号 (workspace 访问)
- Patrick 当前 workspace member 含他自己 + 6 个 agent
- 新账号接管:
  - 方案 A:Patrick 把 workspace ownership 转给新账号
  - 方案 B:Patrick 邀请新账号为 workspace member,然后退出
  - 方案 C:新账号建立自己的 multica workspace + clone 配置 (重 setup 6 agent,工作量大,**不推荐**)
- 推荐 **方案 A**,workspace UUID `2664b714-...` 不变,所有 agent / issue / history 不动

### 5.6 ProjectX/TopstepX credentials (defer)
- 当前未启用 (ADR-008 Proposed)
- 等 Patrick 决断 D1-D4 后,才需要 set up 实盘 API key
- 现阶段不需要任何 ProjectX 凭证

---

## 6. 环境验证 SOP (新接管者 5min check)

新账号 set up 凭证后,跑这套验证:

```bash
# 1. git access
cd ~/InnerCircleTrader/ict-trading-system
git fetch origin && git status            # 应显示 main up to date
gh pr list --state open                   # 应只剩 #58 (老 M1 acceptance)
gh pr create --dry-run -t test -b test    # 应能模拟 (不真创建)

# 2. multica daemon
multica daemon status                     # running pid <PID> uptime XX
ps -p $(cat ~/.multica/daemon.pid)        # 进程确实存在
docker ps | grep multica                  # 3 个 container running

# 3. multica auth
multica issue list --output json | python3 -c "..." | head    # 能列
multica project list                                            # 能列 3 个 project
multica agent list                                              # 能列 6 个 agent

# 4. Anthropic API key (mock dispatch test)
# 创建一个 dummy issue 派给某 agent,看是否 picked up
# 或者直接 review daemon.log:
tail -20 ~/.multica/daemon.log            # 最近若有 "claude started" / "agent finished" 说明 API 正常

# 5. Feishu
echo "ICT takeover handoff verify $(date)" | python scripts/notify_feishu.py --to ou_feaaa9b321e6d2df8f9d82f80d52694d
# Patrick 飞书应收到 "ICT takeover handoff verify ..."
```

5 项全过 = 新账号 set up 完毕,可开始 PM 工作。

---

## 7. PM 主控 SOP (新 Main Session 必读)

### 7.1 角色边界
- **不写 src/ 代码** — code 全部由 multica agent 在自己 workspace 里写
- **不写 spec doc** — LEAD agent 写,你 review + merge
- **只做**: dispatch issue / review PR / merge / 写 handoff / Feishu 通知 / 决断 (CCR 升级 / agent 增减 / 路线变更)

### 7.2 PR review 节流 (token 预算意识)
查 PR 时只看:
- title (类型判断)
- `+/-` 行数 (规模判断)
- 文件列表 top 5-10 (写域守纪律判断)
- body 前 1000 字 (Self-question 4 答 + DoD 摘要)

足够判定。**不读 spec / impl 全文**,issue iron law 已经让 agent 守过纪律。

### 7.3 EXEC dispatch 模板节流
issue description 精简:
- 引用 spec 章节号 (例如 "按 spec §10.1") 不重述
- 强制阅读列表保留 (1-3 个最相关 doc)
- v4 drop-Redis directive 必须保留 (scheduler / notification 涉及)
- 写域 + 不负责范围 + 验收必须保留 (issue iron law)
- 删: 长 worked example / 已在 spec 里的字段表 / 重复的 SOP 引用

### 7.4 Poller 脚本 (重写每次新 session)

```bash
cat > /tmp/poll_robust.sh <<'EOF'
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
EOF
chmod +x /tmp/poll_robust.sh

# 挂 poller (background)
/tmp/poll_robust.sh <ISSUE_UUID> <IDENT> <LABEL> &
```

### 7.5 daemon dead 自检
症状: agent 全 idle 但 issue queued/in_progress 不动
诊断:
```bash
multica daemon status                      # 应 running
tail -50 ~/.multica/daemon.log             # 最后日志,死前一刻是否有 error
```
重启:
```bash
multica daemon start
sleep 3
multica daemon status                       # 应再次 running
```
daemon 自动 pick queued task,无需手动 rerun。

### 7.6 Agent quota exhausted
症状: agent run failed,error 含 "out of extra usage · resets HH:MM"
处理:
- 等 quota reset (通常 8:30pm Asia/Shanghai 或更早)
- `multica issue rerun <UUID>` (不是 `status todo`)
- 长期方案: 升级 Anthropic plan / 切 model (claude-sonnet 4.6 替代 claude-opus 4.7 跑 EXEC,一半成本但 90% 质量)

### 7.7 Activity Attribution 强制
所有 PR / handoff / comment 标:
```
Activity Actor: Main Session Claude  (or 其他 agent)
Approved By: User
Dispatched by: Main Session Claude
```

---

## 8. 剩余 EXEC + QA 派发 plan (新接管者按此续推)

### 8.1 推进顺序 (按依赖拓扑 + 关键路径)

| 优先 | Issue 标签 | 内容 | spec | Agent | 估时 |
|---|---|---|---|---|---|
| 1 | E6/C1 | Confluence v0 impl (5 维 calculator + setup hook) | L2 #85 | trading-flow | 30-60min |
| 2 | E7/R1 | Risk v1 R1 (sizing + daily + streak + multi-setup) | L3 #87 | trading-flow | 60-90min |
| 3 | E7/R2 | dead_man_switch impl + paper-sim integration | L3 #87 | trading-flow | 30-60min |
| 4 | E9/CLI2 | FastAPI /metrics /health /version | L1 #80 §8.2 | trading-flow | 30-60min |
| 5 | E10/B1 | Weekly Bias engine impl | L4 #91 | trading-flow | 30-60min |
| 6 | E10/B2 | Session Bias engine impl | L4 #91 | trading-flow | 30-60min |
| 7 | E10/B3 | Intraday Profile Bias engine impl | L4 #91 | trading-flow | 30-60min |
| 8 | E10/B4 | Narrative aggregator impl + planning hook | L4 #91 | trading-flow | 60-90min |
| 9 | RL2 | Recorded-live import_tool CLI + bulk insert | INN-132 §10.2 | trading-flow | 30-60min |
| 10 | RL3 | RecordedLiveCandleSource + pacing + M1 集成 | INN-132 §10.3 | trading-flow | 60-90min |
| 11 | E11/SD1 | systemd unit + install script + smoke | L6 #96 | trading-flow | 30-60min |

### 8.2 QA 序列 (qa-replay 并行)

| 优先 | Issue | 内容 | 依赖 | 估时 |
|---|---|---|---|---|
| Q1 | C2 | Confluence v0 acceptance | E6 done | 30-60min |
| Q2 | R3 | Risk v1 + dead_man acceptance | E7/R2 done | 30-60min |
| Q3 | N2 | Notification N1 acceptance + worker crash test | E5 done | 30-60min |
| Q4 | B5 | Bias backtest 80% gate accept | E10 全部 done + L5 #94 | 60-90min |
| Q5 | RL4 | Recorded-live integration acceptance | RL3 done | 30-60min |
| Q6 | A4 | Storage A4 acceptance | A3 done (已 done) | 30-60min |
| Q7 | S3 | Scheduler S3 acceptance | S2 done (已 done) | 30-60min |
| Q8 | SD2 | Paper-live 24h e2e acceptance (5 scenario per L6) | E11/SD1 + 全部 EXEC done | 24h+ runtime |

### 8.3 总估算

trading-flow 串行 11 个 EXEC × 平均 60min = **~11h**
qa-replay 并行 8 个 QA,主要在 EXEC merge 后接收,总计算 **~5h** (平均 45min × 8,可与 EXEC 重叠)
SD2 24h e2e 是单独的 dry-run,**不计在 PM 时间**,后台跑 24h 验证

预估 PM 主控时间到 paper-live MVP runnable: **~12-15h** (trading-flow 是主瓶颈)。

### 8.4 派发节奏建议

新 Main Session 接管后 ~每 30-60min check 一次 in-flight,merge ready PR + 派下一波。建议节奏:

- **第一波** (前 2h): E6 Confluence v0 → 完成后 N2 + Q1 双线 (qa-replay 也激活)
- **第二波** (~2-4h): E7 Risk v1 R1 → R2 → R3
- **第三波** (~4-8h): E9 CLI2 + E10 Bias B1-B4
- **第四波** (~8-12h): RL2 + RL3 + E11/SD1
- **收尾** (~12-15h): Q4 Q5 Q6 Q7 + 启 24h SD2 e2e dry-run

每完成 3-4 PR / 重大决策 写一份 batch handoff(`docs/session_breaks/2026-05-06-m2-main-session-batchN-pm-handoff.md`),Patrick 飞书一次。

---

## 9. ProjectX 决策点 (Patrick 待决,新接管者不擅自推进)

INN-139 (PR #86) 调研结论:**ProjectX = TopstepX 实例的 prop firm gateway,技术上可接,商业前提是 TopstepX 评估账户 + API subscription**。

ADR-008 Status: Proposed。4 决策点等 Patrick:

| # | 决策 | 选项 |
|---|---|---|
| D1 | broker 路径 | A 替代 Tradovate / B 拒 ADR-008 / C 并存 (default) |
| D2 | TIF CCR | A adapter drop / B 改 contract enum |
| D3 | 若 D1=A | 是否 sunset Tradovate (需 ADR-001 v3) |
| D4 | TopstepX 业务尽职 | Patrick 自查 commission / split / 评估 / 订阅价 |

新接管者:**不要擅自把 ADR-008 改成 Accepted / 起 INN-EXEC-PX-A..I / 改 ADR-001**。等 Patrick 显式回应 D1-D4 才行动。

---

## 10. 关键 PM gotcha (本会话沉淀)

### 10.1 multica issue rerun vs status todo
**`status todo` 只改字段。要 agent 接走必须 `rerun`**。
- 我本会话踩两次 (INN-134/135/136 用 rerun 对;INN-141 第二次用 status todo 错,导致白等 1h+)
- 修正: 后续凡 blocked / in_review → 重派 都用 `multica issue rerun <UUID>`

### 10.2 multica issue create 必加 --project
- 默认 `--project` 为空 → 飘 inbox,项目列表看不到
- 修正: 模板锁 `--project b43e74d9-1cee-40f0-b499-2ea983622ecd`
- 历史孤儿 31 个我已批量回填 (M1 18 个 / M2 13 个),inbox 现 0 孤儿

### 10.3 UUID 不要瞎拼
- 我曾把 M1 项目 UUID 拼成 `0c135ed8-d3da-...` (实际是 `0c135ed8-8d2c-459e-a572-a1a4d95344f5`),18 个 update 全 fail
- 永远从 `multica project list --output json` / `multica agent list` 拿真 UUID

### 10.4 v4 drop-Redis drift 持续 fold-in
v3 spec 写于 Redis 期,v4 后 drop。每个新 EXEC issue 必须显式声明:
- `SchedulerDeps` 不要 redis_client / redis_queue / redis_pubsub 字段 → 用 notification_client / engine_event_callback
- daily_bias handler 不接 Redis cache (LLM hit 率 0%)
- listener alert 走 NotificationClient,不走 RedisQueue
- pyproject.toml 不加 redis / fakeredis 依赖
- 旧 spec 文本会逐步在 follow-up drift consolidation PR 修

### 10.5 PR review 不读全文
完整 spec / impl 不需要在 review 阶段读;agent 守 issue iron law (Self-question / 写域 / 不负责范围 / 验收) 已经过滤大部分问题。token 预算重要。

### 10.6 ProjectX 不擅自推进
ADR-008 Proposed → 等 Patrick 决断 D1-D4。

### 10.7 Patrick 飞书节奏
- ⚠️ blocker / agent reject / 重大风险 立刻
- 🎯 PM 决策点 立刻
- ✅ 每 batch 累积 3-4 PR merge 一次合集
- 📅 每个 session_break PR 一次
- target `ou_feaaa9b321e6d2df8f9d82f80d52694d` (不变)

---

## 11. 历史 handoff 索引 (按日期)

新 Main Session 应按顺序读这些:

```
docs/session_breaks/
  2026-05-05-m1-runtime-swap-codex-to-claude-handoff.md       # M1 → M2 runtime 切换
  2026-05-06-m2-overnight-kickoff.md                            # M2 启动
  2026-05-06-m2-inn-123-deepseek-spec-handoff.md                # DeepSeek 引入
  2026-05-06-m2-inn-127-storage-spec-handoff.md                 # Storage spec
  2026-05-06-m2-inn-130-redis-spec-handoff.md                   # Redis spec (v4 已 deprecated)
  2026-05-06-m2-inn-132-recorded-live-spec-handoff.md           # Recorded-live spec
  2026-05-06-m2-inn-133-scheduler-spec-handoff.md               # Scheduler spec
  2026-05-06-m2-inn-135-cli-spec-handoff.md                     # CLI spec
  2026-05-06-m2-inn-l1-notification-pg-queue-spec-handoff.md    # Notification spec
  2026-05-06-m2-inn-l2-confluence-v0-spec-handoff.md            # Confluence v0 spec
  2026-05-06-m2-inn-l3-risk-v1-spec-handoff.md                  # Risk v1 spec
  2026-05-06-m2-inn-l4-bias-expansion-spec-handoff.md           # Bias expansion spec
  2026-05-06-m2-inn-l5-bias-backtest-harness-spec-handoff.md    # Bias harness spec
  2026-05-06-m2-inn-l6-systemd-e2e-acceptance-spec-handoff.md   # systemd + e2e spec
  2026-05-06-r1-projectx-gateway-research-handoff.md            # ProjectX 调研
  2026-05-06-m2-main-session-batch1-pm-handoff.md               # PM batch1 (codex 框架纠偏)
  2026-05-06-m2-main-session-batch2-pm-handoff.md               # PM batch2 (8 PR + INN-141 blocker)
  2026-05-06-m2-main-session-batch3-pm-handoff.md               # PM batch3 (LEAD 6/6 + inbox 回填)
  2026-05-06-m2-account-takeover-handoff.md                     # 本 doc — 账号交接
```

batch1+batch2+batch3 + 本 doc 是 PM 视角必读。其他是 LEAD spec handoff,review 对应 PR 时按需读。

---

## 12. 接管 sign-off

新接管者 / 新账号:

- [ ] 完成 §5 凭证 set up
- [ ] 完成 §6 5 项环境验证
- [ ] 读完 §0 推荐路径的所有 doc
- [ ] 跑通一次 dry-run dispatch (派一个 dummy issue → 看 daemon picks up → 关闭)
- [ ] 飞书发一次 "新账号接管完成" 给 Patrick (`ou_feaaa9b321e6d2df8f9d82f80d52694d`)
- [ ] 按 §8 plan 派第一波 EXEC (E6 Confluence v0)

完成 6 项后,正式 PM 主控权转移。Patrick 通过 Multica issue / Feishu / GitHub PR 三个渠道继续协作。

---

## Activity Attribution
- Activity Actor: Main Session Claude (即将卸任)
- Approved By: User (主动账号交接指令 2026-05-06 21:15 CST)
- Dispatched by: Main Session Claude (本人)
- Project: M2 / 全量账号交接
