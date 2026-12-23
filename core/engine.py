"""Deterministic, read-only SMC research scanner. No trading/account API.
All times are raw feed seconds. Use only closed bars, chronological pivots.
Course models are explicit approximations, not claims of instructor equivalence.
"""
from statistics import mean
from demo_policy import scan_seconds
import sniper
import math
from market_context import CONTEXT_TFS, build_zone_registry, build_market_context
from strategy_alignment import model_alignment, CONFIRMED_MODELS, ALIGNMENT_REVIEW

TF = {'1m':60,'5m':300,'15m':900,'1H':3600,'4H':14400,'Daily':86400}
MODELS = {'five':'Personal five-star', 'course15':'Course: simplified 15m',
          'course4h':'Course: 4H / 15m', 'flip':'Course: Flip + Sweep (5m)',
          'volume':'Personal: volume continuation', 'sniper':'Course: Sniper entry (1m)'}


def side(d): return 'Bullish' if d==1 else 'Bearish' if d==-1 else 'Consolidation'
def direction(d): return 'Long' if d==1 else 'Short'
def rng(b): return b['h']-b['l']
def body(b,d): return d*(b['c']-b['o'])
def atr(bars):
    if len(bars)<2: return 0
    return mean(max(rng(b),abs(b['h']-p['c']),abs(b['l']-p['c'])) for p,b in zip(bars[-21:-1],bars[-20:])) if len(bars)>=21 else mean(rng(b) for b in bars[-20:])
def crosses(b,d,level): return d*(b['c']-level)>0

def sweep(bars,i,d,n=5):
    if i<n: return None
    b=bars[i]; prev=bars[i-n:i]
    level=min(x['l'] for x in prev) if d==1 else max(x['h'] for x in prev)
    extreme=b['l'] if d==1 else b['h']
    if d*(extreme-level)<0 and d*(b['c']-level)>0: return {'level':level,'extreme':extreme,'t':b['end']}
    return None

def pivot_at(bars,i,n=2):
    if i<2*n: return []
    j=i-n; b=bars[j]; others=bars[j-n:j]+bars[j+1:j+n+1]
    out=[]
    if all(b['h']>x['h'] for x in bars[j-n:j]) and all(b['h']>=x['h'] for x in bars[j+1:j+n+1]): out.append({'kind':'H','i':j,'t':b['t'],'p':b['h'],'known':bars[i]['end']})
    if all(b['l']<x['l'] for x in bars[j-n:j]) and all(b['l']<=x['l'] for x in bars[j+1:j+n+1]): out.append({'kind':'L','i':j,'t':b['t'],'p':b['l'],'known':bars[i]['end']})
    return out

def zone_origin(bars,start,stop,d):
    if stop<=start: return None
    ix=min(range(start,stop),key=lambda j:bars[j]['l']) if d==1 else max(range(start,stop),key=lambda j:bars[j]['h'])
    b=bars[ix]
    return {'lo':b['l'],'hi':b['h'],'t':b['t'],'i':ix,'d':d,'sweep':sweep(bars,ix,d)}

