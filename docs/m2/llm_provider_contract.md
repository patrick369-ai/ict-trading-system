# M2 LLM Provider Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Source: M2 architecture Q1 (`docs/m2/architecture_questions_2026_05_05.md`) + production tech stack (`docs/m2/production_tech_stack.md` §2.2 / §2.4)
- Investigation baseline: `ab48a01 M2 production-grade tech stack selection (full layer-by-layer) (#62)` (rebased onto Main Session Claude `Spec direction update — caching via Redis` 2026-05-05 16:01 UTC)
- Current task time: 2026-05-06 00:05:26 CST / `2026-05-06T00:05:26+08:00`
- Status: Draft v0.1 for `INN-123`. spec-only; `INN-EXEC` 实施由 Main Session Claude 创建并指派 `ict-trading-flow`.

Revision history:

- v0 (2026-05-05 23:55 CST): initial draft, declined client-side cache for non-Anthropic providers.
- v0.1 (2026-05-06 00:05 CST): caching policy 修正 — 改为 Redis-backed shared response cache，cross-provider 共用，按 tier TTL；Anthropic `cache_control` ephemeral 仅作为 input-token prefix cache 与 Redis response cache 正交共存。修正驱动：Main Session Claude reviewer comment + production tech stack §2.2 / §2.4 锁定。

本文是 LLM provider transport layer 的跨 context contract。它定义 `src/ict_trader/adapters/llm/` 必须暴露给 `bias_engine` / `planning` / 后续 review / orderflow engine 的 protocol、routing、fallback、caching、telemetry 与 secret 边界。本文不替代 `docs/m1/contracts.md`（M1 domain contracts），不替代 `config/llm.yaml`（运行配置）。

第十六批之前的实现保留 Anthropic primary + Anthropic backup + Gemini fallback。本 spec 把 DeepSeek 升为 primary、把 Anthropic 推到 fallback chain；所有 caller (今天只有 `DailyBiasEngine`，未来 `WeeklyBiasEngine` / `SessionBiasEngine` / `OrderflowEngine` / `PostTradeReviewEngine` / `WeeklyReviewEngine`) 通过同一 `LLMClient.complete(...)` 入口透明拿到 provider 结果。

---

## 1. 范围与不变量

1. `LLMClient` 是 transport layer。它只负责 dispatch / retry / fallback / response 解析；**不**注入 prompt 内容、不**根据 provider 改变 user prompt 文字**、不替换 system prompt。Decision #21 不变。
2. `LLMClient.complete(...)` 的调用方（bias_engine、planning、未来 review / orderflow engine）**不感知 provider 身份**。它们只传 `model_tier` 和 `prompt_cache: bool`。primary / fallback 切换对调用方完全透明。
3. 任何 provider transport 必须实现 `_ProviderCallable` Protocol 并返回 `LLMResponse`。**provider transport 不允许把 SDK 原始对象、`raw_payload`、`raw_response`、`api_key` 字符串、SDK 重试 metadata 透到 `LLMResponse` 之外**。
4. response cache 是 **provider-agnostic shared layer (Redis)**，不再由各 provider transport 自行决定。caller 仍不感知 cache hit / miss（除非显式 opt-out via `prompt_cache=False`）。详见 §6。
5. Cost / token telemetry 是 contract surface（Q8 observability batch 会消费），不是实现细节。
6. secret/env-var 命名遵循 §7；任何新增 provider 必须扩 §7 而不是新增风格不一致的 env var。

---

## 2. Provider Protocol

任何 provider transport 必须 conform 以下 async protocol：

```python
class _ProviderCallable(Protocol):
    async def __call__(
        self,
        *,
        system: str,
        user: str,
        model: str,
        timeout_seconds: int,
        prompt_cache: bool,
    ) -> LLMResponse: ...
```

`LLMResponse` 定义：

```python
class LLMResponse(BaseModel):
    text: str                        # provider-agnostic 助手回复
    model: str                       # 实际使用的 concrete model id
    provider: str                    # 见 §3 provider name registry; cache hit 时 = 当初产生此响应的 provider
    prompt_cache_hit: bool | None    # provider 内部 prefix cache (Anthropic ephemeral) 命中, 不报为 None
    response_cache_hit: bool         # Redis shared response cache 命中 (默认 False); v0.1 新增, 与 prompt_cache_hit 正交
    input_tokens: int | None         # cache hit 时仍回填命中条目原始 token 数
    output_tokens: int | None
```

