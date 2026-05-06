# M2 Production-Grade Tech Stack Selection

- Activity Actor: `Main Session Claude`
- Approved By: User (instruction "我是功能集合不大，但是我要的是生产级别的技术框架选型")
- Date: 2026-05-05 / 2026-05-06 v2 update
- Supersedes: `docs/m2/architecture_questions_2026_05_05.md` §Q4 推荐（in-memory + jsonl）
- v2 changes (User pushback 2026-05-06):
  - Storage: **SQLite → PostgreSQL + pgvector**（SQLite 是 minimize-ops 思路，不是 production-grade；PG 才是；并为未来 RAG / 相似 trade 检索预留 pgvector）
  - Numerical processing: **新增 §2.X Vectorization** — PDA detector 现状是纯 Python loop（grep 全 src 0 numpy/pandas 依赖），backtest 性能不可接受；引入 numpy + pandas vectorized 层 + streaming/batch 双模设计
  - Backtest harness: **新增 §2.Y** 提升为 paper 启动前 gate（生产级量化系统不能没有可复现的 backtest）
- v3 changes (User pushback 2026-05-06): Storage 进一步细化
  - **PostgreSQL 16 + TimescaleDB extension + pgvector**（同一 docker image: `timescale/timescaledb-ha:pg16` 含 timescale + 配合安装 pgvector）
  - **TimescaleDB hypertable** for OHLCV / k-line / future tick data（按 `(symbol, timeframe, ts_utc)` 分区，10-100x 时序压缩，时间范围查询优化）
  - **普通 PG 表** for trade_history / position_lifecycle / pnl / audit_log / llm_call_log / scheduler_jobstore / notification_dlq（OLTP 关系数据，volume 低）
  - **pgvector 表** for future ICT 知识库 RAG / 相似 trade 检索 embeddings
  - 三类共一个 instance + 一套 SQLAlchemy 2 + 一套 Alembic，无切换成本
  - 历史回测 5 年 × 1m × 多品种 ≈ 5M+ bars，原生 PG 行扫描会卡，TimescaleDB 是 production-grade 量化系统的标准选择
