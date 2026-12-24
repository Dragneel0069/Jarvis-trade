"""Offline MTF research with actual archived Elefin ticks, no trading connection."""
import argparse
import json
import sys
from pathlib import Path
from bisect import bisect_right
from datetime import datetime, timezone

ROOT=Path(__file__).resolve().parent
sys.path[:0]=[str(ROOT/"core"),str(ROOT/"research_dec")]
import numpy as np
import mtf_h1_vs_m5 as historic
from mtf_h1_vs_m5 import candles, execute
from mtf_zone_retest import scan
from strategy_lab import ARCHIVE, stats, monte_carlo
from engine import atr

VARIANTS=("Current rules","Strong structure break","Strong break + retest","Stronger 0.25 ATR break")
FILTER_VARIANTS=("Current rules","4H + 1H aligned","Spread ≤ 20% of stop","Alignment + spread","Spread ≤ 10% of stop","Spread ≤ 35% of stop")


def signals(bars,ticks,start,end,step):
    stamps={tf:[b["end"] for b in bs] for tf,bs in bars.items()}
    cache={}
    candidates={v:[] for v in VARIANTS}
    stamp=ticks[:,0]
    decay={h:[] for h in (5,15,30,60)}
    for i,t in enumerate(stamps["5m"]):
        if not start<=t*1000<end:
            continue
        history={tf:bars[tf][max(0,(j:=bisect_right(stamps[tf],t))-500):j] for tf in bars}
        card=scan(history,step,cache)
        if card["stage"]!="READY":
            continue
        candidates[VARIANTS[0]].append(card)
        q=stamp.searchsorted(t*1000)
        if q>=len(ticks) or stamp[q]>t*1000+300000:
            continue
        side=card["d"]
        entry=ticks[q,2 if side==1 else 1]
        for horizon in decay:
            future=stamp.searchsorted(t*1000+horizon*60000)
            if future<len(stamp) and stamp[future]<=t*1000+horizon*60000+60000:
                mark=ticks[future,1 if side==1 else 2]
                decay[horizon].append(1e4*side*(mark-entry)/entry)
        level=card.get("guideLevels",{}).get("5m structure break")
        bar=history["5m"][-1]
        if level is None:
            for v in VARIANTS[1:]: candidates[v].append(card)
            continue
        span=bar["h"]-bar["l"]
        spread=ticks[q,2]-ticks[q,1]
        strong=(span>0 and side*(bar["c"]-bar["o"])>0 and abs(bar["c"]-bar["o"])>=.5*span
                and side*(bar["c"]-level)>=max(spread,.15*atr(history["5m"][-20:]))
                and (bar["h"]-bar["c"] if side==1 else bar["c"]-bar["l"])<=span/3)
        if not strong: continue
        candidates[VARIANTS[1]].append(card)
        if side*(bar["c"]-level)>=max(spread,.25*atr(history["5m"][-20:])):
            candidates[VARIANTS[3]].append(card)
        for retest in bars["5m"][i+1:i+4]:
            if retest["end"]*1000>=end or retest["t"]>t+600:
                break
            if side*(retest["c"]-level)<=0:
                break
            if retest["l"]<=level<=retest["h"]:
                if side*(retest["c"]-card["sl"])>0:
                    updated=dict(card,signal_t=retest["end"],entry=retest["c"],
                                 tp=retest["c"]+4*side*abs(retest["c"]-card["sl"]))
                    candidates[VARIANTS[2]].append(updated)
                break
    return candidates,[dict(minutes=h,samples=len(v),mean_bps=round(float(np.mean(v)),3) if v else None)
                       for h,v in decay.items()]


