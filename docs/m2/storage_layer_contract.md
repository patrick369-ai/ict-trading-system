# M2 Storage Layer Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 PG + TimescaleDB + pgvector 方向)
- Dispatched by: Main Session Claude
- Source: `docs/m2/production_tech_stack.md` v3 §2.1 / §3 / §5；`docs/m1/contracts.md` §6 / §7；`docs/m2/llm_provider_contract.md` §6 / §10
- Investigation baseline: `35cbedd M2 tech stack v3 — add TimescaleDB extension for k-line / time-series (#69)`
- Current task time: 2026-05-06 00:49:04 CST / `2026-05-06T00:49:04+08:00`
- Status: Draft v0 for `INN-127`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow`。

Revision history:

- v0 (2026-05-06 00:49 CST)：初版 spec。锁定 PostgreSQL 16 + TimescaleDB extension + pgvector 单 instance 三 storage class，asyncpg + SQLAlchemy 2 async + Alembic，Docker compose 本地起，pg_dump nightly backup，pytest-postgresql + SQLite in-memory 双层测试矩阵。INN-EXEC 切分为 A1（schema + extensions + hypertable）/ A2（5 个 v0 必做 repo）/ A3（docker + 脚本）/ A4（QA acceptance + migration roundtrip + hypertable smoke）。

本文是 storage / persistence 层跨 context contract。它定义 `src/ict_trader/storage/` 必须暴露给 `bias_engine` / `planning` / `setup_engine` / `risk_engine` / `order_engine` / `execution_engine` / `trade_manager` / `notification` / `scheduler` / `adapters/llm` 的 ORM 模型、repo 接口、migration 行为、容器化部署、备份与测试策略。本文不替代 `docs/m1/contracts.md`（M1 domain contracts），不替代 `config/system.yaml`（运行配置）。

storage 是 cross-cutting infrastructure，**不属业务语义**。本 spec 只锁持久化形态与 contract entity → table 的映射规则，绝不修改 `docs/m1/contracts.md` 中任何 entity 的字段、状态、不变量。任何 contract 字段 / 状态变更必须先走 CCR。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. PostgreSQL 16 + TimescaleDB extension + pgvector extension：单 instance，单连接池，单 Alembic migration history。
2. ORM：SQLAlchemy 2 async（`AsyncEngine` + `AsyncSession`）+ asyncpg driver。
3. Schema：
   - **TimescaleDB hypertables**：`market_data_candles`（OHLCV / closed bar）。
   - **普通 PG 表**：`trade_history` / `position_lifecycle` / `audit_log` / `llm_call_log` / `scheduler_jobstore` / `notification_dlq`。
   - **pgvector**：仅装 `CREATE EXTENSION vector`，业务表 schema defer 到真有 RAG 用例。
4. Repo classes（v0 必做 5 个）：`MarketDataCandlesRepo` / `TradeHistoryRepo` / `PositionLifecycleRepo` / `AuditLogRepo` / `LLMCallLogRepo`。
5. Alembic migration：`CREATE EXTENSION` + 普通表 schema + `create_hypertable` 调用 + 后续 compression / retention policy migration。
6. Docker：`timescale/timescaledb-ha:pg16` image + `init.sql` 装 pgvector + volume 持久化 + 本地 `setup_local_pg.sh`。
7. Backup：`pg_dump --format=custom` nightly，与 `~/InnerCircleTrader/HANDOFF/nightly_backup.sh` 集成，7 天保留。
8. Health：`/health` endpoint 含 DB connectivity check；prometheus_client 暴露 `db_connection_pool_size` / `db_query_latency_seconds` / `db_hypertable_chunk_count`。
9. Test：unit 用 SQLite in-memory（普通表 + repo 接口），integration 用 `pytest-postgresql`（PG-specific 行为：JSONB / hypertable / pgvector / 外键 / 唯一约束 / TIMESTAMPTZ）；migration roundtrip `alembic upgrade head` ↔ `alembic downgrade base`。
10. Config：`config/system.yaml storage` 块改成 PG 形态；`.env.example` 加 `POSTGRES_PASSWORD=` / `DATABASE_URL=`（optional override）。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. pgvector 业务表 schema（`ict_concept_embeddings` / `trade_narrative_embeddings`）—— extension 装好但 schema 不 design，等真有 RAG 用例时单独 issue。
2. Replication / failover / 读 replica / WAL streaming —— 单 instance 起步。
3. multi-tenant schema separation —— 单 trader 不需要。
4. `daily_pnl` / `weekly_pnl` 聚合表 —— defer 到 review SOP 起手时（spec §11）。
5. contract entity 持久化（`trading_plan` / `setup_decision` / `trade_candidate` / `risk_decision` / `order_intent` / `trade_review`）—— v0 通过 `audit_log` JSONB 记全 trace，每个 entity 独立 table 等真有跨 session 查询需求再加。
6. cache invalidation hook / cache stampede 锁 / cache pub-sub —— Redis cache 由 `INN-redis` / `llm_provider_contract` §6 治理，不在 storage 范围。
7. Storage layer 业务语义修改（不允许动 contract entity 字段 / 状态）。
8. Broker / live LLM / real order 接入 —— 与本 spec 无关。

### 1.3 不变量

1. **storage 是 cross-cutting infrastructure**，不读 detector 私有结构、不读 `MarketStateSnapshot.timeframe_states` / `structure_map`、不替业务做决策。它只把 contract entity 序列化进表，反序列化回来。
2. **caller transparency**：业务层（`bias_engine` / `setup_engine` / `risk_engine` / ...）通过 repo 接口调用，不感知 PG / TimescaleDB / pgvector / SQL 细节。换 storage 实现不应该让 caller 改业务逻辑。
3. **time field 一律 timezone-aware UTC**。column type 用 `TIMESTAMPTZ`。从 contract entity 到 table 的双向映射不得引入时区漂移。
4. **price field 一律 `Decimal`**。column type 用 `NUMERIC(precision, scale)`，禁止 `FLOAT` / `DOUBLE PRECISION`（精度损失）。
5. **JSONB 是受控字段**：只用于 contract 中已经定义为 dict / 半结构化的字段（如 `QualityFlags` / `audit_log.context` / `MarketStructureEvent.raw_ref`）。不得用 JSONB 把整个 contract entity 整体塞进去（破坏可查询性 + 失去外键约束）。
6. **secret 永远不进 git**。`.env` 在 `.gitignore`；`.env.example` 只放 placeholder；`config/system.yaml` 用 `!env DATABASE_URL` / `!env POSTGRES_PASSWORD` 引环境变量，不写明文。
7. **hypertable 边界明确**：仅 `market_data_candles`（v0）+ 未来 `market_data_ticks`（defer）走 hypertable；OLTP 关系数据走普通 PG 表。混淆两者会导致查询计划分裂。
8. **schema migration 必须可双向**：`alembic upgrade head` 后 `alembic downgrade base` 必须把 schema 回到空（含 hypertable / extensions），否则 production 出问题不可逆。

---

## 2. Schema Design

按 storage class 分三段。所有 column 命名沿用 contract 字段名（snake_case），保留英文。

### 2.1 TimescaleDB hypertables

**`market_data_candles`**（OHLCV 历史 + 实时 closed bar；§2.7 Closed Candle Stream 持久化）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `symbol` | `TEXT` | NOT NULL, part of PK | `Candle.symbol` |
| `timeframe` | `TEXT` | NOT NULL, part of PK | `Candle.timeframe.value` 序列化（`1m` / `5m` / ...） |
| `ts_utc` | `TIMESTAMPTZ` | NOT NULL, part of PK | `Candle.ts_utc`，UTC-aware 开盘时间；hypertable 按此列分区 |
| `open` | `NUMERIC(20, 8)` | NOT NULL | `Candle.open` |
| `high` | `NUMERIC(20, 8)` | NOT NULL | `Candle.high` |
| `low` | `NUMERIC(20, 8)` | NOT NULL | `Candle.low` |
| `close` | `NUMERIC(20, 8)` | NOT NULL | `Candle.close` |
| `volume` | `NUMERIC(20, 8)` | NULL allowed | `Candle.volume`；contract 允许缺失 |
| `source_id` | `TEXT` | NOT NULL | §2.7 `source_id`，e.g. `local_historical_nq_06_26_1m_realdata` |
| `dataset_id` | `TEXT` | NULL allowed | §2.7 `dataset_id`，可缺失 |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() | repo 写入时刻；与 `ts_utc` 区分 |

**主键**：`(symbol, timeframe, ts_utc, source_id)`。hypertable 不允许跨 chunk 唯一约束跨越分区列以外的 column，所以把 `ts_utc` 和 `symbol` / `timeframe` / `source_id` 一起放主键。

**hypertable 转换**（migration 内手动调）：

```sql
SELECT create_hypertable(
    'market_data_candles',
    'ts_utc',
    chunk_time_interval => INTERVAL '7 days',
    if_not_exists => TRUE
);
```

**compression policy**（v0 必装；migration 单独一步）：

```sql
ALTER TABLE market_data_candles SET (
    timescaledb.compress,
    timescaledb.compress_segmentby = 'symbol, timeframe, source_id',
    timescaledb.compress_orderby = 'ts_utc DESC'
);
SELECT add_compression_policy('market_data_candles', INTERVAL '7 days');
```

**retention policy**（v0 必装）：

```sql
SELECT add_retention_policy('market_data_candles', INTERVAL '5 years');
```

**未来 hypertable**（defer，**不在 v0 schema 中创建**）：

- `market_data_ticks`：tick / sub-bar 数据，未来真有 tick stream 时单独 issue + migration。

### 2.2 普通 PG 表（OLTP 关系数据）

**`trade_history`**（每笔 entry / exit `ExecutionReport` 永久存档）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | `ExecutionReport.id` |
| `order_intent_id` | `UUID` | NOT NULL, indexed | `ExecutionReport.order_intent_id` |
| `symbol` | `TEXT` | NOT NULL, indexed | `ExecutionReport.symbol` |
| `side` | `TEXT` | NOT NULL | `buy` / `sell` |
| `intent_phase` | `TEXT` | NOT NULL | `entry` / `exit`；§6.5.2.2 |
| `status` | `TEXT` | NOT NULL | `accepted` / `filled` / `partially_filled` / `cancelled` / `rejected` / `expired` |
| `source` | `TEXT` | NOT NULL | `replay` / `paper_sim` / `broker` |
| `exit_reason` | `TEXT` | NULL allowed | `sl_hit` / `tp1_hit` / `tp2_hit` / `trailing_sl` / `eod_force_close`；仅 `intent_phase="exit"` |
| `triggered_by` | `JSONB` | NULL allowed | `EntityRef`；仅 `intent_phase="exit"` |
| `reported_at` | `TIMESTAMPTZ` | NOT NULL, indexed | UTC-aware |
| `filled_at` | `TIMESTAMPTZ` | NULL allowed | UTC-aware；`status in {filled, partially_filled}` 时必填 |
| `filled_quantity` | `NUMERIC(20, 8)` | NULL allowed |  |
| `avg_fill_price` | `NUMERIC(20, 8)` | NULL allowed |  |
| `fees` | `NUMERIC(20, 8)` | NULL allowed |  |
| `slippage` | `NUMERIC(20, 8)` | NULL allowed |  |
| `rejection_reasons` | `JSONB` | NOT NULL DEFAULT '[]' | `list[str]` |
| `raw_ref` | `JSONB` | NULL allowed | `EntityRef`；adapter-local 证据指针 |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |  |

索引：`(order_intent_id)`, `(symbol, reported_at DESC)`, `(reported_at DESC)`.

**`position_lifecycle`**（`PositionState` 状态机变迁 events）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | event id（每次状态转移一行） |
| `position_state_id` | `UUID` | NOT NULL, indexed | `PositionState.id` |
| `order_intent_id` | `UUID` | NOT NULL, indexed | `PositionState.order_intent_id` |
| `symbol` | `TEXT` | NOT NULL, indexed |  |
| `from_status` | `TEXT` | NULL allowed | 入站状态；首次入站 `planned` 时为 NULL |
| `to_status` | `TEXT` | NOT NULL | 出站状态：`planned` / `submitted` / `open` / `partial` / `closed` / `cancelled` / `invalidated` |
| `event_kind` | `TEXT` | NOT NULL | `entry_filled` / `tp1_hit` / `sl_hit` / `tp2_hit` / `trailing_sl` / `eod_force_close` / `cancelled` / `invalidated` |
| `execution_report_id` | `UUID` | NULL allowed, indexed | 触发本次 transition 的 `ExecutionReport.id`（若有） |
| `realized_pnl_delta` | `NUMERIC(20, 8)` | NULL allowed |  |
| `realized_pnl_running` | `NUMERIC(20, 8)` | NULL allowed | 累计已实现 PnL（含本 event） |
| `transition_at` | `TIMESTAMPTZ` | NOT NULL, indexed | UTC-aware |
| `notes` | `JSONB` | NOT NULL DEFAULT '{}' | 半结构化补充 |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |  |

索引：`(position_state_id, transition_at)`, `(order_intent_id)`, `(symbol, transition_at DESC)`.

**`audit_log`**（每个 stage 决策 trace + JSONB context）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK |  |
| `stage` | `TEXT` | NOT NULL, indexed | `data` / `snapshot` / `narrative` / `plan` / `setup` / `candidate` / `risk` / `order` / `execution` / `position` / `review` |
| `subject_kind` | `TEXT` | NOT NULL | e.g. `setup_decision` / `risk_decision` / `order_intent` / `execution_report` / `position_state` / `trade_review` |
| `subject_id` | `UUID` | NULL allowed, indexed | contract entity id |
| `outcome` | `TEXT` | NOT NULL | `pass` / `fail` / `skip` / `info` |
| `failure_reason` | `TEXT` | NULL allowed | 与 `EntrySetupSmokeSummary.failure_stage` / `flow_rejection_reasons` 对齐 |
| `context` | `JSONB` | NOT NULL DEFAULT '{}' | 半结构化 trace 内容（不放整 entity） |
| `correlation_id` | `UUID` | NULL allowed, indexed | 跨 stage 关联（如 `plan_id` / `snapshot_id`） |
| `recorded_at` | `TIMESTAMPTZ` | NOT NULL, indexed | UTC-aware |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |  |

索引：`(stage, recorded_at DESC)`, `(subject_id)`, `(correlation_id)`.

**`llm_call_log`**（`docs/m2/llm_provider_contract.md` §7 telemetry 持久化；与 Redis cache + log event 协同）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK | log event id |
| `event` | `TEXT` | NOT NULL | `llm.call` / `llm.call_failed` |
| `provider` | `TEXT` | NOT NULL, indexed | §3 provider name registry |
| `model` | `TEXT` | NOT NULL | concrete model id |
| `model_tier` | `TEXT` | NOT NULL | caller intent (`weekly_bias` / `daily_bias` / ...) |
| `tier_short` | `TEXT` | NOT NULL | `opus` / `sonnet` / `haiku` |
| `input_tokens` | `INTEGER` | NULL allowed |  |
| `output_tokens` | `INTEGER` | NULL allowed |  |
| `prompt_cache_hit` | `BOOLEAN` | NULL allowed | Anthropic ephemeral prefix cache |
| `response_cache_hit` | `BOOLEAN` | NOT NULL DEFAULT FALSE | Redis shared response cache |
| `latency_ms` | `INTEGER` | NULL allowed |  |
| `attempt` | `INTEGER` | NOT NULL DEFAULT 1 |  |
| `fallback_index` | `INTEGER` | NOT NULL DEFAULT 0 |  |
| `error_class` | `TEXT` | NULL allowed | `_TransientLLMError` / `LLMClientError` / ... |
| `error_message` | `TEXT` | NULL allowed | 不得含 api key / Redis URL 全文 |
| `correlation_id` | `UUID` | NULL allowed, indexed | 关联 `narrative_id` / `plan_id` |
| `recorded_at` | `TIMESTAMPTZ` | NOT NULL, indexed | UTC-aware |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |  |

索引：`(provider, recorded_at DESC)`, `(model_tier, recorded_at DESC)`, `(correlation_id)`.

**`scheduler_jobstore`**（APScheduler PostgreSQLJobStore tables）：

由 APScheduler 3 `PostgreSQLJobStore` 自动创建（`apscheduler_jobs` 表），**Alembic 不显式管理**该表的 schema。Alembic init migration 仅保证 schema 存在的 PG database 与 user 拥有 CREATE 权限；具体表由 APScheduler 在首次启动时 `metadata.create_all()`。本 spec 不强行接管，避免与 APScheduler 升级冲突；`INN-scheduler` spec 详细化。

**`notification_dlq`**（飞书推送失败 dead letter）：

| column | type | constraint | 说明 |
| --- | --- | --- | --- |
| `id` | `UUID` | PK |  |
| `event_kind` | `TEXT` | NOT NULL, indexed | `setup_armed` / `setup_filled` / `position_sl_hit` / ... |
| `urgency` | `TEXT` | NOT NULL | `critical` / `high` / `medium` / `low` |
| `payload` | `JSONB` | NOT NULL | 原始飞书消息 payload |
| `error_class` | `TEXT` | NULL allowed |  |
| `error_message` | `TEXT` | NULL allowed |  |
| `attempt_count` | `INTEGER` | NOT NULL DEFAULT 0 |  |
| `last_attempted_at` | `TIMESTAMPTZ` | NULL allowed |  |
| `resolved_at` | `TIMESTAMPTZ` | NULL allowed |  |
| `enqueued_at` | `TIMESTAMPTZ` | NOT NULL, indexed |  |
| `inserted_at` | `TIMESTAMPTZ` | NOT NULL DEFAULT now() |  |

索引：`(event_kind, enqueued_at DESC)`, `(resolved_at NULLS FIRST, enqueued_at DESC)`.

### 2.3 pgvector tables（v0 仅装 extension，schema defer）

v0 migration 只执行 `CREATE EXTENSION IF NOT EXISTS vector;`，**不创建任何业务向量表**。

defer 列表（未来 issue 单独 design）：

- `ict_concept_embeddings`：ICT 知识库 doc → vector，for RAG / similarity search。
- `trade_narrative_embeddings`：trade review narrative → vector，for cross-trade similarity。

理由：embedding model 选型（OpenAI `text-embedding-3-small` vs Cohere vs 本地）、向量维度、distance metric (`cosine` / `l2` / `ip`)、IVFFlat / HNSW 索引参数都需要真业务用例驱动；spec-then-implement 比 schema-then-spec 安全。

---

## 3. SQLAlchemy 2 async + asyncpg

### 3.1 Engine / Session factory

`src/ict_trader/storage/db.py` 暴露：

```python
class StorageEngine:
    """Singleton AsyncEngine + async_sessionmaker wrapper."""

    @classmethod
    def from_config(cls, config: StorageConfig) -> StorageEngine: ...

    @property
    def engine(self) -> AsyncEngine: ...

    @property
    def session_factory(self) -> async_sessionmaker[AsyncSession]: ...

    async def healthcheck(self) -> bool: ...

    async def aclose(self) -> None: ...
