"""Read-only replay of the 27 unmatched Jarvis DEMO entry groups, 13-17 Dec 2026."""
from pathlib import Path
import sqlite3, json, sys, csv, re, urllib.request, time
from datetime import datetime,timezone,timedelta
from collections import Counter
import numpy as np
import MetaTrader5 as mt
root=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(root))
from safety import donchian_levels,broker,Blocked
out=root/'backtests'/'missed_27'
out.mkdir(exist_ok=True)
db=sqlite3.connect(next(root.glob('data/93b1a0*/journal.db')).as_uri()+'?mode=ro',uri=True)
desk=json.load(urllib.request.urlopen('http://127.0.0.1:8790/api/desk',timeout=6))
assert desk['mode']=='DEMO' and desk['key'].startswith('93b1a0')
settings=desk['watch']['models']
cases=[x for x in csv.DictReader(open(root/'DEMO-rejection-audit.csv',encoding='utf-8-sig')) if x['Type']=='rejected' and not x['Entry type']]
assert len(cases)==27
receipts={}
for raw, in db.execute("select payload from intents where json_extract(payload,'$.send_state')='FINAL_QUOTE_NOT_SENT'"):
    r=json.loads(raw);p=r['plan']
    receipts[p['symbol'],p['model'],p['signal_key'],p['d']]=r
def ist(ms):
    return datetime.fromtimestamp(ms/1000-7200,timezone(timedelta(hours=5,minutes=30))).isoformat(sep=' ',timespec='milliseconds')[:-6]
def ticks(s,t,end):
    path=out/f'{s}-{t}-{end}.npz'
    if path.exists():return np.load(path)['ticks']
    z=mt.copy_ticks_range(s,int(t),int(end),mt.COPY_TICKS_ALL)
    if z is None:raise RuntimeError((s,mt.last_error()))
    z=z[(z['bid']>0)&(z['ask']>=z['bid'])]
    a=np.column_stack([z['time_msc'],z['bid'],z['ask']])
    if len(a):np.savez_compressed(path,ticks=a)
    return a
def trade(s,d,stamp,entry,sl0,tp0,k,meta,step=0,delay=0):
    tick=meta.trade_tick_size
    gap=max(meta.trade_stops_level,meta.trade_freeze_level)*meta.point
    rec=dict(plan=dict(entry_kind='demo-complete',model=k,d=d,sl=sl0,tp=tp0,tick_size=tick),target_verified=True)
    sl,tp=sl0,tp0
    high=entry
    next_update=stamp+step
    last=stamp
    n=0
    for chunk in range(int(stamp/1000),cutoff,21600):
        data=ticks(s,chunk,min(chunk+21599,cutoff))
        for ms,bid,ask in data:
            if ms<=stamp:continue
            mark=float(bid if d==1 else ask)
            last=ms
            if d*(mark-sl)<=1e-10 or d*(mark-tp)>=-1e-10:
                stopped=d*(mark-sl)<=1e-10
                price=round(float(mark if stopped else tp),meta.digits)
                pnl=(price-entry)*d*meta.volume_min*meta.trade_contract_size
                if meta.currency_profit!='USD':pnl/=ask if pnl>0 else bid
                return dict(exit_IST=ist(ms),exit_price=price,exit_reason=('Initial SL' if sl==sl0 else 'Trailing SL') if stopped else 'TP',
                    USD=round(pnl,2),R=round((price-entry)*d/abs(entry-sl0),3),final_SL=sl,final_TP=tp,changes=n,peak_R=round(d*(high-entry)/abs(entry-sl0),3))
            improved=d*(mark-high)>0
            if improved:high=mark
            if (step and ms<next_update) or (not step and not improved):continue
            next_update=ms+step
            if d*(high-entry)<abs(entry-sl0)-1e-9:continue
            a,b,_=donchian_levels(rec,entry,high,sl,tp)
            if (a,b)!=(sl,tp) and min(d*(mark-a),d*(b-mark))>=max(gap,tick)-1e-10:
                sl,tp=a,b;n+=1
    return dict(exit_reason='Unresolved',exit_IST=ist(last))
