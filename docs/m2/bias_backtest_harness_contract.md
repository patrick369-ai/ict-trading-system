# M2 Bias Backtest Harness Contract — fixture 治理 + per-engine 80% gate + Narrative integration

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Daily Bias 80% 硬闸源头 = `instructions/Project_Memory_and_Strategy.md` Patrick review #5 / Phase 7 DoD)
- Dispatched by: Main Session Claude
- Issue: `INN-147` `[M2][LEAD][L5] Bias 80% accuracy backtest harness spec — fixture 治理 + per-engine gate + Narrative integration`
- Branch: `agent/ict-architecture-lead/c9ee5f05`
- Source / 强制阅读输入：
  - `docs/m2/bias_layer_contract.md` v0.1 (PR #91 merged at `60e9ae7`)
    §1 不变量 / §2 通用 BiasEngine API / §11 test 策略 / §12 backtest harness 接口预留 / §13 versioning
  - `docs/m2/llm_provider_contract.md` v0.1 §2 / §3 / §6 / §7 — LLM transport / cache / structured `llm.call` log
  - `src/ict_trader/bias_engine/daily.py` 360 LOC — engine 现状基线 + `_parse_response` fail-safe 模式
  - `src/ict_trader/bias_engine/prompts/daily_bias_v0.md` — prompt 模板 baseline
  - `src/ict_trader/adapters/llm/recorded_response.py` — 已有 `RecordedLLMNarrativePrompt` / 拒绝码 taxonomy 模式
  - `tests/fixtures/replay_data/` — 现有 sanitized NQ / MNQ slice fixture 目录
  - `tests/acceptance/test_m1_fake_recorded_llm_narrative_boundary_gate.py` — recorded LLM acceptance 现有模式
  - `docs/m2/m2_charter_draft.md` Candidate-C — 80% 硬闸数字源头 (Patrick 锁)
  - `docs/m2/pda_vectorization_contract.md` §5 / §6 / §8.4 — INN-125 PDA backtest harness regression gate (参考但不复用：bias accuracy 与 PDA equivalence 是不同维度)
  - `instructions/Project_Memory_and_Strategy.md` review #5 + Phase 7 DoD — Daily Bias 80% 硬闸 (原 55% 锁升级到 80%)
  - `instructions/SOUL.md` §⓪ — "narrative is authority for direction" + "stillness is king"
- Investigation baseline: `60e9ae7 M2 INN-143 [LEAD][L4] Bias expansion + Narrative aggregator spec` (本 spec 是 L4 §12 backtest harness 接口预留的实施层 spec)
- Current task time confirmed: 2026-05-06 19:14:57 CST / `2026-05-06T19:14:57+08:00` / `2026-05-06T11:14:57Z`
- Status: Draft v0.1 for `INN-147`. Spec-only; **不**改任何 src/ 代码，**不**改其他 spec，**不**实施真实 LLM regression。`INN-EXEC-H1`（FLOW：harness module + per-engine accuracy + report） + `INN-EXEC-H2`（QA：integration acceptance + 80% gate fixture 落地）由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow` / `ict-qa-replay`。

## Revision history

- v0.1 (2026-05-06 19:14 CST)：初版 spec。锁定 5 件套
  （4 个 per-engine accuracy gate + 1 个 Narrative aggregator integration accuracy gate）；
  锁 fixture 治理（recorded LLM payload + manual ground-truth label 双层，sample size ≥50 per engine + ≥30 aggregator pair）；
  锁 80% 硬闸算法（fixture-count-pass-ratio + 关键字段精确匹配 + 数值字段 5-tick NQ 容差）；
  锁 harness module API（`BiasBacktestRunner` async + `BiasBacktestReport` Pydantic + `BiasBacktestFailureCase` 详情）；
  锁 per-engine "critical fields" 定义（daily = bias_direction + expected_day_type；weekly = bias_direction + matched_weekly_profile + current_price_position；session = bias_direction + session；intraday = bias_direction + matched_daily_profile + recommended_entry_models 集合）；
  锁 regression matrix（prompt revision / LLM model 切换 / SOP yaml 改 / engine_version bump 触发条件）；
  锁 failure semantics（LLM 失败计入分母 + 算 fail，prevent silent skip；fixture 输入缺失 → fixture 自身 bug 视为 blocker）；
  锁 Narrative aggregator integration accuracy（4-engine fixture pair 集合 → aggregator → 验证 conflict resolution 落对优先级 + missing fail-closed 行为对）；
  锁 CI integration（PR check on bias_engine touch + nightly + per-engine perf < 5min）；
  锁 observability（4 个 metric + 4 类 structlog event + audit_log JSONB context）；
  锁 versioning（`harness_version: v0.1` + `fixture_set_version: fixtures-v0.1` + baseline frozen by `engine_version + prompt_hash + sop_yaml_hash` 联合 hash）；
  锁 config（`config/system.yaml bias_backtest` 块；`accuracy_gate_threshold: Decimal("0.8")`，**不允许 EXEC 调**）；
  锁 INN-EXEC 切分（H1 FLOW + H2 QA，依赖 B5 QA 已存在 LLM acceptance fixture）；
  defer：真实 LLM 比对 (v0.1+) / multi-instrument fixture / fixture auto-refresh / LLM cost budget gate / fairness-by-day-of-week stratification (v1)。

---

本文是 M2 narrative quality assurance 层的跨 context contract — 它把 4 个 bias engine（daily / weekly / session / intraday，per `bias_layer_contract.md` §3 / §4 / §5 / §6） + 1 个 Narrative aggregator（per `bias_layer_contract.md` §7）的 "LLM 输出准确率 backtest harness" 形态化为一个可机器执行、可在 CI 中 fail-fast 的 80% 硬闸：每次 prompt 修改 / LLM model 切换 / SOP yaml 业务规则改动 / engine_version bump，都要重跑该 harness；任一 engine 的 fixture pass ratio < 0.8（per-engine 80%）或 aggregator integration accuracy < 0.8（aggregator 80%）→ blocker，PR / merge 拒绝，paper-live 不允许 cut release。

本 spec 不替代 `bias_layer_contract.md`（4 engine + aggregator 的 input / output schema / LLM 调用 / cache / failure semantics 由其锁，本 spec 只 spec backtest harness 自身），不替代 `llm_provider_contract.md`（LLM transport / fake / recorded provider 由其锁，本 spec 只在 §3 声明 backtest 走 recorded provider），不替代 `pda_vectorization_contract.md`（PDA streaming/batch equivalence 是几何 / 状态机层的等价性回归，与本 spec 的"LLM 输出 vs ground-truth 准确率"是不同维度——一个测算法等价，一个测人类 / SOP 决策对齐度）。

Bias backtest harness 是 narrative quality 的"生产基础设施层"。它存在的唯一目的：让 Patrick 在 paper-live 上线前 + 上线中能机械地验证"prompt / model / SOP 改了之后 LLM 输出的方向 / profile / DOL 是否仍然对齐 ground-truth"——不是"听起来对就上线"，而是"通过 80% 硬闸 backtest harness 才允许"。任何修改 harness 算法、80% 数字、fixture 治理流程、critical fields 定义的变更必须先走 CCR；任何修改 fixture 业务标签的变更属于 Patrick 产品域 + QA 联合域，不在本 spec 治理范围；任何在 `config/system.yaml bias_backtest` 块加 fixture 数量 / 调 perf budget / 调 stratification 的变更可在 PR 内更新本 spec 表，不需要 CCR（除 80% threshold 之外）。

---

## 0. Self-question (LEAD 必须先答，per issue 模板)

### 0.1 production-grade?（fixture 怎么治理？真 LLM vs fake LLM？regression baseline 怎么 freeze？）

**LEAD 答**：production-grade，三层治理：

1. **Fixture source of truth**：双层 fixture，1) `recorded_llm.json` = sanitized 真 LLM 输出（去 secret / 去敏感 instrument-specific 价格历史，但保留 LLM 原始 JSON 输出 shape），2) `ground_truth.json` = manual labeled "correct answer"（Patrick 或资深 QA 人工标注；不是 LLM 自评、不是历史 LLM 输出回填）。recorded_llm 是"feed harness 的 LLM 响应模拟"，ground_truth 是"和它比对的标准答案"。两者**严格分开**——recorded_llm 是 transport 模拟（避免每次跑 harness 都打真 LLM 烧钱），ground_truth 是 LEAD / Patrick / QA 联合锁定的人类判读结果。
2. **Real LLM vs fake LLM**：v0 全走 fake / recorded LLM 路径（per `llm_provider_contract.md` 的 `recorded_response` provider；harness 在 LLMClient 注入时强制走该 provider，绝不打真 LLM）。原因：1) 真 LLM 不 deterministic，无法 CI / regression；2) 每次 PR 都打真 LLM 成本不可控；3) LLM 输出 vs ground-truth 比对的"精确性"不依赖 LLM 自身——recorded_llm 模拟"如果 LLM 输出 X，那 X 对不对"。真 LLM regression（v0.1+）走单独 nightly job，与 PR gate 解耦。
3. **Regression baseline freeze**：baseline = `engine_version + prompt_hash + sop_yaml_hash` 联合 hash（详 §11.3）。任一要素改 → baseline drift → harness 强制重跑全 fixture。harness 自身 `harness_version: v0.1` 单独 bump（详 §10）；harness 算法变 → 版本 bump → baseline 重置（避免拿旧 baseline 比新算法）。

### 0.2 加速产品?（paper-live 上线必备 — 没它，新 prompt / LLM model 切换无法验证不退化）

**LEAD 答**：加速且**必备**。理由：

- v0 paper-live 上线前 Patrick 需要"机械地验证"4 engine + aggregator 不退化；没 harness 就只能"凭感觉跑几个 happy path 看看"，这是上 prop firm / live 之前的最大风险点（`instructions/SOUL.md` "stillness is king" — 不能让叙事质量退化静默上线）。
- 没 harness 时，prompt revision / LLM 切换 / SOP yaml 改的影响**不可量化**——v1 可能 prompt 改了让 weekly profile match 准确率从 85% 跌到 65%，但没有人发现，直到 paper-live 出现连亏才意识到。
- 有 harness 时，每个 PR check 自动跑（perf < 5min per engine 是硬约束 §9），任一 engine accuracy < 0.8 → CI red → PR 不能 merge。这把 "narrative quality regression" 从"几周后发现"压到"PR-level 5 分钟内发现"。
- harness 不替代 unit test / property test / integration test（§11 仍存）；它是 narrative producer 层的"行为级别准确率保护"。

### 0.3 终态 vs 偷懒?（v0 锁 80% 硬闸 + 4 engine 各自 baseline + Narrative aggregator integration accuracy；v0.1 留给真实 LLM 比对）

**LEAD 答**：

- **v0 终态**：4 engine × 80% per-engine gate + Narrative aggregator integration × 80% gate + recorded-LLM-only path + critical fields per engine 锁定 + manual ground-truth label。
- **v0 偷懒边界**：1) 不实施真实 LLM regression（v0.1+ defer），2) 不实施 multi-instrument fixture（v0 单 NQ + multi-instrument 走 charter Candidate-D），3) 不实施 fixture auto-refresh（人工 review + Patrick approve，季度复审），4) 不实施 cost budget gate（cost 监控走 Q8 observability），5) 不实施 fairness-by-day-of-week stratification（per-engine 50 fixture 平均覆盖即可，v1 再分层）。
- **v0.1 路径**：在真 LLM 上跑同一 fixture set 的 prompt（用 ground_truth 比对），统计 actual LLM accuracy；与 recorded LLM accuracy 对比，看 recorded fixture 是否仍然代表真 LLM 行为；如 recorded vs real drift > 5 个百分点 → fixture refresh 触发。这条路径走 nightly，不在 PR gate 路径。

### 0.4 我的 spec 是否过度?（80% 数字是产品决策不允许调；fixture 数量 / 维度 / window LEAD 自定 trade-off）

**LEAD 答**：

- **不允许调**：80% threshold（Patrick 产品锁，per Project_Memory_and_Strategy.md review #5 + Phase 7 DoD + M2 charter Candidate-C）。本 spec §11.6 配置项 `accuracy_gate_threshold: Decimal("0.8") locked: true`，EXEC PR 不允许下调。
- **LEAD 自定锁定**：
  - **fixture 数量 per engine**：≥50（happy 20 + boundary 15 + edge 10 + failure 5）。理由：50 是 binomial 95% CI 的合理下界（80% 命中率 ± 11 个百分点 95% CI 下界 ≈ 69%；下限太低则 fixture 太少导致 harness 自身判读不稳）；fixture 上限不锁，让 EXEC / QA 在 v0.1 增加。
  - **aggregator integration fixture pair 数量**：≥30（4-tuple = daily + weekly + session + intraday + ground-truth narrative）。理由：aggregator 是 deterministic 纯函数，准确率主要受 4 engine 输入扰动驱动，30 covering happy / disagreement / fail-closed / DOL stack / regime drift 5 类场景已足够。
  - **critical fields per engine**：见 §4.2；选 LEAD 锁的"对入场决策最关键"的 2-3 字段，其他字段是 soft graded。
  - **CI per-engine perf**：< 5 min（50 fixture × ~5s per recorded LLM dispatch ≈ 4 min，预留 buffer）。
  - **window**：v0 不分 window；v1 / v0.1 引入 day-of-week stratification 后再分。
- **过度风险**：会让 spec / harness 在 v0 阶段就成为 over-engineered DSL（如自动 fixture diff / auto-label review tool / N-way LLM ensemble grading）；本 spec 锁住这些 defer 边界，避免 EXEC 偏离。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **5 件套 backtest harness 模块** —— 实施目录、文件名、API 形态在 §3 / §5 / §6 / §7 锁定：
   - `src/ict_trader/bias_backtest/__init__.py` (新建)
   - `src/ict_trader/bias_backtest/runner.py` (`BiasBacktestRunner` 主类 + `BiasBacktestConfig`)
   - `src/ict_trader/bias_backtest/report.py` (`BiasBacktestReport` / `BiasBacktestFailureCase` / `EngineBacktestSummary`)
   - `src/ict_trader/bias_backtest/comparators.py` (per-field 字段比对算法 — enum / Decimal / list / set / direction)
   - `src/ict_trader/bias_backtest/fixtures.py` (`BiasBacktestFixtureSet` loader + manifest 读写 + version freeze)
   - `src/ict_trader/bias_backtest/aggregator_runner.py` (`AggregatorBacktestRunner` — Narrative integration accuracy)
2. **4 个 per-engine accuracy gate**：daily / weekly / session / intraday 各跑独立 fixture 集合，硬闸 ≥ 0.8。
3. **1 个 Narrative aggregator integration accuracy gate**：4-engine output → aggregator → 比对预期 narrative，硬闸 ≥ 0.8。
4. **Recorded-LLM-only 路径**：harness 在 LLMClient 注入时强制走 `recorded_response` provider（per `llm_provider_contract.md`）；harness 不打真 LLM，CI / nightly 都不打。
5. **Manual ground-truth label**：每个 fixture 有 `ground_truth.json`，由 Patrick / 资深 QA 人工标注（不是 LLM 自评 / 历史输出回填）。
6. **Critical fields 锁**：每个 engine 锁 2-3 个 "critical for trading" 字段（§4.2），critical 字段精确匹配 / 容差匹配是 pass 判定；其他字段是 soft graded（reporting 用，不进 80% gate）。
7. **80% gate 算法**：per-engine pass count / total fixture count ≥ 0.8。aggregator 同。
8. **Failure 计入分母**：LLM call failure / parse failure / engine NEUTRAL fail-safe 都算 1 个 fixture 失败；不允许 silent skip。fixture 输入数据缺失 → fixture 自身 bug，blocker（不属于 accuracy 计算）。
9. **CI integration**：PR check on bias_engine 触碰 / prompt 触碰 / SOP yaml 触碰 / config/system.yaml bias 块触碰 / fixture 集合触碰；nightly full run（含 aggregator）；per-engine perf < 5 min。
10. **Versioning**：`harness_version: v0.1` + `fixture_set_version: fixtures-v0.1`；baseline frozen by `engine_version + prompt_hash + sop_yaml_hash + harness_version + fixture_set_version` 联合 hash（§10.3）。
11. **Observability**：4 个 prom metric + 4 类 structlog event + 4 类 audit_log event_kind（§9）。
12. **Test 矩阵**：harness 自身 unit test + integration acceptance + recorded LLM acceptance + per-engine smoke（§8）。
13. **Config**：`config/system.yaml bias_backtest` 块（§11）；`accuracy_gate_threshold: Decimal("0.8") locked: true` EXEC 不可调。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **真实 LLM regression**：v0 走 recorded-LLM-only；v0.1+ 引入 nightly real-LLM run with same fixture set + drift detection。defer 理由：成本不可控 + LLM 不 deterministic + PR gate 路径不能容忍 LLM latency 30s × 50 fixture = 25min。
2. **Multi-instrument fixture**：v0 单 NQ；多 instrument 走 charter Candidate-D 后 expansion，fixture set 拆 instrument-scoped。
3. **Fixture auto-refresh**：v0 走人工 review + Patrick approve + 季度复审 (§7.5)；v1 引入 LLM-self-grade 比对工具协助 QA fast-path，但**不**自动 commit 新 ground_truth。
4. **LLM cost budget gate**：harness 不监控 cost；cost 监控走 Q8 observability batch（per `llm_provider_contract.md` §7.2）。
5. **Day-of-week / session-of-day stratification**：v0 fixture covering happy / boundary / edge / failure 4 类即可；v1 按 weekday × session × profile 网格化 stratify。
6. **Cross-fixture invariance test (例如 same input 不同 prompt → fixture pass diff)**：不做；harness 是单 prompt × fixture-set 的 absolute accuracy，不做 pairwise 对比。
7. **Aggregator LLM-self-grade**：aggregator 是 deterministic 纯函数（per `bias_layer_contract.md` §1.3.8），不调 LLM，无 grading 必要。
8. **Auto bisect on regression**：CI fail 时不自动定位是哪个 fixture / 哪个字段；harness report 含 detail，但定位由 EXEC / QA 人工。
9. **Backtest harness 与 PDA backtest harness 联动**：本 spec 锁的是"narrative producer 准确率"，与 INN-125 PDA backtest harness（trade-level PnL replay）正交；两者不耦合。
10. **Trade-level PnL impact backtest from bias output**：例如"如果 weekly bias accuracy 从 85% 跌到 75%，paper-live PnL 退化多少？"——这是 trade-level backtest 范畴，由 INN-125 PDA backtest harness + future "bias-driven trade decision sensitivity" 单独 spec 处理，不在本 spec scope。

### 1.3 不变量

1. **Harness 是 narrative quality verifier**：不修改 4 engine / aggregator / LLM transport / 任何 bias 业务规则。它只读 4 engine output + aggregator output + ground_truth label，做比对、统计、报告、CI gate。
2. **Recorded-LLM-only 路径强制**：harness 在 LLMClient 注入时显式 set `provider=recorded_response`；任何 PR 修改 harness 让它打真 LLM 触发 INVALID（spec / contract 守门员拒绝）。
3. **Ground-truth label 是 LEAD / Patrick / QA 联合域**：LLM 不能改 ground_truth；harness 不能 auto-update ground_truth；spec / engine 改了 fixture refresh 也不允许"用新 LLM 输出当新 ground_truth"——这会让 harness 永远命中 100%，丧失意义。
4. **Critical fields 锁定**：本 spec §4.2 表锁 4 engine 的 critical fields 集合；任何修改触发 CCR（baseline drift）。
5. **80% 数字锁定**：Patrick 产品锁，本 spec / EXEC PR / config yaml 不允许下调。任何上调（如升级到 85%）走 spec revision + Patrick approve + 重跑 baseline。
6. **Fail-fast at gate**：per-engine accuracy < 0.8 → harness exit non-zero → CI red → PR 不能 merge。不允许"warning + continue" 路径让 PR 偷过。
7. **Time field 一律 timezone-aware**：harness 内部 `current_ts` / `generated_at` 都是 UTC-aware；fixture 中的 datetime 字段必须是 ISO-8601 + Z 后缀。
8. **No real LLM in CI**：CI 路径绝不打真 LLM；所有 dispatch 经 `recorded_response` provider；任何 dispatch 失败（如 fixture 缺 recorded_llm.json） → fixture 自身 bug + blocker。
9. **No persistence in harness**：harness 不写 PG `audit_log` 实表（v0 只 emit structured log；v0.1+ 引入持久化走 storage CCR + follow-up issue）；不写 Redis（harness 是 batch 跑，不需要跨进程 cache）；harness output 写 stdout + report 文件 (`reports/bias_backtest/...`)。
10. **No detector / market data dependency**：harness fixture 只含 4 engine input + recorded LLM output + ground_truth；不依赖 detector batch graph、不依赖 PDA / market_structure module。这让 harness 可独立跑（CI 不需要 docker PG / Redis）。
11. **Harness 自身 deterministic**：给定 fixture set + recorded LLM payload + ground_truth + harness_version + engine_version + prompt_hash + sop_yaml_hash → 输出 deterministic（pass count / fail cases / accuracy 完全一致）。任一要素变 → baseline drift → harness 拒绝继续。
12. **Secret 永远不进 fixture**：fixture sanitize 前必须 review，不允许 instrument-specific secret 价格 / API key / 内部 prompt revision history 进 fixture。

---

## 2. Fixture 治理（Source of truth）

### 2.1 双层 fixture 设计

每个 fixture 是一个 **三元组**：

```text
tests/fixtures/bias_backtest/<engine>/<scenario>/
  ├── input.json          # 4 engine input 之一（DailyBiasInput / WeeklyBiasInput / SessionBiasInput / IntradayBiasInput）的 model_dump_json()
  ├── recorded_llm.json   # sanitized LLM 原始响应（feed 给 recorded_response provider 模拟"如果 LLM 输出 X"）
  └── ground_truth.json   # 人类标注的"正确答案"（与 engine output schema 同 shape，但只填 critical fields + 关键 soft fields）
```

约束：

- **input.json** 是 engine input Pydantic 的 `model_dump_json(indent=2)`；harness 在调 `engine.run(input_data)` 之前先 `<XxxBiasInput>.model_validate_json(text)` 反序列化；解析失败 → fixture 自身 bug，fixture-level blocker（不进 accuracy 计算，但 CI fail）。
- **recorded_llm.json** 是 LLM 原始字符串（system / user 不需要存，因为 harness 不重跑 prompt 模板；只存 LLM "如果调用，会返回的 raw_text"）。`recorded_response` provider 在 dispatch 时直接返回此 text + 模拟 token usage。schema 详 §2.4。
- **ground_truth.json** 是 LEAD / Patrick / QA 联合标注的"该 input 下，正确的 engine output 应该是什么"；包含 critical fields（必填）+ soft fields（选填，用于 detail report）。schema 详 §2.5。

### 2.2 Storage 路径

```text
tests/fixtures/bias_backtest/
  ├── manifest.json                          # fixture set 总 manifest (§2.3)
  ├── daily/
  │   ├── happy_t1_trend_bullish/            # 1 个 fixture = 1 个目录
  │   │   ├── input.json
  │   │   ├── recorded_llm.json
  │   │   └── ground_truth.json
  │   ├── happy_t2_trend_bearish/
  │   ├── boundary_neutral_below_threshold/
  │   ├── edge_news_day_caution/
  │   ├── failure_llm_parse_error/
  │   └── ... (≥50 个)
  ├── weekly/
  │   ├── happy_profile_vii_consolidation_midweek_rally/
  │   ├── boundary_unknown_profile_low_confidence/
  │   ├── ... (≥50 个)
  ├── session/
  │   ├── happy_ny_am_bullish_continuation/
  │   ├── ... (≥50 个)
  ├── intraday/
  │   ├── happy_lr_ny_cont_bullish/
  │   ├── ... (≥50 个)
  └── aggregator/
      ├── happy_4engine_aligned_bullish/     # aggregator fixture: 4 engine output + ground-truth narrative
      │   ├── daily_output.json
      │   ├── weekly_output.json
      │   ├── session_output.json
      │   ├── intraday_output.json
      │   └── ground_truth_narrative.json
      ├── disagreement_weekly_bearish_intraday_bullish/
      ├── fail_closed_missing_required_intraday/
      ├── ... (≥30 个)
```

约束：

- 目录名 = scenario id，规则 `[a-z][a-z0-9_]{1,63}`；命名要可读（happy / boundary / edge / failure 前缀 + scenario 描述）。
- 每个 engine ≥ 50 fixture（详 §2.6 stratification）；aggregator ≥ 30 fixture pair。
- 与现有 `tests/fixtures/llm_recorded/bias/<engine>_<scenario>.json`（per `bias_layer_contract.md` §8.4）**不**复用：那是 engine unit acceptance（验证 engine 自身解析 + fail-safe），本 spec 是 backtest harness（验证 LLM 输出 vs ground-truth）。两套各自 owner（engine PR / harness PR），但 harness fixture 可以**派生于** acceptance fixture（手动 copy + 加 ground_truth.json）。
- fixture 不能与 production prompt 同目录（`src/ict_trader/bias_engine/prompts/` 是 prompt，`tests/fixtures/bias_backtest/` 是 fixture，严格分离）。

### 2.3 Manifest 总览

`tests/fixtures/bias_backtest/manifest.json`：

```json
{
  "schema_version": "m2.bias_backtest_manifest.v1",
  "fixture_set_version": "fixtures-v0.1",
  "frozen_at": "2026-05-15T00:00:00Z",
  "engines": {
    "daily": {
      "engine_version_at_freeze": "v0.1",
      "prompt_hash_at_freeze": "sha256:...",
      "sop_yaml_hash_at_freeze": "sha256:...",
      "fixture_count": 52,
      "stratification": {
        "happy": 22,
        "boundary": 16,
        "edge": 10,
        "failure": 4
      },
      "fixtures": [
        "happy_t1_trend_bullish",
        "happy_t2_trend_bearish",
        "..."
      ]
    },
    "weekly": { ... },
    "session": { ... },
    "intraday": { ... }
  },
  "aggregator": {
    "fixture_count": 32,
    "stratification": {
      "happy_aligned": 12,
      "disagreement": 8,
      "fail_closed": 6,
      "dol_stack": 4,
      "regime_drift": 2
    },
    "fixtures": [...]
  },
  "harness_version": "v0.1",
  "ground_truth_review_log": [
    {
      "ts": "2026-05-15T00:00:00Z",
      "reviewer": "Patrick",
      "scope": "initial_freeze",
      "fixture_count_reviewed": 232
    }
  ]
}
```

约束：

- manifest 是 fixture set 的"准入凭证"——`harness_version` / `fixture_set_version` 与 manifest 不一致 → harness exit non-zero（refuse 跑 stale fixture）。
- `prompt_hash_at_freeze` / `sop_yaml_hash_at_freeze` 是 fixture freeze 时刻的 sha256(file)；harness 在跑之前重算当前文件 hash 与 manifest 比对，drift → 强制 review trigger（详 §10.3）。
- `frozen_at` 是 manifest 写入时刻；季度复审（§7.5）触发新 freeze 事件，写新 manifest version。
- fixture file 的实际 sha256 不进 manifest（避免 manifest 维护负担）；通过 fixture_set_version + git commit hash 隐式 freeze。

### 2.4 `recorded_llm.json` schema

```json
{
  "schema_version": "m2.bias_backtest_recorded_llm.v1",
  "engine": "daily",
  "scenario": "happy_t1_trend_bullish",
  "model_tier_at_record": "daily_bias",
  "tier_short_at_record": "sonnet",
  "provider_at_record": "deepseek",
  "model_at_record": "deepseek-chat",
  "recorded_at": "2026-05-10T12:34:00Z",
  "recorded_by": "QA-Patrick",
  "raw_text": "{\n  \"bias_direction\": \"BULLISH\",\n  \"confidence\": 0.78,\n  ...\n}",
  "input_tokens_at_record": 1820,
  "output_tokens_at_record": 410,
  "sanitization_notes": [
    "Removed instrument-specific PnL history from narrative_reason",
    "Replaced API key references"
  ]
}
```

约束：

- `raw_text` 必须是 LLM 原始字符串（即使含 ```json fence / 多余 prose；harness 走 engine `_parse_response` 同款 robust JSON extraction，不在 fixture 层做 cleaning）。
- `model_tier_at_record` 必须 ∈ `{daily_bias, weekly_bias, session_bias, intraday_bias}`（与 engine 锁定）。
- `recorded_at` 是 fixture sanitization + manual review 完成时刻，不是 LLM 实际生成时刻（避免 leak 内部 timing）。
- `recorded_by` 是 QA reviewer 标识（人 / agent）；ground_truth review log 关联此字段（§7.6）。
- `sanitization_notes` 必填（即使空）；空表示"无敏感字段需要清理"，QA review 必须 explicit acknowledge。

### 2.5 `ground_truth.json` schema

```json
{
  "schema_version": "m2.bias_backtest_ground_truth.v1",
  "engine": "daily",
  "scenario": "happy_t1_trend_bullish",
  "labeled_at": "2026-05-12T09:00:00Z",
  "labeled_by": "Patrick",
  "label_method": "manual",
  "critical_fields": {
    "bias_direction": "BULLISH",
    "expected_day_type": "T1_TREND_BULLISH"
  },
  "soft_fields": {
    "confidence_min": 0.6,
    "confidence_max": 0.85,
    "draw_on_liquidity_target": "18250.00",
    "draw_on_liquidity_target_tolerance_ticks": 5,
    "narrative_reason_must_mention": ["PDH", "weekly bullish", "MSS"],
    "narrative_reason_must_not_mention": ["BEARISH bias", "today fail"]
  },
  "rationale": "Mon Tue continuation; weekly profile VII midweek rally; daily trend bullish per OLHC structure with PDH 18120 swept, target PWH 18250. confidence range reflects 'good but not perfect' — FOMC Wed cap.",
  "expected_failure_kind": null
}
```

约束：

- `label_method` ∈ `{manual, derived_from_recorded_pass, dual_review}`；v0 仅允许 `manual`（Patrick / 资深 QA 直接标注）；`derived_from_recorded_pass`（用过去 ≥ 3 次 recorded LLM 输出收敛值作为 ground_truth）defer 到 v1；`dual_review`（双 reviewer 独立标注 + reconcile）defer 到 v0.1+。
- `critical_fields` 是必填 dict；key 必须是 §4.2 锁定的 critical field 集合的子集；缺 critical field → fixture 自身 bug + blocker。
- `soft_fields` 选填；提供时 harness reporting 走 detail；不影响 80% gate。
- `rationale` 是 reviewer 人工写的"为什么这是正确答案"；harness 不消费此字段，但 `BiasBacktestFailureCase.rationale_at_failure` 会回显（详 §6.4）让 PR review 看 ground-truth 的依据。
- `expected_failure_kind`：当 fixture 是 failure scenario（如 "LLM_returns_malformed_JSON" / "LLM_chain_exhausted"），ground_truth 可标 `expected_failure_kind: "parse_error" / "llm_chain_exhausted"`；engine return NEUTRAL 时 harness 走 §4.3 special-case pass logic（详 §4.3）。

### 2.6 Stratification（per-engine fixture mix）

每个 engine 的 ≥50 fixture 按以下分布锁（v0 默认；EXEC PR 可在不破坏 ratio 前提下增量加 fixture）：

| 类型 | daily | weekly | session | intraday | 描述 |
| --- | ---:| ---:| ---:| ---:| --- |
| happy | ≥20 | ≥20 | ≥20 | ≥20 | 标准 input → 标准 output；critical fields 全 match |
| boundary | ≥15 | ≥15 | ≥15 | ≥15 | confidence 在 threshold 边界 / profile 在 UNKNOWN 边界 / 多个 enum 候选 |
| edge | ≥10 | ≥10 | ≥10 | ≥10 | news day / holiday / DST 切换 / weekend / monthly_bias=None / weekly_bias=None |
| failure | ≥5 | ≥5 | ≥5 | ≥5 | LLM returns malformed / LLM chain exhausted / engine fail-safe to NEUTRAL；ground_truth 标 `expected_failure_kind` |

约束：

- happy ≥ 0.4 × total（避免 fixture set 全 negative scenario）。
- failure ≥ 5 per engine（保证 fail-safe path 也被验证）。
- aggregator stratification 见 §8.2。
- 每次 fixture 增加 / 删除 → manifest version bump；季度复审重新 freeze（§7.5）。

### 2.7 Sanitization rules

QA reviewer 在 freeze 一个 fixture 之前必须确保：

1. **No real-world instrument-specific PnL / position history** in `narrative_reason` / `expansion_expectation` etc.（recorded LLM 可能含 "本周已盈利 $1234" 之类 leak，必须移除）。
2. **No API key / secret / internal prompt revision id** in raw_text。
3. **No real client / firm / instrument routing detail**（如 "via Tradovate AMP route" 等）。
4. **No future-dated event** that would leak v1 plan（如 LLM 提到"下周新 prompt v0.2 后..."）。
5. **Sanitization_notes 必填**（即使无修改也写"no_modification_required"）。

---

## 3. LLM Provider 在 harness 路径的注入

### 3.1 强制 recorded_response provider

harness 在构造 LLMClient 时**强制注入** `recorded_response` provider（per `llm_provider_contract.md` §3 registry 已存）；不允许 fallback 到真 LLM provider。

```python
# src/ict_trader/bias_backtest/runner.py 内部
def _build_llm_client_for_fixture(
    fixture: BiasBacktestFixture,
) -> LLMClient:
    """Construct an LLMClient that ONLY returns the fixture's recorded_llm payload."""

    recorded_provider = RecordedResponseProvider(
        raw_text=fixture.recorded_llm.raw_text,
        model_tier=fixture.recorded_llm.model_tier_at_record,
        provider_label=fixture.recorded_llm.provider_at_record,
        model=fixture.recorded_llm.model_at_record,
        input_tokens=fixture.recorded_llm.input_tokens_at_record,
        output_tokens=fixture.recorded_llm.output_tokens_at_record,
    )
    return LLMClient(
        config=LLMConfig(
            providers=LLMProviderConfig(
                primary="recorded_response",
                fallback_chain=[],   # ★ 强制空 chain，dispatch fail 触发 LLMClientError
            ),
            caching=LLMCachingConfig(enabled=False),  # ★ 禁用 cache，fixture 唯一来源
        ),
        providers=[("recorded_response", recorded_provider)],
        cache=None,
    )
```

约束：

- `RecordedResponseProvider` 是 harness-private 的 `_ProviderCallable` 实现（per `llm_provider_contract.md` §2 Protocol 锁定 shape）；它返回 `LLMResponse(text=raw_text, provider="recorded_response", ...)`。
- `caching=False`：harness 路径不走 Redis cache（每次 fixture 都"打"一次 transport，确保 engine `_parse_response` 路径完整跑过）。
- `fallback_chain=[]`：harness 不允许有 fallback；recorded provider 失败（fixture 自身 bug）即 fixture-level blocker。

### 3.2 Harness 与 `bias_layer_contract.md` §8.4 acceptance fixture 的关系

`bias_layer_contract.md` §8.4 已锁 `tests/fixtures/llm_recorded/bias/<engine>_<scenario>.json`（acceptance fixture）；本 spec 锁 `tests/fixtures/bias_backtest/<engine>/<scenario>/`（backtest fixture）。

| 维度 | acceptance (§8.4) | backtest (本 spec) |
| --- | --- | --- |
| 验证目标 | engine 自身解析 + fail-safe 路径正确 | LLM 输出 vs ground-truth 准确率 |
| Fixture shape | 单 JSON | 三元组目录 |
| 是否含 ground_truth | 否（隐式 in test code） | 是（独立 ground_truth.json） |
| 数量 | 3 per engine（happy / low-conf / parse-error） | ≥50 per engine |
| 跑频率 | unit test 每次 | PR check on bias_engine touch + nightly |
| 80% gate | N/A | per-engine ≥ 0.8 |
| 维护 owner | engine PR (B1/B2/B3 EXEC) | harness PR (H1/H2 EXEC) |

约束：

- harness fixture 可以**派生于** acceptance fixture（QA 在 H2 实施时可手动 copy 3 个 acceptance fixture 到 backtest set 当起点）；但派生后两套独立 evolve。
- acceptance fixture 任何变化 → 不强制传染到 backtest fixture（backtest 有自己的季度复审节奏）；但 H2 EXEC review 时应 cross-check 一致性。

### 3.3 与 `recorded_response.py` 现有模块的关系

`src/ict_trader/adapters/llm/recorded_response.py` 已存在（M1 era），但它是 **`RecordedLLMNarrativePrompt` envelope** —— 走 narrative-level 的 `ProfileNarrativeInput` 边界 + 拒绝码 taxonomy；它**不是**当前要的"LLM transport-level recorded response provider"。

LEAD 决策：

- **不复用** 现有 `recorded_response.py` 模块——它是 narrative 域的 boundary validator，不是 transport 层 provider。
- **新建** `src/ict_trader/bias_backtest/_recorded_provider.py`（H1 EXEC 写域），实现 `_ProviderCallable` Protocol 直接返回 fixture raw_text。
- 命名差异：现有 `recorded_response.py` 用的是 narrative envelope；harness 用的是 transport envelope。两者不冲突；前者继续 serve M1 narrative path，后者 serve harness。
- 未来如 `llm_provider_contract.md` 引入 `recorded_response` 作为正式 provider name registry entry（§3），harness 切换到正式 provider；本 spec §3.1 已用 `provider_label="recorded_response"`，前向兼容。

---

## 4. Per-engine accuracy 度量定义

### 4.1 总公式

per-engine accuracy 定义：

```text
engine_accuracy = (count of fixtures where output matches ground_truth on ALL critical_fields)
                / (total fixture count)
```

约束：

- 分子：所有 critical field 全部 match（详 §4.2 / §4.3 / §4.4）。
- 分母：fixture 总数（含 LLM 失败 fixture，per §1.3.6 not-silent-skip 不变量；含 expected_failure fixture 走 §4.3 special pass logic）。
- accuracy 是 `Decimal`（不是 float），防止 float 累加误差导致 0.7999... vs 0.8 比较失败；harness 算 ratio 时用 `Decimal(pass_count) / Decimal(total_count)` 然后 `>= Decimal("0.8")`。
- accuracy ≥ 0.8 → engine pass；< 0.8 → engine fail；harness exit non-zero。

### 4.2 Critical fields per engine

LEAD 锁定。这些字段被选为 critical 的标准：1) 直接驱动入场决策（direction / profile / DOL）；2) 错了即让 paper-trade 进错方向 / 错 profile / 错 SL/TP。

