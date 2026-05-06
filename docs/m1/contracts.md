# M1 Contracts

Date: 2026-05-04

Status: Draft v0 for `INN-15`; plan input boundary extended by `INN-21`; execution boundary extended by `INN-26` / `CCR-0002`; broker projection boundary extended by `INN-32` / `CCR-0003`; closed candle stream semantics clarified by `INN-78`; Unicorn / OTE setup evidence clarified by `INN-96`; pseudo-live closed-bar runner clarified by `INN-101`; closed-bar source adapter envelope clarified by `INN-103`

本文定义 M1 阶段跨 bounded context 传递的第一版 contract。代码实现可以分阶段迁移，但 Agent 讨论、replay fixture、验收断言和 contract change request 必须以本文为事实来源。

## 1. Contract Principles

1. Detector layer 只输出客观市场事实，不输出交易许可。
2. Trading Flow 只能消费 `MarketStateSnapshot`、`MarketNarrative`、`TradingPlan` 和后续 contract 对象，不读取 detector 私有结构。
3. `SetupDecision` 与 `TradeCandidate` 必须分开。前者回答 setup 是否成立，后者回答是否形成可交易候选。
4. 任意 `OrderIntent` 必须来自 `TradeCandidate + RiskDecision`。
5. `None` 表示未知、未回填或上游 layer 不存在，不等价于 `False`。
6. 时间字段使用 timezone-aware UTC `datetime`。价格字段使用 `Decimal`。枚举值稳定后不得随意重命名。
7. 所有跨 context 字段变更必须进入 `docs/m1/contract_change_requests.md`。

## 2. Shared Primitives

### 2.1 Direction

| Value | Meaning |
| --- | --- |
| `bullish` | 看多方向，或向上结构事件。 |
| `bearish` | 看空方向，或向下结构事件。 |
| `neutral` | 只允许用于 narrative / plan，不用于 directional detector event。 |

### 2.2 EventStatus

| Value | Meaning |
| --- | --- |
| `candidate` | 条件部分满足，等待确认。 |
| `confirmed` | 已满足 contract 定义的成立条件。 |
| `invalidated` | 成立前或成立后被失效条件破坏。 |
| `consumed` | 已被后续流程使用或完成生命周期。 |

现有 `pda_engine` 的 legacy state 必须按下表投影到 `EventStatus`。未列入的 legacy state 不允许由实现 Agent 自行裁决；必须先提交 CCR。

| Legacy type | Legacy state | M1 `EventStatus` | Notes |
| --- | --- | --- | --- |
| `FVG` | `ACTIVE`, `TESTED` | `confirmed` | 仍可作为 setup evidence。 |
| `FVG` | `MITIGATED`, `INVERTED` | `consumed` | 已被价格使用或转化，不进入 `active_events`。 |
| `IFVG` | `FORMED`, `ACTIVE`, `TESTED` | `confirmed` | M1 视为已形成的 inversion event。 |
| `IFVG` | `VALIDATED` | `consumed` | 可进入 `recent_events` 作为历史证据。 |
| `IFVG` | `FAILED` | `invalidated` | 不得作为 setup 正向 evidence。 |
| `OrderBlock` | `ACTIVE`, `TESTED`, `VALIDATED` | `confirmed` | `VALIDATED` 仍可作为反应区证据，但应携带 quality flag。 |
| `OrderBlock` | `BROKEN` | `invalidated` | 若派生 breaker，应通过 `BreakerBlock` 表达。 |
| `BreakerBlock` | `FORMED`, `TESTED`, `VALIDATED` | `confirmed` | Unicorn M1 可消费。 |
| `BreakerBlock` | `INVALIDATED` | `invalidated` | 不得作为 Unicorn 正向 evidence。 |
| `StructureEvent` | `DETECTED`, `VALIDATED` | `confirmed` | `MSS` / `BOS` 成立事件。 |
| `StructureEvent` | `FAILED` | `invalidated` | 不得作为 setup 正向 evidence。 |
| `Displacement` | `DETECTED`, `VALIDATED` | `confirmed` | close-through-anchor 已发生。 |
| `Displacement` | `FADED` | `invalidated` | 不能作为动能正向 evidence。 |
| `LiquidityPool` | `ACTIVE` | `confirmed` | 可进入 `active_events`。 |
| `LiquidityPool` | `SWEPT` | `consumed` | 进入 `recent_events`，并由 `LiquiditySweep` 表达 sweep。 |
| `LiquiditySweep` | `ACTIVE`, `CLASSIFIED` | `confirmed` | `had_reversal` 等作为 quality flag。 |
| `EqualLevels` | `ACTIVE` | `confirmed` | 可作为 DOL / sweep target。 |
| `EqualLevels` | `SWEPT` | `consumed` | 进入 `recent_events`。 |
| `OTEZone` | `ACTIVE` | `confirmed` | OTE setup 可消费。 |
| `OTEZone` | `ENTERED` | `consumed` | 已进入 zone，不再作为 untouched active zone。 |
| `BPR` | `ACTIVE` | `confirmed` | 可作为反应区证据。 |
| `BPR` | `TESTED` | `consumed` | 已测试，进入 recent context。 |
| `OpeningGap` | `ACTIVE` | `confirmed` | 可作为 PDA / key zone。 |
| `OpeningGap` | `FILLED` | `consumed` | 已回补。 |
| `CISD` | `ACTIVE`, `CONFIRMED` | `confirmed` | delivery shift event。 |

### 2.3 EntityRef

```text
EntityRef
  kind: string
  id: UUID
  context: string
```

`kind` 使用稳定领域名，例如 `fvg`、`breaker_block`、`liquidity_pool`、`setup_decision`。`context` 使用 bounded context 名，例如 `market_structure`、`market_state`、`trading_flow`。

### 2.4 PriceZone

```text
PriceZone
  top: Decimal
  bottom: Decimal
  ce: Decimal | None
```

`top` 必须大于 `bottom`。没有区域、只有单价位时使用 `price_level`，不要伪造零宽 zone。

### 2.5 QualityFlags

`QualityFlags` 是 `dict[str, bool | Decimal | str | None]`。字段命名必须具体，例如 `in_killzone`、`htf_aligned`、`prior_liquidity_swept`。消费者必须显式判断 `is True` 或 `is False`。

### 2.6 RiskBudget

```text
RiskBudget
  max_risk_pct_per_trade: Decimal
  max_daily_loss_pct: Decimal | None
  max_open_positions: int
  allow_new_positions: bool
```

`allow_new_positions=False` 时，Trading Flow 必须在生成 `TradeCandidate` 后由 risk layer 拒绝，不能绕过 risk 直接提交订单。

### 2.7 Closed Candle Stream

Closed candle stream 是 M1 bar-driven replay、future recorded-live capture 和 future realtime
candle adapter 进入 core M1 的唯一 data-facing 语义。它不新增 `Candle` 或 `CandleSeries`
字段；它约束现有字段如何被解释。

Contract-visible path:

```text
local_historical | future recorded-live capture | future realtime candle adapter
  -> normalized closed Candle stream
  -> CandleSeries / per-bar closed history
  -> MarketStateSnapshot provider
  -> TradingPlan provider
  -> setup / risk / order / execution / position / review
```

Source classes:

| Source | Meaning | Current M1 status |
| --- | --- | --- |
| `local_historical` | Versioned repo-local or user-supplied sanitized historical candles replayed deterministically. | Implemented as offline replay provider; historical-only; not realtime. |
| future `recorded-live` | Versioned local capture of a live adapter's normalized closed candles and adapter diagnostics. | Future local evidence path only; no network call during replay. |
| future realtime candle adapter | Read-only adapter that observes a live feed and emits normalized closed candles. | Not implemented or authorized for M1 production readiness. |

Closedness:

