# M2 INN-127 Storage Layer Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 PG + TimescaleDB + pgvector 方向)
- Dispatched by: Main Session Claude
- Issue: `INN-127 [M2][LEAD][Stream-A] Storage spec — PostgreSQL 16 + pgvector + asyncpg + SQLAlchemy 2 + Alembic`
- Branch: `m2-inn-127-storage-spec`
- Baseline: `35cbedd` (`M2 tech stack v3 — add TimescaleDB extension for k-line / time-series (#69)`)
- Current task time: `2026-05-06T00:49:04+08:00` / 2026-05-06 00:49:04 CST
- Scope: spec-only（storage 跨 context contract + INN-EXEC 4 sub-issue draft）；不触 src 业务代码、不改 `docs/m1/contracts.md`、不改真实 `.env`、不创建执行 issue。

Revision history:

- v0 (2026-05-06 00:49 CST)：初版 spec。production_tech_stack v3 §2.1 锁定 PG 16 + TimescaleDB extension + pgvector 方向后，本 spec 落地三 storage class schema、SQLAlchemy 2 async + asyncpg、Alembic migration（含 `create_hypertable` / compression / retention policy 手写 SQL）、Docker compose（`timescale/timescaledb-ha:pg16`）、`pg_dump` nightly backup、pytest-postgresql + SQLite in-memory 双层测试矩阵。INN-EXEC 切分 4 sub-issue（A1 schema + extensions + hypertable + docker / A2 5 个 v0 必做 repo / A3 docker compose + scripts + config / A4 QA acceptance + migration roundtrip + hypertable smoke）。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 这是 production-grade 选择么？

**是**。PostgreSQL 16 + TimescaleDB extension + pgvector 是金融业 quant 时序 + OLTP + 未来 RAG 的标准三件套：

- **TimescaleDB**：金融业 quant 时序标准。OHLCV / tick 数据 hypertable 自动按时间分区，10–100x 压缩，时间范围查询走 chunk pruning 不全表扫；compression policy + retention policy 是 production capability，不是 v0 偷懒。
- **PostgreSQL 16**：行业事实标准 OLTP 引擎。ACID + concurrent writer 安全 + JSONB + 外键 + `pg_dump`/`pg_restore` 审计级 backup + replication / failover 路径成熟。trade_history / position_lifecycle / audit_log 必须 ACID。
- **pgvector**：未来 RAG / similarity search 单一 stack。装 extension 不引入第二个 DB（不需 Pinecone / Weaviate 切换）。
- 单 instance + 单 SQLAlchemy 2 + 单 Alembic：**无运维分裂**。一份 connection pool、一份 migration history、一份 backup 流程，跨三 storage class 共享。

production-grade 的关键不是 "选了 PG"，而是 contract 锁定：spec §1.3 不变量明确 `Decimal` → `NUMERIC` / `datetime` → `TIMESTAMPTZ` / JSONB 受控字段 / hypertable 边界 / migration 双向可逆 / secret 不进 git；这些是真正避免 "production 才发现 schema 不对" 的护栏。

### Q1.2 加速产品落地么？

**是**。spec 通过三处设计加速落地：

1. **单 instance 三 storage class**：caller（业务层）通过 repo 接口走同一连接池，写 `trade_history` 与查 `market_data_candles` 共享 transaction；不需要 cross-DB 同步成本 / 不需要双 driver / 不需要双套 backup。
2. **Docker compose 一行起**：`timescale/timescaledb-ha:pg16` image 自带 timescaledb extension，`init.sql` 装 pgvector，`scripts/setup_local_pg.sh` 一条命令完成 docker up + alembic upgrade head + smoke check。本地 dev / paper / 单测都跑同一镜像，无环境漂移。
3. **测试矩阵双层**：unit test SQLite in-memory（毫秒级跑 ORM mapping + repo CRUD）；integration test pytest-postgresql（PG 特有行为：JSONB / hypertable / TIMESTAMPTZ）。这避免 "等真 PG 起了再写测试" 的开发-验证循环放大。

不加速的反例（**避坑**）：