def structure(bars,n=2):
    highs=[]; lows=[]; events=[]; trend=0; protected=None; used=set(); shift=None; bos=None
    for i,b in enumerate(bars):
        for p in pivot_at(bars,i,n): (highs if p['kind']=='H' else lows).append(p)
        if not trend and len(highs)>=2 and len(lows)>=2:
            if highs[-1]['p']>highs[-2]['p'] and lows[-1]['p']>lows[-2]['p']: trend=1; protected=lows[-1]
            elif highs[-1]['p']<highs[-2]['p'] and lows[-1]['p']<lows[-2]['p']: trend=-1; protected=highs[-1]
        if not trend or i<1: continue
        d=trend; opp=-d; target=highs[-1] if d==1 and highs else lows[-1] if d==-1 and lows else None
        prev=bars[i-1]
        # Opposite break is of the protected swing, not arbitrary internal pivots.
        is_shift=protected and crosses(b,opp,protected['p']) and not crosses(prev,opp,protected['p'])
        if is_shift:
            level=protected; origin=zone_origin(bars,level['i']+1,i,opp)
            if origin is None: continue
            trend=opp; d=opp
            e={'type':'CHoCH','d':d,'t':b['end'],'bar':b['t'],'i':i,'level':level['p'],'level_t':level['t'],'zone':origin,'shift':None}
            shift=e['t']; bos=None; used.add((level['kind'],level['i'])); events.append(e)
            protected={'p':origin['lo'] if d==1 else origin['hi'],'t':origin['t'],'i':origin['i'],'kind':'L' if d==1 else 'H'}
            continue
        if not target or (target['kind'],target['i']) in used: continue
        if shift is not None and target['t']<shift: continue  # new pivot after reversal, never same event
        opposite=lows if d==1 else highs
        # Require a pullback pivot formed after the broken swing.
        pb=next((p for p in reversed(opposite) if target['i']<p['i']<i),None)
        if not pb or not crosses(b,d,target['p']) or crosses(prev,d,target['p']): continue
        origin=zone_origin(bars,target['i']+1,i,d)
        if not origin: continue
        e={'type':'BOS','d':d,'t':b['end'],'bar':b['t'],'i':i,'level':target['p'],'level_t':target['t'],'zone':origin,'shift':shift}
        events.append(e); bos=e; used.add((target['kind'],target['i']))
        protected={'p':origin['lo'] if d==1 else origin['hi'],'t':origin['t'],'i':origin['i'],'kind':'L' if d==1 else 'H'}
    latest=events[-1] if events else None
    deal=None
    if bos:
        z=bos['zone']; tail=bars[bos['i']:]; lo=z['lo'] if trend==1 else min(x['l'] for x in tail); hi=max(x['h'] for x in tail) if trend==1 else z['hi']
        if hi>lo: deal={'lo':lo,'hi':hi,'mid':(lo+hi)/2}
    phase='Unconfirmed' if not latest else 'Pullback' if deal and (bars[-1]['c']<deal['mid'] if trend==1 else bars[-1]['c']>deal['mid']) else 'Push / near extreme'
    return {'bias':side(trend),'d':trend,'protected':protected,'events':events,'bos':bos,'last':latest,'range':deal,'phase':phase,'highs':highs,'lows':lows}

def fvgs(bars):
    out=[]
    for i in range(2,len(bars)):
        b=bars[i]; a=bars[i-2]
        if b['l']>a['h']: z={'lo':a['h'],'hi':b['l'],'d':1}
        elif b['h']<a['l']: z={'lo':b['h'],'hi':a['l'],'d':-1}
        else: continue
        z.update(t=b['t'],end=b['end'])
        tail=bars[i+1:]
        if not any(x['l']<=z['lo'] if z['d']==1 else x['h']>=z['hi'] for x in tail): out.append(z)
    return out[-8:]

def touch(b,z): return b['l']<=z['hi'] and b['h']>=z['lo']
def invalid(b,z,d): return b['c']<z['lo'] if d==1 else b['c']>z['hi']
def edge(z,d): return z['hi'] if d==1 else z['lo']
def outer(z,d): return z['lo'] if d==1 else z['hi']
def beyond(b,z,d): return d*(b['c']-edge(z,d))>0 and body(b,d)>0

def candidate(model,event=None,stage='WAIT',reason='',checks=None,**kw):
    d=event['d'] if event else 0
    return {'model':model,'name':MODELS[model],'stage':stage,'reason':reason,'checks':checks or [],'d':d,'direction':direction(d) if d else 'Wait','key':str(event['t'])+':'+str(d) if event else '',**kw}

