# M2 INN-L5 — Bias 80% accuracy backtest harness spec handoff

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST)
- Dispatched by: Main Session Claude
- Issue: `INN-147` `[M2][LEAD][L5] Bias 80% accuracy backtest harness spec — fixture 治理 + per-engine gate + Narrative integration`
- Branch: `agent/ict-architecture-lead/c9ee5f05`
- Current task time confirmed: 2026-05-06 19:14:57 CST / `2026-05-06T19:14:57+08:00` / `2026-05-06T11:14:57Z`
- Status: Spec draft complete (`docs/m2/bias_backtest_harness_contract.md` v0.1, 1462 LOC)；准备开 PR review；INN-EXEC dispatch 由 Main Session Claude 在 spec PR merge 后执行。

---

## 1. 任务背景

按 M2 charter Candidate-C + L4 spec (PR #91 merged at `60e9ae7`) §12 Backtest harness 接口预留，本 issue 要落地 **Bias 80% accuracy backtest harness spec**——把 4 bias engine + Narrative aggregator 的 prompt regression / accuracy gate / fixture 治理 spec 化。本 issue 只写 spec doc + handoff，不改代码。

驱动：

- L4 spec (`bias_layer_contract.md`) §12.1 锁了 `engine_version` / `aggregator_version` / `engine_versions` dict 字段作为 backtest 接口；§12.3 锁了 replay rule "frozen by version" 但**没有**把 harness 自身实施 spec 化。
- v0 paper-live 上线前 Patrick 锁了 80% 硬闸（per `instructions/Project_Memory_and_Strategy.md` Phase 7 review #5 升级 daily bias 55% → 80%；M2 charter Candidate-C 把这一 lock 扩到 4 engine + aggregator）。
- 现状：`bias_engine/daily.py` 360 LOC，有 unit test + recorded LLM acceptance，但**没** backtest harness 来机械验证"prompt 改了 / model 切了 / SOP 改了之后输出不退化"。
- 不能让"听起来对"就上线；要"通过 80% 硬闸 backtest harness"才允许 paper-live cut release。

---

## 2. Self-question 4 答（issue 模板要求 LEAD 必须先答）

### 2.1 production-grade?（fixture 怎么治理？真 LLM vs fake LLM？regression baseline 怎么 freeze？）

production-grade，三层治理：

1. **Fixture source of truth = 双层 fixture**：
   - `recorded_llm.json` = sanitized 真 LLM 输出（去 secret / 去 instrument-specific PnL leak，但保留 LLM 原始 JSON 输出 shape）。
   - `ground_truth.json` = manual labeled "正确答案"（Patrick 或资深 QA 人工标注；不是 LLM 自评、不是历史 LLM 输出回填）。
   - 严格分开：recorded_llm 是 transport 模拟（避免每次跑 harness 都打真 LLM 烧钱），ground_truth 是 LEAD / Patrick / QA 联合锁定的人类判读结果。

2. **Real LLM vs fake LLM**：v0 全走 fake / recorded LLM 路径（per `llm_provider_contract.md` 的 `recorded_response` provider；harness 在 LLMClient 注入时强制走该 provider，绝不打真 LLM）。理由：
   - 真 LLM 不 deterministic，无法 CI / regression
   - 每次 PR 都打真 LLM 成本不可控
   - LLM 输出 vs ground-truth 比对的"精确性"不依赖 LLM 自身——recorded_llm 模拟"如果 LLM 输出 X，那 X 对不对"
   - 真 LLM regression（v0.1+）走单独 nightly job，与 PR gate 解耦

3. **Regression baseline freeze**：baseline = `engine_version + prompt_hash + sop_yaml_hash + harness_version + fixture_set_version` 联合 sha256 hash（详 spec §10.3）。任一要素改 → baseline drift → harness 强制重跑全 fixture + emit `baseline_drift` warning。harness 自身 `harness_version: v0.1` 单独 bump（详 spec §10）；harness 算法变 → 版本 bump → baseline 重置（避免拿旧 baseline 比新算法）。

### 2.2 加速产品?（paper-live 上线必备 — 没它，新 prompt / LLM model 切换无法验证不退化）

加速且**必备**：

- v0 paper-live 上线前 Patrick 需要"机械地验证"4 engine + aggregator 不退化；没 harness 就只能"凭感觉跑几个 happy path 看看"，是上 prop firm / live 之前的最大风险点。
- 没 harness 时，prompt revision / LLM 切换 / SOP yaml 改的影响**不可量化**——v1 可能 prompt 改了让 weekly profile match 准确率从 85% 跌到 65%，但没人发现，直到 paper-live 出现连亏才意识到。
- 有 harness 时，每个 PR check 自动跑（perf < 5min per engine），任一 engine accuracy < 0.8 → CI red → PR 不能 merge。这把 "narrative quality regression" 从"几周后发现"压到"PR-level 5 分钟内发现"。
- harness 不替代 unit test / property test / integration test（仍存）；它是 narrative producer 层的"行为级别准确率保护"。

### 2.3 终态 vs 偷懒?（v0 锁 80% 硬闸 + 4 engine 各自 baseline + Narrative aggregator integration accuracy；v0.1 留给真实 LLM 比对）

- **v0 终态**：4 engine × 80% per-engine gate + Narrative aggregator integration × 80% gate + recorded-LLM-only path + critical fields per engine 锁定 + manual ground-truth label。
- **v0 偷懒边界**（明确不做，spec §1.2 / §14 锁）：
  1. 不实施真实 LLM regression（v0.1+ defer）
  2. 不实施 multi-instrument fixture（charter Candidate-D defer）
  3. 不实施 fixture auto-refresh（人工 review + Patrick approve，季度复审）
  4. 不实施 cost budget gate（cost 监控走 Q8 observability batch）
  5. 不实施 fairness-by-day-of-week stratification（per-engine 50 fixture 平均覆盖即可，v1 再分层）
  6. 不实施 cross-engine consistency check（aggregator integration accuracy 间接覆盖）
  7. 不实施 trade-level PnL impact backtest（INN-125 PDA backtest harness scope）
- **v0.1 路径**：在真 LLM 上跑同一 fixture set 的 prompt（用 ground_truth 比对），统计 actual LLM accuracy；与 recorded LLM accuracy 对比，看 recorded fixture 是否仍代表真 LLM 行为；如 recorded vs real drift > 5% → fixture refresh trigger。这条路径走 nightly，不在 PR gate。

### 2.4 我的 spec 是否过度?（80% 数字是产品决策不允许调；fixture 数量 / 维度 / window LEAD 自定 trade-off）

- **不允许调（Patrick 产品锁）**：80% threshold（per `Project_Memory_and_Strategy.md` review #5 + Phase 7 DoD + M2 charter Candidate-C）。spec §11.2 / §1.3.5 / §11.4 EXEC 不可调。
- **LEAD 自定锁定（trade-off justified）**：
  - **fixture 数量 per engine**：≥50（happy 20 + boundary 15 + edge 10 + failure 5）。理由：50 是 binomial 95% CI 的合理下界（80% 命中率 ± 11 个百分点 95% CI 下界 ≈ 69%）；fixture 太少 harness 自身判读不稳。
  - **aggregator fixture pair**：≥30（4-tuple = daily + weekly + session + intraday + ground-truth narrative）。aggregator 是 deterministic 纯函数，准确率主要由 4 engine 输入扰动驱动，30 covering happy / disagreement / fail-closed / DOL stack / regime drift 5 类已足够。
  - **critical fields per engine**：spec §4.2 锁 2-3 个最关键字段（daily = bias_direction + expected_day_type；weekly = bias_direction + matched_weekly_profile + current_price_position；session = bias_direction + session；intraday = bias_direction + matched_daily_profile + recommended_entry_models 集合）。其他字段 soft graded。
  - **CI per-engine perf**：< 5 min（50 fixture × ~5s per recorded dispatch ≈ 4 min + buffer）。
  - **Decimal tolerance**：5 ticks（NQ = 1.25 points），v0 全 engine 共享；v0.1 走 per-engine。
  - **window**：v0 不分 window；v1 引入 day-of-week stratification 后再分。
- **过度风险**：会让 spec / harness 在 v0 阶段就成为 over-engineered DSL（如自动 fixture diff / auto-label review tool / N-way LLM ensemble grading）；本 spec 锁住这些 defer 边界，避免 EXEC 偏离。

---

## 3. 现状调研

### 3.1 已有基础设施（可复用 / 借鉴）

| 资源 | 路径 | 用途 |
| --- | --- | --- |
| daily engine 现状 baseline | `src/ict_trader/bias_engine/daily.py` 360 LOC | engine `_parse_response` fail-safe 模式；harness 直接调 engine.run 走完整路径 |
| daily prompt 模板 | `src/ict_trader/bias_engine/prompts/daily_bias_v0.md` | prompt_hash baseline |
| recorded LLM acceptance fixture | `tests/fixtures/llm_recorded/bias/<engine>_<scenario>.json`（per L4 spec §8.4） | harness fixture 可手动 copy + 加 ground_truth.json 当起点 |
| recorded LLM transport 模式 | `src/ict_trader/adapters/llm/recorded_response.py` | 现有 `RecordedLLMNarrativePrompt` envelope 是 narrative-level，不是 transport-level；spec §3.3 决策：harness 新建 transport-level provider，不复用现有 |
| sanitized market data fixture | `tests/fixtures/replay_data/` | 不直接复用（fixture domain 不同；engine input 是 derived snapshot 不是 raw candle batch）；H2 EXEC 在构造 input.json 时**可参考** sanitization 风格 |
| LLMClient transport contract | `src/ict_trader/adapters/llm/client.py` + `docs/m2/llm_provider_contract.md` v0.1 | harness 注入 `recorded_response` provider 走 LLMClient 标准入口（per spec §3.1）；不动 client.py |
| acceptance test 模式 | `tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` | H2 EXEC 跑全 fixture + accuracy ≥ 0.8 assert 时的范本 |

### 3.2 已有 contract / spec 锁定项（本 spec 直接消费）

| Lock | Source | 本 spec 中如何消费 |
| --- | --- | --- |
| 80% 硬闸 | `Project_Memory_and_Strategy.md` review #5 + Phase 7 DoD + M2 charter Candidate-C | spec §11.1 `accuracy_gate.threshold: "0.8" locked: true` + §11.2 EXEC 不可调 |
| `engine_version: v0.1` per engine | `bias_layer_contract.md` §12.1 / §13.1 | spec §10.3 baseline freeze 联合 hash 含此字段 |
| `aggregator_version: v0.1` | `bias_layer_contract.md` §13.2 | 同上 |
| `engine_versions: dict` in MarketNarrative | `bias_layer_contract.md` §17.3 CCR draft | aggregator backtest 在 ground_truth 标注时 reference |
| LLM caller intent set `{daily_bias, weekly_bias, session_bias, intraday_bias}` | `bias_layer_contract.md` §8.1 + `llm_provider_contract.md` §4.1 routing 表（本 spec 不改） | recorded_llm.json schema `model_tier_at_record` 字段必须 ∈ 此集合 |
| `BiasEngine` Protocol + 共同 envelope | `bias_layer_contract.md` §2.1 / §2.2 / §2.3 | harness 通过 `BiasEngine.run(input_data)` 调度，不感知具体 engine 子类 |
| `recorded_response` provider name | `llm_provider_contract.md` §3 registry（暂未正式列入） | spec §3.1 用 `provider_label="recorded_response"`；H1 EXEC 在 harness 内部新建 `_recorded_provider.py` 实现 transport-level provider；前向兼容未来 llm spec 把 `recorded_response` 列入正式 registry |
| Narrative aggregator critical fields 集 | `bias_layer_contract.md` §7.2 + 现有 `MarketNarrative` 字段 | spec §6.4 锁 6 个 critical field（directional_bias / weekly_profile / daily_profile / market_regime / session_state.session / session_state.permission）|
| `MatchedDailyProfile ↔ DailyProfile` 物理映射 8 case | `bias_layer_contract.md` §6.5 | aggregator integration fixture 的 happy 类用此映射验证 |

### 3.3 关键差异 / 不复用决策

| 维度 | spec 决策 | 理由 |
| --- | --- | --- |
| 与 INN-125 PDA backtest harness 的关系 | 本 spec 不复用 PDA harness 代码 / fixture / runner | PDA harness 测的是"几何 / 状态机算法等价性"（streaming vs batch），strict equality；本 harness 测的是"LLM 输出 vs 人类判读对齐度"，天然有不确定性 80% 容忍。两者完全独立 |
| 与 acceptance fixture (`tests/fixtures/llm_recorded/bias/`) 的关系 | 不复用同一目录；本 spec 路径 `tests/fixtures/bias_backtest/<engine>/<scenario>/` 是新目录 | acceptance fixture 是 engine unit acceptance（验证 engine 自身解析 + fail-safe）；harness fixture 是 LLM 输出 vs ground-truth 比对。两套各自 owner，但 harness fixture 可以**派生于** acceptance fixture（H2 EXEC copy + 加 ground_truth.json） |
| 与 `recorded_response.py` 现有模块 | 不复用；新建 `bias_backtest/_recorded_provider.py` | 现有 `recorded_response.py` 是 narrative-level boundary validator，不是 transport-level provider |
| 与 PG / Redis 持久化 | v0 不写 PG / 不写 Redis | harness 是 batch 跑 + stdout + report file；持久化走 v0.1+ storage CCR |
| 与 detector / market data | 完全解耦 | fixture 只含 4 engine input + recorded LLM output + ground_truth；harness 不依赖 detector batch graph |

---

## 4. Spec 覆盖摘要

`docs/m2/bias_backtest_harness_contract.md` v0.1（1462 LOC）覆盖：

| 章节 | 内容 | 锁定项 |
| --- | --- | --- |
| §0 | Self-question 4 答（issue 模板必须） | LEAD 自定 trade-off 边界 |
| §1 | 范围与不变量（in / out / invariants） | 5 件套 module + recorded-only + 80% gate + ground_truth 是 LEAD/QA 联合域 |
| §2 | Fixture 治理（双层 source / storage / manifest / sanitization / stratification） | ≥50 per engine + ≥30 aggregator + 4 类 stratification + 季度复审 |
| §3 | LLM provider 在 harness 路径的注入 | 强制 `recorded_response` provider + cache disabled + fallback chain empty |
| §4 | Per-engine accuracy 度量 | critical fields 锁 + 80% 硬闸算法 + expected_failure 特殊路径 + per-field comparator 表 |
| §5 | Harness 模块 API | `BiasBacktestRunner` async + `BiasBacktestReport` Pydantic + cli `bias-backtest` subcommand |
| §6 | Narrative aggregator integration accuracy | fixture pair shape + AggregatorBacktestRunner sync + critical fields 6 字段 |
| §7 | Regression matrix | 8 类 trigger + CI workflow + version bump + 季度复审 + ground-truth review log |
| §8 | Worked examples | weekly happy 0.92 pass + intraday fail 0.65 + aggregator fail-closed |
| §9 | Failure semantics | LLM 失败计入分母 + blocker 路径区分 + NEUTRAL 处理 |
| §10 | Versioning | harness_version + fixture_set_version + 联合 hash baseline freeze |
| §11 | Config yaml shape | `bias_backtest` 块 + locked / soft locked / EXEC adjustable 三档 |
| §12 | INN-EXEC 切分 | H1 (FLOW: harness module) + H2 (QA: fixture + acceptance) + dependency graph |
| §13 | Cross-spec drift flag | cli + notification + CI workflow + storage defer |
| §14 | Out-of-scope / defer | 9 项 defer + 理由 |
| §15 | Acceptance gate checklist | 16 项全 cover |

---

## 5. INN-EXEC dispatch 建议

### 5.1 INN-EXEC-H1（先开）

**Title**：`[M2][EXEC][H1] Bias backtest harness module + per-engine accuracy gate + Narrative aggregator runner`

**Owner**：`ict-trading-flow`

**Priority**：P1（依赖 B4 narrative aggregator merge；但 B5 QA 不必先完成 —— H1 只需要 4 engine + aggregator 的代码 import 通即可，acceptance fixture 不必齐）。

**写域**（spec §12.1）：

- `src/ict_trader/bias_backtest/` 全部新模块
- `config/system.yaml` 加 `bias_backtest` 块
- `tests/unit/bias_backtest/` 单元测试
- `tests/integration/bias_backtest/test_smoke_with_synthetic_fixtures.py`（H1 自带 ≤5 个 synthetic fixture per engine 跑 smoke；不是 production gate fixture，只验 wiring 正常）

**不写域**：

- 不动 4 engine / narrative / LLM transport / 其他 spec
- 不写 production 80% gate fixture（H2 写）
- 不接真 LLM
- 不写 PG / Redis 持久化

**DoD**：

- `pytest tests/unit/bias_backtest/` 全 pass
- `pytest tests/integration/bias_backtest/test_smoke_with_synthetic_fixtures.py` 跑 ≤30s smoke 通过
- mypy strict / ruff 全 pass
- `ict-trader bias-backtest run --engine daily --fixture-set-path tests/fixtures/bias_backtest_synthetic/` 跑通端到端
- `BiasBacktestReport` JSON serialization round-trip
- `comparators.py` 每个 comparator ≥ 3 unit test 边界覆盖
- `BiasBacktestConfig` Pydantic `extra="forbid"` + `accuracy_gate.threshold = Decimal("0.8")` default

**预计工作量**：6-8 小时（≈600 LOC harness + ≈800 LOC 单元测试 + cli wiring + CI workflow scaffold）

### 5.2 INN-EXEC-H2（后开，依赖 H1 + B5 完成）

**Title**：`[M2][EXEC][H2] Bias backtest production fixture set + 80% gate acceptance evidence`

**Owner**：`ict-qa-replay`

**Priority**：P1（依赖 H1 merge + B5 acceptance fixture 已存在作起点；H1 / B5 都是 P1 / P2）。

**写域**（spec §12.2）：

- `tests/fixtures/bias_backtest/manifest.json`
- `tests/fixtures/bias_backtest/{daily,weekly,session,intraday}/*/`（≥50 fixture each）
- `tests/fixtures/bias_backtest/aggregator/*/`（≥30 fixture pair）
- `tests/acceptance/bias_backtest/test_full_engine_gate.py`
- `tests/acceptance/bias_backtest/test_aggregator_gate.py`
- `tests/acceptance/bias_backtest/test_baseline_drift_detection.py`
- `tests/acceptance/bias_backtest/test_blocker_fixture_handling.py`
- `.github/workflows/bias_backtest.yml`

**不写域**：

- 不动 `src/ict_trader/bias_backtest/`（H1 写域）
- 不动 4 engine / aggregator / 其他 spec
- 不接真 LLM

**DoD**：

- 4 engine × ≥50 fixture × ground_truth 完整
- aggregator ≥ 30 fixture pair
- manifest.json valid + Patrick 签字 review log entry
- `pytest tests/acceptance/bias_backtest/` 全 pass
- 每个 engine accuracy ≥ 0.8 (real evidence in PR comment)
- aggregator accuracy ≥ 0.8 (real evidence)
- CI workflow 在 GitHub Actions 跑通端到端

**预计工作量**：H2 是**人工标注密集型** —— ≥232 个 fixture × 标注 + sanitize + ground_truth 写作。预计 20-40 小时（QA agent + Patrick 联合，分多轮 review）。

**关键风险**：H2 的 ground_truth 质量直接决定 harness 能否真正卡住 regression。建议：
1. Patrick 亲自 review 至少 happy + boundary 两类 fixture（≥35 per engine = 140 total）
2. failure / edge fixture 可由 QA agent 起草 + Patrick spot-check
3. 如 fixture 不齐，H2 PR **不**允许 merge（避免 "fake gate" 上线）

### 5.3 Dispatch 序列

```text
B4 (aggregator) merged ─┐
                        ├─→ H1 dispatch (P1, ict-trading-flow)
                        │
B5 (QA acceptance) ─────┤
                        │
                        └─→ H1 merged → H2 dispatch (P1, ict-qa-replay)
```

约束：

- H1 / H2 串行；`ict-trading-flow` / `ict-qa-replay` 各 max_concurrent_tasks=1 自动 enforce
- H2 不允许在 H1 之前开（harness 模块没有，fixture 无处跑）
- 整体 critical path：B4 merge → H1 (≈8h) → H2 (≈30h with Patrick) → CI workflow live

### 5.4 Cross-spec PR patches（H1 / H2 同 PR 落）

H1 EXEC 同 PR 必须 patch：

- `docs/m2/cli_layer_contract.md` §3 cli structure 表加 `bias-backtest` subcommand line
- `docs/m2/notification_layer_contract.md` event_kind 集合加 3 条（`bias_backtest.gate_failed` / `bias_backtest.baseline_drift` / `bias_backtest.fixture_set_aged`）

H2 EXEC 同 PR 必须 patch：

- `docs/m2/bias_backtest_harness_contract.md` 季度复审 review log 写入第 1 条 (initial freeze) 实际数据

---

## 6. Spec 风险 / 待 Patrick 决议项

### 6.1 critical fields per engine 选择

LEAD 已锁（spec §4.2），但需要 Patrick 在 spec PR review 时确认以下选择是否符合产品意图：

- **daily**：`bias_direction` + `expected_day_type`（不含 `draw_on_liquidity_target`、`pdh_level`、`pdl_level`） — 理由：DOL 是 derived，prompt 改了 LLM 给的具体 price 会变，但 direction + day_type 是 entry 决策驱动力；DOL 走 soft fields tolerance check
- **weekly**：`bias_direction` + `matched_weekly_profile` + `current_price_position` — 12 profile 是 weekly engine 主决策点
- **session**：`bias_direction` + `session`（必须 = input.session_to_analyze） — session_dol / expansion_expectation 是 LLM 自由文本，soft graded
- **intraday**：`bias_direction` + `matched_daily_profile` + `recommended_entry_models`（set match） — recommended_entry_models 直接驱动 setup_engine sort

如 Patrick 认为应该把 `confidence` 加进 critical（而不是 soft range check） / 把 DOL 加进 critical → 走 spec revision。

### 6.2 80% threshold per engine 是否一致

LEAD v0 锁全部 80%（per Patrick 产品锁）。但 spec §14.9 留了 v1 differentiation 路径：weekly 75% / daily 80% / session 80% / intraday 85%（intraday 直接驱动入场更严）。

Patrick 决议：v0 维持全部 80% 是否 ok？如果想分 tier，spec revision 走起。

### 6.3 fixture 数量下限 50 per engine 是否够

LEAD 锁 50（基于 binomial 95% CI 的 trade-off）；但产品 / Patrick 可能希望 100 per engine 增加统计 power。

权衡：
- 50: ground_truth 标注 ~200 fixture 总，Patrick 可亲自 review 大部分；harness 跑 < 5 min per engine
- 100: 标注 ~400 fixture 总，QA agent 主导 + Patrick spot-check；harness 跑 ~10 min per engine（CI budget 紧）

如 Patrick 倾向 100，spec §11.1 / §2.6 调整。

### 6.4 季度复审节奏

LEAD 锁 90 天（season）。但 paper-live 早期可能需要更频繁（如 30 天）；产品稳定后可放宽到半年。

Patrick 决议：v0 锁 90 天 ok 否？

### 6.5 H2 fixture 标注的工作量分担

H2 标注 ≥232 fixture × ground_truth 是 **人工标注密集型**；预计 20-40 小时（QA agent + Patrick 联合）。

LEAD 建议：
- Happy + boundary（≥35 per engine = 140 total）：Patrick 亲自 review
- Edge + failure（≥15 per engine = 60 total）：QA agent 起草 + Patrick spot-check 30%
- Aggregator（≥30 pair）：Patrick 亲自 review（aggregator 是 deterministic，错会立刻显形）

如 Patrick 工作量不允许，可考虑：
1. v0 减到 ≥30 fixture per engine（≥120 total + 30 aggregator）；spec §14.9 加 v0.1 上调 ≥50 路径
2. 引入 dual-review（两个 QA agent 独立标注 + reconcile，Patrick 只 review 不一致条目）；但本 spec §2.5 暂锁 `label_method=manual`

---

## 7. 提交清单（spec PR 含）

```text
docs/m2/bias_backtest_harness_contract.md            (新增, 1462 LOC)
docs/session_breaks/2026-05-06-m2-inn-l5-bias-backtest-harness-spec-handoff.md   (本文)
```

不动：

- 任何 src/ 代码
- 任何其他 spec（cli / notification / scheduler / storage / contracts.md / risk / confluence / pda）—— cross-spec patch 留给 H1 / H2 EXEC PR
- 任何 SOP yaml
- 任何 fixture（H2 EXEC 实施 production fixture）

---

## 8. Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Phase 7 DoD 80% 硬闸 lock since review #5)
- Dispatched by: Main Session Claude
- Target reviewer: Main Session Claude (review the spec → sign off → dispatch INN-EXEC-H1 to `ict-trading-flow` and INN-EXEC-H2 to `ict-qa-replay`)
- Project: M2 / Stream A (Bias QA)
