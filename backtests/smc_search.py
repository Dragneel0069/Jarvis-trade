import numpy as np, csv,itertools
from pathlib import Path
P=Path(__file__).parent
def metrics(a):
 v=np.array([x[-1] for x in a]);e=np.r_[0,v.cumsum()]
 return [len(v),round(100*(v>0).mean(),2) if len(v) else 0,round(sum(v),2),round(sum(v[v>0])/max(.001,-sum(v[v<0])),2),round(max(np.maximum.accumulate(e)-e),2),round(sum(x[-2] for x in a),2)]
def study(s,pip):
 b=np.load(P/(s+'15.npy'));t=b['time'];cut=int(len(b)*.65)
 o,h,l,c=[b[k]/pip for k in ('open','high','low','close')]
 sp=b['spread']/10
 print(s,t[[0,cut,-1]].astype('datetime64[s]'),np.percentile(sp,[0,50,95]))
 def sim(signals,rr,buffer,extra=0):
  rows=[];end=-1
  for i,d,atr,stop in signals:
   if i<=end or i>=len(t)-1 or sp[i]<=0:continue
   entry=o[i]+(sp[i] if d==1 else 0)+d*(.5+extra)
   risk=np.ceil(max(d*(entry-stop)+.15*atr,buffer*atr)*10)/10
   if risk<=0 or (sp[i]+1)>.15*risk:continue
   goal=np.ceil(rr*risk*10)/10
   z=slice(i,min(i+480,len(t)));add=sp[z] if d==-1 else 0
   loss=d*((l if d==1 else h)[z]+add-entry)<=-risk
   win=d*((h if d==1 else l)[z]+add-entry)>=goal
   hit=loss|win
   if hit.any():
    j=hit.argmax();end=i+j;gap=d*(o[end]+(sp[end] if d==-1 else 0)-entry)
    pnl=min(-risk,gap) if loss[j] and gap<goal else goal
   else:
    end=z.stop-1
    if end==len(t)-1:break
    pnl=d*(c[end]+(sp[end] if d==-1 else 0)-entry)
   pnl-=.5+extra
   rows.append((i,end,d,entry*pip,risk,sp[i],pnl,pnl/risk))
  return rows
 runs=[]
 for n in [4,16]:
  idx=np.flatnonzero(np.diff(t//(900*n)))+1
  H,L,C,O=np.maximum.reduceat(h,idx),np.minimum.reduceat(l,idx),c[idx[1:]-1],o[idx]
  for look in [6,24]:
   sets={}
   for j in range(50,len(C)):
    hi=max(H[j-look:j]);lo=min(L[j-look:j]);atr=np.mean(H[j-14:j]-L[j-14:j])
    for d in [1,-1]:
     sweep=(L[j]<lo<C[j]<hi if d==1 else H[j]>hi>C[j]>lo)
     bos=C[j]>hi if d==1 else C[j]<lo
     fvg=L[j]>H[j-2] if d==1 else H[j]<L[j-2]
     for name,ok in [('sweep',sweep),('BOS',bos),('FVG',fvg and not (L[j-1]>H[j-3] if d==1 else H[j-1]<L[j-3]))]:
      if not ok or (name=='FVG' and look!=6):continue
      for trend in [0,1]:
       if trend and d*(C[j-1]-C[j-49])<=0:continue
       sets.setdefault((n,look,name,trend),[]).append((idx[j+1],d,atr,L[j] if d==1 else H[j]))
   for key,signals in sets.items():
    for rr,buf in itertools.product([.75,1],[1.5,2.5]):
     a=sim(signals,rr,buf)
     train=metrics([r for r in a if r[1]<cut]);test=metrics([r for r in a if r[0]>=cut])
     if key==(16,24,'sweep',0) and rr==.75 and buf==(1.5 if s=='EURUSD' else 2.5):
      for extra in [0,.5]:
       trades=sim(signals,rr,buf,extra)
       print('extra',extra,metrics(trades),sum(r[-1]>0 for r in trades))
       if not extra:
        for year in range(2022,2027):
         print(year,metrics([r for r in trades if str(t[r[0]].astype('datetime64[s]')).startswith(str(year))]))
        with open(P/(s+'_sweep24.csv'),'w',newline='') as f:
         w=csv.writer(f);w.writerow('entry_time exit_bar side entry risk_pips spread pips R'.split())
         for i,j,*r in trades:w.writerow([*t[[i,j]].astype('datetime64[s]'),*r])
     runs.append((key+(rr,buf),train,test,a))
 runs.sort(key=lambda x:x[1][2]/max(1,x[1][0])**.5 if x[1][0]>=80 and x[1][-1]>0 else -999,reverse=True)
 with open(P/(s+'_smc.csv'),'w',newline='') as f:
  w=csv.writer(f);w.writerow(['bars15','lookback','model','trend','RR','buffer']+[k+v for k in ['train_','test_'] for v in ['n','win','R','PF','DD','pips']])
  for k,a,b1,r in runs:w.writerow([*k,*a,*b1])
 for k,a,b1,r in runs[:3]:print(k,a,b1)
 print('qualifying',sum(a[0]>=80 and b1[0]>=50 and min(a[1],b1[1])>=60 and min(a[2],b1[2],a[-1],b1[-1])>0 for _,a,b1,r in runs))
 with open(P/(s+'_smc_best.csv'),'w',newline='') as f:
  w=csv.writer(f);w.writerow('entry_time exit_bar side entry risk_pips spread pips R'.split())
  for i,j,*r in runs[0][-1]:w.writerow([*t[[i,j]].astype('datetime64[s]'),*r])
for s,p in [('EURUSD',.0001),('GBPJPY',.01)]:study(s,p)
