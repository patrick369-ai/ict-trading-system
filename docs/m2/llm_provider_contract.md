# M2 LLM Provider Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Source: M2 architecture Q1 (`docs/m2/architecture_questions_2026_05_05.md`)
- Investigation baseline: `676dc6d Define post-fill bar-step SL/TP monitor spec for M2 paper path (#60)`
- Current task time: 2026-05-05 23:55 CST / `2026-05-05T23:55:00+08:00`
- Status: Draft v0 for `INN-123`. spec-only; `INN-EXEC` 实施由 Main Session Claude 创建并指派 `ict-trading-flow`.

本文是 LLM provider transport layer 的跨 context contract。它定义 `src/ict_trader/adapters/llm/` 必须暴露给 `bias_engine` / `planning` / 后续 review / orderflow engine 的 protocol、routing、fallback、caching、telemetry 与 secret 边界。本文不替代 `docs/m1/contracts.md`（M1 domain contracts），不替代 `config/llm.yaml`（运行配置）。

第十六批之前的实现保留 Anthropic primary + Anthropic backup + Gemini fallback。本 spec 把 DeepSeek 升为 primary、把 Anthropic 推到 fallback chain；所有 caller (今天只有 `DailyBiasEngine`，未来 `WeeklyBiasEngine` / `SessionBiasEngine` / `OrderflowEngine` / `PostTradeReviewEngine` / `WeeklyReviewEngine`) 通过同一 `LLMClient.complete(...)` 入口透明拿到 provider 结果。

---

## 1. 范围与不变量

1. `LLMClient` 是 transport layer。它只负责 dispatch / retry / fallback / response 解析；**不**注入 prompt 内容、不**根据 provider 改变 user prompt 文字**、不替换 system prompt。Decision #21 不变。
2. `LLMClient.complete(...)` 的调用方（bias_engine、planning、未来 review / orderflow engine）**不感知 provider 身份**。它们只传 `model_tier` 和 `prompt_cache: bool`。primary / fallback 切换对调用方完全透明。
3. 任何 provider transport 必须实现 `_ProviderCallable` Protocol 并返回 `LLMResponse`。**provider transport 不允许把 SDK 原始对象、`raw_payload`、`raw_response`、`api_key` 字符串、SDK 重试 metadata 透到 `LLMResponse` 之外**。
4. provider 之间 caching 语义不一致是已知事实；caching 策略由本文 §5 锁定，不允许 caller 旁路。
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
    provider: str                    # 见 §3 provider name registry
    prompt_cache_hit: bool | None    # provider 不报缓存信息时为 None
    input_tokens: int | None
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

| provider | 原生 cache 能力 | v0 策略 |
| --- | --- | --- |
| `deepseek` | DeepSeek 服务端自动 cache（基于 prompt prefix），但**不暴露 cache_control marker**。客户端无 opt-in。 | transport 接受 `prompt_cache: bool` 入参但**忽略**（pass-through 给 SDK，不显式 marker），`LLMResponse.prompt_cache_hit` 填 `None`。 |
| `anthropic_*` | 显式 `cache_control: ephemeral` 5min TTL，需要在 system block 加 marker | 现有逻辑保留：当 `prompt_cache=True` 时 transport 注入 ephemeral marker，读 `usage.cache_read_input_tokens` 推 `prompt_cache_hit`。 |
| `gemini` | 显式 cache 需要单独 API 调用（v0 不接） | `prompt_cache_hit=None`，与现有一致。 |

设计决策：

- **不**为非 Anthropic provider 实现 in-memory dict cache。原因：
  1. DailyBiasEngine 一天最多调 1 次（`config/schedule.yaml` cron `0 0 * * *`），cache 收益接近 0；orderflow `*/15` 一天 96 次，但 prompt 含每根 bar 不同 snapshot，hash 不会命中。
  2. in-memory cache 跨 process / 重启失效，与 production 期待不符；要做必须配合 Redis（Q4 P2 还在 User 决议中），v0 不引入。
  3. provider 切换时 cache 命中含义不一致（Anthropic 服务端 cache 与 in-memory 不可比），混合后 telemetry 解释成本远高于收益。
- caching policy 锁定后，DeepSeek primary 期间整体 LLM 成本主要靠 DeepSeek 单价低 + tier 选择控制，不靠 client-side cache。

如未来需要 client-side cache，必须先提 CCR，描述 cache key、TTL、命中语义、observability。

---

## 7. Cost / Token Telemetry

`LLMResponse` 已暴露 `provider` / `model` / `input_tokens` / `output_tokens` / `prompt_cache_hit`，本 spec 把 telemetry surface 锁定如下：

每次成功 `complete(...)` 调用，caller（或 transport，按 §7.1 选择）必须 emit 一条结构化 log 事件：

```jsonc
{
  "event": "llm.call",
  "provider": "deepseek",                  // §3 registry 名称
  "model": "deepseek-chat",                // concrete model id
  "model_tier": "daily_bias",              // caller intent
  "input_tokens": 1234,                    // null when provider 不报
  "output_tokens": 567,                    // null when provider 不报
  "prompt_cache_hit": false,               // null when provider 不报缓存信息
  "latency_ms": 1820,                      // wall clock from dispatch to LLMResponse
  "attempt": 1,                            // provider 内部第几次 retry (1-based)
  "fallback_index": 0                      // provider 在 fallback chain 中位置 (primary=0)
}
```

