"""Independent closed-bar primitives for Aurora's institutional reversal models.
All signed prices are oriented so a long and a short follow the same inequalities.
Inputs from Scanner.pack_rates are already closed; do not remove a second bar.
No MT5, trading, existing SMC engine, or browser storage dependencies.
"""
from bisect import bisect_left, bisect_right
from datetime import datetime, timezone
from statistics import mean
import math
import re

NAMES = {'mm': '5m Market Maker Buy/Sell', 'ifvg': '5m Sweep + iFVG / Breaker', 'wyckoff': '5m Wyckoff + SMT'}
RULES = {
    'mm': ('Original consolidation and directional exit', 'Two engineered liquidity swings', 'Unspent HTF location', 'Liquidity sweep reclaimed', '5m CHoCH and fresh discount/premium zone', 'Closed 5m zone retest', 'Gatekeeper and structural price plan'),
    'ifvg': ('Liquidity pool identified', 'Liquidity sweep reclaimed', 'Unmitigated opposing zone', '5m body-close inversion', 'Selected entry mode confirmed', 'Gatekeeper and structural price plan'),
    'wyckoff': ('Range with two tests of each boundary', 'HTF location and range sweep', 'Spring / UTAD reclaim', 'Closed 5m directional confirmation', 'Selected entry mode confirmed', 'SMT confirmation', 'Gatekeeper and structural price plan'),
}
DEFAULTS = dict(enabled=list(NAMES), bypass_killzone=False, crypto_bypass=True,
                inversion_mode='retest', wyckoff_mode='lps', smt_mode='strict',
                twin_overrides={}, pivot_bars=3, eq_pct=.05, eq_atr=.25,
                min_gap_atr=.15, location_bars=12, displacement_atr=.7,
                retest_bars=12, smt_window=3, tight_ifvg_stop=False,
                broker_utc_offset_minutes=None, distal_m1=False)


def settings(raw=None):
    if raw is None: raw={}
    if not isinstance(raw,dict) or set(raw)-set(DEFAULTS): raise ValueError('Unknown institutional settings')
    c={**DEFAULTS, **raw}
    if not isinstance(c['enabled'],list) or not set(c['enabled'])<=set(NAMES): raise ValueError('Invalid institutional models')
    c['enabled']=list(dict.fromkeys(c['enabled']))
    for k in ('bypass_killzone','crypto_bypass','tight_ifvg_stop','distal_m1'):
        if type(c[k]) is not bool: raise ValueError('Invalid '+k)
    for k,allowed in {'inversion_mode':('close','retest'),'wyckoff_mode':('reclaim','lps'),'smt_mode':('strict','fallback')}.items():
        if c[k] not in allowed: raise ValueError('Invalid '+k)
    for k,lo,hi in [('pivot_bars',1,8),('location_bars',1,48),('retest_bars',1,30),('smt_window',0,3)]:
        if type(c[k]) is not int or not lo<=c[k]<=hi: raise ValueError('Invalid '+k)
    for k,lo,hi in [('eq_pct',.001,1),('eq_atr',.01,2),('min_gap_atr',.01,2),('displacement_atr',.1,3)]:
        if type(c[k]) not in (int,float) or not math.isfinite(c[k]) or not lo<=c[k]<=hi: raise ValueError('Invalid '+k)
    if c['broker_utc_offset_minutes'] is not None and (type(c['broker_utc_offset_minutes']) is not int or abs(c['broker_utc_offset_minutes'])>840): raise ValueError('Invalid broker clock offset')
    tw=c['twin_overrides']
    if not isinstance(tw,dict) or any(not isinstance(k,str) or not isinstance(v,dict) or set(v)!={'symbol','inverse'} or not isinstance(v['symbol'],str) or not v['symbol'] or type(v['inverse']) is not bool for k,v in tw.items()): raise ValueError('Invalid SMT twin mapping')
    return c


def orient(bars,d):
    if d==1: return bars
    if d!=-1: raise ValueError('Direction must be +/-1')
    return [{**b,'o':-b['o'],'c':-b['c'],'h':-b['l'],'l':-b['h']} for b in bars]


