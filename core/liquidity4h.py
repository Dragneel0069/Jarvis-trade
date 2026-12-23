"""Double sweep. All timestamps are broker seconds. No terminal access."""
from statistics import mean
from math import ceil, isfinite
from demo_policy import scan_seconds
from engine import pivot_at

NAME = "Jarvis 4H Liquidity Sweep"
# Historical replay defaults, not a live allowlist.
PAIRS = {"EURUSD": .0001, "GBPJPY": .01}
REFERENCE = "major"
RULES = ("4H wick sweep", "30m internal swing", "30m CHoCH or BOS", "15m second sweep", "15m reclaim", "Cost check")
WAIT = ("Watch unswept H4 swings. No 4H close required.",
        "Wait for a confirmed internal lower high or higher low.",
        "Wait for a 30m close through the intervening swing.",
        "Wait for price to sweep the internal swing.",
        "Wait for a 15m close back across the swept level.")


def price_unit(symbol, q, tick=None):
    """One FX pip or one tradable tick for other scanner instruments."""
    tick = tick if tick is not None else q.get("min_tick")
    if not q.get("asset_class") and symbol in PAIRS:
        return PAIRS[symbol]
    if not isinstance(tick, (float, int)) or not isfinite(tick) or tick <= 0:
        return None
    if q.get("asset_class") == "forex":
        digits = q.get("digits")
        if digits not in (2, 3, 4, 5):
            return None
        return max(tick, .01 if digits <= 3 else .0001)
    return tick


def cost_ok(spread, pip, distance):
    return spread >= 0 and spread + pip <= .15*distance + 1e-12


def pattern(bars, d, begin, extreme):
    # Search backwards for the last confirmed LH/HL before a fresh structural break.
    side, other = ("l","h") if d==1 else ("h","l")
    for j in range(len(bars)-2, 1, -1):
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


def replay(symbol,h4,m,mode=REFERENCE,*,unit=None):
    """Yield the state at each M15 close. Older snapshots must be consumed immediately."""
    pip=unit if unit is not None else PAIRS[symbol]
    pool={1:{},-1:{}}
    hidx=0
    levels={};spent=set();half=[];active=None
    for i,b in enumerate(m):
        while hidx<len(h4) and h4[hidx]["end"]<=b["t"]:
            if mode=="major":
                for d,side in ((1,"l"),(-1,"h")):
                    for price in list(pool[d]):
                        if d*(h4[hidx][side]-price)<0:
                            del pool[d][price]
            for p in pivot_at(h4,hidx):
                if mode=="major":
                    pool[1 if p["kind"]=="L" else -1].setdefault(p["p"],p["t"])
                    continue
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
        if mode=="major":
            levels={}
            for d,side in ((1,"l"),(-1,"h")):
                taken=[v for v in pool[d] if d*(b[side]-v)<0]
                if taken:
                    hits.append((d,min(taken,key=lambda price:d*price),side))
                    for price in taken:del pool[d][price]
                if pool[d]:
                    near=max(pool[d],key=lambda price:d*price)
                    levels[d]=(near,pool[d][near])
        for d,(price,stamp) in (levels.items() if mode!="major" else ()) :
            side="l" if d==1 else "h"
            if (d,stamp) not in spent and d*(b[side]-price)<0:
                spent.add((d,stamp));hits.append((d,price,side))
        if active:
            d=active["d"];side=active["side"]
            if d*(b[side]-active["outer"])<0:
                if active["n"]<3 and not active.get("broken"):
                    level=next((v for side_d,v,_ in hits if side_d==d),active["level"])
                    active=dict(d=d,side=side,start=active["start"],anchor=b["t"],
                                outer=b[side],level=level,n=1)
                else:
                    active=None
                    hits=[v for v in hits if v[0]==-d]

        if not active and len(hits)==1:
            d,price,side=hits[0]
            active=dict(d=d,side=side,start=b["t"],anchor=b["t"],outer=b[side],level=price,n=1)
        if active:
            u=active;d=u["d"];side=u["side"]
            if u.get("confirm_at"):
                # A structural close can precede pivot confirmation by one bar.
                # Freeze the outer extreme at the break, never backdate entry.
                if d*(b[side]-u["internal"])<0:
                    active=None
                elif b["end"]>=u["confirm_at"]:
                    u.pop("confirm_at")
                    u["n"]=3
            elif u["n"]>=3:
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
                    confirmed=b["end"]>=pt+5400
                    if confirmed or d*(b["c"]-line)>0:
                        u.update(n=2,internal=level,line=line,pivot=pt)
                    if d*(b["c"]-line)>0:
                        u.update(broken=b["end"])
                        if confirmed:u["n"]=3
                        else:u["confirm_at"]=pt+5400
                elif u["n"]==2:
                    active={k:u[k] for k in ("d","side","start","anchor","outer","level")}
                    active["n"]=1
        yield i,active,levels


