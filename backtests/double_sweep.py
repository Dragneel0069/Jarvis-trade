import sys,csv, numpy as np
from pathlib import Path
P=Path(__file__).parent
sys.path.insert(0,str(P.parent))
from safety import donchian_levels
import engine
def load(k):
 return [dict(t=int(x[0]),end=int(x[0])+k*60,o=float(x[1]),h=float(x[2]),l=float(x[3]),c=float(x[4]),s=int(x[6])*.001) for x in np.load(P/f"doubleGBP{k if k<60 else 16408 if k==1440 else 16384+k//60}.npy")]
def ist(t):return str(np.datetime64(int(t)+12600,'s'))[:16]
m=load(15);minute=load(1);four=load(240)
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
from collections import Counter
half=load(30);daily=load(1440)
def pivots(bars):
 return [p for i in range(4,len(bars)) for p in engine.pivot_at(bars,i)]
hp=pivots(four);mp=pivots(half);events=engine.structure(half)['events']
mt=np.array([b['t'] for b in m])
def first(mode):
 used=set();current={};j=0
 for i,b in enumerate(four):
  r=b['t']
  if r<m[100]['t']:continue
  while j<len(hp) and hp[j]['known']<=r:
   current[hp[j]['kind']]=hp[j];j+=1
  if mode=='swing':
   if len(current)<2:continue
   hi,lo=current['H']['p'],current['L']['p']
  else:
   prev=four[i-9:i] if mode=='9H4' else [v for v in daily if v['end']<=r][-3:]
   hi=max(a['h'] for a in prev);lo=min(a['l'] for a in prev)
  for d,lvl in [(1,lo),(-1,hi)]:
   if not (b['l']<lvl if d==1 else b['h']>lvl):continue
   if mode=='swing':
    key=(d,current['L' if d==1 else 'H']['t'])
    if key in used:continue
    used.add(key)
   if d*(b['c']-lvl)>0 and not (b['l']<lo and b['h']>hi):yield b['end'],d,lvl
def run(mode,hours):
 count=Counter();seen=set();candidates=[];details={}
 for r,d,lvl in first(mode):
  count['outer']+=1
  until=r+hours*3600
  ps=[p for p in mp if r<=p['t'] and p['known']<=until and p['kind']==('L' if d==1 else 'H')]
  if ist(r)>='2026-12-13':print(mode,ist(r),d,lvl,'pivots',len(ps))
  if not ps:continue
  count['pivot']+=1
  for e in events:
   if e['d']!=d or not ps[0]['known']<=e['t']<=until:continue
   p=next(v for v in reversed(ps) if v['known']<=e['t'])
   k=mt.searchsorted(e['t']);px=p['p']
   def broken(b):return b['l']<px if d==1 else b['h']>px
   if any(broken(b) for b in m[mt.searchsorted(p['known']):k]):continue
   count['event']+=1
   stop=mt.searchsorted(until)
   j=next((i for i in range(k,stop) if broken(m[i])),None)
   if j is None:break
   count['second']+=1
   x=px
   for i in range(j,min(stop,j+4)):
    b=m[i]
    if b['end']-m[j]['t']>3600:break
    x=min(x,b['l']) if d==1 else max(x,b['h'])
    if d*(b['c']-px)<=0:continue
    key=(b['end'],d)
    if key in seen:break
    seen.add(key)
    pad=max(.035,.15*np.mean([a['h']-a['l'] for a in m[i-14:i]]))
    sl=round(float(x-d*pad),3)
    candidates.append((i,d,m[j]['t'],p,x,sl,b['end'],e['type']))
    details[(ist(b['end']),d)]=[ist(r),lvl,ist(p['t']),ist(e['t'])]
    break
   break
 print(mode,hours,count,len(candidates))
 for frame,bars in [(15,m),(1,minute)]:
  rows=simulate(sorted(candidates,key=lambda x:x[6]),bars)
  for filt in [False,True]:
   a=[z for z in rows if z[-1]!=None and (not filt or z[12])]
   v=np.array([z[-1] for z in a]);eq=np.r_[0,v.cumsum()]
   stats=[mode,hours,frame,filt,len(v),int(sum(v>0)),round(100*float((v>0).mean()),2) if len(v) else '-',round(float(v.sum()),2),round(float(max(np.maximum.accumulate(eq)-eq)),2)]
   summary.writerow(stats)
   if filt or frame==15:print(*stats)
  for z in rows:
   ledger.writerow([mode,hours,frame,*details[z[3],z[4]],*z])
   if z[3]>='2026-12-15' and frame==1:print('trade',z)
with open(P/'double_summary.csv','w',newline='') as f,open(P/'double_trades.csv','w',newline='') as g:
 summary=csv.writer(f);ledger=csv.writer(g)
 summary.writerow('outer hours trailing_min cost_filter closed wins win_pct net_R DD_R'.split())
 ledger.writerow('outer hours trailing_min H4_reclaim_IST H4_level pivot_IST break_IST sweep_IST reclaim_IST type entry_IST side pivot_level extreme entry SL TP spread cost_pct passed exit_IST exit R'.split())
 for mode in ['swing','9H4','3D']:run(mode,24);run(mode,48)

