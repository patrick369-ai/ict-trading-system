# M2 Overnight Execution Kickoff

- Date: 2026-05-05 → 2026-05-06 overnight (CST)
- Activity Actor: `Main Session Claude`
- Approved By: User (instruction "后续请你有序推进完整链路的拉齐，明早我要看结果")
- Baseline: `a74eca2 Wire post-fill bar-step SL/TP/EOD monitor into paper-sim path (#64)`

## 1. Overnight Operating Directive (User 2026-05-05 23:xx CST)

Patrick 给主控 (`Main Session Claude`) 的 overnight 自主推进规则：

1. 决策时三问自己：
   - 这是生产级别的选择么？
   - 这样会加速我们产品落地么？
   - 这是为了终态，还是为了偷懒？
2. 自问完仍不能决策 → 飞书 push 给 Patrick
3. 主控不是代码实现者，每个 agent 守职责不越权
4. 多 review 现有代码实现是否在对的路径上；不被老 sprint 限制；结合 codex 最新实现 + 目标提出快路径但不失生产要求
5. 定期做 session_break 存档（codex 习惯）；文档与代码进展匹配

## 2. Current In-flight (3 streams parallel)

| Issue | Agent | Status | Stream | 说明 |
|---|---|---|---|---|
| INN-124 | ict-trading-flow | running | A | DeepSeek v4 pro impl per `llm_provider_contract.md` v0.1（Redis cache） |
| INN-125 | ict-architecture-lead | running | B (independent) | PDA vectorization + backtest harness LEAD spec |
| INN-126 | ict-qa-replay | todo (about to pick up) | A | Post-fill bar-step monitor acceptance + replay regression |

3 streams 写域 disjoint，3 agent 真并行。

## 3. Today Achievements (2026-05-05 / 早 2026-05-06)

| Time CST | Event | Commit |
|---|---|---|
| 17:13 | 5 M1 Agent runtime Codex → Claude | INN-118 smoke pass |
| 17:36 | M1 acceptance + M2 charter Lead drafts (INN-119/120) | (PR #57 closed redirected; PR #58 deferred) |
| 22:11 | INN-120 [M1→M2][LEAD] M1 acceptance evidence + M2 charter draft | done |
| 23:11 | INN-121 [M2][LEAD] post-fill spec | PR #60 merged `676dc6d` |
| 23:35 | INN-122 [M2][FLOW] post-fill impl dispatched | (running 50min) |
| 23:55 | INN-123 [M2][LEAD] DeepSeek spec | PR #63 merged `f6d9f37` |
| 00:18 | M2 architecture questions Q1-Q8 doc | PR #61 merged `51906be` |
| 00:24 | M2 production tech stack doc v1 | PR #62 merged `ab48a01` |
| 00:25 | INN-124 [M2][FLOW] DeepSeek impl dispatched (queued) | (now picked up by trading-flow) |
| 00:26 | M2 tech stack v2 (PG + pgvector + PDA vectorization) | PR #66 merged `c156b06` |
| 00:42 | INN-122 done; PR #64 post-fill impl | merged `a74eca2` |
| 00:43 | INN-123 v0.1 spec redirect to Redis cache (Lead self-correction) | PR #65 merged `4816f3e` |
| 00:46 | INN-125 [M2][LEAD][Stream-B] PDA vectorization spec dispatched | (running) |
| 00:48 | INN-126 [M2][QA] post-fill acceptance dispatched | (queued, picking up) |

## 4. Pending User Action

- ~/.deepseek.env → 复制到 project `.env` (sandbox 阻止主会话直接读 `~`)
  - Patrick 操作：`cp ~/.deepseek.env ~/InnerCircleTrader/ict-trading-system/.env.deepseek` 或 append 到 project `.env`
  - 影响：INN-124 DeepSeek impl 完成后的 smoke test 无法跑（unit test 仍 mock 跑，acceptance 不阻塞）

## 5. Plan for Tonight (Main Session Claude self-driven)

按完成事件触发下一动作：

- INN-126 完成 → review/merge → post-fill batch closed → Stream A 下一步：dispatch INN-LEAD-Storage spec (PostgreSQL + pgvector)
- INN-124 完成 → review/merge → DeepSeek 接入 closed → Stream A 进入 cache/scheduler 等后续 spec 串行
- INN-125 完成 → review/merge → dispatch INN-EXEC-B1a (numerical helpers) on ict-market-structure → 后续 B1b/c/d 串行

每完成一项：
1. session_break append 一条
2. Feishu push key event
3. apply 3-question self-gate before next dispatch

如遇:
- contract 不足需要 CCR
- 业务方向需要 Patrick 拍板
- ict-market-structure 实施时发现 Stream B 写域被迫 touch Stream A 写域

→ 立即 Feishu push + 暂停该 stream，不静默 hack。

## 6. Stream A 后续 Issue 队列（按依赖偏序）

按 `production_tech_stack.md` v2 §5 dispatch 顺序：

1. INN-127 [M2][LEAD] Storage spec (PostgreSQL + pgvector + asyncpg + SQLAlchemy 2 + Alembic)
2. INN-128 [M2][LEAD] Redis cache + queue + pub-sub spec (post storage)
3. INN-129 [M2][LEAD] APScheduler + jobstore PG spec
4. INN-130 [M2][LEAD] Typer CLI + FastAPI /metrics spec
5. INN-131 [M2][LEAD] structlog + prometheus_client observability spec
6. INN-132 [M2][LEAD] Feishu notification + DLQ spec
7. INN-133 [M2][LEAD] systemd 4 unit files spec

每项 LEAD spec 串行（lead agent `max_concurrent_tasks=1`）；spec 完成 → impl issue → ict-trading-flow 串行。

## 7. Stream B 后续 Issue 队列

post INN-125 LEAD spec merged：

1. INN-EXEC-B1a [M2][MARKET-STRUCTURE] numerical/ helpers + candles_to_arrays
2. INN-EXEC-B1b [M2][MARKET-STRUCTURE] PDA batch backends (13 detector)
3. INN-EXEC-B1c [M2][MARKET-STRUCTURE] backtest harness runner + HTML report
4. INN-EXEC-B1d [M2][QA] streaming/batch equivalence + perf acceptance + sample backtest report

## 8. Boundaries (no-go for overnight)

- ❌ 不接 broker / live broker / Tradovate live / TV paper / 真实订单
- ❌ 不接 Databento / live data feed / external API beyond DeepSeek (用 INN-124 v0.1 cache wrap)
- ❌ 不引入新 setup model（M2 严格 Unicorn + OTE）
- ❌ 不修改 SOUL / Project_Memory_and_Strategy / conflicts.md / 任何 ADR（除非 Patrick 显式批准）
- ❌ 不在主链路写域上做 Stream B 改动
- ❌ 不替 Patrick 做业务方向决策（金额 / 账户 / 风控参数 / 真实 broker / 真实 LLM call cost upper bound）
