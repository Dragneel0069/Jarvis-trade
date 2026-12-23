import pytest
from test_session import make, snapshot
from safety import Blocked

@pytest.mark.parametrize("profit",[-1,0,0.005,2])
def test_reverse(tmp_path,profit):
    s,m=make(tmp_path)
    m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2
    m.a.margin_mode=2
    s.process(snapshot(m))
    m.ps[0].profit=profit
    m.ps[0].swap=0
    m.tick.time+=20
    st=snapshot(m,key="opposite")
    row=st["symbols"]["BTCUSD"]
    row["summary"]["models"][0].update(d=-1,entry=m.tick.bid,sl=m.tick.bid+100,tp=m.tick.bid-450)
    row["summary"]["frames"]={"1m":dict(d=-1),"5m":dict(d=-1),"15m":dict(d=-1)}
    try:
        s.process(st)
        assert len(m.sends)==(2 if profit>1 else 1),s.status
        if profit>1:
            assert m.sends[-1]["position"]==501 and not m.ps
            assert not s.g.ready
            s.process(st)
            assert len(m.sends)==3 and "position" not in m.sends[-1] and m.sends[-1]["type"]==1
        else:
            assert m.ps and s.g.ready
    finally:s.db.close()

def test_direction_guard(tmp_path):
    s,m=make(tmp_path)
    try:
        s.process(snapshot(m))
        p=m.ps[0]
        with pytest.raises(Blocked,match="Hedging disabled"):
            s.g.check_direction(dict(symbol=p.symbol,type=1-p.type),[p])
        s.g.check_direction(dict(symbol=p.symbol,type=p.type),[p])
    finally:s.db.close()
