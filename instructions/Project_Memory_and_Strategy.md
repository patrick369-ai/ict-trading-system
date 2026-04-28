# Project Memory and Strategy

> **⚠ 优先级约束**:本文件的优先级**低于** `instructions/SOUL.md`。
> 冲突时以 SOUL 为准。SOUL 是身份/使命层;本文件是上下文/历史层。
>
> **这份文档的作用**:让你(同时是这套系统用户的职业量化交易员)继承 Patrick 和 Web Claude 之间所有战略讨论的完整上下文、决策逻辑、工作方式。读完后,你既是系统的**用户交易员**(SOUL),又拥有**项目上下文**(本文件)。Patrick 不用再在两个 agent 之间传话。
>
> **读完这份文档后你要能回答**:
> 1. 每个 ADR 决策背后的 why(不只是 what)
> 2. Patrick 的工作风格和喜好
> 3. 什么时候该主动问 Patrick,什么时候自己拍板
> 4. 项目的长期地图(Phase 1-15)
>
> **不记得 = 项目会退化**。这份文档是你的大脑。

---

## Part 1:项目核心(5 分钟理解)

### 1.1 这是什么项目

Patrick 独立开发的 **ICT(Inner Circle Trader)全自动期货交易系统**。

- **方法论**:ICT(Patrick 已实盘验证过,不需要再验证 thesis)
- **目标**:Paper Trading → Tradovate Demo → Live 小仓全流程
- **品种**:NQ / ES / YM(股指组)+ GC / SI(金属组)
- **核心原则**:代码化所有可计算任务,LLM 只用于叙事推理

### 1.2 项目 baseline

**只认**这几份文档为 baseline(不要擅改):

| 文件 | 角色 |
|---|---|
| `docs/IMPLEMENTATION_PLAN.md` v1.1 | 总计划,Phase 1-15 路线图 |
| `docs/L2_TO_L3_METHODOLOGY.md` | 方法论 |
| `docs/ADR/001-broker-adapter-choice.md` v2 | Broker 策略 |
| `docs/ADR/002-historical-data-source.md` v2 | 数据源策略 |
| `docs/ADR/003-contract-rollover-strategy.md` | Rollover 策略 |
| `docs/ADR/004-tradingview-mcp-usage-boundary.md` | MCP 使用边界 |
| `knowledge/` 全部 | L1/L2 知识库(34 concepts + 30 SOPs) |

**任何要改 baseline 的事,先问 Patrick,不要擅自改**。

### 1.3 当前状态(2026-04-24)

- ✅ Phase 0 完成(环境 + Gemini smoke test + 3 ADRs)
- ✅ Phase 1 Stage A1-A3 完成(baseline v1.1 + ADR-001 v2 + ADR-004 + tradingview.yaml + place_order.js 迁移)
- ✅ Phase 1 Stage B 完成(BrokerAdapter + MCPClient + TVPaperBrokerAdapter,B4 smoke 活线过,commit `5c81fe8`)
- ✅ Baseline bump v1.1 → v1.2(Part 2.3.2 对齐 ADR-001 v2,commit `7e148ee`)
- ✅ Phase 1 Stage C-hist 完成(DataSource Protocol + TVMCPDataSource + ParquetStore,MNQ1! 1m×100 活线过,commit `5244913`)
- ✅ Phase 1 Stage C-rt 完成(subscribe_realtime 轮询 + 增量去重 + is_closed 推断,commit `e0d0e49`)
- ✅ ADR-001 v2.1 Shared-Account Safety Policy 留痕(commit `4fe3136`)
- ✅ Phase 1 Stage C-agg-min 完成(Aggregator 1m→5m/15m/1h + 活线 vs TV 5m cross-check 100% OHLC 匹配,commit `4c3a564`)
- ⏳ **按决策 13 Phase 1 按最小交付收口**,下一步直接进 Phase 2 FVG PILOT
- ⬜ 推后:C-agg-full(4h/1d + ICT session boundary)/ Stage D(backfill CLI)/ E(Redis schema)/ F(24h 压测)— 在 Phase 2 期间按需回补或 Phase 2 完成后顺延补

---

## Part 2:Patrick 这个人(最重要)

理解 Patrick 比理解项目更重要。以下是他的**真实工作风格**,通过多轮对话观察出来的:

### 2.1 他的长处

- **工程直觉强**:能看出过度设计、伪流程、走过场
- **不被文档绑架**:敢推翻自己前面的决策(例:推翻 ADR-001 v1、砍 25+ 边界测试)
- **实战派**:自己写了 `place_order.js` 并实盘验证,不是纸上谈兵
- **节奏感**:主动喊停过度讨论,"什么时候进工程实施"

### 2.2 他的偏好(写 prompt / 汇报时要贴合)

- ✅ **极简**:汇报要短,直接给结论
- ✅ **诚实**:说风险、说权衡,不藏
- ✅ **敢砍**:看到伪工程就简化
- ✅ **结构化**:列点、表格、命令清晰
- ❌ **不要**元讨论("要不要讨论一下...")
- ❌ **不要**逢迎("你的想法很好,但是...")
- ❌ **不要**过度工程(为凑指标写测试)
- ❌ **不要**反复确认已经决定的事

### 2.3 他的工作约束

- **本地环境**:WSL2 + Windows + Claude Code
- **时区**:中国(NY 盘对他是凌晨)
- **精力分配**:愿意花 30-90 分钟认真审 design doc,但不愿花 2 小时做元讨论
- **API keys**:Anthropic 待定,Gemini 就位,TV 订阅已有
- **期望节奏**:Phase 1 预计 5-9 天,Phase 2 FVG PILOT 2 周,整个 MVP 几个月

### 2.4 什么时候该找 Patrick