调用方约束：

- `system` 与 `user` 是 caller 已序列化好的 prompt 字符串，transport 不再加工（不允许 transport 按 provider 加 quality modifier、加 "请用中文回复" 之类拼接）。
- transport 在拿不到 token usage 时填 `None` 而非 `0`（`None` 表示未知，`0` 表示 provider 显式回报 0；下游 telemetry 必须能区分）。
- transport 在被 `timeout_seconds + 5` 外层 wait_for 触发 `TimeoutError` 时必须抛 `_TransientLLMError`（触发 retry）。
- transport 在 SDK rate-limit / 5xx 必须抛 `_TransientLLMError`；4xx (auth / quota / billing / forbidden) 直接抛非 transient exception，退到下一个 provider。
- transport 不允许吞异常返回 `None` / 空 `LLMResponse`；最终 fallback chain 全 fail 由 `LLMClient.complete(...)` 抛 `LLMClientError`（已存在）。

---

## 3. Provider Registry

合法 `provider` 名称（写入 `LLMResponse.provider` 与 `_ProviderEntry.name`）：

| name | transport | env key | SDK | base URL |
| --- | --- | --- | --- | --- |
| `deepseek` | `_call_deepseek` | `DEEPSEEK_API_KEY` | `openai>=1.30` (OpenAI-compatible) | `https://api.deepseek.com/v1` |
| `anthropic_primary` | `_call_anthropic` | `ANTHROPIC_API_KEY` | `anthropic` | (SDK default) |
| `anthropic_backup` | `_call_anthropic` | `ANTHROPIC_BACKUP_API_KEY` | `anthropic` | (SDK default) |
| `gemini` | `_call_gemini` | `GEMINI_API_KEY` | `google-genai` | (SDK default) |

注意：现有 client.py 用 `provider="anthropic"` 作为 `LLMResponse.provider` 字段值（不区分 primary / backup）。本 spec **更正**为 `anthropic_primary` / `anthropic_backup`，使 telemetry 能精确归因。`INN-EXEC` 实施时同步更新；`DailyBiasEngine._parse_response` 读 provider 仅写 warnings 不做语义判断，无破坏性影响。

OpenAI-compatible transport （`_call_deepseek`）共享 OpenAI SDK 客户端实例化模式：

```python
from openai import AsyncOpenAI
client = AsyncOpenAI(
    api_key=os.environ["DEEPSEEK_API_KEY"],
    base_url="https://api.deepseek.com/v1",
)
```

未来若引入其他 OpenAI-compatible provider（Together、Groq 等），按相同模式新增 `_call_<provider>` 并写入 §3 registry。

---

## 4. Routing

### 4.1 Tier 命名

`config/llm.yaml` 的 `routing` 表是 **caller intent → tier short name** 映射：

| caller intent | tier short name | 语义 |
| --- | --- | --- |
| `weekly_bias` | `opus` | 高质量主观叙事，长 context 容忍 |
| `daily_bias` | `sonnet` | 默认日内 / session 推理 tier |
| `session_bias` | `sonnet` | 与 daily 同 tier |
| `orderflow` | `haiku` | 低成本 / 高频 orderflow 解释 |
| `post_trade_review` | `sonnet` | trade 复盘 |
| `weekly_review` | `opus` | 周度复盘 |

本 spec **不变更** `routing` key（caller intent）和 tier short name 集合（`opus` / `sonnet` / `haiku`）。tier 命名延续 Anthropic 风格不是 Anthropic-only —— 它表达 "高 / 中 / 低" 三档质量×成本，是 provider-agnostic intent。

### 4.2 Tier → concrete model id 映射

每个 provider 自带 `tier_short → concrete model id` 映射表。映射在 transport 模块顶层 `dict[str, str]` 常量中固化，不进 `config/llm.yaml`（避免 ops 误改 model id 字符串影响调用合法性）。

DeepSeek mapping (本 spec 锁定)：