- v4 changes (Main Session Claude self-correction 2026-05-06)：**Drop Redis from MVP scope**
  - User 反问 "我们 Redis 引入目的是什么" 触发我重新过 3 问 gate
  - 4 个 stated 用途真实必要性：LLM cache **0 命中率**（DailyBias 1次/天 / SessionBias 不同时段 / Orderflow snapshot 每根不同）；scheduler→engine pub-sub **只在多进程才需要**；notification queue / DLQ **PG durable queue 可替代**（`SELECT FOR UPDATE SKIP LOCKED` pattern）；cross-process state **MVP 单进程不需要**
  - 我把云端分布式 production pattern 误搬到 1 trader / 1 paper account 单实例 → 过度工程
  - **MVP 用单进程 Python asyncio app + PG (TimescaleDB) + systemd 监管 = 真 production-grade**（Discord / Sentry / GitLab 大量组件单进程跑）
  - INN-130 Redis spec 文档保留作 future reference (multi-process / HA 阶段重启)，本批 **不 dispatch INN-EXEC R1/R2/R3/R4**
  - DeepSeek v0.1 spec 中的 Redis cache wiring **defer 到多进程阶段**（cache hit 0% 反正没收益）
  - Notification spec 改用 PG durable queue
  - Scheduler spec 改用 in-process asyncio callback for scheduler→engine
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
| Storage (relational + time-series + vector) | **PostgreSQL 16 + TimescaleDB extension + pgvector via asyncpg + SQLAlchemy 2 async** | SQLite / InfluxDB / QuestDB / DuckDB / MongoDB | TimescaleDB hypertable for OHLCV/tick (10-100x 压缩 + 时间范围优化)；普通 PG 表 for OLTP（trade history / pnl / audit / dlq）；pgvector for 未来 RAG；同一 instance / SQL / Alembic / SQLAlchemy 2 |
| Numerical processing | **numpy + pandas vectorized 层** (PDA + backtest)；Polars optional | 纯 Python loop (现状) | PDA detector 纯 Python loop 在 backtest 上 10-100x 慢；引入 array vectorized layer，detector 双模（streaming live / batch backtest）共享业务逻辑 |
| Cache + pub-sub | **DROPPED from MVP** (v4 self-correction; INN-130 spec doc 保留 reference) | Redis 7+ via redis-py async | 单进程 asyncio = 不需要 pub-sub；LLM cache hit 0% = 不需要；notification queue → PG durable queue (`SELECT FOR UPDATE SKIP LOCKED`)；多进程 / HA 阶段再引 |
| Scheduler | **APScheduler 3 (AsyncIOScheduler)** | 自写 asyncio+croniter / Celery / Temporal | 生产级 cron + interval + one-off triggers；jobstore 持久化到 PostgreSQL；lifecycle 完整；Celery / Temporal 对单 trader 过度 |
| Logging | **structlog + python-json-logger** | loguru / stdlib | structlog 已部分接入；JSON 输出 ready for 未来 ship 到 Loki / Datadog；contextvars 支持 trade_id / position_id 上下文 |
| Metrics | **prometheus_client + /metrics endpoint** | OpenTelemetry / statsd | prometheus_client 是事实标准；本地 scrape 即可；未来直接接 Grafana 不改代码 |
| Tracing | OpenTelemetry SDK (defer 到 paper 跑稳后) | Jaeger 客户端 | 不立即接，但 log 字段保留 trace_id / span_id 占位 |
| HTTP server (metrics + future status API) | **FastAPI + uvicorn** | aiohttp / Starlette 裸 | FastAPI 自带 OpenAPI / pydantic 集成 / async-first |
| LLM gateway | **现有 client.py 升级 + tenacity retry + circuitbreaker + cost tracking** | langchain | langchain 太重；tenacity (retry) + circuitbreaker (CB) + 自写 cost tracker 即可生产级 |
| LLM providers | **DeepSeek primary (v4-pro) + Anthropic + Gemini fallback** | 单 provider | 已在 INN-123 spec drafting；OpenAI-compatible endpoint for DeepSeek |
| Notification | **Feishu webhook + PG durable queue + DLQ** (v4 update; was Redis) | Slack / Telegram / 邮件 | Patrick 已用飞书；PG `notification_queue` table 做 durable queue (`SELECT FOR UPDATE SKIP LOCKED` worker pattern) + `notification_dlq` for fail-N-retries |
| Process supervision | **systemd user service** | supervisord / docker-compose / nohup | Linux native；自动重启；journalctl 集成；user-level 不需要 root |
| Containerization | Docker (deferred Phase 12) | k8s / podman | 不立即；本地 systemd 起步，云上再容器 |
| Secrets management | **`.env` via python-dotenv (dev)** + future Vault | AWS Secrets / 1Password | 单 trader 本地起 .env 够；多机 / 云端再升 Vault |
| Broker adapter | **Tradovate REST/WebSocket via official SDK or httpx + websockets** | IB / Alpaca | Tradovate 已选；adapter Protocol 让 paper-sim ↔ broker 同 contract |
| Data feed | **Tradovate Market Data (含在 paper account)** primary; future Databento | TradingView / IB DTC | 一个 vendor 双用（broker + data）；recorded-live capture 来自此 |
| Type checking | **mypy --strict** | pyright | 已用；strict mode |
| Lint / format | **ruff + ruff-format** | black + flake8 + isort | 已用；ruff 一站式 |
| Pre-commit | pre-commit ✅ | husky | 已配 |
| Testing | **pytest + pytest-asyncio + pytest-mock** | unittest | 已用 |
| DB testing | **pytest-postgresql + asyncpg fixture**（local docker pg）；可选 SQLite in-memory for fast unit | 纯 SQLite | unit test 速度优先用 SQLite in-memory；integration / migration test 用 pgsql 真实 instance |
| Backtest harness | **vectorbt-style streaming-batch dual-mode** (in-house) | backtesting.py / vectorbt / zipline | 重 framework 都假设 own data model，与我们 contract layer 冲突；自研 lightweight 双模 runner（同 PDA 业务逻辑两 backend） |
| Redis testing | **fakeredis (async)** | testcontainers + real redis | fakeredis 够单测 |
| HTTP recording for QA | **vcrpy** | mitmproxy | LLM call recording for offline orchestration（INN-45/50 已用） |
| Time mocking | **freezegun** + asyncio loop time fakeclock | — | scheduler / cron 测试必须 |
| 性能 profiling | **py-spy + tracemalloc** (按需) | cProfile | 生产 paper 时跑稳后再用 |

