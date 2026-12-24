import time

import pytest
from test_gold_feed import START, SYMBOL, scanner

import chart_feeds as charts


def test_elefin_requires_verified_account_and_converts_broker_clock(monkeypatch):
    now = START + 605
    monkeypatch.setattr(time, "time", lambda: now)
    scan = scanner(now, offset=7200)
    connection = scan.last_state["connection"]
    connection.update(login=123, server="Elefin-Demo", account_type="demo")
    who = (123, "Elefin-Demo", 0)
    assert not charts.capture(scan, (124, "Elefin-Demo", 0))
    snapshot = charts.capture(scan, who)
    result = charts.candles(snapshot, "ELEFIN_" + SYMBOL, "5m")
    assert result["source"].startswith("Elefin MT5")
    assert result["candles"][-1]["t"] == "2026-04-06T03:50:00"
    monkeypatch.setattr(time, "time", lambda: now + 46)
    assert not charts.candles(snapshot, "ELEFIN_" + SYMBOL, "5m")["is_live"]
    assert charts.instruments(snapshot)[0]["status"] == "STALE"
    scan.last_state["symbols"][SYMBOL]["live"] = False
    assert charts.instruments(charts.capture(scan, who))[0]["label"] == SYMBOL
    connection.update(server="Other")
    assert not charts.capture(scan, (123, "Other", 0))


def test_kraken_pair_and_stale_handling(monkeypatch):
    calls = []
    now = int(time.time())
    rows = [
        [now - 300, "11", "12", "10", "11", "11", "9", 1],
        [now, "11", "12", "10", "11", "11", "4", 1],
    ]

    def fetch(url):
        calls.append(url)
        return {"error": [], "result": {"XXBTZUSD": rows, "last": now}}

    monkeypatch.setattr(charts.strategy_lab, "public_json", fetch)
    monkeypatch.setattr(charts.strategy_lab, "_cache", {})
    result = charts.candles({}, "KRAKEN_BTCUSD", "5m")
    assert result["candles"][-1]["v"] == 4
    assert "pair=XBTUSD&interval=5" in calls[0]
    assert charts.candles({}, "KRAKEN_BTCUSD", "5m") == result
    assert len(calls) == 1
    rows[-1][0] -= 1000
    with pytest.raises(ValueError, match="stale"):
        charts.candles({}, "KRAKEN_ETHUSD", "5m")
