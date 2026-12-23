from pathlib import Path
import numpy as np,csv
from datetime import datetime
from zoneinfo import ZoneInfo
from collections import Counter
P=Path(__file__).parent
NY=ZoneInfo("America/New_York")
def data(name):
 global t,o,h,l,c,v,s
 a=np.load(P/(name+'.npy'));t=a['time'];o,h,l,c,v,s=[a[k].astype(float) for k in ('open','high','low','close','tick_volume','spread')];s/=100
def complete(minutes):
 ii=np.flatnonzero(t%(60*minutes)==0)
 ii=ii[ii+minutes<=len(t)]
 ii=ii[t[ii+minutes-1]-t[ii]==60*(minutes-1)]
 return ii,np.max(np.lib.stride_tricks.sliding_window_view(h,minutes)[ii],1),np.min(np.lib.stride_tricks.sliding_window_view(l,minutes)[ii],1)
def gold():
 data('XAUUSDM1')
 H,high,low=complete(60);M,top,bot=complete(15);counts=Counter()
 for k in range(6,len(M)):
  i=M[k];j=i+15
  if j+30>=len(t) or t[j+30]-t[i]!=2700:continue
  hour=datetime.fromtimestamp(int(t[j])-7200,NY).hour
  if not 8<=hour<12:continue
  a=np.searchsorted(H,i-60,side='right')
  if a<24:continue
  bias=0
  for b in range(a-1,a-22,-1):
   if c[H[b]+59]>max(high[b-3:b]):bias=1;break
   if c[H[b]+59]<min(low[b-3:b]):bias=-1;break
  floor=min(bot[k-6:k]);ceil=max(top[k-6:k])
  if not floor<c[j-1]<ceil or (bot[k]<floor)==(top[k]>ceil):continue
  d=1 if bot[k]<floor else -1;counts['sweep']+=1
  aligned=d==bias
  if aligned:counts['aligned']+=1
  extreme=bot[k] if d==1 else top[k]
  width=np.mean(h[i-20:i]-l[i-20:i])
  # Require a completed M5 impulse, then M1 break and gap inside or after that impulse.
  for e in range(j+5,j+16,5):
   if d*(c[e-1]-o[e-5])>=1.25*width:break
  else:continue
  counts['impulse']+=1
  for q in range(e-3,e+8):
   edge=l[q] if d==1 else h[q];far=h[q-2] if d==1 else l[q-2]
   level=max(h[q-6:q-1]) if d==1 else min(l[q-6:q-1])
   if d*(edge-far)>0 and d*(c[q-1]-level)>0 and d*(o[q-1]-level)<=0:break
  else:continue
  counts['gap']+=1
  for r in range(q+1,q+9):
   if (l[r]<=edge if d==1 else h[r]>=edge):break
  else:continue
  if r<e or d*(c[r]-edge)<=0 or datetime.fromtimestamp(int(t[r+1])-7200,NY).hour>=12:continue
  if (min(l[j:r+1])<=extreme if d==1 else max(h[j:r+1])>=extreme):continue
  yield r+1,d,extreme-d*.1*width,aligned,(l[r] if d==1 else h[r])-d*.1*width
 print(counts)
def btc():
 data('BTCUSD');counts=Counter()
 for i in range(60,len(t)-8):
  if t[i+7]-t[i-60]!=67*300:continue
  a=i-int(t[i]//300%3)
  d=1 if c[a-1]>c[a-13] else -1
  hi,lo=max(h[i-6:i]),min(l[i-6:i])
  edge=hi if d==1 else lo
  if d*(c[i]-edge)<=0 or d*(c[i]-o[i])<=0:continue
  counts['break']+=1
  avg=np.mean(h[i-26:i-6]-l[i-26:i-6])
  if np.mean(h[i-6:i]-l[i-6:i])>.8*avg or hi-lo>2.5*avg:continue
  counts['tight']+=1
  if v[i]<1.5*np.mean(v[i-20:i]):continue
  counts['volume']+=1
  for j in range(i+1,i+7):
   if (l[j]<=edge if d==1 else h[j]>=edge):break
  else:continue
  if d*(c[j]-edge)<=0 or l[j]<lo and d==1 or h[j]>hi and d==-1:continue
  yield j+1,d,(lo if d==1 else hi)-d*.1*avg,True,(l[j] if d==1 else h[j])-d*.1*avg
 print(counts)
def date(x):return str(np.datetime64(int(x),'s'))
def sim(name,candidates,slip,cap,strict):
 end=-1;rows=[];cut='2026-11-01' if name.startswith('Gold') else '2026-08-01'
 for i,d,stop,aligned in sorted(candidates):
  if i<=end or strict and not aligned or s[i]<=0:continue
  price=o[i]+(s[i] if d==1 else 0)+d*slip
  risk=round(np.ceil(100*d*(price-stop))/100,2)
  if risk<=0 or s[i]+2*slip>cap*risk:continue
  end=len(t)
  for j in range(i,len(t)):
   add=0 if d==1 else s[j] or s[i];gap=d*(o[j]+add-price)
   if gap>=2*risk:pnl=2*risk
   elif d*((l[j] if d==1 else h[j])+add-price)<=-risk+1e-8:pnl=min(gap,-risk)
   elif d*((h[j] if d==1 else l[j])+add-price)>=2*risk-1e-8:pnl=2*risk
   else:continue
   end=j;rows.append([name,strict,slip,cap,date(t[i]),date(t[j]),d,price,price-d*risk,price+d*2*risk,s[i],(t[j]-t[i])/60,(pnl-slip)/risk]);break
 ledger.writerows(rows)
 for period,subset in [('full',rows),('early',[r for r in rows if r[5]<cut]),('recent',[r for r in rows if r[4]>=cut])]:
  z=np.array([r[-1] for r in subset]);eq=np.r_[0,z.cumsum()]
  if not len(z):continue
  result=[name,strict,slip,cap,period,len(z),int(sum(z>0)),round(np.mean(z>0)*100,1),round(sum(z),2),round(max(np.maximum.accumulate(eq)-eq),2),round(sum(z[z>0])/max(.001,-sum(z[z<0])),2),np.median([r[-2] for r in subset])]
  report.writerow(result);print(*result)
with open(P/'pair_results.csv','w',newline='') as f,open(P/'pair_trades.csv','w',newline='') as g:
 report=csv.writer(f);ledger=csv.writer(g)
 report.writerow('model bias_required slip cap period trades wins win_pct R DD_R PF median_minutes_to_exit_bar'.split())
 ledger.writerow('model bias_required slip cap entry exit_bar direction price SL TP spread minutes_to_exit_bar R'.split())
 for fn,name,slip in [(gold,'Gold',.05),(btc,'BTC',2)]:
  candidates=list(fn());print(name,len(candidates))
  near=[(i,d,b,y) for i,d,a,y,b in candidates]
  candidates=[r[:4] for r in candidates]
  sim(name+"Retest",near,slip,.15,True)
  for cost,cap in [(slip,.15),(2*slip,.15),(slip,.35)]:sim(name,candidates,cost,cap,True)
  if name=='Gold':sim(name,candidates,slip,.15,False)
