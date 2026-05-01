# M1 Acceptance Scenarios

Date: 2026-05-01

Status: Draft v0 for `INN-13`

本文记录 M1 replay acceptance scenario。Multica issue 可以说明任务状态，但可复用的验收口径必须回写到仓库。

## M1-RP-001 Unicorn Detector To Snapshot Gate

### Purpose

验证 Unicorn M1 所需的 detector contract-visible evidence 可以稳定进入 `MarketStateSnapshot`，且 snapshot-visible refs 全部可解析。

### Scope

本阶段只覆盖 PR #2 / `INN-11` 后的 gate：

```text
detector output -> MarketStructureEvent -> MarketStateSnapshot
```

不覆盖 `setup`、`risk`、`order`、`position`、`review`。完整 Unicorn trade lifecycle 依赖 `INN-14` Trading Flow contract 和实现。

### Command

```bash
pytest tests/acceptance/test_m1_unicorn_detector_snapshot_gate.py
```

### Fixture

Fixture: `tests/fixtures/m1_unicorn_replay.py`

该 fixture 使用 contract-visible API 构造：

- `MarketStructureEvent`
- `EntityRef`
- `MarketStateSnapshot`
- `build_market_state_snapshot`

不得读取 legacy detector 私有结构来让验收通过。

### Required Evidence

Unicorn M1 detector output 必须包含：

- `fvg`
- `breaker_block` 或 `order_block`
- `mss` 或 `bos`
- `displacement`
- `liquidity_sweep`
- `bsl`
- `ssl`

### Failure Stages

当前 acceptance gate 使用两个 focused tests 定位失败：

- `projection`: detector contract-visible evidence 缺失、状态不成立，或 replay `source_refs` 不可解析。
- `snapshot`: `build_market_state_snapshot` 生成的 `MarketStateSnapshot` 缺少 required refs、存在 `build_warnings`，或 snapshot-visible refs 不可解析。

`liquidity_sweep` 自身应保持 `confirmed`；被 sweep 消费的 `bsl` / `ssl` source pool 应表达为 `consumed` recent evidence。若 snapshot 需要 `nearest_bsl` / `nearest_ssl`，必须使用独立的 active liquidity pool，不得把已被 sweep 消费的 pool 同时当作 nearest active liquidity。

如果未来接入完整 Trading Flow，新增 scenario 必须继续把失败归因到：

```text
detector / snapshot / setup / risk / order / position / review
```
