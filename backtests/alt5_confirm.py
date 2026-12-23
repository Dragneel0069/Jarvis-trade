import sys,csv, numpy as np
from pathlib import Path
P=Path(__file__).parent
sys.path.insert(0,str(P.parent))
from safety import donchian_levels
import engine
def load(k):
 return [dict(t=int(x[0]),end=int(x[0])+k*60,o=float(x[1]),h=float(x[2]),l=float(x[3]),c=float(x[4]),s=int(x[6])*.001) for x in np.load(P/f"confirmGBP{k if k<60 else 16384+k//60}.npy")]
def ist(t):return str(np.datetime64(int(t)+12600,'s'))[:16]
m=load(15);minute=load(1);hour=load(60);four=load(240)
events=engine.structure(four)['events']
et=[x['t'] for x in events]
def trend(t):
 i=np.searchsorted(et,t,'right')
 return events[i-1]['d'] if i else 0
def signals(alt):
 bars=four if alt==4 else hour
 current={};used=set();pending={};n=4
 for i,b in enumerate(m):
  while n<len(bars) and bars[n]['end']<=b['t']:
   for p in engine.pivot_at(bars,n):
    current[1 if p['kind']=='L' else -1]=p
   n+=1
  if i<100:continue
  for d,p in current.items():
   price=p['p'];ex=b['l' if d==1 else 'h']
   if (d,p['t']) not in used and d*(ex-price)<0:
    used.add((d,p['t']));pending[d]=(b['t'],p,ex)
  for d in list(pending):
   t,p,x=pending[d];ex=b['l' if d==1 else 'h']
   if b['t']-t>=3600:del pending[d];continue
   x=min(x,ex) if d==1 else max(x,ex)
   pending[d]=(t,p,x)
   if d*(b['c']-p['p'])<=0:continue
   del pending[d]
   bias=trend(b['end'])
   if ist(b['end'])>='2026-12-15':print(alt,ist(t),ist(b['end']),d,ist(p['t']),p['p'],x,b['c'],bias)
   if alt==5 and d!=bias:continue
   pad=max(.035,.15*np.mean([z['h']-z['l'] for z in m[i-14:i]]))
   yield i,d,t,p,x,round(float(x-d*pad),3)
def simulate(sig,bars):
 times=np.array([b['t'] for b in bars]);res=[]
 for i,d,t,p,x,sl,start,kind in sig:
  j=times.searchsorted(start)
  if j>=len(times) or times[j]!=start:continue
  b=bars[j];spread=b['s'] or .035
  e=round(b['o']+(spread if d==1 else 0)+d*.005,3);risk=d*(e-sl)
  if risk<=0:continue
  tp=round(e+4*d*risk,3);rec={'plan':dict(entry_kind='demo-complete',sl=sl,tick_size=.001,d=d)}
  stop=sl;out='open';r=None;end=''
  for k in range(j,len(bars)):
   a=bars[k];add=(a['s'] or spread) if d==-1 else 0
   worst=a['l' if d==1 else 'h']+add;best=a['h' if d==1 else 'l']+add
   if d*(worst-stop)<=1e-9 or d*(best-tp)>=-1e-9:
    if d*(worst-stop)<=1e-9:out='SL';gain=min(d*(stop-e),d*(a['o']+add-e))
    else:out='TP';gain=d*(tp-e)
    r=round((gain-.005)/risk,5);end=ist(a['t']);break
   stop,tp,_=donchian_levels(rec,e,a['c']+add,stop,tp)
  res.append([ist(t),ist(m[i]['end']),kind,ist(start),d,p['p'],x,e,sl,round(e+d*4*risk,3),spread,round((spread+.01)/risk*100,2),spread+.01<=.15*risk+1e-10,end,out,r])
 return res
five=load(5)
ev=engine.structure(five)['events']
ft=np.array([a['t'] for a in five]);ts=np.array([a['t'] for a in ev])
sig=list(signals(5))
def build(window):
 for i,d,t,p,x,sl in sig:
  r=m[i]['end']
  if r<ft[500]:continue
  if window==0:
   yield i,d,t,p,x,sl,r,'Immediate'
   continue
  future=ev[ts.searchsorted(r,'right'):ts.searchsorted(r+window*60,'right')]
  e=next((a for a in future if a['d']==d),None)
  if window==60 and ist(r)>='2026-12-15':
   print('reclaim',ist(r),'events',[(ist(z['t']),z['type'],z['d'],z['level']) for z in ev[ts.searchsorted(r):ts.searchsorted(r+4*3600,'right')][:5]])
  if not e:continue
  j=e['t'];pre=five[ft.searchsorted(r):ft.searchsorted(j)]
  if trend(j)!=d or len(pre)*300!=j-r:continue
  if any((a['l']<=sl if d==1 else a['h']+(a['s'] or .035)>=sl) for a in pre):
   if ist(r)>='2026-12-15':print('invalid',ist(r),ist(j))
   continue
  yield i,d,t,p,x,sl,j,e['type']
def summary(rows):
 v=np.array([a[-1] for a in rows if a[-1]!=None]);eq=np.r_[0,v.cumsum()]
 return [len(rows),len(v),int(sum(v>0)),round(100*float((v>0).mean()),2),round(float(v.sum()),2),round(float(max(np.maximum.accumulate(eq)-eq)),2)]
with open(P/'alt5_comparison.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow('confirmation_window_min exit_timeframe filter setups closed wins win_pct R DD_R'.split())
 for window in [0,60,30,120]:
  setups=list(build(window))
  for bars,tf in [(five,5),(minute,1)]:
   rows=simulate(setups,bars)
   with open(P/f'alt5_{window}min_M{tf}.csv','w',newline='') as g:
    z=csv.writer(g);z.writerow('sweep_bar_IST reclaim_IST trigger entry_IST side level extreme entry SL initial_TP spread cost_pct passed exit_bar_IST exit R'.split());z.writerows(rows)
   for filt in [False,True]:
    stats=summary([a for a in rows if not filt or a[12]])
    w.writerow([window,tf,filt,*stats]);print(window,tf,filt,stats)
   if tf==1:print([a for a in rows if a[3]>='2026-12-15'])
