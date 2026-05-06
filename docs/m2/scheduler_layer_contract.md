# M2 Scheduler Layer Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 APScheduler 3 (AsyncIOScheduler) + jobstore PostgreSQL 方向)
- Dispatched by: Main Session Claude
- Source: `docs/m2/production_tech_stack.md` v3 §2.3（commit `35cbedd`）；`docs/m2/storage_layer_contract.md` v0 §2.2 / §2.3（PR #72，merged at `05d4f2f`）；`docs/m2/redis_layer_contract.md` v0 §4 / §5（PR #75，merged at `8f025f0`）；`docs/m2/recorded_live_data_contract.md` v0（PR #74，merged at `2fdd489`）；`config/schedule.yaml`（已存在的 8 job cron 表）；`instructions/SOUL.md` ⓪ Top-Down 分析链（HTF Bias → Daily Profile → Session Bias → Kill Zone → HTF PDA → LTF CISD/MSS → Entry/SL/TP）。
- Investigation baseline: `8f025f0 Draft Redis layer spec for M2 INN-130 (#75)`
- Current task time: 2026-05-06 09:27:17 CST / `2026-05-06T09:27:17+08:00`
- Status: Draft v0 for `INN-133`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow` / `ict-qa-replay`.

Revision history:

- v0 (2026-05-06 09:27 CST)：初版 spec。production_tech_stack v3 §2.3 锁定 APScheduler 3 AsyncIOScheduler + PG-backed jobstore 方向后，本 spec 落地：（1）`AsyncIOSchedulerService` 单例 + lifecycle（`start` / `pause` / `resume` / `shutdown`）；（2）`SQLAlchemyJobStore`（sync psycopg2 driver，与 storage spec async asyncpg 池显式解耦）；（3）`JobRegistry` + `JobHandler` Protocol（`async def run(context: JobContext) -> JobResult`）+ per-job module `src/ict_trader/scheduler/jobs/<name>.py`；（4）`config/schedule.yaml` → `ScheduleConfig` Pydantic v2 loader，热 reload 走 `reschedule_job` 接口；（5）显式声明 **bar-close trigger 不在 scheduler scope** —— 它是 data-event-driven，由 `recorded_live_data_contract` / 未来 live data adapter 通过 Redis `events:market_data:bar_closed` 推送，由 bar pipeline subscriber 消费；（6）per-job misfire / coalesce 策略；（7）prometheus job metrics + `audit_log` JSONB context；（8）连续 N 次 fail 触发 `queue:notif` Feishu alert，与 `redis_layer_contract` §4 / `notification` 模块对齐；（9）unit test 用 `MemoryJobStore` + `freezegun`，integration test 用 docker `timescale/timescaledb-ha:pg16` 真 PG；（10）INN-EXEC 切分 3 sub-issue（S1 bootstrap + 3 v0 job handler / S2 PG jobstore + lifecycle hooks + Prometheus / S3 integration acceptance + cron timing + restart recovery）。v0 实际 ready 的 handler：`daily_bias`（INN-bias-daily 已 in-place）/ `health_check` / `ny_flatten`；其余 5 job（`session_bias` x3 / `orderflow` / `daily_review` / `weekly_review` / `cost_report`）注册时使用 `PendingHandler` 占位器（启动 schedule 但 handler 抛 `JobNotReadyError` + audit warn，不让缺 handler 阻塞 schedule wiring）。

---

本文是 cron / interval-driven job orchestration 跨 context contract — 它把 `config/schedule.yaml` 已锁的 8 个 cron 表项映射到 APScheduler 3 AsyncIOScheduler，定义 job handler 接口、jobstore 持久化、misfire / coalesce 策略、lifecycle、observability 与失败处理边界。本 spec 不替代 `docs/m1/contracts.md`（M1 domain contract，schedule 不属业务实体），不替代 `docs/m2/storage_layer_contract.md`（jobstore 表由 APScheduler 自管，非 Alembic-managed），不替代 `docs/m2/redis_layer_contract.md`（pub-sub / queue / DLQ 是 scheduler 失败回退的 transport，本 spec 复用其 namespace）。

Scheduler 是 cross-cutting infrastructure，**不读 detector / setup / risk 私有结构、不替业务做交易决策**。它只决定"何时调用某个 handler"；handler 内部执行什么、产出什么、与 contract 的关系，由各 caller engine spec 负责。任何修改 handler interface / job registry shape / jobstore 选型的变更必须先走 CCR；任何新增 cron 表项可在 PR 内更新 `config/schedule.yaml` + 本 spec §2.2 表，不需要 CCR。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. `apscheduler>=3.10` (`apscheduler.schedulers.asyncio.AsyncIOScheduler`) 单 instance + 单 jobstore + 单 executor。
2. `AsyncIOSchedulerService` 单例 wrapper：`from_config()` / `start()` / `shutdown()` / `pause()` / `resume()` / `pause_job(id)` / `resume_job(id)` / `reschedule_job(id, trigger)` / `list_jobs()` / `get_next_run_time(id)` / `_reset_for_test()`；APScheduler 实例由内部持有，业务 caller 不直接拿 `BaseScheduler`（caller transparency）。
3. **JobRegistry** (`src/ict_trader/scheduler/registry.py`)：`register(name, handler)` + `get(name)` + `all()`；启动时把 `config/schedule.yaml` 与 registry 比对，确保每个 job name 都有 handler（缺失走 `PendingHandler` 占位器，spec §2.2）。
4. **JobHandler Protocol** + **`JobContext` / `JobResult`** Pydantic v2 envelope（spec §3.1 / §3.2）。
5. **Per-job module** `src/ict_trader/scheduler/jobs/<job_name>.py`，每个 module 暴露一个 `Handler` 类实现 `JobHandler` Protocol；v0 实际 ready handler：`daily_bias` / `health_check` / `ny_flatten`；其他 5 job 用 `PendingHandler` 占位器（spec §2.2）。
6. **Schedule config loader** `src/ict_trader/scheduler/config.py`：`ScheduleConfig` Pydantic v2，从 `config/schedule.yaml` 加载，转 APScheduler trigger（cron / interval / list-of-cron）；timezone 从 `system.yaml` `timezone` 字段读（默认 `America/New_York`）。
7. **Jobstore**：`apscheduler.jobstores.sqlalchemy.SQLAlchemyJobStore`，URL `postgresql+psycopg2://...`（sync driver；与 `storage_layer_contract.md` async asyncpg 池**显式分离**，spec §4）。
8. **Executor**：`apscheduler.executors.asyncio.AsyncIOExecutor`（与 `AsyncIOScheduler` 配套，handler 是 `async def`）。
9. **Misfire / coalesce** per-job 策略（spec §5）。
10. **Lifecycle hooks**：service `start()` / `shutdown()` 由 CLI app（INN-cli-api scope）通过 stable factory 调用；spec 锁定接口 + signal handler 行为。
11. **Failure handling**：handler 抛异常 → APScheduler `EVENT_JOB_ERROR` listener 捕获 → log + Prometheus counter + audit_log + 连续 N 次 fail 触发 `queue:notif` alert（spec §7）。
12. **Observability**：prometheus_client metric `scheduler_jobs_total{name,status}` Counter / `scheduler_job_duration_seconds{name}` Histogram / `scheduler_next_run_timestamp{name}` Gauge / `scheduler_state` Gauge（spec §8）。
13. **Test 矩阵**：unit 用 `MemoryJobStore` + `freezegun` + `AsyncIOScheduler` 真实 instance（毫秒级 cron 触发）；integration 用 docker `timescale/timescaledb-ha:pg16` 真 PG `SQLAlchemyJobStore` 验证持久化 + restart recovery（spec §6）。
14. **CCR-free 增量空间**：在 `config/schedule.yaml` 增减 job、调整 cron、调整 misfire_grace_time / coalesce 默认表（spec §5.2），无需 CCR；新增 job 必须先在 `src/ict_trader/scheduler/jobs/` 添加 handler module（或 `PendingHandler`）+ 更新 spec §2.2 表。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **Bar-close trigger**：bar-close 是 data-event-driven（recorded-live capture / 未来 live broker WS），不是 cron job。本 spec **明确不接管**；data adapter（per `recorded_live_data_contract.md`）/ 未来 `LiveCandleSource` 自行通过 Redis `events:market_data:bar_closed` channel 推 closed bar event，bar-pipeline subscriber 消费。spec §3.4 给出形态锁定但实施由 INN-Recorded-Live (RL3) / 未来 INN-Live spec 各自完成。
2. **APScheduler 4.x async-native jobstore**：APScheduler 4 提供 `data_store` 抽象（含原生 async PG），但 4.x 仍 alpha；v0 锁 3.x SQLAlchemyJobStore + sync psycopg2 driver。future 升 4.x 走 CCR。
3. **Distributed scheduler / multi-node leader election**：单 instance 起步；APScheduler 不原生支持分布式（社区 plugin 不稳定）。多 node 部署留 cloud hardening issue。
4. **Job priority queues**：APScheduler 不原生支持 priority。如未来需要"critical job 抢占"，单独 issue 引入或换 Celery（v0 不做）。
5. **Job dependency graph / DAG**：spec 锁定 cron / interval / one-off triggers；DAG 编排由 caller 自行用 asyncio TaskGroup 在 handler 内组合（不引 Airflow / Prefect）。
6. **Scheduler-driven engine 启停**：scheduler 不负责 engine process supervisor（systemd 角色，per `production_tech_stack.md` §2.7）。scheduler 进程 crash → systemd 重启 → 从 PG jobstore 恢复 in-flight job。
7. **历史 job run audit replay UI**：v0 把 job run summary 写 `audit_log` JSONB；可视化 / replay UI 留 future grafana 或独立工具。
8. **Hot reload of `schedule.yaml` without restart**：v0 提供 `reschedule_job(id, trigger)` 显式接口（INN-cli-api 可调），但**不**做"yaml 改动 → file watcher 自动 apply"自动化；显式调用避免静默调度漂移。
9. **Job timeout / hard kill**：handler 抛异常会被 listener 捕获，但 **handler 自身阻塞死循环**（如卡在外部 IO 等无 timeout）spec **不强行**注入 `asyncio.wait_for` 包裹；caller handler 必须自带 timeout（spec §3.1 锁定）。Future 如果出现普遍超时治理需求，单独 issue 引入 wrapper。
10. **业务 handler 实施**：`daily_bias` / `health_check` / `ny_flatten` 三个 v0 handler 的具体业务逻辑（与 LLM client / engine / broker / position state 的交互）只在 spec §3.5 给出 contract 形态，真实代码在 INN-EXEC-S1 落地；其余 5 job (`session_bias` x3 / `orderflow` / `daily_review` / `weekly_review` / `cost_report`) handler 业务实现等下游 engine ready 后单独 INN-EXEC issue 推进，本 spec 仅锁 `PendingHandler` 占位器形态。

