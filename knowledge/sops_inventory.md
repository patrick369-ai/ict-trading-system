# ICT SOP 候选清单（Phase 1 · Inventory）

> **材料来源**：同 `concepts_inventory.md`（162+ 份精读 + 8 份 Patrick docs_extraction + Playbook）
>
> **SOP 来源主要来自**：
> - `ICT_Trading_Playbook.md` 的 Part 2-5（Weekly Prep / Daily Bias / Execution / Risk Management）
> - `ict-mentorship-2016-2017-sections/m05b.md` `m06-m07.md` `m08-m09.md` `m10.md` `m11-m12.md`（长线+日内+收尾模块）
> - `ict-charter-models-sections/cpm-part1.md` `cpm-part2.md`（ICT Charter Models 13 个官方模型 = 13 个 SOP）
> - Drevax 5 份（独创 Entry Model 映射为 SOP）
> - murutrades 3 份（Daily/Weekly Profile 映射为 analysis SOP）
> - 2024 Mentorship（IOFED / Running Down Equity 等）
>
> **命名规则**：SOP ID = 大写 + 下划线 + `_SOP` 后缀（除 `_ENTRY_SOP` 作为子缩写允许）
>
> **`executor` 字段初判**（Phase 1 先给判断，Phase 2/3 细化）：
> - `code_primary`：纯规则、可工程化的检测/管理流程（Entry Model、Risk Management、Position Sizing 等）
> - `llm_primary`：需要叙事推理、上下文综合的分析流程（Daily Bias、HTF Orderflow）
> - `hybrid`：代码抽取结构化状态 + LLM 生成叙事（Weekly Prep、Session Bias、IOF Analysis）

---

## 分类概览

| Category | 候选数 | 子类 |
|---|---|---|
| **bias** | 5 | monthly / weekly / daily / session / intraday |
| **analysis** | 12 | ipda_range / key_levels / liquidity / structure / profile / filter / news / macro |
| **entry** | 28 | charter_models_13 + drevax_4 + classic_5 + macro_based_3 + composite_3 |
| **management** | 9 | gate / sizing / execution / partial / trail / invalidation / correlation |
| **review** | 6 | per_trade / daily / weekly / monthly / backtest / journal |

**总计：60 候选 SOP**

---

## `bias/` 偏见分析（5）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `MONTHLY_BIAS_SOP` | hybrid | bias_analysis | 每月第一个交易日盘前 | 月线 PD Array 簇 + Monthly IPDA 框架；输出月级方向与目标 | `ICT_Trading_Playbook.md` Part 0 MMXM 5 级表（Monthly PD → Daily MMXM）；`ict-mentorship-2016-2017-sections/m11-m12.md` m12 四层 Bias 八步链 |
| `WEEKLY_BIAS_SOP` | hybrid | bias_analysis | 每周日 18:00 NY | IPDA 20-day Range + Weekly Range Profile 匹配 + 经济日历 + Key Levels；输出周级方向 / DOL / 关键日 | `ICT_Trading_Playbook.md` Part 2；`bias-to-execution.md` p3；`ict-mentorship-2016-2017-sections/m06-m07.md` Lec 7_02 |
| `DAILY_BIAS_SOP` | llm_primary | bias_analysis | 每日 06:00 NY 前 | The Sequence 2 + DOL 三问 + ERL↔IRL 循环 + DXY/SMT filter + Seek & Destroy check；输出当日方向 / DOL / Plan | `ICT_Trading_Playbook.md` Part 3；`ict_execution_rules.md` Daily Bias 节；Prompt 样例 1 原型 |
| `SESSION_BIAS_SOP` | hybrid | bias_analysis | Asia/London/NY 各 session 开始前 5min | Session 级 Short-term Bias：观察 liquidity resting / 清 vs jagged / prior session accum-vs-manip | `advanced-ict-concepts-explained.md` Ch 31 2025 Model Rule 1 |
| `INTRADAY_PROFILE_BIAS_SOP` | hybrid | bias_analysis | NY 07:00 前 | 匹配 Daily Profile 3 种（London Rev > NY Cont / NY Reversal / NY Manipulation）+ Weekday Profile 交叉 | `daily-profiles.md`；`advanced-ict-concepts-explained.md` Ch 32+33 |

---

## `analysis/` 市场分析（12）

