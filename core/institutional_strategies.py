"""Three independent, replayable reversal detectors. No broker order API.
Detection is closed-bar only. Current quotes are used separately for safety.
Each detector returns the same optional model-card schema as existing Aurora.
"""
from bisect import bisect_right
import math
from institutional_engine import (NAMES,RULES,orient,atrs,pivots,known,zones,signed_zone,
    overlap,disp,offset_seconds,session_at,pools,sweep_at,touched_location,gate,claim,smt,context_zone,major_liquidity,external_swing_pools,available_pools,
    sweep_sequence,sweep_evidence,watch_locations,session_pools,PoolHistory,executable)

MAX_SWEEP_AGE=96  # 8h of M5 history for active setup reconstruction
from demo_policy import scan_seconds


def base(model,d=0,key='',checks=(),reason='Waiting for closed 5m evidence',**extra):
    return dict(model=model,name=NAMES[model],stage='WAIT' if not checks else 'FORMING',reason=reason,
                d=d,direction='Long' if d==1 else 'Short' if d==-1 else 'Wait',key=key,checks=list(checks),
                institutional=True,**extra)


def public_zone(z,d):
    if z is None:return None
    return {**z,'lo':z['lo'] if d==1 else -z['hi'],'hi':z['hi'] if d==1 else -z['lo'],'d':d}


def owner_id(sweep,d):return f'sweep:{sweep["sweep_t"]}:{d}'


def plan(c,bs,i,d,quote,atr,extreme,target,tp1,zone,location,session,sweep,confirmation,owners,owner,ids,**extra):
    """Immutable closed-candle price plan, with observed spread/tick padding.
    No synthetic target used to force a valid R:R; TP1/TP2 are advisory.
    """
    if isinstance(session,tuple):
        bypass,off=session;session=bypass or session_at(bs[i]['end']-1,off) in ('London','New York')
    c.update(gatekeeper=gate(location,session,sweep,confirmation),zone=public_zone(zone,d),signal_t=bs[i]['end'],
             context_location=location['kind']+' '+location['tf'] if location else 'No confirmed HTF location',context_zone=context_zone(location,d),**extra)
    if location and location['kind'] in ('OB','FVG') and any(b['t']>=location['created'] and b['c']<location['lo'] for b in bs[:i+1]):
        return cancel(c,'HTF location closed through before entry; reversal invalidated.')
    if not c['gatekeeper']['approved']:
        c.update(stage='CONTEXT',reason='WAIT: mandatory sweep/body-close and at least three of four gate filters required.');return c
    if not claim(owners,ids,owner):
        c.update(stage='INVALIDATED',reason='POI already spent by a different reversal.');return c
    ref=bs[i]['c'];spread=quote.get('spread',0);tick=quote.get('min_tick',0) or 0
    pad=max(1.5*spread,tick,.05*atr[i],abs(ref)*.000001)
    stop=extreme-pad;dist=ref-stop
    if target is None or not dist>0 or target<=ref or d*stop<=0 or d*target<=0:
        c.update(stage='REVIEW',reason='Pattern complete, but no valid structural stop / opposing liquidity target.');return c
    r=(target-ref)/dist
    # TP1 nearest valid internal target; 2R fallback only when it is below final target.
    partial=tp1 if tp1 is not None and ref<tp1<=target else min(target,ref+2*dist)
    c.update(entry=d*ref,sl=d*stop,tp=d*target,rr=round(r,3),stop_pct=dist/abs(ref)*100,
             tp1=d*partial,initialSL=d*stop,sweepLevel=c.get('sweepLevel',d*extreme),stop_anchor=d*extreme,poi_ids=list(dict.fromkeys(ids)),
             launch_id=owner,stop_buffer=pad,entryMode=c.get('entryMode','closed retest'),
             hard_exit='Monitor completed 5m candles',trailStage=0)
    if r<2-1e-9:
        c.update(stage='REVIEW',reason='Structural target offers less than 2R at confirmation. No automatic order.');return c
    if len(c['checks'])==len(RULES[c['model']])-1:c['checks'].append(RULES[c['model']][-1])
    if not location:
        c.update(stage='REVIEW',reason='Local 5m reversal complete, but no confirmed 1H/4H POI or previous-day liquidity location. Manual review only.');return c
    c.update(stage='READY',reason='All model requirements complete. Gatekeeper '+str(c['gatekeeper']['completed'])+'/4. Broker checks still required.')
    # The adapter independently checks whether the twin is live. Here verify
    # the entire closed-candle price plan before publishing READY.
    if not executable({**c,'smtTwinOnline':True}):
        c.update(stage='REVIEW',reason='Closed model complete, but source/confirmation/target evidence is incomplete. No automatic entry.')
    return c


