# L2 → L3 代码翻译方法论

> **本文档是 ICT Trading System 实施计划书 Part 11 的完整独立版本。**
> **存放位置:`docs/L2_TO_L3_METHODOLOGY.md`**
> **适用对象**(**Decision #26 / ADR-005 / 2026-04-28 调整**):
>   - ✅ Phase 5 Confluence Engine / SOP 编排
>   - ✅ Phase 6 Entry Models(SL/TP/qty 决策)
>   - ✅ Phase 7 Daily Bias LLM(narrative)
>   - ✅ Phase 10 Risk Manager / Position Manager
>   - ✅ Phase 1 BrokerAdapter / DataPipeline / TV MCP(已完成)
>   - ❌ **Phase 2-4 detector 不再适用 from-scratch 路径** — 改用 `docs/PINE_TO_PYTHON_METHODOLOGY.md`(Pine→Python 翻译为 detector 主路径)
>
> **本文为自构层(SOP / Entry Model / Confluence / Risk / Position 等)主路径**;detector 切到 Pine→Python 后,本文 detector 部分(7 步流程)概念依然适用,只是被新方法论 supersede。

**版本**:v1.1(2026-04-28 — Decision #26 战略 pivot 后 scope 收窄)
**创建日期**:2026-04-23
**重要级别**:★★★★(自构层主方法论;detector 主路径让位 PINE_TO_PYTHON_METHODOLOGY)

---

## 为什么需要这个方法论

### 问题陈述

L2 知识库(64 个 YAML)是**基于 ICT 方法论的结构化表达**。但 YAML → Python 代码之间存在一条**隐性鸿沟**:

```
YAML 说:         "FVG 必须由真正的 displacement 产生"
代码要答:         displacement_atr_multiple >= 1.5?
                 还是 >= 2.0?
                 body size 还是 range size?
                 不同时间框架阈值一样吗?

注 (2026-04-25 锁定): 上面这条 YAML 被 Patrick 重新分类为"质量属性"而不是
"识别条件" — 即使 displacement=False, 几何上的三 K 缺口仍然是 FVG, 只是
质量低. 翻译代码时, 凡是 YAML 写"required"的形态/位移类条件, 都必须用
"识别 vs 质量"分离原则二次确认 (见 docs/design/fvg_detector.md §3.7).
```

**YAML 的描述是"人类理解的语言",代码的判断是"机器执行的判断"**。两者之间的转换,如果没有系统化方法,会有以下风险:

1. **隐性 bug**:代码能跑,但识别结果悄悄偏离 ICT 原意
2. **漂移**:一个月后发现信号质量差,不知道是 YAML 错还是代码错
3. **不可迭代**:代码越写越多,修改一处 break 五处

### 本方法论的目标

建立一套**可复用、可验证、可迭代**的 L2 → L3 翻译流程,确保:

- 代码实现**忠于**YAML 定义
- 每个检测器有**视觉可验证**的质量基线
- 发现偏差时有**明确的决策路径**(改 YAML 还是改代码)
- 每个检测器的工作成果**可以直接复用方法**到下一个

---

## 标准 7 步翻译流程

**本流程适用于所有 PDA、Structure Event、Entry Model 的实现**。

```
┌─────────────────────────────────────────────────┐
│ Step 1: 阅读 YAML(精读,不跳)                  │
├─────────────────────────────────────────────────┤
│ Step 2: /plan-eng-review → 生成 design doc      │
├─────────────────────────────────────────────────┤
│ Step 3: 实现代码 + 单元测试                     │
├─────────────────────────────────────────────────┤
│ Step 4: 历史数据上运行,生成识别结果            │
├─────────────────────────────────────────────────┤
│ Step 5: 可视化 Sanity Check(人工审阅 100+)   │
├─────────────────────────────────────────────────┤
│ Step 6: /review 审查代码                        │
├─────────────────────────────────────────────────┤
│ Step 7: 决策树处理偏差 → 迭代                   │
└─────────────────────────────────────────────────┘
```

### Step 1: 阅读 YAML(精读)

**目的**:建立对 YAML 定义的完整、精确理解,不留模糊。

**操作**:
1. 打开目标 YAML(例如 `concepts/pda/fair_value_gap.yaml`)
2. 逐字段读完,包括:
   - `definition.short` 和 `definition.detailed`
   - `variants`(如有)
   - `parameters`(默认值、可调范围)
   - `states` / `lifecycle`
   - `related`(depends_on / used_by / composed_of)
   - `notes`(特别重要,常有冲突裁决的关键说明)
3. 补充阅读 `depends_on` 指向的 YAML
4. 查 `GLOSSARY.md` 确认术语理解

**产出**:
- 心中有底:这个概念的**边界**在哪
- 一个简短摘要写在 design doc 顶部(Step 2 产出的一部分)

**陷阱**:
- ❌ 跳着读,只看 `definition`
- ❌ 看完就开始写代码,省掉 Step 2
- ❌ 忽略 `notes` 字段(那里常埋雷)

**时长**:30-60 分钟

---

### Step 2: `/plan-eng-review` → 生成 Design Doc

**目的**:**在写代码前强制把隐性决定显性化**。

**操作**:
1. 在 Claude Code / gstack 中运行:
   ```
   /plan-eng-review

   任务:实现 [PDA 名称] detector
   目标 YAML:[文件路径]
   已读:YAML 全文(附在 context)
   ```
2. gstack 会和你交互,问出**所有隐性假设**。例如 FVG:
   - 三根 K 线窗口还是滚动扫描?
   - 如何处理跨周末的 gap?
   - 多时间框架 FVG 如何区分?
   - 状态机如何记忆历史?
3. 产出 `docs/design/<feature>_design.md`,包含:
   - **数据结构**(Pydantic model 草图)
   - **算法伪代码**
   - **状态机图**(ASCII)
   - **边界条件清单**(至少 20 条)
   - **单元测试矩阵**(覆盖每个边界)
   - **性能预算**(单次调用 < N ms)
   - **与 YAML 的映射表**(每个代码决策对应 YAML 的哪一行)

**示例产出结构**:

```markdown
# FVG Detector Design

## 1. YAML 映射
- YAML 字段 `variants.BISI.direction=bullish` → 代码 `FVG.direction = "bullish"`
- YAML 字段 `parameters.ce_ratio=0.5` → 代码 CE = (top + bottom) / 2
- ...

## 2. 数据结构
```python
class FVG(BaseModel):
    id: str
    symbol: str
    timeframe: Timeframe
    direction: Literal["bullish", "bearish"]
    ...
```

## 3. 算法
(伪代码)

## 4. 状态机
```
active ──test──> tested
       ──mitigate──> mitigated
       ──close_through──> inverted
```

## 5. 边界条件清单(共 25 条)
- [ ] 三根 K 线连续,第 1 和第 3 是 doji → 中间 K 是 doji 也仍识别 FVG (纯几何)
- [ ] 第 2 根是实体巨大的 displacement → 识别, has_displacement=True
- [ ] 周末断裂:Fri 17:00 收 到 Sun 18:00 开之间不识别 (session-break 排除)
- [ ] ...

## 6. 单元测试矩阵
| TC# | 场景 | 输入 | 预期 |
|---|---|---|---|
| 1 | 标准 Bullish FVG | [K1,K2,K3] | 识别为 BISI, strength=exceptional, has_displacement=True |
| 2 | 中间 K 是 doji | [K1,doji,K3] | **仍识别**(纯几何), strength=weak, has_displacement=False;质量低但是 FVG |
| 3 | 周末 gap | [Fri-close, gap, Sun-open] | **不识别** (session-break 排除, 不是 displacement 缺口) |
| 4 | 0-tick 边界 | K[i-1].high == K[i+1].low | **不识别** (严格 `<`) |
| ... |

## 7. 性能预算
- 单次 detect() < 10ms
- 100 根 K 线批量扫描 < 100ms
```

**产出交给**:
- 你自己 review
- gstack 会在 `/review` 阶段回头检查代码是否符合此 doc

**陷阱**:
- ❌ 设计文档太简略(< 500 字)
- ❌ 边界清单 < 20 条(说明没想透)
- ❌ 没有 YAML 映射表(后续无法追溯)

**时长**:2-4 小时

---

### Step 3: 实现代码 + 单元测试

**目的**:按 design doc 写代码,**测试和代码同时写**。

**操作**:
1. 先写 Pydantic 数据结构
2. 再写 detector 基类 interface
3. 实现具体 detector,逐个函数写
4. **每写一个函数,立刻写对应的单元测试**(TDD-ish)
5. 覆盖 design doc 的边界清单 100%
6. 跑 `pytest tests/unit/<feature>/` 全绿
7. 跑 `mypy` 无 error
8. 跑 `ruff check` 无 warning

**代码质量要求**:
- 所有 public 函数有类型标注
- 所有 public 函数有 docstring(说明输入输出 + 关键逻辑)
- 函数长度 < 50 行(复杂的拆分)
- 避免全局状态(detector 是纯函数 + state machine 明确)
- 日志点覆盖关键决策(便于后期 debug)

**示例**:

```python
class FVGDetector(PDADetector):
    """Fair Value Gap 检测器。

    Based on: concepts/pda/fair_value_gap.yaml v1.0
    Design doc: docs/design/fvg_design.md
    """

    def __init__(self, config: FVGConfig):
        self.config = config
        self._state = FVGStateMachine()

    def detect(
        self,
        candles: list[Candle],
        timeframe: Timeframe
    ) -> list[FVG]:
        """扫描给定 candles,返回所有识别到的 FVG。

        Args:
            candles: 按时间升序排列的 OHLCV
            timeframe: 时间框架

        Returns:
            按形成时间升序的 FVG 列表

        Raises:
            InsufficientDataError: 少于 3 根 K 线
        """
        if len(candles) < 3:
            raise InsufficientDataError(...)

        results = []
        for i in range(1, len(candles) - 1):
            if self._is_bullish_fvg(candles, i):
                results.append(self._build_fvg(candles, i, "bullish"))
            elif self._is_bearish_fvg(candles, i):
                results.append(self._build_fvg(candles, i, "bearish"))

        return results

    def _is_bullish_fvg(self, candles: list[Candle], i: int) -> bool:
        """三根 K 线规则:K[i-1].high < K[i+1].low 且 K[i] 为阳线位移。"""
        prev_high = candles[i-1].high
        next_low = candles[i+1].low
        mid = candles[i]

        # 边界:周末断裂处不识别
        if self._is_weekend_break(candles[i-1], candles[i]):
            return False

        # 核心规则
        if prev_high >= next_low:
            return False

        # Displacement 判断
        if not self._is_displacement(mid):
            return False

        return mid.close > mid.open  # 阳线
```

**陷阱**:
- ❌ 边界条件的测试不写(只测 happy path)
- ❌ 不写 docstring(三个月后忘了在干啥)
- ❌ 日志点不够,问题发生后无法追溯

**时长**:2-5 天(取决于 PDA 复杂度)

---

### Step 4: 历史数据运行,生成识别结果

**目的**:在真实数据上运行,产生可审阅的结果。

**操作**:
1. 准备历史数据(NQ 过去 1-3 个月的 1m 数据)
2. 运行 detector:
   ```python
   candles = load_parquet("data/historical/NQ_1m_2026Q1.parquet")
   detector = FVGDetector(config=default_config)
   fvgs = detector.detect(candles, timeframe="5m")
   ```
3. 产出结果清单:
   ```
   识别到 FVG 总数:432
   - Bullish BISI:218
   - Bearish SIBI:214
   分布:
   - NY AM KZ:156 (36%)
   - London:102 (24%)
   - Asia:87 (20%)
   - Other:87 (20%)
   ```

**产出**:
- `output/fvg_detection_results.csv`(时间戳 + 方向 + top/bottom + CE + 状态转换历史)
- 统计摘要

**陷阱**:
- ❌ 只跑几天数据(样本不足)
- ❌ 只看总数不看分布(可能大量集中在异常时段)

**时长**:1-2 小时

---

### Step 5: 可视化 Sanity Check(最关键一步,不能跳)

**目的**:**人眼验证代码识别结果是否符合 ICT 原意**。

**操作**:

1. 运行 `tools/visualize_pda.py`:
   ```bash
   python -m tools.visualize_pda \
     --detector fvg \
     --data data/historical/NQ_1m_2026Q1.parquet \
     --timeframe 5m \
     --output output/fvg_visualization.html
   ```

2. 工具生成 Plotly 交互式图表:
   - K 线图(candlestick)
   - FVG 识别结果叠加(半透明色块标注 top/bottom/CE)
   - 状态变化用颜色区分(active=绿/蓝,tested=黄,mitigated=灰,inverted=红)
   - Hover 显示详细信息(时间、规格、触发原因)

3. **你本人**打开浏览器,逐个审阅:
   - 前 50 个识别结果:**每一个**都看,确认是真的 FVG
   - 随机 50 个:快速扫视,看有没有误识别
   - 你记忆中的某几天(比如 FOMC 日)单独审:行为是否符合预期

4. 打分:
   - 正确识别率(True Positive)≥ 85% → 通过
   - 误识别率(False Positive)≤ 10% → 通过
   - 漏识别率(False Negative):难以精确算,主观"我眼睛能看到但代码漏了的"< 15% → 通过

5. 记录发现的问题(分类):
   - **代码 Bug**:逻辑错误,修代码
   - **YAML 模糊**:YAML 没定义清楚边界,回头补 YAML
   - **参数不合适**:参数默认值需要调,config 改
   - **真实 ICT 不清晰**:ICT 方法论本身在这个场景模糊,接受现状

**审阅样本量**:
- PILOT 阶段(FVG):**100+ 样本**
- 其他 PDA:**30-50 样本**(有方法论基础,可以缩减)
- Entry 模型:**每个模型 20-30 个 setup 样本**

**陷阱**(严重):
- ❌❌❌ **跳过这一步**(最严重的错误)
- ❌ 随便看几个就说"差不多"
- ❌ 只看 Happy Path 不看异常时段

**时长**:
- PILOT(FVG):**半天到一天**
- 其他 PDA:2-4 小时

---

### Step 6: `/review` 审查代码

**目的**:gstack 自动审查代码质量。

**操作**:

1. 在 Claude Code 中:
   ```
   /review

   审查目标:src/ict_trader/pda_engine/fvg.py + 对应 tests/
   设计依据:docs/design/fvg_design.md
   ```

2. gstack 会检查:
   - 边界条件完整性(design doc 的 20+ 条是否都有 handle)
   - 状态机对称性(所有 state → state 路径都覆盖)
   - 潜在 race condition
   - 资源泄漏
   - 与设计 doc 的偏离

3. gstack 输出:
   - Critical issues(必须修)
   - Warnings(建议修)
   - Minor(可延后)

4. 处理:
   - Critical 全部修复
   - Warnings 按判断处理
   - Minor 记录 TODO

**时长**:30-60 分钟(修复时间另算)

---

### Step 7: 偏差处理决策树

**目的**:Sanity Check / `/review` 发现问题后,**系统地**决定怎么处理。

**决策树**:

```
发现偏差
    │
    ├── 是代码 Bug(逻辑错、状态机错、边界错)?
    │   ├── YES → 修代码 → 回 Step 3 重跑测试 → 回 Step 5 复核
    │   └── NO ↓
    │
    ├── 是 YAML 定义模糊?
    │   ├── YES → 补 YAML:
    │   │   • 在 YAML 中新增明确定义
    │   │   • 版本号 +1(如 v1.0 → v1.1)
    │   │   • 在 knowledge/CHANGELOG.md 记录
    │   │   • 回 Step 1 重新读 YAML
    │   │   → 回 Step 2 更新 design doc
    │   │   → 回 Step 3 调整代码
    │   └── NO ↓
    │
    ├── 是参数需要调整?
    │   ├── YES → 改 config 值,不改代码或 YAML → 回 Step 5 复核
    │   └── NO ↓
    │
    ├── 是 ICT 方法论本身在此场景模糊?
    │   ├── YES → 接受不完美:
    │   │   • 在代码中记录 known limitation
    │   │   • 在 YAML.notes 中说明
    │   │   • 继续下一步
    │   └── NO ↓
    │
    └── 是我对 ICT 理解错了?
        └── 回头学习 ICT 原文,建立正确理解 → 重新开始
```

**关键原则**:
- **YAML 是 Living Document**,允许改(但要记录)
- **代码服从 YAML**,而不是代码 "认为对" 就行
- **ICT 本身有模糊性**,不要追求 100% 精确

**陷阱**:
- ❌ 为了让代码过 sanity check,强行调参数(参数调过头就失去 ICT 原意)
- ❌ 改 YAML 但不改版本号 + 不记录
- ❌ 发现 YAML 有问题但只改代码(埋雷)

---

## Definition of Done(每个 Feature 必须通过)

```
☐ Step 1: YAML 精读完成,理解无歧义
☐ Step 2: Design doc 产出,至少 20 个边界条件清单
☐ Step 3: 代码实现完成,单元测试 100% 覆盖 design doc 边界
☐ Step 4: 历史数据运行成功,产出识别结果清单
☐ Step 5: 可视化 Sanity Check 通过:
          - 样本量符合要求(PILOT 100+,其他 30-50)
          - 正确识别率 ≥ 85%
          - 误识别率 ≤ 10%
☐ Step 6: /review 无 Critical issue
☐ Step 7: 所有偏差都经过决策树处理,无悬而未决
☐ 性能:单次检测 < 预算(典型 10ms)
☐ 确定性:同输入跑 100 次结果一致
☐ 文档:design doc 是最新的,与代码一致
```

不满足不能进入下一个 feature。

---

## 常见陷阱 Top 10

### 陷阱 1: 把 YAML 当伪代码逐行翻译

YAML 是**人类描述**,不是代码。例如 YAML 说 "明确的 displacement",代码不能写 `if displacement == "明确":`,要写 `if displacement_atr_multiple >= 1.5:`。

**对策**:Step 2 的 YAML 映射表,强制把"人话"翻译成"参数"。

### 陷阱 2: 第一版代码就追求完美

FVG 代码第一版识别 82%,就想让它 95%,然后改过头了。

**对策**:接受 85% baseline,进入下一阶段。回头有时间再优化。

### 陷阱 3: Sanity Check 只看正常场景

NFP 日、周末、低流动性时段都不看,上线后才炸。

**对策**:强制审阅 100 个样本覆盖各种时段。

### 陷阱 4: 跨时间框架混淆

1m 跑出来的 FVG 和 5m 跑出来的 FVG 放一起,得到垃圾。

**对策**:FVG 的 data model 带 `timeframe` 字段,绝不能跨 tf 混用。

### 陷阱 5: 忽略状态机

只做了 "识别",没做 "状态转换"。信号触发后 FVG 还是 active,代码以为它有效,实际已经 mitigated。

**对策**:状态机是 detector 的 first-class citizen,不是后加的。

### 陷阱 6: 不处理数据缺失

Broker 偶尔漏一根 K,代码以为 displacement,实际是数据问题。

**对策**:数据完整性校验在 data_pipeline 做,detector 收到的是已校验数据。

### 陷阱 7: 硬编码阈值

代码里写死 `atr_multiple = 1.5`,而不是从 YAML 读。

**对策**:所有参数必须从 `config/*.yaml` 或 YAML 的 `parameters` 字段读。

### 陷阱 8: 忘了性能

代码对,但单次检测 500ms,实时运行扛不住。

**对策**:性能预算在 design doc 里明确,Step 3 写完要 benchmark。

### 陷阱 9: 不做确定性检查

同一段历史数据跑两次,结果不一样(因为用了 `set()` 遍历,或者浮点精度)。

**对策**:DoD 里明确要求"同输入跑 100 次结果一致"。

### 陷阱 10: 发现偏差不走决策树,硬改代码

看到误识别就加 `if`,代码越改越烂。

**对策**:偏差必走 Step 7 决策树,区分是 bug、YAML 问题、参数问题、还是本质问题。

---

## 工具配套

### 工具 1: `tools/visualize_pda.py`

**作用**:任意 PDA/Structure 的可视化 sanity check。

**接口**:
```bash
python -m tools.visualize_pda \
  --detector <name> \
  --data <parquet_path> \
  --timeframe <tf> \
  --start <date> \
  --end <date> \
  --output <html_path>
```

**功能**:
- 读历史数据
- 调用 detector
- 用 Plotly 生成交互式图表
- 识别结果叠加标注,带状态 tooltip
- 本地浏览器可交互

### 工具 2: `tools/prompt_tester.py`

**作用**:LLM prompt 单独测试,不跑整个系统。

**场景**:Bias 层 prompt 调优时,不想每次都跑完整 pipeline。

### 工具 3: `tools/backfill_historical.py`

**作用**:从 broker 下载历史数据到 Parquet。

### 工具 4: gstack 命令集成

| 场景 | 命令 |
|---|---|
| 实现前设计 | `/plan-eng-review` |
| 实现后审查 | `/review` |
| 诊断怪异行为 | `/investigate` |
| 资金相关代码 | `/cso` |
| 危险操作 | `/careful` / `/guard` |
| 周复盘 | `/retro` |

---

## 方法论版本控制

本方法论本身会随实践演进。

**v1.0**(2026-04-23):初始版本,基于项目开始前的理论设计
**计划中的修订点**:
- FVG PILOT 完成后,根据实战调整(预计 v1.1)
- 第 3 个 PDA 完成后,提炼共通模式(预计 v1.2)
- Entry 模型完成后,补充 Entry 特有模式(预计 v2.0)

每次修订后:
1. 更新本文档
2. 在 `CHANGELOG.md` 记录
3. 回头看之前完成的 feature 是否需要 retrofit

---

## 给自己的话

当你(Patrick)在 L3 代码阶段感到**"心里没底"**时,回到这份文档。

- **PILOT 阶段允许反复**:FVG 做 2 周没做完也正常,方法论对了,后面会快。
- **Sanity Check 不能省**:再忙也要看 100 个图。
- **YAML 可以改**:发现定义不精确,回头补,不丢人。
- **方法论是护栏,不是枷锁**:有些场景可以灵活,但不能跳过步骤。

**当你怀疑方法论本身时,跑一次 `/retro`,审视是流程问题还是执行问题**。

---

**END OF L2 → L3 Code Translation Methodology v1.0**