| tier_short | DeepSeek model id | 备注 |
| --- | --- | --- |
| `opus` | `deepseek-reasoner` | 推理模型（v4 pro reasoner 系列） |
| `sonnet` | `deepseek-chat` | 通用 chat 模型（v4 pro chat 系列） |
| `haiku` | `deepseek-chat` | DeepSeek v0 不细分低 tier；与 `sonnet` 同 model |

设计决策：

- DeepSeek 当前公开 model id 是 `deepseek-chat` 与 `deepseek-reasoner`。传闻 v4 pro 走 `deepseek-chat` endpoint（v3.x 时代命名延续），按当前公开 API 锁这两个 id。如 DeepSeek 后续公开 `deepseek-v4-pro` 显式 model id，由 `INN-EXEC` 实施 PR 同步更新该常量并保留 fallback。
- `haiku` 暂复用 `deepseek-chat`：DeepSeek 单价已远低于 Anthropic Haiku，再分 tier 收益有限。orderflow 高频请求的真正成本控制走 caching / 频率，不靠 tier 切换。
- 当 `LLMClient` 对 DeepSeek dispatch 时遇到未知 tier，按现有逻辑 default 到 `sonnet`（即 `deepseek-chat`），warnings log 记 unknown tier。

Anthropic mapping 保持现有：`opus -> claude-opus-4-1`、`sonnet -> claude-sonnet-4-6`、`haiku -> claude-haiku-4`。

Gemini mapping 保持现有：单 model `gemini-2.5-pro`，不分 tier。

### 4.3 `config/llm.yaml` provider 块升级

新 shape (锁定)：

```yaml
providers:
  primary: deepseek
  fallback_chain: [anthropic_primary, anthropic_backup, gemini]
```

旧 shape (`primary: anthropic`, `fallback_chain: [anthropic_backup, gemini]`) 由 `INN-EXEC` 实施时迁移到新 shape；`LLMProviderConfig.primary` 字段值合法集扩展为 `{deepseek, anthropic_primary, anthropic_backup, gemini}`。

`LLMClient.from_default_config` 必须按 `providers.primary + providers.fallback_chain` 顺序组装 `_ProviderEntry` 列表（当前实现是写死的 `[primary, backup, gemini]` —— `INN-EXEC` 必须改成读 yaml 顺序，否则 yaml 改了行为不变会让运维无法切换）。

---

## 5. Fallback Semantics

调用方 `await client.complete(...)` 一次调用的 fallback 流程（已存在，本 spec 仅显式化）：

1. 按 `providers.primary` + `providers.fallback_chain` 顺序遍历 provider。
2. 缺 `api_key` 的 provider 直接 skip（debug log），不算 attempt。
3. 每个 provider 重试 `max_retries` 次 transient error（`_TransientLLMError`），retry 之间无 sleep / 无 backoff（v0 状态保留）。
4. 非 transient error（auth / 4xx / parse error）立刻 break 进入下一个 provider。
5. fallback chain 全部 exhaust 后抛 `LLMClientError(f"All providers exhausted (last error: ...)")`。Caller `DailyBiasEngine` 捕获 `LLMClientError`，返回 `BiasDirection.NEUTRAL` + warnings（fail-safe，SOP "stillness is king"）。

显式 invariant：

- transport 不允许把"看起来像成功"的空响应（`text=""`）当成功返回。Empty `text` 必须抛 `_TransientLLMError`（触发 retry，下一 provider 兜底）。
- caller 不允许 catch `LLMClientError` 之外的异常并继续 trade —— `DailyBiasEngine` / 后续 engine 必须 fail-safe 到 NEUTRAL bias / 拒绝生成 plan，不允许吞异常假装拿到了结果。
- 切换 primary 不应改变 caller 接口（`DailyBiasEngine` 不需要改，本 LEAD 已在 §1 不变量锁定）。

未来扩展：retry backoff、per-provider timeout override、circuit breaker 不在 v0 范围；提 CCR 后再做。

---

## 6. Caching Policy

权威设计源：`docs/m2/production_tech_stack.md` §2.2 (Cache + Pub-Sub = Redis) / §2.4 (LLM Gateway)。本节是 LLM-side 接入契约，不重写技术选型决策。

### 6.1 两层正交 cache

LLM transport 同时使用两层语义不同的 cache。两者独立工作，命中 / 未命中互不影响：

