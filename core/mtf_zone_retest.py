"""Closed 5m entries around confirmed H1 and M15 swing zones."""
from bisect import bisect_left
from dataclasses import dataclass

from engine import atr, pivot_at, structure

MODEL = "mtf_liquidity_sd"
NAME = "MTF Liquidity + Supply/Demand"
RULES = (
    "1H direction confirmed",
    "1H or 15m POI mapped",
    "5m mitigation or sweep recorded",
    "5m refined trigger confirmed",
)
WINDOW = 24


@dataclass(frozen=True)
class Poi:
    tf: str
    lo: float
    hi: float
    side: int
    origin: int
    active: int
    flipped: bool = False


def map_zones(bars, tf):
    """Map significant departures from confirmed swing candles and their first role reversal."""
    result = []
    for i in range(4,len(bars)):
        for pivot in pivot_at(bars,i):
            j = pivot["i"]
            base = bars[j]
            unit = atr(bars[max(0,j-19):j+1])
            if unit <= 0:
                continue
            d = 1 if pivot["kind"]=="L" else -1
            body_edge = max(base["o"],base["c"]) if d==1 else min(base["o"],base["c"])
            near = max(body_edge,base["l"]+.15*unit) if d==1 else min(body_edge,base["h"]-.15*unit)
            far = pivot["p"]
            lo,hi = sorted((far,near))
            qualified = next((k for k in range(j+1,min(len(bars),j+7))
                              if d*(bars[k]["c"]-near)>=.75*unit),None)
            if qualified is None:
                continue
            known = max(i,qualified)
            active = bars[known]["end"]
            crossings = [b for b in bars[qualified+1:] if b["end"]>=active and d*(b["c"]-far)<0]
            if crossings:
                active = crossings[0]["end"]
                # A source-timeframe close through the far side retires a flipped zone.
                if any(b["end"]>active and d*(b["c"]-near)>0 for b in bars[known:]):
                    continue
                d = -d
            result.append(Poi(tf,lo,hi,d,base["t"],active,bool(crossings)))
    return result


def entry_sequence(zone,bars,events,trace=None,*,aligned=False):
    d = zone.side
    near,far = (zone.hi,zone.lo) if d==1 else (zone.lo,zone.hi)
    first = None
    sweep = None
    outside_seen = False
    extreme = far
    previous_end = None
    confirmed = None
    wait_for_departure = False
    reclaimed = None
    for i,b in enumerate(bars):
        if b["t"]<zone.active:
            continue
        if previous_end is not None and b["t"]!=previous_end:
            first = sweep = reclaimed = None
            outside_seen = False
            extreme = far
            wait_for_departure = False
        previous_end = b["end"]
        if first is not None and b["end"]-first>WINDOW*300:
            first = sweep = reclaimed = None
            outside_seen = False
            extreme = far
        tap = b["l"]<=zone.hi and b["h"]>=zone.lo
        wick = b["l"] if d==1 else b["h"]
        pierces = d*(wick-far)<0
        reclaims = d*(b["c"]-near)>0
        entirely_outside = d*(wick-near)>0
        if wait_for_departure:
            if entirely_outside:
                wait_for_departure = False
            continue
        if sweep is not None and b["end"]-sweep>600:
            first = sweep = reclaimed = None
            outside_seen = False
            extreme = far
            # No repeated extension of the same bypass sequence from beyond the zone.
            if d*(b["o"]-far)<0:
                continue
        if tap:
            extreme = min(extreme,wick) if d==1 else max(extreme,wick)
        if tap and pierces and sweep is None:
            first = reclaimed = None
            outside_seen = False
            sweep = b["end"]
        if sweep is not None:
            extreme = min(extreme,wick) if d==1 else max(extreme,wick)
            if reclaims:
                # Keep the sweep identity. The reclaim itself cannot trigger an entry.
                first, reclaimed, sweep = b["end"], sweep, None
            continue
        event = events.get(b["end"])
        breakout = (event and event["type"] in ("BOS","CHoCH")
                    and event["d"]==d and reclaims)
        if reclaimed is not None:
            if breakout and b["end"]>first:
                confirmed = ("Sweep reclaim", b, extreme, reclaimed, event["level"])
                first = reclaimed = None
                extreme = far
                wait_for_departure = not entirely_outside
            continue
        if tap and reclaims:
            previous = bars[i-1] if i else None
            strong = (previous and d*(b["c"]-b["o"])>0
                      and d*(b["c"]-previous["h" if d==1 else "l"])>0)
            if first is not None and outside_seen and strong:
                confirmed = ("Second mitigation", b, extreme, first, None)
                first = None
                outside_seen = False
                extreme = far
                wait_for_departure = True
                continue
            if first is None:
                first = b["end"]
        if first is not None:
            if entirely_outside:
                outside_seen = True
            if aligned and breakout and b["end"]>first:
                confirmed = (event["type"]+" after mitigation", b, extreme, first, event["level"])
                first = None
                outside_seen = False
                extreme = far
                wait_for_departure = not entirely_outside
    if trace is not None:
        trace.update(phase="reclaimed" if reclaimed else "sweep" if sweep else "away" if outside_seen else "rejection" if first else "waiting",
                     started=reclaimed or sweep or first)
        if confirmed and confirmed[1]["end"]==bars[-1]["end"]:
            trace.update(phase="confirmed",path=confirmed[0],started=confirmed[3],closed=confirmed[1]["end"])
    if confirmed and (confirmed[1]["end"]==bars[-1]["end"] or not (first or sweep)):
        return confirmed
    reason = ("Reclaimed. Waiting for a later directional 5m BOS / CHoCH" if reclaimed is not None
              else "Waiting for close back beyond the zone after the sweep" if sweep is not None
              else ("Waiting for strong second mitigation" + (" or 5m BOS / CHoCH" if aligned else ". Structure break blocked by 4H / 1H mismatch or unclear trend"))
              if first is not None else "Waiting for a 5m retest of the mapped zone")
    return reason,None,extreme,first or sweep,None


