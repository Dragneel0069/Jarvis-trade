import pytest
from types import SimpleNamespace
from test_demo_auto import scenario
from safety import donchian_levels
from runtime import Session
from ledger import Alerts

@pytest.mark.parametrize("d", (1,-1))
@pytest.mark.parametrize("gain,locked", [(0.9,-1),(1,0),(1.9,0),(2,1),(2.249,1),(2.25,1.75),(2.5,2),(3,2.5),(3.49,2.75)])
def test_steps(d,gain,locked):
    r=dict(plan=dict(model="jarvis7",entry_kind="demo-complete",d=d,tick_size=.01,sl=100-d*10,tp=0))
    sl,tp,_=donchian_levels(r,100,100+d*gain*10,100-d*10,0.)
    assert sl==100+d*locked*10 and tp==100+d*40
    sl,tp,_=donchian_levels(r,100,100+d*gain*10,100+d*25,100+d*50)
    assert sl==100+d*max(25,locked*10) and tp==100+d*50

def test_legacy_target_and_restart(tmp_path,monkeypatch):
    s,m,st,card=scenario(tmp_path,monkeypatch,"jarvis4")
    m.a.margin_mode=m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2
    try:
        s.process(st)
        s.process(st)
        rec=next(iter(s.rec.values()))
        pos=m.ps[0]
        rec["plan"]["model"]="jarvis7"
        rec["plan"]["tp"]=pos.tp=0.
        pos.sl+=10
        def change(q):
            assert q["action"]==m.TRADE_ACTION_SLTP and q["position"]==pos.ticket
            assert q["sl"]>=pos.sl
            pos.sl,pos.tp=q["sl"],q["tp"]
            m.sends.append(q)
            return SimpleNamespace(retcode=10009)
        m.order_send=change
        s.process(st)
        assert pos.tp==pos.price_open+400 and pos.sl==pos.price_open-90,s.status
        s.db.close()
        s=Session(m,s.cfg,s.who,Alerts(s.cfg),lambda:False)
        s.arm=True
        s.process(st)
        assert s.g.ready and not s.uncertain
        for stage in (1,2,3):
            m.tick.bid=pos.price_current=pos.price_open+stage*100
            m.tick.ask=m.tick.bid+13
            s.process(st)
            assert pos.sl==pos.price_open+({1:0,2:1,3:2.5}[stage])*100 and pos.tp==pos.price_open+400
            s.process(st)
            assert s.g.ready and not s.uncertain
        assert len(m.sends)==5
    finally:s.db.close()
