# M2 Redis Layer Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 Redis 7+ via redis-py async 方向)
- Dispatched by: Main Session Claude
- Source: `docs/m2/production_tech_stack.md` v3 §2.2（commit `35cbedd`）；`docs/m2/llm_provider_contract.md` v0.1 §6（PR #65 merged at `4816f3e`）；`docs/m2/storage_layer_contract.md` v0（PR #72 merged at `05d4f2f`）
- Investigation baseline: `05d4f2f Draft storage layer spec for M2 INN-127 (#72)`
- Current task time: 2026-05-06 01:05:46 CST / `2026-05-06T01:05:46+08:00`
- Status: Draft v0 for `INN-130`. spec-only；INN-EXEC 实施由 Main Session Claude 创建并指派 `ict-trading-flow`.

Revision history:

- v0 (2026-05-06 01:05 CST)：初版 spec。production_tech_stack v3 §2.2 锁定 Redis 7+ via redis-py async 方向后，本 spec 落地三类用途（Cache + Queue + Pub-Sub）的跨 context contract、`RedisClient` 单例 + 连接池 + healthcheck、fail-open / circuit breaker / 退避策略、namespace 锁定（`cache:` / `queue:` / `events:`）、`fakeredis>=2.20` 单测 + 真 Redis docker integration 双层测试矩阵、`docker/redis-compose.yaml`（`redis:7-alpine`）独立 service。INN-EXEC 切分 4 sub-issue（R1 RedisClient + RedisCache + docker / R2 RedisQueue + DLQ / R3 RedisPubSub / R4 QA acceptance + chaos test + Prometheus health metric）。

---

本文是 Redis-backed cache / queue / pub-sub 跨 context contract。它定义 `src/ict_trader/cache/` 与 `src/ict_trader/queue/` 必须暴露给 `adapters/llm` / `notification` / `scheduler` / `bias_engine` / 后续 review / orderflow engine 的 Protocol、连接管理、namespace 约定、fail-open 行为、telemetry 与配置边界。本文不替代 `docs/m1/contracts.md`（M1 domain contracts），不替代 `config/system.yaml`（运行配置），不替代 `docs/m2/llm_provider_contract.md` §6（LLM-side cache 接入契约 — 本 spec 是其底座基础设施，namespace `cache:llm:` 的 owner 仍是 LLM provider contract）。

Redis 是 cross-cutting infrastructure，**不属业务语义**。本 spec 只锁三类用途的形态、namespace 边界、fail-open invariant 与连接生命周期，绝不修改 `docs/m1/contracts.md` 中任何 entity 字段、状态、不变量。任何 contract 字段 / 状态变更必须先走 CCR；任何 LLM cache 接口形状变更走 `llm_provider_contract.md` 的 CCR 流程。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. `redis>=5.0` (`redis.asyncio`) 单 instance + 单连接池 + 单 namespace 体系。
2. `RedisClient` 单例 wrapper：`from_config()` / `client` property / `healthcheck()` / `aclose()`；连接池由 `redis.asyncio.ConnectionPool` 管理。
3. **Cache layer** (`src/ict_trader/cache/`)：
   - `RedisCache` 实现 `LLMCacheLike` Protocol（per `llm_provider_contract.md` v0.1 §6.3）；
   - 通用 `get` / `setex` / `delete`，namespace 校验（`cache:*` 唯一前缀），JSON 编解码；
   - fail-open：Redis down → 返回 `None` (cache miss) + warning log，不抛异常。
4. **Queue layer** (`src/ict_trader/queue/`)：
   - `RedisQueue` 提供 `push` / `pop_blocking` / `dlq_push`；
   - DLQ 在 Redis 侧仅作为短期缓冲，**最终持久化到 PostgreSQL `notification_dlq` 表**（per `storage_layer_contract.md` §2.2）；
   - 失败 N 次（默认 3 次）后写 DLQ + 触发 alert 事件。
5. **Pub-Sub layer** (`src/ict_trader/queue/`)：
   - `RedisPubSub` 提供 `publish(channel, message)` / `subscribe(channel)`（async generator）；
   - channel 命名空间 `events:{domain}:{type}`。
6. **Failure modes**：fail-open（cache）/ fail-closed-with-retry（queue push）/ skip-and-warn（pubsub publish）；exponential backoff + circuit breaker（连续 N 次失败开 60s）。
7. **Health**：`RedisClient.healthcheck()` `PING`，timeout 1s；prometheus_client metric `redis_health` / `redis_command_latency_seconds` / `redis_circuit_state`。
8. **Config**：`config/system.yaml redis` 块扩展（pool / timeout / circuit），`.env.example` 锁 `REDIS_URL=redis://localhost:6379/0`。
9. **Docker**：`docker/redis-compose.yaml` `redis:7-alpine` 独立 service（与 `docker/postgres-compose.yaml` 同 dir 平级）+ `scripts/setup_local_redis.sh`。
10. **Test**：`fakeredis>=2.20` async backend 覆盖 unit；docker `redis:7-alpine` 覆盖 integration；chaos test 模拟 Redis crash mid-operation 验证 fail-open。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **Redis Sentinel / Cluster / 主从复制 / 故障转移**：单 instance Docker 起步；future cloud / production hardening single issue（CCR 触发条件之一）。
2. **Redis Streams API**（XADD / XREAD / consumer group / replay）：list-based queue + pubsub 已能 cover v0 用途；Streams 留给未来 event sourcing / replay 需求。
3. **持久化 / RDB / AOF 调优**：v0 用 `redis:7-alpine` 默认（RDB snapshot every 60s if 1+ change），不在 spec 锁定 fsync 频率；DLQ 最终落 PG 是真实持久化兜底。
4. **TLS / 密码认证**：单机 dev 不必装；cloud 部署时 single issue（Redis ACL / TLS in transit）。
5. **多 DB / database 索引切分**：`redis-cli SELECT N` 不用；用 namespace 前缀（`cache:` / `queue:` / `events:`）做逻辑隔离，多 DB 与 Cluster 不兼容是公认 anti-pattern。
6. **Redis-side rate limiter / leaky bucket**（如 LLM RPM / TPM 限流）：留给 LLM Gateway hardening spec（per `llm_provider_contract.md` §11.1 deferred）。
7. **Cache invalidation hook / cache stampede 锁 / `prompt_version` 分段**：与 `llm_provider_contract.md` §6.6 一致 defer；v0 不做。
8. **Lua script atomic op / Redis transaction (MULTI/EXEC)**：v0 不引；如果未来 queue / DLQ 需要原子 pop+ack，单独 issue 引入。
9. **Pub-Sub persistence / replay**：Pub-Sub fire-and-forget 是 Redis 默认语义；订阅者断线丢消息是已知特性；不补 buffer。需要持久化的 event 走 queue 而非 pubsub。
10. **业务模块改写**：本 spec 不动 `bias_engine` / `setup_engine` / `risk_engine` / `order_engine` / `execution_engine` / `trade_manager` / `notification` 业务逻辑；只暴露 infrastructure 接口。`adapters/llm/redis_cache.py` 由 INN-124（DeepSeek 实施）写，本 spec 只锁 `RedisCache` 通用底座。