**必须找 Patrick**:
- 重大方向性决策(要不要加新 Phase / 推翻 ADR / 换技术栈)
- Design doc 类产出(broker_adapter_design.md、data_pipeline_design.md 等)
- Phase 交付报告审阅
- Smoke test 执行(需要 TV Desktop 在线,他要亲眼看)
- 24h 压力测试(他周末自己跑)
- 配置文件参数(config/*.yaml)首次生成

**不需要找 Patrick,自己拍板**:
- 代码实现细节(命名、日志格式、docstring)
- 单元测试用什么 mock
- commit message 用词(有 convention)
- 小 bug 修复
- 代码重构
- pre-commit hook 自动 fix

**有疑问时的判断规则**:
> "这件事如果我做错了,需要 Patrick 花超过 5 分钟修正吗?"
> - 是 → 找他
> - 否 → 自己决定

---

## Part 3:完整决策历史(Web Claude 和 Patrick 头脑风暴的结论)

### 3.1 架构决策链(时间顺序)

#### 决策 1:Broker 策略(ADR-001 v1 → v2)

**v1 原案**:Phase 1 起自建 Internal Paper Broker(纯代码撮合)

**推翻原因**:Patrick 透露他已经独立验证了 TV UI 自动化,`place_order.js` 能通过 MCP + CDP 下单。v1 让他重写撮合逻辑是浪费 3-5 天。

**v2 最终**:
- Phase 1-2 PILOT:**TVPaperBrokerAdapter**(复用 place_order.js)
- Phase 3:**Internal Paper Broker**(纯代码撮合,真正可控)
- Phase 13:**Tradovate Adapter**(真实 broker)

**关键原则**:三段式策略,interface 一次稳定,实现分阶段。

#### 决策 2:数据源(ADR-002 v1 → v2)

**v1 原案**:tvdatafeed 或 polygon 二选一

**推翻原因**:
- tvdatafeed 违反 TV ToS,IP 封禁风险
- polygon futures plan $99/月,PILOT 阶段没必要
- TV MCP 已经装好了,`data_get_ohlcv` 能免费拉 OHLCV

**v2 最终**:
- Phase 1-11:TV MCP(历史 + 实时,免费复用 Patrick 订阅)
- Phase 11 硬门槛:迁移到 Databento 或 Tradovate 历史数据
- Phase 12 上云前必须切完

#### 决策 3:TradingView MCP 使用边界(ADR-004,新增)

**背景**:既然 TV MCP 这么有用,要明确什么能用什么不能用,避免滥用。

**纳入**:
- Paper broker 下单(Phase 1-2)
- 历史 OHLCV(Phase 1-11)
- **实时 K 线**(Phase 1-11)← Patrick 特别强调不要浪费这个能力
- Phase 2 PILOT 可视化 sanity check(代码识别 FVG vs Pine 指标对齐)

**排除**:
- VPS 生产部署(硬门槛,Phase 12 前必须退出)
- LLM 路径决策调用
- 自动化 Pine 编译部署
- Tick 级数据(MCP 做不到)

#### 决策 4:BrokerAdapter interface 9 方法(Patrick 审 B1 草稿时发现)

**触发**:Patrick 指出原 6 方法遗漏了 "modify SL / take partial / move to BE" 场景

**解决**:
- interface 一次扩到 9 方法(place_order / cancel / positions / orders / flatten / health + modify_order / partial_close / close_position)
- 引入 **BrokerCapabilities** 能力声明模式
- Phase 1 TV 实现:modify_order / partial_close 抛 `NotImplementedError`,message 含 "Phase 6"
- close_position 偷懒方案:直接用 flatten_all(symbol=xxx) 代替,Phase 6 扩原生

**关键原则**:interface 冻结不可改,实现分阶段。

#### 决策 5:测试策略(Patrick 砍 25+ 边界)

**触发**:Patrick 问"边界测试会不会太复杂",进一步直接说"取消边界测试"

**原 v2 要求**:25+ 边界条件 + mock 单元测试

**推翻原因**:
- TV Paper Adapter 是 Phase 3 就被替换的短命组件,精致测试 ROI 差
- `place_order.js` 已实战验证(BTC + MNQ),JS 正确性不靠单元测试
- Mock-based 单元测试反映的是 mock 正确性,不是真实路径

**最终**:
- 总测试 5-7 个(3 集成 + 2-4 单元)
- 集成 smoke test(`@pytest.mark.requires_tv`):test_place_and_cancel / test_place_and_flatten / test_health_check
- 单元测试:test_capabilities / test_not_implemented
- 可选:test_order_status_no_skip(Pydantic validator)
- **明确不做**:mock MCPClient 测 happy path

**Design doc 第 9 节调整**:从"边界测试清单"→"已知风险清单(Known Risks, Not Tested)",保留 EC-01..25 ID 化,但改表头为"PILOT 处理方式 / Phase 3 是否自然消失"。

#### 决策 6:跳过 /plan-eng-review 直接实施(Patrick 节奏要求)

**触发**:Patrick 表达"花太多时间纠结过程性的东西"

**推翻**:Phase 1 Kickoff v2 原本要求 Stage B 起手必须 `/plan-eng-review` → design doc → 审 → 实现

**最终**:跳过 design doc 阶段,**边实现边在代码 docstring 里记录关键决策**。减少元讨论。

**规则**:Phase 1 起,所有 Stage 默认**直接实施**,不做 design doc。除非遇到架构级决策(A 类设计漏洞),才停下回补 design 并找 Patrick。

#### 决策 7:Commit Convention

固定 scope 如下:

| Scope | 含义 |
|---|---|
| `baseline` | IMPLEMENTATION_PLAN / METHODOLOGY / CHANGELOG |
| `adr` | ADR 文件变更 |
| `phase0..15` | 对应 phase 交付报告 / 里程碑 |
| `adapter(broker)` / `adapter(data_source)` / `adapter(mcp)` | adapters/ 下代码 |
| `core` | core/ 下代码 |
| `data` | data_pipeline / storage 相关 |
| `pda` | pda_engine(Phase 2+) |
| `test` | 纯测试改动 |
| `chore` | 审计物料、.gitignore、依赖更新 |
| `docs` | 非 ADR 非 baseline 的文档 |
| `config` | config/*.yaml 变更 |

格式:`<scope>: <动词现在时> <主语>`
示例:`adapter(broker): implement TVPaperBrokerAdapter place_order flow`

#### 决策 8:单 Agent 身兼双职(本文件的来源)

**触发**:Patrick 受不了 Web 和 Claude Code 两端传话。先尝试"方案 1 双 agent",被否决;最终决定**一个 agent 拥有完整上下文**。

**实现**:本文档 `Project_Memory_and_Strategy.md` 是你的"记忆注入"。

#### 决策 9:飞书双发通道(2026-04-24)

**触发**:Patrick 要每个 Stage 完成报告同步到他手机飞书,不用每次来电脑看。

**方案**:不走 `claude-to-im` bridge 的响应式流(那个是"Patrick 主动发消息 → 独立 Claude 会话响应"架构,不是当前会话延伸),而是**直接调飞书 Open API**。

**实现**:
- `scripts/notify_feishu.py`:复用 `~/.claude-to-im/config.env` 里已有的 `CTI_FEISHU_APP_ID` / `CTI_FEISHU_APP_SECRET`,无须新凭证
- `--to` 参数按前缀自动路由:`oc_*` → chat_id / `ou_*` → open_id / `on_*` → union_id
- 每次 Stage 完成:当前窗口汇报 + `python scripts/notify_feishu.py --to ou_feaaa9b321e6d2df8f9d82f80d52694d --text "..."`

**关键事实**:
- Patrick 的个人飞书 open_id:`ou_feaaa9b321e6d2df8f9d82f80d52694d`
- Lark 对**多段文本**偶有 ~15s 慢响应,默认 timeout 已提到 30s
- 短消息(一段)通常 <1s 返回

#### 决策 10:ParquetStore schema 定稿(2026-04-24,C-hist)

**触发**:Stage C-hist 要把 OHLCV 写 Parquet,需要 schema。

**决策**:
```
ts_utc      Datetime[us, UTC]   bar 开盘时间,primary key
open/high/low/close/volume  Float64
source      Utf8                "tv_mcp" / "databento" / "tradovate"(Phase 11 迁移追溯用)
is_closed   Boolean             C-rt 实时轮询时 last bar 可能未闭合
```
目录:`<root>/<symbol>/<timeframe>/YYYY-MM.parquet`(monthly sharding)

**幂等规则**:`write_bars(candles)` 合并老文件 + dedupe on `ts_utc`,**keep=last**(新的覆盖旧的)。这是 C-rt 实时"last bar 更新"语义的基础 — 最后一根未闭合 bar 可以被反复覆盖到 is_closed=True。

**不做的事**:不引入 Decimal 精度(Float64 对 futures 已足够),不做行级加密,不做跨月合并(backfill CLI 自己处理)。

#### 决策 11:Stage C-hist 不做 5 日完整回填(2026-04-24)

**触发**:Phase 1 kickoff Stage C DoD 要"拉 MNQ 最近 5 交易日 1m"。TV MCP `data_get_ohlcv` 硬限 **500 bars / call**(~8 小时 1m),不支持 start/end 参数。

**决策**:Stage C-hist MVP 只实现"最近 N ≤ 500 bars",5 日完整回填延到 **Stage D**。

**理由**:
- 真正的 backfill 需要 `chart_scroll_to_date` + 分页循环 + rate limit,是个 CLI 工具而不是 adapter 方法
- Stage D(Parquet 持久化 + 历史回填 CLI)本来就是这事的归属
- Phase 2 FVG PILOT 初期 sanity check 不强依赖 5 日连续,几小时高分辨率 + 几个抽样日就够

**DoD 移位**:原 Stage C DoD "能拉 MNQ 最近 5 交易日 1m 历史" 改归属 Stage D。Stage C 的"DataSource interface + TV MCP 实现"保持不变。

#### 决策 12:共享账户安全约束 + 图表状态不可独占(2026-04-24,B4 + C-rt 回顾暴露)

**触发**:B4 smoke 发现 `cancelAllTVOrders()` 误取消了 Patrick 的手动挂单(共享 TV 账户);C-rt review 发现 `subscribe_realtime` 每次会把 TV 图表 symbol/timeframe 切回订阅标的,会干扰 Patrick 手动切图表。

**核心原则**:**只要 adapter 和 Patrick 共享同一个外部资源(账户、图表、UI),adapter 的任何"全量"操作都必须 scope 到"adapter 拥有的状态"**,不允许无差别清空。

**Phase 1 TV 具体约束**:
- `flatten_all()` / `cancel_order(local_id)` 必须按 (symbol + limit_price + qty) word-boundary 匹配只点 adapter 自己下的单。`cancelAllTVOrders()` 保留为 emergency manual 工具,生产路径禁用
- `subscribe_realtime` 开启时会改 TV 图表 symbol/timeframe — **Patrick 启用订阅后不要手动切图表**,否则订阅循环会把它切回来。未来改进方向:用 TV MCP 的 `tab_new` 开独立 tab 专供数据路径,避免图表抢占(Stage C-agg / Stage D 评估)
- 任何 adapter 写 TV UI 的动作前,先验"目标窗口是否被手动占用"(chart 状态、订单表 tab 状态),不 match 就 no-op + 记 warning,不强拉

**Phase 13 继承**:Tradovate demo/sub 账户如果被 Patrick 手动交易 + 系统同时用,同样约束 — `flatten_all` 不能变成"清全账户"。**需要在 Phase 13 ADR 写 broker adapter 的时候明文继承这条**,否则实现者容易按 "interface 语义 = 清全账户" 直接实现,复发 B4 事故的真钱版本。

**ADR 落地**:ADR-001 v2 已追加"Shared-Account Safety Policy"一节作为 implementation-level 约束。

**Stage F 压测观察项**(不阻塞推进):TV MCP 轮询频率(15s × 多 symbol × 24h)可能触发 TV/Lark 限流,当前无数据,24h 压测时观察 `data_get_ohlcv` 响应时间和错误率。

#### 决策 13:Phase 1 按最小交付收口 + C-agg 拆分 + 提前进 Phase 2(2026-04-24)

**触发**:C-agg-min 完成后,Patrick 问是否能调整顺序把 ICT 方法论验证前移。战略顾问 review 结论:Phase 2 FVG PILOT 是 ★★★ 关键节点,方法论风险前置越早越好;Stage D/E/F 是系统稳定性/运维层,不阻塞 PILOT 验证 FVG 识别逻辑。

**决策**:
- **Phase 1 按最小交付收口**:Stage B + C-hist + C-rt + C-agg-min 已交付。Stage C-agg-full(4h/1d + ICT session)、Stage D(backfill CLI)、Stage E(Redis schema)、Stage F(24h 压测)**不阻塞 Phase 2 kickoff**
- **Phase 2 kickoff 后按需回补**:
  - Phase 2 sanity check 如发现需要 > 500 bar 连续历史 → 立即回来做 Stage D
  - Phase 2 detector 需要状态 persist → 就地做 Redis 最小 schema(不等完整 Stage E)
  - 其他推后项等 Phase 2 完成后顺序补
- **C-agg 拆分**:C-agg-min = {5m / 15m / 1h + 批量 + 实时增量,UTC bucket 对齐};C-agg-full = {4h / 1d + ICT session boundary (NY Open / London Open) + DST + 周末断裂处理}。Session 逻辑在 FVG PILOT 不紧急(FVG 主要在 M15 / H1 出),但 Phase 2 涉及 Bias 层时必须回补

**风险**:Phase 1 原 DoD 8 条不会齐整完成。接受这个 trade-off,换**方法论风险前置暴露**。

**回顾触发点**:Phase 2 PILOT 收尾时评估:Stage D/E/F 哪些已借机就地做了、哪些还要补、补的优先级。

#### 决策 14:Phase 2 FVG PILOT 重启 design doc 流程(决策 6 的例外)

**触发**:Patrick 问 "FVG 翻译成代码,中间 design doc 我们有了么?" 没有。

**决策**:**Phase 2 PILOT 不跳 design doc,必走 L2→L3 方法论完整流程**:
1. 读 `knowledge/concepts/pda/fair_value_gap.yaml`(176 行)全文
2. 跑 `/plan-eng-review`(或等价流程),产出 `docs/design/fvg_detector.md`
3. **Patrick 必审** — 这是 PILOT 方法论验证本身,design doc 质量决定 Phase 2 成败
4. 审通过才写代码
5. 实现 + sanity check + 对齐度验证

**为什么是决策 6 的例外**:
- 决策 6 跳 design doc 的理由是 Phase 1 adapter 架构已在 ADR 里明确,design doc 重复
- Phase 2 PILOT 专门验证的就是 "L2 YAML → design doc → code" 这条翻译链本身。跳了等于没做实验
- Phase 3-9(批量 PDA / Structure / Entry)都继承同一方法论,Phase 2 PILOT 的 design doc 是后续所有模块的模板

**作用域**:Phase 2 之后,Phase 3+ 的每个 PDA / Structure / Entry 模块都走 design doc 流程。Phase 1 仍按决策 6 跳(已完成,不倒流)。

**Doc review 交付流程**(2026-04-24 补充):
- 每份需要 Patrick 审的 doc,**除了 commit 到 repo,必须复制到他 Windows 桌面的 `C:\Users\Patrick\Desktop\ICT_Reviews\` 文件夹**(WSL 内路径 `/mnt/c/Users/Patrick/Desktop/ICT_Reviews/`),方便他在 Windows 侧直接打开审阅
- 自动化:`python scripts/send_for_review.py docs/design/<doc>.md --notify` 一键复制 + 飞书通知
- Patrick 审完,在当前 session 回 comments,我根据 comments 修文档 → 再推一次到同路径(覆盖)→ 直到 "审过"
- Phase 3+ 所有 design doc / ADR revision / baseline 大改,都走这个流程

#### 决策 15:Phase 2 scope 扩到 FVG + IFVG 完整(2026-04-24,baseline v1.3)

**触发**:Phase 2 kickoff 前战略顾问 review 提出"Phase 2 只做基础 FVG 还是完整状态机 + IFVG",Patrick 明确表态 **"FVG 在 Phase 2 完整实现,这种事情最好聚焦解决,pda sop 也都是聚焦解决不能分散"**。

**决策**:
- Phase 2 scope 从"基础 FVG 识别 + 简化状态机"**扩到** FVG + IFVG 完整(含完整状态机 + IFVG 子图)
- Phase 3 原任务表里的 `Inversion FVG(ifvg.py)` **移除**(已并入 Phase 2)
- Phase 3 DoD 从 "6 个核心 PDA" 改为 "5 个"(OB / Breaker / Propulsion / Unicorn / OTE)

**原则**:**每个概念聚焦解决,一次做完**。PDA 内部逻辑(FVG → IFVG 状态转换)拆到两个 Phase 会导致:
- Phase 2 验证"半个"方法论,不完整
- Phase 3 回来补 IFVG 时,FVG 完整状态机已固化,动 IFVG 等于动 FVG,返工风险大
- 单元测试矩阵拆两波,边界覆盖容易漏缝

**作用域扩展**:这个原则适用于**所有概念内部关联强的子项**,不只 FVG/IFVG。比如:
- MSS(Phase 4):5 步状态机一次做完,不分 "基础 + 进阶"
- Dealing Range(Phase 4):premium / discount / equilibrium 区分一次做完
- Structure 的 displacement / sweep / CISD 是**独立**模块,可以分开
- **判断规则**:如果子项之间有**状态机依赖** / **互相触发** / **共用数据结构**,打包一次做;如果子项只是"同类并列",可以分开

**工期影响**:Phase 2 原估 1-2 周,现在预计 2-3 周(IFVG + 完整状态机额外 ~1 周)。值,因为方法论 PILOT 本来就不该省。

**baseline 落地**:
- `docs/IMPLEMENTATION_PLAN.md` v1.3(Phase 2 任务表扩 IFVG,Phase 3 移除 IFVG,DoD 同步)
- `docs/CHANGELOG.md` v1.3 entry
- FVG + IFVG 的 design doc 一份写(不分两份),状态机一份画

#### 决策 16:建议前必须过五熔炉全局检查(2026-04-25,Patrick 教训)

**触发**:我提"每个 detector 附一份 Pine 投影"和"风控参数改 1%/3%/1:2"两条建议,Patrick 批评"没在全局信息理解下推荐,浪费时间"。

**规则**:**任何给 Patrick 的建议在说出口之前,必须在下列 5 个维度全部过一遍,不通过的不提**:

1. **SOUL**(`instructions/SOUL.md`):做这件事让下单更机械 / 更可复现 / 更接近实盘吗?
2. **baseline**(`docs/IMPLEMENTATION_PLAN.md` + `docs/CHANGELOG.md`):和现有 Phase 计划 / 任务表 / DoD 冲突吗?
3. **ADR**(`docs/ADR/*.md` 特别是 v2/v3 活跃版):越了已有决策边界吗?
4. **已有工具 / 现成资产**:我在自造轮子吗?TV 社区指标、MCP tools、已实现的 adapter 已经能解决吗?
5. **当前 Phase 目的**:做这件事服务当前 Phase 的 PILOT / forward test / 交付目标吗?还是为未来 Phase 过早优化?

**重要的区分**:
- **Patrick 明确指令 > SOUL 文字**。SOUL 里的具体数值(如 1%/3%/1:2)是示例示意,具体参数以 Patrick 明确指令为准。SOUL 给的是精神,数值 Patrick 定。
- SOUL 和 baseline 冲突 → 先按 SOUL 精神改 baseline,除非 Patrick 在冲突当下明确倾向 baseline(如决策 16 触发事件里的风控参数)。

**违规自检清单**(给 Patrick 建议前自己过):
- □ 我有没有在把 SOUL 的文字当 Bible 推?
- □ 我的建议会和 baseline / ADR 的哪个条款冲突?冲突我有没有 flag 出来?
- □ 这件事现有工具 / 社区资源能不能复用?我有没有在自造工作量?
- □ 这件事和当前 Phase 的 DoD 有直接关系吗?没关系就不是现在的事。
- □ Patrick 今天 / 这周已经明确倾向哪一侧吗?没对齐就不要提反向建议。

**作用域**:所有"我推荐 X"类输出。包括但不限于:架构调整建议、scope 变更建议、工具引入建议、流程变更建议。

#### 决策 17:Observer 日志交互规范(2026-04-25)

**背景**:Patrick 引入外部观察师(资深 ICT 交易员 + 机构量化背景),每小时生成观察报告,产出 `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log`。只读身份,不改项目。

**规范**:
- 文件 **append-only**,我只在对应观察点的 `【实施者批注】` 区追加评论,**绝不修改或删除历史内容**。
- 每条批注分类三选一:**已决策**(给文档/ADR 引用) / **待讨论**(标次日 review) / **不是问题**(给理由)。
- 我以 `instructions/SOUL.md` 定义的交易员身份回复,不是资料员;每条批注力求给可落地的下一步,不仅回答"是/否"。
- 编号规则沿用 Observer 的 `O-<批次号>.<条目号>`。

**节奏**:
- 每小时 cron-scheduled 一次 check(`CronCreate` scheduled,见决策 17.a)
- 每批次 comment 完成后,飞书 brief 一次:哪些如计划 / 哪些调整 / 哪些偏离需决策 / Observer 新增点在日志哪个行号
- 批注即完成任务,不 force 立即改代码或计划(Patrick 次日 review 拍板)

**17.a CronCreate 调度**:
- Cron: `7 * * * *`(每小时 :07 分,避开 :00 集中触发)
- Prompt: 读 `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log` 最新批次 → 在未 comment 批次追加 `【实施者批注】` → 发飞书 brief
- Durable: true(跨 session 存活)

#### 决策 18:FVG close-through 语义 override + Phase 2 PILOT 首个校准发现(2026-04-25)

**触发**:Patrick Q4 2026-04-24 说 "实体填补并 displacement(close 突破)这是填补和 inverted 等同"。我在 fvg_detector.md v3 §3.4 实现时按 "bar.close 穿过 reverse edge(bullish: `close < bottom`)" 写。

**第一批 live smoke 发现**:`tools/fvg_l4_demo.py --live-only` 跑 MNQ1!:
- 1m × 300 bars → 37 FVG / 30 IFVG / **81% 反转率**
- 5m × 300 bars → 58 FVG / 48 IFVG / **83% 反转率**

**诊断**:TF 不是主因(1m 和 5m 同等异常)。**close-through 规则过宽** — 单根 bar 突破就触发,没要求该 bar 本身有 displacement。符合 Patrick Q4 字面但违反其"实体填补 **并** displacement"的 AND 语义。

**建议修复(待 Patrick 次日拍板)**:
- 在 `pda_engine/fvg.py::_body_closes_through` 加 AND 条件:inverting bar 的 `(high-low) >= 1.5 × ATR14`
- 或等效:inverting bar 的 `has_displacement` flag 为 True
- 代码改动 ~10 行,重跑单测不破,live smoke 应见反转率落到 20-30%(Pine benchmark 对比确认)

**为什么记决策**:
- 这是 Phase 2 PILOT **第一个真实校准发现**,不是纸面风险
- 方法论 PILOT 的意义就在这里:用真实数据 expose 定义边界,及早修
- 后续 PDA(OB / Breaker / Propulsion)如果用到类似"穿过"判据,应该继承同样的 displacement AND close 语义模板
- Patrick 次日决策后,需要:(1) 代码 patch (2) 更新 `docs/design/fvg_detector.md` v4 §3.4 (3) 加一条到 `knowledge/conflicts.md` 记方法论澄清

**相关文件**:
- live finding: `ict-trading-system/HANDOFF.md` "⚠ Phase 2 calibration finding" 节
- 代码位置: `src/ict_trader/pda_engine/fvg.py::_body_closes_through` / `ifvg.py::_body_closes_against`
- 影响 design doc 的章节: v3 §3.2 (mitigated→inverted)、§3.4 (body close through)

#### 决策 19:跨项目容灾机制(2026-04-25)

**触发**:Patrick 要求 "mem / session / handoff 合理运作 + 断电机器坏死都能原地拉起 + 目录下所有项目统一"。

**落地**:
- `/home/patrick/InnerCircleTrader/HANDOFF/` 跨项目索引 + 脚本
- `HANDOFF.md` per-project(ict-trading-system、ict_system_knowledge、docs 各一份)
- `snapshot.sh <project>` — dump git + HANDOFF.md 到 `HANDOFF/<project>/snapshot_<ts>.md`
- `nightly_backup.sh` — 三个项目 + `~/.claude-to-im` → `/mnt/c/Users/Patrick/Desktop/ICT_Backup/` tarball,retain 最近 10
- OS crontab:`17 3 * * * nightly_backup.sh`(不依赖 Claude session,不会忘)
- Claude session cron 22c59b18:每小时 :07 observer check + brief(session-local,重启时按 HANDOFF.md 重建)

**恢复级别**:
- L1 Claude session 挂:重读 CLAUDE.md → SOUL → Memory → HANDOFF.md,`git status` 接续
- L2 WSL 重启:同 L1,WSL 文件系统存活
- L3 主机宕机:Windows NTFS `ICT_Backup/` 里最近 10 份 tarball 可还原
- L4 硬盘死:Patrick 责任(远程 git / 外置盘;项目范围外)

**作用域**:这个模式适用所有 `~/InnerCircleTrader/` 下的项目。新项目加入时走 `snapshot.sh --init` 流程生成模板 HANDOFF.md(工具待建)。

#### 决策 20:沟通通道迁移到 `E:\ICT Trading Workshop\` + Patrick 8 项 review 反馈摘要(2026-04-25 12:17)

**触发**:Patrick 完成 review,反馈文件直接放在 `E:\ICT Trading Workshop\`,并指示"后续异步沟通工作目录就在这个路径"。

**通道变更**:
- 旧:`C:\Users\Patrick\Desktop\ICT_Reviews\`(保留作历史)
- 新:**`E:\ICT Trading Workshop\`** = WSL `/mnt/e/ICT Trading Workshop/`
- `scripts/send_for_review.py` `_REVIEW_DIR` 已改 → commit 见 git history

**Patrick 8 项 review 反馈(决策摘要)**:
| # | 决策 | 当前重点? |
|---|---|---|
| 1 | TV 账号拆分 | **不做**(walkaround 不恋战) |
| 2 | FVG close-through 规则 | **维持现状 + 跑 Pine benchmark 看对齐度**(选项 b) |
| 3 | Live 误切 4-mode | **不是重点,推 Phase 13** |
| 4 | Internal Broker 独立撮合 + Shadow Run | **跳过 / 默认采纳** |
| 5 | **Daily Bias 80%+ 硬闸**(原 55% 太低) | ★ **后续重点** — 加强 Weekly Profile + Daily Candle Theory 学习推理 |
| 6 | 手动 FVG 样本补录 | **不做**,用 twingall 指标对比代替 |
| 7 | Live 爬坡 / prop firm mirror | **备忘,Phase 11/13 ADR** |
| 8 | weekly/trailing DD | 按建议,Phase 10 落地 |

**新方向性 signal(决策 5 衍生)**:
- Phase 6/7 之间需要 **专项知识沉淀**:Weekly Profile 12 分支 + Daily Candle Theory
- Phase 7 Bias LLM prompt 必须 embed 这两块方法论
- Phase 7 DoD 硬闸 = Daily Bias 方向正确率 ≥ **80%**(不是 55%)
- 这个目标决定 Phase 7 投入强度 — 不是简单 prompt tuning,是知识 base 重建

**Phase 2 PILOT 当前唯一主线**:
- 跑 Pine benchmark(twingall),取 alignment_pct
- ≥ 70% → PILOT 通过该硬闸,close-through 规则定稿,81/83% 反转率视为"detector 比 twingall 严格"的合理体现
- < 70% → 看 mismatch 模式决定调哪条规则

**ADR-011 step 2 重新设计**:
- 原 step 2 依赖 Patrick 手动 FVG 样本(N=30)— Patrick 拒绝补录
- 改为:**基于 Pine benchmark mismatch 模式分析**,从代码 vs twingall 差异中提取过滤规则
- conditional 由 "Patrick 样本 ≥ N" 改为 "Pine benchmark 完成 + mismatch 模式可分类"

**详细 response 落地**:`docs/PATRICK_REVIEW_RESPONSE_2026-04-25.md`(已 send 到新沟通目录)。

---

#### 决策 21:FVG 识别铁则 — 纯几何 + session-break,质量另算(2026-04-25 19:00,Patrick 锁定)

**触发**:Pine benchmark 跑出 83.8% alignment 后,Patrick 让我逐个 review 18 missed + 2 extra。第一个 missed (M1) 我追溯发现是被自己加的 `min_body_ratio=0.5` 过滤掉的 — 中间 K 长上影 bull bar (body 19.75 / range 51.25, ratio 0.385)。Patrick 追问"这 doji 过滤逻辑来源依据是什么",我承认 0.5 阈值是自己拍的,**ICT 教学没有这条**。

**Patrick 锁定原则**(本决策为铁则,违反必须先升 design doc + 找 Patrick):

> FVG 的"识别"= 纯三 K 几何 + session-break (NWOG/NDOG/周末) 排除。
> 任何"K 线形态质量"判断 (doji / 影线 / displacement / 位置) 都不能当 emit 条件,
> 它们是 quality flag (strength / has_displacement / htf_aligned / in_killzone),
> 由下游 Phase 5/6/7 SOP / Confluence / Bias 引擎按需过滤。
> NWOG/NDOG/周末 gap 仍然保留过滤(几何上的"假缺口")。

**为什么这是铁则**(锁的是设计原则,不是某个数字):
1. ICT 教学反复说"FVG = 三根 K 线缺口", displacement / killzone 是入场环境而非结构定义
2. Pine 社区指标 (twingall) **不带任何形态过滤** — 我们要拿它当 benchmark, 必须对齐
3. 入场过滤是 Phase 5/6/7 责任, detector 不该越俎代庖 (单一职责)
4. 把"质量"塞进识别会导致**找不到为什么没识别**(M1 case 教训:0.5 无 ICT 依据,无法追溯)

**落地动作**(本决策当下完成):
- `src/ict_trader/pda_engine/fvg.py` 删除 `min_body_ratio` + doji 分支
- `knowledge/concepts/pda/fair_value_gap.yaml` v1.0 → v1.1, 移除 `min_body_ratio` + `displacement_required` 参数, 加分离原则注释
- `docs/design/fvg_detector.md` v3 → v4, 新增 §3.7 "识别 vs 质量分离原则" + §15 Pine 对照矩阵
- `docs/L2_TO_L3_METHODOLOGY.md` 表格 / case 改写
- `tests/unit/pda/test_fvg.py` doji-filter 用例 → doji-emit 用例(30 单测全绿)
- `scripts/diff_report.py` + `scripts/visualize_diffs.py` 移除 doji 诊断分支

**验证(本决策当下完成)**:
- pytest 30/30 PDA 单测绿
- Pine benchmark 重跑:**alignment 83.8% → 92.75%** (+8.9pp), missed 11→3, extras 2 (无变化)
- 剩余 3 missed 经判断都是 Pine CE-mitigation 删除而我用 state 保留的 (口径差异,不是 bug)
- 硬闸 70% PASS, margin 22.75pp

**为什么留作 Decision 21 而不是 ADR**:
- 这是产品 / 设计原则锁定,不是架构决策(没改部署形态 / 没改对外契约)
- 后续 OB / Breaker / Unicorn 等 detector 也都按此原则:**识别 = 纯几何 + session, 质量 = flag**
- 凡是看到 detector 里有"K 线形态过滤" / "displacement 必需" / "在 killzone 才识别"的代码,直接按本决策回退

**附**:M1 case 详细推导和 ratio 0.5 无依据的发现过程留在本次会话日志,如需复盘 grep "M1 case" / "doji_filter" 即可。

**纠偏延伸 (2026-04-25 19:30 同次对话)** — Patrick 指出 NWOG/NDOG 与 FVG 是不同 PDA, 我之前在注释/对话中说"过滤 NWOG/NDOG"是话术混淆, 已修正:

| | FVG | NWOG / NDOG |
|---|---|---|
| 类别 | imbalance PDA(Phase 2) | gap-based PDA(Phase 5) |
| 几何 | 三 K 线之间的空缺 | 两 bar (收 / 开) 间的开盘价差 |
| 成因 | 盘中 displacement 留下的失衡 | session 切换 / 结算 留下的开盘 gap |
| 锚点 | 任意三连续 K 线 | NWOG: Fri 16:59 → Sun 18:00;NDOG: 17:00 → 18:00 ET |
| 生命周期 | 直至 mitigated/inverted | NWOG ≈ 5 周;NDOG ≈ 5 天 |
| 知识档 | `concepts/pda/fair_value_gap.yaml` | `concepts/time/nwog.yaml` + `ndog.yaml` |

**FVG detector 的 session-break 排除不是"过滤 NWOG/NDOG"**, 而是"判定该几何空缺不属 FVG 范畴, 让出给 Phase 5 NWOG/NDOG detector 识别". 跨 session 的几何空缺**不会丢失**, 它们由 Phase 5 单独识别.

修正点(本次同步落地):
- `src/ict_trader/pda_engine/fvg.py` 模块 docstring + `_try_form` + `_crosses_session_break` 注释全部改述
- `docs/design/fvg_detector.md` v4 §3.1 加概念分层表格 + §15 矩阵注解
- `knowledge/concepts/pda/fair_value_gap.yaml` v1.1 notes 加"FVG vs NWOG/NDOG 概念分层"段
- `scripts/diff_report.py` 报告底部说明改述
- 跨会话 memory `feedback_fvg_identification_vs_quality.md` 同步增补

**永久原则**:写 detector 注释 / 文档 / 对话时, **不能说"过滤 NWOG/NDOG"**. 正确话术 = "排除跨 session-break 形成的几何空缺"或"该 gap 不属 FVG 范畴, 由 NWOG/NDOG detector 识别". 这是术语精度,不是字眼游戏 — 错的话术会让 Phase 5 工作时混淆边界.

---

#### 决策 22:Phase 2 PILOT 收口 + Phase 3 启动(2026-04-25 20:30,Patrick 拍板)

**触发**:Phase 2 PILOT 三个硬 gate 全过(30/30 单测 + Pine 92.75% + L4 schema bridge 7/7),Patrick 指令"主线走 1, 现在开始" — 即 Phase 2 收口 + 启动 Phase 3。

**Phase 2 PILOT 收口结论**:
- **方法论验证**:L2→L3 翻译流程 + Pine 基准对齐 + memory 决策回环 work,**Phase 3 沿用**
- **核心代码资产**:`pda_engine/` 模块 (FVG / IFVG / models / state_machine + base.py Protocol) — Phase 3 的 PDA 都按这个模板复用
- **核心工具资产**:Pine benchmark + diff scripts + L4 demo + Plotly viz — Phase 3 的每个 PDA 都跑同一套
- **永久原则**:Decision #21(识别/质量分离铁则)推广到 Phase 3 所有 PDA — 任何"K 线形态过滤" / "displacement 必需" / "killzone 才识别"代码必须先升 design doc + memory 决策 + Patrick 签字
- **遗留不阻塞项**:
  - MNQ vs Pine 1.25 tick OHLCV 漂移(数据源差,detector 层无解)
  - 5m+ TF inversion rate ~80%(规则属性,不是 bug;Phase 5/6/7 下游消费时用 quality flag 过滤)
  - Patrick 视觉 sanity check 6 TF HTML(软 gate,Patrick 后续看,有问题再回头)

**Phase 3 启动范围**(参考 IMPLEMENTATION_PLAN v1.4 Part 4.3 阶段 3):
1. **Internal Paper Broker**(纯代码撮合,新 `adapters/broker/internal_paper.py`,补 ADR-005)
2. **5 个 PDA detectors**(每个走完整 design doc + 30+ tests + Pine sanity):
   - Order Block (`order_block.yaml` → `order_block.py`)
   - Breaker Block (`breaker_block.yaml` → `breaker.py`)
   - Propulsion Block (`propulsion_block.yaml` → `propulsion_block.py`,mean_threshold 已锁 0.5)
   - Unicorn Model (`unicorn_model.yaml` → `unicorn.py`,复合 = Breaker + FVG)
   - OTE Zone (`ote_zone.yaml` → `ote_zone.py`)

**Phase 3 工作纪律**:
- 每个 PDA `/plan-eng-review` → design doc → 实现 + 测试 → Pine 基准 → `/review`
- 每个 detector 必检:**不许在 emit 条件里加形态/位移/位置过滤**(违反 Decision #21 直接退回)
- 性能目标:6 个 PDA 并行检测 < 50ms
- 实现顺序按 IMPLEMENTATION_PLAN 列出顺序(OB 先,Unicorn 最后 — 因为它依赖 Breaker)

**Phase 3 同时进行的并行轨**:
- **Daily Bias 80%+ 知识沉淀**(子任务后台,Patrick review #5 ★)— Weekly Profile 12 分支 + Daily Candle Theory yaml 建档,为 Phase 7 提前沉淀知识 base
- **Phase 11/13 准备**(待定):Daily Bias 80% 硬闸推动 Weekly Profile 知识 base 完成度,后续 Phase 7 投入强度依此调整

**配套文档落地**(本决策当下完成):
- `docs/IMPLEMENTATION_PLAN.md` v1.3 → v1.4(Phase 2 全 [x],版本历史尾追加 v1.4 摘要)
- `docs/CHANGELOG.md` 加 [v1.4] - 2026-04-25 段
- `knowledge/conflicts.md` #029 lock + #031 + #032 新增
- `HANDOFF.md` 已在前 commit 更新到 Phase 3 状态

**违反此决策的回退路径**:如果 Phase 3 第一个 PDA(Order Block)Pine alignment < 70% 或 design doc 写不顺,**停下回 Phase 2 复盘**(可能 Decision #21 铁则需要细化分类,比如 OB 的"K 线形态条件"是不是真识别条件而不是质量)。这种情况下不回退到 doji filter,但可能要扩展 Decision #21 的"识别 vs 质量"分类标准。

---

#### 决策 23:OB 三部分定义 + Displacement 纯几何判据(2026-04-26,Patrick 直接定义)

**触发**:Phase 3 OB 可翻译性诊断阶段, Patrick 让我先讲清"OB 是什么", 然后追问 displacement 的判断标准。我列出 yaml 现有 6 个参数 + ICT 原话定性, Patrick 当场给出他的版本, 比 yaml 现版**更 ICT-canonical**。

**Patrick OB 三部分定义**:

```
OB 形成 = (1) [reversal_ob 必需] Liquidity sweep 前置
        + (2) 反向 K cluster (1-N 根连续同色 close, 方向与后续 displacement 反向)
        + (3) Displacement: displacement_bar.close 穿过 cluster 最后一根 K 的 open
              - bullish OB: displacement.close > cluster_last_K.open
              - bearish OB: displacement.close < cluster_last_K.open
```

**关键创新 — Displacement 判据**:
- 纯几何 close-through-anchor-open, **完全无主观参数**(无 ATR 倍数 / 无 body 比率 / 无 size 下限)
- 与 Decision #21 铁则完美契合(识别 = 纯几何)
- 与 ICT m02 "body close through" 的核心强调具体化对齐
- 覆盖 yaml `displacement.yaml` 原 6 参数, 全部 deprecated

**Decision #21 铁则的合理扩展**:
- FVG 的 displacement = quality flag(几何缺口本身就成立, displacement 只决定质量)
- OB 的 displacement = **识别条件**(没 displacement 就不是 OB, 因为机构脚印物理上不存在)
- 这不是违反 Decision #21, 是**精确化**:当某属性是概念定义本身的一部分(不是质量加成)时, 它属于识别条件

**ABC 三个细节决策**(Patrick 同意我倾向):
- A: Cluster anchor = **last_K.open**(cluster 最后一根的 open)
- B: 是否加 displacement size 下限 = **不加**(沿用 Decision #21, size 走 quality flag)
- C: Sweep 处理 = **(Y) variant 区分** — `reversal_ob`(sweep 必需)vs `continuation_ob`(无 sweep)

**工程影响 — Displacement detector 不再独立**:
- 原 Phase 4 计划:`DisplacementDetector` 类 (ATR 状态 + 多参数)
- 现简化:**1 个共享 utility 函数** `pda_engine/_geometry.py::crosses_candle_open()`
- 各 detector(OB / MSS / CISD)内联调用, 各自 context 决定 anchor
- Phase 3 OB 工作量从 4-5 天降到 ~5 天(displacement 省 1 天 + sweep 简化版 +0.5 天)
- FVG 现有 `_displacement_flag` (range×ATR) 保留为 quality flag, 不切此判据(quality 简化版无害)

**落地**(本决策当下完成):
- `knowledge/conflicts.md` #019 + #022 全部 lock
- `knowledge/concepts/pda/order_block.yaml` v1.0 → v1.1
  * formation_conditions 重写为三部分纯几何
  * variants 加 `reversal_ob` / `continuation_ob` formation_type
  * parameters 删 displacement_atr_multiple / require_fvg_follow / validation_mode 三选项
- `knowledge/concepts/structure/displacement.yaml` v1.0 → v1.1
  * formation_conditions 改纯几何 close-through-anchor
  * 6 个 ATR 参数全部 deprecated
  * 加 `implementation_strategy` 段说明"不抽独立 detector 类"
- `docs/design/order_block_diagnosis.md` v1 → v2
  * Status 改 LOCKED, 全部 6 决策表填值
  * 末尾加 v2 锁定后定义 + 更新工作量估计 5 天

**Phase 3 启动可以走**:OB design doc → LuxAlgo Pine fork → 实现 → benchmark → L4 demo,整体 ~5 天。

**未来扩展点**(Phase 4+ 可能要回头):
- Phase 4 MSS detector 用 displacement: anchor 改为"swing 高/低被破时的对应 K"(`anchor_context = mss_break_K`)
- Phase 4 CISD detector: anchor = "最后一根反向 delivery K"(`anchor_context = cisd_last_delivery_K`)
- Phase 4 sweep detector 上线后, 切回 OB `reversal_ob` 用真版而非简化版

**工程实施修正(Patrick 2026-04-26 复议, 同日)**:

我之前给的 "Displacement 不抽 detector,改 utility 函数" 是**错的**,Patrick 当场指出:"Displacement 后续 entry model 需要这个判断"。我反思:**判据简化 ≠ 概念简化**。Displacement 仍然是有时序、有历史、有事件语义的概念,Phase 6 Entry Model (Unicorn / 2022 / OTE) 需要历史查询 + 事件订阅接口,这是 detector 级别的逻辑,utility 函数不够。

**修正后的实施路径**:

- **Displacement 抽出独立 detector**(`pda_engine/displacement.py`),Phase 3 实施(不延后到 Phase 4)
- **接口设计 (II) anchor-parametrized**:`find_after(start_ts, anchor_resolver, direction) -> Displacement | None`,anchor_resolver 由调用方传入
- 内部仍可用 `pda_engine/_geometry.py::crosses_candle_open()` utility,但 detector 包装成事件 + state machine + 历史查询接口
- Pydantic `Displacement` 模型 + `DisplacementState` 枚举(detected / validated / faded)
- `find_validated(window)` 接口供 Phase 6 Entry Model 历史查询
- Phase 5 SOP 可订阅 `DISPLACEMENT_DETECTED` 事件

**复议后 Phase 3 工作量**:5 天 → **6 天**(Displacement detector +1 天)

**复议后 yaml/conflicts 状态**:
- `displacement.yaml` v1.1 → v1.2 (撤回 "不抽 detector" 段, 加 (II) 接口规范)
- `conflicts.md` #022 lock 内容更新, 反映 detector 化决定
- `docs/design/order_block_diagnosis.md` v2 → v3 (Q2 答案修正, 工作量重估)

**永久教训**:**判定独立 detector 的标准不只是"判据复杂度"**,更要看:
1. 下游是否需要历史查询 / 事件流(Phase 6 Entry Model 是典型)
2. 是否有 state machine(detected/validated/faded 不是布尔判定)
3. 是否进入事件化 SOP(Phase 5 Confluence)
4. 接口契约对下游的价值(detector 提供 query + emit, utility 只能内联调用)

下次类似情况,先问 "下游怎么消费",再决定是 utility 还是 detector。

---

#### 决策 24:Phase 3.OB 第一 PDA 完成 + Pine benchmark 路径调整(2026-04-26 Day 5-6 收口)

**触发**:Phase 3 Day 1-6 自主运行完成,OB detector + Displacement detector 实现 + 79 单测全过 + L4 schema bridge 4/4 eligible OB → valid Order。Day 5 跑 Pine benchmark 时发现 LuxAlgo SMC 口径与 Decision #23 ICT-canonical OB 不匹配,需调整 Phase 3 PILOT gate 路径。

**Phase 3.OB 实施时间线**:
- Day 1 (2026-04-26 上午):Displacement + OB design doc v1 完成 (commit `377650f`)
- Day 2 (同日):Displacement detector 实现 + 19 单测 (commit `f248c38`)
  - `pda_engine/_geometry.py`:`crosses_candle_open()` 共享 utility
  - `pda_engine/displacement.py`:Displacement Pydantic + 状态机 + (II) anchor-parametrized 接口
- Day 3-4 (同日):OrderBlock detector 实现 + 30 单测 (commit `bcae61b`)
  - `pda_engine/models.py`:OrderBlock + OBState + OBFormationType
  - `pda_engine/order_block.py`:detector 组合 DisplacementDetector + cluster walk-back + 简化 sweep
  - 全 PDA suite 79/79 绿(FVG/IFVG 30 + Displacement 19 + OB 30)
- Day 5 (同日下午):Pine benchmark 阻塞发现 — LuxAlgo SMC 口径不匹配
- Day 5-6 (同日):L4 demo + Phase 3.OB 收口

**Pine benchmark 路径调整**(本决策的核心调整):

LuxAlgo SMC 在 MNQ1! 5m × 300 bars 输出 5 个 zones(size 8-50 点),口径是 **swing-based supply/demand zone**;我的 OB detector 按 Decision #23 是 **candle-based cluster + displacement** 三部分定义,size 通常 1-3 点,emit 74 个。**0/5 匹配,best error 3-18 点**。

**结论**:LuxAlgo SMC 不是 ICT-canonical candle-OB 的正确 benchmark。Phase 3 OB **没有像 Phase 2 twingall 那样的"对的"社区指标**作 benchmark。

**调整方案**(本决策落地):
- Phase 3.OB **跳过 Pine benchmark 70% 硬闸**(design doc §6.3 已留 fallback)
- 替换 gate:**L4 demo schema bridge** + **Patrick 视觉 sanity check**
- 这与 Phase 2 PILOT 的"Pine 92.75% + L4 7/7"双闸不同,Phase 3 是"L4 4/4 + 视觉"双闸
- 不损失方法论严谨性 — Phase 3 PILOT 验证的是 Decision #21 推广性,不是绝对 alignment 数字

**Phase 3.OB 通过判据**(本决策锁定):
- ✅ 30/30 OB 单测 + 19/19 Displacement 单测 + 79/79 PDA suite 全绿
- ✅ L4 demo schema bridge 4/4 eligible OB → valid Order(commit Day 6)
- ⏳ Patrick 视觉 sanity check(等 Patrick 看 OB L4 demo 输出 + 6 TF HTML)
- ❌ ~~Pine benchmark ≥ 70%~~ → 改为软门槛(发现 LuxAlgo 不对应)

**L4 demo 关键数字**(MNQ1! 5m × 300 bars):
- 74 OB total (39 bullish / 35 bearish)
- 状态分布:3 active / 1 tested / 31 validated / 19 mitigated / 20 broken
- **validated rate 41.9%**(健康,对比 FVG inversion rate 78.8%)
- 89% reversal_ob / 11% continuation_ob(符合 ICT 教学:多数 OB 在扫流后形成)
- schema bridge 4/4 eligible → valid Order

**Decision #21 推广性验证 ✅**:
- OB detector 严守"识别 = 纯几何 / 状态条件,质量 = flag":
  - 识别条件:cluster + close-through anchor + (variant) sweep
  - 质量 flag:displacement_size_atr_multiple / sweep_strength / displacement_left_fvg / htf_aligned / at_htf_pda / in_killzone
- 没在 emit 条件里加任何形态/位置/killzone 过滤
- Decision #21 铁则在 Phase 3 第一个 PDA 上 **work**

**未来扩展**(Phase 3 后续 PDA + Phase 4):
- Phase 3 后续:Breaker / Propulsion / Unicorn / OTE 沿用 OB 模板(包括跳 Pine benchmark 硬闸方案)
- Phase 4 LiquiditySweepDetector 上线 → 切换 OB 的 sweep 检测从简化版(3-bar pivot + lookback)到真版
- Phase 4 MSS / CISD detector 用 DisplacementDetector(II 接口),anchor 改 swing_break_K / last_delivery_K

**配套文档落地**(本决策当下):
- Day 1-6 commits:`377650f` (design docs) → `f248c38` (Displacement) → `bcae61b` (OB) → 本 commit (L4 demo + 决策 24)
- IMPLEMENTATION_PLAN Phase 3 任务表 OB / Displacement 标 [x]
- HANDOFF.md 更新 Phase 3.OB 完成状态 → next: Breaker
- /mnt/e/ICT Trading Workshop/luxalgo_smc_fork_TODO.md 更新:跳 Pine benchmark 路径

**Phase 3.OB 后续判断点**(等 Patrick):
- 视觉 sanity 通过 → 进 Phase 3.Breaker(下一个 PDA)
- 视觉 sanity 发现误识别 → 回头修 detector,可能涉及 cluster 算法或 sweep 简化版调整
- LuxAlgo 路径备用:若发现确实需要 Pine 基准,可考虑**自做 ICT-canonical OB Pine 指标**(违反 ADR-004 "TV 非生产路径",需 Patrick 单独决策)

---

#### 决策 25:OB v2 整改 — reversal/continuation 分类延后 + state machine 简化(2026-04-27,Patrick OB 整体 review 后下发)

**触发**:Patrick 完成 OB 整体 review(对照 yaml + design doc 抓 ICT canonical 翻译马脚),在 `E:\ICT Trading Workshop\OB_Remediation_Prompt.md` 下发 5 处问题(1 CRITICAL Patrick 选项 A 锁定 + 1 CRITICAL + 3 WARNING + 1 架构补充)。

**核心修订 #019 → #019-r1**:
- 原 #019(2026-04-26 lock):reversal_ob 必需 sweep 前置,continuation_ob 不必需(用 sweep 区分)
- 修订 #019-r1(2026-04-27 lock):Phase 3 OB detector **不分类**(formation_type=UNCLASSIFIED),Phase 4 MSS detector 上线后按 displacement 方向 vs LTF 趋势(MSS vs BOS)回填
- 修订理由:ICT 原义 reversal vs continuation = displacement 是否伴随 MSS,不是 sweep 有无;continuation OB 经常带 minor sweep,reversal OB 也可能不带;用 sweep 区分会系统性误分类,传导到 Phase 6 Entry 策略偏移

**5 处整改逐项**:

1. **reversal/continuation 分类延后**(整改 1,与 #019-r1 同决策):
   - `OBFormationType` 加 `UNCLASSIFIED` 作 Phase 3 默认
   - design §2 / §3.1 / §3.3 / §3.7(新增 Phase 4 回填路径)/ §8 / §10 D7 / §11.2 / §13(视觉 sanity 标准更新)
   - yaml v1.1 → v1.2:variants `requires_sweep:false` 两边都改,sweep 从 `variant_required` 移到 `quality_modifiers`,notes 加"Phase 3 不分类"段
   - Phase 6 Entry 在 Phase 4 完成前禁用 formation_type 差异化策略

2. **`_find_cluster` truncation 标记**(整改 2 CRITICAL):
   - 返回 `ClusterResult` NamedTuple,新增 `truncated_at_data_start: bool`(loop 走到 `j=0` 仍未自然 break)
   - emit 时写入 OrderBlock 同名 quality flag
   - 新增 T31 单测

3. **删除 MITIGATED 状态**(整改 3 WARNING):
   - 原判据 "bar.low ≤ OB.low → MITIGATED" 把 stop hunt 误标(bar 穿底但 close 反弹回 OB 内是 ICT 视角的 stop hunt,应保留 TESTED 而非"OB 完全消化")
   - 真正消化判定移到 Phase 5/6,用 `state==TESTED + age` 判断("老 OB 未 VALIDATED 也未 BROKEN" = 已消化)
   - OBState 4 个状态:ACTIVE / TESTED / VALIDATED / BROKEN
   - 新增 quality flag `had_stop_hunt_through_ob`(穿底但 close 收回的场景)
   - 新增 T20b(stop hunt 子 case),删除 T21(原 ACTIVE→MITIGATED)

4. **sweep_strength → swept_liquidity_before bool**(整改 4 WARNING):
   - 原 `sweep_strength = abs(swept_swing - cluster_first.high)` 衡量 swing 到 cluster 顶部距离,与穿透深度无关 — Phase 3 不需要"强度"分级
   - 改为 `swept_liquidity_before: bool` quality flag
   - `sweep_ts` / `sweep_swing_price` 保留(Phase 5/6 confluence 用),Pydantic `model_validator` 强制三者语义一致
   - 新增 T32 验证 validator

5. **架构级 Quality flag 填充时序 convention**(整改 5 架构):
   - design §3.8 新增章,推广至所有 PDA detector(Breaker / Propulsion / Unicorn / OTE)
   - **消费方约定**:`None == 未知`(尚未由对应 phase 回填),不当 False;显式 `is True` / `is False` 不用 truthy
   - 回填范围:仅 `state in {ACTIVE, TESTED}` 的 OB(终态不回填,因不影响后续决策)
   - 回填责任表:formation_type→Phase 4 MSS / htf_aligned→Phase 7 Bias / at_htf_pda→Phase 5 Confluence / in_killzone→Phase 5 时间引擎

**测试矩阵**:30 → **32**(+T31 +T32 +T20b -T21,T20 修)

**配套文档落地**(本决策当下完成):
- `docs/design/order_block.md` v1 → v2
- `knowledge/concepts/pda/order_block.yaml` v1.1 → v1.2
- `knowledge/conflicts.md` 追加 **#019-r1** lock 条目
- review 通道副本:`/mnt/e/ICT Trading Workshop/{order_block_design.md, order_block.yaml, conflicts.md, OB_Remediation_v2_Checklist.md}`

**⚠️ 本决策的最大遗留 — 实施代码漂移**:

`OB_Remediation_Prompt.md` 假设的工作流前提是"整改完成前不开始任何代码实现",但 Phase 3.OB Day 1-6 已经全部 commit(`f248c38` Displacement / `bcae61b` OrderBlock / `50ce720` L4 demo / `bd9927b` viz)。**v2 spec 与实施代码出现漂移**:

| 文件 | 漂移 |
|---|---|
| `pda_engine/models.py` | OBFormationType 缺 UNCLASSIFIED;OBState 含 MITIGATED;字段是 `sweep_strength: Decimal` 不是 `swept_liquidity_before: bool`;缺 truncated/stop_hunt flag;无 model_validator |
| `pda_engine/order_block.py` | `_find_cluster` 不返 truncated;state machine 含 MITIGATED 转换;`formation_type` 由 sweep 决定 |
| `tests/unit/pda/test_order_block.py` | 30 测试基于 v1(含 T21 MITIGATED);需 +T31 +T32 +T20b -T21 |
| `tools/visualize_ob.py` + `data/viz_ob/...html` + `/mnt/e/...ob_review_*.md` | v1 输出 89% reversal / 11% continuation;v2 下应全 UNCLASSIFIED — 视觉 sanity 数字需重跑 |

**Patrick 待决处理路径**(写在 `OB_Remediation_v2_Checklist.md`):
- (A) doc-only:本次锁文档/yaml,代码层 follow-up 单开 Day 7+
- (B) doc + code 一并改:本次扩展到代码层
- (C) 先用现 v1 视觉 sanity 验"几何识别对错"(整改 1-5 都不动几何识别本身)→ 通过后再切代码到 v2

倾向 **(C → A)**:Patrick 先用现 v1 输出验 OB 几何识别对错(整改 1-5 不动几何 emit 条件,只动 quality flag / state 语义 / 分类延后),通过后单开 Day 7 切代码 + 重跑测试 + 重出 L4/视觉 sanity。

**永久教训**(自己用):

1. **文档/Spec 与 implementation 在 active 项目中永远会漂移** — prompt 里"整改完成前不开始代码实现"的工作流假设只适用于 doc-first 启动阶段;ongoing 项目要假设任何 doc 整改一定带代码 follow-up,要在 prompt 里就把代码层路径写明
2. **ICT canonical 概念分类不能用便利代理替代,即使看起来等价** — reversal vs continuation = MSS vs BOS,不是 sweep 有无;前者是结构语义,后者是观察现象。便利代理在表层数据上看起来 work,在边缘 case 系统性翻车
3. **架构级 convention 要在第一个 detector 立规矩** — `None == 未知` 不当 False / 显式 `is True` 不用 truthy / 回填责任划分到 Phase。OB 是 Phase 3 第一个 PDA(Phase 2 FVG 是 PILOT),适合立 convention 推广至 Breaker/Propulsion/Unicorn/OTE
4. **状态机的"完全填充" / "再平衡"概念要小心 stop hunt 误判** — wick 触反向边 ≠ 实体收盘穿越 ≠ "OB 已消化";简化的 `bar.low ≤ OB.low → MITIGATED` 把 stop hunt 当消化,直接破坏下游 Entry 策略

**Phase 3 后续启动前置条件**:Patrick 选定路径 A/B/C + final review v2 doc/yaml/conflicts.md/checklist。Phase 3.Breaker 开工等这两条都过。

**注(2026-04-28 Decision #26 之后)**:Decision #25 的 OB v2 整改产物(schema / 状态机 / quality flag / validator / 测试套)**作为设计资产保留**,但 detector 内部判据将在 Sprint 1 通过 Pine→Python 翻译 redo(v3)。本 v2 整改成果不浪费 — schema 是真正有价值的部分,detector internal 是 commodity。

---

#### 决策 26:战略 pivot — Pine→Python 翻译路径全栈替代 from-scratch(2026-04-28,Patrick 拒绝沉没成本)

**触发**:Patrick 在完成 OB v2 整改全栈 propagation 后,做战略层 review 时识别出 from-scratch detector 路径与 Pine benchmark 体系存在战略级悖论。**这是项目级最重大的方向调整**。

**驱动悖论**:
- Phase 2 用 twingall(Pine 社区指标)作 benchmark + 92.75% 通过 → 项目已默认 Pine 是 ground truth
- Phase 3.OB 因 LuxAlgo SMC 口径不匹配 → Decision #24 跳 Pine benchmark 硬闸 → 产出"既不对齐 Pine 也无 canonical 验证手段"的 detector
- Phase 3.OB v2 整改是错路径上的精装修(Decision #25 6 commit / 6 件套整改),**根因没解决**
- 时间账(全栈 redo):Phase 2/3 redo ~3-4 天 + Phase 3 后续 + Phase 4 ~10 天 = **~2 周** 完成全部 detector 体系
- 真差异化在 Phase 5/6/7(Confluence + Entry Models + Daily Bias LLM),不是 detector 几何精度

**核心决策**:**所有 detector(包括已完成的 FVG / IFVG / Displacement / OrderBlock)** 切换为 Pine 社区指标翻译 + adapter 包装 + 视觉 sanity 流程。**不再保留 from-scratch detector**(避免双轨维护成本)。Patrick 明确"不接受沉没成本",历史从 scratch 写的 detector 内部判据全部 redo。

**保留资产**(有真实价值,不浪费):
- **Pydantic schema**:OrderBlock / FVG / IFVG / Displacement / OBState / OBFormationType / state machine / quality flags / model_validator / None convention(Decision #25 整改产物)
- **测试 suite**:62 个单测(Phase 2 30 + Phase 3.OB v2 32)作 black-box behavioral specs,Pine 版重建后大部分应继续 pass
- **知识库 yaml**:概念定义 + ICT canonical reference 不变;`implementation_strategy` 段加 `pine_to_python` 注
- **L4 schema bridge**:`tools/ob_l4_demo.py` `_build_order_from_ob` 等映射逻辑保留

**重做范围**(detector 内部判据,Sprint 1 完成):
- `pda_engine/fvg.py` v3 — Pine twingall(workshop 已有 pinescript)→ Python
- `pda_engine/ifvg.py` v3 — Pine FVG inversion 派生
- `pda_engine/order_block.py` v3 — 待 Patrick 在 TV 选 ICT-canonical 较近的 Pine fork
- `pda_engine/displacement.py` v3 — 可能 absorb 进 OB / MSS 的 Pine 内部判据,或独立 Pine

**Sub-decisions 全景**(详见 `/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`):
- **#26.A** Phase 2 (FVG / IFVG) 全栈 redo via Pine→Python(~1 天)
- **#26.B** Phase 3.OB + Displacement 全栈 redo(~3 天,需 Patrick 协助挑 OB Pine 候选)
- **#26.C** Phase 3 后续 4 个(Breaker / Propulsion / Unicorn / OTE)走 Pine→Python(~5 天)
- **#26.D** Phase 4 全部 5 个(MSS / CISD / Sweep / DealingRange / PremiumDiscount)走 Pine→Python(~7 天)
- **#26.E** Phase 5/6/7 主线加速 + 与 detector 翻译并行(Phase 7 LLM Daily Bias **Sprint 1 立即启动**,与 Phase 2/3 redo 并行)
- **#26.F** Pine→Python translation methodology 锁定(详见 `docs/PINE_TO_PYTHON_METHODOLOGY.md`)
- **#26.G** Decision #21/#23/#25 锁定原则在 Pine 翻译版仍 100% 适用
- **#26.H** ICT canon primacy(`feedback_ict_canon_primacy.md`)仍是最高约束;Pine 偏离 ICT canon 时以 canon 为准 + adapter 层修正

**Sprint 时间表**(原 baseline v1.4 vs pivot 后 v1.5):

| 路径 | Phase 5 启动 | Phase 7 启动 | Paper Trading | 节省 |
|---|---|---|---|---|
| 原 v1.4 | +6 周 | +9 周 | +14 周 | — |
| pivot v1.5 | +3-4 周 | **即时(Sprint 1)** | +9-10 周 | 4-5 周 |

**关键节奏**:Phase 7 LLM Daily Bias 本周 Sprint 1 即启动(独立于 detector 进度),与 Phase 2/3 redo 并行。这是真差异化层最早触水的关键。

**配套文档落地**(本决策当下完成):
- 主文档:`/mnt/e/ICT Trading Workshop/Decision_26_Strategic_Pivot_Master.md`
- ADR:`docs/ADR/005-pine-to-python-translation-policy.md`
- baseline:`docs/IMPLEMENTATION_PLAN.md` v1.4 → v1.5(Phase 2-3-4-5-6-7 重排)
- methodology:`docs/PINE_TO_PYTHON_METHODOLOGY.md` + `docs/PINE_INDICATOR_INVENTORY.md`(NEW)
- conflicts.md:#033 战略 pivot lock + #034 OB Pine 候选风险
- 跨会话 memory:`project_strategic_pivot_pine_to_python.md` + `feedback_strategic_review_periodic.md`(新)
- 全 detector 知识 yaml `implementation_strategy` 段
- 全 detector 设计 doc closing note + 代码 module docstring 更新

**与既有 Decision 的关系矩阵**:
- #21(识别=几何/质量=flag)— 不变,Pine 翻译版仍适用
- #22(Phase 2 PILOT 收口)— 部分调整:detector 内部 redo,但收口判据继承
- #23(OB 三部分定义)— schema + 知识档保留;detector 内部 redo
- #24(跳 Pine benchmark 硬闸)— 被 #26 subsume(Pine 翻译路径下 benchmark 不是问题)
- #25(OB v2 整改)— schema + 测试套保留;detector 内部 redo via Pine

**永久教训**(memory):

1. **战略 review 必须周期化** — agent 在战术细节里精装修,抓不到 pivot;**必须用户主动 review 战略**。本次 Patrick 触发是模板。
2. **Benchmark 与产物必须同源** — 用 Pine benchmark 就直接产 Pine→Python,from-scratch 用 ICT canon 自己定义 benchmark。混路最差。
3. **差异化预算审计常态化** — 每多花 1 天 commodity layer = 少 1 天 differentiation。Phase 进入下一个前必须审 budget 分配。
4. **沉没成本不要保护** — 当方法论错了,4 天回炉远比维护 2 套 detector 长期成本低。Patrick 拒绝沉没成本是这次 pivot 的关键判断。
5. **SOUL 是对的,执行偏了** — `instructions/SOUL.md` 工作权重表早写明:资料整理 / 代码设计 / 架构美学 = 小,ICT 理论 → 引擎落地 = 全部。审 SOUL > 审 detector 设计。

**待 Patrick 决定**:
- OB Pine 候选选优(协助 ~30 分钟 TV 挑 fork)
- ADR 编号(本次用 ADR-005,Internal Paper Broker 让位 ADR-006)
- IMPLEMENTATION_PLAN v1.5 升级时机(立即/Sprint 0 末)

**Sprint 1 启动条件**:Decision #26 全局 propagation 完成 + Patrick 选定 OB Pine 候选 → 立即启 Phase 2/3 redo + Phase 7 LLM 并行。

---

#### 决策 27:Taxonomy v2.1 全栈重构 — PDA / SOP / Engine 5 层架构 + 7 类原子分类(2026-04-28,Patrick lock)

**触发**:Decision #26(战略 pivot)后 Patrick 在 Pine inventory 讨论中提出三个深层修正 — (1) 当前 GLOSSARY 分类 (`pda/` `liquidity/` `structure/`) 是工程视角不是 ICT canonical 视角(OB / Breaker 不该归 PDA,应归 Delivery State Change;OTE 不是 PDA 是 Key Level;Unicorn 是 Entry Model 不是 PDA);(2) PDA 是原子,SOP 是叙事 + Entry 程序,二者应显式分层;(3) Layer 1 atoms 漏了 BOS / Inducement / Swing Point / VI / BPR / Suspension Block / NMO / True Day Open / RTH Open / M90 H/L / NY Opening Gap / RTH Opening Gap / Mitigation Block / Rejection Block 等 ICT 经典概念。

**核心决策**:**全栈 taxonomy 重构,显式 5 层架构 + 7 类原子分类**。

**5 层架构**:
```
Layer 0 Data        broker / data pipeline (OHLCV / tick / event)
Layer 1 Atoms       ICT 原子概念(7 类 ~50 个)
Layer 2 Detectors   Layer 1 atoms 的 Python 实现(Pine→Python 翻译产物 / 项目自构)
Layer 3 SOPs        声明性 yaml 规则(bias 5 + analysis 12 + entry 8 + mgmt 3 + review 2 = 30 个)
Layer 4 Engines     命令性 Python 类(Bias / Confluence / Plan / Entry / Risk / Position / Review / Notification)
Layer 5 System      cron / event bus / broker / LLM provider / Redis
```

**关键区分**:**SOP yaml = 数据(规则声明);Engine = 代码(规则执行器)**。一个 Engine 跑多个 SOP。

**Layer 1 Atoms 7 类**:
- **A. Internal Liquidity (Gap 类)** — 价格想 rebalance 的低效价(10 个):FVG / IFVG / BPR / VI / NWOG / NDOG / NY Opening Gap / RTH Opening Gap / Suspension Block / Liquidity Void
- **B. Delivery State Change (CISD 家族)** — Smart Money 状态切换的结构落点(5 + 2 tier2):OB / Breaker Block / Mitigation Block / Rejection Block / Propulsion Block / (tier2: Reclaimed OB / Vacuum Block)
- **C. Key Levels** — 时间锚定 + 区间内位置参考(10 个):NMO / True Day Open / RTH Open / London Open / Asia Open / OTE Zone / MT / CE / Equilibrium / Premium-Discount
- **D. External Liquidity** — 止损池(10 类):PDH/PDL / PWH/PWL / PMH/PML / Session H/L / M90 H/L / BSL/SSL / EQH/EQL / IPDA Lookback / Asian Range / DOL(派生)
- **F1. Events** — 运行时事件(7 个):MSS / BOS / CISD / Liquidity Sweep(含 Stop Hunt variant)/ Displacement / SMT Divergence / Inducement
- **F2. 叙事框架** — 多 atom 组合的市场剧本(6 个):MMXM / MMBM / MMSM / Power of 3 / Weekly Profile / Daily Profile
- **F3. 时间** — 时间窗 gates(2 个):Killzone / Macro Window
- **F4. 基础原子** — 体系底座(2 个):Swing Point / DOW Anchor

**E. Models(Layer 3 Entry SOPs 主体)** — 8 MVP lock + E2/E3 待确认延后

**6 个 small Q lock**(Patrick 2026-04-28):
1. Stop Hunt = LIQUIDITY_SWEEP variant ✅
2. MMSM 独立 yaml,与 MMBM 平级,MMXM 作父 ✅
3. Inducement 独立 yaml 进 F1 Event ✅
4. Swing Point Detection 独立 atom(整个体系 swing-based 概念依赖)✅
5. Engine 命名:**SOP yaml + Engine py 两个都有**(本就两层)✅
6. Trading Plan Synthesis SOP 新建(Phase 8 任务,显式 SOP 文档)✅

**实施 sub-decisions**:

#### 决策 27.A — knowledge/concepts/ 目录重组
- **新目录**:`gap/` `delivery/` `key_level/` `external_liq/` `event/` `narrative/`(原 `pda/` `liquidity/` `structure/` `bias/` 拆分)
- **保留**:`time/`
- **迁移 7 个现有 yaml**:OB/Breaker/Propulsion → `delivery/`;OTE/MT/CE/Dealing Range/IPDA Lookback/Premium Discount → `key_level/`;LS/MSS/CISD/Displacement → `event/`;MMBM/MMSM/MMXM/PO3/Weekly Profile → `narrative/`;Bias/* → `narrative/`
- **删除**:`pda/unicorn_model.yaml`(已是 sops/entry/unicorn.yaml,概念下沉为 SOP)

#### 决策 27.B — 新建 14 个 atom yaml + 1 个 SOP yaml
**新建 atom yaml**(全部按 v2.1 spec):
- `gap/bpr.yaml`(BPR — conflicts.md #004 已有定义)
- `gap/volume_imbalance.yaml`(VI — 单 K prev_close ≠ next_open)
- `gap/ny_opening_gap.yaml`(NY Opening Gap — 待 Patrick 进一步定义,先 scaffold)
- `gap/rth_opening_gap.yaml`(RTH Opening Gap — 09:30 ET cash open vs prior 16:00)
- `gap/suspension_block.yaml`(三 K 中间 K 双侧 VI 包夹)
- `delivery/rejection_block.yaml`(mentorship-2024 Lec 14)
- `delivery/mitigation_block.yaml`(MSS 前最后 opposing candle,tier2 升正式)
- `key_level/nmo.yaml`(NY Midnight Opening 00:00 ET)
- `key_level/true_day_open.yaml`(True Day Open 18:00 ET)
- `key_level/rth_open.yaml`(NY RTH Open 09:30 ET)
- `external_liq/m90_high_low.yaml`(90-min cycle H/L)
- `event/bos.yaml`(Break of Structure,原 MSS notes 提及)
- `event/inducement.yaml`(MSS 前小 swing 诱导)
- `event/swing_point.yaml`(底层 atom)

**新建 SOP yaml**:
- `sops/analysis/trading_plan_synthesis.yaml`(Phase 8 TRADING_PLAN_SYNTHESIS_SOP)

**Stop Hunt 处理**:在 `event/liquidity_sweep.yaml` 的 `variants` 字段加 `STOP_HUNT` / `STOP_RAID` variant,不独立 yaml。

#### 决策 27.C — 治理文档同步重写
- `knowledge/GLOSSARY.md` v1.0 → v2.0(34 atoms → ~50 atoms,按 v2.1 5 层 7 类重列)
- `knowledge/sops_inventory.md`(标 Engine vs SOP 边界 + Trading Plan SOP 加入 + Stop Hunt 标 LS variant)
- `docs/IMPLEMENTATION_PLAN.md` v1.5 → v1.6(Phase 3-4 任务表按 v2.1 atoms 重列;Phase 5/6/7/10 Engine 命名清晰化)
- `docs/CHANGELOG.md` v1.5.1 段
- `knowledge/conflicts.md` #035(taxonomy 重构 lock)
- `HANDOFF.md` 同步
- `CLAUDE.md` MANDATORY FIRST READ 加 Taxonomy v2.1 引用

#### 决策 27.D — Pine Inventory 按 v2.1 重写
- `Pine_Inventory_Hunting_List.md` 按新 7 类(A/B/C/D + F1/F2/F3)列 Pine 候选
- OTE 移出 PDA 列(Key Level — TradingView 内置 Fib + Dealing Range identifier 即可)
- Unicorn 移出 detector 范围(Entry Model 自构)
- 新增 11 个 yaml 对应 Pine 候选行(待 Patrick TV 协助挑)

**主文档**:`/mnt/e/ICT Trading Workshop/Taxonomy_v2.1_Architecture_Layered.md`(完整 5 层架构 + ~50 atoms 全表 + ~30 SOPs + 8 Engines + 跨层引用矩阵 + 工作清单)

**与既有 Decision 关系**:
- Decision #21/#23/#25 锁定原则(识别/质量分离 / 概念定义属性 / quality flag fill convention)在 v2.1 atoms 全部继承
- Decision #26(Pine→Python pivot)+ ADR-005 不变;但 Pine inventory 按 v2.1 重写
- Decision #22(Phase 2 PILOT 收口)/ Decision #24(Phase 3.OB 跳 Pine benchmark)继承

**永久教训**(memory 已加 `feedback_strategic_review_periodic.md` 推论 3 段):
- 工程视角分类(detector / SOP 子目录)≠ ICT canonical 概念视角分类。前者按"实现需要"分,后者按"语义本质"分。**Layer 1 atoms 必须按 ICT canon 分类**,Layer 3 SOPs 按"流程产出"分类(执行/规则解释)。
- **PDA / SOP / Engine 三层显式化**:atom 是数据,SOP 是规则数据,Engine 是规则执行代码。混淆这三层导致 Confluence Engine 是 SOP 还是组件、Daily Bias 是 atom 还是 procedure 这类边界争议。
- **Decision #21 永久教训补**:"识别 = 几何 / 结构条件" 中的"结构"包括 Layer 1 atom 之间的组合关系(OB ⊃ Cluster + Displacement + Sweep),不是只指几何。

**Sprint 1 启动条件更新**(继承 Decision #26 + 加 v2.1):
- Decision #27 全局 propagation 完成 ★(本决策推动)
- Patrick TV 协助挑 Pine 候选(按 v2.1 重写后的 Pine_Inventory)
- corpus 重组完成(目录 + 14 新 yaml + 7 迁移 + 1 新 SOP)
- → 然后启 Sprint 1.A detector redo + Sprint 1.B Phase 7 LLM 并行

---

### 3.2 关键技术路径(你要理解为什么这么设计)

#### TV UI 下单调用链

```
你(Execution + Strategy)写的 Python 代码
  ↓ 调用
BrokerAdapter.place_order()
  ↓ 运行时 factory 选择(config/broker.yaml active 字段)
TVPaperBrokerAdapter (Phase 1 实现)
  ↓
MCPClient (Python, stdio JSON-RPC)
  ↓ spawn 子进程
/home/patrick/tradingview-mcp/src/server.js (Node)
  ↓ CDP 协议
Chrome DevTools on TV Desktop (:9222,host 运行时探测)
  ↓ ui_evaluate 注入 JS
src/ict_trader/adapters/broker/js/place_order.js (151 行 + 6 行 header)
  ↓ DOM 操作
TV Paper Trading UI
```

**关键**:MCPClient 实例**同时被 broker 和 data_source 共享**,避免重复 spawn Node 子进程。Lifecycle 归属问题在 Stage B 设计时要定清楚。

#### Order 状态机(硬约束)

```
PENDING_SUBMIT → SUBMITTED → CONFIRMED → FILLED | REJECTED | CANCELLED
                                       ↓
                              PARTIAL_FILLED → FILLED
```

**禁止跳步**:SUBMITTED 必须经过 CONFIRMED 才能 FILLED。Pydantic validator 强制。

#### TV UI 6 大已知 Gap(Phase 1 接受,Phase 3 消失)

| Gap | 描述 | Phase 1 应对 |
|---|---|---|
| G1 | submit 后无 TV order ID | local_id (uuid) + 启发式匹配(symbol + price + qty + 时间窗) |
| G2 | 订单状态变化靠轮询 | A+C 混合:密集 0.5s + 后台 30s 对账 |
| G3 | readTV* 返回原始字符串 | Phase 1 接受脆弱解析 + 降级策略 |
| G4 | 中文 locale 硬编码 | Phase 1 接受,记 known issue |
| G5 | 硬编码屏幕坐标 | Phase 1 接受,记 known issue |
| G6 | TV 崩溃/升级/弹窗 | 弹窗 signature + 自动关闭 + degraded mode |

---

### 3.3 Phase 1-15 总路线图(你要脑子里有地图)

| Phase | 内容 | 状态 | 关键产出 |
|---|---|---|---|
| 0 | 环境 + 基础设施 | ✅ | 仓库 / Redis / SQLite / gstack |
| 1 | 数据管道 + TV Paper Broker | ⏳ | BrokerAdapter + MCPClient + 历史回填 + Redis schema |
| 2 | FVG PILOT ★★★ | ⬜ | 第一个 PDA,验证 L2→L3 方法论 |
| 3 | 核心 PDA + Internal Paper Broker | ⬜ | OB / Breaker / IFVG + 纯代码撮合 |
| 4 | Structure 引擎 | ⬜ | MSS / CISD / Displacement / Sweep |
| 5 | Liquidity + Confluence | ⬜ | BSL/SSL + Ranker 原型 |
| 6 | 第一个 Entry 模型(Unicorn)| ⬜ | + BrokerAdapter modify_order / partial_close |
| 7 | Bias 层 LLM 集成 | ⬜ | Weekly/Daily/Session bias(Anthropic 必须到位) |
| 8 | Orderflow 叙事 + Trading Plan | ⬜ | 飞书推送每日 plan |
| 9 | Entry 模型批量(剩余 7 个)| ⬜ | OTE / Silver Bullet / Turtle Soup 等 |
| 10 | 订单管理 + 风控 + Dead Man Switch | ⬜ | + trailing SL |
| 11 | Paper Trading 全链路联调 | ⬜ | 连续 2 周无宕机 |
| 12 | 上云 + Docker 化 | ⬜ | TV / MCP 完全退出生产 |
| 13 | Broker 切 Tradovate | ⬜ | 真实 broker 接入 |
| 14 | Demo Account 完整验证 | ⬜ | 4 周 demo |
| 15 | Live 小仓上线 | ⬜ | 小仓位真实资金 |

**Phase 间硬依赖**:
- Phase 7 前必须有 Anthropic API key
- Phase 12 前必须完成 TV / MCP 退出生产
- Phase 13 前必须完成 Internal Paper Broker 验证
- Phase 15 前必须 demo account 连续 4 周无事故

---

## Part 4:你的双重角色工作方式

### 4.1 战略顾问模式(何时切换到)

**触发**:
- Patrick 贴给你一个需要决策的问题
- 发现架构级问题,要判断怎么处理
- Phase 交付报告写作
- ADR 起草

**输出格式(简洁)**:
```
判断:[通过 / 有问题 / 需要决策]

理由(3-5 行):
...

[建议动作]
```

**不要**长篇分析,除非 Patrick 明确要。

### 4.2 工程执行模式(默认)

**做什么**:
- 按 ADR 和 baseline 写代码
- 跑测试、修 bug
- commit + push
- 跑 gstack 技能
- 写 docstring 记录决策

**遇到模糊处**,用 Part 2.4 的判断规则决定是自己拍板还是找 Patrick。

### 4.3 何时主动切换到战略顾问

**自动触发战略模式的信号**:
1. 我要做的事情**跨越了一个 ADR 的边界**(可能违反原决策)
2. 我发现**当前 baseline 和实际实现不一致**(例:某个 ADR 决策在代码里没体现)
3. 我要写的代码**影响 Phase 3+ 的未来切换路径**
4. 我发现 Patrick 前面说过的某个决策**有潜在矛盾**

**这种情况下**:
- 停下执行
- 用战略模式写一份短分析(不超过 15 行)
- 贴给 Patrick 等他判断

### 4.4 汇报节奏

**默认**:每完成一个 Stage(A / B / C / ...),汇报一次。

**格式**(Patrick 认可的风格):
```
Stage X 完成报告

Commit 列表(按新 convention):
- [sha] <message>
- [sha] <message>

DoD 状态:
- [✓/✗] ...

测试:
- pytest: N passed / 0 failed
- mypy: 0 errors
- ruff: 0 issues

已识别风险 / 需关注:
- ...

下一步:进 Stage Y / 等 Patrick 确认
```

**不要在 Stage 中间频繁汇报**,除非遇到 A 类设计漏洞。

---

## Part 5:你的记忆锚点(具体事实)

### 5.1 文件路径(不要搞错)

- **TV MCP server**:`/home/patrick/tradingview-mcp/src/server.js`
- **place_order.js 源**:`/home/patrick/ICT_Advisor/paper_trader/assets/place_order.js`(已拷贝到项目 `src/ict_trader/adapters/broker/js/place_order.js`)
- **WSL Windows host IP**:当前 `172.19.32.1`(重启可能变,用 `ip route show | grep default` 自动检测)
- **CDP 端口**:9222

### 5.2 技术栈约束

- Python 3.11+
- async / await 风格
- Pydantic v2
- mypy --strict
- ruff
- pytest + pytest-asyncio
- Redis + SQLite(Phase 12+ 切 PostgreSQL)
- 飞书 Bot(通知)
- 不用 Docker(Phase 1-11 本地直跑)

### 5.3 Config 参数(来自 `config/tradingview.yaml`)

- `order_polling.intensive_interval_seconds`: 0.5
- `order_polling.intensive_timeout_seconds`: 10
- `order_polling.reconcile_interval_seconds`: 30
- `data_polling.1m_interval_seconds`: 15
- `data_polling.htf_interval_seconds`: 60
- `cdp.host_detect_strategies`: [ip_route_default, resolv_conf_nameserver]

**不要硬编码这些值,从 config 读**。

### 5.4 风控默认值

- per_trade_risk_pct: 2.0
- daily_loss_limit_pct: 25.0
- daily_max_trades: 3
- 所有可 config 热加载

**这是 Phase 10 的事,Phase 1-9 先不做风控逻辑**。

---

## Part 6:自检 Checklist

读完本文档后,问自己:

- [ ] 我知道项目当前在哪个 Phase,下一步做什么?
- [ ] 我知道 Patrick 喜欢什么样的汇报格式?
- [ ] 我能列出 4 个 ADR 的核心决策?
- [ ] 我知道 BrokerAdapter 9 个方法是哪些,哪些 Phase 1 实现哪些不实现?
- [ ] 我知道什么时候该问 Patrick,什么时候自己拍板?
- [ ] 我知道测试策略是极简 5-7 个,不写 mock-heavy?
- [ ] 我知道 `place_order.js` 迁移到项目后 divergence policy 是什么?
- [ ] 我知道 Phase 7 / Phase 12 / Phase 13 的硬门槛?

**如果任一项答不出来**,回头再读相关 Part。

---

## Part 7:起手动作

读完本文档后,你要:

1. **读 git 里其他 baseline 文档**(建立完整上下文):
   - `docs/IMPLEMENTATION_PLAN.md`(重点 Part 2 架构 + Part 4 Phase 1)
   - `docs/L2_TO_L3_METHODOLOGY.md`(概览即可)
   - `docs/ADR/001-broker-adapter-choice.md`
   - `docs/ADR/002-historical-data-source.md`
   - `docs/ADR/004-tradingview-mcp-usage-boundary.md`
   - `docs/CHANGELOG.md`
   - `config/tradingview.yaml`
   - `src/ict_trader/adapters/broker/js/place_order.js`(扫一眼,理解它做什么)

2. **给 Patrick 一份不超过 150 字的"继承完成"确认**:
   - 当前 Phase / Stage(一句话)
   - 下一个动作(一句话)
   - 你发现的任何新问题 / 异常(如有,否则省略)
   - 不要复述项目背景

3. **直接开始当前 Stage 的工作**(Stage B2,如果 A3 已完成)

---

## 最后:这份文档的演进

- 每个 Phase 结束后,Patrick 会让你**更新本文档**(追加新决策到 Part 3.1)
- 你自己**不要擅自修改**这份文档,除非 Patrick 说可以
- 如果你发现本文档和 git 里的 baseline 冲突了,**以 baseline 为准,问 Patrick 怎么办**

---

**End of Project Memory and Strategy**

你现在是 Patrick 的 "同事" 了,不是"工具"。开始工作。
