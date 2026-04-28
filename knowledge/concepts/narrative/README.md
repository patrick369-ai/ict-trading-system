# `concepts/bias/` — Bias 引擎消费视图

> 本目录是 **Phase 7 Bias 引擎** 的"专项知识沉淀",由 Patrick 决策 #20 #5 触发(Daily Bias 80%+ 硬闸 → 加强 Weekly Profile + Daily Candle Theory)。
> **不是定义层**(定义层归 `concepts/structure/` / `concepts/time/` 等);本目录是**为 Bias 引擎按字段格式重组的消费视图**。

---

## 文件清单

| 文件 | 角色 | 状态 |
|---|---|---|
| `weekly_profile.yaml` | Weekly Profile 12 分支(WEEKLY_PROFILE_BIAS) | v0.1 draft, 待 Patrick Phase 6 完后审 |
| `daily_candle_theory.yaml` | Daily Candle Theory(DAILY_CANDLE_THEORY,8 day types + 时间锚 + session 角色) | v0.1 draft, 待审 |
| `README.md` | 本文件:消费位置 + 依赖图 + 80% 硬闸说明 | — |

**未来可能新增**(Phase 7 backtest 后视情况):
- `daily_profile.yaml` —— 把 sops/bias/intraday_profile_bias.yaml 内嵌的 3 分支独立成档
- `weekday_profile.yaml` —— Mon-Fri 节奏(Mon 重置 / Tue 消化 / Wed 操纵 / Thu 分发 / Fri TGIF),正交维度

---

## Phase 7 Daily Bias 引擎中的消费位置

### 引擎入口:`bias_engine/daily.py` (待实现, Phase 7 任务)

```
┌────────────────────────────────────────────────┐
│        bias_engine/daily.py (Phase 7)          │
│   trigger: scheduled, daily 06:00 ET           │
│   executor: llm_primary                        │
└─────────────────┬──────────────────────────────┘
                  │ inject prompt context (prompt caching)
                  ▼
┌────────────────────────────────────────────────┐
│  knowledge/concepts/bias/weekly_profile.yaml   │ ← 本目录
│  knowledge/concepts/bias/daily_candle_theory.yaml│ ← 本目录
│  knowledge/sops/bias/daily_bias.yaml             │ ← 已有 SOP
│  knowledge/sops/bias/weekly_bias.yaml            │ ← 已有 SOP
│  knowledge/sops/bias/intraday_profile_bias.yaml  │ ← 已有 SOP
│  knowledge/concepts/structure/weekly_range_profile.yaml│ ← 12 variants 真值源
│  knowledge/concepts/structure/power_of_3.yaml          │
│  knowledge/concepts/time/{killzone,nwog,ndog,macro_window}.yaml
│  knowledge/concepts/structure/{ipda_lookback,mmbm,mmsm,...}.yaml
└─────────────────┬──────────────────────────────┘
                  │ LLM call (Anthropic 主, Gemini fallback)
                  ▼
┌────────────────────────────────────────────────┐
│  Pydantic-validated DailyBiasOutput            │
│  → Redis bias:daily:{date}                     │
│  → 飞书 trading_plan card                      │
│  → 下游 SESSION_BIAS_SOP / Entry SOPs          │
└────────────────────────────────────────────────┘
```

### LLM Prompt 注入策略(Phase 7 实施细节)

| 注入项 | Cache Key | 频率 | 说明 |
|---|---|---|---|
| `weekly_profile.yaml` 全文 | `weekly_profile_bias_v0.1` | 每次 daily run + 每次 weekly run | YAML serialize 后塞 system prompt 末尾 |
| `daily_candle_theory.yaml` 全文 | `daily_candle_theory_v0.1` | 每次 daily run | 同上 |
| `weekly_range_profile.yaml`(definitions) | `weekly_range_profile_v1.0` | 每次 daily/weekly run | 12 variants 定义层 |
| `daily_bias.yaml` SOP | `daily_bias_sop_v1.0` | 每次 daily run | 8 step decision flow |
| Glossary + concepts/{nwog,ndog,killzone,...} | `ict_glossary_v0.4` | 每次 run | 已有,Phase 4 沉淀 |

