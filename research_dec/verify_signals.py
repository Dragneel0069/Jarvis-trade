from common import *
import collections
def verify():
 matched=collections.Counter();issues=[]
 for s in meta['assets']:
    while not all((here/(s+ext)).exists() for ext in ('.rev','.smc')):time.sleep(2)
    raw=load(s);times={k:[v['end'] for v in b] for k,b in raw.items()}
    twin,inv=ie.resolve_twin(s,meta['assets'],cfg)
    other=load(twin,'5m')['5m'] if twin else []
    for ext in ('.smc','.rev'):
        for k,t,d,sl,tp,tf,first in json.loads((here/(s+ext)).read_text()):
            if k.startswith('jarvis'):continue
            data={}
            for name,v in raw.items():
                i=bisect.bisect_right(times[name],t)
                data[name]=v[max(0,i-500):i]
            q=quote(s,data['1m'][-1 if ext=='.smc' else -1])
            if ext=='.rev':
                q=quote(s,data['5m'][-1])
                tb=[b for b in other if b['end']<=t][-500:]
                c=next(c for c in ins.scan(data,q,cfg,{},tb or None,inv) if c['model']==k)
            else:
                c=next(c for c in e.analyze(data,q,include_sniper=True)['models'] if c['model']==k)
            if c.get('signal_t')==t and c.get('sl')==sl and c.get('tp')==tp and c.get('d')==d:matched[k]+=1
            else:issues.append([s,k,t,c['stage'],c.get('reason')])
    print(s,dict(matched),len(issues),flush=True)
 (here/'verified.json').write_text(json.dumps(dict(matches=matched,issues=issues)))
if __name__=='__main__':verify()
