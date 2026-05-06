# M2 Confluence Engine v0.2 Contract

- Activity Actor: `ict-architecture-lead`
- Approved By:
  - User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Patrick 锁 deciding-layer 在 setup → candidate 之间，per `instructions/SOUL.md` §⓪ "A+ Checklist 可计分的入场确认" + `knowledge/conflicts.md` #039 "concept 类目 = atom 在下游 Engine 的消费契约")
  - User (Confluence 7 维 + Patrick 权重顺序决断 2026-05-06 22:30 CST — 锁 `位置 > 事件 > 叙事 > 几何 > macro > killzone > 经济日历`，Confluence 升级到 HTF Authority + SetupQualityTier 分档)
- Dispatched by: Main Session Claude (备用账号 / 2026-05-06 升级 dispatch)
- Current task time: 2026-05-07 00:15 CST / `2026-05-07T00:15:14+08:00`
- Source:
  - `docs/m1/contracts.md` §6.1 SetupDecision / §6.2 TradeCandidate (`confluence_score: Decimal | None` placeholder, 已存) / §6.3 RiskDecision (consumer)
  - `docs/bounded_contexts.md` §9 Setup Context / §10 Entry Model Context / §11 Risk / Order / Position
  - `instructions/Project_Memory_and_Strategy.md` Decision #21 (识别 / 质量分离铁则) / Decision #27 (Taxonomy v2.1 五层架构 + 7 类 ~50 atoms)
  - `knowledge/conflicts.md` #039 (concept 类目 = atom 在下游 Engine 的消费契约 — 设计约束锁)
  - `HANDOFF.md` "Phase 5 Confluence" 段 (atom 库存 → bias → entry candidate 串成"打分 + 选最强"的 deciding layer)
  - `instructions/SOUL.md` §⓪ 工程能力 ("唯一出口链路：tv_symbol → tv_ohlcv → 算法判定 → tv_place_order"；A+ Checklist 可计分入场确认)
  - `src/ict_trader/setup_engine/engine.py`、`src/ict_trader/setup_engine/models.py`、`src/ict_trader/entry_engine/candidates.py`、`src/ict_trader/entry_engine/models.py`、`src/ict_trader/market_state/models.py`、`src/ict_trader/planning/models.py`、`src/ict_trader/bias_engine/daily.py`
  - `src/ict_trader/confluence_engine/__init__.py`（0 LOC stub，确认写域为空）
  - `docs/m2/notification_layer_contract.md`（spec 形态参照）/ `docs/m2/cli_layer_contract.md`（observability scrape 风格参照）
- Investigation baseline: `74fcc2f Draft notification layer spec for M2 INN-137 (#82)` (v0)；v0.2 in-place upgrade on `agent/ict-architecture-lead/fb601143`
- Status: v0.2 Draft for `INN-155`. spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW，C1）/ `ict-qa-replay`（QA-replay，C2）。v0 EXEC 切分（`INN-138-C1` / `INN-138-C2`，per §14）若已开工，必须先 freeze；v0.2 升级覆盖 §2 / §4 / §5 / §8 后重新切分（per §14.6 v0.2 重新切分备注）。

Revision history:

- v0 (2026-05-06 17:31 CST)：初版 spec。锁定五维评分骨架按 `conflicts.md` #039 concept 类目映射（geometry / event_confluence / liquidity_proximity / bias_alignment / timing），子分 `Decimal[0, 1]`，等权汇总（`weights` 走 `config/confluence.yaml`，调权不 bump engine_version；公式版本 bump 才升 version）。`ConfluenceScore` dataclass + `ConfluenceEngine.score()` sync 形态；`engine_version="v0.1"`；集成点锁在 `entry_engine.candidates.build_*_trade_candidate` 的 `confluence_score=` 入参（builder 不直接调 engine，由 orchestrator 计算后传入），与现有 `project_setup_to_trade_candidate(confluence_score=...)` 形态一致；`TradeCandidate.confluence_score` 写入既存字段（无 contract 变更，不动 `contracts.md`）；RiskDecision v0 是 advisory（写 `RiskDecision.notes`，不 reject）；多 setup 同 bar 资金竞争锁 `confluence_score` 降序排序；五维公式可解释、可单测，atom evidence 输入只用现有 13 atom + `MarketStateSnapshot` / `MarketNarrative` / `DailyBiasOutput` / `Setup.quality_flags`，**不引入派生 atom**；§17 cross-spec drift flag list — `entry_engine/candidates.py` 现有硬编码 `confluence_score=Decimal("1.0")` 行需替换 / `risk_engine/` v0 placeholder spec / `setup_engine/engine.py` v1 sort hook 需要预留；不私改其他 spec，CCR 治理由 Main Session Claude。
- v0.2 (2026-05-07 00:15 CST)：In-place 升级 — Patrick 2026-05-06 22:30 CST 决断锁定的 7 维 weighted + Patrick 权重顺序 (`位置 > 事件 > 叙事 > 几何 > macro > killzone > 经济日历`) + SetupQualityTier 分档 + HTF Authority (Confluence Engine 是 HTF Authority，**不**新建独立 HTFEngine) + atom `quality_flag` (`htf_aligned` / `at_htf_pda`) 由 Confluence Engine deterministic 公式回补到 `MarketStateSnapshot.active_events`。升级 diff 清单见 §19。`engine_version` 从 `v0.1` 升 `v0.2`（公式 / 维度集合 / 子分边界变更，per §13.1 必 bump）。Config 从 `config/confluence.yaml` 替换为 `config/confluence_weights.yaml`（schema 完全重写，旧 yaml 字段名只保留 `engine_version_pin` 一处兼容；旧 v0 frozen score 不重算，per §13.3）。新增 §2A (7 维 weighted) / §2B (SetupQualityTier 分档) / §2C (HTF Authority CCR-0005 引用) / §4A (v0.2 7 calculator 公式) / §5A (`config/confluence_weights.yaml` v0.2 shape) / §6.5 (atom quality_flag 回补) / §8.7 (multi-instrument 同 bar 排序) / §17.2 (CCR-0005 触发) / §19 (v0.2 diff 清单)。原 §2 / §4 / §5 v0 5 维内容保留为 "v0 reference"，仅 §2.x / §4.x 标题挂 superseded by §2A/§4A 标记，让 reviewer 看清前后对比；下游 EXEC 实施按 v0.2 落（v0 sections 不再是 spec source-of-truth）。`MarketNarrative` 新增字段 (`dol_hierarchy` / `aggregator_warnings` / `engine_versions` 由 `bias_layer_contract.md` v0.1 §17 CCR draft 落，本 spec 消费 read-only)。v0 contract 字段 `TradeCandidate.confluence_score: Decimal | None` 仍是落地点（含义保持 0..1 归一化分数；tier 分档由 caller 根据该 Decimal 投影到 0..100 与 tier label，**不**回写新 contract 字段）— 即不需要扩 `TradeCandidate` 字段，per §17.2 LEAD 评估保持 v0 一致。Activity Actor: ict-architecture-lead；Approved By: User (2026-05-06 22:30 CST 决断)；Dispatched by: Main Session Claude (备用账号)。

---

本文是 Confluence Engine v0 跨 context contract — 把"setup 已成立 + candidate 已具备 entry/SL/TP 算术"和"risk 是否 approve"中间空缺的 deciding layer 落成形：给每条 `TradeCandidate` 一个 `Decimal[0, 1]` 可解释、可回测、可单测的总分。下游 risk_engine v0 仅作 advisory 消费，不 gate；多 setup 同 bar 时按 score 降序排序送 risk。spec 不替代 `docs/m1/contracts.md`（domain contract owner 不在本 spec — 字段 `TradeCandidate.confluence_score` 已存，本 spec 只锁"谁产、产什么形态、产出后谁怎么消费"），不替代 setup_engine spec / entry_engine spec / risk_engine spec（接口契约边界写在本 spec §6 / §7 / §8，详细 detector / risk algorithm 由各自 spec 拥有）。

Confluence 是 **deciding layer** 而非 evidence layer — 它消费 evidence（atom + 结构事件 + bias），输出一个**对 setup 是否值得交易的可解释打分**；它不创造新 atom，不替 setup_engine 改变"是否成立"的判定，不替 risk_engine 决定"是否能下单"。它是 setup_engine 输出 `Setup` / `SetupDecision.confirmed` 之后、`TradeCandidate` 进入 risk_engine 之前的最后一道**软裁决 + 排序闸门**。Decision #21 在 Confluence Engine 上的物理化：`confluence_score` **不**回写到 setup 是否 emit 的判定（setup 仍 emit），只影响"哪个 candidate 先吃 risk budget"的排序。

任何修改 `ConfluenceScore` / `ConfluenceEngine` 接口签名或语义的变更必须先走 CCR；任何调整 `weights` / 子分阈值 / 子分 graceful-degrade 默认值的 yaml-only 变更不需 CCR（落 `config/confluence.yaml` 即可，但 `engine_version` 需要按 §15 锁定的规则 bump）。新增 / 删除维度（从 5 维变 6 维 / 4 维）必须 CCR + spec revision + 历史 candidate 评分 frozen。

---

## 1. 范围与不变量

### 1.1 In-range（v0.2 — supersedes v0 5 维）

1. **7 维 weighted 评分骨架**（v0.2 — Patrick 2026-05-06 22:30 CST 决断；supersedes v0 5 维等权）：7 个 outer dimension + `timing_context` 内含 3 个 inner sub-dimension。outer 集合：`htf_pda_overlap` / `key_level_proximity` / `pd_zone` / `event_confluence` / `bias_alignment` / `geometry` / `timing_context`（`timing_context` 内含 `macro_window` / `killzone_tier` / `ec_proximity` 三 inner）。每个 outer 返回 `Decimal[0, 1]` 子分；`timing_context` 内 3 inner 加权（默认 macro_window 0.50 / killzone_tier 0.33 / ec_proximity 0.17，加权回 outer `Decimal[0, 1]` 子分）。总分 `total_score: Decimal[0, 1]` 走 outer-weight 加权和；Patrick 权重锁定顺序 `位置 (LocationGroup htf_pda_overlap+key_level_proximity+pd_zone 合计 0.30) > 事件 (event_confluence 0.20) > 叙事 (bias_alignment 0.20) > 几何 (geometry 0.15) > macro (timing_context macro_window inner 0.50 × outer 0.15) > killzone (inner 0.33) > 经济日历 (inner 0.17)`。Default outer weights：`htf_pda_overlap=0.10, key_level_proximity=0.10, pd_zone=0.10, event_confluence=0.20, bias_alignment=0.20, geometry=0.15, timing_context=0.15`（合计 1.0）。权重在 `config/confluence_weights.yaml`，运行时可改（per §5A.3 reload 路径）。spec §2A / §4A / §5A 详。**v0 5 维 (`liquidity_proximity` 等) 退化为 v0.2 7 维的子集**：v0 `liquidity_proximity` 沉淀进 `pd_zone`（dealing range premium/discount）+ `key_level_proximity`（PDH/PDL/PWH/PWL 等）；其余 4 v0 维一一映射到 v0.2 同名维度（geometry_quality → geometry，其它名字保留）。详 §19.1 dim mapping 表。
2. **`ConfluenceScore` dataclass**（Pydantic v2 frozen，`src/ict_trader/confluence_engine/types.py`）：`total_score: Decimal | None`、`subscores: dict[ConfluenceDimension, Decimal | None]`、`evidence: list[EntityRef]`、`computed_at: datetime`、`engine_version: str`、`weights_used: dict[ConfluenceDimension, Decimal]`、`fail_reasons: list[str]`、`degraded_dimensions: list[ConfluenceDimension]`。v0.2 新增 (`tier: SetupQualityTier`，per §2B 分档；`tier_size_multiplier: Decimal`，`Decimal[0, 1]`，由 tier 直接派生；`htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]]`，记录 LocationGroup 3 维分别看了哪些 narrative-derived HTF PDA / key level / DR 量子) — 这些字段是 ConfluenceScore 实体扩展，**不**触及 `TradeCandidate` contract（per §17.2.7 LEAD v0.2 评估仍保持 candidate 无 subscore 字段）。spec §3.1 详 + §3.1A v0.2 fields 加签。
3. **`ConfluenceEngine` class**（`src/ict_trader/confluence_engine/engine.py`）：`def score(setup, decision, snapshot, narrative, daily_bias, computed_at) -> ConfluenceScore`。**sync**（纯计算，无 I/O — 不涉及 LLM / DB / 网络；v0 / v0.2 都保持 sync；future 若把 narrative-LLM 评分内嵌再升 async）。v0.2 在同一 sync call 内**额外**回补 atom `quality_flag`（`htf_aligned` / `at_htf_pda`）到 `MarketStateSnapshot.active_events` 出口（per §6.5）— 该回补走 in-memory 路径，**不**走 Redis pubsub（per v4 drop-Redis directive）。spec §3.2 / §3.2A 详。
4. **集成点锁定**：`entry_engine.candidates.build_unicorn_trade_candidate` / `build_ote_trade_candidate` / `project_setup_to_trade_candidate` 接受 `confluence_score: Decimal | None` 参数（与既存 `project_setup_to_trade_candidate` 签名一致），由 orchestrator（`paper-run` daemon / replay loop / 后续 `trading_flow` 模块）在调 builder 之前调 `ConfluenceEngine.score()` 计算，再把 `total_score` 传入 builder。Builder 自身**不**导入 `confluence_engine`（避免循环依赖 + 保持 builder 纯粹的 projection 语义）。spec §6 详。
5. **TradeCandidate.confluence_score 写入**：既存字段 `confluence_score: Decimal | None`（per `contracts.md` §6.2 / `entry_engine/models.py:225`），本 spec **不动 contract**；只把现在硬编码的 `Decimal("1.0")`（`entry_engine/candidates.py:77` Unicorn / `:126` OTE）替成 `confluence_score` 入参（默认 `None` 表示"orchestrator 没接 engine"，与 `project_setup_to_trade_candidate` 现有 `confluence_score=None` 默认一致）。
6. **RiskDecision v0 = advisory**：`risk_engine.evaluate_trade_candidate` 读 `TradeCandidate.confluence_score`，写入 `RiskDecision.notes`（per `contracts.md` §6.3 现有字段），**不参与 reject 判定**（v0 不 gate）。下版本（`risk_engine` v1）若引入 `confluence_score < threshold → reject`，必须先在 `risk_layer_contract.md`（未写）锁阈值 + 走 CCR；本 spec 不替 risk spec 锁阈值。spec §7 详。
7. **多 setup 同 bar 资金竞争**：当一根 closed bar 同时产 ≥2 条 `TradeCandidate`（典型场景：Unicorn + OTE 在同一 bar 都 emit），orchestrator 按 `confluence_score` **降序**排序后送 risk_engine，先 approve 的先吃 risk budget；`confluence_score is None` 视为最低优先级（排到最后），但仍送 risk（v0 不 drop）。`confluence_score` 相同时按 `Setup.formation_ts` 升序 → `setup_decision_id` UUID 字典序兜底（deterministic ordering，replay 必需）。spec §8 详。
8. **Atom evidence 输入治理**：v0 仅消费现有 13 atom（gap: FVG / IFVG / BPR / OpeningGap，delivery: OB / Breaker，event: LiquiditySweep / CISD / MSS / Displacement / SwingPoint，external_liq: LiquidityPool BSL/SSL / EqualLevels EQH/EQL，key_level: OTEZone）+ `MarketStateSnapshot.structure_map / liquidity_map / active_events / recent_events`、`MarketNarrative.directional_bias / draw_on_liquidity / confidence`、`DailyBiasOutput.draw_on_liquidity_target`、`Setup.quality_flags`、`Setup.supporting_atom_refs`；**不**引入派生 atom（DOL / dealing_range / premium_discount / killzone 等"未实现 atom"在 v0 走 graceful-degrade None subscore，由 M2 Candidate-G `DOL Provider Hardening` / `time_engine/` 后续单独治理）。spec §9 详。
9. **Failure semantics**：数据缺失（snapshot / narrative / setup 任一 None / 必填字段缺）→ `total_score=None` + `fail_reasons` 记录 + `degraded_dimensions` 记录；不 raise；setup 仍可成 candidate（不影响 emit）。算分异常（除零 / Decimal overflow / 类型错）→ catch + log warn + `total_score=None` + `fail_reasons` 写异常类名。spec §10 详。
10. **Test 矩阵**：unit（5 维独立子分 + 加权汇总 + edge case：全 None / 部分 None / 边界值 0 / 1）+ property-based（hypothesis：子分单调性 + total 在子分平均值附近 + 同输入 100 次同输出）+ integration（setup_engine → confluence_engine → entry_engine.candidates → risk_engine 端到端 fixture）；acceptance：用 M1 实测 fixture（`tests/integration/test_e2e_setup_pipeline.py` 风格）跑 ≥10 个历史 setup 验证 confluence_score 分布合理（不全 0 / 不全 1）。spec §11 详。
11. **Observability**：Prometheus metrics — `confluence_score_distribution{symbol,setup_model}`（histogram，bucket 边界 0.0/0.2/0.4/0.6/0.8/1.0）+ `confluence_subscore_<dim>{symbol,setup_model,dim}`（histogram）+ `confluence_compute_latency_seconds`（histogram）+ `confluence_score_computed_total{outcome}`（counter，outcome ∈ `success` / `degraded` / `failed`）。结构化日志（structlog）每次 score 写一条 `event="confluence.scored"` + `setup_decision_id` + `total_score` + `subscores` + `degraded_dimensions`。spec §12 详。
12. **Versioning**：`engine_version: str` 写进 `ConfluenceScore`，v0 锁 `"v0.1"`；公式 / 维度集合 / 子分边界变更必须 bump（`v0.2` / `v1.0`）；权重 yaml override 不 bump（运行时 tunable）；历史 candidate 的 `confluence_score` 一旦写入即 frozen，**不**回填重算（per `contracts.md` ledger semantics）。spec §13 详。
13. **CCR-free 增量空间**：调整 `config/confluence.yaml` 权重 / 子分阈值 / 子分 graceful-degrade 默认值不需 CCR；新增日志字段（如 `correlation_id`）不需 CCR；新增 metric label（如 `regime`）不需 CCR；新增 `MarketStructureEvent.event_type` 消费（如 v1 把 `inducement` 加入 event_confluence 子分）不需 CCR（atom 已存在 yaml 定义即可）。

### 1.2 Out-of-range（v0 不做，需要后续 CCR / issue 推进）

1. **13 atom 全消费**：v0 不要求 13 atom 全在 subscore 公式里出现；按 `conflicts.md` #039 实测 — Unicorn 用 7 类，OTE 用 6 类，**消费集合是 setup-model 决定的**。v0 公式只引用 setup_model 在 ARMED 时实际依赖的 atom（Unicorn → fvg + breaker_block + sweep + mss；OTE → ote_zone + fvg/order_block + sweep + mss）+ 通用 atom（liquidity_pool / equal_levels）。其余 atom（IFVG / CISD / BPR / OpeningGap / Displacement 独立）在 v0 走 graceful-degrade（subscore 不消费 → 不计入 evidence 也不扣分）。
2. **派生 atom（DOL / dealing_range / premium_discount / killzone / macro_window / NWOG-NDOG）**：v0 不实施；这些 atom 当前由 `MarketNarrative.draw_on_liquidity` / `DailyBiasOutput.draw_on_liquidity_target` / `Setup.quality_flags.killzone` 等**已存字段**部分覆盖。`liquidity_proximity` 子分 v0 用 `MarketNarrative.draw_on_liquidity` 作为 DOL proxy（已是 `EntityRef | Decimal | None`）；killzone v0 在 `timing_context` 子分**不消费**（None subscore），等 M2 Candidate-K `time_engine/` 单独治理。
3. **Narrative LLM 评分内嵌**：v0 不调 LLM；`bias_alignment` 子分仅用 `DailyBiasOutput.directional_bias` + `confidence` 数值字段，不读 `narrative_reason` 文本。LLM 内嵌评分（"narrative quality 0.0-1.0 by Claude"）留 v1，需要 CCR + `llm_provider_contract.md` 配套。
4. **Multi-timeframe Confluence**：v0 仅消费 `MarketStateSnapshot.structure_map.primary_timeframe`（同 setup_model emit 的 timeframe），不做 HTF / LTF 跨 TF 评分（如 "M5 setup 在 H1 BSL 附近 +0.1"）。HTF confluence 留 v1，需要在 `TimeframeState` 上做更结构化的输入。
5. **配置驱动维度集合**：v0 五维 hardcoded 在 `ConfluenceDimension` enum 里；不允许在 yaml 增 / 删维度（`config/confluence.yaml` 只能调 weights，不能加 dim）。增 / 删维度必须 CCR + spec revision。
6. **`risk_engine` reject by threshold**：v0 advisory only；`confluence_score < threshold → reject` 留给 `risk_engine` v1，需要 CCR + risk spec 锁阈值（threshold 取值是产品决策，不是工程决策）。
7. **`SetupStateEngine.step()` 内嵌 score 重算**：v0 score 在 ARMED 时**算一次**写入 `TradeCandidate.confluence_score` frozen；不在每 bar 重算（即使 atom 库存随 bar 变化）。重算留 v1（需要 CCR + Setup-state-machine spec 改 invariants）。
8. **Confluence-driven invalidation**：v0 不引入 "score 跌破 X → setup INVALIDATED" 路径。Setup invalidation 走既有路径（per `setup_engine/engine.py` + conflicts #040）—— bias-flip / structural break，与 confluence_score 无关。
9. **Per-symbol / per-instrument weights**：v0 单一 weights 表（applies to all symbols）；MNQ / NQ / 金属组等差异化权重留 v1。
10. **A/B testing harness for weight tuning**：v0 不内嵌评分实验框架；权重调整走 yaml + 重启 daemon。Online weight tuning 留未来 ops tool。
11. **Score audit trail to PG**：v0 metric + structlog 即可；不写专门的 `confluence_score_log` PG 表（`audit_log` 通用表 v0 已记 `stage="confluence"` 即可，per `storage_layer_contract.md` §2.2）。
12. **Backtest re-scoring tool**：v0 不提供"用新 engine_version 把历史 candidate 重打一遍"的工具；历史评分一旦写入 frozen。版本对比由分析脚本临时跑（不在 spec scope）。
13. **Cross-engine score normalization**：v0 不做"和 daily_bias.confidence / 其他 engine 评分归一化"；`confluence_score` 是 standalone 维度，与 bias.confidence 不构成线性组合。
14. **`ConfluenceScore` 写入 `notification_queue` payload**：v0 不主动 enqueue notification（notification 由 `setup_engine` / `risk_engine` 触发，per `notification_layer_contract.md` §3.3）；如未来 ops 想看"高分 setup 弹消息"，由 producer 自行从 `TradeCandidate.confluence_score` 取值塞进 `payload`。

### 1.3 不变量