def atrs(bars,n=14):
    tr=[max(b['h']-b['l'],abs(b['h']-bars[i-1]['c']),abs(b['l']-bars[i-1]['c'])) if i else b['h']-b['l'] for i,b in enumerate(bars)]
    return [mean(tr[max(0,i-n+1):i+1]) for i in range(len(tr))]


def pivots(bars,n=3):
    out=[]
    for p in range(n,len(bars)-n):
        b=bars[p]; neighbors=bars[p-n:p]+bars[p+1:p+n+1]
        for side,k,op in [('H','h',lambda x,y:x>y),('L','l',lambda x,y:x<y)]:
            if all(op(b[k],v[k]) for v in neighbors): out.append(dict(kind=side,i=p,known=p+n,t=b['t'],known_t=bars[p+n]['end'],p=b[k]))
    return out


def known(piv,i,kind=None): return [p for p in piv if p['known']<=i and (kind is None or p['kind']==kind)]
def disp(b,a,cfg): return a>0 and b['c']-b['o']>=cfg['displacement_atr']*a

def overlap(b,z): return b['l']<=z['hi'] and b['h']>=z['lo']

def make_zone(kind,tf,d,lo,hi,origin,created):
    return dict(kind=kind,tf=tf,d=d,lo=lo,hi=hi,t=origin,created=created,id=f'{tf}:{kind}:{d}:{origin}')


def zones(bars,tf,cfg):
    """Both signed directions, with strict confirmed pivots and body breaks.
    OB = last opposing candle preceding a contiguous displacement leg; search <=10.
    FVG is three consecutive closed bars. Invalidation and first touch are chronological.
    """
    a=atrs(bars); out=[]; piv=pivots(bars,cfg['pivot_bars'])
    for d in (1,-1):
        bs=orient(bars,d); pp=pivots(bs,cfg['pivot_bars']) if d==-1 else piv
        for i,b in enumerate(bs):
            if i>=2 and bs[i-2]['end']==bs[i-1]['t'] and bs[i-1]['end']==b['t'] and a[i]>0 and b['l']-bs[i-2]['h']>=cfg['min_gap_atr']*a[i] and b['l']>bs[i-2]['h']:
                z=make_zone('FVG',tf,d,bs[i-2]['h'],b['l'],bs[i-2]['t'],b['end']); out.append(z)
            if i<2 or not disp(b,a[i],cfg): continue
            highs=known(pp,i-1,'H')
            if not highs or not bs[i-1]['c']<=highs[-1]['p']<b['c']: continue
            origin=next((j for j in range(i-1,max(-1,i-11),-1) if bs[j]['c']<bs[j]['o']),None)
            if origin is not None and all(x['c']>=x['o'] for x in bs[origin+1:i]):
                v=bs[origin];out.append(make_zone('OB',tf,d,v['l'],v['h'],v['t'],b['end']))
        # no future-derived values are used until their timestamps pass
    result=[]; ends=[b['end'] for b in bars]
    for z in out:
        d=z['d']; lo,hi=(z['lo'],z['hi']) if d==1 else (-z['hi'],-z['lo'])
        z={**z,'lo':lo,'hi':hi,'invalid_t':None,'touch_t':None}
        for b in bars[bisect_right(ends,z['created']):]:
            if z['touch_t'] is None and overlap(b,z): z['touch_t']=b['end']
            if (b['c']<lo if d==1 else b['c']>hi): z['invalid_t']=b['end'];break
        result.append(z)
    return result


def signed_zone(z,d):
    return z if d==1 else {**z,'lo':-z['hi'],'hi':-z['lo']}


def offset_seconds(quote,cfg):
    if cfg['broker_utc_offset_minutes'] is not None: return cfg['broker_utc_offset_minutes']*60
    v=quote.get('clock_delta')
    if type(v) not in (int,float) or not math.isfinite(v): return None
    # PC UTC minus raw feed. A synchronized live tick can establish a whole 15-min offset.
    raw_offset=round(-v/900)*900
    return raw_offset if abs(v+raw_offset)<=90 and abs(raw_offset)<=14*3600 else None


WINDOWS=(('Asia',0,360),('London',420,540),('New York',750,900))