### 1.3 不变量

1. **Scheduler 是 cross-cutting infrastructure**，不读 detector 私有结构、不替业务做交易决策。它只做"在某时刻把控制权 yield 给某 handler"；业务语义由 handler 自负。
2. **Handler 是 idempotent**：scheduler `coalesce=True` + APScheduler restart recovery 都可能让同一 trigger 多触发一次；handler 必须幂等（v0 acceptance 要求每个 handler 在 spec §3.5 显式声明幂等性策略）。
3. **Time field 一律 timezone-aware**：cron 解析时 timezone 来自 `system.yaml.timezone`（默认 `America/New_York`）；APScheduler 内部全 UTC；`JobContext.scheduled_run_time` / `JobResult.started_at` / `finished_at` 永远 UTC-aware。
4. **Jobstore 与 app 数据库连接显式隔离**：APScheduler 3 `SQLAlchemyJobStore` 用 sync `psycopg2`（同一 PG instance、同一 database、不同 connection / 不同 SQLAlchemy engine）；不复用 `storage/db.py` 的 async asyncpg engine（混用 sync/async engine 在 SQLAlchemy 2 中是 anti-pattern）。两者通过同一 PG instance 透明共存。
5. **No business persistence in jobstore**：`apscheduler_jobs` 表只存 trigger 元数据 + serialized callable args；trade history / pnl / audit 持久化走 `storage_layer_contract.md` §2.2 表。Jobstore 重建（schema drop / recreate）不应丢失业务数据。
6. **Bar-close trigger 不进 scheduler**：scheduler 只处理 cron / interval / one-off triggers；bar-close 是 data-event 必须走 `events:market_data:bar_closed` Redis channel（spec §3.4）。caller 误把"bar 闭合后调用"塞 scheduler `interval=1m` 是 anti-pattern（cron 时刻 ≠ vendor 实际推 bar 时刻），spec §3.4 显式拒绝。
7. **Failure 不吞异常**：handler 抛异常 → listener 捕获 + 入 metric + audit + alert；**不**自动 retry handler（避免 hidden retry loop 让数据 / order 重复执行）；retry 由 handler 内部决定（per-handler idempotency contract）。
8. **Secret 永远不进 git**：jobstore PG URL 走 `!env JOBSTORE_DATABASE_URL`（与 storage spec async URL 不同 env var，避免混用）；`.env.example` 加 placeholder。
9. **Caller transparency**：业务模块通过 `JobHandler` Protocol 接入；不感知 APScheduler SDK / Trigger 类 / Job 类。换 scheduler 实现（如未来切 APScheduler 4 / Temporal）不应让 handler 改业务逻辑。
10. **Schedule yaml 是单一事实来源**：所有 cron / interval 定义在 `config/schedule.yaml`；spec § 2.2 表 mirror 它（同步责任在 PR 提交者）。代码硬编码 cron string 是 anti-pattern。

---

## 2. Job Registry

### 2.1 `JobRegistry` 接口

`src/ict_trader/scheduler/registry.py` 暴露：

```python
class JobRegistry:
    """Process-local registry mapping job_name → JobHandler instance."""

    def __init__(self) -> None: ...

    def register(self, name: str, handler: JobHandler) -> None: ...

    def get(self, name: str) -> JobHandler: ...   # raises KeyError if missing

    def all(self) -> Mapping[str, JobHandler]: ...

    def reset(self) -> None: ...                  # test helper
```

约束：

- `register` 校验：`name` 必须 match `[a-z][a-z0-9_]{0,63}`；handler 必须实现 `JobHandler` Protocol（duck-typed via `hasattr(..., "run")`，运行时 assert）。
- 重复 `register(name, ...)` 抛 `ValueError`（防止配置漂移）。
- 启动时 `AsyncIOSchedulerService.start()` 调用 `_validate_against_config(schedule_config, registry)`：每个 yaml 中的 job name 必须能在 registry 找到 handler；缺失 → 启动 fail-fast（不允许"YAML 配了但代码没 handler"）。

