"""Aurora 4.0.5 Stage 03: read-only shadow execution. No order submission.
Run alongside Aurora 3.1.7 or 3.1.8. All positions and exits are hypothetical.
"""
from pathlib import Path
from demo_policy import bound_demo, signal_seconds
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
import json, math, time, os, tempfile, html, sys, webbrowser, hashlib
from aurora_shadow_feed import read_scanner, scanner_identity, same_demo, terminal_identity, require, Blocked
from strategy_alignment import COUNTERTREND_REVIEW, SPREAD_REVIEW, evaluation_stage
from institutional_engine import RULES as INSTITUTIONAL_RULES

ROOT = Path(__file__).resolve().parent
IST = timezone(timedelta(hours=5, minutes=30))
MODELS = {'five': 6, 'volume': 5, **{m:len(r) for m,r in INSTITUTIONAL_RULES.items()}}
FRESH = 15
MAX_GAP = 30
CONTEXT_POLICY = 'context-advisory-v1'
SUPPORTED_SCANNER_VERSIONS = ('3.1.7', '3.1.8', '3.1.9', '3.2.0')
EXECUTION_POLICY = 'adaptive-spread-remaining-rr-v1'
# Experimental, bounded shadow-only thresholds: (ATR-cap floor in R, hard ceiling in R).
SPREAD_BANDS = {'forex':(.10,.15), 'gold':(.15,.20), 'crypto':(.20,.25)}
MIN_RR = 1.8
TEST_PROFILE = 'demo-pipeline-test-v1'
TEST_RISK_PERCENT = 10.0
TEST_SPREAD_R = .50
TEST_EXECUTION_POLICY = 'demo-test-spread-remaining-rr-v1'
RESEARCH_MAX_OPEN = 50
RESEARCH_MAX_SECONDS = 86400



def number(x, positive=False):
    return type(x) in (int, float) and math.isfinite(x) and (x > 0 if positive else True)


def price_round(x, step, up):
    return float((Decimal(str(x))/Decimal(str(step))).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*Decimal(str(step)))


def day(t):
    return datetime.fromtimestamp(t, IST).date().isoformat()


def stamp(t):
    return datetime.fromtimestamp(t, IST).strftime('%Y-%m-%d %H:%M:%S IST')


def cfg_load(path):
    c = json.loads(Path(path).read_text(encoding='utf-8-sig'))
    c.pop('run_profile',None)
    require(type(c.get('demo_login')) is int and c['demo_login'] > 0 and isinstance(c.get('demo_server'),str) and c['demo_server'], 'Set the intended demo login and server in shadow_config.json.')
    for k in ('virtual_capital_usd','risk_percent','poll_seconds'):
        require(number(c.get(k),True), 'Invalid configuration: '+k)
    require(c['risk_percent'] <= 1 and 1 <= c['poll_seconds'] <= 5 and c.get('max_positions')==1, 'This shadow release supports at most one virtual position, risk <= 1%, polling 1-5 seconds.')
    require(type(c.get('daily_loss_limit')) is int and 1 <= c['daily_loss_limit'] <= 10, 'Invalid daily loss limit.')
    require(number(c.get('cost_reserve_usd')) and 0 <= c['cost_reserve_usd'] < budget(c), 'Cost reserve must be smaller than planned cash risk.')
    return c


def is_test(c):
    return c.get('run_profile') == TEST_PROFILE


def select_profile(c, test=False):
    # The on-disk normal config stays conservative. Only the explicit test
    # launcher can opt into this fixed, temporary, simulation-only profile.
    c = dict(c)
    c.pop('run_profile', None)
    require(number(c.get('risk_percent'),True) and c['risk_percent']<=1, 'Select a test profile only from a valid standard config (risk <= 1%).')
    if test:
        require(c['demo_server']=='Elefin-Demo', 'Demo test mode requires the configured Elefin-Demo server.')
        c.update(run_profile=TEST_PROFILE, risk_percent=TEST_RISK_PERCENT)
        require(c['cost_reserve_usd'] < budget(c), 'Cost reserve exceeds test risk budget.')
    return c


def policy(c):
    return TEST_EXECUTION_POLICY if is_test(c) else EXECUTION_POLICY


def profile_info(c):
    return dict(name=TEST_PROFILE if is_test(c) else 'standard', simulation_only=True,
                virtual_capital_usd=c['virtual_capital_usd'],risk_percent=c['risk_percent'],
                risk_budget_usd=budget(c),cost_reserve_usd=c['cost_reserve_usd'],
                max_positions=c['max_positions'],daily_loss_limit=c['daily_loss_limit'],
                min_gross_rr=MIN_RR, spread_cap_r=TEST_SPREAD_R if is_test(c) else None,
                execution_policy=policy(c))


def assert_other_profile_idle(path):
    # Both profiles share the same process lock. Do not abandon an open
    # simulated position by switching to the other profile.
    if Path(path).exists():
        other=json.loads(Path(path).read_text(encoding='utf-8'))
        require(isinstance(other,dict) and 'position' in other, 'Other profile ledger is invalid; preserve it and review before switching.')
        require(other['position'] is None, 'Other Shadow profile has an open virtual position. Do not switch profiles until reconciled.')


def budget(c):
    return c['virtual_capital_usd']*c['risk_percent']/100


def atomic(path, text):
    path = Path(path)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w',encoding='utf-8',dir=path.parent,delete=False) as f:
            tmp=Path(f.name); f.write(text); f.flush(); os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if tmp is not None and tmp.exists(): tmp.unlink()


def fresh_state(state, c, now):
    expected = (c['demo_login'],c['demo_server'],0)
    require(scanner_identity(state)==expected, 'Wrong account: this shadow add-on is bound to the configured Elefin demo only.')
    require(state.get('version') in SUPPORTED_SCANNER_VERSIONS,
            'Unsupported Aurora scanner version. Shadow 4.0.5 supports Aurora 3.1.7 through 3.2.0.')
    require(number(state.get('worker_age')) and state['worker_age']<=FRESH and number(state.get('server_time')) and abs(now-state['server_time'])<=FRESH, 'Scanner is not fresh.')
    source=state['connection'].get('source_id')
    require(isinstance(source,str) and source, 'Scanner source identity unavailable.')
    return source


def fresh_row(row):
    return row.get('live') is True and row.get('feed_state')=='LIVE' and all(number(row.get(k)) and 0<=row[k]<=FRESH for k in ('quote_age_observed','analysis_age'))


def signal_id(c,symbol,m):
    return hashlib.sha256(json.dumps([c['demo_login'],c['demo_server'],symbol,m['model'],m['key'],m['d'],m['signal_t']],separators=(',',':')).encode()).hexdigest()


