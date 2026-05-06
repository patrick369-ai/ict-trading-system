# M2 INN-137 Notification 层 spec — handoff (PG durable queue + Feishu webhook)

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Current task time: 2026-05-06 17:11:55 CST / `2026-05-06T17:11:55+08:00`
- Issue: `INN-137`（Multica issue id `01365fe5-7360-458c-9c6b-d085a8528970`）
- Branch: `agent/ict-architecture-lead/0fac9b97`
- Output: `docs/m2/notification_layer_contract.md` v0（1250 行）+ 本 handoff
- Status: spec drafted；status = `in_review` 等 Main Session review/merge → dispatch INN-EXEC-N1 / N2

---

## 1. Self-question 4 答（LEAD 必须先答）

### Q1 — production-grade?（单实例 paper-live 单 worker 是否够？多 worker 抢锁 SKIP LOCKED 的并发模型是否清楚？）

**答**：v0 single-instance paper-live 配 `worker.parallelism=1` 已够（单 trader / 单飞书 chat / 1m bar 频率下 enqueue 流量 < 10 / hour，单 worker poll 1s 间隔轻松 drain）。但 schema / 索引 / SQL 已经为多 worker 准备：

- 主表 `notification_queue` 加 partial index `(status, next_retry_at) WHERE status='pending'` 让 hot query 高效
- claim 使用 PG 标准 work queue pattern：`WITH eligible AS (... FOR UPDATE SKIP LOCKED LIMIT N) UPDATE ... FROM eligible RETURNING ...` 一事务原子 mark `claimed`
- `claimed_at` / `claimed_by` 字段记 worker identity 用于 stuck claim 排查（v0 不做 auto sweep，runbook 锁手动 SQL reset 阈值 5min）
- 多 worker 抢锁矩阵显式列在 spec §4.4，integration test §8.3 多 worker fixture 验证 disjoint claim
- 多机 / 多 process leader election 是 future（CCR 触发 = "paper-run 单进程 → 多机部署"）

### Q2 — 加速产品?（paper-live 出错告警必备，blocker on 上线？）

**答**：是 blocker。paper-live 跑起来后必备：

- `position_sl_hit` (critical) — 单笔 SL 触发必须人能立刻知道，否则数据丢失 = 盲跑
- `system_error` (critical) — daemon 异常 / freshness 越阈值 / DLQ 涨势必须 page
- `setup_armed` / `setup_filled` (warning) — 入场节奏 review 必备
- `position_eod_force_close` (urgent) — NY 16:00 强平后给汇总
- `daily_pnl_summary` (info) — 每日收盘报告

没这一层 = 飞行中没仪表板。所以 paper-live 上线前必须 ready；本 spec 是为 INN-EXEC-N1 / N2 做 contract 锁定。

### Q3 — 终态 vs 偷懒?（PG durable queue 是终态；v0 不引外部 broker / queue service？）

**答**：v0 PG durable queue 是 MVP 终态：

- production_tech_stack v4 §1 + §2.8 已锁 "PG durable queue 替代 Redis"，理由是 single-instance asyncio app 不需要 cross-process pub-sub / queue service；PG 的 `SELECT FOR UPDATE SKIP LOCKED` 是 Discord / GitLab / Sidekiq 同级别的成熟 work queue pattern（行业证据见 v4 self-correction 段）
- v0 不引 RabbitMQ / SQS / Redis Streams / Kafka — 这些都是 distributed pub-sub，1 trader / 1 paper account 用不上
- DLQ 落 PG `notification_dlq` 表（既存，storage A1 已 merge），不引 Redis DLQ + bridge 双写
- 升 multi-process / 多机部署时（future CCR）切 transport 是 cross-spec drift，spec §10 显式 flag

不算偷懒：