### 2.2 v0 job 表（mirror `config/schedule.yaml`）

| job_name | trigger（cron 表达式 / interval） | handler 状态 | 实施 owner | misfire_grace_time (s) | coalesce | max_instances |
| --- | --- | --- | --- | --- | --- | --- |
| `daily_bias` | `0 0 * * *` (ET 00:00 daily) | **READY** (`jobs/daily_bias.py`) | INN-EXEC-S1 | `1800` (30 min) | `True` | `1` |
| `session_bias` | `[0 2 * * *, 0 7 * * *, 0 13 * * *]` (London / NY AM / NY PM 前) | `PendingHandler`（等 INN-bias-session） | future EXEC | `600` (10 min) | `True` | `1` |
| `orderflow` | `*/15 * * * *` (every 15 min) | `PendingHandler`（等 INN-orderflow） | future EXEC | `120` | `True` | `1` |
| `ny_flatten` | `55 15 * * 1-5` (Mon-Fri 15:55 ET) | **READY** (`jobs/ny_flatten.py`) | INN-EXEC-S1 | `60` | `False`（每天独立必须执行） | `1` |
| `daily_review` | `0 16 * * *` (16:00 ET daily) | `PendingHandler`（等 INN-trade-review） | future EXEC | `1800` | `True` | `1` |
| `weekly_review` | `0 17 * * 5` (Friday 17:00 ET) | `PendingHandler`（等 INN-trade-review） | future EXEC | `3600` | `True` | `1` |
| `health_check` | `* * * * *` (every minute) | **READY** (`jobs/health_check.py`) | INN-EXEC-S1 | `30` | `False`（每分钟独立） | `1` |
| `cost_report` | `0 0 1 * *` (monthly 1st 00:00 ET) | `PendingHandler`（等 INN-llm-cost） | future EXEC | `7200` (2h) | `True` | `1` |

**约定**：

- `coalesce=True`（如 `daily_bias`）：scheduler 启停 / misfire 后只跑最近一次；适合"我要的是当下结果，过去 missed run 不必补"。
- `coalesce=False`（如 `health_check` / `ny_flatten`）：每个 missed run 独立补跑；适合"每个时刻的事件都不能丢"。
- `misfire_grace_time`：超过此 grace window 直接放弃这次 trigger；spec 默认值见上表，PR 调整需更新本表。
- `max_instances=1`：同一 job 不允许并发运行（防 handler 不可重入导致状态错乱）。

**`PendingHandler` 占位器**（`src/ict_trader/scheduler/handlers/_pending.py`）：

```python
class PendingHandler:
    def __init__(self, job_name: str, owner_issue: str | None = None) -> None: ...

    async def run(self, context: JobContext) -> JobResult:
        raise JobNotReadyError(
            f"job '{self.job_name}' handler pending; owner={self.owner_issue}"
        )
```

行为：

- `JobNotReadyError` 是 spec-level subclass of `RuntimeError`；listener 把它当 expected `pending_skip` 而非 `error`，metric 走 `scheduler_jobs_total{name=..., status="pending_skip"}`，**不**触发 alert（避免 spec-known pending job 持续告警）。
- 一旦下游 engine ready（如 INN-bias-session merge），将 `PendingHandler` 替换为真实 handler 时**不需要**改 `schedule.yaml`，只在 `src/ict_trader/scheduler/jobs/__init__.py` 改 wiring。

### 2.3 Per-job module 命名约定

`src/ict_trader/scheduler/jobs/<job_name>.py`（snake_case，与 yaml key 一致）。每个 module 暴露：

```python
JOB_NAME = "daily_bias"

class Handler:
    def __init__(self, ...inject deps...) -> None: ...
    async def run(self, context: JobContext) -> JobResult: ...

def build(deps: SchedulerDeps) -> Handler:
    """Factory called once at process startup; receives DI-injected deps."""
```

`src/ict_trader/scheduler/jobs/__init__.py` 中 `build_registry(deps) -> JobRegistry` 把每个 module 的 `build()` 调一遍并 `registry.register(JOB_NAME, handler)`。`PendingHandler` job 走 `_pending.PendingHandler(JOB_NAME, owner_issue=...)`。

---

## 3. Handler Protocol & Bar-Close Boundary

### 3.1 `JobHandler` Protocol

`src/ict_trader/scheduler/types.py`：

```python
class JobHandler(Protocol):
    """Async callable invoked by AsyncIOScheduler at trigger time."""

    async def run(self, context: JobContext) -> JobResult: ...
```

约束：

- `run` 必须是 `async def`；返回 `JobResult`，**不允许** `None` / 业务自定义 dict。
- handler 自身负责 timeout：业务 IO（LLM / broker / DB / Redis）必须有显式 `asyncio.wait_for(...)` 或 client 层 timeout；spec 不强行注入 wrapper（per §1.2.9）。
- handler **必须 idempotent**：spec §1.3.2 要求 + 每个 v0 handler 在 §3.5 显式声明 idempotency 策略。
- handler 抛异常会被 `EVENT_JOB_ERROR` listener 捕获 + 走 §7 流程；**不允许** 在 handler 内 `try / except: pass` 静默吞异常。

### 3.2 `JobContext`

```python
class JobContext(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_name: str                          # e.g. "daily_bias"
    job_id: str                            # APScheduler job id (== job_name in v0)
    scheduled_run_time: datetime           # UTC-aware; trigger 计划时刻
    invoked_at: datetime                   # UTC-aware; listener 调度真实时刻
    correlation_id: UUID                   # 每次 invocation 新生成；进 audit / metric label
    misfire_grace_time_seconds: float      # 当前生效的 misfire grace
    is_misfire_recovery: bool              # APScheduler 标记 misfire 后补跑
    deps: SchedulerDeps                    # DI 注入: storage / redis / llm_client / notification dispatcher / config
```

`SchedulerDeps` 是 v0 引入的 dependency injection envelope（`src/ict_trader/scheduler/deps.py`）：

```python
class SchedulerDeps(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True, frozen=True)

    storage: StorageEngine                 # per storage_layer_contract.md
    redis_client: RedisClient              # per redis_layer_contract.md §2
    redis_queue: RedisQueue                # per redis_layer_contract.md §4 (for notif alerts)
    redis_pubsub: RedisPubSub              # per redis_layer_contract.md §5 (for events:engine:health)
    llm_client: LLMClient                  # per llm_provider_contract.md
    schedule_config: ScheduleConfig
    system_config: SystemConfig            # 时区 / 业务参数
```

DI 在进程启动时构造一次，传入 `build_registry(deps)`。handler 不直接 `import` 单例，所有依赖通过 `context.deps` 拿（便于测试 monkeypatch）。

### 3.3 `JobResult`

```python
class JobResult(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    job_name: str
    correlation_id: UUID
    started_at: datetime                   # UTC-aware
    finished_at: datetime                  # UTC-aware
    status: Literal["ok", "skipped", "no_op", "pending_skip"]
    summary: str | None = None             # one-line 概要，进 audit JSONB
    metrics: dict[str, int | float | str] = Field(default_factory=dict)  # handler-specific 指标
```

约束：

- `status="ok"`：handler 正常完成业务路径；`metrics` 字段 handler 自定（如 `daily_bias` 写 `{"llm_latency_ms": 1234, "cache_hit": 1}`）。
- `status="skipped"`：handler 决定本次跳过（如 `ny_flatten` 在 holiday / 已 flat 状态跳过）；`summary` 必填，写跳过原因。
- `status="no_op"`：handler 无可做工作（如 `daily_review` 当日 0 trade）；`summary` 可空；不计 error。
- `status="pending_skip"`：仅 `PendingHandler` 用；handler 实际抛 `JobNotReadyError`，listener 把它转成 `pending_skip`；handler 不直接构造该 status。

