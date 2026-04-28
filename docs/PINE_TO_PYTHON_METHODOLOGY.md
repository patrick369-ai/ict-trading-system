# Pine → Python 翻译方法论(v1)

**Status**: v1 — Decision #26 / ADR-005 配套方法论
**Date**: 2026-04-28
**Scope**: 适用于 Phase 2-4 全部 PDA / Structure detector(包括 Phase 2 FVG/IFVG redo + Phase 3.OB redo + Phase 3 后续 + Phase 4 全部)
**Replaces**: 原 `docs/L2_TO_L3_METHODOLOGY.md` 的 from-scratch detector 部分(后者保留作 Phase 5+ 自构层 SOP / Entry Model / Confluence 引擎方法论)

---

## 0. 适用边界

**适用**:
- 概念有 Pine 社区指标实现(LuxAlgo SMC / Drevax / +ts / 其它 fork)
- 翻译产物作 production detector

**不适用**(走 from-scratch / 项目自构):
- Phase 5 Confluence Engine(SOP 编排,无 Pine 等价)
- Phase 6 Entry Models(SL/TP/qty 决策)
- Phase 7 Daily Bias LLM(narrative 推理)
- Phase 10 Risk / Position Manager
- Phase 1 BrokerAdapter / DataPipeline(基础设施)

---

## 1. 7 步流程

### Step 1 — Pine 指标选优

参考 `docs/PINE_INDICATOR_INVENTORY.md` 该 detector 概念下的 Pine 候选。

**选优标准**(优先级排序):
1. **ICT canon 一致性** — 是否符合 ICT 教学定义(几何 / 状态 / quality)
2. **代码可读性** — Pine 源码结构清晰、变量命名直观、逻辑易追溯
3. **TV 社区采纳度** — 收藏数 / 评论数 / fork 数(经过 stress test 程度)
4. **维护活跃度** — 最近更新时间;是否有 +ts label fork 暴露内部状态
5. **license 兼容** — 是否允许翻译用作私有项目

**输出**:选定 Pine 指标的 source URL + 选优理由 → 写入 `PINE_INDICATOR_INVENTORY.md`

### Step 2 — +ts label fork 暴露逐 bar 输出作 ground truth

**目的**:获得 Pine 内部状态的逐 bar 真值,作 Python 翻译版的对照基准。

**做法**:
- Fork 选定 Pine 指标
- 在每个内部状态变化点 emit `label.new()` 或 `plotchar()`,把 timestamp + 状态值 + 关键变量 dump 出来
- 在 TV 上运行,导出 boxes / labels 数据(参考 Phase 2 `tools/pine_benchmark_compare.py` 的 `data_get_pine_boxes` / `data_get_pine_labels` MCP 接口)
- 输出格式:CSV / JSON,字段含 `ts_utc`, `state`, `key_levels` 等

**Phase 2 已建立先例**:`/mnt/e/ICT Trading Workshop/fvg_pine_indicator_with_ts.pinescript`(twingall + ts label fork)

### Step 3 — Python translation

**实现位置**:`src/ict_trader/pda_engine/<concept>.py`

**翻译要点**:

| Pine 概念 | Python 等价 |
|---|---|
| `array.<T>.new()` | `list[T]` |
| `var <T>` 持久变量 | 实例属性 / 闭包变量 |
| `na` | `None` |
| `bar_index` | enumerate index |
| `request.security()` | 上层 caller 处理(detector 不直接 fetch HTF) |
| `ta.crossover()` / `ta.crossunder()` | 显式比较 prev / cur |
| `box.new()` / `line.new()` | Pydantic model 实例化 |
| `label.new()` | event emit(Phase 5 wrap) |

**遵守锁定原则**(Pine 翻译不能违反这些):
- Decision #21:识别 = 几何 / 结构条件,质量 = flag(detector emit 不能加 quality 判断)
- Decision #23:概念定义本身的属性 = 识别条件,quality 加成 = flag
- Decision #25:None / UNCLASSIFIED = 未知不当 False;quality flag 填充时序 convention(架构级)

**ICT canon 偏离处理**:
- 翻译过程中发现 Pine 与 ICT canon 不一致 → 在 adapter 层修正(不直接改 Pine 翻译)
- 修正同时写 `conflicts.md` 留痕,记录 Pine 候选 / ICT canon / 修正策略 / 决策人

### Step 4 — 与 +ts fork 输出对齐 ≥ 95%

**Phase 3 PILOT 通过判据**(对每个 detector):
- 同 OHLCV 输入下,Python 翻译版输出 vs +ts fork ground truth 对齐 ≥ 95%
- 失败的 5% case 必须每个 review,标记为(a)Pine bug / (b)Python 翻译 bug / (c)ICT canon 偏离修正 / (d)边缘 case 容差

**工具**:沿用 Phase 2 `tools/pine_benchmark_compare.py` 改造为通用 detector 对齐脚本(在 inventory 完成后)

### Step 5 — Adapter wrap(套用既有 Pydantic schema)

**模板**:Decision #25 整改后的 OB schema

```python
class <Concept>(BaseModel):
    """Per docs/design/<concept>.md vN + Pine source <url>.

    Pine→Python translated; identification = 几何/结构 conditions per
    Decision #21/#23, quality = flags per Decision #25 fill convention.
    """
    model_config = ConfigDict(validate_assignment=True)

    id: UUID = Field(default_factory=uuid4)
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection
    formation_type: <ConceptFormationType> = <ConceptFormationType>.UNCLASSIFIED  # if applicable

    # 几何字段
    ...

    # State machine
    state: <ConceptState> = <ConceptState>.ACTIVE
    state_history: list[tuple[<ConceptState>, datetime]] = Field(default_factory=list)

    # Quality flags (Decision #21 / #25)
    htf_aligned: bool | None = None       # Phase 7 backfill
    at_htf_pda: bool | None = None        # Phase 5 backfill
    in_killzone: bool | None = None       # Phase 5 backfill
    ...

    @model_validator(mode="after")
    def _validate_consistency(self) -> "<Concept>":
        # 字段间一致性约束(类比 OB 的 swept_liquidity_before validator)
        ...
        return self
```

