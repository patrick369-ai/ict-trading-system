# Patrick Review Response — 2026-04-25 12:17

> 落地 Patrick 在 `E:\ICT Trading Workshop\PATRICK_REVIEW_GUIDE_2026-04-25_feedback.md` 给出的 8 项反馈。
> 每条记录:**决策 + 落地动作 + 归属 Phase**。

## 一句话总结

**Phase 2 推进策略**: 维持 detector 现状 → 跑 Pine benchmark(twingall)→ 看 alignment 数据再判断是否调 close-through 规则。**不做手动 FVG 样本补录**(用 twingall 指标对比代替)。**不做 TV 账号拆分**(walkaround 阶段不恋战)。**Live 误切 / 爬坡** 推后,目前不是重点。

## 8 项反馈逐条落地

### #1 TV 账号拆分 — **不做**(Patrick 明确)

- **Patrick**: "TV 暂不做账号拆分,TV 属于前期 walkaround,不要过多恋战"
- **落地**:
  - O-8.1 决策**关闭**,Observer 提的"账号耦合风险"接受,但战略选择是**不投入工程时间在 walkaround 上**
  - 缓解方案:Patrick 自己在使用时人工注意(共享账户安全 ADR-001 v2.1 已有的 Shared-Account Safety Policy 涵盖代码侧)
  - 后续如出现 TV 封号事件 → 紧急切合规 feed 提前到 Phase 8 左右(ADR-002 v2 Revisit Trigger 已有)
- **归属**: 关闭,不立项

### #2 FVG close-through 规则 — **维持现状 + 跑 Pine benchmark**(Patrick 选 b)

- **Patrick**: "维持现状 + 跑 Pine benchmark(twingall)看对齐度,对齐度差再调"
- **落地**:
  - **代码不动**(commit `38cfce6` 当前实现 `bar.close < bottom` 保留)
  - **下一动作**: 跑 `tools/pine_benchmark_compare.py` 取 alignment_pct
  - **判定路径**:
    - alignment_pct ≥ 70% → **PILOT 通过该硬闸**,close-through 规则定稿;81%/83% inversion rate 是 detector 比 twingall 严格的体现,不是 bug
    - alignment_pct < 70% → 看 mismatch 类型(Pine 多 / 代码多 / 几何差)决定调哪条规则
  - 81/83% 反转率独立看不能说明问题,**和 twingall 对齐才是 ground truth**
- **归属**: Phase 2 PILOT 当前任务 #34

### #3 Live 误切保护 4-mode — **不是重点,推后**

- **Patrick**: "作为最后的考虑吧,目前不是重点"
- **落地**:
  - O-6.2 / F-6.2 设计**保留备忘**(已记 Observer log + memory)
  - Phase 13 Tradovate kickoff 前再启动设计 — 那时是真 broker 上线前的硬闸
  - Phase 2-12 期间不投入工程时间
- **归属**: Phase 13 备忘项

### #4 Internal Broker routing-only vs 独立撮合(Patrick 跳过没明否决)

- **Patrick**: 反馈跳过编号 4,默认未否决我的推荐
- **默认采纳推荐**: Phase 3 起 Internal Broker **独立撮合** + Phase 6-9 期间 Internal ↔ TV Paper Shadow Run 子阶段
- **落地**: Phase 3 kickoff design doc 时正式立项,在 ADR-001 v2 Implementation Notes 加 "Phase 3 Internal Broker 独立撮合 + Shadow Run subphase" 一行
- **归属**: Phase 3 备忘 / Phase 6-9 落地

### #5 Daily Bias 方向正确率硬闸 — **从 55% 提到 80%+,加强 Weekly Profile + Daily Candle Theory**