```

约束：

- engine URL 由 `StorageConfig.database_url` 驱动；asyncpg driver（`postgresql+asyncpg://...`）。
- pool 参数由 yaml 配（`pool_size` / `max_overflow` / `pool_timeout` / `pool_recycle`）。
- `healthcheck()`：`SELECT 1`，timeout 5s；用于 `/health` endpoint。
- `aclose()`：`await engine.dispose()`；service 退出时调用。
- 单例：跨 process 内 `from_config` 多次调用返回同一 instance；测试可显式 `_reset_for_test()`。

### 3.2 Transaction context manager

```python
@asynccontextmanager
async def transactional_session(engine: StorageEngine) -> AsyncIterator[AsyncSession]:
    async with engine.session_factory() as session:
        async with session.begin():
            yield session
```

caller 用法：

```python
async with transactional_session(engine) as session:
    repo = TradeHistoryRepo(session)
    await repo.append(execution_report)
```

`session.begin()` 失败自动 rollback；正常退出 commit。SQLAlchemy 2 默认就是这种 contextual 模式。

### 3.3 Repo pattern

每个 entity / 表一个 repo class。v0 必做 5 个：

```python
class MarketDataCandlesRepo:
    """Hypertable-aware bulk insert + time-range query."""
    def __init__(self, session: AsyncSession): ...
    async def insert_many(self, candles: Sequence[Candle]) -> int: ...
    async def fetch_range(
        self, *, symbol: str, timeframe: Timeframe,
        start: datetime, end: datetime,
        source_id: str | None = None,
    ) -> list[Candle]: ...
    async def latest_ts(self, *, symbol: str, timeframe: Timeframe, source_id: str) -> datetime | None: ...

class TradeHistoryRepo:
    def __init__(self, session: AsyncSession): ...
    async def append(self, report: ExecutionReport) -> None: ...
    async def fetch_by_order_intent(self, order_intent_id: UUID) -> list[ExecutionReport]: ...
    async def fetch_recent(self, *, symbol: str, limit: int = 100) -> list[ExecutionReport]: ...

class PositionLifecycleRepo:
    def __init__(self, session: AsyncSession): ...
    async def append_transition(self, event: PositionLifecycleEvent) -> None: ...
    async def fetch_by_position(self, position_state_id: UUID) -> list[PositionLifecycleEvent]: ...

class AuditLogRepo:
    def __init__(self, session: AsyncSession): ...
    async def append(self, entry: AuditLogEntry) -> None: ...
    async def fetch_by_correlation(self, correlation_id: UUID) -> list[AuditLogEntry]: ...
    async def fetch_by_stage(self, stage: str, *, since: datetime, limit: int = 100) -> list[AuditLogEntry]: ...

class LLMCallLogRepo:
    def __init__(self, session: AsyncSession): ...
    async def append(self, log_event: LLMCallLogEntry) -> None: ...
    async def fetch_by_provider(self, provider: str, *, since: datetime, limit: int = 100) -> list[LLMCallLogEntry]: ...
```

