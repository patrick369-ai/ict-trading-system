# M2 INN-133 Scheduler Layer Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 APScheduler 3 (AsyncIOScheduler) + jobstore PostgreSQL 方向)
- Dispatched by: Main Session Claude
- Issue: `INN-133 [M2][LEAD][Stream-A] Scheduler spec — APScheduler + PostgreSQLJobStore`
- Branch: `m2-inn-133-scheduler-spec`
- Baseline: `8f025f0 Draft Redis layer spec for M2 INN-130 (#75)`
- Current task time: 2026-05-06 09:27:17 CST / `2026-05-06T09:27:17+08:00`
- Scope: spec-only（Scheduler 跨 context contract + INN-EXEC 3 sub-issue draft）；不触 src 业务代码、不改 `docs/m1/contracts.md`、不改真实 `.env`、不创建执行 issue、不修改 `docs/m2/storage_layer_contract.md` v0（其 §2.2 / §2.3 `apscheduler_jobs` 表 "Alembic 不显式管理" 决策保持不变）、不修改 `docs/m2/redis_layer_contract.md` v0（其 §4 `queue:notif` / §5 `events:scheduler:bar_closed` channel 命名沿用），也不动 `config/schedule.yaml`（v0 cron 表已 ready）。

Revision history:

- v0 (2026-05-06 09:27 CST)：初版 spec。production_tech_stack v3 §2.3 锁定 APScheduler 3 + PG jobstore 方向后，本 spec 落地：（1）`AsyncIOSchedulerService` 单例 + lifecycle；（2）`SQLAlchemyJobStore` (sync psycopg2 driver，与 storage spec async asyncpg 池显式分离)；（3）`JobRegistry` + `JobHandler` Protocol + per-job module + `PendingHandler` 占位器；（4）`config/schedule.yaml` → `ScheduleConfig` Pydantic v2 loader + per-job misfire / coalesce / max_instances 表；（5）显式声明 **bar-close trigger 不在 scheduler scope** —— data-event-driven，由 recorded-live / future live data adapter 通过 Redis `events:market_data:bar_closed` 推送；（6）失败处理走 listener + Prometheus + `audit_log` + 连续 N 次失败触发 `queue:notif` Feishu alert；（7）unit test 用 `MemoryJobStore` + `freezegun`，integration test 用 docker `timescale/timescaledb-ha:pg16` 真 PG `SQLAlchemyJobStore` 验证 restart recovery；（8）INN-EXEC 切分 3 sub-issue（S1 bootstrap + 3 v0 job handler / S2 PG jobstore + lifecycle + Prometheus / S3 QA acceptance + cron timing + restart recovery）。v0 实际 ready 的 handler：`daily_bias` / `health_check` / `ny_flatten`；其余 5 job 注册时使用 `PendingHandler` 占位器（不阻塞 schedule wiring，listener 走 `pending_skip` status 不触发 alert）。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 这是 production-grade 选择么？

**是**。APScheduler 3 (`AsyncIOScheduler` + `SQLAlchemyJobStore` 指向 PostgreSQL) 是 Python 调度事实标准：

- **APScheduler 3**：12+ 年社区成熟；async 路径稳定（`AsyncIOScheduler` + `AsyncIOExecutor`）；misfire / coalesce / lifecycle / pause-resume / persistent jobstore 全部原生支持；阻塞错误（如 handler 抛异常）由 `EVENT_JOB_*` listener 矩阵收口而不是吞掉。
- **PostgreSQL jobstore**：`SQLAlchemyJobStore(url="postgresql+psycopg2://...")` 在 systemd 重启 / 进程崩溃后能 `get_due_jobs(now)` 拉所有 missed trigger，按 `coalesce` / `misfire_grace_time` 决定补跑或放弃；`apscheduler_jobs` 表由 APScheduler 自管，不进 Alembic（与 storage spec §2.2 一致），避免 schema migration 与 APScheduler 升级冲突。
- **handler-as-string-reference**：spec §4.3 显式锁定 jobstore 不持久化 Class reference，只存 `job_name`（字符串）+ `args`；进程升级 / pickle 兼容性都不崩。这是 production 部署能"无感升级"的关键；很多 APScheduler 用户踩"重启后旧 pickle 反序列化失败"的坑就是因为存了 lambda / closure。
- **fail-fast on missing handler**：启动时 `_validate_against_config(schedule_config, registry)` 校验每个 yaml job 都有 handler，缺失立即崩；不允许"YAML 配了但代码没 handler"漂移。
- **alert 路径与 Redis / notification 模块对齐**：失败走 `queue:notif`（per `redis_layer_contract.md` §4），不在 scheduler 内部直连飞书；分层清晰，scheduler 不感知 vendor。

