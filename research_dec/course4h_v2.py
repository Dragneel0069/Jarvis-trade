"""Offline variant. Feed the same closed windows as engine.three."""
import engine as e

def reclaim(bars, state, d, shift, stop):
    """Most recent confirmed unbroken swing. Allow breach bar + two closes."""
    pivots = state["lows" if d == 1 else "highs"]
    edge = "l" if d == 1 else "h"
    for i in range(shift["i"]+1,stop):
        b=bars[i]
        pivot=next((p for p in reversed(pivots) if p["known"] <= b["t"]),None)
        if not pivot or d*(b[edge]-pivot["p"]) >= 0:
            continue
        if any(d*(x[edge]-pivot["p"])<0 for x in bars[pivot["i"]+1:i]):
            continue
        extreme=b[edge]
        for x in bars[i:min(stop,i+3)]:
            if d*(x[edge]-extreme)<0:
                extreme=x[edge]
            if d*(x["c"]-pivot["p"])>0:
                return dict(t=x["end"],extreme=extreme,level=pivot["p"])

def scan(ht,lt,bars,q,now,*,zones=2,swing=True,continuation=True):
    """Return new signals only on the first closed retest. No order side effects."""
    if not ht["bos"] or now!=bars[-1]["end"]:
        return
    d=ht["bos"]["d"]
    eligible=[]
    for event in reversed(ht["events"]):
        if event["type"]!="BOS" or event["d"]!=d:
            break
        if event["t"]<bars[0]["t"] or now-event["t"]>7*86400:
            break
        if any(event["zone"]["t"]==old["zone"]["t"] for old in eligible):
            continue
        eligible.append(event)
        if len(eligible)==zones:
            break
    for event in eligible:
        z=event["zone"]
        touch=next((x for x in bars if x["t"]>=event["t"] and e.touch(x,z)),None)
        if not touch or any(e.invalid(x,z,d) for x in bars if x["t"]>=touch["t"]):
            continue
        shifts=[x for x in lt["events"] if x["type"]=="CHoCH" and x["t"]>touch["end"]]
        if not shifts or shifts[-1]["d"]!=d:
            continue
        sh=shifts[-1]
        zone=sh["zone"]
        after=bars[sh["i"]+1:]
        if any(e.invalid(b,zone,d) for b in after):
            continue
        if swing:
            sw=reclaim(bars,lt,d,sh,len(bars))
        else:
            sw=next((v for i in range(sh["i"]+1,len(bars)) if (v:=e.sweep(bars,i,d))),None)
        if not sw:
            continue
        first=next((b for b in after if b["t"]>=sw["t"] and e.touch(b,zone)),None)
        pathway="retest"
        extreme=sw["extreme"]
        if first is None and continuation:
            # Only a missed first pullback qualifies. Never stack both entries.
            br=next((x for x in lt["events"] if x["type"]=="BOS" and x["d"]==d
                     and x["t"]>sw["t"] and x["zone"]["t"]>=sh["t"]),None)
            if not br:
                continue
            zone=br["zone"]
            first=next((x for x in bars[br["i"]+1:] if e.touch(x,zone) or e.invalid(x,zone,d)),None)
            if first is None or e.invalid(first,zone,d):
                continue
            extreme=None
            pathway="continuation"
        if not first or first["end"]!=now:
            continue
        params=e.levels(zone,d,e.edge(zone,d),q["spread"],e.atr(bars),extreme,min_tick=q["min_tick"])
        card=e.candidate("course4h",event,"READY",pathway,signal_t=now,**params)
        card.update(pathway=pathway,anchor=event["t"],shift=sh["t"],sweep=sw["t"],origin=zone["t"])
        yield e.fresh_market(card,bars,q,e.atr(bars),now,ttl=900,limit=True)