### 3.4 Bar-Close Trigger（**不在 scheduler scope**）

bar-close 不是 cron job，不进 APScheduler。原因：

- 真实 vendor closed bar 推送时刻 ≠ 标准 cron 时刻（vendor 通常在每分钟 +0~5s 推 1m bar，且交易所 holiday / halts / low-volume bar 会跳过）。
- cron `* * * * *` 只能 fire 时间点，不能 fire 数据事件；用 cron 模拟 bar-close 会出现"调度时刻没数据 / 数据到了没调度"的双向漂移。
- 业务下游（detector / setup_engine / trade flow）真正等的是"closed Candle 到了"，不是"分钟换页"。

**正确路径**（spec 锁定，实施在 INN-Recorded-Live RL3 + 未来 INN-Live spec）：

```
recorded-live import → market_data_candles (PG)
                              ↓
RecordedLiveCandleSource async iterator (replay adapter, per RL contract §3)
                              ↓ yields ClosedBarSourceStep
async_m1_closed_bar_inputs_from_source_steps  (existing, 不动)
                              ↓
M1BarDrivenRunner.run_pseudo_live_async  (existing, 不动)
                              ↓
(optional) emit Redis pubsub events:market_data:bar_closed for cross-process subscriber
```

或 future live broker WS direct path：

```
LiveCandleSource (future)  → 同 ClosedBarSourceStep envelope → 同 runner
                          → publish events:market_data:bar_closed
```

scheduler 与 bar-close 路径**唯一**的接触点：

- `health_check` job（cron `* * * * *`）每分钟 ping bar pipeline 的最新 watermark（从 Redis key `cache:other:bar_pipeline:last_watermark` 或 `audit_log` 读），若超过 `system.yaml bar_freshness_threshold_seconds`（默认 180s）→ emit `events:engine:health` warning + `queue:notif` alert（spec §7）。这是 scheduler 监控 bar pipeline，不是 scheduler 触发 bar-close。

`events:market_data:bar_closed` channel 命名锁定（写入 `redis_layer_contract.md` §5.2 的 channel 表 by RL3 / 未来 live spec）；本 spec 仅声明边界，不创建 channel。

### 3.5 v0 ready handler 业务形态

#### 3.5.1 `daily_bias` (cron `0 0 * * *` ET)

- 调用：`deps.llm_client.complete(model_tier="daily_bias", prompt=...)` → 写 `bias:nq:<YYYY-MM-DD>` Redis key (`cache:other:bias:nq:<date>`，TTL 26h) + 写 `audit_log` JSONB context（含 LLM provider / model / cost / cache_hit）。
- 幂等性：handler 启动前 `RedisCache.get(cache:other:bias:nq:<date>)`；命中且 `force_rerun=False` → `status="skipped"` summary `"bias already computed today"`。
- 失败：LLM client 自带 retry / fallback chain（per llm_provider_contract）；handler 仅传播异常，listener 走 §7。
- 注意：spec 不锁 LLM prompt 内容（在 `bias_engine/prompts/daily_bias_v0.md`）；handler 只是 wiring。

#### 3.5.2 `health_check` (cron `* * * * *`)

- 检查项（每项 timeout 1s，串行）：
  1. PG `SELECT 1`（via `deps.storage.healthcheck()`）→ bool。
  2. Redis `PING`（via `deps.redis_client.healthcheck()`）→ bool。
  3. Bar pipeline freshness：读 `cache:other:bar_pipeline:last_watermark`（由 bar pipeline 每 closed bar 写入）；若 `now - watermark > system.yaml bar_freshness_threshold_seconds`（默认 180s）→ degrade。
  4. APScheduler 自身状态：`AsyncIOSchedulerService.list_jobs()` 数量 == `len(schedule_config.jobs)`。
- 输出：`status="ok"` 全绿；`status="skipped"` 任一 degrade（不抛异常防 listener 把例行 degrade 当 fatal）；并 `redis_pubsub.publish("events:engine:health", {...})` + `metrics={"pg_ok": 1, "redis_ok": 1, "bar_fresh": 0, ...}`。
- 幂等性：天然幂等（read-only 探测 + emit）；coalesce=False 让每分钟独立执行，符合监控语义。
- 失败：health_check 内部捕获子项异常并降级为 `skipped`，**不抛**到 listener（防止 monitoring job 自身拉响 alert noise）。

#### 3.5.3 `ny_flatten` (cron `55 15 * * 1-5`)

- 行为：US Eastern 周一至周五 15:55，调用 `deps.position_manager.flatten_all_open_positions(reason="ny_eod_flatten")`（属 trade_manager scope，本 spec 引用其 stable interface；未 ready 时 v0 handler fallback 调 `deps.redis_pubsub.publish("events:position:flatten_request", {...})` + audit log + `status="ok"` summary `"emitted flatten request; awaiting trade_manager handler"`）。
- 幂等性：handler 检查"今日是否已 flatten"（读 `cache:other:ny_flatten:<YYYY-MM-DD>`，TTL 12h）→ 命中 `status="skipped"` summary `"already flattened today"`；未命中执行后写入 cache key。
- 失败：handler 失败必须立即触发 `queue:notif` critical alert（spec §7）—— 未平仓 EOD 是 critical 风险事件，不能等连续失败计数。
- 注意：`coalesce=False` 是为了 misfire recovery 时仍尝试一次；`misfire_grace_time=60`（短）防止 scheduler 启动晚于 16:00 后误补跑。

---

## 4. Jobstore（PostgreSQL via `SQLAlchemyJobStore`）

### 4.1 选型与 driver

`apscheduler.jobstores.sqlalchemy.SQLAlchemyJobStore`，URL `postgresql+psycopg2://...`（**sync** driver）。

为什么不用 asyncpg / SQLAlchemy 2 async：

- APScheduler 3.x 的 `SQLAlchemyJobStore` 内部用 sync engine（`engine.connect()` + `metadata.create_all()`），不支持 `AsyncEngine`。
- 强行包 sync-in-async 是 anti-pattern（会 block event loop）；APScheduler 在 `AsyncIOScheduler` 下把 jobstore IO 放 `run_in_executor` 走 thread pool，性能 OK。
- 等 APScheduler 4 GA 再切原生 async（spec §1.2.2 deferred）。

### 4.2 与 storage spec async pool 显式分离

| 维度 | App async path（per `storage_layer_contract.md`） | Scheduler jobstore path（本 spec） |
| --- | --- | --- |
| Engine | `sqlalchemy.ext.asyncio.create_async_engine` | `sqlalchemy.create_engine` (sync) |
| Driver | `asyncpg` | `psycopg2-binary` |
| URL env var | `DATABASE_URL` | `JOBSTORE_DATABASE_URL` |
| URL example | `postgresql+asyncpg://ict_trader:***@localhost:5432/ict_trader` | `postgresql+psycopg2://ict_trader:***@localhost:5432/ict_trader` |
| Pool size | `10`（per storage spec） | `5`（jobstore IO 量很小） |

两 URL 默认指向同一 PG instance / database / user，但 connection pool 独立。如果未来部署需要 jobstore 单独 schema / database，调 `JOBSTORE_DATABASE_URL` 即可。

