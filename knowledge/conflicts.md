# ICT 原材料矛盾定义清单（Phase 1 · Conflicts）

> 本清单记录整理过程中发现的原材料矛盾 / 模糊 / 跨源差异。**按 Prompt 规定，Phase 1 不擅自裁决**，等用户决策后再进入 Phase 2。
>
> **分类**：
> - **A 类（同概念多定义）**：同一术语在不同文档给出不同定义
> - **B 类（边界不清）**：两概念边界模糊或包含关系不明
> - **C 类（SOP 步骤歧义）**：流程步骤缺失或表述歧义
> - **D 类（独立 vs 子情况不确定）**：不确定某术语应独立建档还是归入某概念
> - **E 类（超出范围）**：原材料提及但 Prompt 范围外，待用户确认是否建档

---

## 冲突 #001：IRL 的定义（A 类）

**位置**：
- `docs_extraction/ict_core_framework.md` "External vs Internal Range Liquidity" 节：**IRL 包括 FVG 和 OB**
- `docs_extraction/ict_core_framework.md` "[NEW] IRL关键修正" 节：**IRL 只包括 FVG，Order Block 不是 IRL**（作者自己标注两版并存）

**冲突内容**：OB 是否属于 IRL 的范畴。

**建议决策方向**：采用 [NEW] 版本（更新版），但在 `order_block.yaml` 的 notes 字段保留旧定义的存在说明。

**等待用户决策** ✋

---

## 冲突 #002：Propulsion Block Mean Threshold（A 类 · 重要）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 13：**Mean Threshold = 50% of candle body**（Drevax 原文）
- `docs_extraction/ict_advanced_visual_details.md` Propulsion Block 节：**Mean Threshold = 80% of candle body**
- `docs_extraction/ICT_Trading_Playbook.md` Part 1 #6 + Part 5 + Part 6.12：**80% of body**（三处一致）
- `docs_extraction/ict_pd_arrays.md` #6：**50% of candle BODY**（明文强调"不是整根 K 线含影线！是实体的 50%"）

**冲突内容**：PB 的硬失效线阈值是 50% body 还是 80% body？差距极大，直接影响 PB 是否有效的判定。

**建议决策方向**：
- 建议回查 `advanced-ict-concepts-explained.md` 的第 2 段精读报告（`advanced-ict-sections/section-02-pages-21-30.md`）原文引用，确定 Drevax 写的是 50% 还是 80%
- Playbook 三处 80% 可能是作者的 v1 笔记错误（80% 在业内 ICT 讨论中不常见）；**推测正确值 = 50%**，但必须语料复核

**等待用户决策** ✋ · **此项裁决前不进入 Phase 2 的 propulsion_block.yaml**

---

## 冲突 #003：Rejection Block 的两种定义（A 类）

**位置**：
- `docs_extraction/ict_pd_arrays.md` #5：**一组下跌 K 线中最低收盘价的位置 / 长下影线**（单蜡烛视角）
- `docs_extraction/ict_pd_arrays.md` `[NEW] Rejection Block位置修正`：Rejection Block 在 **80-90% 回撤位**（vs OB 在 50-70%）
- `advanced-ict-concepts-explained.md` Ch 11 权威裁决：**multi-candle wick+body zone**，内含 0.25/0.5/0.75 分位（多蜡烛 zone 视角）
- `ict-mentorship-2016-2017-sections/m04.md` Lec 4_06：RB 定义为"最高影线到前一实体 Open/Close 较高者"（wick-body 段视角）

**冲突内容**：RB 是单蜡烛 wick-body 段（A）还是 multi-candle zone（B）？回撤位是 80-90%？

**建议决策方向**：
- **采用 Advanced Ch 11 的 B 版为主**（multi-candle zone + 0.25/0.5/0.75 分位）
- **保留 A 版为"单蜡烛特例"子情况**写入 notes
- 80-90% 回撤位与 B 版不冲突，可作为一个 parameter（`retracement_range: [0.8, 0.9]`）

**等待用户决策** ✋

---

## 冲突 #004：Balanced Price Range (BPR) 两种定义（A 类）

**位置**：
- `pd-arrays-explained.md` §18：**BISI ∩ SIBI 重叠区**（区域视角，宏观）
- `mentorship-2024-lec-1-15.md` Lec 11：**4 根 up-down-up 蜡烛穿越同一区间**（微观 SL 参考，M1/15s 用）
- `docs_extraction/ict_pd_arrays.md` #8：采用区域视角

**冲突内容**：BPR 是"区域重叠"还是"4 根 K 线形态"？

**建议决策方向**：**两版并建**
- `BALANCED_PRICE_RANGE`（区域视角，L2/宏观 SL）
- `BPR_4_CANDLE`（4 根蜡烛，L0/微观 SL 参考）
- notes 互相引用，标注使用场景不同

**等待用户决策** ✋

---

## 冲突 #005：CISD 是 OB 别名还是独立信号（B 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 4 权威裁决：**二元论** —— OB = 静态结构（哪根蜡烛），CISD = 动态事件（何时算法换挡），**CISD 是 OB 的成立判据**
- `mentorship-2024-lec-1-15.md` p4：明确 "orderblock (change in state of delivery)" —— **OB = CISD 等同**
- `mentorship-2024-lec-1-15.md` p36：CISD 单独列为 OB 并列讨论 nullify 规则 —— **CISD 独立于 OB**
- `ict-mentorship-2016-2017-sections/m02-m03.md` 明确：**ICT 原版 2016-2017 Mentorship 不使用 "CISD" 术语**（搜索确认）—— CISD 是 ICT 2022+ 新增术语

**冲突内容**：
- 时间演化：ICT 2016-2017 原版无 CISD，2022+ 引入
- 同期冲突：Drevax 版（二元论）vs 2024 Dr Raj 版（OB = CISD）

**建议决策方向**：
- 采用 Drevax 二元论（**更工程化**）：分建 `ORDER_BLOCK`（静态 entity）+ `CISD`（动态 event）
- `depends_on` 字段建立：CISD `triggers` OB formation
- notes 记录时间演化（2016-17 无此术语，2022+ 引入）

**等待用户决策** ✋

---

## 冲突 #006：MSS 与 Displacement 的关系（B 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 3：**"Breaks a recent 5m-1m low — (this is the M.S.S + displacement)"** —— 一体两面
- `advanced-ict-concepts-explained.md` Ch 15：MSS **5 步硬序**，Displacement 是其中 1 步（独立要素）
- `pd-arrays-explained.md`：Displacement 作为 IFVG / Inversion Breaker / Immediate Rebalance 的独立前置条件
- `mentorship-2024-lec-1-15.md`：Displacement = "energetic / pronounced move"，MSS = 短期高/低被破，**两者关联但不完全等同**

**冲突内容**：MSS 是否总等于 Displacement？独立 Displacement 能否发生在非结构位？

**建议决策方向**：
- **保留二者作为独立 entity**
- `MSS` 的 `confirmation_sequence` 包含 `DISPLACEMENT` 作为 step 之一（Ch 15 权威）
- `DISPLACEMENT` 可独立存在于非结构位（如 Killzone 内的方向性 body close）
- notes 引用 Ch 3 的"一体两面"表述作为实战简化说法

**等待用户决策** ✋

---

## 冲突 #007：Macro 的两种含义（A 类）

**位置**：
- `mentorship-2022-notes.md` p12：**Macro = "算法内部阻止 delivery 的片段"**（结构态含义）
- `mentorship-2022-notes.md` p9：**Macro = "1:30 PM 一个 macro 算法开始运行"**（时间窗含义）
- `advanced-ict-concepts-explained.md` Ch 14 + Ch 34 图例：**全部使用时间窗含义**（8:50 / 9:50 / 1:50 等）

**冲突内容**：Macro 是"算法状态"还是"时间窗"？

**建议决策方向**：**分两个 concept**
- `MACRO_WINDOW` (time/macro 子类) —— 时间窗含义，**主定义**
- `MACRO_STATE` (meta/philosophy 子类) —— 结构态含义，**备选/保留**
- 或：合并到 `MACRO_WINDOW` 的 definition.detailed 解释两种含义，time 子类优先

**等待用户决策** ✋

---

## 冲突 #008：NY AM Index 时段（A 类）

**位置**：
- `docs_extraction/ict_pd_arrays.md` / `5EM p.6`：**8:30-11:00 NY**（Index Futures AM session）
- `daily-profiles.md` p.2：**8:30-11:30 NY**（NY AM FX 7:00-10:00；Index 8:30-11:30）
- `advanced-ict-concepts-explained.md` Ch 32：Retracement **07:00-10:00 NY**；Expansion **10:00-Noon**（NY Continuation Model）
- `ICT_Trading_Playbook.md` Part 4 Step 4.1：NY AM Session **8:30-11:00 AM**；NY Open KZ **7:00-10:00 AM**

**冲突内容**：NY AM session 的精确边界（10:00 / 11:00 / 11:30 / Noon）。

**建议决策方向**：**分层而不是单一时间窗**
- `NY_OPEN_KZ`: 07:00-10:00 ET（KZ 级别，涵盖 retracement 窗）
- `NY_AM_SESSION`: 08:30-11:30 ET 取宽（Index 成交密集段）；**11:00-11:30 降权**
- `NY_AM_EXPANSION`: 10:00-Noon（可延 13:00）—— NY Continuation 专用
- 具体 Entry Model 的 time_window 参数各自指定

**等待用户决策** ✋

---

## 冲突 #009：NDOG 锚点时间（A 类）

**位置**：
- `mentorship-2024-lec-1-15.md` Lec 3 p9：**16:59 close → 18:00 open**（RTH 前 1 分钟 + ETH 开盘；ICT 2024 版本）
- `pd-arrays-explained.md` §23：**5pm close → 6pm open**（标准 17:00 → 18:00）
- `ict-mentorship-2016-2017-sections/m04.md` Lec 4_09：**跳空区有虚拟 OHLC/MT**（Vacuum Block 理论）

**冲突内容**：NDOG 的收盘锚点是 16:59 还是 17:00？

**建议决策方向**：采用标准 **17:00-18:00 ET**。16:59 疑为 Dr Raj 笔误（RTH 收盘是 17:00，不是 16:59）。参数化：`close_anchor: "17:00"`，可在 notes 保留 16:59 的存在。

