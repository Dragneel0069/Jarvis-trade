"""Progress only. The historical engine is the sole source of confirmed patterns."""

from .models import NAMES, locked

RULES = {
    1: [
        "Higher-timeframe touch",
        "Consolidation and engineered swings",
        "Liquidity sweep",
        "Displacement and return zone",
        "Valid return close",
    ],
    2: [
        "Liquidity level",
        "Inversion or breaker zone",
        "Sweep and reclaim",
        "Inversion close",
        "Retest and targets",
    ],
    3: [
        "Location",
        "Trading range",
        "Range sweep",
        "Range reclaimed",
        "Confirmation and SMT policy",
    ],
    4: [
        "London open",
        "First M15 candle closed",
        "Range active",
        "Closed 1H structure aligned",
        "Directional breakout or confirmed retest",
    ],
}


def observe(out, x):
    # x is read synchronously. Retain no reference to the simulation.
    bs = x["bs"]
    b = bs[-1]
    end = x["end"]
    use = x["use"]
    cfg = x["cfg"]

    def add(k, n, anchor):
        if k not in use:
            return
        group = (k, x["sec"] // 60, x["d"])
        if locked(cfg, end, k):
            n = 0
        trend = x["orb_direction"](end) if k == 4 and x["orb_direction"] else None
        if k == 4 and n and trend != d:
            n = min(n, 2)
        out[group] = (end, n, anchor, x["levels"].get(k, {}), trend)

    for k in use:
        add(k, 0, None)
    for k in use & {1, 2, 3}:
        candidates = [w for w in x["pending"] if w["k"] == k]
        if candidates:
            w = max(candidates, key=lambda v: ("shift" in v or "rec" in v, v["s"]))
            add(k, 4 if "shift" in w or "rec" in w else 3, bs[w["s"]].t)
    for k, (n, anchor) in x["progress"].items():
        add(k, n, anchor)


def cards(evidence, trades, enabled):
    latest = {}
    for p in trades:
        latest[p["k"], p["tf"], p["d"]] = p
    result = []
    for (k, tf, d), (end, n, anchor, levels, trend) in evidence.items():
        if k not in enabled:
            continue
        p = latest.get((k, tf, d))
        stage = "WAIT"
        key = None
        extra = {}
        why = "Waiting for a closed-candle setup"
        if k == 4:
            if trend == 0:
                why = "London ORB skipped while closed 1H structure is unconfirmed"
            elif trend != d:
                allowed = "bullish, LONG only" if trend == 1 else "bearish, SHORT only"
                why = f"London ORB blocked in this direction • 1H {allowed}"
        if p and not p["exit"]:
            key = str(p["time"])
            stage = "READY" if p["time"] == end else "TRACKING"
            n = 5 if stage == "READY" else 0
            why = p["reason"] if n else "Earlier simulated setup • no fresh entry"
            if k == 3:
                why += " • SMT " + p["smt"]
            extra = {v: p.get(v) for v in ("entry", "sl", "tp", "tp1", "trail", "time")}
        elif p and p.get("exitTime") == end:
            n = 0
            key = str(p["time"])
            why = p["exit"]
            stage = "CLOSED" if why == "Final TP" else "INVALIDATED"
        elif n:
            key = str(anchor or end)
            stage = "FORMING" if n == 4 else "WATCH"
            if k != 4 or trend == d:
                why = "Waiting for " + RULES[k][n].lower()
        result.append(
            dict(
                guideLevels=levels,
                **({"orbTrend": trend} if k == 4 else {}),
                last_trade=(
                    {
                        v: p.get(v)
                        for v in ("time", "exit", "exitTime", "trail", "stage")
                    }
                    if p
                    else None
                ),
                model=f"jarvis{k}",
                name=NAMES[k - 1],
                playbook=k,
                tf=tf,
                d=d,
                direction="Long" if d > 0 else "Short",
                signal_t=end,
                key=key,
                stage=stage,
                reason=why,
                checks=RULES[k][:n],
                missing=RULES[k][n:]
                if stage not in ("TRACKING", "INVALIDATED", "CLOSED")
                else [],
                percent=n * 20,
                **extra,
            )
        )
    return result