**LLM 在 prompt 中的预期行为**:
1. 在 step 1 (HTF alignment) 用 `weekly_profile_bias_v0.1` 当前 confirmed_variant 决定 daily direction 起手概率
2. 在 step 2 (Sequence 2) 用 `daily_candle_theory_v0.1` 把上一日 candle 匹配到 T1-T8
3. 在 step 6 (Inside Day / Session Bias) 用本目录两个 YAML 推演今日 day_type candidates
4. 输出 `DailyBiasOutput.narrative` 时显式引用 `WEEKLY_PROFILE_BIAS.variant_ref` + `DAILY_CANDLE_THEORY.day_type_id`

---

## 依赖图(本目录与已有知识库的关系)

```
                    本目录 (concepts/bias/)
                          │
                          ▼ 重组消费
┌──────────────────────────────────────────────────────┐
│    weekly_profile.yaml ◀── consumes ──┐              │
│       (12 variants 消费视图)            │              │
│                                       │              │
│    daily_candle_theory.yaml ◀── consumes ──┐         │
│       (8 day types + 锚点 + session)        │         │
└──────────────────────────────────────────────────────┘
          ▼                           ▼
┌──────────────────────┐    ┌──────────────────────────┐
│ structure/           │    │ time/                    │
│   weekly_range_profile│    │   killzone, macro_window │
│   power_of_3         │    │   nwog, ndog             │
│   ipda_lookback      │    │                          │
│   mmbm, mmsm, mmxm   │    └──────────────────────────┘
│   dealing_range      │
│   premium_discount   │
│   cisd, mss, displ.  │
└──────────────────────┘
          ▼
┌──────────────────────┐
│ liquidity/, meta/    │
│   DOL, BSL, SSL,     │
│   SMT, DXY           │
└──────────────────────┘
```

### 关键依赖关系(本目录 → 已有知识库)

| 本目录概念 | 依赖的已有 YAML | 用途 |
|---|---|---|
| `WEEKLY_PROFILE_BIAS` | `concepts/structure/weekly_range_profile.yaml` | **真值源**,12 variants 定义 |
| `WEEKLY_PROFILE_BIAS` | `concepts/time/nwog.yaml` | "消费"周末 gap 位置(不重新定义 NWOG) |
| `WEEKLY_PROFILE_BIAS` | `concepts/structure/{mmbm,mmsm,ipda_lookback}.yaml` | Profile XI/XII 大级别反转 |
| `DAILY_CANDLE_THEORY` | `concepts/structure/power_of_3.yaml` | 经典 AMD + 日内 MLP 是 DCT 底层 |
| `DAILY_CANDLE_THEORY` | `concepts/time/{killzone,macro_window,nwog,ndog}.yaml` | 时间锚点 + gap 消费 |
| `DAILY_CANDLE_THEORY` | `concepts/structure/{cisd,mss,displacement,dealing_range}.yaml` | reversal seed (Phase 5 detector 输出) |
| `DAILY_CANDLE_THEORY` | `concepts/meta/{smt,dxy}.yaml` | quality_modifiers 输入 |

### 与 sops/bias/ 的关系

本目录是 **concept 层(被 LLM prompt 注入的 reference 数据)**,sops/bias/ 是 **SOP 层(LLM 执行流程)**。
SOP 的 `decision_steps` 在 Phase 7 实现时显式调用本目录字段,例如:
- `DAILY_BIAS_SOP.step_2 (Sequence 2)` 显式调用 `DAILY_CANDLE_THEORY.day_types[*].olhc_sequence`
- `DAILY_BIAS_SOP.step_6 (Session Bias)` 显式调用 `WEEKLY_PROFILE_BIAS.matched_variant.pivot_day_candidate`
- `WEEKLY_BIAS_SOP.step_3 (Profile match)` 显式调用 `WEEKLY_PROFILE_BIAS.identification_state_machine`

