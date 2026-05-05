# M2 INN-123 DeepSeek v4 pro LLM Provider Spec Handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User
- Dispatched by: Main Session Claude
- Issue: `INN-123 [M2][LEAD] DeepSeek v4 pro LLM provider spec`
- Branch: `m2-inn-123-deepseek-llm-provider-spec`
- Baseline: `51906be` (`M2 architecture Q&A doc — 8 questions prioritized P0..P3 (#61)`)
- Current task time: `2026-05-06T00:00:27+08:00` / 2026-05-06 00:00:27 CST
- Scope: spec-only (provider contract + INN-EXEC draft)；不触 src 业务代码、不改 `.env`、不创建执行 issue。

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

### Q1.2 DeepSeek 没有 `cache_control` ephemeral marker，caching 怎么办？

**v0 不为 DeepSeek 实现 client-side cache，原因写在 spec §6**：

1. **业务调用频率支持当前结论**。DailyBiasEngine 一天 1 次 (`config/schedule.yaml` `daily_bias: 0 0 * * *`)；orderflow `*/15` 一天 96 次但每根 bar 输入不同，prompt hash 不会命中。client-side cache 对当前 caller 收益极小。
2. **跨 provider cache 命中语义不对等**。Anthropic 服务端 ephemeral cache（5min TTL，自动 prefix 匹配）与"in-memory dict by prompt hash"不是同一种东西，混合后 telemetry 解释成本高于收益。
3. **cross-process 持久化 cache 需要 Redis**。Q4 (DB / Redis) 的 P2 决议还未出（`docs/m2/architecture_questions_2026_05_05.md` §2.4），v0 不引入预设依赖。
4. **DeepSeek 服务端自动有 prompt prefix cache**（公开声明），客户端无 opt-in marker，"什么都不做"等于"享受免费服务端 cache"。

spec §6 锁定的策略：

- DeepSeek transport 接受 `prompt_cache: bool` 参数但**忽略**（pass-through 给 SDK，不显式 marker），`LLMResponse.prompt_cache_hit` 填 `None`。
- Anthropic 路径继续显式 marker + `usage.cache_read_input_tokens` 推断 hit。
- 任何未来引入 client-side cache 必须先提 CCR，描述 cache key、TTL、命中语义、observability。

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

### 2.5 caching 当前对 Anthropic 的 `cache_control` ephemeral marker 怎么用？换 DeepSeek 后这个 caching 还能用吗？

- `_call_anthropic` (line 363-365)：`system_block = {"type": "text", "text": system}`，`prompt_cache=True` 时附加 `"cache_control": {"type": "ephemeral"}` (5min TTL，Anthropic 默认)。读 `usage.cache_read_input_tokens` 推 `prompt_cache_hit`。
- `config/llm.yaml caching.enabled: true` + `keep_alive_interval_seconds: 240` (4 分钟) —— 当前只对 Anthropic 有效。DeepSeek 不支持显式 marker；spec §6 锁定 v0 不实现 client-side cache，DeepSeek transport 忽略 `prompt_cache` 参数（pass-through，不抛错）；`prompt_cache_hit=None`。
- Anthropic 退到 fallback chain 后 caching 仍工作（cache_control marker 仍发，命中率取决于 5min TTL 是否覆盖前次调用）。

---

## 3. Step 2 Spec 摘要

完整 spec：`docs/m2/llm_provider_contract.md`（11 个章节，~370 lines）。

11 个锁定项：