def context_details(row,m):
    """Classify the market context for research, never as a direction veto."""
    summary=row.get('summary') or {}; frames=summary.get('frames') or {}
    d=m.get('d'); h,one,fifteen=[(frames.get(tf) or {}) for tf in ('4H','1H','15m')]
    def bias(f): return 'Bullish' if f.get('d')==1 else 'Bearish' if f.get('d')==-1 else 'Unconfirmed'
    if d not in (-1,1) or h.get('d') not in (-1,1): label='Unconfirmed / mixed context'
    elif h.get('d')==-d:
        label='4H pullback trade' if one.get('d')==d else 'Counter-trend scalp'
    elif all(f.get('d')==d and f.get('phase')=='Push / near extreme' for f in (h,one,fifteen)):
        label='Trend-aligned continuation'
    elif any(f.get('d')==-d or f.get('phase')=='Pullback' for f in (h,one,fifteen)):
        label='Trend-aligned / pullback caution'
    else: label='Trend-aligned / mixed context'
    risk=((summary.get('context') or {}).get('candidates') or {}).get(m.get('model')) or {}
    warnings=[str(w.get('title') or w.get('message') or 'Context caution') if isinstance(w,dict) else str(w) for w in (risk.get('warnings') or [])]
    note=' | '.join(f'{tf}: {bias(f)} ({f.get("phase") or "Unconfirmed"})' for tf,f in zip(('4H','1H','15m'),(h,one,fifteen)))
    if not risk: warnings.append('Scanner context warnings unavailable; direction is advisory in this simulation.')
    return dict(context_type=label,context_note=note,context_warnings=warnings,context_policy=CONTEXT_POLICY,scanner_stage=m.get('stage'),scanner_reason=m.get('reason',''))


def candidate_rows(state):
    for symbol,row in sorted((state.get('symbols') or {}).items()):
        for m in (row.get('summary') or {}).get('models',[]):
            if m.get('model') in INSTITUTIONAL_RULES and state.get('version')!='3.2.0':continue
            if evaluation_stage(row,m):
                yield symbol,row,m


def feed_details(row):
    q=row.get('quote') or {}; summary=row.get('summary') or {}
    keys=('quote_age_observed','analysis_age','bar_lag_seconds')
    result={k:row.get(k) if number(row.get(k)) else None for k in keys}
    result.update(feed_state=row.get('feed_state'),feed_status=row.get('status',''),scanner_live=row.get('live') is True,
                  scanner_bid=q.get('bid'),scanner_ask=q.get('ask'),scanner_spread=q.get('spread'),
                  scanner_raw_time=q.get('raw_time'),scanner_clock_delta=q.get('clock_delta'),
                  scanner_m1_closed_at=summary.get('closed_at'),fresh_limit_seconds=FRESH)
    reasons=[]
    if row.get('live') is not True or row.get('feed_state')!='LIVE': reasons.append('Scanner not LIVE: '+str(row.get('status') or row.get('feed_state') or 'unknown'))
    for k in ('quote_age_observed','analysis_age'):
        v=result[k]
        if v is None or not 0<=v<=FRESH: reasons.append(k+'='+str(v)+'s (limit '+str(FRESH)+'s)')
    result['freshness_issues']=reasons
    return result


def quote_now(mt5,symbol,row,audit=None):
    q=row.get('quote') or {}
    tick=mt5.symbol_info_tick(symbol)
    bid,ask,raw=(getattr(tick,k,None) for k in ('bid','ask','time'))
    if audit is not None:
        audit.update(broker_bid=bid if number(bid) else None,broker_ask=ask if number(ask) else None,broker_raw_time=raw if number(raw) else None)
        audit['quote_delta_seconds']=raw-q['raw_time'] if number(raw) and number(q.get('raw_time')) else None
    require(all(number(x,True) for x in (bid,ask,raw,q.get('raw_time'))) and ask>=bid,'No valid broker quote.')
    require(0<=raw-q['raw_time']<=FRESH, 'Broker quote and Aurora snapshot are not synchronized.')
    if audit is not None: audit['quote_synchronized']=True
    return bid,ask,raw