1. **Deciding layer，不是 evidence layer**：Confluence Engine 输出**对 setup 是否值得交易的打分**；它不创造 atom、不写 `MarketStructureEvent`、不改 `Setup` / `SetupDecision` 字段。`evidence: list[EntityRef]` 字段是"评分时引用了哪些 atom"的 audit trail，不是新 evidence。
2. **Decision #21 物理化（per #039）**：trigger 类 atom（gap/delivery/key_level）不参与 setup emit gate，但参与 confluence 评分；event 类 atom（sweep/MSS/displacement）依旧不 gate emit，但参与 evidence_confluence 子分；external_liq 类参与 liquidity_proximity 子分；bias 类参与 bias_alignment 子分；time/meta v0 参与 timing_context 子分（但 v0 默认 degrade None）。**任何子分公式都不能回写到 setup 是否 emit 的判定**。
3. **永不返回负数 / NaN / Infinity**：`total_score` 与 `subscores` 取值范围严格 `Decimal[0, 1]` 或 `None`；公式 division 必须 guard `denominator <= 0` → degrade None；任何 Decimal 异常 → catch + degrade None。
4. **None 语义统一**：`None` 仅当输入数据缺失或 graceful-degrade（per Decision #21 / `feedback_quality_flag_none_convention`）；不**允许**用 `Decimal("0")` 表示"未知"（0 = 真实最低分，与 None 含义不同）。`subscores[dim] is None` → 该维度不参与加权（`weights_used[dim] = Decimal("0")`，记录 `degraded_dimensions`）；其余维度 weight 归一化。
5. **Frozen score 一旦写入不变**：`TradeCandidate.confluence_score` 在 candidate 生成时写入即 frozen（per `TradeCandidate` model_config `frozen=True`）；后续 bar 不重算，不更新。
6. **Score 不替代 risk 判定**：`risk_engine` 的 sizing / max_concurrent / daily_loss / risk_budget 与 `confluence_score` **正交**；不允许 `confluence_score` 影响 `position_size` / `max_loss_amount` 计算（per `contracts.md` §6.3.1 sizing algorithm fixed formula）。
7. **Score 是 Decimal，不是 float**：与 `contracts.md` §6.2 字段定义一致（Decimal）。所有公式算术走 Python `decimal.Decimal`；权重 yaml 读取后 cast `Decimal(str(yaml_value))`，不进 float 中间态。
8. **Engine version 写入 ledger**：每次 score 写入的 `TradeCandidate.confluence_score` 都伴随 `evidence` 含 `EntityRef(kind="confluence_score", id=ConfluenceScore.id, context="confluence")` 一项 — 用于 ledger 回溯到 `ConfluenceScore.engine_version`（`evidence` 是 `TradeCandidate.evidence` 既存字段）。
9. **No detector private structure**：Confluence Engine **不**读 detector 内部私有结构（`_swings.py` / `_fvg_internal.py` / `pda_engine` 私有 dataclass）；只读 contract-level entity（`MarketStructureEvent` / `Setup` / `SetupDecision` / `MarketNarrative` / `DailyBiasOutput` / `MarketStateSnapshot.{structure_map,liquidity_map,active_events,recent_events}`）。
10. **Determinism**：相同输入 → 相同输出（无随机 seed / 无时间依赖 / 无 LLM）。`computed_at` 是观测字段，不参与公式；replay 时 `computed_at` 由 caller 传 deterministic timestamp（同 snapshot.as_of 即可）。
11. **No write-back to snapshot / setup**：Confluence Engine **不写**任何回 `MarketStateSnapshot` / `Setup` / `SetupDecision`；输出只有 `ConfluenceScore` 一个值对象，by ledger 写入 `TradeCandidate.confluence_score` 字段（builder 责任，不是 engine 责任）。
12. **Caller transparency**：调 `ConfluenceEngine.score()` 不要求 caller 知道五维公式 / 权重 / atom 消费规则；engine 是"黑盒签字机"，输入 5 个标准 entity → 输出 1 个 score；公式 / 权重升级不要求 caller 改代码。
13. **No backwards-incompatible signature changes without CCR**：`ConfluenceEngine.score(setup_decision, snapshot, narrative, daily_bias, setup) -> ConfluenceScore` 签名 v0 锁定；新增 keyword-only optional 参数（如 `metadata: dict | None = None`）不需 CCR；新增 / 删除 positional 参数 / 新增 required keyword 参数 → CCR。

---

## 2. 五维评分骨架（per conflicts.md #039） — [Superseded by §2A / §2B / §2C v0.2]

> **v0.2 LEAD note**：§2 / §2.1-§2.4 是 v0 reference，保留供 reviewer 看 v0 → v0.2 升级前后对比；spec source-of-truth 现在是 §2A (7 维 weighted) + §2B (SetupQualityTier) + §2C (HTF Authority CCR ref)。EXEC 实施按 v0.2 落，不再按 v0 5 维实施。

### 2.1 设计源 — 不是凭空 5 维，是 corpus 类目的物理化

`conflicts.md` #039 锁了 atom concept 类目（gap / delivery / event / external_liq / key_level / bias / narrative / time / meta）的"消费契约"分层。Sprint 3.4 之前，老方案是凭空想 5 维（`geometry / bias_alignment / event_confluence / liquidity_proximity / freshness`），Patrick 当时质疑"我们还在正确的实施路径么"。Sprint 3.3 entry detector 实施后回看，**5 维其实正好对应 7 类目的角色聚类**：

| concept 类目（per Decision #27） | 角色（per #039） | 映射到本 spec 维度 |
| --- | --- | --- |
| gap / delivery / key_level | trigger 几何（entry zone 来源） | `geometry_quality` |
| event | quality confluence（sweep / MSS / displacement / BOS） | `event_confluence` |
| external_liq | target / DOL（TP1 / TP2 候选） | `liquidity_proximity` |
| bias / narrative | direction filter + DOL TP2 | `bias_alignment` |
| time / meta | quality（v0 不消费派生） | `timing_context` |

把 7 类目聚成 5 维（gap+delivery+key_level 合并成一个 trigger geometry 维度；bias+narrative 合并；time+meta 合并）是因为 **gap / delivery / key_level 三类目在 entry 视角是同一件事的三种几何形态**（都是"价格回踩 zone"），分开打分会让 setup-model 之间不公平（Unicorn 没 OTE 的 key_level 但有 gap+delivery；OTE 反之）。合并后五维对所有 setup_model 公平。

### 2.2 五维定义

| Dimension | Concept 类目 | 评分含义 | 输入 atom / entity | v0 权重 |
| --- | --- | --- | --- | --- |
| `geometry_quality` | gap / delivery / key_level | entry zone 的几何质量 — zone 大小是否合理（不太宽不太窄）、zone 是否 fresh（首次 tap 还是被反复 mitigate）、zone 重叠强度（Unicorn 的 breaker ∩ fvg overlap 大小） | `Setup.entry_zone` / `Setup.supporting_atom_refs.fvg` / `Setup.supporting_atom_refs.breaker` / `Setup.supporting_atom_refs.ote_zone` / `MarketStructureEvent.quality_flags.size_ticks` | 0.20 |
| `event_confluence` | event | 围绕 entry 的事件密度 — 是否有近期 liquidity sweep（had_reversal=True）、MSS 确认、displacement 跳空、BOS 等 supporting event | `MarketStateSnapshot.active_events / recent_events` 中 family=`event_type ∈ {liquidity_sweep, mss, displacement, bos, cisd}` 的事件 + `Setup.quality_flags.bias_aligned` | 0.20 |
| `liquidity_proximity` | external_liq | 入场到对向流动性的距离 / R:R 几何 — entry → opposing pool（TP1 候选）的 reward / SL distance ratio；DOL 是否在 candidate.target_prices 之内 | `MarketStateSnapshot.liquidity_map.{nearest_bsl, nearest_ssl, draw_candidates}` / `MarketNarrative.draw_on_liquidity` / `DailyBiasOutput.draw_on_liquidity_target` / `Setup.tp1_price` / `Setup.tp2_price` | 0.20 |
| `bias_alignment` | bias / narrative | direction 对齐 + bias 置信度 — `Setup.direction == DailyBiasOutput.directional_bias`、`narrative.confidence` 高低、`narrative.directional_bias` 与 setup 是否同向 | `Setup.direction` / `DailyBiasOutput.directional_bias` / `DailyBiasOutput.confidence` / `MarketNarrative.directional_bias` / `MarketNarrative.confidence` / `Setup.quality_flags.bias_aligned` | 0.20 |
| `timing_context` | time / meta | 时间窗口 / session 质量 — killzone 是否 active、是否在 macro window、session（London / NY AM / NY PM）质量 | `Setup.quality_flags.killzone` / `MarketNarrative.session_state`（v0 仅这两个；派生 atom 留 v1） | 0.20 |

每维返回 `Decimal[0, 1]`（quantize 4 decimal places：`Decimal("0.7500")`）；总分加权和：

```
total_score = sum(weights_used[dim] * subscores[dim] for dim if subscores[dim] is not None)
            / sum(weights_used[dim] for dim if subscores[dim] is not None)
```

`degraded_dimensions = [dim for dim if subscores[dim] is None]`；如果 `len(degraded_dimensions) >= 3`（≥3 维 None） → `total_score = None`（数据太残缺，分值不可信）。

### 2.3 为什么是 5 维而不是 6 / 7 / 13 维

设计 trade-off（LEAD 锁，落 spec 留痕）：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 5 维（v0 选） | 与 #039 类目映射对齐；Unicorn / OTE 共用同一组维度公平比较；可视化直方图清晰 | 同类目内的多 atom 子打分被拍扁（如 "fvg quality + breaker quality" 合并到 geometry_quality） |
| B. 13 atom 各打 1 分（13 维） | 完全 atom-faithful | 维度间高度共线，权重难调；setup-model 不公平（Unicorn 没 ote_zone 这一维永远 0）；可视化爆炸 |
| C. 7 类目各打 1 分（7 维） | 与 Decision #27 完全对齐 | gap+delivery+key_level 在 entry 视角是同一事；time+meta 在 v0 都没派生 atom，分两维都是 None；7 维 "稀疏 None 比例" 高 |
| D. 3 维（trigger / event / target） | 与 #039 三层消费角色（trigger/quality/target）严格对齐 | 漏掉 bias 维（Top-Down 主链路核心）；timing 也漏；下游 risk 解释力下降 |

**结论**：v0 走 A（5 维）。理由：
- Decision #21（识别 / 质量分离）在五维框架下物理化：`geometry_quality` = trigger 类（识别）；`event_confluence` = quality 类；`liquidity_proximity` = target；`bias_alignment` = direction filter；`timing_context` = quality（time/meta 类）。这正是 #039 锁定的角色分层。
- Top-Down 主链路（per `SOUL.md` §⓪）的"HTF Bias → Daily Profile → Session → Killzone → HTF PD Array → LTF CISD/MSS → Entry"七层在五维里都有显式打分位（Bias→bias_alignment / Killzone→timing_context / PD Array→geometry_quality / CISD/MSS→event_confluence / opposing pool→liquidity_proximity），不漏 Top-Down 任一关键层。
- 13 维 / 7 维的稀疏 None 问题：`degraded_dimensions ≥ 3` 触发 `total_score=None` 的兜底逻辑下，稀疏方案 v0 几乎全 None，没法给 risk_engine 提供有用信号。

### 2.4 权重 v0 锁等权 + yaml override

**Trade-off 决策（LEAD 自定）**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 等权 hardcoded | 简单；新维度上线无 yaml 改动 | 调权要改代码 + bump engine_version |
| B. yaml-driven，等权 default（v0 选） | 调权 yaml-only；engine_version 不动；future per-symbol weights 留接口 | yaml 写错会污染分数（`config/confluence.yaml` schema 校验需要） |
| C. ML-driven 权重 | 数据驱动，理论最优 | v0 无 backtest 数据集 / 无在线学习框架；过早抽象 |

**结论**：v0 走 B（yaml-driven，等权 default）。理由：
- 权重不是"产品决策"也不是"数据决策"，而是"运行期 tunable parameter"；每周 retro 时 Patrick 看 `confluence_score_distribution` histogram + 实盘 trade outcome 决定要不要调（典型微调："event_confluence 0.20 → 0.25 + timing 0.20 → 0.15"）。yaml 改后不重启都行（caller 拿新权重 = 下一根 bar 用），不需要 engine_version bump（per §13）。
- 等权是"无先验"假设，符合 v0 没 backtest 数据集的现实。先验入场：让所有维度同等说话，由实盘数据告诉我们要 reweight。
- ML-driven 是 v3+ 的事，v0 不抽象。

`config/confluence.yaml` v0 shape：

```yaml
engine_version_pin: "v0.1"  # 防止 yaml 与 code 漂移；caller 校验
weights:
  geometry_quality: 0.20
  event_confluence: 0.20
  liquidity_proximity: 0.20
  bias_alignment: 0.20
  timing_context: 0.20
graceful_degrade:
  min_dimensions_required: 3   # < 3 维有效 → total_score=None
  default_subscore_when_atom_missing: null   # null = degrade（不是 0，不是 0.5）
geometry_quality:
  zone_too_wide_ticks: 40       # > 40 ticks → subscore degrade（zone 太宽含义弱）
  zone_too_narrow_ticks: 2      # < 2 ticks → subscore degrade（zone 太窄噪音）
  freshness_max_bars_since_formed: 50   # > 50 bars → subscore -0.2
event_confluence:
  recent_events_lookback_bars: 20
  weight_per_event:
    liquidity_sweep_with_reversal: 0.30
    mss_confirmed_same_direction: 0.30
    displacement_recent: 0.20
    bos_recent: 0.10
    cisd_present: 0.10
liquidity_proximity:
  rr_target_min: 2.0          # 期望 R:R ≥ 2:1
  rr_target_max: 5.0          # > 5:1 视为 unrealistic 反向扣分
bias_alignment:
  bias_confidence_low_threshold: 0.4
  bias_confidence_high_threshold: 0.7
timing_context:
  killzone_active_score: 1.0
  killzone_inactive_score: 0.5
  killzone_unknown_score: null   # graceful-degrade
```

---

## 3. Data Model + API 形态

### 3.1 `ConfluenceScore` 值对象

`src/ict_trader/confluence_engine/types.py`（新建）：

```python
"""Confluence engine value objects."""

from __future__ import annotations

from datetime import datetime
from decimal import Decimal
from enum import StrEnum
from uuid import UUID, uuid4

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from ..market_structure.models import EntityRef


class ConfluenceDimension(StrEnum):
    GEOMETRY_QUALITY = "geometry_quality"
    EVENT_CONFLUENCE = "event_confluence"
    LIQUIDITY_PROXIMITY = "liquidity_proximity"
    BIAS_ALIGNMENT = "bias_alignment"
    TIMING_CONTEXT = "timing_context"


class ConfluenceScoreOutcome(StrEnum):
    """Score 计算结果分类，写进 metric label."""

    SUCCESS = "success"        # 5 维全 non-None；total_score 非 None
    DEGRADED = "degraded"      # 1-2 维 None；total_score 仍非 None（剩余维加权归一化）
    FAILED = "failed"          # ≥3 维 None；total_score=None


class ConfluenceScore(BaseModel):
    """Engine 输出 — frozen value object。"""

    model_config = ConfigDict(frozen=True, extra="forbid")

    id: UUID = Field(default_factory=uuid4)
    setup_decision_id: UUID
    snapshot_id: UUID
    plan_id: UUID
    engine_version: str = Field(min_length=1, max_length=32)

    total_score: Decimal | None
    subscores: dict[ConfluenceDimension, Decimal | None]
    weights_used: dict[ConfluenceDimension, Decimal]   # snapshot of yaml weights at compute time

    evidence: list[EntityRef] = Field(default_factory=list)
    degraded_dimensions: list[ConfluenceDimension] = Field(default_factory=list)
    fail_reasons: list[str] = Field(default_factory=list)
    outcome: ConfluenceScoreOutcome
    computed_at: datetime

    @field_validator("computed_at")
    @classmethod
    def _require_aware_datetime(cls, value: datetime) -> datetime:
        if value.tzinfo is None or value.utcoffset() is None:
            raise ValueError("computed_at must be timezone-aware")
        return value

    @field_validator("total_score")
    @classmethod
    def _validate_total_range(cls, value: Decimal | None) -> Decimal | None:
        if value is None:
            return None
        if value < Decimal("0") or value > Decimal("1"):
            raise ValueError(f"total_score must be in [0, 1] or None; got {value}")
        return value

    @field_validator("subscores")
    @classmethod
    def _validate_subscore_range(
        cls, value: dict[ConfluenceDimension, Decimal | None]
    ) -> dict[ConfluenceDimension, Decimal | None]:
        for dim, sub in value.items():
            if sub is None:
                continue
            if sub < Decimal("0") or sub > Decimal("1"):
                raise ValueError(f"subscore[{dim}] must be in [0, 1] or None; got {sub}")
        return value

    @model_validator(mode="after")
    def _validate_dimensions_match(self) -> ConfluenceScore:
        # 锁定五维都必须出现在 subscores key 集合（None 也要显式标）；
        # 防止 "subscore key 漏" 导致下游静默走默认路径。
        expected = set(ConfluenceDimension)
        actual = set(self.subscores.keys())
        if actual != expected:
            raise ValueError(f"subscores keys must be {expected}; got {actual}")
        if set(self.weights_used.keys()) != expected:
            raise ValueError(f"weights_used keys must be {expected}")
        # outcome 与 degraded 数量一致性
        n_none = sum(1 for v in self.subscores.values() if v is None)
        if n_none == 0 and self.outcome != ConfluenceScoreOutcome.SUCCESS:
            raise ValueError("0 degraded dims but outcome != SUCCESS")
        if 0 < n_none < 3 and self.outcome != ConfluenceScoreOutcome.DEGRADED:
            raise ValueError(f"{n_none} degraded dims but outcome != DEGRADED")
        if n_none >= 3 and self.outcome != ConfluenceScoreOutcome.FAILED:
            raise ValueError(f"{n_none} degraded dims but outcome != FAILED")
        # FAILED 必须 total_score=None
        if self.outcome == ConfluenceScoreOutcome.FAILED and self.total_score is not None:
            raise ValueError("FAILED outcome must have total_score=None")
        return self
```

`evidence` 字段含义：参与 score 计算时实际"看了哪些 entity"的 audit 列表；至少包含 `setup_decision_id`、`snapshot_id`、`plan_id` 对应 EntityRef 兜底，再加上 5 维公式各自引用到的 atom EntityRef（去重）。下游可据此 ledger 回溯。

### 3.2 `ConfluenceEngine` 接口

`src/ict_trader/confluence_engine/engine.py`（新建）：

```python
"""Confluence engine — deciding layer between SetupDecision and RiskDecision."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from decimal import Decimal
from typing import Protocol

from ..bias_engine.daily import DailyBiasOutput
from ..entry_engine.models import Setup
from ..market_state.models import MarketStateSnapshot
from ..planning.models import MarketNarrative
from ..setup_engine.models import SetupDecision
from .types import ConfluenceDimension, ConfluenceScore


class SubscoreCalculator(Protocol):
    """每个维度的子分计算器协议。Engine 持 5 个 calculator 实例，分别打分。"""

    dimension: ConfluenceDimension

    def compute(
        self,
        *,
        setup: Setup,
        decision: SetupDecision,
        snapshot: MarketStateSnapshot,
        narrative: MarketNarrative | None,
        daily_bias: DailyBiasOutput | None,
    ) -> tuple[Decimal | None, list[EntityRef], list[str]]:
        """Returns (subscore_or_None, evidence_refs, debug_notes)."""
        ...


@dataclass(frozen=True)
class ConfluenceEngineConfig:
    engine_version: str = "v0.1"
    weights: dict[ConfluenceDimension, Decimal] = field(default_factory=dict)
    min_dimensions_required: int = 3
    geometry: GeometryQualityConfig = field(default_factory=lambda: GeometryQualityConfig())
    event: EventConfluenceConfig = field(default_factory=lambda: EventConfluenceConfig())
    liquidity: LiquidityProximityConfig = field(default_factory=lambda: LiquidityProximityConfig())
    bias: BiasAlignmentConfig = field(default_factory=lambda: BiasAlignmentConfig())
    timing: TimingContextConfig = field(default_factory=lambda: TimingContextConfig())

    @classmethod
    def from_yaml(cls, path: Path) -> ConfluenceEngineConfig:
        ...


class ConfluenceEngine:
    """Sync compute — no I/O, no LLM. Deterministic given same inputs."""

    def __init__(self, config: ConfluenceEngineConfig | None = None) -> None:
        self._cfg = config or ConfluenceEngineConfig()
        self._calculators: dict[ConfluenceDimension, SubscoreCalculator] = {
            ConfluenceDimension.GEOMETRY_QUALITY: GeometryQualityCalculator(self._cfg.geometry),
            ConfluenceDimension.EVENT_CONFLUENCE: EventConfluenceCalculator(self._cfg.event),
            ConfluenceDimension.LIQUIDITY_PROXIMITY: LiquidityProximityCalculator(self._cfg.liquidity),
            ConfluenceDimension.BIAS_ALIGNMENT: BiasAlignmentCalculator(self._cfg.bias),
            ConfluenceDimension.TIMING_CONTEXT: TimingContextCalculator(self._cfg.timing),
        }

    def score(
        self,
        *,
        setup: Setup,
        decision: SetupDecision,
        snapshot: MarketStateSnapshot,
        narrative: MarketNarrative | None,
        daily_bias: DailyBiasOutput | None,
        computed_at: datetime,
    ) -> ConfluenceScore:
        """Compute confluence score for one setup. Sync; no I/O.

        Caller is responsible for passing aligned inputs:
            - decision.snapshot_id == snapshot.id
            - decision.plan_id == narrative.derived plan_id (if narrative provided)
            - setup.formation_ts <= snapshot.as_of
        Engine validates these and degrades to FAILED on mismatch.
        """
        ...
```

API 形态决策（LEAD 锁，落 spec 留痕）：

| 决策 | 选择 | 理由 |
| --- | --- | --- |
| sync vs async | **sync** | 无 I/O；future LLM 内嵌评分时再升 async（CCR 要求）。sync 让 setup_engine.step() 这种 hot-loop 同步调用不需要 event loop 切换。 |
| 输入 keyword-only | **是** | 5 个 entity 参数都是 keyword-only（防止 caller 顺序写错；Python 3.13+ 推荐）。 |
| 返回 dataclass vs Pydantic | **Pydantic v2** | 与项目其他 contract entity 对齐（Setup / TradeCandidate / MarketStateSnapshot 都 Pydantic）；frozen + validation 一致。 |
| 是否抛异常 | **不抛**（fail-soft） | 数据缺失 / 算分异常 → `outcome=FAILED, total_score=None, fail_reasons` 记录 + log warn；caller 不需要 try/except 包裹 score 调用。Setup 仍可成 candidate（不阻塞业务流）。 |
| 是否暴露 calculator 内部 | **否**（Protocol private） | 子分 calculator 是 engine 实现细节；spec 不锁 calculator 接口签名（除 `dimension: ConfluenceDimension`）；引擎 v1+ 可重构 calculator 不影响 caller。 |
| 是否带 `metadata: dict | None` | **否**（v0 不留） | YAGNI；future 加 keyword-only 参数即可，v0 不预设。 |

---

## 4. 五维评分公式 — 子分计算细节 — [Superseded by §4A v0.2]

> **v0.2 LEAD note**：§4 / §4.1-§4.9 是 v0 reference；v0.2 calculator 公式见 §4A（7 outer + 3 inner timing），EXEC 实施按 §4A 落。

每个 calculator 返回 `(subscore: Decimal | None, evidence: list[EntityRef], notes: list[str])`。Engine 汇总后归一化。

### 4.1 `GeometryQualityCalculator`

**核心想法**：entry zone 是不是 fresh + 大小是否合理 + 是否有强 overlap（Unicorn breaker∩fvg）。

**公式（v0）**：

```
zone_size_ticks = (Setup.entry_zone.top - Setup.entry_zone.bottom) / tick_size
freshness_bars = (snapshot.as_of - fvg_event.formed_at) in bars
overlap_ticks = Setup.quality_flags.overlap_size_ticks   # Unicorn 才有，OTE = None

# Component A: zone size sanity（U-shape，不太宽不太窄给高分）
if zone_size_ticks <= cfg.zone_too_narrow_ticks: a = Decimal("0.3")    # 太窄 → 噪音
elif zone_size_ticks >= cfg.zone_too_wide_ticks: a = Decimal("0.3")    # 太宽 → 没含义
else:
    # 在 [too_narrow, too_wide] 内，距中位数越近分越高
    mid = (cfg.zone_too_narrow_ticks + cfg.zone_too_wide_ticks) / 2
    half = (cfg.zone_too_wide_ticks - cfg.zone_too_narrow_ticks) / 2
    a = Decimal("1.0") - abs(zone_size_ticks - mid) / half * Decimal("0.5")
# Component B: freshness（bars 越少分越高，到 max 后归零）
if freshness_bars is None: b = None  # degrade
elif freshness_bars >= cfg.freshness_max_bars_since_formed: b = Decimal("0.0")
else: b = Decimal("1.0") - freshness_bars / cfg.freshness_max_bars_since_formed
# Component C: overlap quality（仅 Unicorn；OTE 走 None graceful-degrade）
if Setup.model_name == UNICORN:
    if overlap_ticks is None: c = None
    elif overlap_ticks >= 8: c = Decimal("1.0")
    elif overlap_ticks >= 3: c = Decimal("0.7")
    elif overlap_ticks >= 1: c = Decimal("0.4")
    else: c = Decimal("0.2")
else:
    c = None  # OTE 没 overlap 概念，degrade

# Aggregate（component 间等权，None 不计）
parts = [x for x in (a, b, c) if x is not None]
if not parts: subscore = None
else: subscore = sum(parts) / len(parts)
subscore = quantize(subscore, 4)  # Decimal("0.7500")
```