---

## 2. 每一层为什么选这个（关键决策详释）

### 2.1 Storage = PostgreSQL 16 + TimescaleDB + pgvector + asyncpg + SQLAlchemy 2 async（不是 SQLite，不是单纯 PG）

**决策（v3）**：从 day one 上 PostgreSQL 16 + **TimescaleDB extension** + **pgvector**，本地 docker compose instance；ORM 用 SQLAlchemy 2 async + asyncpg driver；migration 用 Alembic。

**v3 update（User pushback 2026-05-06）**：
- v2 选 PG (修正 v1 的 SQLite) 但没区分 OLTP vs 时序数据；
- Patrick 反问"PG 是时序还是关系？历史回测 k 线放哪？"
- 答案：**单一 PG instance + 多 extension**：
  - **TimescaleDB hypertable**：OHLCV / k-line / future tick — 10-100x 压缩 + 自动按时间分区 + 时间范围查询优化；金融业标准
  - **普通 PG 表**：OLTP 关系数据 — trade_history / position_lifecycle / daily_pnl / audit_log / llm_call_log / scheduler_jobstore / notification_dlq
  - **pgvector**：未来 RAG / 相似 trade 检索 embeddings
- 所有三类共享同一 instance，同一 SQL connection pool，同一 Alembic migration history，无 cross-DB 同步成本

**v1 → v2 修正原因**：
- v1 选 SQLite 是 minimize-ops 思路；Patrick 2026-05-06 反问"为什么不 PG" — 我答错
- 真生产级 = PostgreSQL：concurrent writer 安全 / replication / 真 backup（pg_dump + pg_basebackup）/ JSONB / 全文搜索 / **pgvector 扩展**（未来 RAG / 相似 trade 检索）
- Docker compose 一个 service 加 ~5 分钟 setup；不是阻塞
- "未来再切 PG" 是骗自己 — 切 DB 在金融系统里非常痛（schema migration + 数据迁移 + 验证 ACID 边界）；从 day one 用 PG 反而省事

**用途**（按 storage class 分）：

**TimescaleDB hypertables**（时序，自动分区压缩）：
- `market_data_candles`（OHLCV 历史 + 实时 closed bar；按 `(symbol, timeframe, ts_utc)` 分区；compression policy after 7 day；retention 留 5 年回测够用）
- 未来 `market_data_ticks`（tick 数据，sub-bar）

**普通 PG 表**（OLTP 关系数据）：
- `trade_history`（每笔 entry / exit `ExecutionReport` 永久存档）
- `position_lifecycle`（PositionState 状态机变迁 events）
- `daily_pnl` / `weekly_pnl` 聚合
- `audit_log`（每个 stage 的关键决策 trace + JSONB context）
- `llm_call_log`（provider / model / tokens / cost / latency / response_cache_hit）
- `scheduler_jobstore`（APScheduler PostgreSQLJobStore tables）
- `notification_dlq`（飞书推送失败 DLQ）
- `trading_plan` / `setup_decision` / `trade_candidate` / `risk_decision` / `order_intent` / `trade_review`（contract entity 持久化）

**pgvector 表**（未来 RAG / similarity）：
- `ict_concept_embeddings`（ICT 知识库 doc → vector for RAG; defer 到真有 RAG 用例时）
- `trade_narrative_embeddings`（trade review narrative → vector for similarity search; defer 到真有跨 trade 检索需求）

**实现**：
- `src/ict_trader/storage/db.py`：asyncpg engine + SQLAlchemy 2 async session factory
- `src/ict_trader/storage/repositories/`：每个领域 entity 一个 repo（TradeHistoryRepo / PnLRepo / AuditRepo / LLMCallLogRepo / NotificationDLQRepo）
- `migrations/`：Alembic envs + 初始 migration
- `docker/postgres-compose.yaml`：本地 dev / paper PG instance（postgres:16 + pgvector preinstall image，例如 `pgvector/pgvector:pg16`）
- `scripts/db_backup.sh`：nightly `pg_dump` + 7 天保留

