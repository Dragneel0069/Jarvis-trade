"""Signal-only adaptation of the user supplied MTF Liquidity AI Agent and zone module."""
from dataclasses import dataclass
from typing import List, Optional, Tuple

import numpy as np
import pandas as pd


@dataclass
class Zone:
    kind: str                 # "DEMAND" | "SUPPLY"
    start_idx: int            # bar where the displacement candle formed
    end_idx: int              # last bar the zone stayed valid (expired/broken)
    proximal: float           # near price edge
    distal: float             # far edge
    height: float
    score: float              # 0..100
    broken: bool = False
    broken_idx: Optional[int] = None
    confirmed_idx: Optional[int] = None   # bar the validating swing is confirmed
    mtf_label: str = "LTF"
    pattern: str = ""


def compute_atr(df: pd.DataFrame, period: int = 14) -> pd.Series:
    """Wilder ATR (RMA of true range)."""
    high = df["high"].astype(float)
    low = df["low"].astype(float)
    close = df["close"].astype(float)

    prev_close = close.shift(1)
    tr = pd.concat(
        [
            high - low,
            (high - prev_close).abs(),
            (low - prev_close).abs(),
        ],
        axis=1,
    ).max(axis=1)
    tr.iloc[0] = high.iloc[0] - low.iloc[0]

    alpha = 1.0 / period
    atr = tr.copy()
    atr.iloc[0] = tr.iloc[0]
    for i in range(1, len(tr)):
        atr.iloc[i] = alpha * tr.iloc[i] + (1 - alpha) * atr.iloc[i - 1]
    return atr


def _pivots(high: np.ndarray, low: np.ndarray, window: int = 3):
    """Return (swing_high_idx, swing_low_idx) arrays; confirmation needs `window` bars."""
    n = len(high)
    sh, sl = [], []
    for i in range(window, n - window):
        seg_h = high[i - window : i + window + 1]
        seg_l = low[i - window : i + window + 1]
        if high[i] >= np.max(seg_h):
            sh.append(i)
        if low[i] <= np.min(seg_l):
            sl.append(i)
    return np.asarray(sh, dtype=int), np.asarray(sl, dtype=int)