- spec 1250 行覆盖 entity / producer / worker / channel adapter / migration / config / observability / test / INN-EXEC 切分 / cross-spec drift / CCR 触发
- backoff / retry / DLQ / idempotency / dedup 全部生产级行为锁定
- worker crash 不丢消息（integration test §8.3 显式覆盖）
- multi-worker schema 已就绪，未来切多 worker 不改 schema

### Q4 — 我的 spec 是否过度?（Feishu webhook 已在 handoff scripts；v0 只规范 enqueue / worker / retry / DLQ）

**答**：spec 严格守住 v0 边界，没过度：

- channel adapter v0 仅 `FeishuWebhookAdapter`，Telegram / Slack / Email / Discord 全部留 v1（spec §1.2.1 / §11.1 显式 deferred）
- Feishu rich card / interactive card / @ 语法不实施，v0 只纯文本（spec §1.2.3 / §11.2）
- 不实施 cross-process leader election / auto sweep / replay tool / rate limit / drop-on-overload（§1.2.4-7 / §11.3-6）
- 不实施 OpenTelemetry / tracing / Loki shipping（§11.9 / §11.12）
- producer 接入业务路径**不在本 spec scope**（§1.2.14 / §11.13）— bias_engine / setup_engine / trade_manager 怎么 call enqueue 由各业务模块 EXEC 决定
- 不私改其他 spec — redis / scheduler / storage spec drift 全部 §10 flag 给 Main Session CCR，不偷塞修改进 PR

唯一"看起来重"但实际是 v0 必备的部分：

- 双表方案（queue 主表 + 既存 DLQ）= 复用 storage A1 既存 schema 不动 + 新 0005 migration 一张 queue 表
- prometheus metrics 6 个（queue_depth / dlq_depth / send_latency / retry_count_total / send_outcome_total / worker_running / enqueue_total）= CLI `/metrics` scrape 必需
- audit_log 写 enqueue / send / DLQ 三 stage（§6.4）= 与 storage spec audit_log 表对齐，不引新审计表
- backoff 指数表 4 阶（60s / 5min / 30min / 2h）= 默认值合理；caller 可 yaml override

---

## 2. 现状调研

### 2.1 已 merge 的 baseline

| commit | PR | 内容 |
| --- | --- | --- |
| `b47e8e4` | #80 | M2 INN-135 CLI layer spec — `paper-run` daemon lifecycle / FastAPI /metrics + /health + /version / `notification_lifecycle` try-import wire |
| `8c80c07` | #76 | M2 INN-133 Scheduler layer spec — APScheduler 3 + PG jobstore + 8 cron job + `SchedulerDeps` |
| `8f025f0` | #75 | M2 INN-130 Redis layer spec — pre-v4 drop；queue / pub-sub / cache 三类用途 |
| `62f44f1` | #78 | M2 INN-127 [A1] Storage A1 — PG schema + extensions + hypertable + Alembic init + 6 tables（含 `notification_dlq`）|
| `2f103d4` | #77 | M2 production_tech_stack v4 — drop Redis from MVP scope |

`storage_layer_contract.md` v0 §2.2 既存 `notification_dlq` schema：

| column | type |
| --- | --- |
| `id` | UUID PK |
| `event_kind` | TEXT NOT NULL indexed |
| `urgency` | TEXT NOT NULL |
| `payload` | JSONB NOT NULL |
| `error_class` | TEXT NULL |
| `error_message` | TEXT NULL |
| `attempt_count` | INTEGER NOT NULL DEFAULT 0 |
| `last_attempted_at` | TIMESTAMPTZ NULL |
| `resolved_at` | TIMESTAMPTZ NULL |
| `enqueued_at` | TIMESTAMPTZ NOT NULL indexed |
| `inserted_at` | TIMESTAMPTZ NOT NULL DEFAULT now() |

→ 本 spec **直接复用，不改**。

### 2.2 现有 Feishu 实施

repo 内有 `scripts/notify_feishu.py`（用 Lark **OpenAPI** + tenant_access_token + IM API），与 yaml `feishu.webhook` incoming webhook 路径**不同**：