production-grade 的关键不是"选了 APScheduler"，而是 contract 锁定：spec §1.3 不变量（handler idempotent / time UTC-aware / jobstore 与 app pool 显式分离 / no business persistence in jobstore / bar-close 不进 scheduler / no auto-retry inside scheduler / secret 不进 git / caller transparency / yaml 是单一事实来源）；这些是真正避免"production 才发现 scheduler 把 LLM call 重复触发 / order 重复下"的护栏。

### Q1.2 加速产品落地么？

**是**。spec 通过五处设计加速落地：

1. **unblock daily_bias scheduled call**：`daily_bias` handler 业务形态在 §3.5.1 给出（mock LLM client + Redis cache + idempotent skip），INN-EXEC-S1 落地后立即与现有 `bias_engine/daily.py` + `adapters/llm/client.py` + `RedisCache` 对接，不需要等其他 spec。
2. **unblock ny_flatten EOD critical path**：`ny_flatten` 是 paper trading 必须的 EOD 风控 hook；spec §3.5.3 给出双路径（首选 `position_manager.flatten_all_open_positions` 真接口，缺时 fallback emit `events:position:flatten_request` pubsub event 让 trade_manager 异步消费），让 EOD critical risk 不被 trade_manager 实施进度阻塞。
3. **unblock bar-close pipeline trigger**：spec §3.4 明确 bar-close 不在 scheduler scope，bar pipeline 走 `events:market_data:bar_closed` Redis channel；INN-Recorded-Live RL3 / 未来 INN-Live spec 直接 wire publisher，不走 scheduler 中转，少一层延迟。
4. **PendingHandler 占位器**：5 个未 ready 的 job (`session_bias` / `orderflow` / `daily_review` / `weekly_review` / `cost_report`) 用 `PendingHandler` 占位让 schedule.yaml 全部 wire-up，而不是"等所有 engine ready 再起 scheduler"；listener 把 `JobNotReadyError` 转成 `pending_skip` status，不触发 alert，避免噪音。下游每完成一个 engine 替换 wiring 即可。
5. **MemoryJobStore + freezegun unit test 路径**：spec §6.1 锁定 unit test 不依赖真 PG，毫秒级跑全 cron / coalesce / misfire 矩阵；integration test 依赖 PG 才跑，与现有 `pytest-postgresql` 矩阵一致。开发-验证循环短。

不加速的反例（**避坑**）：

- 如果 scheduler 与 bar-close 混杂（cron `* * * * *` 模拟 bar-close trigger）：cron 时刻 ≠ vendor 实际推 bar 时刻，必然出现"调度时刻没数据 / 数据到了没调度"双向漂移；spec §3.4 / §1.3.6 显式拒绝此 anti-pattern。
- 如果 jobstore 复用 storage spec 的 async asyncpg engine：APScheduler 3 `SQLAlchemyJobStore` 是 sync engine，强行包 sync-in-async 是 anti-pattern（block event loop）；spec §4.1 / §4.2 显式分离两条 connection path。

### Q1.3 终态 vs 偷懒？

**终态**。

