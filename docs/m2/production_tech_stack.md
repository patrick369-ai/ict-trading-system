# M2 Production-Grade Tech Stack Selection

- Activity Actor: `Main Session Claude`
- Approved By: User (instruction "我是功能集合不大，但是我要的是生产级别的技术框架选型")
- Date: 2026-05-05
- Supersedes: `docs/m2/architecture_questions_2026_05_05.md` §Q4 推荐（in-memory + jsonl）— 改为生产级 SQLite + Redis from day one
- Baseline: `51906be M2 architecture Q&A doc` (#61)

## 0. 原则

**功能集小 ≠ 技术轻量**。Unicorn + OTE 两个 setup 的 paper trading 系统必须从一开始就用生产级框架，理由：

1. 避免"prototype → production"二次重写（在金融系统里"再切一次 DB"风险高）
2. 24×7 paper 跑过程中重启 / 进程崩溃 / 数据损坏的边界都必须从 day one 处理
3. 每一层的可观察性（log / metric / trace）从 day one 接，否则上 paper 后调试几乎不可能

每一层选型遵循：**单一答案、生产级、社区成熟、async-first、Python 原生或一线包装**。

不接受："先 in-memory 再换 DB" / "先 print 再加 log" / "先无 retry 再加 retry" 这类捷径。

---

## 1. 全栈选型一览

| 层 | 选型 | 替代方案（不选） | 理由 |
|---|---|---|---|
| Language / runtime | Python 3.12+ + uvloop | Go / Rust | 已锁；ICT detector 大量 Pydantic、async 路径 |
| Async loop | asyncio + uvloop | trio | uvloop 性能 + asyncio 生态 |
| CLI | **Typer** | Click 裸 / argparse | Typer 是 Click 上层，type-hint 优先，自带 help 自动生成 |
| Config | **Pydantic Settings v2 + YAML** | TOML / hydra | 已用 yaml；Pydantic Settings 加 env-var 覆盖 |
| Storage (relational) | **SQLite via aiosqlite** | PostgreSQL / DuckDB | 单 trader 单进程；ACID；无 server 运维；async；单文件备份；当 multi-process 真出现再切 Postgres 不破坏 contract |
| Cache + pub-sub | **Redis 7+ via redis-py async** | in-memory dict / KeyDB | LLM response cache (TTL) + scheduler→engine event bus + cross-engine notification 解耦；Docker 跑本地 instance |
| Scheduler | **APScheduler 3 (AsyncIOScheduler)** | 自写 asyncio+croniter / Celery / Temporal | 生产级 cron + interval + one-off triggers；jobstore 持久化到 SQLite；lifecycle 完整；Celery / Temporal 对单 trader 过度 |
| Logging | **structlog + python-json-logger** | loguru / stdlib | structlog 已部分接入；JSON 输出 ready for 未来 ship 到 Loki / Datadog；contextvars 支持 trade_id / position_id 上下文 |
| Metrics | **prometheus_client + /metrics endpoint** | OpenTelemetry / statsd | prometheus_client 是事实标准；本地 scrape 即可；未来直接接 Grafana 不改代码 |
| Tracing | OpenTelemetry SDK (defer 到 paper 跑稳后) | Jaeger 客户端 | 不立即接，但 log 字段保留 trace_id / span_id 占位 |
| HTTP server (metrics + future status API) | **FastAPI + uvicorn** | aiohttp / Starlette 裸 | FastAPI 自带 OpenAPI / pydantic 集成 / async-first |
| LLM gateway | **现有 client.py 升级 + tenacity retry + circuitbreaker + cost tracking** | langchain | langchain 太重；tenacity (retry) + circuitbreaker (CB) + 自写 cost tracker 即可生产级 |
| LLM providers | **DeepSeek primary (v4-pro) + Anthropic + Gemini fallback** | 单 provider | 已在 INN-123 spec drafting；OpenAI-compatible endpoint for DeepSeek |
| Notification | **Feishu webhook + Redis-backed retry queue + DLQ** | Slack / Telegram / 邮件 | Patrick 已用飞书；Redis queue 做 retry / DLQ |
| Process supervision | **systemd user service** | supervisord / docker-compose / nohup | Linux native；自动重启；journalctl 集成；user-level 不需要 root |
| Containerization | Docker (deferred Phase 12) | k8s / podman | 不立即；本地 systemd 起步，云上再容器 |
| Secrets management | **`.env` via python-dotenv (dev)** + future Vault | AWS Secrets / 1Password | 单 trader 本地起 .env 够；多机 / 云端再升 Vault |
| Broker adapter | **Tradovate REST/WebSocket via official SDK or httpx + websockets** | IB / Alpaca | Tradovate 已选；adapter Protocol 让 paper-sim ↔ broker 同 contract |
| Data feed | **Tradovate Market Data (含在 paper account)** primary; future Databento | TradingView / IB DTC | 一个 vendor 双用（broker + data）；recorded-live capture 来自此 |
| Type checking | **mypy --strict** | pyright | 已用；strict mode |
| Lint / format | **ruff + ruff-format** | black + flake8 + isort | 已用；ruff 一站式 |
| Pre-commit | pre-commit ✅ | husky | 已配 |
| Testing | **pytest + pytest-asyncio + pytest-mock** | unittest | 已用 |
| DB testing | **pytest-asyncio + aiosqlite in-memory db fixture** | testcontainers | 单 trader 用 in-memory SQLite 即可；不引 docker fixture |
| Redis testing | **fakeredis (async)** | testcontainers + real redis | fakeredis 够单测 |
| HTTP recording for QA | **vcrpy** | mitmproxy | LLM call recording for offline orchestration（INN-45/50 已用） |
| Time mocking | **freezegun** + asyncio loop time fakeclock | — | scheduler / cron 测试必须 |
| 性能 profiling | **py-spy + tracemalloc** (按需) | cProfile | 生产 paper 时跑稳后再用 |

---

## 2. 每一层为什么选这个（关键决策详释）

### 2.1 Storage = SQLite + aiosqlite（不是 in-memory，也不是 Postgres）

**决策**：从 day one 上 SQLite (file-based, ACID, single-writer)。

**用途**：
- `trade_history`（每笔 entry / exit `ExecutionReport` 永久存档）
- `position_state_snapshots`（每根 bar 后的 PositionState 状态机变迁）
- `daily_pnl`（按日聚合）
- `audit_log`（每个 stage 的关键决策 trace）
- `llm_call_log`（provider / model / tokens / cost / latency / cache hit）
- `scheduler_jobstore`（APScheduler 持久化 jobs）

**为什么不 in-memory**：
- 进程重启就丢
- 24×7 paper 跑了一周，崩一次重启就没历史，无法回溯
- 不能 backtest "我上周交易表现"

**为什么不 Postgres**：
- 单 trader 单进程，concurrent writer 不需要
- 多一层 server 运维（pg_ctl / replication / backup pg_dump）
- 真到 multi-process（multi-strategy / multi-broker）再切，ORM 层（SQLAlchemy）让切换可控

**实现**：`src/ict_trader/storage/sqlite_repo.py` + Alembic migrations + 每个领域 entity 一个 repo 类（TradeHistoryRepo / PnLRepo / AuditRepo / LLMCallLogRepo）。

**风险防御**：
- WAL mode (`PRAGMA journal_mode=WAL`) 让 reader 不阻塞 writer
- 每日 file 级 backup 到 `~/InnerCircleTrader/backup/sqlite-YYYYMMDD.db`
- Schema migration via Alembic，所有 contract 字段变更走 migration

### 2.2 Cache + Pub-Sub = Redis（不是 in-memory dict）

**决策**：本地起 Redis instance（Docker 一行）；从 day one 接入。

**用途**：
- **LLM response cache**：daily_bias 一天调 1 次，TTL 24h；session_bias TTL 4h；prompt hash → response. 命中率 → 节省 cost
- **Scheduler → engine event bus**：scheduler 把 job 触发塞 Redis stream，engine consumer 读。**解耦 scheduler 和 engine 生命周期**（engine crash 时 scheduler 不阻塞）
- **Notification retry queue**：飞书 webhook 失败时 push 到 Redis list，独立 worker retry，DLQ 写 SQLite `notification_dlq`
- **Cross-engine 状态共享**：daily_bias engine 出 bias → 写 redis key `bias:nq:2026-05-06`，setup engine 读

**为什么不 in-memory dict**：
- 进程重启 cache 丢；冷启第一次 LLM call 慢
- 没有 TTL 控制
- 没法跨进程（未来加 metrics scraper / 监控 worker）

**实现**：`src/ict_trader/cache/redis_client.py` 单例 + 每个用途一个命名空间（`cache:llm:` / `events:scheduler:` / `queue:notif:`）。

### 2.3 Scheduler = APScheduler AsyncIOScheduler（不自写）

**决策**：APScheduler 3.x AsyncIOScheduler + SQLAlchemyJobStore（指向 SQLite）。

**用途**：消费 `config/schedule.yaml` 注册 8 个 cron job。

**为什么不自写**：
- APScheduler 是生产级 cron 实现：misfire policy / coalesce / lifecycle / job pause-resume / persistent jobstore
- 自写 asyncio + croniter 至少要一周才能做到等价稳定性，且每个 corner case 都自己踩

**为什么不 Celery / Temporal**：
- Celery 需要 message broker + worker 进程；过度
- Temporal 需要单独 service；过度

**实现**：`src/ict_trader/scheduler/aps_scheduler.py` + 每个 job handler 一个 module（`jobs/daily_bias.py` / `jobs/health_check.py` / `jobs/ny_flatten.py` / ...）。

### 2.4 LLM Gateway = client.py + tenacity + circuitbreaker + cost tracker

**决策**：在现有 `adapters/llm/client.py` 之上加：
- `tenacity` retry：exponential backoff，max 3 retries per provider
- `circuitbreaker`：连续 5 次失败 → open circuit 60s，避免雪崩
- Cost tracker：每次 call emit `LLMCallLog` to SQLite + Prometheus counter
- Rate limit guard：DeepSeek / Anthropic 各自 RPM / TPM 限制，本地 leaky bucket

**为什么不 langchain**：
- langchain 抽象层太厚；调试不便；非必要 dep
- Patrick 要的是 LLM 出 bias，不是 RAG / agent / chain orchestration

**Provider chain**（INN-123 spec 中具体化）：
```
DeepSeek v4-pro (primary; OpenAI-compat endpoint)
  → Anthropic Claude Sonnet 4.6 (fallback 1)
    → Anthropic backup key (fallback 2)
      → Gemini 2.5 Pro (fallback 3)
```

Caching 走 Redis（§2.2），不依赖 Anthropic 专有 `cache_control`。INN-123 spec 必须更新这个方向。

### 2.5 Logging = structlog JSON + contextvars

**决策**：
- `structlog.configure` 全局：JSON formatter + ts + level + logger name + contextvars
- contextvars: `trade_id` / `position_id` / `bar_ts` / `setup_model` / `provider` / `request_id`
- File output with rotation: `logs/ict_trader.{date}.jsonl`，daily rotate，保留 30 天
- 业务事件用 `logger.bind(category="business")`；系统事件 `category="system"`

**未来**：日志 ship 到 Loki（Grafana stack 一并部署）。

### 2.6 Metrics = prometheus_client + FastAPI /metrics

**决策**：
- `prometheus_client` 暴露 metrics
- FastAPI app `src/ict_trader/api/server.py` 提供 `/metrics` `/health` `/version` 三个 endpoint
- Counter / Histogram / Gauge 全用上：
  - `setup_decisions_total{model, status}` Counter
  - `trade_candidates_total{model, status}` Counter
  - `risk_decisions_total{status, reason}` Counter
  - `order_intents_total{status}` Counter
  - `executions_total{phase, exit_reason}` Counter
  - `position_pnl_dollars{instrument}` Histogram
  - `llm_call_latency_seconds{provider, model, tier}` Histogram
  - `llm_call_cost_dollars{provider, model}` Counter
  - `bar_processing_latency_seconds{stage}` Histogram
  - `engine_health{engine_name}` Gauge (1=healthy, 0=down)
- 本地 Prometheus + Grafana docker-compose 拉本机 9090 / 3000 端口（dev 环境，paper 跑用）

### 2.7 Process Supervision = systemd user service

**决策**：每个 long-running 进程一个 systemd unit：
- `ict-trader-scheduler.service` (main scheduler + engine consumers)
- `ict-trader-bar-pipeline.service` (1m bar processor)
- `ict-trader-notification-worker.service` (Redis queue → Feishu retry)
- `ict-trader-metrics.service` (FastAPI /metrics server)

systemd 自动 restart on crash + journalctl logging + 用户级（不需要 sudo）。

unit file 模板放 `deployment/systemd/`，install 脚本 `scripts/install_systemd_units.sh`。

### 2.8 Notification = Feishu + Redis retry + DLQ

**决策**：
- `src/ict_trader/notification/feishu.py`：飞书 webhook client
- `src/ict_trader/notification/queue.py`：push 事件到 Redis list `queue:notif`
- `src/ict_trader/notification/worker.py`：独立 systemd 服务，pop redis list，post to Feishu，失败 retry 3 次后写 DLQ (`notification_dlq` SQLite table) + alert

**事件类别**：
- `setup_armed` (high)
- `setup_filled` (high)
- `position_sl_hit` (critical)
- `position_tp_hit` (medium)
- `position_eod_force_close` (medium)
- `daily_pnl_summary` (low)
- `system_error` (critical)

每个事件按 `urgency` 路由到不同 Feishu chat（high/critical 推 open_id；low 推 daily_summary group）。

---

## 3. 已有组件 vs 待新增

| 组件 | 当前状态 | 行动 |
|---|---|---|
| Pydantic v2 / YAML config | ✅ 已用 | — |
| structlog | 🟡 import 但未 wire up | Q8 issue 落地 |
| pytest + pytest-asyncio | ✅ 已用 | — |
| ruff + mypy strict | ✅ 已用 | — |
| Anthropic SDK | ✅ 已 dep | DeepSeek 加 OpenAI SDK |
| redis-py | ✅ 已 dep 但未用 | 真接入（cache + queue） |
| SQLite | 🟡 config 提及但无代码 | 上 aiosqlite + Alembic |
| APScheduler | ❌ 未引入 | 加 dep + scheduler 落地 |
| Typer | ❌ 未引入 | 加 dep + CLI 落地 |
| FastAPI + uvicorn | ❌ 未引入 | 加 dep + /metrics /health endpoint |
| prometheus_client | ❌ 未引入 | 加 dep + metrics emission |
| tenacity | ❌ 未引入 | 加 dep + LLM retry |
| circuitbreaker | ❌ 未引入 | 加 dep + LLM circuit breaker |
| Alembic | ❌ 未引入 | 加 dep + initial migration |
| python-json-logger | ❌ 未引入 | 加 dep |
| systemd unit files | ❌ 未引入 | 写 unit 模板 + install script |
| Feishu webhook | 🟡 在 handoff scripts 里 | 移入 src + retry queue |

---

## 4. 与 architecture_questions Q1-Q8 对照

| Q | 之前文档结论 | 本文档修正 |
|---|---|---|
| Q1 LLM | DeepSeek primary, Anthropic fallback | ✅ 不变；caching 走 Redis（不再"disabled for non-Anthropic"）|
| Q2 historical | 短期 pseudo_live + slice 够 | ✅ 不变 |
| Q3 deployment | 新 session deferred | ✅ 不变；但 systemd unit 现在就写（本机部署用） |
| Q4 DB/Redis | 推荐 in-memory + jsonl | ❌ **撤销**。从 day one 上 SQLite + Redis |
| Q5 scheduler | cron-based 落地 | ✅ 选 APScheduler |
| Q6 external data QA | 接外部源前再做 | ✅ 不变；Tradovate 数据接入时一并 |
| Q7 CLI/API | CLI Typer 优先，API 后置 | 🟡 调整：CLI Typer + 同时 FastAPI /metrics（轻量）从 day one |
| Q8 logging/metrics | post P0 | 🟡 升级到 P0 — structlog + prometheus 是生产级先决条件 |

---

## 5. 转 Issue 计划（更新版）

P0 — 立即转，doc-first，每项一个 LEAD spec → FLOW impl → QA acceptance：

| # | Issue | 备注 |
|---|---|---|
| 1 | INN-123 [LEAD] DeepSeek LLM provider spec | **已 in-flight**；comment 通知 Lead 用 Redis cache（本文档 §2.2 / §2.4） |
| 2 | INN-XXX [LEAD] Storage layer spec (SQLite + aiosqlite + Alembic + repo pattern) | post INN-122 / 123 |
| 3 | INN-XXX [LEAD] Redis cache + queue + pub-sub spec | post INN-storage |
| 4 | INN-XXX [LEAD] APScheduler-based scheduler spec | post INN-storage (jobstore 依赖 SQLite) |
| 5 | INN-XXX [LEAD] Typer CLI + FastAPI /metrics spec | post INN-scheduler |
| 6 | INN-XXX [LEAD] structlog + prometheus_client observability spec | post INN-CLI |
| 7 | INN-XXX [LEAD] Feishu notification + Redis queue + DLQ spec | post INN-redis |
| 8 | INN-XXX [LEAD] systemd unit files spec (4 services) | post 全部 |

**依赖偏序**：
```
INN-123 (DeepSeek)  ──┐
                       │
INN-storage (SQLite) ──┼──> INN-scheduler ──> INN-CLI ──> INN-observability
                       │                                       │
INN-redis ─────────────┘                                       └──> INN-notification ──> INN-systemd
```

实际并行受 agent `max_concurrent_tasks=1` 限制串行执行；Main Session Claude 按依赖偏序 dispatch。

---

## 6. 不在本文档 scope（避免膨胀）

- 不 cover：业务逻辑层（Unicorn / OTE setup / Confluence / Risk Manager v1）— 那些走单独 work order
- 不 cover：detector redo（Decision #26 Pine→Python pivot 收口）— 不属于 paper trading 启动 critical path
- 不 cover：multi-symbol（CCR-0004）— 单 NQ/MNQ 启动后再考虑
- 不 cover：cloud deployment（Phase 12，新 session）

---

## 7. User 确认事项

本文档落地前请你回应（一句话即可）：

1. **SQLite + Redis from day one** 你认可吗？（替代之前 Q4 in-memory 的方向）
2. **APScheduler vs 自写**：默认 APScheduler；如果你有强烈反对（例如想自己 own 调度器），告诉我
3. **systemd vs Docker**：默认 systemd 单机起；Docker 推到 Phase 12
4. **DeepSeek provider 主推**：INN-123 spec 在跑，default 已 deepseek primary

如果你都 OK，下次回复说"按这个走"或类似的简短认可，我就按 §5 顺序 dispatch 后续 LEAD specs。