| Engine | Critical fields | 比对方式 |
| --- | --- | --- |
| daily | `bias_direction` | strict enum match |
|  | `expected_day_type` | strict enum match (T1..T8 + UNKNOWN) |
| weekly | `bias_direction` | strict enum match |
|  | `matched_weekly_profile` | strict enum match (12 profile + UNKNOWN) |
|  | `current_price_position` | strict enum match (5 position) |
| session | `bias_direction` | strict enum match |
|  | `session` | strict enum match (must equal input.session_to_analyze) |
| intraday | `bias_direction` | strict enum match |
|  | `matched_daily_profile` | strict enum match (3 profile + NO_MATCH) |
|  | `recommended_entry_models` | set match (per §4.4) |

约束：

- 每个 engine 2-3 个 critical fields，平衡 sensitivity（fewer fields = harness 漏抓 regression）vs noise（more fields = ground_truth 标注负担太大）。
- 所有 critical field 必须 strict match 才算 pass；任一 mismatch → fail（不允许 partial credit）。
- Soft fields（`confidence` / `narrative_reason` / `draw_on_liquidity_target` / `key_levels` / `caution_days` / `expansion_expectation` / `expected_ny_am_behavior` 等）不进 80% gate，但进 detail report（§6.4）。

### 4.3 Expected failure scenarios