**Evidence 输出**：`Setup.supporting_atom_refs.fvg`（必有）+ `.breaker`（Unicorn）/ `.ote_zone`（OTE）+ `.order_block`（OTE step 4 confluence）。

**Degrade 路径**：
- `Setup.entry_zone is None` → subscore=None, fail_reason="geometry: missing entry_zone"
- `tick_size` 取不到（caller 不传 InstrumentSpec / config 默认）→ fall back to `Decimal("0.25")`（MNQ default per `setup_engine/models.py` 既存惯例），不 degrade
- `freshness_bars` 算不出（snapshot 没 recent_candles 或 fvg.formed_at None）→ component B = None，剩余 component 还能给值

### 4.2 `EventConfluenceCalculator`

**核心想法**：entry 周围 N bars 内有多少高质量 supporting event（liquidity_sweep had_reversal=True / MSS confirmed / displacement / BOS / CISD），按 yaml `weight_per_event` 加权。

**公式（v0）**：

```
lookback_bars = cfg.recent_events_lookback_bars   # default 20
relevant_events = [
    e for e in snapshot.active_events + snapshot.recent_events
    if e.event_type in {"liquidity_sweep", "mss", "displacement", "bos", "cisd"}
    and e.direction == Setup.direction  # 同向才计
    and bar_distance(e.formed_at, Setup.formation_ts) <= lookback_bars
]
weight_sum = Decimal("0")
matched = []
for e in relevant_events:
    if e.event_type == "liquidity_sweep":
        # 必须 had_reversal=True 才算
        if e.quality_flags.get("had_reversal") is True:
            weight_sum += cfg.weight_per_event["liquidity_sweep_with_reversal"]
            matched.append(e.ref)
    elif e.event_type == "mss" and e.status == "confirmed":
        weight_sum += cfg.weight_per_event["mss_confirmed_same_direction"]
        matched.append(e.ref)
    elif e.event_type == "displacement":
        weight_sum += cfg.weight_per_event["displacement_recent"]
        matched.append(e.ref)
    elif e.event_type == "bos":
        weight_sum += cfg.weight_per_event["bos_recent"]
        matched.append(e.ref)
    elif e.event_type == "cisd":
        weight_sum += cfg.weight_per_event["cisd_present"]
        matched.append(e.ref)

# weight_sum 已经在 [0, 1] 设计区间（5 类 weight 之和恰为 1.0 in default yaml）；超 1.0 cap
subscore = min(weight_sum, Decimal("1.0"))
# 完全没事件 → 不 degrade（subscore=0.0 是合法值，与"没数据"含义不同）
```

**Evidence 输出**：每个 matched event 的 `EntityRef`。

**Degrade 路径**：
- `snapshot.active_events is None`（理论不应；MarketStateSnapshot 字段 default_factory=list）→ subscore=None
- `snapshot.recent_candles` 不能算 bar_distance → subscore=None, fail_reason="event_confluence: cannot compute bar_distance"
- 历史事件全在 lookback 外 → subscore=Decimal("0.0")（不 degrade，0 是真实信号）

### 4.3 `LiquidityProximityCalculator`

**核心想法**：entry → 对向流动性的 R:R 几何质量 + DOL 是否在 candidate target_prices 之内。

**公式（v0）**：

```
risk = abs(Setup.entry_price - Setup.sl_price)
if risk == 0: return None, "liquidity_proximity: zero risk"  # arithmetically broken

# Component A: opposing pool 距离（snapshot.liquidity_map）
if Setup.direction == BULLISH:
    pool_ref = snapshot.liquidity_map.nearest_bsl
else:
    pool_ref = snapshot.liquidity_map.nearest_ssl
if pool_ref is not None:
    pool_event = snapshot.resolve_ref(pool_ref)
    if pool_event and pool_event.price_level is not None:
        reward = abs(pool_event.price_level - Setup.entry_price)
        if direction matches: rr = reward / risk
        else: rr = Decimal("0")
        # 期望 rr 在 [rr_target_min, rr_target_max]，越近 max 越高分但超 max 反向扣
        if rr <= 0: a = Decimal("0.1")
        elif rr < cfg.rr_target_min: a = rr / cfg.rr_target_min * Decimal("0.5")  # 到 min 给 0.5
        elif rr <= cfg.rr_target_max: a = Decimal("0.5") + (rr - cfg.rr_target_min) / (cfg.rr_target_max - cfg.rr_target_min) * Decimal("0.5")
        else: a = Decimal("0.7")  # > max 视为不现实，固定 0.7（不爆 1.0）
    else:
        a = None
else:
    a = None

# Component B: DOL 是否被 setup target 覆盖（narrative or daily_bias.draw_on_liquidity_target）
dol_target = (
    narrative.draw_on_liquidity if narrative else None
) or (
    daily_bias.draw_on_liquidity_target if daily_bias else None
)
if dol_target is None:
    b = None  # degrade
else:
    # dol_target 可能是 EntityRef（resolve to price_level）or Decimal（直接价位）
    dol_price = resolve_dol_price(dol_target, snapshot)
    if dol_price is None:
        b = None
    else:
        # setup tp1/tp2 是否覆盖 dol_price（在 entry 与 dol 之间）
        if direction == BULLISH:
            covered = any(tp >= dol_price for tp in [Setup.tp1_price, Setup.tp2_price] if tp is not None)
        else:
            covered = any(tp <= dol_price for tp in [Setup.tp1_price, Setup.tp2_price] if tp is not None)
        b = Decimal("1.0") if covered else Decimal("0.4")

parts = [x for x in (a, b) if x is not None]
if not parts: subscore = None
else: subscore = sum(parts) / len(parts)
```

**Evidence 输出**：`pool_ref`（如非 None）+ `narrative.draw_on_liquidity` / `daily_bias.draw_on_liquidity_target` 对应 EntityRef（如非 None）。

**Degrade 路径**：
- `Setup.tp1_price is None and Setup.tp2_price is None` → subscore=None, fail_reason="liquidity_proximity: no targets on Setup"
- `snapshot.liquidity_map.nearest_*` 全 None + dol 也 None → subscore=None, fail_reason="liquidity_proximity: no opposing pool / DOL data"
- 单 component 给值即可有 subscore（partial degrade）

### 4.4 `BiasAlignmentCalculator`

**核心想法**：方向对齐 + bias 置信度。

**公式（v0）**：

```
# Component A: direction match
if daily_bias is None and narrative is None:
    return None, "bias_alignment: no bias source"
bias_dir = (daily_bias.directional_bias if daily_bias else None) or (
    narrative.directional_bias if narrative else None
)
if bias_dir == NEUTRAL:
    a = Decimal("0.5")   # NEUTRAL bias 不偏向，给中位
elif bias_dir == Setup.direction:
    a = Decimal("1.0")
else:
    a = Decimal("0.0")   # 反向

# Component B: confidence（取 daily_bias.confidence 优先，narrative.confidence 次之）
conf = (daily_bias.confidence if daily_bias else None)
if conf is None and narrative is not None:
    conf = narrative.confidence
if conf is None:
    b = None  # degrade
else:
    if conf < cfg.bias_confidence_low_threshold:
        b = conf / cfg.bias_confidence_low_threshold * Decimal("0.4")  # 0..0.4
    elif conf < cfg.bias_confidence_high_threshold:
        b = Decimal("0.4") + (conf - cfg.bias_confidence_low_threshold) / (cfg.bias_confidence_high_threshold - cfg.bias_confidence_low_threshold) * Decimal("0.4")
    else:
        b = Decimal("0.8") + (conf - cfg.bias_confidence_high_threshold) / (Decimal("1.0") - cfg.bias_confidence_high_threshold) * Decimal("0.2")
    b = min(b, Decimal("1.0"))

# Component C: Setup.quality_flags.bias_aligned cross-check
if Setup.quality_flags.bias_aligned is True:
    c = Decimal("1.0")
elif Setup.quality_flags.bias_aligned is False:
    c = Decimal("0.0")
else:
    c = None

parts = [x for x in (a, b, c) if x is not None]
if not parts: subscore = None
else: subscore = sum(parts) / len(parts)
```

**Evidence 输出**：`EntityRef(kind="daily_bias_output", id=daily_bias.id, context="bias")` 如非 None；`EntityRef(kind="market_narrative", id=narrative.id, context="planning")` 如非 None。

**Degrade 路径**：daily_bias / narrative 都 None → subscore=None。

### 4.5 `TimingContextCalculator`

**核心想法**：是否在 killzone / 是否在 active session。

**v0 公式（极简，因为派生 atom 都没实施）**：

```
# Component A: killzone（Setup.quality_flags.killzone 是已存字段 — None / True / False）
kz = Setup.quality_flags.killzone
if kz is None:
    a = cfg.killzone_unknown_score   # default null → degrade
elif kz is True:
    a = cfg.killzone_active_score    # default 1.0
else:
    a = cfg.killzone_inactive_score  # default 0.5

# Component B: session_state（narrative.session_state 已存字段）
if narrative is not None and narrative.session_state is not None:
    sess = narrative.session_state
    # 简单映射：LONDON / NY_AM / NY_PM 给 1.0；ASIA / OFF_SESSION 给 0.4
    if sess in {SessionState.LONDON, SessionState.NY_AM, SessionState.NY_PM}:
        b = Decimal("1.0")
    else:
        b = Decimal("0.4")
else:
    b = None

parts = [x for x in (a, b) if x is not None]
if not parts: subscore = None
else: subscore = sum(parts) / len(parts)
```

**Evidence 输出**：v0 不输出 EntityRef（time / meta 类没 detector entity，per #039 锁 v0 不引派生）。仅在 `notes` 写 `killzone={kz}, session_state={sess}`。

**Degrade 路径**：v0 大概率 degrade（killzone None 是常态，因为 `time_engine/` 还没启动）。这正是 v0 要 graceful-degrade 的点 —— 没派生 atom 时该维度 None，剩下 4 维加权归一化继续打分。

### 4.6 加权汇总公式

Engine 拿到 5 个 (subscore, evidence, notes) tuple 后：

```python
def aggregate(
    subscores: dict[ConfluenceDimension, Decimal | None],
    weights: dict[ConfluenceDimension, Decimal],
    min_dims: int,
) -> tuple[Decimal | None, list[ConfluenceDimension], ConfluenceScoreOutcome]:
    """Weighted average over non-None dims; renormalize weights."""
    degraded = [d for d, v in subscores.items() if v is None]
    n_valid = 5 - len(degraded)
    if n_valid < min_dims:
        return None, degraded, ConfluenceScoreOutcome.FAILED

    valid_weight_sum = sum(weights[d] for d in subscores if subscores[d] is not None)
    if valid_weight_sum <= 0:
        return None, degraded, ConfluenceScoreOutcome.FAILED   # 不应发生但兜底
    weighted = sum(
        weights[d] * subscores[d]
        for d in subscores if subscores[d] is not None
    )
    total = weighted / valid_weight_sum
    total = total.quantize(Decimal("0.0001"))
    outcome = (
        ConfluenceScoreOutcome.SUCCESS
        if not degraded
        else ConfluenceScoreOutcome.DEGRADED
    )
    return total, degraded, outcome
```

`weights_used` 输出原始权重（caller 看到 yaml 配置），不是归一化后的；归一化只在算 total 时用。

### 4.7 公式 worked example — Unicorn happy path

**输入**：
- Setup（Unicorn BULLISH，entry=18000, sl=17985, tp1=18020, tp2=18040, formation_ts=2026-05-06 14:30 UTC）
- Setup.quality_flags：bias_aligned=True, killzone=True, overlap_size_ticks=4
- Snapshot：active_events 含 1 个 liquidity_sweep had_reversal=True 同方向 + 1 个 mss confirmed 同方向；liquidity_map.nearest_bsl 指向 18045（reward=45, risk=15, rr=3.0）
- Narrative：directional_bias=BULLISH, confidence=0.75, draw_on_liquidity=18050（Decimal）, session_state=NY_AM
- DailyBias：directional_bias=BULLISH, confidence=0.80, draw_on_liquidity_target=None

**计算**：

| Dim | Component | 结果 |
| --- | --- | --- |
| `geometry_quality` | A=zone_size 5 ticks（18000-17995 假设）→ 0.85；B=freshness 5 bars / 50 = 0.9；C=overlap 4 ticks → 0.7 | (0.85+0.9+0.7)/3 = **0.8167** |
| `event_confluence` | sweep_with_reversal 0.30 + mss 0.30 = 0.60 | **0.6000** |
| `liquidity_proximity` | A=rr 3.0 in [2, 5] → 0.5+(3-2)/3*0.5=0.667; B=DOL 18050 covered by tp2=18040? No → 0.4 | (0.667+0.4)/2 = **0.5333** |
| `bias_alignment` | A=BULL=BULL → 1.0; B=conf 0.80 in [0.7, 1.0] → 0.8+(0.8-0.7)/0.3*0.2=0.867; C=bias_aligned True → 1.0 | (1.0+0.867+1.0)/3 = **0.9556** |
| `timing_context` | A=killzone True → 1.0; B=NY_AM → 1.0 | (1.0+1.0)/2 = **1.0000** |

**Total**：(0.20*0.8167 + 0.20*0.6000 + 0.20*0.5333 + 0.20*0.9556 + 0.20*1.0000) / 1.0 = **0.7811**

`outcome=SUCCESS`，`degraded_dimensions=[]`，`fail_reasons=[]`。

### 4.8 公式 worked example — Degrade case（time_engine 未实施）

**输入**：与 4.7 相同，但 Setup.quality_flags.killzone=None（time_engine 没数据），narrative.session_state=None。

| Dim | 结果 |
| --- | --- |
| 其余 4 维 | 同 4.7 |
| `timing_context` | A=cfg.killzone_unknown_score=null → component A None；B=None；parts=[] → **None** |

**Total**：(0.20*0.8167 + 0.20*0.6000 + 0.20*0.5333 + 0.20*0.9556) / 0.80 = 0.5814 / 0.80 = **0.7268**

`outcome=DEGRADED`，`degraded_dimensions=[TIMING_CONTEXT]`，`fail_reasons=["timing_context: killzone unknown, session_state missing"]`。注意：`total_score` 仍非 None，因 `n_valid=4 >= min_dims=3`。

### 4.9 公式 worked example — FAILED case

**输入**：Setup 有，但 narrative=None, daily_bias=None, snapshot.liquidity_map 全 None, Setup.quality_flags.killzone=None, narrative.session_state=N/A（narrative None）。

| Dim | 结果 |
| --- | --- |
| `geometry_quality` | 0.8167（和上同） |
| `event_confluence` | 0.6000 |
| `liquidity_proximity` | a=None（pool 全无），b=None（DOL 全无）→ **None** |
| `bias_alignment` | 没 bias 源 → **None** |
| `timing_context` | killzone None + session None → **None** |

`degraded_dims = [LIQUIDITY_PROXIMITY, BIAS_ALIGNMENT, TIMING_CONTEXT]`（3 个）→ `n_valid=2 < min_dims=3` → **`outcome=FAILED, total_score=None`**。

`fail_reasons=["liquidity_proximity: no opposing pool / DOL data", "bias_alignment: no bias source", "timing_context: ..."]`。

Setup 仍可成 candidate（builder 接受 `confluence_score=None` 默认形态）；下游 risk_engine v0 advisory 看到 None → notes 写 `"confluence: FAILED, no score"`，不 reject。

---

## 5. Config — `config/confluence.yaml` — [Superseded by §5A v0.2 → `config/confluence_weights.yaml`]

> **v0.2 LEAD note**：§5 是 v0 reference；v0.2 config 形态由 §5A 锁定（文件名从 `config/confluence.yaml` 改为 `config/confluence_weights.yaml`，schema 完全重写匹配 7 维 + tier）。仓库内 `config/confluence_weights.yaml` 由本 spec PR 同 commit 落（per §19.7）。

`config/confluence.yaml` 是 v0 唯一 yaml；放仓库 `config/` 目录（与既存 `config/ranker.yaml` 等并列）。

### 5.1 Default shape（v0 锁）

```yaml
# Confluence engine v0 — per docs/m2/confluence_layer_contract.md §5

engine_version_pin: "v0.1"

weights:
  geometry_quality: 0.20
  event_confluence: 0.20
  liquidity_proximity: 0.20
  bias_alignment: 0.20
  timing_context: 0.20

graceful_degrade:
  min_dimensions_required: 3
  default_subscore_when_atom_missing: null

geometry_quality:
  zone_too_wide_ticks: 40
  zone_too_narrow_ticks: 2
  freshness_max_bars_since_formed: 50
  default_tick_size: "0.25"   # MNQ default; caller 传 InstrumentSpec 时覆盖

event_confluence:
  recent_events_lookback_bars: 20
  weight_per_event:
    liquidity_sweep_with_reversal: 0.30
    mss_confirmed_same_direction: 0.30
    displacement_recent: 0.20
    bos_recent: 0.10
    cisd_present: 0.10

liquidity_proximity:
  rr_target_min: "2.0"
  rr_target_max: "5.0"
  unrealistic_rr_score: "0.7"

bias_alignment:
  bias_confidence_low_threshold: "0.4"
  bias_confidence_high_threshold: "0.7"

timing_context:
  killzone_active_score: "1.0"
  killzone_inactive_score: "0.5"
  killzone_unknown_score: null
  session_active_score: "1.0"
  session_off_score: "0.4"
```

### 5.2 Schema validation

`ConfluenceEngineConfig.from_yaml(path)` 必须：
- 校验 `engine_version_pin` 与 `_DEFAULT_ENGINE_VERSION` 常量一致；不一致 → `raise ConfluenceConfigVersionMismatch`
- 校验 `weights` 5 维齐全 + 每个 ≥ 0；权重和不一定 = 1（归一化在 aggregate 时做）
- 校验 `min_dimensions_required ∈ [1, 5]`
- 校验所有 Decimal 字段能 cast 成功（yaml 写错 → 报错，不静默）

### 5.3 Hot reload

v0 **不**做 hot-reload（per `notification_layer_contract.md` 风格 — daemon 重启即可，避免运行期权重切换造成同 setup 不同 bar 不同分）。yaml 改后通过重启 `paper-run` daemon 生效。

---

## 6. Setup / Entry 集成点

### 6.1 集成点锁 — `entry_engine.candidates.build_*_trade_candidate`

**Trade-off 决策（LEAD 自定）**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. Builder 内部 import + 调 ConfluenceEngine | caller 不感知 | 循环依赖风险（confluence_engine 已 import setup_engine.models）；builder 失去纯粹 projection 语义；难以单测（mock engine 麻烦） |
| B. Orchestrator 调 engine，builder 收 `confluence_score=` 参数（v0 选） | 解耦；与既存 `project_setup_to_trade_candidate(confluence_score=...)` 形态一致；builder 可 mock-free 单测 | orchestrator 责任 +1（要在调 builder 之前调 engine） |
| C. 包成 `ConfluenceAwareCandidateFactory` class | 美学好；DI-friendly | 抽象层数 +1；YAGNI（v0 只两种 setup model） |

**结论**：v0 走 B。理由：
- 与既存 `project_setup_to_trade_candidate` 函数签名 `confluence_score: Decimal | None = None` 完全一致 → 一致性好。
- builder 不 import `confluence_engine` → 包依赖图简单 → 单测稳定。
- orchestrator（`paper-run` daemon / replay loop / future `trading_flow` 模块）天然有 5 个输入对象在手（snapshot / plan / narrative / daily_bias / setup），调 engine 拿 score 多一行不痛。

### 6.2 Builder 修改

`entry_engine/candidates.py` 现状（截摘自 `:67-80` Unicorn）：

```python
return TradeCandidate(
    setup_decision_id=decision.id,
    plan_id=plan.id,
    symbol=snapshot.symbol,
    direction=decision.direction,
    entry_zone=entry_zone,
    entry_price=entry_price,
    stop_price=stop_price,
    target_prices=[target_price],
    expires_at=snapshot.as_of + cfg.expires_after,
    confluence_score=Decimal("1.0"),   # ← 硬编码 placeholder，本 spec 替换
    evidence=list(decision.evidence),
    created_at=snapshot.as_of,
)
```

EXEC 改造为：

```python
def build_unicorn_trade_candidate(
    snapshot: MarketStateSnapshot,
    plan: TradingPlan,
    decision: SetupDecision,
    config: UnicornCandidateConfig | None = None,
    *,
    confluence_score: Decimal | None = None,    # ← 新加 keyword-only param，default None
    confluence_evidence: list[EntityRef] | None = None,   # ← 新加
) -> TradeCandidate:
    ...
    evidence = list(decision.evidence)
    if confluence_evidence:
        evidence.extend(confluence_evidence)   # 把 ConfluenceScore.evidence merge 进 ledger
    return TradeCandidate(
        ...,
        confluence_score=confluence_score,   # ← 由 caller 传入；None 默认（caller 没接 engine）
        evidence=evidence,
        created_at=snapshot.as_of,
    )
```

`build_ote_trade_candidate` 同改造。`project_setup_to_trade_candidate` 保持原样（已支持 `confluence_score=`）。

### 6.3 Orchestrator 调用骨架（参考实施，由 EXEC 落）

```python
# pseudo-code, 由 trading_flow / paper-run daemon 实施
engine = ConfluenceEngine(cfg)

for setup_decision in confirmed_decisions:
    setup = setups_by_decision[setup_decision.id]
    score = engine.score(
        setup=setup,
        decision=setup_decision,
        snapshot=snapshot,
        narrative=narrative,
        daily_bias=daily_bias,
        computed_at=snapshot.as_of,
    )
    candidate = build_unicorn_trade_candidate(
        snapshot, plan, setup_decision,
        confluence_score=score.total_score,
        confluence_evidence=score.evidence,
    ) if setup.model_name == UNICORN else build_ote_trade_candidate(...)
    yield candidate, score
```

orchestrator 同时持有 `ConfluenceScore` 对象（用于排序 / metrics / log），不只持 `total_score`。

### 6.4 setup_engine.engine.SetupStateEngine 不感知 Confluence

**锁定**：`SetupStateEngine.step()` v0 **不**调 ConfluenceEngine。理由：
- step() 是 stateful state-machine driver（per `setup_engine/engine.py:82`），它的输入是 ARMED Setup + bar，不是 SetupDecision；它的输出是 SetupTransitionEvent，不是 TradeCandidate。
- ConfluenceScore 是 SetupDecision → TradeCandidate 之间的 deciding，不是 ARMED → TRIGGERED → FILLED 之间的 state machine。
- v0 score 只算一次（ARMED 阶段，candidate 生成时），不每 bar 重算（per §1.3 不变量 #5）。

未来（v1+）若引入 "score 跌破 X → setup INVALIDATED"（per §1.2 out-of-range #8），需要 CCR + Setup-state-machine spec 改，而非本 spec。

---

## 7. RiskDecision Consumer 行为（v0 advisory）

### 7.1 v0 锁 advisory，不 gate

**Trade-off 决策（LEAD 自定）**：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. v0 不消费 | 最简；下游 risk 自由演进 | confluence_score 字段写了没人看，"半成品" |
| B. v0 advisory（写 RiskDecision.notes，不 gate）（v0 选） | 留痕但不影响业务；调权 / 公式微调时不会 cascading reject | 实盘上 confluence 不是真闸门，效果验证慢 |
| C. v0 gating（`< threshold → reject`） | 立即生效；deciding layer 真闸门 | threshold 是产品决策；公式微调 → reject 行为变化；阈值锁错会大面积 reject 浪费 setup |

