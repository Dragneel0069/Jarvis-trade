"""Read-only research, public market views and account-specific trade diagnostics."""
from collections import defaultdict
from datetime import datetime, timezone
from pathlib import Path
from urllib.request import Request, urlopen
from urllib.parse import urlencode
import json
import math
import random
import statistics
import threading
import time

ROOT = Path(__file__).resolve().parent
ARCHIVE = ROOT.parent / "Nautilus_Research_Lab" / "data"
FUTURES = {"GC=F": "COMEX Gold futures", "SI=F": "COMEX Silver futures", "HG=F": "COMEX Copper futures"}
CRYPTO = {"BTCUSD": "XBTUSD", "ETHUSD": "ETHUSD", "SOLUSD": "SOLUSD"}
_cache = {}
_depth_history = defaultdict(list)
_lock = threading.Lock()


def public_json(url):
    request = Request(url, headers={"User-Agent": "Mozilla/5.0 JarvisResearch/1.0"})
    with urlopen(request, timeout=12) as response:
        return json.loads(response.read(12_000_000))


def cached(key, seconds, loader):
    with _lock:
        old = _cache.get(key)
        if old and time.monotonic() - old[0] < seconds:
            return old[1]
    result = loader()
    with _lock:
        _cache[key] = (time.monotonic(), result)
    return result


def catalog():
    return {"instruments": [{"symbol": s, "label": label, "market": "Futures", "group": "COMEX",
                             "decimals": 2} for s, label in FUTURES.items()]}