def detect_zones(
    df: pd.DataFrame,
    timeframe: str = "1H",
    min_departure_atr: float = 1.6,
    max_zone_atr: float = 2.0,
    base_body_ratio: float = 0.58,
    pivot_window: int = 3,
    max_lookback: int = 120,
    max_age: int = 300,
) -> List[Zone]:
    """
    Detect Supply/Demand zones from displacement legs into confirmed swings.

    Demand  : the last strong bullish displacement candle before a swing low.
    Supply  : the last strong bearish displacement candle before a swing high.

    The zone spans that candle's range. It stays active until price closes
    beyond the far edge or the zone reaches its age limit.
    """
    if len(df) < 50:
        return []

    o = df["open"].to_numpy(float)
    h = df["high"].to_numpy(float)
    l = df["low"].to_numpy(float)
    c = df["close"].to_numpy(float)
    atr = compute_atr(df, 14).to_numpy(float)
    atr = np.where(np.isfinite(atr) & (atr > 0), atr, np.nan)

    n = len(df)
    swing_highs, swing_lows = _pivots(h, l, pivot_window)

    zones: List[Zone] = []

    def make_zone(side: str, j: int, p: int, is_demand: bool) -> Optional[Zone]:
        """j = displacement candle, p = confirmed swing bar (p > j)."""
        if not np.isfinite(atr[p]) or atr[p] <= 0:
            return None
        body = abs(c[j] - o[j])
        rng_j = max(h[j] - l[j], 1e-12)
        body_ratio = body / rng_j
        leg_range = abs(h[j] - l[j])
        leg_atr = leg_range / atr[p]

        if is_demand:
            proximal, distal = float(l[j]), float(max(h[j], c[j]))
        else:
            proximal, distal = float(h[j]), float(min(l[j], o[j]))

        height = abs(distal - proximal)
        if height <= 0 or leg_atr > max_zone_atr * 1.5:
            return None

        # Score: displacement quality + zone size relative to ATR + age potential
        score = 42.0
        score += 22.0 * min(body_ratio / max(base_body_ratio, 1e-9), 1.0)
        score += 15.0 * min(leg_atr / max(max_zone_atr, 1e-9), 1.0)
        score = float(np.clip(score, 0, 95))

        # A zone is available after the validating swing closes. A departure
        # toward the expected side leaves the POI available for a later retest.
        confirmed = p + pivot_window
        end_idx = min(n-1, confirmed+max_age)
        broken_idx = None
        for k in range(confirmed+1,end_idx+1):
            invalid = c[k] < min(proximal,distal) if is_demand else c[k] > max(proximal,distal)
            if invalid:
                broken_idx = end_idx = k
                break

        zones.append(
            Zone(
                kind=side,
                start_idx=int(j),
                end_idx=int(end_idx),
                proximal=proximal,
                distal=distal,
                height=float(height),
                score=score,
                broken=broken_idx is not None,
                broken_idx=broken_idx,
                confirmed_idx=int(p + pivot_window),
                mtf_label="LTF",
                pattern="DBR" if is_demand else "RBD",
            )
        )
        return None

    # Demand zones from swing lows
    for p in swing_lows:
        confirm = p + pivot_window
        if confirm >= n:
            continue
        # last strong bullish displacement candle before the swing low
        start = max(0, p - max_lookback)
        chosen = None
        for j in range(p - 1, start - 1, -1):
            if not np.isfinite(atr[j]) or atr[j] <= 0:
                continue
            body = c[j] - o[j]
            if body >= min_departure_atr * atr[j] and c[j] > o[j] and l[j] > l[p]:
                chosen = j
                break
        if chosen is not None:
            make_zone("DEMAND", chosen, int(p), True)

    # Supply zones from swing highs
    for p in swing_highs:
        confirm = p + pivot_window
        if confirm >= n:
            continue
        start = max(0, p - max_lookback)
        chosen = None
        for j in range(p - 1, start - 1, -1):
            if not np.isfinite(atr[j]) or atr[j] <= 0:
                continue
            body = o[j] - c[j]
            if body >= min_departure_atr * atr[j] and c[j] < o[j] and h[j] < h[p]:
                chosen = j
                break
        if chosen is not None:
            make_zone("SUPPLY", chosen, int(p), False)

    # Keep the most recent N zones per kind to bound memory
    zones = [z for z in zones if z.score >= 30.0]
    return zones


def estimate_bias(df: pd.DataFrame, lookback: int = 15) -> Tuple[str, str]:
    """Return (BULLISH/BEARISH, description string) using only past data."""
    if len(df) < lookback + 3:
        return "BEARISH" if len(df) and df["close"].iloc[-1] < df["open"].iloc[0] else "BULLISH", "insufficient history"

    c = df["close"].to_numpy(float)
    sma = float(np.mean(c[-lookback:]))
    hi = float(np.max(c[-lookback:]))
    lo = float(np.min(c[-lookback:]))
    pos = (c[-1] - lo) / max(hi - lo, 1e-12)

    if c[-1] > sma and pos >= 0.50:
        bias = "BULLISH"
    elif c[-1] < sma and pos <= 0.50:
        bias = "BEARISH"
    else:
        # neutral price position: follow the longer trend via SMA vs open
        bias = "BULLISH" if c[-1] > sma else "BEARISH"

    desc = f"close={c[-1]:.5f} sma{lookback}={sma:.5f} pos={pos:.2f}"
    return bias, desc