| § | 锁定内容 |
| --- | --- |
| §1 | transport-only 不变量（不注入 prompt 内容）/ caller transparency / cache provider-aware / telemetry as contract / env-var convention |
| §2 | `_ProviderCallable` Protocol + `LLMResponse` 字段集 / `None` vs `0` token 语义 / TimeoutError → `_TransientLLMError` / 不吞异常返回空 response |
| §3 | Provider name registry (`deepseek` / `anthropic_primary` / `anthropic_backup` / `gemini`) + 修正现有 `provider="anthropic"` 字符串字面量歧义 |
| §4 | tier short name 集合不变 (`opus` / `sonnet` / `haiku`) / DeepSeek mapping (`opus→reasoner`, `sonnet→chat`, `haiku→chat`) / yaml `providers.primary: deepseek` / fallback chain `[anthropic_primary, anthropic_backup, gemini]` |
| §5 | fallback semantics: skip 缺 key、retry transient、break non-transient、empty text 视为 transient、final exhaust 抛 `LLMClientError` |
| §6 | caching policy: 不为非 Anthropic provider 实现 client-side cache；DeepSeek pass-through `prompt_cache` 参数 |
| §7 | telemetry log event shape (`event=llm.call`, 9 字段) + emit 责任在 `LLMClient.complete(...)` / 与 Q8 Prometheus metric 留接口 |
| §8 | env var registry + secret 不进 git / log / exception message / preflight 不读 env |
| §9 | 与 M1 contracts 关系：不修改任何 M1 domain contract 字段 |
| §10 | INN-EXEC 写域 / 不得动域 / 验收门 / CCR 触发条件 |
| §11 | 已知未决项 (defer to future): retry backoff / cost USD / circuit breaker / 非 OpenAI-compatible SDK / streaming / 动态路由 |

涵盖 issue 验收要求的 6 项：provider Protocol (§2) / routing (§4) / fallback (§5) / caching policy (§6) / cost telemetry (§7) / env var convention (§8)。

---

## 4. Step 3 INN-EXEC 执行 issue Draft

**本 LEAD 不创建该 issue**。Main Session Claude 在 spec PR review / merge 后按下文 draft 创建。