### 7.1 emit 责任

v0 范围：transport 只**返回** `LLMResponse`，**不直接写 log**。`LLMClient.complete(...)` 在 dispatch 成功后统一 emit 一次（拿到 `latency_ms` / `attempt` / `fallback_index` 完整 context），失败重试 / fallback 切换时也 emit `llm.call_failed` 事件（结构同上，多一个 `error_class` / `error_message` 字段）。

`DailyBiasEngine` / 后续 caller 不直接 emit `llm.call`（避免重复），但可以 emit 业务事件 `daily_bias.run` 携带本次 LLM 响应摘要。

### 7.2 与 Q8 Observability Batch 的关系

Q8 观测批次（P1，未启动）会增加 `prometheus_client` metric `llm_calls_total{provider,model,tier,outcome}` / `llm_tokens_total{provider,model,tier,direction}` / `llm_latency_ms_bucket{provider,model,tier}` / `llm_cost_usd_total{provider,model,tier}`。本 spec 提前锁定 log event shape，Q8 实施时只需把 logger 桥到 metrics emitter，不再改 transport。

cost USD 不在 v0 transport 计算（DeepSeek 单价表外置，避免 SDK 漂移）；Q8 实施时引入 cost-table fixture 由 metrics emitter 计算。

---

## 8. Env Var / Secret Convention

锁定 env var 集合：

| env var | required when | 用途 |
| --- | --- | --- |
| `DEEPSEEK_API_KEY` | `providers.primary == deepseek` 或 chain 含 `deepseek` | DeepSeek 主 key |
| `ANTHROPIC_API_KEY` | chain 含 `anthropic_primary` | Anthropic primary key |
| `ANTHROPIC_BACKUP_API_KEY` | chain 含 `anthropic_backup` | Anthropic backup key |
| `GEMINI_API_KEY` | chain 含 `gemini` | Gemini fallback key |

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

- `src/ict_trader/adapters/llm/client.py` 扩 `_call_deepseek` + `_DEEPSEEK_MODEL_MAP` + 修正 `LLMResponse.provider` 取值
- `src/ict_trader/adapters/llm/__init__.py` re-export 不变（除非新增 public 名称）
- `config/llm.yaml` 切 `providers.primary: deepseek` + 新 fallback chain
- `.env.example` 新增 `DEEPSEEK_API_KEY=` placeholder
- `pyproject.toml` 加 `openai>=1.30` 依赖（如尚未存在）
- `tests/unit/adapters/llm/` 新增 / 调整 unit test：fake `_ProviderEntry` 验证新 provider name registry、yaml-driven 顺序 dispatch、fallback chain、telemetry log emit shape

`INN-EXEC` 不得动：

- `src/ict_trader/bias_engine/daily.py` 业务逻辑（`LLMResponse` 解析路径不变，除非测试发现 v0 解析 bug —— 那时单独提 issue）
- `src/ict_trader/planning/` 任何业务模块
- `src/ict_trader/adapters/llm/recorded_response.py` / `provider_preflight.py`（这些是 fixture/offline preflight，与 online provider 解耦）
- `MarketNarrative` / `TradingPlan` / `DailyBiasOutput` contract
- 真实 `.env` （只动 `.env.example`）

`INN-EXEC` 验收门：

- `pytest tests/unit/adapters/llm/ tests/unit/bias_engine/` 全 pass
- `pytest tests/acceptance` 不退化（spec only 不应触发 acceptance 变化；DeepSeek key 未注入 CI 时跳过真实 call）
- 本地用真 `DEEPSEEK_API_KEY` 跑一次 `DailyBiasEngine.run(...)` smoke：拿到非空 `bias_direction` + `narrative_reason`，无未捕获异常；evidence 写到 `INN-EXEC` 完成 comment。
- README / runbook 不在本批次更新（M2 charter 后续 issue 统一 doc 同步）。

CCR 触发条件：

- 任何修改 `LLMResponse` 字段集 / 语义。
- 任何把 provider observable 暴露到 `MarketNarrative` / `TradingPlan` / `TradeReview`。
- 引入 client-side cache 层。
- 引入新 `model_tier` (`reasoner` / `v4_pro`) 改变 `routing` key 命名集合。
- transport 间共享 state（如全局 token bucket、跨 provider 状态机）。

---

## 11. 已知未决项 (out-of-scope, defer to future issue)

1. retry backoff / 超时 per-provider override：v0 沿用现有无 sleep retry。
2. cost USD 计算与 budget guardrail：留给 Q8 observability batch。
3. circuit breaker / provider health probe：留给 Q5 scheduler 实施时讨论是否需要 health check job。
4. 非 OpenAI-compatible 新 provider（如直接用 DeepSeek 自家 SDK 而非 openai SDK）：除非 OpenAI-compatible endpoint 出问题，不切。
5. async streaming (`stream=True`)：v0 用同步完整响应；DailyBiasEngine 无 streaming 需求。
6. provider 选择动态化（按 cost / latency 自适应路由）：明确不做，违反 Decision #21 transport-only 原则。