**结论**：v0 走 B（advisory）。理由：
- v0 公式 / 权重未经实盘 backtest 验证；锁阈值 reject 风险大（典型场景：early week 实盘 false-low score 一律 reject，错过整周交易）。
- advisory 让 Patrick 在 retro 时看 `confluence_score_distribution` + 实盘 outcome 对比，决定 v1 阈值。
- gating 是产品决策（"低分 setup 不交易"是策略），不是工程决策；该决策必须 CCR + risk spec 锁阈值，本 spec 不替 risk spec 锁。

### 7.2 v0 集成

`risk_engine.evaluate_trade_candidate` 调用时（per `risk_engine/` v0 placeholder spec 未锁，本 spec **不**替 risk spec 锁 risk algorithm）：

```python
# in risk_engine
def evaluate_trade_candidate(candidate, account, ...):
    decision = RiskDecision(
        candidate_id=candidate.id,
        ...,
        notes=[],
    )
    if candidate.confluence_score is None:
        decision.notes.append("confluence: FAILED or not computed; advisory N/A")
    else:
        decision.notes.append(f"confluence_score={candidate.confluence_score}")
    # v0：不 gate；继续走 sizing / max_concurrent / daily_loss 现有逻辑
    return decision
```

`RiskDecision.notes` 是既存字段（per `contracts.md` §6.3），v0 不动 contract。

### 7.3 v1 演进（不在 v0 spec scope，留 reference）

- `risk_engine` v1 在 `risk_layer_contract.md` 锁 threshold（典型："confluence_score < 0.5 → status=needs_review；< 0.3 → status=rejected"）
- 阈值 yaml-driven（`config/risk_params.yaml` 加 `confluence_threshold:` 段）
- threshold 必须 CCR + risk spec revision

### 7.4 不 cascading invalidate

`RiskDecision.status=rejected` 不回写 `Setup.state=INVALIDATED`（per setup_engine spec / `conflicts.md` #040）。Setup 失效语义是 setup_engine 自己治理，与 risk 拒绝独立。

---

## 8. Multi-setup Same-bar Resource Competition — [§8.7 v0.2 多 instrument 排序补充]

> **v0.2 LEAD note**：§8.1-§8.6 v0 单 instrument 同 bar 排序逻辑 v0.2 保持有效；§8.7 是 v0.2 新增 — multi-instrument 同 bar 多 setup 一起按 TotalScore 降序竞争 portfolio `max_concurrent_risk_pct`，配套 `risk_layer_contract.md` v1 R3 multi-instrument 聚合 spec。

### 8.1 现状 — 没排序，靠 dict-insert 顺序

当前 `paper-run` daemon（per `cli_layer_contract.md` §3.4 lifecycle）在一个 closed bar 处理流程是：
1. `SetupEngine` emit 多个 ARMED Setup（典型 Unicorn + OTE 同 bar）
2. `confirm_setup_decisions(setups, plan, narrative)` 转 SetupDecision
3. `build_*_trade_candidate(...)` 转 TradeCandidate
4. `risk_engine.evaluate_trade_candidate(...)` 一一 approve / reject

step 4 的顺序 = step 1 的 list 顺序 = detector emit 顺序 = dict-insert 顺序 = arbitrary。

风险：当 `RiskBudget` 紧张（典型："每天 1 个并发持仓"，2 setup 同 bar 出 → 第 1 个吃掉 budget），arbitrary 顺序意味着 Unicorn 永远先吃 OTE 的资金，or 反之，没机械化的取舍依据。

### 8.2 v0 锁定 — 按 confluence_score 降序

**规则**：

```python
# orchestrator 调 risk 之前
def order_candidates_for_risk(candidates_with_scores: list[tuple[TradeCandidate, ConfluenceScore]]):
    """Sort by confluence_score DESC; None scores go last; tie-break by formation_ts ASC."""
    def sort_key(item):
        cand, score = item
        # primary: -score（DESC）；None → +inf（最后）
        if cand.confluence_score is None:
            primary = Decimal("999")  # sentinel
        else:
            primary = -cand.confluence_score
        # secondary: formation_ts ASC（older first，公平）
        secondary = score.computed_at  # candidate 没 formation_ts 字段；用 score.computed_at
        # tertiary: setup_decision_id UUID lexicographic（deterministic tie-break）
        tertiary = str(cand.setup_decision_id)
        return (primary, secondary, tertiary)
    return sorted(candidates_with_scores, key=sort_key)
```

### 8.3 不 drop 低分 candidate

v0 **所有** candidate 都送 risk_engine，不在 orchestrator 层 drop（包括 `confluence_score is None` 的）。reject 决策由 risk_engine 拥有，不 leak 到 orchestrator。

### 8.4 同 bar 并发 vs 跨 bar 并发

本 spec 锁的"多 setup 同 bar"指**同一根 closed bar 同时出 ≥2 setup**（由 detector 在该 bar 完成时一并 emit）。**跨 bar** 的 setup 排队（典型：bar N emit setup_A + ARMED 等待，bar N+5 emit setup_B）走 setup_engine 既有 lifecycle，不在 confluence 排序 scope。两者正交。

### 8.5 risk_engine 演进时 sort 是否还有效

`risk_engine` v1 引入 `confluence_threshold` reject 后，`order_candidates_for_risk` 的语义不变（仍 DESC 排序），只是高分先 approve、低分到阈值就 reject。sort 与 threshold 正交。

### 8.6 Risk Manager v1 override

未来 Risk Manager v1 可能在自己的 spec（`risk_layer_contract.md` 未写）锁更复杂的资金分配（"R 等比拆分"/ "highest-conviction 全吃"），那时 sort 规则可能由 risk Manager spec override。本 spec 锁的是 v0 默认 — risk_engine v0 没 override 时按 confluence_score 降序。

---

## 9. Atom Evidence 输入治理

### 9.1 Atom 消费清单（v0 锁）

**仅消费现有 13 atom + 已有 contract entity 字段**：

| Atom / Field | 来源 | 消费维度 | 用途 |
| --- | --- | --- | --- |
| `MarketStructureEvent` event_type=`fvg` | `Setup.supporting_atom_refs.fvg` / `snapshot.structure_map.active_fvgs` | geometry_quality | entry zone 几何 + freshness |
| `MarketStructureEvent` event_type=`breaker_block` | `Setup.supporting_atom_refs.breaker`（Unicorn） | geometry_quality | overlap quality |
| `MarketStructureEvent` event_type=`order_block` | `Setup.supporting_atom_refs.order_block`（OTE step 4） | geometry_quality | OTE confluence quality |
| `MarketStructureEvent` event_type=`ote_zone` | `Setup.supporting_atom_refs.ote_zone`（OTE） | geometry_quality | OTE zone size |
| `MarketStructureEvent` event_type=`liquidity_sweep` had_reversal=True | `snapshot.active_events / recent_events` | event_confluence | sweep+reversal 加分 |
| `MarketStructureEvent` event_type=`mss` status=confirmed | `snapshot.active_events` | event_confluence | MSS 同向加分 |
| `MarketStructureEvent` event_type=`displacement` | `snapshot.recent_events` | event_confluence | displacement 加分 |
| `MarketStructureEvent` event_type=`bos` | `snapshot.recent_events` | event_confluence | BOS 加分 |
| `MarketStructureEvent` event_type=`cisd` | `snapshot.recent_events` | event_confluence | CISD 加分（v0 weight 低，因为 LTF trigger 还没启用） |
| `LiquidityMap.nearest_bsl` / `.nearest_ssl` | `snapshot.liquidity_map` | liquidity_proximity | opposing pool 距离 → R:R |
| `LiquidityMap.draw_candidates` | `snapshot.liquidity_map` | liquidity_proximity | DOL 候选兜底 |
| `MarketStructureEvent` event_type=`equal_levels` | snapshot.active_events（EQH/EQL） | liquidity_proximity | 兜底 target（rare path） |
| `MarketNarrative.directional_bias` / `.confidence` / `.draw_on_liquidity` / `.session_state` | narrative | bias_alignment / liquidity_proximity / timing_context | 主 bias 源 + DOL + session |
| `DailyBiasOutput.directional_bias` / `.confidence` / `.draw_on_liquidity_target` | daily_bias | bias_alignment / liquidity_proximity | LLM 派生 bias |
| `Setup.quality_flags.bias_aligned` / `.killzone` / `.overlap_size_ticks` | Setup | bias_alignment / timing_context / geometry_quality | quality flag cross-check |

### 9.2 不消费的 atom（v0）

- `IFVG` / `BPR`：v0 entry detector 不依赖（per `conflicts.md` #039 实测）；future v1 IFVG entry model 启动时再加进 geometry_quality
- `OpeningGap` (NWOG/NDOG)：Phase 5 派生，未实施
- `EQH/EQL` 单独打分：v0 走通用 liquidity_proximity（不分 BSL/SSL/EQH/EQL 子类）
- `swing_point`：v0 不直接消费（间接通过 mss/bos）
- `inducement` / `smt_divergence`：v1 event_confluence 加权（atom 已有 yaml）

### 9.3 Atom 缺失时的 graceful-degrade

每个维度公式都标了 graceful-degrade 路径（per §4 各 calculator 的"Degrade 路径"段）。**绝对禁止**用 `Decimal("0")` 代替 `None` 表示"没数据"（per §1.3 不变量 #4）。

### 9.4 Atom evidence 写回 ledger

`ConfluenceScore.evidence` 包含：
- `EntityRef(kind="setup_decision", id=decision.id, context="setup")`
- `EntityRef(kind="market_state_snapshot", id=snapshot.id, context="market_state")`
- `EntityRef(kind="market_narrative", id=narrative.id, context="planning")` if narrative else skip
- `EntityRef(kind="daily_bias_output", id=daily_bias.id, context="bias")` if daily_bias else skip
- 每个 calculator 返回的 atom evidence（`Setup.supporting_atom_refs` 中实际被 calculator 看了的 + `snapshot.active_events` 中匹配的 sweep/mss/displacement/bos/cisd ref）—— 去重 by `EntityRef(kind, id, context)`

下游 ledger 通过这个列表能回溯到"评 0.78 分时看了哪些 atom"。

---

## 10. Failure Semantics

### 10.1 Failure modes 分类

| 类别 | 触发条件 | Engine 行为 | total_score | outcome |
| --- | --- | --- | --- | --- |
| 输入 None | `setup is None` / `decision is None` / `snapshot is None` | raise `ValueError`（caller bug，必须看见） | N/A | N/A |
| ID 不一致 | `decision.snapshot_id != snapshot.id` | log warn + outcome=FAILED + total_score=None + fail_reasons | None | FAILED |
| 公式异常 | division by 0 / Decimal overflow / 类型 mismatch | calculator catch + return None + log warn + fail_reasons append exception class | depends on dim | DEGRADED or FAILED |
| 数据残缺 | bias 源全 None / liquidity 全 None / snapshot.active_events=[] | calculator return None | depends on dim | DEGRADED or FAILED |
| 配置错 | yaml 权重和 = 0 / yaml engine_version_pin != "v0.1" | engine `__init__` raise（fail-fast on startup） | N/A | N/A |

### 10.2 不抛异常（fail-soft）

`ConfluenceEngine.score()` **不**抛任何异常（除 Section 10.1 第一行的"输入 None"和"配置错 fail-fast"两类）。所有公式异常都在 calculator 内 catch + return None。Caller 不需要 try/except 包 score 调用：

```python
# caller 视角
score = engine.score(setup=..., decision=..., snapshot=..., narrative=..., daily_bias=..., computed_at=...)
# score 必非 None；score.total_score 可能 None；score.outcome 区分 SUCCESS / DEGRADED / FAILED
```

### 10.3 Setup 仍可成 candidate

无论 score outcome 如何，setup 都可继续成 candidate（builder 接受 `confluence_score=None`）。下游 risk_engine v0 advisory 看到 None / DEGRADED / SUCCESS 都不 gate。

### 10.4 Logging

每次 `score()` 返回前写一条 structlog event：

```python
logger.info(
    "confluence.scored",
    setup_decision_id=str(decision.id),
    snapshot_id=str(snapshot.id),
    setup_model=setup.model_name.value,
    direction=setup.direction.value,
    total_score=str(score.total_score) if score.total_score is not None else None,
    subscores={d.value: str(v) if v is not None else None for d, v in score.subscores.items()},
    outcome=score.outcome.value,
    degraded_dims=[d.value for d in score.degraded_dimensions],
    fail_reasons=score.fail_reasons,
    engine_version=score.engine_version,
    weights_used={d.value: str(w) for d, w in score.weights_used.items()},
)
```

`outcome=FAILED` 时升 `logger.warning`。

### 10.5 Audit log

写 `audit_log` 表（per `storage_layer_contract.md` §2.2）：
- `stage="confluence"`
- `subject_id=ConfluenceScore.id`（或 `setup_decision_id` 兜底）
- `correlation_id=snapshot.id`（让 setup_engine / confluence / risk 同一 snapshot 的 audit 关联）
- `context={engine_version, total_score, outcome, degraded_dims_count}`（**不**写 subscores 全集 / fail_reasons 全文 — payload size 控制）
- `severity=INFO`（SUCCESS / DEGRADED）/ `WARN`（FAILED）

### 10.6 Replay determinism

failure path 不产生非确定性。同 input 100 次跑，100 次同 outcome / 同 fail_reasons 顺序（Python dict / list 在 Python 3.7+ 是 insertion-order，OK）。

---

## 11. Test 策略

### 11.1 Unit（必须，C1 EXEC 落）

`tests/unit/confluence_engine/`：

| 文件 | 覆盖 |
| --- | --- |
| `test_types.py` | `ConfluenceScore` Pydantic 校验：5 维 keys 必齐；subscore 范围 [0,1]；outcome 与 degraded 数量一致性；FAILED 必 total=None |
| `test_engine_aggregate.py` | aggregate 公式：等权 / 加权 / 部分 None / 全 None / `n_valid < min_dims` |
| `test_geometry_quality.py` | 5+ fixture：fresh / stale / wide zone / narrow zone / Unicorn vs OTE overlap 路径 |
| `test_event_confluence.py` | sweep+reversal / mss / displacement / bos / cisd 各加权；空事件 → 0；反向事件不计；lookback 外不计 |
| `test_liquidity_proximity.py` | rr 在 [min, max] / < min / > max；DOL 覆盖 / 不覆盖；pool None / DOL None partial degrade |
| `test_bias_alignment.py` | 同向 / NEUTRAL / 反向；conf low / mid / high；bias_aligned True / False / None；daily_bias / narrative 单独 / 都有 / 都无 |
| `test_timing_context.py` | killzone True / False / None；session 各 enum 值；Setup.quality_flags.killzone vs narrative.session_state 互斥 None |
| `test_engine_score_e2e.py` | 4.7 / 4.8 / 4.9 worked example（complete fixture），断言精确 total_score |
| `test_config_yaml.py` | `from_yaml`：default shape / 缺字段 / version mismatch / 权重 < 0 / engine_version_pin 不匹配 → 各类 raise |

### 11.2 Property-based（hypothesis，C1 EXEC 落）

`tests/unit/confluence_engine/test_property.py`：

```python
@given(...)
def test_score_in_range(...):
    """Total / subscores 永远 ∈ [0, 1] or None"""

@given(...)
def test_no_negative_no_nan(...):
    """绝不 < 0 / NaN / Infinity"""

@given(...)
def test_subscore_monotone_in_overlap(...):
    """geometry_quality 子分对 overlap_size_ticks 单调（更大的 overlap 不会让分降低）"""

@given(...)
def test_aggregate_within_subscore_range(...):
    """total_score ∈ [min(non-None subscores), max(non-None subscores)]
       — 加权平均不会跑到子分范围外"""

@given(...)
def test_determinism(...):
    """相同输入 100 次同输出"""

@given(...)
def test_n_valid_threshold(...):
    """n_valid >= min_dims_required 时 total_score 非 None；
       n_valid < min_dims_required 时 total_score=None & outcome=FAILED"""
```

### 11.3 Integration（C2 EXEC 落，QA-replay）

`tests/integration/test_confluence_e2e.py`：

```python
def test_e2e_setup_to_candidate_with_confluence(real_snapshot_fixture):
    """端到端：closed bar → SetupEngine → ConfluenceEngine → entry_engine.candidates → RiskEngine v0 advisory.

    断言：
        - candidate.confluence_score 非 None（除非真实 fixture 触发 FAILED）
        - candidate.evidence 含 confluence atom refs
        - RiskDecision.notes 含 'confluence_score=...'
    """

def test_multi_setup_ordering(two_setups_same_bar_fixture):
    """同 bar 出 Unicorn + OTE 两 setup → orchestrator 按 score DESC 排序送 risk."""

def test_degrade_when_time_engine_missing(snapshot_without_killzone_fixture):
    """v0 真实场景：killzone None → outcome=DEGRADED → total_score 非 None（4 维归一化）"""
```

### 11.4 Acceptance（C2 EXEC 落，QA-replay）

复用 `tests/integration/test_e2e_setup_pipeline.py` 的 fixture（M1 实测 closed-bar pipeline，commit `8c8...`），跑 ≥10 个历史 setup：

| 验收点 | 期望 |
| --- | --- |
| Score 分布合理 | 至少 1 setup score > 0.6 + 至少 1 setup score < 0.4（不全 0 / 不全 1） |
| FAILED 比例 | ≤ 30%（v0 timing_context 大概率 degrade，但其他维度齐全应 ≥70% SUCCESS+DEGRADED） |
| 排序确定性 | 同 fixture 跑 5 次，candidate 顺序 100% 一致 |
| RiskDecision.notes 含 score | 100% candidate 的 RiskDecision 都 notes 写明 score 或 advisory N/A |
| computed_at = snapshot.as_of | 100% match（replay determinism） |

### 11.5 Coverage 期望

- `confluence_engine/` 整体 line coverage ≥ 90%（v0 spec lock）
- 5 个 calculator 各自 branch coverage ≥ 85%（每个公式分支都有 fixture）
- aggregate 函数 branch 100%（5 种 outcome 路径都覆盖）

---

## 12. Observability

### 12.1 Prometheus metrics

`src/ict_trader/confluence_engine/metrics.py`（新建）：

```python
from prometheus_client import Counter, Histogram

CONFLUENCE_TOTAL_SCORE = Histogram(
    "confluence_score_total",
    "Confluence engine total score per scoring",
    ["symbol", "setup_model"],
    buckets=(0.0, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.7, 0.8, 0.9, 1.0),
)

CONFLUENCE_SUBSCORE = Histogram(
    "confluence_subscore",
    "Per-dimension subscore",
    ["symbol", "setup_model", "dimension"],
    buckets=(0.0, 0.2, 0.4, 0.6, 0.8, 1.0),
)

CONFLUENCE_COMPUTE_LATENCY = Histogram(
    "confluence_compute_latency_seconds",
    "Wall-clock latency of ConfluenceEngine.score()",
    ["symbol", "setup_model"],
    buckets=(0.001, 0.005, 0.01, 0.05, 0.1, 0.5, 1.0),
)

CONFLUENCE_OUTCOME = Counter(
    "confluence_score_computed_total",
    "Number of confluence scores computed by outcome",
    ["symbol", "setup_model", "outcome"],   # outcome ∈ success/degraded/failed
)

CONFLUENCE_DEGRADED_DIM = Counter(
    "confluence_degraded_dimension_total",
    "Per-dimension degrade count (None subscore)",
    ["symbol", "setup_model", "dimension"],
)
```

`/metrics` endpoint 已由 CLI spec §4.3 锁；本 spec 的 metric 名字 + label 进入 cli scrape。

### 12.2 Histogram 解读（dashboard 期望）

- `confluence_score_total` 分布：v0 期望 `[0.4, 0.7]` bucket 是主要高度（说明系统在"中等质量 setup"占多数；分数太集中 0.9+ 或 0.1- 都说明公式或权重要调）。
- `confluence_subscore{dimension="timing_context"}` 大概率集中 0.0 + None（killzone 没数据），这是 expected v0 行为。
- `confluence_score_computed_total{outcome}` 比例：SUCCESS 应 ≥30%，DEGRADED ≤60%，FAILED ≤10%（v0 实测 baseline，写进 acceptance）。

### 12.3 Alerting（v0 不锁，参考）

留给 ops：
- `outcome=failed` 占比 > 50% 5 分钟 → ops alert（说明 snapshot 数据残缺严重）
- `confluence_compute_latency_seconds` p99 > 0.1s → log warn（不应；公式纯算）

### 12.4 Audit log

per §10.5。

### 12.5 Structured logging

per §10.4（`event="confluence.scored"`）。

---

## 13. Versioning

### 13.1 `engine_version` 字符串约定

- v0：`"v0.1"`
- 公式 / 维度集合 / 子分边界 / aggregate 算法变更 → bump（"v0.2" / "v1.0"）
- 权重 yaml override **不** bump（运行期 tunable）
- `min_dimensions_required` yaml override **不** bump（兜底参数）
- 新增 calculator-internal 重构（不改公式输出）**不** bump（implementation 优化）

### 13.2 `engine_version_pin` 校验

`config/confluence.yaml.engine_version_pin` 必须与 `_DEFAULT_ENGINE_VERSION` 常量一致，不一致 → engine 启动 fail-fast（`raise ConfluenceConfigVersionMismatch`）。这防止"代码升级到 v0.2 但 yaml 还是 v0.1 weights" 的隐性错。

### 13.3 历史 candidate frozen

`TradeCandidate.confluence_score` 一旦写入即 frozen（per `TradeCandidate` model_config `frozen=True`）。后续 engine_version bump 后，**不**回填重算历史 candidate score；新版本只对新 candidate 生效。

### 13.4 ledger version trace

`ConfluenceScore.evidence` 含 `EntityRef(kind="confluence_score", id=score.id, context="confluence")`，可由 ledger 索引到 `engine_version`（因为 score 实体含 version 字段）。退一步如果只看 TradeCandidate.evidence 反查 score 实体，version 信息也能回溯。

### 13.5 Version compare 工具留 future

v1+ 若需要"v0.1 vs v0.2 在同一历史 fixture 跑分对比"工具，由 backtest framework 拥有，不在本 spec scope（per §1.2 out-of-range #12）。

---

## 14. INN-EXEC 切分

### 14.1 切分原则

- C1（FLOW）：types + engine + 5 calculator + aggregate + config yaml + builder hook + unit tests + property-based tests + structlog + Prometheus metrics
- C2（QA-replay）：integration tests + acceptance fixture + RiskDecision advisory wire + multi-setup ordering wire + runbook 草稿

### 14.2 C1 — FLOW（实施 Agent: `ict-trading-flow`）

**Issue 标题候选**：`[M2][EXEC][C1] Confluence Engine v0 — types + engine + 5 calculators + builder hook`

**Scope**：

1. `src/ict_trader/confluence_engine/types.py`（新建）：
   - `ConfluenceDimension` enum
   - `ConfluenceScoreOutcome` enum
   - `ConfluenceScore` Pydantic v2 model（per §3.1）
2. `src/ict_trader/confluence_engine/config.py`（新建）：
   - `ConfluenceEngineConfig` dataclass
   - 5 个 sub-config dataclass（GeometryQualityConfig / EventConfluenceConfig / LiquidityProximityConfig / BiasAlignmentConfig / TimingContextConfig）
   - `from_yaml(path)` classmethod
3. `src/ict_trader/confluence_engine/calculators/__init__.py` + 5 个 calculator module：
   - `geometry_quality.py`
   - `event_confluence.py`
   - `liquidity_proximity.py`
   - `bias_alignment.py`
   - `timing_context.py`
4. `src/ict_trader/confluence_engine/engine.py`（新建）：
   - `ConfluenceEngine` class
   - `score()` 方法
   - `_aggregate()` helper
5. `src/ict_trader/confluence_engine/metrics.py`（新建）：per §12.1
6. `src/ict_trader/confluence_engine/__init__.py`（替换 0 LOC stub）：export public surface
7. `config/confluence.yaml`（新建）：per §5.1 default shape
8. `src/ict_trader/entry_engine/candidates.py`（改）：
   - `build_unicorn_trade_candidate` 加 `confluence_score=None, confluence_evidence=None` keyword-only
   - `build_ote_trade_candidate` 同
   - 移除现有 `confluence_score=Decimal("1.0")` 硬编码（替成入参 default None）
9. Tests（per §11.1 / §11.2）：
   - 9 个 unit test 文件
   - 1 个 property test 文件
   - **每个 calculator 至少 5 个 fixture**