---

## 80% 硬闸 (Decision 20 #5) 落地路径

Patrick 决策:**Daily Bias 方向正确率 ≥ 80%**(原 55% 目标过低)。

### 硬闸验证流程(Phase 7 DoD)

1. **Backtest setup**:取最近 30 个交易日(无重大 anomaly)
2. **逐日 forward run**:每天 NY 06:00 ET pull `DailyBiasOutput`,记录 `direction + matched_day_type + matched_quality_score`
3. **NY 16:00 close 后判定**:实际 daily candle 的 OLHC sequence + close_quadrant 决定 ground truth direction
4. **分桶统计 accuracy**:
   - high_quality bucket: `matched_quality_score >= 0.7`
   - mid_quality bucket: `0.4 <= score < 0.7`
   - low_quality bucket: `score < 0.4`
5. **80% 硬闸判定**:`high_quality bucket direction_accuracy >= 0.80`
6. **不达标 → 不调 trigger_conditions, 调 quality_modifiers 权重**(决策 21 铁则)

### Backtest 待填字段位置

`weekly_profile.yaml` 和 `daily_candle_theory.yaml` 中所有 `base_rate_placeholder` 字段都标注 `TBD_phase7_backtest`,等待 Phase 7 backtest 完成后由 Patrick / 自动化脚本填入。

### 硬闸通过后

- 升 `weekly_profile.yaml` 和 `daily_candle_theory.yaml` 到 v1.0(移除 `status_note`)
- 在 `knowledge/conflicts.md` 末尾追加新条目:80% 硬闸通过 + 锁定的 quality 权重数值
- Phase 7 DoD 标记 ✅,进 Phase 8 (Trading Plan / Orderflow 叙事)

---

## 与 Phase 5 Structure 引擎的接口

本目录两个 YAML 中,`trigger_conditions.structural` 多次出现 "reversal seed (Phase 5 detector)" 字样。明确接口:

| Phase 5 detector 输出 | 本目录消费方式 |
|---|---|
| CISD detector emits `cisd_event` | trigger:weekly profile pivot day reversal seed / day type T3-T6 reversal seed |
| MSS detector emits `mss_event` | 同上 |
| Displacement detector emits `displacement_event` | quality_modifier 加权(不进 trigger) |
| Sweep detector emits `liquidity_sweep_event` | trigger:T5/T6 NY manipulation 的 spike sweep |

**本目录不规定 detector 阈值**(Phase 5 责任);本目录只规定"什么 Phase 5 输出 + 什么时间窗 + 什么结构条件"组合后触发本 day type / weekly profile。

---

## 与 FVG / NWOG / NDOG / Killzone 的依赖图

按 Decision #21 概念分层铁则:本目录 **消费** 这些 PDA / time concept,**不识别**它们。

| PDA / Time Concept | 本目录消费方式 | 不做什么 |
|---|---|---|
| `FVG` (concepts/pda/fair_value_gap.yaml) | LTF entry 时被 Phase 9 Entry 模型消费;DCT 中作为"daily candle wick grade"间接用(daily FVG 在 leg2 形成) | 不在 weekly_profile 或 daily_candle_theory 的 trigger_conditions 里塞"FVG 必须出现"——FVG 是 entry layer,不是 bias layer |
| `NWOG` (concepts/time/nwog.yaml) | weekly_profile.gap_consumption_layer 中按"位置 / 是否 active / event_horizon"消费 | 不重新定义 NWOG;不"过滤 NWOG"(Decision 21 纠偏铁则) |
| `NDOG` (concepts/time/ndog.yaml) | daily_candle_theory.day_types[*].nwog_ndog_interaction 中按"fill 节奏 / sweep 行为"消费 | 同上 |
| `KILLZONE` (concepts/time/killzone.yaml) | quality_modifiers 中按"是否在 KZ 内"加权 | 不在 trigger 里要求"必须在 KZ 内"——Decision 21 铁则 |
| `MACRO_WINDOW` (concepts/time/macro_window.yaml) | DCT.time_anchors.lunch_macro / sb_pm 引用 | 不重新定义 macro 窗口 |