```markdown
Title: [M2][FLOW] DeepSeek v4 pro provider 实施
Owner: ict-trading-flow
Priority: high
Labels: M2, P0
Parent / depends on: INN-123 (本 spec issue) merge

## 目标

按 docs/m2/llm_provider_contract.md spec 把 DeepSeek 升为 LLMClient primary provider，
Anthropic primary / backup + Gemini 推到 fallback chain，DailyBiasEngine 和后续 caller
透明享有新 chain。

具体交付物：
- src/ict_trader/adapters/llm/client.py 新增 _call_deepseek transport
  + _DEEPSEEK_MODEL_MAP 常量 (opus→deepseek-reasoner, sonnet→deepseek-chat, haiku→deepseek-chat)
- LLMClient.from_default_config 改成 yaml-driven 顺序组装 _ProviderEntry
- LLMResponse.provider 取值切换到 spec §3 registry 名称
  (anthropic_primary / anthropic_backup / deepseek / gemini)
- LLMClient.complete(...) 内部成功 / 失败统一 emit 结构化 log
  事件 (spec §7)
- config/llm.yaml: providers.primary: deepseek / fallback_chain:
  [anthropic_primary, anthropic_backup, gemini]
- .env.example 新增 DEEPSEEK_API_KEY= placeholder
- pyproject.toml 加 openai>=1.30 (如尚未存在)
- tests/unit/adapters/llm/ 新增 / 调整 fake _ProviderEntry 测试覆盖：
  yaml-driven 顺序、新 provider name 字段、fallback chain、telemetry log
  shape、缺 key skip、empty text → transient

## 输入

1. docs/m2/llm_provider_contract.md (本 spec)
2. docs/m2/architecture_questions_2026_05_05.md Q1
3. src/ict_trader/adapters/llm/client.py 现状
4. src/ict_trader/bias_engine/daily.py LLM 接入点 (caller 不需要改)
5. config/llm.yaml 现状
6. .env.example 现状
7. DeepSeek API docs https://api.deepseek.com/v1 (OpenAI-compatible)

## 负责范围

允许修改：
- src/ict_trader/adapters/llm/client.py
- src/ict_trader/adapters/llm/__init__.py (仅 re-export 调整)
- config/llm.yaml
- .env.example
- pyproject.toml (+openai 依赖, +可能的 lock 文件刷新)
- tests/unit/adapters/llm/ 子目录

## 不负责范围

- ❌ 不动 src/ict_trader/bias_engine/daily.py 业务逻辑
- ❌ 不动 src/ict_trader/planning/ 任何业务模块
- ❌ 不动 src/ict_trader/adapters/llm/recorded_response.py
- ❌ 不动 src/ict_trader/adapters/llm/provider_preflight.py
  (offline fixture-only,  与 online provider 解耦)
- ❌ 不动 MarketNarrative / TradingPlan / DailyBiasOutput contract
- ❌ 不接 broker / 不动 detector / 不动 trade_manager
- ❌ 不写真实 .env (只动 .env.example placeholder)
- ❌ 不把真实 DEEPSEEK_API_KEY commit 进 git
- ❌ 不引入 client-side cache 层 (违反 spec §6)
- ❌ 不引入 retry backoff / circuit breaker (out-of-scope, spec §11)
- ❌ 不实现 streaming / 动态路由 (违反 spec §1 不变量 1)

## 交付物

- 代码变更 (上述 src / config / .env.example / pyproject)
- unit test 覆盖
- README / runbook 更新不在本批 (M2 charter 后续 doc 同步 issue)
- 完成 comment 含：
  - 真实 DEEPSEEK_API_KEY (本地, 不进 PR) 跑一次 DailyBiasEngine.run(...)
    smoke evidence (bias_direction / narrative_reason / 调用 latency)
  - tests/unit/adapters/llm/ pytest 输出
  - tests/acceptance pytest 输出 (不退化)
  - mypy / ruff 输出 (如本仓库 CI 已配)

## 验收标准

- pytest tests/unit/adapters/llm/ tests/unit/bias_engine/ 全 pass
- pytest tests/acceptance 不退化
- 本地真实 DeepSeek key 跑一次 daily_bias 拿到非空 bias_direction +
  narrative_reason，无未捕获异常
- fallback chain 测试覆盖：DeepSeek transient fail → Anthropic primary →
  Anthropic backup → Gemini 顺序逐个尝试
- 缺 DEEPSEEK_API_KEY 时 fallback chain skip 到下一个 provider，
  不抛启动期异常
- LLMResponse.provider 取值在 {deepseek, anthropic_primary,
  anthropic_backup, gemini} 集合内
- llm.call log event 含 9 字段 (spec §7) 且不含 api key 全文
- 不变量：DailyBiasEngine 业务接口 / 行为不变；MarketNarrative /
  TradingPlan contract 不变

## 契约变更

不允许。本 spec 已落地全部 transport contract；任何 caller-facing
变更必须先提 CCR (spec §10 触发条件)。

## Activity Attribution

- Activity Actor: ict-trading-flow (执行)
- Approved By: User (经 INN-123 spec accept 后由 Main Session Claude 派发)
- Dispatched by: Main Session Claude
- Project: M2 (b43e74d9-1cee-40f0-b499-2ea983622ecd)
```

---

## 5. 不变量与 No-go

本 LEAD 不写 src 代码、不动 `.env`、不跑真实 DeepSeek call、不创建 INN-EXEC issue、不动 M1 contracts.md、不动 detector / runner / broker / trade_manager。第十六批 / 第十七批 / 第十八批 / 第十九批 fake / recorded / local / 真实 K 线 boundary 全部不变。

---

## 6. 后续节奏

1. 本 LEAD 切 `in_review` 并附 PR 链接 + Self-question 答案到 `INN-123` comment。
2. Main Session Claude review spec patch（重点 §3 provider registry / §4.3 yaml-driven 组装 / §6 caching policy 决策 / §10 INN-EXEC 写域）。
3. spec PR merge 后由 Main Session Claude 创建 `[M2][FLOW] DeepSeek v4 pro provider 实施` 执行 issue 派给 `ict-trading-flow`。
4. 实施完成后 QA / Main Session 验收，merge → P0 Q1 完成。
5. 同步推进 P0 Q5 (scheduler) / Q7 (CLI) spec issue（按 M2 architecture Q&A doc §3 串行）。