def run(x,late=False):
    i=int(x['Event IDs'].split()[0])
    at,s,k,raw=db.execute('select at,symbol,model,context from events where id=?',(i,)).fetchone()
    z=json.loads(raw)
    q=z.get('market',z)['quote']
    m=z.get('candidate') or next(v for v in z['models'] if v['model']==k)
    d=m['d']
    assert (s,m['key'],d)==(x['Symbol'],x['Setup key'],int(x['Direction']))
    a=settings.get(k,{})
    scope='Retired / legacy' if not a else 'Auto OFF' if not a['auto'] else 'Enabled'
    row=dict(id=i,first_IST=x['First seen IST'],symbol=s,model=k,strategy=x['Strategy'],side='BUY' if d>0 else 'SELL',old_reasons=x['Reasons'],switch=scope)
    def block(reason):
        return dict(row,execution_replay=reason,current_config=reason if scope=='Enabled' else scope)
    if q['review_required']:return block('Asset review')
    if x['Reasons']=='Hedge':return block('Opposite position not profitable')
    meta=mt.symbol_info(s)
    tick=meta.trade_tick_size
    assert abs(tick-q['min_tick'])<1e-10 and meta.volume_min==.01
    sl=broker.round_tick(m['sl'],tick,d==-1)
    dist=d*(m['entry']-m['sl'])
    gap=max(meta.trade_stops_level,meta.trade_freeze_level)*meta.point
    start=q['raw_time']
    end=m['signal_t']+300
    rr=receipts.get((s,k,m['key'],d))
    if rr:
        start=int(rr['attempt_epoch'])+7200
    prices=ticks(s,start-3,end)
    if not len(prices):return block('Missing ticks')
    if rr:
        val=float(re.search(r'R at ([0-9.]+),',rr['reason'])[1])
        idx=np.flatnonzero((abs(prices[:,2 if d==1 else 1]-val)<1e-8)&(prices[:,0]>=(start-1)*1000))
        assert len(idx), (i,val)
        j=min(idx,key=lambda n:abs(prices[n,0]-(rr['attempt_epoch']+7200)*1000))
        assert abs(prices[j,0]-(rr['attempt_epoch']+7200)*1000)<5000
        row['source']='Final validation price'
    else:
        idx=np.flatnonzero((abs(prices[:,1]-q['bid'])<1e-8)&(abs(prices[:,2]-q['ask'])<1e-8)&(prices[:,0]//1000==start))
        j=int(idx[-1]) if len(idx) else int(np.searchsorted(prices[:,0],start*1000))
        row['source']='Recorded quote' if len(idx) else 'Next historical tick'
    if late:
        j=max(j,int(np.searchsorted(prices[:,0],(at+7200)*1000)))
    row.update(spread_limit=round(.5*dist,9),SL=sl)
    reasons=Counter()
    for ms,bid,ask in prices[j:]:
        if ms//1000>end:break
        price=float(ask if d==1 else bid)
        close=bid if d==1 else ask
        if rr and abs(price-rr['plan']['reference'])>.05*dist+1e-10:
            return block('Drift')
        try:
            tp=broker.four_r_target(price,sl,d,tick) if k=='jarvis7' else broker.demo_target(price,sl,d,tick,m['tp'])
        except Blocked:
            reasons['Target passed or SL crossed']+=1;continue
        if ask-bid>.5*dist+1e-10:
            reasons['Spread']+=1;continue
        if min(d*(close-sl),d*(tp-close)) < max(gap,tick)-1e-10:
            reasons['Broker distance']+=1;continue
        if d*(tp-price)<(4-1e-9)*d*(price-sl):
            reasons['RR']+=1;continue
        row.update(execution_replay='Pass',current_config='Pass' if scope=='Enabled' else scope,entry_IST=ist(ms),spread=round(ask-bid,9),entry=price,TP=tp,lot=meta.volume_min)
        for delay in (0,3000,10000):
            result=trade(s,d,ms,price,sl,tp,k,meta,delay)
            if delay==0:row.update(result)
            else:row[f'USD_{delay//1000}s']=result.get('USD')
        row['opposing_mark']=float(close)
        row['USD_at_stop_level']=round((row['final_SL']-price)*d*meta.volume_min*meta.trade_contract_size/(row['exit_price'] if meta.currency_profit!='USD' else 1),2)
        return row
    return block(' / '.join(reasons) or 'No quote')
assert mt.initialize()
try:
    acc=mt.account_info()
    assert acc.trade_mode==mt.ACCOUNT_TRADE_MODE_DEMO and acc.currency=='USD'
    cutoff=min(int(time.time())+7200,1797541200)
    rows=[]
    for x in cases:
        r=run(x);rows.append(r)
        print(r['id'],r['symbol'],r['execution_replay'],r.get('USD'),r.get('exit_reason'),flush=True)
    def combine(entries):
        held={}
        for r in entries:
            r['combined']=r['execution_replay']
            if r['execution_replay']!='Pass':continue
            prior=held.get(r['symbol'])
            if prior and prior['exit_IST']>r['entry_IST'] and prior['side']!=r['side']:
                mark=r['entry']
                profit=(mark-prior['entry'])*(1 if prior['side']=='BUY' else -1)
                assert profit<=0,(prior,r)
                r['combined']='Opposing losing position '+str(prior['id'])
            else:
                held[r['symbol']]=r
    combine(rows)
    late_rows=[run(x,True) for x in cases]
    combine(late_rows)
    for r,l in zip(rows,late_rows):
        r['next_tick_result']=l['combined']
        r['next_tick_USD']=l.get('USD') if l['combined']=='Pass' else None
        if r['combined']=='Pass':
            print('combined',r['id'],r['USD'],r['USD_at_stop_level'],r['next_tick_USD'])
    print('next tick',[(l['id'],l['USD']) for l in late_rows if l['combined']=='Pass'])
    with open(out/'results.csv','w',newline='',encoding='utf-8-sig') as f:
        w=csv.DictWriter(f,fieldnames=list(dict.fromkeys(k for r in rows for k in r)))
        w.writeheader();w.writerows(rows)
    for mode in ['current_config','execution_replay','combined']:
        selected=[r for r in rows if r[mode]=='Pass']
        print(mode,len(selected), Counter(r[mode] for r in rows),[round(sum(r[key] for r in selected),2) for key in ('USD','USD_3s','USD_10s')])
finally:mt.shutdown()