### 4.3 表结构

`apscheduler_jobs` 表由 APScheduler 启动时 `SQLAlchemyJobStore.start()` 自动创建（per `storage_layer_contract.md` §2.2 显式说明 "Alembic 不显式管理"）。

字段（APScheduler 3 内部）：

- `id`：VARCHAR PK，对应 `Job.id`（== `job_name` in v0）。
- `next_run_time`：DOUBLE（unix timestamp）。
- `job_state`：BLOB（pickle / dill 序列化的 Job 对象，含 trigger / executor / handler reference 等）。

约束：

- handler reference 序列化用 APScheduler 默认 `pickle`；spec **不允许** lambda / closure 注册（pickle fail）；所有 handler 必须是 module-level Class instance，且 `JobRegistry` 在进程启动时重建（Job 反序列化时通过 `lookup` 走 registry，不存 handler instance）。这一点要求 `add_job` 时用字符串 reference `"ict_trader.scheduler.runner:run_job_by_name"` + `args=[job_name]`，handler 派发由 `run_job_by_name(job_name)` 在 `AsyncIOScheduler` 内部调用 `JobRegistry.get(job_name).run(context)`。
- 这样 jobstore 中只持久化 `job_name`（字符串），不存 Class reference；进程升级 / 重启 / pickle 兼容性都不崩。

### 4.4 Restart recovery

systemd 重启 scheduler 进程时：

1. `AsyncIOSchedulerService.start()` → APScheduler 调用 `SQLAlchemyJobStore.get_due_jobs(now)` 拉所有 `next_run_time < now` 的 job。
2. 按 `coalesce` / `misfire_grace_time` 决定是否补跑（per §5）。
3. `run_job_by_name(job_name)` 通过 registry 拿当前 process 的 handler，执行。

acceptance：integration test §6.2 验证"启动 scheduler → wait n 秒 → 强行 stop → 重启 → 之前应触发的 job 被 coalesce 后正确执行一次"。

### 4.5 Schema lifecycle

- 不进 Alembic migration（per `storage_layer_contract.md` §2.2 / §4.5）。
- INN-EXEC-S2 在第一次 `AsyncIOSchedulerService.start()` 时创建表；本地 dev `scripts/setup_local_pg.sh` 跑完后第一次启动 scheduler 即建表。
- 升级 APScheduler 3.x 内部小版本（pickle 兼容范围内）不需要数据迁移；跨大版本升级（如未来 4.x）需要单独 issue + downtime + 数据迁移脚本。

---

## 5. Misfire / Coalesce / Triggers

### 5.1 Trigger 类型

- **Cron trigger**：`apscheduler.triggers.cron.CronTrigger.from_crontab(expr, timezone=...)`。timezone 来自 `system.yaml.timezone`（默认 `America/New_York`）。
- **Interval trigger**（v0 不用，留作后续 caller 选项）：`apscheduler.triggers.interval.IntervalTrigger(seconds=...)`。
- **OneOff / DateTrigger**（v0 不用）：`apscheduler.triggers.date.DateTrigger`。

`schedule.yaml` 中 cron 表达式可以是单字符串或字符串列表（list-of-cron），后者走 `OrTrigger`（`apscheduler.triggers.combining.OrTrigger`）合并多个 CronTrigger。例如 `session_bias` 三个时刻：

```yaml
session_bias:
  - "0 2 * * *"
  - "0 7 * * *"
  - "0 13 * * *"
```

→ `OrTrigger([CronTrigger.from_crontab("0 2 * * *", tz=ET), CronTrigger.from_crontab("0 7 * * *", tz=ET), CronTrigger.from_crontab("0 13 * * *", tz=ET)])`，单 job id `session_bias`。

### 5.2 Misfire 默认表

| job_name | misfire_grace_time (s) | coalesce | 设计意图 |
| --- | --- | --- | --- |
| `daily_bias` | 1800 (30 min) | True | 启动晚一会儿仍想要今天的 bias；多次 missed 只跑一次 |
| `session_bias` | 600 (10 min) | True | session 前 grace 大，但只补跑一次（同 session 多次跑无意义） |
| `orderflow` | 120 | True | 15min 周期 grace 短；多次 missed 只跑一次 |
| `ny_flatten` | 60 | False | EOD critical：grace 严格 60s，必跑（即便 missed 也补一次） |
| `daily_review` | 1800 | True | 收盘后跑，grace 宽容；多次 missed coalesce |
| `weekly_review` | 3600 | True | 周报 grace 1h；coalesce |
| `health_check` | 30 | False | 每分钟独立监控信号 |
| `cost_report` | 7200 | True | 月报 grace 2h；coalesce |

修改默认表只需 PR 更新 `config/schedule.yaml` 增字段（如 `misfire_grace_time:`）+ 本 spec 表，**不需 CCR**。

### 5.3 `max_instances`

所有 v0 job 锁 `max_instances=1`：

- handler 不一定可重入（如 `daily_bias` 写同一 cache key、`ny_flatten` 操作同一 position）。
- APScheduler 默认 `max_instances=1`；spec 显式声明防误调。
- 未来若 caller 真有需要并发执行（如 `orderflow` 多 symbol）→ handler 内部用 `asyncio.gather` 并发，**不**通过 `max_instances` 提升 scheduler 层并发。

---

## 6. Test 策略

### 6.1 Unit test：`MemoryJobStore` + `freezegun` + `AsyncIOScheduler` 真实 instance

适用范围：

- `JobRegistry.register` / `get` / 校验路径。
- `ScheduleConfig` Pydantic load / 验证（缺字段 / 非法 cron / 非法 timezone）。
- `JobContext` / `JobResult` Pydantic 边界（extra forbid / frozen / UTC-aware）。
- `PendingHandler` 抛 `JobNotReadyError` + listener 转 `pending_skip` 路径。
- 每个 v0 handler（`daily_bias` / `health_check` / `ny_flatten`）的纯逻辑：
  - mock `deps.llm_client` / `deps.redis_client` / `deps.storage` / `deps.position_manager`；
  - 验证 cache hit / miss 分支 / idempotent skip；
  - 验证 `JobResult.status` 在各分支正确。
- Misfire / coalesce listener 行为：用 `freezegun` 把时间往前跳过 misfire window，断言 listener 触发 `EVENT_JOB_MISSED` + metric 走 `status="missed"`。

测试文件：

- `tests/unit/scheduler/test_registry.py`
- `tests/unit/scheduler/test_config.py`
- `tests/unit/scheduler/test_types.py`（`JobContext` / `JobResult`）
- `tests/unit/scheduler/test_listeners.py`（error / missed / executed listener 矩阵）
- `tests/unit/scheduler/jobs/test_daily_bias.py`
- `tests/unit/scheduler/jobs/test_health_check.py`
- `tests/unit/scheduler/jobs/test_ny_flatten.py`
- `tests/unit/scheduler/jobs/test_pending.py`

`MemoryJobStore` fixture：

```python
@pytest.fixture
async def in_memory_scheduler(deps):
    from apscheduler.schedulers.asyncio import AsyncIOScheduler
    from apscheduler.jobstores.memory import MemoryJobStore
    from apscheduler.executors.asyncio import AsyncIOExecutor

    scheduler = AsyncIOScheduler(
        jobstores={"default": MemoryJobStore()},
        executors={"default": AsyncIOExecutor()},
        timezone="America/New_York",
    )
    service = AsyncIOSchedulerService.__new__(AsyncIOSchedulerService)
    service._scheduler = scheduler
    service._registry = build_registry(deps)
    yield service
    if scheduler.running:
        scheduler.shutdown(wait=False)
    AsyncIOSchedulerService._reset_for_test()
```

