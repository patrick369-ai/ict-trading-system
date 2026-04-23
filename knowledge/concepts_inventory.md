# ICT 概念候选清单（Phase 1 · Inventory）

> **材料来源汇总**：本清单基于以下 **162+ 份** 已精读材料归纳
>
> - 11 份二手作者精读报告（`docs/reading-reports/*.md`）
>   - Drevax 5 份：`advanced-ict-concepts-explained.md`（89p 主综合）+ `pd-arrays-explained.md` + `ict-5-entry-models.md` + `bias-to-execution.md` + `mentorship-2026-lec-notes.md`
>   - murutrades 3 份：`mastering-institutional-orderflow.md` + `mastering-weekly-profiles.md` + `daily-profiles.md`
>   - 其它 3 份：`mentorship-2022-notes.md`（TanjaTrades）+ `mentorship-2024-lec-1-15.md`（Dr Raj）+ `mentorship-2025-masterclass.md`（第三方）
> - 142 份 ICT 原版课程 MD 段报告（`docs/reading-reports/ict-mentorship-2016-2017-sections/` 9 段 + `docs/reading-reports/ict-charter-models-sections/` 2 段）
> - 8 份 Patrick `docs_extraction/`（`ict_core_framework.md`、`ict_pd_arrays.md`、`ict_liquidity_structure.md`、`ict_entry_models.md`、`ict_execution_rules.md`、`ict_advanced_visual_details.md`、`2026-04-04-playbook-design.md`、`ICT_Trading_Playbook.md`）
>
> **命名规则**：候选 ID 大写 + 下划线；文件名将使用小写 + 下划线（Phase 2 生成）。
>
> **归类原则**：按 ICT 方法论的**结构维度**分 5 类（pda / liquidity / structure / time / meta），不按作者或时间分。
>
> **Phase 1 只产清单**，不产 YAML。清单中的 "一句话说明" 仅用于识别，不作为最终定义。

---

## 分类概览

| Category | 候选数 | 子类 |
|---|---|---|
| **pda** | 33 | imbalance / order_block_family / gap_family / inversion / composite |
| **liquidity** | 19 | pools / events / conditions / ranking |
| **structure** | 34 | events / patterns / profiles / market_model / sequences |
| **time** | 27 | session / killzone / macro / open / range / cycle |
| **meta** | 22 | philosophy / framework / checklist / rule / narrative_tool |

**总计：135 候选概念**

---

## `pda/` PD Array 类（33）

### imbalance 子类（9）

| 候选 ID | 一句话说明 | 来源（文件 + 大致位置） |
|---|---|---|
| `FVG` | 三根 K 线结构中由快速位移造成的价格失衡区（BISI/SIBI 变体）| `pd-arrays-explained.md` §1；`advanced-ict-concepts-explained.md` Ch 5 IFVG Masterclass 前置；`ict_pd_arrays.md` #1 |
| `BISI` | Bullish FVG = Buyside Imbalance Sellside Inefficiency | `advanced-ict-concepts-explained.md` Ch 4-5；`ict_pd_arrays.md` #1 |
| `SIBI` | Bearish FVG = Sellside Imbalance Buyside Inefficiency | 同上 |
| `VOLUME_IMBALANCE` | 两根相邻蜡烛实体间的缺口（忽略影线）；HTF 更显著 | `pd-arrays-explained.md` §17；`ict_pd_arrays.md` #7 |
| `BALANCED_PRICE_RANGE` | BPR：BISI ∩ SIBI 重叠的均衡区（**定义 A**）| `pd-arrays-explained.md` §18；`ict_pd_arrays.md` #8 |
| `BPR_4_CANDLE` | BPR **定义 B**：4 根 up-down-up 蜡烛穿越同一区间（微观 SL 用）| `mentorship-2024-lec-1-15.md` Lec 11；**见 CONFLICTS #004** |
| `IMMEDIATE_REBALANCE` | Displacement → 立即回补失衡 → 继续原方向；替代 FVG 出现 | `pd-arrays-explained.md` §19；`ict_pd_arrays.md` #9 |
| `IMPLIED_FVG` | 大位移蜡烛无 gap 时，取左右影线 CE 之间区间 | `pd-arrays-explained.md` §31；`ict_pd_arrays.md` #15 |
| `HIDDEN_ORDER_BLOCK` | 两根同向蜡烛的影线重叠区（2026 新术语）| `ict_pd_arrays.md` `[NEW] Hidden Order Block (2026新)` |