def levels(z,d,entry,spread,volatility,extreme=None,rr=3,min_tick=0):
    base=outer(z,d)
    if extreme is not None: base=min(base,extreme) if d==1 else max(base,extreme)
    pad=max(spread*1.5,volatility*.08,entry*0.000005,min_tick)
    sl=base-d*pad
    if min_tick>0:
        ticks=sl/min_tick
        if abs(ticks-round(ticks))<1e-7: ticks=round(ticks)
        sl=(math.floor(ticks) if d==1 else math.ceil(ticks))*min_tick
    dist=d*(entry-sl)
    if dist<=0 or sl<=0 or entry+d*dist*rr<=0: return {}
    return {'entry':entry,'sl':sl,'tp':entry+d*dist*rr,'rr':rr,'stop_pct':dist/entry*100,'zone':z}

def fresh_market(c,bars,quote,volatility,at,ttl=180,limit=False):
    """Never promote a historical signal to a current executable signal."""
    if c['stage'] in ('EXPIRED','INVALIDATED'): return c
    if not c.get('entry'):
        c.update(stage='REVIEW',reason='Pattern detected, but no valid price-risk plan could be calculated.'); return c
    d=c['d']; e=c['entry']; sl=c['sl']; t=c['signal_t']; after=[b for b in bars if b['end']>t]
    px=quote['ask'] if d==1 else quote['bid']
    if any((b['l']<=sl if d==1 else b['h']>=sl) for b in after) or d*(px-sl)<=0:
        c.update(stage='INVALIDATED',reason='Proposed structural stop was breached after the setup.'); return c
    if ttl == 180: ttl = scan_seconds(quote)
    if at-t>ttl: c.update(stage='EXPIRED',reason='Confirmation is no longer fresh; wait for a new setup.'); return c
    if abs(px-e)>max(volatility*(1.0 if limit else .65),quote['spread']*2):
        c.update(stage='EXPIRED',reason='Current executable-side quote is too far from the confirmed entry reference.'); return c
    cap=quote.get('stop_cap_pct',.4 if quote.get('crypto') else .3)
    if cap is None or (c['stop_pct']>cap and not quote.get('demo_stop_advisory')):
        c.update(stage='REVIEW',reason='Pattern complete, but price-distance cap is unverified or exceeded. Review contract size and account risk; do not force a tighter stop.')
    return c

# Supplemental, opt-in early-entry evidence. This NEVER changes any strategy
# stage, checklist, normal reference levels, alerts, or automatic eligibility.
# Use the same zone/sweep extrema and padding as the respective confirmed model.
def early_evidence(z,d,bars,quote,now,anchor,extreme,rr,ttl,missing,extension):
    evidence={'anchor_t':anchor,'ttl':ttl,'zone_t':z['t'],'extreme':extreme,
              'missing':missing,'rr':rr,'stop_base':min(outer(z,d),extreme) if d==1 else max(outer(z,d),extreme)}
    def blocked(reason): return {'early':{**evidence,'reason':reason}}
    if not 0<=now-anchor<=ttl:return blocked('Early confirmation evidence is no longer fresh.')
    px=quote['ask'] if d==1 else quote['bid']; close_side=quote['bid'] if d==1 else quote['ask']
    a=atr(bars)
    if abs(px-edge(z,d))>max(a*extension,quote['spread']*2):return blocked('Price is too far from the model zone for early entry.')
    l=levels(z,d,px,quote['spread'],a,extreme,rr,min_tick=quote.get('min_tick',0))
    if not l:return blocked('No valid provisional structural price plan.')
    if d*(close_side-l['sl'])<=0 or any(d*(b['l' if d==1 else 'h']-l['sl'])<=0 for b in bars if b['end']>anchor):
        return blocked('Provisional stop was breached after the evidence.')
    # Retain actual adverse excursion, so an already displayed stop can be
    # rechecked against newer completed bars without moving that stop.
    after=[b['l' if d==1 else 'h'] for b in bars if b['end']>anchor]
    adverse=(min(after) if d==1 else max(after)) if after else None
    return {'early':{**evidence,'entry':l['entry'],'sl':l['sl'],'tp':l['tp'],
                     'adverse':adverse,'reason':''}}