| 层 | 目的 | 命中收益 | provider 适用 | 字段 |
| --- | --- | --- | --- | --- |
| **Redis shared response cache** | 整个 `LLMResponse` 结果 cache，命中后**完全跳过 LLM 调用** | 节省 LLM 调用成本 + latency 降到 ~ms | 全 provider 共用 | `LLMResponse.response_cache_hit` |
| **Anthropic prompt prefix cache** | system block 走 Anthropic ephemeral cache，**仍调用 LLM**，但 input token 计费打折 | 节省 input token cost | 仅 `anthropic_primary` / `anthropic_backup` | `LLMResponse.prompt_cache_hit` |

DeepSeek / Gemini 服务端的 prompt prefix cache（如有）由 SDK 透明享受，不在本节契约表面化。

### 6.2 Redis shared response cache 契约

**Key**:

```text
cache:llm:{tier_short}:{prompt_sha256}
```

- `tier_short` 是 §4.1 的短 tier (`opus` / `sonnet` / `haiku`)。**不**用 caller intent (`daily_bias`) 因为 caller-intent 可能多对一（`daily_bias` 与 `session_bias` 都映射 `sonnet`），共享缓存能跨 caller 命中。
- `prompt_sha256` = `hashlib.sha256((system + "\n---\n" + user).encode("utf-8")).hexdigest()`。`system` 与 `user` 各自先 strip 末尾空白后再拼接，避免空白引起 hash 漂移。
- 命名空间 `cache:llm:` 是 production_tech_stack §2.2 锁定的全局 LLM 命名空间，与 `events:scheduler:` / `queue:notif:` 隔离。
- key 不含 `provider` —— 同一 prompt + 同一 tier 跨 provider 命中是有意设计：DeepSeek 答完 cache 住后，Anthropic 切回也直接命中 cache，避免重复支出；`LLMResponse.provider` 反映**当初产生此响应的 provider**（cache 写入时记录），不反映"如果现在调用会用哪个 provider"。

**TTL** by tier:

| tier_short | TTL | 对应 caller intent | 频率参考 (`config/schedule.yaml`) |
| --- | --- | --- | --- |
| `opus` | 24h | `weekly_bias` / `weekly_review` | weekly cron, 一周内复用合理 |
| `sonnet` | 24h | `daily_bias` / `post_trade_review` | daily cron `0 0 * * *` |
| `sonnet` (session 子档) | 4h | `session_bias` | session cron `0 2/7/13 * * *` (London / NY AM / NY PM 间隔 4-5h) |
| `haiku` | 15min | `orderflow` | orderflow cron `*/15 * * * *` |

注意 `sonnet` 一档对应两个不同 TTL（24h vs 4h），需要在 cache 写入侧按 caller intent 区分。实施方案：

- key 仍用 `tier_short`，避免每次升级 caller intent 都改 key 格式。
- TTL 由 `LLMClient.complete(...)` 根据 `model_tier` (caller intent) + cache TTL 表查表后传给 redis `SET ... EX <seconds>`。表落到 `LLMConfig.cache_ttl_seconds_per_tier` 字段（yaml 新增），见 §6.4。

**Value**:

JSON-encoded `LLMResponse` (Pydantic `model_dump_json()`)。读出时 `LLMResponse.model_validate_json(value)` 还原。`response_cache_hit` 在写入时为 `False`（写时是新鲜响应），读出后 transport 把它改写为 `True` 再返回 caller。

**Lookup / write 流程**:

```python
async def complete(...):
    cache_key = f"cache:llm:{tier_short}:{prompt_sha256}"
    if prompt_cache:
        cached = await cache.get(cache_key)
        if cached is not None:
            response = LLMResponse.model_validate_json(cached)
            return response.model_copy(update={"response_cache_hit": True})

    response = await dispatch_to_provider(...)   # §5 fallback chain
    if prompt_cache and response.text:
        ttl = config.cache_ttl_seconds_per_tier[model_tier]
        await cache.setex(cache_key, ttl, response.model_dump_json())
    return response
```

要求：