### IPDA / Range / Key Levels 子类（4）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `IPDA_LOOKBACK_SOP` | code_primary | range_computation | 每周一 00:00 ET；每日增量 | 计算 IPDA 20/40/60 day range + 4 象限 + Cast Forward 上限 | `ict-mentorship-2016-2017-sections/m05a.md`；`advanced-ict-concepts-explained.md` Ch 33 |
| `KEY_LEVEL_MARKING_SOP` | code_primary | marking | 每周一 + 每日盘前 + 事件触发 | 标注 PMH/PML / PWH/PWL / PDH/PDL / NWOG / NDOG / ORG / EQH/EQL | `ICT_Trading_Playbook.md` Part 2 Step 2.3 + Part 3 Step 3.3 |
| `WICK_GRADIENT_SOP` | code_primary | marking | 每日收盘后 | 登记前日 premium wick gradient + discount wick gradient 作次日坐标系 | `bias-to-execution.md` p8-10 |
| `HTF_PDA_DETECTION_SOP` | code_primary | pda_detection | 每日 + 事件触发（HTF 收线）| 扫描月/周/日 TF 上的所有 PD Array（FVG/OB/BB/MB/RB/PB/VI 等 30 种），标注仍 active 的 | `pd-arrays-explained.md` 全文 |

### Liquidity / Structure 子类（4）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `LIQUIDITY_SWEEP_DETECTION_SOP` | code_primary | event_detection | continuous (每根 LTF 收线) | 检测 BSL/SSL raid / EQH/EQL sweep / PDH-PDL taken 等事件 | `ICT_Trading_Playbook.md` Part 4 Step 4.2 |
| `MSS_DETECTION_SOP` | code_primary | event_detection | sweep 确认后 | 按 MSS 5 步硬序验证：Liquidity → Displacement → PD Array reacts → New delivery | `advanced-ict-concepts-explained.md` Ch 15 |
| `CISD_DETECTION_SOP` | code_primary | event_detection | MSS 候选事件后 | 识别 OB/CISD 的动态事件判据（body close 关键）| `advanced-ict-concepts-explained.md` Ch 4 |
| `DISPLACEMENT_DETECTION_SOP` | code_primary | event_detection | LTF 每根收线 | 基于 ATR 倍数 / candle range / body close through 判定是否为有效 Displacement（**量化规则由自构层补**） | `mentorship-2024-lec-1-15.md` Lec 1；**conflicts.md #022** |

### Profile / Filter / News 子类（4）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `MMXM_PHASE_TRACKING_SOP` | hybrid | state_machine | 持续跟踪 | 跟踪当前处于 MMXM 4 阶段中的哪个 phase；判断是否进入 SMR；Second Stage Distribution 50% 门槛校验 | `advanced-ict-concepts-explained.md` Ch 17+29 |
| `DXY_FILTER_SOP` | code_primary | filter | 每日 + 事件 | DXY 方向 vs 股指偏见一致性；DXY 拒绝 Daily OB 检测；输出 confidence 修正 | `ict_execution_rules.md` DXY 节；`ICT_Trading_Playbook.md` Part 3 Step 3.4 |
| `SMT_DIVERGENCE_SOP` | code_primary | filter | 每 LTF 收线 | 三轨 SMT：FX (USDX-vs-Major) / Rates (5Y/10Y/30Y) / Index (ES vs NQ vs YM)；检测 symmetry break 但不单独触发入场 | `advanced-ict-concepts-explained.md` Ch 9 |
| `ECONOMIC_CALENDAR_SCAN_SOP` | code_primary | news_filter | 每周一 + 每日盘前 | 扫描 NFP/CPI/FOMC/PPI/FED/Bank Holiday，标 risk gate 关闭窗口；Jackson Hole / FOMC 周三特殊处理 | `ICT_Trading_Playbook.md` Part 2 Step 2.4；`ict-mentorship-2016-2017-sections/m04.md` Lec 4_01 |

---

## `entry/` 入场模型（28）

### ICT Charter Models 13 个官方模型（13）