- **APScheduler 3 + PG jobstore 是终态**：自写 cron+supervisor 是 reinventing wheel，APScheduler 已解决 misfire / coalesce / lifecycle / pause-resume / persistent jobs 全部边界；Celery / Temporal 对单 trader 过度，APScheduler 是"够用且不过度"的唯一答案（per `production_tech_stack.md` §2.3）。
- **`PendingHandler` 占位器**是终态而非偷懒：spec §2.2 约定占位器抛 `JobNotReadyError`，listener 转 `pending_skip` status，metric 走 `scheduler_jobs_total{status="pending_skip"}`，不触发 alert；下游 engine ready 后只换 wiring，不动 schedule.yaml；这是"声明式 vs 命令式"的明确分层，不是"先空着以后再填"的偷懒。
- **handler 抛异常不自动 retry**是终态：spec §7.4 明确 retry 不在 scheduler 层（hidden retry loop 让 `daily_bias` / `ny_flatten` 这类有副作用的 job 重复执行风险高）；下次 cron trigger 自然重试 + 真需要"立即 retry"的语义由 handler 内部 `tenacity` 控制（per llm_provider_contract §3.4）。
- **alert 路径走 `queue:notif`** 是终态：scheduler 不直连飞书 webhook（耦合 + 失败时 alert 自身就 lost）；走 Redis queue + `notification.worker.FeishuRetryWorker` + DLQ → PG `notification_dlq` 兜底，与 redis_layer / storage_layer / notification 层一致。
- **handler-as-string-reference**：spec §4.3 锁定 `add_job(func="ict_trader.scheduler.runner:run_job_by_name", args=[job_name])`，jobstore 只存 `job_name` 字符串而非 Class reference / lambda；进程升级 / pickle 兼容性都不崩。这是 APScheduler 部署的关键终态，不少社区用户因为存 lambda / closure 而踩"重启后 pickle 反序列化失败"坑。

偷懒的反例（**spec 拒绝**）：

- "先用 cron 模拟 bar-close trigger"：cron 时刻 ≠ vendor 实际推 bar 时刻；§1.3.6 / §3.4 拒绝。
- "scheduler 内部自动 retry"：hidden retry loop + 副作用 job 重复执行风险；§7.4 拒绝。
- "缺 handler 时直接不注册 job"：让 schedule.yaml 与代码 wiring 漂移；§2.1 启动 fail-fast 拒绝；§2.2 `PendingHandler` 显式占位。
- "复用 storage spec async engine 给 jobstore"：sync-in-async 是 anti-pattern；§4.1 / §4.2 拒绝。
- "scheduler 直连飞书"：耦合 vendor + 失败时 alert lost；§7.2 走 `queue:notif`。

### Q1.4 我的 spec 是否过度设计？哪些用途可 v0 不做？

**v0 三个 ready handler (`daily_bias` / `health_check` / `ny_flatten`) + bootstrap + jobstore + lifecycle 的底座必做；其余业务实施全部 defer 到下游 EXEC**。

v0 必做（INN-EXEC-S1 / S2 / S3）：

- **S1**：`AsyncIOSchedulerService` interface + `JobRegistry` + `JobHandler` Protocol + `JobContext` / `JobResult` / `JobInfo` Pydantic envelope + `ScheduleConfig` yaml loader + `PendingHandler` + `daily_bias` / `health_check` / `ny_flatten` 三个 ready handler 业务 wiring + 全 unit test。
- **S2**：`SQLAlchemyJobStore` 接入 + `service.start/shutdown/pause/resume/pause_job/resume_job/reschedule_job/list_jobs/get_next_run_time` 实现 + listener 矩阵 + Prometheus metric + `audit_log` 写入 + `events:engine:health` pubsub + `queue:notif` alert 路径 + integration test (PG jobstore restart recovery)。
- **S3**：QA acceptance + cron timing + restart recovery + runbook。

v0 显式 defer（spec §1.2 / §11）：