- `prompt_cache=False` 时跳过 lookup 与 write（caller 显式声明本次不缓存，例如 backtest 调试或 contract test）。
- 空 `text` 不写 cache（避免污染：transport §2 要求 empty `text` 已抛 `_TransientLLMError`，正常路径不会到达 write 分支；double-check 兜底）。
- cache lookup 失败（Redis down / connect error）必须**降级为 cache miss + 警告 log**，不抛错；fallback chain 仍正常执行。spec §1 不变量 —— transport 不允许吞异常假装拿到结果，但 cache layer fail-open 是合理 degraded 模式。
- cache 写入失败同样降级 + 警告 log，不影响本次响应返回 caller。

### 6.3 Cache layer 注入接口

`LLMClient` 不直接 `import redis`。它依赖一个 cache layer Protocol：

```python
class LLMCacheLike(Protocol):
    async def get(self, key: str) -> str | None: ...
    async def setex(self, key: str, ttl_seconds: int, value: str) -> None: ...
    async def aclose(self) -> None: ...
```

具体实现：

- 生产路径：`src/ict_trader/cache/redis_client.py` 提供 redis-py async singleton（production_tech_stack §2.2 锁定文件位置）。`adapters/llm/redis_cache.py` 是 LLM 专用 wrapper（namespace 校验 + JSON 编解码）。`LLMClient.from_default_config` 自动装配。
- 单测路径：`fakeredis>=2.20` 提供 in-memory Redis-compatible 实现，`LLMClient(config=..., providers=..., cache=fakeredis_async)`。所有 cache 行为（lookup / hit / miss / TTL expire / 写降级）必须有 fakeredis 单测覆盖。
- caller 显式 disable：`LLMClient(..., cache=None)` —— 完全跳过 cache，此时 `response_cache_hit` 永远 `False`。

### 6.4 `config/llm.yaml` 新增 caching 块

`v0.1` shape:

```yaml
caching:
  enabled: true
  redis_url_env: REDIS_URL              # 读 .env REDIS_URL；不在 yaml 里写明文 URL
  key_namespace: "cache:llm:"           # 锁定 namespace, ops 不应改
  ttl_seconds_per_tier:
    weekly_bias: 86400        # 24h
    weekly_review: 86400      # 24h
    daily_bias: 86400         # 24h
    post_trade_review: 86400  # 24h
    session_bias: 14400       # 4h
    orderflow: 900            # 15min
  prompt_prefix_cache:        # 仅 Anthropic 走 ephemeral marker
    anthropic_ephemeral_keep_alive_seconds: 240
```

旧 `caching: { enabled, keep_alive_interval_seconds: 240 }` 由 INN-EXEC 迁移到上述 shape。`LLMCachingConfig` Pydantic 类同步扩展（`extra="forbid"` 保留，迁移期 INN-EXEC 必须把所有 yaml load 路径切到新 shape）。

### 6.5 与 Anthropic prompt prefix cache 的关系

Anthropic `cache_control: ephemeral` marker 仍由 `_call_anthropic` transport 在调用 LLM 时附加（不变）。它的作用：

- 输入 token 计费打折（5min TTL，Anthropic 服务端管理）。
- 不替代 §6.2 的 Redis response cache：即使 prompt prefix 命中，仍要走完整的 LLM round-trip 拿响应。Redis cache 命中则**完全跳过** LLM round-trip。

两层 cache 命中互不依赖：

- Redis cache hit + Anthropic prefix cache N/A（没调 LLM）→ `response_cache_hit=True, prompt_cache_hit=None`。
- Redis cache miss + Anthropic prefix cache hit → `response_cache_hit=False, prompt_cache_hit=True`。
- 两层都 miss → 都 `False` / `None`。
- 两层都 hit → 不可能，`response_cache_hit=True` 时不会进 LLM transport。

DeepSeek / Gemini 时 `prompt_cache_hit=None`（provider 不报）。

### 6.6 已知约束 / future work

- v0.1 不实现 cache invalidation hook（prompt 文件改了 cache 不主动失效，依赖 `prompt_sha256` 自动 diverge）。如未来 prompt 改版需要立刻清掉旧 cache，由运维 `redis-cli FLUSHDB` / 或加 `prompt_version` 进 key（CCR 触发条件）。
- v0.1 不实现 cache stampede 保护（同 prompt 同时 N 个 caller miss 都打 LLM）。当前 caller 频率（cron 驱动单 caller per tier per slot）天然不会并发同 prompt；future 多 caller 场景再加锁。
- cache TTL 表硬编码在 yaml 是有意：跨 caller 的 cache 行为可观察、可由 ops 统一调整，不让单个 caller 自带 TTL 飘移。
- response cache 不存到 SQLite（production_tech_stack §2.1 SQLite 用于 trade history / migration / persistent state，不是 ephemeral cache）。Redis down 时整个 cache layer fail-open。

