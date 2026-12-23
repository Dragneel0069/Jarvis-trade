"""Read-only management state machine for verified institutional demo fills.
Never sends an order or modifies broker SL/TP. Store advisory state in receipts.
"""
from institutional_engine import NAMES, orient, pivots, known


def advance(plan,position,bars,previous=None,m1=None,pivot_bars=3):
    d=plan['d'];entry=position['price_open'];start=plan['raw_quote_time'];tp1=plan['tp1'];z=plan.get('zone') or {};buffer=plan['stop_buffer']
    state={**dict(trailStage=0,trailingSL=plan['sl'],protected=plan['sweepLevel'],last_bar=start,last_m1=start,hard_exit=None,events=[]),**(previous or {})}
    state['events']=list(state.get('events',[]));state.update(symbol=plan['symbol'],model=plan['model'],name=NAMES[plan['model']],d=d,actual_entry=entry,broker_sl=position['sl'],broker_tp=position['tp'],tp1=tp1,advisory_only=True)
    if state.get('hard_exit'):return state
    b=orient(bars,d);pp=pivots(b,pivot_bars);ex=d*entry;target=d*tp1
    tp1_valid=target>ex
    if not tp1_valid:state['tp1_note']='TP1 is no longer ahead of the actual fill; no partial or breakeven trigger.'
    def event(msg,t):
        if not state['events'] or state['events'][-1]['message']!=msg:state['events'].append(dict(t=t,message=msg))
        state['events']=state['events'][-40:]
    def hard(msg,t):state['hard_exit']=msg;event(msg,t)
    distal=d*(z.get('lo') if d==1 else z.get('hi')) if z and z.get('lo') is not None and z.get('hi') is not None else None
    # A 5m candle beginning before fill cannot establish a post-fill high/low.
    # Combine optional 1m distal checks by close timestamp, never use forming bars.
    timeline=[]
    for i,v in enumerate(b):
        if v['t']>=start and v['end']>state['last_bar']:timeline.append((v['end'],1,i,v))
    for i,v in enumerate(orient(m1 or [],d)):
        if v['t']>=start and v['end']>state['last_m1']:timeline.append((v['end'],0,i,v))
    for t,tf,i,v in sorted(timeline,key=lambda x:(x[0],x[1])):
        if tf==0:
            state['last_m1']=t
            if state['trailStage']==0 and distal is not None and v['c']<distal:hard('HARD EXIT — DISTAL OB/FVG INVALIDATED (1m close)',t);break
            continue
        state['last_bar']=t
        if v['c']<d*state['protected']:hard('HARD EXIT — OPPOSING 5m CHoCH',t);break
        if state['trailStage']==0 and distal is not None and v['c']<distal:hard('HARD EXIT — DISTAL OB/FVG INVALIDATED',t);break
        if tp1_valid and state['trailStage']==0 and v['h']>=target:
            state.update(trailStage=1,trailingSL=entry);event('TP1 HIT — partial 30–50% / breakeven advisory; broker stop unchanged',t)
        highs=known(pp,i-1,'H');high=highs[-1] if highs else None
        if i<1 or not high or high['t']<start or not b[i-1]['c']<=high['p']<v['c']:continue
        lows=[p for p in known(pp,i-1,'L') if high['i']<p['i']<i and p['t']>=start]
        if not lows:continue
        low=lows[-1]['p']
        if low>d*state['protected']:state['protected']=d*low
        if state['trailStage']>=1 and low-buffer>d*state['trailingSL']:
            state['trailingSL']=d*(low-buffer);state['trailStage']+=1;event('BOS-to-BOS — proposed trailing stop advanced',t)
    if tp1_valid and not state['hard_exit'] and state['trailStage']==0 and type(position.get('price_current')) in (int,float) and d*position['price_current']>=target:
        state.update(trailStage=1,trailingSL=entry);event('TP1 HIT — partial 30–50% / breakeven advisory; broker stop unchanged',state['last_bar'])
    return state