当 ground_truth `expected_failure_kind` 非 null（fixture 是 failure scenario），harness 走 special pass logic：

```python
def evaluate_fixture(
    engine_output: BaseModel,
    ground_truth: GroundTruth,
) -> FixtureResult:
    if ground_truth.expected_failure_kind is not None:
        # Failure scenario: pass iff engine_output is the expected fail-safe NEUTRAL output
        if engine_output.bias_direction != BiasDirection.NEUTRAL:
            return FixtureResult.FAIL  # engine claimed direction on broken LLM, dangerous
        if not _has_warning_matching(engine_output, ground_truth.expected_failure_kind):
            return FixtureResult.FAIL  # engine NEUTRAL but didn't tag the right warning
        return FixtureResult.PASS
    # Happy path: all critical fields must match
    for field_name, expected in ground_truth.critical_fields.items():
        actual = getattr(engine_output, field_name)
        if not _critical_field_match(field_name, actual, expected):
            return FixtureResult.FAIL
    return FixtureResult.PASS
```

约束：

- expected failure fixture 走"engine 必须 NEUTRAL + warning tag 对"的 dual check；任一缺失 → fail。
- expected failure fixture 强迫 harness 验证 fail-safe 路径完整跑通（不让 engine 静默忽略 LLM 错误）。