- A `Candle` is contract-visible only when `is_closed=True`.
- A closed candle represents the final OHLCV for `[ts_utc, ts_utc + timeframe.seconds())`.
  `ts_utc` is the UTC-aware bar open time, not a vendor close/end label.
- Open or still-moving bars may exist inside a future adapter, but they must remain
  adapter-local diagnostics and must not enter `M1BarDrivenRunner`, detector input,
  snapshot hydration, planning or setup flow.
- If a source cannot prove a bar is closed, the stream must fail closed at `[data]`;
  it must not mark "complete enough" bars as closed.

Timestamp and identity:

- Every stream is scoped by one stable `source_id`, `symbol` and `timeframe`.
- All emitted candles must have timezone-aware UTC `ts_utc`, matching `symbol` and matching
  `timeframe`.
- Vendor close-label datasets must be normalized into UTC open-time `ts_utc` before they become
  `Candle` objects.
- Mixed symbol, mixed timeframe, non-UTC timestamp or source identity mismatch fails closed at
  `[data]`.

Sequence and watermark:

- The emitted sequence is strictly increasing per `(source_id, symbol, timeframe)` and starts at
  `0` for a finite replay / recorded capture run.
- Candle timestamps must be strictly increasing. The expected next timestamp inside an active
  session is `previous.ts_utc + timeframe.seconds()`.
- Data-facing source adapters may expose this as `ClosedBarSourceStep` before runner-specific
  mapping. It carries the accepted `Candle`, `sequence`, `data_watermark`, `as_of` and source
  trace fields (`source_id`, `source_path`, `dataset_id`, `series_id`, `series_source_id`).
  `M1ClosedBarInput` consumes only the runner-facing subset: `sequence`, `candle`,
  `data_watermark` and `as_of`.
- Until a CCR introduces a different public watermark model, M1 interprets `data_watermark` as the
  latest closed candle `ts_utc` visible to the consumer.
- Per-bar replay must advance `data_watermark` with the emitted candle, not with a later candle from
  the same finite dataset; this prevents future leakage.
- Dataset-level `data_watermark` must not be earlier than the latest candle timestamp and must not
  be later than `as_of`.

Duplicate and reconnect:

- No duplicate `(symbol, timeframe, ts_utc)` candle may reach core M1 in one run.
- Future realtime reconnect may replay already-seen closed candles, but deduplication must happen
  before the contract-visible stream. Replayed duplicates are adapter-local evidence, not new M1
  bars.
- Conflicting duplicates, revised closed bars, out-of-order bars or ambiguous reconnect state fail
  closed at `[data]` unless a future accepted CCR defines correction semantics.

Pseudo-live runner input:

- `M1BarDrivenRunner.run_pseudo_live()` consumes `M1ClosedBarInput` steps:

```text
M1ClosedBarInput
  sequence: int
  candle: Candle
  data_watermark: datetime
  as_of: datetime
```

- `sequence` advances only when a closed bar is accepted into runner history. Forming bars,
  duplicate closed bars and malformed step metadata fail closed at `[data]` and do not advance
  history.
- `data_watermark` must equal the current closed `Candle.ts_utc`. A snapshot whose
  `data_watermark` points to a later bar is lookahead and must stop before `TradingPlan`.
- `as_of` must be at or after `Candle.ts_utc + timeframe.seconds()`. A snapshot observed before
  the current candle close is not contract-visible.
- For a clean finite historical slice, the final pseudo-live boundary must match direct batch replay
  of the same current bar and closed history, excluding generated object ids.

Gap and session calendar:

- A missing expected timestamp inside an active session is a gap and fails closed at `[data]`.
- Gaps are allowed only when explained by an explicit versioned session calendar, such as session
  boundary, exchange holiday, maintenance break or contract rollover boundary.
- The calendar must identify session name, timezone and the rule used to classify the gap. Unknown
  calendar policy cannot be guessed by snapshot, plan, flow or QA.
- Partial HTF buckets and partial realtime bars remain non-closed or fail closed; no silent fill,
  backfill inference or future leakage is allowed.

Consumer invariants:

- `ict-market-structure` / snapshot hydration may consume only closed candles and must still expose
  setup-visible evidence through `MarketStateSnapshot.active_events + recent_events`.
- `TradingPlan` must come from structured `MarketNarrative` / profile input and validated
  snapshot-visible DOL evidence. Raw candles cannot directly synthesize an executable plan.
- `M1BarDrivenRunner` is an orchestration consumer. It must not read source-specific payloads,
  detector private state, adapter diagnostics or future broker evidence.
- QA may assert closedness, ordering, duplicate / gap handling, watermark and failure-stage
  attribution, but QA must not change production semantics to make a replay pass.

## 3. MarketStructureEvent

`MarketStructureEvent` 是 detector layer 对外统一事件 envelope。具体 detector 可以保留自己的内部模型，但必须能投影成这个形状。

```text
MarketStructureEvent
  id: UUID
  symbol: str
  timeframe: Timeframe
  family: "structure" | "pda" | "liquidity" | "key_level"
  event_type: str
  direction: "bullish" | "bearish" | None
  status: EventStatus
  formed_at: datetime
  confirmed_at: datetime | None
  invalidated_at: datetime | None
  price_zone: PriceZone | None
  price_level: Decimal | None
  source_refs: list[EntityRef]
  quality_flags: QualityFlags
  raw_ref: EntityRef | None
```

### 3.1 Event Families

| Family | `event_type` examples | Notes |
| --- | --- | --- |
| `structure` | `mss`, `bos`, `cisd`, `displacement`, `swing_high`, `swing_low` | 结构变化和行情动作事件。 |
| `pda` | `fvg`, `ifvg`, `order_block`, `breaker_block`, `bpr`, `opening_gap`, `ote_zone` | Premium / Discount Array 与可反应区域。 |
| `liquidity` | `bsl`, `ssl`, `eqh`, `eql`, `liquidity_sweep` | 流动性池、等高低和 sweep。 |
| `key_level` | `pdh`, `pdl`, `pwh`, `pwl`, `ce`, `mt`, `premium_discount` | 上游或聚合层产出的关键价位。 |

### 3.2 M1 Required Event Set

Unicorn 主链路至少需要：

- `fvg`
- `breaker_block` 或可解释为 breaker 的 `order_block`
- `mss` 或 `bos`
- `displacement`
- `liquidity_sweep`
- `bsl` / `ssl`

OTE 第二候选至少需要：

- `ote_zone`
- `fvg` 或 `order_block`
- `bsl` / `ssl`
- `mss` 或 `bos`

### 3.3 Unicorn / OTE Setup Evidence Requirements

本节是 `INN-96` 对现有 contract 字段的 clarification，不新增字段、状态或跨 context 数据流。若真实 detector-backed slice 无法投影出下列 snapshot-visible evidence，Trading Flow 必须 fail closed，并由 Structure / QA 提交对应 blocker 或 CCR；Trading Flow 不得读取 detector 私有对象或本地重定义模型。

通用要求：

- `SetupDecision.evidence` 只能包含可在同一个 `MarketStateSnapshot.active_events + recent_events` 中解析的 `EntityRef`。
- 正向 setup evidence 必须是 `EventStatus.CONFIRMED`；`candidate`、`invalidated`、`consumed` 不得作为正向 setup evidence。例外是已被 sweep 的 liquidity pool 可以作为 confirmed `liquidity_sweep.source_refs` 的历史来源。
- `MarketStateSnapshot.structure_map.current_direction` 必须是 `bullish` 或 `bearish`，且必须包含在 `TradingPlan.allowed_directions`。
- `TradingPlan.symbol` 必须匹配 `MarketStateSnapshot.symbol`；`TradingPlan.allowed_setups` 必须包含当前 setup；`TradingPlan.allowed_sessions` 不得为空；当前 session 若传入，必须在 allowed list 内；`TradingPlan.no_trade_conditions` 必须为空。
- `TradingPlan.draw_on_liquidity` 必须存在，并能解析或追溯到 snapshot-visible `liquidity` / `key_level` event；该 event 必须是 `confirmed`，方向为 `None` 或与 setup direction 一致。