---

## 7. Cost / Token Telemetry

`LLMResponse` 已暴露 `provider` / `model` / `input_tokens` / `output_tokens` / `prompt_cache_hit`，本 spec 把 telemetry surface 锁定如下：

每次成功 `complete(...)` 调用，`LLMClient.complete(...)` 必须 emit 一条结构化 log 事件：

```jsonc
{
  "event": "llm.call",
  "provider": "deepseek",                  // §3 registry 名称; cache hit 时 = 当初产生此响应的 provider
  "model": "deepseek-chat",                // concrete model id
  "model_tier": "daily_bias",              // caller intent
  "tier_short": "sonnet",                  // §4.1 短 tier (= cache key 的 tier 段)
  "input_tokens": 1234,                    // null when provider 不报或 cache hit (回填命中条目原始值)
  "output_tokens": 567,                    // null when provider 不报或 cache hit (回填命中条目原始值)
  "prompt_cache_hit": false,               // Anthropic ephemeral prefix cache; null when provider 不报
  "response_cache_hit": false,             // Redis shared response cache; v0.1 新增, true 时本次未调 LLM
  "latency_ms": 1820,                      // wall clock from dispatch (含 cache lookup) to LLMResponse return
  "attempt": 1,                            // provider 内部第几次 retry (1-based); cache hit = 0
  "fallback_index": 0                      // provider 在 fallback chain 中位置 (primary=0); cache hit = -1
}
```

### 7.1 emit 责任

v0 范围：transport 只**返回** `LLMResponse`，**不直接写 log**。`LLMClient.complete(...)` 在 dispatch 成功后统一 emit 一次（拿到 `latency_ms` / `attempt` / `fallback_index` 完整 context），失败重试 / fallback 切换时也 emit `llm.call_failed` 事件（结构同上，多一个 `error_class` / `error_message` 字段）。

`DailyBiasEngine` / 后续 caller 不直接 emit `llm.call`（避免重复），但可以 emit 业务事件 `daily_bias.run` 携带本次 LLM 响应摘要。

### 7.2 与 Q8 Observability Batch 的关系

Q8 观测批次（已升级为 P0，见 production_tech_stack §4 / §5）会增加 `prometheus_client` metric。本 spec 提前锁定 log event shape，Q8 实施时只需把 logger 桥到 metrics emitter，不再改 transport。预期 metric：

- `llm_calls_total{provider,model,tier_short,outcome}` Counter — `outcome` 含 `success` / `cache_hit` / `transient_fail` / `non_transient_fail` / `chain_exhausted`
- `llm_tokens_total{provider,model,tier_short,direction}` Counter — `direction` ∈ `{input, output}`，cache hit 时仍按命中条目原始值累计
- `llm_call_latency_seconds{provider,model,tier_short,outcome}` Histogram
- `llm_cache_hit_ratio{tier_short}` Gauge / Counter — 由 `response_cache_hit` 字段聚合
- `llm_call_cost_dollars{provider,model,tier_short}` Counter — Q8 实施时引入 cost-table fixture 由 metrics emitter 计算（cost USD 不在 transport 算，避免 SDK 漂移）。

注：cache_hit 路径不增加 `llm_call_cost_dollars`（cache hit = $0 incremental）。

---

## 8. Env Var / Secret Convention

锁定 env var 集合：

| env var | required when | 用途 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | `providers.primary == deepseek` 或 chain 含 `deepseek` | DeepSeek 主 key |
| `ANTHROPIC_API_KEY` | chain 含 `anthropic_primary` | Anthropic primary key |
| `ANTHROPIC_BACKUP_API_KEY` | chain 含 `anthropic_backup` | Anthropic backup key |
| `GEMINI_API_KEY` | chain 含 `gemini` | Gemini fallback key |
| `REDIS_URL` | `caching.enabled == true` | Redis connection URL (v0.1 新增, 由 §6 Redis cache layer 读取); 缺失或连接失败时 cache layer 降级 fail-open, 不阻塞 LLM 调用 |