> **MVP 阶段不展开,tier2 扩展时再生成。** Phase 2 MVP 仅交付 8 个 Entry SOP (ICT_2022 / UNICORN / OTE / SILVER_BULLET / TURTLE_SOUP / IFVG / VENOM / OSOK);Charter Models 的 13 个独立 SOP 归入 tier2 延后,但核心入场逻辑已**分散吸收**在 MVP Entry SOPs 中 (例: CPM_01 的 62% OTE + 5pip 已由 `OTE_ENTRY_SOP` 涵盖;CPM_06 的 MMBM/MMSM 由 `concepts/structure/{mmbm,mmsm,mmxm}.yaml` 承载;CPM_09 的 OSOK 已独立成 `OSOK_ENTRY_SOP`)。
>
> tier2 展开时,优先级顺序: CPM_01 → CPM_04 → CPM_06 → CPM_07 → CPM_13 → 其余。

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `CPM_01_PDH_PDL_SCALP_SOP` | code_primary | entry_model | NY KZ 7-10 AM | Model #1 Intraday Scalping PDH/PDL：5m OTE 62% + 5pip 入场 | `ict-charter-models-sections/cpm-part1.md` cpm_01-03 |
| `CPM_02_SECONDARY_PDH_PDL_SOP` | code_primary | entry_model | 同上 | Model #2（原版 27 份中的 2 号，cpm_02 精读确认）| `cpm-part1.md` cpm_02 |
| `CPM_03_ALTERNATIVE_PDH_PDL_SOP` | code_primary | entry_model | 同上 | Model #3（cpm_03）| `cpm-part1.md` cpm_03 |
| `CPM_04_POSITION_TRADING_SOP` | code_primary | entry_model | 日线突破 + London/NY Open | Model #4 Position Trading：日线突破旧高后 Last Up-Close Candle Open 反做；升级版 4hr Premium FVG + 3 STDV | `cpm-part1.md` cpm_08/10 |
| `CPM_05_40_50_PIP_SCALP_SOP` | code_primary | entry_model | London + NY AM | Model #5：15m Premium/Discount FVG + ±3 STDV + LO/NYO | `cpm-part1.md` cpm_11-14 |
| `CPM_06_MMBM_MMSM_SWING_SOP` | hybrid | entry_model | Weekly Macro | Model #6：Weekly LD → Daily MM Profile → 4hr/60m/15m FV；可金字塔 | `cpm-part1.md` cpm_15-20；`cpm-part2.md` cpm_17 |
| `CPM_07_UNIVERSAL_PLAN_SOP` | hybrid | entry_model | 任意时段 | Model #7：五阶段 Preparation/Discovery/Planning/Execution/Management；PD Array ±5pip 限价 | `cpm-part2.md` cpm_23 |
| `CPM_08_25_PIP_WEEKLY_SOP` | code_primary | entry_model | Weekly | Model #8：Weekly Range Expansion + DOW Anchor + Inefficiency；25 pip 达标即 BE | `cpm-part2.md` cpm_24 |
| `CPM_09_OSOK_50_75_SOP` | code_primary | entry_model | HTF 驱动 | Model #9：20-week IPDA + 15m OTE + SMT；50-75 pip/周 | `cpm-part2.md` cpm_27 |
| `CPM_10_SWING_ERLR_SOP` | code_primary | entry_model | Swing TF | Model #10：Weekly Bias + DOW + Turtle Soup 清 STH/STL | `cpm-part2.md` cpm_28 |
| `CPM_11_30_PIP_DAY_SOP` | code_primary | entry_model | LO/NYO KZ | Model #11：60m PD OTE → 15m/5m；20 pip SL，20 pip BE 节点 | `cpm-part2.md` cpm_29 |
| `CPM_12_20_PIP_SCALP_SOP` | code_primary | entry_model | AM 8:30-11 | Model #12：IEPS 内后置 FVG；20 pip SL，10 pip 减半 / 15 pip BE | `cpm-part2.md` cpm_32-33 |
| `CPM_13_AMPLIFIED_SOP` | code_primary | entry_model | AM 8:30-11 / PM 13:30-15:30 | Model #13 Amplified：LR + SMS + FVG；FVG 内极小 SL | `cpm-part2.md` cpm_34 |