约束：

- repo 不持有 engine；只持有 session。caller 通过 `transactional_session` 注入。
- bulk insert 用 SQLAlchemy 2 `INSERT ... VALUES` batched（≤ 1000 rows / batch），`MarketDataCandlesRepo.insert_many` 优先这条路径；hypertable 友好的批量写。
- 查询返回 contract entity（Pydantic v2 model），不是 ORM row。caller 永远拿 contract entity。

### 3.4 ORM Model layer

`src/ict_trader/storage/models/`：每个表一个 ORM declarative model，与 contract entity **解耦**。

- ORM model 持表 schema 真相；只在 repo 层做 ORM ↔ contract entity mapping。
- contract entity（`Candle` / `ExecutionReport` / ...）来自 `src/ict_trader/core/contracts.py`（M1 既有），**不动**。
- 如果 contract entity 字段 ORM 装不下（如 `MarketStructureEvent.quality_flags` dict 任意 key），ORM 用 JSONB column；mapping 时 dict ↔ JSON。

### 3.5 Hypertable 处理

SQLAlchemy 2 不原生支持 hypertable 概念。spec 锁定：

- ORM model 把 `market_data_candles` 当**普通 PG 表**声明；`__tablename__ = "market_data_candles"` + 普通 column 定义。
- hypertable 转换通过 **Alembic migration 内手写 SQL** 完成（`SELECT create_hypertable(...)`），不通过 SQLAlchemy DDL hook。
- compression policy / retention policy / continuous aggregate 同理：通过 Alembic 手写 SQL。
- `MarketDataCandlesRepo.insert_many` 用普通 SQL `INSERT ON CONFLICT (symbol, timeframe, ts_utc, source_id) DO NOTHING`（duplicate closed bar fail-closed 由 §2.7 contract 在 caller 层处理；repo 层 idempotent insert 防止 retry 写崩）。