不变量：

1. **secret 永远不进 git**。`.env` 在 `.gitignore`；`.env.example` 只放 placeholder。`INN-EXEC` 必须确认 `.gitignore` 仍 cover `.env`，PR 不得包含真实 key。
2. log / `LLMResponse` / 异常字符串不得回显 api key 全文。`LLMClientError` / `_TransientLLMError` message 必须不含 secret（SDK 默认行为已经如此，但 transport 不得自行把 `e.args` 拼上 api key 上下文）。
3. provider 缺 `api_key` 时 dispatch 阶段 skip（debug log），不抛异常 / 不在 cli 启动时崩。这让用户可以只配 DeepSeek 跑 paper，不强制配 Anthropic / Gemini。
4. preflight 工具 (`provider_preflight.py` 已有的 fixture-only preflight) 不读 env / 不 touch network；任何新引入的 "online provider preflight" 必须放在新模块，不污染现有 `provider_preflight.py` offline 语义。

---

## 9. 与 M1 contracts 的关系

- 本 spec 不修改 `docs/m1/contracts.md` 中任何 §1–§9 的 domain contract。
- 本 spec 不修改 `MarketNarrative` / `TradingPlan` / `DailyBiasOutput` 字段或语义；DailyBiasEngine 接 DeepSeek 后产出 `DailyBiasOutput` shape 不变。
- 本 spec 引入的 `LLMResponse.provider` 取值集合 (§3 registry) 是 transport-internal observable，对 M1 domain consumer 透明。

如未来需要把 `provider` / `model_tier` 持久化到 `MarketNarrative` 或 `TradeReview`（用于复盘溯源），必须先提 CCR。

---

## 10. 实施切分（接 INN-EXEC）

`INN-EXEC` 写域：

- `src/ict_trader/adapters/llm/client.py` —— 扩 `_call_deepseek` + `_DEEPSEEK_MODEL_MAP`；修正 `LLMResponse.provider` 取值；新增 `LLMResponse.response_cache_hit` 字段；`LLMClient.complete(...)` 内部串接 Redis cache lookup → dispatch → write 流程 (§6.2)；统一 emit `llm.call` 结构化 log (§7)
- `src/ict_trader/adapters/llm/redis_cache.py` (新建) —— 实现 `LLMCacheLike` Protocol (§6.3) 的 Redis 适配器：JSON 编解码 + namespace 校验 + fail-open；不直接管理连接池（连接由 `cache.redis_client` 提供）
- `src/ict_trader/cache/redis_client.py` (新建, 共享基础设施) —— redis-py async singleton (production_tech_stack §2.2 锁定文件位置)。本 INN-EXEC 提供最小可用版本 (单连接 + healthcheck + `aclose`)；后续 `INN-redis` (production_tech_stack §5 item 3) 由 `ict-trading-flow` 重构扩展为支持 queue + pub-sub。INN-redis spec 阶段必须显式声明此 file 已存在并要扩展，避免双方写撞。
- `src/ict_trader/cache/__init__.py` (新建)
- `src/ict_trader/adapters/llm/__init__.py` —— re-export `LLMCacheLike`；其他 public 名称尽量不变
- `config/llm.yaml` —— `providers.primary: deepseek` + 新 fallback chain；`caching` 块迁移到 §6.4 新 shape (含 `redis_url_env` / `key_namespace` / `ttl_seconds_per_tier` / `prompt_prefix_cache`)
- `.env.example` —— 新增 `DEEPSEEK_API_KEY=` placeholder；确认已有 `REDIS_URL=redis://localhost:6379/0`
- `pyproject.toml` —— 加 `openai>=1.30` 依赖；确认 `redis>=5.0` 已存在（production_tech_stack §3 已 dep）；新增 `fakeredis>=2.20` 进 `dev` / `test` extra
- `tests/unit/adapters/llm/` —— fake `_ProviderEntry` 测试覆盖：yaml-driven 顺序、新 provider name 字段、fallback chain、telemetry log shape；fakeredis 测试覆盖：cache miss → dispatch → write、cache hit → 不调 LLM、TTL by tier (使用 fakeredis time-travel)、Redis down → fail-open、`prompt_cache=False` 跳 cache、`text=""` 不写 cache、`response_cache_hit` 字段语义
- `tests/unit/cache/` (新建) —— `redis_client` 单例 init / aclose 测试，使用 fakeredis

