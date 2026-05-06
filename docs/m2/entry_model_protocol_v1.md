# M2 Entry Model Protocol v1 Contract

- Activity Actor: `ict-architecture-lead`
- Approved By: User (wave-2 派单 2026-05-07 + Patrick anti-laziness 守则 lock 2026-05-07)
- Dispatched by: Main Session Claude (备用账号)
- Issue: `INN-166` `[Design] M2_EntrySpec_ArchLead_EntryModelProtocolV1`
- Current task time: 2026-05-07 07:06:51 CST / `2026-05-07T07:06:51+08:00`
- Source:
  - `docs/m1/contracts.md` §6.1 SetupDecision (`setup_model: "UNICORN" | "OTE"`，本 spec 通过 CCR-0011 扩到 8 model) / §6.2 TradeCandidate (`confluence_score: Decimal | None`) / §3.3 Unicorn / OTE Setup Evidence Requirements / §4.4 Ref Resolution Invariant
  - `docs/m1/contract_change_requests.md` §17.4 SetupQualityFlags model-specific 字段隔离 directive (Accepted by `INN-153 [drift-consol]` 2026-05-06；本 spec 是该 directive 在 Protocol layer 的物理化) / CCR-0007 (`TradeCandidate.confluence_score` producer formalization)
  - `docs/bounded_contexts.md` §10 Entry Model Context / §9 Setup Context（本 spec 锁 entry_engine 内部分层，不替 §9 Setup Context 改"是否成立"判定）
  - `docs/m2/confluence_layer_contract.md` v0.2 §6 集成点 / §7 RiskDecision Consumer / §8 Multi-setup Same-bar Resource Competition（本 spec §7.3 引用 confluence boundary，不替 confluence spec 锁权重）
  - `docs/m2/risk_layer_contract.md` v1 §1.3 / §6 dead_man_switch v0 / §7 Multi-setup Same-bar Resource Competition（本 spec §7.4 引用 risk boundary，不替 risk spec 锁阈值）
  - `instructions/SOUL.md` §⓪ "atom_minimalism — atom 不混业务标签"（Decision #21 物理化在 quality_flags 隔离上的根因）
  - `instructions/Project_Memory_and_Strategy.md` Decision #21 (识别 / 质量分离铁则) / Decision #27 (Taxonomy v2.1 五层架构 atoms / detectors / sops / engines / system)
  - `knowledge/conflicts.md` #024 (OTE 62/79 硬边界) / #040 (ARMED setup INVALIDATED 误触发 — passive limit-order 语义)
  - `knowledge/sops/entry/{unicorn,ote,silver_bullet,ict_2022,osok,turtle_soup,venom,ifvg}.yaml`（8 个 SOP）
  - `src/ict_trader/entry_engine/base.py`（现 v0 `EntryDetectorProtocol` Protocol）/ `src/ict_trader/entry_engine/models.py`（`Setup` / `SetupQualityFlags` / `SetupState` v0 shape）/ `src/ict_trader/entry_engine/unicorn.py` / `src/ict_trader/entry_engine/ote.py`（v0 实施）/ `src/ict_trader/entry_engine/candidates.py`（builder 集成点）
  - `src/ict_trader/core/setup.py`（`SetupModel` enum，v0 仅 `UNICORN` / `OTE`，本 spec 通过 CCR-0011 扩到 8）
- Investigation baseline: `b6d7aaf M2 INN-157 [atom] HTF PDA multi-timeframe overlap detector — Confluence LocationScore core input (#109)`
- Status: Draft v1.1 for `INN-166`. spec-only；INN-EXEC 实施由 Main Session Claude 在本 spec PR review/merge 后创建并指派 `ict-trading-flow`（FLOW，E1：Setup contract 扩 + 通用化 SetupQualityFlags + Unicorn/OTE 升 Protocol；E2：Setup state machine v1 wiring；6 个 future entry SOP impl issue 不在本 spec scope，由 wave-3 trading-flow 后续派单）。

Revision history:

- v1 (2026-05-07 07:06 CST)：初版 spec。锁定 `EntryModelProtocol` 9 method 签名（`detect` / `score_quality` / `arm` / `step_state` / `attach_quality_flags` / `compute_sl_tp` / `evaluate_invalidation` / `expire_check` / `explain`），物理化 W1-01 drift-consol §17.4 directive（`SetupQualityFlags` 通用 / `<Model>SpecificFlags` 模型私有），列举 8 个 `<Model>SpecificFlags` schema（Unicorn / OTE / SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG），起草 CCR-0011 (`SetupModel` enum 扩 2→8) 与 CCR-0012 (`Setup.specific_flags: SpecificFlags | None` 字段加入)，给出 Unicorn / OTE v0 → Protocol v1 migration plan（不在本 PR 改 src/）。Activity Actor: `ict-architecture-lead`；Approved By: User (wave-2 派单 + anti-laziness 守则 2026-05-07)；Dispatched by: Main Session Claude (备用账号)。
- v1.1 (2026-05-07 07:41 CST)：响应 Main Session Claude (PM) 协调依赖 ask（issue comment 2026-05-07 07:40 CST）— 显式化 W1-01 directive 在 `EntryModelProtocol` 中的三层 enforcement 机制（typed Generic `Protocol[SpecificFlagsT]` 编译期保证 + Pydantic v2 discriminated union 序列化期保证 + `Setup` model_validator 运行期 fail-closed enforce），新增 §3.4 "Enforcement mechanism" 段全文锁定，并把 §2.1 / §2.3 / §1.1.1 / §1.3.13 全部更新为 typed Generic 形态。无 W1-01 directive 与 EntryProtocol 设计冲突（spec §3.2 / §4 已物理化 directive，§3.4 仅澄清 *如何* enforce 而非 *是否* enforce）— 不需要新 CCR；CCR-0011 / CCR-0012 内容保持 v1 锁定。Activity Actor: `ict-architecture-lead`；Dispatched by: Main Session Claude (备用账号)。

---

## 0. Patrick anti-laziness pledge (echo verbatim per CLAUDE.md 2026-05-07 lock)

> 我不会偷懒。我不会用简单的办法、用 TODO、用注释、或用 stub/pass 假装完成。
> 每个字段、每个分支、每个 quality flag 我都真实实现并写测试覆盖。
> 我提交的代码必须能通过 PM 复跑同样命令得到同样数字结果。

本 spec 是 spec-only PR，**不写 src/ impl**；上述 pledge 适用本 spec 范围内的 spec / contract / CCR 起草工作 — 即不允许 spec 文本里出现 "TBD" / "Out of scope (decide later)" 占位假装锁定，每条 invariant / 字段 / state transition / acceptance 必须有明确归属、明确语义、明确归因到 source ref。EXEC 落地 PR 由 trading-flow 在后续 INN-EXEC issue 中按本 spec 严格实施，pledge 同步 echo。

---

本文是 Entry Model Protocol v1 跨 context contract — 把 entry_engine 从 "Unicorn / OTE 各写一个 detector class，签名只锁 `detect(snapshot, bias) -> list[Setup]`" 升级到 "8 个 entry model 全按统一 Protocol 9 method 实现，Setup state machine v1 显式化，扩展接近零成本"。spec 不替代 `docs/m1/contracts.md`（domain contract owner 不在本 spec — `SetupDecision` / `TradeCandidate` 字段语义 §6.1 / §6.2 已锁，本 spec 只在 SetupModel enum 扩与 Setup `specific_flags` 字段加入两处起 CCR），不替代 `docs/m2/confluence_layer_contract.md`（confluence v0.2 是 deciding layer，本 spec 是 entry detection / state machine layer，二者职责正交），不替代 `docs/m2/risk_layer_contract.md`（risk v1 是 safety layer，与本 spec 同样正交），不替代 8 个 entry SOP yaml（SOP 是知识层 source of truth，本 spec 是 Engine 层 Protocol 实施契约，per Decision #27 "SOP yaml = 数据，Engine = 代码"）。

Entry Model 是 **detection + state-machine + audit** 复合 layer — 它消费 evidence（atom snapshot + bias + plan）+ governance state（Setup 自身的 ARMED / TRIGGERED / FILLED / CLOSED / EXPIRED / INVALIDATED 状态机），输出 `Setup` 实体（含完整 entry/SL/TP arithmetic + supporting atom refs + 通用 `SetupQualityFlags` + 模型私有 `<Model>SpecificFlags` + `explain` 审计串）。它不创造新 atom，不替 setup_engine 改变 `SetupDecision.status` 判定（per `bounded_contexts.md` §10 边界 — Entry Model 把 setup 转成可执行候选，不是反过来），不替 confluence_engine 改 score，不替 risk_engine 改 reject。Decision #21 在 Entry Model 上的物理化：geometric / temporal precondition 是 emit gate；`SetupQualityFlags` 与 `<Model>SpecificFlags` **不参与** `detect` emit gate，只承载 quality 信号供下游 confluence / risk / review 消费。

任何修改 `EntryModelProtocol` 9 method 签名 / `Setup` schema / `SetupQualityFlags` schema / `<Model>SpecificFlags` schema / `SetupModel` enum 集合的变更必须先走 CCR；任何调整 detector 内部参数（`tick_size` / `min_overlap_ticks` / `confluence_lookback_minutes` 等 detector-private config）不需 CCR（落 detector dataclass + 对应 SOP yaml `parameters` 段即可）。新增 / 删除 entry model（从 8 变 9 / 7）必须 CCR + spec revision + `SetupModel` enum bump。

---

## 1. 范围与不变量

### 1.1 In-range（v1）

1. **`EntryModelProtocol[SpecificFlagsT]` typed Generic 9 method 签名锁定**：`src/ict_trader/entry_engine/base.py::EntryModelProtocol`（v0 现 `EntryDetectorProtocol` 仅 1 method，本 spec 重命名 + 扩 9 method + Generic 化）。Protocol 通过 `TypeVar SpecificFlagsT bound=BaseModel` 参数化，让每个 detector 在 class declaration 时绑定自己的 `<Model>SpecificFlags`（如 `class UnicornEntryDetector(EntryModelProtocol[UnicornSpecificFlags])`），从而在 mypy strict 下编译期保证 `score_quality` / `arm` 的 specific_flags 类型与 detector model 一致 — 配合 §3.4 三层 enforcement。9 method 全是 instance method（detector 是 stateful class，构造时接 `<Model>EntryConfig` dataclass + tick_size / 风控参数；method 自身仍是 pure compute — 无 I/O，per §1.3.10）。spec §2 详。9 method：`detect()` / `score_quality()` / `arm()` / `step_state()` / `attach_quality_flags()` / `compute_sl_tp()` / `evaluate_invalidation()` / `expire_check()` / `explain()`。
2. **`Setup` schema v1 扩字段** — 既存字段全保留（`id` / `model_name` / `symbol` / `timeframe` / `direction` / `formation_ts` / `entry_price` / `sl_price` / `tp1_price` / `tp2_price` / `state` / `supporting_atom_refs` / `quality_flags` / `explain`）；新增 `specific_flags: SpecificFlags | None`（`SpecificFlags` 是 8 个 `<Model>SpecificFlags` 的 discriminated union，per §3.3）。`Setup` 仍 `model_config = ConfigDict(frozen=True, validate_assignment=True)` — state machine 步进通过 `model_copy(update={...})` 产生新实体，不 in-place mutate。本字段加入需要 CCR-0012（spec §9.2）。
3. **`SetupQualityFlags` 通用化** — 移除 model-specific 字段（`overlap_size_ticks` / `dealing_range_clear` / `entered_at_sweet_spot`），保留通用：`bias_aligned: bool`（mandatory）/ `killzone: bool | None` / `news_blackout: bool | None` / `htf_narrative_clear: bool | None` / `near_dol: bool | None`。所有 model-specific 字段全部下沉到 `<Model>SpecificFlags`（per §4）。物理化 W1-01 drift-consol §17.4 directive（已 Accepted by `INN-153`）。
4. **8 个 `<Model>SpecificFlags` schema 全锁**：`UnicornSpecificFlags` / `OTESpecificFlags` / `SilverBulletSpecificFlags` / `ICT2022SpecificFlags` / `OSOKSpecificFlags` / `TurtleSoupSpecificFlags` / `VenomSpecificFlags` / `IFVGSpecificFlags` — 每个 Pydantic v2 frozen + `extra="forbid"`，字段集合从对应 SOP yaml 推导（spec §4 详）。Discriminator 字段 `model_name: SetupModel` 保证 `Setup.specific_flags` 与 `Setup.model_name` 一致（model_validator enforce，per §3.3）。
5. **`SetupModel` enum 扩 2 → 8**：`UNICORN` / `OTE` (现存) + `SILVER_BULLET` / `ICT_2022` / `OSOK` / `TURTLE_SOUP` / `VENOM` / `IFVG`（新增 6 个）。每个值与对应 SOP yaml `id` 严格对齐（去掉 `_SOP` / `_ENTRY_SOP` / `_MODEL_SOP` 后缀，全大写）。本扩展需要 CCR-0011（spec §9.1） — `contracts.md` §6.1 SetupDecision `setup_model` 类型从 `"UNICORN" | "OTE"` 扩到 8 字符串 union，向后兼容（既存 `UNICORN` / `OTE` 值不动）。
6. **Setup state machine v1 显式化**：v0 `SetupState` 已含 6 状态（`ARMED` / `TRIGGERED` / `FILLED` / `CLOSED` / `EXPIRED` / `INVALIDATED`）但 v0 detector 只 emit `ARMED`；v1 透过 `step_state()` / `expire_check()` / `evaluate_invalidation()` 把 5 transition 全部 wire 起来。spec §6 锁完整 transition table。state 字段无 contract 变更（既存枚举值不动，不增不删）。
7. **集成点保持向后兼容**：`build_unicorn_trade_candidate` / `build_ote_trade_candidate` / `project_setup_to_trade_candidate` 签名不变（v1 仅消费新增 `specific_flags` 字段做 evidence 投影，不破现有 caller）。`paper-run` daemon / replay loop 调用顺序：`detect()` → `score_quality()` → `arm()` → `attach_quality_flags()` → builder → confluence_engine → risk_engine（spec §7.2 详）。
8. **Migration plan**：Unicorn / OTE v0 implementations（`src/ict_trader/entry_engine/unicorn.py:92-401` / `ote.py:92-415`） → Protocol v1 升级在 trading-flow EXEC follow-up issue 落地（E1）；6 个 future entry SOP（SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG）impl 不在本 spec 写域，由 wave-3 trading-flow 后续 INN-EXEC 派单。spec §8 详。
9. **Test 矩阵**：unit（每个 9 method 独立单测 + 8 model 各自最小 fixture 走 detect→arm→step_state 全路径）+ property-based（hypothesis：state transition determinism + Setup frozen 不破 + arithmetic bullish/bearish 镜像）+ integration（M1 fixture 风格 setup_engine → entry_engine → confluence_engine 端到端，至少 Unicorn + OTE 全跑通；6 个 future entry model 最小 stub fixture 等 EXEC follow-up 覆盖）。spec §10 详。
10. **CCR-free 增量空间**：调整 detector 内部 config dataclass 字段（如 `min_overlap_ticks` / `fallback_rr` / `confluence_lookback_minutes`）不需 CCR；新增 `<Model>SpecificFlags` 内**纯非破坏性** optional 字段（`new_field: bool | None = None`）不需 CCR；新增 `explain` 字符串字段不需 CCR；调整 `SetupQualityFlags` 通用字段语义不需 CCR（但需要 spec §3.2 同步更新 + spec revision）。新增 entry model（如 v1.1 加 "BPR Reclaim Model"）需要 CCR + 新 `<Model>SpecificFlags` + `SetupModel` enum bump。