### order_block_family 子类（8）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `ORDER_BLOCK` | 强位移/MSS 前最后一根反向蜡烛；与 CISD 同构关系 | `pd-arrays-explained.md` §2；`advanced-ict-concepts-explained.md` Ch 4 CISD Masterclass；`ict_pd_arrays.md` #2 |
| `VALIDATED_OB` | 后续 K 线必须突破 OB 高点才有效；MT=实体 50% | `ict-mentorship-2016-2017-sections/m04.md` Lec 4_03 |
| `MITIGATION_BLOCK` | MSS 前最后 opposing candle；= failed breaker；step-like formation | `advanced-ict-concepts-explained.md` Ch 12；`ict-mentorship-2016-2017-sections/m04.md` Lec 4_04；`ict_pd_arrays.md` #4 |
| `BREAKER_BLOCK` | 流动性扫荡 + 结构转换后的角色翻转；升级：Advanced Breaker Theory 两级流动性 + Distribution Leg | `pd-arrays-explained.md` §3；`advanced-ict-concepts-explained.md` Ch 23+27；`ict_pd_arrays.md` #3 |
| `REJECTION_BLOCK` | multi-candle wick+body zone；内含 0.25/0.5/0.75 分位；**M2 权威裁决** | `advanced-ict-concepts-explained.md` Ch 11；`ict_pd_arrays.md` #5；**见 CONFLICTS #003** |
| `RECLAIMED_BLOCK` | MMXM 反转后回踩带 Minor Displacement 的旧 OB | `ict-mentorship-2016-2017-sections/m04.md` Lec 4_07 |
| `PROPULSION_BLOCK` | 回踩 pre-existing aligned OB 的反向蜡烛；Mean Threshold 硬失效线 | `advanced-ict-concepts-explained.md` Ch 13；`ict_pd_arrays.md` #6；**见 CONFLICTS #002**（50% vs 80% body）|
| `VACUUM_BLOCK` | 跳空区被赋予虚拟 OHLC/MT；NDOG 理论底座；**M3 语义冲突** | `ict-mentorship-2016-2017-sections/m04.md` Lec 4_09；**见 CONFLICTS #011** |

### gap_family 子类（9）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `NWOG` | New Week Opening Gap：Fri close → Sun open；生命周期 5 周 | `pd-arrays-explained.md` §23；`ict-mentorship-2016-2017-sections/m01.md` Lec 1_06 |
| `NDOG` | New Day Opening Gap：17:00 close → 18:00 open；生命周期 5 天；**M1 锚点冲突** | `pd-arrays-explained.md` §23；`ict-mentorship-2016-2017-sections/m04.md`；**见 CONFLICTS #009** |
| `ORG` | Opening Range Gap：前日 16:00 close → 9:30 open；CE 70% 在 10:00 前命中率 | `pd-arrays-explained.md` §25；`mentorship-2024-lec-1-15.md` Lec 14 |
| `COMMON_GAP` | Gap 层级最低：普通缺口，通常被回填 | `advanced-ict-concepts-explained.md` Ch 8 Advanced Gap Theory |
| `BREAKAWAY_GAP` | 位移后 consolidation 内形成；**不回填**；signals speed & velocity | 同上；`ict-mentorship-2016-2017-sections/m04.md` |
| `MEASURING_GAP` | 位于价格腿 50% 中点的 FVG；用于投射 terminus | `advanced-ict-concepts-explained.md` Ch 8 |
| `EXHAUSTION_GAP` | 趋势末端缺口，快速回填 | 同上 |
| `SUSPENSION_BLOCK` | 单根位移蜡烛在 open+close 各带 VI 的悬浮区 | `pd-arrays-explained.md` §20；`ict_pd_arrays.md` #10 |
| `EVENT_HORIZON` | 两个 NWOG 的中点，价格到此处涌向最近 NWOG | `pd-arrays-explained.md` §23 Event Horizon；`ICT_Trading_Playbook.md` Part 1 #12 |

