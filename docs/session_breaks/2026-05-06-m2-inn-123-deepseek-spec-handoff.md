# M2 INN-123 DeepSeek v4 pro LLM Provider Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Dispatched by: Main Session Claude
- Issue: `INN-123 [M2][LEAD] DeepSeek v4 pro LLM provider spec`
- Branch: `m2-inn-123-deepseek-llm-provider-spec`
- Baseline: `ab48a01` (`M2 production-grade tech stack selection (full layer-by-layer) (#62)`)
- Current task time: `2026-05-06T00:05:26+08:00` / 2026-05-06 00:05:26 CST
- Scope: spec-only (provider contract + INN-EXEC draft)；不触 src 业务代码、不改 `.env`、不创建执行 issue。

Revision history:

- v0 (2026-05-05 23:55 CST)：初版 spec，caching v0 不为非 Anthropic provider 实现 client-side cache。PR #63 提交。
- v0.1 (2026-05-06 00:05 CST)：Main Session Claude reviewer 修正 (`6040253b-...` comment) + production tech stack §2.2 / §2.4 锁定后，caching 重写为 Redis-backed cross-provider shared response cache，TTL by tier，fakeredis 单测。spec §6 + §10 INN-EXEC scope 同步更新。Self-question Q1.2 答案重写。

---

## 1. Self-question Answers (Patrick 2026-05-05 reinforcement)

### Q1.1 当前 LLM client 设计是否能容纳 DeepSeek 而不破坏 Anthropic / Gemini 现有 fallback chain？

**能，但需要两处微调实施**。

`src/ict_trader/adapters/llm/client.py` 的核心抽象已经是 provider-agnostic：

- `_ProviderCallable` Protocol (line 136-145) 接受 `system / user / model / timeout_seconds / prompt_cache` 五个 keyword args，DeepSeek transport 直接实现即可。
- `_ProviderEntry` (line 148-160) 是统一 fallback slot，`api_key` 为 `None` 时被 dispatch 时 skip，所以 deploy 只配 DeepSeek key 也能跑。
- `LLMClient.complete(...)` (line 237-292) 已做 per-provider retry → fallback chain 切换 → 全 fail 抛 `LLMClientError`，DeepSeek 加进来不需要改算法。
- `LLMResponse` (line 108-128) 是 provider-agnostic 输出 envelope，DeepSeek 解析后填同一字段即可。

需要的两处变更（写入 spec §3 / §4.3）：

1. `LLMClient.from_default_config` (line 194-231) 当前**写死**组装 `[anthropic_primary, anthropic_backup, gemini]`。这是 spec gap —— `config/llm.yaml` 改 `providers.primary` / `fallback_chain` 后行为不会跟着变。`INN-EXEC` 必须改成 yaml-driven 顺序组装，否则 yaml 升级无效。
2. `LLMResponse.provider` 现在被 Anthropic transport 写成字符串字面量 `"anthropic"`（line 392）—— 不区分 primary / backup。telemetry 拿不到精确 provider 归因。spec §3 要求 `INN-EXEC` 同时把 transport 写入 provider name registry (`anthropic_primary` / `anthropic_backup` / `deepseek` / `gemini`)。这是非破坏性 string 字面量变更（`DailyBiasEngine._parse_response` 不读这字段做语义判断）。

**结论：架构容得下；client.py 的 yaml-driven 组装与 provider name 归因是必要 fix，不是新增复杂度。**

---

### Q1.2 DeepSeek 没有 `cache_control` ephemeral marker，caching 怎么办？(v0.1 重写)

**Caching 走 Redis：所有 provider 共用一层 Redis response cache，按 tier TTL；不依赖任何 provider 专有 cache 特性**。详见 spec §6 + production_tech_stack.md §2.2 / §2.4。

权威决策来自 `docs/m2/production_tech_stack.md` §2.2 / §2.4 与 Main Session Claude reviewer 修正 (issue `INN-123` comment `6040253b-...` 2026-05-05 16:01 UTC)：