**State 转换表**:沿用 OB 的 `_<CONCEPT>_TRANSITIONS: dict[<State>, frozenset[<State>]]` + `transition()` 方法 + `Illegal<Concept>TransitionError`

**事件接口**:Phase 5 SOP 包装 `<CONCEPT>_FORMED` / `<CONCEPT>_TESTED` / `<CONCEPT>_VALIDATED` / `<CONCEPT>_BROKEN`(不在 detector 自身 emit)

### Step 6 — 视觉 sanity check

**入口**:沿用 `tools/visualize_<concept>.py` 模板(参考 `visualize_pda.py` / `visualize_ob.py`),输出:
- HTML(Plotly,gitignored 在 `data/viz_<concept>/`)
- review.md(coordinate dump,sync 到 `/mnt/e/ICT Trading Workshop/`)

**Patrick 视觉 sanity 标准**:
- 所有图上明显的概念形态是否被识别
- 有无明显误识别(显然不是该概念的位置)
- formation_type 默认 UNCLASSIFIED 是预期(Phase 3 不分类,Phase 4 backfill)
- swept_liquidity_before / had_stop_hunt_through_ob 等 quality flag 显示是否合理

### Step 7 — Commit + 归档

**单 detector commit**(原子):
- `pda_engine/<concept>.py` v3 实现
- `pda_engine/models.py` 同步(若需新 enum / 字段)
- `tests/unit/pda/test_<concept>.py` 重运行 + 修 legitimate 差异
- `tools/visualize_<concept>.py` 适配
- `knowledge/concepts/<category>/<concept>.yaml` `implementation_strategy: pine_to_python` + 标 v3
- `docs/design/<concept>.md` closing note(Pine 源 + 翻译方法论引用)

**归档环节**(每个 detector commit 后):
- HANDOFF.md 进度更新
- snapshot.sh + nightly_backup.sh
- workshop sync(若涉及 review.md / HTML 重出)
- 飞书推送(per Patrick 指示,每完成一个推送一次)

---

## 2. 与 L2_TO_L3_METHODOLOGY.md 的关系

| 流程 | 用途 | Decision #26 之后状态 |
|---|---|---|
| `L2_TO_L3_METHODOLOGY.md` 7 步 | from-scratch detector(L1 corpus → L2 yaml → L3 Python) | **Phase 5+ 项目自构层仍用**(SOP / Entry Model / Confluence engine 等);Phase 2-4 detector **不再用** |
| 本文 7 步 | Pine→Python detector | **Phase 2-4 全部 detector 主路径** |

两个方法论并存,各自适用边界明确。`L2_TO_L3_METHODOLOGY.md` 顶部加 reference 段引用本文。

---

## 3. ICT canon 与 Pine 偏离的处理 SOP

**触发**:Step 3 翻译过程中发现 Pine 实现与 ICT canon 不一致(已知例:LuxAlgo SMC OB 是 swing-based,ICT canon 是 candle-based,Decision #24)

**SOP**:
1. **不直接改 Pine 翻译**(保持 Pine 翻译版与上游 Pine 一致,便于后续 sync)
2. **adapter 层修正**:在 `pda_engine/<concept>.py` 的 emit 函数加修正逻辑;若需要,加 quality flag 表达 "原 Pine 输出 vs ICT canon 修正后" 的差异
3. **conflicts.md 留痕**:写新条目记录(Pine 候选 / ICT canon 偏离点 / 修正策略 / 决策人 / 影响下游)
4. **Patrick 签字**:任何"接受 Pine 偏离作 production canon"的决策需 Patrick 单独签(参考 conflicts.md #019/#022/#019-r1 lock 模式)

---

## 4. 时间预算(单 detector)

| 步骤 | 工时 |
|---|---|
| Step 1 Pine 选优 | 0.5 天(Patrick 协助 TV 挑选 + 我评估) |
| Step 2 +ts fork ground truth | 0.5 天 |
| Step 3 Python translation | 1 天 |
| Step 4 对齐 ≥ 95% | 0.5 天 |
| Step 5 Adapter wrap | 0.5 天 |
| Step 6 视觉 sanity | 0.5 天(含 review.md 写) |
| Step 7 commit + 归档 | 0.5 天 |
| **小计** | **~4 天 / 单 detector** |

实际经验值(简单 detector 如 FVG / OTE / Premium-Discount):**~1-2 天**
复杂 detector(OB / Unicorn / MSS):**~2-3 天**

---

## 5. 失败兜底

**触发**:某 detector Pine 翻译卡住(选不到合适 Pine / 对齐 < 95% / ICT canon 严重偏离)

**处理**:
- (a) **优先**:换 Pine 候选(总有 ICT-canonical 更近的)
- (b) **次选**:adapter 层修正 + conflicts.md 留痕(参考 OB 处理预案)
- (c) **底线**:该 detector 标 deferred / blocked 进 HANDOFF Open Loop,**不阻塞主线** — Phase 5/6/7 主线 detector 多到能用就启动
- **不要**:回到 from-scratch 路径(违反 Decision #26 战略 pivot)

---

## 6. 版本历史

- v1 (2026-04-28):初版,Decision #26 / ADR-005 配套方法论