def scan(data,tick,cache=None,hourly_bias=None):
    cache = {} if cache is None else cache
    m5 = data.get("5m",[])
    card = dict(model=MODEL,name=NAME,tf=5,d=0,direction="Wait",stage="WAIT",checks=[],
                reason="Waiting for closed 1H, 15m and 5m candles")
    if len(m5)<30 or any(len(data.get(tf,[]))<30 for tf in ("1H","15m")):
        return card
    t = m5[-1]["end"]
    hourly = [b for b in data["1H"] if b["end"]<=t]
    if len(hourly)<30:
        return card
    d = hourly_bias if hourly_bias is not None else structure(hourly)["d"]
    if not d:
        return dict(card,reason="Waiting for confirmed 1H structure")
    card.update(d=d,direction="Long" if d==1 else "Short",checks=[RULES[0]])
    h4 = [b for b in data.get("4H",[]) if b["end"]<=t]
    h4_bias = structure(h4)["d"] if h4 else 0
    card.update(structureAligned=h4_bias==d)
    zones = []
    for tf in ("1H","15m"):
        source = [b for b in data[tf] if b["end"]<=t]
        if len(source)<30:
            continue
        stamp=source[-1]["end"]
        if cache.get(tf,(None,))[0]!=stamp:
            cache[tf]=(stamp,map_zones(source,tf))
        zones.extend(z for z in cache[tf][1] if z.side==d)
    if not zones:
        return dict(card,reason="No active 1H or 15m swing zone on this side")
    price = m5[-1]["c"]
    def distance(zone):
        return max(zone.lo-price,price-zone.hi,0)
    zones.sort(key=lambda z:(distance(z),z.hi-z.lo,not z.flipped,z.tf!="15m",-z.active))
    structure5 = structure(m5)
    events = {ev["t"]:ev for ev in structure5["events"] if ev["type"] in ("BOS","CHoCH")}
    timestamps = [b["t"] for b in m5]
    # One winner across both sources. Retain independent evidence for each chart.
    sources = {}
    winner = None
    ranks = {}
    best = None
    for zone in zones:
        # Evaluate only candles that started after the zone became known.
        start = bisect_left(timestamps,zone.active)
        trace = {}
        result,b,extreme,first,level=entry_sequence(zone,m5[start:],events,trace,aligned=h4_bias==d)
        levels={f"{zone.tf} zone bottom":zone.lo,f"{zone.tf} zone top":zone.hi}
        ref=dict(tf=zone.tf,lo=zone.lo,hi=zone.hi,t=zone.origin,active=zone.active,
                 kind="Role reversal" if zone.flipped else ("Demand" if d==1 else "Supply"))
        rank = {"confirmed": 2, "waiting": 0}.get(trace["phase"],1)
        if rank > ranks.get(zone.tf,-1):
            ranks[zone.tf] = rank
            sources[zone.tf] = dict(ref, **trace)
        if best is None or rank > best[0]:
            best=(rank,ref,levels,result if b is None else "Earlier 5m entry confirmation expired")
        if b is None or b["end"]!=t:
            continue
        stop = extreme-d*max(tick,.25*atr(m5[-20:]))
        entry=b["c"]
        risk=d*(entry-stop)
        target=entry+d*4*risk
        if risk<=0 or min(stop,target)<=0:
            continue
        levels["Retest extreme"]=extreme
        if level is not None:
            levels["5m structure break"]=level
        # Use the first mitigation or sweep as the stable setup identity.
        # A later visit needs a new sequence after a full departure.
        if winner is not None:
            continue
        winner = dict(card,poiSources=sources,stage="READY",checks=list(RULES),entry=entry,sl=stop,tp=target,
                    rr=4.0,key=f"retest:{zone.tf}:{zone.origin}:{zone.active}:{first}",signal_t=t,
                    entryPath=result,reason=f"{result} at {zone.tf} {ref['kind'].lower()}",
                    zone=ref,guideLevels=levels)
    if winner is not None:
        return winner
    if best is not None:
        _,ref,levels,reason=best
        return dict(card,stage="WATCH",poiSources=sources,checks=list(RULES[:2]),zone=ref,guideLevels=levels,reason=reason)
    return card


def live(item,data,quote,hourly_bias):
    key=tuple(data[tf][-1]["end"] if data.get(tf) else None for tf in ("5m","1H","15m","4H")) + (hourly_bias,)
    cached=item.get("mtf_zone_retest")
    if cached is None or cached[0]!=key:
        zones=cached[2] if cached else {}
        cached=item["mtf_zone_retest"]=(key,scan(data,quote.get("min_tick") or 0.0,zones,hourly_bias),zones)
    card=cached[1]
    if card["stage"]=="READY" and not 0<=quote["raw_time"]-card["signal_t"]<=300:
        return dict(card,stage="EXPIRED",reason="The 5m confirmation is outside Jarvis's five-minute window")
    return card