def scan(symbol,h4,m,q,mode=REFERENCE):
    pip=price_unit(symbol,q)
    card=dict(model="liquidity4h",name=NAME,stage="WAIT",tf=15,d=0,direction="Wait",
              checks=[],key="",reason=WAIT[0],guideLevels={})
    if pip is None:
        card.update(reason="Waiting for valid broker tick size or FX precision.")
        return card
    if len(m)<96 or len(h4)<10:return card
    if isinstance(h4,History):
        u,levels=h4.state(symbol,m,mode,pip)
    else:
        for _,u,levels in replay(symbol,h4,m,mode,unit=pip):pass
    card["guideLevels"]={("4H high" if d<0 else "4H low"):v[0] for d,v in levels.items()}
    if not u:return card
    d=u["d"];n=u["n"]
    guide={label:u[k] for k,label in [('level','4H level'),('outer','Locked wick' if u.get('broken') else 'Developing wick'),('line','30m break'),('internal','Internal HL' if d==1 else 'Internal LH'),('tip','Second wick')] if k in u}
    card.update(stage="WATCH" if n<3 else "FORMING",d=d,direction="Long" if d==1 else "Short",
                checks=list(RULES[:n]),guideLevels=guide,key=f"DS:{mode}:{u['start']}:{d}")
    if n<5:
        card.update(reason="Break recorded. Waiting for the second 30m pivot confirmation bar." if u.get("confirm_at") else WAIT[n]);return card
    tick=q.get("min_tick") or pip/10
    sl=round(-d*ceil(-d*u["sl"]/tick-1e-8)*tick,9)
    entry=u["entry"]
    card.update(signal_t=u["end"],entry=entry,sl=sl,tp=round(entry+4*(entry-sl),9),rr=4)
    if not 0<=q["raw_time"]-u["end"]<=scan_seconds(q):
        card.update(stage="EXPIRED",reason="15m reclaim outside entry window.")
    elif q.get("review_required") or q.get("trade_mode") in (0,3,2 if d==1 else 1):
        card.update(stage="REVIEW",reason="Check broker permissions.")
    elif not cost_ok(q["spread"],pip,d*((q["ask"] if d==1 else q["bid"])-sl)):
        card.update(stage="REVIEW",reason="Spread plus cost buffer exceeds 15% of live stop distance.")
    else:
        card.update(stage="READY",checks=list(RULES),reason="Double sweep confirmed. Initial 4R with shared trailing.")
    return card


class History:
    # Persistent closed bars in the account's scanner directory.
    def __init__(self,path):
        import json
        self.path=path
        self.bars=json.loads(path.read_text(encoding="utf8")) if path.exists() else []
        self.signature=None
        self.cached=None

    def __len__(self):
        return len(self.bars)

    def update(self,bars):
        if bars==self.bars[-len(bars):]:return
        if self.bars and (bars[0]['t']>self.bars[-1]['t'] or bars[-1]['t']<self.bars[-1]['t']):
            raise ValueError("H4 archive needs overlapping broker history")
        import aurora_demo_execution as broker
        merged=[z for z in self.bars if z['t']<bars[0]['t']]+list(bars)
        self.path.parent.mkdir(parents=True,exist_ok=True)
        broker.atomic(self.path,merged)
        self.bars=merged
        self.signature=None

    def state(self,symbol,m,mode,unit=None):
        key=(symbol,mode,unit,tuple((b['t'],b['h'],b['l'],b['c']) for b in m))
        if key!=self.signature:
            for _,u,levels in replay(symbol,self.bars,m,mode,unit=unit):pass
            self.cached=(u,levels)
            self.signature=key
        return self.cached


def live(item,root,symbol,data,q):
    path=root/'swing_history'/(symbol+'.json')
    try:
        hist=item.get('sweep_history')
        if hist is None or hist.path!=path:
            hist=item['sweep_history']=History(path)
        hist.update(data['4H'])
        return scan(symbol,hist,data['15m'],q)
    except (OSError,ValueError,TypeError,KeyError,IndexError) as exc:
        return dict(model='liquidity4h',name=NAME,stage='WAIT',tf=15,d=0,direction='Wait',
                    checks=[],key='',reason='H4 history unavailable. '+type(exc).__name__)