### 6.2 Integration test：docker `timescale/timescaledb-ha:pg16` + 真 `SQLAlchemyJobStore`

适用范围（`MemoryJobStore` 不能覆盖的真行为）：

- `SQLAlchemyJobStore` 启动建表 + 重连 / connection drop 行为。
- Restart recovery：start scheduler → schedule cron 1 min later → stop after 30s → restart 5s 后 → 验证补跑（coalesce）。
- 多 process 场景下 jobstore 行为（v0 spec 锁单 instance，但 integration test 验证 "若误起两 process，APScheduler `BaseScheduler._lookup_executor` + jobstore lock 会出现 race"，并以此 acceptance 拒绝双 process 部署 → 写入 runbook §10）。
- `psycopg2` driver 真实 sync engine + `AsyncIOExecutor` thread pool 路径无 deadlock。

测试文件：`tests/integration/scheduler/test_pg_jobstore.py`，`@pytest.mark.requires_postgres`，按 env var `POSTGRES_AVAILABLE=1` 启用。

### 6.3 Acceptance test

`tests/acceptance/test_scheduler_smoke.py`：

- 起 docker PG → `AsyncIOSchedulerService.from_config(...).start()` → 注册 8 job → `list_jobs()` 验证全部就绪 → `get_next_run_time(...)` 与 yaml cron 解析一致 → `service.shutdown()` 干净退出，无 dangling thread。
- 触发 `health_check` 一次（手动 `add_job(... trigger=DateTrigger(now+2s))`）→ 验证 `JobResult.status == "ok"` + Prometheus counter `scheduler_jobs_total{name="health_check", status="ok"} == 1`。

### 6.4 Test 依赖

`pyproject.toml`：

- 已有 `apscheduler>=3.10` 保留。
- `dev` extra 加：`psycopg2-binary>=2.9`（jobstore sync driver）、`freezegun>=1.4`（已可能存在，PR 内确认）、`pytest-postgresql>=6.0`（与 storage spec 一致，复用）。

---

## 7. Failure Handling

### 7.1 Listener 矩阵

`AsyncIOSchedulerService.start()` 内 `add_listener`：

| Event | listener 行为 |
| --- | --- |
| `EVENT_JOB_EXECUTED` | metric `scheduler_jobs_total{name, status="ok"|"skipped"|"no_op"|"pending_skip"}` Counter +1；`scheduler_job_duration_seconds{name}` Histogram observe；audit_log JSONB context 写 (`event_kind="scheduler_job_executed"`) |
| `EVENT_JOB_ERROR` | metric `scheduler_jobs_total{name, status="error"}` +1；audit_log 写 (`event_kind="scheduler_job_error"`, `error_class`, `error_message`) **不含 stack 全文**（防泄漏）；连续失败计数 +1，达 `consecutive_fail_alert_threshold`（默认 3）→ 走 §7.2 alert |
| `EVENT_JOB_MISSED` | metric `scheduler_jobs_total{name, status="missed"}` +1；audit_log 写 (`event_kind="scheduler_job_missed"`)；不告警（misfire 是已知 grace 行为） |
| `EVENT_JOB_MAX_INSTANCES` | metric `scheduler_jobs_total{name, status="max_instances_reached"}` +1；audit_log warn；这是 spec violation 信号，立即走 §7.2 alert |
| `EVENT_SCHEDULER_STARTED` / `EVENT_SCHEDULER_SHUTDOWN` | metric `scheduler_state` Gauge 切 `1` / `0`；audit_log info |

### 7.2 Alert 路径

- transport：`deps.redis_queue.push("queue:notif", QueueMessage(...))`，由 `notification.worker.FeishuRetryWorker`（per `notification` 模块 spec scope）消费 → Feishu webhook。
- payload：`event_kind="scheduler_alert"`, `urgency` 见下表，`payload={"job_name": ..., "consecutive_failures": ..., "last_error_class": ..., "last_error_summary": ...}`。
- urgency 表：

| 触发条件 | urgency |
| --- | --- |
| `ny_flatten` 单次失败 | `critical` |
| `health_check` PG / Redis 不通连续 3min | `critical` |
| 任一 job 连续失败 ≥ `consecutive_fail_alert_threshold`（默认 3） | `high` |
| `EVENT_JOB_MAX_INSTANCES` | `high` |
| `bar_pipeline` watermark stale > `bar_freshness_threshold_seconds` | `high` |
| 其他 misfire / pending_skip | 不告警 |

### 7.3 失败计数

- 计数粒度 = 每 job 独立 counter；存 `cache:other:scheduler:fail_count:<job_name>` Redis key（TTL 24h）。
- handler 成功（`status in {"ok","skipped","no_op"}`）→ counter reset 为 0。
- counter 持久化在 Redis 而不是 jobstore 里（避免每次失败都触发 jobstore write IO）；Redis down 时 fail-open（不计数也不告警，consistent with redis_layer §6）。

### 7.4 No retry inside scheduler

handler 失败 scheduler **不自动 retry**；理由：

- 已有 cron 周期：下次 trigger 自然重试。
- 自动 retry 容易让 `daily_bias` / `ny_flatten` 这类有副作用的 job 重复执行（订单 / cache 写）。
- 真需要"立即 retry"的语义（如 LLM transient error）由 handler 内部 `tenacity` 控制（per `llm_provider_contract.md` §3.4）。

---

## 8. Observability

### 8.1 Prometheus metrics

`src/ict_trader/scheduler/metrics.py`（INN-EXEC-S2 落地）：

| metric | type | labels | 说明 |
| --- | --- | --- | --- |
| `scheduler_jobs_total` | Counter | `name`, `status` (`ok`/`skipped`/`no_op`/`pending_skip`/`error`/`missed`/`max_instances_reached`) | 每次 listener fire +1 |
| `scheduler_job_duration_seconds` | Histogram | `name` | handler `started_at` → `finished_at`；buckets `[0.05, 0.1, 0.5, 1, 2, 5, 10, 30, 60, 300, 1800]` |
| `scheduler_next_run_timestamp` | Gauge | `name` | unix timestamp of next scheduled run；by `JobRegistry` walk 每分钟刷新（`health_check` job 内 wired） |
| `scheduler_state` | Gauge | — | `1`=running, `0`=stopped |
| `scheduler_consecutive_failures` | Gauge | `name` | mirror Redis `cache:other:scheduler:fail_count:*` |

label 命名严格 lowercase + underscore；`name` 必须 match `JobRegistry` 注册名（防 typo）。

### 8.2 Audit log

每次 listener fire 写 `audit_log` 表（per `storage_layer_contract.md` §2.2 audit_log 表）：

```jsonc
{
  "event_kind": "scheduler_job_executed" | "scheduler_job_error" | "scheduler_job_missed" | ...,
  "stage": "scheduler",
  "context": {
    "job_name": "daily_bias",
    "correlation_id": "uuid...",
    "scheduled_run_time": "2026-05-06T04:00:00+00:00",
    "invoked_at": "2026-05-06T04:00:01.234+00:00",
    "duration_seconds": 1.23,
    "status": "ok",
    "summary": "...",
    "error_class": null,
    "error_message": null
  }
}
```

`error_message` 写 `repr(exception)[:512]`，不含 stack 全文（防泄漏 secret / PII）；完整 stack 写 structured log 由 logger 拦截。

