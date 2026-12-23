"""Isolated analysis. No execution interface or access to order candidates."""

import time
from .models import analyze, NAMES
from .checks import audit
from .feed import PAIRS, Bar, resolve


def collect(mt, state, cache):
    if not hasattr(mt, "copy_rates_from_pos"):
        return
    names = state["symbols"]
    now = time.time()
    delta = (
        max(
            ((r.get("quote") or {}).get("raw_time", 0) for r in names.values()),
            default=0,
        )
        - now
    )
    offset = (
        round(delta / 900) * 900
        if abs(delta) < 50400 and abs(delta - round(delta / 900) * 900) < 120
        else 0
    )
    for name, r in names.items():
        q = r.get("quote") or {}
        if not q.get("raw_time"):
            continue
        old = cache.get(name)
        if old and old[0] == q["raw_time"] // 300:
            continue
        z = mt.symbol_info(name)
        if not getattr(z, "point", None):
            continue
        rates = mt.copy_rates_from_pos(name, mt.TIMEFRAME_M5, 1, 7200)
        if rates is None or len(rates) < 100:
            continue
        bars = [
            Bar(int(t) - offset, o, h, l, c, v, sp * z.point)
            for t, o, h, l, c, v, sp, _ in rates.tolist()
            if t - offset + 300 <= now
        ]
        if len(bars) < 100:
            continue
        info = dict(
            tick=z.trade_tick_size or z.point,
            pip=z.point * (10 if z.digits in (3, 5) else 1),
            spread=q.get("spread", 0),
            online=r.get("live", False),
            lotMin=z.volume_min,
            lotStep=z.volume_step,
        )
        cache[name] = (q["raw_time"] // 300, bars, info)
        break


def run(cache, name, opts, live=False):
    if name not in cache:
        raise ValueError("Loading closed M5 history. Retry after the next scan.")
    _, bars, info = cache[name]
    key = next((k for k in PAIRS if resolve([name], k)), None)
    inverse = key == "DXY" or (
        key in ("XAUUSD", "EURUSD") and opts.get("inverse") is True
    )
    pair = "DXY" if inverse and key != "DXY" else PAIRS.get(key)
    twin = resolve(cache, pair) if pair else None
    tb = cache[twin][1] if twin else []
    if tb and tb[-1].t < bars[-1].t - 900:
        tb = []
    info = dict(info, inverse=inverse)
    enabled = [4] if 4 in opts.get("enabled", (4,)) else []
    cfg = dict(
        enabled=enabled,
        orbRetest=opts.get("orbRetest") is True,
        preset=opts.get("preset", "Standard"),
    )
    if cfg["preset"] not in ("Standard", "PRO", "Live"):
        raise ValueError("Unknown cost profile")
    if live:
        from .live import cards

        evidence = {}
        cfg["_observe"] = evidence
        trades = analyze(bars, tb, info, cfg)
        return cards(evidence, trades, enabled)
    trades = analyze(bars, tb, info, cfg)
    result = dict(
        names=[NAMES[k - 1] for k in enabled],
        symbol=name,
        bars=len(bars),
        end=bars[-1].t + 300,
        twin=twin if tb else None,
        enabled=enabled,
        models=[],
    )
    for k in enabled:
        pts = [p for p in trades if p["k"] == k]
        result["models"].append(
            dict(
                k=k,
                count=len(pts),
                latest=pts[-1] if pts else None,
                active=[p for p in pts if not p["exit"]],
            )
        )
    if opts.get("stress") is True:
        result["audit"] = audit(bars, tb, info, cfg, trades)
    return result