1. **架构定位**：从 day one 就上 Redis (production_tech_stack §4 撤销了之前 Q4 "in-memory + jsonl" 方向)。LLM response cache 是 Redis 多用途之一 (其他：scheduler event bus / notification retry queue / 跨 engine 状态共享)。本 spec 只用 KV cache，不碰 pub-sub / queue (留 INN-redis)。
2. **两层正交 cache** (spec §6.1)：
   - **Redis shared response cache** (跨 provider, 全 caller, 命中即跳 LLM)：key = `cache:llm:{tier_short}:{prompt_sha256}`；TTL by tier (`weekly` 24h / `daily` 24h / `session` 4h / `orderflow` 15min)。`LLMResponse.response_cache_hit` 字段表示。
   - **Anthropic prompt prefix cache** (单 provider, input token 折扣, 仍调 LLM)：现有 `cache_control: ephemeral` marker 保留。`LLMResponse.prompt_cache_hit` 字段表示。
3. **DeepSeek 处理**：transport 不需要做特殊 caching 处理 (服务端自带 prefix cache 透明享受)；Redis response cache 在 `LLMClient.complete(...)` 层处理，对 DeepSeek transport 透明。
4. **跨 provider 共享 cache**：key 不含 `provider`，DeepSeek 答完 cache 住后切回 Anthropic 也直接命中。`LLMResponse.provider` 反映**当初产生此响应的 provider**。
5. **fail-open**：Redis down → cache layer 降级 + warning log，不阻塞 LLM 调用。
6. **测试**：fakeredis>=2.20 单测覆盖 cache miss / hit / TTL / fail-open / `prompt_cache=False` 跳过 / 空 text 不写。
7. **scope 边界**：INN-EXEC 创建最小可用 `src/ict_trader/cache/redis_client.py` (production_tech_stack §2.2 锁定文件位置) 与 `adapters/llm/redis_cache.py` LLM 专用 wrapper；future `INN-redis` issue 由同 owner (`ict-trading-flow`) 扩展该 singleton 支持 pub-sub + queue，不重写文件。spec §10 显式 declare 该 file 共享所有权，避免 INN-redis spec 阶段双方写撞。
8. **CCR 触发**：cache key 加 `prompt_version` 分段 / 加 cache stampede 锁 / cache 层加 pub-sub / queue 用法 → 都要 CCR。

旧 v0 答案 ("v0 不为非 Anthropic provider 实现 client-side cache") 已 obsolete，仅保留在 revision history 中。

---

### Q1.3 `routing` per tier 当前是 `opus` / `sonnet` / `haiku`，DeepSeek 要不要也分 tier？`deepseek-chat` / `deepseek-reasoner` / `deepseek-v4-pro` 怎么 map？

**保留 `opus` / `sonnet` / `haiku` 三档 tier 命名（provider-agnostic intent，不是 Anthropic-only）；DeepSeek 当前公开 model id 只有两个（`deepseek-chat` 与 `deepseek-reasoner`），把 `haiku` 复用 `deepseek-chat`**。

锁定 mapping (spec §4.2)：

| tier_short | DeepSeek model id |
| --- | --- |
| `opus` | `deepseek-reasoner` |
| `sonnet` | `deepseek-chat` |
| `haiku` | `deepseek-chat` |

理由：

1. tier 命名表达"高 / 中 / 低"质量×成本三档 caller intent，是 provider-agnostic 抽象。换 provider 不应该让 caller 改 yaml routing key。`config/llm.yaml routing` 区段保持原样。
2. DeepSeek 公开 API 只暴露 `deepseek-chat` / `deepseek-reasoner` 两个 model id（`https://api.deepseek.com/v1`）。`deepseek-v4-pro` 是 v4 pro 时代的内部代号 / 营销命名，OpenAI-compatible endpoint 的 model 字段仍走 `deepseek-chat`。如官方后续公开 `deepseek-v4-pro` 显式 model id，由 `INN-EXEC` PR 同步更新该 mapping 常量。
3. DeepSeek 单价已经远低于 Anthropic Haiku；orderflow 高频调用真正成本控制走 caching / 频率（spec §6）+ 后续 Q5 scheduler 频率门，不靠在 DeepSeek 内部再细分 tier。
4. tier dispatch 用 `dict[str, str]`（transport 模块顶层常量），不进 yaml —— 避免运维误改 model id 字符串影响调用合法性 (spec §4.2)。

