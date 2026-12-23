"""Aurora 4.4.0: strategy-specific and institutional unattended, bounded Elefin DEMO strategy execution.

Reuses 4.2.0's checked market-order path and shared durable receipts. No
credentials, live-account mode, automatic retry, stop modification or forced
exit. Starting --auto explicitly arms one 12-hour session on configured demo.
"""
import json
import secrets
import sys
import time
from contextlib import ExitStack
from pathlib import Path
from urllib.error import URLError

import aurora_demo_execution as broker
import aurora_shadow as shadow
import aurora_strategy_execution as strategy
import aurora_early_execution as early
from institutional_engine import NAMES as INSTITUTIONAL_NAMES
from institutional_management import advance as advance_management
from early_desk import Desk, alignment, manual_candidate, match_candidate, ALIGNMENT_POLICY, EXECUTOR_VERSION
from aurora_shadow_feed import Blocked, require, read_scanner, same_demo, terminal_identity

VERSION = EXECUTOR_VERSION
ROOT = Path(__file__).resolve().parent
SESSION_SECONDS = 12 * 60 * 60
POLL = 3
MODE = 'unattended-demo-v1'


class Halt(Blocked):
    """Fatal account/source change, not an ordinary candidate rejection."""


def permissions(mt5, expected, tid):
    a,t = same_demo(mt5, expected, tid)
    require(getattr(a,'currency',None)=='USD' and expected[1]=='Elefin-Demo', 'Elefin USD demo only.')
    require(getattr(t,'trade_allowed',None) is True and getattr(t,'tradeapi_disabled',None) is False and
            getattr(a,'trade_allowed',None) is True and getattr(a,'trade_expert',None) is True,
            'Algo Trading or external Python/account permission is disabled. Automatic session stopped.')
    return a,t


def counts(mt5, expected, tid):
    same_demo(mt5, expected, tid)
    p,o = mt5.positions_get(), mt5.orders_get()
    require(p is not None and o is not None, 'Cannot verify broker positions/orders.')
    same_demo(mt5, expected, tid)
    return len(p),len(o)


def verify_exposure(result):
    status=result.get('status')
    if status=='OPEN_PROTECTED':
        require(result.get('broker_positions_total')==1 and result.get('broker_orders_total')==0 and
                len(result.get('positions',[]))==1, 'Unexpected additional broker position/order. Inspect MT5.')
    elif status=='CLOSED_VERIFIED':
        require(result.get('broker_positions_total')==0 and result.get('broker_orders_total')==0,
                'Unexpected broker exposure after closure. Inspect MT5.')
    else:
        raise Blocked('Broker reconciliation: '+str(status)+'. No further entries; inspect MT5 Trade/History.')


def confirmed_response(record):
    return record.get('send_state')=='BROKER_RESPONSE' and (record.get('send_result') or {}).get('retcode') in (10009,10010)


def losses_today(records):
    today=shadow.day(time.time())
    return sum(r.get('close_observed_day_ist')==today and
               (r.get('reconciliation') or {}).get('status')=='CLOSED_VERIFIED' and
               (r.get('reconciliation') or {}).get('recorded_net_pnl_usd',0)<0 for r in records)