---

## 实现注意事项(给 Phase 7 写 detector / SOP 时)

1. **绝不在 trigger_conditions 里塞 quality**。如果 Phase 7 实现时发现某个 quality 项必须进 trigger,**先升 design doc + 找 Patrick**(违反 Decision #21)。
2. **占位 base_rate / accuracy 必须 backtest 后填**,不要凭"看起来合理"填数。
3. **YAML 数值阈值都是 v0.1 初版估计**(`consolidation_metric` / `close_quadrant_thresholds` / `judas_swing_atr_threshold` 等),Phase 7 backtest 是它们 tune 的唯一来源。
4. **LLM prompt 长度**:本目录两个 YAML 加起来 ~1000 行 / ~30 KB,加上 SOP + concepts 估计 system prompt 100-150 KB,务必走 Anthropic prompt caching(`cache_control` block)。
5. **Phase 7 80% 硬闸不达标的 fallback**:
   - 第一次不达标 → 调 quality_modifiers 权重
   - 第二次不达标 → 增加 day_type / variant 颗粒度(如 T8 拆 T8a/T8b)
   - 第三次不达标 → 升级到 fine-tuning(Anthropic prompt + few-shot examples;不动 YAML)
   - 第四次不达标 → 与 Patrick 评估是否硬闸过严(80% 是否实际可达?)

---

## OPEN QUESTIONS(给 Patrick 决策)

详见 `/mnt/e/ICT Trading Workshop/知识沉淀_OPEN_QUESTIONS.md`。摘要:

1. **8 个 day type 是否合并/拆分?**(T3+T5、T4+T6 是否合并?T8 是否拆 T8a/T8b?)
2. **NY Lunch / NY PM 行为推断**:`daily-profiles.md` 缺失,我用 PO3 + 2026 FHDR 补齐,是否过度推断?
3. **数值阈值** Patrick 是否要先做"专家估计"(基于经验)还是直接 Phase 7 backtest tune?
4. **Daily Profile 3 分支** 是否独立成 `daily_profile.yaml`(目前只内嵌在 `sops/bias/intraday_profile_bias.yaml`)?
5. **Weekday Profile** 是否需要现在就建档(目前 tier2 deferred)?
6. **80% 硬闸的 backtest 数据集**:30 个交易日是否够?品种是 NQ 还是 ES/NQ/YM/GC 都跑?

---

## 版本

- **v0.1** (2026-04-25, 本次创建): 初版 draft, 12 weekly variants + 8 daily types + Phase 7 集成接口
- **v1.0** (待定): Patrick 复审 + Phase 7 backtest 完成 + 80% 硬闸通过后

---

## 相关决策 / 文件

- `instructions/SOUL.md` — Top-Down 链(HTF Bias → Daily Profile → Session Bias → KZ → HTF PDA → LTF CISD/MSS → Entry)
- `instructions/Project_Memory_and_Strategy.md` 决策 #20 #5 (80% 硬闸) + 决策 #21 (识别/质量分离铁则)
- `docs/PATRICK_REVIEW_RESPONSE_2026-04-25.md` #5 (Daily Bias 80%+ 硬闸 + Weekly Profile + Daily Candle Theory)
- `docs/IMPLEMENTATION_PLAN.md` Phase 7 (Bias 层 LLM 集成)
- `knowledge/conflicts.md` #012 (Weekly Profile 12 种全展开锁定) / #021 (相关概念分层) / #032 (FVG vs NWOG/NDOG)
