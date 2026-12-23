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


def test_comex_feed_never_substitutes_cfd(monkeypatch):
    lab._cache.clear()
    monkeypatch.setattr(lab,"public_json",lambda _:{"chart":{"result":[{"meta":{"exchangeName":"OTHER"}}]}})
    import pytest
    with pytest.raises(ValueError,match="COMEX"):
        lab.futures("GC=F","5m")