Unicorn evaluator 需要的 snapshot-visible evidence：

| Role | Required event / field | Status / direction | Required payload |
| --- | --- | --- | --- |
| Direction | `structure_map.current_direction` | `bullish` / `bearish`; in `TradingPlan.allowed_directions` | No neutral / `None` direction. |
| Entry imbalance | `MarketStructureEvent.event_type="fvg"` | `confirmed`; same direction as setup | `price_zone` required; ref enters `SetupDecision.evidence`. |
| Reaction zone | `event_type="breaker_block"` or `event_type="order_block"` | `confirmed`; same direction as setup | `price_zone` required; ref enters evidence. |
| Shift | `event_type="mss"` or `event_type="bos"` | `confirmed`; same direction as setup | Ref enters evidence. |
| Momentum | `event_type="displacement"` | `confirmed`; same direction as setup | Ref enters evidence. |
| Prior sweep | `event_type="liquidity_sweep"` | `confirmed`; opposite direction from setup | Ref enters evidence; `source_refs` may include consumed swept liquidity. |
| Target liquidity | `liquidity_map.nearest_bsl` for bullish, `liquidity_map.nearest_ssl` for bearish | Resolved event must be `confirmed` and same direction as setup | `price_level` required; ref enters evidence and can supply candidate target. |

OTE evaluator 需要的 snapshot-visible evidence：

| Role | Required event / field | Status / direction | Required payload |
| --- | --- | --- | --- |
| Direction | `structure_map.current_direction` | `bullish` / `bearish`; in `TradingPlan.allowed_directions` | No neutral / `None` direction. |
| OTE zone | `event_type="ote_zone"` | `confirmed`; same direction as setup | `price_zone` required; `quality_flags.sweet_spot_price` and `leg_start_price` may refine entry / stop but are not required for setup confirmation. |
| Reaction overlap | `event_type="fvg"` or `event_type="order_block"` | `confirmed`; same direction as setup | `price_zone` required and must overlap `ote_zone.price_zone` using `min(top) > max(bottom)`; quality flag alone is insufficient. |
| Shift | `event_type="mss"` or `event_type="bos"` | `confirmed`; same direction as setup | Ref enters evidence. |
| Target liquidity | `liquidity_map.nearest_bsl` for bullish, `liquidity_map.nearest_ssl` for bearish | Resolved event must be `confirmed` and same direction as setup | `price_level` required; ref enters evidence and can supply candidate target. |
| Plan DOL | `TradingPlan.draw_on_liquidity` | Resolved / traced event must be `confirmed`, `liquidity` or `key_level`, direction `None` or same as setup | Ref enters evidence; unresolved or untraced `Decimal` fails closed. |

最小测试边界：

- Pass path: fixture `MarketStateSnapshot + TradingPlan` must reach `SetupDecision.confirmed`, then build `TradeCandidate`, `RiskDecision.approved`, and `OrderIntent.ready`.
- Fail-closed gaps: Unicorn missing confirmed `fvg` or confirmed prior `liquidity_sweep`; OTE missing confirmed `ote_zone` or missing confirmed overlapping `fvg` / `order_block`.
- Risk boundary: setup pass and candidate creation are not enough to submit; `RiskDecision.rejected` or `needs_review` must only produce `OrderIntent.rejected` / `draft`, never `ready` or `submitted`.

一旦真实 evidence slice 可用，Trading Flow 的下一步最小验收边界是 `setup -> candidate -> risk -> order`：先证明 `SetupDecision.confirmed` 可追溯到上述 evidence，再证明 `TradeCandidate` 价格 arithmetic 合法，最后证明只有 approved `RiskDecision` 能生成 `OrderIntent.ready`。Execution / position lifecycle 只在该 order boundary 稳定后再进入验收。

## 4. MarketStateSnapshot

`MarketStateSnapshot` 是 setup / entry / QA replay 消费 detector 输出的唯一入口。

```text
MarketStateSnapshot
  id: UUID
  symbol: str
  as_of: datetime
  base_timeframe: Timeframe
  data_watermark: datetime
  latest_price: Decimal | None
  timeframe_states: dict[Timeframe, TimeframeState]
  active_events: list[MarketStructureEvent]
  recent_events: list[MarketStructureEvent]
  liquidity_map: LiquidityMap
  structure_map: StructureMap
  recent_candles: dict[Timeframe, list[Candle]]
  build_warnings: list[str]
```

### 4.1 TimeframeState

```text
TimeframeState
  timeframe: Timeframe
  last_closed_candle_at: datetime
  orderflow_direction: "bullish" | "bearish" | "neutral" | None
  last_mss: EntityRef | None
  last_bos: EntityRef | None
  active_displacement: EntityRef | None
  active_pda_refs: list[EntityRef]
  active_liquidity_refs: list[EntityRef]
```

### 4.2 LiquidityMap

```text
LiquidityMap
  nearest_bsl: EntityRef | None
  nearest_ssl: EntityRef | None
  draw_candidates: list[EntityRef]
  recently_swept: list[EntityRef]
```

### 4.3 StructureMap

```text
StructureMap
  primary_timeframe: Timeframe
  current_direction: "bullish" | "bearish" | "neutral" | None
  last_shift: EntityRef | None
  last_continuation: EntityRef | None
  active_breakers: list[EntityRef]
  active_fvgs: list[EntityRef]
  active_order_blocks: list[EntityRef]
```

`recent_candles` 允许 setup 检查最近 bar 行为，但不允许绕过 snapshot 直接重新解释 detector 私有状态。

### 4.4 Ref Resolution Invariant

`MarketStateSnapshot` 内所有对 setup、flow、replay 可见的 `EntityRef` 必须能在同一个 snapshot 内解析到完整 `MarketStructureEvent`：

- `timeframe_states[*].last_mss`
- `timeframe_states[*].last_bos`
- `timeframe_states[*].active_displacement`
- `timeframe_states[*].active_pda_refs`
- `timeframe_states[*].active_liquidity_refs`
- `liquidity_map.nearest_bsl`
- `liquidity_map.nearest_ssl`
- `liquidity_map.draw_candidates`
- `liquidity_map.recently_swept`
- `structure_map.last_shift`
- `structure_map.last_continuation`
- `structure_map.active_breakers`
- `structure_map.active_fvgs`
- `structure_map.active_order_blocks`

解析范围是 `active_events + recent_events`。如果 builder 无法解析任何 ref，必须 fail build，或把不可解析原因写入 `build_warnings` 并拒绝生成给 Trading Flow 使用的 ready snapshot。

## 5. Narrative And Plan Contracts

### 5.0 Profile / Regime Input Boundary

`TradingPlan` 只能由结构化 profile / narrative 输入生成，不能从 LLM 自由文本、detector 私有对象或未校验字段直接生成。

M1 contract-facing fields:

```text
WeeklyProfile
  "I_CLASSIC_TUESDAY_LOW"
  "II_CLASSIC_TUESDAY_HIGH"
  "III_WEDNESDAY_LOW"
  "IV_WEDNESDAY_HIGH"
  "V_CONSOLIDATION_THU_BULLISH_REVERSAL"
  "VI_CONSOLIDATION_THU_BEARISH_REVERSAL"
  "VII_CONSOLIDATION_MIDWEEK_RALLY"
  "VIII_CONSOLIDATION_MIDWEEK_DECLINE"
  "IX_SEEK_AND_DESTROY_BULLISH_FRIDAY"
  "X_SEEK_AND_DESTROY_BEARISH_FRIDAY"
  "XI_WEDNESDAY_WEEKLY_BULLISH_REVERSAL"
  "XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL"
  "unknown"

DailyProfile
  "T1_TREND_BULLISH_OLHC"
  "T2_TREND_BEARISH_OHLC"
  "T3_NY_REVERSAL_BULLISH"
  "T4_NY_REVERSAL_BEARISH"
  "T5_NY_MANIPULATION_BULLISH"
  "T6_NY_MANIPULATION_BEARISH"
  "T7_RANGE_OR_INSIDE_DAY"
  "T8_REVERSAL_DAY_MIDDAY_PIVOT"
  "unknown"

SessionState
  session: string
  permission: "allowed" | "blocked" | "inactive"
  direction: "bullish" | "bearish" | "neutral" | None
  no_trade_reasons: list[str]

MarketRegime
  "trending" | "ranging" | "news_driven"
  "delivery_to_premium" | "delivery_to_discount"
  "no_trade" | "unknown"
```

Fail-closed rules:

- `weekly_profile`, `daily_profile`, `session_state`, and `market_regime` must be present and not `unknown`.
- `directional_bias="neutral"` must not generate an executable `TradingPlan`.
- `market_regime="no_trade"` must not generate an executable `TradingPlan`.
- `SessionState.permission!="allowed"`, `SessionState.direction="neutral"`, or a current session outside `allowed_sessions` must not generate an executable `TradingPlan`.
- `draw_on_liquidity` must be present. If it is an `EntityRef`, it must resolve inside the same `MarketStateSnapshot`. If it is a `Decimal`, the builder must trace it back to a snapshot-visible liquidity or key-level event and store that event `EntityRef` in the generated `TradingPlan`.

### 5.1 MarketNarrative

```text
MarketNarrative
  id: UUID
  snapshot_id: UUID
  generated_at: datetime
  directional_bias: "bullish" | "bearish" | "neutral"
  draw_on_liquidity: EntityRef | Decimal | None
  confidence: float
  weekly_profile: WeeklyProfile | None
  daily_profile: DailyProfile | None
  session_state: SessionState | None
  market_regime: MarketRegime | None
  reasoning: str
  invalidation_notes: list[str]
  warnings: list[str]
  dol_hierarchy: list[DOLEntry]                  # CCR-0008; default []
  evidence: list[EntityRef]                      # CCR-0009; default []
  aggregator_warnings: list[str]                 # CCR-0010; default []
  engine_versions: dict[str, str]                # CCR-0010; default {}
  aggregator_version: str                        # CCR-0010; required from v0.1 narrative aggregator
```

M1 可以用现有 `DailyBiasOutput` 临时映射 `directional_bias`、`draw_on_liquidity`、`confidence` 和 `reasoning`。当 `draw_on_liquidity` 使用 `Decimal` 而不是 `EntityRef` 时，该价格必须能回溯到 snapshot 中已知 liquidity / key level；否则只能作为 narrative warning，不能进入可执行 `TradingPlan`。

字段扩展语义（per CCR-0008 / CCR-0009 / CCR-0010，自 2026-05-06 Accepted）：

- `dol_hierarchy: list[DOLEntry]` (CCR-0008)：HTF→LTF DOL stack；下游 risk / setup 在选 TP / 排序时可看 HTF→LTF 各层 target，不再只看 single primary。`DOLEntry` shape 由 `docs/m2/bias_layer_contract.md` §17.1 锁；planning builder + provider + 现有 fixture 不读此字段（向后兼容 `default_factory=list`）。
- `evidence: list[EntityRef]` (CCR-0009)：narrative aggregator 收集到的 atom-level evidence trail，用于 confluence v1 / setup_engine v1 消费。v0 暂空；v0.1+ detector evidence wiring 接入。
- `aggregator_warnings: list[str]` (CCR-0010)：aggregator 内部产生的非致命告警（如 `"weekly_disagrees:bearish"` / `"intraday_lkg_stale"`）。risk v1.1 可考虑根据该列表降仓位；不破坏 v0 risk 现有读取（向后兼容）。
- `engine_versions: dict[str, str]` (CCR-0010)：`{"daily": "v0.1", "weekly": "v0.1", "session": "v0.1", "intraday": "v0.1"}` 形态；用于 backtest harness 冻结 cohort + retro 排查 cross-engine drift。
- `aggregator_version: str` (CCR-0010)：narrative aggregator 自身版本（`"v0.1"` baseline）；与 `engine_versions` 配套但独立 bump 规则（aggregator 公式 / 冲突合并策略变更 → bump）。

向后兼容：5 个新字段全部带默认值，既存历史 narrative 反序列化时自动以 `[]` / `{}` / aggregator_version 显式标注 `"v0"` 兜底；不需要数据迁移。

### 5.2 TradingPlan

```text
TradingPlan
  id: UUID
  symbol: str
  trading_date: date
  narrative_id: UUID | None
  allowed_directions: list["bullish" | "bearish"]
  allowed_setups: list["UNICORN" | "OTE"]
  allowed_sessions: list[str]
  draw_on_liquidity: EntityRef | Decimal | None
  no_trade_conditions: list[str]
  risk_budget: RiskBudget
  invalidation_rules: list[str]
  created_at: datetime
```

`TradingPlan` 是 setup 的硬输入。没有 plan 时，M1 flow 必须 fail closed。

当 `TradingPlan.draw_on_liquidity` 使用 `Decimal` 时，plan builder 必须记录它对应的 snapshot liquidity / key level 来源。无法回溯来源时，该 plan 不得进入自动执行路径。

Setup flow 必须重新校验 `TradingPlan.draw_on_liquidity` 中的 `EntityRef` 能在当前 `MarketStateSnapshot` 内解析；无法解析时不得进入 setup confirmation。

## 6. Setup To Order Contracts

### 6.1 SetupDecision

```text
SetupDecision
  id: UUID
  snapshot_id: UUID
  plan_id: UUID
  setup_model: "UNICORN" | "OTE"
  status: "not_applicable" | "candidate" | "confirmed" | "invalidated" | "expired"
  direction: "bullish" | "bearish" | None
  decided_at: datetime
  evidence: list[EntityRef]
  missing_requirements: list[str]
  invalidation: list[str]
  explain: list[str]
```

`confirmed` 只表示 setup 成立，不表示可以下单。

### 6.2 TradeCandidate

```text
TradeCandidate
  id: UUID
  setup_decision_id: UUID
  plan_id: UUID
  symbol: str
  direction: "bullish" | "bearish"
  entry_zone: PriceZone | None
  entry_price: Decimal
  stop_price: Decimal
  target_prices: list[Decimal]
  expires_at: datetime | None
  confluence_score: Decimal | None
  evidence: list[EntityRef]
  created_at: datetime
```

现有 `entry_engine.Setup` 在 M1 迁移期可视为 `TradeCandidate` 的 legacy projection，但新 flow 文档和测试必须使用 `SetupDecision -> TradeCandidate` 语义。

`confluence_score` 字段语义（per CCR-0007，自 2026-05-06 正式落实，不再视为 placeholder）：

- producer：`ConfluenceEngine` v0+，定义在 `docs/m2/confluence_layer_contract.md` §3 / §6；evidence trail 通过 `TradeCandidate.evidence` 列表中 `EntityRef(kind="confluence_score", id=ConfluenceScore.id, context="confluence")` 一项回溯到 `ConfluenceScore` 实体（含 `engine_version` 等 ledger 字段）。
- 写入方：`build_*_trade_candidate(...)` builder 接受 `confluence_score: Decimal | None = None` keyword-only 入参；orchestrator 在调 builder 之前调 `ConfluenceEngine.score(...)` 拿到分数 + evidence 列表后传入。`None` 是合法值（orchestrator 没接 engine 时的空载形态）。
- 消费方：`risk_engine` v0 advisory（读 `confluence_score` 写 `RiskDecision.notes`，不参与 reject）；`risk_engine` v1 引入 threshold gating 必须先在 `risk_layer_contract.md` 锁阈值 + 走新 CCR。
- frozen：写入即不可变（`TradeCandidate` model_config `frozen=True`）；engine_version bump 后历史 candidate 不回填重算。