未来若 DeepSeek 公开多 tier 价格 / 显式 v4 pro model id，扩 `_DEEPSEEK_MODEL_MAP` 即可。这种扩展不需要 CCR（不改 caller-facing tier 集合）。

---

## 2. Step 1 现状调研（引行号）

引用基线：`src/ict_trader/adapters/llm/client.py @ 51906be`。

### 2.1 `LLMProviderConfig.primary` 现支持哪些值？fallback_chain 接受哪些？换 primary 改哪几行？

- `LLMProviderConfig` (client.py line 68-74)：`primary` field 类型是 `str`（无 enum 验证），default `"anthropic"`；`fallback_chain` 是 `list[str]`，default `["anthropic_backup", "gemini"]`。Pydantic `extra="forbid"` 防止 yaml 多写字段。
- 当前**没有合法集校验**。本 spec §4.3 要求 `INN-EXEC` 把合法集扩展为 `{deepseek, anthropic_primary, anthropic_backup, gemini}` 并在 `LLMClient.from_default_config` 里按 yaml 顺序组装 `_ProviderEntry`。
- 换 primary 真正影响的代码点是 `LLMClient.from_default_config` (line 212-230)：当前**写死**三个 `_ProviderEntry`，跟 yaml `providers.primary / fallback_chain` 解耦。换 primary 必须改这一段为 "读 `config.providers.primary` + `config.providers.fallback_chain`，依次按 name 实例化对应 transport"。

### 2.2 `_call_anthropic` / `_call_gemini` 的 signature 与返回 shape？新 `_call_deepseek` 必须 conform 什么 protocol？

- `_call_anthropic` (line 344-398)：keyword-only 参数 `system / user / model / timeout_seconds / prompt_cache`，返回 `LLMResponse`。lazy import `from anthropic import AsyncAnthropic`（避免 dev box 缺依赖时 import 失败）。`prompt_cache=True` 时给 system block 加 `cache_control: ephemeral`。读 `usage.cache_read_input_tokens` / `usage.input_tokens` / `usage.output_tokens`。`asyncio.wait_for(timeout_seconds + 5)` 包一层；`TimeoutError` → `_TransientLLMError`。
- `_call_gemini` (line 401-439)：同 keyword-only signature；忽略 `prompt_cache` 参数（v0 Gemini 不接 cache）；用 `asyncio.to_thread` 包同步 SDK；`prompt_cache_hit=None`。
- 新 `_call_deepseek` 必须 conform `_ProviderCallable` Protocol (line 136-145)：keyword-only 五个参数，返回 `LLMResponse`。spec §2 / §3 锁定：lazy import `openai>=1.30`，`AsyncOpenAI(api_key=..., base_url="https://api.deepseek.com/v1")`，超时同 `wait_for(timeout_seconds + 5)`，rate-limit / 5xx 抛 `_TransientLLMError`，4xx auth / billing 直接抛非 transient。

### 2.3 DailyBiasEngine 调 client 的代码点在哪？需要改吗？

- `src/ict_trader/bias_engine/daily.py` (line 209 / 230)：`__init__(*, llm_client: LLMClient, ...)` + `await self._llm.complete(system=..., user=..., model_tier="daily_bias", prompt_cache=True)`。
- `LLMClientError` 捕获 (line 236-243)：fail-safe 到 `BiasDirection.NEUTRAL` + warnings。
- **不需要改**。DailyBiasEngine 不感知 provider 身份，拿到 `LLMResponse` 后只读 `text`（用 `_parse_response` 做 JSON 解析）。spec §1 invariant 1 / 2 锁定 caller transparency。

### 2.4 `provider_preflight` 当前对 Anthropic / Gemini 做什么 preflight？DeepSeek 需要类似的 preflight 吗？

