# Phase 3.2 Order Block 可翻译性诊断

**Status**: Draft — pre-design-doc(Decision #14 要求的 kickoff 第一步)
**Date**: 2026-04-25 20:50
**Source**: `knowledge/concepts/pda/order_block.yaml` v1.0 + `cisd.yaml` + `conflicts.md` #005 / #019

> 这份诊断是为了在写 design doc 前显性化所有未决决策。Patrick 定调后才进 design。

---

## 0. 诊断结论

| 项 | 状态 | 阻塞? |
|---|---|---|
| L2 yaml 完整度 | OB v1.0 全字段完整,CISD v1.0 全字段完整 | ❌ 否 |
| 与 ICT 教学一致性 | 二元论(OB=结构 / CISD=事件)采纳,7 大衍生 MVP 只做 OB+Breaker | ❌ 否 |
| Phase 顺序问题 | **OB 依赖 CISD + Displacement,但它们都在 Phase 4** | ✅ **是** — 需 Patrick 决策 |
| Decision #21 适用性 | OB 的 displacement-follows 是 *识别条件* 还是 *质量*?**不同于 FVG** | ✅ **是** — 需 Patrick 决策 |
| validation_mode 三选一 | yaml 已并存三种,默认 `displacement_follows`(冲突 #019) | ⚠️ 需确认默认 |
| 状态机复杂度 | 7 state vs FVG 4 state,多 `formed/validated/broken/nullified` | ❌ 否(可建模) |
| Pine 基准 | OB 在 TV 社区有指标(LuxAlgo / DeWa / etc)— 待选 | ⚠️ 待选 |

**两个真正的阻塞决策**(Patrick 一句话即可):

### Q1:OB 的 "displacement 跟随" 是识别条件还是质量?

**FVG 案例参照**(Decision #21):
- FVG = 三 K 几何缺口 → emit
- displacement 是 quality flag,**不影响 emit**
- 因为没有 displacement 也是真有"几何空缺",只是质量低

**OB 的物理含义不同**:
- OB = "Smart Money 在此入场的最后反向收盘 K 线"
- "Smart Money 入场"的*证据* = 紧接着出现 displacement(否则就是普通的反向收盘 K,不是 SM 锚点)
- 所以 displacement 跟随**可能是 *构成定义* 的一部分,不是质量**

**两条路**:
- **(A) 严格沿用 Decision #21**:OB = 任意反向收盘 K → emit,displacement 是 quality flag
  - 优点:detector 单一职责,识别简单,与 FVG 同样原则
  - 缺点:emit 大量"伪 OB",下游 SOP 要做主要过滤;Pine 社区指标可能不会这么做(降对齐度)
- **(B) OB 特例**:OB = 反向收盘 K **AND** 紧接着有 displacement → emit
  - 优点:emit 的就是真 OB,语义清晰
  - 缺点:Decision #21 铁则需要扩展为"识别 = 几何 + 必要的前置/后置事件"
  - 下游消费简单

**我的倾向**:(B)。理由:OB 与 FVG 不同,FVG 的"三 K 缺口"本身是市场留下的*事实*(物理几何成立);OB 的"反向收盘 K"如果没 displacement 跟随,就*不是 SM 入场点*,只是普通 K。这等于说"OB 的几何定义"必须包含"后续 displacement"。

**等 Patrick 拍板**。

### Q2:OB 依赖 CISD + Displacement,Phase 顺序怎么走?

**事实**:
- IMPLEMENTATION_PLAN Part 4.3 阶段 3:OB / Breaker / Propulsion / Unicorn / OTE
- IMPLEMENTATION_PLAN Part 4.3 阶段 4:MSS / **CISD** / **Displacement** / Liquidity Sweep / Dealing Range / Premium-Discount
- OB.depends_on: CISD(Phase 4)+ DISPLACEMENT(Phase 4)

**三个选择**:
- **(α) 维持顺序**:Phase 3 OB 用 *简化代理* 实现 CISD/Displacement(就像 FVG `_displacement_flag` 内联了 ATR-14 计算 — 不调 Phase 4 的 `DisplacementDetector`)
  - 优点:不动 baseline 顺序,Phase 3 自包含
  - 缺点:Phase 4 上线后要回 Phase 3 把内联代理换掉;有重复代码风险
- **(β) 重排顺序**:把 CISD + Displacement 提前到 Phase 3 第一步,OB 之前
  - 优点:OB 实现时可以直接用专门 detector,代码干净
  - 缺点:Phase 3 范围扩大;改 baseline(v1.4 → v1.5);CISD/Displacement 是 Structure 事件,严格说不属于 PDA family
- **(γ) 折中**:Phase 3 只实现 Displacement(它在 Decision #14 调研中已经在 FVG 内被简化代理过,提前到 Phase 3 OB 之前作为共用工具),CISD 留 Phase 4
  - OB 用 Displacement detector + 自己的 "CISD-like" 启发式判定(body close through 最后反向 K)

**我的倾向**:(γ)。`pda_engine/fvg.py` 已有 `_displacement_flag` 内联(虽然只是 quality flag),Phase 3 抽出为 `displacement.py` 服务 OB 是顺水推舟;CISD 则是更复杂的 sequence event,值得留 Phase 4 完整做。

**等 Patrick 拍板**。

---

## 1. yaml 字段诊断(逐条)

### 1.1 `formation_conditions.required`(line 47-50)
```yaml
required:
  - "必须有 displacement 跟随 (不是小幅运动,见 DISPLACEMENT.parameters)"
  - "displacement 方向与 OB 反色方向相反"
  - "OB 候选蜡烛的 open-close 形成实体"
```
**诊断**:
- "displacement 跟随" → **Q1 待决**(识别 vs 质量)
- "displacement 方向与 OB 反色相反" → 这是几何描述,bullish OB(下跌收盘 K)+ 后续上涨 displacement = 几何定义;无歧义
- "open-close 形成实体" → 严谨说,**doji 不算 OB**?这与 Decision #21 "FVG doji 也 emit" 有张力:FVG 的"几何空缺"在 doji-mid 也成立,但 OB 的"反向收盘 K"在 doji-OB 是模糊的(open ≈ close,谈不上"反向收盘")
- **决策**:OB 的"反向收盘"含义 = `close < open` (bullish OB) 严格(doji `close == open` 排除),**这是几何条件不是质量**

### 1.2 `formation_conditions.preferred`(line 51-54)
```yaml
preferred:
  - "Displacement 必须留下 FVG (Playbook 口径)"
  - "与 HTF narrative 方向一致"
  - "位于 HTF PD Array 附近"
```
**诊断**:
- "Displacement 留下 FVG" → 冲突 #019 三种 validation_mode,默认 `displacement_follows` 不要求 FVG 跟随
- HTF narrative + HTF PDA 位置 → 明确是 quality flag(`htf_aligned`, `at_htf_pda`)
- **决策**:全部走 quality flag,不影响 emit

### 1.3 `parameters.validation_mode`(line 171-175)
```yaml
- name: validation_mode
  default: "displacement_follows"
  allowed: ["imbalance_follows", "displacement_follows", "breakout_validated"]
```
**诊断**:三种 validation_mode 是冲突 #019 并存方案。
**决策**:Phase 3 MVP 只实现 `displacement_follows`(默认,Advanced Ch4 权威);其他两种在 yaml 留作未来扩展但 detector 不实现。
**提交档**:在 `docs/design/order_block.md` §10 TODO 列出"Phase X+ 实现其他两种 validation_mode 的扩展点"。

### 1.4 状态机(7 状态)
```
formed → active → tested → validated
                       ↓
                     broken
active → nullified  (RB tap-back)
```
**诊断**:与 FVG 4 状态的对比
| FVG 状态 | 类比 OB 状态 |
|---|---|
| ACTIVE | active(已被 displacement 跟随的 OB) |
| TESTED | tested |
| MITIGATED | broken(实体收盘穿越) |
| INVERTED | (OB 没有完全对应,有点像 broken 后角色翻转 → Breaker)|

OB 多出来的:
- `formed` — 候选 OB 还没被 displacement 跟随确认(Q1 决定要不要这个)
- `validated` — 价格反应后延续(FVG 没有这个,FVG 的 "tested 后跟着延续" 是隐含的)
- `nullified` — RB tap-back(MVP 范围外?Lec 14 高级)

**决策**:
- 如果 Q1 选 (A) 严格 Decision #21,`formed` 是有用状态(emit 时即 formed,等 displacement 跟随才 active)
- 如果 Q1 选 (B) OB 特例,`formed` 可能省略(emit 即 active,因为 displacement 跟随已是 emit 条件)
- `nullified` Phase 3 MVP **延后**(Lec 14 高级 RB 概念,与 OB MVP scope 无关,Phase 9 处理)

### 1.5 `parameters.sl_buffer_ticks` / `open_entry_offset_ticks`
**诊断**:这俩是 Entry SOP 的参数(SL/Entry 的具体 offset),**不属于 detector**。Phase 6 Unicorn / Phase 6 OTE Entry 引擎消费。
**决策**:detector 不消费这俩参数;design doc §10 标注"Phase 6 Entry 引擎用"。

---

## 2. Decision #21 在 OB 上的应用清单

| OB 维度 | 类型(按 Decision #21 分) | 备注 |
|---|---|---|
| 候选 K = 反向收盘 K (bullish: close<open / bearish: close>open) | **结构** | doji 排除 |
| 候选 K 后跟随 displacement | **Q1 待决**(识别 or 质量) | 我倾向识别 |
| Displacement 方向与 OB 反色 | **结构** | 几何成立条件 |
| Displacement 留下 FVG | quality flag | `displacement_left_fvg`,Playbook 口径要求,默认不强制 |
| HTF narrative 一致 | quality flag | `htf_aligned`,Phase 7 Bias 引擎填 |
| HTF PDA 位置 | quality flag | `at_htf_pda`,Phase 5 Confluence 引擎填 |
| Killzone / Macro 时间窗 | quality flag | `in_killzone`,Phase 5 时间引擎填 |
| 与 CISD 关联 | **结构** | OB 是 CISD 的物化载体(冲突 #005 二元论) |

---

## 3. Pine 基准选项

**TV 社区 OB 指标候选**:
1. **"LuxAlgo - Smart Money Concepts"** — 复合指标,含 OB / FVG / BoS / CHoCH;OB 部分基于 swing 反向 K 线
2. **"DeWa - Order Block Detector"** — 专门 OB 指标
3. **"Tradingview Built-in Order Block"** — 不存在,TV 没有官方 OB

**推荐**:LuxAlgo SMC(已经活跃,且和 FVG 一起做了 Pine benchmark 的话可以复用同一指标拉两类标记)。

**等 Patrick 选**(PR step:Patrick 在 TV 加载该指标 + 我自做 +ts fork 暴露时间戳)。

---

## 4. 与 FVG 的对比矩阵

| 维度 | FVG | OB |
|---|---|---|
| 输入数据 | 3 根 K 线 | 1 根 K 线 + 后续 N 根 displacement bar(N≤?) |
| 几何确定性 | 100%(3 K 之间是否有空缺) | ~80%(候选 K 容易找,displacement 跟随是后续判定) |
| 状态机 | 4 state | 7 state(MVP 可能 5-6 state) |
| 依赖外部 | 无 | CISD + Displacement(Phase 顺序问题) |
| Pine 社区指标 | twingall(简单) | LuxAlgo SMC(复合) |
| Quality flag | strength / has_displacement / htf / killzone | htf / killzone / displacement_left_fvg |
| 入场点 | CE | MT(50%)/ open ± 3 ticks / edge |
| 反转触发(IFVG/Breaker) | body close-through → IFVG | body close-through → Breaker |

**核心观察**:OB 比 FVG 复杂度高 ~1.5×,但**架构上同质**。FVG 走通的工具链(design doc / 30 测试 / Pine benchmark / L4 demo)直接复用即可。

---

## 5. 等 Patrick 决策的清单

| # | 决策 | 选项 | 我倾向 |
|---|---|---|---|
| Q1 | OB displacement-follows 是识别还是质量? | (A) 沿用 Decision #21 / (B) OB 特例 | **(B)** |
| Q2 | OB 依赖 CISD/Displacement 的 Phase 顺序? | (α) 内联代理 / (β) 重排 / (γ) 只提前 Displacement | **(γ)** |
| Q3 | validation_mode Phase 3 MVP 实现哪几个? | 全 3 个 / 仅默认 displacement_follows | **仅默认** |
| Q4 | `formed` 状态是否保留? | 保 / 与 Q1 联动 | **看 Q1**(选 B 则可省) |
| Q5 | `nullified` 状态 Phase 3 MVP 实现? | 实现 / 延后到 Phase 9 | **延后** |
| Q6 | Pine 基准选哪个? | LuxAlgo SMC / DeWa / 其他 | **LuxAlgo** |

---

## 6. 下一步

Patrick 拍板 Q1-Q6 后:
1. 我跑 `/plan-eng-review` 产出 `docs/design/order_block.md` v1
2. 自己分叉 `LuxAlgo SMC` Pine 加 +ts label fork(类似 twingall +ts)
3. 实现 `pda_engine/order_block.py` + 30 测试
4. 跑 Pine benchmark,目标 alignment ≥ 70%
5. L4 demo 跑通,schema bridge 验证 OB → Order

预估时长:3-5 天(参考 Phase 2 FVG 的实际 ~2.5 天 + OB 复杂度系数 ~1.5×)。