- **Patrick**: "55 略低,需要提升到 80 以上,这块就需要加强 Weekly Profile & Daily Candle Theory 的学习和推理(作为后续其中一个重点)"
- **落地解读**:
  - 80% 是激进的目标(我估手动 ICT trader 60-70%,LLM 不调优 50-60%) — 要达到 80% **必须**靠 Weekly Profile 12 分支 + Daily Candle Theory 加持,不只是 LLM prompt 工程
  - 这是**新方向性 signal**: Phase 7 Bias LLM 不只调 prompt,要把 ICT 的 HTF 级别叙事方法论真正深植到 prompt + reference 数据里
  - 涉及 `knowledge/concepts/` 下的 `weekly_profile.yaml`(12 variants locked per conflicts #012)+ Daily Candle Theory(可能需要新建 concept,目前 `knowledge/concepts/structure/` 没有专门 entry)
- **后续重点工作**:
  1. Phase 6 完成后 / Phase 7 kickoff 前: 深读 ICT 关于 Weekly Profile + Daily Candle Theory 的所有材料(`docs/reading-reports/` + `docs_extraction/`),沉淀到 `knowledge/concepts/structure/weekly_profile.yaml` + 新增 `daily_candle_theory.yaml`
  2. Phase 7 Bias LLM prompt 设计**必须包含** Weekly Profile 12 分支推断 + Daily Candle Theory 推理链
  3. **Phase 7 DoD 硬闸**: Daily Bias 方向正确率 ≥ 80%(用最近 30 个交易日 forward check)
  4. < 80% 触发 prompt 重设计 / Weekly Profile 知识 base 增强
- **归属**: Phase 7 硬闸 + Phase 6.bis(Weekly Profile + DCT 知识沉淀)

### #6 手动 FVG 样本补录 N=30 — **不做**(用 twingall 指标对比代替)

- **Patrick**: "不做手动 FVG 补录的事情,我们说了用指标对比,指标已经给过了,不是么"
- **落地**:
  - F-1.3 关闭 — Patrick 明确**不**投入时间补录手动样本
  - **替代方案**: `pine_benchmark_compare.py` 用 twingall FVG 指标作为 ground truth
  - **影响 ADR-011**(forward test 回退路径): step 2 的 "discretionary 过滤层"原计划基于 Patrick 手动样本,现在**重新设计**:
    - step 2 改为: **基于 Pine benchmark mismatch 模式分析**,从 twingall 与代码 detector 的差异中提取过滤规则
    - 不再依赖 Patrick 个人样本数据
    - ADR-011 step 2 conditional 改为: `step 2 available iff Pine benchmark 完成 + mismatch 模式可分类`
- **归属**: Phase 11 前(ADR-011 起草时落地)

### #7 Live 爬坡表 + forward test go/no-go — **先备忘,后续 ADR**

- **Patrick**: "先备忘,最后再具体聊吧,不是当前重点。放到后续 ADR"
- **落地**:
  - O-1.5 / ADR-012 拟稿**保留备忘**,Phase 11 kickoff 前正式起草
  - prop firm 规则 mirror(F-2.3)同样备忘到 Phase 13 前
  - ADR-014 Risk Time Axis(O-2.4)同样推后到 Phase 5 前
  - **不在 Phase 2 期间消耗带宽**
- **归属**: Phase 11 / 13 备忘

### #8 risk params weekly/trailing DD — **按建议执行,不阻塞主线**

- **Patrick**: "按照建议执行先,但不阻塞主线"
- **落地**:
  - O-2.3 接受,Phase 10 Risk Engine DoD 加 `weekly_loss_limit_pct` + `monthly_loss_limit_pct` + `trailing_dd_usd`
  - **Phase 2 不动** — 当前 PILOT 不需要风控引擎参与
  - 进 Phase 10 时直接做
- **归属**: Phase 10 落地

---

## 当前主线任务(立即 / 近期)

按 Patrick 优先级,**当前唯一主线工作**:

### 立即(今天):
1. ✅ **更新沟通通道** to `E:\ICT Trading Workshop\`(决策 #20 落地;commit 进行中)
2. ✅ **本 response 文件落地** + 复制到新沟通目录
3. ✅ **memory 决策 20 + HANDOFF 更新**反映 Patrick 反馈
4. ⏳ **跑 Pine benchmark — 等 Patrick 配合 TV 加载 twingall 指标**:
   - 步骤: Patrick 在 TV 上找到 twingall "FVGs & CEs + Alerts"(`https://www.tradingview.com/v/5MXFwNal/`)→ Add to chart on MNQ1! 5m → 告诉我 ready
   - 我跑 `python tools/pine_benchmark_compare.py --symbol MNQ1! --timeframe 5m --count 500`
   - 看 alignment_pct → 决定 PILOT 是否通过硬闸 + close-through 规则去留

### 近期(Phase 2 收尾):
- Pine benchmark 通过后:Phase 2 PILOT pass,准备进 Phase 3
- Patrick 视觉 sanity check(可选,看 `data/viz/*.html` 最新)

### 关闭项(本轮):
- TV 账号拆分(#1)
- Live 4-mode 保护(#3)
- 手动 FVG 样本补录(#6)
- Live 爬坡 / prop firm mirror(#7 备忘)

### 后续重点(Phase 6+):
- **Weekly Profile + Daily Candle Theory 知识沉淀**(新方向,#5 驱动)
- Phase 7 Bias LLM prompt 必须包含上述方法论
- Phase 7 DoD 80%+ 方向正确率硬闸

---

*Generated 2026-04-25 12:17 by Claude Opus 4.7. New sync channel: `E:\ICT Trading Workshop\`.*
