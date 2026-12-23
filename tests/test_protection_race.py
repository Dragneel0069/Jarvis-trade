"""Race regression using FakeMT5 only, without a terminal connection."""
from copy import copy
import pytest
import demo_signals
from safety import Blocked
from test_session import make, snapshot


def seeded(tmp_path,real):
    s,m=make(tmp_path,real)
    m.a.margin_mode=m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=2
    st=snapshot(m,"SOLUSD")
    if real:
        s.arm=False
        s.process(st)
        demo_signals.issue_attention(s,st)
        token,offer=next(iter(s.manual_offers.items()))
        s.manual_queue.append(dict(id=token,offer=offer,sl=m.tick.ask-100,tp=m.tick.ask+400))
    s.process(st)
    s.process(st)
    assert len(m.sends)==1
    return s,m,st


@pytest.mark.parametrize("real",[False,True])
@pytest.mark.parametrize("edit",["sl","tp","both","missing","wrong_tp","ownership"])
def test_edit_between_exposure_and_receipt(tmp_path,monkeypatch,real,edit):
    s,m,st=seeded(tmp_path,real)
    try:
        r=next(iter(s.rec.values()))
        original=dict(r["plan"])
        armed=s.g.armed_until
        pos=m.ps[0]
        fetch=m.positions_get
        calls=0
        def read():
            nonlocal calls
            calls+=1
            if calls==2:
                if edit in ("sl","both"):pos.sl+=10
                if edit in ("tp","both"):pos.tp+=12
                if edit=="missing":pos.sl=0
                if edit=="wrong_tp":pos.tp=pos.price_open-30
                if edit=="ownership":pos.magic+=1
            return tuple(copy(x) for x in fetch())
        monkeypatch.setattr(m,"positions_get",read)
        if edit == "missing":
            s.process(st)
            assert s.g.ready and not s.uncertain and s.g.armed_until == armed
            assert pos.ticket in s.g.isolated and pos.ticket not in s.g.owned
        elif edit in ("wrong_tp","ownership"):
            if real and edit!="ownership":
                # REAL stays manual, with both writes and trailing unavailable.
                s.process(st)
            else:
                with pytest.raises(Blocked):
                    s.process(st)
            assert not s.g.ready and s.uncertain
        else:
            s.process(st)
            assert s.g.ready and not s.uncertain
            assert s.g.armed_until==armed and bool(armed)!=real
            assert r["manual_levels"]==dict(sl=pos.sl,tp=pos.tp)
            assert r["plan"]==original
            assert s.live[0]["sl"]==pos.sl and s.live[0]["tp"]==pos.tp
            s.process(st)
            assert s.g.ready and not s.uncertain
            assert s.db.db.execute("SELECT count(*) FROM events WHERE kind='uncertain'").fetchone()[0]==0
        assert len(m.sends)==1
    finally:
        s.db.close()


@pytest.mark.parametrize("real",[False, True])
def test_edit_after_observed_trail(tmp_path,real):
    s,m,st=seeded(tmp_path,real)
    try:
        pos=m.ps[0]
        armed=s.g.armed_until
        risk=pos.price_open-pos.sl
        m.tick.bid=pos.price_current=pos.price_open+1.5*risk
        m.tick.ask=m.tick.bid+13
        s.process(st)
        record=next(iter(s.rec.values()))
        assert record["pending_action"]["verified_after_send"]["sl"]==pos.price_open
        pos.tp+=50
        s.process(st)
        assert s.g.ready and not s.uncertain and s.g.armed_until==armed
        assert record["manual_levels"]==dict(sl=pos.sl,tp=pos.tp)
        assert not record.get("pending_action") and len(m.sends)==2
    finally:
        s.db.close()


def test_unverified_trail_still_blocks(tmp_path):
    s,m,st=seeded(tmp_path,False)
    try:
        record=next(iter(s.rec.values()))
        pos=m.ps[0]
        record["pending_action"]=dict(kind="steps",req=dict(sl=pos.price_open,tp=pos.tp))
        pos.tp+=10
        with pytest.raises(Blocked):
            s.process(st)
        assert not s.g.ready and s.uncertain
        assert record.get("pending_action") and len(m.sends)==1
    finally:
        s.db.close()