### 6.3 RiskDecision

```text
RiskDecision
  id: UUID
  candidate_id: UUID
  status: "approved" | "rejected" | "needs_review"
  decided_at: datetime
  rejection_reasons: list[str]
  account_risk_pct: Decimal | None
  position_size: Decimal | None      # integer contracts (floored), not a ratio
  max_loss_amount: Decimal | None    # account currency at risk if SL hit
  notes: list[str]
```

#### 6.3.1 Sizing Algorithm (M2 minimum)

`evaluate_trade_candidate` 计算 `position_size` 的强制公式：

```text
max_loss_amount     = account_equity * (max_risk_pct_per_trade / 100)
sl_distance_points  = abs(entry_price - stop_price)        # = TradeCandidate.risk_per_unit
sl_dollar_per_unit  = sl_distance_points * point_value     # account currency at risk per 1 contract
position_size       = floor(max_loss_amount / sl_dollar_per_unit)   # integer contracts, ≥ 0
```

铁则：

- `position_size` 必须是 **integer contracts**（`floor`），不是点数 / ratio / dollar amount。
- `position_size` 计算必须乘 `point_value`（账户货币 per point per contract）。否则把 price-point distance 当 dollar distance 是数学错误，下游 `OrderIntent.quantity` 不可信。
- `position_size = 0`（risk 太小或 SL 距离太大装不下 1 张合约）→ `RiskDecision.status = "rejected"`，`rejection_reasons` 含 `"position_size floored to 0"`。
- `point_value` 由调用方显式提供（`InstrumentMetadata` registry 由 `CCR-0004` 治理；CCR 未 accept 前 evaluator 接受 caller 传入或回落到内置 default）。
- 内置 default：`point_value = Decimal("2")`（MNQ micro futures, $2 per point per contract — 标准 paper / 小账户 ICT 实例）；big NQ traders 显式传 `Decimal("20")`；其他品种调用方必须显式传值。
- `max_loss_amount` 字段为 account-currency 美元数（例：100k 账户 × 1% = $1000）；不是 ratio / not pct。

`account_equity` 当前由 caller 提供（默认 `Decimal("100000")`）；live broker 接入后从 broker account snapshot 拉。M2 sizing 不要求 caller 实现 broker pull，但 `account_equity` 不再被视为不可改的常量。

`RiskDecision.status != "approved"` 时不得生成 `status="ready"` 或 `status="submitted"` 的 `OrderIntent`。

### 6.4 OrderIntent

```text
OrderIntent
  id: UUID
  candidate_id: UUID
  risk_decision_id: UUID
  symbol: str
  side: "buy" | "sell"
  order_type: "limit" | "market" | "stop_limit"
  quantity: Decimal
  entry_price: Decimal
  stop_price: Decimal
  target_prices: list[Decimal]
  time_in_force: str
  status: "draft" | "ready" | "submitted" | "cancelled" | "rejected"
  created_at: datetime
```

`RiskDecision.status != "approved"` 时不得生成 `status="ready"` 或 `status="submitted"` 的 `OrderIntent`。

### 6.5 ExecutionReport

`ExecutionReport` 是 execution context 对 `OrderIntent` 的 contract-facing 回报。它表达 replay / paper-sim / future broker execution 的接受、拒绝、过期、取消或成交事实。

`OrderIntent` 继续只表达内部订单意图，不表达成交。`ExecutionReport.status` 不替代 `OrderIntent.status`。

```text
ExecutionReport
  id: UUID
  order_intent_id: UUID
  symbol: str
  side: "buy" | "sell"
  status: "accepted" | "filled" | "partially_filled" | "cancelled" | "rejected" | "expired"
  source: "replay" | "paper_sim" | "broker"
  reported_at: datetime
  filled_at: datetime | None
  filled_quantity: Decimal | None
  avg_fill_price: Decimal | None
  fees: Decimal | None
  slippage: Decimal | None
  rejection_reasons: list[str]
  raw_ref: EntityRef | None
```

Status semantics:

| Value | Meaning |
| --- | --- |
| `accepted` | execution boundary 接受了 `OrderIntent`，但尚无 fill；不足以打开 `PositionState`。 |
| `filled` | entry quantity 已完成 fill，可驱动 `PositionState.open`。 |
| `partially_filled` | entry quantity 部分成交，可驱动 `PositionState.partial`。 |
| `cancelled` | intent 已在 fill 前取消，不得打开 position。 |
| `rejected` | execution boundary 拒绝该 intent，必须记录 `rejection_reasons`。 |
| `expired` | intent 到期或 deterministic replay 窗口结束仍未 fill，不得打开 position。 |

Source semantics:

| Value | Meaning |
| --- | --- |
| `replay` | legacy / historical replay helper 产生的 deterministic fill evidence，不代表 broker confirmation。 |
| `paper_sim` | internal deterministic paper-sim executor 产生的 simulated fill evidence。 |
| `broker` | future broker adapter projection。Broker raw payload、native state 和 adapter-private order models 不进入 M1 core；只通过 `ExecutionReport` projection 暴露。`INN-27` 不得使用该 source，不得接 TV paper broker、live broker 或外部 broker API。 |

Validation rules:

- `reported_at` 必须是 timezone-aware UTC `datetime`；`filled_at` 非空时也必须是 timezone-aware UTC `datetime`。
- `order_intent_id` 必须匹配 `OrderIntent.id`。
- `symbol` / `side` 必须匹配 `OrderIntent.symbol` / `side`。
- `status in {"filled", "partially_filled"}` 时，`filled_at`、`filled_quantity` 和 `avg_fill_price` 必须存在，且 `filled_quantity > 0`。
- `status="filled"` 时，M1 entry fill 的 `filled_quantity` 必须等于 `OrderIntent.quantity`。
- `status="partially_filled"` 时，`filled_quantity` 必须大于 `0` 且小于 `OrderIntent.quantity`。
- `status in {"accepted", "cancelled", "rejected", "expired"}` 时，M1 不允许携带 fill；`filled_at`、`filled_quantity`、`avg_fill_price` 必须为 `None`。
- `status="rejected"` 时，`rejection_reasons` 不得为空。
- `source in {"replay", "paper_sim"}` 时，`raw_ref` 不得指向 live broker confirmation。
- future `source="broker"` projection 必须携带 `raw_ref`，指向 adapter-local sanitized broker evidence；当前已接受的 evidence context 为 `broker_adapter`，如需其他 sanitized evidence context 必须先提交 CCR；不得把 raw payload 内嵌到 contract fields。
- `source="broker"` 不得由 `INN-27` 使用。

Traceability:

- `ExecutionReport` 引用 `OrderIntent`，不直接引用 `TradeCandidate` 或 `RiskDecision`；这些通过 `OrderIntent.candidate_id` 和 `OrderIntent.risk_decision_id` 追溯。
- `PositionState` 在 `INN-26` 不新增字段。由 `ExecutionReport` 驱动 open / partial 的 `PositionState.lifecycle_events` 必须包含 `EntityRef(kind="execution_report", context="execution", id=ExecutionReport.id)`。
- `PositionState.avg_entry_price` 必须来自 `ExecutionReport.avg_fill_price`，不能重新使用 `OrderIntent.entry_price` 伪造成交。
- `TradeReview` 在 paper-sim / broker path 中通过 `position_state_id -> PositionState.lifecycle_events` 追溯 `ExecutionReport`。

