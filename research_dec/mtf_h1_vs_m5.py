"""Run a paired tick replay on the saved Elefin quote snapshot."""
from bisect import bisect_right
from collections import Counter
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path
import csv
import json
import numpy as np

from common import e, meta, here, offset, dt
from safety import broker, donchian_levels, IST, Blocked
import mtf_h1_baseline as original
import mtf_liquidity_sd as updated

DATA = here.parent.parent / "Nautilus_Research_Lab" / "data"
OUTPUT = here / "mtf_h1_vs_m5"
SYMBOLS = ("XAUUSD", "EURUSD")
FRAMES = ("5m", "1H", "4H", "Daily")
VARIANTS = ("Old H1", "Updated 5m")


def ist(raw_ms):
    return dt.datetime.fromtimestamp(raw_ms/1000-offset, IST).isoformat(timespec="seconds")


def candles(symbol, ticks, start, end):
    bars={}
    raw=ticks[:,0].astype(np.int64)
    prices=ticks[:,1]
    with np.load(here/(symbol+".npz")) as archive:
        for tf in FRAMES:
            seconds=e.TF[tf]
            interval=seconds*1000
            cutoff=(start+interval-1)//interval*interval
            historical=[dict(t=int(t),end=int(t)+seconds,o=o,h=h,l=l,c=c,v=v)
                        for t,o,h,l,c,v,_,_ in archive[tf].tolist()
                        if 1000*t<cutoff and (t+seconds)*1000<=end]
            group=raw//interval
            ix=np.r_[0,np.flatnonzero(np.diff(group))+1]
            next_ix=np.r_[ix[1:],len(raw)]
            highs=np.maximum.reduceat(prices,ix)
            lows=np.minimum.reduceat(prices,ix)
            for n,(i,j) in enumerate(zip(ix,next_ix)):
                t=int(group[i])*seconds
                if t*1000<cutoff or (t+seconds)*1000>end:
                    continue
                historical.append(dict(t=t,end=t+seconds,o=float(prices[i]),h=float(highs[n]),
                                       l=float(lows[n]),c=float(prices[j-1]),v=int(j-i)))
            assert all(b["end"]>a["end"] for a,b in zip(historical,historical[1:]))
            bars[tf]=historical
    return bars


def signals(bars,start,end):
    stamps={tf:[b["end"] for b in bs] for tf,bs in bars.items()}
    context_cache={}
    found={k:[] for k in VARIANTS}
    for trigger,label in (("1H","Old H1"),("5m","Updated 5m")):
        for t in stamps[trigger]:
            if not start<=t*1000<end:
                continue
            context={}
            for tf in FRAMES:
                i=bisect_right(stamps[tf],t)
                context[tf]=bars[tf][max(0,i-500):i]
            card=original.scan(context) if trigger=="1H" else updated.scan(context,context_cache)
            if card and card["stage"]=="READY":
                assert card["signal_t"]==t
                found[label].append(card)
        print(label,len(found[label]),flush=True)
    return found


def exit_path(ticks,i,d,entry,sl,target,step,gap):
    initial_sl=sl
    unit=d*(entry-sl)
    record={"plan":{"entry_kind":"demo-complete","model":"mtf_liquidity_sd","d":d,"tick_size":step,"sl":sl}}
    mark=ticks[:,1 if d==1 else 2]
    signed=d*mark
    peak=d*entry
    trigger=d*entry+unit
    j=i
    while j<len(mark):
        # Check broker protection before a modification on the same quote.
        last=min(j+8192,len(mark))
        window=signed[j:last]
        matches=np.flatnonzero((window<=d*sl+1e-10)|(window>=min(d*target,trigger)-1e-10))
        if not len(matches):
            j=last
            continue
        j+=int(matches[0])
        q=float(mark[j])
        if d*(q-sl)<=1e-10:
            return j,q,"SL" if sl==initial_sl else "Trailing SL"
        if d*(q-target)>=-1e-10:
            return j,target,"TP"
        peak=max(peak,d*q)
        new_sl,new_tp,_=donchian_levels(record,entry,d*peak,sl,target)
        if d*(q-new_sl)>0 and d*(new_tp-q)>0 and min(d*(q-new_sl),d*(new_tp-q))+1e-10>=gap:
            sl,target=new_sl,new_tp
            reached=4*(peak-d*entry)/unit
            trigger=d*entry+max(2,(np.floor(reached+1e-8)+1)/4)*unit
            if trigger<=peak+1e-10:
                trigger=peak+step
        j+=1
    return len(mark)-1,float(mark[-1]),"End mark"