### 3.6 pgvector 处理

v0 仅装 extension。defer 业务表 schema。当未来引入 vector 表时：

- 用 `pgvector.sqlalchemy.Vector(dim)` column 类型（pgvector Python wrapper）。
- 索引用 `pgvector` 提供的 `ivfflat` / `hnsw` 算子族；migration 手写。
- distance metric / dim / index 参数走单独 issue + CCR 决议。

---

## 4. Alembic Migration

### 4.1 目录结构

`migrations/`：

```
migrations/
├── env.py                # async-aware
├── script.py.mako
├── alembic.ini
└── versions/
    ├── 20260506_0001_init_extensions_and_schema.py
    ├── 20260506_0002_create_hypertable_market_data_candles.py
    ├── 20260506_0003_add_compression_policy.py
    └── 20260506_0004_add_retention_policy.py
```

### 4.2 env.py

async-aware：

```python
from alembic import context
from sqlalchemy.ext.asyncio import create_async_engine
import asyncio

def run_migrations_online() -> None:
    async def _run() -> None:
        connectable = create_async_engine(config_url, future=True)
        async with connectable.connect() as connection:
            await connection.run_sync(do_migrations)
        await connectable.dispose()
    asyncio.run(_run())
```

`config_url` 从 `DATABASE_URL` env 读，failsafe 到 `config/system.yaml storage.database_url`。

### 4.3 init migration（0001）

