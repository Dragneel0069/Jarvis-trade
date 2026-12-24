from datetime import datetime
from types import SimpleNamespace

import pytest
from aurora import CandleCache, pack_rates
from markets import classify_symbol

from gold_feed import snapshot
from safety import IST

START = int(datetime(2026, 4, 6, 9, 15, tzinfo=IST).timestamp())
SYMBOL = "XAUUSD.a"


def scanner(now, offset=7200):
    quote = {
        "raw_time": now + offset - 1,
        "clock_delta": 1 - offset,
        "bid": 3200,
        "ask": 3201,
    }
    cache = CandleCache()
    cache.raw = [
        {
            "time": t + offset,
            "open": 3200,
            "high": 3204,
            "low": 3198,
            "close": 3202,
            "tick_volume": 15,
        }
        for t in range(START - 300 * 120, now + 1, 300)
    ]
    cache.bars = pack_rates(cache.raw, 300)
    row = {
        "live": True,
        "feed_state": "LIVE",
        "profile": classify_symbol({"name": SYMBOL}),
        "quote": quote,
    }
    state = {
        "connection": {"verified": True, "connected": True},
        "symbols": {SYMBOL: row},
    }
    return SimpleNamespace(
        last_state=state,
        settings={"stale_seconds": 45},
        runtime={SYMBOL: {"caches": {"5m": cache}, "quote_error": ""}},
    )


@pytest.mark.parametrize("offset", [0, 10800, -18000, 19800])
def test_native_closed_bars_and_tick_convert_to_utc(offset):
    now = START + 605
    scan = scanner(now, offset)
    assert snapshot(scan, now) == {
        "symbol": SYMBOL,
        "time": now - 1,
        "bid": 3200,
        "ask": 3201,
        "bars": [
            {"time": t, "open": 3200, "high": 3204, "low": 3198, "close": 3202}
            for t in (START, START + 300)
        ],
    }


def test_session_cutoff():
    now = START + 6 * 3600 + 605
    bars = snapshot(scanner(now), now)["bars"]
    assert len(bars) == 72
    assert bars[-1]["time"] == START + 6 * 3600 - 300


def test_wait_for_first_close():
    now = START + 299
    with pytest.raises(ValueError):
        snapshot(scanner(now), now)


@pytest.mark.parametrize(
    "issue",
    [
        "unverified",
        "offline",
        "wrong_pair",
        "stale",
        "missing",
        "delayed",
        "bad_clock",
        "quote_error",
        "crossed",
        "nan",
        "cache_error",
        "gap",
        "late_bar",
        "short_bar",
    ],
)
def test_fail_closed(issue):
    now = START + 905
    scan = scanner(now)
    state = scan.last_state
    row = state["symbols"][SYMBOL]
    quote = row["quote"]
    item = scan.runtime[SYMBOL]
    cache = item["caches"]["5m"]
    if issue == "unverified":
        state["connection"]["verified"] = False
    elif issue == "offline":
        state["connection"]["connected"] = False
    elif issue == "wrong_pair":
        row["profile"] = classify_symbol({"name": "XAUEUR"})
    elif issue == "stale":
        row["live"] = False
    elif issue == "missing":
        scan.runtime.clear()
    elif issue == "delayed":
        quote["raw_time"] -= 46
    elif issue == "bad_clock":
        quote["clock_delta"] += 120
    elif issue == "quote_error":
        item["quote_error"] = "unavailable"
    elif issue == "crossed":
        quote["ask"] = 3199
    elif issue == "nan":
        quote["bid"] = float("nan")
    elif issue == "cache_error":
        cache.error = "retry"
    elif issue == "gap":
        cache.bars.pop(-2)
    elif issue == "late_bar":
        cache.bars.pop()
    elif issue == "short_bar":
        cache.bars[-1]["end"] -= 1
    with pytest.raises(ValueError):
        snapshot(scan, now)
