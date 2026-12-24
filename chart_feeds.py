"""Read-only chart sources. Elefin bars are scanner snapshots, Kraken bars are spot."""

import itertools
import math
import time
from datetime import UTC, datetime
from urllib.parse import urlencode

import strategy_lab
from external_journal import clock_shift

FRAMES = {
    "1m": ("1m", 1),
    "5m": ("5m", 5),
    "15m": ("15m", 15),
    "1h": ("1H", 60),
    "4h": ("4H", 240),
    "1d": ("Daily", 1440),
}


def capture(scan, who):
    state = scan.last_state
    c = state["connection"]
    if (
        not c["verified"]
        or not c["connected"]
        or (c["login"], c["server"], {"demo": 0, "real": 2}.get(c["account_type"]))
        != who
        or "elefin" not in c["server"].lower()
    ):
        return {}
    shift = clock_shift(state)
    result = {}
    for name, row in state["symbols"].items():
        quote = row.get("quote") or {}
        # Discovery is independent of quote freshness and higher-timeframe history.
        fresh = (
            isinstance(quote.get("clock_delta"), (int, float))
            and quote.get("raw_time")
            and row.get("live")
            and row.get("feed_state") == "LIVE"
            and shift is not None
            and abs(quote.get("clock_delta", float("inf")) - shift) <= 60
        )
        profile = row.get("profile") or {}
        item = {
            "symbol": "ELEFIN_" + name,
            "status": row.get("feed_state", "LOADING"),
            "label": name,
            "group": "Elefin MT5",
            "market": (profile.get("asset_class") or "Other").title(),
            "decimals": profile.get("digits", 5),
            "currency": profile.get("quote_currency") or "",
        }
        # CandleCache replaces each completed array as a unit.
        frames = {
            tf: cache.bars
            for tf, cache in scan.runtime.get(name, {}).get("caches", {}).items()
            if not cache.error and cache.bars
        }
        stamp = quote["raw_time"] + shift if fresh else 0
        result[item["symbol"]] = (item, frames, shift, stamp)
    return result


def instruments(snapshot):
    return [
        dict(
            item,
            status="LIVE"
            if 0 <= time.time() - stamp <= 45
            else (
                "STALE" if item.get("status") == "LIVE" else item.get("status", "WAIT")
            ),
        )
        for item, _, _, stamp in snapshot.values()
    ] + [
        {
            "symbol": "KRAKEN_" + s,
            "label": s[:-3] + "/USD",
            "group": "Kraken spot",
            "market": "Crypto",
            "decimals": {"BTCUSD": 1, "ETHUSD": 2, "SOLUSD": 2}[s],
            "currency": "USD",
        }
        for s in strategy_lab.CRYPTO
    ]


def candle(stamp, o, h, low, c, v):
    if not (0 < low <= min(o, c) <= max(o, c) <= h < math.inf and 0 <= v < math.inf):
        raise ValueError("Invalid chart candle")
    return {
        "t": datetime.fromtimestamp(stamp, UTC).strftime("%Y-%m-%dT%H:%M:%S"),
        "o": o,
        "h": h,
        "l": low,
        "c": c,
        "v": v,
    }


def candles(snapshot, symbol, interval):
    if interval not in FRAMES:
        raise ValueError("Unsupported chart interval")
    frame, minutes = FRAMES[interval]
    if symbol.startswith("ELEFIN_"):
        if symbol not in snapshot:
            raise ValueError("Elefin MT5 disconnected or symbol unavailable")
        item, frames, shift, stamp = snapshot[symbol]
        fresh = 0 <= time.time() - stamp <= 45
        if shift is None:
            raise ValueError("Instrument found · waiting for a verified MT5 clock")
        if not frames.get(frame):
            raise ValueError("Waiting for Elefin history")
        rows = [
            candle(b["t"] + shift, b["o"], b["h"], b["l"], b["c"], b["v"])
            for b in frames[frame]
        ]
        return dict(
            item,
            interval=interval,
            source="Elefin MT5 · closed bars"
            if fresh
            else "Elefin MT5 · STALE · closed bars",
            is_live=fresh,
            candles=rows,
        )
    item = next((x for x in instruments({}) if x["symbol"] == symbol), None)
    if not item:
        raise ValueError("Choose an Elefin or Kraken instrument")

    def fetch():
        pair = strategy_lab.CRYPTO[symbol.removeprefix("KRAKEN_")]
        payload = strategy_lab.public_json(
            "https://api.kraken.com/0/public/OHLC?"
            + urlencode({"pair": pair, "interval": minutes})
        )
        if payload.get("error"):
            raise ValueError("Kraken OHLC request failed")
        (raw,) = [v for k, v in payload["result"].items() if k != "last"]
        if len(raw) < 2 or not 0 <= time.time() - raw[-1][0] < minutes * 60 + 45:
            raise ValueError("Missing or stale Kraken candles")
        if any(a[0] >= b[0] for a, b in itertools.pairwise(raw)):
            raise ValueError("Out-of-order Kraken history")
        rows = [candle(r[0], *map(float, r[1:5]), float(r[6])) for r in raw]
        return dict(
            item,
            interval=interval,
            source="Kraken spot · last bar forming",
            is_live=True,
            candles=rows,
        )

    return strategy_lab.cached(("kraken-chart", symbol, interval), 12, fetch)
