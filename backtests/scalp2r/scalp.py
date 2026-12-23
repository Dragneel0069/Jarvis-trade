import numpy as np,csv,sys,itertools
from pathlib import Path
from collections import defaultdict
P=Path(__file__).parent
chosen=('sweep48',1.75,0,'07-17')
symbols='XAUUSD BTCUSD GBPJPY EURUSD GBPUSD USDJPY'.split()
def stats(rows):
 r=np.array([a[-1] for a in rows]);e=np.r_[0,r.cumsum()]
 return [len(r),round(100*(r>0).sum()/max(1,len(r)),2),round(100*sum(a[-2]=='TP' for a in rows)/max(1,len(r)),2),round(sum(r),2),round(sum(r[r>0])/max(.001,-sum(r[r<0])),2),round(max(np.maximum.accumulate(e)-e),2)]
def replay(s,part,stress=1):
 a=np.load(P/(s+'.npy'));cut=np.searchsorted(a['time'],np.datetime64('2026-08-01','s').astype(int))
 if part=='train':a=a[:cut]
 t=a['time'];point=.01 if s in symbols[:2] else .001 if s.endswith('JPY') else .00001
 slip=({'XAUUSD':5,'BTCUSD':200}.get(s,5))*stress
 o,h,l,c=[np.rint(a[k]/point) for k in ('open','high','low','close')]
 sp=a['spread'].astype(float)
 # Skip zero-spread entries. Use a recent typical spread for missing exit bars.
 ask=np.where(sp>0,sp,{'BTCUSD':1300,'XAUUSD':26,'GBPJPY':35,'EURUSD':10}.get(s,16))
 z=np.arange(len(a));window=np.lib.stride_tricks.sliding_window_view
 def prior(x,n,op):return np.r_[np.zeros(n),op(window(x[:-1],n),axis=1)]
 avg=prior(h-l,20,np.mean)
 trend=np.sign(c-np.roll(c,48))
 signals=defaultdict(list)
 for d in (1,-1):
  for n in (12,48):
   level=prior(h,n,np.max) if d==1 else prior(l,n,np.min)
   opp=prior(l,n,np.min) if d==1 else prior(h,n,np.max)
   signals['sweep'+str(n)].append((d,((l<opp) if d==1 else (h>opp)) & (d*(c-opp)>0) & (d*(c-o)>0)))
   signals['break'+str(n)].append((d,(d*(c-level)>0)&(abs(c-o)>.65*avg)&(d*(c-o)>0)))
  gap=(l>np.roll(h,2)) if d==1 else (h<np.roll(l,2))
  signals['FVG'].append((d,gap & (d*(np.roll(c-o,1))>avg)))
  hit=np.zeros(len(a),bool)
  for lag in range(1,7):
   edge=np.roll(l if d==1 else h,lag)
   extreme=prior(l if d==1 else h,lag,np.min if d==1 else np.max)
   hit|=np.roll(gap,lag)&(d*(extreme-edge)>=0)&(d*((l if d==1 else h)-edge)<0)&(d*(c-edge)>0)&(d*(c-o)>0)
  signals['FVG_retest'].append((d,hit))
 for model,items in signals.items():
  for buf in [1,1.75]:
   records=[]
   for d,m in items:
    i=np.flatnonzero(m & (z>=60)&(z<len(a)-25)&(z>=(0 if part=='train' else cut)))+1
    entry=o[i]+(sp[i] if d==1 else 0)+d*slip
    stop=(l if d==1 else h)[i-1]-d*.1*avg[i-1]
    risk=np.ceil(np.maximum(d*(entry-stop),buf*avg[i-1]))
    mask=(sp[i]>0)&(sp[i]+2*slip<=.15*risk)&(t[i]-t[i-1]==300)
    i,entry,risk=i[mask],entry[mask],risk[mask]
    j=i[:,None]+np.arange(24)
    add=ask[j] if d==-1 else 0
    loss=d*((l if d==1 else h)[j]+add-entry[:,None])<=-risk[:,None]
    win=d*((h if d==1 else l)[j]+add-entry[:,None])>=2*risk[:,None]
    k=np.where((loss|win).any(1),(loss|win).argmax(1),23)
    end=i+k;u=np.arange(len(i));gap=d*(o[end]+(ask[end] if d==-1 else 0)-entry)
    sl=loss[u,k]&(gap<2*risk);tp=win[u,k]&~sl
    pnl=np.where(sl,np.minimum(-risk,gap),np.where(tp,2*risk,d*(c[end]+(ask[end] if d==-1 else 0)-entry)))-slip
    records.extend(zip(i,end,np.full(len(i),d),entry*point,risk*point,sp[i]*point,trend[i-1]*d,t[i]//3600%24,np.where(sl,'SL',np.where(tp,'TP','time')),pnl/risk))
   records.sort()
   for align,session in itertools.product([0,1],['all','07-17','13-18']):
    rows=[];end=-1
    for r in records:
     if r[0]<=end or (align and r[6]!=1) or (session!='all' and not int(session[:2])<=r[7]<int(session[-2:])):continue
     rows.append(r);end=r[1]
    yield (model,buf,align,session),rows,t
def main(part):
 results=defaultdict(dict)
 with open(P/(part+'.csv'),'w',newline='') as f:
  w=csv.writer(f);w.writerow('model buffer trend session symbol trades win_pct tp_pct R PF DD_R'.split())
  for s in symbols:
   for key,rows,t in replay(s,part):
    v=stats(rows);results[key][s]=v;w.writerow([*key,s,*v])
 if part=='train':
  def score(k):
   a=[results[k][s] for s in symbols[:2]]
   return min(v[3]/max(v[0],1)**.5 if v[0]>=60 else -100 for v in a)
  for k in sorted(results,key=score,reverse=True)[:4]:print(k,list(results[k].values())[:2])
  for s in symbols[:2]:print(s,max((v[s][1],k,v[s]) for k,v in results.items() if v[s][0]>=60))
 else:
  for s,v in results[chosen].items():print(s,v)
if __name__=='__main__':main(sys.argv[1])


