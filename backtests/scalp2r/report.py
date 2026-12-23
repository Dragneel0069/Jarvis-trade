from fixed import *
keys=[('sweep12',1.75,.8,'all',-1),('sweep48',1.75,0,'07-17',0),('sweep48',1.75,.8,'13-18',-1),('sweep48',1,.8,'07-17',1)]
with open(P/'results.csv','w',newline='') as f,open(P/'trades.csv','w',newline='') as g:
 w=csv.writer(f);w.writerow('symbol strategy period slip_multiplier trades win_pct TP_pct net_R PF max_DD_R median_minutes'.split())
 u=csv.writer(g);u.writerow('symbol strategy period entry_bar exit_bar direction entry risk spread outcome R'.split())
 for s in symbols:
  for part,m in [('train',1),('test',1),('test',2)]:
   for fn in [fixed,replay]:
    for k,r,t in fn(s,part,m):
     if k not in keys+[chosen]:continue
     name=['short12','both48','gold','btc','timeout'][ (keys+[chosen]).index(k)]
     dur=round(float(np.median([(t[b]-t[a])/60+5 for a,b,*_ in r]))) if r else 0
     w.writerow([s,name,part,m,*stats(r),dur])
     if m==1:
      for i,j,d,e,risk,sp,_,_,result,v in r:u.writerow([s,name,part,*t[[i,j]].astype('datetime64[s]'),d,e,risk,sp,result,v])