### 1.2 Out-of-range（v1 不做，需要后续 CCR / issue 推进）

1. **6 个 future entry model（SilverBullet / ICT2022 / OSOK / TurtleSoup / Venom / IFVG）src/ impl**：本 spec 仅锁 Protocol 签名 + 8 个 `<Model>SpecificFlags` schema；6 个 detector class（`silver_bullet.py` / `ict_2022.py` / `osok.py` / `turtle_soup.py` / `venom.py` / `ifvg.py`）实施由 wave-3 trading-flow EXEC follow-up issue 一一落地（每个独立 INN-EXEC，参照 Unicorn / OTE 现有 pattern + 本 spec §2 method 签名）。
2. **OSOK weekly scheduling**：OSOK SOP 是 weekly mode (`trigger.mode: scheduled, frequency: weekly`)，与日内 detect-on-bar-close 模式不同；本 spec 把 OSOK detector 设计为 "weekly scheduled trigger 调 `detect()` 一次产 `OSOKWeeklyPlan` setup，后续 step 6 (LTF Entry Model 选择) 委托给 Unicorn / OTE / ICT2022 detector 子流程"。weekly trigger 与 `scheduler_layer_contract.md` §2 / §3 集成路径在 OSOK impl PR 锁，本 spec 仅约定 detector 接收 weekly bias 而不是 daily bias 的输入区分（per §2.2.4 input variant）。
3. **OSOK step 3 LLM Planning hybrid**：OSOK SOP `step 3 Planning executor_hint: llm`；本 spec 不锁 LLM call protocol（由 `bias_layer_contract.md` weekly engine 负责）— OSOK detector 只消费 LLM 已产出的 `WeeklyBiasOutput` / `MarketNarrative` 字段，不直接调 LLM。
4. **`AtomSnapshot` → `MarketStateSnapshot` 收编**：v0 `entry_engine/base.py::AtomSnapshot` 是 legacy local snapshot（per `contracts.md` §15 第 2 条 followups list："M1 目标是由 `MarketStateSnapshot` 替代或包装它"）；本 spec **保留 v0 `AtomSnapshot`** 作为 detector input 类型（避免大手术），但要求 v1 detector 同时接受 `MarketStateSnapshot` 投影 — 投影适配器由 trading-flow EXEC E1 在本 spec accepted 后 follow-up 落地。完全收编留 v1.1 + 单独 CCR。
5. **detector 内 LLM 调用**：v1 8 个 model 全 `executor: code_primary`（OSOK 是 hybrid，但 step 3 由 weekly engine LLM 处理，不在 detector）；任何 detector 内嵌 LLM call（如 "用 Claude 算 Silver Bullet narrative quality 0.0-1.0"）留 v2，需 CCR + `llm_provider_contract.md` 配套。
6. **Multi-timeframe detect**：v1 detector 单 timeframe（与 `AtomSnapshot.timeframe` 一致）；多 TF 跨 detect（"M5 Unicorn 在 H1 BSL 附近 boost"）由 ConfluenceEngine v0.2 LocationGroup 处理（per `confluence_layer_contract.md` v0.2 §2A），不在本 spec scope。
7. **detector cache / memoization**：v1 detector 是 stateless pure compute，每次 `detect()` 完整扫一遍 snapshot；同 bar 复算（`paper-run` 同 tick 多次调）不内置 cache。Caller 自己负责 dedup（按 `setup.id` 去重）。Cache 留 v1.1 ops tool。
8. **Per-symbol detector 实例化**：v1 detector 实例化是 caller 的责任（`paper-run` daemon 启动时按 `symbol` 拼 detector instance 注册到 `EntryEngineRouter`）；spec 不锁 router 实现，由 trading-flow EXEC E1 决定（典型："dict[str, EntryModelProtocol]" key=`f"{symbol}:{model}"`）。
9. **Setup 持久化 schema**：v1 不在 PG 落 `setup_log` 专表（既存 `audit_log` 通用表 + structlog 即可，per `storage_layer_contract.md`）。专表留 v1.1。
10. **`Setup` → `TradeCandidate` 1:N projection**：v0 现 `build_unicorn_trade_candidate` 1:1 投影；v1 不引入 1:N（同一 Setup 派多个 candidate，如 "OTE 在两个 timeframe 同时入场"）— 该需求由上游 detect 层产 N 个独立 Setup 满足，不在 builder 层做 fan-out。fan-out 留 v2.0 if 业务需要。
11. **detector 重试 / backoff / 限流**：v1 detector 是 sync pure compute，无 retry / circuit-breaker（无 I/O，无失败模式除 EntryDetectorError）。Caller 不需要 retry layer。
12. **detect 失败回写 `MarketStructureEvent.quality_flags`**：v1 detector 不写回 atom（per `confluence_layer_contract.md` v0.2 §6.5 只允许 ConfluenceEngine 回补 `htf_aligned` / `at_htf_pda` 2 字段；其余 atom mutation 全禁）；detector 自己产生的 quality 全部进 `Setup.quality_flags` / `Setup.specific_flags`，不污染 atom。
13. **Backtest re-detect tool**：v1 不提供 "用新 protocol_version 把历史 atom snapshot 重 detect 一遍" 工具；历史 Setup 一旦写入 frozen。版本对比由分析脚本临时跑（不在 spec scope）。
14. **detector A/B testing harness**：v1 不内嵌 "半 setup 走 v1 / 半走 v1.1 detector" online A/B；版本切换走 daemon 重启 + git tag。
15. **Confluence-driven detect gating**：v1 detector 不读 confluence_score；confluence 是 deciding layer，detector 是 detection layer，反向依赖会产生循环。

### 1.3 不变量

1. **Detection layer + state-machine layer，不是 deciding layer**：Entry Model 输出 `Setup` 实体（含 entry/SL/TP arithmetic + supporting refs + quality flags + state）；它**不**写 `SetupDecision.status`、**不**写 `TradeCandidate.confluence_score`、**不**写 `RiskDecision.status`、**不**创造 atom（`MarketStructureEvent`）。`supporting_atom_refs` 是 "detect 时引用了哪些 atom" 的 audit trail，不是新 atom。
2. **Decision #21 物理化**：trigger 类 atom（gap / delivery / key_level）+ event 类 atom（sweep / MSS / displacement）参与 `detect()` emit gate（geometric / temporal precondition）；**`SetupQualityFlags` 与 `<Model>SpecificFlags` 全部不参与 emit gate** — 它们只是 quality 信号供下游 confluence / risk / review 消费。任何把 quality_flag 倒挂回 emit gate 的实现 = bug，必须 reject。
3. **atom_minimalism（`SOUL.md` §⓪）**：通用 `SetupQualityFlags` 不携带任何 model-specific 字段（per W1-01 §17.4 directive）；`<Model>SpecificFlags` 不携带任何能用通用字段表达的语义（如 `bias_aligned` 在通用，不在 specific）。新增字段时必须先判定 "能否在 ≥2 个 entry model 复用" — 能复用 = 通用字段；只有 1 个 model 用 = specific 字段。spec §3.2 锁通用字段集合，§4 锁每 model specific 字段集合，越界即 reject。
4. **None / True / False 三态语义统一**（per Decision #21 + `feedback_quality_flag_none_convention`）：`bias_aligned: bool` 是 mandatory（每个 detector 都能算 bias 对齐）；其余 `bool | None` 字段 — `None` = 数据缺失 / layer 未实现 / pending backfill，**不是** False；`True` = quality 好；`False` = quality 差但仍 emit。Consumer 比较必须 `is True` / `is False`，禁止 `if flag:`（None 会被当 False 静默吞）。`<Model>SpecificFlags` 数值字段（`overlap_size_ticks: int | None`）同语义 — `None` = 该字段无法计算（如 atom 缺）。
5. **Frozen Setup 一旦写入不变**：`Setup` 在 detector emit 时写入即 frozen（per `model_config = ConfigDict(frozen=True, validate_assignment=True)` 既存）；后续 state machine 步进通过 `model_copy(update={"state": ..., "explain": [...]})` 产生新实体；`step_state()` / `evaluate_invalidation()` / `expire_check()` 返回值全是新 `Setup` 实例，不 in-place mutate。Setup `id` 在 model_copy 时**保持不变**（同一 setup lifecycle 用同一 id 关联）。
6. **永不返回违反 trade arithmetic 的 Setup**：`compute_sl_tp` 必须保证 BULLISH `sl < entry < tp1 (< tp2)` / BEARISH `tp2 (< tp1) < entry < sl`（既存 `Setup._validate_trade_arithmetic` model_validator 强制）；detector 内部计算异常 → raise `EntryDetectorError`，不 emit 残缺 Setup。
7. **detector pure compute**：detector 实例化（`__init__`）是 唯一允许 side-effect 的位点（dataclass freeze）；所有 method 全 sync + pure（无 I/O，无随机，无时间依赖 — `formation_ts` / `triggered_at` 由 caller 传入 deterministic timestamp，与 `snapshot.snapshot_ts` 一致）。Replay 必须 deterministic — 同 input → 同 output bit-for-bit。
8. **No detector private structure leak**：detector 只读 contract-level entity（`AtomSnapshot` / `MarketStateSnapshot` 投影 / `DailyBiasOutput` / `WeeklyBiasOutput` / `TradingPlan`）；**不**读 `setup_engine` / `confluence_engine` / `risk_engine` / 其他 detector 的私有 dataclass / cache / 内部 state。
9. **Caller transparency**：调 9 method 不要求 caller 知道 model-specific geometry / `<Model>SpecificFlags` 字段集合；Protocol 是 "黑盒 detector"，输入标准 entity → 输出 `Setup`；新增 entry model 不要求 caller 改代码（`EntryEngineRouter` 按 `setup.model_name` 路由）。
10. **No I/O in protocol methods**：9 method 全 sync + 无 I/O — 不调 LLM / DB / 网络 / 文件 / Redis；I/O 全部留给 caller（orchestrator / scheduler）。OSOK weekly trigger 由 scheduler 拉 weekly bias 后传给 detector，detector 自己不主动拉。
11. **No write-back to snapshot / bias / plan**：detector method 全部不写任何回 input entity；输出只有 `Setup`（detect / arm / step_state / attach_quality_flags / evaluate_invalidation / expire_check 6 method） / `tuple[Decimal, Decimal | None, Decimal | None]`（compute_sl_tp） / `dict[str, Decimal | None]`（score_quality）/ `list[str]`（explain）。
12. **No backwards-incompatible signature changes without CCR**：9 method 签名 v1 锁定；新增 keyword-only optional 参数（如 `correlation_id: str | None = None`）不需 CCR；新增 / 删除 positional 参数 / 新增 required keyword 参数 → CCR。`Setup` 字段新增 default optional → 不需 CCR（向后兼容）；新增 required → CCR。`<Model>SpecificFlags` 同规则。
13. **`SetupQualityFlags` 与 `<Model>SpecificFlags` discriminator 三层 enforce 一致性**（per §3.4）：Layer 1 `EntryModelProtocol[SpecificFlagsT]` typed Generic 编译期保证；Layer 2 Pydantic v2 discriminated union（`model_name: Literal[SetupModel.X]` discriminator field 在 `<Model>SpecificFlags` 上）序列化 / 反序列化期保证；Layer 3 `Setup` model_validator (`mode="after"`) 运行期 fail-closed enforce `setup.specific_flags is None or setup.specific_flags.model_name == setup.model_name`，违反 → ValueError + setup 不构造。三层叠加（不是二选一）— 不变量是 cross-model leakage 在任何路径（detector 实施 / caller 传参 / JSON 反序列化 / model_copy 单字段改）都被 reject。
14. **State transition table 完整覆盖**：`step_state` / `evaluate_invalidation` / `expire_check` 三 method 共同覆盖 `ARMED → {TRIGGERED, EXPIRED, INVALIDATED}` / `TRIGGERED → {FILLED, INVALIDATED}` / `FILLED → CLOSED` 全 transition。任何 state 进入 后续都有出口（不能 stuck）— spec §6.2 列举每个 transition 的触发条件 + caller 协议。

---

## 2. EntryModelProtocol — 9 method spec

### 2.1 设计动机 + Protocol 形态（typed Generic）

v0 `EntryDetectorProtocol`（`src/ict_trader/entry_engine/base.py:82-100`）只锁 1 method `detect(snapshot, bias) -> list[Setup]`；其余 setup lifecycle（state machine 推进 / SL/TP 重算 / quality flag backfill / invalidation 评估 / expire 判定 / explain 渲染）在 v0 detector class 里**散落**或**根本没实施**（v0 仅 emit ARMED，state-machine evolution 留 v1）。8 个 entry model 各写一遍 lifecycle 会重复劳动 + 漂移；统一 9 method Protocol 是把 "detector class 必须满足的契约" 显式化，让 8 个 model 各自只填业务公式（`<Model>SpecificFlags` / overlap 几何 / 7-step detection sequence），lifecycle / explain / quality flag plumbing 全部模板化。

v1 Protocol shape（typed Generic — per §3.4 enforcement layer 1）：

