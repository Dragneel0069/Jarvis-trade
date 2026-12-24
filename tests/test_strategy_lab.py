import strategy_lab as lab


def test_research_metrics_and_no_future_in_bootstrap():
    report=lab.stats([2,-3,4])
    assert report["net"]==3 and report["drawdown"]==3
    assert report["wins"]==2 and report["pf"]==2
    assert "status" in lab.monte_carlo([1,2])
    assert lab.monte_carlo([1,-1]*10)==lab.monte_carlo([1,-1]*10)


def test_quant_report_keeps_closed_trades_and_labels():
    rows=[dict(status="Closed",model="MTF",symbol="XAUUSD",entry_condition="Second mitigation",closed=100,pnl=2),
          dict(status="Open",model="MTF",symbol="XAUUSD",closed=101,pnl=-10),
          dict(status="Closed",model="ORB",symbol="EURUSD",closed=200,pnl=-1)]
    out=lab.research_report(rows,"MTF","XAUUSD")
    assert out["summary"]["net"]==2
    assert out["breakdown"][0]["condition"]=="Second mitigation"
    assert len(out["portfolio"])==2


def test_only_jarvis_chart_sources(monkeypatch):
    import chart_feeds
    import pytest
    lab._cache.clear()
    monkeypatch.setattr(lab, "public_json", lambda _: {"error":["Unavailable"]})
    for symbol in ["GC=F", "ELEFIN_XAUUSD", "KRAKEN_XAUUSD", "KRAKEN_BTCUSD"]:
        with pytest.raises(ValueError):
            chart_feeds.candles({}, symbol, "5m")


def test_research_network_policy():
    import pytest
    for url in ("https://api.kraken.com/0/public/Time","https://query1.finance.yahoo.com/v8/"):
        lab.check_destination(url)
    for url in ("http://api.kraken.com/", "https://api.kraken.com.example.com/",
                "https://api.kraken.com:8888", "https://user@api.kraken.com/"):
        with pytest.raises(ValueError):
            lab.check_destination(url)
    with pytest.raises(ValueError):
        lab.ResearchRedirect().redirect_request(None,None,302,"",{},"https://example.com")