- `src/ict_trader/adapters/llm/provider_preflight.py` 是 **offline fixture preflight**：验 `OfflineLLMProviderPreflight` envelope + `RecordedLLMNarrativePrompt` / `RecordedLLMNarrativeResponse` 一致性。它**不读**任何 env / network / SDK / api key（line 1-7 module docstring 显式声明）。
- `_is_forbidden_provider_key` (line 367-395) 黑名单含 `api_key` / `secret` / `token` / `credential` / `raw_*`，redaction gate 防止 fixture 渗漏 provider 私有字段。
- DeepSeek **不需要**修改这个文件 —— 它是 fake / recorded fixture preflight，与 online provider transport 解耦。spec §8 不变量 4 显式禁止 `INN-EXEC` 触碰。
- 若未来需要 "online provider preflight"（启动前 ping DeepSeek `/v1/models`），必须放新模块（如 `online_provider_preflight.py`），不污染现有 offline 语义。**v0 不引入。**

### 2.5 caching 当前对 Anthropic 的 `cache_control` ephemeral marker 怎么用？换 DeepSeek 后这个 caching 还能用吗？(v0.1 修正)

- `_call_anthropic` (line 363-365)：`system_block = {"type": "text", "text": system}`，`prompt_cache=True` 时附加 `"cache_control": {"type": "ephemeral"}` (5min TTL，Anthropic 默认)。读 `usage.cache_read_input_tokens` 推 `prompt_cache_hit`。**v0.1 保留** —— 这是 input token 折扣 prefix cache，与 Redis response cache 正交。
- `config/llm.yaml caching.enabled: true` + `keep_alive_interval_seconds: 240` (4 分钟) —— **v0.1 新 shape** (spec §6.4)：增 `redis_url_env` / `key_namespace` / `ttl_seconds_per_tier` / `prompt_prefix_cache.anthropic_ephemeral_keep_alive_seconds`。INN-EXEC 必须把 yaml 全部 load 路径切到新 shape (Pydantic `extra="forbid"` 保留)。
- DeepSeek / Gemini 路径不发 marker，由 Redis response cache (跨 provider 共享) 提供等价 cost saving。
- Anthropic 退到 fallback chain 时 cache_control marker 继续发；如 Redis cache 已命中此 prompt，根本不会进入任何 provider transport。

---

## 3. Step 2 Spec 摘要 (v0.1)

完整 spec：`docs/m2/llm_provider_contract.md` (11 个章节)。

11 个锁定项：

| § | 锁定内容 |
| --- | --- |
| §1 | transport-only 不变量（不注入 prompt 内容）/ caller transparency / **cache provider-agnostic shared layer (Redis)** / telemetry as contract / env-var convention |
| §2 | `_ProviderCallable` Protocol + `LLMResponse` 字段集 (含 v0.1 新增 `response_cache_hit: bool`) / `None` vs `0` token 语义 / TimeoutError → `_TransientLLMError` / 不吞异常返回空 response |
| §3 | Provider name registry (`deepseek` / `anthropic_primary` / `anthropic_backup` / `gemini`) + 修正现有 `provider="anthropic"` 字符串字面量歧义 |
| §4 | tier short name 集合不变 (`opus` / `sonnet` / `haiku`) / DeepSeek mapping (`opus→reasoner`, `sonnet→chat`, `haiku→chat`) / yaml `providers.primary: deepseek` / fallback chain `[anthropic_primary, anthropic_backup, gemini]` |
| §5 | fallback semantics: skip 缺 key、retry transient、break non-transient、empty text 视为 transient、final exhaust 抛 `LLMClientError` |
| **§6** | **caching policy 重写 (v0.1)**: Redis-backed cross-provider shared response cache, key = `cache:llm:{tier_short}:{prompt_sha256}`, TTL by tier (24h / 24h / 4h / 15min), JSON-encoded `LLMResponse` value, fail-open when Redis down, `LLMCacheLike` Protocol 注入接口, fakeredis 单测, `caching` yaml 块新 shape (含 `redis_url_env` / `key_namespace` / `ttl_seconds_per_tier`), Anthropic prompt prefix cache (ephemeral) 与 Redis response cache 正交保留。指向 `production_tech_stack.md` §2.2 / §2.4 |
| §7 | telemetry log event shape (`event=llm.call`, 11 字段含 v0.1 新增 `tier_short` / `response_cache_hit`) + emit 责任在 `LLMClient.complete(...)` / 与 Q8 Prometheus metric (含 `llm_cache_hit_ratio`) 留接口 |
| §8 | env var registry (`DEEPSEEK_API_KEY` / `ANTHROPIC_API_KEY` / `ANTHROPIC_BACKUP_API_KEY` / `GEMINI_API_KEY` / **v0.1 新增 `REDIS_URL`**) + secret 不进 git / log / exception |
| §9 | 与 M1 contracts 关系：不修改任何 M1 domain contract 字段 |
| §10 | INN-EXEC 写域 (含 v0.1 新增 `cache/redis_client.py` 共享 singleton + `adapters/llm/redis_cache.py` + fakeredis test extra) / 不得动域 / 验收门 (含真 Redis smoke + Redis down fail-open smoke) / CCR 触发条件 |
| §11 | 已知未决项 (defer to future): tenacity / circuitbreaker / cost USD / cache invalidation / cache pub-sub / 非 OpenAI-compatible SDK / streaming / 动态路由 |

