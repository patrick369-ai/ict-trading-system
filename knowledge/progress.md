# Phase 2 Progress Tracking

## 规模目标
- **34 个概念 YAML** ✅ 全部完成
- **30 个 SOP YAML** (进行中)
- **总计 64 个 YAML**

---

## 已完成 Concepts (34 / 34)

### Batch 1: 核心骨架层 (8 / 8) ✅
1. FVG (concepts/pda/fair_value_gap.yaml)
2. ORDER_BLOCK (concepts/pda/order_block.yaml)
3. BREAKER_BLOCK (concepts/pda/breaker_block.yaml)
4. INVERSION_FVG (concepts/pda/inversion_fvg.yaml)
5. CISD (concepts/structure/cisd.yaml)
6. MSS (concepts/structure/mss.yaml)
7. DISPLACEMENT (concepts/structure/displacement.yaml)
8. LIQUIDITY_SWEEP (concepts/liquidity/liquidity_sweep.yaml)

### Batch 2: 流动性定位层 (6 / 6) ✅
9. BSL (concepts/liquidity/bsl.yaml)
10. SSL (concepts/liquidity/ssl.yaml)
11. HTF_KEY_LEVELS (concepts/liquidity/htf_key_levels.yaml) ← 合并 PDH_PDL + PWH_PWL + PMH_PML
12. EQUAL_HIGHS_LOWS (concepts/liquidity/equal_highs_lows.yaml) ← 合并 EQH + EQL
13. DRAW_ON_LIQUIDITY (concepts/liquidity/draw_on_liquidity.yaml)
14. LIQUIDITY_VOID (concepts/liquidity/liquidity_void.yaml)

### Batch 3: 区间/价位层 (4 / 4) ✅
15. DEALING_RANGE (concepts/structure/dealing_range.yaml)
16. PREMIUM_DISCOUNT (concepts/structure/premium_discount.yaml) ← zones: Premium/Equilibrium/Discount
17. OTE_ZONE (concepts/pda/ote_zone.yaml)
18. CE (concepts/pda/ce.yaml)

### Batch 4: 时间锚定层 (4 / 4) ✅
19. KILLZONE (concepts/time/killzone.yaml) ← 合并 5 种 Killzone
20. MACRO_WINDOW (concepts/time/macro_window.yaml) ← 合并 9 个 Macro
21. NWOG (concepts/time/nwog.yaml)
22. NDOG (concepts/time/ndog.yaml)

