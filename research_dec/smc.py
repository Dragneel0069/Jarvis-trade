from common import *
from playbook.models import analyze
from playbook.feed import Bar
from strategy_alignment import model_alignment
import concurrent.futures,psutil
class Lazy(dict):
 def __missing__(self,k):
    assert k=='1m'
    self[k]=e.structure(self.b)
    return self[k]
def one(s):
 psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
 raw=load(s)
 states=Lazy();idx={};data={};times={tf:[b['end'] for b in group] for tf,group in raw.items()}
 seen=set();result=[]
 for b in raw['1m']:
    t=b['end']
    if t<start or t>=end:continue
    q=quote(s,b); changed=set()
    for tf,ts in times.items():
        i=bisect.bisect_right(ts,t)
        if idx.get(tf)==i:continue
        idx[tf]=i;changed.add(tf)
        data[tf]=raw[tf][max(0,i-500):i]
        if tf=='1m':
            states.pop(tf,None);states.b=data[tf]
        else:states[tf]=e.structure(data[tf])
    assert min(map(len,data.values()))>=100
    cards=[e.five(states['5m'],data['1m'],q,t),e.sniper.scan(states,data,q,t)]
    if '5m' in changed:
        cards.extend([e.volume(states['5m'],data['5m'],q,t),e.flip(states['15m'],states['5m'],data['5m'],q,t)])
    if '15m' in changed:
        cards.extend([e.simple(states['15m'],data['15m'],q,t),e.three(states['4H'],states['15m'],data['15m'],q,t)])
    for c in cards:
        k=c['model']
        if c.get('signal_t')!=t or not (c['stage']=='READY' or k=='flip' and c['stage']=='REVIEW' and c['reason'].startswith('Flip + Sweep proxy complete')):continue
        if k in ('five','volume','sniper') and not model_alignment(states,c)['aligned']:continue
        key=k,c['key'],c['d']
        if key in seen:continue
        seen.add(key)
        result.append([k,t,c['d'],c['sl'],c['tp'],None,None])
 a=meta['assets'][s]
 bars=[Bar(x['t']-offset,x['o'],x['h'],x['l'],x['c'],x['v'],x['sp']) for x in raw['5m']]
 for p in analyze(bars,[],dict(tick=a['profile']['min_tick'],lotMin=a['lot'],lotStep=.01),dict(enabled=[4,7],lots=a['lot'],**meta['options'])):
    if start<=p['time']+offset<end:
        result.append(['jarvis'+str(p['k']),p['time']+offset,p['d'],p['sl'],p['tp'],p['tf'],p.get('tp1')])
 (here/(s+'.smc')).write_text(json.dumps(result,allow_nan=False))
 print(s,len(result),flush=True)
if __name__=='__main__':
 with concurrent.futures.ProcessPoolExecutor(4) as pool:list(pool.map(one,meta['assets']))