- **bar-close trigger**：data-event-driven，不在 scheduler scope；publisher / subscriber 由 INN-Recorded-Live RL3 / 未来 INN-Live spec / INN-bar-pipeline-consumer spec 各自完成。
- **APScheduler 4.x async-native data store**：4.x GA 后单 issue 评估迁移成本（CCR）。
- **distributed scheduler / multi-node leader election**：cloud / production hardening single issue。
- **job priority queues / DAG**：APScheduler 不原生支持；如需要单独 issue 引入或换 Celery / Temporal。
- **hot reload of `schedule.yaml`**：v0 锁显式 `reschedule_job` API；future watch + apply 自动化单独 issue。
- **job timeout wrapper**：v0 由 caller handler 自带 timeout；如出现普遍超时治理需求，单独 issue 引入。
- **`session_bias` / `orderflow` / `daily_review` / `weekly_review` / `cost_report` 真实 handler 业务实施**：等下游 engine ready 后单独 INN-EXEC issue（参考 S1 模式：写 `jobs/<name>.py` + 替换 `PendingHandler` wiring + 加 unit test）。
- **scheduler-driven engine 启停 supervisor**：systemd 角色，per `production_tech_stack.md` §2.7；本 spec 不接管。
- **job replay UI / 历史可视化**：v0 `audit_log` JSONB 已能 SQL 查询；可视化留 future Grafana 或独立工具。

不属过度设计的部分：

- **`SchedulerDeps` DI envelope**：handler 不直接 import 单例，所有依赖通过 `context.deps` 拿；便于 unit test monkeypatch；这是 spec §3.2 / §3.5 让 handler 独立可测的必备结构。
- **`PendingHandler` 占位器** + `JobNotReadyError`：spec §2.2 / §3.3 锁定的"声明式占位"模式；让 schedule.yaml 与代码 wiring 解耦渐进 ready，不是 over-engineering。
- **handler-as-string-reference**：spec §4.3 jobstore 只存 `job_name`；避免 pickle Class reference 坑；这是 APScheduler 部署的关键终态。
- **listener 矩阵 + Prometheus + audit_log + alert 三层 observability**：scheduler 是 cross-cutting，故障必须能 trace；少一层都会让 production 调试痛苦。
- **MemoryJobStore + freezegun unit + 真 PG integration 双层测试**：cron / coalesce / misfire 边界很多，纯 mock 很容易漏；fakeredis 模式在 redis_layer spec 已成功，本 spec 复用模式。

---

## 2. 现状调研（INN-133 任务步骤 1 答案）

### 2.1 8 个 cron job v0 必做 / 可 placeholder 拆分

| job | v0 必做？ | 理由 |
| --- | --- | --- |
| `daily_bias` | **必做** | INN-bias-daily handler 已 in-place（`bias_engine/daily.py` + `bias_engine/prompts/daily_bias_v0.md`）；wiring 即可 unblock LLM scheduled call |
| `session_bias` x3 | placeholder | INN-bias-session 业务实施未起；占位避免阻塞 schedule wiring |
| `orderflow` | placeholder | INN-orderflow engine 未起；占位 |
| `ny_flatten` | **必做** | EOD critical 风控；handler 走 trade_manager 接口或 fallback emit pubsub event；不能等 |
| `daily_review` | placeholder | INN-trade-review 未起；占位 |
| `weekly_review` | placeholder | INN-trade-review 未起；占位 |
| `health_check` | **必做** | scheduler 自身 + PG / Redis / bar pipeline 健康度监控；不能没有 |
| `cost_report` | placeholder | INN-llm-cost 未起；占位 |

v0 必做 3 个 (`daily_bias` / `health_check` / `ny_flatten`) handler 业务形态在 spec §3.5 已锁；其他 5 个用 `PendingHandler` 占位（spec §2.2）。

### 2.2 Bar-close trigger 是 cron-driven 还是 event-driven？

**event-driven，不在 scheduler scope**（spec §3.4 锁定）。

理由：

- 真实 vendor closed bar 推送时刻 ≠ 标准 cron 时刻（vendor 通常每分钟 +0~5s 推 1m bar，且交易所 holiday / halts / low-volume bar 会跳过）。
- cron `* * * * *` 只能 fire 时间点，不能 fire 数据事件；用 cron 模拟 bar-close 会出现"调度时刻没数据 / 数据到了没调度"的双向漂移。
- 业务下游（detector / setup_engine / trade flow）真正等的是"closed Candle 到了"，不是"分钟换页"。