**测试**：
- unit test：SQLAlchemy 用 SQLite in-memory（速度优先）
- integration / migration test：用 `pytest-postgresql` 起 ephemeral pg instance（验证 PG-specific 行为如 JSONB / pgvector）

**为什么不 SQLite**（自我修正）：
- 单 trader 也会有 metrics scraper / monitoring worker / backup worker 跑（multi-process）
- pgvector 提供未来 RAG / similarity search 单一 stack（不需要再引 Pinecone / Weaviate）
- 真生产级 backup / replication / failure recovery 标准都建在 PG 上
- `pg_dump` 是金融系统标配审计需求

**为什么不 MongoDB / NoSQL**：
- 我们的 contract 是关系型（PositionState ← OrderIntent ← TradeCandidate ← SetupDecision ← TradingPlan）；外键 + JOIN 需要
- ACID 必须（trade history 不能丢）
- JSONB 已能装 semi-structured payload（quality_flags / raw_ref.context）

**Docker compose 起本地 PG (含 TimescaleDB + pgvector)**：

```yaml
# docker/postgres-compose.yaml
services:
  postgres:
    image: timescale/timescaledb-ha:pg16  # bundles TimescaleDB
    container_name: ict-trader-pg
    environment:
      POSTGRES_DB: ict_trader
      POSTGRES_USER: ict_trader
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
    ports: ["5432:5432"]
    volumes:
      - "pg-data:/var/lib/postgresql/data"
      - "./init.sql:/docker-entrypoint-initdb.d/init.sql:ro"
    restart: unless-stopped
volumes: { pg-data: }

# init.sql:
# CREATE EXTENSION IF NOT EXISTS timescaledb;
# CREATE EXTENSION IF NOT EXISTS vector;  # pgvector
```

`scripts/setup_local_pg.sh` 起 + `alembic upgrade head` + smoke check（含 `SELECT extname FROM pg_extension` 验证 timescaledb + vector extensions present）。

### 2.2 Cache + Pub-Sub = Redis（不是 in-memory dict）

**决策**：本地起 Redis instance（Docker 一行）；从 day one 接入。

**用途**：
- **LLM response cache**：daily_bias 一天调 1 次，TTL 24h；session_bias TTL 4h；prompt hash → response. 命中率 → 节省 cost
- **Scheduler → engine event bus**：scheduler 把 job 触发塞 Redis stream，engine consumer 读。**解耦 scheduler 和 engine 生命周期**（engine crash 时 scheduler 不阻塞）
- **Notification retry queue**：飞书 webhook 失败时 push 到 Redis list，独立 worker retry，DLQ 写 PostgreSQL `notification_dlq`
- **Cross-engine 状态共享**：daily_bias engine 出 bias → 写 redis key `bias:nq:2026-05-06`，setup engine 读

**为什么不 in-memory dict**：
- 进程重启 cache 丢；冷启第一次 LLM call 慢
- 没有 TTL 控制
- 没法跨进程（未来加 metrics scraper / 监控 worker）

**实现**：`src/ict_trader/cache/redis_client.py` 单例 + 每个用途一个命名空间（`cache:llm:` / `events:scheduler:` / `queue:notif:`）。

### 2.2.5 Numerical Vectorization = numpy + pandas（PDA 双模 + backtest 必备）

**决策（v2 新增）**：引入 numpy + pandas 作为 detector / backtest 数值层。PDA detector 提供两套 backend：
- **Streaming live mode**：逐 bar 的 incremental 实现（现有 `scan_closed_bars(bars: list[Candle])`，1 bar/min 实时跑）
- **Batch backtest mode**：基于 numpy/pandas 的 array vectorized 实现（处理 history 整段，参数 sweep）