- OpenAPI 路径：要 `app_id` + `app_secret` + token 刷新 + 任意 `oc_*` / `ou_*` / `on_*` target
- Webhook 路径（v0 spec）：URL 即鉴权，固定 chat，POST one-shot

`config/notification.yaml` 现存形态：

```yaml
notification:
  primary: feishu
  feishu:
    webhook: !env FEISHU_BOT_WEBHOOK
  urgency_routing:
    info:     [feishu]
    warning:  [feishu]
    urgent:   [feishu]
    critical: [feishu]
```

→ v0 spec 选 **webhook 路径**（与 yaml 对齐 + 切面更小 + Patrick 已用过 incoming webhook），retire OpenAPI 脚本。spec §5.5 详 trade-off。

### 2.3 v4 drop-Redis 后的 cross-spec drift

| spec | 段落 | drift |
| --- | --- | --- |
| `redis_layer_contract.md` v0 §4.2 / §4.3 / §4.4 | Queue Layer / DLQ → PG bridge / Notification dispatcher | v4 drop Redis 后整段 deprecated |
| `redis_layer_contract.md` v0 §5.2 | `events:notification:dlq` channel | v4 drop 后 alert 总线需要替代物（spec §10.3 决议放 audit_log warn + Prometheus alert，不重定义 pub-sub） |
| `scheduler_layer_contract.md` v0 §3.2 / §7.2 | `SchedulerDeps.redis_queue` 字段 / alert path 用 `RedisQueue.push` | v4 drop 后应改 `notification_client: NotificationClient` + `await deps.notification_client.enqueue(...)` |
| `cli_layer_contract.md` v0 §3.4 | `notification_lifecycle` try-import wire | 无 drift；CLI spec 已主动 wire `PgQueueWorker.from_config(cfg.notification, storage=storage)` |
| `scripts/notify_feishu.py` | repo 文件 | N1 落地后 retire（N2 或 follow-up PR 删） |

本 spec **§10 显式 flag 全部 drift**，不私改其他 spec / 不偷塞修改进 PR。CCR 治理由 Main Session Claude。

### 2.4 production_tech_stack v4 §2.8 锁定方向

```
Notification = Feishu webhook + PG durable queue + DLQ (v4 update; was Redis)
```

依据：

- 单进程 asyncio app 不需要 cross-process queue
- PG `SELECT FOR UPDATE SKIP LOCKED` 是 Discord / GitLab / Sidekiq 同级别 work queue pattern
- DLQ 落 PG `notification_dlq` 表已就绪
- Patrick 已用 Feishu webhook（HANDOFF 脚本验证过 IM 推送可达）

---

## 3. 写域 vs 不动

### 3.1 本 spec 写域

- ✅ `docs/m2/notification_layer_contract.md`（新建，1250 行）
- ✅ `docs/session_breaks/2026-05-06-m2-inn-l1-notification-pg-queue-spec-handoff.md`（本文）

### 3.2 不动

- ❌ 不改任何 src/ 代码
- ❌ 不改 `docs/m2/storage_layer_contract.md` / `scheduler_layer_contract.md` / `redis_layer_contract.md` / `cli_layer_contract.md` / `production_tech_stack.md`（drift 由 Main Session CCR 治理，本 spec §10 flag）
- ❌ 不改 `docs/m1/contracts.md` / `instructions/SOUL.md` / `Project_Memory_and_Strategy.md`
- ❌ 不开 EXEC issue（impl 由 Main Session 在 spec PR review 后 dispatch）
- ❌ 不引 Redis（v4 已 drop）
- ❌ 不引外部 queue（RabbitMQ / SQS / Kafka）— v0 单 instance 用 PG 就够
- ❌ 不实现 multi-channel（Telegram / Slack / Email）— v0 只 Feishu webhook；multi-channel 留 v1
- ❌ 不删 / 不改 `scripts/notify_feishu.py`（保留到 N1 落地后 follow-up PR retire）
- ❌ 不动 `config/notification.yaml`（spec 锁 §7.1 新 shape，但实施改动属 N1 写域）