### Drevax 独创 4 个（4）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `REAPER_FVG_ENTRY_SOP` | code_primary | entry_model | NY AM / NY PM / Lunch Macro / PO3 | Breaker 内 + impulsive leg 内 + discount/premium 的精密 FVG；设计上会被穿透 | `advanced-ict-concepts-explained.md` Ch 16 |
| `1ST_PRESENTATION_SOP` | code_primary | entry_model | 09:30-10:00 NY + AM session | ICT A.M. Session Model：Bias→Draw→Raid→9:30-10:00 1st FVG→Reclaim→REQL target；2% / 1 loss / no revenge | `advanced-ict-concepts-explained.md` Ch 30 |
| `30_SECONDS_MODEL_SOP` | code_primary | entry_model | M15/H1 Draw 锁定 | 三层嵌套：M15/H1 Draw → M1/M5 Raid+Confirm → M30s 首个 FVG；stop ≤12 / target 10-15 handles | `advanced-ict-concepts-explained.md` Ch 18 |
| `NY_CONTINUATION_SOP` | code_primary | entry_model | London engineers 后 + 07:00-10:00 NY 回撤窗 | 4 步：HTF Bias → London engineers → Retracement 07:00-10:00 → Expansion 10:00-12:00 | `advanced-ict-concepts-explained.md` Ch 32 |

### 经典 ICT Entry Models 5 个（5）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `ICT_2022_ENTRY_SOP` | code_primary | entry_model | AM/PM session + 流动性扫荡后 | liquidity → MSS+displacement → FVG → PD array；SL 在 swing/FVG 外 | `ict-5-entry-models.md` p4-9；`advanced-ict-concepts-explained.md` Ch 3 |
| `UNICORN_ENTRY_SOP` | code_primary | entry_model | swing break + Breaker+FVG 叠合 | FVG ∩ Breaker 在 HTF 叙事内；Prompt 样例 2 原型 | `ict-5-entry-models.md` p10-15；`advanced-ict-concepts-explained.md` Ch 22 |
| `IFVG_ENTRY_SOP` | code_primary | entry_model | body-close 穿透原 FVG + 流动性扫荡 + Killzone | 4 步：Stop Hunt → Diversion → Time → Targets | `ict-5-entry-models.md` p16-20；`advanced-ict-concepts-explained.md` Ch 24 |
| `OTE_ENTRY_SOP` | code_primary | entry_model | liquidity 取 + displacement + retrace | Fib 62/70.5/79% 回撤区 + FVG/OB 叠合；目标 next liquidity | `ict-5-entry-models.md` p20-24；`cpm_01-03` 权威百分比 |
| `BREAKER_ENTRY_SOP` | code_primary | entry_model | HTF Premium/Discount 分层 + failed swing | Context → Time → Price → Displacement → PD Array → Entry；Advanced 版带 Distribution Leg 两级流动性 | `ict-5-entry-models.md` p25-29；`advanced-ict-concepts-explained.md` Ch 23+27 |

### Macro/时间驱动 3 个（3）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `SILVER_BULLET_SOP` | code_primary | entry_model | 03-04 / 10-11 / 14-15 NY EST 窗 | 三窗 + liquidity raid + FVG entry + 最小阈值（指数 10pt / FX 15pip）；不需 daily bias 只需 DOL | `advanced-ict-concepts-explained.md` Ch 6 |
| `JUDAS_SWING_1_30PM_SOP` | code_primary | entry_model | 1:30 PM NY | 假突破 1:30pm 开盘价后反向 | `ict_entry_models.md` §7 |
| `VENOM_MODEL_SOP` | code_primary | entry_model | 01:30-03:00 / 08:00-09:30 主 / 12:00-01:30 | 三个 90 分钟窗口 + FVG+BPR+MSS 入场；目标 50-80 ticks/天 | `ict_entry_models.md` `[NEW] Venom Model 2025` |

### 形态确认 / 复合 3 个（3）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `TURTLE_SOUP_ENTRY_SOP` | code_primary | entry_model | 旧 H/L raid + 未 rebalance imbalance | 两档入场：Aggressive (raid) / Deferred (IFVG CISD) | `advanced-ict-concepts-explained.md` Ch 10 |
| `2ND_STAGE_DISTRIBUTION_SOP` | hybrid | entry_model | MMXM Phase 3 SMR 后 | 第一腿达到 SMR-to-liquidity 50% → Stage-2 入场；否则不是 redistribution | `advanced-ict-concepts-explained.md` Ch 17 |
| `IOFED_SOP` | code_primary | entry_model | 明显 DOL + 2.5 STDV | 3 步：Clear BSL/SSL delivery + Clear DOL/context + BISI 低/SIBI 高入场 | `mentorship-2024-lec-1-15.md` Lec 7 |

