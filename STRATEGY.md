# Trading_jarvis | Strategy specification for parity

> Phase 1 was approved. This document records the source and initial proposal. The later two-mode execution approval, broker minimum lot, two distinct REAL symbols, 2.5% individual and aggregate margin rules and advisory management defaults supersede earlier options. See [README.md](README.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

**Scope.** This is a static description of Aurora's on-disk 3.2.0 scanner and its several execution paths. It describes existing software decisions, without evaluating trading performance. Use the executable source as the oracle. Do not substitute Aurora Ultimate, other sibling directories, tutorial rules or a newly written indicator library. Line numbers refer to the exact files hashed in AUDIT.md.

## 1. What can produce a trade

|Key|Pattern and frame order|Completed checks|Route|Authority|
|---|---|---:|---|---|
|five|5m structure → 1m trigger|6|Confirmed auto with alignment, manual confirmed exception or early 5/6|engine.py:160–183|
|course15|15m → 15m|5|Location, planner and review|engine.py:185–208|
|course4h|4H → 15m|5|Scanner and planner, early click at 4/5|engine.py:210–231|
|flip|15m → 5m|6|Proxy REVIEW, early click at 5/6|engine.py:233–265|
|volume|15m context → 5m BOS|5|Confirmed auto with alignment or manual confirmed exception|engine.py:267–281|
|mm|HTF location → 5m buy/sell model|7|Institutional evidence gate|institutional_strategies.py:81–149|
|ifvg|HTF location → 5m inversion|6|Institutional evidence gate|institutional_strategies.py:194–246|
|wyckoff|HTF location → 5m range reversal plus twin|7|Institutional evidence gate with online SMT|institutional_strategies.py:249–348|
|retest, range|Manual zone continuation and range rejection|Preset-specific|Planner only|SMT_Trading_Journal.html:285,287|

Route membership comes from aurora.py:174–189, strategy_alignment.py:8–15,30–77, early_desk.py:20–32, aurora_shadow.py:14,153–158, aurora_auto_demo.py:141–164,289–303. A technical one-order probe is separate from all strategies (aurora_demo_execution.py:177–185,215–240).

## 2. Inputs, clocks and market profiles

- **Settings.** config.json:1–end and aurora.py:38–132. Market Watch, empty custom list, XAUUSD focus, empty symbol map and overrides, poll 3 s, changed-quote age 45 s, catalog refresh 30 s, 500 bars, maximum 100 instruments, 24 history calls per poll, reconciliation every 900 s, empty terminal path, sound off. Preserve normalization, bounds, watchlist order and focus priority. The scheduler and source reset affect when a candidate first exists (aurora.py:214–282,315–470,610–749).
- **Bars.** Native M1, M5, M15, H1, H4, D1 represent 60, 300, 900, 3600, 14400, 86400 seconds. Use chronological positive finite OHLC with valid highs/lows and nonnegative tick activity. For an observed successor, end = min(open time + nominal duration, next open time). Drop the last raw bar. Require 100 completed bars per frame. Never resample M1 to replace native frames (aurora.py:47,133–173,230–282 and engine.py:10,283–310).
- **Live status.** All caches complete and without errors, connected source, valid quote, observed change within configured age, 1m raw quote lag from −120 to +180 seconds. A frame is overdue when raw quote time minus last raw opening exceeds duration + max(180,min(3600,duration/4 rounded down)). Worker age over 30 seconds or absent masks live results. Execution freshness is tighter (aurora.py:513–540,764–795 and aurora_shadow.py:114–126).
- **Quote sides.** Ask to buy, bid to sell. Close on the other side. Keep symbol identity exact, including suffix, metadata, contract tick or point fallback, precision, trading mode, source generation and raw time. Preserve the distinction between raw feed seconds, wall time, monotonic durations, broker day and IST (markets.py:35–165, aurora.py:315–393,470–512, aurora_shadow.py:40–47,178–190).
- **Classification.** Read broker currencies, name, path, description, exchange, country and calculation mode before applying explicit asset, stop and spread overrides. AMD, MSFT, INTC and NVDA have explicit ticker treatment. Keep the exact fiat and crypto sets in the rule appendix. XAU with a recognized fiat quote is gold. XAG has no automatic gold classification. Gold has a 0.30% price-distance cap and 0.35 spread/ATR limit, FX 0.30% and 0.30, crypto 0.40% and 0.50, both equity categories 2.0% and 0.30, other has neither. Equity and other require review. Override ranges are 0.01–5% and (0,5] respectively. These caps describe price distance (markets.py:18–165).
- **Reference clocks.** Local weekday trading desks use Tokyo 09–18, London 08–17, New York 08–17. US equities show 09:30–16:00 ET. Keep zoneinfo and DST fallback, IST display and separate crypto/unknown branches. These labels do not establish broker eligibility (markets.py:168–end).
- **Live context.** Recompute changed frames, retain the last 20 events, eight surviving gaps and 160 chart bars per frame. Display 1m last volume divided by the previous 20 positive observations when available. Context zones and warnings, including their changes and invalidations, are advisory. Alerts baseline before emission, suppress repeats and promote crossing 60% of unique required checks. Keep display scoring separate from authorization (engine.py:283–334, market_context.py:1–end, aurora.py:174–213,513–609).

## 3. Original structure engine

Use direction d = +1 for Long or −1 for Short. A signed move is d times the price difference. The long examples below mirror for shorts. Use the exact inequality, time field and order of evaluation.

1. Range = high − low. Body = d × (close − open). With fewer than two bars ATR is zero, with 2–20 use mean range, with 21 or more use mean true range over the last 20 against their previous closes. A sweep strictly pierces the extreme of the preceding five bars and strictly closes back inside it on the same bar (engine.py:16–31).
2. Confirm center i−2 after two right bars. A high must exceed both left highs and be at least both right highs. Reverse for low. Seed a trend after two highs and two lows both move in the same direction. Protect the latest opposite pivot (engine.py:33–55).
3. A first opposing close through protection has priority. Change trend, clear BOS, record CHoCH, consume that level and protect the new origin. Origin is the full wick range of the intervening lowest-low candle for long or highest-high for short, excluding endpoints. No intervening candle means no event. For BOS require an unused directional target, its opening at or after any shift, an intervening confirmed pullback and a first close through the target. Track its extreme origin and protection. Dealing range extends from the origin to the subsequent extreme including break bar. Compare the last close to midpoint for phase (engine.py:41–84).
4. Display three-candle gaps whenever opposing wicks do not overlap. A subsequent wick to the distal boundary consumes one. Touch includes equality, distal invalidation requires a strict close. A close beyond the proximal edge must also have positive signed body (engine.py:86–102).
5. Start the stop at the farther of distal edge and optional sweep extreme. Subtract d × max(1.5 spread, 0.08 ATR, 0.000005 entry, minimum tick). Snap near integral tick counts within 1e−7, then floor long or ceil short. Reject nonpositive distance, stop or target. TP = entry + d × R multiple × distance. The key uses event end time and direction (engine.py:104–119).
6. Now = later of last closed M1 end and quote raw time. Reject any subsequent wick at the stop or current executable price at/through it. Expire after TTL or if absolute entry drift exceeds max(2 spreads, 0.65 ATR for market or 1 ATR for location). Missing levels or an absent/exceeded cap cause review. READY can be downgraded for asset, spread/ATR, symbol trade mode, direction or alignment (engine.py:121–136,303–326).

### 3.1 Ordered detector pseudocode

```text
five  [engine.py 160–183]
  require latest M5 BOS with a separate earlier CHoCH, M1 coverage and age ≤ 21600
  walk M1 openings from BOS end, cancel on distal close
  first overlap starts a 1800 s window for a touching sweep, including same bar
  first strictly later directional close outside zone → entry at close, sweep stop, 2R
  expire extension > max(0.75 M1 ATR, 2 spreads), apply 180 s freshness
  unfinished return → WATCH or FORMING, expose early evidence after sweep

course15  [engine.py 185–208]
  require covered M15 BOS age ≤ 86400 and original zone candle's own sweep
  proximal entry must be strictly below long midpoint or above short midpoint
  find post-BOS approach-side pivots beyond entry, known by each bar opening
  cancel on distal close, require pivot pierce and zone overlap on same M15 bar
  quote zone edge, 3R, location TTL 900 s, no inferred fill

course4h  [engine.py 210–231]
  require covered H4 BOS age ≤ 604800, first M15 overlap starting after BOS
  reject any H4 distal invalidation from that touch
  first aligned M15 CHoCH ending strictly later → watch its own origin
  cancel on its distal close, find M15 sweep then bar opening at/after sweep end
  overlap → shift edge, include sweep extreme, 3R, location TTL 900 s

flip  [engine.py 233–265]
  require covered M15 BOS age ≤ 86400, cancel on M5 distal close
  first touching M5 sweep → confirmed reaction high for long or low for short
  require second touching sweep through first extreme after reaction is known
  aligned M5 CHoCH from second sweep end through current end
  on subsequent bar reject shift-zone failure, overlap → edge, second extreme, 3R
  return REVIEW with location TTL 300 s for discretionary verification

volume  [engine.py 267–281]
  require latest M5 BOS age ≤ 300 s and 20 positive preceding volumes plus current
  relative activity ≥ 1.5, signed body ≥ 0.65 ATR(previous 20) and ≥ 0.6 range
  extension past level ≤ 0.8 ATR, use BOS candle as stop zone and close as entry
  target 2R, market TTL 180 s, no retracement
```

The volume input has exactly 20 preceding candles, so the short-history range branch applies. Preserve this even if a library ATR reports another value. Alignment for five and volume requires both designated frame directions and the candidate direction to agree exactly. Only integer ±1 is a known direction. Exact legacy countertrend, alignment and spread REVIEW strings can permit re-evaluation, subject to separate checks (strategy_alignment.py:8–77).

## 4. Institutional engine

### 4.1 Primitives and defaults

- All three enabled, bypass off, crypto bypass on, inversion retest, Wyckoff LPS, strict SMT, no overrides, pivot 3, equal-price 0.05% and 0.25 ATR, gap 0.15 ATR, location 12, displacement 0.7 ATR, retest 12, SMT radius 3, tight inversion stop off, broker offset unset, M1 distal check off. Preserve settings validation (institutional_engine.py:13–45).
- Orient shorts by negating prices and exchanging high/low. In this orientation all patterns use long inequalities. ATR is a rolling simple mean of up to 14 true ranges, including first range. Fractals are strictly greater/less on both sides. A gap uses three contiguous candles and minimum width. An OB is the last opposing candle within ten bars before contiguous displacement through a confirmed directional swing. Track first touch and strict distal-close timestamps separately. Do not apply future lifecycle facts to earlier cutoffs (institutional_engine.py:46–107).
- Offset override is in minutes. Otherwise infer a quarter-hour offset from clock delta within 90 seconds and ±14 hours. Fixed UTC windows are Asia 00:00–06:00, London 07:00–09:00 and New York 12:30–15:00, end exclusive. Require complete contiguous session bars. Use last completed broker daily candle separately. Session score uses entry end − 1 second, bypass or crypto override (institutional_engine.py:108–149, institutional_strategies.py:33–35,351–368).
- Combine up to 24 known internal pivots, equality clusters within max(0.0005 × absolute price, 0.25 ATR), prior day, session and H4/H1 external swings. Exclude previously taken pools in source or M5 history at sweep open. Require extreme < pool < reclaim close. Retain every crossed and reclaimed source with its first breach. Rank Daily, H4, H1, Session, M5, then signed price and ID. Wyckoff can reclaim across three bars (institutional_engine.py:150–255).
- HTF candidate must match side, creation, owner and invalidation time. Check recent M5 overlap, reject prior complete mitigation outside the window or adverse M5 closes. An actual H1/H4 band takes priority over a previous-day line, then creation and ID break ties. MM requires the sweep bar itself. Wyckoff also limits its location history by range start (institutional_engine.py:256–297, institutional_strategies.py:117,211,267–292).
- Require sweep and directional close plus at least three of location, session, sweep, close. Automatic eligibility additionally requires location, ordered check strings, valid source, sweep, confirmation, target and stop evidence. Wyckoff needs synchronized confirmed SMT and online twin. No score alone promotes the candidate (institutional_engine.py:337–346,387–419).
- Positive pairs EURUSD/GBPUSD, XAUUSD/XAGUSD, BTCUSD/ETHUSD work both ways. Exact override wins. A unique canonical match is required, with DXY inverse fallback for EURUSD or XAUUSD only when positive match absent. Read only same-source active twin cache. Require at least 100 M5 bars, no cache or quote error, observed age within the configured stale limit, twin raw time 0–360 s after its last M5 end, raw quote times within 45 s of one another and equal inferred offsets. Primary must undercut its last confirmed low. Orient twin inversely when applicable. Require all seven M5 timestamps by default, wait for right side, compare minimum to last baseline pivot confirmed by window start. Equality on the twin qualifies. Missing data never enables automatic fallback (institutional_engine.py:349–386, institutional_adapter.py:37–52).

### 4.2 Ordered detector pseudocode

```text
mm  [institutional_strategies.py 81–149]
  scan six contiguous bars ending s−3 backwards while end > max(5,s−85)
  width ≤ 1.8 ATR, close below floor within next six before sweep
  alternatively use completed 72-bar Asian box and later closed break
  require two confirmed descending highs after break below OC high
  no close from break to sweep may reach OC high, require location at sweep
  through s+12 require displacement close through latest engineered high
  cancel a new lower extreme, freeze midpoint of sweep-to-shift leg
  same-side M5 zone created from sweep opening through shift close,
    origin no earlier than s−2, wholly in discount and fresh at shift
  choose greatest signed upper edge then latest creation, claim location and zone
  next 12 bars by default: cancel distal close or lower sweep wick
  overlap + positive body + proximal edge ≤ close ≤ midpoint → enter at close
  first two higher engineered prices up to OC high are partial references
  final target OC high, OTE 61.8–78.6% and SMT are annotations

ifvg  [institutional_strategies.py 194–246]
  sweep → look back ten M5 origins for opposite uninvalidated untouched zones
  include confirmed bullish swing-high candles with no prior close above
  choose latest creation, origin and ID, reject conflicting owner
  sweep through s+10: cancel new lower low, require first bullish close past high
  require displacement when original kind is Breaker, claim zone and location
  label FVG as iFVG and all other surviving kinds as Breaker
  close mode → inversion close and ≥2R to nearest internal or external liquidity
  retest mode → next six bars, cancel close below low, require bullish overlap holding low
  final target first eligible external list level, first internal level for partial
  optional tight stop substitutes zone low when distance exceeds 2.5 ATR

wyckoff  [institutional_strategies.py 249–348]
  try lengths 24 down to 8 before sweep, contiguous M5, width 0.5–4 prior ATR
  tolerance max(0.1 height, 0.15 prior ATR), two tests each side ≥2 indices apart
  first-to-last close difference ≤0.6 height
  pierce floor, reclaim strictly within bars s through s+2, cancel depth >1.5 heights
  add range floor to sweep pool set, check range-constrained HTF tap
  reclaim mode → displacement on reclaim itself
  LPS mode → nearest eligible in-range pivot above reclaim close or ceiling
    next 12 bars require first displacement cross, cancel lower low
    freeze leg midpoint, next configured retest window require bullish close
    strictly above extreme and at/below midpoint with low at/below midpoint
  claim HTF location at confirmation, check SMT centered on actual extreme
  wait until end ≥ extreme opening + (radius+1)×300, cancel lower low
  if delayed require bullish close above floor and ≤ midpoint (reclaim mode ceiling)
  TP1 ceiling when valid, final first external target above ceiling
  1.5–2.0 height projection is display only, unavailable SMT fallback is manual
```

**Targets and pricing.** Untaken known internal highs may supply TP1. Candidate opposing targets include unconsumed daily, completed session and HTF swing levels, untouched opposing HTF proximal edges and, for inversion only, local equal-high clusters. Sort by signed price, then Daily/H4/H1/Session/M5 and kind. Require targets beyond the actual close. The MM final target is structural. For a reversal, pad = max(1.5 spread, tick, 0.05 ATR, 0.000001 absolute reference). Signed SL = anchor − pad. TP1 defaults to min(final, reference + 2 distances) if its suggested value is outside (entry, final]. Invalid levels or less than 2R produce review. Preserve rounding and epsilon tests in plan and executable (institutional_strategies.py:29–65,152–193 and institutional_engine.py:387–419).

**State and freshness.** Rebuild both orientations from max(24, M5 count − 96). Each detector first uses a copy of owners. Sort resulting claims by timestamp and key, preserve earlier claims even on subsequent expiry. Same owner may reclaim its own IDs. Rank by live, live READY, completed check count and time. Expire older observation stages after 3600 s. Persist owner changes before exposing a plan. A scan cycle past the one-second adapter budget defers work. Reuse prior READY prices only when identity and evidence match (institutional_strategies.py:351–403 and institutional_adapter.py:15–end).

**Price refresh.** Signal age must be 0–180 seconds. Check post-signal M5 and optional M1 closes and stop wicks, current stop, target, midpoint and current drift ≤ max(half original distance, two spreads). Enforce asset and side restrictions and current stop percentage. Retain distinct REVIEW and EXPIRED outcomes (institutional_strategies.py:406–427).

## 5. Routing, lot size and exits

### 5.1 Shadow and strategy preparation

The installed standard configuration is USD 100 virtual capital, 0.5% risk, one position, three losses, USD 0.05 cost reserve and three-second polling. The account identity is intentionally withheld. Normal validation caps risk at 1%, allows polling 1–5 s and a daily count 1–10. The pipeline profile requires Elefin-Demo and uses 10% and a 0.50R spread limit. Strategy execution explicitly sets USD 100, 10%, USD 0.05, one and three. These are existing program settings, not recommendations (shadow_config.json:1–end, aurora_shadow.py:14–28,48–100 and aurora_strategy_execution.py:24–30).

```text
snapshot and ticket  [aurora_shadow.py 114–158,178–277]
  require bound demo/server/source, supported version and 15 s worker/server freshness
  iterate sorted symbol names, then original summary model order
  institutional models require scanner 3.2.0
  require LIVE row, observed quote and analysis ages 0..15 s, exact check count
  require identity, direction, positive plan, valid price order and no asset review
  require live raw time ahead of scanner by 0..15 s and signal age 0..180 s
  D ← d × (candidate entry − original SL)
  legacy ← old spread / old spread-to-ATR ratio × configured ratio ceiling
  if available clamp legacy to FX [0.10,0.15]D, gold [0.15,0.20]D,
    crypto [0.20,0.25]D, use test cap 0.50D in pipeline profile
  round both SL and TP down for long, up for short to contract tick
  check permitted side, actual price cap, positive risk/reward, spread,
    exit-side gaps ≥ max(tick, minimum broker distance), remaining gross RR ≥ 1.8
  budget ← virtual capital × risk percent / 100
  feasible(v) ← negative broker SL profit, loss + reserve ≤ budget and
    nonnegative margin ≤ min(free margin, virtual capital)
  require feasible(minimum), binary search greatest feasible minimum + k × step
    through volume maximum, re-evaluate final size and record estimated net RR
  shadow volume ← search result
  strategy demo volume ← broker minimum after successful validation
```

For confirmed strategy tickets, require exactly one matching candidate. Preserve original structural distance, SL, TP, contract, selected metadata and prior quote reference across final verification. Recheck institutional midpoint and aggressive inversion nearest-liquidity 2R at executable price. Auto execution applies the direction gate again, with a narrowly scoped explicit manual-confirmed exception. A shadow evaluation alone is not automatic authorization (aurora_strategy_execution.py:57–118, aurora_auto_demo.py:141–164,289–342).

### 5.2 Broker validation

- Require the same account/server, connected terminal identity and path, USD Elefin-Demo, terminal and account permissions, no other positions or orders at submission. Check quote validity, selection, volume step alignment, mode 1/4 for buy or 2/4 for sell, market plus SL/TP flags, acceptable execution mode, FOK if allowed or appropriate, otherwise IOC if supported. Refuse unsupported contracts (aurora_shadow_feed.py:84–92 and aurora_demo_execution.py:107–174).
- At current and adverse 5% reference prices, obtain native SL profit calculations. Require both negative. Risk = larger loss + USD 0.05 ≤ USD 10. Margin ≤ min(free, USD 100). Require stop and target gaps against max(stop,freeze) × point, correct signed distances, spread ≤ half original distance, absolute movement ≤ 5% of original distance, remaining gross RR ≥ 1.8. Price deviation = max(0,floor(0.05 distance / point)). GTC, omit explicit price for execution mode 2. Require order_check return code zero and recheck identity (aurora_demo_execution.py:19–26,188–240, aurora_strategy_execution.py:96–118).
- **Technical probe only.** From close side use buffer max((max(stops,freeze)+2) × point, 10 ticks, 2 spreads). Round SL outward, TP outward at 2R from executable entry. Minimum lot, separate once-only latch, 45-second supervised confirmation. The supervised strategy window is also 45 seconds (aurora_demo_execution.py:25,177–185,215–240,367–457 and aurora_strategy_execution.py:20,192–284).

### 5.3 Clicks, concurrency and recovery

1. Early evidence is restricted to the exact FORMING prefixes and no blocking reason. Five uses sweep end, 180 s, 0.75 ATR and 2R. Course4h uses sweep end, 900 s, 1 ATR and 3R. Flip uses later of shift and second sweep, 300 s, 1 ATR and 3R. The extension ceiling is at least two spreads. Reject an intervening or executable-side stop breach. Verify the timestamp, zone, extreme, missing confirmation, same contract, original protection, adverse observations, 5% quote envelope, stop cap and broker checks. A manual-confirmed offer requires a completed eligible but misaligned model. Keep the two offer types distinct (engine.py:141–159,182,230,264, early_desk.py:14–33,58–166, aurora_early_execution.py:12–83).
2. Offer TTL is 12 seconds. Use one sender. Manual request first, otherwise sorted eligible candidates. Signal hash includes identity, server, symbol, model, key, direction and signal time. Setup hash omits signal time. Early markers and institutional launch/POI markers add consumption constraints. Do not flatten these into a per-symbol flag (early_desk.py:14,101–end, aurora_shadow.py:129–130, aurora_strategy_execution.py:33–66, aurora_auto_demo.py:289–342).
3. Acquire mutual exclusion, confirm shadow idle, compare terminal and source, settle previous records and technical attempt. Only resume one known unattended protected exposure with a confirmed broker response (10009 or 10010). Pause new entries for outside exposure when idle. The loop polls every three seconds for 12 hours and stops at three verified negative net closes by observed IST date. Recheck deadline, loss count, shadow, identity, fresh snapshot, ticket, click expiry and IST day immediately before latching. No forced session-end closure (aurora_auto_demo.py:26–28,35–72,167–221,225–345).
4. Latch before the single send. Recheck permissions, flatness and demo identity. A terminal exception or uncertain result does not permit an automatic resend. Reconcile entry deals, position identifiers, open and pending records. Fetch linked history, deduplicate by ticket, order by milliseconds then ticket. An open fill must match side, allowed volume, both levels within half a tick, price order and risk. A verified close requires pure matched entry/exit history and balanced positive volumes within 1e−8. Compute volume-weighted entry/exit and sum profit, commission, swap and fee on linked deals. Mark unknown, pending, changed or unverified outcomes explicitly (aurora_demo_execution.py:249–346, aurora_strategy_execution.py:121–174, aurora_auto_demo.py:52–72).

### 5.4 Exit paths

- **Shadow.** Observe bid long or ask short. Stop at sampled price including gaps, credit target only at target. Subtract reserve from calculated cash P/L. A changed source, backward clock, stale position feed or gap over 30 s makes an open outcome unsafe to infer. Existing broker exposure, daily loss count and occupied cycle block new virtual positions. Track separate research MFE/MAE, up to 50 open observations, timeout at 24 hours (aurora_shadow.py:14–28,280–343,368–506).
- **Actual demo.** Initial broker SL and TP remain fixed. Existing code has no automatic partial, stop amendment or discretionary close path. The institutional advisory starts at the later quote/fill timestamp. Carry last processed bar times and protected sweep price. Simultaneous M1 events precede M5. Before TP1 check optional M1 distal then M5 protected close and distal close. An opposing M5 break can also end guidance after TP1. A terminal hard exit is sticky (aurora_auto_demo.py:225–263, institutional_management.py:7–34).
- **Guidance.** TP1 must be ahead of the actual fill. A closed M5 high in signed space or current position price reaching it proposes 30–50% partial and breakeven. For BOS require latest already known post-start high, previous close at/below it, current close higher and intervening confirmed post-start low. Advance protection only upward in signed space. At stage ≥1 move proposed stop only if low minus buffer improves it. Retain up to 40 deduplicated events. No broker lot split is performed (institutional_management.py:35–47).

## 6. Browser-only rules

SMT_Trading_Journal.html:280–291,316–417 defines a distinct discretionary planner. Initial maximum risk 1%, loss count 2, minimum RR 2. Course presets additionally cap risk at 1% and losses at three. Require valid directional price order, minimum RR, all rule boxes, appropriate bias/holding and acknowledgement, market checks and risk within cap, losses below limit, available storage and no busy transaction. Session and news checks expire after one hour or backward time and reset on pair/session change. Course plans require cost acknowledgement and zone phase. Simplified and Flip require exactly 3R within 0.001 and the saved minimum. Simplified uses London, New York or overlap and a two-pip minimum for recognized FX (JPY quote pip 0.01, otherwise 0.0001), with optional equilibrium check. Course4h requires H4 and M15. Flip verifies chosen M1 or M5 direction. Other non-institutional personal plans require H4, H1, M15, M5, M1 mapping and aligned M5/M1. Institutional planner requires mapped M5 and selected direction. Preserve the guide scenarios and grades in the browser rule index below.

Journal fields may be absent for manually recorded trades. The price planner's stricter gates do not retroactively reject such records. Preserve edit semantics, snapshot modifications, closed-trade coverage and the separation of recorded P/L and R (SMT_Trading_Journal.html:430–502).

### Planner decision table

|Condition|Outcome|SMT_Trading_Journal.html|
|---|---|---|
|Wait selected, no holding plan or M15 opposes the personal selection|No transfer|331–335|
|H4 consolidation|Range model, quick hold and acknowledgement only|336,340|
|H4 opposes chosen side|Quick hold with acknowledgement and aligned H1/M15, exclude range|337|
|H4 and M15 agree but H1 differs|Quick hold, exclude range|338|
|H4/H1/M15 all agree|Trend eligible, runner needs all three, Daily disagreement is contextual|339–344|
|Course presets|Fixed target and aligned M15, acknowledge mapped H1/H4 conflict, Course4h cannot oppose H4|347–364|
|Reversal preset|Direction and non-wait holding plus mapped M5, no universal H4 veto|366,369|
|Grade|Institutional Unrated, aligned course A otherwise B, five trend A+, other trend A, remaining B|367|
|Optional course15 swing bounds|Both absent skips. Otherwise require high > low > 0, price within bounds and strictly in correct half|377|

Context proximity uses max(0.25 × timeframe ATR20, 2 spreads). Registry context frames are H4, H1, M15 and M5, four zones per side (market_context.py:12–15,50–123,160–176). The planner's manual confirmation never changes the historical scanner evidence.

## 7. Exact reference tables

### Profile constants and membership

The following tables are extracted from syntax without importing the trading modules. They record literal values and expressions in the audited source. A symbol label is not a substitution rule.

|Source|Name|Value or expression|
|---|---|---|
|markets.py:18|ASSET_CLASSES|`frozenset(('gold', 'forex', 'crypto', 'us_equity', 'equity', 'other'))`|
|markets.py:19|FIAT|`frozenset(('USD', 'EUR', 'GBP', 'JPY', 'CHF', 'AUD', 'NZD', 'CAD', 'CNH', 'CNY', 'SEK', 'NOK', 'DKK', 'SGD', 'HKD', 'ZAR', 'MXN', 'TRY', 'PLN', 'CZK', 'HUF', 'INR', 'BRL', 'THB', 'ILS', 'RUB', 'KRW'))`|
|markets.py:22|CRYPTO|`frozenset(('BTC', 'ETH', 'LTC', 'XRP', 'BCH', 'SOL', 'ADA', 'DOT', 'DOGE', 'BNB', 'AVAX', 'LINK'))`|
|markets.py:26|US_TICKERS|`('AMD', 'MSFT', 'INTC', 'NVDA')`|
|markets.py:27|CAPS|`{'gold': 0.3, 'forex': 0.3, 'crypto': 0.4, 'us_equity': 2.0, 'equity': 2.0, 'other': None}`|
|markets.py:29|SPREAD_ATR_LIMITS|`{'gold': 0.35, 'forex': 0.3, 'crypto': 0.5, 'us_equity': 0.3, 'equity': 0.3, 'other': None}`|
|markets.py:31|UTC|`timezone.utc`|
|markets.py:32|IST|`timezone(timedelta(hours=5, minutes=30), 'IST')`|
|aurora.py:24|VERSION|`'3.2.0'`|
|aurora.py:27|STOP|`threading.Event()`|
|aurora.py:38|CONFIG|`{'watchlist_mode': 'market_watch', 'custom_symbols': [], 'focus_symbol': 'XAUUSD', 'symbols': {}, 'poll_seconds': 3, 'stale_seconds': 45, 'market_watch_refresh_seconds': 30, 'history_bars': 500, 'max_symbols': 100, 'max_history_calls_per_poll': 24, 'reconcile_seconds': 900, 'terminal_path': '', 'sound': False, 'asset_overrides': {}}`|
|aurora.py:45|MODE_FIELDS|`{'watchlist_mode', 'custom_symbols', 'focus_symbol'}`|
|aurora.py:46|CONTROL_FIELDS|`MODE_FIELDS &#124; {'institutional'}`|
|aurora.py:47|NATIVE_TF|`{'1m': 'M1', '5m': 'M5', '15m': 'M15', '1H': 'H1', '4H': 'H4', 'Daily': 'D1'}`|
|institutional_engine.py:12|NAMES|`{'mm': '5m Market Maker Buy/Sell', 'ifvg': '5m Sweep + iFVG / Breaker', 'wyckoff': '5m Wyckoff + SMT'}`|
|institutional_engine.py:18|DEFAULTS|`dict(enabled=list(NAMES), bypass_killzone=False, crypto_bypass=True, inversion_mode='retest', wyckoff_mode='lps', smt_mode='strict', twin_overrides={}, pivot_bars=3, eq_pct=0.05, eq_atr=0.25, min_gap_atr=0.15, location_bars=12, displacement_atr=0.7, retest_bars=12, smt_window=3, tight_ifvg_stop=False, broker_utc_offset_minutes=None, distal_m1=False)`|
|institutional_engine.py:117|WINDOWS|`(('Asia', 0, 360), ('London', 420, 540), ('New York', 750, 900))`|
|institutional_strategies.py:11|MAX_SWEEP_AGE|`96`|
|institutional_strategies.py:12|SIGNAL_TTL|`180`|
|market_context.py:12|CONTEXT_TFS|`('4H', '1H', '15m', '5m')`|
|market_context.py:13|ACTIVE_STAGES|`{'WATCH', 'FORMING', 'READY', 'REVIEW'}`|
|market_context.py:14|ZONE_LIMIT_PER_SIDE|`4`|
|market_context.py:15|PROXIMITY_RULE|`'max(0.25 × 20-bar timeframe ATR, 2 × current spread)'`|
|strategy_alignment.py:7|ALIGNMENT_POLICY|`'strategy-specific-context-v1'`|
|strategy_alignment.py:8|MODEL_TIMEFRAMES|`{'five': ('5m', '1m'), 'volume': ('15m', '5m'), 'course15': ('15m', '15m'), 'course4h': ('4H', '15m'), 'flip': ('15m', '5m')}`|
|strategy_alignment.py:15|CONFIRMED_MODELS|`{'five': 6, 'volume': 5, **{m: len(r) for m, r in INSTITUTIONAL_RULES.items()}}`|
|strategy_alignment.py:16|ALIGNMENT_REVIEW|`'Strategy context and execution directions are not aligned. Manual execution only.'`|
|strategy_alignment.py:17|COUNTERTREND_REVIEW|`'Pattern detected against 4H direction. Countertrend review only.'`|
|strategy_alignment.py:18|SPREAD_REVIEW|`'Current spread is large relative to recent 1m volatility, or volatility is unavailable. Verify costs and broker conditions before considering this pattern.'`|
|early_desk.py:14|TTL|`12`|
|early_desk.py:15|EXECUTOR_VERSION|`'4.4.0'`|
|early_desk.py:26|MODELS|`{'five': (5, 6), 'course4h': (4, 5), 'flip': (5, 6)}`|
|early_desk.py:27|STATE_FILE|`'EARLY_DESK_STATE.json'`|
|early_desk.py:28|PREFIXES|`{'five': ('5m CHoCH confirmed', 'Separate 5m BOS confirmed', 'BOS impulse-extreme candle mapped', 'Origin OB retested', '1m sweep with reclaim confirmed'), 'course4h': ('4H direction and origin zone mapped', '4H zone touched by 15m price', '15m market shift after HTF touch', '15m sweep after market shift'), 'flip': ('15m direction and origin POI mapped', 'First sweep at 15m POI', 'Intervening reaction pivot (flip proxy)', 'Second sweep of first extreme', 'Aligned 5m market shift after second sweep')}`|
|early_desk.py:33|HEX|`re.compile('^[0-9a-f]{24}$')`|
|aurora_early_execution.py:12|TTL_BY_MODEL|`{'five': 180, 'course4h': 900, 'flip': 300}`|
|aurora_early_execution.py:13|MISSING|`{'five': 'Later directional 1m close outside OB', 'course4h': 'Return to shift-origin zone', 'flip': 'Return to shift-origin proxy zone; exact flip remains discretionary'}`|
|aurora_shadow.py:13|IST|`timezone(timedelta(hours=5, minutes=30))`|
|aurora_shadow.py:14|MODELS|`{'five': 6, 'volume': 5, **{m: len(r) for m, r in INSTITUTIONAL_RULES.items()}}`|
|aurora_shadow.py:15|FRESH|`15`|
|aurora_shadow.py:16|MAX_GAP|`30`|
|aurora_shadow.py:17|CONTEXT_POLICY|`'context-advisory-v1'`|
|aurora_shadow.py:18|SUPPORTED_SCANNER_VERSIONS|`('3.1.7', '3.1.8', '3.1.9', '3.2.0')`|
|aurora_shadow.py:19|EXECUTION_POLICY|`'adaptive-spread-remaining-rr-v1'`|
|aurora_shadow.py:21|SPREAD_BANDS|`{'forex': (0.1, 0.15), 'gold': (0.15, 0.2), 'crypto': (0.2, 0.25)}`|
|aurora_shadow.py:22|MIN_RR|`1.8`|
|aurora_shadow.py:23|TEST_PROFILE|`'demo-pipeline-test-v1'`|
|aurora_shadow.py:24|TEST_RISK_PERCENT|`10.0`|
|aurora_shadow.py:25|TEST_SPREAD_R|`0.5`|
|aurora_shadow.py:26|TEST_EXECUTION_POLICY|`'demo-test-spread-remaining-rr-v1'`|
|aurora_shadow.py:27|RESEARCH_MAX_OPEN|`50`|
|aurora_shadow.py:28|RESEARCH_MAX_SECONDS|`86400`|
|aurora_demo_execution.py:19|VERSION|`'4.1.0'`|
|aurora_demo_execution.py:20|FRESH|`15`|
|aurora_demo_execution.py:21|RISK|`10.0`|
|aurora_demo_execution.py:22|RESERVE|`0.05`|
|aurora_demo_execution.py:23|MARGIN_CAP|`100.0`|
|aurora_demo_execution.py:24|MIN_RR|`1.8`|
|aurora_demo_execution.py:25|CONFIRM_SECONDS|`45`|
|aurora_demo_execution.py:26|SCANNERS|`('3.1.7', '3.1.8', '3.1.9', '3.2.0')`|
|aurora_strategy_execution.py:18|VERSION|`'4.2.0'`|
|aurora_strategy_execution.py:20|CONFIRM|`45`|
|aurora_strategy_execution.py:21|POLICY|`'supervised-demo-strategy-v1'`|
|aurora_auto_demo.py:24|VERSION|`EXECUTOR_VERSION`|
|aurora_auto_demo.py:26|SESSION_SECONDS|`12 * 60 * 60`|
|aurora_auto_demo.py:27|POLL|`3`|
|aurora_auto_demo.py:28|MODE|`'unattended-demo-v1'`|

### Browser checklist data

These are manual prompts. Their wording does not replace the algorithm in sections 3 and 4.

**course15** · SMT_Trading_Journal.html:281

1. 15m trend and BOS mapped — Identify the swing high/low that defines the current 15m dealing range; trade with the 15m trend.
2. Pullback to correct half of range — Long: discount below the midpoint. Short: premium above the midpoint.
3. Available liquidity identified — Long: lows below nearer demand; short: highs above nearer supply. Identify inducement before entering.
4. Sweep-origin zone validated — The intended 15m zone previously swept liquidity and displaced to break structure; wait for relevant intervening liquidity to be cleared and price to reach that zone.
5. Zone-edge limit and protective stop planned — Set the limit at the chosen zone edge (optional 5m refinement); stop beyond the zone with spread room; full 3R target. No trailing or partials.

**course4h** · SMT_Trading_Journal.html:282

1. 4H trend and dealing range mapped — Mark HH/HL or LH/LL and the protected swing. The broader structure must remain valid.
2. 4H pullback reaches aligned zone — In a bullish 4H use demand; in bearish 4H use supply. Identify near versus extreme zone and do not chase a fresh BOS.
3. 15m market shift confirmed — At the HTF zone, the opposing 15m protected swing is broken toward the 4H direction.
4. 15m liquidity sweep confirmed — Look for a sweep and sharp rejection; both the market shift and sweep must be present.
5. Return to market-shift origin zone — Wait for the 15m supply/demand zone that caused the shift; manual or edge limit entry. Stop outside zone, target 3R or nearest opposing zone.

**flip** · SMT_Trading_Journal.html:283

1. 15m trend, range and pullback mapped — Identify near and extreme supply/demand and the available inducement liquidity.
2. Price reaches 15m POI; first sweep — On chosen execution timeframe, price sweeps inducement and sharply rejects.
3. Failed reaction / flip identified — Opposing zone reacts but fails to extend the prior trend; identify the flip zone.
4. Flip-zone liquidity swept — A second sweep of the local extreme forms the flip + sweep zone.
5. Market shift confirmed — A structural shift toward the planned direction occurs after the flip + sweep.
6. Return to flip + sweep zone — Wait for a retest, plan zone-edge entry and stop beyond the zone. Target 3R; avoid chasing.

**five** · SMT_Trading_Journal.html:284

1. CHoCH confirmed — A candle closed through the opposing protected structure.
2. Separate BOS confirmed — A later structural break confirmed the new direction; not the same break as CHoCH.
3. Origin order block identified — Use the candle at the relevant impulse extreme; mark its high and low on your chart.
4. Price retraced to that order block — Do not substitute a random zone or chase the BOS.
5. 1m liquidity sweep after retracement — A local high was swept for a short, or local low for a long, with rejection.
6. Directional close outside OB — Red close below the lower OB boundary for short; green close above the upper boundary for long.

**retest** · SMT_Trading_Journal.html:285

1. Directional structure confirmed — A valid BOS agrees with the planned direction.
2. Relevant zone identified — BOS-origin OB, FVG or broken structural level identified on the chart.
3. Price retested the zone — Wait for the actual retracement, not a late market entry.
4. LTF rejection confirmed — A completed directional candle confirms acceptance away from the zone.

**volume** · SMT_Trading_Journal.html:286

1. Directional BOS confirmed — Price has closed through the relevant structure in the planned direction.
2. No valid zone retracement — The continuation model is being used instead of pretending the five-star sequence occurred.
3. Elevated chart volume verified — Compare available candle volume with a recent baseline; gold volume may be tick-based. If volume is unavailable, skip this model.
4. Displacement confirms direction — A closed directional candle supports continuation, not merely a long wick.
5. Entry is not chasing — Planned entry is close enough to the break, with a valid structural stop and reward/risk.

**range** · SMT_Trading_Journal.html:287

1. Range boundary identified — 4H consolidation and a defined high/low range.
2. Boundary liquidity swept — Price takes the relevant boundary and rejects it.
3. LTF structure confirms direction — A completed CHoCH/BOS and displacement support the intended side.
4. Target remains within range — Confirm a realistic target and invalidation rather than assuming a trend breakout.

**mm** · SMT_Trading_Journal.html:289

1. Original consolidation and directional exit — Verify the completed closed-candle condition and the current chart.
2. Two engineered liquidity swings — Verify the completed closed-candle condition and the current chart.
3. Unspent HTF location — Verify the completed closed-candle condition and the current chart.
4. Liquidity sweep reclaimed — Verify the completed closed-candle condition and the current chart.
5. 5m CHoCH and fresh discount/premium zone — Verify the completed closed-candle condition and the current chart.
6. Closed 5m zone retest — Verify the completed closed-candle condition and the current chart.
7. Gatekeeper and structural price plan — Verify the completed closed-candle condition and the current chart.

**ifvg** · SMT_Trading_Journal.html:289

1. Liquidity pool identified — Verify the completed closed-candle condition and the current chart.
2. Liquidity sweep reclaimed — Verify the completed closed-candle condition and the current chart.
3. Unmitigated opposing zone — Verify the completed closed-candle condition and the current chart.
4. 5m body-close inversion — Verify the completed closed-candle condition and the current chart.
5. Selected entry mode confirmed — Verify the completed closed-candle condition and the current chart.
6. Gatekeeper and structural price plan — Verify the completed closed-candle condition and the current chart.

**wyckoff** · SMT_Trading_Journal.html:289

1. Range with two tests of each boundary — Verify the completed closed-candle condition and the current chart.
2. HTF location and range sweep — Verify the completed closed-candle condition and the current chart.
3. Spring / UTAD reclaim — Verify the completed closed-candle condition and the current chart.
4. Closed 5m directional confirmation — Verify the completed closed-candle condition and the current chart.
5. Selected entry mode confirmed — Verify the completed closed-candle condition and the current chart.
6. SMT confirmation — Verify the completed closed-candle condition and the current chart.
7. Gatekeeper and structural price plan — Verify the completed closed-candle condition and the current chart.

### Boundary and comparison index

Use these expressions as a cross-check for replay fixtures. Each item is a source condition in its original function, not an independent eligibility rule. The order and nesting in the cited file govern short circuits and alternate branches. A checked requirement must hold. A branch condition selects its own body. Intervals shown as range(a,b) exclude b. The prose above gives the effects.

#### engine.py:20–22 · atr

- L21 branch `len(bars) < 2`

#### engine.py:25–31 · sweep

- L26 branch `i < n`
- L30 branch `d * (extreme - level) < 0 and d * (b['c'] - level) > 0`

#### engine.py:33–39 · pivot_at

- L34 branch `i < 2 * n`
- L37 branch `all((b['h'] > x['h'] for x in bars[j - n:j])) and all((b['h'] >= x['h'] for x in bars[j + 1:j + n + 1]))`
- L38 branch `all((b['l'] < x['l'] for x in bars[j - n:j])) and all((b['l'] <= x['l'] for x in bars[j + 1:j + n + 1]))`

#### engine.py:47–84 · structure

- L51 branch `not trend and len(highs) >= 2 and (len(lows) >= 2)`
- L52 branch `highs[-1]['p'] > highs[-2]['p'] and lows[-1]['p'] > lows[-2]['p']`
- L53 branch `highs[-1]['p'] < highs[-2]['p'] and lows[-1]['p'] < lows[-2]['p']`
- L54 branch `not trend or i < 1`
- L59 branch `is_shift`
- L61 branch `origin is None`
- L67 branch `not target or (target['kind'], target['i']) in used`
- L68 branch `shift is not None and target['t'] < shift`
- L72 branch `not pb or not crosses(b, d, target['p']) or crosses(prev, d, target['p'])`
- L74 branch `not origin`
- L80 branch `bos`
- L82 branch `hi > lo`

#### engine.py:108–119 · levels

- L110 branch `extreme is not None`
- L113 branch `min_tick > 0`
- L115 branch `abs(ticks - round(ticks)) < 1e-07`
- L118 branch `dist <= 0 or sl <= 0 or entry + d * dist * rr <= 0`

#### engine.py:121–136 · fresh_market

- L123 branch `c['stage'] in ('EXPIRED', 'INVALIDATED')`
- L124 branch `not c.get('entry')`
- L128 branch `any((b['l'] <= sl if d == 1 else b['h'] >= sl for b in after)) or d * (px - sl) <= 0`
- L130 branch `at - t > ttl`
- L131 branch `abs(px - e) > max(volatility * (1.0 if limit else 0.65), quote['spread'] * 2)`
- L134 branch `cap is None or c['stop_pct'] > cap`

#### engine.py:141–158 · early_evidence

- L145 branch `not 0 <= now - anchor <= ttl`
- L148 branch `abs(px - edge(z, d)) > max(a * extension, quote['spread'] * 2)`
- L150 branch `not l`
- L151 branch `d * (close_side - l['sl']) <= 0 or any((d * (b['l' if d == 1 else 'h'] - l['sl']) <= 0 for b in bars if b['end'] > anchor))`

#### engine.py:160–183 · five

- L162 branch `not e or e['shift'] is None`
- L164 branch `e['t'] < bars[0]['t']`
- L165 branch `now - e['t'] > 21600`
- L168 branch `b['t'] < e['t']`
- L169 branch `invalid(b, z, d)`
- L170 branch `hit is None and touch(b, z)`
- L171 branch `hit is not None and sw is None and (b['end'] >= hit) and (b['end'] - hit <= 1800) and touch(b, z)`
- L174 branch `sw and b['end'] > sw['t'] and beyond(b, z, d)`
- L177 branch `not l`
- L179 branch `abs(b['c'] - edge(z, d)) > max(a * 0.75, quote['spread'] * 2)`
- L181 branch `hit and now - hit > 1800`

#### engine.py:185–208 · simple

- L187 branch `not e`
- L189 branch `e['t'] < bars[0]['t']`
- L190 branch `now - e['t'] > 86400`
- L195 branch `discount`
- L196 branch `origin_sweep`
- L197 branch `not discount or not origin_sweep`
- L201 branch `b['t'] < e['t']`
- L202 branch `invalid(b, z, d)`
- L204 branch `touch(b, z) and swept`

#### engine.py:210–231 · three

- L212 branch `not e`
- L214 branch `e['t'] < bars[0]['t']`
- L215 branch `now - e['t'] > 7 * 86400`
- L217 branch `not touched`
- L219 branch `any((invalid(b, z, d) for b in bars if b['t'] >= touched['t']))`
- L221 branch `not sh`
- L224 branch `b['t'] < sh['t']`
- L225 branch `invalid(b, sz, d)`
- L226 branch `sw is None`
- L227 branch `sw and b['t'] >= sw['t'] and touch(b, sz)`

#### engine.py:233–265 · flip

- L235 branch `not e`
- L237 branch `e['t'] < bars[0]['t']`
- L238 branch `now - e['t'] > 86400`
- L241 branch `b['t'] < e['t']`
- L242 branch `invalid(b, z, d)`
- L243 branch `first is None`
- L244 branch `touch(b, z)`
- L246 branch `first`
- L248 branch `reaction is None`
- L251 branch `reaction`
- L252 branch `reaction and second is None and (b['t'] >= reaction['known']) and touch(b, z)`
- L254 branch `sw and d * (sw['extreme'] - first['extreme']) < 0`
- L255 branch `second and sh is None`
- L258 branch `sh and b['t'] >= sh['t']`
- L260 branch `invalid(b, sz, d)`
- L261 branch `touch(b, sz)`

#### engine.py:267–281 · volume

- L269 branch `not e`
- L271 branch `now - e['t'] > 300`
- L272 branch `len(prev) < 20 or not all((x['v'] > 0 for x in prev)) or b['v'] <= 0`
- L274 branch `rv < 1.5`
- L276 branch `a <= 0 or body(b, d) < a * 0.65 or body(b, d) < rng(b) * 0.6`
- L277 branch `d * (b['c'] - e['level']) > a * 0.8`

#### engine.py:303–334 · analyze

- L304 branch `any((len(data.get(tf, [])) < 100 for tf in TF))`
- L314 branch `c['stage'] == 'READY' and quote.get('review_required')`
- L316 branch `c['stage'] == 'READY' and spread_limit is not None and (spread_atr is None or spread_atr > spread_limit)`
- L318 branch `c['stage'] == 'READY' and quote.get('trade_mode') in (0, 3)`
- L320 branch `c['stage'] == 'READY' and (quote.get('trade_mode') == 1 and c['d'] < 0 or (quote.get('trade_mode') == 2 and c['d'] > 0))`
- L325 branch `c['stage'] == 'READY' and c['model'] in CONFIRMED_MODELS and (not c['alignment']['aligned'])`

#### institutional_engine.py:26–43 · settings

- L27 branch `raw is None`
- L28 branch `not isinstance(raw, dict) or set(raw) - set(DEFAULTS)`
- L30 branch `not isinstance(c['enabled'], list) or not set(c['enabled']) <= set(NAMES)`
- L33 branch `type(c[k]) is not bool`
- L35 branch `c[k] not in allowed`
- L37 branch `type(c[k]) is not int or not lo <= c[k] <= hi`
- L39 branch `type(c[k]) not in (int, float) or not math.isfinite(c[k]) or (not lo <= c[k] <= hi)`
- L40 branch `c['broker_utc_offset_minutes'] is not None and (type(c['broker_utc_offset_minutes']) is not int or abs(c['broker_utc_offset_minutes']) > 840)`
- L42 branch `not isinstance(tw, dict) or any((not isinstance(k, str) or not isinstance(v, dict) or set(v) != {'symbol', 'inverse'} or (not isinstance(v['symbol'], str)) or (not v['symbol']) or (type(v['inverse']) is not bool) for k, v in tw.items()))`

#### institutional_engine.py:75–101 · zones

- L84 branch `i >= 2 and bs[i - 2]['end'] == bs[i - 1]['t'] and (bs[i - 1]['end'] == b['t']) and (a[i] > 0) and (b['l'] - bs[i - 2]['h'] >= cfg['min_gap_atr'] * a[i]) and (b['l'] > bs[i - 2]['h'])`
- L86 branch `i < 2 or not disp(b, a[i], cfg)`
- L88 branch `not highs or not bs[i - 1]['c'] <= highs[-1]['p'] < b['c']`
- L90 branch `origin is not None and all((x['c'] >= x['o'] for x in bs[origin + 1:i]))`
- L98 branch `z['touch_t'] is None and overlap(b, z)`
- L99 branch `b['c'] < lo if d == 1 else b['c'] > hi`

#### institutional_engine.py:108–114 · offset_seconds

- L109 branch `cfg['broker_utc_offset_minutes'] is not None`
- L111 branch `type(v) not in (int, float) or not math.isfinite(v)`

#### institutional_engine.py:125–139 · session_pools

- L126 branch `offset is None`
- L133 branch `start <= minute < end`
- L137 branch `now >= e and len(bs) == (end - start) // 5 and (bs[0]['t'] - offset == a) and all((y['t'] - x['t'] == 300 for x, y in zip(bs, bs[1:])))`

#### institutional_engine.py:186–196 · pools

- L191 branch `other`
- L193 branch `day`

#### institutional_engine.py:205–217 · sweep_sequence

- L211 branch `p['available_t'] <= bars[start]['t'] and extreme < p['p'] < close`
- L214 branch `not matches`

#### institutional_engine.py:232–253 · valid_sweep_evidence

- L237 branch `type(d) is not int or d not in (-1, 1) or (not isinstance(e, dict)) or (e.get('direction') != d)`
- L239 branch `not all((pos(e.get(k)) for k in ('extreme', 'extreme_t', 'reclaim_t', 'reclaim_close'))) or not pos(t)`
- L240 branch `e['extreme'] != c.get('sweepLevel') or not e['extreme_t'] < e['reclaim_t'] <= t`
- L242 branch `not isinstance(ps, list) or not ps or (not all((isinstance(p, dict) for p in ps)))`
- L244 branch `p.get('tf') not in ('5m', '1H', '4H', 'Daily', 'Session') or p.get('scope') != ('internal' if p.get('tf') == '5m' else 'external')`
- L245 branch `not isinstance(p.get('id'), str) or not p['id'] or (not isinstance(p.get('kind'), str)) or (not p['kind'])`
- L246 branch `not all((pos(p.get(k)) for k in ('level', 'origin_t', 'confirmed_t', 'breach_t', 'breach_end')))`
- L247 branch `not p['origin_t'] <= p['confirmed_t'] <= p['breach_t'] < p['breach_end'] <= e['reclaim_t']`
- L248 branch `not d * e['extreme'] < d * p['level'] < d * e['reclaim_close'] or p['breach_t'] > e['extreme_t']`
- L250 branch `any((e.get(k) != v for k, v in first.items()))`
- L251 branch `any((p['scope'] == 'external' for p in ps)) and first['scope'] != 'external'`
- L252 branch `c.get('model') == 'wyckoff' and (not any((p['tf'] == '5m' and p['kind'] == ('Range floor' if d == 1 else 'Range ceiling') and (p['level'] == c.get('range_sweep_level')) for p in ps)))`

#### institutional_engine.py:256–275 · touched_location

- L260 branch `z0['d'] != d`
- L262 branch `z['created'] > t or (z['invalid_t'] is not None and z['invalid_t'] <= t) or owners.get(z['id'], owner) != owner`
- L263 branch `z['touch_t'] is not None and z['touch_t'] < recent[0]['t'] and (z['id'] not in owners)`
- L264 branch `any((b['t'] >= z['created'] and b['c'] < z['lo'] for b in bars[:i + 1]))`
- L265 branch `not any((b['t'] >= z['created'] and overlap(b, z) for b in touch_bars))`
- L267 branch `any((b['t'] >= z['created'] and b['l'] <= z['lo'] for b in bars[:max(0, i - cfg['location_bars'] + 1)]))`
- L270 branch `day`
- L272 branch `owners.get(z['id'], owner) == owner and (not any((b['t'] >= day['end'] and b['l'] < day['l'] for b in bars[:max(0, i - cfg['location_bars'] + 1)]))) and any((b['t'] >= day['end'] and b['l'] <= day['l'] <= b['h'] for b in touch_bars))`

#### institutional_engine.py:288–295 · valid_context_zone

- L290 branch `not isinstance(z, dict) or z.get('d') != d or z.get('tf') not in ('1H', '4H', 'Daily')`
- L291 branch `not all((type(z.get(k)) in (int, float) and math.isfinite(z[k]) and (z[k] > 0) for k in ('lo', 'hi', 't', 'created')))`
- L292 branch `z['created'] <= z['t'] or z['created'] > c.get('signal_t', 0)`
- L293 branch `not isinstance(z.get('id'), str) or z['id'] not in (c.get('poi_ids') or [])`
- L294 branch `z['tf'] == 'Daily'`

#### institutional_engine.py:349–364 · resolve_twin

- L351 branch `symbol in cfg['twin_overrides']`
- L359 branch `len(matches) == 1`
- L360 branch `len(matches) > 1`
- L361 branch `base in ('EURUSD', 'XAUUSD')`
- L363 branch `len(matches) == 1`

#### institutional_engine.py:367–384 · smt

- L368 branch `not twin`
- L372 branch `not prior or not extreme < prior[-1]['p']`
- L375 branch `not tb`
- L377 branch `ts not in by_time or not match`
- L380 branch `asof < ts + window + 300`
- L381 branch `any((t not in by_time for t in range(ts - window, ts + window + 1, 300)))`
- L383 branch `not baseline`

#### institutional_engine.py:387–419 · executable

- L393 branch `model not in NAMES or c.get('institutional') is not True or c.get('stage') != 'READY' or (type(c.get('d')) is not int) or (c['d'] not in (-1, 1))`
- L394 branch `c.get('checks') != list(RULES[model])`
- L395 branch `any((type(g.get(k)) is not bool for k in ('location', 'session', 'sweep', 'body_close')))`
- L396 branch `not g.get('sweep') or not g.get('body_close') or g.get('approved') is not True or (sum((g[k] for k in ('location', 'session', 'sweep', 'body_close'))) != g.get('completed')) or (g['completed'] < 3) or (g.get('total') != 4)`
- L399 branch `not g.get('location')`
- L400 branch `model == 'wyckoff' and (c.get('smtConfirmed') is not True or c.get('smtStatus') != 'confirmed' or c.get('smtTwinOnline') is not True)`
- L401 branch `not isinstance(c.get('launch_id'), str) or not re.fullmatch('sweep:\\d+:[-]?1', c['launch_id']) or c.get('key') != model + ':' + c['launch_id']`
- L402 branch `not isinstance(c.get('poi_ids'), list) or not c['poi_ids'] or any((not isinstance(x, str) or not x for x in c['poi_ids']))`
- L403 branch `not all((type(c.get(k)) in (int, float) and math.isfinite(c[k]) and (c[k] > 0) for k in ('entry', 'sl', 'tp', 'signal_t', 'tp1', 'sweepLevel', 'stop_buffer')))`
- L404 branch `not valid_context_zone(c) or not valid_sweep_evidence(c)`
- L406 branch `c['context_zone']['created'] > ev['breach_t']`
- L407 branch `not all((type(c.get(k)) in (int, float) and math.isfinite(c[k]) and (c[k] > 0) for k in ('confirmation_level', 'confirmation_t', 'confirmation_close')))`
- L408 branch `not ev['reclaim_t'] <= c['confirmation_t'] <= c['signal_t'] or c['d'] * (c['confirmation_close'] - c['confirmation_level']) <= 0`
- L410 branch `not isinstance(target, dict) or target.get('p') != c['tp'] or target.get('tf') not in ('5m', '1H', '4H', 'Daily', 'Session') or (not isinstance(target.get('kind'), str))`
- L411 branch `not all((type(target.get(k)) in (int, float) and math.isfinite(target[k]) and (target[k] > 0) for k in ('origin_t', 'confirmed_t'))) or not target['origin_t'] <= target['confirmed_t'] <= c['signal_t']`
- L412 branch `type(c.get('stop_anchor')) not in (int, float) or not math.isfinite(c['stop_anchor']) or c['stop_anchor'] <= 0`
- L413 branch `c['d'] * (c['stop_anchor'] - c['sweepLevel']) < 0 or not math.isclose(c['sl'], c['stop_anchor'] - c['d'] * c['stop_buffer'], rel_tol=1e-10, abs_tol=1e-10)`
- L414 branch `model != 'ifvg' and c['stop_anchor'] != c['sweepLevel']`
- L415 branch `model == 'mm' and (target.get('scope') != 'structural' or target.get('tf') != '5m' or c.get('ocTarget') != c['tp'])`
- L416 branch `model == 'wyckoff' and (target.get('scope') != 'external' or target.get('tf') == '5m')`
- L417 branch `model == 'ifvg' and target.get('scope') not in ('external', 'internal cluster')`

#### institutional_strategies.py:29–65 · plan

- L33 branch `isinstance(session, tuple)`
- L37 branch `location and location['kind'] in ('OB', 'FVG') and any((b['t'] >= location['created'] and b['c'] < location['lo'] for b in bs[:i + 1]))`
- L39 branch `not c['gatekeeper']['approved']`
- L41 branch `not claim(owners, ids, owner)`
- L46 branch `target is None or not dist > 0 or target <= ref or (d * stop <= 0) or (d * target <= 0)`
- L55 branch `r < 2 - 1e-09`
- L57 branch `len(c['checks']) == len(RULES[c['model']]) - 1`
- L58 branch `not location`
- L63 branch `not executable({**c, 'smtTwinOnline': True})`

#### institutional_strategies.py:81–107 · oc_before

- L87 iterate `range(s - 3, max(5, s - 85), -1)`
- L89 branch `hi - lo > 1.8 * atr[end] or atr[end] <= 0 or (not all((y['t'] - x['t'] == 300 for x, y in zip(window, window[1:]))))`
- L91 branch `br is None`
- L93 branch `len(hs) >= 2 and hs[-1]['p'] < hs[-2]['p'] and (hs[-2]['p'] < hi) and all((b['c'] < hi for b in bs[br:s]))`
- L95 branch `offset is not None`
- L99 branch `t % 86400 < 21600`
- L101 branch `len(rows) != 72 or rows[0][1]['t'] - offset != day * 86400 or any((y[1]['t'] - x[1]['t'] != 300 for x, y in zip(rows, rows[1:])))`
- L104 branch `br is None`
- L106 branch `len(hs) >= 2 and hs[-1]['p'] < hs[-2]['p'] and (hs[-2]['p'] < hi) and all((b['c'] < hi for b in bs[br:s]))`

#### institutional_strategies.py:110–149 · mm

- L114 branch `not oc`
- L119 branch `loc`
- L121 branch `not loc`
- L123 iterate `range(s, limit)`
- L125 branch `j > s and v['l'] < sw['extreme']`
- L126 branch `v['c'] > level and (j == s or bs[j - 1]['c'] <= level) and disp(v, atr[j], cfg)`
- L127 branch `shift is None`
- L133 branch `not zs`
- L136 branch `not claim(owners, [loc['id'], zone['id']], owner)`
- L139 iterate `range(shift + 1, min(len(bs), shift + cfg['retest_bars'] + 1))`
- L141 branch `v['c'] < zone['lo'] or v['l'] < sw['extreme']`
- L142 branch `overlap(v, zone) and v['c'] >= zone['hi'] and (v['c'] > v['o']) and (v['c'] <= mid)`

#### institutional_strategies.py:152–180 · external_targets

- L160 branch `p > ref`
- L162 branch `day and (not any((b['t'] >= day['end'] and b['h'] > day['h'] for b in history)))`
- L170 branch `z['d'] != -d or z['created'] > cutoff or (z['invalid_t'] is not None and z['invalid_t'] <= cutoff)`
- L172 branch `z['touch_t'] is not None and z['touch_t'] <= cutoff or any((b['t'] >= z['created'] and b['h'] >= z['lo'] for b in history))`
- L174 branch `include_eq`
- L177 branch `any((abs(x['p'] - p['p']) <= max(abs(p['p']) * cfg['eq_pct'] / 100, atr * cfg['eq_atr']) for x in highs[:j]))`

#### institutional_strategies.py:194–204 · breaker_candidates

- L202 branch `s - 10 <= j < s and b['c'] > b['o'] and (not any((x['c'] > b['h'] for x in bs[j + 1:s])))`

#### institutional_strategies.py:207–246 · inversion

- L217 branch `not zs`
- L220 iterate `range(s, min(len(bs), s + 11))`
- L222 branch `j > s and b['l'] < sw['extreme']`
- L223 branch `b['c'] > z['hi'] and (j == s or bs[j - 1]['c'] <= z['hi']) and (b['c'] > b['o']) and (z['kind'] != 'Breaker' or disp(b, atr[j], cfg))`
- L224 branch `inv is None`
- L226 branch `not claim(owners, ids, owner)`
- L230 branch `entry_i is None`
- L231 iterate `range(inv + 1, min(len(bs), inv + 7))`
- L233 branch `b['c'] < z['lo']`
- L234 branch `overlap(b, z) and b['c'] >= z['lo'] and (b['c'] > b['o'])`
- L235 branch `entry_i is None`
- L241 branch `cfg['tight_ifvg_stop'] and ref - extreme > 2.5 * atr[entry_i]`
- L244 branch `cfg['inversion_mode'] == 'close' and c.get('stage') == 'READY' and (nearest is None or (nearest - ref) / (ref - d * c['sl']) < 2)`

#### institutional_strategies.py:249–258 · range_before

- L251 iterate `range(24, 7, -1)`
- L252 branch `s < length`
- L254 branch `not 0.5 * atr[s - 1] <= height <= 4 * atr[s - 1] or height <= 0 or any((y['t'] - x['t'] != 300 for x, y in zip(window, window[1:])))`
- L256 branch `len(low) >= 2 and low[-1] - low[0] >= 2 and (len(high) >= 2) and (high[-1] - high[0] >= 2) and (abs(window[-1]['c'] - window[0]['c']) <= 0.6 * height)`

#### institutional_strategies.py:261–348 · wyckoff

- L263 branch `r is None or bs[s]['l'] >= r['lo']`
- L269 branch `loc`
- L271 iterate `range(s, min(len(bs), s + 3))`
- L273 branch `b['l'] < extreme`
- L274 branch `extreme < r['lo'] - 1.5 * r['height']`
- L275 branch `b['c'] > r['lo']`
- L277 branch `reclaim is None`
- L284 branch `sw is None`
- L288 branch `not loc`
- L290 branch `loc and loc['created'] <= bs[s]['t']`
- L294 branch `not loc`
- L296 branch `cfg['wyckoff_mode'] == 'reclaim'`
- L298 branch `disp(bs[reclaim], atr[reclaim], cfg)`
- L302 iterate `range(reclaim + 1, min(len(bs), reclaim + 13))`
- L304 branch `v['l'] < extreme`
- L305 branch `v['c'] > level and bs[j - 1]['c'] <= level and disp(v, atr[j], cfg)`
- L306 branch `confirm_i is not None`
- L308 iterate `range(confirm_i + 1, min(len(bs), confirm_i + cfg['retest_bars'] + 1))`
- L310 branch `v['l'] < extreme`
- L311 branch `v['l'] <= mid and extreme < v['c'] <= mid and (v['c'] > v['o'])`
- L312 branch `confirm_i is None`
- L314 branch `cfg['wyckoff_mode'] == 'reclaim' or len(bs) > reclaim + 12`
- L317 branch `not claim(owners, [loc['id']], owner)`
- L319 branch `entry_i is None`
- L325 branch `status == 'offline' and cfg['smt_mode'] == 'fallback'`
- L331 branch `status != 'confirmed'`
- L340 branch `j is None`
- L341 branch `any((v['l'] < extreme for v in bs[entry_i:j + 1]))`
- L342 branch `j != entry_i`
- L345 branch `not (r['lo'] < v['c'] <= mid and v['c'] > v['o'])`

#### institutional_strategies.py:351–403 · scan

- L356 branch `len(data.get('5m', [])) < 100`
- L367 iterate `range(max(24, len(original) - MAX_SWEEP_AGE), len(original))`
- L370 branch `'wyckoff' in out`
- L373 branch `not ('mm' in out or 'ifvg' in out)`
- L375 branch `bs[i]['c'] <= bs[i]['l']`
- L377 branch `sw is None`
- L378 branch `'mm' in out`
- L379 branch `'ifvg' in out`
- L384 branch `not claim(owners, c['claim_ids'], owner)`
- L394 branch `items`
- L397 branch `c['stage'] in ('FORMING', 'CONTEXT', 'REVIEW') and asof - t > 3600`

#### institutional_strategies.py:406–427 · live_card

- L411 branch `c['stage'] not in ('READY', 'REVIEW', 'CONTEXT') or not t`
- L412 branch `not 0 <= now - t <= SIGNAL_TTL`
- L413 branch `c['stage'] != 'READY'`
- L416 branch `cfg['distal_m1']`
- L417 branch `zone and any((d * (b['c'] - (zone['lo'] if d == 1 else zone['hi'])) < 0 for b in after))`
- L418 branch `any((b['l'] <= c['sl'] if d == 1 else b['h'] >= c['sl'] for b in after)) or d * (px - c['sl']) <= 0`
- L419 branch `d * (c['tp'] - px) <= 0`
- L420 branch `c.get('discount_limit') is not None and d * (px - c['discount_limit']) > 0`
- L422 branch `abs(px - c['entry']) > max(0.5 * dist, quote['spread'] * 2)`
- L423 branch `quote.get('review_required') is not False or quote.get('trade_mode') in (0, 3) or (quote.get('trade_mode') == 1 and d == -1) or (quote.get('trade_mode') == 2 and d == 1)`
- L426 branch `cap is None or not 0 < stop_pct <= cap`

#### institutional_management.py:7–47 · advance

- L11 branch `state.get('hard_exit')`
- L14 branch `not tp1_valid`
- L16 branch `not state['events'] or state['events'][-1]['message'] != msg`
- L24 branch `v['t'] >= start and v['end'] > state['last_bar']`
- L26 branch `v['t'] >= start and v['end'] > state['last_m1']`
- L28 branch `tf == 0`
- L30 branch `state['trailStage'] == 0 and distal is not None and (v['c'] < distal)`
- L33 branch `v['c'] < d * state['protected']`
- L34 branch `state['trailStage'] == 0 and distal is not None and (v['c'] < distal)`
- L35 branch `tp1_valid and state['trailStage'] == 0 and (v['h'] >= target)`
- L38 branch `i < 1 or not high or high['t'] < start or (not b[i - 1]['c'] <= high['p'] < v['c'])`
- L40 branch `not lows`
- L42 branch `low > d * state['protected']`
- L43 branch `state['trailStage'] >= 1 and low - buffer > d * state['trailingSL']`
- L45 branch `tp1_valid and (not state['hard_exit']) and (state['trailStage'] == 0) and (type(position.get('price_current')) in (int, float)) and (d * position['price_current'] >= target)`

#### markets.py:62–165 · classify_symbol

- L70 branch `override is None`
- L72 branch `not isinstance(override, dict)`
- L87 branch `named_pair`
- L94 branch `pair and pair[0] == 'XAU' and (pair[1] in FIAT)`
- L96 branch `pair and pair[0] in FIAT and (pair[1] in FIAT) and (pair[0] != pair[1])`
- L98 branch `pair and pair[0] in CRYPTO and (pair[1] in FIAT | {'USDT', 'USDC'})`
- L102 branch `ticker`
- L107 branch `re.search('\\b(index|indices|futures?|options?|bonds?)\\b', context)`
- L112 branch `equity_hint`
- L117 branch `'asset_class' in override`
- L119 branch `not isinstance(chosen, str) or chosen not in ASSET_CLASSES`
- L124 branch `'stop_cap_pct' in override`
- L126 branch `isinstance(supplied, bool)`
- L129 branch `not math.isfinite(cap) or not 0.01 <= cap <= 5`
- L132 branch `'spread_atr_limit' in override`
- L134 branch `isinstance(supplied, bool)`
- L137 branch `not math.isfinite(spread_limit) or not 0 < spread_limit <= 5`

#### markets.py:241–283 · session_context

- L257 branch `asset == 'us_equity'`
- L266 branch `asset in ('gold', 'forex')`
- L279 branch `asset == 'crypto'`
- L281 branch `asset == 'equity'`

#### strategy_alignment.py:54–77 · evaluation_stage

- L60 branch `candidate.get('model') in INSTITUTIONAL_NAMES`
- L62 branch `candidate.get('model') not in CONFIRMED_MODELS`
- L65 branch `not d`
- L67 branch `candidate.get('stage') == 'READY'`
- L69 branch `candidate.get('stage') != 'REVIEW'`
- L72 branch `reason == ALIGNMENT_REVIEW`
- L74 branch `reason == COUNTERTREND_REVIEW`

#### aurora_shadow.py:191–277 · ticket

- L196 require `fresh_row(row)`
- L197 require `evaluation_stage(row, m) and isinstance(m.get('checks'), list) and (len(m['checks']) == MODELS[m['model']])`
- L198 require `type(d) is int and d in (-1, 1)`
- L199 require `isinstance(m.get('key'), str) and m['key'] and all((number(m.get(k), True) for k in ('entry', 'sl', 'tp', 'signal_t')))`
- L201 require `dist > 0 and d * (original_tp - ref) > 0`
- L203 require `q.get('review_required') is False`
- L206 require `0 <= age <= 180`
- L216 branch `is_test(c)`
- L226 require `direction_ok`
- L229 require `all((number(x, True) for x in (step, tick, point, vmin, vmax))) and vmax >= vmin and number(stops) and (stops >= 0)`
- L244 require `number(p) and p < 0 and number(margin) and (margin >= 0)`
- L249 branch `actual_dist > 0`
- L257 branch `not stop_ok`
- L258 branch `not stop_cap_ok`
- L259 branch `not audit['spread_pass']`
- L260 branch `not audit['rr_pass']`
- L261 branch `not free_ok`
- L262 branch `calc_error`
- L263 branch `minrisk is not None and (not minrisk_ok)`
- L264 branch `minmargin is not None and free_ok and (not margin_ok)`
- L266 require `not blockers`
- L267 require `minrisk_ok and margin_ok`
- L269 branch `lo < hi`
- L271 branch `loss + reserve <= risk_cap + 1e-10 and margin <= min(c['virtual_capital_usd'], free)`
- L274 require `loss + reserve <= risk_cap + 1e-10 and margin <= min(c['virtual_capital_usd'], free)`

#### aurora_shadow.py:415–504 · poll

- L420 require `getattr(a, 'currency', None) == 'USD'`
- L421 require `state['connection'].get('terminal_path', '') == getattr(t, 'path', '') or not state['connection'].get('terminal_path')`
- L423 require `type(positions) is int and positions >= 0 and (type(orders) is int) and (orders >= 0)`
- L424 branch `copy['position'] and (copy['source'] != source or copy['last_poll'] is None or now - copy['last_poll'] > MAX_GAP or (now < copy['last_poll']))`
- L429 branch `copy['position'] and (not copy['halt'])`
- L431 branch `not fresh_row(r)`
- L435 require `raw >= p['last_tick']`
- L436 branch `raw - p['last_tick'] > MAX_GAP`
- L441 branch `stopped or targeted`
- L446 require `number(pnl)`
- L459 branch `str(first) not in ('Feed/analysis stale; wait for live synchronized data.', 'Broker quote and Aurora snapshot are not synchronized.')`
- L461 branch `not refresh_attempted`
- L465 branch `fresh_state(candidate, c, time.time()) == source and candidate['server_time'] > state['server_time']`
- L468 branch `refreshed is None`
- L471 branch `match is None or not fresh_row(newer)`
- L477 branch `key in consumed`
- L478 branch `copy['halt']`
- L479 branch `positions or orders`
- L480 branch `daily_losses(copy, now) >= c['daily_loss_limit']`
- L481 branch `occupied`
- L497 branch `copy['last_decisions'].get(sig) != decision`
- L502 require `fresh_state(latest, c, time.time()) == source`

#### aurora_early_execution.py:25–83 · prepare

- L28 require `marker not in consumed`
- L30 require `signal_id not in consumed`
- L31 require `state.get('version') in ('3.1.9', '3.2.0')`
- L34 require `m is not None`
- L36 require `broker.fresh_row(row)`
- L37 require `q.get('review_required') is False`
- L38 require `e.get('missing') == MISSING.get(model) and e.get('ttl') == TTL_BY_MODEL.get(model)`
- L39 require `isinstance(key, str) and key and all((broker.num(e.get(k), True) for k in ('entry', 'sl', 'tp', 'anchor_t', 'zone_t', 'extreme', 'stop_base')))`
- L41 require `broker.num(z.get('lo'), True) and broker.num(z.get('hi'), True) and (z['lo'] <= z['hi']) and (z.get('t') == e['zone_t'])`
- L43 require `base == e['stop_base'] and d * (base - e['sl']) > 0 and (d * (e['entry'] - e['sl']) > 0) and (d * (e['tp'] - e['entry']) > 0)`
- L45 require `0 <= raw - e['anchor_t'] <= e['ttl']`
- L53 branch `prior is not None`
- L56 require `all((prior.get(k) == v for k, v in expected_fields.items()))`
- L59 require `d * (sl - e['sl']) <= meta.trade_tick_size / 2 + 1e-10`
- L61 require `adverse is None or (broker.num(adverse, True) and d * (adverse - sl) > 0)`
- L62 require `broker.num(dist, True)`
- L65 require `abs(entry - e['entry']) <= 0.05 * d * (e['entry'] - e['sl']) + 1e-10`
- L67 require `broker.num(cap, True) and 0 < actual <= cap`
- L78 branch `meta.trade_exemode != 2`
- L81 require `chk is not None and getattr(chk, 'retcode', None) == 0`

#### aurora_demo_execution.py:123–140 · guard

- L125 branch `sid is not None`
- L125 require `s == sid`
- L127 require `expected[1] == 'Elefin-Demo' and getattr(a, 'currency', None) == 'USD'`
- L129 require `isinstance(path, str) and path and (os.path.normcase(os.path.normpath(path)) == os.path.normcase(os.path.normpath(getattr(t, 'path', '') or '')))`
- L131 branch `trading`
- L132 require `getattr(t, 'trade_allowed', None) is True`
- L133 require `getattr(t, 'tradeapi_disabled', None) is False`
- L134 require `getattr(a, 'trade_allowed', None) is True and getattr(a, 'trade_expert', None) is True`
- L136 branch `flat`
- L138 require `p is not None and o is not None and (len(p) == 0) and (len(o) == 0)`

#### aurora_demo_execution.py:158–174 · contract

- L160 require `meta is not None and getattr(meta, 'select', False) is True`
- L162 require `all((num(getattr(meta, k, None), True) for k in fields))`
- L163 require `meta.volume_min <= meta.volume_max and abs(meta.volume_min / meta.volume_step - round(meta.volume_min / meta.volume_step)) < 1e-07`
- L165 require `getattr(meta, 'trade_mode', None) in ((1, 4) if d == 1 else (2, 4))`
- L167 require `type(getattr(meta, k, None)) is int and getattr(meta, k) >= 0`
- L168 require `meta.order_mode & 49 == 49`
- L169 require `meta.trade_exemode in (0, 1, 2, 3)`
- L171 branch `meta.trade_exemode in (0, 1) or meta.filling_mode & 1`
- L172 branch `meta.filling_mode & 2`

#### aurora_demo_execution.py:188–212 · measure

- L190 require `num(entry, True) and num(sl, True) and num(tp, True) and num(dist, True)`
- L192 require `d * (close_side - sl) > 0 and d * (tp - close_side) > 0 and (d * (close_side - sl) + 1e-10 >= gap) and (d * (tp - close_side) + 1e-10 >= gap)`
- L194 require `d * (entry - sl) > 0 and d * (tp - entry) > 0`
- L195 require `ask - bid <= 0.5 * dist + 1e-10`
- L196 require `abs(entry - reference) <= 0.05 * dist + 1e-10`
- L198 require `rr >= MIN_RR - 1e-09`
- L201 require `d * (worst - sl) > 0`
- L207 require `num(p) and p < 0 and num(pw) and (pw < 0)`
- L209 require `risk <= RISK + 1e-09`
- L210 require `num(margin) and margin >= 0 and num(free, True) and (margin <= min(free, MARGIN_CAP))`

#### aurora_demo_execution.py:289–346 · reconcile

- L292 require `p is not None and o is not None`
- L296 require `h is not None`
- L307 branch `items is None or not items`
- L320 branch `valid`
- L322 branch `num(loss) and loss < 0`
- L326 branch `pending`
- L327 branch `opened`
- L329 branch `ids and history_complete`
- L336 branch `pure and num(v_in, True) and num(v_out, True) and (abs(v_in - v_out) <= 1e-08) and (v_in <= plan['volume'] + 1e-09) and all((num(getattr(x, k, None)) for x in deals for k in fields)) and all((num(getattr(x, 'price', None), True) and num(getattr(x, 'volume', None), True) for x in deals))`
- L342 branch `record.get('send_state') == 'NOT_SENT_FINAL_GUARD_FAILED'`
- L343 branch `(record.get('send_result') or {}).get('retcode') not in (None, 10008, 10009, 10010)`

#### aurora_strategy_execution.py:57–66 · candidates

- L60 branch `not isinstance(m.get('checks'), list) or len(m['checks']) != shadow.MODELS[m['model']]`
- L64 branch `m['model'] in INSTITUTIONAL_RULES and (marker in consumed or institutional_markers((c['demo_login'], c['demo_server']), sym, m['model'], m) & consumed)`
- L65 branch `key not in consumed and 'early:' + marker not in consumed`

#### aurora_strategy_execution.py:69–118 · prepare

- L72 require `len(matches) == 1`
- L82 require `0 <= raw - m['signal_t'] <= 180`
- L85 require `dist > 0`
- L88 branch `prior is not None`
- L93 require `prior.get(field) == val`
- L102 branch `m['model'] in INSTITUTIONAL_RULES`
- L103 branch `m.get('discount_limit') is not None`
- L103 require `d * (entry - m['discount_limit']) <= 0`
- L104 branch `m['model'] == 'ifvg' and m.get('entryMode') == 'close'`
- L105 require `broker.num(m.get('nearest_liquidity'), True) and d * (m['nearest_liquidity'] - entry) >= 2 * d * (entry - sl) - 1e-09`
- L108 branch `prior is not None`
- L108 require `all((prior.get(k) == v for k, v in metadata.items()))`
- L113 branch `meta.trade_exemode != 2`
- L116 require `chk is not None and getattr(chk, 'retcode', None) == 0`

#### aurora_auto_demo.py:52–61 · verify_exposure

- L54 branch `status == 'OPEN_PROTECTED'`
- L55 require `result.get('broker_positions_total') == 1 and result.get('broker_orders_total') == 0 and (len(result.get('positions', [])) == 1)`
- L57 branch `status == 'CLOSED_VERIFIED'`
- L58 require `result.get('broker_positions_total') == 0 and result.get('broker_orders_total') == 0`

#### aurora_auto_demo.py:141–164 · prepare_confirmed

- L147 require `len(matches) == 1`
- L150 branch `offer is None`
- L151 require `a['aligned']`
- L153 require `offer.get('kind') == 'manual-confirmed' and match_candidate(state, offer) is not None`
- L155 require `manual_candidate(row, m)`
- L156 require `strategy.setup_key(expected, symbol, m['model'], m['key'], m['d']) not in consumed`
- L158 require `m.get('key') == offer.get('key') and m.get('signal_t') == offer.get('signal_t') and (m.get('d') == offer.get('d')) and (m.get('model') == offer.get('model'))`
- L163 branch `offer is not None`

#### aurora_auto_demo.py:175–418 · run

- L177 require `broker.VERSION == '4.1.0' and strategy.VERSION == '4.2.0'`
- L184 branch `desk is not None`
- L186 branch `not accepting`
- L199 require `init`
- L205 branch `pending`
- L206 require `len(pending) == 1 and pending[0].get('execution_mode') == MODE and confirmed_response(pending[0])`
- L209 require `active['reconciliation']['status'] == 'OPEN_PROTECTED'`
- L211 branch `early_enabled`
- L212 require `state.get('version') in ('3.1.9', '3.2.0')`
- L219 branch `desk is not None`
- L221 branch `True`
- L222 branch `max_cycles is not None and cycles >= max_cycles`
- L226 branch `active is not None`
- L228 branch `result['status'] == 'CLOSED_VERIFIED'`
- L230 require `not result.get('positions') and (not result.get('matched_pending_orders'))`
- L236 branch `active['plan'].get('model') in INSTITUTIONAL_NAMES`
- L244 branch `snapshot and broker.fresh_row(row) and (frames.get('5m') or {}).get('bars')`
- L251 branch `management != old`
- L260 branch `monotonic() - started >= SESSION_SECONDS`
- L264 branch `monotonic() - started >= SESSION_SECONDS`
- L266 branch `losses_today(records) >= 3`
- L274 branch `positions or orders`
- L276 branch `external_exposure != current`
- L280 branch `why`
- L283 branch `external_exposure is not None`
- L287 branch `state is None`
- L292 branch `click is not None`
- L301 branch `a['aligned']`
- L307 branch `click is not None`
- L308 require `time.time() <= offer['expires']`
- L309 branch `offer.get('kind') == 'manual-confirmed'`
- L318 branch `click is not None`
- L320 branch `desk is not None`
- L329 require `monotonic() - started < SESSION_SECONDS`
- L330 require `losses_today(records) < 3`
- L333 require `fresh is not None`
- L336 branch `click is not None`
- L336 require `time.time() <= offer['expires']`
- L337 require `monotonic() - started < SESSION_SECONDS`
- L338 require `shadow.day(time.time()) == shadow.day(record['attempt_epoch'])`
- L345 branch `attempted_path.exists() or isinstance(ex, Halt)`
- L347 branch `click is not None`
- L352 iterate `range(3)`
- L355 branch `result['status'] != 'UNCONFIRMED_NO_MATCHING_FILL'`
- L356 require `confirmed_response(record)`
- L358 branch `result['status'] == 'CLOSED_VERIFIED'`
- L359 branch `click is not None`
- L365 branch `desk is not None`
- L368 branch `len(offers) >= 20`
- L370 branch `(m.get('early') or {}).get('reason')`
- L382 branch `not manual_candidate(row, m)`
- L384 branch `len(offers) >= 20`
- L399 branch `own_lock`
- L400 branch `attempted_path is not None and attempted_path.exists()`
- L403 branch `not any((x.get('tag') == r.get('tag') for x in records))`
- L405 branch `desk is not None and locals().get('click') is not None`
- L412 branch `init`
- L415 branch `desk is not None`