### 4.4 字段比对算法（per-field）

`comparators.py` (H1 EXEC 写域) 实现以下：

| field type | 比对算法 | rationale |
| --- | --- | --- |
| `BiasDirection` enum | `actual == expected` strict | direction 错 = paper-trade 反向，零容差 |
| `ExpectedDayType` / `WeeklyProfileID` / `MatchedDailyProfile` / `WeekdayProfile` / `WeeklyPricePosition` enum | `actual == expected` strict | profile 选错 = entry model 选错 |
| `SessionEnum` | `actual == expected` strict + 必须 = input.session_to_analyze | session engine 不允许跨 session hallucinate |
| `Decimal` (price) | `abs(actual - expected) <= tolerance_ticks * tick_size` | NQ tick = 0.25；default tolerance = 5 ticks = 1.25 points；可在 ground_truth.soft_fields 调 |
| `list[Decimal]` (key_levels) | sorted set match within tolerance | order doesn't matter；每个 expected 必须有 ≥1 actual within tolerance |
| `list[str]` (recommended_entry_models / caution_days / expected_macro_windows) | set match (case-sensitive) | order doesn't matter；strict element equality |
| `bool` | `actual == expected` | weekly_profile_alignment etc. |
| `confidence` (float 0-1) | `confidence_min <= actual <= confidence_max` | range check from soft_fields；default min=0.0 max=1.0 (i.e. "any" if not specified) |
| `narrative_reason` (str) | substring containment list (must_mention / must_not_mention) | soft only；not in critical fields; reporting-level |

约束：

- `_critical_field_match` 调度按 field name → comparator function 表驱动，避免 if/else 链式蔓延。
- 所有 comparator 是 pure function；输入一致 → 输出一致。
- comparator 函数自身也走 unit test（§8.1）。

### 4.5 "80% 硬闸" 算法的产品决策依据

LEAD 选择"fixture-count-pass-ratio"（不是"字段维度加权"或"distance-based score"）的理由：

