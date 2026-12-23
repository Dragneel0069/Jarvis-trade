from scalp import *
def orb(s):
 a=np.load(P/(s+'.npy'))
 t=a['time'];tick=.01 if s in symbols[:2] else .001 if s.endswith('JPY') else .00001
 slip={'XAUUSD':5,'BTCUSD':200}.get(s,5)
 o,h,l,c=[np.rint(a[k]/tick) for k in ('open','high','low','close')]
 sp=a['spread'];cut=np.searchsorted(t,np.datetime64('2026-08-01','s').astype(int))
 for name in ['orb','sweep']:
  rows=[];end=cut-1
  for j in range(cut,len(t)-1):
   i=j+1
   if i<=end or t[i]-t[j]!=300 or sp[i]<=0:continue
   if name=='orb':
    k=t[j]//300%288
    n=k-(168 if k>=168 else 96)
    if not 6<=n<30 or t[j]-t[j-n]!=300*n:continue
    high=max(h[j-n:j-n+6]);low=min(l[j-n:j-n+6])
    if low<=c[j]<=high or np.any((c[j-n+6:j]>high)|(c[j-n+6:j]<low)):continue
    d=1 if c[j]>high else -1
   else:
    if not (h[j]>max(h[j-12:j])>c[j] and c[j]<o[j] and c[j]-l[j]<=.2*(h[j]-l[j])):continue
    d=-1
   e=o[i]+(sp[i] if d==1 else 0)+d*slip
   avg=np.mean(h[j-20:j]-l[j-20:j])
   r=np.ceil(max(d*(e-(l[j] if d==1 else h[j]))+.1*avg,(1.5 if name=='orb' else 1.75)*avg))
   if sp[i]+2*slip>.35*r:continue
   end=len(t)
   for b in range(i,len(t)):
    extra=(sp[b] or sp[i]) if d==-1 else 0
    gap=d*(o[b]+extra-e)
    if gap>=2*r:pnl=2*r
    elif d*((l[b] if d==1 else h[b])+extra-e)<=-r:pnl=min(-r,gap)
    elif d*((h[b] if d==1 else l[b])+extra-e)>=2*r:pnl=2*r
    else:continue
    rows.append(((t[b]-t[i])/60+5,'TP' if pnl>0 else 'SL',(pnl-slip)/r));end=b;break
  yield [s,name,*stats(rows),np.median([x[0] for x in rows])]
with open(P/'extra.csv','w',newline='') as f:
 w=csv.writer(f);w.writerow('symbol model trades win_pct TP_pct net_R PF max_DD_R median_minutes'.split())
 for s in symbols:w.writerows(orb(s))
