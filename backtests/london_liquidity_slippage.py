"""Replay GBPJPY with 4R, adverse fills, and spread caps on M5 and M15."""
import csv
import json

import numpy as np

from london_liquidity_1m import OUT, PIP, make_context, metrics, sessions, simulate


def main():
    with np.load(OUT / "GBPJPY_M1.npz") as saved:
        bars, point, offset = saved["bars"], float(saved["point"]), int(saved["offset"])
    window = sessions(bars, offset, False, 3)
    cutoff = window[2 * len(window) // 3][0]
    context = make_context(bars)
    runs, ledger = [], []
    import argparse
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--delayed-reclaim", action="store_true")
    args = parser.parse_args()
    runs_config = [(5, 2), (5, 4)] if args.delayed_reclaim else [(5, 4), (15, 4)]
    for minutes, target in runs_config:
        for cap_percent in (None, *range(50, 76)):
            skipped = []
            rows = simulate(
                bars, point, offset, window, context, target,
                extra_slip=0.5 * PIP, signal_minutes=minutes,
                spread_cap=None if cap_percent is None else cap_percent / 100,
                spread_skips=skipped, delayed_reclaim=args.delayed_reclaim,
            )
            summary = {
                "signal_minutes": minutes,
                "target_r": target,
                "cap_pct": cap_percent,
                "spread_skips": len(skipped),
                "later_reclaims": sum(row.get("reclaim_delay_minutes", 0) > 0 for row in rows),
                **metrics(rows),
                "early": metrics([row for row in rows if row["date"] < cutoff]),
                "late": metrics([row for row in rows if row["date"] >= cutoff]),
            }
            runs.append(summary)
            for status, batch in (("Trade", rows), ("Spread skip", skipped)):
                ledger.extend(dict(signal_minutes=minutes, target_r=target, cap_pct=cap_percent,
                                   status=status, **row) for row in batch)
            print(minutes, target, cap_percent, len(rows), len(skipped), summary["win_pct"],
                  summary["net_pips"], summary["net_r"], summary["max_drawdown_r"],
                  summary["early"]["net_r"], summary["late"]["net_r"])
    report = dict(bars=len(bars), sessions=len(window), first_session=window[0][0],
                  last_session=window[-1][0], split_date=cutoff, delayed_reclaim=args.delayed_reclaim,
                  slippage_pips_each_side=0.5, results=runs)
    folder = ("london_liquidity_reclaim_results" if args.delayed_reclaim
              else "london_liquidity_slippage_results")
    destination = OUT.parent / folder
    destination.mkdir(exist_ok=True)
    (destination / "summary.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    with (destination / "trades_and_skips.csv").open("w", newline="", encoding="utf-8") as file:
        writer = csv.DictWriter(file, fieldnames=list(dict.fromkeys(k for row in ledger for k in row)))
        writer.writeheader()
        writer.writerows(ledger)


if __name__ == "__main__":
    main()
