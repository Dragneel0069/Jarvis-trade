"""Shared M5 vote scanner. Each recipe can trigger once per six-hour window."""

import math

from core.institutional_engine import offset_seconds
from gold_rules import RECIPES, votes

LABELS = {f"strata{k}": f"Strata {k} · {name}" for k, name in RECIPES.items()}
CHECKS = [
    "Closed M5 candles",
    "Required votes agree",
    "First signal in window",
    "Protective levels valid",
]
WINDOW = 21600


def window(t):
    # Four windows per day, retaining the study's 09:15 IST opening.
    return t - (t - 13500) % WINDOW


def wait(reason):
    return [
        {
            "model": k,
            "name": name,
            "tf": 5,
            "stage": "WAIT",
            "reason": reason,
            "checks": [],
            "d": 0,
            "direction": "Wait",
            "key": "",
        }
        for k, name in LABELS.items()
    ]


def scan(item, bars, quote, revision):
    offset = offset_seconds(quote, {"broker_utc_offset_minutes": None})
    now = quote.get("raw_time")
    if offset is None or not bars or not now or not 0 <= now - bars[-1]["end"] < 300:
        return wait("Waiting for synchronized M5 candles")
    end = bars[-1]["end"]
    start = window(end - 300 - offset) + offset
    if end >= start + WINDOW:
        return wait("Window closed · waiting for the next M5 close")
    key = (revision, start, end)
    if item.get("ranked_key") != key:
        series = []
        for b in reversed(bars):
            if b["t"] < start:
                break
            if b["end"] != b["t"] + 300 or (series and b["end"] != series[-1]["t"]):
                return wait("Incomplete M5 window")
            series.append(b)
        series.reverse()
        if not series or bars[0]["t"] > start:
            return wait("Waiting for M5 history")
        rows = [
            {"open": b["o"], "high": b["h"], "low": b["l"], "close": b["c"]}
            for b in series
        ]
        first = {}
        for i, ballot in enumerate(votes(rows)):
            for recipe, d in ballot.items():
                if d:
                    first.setdefault(f"strata{recipe}", (i, d))
        item["ranked_data"] = (first, series[-5:], len(rows))
        item["ranked_key"] = key
    first, recent, n = item["ranked_data"]
    cards = wait("Waiting for the first qualifying M5 close")
    tick = quote.get("min_tick")
    for card in cards:
        signal = first.get(card["model"])
        if not signal:
            continue
        i, d = signal
        if i != n - 1:
            card["reason"] = "First signal already passed · no late entry"
            continue
        if not tick or tick <= 0 or not math.isfinite(tick):
            card["reason"] = "Missing broker tick size"
            continue
        entry = recent[-1]["c"]
        edge = min(b["l"] for b in recent) if d > 0 else max(b["h"] for b in recent)
        sl = (
            math.floor(edge / tick) - 1 if d > 0 else math.ceil(edge / tick) + 1
        ) * tick
        tp = entry + 4 * (entry - sl)
        if not (sl > 0 and tp > 0 and d * (entry - sl) > 0):
            card["reason"] = "Invalid protective levels"
            continue
        card.update(
            d=d,
            direction="Long" if d > 0 else "Short",
            signal_t=end,
            entry=entry,
            sl=sl,
            tp=tp,
            rr=4,
            key=f"m5:{start}:{end}:{d}",
            stage="READY",
            checks=CHECKS.copy(),
            reason="First M5 agreement · recent swing stop · 4R target",
        )
    return cards
