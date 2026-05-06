# M2 Bias Layer Contract — Bias Expansion + Narrative Aggregator

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Issue: `INN-143` `[M2][LEAD][L4] Bias expansion + Narrative aggregator spec — Weekly+Session+Intraday+Daily 聚合 MarketNarrative`
- Branch: `agent/ict-architecture-lead/6bf6e94f`
- Source / 强制阅读输入：
  - `knowledge/sops/bias/{daily,weekly,session,intraday_profile,monthly}_bias.yaml` （5 个 SOP，业务规则源；本 spec 只读消费、不重述、不简化）
  - `src/ict_trader/bias_engine/daily.py` + `src/ict_trader/bias_engine/prompts/daily_bias_v0.md` （现有 daily 实现，作为 weekly / session / intraday engine 模板基线）
  - `docs/m1/contracts.md` §5.0 / §5.1 / §5.2 / §6 / §A 工作记录 — `MarketNarrative` / `TradingPlan` / `WeeklyProfile` / `DailyProfile` / `SessionState` / `MarketRegime` 已锁字段
  - `src/ict_trader/planning/{models,builder,provider,flow}.py` — narrative consumer 现状形态
  - `docs/m2/llm_provider_contract.md` v0.1 — LLM 路径（DeepSeek primary + Anthropic fallback + Redis response cache + structured `llm.call` log）
  - `docs/m2/scheduler_layer_contract.md` v0 §2.2 / §3.5 — cron 触发（daily 00:00 ET / session OrTrigger 02:00 / 07:00 / 13:00 ET / health every minute）+ `JobHandler` Protocol
  - `docs/m2/confluence_layer_contract.md` v0 §4.4 / §4.5 — `bias_alignment` / `timing_context` 子分消费 narrative 哪些字段
  - `docs/m2/storage_layer_contract.md` v0 §2 — `LLMCallLogRepo` / `audit_log` JSONB context
  - `docs/m2/notification_layer_contract.md` v0 — bias degrade / aggregator fail-closed 飞书路由
  - `docs/m2/risk_layer_contract.md` v1 §1.3 / §6 — narrative `confidence` / `directional_bias` 是 risk advisory 输入
  - `docs/m2/m2_charter_draft.md` Candidate-C — 本 issue 范围依据（Patrick 2026-05-06 P0 + 叙事 P1 排序）
  - `instructions/SOUL.md` —"narrative is authority for direction"，HTF Top-Down 七层链