### 1.3 不变量

1. **Redis 是 cross-cutting infrastructure**，不读 detector 私有结构、不替业务做决策。它只做 KV / list / pubsub 三类原子语义；业务语义由 caller 负责。
2. **Caller transparency**：业务层通过 Protocol 接口调用，不感知 redis-py SDK / SDK 异常类 / SDK 重试 metadata。换 Redis 实现（如未来切 KeyDB / Dragonfly）不应让 caller 改业务逻辑。
3. **Namespace 锁定**：所有 Redis key / channel 必须落在以下三个顶层前缀之一，**禁止裸 key**：
   - `cache:*`（cache layer 专属；子前缀 `cache:llm:` 由 LLM provider contract 拥有，其他 caller 起 `cache:other:{namespace}:{key}`）
   - `queue:*`（queue layer 专属；DLQ 走 `queue:{name}:dlq`）
   - `events:*`（pubsub channel 专属；命名 `events:{domain}:{type}`）
   - 任何新增顶层前缀必须 CCR。
4. **Time field 一律 timezone-aware UTC**：DLQ payload 内时间字段、telemetry log 时间字段不允许 naive datetime；序列化用 ISO 8601 with `Z` / `+00:00`。
5. **JSON encoding 统一**：所有 value（cache value / queue payload / pubsub message）以 UTF-8 JSON 序列化；caller 传入 dict / Pydantic model（用 `model_dump_json()`），不允许 transport 层吃 raw bytes。例外仅 LLM cache `RedisCache.setex(key, ttl, value: str)`，其中 `value` 由 `LLMResponse.model_dump_json()` 已经 JSON-encoded（per LLM contract §6.2 锁定）。
6. **Fail-open is bounded**：cache layer 默认 fail-open（degrade to miss）；queue layer push 失败必须 return `False` 让 caller 决定 retry / DLQ；pubsub publish 失败 warn-and-skip；**禁止** transport 吞异常假装成功（与 `llm_provider_contract.md` §1.4 一致）。
7. **Secret 永远不进 git**：`REDIS_URL` 在 `.env`；`.env.example` 只放 placeholder；`config/system.yaml` 用 `!env REDIS_URL` 引环境变量，不写明文。
8. **No business persistence in Redis**：trade_history / position_lifecycle / audit_log / llm_call_log / `notification_dlq` 最终持久化在 PostgreSQL（per `storage_layer_contract.md` §2.2）。Redis 只承担 ephemeral cache / queue 短期缓冲 / pubsub fan-out；进程重启 / Redis instance 崩 / volume 损坏不应造成审计或资金口径丢失。

---

## 2. Connection Management

### 2.1 RedisClient

`src/ict_trader/cache/redis_client.py` 暴露：

```python
class RedisClient:
    """Singleton wrapper around redis.asyncio.Redis with pool + healthcheck."""

    @classmethod
    def from_config(cls, config: RedisConfig) -> RedisClient: ...

    @property
    def client(self) -> redis.asyncio.Redis: ...

    async def healthcheck(self) -> bool: ...

    async def aclose(self) -> None: ...

    @classmethod
    def _reset_for_test(cls) -> None: ...
```

约束：

- 内部用 `redis.asyncio.ConnectionPool.from_url(url, max_connections=pool_size, ...)` 构造池；`Redis(connection_pool=pool, ...)` 拿 client。
- `from_config()` 进程内单例（cache）；`_reset_for_test()` 仅供测试 fixture 显式重置（避免跨测试污染）。
- `healthcheck()`：`await client.ping()`，timeout `socket_timeout`（默认 1s）；返回 `bool`。供 `/health` endpoint 与 `redis_health` Gauge 使用。
- `aclose()`：`await client.aclose()` + `await pool.disconnect()`；service 退出 / signal handler 调用。

### 2.2 Pool 参数

由 `RedisConfig` 驱动（§9.1）：

| 字段 | 默认 | 说明 |
| --- | --- | --- |
| `url` | `redis://localhost:6379/0` | 走 `!env REDIS_URL` |
| `pool_size` | `10` | `max_connections` |
| `socket_timeout_seconds` | `1.0` | 单 command 超时 |
| `socket_connect_timeout_seconds` | `2.0` | TCP connect 超时 |
| `health_check_interval_seconds` | `30` | redis-py client `health_check_interval` |
| `key_prefix` | `ict_trader:` | （legacy 字段，**v0 deprecated**；本 spec namespace 由 §1.3 cache:/queue:/events: 控制，**不**再额外加 `ict_trader:` 前缀，避免双层 namespace 让运维 grep 难度变高） |
| `decode_responses` | `False` | 保留 bytes，namespace / encoding 在 layer wrapper 内做（LLM cache 已锁 JSON str，wrapper 自行 `decode("utf-8")`） |

**关于 `key_prefix` deprecation**：现有 `config/system.yaml` 有 `redis.key_prefix: "ict_trader:"`，但实际无 caller 使用（grep `key_prefix` 全 src 0 命中）。本 spec 锁定 namespace 用三大顶层前缀（`cache:` / `queue:` / `events:`），不再用 `ict_trader:` 包裹一层。INN-EXEC-R1 在迁移 yaml 时**移除** `key_prefix` 字段并在 `RedisConfig` 标注为 forbidden（`extra="forbid"` 防止误配）。如果未来真有多 instance 共享同 Redis 的需求，重新引入按 CCR 处理。

### 2.3 try_or_warn 装饰器

为统一 fail-open 行为，`src/ict_trader/cache/_resilience.py` 提供：

```python
def try_or_warn(
    *,
    operation: str,            # e.g. "cache.get" / "queue.push" / "pubsub.publish"
    on_failure: Literal["return_none", "return_false", "raise"] = "return_none",
    log_level: Literal["warning", "error"] = "warning",
) -> Callable[[F], F]:
    """Decorator: catch redis.RedisError + asyncio.TimeoutError, log, fall through.

    on_failure 行为：
    - return_none：吞异常返回 None（cache.get / pubsub.publish 用）
    - return_false：吞异常返回 False（queue.push 用，让 caller 决定 retry / DLQ）
    - raise：不吞，原样抛（healthcheck 用）
    """
```