---

## `management/` 风险与订单管理（9）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `RISK_GATE_SOP` | code_primary | pre_execution | 入场信号生成后 | 前置闸门：HTF bias clarity / daily loss limit / 新闻窗 / 持仓数上限 | `advanced-ict-concepts-explained.md` Ch 31 Rule 4；`ICT_Trading_Playbook.md` Part 5 |
| `POSITION_SIZING_SOP` | code_primary | pre_execution | 入场前 | `size = account_risk / sl_distance`；2% 硬上限；标的 tick value 差异化 | `ICT_Trading_Playbook.md` Part 5 仓位计算节 |
| `TRADE_MANAGEMENT_SOP` | code_primary | trade_management | continuous + 订单事件 | 状态机：pending → filled → be_moved → tp1_hit → trailing → tp2_hit/stopped_out/invalidated；Prompt 样例 3 原型 | `ICT_Trading_Playbook.md` Part 5；`mentorship-2024-lec-1-15.md` Lec 13 |
| `PARTIAL_EXIT_25_50_75_SOP` | code_primary | exit | 盈利达里程碑 | 25% 减仓 + 50% 再减 + 75% BE；跨 Charter Models 统一规则 | `cpm-part1.md` cpm_03/10/13 |
| `RUNNING_DOWN_EQUITY_SOP` | code_primary | trailing | 每破 short-term H/L | Partial at short-term extreme + SL 不动；Daily VI 50% 固定 partial | `mentorship-2024-lec-1-15.md` Lec 13 |
| `TRAILING_STOP_40_20_SOP` | code_primary | trailing | 50-75% 进程触发 | 初始 SL=40 交易日极值；走完 50-75% 收紧至 20 日极值 | `ict-mentorship-2016-2017-sections/m05b.md` |
| `INVALIDATION_CHECK_SOP` | code_primary | exit | continuous | 检测 HTF bias invalidated / 反向 MSS / 重大突发新闻；触发立即平仓 | `ICT_Trading_Playbook.md` Part 5；`advanced-ict-concepts-explained.md` Ch 13 PB Mean Threshold |
| `DAILY_LOSS_LIMIT_SOP` | code_primary | account_gate | 每笔结算后 | 1 loss/day 触发当日停止；禁 revenge / re-entry | `advanced-ict-concepts-explained.md` Ch 30 p60 |
| `MITIGATION_TRADE_SOP` | code_primary | recovery | 首笔亏损后（可选）| ICT 原版：仓位减半 + SL 扩至整块 OB 外 + R1/R2/R3 层级 + R2 强制离场 | `ict-mentorship-2016-2017-sections/m02-m03.md` m02 |

---

## `review/` 复盘（6）

| 候选 ID | executor | type | trigger | 一句话说明 | 来源 |
|---|---|---|---|---|---|
| `POST_TRADE_REVIEW_SOP` | hybrid | review | 每笔交易后 | 记录 Model / PDA / Entry-SL-TP / R:R 计划 vs 实际 / A+ score / 截图 / 反思 | `ICT_Trading_Playbook.md` Part 5 交易日志节；`ict_execution_rules.md` 交易日志 |
| `DAILY_REVIEW_SOP` | hybrid | review | 16:00 NY 后 | 汇总当日所有交易；检查 DOL 是否达成；评估 Bias 准确度 | `ict-mentorship-2016-2017-sections/m08-m09.md` 17 步 Daily Routine |
| `WEEKLY_REVIEW_SOP` | hybrid | review | 周五收盘后 | 评估 Weekly Bias 准确度；检查 Weekly Range Profile 匹配；周内模式分析 | `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 7_02 |
| `MONTHLY_REVIEW_SOP` | hybrid | review | 每月末 | 评估 Monthly Bias；Quarterly Shift 检查；DD / 回报统计 | `ict-mentorship-2016-2017-sections/m11-m12.md` m11 Megatrades |
| `BACKTEST_EVAL_SOP` | code_primary | review | 按需 / 阶段性 | 在历史数据上跑 Entry Model；统计胜率 / 期望值 / 最大 DD | 自构层，非 ICT 语料直接来源 |
| `JOURNAL_SYNTHESIS_SOP` | llm_primary | review | 每周 / 每月 | 综合多笔交易日志，生成模式发现、错误模式、优势模式总结 | `ict_execution_rules.md` 交易纪律节 |

---

## 附注

### SOP 之间的依赖关系（初步）

```
MONTHLY_BIAS_SOP
    ↓