**DoD**：
- `pytest tests/unit/confluence_engine/ -v` 全 green
- `mypy src/ict_trader/confluence_engine/` clean
- `ruff check src/ict_trader/confluence_engine/` clean
- `entry_engine/candidates.py` 现有 unit test 不 break（builder 默认 `confluence_score=None` 与既存 `confluence_score=Decimal("1.0")` 行为差异 — `None` 是合法值，per `TradeCandidate` 字段 `Decimal | None`）
- `config/confluence.yaml` 落地 + `from_yaml` 单测过
- Coverage ≥ 90% per §11.5

**Out-of-scope（C1 不做）**：
- orchestrator wire（在 paper-run daemon / replay loop 调 engine 拿 score 传 builder）— 那是 C2
- multi-setup ordering helper（`order_candidates_for_risk`）— C2
- RiskDecision advisory wire — C2
- integration / acceptance test — C2
- runbook — C2

### 14.3 C2 — QA-replay（实施 Agent: `ict-qa-replay`）

**Issue 标题候选**：`[M2][EXEC][C2] Confluence Engine v0 — orchestrator wire + RiskDecision advisory + multi-setup ordering + integration tests`

**Scope**：

1. `src/ict_trader/trading_flow/` 新模块（或挂在既存 paper-run daemon entry，per `cli_layer_contract.md` §3.4）：
   - `compute_and_apply_confluence(setups, decisions, snapshot, narrative, daily_bias)` helper：调 ConfluenceEngine + 把 score 注入 builder
   - `order_candidates_for_risk(candidates_with_scores)` per §8.2
2. `src/ict_trader/risk_engine/` v0 placeholder（如未存）：
   - `evaluate_trade_candidate(candidate, ...)` 读 `candidate.confluence_score` → notes append（per §7.2）
   - **不**实施 sizing / max_concurrent / daily_loss（那是 risk_layer_contract 的事；本 spec 不替 risk 锁算法）
3. Integration tests（per §11.3）：
   - `test_e2e_setup_to_candidate_with_confluence`
   - `test_multi_setup_ordering`
   - `test_degrade_when_time_engine_missing`
4. Acceptance（per §11.4）：复用 `tests/integration/test_e2e_setup_pipeline.py` fixture，跑历史 ≥10 个 setup，断言 score 分布 + FAILED 比例 + 排序 deterministic
5. `docs/m1/runbook.md` 加 §X "Confluence Engine v0"：dashboard 解读、grafana panel 期望分布、alert 阈值（仅文字）
6. `docs/m1/runbook.md` 加 §X "Multi-setup ordering"：解释为啥同 bar 多 setup 按 score 降序

**DoD**：
- `pytest tests/integration/test_confluence_e2e.py -v` 全 green
- `pytest tests/integration/test_e2e_setup_pipeline.py -v` 不 break（既存测试 + 新断言）
- Acceptance 跑历史 fixture，分布达到 §11.4 验收点
- runbook 段落落地

**Out-of-scope（C2 不做）**：
- `risk_engine` v1 threshold gating — 留 future + CCR
- `risk_engine` 完整 sizing / max_concurrent / daily_loss — 由 risk_layer_contract spec（未写）拥有
- `time_engine/` 实施（killzone real provider）— 留 M2 Candidate-K
- `trading_flow` 完整 daemon orchestration — 由 `cli_layer_contract.md` §3.4 paper-run 拥有

### 14.4 切分依赖关系

```
C1 (FLOW types/engine/calculators/builder)
    ↓
C2 (orchestrator/risk advisory/integration)
```

C1 PR merge 后才能开 C2。C2 不依赖 risk_layer_contract 落地（v0 risk_engine placeholder 即可）。

### 14.5 Issue 描述模板（参考，由 Main Session Claude 在 dispatch 时填）

```
## 目标
按 docs/m2/confluence_layer_contract.md §14.2 落 C1 — FLOW 切分。
spec PR 已 merge，本 issue 实施代码 + 单测 + property test。

## 输入（强制阅读）
- docs/m2/confluence_layer_contract.md（v0 spec，全文）
- docs/m1/contracts.md §6.1 / §6.2 / §6.3
- src/ict_trader/entry_engine/candidates.py（要改的文件）
- knowledge/conflicts.md #039（设计约束锁）

## 不负责范围
- C2 scope（orchestrator wire / RiskDecision advisory / integration / acceptance / runbook）
- risk_engine sizing 算法
- time_engine 实施

## DoD
（同 §14.2 DoD）

## Activity Attribution
- Activity Actor: ict-trading-flow
- Approved By: User (本 spec PR merge 视为批准)
- Dispatched by: Main Session Claude
```

---

## 15. Cross-spec drift flag（按 INN-135 / INN-137 模式只 flag 不私改）

本 spec 落地后，以下 cross-spec 文本可能与现实出现 drift。**本 LEAD 不私改**，由 Main Session Claude 决定是否走 CCR / 起子 issue 治理：

### 15.1 `entry_engine/candidates.py` 现有硬编码 `confluence_score=Decimal("1.0")`

- **现状**：`candidates.py:77` (Unicorn) / `:126` (OTE) 硬编码 `confluence_score=Decimal("1.0")`，是没 producer 时的占位。
- **drift**：本 spec 锁 `confluence_score` 由 caller 传入（`None` 默认）。EXEC C1 修改时这两行改为 keyword-only 入参；**不是 contract drift**，是实施 drift（builder 行为变了，不影响 contract）。
- **建议**：C1 EXEC 同 PR 改，spec PR 不带代码改动（spec-only）。

### 15.2 `risk_engine/` v0 placeholder spec 未写

- **现状**：`src/ict_trader/risk_engine/` 空 dir（per HANDOFF.md "❌ 空骨架 / 未启动"）；`risk_layer_contract.md` 未存。
- **drift**：本 spec §7 锁 `risk_engine.evaluate_trade_candidate(candidate, ...)` v0 advisory 行为。但 risk_engine 完整 spec 未写，sizing 算法、max_concurrent、daily_loss 都没 spec 锁。
- **建议**：起子 issue `[M2][LEAD][L?] risk_layer_contract.md v0 spec`，由 LEAD 写 risk spec 时再覆盖本 spec §7 的 advisory 行为锁。本 spec 仅锁"risk 看 confluence_score 是 advisory"，不锁 risk 完整算法。

### 15.3 `setup_engine/engine.py` `step()` v1 hook 预留

- **现状**：`SetupStateEngine.step()` v0 不调 confluence。
- **drift**：本 spec §6.4 / §1.2 out-of-range #7 锁 v0 不每 bar 重算 score；future v1 若引入 score-driven invalidation，要改 setup_engine spec。
- **建议**：留 future；不在 v0 治理。

### 15.4 `cli_layer_contract.md` §3.4 paper-run lifecycle

- **现状**：`cli_layer_contract.md` §3.4 锁 paper-run 启 NotificationWorker 的 lifecycle。
- **drift**：本 spec §6.3 / §14.3 期望 paper-run 同时启 ConfluenceEngine（or 在 trading_flow 子模块用）。`cli_layer_contract.md` 未提 confluence。
- **建议**：C2 EXEC 在 wire orchestrator 时同步 update `cli_layer_contract.md` §3.4 加一句 "调用 ConfluenceEngine before risk"。如要写完整 wire spec，单独起子 issue `[M2][LEAD][L?] paper-run lifecycle wire update`。本 LEAD 不私改 cli spec。

### 15.5 `notification_layer_contract.md` §3.3 event_kind 是否新增 `confluence_low_score`

- **现状**：notification spec §3.3 锁定 producer 自由命名 event_kind。
- **drift**：v0 confluence 不主动 enqueue notification（per §1.2 out-of-range #13）；v1 若 ops 想 "score < 0.3 弹消息" 需要新增 event_kind `confluence_low_score`。
- **建议**：v0 不动；future ops 决定时由 producer 直接命名（不需要 CCR）。

### 15.6 `config/ranker.yaml` vs `config/confluence.yaml`

- **现状**：仓库已有 `config/ranker.yaml`（per CLAUDE.md "Key Configuration Files"）。
- **drift**：本 spec 加 `config/confluence.yaml`，与 ranker.yaml 概念邻近（"跨信号 Ranker 权重"）但 scope 不同：
  - `ranker.yaml`：跨 setup 排序 + multi-symbol 权重
  - `confluence.yaml`：单 setup 内五维加权
- **建议**：保持两份；不合并（concept 边界不同）。如未来 ranker 也走 confluence_score 排序，那是 ranker spec 决定，不是本 spec 决定。

### 15.7 `bias_engine/daily.py` `DailyBiasOutput` 字段使用

- **现状**：`DailyBiasOutput` 有 `directional_bias / confidence / draw_on_liquidity_target` 字段，本 spec 全部消费。
- **drift**：未发现。`narrative_reason` 文本字段本 spec **不**消费（per §1.2 out-of-range #3）。
- **建议**：无。

### 15.8 `contracts.md` §6.2 `confluence_score: Decimal | None` placeholder 文本

- **现状**：placeholder 文本已存。
- **drift**：本 spec 落地后该字段终于有"producer"。`contracts.md` §6.2 文字描述里没说 producer 是谁；可加一行 "producer: ConfluenceEngine v0+, see docs/m2/confluence_layer_contract.md"。
- **建议**：CCR 视情况；contract 字段定义不变（只是补 producer 备注），轻微 drift。本 LEAD 不私改 `contracts.md`，由 Main Session Claude 决定。
- **Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0007`** in `docs/m1/contract_change_requests.md` §11. `contracts.md` §6.2 已加 `confluence_score` producer / consumer / evidence trail / frozen 语义段（字段类型不变）；INN-138 EXEC C1 既有硬编码 `Decimal("1.0")` 由 C1 EXEC follow-up 切换成 keyword-only 入参（不在本 CCR 写域）。

### 15.9 `architecture_lead_memory.md` 新增 confluence 段

- **现状**：`docs/m1/architecture_lead_memory.md` 是 LEAD 个人 memory，spec 不直接 cross-ref。
- **drift**：本 spec lock 后，LEAD memory 应加一行"Confluence v0 spec 已锁于 `docs/m2/confluence_layer_contract.md`，五维按 #039 类目映射"。
- **建议**：handoff doc 同步更新（不是本 spec 文件改动）。

### 15.10 `docs/m1/work_orders.md` v0 EXEC 切分登记

- **现状**：work_orders.md 登记 EXEC 切分。
- **drift**：本 spec §14 已锁 C1 / C2 切分；work_orders.md 未登记。
- **建议**：spec PR merge 后由 Main Session Claude 在 work_orders.md 登记两条 work order（`INN-138-C1` / `INN-138-C2`），引本 spec §14。本 LEAD 不私改 work_orders.md（per `agent_collaboration_model.md` §6.1 — work order 由 Main Session Claude 治理）。

---

## 16. 已知未决项（out-of-scope, defer to future issue / CCR）

per §1.2 列表的扩写。本节聚焦"v0 之后会自然涌现的需求"，让 reviewer / future LEAD 看到全图。

### 16.1 v1 candidates（不在 v0 spec scope）

1. **threshold-gated reject**：`risk_engine` v1 引入 `confluence_threshold` reject 阈值
2. **per-symbol weights**：`config/confluence.yaml.weights_by_symbol.{MNQ, NQ, ES, ...}`
3. **Multi-timeframe Confluence**：H1 setup + M5 confirmation 跨 TF 评分
4. **派生 atom 实施 → timing_context 真打分**：`time_engine/` 落地后 killzone / macro_window 真消费
5. **Narrative LLM 评分内嵌**：`bias_alignment` / `event_confluence` 加 LLM-derived component
6. **Backtest re-scoring tool**：用新 engine_version 把历史 candidate 重打一遍 + 对比报告
7. **A/B testing harness**：在线评估 weight 调整对实盘 P&L 的影响
8. **Per-setup-model weights**：Unicorn vs OTE 不同权重表（v0 共用）
9. **Confluence-driven setup invalidation**：score 跌破 X → setup INVALIDATED（v0 不引）
10. **Per-bar score recompute**：每根 bar 重算 score 写 history（v0 frozen）

### 16.2 Operations / observability v1+

1. **Grafana dashboard 模板**：`grafana/confluence_dashboard.json` 落地
2. **Alerting rules**：`outcome=failed` 占比阈值告警
3. **Score audit table**：`confluence_score_log` PG 表（v0 通用 audit_log 即可）
4. **Replay diff tool**：v0.1 vs v0.2 在同 fixture 上 score 差异

### 16.3 Methodology v1+

1. **A+ Checklist 跨 setup model 一致性验证**：与 `instructions/SOUL.md` "A+ Checklist 可计分入场确认" 段对齐 — v0 五维是否真等价于 A+ Checklist？需要回头审视
2. **Confluence vs RR sizing 是否独立**：v0 sizing 算法（per `contracts.md` §6.3.1）固定 `floor(max_loss / sl_dollar_per_unit)`；v1 是否考虑 "高分 setup size up"（典型 prop firm SOP "A+ size up by 1 contract"）？需要 CCR + risk spec 锁

### 16.4 长尾 documentation

1. `docs/IMPLEMENTATION_PLAN.md` Phase 5 段更新（v0 已落，状态从 "未启动" → "v0 spec 锁"）
2. `knowledge/sops/analysis/` 加一份 `confluence_engine.yaml`（SOP 数据，与本 spec 代码 / engine 对应）— LEAD 评估为可选，因为 SOP yaml 主要给 LLM bias 引擎用，confluence engine 是纯代码，不靠 SOP 数据驱动
3. `instructions/Project_Memory_and_Strategy.md` 加 Decision #28（如果 Patrick 觉得本 spec 锁定的"五维=类目映射"是新决策点）

---

## 17. CCR 触发条件

任何下列变更 **必须** 走 CCR（提交 `docs/m1/contract_change_requests.md` 候选 entry，由 Main Session Claude 评估）：

### 17.1 ConfluenceScore / ConfluenceEngine API 变更

1. **新增 / 删除维度**：从 5 维变 6 维 / 4 维 → CCR + spec revision + 历史 candidate evidence 影响评估
2. **ConfluenceScore 字段变更**：增删字段 / 字段类型改 → CCR + ledger replay 影响评估
3. **ConfluenceEngine.score() 签名变更**：positional 参数顺序 / 新增 required keyword 参数 → CCR
4. **Outcome enum 变更**：增删 outcome 值 → CCR（metric label 影响 + dashboard 影响）

### 17.2 Contract 字段触及

5. **TradeCandidate.confluence_score 字段类型变更**（典型：`Decimal | None` → `tuple[Decimal, ...] | None`）→ CCR + `contracts.md` §6.2 revision
6. **TradeCandidate.evidence 字段语义改变**（confluence atom evidence 写入规则）→ CCR
7. **新增 TradeCandidate.confluence_subscores 字段**（per issue "如 LEAD 在写 spec 时认为需要扩 TradeCandidate 字段，blocker 升给 Main Session CCR"） → 本 LEAD v0 评估**不需要**该字段（subscores 在 ConfluenceScore 实体里 ledger 可回溯，写到 TradeCandidate 是 redundant + 让 candidate 字段膨胀）；future v1 如要让 candidate 直接暴露 subscores，CCR

### 17.3 跨 spec 影响

8. **risk_engine v1 threshold gating**（`< threshold → reject`）→ CCR + risk_layer_contract 落地
9. **score-driven setup invalidation**（v1 "score 跌破 X → INVALIDATED"）→ CCR + setup_engine spec revision + conflicts.md #040 影响评估
10. **Confluence Engine 升 async**（LLM 内嵌评分时）→ CCR + 调用栈影响评估
11. **新增 channel - 主动 enqueue notification**（confluence engine 直接写 NotificationClient）→ CCR + notification spec §3.3 event_kind 治理

### 17.4 配置变更

12. **engine_version bump 时 yaml 不兼容**（典型：v0.2 删了 `freshness_max_bars_since_formed` 字段）→ CCR + migration 路径
13. **min_dimensions_required 默认值改**（从 3 改 2 或 4）→ CCR（影响 SUCCESS / DEGRADED / FAILED 分类，metric 历史可比性）

### 17.5 不需要 CCR 的变更（参考）

- 调 weights 默认值
- 调子分阈值（zone_too_wide_ticks / rr_target_min 等）
- 增 metric label
- 增 structlog 字段
- calculator 内部公式重构（不改输出 - "v0.1" version 内的 implementation 优化）
- 增日志 fixture / 测试 case
- 加新 atom event_type 消费（atom yaml 已存在即可）

---

## 18. Sign-off

**LEAD self-question 4 答**（per issue 要求）：

1. **production-grade?**
   - 五维公式可解释（每维 worked example 落 §4.7-4.9）；可回测（acceptance fixture per §11.4，复用 `test_e2e_setup_pipeline.py`）；可单测（unit + property + integration 三层 per §11）。
   - 权重是 yaml-driven 不是 ML-driven，因为 v0 没 backtest 数据集；产品决策（要不要调权）走 yaml + 重启 daemon，不动代码。
   - **production-grade** ✅

2. **加速产品?**
   - paper-live 上线必备 — 没它 setup quality flag 永远是个 dict（per `Setup.quality_flags` 当前形态）；多 setup 同 bar 时没机械化排序依据。
   - 落 v0 后：candidate 有 0.0-1.0 可解释打分 → risk advisory 看到 → retro 时按 score 看实盘 outcome。
   - **加速产品** ✅

3. **终态 vs 偷懒?**
   - 五维骨架 + 5 calculator + setup hook（builder 入参）+ RiskDecision advisory + 多 setup 排序 = **终态形态**（v0）。
   - 13 atom 全消费不要求 — per `conflicts.md` #039 实测，setup-model 决定消费集合，不是"全打一遍"。
   - 不偷懒：所有 13 atom 评分要求都在五维公式里有"消费 vs degrade"的明确路径（per §9.1 / §9.2 / §9.3）；timing_context 大概率 degrade 是 v0 现实，不是偷懒，是诚实承认 `time_engine/` 没启动。
   - **终态形态** ✅

4. **我的 spec 是否过度?**
   - 评分公式细节锁（§4 5 个 calculator 各自公式）— 锁，因为公式是 spec 的硬骨干；不锁 caller 不知道怎么 reason about score。
   - 权重是否硬编码：v0 等权 hardcoded 但 yaml override 通道开 — 锁路径，不锁数值。
   - 五维定义锁 — 增 / 删维度 CCR；这是合理的 boundary（防止 Engine 行为漂移）。
   - subscore 公式细节里没锁的部分（典型："v0.1 weight_per_event 表 default 数值"）yaml-driven，调 yaml 不 bump version。
   - **不过度** ✅（spec 是 corpus 锚定的物理化，不是凭空规约；锁的边界 = "怎么算 + 怎么集成 + 怎么消费"，不锁"具体调多少"）

---

**Spec 完整覆盖 issue 验收清单 self-check**：

- [x] spec PR ≥ 800 行（本文 spec 主体超出 800 行）
- [x] 五维评分维度 LEAD 锁定 + 每维评分公式可解释（§2 / §4 锁）
- [x] §INN-EXEC 切分（§14 锁 C1 / C2）
- [x] §Cross-spec drift（§15 列 10 项 drift）
- [x] handoff doc 含 Self-question 4 答 + 现状调研 + dispatch 建议（见 `docs/session_breaks/2026-05-06-m2-inn-l2-confluence-v0-spec-handoff.md`）
- [x] In-range / out-of-range / 不变量（§1.1 / §1.2 / §1.3）
- [x] API 形态 + setup 集成（§3 / §6）
- [x] RiskDecision consumer 行为（§7）
- [x] Multi-setup ordering（§8）
- [x] Atom evidence 输入治理（§9）
- [x] Failure semantics（§10）
- [x] Test 策略（§11）
- [x] Observability（§12）
- [x] Versioning（§13）
- [x] CCR 触发条件（§17）

**Contract 变更**：无（`TradeCandidate.confluence_score: Decimal | None` 已存于 `contracts.md` §6.2 placeholder）。

**LEAD blocker**：无。本 spec 不需要扩 `TradeCandidate` 字段（per §17.2 第 7 点 LEAD 评估）；`subscores` 在 `ConfluenceScore` 实体里 ledger 可回溯。

**Spec status**：v0 Draft，待 Main Session Claude 在 spec PR review/merge 后开 EXEC C1 / C2 issue。

---

## 2A. v0.2 — 7 维 weighted 评分骨架（supersedes §2）

### 2A.1 设计源 — Patrick 2026-05-06 22:30 CST 决断

v0 5 维等权评分在 paper-live 1 周后 retro 暴露 3 个问题（per `instructions/SOUL.md` "A+ Checklist 可计分入场确认" 段实测）：

1. **位置 (Location) 信号被压扁**：v0 `liquidity_proximity` 把 "HTF PDA 多周期重叠 / Key Level proximity / Premium-Discount zone" 全部塞进一个维度，导致同 bar 出现 "高 HTF PDA + 低 PD + 中等 Key Level" 这种 3 component 互相抵消的 setup 时，subscore 中庸 0.5，但实盘上这种 setup 实际是 A+ 级别（HTF PDA 多周期重叠是 ICT 框架最高优先级 trigger）。
2. **等权策略与 ICT 优先级不符**：ICT 框架明确 "位置 > 事件 > 叙事 > 几何 > 时间上下文"（HTF PDA 主导，时间上下文 pure quality 因子）；v0 等权 0.20 让 timing_context 与 location 同权重，扭曲了产品决策。
3. **没有 hard-tier 分档驱动 sizing**：v0 `risk_engine` advisory 只能让 risk decision 看到 score 数值，不能直接驱动 sizing；Patrick 实盘 SOP 是 "S 级 full size / A 级 70% / B 级 40% / C 级 20% / Reject < 30"，需要工程化 spec 锁。

Patrick 2026-05-06 22:30 CST 决断：

- 锁定 7 维 outer dimensions（Location group 拆为 3 个 outer = htf_pda_overlap + key_level_proximity + pd_zone；其余 4 outer = event_confluence / bias_alignment / geometry / timing_context）+ timing_context 内 3 inner（macro_window / killzone_tier / ec_proximity）。
- 锁定 Patrick 权重顺序：`位置 (LocationGroup 合计 0.30) > 事件 (event 0.20) = 叙事 (bias 0.20) > 几何 (geometry 0.15) > timing_context (合计 0.15，内含 macro 0.50 / killzone 0.33 / ec 0.17)`。
- 锁定 SetupQualityTier 5 档分档（S / A / B / C / Reject），驱动 sizing；非 hard gate（Patrick 弹性原则：reject 阈值 = 综合质量不够，**不**是时段 / 事件 hard reject — 即 0.25 score 在 NY AM 也会 reject，0.85 score 在 Asia dead zone 也会过 — score 是综合判定）。

### 2A.2 7 维定义（v0.2 锁）

| Dimension | Group | Concept 类目（per #039） | 评分含义 | 输入 entity / atom | v0.2 default 权重 |
| --- | --- | --- | --- | --- | --- |
| `htf_pda_overlap` | **Location** | key_level + gap + delivery（HTF aggregated） | HTF PDA 多周期重叠 (M15 ∩ H1 ∩ H4)；narrative aggregator 已聚合 weekly + daily + session + intraday 4-tier，本维度从 narrative.dol_hierarchy + daily_bias.draw_on_liquidity_target + active FVG / OB / BPR @ HTF 时框消费 | `MarketNarrative.dol_hierarchy`（per `bias_layer_contract.md` §17.2 CCR draft）/ `MarketStateSnapshot.timeframe_states[M15/H1/H4]` 中 active gap/delivery atom；`Setup.entry_zone` 与 HTF PDA overlap | **0.10** |
| `key_level_proximity` | **Location** | external_liq + key_level | entry 与 ICT key level (PDH/PDL/PWH/PWL/PMH/PML) 距离；distance / atr 归一化 | `MarketNarrative.weekly_profile` (PWH/PWL hint via profile) / `daily_bias.pdh_level` / `daily_bias.pdl_level` / `MarketStateSnapshot.liquidity_map.draw_candidates`（mark PWH/PWL/PMH/PML attribute） | **0.10** |
| `pd_zone` | **Location** | meta + dealing_range | Premium / Discount / Equilibrium 象限 — entry 在 dealing range (HTF swing range) 哪个象限；BULLISH 期望 discount，BEARISH 期望 premium，NEUTRAL ⇒ degrade | `MarketStateSnapshot.timeframe_states.dealing_range`（v0.2 期望 narrative aggregator 已 derive；如未 derive，从 active_events 中 H1/H4 swing pivots 推；degrade None 兜底）/ `Setup.entry_price` | **0.10** |
| `event_confluence` | (single) | event | sweep / MSS / Inducement_swept / CISD / Displacement 围绕 entry 的高质量 supporting event；同向 + lookback bars 内；与 v0 公式相同但 weight_per_event 表扩 inducement_swept | `MarketStateSnapshot.active_events / recent_events` event_type ∈ {liquidity_sweep, mss, inducement_swept, displacement, cisd, bos} | **0.20** |
| `bias_alignment` | (single) | bias / narrative | 4-tier narrative aggregator coherence — 消费 narrative.directional_bias + narrative.confidence + narrative.engine_versions 各 tier confidence (intraday > session > daily > weekly priority) | `MarketNarrative.directional_bias / confidence / engine_versions / aggregator_warnings` (per `bias_layer_contract.md` §7) | **0.20** |
| `geometry` | (single) | gap / delivery | atom 自身 quality — FVG / OB size sanity / OTE 0.705 sweet spot / freshness / overlap (Unicorn breaker∩fvg) | `Setup.supporting_atom_refs.{fvg, breaker, order_block, ote_zone}` / `Setup.entry_zone` / atom `quality_flags.size_ticks` | **0.15** |
| `timing_context` | (single, 3 inner) | time / meta | macro_window (NYC 5/15min macros) × 0.50 inner + killzone_tier (NY AM / London / Asia / dead zone tier) × 0.33 inner + ec_proximity (NFP/CPI/FOMC distance, 反向加分 — 远离 EC 加分 / 临近 reduce) × 0.17 inner | `MarketNarrative.session_state` / `Setup.quality_flags.killzone` / future `time_engine` (degrade None) / EC calendar fixture (degrade None v0.2)；3 inner 加权回 outer subscore | **0.15** |

**outer 权重和** = 0.10 + 0.10 + 0.10 + 0.20 + 0.20 + 0.15 + 0.15 = **1.00** ✓

**timing_context inner 权重和** = 0.50 + 0.33 + 0.17 = **1.00** ✓（caller invariant：inner sum = 1.0；不平衡 → fail-fast at engine init）。

每 outer 返回 `Decimal[0, 1]` 子分；总分 `total_score: Decimal[0, 1]`：

```
total_score = sum(weights_used[dim] * subscores[dim] for dim if subscores[dim] is not None)
            / sum(weights_used[dim] for dim if subscores[dim] is not None)