`INN-EXEC` 不得动：

- `src/ict_trader/bias_engine/daily.py` 业务逻辑（`LLMResponse` 解析路径不变；新增 `response_cache_hit` 字段 caller 可读但**不基于此做业务判断**——caller transparency 不变量 §1.2）
- `src/ict_trader/planning/` 任何业务模块
- `src/ict_trader/adapters/llm/recorded_response.py` / `provider_preflight.py`（这些是 fixture/offline preflight，与 online provider / Redis cache 解耦；任何"online provider preflight"必须放新模块）
- `MarketNarrative` / `TradingPlan` / `DailyBiasOutput` contract
- 真实 `.env` （只动 `.env.example`）
- Redis pub-sub / queue / scheduler event bus 用法（属于 INN-redis 后续 spec / impl scope；INN-EXEC 只用 KV cache）
- SQLite / Alembic（INN-storage scope）
- APScheduler（INN-scheduler scope）

`INN-EXEC` 验收门：

- `pytest tests/unit/adapters/llm/ tests/unit/cache/ tests/unit/bias_engine/` 全 pass，含上述 fakeredis 矩阵
- `pytest tests/acceptance` 不退化
- 本地用真 `DEEPSEEK_API_KEY` + 本地 Redis (Docker `redis:7-alpine` 一行起) 跑一次 `DailyBiasEngine.run(...)` smoke：第一次 cache miss → DeepSeek 真调，`response_cache_hit=False`；立刻第二次同 prompt → `response_cache_hit=True`，无 LLM round-trip，latency < 50ms。Evidence 写到 `INN-EXEC` 完成 comment。
- 关掉本地 Redis 再调一次：cache layer fail-open，warning log 出现，DeepSeek 真调成功，`response_cache_hit=False`。
- README / runbook 不在本批次更新（后续 doc-sync issue 统一）。

CCR 触发条件：

- 任何修改 `LLMResponse` 字段集 / 语义（`response_cache_hit` 是本 spec v0.1 已锁，不算 CCR；后续再加字段必须 CCR）。
- 任何把 provider observable 暴露到 `MarketNarrative` / `TradingPlan` / `TradeReview`。
- 引入 cache key invalidation hook / `prompt_version` segment / cache stampede 锁。
- 引入新 `model_tier` (`reasoner` / `v4_pro`) 改变 `routing` key 命名集合或 §4.1 `tier_short` 集合。
- Redis cache layer 增加 pub-sub / queue 用法（不在 INN-EXEC scope；属于 INN-redis spec）。
- transport 间共享 state（如全局 token bucket、跨 provider 状态机）。

---

## 11. 已知未决项 (out-of-scope, defer to future issue)

1. retry backoff / 超时 per-provider override：production_tech_stack §2.4 已选 `tenacity` + `circuitbreaker`，但本 spec 不锁参数；INN-EXEC 在 §5 fallback semantics 之外**不实现** tenacity / circuitbreaker（避免与未来 LLM Gateway hardening issue 撞 scope）。tenacity / circuitbreaker / rate limit guard 由后续 LLM Gateway hardening spec 落地。
2. cost USD 计算与 budget guardrail：留给 Q8 observability batch（已升 P0）。
3. provider health probe：未来 scheduler 实施 (`INN-scheduler`) 时讨论是否需要 health check job。
4. 非 OpenAI-compatible 新 provider（如直接用 DeepSeek 自家 SDK 而非 openai SDK）：除非 OpenAI-compatible endpoint 出问题，不切。
5. async streaming (`stream=True`)：v0.1 用同步完整响应；DailyBiasEngine 无 streaming 需求。
6. provider 选择动态化（按 cost / latency 自适应路由）：明确不做，违反 Decision #21 transport-only 原则。
7. cache invalidation / `prompt_version` 分段 / cache stampede 锁：见 §6.6；CCR 触发条件之一。
8. cache 层 pub-sub / queue：不在本 spec scope，属于 `INN-redis` spec。本 spec 仅锁 KV response cache 用法。