- 如果 v0 选 SQLite，paper 跑稳后切 PG = 切 schema + 数据迁移 + 重跑 contract 验证；一次重写 + 一次回归，完全是返工。`production_tech_stack v3` §2.1 已经锁这个反例。
- 如果 v0 不区分 hypertable vs OLTP 表，5 年回测 5M bars 会卡（行扫 + 全表 scan），后期再切 hypertable = 数据迁移 + 索引重建。

### Q1.3 终态 vs 偷懒？

**终态**。

- **5M+ bars 回测必须时序优化**：单品种 1m × 5 年 ≈ 2.6M bars；多品种（NQ + ES + YM + Metals）× 5 年 ≈ 10M+ bars；将来 tick 数据 sub-bar × 多品种 → 100M+ rows。普通 PG 行扫不可接受。TimescaleDB chunk pruning + compression 是终态。
- **trade_history / audit_log 永久存档**：金融系统审计 / compliance / tax / 复盘都要全量保留。`pg_dump --format=custom` 是审计级 backup 标准。
- **migration 双向可逆 + 显式校验 head revision**：production hardening 必须项。spec §4.6 锁定 service 启动时校验 alembic head revision 不一致 fail-closed，不允许自动迁移。

偷懒的反例（**spec 拒绝**）：

- "先 SQLite 跑通再切 PG"——金融系统二次切换风险高，已被 `production_tech_stack v2 → v3` 否定。
- "JSONB 装整个 entity 省事"——破坏外键 / 唯一约束 / 可查询性，被 §1.3 不变量 5 拒绝。
- "Alembic auto-generate"——SQLAlchemy 不知道 hypertable / compression policy / retention policy，会生成错误 migration；spec §11 item 12 显式禁用。

### Q1.4 我的 spec 是否过度设计？哪些 repo 可以 v0 不做？

**v0 必做 5 个 repo，其他 defer**。

v0 必做（spec §10.2 / production_tech_stack §2.1）：

| repo | 理由 |
| --- | --- |
| `MarketDataCandlesRepo` | hypertable 主入口；bulk insert + time-range query 是回测 / replay 必备 |
| `TradeHistoryRepo` | entry + exit `ExecutionReport` 永久存档；trade lifecycle 不能丢 |
| `PositionLifecycleRepo` | `PositionState` 状态机变迁 events；§7.1.1 post-fill transition 必须落库 |
| `AuditLogRepo` | 跨 stage 决策 trace；replay 失败定位 / paper 跑期回溯 |
| `LLMCallLogRepo` | `llm_provider_contract.md` §7 telemetry 持久化；cost / latency / cache hit 复盘 |

v0 defer（spec §1.2 / §11）：

| repo / table | defer 理由 |
| --- | --- |
| `DailyPnLRepo` / `WeeklyPnLRepo` | aggregation 等 review SOP（Phase 5+）起手；可用 TimescaleDB continuous aggregate 一并 design |
| `TradingPlanRepo` / `SetupDecisionRepo` / `TradeCandidateRepo` / `RiskDecisionRepo` / `OrderIntentRepo` / `TradeReviewRepo` | v0 通过 `audit_log.context` JSONB 记全 trace，已能溯源；个体 table 在跨 session 查询需求出现时再加，避免 schema 早绑定 |
| `IctConceptEmbeddingsRepo` / `TradeNarrativeEmbeddingsRepo` | pgvector 业务表；需 embedding model 选型 + dim + distance metric + 索引参数；真有 RAG 用例时单独 issue + CCR |
| `NotificationDLQRepo`（表 schema 装，但 v0 无 repo）| 飞书 worker 落地（INN-notification scope）时再加 repo；v0 schema 留位 |
| `SchedulerJobstoreRepo` | APScheduler 自管表，spec §2.2 显式不接管 |

**判定方式**：每个 repo 必须能回答 "v0 哪个 caller 现在就需要它"。caller 不存在 / caller 在 INN-redis / INN-scheduler / INN-cli-api / INN-notification 等后续 issue scope，则 repo defer。