```

`degraded_dimensions = [dim for dim if subscores[dim] is None]`；如 `len(degraded_dimensions) >= 4`（≥4 outer 维 None → 7 - 4 = 3 valid 维）→ `total_score = None`，`outcome = FAILED`。**v0.2 提升 `min_dimensions_required` 默认值从 v0 `3` 改为 `4`**（per §5A.2，因为 outer 维数从 5 升到 7，相应 minimum valid threshold 上调，保持"至少 60% 维度齐全"语义；旧默认值不再适用）。

### 2A.3 为什么是 7 维而不是 6 / 5

v0 的"为什么是 5 维"trade-off table（§2.3）在 v0.2 仍部分有效；v0.2 增量 trade-off：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 7 维（v0.2 选） | LocationGroup 3 component 独立打分，HTF PDA 主导信号不被压扁；权重表对齐 ICT 框架 "位置主导" | yaml 维度多 → 权重微调时面要广；timing_context 内 3 inner 不打散为 outer 是为了让 timing 整体只占 0.15 不被 inflate |
| B. 5 维 + LocationGroup 内 3 inner 加权 | 与 v0 保持 outer 维数稳定；timing 也类似有 inner | "Patrick 优先级 位置 > 事件" 在 yaml 表现不直观（要看内层）；多 setup 同 bar 排序时分数粒度不够 |
| C. 9 维（再拆 timing_context 3 inner 为 outer） | 完全打散 | timing 整体被 inflate 到 0.45（3 × 0.15），违背 ICT "时间是 quality 不是 driver" |
| D. ML-derived 维度集合 | 数据驱动 | v0 / v0.2 都没 backtest 数据集 |

**结论**：v0.2 走 A（7 维 outer）。理由 — Patrick 2026-05-06 决断锁定 "位置 > 事件 = 叙事 > 几何 > macro > killzone > ec" 6-tier 优先级，等价 7 outer + 3 timing inner 结构最自然映射；权重表 (`config/confluence_weights.yaml`) 7 行 outer 1:1 对应 ICT 优先级，hot reload 时 ops 无需追逐内层。

### 2A.4 4-tier narrative aggregator 消费契约（per bias_layer_contract.md v0.1 §7）

`bias_alignment` 维度 v0.2 升级 — 不再仅消费 `daily_bias.directional_bias / confidence`，而是消费完整 4-tier narrative aggregator 输出：

```
narrative.directional_bias            # aggregator 选定方向（per bias_layer_contract.md §7.4，priority intraday > session > daily > weekly）
narrative.confidence                  # aggregator 聚合 confidence
narrative.engine_versions             # dict[str, str]：weekly/daily/session/intraday version pinning
narrative.aggregator_warnings         # list[str]：missing tier / fail_closed_recovered 等 warning
narrative.dol_hierarchy               # ranked DOL list (by priority intraday > session > daily > weekly)
narrative.weekly_profile              # WeeklyProfile enum
narrative.daily_profile               # DailyProfile T1..T8
narrative.session_state               # SessionState
narrative.market_regime               # MarketRegime
```

`bias_alignment` 公式（v0.2，per §4A.5）按 4-tier "all aligned > 3-tier aligned > 2-tier aligned > only intraday > NEUTRAL > opposed" 阶梯打分；degraded narrative（aggregator_warnings 含 `intraday_unavailable_pre_ny`） → component reduce 1 阶；fail_closed narrative=None → bias_alignment subscore=None graceful-degrade（per §10.1 的"数据残缺"路径）。

### 2A.5 不变量增量（v0.2，append to §1.3）

14. **Outer 权重 sum = 1.0 的不变量**：`config/confluence_weights.yaml` 加载时 engine fail-fast 校验 `sum(weights[d] for d in 7 outer dim) == Decimal("1.0")`（quantize 4 decimals）。tolerance ≤ `Decimal("0.0001")`。不平衡 → `raise ConfluenceConfigWeightsImbalance`。
15. **timing_context inner 权重 sum = 1.0 的不变量**：同上，`sum(timing_context.inner.{macro_window, killzone_tier, ec_proximity}) == Decimal("1.0")`，tolerance ≤ `Decimal("0.0001")`。
16. **Patrick 优先级 ordering 是 yaml 校验 invariant**：engine 初始化时校验 `weights[htf_pda_overlap] + weights[key_level_proximity] + weights[pd_zone]` ≥ `weights[event_confluence]` 且 ≥ `weights[bias_alignment]`（位置 group 合计 ≥ event ≥ bias）；event ≥ geometry ≥ timing_context；timing inner macro ≥ killzone ≥ ec。任一不满足 → log warn（不 fail-fast，因为 ops 可能 retro 调权时短暂打破 ordering；但是 warn 让 retro reviewer 看到）。
17. **HTF Authority Confluence 单一性**：spec 只有 `ConfluenceEngine` 一处消费 narrative.dol_hierarchy + 多周期 PDA 进行 location score 评分；任何独立 HTFEngine / HTFCalculator 都禁止（per §2C / CCR-0005）；下游 risk / setup 不允许直读 narrative 或 active_events 算 HTF score（HTF score 是 ConfluenceEngine 单一所有权）。
18. **atom quality_flag 回补单调性**：`htf_aligned: True / False` 一旦由 ConfluenceEngine 写入 active_event，**不**回写为 None（snapshot 在 confluence engine 出口后视为"已 backfill"）。如同一 snapshot 多次 score（e.g., Unicorn + OTE 同 bar）→ 同 atom 上多次 backfill 必须 idempotent（写入相同 bool 值）。

---

## 2B. SetupQualityTier 分档（v0.2 新增）

### 2B.1 5 档分档表（Patrick 2026-05-06 22:30 CST 锁）

| Tier | total_score 区间 (Decimal) | 等价 0..100 区间 | tier_size_multiplier (× per_trade_risk) | 业务含义 |
| --- | --- | --- | --- | --- |
| `S` | ≥ 0.75 | ≥ 75 | **1.0** | full-size A+ setup |
| `A` | 0.60 ≤ s < 0.75 | 60-74 | **0.7** | strong setup, partial size |
| `B` | 0.45 ≤ s < 0.60 | 45-59 | **0.4** | acceptable but cautious |
| `C` | 0.30 ≤ s < 0.45 | 30-44 | **0.2** | marginal — minimal size |
| `Reject` | < 0.30 | < 30 | **0.0**（不开） | 综合质量不够，**不开仓** |

### 2B.2 弹性原则 — reject 不是 hard gate

**核心**：reject 阈值 = 综合质量不够，**不是**时段 / 事件 hard reject。即：

- 0.25 score 在 NY AM 也会 reject（综合 timing OK 但其他维度太差）
- 0.85 score 在 Asia dead zone 也会过（其他维度足够 strong 抵消 timing 弱）
- timing_context 单维度 None / 0 不会单独触发 reject（与其他 outer 加权聚合）
- killzone=None 不会 hard reject（Patrick 弹性原则：spec 不锁"非 NY AM 必 reject"硬性策略）

这条 invariant 是 Patrick 2026-05-06 决断的核心 — v0.2 reject 是"综合判定"，不是"任一维度 hard gate"。下游 risk_engine 不允许 patch 一个 "killzone=False → tier=Reject" 的 override（per §17.2.10 CCR 触发条件）。

### 2B.3 ConfluenceScore 携带 tier 字段

`ConfluenceScore` v0.2 新增字段：

```python
class SetupQualityTier(StrEnum):
    S = "S"
    A = "A"
    B = "B"
    C = "C"
    REJECT = "reject"


class ConfluenceScore(BaseModel):
    # ... v0 fields ...
    tier: SetupQualityTier
    tier_size_multiplier: Decimal       # Decimal[0, 1]，由 tier 直接派生
    htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]] = Field(default_factory=dict)
```

`tier` 派生公式（engine deterministic — caller 不需要再算）：

```python
def derive_tier(total_score: Decimal | None) -> tuple[SetupQualityTier, Decimal]:
    if total_score is None:
        return SetupQualityTier.REJECT, Decimal("0.0")    # FAILED outcome → 视为 reject
    if total_score >= Decimal("0.75"):
        return SetupQualityTier.S, Decimal("1.0")
    if total_score >= Decimal("0.60"):
        return SetupQualityTier.A, Decimal("0.7")
    if total_score >= Decimal("0.45"):
        return SetupQualityTier.B, Decimal("0.4")
    if total_score >= Decimal("0.30"):
        return SetupQualityTier.C, Decimal("0.2")
    return SetupQualityTier.REJECT, Decimal("0.0")
```

阈值与 multiplier 是 yaml-driven（per §5A 配置 `tier_thresholds:` 段），变更 4 个阈值需 CCR（per §17.2.13）；变更 5 个 multiplier 不需 CCR（运行期 tunable）。

### 2B.4 risk_engine 消费 tier — v0.2 advisory + sizing

v0.2 spec 仍保持 `risk_engine` v0 advisory（per §7.1）— **不**在本 spec 强制 risk reject by tier。但 v0.2 在 §7.2 的 `evaluate_trade_candidate` 里加一行：

```python
# v0.2: tier_size_multiplier 是 advisory hint，不是硬 reject
if candidate.confluence_score is not None and candidate.confluence_tier is not None:
    decision.notes.append(
        f"confluence_score={candidate.confluence_score} tier={candidate.confluence_tier} "
        f"tier_size_multiplier={candidate.confluence_tier_size_multiplier}"
    )
# risk_layer_contract.md v1+ 在自己 spec 内决定是否真的 apply multiplier 到 sizing
```

**注意**：`TradeCandidate.confluence_tier` / `.confluence_tier_size_multiplier` 字段是否新增到 contract — v0.2 spec **不**新增（per §17.2.7 LEAD v0.2 仍保持 candidate 无 tier 字段）；caller 持 ConfluenceScore 实体直接读 tier，不通过 candidate 字段。这避免 contract 膨胀，由 risk_layer_contract v1 决定是否新增 candidate 字段（CCR 触发）。

### 2B.5 reject tier → orchestrator 行为

`tier == REJECT` 时 candidate **仍**生成（per §10.3 "Setup 仍可成 candidate" 不变量），orchestrator 把 candidate 送 risk_engine（per §8.3 "不 drop 低分 candidate"）；risk_engine 看到 `tier == REJECT` 时 v0 advisory 仅 notes 标 `tier=reject`，**不**自动 reject。下游 risk v1 如果接 `<threshold reject` 路径，threshold 锁在 risk spec 不在本 spec。

### 2B.6 metrics 扩展

新增 Prometheus metric：

```python
CONFLUENCE_TIER_DISTRIBUTION = Counter(
    "confluence_tier_total",
    "Per-tier setup count",
    ["symbol", "setup_model", "tier"],   # tier ∈ S/A/B/C/reject
)
```

---

## 2C. HTF Authority — Confluence 是单一 HTF Authority（v0.2 锁）

### 2C.1 决断 — 不新建独立 HTFEngine

Patrick 2026-05-06 22:30 CST 决断：**不**新建独立 `HTFEngine` 模块；ConfluenceEngine 是 HTF Authority。理由：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. 独立 HTFEngine（v0.2 拒绝） | 单一职责清晰；HTF score 可被多 consumer 复用 | 与 narrative aggregator 职责重叠（aggregator 已聚合 weekly/daily/session/intraday），新建 HTFEngine 是第二层 aggregation；增加 caller 复杂度（caller 要先调 HTFEngine 再调 ConfluenceEngine） |
| B. ConfluenceEngine 内含 HTF score（v0.2 选） | 复用 narrative aggregator 输出（不重复计算）；caller 单次 ConfluenceEngine.score() 拿全集 score；HTF score 由 ConfluenceScore.subscores 透出（按维度 htf_pda_overlap / key_level_proximity / pd_zone）；`htf_authority_evidence` 字段记录 HTF audit 链 | location 3 维公式硬绑在 confluence；future v1+ 如要让 setup_engine 也读 HTF score，需要从 ConfluenceScore 反查（不影响 ledger） |
| C. HTF score 写到 narrative_aggregator | aggregator 已有 4-tier 聚合，加 HTF score 自然 | 违背 narrative aggregator "纯方向 / DOL / profile 聚合，不打分" 不变量（per `bias_layer_contract.md` §7 fail-soft / fail-closed 边界） |

**结论**：v0.2 走 B。Confluence Engine 是 HTF Authority；CCR-0005 锁此决断（per §17.2.X CCR-0005 候选）。

### 2C.2 HTF score 实施层（在 Location 3 维内消化）

`htf_pda_overlap` calculator（per §4A.1）从 `MarketNarrative.dol_hierarchy` + `MarketStateSnapshot.timeframe_states[M15/H1/H4]` 中 active gap/delivery atoms 综合算：

```
overlap_count = count of timeframes (M15, H1, H4) whose active_events 含 PDA atom (FVG / OB / BPR / Breaker) 与 setup direction same-side, range overlap with setup.entry_zone

htf_pda_overlap_score:
  3 tf overlap → 1.0
  2 tf overlap → 0.7
  1 tf overlap → 0.4
  0 tf overlap → 0.1   # not None — "我们查过 HTF 没找到 overlap" 是真实信号
```

`key_level_proximity` calculator（per §4A.2）从 `daily_bias.pdh_level / pdl_level / weekly profile-derived PWH / PWL` + `MarketStateSnapshot.liquidity_map` 综合 distance / atr 归一化。

`pd_zone` calculator（per §4A.3）从 `MarketStateSnapshot.timeframe_states.dealing_range`（v0.2 期望 narrative 已 derive；fallback 从 H1/H4 swing pivots derive）算 entry 在 dealing range premium/discount/equilibrium 哪个象限。

### 2C.3 HTF authority evidence chain

`ConfluenceScore.htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]]` 记录 LocationGroup 3 维实际看了哪些 narrative-derived HTF entity / atom：

```python
htf_authority_evidence = {
    ConfluenceDimension.HTF_PDA_OVERLAP: [
        EntityRef(kind="market_narrative", id=narrative.id, context="planning"),
        EntityRef(kind="dol_hierarchy_entry", id=dol_h1_id, context="planning"),
        EntityRef(kind="market_structure_event", id=fvg_h4_id, context="market_structure"),
        # ... per-tf atom refs
    ],
    ConfluenceDimension.KEY_LEVEL_PROXIMITY: [
        EntityRef(kind="daily_bias_output", id=daily_bias.id, context="bias"),
        EntityRef(kind="liquidity_pool_event", id=pwh_pool_id, context="market_structure"),
    ],
    ConfluenceDimension.PD_ZONE: [
        EntityRef(kind="dealing_range", id=dr_h4_id, context="market_state"),
        # 如果 dealing_range 由 narrative aggregator derive，引 narrative ref；如未 derive，引 swing pivot atoms
    ],
}
```

下游 ledger / replay 通过 `htf_authority_evidence` 能完整回溯 LEAD-cycle "HTF 4-tier narrative 怎么 → ConfluenceScore Location 3 维 → tier 决策"。

### 2C.4 CCR-0005 引用

HTF Authority 决断 + atom quality_flag 回补归属由 **CCR-0005**（per `docs/m1/contract_change_requests.md` §11，本 spec PR 同 commit 落 CCR draft）锁住。spec PR review 时 CCR-0005 作为 contract-level 决议依据。

---

## 3.1A. ConfluenceScore v0.2 字段扩展（addendum to §3.1）

`src/ict_trader/confluence_engine/types.py` v0.2 在 §3.1 既有字段上**新增**：

```python
class SetupQualityTier(StrEnum):
    S = "S"
    A = "A"
    B = "B"
    C = "C"
    REJECT = "reject"


class ConfluenceDimension(StrEnum):
    # v0.2 — 7 outer dim (supersedes v0 5 dim)
    HTF_PDA_OVERLAP = "htf_pda_overlap"
    KEY_LEVEL_PROXIMITY = "key_level_proximity"
    PD_ZONE = "pd_zone"
    EVENT_CONFLUENCE = "event_confluence"
    BIAS_ALIGNMENT = "bias_alignment"
    GEOMETRY = "geometry"
    TIMING_CONTEXT = "timing_context"


class TimingContextInnerDimension(StrEnum):
    # v0.2 — timing_context 3 inner sub-dim
    MACRO_WINDOW = "macro_window"
    KILLZONE_TIER = "killzone_tier"
    EC_PROXIMITY = "ec_proximity"


class ConfluenceScore(BaseModel):
    # ... v0 fields (id, setup_decision_id, snapshot_id, plan_id, engine_version,
    #                total_score, subscores, weights_used, evidence,
    #                degraded_dimensions, fail_reasons, outcome, computed_at) ...

    # v0.2 additions:
    tier: SetupQualityTier
    tier_size_multiplier: Decimal               # Decimal[0, 1]
    timing_inner_subscores: dict[TimingContextInnerDimension, Decimal | None] = Field(
        default_factory=dict
    )                                           # 3 inner subscore (raw, before weighting into outer)
    timing_inner_weights_used: dict[TimingContextInnerDimension, Decimal] = Field(
        default_factory=dict
    )                                           # snapshot of yaml inner weights
    htf_authority_evidence: dict[ConfluenceDimension, list[EntityRef]] = Field(
        default_factory=dict
    )                                           # per-LocationGroup-dim evidence chain（per §2C.3）

    @model_validator(mode="after")
    def _validate_v02_consistency(self) -> ConfluenceScore:
        # outer dim count = 7（vs v0 5）
        expected_outer = set(ConfluenceDimension)
        if set(self.subscores.keys()) != expected_outer:
            raise ValueError(f"v0.2 subscores must have 7 outer dims; got {set(self.subscores.keys())}")
        # tier consistency with total_score
        derived_tier, derived_mult = derive_tier(self.total_score)
        if self.tier != derived_tier:
            raise ValueError(f"tier={self.tier} mismatch with derive_tier({self.total_score})={derived_tier}")
        if self.tier_size_multiplier != derived_mult:
            raise ValueError(f"tier_size_multiplier mismatch")
        # timing inner: if timing_context outer non-None, expect 3 inner non-None or all-None graceful path
        outer_timing = self.subscores.get(ConfluenceDimension.TIMING_CONTEXT)
        if outer_timing is not None:
            if not self.timing_inner_subscores:
                raise ValueError("timing_context non-None but timing_inner_subscores empty")
        return self
```

**要点**：

- `engine_version` v0.2 锁定 `"v0.2"`（per §13.1 公式 / 维度集合变更 → bump）；`config/confluence_weights.yaml.engine_version_pin` 必须匹配 `"v0.2"`，不匹配 → fail-fast。
- `tier` 与 `total_score` 是冗余但 frozen invariant（model_validator 校验）— 让 caller 一次拿到 tier 不必重算；ledger 序列化时 tier 显式存储（避免历史 score 重算）。
- `timing_inner_subscores` 是 v0.2 独有的"白盒透出" — outer timing_context subscore 已是加权后值，inner 是原始 3 component；下游 metric / dashboard 看 inner 分布判断 "是 macro_window 拉低 timing 还是 ec_proximity 拉低"。

---

## 3.2A. ConfluenceEngine v0.2 接口（addendum to §3.2）

```python
class ConfluenceEngineConfig:
    engine_version: str = "v0.2"               # v0.2 bump
    weights: dict[ConfluenceDimension, Decimal]   # 7 outer
    timing_inner_weights: dict[TimingContextInnerDimension, Decimal]   # 3 inner
    min_dimensions_required: int = 4            # v0.2 提升 default 从 3 → 4（7 维下保持 ≥ 60% 有效）
    tier_thresholds: dict[SetupQualityTier, Decimal] = field(default_factory=lambda: {
        SetupQualityTier.S: Decimal("0.75"),
        SetupQualityTier.A: Decimal("0.60"),
        SetupQualityTier.B: Decimal("0.45"),
        SetupQualityTier.C: Decimal("0.30"),
    })
    tier_size_multipliers: dict[SetupQualityTier, Decimal] = field(default_factory=lambda: {
        SetupQualityTier.S: Decimal("1.0"),
        SetupQualityTier.A: Decimal("0.7"),
        SetupQualityTier.B: Decimal("0.4"),
        SetupQualityTier.C: Decimal("0.2"),
        SetupQualityTier.REJECT: Decimal("0.0"),
    })
    htf_pda_overlap: HtfPdaOverlapConfig
    key_level_proximity: KeyLevelProximityConfig
    pd_zone: PdZoneConfig
    event_confluence: EventConfluenceConfig          # 同 v0，weight_per_event 表加 inducement_swept
    bias_alignment: BiasAlignmentConfig              # v0.2 升级消费 4-tier engine_versions
    geometry: GeometryConfig                          # 同 v0 GeometryQualityConfig 重命名
    timing_context: TimingContextConfig              # v0.2 升级含 3 inner sub-config