@dataclass
class LiquidityLevel:
    idx: int
    time: pd.Timestamp
    price: float
    kind: str               # "BSL" (buy-side / highs) or "SSL" (sell-side / lows)
    pool_type: str = "SWING"  # "SWING", "EQH", or "EQL"
    touches: int = 1
    last_touch_idx: int = -1
    swept: bool = False
    swept_idx: Optional[int] = None
    swept_time: Optional[pd.Timestamp] = None
    sweep_wick: Optional[float] = None


def detect_liquidity_levels(
    df: pd.DataFrame,
    pivot_window: int = 4,
    eq_tolerance_atr: float = 0.35,
) -> List[LiquidityLevel]:
    """
    Identifies fractal swing highs (BSL) and swing lows (SSL), clusters
    nearby pivots into Equal Highs (EQH) / Equal Lows (EQL), and detects
    stop-hunt sweeps (wick beyond level + close back inside).
    """
    h = df["high"].values
    l = df["low"].values
    c = df["close"].values
    o = df["open"].values
    idx = df.index
    atr = compute_atr(df, 14).values
    n = len(df)

    raw_levels: List[LiquidityLevel] = []

    for i in range(pivot_window, n - pivot_window):
        win_h = h[i - pivot_window : i + pivot_window + 1]
        win_l = l[i - pivot_window : i + pivot_window + 1]
        if h[i] >= np.max(win_h):
            raw_levels.append(LiquidityLevel(idx=i, time=idx[i], price=float(h[i]), kind="BSL"))
        if l[i] <= np.min(win_l):
            raw_levels.append(LiquidityLevel(idx=i, time=idx[i], price=float(l[i]), kind="SSL"))

    # Cluster Equal Highs (EQH) / Equal Lows (EQL)
    clustered: List[LiquidityLevel] = []
    for lv in raw_levels:
        tol = eq_tolerance_atr * max(float(atr[lv.idx]), 1e-6)
        matched = False
        for existing in clustered:
            if existing.kind == lv.kind and abs(existing.price - lv.price) <= tol and (lv.idx - existing.idx) >= pivot_window:
                existing.last_touch_idx = lv.idx
                existing.touches += 1
                existing.pool_type = "EQH" if lv.kind == "BSL" else "EQL"
                existing.price = (existing.price * (existing.touches - 1) + lv.price) / existing.touches
                matched = True
                break
        if not matched:
            clustered.append(lv)

    # Detect sweeps forward (wick pierces level, close rejects back inside)
    for lv in clustered:
        start_scan = max(lv.idx, lv.last_touch_idx) + pivot_window + 1
        for j in range(start_scan, n):
            rng_j = max(h[j] - l[j], 1e-9)
            if lv.kind == "BSL":
                if h[j] > lv.price and c[j] < lv.price:
                    upper_wick = h[j] - max(o[j], c[j])
                    if upper_wick / rng_j >= 0.28:
                        lv.swept = True
                        lv.swept_idx = j
                        lv.swept_time = idx[j]
                        lv.sweep_wick = float(h[j])
                        break
                elif c[j] > lv.price * 1.003:
                    # Clean breakout, no longer a resting pool
                    break
            else:
                if l[j] < lv.price and c[j] > lv.price:
                    lower_wick = min(o[j], c[j]) - l[j]
                    if lower_wick / rng_j >= 0.28:
                        lv.swept = True
                        lv.swept_idx = j
                        lv.swept_time = idx[j]
                        lv.sweep_wick = float(l[j])
                        break
                elif c[j] < lv.price * 0.997:
                    break

    return clustered


MODEL = "mtf_liquidity_sd"
NAME = "MTF Liquidity + Supply/Demand"
RULES = (
    "H1 bias and curve aligned",
    "Active H1 or H4 supply/demand POI",
    "Liquidity sweep and reclaim at the POI",
    "Execution candle structure break with displacement and 1.5R room",
)
ENTRY_MINUTES = 5
ENTRY_LOOKBACK_SECONDS = 80 * 60
LOCAL_SWING_MAX_AGE = 60 * 60
SWING_LOOKBACK = 100


