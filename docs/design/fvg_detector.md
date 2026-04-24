# Design: FVG + IFVG Detector (Phase 2 PILOT)

**Status**: Draft v1 — awaiting Patrick review
**Date**: 2026-04-24
**Scope**: Phase 2 PILOT (ADR-001 v2 / IMPLEMENTATION_PLAN v1.3 / Memory Decision #15)
**L2 source**:
- `knowledge/concepts/pda/fair_value_gap.yaml` (176 lines)
- `knowledge/concepts/pda/inversion_fvg.yaml` (184 lines)
- `knowledge/GLOSSARY.md`, `knowledge/conflicts.md`

---

## 0. Why this doc exists

Phase 2 is the **methodology PILOT** — the point is not to ship an FVG detector; it's to prove the `L2 YAML → design doc → code → sanity check` translation chain works end-to-end. This doc is the translation artifact. If Phase 2 passes, every future PDA / Structure / Entry model goes through the same form.

Per Memory Decision #14, Phase 2 re-enables the design doc flow that Phase 1 had skipped under Decision #6.

---

## 1. L2 YAML authority override (critical)

The two YAML files are authoritative for most fields, but Patrick's clarification 2026-04-24 overrides one definitional point:

> **FVG 本质 = 三根 K 线形成的空缺(几何结构)。**
> **Displacement 不是 FVG 的 formation 前提 — 它是"高质量 FVG" 的 modifier / 评级维度。**
> **同理,HTF narrative 一致 和 Killzone/Macro 内部,不是 FVG formation 前提,而是 FVG 作为入场信号时的"质量印证"。**
> **IFVG 与 FVG 是相反方向的对偶概念:原 FVG 被 candle body 反向 close through 后,转为 IFVG;但 IFVG 本身不依赖 displacement 作为 formation 条件。**

### 1.1 What the YAML got wrong

`fair_value_gap.yaml` line 48:
```yaml
formation_conditions:
  required:
    - "必须由真正的 displacement (位移) 产生,不是缓慢爬行"
    - "三根 K 线的几何条件必须严格满足"
```

Under Patrick's clarification, only the **second** bullet (几何条件) is actually `required`. The displacement line belongs in a separate quality-grading section. The YAML will be reconciled after Phase 2 PILOT passes — see §10 TODO.

### 1.2 What this design doc treats as truth

- **Formation**: geometric 3-candle gap only (FVG) / body close through (IFVG).
- **Displacement / HTF-alignment / Killzone / Macro**: emitted as **quality flags** on each FVG, not used to reject detection.
- **Downstream consumers** (Phase 5 Confluence, Phase 7 Bias LLM, Phase 9 Entry Models) filter by these flags according to their needs; the detector does not pre-filter.

`conflicts.md` will receive a new entry after Phase 2 PILOT completes (§10 TODO).

---

## 2. Core data structures (Pydantic)

Location: `src/ict_trader/pda_engine/models.py`

```python
class FVGDirection(StrEnum):
    BULLISH = "bullish"   # BISI: K[i-1].high < K[i+1].low
    BEARISH = "bearish"   # SIBI: K[i-1].low  > K[i+1].high


class FVGState(StrEnum):
    ACTIVE    = "active"
    TESTED    = "tested"
    MITIGATED = "mitigated"
    INVERTED  = "inverted"   # transitions the FVG entity into IFVG companion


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
    """Fair Value Gap — 3-candle geometric imbalance.

    Authoritative structural identity. Downstream concepts (IFVG, Unicorn,
    IRL…) may hold a ref to an FVG rather than re-deriving it.
    """
    model_config = ConfigDict(frozen=False)   # state mutates

    id: UUID                            # stable
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection

    # The three anchor candles (timestamps only; detector does not copy OHLCV)
    left_ts:  datetime   # K[i-1]
    mid_ts:   datetime   # K[i]
    right_ts: datetime   # K[i+1]

    # Geometric bounds (always top > bottom regardless of direction)
    top:      Decimal
    bottom:   Decimal

    @computed_field
    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)

    @computed_field
    @property
    def size(self) -> Decimal:
        return self.top - self.bottom

    # State machine
    state: FVGState = FVGState.ACTIVE
    state_history: list[tuple[FVGState, datetime]] = Field(default_factory=list)

    # Quality modifiers (not formation conditions — §1)
    strength: FVGStrength                 # weak | quietly_strong | exceptional
    has_displacement: bool                # per DISPLACEMENT criteria (§4.3)
    htf_aligned: bool | None = None       # populated by upstream bias engine, nullable in PILOT
    in_killzone: bool | None = None       # populated by Phase 4 time engine, nullable in PILOT

    # If inverted, points to the IFVG entity derived from this FVG
    inverted_into_id: UUID | None = None


class IFVG(BaseModel):
    """Inversion FVG — formed when a parent FVG is body-closed-through in the
    opposing direction. Direction is the OPPOSITE of the parent FVG.
    """
    id: UUID
    parent_fvg_id: UUID
    symbol: str
    timeframe: Timeframe
    direction: FVGDirection               # opposite of parent

    top: Decimal                          # inherited from parent FVG
    bottom: Decimal                       # inherited from parent FVG
    formed_ts: datetime                   # close timestamp of the candle that inverted

    state: IFVGState = IFVGState.FORMED
    state_history: list[tuple[IFVGState, datetime]] = Field(default_factory=list)

    # Quality modifiers (per inversion_fvg.yaml high_probability_prerequisites)
    had_stop_hunt_before: bool | None = None
    had_displacement_on_invert: bool = False
    in_killzone: bool | None = None
    htf_aligned: bool | None = None

    @computed_field
    @property
    def ce(self) -> Decimal:
        return (self.top + self.bottom) / Decimal(2)
```

**Design call** — FVG and IFVG are **separate entities linked by id**. When an FVG inverts, it stays in `FVGState.INVERTED` (terminal from the FVG side) and a new IFVG entity is created in `IFVGState.FORMED`. Rationale:

- Audit / replay: "when did FVG X become IFVG?" answerable without losing history
- Downstream analytics treat FVG-count and IFVG-count as distinct time series
- Decision #15's "聚焦解决" is honored: both entities are emitted by the same detector module, same test suite

---

## 3. Detection algorithm

Single-pass over a closed-bar stream. `Timeframe` is the target TF (usually 5m / 15m per FVG YAML `parameters.lookback_bars` budget).

### 3.1 FVG formation — pure geometry

For each closed bar `K[i]` (i ≥ 2) in the stream:

```
if K[i-1].high < K[i+1].low:
    # Bullish FVG (BISI)
    top    = K[i+1].low
    bottom = K[i-1].high
    direction = BULLISH
elif K[i-1].low > K[i+1].high:
    # Bearish FVG (SIBI)
    top    = K[i-1].low
    bottom = K[i+1].high
    direction = BEARISH
else:
    continue  # no gap
```

Then apply filters:

```
gap_size = top - bottom
if gap_size < min_size_ticks * tick_size(symbol):
    skip   # YAML parameter default min_size_ticks=1

mid_body  = abs(K[i].close - K[i].open)
mid_range = K[i].high - K[i].low
if mid_range == 0 or mid_body / mid_range < min_body_ratio:
    skip   # YAML parameter default 0.5 — doji filter

# Weekend / NWOG / NDOG exclusion (§4.5):
if crosses_session_break(K[i-1].close_ts, K[i+1].open_ts):
    skip   # not an FVG, belongs to NWOG/NDOG concepts (future PDA)
```

Emit the FVG with the quality modifiers from §3.3.

### 3.2 FVG state transitions

Driven by each subsequent bar `K[j]` (j > i+1):

| From | To | Condition |
|---|---|---|
| ACTIVE | TESTED | `K[j]` touches (high ≥ bottom AND low ≤ top) but does **not** wick past the opposite edge with respect to direction |
| TESTED | MITIGATED | `K[j].low ≤ bottom` (bullish) / `K[j].high ≥ top` (bearish) — full fill touch, any part of bar |
| ACTIVE | INVERTED | `K[j]` **body** closes through the full gap (see §3.4); triggers IFVG creation |
| TESTED | INVERTED | same as above; triggers IFVG creation |
| MITIGATED | INVERTED | (addition beyond YAML, per Patrick Q4) `K[j]` body closes past the opposite edge with the move qualifying as Displacement; triggers IFVG creation |

Terminal from the FVG perspective: `MITIGATED` (if no later inversion) or `INVERTED` (after IFVG creation).

### 3.3 Quality modifiers (non-rejecting)

Each FVG gets these flags on emit:

- **`strength`**: per YAML `strength_grades` — compare the middle candle's body vs the outer candles:
  - `weak`: mid body fully within prior candle range
  - `quietly_strong`: mid body breaks prior range but K[i+1] is inside mid
  - `exceptional`: mid breaks prior AND K[i+1] extends beyond mid
- **`has_displacement`**: middle candle's (high-low) ≥ 1.5 × ATR14 on the same TF (conflicts #022 locked). This is a **local inline computation** for Phase 2; Phase 4 `DisplacementDetector` will expose a richer API that we'll switch to.
- **`htf_aligned`**: `None` in PILOT (populated from Phase 7 bias engine when available)
- **`in_killzone`**: `None` in PILOT (populated from Phase 4 time engine)

### 3.4 IFVG formation — body close through

Trigger condition on each subsequent closed bar `K[j]`:

```
# Bullish parent FVG (BISI): opposite = down
if parent.direction == BULLISH:
    body_top    = max(K[j].open, K[j].close)
    body_bottom = min(K[j].open, K[j].close)
    if body_top < parent.bottom:           # body fully BELOW the FVG
        trigger_inversion()                # body has closed through

# Bearish parent FVG (SIBI): opposite = up
else:
    body_top    = max(K[j].open, K[j].close)
    body_bottom = min(K[j].open, K[j].close)
    if body_bottom > parent.top:           # body fully ABOVE the FVG
        trigger_inversion()
```

Key ICT rule (Ch 5 quote captured in YAML): **"Price Must Close THROUGH the Gap. Not wick. Not partial touch."** A wick that pokes through is not a trigger.

On trigger:

1. Set parent FVG `state = INVERTED`, `inverted_into_id = <new IFVG.id>`
2. Create an IFVG with opposite direction, inheriting top/bottom
3. Populate IFVG quality modifiers per §3.5

### 3.5 IFVG quality modifiers (non-rejecting)

Per `inversion_fvg.yaml` `high_probability_prerequisites`, all flags are advisory:

- **`had_displacement_on_invert`**: the inverting bar's move is ≥ 1.5× ATR14 (same inline rule as §3.3)
- **`had_stop_hunt_before`**: within `stop_hunt_lookback_bars` (default 50) prior bars, was a PDH/PDL/session H/L swept? **Phase 2 scope note**: swing detection is Phase 4 (`LIQUIDITY_SWEEP`). In Phase 2 PILOT we compute a simplified proxy — any bar high/low within the lookback window that was later breached and rejected — and flag `None` if the proxy is insufficient. We document this explicitly so Phase 4 comes back and swaps in the real primitive.
- **`in_killzone`** / **`htf_aligned`**: `None` in PILOT

### 3.6 IFVG state transitions

| From | To | Condition |
|---|---|---|
| FORMED | ACTIVE | one or more subsequent bars elapse without price re-entering the IFVG zone |
| ACTIVE | TESTED | price re-enters [bottom, top] |
| TESTED | VALIDATED | price leaves the zone in the IFVG's direction with a displacement bar |
| TESTED | FAILED | body closes back through the zone in the parent FVG's original direction |

---

## 4. Edge cases (design-time catalog)

Driving 20+ unit tests. Each is either caught by filters in §3 or explicitly tested.

1. **Doji middle candle** → filtered by `min_body_ratio` (§3.1)
2. **Weekend gap (Friday close → Sunday open)** → filtered by session-break check (§3.1); belongs to NWOG / NDOG
3. **NDOG (overnight gap Monday-Thursday)** → same as #2, filtered
4. **Micro-FVG below `min_size_ticks`** → filtered by size (§3.1)
5. **FVG at exact 0-tick boundary** (`K[i-1].high == K[i+1].low`) → **not** an FVG (strict `<`, per YAML)
6. **Consecutive FVGs from 4-candle structure** → detector runs per-bar; both get emitted if both geometric conditions hold
7. **FVG immediately filled next bar (K[i+2])** → ACTIVE → MITIGATED on K[i+2]; no TESTED intermediate
8. **Price wicks through FVG without body close** → remains TESTED (no inversion)
9. **Body closes through FVG but only partially** → **not** INVERTED (strict rule: body must be fully past the opposite edge)
10. **FVG inverted then re-inverted** → IFVG → FAILED; original FVG stays INVERTED (terminal); new FVG may form later independently
11. **Stacked FVGs (one is nested inside another)** → both tracked independently; inner may hit MITIGATED while outer stays ACTIVE
12. **Exceptionally large FVG (> 1% of price)** → no special handling; `size` field surfaces it for downstream
13. **FVG formed on the last bar of the data window** → emitted; state stays ACTIVE; future bars may transition it
14. **Gap on TF boundary** (e.g. new trading day on 1h TF) → check `is_closed` + session-break logic; treated same as weekend
15. **Price enters FVG but parent bar is unclosed (realtime is_closed=False)** → **defer state transitions** until bar closes; realtime consumers must not act on unclosed bars
16. **Multiple IFVGs from one chart** → each independent, linked by `parent_fvg_id`
17. **FVG on Micro contract (MNQ tick=0.25) vs Standard (NQ tick=0.25)** → tick size from `config/instruments.yaml`; filters scale automatically
18. **ATR computation edge cases** — first 14 bars lack ATR → `has_displacement = None` (not False); consumers know to treat as "unknown"
19. **mitigated → inverted (Patrick Q4 addition)** → see §3.2 row 5
20. **IFVG tested → failed** → parent direction is body-closed again → emitted as failed, IFVG terminal
21. **Bar timestamps with sub-minute precision** — aggregator outputs minute-aligned; detector trusts that
22. **Mixed timezone input** — all inputs must be UTC-aware (data_pipeline guarantees); detector asserts
23. **DST boundary** — UTC input is immune; inherit the guarantee from upstream
24. **Tick size change (contract roll)** → ADR-003 handles; detector uses the config value valid at `K[i].ts_utc`
25. **Extremely low-volume bar in middle** → no effect; volume not part of FVG detection (ICT FVG is pure price geometry)

---

## 5. Module layout

```
src/ict_trader/pda_engine/
  __init__.py           # re-exports public types
  base.py               # PDA base Protocol (for Phase 3 batch rollout)
  models.py             # FVG / IFVG Pydantic (§2)
  fvg.py                # FVGDetector  (§3.1-§3.3 formation + state)
  ifvg.py               # IFVGDetector (§3.4-§3.6 inversion)
  state_machine.py      # Shared state-machine helper (FVG + IFVG)
  quality.py            # Non-rejecting quality flag computation (strength,
                        # has_displacement, placeholder stop_hunt proxy)

tools/
  visualize_pda.py      # Plotly overlay: read Parquet → run detectors →
                        # annotate FVG rectangles + IFVG inversions + CE lines
```

`pda_engine/base.py` defines the PDA Protocol so Phase 3's OB / Breaker / Propulsion / Unicorn / OTE modules follow the same shape. Exact signatures decided in this doc:

```python
class PDADetector(Protocol):
    async def scan_closed_bars(self, bars: list[Candle]) -> list[PDAEntity]: ...
    async def update(self, new_bar: Candle, state: DetectorState) -> DetectorState: ...
```

---

## 6. Test matrix

### 6.1 Unit tests (target: 25+ cases)

Grouped by concept. File: `tests/unit/pda/test_fvg.py` and `tests/unit/pda/test_ifvg.py`.

**Formation (FVG)** — 7 cases:
- T1 Bullish FVG from 3 clean candles → correct top/bottom/ce/direction
- T2 Bearish FVG from 3 clean candles
- T3 No-FVG case (overlapping wicks)
- T4 Doji middle → filtered
- T5 Below min_size_ticks → filtered
- T6 Weekend gap → filtered (with synthetic session-break marker)
- T7 Exact-boundary (high == low) → filtered (strict `<`)

**State transitions (FVG)** — 8 cases:
- T8 ACTIVE → TESTED (wick enters)
- T9 ACTIVE → MITIGATED (direct fill next bar, skips TESTED)
- T10 TESTED → MITIGATED (wick deep, then full fill bar)
- T11 ACTIVE → INVERTED (body close through)
- T12 TESTED → INVERTED
- T13 MITIGATED → INVERTED (Patrick Q4 addition)
- T14 Wick-only through (no body) → stays TESTED (not INVERTED)
- T15 Stacked FVGs independent state tracking

**Quality modifiers** — 5 cases:
- T16 strength=weak (mid body inside prior range)
- T17 strength=quietly_strong
- T18 strength=exceptional
- T19 has_displacement True (large mid bar)
- T20 has_displacement None (first 14 bars)

**IFVG formation + state** — 7 cases:
- T21 Bullish FVG body-closed-below → Bearish IFVG formed
- T22 Bearish FVG body-closed-above → Bullish IFVG formed
- T23 FORMED → ACTIVE (gap bars)
- T24 ACTIVE → TESTED (retest)
- T25 TESTED → VALIDATED (displacement continuation)
- T26 TESTED → FAILED (body close back)
- T27 Wick-only test through → remains TESTED (not failed)

### 6.2 Integration: Pine benchmark alignment (ADR-004 §Decision.4)

- Benchmark: **"FVGs & CEs + Alerts" by twingall** (https://www.tradingview.com/v/5MXFwNal/)
- Method: for MNQ1! M5 over the largest window we can pull without Stage D (~40 hours), code emits FVGs; we screenshot TV with the Pine indicator active; a manual cross-check records:
  - Pine FVG count vs code FVG count (exact match target ≥ 90%)
  - Each overlapping FVG: top / bottom / CE within 1 tick
  - State divergence (Pine mitigation vs code MITIGATED state)
- **Hard gate**: ≥ 70% match on FVG count AND ≥ 70% overlap on detected entities. Below → stop PILOT, revisit YAML / design / code.
- Script: `tools/pine_benchmark_compare.py` — takes a screenshot + CSV export of twingall's FVG levels and compares to code output; produces a diff report.

### 6.3 Sanity check (visual)

`tools/visualize_pda.py` renders Plotly chart with FVG overlays. Patrick eyeballs ~20-50 FVGs on recent MNQ M5 and grades each (pass/fail). Rate ≥ 85% required per Phase 2 DoD.

---

## 7. Performance budget

Per IMPLEMENTATION_PLAN Phase 2 DoD: single-bar detection < 10 ms.

- Per-bar work is O(1) for formation (fixed-size window) + O(active_FVGs) for state transitions
- With `lookback_bars=500` and typical active-FVG count ≤ 50, worst case is well under 1 ms in pure Python
- ATR-14 maintained incrementally; no scan-back per bar

---

## 8. Phase 2 scope out-of-bounds (explicit)

Not in Phase 2:
- **Unicorn** (FVG ∩ Breaker overlap) — Phase 6
- **OTE Zone** — Phase 3
- **1st Presented FVG** (Ch 21 construct) — Phase 5+
- **Displacement detector module** — Phase 4; replace Phase 2 inline proxy then
- **Killzone / session time engine** — Phase 4
- **Bias LLM integration** — Phase 7
- **Real-time streaming detection** — Phase 2 works on closed bars only. Realtime update path from Stage C-rt + Aggregator.update_realtime exists but is not wired into FVG yet; Phase 5 wires the full pipeline.

---

## 9. Acceptance criteria (Phase 2 DoD mapping)

| DoD item (from IMPLEMENTATION_PLAN Phase 2) | This doc covers |
|---|---|
| Unit tests ≥ 20 cases | §6.1 lists 27 cases |
| Sanity-check agreement ≥ 85% | §6.3 visual review |
| Pine benchmark ≥ 70% | §6.2 methodology |
| Performance < 10 ms/bar | §7 budget |
| Determinism (same input → same output 100 runs) | implementation tests no RNG, covered in §6.1 |
| `/review` no CRITICAL | gstack pass after code complete |
| Patrick's subjective "对 FVG 检测心里有底了" | subjective, PILOT-level |

---

## 10. TODO after Phase 2 PILOT passes

Recorded so we do not forget:

1. **Reconcile `fair_value_gap.yaml`**: move `"必须由真正的 displacement (位移) 产生"` from `formation_conditions.required` into a new `quality_modifiers` / `strength_grades` context. Patrick approves change.
2. **Add entry to `knowledge/conflicts.md`**: document "FVG formation — displacement is modifier not prerequisite" with Patrick 2026-04-24 ruling as authoritative.
3. **Replace Phase 2 inline displacement / stop-hunt proxies** with Phase 4 `DisplacementDetector` / `LiquiditySweepDetector` modules; adjust `has_displacement` / `had_stop_hunt_before` callers.
4. **Backfill HTF-alignment and Killzone flags** once Phase 4 (time) and Phase 7 (bias LLM) ship; `None` → proper `bool`.

---

## 11. Review questions for Patrick

Before implementation starts:

- [ ] §1 YAML override approved?
- [ ] §2 data structure shape OK? (especially: `state_history` kept as list on the model vs separate audit log)
- [ ] §3.2 row 5 MITIGATED → INVERTED transition wording OK?
- [ ] §3.4 strict "body fully through" rule matches your interpretation?
- [ ] §5 module layout OK?
- [ ] §6.2 Pine benchmark methodology OK? (screenshot + manual cross-check + script; or should we go more automated)
- [ ] §10 post-PILOT TODO list complete?

Once you green-light, I start implementation from `pda_engine/models.py` outward.
