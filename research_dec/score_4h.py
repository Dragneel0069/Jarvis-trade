"""Offline DEMO comparison. No broker connection or requests."""
from compare_4h import out, variants
from common import load, start, end, offset, meta, json, dt, np
from safety import donchian_levels,broker,Blocked,IST
import csv
from collections import Counter

def stamp(t):
    return dt.datetime.fromtimestamp(t-offset,IST).strftime("%Y-%m-%d %H:%M")

def save(name,rows):
    if not rows:return
    with (out/(name+".csv")).open("w",newline="",encoding="utf-8-sig") as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]))
        w.writeheader()
        w.writerows(rows)

def simulate(x,minutes,idx,curve,path):
    s=x["symbol"];d=x["d"];a=meta["assets"][s];tick=a["profile"]["min_tick"]
    sl=broker.round_tick(x["sl"],tick,d==-1)
    dist=d*(x["original"]-x["sl"])
    why="Missing M1 quote"
    for t in range(x["t"],x["t"]+301,60):
        if t not in idx:continue
        i=idx[t];b=minutes[i];bid=b["o"];ask=bid+b["sp"]
        price=ask if d==1 else bid
        if d*((bid if d==1 else ask)-sl)<=0:
            why="Stop crossed";continue
        if b["sp"]>dist*.5+1e-10:
            why="Spread";continue
        try:target=broker.demo_target(price,sl,d,tick,x["tp"])
        except Blocked as problem:
            why=str(problem);continue
        break
    else:return None,why
    risk=d*(price-sl)
    assert 4-1e-8<=d*(target-price)/risk<=4+tick/risk+1e-8
    rec=dict(plan=dict(entry_kind="demo-complete",model="course4h",d=d,tick_size=tick,sl=sl))
    initial=target;stop=sl;peak=price;last=0;steps=extensions=0
    mult=a["size"]*a["lot"]
    assert a["profit"]=="USD" or s.startswith("USD")
    applied=price
    for bar in minutes[i:]:
        sp=bar["sp"] if d<0 else 0
        reason=""
        adverse,favorable=("l","h") if d==1 else ("h","l")
        order=[adverse,favorable] if path!="favorable" else [favorable,adverse]
        for field in ["o",*order,"c"]:
            p=bar[field]+sp
            if d*(p-stop)<=1e-11:
                if field!="o":p=stop
                reason="SL" if stop==sl else "BE" if abs(stop-price)<tick/2 else "Trailing SL"
                break
            if d*(p-target)>=-1e-11:
                p=target;reason="TP";break
            if d*(p-peak)>0:
                peak=p
            if (path!="delayed" or field=="c") and d*(peak-applied)>0:
                new_sl,new_tp,_=donchian_levels(rec,price,peak,stop,target)
                assert d*(new_sl-stop)>=0 and d*(new_tp-target)>=0
                if d*(p-new_sl)>0:
                    applied=peak
                    steps+=new_sl!=stop
                    extensions+=new_tp!=target
                    stop,target=new_sl,new_tp
        value=d*(p-price)*mult/(1 if a["profit"]=="USD" else p)
        curve[(bar["t"]-start)//60]+=value-last
        last=value
        if reason:break
    return dict(variant=x["variant"],sequence=path,symbol=s,setup=x["path"],side="BUY" if d==1 else "SELL",
                signal_IST=stamp(x["t"]),entry_IST=stamp(t),entry=round(price,8),lot=a["lot"],original_SL=sl,
                initial_TP=initial,SL_updates=steps,TP_extensions=extensions,last_SL=stop,last_TP=target,
                exit_IST=stamp(bar["end"]),exit=round(p,8),reason=reason or "End mark",R=round(d*(p-price)/risk,5),
                USD=round(value,7)),""

def summary(label,path,s,rows,changes):
    net=np.r_[0,changes.cumsum()]
    assert abs(net[-1]-sum(r["USD"] for r in rows))<.0001
    win=sum(r["USD"] for r in rows if r["USD"]>1e-6)
    loss=sum(r["USD"] for r in rows if r["USD"]<-1e-6)
    w=sum(r["USD"]>1e-6 for r in rows);l=sum(r["USD"]<-1e-6 for r in rows)
    n=len(rows)
    return dict(variant=label,sequence=path,symbol=s,trades=n,wins=w,losses=l,flat=n-w-l,
                win_pct=round(w*100/n,2) if n else "",gross_USD=round(win,2),loss_USD=round(loss,2),
                net_USD=round(net[-1],2),max_DD_USD=round(max(np.maximum.accumulate(net)-net),2),
                total_R=round(sum(r["R"] for r in rows),3),PF=round(-win/loss,3) if loss else "")

def run():
    signals=json.loads((out/"signals.json").read_text())
    size=(end-start)//60
    paths=["adverse","favorable","delayed"]
    curves={(v,p):np.zeros(size) for v in variants for p in paths}
    btc={}
    trades=[];skips=[];by_symbol=[]
    for s in meta["assets"]:
        bars=[b for b in load(s,"1m")["1m"] if start<=b["t"]<end]
        idx={b["t"]:i for i,b in enumerate(bars)}
        for (v,path),portfolio in curves.items():
            seen=set();used=set();sub=[];changes=np.zeros(size)
            for x in signals:
                if x["variant"]!=v or x["symbol"]!=s:continue
                identity=(x["t"],x["d"])
                if identity in used or x["key"] in seen:
                    row=None;why="Same confirmation" if identity in used else "4H setup consumed"
                else:
                    row,why=simulate(x,bars,idx,changes,path)
                if not row:
                    if path=="adverse":skips.append(dict(variant=v,symbol=s,at=stamp(x["t"]),reason=why))
                    continue
                used.add(identity);seen.add(x["key"])
                sub.append(row)
            if s=="BTCUSD":btc[v,path]=changes
            portfolio+=changes;trades.extend(sub)
            by_symbol.append(summary(v,path,s,sub,changes))
    totals=[summary(v,p,"All",[r for r in trades if r["variant"]==v and r["sequence"]==p],curve)
            for (v,p),curve in curves.items()]
    no_btc=[summary(v,p,"Ex BTCUSD",[r for r in trades if r["variant"]==v and r["sequence"]==p and r["symbol"]!="BTCUSD"],curve-btc[v,p])
            for (v,p),curve in curves.items()]
    save("without_BTC",no_btc)
    for row in totals+no_btc:
        if row["variant"] in ("Old","New"):print(*row.values())
    save("results",totals);save("symbols",by_symbol);save("trades",trades);save("skipped",skips)
    print(Counter((r["variant"],r["reason"]) for r in skips))
    print(Counter((r["variant"],r["reason"]) for r in trades if r["sequence"]=="adverse"))

if __name__=="__main__":run()