```python
def upgrade() -> None:
    op.execute("CREATE EXTENSION IF NOT EXISTS timescaledb;")
    op.execute("CREATE EXTENSION IF NOT EXISTS vector;")

    # 普通 PG 表（trade_history / position_lifecycle / audit_log /
    # llm_call_log / notification_dlq）schema bootstrap
    op.create_table("market_data_candles", ...)
    op.create_table("trade_history", ...)
    op.create_table("position_lifecycle", ...)
    op.create_table("audit_log", ...)
    op.create_table("llm_call_log", ...)
    op.create_table("notification_dlq", ...)
    # scheduler_jobstore 由 APScheduler 启动时自建，不显式声明

def downgrade() -> None:
    op.drop_table("notification_dlq")
    op.drop_table("llm_call_log")
    op.drop_table("audit_log")
    op.drop_table("position_lifecycle")
    op.drop_table("trade_history")
    op.drop_table("market_data_candles")
    op.execute("DROP EXTENSION IF EXISTS vector;")
    op.execute("DROP EXTENSION IF EXISTS timescaledb;")
```

### 4.4 hypertable migration（0002）

```python
def upgrade() -> None:
    op.execute(
        "SELECT create_hypertable("
        "  'market_data_candles', "
        "  'ts_utc', "
        "  chunk_time_interval => INTERVAL '7 days', "
        "  if_not_exists => TRUE"
        ");"
    )

def downgrade() -> None:
    # TimescaleDB 没有 "drop hypertable" 操作；hypertable 是表的属性。
    # downgrade 必须在 0001 downgrade 内 drop_table 已经处理。
    # 本 step downgrade 是 no-op（SQL 安全）。
    pass
```

### 4.5 compression / retention policy migration（0003 / 0004）

```python
# 0003
def upgrade() -> None:
    op.execute(
        "ALTER TABLE market_data_candles SET ("
        "  timescaledb.compress, "
        "  timescaledb.compress_segmentby = 'symbol, timeframe, source_id', "
        "  timescaledb.compress_orderby = 'ts_utc DESC'"
        ");"
    )
    op.execute(
        "SELECT add_compression_policy("
        "  'market_data_candles', "
        "  INTERVAL '7 days', "
        "  if_not_exists => TRUE"
        ");"
    )

def downgrade() -> None:
    op.execute("SELECT remove_compression_policy('market_data_candles', if_exists => TRUE);")
    op.execute("ALTER TABLE market_data_candles SET (timescaledb.compress = false);")

# 0004
def upgrade() -> None:
    op.execute(
        "SELECT add_retention_policy("
        "  'market_data_candles', "
        "  INTERVAL '5 years', "
        "  if_not_exists => TRUE"
        ");"
    )

def downgrade() -> None:
    op.execute("SELECT remove_retention_policy('market_data_candles', if_exists => TRUE);")
```

### 4.6 Migration policy

- 每条 migration 必须 reversible（`downgrade()` 不为空，TimescaleDB hypertable 转换在 0002 是设计性 no-op，因为 0001 drop_table 已处理）。
- 任何修改 contract entity 持久化字段的 migration **必须先有 CCR**。
- migration name 用 `YYYYMMDD_NNNN_<slug>.py` 命名，便于排序。
- 生产环境 migration 永远 `alembic upgrade head` 显式跑，**禁止自动迁移**。Service start 时校验 head revision 一致，不一致 fail-closed。
- migration roundtrip 在 CI 中强制：`alembic upgrade head` ↔ `alembic downgrade base` 双向 OK，schema diff 为空。

---

## 5. Docker Compose

### 5.1 docker/postgres-compose.yaml

```yaml
services:
  postgres:
    image: timescale/timescaledb-ha:pg16
    container_name: ict-trader-pg
    environment:
      POSTGRES_DB: ict_trader
      POSTGRES_USER: ict_trader
      POSTGRES_PASSWORD: ${POSTGRES_PASSWORD}
      TZ: UTC
    ports:
      - "5432:5432"
    volumes:
      - "pg-data:/var/lib/postgresql/data"
      - "./init.sql:/docker-entrypoint-initdb.d/init.sql:ro"
    restart: unless-stopped
    healthcheck:
      test: ["CMD-SHELL", "pg_isready -U ict_trader -d ict_trader"]
      interval: 10s
      timeout: 5s
      retries: 5
volumes:
  pg-data:
```

### 5.2 docker/init.sql

```sql
-- timescaledb-ha:pg16 自带 timescaledb extension；显式 enable 防 image 漂移
CREATE EXTENSION IF NOT EXISTS timescaledb;
-- pgvector 不在 timescaledb-ha image 默认装，init.sql 显式装
CREATE EXTENSION IF NOT EXISTS vector;
```

注：`timescale/timescaledb-ha:pg16` image 当前确实自带 pgvector（HA image 与社区基础镜像不同），`init.sql` 显式装一次是 idempotent 的安全网，防止后续切到非 HA image 时 silent break。

### 5.3 scripts/setup_local_pg.sh

```bash
#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE/.."

# 1. ensure POSTGRES_PASSWORD is set
if [ -z "${POSTGRES_PASSWORD:-}" ]; then
    echo "error: POSTGRES_PASSWORD env var is required" >&2
    exit 1
fi

# 2. start docker compose
docker compose -f docker/postgres-compose.yaml up -d

# 3. wait for healthcheck
until docker compose -f docker/postgres-compose.yaml ps postgres \
        --format json | grep -q '"Health":"healthy"'; do
    sleep 1
done

# 4. run alembic migrations
DATABASE_URL="postgresql+asyncpg://ict_trader:${POSTGRES_PASSWORD}@localhost:5432/ict_trader" \
    alembic upgrade head

# 5. smoke check: extensions + hypertable
docker compose -f docker/postgres-compose.yaml exec -T postgres \
    psql -U ict_trader -d ict_trader -c \
    "SELECT extname FROM pg_extension WHERE extname IN ('timescaledb', 'vector');"
docker compose -f docker/postgres-compose.yaml exec -T postgres \
    psql -U ict_trader -d ict_trader -c \
    "SELECT hypertable_name FROM timescaledb_information.hypertables;"

echo "setup_local_pg: OK"
```

退出码：

- `0`：extension `timescaledb` + `vector` 都 present，且 `market_data_candles` 在 hypertable list。
- `1`：上述任意一条不满足，shell 通过 `set -e` 直接 fail；脚本不能"通过"。

---

## 6. Backup

### 6.1 scripts/db_backup.sh