```python
from typing import Generic, Protocol, TypeVar, runtime_checkable
from pydantic import BaseModel

SpecificFlagsT = TypeVar("SpecificFlagsT", bound=BaseModel, covariant=True)


@runtime_checkable
class EntryModelProtocol(Protocol[SpecificFlagsT]):
    """Every entry-model detector honors this contract.

    Generic param ``SpecificFlagsT`` binds the detector to its model-private
    quality flags class (e.g. ``UnicornSpecificFlags`` for the Unicorn detector).
    Mypy strict + Pyright reject any detector that returns a wrong specific flags
    type — see §3.4 enforcement layer 1.
    """

    MODEL: ClassVar[SetupModel]  # detector self-identify (per §5.2)

    def detect(self, snapshot, bias, *, plan=None) -> list[Setup]: ...
    def score_quality(self, setup, snapshot, bias) -> tuple[SetupQualityFlags, SpecificFlagsT]: ...
    def arm(self, setup_draft, quality_flags, specific_flags: SpecificFlagsT) -> Setup: ...
    def step_state(self, setup, snapshot, *, fill_event=None) -> Setup: ...
    def attach_quality_flags(self, setup, *, flags_update=None, specific_flags_update=None) -> Setup: ...
    def compute_sl_tp(self, *, direction, trigger_geometry, snapshot, bias) -> tuple[Decimal, Decimal, Decimal | None, Decimal | None]: ...
    def evaluate_invalidation(self, setup, snapshot, bias) -> InvalidationVerdict: ...
    def expire_check(self, setup, snapshot) -> Setup: ...
    def explain(self, setup, *, verbosity="compact") -> list[str]: ...
```

每 detector 实施时绑定 Generic 参数：

```python
class UnicornEntryDetector:
    """Implements EntryModelProtocol[UnicornSpecificFlags]."""

    MODEL: ClassVar[SetupModel] = SetupModel.UNICORN

    def score_quality(self, ...) -> tuple[SetupQualityFlags, UnicornSpecificFlags]: ...
    def arm(self, ..., specific_flags: UnicornSpecificFlags) -> Setup: ...
    # ...
```

Mypy strict 在 detector 实施时校验：若 `UnicornEntryDetector.score_quality` 不慎返回 `OTESpecificFlags`，编译错；若调用方对 `UnicornEntryDetector.arm` 传入 `OTESpecificFlags`，编译错。这是 enforcement layer 1（§3.4 详）。

`@runtime_checkable` 的存在让 caller 可以 `isinstance(obj, EntryModelProtocol)` 校验任意对象是否实现 9 method 结构；Generic 参数在 runtime_checkable 下被 erase（Python 标准行为），所以 isinstance 检查只校验 method 存在性，不校验 specific_flags 类型 — 类型校验由 Pydantic discriminated union（layer 2）+ Setup model_validator（layer 3）兜底。

9 method 的归类（per `bounded_contexts.md` §10 Entry Model Context 责任清单）：

| 归类 | Method | 责任 |
| --- | --- | --- |
| Detection（emit gate） | `detect()` | 扫 snapshot 找出 ARMED 候选 |
| Detection（geometry） | `compute_sl_tp()` | 依据 trigger 几何算 entry/SL/TP arithmetic |
| Detection（quality） | `score_quality()` / `attach_quality_flags()` | 算 + 附加 quality flags（通用 + specific） |
| State-machine | `arm()` / `step_state()` / `evaluate_invalidation()` / `expire_check()` | lifecycle 推进 |
| Audit | `explain()` | 渲染 audit 串供 review / log / fixture diff |

9 method 全 instance method（detector 是 stateful class，构造时持有 `<Model>EntryConfig` + tick_size / 风控参数），但 method 本身全 pure compute（per §1.3.7）。

### 2.2 Method 1: `detect()`

```python
def detect(
    self,
    snapshot: AtomSnapshot,
    bias: DailyBiasOutput | WeeklyBiasOutput,
    plan: TradingPlan | None = None,
) -> list[Setup]: ...
```

**Inputs**：

- `snapshot: AtomSnapshot` — 当前 bar 的 atom 全集（per `entry_engine/base.py:46-79`）；symbol / timeframe 与 detector 实例化时绑定的一致（detector 自己 `_validate_snapshot_consistency` 校验，per `unicorn.py:142-165` v0 既有）。
- `bias: DailyBiasOutput | WeeklyBiasOutput` — daily（默认 7 个 model）或 weekly（OSOK 专用，per §2.2.4）。`DailyBiasOutput.bias_direction == NEUTRAL` → 直接 `return []`（不强行 emit，per Unicorn v0 既有）。
- `plan: TradingPlan | None = None`（keyword-only optional） — 可选 trading plan（含 `draw_on_liquidity` ref / `allowed_directions` / `risk_budget`）。v0 默认 `None`（detector 不消费 plan，仅消费 bias）；v1 detector 实施时若需要 plan-level filter（如 ICT2022 step 5 时间窗 + plan session 一致性）可读，不强制。

**Outputs**：`list[Setup]` — 0 或多个 ARMED 候选；每个 Setup 必须 `state == ARMED` + 完整 entry/SL/TP arithmetic + `supporting_atom_refs` + `quality_flags` + `specific_flags`（如适用）+ `explain`（最少 1 条 step-by-step 解释）。空 list 表示 "本 snapshot 无 setup"，**永不** raise on absence。

**Pre-conditions**：

- `snapshot.symbol == self._cfg.symbol`（detector 实例化时绑 symbol）；不一致 → `EntryDetectorError`（snapshot/atom symbol 错配）。
- `snapshot.timeframe == self._cfg.timeframe`；不一致 → `EntryDetectorError`。
- bias 类型与 detector model 期望一致（OSOK 期望 weekly，其余 7 期望 daily）；不一致 → `EntryDetectorError("OSOK detector expects WeeklyBiasOutput")`。

**Post-conditions**：

- 每个返回的 Setup `formation_ts == snapshot.snapshot_ts`（per Unicorn v0 `setup.formation_ts=snapshot.snapshot_ts`）。
- 每个 Setup `model_name == self.MODEL`（detector class attribute，e.g. `UnicornEntryDetector.MODEL = SetupModel.UNICORN`）。
- 每个 Setup `direction != Direction.NEUTRAL`（emit gate；per `TradeCandidate._disallow_neutral_direction` 既有 invariant）。
- 每个 Setup 通过 `Setup._validate_trade_arithmetic` model_validator（per `models.py:133-170` 既有）— direction-respecting 价格序排正确，否则 detector 内部 bug。

**Failure semantics**：

- atom 不一致 / symbol mismatch / timeframe mismatch → raise `EntryDetectorError`（input 显式坏）。
- atom 缺失（如 Unicorn 没 active breaker） → `return []`（不 raise）。
- 内部计算异常（除零 / Decimal overflow）→ catch + log warn + skip 这一组合，不破其他组合的 detect。

**Idempotency**：同 snapshot + 同 bias 多次调用 → 返回相同 Setup list（id 字段除外，因为 `id: UUID = Field(default_factory=uuid4)` — caller 若需要 deterministic id，需在 setup_engine 层做 dedup）。

**v0 → v1 兼容**：本 method 签名 keyword-only `plan` 参数是 v1 新增 optional default None；v0 call site `detector.detect(snapshot, bias)` 不需要改。

#### 2.2.1 Per-model detect contract（8 个 entry model）

每个 model 的 detect 业务公式 source-of-truth 来自对应 SOP yaml `detection_sequence` 段；本 spec 仅锁高层 input/output 形态：

| Model | SOP source | trigger 几何 | bias type | detect 是否在每根 closed bar |
| --- | --- | --- | --- | --- |
| `UNICORN` | `unicorn.yaml` 7 步 | Breaker ∩ FVG overlap | `DailyBiasOutput` | 是 |
| `OTE` | `ote.yaml` 6 步 | OTEZone + (FVG | OB) overlap | `DailyBiasOutput` | 是 |
| `SILVER_BULLET` | `silver_bullet.yaml` 6 步 | sweep + displacement + FVG within SB time window | `DailyBiasOutput`（可选；per SOP `require_daily_bias=False`） | 是（仅 SB 窗口内） |
| `ICT_2022` | `ict_2022.yaml` 6 步 | sweep + MSS + displacement + FVG + PD-zone | `DailyBiasOutput` + `SessionBiasOutput`（detector 自己组合） | 是 |
| `OSOK` | `osok.yaml` 13 步 | weekly DOL + MSS pivot day + LTF entry model 子调度 | `WeeklyBiasOutput` | **否**（weekly cron，per scheduler_layer_contract §2 `osok_planner` job） |
| `TURTLE_SOUP` | `turtle_soup.yaml` 4 步 | partially-rebalanced FVG + sweep + swing shift | `DailyBiasOutput` | 是 |
| `VENOM` | `venom.yaml` 5 步 | window range + sweep + FVG + MSS within Venom window | `DailyBiasOutput`（可选；SOP 不强制 daily bias，主驱动是 DOL） | 是（仅 Venom 三窗口内） |
| `IFVG` | `ifvg.yaml` 5 步 | stop hunt + IFVG body close-through + retest | `DailyBiasOutput` | 是 |

`OSOK` 是唯一 weekly trigger entry model；其余 7 全 NEW_LTF_CANDLE_CLOSED 触发。OSOK detector 在 weekly cron tick 时运行 `detect()` 一次，产 `Setup(model_name=OSOK, state=ARMED)` + `OSOKSpecificFlags`；该 Setup 后续 `step_state` 委托给 LTF entry model 子调度（per OSOK SOP step 6） — 子调度由 trading-flow EXEC 在 OSOK impl PR 实施，本 spec 仅约定 OSOKSpecificFlags 含 `pre_planned_entry_models: list[SetupModel]` + `expected_pivot_day: str` 字段做 audit trail。

### 2.3 Method 2: `score_quality()`

```python
def score_quality(
    self,
    setup: Setup,
    snapshot: AtomSnapshot,
    bias: DailyBiasOutput | WeeklyBiasOutput,
) -> tuple[SetupQualityFlags, SpecificFlagsT]: ...
```

`SpecificFlagsT` 是 Generic Protocol param（per §2.1 / §3.4 layer 1）— 每 detector 在 declaration 时绑定（`UnicornEntryDetector` → `SpecificFlagsT = UnicornSpecificFlags`）。返回值 mandatory 含 specific flags 实例（不允许 None — v1 8 个 model 全有 specific 字段，per §1.1.1 Generic 形态约束）。

**Inputs**：

- `setup: Setup` — `detect()` 已 emit 的 ARMED 候选；本 method 在 `arm()` 之前调用，目的是把 quality 信号从 detect 内联拆出来作 single-responsibility。
- `snapshot: AtomSnapshot` — 与 detect 同 snapshot（避免 bar 漂移）。
- `bias: DailyBiasOutput | WeeklyBiasOutput` — 同 detect。

**Outputs**：`tuple[SetupQualityFlags, SpecificFlags | None]` — 通用 quality flags + 模型私有 specific flags（OSOK / TurtleSoup / Venom / IFVG / SilverBullet / ICT2022 / Unicorn / OTE 各有自己的 specific flags class，per §4）。`SpecificFlags is None` 仅当某 model 无 model-specific 字段时返回（v1 8 个 model 都有 ≥1 specific 字段，所以实际**不**返回 None — None 是为未来某 model 完全靠通用字段时保留的退化路径）。

**Pre-conditions**：

- `setup.model_name == self.MODEL`（detector 只 score 自己 model 的 setup）；不一致 → `EntryDetectorError("score_quality model mismatch")`。
- `setup.state == SetupState.ARMED`（v1 score_quality 仅在 ARMED 阶段调；后续状态 quality 不变 — 写入即 frozen）。

**Post-conditions**：

- 通用 `SetupQualityFlags.bias_aligned` 必须有 deterministic bool 值（mandatory，per `SetupQualityFlags` 既有 schema）。
- `SpecificFlags.model_name == setup.model_name`（discriminator 一致性，per §3.3 model_validator）。
- 数值字段（`overlap_size_ticks: int | None` 等）严格非负 / 严格在合理范围内（每 model specific schema 各自 validator enforce）。

**Failure semantics**：bias.confidence missing / killzone engine 未 ship / news adapter 未 ship → 对应字段返回 `None`（per Decision #21 None 语义），**不** raise。

**Idempotency**：同 setup + 同 snapshot + 同 bias → 同 quality flags（deterministic）。

**调用顺序约定**：caller（`paper-run` daemon / replay loop）在 `detect()` 之后、`arm()` 之前调 `score_quality()`，把返回值传给 `arm()` 写入 setup（per §2.4 arm 签名）。

#### 2.3.1 与 ConfluenceEngine 的边界

`score_quality()` 输出**不**是 ConfluenceEngine 的 input — confluence v0.2 不读 `Setup.quality_flags`（除 `setup.quality_flags.bias_aligned` 字段）也不读 `Setup.specific_flags`。`score_quality` 是 entry-engine 内部 quality 信号，confluence 是跨 engine deciding 信号，二者**正交**。Caller 把 `Setup.quality_flags + .specific_flags` 与 `ConfluenceScore` 同时挂在 `TradeCandidate.evidence` 上做 audit。

### 2.4 Method 3: `arm()`

```python
def arm(
    self,
    setup_draft: Setup,
    quality_flags: SetupQualityFlags,
    specific_flags: SpecificFlags | None,
) -> Setup: ...
```

**Inputs**：

- `setup_draft: Setup` — `detect()` 返回的草稿 Setup（已含 entry/SL/TP arithmetic + supporting refs + 部分 explain，但 `quality_flags` / `specific_flags` 可能是 detect 内联生成的 minimal 版本）。
- `quality_flags: SetupQualityFlags` — `score_quality()` 返回的通用 flags。
- `specific_flags: SpecificFlags | None` — `score_quality()` 返回的模型私有 flags。

**Outputs**：`Setup` — `state=ARMED` 的 frozen Setup，含完整 entry/SL/TP / refs / quality / specific / explain。该 Setup 是 caller 后续传给 `build_*_trade_candidate` builder 的 source-of-truth；后续 state machine 步进基于该 Setup `model_copy(update={...})`。

**Pre-conditions**：

- `setup_draft.state == SetupState.ARMED`（detect 返回的 setup 必须是 ARMED；arm 不允许从其他 state 调）。
- `setup_draft.model_name == self.MODEL`。
- `quality_flags.bias_aligned` 必须有 deterministic bool（mandatory）。

**Post-conditions**：

- 返回 setup `state == SetupState.ARMED`。
- 返回 setup `quality_flags == quality_flags`（参数透传）。
- 返回 setup `specific_flags == specific_flags`（参数透传）。
- 返回 setup `explain` 至少 1 条；若 `setup_draft.explain` 已含 step 解释，arm 仅补 `"Setup ARMED at {formation_ts}"` 一条结尾。

**Failure semantics**：discriminator 不一致（`specific_flags.model_name != setup_draft.model_name`） → raise `EntryDetectorError("specific_flags discriminator mismatch")`。

**Idempotency**：`arm(arm(draft, q, s), q, s)` 等于 `arm(draft, q, s)`（idempotent — explain 重复加 ARMED 串需要 caller 自己 dedup，但 arm 自己不去重；建议 caller 在 detect → score_quality → arm 单链调用，不重复 arm 同一 draft）。

