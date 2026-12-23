"""One-click early demo order preparation. No independent send path.
All sends use the automatic executor's same receipt, lock and reconciliation.
"""
import hashlib
import math
from aurora_shadow_feed import require, same_demo, Blocked
import aurora_demo_execution as broker
import aurora_strategy_execution as strategy
import aurora_shadow as shadow
from early_desk import MODELS, match_candidate

TTL_BY_MODEL={'five':180,'course4h':900,'flip':300}
MISSING={'five':'Later directional 1m close outside OB','course4h':'Return to shift-origin zone',
         'flip':'Return to shift-origin proxy zone; exact flip remains discretionary'}


def rows(state):
    for symbol,row in sorted((state.get('symbols') or {}).items()):
        for m in (row.get('summary') or {}).get('models',[]):
            n=MODELS.get(m.get('model'))
            if n and m.get('stage')=='FORMING' and isinstance(m.get('checks'),list) and len(m['checks'])==n[0]:
                yield symbol,row,m


def prepare(mt5,state,c,expected,tid,sid,symbol,model,key,d,tag,magic,consumed,prior=None):
    a,t,s=broker.guard(mt5,state,expected,tid,sid,trading=True,flat=True)
    marker=strategy.setup_key(expected,symbol,model,key,d)
    require(marker not in consumed,'This setup already has an execution receipt. No duplicate entry.')
    signal_id=hashlib.sha256(('early:'+marker).encode()).hexdigest()
    require(signal_id not in consumed,'Early order already attempted.')
    require(state.get('version') in ('3.1.9','3.2.0'),'Early execution needs scanner 3.1.9 or 3.2.0.')
    match={'symbol':symbol,'model':model,'key':key,'d':d}
    m=match_candidate(state,match)
    require(m is not None,'Early setup is no longer an eligible FORMING candidate. Refresh the card.')
    row=state['symbols'][symbol]; q=row.get('quote') or {}; e=m['early']
    require(broker.fresh_row(row),'Feed/analysis stale.')
    require(q.get('review_required') is False,'Asset adaptation requires manual review.')
    ttl=broker.signal_seconds(mt5) if model=='five' else TTL_BY_MODEL.get(model)
    require(e.get('missing')==MISSING.get(model) and e.get('ttl')==ttl, 'Missing early-entry evidence.')
    require(isinstance(key,str) and key and all(broker.num(e.get(k),True) for k in ('entry','sl','tp','anchor_t','zone_t','extreme','stop_base')), 'Incomplete provisional structural plan.')
    z=m.get('zone') or {}
    require(broker.num(z.get('lo'),True) and broker.num(z.get('hi'),True) and z['lo']<=z['hi'] and z.get('t')==e['zone_t'], 'Model zone identity unavailable.')
    base=min(z['lo'],e['extreme']) if d==1 else max(z['hi'],e['extreme'])
    require(base==e['stop_base'] and d*(base-e['sl'])>0 and d*(e['entry']-e['sl'])>0 and d*(e['tp']-e['entry'])>0,'Invalid provisional structural levels.')
    bid,ask,raw=broker.live_quote(mt5,state,symbol)
    require(0<=raw-e['anchor_t']<=e['ttl'],'Early evidence is no longer fresh.')
    meta,fill=broker.contract(mt5,symbol,d)
    entry=ask if d==1 else bid
    sl=broker.round_tick(e['sl'],meta.trade_tick_size,d==-1)
    tp=broker.round_tick(e['tp'],meta.trade_tick_size,d==-1)
    # Preserve the structural stop. Bound DEMO previews calculate a 4R target below.
    ref=entry; dist=d*(ref-sl)
    structural=dict(anchor_t=e['anchor_t'],zone_t=e['zone_t'],zone_lo=z['lo'],zone_hi=z['hi'],sweep_extreme=e['extreme'],stop_base=base)
    if prior is not None:
        expected_fields=dict(signal_id=signal_id,symbol=symbol,model=model,signal_key=key,d=d,structure=structural,
                             volume=meta.volume_min,tick_size=meta.trade_tick_size,fill_policy=fill,execution_mode=meta.trade_exemode)
        require(all(prior.get(k)==v for k,v in expected_fields.items()),'Early structure or broker contract changed; refresh the card.')
        sl,tp,ref,dist=(prior[k] for k in ('sl','tp','reference','original_stop_distance'))
        # Do not silently widen a displayed stop to accommodate a changed buffer.
        require(d*(sl-e['sl'])<=meta.trade_tick_size/2+1e-10,'Current structural stop padding exceeds the displayed plan; refresh.')
    adverse=e.get('adverse')
    require(adverse is None or (broker.num(adverse,True) and d*(adverse-sl)>0),'Displayed provisional stop was breached after the sweep.')
    require(broker.num(dist,True),'Invalid stop distance.')
    # Ensure the actual price remains close to the latest scanner early plan;
    # the existing 5% envelope additionally binds the exact clicked preview.
    require(abs(entry-e['entry'])<=.05*d*(e['entry']-e['sl'])+1e-10,'Executable quote moved away from the provisional plan.')
    cap=q.get('stop_cap_pct'); actual=d*(entry-sl)/entry*100
    advisory = getattr(mt5,'jarvis_bound',False) and mt5.cfg.mode=='DEMO' and mt5.who==mt5.cfg.demo
    require(broker.num(cap,True) and actual>0 and (advisory or actual<=cap),'Current stop distance exceeds model cap.')
    if advisory and prior is None:
        tp=broker.demo_target(entry,sl,d,meta.trade_tick_size,e['tp'])
    measures=broker.measure(mt5,a,meta,symbol,d,bid,ask,sl,tp,meta.volume_min,ref,dist,
                            minimum_rr=broker.DEMO_AUTO_MIN_RR if advisory else broker.MIN_RR)
    plan=dict(symbol=symbol,model=model,name=m.get('name',model),d=d,signal_id=signal_id,signal_key=key,
              signal_t=e['anchor_t'],setup_marker=marker,entry_kind='user-initiated-early',structure=structural,
              missing_confirmation=e['missing'],checks_completed=len(m['checks']),checks_total=MODELS[model][1],
              original_entry=prior['original_entry'] if prior else e['entry'],original_sl=prior['original_sl'] if prior else e['sl'],original_tp=prior['original_tp'] if prior else e['tp'],reference=ref,sl=sl,tp=tp,
              original_stop_distance=dist,volume=meta.volume_min,tick_size=meta.trade_tick_size,fill_policy=fill,
              execution_mode=meta.trade_exemode,raw_quote_time=raw,spread_cap=.5*dist,**measures,**shadow.context_details(row,m))
    req=dict(action=mt5.TRADE_ACTION_DEAL,symbol=symbol,volume=meta.volume_min,type=mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL,
             sl=sl,tp=tp,deviation=max(0,int(math.floor(.05*dist/meta.point))),magic=magic,comment=tag,
             type_time=mt5.ORDER_TIME_GTC,type_filling=fill)
    if meta.trade_exemode!=2:req['price']=entry
    same_demo(mt5,expected,tid)
    chk=mt5.order_check(req)
    require(chk is not None and getattr(chk,'retcode',None)==0,'Broker order_check failed: '+str(getattr(chk,'retcode',None)))
    same_demo(mt5,expected,tid)
    return plan,req