```bash
#!/usr/bin/env bash
# Nightly PG full backup via pg_dump --format=custom.
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
ROOT="$(cd "$HERE/.." && pwd)"
TS="$(date +%Y%m%d_%H%M%S)"

if [ -z "${POSTGRES_PASSWORD:-}" ]; then
    echo "error: POSTGRES_PASSWORD env var is required" >&2
    exit 1
fi
BACKUP_DIR="${PG_BACKUP_DIR:-$ROOT/data/pg_backups}"
mkdir -p "$BACKUP_DIR"

DEST="$BACKUP_DIR/ict_trader_${TS}.dump"

PGPASSWORD="$POSTGRES_PASSWORD" pg_dump \
    --host=localhost \
    --port=5432 \
    --username=ict_trader \
    --dbname=ict_trader \
    --format=custom \
    --compress=9 \
    --no-owner \
    --no-privileges \
    --file="$DEST"

# Retention: 7 days
find "$BACKUP_DIR" -maxdepth 1 -name 'ict_trader_*.dump' -mtime +7 -delete

echo "backed up: $DEST"
```

### 6.2 与 nightly_backup.sh 集成

`~/InnerCircleTrader/HANDOFF/nightly_backup.sh`（现有 cron `17 3 * * *` Asia/Shanghai）只做 repo + Feishu credentials 的 tarball；不接 PG。本 spec 锁定：

- `scripts/db_backup.sh` 由独立 cron entry 触发：`07 3 * * *`（Asia/Shanghai），早 nightly tarball 10 分钟，避免与 tarball IO 冲突。
- nightly_backup.sh 的 tarball **不包括** `data/pg_backups/`（已有 `--exclude='*/data'` 覆盖）；PG dump 独立保存到 `$PG_BACKUP_DIR`。
- 用户机 cron 设置由 `INN-EXEC` 写到 runbook（不写到 nightly_backup.sh 内部，保持职责边界）。

### 6.3 Restore SOP

```bash
PGPASSWORD="$POSTGRES_PASSWORD" pg_restore \
    --host=localhost \
    --port=5432 \
    --username=ict_trader \
    --dbname=ict_trader \
    --clean \
    --if-exists \
    --no-owner \
    --no-privileges \
    --jobs=4 \
    /path/to/ict_trader_YYYYMMDD_HHMMSS.dump
```

restore 后必须再跑 `alembic current` 校验 head revision 与 dump 时一致。

---

## 7. Test 策略

### 7.1 Unit test：SQLite in-memory（速度优先）

适用范围：

- ORM model 字段定义 / Pydantic ↔ ORM mapping。
- repo 接口：CRUD 行为、查询过滤、bulk insert。
- 普通 PG 表的业务逻辑（`trade_history` / `position_lifecycle` / `audit_log` / `llm_call_log` / `notification_dlq`）。

不适用范围（**unit test 跳过 / skip**）：

- `market_data_candles` hypertable 行为（SQLite 没有 hypertable 概念）。
- JSONB 索引性能（SQLite JSON1 不等价 PG JSONB）。
- TIMESTAMPTZ 行为（SQLite 没有原生时区类型）。
- pgvector 行为。

测试文件：`tests/unit/storage/test_<repo_name>.py`。

### 7.2 Integration test：pytest-postgresql ephemeral PG

适用范围：

- migration roundtrip：`alembic upgrade head` ↔ `alembic downgrade base` 双向 OK。
- TimescaleDB hypertable smoke：`market_data_candles` 经 0002 后 `timescaledb_information.hypertables` 含该表；compression policy / retention policy 经 0003 / 0004 后 `timescaledb_information.compression_settings` / `_timescaledb_internal.policy_chunk` 可查。
- pgvector extension 装载：`SELECT extname FROM pg_extension WHERE extname='vector'` 命中。
- JSONB 字段 round-trip：`triggered_by` / `raw_ref` / `quality_flags` / `audit_log.context` 序列化反序列化。
- TIMESTAMPTZ：`reported_at` / `filled_at` / `transition_at` 写入与读取保持 UTC-aware。
- 外键约束 / 唯一约束 / `INSERT ON CONFLICT DO NOTHING` 行为。
- repo 在真 PG 下的 query plan（不强制 EXPLAIN，但 query 必须返回正确结果）。

测试文件：`tests/integration/storage/test_<scenario>.py`，`@pytest.fixture` 用 `pytest-postgresql` 起 ephemeral PG。注意 ephemeral PG 不一定带 TimescaleDB，所以 hypertable smoke 需要在 CI / 本地 docker 起 `timescale/timescaledb-ha:pg16` 跑（hypertable 测试用 marker 标记 `@pytest.mark.requires_timescaledb`，按 env var `TIMESCALEDB_AVAILABLE=1` 启用）。

### 7.3 Migration roundtrip test

`tests/integration/storage/test_migration_roundtrip.py`：

- 启 ephemeral PG（含 TimescaleDB extension，docker fixture）。
- `alembic upgrade head`：所有表 + extensions + hypertable + policies 创建。
- 抓 schema dump（`pg_dump --schema-only`）做 baseline。
- `alembic downgrade base`：所有表 + extensions drop。
- `alembic upgrade head` 再次：重新跑 init。
- 抓第二次 schema dump。
- assert 两次 dump 一致（除 random version id / OID）。

### 7.4 Test extras / 依赖

`pyproject.toml`：

- `dev` extra 加：`pytest-postgresql>=6.0`、`asyncpg>=0.29`、`sqlalchemy>=2.0`、`alembic>=1.13`、`pgvector>=0.2`（Python wrapper）。
- 现有 `redis>=5.0` / `apscheduler>=3.10` / `aiosqlite>=0.20` 保留。`aiosqlite` 是 unit test SQLite in-memory backend；与生产 PG 解耦。

---

## 8. Health Check

### 8.1 /health endpoint

`src/ict_trader/api/server.py`（`INN-cli-api` spec scope，但本 spec 锁定字段）：

```jsonc
GET /health
200 OK
{
  "status": "healthy",
  "database": {
    "reachable": true,
    "extensions": {
      "timescaledb": true,
      "vector": true
    },
    "alembic_head_match": true,
    "latency_ms": 4
  },
  "cache": { ... },          // INN-redis spec
  "scheduler": { ... }       // INN-scheduler spec
}
```

storage 段约束：

- `reachable`：`SELECT 1` 成功。
- `extensions`：`SELECT extname FROM pg_extension WHERE extname IN ('timescaledb', 'vector')` 返回集。
- `alembic_head_match`：service 启动时校验的 alembic head revision 与 DB 当前 revision 一致。
- `latency_ms`：本次 healthcheck SELECT 1 wall clock。

