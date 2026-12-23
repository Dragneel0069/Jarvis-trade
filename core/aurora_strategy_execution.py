"""Aurora 4.2.0: supervised, strategy-sourced Elefin DEMO execution only.
One explicitly confirmed order per invocation; never a live-account executor.
Requires the unchanged Shadow 4.0.5 and supervised execution 4.1.0 modules.
"""
import json
import hashlib
import math
import secrets
import sys
import time
from datetime import datetime, timezone
from pathlib import Path
import aurora_demo_execution as broker
import aurora_shadow as shadow
from institutional_engine import RULES as INSTITUTIONAL_RULES
from aurora_shadow_feed import Blocked, require, read_scanner, same_demo, terminal_identity

VERSION='4.2.0'
ROOT=Path(__file__).resolve().parent
CONFIRM=45
POLICY='supervised-demo-strategy-v1'


def profile(root):
    expected,path=broker.config(root)
    c=shadow.select_profile(shadow.cfg_load(root/'shadow_config.json'),True)
    # Fixed testing envelope, not the editable standard risk configuration.
    c.update(virtual_capital_usd=100,risk_percent=10.,cost_reserve_usd=.05,max_positions=1,daily_loss_limit=3)
    require((c['demo_login'],c['demo_server'],0)==expected,'Demo configuration changed.')
    return expected,path,c


def candidate_key(c,symbol,m):
    require(isinstance(m.get('key'),str) and m['key'] and broker.num(m.get('signal_t'),True), 'Missing signal identity.')
    return shadow.signal_id(c,symbol,m)


def setup_key(expected,symbol,model,key,d):
    # A BOS/setup identity is stable across FORMING -> confirmation; the
    # normal signal_id includes signal_t, which is not yet known when forming.
    return 'setup:'+hashlib.sha256(json.dumps([expected[0],expected[1],symbol,model,key,d],separators=(',',':')).encode()).hexdigest()


def institutional_markers(expected,symbol,model,metadata):
    if model not in INSTITUTIONAL_RULES:return set()
    return {'institutional:'+hashlib.sha256(json.dumps([expected[0],expected[1],symbol,k],separators=(',',':')).encode()).hexdigest() for k in [metadata.get('launch_id'),*(metadata.get('poi_ids') or [])] if isinstance(k,str) and k}


def remember_setup(consumed,expected,plan):
    consumed.update(institutional_markers(expected,plan.get('symbol'),plan.get('model'),plan))
    if all(k in plan for k in ('symbol','model','signal_key','d')):
        marker=setup_key(expected,plan['symbol'],plan['model'],plan['signal_key'],plan['d'])
        consumed.add(marker)
        if plan.get('entry_kind') in ('user-initiated-early','user-initiated-confirmed'): consumed.add('early:'+marker)


def candidates(state,c,consumed):
    out=[]
    for sym,row,m in shadow.candidate_rows(state):
        if not isinstance(m.get('checks'),list) or len(m['checks'])!=shadow.MODELS[m['model']]: continue
        try: key=candidate_key(c,sym,m)
        except Blocked: continue
        marker=setup_key((c['demo_login'],c['demo_server']),sym,m['model'],m['key'],m['d'])
        if m['model'] in INSTITUTIONAL_RULES and (marker in consumed or institutional_markers((c['demo_login'],c['demo_server']),sym,m['model'],m)&consumed):continue
        if key not in consumed and 'early:'+marker not in consumed: out.append((sym,key,row,m))
    return out


