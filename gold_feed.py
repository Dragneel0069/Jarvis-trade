"""Read the scanner's verified XAU/USD tick and closed M5 session candles."""

from datetime import datetime

from external_journal import clock_shift
from safety import IST, finite


def snapshot(scanner, now):
    """Read immediately after poll(). All input and output times are Unix seconds."""
    try:
        state = scanner.last_state
        connection = state["connection"]
        if not connection["verified"] or not connection["connected"]:
            raise ValueError("Waiting for a verified MT5 connection")

        symbols = state["symbols"]
        matches = [
            name
            for name, row in symbols.items()
            if row["profile"].get("base_currency") == "XAU"
            and row["profile"].get("quote_currency") == "USD"
        ]
        if "XAUUSD" in matches:
            symbol = "XAUUSD"
        elif len(matches) == 1:
            symbol = matches[0]
        else:
            raise ValueError("Select one XAU/USD instrument in the MT5 scanner")

        row = symbols[symbol]
        item = scanner.runtime[symbol]
        if not row["live"] or row["feed_state"] != "LIVE" or item["quote_error"]:
            raise ValueError("Waiting for live XAU/USD data")

        quote = row["quote"]
        bid, ask = quote["bid"], quote["ask"]
        if not (finite(bid) and finite(ask) and 0 < bid <= ask):
            raise ValueError("Invalid XAU/USD bid or ask")

        # MT5 may encode broker wall time as Unix time. Require the tick's
        # observed delta to agree with the offset inferred from live symbols.
        shift = clock_shift(state)
        if shift is None or not abs(quote["clock_delta"] - shift) <= 60:
            raise ValueError("Unverified MT5 broker clock")
        stamp = quote["raw_time"] + shift
        if not 0 <= now - stamp <= min(45, scanner.settings["stale_seconds"]):
            raise ValueError("Stale XAU/USD quote")

        start = int(
            datetime.fromtimestamp(now, IST)
            .replace(hour=9, minute=15, second=0, microsecond=0)
            .timestamp()
        )
        end = min(start + 6 * 3600, int(now // 300) * 300)
        if end <= start or stamp < end:
            raise ValueError("Waiting for the next XAU/USD session tick")

        cache = item["caches"]["5m"]
        if cache.error:
            raise ValueError("XAU/USD M5 history unavailable")
        bars = []
        for bar in cache.bars:
            opening = bar["t"] + shift
            if start <= opening < end:
                if opening != start + 300 * len(bars) or bar["end"] != bar["t"] + 300:
                    raise ValueError("Incomplete XAU/USD M5 history")
                bars.append(
                    {
                        "time": opening,
                        "open": bar["o"],
                        "high": bar["h"],
                        "low": bar["l"],
                        "close": bar["c"],
                    }
                )
        if start + 300 * len(bars) != end:
            raise ValueError("Waiting for closed XAU/USD M5 candles")
        return {"symbol": symbol, "bars": bars, "bid": bid, "ask": ask, "time": stamp}
    except (AttributeError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("XAU/USD scanner data unavailable") from exc