禁止路径:

- 不得把 `filled_at`、`fill_price`、`fees`、`slippage`、`broker_ref` 或 broker ack 写入 `OrderIntent`。
- 不得绕过 approved `RiskDecision` 产生 filled `ExecutionReport`。
- replay / paper-sim fill 不得伪装成 live broker confirmation。
- `adapters/broker.models.Order` / `OrderResponse` 不得直接作为 M1 contract 暴露给 Trading Flow；只能在 future broker path 中投影成 `ExecutionReport`。

### 6.5.1 Broker Projection Boundary

`CCR-0003` 接受最小 broker projection contract：现有 `ExecutionReport.source="broker"` 足够，M1 不新增 broker-specific fields。

Future broker adapter 可以保留 adapter-local `BrokerOrder`、`OrderResponse`、broker event、native order id、DOM / API payload 和 broker state machine，但进入 M1 主链路前必须投影为 `ExecutionReport`。

Contract-visible flow:

```text
OrderIntent + RiskDecision
  -> adapter-local BrokerOrder / OrderResponse / BrokerEvent
  -> ExecutionReport(source="broker")
  -> PositionState
  -> TradeReview
```

Broker projection rules:

- `OrderIntent` 只有在 `RiskDecision.status="approved"` 且 `OrderIntent.status in {"ready", "submitted"}` 时才能进入 broker projection path。
- `ExecutionReport.source` 必须为 `broker`；TV paper broker、Tradovate 或 future live broker 不得伪装成 `paper_sim`。
- `ExecutionReport.order_intent_id`、`symbol`、`side` 必须来自并匹配 `OrderIntent`，不得由 broker raw payload 覆盖。
- `ExecutionReport.raw_ref` 必须存在，并指向 adapter-local sanitized evidence record。当前 gate 要求 `raw_ref.context="broker_adapter"`；`raw_ref.kind` 使用 `broker_submission`、`broker_order`、`broker_order_event`、`broker_fill` 或 `broker_rejection` 等稳定名称。
- Broker-native order id、account id、DOM selector、raw response dict、raw text 和 adapter-private state 不进入 `OrderIntent`、`ExecutionReport` fill fields 以外的 contract fields、`PositionState` 或 `TradeReview`。
- M1 consumer 只能根据 `ExecutionReport.status`、fill fields、`rejection_reasons` 和 `raw_ref` 做 traceability，不得解析 broker-native status。

Broker status mapping:

| Adapter-local evidence | `ExecutionReport.status` | Notes |
| --- | --- | --- |
| adapter validation failure、broker explicit reject、`OrderResponse.accepted=False` | `rejected` | `rejection_reasons` 必填。 |
| broker / adapter accepted submission but no fill evidence yet | `accepted` | 不足以打开 `PositionState`。TV UI click accepted 不等于 fill。 |
| broker order confirmed / resting, no fill yet | `accepted` | M1 不新增 `confirmed` status；order-resting 细节留在 adapter-local evidence。 |
| cumulative fill quantity `> 0` 且 `< OrderIntent.quantity` | `partially_filled` | 可驱动 `PositionState.partial`。 |
| cumulative entry fill quantity `== OrderIntent.quantity` | `filled` | 可驱动 `PositionState.open`。 |
| broker confirms cancel before fill | `cancelled` | 不得打开 position。 |
| time-in-force / execution window expired without fill | `expired` | 不得打开 position。 |
| transport error or ambiguous broker state | no fill projection; or `rejected` / `expired` only when adapter has enough evidence | 不得投影为 `filled`；如需 `unknown` / reconciliation state，必须走 future CCR。 |

Future broker adapter implementation must first prove this projection with local / fake adapter evidence tests before any TV paper broker、Tradovate、live broker、external API、token、secret or real order handling is activated.

See-Also: BrokerAdapter `BrokerCapabilities` 与第 10 method `get_portfolio_summary() -> PortfolioSummary` 的 multi-instrument scope 在 `docs/m2/broker_adapter_scope_v1.md` 锁定（INN-154 / ADR-001 v2.2 changelog）。`PortfolioSummary` 是 adapter 私域 read-only snapshot，**不进** `OrderIntent` / `ExecutionReport` / `PositionState` / `TradeReview` 任何字段；§6.5.1 broker projection boundary 不变，本 See-Also 仅作 cross-reference。

### 6.5.2 Post-Fill Bar-Step Monitoring

`6.5.2` 是 M2 `INN-121` spec patch。本节定义 entry fill 之后，由 closed bar 驱动的 SL / TP / trailing / EOD 出场如何机械、可复现地落到 `ExecutionReport` 与 `PositionState` 上。本节是 contract spec（**WHAT**）；executor / monitor 实现归 `INN-EXEC-A`，acceptance / regression 归 `INN-EXEC-B`。

#### 6.5.2.1 Range And Non-Goals

In-range:

- 由 `Candle.is_closed=True` 的 closed bar 驱动 SL / TP1 / TP2 / trailing SL / EOD force-close。
- 数据来源仅限 §2.7 Closed Candle Stream。
- 触发后产出 exit phase `ExecutionReport`，并驱动 `PositionState` 转移。

Out-of-range（明确不接）：

- real-time tick / sub-bar momentum / open bar 推断。
- live broker / TV paper broker / Tradovate / external API / 真实订单。
- 重新设计 entry executor；entry phase 语义保持 §6.5 现状不变。
- 新 setup model（M2 仍只覆盖 Unicorn / OTE）。
- 任何对 detector / snapshot / plan / setup_engine / risk_engine / order_engine 语义的修改。

#### 6.5.2.2 ExecutionReport Phase / Reason / Triggered-By Extension

`ExecutionReport` 在 §6.5 现有 fields 之外新增三个 fields，用以区分 entry 与 exit phase：

```text
ExecutionReport
  ...
  intent_phase: "entry" | "exit"        # default "entry"; 兼容 §6.5 历史报告
  exit_reason: ExecutionExitReason | None  # 仅在 intent_phase="exit" 时填
  triggered_by: EntityRef | None           # 仅在 intent_phase="exit" 时填
```

`ExecutionExitReason` 是封闭枚举：

| Value | 触发条件 |
| --- | --- |
| `sl_hit` | 当根 closed bar 触及 `OrderIntent.stop_price`（long: `bar.low <= stop_price`；short: `bar.high >= stop_price`）。 |
| `tp1_hit` | 当根 closed bar 触及 `OrderIntent.target_prices[0]`，且本仓 TP1 partial 尚未已扣减。long: `bar.high >= tp1`；short: `bar.low <= tp1`。 |
| `tp2_hit` | 当根 closed bar 触及 `OrderIntent.target_prices[1]`（或 final target），long: `bar.high >= tp2`；short: `bar.low <= tp2`。当只配置 TP1 时，本 reason 不适用。 |
| `trailing_sl` | trailing SL 在 TP1 之后被推到 break-even 或锁利位置后被 closed bar 触及。trailing 是否启用由 `OrderIntent.metadata` / 未来 RiskPolicy 决定；M2 spec 默认 `disabled`，启用必须先走 CCR 扩 metadata。 |
| `eod_force_close` | 当根 closed bar 在 ADR-009 NY 15:55 ET force-close 边界内，使 `PositionState` 从 `open` / `partial` 强制 `closed`。 |
| `dead_man_triggered` | `dead_man_switch` v0 client-side 主动平仓（per `docs/m2/risk_layer_contract.md` §6 / CCR-0006）。`triggered_by` 指向触发本次 dead-man check 的 closed bar；`force_close_all_positions` 内部对每个 `open` / `partial` position 走 `PostFillBarStepMonitor` 既有 exit fill 路径产 exit phase `ExecutionReport`。`source` 在 v0 paper-sim 路径下为 `paper_sim`；live broker 路径走 future broker spec CCR。`audit_log` 必须额外记 `dead_man_trigger_reason` (heartbeat_dead / quantity_mismatch / scheduler_stuck / pg_dead / sl_breached) 子分类。 |