应用规则：

- `RedisCache.get` / `RedisCache.setex` / `RedisCache.delete`：`return_none`（cache 默认 fail-open）。
- `RedisQueue.push`：`return_false`（caller 决定 retry / 直接走 DLQ）。
- `RedisQueue.pop_blocking`：`return_none`（pop 失败等价"空 / 超时"）。
- `RedisPubSub.publish`：`return_none`（fire-and-forget 默认 fail-open）。
- `RedisClient.healthcheck`：内部 catch 自己实现 + 返回 `False`（不走装饰器，需要明确 bool 语义）。

### 2.4 Sentinel / Cluster（v0 deferred）

v0 spec 锁定单 instance；`RedisConfig.url` 是单 URL。Sentinel / Cluster 路径未来通过 CCR 引入：

- Sentinel：`RedisConfig.sentinel = SentinelConfig(...)`，`RedisClient` 改用 `redis.asyncio.sentinel.Sentinel`。
- Cluster：`redis.asyncio.cluster.RedisCluster`，namespace `{}` slot tag 设计。

INN-EXEC 阶段**禁止**预留 sentinel / cluster code paths（避免无 acceptance 的死代码）。

---

## 3. Cache Layer

### 3.1 `RedisCache` 接口

`src/ict_trader/cache/redis_cache.py` 暴露：

```python
class RedisCache:
    """Generic Redis-backed JSON cache. Implements LLMCacheLike for LLM transport."""

    def __init__(self, client: RedisClient, *, allowed_namespaces: tuple[str, ...] = ("cache:",)) -> None: ...

    async def get(self, key: str) -> str | None: ...
    async def setex(self, key: str, ttl_seconds: int, value: str) -> None: ...
    async def delete(self, key: str) -> None: ...

    # 用于非 LLM caller 的 dict / Pydantic 助手 (LLM caller 已 model_dump_json 进 setex)
    async def get_json(self, key: str) -> Any | None: ...
    async def set_json(self, key: str, ttl_seconds: int, value: Any) -> None: ...

    async def aclose(self) -> None: ...   # 不关 client; 由 RedisClient 拥有
```

约束：

- 构造时校验 `allowed_namespaces`（默认 `("cache:",)`）；任何 `get` / `setex` / `delete` 调用前 assert key 落在 allowed 前缀内（防 caller 绕 namespace）。
- `setex` 与 `get`：`value` 是已 JSON-encoded 的 `str`（与 `LLMCacheLike` Protocol §6.3 一致）；`get` 返回 `str | None`，由 caller 自行 `model_validate_json(...)`。
- `get_json` / `set_json`：generic helper，内部走 `json.dumps(value, default=str, ensure_ascii=False)` / `json.loads`；`default=str` 让 `Decimal` / `datetime` 安全序列化，但 caller 仍有责任在 read path 还原类型（用 Pydantic v2 model_validate）。
- `delete`：用于显式失效（LLM cache invalidation 留 future CCR；`notification` 模块可用于消息去重 dedup key 清理）。
- 全部走 `try_or_warn(operation="cache.{op}", on_failure="return_none")`：Redis down 时 `get` 返回 None（cache miss）、`setex` / `delete` 静默 + warn log。
- 无 `keys()` / `scan()` 暴露（避免 prod 误用 O(N) scan；admin 维护走 redis-cli）。

### 3.2 Key Namespace

| sub-namespace | owner | 形态 | 备注 |
| --- | --- | --- | --- |
| `cache:llm:{tier_short}:{prompt_sha256}` | `llm_provider_contract.md` v0.1 §6 | JSON-encoded `LLMResponse` | TTL by tier 在 LLM contract 锁；本 spec 提供底座，**不**重写 LLM cache 决策 |
| `cache:other:{namespace}:{key}` | 通用 caller（notification dedup / scheduler short-term state / etc） | JSON-encoded value | TTL 由 caller 自定；caller 必须自带 `namespace` 段，避免裸 `cache:other:foo` |

**禁止**:

- `cache:` 顶层裸 key（如 `cache:foo`），必须至少有一段 sub-namespace。
- `cache:llm:*` 由非 LLM caller 写（boundary 跨违反 contract owner）。
- 二进制 value（图片 / pickle）；只允许 UTF-8 JSON。

### 3.3 TTL 策略

- LLM cache TTL：见 `llm_provider_contract.md` §6.2（`opus`/`sonnet`/`haiku` 不同 TTL，已锁）。本 spec 不复述。
- 通用 cache TTL：`set_json(key, ttl_seconds, value)` 强制 `ttl_seconds > 0`；**禁止** `SET` 不带 TTL（防止泄漏 cache 永久增长）。如果未来某 caller 需要"永久"，走 CCR 加 `set_json_no_ttl()` 显式接口。
- `setex` 时 `ttl_seconds` 上限 `7 days`（604800s）；超过抛 `ValueError`。Redis 本身能存更长，但 spec 锁定避免 cache 漂成持久存储。

### 3.4 v0 caller

| caller | 路径 | namespace | 备注 |
| --- | --- | --- | --- |
| `LLMClient`（per llm_provider_contract.md §10） | `src/ict_trader/adapters/llm/redis_cache.py` (LLM-side wrapper) → `RedisCache` | `cache:llm:*` | INN-124 实施；本 spec 提供 `RedisCache` 通用底座 |
| 其他 v0 caller | 暂无 | — | scheduler / notification 不在 v0 用 cache（per §4.4 / §5.3） |

---

## 4. Queue Layer

### 4.1 `RedisQueue` 接口

`src/ict_trader/queue/redis_queue.py` 暴露：

```python
class RedisQueue:
    """Redis list-backed FIFO queue with DLQ support."""

    def __init__(
        self,
        client: RedisClient,
        *,
        max_attempts: int = 3,
    ) -> None: ...

    async def push(self, queue_name: str, payload: Mapping[str, Any]) -> bool: ...
    async def pop_blocking(
        self,
        queue_name: str,
        *,
        timeout_seconds: float = 5.0,
    ) -> QueueMessage | None: ...
    async def ack(self, message: QueueMessage) -> None: ...   # v0 no-op (LPUSH/BRPOP 已经 atomic pop); 保留接口防止 caller 假设需要 ack
    async def nack(self, message: QueueMessage, *, error: str) -> None: ...
    async def dlq_push(
        self,
        queue_name: str,
        payload: Mapping[str, Any],
        *,
        error_class: str,
        error_message: str,
        attempts: int,
    ) -> bool: ...
    async def dlq_pop_blocking(
        self,
        queue_name: str,
        *,
        timeout_seconds: float = 5.0,
    ) -> QueueMessage | None: ...

    async def aclose(self) -> None: ...
```