1. **可读性**：50 fixture 中 40 pass / 10 fail 是产品 / Patrick 能 5 秒理解的指标；字段加权 / distance score 引入"为什么这个 score 0.78 而不是 0.81"的解释成本。
2. **Threshold 稳定性**：ratio 在 fixture 数量增加时仍稳定（80% of 50 = 40，80% of 60 = 48）；distance-based score 在新增 fixture 时 baseline 容易漂移。
3. **CI 失败定位**：fail count 直接对应 fail fixture id 列表；EXEC / QA 修复路径清晰。
4. **与 PDA equivalence harness 的差异**：PDA harness（INN-125）走 strict equality（任一 detector 任一 fixture 任一字段不一致即 fail），因为它测的是 "几何 / 状态机算法等价性"；本 harness 是"LLM 输出 vs 人类判读对齐度"，天然有不确定性，硬闸不能 100%。80% 是 "good enough for paper-live + tolerable for prompt 微调引入的小波动" 的 trade-off 平衡点。

### 4.6 Per-engine accuracy report shape

```python
class EngineBacktestSummary(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    engine_name: str
    engine_version: str
    fixture_count: int
    pass_count: int
    fail_count: int
    expected_failure_pass_count: int      # of which were expected_failure scenarios that passed
    accuracy: Decimal                     # pass_count / fixture_count
    accuracy_gate_threshold: Decimal      # locked 0.8
    accuracy_gate_passed: bool            # accuracy >= threshold
    per_field_breakdown: dict[str, FieldBreakdown]
    failure_cases: list[BiasBacktestFailureCase]
    elapsed_seconds: Decimal
```

`FieldBreakdown` 含 `field_name` / `match_count` / `mismatch_count` / `mismatch_examples` (≤3 sample fixture id) — 用于 PR review 看"哪个字段最不准"。

---

## 5. Harness 模块 API

### 5.1 `BiasBacktestRunner`

```python
# src/ict_trader/bias_backtest/runner.py
from collections.abc import Sequence
from datetime import datetime
from decimal import Decimal
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field

from ..bias_engine._base import BiasEngine
from .fixtures import BiasBacktestFixture, BiasBacktestFixtureSet
from .report import BiasBacktestReport, EngineBacktestSummary


class BiasBacktestConfig(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    accuracy_gate_threshold: Decimal = Decimal("0.8")
    fixture_set_path: Path
    engines_to_run: list[str] = Field(default_factory=lambda: ["daily", "weekly", "session", "intraday"])
    perf_budget_seconds_per_engine: int = 300
    fail_fast: bool = False                  # if True, stop on first engine fail


class BiasBacktestRunner:
    """Async backtest runner for per-engine accuracy gate.

    Pipeline:
        1. Load BiasBacktestFixtureSet from config.fixture_set_path.
        2. For each engine in engines_to_run:
           a. For each fixture in engine's fixture set:
              i.   Build LLMClient with recorded_response provider (per §3.1).
              ii.  Construct engine instance with that LLMClient.
              iii. Run engine.run(input) -> output.
              iv.  Compare output vs ground_truth.critical_fields (§4.3 / §4.4).
              v.   Record FixtureResult.
           b. Aggregate per-engine summary; check accuracy >= threshold.
        3. Return BiasBacktestReport.
    """

    harness_version: str = "v0.1"

    def __init__(self, *, config: BiasBacktestConfig) -> None:
        self._config = config

    async def run(
        self,
        engine_factory: Callable[[str, LLMClient], BiasEngine],
    ) -> BiasBacktestReport:
        """Run the harness end-to-end.

        Args:
            engine_factory: function that, given (engine_name, llm_client), returns
                a fresh BiasEngine instance. Caller injects this so harness doesn't
                hard-code engine class names — supports v0.1+ engine swap.

        Returns:
            BiasBacktestReport with per-engine summaries + overall gate result.
        """
        ...
```

约束：

- async (每个 fixture 跑 engine.run 是 async)；harness 可在 fixture 集内 await sequentially（per-engine 5 min budget = 50 fixture × 6s 串行 OK；不需要并发）。
- `engine_factory` 是 caller injected — 让 harness 不依赖 engine 具体类（engine_name="daily" → caller 返回 `DailyBiasEngine(llm_client=...)`）。
- `BiasBacktestConfig.fail_fast=True` 让 CI 在第一个 engine fail 时立刻 exit（节省 time）；nightly 跑用 fail_fast=False 拿完整 detail。

### 5.2 `BiasBacktestReport`

```python
# src/ict_trader/bias_backtest/report.py


class BiasBacktestFailureCase(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    fixture_id: str                       # e.g. "daily/happy_t1_trend_bullish"
    engine: str
    failure_kind: str                     # "field_mismatch" / "expected_failure_not_neutral" /
                                          # "expected_failure_missing_warning" / "fixture_input_invalid"
    mismatched_fields: list[FieldMismatch]
    rationale_at_failure: str             # echoed from ground_truth.rationale
    engine_output_snapshot: dict          # engine output as dict (omit narrative_reason if > 500 chars)
    ground_truth_snapshot: dict           # ground_truth as dict


class FieldMismatch(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str
    expected: str | int | float | list | dict | None
    actual: str | int | float | list | dict | None
    comparator_kind: str                  # "enum_strict" / "decimal_tolerance" / "set_match" / etc.


class FieldBreakdown(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    field_name: str
    match_count: int
    mismatch_count: int
    mismatch_examples: list[str] = Field(max_length=3)   # fixture_ids


class BiasBacktestReport(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True, validate_assignment=True)

    harness_version: str = "v0.1"
    fixture_set_version: str
    started_at: datetime
    finished_at: datetime
    engines: dict[str, EngineBacktestSummary]
    aggregator: AggregatorBacktestSummary | None = None
    overall_pass: bool                    # all engines pass + aggregator pass (if run)
    blocker_fixtures: list[str] = Field(default_factory=list)  # fixture-level blocker (input/recorded malformed)
```

约束：

- `BiasBacktestReport` 是 frozen Pydantic；harness 写到 stdout (JSON) + 写到 `reports/bias_backtest/<timestamp>/report.json`。
- `BiasBacktestFailureCase.engine_output_snapshot` / `ground_truth_snapshot` 长度合理（narrative_reason 字段 truncate 到 500 字 + `[truncated]` marker），避免 report 文件过大。
- `blocker_fixtures` 与 `failure_cases` 区分：blocker 是"fixture 自身坏"，failure 是"engine output 不对"；前者 0 容忍（必修），后者按 80% gate 容忍。

### 5.3 CLI 入口

H1 EXEC 同 PR 落 cli `ict-trader bias-backtest` subcommand（与 cli_layer_contract.md §3 cli structure 对齐；本 spec §13.6 cross-flag）：

```text
ict-trader bias-backtest run [--engine daily,weekly,session,intraday,aggregator] [--fixture-set-path PATH] [--fail-fast] [--report-out PATH]
ict-trader bias-backtest report show <report-path>
ict-trader bias-backtest fixture validate <fixture-set-path>   # 走 §2.3 manifest validation
```

约束：

- `bias-backtest run` exit code = 0 if `report.overall_pass`，else 1。
- `--engine aggregator` 走 §6 aggregator runner；可与其他 engine 并列。
- `--fail-fast` 默认 false；CI script 显式设 true 加速 fail-fast。

---

## 6. Narrative Aggregator integration accuracy

### 6.1 范围

aggregator 是 deterministic 纯函数（per `bias_layer_contract.md` §1.3.8 + §7.3）；它的"准确率"测的是：

1. **Conflict resolution 落对优先级**（intraday > session > daily > weekly per §7.4.1）
2. **Missing required → fail-closed return None**（per §7.5）
3. **DOL hierarchy 排序稳定**（HTF→LTF）
4. **MarketRegime 推导对**（per §7.4.8 / 9 case 表）
5. **Daily profile mapping 对**（per §6.5 8 case 表）
6. **Confidence aggregation 在合理区间**（geometric mean + cap，per §7.4.3）

### 6.2 aggregator fixture pair shape

每个 aggregator fixture 是一个 5-tuple：

```text
tests/fixtures/bias_backtest/aggregator/<scenario>/
  ├── daily_output.json       # DailyBiasOutput.model_dump_json()
  ├── weekly_output.json      # WeeklyBiasOutput.model_dump_json()
  ├── session_output.json     # SessionBiasOutput.model_dump_json()
  ├── intraday_output.json    # IntradayBiasOutput.model_dump_json()
  └── ground_truth_narrative.json
```

`ground_truth_narrative.json` schema：

```json
{
  "schema_version": "m2.bias_backtest_aggregator_ground_truth.v1",
  "scenario": "happy_4engine_aligned_bullish",
  "labeled_at": "2026-05-12T09:00:00Z",
  "labeled_by": "Patrick",
  "expected_outcome": "narrative",       // "narrative" | "fail_closed"
  "current_ts": "2026-05-06T12:00:00Z",
  "snapshot_id": "uuid...",
  "instrument": "NQ",
  "critical_fields": {
    "directional_bias": "BULLISH",
    "weekly_profile": "VII_CONSOLIDATION_MIDWEEK_RALLY",
    "daily_profile": "T1_TREND_BULLISH_OLHC",
    "market_regime": "TRENDING",
    "session_state.session": "NY_AM",
    "session_state.permission": "ALLOWED"
  },
  "soft_fields": {
    "confidence_min": 0.55,
    "confidence_max": 0.75,
    "draw_on_liquidity": "18250.00",
    "draw_on_liquidity_tolerance_ticks": 5,
    "dol_hierarchy_order": ["weekly", "daily", "session", "intraday"],
    "aggregator_warnings_must_contain": [],
    "aggregator_warnings_must_not_contain": []
  },
  "rationale": "All 4 engines aligned BULLISH; intraday LR_NY_CONT + weekly profile VII; expected narrative TRENDING toward 18250 with confidence ~0.69."
}
```

约束：

- `expected_outcome="fail_closed"` 时 critical_fields 锁 `{"narrative": "None"}` （sentinel；harness 校验 aggregator return None）；soft_fields 标 `aggregator_event_emitted: "narrative.fail_closed"`（详 §6.4）。
- `dol_hierarchy_order`（soft）锁定预期 DOLEntry 排序，便于 reporting；不进 critical gate。
- aggregator integration 80% gate 算法同 §4.1（pass count / total）。

### 6.3 `AggregatorBacktestRunner`

```python
class AggregatorBacktestRunner:
    def __init__(self, *, config: BiasBacktestConfig) -> None:
        self._config = config

    def run(
        self,
        fixture_set: BiasBacktestFixtureSet,
        aggregator: NarrativeAggregator,
    ) -> AggregatorBacktestSummary:
        """Sync runner (aggregator is sync pure function; no LLM)."""
        ...
```

约束：

- sync (aggregator is sync per `bias_layer_contract.md` §1.3.8)。
- 同样走 80% gate (`accuracy_gate_threshold` 共享；不允许 aggregator 单独有阈值)。
- per-fixture 比对走与 §4.4 同款 comparator（reuse `comparators.py`）。

### 6.4 Aggregator critical fields 锁

LEAD 锁定：

