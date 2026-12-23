"""Paired London ORB comparison on archived Elefin candles. No terminal access."""
from collections import Counter
from bisect import bisect_right
import csv
import json

from common import load, meta, start, end, offset, here, np, e
from playbook.feed import Bar
from playbook.models import analyze
from score_4h import simulate, summary, stamp

PATHS = ("adverse", "favorable", "delayed")


def compare():
    results = []
    trades = []
    excluded = []
    by_symbol = []
    curves = {(version, path): np.zeros((end-start)//60)
              for version in ("Current", "1H aligned") for path in PATHS}
    signal_counts = Counter()
    for symbol, asset in meta["assets"].items():
        data = load(symbol)
        m5 = [Bar(b["t"]-offset, b["o"], b["h"], b["l"], b["c"], b["v"], b["sp"])
              for b in data["5m"]]
        hours = data["1H"]
        hour_closes = [b["end"] for b in hours]
        minutes = [b for b in data["1m"] if start <= b["t"] < end]
        idx = {b["t"]: i for i, b in enumerate(minutes)}
        info = dict(tick=asset["profile"]["min_tick"], lotMin=asset["lot"], lotStep=.01)
        found = analyze(m5, [], info, dict(enabled=[4], orbRetest=False, lots=asset["lot"]), orb_trend_filter=False)
        symbol_trades = []
        symbol_curves = {k: np.zeros_like(v) for k, v in curves.items()}
        for signal in found:
            t = signal["time"] + offset
            if not start <= t < end:
                continue
            count = bisect_right(hour_closes, t)
            trend = e.structure(hours[max(0,count-500):count])["d"]
            direction = signal["d"]
            signal_counts["All"] += 1
            signal_counts["Aligned" if direction == trend else "Unconfirmed" if not trend else "Opposed"] += 1
            x = dict(symbol=symbol, t=t, d=direction, sl=signal["sl"], tp=signal["tp"],
                     original=signal["entry"], variant="Current", path="Opening range break")
            for path in PATHS:
                changes = np.zeros_like(curves["Current", path])
                trade, why = simulate(x, minutes, idx, changes, path)
                if trade is None:
                    if path == "adverse":
                        excluded.append(dict(symbol=symbol, signal_IST=stamp(t), side=direction,
                                             trend_1h=trend, reason=why))
                    continue
                for version in ("Current", "1H aligned"):
                    if version == "1H aligned" and direction != trend:
                        continue
                    symbol_curves[version, path] += changes
                    symbol_trades.append(dict(trade, variant=version, trend_1h=trend))
        for (version,path), curve in symbol_curves.items():
            selected = [r for r in symbol_trades if (r["variant"],r["sequence"]) == (version,path)]
            by_symbol.append(summary(version,path,symbol,selected,curve))
            curves[version,path] += curve
        trades.extend(symbol_trades)
    for (version,path), curve in curves.items():
        selected = [r for r in trades if (r["variant"],r["sequence"]) == (version,path)]
        results.append(summary(version,path,"All",selected,curve))
    out = here / "london_orb_comparison"
    out.mkdir(exist_ok=True)
    for name, rows in (("summary",results),("by_symbol",by_symbol),("trades",trades),("execution_skips",excluded)):
        if rows:
            with (out / (name+".csv")).open("w",newline="",encoding="utf-8-sig") as f:
                writer = csv.DictWriter(f,fieldnames=list(rows[0]))
                writer.writeheader()
                writer.writerows(rows)
    print(stamp(start), stamp(end), len(meta["assets"]), dict(signal_counts))
    print(json.dumps(results,indent=2))
    cut = [r for r in trades if r["sequence"]=="adverse" and r["variant"]=="Current"
           and r["trend_1h"] != (1 if r["side"]=="BUY" else -1)]
    print("Removed", Counter("win" if r["USD"]>1e-6 else "loss" if r["USD"]<-1e-6 else "flat" for r in cut))
    print("Skips", Counter(r["reason"] for r in excluded))
    print("Exit types", Counter(r["reason"] for r in trades if r["sequence"]=="adverse"))

if __name__ == "__main__":
    compare()
