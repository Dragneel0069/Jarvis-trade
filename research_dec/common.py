import sys,json,time,os,bisect,datetime as dt
from pathlib import Path
os.environ['OPENBLAS_NUM_THREADS']='1'
import numpy as np
here=Path(__file__).resolve().parent
sys.path[:0]=[str(here.parent/'core'),str(here.parent)]
import engine as e,institutional_engine as ie,institutional_strategies as ins
meta=json.loads((here/'meta.json').read_text())
offset=meta['offset']
cfg=ie.settings(meta['settings'])
end=int(dt.datetime(2026,12,13,tzinfo=dt.timezone(dt.timedelta(hours=5.5))).timestamp())+offset
start=end-28*86400
def load(sym,only=None):
 a=meta['assets'][sym]
 with np.load(here/(sym+'.npz')) as data:
    bars={}
    for tf,step in e.TF.items():
        if only and tf!=only:continue
        raw=data[tf]
        bars[tf]=[dict(t=t,end=t+step,o=o,h=h,l=l,c=c,v=v,sp=sp*a['point']) for t,o,h,l,c,v,sp,_ in raw[:-1].tolist() if t+step<=end]
 return bars
def quote(s,b):
 a=meta['assets'][s];p=a['profile']
 return dict(p,raw_time=b['end'],bid=b['c'],ask=b['c']+b['sp'],spread=b['sp'],clock_delta=-offset,trade_mode=a['mode'],crypto=p['asset_class']=='crypto',demo_stop_advisory=True)
if __name__=='__main__':
 import cProfile,pstats
 s='BTCUSD';raw=load(s);print(meta['assets'][s],start,end)
 data={tf:v[-500:] for tf,v in raw.items()};q=quote(s,data['1m'][-1])
 pr=cProfile.Profile();pr.enable()
 for i in range(4):ins.scan(data,q,cfg,{})
 pr.disable();pstats.Stats(pr).sort_stats('cumtime').print_stats(15)
 for n,fn in [(10,lambda:ins.scan(data,q,cfg,{})),(100,lambda:e.structure(data['1m']))]:
    t=time.time()
    for i in range(n):fn()
    print((time.time()-t)/n)