def prepare(mt5,state,c,expected,tid,sid,symbol,key,tag,magic,prior=None,*,minimum_rr=broker.MIN_RR,auto_target=False):
    a,t,s=broker.guard(mt5,state,expected,tid,sid,trading=True,flat=True)
    matches=[(r,m) for sym,k,r,m in candidates(state,c,set()) if sym==symbol and k==key]
    require(len(matches)==1,'Original fresh strategy signal no longer available. No order sent.')
    row,m=matches[0]
    audit={}
    # Use the same strategy eligibility, freshness, stop-cap, spread and
    # A bound DEMO strategy ticket adapts the target to the quote.
    if auto_target:
        require(getattr(mt5,'jarvis_bound',False) and expected[2]==0 and mt5.cfg.mode=='DEMO',
                'Adaptive targets require DEMO')
    def adaptive_target(entry,stop,side,tick,original):
        target=broker.demo_target(entry,stop,side,tick,original)
        # A manual click authorizes the displayed target, even if the quote improved.
        if prior and prior.get("entry_kind") in ("user-initiated-confirmed","supervised-strategy"):
            return prior["tp"]
        return target
    p=shadow.ticket(mt5,c,symbol,row,m,audit,minimum_rr=minimum_rr,
                    target_fn=adaptive_target if auto_target else None)
    d=p['d']; meta,fill=broker.contract(mt5,symbol,d)
    # Reuse the executable quote already validated by Shadow's ticket.
    # A separate latest snapshot is mandatory before the confirmed send.
    bid,ask,raw=audit['broker_bid'],audit['broker_ask'],p['raw_time']
    require(0<=raw-m['signal_t']<=broker.signal_seconds(mt5),'Signal is no longer fresh.')
    entry=ask if d==1 else bid
    sl,tp=p['sl'],p['tp']; dist=d*(m['entry']-m['sl'])
    require(dist>0,'Invalid original stop distance.')
    volume=meta.volume_min
    reference=entry if prior is None else prior['reference']
    if prior is not None:
        for field,val in dict(signal_id=key,model=m['model'],symbol=symbol,d=d,sl=sl,tp=tp,volume=volume,
                              original_entry=m['entry'],original_sl=m['sl'],original_tp=m['tp'],
                              original_stop_distance=dist,tick_size=meta.trade_tick_size,fill_policy=fill,
                              execution_mode=meta.trade_exemode).items():
            if auto_target and field=='tp': continue  # recomputed from latest bid/ask
            require(prior.get(field)==val,'Signal levels or contract changed. Cancel and prepare a new ticket.')
    # The 5% bound is on movement since the human-approved preview, not
    # relative to the original signal reference. Apply the selected R:R threshold at the executable quote.
    measures=broker.measure(mt5,a,meta,symbol,d,bid,ask,sl,tp,volume,reference,dist,minimum_rr=minimum_rr)
    plan=dict(symbol=symbol,d=d,model=m['model'],name=m.get('name',m['model']),signal_id=key,signal_t=m['signal_t'],
              signal_key=m['key'],original_entry=m['entry'],original_sl=m['sl'],original_tp=m['tp'],
              volume=volume,reference=reference,sl=sl,tp=tp,original_stop_distance=dist,tick_size=meta.trade_tick_size,
              fill_policy=fill,execution_mode=meta.trade_exemode,raw_quote_time=raw,
              spread_cap=.5*dist,shadow_audit=audit,**measures,**shadow.context_details(row,m))
    if m['model'] in INSTITUTIONAL_RULES:
        if m.get('discount_limit') is not None:require(d*(entry-m['discount_limit'])<=0,'Executable price left reversal discount/premium.')
        if m['model']=='ifvg' and m.get('entryMode')=='close':
            require(broker.num(m.get('nearest_liquidity'),True) and d*(m['nearest_liquidity']-entry)>=2*d*(entry-sl)-1e-9,'Aggressive inversion no longer offers 2R to nearest liquidity.')
        fields=('nearest_liquidity','discount_limit','launch_id','poi_ids','tp1','tp2','ocTarget','sweepLevel','stop_buffer','entryMode','smtConfirmed','smtStatus','smtTwin','smtInverse','zone','gatekeeper','context_location','context_zone','liquidity_sweep','stop_anchor','range_sweep_level','target_reference','projection_band','confirmation_level','confirmation_t','confirmation_close','oc_range','engineered_levels')
        metadata={k:m[k] for k in fields if k in m}
        if prior is not None:require(all(prior.get(k)==v for k,v in metadata.items()),'Institutional setup evidence changed. Recheck next cycle.')
        plan.update(metadata)
    req=dict(action=mt5.TRADE_ACTION_DEAL,symbol=symbol,volume=volume,type=mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL,
             sl=sl,tp=tp,deviation=max(0,int(math.floor(.05*dist/meta.point))),magic=magic,comment=tag,
             type_time=mt5.ORDER_TIME_GTC,type_filling=fill)
    if meta.trade_exemode!=2: req['price']=entry
    same_demo(mt5,expected,tid)
    chk=mt5.order_check(req)
    require(chk is not None and getattr(chk,'retcode',None)==0,'Broker order_check failed: '+str(getattr(chk,'retcode',None)))
    same_demo(mt5,expected,tid)
    return plan,req