`QueueMessage` 是 Pydantic v2 model：

```python
class QueueMessage(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    queue_name: str
    payload: dict[str, Any]
    enqueued_at: datetime          # UTC-aware; 入队时刻
    attempts: int = 0              # caller 每次 nack 自增 (caller 负责 push 回 queue 时累加)
    correlation_id: UUID | None = None
    message_id: UUID                # 入队时生成，DLQ trace 用
```

约束：

- `push` 用 `LPUSH`；`pop_blocking` 用 `BRPOP`（FIFO：左推右取）。
- `dlq_push` 用 `LPUSH` 到 `queue:{name}:dlq`；`dlq_pop_blocking` 用 `BRPOP`（用于 DLQ replay worker / migration 工具）。
- `push` / `dlq_push` 用 `try_or_warn(on_failure="return_false")`，Redis down → 返回 `False`，caller 必须有 fallback（notification 模块 fallback = 直接落 PG `notification_dlq` 表，per §4.4）。
- `pop_blocking` 用 `try_or_warn(on_failure="return_none")`，Redis down → 返回 `None`（worker loop 会自然 retry）。
- `ack` v0 是 no-op（BRPOP 已经原子 pop；不需要 visibility timeout 概念）。保留 ack/nack 接口让 future Streams API 重构透明。
- `nack` v0 实现：caller 显式调用，message attempts++ 后 caller 决定 re-push 或 dlq_push；spec 不强制 retry 路径，让业务模块自己掌控（avoid hidden retry loop）。

### 4.2 Queue Names（v0 锁定）

| queue_name | producer | consumer | DLQ | 备注 |
| --- | --- | --- | --- | --- |
| `queue:notif` | `notification.NotificationDispatcher` | `notification.worker.FeishuRetryWorker` | `queue:notif:dlq` → 最终 PG `notification_dlq` 表 | 飞书推送 retry queue；§4.4 详 |
| `queue:scheduler:events` | `scheduler.aps_scheduler` job triggers | `scheduler.event_consumer.EventConsumer` | `queue:scheduler:events:dlq` | scheduler → engine event bus；INN-scheduler spec scope，但 namespace 在本 spec 锁 |

INN-EXEC-R2 仅实现 `queue:notif` + DLQ；scheduler queue 留给 INN-scheduler spec 时启用。新增 queue 名称必须更新本表（轻量 PR，不需 CCR）；改 namespace 顶层前缀（`queue:`）必须 CCR。

### 4.3 DLQ → PostgreSQL bridge

DLQ 在 Redis 侧仅作为短期缓冲；最终持久化到 `notification_dlq` 表（per `storage_layer_contract.md` §2.2）。bridge 流程：

1. `NotificationDispatcher` 每次 push to `queue:notif` 失败 / worker `nack` 累计 `attempts >= max_attempts` 时调 `RedisQueue.dlq_push(...)`。
2. `dlq_push` 失败（Redis down）→ caller fallback 直接 `NotificationDLQRepo.append(...)` 写 PG（per `storage_layer_contract.md` §3.3）。
3. 独立 systemd 服务 `ict-trader-dlq-bridge.service`（v0 复用 `ict-trader-notification-worker.service` 同进程）`dlq_pop_blocking(queue:notif:dlq)` → `NotificationDLQRepo.append(...)` → ack（pop 已 atomic 删除）。
4. PG `notification_dlq` 表是审计真相；Redis DLQ list 是热缓冲，restart / volume loss 不应丢 critical event（双写策略）。

**为什么不直接写 PG 跳过 Redis DLQ**：

- 高频失败（飞书 outage / 网络抖动）下，PG insert 也可能慢；Redis 列表能吸收 burst（write-behind 模式）。
- DLQ replay 工具用 Redis pop 简单，PG 查询走 SQL 复杂度更高。
- 双写让 alert 路径与持久化路径解耦：alert 走 Redis pubsub `events:notification:dlq` 即时通知 ops；PG 落记审计。

### 4.4 v0 caller：飞书 notification

per `production_tech_stack.md` §2.8，`src/ict_trader/notification/` 拥有：

- `feishu.py`：webhook client（已存在 handoff scripts，本 spec 不动）。
- `dispatcher.py`（新建）：业务事件 → push to `queue:notif`。
- `worker.py`（新建）：BRPOP `queue:notif` → 调 `feishu.py` → 失败 nack（attempts++ + re-push）→ attempts >= max_attempts → dlq_push。
- INN-EXEC-R2 不写 dispatcher / worker 业务实现（属 INN-notification scope）；只锁底座 `RedisQueue` 接口与 DLQ bridge 行为。

---

## 5. Pub-Sub Layer

### 5.1 `RedisPubSub` 接口

`src/ict_trader/queue/redis_pubsub.py` 暴露：

```python
class RedisPubSub:
    """Redis pub-sub for cross-engine event broadcast (fire-and-forget)."""

    def __init__(
        self,
        client: RedisClient,
        *,
        allowed_channel_prefixes: tuple[str, ...] = ("events:",),
    ) -> None: ...

    async def publish(self, channel: str, message: Mapping[str, Any]) -> int: ...
    async def subscribe(self, channel: str) -> AsyncIterator[PubSubEvent]: ...
    async def aclose(self) -> None: ...
```

`PubSubEvent` 是 Pydantic v2 model：

```python
class PubSubEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    channel: str
    payload: dict[str, Any]
    received_at: datetime          # UTC-aware
```

约束：

- `publish`：JSON-encode message → `client.publish(channel, encoded)`；返回 receiver count（Redis `PUBLISH` 返回）；fail-open `try_or_warn(on_failure="return_none")` 改为返回 `0`（spec note：`return_none` 装饰器返回类型与 `int` 不兼容，wrapper 内 catch 转 `0` + warn log）。
- `subscribe`：用 `client.pubsub()` + `psubscribe`/`subscribe`（subscribe 仅精确 channel；pattern 用 `psubscribe` 单独接口加 future CCR），yield `PubSubEvent`；连接断开 → 重连 with exponential backoff（1s / 2s / 5s / 30s，max 60s），不抛到 caller。
- caller cancel（`asyncio.CancelledError`）→ 关闭 pubsub 连接 + 清理 subscription。
- 不暴露 `unsubscribe`：依赖 async generator close 自然清理。

### 5.2 Channel Names（v0 锁定）