### 8.3 Structured log

structlog contextvars 在 listener 内 bind：

- `category="scheduler"`
- `job_name=<name>`
- `correlation_id=<uuid>`

handler 内部 `structlog.get_logger().info(...)` 自动带这些 contextvars。

---

## 9. Lifecycle & CLI 集成

### 9.1 `AsyncIOSchedulerService` lifecycle 接口

`src/ict_trader/scheduler/service.py`：

```python
class AsyncIOSchedulerService:
    @classmethod
    def from_config(
        cls,
        *,
        schedule_config: ScheduleConfig,
        system_config: SystemConfig,
        deps: SchedulerDeps,
        jobstore_url: str,                    # JOBSTORE_DATABASE_URL
    ) -> AsyncIOSchedulerService: ...

    async def start(self) -> None:
        """Build scheduler, register listeners, wire jobs from yaml + registry, scheduler.start()."""

    async def shutdown(self, *, wait: bool = True) -> None: ...

    async def pause(self) -> None: ...
    async def resume(self) -> None: ...

    async def pause_job(self, job_id: str) -> None: ...
    async def resume_job(self, job_id: str) -> None: ...
    async def reschedule_job(self, job_id: str, *, trigger_spec: dict[str, Any]) -> None: ...

    def list_jobs(self) -> list[JobInfo]: ...
    def get_next_run_time(self, job_id: str) -> datetime | None: ...

    @classmethod
    def _reset_for_test(cls) -> None: ...
```

`JobInfo`：

```python
class JobInfo(BaseModel):
    model_config = ConfigDict(frozen=True)
    job_id: str
    job_name: str
    handler_class: str
    next_run_time: datetime | None         # UTC-aware
    is_pending_handler: bool
```

### 9.2 CLI 集成 hook（INN-cli-api scope，本 spec 仅锁接口）

`ict-trader run` 主进程启动：

1. `deps = build_deps_from_config(...)`（INN-cli-api 实现）。
2. `service = AsyncIOSchedulerService.from_config(...)` 。
3. `await service.start()`。
4. asyncio main loop hold（CLI 主线程 await 一个 long-lived event）。
5. `SIGTERM` / `SIGINT` handler → `await service.shutdown(wait=True)` → cleanup deps（`await deps.redis_client.aclose()` / `await deps.storage.aclose()`）→ exit。

`ict-trader scheduler list-jobs` / `ict-trader scheduler pause-job <id>` 等 CLI subcommand 由 INN-cli-api spec 落地；本 spec 仅锁 `AsyncIOSchedulerService` public method 形态，subcommand UX 不属本 spec。

### 9.3 systemd unit 集成（INN-systemd scope）

`production_tech_stack.md` §2.7 已锁：

```
ict-trader-scheduler.service  # main scheduler + engine consumers
```

unit file 的 `ExecStart=ict-trader run --component scheduler` 之类形态由 INN-systemd / INN-cli-api spec 决定；本 spec 仅声明 service 是 long-lived foreground process，`SIGTERM` 必须能优雅 shutdown。

---

## 10. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 3 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 10.1 INN-EXEC-S1 [FLOW] AsyncIOScheduler bootstrap + JobRegistry + 3 v0 job (daily_bias / health_check / ny_flatten)

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/scheduler/__init__.py`（exports）
- `src/ict_trader/scheduler/types.py`（`JobHandler` Protocol / `JobContext` / `JobResult` / `JobInfo` / `JobNotReadyError`）
- `src/ict_trader/scheduler/registry.py`（`JobRegistry`）
- `src/ict_trader/scheduler/config.py`（`ScheduleConfig` Pydantic v2 + yaml loader + cron 验证）
- `src/ict_trader/scheduler/deps.py`（`SchedulerDeps` envelope）
- `src/ict_trader/scheduler/handlers/_pending.py`（`PendingHandler`）
- `src/ict_trader/scheduler/jobs/__init__.py`（`build_registry(deps)` 拼装）
- `src/ict_trader/scheduler/jobs/daily_bias.py`（handler 业务形态 per §3.5.1）
- `src/ict_trader/scheduler/jobs/health_check.py`（handler 业务形态 per §3.5.2）
- `src/ict_trader/scheduler/jobs/ny_flatten.py`（handler 业务形态 per §3.5.3；`flatten_all_open_positions` 接口缺时走 fallback emit pubsub event）
- `tests/unit/scheduler/__init__.py` / `tests/unit/scheduler/jobs/__init__.py`（新建）
- `tests/unit/scheduler/test_registry.py` / `test_config.py` / `test_types.py`
- `tests/unit/scheduler/jobs/test_daily_bias.py` / `test_health_check.py` / `test_ny_flatten.py` / `test_pending.py`
- `pyproject.toml`：dev extra 加 `psycopg2-binary>=2.9` / `freezegun>=1.4`（如未在）

不动：

- `src/ict_trader/scheduler/service.py`（S2 写）；`src/ict_trader/scheduler/listeners.py`（S2 写）；`src/ict_trader/scheduler/metrics.py`（S2 写）
- `config/schedule.yaml`（除非加新字段如 `misfire_grace_time`，PR 内更新本 spec §2.2 表）
- 任何业务 engine 模块（`bias_engine` / `trade_manager` / `notification` 实施）
- `docs/m1/contracts.md`

依赖：本 spec PR merge 后启动；可与 INN-127 INN-EXEC-A1（PG schema）独立。

验收：

- `pytest tests/unit/scheduler/` 全 pass，含 `freezegun` 矩阵。
- `JobRegistry.register("daily_bias", ...)` 重复 → `ValueError`；name 不 match regex → `ValueError`。
- `ScheduleConfig.from_yaml(Path("config/schedule.yaml"))` 加载 8 个 job，每个 job trigger 类型正确（list-of-cron → `OrTrigger` 元数据）。
- `PendingHandler.run(...)` 抛 `JobNotReadyError`。
- `daily_bias.Handler.run(...)` mock LLM client + Redis cache，验证 cache hit / miss 分支 + idempotent skip。
- `health_check.Handler.run(...)` 全绿 / 任一 degrade 分支 + `JobResult.metrics` 字段正确。
- `ny_flatten.Handler.run(...)` mock position_manager 接口（缺失时走 fallback pubsub publish）+ idempotent skip cache key。
- 无 src 业务 engine 改动（dispatcher / worker / position_manager 不动）。

### 10.2 INN-EXEC-S2 [FLOW] PostgreSQLJobStore + lifecycle hooks + Prometheus

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/scheduler/service.py`（`AsyncIOSchedulerService` lifecycle / `start` / `shutdown` / `pause` / `resume` / `pause_job` / `resume_job` / `reschedule_job` / `list_jobs` / `get_next_run_time`）
- `src/ict_trader/scheduler/listeners.py`（`EVENT_JOB_EXECUTED` / `EVENT_JOB_ERROR` / `EVENT_JOB_MISSED` / `EVENT_JOB_MAX_INSTANCES` / `EVENT_SCHEDULER_STARTED` / `EVENT_SCHEDULER_SHUTDOWN` listener 实施 + alert 触发 wire to `RedisQueue`）
- `src/ict_trader/scheduler/metrics.py`（per §8.1 metrics 定义 + 注册到 prometheus_client global registry）
- `src/ict_trader/scheduler/audit.py`（audit_log 写入 helper，复用 `storage` `AuditRepo`）
- `src/ict_trader/scheduler/runner.py`（`run_job_by_name(job_name)` module-level callable，jobstore reference target）
- `tests/unit/scheduler/test_service.py`（lifecycle / pause / resume / reschedule / list_jobs / `_reset_for_test`，用 `MemoryJobStore`）
- `tests/unit/scheduler/test_listeners.py`（listener 矩阵 + alert push to mocked RedisQueue + audit write to mocked AuditRepo）
- `tests/unit/scheduler/test_metrics.py`（Counter / Histogram / Gauge label 正确）
- `tests/integration/scheduler/__init__.py`（新建）
- `tests/integration/scheduler/test_pg_jobstore.py`（真 PG `SQLAlchemyJobStore` start / build table / restart recovery；`@pytest.mark.requires_postgres`）