涵盖 issue 验收要求的 6 项：provider Protocol (§2) / routing (§4) / fallback (§5) / **caching policy (§6, v0.1 Redis)** / cost telemetry (§7) / env var convention (§8)。

---

## 4. Step 3 INN-EXEC 执行 issue Draft

**本 LEAD 不创建该 issue**。Main Session Claude 在 spec PR review / merge 后按下文 draft 创建。

```markdown
Title: [M2][FLOW] DeepSeek v4 pro provider + Redis response cache 实施
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-123 (本 spec issue) merge

## 目标

按 docs/m2/llm_provider_contract.md (v0.1) spec 把 DeepSeek 升为 LLMClient primary
provider，Anthropic primary / backup + Gemini 推到 fallback chain，DailyBiasEngine 和
后续 caller 透明享有新 chain；同时落地 Redis-backed cross-provider shared response
cache (production_tech_stack.md §2.2 / §2.4)，所有 caller 通过 LLMClient.complete(...)
透明享受 cache hit。

具体交付物：

DeepSeek transport:
- src/ict_trader/adapters/llm/client.py 新增 _call_deepseek transport
  + _DEEPSEEK_MODEL_MAP 常量 (opus→deepseek-reasoner, sonnet→deepseek-chat,
    haiku→deepseek-chat)
- LLMClient.from_default_config 改成 yaml-driven 顺序组装 _ProviderEntry
- LLMResponse.provider 取值切换到 spec §3 registry 名称
  (anthropic_primary / anthropic_backup / deepseek / gemini)
- LLMResponse.response_cache_hit: bool 字段新增 (默认 False)
- LLMClient.complete(...) 内部串接 cache lookup → dispatch → write 流程
  (spec §6.2)；统一 emit llm.call 结构化 log (spec §7, 11 字段含 tier_short
   + response_cache_hit)

Redis cache layer:
- src/ict_trader/cache/redis_client.py (新建, 共享基础设施) — redis-py async
  singleton；本 INN-EXEC 提供最小可用版本 (单连接 + healthcheck + aclose)；
  后续 INN-redis spec 由同 owner 扩展为 pub-sub + queue 复用此文件
- src/ict_trader/cache/__init__.py
- src/ict_trader/adapters/llm/redis_cache.py (新建) — 实现 LLMCacheLike
  Protocol (spec §6.3)：JSON 编解码 + namespace 校验 + fail-open
- src/ict_trader/adapters/llm/__init__.py — re-export LLMCacheLike

Config:
- config/llm.yaml: providers.primary: deepseek / fallback_chain:
  [anthropic_primary, anthropic_backup, gemini]；caching 块迁移到 spec §6.4
  新 shape (含 redis_url_env / key_namespace / ttl_seconds_per_tier /
  prompt_prefix_cache.anthropic_ephemeral_keep_alive_seconds)
- .env.example 新增 DEEPSEEK_API_KEY=；确认 REDIS_URL=redis://localhost:6379/0
  存在
- pyproject.toml 加 openai>=1.30；确认 redis>=5.0 (已 dep)；
  新增 fakeredis>=2.20 进 dev / test extra

Tests:
- tests/unit/adapters/llm/ — fake _ProviderEntry 覆盖：yaml-driven 顺序、
  provider name 字段、fallback chain、telemetry log shape、缺 key skip、
  empty text → transient
- tests/unit/adapters/llm/ — fakeredis 覆盖：cache miss → dispatch → write、
  cache hit → 不调 LLM (mock provider 断言不被 invoke)、TTL by tier
  (fakeredis time-travel)、Redis down → fail-open + warning log、
  prompt_cache=False 跳 cache、空 text 不写 cache、response_cache_hit
  字段语义、cache hit 时 LLMResponse.provider 反映原始 provider
- tests/unit/cache/ (新建) — redis_client singleton init / aclose 测试 (fakeredis)

## 输入

1. docs/m2/llm_provider_contract.md v0.1 (本 spec, 含 §6 Redis 详细契约)
2. docs/m2/production_tech_stack.md §2.2 / §2.4 (caching 与 LLM gateway 决策源)
3. docs/m2/architecture_questions_2026_05_05.md Q1
4. src/ict_trader/adapters/llm/client.py 现状
5. src/ict_trader/bias_engine/daily.py LLM 接入点 (caller 不需要改)
6. config/llm.yaml 现状
7. .env.example 现状 (REDIS_URL 已存在)
8. DeepSeek API docs https://api.deepseek.com/v1 (OpenAI-compatible)
9. redis-py async docs (https://redis.readthedocs.io/en/latest/)
10. fakeredis>=2.20 docs (https://github.com/cunla/fakeredis-py)

## 负责范围

允许修改 / 创建：
- src/ict_trader/adapters/llm/client.py
- src/ict_trader/adapters/llm/__init__.py (re-export 调整)
- src/ict_trader/adapters/llm/redis_cache.py (新建)
- src/ict_trader/cache/__init__.py (新建)
- src/ict_trader/cache/redis_client.py (新建, 共享 singleton 最小可用版)
- config/llm.yaml
- .env.example
- pyproject.toml (+openai, +fakeredis dev/test extra)
- tests/unit/adapters/llm/ 子目录
- tests/unit/cache/ 子目录 (新建)

## 不负责范围

- ❌ 不动 src/ict_trader/bias_engine/daily.py 业务逻辑 (caller 不感知 cache)
- ❌ 不动 src/ict_trader/planning/ 任何业务模块
- ❌ 不动 src/ict_trader/adapters/llm/recorded_response.py /
   provider_preflight.py (offline fixture-only)
- ❌ 不动 MarketNarrative / TradingPlan / DailyBiasOutput contract
- ❌ 不接 broker / 不动 detector / 不动 trade_manager
- ❌ 不写真实 .env (只动 .env.example placeholder)
- ❌ 不把真实 DEEPSEEK_API_KEY / 真实 REDIS_URL commit 进 git
- ❌ 不实现 cache invalidation hook / cache stampede 锁 / prompt_version
   分段 (out-of-scope, spec §11)
- ❌ 不实现 Redis pub-sub / queue / scheduler event bus 用法
   (属于 INN-redis scope；INN-EXEC 只用 KV cache)
- ❌ 不引入 tenacity / circuitbreaker / rate limit guard
   (out-of-scope, spec §11；future LLM Gateway hardening issue)
- ❌ 不实现 streaming / 动态路由 (违反 spec §1 不变量 1)
- ❌ 不动 SQLite / Alembic (INN-storage scope)
- ❌ 不动 APScheduler (INN-scheduler scope)

## 交付物

- 代码变更 (上述 src / config / .env.example / pyproject)
- unit test 覆盖 (含 fakeredis 矩阵)
- README / runbook 不在本批 (后续 doc-sync issue 统一)
- 完成 comment 含：
  - 真实 DEEPSEEK_API_KEY + 本地 Redis (Docker redis:7-alpine 一行起) 跑
    DailyBiasEngine.run(...) smoke：第一次 cache miss → DeepSeek 真调，
    response_cache_hit=False；立刻第二次同 prompt → response_cache_hit=True，
    无 LLM round-trip，latency < 50ms
  - 关掉本地 Redis 再调一次：cache fail-open，warning log 出现，DeepSeek
    真调成功，response_cache_hit=False
  - tests/unit/adapters/llm/ tests/unit/cache/ tests/unit/bias_engine/ pytest 输出
  - tests/acceptance pytest 输出 (不退化)
  - mypy / ruff 输出 (如本仓库 CI 已配)

## 验收标准

- pytest tests/unit/adapters/llm/ tests/unit/cache/ tests/unit/bias_engine/ 全 pass
- pytest tests/acceptance 不退化
- fakeredis 测试矩阵覆盖：miss → dispatch → write、hit → 不调 LLM、TTL
  by tier、Redis down → fail-open、prompt_cache=False 跳 cache、空 text
  不写、response_cache_hit 字段、cache hit 后 LLMResponse.provider 反映
  原始 provider
- 真 Redis smoke：第一次调 cache miss，第二次同 prompt cache hit
  (无 LLM 调用，latency < 50ms)
- Redis down smoke：fail-open + warning log，DeepSeek 真调成功
- fallback chain 测试覆盖：DeepSeek transient fail → Anthropic primary →
  Anthropic backup → Gemini 顺序逐个尝试 (cache miss 路径)
- 缺 DEEPSEEK_API_KEY 时 fallback chain skip 到下一个 provider
- LLMResponse.provider 取值在 {deepseek, anthropic_primary,
  anthropic_backup, gemini} 集合内
- llm.call log event 11 字段且不含 api key / Redis URL 全文
- caching yaml 块成功 load 为 spec §6.4 新 shape (Pydantic 校验)
- 不变量：DailyBiasEngine 业务接口 / 行为不变 (caller 不感知 cache)；
  MarketNarrative / TradingPlan contract 不变；INN-redis 后续扩展不需要
  rewrite cache/redis_client.py 文件位置

## 契约变更

不允许。本 spec v0.1 已落地全部 transport + cache contract；任何
caller-facing / cache 行为变更必须先提 CCR (spec §10 触发条件)。

## Activity Attribution

- Activity Actor: ict-trading-flow (执行)
- Approved By: User (经 INN-123 spec accept 后由 Main Session Claude 派发)
- Dispatched by: Main Session Claude
- Project: M2 (b43e74d9-1cee-40f0-b499-2ea983622ecd)
```