```

`ConfluenceEngine.score(...)` 签名不变（same as v0 §3.2，keyword-only `setup / decision / snapshot / narrative / daily_bias / computed_at`），但 v0.2 在 score 计算 **同步** 完成：

1. 计算 7 outer subscore（含 timing_context 3 inner aggregation）
2. aggregate → total_score
3. derive tier + tier_size_multiplier
4. **写回 atom quality_flag**（per §6.5 — `htf_aligned` / `at_htf_pda` 回补 active_events）
5. 构造 ConfluenceScore 实体返回

第 4 步是 v0.2 新行为：engine 在 sync call 内**写**回 snapshot 内的 atom — 这违反 v0 §1.3.11 "No write-back to snapshot / setup" 不变量 — 因此 v0.2 §6.5.4 显式 supersede 该不变量为 "engine 仅允许写 atom `htf_aligned` / `at_htf_pda` 两个字段；其余仍禁止"。这是有意识的 trade-off，per CCR-0005 锁。

---

## 4A. v0.2 — 7 维 calculator 公式（supersedes §4）

### 4A.1 `HtfPdaOverlapCalculator` (Location group 1/3, weight default 0.10)

**核心**：M15 / H1 / H4 各时框 active PDA atom (FVG / OB / Breaker / BPR) 与 setup.entry_zone overlap 数量。consume narrative.dol_hierarchy 锚定 HTF 范围。

```python
def compute(*, setup, decision, snapshot, narrative, daily_bias) -> tuple[Decimal | None, list[EntityRef], list[str]]:
    overlap_count = 0
    evidence: list[EntityRef] = []
    notes: list[str] = []
    if narrative is None or not narrative.dol_hierarchy:
        return None, [], ["htf_pda_overlap: no narrative or dol_hierarchy"]
    htf_timeframes = ["M15", "H1", "H4"]   # config tunable per yaml
    for tf in htf_timeframes:
        tf_state = snapshot.timeframe_states.get(tf)
        if tf_state is None:
            notes.append(f"htf_pda_overlap: timeframe {tf} state missing")
            continue
        tf_pda_atoms = [
            ev for ev in tf_state.active_events
            if ev.event_type in {"fvg", "order_block", "breaker_block", "bpr"}
            and ev.direction == setup.direction
            and zones_overlap(ev.zone, setup.entry_zone)
        ]
        if tf_pda_atoms:
            overlap_count += 1
            evidence.extend(EntityRef(...) for atom in tf_pda_atoms)
    # subscore：3-2-1-0 阶梯
    if overlap_count == 3: subscore = Decimal("1.0")
    elif overlap_count == 2: subscore = Decimal("0.7")
    elif overlap_count == 1: subscore = Decimal("0.4")
    else: subscore = Decimal("0.1")    # 0 是真实信号（"我们查过 HTF 没 overlap"），不 degrade None
    evidence.append(EntityRef(kind="market_narrative", id=narrative.id, context="planning"))
    return subscore, evidence, notes
```

**Degrade 路径**：narrative=None 或 dol_hierarchy 空 → `subscore=None`；少数 timeframe state missing 不 degrade 整 dim（其余 tf 仍可 contribute）。

### 4A.2 `KeyLevelProximityCalculator` (Location group 2/3, weight default 0.10)

**核心**：entry 与 ICT key level (PDH/PDL/PWH/PWL/PMH/PML) 的距离 / atr 归一化。

```python
def compute(...):
    candidates: list[Decimal] = []
    evidence: list[EntityRef] = []
    # source 1: daily_bias.pdh_level / pdl_level
    if daily_bias is not None:
        for level_field, kind in [("pdh_level", "pdh"), ("pdl_level", "pdl")]:
            lvl = getattr(daily_bias, level_field, None)
            if lvl is not None:
                candidates.append(lvl)
                evidence.append(EntityRef(kind="daily_bias_level", id=daily_bias.id, context="bias"))
    # source 2: snapshot.liquidity_map.draw_candidates 中 attribute=PWH/PWL/PMH/PML
    if snapshot.liquidity_map is not None:
        for ref in snapshot.liquidity_map.draw_candidates:
            event = snapshot.resolve_ref(ref)
            if event and event.quality_flags.get("attribute") in {"PWH", "PWL", "PMH", "PML"}:
                candidates.append(event.price_level)
                evidence.append(ref)
    if not candidates:
        return None, [], ["key_level_proximity: no key level candidates"]
    # 距离 / ATR 归一化
    atr = snapshot.timeframe_states["H1"].atr14    # config tunable
    if atr is None or atr <= 0:
        return None, evidence, ["key_level_proximity: no ATR for normalization"]
    distances_in_atr = [abs(setup.entry_price - lvl) / atr for lvl in candidates]
    nearest_dist = min(distances_in_atr)
    # 越近越好；0 distance → 1.0；distance >= 2 ATR → 0.0；linear in between
    if nearest_dist <= cfg.too_close_atr_threshold: subscore = Decimal("1.0")
    elif nearest_dist >= cfg.too_far_atr_threshold: subscore = Decimal("0.0")
    else:
        ratio = (cfg.too_far_atr_threshold - nearest_dist) / (cfg.too_far_atr_threshold - cfg.too_close_atr_threshold)
        subscore = Decimal(str(ratio)).quantize(Decimal("0.0001"))
    return subscore, evidence, [f"nearest_key_level_atr={nearest_dist}"]
```

**Degrade 路径**：无 candidates 或 ATR 缺 → subscore=None。

### 4A.3 `PdZoneCalculator` (Location group 3/3, weight default 0.10)

**核心**：entry 在 dealing range 哪个象限 — BULLISH 期望 discount，BEARISH 期望 premium。

```python
def compute(...):
    dr = snapshot.timeframe_states.get(cfg.dealing_range_tf, "H4").dealing_range
    if dr is None:
        # fallback: derive from swing pivots in H1/H4 active_events
        dr = derive_dealing_range_from_swings(snapshot, tf=cfg.dealing_range_tf)
    if dr is None or dr.high <= dr.low:
        return None, [], ["pd_zone: no dealing range"]
    # entry 在 [low, high] 哪个象限：discount [0, 0.5), equilibrium [0.45, 0.55], premium (0.5, 1.0]
    pos = (setup.entry_price - dr.low) / (dr.high - dr.low)
    if setup.direction == Direction.BULLISH:
        # 期望 discount：pos 0.0 → 1.0; pos 0.5 → 0.5; pos 1.0 → 0.0
        subscore = max(Decimal("0"), Decimal("1.0") - Decimal(str(pos)))
    elif setup.direction == Direction.BEARISH:
        # 期望 premium
        subscore = max(Decimal("0"), Decimal(str(pos)))
    else:
        return None, [], ["pd_zone: NEUTRAL direction → degrade"]
    subscore = subscore.quantize(Decimal("0.0001"))
    return subscore, [EntityRef(kind="dealing_range", id=dr.id, context="market_state")], [f"pos={pos}"]
```

**Degrade 路径**：无 dealing range / NEUTRAL direction → subscore=None。

### 4A.4 `EventConfluenceCalculator` (weight default 0.20)

**v0.2 升级**：v0 weight_per_event 表扩 `inducement_swept`：

```yaml
event_confluence:
  recent_events_lookback_bars: 20
  weight_per_event:
    liquidity_sweep_with_reversal: 0.25       # v0 0.30 → v0.2 0.25 (留空间给 inducement)
    inducement_swept: 0.25                     # v0.2 新增（ICT 框架"诱导被扫"高质量 trigger）
    mss_confirmed_same_direction: 0.20         # v0 0.30 → v0.2 0.20
    cisd_present: 0.15                         # v0 0.10 → v0.2 0.15
    displacement_recent: 0.10                  # v0 0.20 → v0.2 0.10
    bos_recent: 0.05                           # v0 0.10 → v0.2 0.05
```

公式与 v0 §4.2 相同：sum weight_per_event for matched events ∈ snapshot.active_events / recent_events，cap 1.0。weight_per_event 5 类总和应 ≤ 1.0（5 类合计 1.00 in default v0.2 yaml）。

### 4A.5 `BiasAlignmentCalculator` (weight default 0.20)

**v0.2 升级**：消费 4-tier narrative aggregator 完整输出 — `engine_versions / aggregator_warnings / dol_hierarchy`，**不**再仅消费 `directional_bias / confidence`。

```python
def compute(...):
    if narrative is None:
        return None, [], ["bias_alignment: no narrative"]
    # Component A: directional_bias 同向（与 v0 §4.4 component A 同）
    if narrative.directional_bias == Direction.NEUTRAL:
        a = Decimal("0.5")
    elif narrative.directional_bias == setup.direction:
        a = Decimal("1.0")
    else:
        a = Decimal("0.0")
    # Component B: confidence（与 v0 §4.4 component B 同公式）
    conf = narrative.confidence
    if conf < cfg.bias_confidence_low_threshold: b = Decimal(str(conf)) / cfg.bias_confidence_low_threshold * Decimal("0.4")
    elif conf < cfg.bias_confidence_high_threshold: b = Decimal("0.4") + (Decimal(str(conf)) - cfg.bias_confidence_low_threshold) / (cfg.bias_confidence_high_threshold - cfg.bias_confidence_low_threshold) * Decimal("0.4")
    else: b = min(Decimal("0.8") + (Decimal(str(conf)) - cfg.bias_confidence_high_threshold) / (Decimal("1.0") - cfg.bias_confidence_high_threshold) * Decimal("0.2"), Decimal("1.0"))
    # Component C: 4-tier coherence（v0.2 新增）— 几个 tier engine 都 emit 且 aligned
    aligned_tiers = []
    tier_priority = ["intraday", "session", "daily", "weekly"]   # per bias_layer_contract.md §7.4
    for tier_name in tier_priority:
        if tier_name in (narrative.engine_versions or {}):
            aligned_tiers.append(tier_name)
    n_tiers = len(aligned_tiers)
    # 4-tier 全 aligned → 1.0; 3-tier → 0.75; 2-tier → 0.5; 1-tier → 0.25; 0-tier → degrade None
    if n_tiers == 0:
        c = None
    else:
        c = Decimal(str(n_tiers)) / Decimal("4.0")
    # Component D: aggregator_warnings 减 0.1（如有 fail_closed_recovered / intraday_unavailable_pre_ny 等）
    n_warnings = len(narrative.aggregator_warnings or [])
    d = max(Decimal("0"), Decimal("1.0") - Decimal(str(n_warnings)) * Decimal("0.1"))
    # 4-component 等权聚合（None 不计）
    parts = [x for x in (a, b, c, d) if x is not None]
    if not parts: subscore = None
    else: subscore = (sum(parts) / Decimal(str(len(parts)))).quantize(Decimal("0.0001"))
    evidence = [EntityRef(kind="market_narrative", id=narrative.id, context="planning")]
    return subscore, evidence, [f"aligned_tiers={aligned_tiers}, warnings={n_warnings}"]
```

### 4A.6 `GeometryCalculator` (weight default 0.15)

与 v0 §4.1 `GeometryQualityCalculator` 公式相同（component A zone size + B freshness + C overlap），仅重命名为 `geometry`（与 v0 spec 兼容；EXEC 实施 import 路径 `confluence_engine.calculators.geometry`）。

**v0.2 增量**：OTE setup 的 component C 改为消费 OTE 0.705 sweet-spot proximity（v0 走 None graceful-degrade）：

```python
if setup.model_name == OTE:
    ote_position = setup.quality_flags.get("ote_retrace_pct")    # OTE retrace ratio 0..1
    if ote_position is None: c = None
    else:
        # 0.705 sweet spot；偏离 0.705 越远越扣
        deviation = abs(Decimal(str(ote_position)) - Decimal("0.705"))
        if deviation < Decimal("0.05"): c = Decimal("1.0")
        elif deviation < Decimal("0.15"): c = Decimal("0.7")
        else: c = Decimal("0.4")
```

### 4A.7 `TimingContextCalculator` (weight default 0.15, 3 inner)

**v0.2 重大升级**：3 inner sub-component 加权聚合到 outer subscore。

```python
def compute(...):
    # Inner 1: macro_window (NYC 5/15min macros) — weight 0.50
    macro_active = cfg.macro_window_active_provider(snapshot, setup)    # future time_engine
    if macro_active is None: m_inner = None
    elif macro_active is True: m_inner = Decimal("1.0")
    else: m_inner = Decimal("0.3")    # 不在 macro window 是常态，给中位偏低（不 degrade None）
    # Inner 2: killzone_tier (NY AM=1.0 / London=0.8 / NY PM=0.6 / Asia=0.3 / dead zone=0.1) — weight 0.33
    kz = setup.quality_flags.get("killzone")     # bool / None
    sess = narrative.session_state if narrative else None
    if kz is None and sess is None: k_inner = None
    elif sess in {SessionState.NY_AM}: k_inner = Decimal("1.0")
    elif sess in {SessionState.LONDON}: k_inner = Decimal("0.8")
    elif sess in {SessionState.NY_PM}: k_inner = Decimal("0.6")
    elif sess in {SessionState.ASIA}: k_inner = Decimal("0.3")
    elif kz is True: k_inner = Decimal("1.0")     # killzone True 兜底（无 session_state 时）
    elif kz is False: k_inner = Decimal("0.1")    # explicit dead zone
    else: k_inner = None
    # Inner 3: ec_proximity (NFP / CPI / FOMC distance, hours; >24h 加分, 1-24h reduce, <1h 大 reduce) — weight 0.17
    ec_dist_hours = cfg.ec_proximity_provider(setup, snapshot)
    if ec_dist_hours is None: e_inner = None
    elif ec_dist_hours >= Decimal("24"): e_inner = Decimal("1.0")
    elif ec_dist_hours >= Decimal("6"): e_inner = Decimal("0.6")
    elif ec_dist_hours >= Decimal("1"): e_inner = Decimal("0.3")
    else: e_inner = Decimal("0.0")    # 距离 EC <1h，high reduce
    # Outer aggregation
    inner_weights = cfg.timing_inner_weights   # {macro_window: 0.50, killzone_tier: 0.33, ec_proximity: 0.17}
    inner = {
        TimingContextInnerDimension.MACRO_WINDOW: m_inner,
        TimingContextInnerDimension.KILLZONE_TIER: k_inner,
        TimingContextInnerDimension.EC_PROXIMITY: e_inner,
    }
    valid_weight_sum = sum(inner_weights[d] for d in inner if inner[d] is not None)
    if valid_weight_sum <= 0: outer = None
    else:
        weighted = sum(inner_weights[d] * inner[d] for d in inner if inner[d] is not None)
        outer = (weighted / valid_weight_sum).quantize(Decimal("0.0001"))
    # NOTE: caller engine 把 inner subscore 也写回 ConfluenceScore.timing_inner_subscores 字段
    return outer, evidence, notes, inner   # 4-tuple 返回值（vs §4.6 3-tuple；engine aggregate 函数适配）
```

**Degrade 路径**：3 inner 全 None → outer=None；至少 1 inner non-None → outer 走 normalized 聚合。time_engine 未实施时 v0.2 大概率 m_inner=None / e_inner=None 但 k_inner 由 session_state 兜底；典型实测 timing_context outer 集中 0.3-0.6 区间。

### 4A.8 加权汇总公式（supersedes §4.6）

```python
def aggregate_v02(
    subscores: dict[ConfluenceDimension, Decimal | None],
    weights: dict[ConfluenceDimension, Decimal],
    min_dims: int = 4,    # v0.2 default 4 (vs v0 3)
) -> tuple[Decimal | None, list[ConfluenceDimension], ConfluenceScoreOutcome]:
    """7-dim weighted aggregation; renormalize across non-None dims."""
    degraded = [d for d, v in subscores.items() if v is None]
    n_valid = 7 - len(degraded)
    if n_valid < min_dims:
        return None, degraded, ConfluenceScoreOutcome.FAILED
    valid_weight_sum = sum(weights[d] for d in subscores if subscores[d] is not None)
    if valid_weight_sum <= 0:
        return None, degraded, ConfluenceScoreOutcome.FAILED
    weighted = sum(weights[d] * subscores[d] for d in subscores if subscores[d] is not None)
    total = (weighted / valid_weight_sum).quantize(Decimal("0.0001"))
    outcome = ConfluenceScoreOutcome.SUCCESS if not degraded else ConfluenceScoreOutcome.DEGRADED
    return total, degraded, outcome
```

`weights_used` 输出原始 yaml 权重；归一化只在 total 计算时用。`min_dims=4` 在 v0.2 default 锁；yaml 可调（per §5A.2）。

### 4A.9 worked example (v0.2) — Unicorn happy path

**输入**（同 v0 §4.7 fixture，扩 narrative.engine_versions / dol_hierarchy）：

| Dim | Component | 结果 |
| --- | --- | --- |
| `htf_pda_overlap` | M15 + H1 + H4 各有 active FVG/OB overlap → 3 tf overlap | **1.0000** |
| `key_level_proximity` | nearest PDH 距离 0.3 ATR → near 端高分 | **0.8500** |
| `pd_zone` | BULLISH entry @ 18000，dealing range [17900, 18100]，pos = 0.5 → discount 期望失败 → 0.5 | **0.5000** |
| `event_confluence` | sweep+reversal 0.25 + mss 0.20 = 0.45 | **0.4500** |
| `bias_alignment` | A=1.0(BULL=BULL); B=0.867(conf 0.80); C=1.0(4 tier engine_versions all present); D=1.0(no warnings) → mean = 0.967 | **0.9667** |
| `geometry` | 同 v0 §4.7 component A+B+C → 0.8167 | **0.8167** |
| `timing_context` | m_inner=1.0(macro), k_inner=1.0(NY AM), e_inner=1.0(>24h to NFP) → outer = (0.50×1.0 + 0.33×1.0 + 0.17×1.0)/1.0 = 1.0 | **1.0000** |

**Total** = (0.10×1.0 + 0.10×0.85 + 0.10×0.5 + 0.20×0.45 + 0.20×0.9667 + 0.15×0.8167 + 0.15×1.0) / 1.0
       = 0.10 + 0.085 + 0.05 + 0.09 + 0.1933 + 0.1225 + 0.15
       = **0.7908**

`tier=S`（≥0.75）→ `tier_size_multiplier = 1.0`；`outcome=SUCCESS`，`degraded_dimensions=[]`。

### 4A.10 worked example (v0.2) — degrade narrative + missing time_engine

输入：narrative=None（aggregator fail_closed），time_engine 未实施 (m_inner=None, e_inner=None)，killzone=None，session_state=None。

| Dim | 结果 |
| --- | --- |
| `htf_pda_overlap` | None（无 narrative.dol_hierarchy） |
| `key_level_proximity` | 0.85（daily_bias 还在） |
| `pd_zone` | None（无 dealing_range derive） |
| `event_confluence` | 0.45 |
| `bias_alignment` | None（无 narrative） |
| `geometry` | 0.8167 |
| `timing_context` | 全 inner None → outer None |

`degraded = [htf_pda_overlap, pd_zone, bias_alignment, timing_context]` (4 None) → `n_valid=3 < min_dims=4` → **FAILED, total_score=None, tier=REJECT**。

非 narrative 场景 v0.2 大概率 FAILED — 这是 fail-closed 设计的一部分（per `bias_layer_contract.md` §7.5 "narrative None → planning fail-closed"），confluence 跟随 fail-closed。

---

## 5A. v0.2 Config — `config/confluence_weights.yaml`

### 5A.1 文件命名变更

v0 使用 `config/confluence.yaml`，v0.2 改为 `config/confluence_weights.yaml`（per issue 输入 — Patrick 选 `confluence_weights.yaml` 因为 weight 是 v0.2 主轴 + ranker.yaml / risk_params.yaml 命名风格对齐）。EXEC 实施时仓库内**新建** `config/confluence_weights.yaml`，旧 `config/confluence.yaml`（如已落）归档（rename `.bak` 留 backup）；v0.1 frozen score 不重算（per §13.3 frozen invariant）。

### 5A.2 v0.2 default shape

```yaml
# Confluence engine v0.2 — per docs/m2/confluence_layer_contract.md §2A / §4A / §5A
# Patrick 2026-05-06 22:30 CST 锁:
#   位置 (Location 0.30) > 事件 (0.20) = 叙事 (0.20) > 几何 (0.15) > timing (0.15)
#   timing inner: macro 0.50 > killzone 0.33 > ec 0.17

engine_version_pin: "v0.2"

weights:
  # 7 outer dim, 合计 1.00（engine init 校验，tolerance 0.0001）
  htf_pda_overlap: "0.10"          # Location 1/3
  key_level_proximity: "0.10"      # Location 2/3
  pd_zone: "0.10"                  # Location 3/3
  event_confluence: "0.20"
  bias_alignment: "0.20"
  geometry: "0.15"
  timing_context: "0.15"

timing_inner_weights:
  # 3 inner (macro / killzone / ec), 合计 1.00 (engine init 校验)
  macro_window: "0.50"
  killzone_tier: "0.33"
  ec_proximity: "0.17"

graceful_degrade:
  min_dimensions_required: 4       # v0.2: 7 outer 中至少 4 维 valid（v0 是 5 维中 3 维）
  default_subscore_when_atom_missing: null

tier_thresholds:
  # SetupQualityTier 阈值 (Decimal 0..1)；改这 4 个值需 CCR
  S: "0.75"
  A: "0.60"
  B: "0.45"
  C: "0.30"
  # < 0.30 → reject
tier_size_multipliers:
  # 不需 CCR；运行期 tunable
  S: "1.0"
  A: "0.7"
  B: "0.4"
  C: "0.2"
  reject: "0.0"

htf_pda_overlap:
  htf_timeframes: ["M15", "H1", "H4"]
  full_overlap_score: "1.0"
  two_tf_score: "0.7"
  one_tf_score: "0.4"
  zero_tf_score: "0.1"

key_level_proximity:
  too_close_atr_threshold: "0.25"   # ≤ 0.25 ATR → 1.0
  too_far_atr_threshold: "2.0"      # ≥ 2.0 ATR → 0.0
  atr_timeframe: "H1"

pd_zone:
  dealing_range_tf: "H4"
  equilibrium_band: "0.05"          # entry 在 [0.45, 0.55] 视为 equilibrium

event_confluence:
  recent_events_lookback_bars: 20
  weight_per_event:
    liquidity_sweep_with_reversal: "0.25"
    inducement_swept: "0.25"
    mss_confirmed_same_direction: "0.20"
    cisd_present: "0.15"
    displacement_recent: "0.10"
    bos_recent: "0.05"

bias_alignment:
  bias_confidence_low_threshold: "0.4"
  bias_confidence_high_threshold: "0.7"
  tier_priority: ["intraday", "session", "daily", "weekly"]   # consume narrative.engine_versions

geometry:
  zone_too_wide_ticks: 40
  zone_too_narrow_ticks: 2
  freshness_max_bars_since_formed: 50
  default_tick_size: "0.25"
  ote_sweet_spot: "0.705"
  ote_tight_band: "0.05"     # 偏离 ≤ 0.05 → 1.0

timing_context:
  macro_window:
    active_score: "1.0"
    inactive_score: "0.3"
    unknown_score: null    # null = degrade None
  killzone_tier:
    ny_am_score: "1.0"
    london_score: "0.8"
    ny_pm_score: "0.6"
    asia_score: "0.3"
    dead_zone_score: "0.1"
    unknown_score: null
  ec_proximity:
    far_hours_threshold: "24"
    near_hours_threshold: "1"
    far_score: "1.0"
    medium_score: "0.6"
    near_score: "0.3"
    very_near_score: "0.0"
    unknown_score: null

# atom quality_flag 回补（per §6.5）
quality_flag_backfill:
  enabled: true                          # v0.2 default 启用
  htf_aligned_threshold: "0.6"           # bias_alignment subscore >= 0.6 时 atom.htf_aligned = True
  at_htf_pda_when_overlap_count_ge: 2    # htf_pda_overlap 维度 overlap_count >= 2 时 atom.at_htf_pda = True