### inversion 子类（3）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `INVERSION_FVG` | 原 FVG 被 body-close 穿透后角色翻转；body=acceptance，wick=probe | `advanced-ict-concepts-explained.md` Ch 5+24；`pd-arrays-explained.md` §27 |
| `HIGH_PROBABILITY_IFVG` | IFVG 4 步模型：Stop Hunt → Diversion → Time → Targets | `advanced-ict-concepts-explained.md` Ch 24 |
| `INVERSION_BREAKER` | Breaker 失效 + HTF delivery shift + real displacement → 翻转 | `pd-arrays-explained.md` §29；`advanced-ict-concepts-explained.md` Ch 26 |

### composite 子类（4）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `REAPER_FVG` | Breaker 内 + impulsive leg 内 + discount/premium 的精密 FVG；**设计上会被穿透** | `advanced-ict-concepts-explained.md` Ch 16；Drevax 独创命名 |
| `1ST_PRESENTED_FVG` | 9:30-10:00 NY 窗口内，Raid 后第一个 displaced FVG（6 条筛选）| `advanced-ict-concepts-explained.md` Ch 21；Drevax 独创 |
| `SCOB` | Single Candle Order Block：3 根 K 线模式，K2 扫 K1 极值后收反方向 | `ict_pd_arrays.md` `[NEW] SCOB` |
| `RDRB` | Redelivered Rebalanced Price Range：两根蜡烛构成，高效交付无缺口 | `ict_pd_arrays.md` `[NEW] RDRB` |