| Critical field | 比对方式 | 选择理由 |
| --- | --- | --- |
| `directional_bias` | enum strict | 决定 paper-trade 方向 |
| `weekly_profile` | enum strict | 决定 weekly profile 选 entry |
| `daily_profile` | enum strict | 决定 entry model 选 |
| `market_regime` | enum strict | 决定是否进入 NO_TRADE 兜底 |
| `session_state.session` | enum strict | 决定当前 session 上下文 |
| `session_state.permission` | enum strict | 决定本 session 是否允许 trade |

约束：

- `expected_outcome="fail_closed"` 时这些字段不参与（aggregator return None，无字段可比）；改为校验 `aggregator return None` 自身。
- `directional_bias` 错 = paper-trade 反向 = 资金风险，硬闸 critical。
- `confidence` 在 soft fields（range check）；不进 critical（aggregator 公式 deterministic，confidence 是 derived，主要看 chosen direction 是否对）。

---

## 7. Regression matrix（何时触发 harness 重跑）

### 7.1 Trigger 集合

任一以下变化触发 harness 重跑：

| Change | 触发范围 | 触发位置 |
| --- | --- | --- |
| Prompt revision (`bias_engine/prompts/<engine>_v*.md` 文件 hash 变) | 该 engine 全 fixture 集 | PR check on path |
| LLM model 切换 (`config/llm.yaml providers.primary` / `tier_short → model id` mapping) | 全 4 engine | PR check on path |
| SOP yaml 业务规则改 (`knowledge/sops/bias/<engine>.yaml`) | 该 engine 全 fixture 集 | PR check on path |
| `engine_version` bump (per `bias_layer_contract.md` §13.3) | 该 engine 全 fixture 集 + baseline frozen 重置 | PR check + manual fixture review trigger |
| Aggregator 优先级 / 公式改 (`bias.aggregator.priority_order` / `confidence_aggregation_method`) | aggregator 全 fixture 集 | PR check |
| `MarketNarrative` schema 改 (per CCR `contracts.md` §5.1) | aggregator 全 fixture 集 + ground_truth refresh 触发 | PR check + Patrick approve |
| Harness 算法改 (`comparators.py` / critical fields 集合) | 全 5 件套 + baseline 重置 + manifest version bump | PR check + spec revision |
| Fixture set 改 (新增 / 删除 / sanitize 重做) | 受影响 fixture | PR check on path |

### 7.2 PR check 路径触发

CI 配置（与 cli / scheduler spec 对齐 §13.6）：

```yaml
# .github/workflows/bias_backtest.yml (scaffolded by H1 EXEC; cross-flag CI ops)
on:
  pull_request:
    paths:
      - 'src/ict_trader/bias_engine/**'
      - 'src/ict_trader/narrative/**'
      - 'src/ict_trader/bias_backtest/**'
      - 'config/llm.yaml'
      - 'config/system.yaml'
      - 'knowledge/sops/bias/**'
      - 'tests/fixtures/bias_backtest/**'
  schedule:
    - cron: '0 2 * * *'   # nightly 02:00 UTC

jobs:
  bias_backtest:
    runs-on: ubuntu-latest
    timeout-minutes: 30
    steps:
      - uses: actions/checkout@v4
      - run: |
          poetry install --with dev
          poetry run python -m ict_trader.bias_backtest \
            --engine daily,weekly,session,intraday,aggregator \
            --fail-fast \
            --report-out reports/bias_backtest/$(date -u +%Y%m%dT%H%M%S)/report.json
```

约束：

- `--fail-fast` 在 PR check 路径开（节省 CI time）；nightly 跑不开（拿完整 detail）。
- timeout 30 min（per engine 5 min × 5 engine = 25 min + buffer）。
- CI 路径不接 docker PG / Redis（per §1.3.10 no-detector-dependency 不变量）。

### 7.3 Engine version bump 时的 baseline 重置

当 `engine_version` bump（v0.1 → v0.2 prompt 微调 / v0.1 → v1.0 schema 改）：

1. EXEC PR 在同 PR 中 update fixture set（必要时）+ ground_truth + manifest（写新 freeze event）。
2. harness 在 baseline freeze 文件检测到 engine_version drift → 强制 manual review trigger（spec / contract 守门员审 PR）。
3. 不允许"version bump + harness 不重跑"路径（CI 强制门）。
4. 季度复审（§7.5）独立于 version bump，按时间触发。

### 7.4 LLM model 切换时的 fixture 验证

当 `config/llm.yaml` 切 primary 或 tier_short → model id mapping 改（如 `deepseek-chat` → `deepseek-v4-pro`）：

1. EXEC 必须 nightly 跑一次 real-LLM regression（v0.1+ 路径），看真 LLM 在 same fixture input 下输出 vs ground_truth 准确率。
2. 如 real-LLM accuracy < 0.8 → fixture refresh trigger（不是 model approve trigger；可能是 fixture 老旧 ground_truth 已不代表当前生态）。
3. recorded fixture 不需要重 record（recorded fixture 是"假设 LLM 输出 X 时，X 对不对"——与真 LLM 是哪个 model 解耦）。

### 7.5 季度复审

LEAD 锁定每季度（每 90 天）一次 fixture 复审：

1. Patrick / 资深 QA review 全 fixture（≥232 = 50×4 + 32 aggregator）；
2. Sanity check ground_truth 与现有 SOP yaml 一致（如 SOP 改了未触发 fixture refresh，季度复审兜底）；
3. 检查 `expected_failure_kind` 集合是否仍代表当前 engine fail-safe path（engine 改 fail-safe 路径需触发）；
4. 写新 manifest version + new freeze event。

季度复审是 *recommended cadence*（不是 enforced gate）；EXEC PR 不会因为"超过 90 天"被 block，但 nightly run 会 emit `bias_backtest.fixture_set_aged` warning。

### 7.6 Ground-truth review log

每个 fixture 在 manifest 中关联 review log entry（per §2.3 `ground_truth_review_log`）：

```json
{
  "ts": "2026-05-15T00:00:00Z",
  "reviewer": "Patrick",
  "scope": "initial_freeze | quarterly_review | engine_version_bump | sop_change",
  "fixture_count_reviewed": 232,
  "fixture_ids_changed": [],
  "ground_truth_changes": [
    {"fixture_id": "daily/happy_t3_ny_reversal_bullish", "field": "expected_day_type", "old": "T3_NY_REVERSAL_BULLISH", "new": "T1_TREND_BULLISH"}
  ]
}
```

约束：

- review log append-only（不删旧 entry）；季度复审堆积。
- ground_truth 变更必须 explicit log（不允许 silent commit）；harness 在 baseline freeze 文件检测到 ground_truth diff w/o log entry → CI fail。

---

## 8. Worked examples

### 8.1 Happy path — weekly engine 50 fixture / accuracy 0.92 / pass

```text
$ ict-trader bias-backtest run --engine weekly --report-out /tmp/report.json

Loaded fixture set: fixtures-v0.1 (manifest@2026-05-15)
Engine: weekly (v0.1)
  Running 52 fixtures...
  [progress] 52/52 fixtures completed (4 min 18 sec)
  Pass:    48
  Fail:    4
  Expected-failure pass: 5 (of 5)
  Accuracy: 48/52 = 0.923
  Gate (0.8): PASS

  Failure cases:
    1. weekly/boundary_eq_quartile_25_premium
       expected current_price_position=PREMIUM, got EQUILIBRIUM
       rationale: "price 18120 sits in upper quartile, classify as PREMIUM not EQ"
    2. weekly/edge_seek_destroy_friday
       expected matched_weekly_profile=IX_SEEK_AND_DESTROY_BULLISH_FRIDAY,
       got X_SEEK_AND_DESTROY_BEARISH_FRIDAY
    3. weekly/boundary_unknown_low_confidence
       expected matched_weekly_profile=UNKNOWN, got VII (LLM hallucinated profile despite low confidence)
    4. weekly/edge_news_fomc_consolidation
       expected bias_direction=NEUTRAL (FOMC pre-event consolidation),
       got BULLISH

Per-field breakdown:
  bias_direction:                51/52 match (98.1%)
  matched_weekly_profile:        49/52 match (94.2%)
  current_price_position:        51/52 match (98.1%)

Overall: PASS
Report: /tmp/report.json
$ echo $?
0
```

### 8.2 Fail path — intraday accuracy 0.65 / fail / blocker

```text
$ ict-trader bias-backtest run --engine intraday --fail-fast

Loaded fixture set: fixtures-v0.1 (manifest@2026-05-15)
Engine: intraday (v0.1, prompt_hash sha256:9a4f...)
  Running 50 fixtures... [fail-fast on]
  [progress] 50/50 fixtures completed (4 min 52 sec)
  Pass:    32
  Fail:    18
  Expected-failure pass: 5 (of 5)
  Accuracy: 32/50 = 0.640
  Gate (0.8): FAIL  ❌

  Failure cases (top 5):
    1. intraday/happy_lr_ny_cont_bullish
       expected matched_daily_profile=LONDON_REV_NY_CONT, got NY_REVERSAL_PROFILE
       rationale: "London close 18175 confirmed reversal + MSS_bullish; NY 应该顺 daily bias 顺延 = LR_NY_CONT"
    2. intraday/happy_ny_manipulation_bearish
       expected recommended_entry_models={UNICORN, OTE}, got {OTE} only (UNICORN missing)
    3. intraday/boundary_no_match_neutral
       expected bias_direction=NEUTRAL + matched=NO_MATCH;
       got bias_direction=BULLISH + matched=LONDON_REV_NY_CONT (engine claimed direction on no-match — dangerous)
    4. intraday/edge_weekly_unavailable
       expected confidence_max=0.55 (cap when weekly missing); got 0.78 (cap not enforced)
    5. intraday/edge_holiday_thursday
       expected weekday_profile=THU_DISTRIBUTE; got TUE_DIGEST (wrong day_of_week parsing in prompt)

Per-field breakdown:
  bias_direction:                42/50 match (84.0%)
  matched_daily_profile:         34/50 match (68.0%)   ← worst regression
  recommended_entry_models:      40/50 match (80.0%)

  Hint: matched_daily_profile dropped from 0.94 (last freeze) to 0.68
        → likely prompt v0.1 → v0.2 introduced ambiguity. Roll back or refine.

Overall: FAIL
Report: reports/bias_backtest/20260520T143052/report.json
$ echo $?
1

# CI integration: PR is blocked. EXEC must:
#   1. Inspect failure cases.
#   2. Refine prompt (v0.2 → v0.3) OR roll back to v0.1 prompt.
#   3. Re-run harness.
#   4. Pass gate before merge.
```

### 8.3 Aggregator fail-closed scenario