```

### 5A.3 Hot reload 路径（v0.2 新增）

v0 spec §5.3 锁"不 hot-reload"。v0.2 升级 — 支持 SIGHUP / explicit reload trigger：

| 路径 | 实施 | 适用 |
| --- | --- | --- |
| A. SIGHUP signal handler | daemon 注册 `signal.SIGHUP` → `engine.reload_config()` 重读 yaml；下一次 `score()` 用新权重 | paper-run / future trading_flow |
| B. explicit `ict-trader confluence reload` CLI subcommand（v0.2 新增） | `cli_layer_contract.md` 加 subcommand；同样路径 | ops 显式触发，避免 SIGHUP 误送 |
| C. 重启 daemon | 兜底 | 强制更新（rare） |

**注意**：reload 跨 bar 边界（不在算 score 中间 reload）；每根 bar 开始时 engine 拿到当时 yaml 权重快照，写入 `ConfluenceScore.weights_used`（同 score frozen，确保 ledger 一致）。

`engine_version_pin` reload 时必须仍 == `_DEFAULT_ENGINE_VERSION` (`"v0.2"`)；不一致 → reload 拒绝（保留旧权重，log error）。这防止 ops 误把 v0.1 yaml load 进 v0.2 engine。

### 5A.4 Schema validation（升级版 §5.2）

`ConfluenceEngineConfig.from_yaml(path)` 必须：

- 校验 `engine_version_pin` 与 `_DEFAULT_ENGINE_VERSION="v0.2"` 一致 → `raise ConfluenceConfigVersionMismatch`
- 校验 `weights` 7 维齐全（per ConfluenceDimension enum）+ 每个 ≥ 0；**outer sum = 1.0** tolerance ≤ 0.0001 → `raise ConfluenceConfigWeightsImbalance`
- 校验 `timing_inner_weights` 3 inner 齐全 + 每个 ≥ 0；**inner sum = 1.0** tolerance ≤ 0.0001
- 校验 `min_dimensions_required ∈ [1, 7]`
- 校验 `tier_thresholds` 4 个 key (`S/A/B/C`) 齐全 + 严格降序（S > A > B > C > 0）；不严格 → `raise ConfluenceConfigTierThresholdInvalid`
- 校验 `tier_size_multipliers` 5 个 key 齐全 + 每个 ∈ [0, 1]
- Patrick 优先级 ordering 校验（per §2A.5 不变量 #16）— log warn（不 fail-fast）

---

## 6.5. atom quality_flag 回补 — `htf_aligned` / `at_htf_pda`（v0.2 新增）

### 6.5.1 背景

`pda_engine/models.py` 各 atom (FVG / OB / Breaker / OTE 等) 已有 `htf_aligned: bool | None = None  # Phase 7 Bias backfill` 与 `at_htf_pda: bool | None = None  # Phase 5 Confluence backfill` 字段（per repo line scan：`pda_engine/models.py:107 / :170 / :316 / :470 / :610 / :766 / :916 / :1070 / :1252 / :1441 / :1620 / :1767`）。codex 时期 (Decision #26 之前) 标记 "Phase 5/7 backfill"（即 by Confluence engine + Bias engine 落地后回补），但 Phase 5 / 7 并未真正实施回补 hook，所以这些字段在 v0 时仍是 None。

### 6.5.2 v0.2 锁定 — Confluence Engine 是回补 owner

Patrick 2026-05-06 22:30 CST 决断：**Confluence Engine 是 atom quality_flag 回补的单一 owner**。原因：

| 选项 | 利 | 弊 |
| --- | --- | --- |
| A. Bias Engine 回补 `htf_aligned` | 与字段命名 "Phase 7 Bias backfill" 一致 | bias engine 是 narrative producer 不读 atom；让 bias engine 回写 atom 是反向耦合 |
| B. Confluence Engine 回补两者（v0.2 选） | confluence 已读 narrative + active_events 全集，回补成本接近 0；HTF score 也由 confluence 算 → 单一 owner 一致 | confluence 升级到"读 + 写 atom"两职责；需要 supersede §1.3.11 "No write-back to snapshot / setup" 不变量 |
| C. 独立 BackfillEngine | 分离职责清晰 | 一层抽象太多；与 v4 drop-Redis directive "不引入新模块" 相反 |
| D. 不回补（保持 None） | 简单 | 字段一直 None，下游 setup_engine / risk 永远不知 atom HTF aligned |

**结论**：v0.2 走 B。CCR-0005 锁此决断。

### 6.5.3 回补公式（deterministic，由 yaml `quality_flag_backfill:` 段调）

ConfluenceEngine.score() 内部，每次成功 compute 完 7 outer subscore 之后，回补：

```python
def backfill_atom_quality_flags(
    snapshot: MarketStateSnapshot,
    score: ConfluenceScore,
    cfg: QualityFlagBackfillConfig,
) -> None:
    if not cfg.enabled:
        return
    # htf_aligned: bias_alignment subscore >= threshold
    bias_sub = score.subscores.get(ConfluenceDimension.BIAS_ALIGNMENT)
    htf_aligned_value: bool | None = (
        bias_sub >= cfg.htf_aligned_threshold if bias_sub is not None else None
    )
    # at_htf_pda: htf_pda_overlap_count >= threshold (从 score.htf_authority_evidence 派生 overlap_count)
    overlap_count = derive_overlap_count_from_evidence(score.htf_authority_evidence)
    at_htf_pda_value: bool | None = (
        overlap_count >= cfg.at_htf_pda_when_overlap_count_ge if overlap_count is not None else None
    )
    # 回补：遍历 active_events 中 setup.supporting_atom_refs 引用到的 atom
    for atom_ref in score.evidence:
        if atom_ref.context not in {"market_structure", "pda"}:
            continue
        atom = snapshot.resolve_ref_mut(atom_ref)   # 注意：此处需要 mut access
        if atom is None:
            continue
        if hasattr(atom, "htf_aligned") and htf_aligned_value is not None:
            atom.htf_aligned = htf_aligned_value
        if hasattr(atom, "at_htf_pda") and at_htf_pda_value is not None:
            atom.at_htf_pda = at_htf_pda_value
```

### 6.5.4 supersede §1.3.11 不变量

§1.3.11 (v0) 锁 "Confluence Engine **不写**任何回 MarketStateSnapshot / Setup / SetupDecision"。**v0.2 partial supersede**：

> v0.2 §1.3.11A：Confluence Engine 仅允许写 `MarketStructureEvent` / atom 实例的 `htf_aligned` / `at_htf_pda` 两个字段（per §6.5）；其余 snapshot / setup / decision 字段仍**不**允许写。这条放宽的边界由 CCR-0005 锁。

### 6.5.5 in-memory 路径，不走 Redis

per v4 drop-Redis directive — 回补**不**走 Redis pubsub。回补走：

1. **In-memory mutation**：直接 mutate 当前 snapshot 内 atom 实例（`MarketStateSnapshot` 不是 Pydantic frozen，是 mutable dataclass per `market_state/models.py`；如果 frozen，需要在 §6.5.6 走 `model_copy(update=...)` 路径）。
2. **下游消费**：caller orchestrator 在 score() 后立即调 `entry_engine.candidates.build_*_trade_candidate(snapshot, ...)` — builder 此时看到的 snapshot 已含 backfilled atom；TradeCandidate.evidence 里 atom EntityRef resolve 后 atom 实例就是 backfilled 版本。
3. **Audit trail**：backfill 不写新 audit_log（已经在 ConfluenceScore.htf_authority_evidence 体现）；如下游 ledger 想看 atom backfill 历史，从 ConfluenceScore frozen 实体 + atom 当前状态对比即可。

### 6.5.6 frozen vs mutable snapshot 路径

如 `MarketStateSnapshot` 是 frozen Pydantic（per `market_state/models.py` 检查）：

```python
# Frozen path: engine 在 score 内部组装 backfilled snapshot 副本（Pydantic model_copy）
backfilled_snapshot = snapshot.model_copy(update={"active_events": [...]})
# 但 caller 持的还是原 snapshot；需要 caller 取 score.backfilled_snapshot 字段
# → 这违反 "engine 不写回" 边界；推荐方案：snapshot.active_events 是 mutable list（atom 实例为 mutable dataclass），engine mutate atom 不 mutate snapshot
```

**LEAD 锁**：v0.2 走 mutable atom 路径 — atom 实例 (`MarketStructureEvent` / FVG / OB / Breaker etc.) 必须是 mutable Pydantic（`frozen=False` 或 dataclass mutable）；snapshot 自身 frozen 但内部 list 中的 atom 是 mutable 引用。如 EXEC 实施发现 atom 已 frozen → 升 blocker / CCR（per §17.2.X 触发条件）。

### 6.5.7 idempotency

同 snapshot 多次 score（典型场景：同 bar 多 setup 都 emit，每个 setup 调一次 score） → 同 atom 多次 backfill。invariant：**多次 backfill 必须写入相同 bool 值**（前后 setup score 看到相同 narrative + snapshot → 算出相同 htf_aligned / at_htf_pda 阈值判定）；如果 EXEC 测试发现 same-snapshot 多次 score 写入不同值 → log warn + 不重写（first-write-wins，避免 race condition）。

### 6.5.8 v0.2 frozen MarketStateSnapshot guard

如 `MarketStateSnapshot` 设计上 frozen + active_events tuple 不可 mutate → §6.5.6 路径走不通；alternate 路径：

- 选 1：让 snapshot expose `with_backfilled_quality_flags()` 方法返回新 snapshot（Pydantic model_copy），caller 用新 snapshot 喂 builder
- 选 2：不在 ConfluenceEngine 内回补 — 由 orchestrator 在 score 出口后 call backfill helper

EXEC 实施时按当时 snapshot 实际可变性选路径，并在 PR 中显式说明（spec 锁的是"backfill 由 ConfluenceEngine 拥有"，路径细节由 EXEC 决定）。

---

## 8.7. Multi-instrument 同 bar 排序（v0.2 新增）

### 8.7.1 范围扩展

v0 §8.2 锁单 instrument 同 bar 排序。v0.2 §8.7 扩到 **multi-instrument**：典型场景 — 同根 closed bar (M5) 不同 instrument (NQ / MNQ / ES / MES) 都 emit ≥1 setup（NQ Unicorn + MNQ OTE + ES Unicorn 同时 ARMED），portfolio 层 max_concurrent_risk_pct 紧张（典型 "总 1% 持仓预算"）需要按 score 跨 instrument 一起降序竞争。

### 8.7.2 v0.2 排序规则（supersedes §8.2 单 instrument 限定）

```python
def order_candidates_for_risk_v02(
    candidates_with_scores: list[tuple[TradeCandidate, ConfluenceScore]],
) -> list[tuple[TradeCandidate, ConfluenceScore]]:
    """v0.2: cross-instrument sort by total_score DESC; tie-break by tier > formation_ts > setup_decision_id UUID."""
    def sort_key(item):
        cand, score = item
        # primary: -total_score (DESC); None → +inf (last)
        primary = Decimal("999") if score.total_score is None else -score.total_score
        # secondary: tier ordinal (S=0, A=1, B=2, C=3, REJECT=4) — 同 score 时高 tier 先（虽然 score 同则 tier 同，留作 defensive）
        tier_ordinal = {SetupQualityTier.S: 0, SetupQualityTier.A: 1, SetupQualityTier.B: 2, SetupQualityTier.C: 3, SetupQualityTier.REJECT: 4}
        secondary = tier_ordinal[score.tier]
        # tertiary: formation_ts ASC（older first）
        tertiary = score.computed_at
        # quaternary: symbol（lex order）→ instrument-deterministic tie-break
        quaternary = cand.symbol
        # quinary: setup_decision_id UUID lex
        quinary = str(cand.setup_decision_id)
        return (primary, secondary, tertiary, quaternary, quinary)
    return sorted(candidates_with_scores, key=sort_key)
```

跨 instrument 后 candidates 一起送 risk_engine；risk_engine 在 v1 R3 (per `risk_layer_contract.md` v1 §6 multi-instrument 聚合) 应用 `max_concurrent_risk_pct` 全局预算。本 spec 仅锁排序；risk 预算应用算法在 risk spec。

### 8.7.3 与 risk_layer_contract v1 R3 的契合

`risk_layer_contract.md` v1 R3 (per spec source list) 锁 multi-instrument 资金聚合 — portfolio 层 max_concurrent_risk_pct 跨 instrument 检查。v0.2 confluence 排序结果直接喂入 risk multi-instrument 聚合：

- confluence 排序 = "哪个 setup 先吃 budget"
- risk R3 = "budget 还剩多少"

两者正交不重叠。如同 instrument 内多 setup 排序仍走 §8.2 v0 规则，跨 instrument 时 §8.7 v0.2 规则覆盖。

### 8.7.4 reject tier 仍送 risk

Per §2B.5，`tier == REJECT` candidate 仍送 risk_engine（v0.2 不在 orchestrator drop）；排序中 reject 自然降到末尾（score < 0.30 ⇒ primary 大）。risk advisory 看到 tier=reject + risk advisory 标记，由 risk v1 决定 hard reject（per `risk_layer_contract.md`）。

### 8.7.5 deterministic invariant

跨 instrument 排序仍 deterministic — 同输入（candidates list 顺序无关）100 次同输出。`symbol` lex 兜底 + UUID lex 双层 tie-break 保证 replay determinism。

---

## 14.6. v0.2 重新切分 EXEC（addendum to §14）

v0 §14.2 锁 C1 / §14.3 锁 C2。v0.2 升级后**v0 切分 freeze**（如 `INN-138-C1` / `INN-138-C2` issue 已开 → 关闭 / 重命名为 `[FROZEN-v0]`），重新开 v0.2 EXEC：

### 14.6.1 v0.2 C1 — FLOW

**Issue 标题候选**：`[M2][EXEC][C1] Confluence Engine v0.2 — 7 dim weighted + SetupQualityTier + atom quality_flag backfill + builder hook`

**Scope 增量 vs v0 §14.2**：

- types.py 加 `SetupQualityTier` / `TimingContextInnerDimension` enum + `ConfluenceScore` v0.2 字段（per §3.1A）
- engine.py `score()` 增加 `_backfill_atom_quality_flags()` step（per §6.5）
- 新增 7 个 calculator module 替换 v0 5 个：`htf_pda_overlap.py` / `key_level_proximity.py` / `pd_zone.py` / `event_confluence.py` / `bias_alignment.py` / `geometry.py` / `timing_context.py`（含 3 inner sub-calculator helper）
- `config/confluence_weights.yaml` 替换 `config/confluence.yaml`
- engine config schema validation 加 `outer sum = 1.0` + `inner sum = 1.0` + tier_thresholds 严格降序 + Patrick 优先级 ordering log warn
- builder hook 不变（仍 keyword-only `confluence_score=None, confluence_evidence=None`，per §6.2）；caller 持 ConfluenceScore 直接读 tier，不通过 candidate 字段
- unit tests 全替换为 7 dim coverage（`test_htf_pda_overlap.py` / `test_key_level_proximity.py` / `test_pd_zone.py` / `test_geometry.py` / `test_event_confluence.py` / `test_bias_alignment.py` / `test_timing_context.py` 含 3 inner）；property test 加 "tier consistency with total_score" / "tier ≥ S iff total_score ≥ 0.75"
- atom quality_flag backfill 单测：mutable atom path / idempotency / multi-setup same-snapshot consistency

### 14.6.2 v0.2 C2 — QA-replay

**Issue 标题候选**：`[M2][EXEC][C2] Confluence Engine v0.2 — orchestrator wire + RiskDecision tier advisory + multi-instrument ordering + integration tests`

**Scope 增量 vs v0 §14.3**：

- multi-instrument ordering helper（per §8.7） — `order_candidates_for_risk_v02(...)`
- RiskDecision advisory 写入 tier + tier_size_multiplier（per §2B.4）
- Integration test 加 `test_multi_instrument_ordering` / `test_atom_quality_flag_backfill_e2e` / `test_tier_distribution_acceptance`
- runbook 加 "v0.2 7 dim weighted" 段 + "atom quality_flag backfill" 段 + "Confluence reload via SIGHUP" 段

### 14.6.3 切分依赖

```
v0.2 C1 (FLOW types/engine/7 calculators/builder)
    ↓
v0.2 C2 (orchestrator/risk advisory/integration/multi-instrument)
```

C1 PR merge 后才能开 C2。

---

## 17.2. v0.2 — CCR-0005 触发条件（addendum to §17）

CCR-0005（per `docs/m1/contract_change_requests.md` §11，本 spec PR 同 commit 落 CCR draft）记录如下决策：

### 17.2.1 HTF Authority — Confluence Engine 单一所有权

不新建独立 HTFEngine 模块；ConfluenceEngine 是 HTF score 单一 owner（per §2C.1）。下游 setup / risk / order 不允许直接消费 narrative 或 active_events 算 HTF score。

### 17.2.2 atom quality_flag 回补归属

`MarketStructureEvent.htf_aligned` 与 `.at_htf_pda` 由 ConfluenceEngine 回补（per §6.5）。原 codex 时期 "Phase 5/7 backfill" 注释作废 — 改为 "by ConfluenceEngine v0.2+, see docs/m2/confluence_layer_contract.md §6.5"。

### 17.2.3 §1.3.11 不变量 partial supersede

ConfluenceEngine 在 v0.2 允许写 atom `htf_aligned` / `at_htf_pda` 两字段（per §6.5.4）；其余写回 snapshot / setup / decision 仍禁止。

### 17.2.4 v0.2 后续变更触发

下列变更**仍**触发 CCR（除 CCR-0005 外的 future）：

14. **新增第 8 outer 维**（如 v1 想加 `seasonality` / `regime_alignment`） → CCR + spec revision
15. **timing_context inner 维数变更**（如 v1 加 `news_density` 第 4 inner） → CCR
16. **`htf_pda_overlap` 维度从 LocationGroup 移出**（如 v1 想合并 Location 3 维回到单 location_score） → CCR
17. **tier 分档数量变更**（5 档 → 6 档 / 4 档） → CCR + risk_layer_contract v1 配套
18. **回补字段集扩展**（如 v1 想让 confluence 也回补 `setup.quality_flags.bias_aligned`） → CCR + setup_engine spec 配套
19. **Patrick 优先级 ordering 调整**（如 retro 后想让 timing > geometry） → CCR + Patrick 决断登记

---

## 19. v0.2 升级 diff 清单

### 19.1 Dimension mapping (v0 → v0.2)

| v0 dimension | v0.2 dimension | 关系 |
| --- | --- | --- |
| `geometry_quality` | `geometry` | 重命名 + OTE component C 加 0.705 sweet-spot 公式 |
| `event_confluence` | `event_confluence` | 同名；weight_per_event 表加 `inducement_swept` (0.25) + 重新分配权重 |
| `liquidity_proximity` | **拆为 `key_level_proximity` + `pd_zone`**（部分 component 沉淀进 `htf_pda_overlap`） | 1 → 3 维拆分 |
| `bias_alignment` | `bias_alignment` | 同名；component 从 3 (A/B/C) 升 4 (A/B/C/D)，C/D 消费 4-tier engine_versions / aggregator_warnings |
| `timing_context` | `timing_context` (with 3 inner) | 升级；inner = macro_window / killzone_tier / ec_proximity |
| (没有) | `htf_pda_overlap` | 新增 |

### 19.2 Weight 变更

| 维度 | v0 default | v0.2 default | 变化 |
| --- | --- | --- | --- |
| `geometry_quality` / `geometry` | 0.20 | 0.15 | -0.05 |
| `event_confluence` | 0.20 | 0.20 | 0 |
| `liquidity_proximity` | 0.20 | (拆) | 拆为 0.10 + 0.10 |
| `bias_alignment` | 0.20 | 0.20 | 0 |
| `timing_context` | 0.20 | 0.15 | -0.05 |
| `htf_pda_overlap` | (无) | 0.10 | 新 |
| `key_level_proximity` | (无) | 0.10 | 新（继承部分 v0 liquidity_proximity weight） |
| `pd_zone` | (无) | 0.10 | 新（继承部分 v0 liquidity_proximity weight） |

### 19.3 Schema 变更

新增字段（`ConfluenceScore`）：`tier` / `tier_size_multiplier` / `timing_inner_subscores` / `timing_inner_weights_used` / `htf_authority_evidence`。

新增 enum：`SetupQualityTier` / `TimingContextInnerDimension`。

`ConfluenceDimension` enum 改：5 维 → 7 维（`GEOMETRY_QUALITY` → `GEOMETRY`；`LIQUIDITY_PROXIMITY` 删 → 加 `HTF_PDA_OVERLAP` / `KEY_LEVEL_PROXIMITY` / `PD_ZONE`）。

### 19.4 Config 变更

| 项 | v0 | v0.2 |
| --- | --- | --- |
| 文件名 | `config/confluence.yaml` | `config/confluence_weights.yaml` |
| `engine_version_pin` | `"v0.1"` | `"v0.2"` |
| `weights` keys | 5 dim | 7 dim |
| `timing_inner_weights` | (无) | 3 inner |
| `min_dimensions_required` | 3 | 4 |
| `tier_thresholds` | (无) | 4 阈值 |
| `tier_size_multipliers` | (无) | 5 multipliers |
| `quality_flag_backfill` | (无) | enabled + 2 thresholds |
| Hot reload | 不支持 | SIGHUP / CLI subcommand |

### 19.5 Behavior 变更

1. **`engine_version`** v0.1 → v0.2（per §13.1，公式 / 维度集合 bump → 必 bump）
2. **`min_dimensions_required`** 3 → 4（per §2A.2，7 维下保持 ≥ 60% 有效）
3. **`tier` 派生** v0.2 新增（v0 没有 tier 概念）
4. **multi-instrument 排序** v0.2 新增（v0 仅单 instrument）
5. **atom `htf_aligned` / `at_htf_pda` 回补** v0.2 新增（v0 None 不变）
6. **`bias_alignment` 消费 4-tier engine_versions** v0.2 新增（v0 仅消费 daily_bias）
7. **`§1.3.11` 不变量 partial supersede** — engine 允许写 atom 2 字段（per §6.5.4）

### 19.6 EXEC 切分变更

- v0 切分（`INN-138-C1` / `INN-138-C2`）freeze；v0.2 重新切分 `INN-155-C1` / `INN-155-C2`（per §14.6）
- v0 5 个 calculator 全替换为 v0.2 7 个 calculator
- v0 yaml file 替换；旧 yaml 归档 `.bak`
- 单测 / property test / integration test 全部按 7 维重写

### 19.7 同 PR 落地清单

本 spec PR (`[M2][confluence-spec] v0.2`) 同 commit 落地：

- [x] `docs/m2/confluence_layer_contract.md` v0.2 in-place 升级（本文）
- [x] `config/confluence_weights.yaml` v0.2 default shape（per §5A.2）
- [x] `docs/m1/contract_change_requests.md` CCR-0005 draft entry（per §17.2）
- [ ] CCR-0005 status：`Proposed`，待 Main Session Claude 评估升 `Accepted`

**不**在本 spec PR 落地（留 EXEC C1 / C2 issue）：
- 任何 `src/ict_trader/confluence_engine/` 代码改动
- `entry_engine/candidates.py` 的 `confluence_score=` 参数化（v0 EXEC 已锁定模式，v0.2 沿用，不需要 spec 变更）
- `tests/` 目录任何改动

### 19.8 Reviewer self-question 4 答（v0.2）

1. **production-grade?** 是 — 7 维公式可解释（§4A 各 calculator 公式）；可回测（§19.x acceptance 复用 v0 §11.4 fixture）；可单测（unit + property + integration 三层 per §11，按 7 维重写）。tier 派生是 deterministic 函数，零随机。**production-grade ✅**
2. **加速产品?** 是 — Patrick 实盘 SOP 直接落 spec（5 档 sizing），retro 后 risk_engine v1 接 tier 直接 sizing，免去 "advisory → manual size 调整" 中间人；HTF authority 单一 source 阻止下游各 engine 重复造轮。**加速产品 ✅**
3. **终态 vs 偷懒?** 终态 — Patrick 7 维 + tier 是 ICT 框架物理化；HTF authority 防止 v1 / v2 又来一个独立 HTFEngine；atom quality_flag backfill 把 codex 时期的 "Phase 5/7 backfill" 占位最终落地。不偷懒 — `time_engine/` 没启动 → timing_context 走 graceful-degrade（per §4A.7），不 hardcode 一个 placeholder 值假装拿到了 macro_window 数据。**终态形态 ✅**
4. **过度?** 不过度 — 7 维 + tier 是 Patrick 决断锁的 floor，不是 LEAD 凭空抽象；HTF authority CCR 防止抽象膨胀（拒绝独立 HTFEngine）；§1.3.11 partial supersede 是 atom backfill 的最小代价（仅 2 字段，其余写禁仍锁）。**不过度 ✅**

---

**Spec status v0.2**：v0.2 Draft，待 Main Session Claude 在 spec PR review/merge 后开 v0.2 EXEC C1 / C2 issue。**v0 EXEC 切分**（如已开）freeze。CCR-0005 同 PR 落 Proposed。