def model_signals(symbol, model, bars, ticks, start, end, info, meta, catalog):
    import engine
    import liquidity4h
    import institutional_engine as ie
    import institutional_strategies as institutional
    from demo_signals import complete
    from strategy_alignment import model_alignment
    from playbook.models import analyze
    from playbook.feed import Bar
    stamps={tf:[b["end"] for b in bs] for tf,bs in bars.items()}
    profile=meta["assets"].get(symbol,{}).get("profile",{})
    base_quote={**profile,"min_tick":info["tick"],"demo_stop_advisory":True}
    found={v:[] for v in FILTER_VARIANTS}
    decay={h:[] for h in (5,15,30,60)}
    owners={}
    config=ie.settings(meta.get("settings"))
    if model in ie.NAMES: config["enabled"]=[model]
    context=None
    previous_ends={}
    twin, inverse=ie.resolve_twin(symbol,catalog["symbols"],config)
    twin_bars=[]
    if twin in catalog["symbols"]:
        from common import offset
        with np.load(ARCHIVE/catalog["symbols"][twin]["file"]) as ar:
            twin_ticks=ar["q"][:,:3].copy()
        twin_ticks[:,0]+=offset*1000
        twin_bars=candles(twin,twin_ticks,catalog["start"]+offset*1000,end)["5m"]
    twin_stamps=[b["end"] for b in twin_bars]
    trigger="1m" if model=="sniper" else "15m" if model in ("course4h","liquidity4h","jarvis4") else "5m"
    import ranked
    from common import offset
    ranked_cache={}
    orb={}
    if model=="jarvis4":
        from common import offset
        market=[Bar(b["t"]-offset,b["o"],b["h"],b["l"],b["c"],b["v"],0) for b in bars["5m"]]
        for item in analyze(market,[],{"tick":info["tick"],"lotMin":info["lot"],"lotStep":info["step"]},
                            {"enabled":[4],"orbRetest":False,"lots":info["lot"]}):
            t=item["time"]+offset
            orb.setdefault(t,[]).append(dict(item,model=model,signal_t=t,key=str(t),stage="READY"))
    seen=set()
    for t in stamps[trigger]:
        if not start<=t*1000<end:continue
        qidx=ticks[:,0].searchsorted(t*1000)
        if qidx>=len(ticks) or ticks[qidx,0]>t*1000+300000:continue
        bid,ask=map(float,ticks[qidx,1:3])
        q=dict(base_quote,raw_time=t,bid=bid,ask=ask,spread=ask-bid)
        history={tf:bars[tf][max(0,(j:=bisect_right(stamps[tf],t))-500):j] for tf in bars}
        if model=="jarvis4":
            cards=orb.get(t,[])
        elif model in ranked.LABELS:
            cards=ranked.scan(ranked_cache,history["5m"],dict(q,clock_delta=-offset,min_tick=info["tick"]),t)
        elif model=="liquidity4h":
            cards=[liquidity4h.scan(symbol,history["4H"],history["15m"],q)]
        elif model in ie.NAMES:
            k=bisect_right(twin_stamps,t)
            cards=[institutional.live_card(c,history,q,config) for c in institutional.scan(history,q,config,owners,twin_bars[max(0,k-500):k] or None,inverse)]
        else:
            if any(len(history.get(tf,[]))<100 for tf in engine.TF):continue
            ends={tf:b[-1]["end"] for tf,b in history.items()}
            changed={tf for tf,end_t in ends.items() if previous_ends.get(tf)!=end_t}
            context=engine.prepare_context(history,context,changed)
            previous_ends=ends
            cards=engine.analyze(history,q,context=context,include_sniper=model=="sniper",include_legacy=False)["models"]
        for c in cards:
            if c.get("model")!=model or c.get("signal_t")!=t or not c.get("entry") or not c.get("sl"):continue
            if model!="jarvis4" and not complete(c) and not (model in ie.NAMES and ie.executable(c)):continue
            if (c["key"],c["d"]) in seen:continue
            seen.add((c["key"],c["d"]))
            d=c["d"];risk=d*(c["entry"]-c["sl"])
            if risk<=0:continue
            card=dict(c,tp=c.get("tp") or c["entry"]+4*d*risk)
            found[FILTER_VARIANTS[0]].append(card)
            aligned=engine.structure(history["4H"])["d"]==engine.structure(history["1H"])["d"]==d
            tight=ask-bid<=.2*risk
            if aligned:found[FILTER_VARIANTS[1]].append(card)
            if tight:found[FILTER_VARIANTS[2]].append(card)
            if aligned and tight:found[FILTER_VARIANTS[3]].append(card)
            if ask-bid<=.10*risk:found[FILTER_VARIANTS[4]].append(card)
            if ask-bid<=.35*risk:found[FILTER_VARIANTS[5]].append(card)
            entry=ask if d==1 else bid
            for h,values in decay.items():
                i=ticks[:,0].searchsorted((t+h*60)*1000)
                if i<len(ticks) and ticks[i,0]<(t+h*60+60)*1000:
                    values.append(1e4*d*(ticks[i,1 if d==1 else 2]-entry)/entry)
    return found,[dict(minutes=h,samples=len(v),mean_bps=round(float(np.mean(v)),3) if v else None) for h,v in decay.items()]