def five(st,bars,quote,now):
    e=st['bos']; model='five'; checks=[]
    if not e or e['shift'] is None: return candidate(model,st['last'],reason='Waiting for a genuine CHoCH and a separate 5m BOS.')
    z=e['zone']; d=e['d']; a=atr(bars); checks=['5m CHoCH confirmed','Separate 5m BOS confirmed','BOS impulse-extreme candle mapped']
    if e['t']<bars[0]['t']: return candidate(model,e,'WAIT','Execution history does not cover BOS origin confirmation.',checks,zone=z)
    if now-e['t']>21600: return candidate(model,e,'EXPIRED','BOS older than six hours.',checks,zone=z)
    hit=None; sw=None
    for i,b in enumerate(bars):
        if b['t']<e['t']: continue
        if invalid(b,z,d): return candidate(model,e,'INVALIDATED','1m close through distal OB edge.',checks,zone=z)
        if hit is None and touch(b,z): hit=b['end']; checks.append('Origin OB retested')
        if hit is not None and sw is None and b['end']>=hit and b['end']-hit<=1800 and touch(b,z):
            sw=sweep(bars,i,d)
            if sw: checks.append('1m sweep with reclaim confirmed')
        if sw and b['end']>sw['t'] and beyond(b,z,d):
            checks.append('Later directional 1m close outside OB')
            l=levels(z,d,b['c'],quote['spread'],a,sw['extreme'],2,min_tick=quote.get('min_tick',0))
            if not l: return candidate(model,e,'REVIEW','Invalid price risk.',checks,zone=z)
            c=candidate(model,e,'READY','Full sequence detected; review news, spread, size and higher timeframes.',checks,signal_t=b['end'],**l)
            if abs(b['c']-edge(z,d))>max(a*.75,quote['spread']*2): c.update(stage='EXPIRED',reason='Confirmation extended too far beyond OB.')
            return fresh_market(c,bars,quote,a,now)
    if hit and now-hit>1800: return candidate(model,e,'EXPIRED','OB retest window expired.',checks,zone=z)
    extra=early_evidence(z,d,bars,quote,now,sw['t'],sw['extreme'],2,scan_seconds(quote),'Later directional 1m close outside OB',.75) if sw else {}
    return candidate(model,e,'FORMING' if hit else 'WATCH','Wait for a later directional close outside OB.' if sw else 'Wait for 1m sweep in the OB.' if hit else 'Wait for price to retrace into the BOS-origin OB.',checks,zone=z,**extra)

def simple(st,bars,quote,now):
    model='course15'; e=st['bos']
    if not e:return candidate(model,st['last'],reason='Wait for a 15m directional BOS.')
    d=e['d']; z=e['zone']; deal=st['range']; checks=['15m directional BOS / range mapped']
    if e['t']<bars[0]['t']:return candidate(model,e,'WAIT','15m history does not cover the BOS.',checks,zone=z)
    if now-e['t']>86400:return candidate(model,e,'EXPIRED','15m BOS expired.',checks,zone=z)
    # Require the origin candle itself to have swept local liquidity. The
    # inducement proxy is a confirmed post-BOS swing on the approach to the zone.
    origin_sweep=z['sweep']; ent=edge(z,d)
    discount=deal and (ent<deal['mid'] if d==1 else ent>deal['mid'])
    if discount: checks.append('Zone edge in correct half of dealing range')
    if origin_sweep: checks.append('Origin candle swept and reclaimed local liquidity')
    if not discount or not origin_sweep:return candidate(model,e,'WATCH','Waiting for a sweep-origin zone in premium/discount; verify zone selection manually.',checks,zone=z)
    piv=st['lows'] if d==1 else st['highs']
    eligible=[p for p in piv if p['t']>=e['t'] and d*(p['p']-ent)>0]
    for b in bars:
        if b['t']<e['t']:continue
        if invalid(b,z,d):return candidate(model,e,'INVALIDATED','Closed through origin zone.',checks,zone=z)
        swept=[p for p in eligible if p['known']<=b['t'] and (b['l']<p['p'] if d==1 else b['h']>p['p'])]
        if touch(b,z) and swept:
            ch=checks+['Post-BOS approach liquidity taken','Price reached zone edge']
            c=candidate(model,e,'READY','Limit-entry location reached on a completed 15m bar; not an assumed fill.',ch,signal_t=b['end'],range=deal,**levels(z,d,ent,quote['spread'],atr(bars),rr=3,min_tick=quote.get('min_tick',0)))
            return fresh_market(c,bars,quote,atr(bars),now,ttl=900,limit=True)
    return candidate(model,e,'WATCH','Await inducement sweep and return to the 15m zone.',checks,zone=z,range=deal,**{k:v for k,v in levels(z,d,ent,quote['spread'],atr(bars),min_tick=quote.get('min_tick',0)).items() if k!='zone'})