def add(c,n):
    rule=RULES[c['model']][n]
    if rule not in c['checks']:c['checks'].append(rule)


def expire(c,reason='Waiting window elapsed'):
    c.update(stage='EXPIRED',reason=reason);return c


def cancel(c,reason):
    c.update(stage='INVALIDATED',reason=reason);return c


def oc_before(bs,atr,pp,s,cfg,offset):
    """Most recent completed <=1.8 ATR staging range with a closed downside break,
    followed by two separately confirmed descending highs prior to the sweep.
    """
    highs=known(pp,s-1,'H')
    # OC may be ordinary 6-bar range or full preceding Asian range.
    for end in range(s-3,max(5,s-85),-1):
        start=end-5; window=bs[start:end+1];lo=min(b['l'] for b in window);hi=max(b['h'] for b in window)
        if hi-lo>1.8*atr[end] or atr[end]<=0 or not all(y['t']-x['t']==300 for x,y in zip(window,window[1:])):continue
        br=next((j for j in range(end+1,min(s,end+7)) if bs[j]['c']<lo),None)
        if br is None:continue
        hs=[p for p in highs if br<p['i']<s]
        if len(hs)>=2 and hs[-1]['p']<hs[-2]['p'] and hs[-2]['p']<hi and all(b['c']<hi for b in bs[br:s]):
            return dict(lo=lo,hi=hi,start=start,end=end,break_i=br,highs=hs)
    if offset is not None:
        groups={}
        for j,b in enumerate(bs[:s]):
            t=b['t']-offset
            if (t%86400)<21600:groups.setdefault(t//86400,[]).append((j,b))
        for day,rows in reversed(list(groups.items())):
            if len(rows)!=72 or rows[0][1]['t']-offset!=day*86400 or any(y[1]['t']-x[1]['t']!=300 for x,y in zip(rows,rows[1:])):continue
            end=rows[-1][0];lo=min(b['l'] for _,b in rows);hi=max(b['h'] for _,b in rows)
            br=next((j for j in range(end+1,s) if bs[j]['c']<lo),None)
            if br is None:continue
            hs=[p for p in highs if br<p['i']<s]
            if len(hs)>=2 and hs[-1]['p']<hs[-2]['p'] and hs[-2]['p']<hi and all(b['c']<hi for b in bs[br:s]):return dict(lo=lo,hi=hi,start=rows[0][0],end=end,break_i=br,highs=hs)
    return None


def mm(bs,atr,pp,zz,htf,daily,sw,d,quote,cfg,offset,owners,session,asof,twin,inverse):
    s=sw['i'];b=bs[s];owner=owner_id(sw,d);key='mm:'+owner
    c=base('mm',d,key,reason='Waiting for original consolidation and engineered liquidity',entryMode='Discount/Premium closed retest')
    oc=oc_before(bs,atr,pp,s,cfg,offset)
    if not oc:return c
    c.update(oc_range=public_zone(dict(lo=oc['lo'],hi=oc['hi'],t=bs[oc['start']]['t'],end_t=bs[oc['end']]['end']),d),ocTarget=d*oc['hi'],engineered_levels=[dict(p=d*p['p'],t=p['t'],confirmed_t=p['known_t']) for p in oc['highs']])
    add(c,0);add(c,1)
    loc=touched_location(bs,s,d,htf,daily,cfg,owners,owner,at_sweep=True)
    c.update(context_zone=context_zone(loc,d),context_location=loc['kind']+' '+loc['tf'] if loc else 'No confirmed HTF location')
    if loc:add(c,2)
    add(c,3);c.update(reason='Liquidity reclaimed at HTF location; waiting for closed 5m CHoCH.' if loc else 'Liquidity reclaimed but no unspent HTF location at the sweep. No automatic entry.',stage='FORMING',sweepLevel=d*sw['extreme'],sweepPool=sw['kind'],liquidity_sweep=sweep_evidence(sw,d),context_location=loc['kind']+' '+loc['tf'] if loc else 'No unspent HTF location')
    if not loc:return c
    level=oc['highs'][-1]['p'];c['confirmation_level']=d*level;shift=None;limit=min(len(bs),s+13)
    for j in range(s,limit):
        v=bs[j]
        if j>s and v['l']<sw['extreme']:return cancel(c,'New sweep extreme before CHoCH; wait for a new launch.')
        if v['c']>level and (j==s or bs[j-1]['c']<=level) and disp(v,atr[j],cfg):shift=j;break
    if shift is None:return expire(c,'No CHoCH within twelve closed 5m bars.') if len(bs)>=s+13 else c
    # Stage 2 starts with a fixed confirmed impulse. Zone must have been created
    # by that impulse, not by later price action; its full price range in discount.
    c.update(confirmation_t=bs[shift]['end'],confirmation_close=bs[shift]['c']*d);high=max(b['h'] for b in bs[s:shift+1]);mid=(high+sw['extreme'])/2
    zs=[signed_zone(z,d) for z in zz if z['d']==d and bs[s]['t']<=z['created']<=bs[shift]['end'] and z['t']>=bs[max(0,s-2)]['t']]
    zs=[z for z in zs if z['hi']<=mid and (z['invalid_t'] is None or z['invalid_t']>bs[shift]['end']) and (z['touch_t'] is None or z['touch_t']>bs[shift]['end']) and owners.get(z['id'],owner)==owner]
    if not zs:
        c.update(reason='CHoCH closed, but no fresh full discount/premium FVG or opposing-candle OB.');return c
    zone=max(zs,key=lambda z:(z['hi'],z['created']))
    if not claim(owners,[loc['id'],zone['id']],owner):return cancel(c,'POI already spent.')
    add(c,4);c.update(claim_t=bs[shift]['end'],claim_ids=[loc['id'],zone['id']],zone=public_zone(zone,d),reason='CHoCH and fresh discount/premium zone confirmed; waiting for closed retest.',
        context_location=loc['kind']+' '+loc['tf'],ocTarget=d*oc['hi'],ote=sorted([d*(high-.786*(high-sw['extreme'])),d*(high-.618*(high-sw['extreme']))]),discount_limit=d*mid)
    for j in range(shift+1,min(len(bs),shift+cfg['retest_bars']+1)):
        v=bs[j]
        if v['c']<zone['lo'] or v['l']<sw['extreme']:return cancel(c,'Distal close or swept extreme invalidated the retest.')
        if overlap(v,zone) and v['c']>=zone['hi'] and v['c']>v['o'] and v['c']<=mid:
            add(c,5)
            targets=sorted({p['p'] for p in oc['highs'] if v['c']<p['p']<=oc['hi']})
            smt_status=smt(bs,pp,s,sw['extreme'],twin,inverse,d,cfg,asof)
            return plan(c,bs,j,d,quote,atr,sw['extreme'],oc['hi'],targets[0] if targets else None,zone,loc,session,True,True,owners,owner,[loc['id'],zone['id']],
                        smtStatus=smt_status,smtConfirmed=smt_status=='confirmed',engineeredTargets=[d*t for t in targets],tp2=d*targets[1] if len(targets)>1 else None,
                        target_reference=dict(tf='5m',kind='Original consolidation high' if d==1 else 'Original consolidation low',scope='structural',p=d*oc['hi'],origin_t=bs[oc['start']]['t'],confirmed_t=bs[oc['end']]['end']))
    return expire(c,'Discount/premium retest window expired.') if len(bs)>shift+cfg['retest_bars'] else c


def external_targets(bs,pp,daily,htf,offset,i,ref,d,cfg,opposing=(),include_eq=True):
    """Opposing untaken liquidity at the actual entry close. Internal targets
    can be TP1, but final targets use source-backed external liquidity/POIs
    (local EQH/EQL is additionally allowed by the iFVG specification)."""
    cutoff=bs[i]['end']; history=bs[:i+1]; opposite=orient(history,-1)
    highs=[p for p in known(pp,i,'H') if p['p']>ref and not any(b['t']>=p['known_t'] and b['h']>p['p'] for b in history)]
    levels=sorted({p['p'] for p in highs});external=[]
    def add_target(p,tf,kind,origin_t,confirmed_t,scope='external'):
        if p>ref:external.append(dict(p=d*p,signed=p,tf=tf,kind=kind,scope=scope,origin_t=origin_t,confirmed_t=confirmed_t))
    day=next((b for b in reversed(daily) if b['end']<=cutoff),None)
    if day and not any(b['t']>=day['end'] and b['h']>day['h'] for b in history):
        add_target(day['h'],'Daily','PDH' if d==1 else 'PDL',day['t'],day['end'])
    # At a close, a session that just ended is eligible for the following entry.
    # Use a time-only sentinel; session_pools never reads its OHLC values.
    for p in available_pools(session_pools(opposite+[{'t':cutoff}],len(opposite),offset),opposite,cutoff):
        add_target(-p['p'],'Session',p['kind'].replace(' low',' high') if d==1 else p['kind'],p['t'],p['available_t'])
    for p in available_pools(opposing,opposite,cutoff):add_target(-p['p'],p['tf'],p['kind'],p['t'],p['available_t'])
    for z in htf:
        if z['d']!=-d or z['created']>cutoff or z['invalid_t'] is not None and z['invalid_t']<=cutoff:continue
        z=signed_zone(z,d)
        if z['touch_t'] is not None and z['touch_t']<=cutoff or any(b['t']>=z['created'] and b['h']>=z['lo'] for b in history):continue
        add_target(z['lo'],z['tf'],'Opposing '+z['kind'],z['t'],z['created'])
    if include_eq:
        atr=atrs(history[max(0,i-15):])[-1]
        for j,p in enumerate(highs):
            if any(abs(x['p']-p['p'])<=max(abs(p['p'])*cfg['eq_pct']/100,atr*cfg['eq_atr']) for x in highs[:j]):
                add_target(p['p'],'5m','Equal highs' if d==1 else 'Equal lows',p['t'],p['known_t'],'internal cluster')
    external.sort(key=lambda v:(v['signed'],{'Daily':0,'4H':1,'1H':2,'Session':3,'5m':4}[v['tf']],v['kind']))
    return levels,external


def target_public(v):return {k:x for k,x in v.items() if k!='signed'} if v else None


def wyckoff_target(r,ext,d):
    # Cause-and-effect projection is a reference, not an invented liquidity
    # pool. Never skip a closer real external pool above the range.
    projection=[r['hi']+n*r['height'] for n in (1.5,2.0)]
    target=next((v for v in ext if v['signed']>r['hi']),None)
    return target,sorted(d*x for x in projection)


def breaker_candidates(bs,pp,s,d):
    # Opposing bearish swing-low candle, preceding the higher-high counterpart
    # of the bearish mirror; bullish breaker is a bullish swing high before LL.
    # In signed long coordinates it is the last bullish swing high preceding LL.
    hs=known(pp,s-1,'H')
    out=[]
    for p in hs:
        j=p['i'];b=bs[j]
        if s-10<=j<s and b['c']>b['o'] and not any(x['c']>b['h'] for x in bs[j+1:s]):
            out.append(dict(kind='Breaker',tf='5m',d=-d,lo=b['l'],hi=b['h'],t=b['t'],created=p['known_t'],id=f'5m:Breaker:{d}:{b["t"]}:{p["known_t"]}',invalid_t=None,touch_t=None))
    return out


def inversion(bs,atr,pp,zz,htf,daily,sw,d,quote,cfg,offset,owners,session,opposing=()):
    s=sw['i'];owner=owner_id(sw,d);key='ifvg:'+owner
    c=base('ifvg',d,key,RULES['ifvg'][:2],reason='Reclaimed liquidity; waiting for opposing zone inversion.',entryMode=cfg['inversion_mode'])
    c.update(sweepLevel=d*sw['extreme'],sweepPool=sw['kind'],liquidity_sweep=sweep_evidence(sw,d))
    loc=touched_location(bs,s,d,htf,daily,cfg,owners,owner)
    c.update(context_zone=context_zone(loc,d),context_location=loc['kind']+' '+loc['tf'] if loc else 'No confirmed HTF location')
    zmin=bs[max(0,s-10)]['t'];t=bs[s]['t']
    zs=[signed_zone(z,d) for z in zz if z['d']==-d and zmin<=z['t']<t and z['created']<=t and (z['invalid_t'] is None or z['invalid_t']>t) and (z['touch_t'] is None or z['touch_t']>=t)]
    zs+=breaker_candidates(bs,pp,s,d)
    zs=[z for z in zs if owners.get(z['id'],owner)==owner]
    if not zs:return c
    z=max(zs,key=lambda z:(z['created'],z['t'],z['id']));add(c,2);c.update(confirmation_level=d*z['hi'],zone=public_zone(z,d),context_location=loc['kind']+' '+loc['tf'] if loc else 'No confirmed HTF location',reason='Opposing '+z['kind']+' identified. Awaiting 5m close through its distal edge.')
    inv=None
    for j in range(s,min(len(bs),s+11)):
        b=bs[j]
        if j>s and b['l']<sw['extreme']:return cancel(c,'New sweep extreme before inversion.')
        if b['c']>z['hi'] and (j==s or bs[j-1]['c']<=z['hi']) and b['c']>b['o'] and (z['kind']!='Breaker' or disp(b,atr[j],cfg)):inv=j;break
    if inv is None:return expire(c,'Inversion window expired.') if len(bs)>=s+11 else c
    ids=[z['id']]+([loc['id']] if loc else [])
    if not claim(owners,ids,owner):return cancel(c,'Opposing zone or HTF POI already spent.')
    add(c,3);z={**z,'kind':'iFVG' if z['kind']=='FVG' else 'Breaker','d':d}
    c.update(claim_t=bs[inv]['end'],claim_ids=ids,confirmation_t=bs[inv]['end'],confirmation_close=d*bs[inv]['c'],zone=public_zone(z,d),reason='Inversion confirmed; waiting for selected entry trigger.')
    entry_i=inv if cfg['inversion_mode']=='close' else None
    if entry_i is None:
        for j in range(inv+1,min(len(bs),inv+7)):
            b=bs[j]
            if b['c']<z['lo']:return cancel(c,'5m distal edge closed through before entry.')
            if overlap(b,z) and b['c']>=z['lo'] and b['c']>b['o']:entry_i=j;break
        if entry_i is None:return expire(c,'Six-bar inversion retest window expired.') if len(bs)>inv+6 else c
    add(c,4);ref=bs[entry_i]['c'];internal,ext=external_targets(bs,pp,daily,htf,offset,entry_i,ref,d,cfg,opposing)
    # Aggressive mode must meet >=2R to the nearest opposing pool, not skip to a farther pool.
    target=ext[0]['signed'] if ext else None
    nearest=min(internal+[v['signed'] for v in ext]) if internal or ext else None
    extreme=sw['extreme']
    if cfg['tight_ifvg_stop'] and ref-extreme>2.5*atr[entry_i]:extreme=z['lo']
    c=plan(c,bs,entry_i,d,quote,atr,extreme,target,internal[0] if internal else None,z,loc,session,True,True,owners,owner,ids,
                inversion_t=bs[inv]['end'],sweepPool=sw['kind'],nearest_liquidity=d*nearest if nearest is not None else None,target_reference=target_public(ext[0]) if ext else None)
    if cfg['inversion_mode']=='close' and c.get('stage')=='READY' and (nearest is None or (nearest-ref)/(ref-d*c['sl'])<2):
        c['checks'].pop();c.update(stage='REVIEW',reason='Aggressive inversion requires at least 2R to nearest opposing liquidity.')
    return c


def range_before(bs,atr,s):
    # At least 8 consecutive closed bars, two separated tests of both boundaries.
    for length in range(24,7,-1):
        if s<length:continue
        window=bs[s-length:s];lo=min(b['l'] for b in window);hi=max(b['h'] for b in window);height=hi-lo
        if not .5*atr[s-1]<=height<=4*atr[s-1] or height<=0 or any(y['t']-x['t']!=300 for x,y in zip(window,window[1:])):continue
        tol=max(.1*height,.15*atr[s-1]);low=[j for j,b in enumerate(window) if b['l']<=lo+tol];high=[j for j,b in enumerate(window) if b['h']>=hi-tol]
        if len(low)>=2 and low[-1]-low[0]>=2 and len(high)>=2 and high[-1]-high[0]>=2 and abs(window[-1]['c']-window[0]['c'])<=.6*height:
            return dict(lo=lo,hi=hi,height=height,start=s-length,end=s-1,t=window[0]['t'],end_t=window[-1]['end'])
    return None


def wyckoff(bs,atr,pp,htf,daily,s,d,quote,cfg,offset,owners,session,asof,twin,inverse,external=(),opposing=(),history=None):
    r=range_before(bs,atr,s)
    if r is None or bs[s]['l']>=r['lo']:return None
    owner=f'sweep:{bs[s]["end"]}:{d}';key='wyckoff:'+owner
    c=base('wyckoff',d,key,RULES['wyckoff'][:1],reason='Range boundary swept; waiting for reclaim and SMT.',entryMode=cfg['wyckoff_mode'])
    c['range']=public_zone(r,d)
    loc=touched_location(bs,s,d,htf,daily,cfg,owners,owner,range_start=r['start'])
    c.update(context_zone=context_zone(loc,d),context_location=loc['kind']+' '+loc['tf'] if loc else 'No confirmed HTF location')
    if loc:add(c,1)
    reclaim=None;extreme=bs[s]['l'];ex_i=s
    for j in range(s,min(len(bs),s+3)):
        b=bs[j]
        if b['l']<extreme:extreme=b['l'];ex_i=j
        if extreme<r['lo']-1.5*r['height']:return cancel(c,'Breakdown exceeds 1.5x range height.')
        if b['c']>r['lo']:reclaim=j;break
    c.update(sweepLevel=d*extreme,range_sweep_level=d*r['lo'],context_location=loc['kind']+' '+loc['tf'] if loc else 'HTF location not confirmed')
    if reclaim is None:return cancel(c,'Range failed to reclaim within three closed bars.') if len(bs)>=s+3 else c
    # The range boundary is always mandatory for Wyckoff. Record any external
    # level actually taken AND reclaimed in the same spring/UTAD, not a nearby
    # HTF swing that price never touched. Pool must be known before the spring.
    ps=pools(bs,pp,atr,s,daily,offset,cfg,external,d,history)
    ps.append(dict(kind='Range floor' if d==1 else 'Range ceiling',tf='5m',scope='internal',p=r['lo'],id=f'5m:range:{bs[r["start"]]["t"]}:{bs[s-1]["end"]}',t=bs[r['start']]['t'],available_t=bs[s-1]['end']))
    sw=sweep_sequence(bs,s,reclaim,ps)
    if sw is None:return cancel(c,'No reclaimed liquidity evidence.')
    c.update(liquidity_sweep=sweep_evidence(sw,d),sweepPool=sw['kind'])
    # The spring may reach the HTF band on its second/third bar. Reassess only
    # once the reclaim closes; no retrospective signal at the first wick.
    if not loc:
        loc=touched_location(bs,reclaim,d,htf,daily,cfg,owners,owner,range_start=r['start'])
        if loc and loc['created']<=bs[s]['t']:
            add(c,1);c.update(context_zone=context_zone(loc,d),context_location=loc['kind']+' '+loc['tf'])
        else:loc=None
    add(c,2)
    if not loc:return c
    confirm_i=None;entry_i=None
    if cfg['wyckoff_mode']=='reclaim':
        c['confirmation_level']=d*r['lo']
        if disp(bs[reclaim],atr[reclaim],cfg):confirm_i=entry_i=reclaim
    else:
        highs=[p['p'] for p in known(pp,reclaim-1,'H') if r['start']<=p['i']<=r['end'] and p['p']>bs[reclaim]['c']]
        level=min(highs) if highs else r['hi'];c['confirmation_level']=d*level
        for j in range(reclaim+1,min(len(bs),reclaim+13)):
            v=bs[j]
            if v['l']<extreme:return cancel(c,'Spring/UTAD extreme failed before SOS/SOW.')
            if v['c']>level and bs[j-1]['c']<=level and disp(v,atr[j],cfg):confirm_i=j;break
        if confirm_i is not None:
            leg=max(b['h'] for b in bs[reclaim:confirm_i+1]);mid=(leg+extreme)/2;c['discount_limit']=d*mid
            for j in range(confirm_i+1,min(len(bs),confirm_i+cfg['retest_bars']+1)):
                v=bs[j]
                if v['l']<extreme:return cancel(c,'Spring/UTAD extreme failed during secondary test.')
                if v['l']<=mid and extreme<v['c']<=mid and v['c']>v['o']:entry_i=j;break
    if confirm_i is None:
        c.update(reason='Reclaim detected; waiting for closed directional displacement / SOS.')
        if cfg['wyckoff_mode']=='reclaim' or len(bs)>reclaim+12:return expire(c,'Selected directional confirmation not completed.')
        return c
    add(c,3)
    if not claim(owners,[loc['id']],owner):return cancel(c,'HTF POI already spent.')
    c.update(claim_t=bs[confirm_i]['end'],claim_ids=[loc['id']],confirmation_t=bs[confirm_i]['end'],confirmation_close=d*bs[confirm_i]['c'])
    if entry_i is None:
        c.update(reason='SOS/SOW confirmed; waiting for secondary test in discount/premium.')
        return expire(c,'Secondary-test window expired.') if len(bs)>confirm_i+cfg['retest_bars'] else c
    add(c,4)
    status=smt(bs,pp,ex_i,extreme,twin,inverse,d,cfg,asof)
    c.update(smtStatus=status,smtConfirmed=status=='confirmed',smt_mode=cfg['smt_mode'])
    if status=='offline' and cfg['smt_mode']=='fallback':
        ref=bs[entry_i]['c'];_,ext=external_targets(bs,pp,daily,htf,offset,entry_i,ref,d,cfg,opposing,include_eq=False)
        source,projection=wyckoff_target(r,ext,d);target=source['signed'] if source else None;zone=dict(lo=extreme,hi=r['lo'],t=bs[ex_i]['t'],kind='Spring/UTAD',d=d)
        c=plan(c,bs,entry_i,d,quote,atr,extreme,target,r['hi'],zone,loc,session,True,True,owners,owner,[loc['id']],smtConfirmed=False,smtStatus='offline',range=public_zone(r,d),target_reference=target_public(source),projection_band=projection)
        c.update(stage='REVIEW',reason='Twin Feed Offline — Wyckoff-only manual review; verify SMT manually. No automatic order.')
        return c
    if status!='confirmed':
        c.update(stage='REVIEW' if status=='offline' and cfg['smt_mode']=='fallback' else 'FORMING',
            reason='Twin feed offline — Wyckoff-only manual review; no automatic entry.' if status=='offline' else 'SMT not yet confirmed on synchronized closed candles.')
        return c
    add(c,5)
    # SMT confirmation may only be known after the right side of the timestamp
    # window. Use a later *actual closed bar*, not an earlier entry price.
    earliest=bs[ex_i]['t']+(cfg['smt_window']+1)*300
    j=next((j for j in range(entry_i,len(bs)) if bs[j]['end']>=earliest),None)
    if j is None:return c
    if any(v['l']<extreme for v in bs[entry_i:j+1]):return cancel(c,'Spring/UTAD extreme failed before SMT became known.')
    if j!=entry_i:
        # No retroactive fill: the entry condition must still be satisfied on the later confirmation bar.
        v=bs[j];mid=(max(b['h'] for b in bs[reclaim:confirm_i+1])+extreme)/2 if cfg['wyckoff_mode']=='lps' else r['hi']
        if not (r['lo']<v['c']<=mid and v['c']>v['o']):return expire(c,'SMT confirmed after the entry opportunity passed.')
    ref=bs[j]['c'];_,ext=external_targets(bs,pp,daily,htf,offset,j,ref,d,cfg,opposing,include_eq=False)
    source,projection=wyckoff_target(r,ext,d);target=source['signed'] if source else None;zone=dict(lo=extreme,hi=r['lo'],t=bs[ex_i]['t'],kind='Spring/UTAD',d=d)
    return plan(c,bs,j,d,quote,atr,extreme,target,r['hi'],zone,loc,session,True,True,owners,owner,[loc['id']],smtConfirmed=True,smtStatus='confirmed',range=public_zone(r,d),target_reference=target_public(source),projection_band=projection)


def prior_fvg(gaps, sweep, direction):
    """Video comparison only. A receiving gap must predate the sweep wick."""
    if not sweep or direction not in (-1, 1):
        return None
    t, price = sweep["extreme_t"], sweep["extreme"]
    matches = [z for z in gaps if z["kind"] == "FVG" and z["d"] == direction
               and z["created"] <= t and z["lo"] <= price <= z["hi"]
               and (z["invalid_t"] is None or z["invalid_t"] > t)]
    if matches:
        source = max(matches, key=lambda z: z["created"])
        return {k:source[k] for k in ("tf","lo","hi","created")}


def scan(data,quote,cfg,owners,twin=None,inverse=False):
    """Rebuild recent causal sequences; choose one best card per model.
    Owner claims are retained even if the first setup later expires. Replay uses
    timestamps, not moving array indices, for persistent POI identity.
    """
    if len(data.get('5m',[]))<100:return [base(m,reason='Waiting for completed 5m history') for m in cfg['enabled']]
    original=data['5m'];asof=original[-1]['end'];off=offset_seconds(quote,cfg)
    htf=[z for tf in ('1H','4H') for z in zones(data.get(tf,[]),tf,cfg)]
    zz=zones(original,'5m',cfg);out={m:[] for m in cfg['enabled']}
    # Process sweep events chronologically across directions. Candidate evaluation
    # may see later bars only to complete the sequence at their own timestamps.
    views={d:(orient(original,d),orient(data.get('Daily',[]),d)) for d in (1,-1)}
    contexts={d:(atrs(bs),pivots(bs,cfg['pivot_bars'])) for d,(bs,_) in views.items()}
    external={d:external_swing_pools(data,cfg,d) for d in (1,-1)}
    history={d:PoolHistory(bs) for d,(bs,_) in views.items()}
    bypass=cfg['bypass_killzone'] or (cfg['crypto_bypass'] and quote.get('crypto') is True)
    for i in range(max(24,len(original)-MAX_SWEEP_AGE),len(original)):
        for d,(bs,daily) in views.items():
            a,pp=contexts[d];session=(bypass,off)
            if 'wyckoff' in out:
                c=wyckoff(bs,a,pp,htf,daily,i,d,quote,cfg,off,dict(owners),session,asof,twin,inverse,external[d],external[-d],history[d])
                if c:out['wyckoff'].append(c)
            if not ('mm' in out or 'ifvg' in out):continue
            # Cheap wick filter before constructing pools.
            if bs[i]['c']<=bs[i]['l']:continue
            sw=sweep_at(bs,i,pools(bs,pp,a,i,daily,off,cfg,external[d],d,history[d]))
            if sw is None:continue
            if 'mm' in out:out['mm'].append(mm(bs,a,pp,zz,htf,daily,sw,d,quote,cfg,off,dict(owners),session,asof,twin,inverse))
            if 'ifvg' in out:out['ifvg'].append(inversion(bs,a,pp,zz,htf,daily,sw,d,quote,cfg,off,dict(owners),session,external[-d]))
    # Commit launch ownership in actual confirmation-time order, not sweep order.
    launched=sorted([c for items in out.values() for c in items if c.get('claim_t')],key=lambda c:(c['claim_t'],c['key']))
    for c in launched:
        owner=c['key'].split(':',1)[1]
        if not claim(owners,c['claim_ids'],owner):cancel(c,'POI already spent by earlier confirmed reversal.')
    cards=[]
    liquidity=major_liquidity(data,asof,original[-1]['c'],cfg)
    watch=watch_locations(data,htf,asof,original[-1]['c'],owners)
    for m,items in out.items():
        def rank(c):
            live=c['stage'] not in ('EXPIRED','INVALIDATED') and (c.get('signal_t') is None or 0<=asof-c['signal_t']<=scan_seconds(quote))
            t=c.get('signal_t') or int(c['key'].split(':')[-2]) if c['key'] else 0
            # First prefer actionable fresh cards, then recent forming evidence.
            return (live,c['stage']=='READY' and live,len(c['checks']),t)
        if items:
            c=max(items,key=rank)
            t=c.get('signal_t') or int(c['key'].split(':')[-2])
            if c['stage'] in ('FORMING','CONTEXT','REVIEW') and asof-t>3600:expire(c,'Setup observation window elapsed.')
        else:c=base(m)
        c['session_filter']=('Bypassed' if bypass else 'Clock unverified' if off is None else 'UTC London / New York windows')
        c['context_levels']=liquidity
        c['context_watch_zones']=watch
        cards.append(c)
    return cards


def live_card(candidate,data,quote,cfg):
    """Re-evaluate freshness and executable quote without changing signal identity,
    initial levels or closed-candle evidence. Existing scanner feed gate applies.
    """
    c=dict(candidate);d=c['d'];t=c.get('signal_t');now=quote.get('raw_time',0)
    if c['stage'] not in ('READY','REVIEW','CONTEXT') or not t:return c
    ttl=scan_seconds(quote)
    if not 0<=now-t<=ttl:return expire(c,f'Closed confirmation older than {ttl} seconds.')
    if c['stage']!='READY':return c
    px=quote['ask'] if d==1 else quote['bid'];dist=d*(c['entry']-c['sl']);zone=c.get('zone')
    after=[b for b in data['5m'] if b['end']>t]
    if cfg['distal_m1']:after += [b for b in data.get('1m',[]) if b['end']>t]
    if zone and any(d*(b['c']-(zone['lo'] if d==1 else zone['hi']))<0 for b in after):return cancel(c,'Closed candle invalidated entry zone.')
    if any((b['l']<=c['sl'] if d==1 else b['h']>=c['sl']) for b in after) or d*(px-c['sl'])<=0:return cancel(c,'Proposed stop breached after confirmation.')
    if d*(c['tp']-px)<=0:return expire(c,'Target already passed.')
    if c.get('discount_limit') is not None and d*(px-c['discount_limit'])>0:return expire(c,'Executable price left discount/premium.')
    # Limit chasing without modifying either structural level.
    if abs(px-c['entry'])>max(.5*dist,quote['spread']*2):return expire(c,'Executable price moved too far from closed entry.')
    if quote.get('review_required') is not False or quote.get('trade_mode') in (0,3) or (quote.get('trade_mode')==1 and d==-1) or (quote.get('trade_mode')==2 and d==1):
        c.update(stage='REVIEW',reason='Broker contract or asset adaptation requires review.')
    cap=quote.get('stop_cap_pct');stop_pct=d*(px-c['sl'])/px*100
    if cap is None or stop_pct<=0 or (stop_pct>cap and not quote.get('demo_stop_advisory')):c.update(stage='REVIEW',reason='Structural stop exceeds existing asset price-distance cap.')
    return c