### pda meta（其它）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `CE` | Consequent Encroachment：任何 gap 类的 50% 中点（FVG/VI/NDOG/NWOG/ORG/wick 通用）| `pd-arrays-explained.md` §17+25；`mentorship-2024-lec-1-15.md` Lec 3 |
| `MEAN_THRESHOLD` | MT：OB/PB 的 50% 中线；PB 版是硬失效线 | `mentorship-2022-notes.md` p28；`advanced-ict-concepts-explained.md` Ch 13 |
| `WICK_GRADIENT` | 日线 wick 提供的梯度参照点；每日更新 | `bias-to-execution.md` p8-10 |
| `WICK_CE` | Wick 的 Consequent Encroachment（影线 50%）| 同上 |
| `PD_ARRAY_MATRIX` | 7 层 PDA 优先级：Premium/Discount 各 7 类（Old H/L → OB → MB → BB → FVG → RB → Mitigation-Breaker-Void）| `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 6_03；`ICT_Trading_Playbook.md` Part 1 |

---

## `liquidity/` 流动性类（19）

### pools 子类（8）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `LIQUIDITY` | 挂单聚集区；价格被吸引的流动性目标（BSL/SSL 的父类） | 全 162 份共识 |
| `BSL` | Buy-Side Liquidity：Old Highs 上方的 buy stops 簇 | 全共识 |
| `SSL` | Sell-Side Liquidity：Old Lows 下方的 sell stops 簇 | 全共识 |
| `OLD_HIGH_LOW` | 历史 swing H/L（prev session/day/week/month 四级）| `ict-mentorship-2016-2017-sections/m01.md`；`pd-arrays-explained.md` §22 |
| `EQUAL_HIGHS_LOWS` | REQH/REQL：2+ 相近 swing H/L（等高诱导）；smooth vs jagged 判别 | `ict-mentorship-2016-2017-sections/m02-m03.md`；`mentorship-2024-lec-1-15.md` |
| `PDH_PDL` | Previous Day High/Low | `ICT_Trading_Playbook.md` Part 1 #11 |
| `PWH_PWL` | Previous Week High/Low | 同上 |
| `PMH_PML` | Previous Month High/Low | 同上 |

### events 子类（5）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `LIQUIDITY_SWEEP` | 价格扫除流动性池后的事件 | 全共识 |
| `STOP_HUNT` | Liquidity Raid 同义；算法先扫 stops 再反向 | 全共识 |
| `STOP_RAID` | 单次扫止损动作（Liquidity Sweep 的粒度更细）| 同上 |
| `TURTLE_SOUP` | imbalance 未 rebalance + stops 已扫 = 反转信号；2 档入场 | `advanced-ict-concepts-explained.md` Ch 10 |
| `PURGE_AND_REVERT` | 先清流动性再反向回到 HTF 目标（Breaker 宏观版）| `ict-mentorship-2016-2017-sections/m04.md` Lec 4_05/11；`mentorship-2022-notes.md` Ep 28 |

### conditions 子类（3）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `LIQUIDITY_VOID` | 宏观单边带；**LV ≠ FVG，LV 包含多个 FVG**（严格层级）| `ict-mentorship-2016-2017-sections/m01.md` Lec 1_06；`ict-mentorship-2016-2017-sections/m04.md` Lec 4_10 |
| `ENGINEERED_LIQUIDITY` | 算法刻意积累/诱导的 stop 簇 | `bias-to-execution.md` p13；`advanced-ict-concepts-explained.md` Ch 33 |
| `OPEN_FLOAT` | 当前价上下所有未平仓止损集合（STH/3M/6M/12M 四档）| `ict-mentorship-2016-2017-sections/m05a.md` |

### ranking 子类（3）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `DRAW_ON_LIQUIDITY` | DOL：价格下一步的液性目标；三类候选池（Liquidity/Imbalance/PD Array）| `advanced-ict-concepts-explained.md` Ch 2；全共识 |
| `LRLR` | Low Resistance Liquidity Run：最小阻力流动性运行 | `mentorship-2024-lec-1-15.md`；`ict-mentorship-2016-2017-sections/m01.md` |
| `HRLR` | High Resistance Liquidity Run：高阻力流动性运行 | 同上 |

---

## `structure/` 市场结构类（34）

### events 子类（8）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `MSS` | Market Structure Shift：5 步硬序（Liquidity → Displacement → PD Array → New delivery → Sequence check）| `advanced-ict-concepts-explained.md` Ch 15；全精读共识；**见 CONFLICTS #006** |
| `BOS` | Break of Structure：需 Inducement；趋势延续；与 MSS 区别 | `ict_liquidity_structure.md` BOS vs MSS vs CHOCH 节 |
| `CHOCH` | Change of Character：长期趋势反转 | 同上 |
| `DISPLACEMENT` | Energetic body-close move；三形态（Reversal/Expansion/Return to FV）；无 ATR 量化 | `ict-mentorship-2016-2017-sections/m02-m03.md`；**见 CONFLICTS #022** |
| `CISD` | Change in State of Delivery：动态事件（OB 的成立判据）；**M4 二元论权威** | `advanced-ict-concepts-explained.md` Ch 4；**见 CONFLICTS #005** |
| `JUDAS_SWING` | 9:30 典型 fake out；= Market Protraction NY 7 AM 特例；= PO3 Manipulation 阶段 | `ict-mentorship-2016-2017-sections/m01.md` Lec 1_08；`advanced-ict-concepts-explained.md` Ch 7 |
| `FAILURE_SWING` | 未突破前高即反转（Institutional Swing 仅二种之一）| `ict-mentorship-2016-2017-sections/m05a.md` |
| `INSTITUTIONAL_SWING_POINTS` | 市场反转仅两种：Breaker + Failure Swing | 同上 |

### patterns 子类（8）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `THREE_DRIVES` | 3 次驱动到达 HTF PD Array；第三次后预期 Displacement | `ict_entry_models.md` §13 |
| `MARKET_PROTRACTION` | Judas Swing 上位概念；时间敏感的诱导反向冲击；三时锚 0 GMT / 7 AM NY / 8 PM NY | `ict-mentorship-2016-2017-sections/m01.md` Lec 1_08 |
| `FOUR_CANDLE_RULE` | Swing H/L 识别：中间 K 极值高于左右各 2 根；window=2L+1+2R | `ict-mentorship-2016-2017-sections/m01.md` Lec 1_02 |
| `TGIF_RETRACEMENT` | Friday 周目标达成后的标准回撤 | `advanced-ict-concepts-explained.md` Ch 33 |
| `DEALING_RANGE` | 由 displacement 产生的 HTF 作用区间（含 swing H + swing L + EQ）| `ict-mentorship-2016-2017-sections/m04.md`；全共识 |
| `EQUILIBRIUM` | Dealing Range 的 50% 中点 | 全共识 |
| `PREMIUM` | EQ 之上半区 | 全共识 |
| `DISCOUNT` | EQ 之下半区 | 全共识 |

### profiles 子类（10）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `DAILY_PROFILE` | 基于 London session 的 3 种日内剧本父类 | `daily-profiles.md`；`advanced-ict-concepts-explained.md` Ch 32 |
| `LONDON_REV_NY_CONT` | Daily Profile #1：London Reversal > NY Continuation | 同上 |
| `NY_REVERSAL_PROFILE` | Daily Profile #2 | 同上 |
| `NY_MANIPULATION_PROFILE` | Daily Profile #3 | 同上 |
| `WEEKDAY_PROFILE` | Mon/Tue/Wed/Thu/Fri 节奏（Mon 重置 / Tue 消化 / Wed 操纵 / Thu 分发 / Fri TGIF）| `advanced-ict-concepts-explained.md` Ch 33 |
| `WEEKLY_RANGE_PROFILE` | 12 种周级形态模板（ICT 原版）；**M12 数量冲突** | `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 7_02；`ict_core_framework.md` [NEW] Weekly Profiles 12 种；**见 CONFLICTS #012** |
| `CLASSIC_EXPANSION_WEEK` | Weekly Profile 子类之一（murutrades 3 选 1）| `mastering-weekly-profiles.md` |
| `MID_WEEK_REVERSAL` | Weekly Profile 子类之一 | 同上 |
| `CONSOLIDATION_REVERSAL_WEEK` | Weekly Profile 子类之一 | 同上 |
| `MARKET_PROFILE_3_STATES` | Consolidation / Trending / Reversal 三态 | `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 6_01 |

### market_model 子类（6）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `MMXM` | ICT Market Maker Model = MMBM + MMSM 父术语（非 Exhaustion）；4 阶段 Curve | `advanced-ict-concepts-explained.md` Ch 29；**见 CONFLICTS #013** |
| `MMBM` | Market Maker Buy Model | 同上 |
| `MMSM` | Market Maker Sell Model | 同上 |
| `MMXM_4_PHASE_CURVE` | Original Consolidation → Engineering Liquidity → SMR → Distribution Leg | `advanced-ict-concepts-explained.md` Ch 29 p51 |
| `SMR` | Smart Money Reversal：MMXM Phase 3（HTF PD tap + final sweep + MSS）| 同上 |
| `SECOND_STAGE_DISTRIBUTION` | MMXM Stage-2；第一腿必须达到 SMR-to-liquidity 50% 硬门槛 | `advanced-ict-concepts-explained.md` Ch 17 |

### sequences 子类（2）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `MWD_SEQUENTIAL` | Monthly-Weekly-Daily 嵌套 PD Array 三情景 | `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 6_04/05 |
| `THE_SEQUENCE` | Top-Down 分析法：Monthly→Weekly (Seq 1) / Weekly→Daily (Seq 2) | `ict_advanced_visual_details.md` The Sequence 节 |

