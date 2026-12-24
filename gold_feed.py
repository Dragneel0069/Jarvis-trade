"""Read the scanner's verified MT5 tick and closed M5 session candles."""

from external_journal import clock_shift
from ranked import window
from safety import finite


def snapshot(scanner, now, symbol=None, shift=None):
    """Read immediately after poll(). All input and output times are Unix seconds."""
    try:
        state = scanner.last_state
        connection = state["connection"]
        if not connection["verified"] or not connection["connected"]:
            raise ValueError("Waiting for a verified MT5 connection")

        symbols = state["symbols"]
        if symbol is None:
            if len(symbols) != 1:
                raise ValueError("Choose an MT5 instrument")
            symbol = next(iter(symbols))
        row = symbols[symbol]
        item = scanner.runtime[symbol]
        if not row["live"] or row["feed_state"] != "LIVE" or item["quote_error"]:
            raise ValueError("Waiting for live MT5 data")

        quote = row["quote"]
        bid, ask = quote["bid"], quote["ask"]
        if not (finite(bid) and finite(ask) and 0 < bid <= ask):
            raise ValueError("Invalid MT5 bid or ask")

        # MT5 may encode broker wall time as Unix time. Require the tick's
        # observed delta to agree with the offset inferred from live symbols.
        if shift is None:
            shift = clock_shift(state)
        if shift is None or not abs(quote["clock_delta"] - shift) <= 60:
            raise ValueError("Unverified MT5 broker clock")
        stamp = quote["raw_time"] + shift
        if not 0 <= now - stamp <= min(45, scanner.settings["stale_seconds"]):
            raise ValueError("Stale MT5 quote")

        end = int(now // 300) * 300
        start = window(end - 300)
        if end <= start or stamp < end:
            raise ValueError("Waiting for the next MT5 session tick")

        cache = item["caches"]["5m"]
        if cache.error:
            raise ValueError("MT5 M5 history unavailable")
        bars = []
        for bar in cache.bars:
            opening = bar["t"] + shift
            if start <= opening < end:
                if not bars and opening > start and cache.bars[0]["t"] + shift < start:
                    start = opening
                if opening != start + 300 * len(bars) or bar["end"] != bar["t"] + 300:
                    raise ValueError("Incomplete MT5 M5 history")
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
            raise ValueError("Waiting for closed MT5 M5 candles")
        return {"symbol": symbol, "bars": bars, "bid": bid, "ask": ask, "time": stamp}
    except (AttributeError, KeyError, TypeError, OverflowError) as exc:
        raise ValueError("MT5 scanner data unavailable") from exc