def three(htf,ltf,bars,quote,now):
    model='course4h'; e=htf['bos']; checks=[]
    if not e:return candidate(model,htf['last'],reason='Wait for confirmed 4H BOS and origin zone.')
    z=e['zone']; d=e['d']; checks=['4H direction and origin zone mapped']
    if e['t']<bars[0]['t']:return candidate(model,e,'WAIT','Available 15m history does not cover the 4H BOS.',checks,zone=z)
    if now-e['t']>7*86400:return candidate(model,e,'EXPIRED','4H BOS older than seven days.',checks,zone=z)
    touched=next((b for b in bars if b['t']>=e['t'] and touch(b,z)),None)
    if not touched:return candidate(model,e,'WATCH','Wait for return to the aligned 4H zone.',checks,zone=z)
    checks.append('4H zone touched by 15m price')
    if any(invalid(b,z,d) for b in bars if b['t']>=touched['t']):return candidate(model,e,'INVALIDATED','15m close beyond 4H origin zone.',checks,zone=z)
    sh=next((x for x in ltf['events'] if x['type']=='CHoCH' and x['d']==d and x['t']>touched['end']),None)
    if not sh:return candidate(model,e,'FORMING','Wait for aligned 15m market shift after zone touch.',checks,zone=z)
    checks.append('15m market shift after HTF touch'); sz=sh['zone']; sw=None
    for i,b in enumerate(bars):
        if b['t']<sh['t']:continue
        if invalid(b,sz,d):return candidate(model,e,'INVALIDATED','15m shift-origin zone invalidated.',checks,zone=sz)
        if sw is None: sw=sweep(bars,i,d)
        if sw and b['t']>=sw['t'] and touch(b,sz):
            c=candidate(model,e,'READY','Market shift, later sweep and retest detected; verify opposing zone before target.',checks+['15m sweep after market shift','Return to shift-origin zone'],signal_t=b['end'],**levels(sz,d,edge(sz,d),quote['spread'],atr(bars),sw['extreme'],min_tick=quote.get('min_tick',0)))
            return fresh_market(c,bars,quote,atr(bars),now,ttl=900,limit=True)
    extra=early_evidence(sz,d,bars,quote,now,sw['t'],sw['extreme'],3,900,'Return to shift-origin zone',1.0) if sw else {}
    return candidate(model,e,'FORMING','Wait for retest of shift-origin zone after sweep.' if sw else 'Wait for 15m sweep after market shift.',checks+(['15m sweep after market shift'] if sw else []),zone=sz,**extra)