def ticket(mt5,c,symbol,row,m,audit=None,*,minimum_rr=MIN_RR,target_fn=None):
    # Capture measurements independently of the first failed execution guard.
    audit={} if audit is None else audit
    audit.update(feed_details(row)); audit.update(policy=policy(c), run_profile=profile_info(c)['name'], risk_budget=budget(c),cost_reserve=c['cost_reserve_usd'],min_rr=minimum_rr,
        reference=m.get('entry'),original_sl=m.get('sl'),original_tp=m.get('tp'),quote_synchronized=False)
    require(fresh_row(row),'Feed/analysis stale; wait for live synchronized data.')
    require(evaluation_stage(row,m) and isinstance(m.get('checks'),list) and len(m['checks'])==MODELS[m['model']], 'Incomplete or unsupported strategy.')
    d=m.get('d'); require(type(d) is int and d in (-1,1), 'Invalid signal direction.')
    require(isinstance(m.get('key'),str) and m['key'] and all(number(m.get(k),True) for k in ('entry','sl','tp','signal_t')), 'Missing signal identity or price levels.')
    ref,original_sl,original_tp=m['entry'],m['sl'],m['tp']; dist=d*(ref-original_sl)
    require(dist>0 and d*(original_tp-ref)>0,'Invalid original structural levels.')
    summary=row.get('summary') or {}; q=row.get('quote') or {}; context=context_details(row,m)
    require(q.get('review_required') is False, 'Asset adaptation requires manual review or permission is unknown.')
    bid,ask,raw=quote_now(mt5,symbol,row,audit)
    age=raw-m['signal_t']; audit['signal_age_seconds']=age
    demo_order = bound_demo(mt5) and is_test(c)
    require(0<=age<=signal_seconds(mt5),'Signal is no longer fresh.')
    entry=ask if d==1 else bid; exit_side=bid if d==1 else ask; spread=ask-bid
    drift=d*(entry-ref)
    audit.update(entry=entry,spread=spread,original_stop_distance=dist,entry_drift=drift,entry_drift_r=drift/dist,
                 legacy_drift_limit=dist*.10,asset_class=q.get('asset_class','unknown'))
    old,ratio,limit=q.get('spread'),summary.get('spread_atr'),q.get('spread_atr_limit')
    atr=old/ratio if number(old,True) and number(ratio,True) else None
    legacy=atr*limit if number(atr,True) and number(limit,True) else None
    band=SPREAD_BANDS.get(audit['asset_class'])
    cap=min(max(legacy,band[0]*dist),band[1]*dist) if legacy is not None and band else legacy
    if is_test(c):
        # Explicitly relaxed demo-only cap, using verified executable bid/ask.
        # Missing ATR is diagnostic in test mode, not a veto.
        cap=TEST_SPREAD_R*dist
    audit.update(atr_m1=atr,scanner_atr_ratio_limit=limit,legacy_spread_limit=legacy,spread_limit=cap,
                 spread_r=spread/dist,spread_atr_live=spread/atr if atr else None,
                 spread_pass=cap is not None and spread<=cap+1e-10)
    meta=mt5.symbol_info(symbol); mode=getattr(meta,'trade_mode',None)
    direction_ok=mode in ((1,4) if d==1 else (2,4))
    audit['broker_direction_allowed']=direction_ok
    require(direction_ok,'Broker direction restricted.')
    step,tick,point,vmin,vmax=(getattr(meta,k,None) for k in ('volume_step','trade_tick_size','point','volume_min','volume_max'))
    stops=getattr(meta,'trade_stops_level',None)
    require(all(number(x,True) for x in (step,tick,point,vmin,vmax)) and vmax>=vmin and number(stops) and stops>=0,'Incomplete contract specifications.')
    sl=price_round(original_sl,tick,d==-1); tp=price_round(original_tp,tick,d==-1)
    if target_fn is not None:
        tp=target_fn(entry,sl,d,tick,original_tp)
    stop_dist=d*(exit_side-sl); target_dist=d*(tp-exit_side)
    actual_dist=d*(entry-sl); reward=d*(tp-entry)
    stop_ok=actual_dist>0 and reward>0 and stop_dist>=max(tick,stops*point)-1e-10 and target_dist>=max(tick,stops*point)-1e-10
    rr=reward/actual_dist if actual_dist>0 and reward>0 else None
    stop_cap=q.get('stop_cap_pct'); stop_pct=actual_dist/entry*100
    stop_cap_ok=number(stop_cap,True) and 0<stop_pct<=stop_cap
    audit.update(sl=sl,tp=tp,remaining_rr=rr,stop_valid=stop_ok,stop_cap_pct=stop_cap,actual_stop_pct=stop_pct,
                 min_lot=vmin,volume_step=step,broker_min_stop_distance=max(tick,stops*point),rr_pass=rr is not None and rr>=minimum_rr-1e-10)
    typ=mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL
    risk_cap=budget(c); reserve=c['cost_reserve_usd']
    def calc(vol):
        p=mt5.order_calc_profit(typ,symbol,vol,entry,sl)
        margin=mt5.order_calc_margin(typ,symbol,vol,entry)
        require(number(p) and p<0 and number(margin) and margin>=0,'Broker risk or margin calculation unavailable.')
        return -p,margin
    acc=mt5.account_info(); free=getattr(acc,'margin_free',None)
    free_ok=number(free) and free>=0
    minloss=minmargin=None; calc_error=None
    if actual_dist>0:
        try: minloss,minmargin=calc(vmin)
        except Blocked as e: calc_error=str(e)
    minrisk=minloss+reserve if minloss is not None else None
    if demo_order:
        audit.update(risk_budget=None, broker_free_margin=free)
    minrisk_ok=number(minrisk) and (demo_order or minrisk<=risk_cap+1e-10)
    margin_ok=free_ok and minmargin is not None and minmargin<=(free if demo_order else min(c['virtual_capital_usd'],free))
    audit.update(min_lot_price_risk=minloss,min_lot_total_risk=minrisk,min_lot_margin=minmargin,min_lot_risk_pass=minrisk_ok,min_lot_margin_pass=margin_ok)
    blockers=[]
    if not stop_ok: blockers.append('SL/TP not valid at current executable quote.')
    demo_advisory = (is_test(c) and getattr(mt5,'jarvis_bound',False) and mt5.cfg.mode=='DEMO'
                     and mt5.who==mt5.cfg.demo and number(stop_cap,True) and stop_pct>0)
    if not stop_cap_ok and not demo_advisory: blockers.append('Current stop distance exceeds model cap.')
    if not audit['spread_pass']:
        blockers.append(f'Spread limit exceeded. (actual {spread:.6g}, maximum {cap:.6g})' if target_fn and cap is not None else 'Spread limit exceeded or unavailable.')
    if not audit['rr_pass']: blockers.append(f'Current reward/risk below {minimum_rr:g}R.' + (f' (available {rr:.5g}R)' if rr is not None else ''))
    if not free_ok: blockers.append('Broker free margin unavailable.')
    if calc_error: blockers.append(calc_error)
    if minrisk is not None and not minrisk_ok: blockers.append(f'Minimum {vmin:g} lot risk ${minrisk:.3f} exceeds ${risk_cap:.2f} budget (including reserve).')
    if minmargin is not None and free_ok and not margin_ok: blockers.append('Insufficient broker free margin.' if demo_order else 'Minimum lot margin exceeds available or virtual capital.')
    audit['blockers']=blockers
    require(not blockers,blockers[0] if blockers else '')
    require(minrisk_ok and margin_ok,'Broker minimum-lot risk or margin calculation unavailable.')
    if demo_order:
        # Always minimum size on DEMO. Never expand lots to consume free margin.
        vol,loss,margin=vmin,minloss,minmargin
    else:
        v0,vs=Decimal(str(vmin)),Decimal(str(step)); n=int((Decimal(str(vmax))-v0)//vs); lo,hi=0,n
        while lo<hi:
            k=(lo+hi+1)//2; v=float(v0+vs*k); loss,margin=calc(v)
            if loss+reserve<=risk_cap+1e-10 and margin<=min(c['virtual_capital_usd'],free): lo=k
            else: hi=k-1
        vol=float(v0+vs*lo); loss,margin=calc(vol)
        require(loss+reserve<=risk_cap+1e-10 and margin<=min(c['virtual_capital_usd'],free),'Final risk/margin validation failed.')
    reward_cash=mt5.order_calc_profit(typ,symbol,vol,entry,tp)
    audit['estimated_net_rr']=(reward_cash-reserve)/(loss+reserve) if number(reward_cash) else None
    return dict(id=signal_id(c,symbol,m),symbol=symbol,model=m['model'],name=m.get('name',m['model']),d=d,signal_t=m['signal_t'],entry=entry,sl=sl,tp=tp,volume=vol,price_risk=loss,cost_reserve=reserve,planned_risk=loss+reserve,margin=margin,rr=rr,raw_time=raw,reference=ref,execution_policy=policy(c),run_profile=profile_info(c)['name'],**context)


def research_finish(rec,status,now,reason,px=None):
    rec.update(outcome=status,closed_at=now,close_reason=reason)
    if px is not None:
        rec.update(exit=px,result_r=rec['d']*(px-rec['entry'])/rec['risk_distance'])


def research_update(ledger,mt5,state,now,source):
    # Separate from the cash-risk ledger. No retroactive fills or guessed candle paths.
    for rec in ledger['research'].values():
        if rec['outcome']!='OPEN': continue
        if rec['source']!=source or now<rec['last_seen'] or now-rec['last_seen']>MAX_GAP:
            research_finish(rec,'UNCERTAIN',now,'Data source changed or quote observation gap exceeded 30s.'); continue
        if now-rec['opened_at']>=RESEARCH_MAX_SECONDS:
            research_finish(rec,'TIMEOUT',now,'24h research horizon reached; no inferred outcome.'); continue
        r=(state.get('symbols') or {}).get(rec['symbol']) or {}
        if not fresh_row(r): continue
        try: bid,ask,raw=quote_now(mt5,rec['symbol'],r)
        except Blocked: continue
        if raw<rec['last_tick'] or raw-rec['last_tick']>MAX_GAP:
            research_finish(rec,'UNCERTAIN',now,'Broker quote clock regressed or jumped more than 30s.'); continue
        # A repeated cached tick is not a new observation of market movement.
        if raw==rec['last_tick'] and bid==rec['last_bid'] and ask==rec['last_ask']: continue
        rec.update(last_tick=raw,last_seen=now,last_bid=bid,last_ask=ask)
        px=bid if rec['d']==1 else ask
        rr=rec['d']*(px-rec['entry'])/rec['risk_distance']
        rec['mfe_r']=max(rec['mfe_r'],rr); rec['mae_r']=min(rec['mae_r'],rr)
        if rec['d']*(px-rec['sl'])<=0: research_finish(rec,'SL',now,'Sampled executable exit crossed SL.',px)
        elif rec['d']*(px-rec['tp'])>=0: research_finish(rec,'TP',now,'Sampled executable exit crossed TP.',rec['tp'])


def research_record(ledger,row,m,now,source):
    key=row['id']; records=ledger['research']; seen=ledger['research_seen']; a=row.get('diagnostics') or {}
    if row['status']=='SHADOW OPEN':
        if key in records:
            records[key]['later_shadow_open']=True
            if records[key]['outcome']=='OPEN': research_finish(records[key],'LATER_ACCEPTED',now,'Actual shadow simulation subsequently accepted this signal.')
        return
    if key in seen or row['status']!='WAIT' or row['reason']=='Signal already recorded or skipped.': return
    if key in ledger['consumed'] or (ledger.get('position') or {}).get('id')==key: return
    if sum(x['outcome']=='OPEN' for x in records.values())>=RESEARCH_MAX_OPEN: return
    if not a.get('quote_synchronized') or not a.get('stop_valid') or not a.get('broker_direction_allowed'): return
    if not all(number(a.get(k),True) for k in ('entry','sl','tp','broker_bid','broker_ask','broker_raw_time')): return
    if not number(a.get('signal_age_seconds')) or not 0<=a['signal_age_seconds']<=180: return
    d=m['d']; entry=a['entry']; risk=d*(entry-a['sl']); side=a['broker_bid'] if d==1 else a['broker_ask']
    if risk<=0 or d*(a['tp']-entry)<=0 or d*(side-a['sl'])<=0 or d*(a['tp']-side)<=0: return
    start_r=d*(side-entry)/risk
    records[key]=dict(id=key,symbol=row['symbol'],model=row['model'],name=row['name'],d=d,context_type=row.get('context_type'),
        entry=entry,sl=a['sl'],tp=a['tp'],risk_distance=risk,initial_blocker=row['reason'],blockers=a.get('blockers',[]),
        source=source,opened_at=now,last_seen=now,last_tick=a['broker_raw_time'],last_bid=a['broker_bid'],last_ask=a['broker_ask'],
        outcome='OPEN',mfe_r=max(0,start_r),mae_r=min(0,start_r),policy=a.get('policy',EXECUTION_POLICY),run_profile=a.get('run_profile','standard'),later_shadow_open=False)
    seen.append(key)
    finished=sorted((k for k,v in records.items() if v['outcome']!='OPEN'),key=lambda k:records[k]['closed_at'])
    for k in finished[:-300]: del records[k]


def research_summary(ledger):
    records=list(ledger.get('research',{}).values())
    result={k:0 for k in ('OPEN','TP','SL','UNCERTAIN','TIMEOUT','LATER_ACCEPTED')}
    for r in records:
        if r.get('later_shadow_open'): result['LATER_ACCEPTED']+=1
        elif r.get('outcome') in result: result[r['outcome']]+=1
    result['scope']='Retained forward-only hypothetical records; excludes signals later accepted from TP/SL counts; no cash PnL.'
    return result

def new_ledger(c):
    profile={k:c[k] for k in ('virtual_capital_usd','risk_percent','max_positions','daily_loss_limit','cost_reserve_usd')}
    if is_test(c): profile.update(run_profile=TEST_PROFILE,spread_cap_r=TEST_SPREAD_R)
    return dict(version=1,account=[c['demo_login'],c['demo_server']],profile=profile,position=None,closed=[],consumed=[],halt='',last_poll=None,source=None,events=[],last_decisions={},setup_history=[],setup_current={},research={},research_seen=[])


def load_ledger(path,c):
    if not path.exists(): return new_ledger(c)
    a=json.loads(path.read_text(encoding='utf-8')); expected=new_ledger(c)
    require(a.get('version')==1 and a.get('account')==expected['account'] and a.get('profile')==expected['profile'],'Ledger account/profile differs; archive it before beginning a new shadow experiment.')
    require(isinstance(a.get('closed'),list) and isinstance(a.get('consumed'),list) and isinstance(a.get('halt'),str),'Invalid shadow ledger; preserve it for review.')
    a.setdefault('events',[]); a.setdefault('last_decisions',{})
    a.setdefault('setup_history',[]); a.setdefault('setup_current',{})
    a.setdefault('research',{}); a.setdefault('research_seen',[])
    require(isinstance(a['research'],dict) and isinstance(a['research_seen'],list),'Invalid research ledger.')
    for rec in a['research'].values():
        if rec['outcome']=='OPEN': research_finish(rec,'UNCERTAIN',time.time(),'Monitor restarted; intervening path unobserved.')
    require(isinstance(a['setup_history'],list) and isinstance(a['setup_current'],dict),'Invalid setup observation history.')
    require(isinstance(a['events'],list) and isinstance(a['last_decisions'],dict),'Invalid decision history.')
    if a.get('position') is not None:
        a['halt']='Restart occurred with a virtual position open. Unobserved SL/TP path is uncertain; preserve ledger for review.'
    return a


def daily_losses(ledger,now):
    return sum(x.get('day')==day(now) and x.get('net_pnl',0)<0 for x in ledger['closed'])


def observe_setups(ledger,state,rows,now,source):
    """Observe supported models at >=80% independently of the READY execution gate.
    This is a record of snapshots, not a reconstructed historical signal stream.
    No quote retrieval, risk calculation or execution is performed here.
    """
    previous=ledger.get('setup_current',{}); history=ledger.get('setup_history',[])
    current={}
    decisions={r['id']:r for r in rows}
    prior_ready_ids={r.get('id') for r in ledger.get('events',[]) if r.get('scanner_stage','READY')=='READY'}
    for symbol,row in sorted((state.get('symbols') or {}).items()):
        for m in (row.get('summary') or {}).get('models',[]):
            model=m.get('model'); total=MODELS.get(model); checks=m.get('checks')
            if total is None or not isinstance(checks,list) or len(checks)*5<total*4: continue
            stage=str(m.get('stage','UNKNOWN')); key=str(m.get('key','')); d=m.get('d')
            sig=m.get('signal_t'); raw=(row.get('quote') or {}).get('raw_time')
            age=raw-sig if number(raw,True) and number(sig,True) and raw>=sig else None
            # Group by structural setup (forming may not have a signal_t yet).
            ident=hashlib.sha256(json.dumps([source,symbol,model,key,d],separators=(',',':')).encode()).hexdigest()
            # READY decision IDs use the same fields as the existing execution gate.
            execution_id=hashlib.sha256(json.dumps([ledger['account'][0],ledger['account'][1],symbol,model,m.get('key'),d,sig],separators=(',',':')).encode()).hexdigest()
            decision=decisions.get(execution_id)
            old=previous.get(ident) or {}
            # If the same setup reappears after leaving the snapshot, recover its most recent observation.
            if not old:
                old=next((h for h in reversed(history) if h.get('observation_id')==ident),{})
            reason=str(m.get('reason',''))
            result=decision['status'] if decision is not None else 'NOT EVALUATED'
            result_reason=decision['reason'] if decision is not None else ('No matching evaluation decision in this observation.' if evaluation_stage(row,m) else 'Scanner status '+stage+' is not eligible for shadow evaluation.')
            fresh=fresh_row(row)
            seen_ready=bool(old.get('ready_observed')) or stage=='READY' or execution_id in prior_ready_ids
            obs=dict(observation_id=ident,symbol=symbol,model=model,name=m.get('name',model),d=d,
                scanner_stage=stage,checks_completed=len(checks),checks_total=total,scanner_reason=reason,
                feed_fresh=fresh,signal_t=sig if number(sig,True) else None,
                signal_age_seconds=round(age,1) if age is not None else None,
                entry=m.get('entry'),sl=m.get('sl'),tp=m.get('tp'),decision=result,decision_reason=result_reason,
                diagnostics=decision.get('diagnostics') if decision is not None else None,
                first_observed_ist=old.get('first_observed_ist') or stamp(now),ready_observed=seen_ready,observed_ist=stamp(now),**{k:v for k,v in context_details(row,m).items() if k not in ('scanner_stage','scanner_reason')})
            fields=('scanner_stage','checks_completed','scanner_reason','feed_fresh','signal_t','decision','decision_reason','ready_observed','context_type','context_note','context_warnings')
            if any(old.get(k)!=obs[k] for k in fields): history.append(obs.copy())
            current[ident]=obs
    ledger['setup_current']=current; ledger['setup_history']=history[-500:]


def poll(mt5,c,ledger,state,reread,now,retry_snapshot=None):
    # Work on a copy. Only commit observations after source is reverified.
    copy=json.loads(json.dumps(ledger)); rows=[]; source=fresh_state(state,c,now)
    expected=(c['demo_login'],c['demo_server'],0)
    a,t=same_demo(mt5,expected); tid=terminal_identity(t)
    require(getattr(a,'currency',None)=='USD','This risk profile requires a USD demo account.')
    require(state['connection'].get('terminal_path','')==getattr(t,'path','') or not state['connection'].get('terminal_path'),'Aurora and shadow terminal paths differ.')
    positions,orders=mt5.positions_total(),mt5.orders_total()
    require(type(positions) is int and positions>=0 and type(orders) is int and orders>=0,'Cannot verify real demo position/order counts.')
    if copy['position'] and (copy['source']!=source or copy['last_poll'] is None or now-copy['last_poll']>MAX_GAP or now<copy['last_poll']):
        copy['halt']='Data source changed or observation gap exceeded 30 seconds with a virtual position open. Outcome uncertain; review ledger.'
    copy['source']=source
    copy.setdefault('research',{}); copy.setdefault('research_seen',[])
    research_update(copy,mt5,state,now,source)
    if copy['position'] and not copy['halt']:
        p=copy['position']; r=(state.get('symbols') or {}).get(p['symbol']) or {}
        if not fresh_row(r):
            copy['halt']='Virtual position feed is no longer fresh. Unobserved stop/target outcome uncertain; review ledger.'
        else:
            bid,ask,raw=quote_now(mt5,p['symbol'],r); px=bid if p['d']==1 else ask
            require(raw>=p['last_tick'],'Virtual position tick clock went backward.')
            if raw-p['last_tick']>MAX_GAP:
                copy['halt']='Quote gap exceeded 30 seconds while a virtual position was open. Outcome uncertain; review ledger.'
            else:
                p['last_tick']=raw
                stopped=p['d']*(px-p['sl'])<=0; targeted=p['d']*(px-p['tp'])>=0
                if stopped or targeted:
                    # Observed worse stop price; conservative target at planned price.
                    exit_price=px if stopped else p['tp']
                    typ=mt5.ORDER_TYPE_BUY if p['d']==1 else mt5.ORDER_TYPE_SELL
                    pnl=mt5.order_calc_profit(typ,p['symbol'],p['volume'],p['entry'],exit_price)
                    require(number(pnl),'Virtual exit calculation unavailable.')
                    copy['closed'].append({**p,'exit':exit_price,'closed_at':now,'day':day(now),'outcome':'SL' if stopped else 'TP','net_pnl':pnl-p['cost_reserve']})
                    copy['position']=None
    # No new position in the same poll as a close; avoid overlapping hypothetical fills.
    occupied=ledger['position'] is not None or copy['position'] is not None
    consumed=set(copy['consumed'])
    refreshed=None; refresh_attempted=False
    for symbol,r,m in candidate_rows(state):
        audit={}
        try:
            try: proposed=ticket(mt5,c,symbol,r,m,audit)
            except Blocked as first:
                # At most one newer scanner snapshot per poll, and only for transient feed/quote mismatches.
                if str(first) not in ('Feed/analysis stale; wait for live synchronized data.','Broker quote and Aurora snapshot are not synchronized.'):
                    raise
                if not refresh_attempted:
                    refresh_attempted=True
                    try:
                        candidate=(retry_snapshot or reread)()
                        if fresh_state(candidate,c,time.time())==source and candidate['server_time']>state['server_time']: refreshed=candidate
                    except Exception: refreshed=None
                audit['sync_retry']='No newer verified scanner snapshot' if refreshed is None else 'No matching fresh candidate'
                if refreshed is None: raise
                newer=(refreshed.get('symbols') or {}).get(symbol) or {}
                match=next((x for x in (newer.get('summary') or {}).get('models',[]) if evaluation_stage(newer,x) and all(x.get(k)==m.get(k) for k in ('model','key','d','signal_t'))),None)
                if match is None or not fresh_row(newer): raise
                audit={}; r,m=newer,match
                try: proposed=ticket(mt5,c,symbol,r,m,audit)
                finally: audit['sync_retry']='Rechecked same signal against newer verified scanner snapshot'

            key=proposed['id']; row={**proposed,'status':'Eligible shadow ticket','reason':'Hypothetical; no order sent.'}
            if key in consumed: row.update(status='WAIT',reason='Signal already recorded or skipped.')
            elif copy['halt']: row.update(status='WAIT',reason=copy['halt'])
            elif positions or orders: row.update(status='WAIT',reason='Existing broker position or pending order; shadow entry blocked.')
            elif daily_losses(copy,now)>=c['daily_loss_limit']: row.update(status='WAIT',reason='Daily virtual loss limit reached (IST).')
            elif occupied:
                row.update(status='WAIT',reason='One-position limit; signal skipped, not queued.'); consumed.add(key)
            else:
                copy['position']={**proposed,'opened_at':now,'last_tick':proposed['raw_time']}; occupied=True; consumed.add(key)
                row.update(status='SHADOW OPEN',reason='Simulated position only. No broker order.')
            row['diagnostics']=audit
            rows.append(row)
        except Blocked as e:
            audit.setdefault('blockers',[str(e)])
            rows.append(dict(diagnostics=audit,entry=audit.get('entry',m.get('entry')),sl=audit.get('sl',m.get('sl')),tp=audit.get('tp',m.get('tp')),id=hashlib.sha256(json.dumps([c['demo_login'],c['demo_server'],symbol,m.get('model'),m.get('key'),m.get('d'),m.get('signal_t')],separators=(',',':')).encode()).hexdigest(),symbol=symbol,model=m.get('model'),name=m.get('name',m.get('model')),d=m.get('d'),status='WAIT',reason=str(e),**context_details(r,m)))
        # Research is independent of position/lot/daily limits. It cannot create a shadow position.
        research_record(copy,rows[-1],m,now,source)
    current={}
    for row in rows:
        sig=row['id']; decision=[row['status'],row['reason']]
        current[sig]=decision
        if copy['last_decisions'].get(sig)!=decision:
            copy['events'].append({'observed_ist':stamp(now),**row})
    copy['events']=copy['events'][-500:]; copy['last_decisions']=current
    copy['consumed']=sorted(consumed); copy['last_poll']=now
    observe_setups(copy,state,rows,now,source)
    latest=reread(); require(fresh_state(latest,c,time.time())==source,'Scanner source changed during shadow evaluation.')
    same_demo(mt5,expected,tid)
    return copy,rows


def market_diagnostics(state):
    return [{'symbol':symbol,**feed_details(row),'shadow_fresh':fresh_row(row)} for symbol,row in sorted((state.get('symbols') or {}).items())]


def render(path,c,ledger,rows,status,now,feeds=None):
    esc=lambda x:html.escape(str(x))
    money=lambda x:f'${x:.3f}' if number(x) else '-'
    def table(rs,keys):
        def cell(k,r):
            v=k[1](r); cls='accent' if k[0]=='Side' and v=='LONG' else 'short' if k[0]=='Side' and v=='SHORT' else 'warn' if k[0]=='Status' and v in ('WAIT','UNCERTAIN','EXPIRED','REVIEW','INVALIDATED') else ''
            return '<td class="'+cls+'">'+esc(v)+'</td>'
        return '<div class="table-wrap"><table><thead><tr>'+''.join('<th>'+esc(k[0])+'</th>' for k in keys)+'</tr></thead><tbody>'+(''.join('<tr>'+''.join(cell(k,r) for k in keys)+'</tr>' for r in rs) or '<tr><td colspan="'+str(len(keys))+'">None yet</td></tr>')+'</tbody></table></div>'
    columns=[('Market',lambda r:r.get('symbol','-')),('Model',lambda r:r.get('name','-')),('Side',lambda r:'LONG' if r.get('d')==1 else 'SHORT' if r.get('d')==-1 else '-'),('Status',lambda r:r.get('status','-')),('Scanner',lambda r:r.get('scanner_stage','-')),('Context',lambda r:r.get('context_type','-')+' | '+r.get('context_note','')+(' | '+ '; '.join(r.get('context_warnings') or []) if r.get('context_warnings') else '')),('Entry / SL / TP',lambda r:' / '.join(str(r.get(k,'-')) for k in ('entry','sl','tp'))),('Lot',lambda r:r.get('volume','-')),('Risk',lambda r:money(r.get('planned_risk'))),('Reason',lambda r:r.get('reason','-'))]
    p=ledger.get('position'); closed=ledger['closed']; losses=daily_losses(ledger,now)
    doc='''<!doctype html><html><head><meta charset="utf-8"><meta http-equiv="refresh" content="4"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Aurora Shadow Execution</title><style>body{font:15px system-ui;background:#0b1220;color:#dfe8f7;margin:32px}h1,h2{letter-spacing:-.025em}h1{font-size:29px}h2{font-size:19px;margin-top:32px}p{max-width:1050px;color:#a9b9cf;line-height:1.55}.accent{color:#5de0b6;font-weight:700}.short{color:#ff7481;font-weight:700}.warn{color:#ffc76a;font-weight:700}.metrics{display:flex;gap:12px;flex-wrap:wrap}.metric{background:#142033;border:1px solid #263750;border-radius:10px;padding:14px 20px;min-width:130px}.metric b{display:block;font-size:22px;margin-top:5px}table{border-collapse:collapse;width:100%;background:#111c2d;overflow-wrap:anywhere}th,td{text-align:left;padding:10px;border-bottom:1px solid #263750}th{color:#a9b9cf;font-size:12px;text-transform:uppercase}small{color:#a9b9cf}a{color:#5de0b6}table{min-width:780px}.table-wrap{overflow-x:auto;margin-bottom:8px}</style></head><body>'''
    doc+=f'<h1>Aurora 4.0.5 / Shadow Execution</h1><p class="accent">SIMULATION ONLY &middot; No broker orders &middot; Elefin demo ending {esc(str(c["demo_login"])[-4:])}</p><p>Last observation: {esc(stamp(now))}. If this timestamp stops advancing, the monitor is not running.</p><p class="warn">{esc(status)} {esc(ledger.get("halt",""))}</p><div class="metrics">'
    if is_test(c): doc+='<p class="warn" style="flex-basis:100%;border:1px solid #ffc76a;padding:12px;border-radius:10px">DEMO PIPELINE TEST MODE ONLY — 10% planned risk; spread up to 50% of original SL distance. Not a live-account risk profile. Separate simulation ledger.</p>'
    else: doc+='<p style="flex-basis:100%">Standard research profile — saved risk settings.</p>'
    for label,value in [('Virtual capital',money(c['virtual_capital_usd'])),('Risk per trade',f'{c["risk_percent"]:g}%'),('Planned cash risk',money(budget(c))),('Virtual positions',f'{int(p is not None)} / 1'),('Losses today IST',f'{losses} / {c["daily_loss_limit"]}'),('Observed net PnL',money(sum(r['net_pnl'] for r in closed)))]: doc+=f'<div class="metric">{esc(label)}<b>{esc(value)}</b></div>'
    doc+='</div><h2>Open virtual position</h2>'+table([{**p,'status':'UNCERTAIN' if ledger['halt'] else 'SHADOW OPEN','reason':'Quote-observed simulation'}] if p else [],columns)
    doc+='<h2>Current eligible signal decisions</h2><p>Higher timeframes classify context; they do not veto complete fresh setups. READY, direction-only REVIEW or spread-only REVIEW can be evaluated. Cash risk, freshness and structural guards remain; spread and drift use the new research policy.</p>'+table(rows,columns)+'<h2>Virtual closed positions (last 30)</h2>'+table(list(reversed(closed[-30:])),[('Market',lambda r:r['symbol']),('Model',lambda r:r['name']),('Side',lambda r:'LONG' if r['d']==1 else 'SHORT'),('Closed IST',lambda r:stamp(r['closed_at'])),('Exit',lambda r:r['exit']),('Result',lambda r:r['outcome']),('Context',lambda r:r.get('context_type','Prior policy')),('Estimated net PnL',lambda r:money(r['net_pnl']))])
    observation_columns=[('Market',lambda r:r['symbol']),('Model',lambda r:r['name']),('Side',lambda r:'LONG' if r['d']==1 else 'SHORT' if r['d']==-1 else '-'),('Status',lambda r:r['scanner_stage']),('Checks',lambda r:f"{r['checks_completed']}/{r['checks_total']}"),('Context',lambda r:r.get('context_type','-')+' | '+r.get('context_note','')),('Signal age (s)',lambda r:r['signal_age_seconds'] if r['signal_age_seconds'] is not None else '-'),('Feed',lambda r:'Fresh' if r['feed_fresh'] else 'Not fresh'),('First audit IST',lambda r:r['first_observed_ist']),('READY observed?',lambda r:'Yes' if r['ready_observed'] else 'Not recorded'),('Scanner reason',lambda r:r['scanner_reason']),('Shadow decision',lambda r:r['decision']+' - '+r['decision_reason'])]
    doc+='<h2>Observed setups (80%+)</h2><p>Observation log. Complete, fresh READY, direction-only REVIEW or spread-only REVIEW setups may be evaluated. EXPIRED, INVALIDATED and other REVIEW reasons remain blocked. Signal age uses the broker quote clock. READY observed refers to the scanner label, not the shadow evaluation gate.</p>'+table(list(ledger.get('setup_current',{}).values()),observation_columns)
    doc+='<h2>Recent setup transitions (last 30)</h2>'+table(list(reversed(ledger.get('setup_history',[])[-30:])),[('Observed IST',lambda r:r['observed_ist'])]+observation_columns)
    def val(x): return (f'{x:.8f}'.rstrip('0').rstrip('.') or '0') if number(x) else '—' if x is None else str(x)
    def field(r,k): return val((r.get('diagnostics') or {}).get(k))
    measures=[('Market',lambda r:r.get('symbol','-')),('Observed IST',lambda r:r.get('observed_ist','Current')),('Bid / Ask',lambda r:field(r,'broker_bid')+' / '+field(r,'broker_ask')),('Spread / limit',lambda r:field(r,'spread')+' / '+field(r,'spread_limit')),('Old ATR cap',lambda r:field(r,'legacy_spread_limit')),('Drift (R)',lambda r:field(r,'entry_drift_r')),('Remaining gross R:R',lambda r:field(r,'remaining_rr')),('Est. net R:R',lambda r:field(r,'estimated_net_rr')),('Min lot / risk incl. reserve',lambda r:field(r,'min_lot')+' / $'+field(r,'min_lot_total_risk')),('Quote / analysis age (s)',lambda r:field(r,'quote_age_observed')+' / '+field(r,'analysis_age')),('Broker vs scanner quote delta (s)',lambda r:field(r,'quote_delta_seconds')),('Other blockers',lambda r:'; '.join((r.get('diagnostics') or {}).get('blockers') or []) or r.get('reason','-')),('Retry',lambda r:field(r,'sync_retry'))]
    doc+='<h2>Execution measurements</h2><p>Current executable-side quote, '+('test spread cap (50% of original SL distance)' if is_test(c) else 'adaptive spread limit')+', signed drift (positive = worse), remaining gross R:R and minimum-lot cost. Missing values mean the earlier gate prevented measurement. Original stop and target remain fixed; 1.8R and the cash-risk limit still apply.</p>'+table(rows if rows else list(reversed(ledger.get('events',[])[-15:])),measures)
    doc+='<h2>Feed health by market</h2><p>Only scanner LIVE rows with quote and analysis age at most 15 seconds are eligible. A mismatch can be retried once with a newer verified scanner snapshot; no stale override.</p>'+table(feeds or [],[('Market',lambda r:r['symbol']),('Feed',lambda r:r.get('feed_state','-')),('Shadow fresh?',lambda r:'Yes' if r['shadow_fresh'] else 'No'),('Quote age (s)',lambda r:val(r['quote_age_observed'])),('Analysis age (s)',lambda r:val(r['analysis_age'])),('M1 lag (s)',lambda r:val(r['bar_lag_seconds'])),('Clock offset (s)',lambda r:val(r['scanner_clock_delta'])),('Details',lambda r:'; '.join(r['freshness_issues']) or r['feed_status'])])
    summary=research_summary(ledger)
    doc+='<h2>Rejected setup research — not shadow trades</h2><p>Forward-only, first synchronized hypothetical executable entry with valid stop/target and direction. No lot size, no money PnL, no broker orders. Gaps, restart or source loss can make outcomes uncertain. Later accepted signals are tracked separately. Max 24 hours per observation.</p><p>'+esc(' | '.join(k+': '+str(summary[k]) for k in ('OPEN','TP','SL','UNCERTAIN','TIMEOUT','LATER_ACCEPTED')) )+'</p>'+table(sorted(ledger.get('research',{}).values(),key=lambda r:r['opened_at'],reverse=True)[:50],[('Market',lambda r:r['symbol']),('Side',lambda r:'LONG' if r['d']==1 else 'SHORT'),('First observed IST',lambda r:stamp(r['opened_at'])),('Initial blocker',lambda r:r['initial_blocker']),('Entry / SL / TP',lambda r:' / '.join(val(r[k]) for k in ('entry','sl','tp'))),('Outcome',lambda r:r['outcome']+(' / later accepted' if r.get('later_shadow_open') else '')),('Result R',lambda r:val(r.get('result_r'))),('MFE / MAE (R)',lambda r:val(r['mfe_r'])+' / '+val(r['mae_r'])),('Note',lambda r:r.get('close_reason','Monitoring sampled quotes'))])
    doc+='<h2>Recent eligible decisions (last 30)</h2>'+table(list(reversed(ledger.get('events',[])[-30:])),[('Observed IST',lambda r:r.get('observed_ist','-'))]+columns)
    doc+='<p>Research only. Uses sampled executable-side quotes, not actual broker fills. Stops can be missed between observations. Fee reserve is an assumption, not verified commission; slippage and gaps can exceed planned risk. News, pending entries, actual broker fills and journal import are not implemented. Personal five-star and volume continuation READY or explicit direction-only / spread-only REVIEW candidates, plus fully confirmed institutional reversal candidates, are evaluated. Context labels are for research and do not alter SL, TP or holding rules. Other strategies and attention alerts remain analysis only.</p></body></html>'
    atomic(path,doc)


def main():
    require(sys.argv[1:] in ([],['--demo-test']), 'Usage: aurora_shadow.py [--demo-test]')
    import MetaTrader5 as mt5
    c=select_profile(cfg_load(ROOT/'shadow_config.json'),sys.argv[1:]==['--demo-test']); local=json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))
    shared=ROOT/'shadow_research'; shared.mkdir(exist_ok=True)
    folder=ROOT/('shadow_research_test' if is_test(c) else 'shadow_research'); folder.mkdir(exist_ok=True)
    # Exclusive process lock, automatically released on exit or crash (Windows).
    import msvcrt
    lock=open(shared/'monitor.lock','a+b'); lock.seek(0); lock.write(b'0'); lock.flush(); lock.seek(0)
    try: msvcrt.locking(lock.fileno(),msvcrt.LK_NBLCK,1)
    except OSError: print('Another shadow monitor is already running.'); return 1
    other=ROOT/('shadow_research' if is_test(c) else 'shadow_research_test')/'SHADOW_LEDGER.json'
    assert_other_profile_idle(other)
    ledger_path=folder/'SHADOW_LEDGER.json'; page=folder/'SHADOW_DASHBOARD.html'; report=folder/'SHADOW_STATUS.json'
    ledger=load_ledger(ledger_path,c)
    ledger['setup_current']={}  # Until the first newly verified scanner snapshot.
    atomic(ledger_path,json.dumps(ledger,indent=2,allow_nan=False))
    render(page,c,ledger,[],'Waiting for verified demo feed.',time.time())
    webbrowser.open(page.as_uri()); print('SHADOW ONLY. '+('DEMO PIPELINE TEST MODE: 10% risk, 50% spread cap. ' if is_test(c) else 'Standard risk profile. ')+'Keep MT5 and Aurora running. Ctrl+C stops this monitor. No broker orders.',flush=True)
    init=False
    try:
        while True:
            now=time.time(); rows=[]; s=None
            try:
                s=read_scanner(); fresh_state(s,c,now)
                if not init:
                    path=local.get('terminal_path',''); init=bool(mt5.initialize(path,timeout=10000) if path else mt5.initialize(timeout=10000))
                    require(init,'MT5 connection unavailable.')
                ledger,rows=poll(mt5,c,ledger,s,read_scanner,time.time())
                status=f'Monitoring {sum(fresh_row(r) for r in (s.get("symbols") or {}).values())}/{len(s.get("symbols") or {})} fresh markets; {len(rows)} evaluated candidates (READY or eligible REVIEW); {len(ledger.get("setup_current",{}))} observed 80%+ setups. No real order sent.' if not ledger['halt'] else 'WAIT / research paused.'
            except Exception as e:
                if ledger['position'] is not None: ledger['halt']='Feed/evaluation interrupted with a virtual position open. Outcome uncertain; review ledger.'
                ledger['setup_current']={}
                for rec in ledger['research'].values():
                    if rec['outcome']=='OPEN': research_finish(rec,'UNCERTAIN',now,'Verified demo feed interrupted.')
                status='WAIT: '+(str(e) if isinstance(e,Blocked) else type(e).__name__+'; verify MT5 and Aurora connection.')
                if init: mt5.shutdown(); init=False
            atomic(ledger_path,json.dumps(ledger,indent=2,allow_nan=False))
            atomic(report,json.dumps({'asof_ist':stamp(time.time()),'status':status,'halt':ledger['halt'],'position':ledger['position'],'closed':ledger['closed'][-30:],'daily_losses':daily_losses(ledger,time.time()),'decisions':rows,'recent_decision_history':ledger['events'][-100:],'shadow_version':'4.0.5','context_policy':CONTEXT_POLICY,'execution_policy':policy(c),'run_profile':profile_info(c),'market_feed_diagnostics':market_diagnostics(s) if isinstance(s,dict) else [],'rejected_research_summary':research_summary(ledger),'rejected_research':list(ledger['research'].values()),'observed_setups':list(ledger.get('setup_current',{}).values()),'recent_setup_history':ledger.get('setup_history',[])[-100:]},indent=2,allow_nan=False))
            render(page,c,ledger,rows,status,time.time(),market_diagnostics(s) if isinstance(s,dict) else []); print(stamp(time.time()),status,flush=True)
            time.sleep(c['poll_seconds'])
    except KeyboardInterrupt:
        print('Shadow monitor stopped. No broker orders.')
    finally:
        if init: mt5.shutdown()
        lock.close()
    return 0

if __name__=='__main__':
    try: sys.exit(main())
    except Exception as e:
        print('Shadow monitor could not start:',str(e) if isinstance(e,Blocked) else type(e).__name__,'\nCheck files, Python and MT5. No broker order was sent.'); sys.exit(1)