**v0 → v1 兼容**：v0 `Unicorn.detect()` 内联 emit 已是 ARMED + 完整字段；v1 把 quality 拆出后，v0 detect 实施需要把 `quality_flags=` + 新增 `specific_flags=` 构造拆到 `score_quality` + `arm` 两步。这是 EXEC E1 的迁移工作（spec §8 详）。

### 2.5 Method 4: `step_state()`

```python
def step_state(
    self,
    setup: Setup,
    snapshot: AtomSnapshot,
    fill_event: ExecutionReport | None = None,
) -> Setup: ...
```

**Inputs**：

- `setup: Setup` — 当前 setup（任意 non-terminal state — `ARMED` / `TRIGGERED` / `FILLED`）。
- `snapshot: AtomSnapshot` — 当前 bar 的 atom snapshot；用于评估 LTF trigger 几何（如 ARMED→TRIGGERED 需要 LTF CISD + price tap entry zone）。
- `fill_event: ExecutionReport | None`（keyword-only optional） — 若 caller 已收到 broker / paper-sim 的 fill report，传入用于 TRIGGERED→FILLED transition；`None` 表示 caller 仅在 atom snapshot 层面推进（不会触发 FILLED）。

**Outputs**：`Setup` — 新 state（或同 state 若无 transition）的 frozen Setup。`step_state` 的 idempotent 性：若当前 snapshot/fill 不触发 transition，返回 `setup`（同实例 / 同 id / 同字段，等价于原 setup model_copy unchanged）。

**Transition rules**（per §6.2 完整 table）：

- `ARMED → TRIGGERED`：snapshot LTF candles 满足 model-specific trigger（Unicorn step 7：price tap overlap zone + LTF CISD；OTE：price tap OTE zone within FVG/OB；SilverBullet：price retest FVG within window；ICT2022：price retest FVG edge；OSOK：subordinate LTF entry model 子调度 fired；TurtleSoup：swing shift confirmed；Venom：price retest FVG/BPR；IFVG：price retest IFVG）。
- `TRIGGERED → FILLED`：`fill_event is not None and fill_event.intent_phase == "entry" and fill_event.status == "filled"`（per `contracts.md` §6.5 ExecutionReport schema）。
- `FILLED → CLOSED`：`fill_event.intent_phase == "exit" and fill_event.status == "filled"` — exit phase fill 由 `PostFillBarStepMonitor` 产生（per `contracts.md` §6.5.2）。
- 其余非法 transition → `step_state` 不改 state（idempotent return），caller 看 `setup.explain` 末条会有 "step_state no-op at {ts}" 调试串（model-specific 实施）。

**Pre-conditions**：

- `setup.model_name == self.MODEL`。
- `setup.state ∈ {ARMED, TRIGGERED, FILLED}`（TERMINAL state CLOSED / EXPIRED / INVALIDATED 调 `step_state` → raise `EntryDetectorError("step_state on terminal state")`）。

**Post-conditions**：

- 返回 setup `id == setup.id`（state machine 保留 id）。
- 返回 setup `model_name == setup.model_name`。
- 返回 setup `entry_price` / `sl_price` / `tp1_price` / `tp2_price` 不变（state machine 不重算 SL/TP — SL/TP 在 ARMED 时 frozen）。
- 返回 setup `state` 满足 transition rules（不能跳级 — `ARMED→FILLED` 直接 transition 必须先经 TRIGGERED；caller 需要在两个 step_state 调用之间分别处理）。

**Failure semantics**：

- `fill_event.candidate_id` 与 setup 关联的 `setup_decision_id` 不一致 → `EntryDetectorError("fill_event mismatch")`（每 setup 只能 consume 自己的 fill_event；router 责任）。
- 不允许的 state transition → 静默 no-op + 日志 warn，**不** raise（caller 可能在不同 bar 都调 step_state，多数是 no-op）。

**Idempotency**：同 setup + 同 snapshot + 同 fill_event → 同结果。同一 fill_event 多次调用 step_state（caller bug）→ 第一次 transition，第二次 no-op（ FILLED→FILLED 不存在 transition rule）。

### 2.6 Method 5: `attach_quality_flags()`

```python
def attach_quality_flags(
    self,
    setup: Setup,
    *,
    flags_update: dict[str, bool | int | Decimal | None] | None = None,
    specific_flags_update: dict[str, bool | int | Decimal | None] | None = None,
) -> Setup: ...
```

**Inputs**：

- `setup: Setup` — 当前 setup（任意 state）。
- `flags_update: dict | None`（keyword-only） — 通用 SetupQualityFlags 待 backfill 的字段（典型：`{"killzone": True}` — 当 time engine 后续 ship 后回填）。`None` = 不动通用 flags。
- `specific_flags_update: dict | None` — model-specific 字段 backfill。`None` = 不动 specific flags。

**Outputs**：`Setup` — 新 quality_flags / specific_flags 的 frozen Setup（`model_copy` 路径），其他字段不变。

**典型 use case**：

- `entered_at_sweet_spot`（OTE specific）— v1 `arm()` 时设 None；v1 `step_state` ARMED→TRIGGERED 时 caller 调 `attach_quality_flags(setup, specific_flags_update={"entered_at_sweet_spot": price_within_tolerance})` 回填。
- `killzone` / `news_blackout`（通用）— time_engine / news adapter 后续 ship 后由 caller 回填。
- `htf_narrative_clear` — bias_engine v0.2 升级后由 caller 用新算法重算回填（不 in-place 改，frozen Setup 用 model_copy）。

**Pre-conditions**：

- `setup.model_name == self.MODEL`。
- `flags_update` 中字段名必须在 `SetupQualityFlags` 已锁字段集合内（unknown key → raise `EntryDetectorError("unknown SetupQualityFlags key")`）。
- `specific_flags_update` 中字段名必须在 `<Model>SpecificFlags` 已锁字段集合内。

**Post-conditions**：

- 返回 setup `id == setup.id`，`state == setup.state`。
- 已存在的字段被 update 覆盖；未在 update 中的字段保留原值。
- `quality_flags.bias_aligned` 不允许通过 attach 改（per `SetupQualityFlags` mandatory + invariant — bias_aligned 在 detect 时 frozen，不 backfill）。`flags_update` 含 `"bias_aligned"` key → raise。

**Failure semantics**：unknown key / 类型不匹配 → raise `EntryDetectorError`（fail-fast，不静默吞）。

**Idempotency**：同 update dict 多次调用 → 同结果（同字段同值）。

### 2.7 Method 6: `compute_sl_tp()`

```python
def compute_sl_tp(
    self,
    *,
    direction: Direction,
    trigger_geometry: dict[str, Decimal | EntityRef],
    snapshot: AtomSnapshot,
    bias: DailyBiasOutput | WeeklyBiasOutput,
) -> tuple[Decimal, Decimal, Decimal | None, Decimal | None]: ...
```

**Inputs**：

- `direction: Direction` — `BULLISH` / `BEARISH`（NEUTRAL 在 detect 阶段已 filter，per §1.3.6）。
- `trigger_geometry: dict[str, Decimal | EntityRef]` — model-specific trigger 几何 input：
  - Unicorn: `{"overlap_low": Decimal, "overlap_high": Decimal, "breaker_ref": EntityRef, "fvg_ref": EntityRef}`
  - OTE: `{"ote_zone_ref": EntityRef, "leg_start_price": Decimal, "sweet_spot_price": Decimal}`
  - SilverBullet: `{"fvg_ref": EntityRef, "fvg_low": Decimal, "fvg_high": Decimal}`
  - ICT2022: `{"fvg_ref": EntityRef, "fvg_low": Decimal, "fvg_high": Decimal, "swing_extreme": Decimal}`
  - OSOK: `{"weekly_swing_extreme": Decimal, "ltf_entry_geometry": dict}`（LTF 子调度返回的 inner geometry）
  - TurtleSoup: `{"sweep_extreme": Decimal, "imbalance_ce": Decimal}`（aggressive 模式）or `{"ifvg_ref": EntityRef, ...}`（deferred 模式）
  - Venom: `{"window_range_high": Decimal, "window_range_low": Decimal, "fvg_low": Decimal, "fvg_high": Decimal}`
  - IFVG: `{"ifvg_ref": EntityRef, "ifvg_low": Decimal, "ifvg_high": Decimal, "stop_hunt_extreme": Decimal}`
- `snapshot: AtomSnapshot` — 用于查 opposing pool / DOL / equal_levels 等 TP 候选。
- `bias` — 用于 `bias.draw_on_liquidity_target` (TP2 候选)。

**Outputs**：`tuple[Decimal, Decimal, Decimal | None, Decimal | None]` — `(entry_price, sl_price, tp1_price, tp2_price)`。tp1 / tp2 可为 None（无对向 liquidity / 无 DOL 时，per Unicorn / OTE v0 既有 None semantic）；entry / sl 必须非 None。

**Pre-conditions**：

- `trigger_geometry` 含 model 期望的全部 key（model-specific schema 强制）；缺 key → `EntryDetectorError`。
- `direction != Direction.NEUTRAL`。

**Post-conditions**：

- BULLISH: `sl_price < entry_price`（且 `tp1_price > entry_price` if not None；`tp2_price > entry_price` if not None）。
- BEARISH: `sl_price > entry_price`（且 `tp1_price < entry_price` if not None；`tp2_price < entry_price` if not None）。
- entry / sl / tp1 / tp2 全是 `Decimal`（不是 float），quantize 到对应 instrument tick 精度（quantization 由 caller 在 `Setup` 构造时 enforce — `Setup._validate_trade_arithmetic` 既有 model_validator 不 quantize 但 enforce 序）。

**Failure semantics**：除零（risk = entry - sl = 0 — geometry 退化情形） → raise `EntryDetectorError("zero risk geometry")`，detector 必须 reject 该组合。Decimal overflow → raise。

**Idempotency**：同 input → 同 output（pure compute）。

**Per-model 算法 source-of-truth**：每 model SOP yaml `entry` / `stop_loss` / `take_profit` 段；本 spec 不复述算法（避免 spec 与 SOP yaml 漂移），仅锁 input/output 形态 + `Direction` 方向语义 + None 语义。EXEC 落 detector 实施时，每个 detector 必须在 docstring 明确引用 SOP yaml 段做 traceability。

### 2.8 Method 7: `evaluate_invalidation()`

```python
def evaluate_invalidation(
    self,
    setup: Setup,
    snapshot: AtomSnapshot,
    bias: DailyBiasOutput | WeeklyBiasOutput,
) -> InvalidationVerdict: ...
```

**Inputs**：

- `setup: Setup` — 当前 setup（state ∈ {ARMED, TRIGGERED, FILLED}；CLOSED / EXPIRED / INVALIDATED 不再调）。
- `snapshot: AtomSnapshot` — 当前 bar；用于评估几何 invalidation（overlap broken / FVG body close-through）。
- `bias` — 用于 bias-flip detection。

**Outputs**：`InvalidationVerdict` — 新 dataclass（本 spec 锁 shape）：

```python
@dataclass(frozen=True, slots=True)
class InvalidationVerdict:
    invalidated: bool                       # True = setup INVALIDATED 触发
    reasons: tuple[str, ...]                # 触发原因（"bias flipped", "overlap broken", ...）
    new_state: SetupState | None            # invalidated=True → SetupState.INVALIDATED；False → None
    next_setup: Setup | None                # invalidated=True → caller 用此 next_setup 替换；False → None
```

`InvalidationVerdict.invalidated == False` → caller 不 transition；`== True` → caller 用 `next_setup` 替换原 setup（`state=INVALIDATED` + `explain` 追加 reason）。

**Per-model invalidation rules（source-of-truth）**：

| Model | invalidation 触发条件（per SOP yaml `invalidation` 段） |
| --- | --- |
| Unicorn | (a) overlap zone 价格实体 close-through; (b) bias direction flip; (c) HTF narrative reversal |
| OTE | (a) 1.0 Fib 极值穿越（swing extreme）; (b) bias flip; (c) OTE zone 内 FVG/OB 被 mitigate 完 |
| SilverBullet | (a) FVG body close-through; (b) SB 时间窗结束仍未 trigger; (c) 反向 MSS |
| ICT2022 | (a) FVG body close-through 反向; (b) bias flip; (c) 反向 MSS |
| OSOK | (a) Weekly bias invalidated; (b) 本周已完一笔 |
| TurtleSoup | (a) 价格触及原 imbalance CE 并 rebalance（market wants to go there 信号）; (b) HTF bias / Draw 冲突 |
| Venom | (a) 窗口结束仍未 trigger; (b) FVG body close-through 反向 |
| IFVG | (a) 价格 body close 反向穿越 IFVG（翻回原 FVG 方向）; (b) 缺 stop hunt 前置 |

每个 detector 必须把对应 SOP yaml `invalidation` 段映射到 verdict reasons（reason 字符串 stable，per fixture diff 验证）。

**Pre-conditions**：

- `setup.model_name == self.MODEL`。
- `setup.state ∈ {ARMED, TRIGGERED, FILLED}`。

**Post-conditions**：

- `invalidated=True ↔ new_state == SetupState.INVALIDATED ↔ next_setup is not None`（三者全或全无；任一 None / False / True 不一致 → caller 视为 detector bug，raise）。
- `next_setup` 必须 `id == setup.id`（state machine 保 id）+ `state == INVALIDATED` + `explain` 追加 reasons。

**Failure semantics**：detector 内部异常 → caller 视为 fail-closed（保持原 setup state，记录 audit_log warn），**不** silent "无 invalidation"。

**Idempotency**：同 setup + 同 snapshot + 同 bias → 同 verdict。

**与 conflicts.md #040 的对齐**：risk reject **不** 触发 `evaluate_invalidation` → INVALIDATED（per §1.3.16 既有锁）；setup 自身的 lifecycle 由 entry_engine 治理，与 risk_engine 拒单独立。

### 2.9 Method 8: `expire_check()`

```python
def expire_check(
    self,
    setup: Setup,
    snapshot: AtomSnapshot,
) -> Setup: ...
```

**Inputs**：

- `setup: Setup` — 当前 setup（state ∈ {ARMED, TRIGGERED}）。FILLED / CLOSED / EXPIRED / INVALIDATED 不调。
- `snapshot: AtomSnapshot` — 当前 bar；用 `snapshot.snapshot_ts` 与 `setup.formation_ts` 比对 expiry。

**Outputs**：`Setup` — 若 expired → `state=EXPIRED` + `explain` 追加 expiry reason；否则 `setup` 原样（idempotent return）。

**Per-model expiry rules（source-of-truth）**：

