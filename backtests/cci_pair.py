from pathlib import Path
import numpy as np, csv,datetime as dt
P=Path(__file__).parent
def date(t):return dt.datetime.fromtimestamp(int(t),dt.timezone.utc).isoformat()[:16]
def run(s,b,pip):
 h,l,c,o=[b[k] for k in ('high','low','close','open')]
 sp=b['spread']*pip/10
 x=(h+l+c)/3
 w=np.lib.stride_tricks.sliding_window_view(x,14)
 avg=w.mean(1)
 cc=np.r_[np.zeros(13),(x[13:]-avg)/(.015*np.abs(w-avg[:,None]).mean(1))]
 tr=np.maximum(h,np.r_[c[0],c[:-1]])-np.minimum(l,np.r_[c[0],c[:-1]])
 def atr(n):
  a=np.zeros(len(b));a[n-1]=tr[:n].mean()
  for i in range(n,len(b)):a[i]=(a[i-1]*(n-1)+tr[i])/n
  return a
 fast,slow=atr(14),atr(100)
 rows=[];end=-1
 for i in range(99,len(b)-1):
  if i<end or fast[i]>=slow[i]:continue
  d=1 if cc[i-1]<=-100<cc[i] else -1 if cc[i-1]>=100>cc[i] else 0
  if not d:continue
  entry=c[i]+(sp[i] if d==1 else 0)+d*pip*.5
  sl=round(((l[i] if d==1 else h[i])-d*.25*fast[i])*10/pip)*pip/10
  risk=d*(entry-sl)
  if risk<=0:continue
  tp=entry+d*risk
  for j in range(i+1,len(b)):
   add=sp[j] if d==-1 else 0
   opening=d*(o[j]+add-entry)
   loss=d*((l[j] if d==1 else h[j])+add-entry)<=-risk+1e-10
   win=d*((h[j] if d==1 else l[j])+add-entry)>=risk-1e-10
   if not (loss or win):continue
   pnl=(risk if opening>=risk or not loss else min(opening,-risk))/pip-.5
   rows.append([date(b[i]['time']),date(b[j]['time']),d,entry,sl,tp,sp[i]/pip,pnl,pnl*pip/risk,int(loss and win)])
   end=j;break
  else:break
 with (P/(s+'_cci.csv')).open('w',newline='') as f:
  z=csv.writer(f);z.writerow('signal_bar exit_bar direction entry sl tp spread_pips pips R ambiguous'.split());z.writerows(rows)
 print(s,len(b),date(b[0]['time']),date(b[99]['time']),date(b[-1]['time']),np.unique(b['spread'],return_counts=True)[0][:12])
 for group in [rows,[r for r in rows if r[0]>=date(b[len(b)*2//3]['time'])]]:
  if not group:continue
  a=np.array([r[7:] for r in group]);v=a[:,0];e=np.r_[0,v.cumsum()]
  print(len(v),sum(v>0),np.round([(v>0).mean()*100,*a.sum(0),max(np.maximum.accumulate(e)-e),v[v>0].sum()/-v[v<0].sum()],3))
def cached():
 a=np.load(P/'london_liquidity_1m_results/GBPJPY_M1.npz')['bars']
 q=np.flatnonzero(np.diff(a['time']//14400))+1
 b=np.array([(a['time'][i]//14400*14400,a['open'][i],max(a['high'][i:j]),min(a['low'][i:j]),a['close'][j-1],0,a['spread'][j-1],0) for i,j in zip(q,q[1:])],dtype=a.dtype)
 return b
for s,t,pip in [('EURUSD',16408,.0001),('GBPJPY',16388,.01)]:
 f=P/(s+str(t)+'.npy')
 run(s,np.load(f) if f.exists() else cached() if s=='GBPJPY' else np.load(P.parent/'research_dec/EURUSD.npz')['Daily'],pip)