---

## 5. 不变量与 No-go

本 LEAD 不写 src 代码、不动 `.env`、不跑真实 DeepSeek call、不接真 Redis、不创建 INN-EXEC issue、不动 M1 contracts.md、不动 detector / runner / broker / trade_manager。第十六批 / 第十七批 / 第十八批 / 第十九批 fake / recorded / local / 真实 K 线 boundary 全部不变。Redis cache 仅 KV 用法，pub-sub / queue 不在本 spec scope (留 INN-redis)。

---

## 6. 后续节奏

1. v0.1 修正 commit + force-push 到现有 PR #63；issue comment reply Main Session Claude (`6040253b-...`) 说明已修正。
2. Main Session Claude review spec patch v0.1（重点 §6 Redis caching 全部 / §10 INN-EXEC 新增 cache 写域 / §11 known unsolved 与 INN-redis / Q8 / future LLM Gateway hardening 边界）。
3. spec PR merge 后由 Main Session Claude 创建 `[M2][FLOW] DeepSeek v4 pro provider + Redis response cache 实施` 执行 issue 派给 `ict-trading-flow`。
4. 实施完成后 QA / Main Session 验收，merge → P0 Q1 完成。
5. 同步推进 P0 Q5 (scheduler / APScheduler) / Q7 (CLI / Typer + FastAPI) / Q8 (observability) spec issue（按 production_tech_stack §5 顺序串行）。INN-redis（cache 共享 singleton 扩展为 pub-sub + queue）排在 INN-storage 之后。
