"""Previous Jarvis H1 rules for this comparison."""
from typing import List, Optional, Tuple
import numpy as np
import pandas as pd
from mtf_liquidity_sd import Zone, LiquidityLevel, compute_atr, _pivots, estimate_bias, frame, detect_liquidity_levels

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
    beyond the far edge (broken) or trades clear of the near edge (expired).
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

        # Simulate the zone life forward, but record only actual causal events.
        end_idx = j
        broken = False
        broken_idx = None
        limit = min(n - 1, p + max_age)
        for k in range(j + 1, limit + 1):
            end_idx = k
            if not np.isfinite(atr[k]) or atr[k] <= 0:
                break
            if is_demand:
                if c[k] > distal + 0.05 * atr[k]:
                    broken, broken_idx = True, k
                    end_idx = k
                    break
                if l[k] > proximal + 0.75 * atr[k] and k - j > 12:
                    end_idx = k - 1
                    break
            else:
                if c[k] < proximal - 0.05 * atr[k]:
                    broken, broken_idx = True, k
                    end_idx = k
                    break
                if h[k] < distal - 0.75 * atr[k] and k - j > 12:
                    end_idx = k - 1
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
                broken=broken,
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
        if confirm >= n - 1:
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
        if confirm >= n - 1:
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

def apply_mtf_assessment(
    ltf_zones: List[Zone],
    itf_zones: List[Zone],
    htf_zones: List[Zone],
    htf_bias: str,
    itf_bias: str,
    atr_hint: Optional[float] = None,
    ref: Optional[Tuple[pd.DataFrame, pd.DataFrame, pd.DataFrame]] = None,
) -> List[Zone]:
    """
    Label each LTF zone with the higher-timeframe context and boost its score
    when a same-kind higher-timeframe zone overlapped price at that moment.

    If `ref` is supplied as (ltf_df, itf_df, htf_df), only higher-timeframe
    zones that were already formed and still valid at the LTF zone's creation
    bar are used, so the confluence itself carries no look-ahead bias.
    """
    def overlap(z: Zone, other: Zone, tol: float) -> bool:
        z_lo, z_hi = min(z.proximal, z.distal), max(z.proximal, z.distal)
        o_lo, o_hi = min(other.proximal, other.distal), max(other.proximal, other.distal)
        return not (z_hi < o_lo - tol or o_hi < z_lo - tol)

    def _bar_index(frame: pd.DataFrame, ts) -> int:
        return int(frame.index.searchsorted(ts, side="right") - 1)

    for z in ltf_zones:
        tags = ["LTF"]
        bonus = 0.0
        tol = (atr_hint if atr_hint and atr_hint > 0 else 0.0) or 0.0
        # caller may pass None; fall back to zone height
        if tol <= 0:
            tol = max(z.height, 1e-12) * 0.5

        if ref is not None:
            ltf_df, itf_df, htf_df = ref
            try:
                ref_idx = z.confirmed_idx if z.confirmed_idx is not None else z.start_idx
                z_ts = ltf_df.index[ref_idx]
            except Exception:
                z_ts = None
            itf_bar = _bar_index(itf_df, z_ts) if z_ts is not None else -1
            htf_bar = _bar_index(htf_df, z_ts) if z_ts is not None else -1
            pools = (
                (itf_zones, "ITF", itf_bar),
                (htf_zones, "HTF", htf_bar),
            )
        else:
            pools = ((itf_zones, "ITF", -1), (htf_zones, "HTF", -1))

        for pool, tag, pool_bar in pools:
            match = []
            for zz in pool:
                if zz.kind != z.kind:
                    continue
                if pool_bar >= 0:
                    if zz.confirmed_idx is None or zz.confirmed_idx > pool_bar:
                        continue
                    if zz.broken and zz.broken_idx is not None and zz.broken_idx <= pool_bar:
                        continue
                    if zz.end_idx < pool_bar:
                        continue
                elif ref is not None or zz.broken:
                    continue
                if overlap(z, zz, tol):
                    match.append(zz)
            if match:
                tags.append(tag)
                bonus += 10.0

        z.mtf_label = "|".join(tags)
        z.score = float(np.clip(z.score + bonus, 0.0, 100.0))
    return ltf_zones