def frame(bars):
    return pd.DataFrame(
        [(b["o"], b["h"], b["l"], b["c"], b["v"]) for b in bars],
        columns=["open", "high", "low", "close", "volume"],
        index=pd.to_datetime([b["end"] for b in bars], unit="s", utc=True),
    )


@dataclass(frozen=True)
class Pool:
    tf: str
    side: int
    price: float
    origin: int
    confirmed: int
    kind: str


@dataclass(frozen=True)
class Poi:
    tf: str
    side: int
    lo: float
    hi: float
    score: float
    confirmed: int


def map_context(h1, h4):
    hourly = frame(h1)
    bias, _ = estimate_bias(hourly, lookback=24)
    recent = h1[-40:]
    low = min(b["l"] for b in recent)
    high = max(b["h"] for b in recent)
    location = (recent[-1]["c"] - low) / max(high-low, 1e-9)
    direction = 1 if bias == "BULLISH" and location <= .65 else (
        -1 if bias == "BEARISH" and location >= .35 else 0
    )
    zones, pools = [], []
    for tf, bars, candles, departure, width in (
        ("1H", h1, hourly, 1.6, 2.0),
        ("4H", h4, frame(h4), 1.5, 2.2),
    ):
        current = len(bars)-1
        for z in detect_zones(candles, timeframe=tf, min_departure_atr=departure, max_zone_atr=width):
            if z.broken or z.score < 35 or z.end_idx < current:
                continue
            zones.append(Poi(tf, 1 if z.kind == "DEMAND" else -1, min(z.proximal, z.distal),
                             max(z.proximal, z.distal), z.score, bars[z.confirmed_idx]["end"]))
        for level in detect_liquidity_levels(candles, pivot_window=4, eq_tolerance_atr=.38):
            confirmed = max(level.idx, level.last_touch_idx)+4
            side = 1 if level.kind == "SSL" else -1
            traded_through = any((b["l"] < level.price if side == 1 else b["h"] > level.price)
                                 for b in bars[confirmed+1:])
            if not traded_through:
                pools.append(Pool(tf, side, level.price, bars[level.idx]["end"],
                                  bars[confirmed]["end"], f"{level.pool_type} {level.kind}"))
    return direction, zones, pools


def breached(bar, pool):
    return pool.side * ((bar["l"] if pool.side == 1 else bar["h"])-pool.price) < 0


def touches(bar, zone):
    return bar["l"] <= zone.hi and bar["h"] >= zone.lo


def past_far_edge(bar, zone):
    return zone.side * (bar["c"] - (zone.lo if zone.side == 1 else zone.hi)) < 0


def matching_zone(zones, side, attempt):
    viable = [z for z in zones if z.side == side and touches(attempt[-1],z)
              and not any(past_far_edge(b,z) for b in attempt if b["t"] >= z.confirmed)]
    if not viable:
        return None
    def priority(zone):
        nested = any(z.tf != zone.tf and z.side == side and max(z.lo,zone.lo) <= min(z.hi,zone.hi)
                     for z in viable)
        return nested, zone.score, zone.tf == "4H"
    return max(viable,key=priority)


def entry_minutes(symbol):
    return 1 if str(symbol).upper().startswith("XAUUSD") else ENTRY_MINUTES


def local_sweep(confirmed_swings, bars, zone, side):
    sweep = bars[-1]
    kind = "L" if side == 1 else "H"
    eligible = [p for p in confirmed_swings if p["kind"] == kind and p["known"] <= sweep["t"]]
    for pivot in reversed(eligible[-12:]):
        if sweep["t"]-pivot["known"] > LOCAL_SWING_MAX_AGE:
            break
        price = pivot["p"]
        if not zone.lo <= price <= zone.hi:
            continue
        pool = Pool("1m", side, price, pivot["t"], pivot["known"], "Local swing")
        if breached(sweep,pool) and side*(sweep["c"]-price)>0 and not any(
            breached(bar,pool) for bar in bars[:-1] if bar["t"] >= pool.confirmed
        ):
            return pool
    return None