def run(symbol, days=7, model="mtf_liquidity_sd", secondary=""):
    catalog=json.loads((ARCHIVE/"catalog.json").read_text())
    info=catalog["symbols"][symbol]
    from common import offset
    with np.load(ARCHIVE/info["file"]) as archive:
        ticks=archive["q"][:,:3].copy()
    ticks[:,0]+=offset*1000
    start=max(catalog["start"]+offset*1000,catalog["end"]+offset*1000-days*86400000)
    end=catalog["end"]+offset*1000
    from common import meta
    historic.FRAMES=("1m","5m","15m","1H","4H","Daily")
    bar_data=candles(symbol,ticks,catalog["start"]+offset*1000,end)
    if model=="mtf_liquidity_sd":
        setups,decay=signals(bar_data,ticks,start,end,info["tick"])
    else:
        setups,decay=model_signals(symbol,model,bar_data,ticks,start,end,info,meta,catalog)
    if secondary:
        if secondary==model: raise ValueError("Select distinct confirmation strategies")
        if secondary=="mtf_liquidity_sd":
            other,_=signals(bar_data,ticks,start,end,info["tick"])
        else:
            other,_=model_signals(symbol,secondary,bar_data,ticks,start,end,info,meta,catalog)
        baseline=next(iter(setups.values()))
        other_baseline=next(iter(other.values()))
        agreement={(c["signal_t"],c["d"]) for c in other_baseline}
        setups["Quant Lab: two-model consensus"]=[c for c in baseline if (c["signal_t"],c["d"]) in agreement]
    variants=tuple(setups)
    # Each chronological fold is replayed independently so exits cannot leak into selection.
    boundaries=np.linspace(start,end,5).astype(np.int64)
    folds=[]
    combined={n:[] for n in variants}
    trade_rows=[]
    for i in range(4):
        a,b=boundaries[i:i+2]
        segment=ticks[(ticks[:,0]>=a)&(ticks[:,0]<b)]
        current={}
        for label,items in setups.items():
            calls=[c for c in items if a<=c["signal_t"]*1000<b]
            if not len(segment): continue
            _,trades=execute(label,symbol,segment,calls,info)
            for row in trades:
                # Convert JPY account quote P/L to USD (USDJPY) or R for GBPJPY.
                if info["profit"]=="JPY" and symbol=="USDJPY":
                    row["net_usd"]/=row["exit"]
                elif info["profit"]!="USD":
                    row["net_usd"]=row["net_usd"]/(abs(row["entry"]-row["initial_SL"])*info["contract"]*info["lot"])
                row["fold"]=i+1
            vals=[r["net_usd"] for r in sorted(trades,key=lambda r:r["exit_index"])]
            current[label]=stats(vals)
            combined[label].extend(vals)
            trade_rows.extend(trades)
        if i:
            training={k:sum(f["metrics"].get(k,{}).get("net",0)-f["metrics"].get(k,{}).get("drawdown",0) for f in folds) for k in variants}
            eligible=[k for k in variants if sum(f["metrics"].get(k,{}).get("trades",0) for f in folds)>=3]
            winner=max(eligible,key=lambda k:training[k]) if eligible else None
        else: winner=None
        folds.append(dict(window=i+1,selected_before_window=winner,metrics=current))
    # Report chronological selections and a cost stress diagnostic without re-fitting.
    validated=[]
    for variant,values in combined.items():
        r=stats(values)
        selected_rows=[x for x in trade_rows if x["variant"]==variant]
        daily={}
        stressed=[]
        for x in selected_rows:
            day=x["exit_IST"][:10]
            daily[day]=daily.get(day,0)+x["net_usd"]
            cost=x["spread"]*info["contract"]*info["lot"]
            if info["profit"]=="JPY":
                cost=cost/x["exit"] if symbol=="USDJPY" else cost/(abs(x["entry"]-x["initial_SL"])*info["contract"]*info["lot"])
            stressed.append(x["net_usd"]-cost)
        r.update(variant=variant,extra_spread_stress_net=stats(stressed)["net"],
                 monte_carlo=monte_carlo([daily[k] for k in sorted(daily)]))
        validated.append(r)
    chart_bars=[b for b in bar_data["5m"] if start<=b["t"]*1000<end]
    chart=[[datetime.fromtimestamp(b["t"]-offset,timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
            b["o"],b["h"],b["l"],b["c"],b["v"]] for b in chart_bars]
    return dict(symbol=symbol,model=model,secondary=secondary,chart=chart,results=validated,
                folds=folds,decay=decay,trades=trade_rows,source="Elefin archived bid/ask ticks",
                unit="R" if info["profit"]!="USD" and symbol!="USDJPY" else "USD",
                first=datetime.fromtimestamp(start/1000-offset,timezone.utc).isoformat(),
                last=datetime.fromtimestamp(end/1000-offset,timezone.utc).isoformat(),
                assumptions="Current model scanner, archived ticks, 4R and shared trailing function. Fold ends marked to market. DD is realized/marked fold-end trade sequence. Extra spread stress deducts one observed entry spread from each result. Gap and spread gates approximated. No commission or swap model. Selection ranks net less realized DD, min three prior samples; final fold held out within this experiment. No independent external holdout. Model consensus requires same closed timestamp and direction.")


if __name__=="__main__":
    parser=argparse.ArgumentParser()
    parser.add_argument("symbol")
    parser.add_argument("days",type=int)
    parser.add_argument("output",type=Path)
    parser.add_argument("--model",default="mtf_liquidity_sd")
    parser.add_argument("--secondary",default="")
    args=parser.parse_args()
    try:
        result=run(args.symbol,args.days,args.model,args.secondary)
        args.output.write_text(json.dumps(result,allow_nan=False,default=lambda value: value.item() if isinstance(value,np.generic) else str(value)),encoding="utf8")
    except Exception as exc:
        args.output.write_text(json.dumps({"error":str(exc)}),encoding="utf8")
        raise