---

## `time/` 时间/周期类（27）

### session 子类（4）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `ASIA_SESSION` | 亚洲时段；用于构建 DOL | `ict-mentorship-2016-2017-sections/m08-m09.md` |
| `LONDON_SESSION` | 伦敦时段；常交付日内脉冲腿 | 同上 |
| `NY_SESSION` | 纽约时段；主交易区 | 同上 |
| `NY_LUNCH_WINDOW` | 12:00-13:00 NY；**回避交易** | `ICT_Trading_Playbook.md` Part 4 Step 4.1 |

### killzone 子类（6）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `KILLZONE` | 机构算法主导的高概率交易时段（父类）| `ict_execution_rules.md`；全共识 |
| `ASIA_KZ` | Asia Killzone；**时间冲突 19-21 vs 19-24 vs 20-24**；**见 CONFLICTS #018** | `ict-mentorship-2016-2017-sections/m08-m09.md`；`mentorship-2024-lec-1-15.md` Lec 5 |
| `LONDON_OPEN_KZ` | London Open Killzone：02:00-05:00 ET | `daily-profiles.md`；`mentorship-2022-notes.md` Ep 8 |
| `LONDON_CLOSE_KZ` | London Close Killzone：10:00-12:00 ET | `ict-mentorship-2016-2017-sections/m08-m09.md` |
| `NY_AM_KZ` | NY AM Killzone；**M7 时段冲突**（7:00-10:00 FX / 8:30-11:30 Index 等） | `daily-profiles.md`；`mentorship-2022-notes.md`；**见 CONFLICTS #008** |
| `NY_PM_KZ` | NY PM Killzone：13:30-16:00 ET | `ICT_Trading_Playbook.md` Part 4 Step 4.1 |

