"""Compare the original GBPJPY entry with a five-minute sweep and spread limit."""
import csv
import json

import numpy as np

from london_liquidity_1m import OUT, day, make_context, metrics, sessions, simulate


def main():
    with np.load(OUT / "GBPJPY_M1.npz") as saved:
        bars, point, offset = saved["bars"], float(saved["point"]), int(saved["offset"])
    window = sessions(bars, offset, False, 3)
    context = make_context(bars)
    cutoff = window[2 * len(window) // 3][0]
    runs = []
    ledger = []
    for minutes, cap in [(1, None), (5, None), (5, .25), (5, .50), (5, .75), (5, 1.0)]:
        for target in (1, 2, 4):
            skipped = []
            trades = simulate(
                bars, point, offset, window, context, target,
                signal_minutes=minutes, spread_cap=cap, spread_skips=skipped,
            )
            report = {
                "signal_minutes": minutes,
                "spread_cap": cap,
                "target_r": target,
                "spread_skips": len(skipped),
                **metrics(trades),
                "early": metrics([x for x in trades if x["date"] < cutoff]),
                "late": metrics([x for x in trades if x["date"] >= cutoff]),
                "median_entry_spread_pips": float(np.median(
                    [x["entry_spread_pips"] for x in trades]
                )) if trades else None,
            }
            runs.append(report)
            for status, rows in (("Trade", trades), ("Spread skip", skipped)):
                ledger.extend(dict(signal_minutes=minutes, spread_cap=cap, target_r=target,
                                   status=status, **row) for row in rows)
            print(minutes, cap, target, *(report[k] for k in (
                "trades", "spread_skips", "win_pct", "net_pips", "net_r", "max_drawdown_r",
            )), "late", report["late"]["net_r"])
    old = json.loads((OUT / "summary.json").read_text(encoding="utf-8"))
    for original, repeat in zip(old["results"][:3], runs[:3]):
        for key in ("trades", "wins", "losses", "net_pips", "net_r", "max_drawdown_r"):
            assert original[key] == repeat[key], key
    destination = OUT.parent / "london_liquidity_5m_results"
    destination.mkdir(exist_ok=True)
    report = dict(bars=len(bars), first_bar=day(int(bars[0]["time"]), offset).isoformat(),
                  last_bar=day(int(bars[-1]["time"]), offset).isoformat(),
                  sessions=len(window), first_session=window[0][0], last_session=window[-1][0],
                  split_date=cutoff, results=runs)
    (destination / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    fields = list(dict.fromkeys(key for row in ledger for key in row))
    with (destination / "trades_and_skips.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=fields)
        writer.writeheader()
        writer.writerows(ledger)


if __name__ == "__main__":
    main()
