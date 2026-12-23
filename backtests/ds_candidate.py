"""Double sweep. All timestamps are broker seconds. No terminal access."""
from statistics import mean
from math import ceil
from demo_policy import scan_seconds
from engine import pivot_at

NAME = "Jarvis 4H Liquidity Sweep"
PAIRS = {"EURUSD": .0001, "GBPJPY": .01}
REFERENCE = "swing"
RULES = ("4H wick sweep", "30m internal swing", "30m CHoCH or BOS", "15m second sweep", "15m reclaim", "Cost check")
WAIT = ("Watch the 4H extremes. No 4H close required.",
        "Wait for a confirmed internal lower high or higher low.",
        "Wait for a 30m close through the intervening swing.",
        "Wait for price to sweep the internal swing.",
        "Wait for a 15m close back across the swept level.")


def cost_ok(spread, pip, distance):
    return spread >= 0 and spread + pip <= .15*distance + 1e-12


def pattern(bars, d, begin, extreme):
    # Search backwards for the last confirmed LH/HL before a fresh structural break.
    side, other = ("l","h") if d==1 else ("h","l")
    for j in range(len(bars)-3, 0, -1):
        b=bars[j]
        if b["t"]<=begin: break
        level=b[side]
        if d*(level-extreme)<=0:continue
        if not all(d*(z[side]-level)>0 for z in bars[max(0,j-2):j]):continue
        if any(d*(z[side]-level)<0 for z in bars[j+1:]):continue
        pull=[z[other] for z in bars[:j] if z["t"]>begin]
        if not pull:continue
        line=max(pull) if d==1 else min(pull)
        if any(d*(z["c"]-line)>0 for z in bars[j:-1]):continue
        return level,line,b["t"]


def replay(symbol,h4,m,mode=REFERENCE):
    """Yield the state at each M15 close. Older snapshots must be consumed immediately."""
    pip=PAIRS[symbol]
    hidx=0
    levels={};spent=set();half=[];active=None
    for i,b in enumerate(m):
        while hidx<len(h4) and h4[hidx]["end"]<=b["t"]:
            for p in pivot_at(h4,hidx):
                levels[1 if p["kind"]=="L" else -1]=(p["p"],p["t"])
            hidx+=1
        if mode=="nine" and hidx>=9:
            for d,key in [(1,"l"),(-1,"h")]:
                z=min(h4[hidx-9:hidx],key=lambda v:d*v[key])
                levels[d]=(z[key],z["t"])
        if i and b["t"]!=m[i-1]["end"]:
            half=[];active=None
        closed=bool(i and b["end"]%1800==0 and m[i-1]["t"]==b["t"]-900)
        if closed:
            a=m[i-1]
            half.append(dict(t=a["t"],h=max(a["h"],b["h"]),l=min(a["l"],b["l"]),c=b["c"]))
            half=half[-52:]
        if active and (active["n"]==5 or b["end"]-active["start"]>86400):
            active=None
        hits=[]
        for d,(price,stamp) in levels.items():
            side="l" if d==1 else "h"
            if (d,stamp) not in spent and d*(b[side]-price)<0:
                spent.add((d,stamp));hits.append((d,price,side))
        if active:
            d=active["d"];side=active["side"]
            if d*(b[side]-active["outer"])<0:
                # Never reverse directly. Only a fresh opposite outer sweep can start a new setup.
                active=None
                hits=[v for v in hits if v[0]==-d]

        if not active and len(hits)==1:
            d,price,side=hits[0]
            active=dict(d=d,side=side,start=b["t"],anchor=b["t"],outer=b[side],level=price,n=1)
        if active:
            u=active;d=u["d"];side=u["side"]
            if u["n"]>=3:
                if u["n"]==3 and d*(b[side]-u["internal"])<0:
                    u.update(n=4,sweep=b["t"],tip=b[side])
                if u["n"]==4:
                    if b["t"]-u["sweep"]>=3600:
                        active=None
                    else:
                        if d*(b[side]-u["tip"])<0:u["tip"]=b[side]
                        if d*(b["c"]-u["internal"])>0 and i>=14:
                            pad=max(3.5*pip,.15*mean(z["h"]-z["l"] for z in m[i-14:i]))
                            u.update(n=5,end=b["end"],entry=b["c"],sl=round(u["tip"]-d*pad,9))
            elif closed:
                pivot=pattern(half,d,u["anchor"],u["outer"])
                if pivot:
                    level,line,pt=pivot
                    u.update(n=2,internal=level,line=line,pivot=pt)
                    if d*(b["c"]-line)>0:
                        u.update(n=3,broken=b["end"])
                elif u["n"]==2:
                    active=None
        yield i,active,levels


def scan(symbol,h4,m,q,mode=REFERENCE):
    pip=PAIRS[symbol]
    card=dict(model="liquidity4h",name=NAME,stage="WAIT",tf=15,d=0,direction="Wait",
              checks=[],key="",reason=WAIT[0],guideLevels={})
    if len(m)<96 or len(h4)<10:return card
    for _,u,levels in replay(symbol,h4,m,mode):pass
    card["guideLevels"]={("4H high" if d<0 else "4H low"):v[0] for d,v in levels.items()}
    if not u:return card
    d=u["d"];n=u["n"]
    guide={label:u[k] for k,label in [('level','4H level'),('outer','Original wick'),('line','30m break'),('internal','Internal HL' if d==1 else 'Internal LH'),('tip','Second wick')] if k in u}
    card.update(stage="WATCH" if n<3 else "FORMING",d=d,direction="Long" if d==1 else "Short",
                checks=list(RULES[:n]),guideLevels=guide,key=f"DS:{mode}:{u['start']}:{d}")
    if n<5:
        card.update(reason=WAIT[n]);return card
    tick=q.get("min_tick") or pip/10
    sl=round(-d*ceil(-d*u["sl"]/tick-1e-8)*tick,9)
    entry=u["entry"]
    card.update(signal_t=u["end"],entry=entry,sl=sl,tp=round(entry+4*(entry-sl),9),rr=4)
    if not 0<=q["raw_time"]-u["end"]<=scan_seconds(q):
        card.update(stage="EXPIRED",reason="15m reclaim outside entry window.")
    elif q.get("review_required") or q.get("trade_mode") in (0,3,2 if d==1 else 1):
        card.update(stage="REVIEW",reason="Check broker permissions.")
    elif not cost_ok(q["spread"],pip,d*((q["ask"] if d==1 else q["bid"])-sl)):
        card.update(stage="REVIEW",reason="Spread plus one pip exceeds 15% of live stop distance.")
    else:
        card.update(stage="READY",checks=list(RULES),reason="Double sweep confirmed. Initial 4R with shared trailing.")
    return card