任意一项 false → `status: "degraded"` HTTP 200（degrade 不 fail，service 仍跑），`alembic_head_match=false` 时额外 emit log warning。

### 8.2 prometheus_client metrics

`src/ict_trader/storage/metrics.py`：

| metric | type | label | 说明 |
| --- | --- | --- | --- |
| `db_connection_pool_size` | Gauge | `state ∈ {checked_in, checked_out, overflow}` | SQLAlchemy AsyncEngine pool stats |
| `db_query_latency_seconds` | Histogram | `repo, operation` | repo method wall clock |
| `db_hypertable_chunk_count` | Gauge | `hypertable` | TimescaleDB chunk 数（按需 scrape）|
| `db_alembic_revision_info` | Gauge | `revision` | 1 if matches code-side head, 0 otherwise |

emit 责任：

- pool stats / latency：repo method 装饰器或 SQLAlchemy event listener，每次 query 记 histogram。
- chunk_count：scheduler 起一个 30 min interval job 查 `SELECT hypertable_name, COUNT(*) FROM timescaledb_information.chunks GROUP BY hypertable_name` 并 emit。
- alembic_revision_info：service 启动时 set，永不变（service lifecycle 内 immutable）。

---

## 9. Config

### 9.1 config/system.yaml storage 块

旧 shape（v0 SQLite，待迁移）：

```yaml
storage:
  type: sqlite
  path: !env SQLITE_PATH
```

新 shape（本 spec 锁定）：

```yaml
storage:
  type: postgresql
  host: localhost
  port: 5432
  database: ict_trader
  user: ict_trader
  password: !env POSTGRES_PASSWORD
  database_url: !env DATABASE_URL    # optional override; 当 set 时优先于上述 host/port/db/user/password 拼装
  pool:
    pool_size: 5
    max_overflow: 10
    pool_timeout: 30                 # seconds
    pool_recycle: 1800               # seconds; 30 分钟回收 idle connection
  alembic:
    head_revision_required: true     # service 启动时校验
```

`StorageConfig` Pydantic v2 类（`src/ict_trader/storage/config.py`）：

- `extra="forbid"`，防 yaml 多写字段。
- `database_url` 优先级高于 `host/port/database/user/password`；当未提供时由 spec 锁定的拼装规则生成 `postgresql+asyncpg://user:password@host:port/database`。
- `password` 字段必须从 env 读，不允许 yaml 明文（Pydantic validator 检查 `!env` 标记 / env-only 来源）。

### 9.2 .env.example 新增

```env
# PostgreSQL
POSTGRES_PASSWORD=
# Optional: full DATABASE_URL override (e.g. cloud Postgres)
DATABASE_URL=
PG_BACKUP_DIR=
```

旧 `SQLITE_PATH=./data/trades.db` 行**保留**（现有依赖 `aiosqlite` 的 unit test backend 仍可能用），但加注释说明仅 unit test 用，不进生产 path。INN-EXEC 决定是否在本批次删 `SQLITE_PATH`（删除是 ops-facing change，建议保留观察一批）。

### 9.3 不变量

- `password` / `DATABASE_URL` 永远不进 git；`.gitignore` 必须 cover `.env`。
- `config/system.yaml` 文本中**不出现** PG 密码 / connection string 全文；所有 secret 通过 `!env` 引用。
- log / `LLMResponse` / `ExecutionReport` / `AuditLogEntry` 不得回显 PG password / DATABASE_URL 全文。
- INN-EXEC PR 必须确认 `.gitignore` 仍 cover `.env`，且 PR diff 不含真实 password。

---

## 10. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 4 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确，便于并行 / 串行 dispatch。

### 10.1 INN-EXEC-A1 [FLOW] PG schema + extensions + hypertable + Alembic init migration + docker image setup

Owner: `ict-trading-flow`

写域：

- `migrations/` 目录（Alembic env.py + alembic.ini + 4 个 init migration 文件）
- `src/ict_trader/storage/__init__.py`（新建空 package）
- `src/ict_trader/storage/db.py`（StorageEngine + transactional_session）
- `src/ict_trader/storage/config.py`（StorageConfig Pydantic）
- `src/ict_trader/storage/models/`（ORM declarative model 6 个：market_data_candles + trade_history + position_lifecycle + audit_log + llm_call_log + notification_dlq）
- `docker/postgres-compose.yaml`
- `docker/init.sql`
- `pyproject.toml`（加 `asyncpg` / `sqlalchemy>=2.0` / `alembic>=1.13` / `pgvector` / `pytest-postgresql` 进 dev extra）
- `tests/unit/storage/test_models.py`（ORM model 字段 sanity）
- `tests/integration/storage/test_migration_roundtrip.py`
- `tests/integration/storage/test_extensions_present.py`（timescaledb + vector）
- `tests/integration/storage/test_hypertable_created.py`

不动：

- `src/ict_trader/` 业务模块（detector / setup / risk / order / execution / position / review / bias / planning）
- `docs/m1/contracts.md`
- `config/system.yaml`（A3 改）
- 真实 `.env`

验收：

- `alembic upgrade head` 在 docker 起的 PG 上成功，extensions + 6 表 + hypertable + policies 全装。
- `alembic downgrade base` 把 schema 回到空（含 policies remove + hypertable underlying table drop）。
- `alembic upgrade head` 再次执行通过（idempotent）。
- migration roundtrip test 在 CI（含 docker timescaledb-ha image）通过。