| Model | expiry 阈值 |
| --- | --- |
| Unicorn | `entry_wait_bars=15`（per SOP yaml param） |
| OTE | `max_wait_bars_for_retracement=30`（step 3） + `max_wait_bars_for_retest`（step 5 内联，v0 默认 15） |
| SilverBullet | `max_wait_bars=10`（step 6） + 时间窗结束兜底（per SOP yaml time_windows） |
| ICT2022 | `max_wait_bars_for_retest=15`（per SOP yaml param） |
| OSOK | weekly 周期结束（典型周五收盘）兜底；周内已完一笔 → INVALIDATED 而不是 EXPIRED（语义区分） |
| TurtleSoup | `max_wait_bars_for_swing_shift=5` |
| Venom | 窗口结束（90 分钟）兜底（与 invalidation 重叠 — 实施时 expire_check 优先；invalidation 在窗口外的 FVG break 才触发） |
| IFVG | `max_wait_bars=10`（step 5） |

**Pre-conditions**：

- `setup.model_name == self.MODEL`。
- `setup.state ∈ {ARMED, TRIGGERED}`。

**Post-conditions**：

- expired → `state == SetupState.EXPIRED` + `explain` 含 "expired after N bars / window close" 串。
- 未 expired → 返回 `setup`（同实例）。

**Failure semantics**：snapshot.snapshot_ts < setup.formation_ts → raise `EntryDetectorError("snapshot precedes setup formation")`（caller 调用顺序错）。

**Idempotency**：同 input → 同 output。

**与 invalidation 区别**：expire = "等太久没动作"（无 specific reason，时间窗到点）；invalidation = "结构反向 / 几何破"（有 specific reason）。同一 setup 同 bar 同时触发 expire + invalidation 时，**优先 invalidation**（caller 协议：先调 evaluate_invalidation，再调 expire_check；若 invalidation 已 fire，跳过 expire）。

### 2.10 Method 9: `explain()`

```python
def explain(
    self,
    setup: Setup,
    *,
    verbosity: Literal["compact", "full"] = "compact",
) -> list[str]: ...
```

**Inputs**：

- `setup: Setup` — 当前 setup（任意 state）。
- `verbosity` — `"compact"` = 最小可读串（典型 5-10 行）；`"full"` = 含 model-specific 几何 / quality / specific flags 全披露（典型 15-30 行，用于 `TradeReview` post-mortem）。

**Outputs**：`list[str]` — 渲染好的 explain 串（含 setup id / model / direction / state / entry/SL/TP / supporting refs / quality flags 摘要 / specific flags 摘要 / state machine history）。

**调用场景**：

- `TradeReview` 写入（per `bounded_contexts.md` §12 Review Context）。
- structlog `event="setup.explained"` 一次性 dump。
- M1 fixture `tests/integration/test_e2e_setup_pipeline.py` diff 比对（fixture 期望 explain 串稳定 — 字符串 deterministic 是 acceptance 硬要求）。

**Pre-conditions**：

- `setup.model_name == self.MODEL`。

**Post-conditions**：

- 返回 list 至少 1 条 `"Setup {id} ({model_name}) state={state}"` 摘要行。
- compact 模式：仅含 setup core（model / direction / entry/SL/TP / state / 1 行 quality summary）。
- full 模式：compact + setup.explain 全列表 + `<Model>SpecificFlags` 全字段 + state machine timeline（"ARMED at T1 → TRIGGERED at T2 → FILLED at T3 ..."；timeline 需要 caller 在 step_state 时把每次 transition 的 explain 串 append 进 setup.explain，detector 不自动维护 timeline — 仅 render 现有 explain list）。

**Failure semantics**：setup 字段缺 / 类型异常 → fail-closed 返回 `[f"Setup {setup.id} explain unavailable due to: {e}"]`，**不** raise（explain 是 audit / log 路径，不能因 explain 异常阻塞主链路）。

**Idempotency**：同 setup → 同 list（deterministic 串）。

---

## 3. SetupQualityFlags 隔离 — W1-01 directive 物理化

### 3.1 设计源 — Decision #21 + atom_minimalism

W1-01 drift-consol §17.4（`docs/m1/contract_change_requests.md`，已 Accepted by `INN-153`）锁定：`SetupQualityFlags` 当前混入 model-specific 字段（`overlap_size_ticks` 仅 Unicorn 用、`dealing_range_clear` / `entered_at_sweet_spot` 仅 OTE 用）违反 atom_minimalism / 层级隔离。directive 是 "通用 vs specific 分两个 schema"，本 spec §3 / §4 是该 directive 在 Protocol layer 的物理化。

### 3.2 通用 `SetupQualityFlags` shape（v1）

```python
class SetupQualityFlags(BaseModel):
    """Decision #21 quality modifiers — never gate emit. v1 generic only."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    # Mandatory — every detector evaluates bias direction inline at detect time
    bias_aligned: bool

    # Time / news (None until time-engine + news-adapter ship)
    killzone: bool | None = None
    news_blackout: bool | None = None

    # Bias / narrative
    htf_narrative_clear: bool | None = None  # daily_bias.confidence >= threshold

    # Liquidity proximity (generic — set by detector via DOL distance heuristic;
    # consumed by ConfluenceEngine v0.2 timing_context + key_level_proximity)
    near_dol: bool | None = None
```

**字段语义锁**：

- `bias_aligned: bool`（mandatory，per `SetupQualityFlags` v0 既有 + v1 不变）— 每个 detector 在 detect 阶段根据 `setup.direction == bias.directional_bias` 算出。
- `killzone: bool | None` — None 表示 time_engine 未 ship；ship 后 caller 通过 `attach_quality_flags` 回填。
- `news_blackout: bool | None` — None 表示 news adapter 未 ship；ship 后 caller 回填。
- `htf_narrative_clear: bool | None` — `bias.confidence >= per-model threshold` 判定（每个 detector 自己读 SOP yaml `min_bias_confidence` 阈值，典型 0.6）；None 表示 bias.confidence missing。
- `near_dol: bool | None` — `abs(bias.draw_on_liquidity_target - setup.entry_price) <= heuristic_threshold`；None 表示 DOL 未设。

**v0 → v1 删除字段**（移到 `<Model>SpecificFlags`）：

- `dealing_range_clear: bool | None` → `OTESpecificFlags.dealing_range_clear`
- `entered_at_sweet_spot: bool | None` → `OTESpecificFlags.entered_at_sweet_spot`
- `overlap_size_ticks: int | None` → `UnicornSpecificFlags.overlap_size_ticks`

迁移 EXEC 由 trading-flow E1 follow-up issue 实施，本 spec 不动 src。

### 3.3 `Setup.specific_flags` 字段 — discriminated union shape

```python
SpecificFlags = Annotated[
    Union[
        UnicornSpecificFlags,
        OTESpecificFlags,
        SilverBulletSpecificFlags,
        ICT2022SpecificFlags,
        OSOKSpecificFlags,
        TurtleSoupSpecificFlags,
        VenomSpecificFlags,
        IFVGSpecificFlags,
    ],
    Field(discriminator="model_name"),
]


class Setup(BaseModel):
    """v1 Setup — adds specific_flags discriminated union."""

    model_config = ConfigDict(frozen=True, validate_assignment=True)

    # ... existing fields (id / model_name / symbol / timeframe / direction
    # / formation_ts / entry_price / sl_price / tp1_price / tp2_price / state
    # / supporting_atom_refs / quality_flags / explain) — unchanged ...

    specific_flags: SpecificFlags | None = None  # v1 new, per CCR-0012

    @model_validator(mode="after")
    def _validate_specific_flags_discriminator(self) -> Setup:
        if self.specific_flags is None:
            return self
        if self.specific_flags.model_name != self.model_name:
            raise ValueError(
                f"Setup.specific_flags.model_name {self.specific_flags.model_name} "
                f"!= Setup.model_name {self.model_name}"
            )
        return self
```

**字段加入需要 CCR-0012**（spec §9.2）— `Setup` 是 contract-adjacent entity（虽然不直接进 `contracts.md` §6.x，但被 `TradeCandidate.evidence` / `SetupDecision.evidence` 间接消费 + 是 v0 → M1 legacy projection adapter 的 source；扩字段需要 CCR 形式锁）。

`specific_flags: SpecificFlags | None = None` 默认 None — 向后兼容（v0 测试 fixture 不构 specific_flags 仍可用）。每个 detector 在 `detect` / `arm` 时**必须**构造对应 specific_flags（v0 的 8 个 model 全有 ≥1 specific 字段，per §4），所以 None 仅出现在 fixture / 测试场景。

### 3.4 Enforcement mechanism — 三层 enforce 显式化（响应 PM 协调依赖 2026-05-07）

PM (Main Session Claude) 在 issue 评论 (2026-05-07 07:40 CST) 询问：W1-01 drift-consol §17.4 isolation directive 在 `EntryModelProtocol` 中具体用 **typed Generic** 还是 **dict + validator** 来 enforce。本 spec 锁的答案是 **三层叠加 enforce**（不是二选一），每层覆盖不同失效模式，缺一不可：

#### Layer 1 — typed Generic Protocol[`SpecificFlagsT`]（编译期 / 类型检查器层）

`EntryModelProtocol[SpecificFlagsT]` 通过 `TypeVar SpecificFlagsT bound=BaseModel` 参数化（per §2.1）。每个 detector class 在 declaration 时绑定 Generic 参数：

```python
SpecificFlagsT = TypeVar("SpecificFlagsT", bound=BaseModel, covariant=True)


class UnicornEntryDetector:  # Implements EntryModelProtocol[UnicornSpecificFlags]
    MODEL: ClassVar[SetupModel] = SetupModel.UNICORN

    def score_quality(self, ...) -> tuple[SetupQualityFlags, UnicornSpecificFlags]: ...
    def arm(self, ..., specific_flags: UnicornSpecificFlags) -> Setup: ...
    # ...


class OTEEntryDetector:  # Implements EntryModelProtocol[OTESpecificFlags]
    MODEL: ClassVar[SetupModel] = SetupModel.OTE

    def score_quality(self, ...) -> tuple[SetupQualityFlags, OTESpecificFlags]: ...
    # ...
```

**Layer 1 enforce 的失效模式**：

- detector 实施时不慎返回错 model 的 specific_flags（如 `UnicornEntryDetector.score_quality` 写成 `return (..., OTESpecificFlags(...))`）→ mypy strict / Pyright 编译错。
- caller 误把不匹配的 specific_flags 传给 detector arm（如 `unicorn_detector.arm(draft, q, OTESpecificFlags(...))`）→ 编译错。
- 静态保证 detector 内**没有**机会写出 cross-model leakage（Unicorn detector 物理上构造不出 `OTESpecificFlags` 因为返回类型 mismatch）。

**Layer 1 不能覆盖**：

- runtime 反序列化路径（PG row → Setup 实例化时绕过 Generic 类型）。
- 通过 `Setup(specific_flags=any_basemodel_instance)` 直接构造（Pydantic v2 不强制 instance 类型 match Annotated discriminator unless model_validator 介入）。
- caller 已被 erased 的对象（`detectors: dict[str, EntryModelProtocol[SpecificFlags]]` 中 union 退化）。

→ 故需要 Layer 2 + Layer 3。

#### Layer 2 — Pydantic v2 discriminated union（序列化 / 反序列化层）

`Setup.specific_flags` 字段类型是 Pydantic v2 discriminated union，discriminator 字段 `model_name: Literal[SetupModel.X]`：

```python
SpecificFlags = Annotated[
    Union[
        UnicornSpecificFlags,    # model_name: Literal[SetupModel.UNICORN]
        OTESpecificFlags,        # model_name: Literal[SetupModel.OTE]
        SilverBulletSpecificFlags,
        ICT2022SpecificFlags,
        OSOKSpecificFlags,
        TurtleSoupSpecificFlags,
        VenomSpecificFlags,
        IFVGSpecificFlags,
    ],
    Field(discriminator="model_name"),
]
```

每个 `<Model>SpecificFlags` 强制含 `model_name: Literal[SetupModel.X] = SetupModel.X` discriminator field（per §4 各 schema）。

**Layer 2 enforce 的失效模式**：

- JSON / dict 反序列化进 `Setup`：Pydantic 根据 `specific_flags.model_name` discriminator 路由到正确 sub-class — 错值 → ValidationError（"Input tag '<unknown>' not in known tags"）。
- `Setup(specific_flags={"model_name": "UNICORN", "overlap_size_ticks": 8})` 自动 deserialize 到 `UnicornSpecificFlags`，无歧义。
- `Setup.model_dump()` / `model_dump_json()` 输出 含 `model_name` 字段保证回程反序列化可识别。
- 跨进程序列化（fixture / replay / PG audit_log）保留 discriminator → 不同进程反序列化得到同 instance type。

**Layer 2 不能覆盖**：

- discriminator 与 `Setup.model_name` 的**一致性**：Pydantic discriminated union 只校验 sub-class 存在性，不校验跨字段一致 — 即 `Setup(model_name=SetupModel.UNICORN, specific_flags=OTESpecificFlags(model_name=SetupModel.OTE))` 在 Layer 2 是合法的（OTESpecificFlags 是 union 成员之一），但语义错误。
- detector 直接构造 Setup 时跳过 Layer 1 类型检查（如使用 `cast` 或 `Any`）。

→ 故需要 Layer 3。

#### Layer 3 — `Setup` model_validator（运行期 fail-closed 层）

`Setup` Pydantic v2 model 在 `mode="after"` model_validator 中校验 cross-field discriminator 一致性：

```python
class Setup(BaseModel):
    model_config = ConfigDict(frozen=True, validate_assignment=True)

    model_name: SetupModel
    specific_flags: SpecificFlags | None = None
    # ... other fields ...

    @model_validator(mode="after")
    def _validate_specific_flags_discriminator(self) -> Setup:
        if self.specific_flags is None:
            return self
        if self.specific_flags.model_name != self.model_name:
            raise ValueError(
                f"Setup.specific_flags.model_name {self.specific_flags.model_name} "
                f"!= Setup.model_name {self.model_name} — discriminator mismatch"
            )
        return self
```

**Layer 3 enforce 的失效模式**：

- `Setup(model_name=UNICORN, specific_flags=OTESpecificFlags(...))` → `_validate_specific_flags_discriminator` raise ValueError（fail-closed —  Setup 构造不出来）。
- `Setup.model_copy(update={"model_name": OTE})` 保留 UnicornSpecificFlags → `validate_assignment=True` 触发 model_validator 重跑 → raise。
- 任何运行期路径（detect / arm / step_state model_copy / 反序列化）只要尝试构造 inconsistent Setup 都被 reject。
- `specific_flags=None` 是合法逃生口（v0 fixture 兼容路径）— v1 detector 全部不允许 emit None specific_flags（per Layer 1 Generic 强制返回类型；None 仅在 fixture / 测试场景出现）。

**Layer 3 不能覆盖**：

