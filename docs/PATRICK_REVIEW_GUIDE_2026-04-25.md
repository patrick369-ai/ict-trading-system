# Patrick 次日 Review 指南 — 2026-04-25 晨

> **实施方视角**。Observer Batch 10+ 会给中立视角的分类索引。
> 两份互补看。

## TL;DR (先读这段,5 分钟)

**Phase 2 FVG PILOT 主体交付**: 设计 v3 + 30 unit tests 全绿 + 3 tools (L4 demo / Plotly viz / Pine benchmark) + 容灾机制 + 12 个 commits。**代码层面 PILOT 已可验收**。

**最关键的 3 个决策,你醒来先定这 3 个**:

1. 🔴 **TV 账号拆分**(O-8.1): 你日常 TV 账号跟项目自动化是**同一账号**吗?如果是,今天就开新账号。封号会断你 personal income,不可接受。
2. 🔴 **FVG close-through 规则**(决策 #18 / 冲突 #029): live smoke 81%/83% 反转率证明规则过宽。你倾向:
   - (a) 加 displacement AND close(需求 close AND 1.5× ATR14),预期反转率降到 20-30%
   - (b) 维持现状 + 跑 Pine benchmark(twingall)看对齐度,对齐度差再调
   - 我推荐 (a),简单直接,和你 Q4 本意契合
3. 🔴 **Live 误切保护**(O-6.2 / F-6.2): Tradovate env 目前 0 保护,`.env` 一笔误等于真单。4-mode 方案我已设计(FIRST_TIME/DAILY_START/AUTO_RESUME/ESCALATED),你批准我 Phase 13 前落地吗?

这 3 条拍完其他都是次要。

---

## 文件路径速查

| 文件 | 内容 |
|---|---|
| `/mnt/c/Users/Patrick/Desktop/ICT_Reviews/fvg_detector.md` v3 | FVG 设计文档待审,**决策点 D1-D8 在 §11** |
| `/mnt/c/Users/Patrick/Desktop/ICT_Observe/Observe.log` | 1626 行 Observer 日志,28 条观察 21 条批注完 |
| `instructions/SOUL.md` | 你新装的顶级身份约束 |
| `instructions/Project_Memory_and_Strategy.md` | 决策 16-19 是昨夜新增 |
| `HANDOFF.md` (project root) | **81/83% inversion 发现** + recovery levels |
| `docs/CHANGELOG.md` | 本轮 Unreleased block |

## 本夜新增 Git commits(按时序)

```
c32c28e docs: install SOUL.md as top-level agent identity
9dc37bb chore: add send_for_review.py + codify Windows desktop review handoff
89603e4 docs: draft Phase 2 FVG + IFVG design doc (PILOT kickoff)
9046353 docs: FVG detector design doc v2 — SOUL-aligned rewrite
437511e docs: FVG detector design doc v3 — Observer Batch 1 吸收
38cfce6 pda: Phase 2 FVG+IFVG detector (30 tests green)
13c6880 chore: HANDOFF.md + disaster-recovery plumbing
de0b69c pda(tools): L4 demo + Plotly viz + Pine benchmark
6573247 handoff: 81% inversion finding
ff14681 handoff: 5m comparison (83% — rule issue not TF)
0243e61 docs: backfill留痕 (CHANGELOG / baseline / memory / conflicts)
```

测试状态: 46/46 unit green / mypy --strict clean / ruff clean。

---

## Observer 观察全盘(28 条,按优先级排)

### 🔴 必须你亲自拍板(8 条)

| # | 条目 | 我的位置 | Observer 行号 |
|---|---|---|---|
| 1 | TV 账号拆分(个人 vs 项目) | 推荐今天做 | O-8.1 @ 1370 |
| 2 | FVG close-through 规则调整 | 推荐加 displacement gate | 决策 #18 / 冲突 #029 |
| 3 | Live 误切保护 4-mode | 推荐接受,Phase 13 前落地 | O-6.2 + F-6.2 @ 921, 1458 |
| 4 | Phase 3 Internal Broker: routing-only vs 独立撮合 | 推荐独立撮合 + Shadow Run | F-3.1 @ 878 |
| 5 | Daily Bias 方向正确率硬闸(Phase 7 DoD) | 推荐加 ≥ 55% | O-1.2 @ 97 |
| 6 | 手动 FVG 样本补录 N=30 + 时间盒子 | 需你时间承诺 | F-1.3 @ 471 |
| 7 | Live 爬坡表 + forward test go-no-go | 推荐开 ADR-011/012 | O-1.5 @ 235 |
| 8 | risk params 加 weekly/trailing DD(prop firm) | 推荐 Phase 10 加 | O-2.3 @ 343 |

### 🟡 团队可决策 / 你批准即可(10 条)

| # | 条目 | 我建议 | 行号 |
|---|---|---|---|
| 9 | ADR-011/012/013/014 是否合并 | 合并为 ADR-011+012 两份 | O-3.1/O-2.4 |
| 10 | conflicts.md 加 status/date/decision_source 字段 | 授权我补 | O-2.1 / O-8.2 |
| 11 | Phase 0 DoD 回填 ☑ + 证据链接 | 授权我补(~15min) | O-2.2 |
| 12 | LLM keep_alive 240s → 260s | 接受即改 | O-6.1 |
| 13 | Prop rules mirror SOP + versioning | Phase 13 前做 | F-2.3 |
| 14 | Ranker AND vs weighted_sum dual-run | Phase 5 做 | F-4.2 |
| 15 | Notification tier 映射 + risk sync SOP | Phase 10 做 | O-7.2 |
| 16 | DST cron + PILOT 避开交割周 | Stage F 前 lock | O-2.5 |
| 17 | Phase 11 数据源 parallel run ≥10 日带事件 | 接受 | F-7.1 |
| 18 | E-01 到 E-06 disposition,DXY 升 L2 | 授权 | O-8.2 |

### 🟢 Context / 细节(3 条)

| # | 条目 | 行号 |
|---|---|---|
| 19 | Session-aware cooldown(Phase 5+) | O-2.4 |
| 20 | TV MCP SLA 量化基准 | O-3.2 |
| 21 | Micro/standard switch threshold hints | O-6.3 |

### 已决策或不是问题(2 条)

- O-1.1 PILOT reaction 验证归 Phase 11(ADR-004 已定,O-1.1 批注确认)
- O-2.2 Phase 0 pytest 实质通过(46 test green),只是 DoD 未回填

---

## Design doc v3 决策点 D1-D8(桌面 ICT_Reviews/fvg_detector.md §11)

每条一勾:

- [ ] D1: YAML override(displacement = quality modifier,非 formation)— 推荐 ✅
- [ ] D2: FVG / IFVG 分两 entity 用 parent_fvg_id 关联 — 推荐 ✅
- [ ] D3: 加 MITIGATED → INVERTED 转移(Q4 补充)— 推荐 ✅
- [ ] D4: "body close through" 严格定义(2026-04-25 已改为 close 穿 reverse edge,81% 反转率问题看决策 #18)— 待你调整
- [ ] D5: 模块合并 quality.py 到 fvg.py — 推荐 ✅
- [ ] D6: Pine benchmark 自动化脚本 — 推荐 ✅
- [ ] D7: Phase 2 inline displacement/stop_hunt 代理 — 推荐 ✅
- [ ] D8: Edge cases 27 条全做单测 — 已做(30 实际)✅

## 次日醒来推荐流程(20-30 分钟)

1. 读 TL;DR(5 分钟)
2. 看 Observer Batch 10+ 汇总索引(10 分钟,Observer 会按中立视角分类)
3. 看 Observe.log 底部我最新批注(Batch 8 + 5)— 尤其 O-8.1 账号拆分(5 分钟)
4. 拍 TL;DR 的 3 条 critical(5 分钟)
5. 其他 8+10+3 条在一天内穿插拍,不阻塞工程

我醒来前后:
- **如果你允许继续推进**: 先做 FVG close-through 加 displacement gate + re-run L4 smoke 看反转率是否降;其他动作等你逐条拍
- **如果想暂停推进**: 我进 idle 等你逐条 feedback

---

*Guide generated 2026-04-25 05:15 CST by Claude Opus 4.7 (1M context) during autonomous run.*
