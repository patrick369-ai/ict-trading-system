# M2 Notification Layer Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；`production_tech_stack.md` v4 已锁 PG durable queue + Feishu webhook 方向)
- Dispatched by: Main Session Claude
- Source: `docs/m2/production_tech_stack.md` v4 §2.8（commit `2f103d4`，drop Redis from MVP scope）+ §1 全栈表 + §3 已有组件；`docs/m2/storage_layer_contract.md` v0 §2.2 / §3.5 / §4 (PR #78 merged at `62f44f1`)，复用 `notification_dlq` schema 与 `INSERT ON CONFLICT` / `SELECT FOR UPDATE SKIP LOCKED` 行为约定；`docs/m2/scheduler_layer_contract.md` v0 §3.4 / §7.2 (PR #76 merged at `8c80c07`)，scheduler 不派"重投递"作业；`docs/m2/cli_layer_contract.md` v0 §3.4 / §5.4 / §5.5 (PR #80 merged at `b47e8e4`)，CLI lifecycle wire 点 + cross-spec drift 记录；`scripts/notify_feishu.py`（现有 handoff IM API 脚本，v0 后 retire）；`config/notification.yaml`（现有 Feishu webhook + urgency_routing 形态，v0 转 PG durable queue 形态）；`docs/m1/contracts.md`（M1 domain contracts，本 spec 不动）；`instructions/SOUL.md` §⓪ 工程能力（不依赖 TV / 单一出口链路 / 风控 1% 默认）。
- Investigation baseline: `b47e8e4 Draft CLI layer spec for M2 INN-135 (#80)`
- Current task time: 2026-05-06 17:11:55 CST / `2026-05-06T17:11:55+08:00`
- Status: Draft v0 for `INN-137`. spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow` / `ict-qa-replay`。

Revision history:

- v0 (2026-05-06 17:11 CST)：初版 spec。`production_tech_stack.md` v4 §2.8 把 Notification 层从 "Feishu + Redis retry queue + DLQ" 改为 "Feishu webhook + PG durable queue + DLQ" 后，本 spec 落地：（1）`NotificationMessage` Pydantic v2 entity（channel / event_kind / urgency / payload / occurred_at / idempotency_key / retry_count / next_retry_at / max_retry / status enum）；（2）双表方案 — 复用 `storage_layer_contract.md` §2.2 既存 `notification_dlq`（v0 不动 schema）+ Alembic 0005 migration 新增 `notification_queue` 主表（携带 `status` / `next_retry_at` / `claimed_at` / `idempotency_key` 字段，`SELECT ... FOR UPDATE SKIP LOCKED` 友好的索引），spec §2.2 详 trade-off；（3）`NotificationClient.enqueue(message) -> NotificationId` async producer + 幂等 key 设计；（4）`NotificationWorker.run_forever()` async loop + `SELECT ... FOR UPDATE SKIP LOCKED LIMIT batch_size` 批量取作业 + 指数退避（60s / 5min / 30min / 2h，可配）+ `retry_count >= max_retry` 移 DLQ；（5）`NotificationChannelAdapter` Protocol + v0 唯一实现 `FeishuWebhookAdapter`（incoming webhook URL，`!env FEISHU_BOT_WEBHOOK`）+ failure semantics（HTTP 4xx → DLQ；5xx / network / timeout → retry，timeout 默认 10s）；（6）prometheus_client metrics（`notification_queue_depth` / `notification_dlq_depth` / `notification_send_latency_seconds` / `notification_retry_count_total` / `notification_send_outcome_total`）；（7）`config/notification.yaml` 新 shape（保留 `urgency_routing` + `feishu.webhook`，新增 `worker` 子段：`poll_interval_seconds` / `batch_size` / `claim_timeout_seconds` / `max_retry` / `backoff_seconds_table`）；（8）测试策略 — unit 用 SQLite in-memory + fake adapter 覆盖 entity / producer / 退避 / DLQ 流转，integration 用 pytest-postgresql 多 worker 并发抢锁 + 真 SKIP LOCKED 语义；（9）INN-EXEC 切分 N1（schema + producer + worker + Feishu adapter + unit test）/ N2（integration + acceptance + worker crash 不丢消息 + runbook）；（10）§5 cross-spec drift flag list — `redis_layer_contract.md` retry queue / DLQ 段已 deprecated per v4 / `scheduler_layer_contract.md` `SchedulerDeps` 中 `redis_queue: RedisQueue` 字段应改 `notification_queue: NotificationClient` / `scripts/notify_feishu.py` 迁入 src 后 retire；不私改其他 spec，CCR 治理由 Main Session Claude。

---

本文是 Notification 层跨 context contract — 它把"业务 engine 想发出去的事件"转成"飞书 chat 收到的消息"，并保证：进程崩溃 / 网络抖动 / Feishu 暂时 5xx / worker 重启都不会让 critical 事件（`position_sl_hit` / `system_error`）静默丢失。本 spec 不替代 `docs/m1/contracts.md`（M1 domain contract，notification 不属业务实体），不替代 `docs/m2/storage_layer_contract.md`（`notification_queue` / `notification_dlq` schema 由 Alembic migration 管理但语义 owner 在本 spec），不替代 `docs/m2/cli_layer_contract.md`（lifecycle wire / `paper-run` daemon 启动顺序 owner 在 CLI spec，本 spec 仅锁 `PgQueueWorker` public 接口形态）。

Notification 是 cross-cutting infrastructure，**不属业务语义**。它不读 detector 私有结构、不替业务做交易决策、不替业务决定告警等级（`urgency` 由 producer 在 `enqueue` 时显式指定 + `urgency_routing` yaml 决定 channel）。它只承担"durable enqueue → batch claim → channel send → retry / DLQ"四件事。任何修改 `NotificationMessage` / `NotificationClient` / `NotificationWorker` / `NotificationChannelAdapter` 接口签名或语义的变更必须先走 CCR；任何新增 channel adapter 类型可在 PR 内更新 `config/notification.yaml` `urgency_routing` + 本 spec §4.2 表，不需要 CCR；新增 `event_kind` 不需要 CCR（producer 自由命名，但 spec §3.3 锁定命名约束）。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **PG durable queue 替代 Redis queue**（per `production_tech_stack.md` v4 §1 / §2.8）：使用 PostgreSQL 16 普通 PG 表 `notification_queue`（新建，本 spec §2 锁定 schema）+ 既存 `notification_dlq`（per `storage_layer_contract.md` §2.2，**不动**）；`SELECT ... FOR UPDATE SKIP LOCKED LIMIT n` 取 batch；single-instance MVP 单 worker 足够，多 worker 抢锁的并发模型在 §4.4 锁定（v0 配 `worker.parallelism=1` 但 schema / 索引 / 锁语义已为多 worker 准备）。
2. **NotificationMessage entity**（Pydantic v2，`src/ict_trader/notification/types.py`）：channel / event_kind / urgency / payload / occurred_at / idempotency_key / retry_count / next_retry_at / max_retry / status enum / dedup window. spec §3.1 详。
3. **NotificationClient producer 接口**（`src/ict_trader/notification/client.py`）：`async def enqueue(message: NotificationEnqueueRequest) -> NotificationId`，幂等通过 `idempotency_key` UNIQUE 索引 + `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`；caller 拿到 `NotificationId` 用于查询 `status`。spec §3 详。
4. **PgQueueWorker async loop**（`src/ict_trader/notification/worker.py`）：`run_forever()` 启动后 `loop`：`SELECT ... FOR UPDATE SKIP LOCKED` 取 batch → 调 `NotificationChannelAdapter.send(...)` → 成功 mark `sent` → 失败 bump `retry_count` + 写 `next_retry_at` exponential backoff → `retry_count >= max_retry` 移 `notification_dlq`。spec §4 详。
5. **NotificationChannelAdapter Protocol**（`src/ict_trader/notification/channels/base.py`）：`async def send(message: NotificationMessage) -> SendResult`；v0 唯一实现 `FeishuWebhookAdapter`（`src/ict_trader/notification/channels/feishu.py`），httpx async client，timeout 10s，4xx → `SendOutcome.permanent_failure`、5xx / 网络 / 超时 → `SendOutcome.transient_failure`。spec §5 详。
6. **Failure semantics**：Feishu HTTP 4xx (payload 错 / 鉴权错) → 直接进 DLQ，不 retry（重试无意义且会泄漏告警噪音）；5xx / `httpx.NetworkError` / `httpx.ReadTimeout` / `httpx.ConnectError` → retry。`retry_count >= max_retry`（默认 4）后无论错误类型一律入 DLQ。spec §5.3 详。
7. **Exponential backoff 调度表**（v0 默认，可 yaml override）：`60s / 300s / 1800s / 7200s`（1min / 5min / 30min / 2h）；`retry_count` 索引 backoff 表，超 table 长度 cap 在最后一项；`next_retry_at = now() + backoff_seconds_table[min(retry_count, len-1)]`。spec §4.5 详。
8. **Observability**（per `cli_layer_contract.md` §4.3 `/metrics` endpoint scrape 字段）：prometheus_client metric `notification_queue_depth` / `notification_dlq_depth` / `notification_send_latency_seconds` / `notification_retry_count_total` / `notification_send_outcome_total{outcome,channel,event_kind}` + `notification_worker_running` Gauge。spec §6 详。
9. **Audit**：每次 enqueue / send / DLQ 移动写 `audit_log` 表（per `storage_layer_contract.md` §2.2，`stage="notification"`）；`notification_id` 进 `subject_id` / `correlation_id`；payload 不进 audit context（防止 PII / 敏感价格 leak），仅 metadata（`event_kind` / `urgency` / `attempts` / `outcome`）。spec §6.4 详。
10. **Config**（`config/notification.yaml` 新 shape）：保留现有 `primary` / `feishu.webhook` / `urgency_routing`，新增 `worker` 子段（`poll_interval_seconds` / `batch_size` / `claim_timeout_seconds` / `max_retry` / `backoff_seconds_table`）+ `dedup` 子段（`window_seconds`）。spec §7 详。
11. **Test 矩阵**：unit 用 SQLite in-memory + 模拟 channel adapter 覆盖 entity / producer / worker 业务路径；integration 用 `pytest-postgresql` + `timescale/timescaledb-ha:pg16` 真 PG 验证 `SELECT ... FOR UPDATE SKIP LOCKED` 多 worker 并发抢锁、`INSERT ON CONFLICT` 幂等、`next_retry_at` 时间窗滚动、worker crash mid-send 后消息不丢；acceptance 验证 paper-live 端到端 enqueue → 真 webhook（mock httpx fixture）→ DLQ 流转。spec §8 详。
12. **CCR-free 增量空间**：在 `config/notification.yaml` 增减 `event_kind` / 调整 `urgency_routing` channel list / 调整 `backoff_seconds_table` 默认值，无需 CCR；新增 channel adapter 类型（如 Telegram / Slack）必须先在 `src/ict_trader/notification/channels/` 添加 module + 更新 spec §5.2 + 加入 `urgency_routing`。
13. **Single instance MVP boundary**：单 paper-run daemon = 单 worker（v0）；spec 锁的"多 worker 抢锁"语义是为 future（多 paper account / 多机部署）做的形态保留，不是 v0 必须落地的部署形态。CCR 触发 = "paper-run 单进程 → 多进程 / 多机部署"。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **Multi-channel adapter**：v0 仅 `FeishuWebhookAdapter`；Telegram / Slack / Email / SMS / Discord 留 v1。`NotificationChannelAdapter` Protocol 形态已锁，新增 channel 走 PR + spec §5.2 表更新即可，但**不在 v0 落地**（per issue "不负责范围"）。
2. **Feishu OpenAPI（tenant_access_token + IM API）路径**：现有 `scripts/notify_feishu.py` 走 OpenAPI，**v0 retire**，新 spec 仅支持 incoming webhook（URL only，与 `config/notification.yaml feishu.webhook: !env FEISHU_BOT_WEBHOOK` 对齐）。两者形态不同（webhook 不需 access token，但只能发到固定 chat；OpenAPI 灵活但要 token + Lark App credentials）。spec §5.5 详 trade-off。
3. **Feishu rich card / interactive card / @ 语法**：v0 仅纯文本（`msg_type: text`）；rich card / interactive card / `@all` / `@open_id` 留 v1。yaml 已存在的 `urgency: urgent / critical "含 @所有人"` 注释 v0 解释为"消息文本前缀加 `[CRITICAL]` / `[URGENT]` 标签"，不调用 Feishu @ 语法。
4. **Cross-process worker leader election**：`SELECT ... FOR UPDATE SKIP LOCKED` 是 PG row-level lock，天然支持多 worker 并发抢；但 v0 single-instance daemon 只跑 1 worker。多机部署时的 process supervisor / leader election 由 systemd / k8s 决定，不在 spec scope。
5. **Notification replay / re-send tool**：v0 不提供"把已 sent / DLQ 的消息重发"工具；故障排查时通过 SQL `UPDATE notification_dlq SET resolved_at = NULL ...` + 手动 enqueue 即可。replay UI 留 future ops tool。
6. **Rate limit / 限流 / batch send**：飞书 webhook 没有官方 RPM / TPM 限制（incoming webhook 容忍较宽），v0 不引限流。如未来发现 burst alert 触发飞书侧限流，单独 issue 引入 leaky bucket。
7. **Notification de-prioritization / drop-on-overload**：v0 不做"队列爆满时丢 low urgency"；critical 事件不能丢，spec 锁定全部入队 + worker 慢消化。如果 queue depth > N（spec §6.3 锁阈值）→ alert，不自动 drop。
8. **Cross-engine notification dedup beyond idempotency_key**：v0 仅依赖 producer 显式提供 `idempotency_key` + `dedup_window_seconds`；不做"内容指纹自动 dedup"（如 SHA256 of payload）。这是 producer 责任。
9. **Persistent message body version migration**：`payload` 是 JSONB，schema-less；如未来需要"按 payload 版本路由"由 producer 自带 `payload_version` 字段，spec 不强制。
10. **Telemetry / log shipping to Loki / Datadog**：metric / structlog 写本地，shipping 由 INN-Observability batch 决定（per `production_tech_stack.md` §2.5）。
11. **Encryption at rest / TLS in transit**：PG row 加密 / Feishu webhook URL TLS（飞书侧默认 https）由 storage / Feishu 平台保证；spec 不重复锁。webhook URL 是 secret（`!env`），永远不进 git / log。
12. **Real broker order alert routing**：broker side fill confirmation → `position_sl_hit` / `tp_hit` event 是 trade_manager 责任，notification 只接收已转换好的 `NotificationEnqueueRequest`；不动 trade_manager 业务语义。
13. **Distributed tracing / OpenTelemetry span**：v0 用 structlog `correlation_id` 串联 audit / log；OpenTelemetry span 留 future（per `production_tech_stack.md` §2.5 deferred）。
14. **业务 producer 实施**：`bias_engine` / `setup_engine` / `risk_engine` / `trade_manager` 调用 `NotificationClient.enqueue` 的具体业务路径**不在本 spec scope**；spec 仅锁 `NotificationEnqueueRequest` shape 与 `event_kind` 命名约束（§3.3），调用点由各业务模块 spec / EXEC issue 各自落地。

### 1.3 不变量

1. **Notification 是 cross-cutting infrastructure**，不读 detector 私有结构、不替业务做交易决策、不替业务决定 `urgency`。`urgency` 由 producer 显式传入；`event_kind` 由 producer 命名（spec §3.3 命名约束）；channel routing 由 yaml `urgency_routing` 决定。
2. **Caller transparency**：业务模块通过 `NotificationClient.enqueue` 接入；不感知 PG / asyncpg / SQLAlchemy 2 / `SELECT ... FOR UPDATE SKIP LOCKED` / Feishu webhook payload 细节。换 transport（PG → Redis Streams / RabbitMQ / SQS）不应让 caller 改业务逻辑。
3. **Time field 一律 timezone-aware UTC**：`occurred_at` / `next_retry_at` / `claimed_at` / `sent_at` 全部 `TIMESTAMPTZ` PG column + Pydantic `datetime` UTC-aware。从 producer enqueue 到 DLQ 写入，时区不允许漂移。
4. **Critical 事件不能丢**：`urgency in {"critical", "urgent"}` 的事件即使 retry 全部失败 + DLQ 写也失败，**不允许** producer 静默吞异常返回 success；spec §3.4 锁 `enqueue` 失败时 caller 必须能感知（`enqueue` 返回 `NotificationEnqueueResult`，含 `accepted: bool` + `failure_reason` 字段，不抛异常但显式标失败让 caller 走兜底 log）。
5. **JSON encoding 统一**：`payload` 在 PG 是 `JSONB`；caller 传入 `dict[str, Any]`（最好走 Pydantic `model_dump()` 后再传）；spec **禁止** binary payload（图片 / pickle）；只允许 UTF-8 JSON-serializable。
6. **Idempotency 锁定**：producer 必须自带 `idempotency_key`（spec §3.2 命名约束），UNIQUE 索引保证同 key 只入队一次；caller 重复 `enqueue` 同 `idempotency_key` 返回原 `NotificationId` + `accepted=False, dedup=True`，不重复发送。dedup window 不在 PG 层锁（PG 层 UNIQUE 永久），window 概念由 producer 在生成 key 时决定（如 `event_kind:date:resource_id`）。
7. **Secret 永远不进 git**：`FEISHU_BOT_WEBHOOK` 在 `.env`；`.env.example` 只放 placeholder；`config/notification.yaml` 用 `!env FEISHU_BOT_WEBHOOK` 引环境变量。`payload` JSONB / `audit_log.context` / structlog log / Prometheus label 不得回显 webhook URL 全文。
8. **No business persistence in notification tables**：`notification_queue` / `notification_dlq` 只持久化"消息封装 + 流转状态"，**不**持久化业务真相（trade_history / position_lifecycle 走 storage_layer_contract §2.2 表）。`payload` JSONB 只当"飞书消息所需的 minimal 字段"，不当业务事件 source-of-truth。
9. **Failure path not silent**：worker 抛异常 / channel adapter 抛非预期异常 → 写 audit_log warn + Prometheus counter + log warn + 消息留在 `notification_queue` 等下次 claim retry（不主动 nack 走 DLQ，让 max_retry 自然兜底）。spec §5.3 详。
10. **Schedule.yaml 不掺和**：notification worker 的"多久 poll 一次队列"由 `worker.poll_interval_seconds`（spec §7）控制，**不**进 `config/schedule.yaml`；scheduler / cron 不派"重投递"作业（per `scheduler_layer_contract.md` §1.1，scheduler 不接管 retry semantics）。
11. **CLI lifecycle wire 锁定**：CLI `paper-run` daemon（per `cli_layer_contract.md` §3.4）通过 `from ict_trader.notification.worker import PgQueueWorker` 导入并 `await worker.start()` / `await worker.shutdown()`；不在 CLI module 内重定义 `PgQueueWorker.from_config` 签名。CLI 已锁的 try-import skip 行为（`cli_layer_contract.md` §1.2.10）让"notification 实施未 ready"也不阻塞 daemon 启动。
12. **No SKIP LOCKED outside notification scope**：`SELECT ... FOR UPDATE SKIP LOCKED` 是本 spec 唯一允许的 row-lock pattern；其他 cross-cutting 模块（scheduler / bar pipeline）不允许借用该 pattern 操作 `notification_queue` 表（避免责任边界混淆）。

---

## 2. Schema Design

### 2.1 双表方案（`notification_queue` 主表 + `notification_dlq` DLQ）

**Trade-off 决策（LEAD 自定）**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| **A. 双表（v0 选）**：`notification_queue` 主表（hot path）+ 复用既存 `notification_dlq`（dead letter） | 写入 / 索引清晰，hot path 不被 DLQ row 拖慢；DLQ 保留 audit trace；schema 与 storage A1 既有 `notification_dlq` 100% 复用 | 需要新一张表 + worker 在 max_retry 时 INSERT 到 DLQ + DELETE from queue，事务保护 |
| B. 单表 + status 区分 | 单表索引；不用跨表事务 | hot path / DLQ 同表互相干扰索引；既存 `notification_dlq` schema 与"主表 + status"形态不一致，需要改 storage A1 schema → 触发 CCR + storage spec drift |

**结论**：v0 走 A（双表）。理由：
- storage A1 既有 `notification_dlq` 已经 merge（commit `62f44f1`），不动它的 schema 就能直接复用；改它必走 CCR + storage spec revision。
- hot path 上 worker 每个 poll 周期 `SELECT ... LIMIT batch_size FOR UPDATE SKIP LOCKED` 只扫 `notification_queue`，DLQ 行不污染 query plan。
- DLQ 写入是 max_retry 之后的低频事件，跨表事务（DELETE from queue + INSERT to dlq）不是 hot path，性能不敏感。
- 故障排查时 DBA 直接看 `notification_dlq` 表 / SQL 查询，与 storage spec runbook 一致。

### 2.2 `notification_queue` 主表（新建，本 spec Alembic 0005 migration）

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | `NotificationId`，`uuid7()` 生成（time-ordered） |
| `event_kind` | `TEXT` | NOT NULL, indexed | spec §3.3 命名空间，e.g. `setup_armed` / `position_sl_hit` |
| `urgency` | `TEXT` | NOT NULL | `info` / `warning` / `urgent` / `critical`；与 `urgency_routing` yaml 对齐 |
| `channel` | `TEXT` | NOT NULL | v0 锁 `feishu`；future Telegram / Slack 取值在 spec §5.2 表 |
| `payload` | `JSONB` | NOT NULL DEFAULT '{}' | producer 自由 dict；channel adapter 负责把 payload 转 channel-specific 消息 |
| `idempotency_key` | `TEXT` | NOT NULL, **UNIQUE** | producer 自带；UNIQUE 让 dedup 落 DB 层；spec §3.2 |
| `occurred_at` | `TIMESTAMPTZ` | NOT NULL | producer 视角的"事件发生时刻"，UTC-aware |
| `enqueued_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() | repo 写入时刻 |
| `next_retry_at` | `TIMESTAMPTZ` | NOT NULL, indexed | 下次 worker 可取的最早时刻；首次入队 `= enqueued_at` |
| `retry_count` | `INTEGER` | NOT NULL DEFAULT 0 | 已 send 失败次数（不含未 send） |
| `max_retry` | `INTEGER` | NOT NULL | producer 视角上限（`urgency` 决定，由 yaml 默认表填）；超此值移 DLQ |
| `status` | `TEXT` | NOT NULL DEFAULT 'pending' | `pending` / `claimed` / `sent` / `failed`（注：`failed` 是中间态 = "max_retry 已耗尽，等下次 worker 移 DLQ"，正常路径下 worker 在同一事务内 INSERT DLQ + DELETE queue，看不到 `failed` 行；做 transitional 兜底用） |
| `claimed_at` | `TIMESTAMPTZ` | NULL allowed | worker `SELECT ... FOR UPDATE SKIP LOCKED` 拿到行时 set；释放（成功 send / 移 DLQ）时清空（与 DELETE 同事务） |
| `claimed_by` | `TEXT` | NULL allowed | worker process identifier（`hostname:pid`）；用于 stuck claim 排查（v0 不做 auto-reclaim，stuck 行手动 SQL 清；future stale claim sweep 见 §4.6） |
| `last_error_class` | `TEXT` | NULL allowed | 最近一次 send 失败的异常类名 |
| `last_error_message` | `TEXT` | NULL allowed | `repr(exc)[:512]`；不含 webhook URL / payload 全文 |
| `last_attempted_at` | `TIMESTAMPTZ` | NULL allowed | 最近一次 send attempt 时刻 |

**索引**（migration 0005 内创建）：

```sql
CREATE INDEX ix_notification_queue_status_next_retry
    ON notification_queue (status, next_retry_at)
    WHERE status = 'pending';

CREATE INDEX ix_notification_queue_event_kind_enqueued
    ON notification_queue (event_kind, enqueued_at DESC);

CREATE UNIQUE INDEX uq_notification_queue_idempotency_key
    ON notification_queue (idempotency_key);

CREATE INDEX ix_notification_queue_status_claimed
    ON notification_queue (status, claimed_at)
    WHERE status = 'claimed';
```

partial index `(status, next_retry_at) WHERE status='pending'` 让 worker 的 hot query

```sql
SELECT id, ... FROM notification_queue
WHERE status = 'pending' AND next_retry_at <= now()
ORDER BY next_retry_at, enqueued_at
FOR UPDATE SKIP LOCKED LIMIT $batch_size;
```

走 index-only scan，行数少时快。

### 2.3 `notification_dlq`（既存，**不动 schema**）

per `storage_layer_contract.md` §2.2：

| column | type | constraint |
| --- | --- | --- |
| `id` | `UUID` | PK |
| `event_kind` | `TEXT` | NOT NULL, indexed |
| `urgency` | `TEXT` | NOT NULL |
| `payload` | `JSONB` | NOT NULL |
| `error_class` | `TEXT` | NULL allowed |
| `error_message` | `TEXT` | NULL allowed |
| `attempt_count` | `INTEGER` | NOT NULL DEFAULT 0 |
| `last_attempted_at` | `TIMESTAMPTZ` | NULL allowed |
| `resolved_at` | `TIMESTAMPTZ` | NULL allowed |
| `enqueued_at` | `TIMESTAMPTZ` | NOT NULL, indexed |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |

worker 移 DLQ 时填字段映射：

| `notification_queue` source | `notification_dlq` target |
| --- | --- |
| `id` | `id`（不复用 queue id；DLQ id 是新 UUID，因为同一逻辑事件可被 reque 后再次进 DLQ） |
| `event_kind` | `event_kind` |
| `urgency` | `urgency` |
| `payload` | `payload` |
| `last_error_class` | `error_class` |
| `last_error_message` | `error_message` |
| `retry_count` | `attempt_count` |
| `last_attempted_at` | `last_attempted_at` |
| `enqueued_at` | `enqueued_at` |
| n/a | `resolved_at` = NULL（手动 SQL 标 resolved 时填） |
| n/a | `inserted_at` = `now()`（PG default） |

**`notification_dlq.id` 与 `notification_queue.id` 不存外键**：DLQ row 是独立审计实体；queue row 在转移完成后被 DELETE，外键会引发悬挂。

### 2.4 Alembic Migration 0005（本 spec scope）

**migration name**：`20260506_0005_create_notification_queue.py`

```python
def upgrade() -> None:
    op.create_table(
        "notification_queue",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("event_kind", sa.Text(), nullable=False),
        sa.Column("urgency", sa.Text(), nullable=False),
        sa.Column("channel", sa.Text(), nullable=False),
        sa.Column("payload", postgresql.JSONB(astext_type=sa.Text()),
                  nullable=False, server_default=sa.text("'{}'::jsonb")),
        sa.Column("idempotency_key", sa.Text(), nullable=False),
        sa.Column("occurred_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("enqueued_at", sa.TIMESTAMP(timezone=True),
                  nullable=False, server_default=sa.text("now()")),
        sa.Column("next_retry_at", sa.TIMESTAMP(timezone=True), nullable=False),
        sa.Column("retry_count", sa.Integer(), nullable=False,
                  server_default=sa.text("0")),
        sa.Column("max_retry", sa.Integer(), nullable=False),
        sa.Column("status", sa.Text(), nullable=False,
                  server_default=sa.text("'pending'")),
        sa.Column("claimed_at", sa.TIMESTAMP(timezone=True), nullable=True),
        sa.Column("claimed_by", sa.Text(), nullable=True),
        sa.Column("last_error_class", sa.Text(), nullable=True),
        sa.Column("last_error_message", sa.Text(), nullable=True),
        sa.Column("last_attempted_at", sa.TIMESTAMP(timezone=True), nullable=True),
    )
    op.execute("""
        CREATE INDEX ix_notification_queue_status_next_retry
            ON notification_queue (status, next_retry_at)
            WHERE status = 'pending';
    """)
    op.execute("""
        CREATE INDEX ix_notification_queue_event_kind_enqueued
            ON notification_queue (event_kind, enqueued_at DESC);
    """)
    op.execute("""
        CREATE UNIQUE INDEX uq_notification_queue_idempotency_key
            ON notification_queue (idempotency_key);
    """)
    op.execute("""
        CREATE INDEX ix_notification_queue_status_claimed
            ON notification_queue (status, claimed_at)
            WHERE status = 'claimed';
    """)


def downgrade() -> None:
    op.drop_index("ix_notification_queue_status_claimed", table_name="notification_queue")
    op.drop_index("uq_notification_queue_idempotency_key", table_name="notification_queue")
    op.drop_index("ix_notification_queue_event_kind_enqueued", table_name="notification_queue")
    op.drop_index("ix_notification_queue_status_next_retry", table_name="notification_queue")
    op.drop_table("notification_queue")
```

migration roundtrip test (`tests/integration/storage/test_migration_roundtrip.py`，per storage spec §7.3) 自动覆盖本 migration（没新增 hypertable / extension）。

---

## 3. Producer / Entity Contract

### 3.1 `NotificationMessage` Pydantic v2 entity

`src/ict_trader/notification/types.py`：

```python
from __future__ import annotations

from datetime import datetime
from enum import StrEnum
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field


class NotificationUrgency(StrEnum):
    INFO = "info"
    WARNING = "warning"
    URGENT = "urgent"
    CRITICAL = "critical"


class NotificationStatus(StrEnum):
    PENDING = "pending"
    CLAIMED = "claimed"
    SENT = "sent"
    FAILED = "failed"   # transitional sentinel; worker 同事务下移 DLQ + DELETE


class NotificationMessage(BaseModel):
    """Persisted notification queue row, returned by worker / repo reads."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    id: UUID
    event_kind: str = Field(min_length=1, max_length=64)
    urgency: NotificationUrgency
    channel: Literal["feishu"]                # v0 锁 feishu; future 扩 Literal union
    payload: dict[str, Any]
    idempotency_key: str = Field(min_length=1, max_length=200)
    occurred_at: datetime                     # UTC-aware
    enqueued_at: datetime                     # UTC-aware
    next_retry_at: datetime                   # UTC-aware
    retry_count: int = Field(ge=0)
    max_retry: int = Field(ge=0, le=20)       # 上限防 typo 写出 max_retry=99999
    status: NotificationStatus
    claimed_at: datetime | None = None
    claimed_by: str | None = None
    last_error_class: str | None = None
    last_error_message: str | None = None
    last_attempted_at: datetime | None = None


class NotificationEnqueueRequest(BaseModel):
    """Producer-side input shape; worker 不直接接触 (only repo + producer 用)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    event_kind: str = Field(min_length=1, max_length=64)
    urgency: NotificationUrgency
    channel: Literal["feishu"] = "feishu"
    payload: dict[str, Any]
    idempotency_key: str = Field(min_length=1, max_length=200)
    occurred_at: datetime                     # producer 视角；UTC-aware
    max_retry: int | None = None              # None → producer 期望 spec 默认 (urgency-driven，§3.4)
    initial_delay_seconds: float = Field(ge=0.0, default=0.0)  # 用于"立刻入队但 N 秒后才允许 send"


class NotificationEnqueueResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    notification_id: UUID
    accepted: bool                            # True = 新入队；False = 已 dedup
    dedup: bool = False                       # 区分 dedup vs 真失败
    failure_reason: str | None = None         # accepted=False 且 dedup=False 时填
```

约束：

- `extra="forbid"`：caller 误传字段直接 fail（防 typo）。
- `frozen=True`：entity 不可变；mutation 只通过 repo / worker SQL 路径。
- `event_kind` regex 验证（spec §3.3 命名约束）：`^[a-z][a-z0-9_]{0,63}$`。
- `idempotency_key` 长度 ≤ 200（PG btree key 限制安全余量）。
- `max_retry ≤ 20`：上限防 yaml typo 让消息无限 retry 撑爆 queue。

### 3.2 `idempotency_key` 命名约定

producer 必须自带，spec **不**自动生成（自动生成会破坏跨进程 / 跨 retry 的去重）。建议格式：

```
<event_kind>:<resource_id>:<dedup_window>
```

例：

| event_kind | idempotency_key 例 | 含义 |
| --- | --- | --- |
| `setup_armed` | `setup_armed:<setup_id>` | 同 setup 不重复 arm 通知 |
| `setup_filled` | `setup_filled:<execution_report_id>` | 同 fill 报告不重复通知 |
| `position_sl_hit` | `position_sl_hit:<position_state_id>` | 同 position 一次 SL 通知 |
| `position_tp_hit` | `position_tp_hit:<position_state_id>:<tp_index>` | 同 position 区分 tp1 / tp2 |
| `daily_pnl_summary` | `daily_pnl_summary:<YYYY-MM-DD>` | 每天一次 |
| `system_error` | `system_error:<correlation_id>` | 同事故 correlation 一次告警 |

caller 若想"间隔 N 分钟内只发一次"，自行在 key 中拼时间桶（`event_kind:resource:bucket_5min_<int(now/300)>`），由 producer 控制 dedup window 的物理意义。

PG `UNIQUE(idempotency_key)` 永久生效；`INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id` 让 dedup 在 DB 层原子完成。如果 caller 需要 N 天后清理"旧 idempotency_key"，单独 ops job（scope 不在本 spec）。

### 3.3 `event_kind` 命名约束

regex：`^[a-z][a-z0-9_]{0,63}$`（与 storage_layer_contract `audit_log.stage` 风格一致）。

v0 已知 producer（不锁定，只列示例）：

| event_kind | producer | urgency 默认 | 备注 |
| --- | --- | --- | --- |
| `setup_armed` | `setup_engine` | `warning` | A+ checklist 通过准备入场 |
| `setup_filled` | `execution_engine` | `warning` | entry 报告确认 |
| `position_sl_hit` | `trade_manager` | `critical` | SL 触发 |
| `position_tp_hit` | `trade_manager` | `info` | TP 触发 |
| `position_eod_force_close` | `trade_manager` | `urgent` | NY 16:00 强平 |
| `daily_pnl_summary` | scheduler `daily_review` job | `info` | 收盘 PnL 汇总 |
| `system_error` | 任意 module | `critical` | 异常 / 数据 freshness 越过阈值 |

producer 实施时**不需要**修改本表 / 本 spec；新 event_kind 进入 `urgency_routing` yaml + 业务模块各自落 `enqueue` 调用即可。

### 3.4 `NotificationClient` Producer 接口

`src/ict_trader/notification/client.py`：

```python
class NotificationClient:
    """Async producer; wraps PG repo + idempotency check."""

    def __init__(
        self,
        *,
        storage: StorageEngine,                # per storage_layer_contract.md §3.1
        config: NotificationConfig,            # per spec §7
    ) -> None: ...

    async def enqueue(
        self,
        request: NotificationEnqueueRequest,
    ) -> NotificationEnqueueResult: ...

    async def get(self, notification_id: UUID) -> NotificationMessage | None: ...

    async def aclose(self) -> None: ...
```

`enqueue` 行为：

1. 解析 `request.max_retry`：None → 取 spec 默认（`urgency_to_max_retry` 表，§3.5）；otherwise 用 caller 传入。
2. 计算 `next_retry_at = max(now(), request.occurred_at + initial_delay_seconds)`，UTC-aware。
3. SQL `INSERT INTO notification_queue (...) VALUES (...) ON CONFLICT (idempotency_key) DO NOTHING RETURNING id`。
4. 如果 INSERT 命中（RETURNING id 有值）→ `accepted=True, dedup=False`，写 `audit_log` (`stage="notification"`, `event_kind="notification.enqueued"`, `outcome="info"`, `subject_id=notification_id`)，返回 `NotificationEnqueueResult(notification_id, accepted=True)`。
5. 如果 ON CONFLICT 命中（RETURNING 空）→ 走 `SELECT id FROM notification_queue WHERE idempotency_key = $1` 拿原 id → `accepted=False, dedup=True`，**不写 audit**（避免 audit 噪音），返回。
6. SQL 异常（PG 不可达 / 事务死锁）→ `accepted=False, dedup=False, failure_reason="db_error: ..."`，**不抛异常**，让 caller 走 fallback log（spec §1.3.4 critical 不能丢，但 PG 不可达时 caller 至少能从 `accepted=False` 知晓 + 走 fail-loud structlog warn）。

`get` 行为：单纯 SELECT；用于 unit test / runbook 排障（CLI `status` 子命令未来如果加 notification view 可调）。

`aclose` 行为：释放 client side 持有的事务上下文；不关 storage engine（StorageEngine 由 CLI lifecycle owner 关）。

### 3.5 `urgency_to_max_retry` 默认表

| urgency | 默认 `max_retry` | 总 backoff 时长（用 §4.5 默认 backoff 表） |
| --- | --- | --- |
| `critical` | 6 | 60s + 5min + 30min + 2h + 2h + 2h ≈ 6h45min |
| `urgent` | 4 | 60s + 5min + 30min + 2h ≈ 2h35min |
| `warning` | 3 | 60s + 5min + 30min ≈ 35min |
| `info` | 1 | 60s |

caller 可在 `NotificationEnqueueRequest.max_retry` 显式 override；info-level 默认只 retry 1 次（避免 5min PnL summary 失败 retry 2 小时让用户收到过期数据）。

---

## 4. Worker / Claim / Retry

### 4.1 `PgQueueWorker` lifecycle 接口

`src/ict_trader/notification/worker.py`：

```python
class PgQueueWorker:
    """Single async loop worker; multi-worker safe via SELECT FOR UPDATE SKIP LOCKED."""

    @classmethod
    def from_config(
        cls,
        config: NotificationConfig,
        *,
        storage: StorageEngine,
        adapter_registry: ChannelAdapterRegistry,   # spec §5.4
    ) -> PgQueueWorker: ...

    async def start(self) -> None:
        """Spawn the run-forever task; idempotent (already-running -> noop)."""

    async def shutdown(self, *, drain: bool = True, timeout: float = 30.0) -> None:
        """Stop accepting claims; if drain=True wait for in-flight send to finish."""

    async def run_forever(self) -> None:
        """Internal loop; CLI lifecycle 通过 start() 间接驱动."""

    @property
    def running(self) -> bool: ...

    @property
    def last_drain_at(self) -> datetime | None: ...
```

CLI lifecycle wire（per `cli_layer_contract.md` §3.4 lifecycle context manager）：

```python
@asynccontextmanager
async def notification_lifecycle(cfg, storage, *, optional: bool):
    try:
        from ict_trader.notification.worker import PgQueueWorker
    except ImportError as exc:
        if optional:
            log.warning("notification_worker_missing", exc=str(exc))
            yield None
            return
        raise

    worker = PgQueueWorker.from_config(
        cfg.notification,
        storage=storage,
        adapter_registry=build_adapter_registry(cfg.notification),
    )
    await worker.start()
    try:
        yield worker
    finally:
        await worker.shutdown(drain=True, timeout=30.0)
```

### 4.2 Run loop 主体（pseudo-code）

```python
async def run_forever(self) -> None:
    self._running = True
    backoff = AsyncBackoff(stages=[1.0, 2.0, 5.0, 10.0])  # 仅 polling layer，不混 send retry
    while not self._shutdown.is_set():
        try:
            claimed = await self._claim_batch()
            if not claimed:
                # 空 batch: sleep 直到下次 poll 或 next_retry_at
                await self._sleep_until_next_eligible()
                backoff.reset()
                continue
            backoff.reset()
            await self._dispatch_batch(claimed)
        except asyncio.CancelledError:
            raise
        except Exception as exc:  # noqa: BLE001
            log.error("worker_loop_error", exc_class=type(exc).__name__, exc=str(exc))
            audit.append_failure("notification.worker_loop", exc)
            await asyncio.sleep(backoff.next())
    self._running = False
    self._last_drain_at = utc_now()
```

要点：

- `claim_batch` 是单事务：`BEGIN` → `SELECT ... FOR UPDATE SKIP LOCKED` → `UPDATE ... SET status='claimed', claimed_at=now(), claimed_by=$worker_id` → `COMMIT`，把 row marked claimed 并返回 `list[NotificationMessage]`。
- `dispatch_batch` 对每个 claimed row 调 `adapter.send(msg)`，按 `SendOutcome` 在新事务 commit `sent` / 回写 `pending` + `next_retry_at` / 移 DLQ。
- worker 在 graceful shutdown drain 模式下完成当前 batch send 才退出；新 claim 不再发起。

### 4.3 `claim_batch` SQL 语句

```sql
WITH eligible AS (
    SELECT id
    FROM notification_queue
    WHERE status = 'pending'
      AND next_retry_at <= now()
    ORDER BY next_retry_at, enqueued_at
    LIMIT $batch_size
    FOR UPDATE SKIP LOCKED
)
UPDATE notification_queue q
SET status = 'claimed',
    claimed_at = now(),
    claimed_by = $worker_id
FROM eligible e
WHERE q.id = e.id
RETURNING q.id, q.event_kind, q.urgency, q.channel, q.payload,
          q.idempotency_key, q.occurred_at, q.enqueued_at,
          q.next_retry_at, q.retry_count, q.max_retry,
          q.status, q.claimed_at, q.claimed_by,
          q.last_error_class, q.last_error_message, q.last_attempted_at;
```

要点：

- `WITH ... FOR UPDATE SKIP LOCKED LIMIT N` 是 PG 标准 work queue pattern；其他 worker 同时 SELECT 同范围会跳过被锁的行不报错。
- `UPDATE ... FROM eligible` 一次原子改 status + claimed_at + claimed_by + RETURNING 完整行，省一次 SELECT 来回。
- `ORDER BY next_retry_at, enqueued_at`：先按 retry 时刻，再按入队时刻，FIFO。

### 4.4 多 worker 抢锁的并发模型（v0 单 worker，但 schema 已支持多 worker）

| scenario | 行为 |
| --- | --- |
| worker A / B 同时跑 `claim_batch`（不同 process / hostname） | PG row lock SKIP LOCKED 让两 worker 各拿一组 disjoint rows；不会重复 claim |
| worker A claim row R + 进入 send；worker B 同时 claim_batch | B 看到 R `status='claimed'`，不进 eligible CTE，B 跳过 R 取下一行 |
| worker A claim row R 后 process crash（mid-send，row 留在 `claimed` 状态） | v0：row 留 `claimed` 直到运维手动 `UPDATE ... SET status='pending'` 让 retry；future（§4.6 sweep）由背景 task 自动 reclaim |
| worker A successful send row R，事务 commit `status='sent'` | 后续 worker 不会再 claim（`WHERE status='pending'` 过滤掉） |
| 同 idempotency_key 两次 enqueue 同时进 | UNIQUE(idempotency_key) 让第二次 INSERT ON CONFLICT DO NOTHING；只一行 row 进 queue |

v0 配置 `worker.parallelism=1`，单进程内启 1 个 `run_forever` task；schema / 索引 / SQL 已经为多 worker 准备，将来打开 `parallelism=N` 或多机部署时不用改 schema。

### 4.5 Exponential backoff 表

默认 `backoff_seconds_table = [60, 300, 1800, 7200]`（1min / 5min / 30min / 2h）。

worker 在 send 失败时：

```python
def compute_next_retry_at(now: datetime, retry_count: int, table: list[float]) -> datetime:
    idx = min(retry_count, len(table) - 1)
    delta_seconds = table[idx]
    return now + timedelta(seconds=delta_seconds)
```

`retry_count` 在写回时 +1；下次 worker 看到 `retry_count=N` → 用 `table[min(N, len-1)]` 决定下次 delay。

例（`max_retry=4`，default backoff）：

| 阶段 | retry_count 写回值 | 距首次 enqueue 总延迟 |
| --- | --- | --- |
| 1st send fail | 1 | +60s |
| 2nd send fail | 2 | +60s + 300s = 6min |
| 3rd send fail | 3 | +6min + 1800s = 36min |
| 4th send fail | 4 | +36min + 7200s = 156min ≈ 2h36min |
| 5th send (would be) | (max_retry 已耗尽) | 移 DLQ |

caller 可在 yaml override `backoff_seconds_table`（spec §7）；不允许空表 / 负数（spec §7.3 validator）。

### 4.6 Stale claim sweep（v0 deferred；spec 锁定 future shape）

worker process 在 send 中途 OOM / SIGKILL → row 卡 `status='claimed'`，没人能再 claim。v0 不做自动 reclaim，理由：

- single-instance MVP，worker crash 概率低；运维直接 SQL `UPDATE ... SET status='pending', claimed_at=NULL WHERE status='claimed' AND claimed_at < now() - interval '5 minutes'` 即可。
- 自动 reclaim 在 worker 之间需要"判断 claimer 是否还活着"，v0 只有单 worker，没有 leader election；强行加 sweep 可能在 worker 慢但还活着时把消息抢走重发。

future shape（CCR 触发条件之一）：

- 引入 `worker_heartbeat` 表（worker 每 N 秒写一行 timestamp）；
- 后台 sweep task `WHERE claimed_at < now() - claim_timeout_seconds AND claimed_by NOT IN (recent heartbeats)` → 重置为 pending；
- 防 hot loop 误重置：`claim_timeout_seconds` 必须 > 单次 send timeout * 2。

v0 `config.notification.worker.claim_timeout_seconds`（默认 300）已锁，仅作 runbook 排障用阈值，**不**驱动 auto sweep。

### 4.7 `dispatch_batch` 流程

```python
async def _dispatch_batch(self, batch: list[NotificationMessage]) -> None:
    for msg in batch:
        adapter = self._registry.get(msg.channel)
        send_started = monotonic()
        try:
            with audit.context(stage="notification", correlation_id=msg.id):
                outcome = await adapter.send(msg)
        except Exception as exc:  # adapter 内部应已 wrap，这层是兜底
            log.error("adapter_send_uncaught", exc=str(exc))
            outcome = SendResult(
                outcome=SendOutcome.transient_failure,
                error_class=type(exc).__name__,
                error_message=repr(exc)[:512],
            )
        elapsed = monotonic() - send_started
        metrics.observe_send(msg, outcome, elapsed_seconds=elapsed)
        await self._finalize(msg, outcome)
```

`_finalize(msg, outcome)` SQL（每个 row 一个事务，避免一行错误带翻整 batch）：

| outcome | SQL |
| --- | --- |
| `SendOutcome.ok` | `UPDATE notification_queue SET status='sent', last_attempted_at=now(), claimed_at=NULL, claimed_by=NULL WHERE id=$id`；写 audit `outcome="pass"`；prometheus counter `notification_send_outcome_total{outcome="ok"}` +1（v0 简化：sent row 不立刻 DELETE，留作历史 audit；retention 由 future ops sweep job 决定，spec §6.5）|
| `SendOutcome.transient_failure` 且 `retry_count + 1 < max_retry` | `UPDATE notification_queue SET status='pending', retry_count = retry_count + 1, next_retry_at = $next, last_attempted_at = now(), last_error_class=$cls, last_error_message=$msg, claimed_at=NULL, claimed_by=NULL WHERE id=$id`；写 audit `outcome="fail"` + 详情 |
| `SendOutcome.transient_failure` 且 `retry_count + 1 >= max_retry` | 同 `permanent_failure` 路径走 DLQ |
| `SendOutcome.permanent_failure` | 单事务：`INSERT INTO notification_dlq (...)` + `DELETE FROM notification_queue WHERE id=$id`；写 audit `outcome="fail"` `failure_reason="permanent_failure"` |

注：v0 sent row 留 queue 表（`status='sent'`）便于 audit；保留窗口由后续 ops job（`DELETE FROM notification_queue WHERE status='sent' AND last_attempted_at < now() - interval '7 days'`）决定，留 N=7 天给排障 + Prometheus scrape。spec §6.5。

---

## 5. Channel Adapter

### 5.1 `NotificationChannelAdapter` Protocol

`src/ict_trader/notification/channels/base.py`：

```python
from enum import StrEnum
from typing import Protocol

class SendOutcome(StrEnum):
    OK = "ok"
    TRANSIENT_FAILURE = "transient_failure"     # 可 retry
    PERMANENT_FAILURE = "permanent_failure"     # 直接进 DLQ


class SendResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    outcome: SendOutcome
    error_class: str | None = None
    error_message: str | None = None       # repr(exc)[:512]，不含 webhook URL
    http_status: int | None = None         # 4xx / 5xx 时填


class NotificationChannelAdapter(Protocol):
    """v0 only Feishu webhook; future Telegram/Slack/Email."""

    @property
    def channel(self) -> str: ...

    async def send(self, message: NotificationMessage) -> SendResult: ...

    async def aclose(self) -> None: ...
```

约束：

- `send` 必须 `async def`；返回 `SendResult`，**不允许**返回 `None` / `bool` / 业务自定义 dict（worker `_finalize` 强依赖 `outcome` 三态）。
- adapter 不直接持有 PG / queue references；它是 stateless transport（持有 httpx client / channel-specific config）。
- adapter 必须 self-timeout：v0 锁 `httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0)`，禁止裸 client。
- adapter `aclose()` 关 httpx client；worker shutdown 时调。

### 5.2 v0 channel 表

| channel | adapter class | 实施 owner | spec status | 说明 |
| --- | --- | --- | --- | --- |
| `feishu` | `FeishuWebhookAdapter` | INN-EXEC-N1 | **v0 Required** | 唯一实现 |
| `telegram` | n/a | future | deferred | v1 引入；`Literal["feishu", "telegram"]` 等 channel 取值集合扩展走 PR + spec §5.2 表更新 |
| `slack` | n/a | future | deferred | 同 telegram |
| `email` | n/a | future | deferred | 同 telegram |

v0 `NotificationMessage.channel` 类型 `Literal["feishu"]`，强约束。新 channel 加 PR 时同时改 type alias + 加 adapter + yaml `urgency_routing` 列入。

### 5.3 `FeishuWebhookAdapter` 行为

`src/ict_trader/notification/channels/feishu.py`：

```python
class FeishuWebhookAdapter:
    channel = "feishu"

    def __init__(self, *, webhook_url: str, http_client: httpx.AsyncClient | None = None) -> None:
        # webhook_url 永不打印；只在 send 时用
        ...

    async def send(self, message: NotificationMessage) -> SendResult:
        body = self._format_body(message)
        try:
            resp = await self._http.post(
                self._webhook_url,
                json={"msg_type": "text", "content": {"text": body}},
                timeout=httpx.Timeout(connect=5.0, read=10.0, write=10.0, pool=5.0),
            )
        except (httpx.NetworkError, httpx.TimeoutException) as exc:
            return SendResult(
                outcome=SendOutcome.TRANSIENT_FAILURE,
                error_class=type(exc).__name__,
                error_message=repr(exc)[:512],
            )
        # decode resp body 解 Feishu 业务码
        return self._classify_response(resp)
```

#### 5.3.1 `_format_body`

把 `message.urgency` 拼成文本前缀 + payload 主体：

```
[CRITICAL] position_sl_hit
position=<id>, symbol=NQ, sl=18250.00, realized_pnl=-150.00
correlation_id=<uuid>
occurred_at=2026-05-06T15:55:12+00:00
```

约束：

- 第一行 `[<URGENCY_UPPER>] <event_kind>`。
- 第二行起按 `payload` dict pretty-print（每行 `key=value`），跳过 `value is None` 的字段。
- 末行附加 `correlation_id` / `occurred_at` ISO8601。
- 文本编码 UTF-8；caller 可在 `payload["body"]` 直接传 multi-line 字符串覆盖默认格式（高级用法，v0 **可选**实现，N1 决定是否落地；不落地则只用 default kv-print）。

#### 5.3.2 `_classify_response`（HTTP / Feishu 业务码 → SendOutcome）

| 条件 | SendOutcome | 备注 |
| --- | --- | --- |
| HTTP 200 + body `{"code": 0, "msg": "success"}` | `OK` | webhook 成功路径 |
| HTTP 200 + body `{"code": ≠0, ...}` | `PERMANENT_FAILURE` | 飞书业务码非 0（payload 错 / webhook 关闭 / 审核拒）；retry 无意义 |
| HTTP 4xx | `PERMANENT_FAILURE` | URL 错 / 鉴权错 / payload schema 错 |
| HTTP 408 / 429 / 5xx | `TRANSIENT_FAILURE` | 飞书侧暂时不可用；rate limit 也走 transient（短期 retry 有意义） |
| `httpx.NetworkError` / `httpx.ReadTimeout` / `httpx.ConnectError` | `TRANSIENT_FAILURE` | 网络抖动；retry 友好 |
| 其他未知异常 | `TRANSIENT_FAILURE` + warn log | conservative 默认 retry，避免误吞 |

### 5.4 `ChannelAdapterRegistry`

`src/ict_trader/notification/channels/registry.py`：

```python
class ChannelAdapterRegistry:
    """Process-local registry: channel name → adapter instance."""

    def register(self, adapter: NotificationChannelAdapter) -> None: ...
    def get(self, channel: str) -> NotificationChannelAdapter: ...
    async def aclose_all(self) -> None: ...
```

`build_adapter_registry(notification_config)` factory（CLI lifecycle 调）按 yaml 决定要 wire 哪些 adapter。v0 只 wire `feishu`；缺 `FEISHU_BOT_WEBHOOK` env var → factory raise `ConfigError` fail-closed（worker 不能没 channel adapter 跑空）。

### 5.5 与现有 `scripts/notify_feishu.py` 的迁移关系

现有脚本 `scripts/notify_feishu.py` 用 Feishu OpenAPI（tenant_access_token + IM API），与 yaml `feishu.webhook` incoming webhook 路径**不同**：

| 维度 | OpenAPI（现有 script） | Webhook（spec v0） |
| --- | --- | --- |
| 鉴权 | `app_id` + `app_secret` + token 刷新 | URL 即鉴权 |
| 凭证存储 | `~/.claude-to-im/config.env` | `!env FEISHU_BOT_WEBHOOK` 在 `.env` |
| target | `oc_*` / `ou_*` / `on_*`（任意 chat / user） | 固定 chat（webhook 创建时绑定） |
| 复杂度 | 高（要起 Lark App） | 低（在 chat 里 add bot 就给 URL） |
| 性能 | 每次 send 要 token check / refresh | 单 POST |
| 依赖 | httpx + token cache | httpx |

v0 选 webhook 是更小切面 + 与 yaml 对齐 + Patrick 已经在 `~/InnerCircleTrader/HANDOFF/` 用过这种形态。spec **§5.5 cross-spec drift flag**：

- `scripts/notify_feishu.py` 在 N1 落地后 retire（删除文件 / 写到 N1 PR notes 让 Main Session merge 时一并删）。
- 如果 Patrick 后续要支持"按 chat / 按 user 路由"（如 critical → 个人 DM、info → group），CCR 后切回 OpenAPI。

---

## 6. Observability

### 6.1 Prometheus metrics

`src/ict_trader/notification/metrics.py`（INN-EXEC-N1 落地）：

| metric | type | labels | 说明 |
| --- | --- | --- | --- |
| `notification_queue_depth` | Gauge | — | `notification_queue WHERE status='pending'` 当前行数；worker 每 poll 周期刷新 |
| `notification_dlq_depth` | Gauge | — | `notification_dlq WHERE resolved_at IS NULL` 当前行数；同上刷新 |
| `notification_send_latency_seconds` | Histogram | `channel` | adapter `send` 调用 wall clock；buckets `[0.05, 0.1, 0.25, 0.5, 1, 2, 5, 10, 30]` |
| `notification_retry_count_total` | Counter | `channel`, `event_kind`, `urgency` | 每次 transient retry 写回 +1；不计首次 enqueue |
| `notification_send_outcome_total` | Counter | `channel`, `event_kind`, `urgency`, `outcome` (`ok`/`transient_failure`/`permanent_failure`) | 每次 send 完成 +1 |
| `notification_worker_running` | Gauge | — | 1 / 0；CLI `/health` notification_worker 段镜像此值 |
| `notification_enqueue_total` | Counter | `event_kind`, `urgency`, `accepted` (`true`/`false`), `dedup` (`true`/`false`) | 每次 producer `enqueue` +1 |

label 命名严格 lowercase + underscore；`event_kind` / `channel` 必须 match `enqueue` 时传入值（防 typo 让 cardinality 爆炸，prometheus_client 不强约束，spec 锁 producer 责任）。

### 6.2 `/health` notification_worker 段（per `cli_layer_contract.md` §4.3）

```jsonc
"notification_worker": {
  "wired": true,
  "running": true,
  "queue_depth": 3,
  "dlq_depth": 0,
  "last_drain_at": "2026-05-06T16:50:12+00:00"
}
```

约束：

- `wired=false` 仅在 CLI try-import skip（`PgQueueWorker` 不 importable）时出现；本 spec 落地后正常 path 永远 `wired=true`。
- `queue_depth` / `dlq_depth` 走 storage repo `count(*)` 实时 query（频率受 `/health` scrape 间隔限制，对 PG 压力低）。
- 任一 `wired=false` / `running=false` 让 `/health.status="degraded"` HTTP 200（不 fail，daemon 仍跑，per CLI spec）。

### 6.3 `notification_queue_depth` alert 阈值

spec **不强行**锁 alert rule（属 Grafana / Prometheus rules scope，未来 Observability spec 定）；建议表（写入 runbook）：

| 阈值 | 含义 | 行动 |
| --- | --- | --- |
| `notification_queue_depth > 100` 持续 5min | worker 跟不上 enqueue 速率 | 排查 Feishu 是否 rate-limit / `parallelism` 调大 |
| `notification_dlq_depth > 0` 持续 5min | 有事件永久失败 | 排查 webhook URL / payload schema |
| `notification_send_latency_seconds{quantile=0.95} > 5` 持续 5min | Feishu 慢 | 联系 Patrick 是否飞书侧异常 |
| `notification_worker_running == 0` | worker 没起 | 看 daemon 启动 log |

### 6.4 Audit log

每次 enqueue / send / DLQ 移动写 `audit_log`（per `storage_layer_contract.md` §2.2 audit_log 表）：

| event | stage | subject_kind | outcome | context（JSONB）字段 |
| --- | --- | --- | --- | --- |
| enqueue | `notification` | `notification_queue` | `pass` / `fail` / `skip`（dedup） | `event_kind` / `urgency` / `channel` / `accepted` / `dedup` / `correlation_id` (== notification_id) |
| send 成功 | `notification` | `notification_queue` | `pass` | `event_kind` / `urgency` / `channel` / `attempt` (= retry_count + 1) / `latency_ms` |
| send transient_failure | `notification` | `notification_queue` | `fail` | + `error_class` / `error_message` / `next_retry_at` |
| send permanent_failure → DLQ | `notification` | `notification_dlq` | `fail` | + `error_class` / `error_message` / `final_attempt_count` |
| stale claim 手动 reset | `notification` | `notification_queue` | `info` | + `notes="manual_reset"`（runbook 操作时 ops 工具写入） |

约束：

- `payload` JSONB **不**进 audit context（防 PII / 价格 leak）；仅 metadata。
- `error_message` 写 `repr(exc)[:512]`，不含 webhook URL。
- `correlation_id` = `notification_id`，让 cross-stage trace（producer → worker → DLQ）能 SQL JOIN。

### 6.5 Sent row retention

`status='sent'` 行留 queue 表 7 天，便于排障 / Prometheus scrape gauge 计算（queue_depth 用 partial index `WHERE status='pending'` 不被 sent 行污染）。

retention sweep job（v0 不属本 spec，CLI ops job 收口）：

```sql
DELETE FROM notification_queue
WHERE status = 'sent'
  AND last_attempted_at < now() - interval '7 days';
```

future `ict-trader notification gc` CLI subcommand 落 `cli_layer_contract.md` §11.1 deferred；v0 不实施。

---

## 7. Config

### 7.1 `config/notification.yaml` 新 shape

旧 shape（现存）：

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

新 shape（本 spec 锁定）：

```yaml
notification:
  primary: feishu
  feishu:
    webhook: !env FEISHU_BOT_WEBHOOK
  urgency_routing:
    info:     [feishu]
    warning:  [feishu]
    urgent:   [feishu]   # 文本前缀加 [URGENT]，v0 不调 Feishu @
    critical: [feishu]   # 文本前缀加 [CRITICAL]，v0 不调 Feishu @
  worker:
    poll_interval_seconds: 1.0          # empty queue 时下次 poll 间隔
    batch_size: 32                      # SELECT FOR UPDATE SKIP LOCKED LIMIT
    claim_timeout_seconds: 300          # stuck claim runbook 阈值（不 driving auto sweep）
    parallelism: 1                      # v0 single-instance 单 worker；future 多机扩
    backoff_seconds_table: [60, 300, 1800, 7200]   # spec §4.5
  defaults:
    max_retry_by_urgency:
      info: 1
      warning: 3
      urgent: 4
      critical: 6
  dedup:
    window_seconds_default: 86400       # producer 在 idempotency_key 拼时间桶时建议参考；spec 不强约束
```

### 7.2 `NotificationConfig` Pydantic v2

`src/ict_trader/notification/config.py`：

```python
class FeishuChannelConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    webhook: str = Field(min_length=1)    # !env 引用解析后是 URL 字符串

class WorkerConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    poll_interval_seconds: float = Field(gt=0, le=60.0, default=1.0)
    batch_size: int = Field(ge=1, le=500, default=32)
    claim_timeout_seconds: float = Field(gt=0, default=300.0)
    parallelism: int = Field(ge=1, le=8, default=1)
    backoff_seconds_table: list[float] = Field(default_factory=lambda: [60, 300, 1800, 7200])

    @field_validator("backoff_seconds_table")
    @classmethod
    def _backoff_non_empty_positive(cls, v: list[float]) -> list[float]:
        if not v:
            raise ValueError("backoff_seconds_table must be non-empty")
        if any(s <= 0 for s in v):
            raise ValueError("backoff_seconds_table values must be > 0")
        return v


class NotificationDefaults(BaseModel):
    model_config = ConfigDict(extra="forbid")
    max_retry_by_urgency: dict[NotificationUrgency, int] = Field(...)


class NotificationDedupConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    window_seconds_default: int = Field(ge=0, default=86400)


class NotificationConfig(BaseModel):
    model_config = ConfigDict(extra="forbid")
    primary: Literal["feishu"]
    feishu: FeishuChannelConfig
    urgency_routing: dict[NotificationUrgency, list[Literal["feishu"]]]
    worker: WorkerConfig = Field(default_factory=WorkerConfig)
    defaults: NotificationDefaults
    dedup: NotificationDedupConfig = Field(default_factory=NotificationDedupConfig)
```

### 7.3 `.env.example` 新增 / 确认

```env
# Feishu (Lark) incoming webhook for notification layer
FEISHU_BOT_WEBHOOK=
```

`FEISHU_BOT_WEBHOOK` 已在 yaml `!env` 引用；INN-EXEC-N1 PR 必须确认 `.env.example` 已包含此字段。

### 7.4 不变量

- `FEISHU_BOT_WEBHOOK` 永远不进 git；`.gitignore` 必须 cover `.env`。
- `config/notification.yaml` 文本中**不出现** webhook URL；所有 secret 通过 `!env` 引用。
- log / `NotificationMessage` / `SendResult` / Prometheus label / audit_log context 不得回显 webhook URL 全文。
- worker 启动若 `cfg.feishu.webhook` 为空字符串 / 占位符 → fail-closed `ConfigError`，daemon 启动失败（不允许 silent skip）。

---

## 8. Test 策略

### 8.1 Unit test：SQLite in-memory + fake channel adapter

适用范围：

- `NotificationMessage` / `NotificationEnqueueRequest` / `NotificationEnqueueResult` Pydantic 边界（`extra="forbid"` / `frozen=True` / `event_kind` regex / `idempotency_key` 长度 / `max_retry` 上限）。
- `NotificationClient.enqueue` 路径：
  - 正常 INSERT → `accepted=True`
  - dedup（同 idempotency_key 二次 enqueue）→ `accepted=False, dedup=True`
  - PG 不可达 mock → `accepted=False, dedup=False, failure_reason!=None`
- `compute_next_retry_at` 表索引正确性（`retry_count = len(table)` cap）。
- `_classify_response` 矩阵：HTTP 200 / 4xx / 5xx / Feishu code != 0 / `httpx.NetworkError` / `httpx.ReadTimeout`。
- `FeishuWebhookAdapter._format_body`：单行 / 多行 payload / `value is None` skip / `correlation_id` 末行附加。
- `PgQueueWorker._dispatch_batch`：fake adapter 返回 `OK` / `TRANSIENT_FAILURE` / `PERMANENT_FAILURE` 各路径下 `_finalize` SQL 调用正确（用 in-memory SQLite + spy on UPDATE / INSERT / DELETE）。
- `PgQueueWorker.run_forever` 一轮：mock claim_batch 返回 1 row → adapter 返回 OK → finalize update → loop 退出（用 `asyncio.Event` 控制 shutdown）。
- `urgency_to_max_retry` 默认表：caller 不传 `max_retry` 时按 urgency 填默认。
- `ChannelAdapterRegistry`：`register` 重复 → `ValueError`；`get` 不存在 → `KeyError`。
- `NotificationConfig` Pydantic load：`backoff_seconds_table` 空 / 含负数 → `ValueError`。

测试文件：

- `tests/unit/notification/test_types.py`
- `tests/unit/notification/test_client.py`
- `tests/unit/notification/test_worker.py`
- `tests/unit/notification/test_feishu_adapter.py`
- `tests/unit/notification/test_registry.py`
- `tests/unit/notification/test_config.py`
- `tests/unit/notification/test_backoff.py`

### 8.2 SQLite 局限性 disclaimer

SQLite 不支持 `SELECT ... FOR UPDATE SKIP LOCKED`。unit test 只能在单事务下验证 worker `_finalize` SQL（INSERT / UPDATE / DELETE）的语义，**不能**验证多 worker 抢锁并发模型。多 worker 抢锁 / `next_retry_at` 时间窗滚动放 integration test。

### 8.3 Integration test：pytest-postgresql + 真 PG SKIP LOCKED

适用范围（unit test 不能覆盖的真 PG 行为）：

- `SELECT ... FOR UPDATE SKIP LOCKED` 多 worker 抢锁不重复；`@pytest.mark.requires_postgres` + `@pytest.mark.requires_skip_locked`（PG 9.5+ 都有，flag 为 future SQLite/MySQL backend defensive guard）。
- `INSERT ... ON CONFLICT (idempotency_key) DO NOTHING RETURNING id` 在并发 enqueue 下保证只一条 insert。
- `next_retry_at` 时间窗：`freezegun` 把时钟前推到 retry 时刻 +/-1s，断言 worker 该 / 不该 claim row。
- worker crash mid-send 后消息不丢：起 worker A → claim row → kill A → 起 worker B + 手动 SQL `UPDATE ... SET status='pending', claimed_at=NULL WHERE claimed_at < now() - interval '5 minutes'` → B 重新 claim → adapter 仍能 send 成功（row 还在 queue）。
- 跨事务 DLQ 转移：mock adapter 返回 `permanent_failure` → 单事务 INSERT DLQ + DELETE queue → 验证两表 row count 变化 + 没有半态泄漏。
- `notification_queue_depth` / `notification_dlq_depth` Gauge 真 PG count 正确。

测试文件：

- `tests/integration/notification/test_pg_skip_locked.py`（多 worker 抢锁矩阵）
- `tests/integration/notification/test_pg_idempotency.py`（并发 enqueue dedup）
- `tests/integration/notification/test_pg_retry_window.py`（freezegun + next_retry_at）
- `tests/integration/notification/test_pg_dlq_transition.py`（permanent_failure → DLQ 跨表事务）
- `tests/integration/notification/test_pg_worker_crash.py`（worker A claim → kill → worker B reclaim 路径）

`@pytest.mark.requires_postgres`，按 env var `POSTGRES_AVAILABLE=1` 启用（与 storage spec 一致）；fixture 复用 `tests/integration/storage/` 已有的 docker pg fixture（per storage spec §7.2）。

### 8.4 Acceptance test

`tests/acceptance/test_notification_smoke.py`：

- 起 docker PG → migration upgrade → mock httpx 路由 to fake Feishu endpoint → 起 `PgQueueWorker` → producer enqueue 3 messages（critical / warning / info） → wait worker poll → 验证 Feishu endpoint 收到 3 个 POST + body 含 `[CRITICAL]` / `[WARNING]` / `[INFO]` 前缀 + queue 全部 `status='sent'`。
- 第二轮：让 fake endpoint 对 critical 返回 5xx；wait > 60s；验证 retry_count +1 + next_retry_at 推后；endpoint 改回 200；wait；验证 sent。
- 第三轮：让 fake endpoint 对 warning 返回 400；验证 row 直接 DLQ；queue 中无该 row + DLQ 中有 1 row。

`@pytest.mark.requires_postgres` + `@pytest.mark.requires_socket_bind`（mock httpx 用 in-process AsyncMock 替代真 socket，可不需要 `requires_socket_bind`）。

### 8.5 Test 依赖

`pyproject.toml`：

- `dev` extra 已有 `pytest>=8.0` / `pytest-asyncio>=0.23` / `pytest-postgresql>=6.0` / `freezegun>=1.4` / `httpx>=0.27` / `aiosqlite>=0.20`；不需新增。
- `httpx-mock>=0.31` 评估（INN-EXEC-N1 决定，推荐用 `respx>=0.21` 替代以支持 async；spec 不锁工具，N1 PR 写明选用）。

---

## 9. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR review/merge 后创建，按以下 2 个 sub-issue 切分（issue 描述要求至少 N1 / N2）。**写域 disjoint**，依赖偏序明确。

### 9.1 INN-EXEC-N1 [FLOW] queue + worker + Feishu adapter + unit test

Owner: `ict-trading-flow`

写域：

- `migrations/versions/20260506_0005_create_notification_queue.py`（per spec §2.4）
- `src/ict_trader/notification/__init__.py`（exports：`NotificationClient` / `NotificationMessage` / `NotificationEnqueueRequest` / `NotificationEnqueueResult` / `NotificationUrgency` / `PgQueueWorker` / `FeishuWebhookAdapter` / `ChannelAdapterRegistry`）
- `src/ict_trader/notification/types.py`（Pydantic v2 entities per spec §3.1）
- `src/ict_trader/notification/config.py`（`NotificationConfig` Pydantic per spec §7.2）
- `src/ict_trader/notification/client.py`（`NotificationClient` per spec §3.4）
- `src/ict_trader/notification/worker.py`（`PgQueueWorker` per spec §4）
- `src/ict_trader/notification/repository.py`（PG repo with SKIP LOCKED SQL；不暴露给 caller，仅 internal）
- `src/ict_trader/notification/backoff.py`（`compute_next_retry_at` per spec §4.5）
- `src/ict_trader/notification/audit.py`（audit_log helper，复用 storage `AuditLogRepo`）
- `src/ict_trader/notification/metrics.py`（per spec §6.1 metrics 定义 + 注册到 prometheus_client global registry）
- `src/ict_trader/notification/channels/__init__.py`
- `src/ict_trader/notification/channels/base.py`（`NotificationChannelAdapter` Protocol + `SendOutcome` / `SendResult` per spec §5.1）
- `src/ict_trader/notification/channels/feishu.py`（`FeishuWebhookAdapter` per spec §5.3）
- `src/ict_trader/notification/channels/registry.py`（`ChannelAdapterRegistry` + `build_adapter_registry(notification_config)` factory per spec §5.4）
- `config/notification.yaml`（迁移到新 shape per spec §7.1）
- `.env.example`（`FEISHU_BOT_WEBHOOK=` placeholder per spec §7.3）
- `tests/unit/notification/__init__.py`（新建）
- `tests/unit/notification/test_types.py` / `test_client.py` / `test_worker.py` / `test_feishu_adapter.py` / `test_registry.py` / `test_config.py` / `test_backoff.py`
- `pyproject.toml`：dev extra 加 `respx>=0.21`（如 N1 PR 评估选用）

不动：

- `src/ict_trader/storage/`（A1/A2/A3 已 merge，本 spec 仅复用 `notification_dlq` schema 与 `StorageEngine` / `AuditLogRepo` / `transactional_session`）
- `src/ict_trader/scheduler/`（spec §1.3.10 锁；scheduler 不接管 retry）
- `src/ict_trader/cli/`（CLI lifecycle 已锁 try-import + factory wire；本 issue 不改 CLI module，CLI 改动由 INN-EXEC-CLI / N3 后续合规化）
- 业务 engine 模块（`bias_engine` / `setup_engine` / `risk_engine` / `order_engine` / `execution_engine` / `trade_manager` / `replay`）
- `docs/m1/contracts.md`
- `scripts/notify_feishu.py`（**保留**到 N1 review 完成；N1 PR 在 description 中标"`scripts/notify_feishu.py` retire candidate after N1 merges"，由 Main Session 在 follow-up PR 删）
- `~/InnerCircleTrader/HANDOFF/`（脚本生命周期不在 repo）

依赖：本 spec PR merge 后启动；与 storage A1/A2/A3 已就绪不冲突。

验收：

- `pytest tests/unit/notification/` 全 pass。
- `alembic upgrade head` 在 docker PG 上成功创建 `notification_queue` 表 + 4 个 index；`alembic downgrade -1` reversible。
- `NotificationClient.enqueue(...)` 同 `idempotency_key` 二次调用 → `accepted=False, dedup=True`，且 PG `notification_queue` 只一行。
- `FeishuWebhookAdapter.send(...)` 在 `respx` mock 下覆盖 5 种 outcome（200 success / 200 code≠0 / 4xx / 5xx / NetworkError）。
- `PgQueueWorker._dispatch_batch` 在 in-memory SQLite + fake adapter 下走完 OK / transient / permanent 三路径并校验 SQL 调用。
- `compute_next_retry_at(retry_count=0..len+1)` 数学正确（cap 在 last index）。
- `NotificationConfig.from_yaml('config/notification.yaml')` 在新 shape 下 load 成功；`backoff_seconds_table=[]` 或含负数 → `ValueError`。
- 无业务 engine 改动；无 storage / scheduler / cli module 文件 diff（除 yaml + .env.example）。
- `scripts/notify_feishu.py` 在 N1 PR 中保留不动；N1 PR description 明确标 retire follow-up。

### 9.2 INN-EXEC-N2 [QA] integration acceptance + worker crash 不丢消息 + runbook

Owner: `ict-qa-replay`

写域：

- `tests/integration/notification/__init__.py`
- `tests/integration/notification/test_pg_skip_locked.py`
- `tests/integration/notification/test_pg_idempotency.py`
- `tests/integration/notification/test_pg_retry_window.py`
- `tests/integration/notification/test_pg_dlq_transition.py`
- `tests/integration/notification/test_pg_worker_crash.py`
- `tests/acceptance/test_notification_smoke.py`
- `docs/m2/runbook_notification.md`：包含
  - 本地起 PG + worker 步骤（与 `cli_layer_contract` `paper-run` daemon wire 对齐）
  - `notification_queue` / `notification_dlq` schema 字段说明
  - 故障排查表：webhook 401 / 4xx / 5xx / 网络抖动 / queue depth 高 / DLQ depth 高 / worker 不消费 / stuck claim 手动 SQL reset / sent row gc 时机
  - migration roundtrip 在含 0005 迁移下的双向行为
  - 与 `scripts/notify_feishu.py` retire 路径
- 不动 src 代码（read-only QA）

不动：

- N1 写域
- 业务模块
- contract 文档

依赖：N1 review/merge 后启动。

验收：

- `pytest tests/integration/notification/` 在 docker PG 上全 pass，含 SKIP LOCKED 多 worker 矩阵 + freezegun retry 时间窗 + worker crash reclaim 路径。
- `pytest tests/acceptance/test_notification_smoke.py` 在 docker PG + respx mock 下 pass。
- runbook 包含全部上面列出章节，且与 spec §6.3 alert 阈值表 / §4.6 stuck claim SQL 一致。
- 不引入新 contract / 不改业务语义。
- N2 PR description 注明 retire `scripts/notify_feishu.py`（如 Main Session 决定在 N2 一并删可加文件 diff）。

### 9.3 依赖偏序总览

```
本 spec (INN-137) → review/merge
      ↓
INN-EXEC-N1 (schema migration + producer + worker + Feishu adapter + unit test)
      ↓
INN-EXEC-N2 (integration + acceptance + crash recovery + runbook)
```

N1 单独串行；N2 必须先于业务 producer 接入（业务 EXEC 不在本 spec 切分范围）。

---

## 10. Cross-spec drift（不私改其他 spec，CCR by Main Session Claude）

production_tech_stack v4 (commit `2f103d4`) drop Redis from MVP scope 后，以下 spec 在 Redis 仍 in-scope 时已 merge，**与 v4 文本不一致**，本 spec 不静默修复，flag 给 Main Session Claude 单独 CCR 治理：

### §10.1 `redis_layer_contract.md` v0 §4 Queue Layer / §4.4 v0 caller：飞书 notification

drift：v0 §4.2 表锁 `queue:notif` queue + §4.3 DLQ → PostgreSQL bridge + §4.4 锁 `notification.dispatcher` / `notification.worker.FeishuRetryWorker` 走 Redis；v4 drop Redis 后这些段落已 deprecated。

行动：CCR 决议是否

- (a) revise `redis_layer_contract.md` 把 Notification 段标 deprecated + 指向本 spec；
- (b) 整 Redis spec 标 "future reference for multi-process / HA phase"，本 spec 取代 v0 落地义务。

本 spec 不动 `redis_layer_contract.md` 文件；仅在 §1.2.x 与 §10 列 drift 项。

### §10.2 `scheduler_layer_contract.md` v0 §3.2 `SchedulerDeps` — RESOLVED in `INN-153 [drift-consol]` (2026-05-06)

历史 drift（v0 文本，已修复）：spec §3.2 `SchedulerDeps` 含

```python
redis_client: RedisClient
redis_queue: RedisQueue
redis_pubsub: RedisPubSub
```

且 §7.2 alert path 写 "transport：`deps.redis_queue.push("queue:notif", QueueMessage(...))`"。

修复（`INN-153 [drift-consol]` 落 scheduler spec v0.1 fold-in）：`SchedulerDeps` 已改为

```python
notification_client: NotificationClient                          # per 本 spec §3.4
engine_event_callback: Callable[[EngineEvent], Awaitable[None]]  # in-process async fanout (replaces redis_pubsub events:* channels)
```

scheduler alert path 已改 `await deps.notification_client.enqueue(NotificationEnqueueRequest(event_kind="scheduler_alert", urgency="high", ...))`。EXEC-S2 落地时直接用 `NotificationClient.enqueue` 替代 `RedisQueue.push`，无 Redis 依赖。CLI spec `cli_layer_contract.md` §3.4 `notification_lifecycle` 已 wire `PgQueueWorker`；scheduler EXEC-S2 / `paper-run` daemon `build_deps_from_config` 时把同一个 `notification_client` 实例传入 `SchedulerDeps.notification_client`。

### §10.3 `redis_layer_contract.md` §5 Pub-Sub `events:notification:dlq` channel

drift：spec §5.2 channel 表锁 `events:notification:dlq` 由 `RedisQueue.dlq_push` 自动 emit 用于 ops alert。v4 drop Redis 后需要 in-process asyncio callback / 直接 `audit_log` warn 替代。

行动：本 spec **不**重定义"DLQ 事件总线"语义；DLQ 写入即写 audit_log warn (per §6.4) + Prometheus `notification_dlq_depth` Gauge 上升 + alert 阈值（spec §6.3）由 Grafana 拉。Pub-Sub 替代物 deferred 到未来真有"DLQ 即时 ops 通知"需求时单独 issue。CCR 决议是否在 redis spec drift 一起裁。

### §10.4 `storage_layer_contract.md` §1.1.5 INN-EXEC-A2 `NotificationDLQRepo`

drift：storage spec 锁 `NotificationDLQRepo` 在 §3.3 / §10.2 列为 5 个必做 repo class 之一；A2 已 merge 时该 repo class 实际由 storage owner 落地。本 spec **复用** A2 已 merge 的 `NotificationDLQRepo` 接口（`async def append(...)` / `async def fetch_by_event_kind(...)`），不重复定义；如果 A2 实际落地与 storage spec 文本不一致（如 method 名漂移），N2 acceptance 需要 catch 并提 blocker。

行动：本 spec 假设 A2 已合规落地；N1 EXEC 引入 `from ict_trader.storage.repositories.notification_dlq import NotificationDLQRepo`。如出现 ImportError → blocker 升 Main Session。

### §10.5 `scripts/notify_feishu.py`（OpenAPI 路径）retire

drift：handoff 脚本 + 现有 multica_workspace 多个 worktree 都有该文件，但 v0 spec 走 incoming webhook 路径（per §5.5）。

行动：N1 EXEC 在 src 落地 `FeishuWebhookAdapter` 后，**N2 或 follow-up PR 删除 `scripts/notify_feishu.py`**，并在 PR description 写明：迁移已完成，业务调用走 `NotificationClient.enqueue` + worker + Feishu webhook 路径。本 spec 不动该文件，CCR-free（脚本删除属 ops cleanup，不破业务 contract）。

### §10.6 `cli_layer_contract.md` §3.4 / §5.4 `notification_lifecycle` 已锁 `PgQueueWorker.from_config(cfg.notification, storage=storage)`

CLI spec 已锁 import path + try-import skip + factory call 形态。本 spec §4.1 `PgQueueWorker.from_config(config, *, storage, adapter_registry)` 与 CLI spec 不完全一致（CLI 没 wire `adapter_registry` 参数，因为 spec drafting 时 adapter_registry 概念尚未落地）。

行动：N1 PR 在 `notification.worker.PgQueueWorker.from_config` 签名中**默认**接受 `adapter_registry: ChannelAdapterRegistry | None = None`，None 时内部调 `build_adapter_registry(config)` factory；CLI spec lifecycle wire 不需改。这是 spec-internal 兼容性约束，不算 cross-spec drift；列在此处便于 N1 实施时确认。

CCR 责任：§10.2 已在 `INN-153 [drift-consol]` (2026-05-06) 落 scheduler spec v0.1 fold-in 修复；§10.1 / §10.3 由 redis_layer_contract.md owner 在 future cleanup PR 整段标 deprecated（不影响 v4 落地，可低优先级）；§10.4 drift 由 N2 acceptance catch + blocker；§10.5 / §10.6 不需 CCR。

---

## 11. 已知未决项（out-of-scope, defer to future issue / CCR）

1. **Telegram / Slack / Email / SMS / Discord adapter**：v1 引入；`NotificationChannelAdapter` Protocol 形态已锁，新 channel 走 PR 即可。
2. **Feishu rich card / interactive card / @ 语法**：v0 仅纯文本；rich card 留 v1。
3. **Cross-process worker leader election**：v0 single-instance；多机 / k8s leader election 留 future。
4. **Notification replay / re-send tool**：v0 不提供；故障排查走 SQL。
5. **Rate limit / 限流**：v0 不引；如未来发现 burst alert 触发飞书侧限流单独 issue。
6. **Drop-on-overload**：critical 不能丢；queue depth 高走 alert 不 drop。
7. **Cross-engine 内容指纹自动 dedup**：v0 仅 `idempotency_key`；future 单独 issue。
8. **Persistent message body version migration**：`payload` JSONB schema-less；producer 自带 `payload_version`。
9. **Telemetry shipping to Loki / Datadog**：INN-Observability batch。
10. **Encryption at rest / TLS in transit**：PG row 加密 / 飞书 https 由 storage / 飞书平台保证；不重复锁。
11. **Real broker order alert routing**：trade_manager 责任，notification 仅接收。
12. **Distributed tracing / OpenTelemetry span**：INN-Observability batch。
13. **业务 producer 实施**：`bias_engine` / `setup_engine` / `risk_engine` / `trade_manager` 调用 `enqueue` 的具体业务路径**不在本 spec scope**。
14. **Stale claim sweep**：v0 deferred；future 单独 issue 引入 `worker_heartbeat` 表 + 后台 reclaim task（spec §4.6）。
15. **Sent row gc CLI subcommand**：`ict-trader notification gc` deferred；v0 用手动 SQL 或 future ops job。
16. **Notification CLI subcommand**：`ict-trader notification list / replay / mark-resolved` deferred。
17. **Multi-tenant routing**：单 trader；多账户 / 多 chat 路由由 producer 自带 `chat_id` 字段 + adapter 注册多 webhook 留 future CCR。
18. **Webhook signature verification**：飞书 incoming webhook 不强制签名；如未来切 outgoing webhook + 验签留 future。

---

## 12. CCR 触发条件

- 任何修改 `NotificationMessage` / `NotificationEnqueueRequest` / `NotificationEnqueueResult` / `NotificationChannelAdapter` Protocol / `SendResult` 接口签名 / 语义。
- 任何引入新 channel adapter 类型对 `Literal["feishu"]` type alias 扩展（PR 内更新；不需 CCR，但需 spec §5.2 表更新）。
- 切换 transport（PG → Redis Streams / RabbitMQ / SQS / Kafka）。
- 引入 cross-process worker leader election 或 stale claim auto sweep。
- 修改 `notification_queue` / `notification_dlq` schema 字段或索引语义（小 column add / 默认值调整可走 spec PR 内 mini-revision，不需 CCR；改 PK / UNIQUE / NOT NULL / 删 column 走 CCR）。
- `urgency` 取值集合扩展（如加 `debug` / `trace`）。
- 引入 retry-inside-channel-adapter 行为（与 §5.1 unit test 矩阵冲突）。
- 修改 `idempotency_key` 命名约定 / 长度上限。
- 引入 multi-tenant chat / user 路由 → producer 接口扩字段。
- `urgency_routing` yaml 顶层结构变化（如把 list[channel] 改 dict[channel, weight]）。