**等待用户决策** ✋

---

## 冲突 #010：CBDR 时间（A 类）

**位置**：
- `docs_extraction/ict_core_framework.md` "[NEW] CBDR" 节：**14:00-20:00 NY**
- `advanced-ict-concepts-explained.md` Ch 20：**16:00-20:00 NY**（Drevax 版）
- `ict-mentorship-2016-2017-sections/m08-m09.md`：**16:00-20:00 NY**（ICT 原版 m08_09）

**冲突内容**：CBDR 起始时间是 14:00 还是 16:00？

**建议决策方向**：采用 **16:00-20:00 ET**（ICT 原版 + Drevax 两处一致，压倒 Patrick 一处）。Patrick 的 14:00 可能是 4:00 PM = 16:00 的笔误（14:00 = 2:00 PM 与 ICT CBDR 逻辑不符）。

**等待用户决策** ✋

---

## 冲突 #011：Vacuum Block 语义（A 类）

**位置**：
- `ict-mentorship-2016-2017-sections/m04.md` Lec 4_09：**跳空区被赋予虚拟 OHLC/MT；NDOG 理论底座；三种交付（Perfect / FVG 残留 / Breakaway Gap）**（ICT 原版结构视角）
- `docs_extraction/ict_pd_arrays.md` `[NEW] Vacuum Block`：**高波动事件（新闻）导致的缺口；可能只部分回填**（事件驱动视角）

**冲突内容**：Vacuum Block 是"跳空结构"还是"新闻缺口"？

**建议决策方向**：
- 采用 **ICT 原版 m04_09 结构视角**作为主定义
- notes 记录 Patrick 的"新闻缺口"视角作为一个**应用场景**（新闻引发的跳空符合 Vacuum Block 的结构特征）
- 或：分建 `VACUUM_BLOCK`（结构）和 `NEWS_GAP`（事件）两个 entity

**等待用户决策** ✋

---

## 冲突 #012：Weekly Profile 的数量（A 类 · D 类）