正确路径：

```
recorded-live import → market_data_candles (PG)
                              ↓
RecordedLiveCandleSource async iterator
                              ↓ yields ClosedBarSourceStep
async_m1_closed_bar_inputs_from_source_steps  (existing, 不动)
                              ↓
M1BarDrivenRunner.run_pseudo_live_async  (existing, 不动)
                              ↓
(optional) emit Redis pubsub events:market_data:bar_closed for cross-process subscriber
```

scheduler 与 bar-close 唯一接触点 = `health_check` 每分钟 ping bar pipeline watermark（`cache:other:bar_pipeline:last_watermark`），超过 freshness threshold 触发 `events:engine:health` warning + `queue:notif` alert。

### 2.3 Jobstore 用 PG，unit test 怎么 mock？

**unit test 用 `apscheduler.jobstores.memory.MemoryJobStore`，不接 SQLite / PG**（spec §6.1 锁定）。

理由：

- APScheduler 3 `MemoryJobStore` 与 `SQLAlchemyJobStore` 共享同一 `BaseJobStore` 接口；handler 触发 / coalesce / misfire / lifecycle 行为对 unit test 100% 等价。
- SQLite in-memory 是 storage spec 的选择（与 SQLAlchemy 2 async path 配套），但 APScheduler 3 SQLAlchemy 2 jobstore 兼容性弱，且 SQLite 的 sync vs async 路径与 APScheduler 内部 thread pool 交互复杂；不必在 unit test 层引入。
- 真 PG `SQLAlchemyJobStore` 行为留 integration test (`tests/integration/scheduler/test_pg_jobstore.py`，`@pytest.mark.requires_postgres`)，covers restart recovery 等 MemoryJobStore 无法验证的真 IO 路径。

`freezegun` 配合 `MemoryJobStore`：把时间往前跳过 cron 触发点 / misfire window，断言 listener 触发 / metric label / `JobResult.status` 路径正确。

### 2.4 与 Redis pub-sub 的关系

scheduler 与 Redis 的接触点（spec §3.5 / §7.2 锁定）：

| 关系 | 形态 |
| --- | --- |
| scheduler emit job event → Redis channel → consumer (engine) subscribe | **不**走 scheduler 直接 emit；只在 handler 内部按需 `deps.redis_pubsub.publish(...)`（如 `health_check` emit `events:engine:health`、`ny_flatten` fallback emit `events:position:flatten_request`） |
| 直接 in-process callback | scheduler 触发 handler 是同进程 async call，handler 内部决定是否 emit 跨进程 event |
| scheduler 自身故障告警 | listener 捕获 `EVENT_JOB_ERROR` / `EVENT_JOB_MAX_INSTANCES` → `deps.redis_queue.push("queue:notif", ...)` → `notification.worker.FeishuRetryWorker` 消费 |
| bar-close 事件 | **不**由 scheduler 中转；直接 data adapter → `events:market_data:bar_closed` → bar pipeline subscriber（spec §3.4） |

总结：scheduler 是"触发器 + lifecycle"，Redis pub-sub / queue 是"transport"；spec 锁定 transport 仅由 handler 按需用，scheduler 自身只在 alert 路径使用 `queue:notif`。

---

## 3. 交付物

1. ✅ `docs/m2/scheduler_layer_contract.md` v0（§1-§12 完整，含 In-range / Out-of-range / 不变量 / Job Registry / Handler Protocol / Bar-close 边界 / Jobstore / Misfire / Test / Failure Handling / Observability / Lifecycle / INN-EXEC 3 sub-issue 切分 / CCR 触发条件）
2. ✅ `docs/session_breaks/2026-05-06-m2-inn-133-scheduler-spec-handoff.md`（本文）
3. ✅ PR `m2-inn-133-scheduler-spec`（待推送）
4. ⏳ Multica issue 第一条 comment（Self-question 4 答案 + PR 链接）

---

## 4. 范围声明

允许：

