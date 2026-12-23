from collections import defaultdict
from playbook.models import analyze


def metrics(rows):
    values = [r["net"] for r in sorted(rows, key=lambda x: x["exitTime"])]
    wins = [x for x in values if x > 0]
    losses = [-x for x in values if x < 0]
    profit = sum(wins)
    loss = sum(losses)
    curve = [0]
    peak = dd = 0
    for x in values:
        curve.append(curve[-1] + x)
        peak = max(peak, curve[-1])
        dd = max(dd, peak - curve[-1])
    return dict(
        n=len(values),
        win=100 * len(wins) / (len(values) or 1),
        pf=profit / loss if loss else None,
        expectancy=sum(values) / (len(values) or 1),
        rr=profit * len(losses) / (loss * len(wins)) if loss and wins else None,
        drawdown=dd,
        net=curve[-1],
        curve=curve,
    )


def costs(trades, info, cfg):
    floor = {"Standard": 1.0, "PRO": 0.3, "Live": 0}[
        cfg.get("preset", "Standard")
    ] * info["pip"]
    slip = max(0, float(cfg.get("slip", 0.2))) * info["pip"]
    rows = []
    for p in trades:
        if not p["exit"]:
            continue
        spread = (
            info["spread"]
            if cfg.get("preset") == "Live" and info["online"]
            else p["spread"]
        )
        cost = (max(spread, floor) + slip) / p["risk"]
        rows.append(dict(**p, cost=cost, net=p["gross"] - cost))
    return rows


def audit(b, t, info, cfg, trades):
    rows = costs(trades, info, cfg)
    total = metrics(rows)
    by = {
        k: metrics([p for p in rows if p["k"] == k])
        for k in cfg.get("enabled", (1, 2, 3, 4))
    }
    removed = sorted((p for p in rows if p["net"] > 0), key=lambda p: -p["net"])[:10]
    trimmed = metrics([p for p in rows if p not in removed])
    variations = [
        metrics(costs(analyze(b, t, info, cfg, f), info, cfg)) for f in (0.75, 1.25)
    ]
    hours = defaultdict(float)
    regimes = defaultdict(float)
    for p in rows:
        hours[p["time"] // 3600 % 24] += p["net"]
        regimes[p["regime"]] += p["net"]
    worst = sorted(hours, key=hours.get)[:2]
    flags = [
        len(removed) == 10
        and (trimmed["pf"] >= 1.2 if trimmed["pf"] is not None else trimmed["net"] > 0),
        total["expectancy"] > 0
        and all(x["expectancy"] >= 0.75 * total["expectancy"] for x in variations),
        len(hours) >= 3
        and len(regimes) == 2
        and min(regimes.values()) > 0
        and sum(v for h, v in hours.items() if h not in worst) > 0,
        total["net"] > 0,
    ]
    return dict(
        total=total,
        by=by,
        trimmed=trimmed,
        variations=variations,
        hours=hours,
        regimes=regimes,
        worst=worst,
        flags=flags,
        friction=sum(p["cost"] for p in rows),
        removed=len(removed),
    )