---

## 2. Step 1 现状调研（引行号）

### 2.1 contracts.md 哪些 entity 需要持久化？optional vs required？

引基线：`docs/m1/contracts.md` § 6 / § 7。

**v0 必须持久化**（spec §2 schema 已锁）：

| contract entity | table | 必填理由 |
| --- | --- | --- |
| `Candle`（§2.7 closed candle stream） | `market_data_candles`（hypertable） | OHLCV 历史 + 实时 closed bar 是 detector / snapshot / runner 全链路输入；不存 = backtest / replay 不可复现 |
| `ExecutionReport`（§6.5 / §6.5.2） | `trade_history`（entry + exit phase 都存） | trade lifecycle 不能丢；金融审计要求；§7.1.1 PositionState transition 必须能回放 |
| `PositionState` 状态机变迁 events（§7.1 / §7.1.1） | `position_lifecycle` | 状态机回放 / paper 期 PnL 累计校验 / `closed_at` 来源追溯 |
| `MarketStructureEvent` / `SetupDecision` / `TradeCandidate` / `RiskDecision` / `OrderIntent` / `MarketNarrative` / `TradingPlan` / `TradeReview` 决策 trace | `audit_log`（JSONB context） | 跨 stage 失败定位；paper 跑期复盘；spec §1.3 不变量 5 锁定不放整 entity |
| `LLMResponse` telemetry（`llm_provider_contract.md` §7） | `llm_call_log` | cost / latency / cache hit 复盘；与 Q8 Prometheus metric 双轨 |

**v0 optional / defer**（spec §11）：

- `trading_plan` / `setup_decision` / `trade_candidate` / `risk_decision` / `order_intent` / `trade_review` 个体 table —— v0 通过 `audit_log.context` JSONB 记 trace；个体 table 等真有跨 session 查询需求再加。

**v0 schema 留位但不接 repo**：

- `notification_dlq` 表 schema 装好，飞书 worker（INN-notification scope）落地时接 repo。

### 2.2 `config/system.yaml` 现 storage 配置块怎么改 PG？

引基线：`config/system.yaml` line 15-17。

```yaml
# 旧 shape (SQLite, v0 待迁移)
storage:
  type: sqlite
  path: !env SQLITE_PATH
```

新 shape（spec §9.1 锁定）：

```yaml
storage:
  type: postgresql
  host: localhost
  port: 5432
  database: ict_trader
  user: ict_trader
  password: !env POSTGRES_PASSWORD
  database_url: !env DATABASE_URL    # optional override
  pool:
    pool_size: 5
    max_overflow: 10
    pool_timeout: 30
    pool_recycle: 1800
  alembic:
    head_revision_required: true
```

迁移由 INN-EXEC-A3 完成。`StorageConfig` Pydantic 类（`extra="forbid"`）防 yaml 多写字段；旧 shape `type: sqlite` 必须 fail loud（不允许 silent fallback），让运维一眼知道 config 没升级。

### 2.3 `pyproject.toml` 现有依赖 + 要新增哪些？

引基线：`pyproject.toml` line 10-39。

现有相关依赖：

- `redis>=5.0`（已 dep；`llm_provider_contract` §6 用）
- `aiosqlite>=0.20`（已 dep；保留作为 unit test SQLite in-memory backend）
- `apscheduler>=3.10`（已 dep；scheduler 用）
- `tenacity>=8.2`（已 dep；future LLM Gateway hardening）
- `structlog>=24.1`（已 dep；logging）

storage 层需要新增（INN-EXEC-A1 加进 dev extra；运行时走 main extras）：

| 包 | 版本约束 | 用途 |
| --- | --- | --- |
| `asyncpg` | `>=0.29` | SQLAlchemy 2 async PG driver |
| `sqlalchemy` | `>=2.0` | ORM + async engine |
| `alembic` | `>=1.13` | migration |
| `pgvector` | `>=0.2` | pgvector Python wrapper（v0 仅装 extension，schema defer，但 wrapper 必须 dep 防 import error） |
| `pytest-postgresql` | `>=6.0` | integration test ephemeral PG |