**位置**：
- `mastering-weekly-profiles.md`：**3 种**（Classic Expansion / Mid-Week Reversal / Consolidation Reversal），作者自称"ICT 共 6 种，本册仅讲 3 种"
- `advanced-ict-concepts-explained.md` Ch 33：用 **Weekday Profile**（Mon/Tue/Wed/Fri 跳 Thu）**替代 Weekly Profile 形态分类**（不同维度）
- `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 7_02：**12 种 Weekly Range Profile**（ICT 原版数量）
- `docs_extraction/ict_core_framework.md` "[NEW] Weekly Profiles（12种）" 节：**12 种**，每种有具体名称（Classic Tuesday Low 等）

**冲突内容**：Weekly Profile 是 3 种、6 种、还是 12 种？

**建议决策方向**：
- 采用 **12 种**（ICT 原版权威，m07_02）
- 建 `WEEKLY_RANGE_PROFILE` 为父概念
- 12 种 variant 分别建 variant entry
- `mastering-weekly-profiles.md` 的 3 种是 12 种里的前 3（Classic Tuesday Low 等）
- `advanced-ict-concepts-explained.md` Ch 33 的 Weekday Profile 是**正交维度**，独立建 `WEEKDAY_PROFILE`

**等待用户决策** ✋

---

## 冲突 #013：MMXM 是否等于 MMBM+MMSM（B 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 29 p48：**MMXM = ICT Market Maker Model**（父术语，含 MMBM 和 MMSM）；**不是** "Market Maker eXhaustion Model"
- `mentorship-2022-notes.md` 部分段落：MMXM 单独使用，语义模糊
- `docs_extraction/ict_entry_models.md` §4：MMBM + MMSM 分别定义，未明确 MMXM 是父术语

**冲突内容**：MMXM 是父术语、同义词、还是独立概念？

**建议决策方向**：采用 Advanced Ch 29 权威：**MMXM = 父术语 = MMBM + MMSM 的合并**。`MMXM` entity 的 `composed_of` 字段含 `MMBM` 和 `MMSM`。

**等待用户决策** ✋

---

## 冲突 #014：Silver Bullet 是否需要 daily bias（B 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 6：**"SB need not be daily bias, only needs DOL"**（罕见论断）
- `ict-5-entry-models.md` p3：核心原则"所有模型必须与 HTF 订单流对齐"
- `ICT_Trading_Playbook.md` Part 6.6 Silver Bullet：**4 要素**中 Time-based 第一，但未明说是否需 bias

**冲突内容**：SB 是否必须有 daily bias？

**建议决策方向**：采用 Advanced Ch 6 论断：**SB 不需 daily bias，只需明确 DOL**。notes 说明这是 SB 相对其它 Entry Model 的独特宽松点。

**等待用户决策** ✋

---

## 冲突 #015：Power of 3 的两种版本（A 类 / D 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 7：**经典 AMD**（Accumulation / Manipulation / Distribution）+ 几何锚（Mani=wick / Dist=body）
- `mentorship-2026-lec-notes.md`：**日内版**（Morning / Lunch / PM 三段）
- `ict-mentorship-2016-2017-sections/m03.md` Lec 3_03：经典 AMD

**冲突内容**：PO3 是 AMD 还是 Morning-Lunch-PM？

**建议决策方向**：
- 建 **父概念** `POWER_OF_3`（AMD 核心定义）
- 建 **variant** `POWER_OF_3_INTRADAY`（Morning-Lunch-PM 映射到 AMD）
- 两者关系：日内版 = AMD 在 M1-H4 尺度的具体时间化

**等待用户决策** ✋

---

## 冲突 #016：Judas Swing 与 PO3 Manipulation 关系（B 类）

**位置**：
- `ict-mentorship-2016-2017-sections/m01.md` Lec 1_08：**Judas Swing = Market Protraction 的 NY 7 AM 特例**
- `advanced-ict-concepts-explained.md` Ch 7：**Judas Swing 归入 PO3 Manipulation 阶段**
- `ict_entry_models.md` §7 Judas Swing：**独立的 Entry Model**

**冲突内容**：Judas Swing 是 Market Protraction 的子集、PO3 阶段的子集、还是独立概念？

**建议决策方向**：**三种关系并列保留**
- `JUDAS_SWING` 独立建档
- `related.variant_of: MARKET_PROTRACTION`（上位概念）
- `related.phase_of: POWER_OF_3`（作为 Manipulation 阶段的典型表现）
- 作为独立 Entry Model 时：`JUDAS_SWING_1_30PM_SOP` 单独建 SOP

**等待用户决策** ✋

---

## 冲突 #017：1st Presented FVG 的同义词（D 类）

**位置**：
- `advanced-ict-concepts-explained.md` Ch 21：**"1st Presented FVG"**
- `bias-to-execution.md` p11：**"1st PFVG" / "1st P.F.V.G"**（缩写，同义词）
- `advanced-ict-concepts-explained.md` Ch 30 Step 3：**"1st Presented FVG"**（与 Ch 21 一致）

**冲突内容**：`1st Presented FVG` 与 `1st PFVG` 是否同一概念？

**建议决策方向**：**同一概念，不同写法**。主 ID `1ST_PRESENTED_FVG`，`aliases` 字段列 `["1st P.F.V.G", "1st PFVG", "Presented FVG"]`。

**等待用户决策（偏程式化）** ✋

---

## 冲突 #018：Asia Session Killzone 时间（A 类）

**位置**：
- `mentorship-2022-notes.md` p5：**19:00-21:00 ET**（短版 2 小时）
- `mentorship-2024-lec-1-15.md` Lec 5 p14：**19:00-21:00 ET**（短版 2 小时）
- `ict-mentorship-2016-2017-sections/m08-m09.md`：**20:00-00:00 ET**（Asian Range 定义，4 小时）
- `ICT_Trading_Playbook.md` Part 4 Step 4.1：**19:00-00:00 ET**（宽版 5 小时，与 Patrick Playbook 一致）
- `docs_extraction/ict_execution_rules.md` Killzones 节：**19:00-21:00 ET**

**冲突内容**：Asia Killzone 是 2 小时（构建 DOL 窗）还是 5 小时（宽版 session）？

**建议决策方向**：**分层**
- `ASIA_KZ` = 19:00-21:00 ET（2 小时 DOL 构建窗）
- `ASIAN_RANGE_WINDOW` = 20:00-00:00 ET（4 小时，FLOUT 输入）
- `ASIA_SESSION` = 19:00-00:00 ET（5 小时，session 级）
- 三者不同粒度，各有用途

**等待用户决策** ✋

---

## 冲突 #019:OB 是否必须有 FVG 跟随(A 类 — 2026-04-26 Patrick 锁定)

**位置**:
- `mentorship-2022-notes.md` p27:**"OB 必须其后有 imbalance 才有效"**
- `advanced-ict-concepts-explained.md` Ch 4:OB = CISD;未明说必须有 FVG 跟随
- `ict-mentorship-2016-2017-sections/m04.md` Lec 4_03 Validated OB:**后续 K 线必须突破 OB 高点才有效**(另一维度)

**冲突内容**:OB 有效性的判据是"后有 imbalance / FVG"还是"后有 displacement"还是"被突破验证"?

**Patrick 权威裁决** (2026-04-26):**简化为"displacement 必需 + sweep variant 区分"**:
- OB 形成核心 3 部分(Patrick 直接定义,2026-04-26):
  1. **Liquidity sweep**(扫除前高/低) — `reversal_ob` 必需,`continuation_ob` 不必需(variant 区分)
  2. **反向 K**(最后一根 OR 最后连续几根的 cluster)
  3. **Displacement** = displacement bar.close 穿过反向 K cluster 最后一根的 open(纯几何,见冲突 #022 lock)
- "FVG 跟随" 不作硬条件;quality flag `displacement_left_fvg`(Playbook 优先)
- "Validated OB"(后续 K 突破 OB 高点)deprecated,因为 displacement-by-close-through-open 已经表达了同样的"价格离开 OB 实体"
- 因此 `validation_mode` 三选项 deprecated:detector 只实现 Patrick 这版 displacement 判据,其他两种 mode 不支持

**Phase 3 落地**:
- `pda_engine/order_block.py` 形成条件 = sweep (variant-dependent) + last opposing K cluster + close-through last-K.open
- `knowledge/concepts/pda/order_block.yaml` v1.0 → v1.1:`validation_mode` 参数标 deprecated,移除其他两种 mode 的支持声明
- 增加 `formation_type` variant: `reversal_ob` (sweep 必需) / `continuation_ob` (sweep 非必需)

**Lock 状态**:**locked** (Patrick 2026-04-26 直接定义,关联冲突 #022)

**相关文档**:
- `knowledge/concepts/pda/order_block.yaml` v1.1 (待 commit)
- `docs/design/order_block_diagnosis.md` v2 (待 commit)
- `instructions/Project_Memory_and_Strategy.md` 决策 23 (待写入)

---

## 冲突 #020：跨 Entry Model 的 SL 规则不统一（C 类 · 自构层）

**位置**：
- `ict-5-entry-models.md`：2022 Model (swing L/H 外 / FVG 首根 K 线外)、Unicorn (Breaker+FVG 高/低外)、Breaker (Breaker K 线极值外)；IFVG/OTE **未给明文 SL**
- `mentorship-2024-lec-1-15.md` Lec 2：**Breaker 高 + 2pt (ES)**
- `ict-mentorship-2016-2017-sections/m05b.md`：**初始 SL = 40 交易日极值 → 50-75% 进程收紧至 20 日极值**
- `advanced-ict-concepts-explained.md` Ch 30 1st Presentation Model：**未给结构 SL**，只给 2% 仓位上限
- `advanced-ict-concepts-explained.md` Ch 34 A+ Checklist：**4 条里不含 SL**
- `cpm-part1.md` cpm_01：Model #1 **OTE Anchor ± 5 pips**
- `ICT_Trading_Playbook.md` Part 5：已汇总 8 个 Entry Model 的 SL 表

**冲突内容**：9+ 个 Entry Model 每家 SL 规则各异；部分模型完全不给结构 SL；全语料无统一框架。

**建议决策方向**：
- 本项不建议修改 L1 概念（各 Entry Model 有自己的 SL 参数是合理的）
- 自构层（SELF_* 或 `M8_SL_ANCHOR_TABLE`）需自建一张跨模型 SL 规则对照表
- 写在 CONFLICTS 是为了追踪语料层的不统一，Phase 2 每个 Entry Model YAML 各自在 `stop_loss` 字段写自己的规则，Phase 3 建一个 `UNIFIED_SL_FALLBACK_SOP` 作为兜底

**等待用户决策** ✋（与 D1 相关联）

---

## 冲突 #021：Trending vs Consolidation 量化判据（C 类 · 自构层）

**位置**：
- `mastering-institutional-orderflow.md` p3：IOF **"只在 trending 市场有效，consolidation 失效"**，但未给量化
- `ict-mentorship-2016-2017-sections/m05a.md`：Cracking Correlation 作为宏观判据，未量化
- `ict-mentorship-2016-2017-sections/m04.md`：LRLR vs HRLR，未量化
- `ict-mentorship-2016-2017-sections/m06-m07.md` Lec 6_01：Market Profile 3 态（CS/TD/RV），未量化

**冲突内容**：ICT 全体系仅给定性 trending/consolidation 判别，无 ATR%/ADX/BB Squeeze 等量化阈值。

**建议决策方向**：
- 语料层无法解决
- 项目自构层建 `TRENDING_GATE` entity，引入 ATR% / ADX / structure counter 等指标
- Phase 2 `market_profile.yaml` 的 parameters 字段留 `trending_threshold_*` 空位，Phase 3 的 SOP 填充具体阈值

**等待用户决策** ✋（与 D1 相关联）

---

## 冲突 #022:Displacement 量化判据(C 类 · 自构层 — 2026-04-26 Patrick 锁定)

**位置**:
- 全 162+ 份材料:Displacement **全部定性**("energetic" / "rapid" / "body close through")
- 无任何文档给 ATR 倍数 / candle range / volume 阈值

**冲突内容**:Displacement 量化判据缺失。

**Patrick 权威裁决** (2026-04-26):**纯几何判据 — close-through-anchor-open**:

> Displacement 判据 = displacement bar 的 close 穿过 *anchor candle* 的 open
>   - bullish 方向:`displacement_bar.close > anchor.open`
>   - bearish 方向:`displacement_bar.close < anchor.open`
>
> Anchor candle 含义:不同 context 下不同
>   - **OB context**:anchor = 反向 K cluster 中最后一根的 open(冲突 #019 lock)
>   - **MSS step 2 context**:anchor = swing 高/低被破时的对应 K(Phase 4 时再细化)
>   - **CISD step 4 context**:anchor = 最后一根反向 delivery K(Phase 4 时再细化)
>   - **FVG quality flag context**:不用此判据,沿用现有 range≥1.5×ATR14(因为 FVG 的 displacement 只是 quality,不是识别)

**为什么这个判据**(Patrick 2026-04-26 + 我 review):
1. **纯几何,无主观参数** — 与 Decision #21 "识别 = 纯几何 + session-break" 铁则完美契合
2. **物理意义清晰** — 价格 close 穿过 anchor open = 机构脚印已经被价格远离 = displacement 物理事实成立
3. **与 ICT 教学一致** — m02 "body close through" 的具体化
4. **与 CISD step 4 (`BODY_CLOSE_THROUGH`) 几何对齐**

**与原 yaml 6 参数的关系**:全部 deprecated,改为:
- `displacement_atr_multiple` → ❌ deprecated(纯几何不需要 ATR 阈值)
- `min_body_size_atr_multiple` → ❌ deprecated
- `min_body_to_range_ratio` → ❌ deprecated(无 ICT 依据,Decision #21 教训)
- `close_through_required` → ✅ 隐含 = true(判据本身就是 close through)
- `atr_lookback_bars` → ❌ deprecated(不再用 ATR)
- `require_fvg_follow` → 保留为 quality flag,不影响 emit

**代码实现**(关联冲突 #019 lock,**Patrick 2026-04-26 复议: detector 化**):
- **抽出独立** `DisplacementDetector` 类于 `pda_engine/displacement.py`(Phase 3 实施, 不延后)
- **接口设计 (II) anchor-parametrized**:
  - `find_after(start_ts, anchor_resolver, direction) → Displacement | None`
  - `scan(bars) → list[DisplacementCandidate]`(不绑 anchor 全量扫描)
  - `find_validated(window) → list[Displacement]`(已 validated, Entry Model 用)
- **内部仍可调用** 轻量 utility `pda_engine/_geometry.py::crosses_candle_open()`,但 detector 包装成事件 + state machine + 历史查询接口
- OB / MSS / CISD / Phase 6 Entry Model 各自传入 anchor_resolver 调用
- **复议理由**:
  - Phase 6 Entry Model (Unicorn / 2022 / OTE) 需要历史 displacement 事件流
  - Phase 5 Confluence 引擎需订阅 `DISPLACEMENT_DETECTED` 事件
  - state machine (detected → validated / faded) 需要持久化, 不是布尔判定
  - 多消费场景 + 单一 utility 函数下游每次重扫 bars 不可行

**FVG detector 现有 `_displacement_flag`**:**保持不变**(它是 quality flag,用 range×ATR 简化版可接受;Decision #21 后 quality 不影响 emit,不修改风险最小)

**Phase 3 工作量影响**:Displacement detector +1 天 (~5 天 → ~6 天 OB 完成时长)

**Lock 状态**:**locked** (Patrick 2026-04-26 + 复议确认 detector 化 + (II) 接口)

**相关文档**:
- `knowledge/concepts/structure/displacement.yaml` v1.2 (Phase 3 detector 化)
- `knowledge/concepts/pda/order_block.yaml` v1.1
- `instructions/Project_Memory_and_Strategy.md` 决策 23 (含工程实施修正段)

---

## 冲突 #023：1H Key Level 的构成（C 类）

**位置**：
- `daily-profiles.md` 全文：**1H Key Level** 是 Daily Profile 三元分支树的核心之一，但**无独立定义**
- `advanced-ict-concepts-explained.md` Ch 23 HP Breaker：`Context → Time → Price → Displacement → PD Array → Entry` 六步公式中的"PD Array"在 1H TF 即 1H Key Level，但未枚举
- 其它语料未展开

**冲突内容**：1H Key Level 由哪些 entity 构成？PDH/PDL？OB？FVG？Breaker？

**建议决策方向**：
- 建 `1H_KEY_LEVEL` meta/framework 子类 entity
- `composed_of` 字段列候选：PDH/PDL + 1H OB + 1H FVG + 1H Breaker + EQH/EQL on 1H
- 具体优先级 + 筛选规则作为自构层参数

**等待用户决策** ✋

---

## 冲突 #024：OTE 百分比的权威性（A 类）

**位置**：
- `cpm-part1.md` cpm_01-03：**62% / 70.5% / 79%** 三档（ICT 原版权威）
- `ict-5-entry-models.md` p20-24：62%-79% 回撤区 + 0.62/0.705/0.79 三档
- `advanced-ict-concepts-explained.md` Ch 21 + Ch 30：**未用 OTE，用 1st Presented FVG 取代**
- `mentorship-2022-notes.md` p43：Gold Standard Setup 含 OTE 但未给百分比
- `ict-mentorship-2016-2017-sections/m01.md`：**讲 3 = 70.5/79**，**讲 4/5 = 62-79 sweet spot**，**讲 8 = 62/70.5**（ICT 自己在 2016 不一致）

**冲突内容**：OTE 精确百分比有多个版本，ICT 本人 2016 年也不一致。

**建议决策方向**：
- 采用 **62 / 70.5 / 79** 三档（cpm + 5EM 共识，是 OTE 的标准化版本）
- notes 保留 ICT 2016 不一致的事实
- Drevax 的"1st Presented FVG 取代 OTE"是**另一种 Entry Model**，不推翻 OTE 定义本身

**等待用户决策** ✋

---

## 冲突 #025：Liquidity Void 与 FVG 的层级（B 类）

**位置**：
- `ict-mentorship-2016-2017-sections/m01.md` Lec 1_06：**LV ≠ FVG，LV 是宏观单边带，包含多个 FVG**（严格分层，ICT 原版）
- `ict-mentorship-2016-2017-sections/m04.md` Lec 4_10 / 4_12：**HTF FVG = LTF LV**（统一性视角）
- `docs_extraction/ict_liquidity_structure.md` "[NEW] Liquidity Void vs FVG 区别" 节：两者不同，LV 回填不保证

**冲突内容**：LV 是 FVG 的"宏观版"（包含多个 FVG）还是"HTF 的 FVG"（TF 不同的 FVG）？

**建议决策方向**：
- 采用 Lec 1_06 严格分层：**LV 是宏观单边带，可包含多个 FVG**
- Lec 4_12 的"HTF FVG = LTF LV"是**观察角度**不是定义，作为 notes 补充
- `LIQUIDITY_VOID` 的 `contains` 字段明确可包含多个 `FVG`

**等待用户决策** ✋

---

## 范围外项（E 类 · 按 Prompt 排除，记录待 review）

### E-01：Williams %R (10) 的使用

**位置**：
- `ict-mentorship-2016-2017-sections/m08-m09.md`：**Williams %R(10) 反向情绪**（ICT 直接引用的传统指标）
- `ict-mentorship-2016-2017-sections/m11-m12.md` m12：**Williams %R 周期 20/14/10 配 weekly**

**Prompt 规定**：不融合传统指标（MACD/RSI/布林带）。

**判断**：**Williams %R 是 ICT 直接引用的唯一传统指标**。是否纳入？

**建议**：**纳入**。作为 meta/external_reference 子类，建 `WILLIAMS_PERCENT_R` entity。在 `DXY_FILTER_SOP` 或 `INTRADAY_PROFILE_BIAS_SOP` 中可选使用。理由：ICT 2016 原版明确使用，不是"融合传统指标"，是 ICT 方法论的组成部分。

**等待用户决策** ✋

### E-02：DXY 作为外部数据

**Prompt 规定**：专注期货，不含外汇特有规则。

**判断**：DXY 是**外部数据对象**（美元指数），ICT 用来做 filter 和 SMT，**不是外汇规则**。项目标的是 Index/Metals/Energy，DXY 作为 filter 合理。

**建议**：**纳入**。建 `DXY_EXTERNAL_REFERENCE` meta entity。

**等待用户决策** ✋

### E-03：Intermarket 4 大类 lead-lag

**位置**：`ict-mentorship-2016-2017-sections/m05a.md`：Bonds / Commodities / Stocks / Currencies 四大类 lead-lag 6-12 月。

**Prompt 规定**：专注期货（Bonds/Stocks 属于期货，Currencies 外汇，Commodities 期货）。

**判断**：Intermarket Analysis 是 ICT 宏观分析框架，**不是外汇特有**。

**建议**：**纳入**。建 `INTERMARKET_ANALYSIS` meta entity。

**等待用户决策** ✋

### E-04：Interest Rate Triads (ZB/ZN/ZF)

**位置**：`ict-mentorship-2016-2017-sections/m04.md` + `m05a.md`：30Y/10Y/5Y T-Note 三元 SMT。

**Prompt 规定**：期货范围。

**判断**：**期货，纳入**。关联 `SMT_RATES_TRACK`。

**等待用户决策** ✋

### E-05：MMXM Trader / Goldbach Trading 的分支流派规则

**位置**：桌面 `ICT Trading/` 目录下的 MMXMTrader handbook / Goldbach PDF。

**Prompt 规定**：ICT 专注流派。

**判断**：**排除**。MMXM Trader 和 Goldbach 虽源于 ICT，但有独立变体规则（如 Goldbach 的 17 levels），不是 ICT 原生。

**建议**：**排除**。记录在此但不建档。未来如项目扩展可再纳入。

### E-06：LumiTraders 2022 Mentorship 解读 (407 页)

**位置**：`docs_extraction/2026-04-04-playbook-design.md` 明确引用。

**判断**：LumiTraders 是 ICT 2022 Mentorship 的二次整理，**属于 ICT 流派**，不是外源。但本项目精读未覆盖这 407 页。

**建议**：**纳入范围但标记"待第二轮精读"**。Phase 2 不使用其为 source，Phase 后期如缺内容可作为补源。

---

## 附：Prompt 规范强调的冲突处理铁律

按 Prompt "冲突处理规则"，遇到以下情况**不擅自处理，记录等 review**：

1. ✅ 同一概念多定义（#001, #002, #003, #004, #007, #009, #010, #011, #018, #024）
2. ✅ 独立概念 vs 子情况不确定（#005, #006, #013, #016, #017）
3. ✅ SOP 步骤歧义 / 缺失（#020, #021, #022, #023）
4. ✅ 两概念边界不清（#005, #006, #015, #025）

**已记录 25 条冲突（#001-#025）+ 6 条范围外项（E-01 到 E-06）**。

---

# Phase 1 完成

请 review 三个 inventory 文件：

1. `/home/patrick/InnerCircleTrader/ict_system_knowledge/concepts_inventory.md`（135 候选概念 × 5 category）
2. `/home/patrick/InnerCircleTrader/ict_system_knowledge/sops_inventory.md`（60 候选 SOP × 5 category）
3. `/home/patrick/InnerCircleTrader/ict_system_knowledge/conflicts.md`（25 冲突 + 6 范围外项）

**请确认清单无误，或提出修改。尤其需要你对以下几类做裁决**：

- **冲突 #002（PB MT 50% vs 80%）**：最重要的语料层冲突，**必须在 Phase 2 前裁决**
- **冲突 #012（Weekly Profile 数量）**：决定 Phase 2 是建 3、6 还是 12 个 variant
- **范围外项（E-01 Williams %R / E-02 DXY / E-03 Intermarket / E-04 Interest Rate）**：是否纳入
- **Phase 2 规模策略**：全量 135 个 concept YAML，还是分 Tier 生成
- **Phase 3 规模策略**：全量 60 个 SOP YAML，还是先做 Tier 1 核心 25 个

**确认后再进入 Phase 2 开始填充 YAML。**

---

## 冲突 #029：FVG close-through 语义(A 类,2026-04-25)

**来源 / 时间**:Patrick 2026-04-24 Q4 澄清 + 2026-04-25 live smoke 发现。

**冲突内容**:
- `concepts/pda/fair_value_gap.yaml` state_transitions 写 "实体收盘反向穿越整个 FVG (body close through)" — 对"穿越" 的几何定义不明确
- `concepts/pda/inversion_fvg.yaml` formation_sequence step 3 critical:"candle body close 反向穿过 FVG 边界" 也不精确
- 两种可能解释:
  - (A) **严格 body fully past**:bar 的 `max(open, close) < FVG.bottom`(bullish 场景),整个实体在 FVG 下方
  - (B) **close 突破 reverse edge**:`bar.close < FVG.bottom`,只要收盘在 FVG 下方,实体可以跨越 gap
  - (C) **close 突破 + displacement AND**:close 穿 + inverting bar 本身是 displacement(`range >= 1.5 × ATR14`)

**Patrick Q4 权威澄清(2026-04-24)**:"**实体填补并 displacement(close 突破)这是填补和 inverted 等同**"

**Phase 2 实现初版(2026-04-25 commit `38cfce6`)**:采纳 (B),简单 close 突破。符合 Patrick Q4 字面。

**live smoke 发现(2026-04-25)**:
- MNQ1! 1m × 300 bars → 81% FVG 反转率
- MNQ1! 5m × 300 bars → 83% FVG 反转率
- TF 无差 → 规则偏松,不是 TF 噪声问题

**建议决策方向**(2026-04-25 上午草拟):采纳 **(C) close 突破 + displacement AND**,贴合 Patrick Q4 "**并** displacement" 的 AND 语义。

**实际决策路径**(2026-04-25 下午):采纳 **(B) 维持现状**,Patrick Decision #20 项 #2 选项 b:"维持现状 + 跑 Pine benchmark 看对齐度"。
- Pine 基准跑出 alignment **92.75%**(70% 硬闸 PASS + margin 22.75pp)→ **(B) 锁定**
- 81%/83% 反转率证实是 5m+ TF 上 close-through 高频本身的特性,不是 detector 偏松(Pine 也会得到类似结果,且 Pine 没有 quality 过滤)
- 决策 #21 后,任何"加严 close-through 规则"的提议必须先证明 Pine 对齐度不会下降太多

**Lock 状态**:**locked** (Patrick 2026-04-25 Decision #20 项 #2 + Pine benchmark 92.75% 验证)。
反转率高是属性,不是 bug。Phase 5/6/7 下游消费时按 quality flag 过滤即可。

**相关文档**:
- `docs/design/fvg_detector.md` v4 §3.4(规则不变,但 Decision #21 上下文已补)
- `instructions/Project_Memory_and_Strategy.md` 决策 18 / 20 / 21
- Pine benchmark 报告:`data/reports/pine_alignment_MNQ1_5m_20260425_192740.json`

---

## 冲突 #030:FVG formation 的 displacement 地位(B 类,已由 Patrick 2026-04-24 override,2026-04-25 补记)

**来源 / 时间**:发现于 2026-04-24 Phase 2 kickoff;Patrick Q1 明确裁决。

**冲突内容**:
- `concepts/pda/fair_value_gap.yaml` `formation_conditions.required` 列 "必须由真正的 displacement (位移) 产生,不是缓慢爬行"
- Patrick 2026-04-24 Q1:"FVG 本质 = 三K 形成的空缺。Displacement 是 FVG 的高质量现象表达,**不是 formation 前提**"

**Patrick 权威裁决**:displacement 是 quality modifier,**不是** formation 必要条件。三 K 几何成立 → FVG 成立。

**Phase 2 落地**:
- `docs/design/fvg_detector.md` v3 §1 明文 override:displacement 从 required 移到 quality flag(`has_displacement: bool | None`)
- `pda_engine/fvg.py` 实现按 override 写,emit 所有几何 FVG,displacement 只记 flag 不拒
- YAML 本身**待 Phase 2 PILOT 通过后回修**(`fair_value_gap.yaml` 把 displacement 从 required 移走;见 design doc v3 §10 TODO)

**Lock 状态**:**locked**(Patrick 2026-04-24 Q1 权威澄清)

**相关文档**:
- `docs/design/fvg_detector.md` v3 §1.1 / §1.2
- `instructions/Project_Memory_and_Strategy.md` 决策 14 / 15

---

## 冲突 #031:FVG doji 形态过滤(C 类 · 自构层 — 2026-04-25 锁定移除)

**来源 / 时间**:发现于 2026-04-25 19:00 Phase 2 PILOT Pine 基准 review;Patrick 锁定决策 #21。

**冲突内容**:
- `concepts/pda/fair_value_gap.yaml` v1.0 `parameters.min_body_ratio = 0.5`,description 称"过滤长影线假 FVG"
- 实际无 ICT 文献支持 0.5 这个具体阈值;ICT 教学只提"displacement 表达 commitment",且 Pine 社区指标 (twingall) 不带任何形态过滤
- M1 missed case (2026-04-23 16:50 ET) 长上影 bull bar 被 0.5 阈值误杀,Pine 正确识别

**Patrick 权威裁决** (2026-04-25):**移除 doji filter,锁定"识别 vs 质量分离"原则**:
- FVG 识别 = 纯三 K 几何 + session-break 排除
- 形态质量(doji / 长影 / displacement / killzone / HTF / 位置)全部是 quality flag,**不影响 emit**
- 下游 SOP / Confluence / Bias / Entry 引擎按需消费 quality flag

**Phase 2 落地**(commit `d2e10cc`):
- `pda_engine/fvg.py` 删除 `min_body_ratio` 字段 + doji 分支
- `fair_value_gap.yaml` v1.0 → v1.1 移除 `min_body_ratio` + `displacement_required` 参数,加分离原则注释
- `docs/design/fvg_detector.md` v3 → v4,新增 §3.7 铁则 + §15 Pine 对照矩阵
- 单测 T4 doji-filter → doji-emit;30/30 绿
- Pine 基准 alignment 83.8% → 92.75% (+8.9pp)

**Lock 状态**:**locked** (Patrick 2026-04-25 决策 #21)。
违反此原则的 detector 改动需要 (a) 升 design doc, (b) 新 memory 决策, (c) Patrick 签字。

**相关文档**:
- `docs/design/fvg_detector.md` v4 §3.1 / §3.7 / §15
- `instructions/Project_Memory_and_Strategy.md` 决策 21
- 跨会话 memory:`feedback_fvg_identification_vs_quality.md`

---

## 冲突 #032:FVG 与 NWOG/NDOG 的概念分层(B 类 — 2026-04-25 概念纠偏)

**来源 / 时间**:发现于 2026-04-25 19:30 Pine 基准 missed-case review;Patrick 当场纠偏。

**冲突内容**:
- 早期话术 / 注释把"FVG detector 跨 session-break 跳过"称作"过滤 NWOG/NDOG"
- 但 NWOG/NDOG 是 *独立 PDA*(`concepts/time/nwog.yaml` + `ndog.yaml`),不是被 FVG detector"过滤"的对象
- 错误话术会导致 Phase 2(FVG)和 Phase 5(NWOG/NDOG detector)边界混淆

**Patrick 权威裁决** (2026-04-25):
- FVG = 盘中 displacement 留下的三 K 几何空缺 (Phase 2)
- NWOG = Fri 16:59 → Sun 18:00 ET 的两 bar 周末 gap,生命周期 5 周 (Phase 5)
- NDOG = 17:00 → 18:00 ET 的两 bar 日结算 gap,生命周期 5 天 (Phase 5)
- FVG detector 跨 session 排除的几何空缺 → 归 NWOG/NDOG detector 识别,**不会丢失**

**Phase 2 落地**(commit `d2e10cc`):
- `pda_engine/fvg.py` `_crosses_session_break` docstring 改为"判定该几何空缺是否属于 FVG 范畴(NWOG/NDOG 由专门 detector 识别)"
- `fair_value_gap.yaml` v1.1 notes 加"FVG 与 NWOG/NDOG 的概念分层"段
- `docs/design/fvg_detector.md` v4 §3.1 加概念分层表格(类别/几何/成因/锚点/生命周期/Phase 归属/知识档)
- `instructions/Project_Memory_and_Strategy.md` 决策 21 纠偏延伸段
- 跨会话 memory `feedback_fvg_identification_vs_quality.md` 加 "Concept separation" 段
- 永久原则:**禁止说"过滤 NWOG/NDOG"**,正确话术 = "排除跨 session-break 形成的几何空缺"

**Lock 状态**:**locked** (Patrick 2026-04-25 直接锁定)

**相关文档**:
- `docs/design/fvg_detector.md` v4 §3.1
- `knowledge/concepts/time/nwog.yaml` + `ndog.yaml`
- `instructions/Project_Memory_and_Strategy.md` 决策 21
- 跨会话 memory:`feedback_fvg_identification_vs_quality.md`

---

## #019-r1: OB Reversal/Continuation 分类判据修订(2026-04-27 lock)

**修订前 (#019)**:reversal_ob 必需 sweep 前置,continuation_ob 不必需。
**修订后 (#019-r1)**:Phase 3 OB detector 不分类(formation_type=UNCLASSIFIED),
Phase 4 MSS detector 上线后按 displacement 方向 vs LTF 趋势方向回填。

**修订理由**:
- ICT 原义里 reversal vs continuation 的核心区分是 displacement 是否伴随结构反转
  (MSS vs BOS),不是 sweep 有无
- continuation OB 经常带 minor sweep,reversal OB 也可能不带 sweep
- 用 sweep 区分会系统性误分类,传导到 Phase 6 Entry 策略偏移

**Phase 4 回填逻辑**(详见 `docs/design/order_block.md` v2 §3.7):
- LTF 当时 bullish trend, OB.direction = bullish (displacement up) → CONTINUATION
- LTF 当时 bullish trend, OB.direction = bearish (displacement down) → REVERSAL
- LTF 当时 bearish trend, OB.direction = bullish (displacement up) → REVERSAL
- LTF 当时 bearish trend, OB.direction = bearish (displacement down) → CONTINUATION
- 否则保持 UNCLASSIFIED

**Phase 6 约束**:在 Phase 4 MSS 上线之前, Phase 6 Entry Model 不应根据 formation_type 区分入场策略
(避免 UNCLASSIFIED 状态导致策略漂移)。

**裁决**:Patrick 2026-04-27
**Lock 状态**:**locked**
**影响范围**:
- `knowledge/concepts/pda/order_block.yaml` v1.1 → v1.2(variant `requires_sweep` 改 false,sweep 从 `variant_required` 移到 `quality_modifiers`,新增"Phase 3 不分类"备注)
- `docs/design/order_block.md` v1 → v2(§2 OBFormationType 加 UNCLASSIFIED,§3.1 主流程改写,§3.3 sweep 改 quality flag,§3.7 Phase 4 回填路径,§3.8 quality flag 填充时序架构 convention,§8 / §10 / §11.2 / §13 同步)
- Phase 4 MSS detector 设计(尚未启动)— 必须实现 `find_recent_structure_state(window)` 接口供 OB 回填调用

**配套整改**(同次决策):
- 整改 2:`_find_cluster` 加 `truncated_at_data_start` 显式标记
- 整改 3:删除 OBState.MITIGATED(误判 stop hunt;真消化判定移到 Phase 5/6 用 state+age),新增 `had_stop_hunt_through_ob` quality flag
- 整改 4:`sweep_strength` Decimal 改为 `swept_liquidity_before` bool;Pydantic validator 强制与 sweep_ts/sweep_swing_price 一致
- 整改 5:架构级 quality flag 填充时序 convention(`docs/design/order_block.md` §3.8)— None=未知不当 False,推广至所有 PDA detector

---

## #033: 战略 pivot — Pine→Python 全栈替代 from-scratch detector(2026-04-28 lock,Decision #26 / ADR-005)

**位置**:`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`(主文档)+ `docs/ADR/005-pine-to-python-translation-policy.md`(ADR)+ `instructions/Project_Memory_and_Strategy.md` Decision #26 + `docs/IMPLEMENTATION_PLAN.md` v1.5

**冲突内容**:detector 实施方法论的根本性方向调整 — 从 from-scratch design doc + 30+ 单测 + benchmark 流程,切换到 Pine 社区指标翻译 + adapter 包装 + 视觉 sanity 流程。

**Patrick 权威裁决**(2026-04-28):**所有 detector(包括已完成的 Phase 2 FVG/IFVG + Phase 3.OB/Displacement)切换 Pine→Python 翻译路径**。**不接受沉没成本**(Patrick 明确语)。

**修订理由**:
- Phase 2 用 twingall(Pine 社区指标)作 benchmark + 92.75% 通过 → 已默认 Pine 是 ground truth
- Phase 3.OB 因 LuxAlgo SMC 口径不匹配 → Decision #24 跳 Pine benchmark 硬闸 → 产出"既不对齐 Pine 也无 canonical 验证"的 detector
- Phase 3.OB v2 整改是错路径上的精装修(根因没解决)
- 经济账:from-scratch ~9 周 vs Pine→Python ~2-3 周(节省 6-7 周差异化预算)
- 真差异化在 Phase 5/6/7(Confluence + Entry Models + Daily Bias LLM),不是 detector 几何精度

**保留资产**:
- Pydantic schema(state machine + quality flags + validator + None convention)
- 62 单测 black-box behavioral specs
- 知识库 yaml 概念定义
- L4 schema bridge

**实施**(详见 ADR-005 + IMPLEMENTATION_PLAN v1.5):
- Sprint 1.A:Phase 2/3 redo via Pine
- Sprint 1.B 并行:Phase 7 Daily Bias LLM 启动
- Sprint 2-5+:Phase 3 后续 + Phase 4 + Phase 5/6/7 + Phase 10+

**Lock 状态**:**locked** (Patrick 2026-04-28)
**影响范围**:全项目所有 detector 实施路径 + 全 detector 知识 yaml + 全 detector 设计文档 + 全 detector 代码 module docstring + 跨会话 memory + IMPLEMENTATION_PLAN v1.5 + ADR-005 + CHANGELOG v1.5

---

## #034: OB Pine 候选风险 — swing-based vs candle-based(2026-04-28 lock 部分,Decision #26 / #034)

**位置**:`docs/PINE_INDICATOR_INVENTORY.md` OB 段 + Decision #24(LuxAlgo SMC 不匹配)

**冲突内容**:Decision #26 锁定 Pine→Python 翻译路径,但 OB 概念在 Pine 社区**没有 ICT-canonical 候选**:
- LuxAlgo SMC OB 是 **swing-based**(swing high/low 失败后翻转 zone)
- ICT canonical OB 是 **candle-based**(反向收盘 K cluster + close-through anchor.open)
- 两者口径根本不一致(Decision #24 已确认)

**Patrick 权威裁决**(2026-04-28 部分 lock):
- (a) **优先**:Patrick 在 TV 上挑更接近 ICT canon 的 Pine fork(候选关键词:Drevax / +ts / ICT mentor 私推 / candle-based OB 实现)— **协助 ~30 分钟,Sprint 1.A 启动前完成**
- (b) **次选**:若没有 ICT-canonical Pine 候选,adapter 层修正 swing→candle 转换 + 写本 conflict 子条目记录
- (c) **底线**:OB v3 标 deferred,等 Phase 5 启动后再回头 — 但**不阻塞** Phase 3 后续 + Phase 5/6/7 主线
- **不要**:回到 from-scratch 路径(违反 Decision #26 战略 pivot)

**Lock 状态**:**部分 locked**(决策路径 lock,具体 Pine 候选待 Patrick TV 协助选)
**关联**:Decision #24 / Decision #26 / Decision #26.B

---

## #035: Taxonomy v2.1 全栈重构 — 5 层架构 + 7 类原子(2026-04-28 lock,Decision #27)

**位置**:`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`(主文档)+ `instructions/Project_Memory_and_Strategy.md` Decision #27

**冲突内容**:knowledge corpus 当前分类(`pda/` `liquidity/` `structure/` `bias/`)是工程视角(按"实现需要"分),不是 ICT canonical 概念视角(按"语义本质"分)。具体偏差:
- OB / Breaker / Propulsion 在 `pda/` 下 — 但它们是 Delivery State Change(CISD 家族),不是 gap-based PDA
- OTE 在 `pda/` 下 — 但它是 Dealing Range Fib 派生 Key Level,不是 atomic PDA
- Unicorn 在 `pda/` 下 — 但它是 Entry Model(Breaker ∩ FVG composition),不是 atom
- LS / MSS / CISD / Displacement 在 `liquidity/` 或 `structure/` — 但它们是 Events(运行时事件),不是静态 array
- MMBM/MMSM/MMXM/PO3/Profile 在 `structure/` — 但它们是叙事框架(narrative),不是 structure event
- Layer 1 atoms 漏 14 个 ICT 经典概念(BPR / VI / NWOG/NDOG/NY-RTH Opening Gap / Suspension Block / Mitigation/Rejection Block / NMO / True Day Open / RTH Open / M90 H/L / BOS / Inducement / Swing Point)

**Patrick 权威裁决**(2026-04-28):**全栈 taxonomy 重构,5 层架构 + 7 类原子分类**。

**5 层架构**:
- Layer 0 Data → Layer 1 Atoms → Layer 2 Detectors → Layer 3 SOPs → Layer 4 Engines → Layer 5 System
- **关键区分**:SOP yaml = 数据(规则声明),Engine = 代码(规则执行器);一个 Engine 跑多个 SOP

**Layer 1 Atoms 7 类**:
- A. Internal Liquidity (Gap)、B. Delivery State Change (CISD家族)、C. Key Levels、D. External Liquidity、F1. Events、F2. 叙事框架、F3. 时间 + F4. 基础原子(Swing Point / DOW Anchor)

**6 个 small Q lock**:
1. Stop Hunt = LIQUIDITY_SWEEP variant(避免重复)
2. MMSM 独立 yaml,与 MMBM 平级,MMXM 作父
3. Inducement 独立 yaml 进 F1 Event
4. Swing Point Detection 独立 atom
5. SOP yaml + Engine py 两个都有(本就两层)
6. Trading Plan Synthesis SOP 新建(Phase 8)

**实施路径**(详见 Decision #27 / 主文档):
- knowledge/concepts/ 目录重组(新 6 子目录 + 保留 time/)
- 7 个迁移 + 14 个新 atom yaml + 1 个新 SOP yaml + Stop Hunt variant 化
- GLOSSARY v1.0 → v2.0 / sops_inventory 同步 / IMPLEMENTATION_PLAN v1.6 / CHANGELOG v1.5.1
- Pine_Inventory_Hunting_List 按 v2.1 重写

**Lock 状态**:**locked**(Patrick 2026-04-28 6 Q 全部 lock)
**关联**:Decision #21 / #23 / #25 / #26 / #27;ADR-005

**与既有 Decision 关系**:
- Decision #21/#23/#25 锁定原则(识别/质量分离 / 概念定义属性 / quality flag fill convention)在 v2.1 atoms 全部继承
- Decision #26(Pine→Python pivot)+ ADR-005 不变;Pine inventory 按 v2.1 重写
- Decision #24(跳 Pine benchmark 硬闸)继承,适用于 v2.1 detector

**永久教训**:
- 工程视角分类 ≠ ICT canonical 概念视角分类;Layer 1 atoms 必须按 ICT canon 分,Layer 3 SOPs 按流程分
- PDA / SOP / Engine 三层显式化避免后续概念边界争议
- Decision #21 "识别 = 几何/结构条件" 中"结构"包括 atom 之间的组合关系(OB ⊃ Cluster+Displacement+Sweep)

---

## #036: LuxAlgo Breaker simplification vs ICT canonical (B 类,2026-04-29 lock,Decision #26)

**位置**:`src/ict_trader/pda_engine/breaker.py` Sprint 1.A.3 + `knowledge/concepts/delivery/breaker_block.yaml` formation_sequence

**冲突内容**:Breaker 形成判据在 LuxAlgo Pine vs ICT canonical (yaml) 不一致。

- **ICT canonical (yaml §formation_sequence)**:5 步严格判据 — swing identification → liquidity sweep → reverse displacement → MSS body close-through → 反色 K = Breaker
- **LuxAlgo Pine (line ~810)**:简化为 `if min(close, open) < element.btm: element.breaker := true`,即 OB body close-through OB 边界 → breaker = true(role flip)
- **LuxAlgo 不显式要求 sweep + MSS confluence**;只要 OB 被 mitigate / broken 就标 breaker

**Patrick 权威裁决**(隐含,Decision #26 LuxAlgo 4-Q lock 整体策略):**采用 LuxAlgo Pine 简化路径作 v3 实施**,Phase 4 MSS detector 上线后回填 `mss_confirmed` quality flag(Decision #21 quality flag 不作 emit gate)。

**实施细节**:
- v3 BreakerDetector 派生于 OrderBlockDetector(scan_closed_bars 调 OB.scan + derive_from_obs)
- OB 进入 OBState.BROKEN → 在 BROKEN ts 发射 BreakerBlock
- BreakerBlock.direction = 反色 OB.direction(role flip:bullish OB / support → bearish breaker / resistance,反之亦然)
- Geometry 继承 OB.high/low 不变(同 zone 反向角色)
- BreakerState 自有 4 状态(FORMED → TESTED → VALIDATED / INVALIDATED)
- mss_confirmed=None 默认(Phase 4 MSS detector 回填)

**与 ICT canonical 偏离**:
- LuxAlgo "broken OB = breaker" 包括非 sweep+MSS context 的 OB(纯 trend 反转也产生)
- ICT canonical 要求 sweep + structure shift,更严格
- 偏离风险:LuxAlgo 路径产 breaker 数量 > ICT canonical;Phase 5 Confluence Engine 通过 mss_confirmed quality flag 过滤可恢复严格 ICT 语义(Decision #21 quality flag fill convention)

**Lock 状态**:**locked**(Patrick 2026-04-29 隐含 lock via Decision #26 LuxAlgo 路径全栈)
**关联**:Decision #21 / #25 / #26;ADR-005

**永久教训**:
- Pine→Python 翻译路径接受"简化但功能等价 + quality flag 补语义" 模式
- Atom 层只发射 candidate;ICT canonical 严格语义在 Engine 层通过 quality flag 过滤恢复
- breaker_block.yaml formation_sequence 描述的是"理想 ICT 语义",v3 实施按 LuxAlgo 简化 + quality flag 标识 mss_confirmed 区分

---

## #037: LuxAlgo MSS/BOS 简化 vs ICT canonical 5-步硬序(B 类,2026-04-29 lock,Decision #26)

**位置**:`src/ict_trader/pda_engine/structure_event.py` Sprint 1.A.4 + `knowledge/concepts/event/mss.yaml` confirmation_sequence

**冲突内容**:MSS 形成判据在 LuxAlgo Pine vs ICT canonical 严格定义不一致。

- **ICT canonical(yaml §confirmation_sequence)**:5 步硬序 — LIQUIDITY_SWEEP → DISPLACEMENT → PD_ARRAY_REACTS → NEW_DELIVERY_CONTINUATION → SEQUENCE_VALIDATION。任何一步缺失 / 乱序 → MSS invalid(Advanced Ch 15 权威)。
- **LuxAlgo Pine(line ~340-380)**:简化为 `swing close-through + dir state machine`。close > swing_high 且 dir<1 → MSS bullish;close > swing_high 且 dir>=1 → BOS bullish。**没显式要求 sweep / PD array reacts / displacement ATR 倍数**。
- **BOS 没有独立 ICT canonical hard 5-step**(yaml bos.yaml 较宽松),所以分歧主要在 MSS。

**Patrick 权威裁决**(隐含,Decision #26 LuxAlgo 路径全栈):**采用 LuxAlgo 简化路径作 v3 实施**。ICT canonical 5-步硬序通过 quality flag chain 在 Phase 5 SOP 层恢复:

| ICT canonical step | quality flag(StructureEvent 字段) | 回填 phase |
|---|---|---|
| 1. LIQUIDITY_SWEEP | `prior_liquidity_swept: bool \| None` | Phase 4 LiquiditySweepDetector |
| 2. DISPLACEMENT(ATR-倍数) | `displacement_size_atr_multiple: Decimal \| None` | Phase 4 Displacement detector |
| 3. PD_ARRAY_REACTS | (隐含)Phase 5 Confluence Engine 检查 OB/FVG/Breaker 在 swing path 上 | Phase 5 |
| 4. NEW_DELIVERY_CONTINUATION | StructureEvent 自身就是 close-through(已隐含满足) | n/a |
| 5. SEQUENCE_VALIDATION | Phase 5 SOP MSS_DETECTION_SOP 链式 `is True` 验证 | Phase 5 |

**实施细节**:
- `StructureEventDetector` 同时输出 MSS + BOS(共用 swing identifier + dir state)
- `event_type = MSS if prior_dir != new_dir else BOS`(reversal vs continuation)
- `direction = BULLISH(close > swing_high)/ BEARISH(close < swing_low)`
- model_validator 强制 (a) new_dir 与 direction 一致 (b) MSS 必反转 (c) BOS 必延续
- 派生 backfill API:
  - `backfill_ob_formation_type(obs, events)` — Decision #019-r1:MSS context → REVERSAL OB,BOS context → CONTINUATION OB
  - `backfill_breaker_mss_confirmed(breakers, events, bars, lookback_bars=20)` — conflicts.md #036:Breaker formed 在同向 MSS 后 N 根内 → mss_confirmed=True

**与 ICT canonical 偏离风险**:
- LuxAlgo 路径产 MSS 数量 > ICT canonical(因为不要求 5-步硬序)
- Phase 5 Confluence Engine / Phase 6 Entry SOP 通过 `prior_liquidity_swept is True and displacement_size_atr_multiple >= 1.5` 等链式过滤恢复严格 ICT canonical 行为
- 严格 / 宽松两种行为 Engine 配置可切

**Lock 状态**:**locked**(Patrick 2026-04-29 隐含 lock via Decision #26 LuxAlgo 路径全栈 + Sprint 1.A.4 commit)
**关联**:Decision #21 / #26 / #019-r1;ADR-005;conflicts.md #036(Breaker 简化)

**永久教训**(同 #036 总结):
- Pine→Python 翻译路径接受"简化但功能等价 + quality flag 补语义" 模式(`feedback_pine_simplification_with_quality_flag_restoration` memory)
- Atom / Event 层只发射 candidate;ICT canonical 严格语义在 Engine / SOP 层通过 quality flag chain 恢复
- mss.yaml `confirmation_sequence` 描述的是"理想 ICT 语义",v3 实施按 LuxAlgo 简化 + quality flag chain 标识每一步

---

## #038: BSL/SSL 反 cluster aggregation + 简化状态机(D 类,2026-04-29 lock,Patrick 直接锁)

**位置**:`src/ict_trader/pda_engine/liquidity_pool.py` Sprint 1.A.5 + `knowledge/concepts/external_liq/{bsl,ssl}.yaml`

**冲突内容**:BSL/SSL 实施有两个争议点。

### 争议 1:cluster aggregation vs 1:1 swing 映射

- **LuxAlgo Pine 路径**:把 ATR 范围内的多个 swing high 聚合成一个 BSL 区(box-style),即 cluster。同样适用于 SSL。
- **Patrick 路径(2026-04-29 锁)**:**1 swing → 1 LiquidityPool entity,无 aggregation**。

**Patrick 拒绝 cluster 的理由**(隐含 + 项目原则推导):
1. **概念混淆**:cluster 把 BSL 与 EQH(Equal Highs)语义合并。我们 corpus 早就把它们分成两个独立 atom(`bsl.yaml` atomic 复杂度 / `equal_highs_lows.yaml` 独立 atom)。
2. **Decision #21 违反**:cluster 用 ATR 阈值作 emit gate(swing 间距 ≤ ATR/a 才聚合),违反"识别 = 几何/结构 + session-break,ATR 等量级是 quality flag"原则。
3. **失去可追溯性**:一个 cluster BSL 代表多个 swing 来源,下游 sweep 判定模糊(扫的是哪个 swing?)。

### 争议 2:5 状态机 vs 2 状态机

- **bsl.yaml § states 原版**:5 状态 ACTIVE / TAPPED / SWEPT / BROKEN / MITIGATED
- **Patrick 路径(2026-04-29 锁)**:**简化为 2 状态 ACTIVE / SWEPT**

**Patrick 简化理由**(隐含):
- TAPPED(wick 触及但未超过)、BROKEN(body close 穿越)、MITIGATED(突破后回踩作 S/R)→ 这些细分对**当前 atom 层不必要**;Phase 5 Confluence Engine 通过 `swept_by_bar_close: bool | None` quality flag 区分 wick-only-sweep vs body-close-through 即可还原 BROKEN 语义,MITIGATED 在 Phase 5+ 通过下游 event 识别。
- atom 层保持极简,避免过早的状态机膨胀。

### 争议 3:tier_classification

- **bsl.yaml § tier_classification 原版**:每个 BSL 按 TF(daily/h4/m5)分 major/medium/minor tier
- **Patrick 路径(2026-04-29 锁)**:**emit 时不填 tier;字段干脆不入 schema**

**Patrick 推后理由**(2026-04-29 原话:"tier 存在意义不是特别大,放到后面再说吧"):
- 当前 detector 只在单一 TF 上扫,emit-time tier 是机械推断(M5 detector → tier=minor),信息含量低。
- Phase 5 Confluence Engine 跨 TF 整合时再判 tier 更有意义(例如 M5 BSL 与 H1 BSL 在同一 price 附近 → tier 升级)。

**实施细节**:

```python
class LiquidityPoolType(StrEnum): BSL, SSL  # 单一 model + 类型 enum,不写两份镜像
class LiquidityPoolState(StrEnum): ACTIVE, SWEPT  # 仅 2 状态

