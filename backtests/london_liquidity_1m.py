"""Read-only Elefin MT5 backtest for the GBPJPY London Liquidity 1m setup."""

import csv
import json
from collections import defaultdict
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import MetaTrader5 as mt
import numpy as np

IST = timezone(timedelta(hours=5, minutes=30))
LONDON = ZoneInfo("Europe/London")
PIP = .01
OUT = Path(__file__).resolve().parent / "london_liquidity_1m_results"


def capture():
    if not mt.initialize():
        raise RuntimeError(mt.last_error())
    try:
        info = mt.symbol_info("GBPJPY")
        tick = mt.symbol_info_tick("GBPJPY")
        offset = round((tick.time - datetime.now(timezone.utc).timestamp()) / 900) * 900
        if abs(tick.time - datetime.now(timezone.utc).timestamp() - offset) > 90 or abs(offset)>14*3600:
            raise RuntimeError("A fresh GBPJPY quote is required to determine broker time")
        bars = mt.copy_rates_from_pos("GBPJPY", mt.TIMEFRAME_M1, 1, mt.terminal_info().maxbars-2)
        if bars is None or len(bars) < 100:
            raise RuntimeError(mt.last_error())
        return bars, float(info.point), offset
    finally:
        mt.shutdown()


def make_context(bars):
    buckets = defaultdict(list)
    for bar in bars:
        buckets[int(bar["time"]) // 900 * 900].append(bar)
    m15 = [(t, float(max(x["high"] for x in group)), float(min(x["low"] for x in group)))
           for t, group in sorted(buckets.items()) if len(group) == 15]
    events = []
    high_swings, low_swings = [], []
    for i in range(2, len(m15)-2):
        window = m15[i-2:i+3]
        t, high, low = m15[i]
        if window[-1][0] - window[0][0] != 3600:
            continue
        if all(high > b[1] for j,b in enumerate(window) if j != 2):
            high_swings.append((t, high))
        if all(low < b[2] for j,b in enumerate(window) if j != 2):
            low_swings.append((t, low))
        if min(len(high_swings),len(low_swings)) < 2:
            continue
        highs = high_swings[-2:]
        lows = low_swings[-2:]
        higher = highs[1][1] > highs[0][1] and lows[1][1] > lows[0][1]
        lower = highs[1][1] < highs[0][1] and lows[1][1] < lows[0][1]
        events.append((t+2700, highs[-1], lows[-1], int(higher)-int(lower)))
    return events


def day(ts, offset):
    return datetime.fromtimestamp(ts-offset, IST)


def sessions(bars, offset, london, hours):
    index = {int(b["time"]): i for i,b in enumerate(bars)}
    starts = {}
    for ts in index:
        local = day(ts, offset)
        date = local.date()
        if date in starts or local.weekday() >= 5:
            continue
        start = datetime.combine(date, datetime.min.time(), LONDON if london else IST)
        start += timedelta(hours=8) if london else timedelta(hours=13,minutes=30)
        starts[date] = int(start.timestamp()) + offset
    out = []
    for date,start in starts.items():
        length = hours*60
        if all(start+i*60 in index for i in range(-15,length)):
            out.append((str(date),index[start],index[start+(length-1)*60]))
    return out


def simulate(bars, point, offset, session_list, context, target_r, rolling=False,
             extra_slip=0.0, include_spread=True, directional_body=True,
             signal_minutes=1, spread_cap=None, spread_skips=None, delayed_reclaim=False):
    spread_point = point if include_spread else 0.0
    output = []
    context_idx = -1
    for date, first, last in session_list:
        position = None
        pending_sweep = None
        for i in range(first, last+1):
            b = bars[i]
            ts = int(b["time"])
            spread = float(b["spread"])*spread_point
            while context_idx+1 < len(context) and context[context_idx+1][0] <= ts:
                context_idx += 1
            if position:
                side, entry, stop, target, row = position
                op, high, low, close = (float(b[k]) + (spread if side < 0 else 0)
                                        for k in ("open","high","low","close"))
                hit_stop = low <= stop if side == 1 else high >= stop
                hit_tp = high >= target if side == 1 else low <= target
                if hit_stop:
                    reason, price = "SL", min(op,stop) if side == 1 else max(op,stop)
                elif hit_tp:
                    reason, price = "TP",target
                elif i == last:
                    reason, price = "Session close",close
                else:
                    continue
                price -= side*extra_slip
                move = side*(price-entry)
                row.update(exit_ist=day(ts,offset).isoformat(timespec="minutes"),exit=round(price,5),
                           reason=reason,pips=round(move/PIP,5),r=round(move/abs(entry-stop),6),
                           both_touched=int(hit_stop and hit_tp))
                output.append(row)
                position = None
                continue
            if i == last or context_idx < 0:
                continue
            signal_start = i + 1 - signal_minutes
            if signal_start < first or (ts + 60) % (signal_minutes * 60):
                continue
            signal_bars = bars[signal_start:i+1]
            signal_time = int(signal_bars[0]["time"])
            signal_context = context_idx
            while signal_context >= 0 and context[signal_context][0] > signal_time:
                signal_context -= 1
            if signal_context < 0:
                continue
            _, (ht, high), (lt, low), side = context[signal_context]
            signal_low = float(min(signal_bars["low"]))
            signal_high = float(max(signal_bars["high"]))
            signal_open = float(signal_bars[0]["open"])
            if rolling:
                high = float(max(bars[i-15:i]["high"]))
                low = float(min(bars[i-15:i]["low"]))
            ask_high = float(max(signal_bars["high"] + signal_bars["spread"] * spread_point))
            sweep_time = signal_time
            if delayed_reclaim:
                if pending_sweep and side == -pending_sweep["side"]:
                    pending_sweep = None
                if pending_sweep is None and side:
                    pivot_time, level = (lt, low) if side == 1 else (ht, high)
                    extreme = signal_low if side == 1 else signal_high
                    if (rolling or signal_time - pivot_time <= 4*3600) and side * (extreme - level) < 0:
                        pending_sweep = dict(side=side, level=level, time=signal_time,
                                             low=signal_low, high=signal_high, ask_high=ask_high)
                if pending_sweep is None:
                    continue
                pending_sweep["low"] = min(signal_low, pending_sweep["low"])
                pending_sweep["high"] = max(signal_high, pending_sweep["high"])
                pending_sweep["ask_high"] = max(ask_high, pending_sweep["ask_high"])
                side, level = pending_sweep["side"], pending_sweep["level"]
                if side * (float(b["close"]) - level) <= 0:
                    continue
                if directional_body and side * (float(b["close"]) - signal_open) <= 0:
                    continue
                signal_low, signal_high = pending_sweep["low"], pending_sweep["high"]
                ask_high = pending_sweep["ask_high"]
                sweep_time = pending_sweep["time"]
                if side == 1:
                    low = level
                else:
                    high = level
                pending_sweep = None
                long = side == 1
                short = side == -1
            else:
                if not side or (not rolling and signal_time - (lt if side==1 else ht) > 4*3600):
                    continue
                long = side==1 and signal_low < low < b["close"] and (not directional_body or b["close"] > signal_open)
                short = side==-1 and signal_high > high > b["close"] and (not directional_body or b["close"] < signal_open)
                if not (long or short):
                    continue
            nxt = bars[i+1]
            entry = float(nxt["open"]) + (float(nxt["spread"])*spread_point if long else 0) + side*extra_slip
            # For a sell, the stop sits above the highest modeled ask in the sweep candle.
            stop = (signal_low - point if long else
                    ask_high + point)
            if side*(entry-stop) <= 0 or (long and nxt["open"] <= stop) or (short and nxt["open"]+nxt["spread"]*spread_point >= stop):
                continue
            target = entry + target_r * (entry - stop)
            entry_spread = float(nxt["spread"]) * spread_point
            structural_stop = signal_low - point if long else signal_high + point
            structural_distance = side * (float(nxt["open"]) - structural_stop)
            spread_ratio = entry_spread / structural_distance if structural_distance > 0 else float("inf")
            row = dict(date=date, side="BUY" if long else "SELL",
                       signal_close_ist=day(ts+60,offset).isoformat(timespec="minutes"),
                       entry=round(entry,5), sl=round(stop,5), tp=round(target,5),
                       swept=round(low if long else high,5),
                       entry_spread_pips=round(nxt["spread"]*point/PIP,2),
                       structural_sl_pips=round(structural_distance/PIP,3),
                       spread_to_sl=round(spread_ratio,5))
            if delayed_reclaim:
                row["sweep_candle_ist"] = day(sweep_time,offset).isoformat(timespec="minutes")
                row["reclaim_delay_minutes"] = (signal_time - sweep_time) // 60
            if spread_cap is not None and spread_ratio > spread_cap + 1e-9:
                if spread_skips is not None:
                    spread_skips.append(row)
                continue
            position = side, entry, stop, target, row
    return output


def metrics(trades):
    r = np.array([x["r"] for x in trades])
    p = np.array([x["pips"] for x in trades])
    curve = np.r_[0,np.cumsum(r)]
    losses = -r[r<0].sum()
    return dict(trades=len(r), wins=int(sum(r>0)), losses=int(sum(r<0)), flat=int(sum(r==0)),
        win_pct=round(float(100*np.mean(r>0)),2) if len(r) else None,
        net_pips=round(float(p.sum()),2),net_r=round(float(r.sum()),2),
        avg_r=round(float(r.mean()),3) if len(r) else None,
        pf_r=round(float(r[r>0].sum()/losses),2) if losses else None,
        max_drawdown_r=round(float(max(np.maximum.accumulate(curve)-curve)),2),
        both_touched=sum(x["both_touched"] for x in trades))


def main():
    OUT.mkdir(exist_ok=True)
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--replay", action="store_true", help="Use the saved MT5 data")
    args = parser.parse_args()
    snapshot = OUT/"GBPJPY_M1.npz"
    if args.replay:
        with np.load(snapshot) as saved:
            bars, point, offset = saved["bars"], float(saved["point"]), int(saved["offset"])
    else:
        bars, point, offset = capture()
        np.savez_compressed(snapshot, bars=bars, point=point, offset=offset)
    context = make_context(bars)
    report = dict(first=day(int(bars[0]["time"]),offset).isoformat(),last=day(int(bars[-1]["time"]),offset).isoformat(),
                  bars=len(bars), broker_offset_hours=offset/3600, results=[])
    rows=[]
    for name,london,hours,rolling,slip,targets in [
        ("Fixed IST, M15 pivots, 3h",False,3,False,0,(1,2,4)),
        ("Fixed IST, M15 pivots, 9h",False,9,False,0,(1,2,4)),
        ("London local, M15 pivots, 3h",True,3,False,0,(1,2,4)),
        ("Fixed IST, rolling 15m, 3h",False,3,True,0,(1,2,4)),
        ("Fixed IST, M15 pivots, 3h, +0.5 pip/side",False,3,False,.005,(2,)),
        ("Fixed IST, M15 pivots, 3h, reclaim only",False,3,False,0,(1,2,4)),
        ("Fixed IST, M15 pivots, 3h, zero spread",False,3,False,0,(2,)),
    ]:
        window=sessions(bars,offset,london,hours)
        cutoff=window[2*len(window)//3][0]
        for multiple in targets:
            trades=simulate(bars,point,offset,window,context,multiple,rolling,slip,
                              include_spread=not name.endswith("zero spread"),
                              directional_body=not name.endswith("reclaim only"))
            for row in trades:
                rows.append(dict(variant=name,target_r=multiple,**row))
            summary=dict(variant=name,target_r=multiple,sessions=len(window),first_session=window[0][0],
                last_session=window[-1][0],split_date=cutoff,**metrics(trades),
                early=metrics([x for x in trades if x["date"]<cutoff]),
                late=metrics([x for x in trades if x["date"]>=cutoff]))
            if name=="Fixed IST, M15 pivots, 3h" and multiple==2:
                summary["by_side"]={side:metrics([x for x in trades if x["side"]==side]) for side in ["BUY","SELL"]}
                summary["by_month"]={m:metrics([x for x in trades if x["date"].startswith(m)])
                                     for m in sorted({x["date"][:7] for x in trades})}
                summary["median_entry_spread_pips"]=float(np.median([x["entry_spread_pips"] for x in trades]))
            report["results"].append(summary)
    with (OUT/"trades.csv").open("w",newline="",encoding="utf-8") as f:
        writer=csv.DictWriter(f,fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)
    (OUT/"summary.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(report["first"],report["last"],report["bars"])
    for r in report["results"]:
        print(*(r[k] for k in ("variant","target_r","sessions","trades","win_pct","net_pips","net_r","pf_r","max_drawdown_r","split_date")),r["late"]["net_r"])


if __name__=="__main__":
    main()