def report(folder, expected, records, session, status, waiting=None, error=None, state=None, exposure_events=None, external_exposure=None,early_enabled=False,early_feedback=None,quiet=False,armed=True,hours=12,jarvis_demo=False):
    attempts=[]
    for r in sorted(records,key=lambda x:x.get('attempt_epoch',0)):
        attempts.append(dict(attempt_id=r['tag'], mode=r.get('execution_mode','supervised'),
            entry_kind=r.get('entry_kind',r.get('plan',{}).get('entry_kind','confirmed')),
            attempted_ist=r['attempt_ist'], send_state=r['send_state'], ticket=r['plan'],
            broker_result=r.get('send_result'), send_error=r.get('send_error'),
            reconciliation=r.get('reconciliation'), management=r.get('institutional_management'), close_observed_day_ist=r.get('close_observed_day_ist')))
    markets=(state or {}).get('symbols') or {}
    opens=[r for r in attempts if (r.get('reconciliation') or {}).get('status')=='OPEN_PROTECTED']
    unresolved=[r for r in attempts if (r.get('reconciliation') or {}).get('status') not in ('CLOSED_VERIFIED','OPEN_PROTECTED')]
    last_result=(attempts[-1].get('reconciliation') or {}) if attempts else {}
    closed=[r for r in attempts if (r.get('reconciliation') or {}).get('status')=='CLOSED_VERIFIED']
    r=dict(version=VERSION, stage='06-unattended-strategy-demo', policy=MODE,
        asof_ist=broker.stamp(), session_id=session, status=status, error=error,
        demo_account_ending=str(expected[0])[-4:], server=expected[1], demo_only=True,
        automatic_trading=armed, per_trade_confirmation=False, minimum_lot=True,
        risk_cap_usd=10., margin_cap_usd=100., cost_reserve_usd=.05, spread_cap_r=.5,
        minimum_rr=1.8, max_positions=1, daily_loss_limit=3, session_limit_hours=hours,
        closure_day_policy='First observed verified closure day IST', daily_losses=losses_today(records),
        fresh_markets=sum(broker.fresh_row(x) for x in markets.values()) if state is not None else None,
        monitored_markets=len(markets) if state is not None else None,
        waiting=waiting or [], attempts=attempts, open_verified=len(opens), closed_verified=len(closed),
        external_exposure_policy="pause-while-flat-owner-v1", external_exposure=external_exposure,
        external_exposure_events=list(exposure_events or []),early_desk_enabled=early_enabled,early_desk_feedback=early_feedback,
        auto_alignment_policy=ALIGNMENT_POLICY,
        unresolved_attempts=len(unresolved), last_reconciled_broker_positions=last_result.get('broker_positions_total'),
        last_reconciled_broker_orders=last_result.get('broker_orders_total'),
        recorded_closed_net_pnl_usd=sum(x['reconciliation']['recorded_net_pnl_usd'] for x in closed),
        notes=['Actual demo orders possible; not simulation. Shared strategy receipts, including supervised attempts.',
               'Risk estimates can be exceeded by slippage, gaps and costs. No automatic exit or retry.',
               'Untracked exposure while no Aurora position is active pauses entries until flat; it is never modified or closed by Aurora.',
               'Unexpected exposure while an Aurora position is active, or protection/reconciliation failure, halts for inspection.',
               'Report is a snapshot. Check the timestamp; a stopped process cannot refresh it.'])
    if jarvis_demo:
        r.update(max_positions=None,daily_loss_limit=None,stop_distance_policy='log only',
                 external_exposure_policy='verified-hedging-and-owned-positions')
        r['notes']=['DEMO only. Each additional position requires verified hedging and reconciled tickets.',
                    'Daily losses are counted for reporting. Per-trade risk and broker checks apply.']
    broker.atomic(folder/'AUTO_DEMO_REPORT.json',r)
    if quiet:return r
    print(broker.stamp(), status, f'| losses {r["daily_losses"]}/3 | open {len(opens)} | closed {len(closed)}', flush=True)
    if error: print('ATTENTION:',error,flush=True)
    elif waiting: print('WAIT:',waiting[:3],flush=True)
    return r


def safe_snapshot(read, mt5, expected, tid, sid):
    """Temporary scanner outages wait; a changed source/account stops the session."""
    try: s=read()
    except (OSError, URLError, ValueError, Blocked) as ex:
        return None,'Scanner snapshot unavailable: '+type(ex).__name__
    require(isinstance(s,dict),'Invalid scanner response.')
    c=s.get('connection') or {}
    if c.get('verified') is True:
        if (c.get('login'),c.get('server'),c.get('account_type'))!=(expected[0],expected[1],'demo'):
            raise Halt('Scanner account/source is no longer the intended Elefin demo.')
    if c.get('source_id') and c['source_id']!=sid:
        raise Halt('Scanner source changed. Stop and restart the intended demo session.')
    require(s.get('version') in broker.SCANNERS,'Unsupported scanner version.')
    try: broker.source(s,expected)
    except Blocked as ex: return None,str(ex)
    broker.guard(mt5,s,expected,tid,sid,trading=True,flat=False)
    return s,None