def _find_zone_confluence(side: str, sweep: LiquidityLevel, zones: List[Zone], bar_idx: int, atr_val: float) -> Optional[Zone]:
    want_kind = 'DEMAND' if side == 'LONG' else 'SUPPLY'
    candidates = []
    ref_price = sweep.sweep_wick if sweep.sweep_wick is not None else sweep.price
    for z in zones:
        if z.kind != want_kind or z.start_idx >= bar_idx:
            continue
        if z.confirmed_idx is not None and z.confirmed_idx >= bar_idx:
            continue
        if z.broken and (z.broken_idx is not None and z.broken_idx < (sweep.swept_idx or bar_idx)):
            continue
        z_lo, z_hi = (min(z.proximal, z.distal), max(z.proximal, z.distal))
        if z_lo - 1.8 * atr_val <= ref_price <= z_hi + 1.8 * atr_val:
            candidates.append(z)
    if not candidates:
        return None
    return max(candidates, key=lambda z: z.score)


def scan(data):
    h1 = data["1H"]
    if len(h1) < 50:
        return None
    ltf, itf, htf = (frame(data[tf]) for tf in ("1H", "4H", "Daily"))
    bias, _ = estimate_bias(htf, lookback=15)
    itf_bias, _ = estimate_bias(itf, lookback=24)
    zones = detect_zones(ltf, timeframe="1H", min_departure_atr=1.6, max_zone_atr=2.0)
    apply_mtf_assessment(
        zones,
        detect_zones(itf, timeframe="4H", min_departure_atr=1.5, max_zone_atr=2.2),
        detect_zones(htf, timeframe="1D", min_departure_atr=1.25, max_zone_atr=2.6, base_body_ratio=.58),
        bias, itf_bias, ref=(ltf, itf, htf),
    )
    pools = detect_liquidity_levels(ltf, pivot_window=4, eq_tolerance_atr=.38)
    o, h, l, c = (ltf[k].to_numpy(float) for k in ("open", "high", "low", "close"))
    i = len(h1)-1
    atr = float(compute_atr(ltf,14).iloc[i])
    if not np.isfinite(atr) or atr <= 0:
        atr = float(np.std(c[max(0,i-50):i+1])) or 1e-9
    hi,lo = max(h[i-40:i+1]),min(l[i-40:i+1])
    curve = (c[i]-lo)/max(hi-lo,1e-9)
    entry = float(c[i])
    recent = sorted((p for p in pools if p.swept and 0<i-p.swept_idx<=16),key=lambda p:-p.swept_idx)
    for sweep in recent:
        d = 1 if sweep.kind == "SSL" else -1
        side = "LONG" if d==1 else "SHORT"
        aligned = (curve<=.65 or bias=="BULLISH") if d==1 else (curve>=.35 or bias=="BEARISH")
        if not aligned:
            continue
        zone = _find_zone_confluence(side,sweep,zones,i,atr)
        if zone is None or zone.score<35:
            continue
        threshold = max(h[i-4:i])*.999 if d==1 else min(l[i-4:i])*1.001
        if d*(entry-o[i])<.35*atr or d*(entry-threshold)<=0:
            continue
        wick = sweep.sweep_wick or sweep.price
        sl = float(max(min(wick,l[i])-.25*atr,entry-2.4*atr) if d==1 else
                   min(max(wick,h[i])+.25*atr,entry+2.4*atr))
        risk = float(max(d*(entry-sl),.25*atr))
        opposing = [p.price for p in pools if p.kind==("BSL" if d==1 else "SSL")
                    and max(p.idx,p.last_touch_idx)+4<i and 1.5*risk<=d*(p.price-entry)<=2.1*risk]
        source_tp = (min(opposing) if d==1 else max(opposing)) if opposing else round(entry+d*2.1*risk,2)
        tp = entry+4*(entry-sl)
        if abs(source_tp-entry)/risk>=1.5 and min(sl,tp)>0:
            return dict(stage="READY",d=d,signal_t=h1[-1]["end"],key=f"{h1[sweep.idx]['end']}:{h1[sweep.swept_idx]['end']}",
                        entry=entry,sl=sl,tp=tp)
    return None