def protection_history(mt5,record):
    """Entry-order history evidence is separate from actual open position proof."""
    order=(record.get('send_result') or {}).get('order')
    if not isinstance(order,int) or not order: return None
    fn=getattr(mt5,'history_orders_get',None)
    if fn is None: return None
    try: items=fn(ticket=order)
    except Exception: return None
    if not items: return None
    for o in items:
        if getattr(o,'ticket',None)!=order or getattr(o,'symbol',None)!=record['plan']['symbol']: continue
        sl,tp=getattr(o,'sl',None),getattr(o,'tp',None)
        p=record['plan']; ok=broker.num(sl,True) and broker.num(tp,True) and abs(sl-p['sl'])<=p['tick_size']/2 and abs(tp-p['tp'])<=p['tick_size']/2
        return dict(order=order,sl=sl if broker.num(sl) else None,tp=tp if broker.num(tp) else None,matches_requested=ok)
    return None


def reconcile(mt5,record,expected,tid):
    require(record.get('account')==list(expected) and record.get('terminal_id')==list(tid),'Receipt belongs to a different demo account or terminal.')
    result=broker.reconcile(mt5,record,expected,tid)
    result['entry_order_protection']=protection_history(mt5,record)
    same_demo(mt5,expected,tid)
    if result['status']=='OPEN_PROTECTED':
        record['open_protection_evidence']=dict(observed_ist=broker.stamp(),positions=result['positions'])
    result['open_protection_evidence']=record.get('open_protection_evidence')
    # Count losses on first observed verified close day, conservative after a
    # restart. This avoids assuming broker raw tick timestamps are UTC.
    if result['status']=='CLOSED_VERIFIED':
        record.setdefault('close_observed_day_ist',shadow.day(time.time()))
    record['reconciliation']=result
    return result


def receipts(folder):
    return sorted(folder.glob('attempt_*.json'))


def settle_previous(mt5,folder,expected,tid):
    """Do not re-arm an unresolved, rejected or unknown send automatically."""
    consumed=set(); losses=0; unresolved=[]; records=[]
    for path in receipts(folder):
        rec=broker.load(path)
        require(rec.get('account')==list(expected) and rec.get('terminal_id')==list(tid),'Receipt account/terminal mismatch. Review existing demo history.')
        require(rec.get('policy')==POLICY and isinstance(rec.get('plan'),dict),'Unexpected receipt format. Preserve and review it.')
        key=rec['plan']['signal_id']; require(path.name=='attempt_'+key+'.json','Receipt identity mismatch.')
        require(key not in consumed,'Duplicate receipt. Preserve and review it.'); consumed.add(key)
        remember_setup(consumed,expected,rec['plan'])
        result=reconcile(mt5,rec,expected,tid); broker.atomic(path,rec)
        if result['status']!='CLOSED_VERIFIED': unresolved.append(result['status'])
        elif rec.get('close_observed_day_ist')==shadow.day(time.time()) and result['recorded_net_pnl_usd']<0: losses+=1
        records.append(rec)
    return consumed,losses,unresolved,records


def report(folder,expected,records=None,error=None,preview=None,waiting=None,quiet=False):
    r=dict(version=VERSION,stage='05-supervised-strategy-demo',policy=POLICY,asof_ist=broker.stamp(),
           demo_account_ending=str(expected[0])[-4:],server=expected[1],automatic_trading=False,
           demo_only=True,minimum_lot=True,risk_cap_usd=10.,spread_cap_r=.5,minimum_rr=1.8,
           closure_day_policy='First observed verified closure day IST',attempts=[])
    for rec in records or []:
        r['attempts'].append(dict(attempt_id=rec['tag'],attempted_ist=rec['attempt_ist'],send_state=rec['send_state'],
            ticket=rec['plan'],broker_result=rec.get('send_result'),send_error=rec.get('send_error'),
            reconciliation=rec.get('reconciliation'),close_observed_day_ist=rec.get('close_observed_day_ist')))
    if error:r['error']=error
    if preview:r['preview']=preview
    if waiting is not None:r['waiting']=waiting
    broker.atomic(folder/'STRATEGY_EXECUTION_REPORT.json',r)
    if quiet:return r
    print('Report: strategy_execution/STRATEGY_EXECUTION_REPORT.json')
    return r