---

## 4. dispatch 建议（Main Session Claude 在 spec PR merge 后照此创建 EXEC issue）

### 4.1 INN-EXEC-N1 [FLOW] queue + worker + Feishu adapter + unit test

Owner: `ict-trading-flow`

**写域**：spec §9.1 列全（`migrations/versions/20260506_0005_create_notification_queue.py` + `src/ict_trader/notification/` 全套 module + `config/notification.yaml` 新 shape + `.env.example` 加 `FEISHU_BOT_WEBHOOK=` placeholder + `tests/unit/notification/` 7 个 test 文件 + `pyproject.toml` 加 `respx>=0.21`）。

**不动**：scheduler / storage / cli / 业务 engine 模块 / `docs/m1/contracts.md` / `scripts/notify_feishu.py`（保留到 follow-up PR retire）。

**验收**：spec §9.1 验收清单 8 项全 pass。

**前置条件**：

- 本 spec PR review/merge 完成
- storage A1（commit `62f44f1`）已 merge（已就绪 ✅）
- `FEISHU_BOT_WEBHOOK` env 由 Patrick 在本地 `.env` 填实际飞书 incoming webhook URL（spec 不锁此值 + acceptance test 用 respx mock 不需要真 URL）

**典型陷阱（提示给 ict-trading-flow）**：

- `SELECT ... FOR UPDATE SKIP LOCKED` 必须用 SQLAlchemy 2 的 `select(...).with_for_update(skip_locked=True)` 或 raw `text()`；不要漏 `SKIP LOCKED` 让 worker 阻塞
- `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id` 在 SQLAlchemy 2 用 `postgresql.insert(...).on_conflict_do_nothing(index_elements=["idempotency_key"]).returning(...)`；caller 必须 fetchall 判 RETURNING 是否空
- Pydantic v2 `frozen=True` + `extra="forbid"` 是 spec hard 约束；entity 不能 mutate，repo 层用 model_copy 替换字段
- Feishu webhook URL 永不进 log / Prometheus label / audit_log context；所有 error_message 走 `repr(exc)[:512]` redaction
- `respx>=0.21` async-friendly；`httpx-mock` 不太兼容，N1 推荐 respx
- `tests/unit/notification/test_worker.py` 用 fake adapter（在 SQLite in-memory）覆盖 dispatch_batch 三路径（OK / transient / permanent）；多 worker SKIP LOCKED 场景**留给 N2** integration test，单测不能跑

### 4.2 INN-EXEC-N2 [QA] integration acceptance + worker crash 不丢消息 + runbook

Owner: `ict-qa-replay`

**写域**：spec §9.2 列全（`tests/integration/notification/` 5 个 test 文件 + `tests/acceptance/test_notification_smoke.py` + `docs/m2/runbook_notification.md`）。

**不动**：N1 写域 / 业务模块 / contract 文档。

**验收**：spec §9.2 验收清单 4 项全 pass。

**前置条件**：

- N1 review/merge 完成
- docker `timescale/timescaledb-ha:pg16` 本地起 + `alembic upgrade head` 含 0005 migration
- pytest-postgresql 已在 dev extra（storage spec §7.4 已加）

**典型陷阱（提示给 ict-qa-replay）**：

