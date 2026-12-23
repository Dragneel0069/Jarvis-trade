"""Aurora Stage 04 v4.1.0. ONE manually confirmed Elefin DEMO connectivity order.
Not an automatic strategy executor. No login/password, no automatic retry or close.
All test levels are synthetic. Requires Aurora 3.1.7/3.1.8 + Shadow 4.0.5.
"""
import json
import math
import os
import secrets
import sys
import tempfile
import time
from contextlib import contextmanager
from datetime import datetime, timezone, timedelta
from decimal import Decimal, ROUND_CEILING, ROUND_FLOOR
from pathlib import Path
from local_files import replace_file
from demo_policy import bound_demo, bound_real, configured_real, signal_seconds
from aurora_shadow_feed import identity, read_scanner, scanner_identity, same_demo, terminal_identity, require, Blocked

ROOT = Path(__file__).resolve().parent
VERSION = '4.1.0'
FRESH = 15
RISK = 10.0
RESERVE = .05
MARGIN_CAP = 100.0
MIN_RR = 1.8
DEMO_AUTO_MIN_RR = 4.0
CONFIRM_SECONDS = 45

SCANNERS = ('3.1.7', '3.1.8', '3.1.9', '3.2.0')


def num(x, positive=False):
    return type(x) in (float, int) and math.isfinite(x) and (x > 0 if positive else True)


def stamp():
    return datetime.now(timezone(timedelta(hours=5, minutes=30))).strftime('%Y-%m-%d %H:%M:%S IST')


def load(path):
    return json.loads(Path(path).read_text(encoding='utf-8-sig'))


def config(root):
    c = load(root / 'shadow_config.json')
    require(type(c.get('demo_login')) is int and c['demo_login'] > 0 and c.get('demo_server') == 'Elefin-Demo',
            'Existing shadow_config.json must identify your intended Elefin-Demo account.')
    local = load(root / 'config.json')
    require(isinstance(local.get('terminal_path', ''), str), 'Invalid MT5 terminal path in config.json.')
    return (c['demo_login'], c['demo_server'], 0), local.get('terminal_path', '')


def atomic(path, value):
    path = Path(path)
    payload = json.dumps(value, indent=2, allow_nan=False)
    tmp = None
    try:
        with tempfile.NamedTemporaryFile('w', encoding='utf-8', dir=path.parent, delete=False) as f:
            tmp = Path(f.name); f.write(payload); f.flush(); os.fsync(f.fileno())
        replace_file(tmp, path)
    finally:
        if tmp is not None and tmp.exists(): tmp.unlink()


def latch(path, record):
    # Exclusive persistent, fail-closed send latch. Never removed or reset by this release.
    with open(path, 'x', encoding='utf-8') as f:
        json.dump(record, f, indent=2, allow_nan=False); f.flush(); os.fsync(f.fileno())