### macro 子类（9）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `MACRO_WINDOW` | 通用 Macro 时间窗（父类）；**M6 两义**（结构态 vs 时间窗）| `advanced-ict-concepts-explained.md` Ch 14；**见 CONFLICTS #007** |
| `SILVER_BULLET` | ICT Silver Bullet：3 个窗（London 03-04 / AM 10-11 / PM 14-15 ET）；最小阈值 | `advanced-ict-concepts-explained.md` Ch 6 |
| `LONDON_MACRO_233` | London Macro：02:33-03:00 ET | `ICT_Trading_Playbook.md` Part 4 Step 4.1 |
| `MACRO_850` | 8:50 Macro：08:50-09:10 ET | `ICT_Trading_Playbook.md`；`advanced-ict-concepts-explained.md` Ch 34 |
| `MACRO_950` | 9:50 Macro：09:50-10:10 ET | `bias-to-execution.md`；全共识 |
| `LUNCH_MACRO_1150` | NY Lunch Macro：11:50-12:10 ET | `ICT_Trading_Playbook.md` |
| `LUNCH_MACRO_2026` | Lunch Hour Macro（2026 版）：11:30-13:30 ET 默认；受 London close 可前移 10:30-11:30 | `mentorship-2026-lec-notes.md` |
| `PM_MACRO_150` | 1:50 PM Macro：13:50-14:10 ET | `pd-arrays-explained.md` p21；`ICT_Trading_Playbook.md` |
| `MARKET_CLOSE_MACRO_315` | Market Close Macro：15:15-15:45 ET | `ICT_Trading_Playbook.md` Part 4 Step 4.1 |

### open 子类（4）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `MIDNIGHT_OPEN` | NMO：00:00 ET；PO3 锚点 | `mentorship-2022-notes.md`；全共识 |
| `830_OPEN` | 08:30 ET Open：早盘锚点（经济数据发布时间）| `mentorship-2022-notes.md` Ep 21 |
| `930_OPEN` | 09:30 ET Open (RTH)：股指 RTH 开盘锚 | 全共识 |
| `1800_OPEN` | 18:00 ET Open：ETH 开盘（NDOG 构建端点）| `pd-arrays-explained.md` §23 |

### range 子类（5）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `FHDR` | First Hour Dealing Range：09:30-10:30 ET（日内算法 dealing range） | `mentorship-2026-lec-notes.md` |
| `OPENING_RANGE_WINDOW` | Opening Range 时间窗：09:30-10:00 ET | `mentorship-2024-lec-1-15.md` Lec 10 |
| `CBDR_WINDOW` | Central Bank Dealers Range 时间窗；**M10 时间冲突** | `ict-mentorship-2016-2017-sections/m08-m09.md`；`ict_core_framework.md`；**见 CONFLICTS #010** |
| `ASIAN_RANGE_WINDOW` | Asian Range：20:00-00:00 ET | 同上 |
| `FLOUT_WINDOW` | FLOUT：16:00-00:00 ET 整段高低 ÷ 2 | `advanced-ict-concepts-explained.md` Ch 20 |

