from scalp import *
def fixed(s,part,stress=1):
 a=np.load(P/(s+'.npy'));t=a['time'];cut=np.searchsorted(t,np.datetime64('2026-08-01','s').astype(int))
 if part=='train':a=a[:cut];t=a['time']
 point=.01 if s in symbols[:2] else .001 if s.endswith('JPY') else .00001
 slip=({'XAUUSD':5,'BTCUSD':200}.get(s,5))*stress
 o,h,l,c=[np.rint(a[k]/point) for k in ('open','high','low','close')]
 sp=a['spread'].astype(float);ask=np.where(sp>0,sp,{'BTCUSD':1300,'XAUUSD':26,'GBPJPY':35,'EURUSD':10}.get(s,16))
 for key,rows,_ in replay(s,part,stress):
  name,buf,align,session=key
  if not name.startswith('sweep') or align or session!='all':continue
  # Rebuild independent entries for every sweep before lockout.
  n=int(name[5:]);window=np.lib.stride_tricks.sliding_window_view
  def prior(x,k,op):return np.r_[np.zeros(k),op(window(x[:-1],k),axis=1)]
  hi=prior(h,n,np.max);lo=prior(l,n,np.min);avg=prior(h-l,20,np.mean)
  buy=(l<lo)&(c>lo)&(c>o);sell=(h>hi)&(c<hi)&(c<o)
  entries=[]
  for bar in np.flatnonzero(buy|sell):
   i=bar+1
   if bar<60 or i>=len(a) or (part!='train' and bar<cut) or sp[i]<=0 or t[i]-t[bar]!=300:continue
   d=1 if buy[bar] else -1;entry=o[i]+(sp[i] if d==1 else 0)+d*slip
   extreme=l[bar] if d==1 else h[bar]
   risk=np.ceil(max(d*(entry-extreme)+.1*avg[bar],buf*avg[bar]))
   if sp[i]+2*slip>.15*risk:continue
   for start in range(i,len(a),128):
    j=slice(start,start+128);add=ask[j] if d==-1 else 0
    loss=d*((l if d==1 else h)[j]+add-entry)<=-risk
    win=d*((h if d==1 else l)[j]+add-entry)>=2*risk
    if not (loss|win).any():continue
    k=(loss|win).argmax();end=start+k;gap=d*(o[end]+(ask[end] if d==-1 else 0)-entry)
    sl=loss[k] and gap<2*risk
    pnl=(min(-risk,gap) if sl else 2*risk)-slip
    entries.append((i,end,d,entry*point,risk*point,sp[i]*point,d*(c[bar]-extreme)/(h[bar]-l[bar]),t[i]//3600%24,'SL' if sl else 'TP',pnl/risk))
    break
   else:entries.append((i,len(a),d,0,0,0,1,t[i]//3600%24,'open',0))
  for close,session,side in itertools.product([0,.8],['all','07-17','13-18'],[0,1,-1]):
   selected=[];last=-1
   for r in entries:
    if r[0]<=last or r[6]<close or (side and r[2]!=side) or (session!='all' and not int(session[:2])<=r[7]<int(session[-2:])):continue
    last=r[1]
    if r[-2]!='open':selected.append(r)
   yield (name,buf,close,session,side),selected,t
if __name__=='__main__':
 res=defaultdict(dict)
 for s in symbols[:2]:
  for k,r,t in fixed(s,'train'):res[k][s]=stats(r)
  print(s,max((float(v[s][1]),k,str(v[s])) for k,v in res.items() if v[s][0]>=60))
 for k in sorted(res,key=lambda x:min(v[3]/max(1,v[0])**.5 if v[0]>=60 else -100 for v in res[x].values()),reverse=True)[:3]:print(k,str(res[k]).replace('np.float64',''))
