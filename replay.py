"""Read-only, native-frame replay. No MT5 package or sender dependency."""

import sys, json, argparse
from pathlib import Path

ROOT = Path(__file__).resolve().parent
if __name__ == "__main__" or "engine" not in sys.modules:
    sys.path.insert(0, str(ROOT / "core"))
import engine, markets, institutional_engine as ie, institutional_strategies as models
from strategy_alignment import model_alignment


def sample():
    raw = json.loads(
        (ROOT / "core/checks/ui_fixture.json").read_text(encoding="utf-8-sig")
    )
    return {
        s: dict(
            bars={tf: v["bars"] for tf, v in row["analysis"]["frames"].items()},
            quote=row["quote"],
        )
        for s, row in raw["symbols"].items()
    }


def detect(universe, symbol, t, owners, cfg=None, snapshot=None):
    cfg = ie.settings(cfg)
    item = universe[symbol]
    bars = {
        tf: [b for b in v if b["end"] <= t][-500:] for tf, v in item["bars"].items()
    }
    if any(len(bars.get(k, [])) < 100 for k in engine.TF):
        return []
    last = bars["1m"][-1]
    prof = item.get("profile") or markets.classify_symbol({"name": symbol})
    q = {**prof, **item.get("quote", {}), **item.get("quotes", {}).get(str(t), {})}
    spread = last.get("spread_price", q.get("spread", 0))
    bid = last["c"]
    q.update(
        raw_time=t,
        bid=bid,
        ask=bid + spread,
        spread=spread,
        crypto=prof["asset_class"] == "crypto",
    )
    q.update(item.get("quotes", {}).get(str(t), {}))
    a = engine.analyze(bars, q, include_sniper=True, include_legacy=False)
    twin, inv = ie.resolve_twin(symbol, universe, cfg)
    tb = (
        [x for x in universe[twin]["bars"]["5m"] if x["end"] <= t][-500:]
        if twin in universe
        else []
    )
    cards = models.scan(bars, q, cfg, owners, tb or None, inv)
    for c in cards:
        c = models.live_card(c, bars, q, cfg)
        c["smtTwinOnline"] = bool(tb)
        c["alignment"] = model_alignment(a["frames"], c)
        a["models"].append(c)
    if snapshot is not None:
        snapshot.update(quote=q, summary=a)
    return a["models"]


def backtest(data, symbol, window=200, cfg=None):
    from strategy_alignment import CONFIRMED_MODELS, evaluation_stage

    rows = data[symbol]["bars"]["1m"]
    seen = set()
    owners = {}
    trades = []
    open_trade = None
    counts = {}
    for b in rows[-window:]:
        t = b["end"]
        if open_trade:
            p = open_trade
            d = p["d"]
            sp = (
                b.get("spread_price", data[symbol].get("quote", {}).get("spread", 0))
                if d == -1
                else 0
            )
            stop = b["l"] <= p["sl"] if d == 1 else b["h"] + sp >= p["sl"]
            tp = b["h"] >= p["tp"] if d == 1 else b["l"] + sp <= p["tp"]
            if stop or tp:
                price = (
                    (min(p["sl"], b["o"]) if d == 1 else max(p["sl"], b["o"] + sp))
                    if stop
                    else p["tp"]
                )
                p.update(
                    exit_time=t,
                    outcome="SL" if stop else "TP",
                    r=d * (price - p["fill"]) / abs(p["fill"] - p["sl"]),
                )
                open_trade = None
        for c in detect(data, symbol, t, owners, cfg):
            k = c["model"]
            counts[k] = counts.get(k, 0) + 1
            if (
                k != "sniper"
                and (
                    k not in CONFIRMED_MODELS
                    or not c["alignment"]["aligned"]
                    or not evaluation_stage({"summary": {}}, c)
                    or len(c["checks"]) != CONFIRMED_MODELS[k]
                )
                or (
                    k == "sniper"
                    and (c["stage"] != "READY" or not c["alignment"]["aligned"])
                )
            ):
                continue
            key = (k, c["key"], c["signal_t"])
            if key in seen or open_trade:
                continue
            seen.add(key)
            d = c["d"]
            spread = b.get(
                "spread_price", data[symbol].get("quote", {}).get("spread", 0)
            )
            price = b["c"] + (spread if d == 1 else 0)
            if d * (price - c["sl"]) <= 0 or d * (c["tp"] - price) <= 0:
                continue
            open_trade = {
                a: c[a] for a in ("model", "d", "entry", "sl", "tp", "signal_t")
            }
            open_trade.update(fill=price, opened=t, outcome="Open")
            trades.append(open_trade)
    return dict(
        symbol=symbol,
        observations=counts,
        trades=trades,
        net_r=sum(p.get("r", 0) for p in trades),
        closed=sum("r" in p for p in trades),
        assumptions="Signal replay • M1 close proxy • SL first on ambiguous bars • no broker lots or fills inferred",
    )


if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--file", type=Path)
    ap.add_argument("--symbol", default="XAUUSD")
    ap.add_argument("--window", type=int, default=60)
    args = ap.parse_args()
    data = (
        json.loads(args.file.read_text(encoding="utf-8-sig")) if args.file else sample()
    )
    print(json.dumps(backtest(data, args.symbol, args.window), indent=2))