### cycle 子类（3）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `QUARTERLY_SHIFT` | 每 3-4 个月的大型结构转向 | `ict-mentorship-2016-2017-sections/m05a.md` |
| `IPDA_TRUE_DAY` | NY 00:00-15:00 ET 全日周期 | `ict-mentorship-2016-2017-sections/m08-m09.md` |
| `POWER_OF_TIME` | "Time Precedes Price" 收尾定律 | `ict-mentorship-2016-2017-sections/m12.md` m12_04 |

---

## `meta/` 其它（22）

### philosophy 子类（5）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `ALGORITHM_IPDA` | 价格由 IPDA 驱动，非随机；100% 算法化 | `ict-mentorship-2016-2017-sections/m05a.md`；全共识 |
| `HEART_OF_PD` | IPDA 20-day 的 0.25-0.75 内圈（价格交付核心）| `advanced-ict-concepts-explained.md` Ch 33 |
| `FAIR_VALUATION` | Equilibrium + MM 视角（LV/FVG/OB）整合术语 | `ict-mentorship-2016-2017-sections/m01.md` |
| `NARRATIVE` | "where price should move"；HTF bias 的语言化表达 | `mentorship-2022-notes.md` Ep 39；全共识 |
| `CONTEXT_PRECEDES_EVERYTHING` | Breaker 入场元规则的更广义表述 | `advanced-ict-concepts-explained.md` Ch 23 |

### framework 子类（5）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `IPDA_20_DAY_RANGE` | 20 个交易日的 HH/LL + 4 象限 | `advanced-ict-concepts-explained.md` Ch 33；`bias-to-execution.md` p3 |
| `IPDA_40_DAY_RANGE` | 40 日中期窗口 | `ict-mentorship-2016-2017-sections/m05a.md`；`ict_core_framework.md` [NEW] |
| `IPDA_60_DAY_RANGE` | 60 日长期窗口 | 同上 |
| `CAST_FORWARD` | IPDA 向前投射的硬性上限 = 60 交易日 | `ict-mentorship-2016-2017-sections/m05a.md` |
| `POWER_OF_3` | PO3：Accumulation / Manipulation / Distribution；日内版 Morning/Lunch/PM | `advanced-ict-concepts-explained.md` Ch 7；`mentorship-2026-lec-notes.md`；**见 CONFLICTS #015** |

### checklist 子类（4）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `A_PLUS_ENTRY_CHECKLIST` | Drevax 4 条普适（DOL / Macro Window / Opposing liquidity / Align entry） | `advanced-ict-concepts-explained.md` Ch 34 |
| `A_PLUS_8_POINT_CHECKLIST` | Patrick Playbook 8 点清单（HTF/DOL/Time/Sweep/MSS/PDA/Zone/RR）| `ICT_Trading_Playbook.md` Part 4 Step 4.5 |
| `BIAS_TO_EXEC_5_ELEMENTS` | Drevax 5 要素（HTF 对齐 / 反向 raid / 清晰 LTF DOL / LTF DOL realign / macro 窗）| `bias-to-execution.md` p9 |
| `IOFED` | Institutional Order Flow Entry Drill：3 步清单 | `mentorship-2024-lec-1-15.md` Lec 7 |

### narrative_tool 子类（5）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `IOF` | Institutional Orderflow：HTF 方向性叙事（confirmation tool, not prediction）| `mastering-institutional-orderflow.md`；**Market Conditions Gate：trending only** |
| `SMT` | Smart Money Technique：相关市场 symmetry 破裂；**观察不是入场信号** | `advanced-ict-concepts-explained.md` Ch 9 |
| `SMT_FX_TRACK` | SMT 三轨之一：USDX vs Major FX | `ict-mentorship-2016-2017-sections/m02-m03.md` Ep 3_03 |
| `SMT_RATES_TRACK` | SMT 三轨之一：5Y/10Y/30Y T-Note 三元 | `ict-mentorship-2016-2017-sections/m11-m12.md` m11_04 |
| `SMT_INDEX_TRACK` | SMT 三轨之一：NDX/SPX/DJI 三元；ES vs NQ divergence | `mentorship-2022-notes.md` Ep 12；`bias-to-execution.md` p11 |

