# M2 INN-130 Redis Layer Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (production_tech_stack v3 已锁 Redis 7+ via redis-py async 方向)
- Dispatched by: Main Session Claude
- Issue: `INN-130 [M2][LEAD][Stream-A] Redis layer spec — cache + queue + pub-sub + DLQ`
- Branch: `m2-inn-130-redis-layer-spec`
- Baseline: `05d4f2f Draft storage layer spec for M2 INN-127 (#72)`
- Current task time: `2026-05-06T01:05:46+08:00` / 2026-05-06 01:05:46 CST
- Scope: spec-only（Redis 跨 context contract + INN-EXEC 4 sub-issue draft）；不触 src 业务代码、不改 `docs/m1/contracts.md`、不改真实 `.env`、不创建执行 issue、不修改 `docs/m2/llm_provider_contract.md` v0.1（其 §6 Redis cache 接入契约保持不变）。

Revision history:

- v0 (2026-05-06 01:05 CST)：初版 spec。production_tech_stack v3 §2.2 锁定 Redis 7+ via redis-py async 方向后，本 spec 落地三类用途（Cache + Queue + Pub-Sub）的跨 context contract、`RedisClient` 单例 + 连接池 + healthcheck、fail-open / circuit breaker / 退避策略、namespace 锁定（`cache:` / `queue:` / `events:`）、`fakeredis>=2.20` + 真 Redis docker 双层测试矩阵、`docker/redis-compose.yaml`（`redis:7-alpine`）独立 service。INN-EXEC 切分 4 sub-issue（R1 RedisClient + RedisCache + docker / R2 RedisQueue + DLQ / R3 RedisPubSub / R4 QA acceptance + chaos test + Prometheus health metric）。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 这是 production-grade 选择么？

**是**。Redis 7+ via redis-py async 是事实标准 ephemeral cache + lightweight queue + pub-sub broker：

- **Redis 7+**：行业事实标准；async 路径成熟（`redis.asyncio`）；fakeredis 2.20+ 提供高保真单测 backend；`redis:7-alpine` 官方 image 一行起 docker；`PING` / `BRPOP` / `PUBLISH` 三大原语稳定 15+ 年。
- **fail-open 设计**：spec §6.1 矩阵明确 cache fail-open（degrade to miss）/ queue push fail-closed-with-False（caller fallback）/ pubsub publish fail-open；circuit breaker（连续 10 失败开 60s）保护级联失败；DLQ Redis 短期缓冲 + PG `notification_dlq` 表最终持久化，**Redis 崩 / volume loss 不丢资金口径事件**。
- **Sentinel / Cluster v0 deferred**：单 instance 起步；spec §1.2 / §11 显式标 future CCR；不预留 sentinel code path（避免无 acceptance 的死代码，per `docs/m1/agent_collaboration_model.md` §2.3）。

production-grade 的关键不是 "选了 Redis"，而是 contract 锁定：spec §1.3 不变量 namespace 顶层前缀强制（`cache:` / `queue:` / `events:`）+ JSON encoding 统一 + UTC-aware time + secret 不进 git + Redis 不做真持久化（兜底走 PG）；这些是真正避免 "production 才发现 Redis 崩了导致 audit 缺失" 的护栏。

### Q1.2 加速产品落地么？

**是**。spec 通过四处设计加速落地：

1. **解耦 scheduler / engine / notification 生命周期**：`queue:notif` 让 NotificationDispatcher 与 FeishuRetryWorker 各自重启不阻塞；`events:scheduler:bar_closed` 让 scheduler 与 bar pipeline 解耦；engine crash 时 scheduler 不卡。paper trading 24/5 必备 broker 解耦能力。
2. **unblock DeepSeek INN-124 实施**：INN-124 spec 已锁 `LLMCacheLike` Protocol + `cache:llm:{tier}:{prompt_sha256}` key + TTL by tier + fakeredis 单测，但底座 `RedisClient` + `RedisCache` 还没实施；本 spec 把这一层显式化，INN-EXEC-R1 merge 后 INN-124 直接 import `RedisCache` 接 LLM transport，无需自己造连接池。
3. **DLQ Redis + PG 双写**：高频失败 burst 期 Redis list 吸收 spike，独立 worker 异步搬到 PG 永久存档；ops alert 走 `events:notification:dlq` 即时通知。比"每条事件直写 PG"低 latency / 高吞吐。
4. **fakeredis + docker 双层测试矩阵**：unit test 毫秒级（fakeredis）+ integration / chaos 真 Redis（docker stop / start）；避免"等真 Redis 起了再写测试"的开发-验证循环放大。