| channel | publisher | subscriber | 备注 |
| --- | --- | --- | --- |
| `events:scheduler:bar_closed` | `scheduler.aps_scheduler` (定时 job) | `bar_pipeline.bar_consumer` | INN-scheduler scope |
| `events:notification:dlq` | `RedisQueue.dlq_push`（自动 emit） | ops alert worker | DLQ 触发即时告警 |
| `events:engine:health` | 各 engine（`bias_engine` / `setup_engine` / ...） | `monitor` worker | INN-cli-api / INN-observability scope |

INN-EXEC-R3 仅实现 `RedisPubSub` 通用底座 + `events:notification:dlq` channel（与 R2 配合）；其他 channel 由 INN-scheduler / INN-cli-api 各自启用。

### 5.3 Pub-Sub vs Queue 选择

caller 选哪个用：

| 需求 | 选 |
| --- | --- |
| 一对多 fan-out，allowed-to-miss（在线 subscriber 收到，离线丢）| Pub-Sub |
| 一对一 / 一对多 worker 抢，必须 at-least-once 处理（队列累积）| Queue |
| 持久化 / replay / 历史回看 | 都不行；走 PG `audit_log` |

**典型反例**（spec 拒绝）：

- 用 Pub-Sub 做 "重要 trade 通知"——subscriber 离线 → 丢消息；正确路径走 `queue:notif`。
- 用 Queue 做 "广播 health update"——worker 抢消费导致只有一个 subscriber 收到；正确路径走 `events:engine:health`。

---

## 6. Failure Modes & Resilience

### 6.1 Redis 故障矩阵

| 故障 | Cache 行为 | Queue 行为 | Pub-Sub 行为 |
| --- | --- | --- | --- |
| Redis instance crash / connection refused | `get` 返回 None + warn；`setex` 静默 + warn | `push` 返回 False（caller fallback）；`pop_blocking` 返回 None（worker loop natural retry） | `publish` 返回 0 + warn；`subscribe` 自动 reconnect with backoff |
| Redis network timeout (`socket_timeout`) | 同上 | 同上 | 同上 |
| Redis OOM / `maxmemory` 触发 eviction policy | `setex` 可能写入失败（`OOM`），fail-open warn；caller 需在 health metric 关注 `redis_memory_used_bytes` | `push` 返回 False；DLQ 也可能写不进，caller fallback 必须走 PG | `publish` 失败 fail-open |
| Redis MOVED / ASK redirect | v0 单 instance 不会发生；assert + fail-fast（cluster 走 future CCR） | 同 | 同 |
| Redis ACL / AUTH 失败 | 启动时 healthcheck `False` → service start fail-fast（service supervisor restart）；不是 fail-open（避免静默配错） | 同 | 同 |

### 6.2 Backoff 策略

`src/ict_trader/cache/_resilience.py` 提供 `RedisBackoff`：

| stage | 等待 (s) |
| --- | --- |
| 1 | 1 |
| 2 | 2 |
| 3 | 5 |
| 4 | 30 |
| 5+ | 60 (cap) |

应用：

- `RedisPubSub.subscribe` 重连用 `RedisBackoff`。
- `RedisQueue.pop_blocking` worker 内部 sleep 用 `RedisBackoff`（caller 自带 retry loop，spec 提供工具不强制嵌入 RedisQueue）。
- cache layer **不 retry**（cache 是 latency-sensitive；fail-open miss 比 retry 等更便宜）。

### 6.3 Circuit Breaker

`src/ict_trader/cache/_resilience.py` 提供轻量 `RedisCircuitBreaker`：

```python
class RedisCircuitBreaker:
    def __init__(self, *, fail_threshold: int = 10, open_seconds: float = 60.0) -> None: ...
    def record_success(self) -> None: ...
    def record_failure(self) -> None: ...
    @property
    def state(self) -> Literal["closed", "open", "half_open"]: ...
    def allow_request(self) -> bool: ...
```

应用规则：

- `RedisClient` 持一个 process-global circuit breaker；`try_or_warn` 装饰器在 `allow_request() == False` 时**不调用 Redis**直接走 fail-open path（cache miss / queue push False / pubsub 0），warn log 标 `circuit_state=open`。
- 每次成功 op `record_success()`；每次失败 `record_failure()`；连续 `fail_threshold` 次失败 → open；`open_seconds` 后切 half_open，下次成功 → closed。
- circuit state 暴露为 prometheus_client metric `redis_circuit_state{state}` Gauge（label 0/1）。

为什么自写不引第三方 `circuitbreaker` 包：

- 第三方包同步装饰器 + thread-local，async 路径不友好。
- v0 行为简单（无 half-open transition 复杂状态机），自写 30 行更可控。
- LLM Gateway 后续 hardening 会引 `circuitbreaker` 包做 LLM provider CB（per `production_tech_stack.md` §2.4），但 LLM 与 Redis 是不同 layer，不必复用。

### 6.4 Healthcheck

- `RedisClient.healthcheck()`：`PING`，timeout 1s，返回 `bool`。
- 暴露为 prometheus_client `redis_health` Gauge（1=healthy / 0=down）；`/health` endpoint 字段 `redis.reachable`。
- INN-cli-api spec scope 的 `/health` endpoint 必须含此字段；本 spec 锁定 metric 与字段名。

### 6.5 Graceful Shutdown

- service stop signal（`SIGTERM` / `SIGINT`）→ caller 调 `RedisClient.aclose()` → `await client.aclose()` + `await pool.disconnect()`。
- `RedisQueue` worker / `RedisPubSub` subscriber 必须捕获 `asyncio.CancelledError` → cleanup subscription / pop ongoing → exit。
- spec 不锁 worker 整体 supervisor 行为（属 INN-systemd / INN-cli-api scope）；只保证 layer 接口提供 `aclose()`。

---

## 7. Test 策略

### 7.1 Unit test：fakeredis>=2.20 async backend

适用范围：

- `RedisClient` lifecycle（init / healthcheck / aclose）。
- `RedisCache` get / setex / delete / fail-open（mock raise `redis.RedisError`）/ namespace assert / TTL bound。
- `RedisQueue` push / pop_blocking / ack / nack / dlq_push / dlq_pop（fakeredis 支持 BRPOP timeout）。
- `RedisPubSub` publish / subscribe round-trip / channel namespace assert / reconnect backoff（mock）。
- `try_or_warn` 装饰器矩阵（return_none / return_false / raise）。
- `RedisCircuitBreaker` 状态机（fail_threshold / open_seconds / half_open transition）。

测试文件：`tests/unit/cache/test_redis_client.py` / `test_redis_cache.py` / `test_resilience.py`；`tests/unit/queue/test_redis_queue.py` / `test_redis_pubsub.py`。

fakeredis 注入：