- 既存 frozen Setup 实例的字段后期被绕过 `model_copy` 直接 mutate（Python 不能完全阻止，但 `frozen=True` 在 Pydantic v2 下 raise on `__setattr__`）。

#### 三层 enforce 矩阵 — 失效模式 vs 覆盖层

| 失效模式 | Layer 1 (Generic) | Layer 2 (discriminated union) | Layer 3 (model_validator) |
| --- | --- | --- | --- |
| detector 内联 cross-model leak (`return OTESpecificFlags from Unicorn`) | ✅ 编译错 | ✅ 反序列化错 | ✅ 运行期 raise |
| caller 误传 cross-model flags (`unicorn.arm(..., OTESpecificFlags(...))`) | ✅ 编译错 | — | ✅ 运行期 raise (Setup 构造时) |
| JSON / dict 反序列化未知 discriminator 值 | — | ✅ ValidationError | — |
| `Setup(model_name=UNICORN, specific_flags=OTESpecificFlags(model_name=OTE))` 直接构造 | — | — (Layer 2 union 合法) | ✅ raise discriminator mismatch |
| `Setup.model_copy(update={"model_name": OTE})` 单字段改 | — | — | ✅ validate_assignment + model_validator raise |
| Mypy 关闭 / `cast(Any, ...)` 绕过 layer 1 | — | ✅ 反序列化兜底 (discriminator) | ✅ 构造期兜底 |
| 反序列化绕过 Layer 2（如手工 dict 构造）| — | — | ✅ Layer 3 兜底 |

**结论**：W1-01 §17.4 directive 在 EntryModelProtocol v1 用 `typed Generic + Pydantic discriminated union + model_validator` **三层叠加** enforce。Layer 1 给开发者编译期反馈；Layer 2 给跨进程序列化保证；Layer 3 给运行期 fail-closed 兜底。任一单层失效不破 isolation；三层全失效才会让 cross-model leakage 进入 frozen Setup ledger — 概率工程上等于 0。

#### 不选纯 typed Generic 的理由

若仅用 Generic（不做 discriminated union + validator）：

- Pydantic v2 反序列化 `Setup` from JSON 时，`specific_flags: F` 中的 `F` 是 erased TypeVar — Pydantic 不知道往哪个 sub-class deser。需要 fallback 到 `dict[str, Any]` + caller 自己 cast，与 W1-01 directive "schema 隔离" 精神冲突。
- runtime_checkable Protocol 不校验 Generic 参数（per Python 标准）— `isinstance(obj, EntryModelProtocol)` 不 reject `EntryModelProtocol[OTESpecificFlags]` 的 detector 被传给只接 `EntryModelProtocol[UnicornSpecificFlags]` 的 caller。
- 跨进程 audit_log / fixture 无法稳定回程反序列化（无 discriminator）。

#### 不选纯 dict + validator 的理由

若仅用 `specific_flags: dict[str, Any]` + 运行期 validator：

- 每 detector 实施都要写 `assert "overlap_size_ticks" in d` / `if d.get("model_name") != "UNICORN": raise` 等手工校验，重复 + 易漂移。
- mypy strict 对 dict[str, Any] 完全放行，无编译期反馈 — Generic 给的 "Unicorn detector 写不出 OTE specific_flags" 静态保证丢失。
- 字段名 typo / 类型不一致 / extra 字段全靠运行期 catch，Decision #21 None 语义、frozen 不变量、`extra="forbid"` 都失锚。
- IDE 对 specific_flags 字段无 autocomplete — DX 退化到 v0 之前。

#### 与 W1-01 directive 的精神对齐核对

W1-01 §17.4 directive 锁了三件事：

1. 通用 SetupQualityFlags 不混 model-specific 字段 → ✅ spec §3.2 落实（仅保留 5 通用字段）。
2. Model-specific 字段移入 `<Model>SpecificFlags` 子结构 → ✅ spec §4 落实（8 个 schema 从 SOP yaml traceable）。
3. Setup / TradeCandidate.evidence 含 `quality: SetupQualityFlags + <model>_flags: <Model>SpecificFlags` → ✅ spec §3.3 / §3.4 落实（`Setup.specific_flags` 字段 + 三层 enforce）。

**无 directive 与 EntryModelProtocol 设计冲突** — §3.4 仅澄清 *如何* enforce 而非 *是否* enforce；directive 已 Accepted by `INN-153`，本 spec 是该 directive 在 Protocol layer 的物理化，不需要新 CCR。CCR-0011 / CCR-0012 内容保持 v1 锁定不动。

---

## 4. 8 个 `<Model>SpecificFlags` schema

每个 schema：

- `BaseModel + ConfigDict(extra="forbid", frozen=True)`
- 含 `model_name: Literal[SetupModel.X]` discriminator 字段（Pydantic v2 discriminated union pattern）
- 字段集合从对应 SOP yaml `parameters` / `detection_sequence` / `quality` 段推导

### 4.1 UnicornSpecificFlags

```python
class UnicornSpecificFlags(BaseModel):
    """Unicorn-specific quality flags. Source: knowledge/sops/entry/unicorn.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.UNICORN] = SetupModel.UNICORN

    # Geometry — overlap zone size (per unicorn.yaml step 6 + min_overlap_ticks param)
    overlap_size_ticks: int | None = None  # >=0; None when computation unavailable

    # Pre-formation event confluence (per unicorn.py v0 _had_recent_* helpers)
    had_recent_sweep: bool | None = None         # CLASSIFIED LiquiditySweep with had_reversal=True in lookback
    had_recent_mss: bool | None = None           # MSS event in matching direction in lookback
    had_recent_displacement: bool | None = None  # Displacement in matching direction in lookback

    # Breaker confirmation (pass-through of BreakerBlock.mss_confirmed)
    breaker_mss_confirmed: bool | None = None
```

字段映射 source ref：`unicorn.py:243-254` v0 既有 quality_flags 写入点 → v1 拆出来。

### 4.2 OTESpecificFlags

```python
class OTESpecificFlags(BaseModel):
    """OTE-specific quality flags. Source: knowledge/sops/entry/ote.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.OTE] = SetupModel.OTE

    # Dealing range presence (per ote.yaml step 1 + OTE concept)
    dealing_range_clear: bool | None = None  # True when active OTEZone exists (= swing-leg pair)

    # Sweet spot tap (backfilled at TRIGGERED transition; None at ARMED emit)
    entered_at_sweet_spot: bool | None = None

    # Pre-leg event confluence (per ote.py v0 _had_recent_* helpers)
    had_recent_mss: bool | None = None    # post-leg same-direction MSS (step 2 displacement-shift)
    had_recent_sweep: bool | None = None  # pre-leg opposite-direction sweep with had_reversal=True

    # OTE zone size (per ote.yaml ote_bounds locked [0.62, 0.79])
    ote_zone_size_ticks: int | None = None

    # Confluence atom kind (per ote.yaml step 4 — "fvg" or "ob")
    confluence_kind: Literal["fvg", "ob"] | None = None
```

字段映射 source ref：`ote.py:260-272` v0 既有 quality_flags 写入点 + ote_zone_size_ticks（v0 写 `overlap_size_ticks`，v1 重命名以避免 Unicorn 复用同名字段语义混淆）。

### 4.3 SilverBulletSpecificFlags

```python
class SilverBulletSpecificFlags(BaseModel):
    """SB-specific quality flags. Source: knowledge/sops/entry/silver_bullet.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.SILVER_BULLET] = SetupModel.SILVER_BULLET

    # SB time-window provenance (per silver_bullet.yaml time_windows; locked 3 windows)
    sb_window: Literal["London_SB", "NY_AM_SB", "NY_PM_SB"]  # mandatory — emit gate

    # SB 4 elements (per Advanced Ch 6: time + liquidity + FVG + minimum framework)
    had_liquidity_sweep_in_window: bool | None = None
    had_displacement_after_sweep: bool | None = None
    fvg_from_displacement_present: bool | None = None
    minimum_framework_satisfied: bool | None = None  # displacement + PD reaction + bias continuation + FVG complete

    # Distance-to-DOL feasibility (per SOP step 5 minimum threshold)
    distance_to_dol_meets_min_threshold: bool | None = None  # Index>=10pt OR FX>=15pip

    # Daily bias presence (per Advanced Ch 6 rare claim — SB doesn't strictly require daily bias)
    has_daily_bias: bool | None = None  # True = bias provided; None = bias unset; False = bias NEUTRAL
```

`sb_window` 是 `Literal` mandatory（不是 `| None`）— 每个 SB setup 必须挂在某窗口；emit 阶段窗口外 detect 直接 `return []`。

### 4.4 ICT2022SpecificFlags

```python
class ICT2022SpecificFlags(BaseModel):
    """ICT 2022-specific quality flags. Source: knowledge/sops/entry/ict_2022.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.ICT_2022] = SetupModel.ICT_2022

    # Core 4-step sequence (per ict_2022.yaml `sequence_required` locked param)
    had_liquidity_sweep: bool                  # mandatory step 1 — gate enforced in detect
    had_mss_displacement: bool                 # mandatory step 2
    fvg_in_displacement_present: bool          # mandatory step 3
    fvg_in_pd_zone: bool                       # mandatory step 4 — bearish→Premium / bullish→Discount

    # Time validation (step 5)
    in_killzone: bool | None = None
    in_macro_window: bool | None = None

    # Entry geometry (step 6 — entry at FVG edge, not CE; per 5EM p7)
    entered_at_fvg_edge: bool | None = None    # backfilled at TRIGGERED

    # Session bias presence (per SOP precondition)
    session_bias_confirmed: bool | None = None
```

4 step 序列 `had_liquidity_sweep` / `had_mss_displacement` / `fvg_in_displacement_present` / `fvg_in_pd_zone` 是 mandatory bool（不带 None）— per SOP `sequence_required: locked: true` 表达 "四步缺一不可"。Detect 时必须满足全 True 才能 emit，本 spec 把 mandatory 性显式化在 schema。

### 4.5 OSOKSpecificFlags

```python
class OSOKSpecificFlags(BaseModel):
    """OSOK-specific quality flags. Source: knowledge/sops/entry/osok.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.OSOK] = SetupModel.OSOK

    # Weekly anchor (per osok.yaml trigger.frequency: weekly)
    weekly_anchor_ts: datetime  # Sun 20:00 NY ET — mandatory

    # 13-step program audit trail (per osok.yaml decision_steps)
    weekly_dol_identified: bool | None = None
    htf_pda_clusters_scanned: bool | None = None
    pivot_day_planned: Literal["Tuesday", "Wednesday", "Thursday", None] | None = None  # step 3 LLM
    bias_strength_confirmed: bool | None = None  # step 4

    # LTF entry model selection (step 6 — code primary)
    pre_planned_entry_models: tuple[Literal[SetupModel.UNICORN, SetupModel.OTE, SetupModel.ICT_2022], ...] = ()

    # Weekly target geometry (per osok.yaml weekly_target_ticks 50-75)
    weekly_target_ticks_min: int | None = None
    weekly_target_ticks_max: int | None = None

    # 1 trade per week enforcement (per osok.yaml max_trades_per_week locked: 1)
    week_already_traded: bool | None = None  # True → invalidate (week done)
```

`pre_planned_entry_models` 是 OSOK 子调度的关键审计字段：本周 OSOK 计划走 Unicorn / OTE / ICT2022 中哪几个 LTF entry model。Step 6 从该 set 中按当 pivot day 实际几何选 1 个；本 spec 不锁 LTF 选择算法（由 OSOK detector impl 负责）。

### 4.6 TurtleSoupSpecificFlags

```python
class TurtleSoupSpecificFlags(BaseModel):
    """TS-specific quality flags. Source: knowledge/sops/entry/turtle_soup.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.TURTLE_SOUP] = SetupModel.TURTLE_SOUP

    # Entry mode (per turtle_soup.yaml entry_mode_default: deferred)
    entry_mode: Literal["aggressive", "deferred"]  # mandatory — chosen at detect

    # Step 1: partially-rebalanced imbalance (per SOP step 1 + critical: true)
    imbalance_partially_rebalanced: bool  # mandatory — gate enforced in detect
    imbalance_ce_not_yet_hit: bool  # mandatory step 2 — "未到 CE 是核心信号"

    # Step 2: stop raid at meaningful level
    sweep_at_meaningful_level: bool | None = None  # PDH/PDL/EQH-EQL/Session H-L
    sweep_level_kind: Literal["PDH", "PDL", "EQH", "EQL", "session_high", "session_low"] | None = None

    # Step 3: swing shift confirmation
    had_displacement_after_sweep: bool | None = None
    had_short_term_structure_shift: bool | None = None  # MSS 或 CISD

    # HTF bias / Draw conflict (invalidation source)
    htf_draw_aligned: bool | None = None
```

`entry_mode` mandatory 是因为 TS SOP 定义两档入场（aggressive / deferred），detect 阶段必须选定且贯穿 lifecycle。`imbalance_partially_rebalanced` + `imbalance_ce_not_yet_hit` 是 mandatory bool — per SOP step 2 critical: true。

### 4.7 VenomSpecificFlags

```python
class VenomSpecificFlags(BaseModel):
    """Venom-specific quality flags. Source: knowledge/sops/entry/venom.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.VENOM] = SetupModel.VENOM

    # Window provenance (per venom.yaml time_windows; primary = main_pre_ny 08:00-09:30)
    venom_window: Literal["pre_london", "main_pre_ny", "pre_lunch"]  # mandatory

    # Step 1: window range marked
    window_range_high: Decimal  # mandatory — window high captured at window open
    window_range_low: Decimal   # mandatory — window low captured at window open

    # Step 3: sweep within window
    had_window_sweep: bool | None = None
    sweep_side: Literal["high", "low"] | None = None  # which side was swept

    # Step 4: FVG + BPR formation (per SOP critical: true)
    fvg_from_displacement_present: bool | None = None
    bpr_overlap_present: bool | None = None  # MVP: BPR replaced by FVG overlap heuristic

    # Step 5: MSS confirmation
    mss_5_step_completed: bool | None = None
```

`window_range_high` / `_low` 是 Decimal mandatory — 这是 Venom detect 几何的根（SL placement 锚），必须在 ARMED 时 frozen。

### 4.8 IFVGSpecificFlags

