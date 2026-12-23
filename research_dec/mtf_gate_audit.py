"""Audit the existing entry sequence and compare targeted refinements."""
from bisect import bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from functools import lru_cache
import csv
import json

import numpy as np
import mtf_h1_vs_m5 as replay
from common import e, here, offset
from mtf_liquidity_sd import map_context, frame, compute_atr, Pool, touches, past_far_edge

TIMEFRAMES=("1m","5m","15m")
BASE=("Strict","POI touch within 30m","Local sweep in HTF POI")
GATES=("Candles","H1 aligned","Active related POI","Sweep wick ratio","POI touched","First sweep and reclaim",
       "Prior swing","Follow-through","1.5R room","READY")


def audit(bars,tf,start,end,context):
    base=bars[tf]
    secs=e.TF[tf]
    opens=np.array([b["t"] for b in base])
    highs=np.array([b["h"] for b in base])
    lows=np.array([b["l"] for b in base])
    closes=np.array([b["c"] for b in base])
    atlas=compute_atr(frame(base),14).to_numpy(float)
    # Only confirmed pivots are visible at the opening of the sweep candle.
    from engine import pivot_at
    swinglists={d:[] for d in (1,-1)}
    for j in range(4,len(base)):
        for pivot in pivot_at(base,j):
            swinglists[1 if pivot["kind"]=="H" else -1].append(pivot)
    known={d:[p["known"] for p in seq] for d,seq in swinglists.items()}

    def room(start_index, end_index, level, d, field):
        lo=max(start_index,int(np.searchsorted(opens,level.confirmed)))
        if end_index<=lo:
            return True
        return (field[lo:end_index].min() >= level.price if d==1
                else field[lo:end_index].max() <= level.price)

    rows={name:[] for name in BASE}
    funnels={name:Counter() for name in BASE}
    diagnostics=Counter()
    for i,b in enumerate(base):
        if not start<=b["t"]*1000<end:
            continue
        ctx=context(b["t"])
        for counts in funnels.values():
            counts["Candles"]+=1
        if ctx is None or ctx[0]==0:
            continue
        d,zones,pools=ctx
        for counts in funnels.values():
            counts["H1 aligned"]+=1
        idx=max(0,i-499)
        relevant=[z for z in zones if z.side==d]
        if not relevant:
            continue
        for counts in funnels.values():
            counts["Active related POI"]+=1
        wick=b["l"] if d==1 else b["h"]
        tail=min(b["o"],b["c"])-wick if d==1 else wick-max(b["o"],b["c"])
        if tail<.28*(b["h"]-b["l"]):
            continue
        for counts in funnels.values():
            counts["Sweep wick ratio"]+=1
        swept = [p for p in pools if p.side==d and d*(wick-p.price)<0 and d*(b["c"]-p.price)>0
                 and room(idx,i,p,d,lows if d==1 else highs)]
        if swept:
            diagnostics["HTF sweep independent of POI"]+=1
        swings=swinglists[d]
        n=bisect_right(known[d],b["t"])
        local=swinglists[-d]
        local_n=bisect_right(known[-d],b["t"])
        for name,counts in funnels.items():
            rolling=max(idx,int(np.searchsorted(opens,b["t"]-1800)))
            touched=[z for z in relevant if (
                     any(touches(q,z) for q in base[rolling:i+1] if q["t"] >= z.confirmed)
                     if name=="POI touch within 30m" else touches(b,z))]
            usable=[]
            for z in touched:
                first=max(idx,int(np.searchsorted(opens,z.confirmed)))
                edge=z.lo if d==1 else z.hi
                segment=closes[first:i+1]
                if not len(segment) or (segment.min()>=edge if d==1 else segment.max()<=edge):
                    usable.append(z)
            if not usable:
                continue
            counts["POI touched"]+=1
            choices=list(swept)
            if name=="Local sweep in HTF POI":
                for p in reversed(local[max(0,local_n-12):local_n]):
                    if b["t"]-p["known"]>3600:
                        break
                    pt=p["p"]
                    if not any(z.lo<=pt<=z.hi for z in usable):
                        continue
                    level=Pool(tf,d,pt,p["t"],p["known"],"Local swing")
                    if d*(wick-pt)<0 and d*(b["c"]-pt)>0 and room(idx,i,level,d,lows if d==1 else highs):
                        choices.append(level)
                        break
            if not choices:
                continue
            counts["First sweep and reclaim"]+=1
            if n==0 or b["t"]-swings[n-1]["known"]>100*secs:
                continue
            counts["Prior swing"]+=1
            pool=max(choices,key=lambda p:(p.tf=="4H",p.tf=="1H",p.confirmed))
            def priority(z):
                nested=any(y.tf!=z.tf and max(y.lo,z.lo)<=min(y.hi,z.hi) for y in usable)
                return nested,z.score,z.tf=="4H"
            zone=max(usable,key=priority)
            threshold=swings[n-1]["p"]
            for j in range(i+1,min(len(base), i+4800//secs+1)):
                u=base[j]
                if u["t"]!=base[j-1]["end"] or past_far_edge(u,zone) or d*((u["l"] if d==1 else u["h"])-wick)<0:
                    diagnostics[name+" invalidated before break"]+=1
                    break
                now=context(u["end"])
                if now is None or now[0]!=d:
                    continue
                if not np.isfinite(atlas[j]) or atlas[j]<=0 or d*(u["c"]-u["o"])<.35*atlas[j]:
                    continue
                if d*(u["c"]-threshold)<=0 or d*(base[j-1]["c"]-threshold)>0:
                    continue
                counts["Follow-through"]+=1
                entry=u["c"]
                sl=float(wick-d*.25*atlas[j])
                risk=d*(entry-sl)
                tp=entry+4*(entry-sl)
                if risk<=0 or min(sl,tp)<=0:
                    break
                obstacles=[d*(p.price-entry) for p in pools if p.side==-d and d*(p.price-entry)>0
                           and room(idx,j+1,p,-d,highs if d==1 else lows)]
                if obstacles and min(obstacles)<1.5*risk:
                    break
                counts["1.5R room"]+=1
                if u["end"]*1000<end:
                    counts["READY"]+=1
                    rows[name].append(dict(d=d,signal_t=u["end"],key=f"{pool.tf}:{pool.origin}:{b['end']}",
                                           entry=entry,sl=sl,tp=tp,sweep=b["end"],poi_tf=zone.tf,pool_tf=pool.tf))
                break
    return rows,funnels,diagnostics


def run(symbol,catalog):
    replay.FRAMES=("1m","5m","15m","1H","4H","Daily")
    info=catalog["symbols"][symbol]
    with np.load(replay.DATA/info["file"]) as snapshot:
        ticks=snapshot["q"][:,:3].copy()
    ticks[:,0]+=offset*1000
    start,end=(catalog[k]+offset*1000 for k in ("start","end"))
    bars=replay.candles(symbol,ticks,start,end)
    h1,h4=(bars[tf] for tf in ("1H","4H"))
    close1,close4=([b["end"] for b in rows] for rows in (h1,h4))
    @lru_cache(maxsize=None)
    def mapped(n,m):
        return map_context(h1[max(0,n-500):n],h4[max(0,m-500):m]) if min(n,m)>=50 else None
    def at(t):
        return mapped(bisect_right(close1,t),bisect_right(close4,t))
    results=[]
    for tf in TIMEFRAMES:
        rows,funnel,diagnostics=audit(bars,tf,start,end,at)
        for label,setups in rows.items():
            # The current scanner checks the most recent available sweep first.
            per_close={}
            for x in sorted(setups,key=lambda x:(x["signal_t"],-x["sweep"])):
                per_close.setdefault(x["signal_t"],x)
            summary,trades=replay.execute(label,symbol,ticks,list(per_close.values()),info)
            record=dict(tf=tf,**summary,gates={k:funnel[label][k] for k in GATES},
                        independent_htf_sweeps=diagnostics["HTF sweep independent of POI"],
                        invalidated=diagnostics[label+" invalidated before break"],fills=trades)
            results.append(record)
            print(symbol,tf,label,record["gates"],summary["trades"],summary["net_usd"],flush=True)
    return results


if __name__=="__main__":
    replay.FRAMES=("1m","5m","15m","1H","4H","Daily")
    catalog=json.loads((replay.DATA/"catalog.json").read_text())
    with ProcessPoolExecutor(2) as workers:
        results=[row for market in workers.map(run,replay.SYMBOLS,[catalog]*2) for row in market]
    out=here/"mtf_gate_audit"
    out.mkdir(exist_ok=True)
    (out/"results.json").write_text(json.dumps(results,indent=2,default=lambda v:v.item()),encoding="utf8")
    tabular=[]
    for record in results:
        row={k:v for k,v in record.items() if k not in ("fills","gates","rejects","exits")}
        row.update({f"gate_{k}":v for k,v in record["gates"].items()})
        tabular.append(row)
    with (out/"comparison.csv").open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(tabular[0]))
        w.writeheader()
        w.writerows(tabular)