**v2 新增原因**：
- Patrick 2026-05-06 反问"PDA 计算不需要向量化么" — 我答错（之前只想 embeddings）
- 实证：grep 全 src `import numpy` / `import pandas` = **0 处**；PDA 全是 `for i in range(len(bars))` 纯 Python loop
- 影响：MVP-Paper 实时（1 bar/min）detector loop 是 ms 级不卡；**backtest 1 年 1m bar = 98k 根 → 10-30s/strategy**，参数 sweep 100 组 = 1 小时（vectorized 应该 1 分钟）；多品种 / 多周期 / tick 数据放大 N 倍不可接受
- 标准 quant 系统都是 pandas DataFrame backtest + streaming live 双模

**架构原则（双模等价性锁）**：

- 同一业务逻辑（FVG / OB / Breaker / OTEZone / MSS / Sweep / CISD geometry）**只描述一次**（Pine reference + Decision #21/#26 锁），实施时双 backend 必须 acceptance equivalence test 100% 一致
- streaming mode 输出 `list[FVG]`（现有 contract 不变）
- batch mode 输出 `pandas.DataFrame[fvg_index, top, bottom, formation_ts, status, ...]`，可 to_dict('records') → list[FVG] 等价
- batch mode 在 backtest harness 内调用；live mode 在 `M1BarDrivenRunner` 内调用
- equivalence acceptance gate：fixture 同 candles 跑两套，输出 set 完全一致（excluding `id` UUID）

**实现路径（INN-EXEC 拆）**：

1. `src/ict_trader/numerical/` 新模块：`candles_to_arrays(bars) -> dict[str, np.ndarray]`（统一 OHLCVT 转换）
2. 每个 detector 加 `scan_closed_bars_batch(arrays: dict, **config) -> pd.DataFrame` 方法（与 existing `scan_closed_bars` 并列）
3. backtest harness 调 batch；live runner 调 streaming
4. equivalence test 在 `tests/acceptance/test_pda_streaming_batch_equivalence.py`

**为什么不一步到位 batch only**：
- live runner 真实 1 bar/min 来一根新 bar，重跑全 history batch 是浪费
- streaming 增量更新天然适合 live；batch 适合 backtest
- 两套 backend 各自 simple，equivalence test 锁住语义不分叉
- 与现有 `setup_engine/engine.py` 双轨（legacy SetupStateEngine vs M1 paper-sim）对照管理经验一致

**为什么不 Polars**：
- pandas 生态成熟、文档多、AI agent 训练数据丰富
- Polars 性能更好但单 trader scale 上 pandas 够；未来真有性能瓶颈再切 Polars 不破坏 contract（DataFrame 接口相近）

**为什么不 vectorbt / backtesting.py / zipline**：
- 这些 framework 假设 own data model（Universe / Strategy / Algorithm 抽象）
- 与我们 contract layer（`MarketStateSnapshot` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `ExecutionReport` / `PositionState` / `TradeReview`）冲突；硬接是 wrapping 噩梦
- 自研 lightweight backtest harness（§2.2.6）调 batch detector + 走完整 contract 链路

### 2.2.6 Backtest Harness（生产级量化系统不可少）

**决策（v2 新增）**：自研 lightweight backtest harness，paper 启动前必须 ready。

**用途**：
- 参数 sweep（risk %, SL/TP RR, killzone 边界, displacement threshold）
- 历史多日复盘（"过去 6 个月 NQ Unicorn 胜率 / RR / max DD"）
- regression（每次 detector / setup 改动跑 full backtest 看是否退化）
- 给 LLM Bias 提供 ground-truth labels（80% 硬闸 backtest harness 是 Phase 7 v1 必需）

**技术栈**：
- numpy / pandas batch detector（§2.2.5）
- DataFrame-based PnL aggregator
- HTML report (jinja2 + plotly) 输出胜率 / RR / equity curve / drawdown
- 不引入新 ML / 优化框架

**为什么 paper 启动前必须做**：
- 不知道历史表现就上 paper = 飞行中调相机
- "我以为 Unicorn 胜率 60%" vs 实际 backtest 出 40% → paper 之前必须知道
- backtest 跑通也是 detector / sizing / setup 链路的最强 acceptance（比单 fixture 替代）