`types-*` 类 dev dep 视 mypy strict 需要追加（`types-asyncpg` 不存在，asyncpg 自带 stubs）。

### 2.4 grep 当前 SQLAlchemy / asyncpg / psycopg 使用情况

执行：

```text
grep "from sqlalchemy|import sqlalchemy|import asyncpg|import psycopg|alembic" → 仅 docs/m2/production_tech_stack.md 命中（spec 里提到）
grep "aiosqlite|sqlite3|SQLITE" 在 src/ → 0 命中
```

**结论**：当前 src 0 使用 SQLAlchemy / asyncpg / psycopg / sqlite3 / alembic；storage 层是从 0 起步引入。这降低 INN-EXEC 的 retrofit 成本（不需要替换 / 兼容现有 ORM 层），同时强化 spec 必要性（spec 不锁，业务层引入时各做各的）。

### 2.5 hypertable / pgvector / asyncpg 在 SQLAlchemy 2 上的支持现状

- **hypertable**：SQLAlchemy 2 不原生支持。spec §3.5 锁定 ORM 把 `market_data_candles` 当普通表声明，`SELECT create_hypertable(...)` 通过 Alembic migration 内手写 SQL 完成。compression / retention policy 同理。
- **pgvector**：`pgvector.sqlalchemy.Vector` column 类型可用；v0 仅装 extension，业务表 schema defer。
- **asyncpg + SQLAlchemy 2**：`postgresql+asyncpg://...` URL scheme + `create_async_engine`；社区成熟。
- **Alembic async env**：`alembic` 1.13+ 支持 async engine（`env.py` 用 `asyncio.run(...)` + `connection.run_sync(do_migrations)`）；spec §4.2 已显式化。

---

## 3. Step 2 Spec 摘要 (v0)

完整 spec：`docs/m2/storage_layer_contract.md`（11 个章节）。

11 个锁定项：

| § | 锁定内容 |
| --- | --- |
| §1 | 范围 / 不变量：单 instance 三 storage class（hypertable / 普通 PG / pgvector）、ORM SQLAlchemy 2 async + asyncpg、5 个 v0 必做 repo、Alembic 4 个 init migration、Docker compose `timescale/timescaledb-ha:pg16`、`pg_dump` nightly backup 7 天保留、unit + integration 双层测试、`/health` + prometheus_client 4 个 metric、yaml `storage` 块改 PG 形态。Out-of-range：pgvector 业务表 / replication / multi-tenant / pnl 聚合 / contract entity 个体表 / cache pub-sub。8 条不变量（含时区 UTC / Decimal NUMERIC / JSONB 受控 / secret 不进 git / hypertable 边界 / migration 双向可逆） |
| §2 | Schema：`market_data_candles` hypertable（chunk 7d + compress 7d + retention 5y）+ 5 个普通 PG 表（trade_history / position_lifecycle / audit_log / llm_call_log / notification_dlq）+ pgvector 仅装 extension；`scheduler_jobstore` 由 APScheduler 自管 |
| §3 | SQLAlchemy 2 async + asyncpg：StorageEngine singleton + transactional_session + 5 个 repo class 接口签名；hypertable 通过 raw SQL DDL 在 migration 内调；ORM model 与 contract entity 解耦 |
| §4 | Alembic：async-aware env.py / 4 个 init migration（0001 extensions + 6 表 / 0002 hypertable / 0003 compression / 0004 retention）/ 双向 reversible / migration policy（不允许 auto-generate / service start 校验 head revision） |
| §5 | Docker compose：`timescale/timescaledb-ha:pg16` + `init.sql` 装 pgvector + healthcheck + volume 持久化；`scripts/setup_local_pg.sh` 起 + alembic upgrade + smoke check（`pg_extension` + `timescaledb_information.hypertables` 校验） |
| §6 | Backup：`scripts/db_backup.sh` 用 `pg_dump --format=custom`，独立 cron `07 3 * * *` Asia/Shanghai 早 nightly_backup.sh 10 分钟避免 IO 冲突，7 天保留；与 `~/InnerCircleTrader/HANDOFF/nightly_backup.sh` 解耦（tarball 已 `--exclude='*/data'`）；restore SOP 含 `alembic current` 校验 |
| §7 | Test：unit SQLite in-memory（普通表 + repo CRUD，hypertable 跳过）+ integration pytest-postgresql（JSONB / hypertable / TIMESTAMPTZ / 外键 / `INSERT ON CONFLICT`）+ migration roundtrip（upgrade head ↔ downgrade base + schema diff 一致）+ `@pytest.mark.requires_timescaledb` marker |
| §8 | Health：`/health` 含 `database.{reachable, extensions, alembic_head_match, latency_ms}`；prometheus_client 4 个 metric（`db_connection_pool_size` / `db_query_latency_seconds` / `db_hypertable_chunk_count` / `db_alembic_revision_info`） |
| §9 | Config：yaml `storage` 块迁移到 PG 形态（含 pool params + alembic head check）；`.env.example` 加 `POSTGRES_PASSWORD` / `DATABASE_URL` / `PG_BACKUP_DIR`；secret 不进 yaml 明文 / log / exception |
| §10 | INN-EXEC 切分 4 sub-issue（A1 schema + extensions + hypertable + docker / A2 5 个 repo / A3 docker compose + scripts + config + health + metrics / A4 QA acceptance + runbook）；写域 disjoint；依赖偏序 A1 → A2 → A3 → A4 |
| §11 | Defer 列表 12 项：pgvector 业务表 / pnl 聚合 / contract entity 个体表 / replication / multi-tenant / continuous aggregate / partitioning 调优 / pg_stat_statements / cache 扩展 / broker live 持久化 / encryption / Alembic auto-generate（禁用） |