```text
$ ict-trader bias-backtest run --engine aggregator

Engine: aggregator (v0.1)
  Running 32 fixtures...
  [progress] 32/32 fixtures completed (3 sec)
  Pass:    29
  Fail:    3
  Accuracy: 29/32 = 0.906
  Gate (0.8): PASS

  Failure cases:
    1. aggregator/fail_closed_missing_required_intraday
       expected_outcome=fail_closed (return None);
       aggregator returned MarketNarrative with confidence 0.32
       — required intraday missing in NY_AM window not honored.
    2. aggregator/disagreement_weekly_bearish_intraday_bullish
       expected aggregator_warnings contain "weekly_disagrees:bearish";
       actual aggregator_warnings = []
    3. aggregator/dol_stack_intraday_proxy
       expected dol_hierarchy_order=["weekly", "daily", "session", "intraday"];
       actual order=["weekly", "session", "daily", "intraday"] (sorting by confidence not source HTF order)

Overall: PASS
```

---

## 9. Failure semantics

### 9.1 LLM call failure 计入分母

per §1.1.8 不变量。详细 case 表：

| LLM 失败类型 | engine output | harness 计入 | pass / fail |
| --- | --- | --- | --- |
| `recorded_response` 返回 raw_text 非 JSON | engine `_parse_response` ValidationError → NEUTRAL output | 算 1 fixture | fail (除非 ground_truth.expected_failure_kind=parse_error) |
| `recorded_response` 返回 raw_text 缺 critical field | engine ValidationError → NEUTRAL | 算 1 fixture | fail (同上) |
| `recorded_response` 返回 raw_text 含 unknown enum | engine ValidationError → NEUTRAL | 算 1 fixture | fail (同上) |
| fixture `recorded_llm.json` 文件缺失 | harness raises `FixtureLoadError` | **不**算 fixture (blocker_fixtures) | blocker, harness exit non-zero 但不影响 accuracy gate |
| fixture `input.json` Pydantic 解析失败 | harness raises `FixtureLoadError` | **不**算 fixture (blocker) | 同上 |
| fixture `ground_truth.json` 缺 critical field | harness raises `FixtureLoadError` | **不**算 fixture (blocker) | 同上 |
| `expected_failure` fixture + engine 返非 NEUTRAL | NEUTRAL violation | 算 1 fixture | fail |
| `expected_failure` fixture + engine NEUTRAL but warning tag 错 | warning miss | 算 1 fixture | fail |
| Happy fixture + engine NEUTRAL fail-safe | NEUTRAL but ground_truth wants direction | 算 1 fixture | fail |

约束：

- **不 silent skip**：任何"fixture 跑了 + 算了 fixture count + 但没记 pass / fail" 路径不允许；harness 内部 invariant assertion `pass_count + fail_count == total_minus_blocker`。
- **Blocker 路径**：fixture 自身坏（input / recorded_llm / ground_truth 任一加载失败）→ harness 写 `blocker_fixtures` list；任何 blocker → harness exit non-zero（即使 accuracy ≥ 0.8）。
- **不 retry**：harness 不对单个 fixture retry；recorded_response 是 deterministic，retry 只是浪费时间。

### 9.2 Engine fail-safe 与 ground_truth NEUTRAL 的关系

当 engine 因 LLM transient（recorded provider 不该有这种情况）或 input 不足返回 NEUTRAL：

- 如 ground_truth 也是 NEUTRAL（happy fixture + neutral expected）→ pass（critical bias_direction match）。
- 如 ground_truth 是 BULLISH/BEARISH → fail。
- 如 ground_truth.expected_failure_kind 非 null → 走 §4.3 special pass logic。

---

## 10. Versioning

### 10.1 harness_version

`v0.1`（初版）。bump rules：

| Change | Bump |
| --- | --- |
| Adding new comparator | MINOR (v0.1 → v0.2) |
| Changing critical fields per engine | MAJOR (v0.1 → v1.0) + CCR + Patrick approve |
| Changing accuracy_gate algorithm (e.g. weighted) | MAJOR + CCR + spec revision |
| Bug fix in `comparators.py` not changing semantics | PATCH (v0.1.1) |

### 10.2 fixture_set_version

`fixtures-v0.1`（初版）。bump rules：

| Change | Bump |
| --- | --- |
| Adding fixture (per-scenario) | PATCH (fixtures-v0.1.1) |
| Changing ground_truth in existing fixture | MINOR (fixtures-v0.2) + review log entry |
| Removing fixture | MINOR + review log + Patrick approve |
| Refactoring fixture set structure (e.g. merging engines) | MAJOR (fixtures-v1.0) + spec revision |

### 10.3 Baseline freeze (joint hash)

```python
def compute_baseline_hash(
    engine_version: str,
    prompt_path: Path,
    sop_yaml_path: Path,
    harness_version: str,
    fixture_set_version: str,
) -> str:
    h = hashlib.sha256()
    h.update(engine_version.encode())
    h.update(b"\x00")
    h.update(hashlib.sha256(prompt_path.read_bytes()).hexdigest().encode())
    h.update(b"\x00")
    h.update(hashlib.sha256(sop_yaml_path.read_bytes()).hexdigest().encode())
    h.update(b"\x00")
    h.update(harness_version.encode())
    h.update(b"\x00")
    h.update(fixture_set_version.encode())
    return h.hexdigest()
```

约束：

- harness 在跑之前重算每个 engine 的 baseline_hash；与 manifest `baseline_hash_at_freeze` 比对。
- 不一致 → harness emit `baseline_drift` warning + 写 report `baseline_drift_engines: [...]` 列表 + 强制 nightly review trigger。
- baseline drift 不直接 block PR（PR 的 80% gate 仍然跑）；但 nightly job 会单独发 critical alert（per `notification_layer_contract.md` event_kind cross-flag §13.5）。

### 10.4 Bump matrix table

| Component | v0.1 | v0.2 trigger | v1.0 trigger |
| --- | --- | --- | --- |
| harness | initial | new comparator | critical fields集合改 |
| fixture_set | initial | ground_truth 改 | major restructure |
| `engine_version` (per-engine) | per `bias_layer_contract.md` §13 | prompt revision | schema 改 |
| `aggregator_version` | per `bias_layer_contract.md` §13.2 | priority 改 | schema 改 |

---

## 11. Config (`config/system.yaml bias_backtest` 块)

### 11.1 yaml shape

```yaml
bias_backtest:
  harness_version: "v0.1"
  fixture_set_path: "tests/fixtures/bias_backtest/"
  fixture_set_version_expected: "fixtures-v0.1"

  accuracy_gate:
    threshold: "0.8"            # Decimal; LOCKED — EXEC 不可调
    locked: true                # spec invariant flag

  perf_budget:
    per_engine_seconds: 300     # 5 min per engine
    aggregator_seconds: 60      # aggregator is sync no-LLM
    overall_seconds: 1800       # 30 min CI timeout

  fixture_count_minimum:
    daily: 50
    weekly: 50
    session: 50
    intraday: 50
    aggregator: 30

  failure_modes:
    fixture_load_blocker: true       # blocker_fixtures cause exit non-zero
    expected_failure_pass_strict: true   # expected_failure must be NEUTRAL + warning tag

  comparators:
    decimal_tolerance_ticks_default: 5
    decimal_tick_size_per_instrument:
      NQ: "0.25"
      MNQ: "0.25"
      ES: "0.25"
      MES: "0.25"

  ci:
    fail_fast_on_pr_check: true
    fail_fast_on_nightly: false
    report_retention_days: 30

  baseline_drift:
    on_drift: "warn_continue"     # warn_continue | block | nightly_only
```

### 11.2 锁定项

| Field | Locked | Rationale |
| --- | --- | --- |
| `accuracy_gate.threshold` | ★ Locked | Patrick 产品锁；任何下调 / 上调走 spec revision |
| `accuracy_gate.locked` | ★ Locked | spec invariant flag |
| `fixture_count_minimum.*` | ✓ Soft locked | EXEC 可在 PR 上调（增加 fixture），不可下调 |
| `failure_modes.fixture_load_blocker` | ✓ Locked | per §1.3.6 不变量 |
| `comparators.decimal_tolerance_ticks_default` | ✓ Locked v0 | v0.1 引入 per-engine tolerance 走 spec revision |

### 11.3 Cross-config 与其他 spec 的关系

- `bias.weekly.profile_match_min_confidence`（per `bias_layer_contract.md` §14.1 = 0.55）影响 weekly engine NEUTRAL post-process；harness 走 engine 当前配置（不在 fixture 复制配置）。如 EXEC 改 `profile_match_min_confidence`，weekly fixture set 需要重 review（§7.1 trigger 表）。
- `bias.aggregator.priority_order` 改 → aggregator fixture 重 review。

### 11.4 EXEC 调整边界

EXEC PR 可调（不需 spec revision）：

- 增加 fixture 数量（但不能减）
- 调 `perf_budget.per_engine_seconds`（如 fixture 数量增加，提高 budget）
- 调 `report_retention_days`
- 调 `comparators.decimal_tick_size_per_instrument`（多 instrument 扩展时）

EXEC PR 不可调（需 spec revision + Patrick approve）：

- `accuracy_gate.threshold`（80% lock）
- `failure_modes.*`
- `comparators.decimal_tolerance_ticks_default`（v0 锁 5；v0.1 走 per-engine）
- 关键 fields 集合（critical_fields per engine 在 §4.2 spec 锁，不在 yaml）

---

## 12. INN-EXEC 切分

### 12.1 H1 — Harness module + per-engine accuracy + report

owner: `ict-trading-flow`

写域：

- `src/ict_trader/bias_backtest/__init__.py`（公共导出）
- `src/ict_trader/bias_backtest/runner.py`（`BiasBacktestRunner` + `BiasBacktestConfig`）
- `src/ict_trader/bias_backtest/report.py`（`BiasBacktestReport` / `EngineBacktestSummary` / `BiasBacktestFailureCase` / `FieldMismatch` / `FieldBreakdown`）
- `src/ict_trader/bias_backtest/comparators.py`（per-field 比对，§4.4）
- `src/ict_trader/bias_backtest/fixtures.py`（fixture set loader + manifest validator）
- `src/ict_trader/bias_backtest/_recorded_provider.py`（harness-private RecordedResponseProvider per §3.1 / §3.3）
- `src/ict_trader/bias_backtest/aggregator_runner.py`（`AggregatorBacktestRunner` per §6.3）
- `src/ict_trader/bias_backtest/cli.py`（`ict-trader bias-backtest` subcommand wiring）
- `config/system.yaml`（加 `bias_backtest` 块 §11.1）
- `tests/unit/bias_backtest/test_runner.py`
- `tests/unit/bias_backtest/test_comparators.py`
- `tests/unit/bias_backtest/test_fixtures_loader.py`
- `tests/unit/bias_backtest/test_aggregator_runner.py`
- `tests/integration/bias_backtest/test_smoke_with_synthetic_fixtures.py`（H1 自带 ≤5 个 synthetic fixture per engine 跑 smoke；不是 80% gate fixture，只验 harness 自身 wiring 正常）

不写域：

- 不动 4 engine（`src/ict_trader/bias_engine/`）
- 不动 narrative aggregator（`src/ict_trader/narrative/`）
- 不动 LLM transport（`src/ict_trader/adapters/llm/`）
- 不动其他 spec
- 不写 production 80% gate fixture（H2 写）
- 不接真 LLM
- 不写 PG / Redis 持久化（v0 stdout + report file only）