- 多 worker SKIP LOCKED 矩阵：用 2 个 `asyncio.Task` 起 2 worker fixture，断言 disjoint claim（每个 row 仅一个 worker 拿到）；不要用真 process（pytest fixture 复杂度爆炸）
- worker crash 模拟：用 `asyncio.CancelledError` 在 mid-send 中断 + 手动 SQL `UPDATE ... SET status='pending'` 模拟 sweep；不要真 SIGKILL（pytest 跨 process 难度）
- freezegun + asyncpg：freezegun 不能 freeze PG 内 `now()` 返回值；retry 时间窗 test 必须用 SQL `... AND next_retry_at <= '<frozen_time>'::timestamptz` 显式注入 frozen time，或用 `asyncio.sleep(0)` + 手动 `UPDATE next_retry_at = now() - interval '1 second'` 推前
- DLQ 跨表事务：`INSERT INTO notification_dlq + DELETE FROM notification_queue` 必须同一 SQLAlchemy session；半态泄漏断言用 `assert queue_count + dlq_count == initial`（守恒）
- runbook 必须涵盖 spec §6.3 alert 阈值表 + §4.6 stuck claim SQL + sent row gc 时机

### 4.3 后续业务 producer 接入（不在本 spec 切分范围）

业务模块（`bias_engine` / `setup_engine` / `risk_engine` / `trade_manager`）调 `NotificationClient.enqueue` 的具体路径**不在本 spec scope**：

- `setup_engine` 在 setup_armed 时 enqueue → 由 `INN-setup-engine-notification` 单独 EXEC issue 落
- `trade_manager` 在 SL/TP/EOD 时 enqueue → 由 `INN-trade-manager-notification` 单独 EXEC issue 落
- `system_error` enqueue 由各 module 自带（catchall handler）→ 由 `INN-observability-notification` 一并落

Main Session Claude 在 N1 / N2 落地后按 paper-live 风险优先级 dispatch（建议优先级：`trade_manager.position_sl_hit` (critical, paper blocker) > `setup_engine.setup_armed` (warning) > `system_error` (critical, infra 一并) > `daily_pnl_summary` (info, 收盘前)）。

### 4.4 Cross-spec drift CCR 建议

由 Main Session Claude 单独发起 CCR：

1. **CCR-A**：`scheduler_layer_contract.md` v0 §3.2 `SchedulerDeps.redis_queue` 改 `notification_client: NotificationClient` + §7.2 alert path 走 `enqueue` — 触发 scheduler EXEC-S2 内联落地
2. **CCR-B**：`redis_layer_contract.md` v0 §4 全段标 deprecated（指向本 spec）+ §5.2 `events:notification:dlq` 段标 deprecated — 不删 spec 文件，留作 future multi-process / HA 阶段 reference
3. **CCR-C**：`storage_layer_contract.md` v0 §8.1 `/health` JSON shape 中 `cache: {...}` 字段（v4 已 drop）的同步 — CLI spec §4.3 已删，storage spec 文本待 minor revision

CCR-A 优先（scheduler EXEC-S2 已在 dispatch 队列）；CCR-B / C 不阻塞 paper-live。

---