涵盖 issue 验收 5 项：Self-question 4 答（§Self-question）/ §1-§11 全覆盖（§spec 全文）/ TimescaleDB hypertable + extension migration 写明确（§4.3 / §4.4）/ INN-EXEC draft 4 sub-issue 写域 disjoint（§10）/ 切 in_review（本 handoff 完成 + spec PR 切 in_review）。

---

## 4. Step 3 INN-EXEC 执行 issue Draft

**本 LEAD 不创建该 issue**。Main Session Claude 在 spec PR review / merge 后按 spec §10 的 4 个 sub-issue 创建并按依赖顺序 dispatch（A1 → A2 → A3 → A4）。

```markdown
Title: [M2][FLOW] Storage A1 — PG schema + extensions + hypertable + Alembic init + docker
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-127 (本 spec issue) merge

## 目标

按 docs/m2/storage_layer_contract.md (v0) §2 + §3 + §4 + §5 落地 storage 层
schema + ORM model + Alembic 4 个 init migration + Docker compose；不创建 repo
classes（A2 scope）/ 不动 config/system.yaml（A3 scope）/ 不写 acceptance
runbook（A4 scope）。

具体交付物：

ORM + DB:
- src/ict_trader/storage/__init__.py（新建）
- src/ict_trader/storage/db.py — StorageEngine + transactional_session
- src/ict_trader/storage/config.py — StorageConfig Pydantic
- src/ict_trader/storage/models/ — 6 个 ORM declarative model
  (market_data_candles + trade_history + position_lifecycle + audit_log
   + llm_call_log + notification_dlq)

Alembic:
- migrations/env.py（async-aware）
- migrations/script.py.mako
- migrations/alembic.ini
- migrations/versions/20260506_0001_init_extensions_and_schema.py
- migrations/versions/20260506_0002_create_hypertable_market_data_candles.py
- migrations/versions/20260506_0003_add_compression_policy.py
- migrations/versions/20260506_0004_add_retention_policy.py

Docker:
- docker/postgres-compose.yaml — timescale/timescaledb-ha:pg16
- docker/init.sql — CREATE EXTENSION timescaledb + vector

Deps:
- pyproject.toml — 加 asyncpg>=0.29 / sqlalchemy>=2.0 / alembic>=1.13
  / pgvector>=0.2 / pytest-postgresql>=6.0 进 dev extra

Tests:
- tests/unit/storage/test_models.py — ORM model 字段 sanity
- tests/integration/storage/test_migration_roundtrip.py — upgrade head ↔
  downgrade base 双向 OK + schema diff 一致
- tests/integration/storage/test_extensions_present.py — timescaledb + vector
- tests/integration/storage/test_hypertable_created.py — market_data_candles
  在 timescaledb_information.hypertables

## 不负责范围

- ❌ 不写 5 个 repo class（A2 scope）
- ❌ 不动 config/system.yaml（A3 scope）
- ❌ 不动 .env.example / scripts/ / health.py / metrics.py（A3 scope）
- ❌ 不写 acceptance runbook（A4 scope）
- ❌ 不动业务模块（detector / setup / risk / order / execution / position /
  review / bias / planning / trade_manager / notification）
- ❌ 不动 docs/m1/contracts.md
- ❌ 不接 broker / 真 LLM / 真订单
- ❌ 不写真实 .env

## 验收标准

- alembic upgrade head 在 docker timescale/timescaledb-ha:pg16 上成功
  - SELECT extname FROM pg_extension 返回含 timescaledb + vector
  - SELECT * FROM timescaledb_information.hypertables 含 market_data_candles
  - SELECT * FROM timescaledb_information.compression_settings 含 market_data_candles
  - SELECT * FROM timescaledb_information.policies 含 retention 5 years
- alembic downgrade base 把 schema 回到空（含 policies remove + extensions drop）
- alembic upgrade head 重新执行（idempotent）
- migration roundtrip test 在 CI 通过
- 不引入 contract 变更
```