```python
class IFVGSpecificFlags(BaseModel):
    """IFVG-specific quality flags. Source: knowledge/sops/entry/ifvg.yaml."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    model_name: Literal[SetupModel.IFVG] = SetupModel.IFVG

    # 4 elements (Ch 24): Stop Hunt + Diversion + Time + Targets

    # Step 1: Stop hunt precondition (per ifvg.yaml require_stop_hunt: locked: true)
    had_stop_hunt: bool                          # mandatory — gate enforced in detect
    stop_hunt_level_kind: Literal["PDH", "PDL", "range_high", "range_low", "session_high", "session_low"] | None = None

    # Step 2: Diversion (IFVG body close-through)
    body_close_through_confirmed: bool           # mandatory — per ifvg.yaml require_body_close_through: locked: true (wick 不算)
    ifvg_aligned_with_htf_bias: bool | None = None

    # Step 3: Time validation
    in_killzone: bool | None = None
    in_macro_window: bool | None = None

    # Entry mode (per SOP entry_mode_default: edge_entry)
    entry_mode: Literal["ce_entry", "edge_entry"]  # mandatory

    # Targets (liquidity-based, not RR-based per Ch 24)
    nearest_reqls_target: Decimal | None = None
    prior_session_extreme_target: Decimal | None = None
```

`had_stop_hunt` + `body_close_through_confirmed` 是 mandatory bool — per SOP locked 参数，detect 必须 enforce 全 True 才 emit。

---

## 5. SetupModel enum 扩 2 → 8

### 5.1 当前状态

`src/ict_trader/core/setup.py:8-15`：

```python
class SetupModel(StrEnum):
    UNICORN = "UNICORN"
    OTE = "OTE"
```

### 5.2 v1 期望状态

```python
class SetupModel(StrEnum):
    UNICORN = "UNICORN"
    OTE = "OTE"
    SILVER_BULLET = "SILVER_BULLET"
    ICT_2022 = "ICT_2022"
    OSOK = "OSOK"
    TURTLE_SOUP = "TURTLE_SOUP"
    VENOM = "VENOM"
    IFVG = "IFVG"
```

每个值与 SOP yaml `id` 严格对齐（去掉 `_SOP` / `_ENTRY_SOP` / `_MODEL_SOP` 后缀，全大写 + 下划线）：

| Enum value | SOP yaml id |
| --- | --- |
| `UNICORN` | `UNICORN_ENTRY_SOP` |
| `OTE` | `OTE_ENTRY_SOP` |
| `SILVER_BULLET` | `SILVER_BULLET_SOP` |
| `ICT_2022` | `ICT_2022_ENTRY_SOP` |
| `OSOK` | `OSOK_ENTRY_SOP` |
| `TURTLE_SOUP` | `TURTLE_SOUP_ENTRY_SOP` |
| `VENOM` | `VENOM_MODEL_SOP` |
| `IFVG` | `IFVG_ENTRY_SOP` |

### 5.3 影响 — `contracts.md` §6.1 SetupDecision.setup_model 字段类型变更

`contracts.md` §6.1 当前：

```text
SetupDecision
  ...
  setup_model: "UNICORN" | "OTE"
  ...
```

v1 期望：

```text
SetupDecision
  ...
  setup_model: "UNICORN" | "OTE" | "SILVER_BULLET" | "ICT_2022" | "OSOK" | "TURTLE_SOUP" | "VENOM" | "IFVG"
  ...
```

向后兼容（既存 `UNICORN` / `OTE` 值不动）；新值 detect 实施落地之前不会有 `SetupDecision.setup_model in {SILVER_BULLET, ...}` 真实写入，所以 v1 enum 扩展本身不破坏任何既存数据 / 测试 / fixture（fail-closed — 没人 emit 新值）。

CCR-0011 锁定本变更，spec §9.1 详。

---

## 6. Setup state machine v1 lifecycle

### 6.1 完整状态图

```text
                      detect()
                          ▼
                       ┌─────┐
                       │ ARMED │ ← arm() 完成
                       └──┬──┘
                          │
              step_state()│evaluate_invalidation() 或 expire_check()
              (LTF trigger│ (bias-flip / overlap-broken /
              fired)      │  entry_wait_bars elapsed)
                          ▼               ▼
                  ┌────────────┐    ┌────────────┐
                  │ TRIGGERED  │    │ EXPIRED /  │
                  └────┬───────┘    │ INVALIDATED│
                       │            └────────────┘
              step_state()(fill_event entry filled)
                       ▼
                  ┌──────────┐
                  │  FILLED  │
                  └────┬─────┘
                       │
              step_state()(fill_event exit filled)
                       ▼
                  ┌──────────┐
                  │  CLOSED  │
                  └──────────┘
```

### 6.2 Transition table

| From | To | Trigger method | Trigger condition | Caller responsibility |
| --- | --- | --- | --- | --- |
| (none) | `ARMED` | `detect()` + `arm()` | geometric / temporal precondition satisfied | caller调度 detect → score_quality → arm |
| `ARMED` | `TRIGGERED` | `step_state()` | model-specific LTF trigger fired (per §2.5 transition rules) | caller 在 LTF candle close 后调 step_state |
| `ARMED` | `EXPIRED` | `expire_check()` | `entry_wait_bars` elapsed without trigger | caller 每根 bar 调 expire_check（在 evaluate_invalidation 之后） |
| `ARMED` | `INVALIDATED` | `evaluate_invalidation()` | bias flipped / overlap broken / etc. | caller 每根 bar 调 evaluate_invalidation 第一 |
| `TRIGGERED` | `FILLED` | `step_state(fill_event=...)` | entry-phase fill ExecutionReport | caller 收到 broker / paper-sim entry fill → 调 step_state |
| `TRIGGERED` | `INVALIDATED` | `evaluate_invalidation()` | post-trigger bias flip / structural reversal | caller 每根 bar 调 evaluate_invalidation |
| `TRIGGERED` | `EXPIRED` | `expire_check()` | trigger 不 fill 超阈值（典型 `max_wait_after_trigger=5` bars，per model） | caller 每根 bar 调 expire_check |
| `FILLED` | `CLOSED` | `step_state(fill_event=...)` | exit-phase fill ExecutionReport (SL/TP/EOD/DeadMan) | caller 收到 exit fill → 调 step_state |
| Terminal (`CLOSED` / `EXPIRED` / `INVALIDATED`) | — | — | — | caller 不再调 step_state / evaluate_invalidation / expire_check（terminal state 调 → raise） |

### 6.3 Caller 调用顺序协议（每根 closed bar）

```text
for setup in active_setups:
    # 1. 评估 invalidation 第一（最高优先级 — 反向结构必须先决断）
    verdict = detector.evaluate_invalidation(setup, snapshot, bias)
    if verdict.invalidated:
        setup = verdict.next_setup  # state=INVALIDATED
        # terminal — 跳出 loop，不再处理本 setup
        continue

    # 2. 评估 expire 第二（无 invalidation → 看时间）
    setup_after_expire = detector.expire_check(setup, snapshot)
    if setup_after_expire.state == SetupState.EXPIRED:
        setup = setup_after_expire
        continue

    # 3. step_state 第三（atom snapshot 推进 + fill_event 推进）
    setup = detector.step_state(setup, snapshot, fill_event=pending_fill_for(setup))

    # 4. quality_flag backfill（time / news 等后续 ship 字段）
    setup = detector.attach_quality_flags(setup, flags_update={"killzone": current_in_killzone()})

# 同 bar 内新 detect
new_setups = detector.detect(snapshot, bias, plan=plan)
for draft in new_setups:
    quality, specific = detector.score_quality(draft, snapshot, bias)
    setup = detector.arm(draft, quality, specific)
    active_setups.append(setup)
```

调用顺序锁：`evaluate_invalidation` → `expire_check` → `step_state` → `attach_quality_flags`（bar 内每个 active setup）+ `detect` → `score_quality` → `arm`（bar 内新 setup）。理由：

- invalidation 必须最高优先级（structural reversal 比时间窗到点更紧迫）。
- expire 比 step_state 早（避免 expired setup 还能被 spurious trigger 推进到 TRIGGERED）。
- attach_quality_flags 最后（quality backfill 只对 still-active state 有意义）。
- `detect` 与 active setups 并行不冲突（`detect` 产新 setup，与 active setups 互不干扰；caller 自己 dedup if same direction + 同 atom 已有 active setup）。

---

## 7. 集成点 / 调用方约定

### 7.1 detector class 命名约定

```text
src/ict_trader/entry_engine/
├── base.py                     # EntryModelProtocol + AtomSnapshot + EntryDetectorError + InvalidationVerdict
├── models.py                   # Setup + SetupQualityFlags + SetupState + TradeCandidate + SpecificFlags union
├── unicorn.py                  # UnicornEntryDetector + UnicornSpecificFlags + UnicornEntryConfig
├── ote.py                      # OTEEntryDetector + OTESpecificFlags + OTEEntryConfig
├── silver_bullet.py            # SilverBulletEntryDetector + SilverBulletSpecificFlags + ...
├── ict_2022.py                 # ICT2022EntryDetector + ICT2022SpecificFlags + ...
├── osok.py                     # OSOKEntryDetector + OSOKSpecificFlags + ...
├── turtle_soup.py              # TurtleSoupEntryDetector + TurtleSoupSpecificFlags + ...
├── venom.py                    # VenomEntryDetector + VenomSpecificFlags + ...
├── ifvg.py                     # IFVGEntryDetector + IFVGSpecificFlags + ...
└── candidates.py               # build_*_trade_candidate (1:1 projection per model)
```

每个 detector module 自包含：detector class + specific_flags class + config dataclass。`models.py` 含通用 schema（Setup / SetupQualityFlags / SetupState / SpecificFlags discriminated union 类型别名）。

### 7.2 caller 调用顺序（`paper-run` daemon / replay loop / setup_engine v1）

per §6.3。

### 7.3 与 ConfluenceEngine 的边界

- ConfluenceEngine 在 builder 之前调（`ConfluenceEngine.score(setup, decision, snapshot, narrative, daily_bias) → ConfluenceScore`，per `confluence_layer_contract.md` v0.2 §3.2）。
- ConfluenceEngine 读 `Setup.quality_flags.bias_aligned`（per v0.2 §1.1.8 atom evidence 输入治理）；**不**读 `Setup.specific_flags`（v1 不读）。
- `Setup.specific_flags` 在 v1 由 `TradeReview` 写入路径消费（review 阶段渲染 audit trail），不进 confluence subscore。
- caller 顺序：`detect → score_quality → arm` → builder 投影 → ConfluenceEngine → `TradeCandidate.confluence_score` 写入 → risk_engine。

### 7.4 与 RiskEngine 的边界

- RiskEngine 在 candidate 投影之后调（`RiskEngine.evaluate(candidate, snapshot, account_state, current_open_positions) → RiskDecision`，per `risk_layer_contract.md` v1 §10）。
- RiskEngine **不**读 `Setup` / `SetupQualityFlags` / `SpecificFlags` — 它只读 `TradeCandidate`（per `risk_layer_contract.md` v1 §1.3.9 不变量 "No detector / engine private structure"）。
- `Setup` 字段的 quality 信号若 risk 需要消费，必须先经 `TradeCandidate.evidence` 投影（已锁 — `evidence: list[EntityRef]` 既存）。
- risk reject **不**回写 `Setup.state=INVALIDATED`（per `conflicts.md` #040 + `risk_layer_contract.md` v1 §1.3.7）。

### 7.5 与 setup_engine 的边界

- `setup_engine` 写 `SetupDecision`（per `bounded_contexts.md` §9 Setup Context）— Setup 与 SetupDecision 是 1:1 关联（`setup_decision_id`）。
- v1 entry_engine **不**改 `SetupDecision.status`（per §1.3.1 不变量）— SetupDecision lifecycle 由 setup_engine 自己治理；entry_engine 的 Setup state machine 与 SetupDecision status 平行：
  - `SetupDecision.status="confirmed"` ⇄ Setup `state ∈ {ARMED, TRIGGERED, FILLED, CLOSED}`
  - `SetupDecision.status="invalidated"` ⇄ Setup `state == INVALIDATED`
  - `SetupDecision.status="expired"` ⇄ Setup `state == EXPIRED`
  - 同步由 caller（setup_engine v1 主循环）维护，本 spec 不双向 wire。

---

## 8. Migration plan — Unicorn / OTE v0 → Protocol v1

### 8.1 EXEC owner / 拆分（trading-flow EXEC E1 + E2）

本 spec accepted + CCR-0011 / CCR-0012 accepted 后，Main Session Claude 创建 INN-EXEC：

- **E1：Setup contract 扩 + SetupQualityFlags 通用化 + Unicorn / OTE detector 升 Protocol v1**（trading-flow owner）。覆盖 §8.2 + §8.3。
- **E2：Setup state machine v1 wiring（step_state / evaluate_invalidation / expire_check / attach_quality_flags 实施 + setup_engine 主循环 caller 协议落地）**（trading-flow owner，依赖 E1 merge 后开工）。覆盖 §8.4。
- **E3-E8**（6 个 future entry model impl）：wave-3 trading-flow EXEC，每个独立 INN-EXEC（不在本 spec scope，由 Main Session Claude 后续拆分派单）。

### 8.2 Phase 1: Setup contract 扩 + SetupQualityFlags 通用化（E1）

1. `src/ict_trader/core/setup.py`：`SetupModel` enum 扩 6 新值（per §5.2）。
2. `src/ict_trader/entry_engine/models.py`：
   - `SetupQualityFlags` 删 `dealing_range_clear` / `entered_at_sweet_spot` / `overlap_size_ticks` 三 model-specific 字段（保留通用 5 字段）。
   - 新增 `SpecificFlags` 类型别名（discriminated union）。
   - `Setup` 加 `specific_flags: SpecificFlags | None = None` 字段 + `_validate_specific_flags_discriminator` model_validator。
3. 新增 8 个 `<Model>SpecificFlags` class（按 §4 schema），每个 class 在对应 detector module（unicorn.py / ote.py / silver_bullet.py / ...）；本 PR 仅落 Unicorn + OTE 两个，其余 6 个由 wave-3 EXEC 落。
4. `src/ict_trader/entry_engine/unicorn.py`：
   - `UnicornEntryDetector.detect()` 内构造 `UnicornSpecificFlags(overlap_size_ticks=..., had_recent_sweep=..., ...)` + `SetupQualityFlags(bias_aligned=..., killzone=None, news_blackout=None, htf_narrative_clear=..., near_dol=...)`（删去 `overlap_size_ticks` 通用字段）。
   - 把 `had_recent_sweep` / `had_recent_mss` / `had_recent_displacement` 从内联 explain 写入挪到 `UnicornSpecificFlags` 字段（既有 `_had_recent_*` 方法返回值直接进 specific flags）。
5. `src/ict_trader/entry_engine/ote.py`：
   - 同 Unicorn 拆分；`dealing_range_clear` / `entered_at_sweet_spot` 进 `OTESpecificFlags`；`ote_zone_size_ticks` 替换 v0 `overlap_size_ticks`（avoid Unicorn 重名混淆）。