@contextmanager
def exclusive_shadow_lock(root):
    # Shares the real Shadow 4.0.5 lock file. No writes to Shadow ledgers.
    folder = root / 'shadow_research'; folder.mkdir(exist_ok=True)
    f = open(folder / 'monitor.lock', 'a+b')
    locked = False
    try:
        f.seek(0, 2)
        if f.tell() == 0: f.write(b'0'); f.flush()
        f.seek(0)
        if os.name == 'nt':
            import msvcrt
            try: msvcrt.locking(f.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError: raise Blocked('Stop both Shadow monitors before the supervised broker test.')
        else:
            import fcntl
            try: fcntl.flock(f.fileno(), fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError: raise Blocked('Another test process is running.')
        locked = True
        yield
    finally:
        if locked:
            try:
                f.seek(0)
                if os.name == 'nt': msvcrt.locking(f.fileno(), msvcrt.LK_UNLCK, 1)
                else: fcntl.flock(f.fileno(), fcntl.LOCK_UN)
            except OSError: pass
        f.close()


def shadow_idle(root):
    for folder in ('shadow_research', 'shadow_research_test'):
        p = root / folder / 'SHADOW_LEDGER.json'
        if p.exists():
            data = load(p)
            require(isinstance(data, dict) and 'position' in data and data['position'] is None,
                    'A Shadow virtual position is open or its ledger is invalid. Reconcile it first.')


def source(state, expected):
    require(scanner_identity(state) == expected, 'Scanner is connected to a different account/server.')
    require(state.get('version') in SCANNERS, 'Unsupported scanner version. Use Aurora 3.1.7 through 3.2.0.')
    require(num(state.get('worker_age')) and 0 <= state['worker_age'] <= FRESH and
            num(state.get('server_time')) and abs(time.time()-state['server_time']) <= FRESH,
            'Scanner snapshot is not fresh.')
    sid = state['connection'].get('source_id')
    require(isinstance(sid, str) and sid, 'Missing scanner source ID.')
    return sid


def fresh_row(row):
    return row.get('live') is True and row.get('feed_state') == 'LIVE' and all(
        num(row.get(k)) and 0 <= row[k] <= FRESH for k in ('quote_age_observed','analysis_age'))


def guard(mt5, state, expected, tid=None, sid=None, trading=False, flat=False):
    s = source(state, expected)
    if sid is not None: require(s == sid, 'Scanner source changed. No order sent.')
    a, t = same_demo(mt5, expected, tid)
    require((expected[1] == 'Elefin-Demo' or expected[2]==2 and getattr(mt5,'jarvis_bound',False)) and getattr(a,'currency',None) == 'USD', 'Requires Elefin-Demo, USD account.')
    path = state['connection'].get('terminal_path')
    require(isinstance(path,str) and path and os.path.normcase(os.path.normpath(path)) ==
            os.path.normcase(os.path.normpath(getattr(t,'path','') or '')), 'Scanner and order terminal paths do not match.')
    if trading:
        require(getattr(t,'trade_allowed',None) is True, 'MT5 Algo Trading is OFF. Enable only for this supervised demo test.')
        require(getattr(t,'tradeapi_disabled',None) is False, 'External Python trading is disabled in MT5 Expert Advisors options.')
        require(getattr(a,'trade_allowed',None) is True and getattr(a,'trade_expert',None) is True,
                'Account does not permit automated trading.')
    if flat:
        p, o = mt5.positions_get(), mt5.orders_get()
        if getattr(mt5,'jarvis_bound',False) and (expected[2]==2 or (expected[2]==0 and mt5.cfg.mode=='DEMO' and mt5.armed_until>time.monotonic())):
            mt5.verify()
            return a,t,s
        require(p is not None and o is not None and len(p)==0 and len(o)==0,
                'Demo account must have zero open positions and zero pending orders before this one-order test.')
    return a,t,s


def round_tick(x, step, up):
    return float((Decimal(str(x))/Decimal(str(step))).to_integral_value(rounding=ROUND_CEILING if up else ROUND_FLOOR)*Decimal(str(step)))


def demo_target(entry, sl, d, tick, original_tp):
    """DEMO only. Preserve the structural stop and round TP away from entry."""
    require(d in (-1, 1) and all(num(v, True) for v in (entry, sl, tick, original_tp)),
            "Invalid DEMO target inputs")
    require(d * (entry - sl) > 0, "Structural stop already crossed")
    require(d * (original_tp - entry) > 0, "Original target already reached at the executable quote")
    return four_r_target(entry, sl, d, tick)


def four_r_target(entry, sl, d, tick):
    require(d in (-1, 1) and all(num(v, True) for v in (entry, sl, tick))
            and d * (entry - sl) > 0, "Invalid structural stop")
    price = Decimal(str(entry))
    target = price + Decimal(str(DEMO_AUTO_MIN_RR)) * (price - Decimal(str(sl)))
    tp = round_tick(target, tick, d == 1)
    require(num(tp, True) and d * (tp - entry) > 0, "No valid 4R target at this quote")
    return tp


def live_quote(mt5, state, symbol):
    row = (state.get('symbols') or {}).get(symbol) or {}
    require(fresh_row(row), 'Selected symbol is not LIVE with fresh quote and analysis.')
    tick = mt5.symbol_info_tick(symbol)
    bid, ask, raw = (getattr(tick,k,None) for k in ('bid','ask','time'))
    sr = (row.get('quote') or {}).get('raw_time')
    require(all(num(v,True) for v in (bid,ask,raw,sr)) and ask>=bid and 0<=raw-sr<=FRESH,
            'Broker quote unavailable or not synchronized to Aurora; retry with fresh quotes.')
    return bid,ask,raw


def contract(mt5, symbol, d):
    meta = mt5.symbol_info(symbol)
    require(meta is not None and getattr(meta,'select',False) is True, 'Symbol must already be selected in MT5 Market Watch.')
    fields = ('volume_min','volume_max','volume_step','trade_tick_size','point')
    require(all(num(getattr(meta,k,None),True) for k in fields), 'Invalid contract/volume/tick specifications.')
    require(meta.volume_min <= meta.volume_max and abs(meta.volume_min/meta.volume_step-round(meta.volume_min/meta.volume_step))<1e-7,
            'Broker minimum lot is not aligned to volume step.')
    require(getattr(meta,'trade_mode',None) in ((1,4) if d==1 else (2,4)), 'Requested side not allowed by symbol trade mode.')
    for k in ('trade_stops_level','trade_freeze_level','trade_exemode','filling_mode','order_mode'):
        require(type(getattr(meta,k,None)) is int and getattr(meta,k)>=0, 'Missing or invalid symbol property: '+k)
    require(meta.order_mode & 49 == 49, 'Symbol does not advertise market orders with SL and TP.')
    require(meta.trade_exemode in (0,1,2,3), 'Unknown execution mode.')
    # FOK preferred; IOC only if broker advertises it. Never RETURN (could leave volume working).
    if meta.trade_exemode in (0,1) or meta.filling_mode & 1: fill=mt5.ORDER_FILLING_FOK
    elif meta.filling_mode & 2: fill=mt5.ORDER_FILLING_IOC
    else: raise Blocked('No supported FOK/IOC filling policy for this technical test.')
    return meta,fill


def levels(meta,bid,ask,d):
    entry=ask if d==1 else bid
    spread=ask-bid; step=meta.trade_tick_size
    buffer=max((max(meta.trade_stops_level,meta.trade_freeze_level)+2)*meta.point, 10*step, 2*spread)
    sl=round_tick((bid-buffer if d==1 else ask+buffer),step,d==-1)
    dist=d*(entry-sl)
    tp=round_tick(entry+d*2*dist,step,d==1)
    require(num(sl,True) and num(tp,True) and dist>0, 'Cannot construct valid synthetic test levels.')
    return entry,sl,tp,dist


def dynamic_exit(mt5,plan):
    return (getattr(mt5,'jarvis_bound',False) and getattr(mt5,'who',())[2:]==(0,)
            and plan.get('entry_kind')=='demo-complete' and plan.get('model') in ('jarvis6','jarvis7')
            and plan.get('tp')==0)


class QuoteCostBlocked(Blocked):
    """A quote-sensitive spread or reward check failed before submission."""


def measure(mt5,a,meta,symbol,d,bid,ask,sl,tp,volume,reference,dist,*,dynamic=False,minimum_rr=MIN_RR):
    if dynamic:
        require(getattr(mt5,'jarvis_bound',False) and mt5.who[2]==0 and tp==0,'Invalid dynamic exit.')
    entry=ask if d==1 else bid; close_side=bid if d==1 else ask
    require(num(entry,True) and num(sl,True) and (dynamic or num(tp,True)) and num(dist,True), 'Invalid price levels.')
    gap=max(meta.trade_stops_level,meta.trade_freeze_level)*meta.point
    require(d*(close_side-sl)>0 and d*(close_side-sl)+1e-10>=gap and (dynamic or (d*(tp-close_side)>0 and d*(tp-close_side)+1e-10>=gap)),
            f'Current quote violates protective stop/target distances. (bid {bid}, ask {ask}, SL {sl}, TP {tp}, minimum gap {gap:g})')
    require(d*(entry-sl)>0 and (dynamic or d*(tp-entry)>0), f'Entry is outside the test stop/target range. (entry {entry}, SL {sl}, TP {tp})')
    if not (ask-bid) <= .5*dist+1e-10:
        raise QuoteCostBlocked(f'Spread exceeds 50% of the original stop distance. (actual {ask-bid:.6g}, maximum {.5*dist:.6g})')
    require(abs(entry-reference) <= .05*dist+1e-10, 'Quote moved beyond the confirmed 5% stop-distance envelope. Prepare a new ticket.')
    rr=None if dynamic else d*(tp-entry)/(d*(entry-sl))
    if not dynamic and not rr>=minimum_rr-1e-9:
        raise QuoteCostBlocked(f'Remaining gross R:R below {minimum_rr:g}R. (available {rr:.5g}R at {entry}, SL {sl}, TP {tp})')
    typ=mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL
    worst=reference+d*.05*dist
    require(d*(worst-sl)>0,'Invalid preview risk envelope.')
    # Calculate at the current price and at the worst pre-submit allowed price.
    p=mt5.order_calc_profit(typ,symbol,volume,entry,sl)
    pw=mt5.order_calc_profit(typ,symbol,volume,worst,sl)
    margin=mt5.order_calc_margin(typ,symbol,volume,entry)
    free=getattr(a,'margin_free',None)
    require(num(p) and p<0 and num(pw) and pw<0,'Broker stop-loss calculation unavailable.')
    risk=max(-p,-pw)+RESERVE
    require(num(risk,True), 'Invalid calculated stop risk.')
    if (bound_demo(mt5) or bound_real(mt5)) and identity(a)==mt5.who:
        require(num(margin) and margin>=0 and num(free,True) and margin<=free,
                'Insufficient or unavailable broker free margin.')
    else:
        require(risk<=RISK+1e-9, f'Minimum lot estimated risk ${risk:.2f} exceeds $10 test cap. Choose another instrument.')
        require(num(margin) and margin>=0 and num(free,True) and margin<=min(free,MARGIN_CAP), 'Margin exceeds available demo margin or $100 technical test margin cap.')
    return dict(entry=entry,bid=bid,ask=ask,spread=ask-bid,remaining_rr=rr,estimated_stop_loss=-p,
                estimated_envelope_risk=risk,estimated_margin=margin)


def prepare(mt5,state,expected,symbol,d,tag,magic,tid=None,sid=None,prior=None):
    require(type(d) is int and d in (-1,1),'Invalid direction.')
    a,t,s = guard(mt5,state,expected,tid,sid,trading=True,flat=True)
    meta,fill=contract(mt5,symbol,d)
    bid,ask,raw=live_quote(mt5,state,symbol)
    if prior is None:
        reference,sl,tp,dist=levels(meta,bid,ask,d)
    else:
        require(prior['symbol']==symbol and prior['d']==d and prior['volume']==meta.volume_min and
                prior['tick_size']==meta.trade_tick_size and prior['fill_policy']==fill and prior['execution_mode']==meta.trade_exemode,
                'Contract or order parameters changed; prepare a fresh ticket.')
        reference,sl,tp,dist=(prior[k] for k in ('reference','sl','tp','original_stop_distance'))
    volume=meta.volume_min
    measures=measure(mt5,a,meta,symbol,d,bid,ask,sl,tp,volume,reference,dist)
    deviation=int(math.floor(.05*dist/meta.point))
    req=dict(action=mt5.TRADE_ACTION_DEAL,symbol=symbol,volume=volume,type=mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL,
             sl=sl,tp=tp,deviation=max(0,deviation),magic=magic,comment=tag,type_time=mt5.ORDER_TIME_GTC,type_filling=fill)
    if meta.trade_exemode != 2: req['price']=measures['entry']
    plan=dict(symbol=symbol,d=d,volume=volume,reference=reference,sl=sl,tp=tp,original_stop_distance=dist,
              tick_size=meta.trade_tick_size,fill_policy=fill,execution_mode=meta.trade_exemode,raw_quote_time=raw,**measures)
    same_demo(mt5,expected,terminal_identity(t))
    check=mt5.order_check(req)
    require(check is not None,'Broker order_check returned no result. No order sent.')
    rc=getattr(check,'retcode',None)
    require(rc==0,f'Broker order_check failed: retcode={rc}. No order sent.')
    return plan,req,terminal_identity(t),s


def public_result(result):
    if result is None: return None
    fields=('retcode','deal','order','volume','price','bid','ask','request_id','retcode_external')
    return {k:getattr(result,k,None) if num(getattr(result,k,None)) else None for k in fields}


def submit_once(mt5,path,record,request,expected,tid,verify):
    require(not path.exists(),'A previous attempt is recorded. Use CHECK_DEMO_ORDER.bat; no new send permitted.')
    verify()  # Last read-only guard before latching.
    latch(path,record)
    # Recheck demo/terminal immediately before the single send call. No retries even on timeout.
    try:
        a,t=same_demo(mt5,expected,tid)
        require(getattr(t,'trade_allowed',None) is True and getattr(t,'tradeapi_disabled',None) is False and
                getattr(a,'trade_allowed',None) is True and getattr(a,'trade_expert',None) is True,'Trade permission changed; no order sent.')
        ps,os_=mt5.positions_get(),mt5.orders_get()
        require(ps is not None and os_ is not None and not ps and not os_,'Position/order state changed; no order sent.')
        same_demo(mt5,expected,tid)
    except Exception as e:
        record['send_state']='NOT_SENT_FINAL_GUARD_FAILED'; record['send_error']=type(e).__name__
        atomic(path,record); return record
    try:
        require(type(mt5).__module__=='test_demo_execution' and type(mt5).__name__=='FakeMT5', 'Direct terminal sends disabled')
        result=mt5.order_send(request)
        record['send_result']=public_result(result)
        record['send_state']='BROKER_RESPONSE' if result is not None else 'UNKNOWN_NO_RESPONSE'
    except BaseException as e:
        record['send_state']='UNKNOWN_SEND_EXCEPTION'; record['send_error']=type(e).__name__
    # Persist before any reconciliation. The latch survives an exception or crash.
    atomic(path,record)
    return record


def matched(obj,record):
    if getattr(obj,'symbol',None)!=record['plan']['symbol']: return False
    res=record.get('send_result') or {}
    order=res.get('order'); deal=res.get('deal')
    return (getattr(obj,'magic',None)==record['magic'] or
            (bool(order) and order in (getattr(obj,'order',None),getattr(obj,'ticket',None),getattr(obj,'identifier',None))) or
            (bool(deal) and deal==getattr(obj,'ticket',None)))


def deal_data(x):
    fields=('ticket','order','position_id','time','time_msc','entry','type','volume','price','profit','commission','swap','fee','reason')
    return {k:getattr(x,k,None) if num(getattr(x,k,None)) else None for k in fields}


def reconcile(mt5,record,expected,tid,*,on_position=None):
    same_demo(mt5,expected,tid)
    p,o=mt5.positions_get(),mt5.orders_get()
    require(p is not None and o is not None,'Cannot verify broker position/order state.')
    t0=datetime.fromtimestamp(record['attempt_epoch']-86400,timezone.utc)
    t1=datetime.fromtimestamp(time.time()+86400,timezone.utc)
    h=mt5.history_deals_get(t0,t1)
    require(h is not None,'Broker deal history unavailable. Check MT5 manually; rerun report.')
    own=[x for x in h if matched(x,record) and getattr(x,'entry',None)==0 and getattr(x,'position_id',0)>0]
    ids={x.position_id for x in own}
    opened=[x for x in p if matched(x,record) or getattr(x,'identifier',None) in ids]
    ids.update(getattr(x,'identifier',None) for x in opened if getattr(x,'identifier',0)>0)
    pending=[x for x in o if matched(x,record)]
    out=dict(status='UNCONFIRMED_NO_MATCHING_FILL',position_ids=sorted(ids),matched_pending_orders=[x.ticket for x in pending],
             broker_positions_total=len(p),broker_orders_total=len(o),positions=[],deals=[],recorded_net_pnl_usd=None)
    deals=[]; history_complete=True
    for pid in sorted(ids):
        items=mt5.history_deals_get(position=pid)
        if items is None or not items: history_complete=False
        else: deals.extend(items)
    dedup={x.ticket:x for x in deals}; deals=sorted(dedup.values(),key=lambda x:(getattr(x,'time_msc',0),x.ticket))
    out['deals']=[deal_data(x) for x in deals]
    # Use this exact immutable MT5 reading for external edits and risk validation.
    if on_position is not None and len(opened)==1 and not pending:
        on_position(opened[0])
    plan=record['plan']; d=plan['d']; eps=plan['tick_size']/2
    for x in opened:
        data={k:getattr(x,k,None) for k in ('ticket','identifier','type','volume','price_open','sl','tp','price_current')}
        trailed=(getattr(mt5,'jarvis_bound',False) and record.get('verified_sl')==plan['sl']
                 and record.get('ticket')==data['ticket'] and record.get('identifier')==data['identifier'])
        dynamic=dynamic_exit(mt5,plan) and data["tp"]==0
        valid=(data['type']==(0 if d==1 else 1) and num(data['volume'],True) and data['volume']<=plan['volume']+1e-9 and
               num(data['price_open'],True) and num(data['sl'],True) and (dynamic or num(data['tp'],True)) and
               abs(data['sl']-plan['sl'])<=eps and abs(data['tp']-plan['tp'])<=eps and
               (trailed or d*(data['price_open']-data['sl'])>0) and (dynamic or d*(data['tp']-data['price_open'])>0))
        data['sl_tp_verified']=valid
        risk=None
        if valid:
            loss=mt5.order_calc_profit(mt5.ORDER_TYPE_BUY if d==1 else mt5.ORDER_TYPE_SELL,plan['symbol'],data['volume'],data['price_open'],data['sl'])
            if num(loss) and (loss<0 or trailed): risk=max(0,-loss)+RESERVE
        data['estimated_fill_risk_usd']=risk
        data['risk_verified']=num(risk) and (bound_demo(mt5) or configured_real(mt5) or risk<=RISK+1e-9)
        out['positions'].append(data)
    if pending:
        out['status']='PENDING_OR_UNCERTAIN_MANUAL_REVIEW'
        # A broker SL/TP can appear in orders_get before its exit deal is visible.
        if (len(pending)==len(o)==len(opened)==1 and (bound_demo(mt5) or configured_real(mt5))
                and record.get('entry_tickets') and not record.get('pending_action')):
            # A last-second edit can differ from the saved levels. Only a fully
            # verified exit deal can clear this pending state, never an open position.
            order, pos = pending[0], opened[0]
            reason = getattr(order,'reason',None)
            if (reason is not None and reason in (getattr(mt5,'ORDER_REASON_SL',None),getattr(mt5,'ORDER_REASON_TP',None))
                    and pos.ticket==record.get('ticket') and pos.identifier==record.get('identifier')==getattr(order,'position_id',None)
                    and pos.symbol==plan['symbol']==order.symbol and pos.magic==record['magic']==order.magic
                    and getattr(order,'type',None)==1-pos.type
                    and 0 < pos.volume <= plan['volume'] and getattr(order,'volume_initial',None)==pos.volume):
                out['settling_exit']=order.ticket
    elif opened:
        out['status']='OPEN_PROTECTED' if len(opened)==1 and all(x['sl_tp_verified'] and x['risk_verified'] for x in out['positions']) else 'OPEN_PROTECTION_OR_RISK_UNVERIFIED'
    elif ids and history_complete:
        ins=[x for x in deals if x.entry==0 and x.type==(0 if d==1 else 1)]
        exits=[x for x in deals if x.entry in (1,3) and x.type==(1 if d==1 else 0)]
        # Refuse a final PnL if there was a reversal, added entry, partial exit or missing history.
        pure=bool(ins) and bool(exits) and all(matched(x,record) for x in ins) and all(x in ins or x in exits for x in deals)
        v_in=sum(x.volume for x in ins); v_out=sum(x.volume for x in exits)
        fields=('profit','commission','swap','fee')
        if pure and num(v_in,True) and num(v_out,True) and abs(v_in-v_out)<=1e-8 and v_in<=plan['volume']+1e-9 and all(num(getattr(x,k,None)) for x in deals for k in fields) and all(num(getattr(x,'price',None),True) and num(getattr(x,'volume',None),True) for x in deals):
            out.update(status='CLOSED_VERIFIED',entry_vwap=sum(x.price*x.volume for x in ins)/v_in,
                       exit_vwap=sum(x.price*x.volume for x in exits)/v_out,filled_volume=v_in,
                       recorded_net_pnl_usd=sum(getattr(x,k) for x in deals for k in fields),
                       pnl_scope='Recorded linked deals only; separately booked fees may not be captured.')
        else: out['status']='CLOSED_OR_CHANGED_HISTORY_UNVERIFIED'
    elif record.get('send_state')=='NOT_SENT_FINAL_GUARD_FAILED': out['status']='NOT_SENT_FINAL_GUARD_FAILED'
    elif (record.get('send_result') or {}).get('retcode') not in (None,10008,10009,10010):
        out['status']='BROKER_REPORTED_NON_SUCCESS_NO_MATCHING_FILL'
    same_demo(mt5,expected,tid)
    return out


def report_base(expected):
    return dict(version=VERSION,stage='04-supervised-demo-order',asof_ist=stamp(),demo_account_ending=str(expected[0])[-4:],
                server=expected[1],automatic_trading=False,actual_demo_order_possible=True,planned_risk_cap_usd=RISK,margin_cap_usd=MARGIN_CAP,cost_reserve_usd=RESERVE,
                notes=['Synthetic technical test, not a strategy signal.','Market execution, gaps and slippage can exceed estimates.','No automatic close or retry.'])


def output_report(folder,expected,record=None,result=None,error=None,preview=None,quiet=False):
    report=report_base(expected)
    if preview is not None: report['preview']=preview
    if record is not None:
        report.update(attempt_id=record['tag'],attempted_ist=record['attempt_ist'],send_state=record['send_state'],
                      broker_result=record.get('send_result'),send_error=record.get('send_error'),ticket=record['plan'])
    if result is not None: report['reconciliation']=result
    if error: report['error']=error
    atomic(folder/'DEMO_EXECUTION_REPORT.json',report)
    if quiet:return report
    print(json.dumps(report,indent=2,allow_nan=False)); print('\nReport: demo_execution/DEMO_EXECUTION_REPORT.json')


def run(mt5,root,mode,read=read_scanner,ask=input):
    expected,path=config(root)
    folder=root/'demo_execution'; folder.mkdir(exist_ok=True)
    attempt=folder/'DEMO_ATTEMPT.json'
    record=None; preview=None; init=False; tid=None
    try:
        # Report mode is read-only; use same lock to avoid racing a send/report.
        with exclusive_shadow_lock(root):
            if mode=='send':
                require(not attempt.exists(),'One-shot test already attempted. Run CHECK_DEMO_ORDER.bat; do not delete the receipt.')
                shadow_idle(root)
            init=bool(mt5.initialize(path,timeout=10000) if path else mt5.initialize(timeout=10000))
            require(init,'Cannot attach to the configured MT5 terminal.')
            a,t=same_demo(mt5,expected); tid=terminal_identity(t)
            if mode=='report':
                require(attempt.exists(),'No broker send attempt recorded yet. Run START_DEMO_ORDER.bat first.')
                prior=load(attempt)
                require(prior.get('account')==list(expected) and prior.get('terminal_id')==list(tid),'Receipt belongs to a different account/terminal. No broker queries for it.')
                record=prior
                result=reconcile(mt5,record,expected,tid)
                output_report(folder,expected,record,result); return 0
            s=read(); _,_,sid=guard(mt5,s,expected,tid,trading=True,flat=True)
            syms=sorted(k for k,r in (s.get('symbols') or {}).items() if fresh_row(r))
            require(syms,'No fresh LIVE markets. Wait for active data.')
            print('ONE-SHOT ELEFIN DEMO ORDER TEST - NOT A STRATEGY SIGNAL')
            print('Account:',expected[0],expected[1],' | Minimum lot only | $10 estimated risk cap | $100 margin cap')
            print('Do not switch accounts, place other trades, or run other EAs during this test.')
            print('Fresh instruments:',', '.join(syms))
            symbol=ask('Type exact symbol (or Enter to cancel): ').strip()
            if not symbol: return 0
            require(symbol in syms,'Choose an exact LIVE symbol from the list.')
            side=ask('Type BUY or SELL for the technical test (or Enter to cancel): ').strip().upper()
            if not side: return 0
            require(side in ('BUY','SELL'),'Invalid side.')
            d=1 if side=='BUY' else -1
            tag='AURD04-'+secrets.token_hex(5); magic=40000000+secrets.randbelow(1000000000)
            preview,req,_,_=prepare(mt5,read(),expected,symbol,d,tag,magic,tid,sid)
            print('\nPREVIEW ONLY - synthetic test levels, broker order_check passed (retcode 0).')
            print(f"{symbol} {side} | {preview['volume']:g} lots | Estimated entry {preview['entry']:g}")
            print(f"SL {preview['sl']:g} | TP {preview['tp']:g} | Spread {preview['spread']:g}")
            print(f"Estimated stop loss ${preview['estimated_stop_loss']:.2f} | Risk envelope incl. reserve ${preview['estimated_envelope_risk']:.2f} | Margin ${preview['estimated_margin']:.2f}")
            print('Entry is an estimate; market execution may slip beyond the pre-send price envelope.')
            print('If SL/TP or risk cannot be verified after a fill, check MT5 and manually close the demo position promptly.')
            phrase=f'SEND DEMO {symbol} {side}'
            started=time.monotonic(); answer=ask('To submit ONE demo order, type exactly '+phrase+' (anything else cancels): ').strip()
            if answer!=phrase:
                output_report(folder,expected,preview=preview,error='Cancelled by user; no order sent.'); return 0
            require(time.monotonic()-started<=CONFIRM_SECONDS,'Confirmation expired. Prepare a fresh preview; no order sent.')
            record=dict(version=VERSION,tag=tag,magic=magic,account=list(expected),terminal_id=list(tid),
                        attempt_epoch=time.time(),attempt_ist=stamp(),plan=preview,send_state='SEND_ATTEMPTED_OR_UNKNOWN',send_result=None)
            # Rebuild the executable request from the newest verified snapshot using
            # the same confirmed SL/TP and volume. Never widen stops or change side.
            # Run order_check again before recording the one-shot send latch.
            def verify():
                shadow_idle(root)
                require(time.monotonic()-started<=CONFIRM_SECONDS,'Confirmation expired; no order sent.')
                plan,checked,_,_=prepare(mt5,read(),expected,symbol,d,tag,magic,tid,sid,prior=preview)
                require(time.monotonic()-started<=CONFIRM_SECONDS,'Confirmation expired; no order sent.')
                req.clear(); req.update(checked)
                record.update(plan=plan,attempt_epoch=time.time(),attempt_ist=stamp())
            record=submit_once(mt5,attempt,record,req,expected,tid,verify)
            # Read-only reconciliation; no additional submission, even if response is uncertain.
            result=None
            for i in range(3):
                if i: time.sleep(1)
                result=reconcile(mt5,record,expected,tid)
                if result['status'] in ('OPEN_PROTECTED','OPEN_PROTECTION_OR_RISK_UNVERIFIED','CLOSED_VERIFIED','PENDING_OR_UNCERTAIN_MANUAL_REVIEW'): break
            output_report(folder,expected,record,result)
            print('\nInspect MT5 Trade and History now. No further orders will be sent by this tool.')
            if result['status']!='OPEN_PROTECTED' and result['status']!='CLOSED_VERIFIED':
                print('ATTENTION: broker fill/protection not fully verified. Inspect MT5 Trade and History immediately. Close any unprotected test position manually, and cancel any residual order. Never retry blindly.')
            else:
                print('If open, verify SL/TP and manually close the test position when ready. Then run CHECK_DEMO_ORDER.bat.')
            return 0
    except (Exception,KeyboardInterrupt) as e:
        if attempt.exists():
            try:
                prior=load(attempt)
                if prior.get('account')==list(expected) and tid is not None and prior.get('terminal_id')==list(tid): record=prior
            except Exception: pass
        if not attempt.exists(): record=None
        msg=str(e) if isinstance(e,Blocked) else type(e).__name__
        output_report(folder,expected,record=record,error=msg,preview=preview)
        print('Check MT5 manually if an attempt receipt exists. No automatic retry.')
        return 1
    finally:
        if init:
            try: mt5.shutdown()
            except Exception: pass


def main():
    raise SystemExit('Use the Trading_jarvis guarded launcher. Direct trading disabled.')
    if sys.argv[1:] not in (['--send'],['--report']):
        print('Use START_DEMO_ORDER.bat or CHECK_DEMO_ORDER.bat.'); return 1
    try:
        import MetaTrader5 as mt5
        return run(mt5,ROOT,'send' if sys.argv[1]=='--send' else 'report')
    except Exception as e:
        print('BLOCKED:',str(e) if isinstance(e,Blocked) else type(e).__name__)
        return 1


if __name__=='__main__':
    raise SystemExit(main())