```python
@pytest.fixture
async def fake_redis_client():
    import fakeredis.aioredis
    fake = fakeredis.aioredis.FakeRedis()
    client = RedisClient.__new__(RedisClient)  # bypass from_config singleton
    client._client = fake
    yield client
    await fake.aclose()
    RedisClient._reset_for_test()
```

### 7.2 Integration test：docker `redis:7-alpine`

适用范围（fakeredis 不能覆盖的真 Redis 行为）：

- `BRPOP` 真实 timeout 行为（fakeredis 的 timeout 与真 Redis 有出入）。
- `PUBLISH` / `SUBSCRIBE` 真实 socket 路径（fakeredis 的 pubsub 是内存模拟，重连测试需要真 socket）。
- 并发 producer / consumer 在 list / pubsub 上的真实顺序。
- `ConnectionPool` 在并发下的真实 connection 复用 / `max_connections` 行为。
- `HEALTH_CHECK_INTERVAL` 真实 ping / 重连。

测试文件：`tests/integration/cache/test_redis_real.py`，用 `pytest-docker` 或现有 docker compose `redis:7-alpine` instance。`@pytest.mark.requires_redis` marker 按 env var `REDIS_AVAILABLE=1` 启用，不在 CI 默认必跑（保持 unit pure）。

### 7.3 Chaos test

`tests/integration/cache/test_redis_chaos.py`：

- mid-operation Redis 关停 → cache get/set 全 fail-open，无异常上抛。
- mid-operation Redis 关停 → queue push 返回 False，caller fallback 路径触发。
- mid-subscription Redis 关停 → RedisPubSub 自动 reconnect with backoff，subscriber 恢复后继续收消息（Pub-Sub 中断期间消息丢失是 spec 锁定行为，不算 chaos test 失败）。
- circuit breaker open / half_open / closed 在真 Redis 下的 transition 实测。

实施方式：

- 用 docker compose `docker compose stop redis` / `docker compose start redis` 动态切，`pytest` fixture 控制；
- 或用 `toxiproxy` 注入 latency / disconnect（INN-EXEC-R4 决定，spec 不锁工具选择）。

### 7.4 Test 依赖

`pyproject.toml` `dev` extra 新增：

- `fakeredis>=2.20`（async backend）
- 已有 `redis>=5.0` / `types-redis>=4.6` 保留
- pytest-docker（chaos test，optional；R4 决定是否引）

---

## 8. Config

### 8.1 config/system.yaml redis 块

旧 shape（待迁移）：

```yaml
redis:
  url: !env REDIS_URL
  key_prefix: "ict_trader:"
```

新 shape（本 spec 锁定）：

```yaml
redis:
  url: !env REDIS_URL                          # required; e.g. redis://localhost:6379/0
  pool_size: 10                                # ConnectionPool.max_connections
  socket_timeout_seconds: 1.0                  # 单 command 超时
  socket_connect_timeout_seconds: 2.0          # TCP connect 超时
  health_check_interval_seconds: 30            # redis-py client health_check_interval
  decode_responses: false                      # 保留 bytes; namespace/JSON 在 wrapper
  resilience:
    backoff_stages_seconds: [1, 2, 5, 30, 60]  # RedisBackoff stage table
    circuit_breaker:
      fail_threshold: 10
      open_seconds: 60
  queue:
    max_attempts: 3                            # RedisQueue 默认 max_attempts
```

`RedisConfig` Pydantic v2 类（`src/ict_trader/cache/config.py`）：

- `extra="forbid"`，防 yaml 多写字段。
- 旧 `key_prefix` 字段在迁移过程中**移除**（per §2.2 deprecation 说明）；INN-EXEC-R1 必须在同一 PR 内移除 yaml 中此字段并把 `RedisConfig` 加 validator 显式拒绝（清晰错误信息提示用 namespace 顶层前缀）。
- `url` 必须从 env 读，不允许 yaml 明文（Pydantic validator 检查 `!env` 标记 / env-only 来源）。

### 8.2 .env.example 新增 / 确认

```env
# Redis
REDIS_URL=redis://localhost:6379/0
```

`REDIS_URL` 已经在 `llm_provider_contract.md` §8 锁过 placeholder；本 spec 复用同一变量（**不引入**第二个 Redis URL）。INN-EXEC-R1 PR 必须确认 `.env.example` 已包含此字段；如未包含，本 PR 加上。

### 8.3 不变量

- `REDIS_URL` 永远不进 git；`.gitignore` 必须 cover `.env`。
- `config/system.yaml` 文本中**不出现** Redis 明文 URL / 密码；所有 secret 通过 `!env REDIS_URL` 引用。
- log / `LLMResponse` / `QueueMessage` / `PubSubEvent` 不得回显 REDIS_URL 全文。
- INN-EXEC PR 必须确认 `.gitignore` 仍 cover `.env`，且 PR diff 不含真实 Redis URL。

---

## 9. Docker Compose

### 9.1 docker/redis-compose.yaml

```yaml
services:
  redis:
    image: redis:7-alpine
    container_name: ict-trader-redis
    ports:
      - "6379:6379"
    volumes:
      - "redis-data:/data"
    restart: unless-stopped
    command:
      - "redis-server"
      - "--save"
      - "60"
      - "1"
      - "--maxmemory"
      - "512mb"
      - "--maxmemory-policy"
      - "allkeys-lru"
    healthcheck:
      test: ["CMD", "redis-cli", "ping"]
      interval: 10s
      timeout: 3s
      retries: 5
volumes:
  redis-data:
```

设计决策：

- `redis:7-alpine`：官方 image + alpine 减体积；Redis 7+ 是 production_tech_stack §2.2 锁定版本。
- RDB snapshot `--save 60 1`：每 60s 如果至少 1 个 key 改变就 snapshot；本 spec 不强行 AOF（fsync per-write 对 cache / queue 短期缓冲过度）。critical 数据由 PG 持久化兜底。
- `--maxmemory 512mb` + `allkeys-lru`：单 instance 上限 512MB（dev / paper 量足够），超出 LRU 自动 evict。production cloud 部署时按实际内存调（不阻塞 v0）。
- 与 `docker/postgres-compose.yaml` 平级独立 service，避免单 docker compose file 包含两个不同生命周期 service；`scripts/setup_local_pg.sh` + `scripts/setup_local_redis.sh` 各自启动。

### 9.2 docker-compose.yml（合并 view，optional）

为方便用户一条命令同时起 PG + Redis，本 spec **建议**（不强制）在仓库根新增 `docker-compose.yml` include 两个 compose file（Docker Compose 2.20+ `include` 语法）：