DoD：

- `pytest tests/unit/bias_backtest/` 全 pass
- `pytest tests/integration/bias_backtest/test_smoke_with_synthetic_fixtures.py` 跑 ≤30s smoke 通过
- mypy strict / ruff 全 pass
- `ict-trader bias-backtest run --engine daily --fixture-set-path tests/fixtures/bias_backtest_synthetic/` 跑通端到端（synthetic fixture）
- `BiasBacktestReport` JSON serialization round-trip
- `comparators.py` 每个 comparator ≥ 3 unit test 边界覆盖
- `BiasBacktestConfig` Pydantic `extra="forbid"` + `accuracy_gate.threshold = Decimal("0.8")` default

H1 不需要 H2 fixture 已落地；可以先用 synthetic fixture 跑 harness wiring。

### 12.2 H2 — Production fixture set + integration acceptance + 80% gate evidence

owner: `ict-qa-replay`

写域：

- `tests/fixtures/bias_backtest/manifest.json`
- `tests/fixtures/bias_backtest/daily/*/`（≥50 fixture）
- `tests/fixtures/bias_backtest/weekly/*/`（≥50）
- `tests/fixtures/bias_backtest/session/*/`（≥50）
- `tests/fixtures/bias_backtest/intraday/*/`（≥50）
- `tests/fixtures/bias_backtest/aggregator/*/`（≥30 fixture pair）
- `tests/acceptance/bias_backtest/test_full_engine_gate.py`（跑全 fixture + assert per-engine accuracy ≥ 0.8）
- `tests/acceptance/bias_backtest/test_aggregator_gate.py`（跑 aggregator + assert ≥ 0.8）
- `tests/acceptance/bias_backtest/test_baseline_drift_detection.py`（验证 baseline hash drift 触发 warning）
- `tests/acceptance/bias_backtest/test_blocker_fixture_handling.py`（验证 fixture 自身坏触发 blocker 路径）
- `.github/workflows/bias_backtest.yml`（CI workflow per §7.2）

不写域：

- 不动 `src/ict_trader/bias_backtest/`（H1 写域）
- 不动 4 engine
- 不动 narrative aggregator
- 不动其他 spec
- 不接真 LLM

DoD：

- 4 engine × ≥50 fixture × ground_truth 完整
- aggregator ≥ 30 fixture pair
- manifest.json valid + freeze event 1 条 (initial freeze by Patrick)
- `pytest tests/acceptance/bias_backtest/` 全 pass
- 每个 engine accuracy ≥ 0.8 (real evidence)
- aggregator accuracy ≥ 0.8 (real evidence)
- CI workflow 可在 GitHub Actions 跑通端到端
- Patrick 签字 review log entry written

H2 必须依赖 H1 merge；H2 不允许在 H1 之前开（harness 模块没有，fixture 无处跑）。

### 12.3 Dependency graph

```text
B1 (weekly) → B2 (session) → B3 (intraday) → B4 (aggregator) → B5 (QA)  [bias_layer_contract.md §15]
                                                              \
                                                               → H1 (harness) → H2 (fixtures + acceptance)
```

约束：

- H1 依赖 B4 merge（需要 aggregator 模块存在）；H1 不需要 B5 完成。
- H2 依赖 H1 merge + B5 merge（需要 harness 模块 + 4 engine 完整 + recorded LLM acceptance fixture 已存在作起点）。
- 所有 INN-EXEC 串行；`ict-trading-flow` / `ict-qa-replay` 各自 max_concurrent_tasks=1 自动 enforce。

### 12.4 Acceptance gate 逐条对应 issue 验收

| Issue 验收条 | 章节 cover |
| --- | --- |
| spec PR ≥ 1000 行 | 本 spec 全长（达标 ≥ 1100 行） |
| 80% 硬闸算法 + per-engine accuracy 度量 + fixture 治理 LEAD 锁定 | §4.1 / §4.2 / §2 |
| worked example: 1 个 happy + 1 个 fail | §8.1 (weekly happy) + §8.2 (intraday fail) |
| 含 §INN-EXEC 切分 | §12 |
| 含 §Cross-spec drift | §13 |
| handoff doc 含 Self-question 4 答 + 现状调研 + dispatch 建议 | 单独 handoff doc |

---

## 13. Cross-spec drift flag

### 13.1 `bias_layer_contract.md` §12 backtest harness 接口预留

drift：本 spec 是 §12 接口预留的实施层 spec。`bias_layer_contract.md` §12.1 锁了 `engine_version` / `aggregator_version` / `engine_versions` dict 字段；本 spec 在 §10.3 baseline freeze 直接消费。`bias_layer_contract.md` 不需要 patch。

### 13.2 `cli_layer_contract.md` cli structure

drift：本 spec §5.3 锁 cli `bias-backtest` subcommand（含 `run` / `report` / `fixture validate` 三个 verb）；cli spec 现有结构 (`ict-trader bias` 等) 没有此 subcommand。H1 EXEC 同 PR patch cli spec §3 加 `bias-backtest` subcommand 表。

### 13.3 `notification_layer_contract.md` event_kind 集合

drift：本 spec 新增 2 个 event_kind：

- `bias_backtest.gate_failed` (critical, per-engine accuracy < 0.8 触发；CI / nightly run)
- `bias_backtest.baseline_drift` (warning, baseline hash drift 触发；nightly run)
- `bias_backtest.fixture_set_aged` (info, 季度复审过期触发；nightly run)

H1 EXEC 同 PR patch notification spec 路由表。

### 13.4 `scheduler_layer_contract.md` cron 表

drift：本 spec 不引入新 scheduler job（CI workflow 走 GitHub Actions cron，不进 APScheduler）。但 nightly real-LLM regression（v0.1+）将引入 scheduler `bias_backtest_real_llm` job；现在 defer，不 patch scheduler spec。

### 13.5 `storage_layer_contract.md` 持久化

defer：v0 harness 不写 PG（per §1.3.9）；v0.1+ 引入 `bias_backtest_runs` PG 表持久化历史 run + accuracy 时间序列时走 storage CCR + 单独 follow-up issue。

### 13.6 `confluence_layer_contract.md` / `risk_layer_contract.md`

无 drift。harness 不消费 confluence / risk。

### 13.7 `pda_vectorization_contract.md` PDA backtest harness

无 drift。本 spec 与 INN-125 PDA backtest harness 是不同维度（accuracy vs equivalence），代码 / fixture / runner 完全独立。

### 13.8 CCR drafts

本 spec 不引入新 contract.md 字段变更；`engine_version` / `engine_versions` 已在 `bias_layer_contract.md` §17 CCR drafts 中走（B4 同 PR patch contracts.md）。本 spec 直接消费这些字段，不重新提 CCR。

唯一 candidate CCR：`MarketNarrative` 加 `last_backtest_accuracy: dict[str, Decimal]` 字段（让 narrative 自带最近一次 backtest 评分作为 confluence v1 / risk v1.1 的输入）—— 但这是 v0.1+ scope，本 spec 不 push CCR。

---

## 14. Out-of-scope / defer

### 14.1 真实 LLM regression (v0.1+)

理由 §0.3。defer 路径：

- v0.1+ nightly cron run，跑 same fixture set + 真 LLM provider；
- 比对 real-LLM accuracy vs recorded-LLM accuracy；
- 发 metric `bias_backtest_real_vs_recorded_drift_bps`；
- drift > 5% (500 bps) → fixture refresh trigger（不 block PR）。

### 14.2 Multi-instrument fixture (charter Candidate-D)

defer 到 charter Candidate-D 后；fixture 路径 `tests/fixtures/bias_backtest/<instrument>/<engine>/<scenario>/`。

### 14.3 Fixture auto-refresh tooling (v1)

v0 走人工 + 季度复审；v1 引入 `tools/bias_backtest_fixture_diff.py` 让 QA 在 ground_truth 改时一键 produce diff。但**不**自动 commit 新 ground_truth（保持人审）。

### 14.4 LLM cost budget gate

不在本 spec scope；走 Q8 observability batch。

### 14.5 Day-of-week / session / instrument stratification (v1)

v0 fixture 只按 happy/boundary/edge/failure 分类；v1 引入 weekday × session × profile 网格 stratify。

### 14.6 Aggregator LLM-self-grade

aggregator 是 deterministic 纯函数，不用 LLM；无 grading 必要。defer：永久不做。

### 14.7 Auto bisect on regression

不做；harness report 已含 detail，定位由 EXEC / QA 人工。

### 14.8 Trade-level PnL impact backtest

不在本 spec scope；走 INN-125 PDA backtest harness + future "bias-driven trade decision sensitivity" spec。

### 14.9 Per-engine accuracy threshold differentiation

v0 全部 80% 同 threshold；v1 可考虑 weekly 75% / daily 80% / session 80% / intraday 85%（intraday 直接驱动入场更严）；defer。

### 14.10 Cross-engine consistency check

不做。例如"daily.expected_day_type=T1 + intraday.matched=NY_REVERSAL_PROFILE 自相矛盾"——这是 aggregator 的事，aggregator integration accuracy 间接测。

---

## 15. Acceptance gate（spec PR review）

- [x] §0 Self-question 4 答（per issue 模板要求）
- [x] §1.1 In-range / §1.2 Out-of-range / §1.3 不变量 完整
- [x] §2 Fixture 治理（source / storage / versioning / refresh / sanitization）锁定
- [x] §3 LLM provider 注入路径锁定（recorded-only）
- [x] §4 Per-engine accuracy 度量 + critical fields per engine 锁定
- [x] §4.4 字段比对算法表
- [x] §5 Harness 模块 API（runner / report / failure case / cli）
- [x] §6 Narrative aggregator integration accuracy（fixture pair / runner / critical fields）
- [x] §7 Regression matrix（trigger + CI + version bump + 季度复审）
- [x] §8.1 Worked example happy (weekly 0.92 pass)
- [x] §8.2 Worked example fail (intraday 0.65 fail)
- [x] §8.3 Worked example aggregator
- [x] §9 Failure semantics（计入分母 + blocker 路径 + NEUTRAL 处理）
- [x] §10 Versioning + baseline freeze 联合 hash
- [x] §11 Config yaml shape + 锁定项 + EXEC 调整边界
- [x] §12 INN-EXEC H1 / H2 切分 + 依赖 graph + DoD
- [x] §13 Cross-spec drift flag list
- [x] §14 Defer 项显式 + 理由
- [x] spec ≥ 1000 行（参 issue 验收 ≥ 1000；本 spec 长度满足）

end of spec.

---

## Activity Attribution

- Activity Actor: `ict-architecture-lead`
- Approved By: User (Patrick P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Phase 7 DoD 80% 硬闸 lock since 2025 review #5)
- Dispatched by: Main Session Claude
- Target reviewer: Main Session Claude (review the spec → sign off → dispatch INN-EXEC-H1 to `ict-trading-flow` and INN-EXEC-H2 to `ict-qa-replay`)
- Project: M2 / Stream A (Bias QA)