### rule 子类（3）

| 候选 ID | 一句话说明 | 来源 |
|---|---|---|
| `3_PD_ARRAYS_FAIL_RULE` | 3 个连续 PDA 未反应 → 立即退出并翻转 bias | `ict_pd_arrays.md` "3 PD Arrays Fail Rule" |
| `ONLY_TWO_MODES` | ICT 只交易两种模式：OTE/FV Play (Internal) + Turtle Soup (External) + Breaker 备案 | `ict-mentorship-2016-2017-sections/m11-m12.md` m12_04 |
| `TIME_FIRST_PRICE_SECOND` | Time Precedes Price 的核心陈述 | `mentorship-2022-notes.md` Ep 39；`mentorship-2024-lec-1-15.md` Lec 1 |

---

## 附注

### 候选但未建档的项（等用户 review 确认是否建档）

以下项在原材料中出现但**定位模糊 / 信息极简 / 口语化**，建议 review 决定是否建档：

1. **Event Horizon**（NWOG 相关）—— 已暂列入 gap_family，但也可视为 NWOG 的子字段而非独立概念
2. **"低垂果实 (Low-hanging fruit)"** —— 口语化表达，非正式术语，建议合并到 R:R 规则的 notes
3. **"Rocket Fuel"** —— 对"不填补 NWOG"的比喻，非概念，建议合并到 NWOG 的 notes
4. **Venom Model 2025** —— 独立 Entry Model（见 sops_inventory.md），但其三个 90 分钟窗口是否单独建为 time 概念？
5. **DXY** —— 作为过滤工具使用；是"外部数据对象"不是 ICT 概念；建议建 meta/external_reference
6. **Williams %R(10)** —— 唯一被 ICT 直接引用的传统指标；按原 Prompt "不融合传统指标"原则，建议放 `CONFLICTS.md`
7. **Cracking Correlation** —— 宏观 SMT 的变体；是否作为独立概念？建议合并到 `SMT` 下作 variant
8. **Fair Valuation** —— 与 Equilibrium 的边界不清；建议放 `conflicts.md`
9. **Market Protraction** 与 **Judas Swing** 关系（一个上位，一个下位）—— 建议各自独立建档，notes 互相引用
10. **MWD Sequential vs The Sequence** —— 两者名字相近但粒度不同，建议分建但注明关系

### 全量覆盖说明

本清单**未包含**以下原 Prompt 明确排除的内容（出现在部分材料中但按 Prompt 不建档）：

- MACD / RSI / 布林带等传统指标 → 按 Prompt "不融合传统指标"原则排除（仅 Williams %R 作为例外进 `CONFLICTS.md`）
- 加密货币特定规则（ETH/BTC）→ 按 Prompt "专注期货"排除
- Wyckoff / Elliott Wave → 按 Prompt "无关流派"排除
- MMXM Trader / Goldbach Trading 的独立变体规则 → 分支流派，不是 ICT 原生
- ML / LoRA 训练 schema → 超出范围

这些内容已在 `conflicts.md` 末尾"超出本次范围"节记录。

### 候选概念规模估算

本清单 **135 个候选概念**。按 Prompt 预估"Phase 2 产出约 80-120 个 YAML"——略多于预估，原因：项目同时纳入了 **ICT 2016-2017 原版（含 m01-m12 + charter-models 13 个模型）**+ **Drevax 独创命名（Reaper/FLOUT/30 Seconds/1st Presentation）**，覆盖面更宽。

Phase 2 可选策略：
- **A. 全量生成 135 个 YAML**（预估 40-80 分钟）
- **B. 先生成 Tier 1 核心 60 个**（全共识 + 工程化程度高的），Tier 2-3 作为后续迭代
- **C. 按 category 分批生成**（先 pda，再 time，后 structure...）

**等用户决定策略。**