# 1:1 swing 映射
for swing_high in detect_swings(bars):
    emit BSL(swing_idx=swing.idx, price=swing.price, direction=BULLISH)

# Sweep 判据
BSL.SWEPT when bar.high > pool.price(wick or body)
SSL.SWEPT when bar.low  < pool.price
swept_by_bar_close=True iff bar.close 也穿越(richer info for Phase 5)
```

**Lock 状态**:**locked**(Patrick 2026-04-29 直接锁,两轮指令:"BSL、SSL 不要采用 cluster概念" + "BSL、SSL 状态只有 Active 和 Swept。tier 存在意义不是特别大")
**关联**:Decision #21 / #26 / #27;`equal_highs_lows.yaml`(EQH/EQL 独立 atom);`feedback_pine_simplification_with_quality_flag_restoration` memory

**永久教训**:
- **Atom 不接受聚合语义**:atom 是最小可追溯单位(1 swing → 1 entity),聚合(EQH cluster / multi-TF tier)是 Engine 层职责
- **State machine 渐进式增长**:atom 层从最小状态机起步,subdivision 状态(TAPPED / BROKEN / MITIGATED)等到下游 Engine 真有 consume gate 需要时再加,不预设
- **"yaml states 5 个" ≠ "detector states 5 个"**:yaml 描述 ICT canonical 概念全图,detector 只取必要子集 emit;subdivisions 用 quality flag 暗中标记

---

## #039: Concept 类目 = atom 在下游 Engine 的"消费契约"(Architectural insight,2026-04-30 lock,Sprint 3.3 实施暴露)

**位置**:Sprint 3.3 entry_engine 完成后(commits `9c4cb9a` Unicorn + `66100da` OTE),回头审视 atom 在 entry detector 里的真实使用模式 → 发现 **concept taxonomy 类目(gap / delivery / event / external_liq / key_level / time / meta / narrative)不只是分类,而是 atom 在下游 Engine 中"扮演角色"的物理分层**。

**冲突内容**:Taxonomy v2.1(Decision #27)把 49 个 atom 分到 7 类目,但当时**类目设计动机是"组织目录结构"**(把混乱的概念扁平化分组)。Sprint 3.3 entry detector 实施后浮现:**类目其实是消费契约**,不是组织标签。

### 三层消费角色映射(Sprint 3.3 实测)

| 类目 | 例 atom | 在 entry detector 里的角色 | Decision #21 立场 |
|---|---|---|---|
| **gap / delivery / key_level** | FVG / IFVG / BPR / OB / Breaker / OTEZone / OpeningGap | **Trigger 几何** — 形成 entry zone(没它就不 emit)| 进 trigger gate |
| **event** | LiquiditySweep / CISD / MSS / BOS / Displacement / Inducement / SMT / SwingPoint | **Quality confluence** — 加 explain + supporting ref,**绝不 gate emit** | 进 quality flag |
| **external_liq** | LiquidityPool BSL/SSL / EqualLevels EQH/EQL / DOL / HTF Key Levels / M90 | **Target** — TP1 候选(对向流动性);TP2 来自 bias.DOL | 进 trade arithmetic |
| **bias / narrative** | DailyBiasOutput / MMBM / Power of 3 / Weekly Profile | **Direction filter + DOL TP2 + confidence quality** | NEUTRAL gate + quality |
| **time / meta** | Killzone / Macro Window / DXY / Intermarket | **Quality**(v0 全 None,等 layer 实施) | 进 quality flag |

### 实测消费清单(Sprint 3.3 v0)

**Unicorn**(7 类 atom):
- Trigger:`BreakerBlock`(delivery)+ `FVG`(gap)
- Quality:`LiquiditySweep` had_reversal=True(event)+ `StructureEvent` MSS(event)+ `Displacement`(event)
- Target:`LiquidityPool`(external_liq)+ `EqualLevels`(external_liq)+ `DailyBiasOutput.draw_on_liquidity_target`

**OTE**(6 类 atom):
- Trigger:`OTEZone`(key_level)+(`FVG` OR `OrderBlock`)(step 4 confluence)
- Quality:`StructureEvent` MSS(event,leg 之后)+ `LiquiditySweep` had_reversal=True(event,leg 之前 Stop Hunt)
- Target:同 Unicorn

**未消费 atom**(13 个里 4 个 + 36 个未实现):
- `IFVG`(gap)— 是 CISD parent,等 v1 IFVG entry model 用
- `CISD`(event)— canonical 是 LTF trigger,v0 step 7 留 v1
- `BPR`(gap)— canonical 是反应 zone,等 v1 进 OTE quality(BPR 在 OTE 区是强 confluence)
- `OpeningGap` NWOG/NDOG(gap)— Phase 5 Confluence 用(session 切换 gap)

**关键观察**:**没消费 ≠ 实现错**,而是对应 entry model 还没启动(IFVG / Silver Bullet / ICT 2022 / Turtle Soup 等 6 个 entry model 都未实施)。Atom 库存的"利用率"完全由"启动了多少 entry model + Engine"决定 — atom_minimalism 的下游侧验证。

### 反推 Sprint 3.4 Confluence Engine v0 设计约束

之前(2026-04-30 启动 Sprint 3.3 前)我提议 Confluence Engine v0 用 5 维度评分:`geometry / bias_alignment / event_confluence / liquidity_proximity / freshness`。当时是凭空设计,Patrick 质疑"我们还在正确的实施路径么"。

Sprint 3.3 entry detector 实施后,**5 维度其实正好对应 concept taxonomy 类目**:
- `geometry` ≈ trigger 几何类(gap/delivery/key_level)的 quality flags(size_ticks / shape / freshness)
- `bias_alignment` ≈ bias 类
- `event_confluence` ≈ event 类
- `liquidity_proximity` ≈ external_liq 类
- `freshness` ≈ 通用(所有类都可有)

**Sprint 3.4 v0 应该按 concept 类目维度打分**,而不是凭空想 5 维度。这给 Confluence Engine 一个**自然的、可解释的、跟 corpus 一致的**评分骨架。

### Decision #21 在新框架下的位置

Decision #21(trigger / quality 严格分离)在新框架下 = "**trigger 类 atom 进入 trigger gate;event 类 atom 进入 quality flag,绝不 gate**"。这是 Decision #21 的**物理实现规则**,不是新约束 — 但写出来后清晰了一截。

### Atom yaml 是否需要补 `consumer_role` 字段?

考虑过让每个 atom yaml 加一个字段 `consumer_role: trigger | quality | target | bias_filter`,让契约显式化。**结论:暂不加**,理由:
- yaml 已经有 `category`(gap / event / external_liq /...),从 category 一步派生 role 即可,无需双倍维护
- 真正的契约执行点在下游 Engine 代码里(每个 entry/Engine 显式查 `snapshot.fvgs / .events / .pools` 不同字段),yaml 加字段只是文档化重复

**如果**未来 Engine 多到管不过来(>8 个 Engine 都要写"我消费 trigger 类"映射),再考虑提取成 yaml 字段或 helper。

**Lock 状态**:**locked**(2026-04-30,Sprint 3.3 实测后,Patrick "先留痕")
**关联**:
- Decision #21(trigger/quality 分离 — 现在有了类目维度的物理化)
- Decision #27 / Taxonomy v2.1(类目分层 — 现在有了"消费契约"语义,不只是组织)
- Decision #26(Pine pivot — 不影响,atom yaml 仍是来源)
- `feedback_atom_minimalism`(下游消费决定上游 atom 必要性 — 本条目是其反推:"未实现的 atom = 未启动 entry model 的副作用")

**永久教训**:
- **Concept 类目是契约,不是分类**:gap/delivery/key_level → trigger;event → quality;external_liq → target;bias → direction filter + target 兜底
- **新 Engine / Entry Model 启动时,先按类目挑 atom**:翻 yaml 类目,不要平等对待 49 个 atom;每个类目对应一个角色,自然过滤
- **Atom 利用率审计 = entry_model 启动度 × concept 类目覆盖率**:Sprint 3.3 启动 2 个 entry model,Unicorn 用 7 类 / OTE 用 6 类;启动率提升后 atom 库存利用率会自然上升,不需要"先备库存"
- **Confluence Engine 设计骨架 = concept 类目**:5 类目 → 5 维度;不要凭空想权重维度
- **Decision #21 的物理化**:trigger/quality 不是抽象划线,是"trigger 类 atom 进入 if 判定 + event 类 atom 进入 quality_flags 字段"的 mechanical 规则

---

## #040: ARMED setup INVALIDATED 误触发(passive limit-order 语义,2026-04-30 lock,Sprint 3.4 实施暴露)

**位置**:Sprint 3.4.A `setup_engine/engine.py` 初版的 `_step_armed()` 写了一个 `_close_past_sl()` 分支:`bar.close < setup.sl_price`(bullish)/ `bar.close > setup.sl_price`(bearish)→ 转 `INVALIDATED` with reason `INVALIDATED_SL_BREACH`。Sprint 3.4.B Simulator 写完后第一次跑 happy-path 单测就发现:**任何 close 落在 SL 错边的 bar 都会触发 INVALIDATED**,即使 price 还在远离 entry zone(根本没 tap),setup 已经提前死了。

**冲突内容**:把 "close past SL pre-fill" 当 INVALIDATED 触发 vs. ICT 操作语义里 ARMED setup = passive limit-order 的真实合同。

### ICT canonical 操作语义(本条目锁定)

ARMED setup = **被动 limit order**,挂在 entry_price 等待价格回踩。在 fill 之前:
1. **唯一 closing 路径** = price tap fill(bar.low ≤ entry ≤ bar.high)→ `TRIGGERED → FILLED`,或 `entry_wait_bars` 倒数耗尽 → `EXPIRED`
2. **SL / TP 仅 post-fill 适用** — 持仓后 protective / target,挂单状态下 SL 无意义
3. **Bias-flip / structural break 才是真 INVALIDATED** — daily bias 翻转、breaker 失效、HTF narrative 反转 等 *外部信号*,不是价格本身

把"价格目前在 SL 错边"当 INVALIDATED 是把 fill-后状态机硬塞进 fill-前状态机,语义错位。

### 实测复现路径(Sprint 3.4 happy-path)

Sprint 3.4.B `test_setup_invalidated_emits_no_trade` 起初用了空 candle 列表(no bars → no fills),结果 v0+ 我们考虑**任何**close-past-SL 都触发 INVALIDATED 时,以下 happy-path 会被错杀:

```
ARMED bull setup: entry=18000, sl=17985
bar 0: o=18020, h=18025, low=18016, c=18018  ← close 18018 < entry but > sl → 不触发
bar 1: o=18018, h=18020, low=17980, c=17982  ← close 17982 < sl 17985 → 误判 INVALIDATED!
```

但 bar 1 的 low=17980 也已经 tap 过 entry 18000(low ≤ entry ≤ high)→ 应该先 fill 再考虑 SL,而不是同 bar 直接 invalidate。

实际上更糟糕的场景是 **entry zone 远高于当前价**:bull setup entry=18100,价格在 17900 一带震荡,每根 close 17900 < sl(假设 sl=17995)就 INVALIDATED — 但 setup 实际上没 tap 过、没 fill、连 trigger 机会都没给。

### 修复(Sprint 3.4.A 内)

`_step_armed()` 删除 `_close_past_sl()` 分支(模块层面 `_close_past_sl` 助手保留,**v1 bias-flip path 可能复用**),保留两条退出:
1. `_bar_taps_entry()` → ARMED → TRIGGERED → FILLED(同 bar 即时 fill,v0)
2. `bars_since_armed >= entry_wait_bars` → EXPIRED

INVALIDATED 路径在 v0 仍保留 transition reason `INVALIDATED_SL_BREACH` + `BIAS_FLIPPED` 但**没有任何代码路径**走它们 — 留给 v1 bias-engine integration 用。Sprint 3.4.B Simulator 单测 `test_setup_invalidated_emits_no_trade` 已对应改成"v0 没有 INVALIDATED 路径,任何 setup 都不应进 INVALIDATED 状态"占位。

代码留痕:`src/ict_trader/setup_engine/engine.py` `_step_armed()` 注释段(Sprint 3.4 上下游问题 #1 标注)。

### Sprint 3.4.C E2E 暴露的二阶问题

E2E 单测构造 200-bar stream,3 场 bullish/bearish/neutral 全 pass。E2E 没有暴露新的 上下游 bug — 但**确认了一个隐含约束**:`SetupStateEngine` 当前是单 setup 集合的串行推进,**多 setup 共用一个 candle bar 时,事件 emit 顺序由 `dict` 插入顺序决定**(Python 3.7+ dict 保序)。

这在 v0 OK,但**v1 引入 risk gate / max_concurrent / 资金分配后**,如果两个 setup 同 bar 同时 fill,谁先获得资金额度需要 explicit policy。本 sprint 不修,**留 v1 Risk Manager 设计时显式化**。

### Sprint 3.4 浮现的"上下游问题 #1"教训(永久)

**永久教训**(2026-04-30 锁,跨 Engine 适用):
- **Engine 状态机的 pre-fill / post-fill 必须显式分相**:同一字段(SL / TP)在两个相之间的语义不同,不能合用一段判定。**Pre-fill = 等待 + 超时 + 外部 INVALIDATED;Post-fill = SL / TP / EOD 退出**。把 post-fill 判据当 pre-fill INVALIDATED 是 setup 状态机最容易踩的雷
- **孤立单测过 ≠ pipeline 过**:Sprint 3.4.A SetupStateEngine 单测全 pass,但 Sprint 3.4.B Simulator wire-up 后 happy-path 第一跑就暴露 INVALIDATED 误触发。**这印证了 Patrick "早打通早发现" 纪律** — 上下游联调必须 sprint 内做,不能全靠下游单测兜底
- **passive limit-order 语义不是只对 ARMED**:同样原则适用于未来的 partial-fill / scale-in / re-entry — 任何"挂着等价格"的状态都是 passive,不能用主动持仓的 SL/TP 判定
- **保留语义占位但不接代码**:transition reason `INVALIDATED_SL_BREACH` / `BIAS_FLIPPED` 留 enum 不删 — v1 真接 bias engine 时直接 wire,不用重定义。**arch surface 比 code path 长寿**

**Lock 状态**:**locked**(2026-04-30,Sprint 3.4.A 修复 + 3.4.B Simulator 复跑 + 3.4.C E2E pipeline 验证;Patrick "早打通早发现" 直接锁)
**关联**:
- Sprint 3.4.A commit `1f20c7b`(WIP)+ A33d2c6 handoff 记录 + 本次 3.4.C E2E commit
- ADR-009(EOD force-close 15:55 ET)— 本条目修法保留 EOD path 不动
- `feedback_handoff_discipline`(commit before pause + 上下游问题 sprint 内闭环)
- v1 Risk Manager(Phase 10)将处理 multi-setup 同 bar 资金竞争 policy