def execute(label,symbol,ticks,setups,info):
    tick, gap, lot=info["tick"],info["gap"],info["lot"]
    mult=info["contract"]*lot
    stamp=ticks[:,0]
    rejects=Counter()
    consumed=set()
    trades=[]
    for x in setups:
        d=x["d"]
        pair=(x["key"],d)
        if pair in consumed:
            rejects["Repeated setup"]+=1
            continue
        t=x["signal_t"]*1000
        i,k=stamp.searchsorted([t,t+300001])
        sl=broker.round_tick(x["sl"],tick,d==-1)
        distance=d*(x["entry"]-x["sl"])
        if not i<k or distance<=0:
            rejects["No fresh quote or invalid reference stop"]+=1
            continue
        window=ticks[i:k]
        entry_side=2 if d==1 else 1
        exit_side=1 if d==1 else 2
        spread=window[:,2]-window[:,1]
        sl_room=d*(window[:,exit_side]-sl)
        valid=np.flatnonzero((spread<=.5*distance+1e-10)&(sl_room>0)&(sl_room+1e-10>=gap)
                             &(d*(x["tp"]-window[:,entry_side])>0))
        if not len(valid):
            rejects["Spread or protective price gate"]+=1
            continue
        i+=int(valid[0])
        entry=float(ticks[i,entry_side])
        try:
            target=broker.demo_target(entry,sl,d,tick,x["tp"])
        except Blocked:
            rejects["Broker target"]+=1
            continue
        opposite=[r for r in trades if r["d"]!=d and r["exit_index"]>i]
        if opposite:
            reverse=float(ticks[i,entry_side])
            if any(r["d"]*(reverse-r["entry"])<=0 or t<=stamp[r["entry_index"]] for r in opposite):
                rejects["Opposite position without positive P/L"]+=1
                continue
            for r in opposite:
                r.update(exit_index=i,exit=reverse,reason="Profitable reversal")
        j,price,reason=exit_path(ticks,i,d,entry,sl,target,tick,gap)
        trades.append(dict(symbol=symbol,variant=label,side="BUY" if d==1 else "SELL",d=d,
                           signal_IST=ist(t),entry_index=i,entry=entry,initial_SL=sl,initial_TP=target,
                           exit_index=j,exit=price,reason=reason,spread=float(ticks[i,2]-ticks[i,1]),
                           lot=lot,setup=x["key"]))
        consumed.add(pair)

    realized=np.zeros(len(ticks))
    floating=np.zeros(len(ticks))
    for r in trades:
        i,j=r["entry_index"],r["exit_index"]
        mark=ticks[i:j,1 if r["d"]==1 else 2]
        floating[i:j]+=(mark-r["entry"])*r["d"]*mult
        value=(r["exit"]-r["entry"])*r["d"]*mult
        realized[j]+=value
        r.update(net_usd=round(value,8), entry_IST=ist(stamp[i]),exit_IST=ist(stamp[j]))
    closed=np.r_[0,realized.cumsum()]
    equity=closed.copy()
    equity[1:]+=floating
    amounts=np.array([r["net_usd"] for r in trades])
    n=len(trades)
    wins=int(np.count_nonzero(amounts>1e-8))
    losses=int(np.count_nonzero(amounts< -1e-8))
    assert abs(closed[-1]-sum(amounts))<1e-5
    summary=dict(symbol=symbol,variant=label,ready=len(setups),trades=n,wins=wins,losses=losses,
                 flat=n-wins-losses,win_pct=round(wins*100/n,2) if n else None,
                 net_usd=round(closed[-1],2),max_drawdown_usd=round(float((np.maximum.accumulate(equity)-equity).max()),2),
                 closed_drawdown_usd=round(float((np.maximum.accumulate(closed)-closed).max()),2),
                 rejects=dict(rejects),exits=dict(Counter(r["reason"] for r in trades)))
    return summary,trades


def market(symbol,catalog):
    info=catalog["symbols"][symbol]
    with np.load(DATA/info["file"]) as data:
        ticks=data["q"][:,:3].copy()
    ticks[:,0]+=offset*1000
    assert np.all(np.diff(ticks[:,0])>=0) and np.all(ticks[:,1]<=ticks[:,2])
    start,end=(catalog[k]+offset*1000 for k in ("start","end"))
    assert ticks[0,0]>=start and ticks[-1,0]<end
    coverage=dict(start=ist(start),end=ist(end),first=ist(ticks[0,0]),last=ist(ticks[-1,0]),
                  quote_ticks=len(ticks),file=info["file"],lot=info["lot"])
    bars=candles(symbol,ticks,start,end)
    found=signals(bars,start,end)
    results,trades=[],[]
    for label,setups in found.items():
        summary,rows=execute(label,symbol,ticks,setups,info)
        results.append(summary)
        trades.extend(rows)
    print(symbol, results,flush=True)
    return symbol,coverage,results,trades


def main():
    catalog=json.loads((DATA/"catalog.json").read_text(encoding="utf8"))
    assert catalog["source"]=="Elefin MT5" and catalog["shift"]==offset
    with ProcessPoolExecutor(2) as pool:
        reports=list(pool.map(market,SYMBOLS,[catalog]*len(SYMBOLS)))
    OUTPUT.mkdir(exist_ok=True)
    package=dict(coverage={s:c for s,c,_,_ in reports},results=[x for _,_,r,_ in reports for x in r])
    (OUTPUT/"summary.json").write_text(json.dumps(package,indent=2),encoding="utf8")
    for name,rows in (("comparison",package["results"]),("trades",[x for _,_,_,r in reports for x in r])):
        if not rows:
            continue
        with (OUTPUT/(name+".csv")).open("w",newline="",encoding="utf-8-sig") as f:
            writer=csv.DictWriter(f,fieldnames=list(rows[0]))
            writer.writeheader()
            writer.writerows(rows)
    print(json.dumps(package,indent=2),flush=True)


if __name__=="__main__":
    main()