`triggered_by`：

- 必须存在；指向触发本次 exit 的 closed bar，使用 `EntityRef(kind="candle", context="market_data", id=Candle.id)`。
- 不得由 fixture / manual 覆盖；必须来自 §2.7 Closed Candle Stream。
- 当 monitor 同根 bar 产生多份 exit `ExecutionReport`（先 SL 再 EOD 等极端情况）时，每份必须各自 `triggered_by` 同一根 bar，并按 §6.5.2.4 优先级排序。

`reported_at` 与 `filled_at`：

- exit phase `ExecutionReport.filled_at` 必须等于 `triggered_by` 所指 closed bar 的 close 时刻 `ts_utc + timeframe.seconds()`，timezone-aware UTC。
- `reported_at >= filled_at`，monitor 一般在同一调用内立即生成。

Validation rules（在 §6.5 已有规则之上叠加）：

- `intent_phase="entry"` 报告：`exit_reason` 与 `triggered_by` **必须**为 `None`；其余约束沿用 §6.5。已存在的历史 `ExecutionReport` 默认满足该不变量。
- `intent_phase="exit"` 报告：`exit_reason` 与 `triggered_by` **必须**非 `None`；`status` 必须 ∈ `{"filled", "partially_filled"}`（exit fill 永远代表数量，不允许 exit phase 出 `accepted` / `rejected` / `cancelled` / `expired`）。
- exit phase 的 `filled_quantity` 是本次 exit 从当前持仓中扣减的数量，而非订单初始 quantity。`status="partially_filled"` 当且仅当扣减后剩余仓位仍 `> 0`；`status="filled"` 当且仅当扣减后剩余仓位 `== 0`。
- 同一 `OrderIntent` 的 exit phase 报告，`filled_quantity` 累加不得超过该 OrderIntent 上一次 entry phase `filled` / `partially_filled` 报告所示的 entry filled total。
- exit phase `source` 不得为 `broker`，**除非**未来 broker monitor 走 CCR 扩边界；`INN-EXEC-A` 仅允许 `paper_sim` 或 `replay`。
- exit phase `raw_ref` 在 paper-sim 路径下指向触发 bar 所在 `CandleSeries`（即 `EntityRef(kind="candle_series", context="market_data", ...)`），与 entry 一致；不得指向 broker confirmation。

兼容性：

- 历史已存在的 `ExecutionReport`（来自 M1 entry-only path）等价于 `intent_phase="entry"`、`exit_reason=None`、`triggered_by=None`。schema 默认值保证向后兼容；不需要数据迁移。
- §6.5.1 Broker Projection Boundary 不在本节扩展范围；future broker post-fill projection 必须先走 CCR。

#### 6.5.2.3 PostFillBarStepMonitor Contract

`PostFillBarStepMonitor` 是新增 contract-facing 抽象，归属 `execution` context。它不替代 `DeterministicPaperSimExecutor`；二者职责互补：

- `DeterministicPaperSimExecutor`：entry phase。给定 `OrderIntent` + 历史 candle window，决定是否 fill 入场。
- `PostFillBarStepMonitor`：exit phase。给定一组 `(OrderIntent, RiskDecision, PositionState)` 当前 `open` / `partial` 持仓，加一根新 closed bar，决定是否产出 exit `ExecutionReport`。

签名（参考；具体类型由 `INN-EXEC-A` 落实）：

```text
PostFillBarStepMonitor.evaluate(
    bar: Candle,                                 # closed bar；is_closed=True
    open_positions: Iterable[OpenPositionView],  # (OrderIntent, RiskDecision, PositionState)
) -> list[ExecutionReport]                       # exit phase reports, deterministic order
```

Inputs invariants（fail-closed conditions — 触发 blocker，不得静默跳过）：

- `bar.is_closed` 必须为 `True`；否则 monitor 拒绝输入。
- `bar.high` / `bar.low` / `bar.close` / `bar.ts_utc` 必须存在且为有效 `Decimal` / aware UTC `datetime`。
- 每个 `OpenPositionView` 必须满足：`PositionState.status in {"open", "partial"}`；`OrderIntent.stop_price` 必须存在；`OrderIntent.target_prices` 至少有 1 个元素；`OrderIntent.symbol == bar.symbol`。
- 任何 `OrderIntent` 缺 SL（`stop_price is None`）、缺 entry filled 历史、symbol mismatch、or `OrderIntent.expires_at`（若引入）已过期 → monitor 必须 raise 或返回 fail-closed 报告，不得静默忽略。该项不得通过 fixture / monkeypatch 绕过。

Statefulness：

- monitor 自身 **stateless**：不持有 `dict[order_intent_id, partial_state]`。caller（runner / paper-sim 集成层）负责把当前 `PositionState`、`OrderIntent` 及"该仓 TP1 是否已 partial"等已知事实通过 `OpenPositionView` 暴露给 monitor。
- 同一根 bar 内，monitor 的 evaluation 必须是 pure function：相同输入永远产出相同输出（含触发顺序与 `ExecutionReport.id` 之外的所有字段）。

#### 6.5.2.4 Trigger Priority And Same-Bar Determinism

Bar-step monitor 在同根 bar 内必须按以下 **deterministic order** 评估每个仓位（高 → 低）：

1. **SL hit**（含 trailing SL 已激活后被触及）。
2. **TP1 hit**（仅当 `tp1_partial_filled=False`）。
3. **TP2 / final TP hit**。
4. **Trailing SL update**（不产生 exit；可能在本 bar 重设 trailing 价位，影响下一 bar 的 SL 评估）。
5. **EOD force close**（NY 15:55 ET 边界）。

同一根 bar 内 SL 与 TP 同时被 high/low 包络命中时，**conservative pessimistic**：先 SL，再 TP。理由：closed bar 不告诉我们 intra-bar 的 path；conservative 假设最坏路径，与 `setup_engine/engine.py::_step_filled` 现行 v0 行为一致，避免 paper-sim 与 simulator 行为分叉。本规则锁定，不得在 fixture 里反向。

Same-bar 多 exit 行为：

- 同一仓位、同一 bar 内最多产生 **一份完整 close** 与 **零或一份 TP1 partial**。组合矩阵（按优先级求值，先触发的 reason 终止本仓本 bar 评估）：
  - SL hit → 一份 `status="filled"`、`exit_reason="sl_hit"`，本仓本 bar 终止。
  - TP1 hit（未 partial）→ 一份 `status="partially_filled"`、`exit_reason="tp1_hit"`；继续评估本 bar 的 TP2 / EOD。
  - TP2 hit → 一份 `status="filled"`、`exit_reason="tp2_hit"`，本仓本 bar 终止。
  - 同 bar 先 TP1 后被 EOD 关：两份 report — TP1 partial + EOD final close。
  - SL 触发后，TP1 / TP2 / trailing / EOD 在本仓本 bar 一律忽略（仓已平）。

Cross-position：每个仓位独立按上面优先级评估，仓位之间不互相影响。Cross-position 顺序按 `OrderIntent.id` UUID 升序，保证 deterministic。

#### 6.5.2.5 Fail-Closed Edge Cases

Monitor 必须对以下情况 fail-closed（要么抛错、要么产出明确 blocker 报告，不得"通过"或静默）：