def update_receipt(mt5, folder, rec, expected, tid):
    result=strategy.reconcile(mt5,rec,expected,tid)
    broker.atomic(folder/('attempt_'+rec['plan']['signal_id']+'.json'),rec)
    return result


def prepare_confirmed(mt5,state,c,expected,tid,sid,symbol,key,tag,magic,consumed,prior=None,offer=None):
    """Enforce alignment on the automatic path, including final revalidation.
    Only an explicit opaque manual-confirmed offer may bypass direction gate.
    All original broker/strategy guards remain in strategy.prepare().
    """
    matches=[(row,m) for sym,k,row,m in strategy.candidates(state,c,consumed) if sym==symbol and k==key]
    require(len(matches)==1,'Original fresh strategy signal no longer available. No order sent.')
    row,m=matches[0]
    a=alignment(row,m)
    if offer is None:
        require(a['aligned'],a['reason']+'; automatic entry blocked.')
    else:
        require(offer.get('kind')=='manual-confirmed' and match_candidate(state,offer) is not None,
                'Manual-only ticket changed or is no longer eligible. Refresh the card.')
        require(manual_candidate(row,m),'Manual-only context changed. Refresh the card.')
        require(strategy.setup_key(expected,symbol,m['model'],m['key'],m['d']) not in consumed,
                'This setup already has an execution receipt. No duplicate entry.')
        require(m.get('key')==offer.get('key') and m.get('signal_t')==offer.get('signal_t') and m.get('d')==offer.get('d') and m.get('model')==offer.get('model'),
                'Manual-only signal changed. No order sent.')
    adaptive = getattr(mt5,'jarvis_bound',False) and expected[2]==0
    floor = strategy.broker.DEMO_AUTO_MIN_RR if adaptive else strategy.broker.MIN_RR
    plan,req=strategy.prepare(mt5,state,c,expected,tid,sid,symbol,key,tag,magic,prior=prior,minimum_rr=floor,auto_target=adaptive)
    plan['alignment']=a
    plan['entry_kind']='user-initiated-confirmed' if offer is not None else 'automatic-confirmed'
    if offer is not None: plan['missing_confirmation']=''
    return plan,req


def prior_technical_test(mt5,root,expected,tid):
    old=root/'demo_execution'/'DEMO_ATTEMPT.json'
    if old.exists():
        r=broker.load(old)
        require(r.get('account')==list(expected) and r.get('terminal_id')==list(tid),'Previous technical test belongs to another account/terminal.')
        require(broker.reconcile(mt5,r,expected,tid)['status']=='CLOSED_VERIFIED','Previous technical test is not verified closed.')