A2 / A3 / A4 详细 draft 在 spec §10.2 / §10.3 / §10.4，本 handoff 不重复展开。

---

## 5. 不变量与 No-go

本 LEAD 不写 src 代码、不动 contract entity 字段或状态、不动 contracts.md、不动真实 `.env`、不创建 INN-EXEC 执行 issue、不接 broker / live LLM / 真订单。第十六批 / 第十七批 / 第十八批 / 第十九批 / M1 现有 fake / recorded / local boundary 全部不变。Storage 层是 cross-cutting infrastructure；spec 锁定不读 detector 私有结构 / 不读 snapshot 私有 map / 不替业务做决策。Contract entity 个体表（trading_plan / setup_decision / trade_candidate / risk_decision / order_intent / trade_review）defer 到 audit_log JSONB trace 不够用时再走 CCR + 单独 issue。pgvector 业务表 schema defer。

---

## 6. 后续节奏

1. spec PR `m2-inn-127-storage-spec` 提交（含 `docs/m2/storage_layer_contract.md` + 本 handoff）。
2. INN-127 issue comment 写 Self-question 4 答案 + spec 概要 + PR 链接 + 切 in_review。
3. Main Session Claude review spec（重点 §2 schema 字段、§4 hypertable + compression + retention migration、§10 4 sub-issue 写域 disjoint、§11 defer 列表）。
4. spec PR merge 后由 Main Session Claude 按 §10 顺序创建 INN-EXEC-A1 → A2 → A3 → A4 dispatch 给 `ict-trading-flow`（A1-A3）+ `ict-qa-replay`（A4）。
5. INN-EXEC-A1 / A2 / A3 / A4 串行 review/merge 后 P0 storage 层完成。
6. 同步推进 production_tech_stack §5 Stream A 后续 spec：A6 INN-redis（cache pub-sub + queue 扩展，与本 spec 解耦但共享 `cache/redis_client.py` 文件位置）/ A7 INN-scheduler（APScheduler + jobstore PG，依赖本 spec PG 已 ready）/ A8 INN-cli-api（Typer + FastAPI /metrics + /health 接入本 spec health helper）/ A9 INN-observability（structlog + prometheus_client metric emit）/ A10 INN-notification（飞书 + Redis queue + DLQ 接 notification_dlq table）/ A11 INN-systemd（4 unit files）。