def session_at(t,offset):
    if offset is None:return None
    minute=int((t-offset)%86400//60)
    return next((name for name,start,end in WINDOWS if start<=minute<end),None)


def session_pools(bars,i,offset):
    if offset is None:return []
    out=[]; groups={}
    # Only fully ended session windows, with complete contiguous 5m coverage.
    now=bars[i]['t']-offset
    for b in bars[:i]:
        u=b['t']-offset; day=u//86400; minute=(u%86400)//60
        for name,start,end in WINDOWS:
            if start<=minute<end:
                k=(day,name,start,end);groups.setdefault(k,[]).append(b)
    for (day,name,start,end),bs in groups.items():
        a=day*86400+start*60; e=day*86400+end*60
        if now>=e and len(bs)==(end-start)//5 and bs[0]['t']-offset==a and all(y['t']-x['t']==300 for x,y in zip(bs,bs[1:])):
            out.append(dict(kind=name+' low',tf='Session',scope='external',p=min(b['l'] for b in bs),id=f'{name}:{day}',t=bs[0]['t'],available_t=e+offset))
    return out[-6:]


def previous_day(daily,t):
    # MT5 Daily bars are broker-day bars, already completed. Do not use live D1.
    return next((b for b in reversed(daily) if b['end']<=t),None)


# A source-timeframe swing becomes a pool only after its right fractal bars
# close. Store the earliest *completed source bar* that later took it; a
# future HTF candle must not invalidate a historical 5m sweep on replay.
def external_swing_pools(data,cfg,d):
    out=[]
    for tf in ('4H','1H'):
        bs=orient(data.get(tf,[]),d)
        for p in pivots(bs,cfg['pivot_bars']):
            if p['kind']!='L':continue
            taken=next((b['end'] for b in bs[p['known']+1:] if b['l']<p['p']),None)
            out.append(dict(kind='Swing low' if d==1 else 'Swing high',tf=tf,scope='external',
                            p=p['p'],id=f'{tf}:swing:{d}:{p["t"]}',t=p['t'],available_t=p['known_t'],taken_t=taken))
    return out


class PoolHistory:
    """Immutable range-minimum index over completed bars. The scanner asks
    hundreds of historical pool queries per refresh; avoid rescanning the
    entire M5 history for every 1H/4H candidate. Time bounds remain causal."""
    def __init__(self,bars):
        self.starts=[b['t'] for b in bars];self.ends=[b['end'] for b in bars]
        self.rows=[[b['l'] for b in bars]];step=1
        while 2*step<=len(bars):
            prev=self.rows[-1];self.rows.append([min(prev[j],prev[j+step]) for j in range(len(bars)-2*step+1)]);step*=2
    def taken(self,p,cutoff):
        a=bisect_left(self.starts,p['available_t']);b=bisect_right(self.ends,cutoff)
        if a>=b:return False
        k=(b-a).bit_length()-1;row=self.rows[k]
        return min(row[a],row[b-(1<<k)])<p['p']


def available_pools(ps,bars,cutoff):
    """Pools known before a proposed sweep, not already taken in either source
    or available lower-frame history. A wick takes liquidity, not structure."""
    h=bars if isinstance(bars,PoolHistory) else PoolHistory(bars)
    return [p for p in ps if p['available_t']<=cutoff and
            (p.get('taken_t') is None or p['taken_t']>cutoff) and not h.taken(p,cutoff)]


def pools(bars,piv,a,i,daily,offset,cfg,external=(),d=1,history=None):
    lows=known(piv,i-1,'L')[-24:];out=[]
    for p in lows:out.append(dict(kind='Swing low' if d==1 else 'Swing high',tf='5m',scope='internal',p=p['p'],id='swing:'+str(p['t']),t=p['t'],available_t=p['known_t']))
    for j,p in enumerate(lows):
        other=next((q for q in reversed(lows[:j]) if abs(q['p']-p['p'])<=max(abs(p['p'])*cfg['eq_pct']/100,a[i]*cfg['eq_atr'])),None)
        if other:out.append(dict(kind='Equal lows' if d==1 else 'Equal highs',tf='5m',scope='internal',p=min(p['p'],other['p']),id=f'eq:{other["t"]}:{p["t"]}',t=p['t'],available_t=p['known_t']))
    day=previous_day(daily,bars[i]['t'])
    if day:out.append(dict(kind='PDL' if d==1 else 'PDH',tf='Daily',scope='external',p=day['l'],id='day:'+str(day['t']),t=day['t'],available_t=day['end']))
    out += [{**p,'kind':p['kind'] if d==1 else p['kind'].replace(' low',' high')} for p in session_pools(bars,i,offset)]
    out += list(external)
    return available_pools(out,history if history is not None else bars[:i],bars[i]['t'])


def pool_priority(p):
    # Prefer a genuinely reclaimed external pool to any internal 5m pool.
    # Within each source class use the deepest level, then stable identity.
    return ({'Daily':0,'4H':1,'1H':2,'Session':3,'5m':4}.get(p['tf'],5),p['p'],p['id'])


def sweep_sequence(bars,start,reclaim,ps):
    """All crossed AND reclaimed levels. Wyckoff may take up to three bars;
    the single-bar sweep models call this with start == reclaim."""
    wick=min(bars[start:reclaim+1],key=lambda b:b['l']);extreme=wick['l'];close=bars[reclaim]['c']
    matches=[]
    for p in ps:
        if p['available_t']<=bars[start]['t'] and extreme<p['p']<close:
            breach=next(b for b in bars[start:reclaim+1] if b['l']<p['p'])
            matches.append({**p,'breach_t':breach['t'],'breach_end':breach['end']})
    if not matches:return None
    matches.sort(key=pool_priority)
    return {**matches[0],'i':start,'extreme':extreme,'sweep_t':bars[start]['end'],
            'extreme_t':wick['t'],'reclaim_t':bars[reclaim]['end'],'reclaim_close':close,'matches':matches}


def sweep_at(bars,i,ps):return sweep_sequence(bars,i,i,ps)


def sweep_evidence(sw,d):
    """Stable actual prices, never a generic nearest swing mislabeled as swept."""
    def one(p):
        return dict(id=p['id'],tf=p['tf'],kind=p['kind'],scope=p['scope'],level=d*p['p'],
                    origin_t=p['t'],confirmed_t=p['available_t'],breach_t=p['breach_t'],breach_end=p['breach_end'])
    return dict(**one(sw),extreme=d*sw['extreme'],extreme_t=sw['extreme_t'],reclaim_t=sw['reclaim_t'],
                reclaim_close=d*sw['reclaim_close'],direction=d,pools=[one(p) for p in sw['matches']])


def valid_sweep_evidence(c):
    """Reject old/malformed institutional tickets at the execution boundary.
    Internal sweeps remain valid only with the separate mandatory HTF location.
    This validates evidence shape and causal inequalities, not broker candles."""
    e=c.get('liquidity_sweep');d=c.get('d');t=c.get('signal_t')
    if type(d) is not int or d not in (-1,1) or not isinstance(e,dict) or e.get('direction')!=d:return False
    def pos(v):return type(v) in (int,float) and math.isfinite(v) and v>0
    if not all(pos(e.get(k)) for k in ('extreme','extreme_t','reclaim_t','reclaim_close')) or not pos(t):return False
    if e['extreme']!=c.get('sweepLevel') or not e['extreme_t']<e['reclaim_t']<=t:return False
    ps=e.get('pools')
    if not isinstance(ps,list) or not ps or not all(isinstance(p,dict) for p in ps):return False
    for p in ps:
        if p.get('tf') not in ('5m','1H','4H','Daily','Session') or p.get('scope')!=('internal' if p.get('tf')=='5m' else 'external'):return False
        if not isinstance(p.get('id'),str) or not p['id'] or not isinstance(p.get('kind'),str) or not p['kind']:return False
        if not all(pos(p.get(k)) for k in ('level','origin_t','confirmed_t','breach_t','breach_end')):return False
        if not p['origin_t']<=p['confirmed_t']<=p['breach_t']<p['breach_end']<=e['reclaim_t']:return False
        if not d*e['extreme']<d*p['level']<d*e['reclaim_close'] or p['breach_t']>e['extreme_t']:return False
    first=ps[0]
    if any(e.get(k)!=v for k,v in first.items()):return False
    if any(p['scope']=='external' for p in ps) and first['scope']!='external':return False
    if c.get('model')=='wyckoff' and not any(p['tf']=='5m' and p['kind']==('Range floor' if d==1 else 'Range ceiling') and p['level']==c.get('range_sweep_level') for p in ps):return False
    return True


def touched_location(bars,i,d,htf,daily,cfg,owners,owner,at_sweep=False,range_start=None):
    recent=bars[max(0,i-cfg['location_bars']+1):i+1];t=bars[i]['end']; hits=[]
    touch_bars=[bars[i]] if at_sweep else recent if range_start is None else bars[max(range_start,i-cfg['location_bars']+1):i+1]
    for z0 in htf:
        if z0['d']!=d:continue
        z=signed_zone(z0,d)
        if z['created']>t or z['invalid_t'] is not None and z['invalid_t']<=t or owners.get(z['id'],owner)!=owner:continue
        if z['touch_t'] is not None and z['touch_t']<recent[0]['t'] and z['id'] not in owners:continue
        if any(b['t']>=z['created'] and b['c']<z['lo'] for b in bars[:i+1]):continue
        if not any(b['t']>=z['created'] and overlap(b,z) for b in touch_bars):continue
        # Earlier complete mitigation by wick does not qualify as an unmitigated POI.
        if any(b['t']>=z['created'] and b['l']<=z['lo'] for b in bars[:max(0,i-cfg['location_bars']+1)]):continue
        hits.append(z)
    day=previous_day(daily,bars[i]['t'])
    if day:
        z=make_zone('PDL' if d==1 else 'PDH','Daily',d,day['l'],day['l'],day['t'],day['end'])
        if owners.get(z['id'],owner)==owner and not any(b['t']>=day['end'] and b['l']<day['l'] for b in bars[:max(0,i-cfg['location_bars']+1)]) and any(b['t']>=day['end'] and b['l']<=day['l']<=b['h'] for b in touch_bars):hits.append(z)
    # A real HTF band is the primary location. Daily PDH/PDL is a line fallback,
    # not a synthetic supply/demand band. Preserve time-based selection within bands.
    return max(hits,key=lambda z:(z['tf'] in ('1H','4H'),z['created'],z['id'])) if hits else None


def context_zone(location,d):
    """Return only actual source bounds and immutable source provenance.
    A daily liquidity level is a line (lo == hi), never a manufactured zone.
    location is in the detector's signed orientation.
    """
    if not location:return None
    z=location if d==1 else signed_zone(location,-1)
    return {**{k:z[k] for k in ('id','kind','tf','lo','hi','t','created')},'d':d}


def valid_context_zone(c):
    z=c.get('context_zone');d=c.get('d')
    if not isinstance(z,dict) or z.get('d')!=d or z.get('tf') not in ('1H','4H','Daily'):return False
    if not all(type(z.get(k)) in (int,float) and math.isfinite(z[k]) and z[k]>0 for k in ('lo','hi','t','created')):return False
    if z['created']<=z['t'] or z['created']>c.get('signal_t',0):return False
    if not isinstance(z.get('id'),str) or z['id'] not in (c.get('poi_ids') or []):return False
    if z['tf']=='Daily':return z['lo']==z['hi'] and z.get('kind')==('PDL' if d==1 else 'PDH')
    return z.get('kind') in ('OB','FVG') and z['hi']>z['lo']


def major_liquidity(data,asof,reference,cfg):
    """Nearest still-available HTF high/low per TF, from the same pool engine
    that is used to detect sweeps. Daily reference is shown even when taken."""
    out=[]
    for d in (1,-1):
        lower=orient([b for b in data.get('5m',[]) if b['end']<=asof],d)
        candidates=available_pools(external_swing_pools(data,cfg,d),lower,asof)
        for tf in ('4H','1H'):
            available=[p for p in candidates if p['tf']==tf and p['p']<d*reference]
            if available:
                p=min(available,key=lambda p:(abs(d*p['p']-reference),-p['t']))
                out.append(dict(tf=tf,kind=p['kind'],p=d*p['p'],t=p['t'],confirmed_t=p['available_t'],id=p['id'],status='available'))
    day=previous_day(data.get('Daily',[]),asof)
    if day:
        for d,kind,k in [(1,'PDL','l'),(-1,'PDH','h')]:
            taken=any(b['t']>=day['end'] and b['end']<=asof and (b[k]<day[k] if d==1 else b[k]>day[k]) for b in data.get('5m',[]))
            out.append(dict(tf='Daily',kind=kind,p=day[k],t=day['t'],confirmed_t=day['end'],status='taken' if taken else 'reference'))
    return out


def watch_locations(data,htf,asof,reference,owners):
    """Nearest untouched source POI per direction/timeframe. Observation only:
    never substitute a watch band for the location used by a candidate."""
    lower=[b for b in data.get('5m',[]) if b['end']<=asof];out=[]
    for d in (1,-1):
        for tf in ('4H','1H'):
            eligible=[]
            for z in htf:
                if z['tf']!=tf or z['d']!=d or z['created']>asof or z['id'] in owners:continue
                if z['touch_t'] is not None and z['touch_t']<=asof or z['invalid_t'] is not None and z['invalid_t']<=asof:continue
                if (d==1 and z['lo']>reference) or (d==-1 and z['hi']<reference):continue
                if any(b['t']>=z['created'] and (b['l']<=z['hi'] if d==1 else b['h']>=z['lo']) for b in lower):continue
                eligible.append(z)
            if eligible:
                z=min(eligible,key=lambda z:(min(abs(reference-z['lo']),abs(reference-z['hi'])),-z['created']))
                out.append({**context_zone(signed_zone(z,d),d),'status':'watch only — not touched'})
    return out


def gate(location,session,sweep,confirmation):
    f=dict(location=bool(location),session=bool(session),sweep=bool(sweep),body_close=bool(confirmation))
    n=sum(f.values());return {**f,'completed':n,'total':4,'approved':f['sweep'] and f['body_close'] and n>=3}


def claim(owners,ids,owner):
    ids=[i for i in ids if i]
    if any(owners.get(i,owner)!=owner for i in ids):return False
    for i in ids:owners[i]=owner
    return True


def resolve_twin(symbol,available,cfg):
    """Exact broker symbols; reject ambiguous suffix matches. DXY is explicit override or fallback."""
    if symbol in cfg['twin_overrides']:
        v=cfg['twin_overrides'][symbol];return (v['symbol'],v['inverse']) if v['symbol']!=symbol else (None,False)
    def canonical(s):
        m=re.fullmatch(r'[#@]?(?:[a-z]{1,3})?(EURUSD|GBPUSD|XAUUSD|XAGUSD|BTCUSD|ETHUSD|DXY)(?:[.\-:#_][A-Za-z0-9_.\-]+|[a-z]{1,6})?',s)
        return m.group(1) if m else None
    base=canonical(symbol)
    primary={'EURUSD':'GBPUSD','GBPUSD':'EURUSD','XAUUSD':'XAGUSD','XAGUSD':'XAUUSD','BTCUSD':'ETHUSD','ETHUSD':'BTCUSD'}.get(base)
    matches=[s for s in available if s!=symbol and canonical(s)==primary] if primary else []
    if len(matches)==1:return matches[0],False
    if len(matches)>1:return None,False
    if base in ('EURUSD','XAUUSD'):
        matches=[s for s in available if canonical(s)=='DXY']
        if len(matches)==1:return matches[0],True
    return None,False


def smt(primary,pp,i,extreme,twin,inverse,d,cfg,asof):
    if not twin:return 'offline'
    # Primary history is in signed long orientation. Compare twin lows for a
    # positive pair, inverse twin highs by negating it. No future closed bars.
    prior=known(pp,i-1,'L')
    if not prior or not extreme<prior[-1]['p']:return 'not-confirmed'
    ts=primary[i]['t']; window=cfg['smt_window']*300
    tb=orient([b for b in twin if b['end']<=asof], -d if inverse else d)
    if not tb:return 'offline'
    by_time={b['t']:b for b in tb}; match=[b for b in tb if abs(b['t']-ts)<=window]
    if ts not in by_time or not match:return 'offline'
    # Require entire synchronized window once the right-side candles have closed;
    # no retrospective promotion at an earlier timestamp.
    if asof<ts+window+300:return 'pending'
    if any(t not in by_time for t in range(ts-window,ts+window+1,300)):return 'offline'
    tp=pivots(tb,cfg['pivot_bars']); baseline=[p for p in tp if p['kind']=='L' and p['known_t']<=ts-window and p['t']<ts-window]
    if not baseline:return 'not-confirmed'
    return 'confirmed' if min(b['l'] for b in match)>=baseline[-1]['p'] else 'not-confirmed'


def executable(candidate):
    """Explicit fail-closed eligibility for automatic demo integration.
    Progress badges are never an execution permission. Gatekeeper may pass 3/4,
    but every required model step (including price plan) must be complete.
    """
    c=candidate;model=c.get('model');g=c.get('gatekeeper') or {}
    if model not in NAMES or c.get('institutional') is not True or c.get('stage')!='READY' or type(c.get('d')) is not int or c['d'] not in (-1,1):return False
    if c.get('checks')!=list(RULES[model]):return False
    if any(type(g.get(k)) is not bool for k in ('location','session','sweep','body_close')):return False
    if not g.get('sweep') or not g.get('body_close') or g.get('approved') is not True or sum(g[k] for k in ('location','session','sweep','body_close'))!=g.get('completed') or g['completed']<3 or g.get('total')!=4:return False
    # All three reversal models require a real higher-timeframe location for
    # automatic execution. Local 5m-only patterns can still be manual review.
    if not g.get('location'):return False
    if model=='wyckoff' and (c.get('smtConfirmed') is not True or c.get('smtStatus')!='confirmed' or c.get('smtTwinOnline') is not True):return False
    if not isinstance(c.get('launch_id'),str) or not re.fullmatch(r'sweep:\d+:[-]?1',c['launch_id']) or c.get('key')!=model+':'+c['launch_id']:return False
    if not isinstance(c.get('poi_ids'),list) or not c['poi_ids'] or any(not isinstance(x,str) or not x for x in c['poi_ids']):return False
    if not all(type(c.get(k)) in (int,float) and math.isfinite(c[k]) and c[k]>0 for k in ('entry','sl','tp','signal_t','tp1','sweepLevel','stop_buffer')):return False
    if not valid_context_zone(c) or not valid_sweep_evidence(c):return False
    ev=c['liquidity_sweep']
    if c['context_zone']['created']>ev['breach_t']:return False
    if not all(type(c.get(k)) in (int,float) and math.isfinite(c[k]) and c[k]>0 for k in ('confirmation_level','confirmation_t','confirmation_close')):return False
    if not ev['reclaim_t']<=c['confirmation_t']<=c['signal_t'] or c['d']*(c['confirmation_close']-c['confirmation_level'])<=0:return False
    target=c.get('target_reference')
    if not isinstance(target,dict) or target.get('p')!=c['tp'] or target.get('tf') not in ('5m','1H','4H','Daily','Session') or not isinstance(target.get('kind'),str):return False
    if not all(type(target.get(k)) in (int,float) and math.isfinite(target[k]) and target[k]>0 for k in ('origin_t','confirmed_t')) or not target['origin_t']<=target['confirmed_t']<=c['signal_t']:return False
    if type(c.get('stop_anchor')) not in (int,float) or not math.isfinite(c['stop_anchor']) or c['stop_anchor']<=0:return False
    if c['d']*(c['stop_anchor']-c['sweepLevel'])<0 or not math.isclose(c['sl'],c['stop_anchor']-c['d']*c['stop_buffer'],rel_tol=1e-10,abs_tol=1e-10):return False
    if model!='ifvg' and c['stop_anchor']!=c['sweepLevel']:return False
    if model=='mm' and (target.get('scope')!='structural' or target.get('tf')!='5m' or c.get('ocTarget')!=c['tp']):return False
    if model=='wyckoff' and (target.get('scope')!='external' or target.get('tf')=='5m'):return False
    if model=='ifvg' and target.get('scope') not in ('external','internal cluster'):return False
    d=c['d'];dist=d*(c['entry']-c['sl']);reward=d*(c['tp']-c['entry'])
    return dist>0 and reward>=2*dist-1e-9 and 0<d*(c['tp1']-c['entry'])<=reward+1e-9