| Case | 处理 |
| --- | --- |
| `bar.is_closed=False` 进入 monitor | raise；本 bar 不得驱动任何仓位转移。 |
| `bar.high` / `bar.low` 缺失或非 finite Decimal | raise。 |
| `bar.ts_utc` 不是 timezone-aware UTC | raise。 |
| `OrderIntent.stop_price is None` | raise；该仓位禁止进入 monitor。 |
| `OrderIntent.target_prices` 为空 | raise。 |
| `OrderIntent.symbol != bar.symbol` | raise；caller 必须按 symbol 分桶。 |
| `PositionState.status not in {"open","partial"}` | raise；caller 责任。 |
| 同一 OrderIntent 累计 exit `filled_quantity` 即将超过 entry filled total | raise；防止超额平仓。 |
| `OrderIntent.expires_at`（如未来引入）已早于 `bar.ts_utc` | raise；过期仓位必须由 caller 先收拢，不进入 monitor。 |
| Trailing SL 启用但 `trailing_policy` 字段未通过 CCR 扩 metadata | raise；M2 默认 trailing 禁用，禁止 fixture 直插。 |

monitor 不得用 try/except 把以上 case 转为静默忽略；caller / runner 责任是把异常映射成 ReplayStage `EXECUTION` 或 `POSITION` 阶段的 fail-closed 结果。

#### 6.5.2.6 Boundaries And Forbidden Paths

- monitor 不读取 detector 私有结构、`MarketStateSnapshot.timeframe_states`、`structure_map`、`MarketNarrative` 或 `TradingPlan`。它只读 `OrderIntent` / `RiskDecision` / `PositionState` / closed `Candle`。
- monitor 不创建 `OrderIntent`、`TradeCandidate`、`SetupDecision`、`RiskDecision` 或新 plan；它只产 exit `ExecutionReport`。
- monitor 不调用 LLM、broker、external API；不写日志到外部系统；不读 token / secret。
- 触发逻辑不允许使用 `bar.close` 作为 SL / TP 包络判定的主键；必须使用 `bar.high` / `bar.low`。`bar.close` 仅用于 trailing 更新与 `eod_force_close` 时的退出价（参考 `setup_engine/engine.py::EOD_FORCE_CLOSE` 现行做法）。
- exit `ExecutionReport.avg_fill_price`：spec 默认使用 SL / TP 触发价（`OrderIntent.stop_price` / `target_prices[i]`），不使用 `bar.close`。`eod_force_close` 例外，使用 `bar.close`。slippage / fees 与 §6.5 相同字段语义；M2 paper-sim 默认 `slippage=0`、`fees=0`，broker projection 留 future CCR。

## 7. Position And Review Contracts

### 7.1 PositionState

```text
PositionState
  id: UUID
  order_intent_id: UUID
  symbol: str
  status: "planned" | "submitted" | "open" | "partial" | "closed" | "cancelled" | "invalidated"
  opened_at: datetime | None
  closed_at: datetime | None
  avg_entry_price: Decimal | None
  realized_pnl: Decimal | None
  lifecycle_events: list[EntityRef]
```

Paper-sim / broker execution path 中，`open` / `partial` `PositionState.lifecycle_events` 必须包含对应的 `ExecutionReport` ref。Legacy replay skeleton 可继续无 execution report，但第四批 paper-sim gate 必须要求该追溯。

### 7.1.1 Post-Fill Position Transitions

`7.1.1` 是 M2 `INN-121` spec patch，定义 §6.5.2 Bar-Step Monitor 产出的 exit phase `ExecutionReport` 如何驱动 `PositionState` 转移。本节不新增 `PositionState` 字段，复用 §7.1 现状结构。

| Trigger（来自 §6.5.2） | 入站 `PositionState.status` | 出站 `PositionState.status` | 必填字段更新 |
| --- | --- | --- | --- |
| `tp1_hit` | `open` | `partial` | `lifecycle_events` 追加 exit `ExecutionReport.ref`；`realized_pnl` 累加 `tp1_qty * (exit_price - avg_entry_price) * direction_sign`；`closed_at` 仍为 `None`；`opened_at` 不变。 |
| `sl_hit` / `tp2_hit` / `trailing_sl` | `open` 或 `partial` | `closed` | `lifecycle_events` 追加 exit `ExecutionReport.ref`；`realized_pnl` 终值；`closed_at = ExecutionReport.filled_at`；`opened_at` 不变。 |
| `eod_force_close` | `open` 或 `partial` | `closed` | 同上，`avg_fill_price` 来自 `bar.close`（§6.5.2.6 例外）。 |

不变量：

- `PositionState.status` 从 `open` / `partial` 转 `closed` 必须由 exit phase `ExecutionReport` 驱动；`mark_position_closed()` 直接调用，仅允许出现在 entry-only 历史 fixture 与 INN-EXEC-B acceptance 的"对照组"中，不得作为 paper-sim runner 主路径。
- 同一 `OrderIntent` 的 exit `ExecutionReport` 累计 `filled_quantity` 必须等于 entry phase `filled` / `partially_filled` 报告中 entry filled total，且在 `closed` 状态写入时校验；mismatch → fail-closed。
- `realized_pnl` 在 M2 spec 中遵循以下 deterministic 公式（点值 / 合约价值 / 单位换算遵守 §6.3.1 Sizing Algorithm）：

  ```text
  realized_pnl = sum(
      partial.filled_quantity * (partial.avg_fill_price - position.avg_entry_price)
      * direction_sign(OrderIntent.side)
      * point_value
  )
  for partial in exit ExecutionReports
  ```

  `direction_sign(buy) = +1`、`direction_sign(sell) = -1`。`point_value` 来自 `InstrumentSpec` / RiskDecision sizing 已使用的常量；M2 不引入新 instrument metadata。不允许使用 `bar.close` 替代触发价（除 `eod_force_close`）。

- `closed_at` 必须等于 exit `ExecutionReport.filled_at`（即触发 bar 的 close `ts_utc + timeframe.seconds()`，aware UTC）。
- `lifecycle_events` 追加顺序必须保留按 `ExecutionReport.reported_at` 升序；同 bar 多 exit 按 §6.5.2.4 优先级顺序追加。

`TradeReview` 在 paper-sim post-fill 闭环中，`execution_notes` 必须列出每个 exit `ExecutionReport.id` 与 `exit_reason`，便于 §7.2 审阅时回放本次出场过程。

### 7.2 TradeReview

```text
TradeReview
  id: UUID
  position_state_id: UUID
  plan_id: UUID
  setup_decision_id: UUID
  candidate_id: UUID
  risk_decision_id: UUID
  order_intent_id: UUID
  reviewed_at: datetime
  plan_adherence: str
  setup_quality_notes: list[str]
  execution_notes: list[str]
  risk_notes: list[str]
  lessons: list[str]
```

## 8. Forbidden Data Paths

- `market_structure` event 不得直接创建 `TradeCandidate`。
- `setup` 不得绕过 `TradingPlan`。
- `entry` 不得绕过 `SetupDecision`。
- `order` 不得绕过 `RiskDecision`。
- replay fixture 不得为了通过测试而构造 contract 外字段。
- 实现 Agent 不得直接修改本文，除非其 issue 明确允许提出并等待 CCR 裁决。

## 9. Code Migration Notes

- `src/ict_trader/pda_engine/` 暂时作为 legacy detector source，M1 新代码使用 `market_structure` 语义。
- `src/ict_trader/entry_engine/base.py::AtomSnapshot` 是 legacy local snapshot。M1 目标是由 `MarketStateSnapshot` 替代或包装它。
- `src/ict_trader/bias_engine/daily.py::DailyBiasOutput` 暂时映射到 `MarketNarrative` 的方向、DOL、confidence 和 reasoning。
- `src/ict_trader/entry_engine/models.py::Setup` 暂时映射到 `TradeCandidate`，但不能继续被称为最终下单信号。