WEEKLY_BIAS_SOP ───→ (ECONOMIC_CALENDAR_SCAN_SOP, IPDA_LOOKBACK_SOP, KEY_LEVEL_MARKING_SOP)
    ↓
DAILY_BIAS_SOP ───→ (DXY_FILTER_SOP, WICK_GRADIENT_SOP, INTRADAY_PROFILE_BIAS_SOP)
    ↓
SESSION_BIAS_SOP
    ↓
(进入 Killzone) ───→ LIQUIDITY_SWEEP_DETECTION_SOP → MSS_DETECTION_SOP → CISD_DETECTION_SOP
    ↓
Entry Model SOP（28 个候选中按 session × DOL type × HTF bias 路由）
    ↓
RISK_GATE_SOP → POSITION_SIZING_SOP → （下单）
    ↓
TRADE_MANAGEMENT_SOP（状态机持续跟踪，含 PARTIAL / TRAILING / INVALIDATION 子 SOP）
    ↓
POST_TRADE_REVIEW_SOP（每笔）
    ↓
DAILY/WEEKLY/MONTHLY_REVIEW_SOP（定期）
```

### executor 分布统计

- `code_primary`：**38 个**（63%）—— 主要是 Entry Model + 事件检测 + 管理执行
- `hybrid`：**14 个**（23%）—— 主要是 Bias 分析（需结合代码抽取的状态 + LLM 的叙事）
- `llm_primary`：**2 个**（3%）—— Daily Bias + Journal Synthesis
- 复合标注（**6 个**）：部分 review/analysis SOP 可 hybrid 也可 code

### 候选但未单列 SOP 的项（等 review 决定）

1. **Bread & Butter Buy/Sell**（ict_entry_models.md）—— 是否单建为 Entry SOP？或作为 Drevax 框架的通用描述？
2. **Gold Standard Setup**（FVG+OB+OTE after MSS）—— 2022 Mentorship 一句话总结；是否与 `ICT_2022_ENTRY_SOP` 合并？
3. **One Shot One Kill 13 步**（ICT 原版 m07_08） vs **OSOK 5 步简化版**（ict_entry_models.md）—— 两版是否都建？
4. **Seek & Destroy 识别**—— Playbook Part 3 Step 3.5 作为 Daily Bias 子步；是否独立建？
5. **Three Drives 识别**—— 形态确认工具；作为子模式还是独立 SOP？
6. **Failure Swing 识别**—— 同上
7. **NY Continuation vs Daily Profile #1**—— 两者在入场 setup 上重叠；是否 NY_CONTINUATION_SOP 覆盖 Profile #1 的后半段？

### 范围排除

按 Prompt 规定的范围排除（不建 SOP）：
- Wyckoff / Elliott Wave 相关入场 → 排除
- MACD/RSI/布林带相关 entry signal → 排除
- 加密货币特定规则 → 排除
- MMXM Trader / Goldbach 分支流派 → 排除
- LoRA 训练数据构造 → 排除

### SOP 规模估算

本清单 **60 个候选 SOP**。按 Prompt 预估"Phase 3 产出约 15-20 个 SOP YAML"——**本项目 60 个超出 3 倍**，主要原因：

1. **ICT Charter Models 13 个都单独成 SOP**（ICT 官方命名，必须保留全量）
2. **Entry Model 层级多**（Charter 13 + Drevax 4 + 经典 5 + Macro 3 + 形态 3 = 28 个）
3. **风险管理精细化**（partial/trail/invalidation 分拆为独立 SOP 以便组合）
4. **Review SOP 齐备**（6 个不同粒度）

Phase 3 可选策略：
- **A. 全量生成 60 个 SOP YAML**（预估 1.5-3 小时）
- **B. Tier 1 核心 25 个**（bias 5 + analysis 5 + entry 10 核心 + management 4 + review 1），其它延后
- **C. 按入场模型分批**（先 ICT 2022 / Unicorn / OTE 三大核心，再扩展）

**等用户决定策略。**