def flip(htf,ltf,bars,quote,now):
    model='flip'; e=htf['bos']
    if not e:
        last=htf['last']
        why=(f"15m {('bearish' if last['d']<0 else 'bullish')} CHoCH through {last['level']:g}; "
             "waiting for a separate confirmed 15m BOS before mapping the entry POI."
             if last and last['type']=='CHoCH' else 'Wait for confirmed 15m BOS / POI.')
        return candidate(model,last,reason=why)
    d=e['d']; z=e['zone']; checks=['15m direction and origin POI mapped']
    if e['t']<bars[0]['t']:return candidate(model,e,'WAIT','5m history does not cover the 15m BOS.',checks,zone=z)
    if now-e['t']>86400:return candidate(model,e,'EXPIRED','15m POI expired.',checks,zone=z)
    first=None; second=None; reaction=None; sh=None
    for i,b in enumerate(bars):
        if b['t']<e['t']:continue
        if invalid(b,z,d):return candidate(model,e,'INVALIDATED','5m closed beyond the 15m POI.',checks,zone=z)
        if first is None:
            if touch(b,z):
                first=sweep(bars,i,d)
                if first:checks.append('First sweep at 15m POI')
            continue
        if reaction is None:
            ps=ltf['highs'] if d==1 else ltf['lows']
            reaction=next((p for p in ps if p['t']>=first['t'] and p['known']<=b['t']),None)
            if reaction:checks.append('Intervening reaction pivot (flip proxy)')
        if reaction and second is None and b['t']>=reaction['known'] and touch(b,z):
            sw=sweep(bars,i,d)
            if sw and d*(sw['extreme']-first['extreme'])<0:second=sw;checks.append('Second sweep of first extreme')
        if second and sh is None:
            sh=next((x for x in ltf['events'] if x['type']=='CHoCH' and x['d']==d and second['t']<=x['t']<=b['end']),None)
            if sh:checks.append('Aligned 5m market shift after second sweep')
        if sh and b['t']>=sh['t']:
            sz=sh['zone']
            if invalid(b,sz,d):return candidate(model,e,'INVALIDATED','Flip proxy zone invalidated.',checks,zone=sz)
            if touch(b,sz):
                c=candidate(model,e,'REVIEW','Flip + Sweep proxy complete; manually verify opposing-zone failure and exact flip zone.',checks+['Return to shift-origin proxy zone'],signal_t=b['end'],**levels(sz,d,edge(sz,d),quote['spread'],atr(bars),second['extreme'],min_tick=quote.get('min_tick',0)))
                return fresh_market(c,bars,quote,atr(bars),now,ttl=300,limit=True)
    extra=early_evidence(sh['zone'],d,bars,quote,now,max(sh['t'],second['t']),second['extreme'],3,300,'Return to shift-origin proxy zone; exact flip remains discretionary',1.0) if sh and second else {}
    return candidate(model,e,'FORMING' if first else 'WATCH','Await 5m flip / second sweep / shift / retest; exact flip remains discretionary.',checks,zone=sh['zone'] if sh else z,**extra)

def volume(st,bars,quote,now):
    model='volume'; e=st['bos']
    if not e:return candidate(model,st['last'],reason='Wait for directional 5m BOS.')
    d=e['d']; b=bars[e['i']]; prev=bars[max(0,e['i']-20):e['i']]; a=atr(prev); checks=['5m directional BOS']
    if now-e['t']>300:return candidate(model,e,'EXPIRED','BOS candle no longer fresh.',checks)
    if len(prev)<20 or not all(x['v']>0 for x in prev) or b['v']<=0:return candidate(model,e,'WAIT','Insufficient tick-volume history.',checks)
    rv=b['v']/mean(x['v'] for x in prev)
    if rv<1.5:return candidate(model,e,'WAIT',f'BOS tick volume {rv:.2f}x below 1.5x threshold.',checks)
    checks.append(f'BOS relative tick volume {rv:.2f}x')
    if a<=0 or body(b,d)<a*.65 or body(b,d)<rng(b)*.6:return candidate(model,e,'WAIT','BOS lacks strong directional displacement.',checks)
    if d*(b['c']-e['level'])>a*.8:return candidate(model,e,'EXPIRED','BOS candle extended too far from break.',checks)
    checks+=['Directional displacement','No OB retracement required','Limited extension from BOS']
    z={'lo':b['l'],'hi':b['h'],'t':b['t'],'d':d}
    c=candidate(model,e,'READY','Volume continuation candidate; tick volume is activity, not buyer/seller counts.',checks,signal_t=b['end'],**levels(z,d,b['c'],quote['spread'],a,rr=2,min_tick=quote.get('min_tick',0)))
    return fresh_market(c,bars,quote,a,now,ttl=180)