**Issue 切分**：
- INN-LEAD batch backtest harness spec
- INN-FLOW PDA batch backend (vectorized) 实施
- INN-FLOW backtest runner + report 实施
- INN-QA equivalence acceptance + sample backtest report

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
| PostgreSQL 16 + pgvector | ❌ 未引入 | docker compose + asyncpg + SQLAlchemy 2 async + Alembic |
| numpy + pandas | ❌ 未引入 | 加 dep + PDA 双模 batch backend + backtest harness |
| APScheduler | ❌ 未引入 | 加 dep + scheduler 落地（jobstore PostgreSQL） |
| Typer | ❌ 未引入 | 加 dep + CLI 落地 |
| FastAPI + uvicorn | ❌ 未引入 | 加 dep + /metrics /health endpoint |
| prometheus_client | ❌ 未引入 | 加 dep + metrics emission |
| tenacity | ❌ 未引入 | 加 dep + LLM retry |
| circuitbreaker | ❌ 未引入 | 加 dep + LLM circuit breaker |
| Alembic | ❌ 未引入 | 加 dep + initial migration |
| python-json-logger | ❌ 未引入 | 加 dep |
| systemd unit files | ❌ 未引入 | 写 unit 模板 + install script |
| Feishu webhook | 🟡 在 handoff scripts 里 | 移入 src + retry queue |
| pytest-postgresql | ❌ 未引入 | 加 dep（integration / migration test） |

---

## 4. 与 architecture_questions Q1-Q8 对照（v2 update）

| Q | v1 结论 | v2 修正 |
|---|---|---|
| Q1 LLM | DeepSeek primary, Anthropic fallback | ✅ 不变；caching INN-123 spec 决议 v0 不引（hit 率 0%）；Redis 只做 queue / pub-sub |
| Q2 historical | 短期 pseudo_live + slice 够 | 🟡 升级：**backtest harness 必备 (§2.2.6)**；recorded-live capture 仍 P1 |
| Q3 deployment | 新 session deferred | ✅ 不变；systemd unit 本机即用 |
| Q4 DB/Redis | v1: SQLite + Redis from day one | ❌ **再修正**：**PostgreSQL 16 + pgvector + Redis** from day one（SQLite 是 minimize-ops 思路，PG 才是 production-grade；pgvector 预留未来 RAG / 相似 trade 检索） |
| Q5 scheduler | cron-based 落地 | ✅ APScheduler；jobstore 改 PostgreSQL（不是 SQLite） |
| Q6 external data QA | 接外部源前再做 | ✅ 不变；Tradovate 数据接入时一并 |
| Q7 CLI/API | CLI Typer 优先 | 🟡 CLI Typer + FastAPI /metrics 一起，day one |
| Q8 logging/metrics | post P0 | 🟡 升级到 P0 |
| Q-NEW (2026-05-06 user pushback) | — | **PDA 数值向量化必备**：grep 全 src 0 numpy/pandas；纯 Python loop 在 backtest 上 10-100x 慢；加 numpy + pandas batch backend（§2.2.5），与 streaming live 双模等价 |

---

## 5. 转 Issue 计划（v2 更新）

**两条独立 stream 并行**（写域 disjoint，分配不同 agent）：

### Stream A — Main path（Unicorn/OTE paper 主链路），on `ict-trading-flow`

| # | Issue | 状态 |
|---|---|---|
| A1 | INN-122 [FLOW] Post-fill bar-step monitor 实施 | **已 in-flight** |
| A2 | INN-EXEC-B [QA] Post-fill acceptance | post INN-122 merged |
| A3 | INN-123 [LEAD] DeepSeek spec | ✅ done, PR #63 merged `f6d9f37` |
| A4 | INN-124 [FLOW] DeepSeek 实施 | **已 dispatched**, queued post INN-122 |
| A5 | INN-LEAD Storage (PostgreSQL + pgvector + asyncpg + SQLAlchemy 2 + Alembic) spec | post DeepSeek |
| A6 | INN-LEAD Redis cache + queue + pub-sub spec | post storage |
| A7 | INN-LEAD APScheduler spec (jobstore PG) | post redis |
| A8 | INN-LEAD Typer CLI + FastAPI /metrics spec | post scheduler |
| A9 | INN-LEAD structlog + prometheus observability spec | post CLI |
| A10 | INN-LEAD Feishu notification + DLQ spec | post redis |
| A11 | INN-LEAD systemd 4 unit files spec | post all |

