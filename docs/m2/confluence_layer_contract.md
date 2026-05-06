# M2 Confluence Engine v0 Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (P0 + 叙事 P1 排序通过 2026-05-06 16:55 CST；Patrick 锁 deciding-layer 在 setup → candidate 之间，per `instructions/SOUL.md` §⓪ "A+ Checklist 可计分的入场确认" + `knowledge/conflicts.md` #039 "concept 类目 = atom 在下游 Engine 的消费契约")
- Dispatched by: Main Session Claude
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
- Investigation baseline: `74fcc2f Draft notification layer spec for M2 INN-137 (#82)`
- Current task time: 2026-05-06 17:31:46 CST / `2026-05-06T17:31:46+08:00`
- Status: Draft v0 for `INN-138`. spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW，C1）/ `ict-qa-replay`（QA-replay，C2）。

Revision history:

- v0 (2026-05-06 17:31 CST)：初版 spec。锁定五维评分骨架按 `conflicts.md` #039 concept 类目映射（geometry / event_confluence / liquidity_proximity / bias_alignment / timing），子分 `Decimal[0, 1]`，等权汇总（`weights` 走 `config/confluence.yaml`，调权不 bump engine_version；公式版本 bump 才升 version）。`ConfluenceScore` dataclass + `ConfluenceEngine.score()` sync 形态；`engine_version="v0.1"`；集成点锁在 `entry_engine.candidates.build_*_trade_candidate` 的 `confluence_score=` 入参（builder 不直接调 engine，由 orchestrator 计算后传入），与现有 `project_setup_to_trade_candidate(confluence_score=...)` 形态一致；`TradeCandidate.confluence_score` 写入既存字段（无 contract 变更，不动 `contracts.md`）；RiskDecision v0 是 advisory（写 `RiskDecision.notes`，不 reject）；多 setup 同 bar 资金竞争锁 `confluence_score` 降序排序；五维公式可解释、可单测，atom evidence 输入只用现有 13 atom + `MarketStateSnapshot` / `MarketNarrative` / `DailyBiasOutput` / `Setup.quality_flags`，**不引入派生 atom**；§17 cross-spec drift flag list — `entry_engine/candidates.py` 现有硬编码 `confluence_score=Decimal("1.0")` 行需替换 / `risk_engine/` v0 placeholder spec / `setup_engine/engine.py` v1 sort hook 需要预留；不私改其他 spec，CCR 治理由 Main Session Claude。

---

本文是 Confluence Engine v0 跨 context contract — 把"setup 已成立 + candidate 已具备 entry/SL/TP 算术"和"risk 是否 approve"中间空缺的 deciding layer 落成形：给每条 `TradeCandidate` 一个 `Decimal[0, 1]` 可解释、可回测、可单测的总分。下游 risk_engine v0 仅作 advisory 消费，不 gate；多 setup 同 bar 时按 score 降序排序送 risk。spec 不替代 `docs/m1/contracts.md`（domain contract owner 不在本 spec — 字段 `TradeCandidate.confluence_score` 已存，本 spec 只锁"谁产、产什么形态、产出后谁怎么消费"），不替代 setup_engine spec / entry_engine spec / risk_engine spec（接口契约边界写在本 spec §6 / §7 / §8，详细 detector / risk algorithm 由各自 spec 拥有）。

Confluence 是 **deciding layer** 而非 evidence layer — 它消费 evidence（atom + 结构事件 + bias），输出一个**对 setup 是否值得交易的可解释打分**；它不创造新 atom，不替 setup_engine 改变"是否成立"的判定，不替 risk_engine 决定"是否能下单"。它是 setup_engine 输出 `Setup` / `SetupDecision.confirmed` 之后、`TradeCandidate` 进入 risk_engine 之前的最后一道**软裁决 + 排序闸门**。Decision #21 在 Confluence Engine 上的物理化：`confluence_score` **不**回写到 setup 是否 emit 的判定（setup 仍 emit），只影响"哪个 candidate 先吃 risk budget"的排序。

任何修改 `ConfluenceScore` / `ConfluenceEngine` 接口签名或语义的变更必须先走 CCR；任何调整 `weights` / 子分阈值 / 子分 graceful-degrade 默认值的 yaml-only 变更不需 CCR（落 `config/confluence.yaml` 即可，但 `engine_version` 需要按 §15 锁定的规则 bump）。新增 / 删除维度（从 5 维变 6 维 / 4 维）必须 CCR + spec revision + 历史 candidate 评分 frozen。

---

## 1. 范围与不变量

### 1.1 In-range（v0）

1. **五维评分骨架按 concept 类目锁定**（per `conflicts.md` #039 — 不是凭空设计，是 corpus 类目的物理化）：`geometry_quality` / `event_confluence` / `liquidity_proximity` / `bias_alignment` / `timing_context`。每维返回 `Decimal[0, 1]` 子分；总分 `Decimal[0, 1]` 走加权和（v0 等权 0.20，权重在 `config/confluence.yaml`，运行时可改）。spec §3 / §5 详。
2. **`ConfluenceScore` dataclass**（Pydantic v2 frozen，`src/ict_trader/confluence_engine/types.py`）：`total_score: Decimal | None`、`subscores: dict[ConfluenceDimension, Decimal | None]`、`evidence: list[EntityRef]`、`computed_at: datetime`、`engine_version: str`、`weights_used: dict[ConfluenceDimension, Decimal]`、`fail_reasons: list[str]`、`degraded_dimensions: list[ConfluenceDimension]`。spec §3.1 详。
3. **`ConfluenceEngine` class**（`src/ict_trader/confluence_engine/engine.py`）：`def score(setup_decision, snapshot, narrative, daily_bias, setup) -> ConfluenceScore`。**sync**（纯计算，无 I/O — 不涉及 LLM / DB / 网络；future 若把 narrative-LLM 评分内嵌再升 async，本 v0 保持 sync）。spec §3.2 详。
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

## 2. 五维评分骨架（per conflicts.md #039）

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

## 4. 五维评分公式 — 子分计算细节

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

## 5. Config — `config/confluence.yaml`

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

## 8. Multi-setup Same-bar Resource Competition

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
- **Status (2026-05-06, INN-153 [drift-consol])**: **Accepted as `CCR-0006`** in `docs/m1/contract_change_requests.md` §11. `contracts.md` §6.2 已加 `confluence_score` producer / consumer / evidence trail / frozen 语义段（字段类型不变）；INN-138 EXEC C1 既有硬编码 `Decimal("1.0")` 由 C1 EXEC follow-up 切换成 keyword-only 入参（不在本 CCR 写域）。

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
