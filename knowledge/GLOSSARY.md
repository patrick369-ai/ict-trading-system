# ICT 系统知识库 · 术语索引 (GLOSSARY)

- **版本**: Phase 2 v1.0
- **作用**: 按字母序罗列全部 64 个顶层 ID (34 concepts + 30 SOPs),配中英文名/别名/一句话说明/文件路径,供 Python 加载器与 LLM prompt 共用
- **不包含**: 内部 variants / states / zones (请翻父文件内对应字段);tier2 延后项 (参见 `COVERAGE.md`)
- **补充**: 18 个运行时事件名在 `events.yaml`

---

## 1. Concepts (34)

### 1.1 PD Arrays & Reference Levels (9)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `BREAKER_BLOCK` | 破坏块 | Breaker Block | BB, Breaker | 失效 swing 翻转角色形成的反转 OB;流动性扫 + 反向 displacement + MSS 三步合一。 | `concepts/pda/breaker_block.yaml` |
| `CE` | 中点等压线 | Consequent Encroachment | 50% Midpoint | 任意 gap 类 PD Array 的 50% 中点;高概率反应位的通用参考。 | `concepts/pda/ce.yaml` |
| `FVG` | 公允价值缺口 | Fair Value Gap | BISI, SIBI, Imbalance | 三 K 蜡烛形成的价格缺口,由 displacement 创造;ICT 体系中最核心的 PD Array 之一。 | `concepts/pda/fair_value_gap.yaml` |
| `INVERSION_FVG` | 反转 FVG | Inversion FVG | IFVG | 原 FVG 被 displacement 穿破后,其角色从 S/R 反转为对向 S/R。 | `concepts/pda/inversion_fvg.yaml` |
| `MEAN_THRESHOLD` | 均值阈值线 | Mean Threshold | MT, 50% Body | OB / Breaker / PB 的 body 50% 硬失效线。 | `concepts/pda/mean_threshold.yaml` |
| `ORDER_BLOCK` | 订单块 | Order Block | OB | CISD 前最后一根反向蜡烛;ICT 体系的结构级 PD Array。 | `concepts/pda/order_block.yaml` |
| `OTE_ZONE` | 最优交易入场区 | Optimal Trade Entry Zone | OTE | Fib 62/70.5/79 区间;MVP 采纳"62-79"区间定义 (冲突 #024 裁决)。 | `concepts/pda/ote_zone.yaml` |
| `PROPULSION_BLOCK` | 推进块 | Propulsion Block | PB | 回踩到 aligned OB 的反色蜡烛;执行工具,50% body 硬失效 (冲突 #002 裁决)。 | `concepts/pda/propulsion_block.yaml` |
| `UNICORN_MODEL` | 独角兽模型 | Unicorn Model | Unicorn | FVG 与 Breaker 叠合的 overlap zone;精准回踩入场。 | `concepts/pda/unicorn_model.yaml` |

### 1.2 Liquidity (7)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `BSL` | 买方流动性 | Buyside Liquidity | Buy Stops | Old Highs 上方堆积的买方止损池。 | `concepts/liquidity/bsl.yaml` |
| `DRAW_ON_LIQUIDITY` | 流动性吸引 | Draw on Liquidity | DOL | 价格最可能到达的下一个流动性目标;所有入场决策的基础。 | `concepts/liquidity/draw_on_liquidity.yaml` |
| `EQUAL_HIGHS_LOWS` | 相对等高/等低 | Equal Highs / Equal Lows | EQH, EQL, REQH, REQL | 2 个或以上相近 swing H/L;形成高密度流动性诱导点。 | `concepts/liquidity/equal_highs_lows.yaml` |
| `HTF_KEY_LEVELS` | HTF 关键水平 | HTF Key Levels | PDH, PDL, PWH, PWL, PMH, PML | Prior Day/Week/Month 的 H/L,是 BSL/SSL 的时间分级具体化。 | `concepts/liquidity/htf_key_levels.yaml` |
| `LIQUIDITY_SWEEP` | 流动性扫荡 | Liquidity Sweep | Stop Hunt, Stop Raid | 价格触及/穿破 swing level 触发止损;反向 displacement 需配合才算有效。 | `concepts/liquidity/liquidity_sweep.yaml` |
| `LIQUIDITY_VOID` | 流动性真空 | Liquidity Void | LV | 多根连续同向 K 线形成的大区间低效价;HTF 宏观版 FVG。 | `concepts/liquidity/liquidity_void.yaml` |
| `SSL` | 卖方流动性 | Sellside Liquidity | Sell Stops | Old Lows 下方堆积的卖方止损池。 | `concepts/liquidity/ssl.yaml` |

### 1.3 Structure & Events (11)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `CISD` | 交付状态转换 | Change in State of Delivery | CISD, IFVG-CISD | body close through 对向 swing 的事件;OB 的成立判据 (冲突 #005)。 | `concepts/structure/cisd.yaml` |
| `DEALING_RANGE` | 交易区间 | Dealing Range | - | 由 swing H/L 构成的操作区间;Premium/Discount 分区的基准。 | `concepts/structure/dealing_range.yaml` |
| `DISPLACEMENT` | 位移 | Displacement | - | 突然的、有能量的单向推动;量化判据 1.5×ATR (冲突 #022)。 | `concepts/structure/displacement.yaml` |
| `IPDA_LOOKBACK` | IPDA 回看 | IPDA Lookback | 20/40/60 Day | 用 20/40/60 交易日的 H/L 构建的 Dealing Range。 | `concepts/structure/ipda_lookback.yaml` |
| `MMBM` | 做市商买入模型 | Market Maker Buy Model | MMBM | 4 阶段 accumulation→SMR→distribution 的买入剧本 (bullish)。 | `concepts/structure/mmbm.yaml` |
| `MMSM` | 做市商卖出模型 | Market Maker Sell Model | MMSM | MMBM 的镜像;bullish → bearish 翻转剧本。 | `concepts/structure/mmsm.yaml` |
| `MMXM` | 做市商 XM 模型 | Market Maker XM | MMxM | MMBM + MMSM 的父模型;4 阶段 (Consolidation / Engineering / SMR / Distribution)。 | `concepts/structure/mmxm.yaml` |
| `MSS` | 市场结构转换 | Market Structure Shift | M.S.S | 严格 5 步硬序 (Advanced Ch 15);必须伴随 displacement + HTF narrative 对齐。 | `concepts/structure/mss.yaml` |
| `POWER_OF_3` | 三段论 | Power of 3 | PO3, AMD | Accumulation / Manipulation / Distribution 三段日内/4H 周期模型。 | `concepts/structure/power_of_3.yaml` |
| `PREMIUM_DISCOUNT` | 溢价/折价 | Premium / Discount / Equilibrium | PD | Dealing Range 上半 = Premium,下半 = Discount,50% = Equilibrium。 | `concepts/structure/premium_discount.yaml` |
| `WEEKLY_RANGE_PROFILE` | 周级区间剧本 | Weekly Range Profile | - | 12 种周级交付剧本 (I-XII) (冲突 #012)。 | `concepts/structure/weekly_range_profile.yaml` |

### 1.4 Time (4)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `KILLZONE` | 杀戮时段 | Killzone | KZ | 高波动交付窗 (London/NY AM/NY PM/Asia) 的集合。 | `concepts/time/killzone.yaml` |
| `MACRO_WINDOW` | Macro 窗口 | Macro Window | - | Killzone 内的精细高概率子窗 (如 09:50, 10:50)。 | `concepts/time/macro_window.yaml` |
| `NDOG` | 新一日开盘缺口 | New Day Opening Gap | NDOG | 前一日 17:00 收盘到当日 18:00 开盘的日级缺口;24H 日历交易品种。 | `concepts/time/ndog.yaml` |
| `NWOG` | 新一周开盘缺口 | New Week Opening Gap | NWOG | 周五 17:00 到周日 18:00 之间的周级开盘缺口。 | `concepts/time/nwog.yaml` |

### 1.5 Meta (3)

| ID | 中文名 | English Name | 别名 | 一句话定义 | 文件 |
|---|---|---|---|---|---|
| `DXY_EXTERNAL_REFERENCE` | DXY 外部参照 | DXY External Reference | DXY | 美元指数;Index/Metals/Energy 的方向性对照参考。 | `concepts/meta/dxy_external_reference.yaml` |
| `INTERMARKET_ANALYSIS` | 跨市场分析 | Intermarket Analysis | - | Stocks / Bonds / Commodities / Currencies 四大类的相关性分析框架。 | `concepts/meta/intermarket_analysis.yaml` |
| `SMT_DIVERGENCE` | SMT 分歧 | SMT Divergence | SMT | 相关性对照品间的背离;confirmation 工具,不是入场信号 (Advanced Ch 9)。 | `concepts/meta/smt_divergence.yaml` |

---

## 2. SOPs (30)

### 2.1 Bias Analysis (5)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `MONTHLY_BIAS_SOP` | 月度偏见分析 | 每月 1 日 00:00 ET | hybrid | step 1-3 代码,step 4-5 LLM 叙事化 | `sops/bias/monthly_bias.yaml` |
| `WEEKLY_BIAS_SOP` | 周度偏见分析 | 每周日 17:00 ET | hybrid | step 1-2-4-5 代码,step 3-6 LLM 叙事化 | `sops/bias/weekly_bias.yaml` |
| `DAILY_BIAS_SOP` | 每日偏见分析 | 每日 06:00 ET | llm_primary | 8 个 decision step 由 LLM prompt 执行,代码准备 context | `sops/bias/daily_bias.yaml` |
| `SESSION_BIAS_SOP` | 会话偏见分析 | 每个 Killzone 前 5min | hybrid | 聚焦单个 killzone 内的 bias 精化 | `sops/bias/session_bias.yaml` |
| `INTRADAY_PROFILE_BIAS_SOP` | 日内剧本偏见 | 每日 07:00 ET | code_primary | 匹配当日 Daily Profile (LR-NYC / NYR / NYM) | `sops/bias/intraday_profile_bias.yaml` |

### 2.2 Analysis (12)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `IPDA_LOOKBACK_SOP` | IPDA 回看计算 | NEW_HTF_CANDLE_CLOSED | code_primary | 纯代码计算 20/40/60 日 H/L | `sops/analysis/ipda_lookback.yaml` |
| `KEY_LEVEL_MARKING_SOP` | 关键水平标记 | NEW_HTF_CANDLE_CLOSED | code_primary | PDH/PDL/PWH/PWL/PMH/PML + NWOG/NDOG | `sops/analysis/key_level_marking.yaml` |
| `WICK_GRADIENT_SOP` | 影线梯度分析 | RTH 收盘后 30min | code_primary | 前日 wick gradient 计算 | `sops/analysis/wick_gradient.yaml` |
| `HTF_PDA_DETECTION_SOP` | HTF PDA 检测 | NEW_HTF_CANDLE_CLOSED | code_primary | M/W/D/4H/1H 多 TF 并行扫描 | `sops/analysis/htf_pda_detection.yaml` |
| `LIQUIDITY_SWEEP_DETECTION_SOP` | 流动性扫荡检测 | NEW_LTF_CANDLE_CLOSED | code_primary | 事件驱动,emit LIQUIDITY_SWEEP_EVENT | `sops/analysis/liquidity_sweep_detection.yaml` |
| `MSS_DETECTION_SOP` | MSS 检测 | NEW_BAR_CLOSED | code_primary | 5 步硬序验证;emit MSS_EVENT | `sops/analysis/mss_detection.yaml` |
| `CISD_DETECTION_SOP` | CISD 检测 | NEW_BAR_CLOSED | code_primary | body close through 判据;emit CISD_EVENT | `sops/analysis/cisd_detection.yaml` |
| `DISPLACEMENT_DETECTION_SOP` | 位移检测 | NEW_BAR_CLOSED | code_primary | 1.5×ATR 量化 (冲突 #022);emit DISPLACEMENT_EVENT | `sops/analysis/displacement_detection.yaml` |
| `MMXM_PHASE_TRACKING_SOP` | MMXM 阶段追踪 | NEW_HTF_CANDLE_CLOSED | hybrid | Phase 识别代码,叙事 LLM | `sops/analysis/mmxm_phase_tracking.yaml` |
| `DXY_FILTER_SOP` | DXY 过滤 | NEW_HTF_CANDLE_CLOSED | code_primary | Index 辅助,Metals 必查,Energy 辅助 | `sops/analysis/dxy_filter.yaml` |
| `SMT_DIVERGENCE_SOP` | SMT 分歧检测 | NEW_LTF_CANDLE_CLOSED | code_primary | **SMT is NOT trade signal** (Ch 9 铁律) | `sops/analysis/smt_divergence.yaml` |
| `ECONOMIC_CALENDAR_SCAN_SOP` | 经济日历扫描 | 每日 05:00 ET | code_primary | 外部 API (Forex Factory 等) | `sops/analysis/economic_calendar_scan.yaml` |

### 2.3 Entry Models (8)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `ICT_2022_ENTRY_SOP` | ICT 2022 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | **核心序列缺一不可** (5EM p6) | `sops/entry/ict_2022.yaml` |
| `UNICORN_ENTRY_SOP` | 独角兽入场 | NEW_LTF_CANDLE_CLOSED | code_primary | FVG ∩ Breaker overlap | `sops/entry/unicorn.yaml` |
| `OTE_ENTRY_SOP` | OTE 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | 62/70.5/79 三档 (冲突 #024) | `sops/entry/ote.yaml` |
| `SILVER_BULLET_SOP` | 银弹入场 | TIME_WINDOW_ENTERED | code_primary | 三窗 (London/AM/PM);**SOP 自身即 SILVER_BULLET 概念定义** | `sops/entry/silver_bullet.yaml` |
| `TURTLE_SOUP_ENTRY_SOP` | 龟汤入场 | LIQUIDITY_SWEEP_EVENT | code_primary | sweep 后未到 CE;**SOP 自身即 TURTLE_SOUP 概念定义** | `sops/entry/turtle_soup.yaml` |
| `IFVG_ENTRY_SOP` | IFVG 入场 | NEW_LTF_CANDLE_CLOSED | code_primary | IFVG 四要素 (Ch 24) | `sops/entry/ifvg.yaml` |
| `VENOM_MODEL_SOP` | Venom 入场 | TIME_WINDOW_ENTERED | code_primary | 2025 新模型 (Advanced) | `sops/entry/venom.yaml` |
| `OSOK_ENTRY_SOP` | OSOK 每周一笔 | NEW_LTF_CANDLE_CLOSED | code_primary | CPM_09 Model #9 目标 50-75 pip/周 | `sops/entry/osok.yaml` |

### 2.4 Management (3)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `RISK_GATE_SOP` | 风控闸门 | TRADE_SIGNAL_GENERATED | code_primary | 内嵌 DAILY_LOSS_LIMIT;2% / trade 锁定 | `sops/management/risk_gate.yaml` |
| `POSITION_SIZING_SOP` | 仓位计算 | RISK_GATE_PASSED | code_primary | Pos = floor(account_risk / sl_dollars) | `sops/management/position_sizing.yaml` |
| `TRADE_MANAGEMENT_SOP` | 订单管理 | NEW_TICK / NEW_BAR / ORDER_* | code_primary | 4 strategies + 4 trailing + 5 global_invalidation | `sops/management/trade_management.yaml` |

### 2.5 Review (2)

| ID | 中文名 | Trigger | Executor | 说明 | 文件 |
|---|---|---|---|---|---|
| `POST_TRADE_REVIEW_SOP` | 交易后复盘 | TRADE_CLOSED / STOPPED_OUT / INVALIDATED | hybrid | 每笔 trade 结束后运行 | `sops/review/post_trade_review.yaml` |
| `DAILY_REVIEW_SOP` | 每日复盘 | 每日 16:15 ET | hybrid | RTH 收盘后 15 分钟;输出到 Weekly/Monthly | `sops/review/daily_review.yaml` |

---

## 3. 内部层结构速查 (不在本索引中,请翻父文件)

| 父 ID | 子层类型 | 子 ID 示例 |
|---|---|---|
| `FVG` | variants | `BISI`, `SIBI` |
| `HTF_KEY_LEVELS` | variants | `PDH_PDL`, `PWH_PWL`, `PMH_PML` |
| `PREMIUM_DISCOUNT` | zones | `PREMIUM`, `DISCOUNT`, `EQUILIBRIUM` |
| `WEEKLY_RANGE_PROFILE` | variants | `I_CLASSIC_TUESDAY_LOW` … `XII_WEDNESDAY_WEEKLY_BEARISH_REVERSAL` (12) |
| `KILLZONE` | variants | `ASIA_KZ`, `LONDON_OPEN_KZ`, `LONDON_CLOSE_KZ`, `NY_AM_KZ`, `NY_PM_KZ`, `NY_LUNCH_WINDOW`, `NFP_PRE_RELEASE`, `FOMC_WINDOW` |
| `MACRO_WINDOW` | variants | `LONDON_MACRO_233`, `MACRO_850`, `MACRO_950`, `MACRO_1050`, `NY_LUNCH_MACRO_1150`, `LUNCH_HOUR_MACRO_2026`, `PM_MACRO_150`, `MARKET_CLOSE_MACRO_315` |
| `IPDA_LOOKBACK` | variants | `IPDA_20_DAY`, `IPDA_40_DAY`, `IPDA_60_DAY` |
| `DISPLACEMENT` | variants | `EXPANSION_DISPLACEMENT`, `REVERSAL_DISPLACEMENT`, `RETURN_TO_FV_DISPLACEMENT` |
| `LIQUIDITY_SWEEP` | variants | `LIQUIDITY_SWEEP_GENERIC`, `STOP_HUNT`, `STOP_RAID` |
| `MMXM` / `MMBM` / `MMSM` | stages | `STAGE_1`, `STAGE_2`, `STAGE_1_RE_ACCUMULATION`, … |
| `SMT_DIVERGENCE` | tracks | `SMT_FX_TRACK`, `SMT_INDEX_TRACK`, `SMT_RATES_TRACK` |
| `INTERMARKET_ANALYSIS` | categories | `STOCKS`, `BONDS`, `COMMODITIES`, `CURRENCIES` |

## 4. 冲突裁决锁定项速查 (locked)

| 冲突 # | 参数 | 值 | 文件 |
|---|---|---|---|
| #002 | `PROPULSION_BLOCK.mean_threshold` | **0.5** (body,不是 0.8) | `concepts/pda/propulsion_block.yaml` |
| #012 | `WEEKLY_RANGE_PROFILE.variants` count | **12** (不是 3 / 6) | `concepts/structure/weekly_range_profile.yaml` |
| #022 | `DISPLACEMENT.atr_multiple` | **1.5** 默认 | `concepts/structure/displacement.yaml` |
| #024 | `OTE_ZONE.ote_bounds` | **[0.62, 0.79]** + sweet_spot 0.705 | `concepts/pda/ote_zone.yaml` |

任何 `locked: true` 参数不得在消费端重写,Phase 4 加载器应校验。