## 5. spec 关键设计决策摘要（review 时重点看）

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| Schema 形态 | 双表（`notification_queue` 主表 + 既存 `notification_dlq`） | 复用 storage A1 schema 不动；hot path 索引清晰；DLQ row 不污染 query plan |
| Idempotency | producer 提供 `idempotency_key` + UNIQUE 索引 + `INSERT ON CONFLICT DO NOTHING RETURNING id` | DB 层原子 dedup；caller 不需自己锁 |
| Backoff | 默认 `[60, 300, 1800, 7200]` (1min / 5min / 30min / 2h)；yaml override；retry_count 索引 cap | 简单可推理；critical 总延迟 ~6h45min（max_retry=6）符合 paper-live 容忍 |
| Failure semantics | 4xx → DLQ；5xx / network / timeout → retry；timeout 10s | 4xx 重试无意义（payload / 鉴权错）；5xx retry 友好 |
| Channel adapter | Protocol + `FeishuWebhookAdapter`（v0 唯一）+ `ChannelAdapterRegistry` | 未来加 Telegram / Slack 形态已锁；v0 不引复杂度 |
| Feishu 路径 | incoming webhook（URL only），retire OpenAPI 脚本 | yaml 已对齐；切面小；Patrick 用过 |
| Worker model | 单进程 asyncio loop + `parallelism=1`（v0）；schema 已支持多 worker（future） | single-instance MVP 够用；不锁死多机扩展 |
| Stale claim | v0 不做 auto sweep；runbook 锁手动 SQL reset | single worker 概率低；自动 sweep 在无 leader election 下危险 |
| Sent row retention | `status='sent'` 留 7 天 + future ops gc | 排障 + Prometheus scrape；不立刻 DELETE |
| `urgency` 默认 max_retry | info=1 / warning=3 / urgent=4 / critical=6 | critical 总 retry 时长合理；info 不长尾 |
| DLQ 路径 | `INSERT INTO notification_dlq + DELETE FROM notification_queue` 同事务 | 守恒；半态泄漏用 `queue_count + dlq_count == initial` 断言 |
| Audit | enqueue / send / DLQ 三 stage 写 `audit_log`；`payload` 不进 audit context | 防 PII / 价格 leak；只 metadata + `correlation_id = notification_id` 串联 |
| Cross-spec drift | spec §10 列全；不私改其他 spec | 守 LEAD 边界；CCR 由 Main Session 治理 |

---

## 6. spec 与 v4 / 其他 spec 一致性自检

- ✅ 与 `production_tech_stack.md` v4 §2.8 "Feishu + PG durable queue + DLQ" 方向一致
- ✅ 与 `storage_layer_contract.md` v0 §2.2 既存 `notification_dlq` schema 100% 复用，**不改 schema**
- ✅ 与 `storage_layer_contract.md` v0 §3.5 `TIMESTAMPTZ` / `JSONB` 编码约束一致
- ✅ 与 `cli_layer_contract.md` v0 §3.4 `notification_lifecycle` import path + try-import skip 兼容（spec §10.6）
- ✅ 与 `cli_layer_contract.md` v0 §4.3 `/health` notification_worker 段字段对齐（spec §6.2）
- ✅ 与 `cli_layer_contract.md` v0 §5.4 lifecycle wire (`PgQueueWorker.from_config(cfg.notification, storage=storage)`) 兼容（spec §4.1）
- ✅ 与 `scheduler_layer_contract.md` v0 §1.1 "scheduler 不接管 retry"语义一致（spec §1.3.10）
- ⚠️ 与 `redis_layer_contract.md` v0 §4 / §5 不一致 — v4 drop 后已 deprecated；spec §10.1 / §10.3 显式 flag
- ⚠️ 与 `scheduler_layer_contract.md` v0 §3.2 `SchedulerDeps.redis_queue` 不一致 — v4 drop 后应改 `notification_client`；spec §10.2 显式 flag

---

## 7. 后续 conversation handoff（next session 续接 SOP）

如果本 session 死掉 / Main Session Claude 重新拾起：

1. 读本 handoff（最新进度）
2. 读 `docs/m2/notification_layer_contract.md`（spec v0 内容）
3. 读 issue `INN-137`（assignee 状态 / comment）— `multica issue get 01365fe5-7360-458c-9c6b-d085a8528970 --output json`
4. 读 PR（如已开）— `gh pr list --search "INN-137"` 或 `git log --oneline agent/ict-architecture-lead/0fac9b97`
5. 决定下一步：
   - 如 spec PR 等 review → 等 Main Session 给 review comment
   - 如 spec PR merged → dispatch INN-EXEC-N1（按 §4.1 写域 / 验收）
   - 如 N1 in-flight → 等 N1 PR review
   - 如 N1 merged → dispatch INN-EXEC-N2 + follow-up PR retire `scripts/notify_feishu.py`
   - 如 cross-spec drift CCR 触发（§4.4）→ 由 Main Session 单独发起，不属本 LEAD scope

---

## 8. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Project: M2 / Cross-cutting infra