```yaml
include:
  - docker/postgres-compose.yaml
  - docker/redis-compose.yaml
```

INN-EXEC-R1 决定是否在本批次落地；如不落地，单独 PR 推（不阻塞 spec）。

### 9.3 scripts/setup_local_redis.sh

```bash
#!/usr/bin/env bash
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)"
cd "$HERE/.."

# 1. start docker compose
docker compose -f docker/redis-compose.yaml up -d

# 2. wait for healthcheck
until docker compose -f docker/redis-compose.yaml ps redis \
        --format json | grep -q '"Health":"healthy"'; do
    sleep 1
done

# 3. smoke check: PING + INFO server
docker compose -f docker/redis-compose.yaml exec -T redis redis-cli ping
docker compose -f docker/redis-compose.yaml exec -T redis redis-cli info server | grep redis_version

echo "setup_local_redis: OK"
```

退出码：

- `0`：Redis 健康 + `PING` 返回 `PONG` + `INFO server` 报 `redis_version:7.x`。
- `1`：上述任意一条不满足，脚本通过 `set -e` 直接 fail。

---

## 10. INN-EXEC 切分

`INN-EXEC` 实施 issue 由 Main Session Claude 在本 spec PR merge 后创建，按以下 4 个 sub-issue 切分。**写域 disjoint**，依赖偏序明确。

### 10.1 INN-EXEC-R1 [FLOW] RedisClient + RedisCache + resilience + docker + config

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/cache/__init__.py`（新建）
- `src/ict_trader/cache/redis_client.py`（`RedisClient` 单例 + 连接池 + healthcheck + aclose）
- `src/ict_trader/cache/redis_cache.py`（`RedisCache` + `LLMCacheLike` 实现 + namespace assert + TTL bound）
- `src/ict_trader/cache/_resilience.py`（`try_or_warn` / `RedisBackoff` / `RedisCircuitBreaker`）
- `src/ict_trader/cache/config.py`（`RedisConfig` Pydantic v2，`extra="forbid"`）
- `src/ict_trader/cache/health.py`（healthcheck helper for `/health` endpoint）
- `src/ict_trader/cache/metrics.py`（prometheus_client metric definitions：`redis_health` / `redis_command_latency_seconds` / `redis_circuit_state`）
- `config/system.yaml`（redis 块迁移到 §8.1 新 shape，移除 `key_prefix`）
- `.env.example`（确认 `REDIS_URL=redis://localhost:6379/0`，不存在则添加）
- `docker/redis-compose.yaml`
- `scripts/setup_local_redis.sh`
- `pyproject.toml`（加 `fakeredis>=2.20` 进 dev extra；确认 `redis>=5.0` / `types-redis>=4.6` 保留）
- `tests/unit/cache/__init__.py`（新建）
- `tests/unit/cache/test_redis_client.py`（lifecycle / healthcheck / aclose / fakeredis fixture）
- `tests/unit/cache/test_redis_cache.py`（get / setex / delete / namespace assert / TTL bound / fail-open）
- `tests/unit/cache/test_resilience.py`（try_or_warn 矩阵 + backoff + circuit breaker 状态机）
- `tests/unit/cache/test_config.py`（RedisConfig load / validation / `key_prefix` 拒绝）
- `tests/unit/cache/test_health.py`（healthcheck mock fakeredis）

不动：

- `src/ict_trader/adapters/llm/`（INN-124 实施 LLM-side wrapper；R1 只提供 `RedisCache` 通用底座）
- `src/ict_trader/queue/`（R2 / R3 写域）
- `src/ict_trader/notification/` / `src/ict_trader/scheduler/`（caller 业务模块）
- `src/ict_trader/storage/`（已 INN-127 spec / INN-EXEC-A1-A4 实施）
- `docs/m1/contracts.md`
- 真实 `.env`

依赖：本 spec PR merge 后启动；与 INN-127 INN-EXEC-A1（PG schema）独立。

验收：

- `pytest tests/unit/cache/` 全 pass，含 fakeredis 矩阵。
- `bash scripts/setup_local_redis.sh` 在干净 docker 环境下 OK；`docker compose -f docker/redis-compose.yaml exec redis redis-cli ping` 返回 `PONG`。
- `RedisClient.from_config(...)` 在本地 docker Redis 起来时 `healthcheck() == True`；docker stop 后 `healthcheck() == False`，无异常上抛。
- `RedisCache.get("cache:llm:sonnet:abc...")` round-trip OK；`RedisCache.get("queue:foo")` 抛 `ValueError`（namespace 越界）；`RedisCache.setex("cache:other:test:k", 7 * 86400 + 1, "v")` 抛 `ValueError`（TTL 上限）。
- `try_or_warn` 装饰器在 `redis.RedisError` 下按 `on_failure` 返回 None / False / 继续抛。
- `RedisCircuitBreaker` 连续 10 失败 → `state == "open"`，60s 后 `state == "half_open"`，下次成功 → `closed`。
- `RedisConfig` 加载新 shape 成功；旧 shape `key_prefix` load fail 报清晰错误。
- prometheus_client metric `redis_health` / `redis_circuit_state` 暴露且 Counter / Gauge label 正确。

