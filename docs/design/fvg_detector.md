# Design: FVG + IFVG Detector (Phase 2 PILOT)

**Status**: Draft v4 — Pine benchmark + identification/quality 分离原则锁定
**Date**: 2026-04-25
**Scope**: Phase 2 PILOT (ADR-001 v2 / IMPLEMENTATION_PLAN v1.3 / Memory Decisions #14/#15/#16/#17/#21)
**L2 source**: `knowledge/concepts/pda/fair_value_gap.yaml` v1.1 + `knowledge/concepts/pda/inversion_fvg.yaml` + `knowledge/GLOSSARY.md` + `knowledge/conflicts.md`

**v4 changes vs v3**(Pine benchmark 83.8% → 验证 + Patrick 2026-04-25 锁定):
- §3.1 删除 doji 过滤(`min_body_ratio`)— 以前混进识别条件,现还回 quality 维度
- §3.7 新增"识别 vs 质量"分离原则(本 doc 作为铁则锁定,YAML / code 同步)
- §4 edge case #1 / #27 改写:doji-mid bar 仍 emit, 由 strength=weak / has_displacement=False 表达低质
- 新增 §15 Pine 基准与本 detector 的对照矩阵

**v3 changes vs v2**(决策 16 全局熔炉后回修):
- §8 Killzone / session 时间引擎 **Phase 5**(非 Phase 4),IFVG Entry model Phase 9 明文 out-of-bounds
- §12 Event 化明确为 **Phase 2 detector 纯函数,Event 由 Phase 5 `HTF_PDA_DETECTION_SOP` 包装**(对齐 `events.yaml` 分层)
- 撤回 v2 草拟的 Pine Script 投影产出路径 — 决策 16 全局熔炉后发现浪费工作量,复用 twingall 社区指标足矣(对齐 ADR-004 "TV 非生产路径")
- 撤回 v2 草拟的风控参数改动(保 baseline 2%/25%/3 次,Patrick 明确指令覆盖 SOUL 示例)
- 新增 §14 **Observer Batch 1 吸收清单**:O-1.4 推动 Phase 2 加"FVG size distribution 快分析"软门槛

**v3 → v4 不变部分**:§1 YAML override / §2 数据结构 / §3.2-3.6 状态机 / §6 test matrix / §7 性能 / §9 DoD / §10 TODO / §12 L4 接入视角 / §13 实施 gate(全部保留)

---

## 0. Phase 2 要交付的是一个能下单的 detector,不是一份文档

这份 doc 是 L2→L3 翻译产物,不是目的。Phase 2 PILOT **通过的标志不是"design doc 审过 + 单测绿"**,而是:
- FVG/IFVG detector 布尔输出
- 接入 Top-Down 链条(至少 HTF PDA 层消费得上)
- 能驱动 Phase 6 Entry Model 的入场候选过滤(L4 接入)

如果 Phase 2 结束时 detector 跑在孤立沙盒里没人接消费,PILOT 失败。SOUL 铁则。

---

## 1. L2 YAML 权威性 override

YAML 多数字段权威,但 2026-04-24 Patrick 交易员视角纠偏:

> **FVG 本质 = 三根 K 线形成的空缺(几何结构)。**
> **Displacement / HTF 一致 / Killzone 都是 FVG 的"高质量修饰",不是 formation 前提。**
> **IFVG = 原 FVG 被 candle body 反向 close through 后的对偶结构,方向翻转;IFVG 本身也不依赖 displacement 作为 formation。**

### 1.1 YAML 的 bug

`fair_value_gap.yaml` line 48 `formation_conditions.required` 列了 "必须由 displacement 产生" — 这是**误分类**。Patrick 交易员视角下:

| YAML 原归类 | 正确归类 |
|---|---|
| `formation_conditions.required`: "必须由 displacement 产生" | `quality_modifiers`: displacement 强化 FVG 质量 |
| `usage.preconditions`: "HTF narrative 支持方向" | `quality_modifiers`: HTF 一致性是入场信号的质量筛 |
| `usage.preconditions`: "在 Killzone 或 Macro 内" | `quality_modifiers`: 时间窗增强可靠性 |

### 1.2 本 doc 作为真相源

- **Formation**: 纯几何(FVG 三 K 空缺 / IFVG body close through)
- **Quality flags**: displacement / HTF-aligned / in_killzone 全部 emit 为字段,**不拒信号**
- **Downstream filter**: Phase 5 Confluence / Phase 7 Bias / Phase 6 Entry Model 按自己需要过滤

YAML + conflicts.md 在 Phase 2 PILOT 通过后回修(§10 TODO)。

---

## 2. 数据结构(Pydantic)

```python
class FVGDirection(StrEnum):
    BULLISH = "bullish"   # BISI: K[i-1].high < K[i+1].low
    BEARISH = "bearish"   # SIBI: K[i-1].low  > K[i+1].high


class FVGState(StrEnum):
    ACTIVE    = "active"
    TESTED    = "tested"
    MITIGATED = "mitigated"
    INVERTED  = "inverted"   # 终态:触发 IFVG 伴生


class IFVGState(StrEnum):
    FORMED    = "formed"
    ACTIVE    = "active"
    TESTED    = "tested"
    VALIDATED = "validated"
    FAILED    = "failed"


class FVGStrength(StrEnum):
    WEAK            = "weak"
    QUIETLY_STRONG  = "quietly_strong"
    EXCEPTIONAL     = "exceptional"


class FVG(BaseModel):
    id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection

    left_ts:  datetime   # K[i-1]
    mid_ts:   datetime   # K[i]
    right_ts: datetime   # K[i+1]

    top:      Decimal    # 上沿
    bottom:   Decimal    # 下沿

    state: FVGState = FVGState.ACTIVE
    state_history: list[tuple[FVGState, datetime]] = []

    # Quality flags — never reject formation
    strength: FVGStrength
    has_displacement: bool | None    # None = 前 14 根无 ATR,不可判定
    htf_aligned: bool | None = None  # Phase 7 Bias 引擎填充
    in_killzone: bool | None = None  # Phase 4 时间引擎填充

    inverted_into_id: UUID | None = None  # 若 INVERTED,指向伴生 IFVG

    @computed_field
    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)

    @computed_field
    @property
    def size(self) -> Decimal:
        return self.top - self.bottom


class IFVG(BaseModel):
    id: UUID
    parent_fvg_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection    # 与父 FVG 相反

    top: Decimal               # 继承父 FVG
    bottom: Decimal
    formed_ts: datetime        # 触发 inversion 的 bar close 时间戳

    state: IFVGState = IFVGState.FORMED
    state_history: list[tuple[IFVGState, datetime]] = []

    # Quality flags
    had_stop_hunt_before: bool | None = None   # Phase 4 前:用简化代理
    had_displacement_on_invert: bool = False
    in_killzone: bool | None = None
    htf_aligned: bool | None = None

    @computed_field
    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)
```

**设计决定**: FVG 和 IFVG 分两个 entity, `parent_fvg_id` 关联。FVG 进 `INVERTED` 终态,同时创建新 IFVG(`FORMED`)。审计 / 回放友好,下游分析 FVG-count / IFVG-count 不混。

---

## 3. 检测算法

### 3.1 FVG formation (纯几何)

对每根已闭合 bar `K[i]`(i ≥ 2):

```
if K[i-1].high < K[i+1].low:
    direction = BULLISH
    top       = K[i+1].low
    bottom    = K[i-1].high
elif K[i-1].low > K[i+1].high:
    direction = BEARISH
    top       = K[i-1].low
    bottom    = K[i+1].high
else:
    continue  # 无空缺
```

**结构性排除**(只两条 — 几何噪声 + 跨 session 边界的非-FVG 空缺):

```
# 1. 最小空缺(YAML min_size_ticks=1,tick_size 从 config/instruments.yaml)
#    仅排除 0-tick 或亚-tick 噪声, 不是质量过滤
if (top - bottom) < min_size_ticks * tick_size(symbol):
    skip

# 2. 跨 session break (周末 / 17:00-18:00 ET 日结算等)
#    —— 这个空缺不是 displacement 留下的 imbalance, 它是 *别的* PDA
#    (NWOG / NDOG / settlement gap), 由 Phase 5 NWOG/NDOG detector 独立识别.
#    FVG detector 只负责"这空缺是不是由盘中 displacement 形成", 不重复做 NWOG/NDOG 的活.
if crosses_session_break(K[i-1].close_ts, K[i+1].open_ts):
    skip
```

**显式不再做的过滤**(v4 删除):
- ❌ doji 过滤 (`min_body_ratio`) — 中间 K 形态不影响是否 FVG, 影响的是质量
- ❌ displacement 必需 — 改为 `has_displacement` quality flag

**重要概念区分(2026-04-25 Patrick 纠偏锁定)**:

| | FVG | NWOG / NDOG |
|---|---|---|
| 类别 | imbalance PDA | gap-based PDA(time-anchored)|
| 几何 | 三 K 线之间的空缺 | 两 bar(收 / 开)之间的开盘价差 |
| 成因 | 盘中 displacement 留下的失衡 | session 切换 / 结算 留下的开盘 gap |
| 锚点 | 任意三连续 K 线 | NWOG: Fri 16:59 → Sun 18:00;NDOG: 17:00 → 18:00 ET |
| 生命周期 | 直到 mitigated / inverted | NWOG ≈ 5 周;NDOG ≈ 5 天 |
| Phase 归属 | **Phase 2(本 PILOT)** | **Phase 5 Liquidity 引擎**(`IMPLEMENTATION_PLAN.md` line 788) |
| 知识档 | `knowledge/concepts/pda/fair_value_gap.yaml` | `knowledge/concepts/time/nwog.yaml` + `ndog.yaml` |

**FVG detector 的 session-break 排除不是"过滤 NWOG/NDOG"**(那是它们自己 detector 的工作),
而是**"判定该几何空缺不属于 FVG 范畴"**。被排除的空缺属于 NWOG/NDOG/settlement gap,
由 Phase 5 detector 单独识别,**不会被丢失**。

通过几何 + session 检查 → emit, 附 quality flags(§3.3)。

### 3.2 FVG 状态机

每根后续 bar `K[j]`(j > i+1):

| From | To | 条件 |
|---|---|---|
| ACTIVE | TESTED | `K[j]` 触及 `[bottom, top]` 但未穿过反向边界 |
| ACTIVE | MITIGATED | `K[j]` 直接穿到反向边界(跳过 TESTED) |
| TESTED | MITIGATED | `K[j].low ≤ bottom`(bullish)/ `K[j].high ≥ top`(bearish) |
| ACTIVE | INVERTED | `K[j]` **body** 完全穿过整个 FVG(§3.4) |
| TESTED | INVERTED | 同上 |
| MITIGATED | INVERTED | 同上 + 满足 displacement(Patrick Q4 补充) |

终态: `MITIGATED`(无后续 inversion)或 `INVERTED`(触发 IFVG)。

### 3.3 Quality flags 计算

- **`strength`**(YAML `strength_grades`):比较中间 K 和两侧
  - `weak`: mid body 完全在 `K[i-1]` 范围内
  - `quietly_strong`: mid 突破 `K[i-1]` 但 `K[i+1]` 内包 mid
  - `exceptional`: mid 突破 `K[i-1]` 且 `K[i+1]` 继续延展
- **`has_displacement`**: 中间 bar 的 `(high-low)` ≥ 1.5 × ATR14(conflicts #022 锁定)
  - 前 14 根无 ATR → `None`
  - Phase 2 inline 计算;Phase 4 `DisplacementDetector` 替换
- **`htf_aligned` / `in_killzone`**: Phase 2 PILOT 填 `None`,Phase 4/7 后端回填

### 3.4 IFVG formation (body close through)

严格 ICT 铁律: **"Price Must Close THROUGH the Gap. Not wick. Not partial touch."**

```
# 父 FVG 方向为 bullish(BISI),反向 = 向下
if parent.direction == BULLISH:
    body_top    = max(K[j].open, K[j].close)
    body_bottom = min(K[j].open, K[j].close)
    if body_top < parent.bottom:       # body 完全在 FVG 下方
        invert()                       # 触发

# 父 FVG 方向为 bearish(SIBI),反向 = 向上
else:
    body_top    = max(K[j].open, K[j].close)
    body_bottom = min(K[j].open, K[j].close)
    if body_bottom > parent.top:       # body 完全在 FVG 上方
        invert()
```

Wick 探穿不触发。Body 部分穿也不触发。

触发后:
1. 父 FVG `state = INVERTED`, `inverted_into_id = <新 IFVG.id>`
2. 新 IFVG(反方向,继承 top/bottom,`state = FORMED`)
3. 填 IFVG quality flags(§3.5)

### 3.5 IFVG quality flags

- **`had_displacement_on_invert`**: 触发 bar 移动 ≥ 1.5 × ATR14
- **`had_stop_hunt_before`**: 前 50 根内是否扫过 swing H/L
  - Phase 2 代理: 扫描"被突破后被拒绝的 bar 极值";若代理不足 → `None`
  - Phase 4 `LiquiditySweepDetector` 替换
- **`in_killzone` / `htf_aligned`**: Phase 2 填 `None`

### 3.6 IFVG 状态机

| From | To | 条件 |
|---|---|---|
| FORMED | ACTIVE | 后续 bar 未回测区间 |
| ACTIVE | TESTED | 价格回到 `[bottom, top]` |
| TESTED | VALIDATED | 从区间按 IFVG 方向离开 + displacement |
| TESTED | FAILED | body 反向 close through 区间(回到原 FVG 方向) |

### 3.7 识别 vs 质量分离原则(v4 锁定 / Patrick 2026-04-25)

**铁则**:detector 输出 = 几何上**有**这条 FVG 与否(布尔几何);**好坏** = quality flags。

| 维度 | 类型 | 谁决定 | emit 与否 |
|---|---|---|---|
| 三 K 几何成立 | 结构 | detector | 决定 emit |
| Session break (NWOG/NDOG/周末) | 结构 | detector | 决定 emit(几何上的"假缺口") |
| `min_size_ticks` | 噪声护栏 | detector | 决定 emit |
| 中间 K 形态 (doji / 长影 / 实体大小) | **质量** | strength + has_displacement | **不**影响 emit |
| Displacement (1.5×ATR14) | 质量 | `has_displacement` | 不影响 emit |
| HTF narrative 一致 | 质量 | `htf_aligned` | 不影响 emit |
| Killzone / Macro 时间窗 | 质量 | `in_killzone` | 不影响 emit |
| 位置 (盘整 / 趋势中) | 质量 | 下游 SOP | 不影响 emit |

**为什么锁这条原则**:
1. ICT 教学反复说"FVG = 三根 K 线缺口", displacement / killzone 是入场环境而不是结构定义
2. Pine 社区指标(twingall) **不带任何形态过滤**, 我们要和它对齐才能用作 benchmark
3. 入场过滤是 Phase 5/6/7(Confluence / Entry / Bias)的责任,detector 不该越俎代庖
4. 把"质量"塞进识别条件会导致**找不到为什么没识别**(M1 case 就是教训:doji filter 0.5 阈值无 ICT 依据)

**违反此原则的代码改动**必须先升 design doc + memory 决策 + Patrick 签字。

---

## 4. Edge cases 清单(26 条,驱动单测)

1. Doji 中间 K → **emit**(strength=weak,has_displacement 视 ATR);v4 不再过滤(Patrick 2026-04-25)
2. 周末 gap(Fri close → Sun open)→ FVG detector 不识别(它是 NWOG, Phase 5 单独识别)
3. 日结算 gap(17:00-18:00 ET)→ FVG detector 不识别(它是 NDOG, Phase 5 单独识别)
4. 微型 FVG 不足 `min_size_ticks` → 过滤(几何噪声)
5. 0-tick 边界(`K[i-1].high == K[i+1].low`)→ **不是** FVG(严格 `<`)
6. 连续 FVGs(4 根 K 形成两个相邻几何结构)→ 各自独立 emit
7. 形成当根直接 MITIGATED(K[i+2] 就填完)→ ACTIVE → MITIGATED 跳 TESTED
8. Wick 探穿但 body 未穿 → 保持 TESTED 不 INVERTED
9. Body 部分穿(未完全)→ **不** INVERTED
10. Stacked FVGs(嵌套)→ 独立跟踪,内 MITIGATED 外 ACTIVE
11. 超大 FVG(> 1% price)→ 无特殊处理,`size` 字段暴露给下游
12. 数据窗末尾形成的 FVG → emit,state = ACTIVE,等未来 bar
13. 跨 TF 边界(如 1H 换日)→ 按 session break 判
14. 价格 enter FVG 时父 bar 未闭合(`is_closed=False`)→ **推迟** state 转移到 bar close
15. 同一图表多个 IFVG → 独立,按 `parent_fvg_id` 溯源
16. Micro vs Standard tick size → 从 `config/instruments.yaml` 读,滤波自动 scale
17. ATR 前 14 根 → `has_displacement = None`(不是 False)
18. MITIGATED → INVERTED(Q4 补充)→ §3.2 第 6 行
19. IFVG TESTED → FAILED → 终态
20. Bar timestamps 亚分钟精度 → aggregator 保证分钟对齐,detector 信任
21. 输入混时区 → 输入必须 UTC-aware(data_pipeline 保证),detector assert
22. DST 边界 → UTC 输入免疫
23. Tick size 切换(合约 rollover,ADR-003)→ 用 `K[i].ts_utc` 时刻的 config
24. 中间 bar 超低成交量 → 不影响(FVG 是纯价格几何)
25. FVG INVERTED 后再形成新 FVG(同方向)→ 新 FVG 独立,与旧 FVG 无状态关联
26. IFVG VALIDATED 后价格继续走 → 不再回 FAILED(终态)

---

## 5. 模块布局(合并 v1 的 quality.py)

```
src/ict_trader/pda_engine/
  __init__.py           # 公共类型 re-export
  base.py               # PDA Protocol(Phase 3 批量 PDA 继承同形状)
  models.py             # FVG / IFVG Pydantic(§2)
  fvg.py                # FVGDetector + 质量标记函数(原 quality.py 合并进来)
  ifvg.py               # IFVGDetector
  state_machine.py      # FVG + IFVG 共用状态转移辅助

tools/
  visualize_pda.py      # Plotly overlay:Parquet → detector → 标注 + CE 线
  pine_benchmark_compare.py   # Pine 对齐度自动化对比脚本(§6.2)
```

PDA Protocol:

```python
class PDADetector(Protocol):
    async def scan_closed_bars(self, bars: list[Candle]) -> list[PDAEntity]: ...
    async def update(self, new_bar: Candle, state: DetectorState) -> DetectorState: ...
```

---

## 6. 测试矩阵

### 6.1 Unit(27 case,映射 §4)

文件: `tests/unit/pda/test_fvg.py` + `test_ifvg.py`

分组:
- Formation(FVG)× 7: T1-T7 覆盖 edge case 1-6
- State transitions(FVG)× 8: T8-T15 覆盖 edge case 7-10, 18
- Quality modifiers × 5: T16-T20 覆盖 edge case 17
- IFVG formation + state × 7: T21-T27 覆盖 edge case 19, 26

### 6.2 Pine benchmark(自动化,二值化输出)

- Benchmark: **"FVGs & CEs + Alerts" by twingall**(https://www.tradingview.com/v/5MXFwNal/)
- 对比方法(SOUL 要求二值化、可复现):
  1. `tools/pine_benchmark_compare.py` CLI 接受:
     - `--symbol MNQ1! --tf 5m --window 40h`
     - 代码 detector 输出 list[FVG]
     - 经 TV MCP `data_get_pine_labels` + `data_get_pine_boxes` 读 twingall 指标画的 FVG 框
  2. 脚本按 `ts_utc` 配对两侧 FVG,做 diff:
     - 几何匹配:top/bottom 差 ≤ 1 tick
     - mitigation 状态匹配:代码 MITIGATED ↔ twingall 指标停止绘制
  3. 输出 JSON 报告:`{matched: N, missed: M, false_positive: F, alignment_pct: X}`
  4. CI hard gate: **`alignment_pct ≥ 70%`**(ADR-004 §Decision.4 硬闸),低于 70 → 停 PILOT
- 人工只看最终报告是否过 70,不参与对比判定

### 6.3 Sanity check(视觉)

`tools/visualize_pda.py` Plotly 标注 FVG + IFVG + CE 线。Patrick 盯 ~20-50 FVG,逐个 pass/fail。一致率 ≥ 85% 通过。

---

## 7. 性能预算

Phase 2 DoD: 单 bar 检测 < 10 ms。
- Formation O(1)(固定窗口),state transition O(active_FVGs)
- 典型 active ≤ 50,纯 Python << 1 ms
- ATR-14 增量维护,无回扫

---

## 8. Out-of-bounds(明确不做)

- **Unicorn**(FVG ∩ Breaker)→ Phase 6
- **OTE Zone** / **Order Block** / **Breaker** / **Propulsion** → Phase 3
- **1st Presented FVG** → Phase 5+
- **IFVG Entry Model**(`sops/entry/ifvg.yaml` 四步模型 + 入场 signal)→ **Phase 9**(和其他 7 个 Entry 模型批量实现。Phase 2 只做 IFVG **Detector**,不做 Entry)
- **Displacement 独立 detector** → Phase 4(Phase 2 inline 代理)
- **Liquidity Sweep 独立 detector** → Phase 4(Phase 2 `had_stop_hunt_before` 用简化代理)
- **Killzone / Macro Window / session 时间引擎** → **Phase 5**(和 Liquidity / Confluence 一起;不是 Phase 4)
- **Bias LLM 级联(Weekly / Daily / Session / Intraday)**  → Phase 7
- **Confluence Ranker 打分** → Phase 5
- **实时流检测接入** → Phase 2 仅处理已闭合 bar。实时路径 `Stage C-rt → Aggregator.update_realtime` 已通,但 Phase 5 才接入 FVG pipeline

---

## 9. Acceptance(Phase 2 DoD)

| DoD | 本 doc 覆盖 |
|---|---|
| Unit tests ≥ 20 | §6.1 列 27 |
| Sanity check ≥ 85% | §6.3 视觉 |
| Pine benchmark ≥ 70% | §6.2 **自动化脚本硬闸** |
| 性能 < 10 ms/bar | §7 |
| 确定性(100 次同结果) | 代码无 RNG,§6.1 覆盖 |
| `/review` 无 CRITICAL | gstack 实施后跑 |
| **L4 接入**(SOUL 加) | **§12** |
| Patrick 主观"心里有底了" | PILOT-level 主观 |

---

## 10. Phase 2 PILOT 通过后的 TODO

1. **修 `fair_value_gap.yaml`**: `formation_conditions.required` 里的 displacement 移到新 `quality_modifiers` 节(或 `strength_grades` 上下文)。
2. **加 `knowledge/conflicts.md` 条目**:"FVG formation — displacement is modifier not prerequisite, ruled 2026-04-24"。
3. **替换 Phase 2 inline 代理**: `DisplacementDetector`(Phase 4) / `LiquiditySweepDetector`(Phase 4)就位后,`has_displacement` / `had_stop_hunt_before` 切换过去。
4. **回填 HTF/Killzone flags**: Phase 4 / Phase 7 上线后,`None` → `bool`。

---

## 11. 决策点清单(二值化,给定调)

每条一行回答,我按你定的干:

| # | 决策点 | 我的推荐 | 等你定 |
|---|---|---|---|
| D1 | YAML override(§1)生效 | **是** | □ 是 / □ 否 |
| D2 | FVG/IFVG 分两 entity,`parent_fvg_id` 关联(§2) | **是** | □ 是 / □ 否 |
| D3 | MITIGATED → INVERTED 转移(§3.2 Q4 补充) | **加** | □ 加 / □ 不加 |
| D4 | "body 完全穿过" 严格定义(§3.4 body_top/bottom 判) | **严格** | □ 严格 / □ 放宽 |
| D5 | 模块布局(§5,合并 quality.py) | **合并** | □ 合并 / □ 分拆 |
| D6 | Pine benchmark 走自动化脚本(§6.2) | **自动化** | □ 自动化 / □ 手工 |
| D7 | Phase 2 inline `has_displacement` + `had_stop_hunt_before` 代理(§3.3/3.5)用到 Phase 4 | **接受** | □ 接受 / □ 提前 Phase 4 相关模块 |
| D8 | §4 edge case 27 条全做单测 | **全做** | □ 全做 / □ 选 ≥ 20 |

---

## 12. L4 接入视角(SOUL 加)

### 12.1 FVG 在 Top-Down 链条里的位置

SOUL 的交易决策链:

```
HTF Bias (Monthly/Weekly/Daily)
    ↓
Daily Profile (Weekly Profile 12 分支)
    ↓
Session Bias (London / NY AM / NY PM)
    ↓
Killzone / Macro 时间窗
    ↓
HTF PD Array  ← FVG/IFVG 在这里(主要 M15/H1)
    ↓
LTF CISD / MSS 确认  ← FVG/IFVG 也可在这里(M5/M1 作为 entry refinement)
    ↓
Entry / SL / TP(布尔输出)
```

**FVG 是这条链的中间关节**。Phase 2 detector 的输出就是:这条链 "HTF PDA" 和 "LTF 确认" 两节的原料。

### 12.2 输出给谁消费

即使 Phase 2 不实现下游,detector 的 interface 必须对齐下游需求:

| 下游消费者 | 来自 FVG detector 的字段 | 用途 |
|---|---|---|
| Phase 5 Confluence Ranker | `strength`, `size`, `has_displacement`, `direction`, `ce` | 打分 |
| Phase 6 Entry Model(Unicorn / IFVG Entry) | `top`, `bottom`, `ce`, `state`, `parent_fvg_id` | 入场位 + SL anchor + IFVG 触发 |
| Phase 7 Bias LLM | `symbol`, `timeframe`, `direction`, `state`, `strength`, `ts_utc` range | 叙事生成原料(例: "M15 bullish FVG active at 19850 since 13:00") |
| Phase 8 Trading Plan | active FVG 列表(过滤 `state in {ACTIVE, TESTED}`)| 当日候选 PDA |
| Phase 10 Order Manager | `mitigated` event / `inverted` event | SL 动态移动 / position 管理触发 |

**所以 detector 必须保证**:
- 所有上面字段的 Pydantic schema 稳定(Phase 2 冻结,Phase 3+ 不改)
- `state_history` 留完整轨迹(Phase 10 position 管理需要 "什么时候被 mitigated")
- Event 化输出可选:detector 除了返回 list[FVG],还可在每次 state 转移时 emit event (未来接 Redis pub/sub)

### 12.3 Phase 2 PILOT 的 L4 最小闭环

即使 Phase 6 Entry Model 不在 Phase 2 scope,Phase 2 必须证明 L4 通:

- **最小 demo 脚本** `tools/fvg_l4_demo.py`: 拉 MNQ 历史 → 跑 FVG detector → 模拟 "FVG.state 进入 TESTED 时假装下一笔 paper 单" → 打印 pseudo-entry 清单 + 对应 SL(FVG 反向边界)+ TP(ICT 默认 1:2 RR)
- 这**不是**真实下单,是一个 dry-run 验证 "detector 输出**可以驱动**下单逻辑"
- 跑通 = PILOT 有交付价值的证据
- 跑不通 = detector schema 设计有洞,回补

### 12.4 Event 化分层(纠偏 v2)

- Phase 2 Detector 是**纯函数**:`scan_closed_bars(bars) -> list[FVG|IFVG]`。**不 emit event**。
- Event 化是 **Phase 5 `HTF_PDA_DETECTION_SOP`** 的责任(见 `knowledge/events.yaml` `IFVG_FORMED.emitted_by: HTF_PDA_DETECTION_SOP`)。
- 好处:detector 确定性 / 可测 / 可回放,不耦合 Redis pub/sub。
- Phase 5 SOP 架子:每个 `NEW_BAR_CLOSED` 事件触发 SOP → SOP 调 detector → SOP 对比旧状态 → SOP emit `IFVG_FORMED` 等事件到 Redis。
- Phase 2 **不实现** Phase 5 SOP,只把 detector 的 interface 设计成易被 SOP 消费(return 稳定 schema list)。

---

## 13. 动手前的 gate

D1-D8 定调后,我按顺序实施:

1. `pda_engine/models.py`(§2)
2. `pda_engine/base.py`(Protocol)
3. `pda_engine/fvg.py`(§3.1-3.3 formation + state + quality,含原 quality.py 合并)
4. `pda_engine/ifvg.py`(§3.4-3.6)
5. `pda_engine/state_machine.py`(shared)
6. `tests/unit/pda/test_fvg.py` + `test_ifvg.py`(§6.1,27 cases)
7. `tools/pine_benchmark_compare.py`(§6.2 自动化脚本)
8. `tools/visualize_pda.py`(§6.3 视觉 sanity)
9. `tools/fvg_l4_demo.py`(§12.3 最小闭环)
10. 跑 3 个 gate: 单测绿 / Pine ≥ 70% / L4 demo 跑通
11. Patrick 视觉 sanity check
12. PILOT 通过 → commit + §10 TODO 落地(修 YAML + conflicts.md)

---

## 14. Observer Batch 1 吸收(2026-04-25 Observer 反馈)

Observer 对 PILOT / DoD / Phase 顺序 / ADR-004 提了 5 条尖锐观察(O-1.1 到 O-1.5,见 `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log`)。**本 design doc 直接受影响的部分**:

- **O-1.4 "RR 兼容性回看 gap"** → Phase 2 PILOT 加一条软门槛:`tools/visualize_pda.py` 在视觉 sanity check 时同时产出 **FVG size distribution 直方图**(tick 单位),让 Patrick 提前看到"大多数 FVG 超出风控容量"风险。工程成本 < 0.5 天,价值高。

- **O-1.1 "只验识别不验 reaction" + O-1.5 "go/no-go 判据"** → 不改 Phase 2 scope,但待 Patrick 次日 review 决策:
  - 是否给 Phase 6 DoD 加 "Unicorn 后续 10 根 bar reaction 抽样"
  - 是否开 ADR-011 + ADR-012 锚定 forward test go/no-go + 回退路径
  - 决策出来后 baseline v1.3 → v1.4,本 design doc 不需要改

- **O-1.2 "bias 错误率吃 edge"** → 不影响 Phase 2 detector 代码(htf_aligned 字段保持 `None` 不变),但会影响 Phase 2 的 PILOT 结论"可迁移性"。后续通过 Phase 7 DoD + 新 ADR 处理,本 design doc 不需改。

- **O-1.3 "手动 edge → 代码化迁移"** → 同上,不影响 detector 本身,是 Phase 11 之前的准备工作(Patrick 补录手动样本 + 开 ADR-011)。

**v3 落地变动只有 O-1.4 一条**(加 FVG size distribution 软门槛)。其他 4 条 Observer 观察待 Patrick 次日 review 后统一处理。

---

## 15. Pine 基准对照(v4 锁定)

twingall **"FVGs & CEs + Alerts: simple & efficient method"** 是 Phase 2 PILOT §6.2 硬闸基准。本 detector v4 与 Pine 的等价性:

| 项 | Pine (twingall) | 本 detector v4 | 一致? |
|---|---|---|---|
| 几何条件 | `low[1] > high[3]` (bull) / `high[1] < low[3]` (bear) | `K[i+1].low > K[i-1].high` / 反 | ✓ |
| 中间 K 形态过滤 | 无 | 无 (v4 删除 doji filter) | ✓ |
| Session break 排除 | 无显式(指标按 chart bars 顺序) | 有(`crosses_session_break` 启发式) | 我比 Pine 严;跨 session 的空缺归 NWOG/NDOG detector(Phase 5),不归 FVG |
| 最小 size 噪声护栏 | 无 | `min_size_ticks=1` | 我比 Pine 严, 仅排 0-tick |
| CE-mitigation 删除已成 FVG | 有(填补 50% 后 box 删除) | 无,改用 state 表达(TESTED/MITIGATED) | 等价但表达不同 |
| Quality flags | 无(Pine 是纯绘制) | strength / has_displacement / 等 | 我多, 但不影响 emit 集合 |

**预期 alignment**:几何 + session-break 一致 → matched 应接近 100%; "extra" 应仅来自 Pine CE-mitigation 删除而我用 state 保留(未来 fix:把 Pine "已删除" 等价于我的 `MITIGATED`,匹配口径调整)。

**Pine benchmark 结果留痕**:`data/reports/pine_alignment_<symbol>_<tf>_<ts>.json`。

---

## 版本历史

- v1 (2026-04-22): 初版,L2→L3 翻译产物
- v2 (2026-04-23): 加 Killzone 章节 + Pine Script 投影
- v3 (2026-04-25 上午): 全局熔炉后回修(Phase 顺序 / Event 化 / 撤回 Pine 投影)
- v4 (2026-04-25 下午): **删除 doji filter,锁定"识别 vs 质量"分离原则**(§3.1 / §3.7 / §4 / §15);源决策 Memory #21


---

## ⚠️ Decision #26 战略 pivot 收口注 (2026-04-28)

**本设计文档作为 from-scratch 路径的历史产物保留**(canonical reference)。

**Decision #26 / ADR-005 后,detector 内部判据将走 Pine→Python 翻译路径**:
- 本文档定义的 schema(Pydantic / state machine / quality flags / model_validator / None convention)**保留作 Pine 翻译版的 adapter wrap 模板**
- 测试套作 black-box behavioral specs 保留
- detector 内部判据 Sprint 1.A v3 redo via Pine 翻译

**新方法论**:见 `docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`

**ICT canon primacy 仍是最高约束**(Decision #26.H):Pine 翻译版与 ICT canon 偏离时 → adapter 层修正 + `conflicts.md` 留痕。
