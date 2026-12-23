import pytest
import numpy as np
from test_session import make, snapshot
from safety import Blocked, donchian_levels
import demo_signals

@pytest.mark.parametrize("model", "five volume sniper flip course15 course4h mm ifvg wyckoff jarvis4 jarvis7".split())
def test_preserve_target(model):
    p=dict(model=model,entry_kind="automatic-confirmed",sl=1.07765,d=-1,tick_size=.00001)
    assert donchian_levels(dict(plan=p),1.07720,1.07630,1.07719,1.0754)==(1.07675,1.0754,2)

@pytest.mark.parametrize("case", ["demo","real","off","stop","identity","tighter"])
def test_managed_steps(tmp_path,case):
    real=case!="demo"
    s,m=make(tmp_path,real)
    m.a.margin_mode=m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2
    try:
        if real:
            s.arm=False
            st=snapshot(m)
            s.process(st)
            demo_signals.issue_attention(s,st)
            token,offer=next(iter(s.manual_offers.items()))
            s.manual_queue.append(dict(id=token,offer=offer,sl=m.tick.ask-100,tp=m.tick.ask+350))
        s.process(snapshot(m))
        s.process(snapshot(m))
        pos=m.ps[0]
        entry=pos.price_open
        target=pos.tp
        risk=entry-pos.sl
        m.tick.bid=pos.price_current=entry+1.6*risk
        m.tick.ask=m.tick.bid+13
        m.tick.time+=10
        if not real:s.entries=lambda: None
        m.COPY_TICKS_ALL=0
        def history(sym,start,end,flags):
            return np.array([(end-1,entry+2*risk,entry+2*risk+13)],dtype=[("time","i8"),("bid","f8"),("ask","f8")])
        m.copy_ticks_range=history
        if case=="off":s.cfg.real_on=False
        if case=="stop":s.cfg.stop.touch()
        if case=="identity":m.a.login+=1
        if case in ("off","stop","identity"):
            with pytest.raises(Blocked):s.process(snapshot(m))
            assert len(m.sends)==1
            return
        if case=="tighter":pos.sl=entry+1.2*risk
        s.process(snapshot(m))
        if case=="tighter":
            assert len(m.sends)==1
            return
        assert pos.sl==entry+risk and pos.tp==target,(s.status,m.sends)
        assert m.sends[-1]["action"]==6
        pos.sl+=1
        s.process(snapshot(m))
        assert s.g.ready and not s.uncertain and len(m.sends)==2
        if real:assert not s.g.armed_until and not s.g.step_ticket
    finally:s.db.close()


@pytest.mark.parametrize("side",[1,-1])
@pytest.mark.parametrize("peak,lock,target",[
    (3,2.5,4),(3.499,2.75,4),(3.5,3,4.5),(3.72,3,4.5),(3.99,3.25,4.5),
    (4,3.5,4.5),(4.249,3.5,4.5),(4.25,3.75,5),(4.5,4,5),
    (4.75,4.25,5.5),(5,4.5,5.5),(8.25,7.75,9)])
def test_runner(side,peak,lock,target):
    r=dict(plan=dict(model="volume",entry_kind="automatic-confirmed",d=side,tick_size=.01,sl=100-side*10))
    mark=100+side*peak*10
    sl,tp,stage=donchian_levels(r,100,mark,100-side*10,100+side*40)
    assert (sl,tp)==(100+side*lock*10,100+side*target*10)
    assert donchian_levels(r,100,mark,sl+side,tp+side)[:2]==(sl+side,tp+side)

@pytest.mark.parametrize("real",[False,True])
def test_runner_broker_updates(tmp_path,real):
    import math
    s,m=make(tmp_path,real)
    m.a.margin_mode=m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2
    try:
        if real:
            s.arm=False
            st=snapshot(m)
            s.process(st)
            demo_signals.issue_attention(s,st)
            token,offer=next(iter(s.manual_offers.items()))
            s.manual_queue.append(dict(id=token,offer=offer,sl=m.tick.ask-100,tp=m.tick.ask+400))
        s.process(snapshot(m))
        s.entries=lambda:None
        s.process(snapshot(m))
        pos=m.ps[0]
        entry=pos.price_open
        risk=entry-pos.sl
        pos.tp=math.nextafter(entry+4*risk,math.inf)
        send=m.order_send
        def update(q):
            assert q["action"]==6 and q["position"]==pos.ticket
            assert q["sl"]>=pos.sl and q["tp"]>=pos.tp
            pos.tp=q["tp"]
            return send(q)
        m.order_send=update
        for peak,lock,target in [(2.25,1.75,4),(2.5,2,4),(3.72,3,4.5),(4,3.5,4.5),(4.25,3.75,5),(4.5,4,5)]:
            m.tick.bid=pos.price_current=entry+peak*risk
            m.tick.ask=m.tick.bid+13
            s.process(snapshot(m))
            expected_tp=math.nextafter(entry+4*risk,math.inf) if target==4 else entry+target*risk
            assert (pos.sl,pos.tp)==(entry+lock*risk,expected_tp)
            s.process(snapshot(m))
            assert s.g.ready and not s.uncertain
        assert len(m.sends)==7
        if real:assert not s.g.armed_until and not s.g.step_ticket
    finally:s.db.close()