不动：

- S1 写域以外的 jobs / handlers（S1 / S3 写域）
- 业务 engine 模块
- `config/schedule.yaml`
- `docs/m1/contracts.md`

依赖：S1 review/merge 后启动。

验收：

- `pytest tests/unit/scheduler/` 全 pass，含 listener / metrics / lifecycle 路径。
- `pytest tests/integration/scheduler/test_pg_jobstore.py` 在本地 docker PG 上 pass：start → schedule cron 1min later → stop after 30s → restart 5s 后 → coalesce 后正确补跑一次。
- `AsyncIOSchedulerService.list_jobs()` 在启动后返回 8 个 `JobInfo`（含 `is_pending_handler` 标记 5 个为 True）。
- `EVENT_JOB_ERROR` listener 在 mocked handler 抛 `RuntimeError("boom")` 时：metric `scheduler_jobs_total{name="x", status="error"} == 1`，audit_log 写 1 行（`event_kind="scheduler_job_error"`），Redis fail counter +1（mock）。
- 连续 3 失败 → `RedisQueue.push("queue:notif", ...)` 被调用 1 次，payload `event_kind="scheduler_alert"`, `urgency="high"`。
- `EVENT_JOB_MAX_INSTANCES` 单次发生 → `urgency="high"` alert 立即触发。
- shutdown 优雅清理：`scheduler_state` Gauge 切 0，无 dangling thread。

### 10.3 INN-EXEC-S3 [QA] integration acceptance + cron timing + restart recovery

Owner: `ict-qa-replay`

写域：

- `tests/acceptance/test_scheduler_smoke.py`（端到端：起 docker PG → `AsyncIOSchedulerService.from_config(...).start()` → 注册 8 job → `list_jobs` 验证 8 个 `JobInfo` + 5 pending → `get_next_run_time(...)` 与 yaml cron 解析一致 → 触发 `health_check` 一次 → `JobResult.status=="ok"` + Prometheus counter 正确 → `service.shutdown()` 干净退出）
- `tests/acceptance/test_scheduler_restart_recovery.py`（启动 → schedule date trigger 30s 后 → kill scheduler process @ +10s → restart @ +25s → 验证 coalesce 补跑一次）
- `tests/acceptance/test_scheduler_cron_timing.py`（`freezegun` + 真 PG jobstore：把时间往前跳到 cron 触发点 +/- grace window，断言每 job 的触发 / missed / coalesce 行为符合 §5.2 表）
- `docs/m2/runbook_scheduler.md`（本地起 scheduler 步骤 / 8 job 表 / pause-resume / reschedule SOP / 故障排查 / restart recovery 行为说明）
- 不动 src 代码（read-only QA）

不动：

- S1 / S2 写域
- 业务模块
- contract 文档

依赖：S1 + S2 review/merge 后启动。

验收：

- `pytest tests/acceptance/test_scheduler_smoke.py` 在 docker PG 上 pass。
- `pytest tests/acceptance/test_scheduler_restart_recovery.py` 在 docker PG 上 pass，含 process kill / restart cycle。
- `pytest tests/acceptance/test_scheduler_cron_timing.py` 全矩阵 pass。
- runbook 包含：
  - 干净机起 scheduler 的 step-by-step（含 PG / Redis 前置）。
  - 8 job 表（与 spec §2.2 同步）+ misfire / coalesce 表（与 §5.2 同步）。
  - pause / resume / reschedule SOP。
  - 故障排查（job 不触发 / handler 抛错 / restart 后 missed job 行为 / Redis down 时 alert 路径）。
- 不引入新 contract / 不改业务语义。

### 10.4 依赖偏序总览

```
INN-EXEC-S1 (bootstrap + JobRegistry + 3 v0 job)
      ↓
INN-EXEC-S2 (PostgreSQLJobStore + lifecycle + Prometheus + audit + listener)
      ↓
INN-EXEC-S3 (QA acceptance + cron timing + restart recovery + runbook)
```

S1 单独串行；S2 必须先于 S3（QA 需要 lifecycle service 真实可用）。

---

## 11. 已知未决项（out-of-scope, defer to future issue / CCR）

1. **APScheduler 4.x async-native data store**：4.x GA 后单 issue 评估迁移成本；CCR 触发条件之一。
2. **Distributed scheduler / multi-node**：cloud / production hardening single issue。
3. **Job priority queues / DAG**：APScheduler 不原生支持；如需要单独 issue 引入或换 Celery / Temporal。
4. **Hot reload of `schedule.yaml` via file watcher**：v0 锁显式 `reschedule_job` API；future watch + apply 自动化单独 issue。
5. **Job timeout wrapper**：v0 由 caller handler 自带 timeout；如出现普遍超时治理需求，单独 issue 引入 `asyncio.wait_for` 包裹。
6. **`session_bias` / `orderflow` / `daily_review` / `weekly_review` / `cost_report` 真实 handler 业务实现**：等下游 engine ready 后单独 INN-EXEC issue（参考 S1 模式：写 `jobs/<name>.py` + 替换 `PendingHandler` wiring + 加 unit test）。
7. **Bar-close 事件总线落地**：`events:market_data:bar_closed` channel 命名锁定，但 publisher / subscriber 实施由 INN-Recorded-Live RL3 / 未来 INN-Live spec / INN-bar-pipeline-consumer spec 各自完成。
8. **Scheduler-driven Engine 启停 supervisor**：systemd 角色，per `production_tech_stack.md` §2.7；本 spec 不接管。
9. **Job replay UI / 历史可视化**：v0 audit_log JSONB 已能 SQL 查询；可视化留 future Grafana 或独立工具。
10. **Cross-process job lock**：`max_instances=1` 是 process-local；多 process 部署时 jobstore lock 依赖 PG row lock，存在 race；spec 锁定单 process 部署，多 process 走 cloud / k8s leader election 单独 issue。

---

## 12. CCR 触发条件

- 任何修改 `JobHandler` Protocol / `JobContext` / `JobResult` / `JobInfo` 接口签名 / 语义。
- 任何引入新 trigger 类型（cron / interval / one-off 之外）。
- 切换 jobstore 选型（如换 Memory / SQLite / Redis）或换 driver（asyncpg / pg8000）。
- 升级 APScheduler 跨大版本（如 3.x → 4.x）。
- 引入 retry-inside-scheduler 行为（与 §7.4 不变量冲突）。
- 引入 distributed scheduler / 多 node leader election。
- `events:market_data:bar_closed` channel publisher / subscriber 移到 scheduler scope（与 §3.4 边界冲突）。
- 修改 `schedule.yaml` 顶层结构（如把 cron 表达式改成 dict 形态）—— 与 `config/schedule.yaml` 已锁 yaml shape 不同。
