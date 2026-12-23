import sys,csv, numpy as np
from pathlib import Path
P=Path(__file__).parent
sys.path.insert(0,str(P.parent))
from safety import donchian_levels
import liquidity4h as ds
def load(k):
 return [dict(t=int(x[0]),end=int(x[0])+k*60,o=float(x[1]),h=float(x[2]),l=float(x[3]),c=float(x[4]),s=int(x[6])*tick) for x in np.load(P/f"ds2{sym}{k if k<60 else 16388}.npy")]
def ist(t):return str(np.datetime64(int(t)+12600,'s'))[:16]
def simulate(sig,bars):
 times=np.array([b['t'] for b in bars])
 for u in sig:
  d=u['d'];j=times.searchsorted(u['end'])
  if j>=len(times) or times[j]!=u['end']:continue
  b=bars[j];spread=b['s'] or fallback
  e=round(b['o']+(spread if d==1 else 0)+d*slip,8)
  sl=round(-d*np.ceil(-d*u['sl']/tick-1e-8)*tick,8).item()
  risk=d*(e-sl)
  if risk<=0:continue
  tp=round(e+4*d*risk,8);rec={'plan':dict(entry_kind='demo-complete',sl=sl,tick_size=tick,d=d)}
  stop=sl;out='open';r=None;end=''
  for k in range(j,len(bars)):
   a=bars[k];add=(a['s'] or spread) if d==-1 else 0
   worst=a['l' if d==1 else 'h']+add;best=a['h' if d==1 else 'l']+add
   if d*(worst-stop)<=1e-9 or d*(best-tp)>=-1e-9:
    if d*(worst-stop)<=1e-9:out='SL';gain=min(d*(stop-e),d*(a['o']+add-e))
    else:out='TP';gain=d*(tp-e)
    r=round((gain-slip)/risk,5);end=ist(a['t']);break
   stop,tp,_=donchian_levels(rec,e,a['c']+add,stop,tp)
  yield [sym,mode,tf,*[ist(u[key]) for key in ('start','pivot','broken','sweep','end')],d,u['level'],u['outer'],u['internal'],u['tip'],e,sl,round(e+d*4*risk,8),spread,end,out,ds.cost_ok(spread,pip,risk),r]
with open(P/'ds2_trades.csv','w',newline='') as f,open(P/'ds2_summary.csv','w',newline='') as g:
 ledger=csv.writer(f);report=csv.writer(g)
 ledger.writerow('symbol reference trailing_minutes outer_bar pivot_bar break_close sweep_bar entry_IST side level extreme internal wick entry SL TP spread exit_bar exit passed R'.split())
 report.writerow('symbol reference trailing_min before_filter eligible_closed wins win_pct net_R max_DD_R'.split())
 for sym,pip in ds.PAIRS.items():
  tick=pip/10;slip=pip*.5;fallback=pip*(3.5 if sym=='GBPJPY' else 1)
  m=load(15);minute=load(1);four=load(240)
  for mode in ('swing','nine'):
   sig=[dict(u) for i,u,_ in ds.replay(sym,four,m,mode) if i>=500 and u and u['n']==5]
   for tf,bars in [(15,m),(1,minute)]:
    rows=list(simulate(sig,bars));ledger.writerows(rows)
    a=[r[-1] for r in rows if r[-2] and r[-1]!=None]
    eq=np.r_[0,np.cumsum(a)]
    result=[sym,mode,tf,len(rows),len(a),sum(x>0 for x in a),round(100*sum(x>0 for x in a)/len(a),1) if a else '-',round(sum(a),2),float(round(max(np.maximum.accumulate(eq)-eq),2))]
    print(*result);report.writerow(result)
    for r in rows:
     if tf==1 and r[7]>='2026-12-15':print(r)
