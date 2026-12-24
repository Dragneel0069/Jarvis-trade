"""Offline retraining and chronological evaluation of XAUUSD paper models."""

import argparse
import csv
import hashlib
import json
from datetime import datetime
from itertools import combinations, groupby
from pathlib import Path
from statistics import StatisticsError, correlation

import gold_lab as lab
from gold_rules import RECIPES


def sessions(path):
    if path.suffix.lower() == ".zip":
        from io import BytesIO
        from zipfile import ZipFile

        import pandas as pd

        with ZipFile(path) as archive:
            frame = pd.read_parquet(BytesIO(archive.read("Gold/xau.parquet")))
        if not frame["delay_ms"].between(0, 4999).all():
            raise ValueError("Delayed archive quote")
        rows = []
        for dt, r in frame.iterrows():
            if dt.tzinfo is None or dt.timestamp() % 300:
                raise ValueError("Invalid archive timestamp")
            rows.append(
                dict(
                    time=int(dt.timestamp()),
                    **{
                        k: float(r[k])
                        for k in ("open", "high", "low", "close", "bid", "ask")
                    },
                )
            )
        yield from grouped(rows)
        return
    yield from csv_sessions(path)


def csv_sessions(path):
    with path.open(encoding="utf-8-sig", newline="") as f:
        rows = []
        for row in csv.DictReader(f):
            dt = datetime.fromisoformat(row["timestamp"])
            if not dt.tzinfo or dt.microsecond:
                raise ValueError("Use timezone-aware bar boundaries")
            rows.append(
                dict(
                    time=int(dt.timestamp()),
                    **{
                        k: float(row[k])
                        for k in ("open", "high", "low", "close", "bid", "ask")
                    },
                )
            )
    yield from grouped(rows)


def grouped(rows):
    for _, items in groupby(rows, key=lambda row: lab.date(row["time"])):
        bars = list(items)
        lab.validate(bars)
        if len(bars) != 73:
            raise ValueError("Require 73 rows per session including exit quote")
        yield bars


def example(bars, key, opportunity):
    i, side = opportunity
    q = bars[i]
    entry = q["ask" if side > 0 else "bid"]
    exit_price = bars[-1]["bid" if side > 0 else "ask"]
    net = side * (exit_price - entry) - 2 * lab.SLIP
    return lab.features(bars[:i], key, side, q["ask"] - q["bid"]), net


def diagnostics(days, model):
    """Score every first signal independently of portfolio halts or stops."""
    results = {
        str(k): {"signals": 0, "accepted": 0, "net": 0, "filtered_net": 0}
        for k in RECIPES
    }
    for bars in days:
        for key, opportunity in lab.opportunities(bars).items():
            x, net = example(bars, key, opportunity)
            row = results[str(key)]
            row["signals"] += 1
            row["net"] = round(row["net"] + net, 4)
            if lab.probability(model["weights"], x) >= lab.THRESHOLD:
                row["accepted"] += 1
                row["filtered_net"] = round(row["filtered_net"] + net, 4)
    return results


def train(days):
    if len(days) < 100:
        raise ValueError("Require 100 training days")
    samples = []
    history = {k: [] for k in RECIPES}
    for bars in days:
        first = lab.opportunities(bars)
        for key, series in history.items():
            if key not in first:
                series.append(0)
                continue
            x, net = example(bars, key, first[key])
            series.append(net)
            samples.append((x, int(net > 0)))
    if len({y for _, y in samples}) != 2:
        raise ValueError("Need both winning and losing observations")
    correlations = {}
    for a, b in combinations(sorted(RECIPES), 2):
        try:
            correlations[f"{a}:{b}"] = round(correlation(history[a], history[b]), 6)
        except StatisticsError:
            pass
    return {
        "until": lab.date(days[-1][0]["time"]),
        "weights": lab.fit(samples),
        "recipes": list(RECIPES),
        "correlations": correlations,
        "samples": len(samples),
        "training_days": len(days),
    }


def replay(days, model):
    book = {}
    for bars in days:
        first = lab.opportunities(bars)
        for i, q in enumerate(bars[1:], 1):
            snap = {
                "symbol": "XAUUSD",
                "time": q["time"],
                "bid": q["bid"],
                "ask": q["ask"],
                "bars": bars[:i],
            }
            lab.tick(
                book, snap, model, first={k: v for k, v in first.items() if v[0] <= i}
            )
    pnl = [r["net"] for r in book["trades"]]
    return {
        "trades": len(pnl),
        "net": round(sum(pnl), 4),
        "stress": round(sum(pnl) - 0.8 * len(pnl), 4),
        "drift": lab.drift(pnl),
        "wins": sum(p > 0 for p in pnl),
    }


def evaluate(days, split):
    from datetime import date

    split = date.fromisoformat(split).isoformat()
    dates = [lab.date(d[0]["time"]) for d in days]
    if dates != sorted(set(dates)) or split < "2026-09-19":
        raise ValueError("Keep sessions chronological and test after Strata selection")
    i = sum(d < split for d in dates)
    if len(days) - i < 30:
        raise ValueError("Require 30 later test sessions")
    model = train(days[:i])
    model["data_sha256"] = hashlib.sha256(
        json.dumps(days, sort_keys=True, allow_nan=False).encode()
    ).hexdigest()
    model["version"] = "evaluation"
    filtered = replay(days[i:], model)
    baseline = replay(days[i:], model | {"weights": [10] + [0] * 15})
    model.update(
        diagnostics=diagnostics(days[i:], model),
        filtered=filtered,
        baseline=baseline,
        test_days=len(days) - i,
        test_end=dates[-1],
    )
    model["eligible"] = lab.eligible(model)
    model["version"] = lab.version(model)
    return model


def approve(model, version):
    if (
        version != model["version"]
        or not model["eligible"]
        or version != lab.version(model)
        or not lab.eligible(model)
    ):
        raise ValueError("Candidate failed validation or approval version differs")
    target = Path(__file__).with_name("data") / "gold_model.json"
    target.parent.mkdir(exist_ok=True)
    if (
        target.exists()
        and json.loads(target.read_text())["test_end"] >= model["test_end"]
    ):
        raise ValueError("Require a newer validation period")
    tmp = target.with_suffix(".tmp")
    tmp.write_text(json.dumps(model, indent=2))
    tmp.replace(target)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, help="CSV or Strata xau-study.zip")
    parser.add_argument("--split", default="2026-09-19")
    parser.add_argument("--approve")
    args = parser.parse_args()
    model = evaluate(list(sessions(args.archive)), args.split)
    print(json.dumps(model, indent=2))
    if args.approve:
        approve(model, args.approve)