不加速的反例（**避坑**）：

- 如果 v0 用 `in-memory dict` 做 cache：进程重启冷启第一次 LLM call 慢；多 process 不共享；与 `production_tech_stack.md` §2.2 已锁选型矛盾。
- 如果 v0 不区分 cache / queue / pubsub 用途：caller 容易把"重要 trade 通知"塞进 pubsub → subscriber 离线丢消息；spec §5.3 显式选择矩阵阻止此类反例。

### Q1.3 终态 vs 偷懒？

**终态**。

- **paper trading 24/5 必备消息 broker 解耦**：scheduler → engine 间用 pubsub / queue，单 service crash 不连锁崩；终态。
- **DLQ → PG 永久存档**：飞书 outage / 网络抖动期 DLQ 入 Redis list（吸收 burst）+ 异步搬到 PG `notification_dlq` 表（per `storage_layer_contract.md` §2.2）；金融审计 / compliance 必须；终态。
- **circuit breaker + backoff**：连续 10 失败开 60s，半开后下次成功 close；指数退避 1/2/5/30/60s；保护下游 Redis 不被错误重试 amplify；终态。
- **namespace 锁定**：`cache:` / `queue:` / `events:` 顶层前缀 + 子前缀 owner 明确；运维 grep / 故障定位有清晰锚点；终态。

偷懒的反例（**spec 拒绝**）：

- "先用 in-memory dict cache 跑通再切 Redis"——已被 `production_tech_stack v2 → v3` 否定（§2.2）；切换成本 + 进程重启冷启不可接受。
- "Pub-Sub 做重要 trade 通知"——subscriber 离线丢消息；spec §5.3 显式拒绝。
- "Redis 做真持久化（去掉 PG `notification_dlq` 兜底）"——单 instance Redis volume 损坏会丢审计；spec §1.3.8 / §12 CCR 触发条件之一。
- "用 Redis 多 DB（SELECT N）切环境 / 模块"——与 Cluster 不兼容是公认 anti-pattern；spec §1.2.5 拒绝，用 namespace 顶层前缀替代。

### Q1.4 我的 spec 是否过度设计？哪些用途可 v0 不做？

**v0 三类用途（cache / queue / pubsub）的底座必做，业务实施全部 defer 到 caller 各自 EXEC**。

v0 必做（INN-EXEC-R1 / R2 / R3）：

- **R1**：`RedisClient` 单例 + 连接池 + healthcheck + fail-open 装饰器 + circuit breaker；`RedisCache` 通用底座（实现 `LLMCacheLike`，namespace assert，TTL bound）；docker compose + 启动脚本 + config 迁移。
- **R2**：`RedisQueue` push / BRPOP / DLQ；`QueueMessage` Pydantic。
- **R3**：`RedisPubSub` publish / subscribe + 自动 reconnect。

v0 显式 defer（spec §1.2 / §11）：

- Sentinel / Cluster / 主从 / 故障转移 → cloud / production hardening single issue。
- Redis Streams API（XADD / XREAD / consumer group / replay）→ list-based queue 已能 cover；future 真有 event sourcing 用例再单独 spec。
- TLS / ACL / 密码认证 → cloud 部署 issue。
- Lua script / MULTI / EXEC / 原子 pop+ack（visibility timeout）→ 真有需求时单独 issue。
- Rate limiter / leaky bucket → LLM Gateway hardening spec（per `llm_provider_contract.md` §11.1）。
- Cache invalidation hook / cache stampede 锁 / `prompt_version` 分段 → 与 `llm_provider_contract.md` §6.6 一致 defer。
- 业务模块改造（`notification.dispatcher` / `worker` / `scheduler.event_consumer`）→ 留给 INN-notification / INN-scheduler / INN-cli-api 各自 spec / EXEC。
- `docker-compose.yml` 顶层 `include` 合并文件 → R1 决定，可单独 PR 推。