def prepare_context(data, previous=None, changed=None):
    """Reuse structure and chart geometry until completed candles change."""
    if any(len(data.get(tf,[]))<100 for tf in TF):
        raise ValueError('At least 100 closed bars per timeframe are required')
    changed=set(TF if previous is None or changed is None else changed)
    states=dict(previous.get('states',{})) if previous else {}
    details=dict(previous.get('frames',{})) if previous else {}
    registries=dict(previous.get('zone_registry',{})) if previous else {}
    for tf in TF:
        if tf in changed or tf not in states:
            s=structure(data[tf],2); states[tf]=s
            frame={k:s[k] for k in ('bias','d','protected','last','range','phase','bos')}
            frame['events']=s['events'][-20:]
            frame['fvg']=fvgs(data[tf]);frame['bars']=data[tf][-160:]
            details[tf]=frame
            if tf in CONTEXT_TFS:
                registries[tf]=build_zone_registry(tf,s['events'],data[tf])
    return {'states':states,'frames':details,'zone_registry':registries}


def analyze(data,quote,context=None,*,include_sniper=False,include_legacy=True):
    if any(len(data.get(tf,[]))<100 for tf in TF):raise ValueError('At least 100 closed bars per timeframe are required')
    context=context or prepare_context(data)
    states=context['states']
    # Live expiry is rechecked against the same feed's quote clock between bars.
    now=max(data['1m'][-1]['end'],quote.get('raw_time',data['1m'][-1]['end']))
    recent_atr=atr(data['1m'])
    spread_atr=quote['spread']/recent_atr if recent_atr>0 else None
    spread_limit=quote.get('spread_atr_limit')
    models=[]
    if include_legacy:
        models.extend([five(states['5m'],data['1m'],quote,now),simple(states['15m'],data['15m'],quote,now),volume(states['5m'],data['5m'],quote,now)])
    models += [three(states['4H'],states['15m'],data['15m'],quote,now),flip(states['15m'],states['5m'],data['5m'],quote,now)]
    if include_sniper:
        models.append(sniper.scan(states,data,quote,now))
    for c in models:
        if c['stage']=='READY' and quote.get('review_required'):
            c.update(stage='REVIEW',reason='Pattern sequence complete. This asset adaptation requires manual review of the chart, session, spread and broker contract.')
        if c['stage']=='READY' and spread_limit is not None and (spread_atr is None or spread_atr>spread_limit):
            c.update(stage='REVIEW',reason='Current spread is large relative to recent 1m volatility, or volatility is unavailable. Verify costs and broker conditions before considering this pattern.')
        if c['stage']=='READY' and quote.get('trade_mode') in (0,3):
            c.update(stage='REVIEW',reason='Broker marks this instrument disabled or close-only; review contract availability.')
        if c['stage']=='READY' and ((quote.get('trade_mode')==1 and c['d']<0) or (quote.get('trade_mode')==2 and c['d']>0)):
            c.update(stage='REVIEW',reason='Proposed direction conflicts with the broker symbol direction restriction.')
        # Keep all existing pattern/price/asset reviews. Only the former
        # universal 4H direction veto is replaced with model-specific alignment.
        c['alignment']=model_alignment(states,c)
        if c['stage']=='READY' and c['model'] in CONFIRMED_MODELS and not c['alignment']['aligned']:
            c.update(stage='REVIEW',reason=ALIGNMENT_REVIEW)
    prev=data['1m'][-21:-1];last=data['1m'][-1]
    rv=last['v']/mean(x['v'] for x in prev) if len(prev)==20 and all(x['v']>0 for x in prev) else None
    context_radar=build_market_context(states,context.get('zone_registry',{}),data,quote,models)
    # Copy only frame dictionaries: quote-selected context references must not
    # mutate cached structure or any model's original stage/checks/price levels.
    frames={tf:{**frame,'zones':[z for z in context_radar['zones'] if z['tf']==tf]}
            for tf,frame in context['frames'].items()}
    return {'frames':frames,'models':models,'rvol':rv,'closed_at':data['1m'][-1]['end'],'spread_atr':spread_atr,'context':context_radar}
