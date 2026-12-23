from common import *
import csv,collections
from playbook.models import aggregate
from playbook.feed import Bar
models={'five':'Personal Five-Star','course15':'Simplified 15m','course4h':'4H / 15m','flip':'Flip + Sweep','volume':'BOS Volume','sniper':'Sniper Entry','mm':'Market Maker','ifvg':'Sweep + iFVG / Breaker','wyckoff':'Wyckoff + SMT','jarvis4':'London ORB','jarvis7':'Donchian'}
N=(end-start)//60
def stamp(t):
 return dt.datetime.fromtimestamp(t-offset+19800,dt.timezone.utc).strftime('%Y-%m-%d %H:%M')
def csvfile(name,rows):
 with (here/(name+'.csv')).open('w',newline='',encoding='utf-8-sig') as f:
    w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
def stats(trades,curve):
 y=np.r_[0,curve];dd=(np.maximum.accumulate(y)-y).max()
 gross=sum(p['USD'] for p in trades if p['USD']>0)
 loss=sum(p['USD'] for p in trades if p['USD']<0)
 assert abs(y[-1]-gross-loss)<.001
 return dict(trades=len(trades),wins=sum(p['USD']>0 for p in trades),losses=sum(p['USD']<0 for p in trades),win_pct=round(100*sum(p['USD']>0 for p in trades)/len(trades),2) if trades else None,gross_win=round(gross,2),gross_loss=round(loss,2),net_USD=round(gross+loss,2),max_DD_USD=round(float(dd),2),PF=round(-gross/loss,2) if loss else None,week_net=[round(float(y[i*10080]-y[(i-1)*10080]),2) for i in range(1,5)])
def run():
 print(stamp(start),stamp(end))
 pairs=[];byasset=[];bystrategy=[];ledger=[];skips=[];quality=[];curves={};signals=[]
 for s,a in meta['assets'].items():
    raw=load(s);m=[b for b in raw['1m'] if start<=b['t']<end]
    idx={b['t']:i for i,b in enumerate(m)}
    assert len(idx)==len(m) and all(b['sp']>=0 and b['l']<=min(b['o'],b['c'])<=max(b['o'],b['c'])<=b['h'] for b in m)
    stamps=np.array([(b['t']-start)//60 for b in m]);assert np.all(np.diff(stamps)>0)
    bars=[Bar(b['t']-offset,b['o'],b['h'],b['l'],b['c'],b['v'],b['sp']) for b in raw['5m']]
    dc={}
    for tf in (15,60):
        ab=aggregate(bars,tf*60)
        dc[tf]={b.t+tf*60+offset:(max(x.h for x in ab[i-20:i])+min(x.l for x in ab[i-20:i]))/2 for i,b in enumerate(ab) if i>=20}
    mult=a['size']*a['lot']
    assert a['lot']==.01 and (a['profit']=='USD' or s.startswith('USD'))
    def pnl(p):return (p-entry)*d*mult/(1 if a['profit']=='USD' else p)
    active={k:np.zeros(len(m)+1) for k in models}
    rows=sorted(json.loads((here/(s+'.smc')).read_text())+json.loads((here/(s+'.rev')).read_text()),key=lambda x:x[1])
    rows=[row for row in rows if row[0]!="jarvis5"]  # archived scans
    twin=ie.resolve_twin(s,meta['assets'],cfg)[0]
    quality.append(dict(symbol=s,first_IST=stamp(m[0]['t']),last_IST=stamp(m[-1]['end']),M1=len(m),median_spread_points=round(float(np.median([b['sp'] for b in m]))/a['point'],2),SMT_twin=twin or 'None',lot=a['lot'],contract=a['size'],signals=len(rows)))
    for key,t,d,sl,tp,tf,first in rows:
        assert key in models and start<=t<end and d in (1,-1) and sl and (tp or key=='jarvis7')
        rec=dict(symbol=s,strategy=models[key],side='BUY' if d==1 else 'SELL',entry_IST=stamp(t),tf_minutes=tf or {'five':1,'sniper':1,'volume':5,'flip':5,'course15':15,'course4h':15}[key])
        if t not in idx:
            skips.append(dict(**rec,reason='No immediate M1 open'));continue
        i=idx[t];b=m[i];entry=b['o']+(b['sp'] if d==1 else 0)
        liquidation=b['o']+(b['sp'] if d<0 else 0)
        if d*(liquidation-sl)<=0 or (tp and d*(tp-entry)<=0) or first and d*(first-entry)<=0:
            skips.append(dict(**rec,reason='Outside signal levels'));continue
        stop=sl;trail=False;last=0;curve=active[key]
        for j in range(i,len(m)):
            bar=m[j];sp=bar['sp'] if d<0 else 0
            low,high,cl,op=bar['l']+sp,bar['h']+sp,bar['c']+sp,bar['o']+sp
            worst,best=(low,high) if d==1 else (high,low)
            exit_price=cl;why=None
            if d*(worst-stop)<=0:
                exit_price=op if d*(op-stop)<0 else stop
                why='BE stop' if trail else 'SL'
            elif tp and d*(best-tp)>=0:
                exit_price=tp;why='TP'
            elif key=='jarvis7':
                if d*(best-first)>=0:trail=True;stop=entry
                mid=dc[tf].get(bar['end'])
                if mid is not None and trail and d*(cl-mid)<0:why='Midpoint'
            if j==len(m)-1 and not why:why='End mark'
            value=pnl(exit_price)
            curve[j]+=value-last;last=value
            if why:break
        ledger.append(dict(**rec,exit_IST=stamp(m[j]['end']),lot=a['lot'],entry=round(entry,8),SL=round(sl,8),TP=round(tp,8) if tp else '',exit=round(exit_price,8),reason=why,USD=round(value,8),R=round(value/abs(pnl(sl)),4),spread=round(b['sp'],8)))
    for k in models:
        changes=np.zeros(N);changes[stamps]=active[k][:-1];curves[s,k]=changes.cumsum()
        trades=[p for p in ledger if p['symbol']==s and p['strategy']==models[k]]
        pairs.append(dict(symbol=s,strategy=models[k],**stats(trades,curves[s,k])))
    print(s,len(rows),len([p for p in ledger if p['symbol']==s]))
 allrows=[]
 for title,keys in [('All',list(curves))]+[(models[k],[pair for pair in curves if pair[1]==k]) for k in models]+[(s,[pair for pair in curves if pair[0]==s]) for s in meta['assets']]:
    trades=[p for p in ledger if title in ('All',p['symbol'],p['strategy'])]
    series=sum(curves[pair] for pair in keys)
    stat=stats(trades,series)
    if title=='All':overall=stat
    elif title in meta['assets']:byasset.append(dict(symbol=title,**stat))
    else:bystrategy.append(dict(strategy=title,**stat))
    allrows.append([title,[round(float(v),2) for v in np.r_[0,series[1439::1440]]]])
 ledger.sort(key=lambda x:x['entry_IST'])
 for name,data in [('trades',ledger),('strategies',bystrategy),('symbols',byasset),('matrix',pairs),('coverage',quality),('excluded',skips)]:
    if data:csvfile(name,data)
 assert len(pairs)==144 and sum(x['signals'] for x in quality)==len(ledger)+len(skips)
 print('skips',len(skips),'exits',collections.Counter(x['reason'] for x in ledger))
 print(overall)
 (here/'summary.json').write_text(json.dumps(dict(total=overall,strategies=bystrategy,symbols=byasset,pairs=pairs,quality=quality,curves=allrows,skips=len(skips),marks=sum(x['reason']=='End mark' for x in ledger)),allow_nan=False))
if __name__=='__main__':run()
