from common import *
from concurrent.futures import ProcessPoolExecutor
import psutil
from copy import copy

class History(ie.PoolHistory):
    left=0
    def taken(self,p,cutoff):
        a=max(self.left,bisect.bisect_left(self.starts,p['available_t']))
        b=bisect.bisect_right(self.ends,cutoff)
        if a>=b:return False
        k=(b-a).bit_length()-1
        return min(self.rows[k][a],self.rows[k][b-(1<<k)])<p['p']

def one(s):
 psutil.Process().nice(psutil.BELOW_NORMAL_PRIORITY_CLASS)
 raw=load(s)
 twin,inv=ie.resolve_twin(s,meta['assets'],cfg)
 other=load(twin,'5m')['5m'] if twin else []
 otherends=[x['end'] for x in other]
 times={k:[b['end'] for b in v] for k,v in raw.items()}
 first=bisect.bisect_left(times['5m'],start)-96
 base=first-550
 original=raw['5m'][base:]
 # Compute only after right-side pivot confirmation. Filter future touches and invalidations.
 zones=ie.zones(original,'5m',cfg)
 zones.sort(key=lambda z:z['created'])
 births=[z['created'] for z in zones]
 views={}; active={1:[],-1:[]}
 for d in (1,-1):
    signed=ie.orient(original,d)
    pp=ie.pivots(signed,cfg['pivot_bars'])
    views[d]=signed,ie.atrs(signed),pp,[p['known'] for p in pp],History(signed)
 prev={};ht={};out=[];owners={};data={};ext={}
 for n in range(first-base,len(original)):
    t=original[n]['end']
    if t>=end:break
    left=n-499
    q=quote(s,original[n]);session=(cfg['bypass_killzone'] or cfg['crypto_bypass'] and q['crypto'],offset)
    for k in ('1H','4H','Daily'):
        i=bisect.bisect_right(times[k],t)
        if prev.get(k)!=i:
            data[k]=raw[k][max(0,i-500):i];prev[k]=i
            if k!='Daily':
                ht[k]=ie.zones(data[k],k,cfg)
                ext[k]={d:ie.external_swing_pools({k:data[k]},cfg,d) for d in (1,-1)}
    htf=[z for tf in ['1H','4H'] for z in ht[tf] if z['invalid_t'] is None or z['invalid_t']>=original[n-40]['t']]
    external={d:ext['4H'][d]+ext['1H'][d] for d in (1,-1)}
    j=bisect.bisect_right(otherends,t)
    tb=other[max(0,j-500):j] if j and otherends[j-1]==t else None
    zz=[]
    for z in zones[bisect.bisect_left(births,original[n-45]['t']):bisect.bisect_right(births,t)]:
        z=copy(z)
        for field in ('touch_t','invalid_t'):
            if z[field] and z[field]>t:z[field]=None
        zz.append(z)
    batch=[]
    for d in (1,-1):
        signed,atr,pp,known,history=views[d]
        bs=signed[left:n+1]; a=atr[left:n+1];history.left=left
        piv=[dict(p,i=p['i']-left,known=p['known']-left) for p in pp[bisect.bisect_left(known,left+2*cfg['pivot_bars']):bisect.bisect_right(known,n)]]
        daily=ie.orient(data['Daily'][-10:],d)
        sw=ie.sweep_at(bs,499,ie.pools(bs,piv,a,499,daily,offset,cfg,external[d],d,history))
        todo=active[d];active[d]=[]
        if sw:
            todo.extend([(n,'mm',sw),(n,'ifvg',sw)])
        if bs[-1]['l']<min(x['l'] for x in bs[-9:-1]):
            todo.append((n,'wyckoff',None))
        for origin,key,sweep in todo:
            idx=origin-left
            if idx<469:continue
            if key=='wyckoff':
                c=ins.wyckoff(bs,a,piv,htf,daily,idx,d,q,cfg,offset,dict(owners),session,t,tb,inv,external[d],external[-d],history)
                if not c:continue
                stay=c.get('context_zone') or n-origin<2
            elif key=='mm':
                c=ins.mm(bs,a,piv,zz,htf,daily,dict(sweep,i=idx),d,q,cfg,offset,dict(owners),session,t,tb,inv)
                stay=c.get('context_zone')
            else:
                c=ins.inversion(bs,a,piv,zz,htf,daily,dict(sweep,i=idx),d,q,cfg,offset,dict(owners),session,external[-d])
                stay=c.get('zone')
            if stay and not c.get('signal_t') and c['stage'] not in ('EXPIRED','INVALIDATED'):
                active[d].append((origin,key,sweep))
            if c.get('claim_t'):batch.append(c)
    accepted=set()
    for c in sorted(batch,key=lambda c:(c['claim_t'],c['key'])):
        owner=c['key'].split(':',1)[1]
        if not ie.claim(owners,c['claim_ids'],owner):continue
        if c.get('signal_t')!=t or c['stage']!='READY' or t<start or c['model'] in accepted:continue
        c['smtTwinOnline']=bool(tb)
        data['5m']=original[left:n+1]
        c=ins.live_card(c,data,q,cfg)
        if not ie.executable(c):continue
        accepted.add(c['model'])
        out.append([c['model'],t,c['d'],c['sl'],c['tp'],5,None])
 (here/(s+'.rev')).write_text(json.dumps(out,allow_nan=False))
 print(s,len(out),flush=True)
if __name__=='__main__':
 with ProcessPoolExecutor(4) as pool:list(pool.map(one,reversed(meta['assets'])))