### 8.3 Phase 1: Unicorn / OTE detector 升 9-method Protocol（E1）

- `EntryDetectorProtocol` 重命名 `EntryModelProtocol`（base.py），扩 9 method 签名。`v0` 一个 method `detect()` 保留（不破坏既有 caller），但 Protocol 允许非完整实施会让 mypy strict 报错 → 实施时一次性把 9 method 全填满（不允许 raise NotImplementedError 占位 — 不偷懒守则）。
- Unicorn detector v0 内联的 quality 计算移到 `score_quality()`；arm-state 构造移到 `arm()`；几何到 SL/TP 计算移到 `compute_sl_tp()`（pure function）；既有 `_validate_snapshot_consistency` 留 `detect()` 内。
- OTE detector 同样拆分。
- v0 既有 `_within_lookback` / `_is_opposing_pool` / `_is_opposing_eql` / `_dol_on_protective_side` 等模块级 helper（unicorn.py 末尾 `__all__`）保持不变 — OTE detector 复用 Unicorn helper（既有跨模块 import：`ote.py:70-76`）。
- 新 method `step_state()` / `evaluate_invalidation()` / `expire_check()` / `attach_quality_flags()` 实施在 E2（先在 E1 让 Protocol 编译过，E2 wire 主循环 caller）。
- E1 完工 DoD：unit tests 全过 + Unicorn / OTE M1 fixture 回放不破 + mypy strict + ruff 全过。

### 8.4 Phase 2: state machine wiring（E2）

- `setup_engine/engine.py` 主循环按 §6.3 调用顺序协议 wire（`evaluate_invalidation` → `expire_check` → `step_state` → `attach_quality_flags` → 新 `detect`）。
- `step_state` 与 `PostFillBarStepMonitor` 集成：当 entry-fill ExecutionReport 被 PostFillMonitor 产生时，setup_engine 主循环调 `detector.step_state(setup, snapshot, fill_event=fill)` 推进 ARMED→TRIGGERED→FILLED。
- `evaluate_invalidation` 与 bias-flip detection 集成：bias_engine 每 bar 比对 `bias_t` vs `bias_{t-1}`，flip → 通过 `current_open_positions` / `active_setups` ledger 调 detector.evaluate_invalidation。
- E2 完工 DoD：fixture 端到端覆盖 ARMED→TRIGGERED→FILLED→CLOSED 全 happy path + ARMED→INVALIDATED / ARMED→EXPIRED 两 sad path + property test (state machine determinism + transition table 不漏)。

### 8.5 Phase 3: 6 个 future entry SOP impl（E3-E8，**不在本 spec scope**）

每个 INN-EXEC issue 由 Main Session Claude 在 wave-3 派单：

- E3: `silver_bullet_detector` impl
- E4: `ict_2022_detector` impl
- E5: `osok_detector` impl（含 weekly cron 集成）
- E6: `turtle_soup_detector` impl
- E7: `venom_detector` impl
- E8: `ifvg_detector` impl

每个 impl PR DoD：detector class 实施 9 method + `<Model>SpecificFlags` 完整 + unit + property + integration fixture（最少 1 个 happy path + 1 个 sad path） + mypy strict + ruff + Patrick pledge echo。

---

## 9. CCR list

### 9.1 CCR-0011: SetupModel enum 扩 2 → 8

详细 CCR 草稿写入 `docs/m1/contract_change_requests.md` §15 (next number)；本 spec 仅引用。

- **Owner**: Architecture Lead / `ict-architecture-lead`
- **Related Issues**: `INN-166`, future EXEC E1/E2/E3-E8
- **Status**: Proposed
- **Request**: 扩 `SetupModel` enum 从 `{UNICORN, OTE}` 到 `{UNICORN, OTE, SILVER_BULLET, ICT_2022, OSOK, TURTLE_SOUP, VENOM, IFVG}`；同步 `contracts.md` §6.1 SetupDecision.setup_model 类型字符串 union 扩 6 新值。
- **Reason**: 8 个 entry model SOP 已 mature；EntryModelProtocol v1 要求每个 model 在 enum 有 stable identity，否则 detector 无法 self-identify。
- **Compatibility**: 向后兼容（既存 UNICORN / OTE 值不动；新值 detect 实施落地之前不会有真实写入）。
- **Test Plan**: SetupModel enum unit + 各 detector self-identify unit (`assert detector.MODEL == SetupModel.X`).
- **Decision**: Pending User + Main Session Claude 裁决。

### 9.2 CCR-0012: `Setup.specific_flags: SpecificFlags | None` 字段 + 通用 SetupQualityFlags 收编

- **Owner**: Architecture Lead / `ict-architecture-lead`
- **Related Issues**: `INN-166`, `INN-153 [drift-consol]`（W1-01 §17.4 directive 上游）
- **Status**: Proposed
- **Request**:
  1. `Setup` 加 `specific_flags: SpecificFlags | None = None` 字段（discriminated union per §3.3）+ `_validate_specific_flags_discriminator` model_validator。
  2. `SetupQualityFlags` 删 `dealing_range_clear` / `entered_at_sweet_spot` / `overlap_size_ticks` 三字段（model-specific 全部下沉到 `<Model>SpecificFlags`）。
  3. 新增 8 个 `<Model>SpecificFlags` schema（per §4）。
- **Reason**: W1-01 §17.4 directive 已 Accepted（`SetupQualityFlags` 通用化指令），但当时只锁 directive，未在 contract 层落字段细节。本 CCR 把 directive 物化为 contract-level Setup schema 扩展。
- **Compatibility**: 
  - `specific_flags: SpecificFlags | None = None` default None — 向后兼容（v0 fixture / 测试不构 specific_flags 仍可用）。
  - `SetupQualityFlags` 删 3 字段 = breaking change for callers reading those fields — Unicorn / OTE detector 内 callers 在同 EXEC PR 一并改写（trading-flow E1 owner，per §8.2 step 4-5）。
- **Test Plan**: Setup schema unit (含 discriminator validator) + 8 个 `<Model>SpecificFlags` schema unit + Unicorn / OTE migration fixture diff（v0 fixture 升 v1 后 explain 串 byte-equivalent at compact verbosity，full verbosity 含新 specific_flags 字段披露）。
- **Decision**: Pending User + Main Session Claude 裁决（与 CCR-0011 同 PR Accept 推荐 — 二者强耦合：8 model enum 不扩 → 8 specific_flags discriminator 无法 anchor）。

---

## 10. Test 矩阵 / Acceptance baseline

### 10.1 Unit

每个 9 method 至少 1 unit test 覆盖：

| Method | 测试覆盖 |
| --- | --- |
| `detect()` | model-specific：geometric precondition 满足 → emit；任一前置缺失 → return [] |
| `score_quality()` | mandatory bias_aligned 计算正确；optional 字段 None 语义；specific flags 字段集合完整 |
| `arm()` | discriminator 一致性 enforce；ARMED state + frozen 字段不可改 |
| `step_state()` | ARMED→TRIGGERED 各 model 各自 trigger condition；TRIGGERED→FILLED with fill_event；非法 transition no-op |
| `attach_quality_flags()` | unknown key raise；类型 mismatch raise；正常 update model_copy |
| `compute_sl_tp()` | bullish / bearish 镜像；直角几何 (zero risk) raise；tp1/tp2 None 路径 |
| `evaluate_invalidation()` | bias-flip / overlap-broken 各 reason 生成；verdict 三态一致性 |
| `expire_check()` | bar count 阈值边界；time-window 兜底（SB / Venom） |
| `explain()` | compact 行数 <= 10；full 含 specific_flags 全字段；fail-closed 不 raise |

### 10.2 Property-based (hypothesis)

- State transition determinism: 同 input 1000 次 → bit-for-bit 同 output。
- Setup frozen 不破: 任意 setup `model_copy(update=...)` 的字段更新不破 `_validate_trade_arithmetic` invariant。
- Arithmetic 镜像: bullish setup 沿 entry 翻为 bearish setup 后 SL/TP 关系翻转。
- Discriminator 一致性: 任意 random `<Model>SpecificFlags` instance 与 任意 random `Setup.model_name` 组合，model_validator 必须在 mismatch 时 raise，match 时 pass。

### 10.3 Integration / Acceptance

- `tests/integration/test_e2e_setup_pipeline.py` 风格扩 — 至少 1 个 Unicorn happy path（detect→arm→step_state→FILLED→CLOSED）+ 1 个 OTE happy path（同）+ 1 个 sad path（ARMED→INVALIDATED via bias flip） + 1 个 sad path（ARMED→EXPIRED via entry_wait_bars elapsed）。
- 6 个 future entry model 的 integration 覆盖在对应 E3-E8 EXEC PR 内补齐（每个 PR 至少 1 happy + 1 sad）。
- Acceptance fixture: M1 实测 fixture（`tests/integration/test_e2e_setup_pipeline.py` 现有）回放不破 — Unicorn / OTE v0 → v1 升 explain 串在 compact 模式 byte-equivalent；full 模式新增 `<Model>SpecificFlags` 字段披露被 fixture 期望文件吸收。

### 10.4 Harness verification (PR body 必含)

per CLAUDE.md 2026-05-07 lock + harness 范式：

- unit pytest 数字（pass / fail counts）— spec-only PR 仅本 spec 文件 + CCR 文件改动，**不应**触发 src test 失败；harness verification 仅验证 doc fmt（markdownlint 不 enable）+ no-broken-link（spec 内 `docs/m2/...` ref 必须解析）+ ruff / mypy 不 run（spec-only）。
- behavioral harness scenarios — N/A（spec PR 不引 behavior 改动）。
- E1 / E2 / E3-E8 EXEC PR 各自 harness verification 独立要求，per Patrick 守则。

---

## 11. Versioning

- `protocol_version: str` 定义在 `EntryModelProtocol` class attribute（not yet exposed — 由 EXEC E1 在 base.py 加），v1 锁 `"v1.0"`。
- 9 method 签名 / Setup schema / SetupQualityFlags schema / `<Model>SpecificFlags` schema / SetupModel enum 集合任一变更 → 必 bump protocol_version（`v1.1` 兼容增量；`v2.0` breaking change）。
- detector 内部 config dataclass 字段调整 → 不 bump protocol_version；可选 bump detector-specific version（`UnicornEntryDetector.detector_version="v1.0"`）由各 detector 自治。
- 历史 Setup 一旦写入 frozen（per `Setup.model_config frozen=True`）；engine_version 升级后**不**回填重算（per `contracts.md` ledger semantics）。

---

## 12. Cross-spec drift flag list

本 spec 起草过程中发现的 cross-spec drift（不私改其他 spec，CCR 治理由 Main Session Claude / E1 EXEC 一并处理）：

1. **`docs/m1/contracts.md` §6.1 SetupDecision.setup_model**：v1 需扩 union 6 新值（per CCR-0011）。E1 EXEC owner 同 PR 修。
2. **`docs/m1/contracts.md` §3.3 Unicorn / OTE Setup Evidence Requirements**：v0 列了 Unicorn / OTE 各自 evidence 要求；v1 新增 6 model 后该段需扩到 8 model（每个 model 在该段加 evidence 表）。E1 EXEC follow-up（不阻塞 E1 merge — 可拆 spec follow-up CCR）。
3. **`src/ict_trader/entry_engine/candidates.py:77` / `:126`**：v0 `confluence_score=Decimal("1.0")` 硬编码，per `confluence_layer_contract.md` v0.2 §1.1.5 锁定要替成 `confluence_score=` keyword 入参 default None（已 Accepted in confluence v0 spec — drift 是 confluence EXEC 已经 fix 还未到 main 的状态；E1 EXEC 并行 verify）。
4. **`src/ict_trader/entry_engine/__init__.py`**：v1 lazy export 列表需要扩 8 detector class + 8 specific_flags class（v0 仅 Unicorn / OTE）。E1 EXEC 同 PR 改。
5. **`docs/m2/confluence_layer_contract.md` v0.2 §6` 集成点**：v0.2 写 "Confluence Engine 在 builder 之前调"；本 spec §7.3 引用，不 drift。
6. **`docs/m2/risk_layer_contract.md` v1 §3.5**：写 "RiskEngine v0/v1 advisory consume confluence_score"；本 spec §7.4 引用，不 drift。
7. **`docs/m1/contract_change_requests.md` §17.4 SetupQualityFlags directive**：v1 spec §3 / §4 物理化该 directive 全部内容 — 本 spec 等于 directive 的 实施 spec，无 drift。
8. **8 个 entry SOP yaml `parameters` 段**：本 spec §4 各 specific flags schema 字段从 SOP 推导；与 SOP 不 drift（每个字段都能找到 SOP yaml source ref）。

---

## 13. Acceptance check list（spec-only PR）

- [x] `docs/m2/entry_model_protocol_v1.md` 完整 spec（`EntryModelProtocol` 9 method + 8 个 `<Model>SpecificFlags` + migration plan）— 本 PR。
- [x] CCR-0011（`SetupModel` enum 扩 2→8）draft 写入 `docs/m1/contract_change_requests.md` §15 — 本 PR 同步。
- [x] CCR-0012（`Setup.specific_flags` 字段 + `SetupQualityFlags` 通用化）draft 写入 `docs/m1/contract_change_requests.md` §16 — 本 PR 同步。
- [x] PR body 顶部 echo Patrick 2026-05-07 anti-laziness pledge 原文。
- [x] PR body 含 harness verification report（spec-only：markdown fmt + cross-spec ref 解析 + 无 placeholder / TODO / NotImplementedError 字符串）。

---

## 14. 后续 EXEC issue 派单 trigger（Main Session Claude）

本 spec PR review/merge 后，Main Session Claude 派单：

1. **CCR-0011 + CCR-0012 决议**：用户 / Main Session Claude 在 `docs/m1/contract_change_requests.md` §4 Current Queue 把 CCR-0011 / CCR-0012 状态从 Proposed 改 Accepted（与 spec PR 同 batch 或 spec PR merge 后立即决议）。
2. **E1 INN-EXEC（trading-flow）**：Setup contract 扩 + SetupQualityFlags 通用化 + Unicorn / OTE detector 升 Protocol v1 + base.py Protocol 重命名 + 8 个 `<Model>SpecificFlags` 中 Unicorn + OTE 两个落地（其余 6 留 E3-E8 各自 PR 时落对应 specific_flags）。
3. **E2 INN-EXEC（trading-flow）**：state machine wiring + setup_engine 主循环 caller 协议落地 + step_state / evaluate_invalidation / expire_check / attach_quality_flags 实施。
4. **E3-E8（wave-3 trading-flow）**：6 个 future entry model 各自独立 EXEC PR — 每个 PR 落 1 个 detector class + 1 个 specific_flags class + unit + property + integration fixture。
