"""Run with project venv. Read only the archived candles. No MT5 session."""
from common import load, e, meta, start, end, quote, here, bisect, json
import course4h_v2 as v2
from concurrent.futures import ProcessPoolExecutor
from pathlib import Path

out=here/"comparison_4h"
variants={"Old":None,"Zones+shift":dict(swing=False,continuation=False),
          "Swing":dict(continuation=False),"New":dict()}
def collect(s):
    h=load(s,'4H')['4H']
    m=load(s,'15m')['15m']
    ht_times=[b['end'] for b in h]
    last=-1
    rows=[]
    for i,b in enumerate(m):
        t=b["end"]
        if not start<=t<end:
            continue
        k=bisect.bisect_right(ht_times,t)
        if k!=last:
            ht=e.structure(h[max(0,k-500):k])
            last=k
        if not ht["bos"]:
            continue
        bars=m[max(0,i-499):i+1]
        if ht["bos"]["t"]<bars[0]["t"] or t-ht["bos"]["t"]>604800:
            continue
        lt=e.structure(bars)
        q=quote(s,b)
        for label,opts in variants.items():
            results=[e.three(ht,lt,bars,q,t)] if opts is None else v2.scan(ht,lt,bars,q,t,**opts)
            for c in results:
                if c.get("signal_t")!=t or c["stage"]!="READY":
                    continue
                rows.append(dict(variant=label,symbol=s,t=t,d=c["d"],sl=c["sl"],tp=c["tp"],
                         original=c["entry"],key=c["key"],path=c.get("pathway","retest"),
                         shift=c.get("shift"),sweep=c.get("sweep"),origin=c["zone"]["t"]))
    old=[(x["t"],x["d"],x["sl"],x["tp"]) for x in rows if x["variant"]=="Old"]
    expected=[tuple(x[1:5]) for x in json.loads((here/(s+".smc")).read_text()) if x[0]=="course4h"]
    assert old==expected,(s,old,expected)
    return rows

if __name__=="__main__":
    out.mkdir(exist_ok=True)
    with ProcessPoolExecutor(3) as pool:
        rows=[r for group in pool.map(collect,meta["assets"]) for r in group]
    (out/"signals.json").write_text(json.dumps(rows,indent=2))
    from collections import Counter
    print(Counter((r["variant"],r["path"]) for r in rows))