### Batch 5: 元框架层 (5 / 5) ✅
23. UNICORN_MODEL (concepts/pda/unicorn_model.yaml)
24. MEAN_THRESHOLD (concepts/pda/mean_threshold.yaml)
25. POWER_OF_3 (concepts/structure/power_of_3.yaml) ← 合并 Classic AMD + Intraday MLP
26. IPDA_LOOKBACK (concepts/structure/ipda_lookback.yaml) ← 合并 20/40/60 day
27. PROPULSION_BLOCK (concepts/pda/propulsion_block.yaml) ← MT 50% body (冲突 #002 裁决)

### Batch 6: MMXM 层 (3 / 3) ✅
28. MMXM (concepts/structure/mmxm.yaml) ← composed_of [MMBM, MMSM]
29. MMBM (concepts/structure/mmbm.yaml)
30. MMSM (concepts/structure/mmsm.yaml)

### Batch 7: SMT + 外部 + Weekly Profile (4 / 4) ✅
31. SMT_DIVERGENCE (concepts/meta/smt_divergence.yaml) ← 合并 FX/Rates/Index 三轨
32. DXY_EXTERNAL_REFERENCE (concepts/meta/dxy_external_reference.yaml)
33. INTERMARKET_ANALYSIS (concepts/meta/intermarket_analysis.yaml)
34. WEEKLY_RANGE_PROFILE (concepts/structure/weekly_range_profile.yaml) ← **12 种 variants 全展开** (冲突 #012 裁决)

---

## SOP 进度 (0 / 30)

### Batch 8: bias 层 (0 / 5) ⏳
- [ ] MONTHLY_BIAS_SOP (hybrid)
- [ ] WEEKLY_BIAS_SOP (hybrid)
- [ ] DAILY_BIAS_SOP (llm_primary)
- [ ] SESSION_BIAS_SOP (hybrid)
- [ ] INTRADAY_PROFILE_BIAS_SOP (hybrid)

### Batch 9 + 10: analysis 层 (0 / 12)
- [ ] IPDA_LOOKBACK_SOP
- [ ] KEY_LEVEL_MARKING_SOP
- [ ] WICK_GRADIENT_SOP
- [ ] HTF_PDA_DETECTION_SOP
- [ ] LIQUIDITY_SWEEP_DETECTION_SOP
- [ ] MSS_DETECTION_SOP
- [ ] CISD_DETECTION_SOP
- [ ] DISPLACEMENT_DETECTION_SOP
- [ ] MMXM_PHASE_TRACKING_SOP
- [ ] DXY_FILTER_SOP
- [ ] SMT_DIVERGENCE_SOP
- [ ] ECONOMIC_CALENDAR_SCAN_SOP

### Batch 11 + 12: entry 层 (0 / 8)
- [ ] ICT_2022_ENTRY_SOP
- [ ] UNICORN_ENTRY_SOP
- [ ] OTE_ENTRY_SOP
- [ ] SILVER_BULLET_SOP
- [ ] TURTLE_SOUP_ENTRY_SOP
- [ ] IFVG_ENTRY_SOP
- [ ] VENOM_MODEL_SOP
- [ ] OSOK_ENTRY_SOP

### Batch 13: management + review (0 / 5)
- [ ] RISK_GATE_SOP (含 DAILY_LOSS_LIMIT 内嵌)
- [ ] POSITION_SIZING_SOP
- [ ] TRADE_MANAGEMENT_SOP (含 PARTIAL/RUNNING_DOWN/TRAILING/INVALIDATION 内嵌为 strategies)
- [ ] POST_TRADE_REVIEW_SOP
- [ ] DAILY_REVIEW_SOP

---

## 冲突裁决执行状态

| 冲突 # | 内容 | 执行状态 | 执行位置 |
|---|---|---|---|
| #001 | IRL 只含 FVG | ✅ | LIQUIDITY_VOID.notes + DRAW_ON_LIQUIDITY.erl_irl_cycle |
| #002 | PB MT = 50% body | ✅ | PROPULSION_BLOCK.parameters.mean_threshold (locked) + MEAN_THRESHOLD.computation_by_entity |
| #005 | CISD / OB 二元论 | ✅ | ORDER_BLOCK.depends_on [CISD] + CISD.triggers [ORDER_BLOCK] |
| #012 | Weekly Profile 12 种 | ✅ | WEEKLY_RANGE_PROFILE.variants (12 个完整定义) |
| #022 | Displacement ATR 倍数 | ✅ | DISPLACEMENT.parameters (displacement_atr_multiple=1.5) |
| #024 | OTE 62/70.5/79 | ✅ | OTE_ZONE.parameters.ote_bounds + ote_sweet_spot |
| #009 | NDOG 17:00 | ✅ | NDOG.parameters.rth_close_hour_et="17:00" |
| #010 | CBDR 16:00-20:00 | ✅ (tier2,本 MVP 不单建) | — |
| #018 | Asia KZ 三层分离 | ✅ | KILLZONE.variants + ASIAN_RANGE_WINDOW 分层 |
| E-01 Williams %R | 排除 | ✅ | 不建档 |
| E-02 DXY | 纳入 | ✅ | DXY_EXTERNAL_REFERENCE 已建 |
| E-03 Intermarket | 纳入 | ✅ | INTERMARKET_ANALYSIS 已建 |
| E-04 Rate Triads | tier2 | ✅ | SMT_DIVERGENCE.variants.SMT_RATES_TRACK 承载 |

## 合并规则执行状态 (Phase 2 Correction Prompt §4.4)

| 合并后 YAML | 内部结构字段 | 子概念 | 状态 |
|---|---|---|---|
| PREMIUM_DISCOUNT | zones | PREMIUM + EQUILIBRIUM + DISCOUNT | ✅ |
| HTF_KEY_LEVELS | variants | PDH_PDL + PWH_PWL + PMH_PML | ✅ |
| FVG | variants | BISI + SIBI | ✅ |
| LIQUIDITY_SWEEP | variants | LIQUIDITY_SWEEP + STOP_HUNT + STOP_RAID | ✅ |
| IPDA_LOOKBACK | variants | IPDA_20_DAY + IPDA_40_DAY + IPDA_60_DAY | ✅ |
| EQUAL_HIGHS_LOWS | variants | EQH + EQL | ✅ |
| KILLZONE | variants | ASIA + LONDON_OPEN + LONDON_CLOSE + NY_AM + NY_PM | ✅ |
| MACRO_WINDOW | variants | London 2:33 / 8:50 / 9:50 / 10:50 / 11:50 / Lunch 2026 / 1:50 / 3:15 | ✅ |
| SMT_DIVERGENCE | variants | SMT_FX_TRACK + SMT_RATES_TRACK + SMT_INDEX_TRACK | ✅ |
| POWER_OF_3 | variants | Classic_AMD + Intraday_MLP | ✅ |
| WEEKLY_RANGE_PROFILE | variants | 12 种 (I-XII) 全部展开 | ✅ |

## 不合并的独立 YAML (合并规则 §4.5)

- FVG 和 OB 独立 ✅
- BSL 和 SSL 独立 ✅
- MMXM / MMBM / MMSM 各自独立 + MMXM.composed_of 引用 ✅
- DISPLACEMENT 和 MSS 独立,MSS.composed_of 含 DISPLACEMENT ✅
- NWOG 和 NDOG 独立 ✅
