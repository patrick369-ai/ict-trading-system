# ICT 系统知识库 · 术语索引 (GLOSSARY)

- **版本**: **v2.0**(Decision #27 / Taxonomy v2.1 重构,2026-04-28)
- **作用**: 按 5 层架构 + 7 类原子分类罗列全部顶层 ID,配中英文名/别名/一句话说明/文件路径,供 Python 加载器与 LLM prompt 共用
- **不包含**: 内部 variants / states / zones (请翻父文件内对应字段);tier2 延后项
- **补充**: 18 个运行时事件名在 `events.yaml`

## ⚠️ v2.0 重构(Decision #27 / 2026-04-28)

旧分类(v1.0):`pda/` `liquidity/` `structure/` `bias/`(工程视角,按"实现需要"分)
新分类(v2.0):`gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/` `time/` + `meta/`(ICT canonical 视角,按"语义本质"分)

**5 层架构**:Layer 0 Data → Layer 1 Atoms → Layer 2 Detectors → Layer 3 SOPs → Layer 4 Engines → Layer 5 System
**关键区分**:SOP yaml = 数据(规则声明),Engine = 代码(规则执行器);一个 Engine 跑多个 SOP

详见 `/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md` + `instructions/Project_Memory_and_Strategy.md` Decision #27

---

## 1. Layer 1 Atoms(49 个 + 3 meta)

### 1.A Internal Liquidity (Gap 类) — 价格想 rebalance(10 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `FAIR_VALUE_GAP` | 公允价值缺口 | Fair Value Gap | FVG, BISI, SIBI, Imbalance | 三 K 蜡烛形成的价格缺口,由 displacement 创造 | `concepts/gap/fair_value_gap.yaml` |
| `INVERSION_FVG` | 反转 FVG | Inversion FVG | IFVG | 原 FVG 被 displacement 穿破后角色反转 | `concepts/gap/inversion_fvg.yaml` |
| `BPR` | 平衡价格区间 | Balanced Price Range | - | BISI ∩ SIBI 重叠区,或 4 candle 微观 BPR | `concepts/gap/bpr.yaml` |
| `VOLUME_IMBALANCE` | 成交量不平衡 | Volume Imbalance | VI | 单 K prev_close ≠ next_open 不连续 | `concepts/gap/volume_imbalance.yaml` |
| `NWOG` | 新一周开盘缺口 | New Week Opening Gap | NWOG | 周五 16:59 ET → 周日 18:00 ET 跨周缺口 | `concepts/gap/nwog.yaml` |
| `NDOG` | 新一日开盘缺口 | New Day Opening Gap | NDOG | 17:00 → 18:00 ET 日级 settlement 缺口 | `concepts/gap/ndog.yaml` |
| `NY_OPENING_GAP` | NY 开盘缺口 | NY Opening Gap | NYOG | (scaffold,Patrick 待澄清精确定义) | `concepts/gap/ny_opening_gap.yaml` |
| `RTH_OPENING_GAP` | RTH 开盘缺口 | RTH Opening Gap | Cash Open Gap | 09:30 ET cash open vs prior 16:00 close | `concepts/gap/rth_opening_gap.yaml` |
| `SUSPENSION_BLOCK` | 悬置块 | Suspension Block | - | 三 K 中间 K 双侧 VI 包夹 | `concepts/gap/suspension_block.yaml` |
| `LIQUIDITY_VOID` | 流动性真空 | Liquidity Void | LV | HTF 大区间低效价,FVG 宏观版 | `concepts/gap/liquidity_void.yaml` |

### 1.B Delivery State Change (CISD 家族) — Smart Money 状态切换(5 个 + 2 tier2)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `ORDER_BLOCK` | 订单块 | Order Block | OB | CISD 前最后反向蜡烛 cluster + close-through-anchor | `concepts/delivery/order_block.yaml` |
| `BREAKER_BLOCK` | 破坏块 | Breaker Block | BB | 失效 swing 翻转角色形成的反转 OB | `concepts/delivery/breaker_block.yaml` |
| `MITIGATION_BLOCK` | 减损块 | Mitigation Block | MB | MSS 前 last opposing K(从 tier2 升正式) | `concepts/delivery/mitigation_block.yaml` |
| `REJECTION_BLOCK` | 拒绝块 | Rejection Block | RB | wick + body 段拒绝区;tap-back 触发 OB nullify | `concepts/delivery/rejection_block.yaml` |
| `PROPULSION_BLOCK` | 推进块 | Propulsion Block | PB | 回踩 aligned OB 的反色蜡烛(MT=0.5 锁) | `concepts/delivery/propulsion_block.yaml` |

### 1.C Key Levels — 时间锚定 + 区间内位置(8 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `NMO` | NY 午夜开盘 | NY Midnight Opening | NMO, Midnight Open | 00:00 ET 时刻的开盘价 | `concepts/key_level/nmo.yaml` |
| `TRUE_DAY_OPEN` | 真实日开盘 | True Day Open | TDO | 18:00 ET 期货 day session boundary | `concepts/key_level/true_day_open.yaml` |
| `RTH_OPEN` | NY RTH 开盘 | NY RTH Open | Cash Open | 09:30 ET 现货时段开盘 | `concepts/key_level/rth_open.yaml` |
| `OTE_ZONE` | 最优入场区 | Optimal Trade Entry Zone | OTE | Dealing Range Fib 0.62 / 0.705 / 0.79 | `concepts/key_level/ote_zone.yaml` |
| `MEAN_THRESHOLD` | 均值阈值线 | Mean Threshold | MT | OB / Breaker / PB 的 50% 中点 | `concepts/key_level/mean_threshold.yaml` |
| `CE` | 中点等压线 | Consequent Encroachment | 50% Midpoint | 任意 gap 类的 50% 中点(派生) | `concepts/key_level/ce.yaml` |
| `DEALING_RANGE` | 交易区间 | Dealing Range | - | swing H/L 构建的操作区间 | `concepts/key_level/dealing_range.yaml` |
| `IPDA_LOOKBACK` | IPDA 回看 | IPDA Lookback | 20/40/60 Day | 用 20/40/60 交易日的 H/L 构建 | `concepts/key_level/ipda_lookback.yaml` |
| `PREMIUM_DISCOUNT` | 溢价/折价 | Premium / Discount / Equilibrium | PD | Dealing Range 上半 = Premium,下半 = Discount | `concepts/key_level/premium_discount.yaml` |

### 1.D External Liquidity — 止损池(7 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `BSL` | 买方流动性 | Buyside Liquidity | Buy Stops | Old Highs 上方堆积的买方止损池 | `concepts/external_liq/bsl.yaml` |
| `SSL` | 卖方流动性 | Sellside Liquidity | Sell Stops | Old Lows 下方堆积的卖方止损池 | `concepts/external_liq/ssl.yaml` |
| `EQUAL_HIGHS_LOWS` | 相对等高/等低 | Equal Highs / Equal Lows | EQH, EQL, REQH, REQL | 2+ 相近 swing H/L,高密度流动性 | `concepts/external_liq/equal_highs_lows.yaml` |
| `HTF_KEY_LEVELS` | HTF 关键水平 | HTF Key Levels | PDH, PDL, PWH, PWL, PMH, PML | Prior Day/Week/Month 的 H/L | `concepts/external_liq/htf_key_levels.yaml` |
| `M90_HIGH_LOW` | M90 周期 H/L | M90 High/Low | 90-min Cycle H/L | 90-min cycle 内极值,短期 stop pool | `concepts/external_liq/m90_high_low.yaml` |
| `DRAW_ON_LIQUIDITY` | 流动性吸引 | Draw on Liquidity | DOL | 价格最可能到达的下一流动性目标(派生) | `concepts/external_liq/draw_on_liquidity.yaml` |

### 1.F1 Events — 运行时事件(7 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `MSS` | 市场结构转换 | Market Structure Shift | M.S.S | 反向 displacement 突破 swing(5 步硬序) | `concepts/event/mss.yaml` |
| `BOS` | 结构突破 | Break of Structure | BOS | 同向 displacement 突破 swing(continuation) | `concepts/event/bos.yaml` |
| `CISD` | 交付状态转换 | Change in State of Delivery | CISD | body close through 对向 swing 的事件 | `concepts/event/cisd.yaml` |
| `LIQUIDITY_SWEEP` | 流动性扫荡 | Liquidity Sweep | Stop Hunt, Stop Raid | 价格扫流动性池(Stop Hunt / Stop Raid 是 variants) | `concepts/event/liquidity_sweep.yaml` |
| `DISPLACEMENT` | 位移 | Displacement | Energetic Move | close-through-anchor.open 纯几何 | `concepts/event/displacement.yaml` |
| `SMT_DIVERGENCE` | SMT 分歧 | SMT Divergence | SMT | 多品种 correlation divergence;**NOT trade signal** | `concepts/event/smt_divergence.yaml` |
| `INDUCEMENT` | 诱导 | Inducement | IDM | MSS 前小 swing 诱导,事后识别 | `concepts/event/inducement.yaml` |

### 1.F2 Narrative 叙事框架 — 多 atom 组合的市场剧本(7 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `MMBM` | 做市商买入模型 | Market Maker Buy Model | MMBM | 4 阶段 accumulation→SMR→distribution(bullish) | `concepts/narrative/mmbm.yaml` |
| `MMSM` | 做市商卖出模型 | Market Maker Sell Model | MMSM | MMBM 镜像;bullish→bearish 翻转剧本 | `concepts/narrative/mmsm.yaml` |
| `MMXM` | 做市商 XM 模型 | Market Maker XM | MMxM | MMBM + MMSM 父概念,4 阶段 | `concepts/narrative/mmxm.yaml` |
| `POWER_OF_3` | 三段论 | Power of 3 | PO3, AMD | Accumulation / Manipulation / Distribution | `concepts/narrative/power_of_3.yaml` |
| `WEEKLY_RANGE_PROFILE` | 周级区间剧本 | Weekly Range Profile | - | 12 种周级交付剧本 (I-XII) | `concepts/narrative/weekly_range_profile.yaml` |
| `WEEKLY_PROFILE` | 周 Profile | Weekly Profile | - | 12 weekly profile 分支(LLM 推理) | `concepts/narrative/weekly_profile.yaml` |
| `DAILY_CANDLE_THEORY` | 日 K 线理论 | Daily Candle Theory | Daily Profile | LLM 推理日内 narrative | `concepts/narrative/daily_candle_theory.yaml` |

### 1.F3 Time — 时间窗 gates(2 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `KILLZONE` | 杀戮时段 | Killzone | KZ | 高波动交付窗(Asia / London / NY AM/PM) | `concepts/time/killzone.yaml` |
| `MACRO_WINDOW` | Macro 窗口 | Macro Window | - | KZ 内 90-min 子窗(8 个) | `concepts/time/macro_window.yaml` |

### 1.F4 Foundation Atoms — 体系底座(1 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `SWING_POINT` | 摆动点 | Swing Point | Swing High, Swing Low, Pivot | N-bar pivot;所有 swing-based 概念依赖 | `concepts/event/swing_point.yaml` |

### 1.Meta — 项目级 meta 概念(2 个)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `DXY_EXTERNAL_REFERENCE` | DXY 外部参照 | DXY External Reference | DXY | 美元指数;Index/Metals/Energy 方向性对照 | `concepts/meta/dxy_external_reference.yaml` |
| `INTERMARKET_ANALYSIS` | 跨市场分析 | Intermarket Analysis | - | Stocks/Bonds/Commodities/Currencies 相关性分析 | `concepts/meta/intermarket_analysis.yaml` |

---

## 2. Layer 3 SOPs(31 个)

### 2.1 Bias Analysis (5)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `MONTHLY_BIAS_SOP` | 月度偏见分析 | 每月 1 日 00:00 ET | hybrid | step 1-3 代码,step 4-5 LLM 叙事化 | `sops/bias/monthly_bias.yaml` |
| `WEEKLY_BIAS_SOP` | 周度偏见分析 | 每周日 17:00 ET | hybrid | step 1-2-4-5 代码,step 3-6 LLM 叙事化 | `sops/bias/weekly_bias.yaml` |
| `DAILY_BIAS_SOP` | 每日偏见分析 | 每日 06:00 ET | llm_primary | 8 个 decision step 由 LLM prompt 执行 | `sops/bias/daily_bias.yaml` |
| `SESSION_BIAS_SOP` | 会话偏见分析 | 每个 Killzone 前 5min | hybrid | 聚焦单个 killzone 内的 bias 精化 | `sops/bias/session_bias.yaml` |
| `INTRADAY_PROFILE_BIAS_SOP` | 日内剧本偏见 | 每日 07:00 ET | code_primary | 匹配当日 Daily Profile | `sops/bias/intraday_profile_bias.yaml` |

### 2.2 Analysis (12,含 Trading Plan 新加)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `IPDA_LOOKBACK_SOP` | IPDA 回看计算 | NEW_HTF_CANDLE_CLOSED | code_primary | 纯代码计算 20/40/60 日 H/L | `sops/analysis/ipda_lookback.yaml` |
| `KEY_LEVEL_MARKING_SOP` | 关键水平标记 | NEW_HTF_CANDLE_CLOSED | code_primary | PDH/PDL/PWH/PWL/PMH/PML + NWOG/NDOG | `sops/analysis/key_level_marking.yaml` |
| `WICK_GRADIENT_SOP` | 影线梯度分析 | RTH 收盘后 30min | code_primary | 前日 wick gradient 计算 | `sops/analysis/wick_gradient.yaml` |
| `HTF_PDA_DETECTION_SOP` | HTF PDA 检测 | NEW_HTF_CANDLE_CLOSED | code_primary | M/W/D/4H/1H 多 TF 并行扫描 | `sops/analysis/htf_pda_detection.yaml` |
| `LIQUIDITY_SWEEP_DETECTION_SOP` | 流动性扫荡检测 | NEW_LTF_CANDLE_CLOSED | code_primary | 事件驱动,emit LIQUIDITY_SWEEP_EVENT | `sops/analysis/liquidity_sweep_detection.yaml` |
| `MSS_DETECTION_SOP` | MSS 检测 | NEW_BAR_CLOSED | code_primary | 5 步硬序验证;emit MSS_EVENT(同时输出 BOS) | `sops/analysis/mss_detection.yaml` |
| `CISD_DETECTION_SOP` | CISD 检测 | NEW_BAR_CLOSED | code_primary | body close through 判据;emit CISD_EVENT | `sops/analysis/cisd_detection.yaml` |
| `DISPLACEMENT_DETECTION_SOP` | 位移检测 | NEW_BAR_CLOSED | code_primary | 纯几何 close-through-anchor;emit DISPLACEMENT_EVENT | `sops/analysis/displacement_detection.yaml` |
| `MMXM_PHASE_TRACKING_SOP` | MMXM 阶段追踪 | NEW_HTF_CANDLE_CLOSED | hybrid | Phase 识别代码,叙事 LLM | `sops/analysis/mmxm_phase_tracking.yaml` |
| `DXY_FILTER_SOP` | DXY 过滤 | NEW_HTF_CANDLE_CLOSED | code_primary | Index 辅助,Metals 必查,Energy 辅助 | `sops/analysis/dxy_filter.yaml` |
| `SMT_DIVERGENCE_SOP` | SMT 分歧检测 | NEW_LTF_CANDLE_CLOSED | code_primary | **SMT is NOT trade signal** | `sops/analysis/smt_divergence.yaml` |
| `ECONOMIC_CALENDAR_SCAN_SOP` | 经济日历扫描 | 每日 05:00 ET | code_primary | 外部 API | `sops/analysis/economic_calendar_scan.yaml` |
| `TRADING_PLAN_SYNTHESIS_SOP` ⭐NEW | 当日 plan 合成 | 每日 08:00 ET / BIAS_UPDATED | hybrid(LLM+code) | Phase 8 主任务,聚合 Bias+Confluence+经济日历+IPDA → 当日 plan | `sops/analysis/trading_plan_synthesis.yaml` |

### 2.3 Entry Models (8 MVP — Patrick 2026-04-28 lock,E2/E3 待确认延后)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `ICT_2022_ENTRY_SOP` | ICT 2022 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | **核心序列缺一不可** | `sops/entry/ict_2022.yaml` |
| `UNICORN_ENTRY_SOP` | 独角兽入场 | NEW_LTF_CANDLE_CLOSED | code_primary | FVG ∩ Breaker overlap | `sops/entry/unicorn.yaml` |
| `OTE_ENTRY_SOP` | OTE 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | 62/70.5/79 三档 | `sops/entry/ote.yaml` |
| `SILVER_BULLET_SOP` | 银弹入场 | TIME_WINDOW_ENTERED | code_primary | 三窗(London/AM/PM) | `sops/entry/silver_bullet.yaml` |
| `TURTLE_SOUP_ENTRY_SOP` | 龟汤入场 | LIQUIDITY_SWEEP_EVENT | code_primary | sweep 后未到 CE | `sops/entry/turtle_soup.yaml` |
| `IFVG_ENTRY_SOP` | IFVG 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | IFVG 四要素 | `sops/entry/ifvg.yaml` |
| `VENOM_MODEL_SOP` | Venom 入场 | TIME_WINDOW_ENTERED | code_primary | 2025 新模型 | `sops/entry/venom.yaml` |
| `OSOK_ENTRY_SOP` | OSOK 每周一笔 | NEW_LTF_CANDLE_CLOSED | code_primary | CPM_09 50-75 pip/周 | `sops/entry/osok.yaml` |

### 2.4 Management (3)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `RISK_GATE_SOP` | 风控闸门 | TRADE_SIGNAL_GENERATED | code_primary | 内嵌 DAILY_LOSS_LIMIT | `sops/management/risk_gate.yaml` |
| `POSITION_SIZING_SOP` | 仓位计算 | RISK_GATE_PASSED | code_primary | floor(account_risk / sl_dollars) | `sops/management/position_sizing.yaml` |
| `TRADE_MANAGEMENT_SOP` | 订单管理 | NEW_TICK / NEW_BAR / ORDER_* | code_primary | 4 strategies + 4 trailing + 5 invalidation | `sops/management/trade_management.yaml` |

### 2.5 Review (2)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `POST_TRADE_REVIEW_SOP` | 交易后复盘 | TRADE_CLOSED / STOPPED_OUT / INVALIDATED | hybrid | 每笔 trade 结束后运行 | `sops/review/post_trade_review.yaml` |
| `DAILY_REVIEW_SOP` | 每日复盘 | 每日 16:15 ET | hybrid | RTH 收盘后 15 分钟 | `sops/review/daily_review.yaml` |

---

## 3. Layer 4 Engines(8 个 — Decision #27 显式化)

| Engine | Phase | 跑哪些 SOP | 主要职责 |
|---|---|---|---|
| **Bias Engine** | Phase 7 | `bias/*` 5 个 + `analysis/htf_narrative` | LLM 驱动 Daily/Weekly/Session bias |
| **Confluence Engine** | Phase 5 | `analysis/htf_pda_detection` + `analysis/{cisd,displacement,mmxm,dxy,smt,liquidity,profile}_*` | 多信号打分 → entry-eligible setup |
| **Trading Plan Synthesizer** | Phase 8 | `analysis/trading_plan_synthesis` + `analysis/economic_calendar_scan` + `analysis/ipda_lookback` | LLM 合成当日 plan |
| **Entry Engine** | Phase 6 | `entry/*` 8 个 MVP | 跑 entry models,emit TRADE_SIGNAL |
| **Risk Manager** | Phase 10 | `management/risk_gate` + `management/position_sizing` | 信号 → 风控 → qty 计算 |
| **Position Manager** | Phase 10 | `management/trade_management` | order lifecycle / SL/TP/BE |
| **Review Engine** | Phase 13 | `review/*` 2 个 | 复盘 |
| **Notification / Schedule / Observer** | Phase 11-13 | (基础设施,跨 SOP 调度) | 飞书 / cron / observer |

---

## 4. 内部层结构速查 (不在本索引中,请翻父文件)

| 父 ID | 子层类型 | 子 ID 示例 |
|---|---|---|
| `FAIR_VALUE_GAP` | variants | `BISI`, `SIBI` |
| `BPR` | variants | `BPR_REGION`, `BPR_4_CANDLE` |
| `VOLUME_IMBALANCE` | variants | `BULLISH_VI`, `BEARISH_VI` |
| `ORDER_BLOCK` | formation_type | `UNCLASSIFIED`(默认), `REVERSAL`, `CONTINUATION`(Phase 4 backfill) |
| `OBState` | state | `ACTIVE`, `TESTED`, `VALIDATED`, `BROKEN`(Decision #25 删 MITIGATED) |
| `HTF_KEY_LEVELS` | variants | `PDH_PDL`, `PWH_PWL`, `PMH_PML` |
| `PREMIUM_DISCOUNT` | zones | `PREMIUM`, `DISCOUNT`, `EQUILIBRIUM` |
| `WEEKLY_RANGE_PROFILE` | variants | `I_CLASSIC_TUESDAY_LOW` … `XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL` (12) |
| `KILLZONE` | variants | `ASIA_KZ`, `LONDON_OPEN_KZ`, `NY_AM_KZ`, `NY_PM_KZ`, `NY_LUNCH_WINDOW`, etc |
| `MACRO_WINDOW` | variants | `MACRO_233`, `MACRO_850`, `MACRO_950`, `MACRO_1050`, etc(8 个 90-min 窗) |
| `IPDA_LOOKBACK` | variants | `IPDA_20_DAY`, `IPDA_40_DAY`, `IPDA_60_DAY` |
| `DISPLACEMENT` | variants | `EXPANSION_DISPLACEMENT`, `REVERSAL_DISPLACEMENT`, `RETURN_TO_FV_DISPLACEMENT` |
| `LIQUIDITY_SWEEP` | variants | `LIQUIDITY_SWEEP_GENERIC`, `STOP_HUNT`, `STOP_RAID` |
| `INDUCEMENT` | variants | `BULLISH_INDUCEMENT`, `BEARISH_INDUCEMENT` |
| `SWING_POINT` | variants | `SWING_HIGH`, `SWING_LOW` |
| `MMXM` / `MMBM` / `MMSM` | stages | `STAGE_1_ACCUMULATION`, `STAGE_2_ENGINEERING`, `STAGE_3_SMR`, `STAGE_4_DISTRIBUTION` |
| `SMT_DIVERGENCE` | tracks | `SMT_FX_TRACK`, `SMT_INDEX_TRACK`, `SMT_RATES_TRACK` |
| `INTERMARKET_ANALYSIS` | categories | `STOCKS`, `BONDS`, `COMMODITIES`, `CURRENCIES` |

---

## 5. 冲突裁决锁定项速查 (locked)

| 冲突 # | 参数 | 值 | 文件 |
|---|---|---|---|
| #002 | `PROPULSION_BLOCK.mean_threshold` | **0.5** (body) | `concepts/delivery/propulsion_block.yaml` |
| #012 | `WEEKLY_RANGE_PROFILE.variants` count | **12** | `concepts/narrative/weekly_range_profile.yaml` |
| #019-r1 | OB Reversal/Continuation 分类延后 Phase 4 | UNCLASSIFIED 默认 | `concepts/delivery/order_block.yaml` v1.2+ |
| #022 | `DISPLACEMENT` 判据 | 纯几何 close-through-anchor.open | `concepts/event/displacement.yaml` |
| #024 | `OTE_ZONE.ote_bounds` | **[0.62, 0.79]** + sweet 0.705 | `concepts/key_level/ote_zone.yaml` |
| #033 | 战略 pivot Pine→Python 全栈 | locked | (Decision #26) |
| #034 | OB Pine 候选风险 | locked partial | `concepts/delivery/order_block.yaml` |
| #035 | Taxonomy v2.1 全栈重构 | locked | (Decision #27,本 GLOSSARY v2.0) |

任何 `locked: true` 参数不得在消费端重写,Phase 4 加载器应校验。

---

## 版本历史

- v1.0 (2026-04-22):Phase 2 初版,34 concepts + 30 SOPs
- **v2.0 (2026-04-28)**:Decision #27 / Taxonomy v2.1 重构 — 7 类 atoms 明确 + 5 层架构显式 + 14 新 atom + Trading Plan SOP + Stop Hunt 作 LS variant + Layer 4 Engine 8 个明确;~50 atoms + 31 SOPs