不属过度设计的部分：

- circuit breaker / backoff：连续 10 失败开 60s 是 production minimum，不引会让 Redis outage 期 LLM call / queue push 错误重试 amplify。spec 自写 30 行 `RedisCircuitBreaker`（不引第三方 `circuitbreaker` 包，async 路径不友好）。
- DLQ 双写（Redis + PG）：金融系统审计必须；不双写 = 单点失败丢资金口径事件。
- namespace assert：caller 误写跨 namespace 一次就能造成"以为缓存了实际写到 queue list" 类灾难；spec §3.1 / §5.1 在 `RedisCache` / `RedisPubSub` 构造时锁定 allowed prefix，failed-fast 抛 `ValueError`。
- fakeredis 单测 + docker chaos test 双层：fakeredis 不能复现真 socket / pubsub 重连 / BRPOP timeout 边界，chaos test 必须；INN-124 的 LLM cache 测试已锁 fakeredis 路径，本 spec 与之对齐。

---

## 2. 现状调研（INN-130 任务步骤 1）

### 2.1 实际 Redis 使用：0

`grep -rn "redis.asyncio\|from redis\|import redis" src/ tests/` → 0 命中。

`pyproject.toml` 已 `redis>=5.0` + `types-redis>=4.6` 进 dependencies / dev extra。`config/system.yaml` 有 `redis: { url: !env REDIS_URL, key_prefix: "ict_trader:" }` 但 0 caller 使用。

结论：本 spec 是 Redis 接入第一次实施 spec；不存在迁移成本。

### 2.2 DeepSeek v0.1 spec 已锁的 Redis cache 接口形状

per `docs/m2/llm_provider_contract.md` v0.1 §6.3：

- `LLMCacheLike` Protocol（`get(key) -> str | None` / `setex(key, ttl, value)` / `aclose()`）
- key namespace `cache:llm:{tier_short}:{prompt_sha256}`
- TTL by tier（`opus`/`sonnet`/`haiku` 各 24h / 4h / 15min，session_bias 子档 4h）
- fail-open（Redis down → cache miss + warn）
- fakeredis async 单测路径

**本 spec generalize 给 scheduler queue / notification DLQ / pubsub 的方式**：

- `RedisCache` 实现 `LLMCacheLike`（兼容 LLM caller），并扩展 `delete` / `get_json` / `set_json` 给通用 caller；namespace assert 默认锁 `cache:*`。
- LLM cache key 形态 / TTL 完全继承 `llm_provider_contract.md` §6（**本 spec 不重写**），LLM-side wrapper `adapters/llm/redis_cache.py` 由 INN-124 实施时 import `RedisCache` 通用底座注入。
- 通用 cache caller（如 notification dedup）走 `cache:other:{namespace}:{key}` 子 namespace；TTL 由 caller 自定 + spec 锁上限 7 天。
- queue / pubsub 走完全独立 namespace（`queue:` / `events:`），与 cache 互不干扰。

### 2.3 `config/system.yaml redis` 块够不够

旧 shape `{ url, key_prefix }` **不够**：

- 缺 pool 参数（pool_size / socket_timeout / connect_timeout / health_check_interval）
- 缺 resilience 参数（backoff stages / circuit breaker fail_threshold / open_seconds）
- 缺 queue 参数（max_attempts）
- `key_prefix` deprecated（spec §2.2 详细解释）：`ict_trader:` 与新 namespace 顶层前缀（`cache:` / `queue:` / `events:`）双层 namespace 让运维 grep 难度变高，且 0 caller 使用；INN-EXEC-R1 PR 必须移除该字段并在 `RedisConfig` validator 显式拒绝。