### Stream B — PDA Vectorization 优化（独立 stream，不阻塞主链路），on `ict-market-structure`

Patrick 2026-05-06 指令："PDA 向量化拆单独 issue，委派单独 agent 进行纠偏，不影响当前主链路，独立优化"。

写域 = `src/ict_trader/pda_engine/` + 新 `src/ict_trader/numerical/` + `tests/`，与 Stream A disjoint。

| # | Issue | 状态 |
|---|---|---|
| B1 | INN-LEAD PDA vectorization + backtest harness spec | dispatch now |
| B2 | INN-MARKET-STRUCTURE PDA batch backend (numpy/pandas) 实施 | post B1 |
| B3 | INN-MARKET-STRUCTURE backtest harness runner + report 实施 | post B2 |
| B4 | INN-QA equivalence acceptance (streaming vs batch 100% 一致) | post B2 |
| B5 | INN-QA backtest sample report + regression acceptance | post B3 |

**Stream A / B 锁**：
- Stream B 任何工作**禁止**修改 `src/ict_trader/` 下 Stream A 的写域（`execution_engine/` / `trade_manager/` / `replay/runner.py` / `adapters/` / `bias_engine/` / `planning/` / `risk_engine/` / `order_engine/` / `setup_engine/` / `entry_engine/`）
- Stream B 加新 `numerical/` 模块 + 在 `pda_engine/<detector>.py` 内部 **append** `scan_closed_bars_batch` 方法（不修改 existing `scan_closed_bars`）
- Equivalence acceptance 保证两 backend 输出一致；任何 streaming 行为变化 → blocker

**依赖偏序**：

```
Stream A:  INN-122 → INN-EXEC-B
              ↓ (FLOW agent free)
           INN-124 (DeepSeek FLOW)
              ↓
           Storage spec → Redis spec → Scheduler spec → CLI spec → Observability spec → Notification spec → systemd spec

Stream B:  PDA vectorization LEAD spec
              ↓ (MARKET-STRUCTURE agent)
           PDA batch backend impl → Backtest harness impl
              ↓ (QA agent)
           Equivalence acceptance + backtest sample report
```

Agent `max_concurrent_tasks=1`，但 Stream A/B 用不同 agent，**真并行**：
- ict-trading-flow: Stream A 任务串行
- ict-architecture-lead: Stream A spec 起草串行（也起 Stream B 的 LEAD spec）
- ict-market-structure: Stream B 实施
- ict-qa-replay: Stream A QA + Stream B QA（QA agent 是瓶颈，Main Session 调度避免冲突）

---

## 6. 不在本文档 scope（避免膨胀）

- 不 cover：业务逻辑层（Unicorn / OTE setup / Confluence / Risk Manager v1）— 那些走单独 work order
- 不 cover：detector redo（Decision #26 Pine→Python pivot 收口）— 不属于 paper trading 启动 critical path
- 不 cover：multi-symbol（CCR-0004）— 单 NQ/MNQ 启动后再考虑
- 不 cover：cloud deployment（Phase 12，新 session）

---

## 7. User 确认事项（v2）

v2 已纳入 Patrick 2026-05-06 反馈：
- Storage 改 PostgreSQL + pgvector
- 加 PDA numpy/pandas 向量化层 + backtest harness
- PDA vectorization 拆 Stream B 委派 ict-market-structure 独立优化

无需新 User 拍板项。Main Session Claude 按 §5 dispatch 顺序自 own：
- Stream A 继续走（INN-122 in_review → review/merge → INN-EXEC-B → INN-124 → 后续 storage/redis/scheduler/CLI/observability/notification/systemd）
- Stream B 立即 dispatch B1 INN-LEAD PDA vectorization spec → B2-B5 顺序

User 在的事项：
- `~/.deepseek.env` → 复制到 project `.env`（让 INN-124 smoke test 能跑）
- 其他生产级技术栈方向已对齐