- 新建 `docs/m2/scheduler_layer_contract.md`
- 新建 `docs/session_breaks/2026-05-06-m2-inn-133-scheduler-spec-handoff.md`

禁止（per INN-133 issue 不负责范围）：

- ❌ src 业务代码 / scheduler 实际实现 / job handler 实际逻辑
- ❌ 改 `docs/m1/contracts.md` / `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / `docs/ADR/`
- ❌ 修改 `docs/m2/storage_layer_contract.md` v0（其 §2.2 / §2.3 `apscheduler_jobs` 表 "Alembic 不显式管理" 决策保持不变）
- ❌ 修改 `docs/m2/redis_layer_contract.md` v0（其 §4 `queue:notif` / §5 `events:scheduler:bar_closed` channel 命名沿用）
- ❌ 修改 `config/schedule.yaml`（v0 cron 表已 ready；如未来 INN-EXEC PR 加 `misfire_grace_time` 字段需同步更新本 spec §2.2 表）
- ❌ 接 broker / live LLM / 真实订单
- ❌ 创建 INN-EXEC 执行 issue（Main Session Claude 在 spec PR merge 后创建）
- ❌ 动 detector / setup / risk / order / execution / position / review / data_pipeline 业务模块

---

## 5. 后续 dispatch 建议（供 Main Session Claude）

1. spec PR review / merge 后，按 spec §10.4 依赖偏序创建 3 个 INN-EXEC sub-issue：
   - INN-EXEC-S1 [FLOW] `ict-trading-flow`：bootstrap + JobRegistry + 3 v0 job handler (`daily_bias` / `health_check` / `ny_flatten`)
   - INN-EXEC-S2 [FLOW] `ict-trading-flow`：PG jobstore + lifecycle + Prometheus + listener + audit + alert（依赖 S1）
   - INN-EXEC-S3 [QA] `ict-qa-replay`：integration acceptance + cron timing + restart recovery + runbook（依赖 S1+S2）
2. INN-EXEC-S1 依赖 INN-EXEC-R1（RedisCache + RedisClient 底座）+ INN-127 INN-EXEC-A2（StorageEngine + AuditRepo），需要 Main Session Claude 协调依赖偏序；如 R1 / A2 还在 in-flight，S1 可先把 handler skeleton + unit test mock deps 做掉，wiring 留给 R1 / A2 merge 后小 PR。
3. INN-EXEC-S2 依赖 INN-EXEC-R2（RedisQueue 底座，alert 用）+ INN-EXEC-S1；S2 启动前确认两者已 merge。
4. INN-EXEC-S3 依赖 S1+S2 全部 merge；运行 PG / Redis 双 docker，验证 restart recovery 与 cron timing。
5. 后续 5 个 placeholder job (`session_bias` x3 / `orderflow` / `daily_review` / `weekly_review` / `cost_report`) 真实 handler 实施时，参考 S1 模式：写 `jobs/<name>.py` + 替换 `PendingHandler` wiring + 加 unit test；不需要新 spec PR。
6. INN-cli-api（A8）spec 起手时引用本 spec §9.1 `AsyncIOSchedulerService` interface + §9.2 CLI integration hook，不需要重新设计 scheduler 接口。
7. INN-Recorded-Live RL3 / 未来 INN-Live spec 实施 `events:market_data:bar_closed` publisher 时引用本 spec §3.4，channel 命名锁定。

---

## 6. Open Questions for Main Session Claude

无 blocker。spec 已按 production_tech_stack v3 §2.3 + storage_layer_contract v0 §2.2 / §2.3 + redis_layer_contract v0 §4 / §5 + recorded_live_data_contract v0 + schedule.yaml v0 全部对齐；不需要额外 User 决议。

如未来 INN-EXEC-S1 / S2 / S3 实施时发现 spec 漏洞（如 APScheduler 3.x 某 minor 版本 listener 行为变化导致 spec §7.1 listener 矩阵不可实现，或 `SQLAlchemyJobStore` 5.x sync engine 行为与 spec §4 假设不符），由 `ict-trading-flow` / `ict-qa-replay` 提 blocker / CCR，不私改 spec。