- Investigation baseline: `74bc229 M2 INN-142 [LEAD][L3] Risk Manager v1 + dead_man_switch v0 spec`
- Current task time confirmed: 2026-05-06 18:21:25 CST / `2026-05-06T18:21:25+08:00` / `2026-05-06T10:21:25Z`
- Status: Draft v0.1 for `INN-143`. Spec-only。`INN-EXEC-B1 / B2 / B3 / B4 / B5` 实施 issue 由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow` / `ict-qa-replay`。

## Revision history

- v0.1 (2026-05-06 18:21 CST)：初版 spec。锁定 4 个 bias engine（`weekly` / `session` / `intraday` / `daily` reuse）+ 1 个 Narrative aggregator 五件套；锁 conflict resolution 优先级 `intraday > session > daily > weekly`（rationale：lower-TF engine 已显式 consume upper-TF 作为输入，优先级反向继承）；锁 fail-closed 边界（任一 required engine LLM 失败 → 不出 narrative，planning 等下一波）；锁 `MarketNarrative` 终态 schema 与现有 contract `weekly_profile` / `daily_profile` / `session_state` / `market_regime` / `directional_bias` / `confidence` 对齐，新增 `dol_hierarchy` / `evidence` / `aggregator_warnings` / `engine_versions` 走 §17 CCR draft，不私改 `docs/m1/contracts.md`；引入 `IntradayProfileBiasOutput.matched_daily_profile` 三类与现有 `DailyProfile` T1..T8 的物理映射；INN-EXEC 切 5 个 sub-issue（B1 / B2 / B3 / B4 / B5）；§18 cross-spec drift flag list — `scheduler.yaml` 加 `intraday_profile_bias` cron / `confluence_layer_contract` §4.4 / §4.5 子分输入扩展 / `notification_layer_contract` 加 4 个 event_kind / `cli_layer_contract` 加 `ict-trader bias` subcommand 扩展。defer：monthly bias engine（v0.1+）、backtest harness 自身（L5）、LLM-internal narrative quality scoring（v1）。

---

本文是 M2 narrative producer 层跨 context contract — 它把 5 个已存在的 bias SOP yaml（daily / weekly / session / intraday / monthly）映射到 4 个 bias engine（monthly defer）+ 1 个 Narrative aggregator，定义每个 engine 的 Pydantic 输入 / 输出 schema、LLM 调用形态、cron 触发对齐、cache 行为、failure semantics、observability、版本治理与跨 spec 引用边界，并锁住 aggregator 把 4 个 bias output 聚合成一个权威 `MarketNarrative` 给下游 `planning/` consumer 的形态、conflict resolution 策略与 fail-closed 边界。本 spec 不替代 `docs/m1/contracts.md`（`MarketNarrative` / `TradingPlan` / `WeeklyProfile` / `DailyProfile` 字段集与不变量由 M1 contract 锁定，新增字段走 §17 CCR draft 不私改），不替代 `knowledge/sops/bias/*.yaml`（业务规则是 Patrick 的产品决策，本 spec 只 spec engine wiring 不 spec 业务），不替代 `docs/m2/llm_provider_contract.md`（LLM transport / cache / fallback 由其锁，本 spec 只声明 caller intent + 调用 shape），不替代 `docs/m2/scheduler_layer_contract.md`（cron 表 + `JobHandler` Protocol 由其锁，本 spec 只声明 handler 业务形态）。

Bias 与 Narrative 是 `narrative producer / planning consumer` 边界。`narrative is authority for direction`（per `instructions/SOUL.md`）—— 任何 setup / risk / confluence 决策不允许绕过 narrative 单独消费某个 bias engine 输出。aggregator 是唯一 narrative producer，下游消费者只读 `MarketNarrative`。任何修改 bias engine 公共输入 / 输出 schema / aggregator 优先级 / `MarketNarrative` 字段集的变更必须先走 CCR；任何修改 SOP yaml 业务规则的变更属于 Patrick 产品域，不在本 spec 治理范围；任何在 `config/system.yaml bias` 块调权 / 调 model_tier / 调 max_retry 的变更可在 PR 内更新本 spec 表，不需要 CCR。

---

## 0. 范围说明

本 spec **只锁 v0 形态**。v0 的 paper-live MVP 链路是：
`HTF top-down (weekly → daily → session → intraday) → narrative aggregator → MarketNarrative → planning.builder → TradingPlan → setup_engine → entry_engine → risk_engine → order_engine → broker / paper`。
本 spec 锁 narrative 链上游（4 bias engine + aggregator）；下游链路由 contracts.md / confluence / risk / setup / order / scheduler / cli / notification / storage 各自 spec 锁。

`monthly_bias.yaml` 业务规则在 SOP yaml 已存在（180 行，IPDA 60-day + Quarterly Shift + Intermarket alignment + LLM hybrid step），但 `MonthlyBiasEngine` 实施 defer 到 v0.1+。原因：

1. paper-live MVP 周期是 1-3 月；Monthly bias 触发频率（每月第一个交易日 05:00 ET）在 paper-live 头几个月只 fire 1-3 次，对每日交易决策的边际价值低。
2. Weekly bias 输入 `monthly_bias` 在 `weekly_bias.yaml` 是 required；v0 走"weekly engine 在 monthly 缺失时 graceful degrade — 用 weekly_candles_26w 自己跑 IPDA 60-day，不强制等 monthly engine"路径（详 §4.3 / §4.7）。这条路径必须在 weekly engine prompt 里显式标注，避免 LLM 误以为 monthly 永远必填。
3. 真正需要 Monthly bias 的场景（Quarterly Shift 检测 / Intermarket lead-lag 叙事化）属于 strategy-level governance，不属于日内交易触发；defer 到 paper-live 跑稳后单独 `INN-bias-monthly` issue 处理。

monthly defer 的代价：weekly bias 输出的 `confidence` 上限有限（spec §4.3 锁 `confidence_cap_when_monthly_missing = 0.7`），narrative aggregator 在 weekly_bias.confidence < 0.5 时按 §7.4.4 降级路径处理。这是有意识的 trade-off，不是漏写。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **4 个 bias engine 模块** + **1 个 Narrative aggregator 模块** —— 实施目录、文件名、API 形态在 §2 / §3 / §4 / §5 / §6 / §7 锁定：
   - `src/ict_trader/bias_engine/daily.py` （已存在 360 LOC，**v0 不重写**；§3 仅锁接入点 + 字段 micro-patch）
   - `src/ict_trader/bias_engine/weekly.py` （新建，B1 EXEC，per §4）
   - `src/ict_trader/bias_engine/session.py` （新建，B2 EXEC，per §5）
   - `src/ict_trader/bias_engine/intraday.py` （新建，B3 EXEC，per §6）
   - `src/ict_trader/bias_engine/prompts/{weekly_bias_v0.md, session_bias_v0.md, intraday_bias_v0.md}` （新建，B1 / B2 / B3 EXEC 各自落 prompt 文本）
   - `src/ict_trader/narrative/__init__.py` + `src/ict_trader/narrative/aggregator.py` + `src/ict_trader/narrative/models.py` （新建，B4 EXEC，per §7）
2. **共同 BiasEngine ABC** + 共同 Pydantic 输入 / 输出 envelope shape（§2.1 / §2.2 / §2.3）；4 个 engine 形态对齐，testability + observability 复用同一 layer。
3. **LLM 调用形态对齐**：4 engine 共享 `LLMClient.complete(...)` 入口，`model_tier` 取值集合扩到 `{weekly_bias, session_bias, intraday_bias, daily_bias}`（per `llm_provider_contract.md` §4.1 — 已存在 `weekly_bias` / `daily_bias` / `session_bias` / `orderflow` / `post_trade_review` / `weekly_review` 集合，本 spec 增加 `intraday_bias`）。LLM call log 走 `LLMCallLogRepo` (storage A2 已 落) + 结构化 `llm.call` event（per llm spec §7）。
4. **Narrative aggregator 是 sync 纯函数**：`NarrativeAggregator.aggregate(daily_bias, weekly_bias, session_bias, intraday_bias) -> MarketNarrative | None`。无 I/O / 无 LLM / 无 DB；所有 conflict / missing-input / DOL hierarchy / confidence 聚合走 deterministic 公式（§7.4 / §7.5 / §7.9 / §7.10）。
5. **Conflict resolution 优先级锁定** `intraday > session > daily > weekly`（§7.4 详 + worked example §7.7）。rationale：lower-TF engine 已显式 consume upper-TF SOP 作为输入（per yaml `depends_on_sops`），低 TF 输出已经"reconcile 过 HTF context"；若仍与 HTF 反向，是 informed counter-trend signal 而不是孤立反转噪声。优先级在 yaml `bias.aggregator.priority_order` 可调（§14.3），但 default 不动。
6. **Fail-closed 边界**：任一 required bias engine LLM 失败（chain exhausted） → aggregator **不出 narrative**（return None + emit `aggregator.fail_closed` event）；planning consumer 在 narrative None 时按 contracts.md §5.0 fail-closed（不 build executable plan）。规则：
   - "required engine" 集合按 session / 时刻动态判定（§7.5）。Mon NY AM open 之前 weekly 必须有；NY AM open 之后 intraday + session 必须有；其他时段 daily 必须有。
   - 缺失非 required 的 engine（例如 intraday 在 Asia session 还没 fire） → degraded narrative 仍可出，aggregator_warnings 记 `"intraday_unavailable_pre_ny"`。
7. **Fail-soft semantics for individual engine**：单个 engine LLM transient / 4xx / parse fail → engine 自身 fail-safe（per `daily.py` 现有模式，return NEUTRAL output + warnings；§9 详）；aggregator 把 NEUTRAL 当 "missing source" 走 §7.5 升级路径。
8. **Engine version + provenance 必填**：每个 bias output 含 `engine_version: str` （v0.1）；`MarketNarrative` 携带 `engine_versions: dict[str, str]`（B4 同 PR 走 §17 CCR draft 进 contract）记录"本 narrative 由哪 4 个 engine 版本聚合而来"，是 backtest harness 冻结（L5 后续）的接入点。
9. **Idempotency / cache key**：每个 engine 自身在调 LLM 之前先 check Redis cache（per llm_provider_contract.md §6.2 共享 response cache）；命中即跳过 LLM round-trip；同一 engine 同一 input hash 同一 day 不应触发 2 次真实 LLM call。aggregator 自身不 cache（输入是 4 个 bias output，纯函数确定，重算成本极低）。
10. **Test 矩阵**：
    - unit：每个 engine mock LLM + Pydantic 输入 / 输出边界（valid / parse fail / LLM down / cache hit）
    - property-based：aggregator 输入排列组合 / 优先级一致性 / DOL hierarchy 单调性 / confidence 单调性
    - integration：4 engine + aggregator + recorded LLM payload 端到端 deterministic acceptance（§11.3）
    - 详 §11
11. **Observability**：4 个 Counter + 2 个 Histogram + 1 个 Gauge + 4 类 structlog event + 4 类 audit_log event_kind（§10）。
12. **Versioning**：每个 engine `engine_version: str`（v0.1）+ `narrative_aggregator_version: str`（v0.1）；prompt 调整 / 接入逻辑变更触发 bump（§13）。SOP yaml 业务规则不动 → version 不 bump。
13. **Config**：`config/system.yaml bias` 块新增（§14）；每个 engine 有 `model_tier` / `max_retry` / `timeout_seconds` / `prompt_path`；aggregator 有 `priority_order` / `confidence_aggregation_method` / `min_required_engines_per_session_window`。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **Monthly bias engine 实施**：SOP yaml 已存在但 engine 不实施。defer 到 v0.1+ 单独 `INN-bias-monthly` issue。理由 §0；engine_version `monthly_bias` 字符串与 cron entry `monthly_bias` 已在 §14 / scheduler spec 预留 `PendingHandler` 占位，不再回炉改 spec。
2. **Backtest harness 自身实施**：本 spec 仅预留 `engine_version` + `narrative_aggregator_version` 字段（§12.1）让 harness 能"frozen by version"。harness 自身（trade replay + 80% accuracy 校验）属于 L5 spec，由后续 LEAD spec 推进，不在本 spec 范围。
3. **LLM-internal narrative quality scoring**：让 LLM 给 `MarketNarrative.reasoning` 自评分（"叙事 quality 0.0-1.0"），明确 defer 到 v1。理由：v0 的 `confidence` 已经是 quality proxy（intraday → session → daily → weekly chain 各自 confidence 综合），再加一层 LLM-self-scoring 是 over-engineering；v1 若引入需 CCR + `llm_provider_contract.md` 配套（新 model_tier `narrative_quality`）。
4. **多 instrument narrative**：v0 仅 NQ；narrative key 暂为 `bias:weekly:current` / `bias:daily:<date>` / `bias:session:<date>:<session>` / `bias:intraday:<date>` 单 instrument scope。多 instrument 走 `bias:<instrument>:<...>` 与 `recorded_live_data_contract.md` instrument key 对齐属于 multi-instrument 扩展（M2 charter Candidate-D），不在本 spec 范围。
5. **bias output → SetupDecision evidence trail**：v0 不把 bias output 直接挂到 `SetupDecision.evidence` list；走 `MarketNarrative.evidence` aggregated path（§17.2 CCR draft）。直接挂 setup-level 是 cross-cutting refactor，单独走 setup spec。
6. **Aggregator LLM 整合层**：v0 aggregator 是 deterministic 纯函数；不引入"LLM 综合 4 段叙事 + 输出统一 narrative.reasoning"路径。理由：LLM 在 4 engine 各自已用过；再叠一层会让 cost 翻倍 + cache 命中率降低 + 难复现 + 难 backtest。v1 若决定引入 → 新 model_tier `narrative_aggregator` + CCR + 必须 recorded acceptance 锁住一致性。
7. **多 narrative 候选 + Ranker**：例如 "intraday 给 BULLISH，weekly 给 BEARISH，aggregator 输出 2 个 candidate narrative，下游 Ranker 选"。明确不做；优先级 + fail-closed 是 v0 的"决定层"，不在 narrative 层引入歧义。Ranker 角色属于 setup-cross-comparison，不属于 narrative producer。
8. **WeeklyProfile / DailyProfile enum 扩展**：`MarketNarrative.weekly_profile` 现有 12 种 enum + UNKNOWN（per planning/models.py），`DailyProfile` 现有 T1..T8 + UNKNOWN。本 spec 不扩。`IntradayProfileBiasOutput.matched_daily_profile` SOP 给的 3 类（LR_NY_CONT / NY_REVERSAL / NY_MANIPULATION）通过 §6.5 物理映射回 T1..T8 + 方向，不引入新 enum。
9. **bias_alignment confluence 子分扩展**：confluence v0 子分 `bias_alignment` 公式（per `confluence_layer_contract.md` §4.4）现有 component A/B/C 仅消费 `daily_bias` + `narrative.directional_bias` + `narrative.confidence`。本 spec 不扩 confluence 公式。但 §18 cross-spec drift flag 提示 confluence v1 / v0.2 应消费 weekly + session + intraday 各自的 confidence（增量信号），由 confluence spec owner 在自己 PR 内 patch。
10. **Aggregator 持久化**：v0 aggregator 输出 `MarketNarrative` 由 caller（scheduler / cli `bias` subcommand）写 Redis `cache:other:narrative:<date>:<session>`（TTL 4h）+ `audit_log` JSONB context。**不**写 PG `market_narratives` 表 —— v0 没这张表（storage A2 spec 也没）。v0.1 引入持久化走 storage CCR + 单独 follow-up issue。
11. **Recorded-live capture 层 bias replay**：本 spec 不锁"recorded-live capture 跑历史 bias 怎么 replay"；走 `recorded_live_data_contract.md` + 未来 backtest harness spec。本 spec §12 仅锁 `engine_version` + `narrative_aggregator_version` 让 replay 能 frozen，不锁 replay 路径。

### 1.3 不变量

1. **Bias engine 是 narrative producer 层基础设施**，**不**读 detector 私有结构（`pda_engine` 内部 dataclass、`market_structure._swings` 私有 model 等），只读 contract-level entity（`Candle` / `LiquidityPoolSnapshot` / `FVGSnapshot` / `OBSnapshot` / `IPDAState` / `WickGradient` / `DXYState` / `SMTState` / `NewsEvent`，per yaml `inputs` 已锁定的类型）。新增输入类型必须先走 contract / atom-level spec，再回头让 bias engine 消费。
2. **每个 bias engine 的 SOP yaml 业务规则是 Patrick 产品决策**：spec / engine / prompt 都不允许"简化 / 重述 / 改业务步骤数"；prompt 是 SOP decision_steps 的 LLM 导向化包装，不是 SOP rewrite。任一 engine PR 修改 SOP 业务规则触发 INVALID — 由 spec / contract 守门员（Main Session Claude）拒绝。
3. **每个 bias engine 输出 schema deterministic**：LLM 必须返回严格 JSON 匹配 `<XxxBias>Output` Pydantic（`extra="forbid", frozen=True, validate_assignment=True`）；解析失败 → engine fail-safe 到 NEUTRAL output + warnings（per daily.py 现有模式，§9.3 锁）。
4. **LLM fail → fail-closed at aggregator level**：单个 engine LLM 链 exhausted 是 fail-safe（NEUTRAL output），但 aggregator 在判定该 engine 是否 required（§7.5）时把 NEUTRAL 当 "missing source"；missing required → aggregator 不出 narrative；planning fail-closed。这条链是显式的，**不**允许在某层用 silent default 假装拿到了 bias。
5. **Caller transparency**：scheduler handler / cli subcommand 通过 `BiasEngine.run(...)` async API 调用，不感知 LLM provider / cache / prompt path / SOP yaml；engine 内部封装。换 LLM provider（DeepSeek / Anthropic） 不应让 caller 改业务逻辑。
6. **Time field 一律 timezone-aware**：每个 engine output `generated_at` / `as_of` / `valid_until` 必须 UTC-aware；caller 传入 `current_ts` 必须 UTC-aware；engine 内部 strict check（拒绝 naive datetime per `MarketNarrative` 现有 validator 模式）。SOP yaml 中 `America/New_York` 时区由 caller scheduler 解析 cron 时已转换，engine 接到的全是 UTC。
7. **No business persistence in engine**：engine 自身不写 Redis / PG；caller scheduler / cli 负责 persistence。这让 engine 在 unit test 中无副作用；让 backtest harness 在 replay 时不污染 prod cache。
8. **Aggregator 是 sync 纯函数**：`aggregate(daily, weekly, session, intraday) -> MarketNarrative | None`，无 I/O / 无 random / 无时间依赖（除 caller 传入 `current_ts` for narrative.generated_at）。给定 4 个 input + `current_ts`，输出确定。这条不变量是 backtest harness frozen / property-based test / 多 caller 一致性的根基。
9. **Narrative is authority for direction**（per SOUL）：planning / setup / risk / confluence / order 任一层不允许绕过 `MarketNarrative` 直接读单个 bias engine output；它们只读 `MarketNarrative.directional_bias` / `.confidence` / `.draw_on_liquidity` / `.dol_hierarchy` / `.weekly_profile` / `.daily_profile` / `.session_state` / `.market_regime` / `.evidence`。这条不变量在 §7.2 + §16.x cross-spec flag 反复申明。
10. **Engine version 是 backtest harness 的接口**：每个 engine output 携带 `engine_version`；narrative 携带 `engine_versions` dict。harness（L5）replay 时按 version frozen；version drift 即等于一个新的 backtest cohort。本 spec §12 锁 contract，§13 锁 bump 规则。
11. **Secret 永远不进 git**：engine prompt 文件不允许包含 instrument-specific 价格 fixture / 历史 bias output（避免污染 LLM context）。recorded LLM payload （§11.3）走 `tests/fixtures/llm_recorded/bias/<engine>_<scenario>.json` 路径，与生产 prompt 严格分离。

---

## 2. Bias Engine 通用 API

本节锁 4 个 bias engine 共享的 Pydantic envelope / Protocol / LLM 调用形态。每个具体 engine（§3 / §4 / §5 / §6）继承本节 shape，仅在 input 字段集 + output 字段集 + prompt 文本 + cache key 上 specialize。

### 2.1 `BiasEngine` 抽象

`src/ict_trader/bias_engine/_base.py`（B1 EXEC 同 PR 落，因为 weekly engine 是第一个走通用 shape 的；daily.py 在 B1 落地后由 B4 EXEC 收尾迁移到通用 base，不在 B1 内 in-place 改 daily.py）。

```python
from typing import Protocol, runtime_checkable, Generic, TypeVar
from pydantic import BaseModel

InT = TypeVar("InT", bound=BaseModel)
OutT = TypeVar("OutT", bound=BaseModel)


@runtime_checkable
class BiasEngine(Protocol, Generic[InT, OutT]):
    """Common protocol for all bias engines (daily / weekly / session / intraday)."""

    engine_name: str         # "weekly" / "session" / "intraday" / "daily"
    engine_version: str      # "v0.1"
    model_tier: str          # caller-intent tier per llm_provider_contract.md §4.1

    async def run(self, input_data: InT) -> OutT: ...

    def cache_key(self, input_data: InT) -> str: ...
```

约束：

- `engine_name` 必须 match `[a-z][a-z0-9_]{0,31}`；与 `model_tier` 不同字段（model_tier 是 LLM caller intent，engine_name 是 narrative producer 标识）。
- `engine_version` 锁 v0.1，bump 规则 §13。
- `run(input_data)` 必须 `async def`，返回 `OutT`；**不允许** raise on LLM / parse failure（fail-safe 到 NEUTRAL output per §9.3）。
- `cache_key(input_data)` 是纯函数 deterministic，用于 caller scheduler 在 LLM 调用之前 short-circuit cache lookup（per llm_provider_contract.md §6.2 已存在 `prompt_sha256` cache，本 cache key 是 caller-side high-level key 用于 Redis `cache:other:bias:<name>:<key>` 命名空间）。

### 2.2 输入 envelope 共同形态

每个 engine 自定义 `<XxxBias>Input` Pydantic class，但必须遵守：

```python
from pydantic import BaseModel, ConfigDict, Field
from datetime import datetime
from decimal import Decimal


class _BiasInputBase(BaseModel):
    """Common header fields all bias inputs must declare."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    current_ts: datetime               # UTC-aware；caller scheduler 传入 trigger 时刻
    instrument: str                    # e.g. "NQ"；informational only, v0 单 instrument
    correlation_id: UUID | None = None # optional, scheduler/cli 传入用于 audit / log 追踪
```

约束：

- `extra="forbid"`：unknown field 在测试 + prod 都拒绝；CCR drift 治理。
- `frozen=True`：input 是 immutable；engine 内部不允许 in-place 修改 input；replay / property-test 重复使用安全。
- 每个 engine input 在 `_BiasInputBase` 之上叠加自己 SOP yaml 锁定的 required / optional 字段（per §4 / §5 / §6 详）。
- 所有 `Decimal` 字段必须用 `Decimal` 类型（不是 `float`）。`Candle` / `LiquidityPoolSnapshot` / `FVGSnapshot` / `OBSnapshot` 内部价格已是 Decimal（per `bias_engine/daily.py` 现状），engine input list 字段直接复用。
- 如 SOP yaml `inputs.optional` 含字段，input class 用 `field: TypeX | None = None` 表示可缺；optional 缺失不拒绝 input，但在 prompt 中明示 LLM "字段不可用 → 不要假设值"。

### 2.3 输出 envelope 共同形态

每个 engine 自定义 `<XxxBias>Output`，但必须遵守：

```python
class _BiasOutputBase(BaseModel):
    """Common header fields all bias outputs must declare."""

    model_config = ConfigDict(
        extra="forbid",
        frozen=True,
        validate_assignment=True,
    )

    engine_name: str                       # e.g. "weekly"
    engine_version: str                    # e.g. "v0.1"
    generated_at: datetime                 # UTC-aware
    bias_direction: BiasDirection          # BULLISH / BEARISH / NEUTRAL（共享 enum per daily.py）
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)
```

约束：

- `extra="forbid"`：LLM 在 v0 prompt 模板下严格返回 schema 字段；任何额外字段触发 ValidationError → §9.3 fail-safe path。
- `frozen=True, validate_assignment=True`：output 是 immutable；下游 aggregator / planning / storage 拿到的是确定 frozen object。
- `engine_name` / `engine_version` 由 engine wiring 在 `<XxxBias>Output(...)` 构造时显式填，不让 LLM 自填（防 LLM hallucinate version）。LLM 只填业务字段（direction / confidence / narrative_reason / 各 SOP step 的 output_field）；engine 在 parse 之后叠加 engine_name / engine_version / generated_at 三个 wiring 字段构造最终 output。
- 共享 `BiasDirection` enum（per `bias_engine/daily.py` 已存）；`ExpectedDayType` / `MatchedDailyProfile` / `MatchedWeeklyProfile` / 各 engine 特有 enum 在自己 module 内定义。
- `narrative_reason` 是该 engine 自身的叙事段；aggregator 在合并到 `MarketNarrative.reasoning` 时按 §7.6 公式（4 段拼接 + section header），不替 engine 重写。

### 2.4 LLM 调用模式

每个 engine 调 LLM 走完全一致的 wiring（per `bias_engine/daily.py:216-245` 现有模式）：

```python
async def run(self, input_data: InT) -> OutT:
    system_block, user_block = self._build_prompt(input_data)
    try:
        response = await self._llm.complete(
            system=system_block,
            user=user_block,
            model_tier=self.model_tier,            # "weekly_bias" / "session_bias" / "intraday_bias" / "daily_bias"
            prompt_cache=True,
        )
    except LLMClientError as exc:
        logger.error("%s engine LLM chain exhausted: %s", self.engine_name, exc)
        return self._neutral_output(reason=f"llm_chain_exhausted: {exc!s}")

    return self._parse_response(response, input_data)
```

约束：

- `system` block 是 prompt template（cacheable per Anthropic ephemeral + Redis response cache）；`user` block 是 `input_data.model_dump_json(indent=2)` 序列化。
- `model_tier` 是 caller intent 字符串，由 §14 yaml 配置（默认值见 §14.2 表）；engine 不硬编码（避免 ops 改 yaml 改不动 engine）。
- `prompt_cache=True`：默认开启 Redis 共享 response cache（per llm spec §6.2）；only `recorded_live_replay` / acceptance test 显式 disable。
- `LLMClientError` 是 chain exhausted 唯一暴露给 engine 的 exception；其他底层异常已被 LLMClient 内部 catch + fall-through。engine catch 之后立即 return NEUTRAL output（不 re-raise，不抛新 exception）。
- `_parse_response(...)` 走与 `daily.py` 一致的 robust JSON extraction：先 strip ` ```json ``` ` fence；再 fall back 到第一个 `{` 到最后一个 `}`；最后 `OutT.model_validate_json(...)`，ValidationError 触发 NEUTRAL fail-safe（§9.3）。

### 2.5 Engine version & provenance

每个 engine module 顶部锁版本常量：

```python
# src/ict_trader/bias_engine/weekly.py 顶部
WEEKLY_BIAS_ENGINE_VERSION = "v0.1"
WEEKLY_BIAS_ENGINE_NAME = "weekly"
WEEKLY_BIAS_MODEL_TIER = "weekly_bias"       # caller intent per llm_provider_contract.md §4.1
WEEKLY_BIAS_DEFAULT_PROMPT = "weekly_bias_v0.md"
```

约束：

- 版本字符串走 `vMAJOR.MINOR` 形式；MAJOR bump 触发 backtest harness frozen cohort 切换（§12 + §13）；MINOR bump 表示 prompt 微调 / 接入 wiring 改但 schema 不变。
- 每次 PR 修改 prompt 文件 / engine 接入逻辑 → bump MINOR。
- 修改 SOP yaml 业务规则 → 由 Patrick / 产品域决定，**不**自动 bump engine version；engine 仅在自己 wiring 触达 SOP 业务规则的语义（如 prompt 段落表述）时跟随 bump。
- engine_version 在 LLM call log（per llm spec §7）作为额外 telemetry tag emit：

```jsonc
{
  "event": "llm.call",
  "model_tier": "weekly_bias",
  "tier_short": "opus",
  "engine_name": "weekly",                  // ★ 本 spec 新增
  "engine_version": "v0.1",                 // ★ 本 spec 新增
  "input_tokens": ..., "output_tokens": ..., "latency_ms": ...
}
```

`llm_provider_contract.md` §7 `event: "llm.call"` 字段集是开放的（已锁的字段是必填，可以新增）；本 spec 新增 `engine_name` / `engine_version` 不需 CCR llm spec，由本 spec §10 自行锁住。

---

## 3. Daily Bias Engine 复用 (现状 baseline，不重写)

### 3.1 现状 baseline

`src/ict_trader/bias_engine/daily.py` 360 LOC，`DailyBiasEngine.run(...)` async + `DailyBiasInput` / `DailyBiasOutput` Pydantic + `prompts/daily_bias_v0.md` 110 LOC。Sprint 1.B Phase 7 v0 已 merge 入 main；INN-EXEC-S1 scheduler `daily_bias` job handler 已 wire（per `scheduler_layer_contract.md` §3.5.1）。

**v0 spec 锁定不重写 daily 的理由**：

- daily.py + prompts 已经过 Patrick 验收 + recorded LLM 测试通过（acceptance baseline）。重写会丢这一阶段的真值。
- daily 形态恰好是其余 3 engine 的模板（共同 BiasEngine ABC §2 是抽出 daily 的共同部分）。先把 weekly / session / intraday 走通（它们形态对齐 daily），最后 B4 EXEC 收尾把 daily 迁移到通用 ABC，期间形态不破坏 daily 调用方。
- daily.py 已经是 fail-safe + cache + prompt-cache 完整；没有 production gap 需要 v0 修补。

### 3.2 接入 Narrative aggregator 形态

aggregator 接 4 个 bias output 时，daily 走完全相同的 envelope（per §2.3）：

```python
narrative = NarrativeAggregator().aggregate(
    daily_bias=daily_output,         # DailyBiasOutput, 已包含 engine_name="daily" / engine_version="v0.1"
    weekly_bias=weekly_output,
    session_bias=session_output,
    intraday_bias=intraday_output,
    current_ts=now_utc,
    snapshot_id=snapshot.id,         # 用于 narrative.snapshot_id 字段
)
```

约束：

- aggregator 不知道 daily output 是来自现有 360 LOC 的 daily.py 还是来自未来重写的 daily engine；它只读 `<DailyBiasOutput>` Pydantic 字段。
- daily output 当前 schema 字段集（`bias_direction` / `confidence` / `narrative_reason` / `draw_on_liquidity_target` / `pdh_level` / `pdl_level` / `expected_day_type` / `warnings`）已经覆盖 aggregator 在 §7.2 / §7.4 / §7.10 的所有读取需求（详 §3.3 微调列表）。

### 3.3 现有 daily 微调（B4 EXEC 同 PR 落，不属 B1 / B2 / B3 范围）

为了让 daily output 与新 weekly / session / intraday output 对齐 §2.3 共同 header，B4 EXEC 在收尾时做以下**不破坏字段语义**的微调：

1. 在 `DailyBiasOutput` 加 `engine_name: str = "daily"`、`engine_version: str = "v0.1"`、`generated_at: datetime` 三个 header 字段（per §2.3）。`extra="forbid"` 保留；下游 caller 已 frozen Pydantic，新增字段对 deserialization 安全（默认值有，旧 fixture 反序列化补默认值）。
2. `DailyBiasOutput.bias_direction` 字段名保持（aggregator 在 §7.4 读这个字段）。
3. `DailyBiasOutput.draw_on_liquidity_target: Decimal | None` 保留（aggregator 在 §7.10 读这个字段）。
4. 不动 `expected_day_type` enum（T1..T8 + UNKNOWN）—— 它是 aggregator 在 §7.4 选 `MarketNarrative.daily_profile` 的 fallback source（intraday engine 拿不到时回落 daily 的 expected_day_type）。
5. 不动 `prompts/daily_bias_v0.md`；本 spec 不动 daily prompt。

B4 EXEC PR 内对 daily.py 的改动量预期 < 30 LOC（仅加 3 个 header 字段 + 在 `_neutral_output` / `_parse_response` 构造处填值）。

### 3.4 daily engine model_tier 与 prompt path

锁定（与现有 yaml 一致）：

- `model_tier = "daily_bias"` （per llm_provider_contract.md §4.1 → tier_short = `sonnet`）
- prompt path = `src/ict_trader/bias_engine/prompts/daily_bias_v0.md`（不动）
- cache TTL = `caching.ttl_seconds_per_tier.daily_bias = 86400` （24h，per llm spec §6.2 表）

---

## 4. Weekly Bias Engine

### 4.1 SOP → Engine 映射

业务源：`knowledge/sops/bias/weekly_bias.yaml`（194 行）。本 spec 不重述业务步骤；engine 实施方（B1 EXEC）必须照 yaml 6 步 decision_steps 在 prompt 模板中逐条体现，不允许"简化为 4 步"或"跳过 step 5 经济日历"。

| SOP yaml 段 | Engine 字段 / wiring 映射 |
| --- | --- |
| `executor: hybrid` | engine 在 prompt 标"step 1-2-4-5 是代码 / data 给的 derived facts；step 3-6 LLM 主导推理"；caller 在 input 字段中传入"已计算的 IPDA 20D range / orderflow direction / dol candidates / caution_days"作为 derived facts，让 LLM 只专注 profile match + narrative 整合（per yaml `executor_hint: llm` 的 step 3 / step 6） |
| `trigger.frequency: weekly` `trigger.time: "Sun 18:00 ET"` | scheduler `weekly_bias` cron entry `0 18 * * 0` ET（详 §14.2 + scheduler spec §2.2 cross-flag §18.2）。本 spec 注：这个 cron 与 `daily_bias` `0 0 * * *` ET 之间隔约 6 小时，给 weekly 充分时间 LLM 执行 + cache write，daily Mon 00:00 ET 触发时 weekly 已 ready in Redis。 |
| `inputs.required.monthly_bias` | engine input `monthly_bias: MonthlyBiasOutput \| None`（v0 monthly engine defer，所以 v0 此字段总为 None；prompt 段在 `monthly_bias is None` 时显式 instruct LLM "走 weekly_candles_26w + IPDA_60_day 自跑 monthly approximation"，confidence cap 0.7） |
| `inputs.required.weekly_candles_10w` `daily_candles_30d` `ipda_20_day_state` `pmh_pml` / `pwh_pwl` `current_nwog` / `recent_nwog_list` `equal_highs_lows_list` | `WeeklyBiasInput` 字段（详 §4.2） |
| `inputs.optional.economic_calendar_week` | `WeeklyBiasInput.news_events_week: list[NewsEvent] \| None` |
| `output_schema.WeeklyBiasOutput` 13 fields | `WeeklyBiasOutput` Pydantic（详 §4.3） |
| `invalidation` 3 conditions | engine 不实施 invalidation 检测（invalidation 是下游 governance — narrative aggregator 在下次触发时按新输入重跑，旧 narrative 自动失效；不在 engine 内做"实时 monitor"轮询） |
| `cache.key: bias:weekly:{year}:{week}` `ttl: 604800` | caller scheduler 在 engine 调 LLM 之外按此 key 写 Redis（v0 单 instrument 路径 `cache:other:bias:weekly:<isoyear>:<isoweek>`；与 yaml 一致；§14.4） |
| `performance.max_execution_time: 60s` | engine LLM call timeout 60s（默认 yaml `bias.weekly.timeout_seconds: 60`） |
| `performance.retry_on_failure: 2` | LLMClient 内部 max_retries（per llm spec §5）；engine 不再额外 retry（避免双层 retry 把 cost 翻倍） |
| `performance.fallback: "用前周 weekly_bias + 告警"` | engine LLM chain exhausted → return NEUTRAL output + warnings；caller scheduler / aggregator 在 §7.5 missing-required 路径走"读上一周 cached weekly_output"作为 last-known-good fallback（详 §4.7） |
| `downstream_consumers: DAILY_BIAS_SOP / SESSION_BIAS_SOP / INTRADAY_PROFILE_BIAS_SOP` | aggregator 是唯一 narrative producer（§7）；这 3 个 SOP 通过 aggregator → narrative 间接消费，不直接读 weekly_output（caller transparency 不变量 §1.3.5） |

### 4.2 `WeeklyBiasInput`

```python
from datetime import datetime
from decimal import Decimal
from uuid import UUID
from pydantic import BaseModel, ConfigDict, Field
from ..data_pipeline.models import Candle
from .daily import LiquidityPoolSnapshot, FVGSnapshot, OBSnapshot, BiasDirection
# Reuse daily.py snapshot models so weekly + daily 共用同一 LLM context shape；prompt 复用 cache prefix。


class IPDAState(BaseModel):
    """20-day IPDA range derived facts (computed by caller before engine.run)."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    range_high: Decimal
    range_low: Decimal
    eq: Decimal                          # equilibrium = (high+low)/2
    quartile_25: Decimal
    quartile_75: Decimal
    current_price: Decimal
    position: str                        # "premium" / "discount" / "equilibrium" / "heart_of_delivery" / "outer_extreme"


class MonthlyBiasReference(BaseModel):
    """Compact reference into MonthlyBias when available;v0 always None."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    primary_monthly_dol: Decimal
    quarterly_shift_flag: bool
    intermarket_alignment: str           # aligned / divergent / mixed


class NewsEvent(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    name: str                            # "NFP" / "FOMC" / "CPI" / ...
    impact: str                          # "high" / "medium" / "low"
    scheduled_at: datetime               # UTC-aware
    forecast: str | None = None


class EqualLevel(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    side: str                            # "EQH" / "EQL"
    price: Decimal
    formed_ts: datetime


class WeeklyBiasInput(BaseModel):
    """Inputs for one Weekly Bias inference run."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # --- Common header (per §2.2) ---
    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    # --- Trigger / structural data (per yaml.inputs.required) ---
    weekly_candles_10w: list[Candle] = Field(default_factory=list)
    daily_candles_30d: list[Candle] = Field(default_factory=list)
    ipda_20_day_state: IPDAState
    pmh: Decimal | None = None
    pml: Decimal | None = None
    pwh: Decimal | None = None
    pwl: Decimal | None = None
    current_nwog: FVGSnapshot | None = None              # 周级 gap，复用 FVG snapshot shape
    recent_nwog_list: list[FVGSnapshot] = Field(default_factory=list)
    equal_levels: list[EqualLevel] = Field(default_factory=list)

    # --- Optional ---
    monthly_bias: MonthlyBiasReference | None = None     # v0 默认 None
    news_events_week: list[NewsEvent] | None = None

    # --- Quality modifiers / context ---
    last_week_weekly_output: "WeeklyBiasOutput | None" = None
    """前周 weekly output (cached);用于 LLM 自洽性检查 (yaml notes "继承 Monthly direction")"""
```

约束：

- 字段集 1:1 对应 `weekly_bias.yaml inputs.required + inputs.optional`；不允许 PR 内增删字段而不同步 yaml + 本 §4.2 表。
- `last_week_weekly_output` 是 caller scheduler 读 Redis `cache:other:bias:weekly:<isoyear>:<isoweek-1>` 在 engine.run 之前作为 input 传入；engine 自身不读 Redis（不变量 §1.3.7）。
- `monthly_bias` 在 v0 默认 None；prompt 在 None 时显式 instruct LLM"走自跑 IPDA approximation"路径；非 None 时 instruct LLM"参考 monthly direction，cap confidence by monthly.confidence + 0.1"。

### 4.3 `WeeklyBiasOutput`

```python
from enum import StrEnum


class WeeklyProfileID(StrEnum):
    """12 种 weekly profile per planning/models.py:WeeklyProfile + UNKNOWN."""

    UNKNOWN = "UNKNOWN"
    I_CLASSIC_TUESDAY_LOW = "I_CLASSIC_TUESDAY_LOW"
    II_CLASSIC_TUESDAY_HIGH = "II_CLASSIC_TUESDAY_HIGH"
    III_WEDNESDAY_LOW = "III_WEDNESDAY_LOW"
    IV_WEDNESDAY_HIGH = "IV_WEDNESDAY_HIGH"
    V_CONSOLIDATION_THU_BULLISH_REVERSAL = "V_CONSOLIDATION_THU_BULLISH_REVERSAL"
    VI_CONSOLIDATION_THU_BEARISH_REVERSAL = "VI_CONSOLIDATION_THU_BEARISH_REVERSAL"
    VII_CONSOLIDATION_MIDWEEK_RALLY = "VII_CONSOLIDATION_MIDWEEK_RALLY"
    VIII_CONSOLIDATION_MIDWEEK_DECLINE = "VIII_CONSOLIDATION_MIDWEEK_DECLINE"
    IX_SEEK_AND_DESTROY_BULLISH_FRIDAY = "IX_SEEK_AND_DESTROY_BULLISH_FRIDAY"
    X_SEEK_AND_DESTROY_BEARISH_FRIDAY = "X_SEEK_AND_DESTROY_BEARISH_FRIDAY"
    XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL = "XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL"
    XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL = "XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL"


class WeeklyPricePosition(StrEnum):
    PREMIUM = "premium"
    DISCOUNT = "discount"
    EQUILIBRIUM = "equilibrium"
    HEART_OF_DELIVERY = "heart_of_delivery"
    OUTER_EXTREME = "outer_extreme"


class PivotDay(StrEnum):
    MON = "Mon"
    TUE = "Tue"
    WED = "Wed"
    THU = "Thu"
    FRI = "Fri"


class WeeklyBiasOutput(BaseModel):
    """Structured output of one Weekly Bias inference."""

    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    # --- §2.3 共同 header (engine wiring 填，不让 LLM 填) ---
    engine_name: str = "weekly"
    engine_version: str = "v0.1"
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # --- weekly-specific fields per yaml.output_schema.WeeklyBiasOutput ---
    ipda_20d_range_high: Decimal
    ipda_20d_range_low: Decimal
    current_price_position: WeeklyPricePosition
    primary_dol: Decimal
    secondary_dol: Decimal | None = None
    matched_weekly_profile: WeeklyProfileID = WeeklyProfileID.UNKNOWN
    expected_pivot_day: PivotDay | None = None
    key_levels: list[Decimal] = Field(default_factory=list)
    caution_days: list[str] = Field(default_factory=list)   # ISO date strings "2026-05-08"


class WeeklyBiasInput(BaseModel):
    ...   # forward-ref 已在 §4.2 锁；Pydantic v2 self-ref via update_forward_refs 由 engine module 顶部统一处理
```

约束：

- `matched_weekly_profile` 默认 `UNKNOWN`；当 LLM 给出 confidence < `bias.weekly.profile_match_min_confidence`（默认 0.55）时强制 set 为 UNKNOWN（engine 在 `_parse_response` 后 post-process）。这是 v0 fail-safe — 避免 LLM hallucinate profile match。
- `bias_direction == NEUTRAL` 时 `matched_weekly_profile` 必须是 UNKNOWN / VII / VIII（前两个是 consolidation 含义，与 NEUTRAL 兼容）；其他 match 强制降级到 UNKNOWN（同 post-process）。
- `primary_dol` 必填；如 LLM 返回时是 NEUTRAL bias 但 confidence < 0.3，post-process 把 primary_dol 改写成 ipda_20d_range_high / low 中位（last-known-good），narrative_reason 记 "primary_dol forced to range mid due low confidence"。
- `caution_days` 是字符串列表（ISO date），LLM 输出的格式必须是 `YYYY-MM-DD`；`_parse_response` 用 `datetime.date.fromisoformat` 校验，失败的项 skip + warning。

### 4.4 Decision steps → prompt sections

prompt 模板 `prompts/weekly_bias_v0.md` 必须包含以下 6 个 step 的 LLM 指令段（与 yaml `decision_steps` 1:1 对应）；模板由 B1 EXEC 起草，本 spec 锁段落骨架：

```
# Weekly Bias Inference — System Prompt v0 (M2 Sprint)

You are the Weekly Bias inference module ...

## Methodology — ICT Weekly Bias

1. **IPDA 20-Day Range** (yaml step 1)
   - 给定 ipda_20_day_state，引用 ranges + position
   - Prompt instruct LLM "use derived facts, do not recompute geometry"

2. **HTF Orderflow direction** (yaml step 2)
   - 周线 K 线 HH/HL / LH/LL 结构识别
   - prompt instruct "weekly_candles_10w 序列已给，按 sequence 推断"

3. **Weekly Range Profile match** (yaml step 3, executor_hint: llm)
   - 12 种 profile 之一 + Seek & Destroy 周降权
   - LLM 主导；prompt 段必须列出 12 种 profile 的 short name + 每种的 trigger criteria（不重述详细业务，按 SOP yaml 引用）

4. **Draw on Liquidity** (yaml step 4)
   - PWH / PWL / PMH / PML / EQH-EQL / NWOG edge 候选
   - LLM 给 primary + secondary

5. **Economic calendar caution_days** (yaml step 5)
   - NFP / FOMC / CPI / PPI / FED 讲话；假日
   - LLM 标 caution_days ISO list

6. **综合 Weekly Bias** (yaml step 6, executor_hint: llm)
   - 所有上述综合给 direction + confidence + narrative_reason
```

约束：

- prompt 段落 6 个 step 顺序 + 段落层级（H2/H3）必须保持，LLM 走 step 顺序回答；prompt 中明确"返回严格 JSON 匹配 WeeklyBiasOutput schema，先 step-by-step 推理在 narrative_reason 里，最后 JSON 输出"。
- prompt 在 monthly_bias 缺失时显式段落"v0：monthly_bias = None；按 weekly_candles_26w + ipda_20_day_state 自跑 IPDA approximation；confidence cap 0.7"。
- prompt 在 last_week_weekly_output 非 None 时显式段落"参考前周 narrative + direction；如本周 ipda 已发生 weekly MSS（HH/HL → LH/LL 反转），confidence 提升 0.1，否则 cap by 前周 confidence + 0.1"。
- prompt 不包含具体价格 fixture / 历史 narrative 文本（不变量 §1.3.11）。

### 4.5 LLM 调用细节（weekly）

- `model_tier = "weekly_bias"` → tier_short = `opus` （per llm spec §4.1）
- DeepSeek mapping：`opus` → `deepseek-reasoner`（per llm spec §4.2）
- Anthropic fallback mapping：`opus` → `claude-opus-4-1`
- timeout_seconds = 60（与 yaml `performance.max_execution_time_seconds: 60` 一致）
- max_retries = 2（per yaml `performance.retry_on_failure: 2`；走 LLMClient 内部）
- Redis response cache TTL = 86400 (24h, per llm spec §6.2 表 `weekly_bias` line)
- caller-side cache key（高层）：`cache:other:bias:weekly:<isoyear>:<isoweek>`（与 yaml `cache.key` 一致；TTL 7d, 因为 weekly 一周内 read 复用合理）。注意：caller-side key TTL 7d，但 LLM response cache TTL 24h（不同层不同 TTL 共存，详 §4.8）。
- prompt_cache=True（默认）

### 4.6 Worked example — happy path

**输入**（NQ，2026-05-04 Sun 18:00 ET 触发，作为 ISO week 18 Mon 起手）：

```json
{
  "current_ts": "2026-05-04T22:00:00Z",
  "instrument": "NQ",
  "weekly_candles_10w": [...10 周线 K 线...],
  "daily_candles_30d": [...30 日 K 线...],
  "ipda_20_day_state": {
    "range_high": "18250.00",
    "range_low": "17680.00",
    "eq": "17965.00",
    "quartile_25": "17822.50",
    "quartile_75": "18107.50",
    "current_price": "18120.00",
    "position": "premium"
  },
  "pmh": "18450.00", "pml": "17500.00",
  "pwh": "18250.00", "pwl": "17820.00",
  "current_nwog": {"direction": "bullish", "high": "18180.00", "low": "18095.00", "formed_ts": "2026-05-04T22:00:00Z", "state": "active", "timeframe": "weekly"},
  "monthly_bias": null,
  "news_events_week": [{"name": "FOMC", "impact": "high", "scheduled_at": "2026-05-07T18:00:00Z"}],
  "last_week_weekly_output": {"bias_direction": "BULLISH", "confidence": 0.62, "matched_weekly_profile": "VII_CONSOLIDATION_MIDWEEK_RALLY", ...}
}
```

**LLM 输出（DeepSeek `deepseek-reasoner` 返回）**：

```json
{
  "bias_direction": "BULLISH",
  "confidence": 0.68,
  "narrative_reason": "TRIGGER: Price 18120 in IPDA premium quartile (75% level); weekly HL/HH structure intact (last 5 weekly closes higher highs);  current_nwog 18095-18180 unswept active. PWH 18250 untouched是 primary DOL.  QUALITY: monthly_bias 缺失 cap confidence 0.7;FOMC Wed 5/7 18:00 UTC = caution day;前周 confidence 0.62 + 本周 ipda 仍 premium 维持 → confidence 0.68. Weekly profile match VII (consolidation midweek rally) — Mon-Tue consolidation Tue/Wed pivot rally toward PWH.",
  "ipda_20d_range_high": "18250.00",
  "ipda_20d_range_low": "17680.00",
  "current_price_position": "premium",
  "primary_dol": "18250.00",
  "secondary_dol": "18450.00",
  "matched_weekly_profile": "VII_CONSOLIDATION_MIDWEEK_RALLY",
  "expected_pivot_day": "Wed",
  "key_levels": ["18250.00", "18107.50", "17965.00", "17680.00"],
  "caution_days": ["2026-05-07"],
  "warnings": ["monthly_bias_unavailable_v0"]
}
```

**Engine post-process**：

- `engine_name="weekly"` / `engine_version="v0.1"` / `generated_at = current_ts` 由 wiring 填。
- `confidence=0.68` 满足 `profile_match_min_confidence=0.55`，profile match 保留。
- output 通过 Pydantic frozen 校验返回。

**caller scheduler**：写 Redis `cache:other:bias:weekly:2026:18` TTL 7d，写 audit_log JSONB ctx，发 `bias.weekly.run` 结构化 log。aggregator（如本时刻其他 engine 都 ready 也会触发；周日 18:00 ET 实际只有 weekly 跑，aggregator 等到 Mon NY AM 再统一触发）。

### 4.7 Failure modes（weekly engine）

| 失败类型 | 路径 |
| --- | --- |
| LLM transient（network / 5xx / timeout） | LLMClient 内部 max_retries=2 后切 fallback chain；全 chain 失败 → engine return NEUTRAL output + warnings `["llm_chain_exhausted: <last_err_class>"]` |
| LLM 4xx（auth / quota / forbidden） | LLMClient 立刻切 fallback；同上链路；engine 不区分 4xx / 5xx，均落到 NEUTRAL fail-safe |
| LLM 返回空 text | LLMClient 内部抛 `_TransientLLMError`（per llm spec §2 contract） → 走 retry/fallback；最终 NEUTRAL |
| LLM 返回非 JSON / JSON 缺字段 / enum 不匹配 / decimal 解析失败 | engine `_parse_response` ValidationError → return NEUTRAL output + warnings `["parse_error: <ValidationError details head>", "raw_text_head: <first 200 chars>"]` |
| LLM 给 confidence > 1 / decimal 负值 / unknown enum | Pydantic `validate_assignment=True` + `extra="forbid"` 在构造时拒绝；engine fall through 到 ValidationError 路径同上 |
| `weekly_candles_10w` 不足 10 根 | engine 在 `run` 入口前 sanity-check；不足 → engine return NEUTRAL output + warnings `["insufficient_weekly_history"]`，**不**调 LLM（节省 cost） |
| `monthly_bias` None | 不视为失败（v0 monthly defer 是 expected）；prompt 走 §4.4 自跑 approximation 路径；output warnings 含 `"monthly_bias_unavailable_v0"` |
| `last_week_weekly_output` None（首次启动） | 不视为失败；prompt 走"无前周参考"路径；confidence cap 0.6（少一个交叉验证） |

aggregator 上层 last-known-good fallback 路径：

- engine return NEUTRAL（fail-safe）+ aggregator 判定 weekly required（per §7.5 时间窗判定）→ aggregator 读 caller scheduler 暴露的 last_known_good 路径（`bias.last_known_good_lookup_seconds: 604800` = 7d，per §14.3）
- aggregator 不直接读 Redis（不变量 §1.3.7 + §1.3.8 sync 纯函数）；这条 last-known-good 是 caller scheduler 在调 aggregator 之前先读 cached weekly output，传入 aggregator 作为 weekly_bias 参数。
- 如 last-known-good 也 None / stale > 7d → aggregator 走 fail-closed（§7.5）。

### 4.8 Idempotency / cache key（weekly）

```python
def cache_key(self, input_data: WeeklyBiasInput) -> str:
    iso_year, iso_week, _ = input_data.current_ts.isocalendar()
    return f"cache:other:bias:weekly:{iso_year}:{iso_week:02d}"
```

约束：

- 同一 ISO week 内重复调用走相同 cache key；caller scheduler 命中即跳过 engine.run（避免重复 LLM cost）。
- 强制重跑：caller 显式 `force_rerun=True`（cli `ict-trader bias --engine weekly --force` per cli spec extension §18.7）→ skip cache + 调 engine.run + 覆写 cache。
- weekly cache TTL 走 yaml `cache.ttl_seconds: 604800` （7 天，与 yaml 一致）。比 LLM response cache（24h）长，因为 caller-side key 命名是 ISO week + year，week-level 重复读多。LLM response cache 24h 是底层 Anthropic ephemeral / Redis shared 层 TTL，与 caller-side 7d 正交不冲突（命中即直接返回 cached output，避开 LLM；7d 之内每次 caller-side 命中都走"deserialize from Redis bytes"路径）。

---

## 5. Session Bias Engine

### 5.1 SOP → Engine 映射

业务源：`knowledge/sops/bias/session_bias.yaml`（167 行）。SOP 是 hybrid executor（step 1-3 代码 / step 4-5 LLM），session 短视野（每个 killzone 前独立运行）。

| SOP yaml 段 | Engine 字段 / wiring 映射 |
| --- | --- |
| `executor: hybrid` | input 字段含 `liquidity_landscape` / `swing_quality` / `prior_session_character` 三段 derived facts（caller 先算，传入 prompt）；prompt 让 LLM 主导 step 4 + step 5 |
| `trigger.events` 三 cron（London 01:50 / NY_AM 06:55 / NY_PM 13:25 ET）| scheduler `session_bias` 已用 `OrTrigger`（per scheduler spec §2.2 + §5.1）；本 spec 注：cron 与 yaml 时刻有 5 min 差（yaml 01:50 实际 cron 配 02:00 / 07:00 / 13:00 ET），由 scheduler spec / yaml 决定 final cron；本 spec 锁 engine 接受 caller 传入 `session_to_analyze` 字段 |
| `inputs.required.daily_bias` | `SessionBiasInput.daily_bias: DailyBiasOutput | None`（v0 走 caller 在 NY AM 时已有 daily output；session 触发时若 daily 还没 ready → engine NEUTRAL fail-safe） |
| `inputs.required.m15_candles_24h` `previous_session_summary` `current_wick_gradient` | 详 §5.2 |
| `inputs.required.session_to_analyze` enum | `SessionBiasInput.session_to_analyze: SessionEnum` |
| `inputs.optional.news_events_next_3h` | optional |
| `output_schema.SessionBiasOutput` 9 fields | 详 §5.3 |
| `cache.key: bias:session:{date}:{session}` `ttl: 28800` (8h) | caller-side key `cache:other:bias:session:<date>:<session>` 8h |
| `performance.max_execution_time: 20s` | engine timeout 20s |
| `performance.retry_on_failure: 1` | LLMClient max_retries=1（与 yaml 一致） |

### 5.2 `SessionBiasInput`

```python
class SessionEnum(StrEnum):
    ASIA = "Asia"
    LONDON = "London"
    NY_AM = "NY_AM"
    NY_PM = "NY_PM"


class SessionSummary(BaseModel):
    """Compact summary of a previous session."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    session: SessionEnum
    high: Decimal
    low: Decimal
    open: Decimal
    close: Decimal
    closed_at: datetime
    swept_liquidity: list[str] = Field(default_factory=list)   # e.g. ["BSL", "EQH"]
    notable_structure: list[str] = Field(default_factory=list) # e.g. ["MSS_bullish", "CISD_bearish"]


class WickGradientSnapshot(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)
    side: str                            # "upper" / "lower"
    gradient_pct: float                  # 0..1
    formed_ts: datetime


class SessionBiasInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    daily_bias: "DailyBiasOutput | None" = None
    session_to_analyze: SessionEnum
    m15_candles_24h: list[Candle] = Field(default_factory=list)
    previous_session_summary: SessionSummary
    current_wick_gradient: WickGradientSnapshot | None = None

    # derived facts (yaml step 1-3 是代码 / hybrid)
    liquidity_landscape: dict[str, list[Decimal]] = Field(default_factory=dict)
    """e.g. {'BSL': [...prices...], 'SSL': [...], 'EQH': [...], 'EQL': [...]}"""
    swing_quality: dict[str, str] = Field(default_factory=dict)
    """e.g. {'smooth_side': 'high', 'jagged_side': 'low'}"""
    prior_session_character: str | None = None
    """yaml step 3 derived: 'accumulation' / 'manipulation' / 'distribution' / 'unclear'"""

    news_events_next_3h: list[NewsEvent] | None = None
```

约束：

- `daily_bias` None 时 prompt 走 "session 单独分析（不参考 daily），confidence cap 0.5" 路径；engine output warnings 含 `"daily_bias_unavailable"`。
- `liquidity_landscape` / `swing_quality` / `prior_session_character` 是 derived facts；caller（trading_flow / scheduler handler）在调 engine.run 之前从 `MarketStateSnapshot` 派生（不在 engine 里实施 detector 逻辑）。
- `m15_candles_24h` 数量约束：≥80 根 m15 candle 才有效（24h × 4 = 96 normal，节假日 / DST 偏差给 80 buffer）；不足 → engine NEUTRAL fail-safe + warning `"insufficient_m15_history"`。

### 5.3 `SessionBiasOutput`

```python
class SessionBiasOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    engine_name: str = "session"
    engine_version: str = "v0.1"
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # session-specific per yaml.output_schema.SessionBiasOutput
    session: SessionEnum
    session_dol: Decimal
    prior_session_character: str           # accumulation / manipulation / distribution / unclear
    swing_quality_smooth_side: str         # 'high' / 'low' / 'unknown'
    swing_quality_jagged_side: str
    expansion_expectation: str = Field(min_length=1, max_length=500)
    expected_macro_windows: list[str] = Field(default_factory=list)
    """e.g. ['NY_AM_OPEN_KILLZONE', 'NY_AM_CPI_RELEASE']"""
```

约束：

- `session` 字段必须等于 input `session_to_analyze`（engine post-process 强制 sync；防 LLM hallucinate）。
- `session_dol` 必填；如 LLM 返回 NEUTRAL bias，post-process 把 session_dol 改为 input `previous_session_summary.high` / `low` 中位（last-known anchor）+ warnings `"session_dol_forced_to_prev_mid"`。
- `expansion_expectation` 是 SOP step 4 LLM 主导段；**不**强制结构化（自由文本，但 ≤500 字）；narrative_reason 与 expansion_expectation 都必填，但内容侧重不同（reason = trigger + quality；expansion = 本 session 该做什么）。

### 5.4 LLM 调用细节（session）

- `model_tier = "session_bias"` → tier_short = `sonnet`
- DeepSeek mapping：`sonnet` → `deepseek-chat`
- timeout_seconds = 20
- max_retries = 1
- Redis response cache TTL = 14400 (4h, per llm spec §6.2 表 session_bias 子档)
- caller-side cache key：`cache:other:bias:session:<YYYY-MM-DD>:<session>` （TTL 8h，与 yaml 一致）
- prompt_cache=True

### 5.5 Worked example — NY AM session

**输入**（NQ，2026-05-06 Tue 12:00 UTC ≈ 07:00 ET — NY AM 前 30 min）：

```json
{
  "current_ts": "2026-05-06T12:00:00Z",
  "instrument": "NQ",
  "session_to_analyze": "NY_AM",
  "daily_bias": {
    "engine_name": "daily", "bias_direction": "BULLISH", "confidence": 0.72,
    "draw_on_liquidity_target": "18250.00",
    "expected_day_type": "T1_TREND_BULLISH",
    "narrative_reason": "TRIGGER: PDH 18120 swept Mon...QUALITY: weekly bullish + DXY no flag..."
  },
  "previous_session_summary": {
    "session": "London", "high": "18180.00", "low": "18080.00",
    "open": "18100.00", "close": "18175.00",
    "closed_at": "2026-05-06T12:00:00Z",
    "swept_liquidity": ["EQH"], "notable_structure": ["MSS_bullish", "DISPLACEMENT_bullish"]
  },
  "m15_candles_24h": [...96 m15 candles...],
  "current_wick_gradient": {"side": "upper", "gradient_pct": 0.18, "formed_ts": "2026-05-06T11:45:00Z"},
  "liquidity_landscape": {"BSL": ["18250.00", "18450.00"], "SSL": ["18000.00", "17820.00"], "EQH": [], "EQL": ["17820.00"]},
  "swing_quality": {"smooth_side": "high", "jagged_side": "low"},
  "prior_session_character": "manipulation",
  "news_events_next_3h": [{"name": "JOLTS", "impact": "medium", "scheduled_at": "2026-05-06T14:00:00Z"}]
}
```

**LLM 输出（DeepSeek `deepseek-chat`）**：

```json
{
  "bias_direction": "BULLISH",
  "confidence": 0.71,
  "narrative_reason": "TRIGGER: London 已 sweep EQH 18175 + 形成 MSS_bullish + DISPLACEMENT_bullish 收 18175 接近 high；smooth side = high → 高侧仍是 DOL候选；prior_session = manipulation（窄幅 sweep + 单向收回）。QUALITY: daily bullish 0.72 强 alignment；upper wick 0.18 偏小不构成 reject；JOLTS 14:00 UTC 中冲击不 cap；session expansion expectation = NY AM 上行扫 BSL 18250。",
  "session": "NY_AM",
  "session_dol": "18250.00",
  "prior_session_character": "manipulation",
  "swing_quality_smooth_side": "high",
  "swing_quality_jagged_side": "low",
  "expansion_expectation": "NY AM 预期开盘后扫 BSL 18250，killzone 09:30-10:00 ET 主要 expansion 段；如 BSL swept 后 reverse 进入 retracement，进入 OTE / Unicorn 入场窗口。",
  "expected_macro_windows": ["NY_AM_OPEN_KILLZONE", "NY_LUNCH_MACRO_12_00_ET"],
  "warnings": []
}
```

**Engine post-process**：通过 frozen 构造；output cache 写 `cache:other:bias:session:2026-05-06:NY_AM` TTL 8h。

### 5.6 Failure modes（session engine）

同 §4.7 weekly 表，差异：

- session engine `max_retries=1`（yaml 锁），fail-safe 路径相同。
- `daily_bias` None 视为 degraded（不是失败）；confidence cap 0.5；warnings `"daily_bias_unavailable"`；engine 仍调 LLM。
- `previous_session_summary` 是 required；缺失（如 system 启动后 first session） → engine NEUTRAL fail-safe + warning `"prior_session_missing"`，**不**调 LLM。

### 5.7 caching key

```python
def cache_key(self, input_data: SessionBiasInput) -> str:
    date_str = input_data.current_ts.date().isoformat()
    return f"cache:other:bias:session:{date_str}:{input_data.session_to_analyze.value}"
```

约束：单日 3 个 session 各自独立 key；同一 session 同一 day 重复触发 hit cache。

---

## 6. Intraday Profile Bias Engine

### 6.1 SOP → Engine 映射

业务源：`knowledge/sops/bias/intraday_profile_bias.yaml`（170 行）。SOP hybrid executor，5 step；triggered NY 07:00 ET 每日。本 engine 是 v0 narrative chain 中"将 daily candle profile 落到 intraday level + recommended_entry_models 推荐"的关键层；SOP step 5 输出的 `recommended_entry_models` 是 setup_engine v1 sort hook 的输入（per setup_engine 现状：`UNICORN` / `OTE` 是固定枚举，v1 可能扩 `NY_REVERSAL_MODEL` / `NY_MANIPULATION_MODEL` — 不在 v0 范围）。

| SOP yaml 段 | Engine 字段 / wiring 映射 |
| --- | --- |
| `executor: hybrid` (step 1+3+4 代码 / step 2+5 LLM) | input 给 `london_session_summary` + `weekly_profile_alignment` 是 derived facts；prompt 让 LLM 主导 step 2 (daily profile match) + step 5 (intraday plan unify) |
| `trigger.frequency: daily` `time: 07:00 ET` | scheduler 加 `intraday_profile_bias` cron entry `0 7 * * *` ET（详 §14.2 + §18.2 cross-flag scheduler spec 加新 entry） |
| `inputs.required.daily_bias` `weekly_bias` | 详 §6.2 |
| `inputs.required.london_session_summary` | reuse `SessionSummary` Pydantic per §5.2 |
| `inputs.required.m15_candles_current_day` `pdh_pdl` `daily_open` `day_of_week` | 详 §6.2 |
| `output_schema.IntradayProfileBiasOutput` 8 fields | 详 §6.3 |
| `cache.key: bias:intraday_profile:{date}` `ttl: 86400` (24h) | caller-side key `cache:other:bias:intraday:<date>` 24h |
| `performance.max_execution_time: 30s` | engine timeout 30s |

### 6.2 `IntradayBiasInput`

```python
class WeekdayEnum(StrEnum):
    MON = "Mon"
    TUE = "Tue"
    WED = "Wed"
    THU = "Thu"
    FRI = "Fri"


class IntradayBiasInput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    current_ts: datetime
    instrument: str
    correlation_id: UUID | None = None

    daily_bias: "DailyBiasOutput | None"
    weekly_bias: "WeeklyBiasOutput | None"
    london_session_summary: SessionSummary
    m15_candles_current_day: list[Candle] = Field(default_factory=list)
    pdh: Decimal
    pdl: Decimal
    daily_open: Decimal
    day_of_week: WeekdayEnum
```

约束：

- `daily_bias` 必须是同一 trading_date 的 daily output；caller 责任校验（engine 不强 check 但 prompt 中 instruct LLM "如 daily_bias.generated_at 与 current_ts 不同日，按 daily_bias_stale 处理"）。
- `weekly_bias` None 时 prompt 走"intraday 单独分析"路径；confidence cap 0.55。
- `london_session_summary.session` 必须 = LONDON；engine 在入口前 sanity-check（防 caller 误传）。
- `m15_candles_current_day` ≥ 24 根（6h 已开盘）才视为有效；不足 → engine NEUTRAL fail-safe + warning。

### 6.3 `IntradayBiasOutput`

```python
class MatchedDailyProfile(StrEnum):
    """3 类 SOP 业务定义；与 contract DailyProfile (T1..T8) 通过 §6.5 物理映射。"""

    LONDON_REV_NY_CONT = "LONDON_REV_NY_CONT"
    NY_REVERSAL_PROFILE = "NY_REVERSAL_PROFILE"
    NY_MANIPULATION_PROFILE = "NY_MANIPULATION_PROFILE"
    NO_MATCH = "NO_MATCH"


class WeekdayProfile(StrEnum):
    MON_RESET = "Mon_reset"
    TUE_DIGEST = "Tue_digest"
    WED_MANIPULATION = "Wed_manipulation"
    THU_DISTRIBUTE = "Thu_distribute"
    FRI_TGIF = "Fri_tgif"


class IntradayBiasOutput(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    engine_name: str = "intraday"
    engine_version: str = "v0.1"
    generated_at: datetime
    bias_direction: BiasDirection
    confidence: float = Field(ge=0.0, le=1.0)
    narrative_reason: str = Field(min_length=1, max_length=2000)
    warnings: list[str] = Field(default_factory=list)

    # intraday-specific per yaml.output_schema.IntradayProfileBiasOutput
    matched_daily_profile: MatchedDailyProfile
    profile_confidence: float = Field(ge=0.0, le=1.0)
    weekday_profile: WeekdayProfile
    weekly_profile_alignment: bool | None = None
    expected_ny_am_behavior: str = Field(min_length=1, max_length=500)
    expected_ny_pm_behavior: str = Field(min_length=1, max_length=500)
    recommended_entry_models: list[str] = Field(default_factory=list)
    """e.g. ['UNICORN', 'OTE']；与 setup_engine SetupModel enum 对齐"""
    unified_invalidation: str = Field(min_length=1, max_length=300)
```

约束：

- `matched_daily_profile == NO_MATCH` 时 `bias_direction` 必须 NEUTRAL；engine post-process 强制（防 LLM 给出"NO_MATCH + bullish"自相矛盾输出）。
- `recommended_entry_models` 元素必须 ∈ `{"UNICORN", "OTE"}`（v0 setup 集合）；其他值由 engine post-process drop + warning。
- `unified_invalidation` 是 SOP "London 已朝 daily bias 方向扩张 → 今日低概率" 这条统一失效规则的 LLM 文字化；必填，非空。

### 6.4 LLM 调用细节（intraday）

- `model_tier = "intraday_bias"` （**新增 caller intent**, per §18.4 cross-flag llm_provider_contract.md routing 表新增此条目；mapping 参 sonnet → `deepseek-chat`）
- timeout_seconds = 30
- max_retries = 1
- Redis response cache TTL = 14400 (4h，与 session 同档，因为 intraday + session 性质都是 "session-window-scope"；详 §18.4 llm spec routing 表 intraday_bias 默认走 sonnet 子档 4h TTL)
- caller-side cache key：`cache:other:bias:intraday:<YYYY-MM-DD>` （TTL 24h）
- prompt_cache=True

### 6.5 `MatchedDailyProfile` ↔ `DailyProfile` (T1..T8) 物理映射

`MarketNarrative.daily_profile` 是 `DailyProfile` enum（T1..T8 + UNKNOWN，per `planning/models.py`）。intraday engine 输出 `matched_daily_profile`（3 类 + NO_MATCH）。aggregator 在 §7.4 把 3 类 SOP 业务标签映射回 T1..T8 + 方向：

| SOP `matched_daily_profile` | aggregator 映射到 `MarketNarrative.daily_profile` | 决策依据 |
| --- | --- | --- |
| `LONDON_REV_NY_CONT` + bias BULLISH | `T1_TREND_BULLISH_OLHC` | LR-NYC 是 trend day 形态（OLHC），London 反转后 NY 顺 daily bias 延续 |
| `LONDON_REV_NY_CONT` + bias BEARISH | `T2_TREND_BEARISH_OHLC` | 同上反向 |
| `NY_REVERSAL_PROFILE` + bias BULLISH | `T3_NY_REVERSAL_BULLISH` | NY Reversal 在 daily bullish 上下文 = NY 亲自拍底反转上涨 |
| `NY_REVERSAL_PROFILE` + bias BEARISH | `T4_NY_REVERSAL_BEARISH` | 同上反向 |
| `NY_MANIPULATION_PROFILE` + bias BULLISH | `T5_NY_MANIPULATION_BULLISH` | NY Manipulation 在 daily bullish 上下文 = NY 先扫 SSL 再反向上涨 |
| `NY_MANIPULATION_PROFILE` + bias BEARISH | `T6_NY_MANIPULATION_BEARISH` | 同上反向 |
| `NO_MATCH` 或 bias NEUTRAL | `T7_RANGE_OR_INSIDE_DAY` | 无 profile match → 默认 range/inside 处理 |
| 任意 + 当 daily.expected_day_type == T8 | `T8_REVERSAL_DAY_MIDDAY_PIVOT` | T8 由 daily engine 主导（catalyst-driven），intraday 不覆写 |

aggregator §7.4 算法实现这条映射（不在 engine 内部映射；engine 只输出 SOP-native enum，让 mapping 单独 testable）。

### 6.6 Worked example — Tue NY 07:00 ET

**输入**（NQ，2026-05-06 Tue 11:00 UTC ≈ 07:00 ET）：

```json
{
  "current_ts": "2026-05-06T11:00:00Z",
  "instrument": "NQ",
  "daily_bias": { "bias_direction": "BULLISH", "confidence": 0.72, "expected_day_type": "T1_TREND_BULLISH", "draw_on_liquidity_target": "18250.00", ... },
  "weekly_bias": { "bias_direction": "BULLISH", "confidence": 0.68, "matched_weekly_profile": "VII_CONSOLIDATION_MIDWEEK_RALLY", "expected_pivot_day": "Wed", ... },
  "london_session_summary": {
    "session": "London", "high": "18180.00", "low": "18080.00",
    "open": "18100.00", "close": "18175.00",
    "swept_liquidity": ["EQH"], "notable_structure": ["MSS_bullish", "DISPLACEMENT_bullish"]
  },
  "m15_candles_current_day": [...28 candles...],
  "pdh": "18120.00", "pdl": "17980.00",
  "daily_open": "18105.00",
  "day_of_week": "Tue"
}
```

**LLM 输出**：

```json
{
  "bias_direction": "BULLISH",
  "confidence": 0.69,
  "narrative_reason": "TRIGGER: London close 18175 + sweep EQH + MSS_bullish 表明 London 已完成日内低 (18080) + reversal 信号；NY 顺 daily bias 延续概率高 → LR > NY Cont profile (Profile #1)。weekly profile VII (mid-week rally) Tue/Wed pivot 期，alignment yes。 QUALITY: daily 0.72 + weekly 0.68 强 alignment；Tue digest weekday profile 倾向 consolidation pattern → confidence 不到 0.75 cap。",
  "matched_daily_profile": "LONDON_REV_NY_CONT",
  "profile_confidence": 0.72,
  "weekday_profile": "Tue_digest",
  "weekly_profile_alignment": true,
  "expected_ny_am_behavior": "NY AM 09:30-10:00 ET killzone 上行扫 BSL 18250；09:00-09:30 retracement 形成 OTE/Unicorn 入场窗口；如 BSL 18250 在 09:30 前已达 → 红旗 (HTF 目标已达)，今日不再追多。",
  "expected_ny_pm_behavior": "NY PM 13:30-15:00 ET 若 NY AM 已达 18250 → consolidation；若未达 → second push toward 18250 + 可能 18450 (PMH)。",
  "recommended_entry_models": ["UNICORN", "OTE"],
  "unified_invalidation": "London 已朝 daily bias 方向扩张 → 今日低概率（per daily-profiles.md 统一失效规则）；当前 London 收 18175 < daily DOL 18250 → 仍未扩张到 daily 目标，profile 有效；如 NY 09:30 前 18250 已达 → invalidate profile 为低概率。",
  "warnings": []
}
```

**aggregator 映射**：`matched_daily_profile == LONDON_REV_NY_CONT` + `bias_direction == BULLISH` → `MarketNarrative.daily_profile = T1_TREND_BULLISH_OLHC`（per §6.5 表）。

### 6.7 Failure modes（intraday engine）

同 §4.7 weekly 表；差异：

- `daily_bias` None 视为 critical degrade（不是 failure）；confidence cap 0.4；warnings `"daily_bias_unavailable_v0"`。
- `weekly_bias` None 视为 medium degrade；confidence cap 0.55。
- `m15_candles_current_day` < 24 根 → NEUTRAL fail-safe + warning `"insufficient_intraday_history"`，**不**调 LLM。

### 6.8 caching key

```python
def cache_key(self, input_data: IntradayBiasInput) -> str:
    return f"cache:other:bias:intraday:{input_data.current_ts.date().isoformat()}"
```

---

## 7. Narrative Aggregator (新模块 `src/ict_trader/narrative/`)

### 7.1 模块边界

- 目录：`src/ict_trader/narrative/`
- 文件：
  - `__init__.py` - 公共导出
  - `aggregator.py` - `NarrativeAggregator` class + `aggregate(...)` 主函数
  - `models.py` - aggregator 内部 dataclass（`AggregatorWarnings` enum / `_DOLEntry` / 中间状态）；不重写 `MarketNarrative`（沿用 `planning.models.MarketNarrative` per contract §5.1）
  - `priority.py` - conflict resolution 算子（pure 函数，单独 testable）
  - `dol_hierarchy.py` - DOL stack 聚合（pure 函数）
  - `confidence.py` - confidence aggregation 公式
  - `regime.py` - market_regime 推导
- 测试：
  - `tests/unit/narrative/test_aggregator.py`
  - `tests/unit/narrative/test_priority.py`
  - `tests/unit/narrative/test_dol_hierarchy.py`
  - `tests/unit/narrative/test_confidence.py`
  - `tests/unit/narrative/test_regime.py`
  - `tests/property/narrative/test_aggregator_invariants.py` (Hypothesis-based)
  - `tests/integration/narrative/test_chain_acceptance.py` (4 engine + aggregator + recorded LLM)

### 7.2 `MarketNarrative` 终态 schema

`MarketNarrative` 已在 `planning.models` 锁定（per contracts.md §5.1）。本 spec 锁 v0 narrative aggregator 输出形态：

```python
# 现有字段 (per planning/models.py:126-158, 不动)
class MarketNarrative(BaseModel):
    id: UUID
    snapshot_id: UUID
    generated_at: datetime
    directional_bias: Direction               # bullish / bearish / neutral
    draw_on_liquidity: EntityRef | Decimal | None
    confidence: float
    weekly_profile: WeeklyProfile | None
    daily_profile: DailyProfile | None
    session_state: SessionState | None
    market_regime: MarketRegime | None
    reasoning: str
    invalidation_notes: list[str]
    warnings: list[str]


# v0.1 新增字段（CCR draft §17，B4 EXEC 同 PR 走 CCR 进 contract）
    dol_hierarchy: list[DOLEntry] = Field(default_factory=list)
    """Stacked DOL targets from each contributing bias engine, ordered by HTF→LTF.
    Element 0 is weekly DOL; element 3 is intraday DOL (when available)."""

    evidence: list[EntityRef] = Field(default_factory=list)
    """Aggregated evidence refs from all 4 contributing engine outputs."""

    aggregator_warnings: list[str] = Field(default_factory=list)
    """Aggregator-level warnings (e.g. 'bias_disagreement', 'weekly_unavailable_lkg').
    Distinct from `warnings` field which is per-engine narrative_warnings concatenation."""

    engine_versions: dict[str, str] = Field(default_factory=dict)
    """{'daily': 'v0.1', 'weekly': 'v0.1', 'session': 'v0.1', 'intraday': 'v0.1'}.
    Used by backtest harness (§12) to frozen replay cohort."""

    aggregator_version: str = "v0.1"
    """NarrativeAggregator version (separate from per-engine versions)."""
```

新增 `DOLEntry`（CCR draft §17.1）：

```python
class DOLEntry(BaseModel):
    model_config = ConfigDict(frozen=True)

    source_engine: str                # "weekly" / "daily" / "session" / "intraday"
    target: EntityRef | Decimal
    confidence: float                 # 该层 source bias 的 confidence
    rank: int                         # 0=primary, 1=secondary, 2=tertiary
```

### 7.3 `NarrativeAggregator` API

```python
class NarrativeAggregator:
    """Pure-function aggregator: 4 bias outputs -> MarketNarrative (or None)."""

    aggregator_version: str = "v0.1"

    def __init__(self, *, config: AggregatorConfig | None = None) -> None:
        self._config = config or AggregatorConfig()

    def aggregate(
        self,
        *,
        daily_bias: DailyBiasOutput | None,
        weekly_bias: WeeklyBiasOutput | None,
        session_bias: SessionBiasOutput | None,
        intraday_bias: IntradayBiasOutput | None,
        current_ts: datetime,
        snapshot_id: UUID,
        instrument: str = "NQ",
    ) -> MarketNarrative | None:
        """Aggregate 4 bias outputs into a MarketNarrative.

        Returns:
            MarketNarrative if at least one required bias is available
            (per §7.5 time-window rules) and no fail-closed condition triggers.
            None if fail-closed (caller planning must skip plan build).
        """
        ...
```

约束：

- sync 纯函数（不变量 §1.3.8）。
- 输入是 4 个可选 `<XxxBiasOutput>`；NEUTRAL bias 视同"engine missing"（per §1.3.4）。
- 输出 None = fail-closed（caller skip plan build）；输出 MarketNarrative = aggregator 满足 §7.5 required 集合。
- `current_ts` 必填；UTC-aware（不变量 §1.3.6）。
- `snapshot_id` 必填；写入 `MarketNarrative.snapshot_id` 字段；planning builder 在 §5.1 校验 snapshot_id 一致。

### 7.4 Conflict resolution（核心算法）

#### 7.4.1 优先级与 rationale

锁定优先级 `intraday > session > daily > weekly`（v0 default；可在 yaml `bias.aggregator.priority_order` 调）。

**Rationale**：

- weekly_bias.yaml `depends_on_sops` 含 `MONTHLY_BIAS_SOP`；daily_bias.yaml 含 `WEEKLY_BIAS_SOP`；session_bias.yaml 含 `DAILY_BIAS_SOP`；intraday_bias.yaml 含 `DAILY_BIAS_SOP + WEEKLY_BIAS_SOP`。
- 这意味着 intraday 在 LLM prompt 中已读取 daily + weekly 输出；session 已读取 daily；daily 已读取 weekly。**lower TF 已经 reconcile 过 HTF**。
- 若 intraday BULLISH 而 weekly BEARISH，intraday 的"BULLISH"是已经看过 weekly 的"BEARISH"才下的判断（"今日是反弹日"），是 informed counter-trend，不是噪声。
- 单独看 weekly 的 BEARISH 是过去 1 周的视角；当下的 intraday + session 是当下视角。
- HTF Top-Down 链（per SOUL）的语义是 "HTF 给方向 / 上下文，LTF 给入场时机"。当下交易决策的 directional_bias 应取 LTF 已综合 HTF 后的结论。

**Trade-off**：

- 优点：靠近实际入场层的 bias 主导决策，避免"昨天的 weekly 锁死今天的 trade"。
- 缺点：当 intraday LLM 失误 / hallucinate（confidence 0.6 但实际是噪声），会 override HTF 真实结构。
- 缓解：§7.4.3 confidence threshold 走 fallback；§7.4.4 disagreement penalty 让最终 confidence 降级，让 risk 层用低仓位执行。

#### 7.4.2 directional_bias 选择算法

```python
def resolve_directional_bias(
    intraday: IntradayBiasOutput | None,
    session: SessionBiasOutput | None,
    daily: DailyBiasOutput | None,
    weekly: WeeklyBiasOutput | None,
    config: AggregatorConfig,
) -> tuple[Direction, list[str]]:
    """Returns (directional_bias, aggregator_warnings)."""

    aggregator_warnings: list[str] = []
    candidates_in_priority = [
        ("intraday", intraday),
        ("session", session),
        ("daily", daily),
        ("weekly", weekly),
    ]

    # Walk priority order; pick highest-priority NON-NEUTRAL with confidence >= threshold
    chosen_source = None
    chosen_direction = None
    chosen_confidence = None

    for source_name, bias in candidates_in_priority:
        if bias is None:
            continue
        if bias.bias_direction == BiasDirection.NEUTRAL:
            continue
        if bias.confidence < config.min_directional_confidence:  # default 0.45
            aggregator_warnings.append(
                f"{source_name}_below_threshold:conf={bias.confidence:.2f}"
            )
            continue
        chosen_source = source_name
        chosen_direction = bias.bias_direction
        chosen_confidence = bias.confidence
        break

    if chosen_source is None:
        # All None / NEUTRAL / below threshold -> NEUTRAL aggregate
        return Direction.NEUTRAL, aggregator_warnings + ["no_directional_consensus"]

    # Disagreement penalty: count how many other-priority engines disagree
    disagreements = 0
    for source_name, bias in candidates_in_priority:
        if source_name == chosen_source:
            continue
        if bias is None or bias.bias_direction == BiasDirection.NEUTRAL:
            continue
        if bias.bias_direction != chosen_direction:
            disagreements += 1
            aggregator_warnings.append(
                f"{source_name}_disagrees:{bias.bias_direction.value.lower()}"
            )

    return _direction_from_bias(chosen_direction), aggregator_warnings
```

`_direction_from_bias` 把 `BiasDirection.BULLISH` 映射到 `Direction.BULLISH` 等（两个 enum 相同字符串）。

#### 7.4.3 confidence aggregation

```python
def resolve_confidence(
    intraday, session, daily, weekly,
    chosen_source: str,
    chosen_direction: Direction,
    config: AggregatorConfig,
) -> float:
    """Geometric mean of available confidences with disagreement penalty."""

    confidences = []
    for source_name, bias in [("intraday", intraday), ("session", session),
                                ("daily", daily), ("weekly", weekly)]:
        if bias is None or bias.bias_direction == BiasDirection.NEUTRAL:
            continue
        if bias.bias_direction != chosen_direction:
            # Disagreement penalty: contributes 1 - confidence (inverted)
            confidences.append(max(0.05, 1.0 - bias.confidence))
        else:
            confidences.append(bias.confidence)

    if not confidences:
        return 0.0

    # geometric mean
    product = 1.0
    for c in confidences:
        product *= max(0.01, c)  # floor 0.01 to avoid zero
    geo = product ** (1.0 / len(confidences))

    # cap by chosen source confidence (don't inflate beyond LTF source)
    chosen_conf = _confidence_of(chosen_source, intraday, session, daily, weekly)
    return min(geo, chosen_conf)
```

约束：

- geometric mean (vs arithmetic) 因为 disagreement 是 multiplicative penalty（一个 layer disagree 把整体 confidence 拉低更多）。
- floor 0.01 避免 product → 0 时 numerical underflow。
- cap by chosen source 防止"两个 disagreement layer 互相抵消反而 inflate 主 layer"的反直觉行为。

#### 7.4.4 missing input fail-closed (required engine 集合)

`config.required_engines_per_window` 表（默认 §14.3 锁）：

| time window (ET) | required engines | rationale |
| --- | --- | --- |
| `Mon 00:00 - Mon 06:00` | `{weekly}` | 周一开盘前 daily / session / intraday 还没 fire；weekly 是唯一权威 |
| `Mon 06:00 - Mon 07:00` | `{weekly, daily}` | daily 已 fire，session 还没 |
| `Mon 07:00 - Mon 12:00` | `{weekly, daily, intraday, session(NY_AM)}` | NY AM open 之前所有 4 个都应 ready |
| `daily 06:00 - 07:00 (Tue-Fri)` | `{daily}` (weekly 必须 LKG 可用) | weekly 已是 LKG cache 路径 |
| `Tue-Fri 07:00 onward` | `{daily, intraday}` (session 按 session-of-current-time) | intraday + active session bias |
| `Asia session (Tue-Fri 17:00 ET - 02:00 ET)` | `{daily(prev), session(Asia)}` | daily 仍是当日 06:00 fire 的 |

aggregator 在 `aggregate(...)` 内部按 `current_ts` 落入哪个 window 判定 required；缺失 required → 返回 None（fail-closed）。

#### 7.4.5 weekly_profile 选择

```python
def resolve_weekly_profile(weekly: WeeklyBiasOutput | None) -> WeeklyProfile | None:
    if weekly is None:
        return None
    if weekly.matched_weekly_profile == WeeklyProfileID.UNKNOWN:
        return WeeklyProfile.UNKNOWN
    return WeeklyProfile(weekly.matched_weekly_profile.value)
```

约束：weekly_profile 唯一来源是 weekly engine；其他 engine 不得覆写。

#### 7.4.6 daily_profile 选择

```python
def resolve_daily_profile(
    intraday: IntradayBiasOutput | None,
    daily: DailyBiasOutput | None,
    chosen_direction: Direction,
) -> DailyProfile | None:
    """intraday primary; daily.expected_day_type fallback (per §6.5 mapping)."""

    if intraday is not None and intraday.matched_daily_profile != MatchedDailyProfile.NO_MATCH:
        # Apply §6.5 physical mapping table
        return _map_intraday_to_daily_profile(intraday.matched_daily_profile, chosen_direction)
    if daily is not None and daily.expected_day_type != ExpectedDayType.UNKNOWN:
        # Daily engine T1..T8 直接对应 DailyProfile T1..T8 + UNKNOWN
        return DailyProfile(daily.expected_day_type.value)
    return DailyProfile.UNKNOWN
```

#### 7.4.7 session_state 选择

```python
def resolve_session_state(
    session: SessionBiasOutput | None,
    chosen_direction: Direction,
    current_ts: datetime,
    config: AggregatorConfig,
) -> SessionState | None:
    if session is None:
        return None

    permission = (
        SessionPermission.ALLOWED
        if session.bias_direction != BiasDirection.NEUTRAL
        else SessionPermission.BLOCKED
    )
    return SessionState(
        session=session.session.value,
        permission=permission,
        direction=chosen_direction if permission == SessionPermission.ALLOWED else None,
        reason=session.expansion_expectation[:200],
        no_trade_reasons=[w for w in session.warnings if w.startswith("no_trade")],
    )
```

约束：`session_state.direction` 必须 = aggregator 最终 `directional_bias`（不是 session.bias_direction），保持 narrative 一致性；planning builder §5.1 校验 SessionState.direction == narrative.directional_bias。

#### 7.4.8 market_regime 推导

```python
def resolve_market_regime(
    weekly: WeeklyBiasOutput | None,
    daily: DailyBiasOutput | None,
    intraday: IntradayBiasOutput | None,
    chosen_direction: Direction,
    confidence: float,
) -> MarketRegime:
    """Derive M1 contract MarketRegime from bias chain."""

    if confidence < 0.4:
        return MarketRegime.NO_TRADE
    if intraday is not None and intraday.matched_daily_profile == MatchedDailyProfile.NY_REVERSAL_PROFILE:
        return MarketRegime.NEWS_DRIVEN  # NY reversal 通常 catalyst-driven
    if daily is not None and daily.expected_day_type in {
        ExpectedDayType.T1_TREND_BULLISH, ExpectedDayType.T2_TREND_BEARISH,
    }:
        if weekly is not None and weekly.current_price_position == WeeklyPricePosition.PREMIUM:
            return MarketRegime.DELIVERY_TO_DISCOUNT if chosen_direction == Direction.BEARISH else MarketRegime.TRENDING
        if weekly is not None and weekly.current_price_position == WeeklyPricePosition.DISCOUNT:
            return MarketRegime.DELIVERY_TO_PREMIUM if chosen_direction == Direction.BULLISH else MarketRegime.TRENDING
        return MarketRegime.TRENDING
    if daily is not None and daily.expected_day_type == ExpectedDayType.T7_RANGE_OR_INSIDE:
        return MarketRegime.RANGING
    return MarketRegime.UNKNOWN
```

约束：MarketRegime.UNKNOWN 在 planning §5.0 fail-closed 触发拒绝 plan；故 aggregator 在 `confidence >= 0.4` 时尽量给非 UNKNOWN。

### 7.5 Required engine 集合判定

详 §7.4.4 表。aggregator 实施伪代码：

```python
def is_within_window(ts: datetime, start_hm: tuple[int, int], end_hm: tuple[int, int]) -> bool:
    et = ts.astimezone(ZoneInfo("America/New_York"))
    start = et.replace(hour=start_hm[0], minute=start_hm[1], second=0, microsecond=0)
    end = et.replace(hour=end_hm[0], minute=end_hm[1], second=0, microsecond=0)
    return start <= et < end


def required_engines(current_ts: datetime, day_of_week: int) -> set[str]:
    """day_of_week: 0=Mon...6=Sun."""
    if day_of_week == 0:  # Mon
        if is_within_window(current_ts, (0, 0), (6, 0)):
            return {"weekly"}
        if is_within_window(current_ts, (6, 0), (7, 0)):
            return {"weekly", "daily"}
        if is_within_window(current_ts, (7, 0), (12, 0)):
            return {"weekly", "daily", "intraday", "session"}
        # Mon afternoon -> 同 Tue-Fri afternoon 路径
    if 0 <= day_of_week <= 4:
        if is_within_window(current_ts, (6, 0), (7, 0)):
            return {"daily"}
        if is_within_window(current_ts, (7, 0), (17, 0)):
            return {"daily", "intraday", "session"}
    # Asia session windows / weekend
    return {"daily"}
```

约束：

- `weekly` 在 Mon 00:00-12:00 ET window required；其他时段 weekly 必须以 last-known-good 形式可用（caller scheduler 责任传入 cached weekly_bias）。
- 周末（Sat/Sun，市场关闭）aggregator 不应被调用；caller scheduler 不在周末触发 narrative；防御性 fallback 是 `{daily}` 让 spec 完整。

### 7.6 narrative.reasoning 拼装

```python
def compose_reasoning(weekly, daily, session, intraday) -> str:
    parts = []
    if weekly is not None:
        parts.append(f"## WEEKLY (v{weekly.engine_version}, conf={weekly.confidence:.2f})\n{weekly.narrative_reason}")
    if daily is not None:
        parts.append(f"## DAILY (v{daily.engine_version}, conf={daily.confidence:.2f})\n{daily.narrative_reason}")
    if session is not None:
        parts.append(f"## SESSION-{session.session.value} (v{session.engine_version}, conf={session.confidence:.2f})\n{session.narrative_reason}")
    if intraday is not None:
        parts.append(f"## INTRADAY (v{intraday.engine_version}, conf={intraday.confidence:.2f})\n{intraday.narrative_reason}")
    return "\n\n".join(parts)
```

约束：

- 不调 LLM 二次合成（per §1.2.6 out-of-range）；纯字符串拼接 + 可读 section header。
- 总长度按 `MarketNarrative.reasoning` 字段 max_length（contract 未限）；aggregator 内部如总长度 > 8000 字 → truncate 每 engine reasoning 到 1500 字 + 添加 `[truncated]` 标记。

### 7.7 Worked example — happy path（NY AM Tue）

输入：4 个 engine output 都 ready（前述 §4.6 / §5.5 / §6.6 + daily 假设 BULLISH conf 0.72）。

```python
result = aggregator.aggregate(
    daily_bias=daily_output,        # BULLISH 0.72
    weekly_bias=weekly_output,      # BULLISH 0.68
    session_bias=session_output,    # BULLISH 0.71 (NY_AM)
    intraday_bias=intraday_output,  # BULLISH 0.69
    current_ts=datetime(2026, 5, 6, 12, 0, 0, tzinfo=UTC),  # 08:00 ET
    snapshot_id=snapshot.id,
)
```

执行：

- `required_engines` 在 Tue 08:00 ET window → {daily, intraday, session}；4 个都有 → 通过 fail-closed 检查
- `resolve_directional_bias`：priority intraday → BULLISH conf 0.69 ≥ 0.45 → chosen
- 其他 3 都 BULLISH → 0 disagreement → no penalty warnings
- `resolve_confidence`：geometric_mean(0.69, 0.71, 0.72, 0.68) = 0.700 → cap by intraday 0.69 → final 0.69
- `resolve_weekly_profile`：weekly_output.matched = VII → `WeeklyProfile.VII_CONSOLIDATION_MIDWEEK_RALLY`
- `resolve_daily_profile`：intraday.matched = LONDON_REV_NY_CONT + BULLISH → §6.5 → `DailyProfile.T1_TREND_BULLISH_OLHC`
- `resolve_session_state`：SessionState(session="NY_AM", permission=ALLOWED, direction=BULLISH, reason="NY AM 09:30...18250", no_trade_reasons=[])
- `resolve_market_regime`：T1 trend + weekly premium + BULLISH → TRENDING (per §7.4.8)
- `resolve_dol_hierarchy`：[weekly DOL 18250, daily DOL 18250, session DOL 18250, intraday DOL 18250]（重复都是 18250；aggregator dedup 后只留一条 with rank 0）
- `compose_reasoning`：4 段拼接

输出：

```python
MarketNarrative(
    snapshot_id=snapshot.id,
    generated_at=datetime(2026, 5, 6, 12, 0, 0, tzinfo=UTC),
    directional_bias=Direction.BULLISH,
    draw_on_liquidity=Decimal("18250.00"),
    confidence=0.69,
    weekly_profile=WeeklyProfile.VII_CONSOLIDATION_MIDWEEK_RALLY,
    daily_profile=DailyProfile.T1_TREND_BULLISH_OLHC,
    session_state=SessionState(...),
    market_regime=MarketRegime.TRENDING,
    reasoning="## WEEKLY ...\n\n## DAILY ...\n\n## SESSION-NY_AM ...\n\n## INTRADAY ...",
    invalidation_notes=[
        "London 已朝 daily bias 方向扩张 → 今日低概率（intraday unified_invalidation）",
        "如 NY 09:30 前 18250 已达 → invalidate (intraday)",
    ],
    warnings=["monthly_bias_unavailable_v0"],
    aggregator_warnings=[],
    dol_hierarchy=[
        DOLEntry(source_engine="weekly", target=Decimal("18250"), confidence=0.68, rank=0),
        DOLEntry(source_engine="daily", target=Decimal("18250"), confidence=0.72, rank=0),
        DOLEntry(source_engine="session", target=Decimal("18250"), confidence=0.71, rank=0),
        DOLEntry(source_engine="intraday", target=Decimal("18250"), confidence=0.69, rank=0),
    ],
    evidence=[],  # v0 暂空（detector entity 集成 v0.1）
    engine_versions={"daily": "v0.1", "weekly": "v0.1", "session": "v0.1", "intraday": "v0.1"},
    aggregator_version="v0.1",
)
```

### 7.8 Worked example — bias disagreement

输入：

- weekly BEARISH conf 0.65
- daily BULLISH conf 0.55 (FOMC 后 daily 反转)
- session (NY_AM) BULLISH conf 0.62
- intraday BULLISH conf 0.6

执行：

- priority intraday BULLISH conf 0.6 ≥ 0.45 → chosen
- weekly BEARISH disagrees → +1 penalty + warning `"weekly_disagrees:bearish"`
- session BULLISH agrees / daily BULLISH agrees / intraday self
- `resolve_confidence`：geometric_mean over [intraday 0.6, session 0.62, daily 0.55, (1-0.65)=0.35 weekly_inverted] = (0.6*0.62*0.55*0.35)^(1/4) = 0.516 → cap by intraday 0.6 → final 0.516
- `resolve_market_regime`：confidence 0.516 ≥ 0.4，daily T7 假设 → RANGING（如 daily 是 T1 → TRENDING）

输出：MarketNarrative with confidence 0.52, aggregator_warnings=["weekly_disagrees:bearish"]，risk 层会以低仓位执行（per risk spec confidence-driven sizing v1.1+）。

### 7.9 Worked example — missing required (fail-closed)

输入：Tue 08:00 ET，daily 失败（NEUTRAL fail-safe），intraday 还没 fire（aggregator 提前调用），session ready，weekly LKG.

`required_engines` = {daily, intraday, session}；daily NEUTRAL = "missing"；intraday None = "missing"；只有 session ready → required 不满足 → return None.

caller 在 narrative None 时 emit `aggregator.fail_closed` event + 飞书 critical alert（per notification spec 新增 event_kind §18.5）。planning 不 build plan，trading flow `rejection_reasons=["TradingPlan is required"]` 路径。

### 7.10 DOL hierarchy

```python
def resolve_dol_hierarchy(
    weekly, daily, session, intraday,
    chosen_direction: Direction,
) -> tuple[EntityRef | Decimal | None, list[DOLEntry]]:
    """Stack DOL from each engine, dedupe by target proximity."""

    candidates: list[DOLEntry] = []
    for source_name, bias in [("weekly", weekly), ("daily", daily),
                                ("session", session), ("intraday", intraday)]:
        if bias is None:
            continue
        target = _extract_dol(bias)  # weekly.primary_dol / daily.draw_on_liquidity_target / session.session_dol / intraday  has none -> use daily.draw_on_liquidity_target as proxy
        if target is None:
            continue
        candidates.append(DOLEntry(
            source_engine=source_name,
            target=target,
            confidence=bias.confidence,
            rank=0,
        ))

    if not candidates:
        return None, []

    # Sort by HTF (weekly first) → keep stack ordering
    order = ["weekly", "daily", "session", "intraday"]
    candidates.sort(key=lambda e: order.index(e.source_engine))

    # Primary DOL: highest-confidence non-None matching chosen_direction
    primary = candidates[0].target  # default to first

    # Optional dedupe: if two candidates within 5 ticks (NQ 0.25 each = 1.25 points), merge
    deduped = _dedupe_by_proximity(candidates, tick_threshold=Decimal("1.25"))

    return primary, deduped
```

约束：

- intraday engine 没有显式 DOL 字段（per §6.3）；用 daily.draw_on_liquidity_target 作 proxy；intraday DOLEntry 的 source_engine 仍记 "intraday" 但 target 是 daily 的（warning 标 `"intraday_dol_proxied_from_daily"`）。
- v0.1+ 引入 intraday DOL 字段走 CCR + intraday engine schema bump。

---

## 8. LLM Provider Integration

### 8.1 Caller intent (model_tier) 命名锁

per llm_provider_contract.md §4.1，本 spec 锁四 engine 的 caller intent：

| engine | model_tier (caller intent) | tier_short | DeepSeek model | Anthropic mapping |
| --- | --- | --- | --- | --- |
| weekly | `weekly_bias` | `opus` | `deepseek-reasoner` | `claude-opus-4-1` |
| daily | `daily_bias` | `sonnet` | `deepseek-chat` | `claude-sonnet-4-6` |
| session | `session_bias` | `sonnet` | `deepseek-chat` | `claude-sonnet-4-6` |
| intraday | `intraday_bias` | `sonnet` | `deepseek-chat` | `claude-sonnet-4-6` |

`intraday_bias` 是新增 caller intent；llm_provider_contract.md §4.1 routing 表已锁集合 {weekly_bias, daily_bias, session_bias, orderflow, post_trade_review, weekly_review}，本 spec §18.4 cross-flag 让 llm spec owner 在自己 PR patch 表新增 `intraday_bias`。

### 8.2 LLMClient 调用 shape

每个 engine 的 `run` 方法见 §2.4；共享 wiring。

### 8.3 Cache 行为

- Redis 共享 response cache (per llm spec §6) — 每个 engine 透明享受
- caller-side 高层 cache key 各 engine 自定（§4.8 / §5.7 / §6.8）

两层 cache 命中 / 写入流程（caller scheduler handler 视角）：

```python
async def daily_bias_handler(context: JobContext) -> JobResult:
    engine = WeeklyBiasEngine(llm_client=context.deps.llm_client)
    input_data = await build_weekly_input(context.deps)

    high_level_key = engine.cache_key(input_data)
    cached_bytes = await context.deps.redis_client.get(high_level_key)
    if cached_bytes and not context.force_rerun:
        cached = WeeklyBiasOutput.model_validate_json(cached_bytes)
        return JobResult(
            job_name="weekly_bias",
            correlation_id=context.correlation_id,
            started_at=...,  finished_at=...,
            status="skipped",
            summary=f"weekly bias cached at {cached.generated_at.isoformat()}",
            metrics={"cache_hit": 1, "engine_version": cached.engine_version},
        )

    output = await engine.run(input_data)  # 可能命中 LLM-side Redis cache
    await context.deps.redis_client.setex(
        high_level_key,
        ttl_seconds=604800,  # 7 days for weekly per yaml
        value=output.model_dump_json(),
    )
    return JobResult(
        job_name="weekly_bias",
        correlation_id=context.correlation_id,
        started_at=..., finished_at=...,
        status="ok",
        summary=f"weekly bias {output.bias_direction} conf={output.confidence:.2f}",
        metrics={
            "cache_hit": 0,
            "llm_response_cache_hit": int(output_was_llm_cache_hit),
            "confidence": output.confidence,
            "engine_version": output.engine_version,
        },
    )
```

### 8.4 Recorded LLM acceptance test path

每个 engine 必须在 `tests/fixtures/llm_recorded/bias/` 下落至少 3 个 recorded payload：

- `<engine>_happy_path.json` — 标准 fixture，LLM 返回完整 schema-valid output
- `<engine>_low_confidence.json` — confidence < threshold，触发 NEUTRAL post-process
- `<engine>_parse_error.json` — LLM 返回 malformed JSON，触发 fail-safe NEUTRAL

acceptance test 用 `tests/fixtures/llm_recorded/bias/<engine>_happy_path.json` 当 deterministic LLM response，跑完整 engine.run + 校验 output 字段稳定。

---

## 9. Failure Semantics

### 9.1 LLM transient (timeout / 5xx / network)

- LLMClient 内部按 yaml `bias.<engine>.max_retries` retry；retry 用尽 → 切 fallback chain（per llm spec §5）
- chain exhausted → engine catch `LLMClientError` → return NEUTRAL output + warnings `["llm_chain_exhausted: <error_class>"]`
- aggregator 在该 engine 是 required 的 window → 走 last-known-good lookup（caller scheduler 责任传入 LKG cached output；详 §4.7）；LKG 也无 → fail-closed return None

### 9.2 LLM non-transient (4xx / auth / quota)

- LLMClient 立即切 fallback chain（不 retry）
- chain exhausted → 同 9.1 路径
- 触发 notification critical alert event_kind `bias.llm_provider_chain_exhausted`（详 §10 + §18.5）

### 9.3 LLM parse failure

- engine `_parse_response` ValidationError / JSONDecodeError → fail-safe to NEUTRAL output + warnings `["parse_error: <ValidationError details head>", "raw_text_head: <first 200 chars of LLM output>"]`
- 不 retry（同 prompt 同 input 大概率重复 parse error；浪费 cost）
- aggregator 同 9.1 missing-required 路径

### 9.4 LLM hallucination (out of range / wrong enum)

- Pydantic `extra="forbid"` + `validate_assignment=True` 拒绝；ValidationError 走 9.3 路径

### 9.5 Aggregator-level fallback

- 任一 required engine missing/NEUTRAL/below-threshold → aggregator return None
- caller (scheduler / cli / paper-run) catch None → 不 build narrative → planning §5.0 fail-closed

### 9.6 Bias chain recovery semantics

- 单 engine 失败不污染其他 engine：每个 engine fail-safe 独立；caller 责任决定整链是否重跑
- caller 重跑策略：scheduler `daily_bias` cron 是 daily 0:00 ET fire 一次；intraday 失败不会触发 daily 重跑；下一 cron tick 才重跑
- cli `ict-trader bias --engine <name> --force` 可手动重跑单 engine（cli spec 扩展 §18.7）

---

## 10. Observability

### 10.1 Counter / Histogram lock

锁定（B1/B2/B3/B4 EXEC 各自 instrument 自己 engine）：

- `bias_engine_run_total{engine, outcome}` Counter
  - engine ∈ {weekly, daily, session, intraday}
  - outcome ∈ {success, llm_chain_exhausted, parse_error, neutral_postprocess, insufficient_input, cache_hit}
- `bias_engine_latency_seconds{engine, outcome}` Histogram，bucket = [0.5, 1, 2, 5, 10, 20, 30, 60]
- `narrative_aggregation_outcome_total{outcome}` Counter
  - outcome ∈ {success, fail_closed_missing_required, success_with_disagreement, success_degraded}
- `narrative_confidence_score_distribution` Histogram，bucket = [0.0, 0.1, ..., 1.0]
- `bias_engine_active_version{engine, version}` Gauge — 总是 1，用于 grafana 看版本切换

### 10.2 Structlog event lock

- `event="bias.engine.run"` — 每次 engine.run 完成 emit；fields {engine, engine_version, outcome, confidence, llm_provider, llm_model, latency_ms}
- `event="bias.engine.fail_safe"` — engine fail-safe（NEUTRAL 输出）emit；fields {engine, fail_reason}
- `event="narrative.aggregate"` — 每次 aggregator.aggregate 完成 emit；fields {outcome, directional_bias, confidence, daily_profile, weekly_profile, market_regime, n_engines_available, aggregator_warnings}
- `event="narrative.fail_closed"` — aggregator 返 None emit；fields {required_engines, missing_engines, current_window}

### 10.3 Audit log JSONB shape

每次 engine.run 写 `audit_log` table（per storage_layer_contract.md §2.2）：

```json
{
  "event_kind": "bias_engine_run",
  "ts_utc": "2026-05-06T11:00:00Z",
  "context": {
    "engine": "intraday",
    "engine_version": "v0.1",
    "correlation_id": "uuid...",
    "outcome": "success",
    "bias_direction": "BULLISH",
    "confidence": 0.69,
    "model_tier": "intraday_bias",
    "tier_short": "sonnet",
    "llm_provider": "deepseek",
    "llm_model": "deepseek-chat",
    "input_tokens": 1234,
    "output_tokens": 456,
    "response_cache_hit": false,
    "prompt_cache_hit": null,
    "latency_ms": 1820,
    "warnings": []
  }
}
```

aggregator 自身写 `event_kind="narrative_aggregate"`。

### 10.4 Notification 路由

- bias engine fail-safe（NEUTRAL）→ Feishu warning（per notification spec event_kind `bias.engine.fail_safe`，新增 §18.5）
- aggregator fail-closed → Feishu critical（per notification spec event_kind `narrative.fail_closed`，新增 §18.5）
- bias disagreement (warnings 非空) → Feishu info（per notification spec event_kind `narrative.disagreement`，新增 §18.5）
- weekly LKG > 7d → Feishu critical（per notification spec event_kind `bias.weekly.lkg_stale`，新增 §18.5）

---

## 11. Test 策略

### 11.1 Unit

每个 engine（weekly / session / intraday）：

- input Pydantic 边界（required 缺失 / extra forbid / decimal 解析）
- output Pydantic 边界（schema-valid / schema-invalid）
- post-process 路径（confidence threshold / NEUTRAL 强制 / enum drop）
- LLM 调用 wiring（mock LLMClient.complete）
- cache_key 形态稳定（同 input → 同 key）
- LLM transient/non-transient/parse fail → NEUTRAL fail-safe
- insufficient_input → 不调 LLM（cost 验证）

aggregator：

- conflict resolution 4 layer 排列组合（4^3 = 81 个组合最少 unit 覆盖典型 30 例）
- DOL hierarchy ordering / dedupe
- weekly_profile / daily_profile / session_state / market_regime 派生
- confidence aggregation 公式
- required engine window 判定
- §6.5 mapping 表（intraday → daily_profile）8 个 case

### 11.2 Property-based (Hypothesis)

aggregator 不变量：

- `aggregate(intraday=NEUTRAL, ...)` always equals `aggregate(intraday=None, ...)` — NEUTRAL = missing 等价性
- conflict resolution 优先级单调：`if intraday confidence >= threshold then chosen_source == "intraday"`
- DOL hierarchy 排序稳定：HTF ordering 不依赖 input 顺序
- confidence aggregation `<= max(individual confidences)`（cap 不变量）
- aggregate(...) 是 deterministic：同 input 调 100 次 output 相同
- engine_versions dict 字段集 = {present engines}（不漏 / 不多）

### 11.3 Recorded LLM acceptance

- `tests/fixtures/llm_recorded/bias/<engine>_<scenario>.json` 已存在
- acceptance test：mock LLMClient 返回 fixture，跑完整 4 engine + aggregator + 验证 narrative.directional_bias / confidence / dol_hierarchy / market_regime 与 expected 完全一致
- engine_version 切换时，recorded fixture 必须 bump（detect drift）

### 11.4 Integration

- docker redis + fakeredis 矩阵（cache miss / hit / TTL）
- 真 PG `audit_log` 写入验证
- 4 engine 串联端到端：weekly → daily → session → intraday → aggregator → narrative
- 性能：平均 LLM call 时长 + cache hit ratio dashboard

---

## 12. Backtest harness 接口预留

### 12.1 engine_version 字段

每个 bias output + narrative 携带 `engine_version` / `aggregator_version` / `engine_versions` dict（per §7.2）。这是 harness 冻结的接口。

### 12.2 frozen LLM payload

harness 在 replay 模式下，LLMClient 走 `recorded_response` provider（per llm_provider_contract.md），从 `tests/fixtures/llm_recorded/bias/` 读 payload。harness 不允许调真 LLM。

### 12.3 Replay rule

- harness 给定 fixture 集合（recorded LLM + recorded market data）+ `engine_versions=v0.1` → 必须复现完全相同的 narrative output
- 不一致即 backtest cohort drift；harness 报警 + 拒绝继续

---

## 13. Versioning

### 13.1 Per-engine version

- `weekly_bias_engine_version = "v0.1"`
- `daily_bias_engine_version = "v0.1"`（已存）
- `session_bias_engine_version = "v0.1"`
- `intraday_bias_engine_version = "v0.1"`

### 13.2 NarrativeAggregator version

- `narrative_aggregator_version = "v0.1"`

### 13.3 Bump rules

| 改动 | bump |
| --- | --- |
| 改 prompt 文件 | engine MINOR (v0.1 → v0.2) |
| 改 input/output schema 字段集 | engine MAJOR (v0.1 → v1.0) + CCR |
| 改 SOP yaml 业务规则 | Patrick 产品域；engine 跟随 MINOR bump（叙事段调整） |
| 改 conflict resolution 优先级 / 公式 | aggregator MINOR |
| 改 MarketNarrative schema | aggregator MAJOR + CCR contracts.md |
| LLM provider mapping 改（DeepSeek model id） | 不 bump（caller transparency 不变量 §1.3.5） |

---

## 14. Config (config/system.yaml bias 块)

### 14.1 yaml shape

```yaml
bias:
  weekly:
    model_tier: weekly_bias
    timeout_seconds: 60
    max_retries: 2
    prompt_path: src/ict_trader/bias_engine/prompts/weekly_bias_v0.md
    profile_match_min_confidence: 0.55
    confidence_cap_when_monthly_missing: 0.7
    cache_ttl_seconds: 604800

  daily:
    model_tier: daily_bias
    timeout_seconds: 30
    max_retries: 2
    prompt_path: src/ict_trader/bias_engine/prompts/daily_bias_v0.md
    cache_ttl_seconds: 86400

  session:
    model_tier: session_bias
    timeout_seconds: 20
    max_retries: 1
    prompt_path: src/ict_trader/bias_engine/prompts/session_bias_v0.md
    cache_ttl_seconds: 28800

  intraday:
    model_tier: intraday_bias
    timeout_seconds: 30
    max_retries: 1
    prompt_path: src/ict_trader/bias_engine/prompts/intraday_bias_v0.md
    cache_ttl_seconds: 86400

  aggregator:
    version: "v0.1"
    priority_order: [intraday, session, daily, weekly]
    min_directional_confidence: 0.45
    confidence_aggregation_method: geometric_mean   # geometric_mean / arithmetic_mean / min / max
    last_known_good_lookup_seconds: 604800
    required_engines_per_window:
      mon_pre_open: [weekly]
      mon_06_07: [weekly, daily]
      mon_07_12: [weekly, daily, intraday, session]
      tue_fri_06_07: [daily]
      tue_fri_07_17: [daily, intraday, session]
```

### 14.2 model_tier / timeout / retry per engine

per §14.1 表 + llm_provider_contract.md §4.2 mapping。

### 14.3 Conflict resolution toggles

`bias.aggregator.priority_order` 可调（list of {intraday, session, daily, weekly}）；ops 实验性可换序，但 default 锁；任何 PR 改 default 走 spec revision。

### 14.4 Caching key namespace

| engine | caller-side key | TTL |
| --- | --- | --- |
| weekly | `cache:other:bias:weekly:<isoyear>:<isoweek>` | 7d |
| daily | `cache:other:bias:daily:<YYYY-MM-DD>` | 24h |
| session | `cache:other:bias:session:<YYYY-MM-DD>:<session>` | 8h |
| intraday | `cache:other:bias:intraday:<YYYY-MM-DD>` | 24h |
| narrative | `cache:other:narrative:<YYYY-MM-DD>:<window>` | 4h |

---

## 15. INN-EXEC 切分

### 15.1 B1 — Weekly Bias engine + prompt + unit test

owner: `ict-trading-flow`
写域：

- `src/ict_trader/bias_engine/_base.py` (新建 BiasEngine ABC)
- `src/ict_trader/bias_engine/weekly.py`
- `src/ict_trader/bias_engine/prompts/weekly_bias_v0.md`
- `config/system.yaml` (加 `bias.weekly` 块)
- `tests/unit/bias_engine/test_weekly.py`
- `tests/fixtures/llm_recorded/bias/weekly_*.json`

不写域：

- 不动 daily.py（保留 daily 现状直到 B4）
- 不开 session/intraday 模块
- 不动 narrative 模块
- 不动 llm_provider_contract（routing 表加 intraday_bias 留给 B3）
- 不动 scheduler（cron 加 weekly_bias / intraday_profile 留给 B4 收尾时同 PR patch）

DoD：

- `pytest tests/unit/bias_engine/test_weekly.py` 全 pass
- recorded LLM acceptance 通过
- mypy / ruff 全 pass

### 15.2 B2 — Session Bias engine + prompt + unit test

owner: `ict-trading-flow`
写域：

- `src/ict_trader/bias_engine/session.py`
- `src/ict_trader/bias_engine/prompts/session_bias_v0.md`
- `config/system.yaml` (加 `bias.session`)
- `tests/unit/bias_engine/test_session.py`
- `tests/fixtures/llm_recorded/bias/session_*.json`

依赖：B1 merge 后开（共享 `_base.py`）

### 15.3 B3 — Intraday Bias engine + prompt + unit test

owner: `ict-trading-flow`
写域：

- `src/ict_trader/bias_engine/intraday.py`
- `src/ict_trader/bias_engine/prompts/intraday_bias_v0.md`
- `config/system.yaml` (加 `bias.intraday`)
- `tests/unit/bias_engine/test_intraday.py`
- `tests/fixtures/llm_recorded/bias/intraday_*.json`
- `docs/m2/llm_provider_contract.md` §4.1 routing 表加 `intraday_bias` line（cross-spec patch in same PR）

依赖：B2 merge 后开

### 15.4 B4 — Narrative aggregator + planning hook

owner: `ict-trading-flow`
写域：

- `src/ict_trader/narrative/__init__.py` + `aggregator.py` + `models.py` + `priority.py` + `dol_hierarchy.py` + `confidence.py` + `regime.py`
- `src/ict_trader/bias_engine/daily.py` (微调 §3.3 加 header 字段)
- `src/ict_trader/planning/models.py` (CCR 同 PR：MarketNarrative 加 `dol_hierarchy` / `evidence` / `aggregator_warnings` / `engine_versions` / `aggregator_version` 字段；走 §17 CCR draft → contracts.md §5.1 patch)
- `docs/m1/contracts.md` §5.1 (CCR)
- `tests/unit/narrative/...`
- `tests/property/narrative/...`
- `config/system.yaml` (加 `bias.aggregator` 块)
- `config/schedule.yaml` (加 `intraday_profile_bias` cron entry)
- `docs/m2/scheduler_layer_contract.md` §2.2 (加新 cron entry，与 yaml 同步；scheduler spec owner 在同 PR review)

依赖：B3 merge 后开

### 15.5 B5 — QA integration + recorded LLM acceptance

owner: `ict-qa-replay`
写域：

- `tests/integration/narrative/test_chain_acceptance.py`
- `tests/integration/bias_engine/test_full_chain_with_pg_redis.py`
- `tests/acceptance/test_paper_live_with_narrative.py`

依赖：B4 merge 后开

### 15.6 dependency graph

```
B1 (weekly) → B2 (session) → B3 (intraday) → B4 (aggregator) → B5 (QA)
```

串行；`ict-trading-flow` agent `max_concurrent_tasks=1` 自动 enforce。

---

## 16. Worked example 链 — full happy path replay

(沿用 §4.6 + §5.5 + §6.6 + §7.7 已展开。此处略不重复。)

---

## 17. CCR drafts

### 17.1 MarketNarrative.dol_hierarchy

变更目标：`docs/m1/contracts.md` §5.1 `MarketNarrative` 增加字段：

```text
dol_hierarchy: list[DOLEntry]
```

理由：v0 narrative aggregator 输出多 TF DOL stack；下游 risk / setup 在选 TP / 排序时需要看 HTF→LTF 各层 target，不能只看 single primary。

风险：planning builder + provider + 现有 fixture 不读此字段（向后兼容）；新增字段默认 `[]`。

**Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0007`** in `docs/m1/contract_change_requests.md` §12. `contracts.md` §5.1 已加字段（`default_factory=list`）；B4 EXEC 同 PR patch `src/ict_trader/planning/models.py::MarketNarrative` 落字段 + `DOLEntry` shape per 本节锁定。

### 17.2 MarketNarrative.evidence

变更目标：增加：

```text
evidence: list[EntityRef]
```

理由：confluence v1 / setup_engine v1 需要 narrative 提供 atom-level evidence trail。v0 暂空（aggregator 不收集 detector entity；engine 自己也不输出 EntityRef）；为 v0.1 detector evidence wiring 预留接口。

**Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0008`** in `docs/m1/contract_change_requests.md` §13. `contracts.md` §5.1 已加字段（`default_factory=list`）；B4 EXEC follow-up patch model；v0.1+ detector evidence wiring 在自己 issue 落实际写入。

### 17.3 MarketNarrative.aggregator_warnings + engine_versions

变更目标：增加：

```text
aggregator_warnings: list[str]
engine_versions: dict[str, str]
aggregator_version: str
```

理由：observability + backtest harness frozen cohort 接入。

**Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0009`** in `docs/m1/contract_change_requests.md` §14. `contracts.md` §5.1 已加 3 字段；B4 EXEC 同 PR patch `MarketNarrative` 落字段；既存历史 narrative 反序列化兜底 `aggregator_version="v0"`。bias backtest harness L5 baseline freeze 直接消费这 3 字段（per `bias_backtest_harness_contract.md` §10.3）。

---

## 18. Cross-spec drift flag

### 18.1 contracts.md §5.1 MarketNarrative

drift：本 spec §17 CCR draft 落 4 字段；contracts.md 等 B4 同 PR patch。

### 18.2 scheduler_layer_contract.md §2.2 cron 表

drift：本 spec 新增 `weekly_bias` cron `0 18 * * 0`、`intraday_profile_bias` cron `0 7 * * *`；scheduler spec 现有表只锁 `daily_bias` / `session_bias` / 6 其他 job。B4 同 PR patch scheduler spec §2.2 加这 2 entry。

### 18.3 confluence_layer_contract.md §4.4 / §4.5

drift：本 spec 锁 weekly + session + intraday 各自 confidence 字段；confluence v0.2 / v1 应消费这 3 个新增 confidence（不是只看 daily）；confluence spec owner 在自己 PR patch 公式。

### 18.4 llm_provider_contract.md §4.1 routing 表

drift：本 spec 新增 caller intent `intraday_bias`；llm spec routing 表只锁 6 个 caller intent。B3 同 PR patch llm spec §4.1 表加新 line。

### 18.5 notification_layer_contract.md event_kind 集合

drift：本 spec 新增 4 个 event_kind：

- `bias.engine.fail_safe` (warning, per-engine fail-safe NEUTRAL emit)
- `narrative.fail_closed` (critical, aggregator 返 None)
- `narrative.disagreement` (info, aggregator_warnings 非空)
- `bias.weekly.lkg_stale` (critical, weekly LKG > 7d)

notification spec owner 在自己 PR patch 路由表。

### 18.6 cli_layer_contract.md `bias` subcommand

drift：本 spec 锁 cli `bias` subcommand 扩展支持 `--engine {weekly,daily,session,intraday}` + `--force`；cli spec 现有 `bias` subcommand 只触发 daily。B4 同 PR patch cli spec §3.5 `bias` subcommand 表。

### 18.7 risk_layer_contract.md narrative consumer

drift：risk v1 在 §6 已声明读 narrative.directional_bias / confidence；本 spec 新增 `aggregator_warnings` / `engine_versions` 字段不破坏 risk 现有读取（向后兼容），但 risk v1.1 可考虑根据 `aggregator_warnings` containing `"_disagrees:"` 时降仓位（confidence-driven sizing）。risk spec owner 在自己 PR 决策是否 patch。

### 18.8 storage_layer_contract.md 持久化（v0.1+）

defer：本 spec v0 narrative 写 Redis cache，不写 PG。v0.1+ 引入 `market_narratives` PG 表走 storage CCR。

---

## 19. Out-of-scope / defer

### 19.1 Monthly bias engine (defer to v0.1+)

理由 §0；v0 走 weekly self-jump (IPDA approximation in prompt) + monthly_bias=None 路径。v0.1+ 单独 `INN-bias-monthly` issue。

### 19.2 Backtest harness 自身 (L5 后续)

本 spec §12 仅预留 engine_version interface。harness 自身（trade replay + 80% accuracy 校验）由 L5 spec 推进。

### 19.3 LLM-internal narrative quality scoring (v1)

defer 到 v1。

### 19.4 Multi-instrument narrative (M2 charter Candidate-D)

v0 单 NQ；多 instrument 走 charter Candidate-D。

### 19.5 Aggregator LLM 整合层 (v1+)

v0 aggregator 是 deterministic 纯函数；不引入 second-pass LLM 综合。

### 19.6 Multi-narrative + Ranker (out of v0)

不做。

---

## 20. Acceptance gate（spec PR review）

- [ ] 4 engine 各自有 §4 / §5 / §6 完整章节（input + output + decision_steps map + LLM 调用 + worked example + failure modes + cache key）
- [ ] §7 narrative aggregator 五件套（§7.2 schema / §7.3 API / §7.4 conflict resolution / §7.5 fail-closed / §7.6 reasoning 拼装）
- [ ] §7.7 / §7.8 / §7.9 三个 worked example
- [ ] §8 LLM integration 锁 model_tier / cache / acceptance
- [ ] §9 4 类 failure semantics 路径
- [ ] §10 observability metric / log / audit_log / notification 路由
- [ ] §11 unit + property + recorded + integration 4 类 test
- [ ] §12 backtest harness 接口预留 (engine_version)
- [ ] §13 version bump 规则
- [ ] §14 config yaml shape
- [ ] §15 INN-EXEC B1/B2/B3/B4/B5 切分 + dependency graph
- [ ] §17 CCR drafts (MarketNarrative 字段扩展)
- [ ] §18 cross-spec drift flag list
- [ ] §19 defer 项显式 + 理由
- [ ] spec ≥ 1500 行（参 risk 2074 / confluence 1648 / notification 1250 / cli 986；bias 4 engine + aggregator 复杂度合理）

end of spec.