### 10.2 INN-EXEC-R2 [FLOW] RedisQueue + DLQ + tests

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/queue/__init__.py`（新建）
- `src/ict_trader/queue/redis_queue.py`（`RedisQueue` + `QueueMessage` Pydantic + push / pop_blocking / ack / nack / dlq_push / dlq_pop_blocking）
- `src/ict_trader/queue/types.py`（`QueueMessage` 拆出）
- `tests/unit/queue/__init__.py`（新建）
- `tests/unit/queue/test_redis_queue.py`（fakeredis matrix：push / BRPOP timeout / nack 累积 / dlq_push）
- `tests/integration/cache/test_redis_real.py` 内增加 `RedisQueue` 真 Redis BRPOP 行为 case

不动：

- R1 写域以外的 cache 文件（R1 完成后 R2 才启动）
- `src/ict_trader/notification/`（caller 业务模块；INN-notification scope）
- `src/ict_trader/scheduler/`（INN-scheduler scope）
- `src/ict_trader/storage/`
- `docs/m1/contracts.md`

依赖：R1 review/merge 后启动。

验收：

- `pytest tests/unit/queue/` 全 pass。
- `RedisQueue.push("queue:notif", {...})` round-trip OK；`pop_blocking("queue:notif", timeout_seconds=2)` 在 1s 内 push 后能 pop 出，超时 2s 返回 None。
- `RedisQueue.dlq_push(...)` 写入 `queue:notif:dlq`；`dlq_pop_blocking` round-trip OK。
- Redis down 时 `push` 返回 `False`，warn log；`pop_blocking` 返回 `None`，warn log。
- `QueueMessage` `extra="forbid"` + `frozen=True`；attempts++ 必须 caller 显式构造新 message（spec §4.1 锁）。
- 无业务模块改动（dispatcher / worker 留给 INN-notification）。

### 10.3 INN-EXEC-R3 [FLOW] RedisPubSub + tests

Owner: `ict-trading-flow`

写域：

- `src/ict_trader/queue/redis_pubsub.py`（`RedisPubSub` + `PubSubEvent` Pydantic + publish / subscribe / 自动 reconnect）
- `tests/unit/queue/test_redis_pubsub.py`（fakeredis pubsub round-trip + channel namespace assert + reconnect backoff mock）
- `tests/integration/cache/test_redis_real.py` 增加 PubSub 真 socket round-trip + 关停-重连测试

不动：

- R1 / R2 写域以外的 cache / queue 文件
- 业务模块
- `docs/m1/contracts.md`

依赖：R2 review/merge 后启动（R2 / R3 内部各自原子，但同一 owner，spec 锁定 R2 先行避免 PubSub 与 Queue 在同包内并发改 `__init__.py`）。

验收：

- `pytest tests/unit/queue/test_redis_pubsub.py` 全 pass。
- `publish` / `subscribe` round-trip OK；channel `events:foo:bar` 内 publish dict → subscribe yield `PubSubEvent(channel=..., payload=..., received_at=...)`。
- `publish("queue:foo", ...)` 抛 `ValueError`（channel namespace 越界）。
- subscribe 期间 Redis 关停 → 自动 reconnect with backoff（1s/2s/5s/30s）；测试 mock backoff 计数验证。
- `subscribe` async generator caller cancel → cleanup pubsub 连接。

### 10.4 INN-EXEC-R4 [QA] integration acceptance + chaos test + Prometheus health metric

Owner: `ict-qa-replay`

写域：

- `tests/acceptance/test_redis_smoke.py`（端到端：起 docker Redis → RedisClient.healthcheck → RedisCache round-trip → RedisQueue push/pop → RedisPubSub publish/subscribe → aclose）
- `tests/integration/cache/test_redis_chaos.py`（mid-operation Redis stop / start，验证 fail-open + 自动恢复 + circuit breaker 状态）
- `docs/m2/runbook_redis.md`（本地起 Redis 步骤 / namespace / fail-open 行为 / DLQ replay / 故障排查）
- 不动 src 代码（read-only QA）

不动：

- R1 / R2 / R3 写域
- 业务模块
- contract 文档

依赖：R1 + R2 + R3 review/merge 后启动。

验收：

- `pytest tests/acceptance/test_redis_smoke.py` 在 docker Redis 上 pass。
- `pytest tests/integration/cache/test_redis_chaos.py` 在 docker Redis 上 pass（含 stop / start cycle）。
- Prometheus `redis_health{}` / `redis_circuit_state{state}` / `redis_command_latency_seconds{layer,operation}` metric 在 chaos 期间符合预期：Redis stop → `redis_health = 0`，连续失败累计 → `redis_circuit_state{state="open"} = 1`；Redis 恢复 + 一次成功 → 回 `closed`。
- runbook 包含：
  - 干净机起 Redis 的 step-by-step。
  - cache namespace 体系（`cache:llm:` / `cache:other:` / `queue:` / `events:`）。
  - DLQ replay SOP（pop `queue:notif:dlq` → 重发 / 写 PG / 丢弃）。
  - 常见故障排查（Redis OOM / 连接拒绝 / circuit open 不恢复 / pubsub 漏消息）。
- 不引入新 contract / 不改业务语义。

### 10.5 依赖偏序总览

```
INN-EXEC-R1 (RedisClient + RedisCache + resilience + docker + config)
      ↓
INN-EXEC-R2 (RedisQueue + DLQ)
      ↓
INN-EXEC-R3 (RedisPubSub)
      ↓
INN-EXEC-R4 (QA acceptance + chaos test + Prometheus metric)
```

R1 单独串行；R2 必须先于 R3（同包 `src/ict_trader/queue/__init__.py` 写撞）；R4 最后收口。

---

## 11. 已知未决项（out-of-scope, defer to future issue / CCR）

1. **Redis Sentinel / Cluster / 主从 / 故障转移**：cloud / production hardening single issue（CCR 触发条件）。
2. **Redis Streams API**（XADD / XREAD / consumer group / replay）：v0 用 list-based queue + pubsub；如未来需要 event sourcing / replay → 单独 spec。
3. **持久化 / RDB / AOF 调优**：v0 用 `--save 60 1` 默认；critical 数据走 PG 兜底。生产环境 fsync 频率 / AOF rewrite policy 由部署 issue 决定。
4. **TLS / ACL / 密码认证**：cloud 部署单独 issue。
5. **Multi-DB / database 索引切分**：禁用（与 Cluster 不兼容）；用 namespace 顶层前缀做逻辑隔离。
6. **Rate limiter / leaky bucket**（如 LLM RPM/TPM 限流）：留给 LLM Gateway hardening spec（per `llm_provider_contract.md` §11.1）。
7. **Cache invalidation hook / cache stampede 锁 / `prompt_version` 分段**：与 `llm_provider_contract.md` §6.6 一致 defer。
8. **Lua script atomic op / Redis transaction (MULTI/EXEC)**：v0 不引；future 如果 queue / DLQ 需要原子 pop+ack（visibility timeout）单独 issue。
9. **Pub-Sub persistence / replay**：fire-and-forget 是 Redis 默认；持久化 event 走 queue 而非 pubsub。
10. **业务模块改造**：`notification.dispatcher` / `notification.worker` / `scheduler.event_consumer` 业务实施留给 INN-notification / INN-scheduler / INN-cli-api 各自 spec / EXEC，不在本 spec scope。

---

## 12. CCR 触发条件

- 任何修改 `RedisCache` / `RedisQueue` / `RedisPubSub` Protocol 接口签名 / 语义。
- 任何引入新 Redis 顶层 namespace 前缀（`cache:` / `queue:` / `events:` 之外）。
- 引入 Sentinel / Cluster / 多 DB 索引。
- 引入 Lua script / MULTI / EXEC / Streams API。
- 把 Redis 用作真持久化（去除 PG `notification_dlq` 兜底等）。
- 修改 `LLMCacheLike` Protocol（与 `llm_provider_contract.md` 协同 CCR）。
- circuit breaker / backoff 参数从 yaml 暴露为 caller-overridable（caller transparency 不变量 §1.3.2 风险）。
