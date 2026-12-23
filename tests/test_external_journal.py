from types import SimpleNamespace as NS
from test_session import make, snapshot
from external_journal import ManualHistory
import pytest
import time


def deal(ticket, pid, action=0, side=0, lots=1., pnl=0., reason=0, magic=0):
    return NS(ticket=ticket,position_id=pid,entry=action,type=side,volume=lots,
              price=100.+ticket,symbol="ETHUSD",magic=magic,reason=reason,
              time_msc=(int(time.time())+7200+ticket)*1000, profit=pnl,
              commission=-.05,swap=-.02,fee=-.01)


@pytest.mark.parametrize("real",[False, True])
def test_hedges_partial_close_restart(tmp_path,real):
    s,mt=make(tmp_path,real)
    state=snapshot(mt)
    row=next(iter(state["symbols"].values()))
    row["live"]=True
    row["quote"]["clock_delta"]=-7199
    s.live=[dict(identifier=pid,volume=1,sl=95,tp=105) for pid in (10,11)]
    mt.deals=[deal(1,10),deal(2,11,side=1,reason=2),deal(3,12,reason=3,magic=1500000010),
              deal(4,12,1,1)]
    try:
        s.manual_history.sync(s,state)
        rows=s.db.trades()
        assert {x["side"] for x in rows}=={"BUY","SELL"}
        assert len(rows)==2 and all(x["status"]=="Open" for x in rows)
        assert rows[0]["opened"]==mt.deals[1].time_msc/1000-7200
        mt.deals.append(deal(5,10,1,1,.4,5.,1))
        s.live[0]["volume"]=.6
        s.manual_history.sync(s,state)
        p=next(x for x in s.db.trades() if x["ticket"]==10)
        assert p["remaining"]==.6 and p["pnl"]==4.84 and p["partialAt"]
        mt.deals.append(deal(6,10,1,1,.6,-2.,4))
        s.live.pop(0)
        s.manual_history.sync(s,state)
        ManualHistory().sync(s,state)
        rows=s.db.trades()
        assert len(rows)==2
        p=rows[0]
        assert p["status"]=="Closed" and p["pnl"]==2.76
        assert p["exit"]==105.6 and p["reason"]=="Stop loss"
        assert len(s.db.query("events","manual entry"))==2
        assert len(s.db.query("events","manual exit"))==2
        assert not s.db.records() and not s.g.owned and not mt.sends
    finally:
        s.db.close()


def test_manual_sync_identity(tmp_path):
    s,mt=make(tmp_path)
    state=snapshot(mt)
    def switch(*args,**kw):
        mt.a.login+=1
        return (deal(1,10),)
    mt.history_deals_get=switch
    try:
        s.manual_history.poll(s,state)
        assert "Retrying" in s.manual_history.status
        assert not s.db.trades() and not mt.sends
    finally:
        s.db.close()


def test_history_late_clock_and_account_separation(tmp_path):
    s,mt=make(tmp_path)
    st=snapshot(mt)
    mt.deals=[deal(1,10),deal(2,10,1,1,1,-80.4,4)]
    try:
        s.manual_history.sync(s,st)
        row=next(iter(st["symbols"].values()))
        row["live"]=True
        row["quote"]["clock_delta"]=-7198
        s.manual_history.sync(s,st)
        assert s.db.trades()[0]["closed"]==mt.deals[1].time_msc/1000-7200
        assert len(s.db.query("events","manual exit"))==1
    finally:s.db.close()
    real,m=make(tmp_path,True)
    try:
        real.manual_history.sync(real,snapshot(m))
        assert not real.db.trades() and not m.sends
    finally:real.db.close()
