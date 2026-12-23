import pytest
from test_protection_race import seeded
from types import SimpleNamespace as NS
from safety import Blocked


@pytest.mark.parametrize("real", [False, True])
def test_close_before_history(tmp_path,real,monkeypatch):
    s,m,st = seeded(tmp_path, real)
    try:
        armed = s.g.armed_until
        m.close()
        deal = m.deals.pop()
        monkeypatch.setattr("runtime.time.sleep", lambda delay: m.deals.append(deal))
        s.process(st)
        s.process(st)
        assert next(iter(s.rec.values()))["closed"]
        assert s.g.ready and not s.uncertain and s.g.armed_until == armed
        assert len(m.sends) == 1
    finally:
        s.db.close()


def test_external_manual_ticket_without_levels(tmp_path):
    s, m, st = seeded(tmp_path, False)
    try:
        m.ps.append(NS(ticket=900,identifier=900,magic=0,reason=1,symbol="EURUSD",
                       price_open=1.10,price_current=1.11,volume=0.1,type=0,sl=0,tp=0))
        m.deals.append(NS(position_id=900,magic=0,reason=1,symbol="EURUSD",
                          entry=0,type=0,volume=0.1,ticket=800))
        s.process(st)
        assert s.g.ready and s.g.armed_until and 900 not in s.g.owned
        assert s.g.verify(req={"symbol":"AUDUSD","type":0})
        with pytest.raises(Blocked):
            s.g.verify(req={"symbol":"EURUSD","type":0})
    finally:
        s.db.close()


@pytest.mark.parametrize("real", [False, True])
@pytest.mark.parametrize("edit", ["sl", "tp", "both", "partial", "close", "stop", "target"])
def test_manual_management(tmp_path, real, edit, monkeypatch):
    s, m, st = seeded(tmp_path, real)
    try:
        armed = s.g.armed_until
        pos = m.ps[0]
        sl, tp = pos.sl, pos.tp
        if edit in ("sl", "both"):
            pos.sl = 0
        if edit in ("tp", "both"):
            pos.tp = 0
        if edit == "partial":
            pos.volume /= 2
            m.deals.append(NS(**{**vars(m.deals[0]),"ticket":603,"order":503,
                "entry":1,"type":1-pos.type,"volume":pos.volume,"reason":0,"magic":0}))
        if edit == "close":
            m.close()
        if edit in ("stop", "target"):
            pos.tp += 5
            pos.sl += 5
            s.process(st)
            pos.sl += 2  # another edit after the last poll, just before SL/TP fills
            m.ORDER_REASON_SL, m.ORDER_REASON_TP = 4, 5
            m.os = [NS(ticket=502, magic=pos.magic, symbol=pos.symbol,
                       position_id=pos.identifier, type=1-pos.type, volume_initial=pos.volume,
                       reason=4 if edit=="stop" else 5)]
            def settle(delay):
                m.os.clear()
                m.close()
                m.deals[-1].reason = 4 if edit=="stop" else 5
            monkeypatch.setattr("runtime.time.sleep",settle)
        s.process(st)
        s.process(st)
        assert not s.uncertain and s.g.ready and s.g.armed_until == armed
        assert len(m.sends)==1 and not s.g.owned
        if m.ps:
            assert pos.ticket in s.g.isolated
            if not real:
                assert s.g.verify(req={"symbol":"EURUSD","type":0})
                with pytest.raises(Blocked):
                    s.g.verify(req={"symbol":pos.symbol,"type":0})
            if edit != "partial":
                pos.sl, pos.tp = sl, tp
                s.process(st)
                assert pos.ticket in s.g.owned and not s.g.isolated
        else:
            assert next(iter(s.rec.values()))["closed"]
    finally:
        s.db.close()