### 10.2 INN-EXEC-A2 [FLOW] Repo classes（v0 必做 5 个）

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/storage/repositories/__init__.py`
- `src/ict_trader/storage/repositories/market_data_candles.py`
- `src/ict_trader/storage/repositories/trade_history.py`
- `src/ict_trader/storage/repositories/position_lifecycle.py`
- `src/ict_trader/storage/repositories/audit_log.py`
- `src/ict_trader/storage/repositories/llm_call_log.py`
- `src/ict_trader/storage/types.py`（`PositionLifecycleEvent` / `AuditLogEntry` / `LLMCallLogEntry` Pydantic 类，**仅 storage layer 内部用**，不暴露给 contract）
- `tests/unit/storage/test_<repo>.py`（5 个，SQLite in-memory + ORM mapping + CRUD）
- `tests/integration/storage/test_<repo>_pg.py`（5 个，pytest-postgresql + JSONB / TIMESTAMPTZ / 外键 / `INSERT ON CONFLICT` 行为）

不动：

- A1 写域以外的 storage 文件（A1 完成后 A2 才启动）
- 业务模块（不动 caller；caller 接入是后续 issue）
- `config/system.yaml`

依赖：A1 review/merge 后启动。

验收：

- `pytest tests/unit/storage/` 全 pass。
- `pytest tests/integration/storage/test_*_pg.py` 在 docker PG 上全 pass。
- `MarketDataCandlesRepo.insert_many(candles)` bulk insert 1000 rows 在本地 docker PG < 200ms（hypertable 友好的 insert path 验证）。
- `TradeHistoryRepo.append(report)` 双 phase（entry + exit）round-trip OK，含 `triggered_by` JSONB。
- `LLMCallLogRepo.append(...)` 不写 api key 全文；测试断言 `error_message` 字段做 redaction。

### 10.3 INN-EXEC-A3 [FLOW] Docker compose + scripts + config

Owner: `ict-trading-flow`

写域：

- `scripts/setup_local_pg.sh`
- `scripts/db_backup.sh`
- `config/system.yaml`（storage 块迁移到 §9.1 新 shape）
- `.env.example`（新增 §9.2 字段）
- `src/ict_trader/storage/health.py`（healthcheck helper + alembic head check）
- `src/ict_trader/storage/metrics.py`（prometheus_client metric definitions）
- `tests/unit/storage/test_config.py`（StorageConfig load / validation）
- `tests/unit/storage/test_health.py`（健康检查 mock PG）

不动：

- 业务模块
- 真实 `.env`
- `~/InnerCircleTrader/HANDOFF/nightly_backup.sh`（本 spec §6.2 锁定，PG backup 走独立 cron entry，不动 nightly_backup.sh）
- `src/ict_trader/api/`（cli/api 整体属 INN-cli-api scope；本 issue 只提供 healthcheck helper，不实现 endpoint）

依赖：A1 + A2 review/merge 后启动。

验收：

- 干净环境跑 `bash scripts/setup_local_pg.sh` 直接起 PG + 跑完 migration + smoke check pass。
- `bash scripts/db_backup.sh` 产生 `.dump` 文件，`pg_restore --list` 解析 OK。
- `StorageConfig.from_yaml('config/system.yaml')` 在新 shape 下 load 成功；旧 shape `type: sqlite` load fail 并报清晰错误（不允许 silent fallback）。
- `aiosqlite` 仍在 dev extra 中，unit test 仍可跑（unit test 用 SQLite in-memory backend）。

### 10.4 INN-EXEC-A4 [QA] Storage integration acceptance + migration roundtrip + hypertable smoke

Owner: `ict-qa-replay`

写域：

- `tests/acceptance/test_storage_smoke.py`（端到端：起 docker PG → migration → 写一笔 entry + exit ExecutionReport + AuditLog + LLMCallLog → 读回 → 校验字段）
- `docs/m2/runbook_storage.md`（本地起 PG 步骤 / migration / backup / restore / 故障排查）
- 不动 src 代码（read-only QA）

不动：

- A1 / A2 / A3 写域
- 业务模块
- contract 文档

依赖：A1 + A2 + A3 review/merge 后启动。

验收：

- `pytest tests/acceptance/test_storage_smoke.py` 在 docker PG 上 pass。
- runbook 包含：
  - 干净机起 PG 的 step-by-step。
  - migration upgrade / downgrade SOP。
  - backup / restore SOP。
  - 常见故障（timescaledb extension load 失败 / pgvector 缺失 / pool exhaustion / alembic head mismatch）排查指南。
- 不引入新 contract / 不改业务语义。

### 10.5 依赖偏序总览

```
INN-EXEC-A1 (schema + extensions + hypertable + alembic init + docker)
      ↓
INN-EXEC-A2 (repo classes for 5 v0 entities)
      ↓
INN-EXEC-A3 (docker compose + setup/backup scripts + config + health + metrics)
      ↓
INN-EXEC-A4 (QA acceptance + runbook)
```

A1 单独串行；A2 / A3 内部各自原子，但 A2 必须先于 A3（A3 healthcheck 要 import StorageEngine）；A4 最后收口。

---

## 11. 已知未决项（out-of-scope, defer to future issue）

1. **pgvector 业务表 schema**（`ict_concept_embeddings` / `trade_narrative_embeddings`）：需 embedding model 选型 + vector dim + distance metric + 索引参数 design；defer 到真有 RAG / similarity search 用例时单独 issue + CCR。
2. **`daily_pnl` / `weekly_pnl` 聚合表**：当 review SOP（Phase 5+）起手时单独 issue。可选实现是 TimescaleDB continuous aggregate（`CREATE MATERIALIZED VIEW ... WITH (timescaledb.continuous)`），但需要先有 `trade_history` 实际数据形态稳定。
3. **contract entity 个体持久化表**（`trading_plan` / `setup_decision` / `trade_candidate` / `risk_decision` / `order_intent` / `trade_review`）：v0 通过 `audit_log.context` JSONB 记录全 trace 已能溯源；个体 table 的查询需求出现时再加（避免 schema 早绑定）。新增表必须通过 CCR 决议 ORM column 与 contract 字段映射规则。
4. **read replica / failover / WAL streaming / multi-zone**：单 instance 起步；future cloud / production hardening issue。
5. **multi-tenant schema separation / row-level security**：单 trader 不需要。
6. **continuous aggregate / materialized view**：v0 不引；review SOP 起手时一并设计。
7. **partitioning / chunk reorder / 自定义压缩调优**：当历史数据规模真实超过 5M bars 且查询性能不达标时 single issue。
8. **PostgreSQL extension hardening**（`pg_stat_statements` / `pg_buffercache` / `pg_cron`）：observability 拓展批次再加（与 Q8 prometheus_client / Grafana 同批）。
9. **cache invalidation hook / cache stampede / pub-sub / queue**：Redis cache 由 `INN-redis` / `llm_provider_contract` §6 治理，不在 storage 范围。
10. **broker / live LLM / real-order persistence**：与现有 paper-sim / fake-broker boundary 解耦；任何真实 broker confirmation 落库必须先走 CCR 扩 `trade_history.source` 取值集合。
11. **encryption at rest / TLS in transit**：单机 dev 不必装；cloud 部署时 single issue（PG SSL + filesystem-level encryption）。
12. **Alembic auto-generate**：v0 禁用；所有 migration 手写避免 SQLAlchemy / TimescaleDB DDL 语义分裂。