def run(mt5,root,mode,read=read_scanner,ask=input,sleep=time.sleep):
    expected,path,c=profile(root)
    folder=root/'strategy_execution'; folder.mkdir(exist_ok=True)
    init=False; records=[]; preview=None; active=None
    try:
        with broker.exclusive_shadow_lock(root):
            if mode=='send': broker.shadow_idle(root)
            init=bool(mt5.initialize(path,timeout=10000) if path else mt5.initialize(timeout=10000))
            require(init,'Cannot attach to the configured MT5 terminal.')
            a,t=same_demo(mt5,expected); tid=terminal_identity(t)
            consumed,losses,unresolved,records=settle_previous(mt5,folder,expected,tid)
            if mode=='report':
                report(folder,expected,records); print('Reconciled attempts:',len(records),' | Observed daily losses:',losses,' | Unresolved:',unresolved); return 0
            # Reconcile prior 4.1 connectivity order if present; never ignore an
            # uncertain attempt merely because this module has a new folder.
            old=root/'demo_execution'/'DEMO_ATTEMPT.json'
            if old.exists():
                rec=broker.load(old)
                require(rec.get('account')==list(expected) and rec.get('terminal_id')==list(tid),'Previous demo test belongs to another account or terminal.')
                require(broker.reconcile(mt5,rec,expected,tid)['status']=='CLOSED_VERIFIED','Previous technical test not reconciled as closed.')
            require(not unresolved,'Previous strategy attempt unresolved: '+', '.join(unresolved)+'. Use CHECK_STRATEGY_ORDER.bat; no automatic re-arm.')
            require(losses<3,'Three verified losing strategy-demo trades observed today (IST). No new entries.')
            s=read(); _,_,sid=broker.guard(mt5,s,expected,tid,trading=True,flat=True)
            print('AURORA 4.2.0 | SUPERVISED STRATEGY DEMO ONLY | minimum lot | no automatic send')
            print('Fresh personal models and confirmed institutional reversals. Review strategy-specific context.')
            print('No other bots or trades. Keep the account fixed. Ctrl+C cancels before a send.')
            # Scan continuously until one or more executable tickets are available.
            while True:
                s=read(); broker.guard(mt5,s,expected,tid,sid,trading=True,flat=True)
                ready=[]; blocked=[]
                for symbol,key,row,m in candidates(s,c,consumed):
                    tag='AURS05-'+secrets.token_hex(5); magic=40000000+secrets.randbelow(1000000000)
                    try: plan,req=prepare(mt5,s,c,expected,tid,sid,symbol,key,tag,magic)
                    except Blocked as ex: blocked.append({'symbol':symbol,'model':m['model'],'reason':str(ex)}); continue
                    ready.append((symbol,key,tag,magic,plan,req))
                if ready: break
                print(broker.stamp(),'WAIT - no executable fresh signal',('; '+str(blocked[:3])) if blocked else '')
                report(folder,expected,records,waiting=blocked); sleep(3)
            for i,(symbol,key,tag,magic,plan,req) in enumerate(ready,1):
                print(f"{i}. {symbol} {'BUY' if plan['d']==1 else 'SELL'} | {plan['name']} | {plan['context_type']} | {plan['volume']:g} lot | SL {plan['sl']:g} TP {plan['tp']:g}")
            chosen=ask('Choose ticket number (Enter cancels): ').strip()
            if not chosen: return 0
            require(chosen.isdigit() and 1<=int(chosen)<=len(ready),'Invalid ticket selection.')
            symbol,key,tag,magic,_,_=ready[int(chosen)-1]
            preview,req=prepare(mt5,read(),c,expected,tid,sid,symbol,key,tag,magic)
            side='BUY' if preview['d']==1 else 'SELL'
            print(f"\n{symbol} {side} | {preview['name']} | {preview['volume']:g} minimum lot | estimated entry {preview['entry']:g}")
            print(f"Original reference {preview['original_entry']:g} | SL {preview['sl']:g} | TP {preview['tp']:g} | remaining RR {preview['remaining_rr']:.3f}")
            print(f"Risk envelope incl. reserve ${preview['estimated_envelope_risk']:.2f} | margin ${preview['estimated_margin']:.2f} | spread {preview['spread']:g}/{preview['spread_cap']:g}")
            print(preview['context_note']); print('Context cautions:',preview['context_warnings'])
            print('Market execution may slip. This is demo only; inspect actual fill and broker protection.')
            phrase=f'CONFIRM DEMO {symbol} {side} {key[:8]}'
            started=time.monotonic(); answer=ask('Type exactly '+phrase+' within 45 seconds (anything else cancels): ').strip()
            if answer!=phrase:
                report(folder,expected,records,error='Cancelled; no order sent.',preview=preview); return 0
            require(time.monotonic()-started<=CONFIRM,'Confirmation expired.')
            active=folder/('attempt_'+key+'.json')
            record=dict(version=VERSION,policy=POLICY,tag=tag,magic=magic,account=list(expected),terminal_id=list(tid),
                        attempt_epoch=time.time(),attempt_ist=broker.stamp(),plan=preview,send_state='SEND_ATTEMPTED_OR_UNKNOWN',send_result=None)
            def verify():
                broker.shadow_idle(root)
                require(time.monotonic()-started<=CONFIRM,'Confirmation expired.')
                require(shadow.day(time.time())==shadow.day(record['attempt_epoch']),'IST day changed; restart.')
                plan,checked=prepare(mt5,read(),c,expected,tid,sid,symbol,key,tag,magic,prior=preview)
                require(time.monotonic()-started<=CONFIRM,'Confirmation expired.')
                req.clear(); req.update(checked)
                record.update(plan=plan,attempt_epoch=time.time(),attempt_ist=broker.stamp())
            record=broker.submit_once(mt5,active,record,req,expected,tid,verify)
            for i in range(3):
                if i:sleep(1)
                result=reconcile(mt5,record,expected,tid); broker.atomic(active,record)
                if result['status'] in ('OPEN_PROTECTED','OPEN_PROTECTION_OR_RISK_UNVERIFIED','CLOSED_VERIFIED','PENDING_OR_UNCERTAIN_MANUAL_REVIEW'):break
            records.append(record); report(folder,expected,records)
            print('Broker reconciliation:',result['status'])
            print('No further orders will be sent. Turn Algo Trading OFF and inspect MT5 Trade/History.')
            print('If protection or fill is unverified, inspect immediately, manually close any unprotected position and cancel any residual order. No retry.')
            print('After closure, run CHECK_STRATEGY_ORDER.bat. Only then start another supervised test.')
            return 0
    except (Exception,KeyboardInterrupt) as ex:
        if active is not None and active.exists():
            try:
                rec=broker.load(active)
                if not any(r.get('tag')==rec.get('tag') for r in records): records.append(rec)
            except Exception: pass
        msg=str(ex) if isinstance(ex,Blocked) else 'Stopped: '+type(ex).__name__
        print(msg,'| No automatic retry. Inspect MT5 if any send was attempted.')
        report(folder,expected,records,error=msg,preview=preview); return 1
    finally:
        if init:
            try: mt5.shutdown()
            except Exception: pass


def main():
    raise SystemExit('Use the Trading_jarvis guarded launcher. Direct trading disabled.')
    if sys.argv[1:] not in (['--send'],['--report']):
        print('Use START_STRATEGY_DEMO.bat or CHECK_STRATEGY_ORDER.bat.');return 1
    try:
        import MetaTrader5 as mt5
        return run(mt5,ROOT,'send' if sys.argv[1]=='--send' else 'report')
    except Exception as e:
        print('BLOCKED:',str(e) if isinstance(e,Blocked) else type(e).__name__);return 1

if __name__=='__main__': raise SystemExit(main())