def futures(symbol, interval):
    if symbol not in FUTURES or interval not in ("5m", "15m", "1h", "1d"):
        raise ValueError("Select a supported COMEX contract and interval")
    def fetch():
        query = urlencode({"range": "5d" if interval in ("5m", "15m") else "1mo", "interval": interval})
        from urllib.parse import quote
        result = public_json("https://query1.finance.yahoo.com/v8/finance/chart/" + quote(symbol, safe="") + "?" + query)["chart"]["result"][0]
        meta = result["meta"]
        if meta.get("exchangeName") != "CMX" and meta.get("fullExchangeName") != "COMEX":
            raise ValueError("Provider did not identify the contract as COMEX")
        values = result["indicators"]["quote"][0]
        candles = []
        for i, stamp in enumerate(result["timestamp"]):
            prices = [values[k][i] for k in ("open", "high", "low", "close")]
            if any(v is None or not math.isfinite(v) for v in prices):
                continue
            candles.append(dict(zip(("o", "h", "l", "c"), prices),
                                t=datetime.fromtimestamp(stamp, timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
                                v=values.get("volume", [0]*len(result["timestamp"]))[i] or 0))
        if not candles:
            raise ValueError("COMEX provider returned no candles")
        return dict(symbol=symbol, interval=interval, market="Futures", label=FUTURES[symbol],
                    source="Yahoo Finance / COMEX delayed, rolling front contract", decimals=2,
                    currency="USD", is_live=False, candles=candles, provider_time=meta.get("regularMarketTime"))
    return cached(("futures",symbol,interval), 30, fetch)


def stats(values):
    total = peak = drawdown = 0.0
    curve = [0.0]
    for x in values:
        total += x
        peak = max(peak, total)
        drawdown = max(drawdown, peak-total)
        curve.append(round(total, 4))
    win = sum(x > 0 for x in values)
    loss = -sum(x for x in values if x < 0)
    return dict(trades=len(values), wins=win, win_rate=round(100*win/len(values),2) if values else None,
                net=round(total,4), drawdown=round(drawdown,4),
                pf=round(sum(x for x in values if x > 0)/loss,3) if loss else None, curve=curve)


def monte_carlo(daily, seed=42):
    if len(daily) < 10:
        return {"status": "At least 10 observed session days required"}
    rng = random.Random(seed)
    outcomes = []
    for _ in range(500):
        sample = []
        while len(sample) < 60:
            index = rng.randrange(len(daily))
            sample.extend(daily[(index+j)%len(daily)] for j in range(5))
        result = stats(sample[:60])
        outcomes.append((result["net"],result["drawdown"]))
    def percentile(values, p):
        return round(sorted(values)[int((len(values)-1)*p)], 3)
    return dict(paths=500, sessions=60, p05_net=percentile([x[0] for x in outcomes],.05),
                median_net=percentile([x[0] for x in outcomes],.5),
                p95_drawdown=percentile([x[1] for x in outcomes],.95))


def research_report(rows, model="", symbol=""):
    rows = sorted([r for r in rows if r.get("status")=="Closed" and isinstance(r.get("pnl"),(int,float))
                   and r.get("closed")], key=lambda r:r["closed"])
    # Portfolio uses all market outcomes, including inactive historical models.
    groups = defaultdict(lambda: defaultdict(float))
    for r in rows:
        day = datetime.fromtimestamp(r["closed"], timezone.utc).date().isoformat()
        groups[r["model"]][day] += r["pnl"]
    days = sorted({d for g in groups.values() for d in g})
    names = sorted(groups)
    series = {k:[groups[k].get(d,0) for d in days] for k in names}
    def correlation(a,b):
        if len(a)<3 or not statistics.pstdev(a) or not statistics.pstdev(b):
            return None
        return round(statistics.correlation(a,b),3)
    selected=[r for r in rows if (not model or r["model"]==model) and (not symbol or r["symbol"]==symbol)]
    breakdown=[]
    for k in sorted({(r["model"],r["symbol"],r.get("entry_condition") or "Unlabelled") for r in selected}):
        vals=[r["pnl"] for r in selected if (r["model"],r["symbol"],r.get("entry_condition") or "Unlabelled")==k]
        breakdown.append(dict(model=k[0],symbol=k[1],condition=k[2],**stats(vals)))
    return dict(models=names,symbols=sorted({r["symbol"] for r in rows}), summary=stats([r["pnl"] for r in selected]),
                breakdown=breakdown, trades=selected[-250:], portfolio=[dict(model=k,**stats(series[k])) for k in names],
                correlation={"names":names,"values":[[correlation(series[a],series[b]) for b in names] for a in names]},
                monte_carlo=monte_carlo([sum(series[k][i] for k in names) for i in range(len(days))]),
                daily_series=series, days=days, observed_days=len(days),basis="Verified account closes, realized P/L only. No unrecorded or open positions inferred.")


def order_flow(symbol):
    if symbol not in CRYPTO:
        raise ValueError("Classified exchange tape available for BTCUSD, ETHUSD and SOLUSD. COMEX/Elefin depth entitlement is not configured.")
    pair = CRYPTO[symbol]
    def fetch():
        tape = public_json("https://api.kraken.com/0/public/Trades?" + urlencode({"pair":pair,"count":500}))
        depth = public_json("https://api.kraken.com/0/public/Depth?" + urlencode({"pair":pair,"count":20}))
        if tape["error"] or depth["error"]:
            raise ValueError("Kraken public data unavailable")
        raw = next(v for k,v in tape["result"].items() if k!="last")
        book = next(iter(depth["result"].values()))
        levels = defaultdict(lambda: [0.,0.])
        cumulative = 0.; cvd=[]; footprint=[]; absorption=[]
        buckets=defaultdict(lambda: [0.,0.,0.,0.])
        for row in raw:
            price, size, stamp = map(float,row[:3])
            buy = row[3]=="b"
            levels[price][0 if buy else 1]+=size
            cumulative += size if buy else -size
            cvd.append([stamp,cumulative])
            bucket=buckets[int(stamp//60)*60]
            if bucket[0]==0: bucket[0]=price
            bucket[1]=price
            bucket[2 if buy else 3]+=size
        for p,(buy,sell) in sorted(levels.items(),reverse=True):
            footprint.append(dict(price=p,buy=buy,sell=sell,delta=buy-sell))
        for stamp,(op,cl,buy,sell) in sorted(buckets.items()):
            if buy+sell and abs(buy-sell)/(buy+sell)>=.7 and (cl-op)*(buy-sell)<=0:
                absorption.append(dict(time=stamp,delta=buy-sell,price_change=cl-op))
        with _lock:
            series=_depth_history[symbol]
            series.append(dict(time=int(time.time()),bids=book["bids"],asks=book["asks"]))
            del series[:-60]
            heatmap=list(series)
        return dict(symbol=symbol,source="Kraken spot public trade tape and sampled depth",cvd=cvd,
                    heatmap=heatmap,
                    footprint=footprint,book=book,absorption=absorption,trade_count=len(raw),
                    volume_profile=sorted(footprint,key=lambda x:x["buy"]+x["sell"],reverse=True)[:15])
    return cached(("flow",symbol),8,fetch)
_jobs = {}
_job_lock = threading.Lock()


def launch(symbol, days, account, model='mtf_liquidity_sd', secondary=''):
    import subprocess, sys, secrets
    from strategy_names import LABELS
    if model not in LABELS or (secondary and (secondary not in LABELS or secondary==model)):
        raise ValueError("Select an active strategy")
    available=json.loads((ARCHIVE/"catalog.json").read_text())["symbols"]
    if symbol not in available or days not in (3,7,14):
        raise ValueError("Select an archived symbol and 3, 7 or 14 days")
    with _job_lock:
        if any(p.poll() is None for p,_,_ in _jobs.values()):
            raise ValueError("A research experiment is already running")
        job=secrets.token_hex(16)
        folder=ROOT/"data"/"strategy_lab"/account
        folder.mkdir(parents=True,exist_ok=True)
        output=folder/(job+".json")
        proc=subprocess.Popen([sys.executable,str(ROOT/"strategy_lab_replay.py"),symbol,str(days),str(output),"--model",model,"--secondary",secondary],
                              cwd=ROOT,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,
                              creationflags=getattr(subprocess,"CREATE_NO_WINDOW",0)|getattr(subprocess,"BELOW_NORMAL_PRIORITY_CLASS",0))
        _jobs[job]=(proc,output,account)
        return {"job":job,"status":"running"}


def job_status(job,account):
    with _job_lock:
        entry=_jobs.get(job)
    import re
    if not re.fullmatch(r"[0-9a-f]{32}",job):
        raise ValueError("Unknown experiment")
    if entry:
        if entry[2]!=account:
            raise ValueError("Unknown experiment for this account")
        proc,path,_=entry
        if proc.poll() is None:
            return {"status":"running"}
    else:
        path=ROOT/"data"/"strategy_lab"/account/(job+".json")
        if not path.is_file():
            raise ValueError("Unknown or incomplete experiment for this account")
    if not path.is_file():
        return {"status":"failed","error":"Research process exited without a report"}
    result=json.loads(path.read_text(encoding="utf8"))
    return {"status":"failed" if "error" in result else "complete","result":result}

def wickline_run(job, account, variant=""):
    status=job_status(job,account)
    if status["status"]!="complete":
        raise ValueError("Research result is not ready")
    report=status["result"]
    fills=[]
    from datetime import datetime
    for trade in report["trades"]:
        if variant and trade["variant"]!=variant:
            continue
        for which,side in (("entry",trade["side"]),("exit","SELL" if trade["side"]=="BUY" else "BUY")):
            dt=datetime.fromisoformat(trade[which+"_IST"])
            if dt.tzinfo is None:
                continue
            stamp=int(dt.timestamp())//300*300
            fills.append(dict(t=datetime.fromtimestamp(stamp,timezone.utc).strftime("%Y-%m-%dT%H:%M:%S"),
                              side=side.title(),price=trade[which]))
    if not report.get("chart"):
        raise ValueError("This report has no candle snapshot")
    return dict(symbol=report["symbol"],interval="5m",offset=0,market="Forex",strategy=report["model"],
                source="Elefin archived replay",bars=report["chart"],fills=fills)

def saved_experiments(account):
    folder=ROOT/"data"/"strategy_lab"/account
    result=[]
    for path in sorted(folder.glob("*.json"),key=lambda p:p.stat().st_mtime,reverse=True)[:40]:
        try:
            value=json.loads(path.read_text(encoding="utf8"))
            if "error" in value:
                continue
            result.append(dict(job=path.stem,model=value["model"],symbol=value["symbol"],
                               first=value["first"],last=value["last"]))
        except (OSError,ValueError,KeyError):
            continue
    return result