新 shape 见 spec §8.1（`pool_size` / `socket_timeout_seconds` / `socket_connect_timeout_seconds` / `health_check_interval_seconds` / `decode_responses` / `resilience.{backoff_stages_seconds, circuit_breaker.{fail_threshold, open_seconds}}` / `queue.max_attempts`）。

`Sentinel` v0 deferred（per spec §1.2 / §2.4）；`RedisConfig` 当前不预留 sentinel 字段。

---

## 3. 交付物

1. ✅ `docs/m2/redis_layer_contract.md` v0（§1-§12 完整，含 Self-question 答复 / In-range / Out-of-range / 不变量 / RedisClient / Cache / Queue / Pub-Sub / Failure modes / Test / Config / Docker / INN-EXEC 4 sub-issue 切分 / CCR 触发条件）
2. ✅ `docs/session_breaks/2026-05-06-m2-inn-130-redis-spec-handoff.md`（本文）
3. ✅ PR `m2-inn-130-redis-layer-spec`（待推送）
4. ⏳ Multica issue 第一条 comment（Self-question 4 答案 + PR 链接）

---

## 4. 范围声明

允许：

- 新建 `docs/m2/redis_layer_contract.md`
- 新建 `docs/session_breaks/2026-05-06-m2-inn-130-redis-spec-handoff.md`

禁止（per INN-130 issue 不负责范围）：

- ❌ src 业务代码 / Redis 实际 client 实现
- ❌ 改 `docs/m1/contracts.md` / `instructions/SOUL.md` / `Project_Memory_and_Strategy.md` / `knowledge/conflicts.md` / `docs/ADR/`
- ❌ 修改 `docs/m2/llm_provider_contract.md` v0.1（其 §6 Redis cache 接入契约保持不变）
- ❌ 接 broker / live LLM / 真实订单
- ❌ 创建 INN-EXEC 执行 issue（Main Session Claude 在 spec PR merge 后创建）
- ❌ 动 detector / setup / risk / order / execution / position / review 业务模块

---

## 5. 后续 dispatch 建议（供 Main Session Claude）

1. spec PR review / merge 后，按 spec §10.5 依赖偏序创建 4 个 INN-EXEC sub-issue：
   - INN-EXEC-R1 [FLOW] `ict-trading-flow`：RedisClient + RedisCache + resilience + docker + config
   - INN-EXEC-R2 [FLOW] `ict-trading-flow`：RedisQueue + DLQ + tests（依赖 R1）
   - INN-EXEC-R3 [FLOW] `ict-trading-flow`：RedisPubSub + tests（依赖 R2）
   - INN-EXEC-R4 [QA] `ict-qa-replay`：integration acceptance + chaos test + Prometheus health metric（依赖 R1+R2+R3）
2. INN-EXEC-R1 merge 后，INN-124（DeepSeek 实施）解锁 import `RedisCache` 接 LLM transport（per spec §3.4）；如 INN-124 已经在 in-flight 状态，与 R1 协同 merge 顺序 by Main Session Claude。
3. INN-127 INN-EXEC-A1-A4（PG schema 实施）独立于本 spec，无依赖关系；可并行 dispatch。
4. INN-scheduler / INN-notification / INN-cli-api 后续 spec 起手时，引用本 spec 的 namespace（`queue:scheduler:events` / `events:scheduler:bar_closed` / `events:engine:health`），不需要重新设计 Redis 层。

---

## 6. Open Questions for Main Session Claude

无 blocker。spec 已按 production_tech_stack v3 §2.2 + llm_provider_contract v0.1 §6 + storage_layer_contract v0 全部对齐；不需要额外 User 决议。

如未来 INN-EXEC-R1 实施时发现 spec 漏洞（如 `redis-py` 5.x async API 变化导致 spec §2.1 接口不可实现），由 `ict-trading-flow` 提 blocker / CCR，不私改 spec。