def scan(data, context_cache=None, *, minutes=ENTRY_MINUTES):
    from bisect import bisect_right
    from engine import pivot_at

    if minutes not in (1,ENTRY_MINUTES):
        raise ValueError("Unsupported MTF entry timeframe")
    seconds = minutes*60
    timeframe = f"{minutes}m"
    window = ENTRY_LOOKBACK_SECONDS//seconds
    card = dict(model=MODEL, name=NAME, stage="WAIT", tf=minutes, d=0,
                direction="Wait", checks=[], reason=f"Waiting for closed 4H, 1H and {timeframe} history")
    execution = data.get(timeframe, [])
    if len(execution) < 35:
        return card
    latest = execution[-1]["end"]
    if context_cache is None:
        context_cache = {}
    hourly = data.get("1H", [])
    four_hour = data.get("4H", [])
    hour_ends = [b["end"] for b in hourly]
    four_hour_ends = [b["end"] for b in four_hour]

    def context_at(t):
        n = bisect_right(hour_ends,t)
        m = bisect_right(four_hour_ends,t)
        if min(n,m) < 50:
            return None
        key = (hour_ends[n-1],four_hour_ends[m-1])
        if key not in context_cache:
            if len(context_cache) >= 8:
                context_cache.pop(next(iter(context_cache)))
            context_cache[key] = map_context(hourly[:n],four_hour[:m])
        return context_cache[key]

    context = context_at(latest)
    if context is None:
        return card
    side, zones, pools = context
    card.update(reason="Waiting for 1H bias and curve alignment")
    if side:
        aligned_zones = [z for z in zones if z.side == side]
        aligned_pools = [p for p in pools if p.side == side]
        levels = {}
        for tf in ("4H","1H"):
            nearby = [z for z in aligned_zones if z.tf == tf]
            if nearby:
                z = min(nearby,key=lambda z: abs((z.lo+z.hi)/2-execution[-1]["c"]))
                levels.update({f"{tf} POI low":z.lo,f"{tf} POI high":z.hi})
            nearby_pools = [p for p in aligned_pools if p.tf == tf]
            if nearby_pools:
                levels[f"{tf} liquidity"] = min(nearby_pools,key=lambda p:abs(p.price-execution[-1]["c"])).price
        card.update(d=side,direction="Long" if side==1 else "Short",checks=[RULES[0]],
                    reason=f"Waiting for a {timeframe} sweep and reclaim at an active 4H or 1H POI",
                    guideLevels=levels)
        if aligned_zones:
            card["checks"].append(RULES[1])

    atr = compute_atr(frame(execution),14).to_numpy(float)
    pivot_span = SWING_LOOKBACK + (window if minutes == 1 else 0)
    pivots = [p for j in range(max(4,len(execution)-pivot_span),len(execution)) for p in pivot_at(execution,j)]
    for i in range(len(execution)-2,max(3,len(execution)-window-2),-1):
        sweep = execution[i]
        if latest-sweep["end"] > ENTRY_LOOKBACK_SECONDS:
            break
        prior = context_at(sweep["t"])
        if prior is None or not prior[0] or prior[0] != side:
            continue
        d, known_zones, known_pools = prior
        wick = sweep["l"] if d == 1 else sweep["h"]
        tail = min(sweep["o"],sweep["c"])-wick if d == 1 else wick-max(sweep["o"],sweep["c"])
        if tail < .28*(sweep["h"]-sweep["l"]):
            continue
        zone = matching_zone(known_zones,d,execution[:i+1])
        if zone is None:
            continue
        swept = [p for p in known_pools if p.side == d and breached(sweep,p)
                 and d*(sweep["c"]-p.price)>0
                 and not any(breached(b,p) for b in execution[:i] if b["t"] >= p.confirmed)]
        pool = max(swept,key=lambda p:(p.tf=="4H",p.confirmed),default=None)
        if pool is None and minutes == 1:
            pool = local_sweep(pivots,execution[:i+1],zone,d)
        if pool is None:
            continue
        swing = next((p for p in reversed(pivots) if p["kind"]==("H" if d==1 else "L")
                      and 0 <= sweep["t"]-p["known"] <= SWING_LOOKBACK*seconds),None)
        details = dict(
            d=d, direction="Long" if d==1 else "Short", checks=list(RULES[:3]),
            zone=dict(lo=zone.lo,hi=zone.hi),
            guideLevels={f"{zone.tf} POI low":zone.lo,f"{zone.tf} POI high":zone.hi,
                         f"{pool.tf} {pool.kind}":pool.price,"Sweep wick":wick},
        )
        if swing is None:
            card.update(details,reason=f"No confirmed {timeframe} swing available before the sweep")
            continue
        threshold = swing["p"]
        details["guideLevels"][f"{timeframe} structure break"] = threshold
        card.update(details,reason=f"Waiting for a later {timeframe} displacement close through the confirmed swing")
        for j in range(i+1,len(execution)):
            b = execution[j]
            if b["t"] != execution[j-1]["end"] or past_far_edge(b,zone) or d*((b["l"] if d==1 else b["h"])-wick)<0:
                card.update(reason=f"Setup invalidated by a price breach or a gap in the {timeframe} candles")
                break
            if minutes == 1:
                confirmation_context = context_at(b["end"])
                if confirmation_context is None or confirmation_context[0] != d:
                    continue
            if not np.isfinite(atr[j]) or atr[j]<=0 or d*(b["c"]-b["o"])<.35*atr[j]:
                continue
            if d*(b["c"]-threshold)<=0 or d*(execution[j-1]["c"]-threshold)>0:
                continue
            entry = b["c"]
            sl = float(wick-d*.25*atr[j])
            risk = d*(entry-sl)
            tp = entry+4*(entry-sl)
            if risk<=0 or min(sl,tp)<=0:
                break
            obstacles = [d*(p.price-entry) for p in known_pools
                         if p.side==-d and d*(p.price-entry)>0
                         and not any(breached(bar,p) for bar in execution[:j+1] if bar["t"] >= p.confirmed)]
            if obstacles and min(obstacles)<1.5*risk:
                card.update(reason="Opposing 4H or 1H liquidity leaves less than 1.5R of room")
                break
            if b["end"]!=latest:
                card.update(reason=f"The earlier {timeframe} confirmation has expired")
                break
            key=f"m{minutes}:{pool.tf}:{pool.origin}:{sweep['end']}"
            return dict(card,stage="READY",checks=list(RULES),signal_t=latest,key=key,
                        reason=f"{timeframe} structure break after {pool.tf} liquidity sweep at {zone.tf} POI",
                        entry=entry,sl=sl,tp=tp,rr=4.0)
    return card


def live(item, data, quote):
    minutes = entry_minutes(item.get("symbol") or quote.get("symbol") or quote.get("requested_symbol"))
    key = tuple(data[tf][-1]["end"] if data.get(tf) else None for tf in (f"{minutes}m","1H","4H"))
    cached = item.get(MODEL)
    if cached is None or cached[0] != key:
        context_cache = cached[2] if cached else {}
        cached = item[MODEL] = (key,scan(data,context_cache,minutes=minutes),context_cache)
    card = cached[1]
    if card["stage"] == "READY" and not 0 <= quote["raw_time"]-card["signal_t"] <= 300:
        return dict(card,stage="EXPIRED",reason=f"The {minutes}m confirmation is outside Jarvis's five-minute window")
    return card