def run(mt5,root,read=read_scanner,sleep=time.sleep,monotonic=time.monotonic,max_cycles=None,early_enabled=False):
    expected,path,c=strategy.profile(root)
    require(broker.VERSION=='4.1.0' and strategy.VERSION=='4.2.0','Install the supported 4.1.0/4.2.0 dependencies first.')
    folder=root/'strategy_execution'; folder.mkdir(exist_ok=True)
    session=secrets.token_hex(12); started=monotonic(); records=[]; consumed=set()
    active=None; attempted_path=None; init=False; own_lock=False; state=None
    waiting=[]; cycles=0; stack=ExitStack()
    exposure_events=[]; external_exposure=None; desk=None
    def publish(status,offers=None,early_blocked=None,accepting=False,**kwargs):
        if desk is not None:
            desk.management=active.get('institutional_management') if active else None
            if not accepting: desk.cancel_queued('Executor is busy, paused or stopped. No early order queued.')
            desk.publish(status,offers,early_blocked,accepting)
        return report(folder,expected,records,session,status,exposure_events=exposure_events,
                      external_exposure=external_exposure,early_enabled=desk is not None,early_feedback=desk.feedback if desk is not None else None,**kwargs)
    def note_exposure(event,positions,orders):
        exposure_events.append(dict(event=event, observed_ist=broker.stamp(),
                                    broker_positions=positions, broker_pending_orders=orders))
        del exposure_events[:-100]
    try:
        stack.enter_context(broker.exclusive_shadow_lock(root))
        own_lock=True
        broker.shadow_idle(root)
        init=bool(mt5.initialize(path,timeout=10000) if path else mt5.initialize(timeout=10000))
        require(init,'Cannot attach to configured MT5 terminal.')
        a,t=same_demo(mt5,expected); tid=terminal_identity(t)
        permissions(mt5,expected,tid)
        consumed,_,unresolved,records=strategy.settle_previous(mt5,folder,expected,tid)
        prior_technical_test(mt5,root,expected,tid)
        pending=[r for r in records if (r.get('reconciliation') or {}).get('status')!='CLOSED_VERIFIED']
        if pending:
            require(len(pending)==1 and pending[0].get('execution_mode')==MODE and confirmed_response(pending[0]),
                    'Previous unresolved strategy order. Review existing receipts and MT5; no automatic re-arm.')
            active=pending[0]; verify_exposure(active['reconciliation'])
            require(active['reconciliation']['status']=='OPEN_PROTECTED','Previous attempt is not verified protected.')
        state=read(); _,_,sid=broker.guard(mt5,state,expected,tid,trading=True,flat=False)
        if early_enabled:
            require(state.get('version') in ('3.1.9','3.2.0'),'One-click needs scanner 3.1.9 or 3.2.0. Restart START_AURORA.bat from the updated folder.')
            desk=Desk(folder,session,expected,sid)
            desk.publish('INITIALIZING')
        print('AURORA '+VERSION+' | AUTOMATIC STRATEGY ORDERS | ELEFIN DEMO ONLY',flush=True)
        print('No per-trade confirmation. 12-hour session; minimum lot; one position; 3 verified daily losses.',flush=True)
        print('Manual exposure while idle pauses new entries; flat account resumes scanning automatically.',flush=True)
        print('Auto alignment: five-star 5m/1m; volume 15m/5m. New reversal models use their own closed 5m confirmation and POI/liquidity gate.',flush=True)
        if desk is not None: print('One-click early and confirmed manual-only demo entries enabled. Shared position and risk limits.',flush=True)
        print('Do not modify Aurora positions, switch accounts or run other bots. Ctrl+C stops new orders.',flush=True)
        while True:
            if max_cycles is not None and cycles>=max_cycles:
                publish('TEST_CYCLE_LIMIT',state=state); return 0
            cycles+=1
            permissions(mt5,expected,tid)
            if active is not None:
                result=update_receipt(mt5,folder,active,expected,tid)
                if result['status']=='CLOSED_VERIFIED':
                    # Own closure is verified; separate exposure will be handled below.
                    require(not result.get('positions') and not result.get('matched_pending_orders'),
                            'Closed receipt contains unexpected matching exposure.')
                    active=None
                    publish('CLOSED_VERIFIED',state=state)
                else:
                    verify_exposure(result)
                    if active['plan'].get('model') in INSTITUTIONAL_NAMES:
                        try:
                            sym=active['plan']['symbol']
                            reader=(lambda: read_scanner(sym)) if read is read_scanner else read
                            snapshot,why=safe_snapshot(reader,mt5,expected,tid,sid)
                            row=((snapshot or {}).get('symbols') or {}).get(sym) or {}
                            frames=(row.get('analysis') or {}).get('frames') or {}
                            cfg=((snapshot or {}).get('scanner') or {}).get('institutional') or {}
                            if snapshot and broker.fresh_row(row) and (frames.get('5m') or {}).get('bars'):
                                old=active.get('institutional_management') or {}
                                fill_times=[x['time'] for x in result.get('deals',[]) if x.get('entry')==0 and broker.num(x.get('time'),True)]
                                management_plan={**active['plan'],'raw_quote_time':max([active['plan']['raw_quote_time']]+fill_times)}
                                management=advance_management(management_plan,result['positions'][0],frames['5m']['bars'],old or None,
                                    (frames.get('1m') or {}).get('bars') if cfg.get('distal_m1') else None,cfg.get('pivot_bars',3))
                                management['status']='LIVE ADVISORY — broker SL/TP unchanged'
                                if management!=old:
                                    for event in management['events'][len(old.get('events',[])):]:print(sym+' | '+event['message'],flush=True)
                                    active['institutional_management']=management
                                    broker.atomic(folder/('attempt_'+active['plan']['signal_id']+'.json'),active)
                            else:
                                active.setdefault('institutional_management',{}).update(status='WAIT — management feed stale; broker protection remains',symbol=sym,advisory_only=True)
                        except Halt:raise
                        except Exception as exc:
                            active.setdefault('institutional_management',{}).update(status='WAIT — management monitor unavailable: '+type(exc).__name__,symbol=active['plan']['symbol'],advisory_only=True)
                    if monotonic()-started>=SESSION_SECONDS:
                        publish('SESSION_ENDED_POSITION_OPEN',state=state); return 0
                    publish('OPEN_PROTECTED - monitoring broker SL/TP',state=None)
                    sleep(POLL); continue
            if monotonic()-started>=SESSION_SECONDS:
                publish('SESSION_ENDED',state=state); return 0
            if losses_today(records)>=3:
                publish('DAILY_LOSS_LIMIT_REACHED',state=state); return 0
            positions,orders=counts(mt5,expected,tid)
            broker.shadow_idle(root)
            # Check the source even while paused. Unknown positions or orders
            # cannot authorize a send; only a freshly verified flat account can.
            state,why=safe_snapshot(read,mt5,expected,tid,sid)
            waiting=[]
            if positions or orders:
                current=dict(broker_positions=positions,broker_pending_orders=orders)
                if external_exposure!=current:
                    note_exposure('PAUSED' if external_exposure is None else 'EXPOSURE_CHANGED',positions,orders)
                external_exposure=current
                waiting=[{'reason':'Untracked broker exposure; waiting for all positions/orders to clear.'}]
                if why: waiting.append({'reason':why})
                publish('PAUSED_EXTERNAL_EXPOSURE',waiting=waiting,state=state)
                sleep(POLL); continue
            if external_exposure is not None:
                external_exposure=None
                note_exposure('FLAT_OBSERVED',0,0)
                publish('EXTERNAL_EXPOSURE_CLEARED - rechecking fresh signals',state=state)
            if state is None:
                publish('WAIT_SCANNER',waiting=[{'reason':why}]); sleep(POLL); continue
            # One unified sender. A valid dashboard request has priority over
            # this cycle's automatic candidates, never an independent thread.
            click=desk.take() if desk is not None else None
            if click is not None:
                offer,clicked_plan,clicked_tag,clicked_magic=click
                ready=[(offer['symbol'],clicked_plan['signal_id'],None,{'model':offer['model']})]
                desk.publish('CHECKING_MANUAL_ENTRY')
                desk.note('CHECKING','Revalidating the exact clicked plan.',offer)
            else:
                ready=[]
                for symbol,key,row,m in strategy.candidates(state,c,consumed):
                    a=alignment(row,m)
                    if a['aligned']: ready.append((symbol,key,row,m))
                    else: waiting.append(dict(symbol=symbol,model=m['model'],reason=a['reason'],alignment=a,manual_only=True))
            for symbol,key,row,m in ready:
                tag=clicked_tag if click is not None else 'AURA06-'+secrets.token_hex(5)
                magic=clicked_magic if click is not None else 40000000+secrets.randbelow(1000000000)
                def prepare_current(snapshot,prior=None):
                    if click is not None:
                        require(time.time()<=offer['expires'],'Clicked offer expired. Refresh the card; no order sent.')
                        if offer.get('kind')=='manual-confirmed':
                            return prepare_confirmed(mt5,snapshot,c,expected,tid,sid,symbol,key,tag,magic,consumed,prior=prior or clicked_plan,offer=offer)
                        return early.prepare(mt5,snapshot,c,expected,tid,sid,symbol,offer['model'],offer['key'],offer['d'],tag,magic,consumed,prior=prior or clicked_plan)
                    return prepare_confirmed(mt5,snapshot,c,expected,tid,sid,symbol,key,tag,magic,consumed,prior=prior)
                try:
                    preview,req=prepare_current(state)
                except Blocked as ex:
                    # Identity/permission changes are fatal, not ordinary price rejections.
                    permissions(mt5,expected,tid)
                    if click is not None: desk.note('REJECTED',str(ex),offer)
                    waiting.append(dict(symbol=symbol,model=m['model'],reason=str(ex))); continue
                if desk is not None:
                    desk.cancel_queued('Another order is being prepared. No second entry queued.')
                    desk.publish('SUBMITTING_MANUAL' if click is not None else 'SUBMITTING_AUTOMATIC')
                attempted_path=folder/('attempt_'+key+'.json')
                record=dict(version=VERSION,policy=strategy.POLICY,execution_mode=MODE,session_id=session,
                    entry_kind=preview['entry_kind'],
                    tag=tag,magic=magic,account=list(expected),terminal_id=list(tid),attempt_epoch=time.time(),
                    attempt_ist=broker.stamp(),plan=preview,send_state='SEND_ATTEMPTED_OR_UNKNOWN',send_result=None)
                def verify():
                    require(monotonic()-started<SESSION_SECONDS,'Session time expired.')
                    require(losses_today(records)<3,'Daily loss limit reached.')
                    broker.shadow_idle(root); permissions(mt5,expected,tid)
                    fresh,reason=safe_snapshot(read,mt5,expected,tid,sid)
                    require(fresh is not None,reason or 'Scanner unavailable.')
                    plan,checked=prepare_current(fresh,prior=preview)
                    broker.source(fresh,expected)
                    if click is not None: require(time.time()<=offer['expires'],'Clicked offer expired before send. Nothing sent.')
                    require(monotonic()-started<SESSION_SECONDS,'Session time expired.')
                    require(shadow.day(time.time())==shadow.day(record['attempt_epoch']),'IST day changed; re-evaluate next cycle.')
                    req.clear(); req.update(checked)
                    record.update(plan=plan,attempt_epoch=time.time(),attempt_ist=broker.stamp())
                try:
                    record=broker.submit_once(mt5,attempted_path,record,req,expected,tid,verify)
                except Blocked as ex:
                    # Only pre-latch changes may be reconsidered. A latched send is never retried.
                    if attempted_path.exists() or isinstance(ex,Halt): raise
                    permissions(mt5,expected,tid)
                    if click is not None: desk.note('REJECTED',str(ex),offer)
                    waiting.append(dict(symbol=symbol,model=m['model'],reason=str(ex))); continue
                consumed.add(key); strategy.remember_setup(consumed,expected,record['plan']); records.append(record); active=record
                # Persist receipt via submit_once even when the process stops between send and reconciliation.
                result=None
                for i in range(3):
                    if i:sleep(1)
                    result=update_receipt(mt5,folder,record,expected,tid)
                    if result['status']!='UNCONFIRMED_NO_MATCHING_FILL':break
                require(confirmed_response(record),'Broker send rejected or uncertain; no automatic retry. Inspect MT5.')
                verify_exposure(result)
                if result['status']=='CLOSED_VERIFIED': active=None
                if click is not None: desk.note('EXECUTED','Broker '+result['status']+'; order receipt saved.',offer)
                publish('ORDER_'+result['status'],state=state)
                # At most one send per cycle; do not choose a competing signal while reconciling.
                break
            else:
                offers=[]; early_blocked=[]
                if desk is not None:
                    for symbol,row,m in early.rows(state):
                        descriptor=dict(symbol=symbol,model=m['model'],key=m.get('key'),d=m.get('d'))
                        if len(offers)>=20:
                            early_blocked.append({**descriptor,'reason':'Preview capacity reached; wait for a later cycle.'});continue
                        if (m.get('early') or {}).get('reason'):
                            early_blocked.append({**descriptor,'reason':m['early']['reason']});continue
                        tag='AURE06-'+secrets.token_hex(5);magic=40000000+secrets.randbelow(1000000000)
                        try:
                            p,_=early.prepare(mt5,state,c,expected,tid,sid,symbol,m['model'],m.get('key'),m.get('d'),tag,magic,consumed)
                            offers.append((p,tag,magic))
                        except Blocked as ex:
                            permissions(mt5,expected,tid)
                            early_blocked.append({**descriptor,'reason':str(ex)})
                    # A completed setup that conflicts with its model-specific timeframe agreement
                    # stays visible and may only be sent via a user click.
                    for symbol,key,row,m in strategy.candidates(state,c,consumed):
                        if not manual_candidate(row,m): continue
                        descriptor=dict(symbol=symbol,model=m['model'],key=m.get('key'),d=m.get('d'),kind='manual-confirmed',signal_t=m.get('signal_t'))
                        if len(offers)>=20:
                            early_blocked.append({**descriptor,'reason':'Preview capacity reached; wait for a later cycle.'});continue
                        tag='AURM06-'+secrets.token_hex(5);magic=40000000+secrets.randbelow(1000000000)
                        try:
                            p,_=prepare_confirmed(mt5,state,c,expected,tid,sid,symbol,key,tag,magic,consumed,offer=descriptor)
                            offers.append((p,tag,magic))
                        except Blocked as ex:
                            permissions(mt5,expected,tid)
                            early_blocked.append({**descriptor,'reason':str(ex)})
                publish('WAIT - manual-only setup(s) / no aligned executable signal' if any(x.get('manual_only') for x in waiting) else 'WAIT - no executable fresh signal',waiting=waiting,state=state,offers=offers,
                        early_blocked=early_blocked,accepting=desk is not None)
            sleep(POLL)
    except (Exception,KeyboardInterrupt) as ex:
        # If the lock could not be acquired, do not overwrite the running session's report.
        msg='Stopped by user. Check MT5 for any open position.' if isinstance(ex,KeyboardInterrupt) else (str(ex) if isinstance(ex,Blocked) else 'Stopped: '+type(ex).__name__)
        if own_lock:
            if attempted_path is not None and attempted_path.exists():
                try:
                    r=broker.load(attempted_path)
                    if not any(x.get('tag')==r.get('tag') for x in records):records.append(r)
                except Exception:pass
            if desk is not None and locals().get('click') is not None:
                desk.note('HALTED','Order outcome requires inspection: '+msg,locals().get('offer'))
            publish('STOPPED' if isinstance(ex,KeyboardInterrupt) else 'HALTED',error=msg,state=state)
        else: print(msg,flush=True)
        print('No new orders. Existing positions/orders may remain; inspect MT5 before switching accounts.',flush=True)
        return 0 if isinstance(ex,KeyboardInterrupt) else 1
    finally:
        if init:
            try: mt5.shutdown()
            except Exception: pass
        if desk is not None:
            try: desk.cancel_queued('Session ended. No early order queued.'); desk.publish('OFFLINE')
            except OSError: pass
        stack.close()


def main():
    raise SystemExit('Use the Trading_jarvis guarded launcher. Direct trading disabled.')
    if sys.argv[1:] not in (['--auto'],['--auto','--early-desk']):
        print('Use START_AUTO_DEMO.bat to explicitly arm one demo-only session.');return 1
    try:
        import MetaTrader5 as mt5
        return run(mt5,ROOT,early_enabled=('--early-desk' in sys.argv))
    except Exception as e:
        print('BLOCKED:',str(e) if isinstance(e,Blocked) else type(e).__name__);return 1

if __name__=='__main__':raise SystemExit(main())
