import pytest
from test_safety import setup, send, SYMBOL
from runtime import Session, Blocked, identity
from ledger import Alerts
from test_demo_execution import state
from datetime import datetime
from safety import IST


def snapshot(m, sym=SYMBOL, key="a"):
    st = state(m)
    st["version"] = "3.2.0"
    st["scanner"] = {}
    if m.a.trade_mode == 2:
        st["connection"]["account_type"] = "real"
    row = st["symbols"].pop(SYMBOL)
    st["symbols"][sym] = row
    row["quote"].update(
        bid=m.tick.bid,
        ask=m.tick.ask,
        spread=13,
        review_required=False,
        stop_cap_pct=2,
        asset_class="crypto",
        spread_atr_limit=0.5,
    )
    row["summary"] = dict(
        models=[
            dict(
                model="course4h",
                name="Test",
                stage="READY",
                reason="test",
                d=1,
                key=key,
                signal_t=m.tick.time - 5,
                checks=list("abcde"),
                entry=m.tick.ask,
                sl=m.tick.ask - 100,
                tp=m.tick.ask + 450,
            )
        ],
        frames={"1m": dict(d=1), "5m": dict(d=1), "15m": dict(d=1)},
        spread_atr=0.2,
        context={},
    )
    return st


def make(tmp_path, real=False, **opts):
    g, r, q = setup(tmp_path, real, **opts)
    m = g.mt
    m.margin = 60
    s = Session(m, g.cfg, g.who, Alerts(g.cfg), lambda: False)
    s.arm = True
    return s, m


@pytest.mark.parametrize("real", [False, True])
def test_restart(tmp_path, real):
    s, m = make(tmp_path, real)
    if real:
        with pytest.raises(Blocked, match="manual only"):
            s.process(snapshot(m))
        assert not m.sends and not s.g.armed_until
        s.db.close()
        return
    s.process(snapshot(m))
    assert len(m.sends) == 1 and m.sends[0]["volume"] == 0.01
    s.db.close()
    other = Session(m, s.cfg, s.who, Alerts(s.cfg), lambda: False)
    with pytest.raises(Blocked):
        other.process(snapshot(m))
    assert other.g.owned and not other.g.armed_until
    m.close()
    with pytest.raises(Blocked):
        other.process(snapshot(m))
    assert next(iter(other.rec.values()))["closed"]
    assert len(m.sends) == 1 and other.db.analytics()["symbol"][0][1] == 1
    other.db.close()


def test_margin(tmp_path):
    g, r, q = setup(tmp_path, True)
    m = g.mt
    m.margin = 35
    for m.factor in (1, 0.8):
        with pytest.raises(Blocked, match="manual only"):
            send(g, r, q)
    assert not m.sends


def test_loss_does_not_unlock_automatic_real_trading(tmp_path):
    g, r, q = setup(tmp_path, True)
    g.mt.a.profit = -500
    with pytest.raises(Blocked, match="manual only"):
        g.verify()
    assert not g.mt.sends


def test_split(tmp_path):
    s, m = make(tmp_path, True, REAL_MAX_OPEN_POSITIONS=2)
    for sym in ("BTCUSD", "ETHUSD", "AAA"):
        s.arm = True
        with pytest.raises(Blocked, match="manual only"):
            s.process(snapshot(m, sym, sym))
    assert not m.sends
    s.db.close()


def test_identity_and_notes(tmp_path):
    s, m = make(tmp_path)
    s.db.note("Review", "Gold", "example")
    assert len(s.db.query("notes", "Gold")) == 1
    m.a.login += 4
    with pytest.raises(Blocked):
        s.process(snapshot(m))
    new = Session(m, s.cfg, identity(m.a), Alerts(s.cfg), lambda: False)
    assert not new.db.query("notes") and not new.rec and not m.sends
    s.db.close()
    new.db.close()


def test_disconnect(tmp_path):
    s, m = make(tmp_path)
    m.t.connected = False
    with pytest.raises(Blocked):
        s.process(snapshot(m))
    assert not m.sends
    s.db.close()


def test_spread_review_filled_then_expired(tmp_path):
    from strategy_alignment import SPREAD_REVIEW
    from types import SimpleNamespace

    s, mt = make(tmp_path)
    mt.a.margin_mode = mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
    alerts = []
    s.db.alerts = SimpleNamespace(push=alerts.append)
    state = snapshot(mt, "SOLUSD")
    row = state["symbols"]["SOLUSD"]
    card = row["summary"]["models"][0]
    card.update(stage="REVIEW", reason=SPREAD_REVIEW)
    s.process(state)
    assert len(mt.sends) == 1
    assert s.watch.outcome("SOLUSD", card)["status"] == "Accepted"
    assert not s.watch.open_fills
    s.process(state)
    assert any("MT5 FILLED" in text and "SOLUSD" in text for text in alerts)
    card["stage"] = "EXPIRED"
    s.process(state)
    shown = s.watch.presentation("SOLUSD", row)[0]
    assert shown["stage"] == "EXPIRED" and shown["execution"]["status"] == "OPEN"
    assert not s.watch.outcome("SOLUSD", dict(card, key="unrelated"))
    assert len(mt.sends) == 1
    s.db.close()
    other = Session(mt, s.cfg, s.who, Alerts(s.cfg), lambda: False)
    try:
        with pytest.raises(Blocked):
            other.process(state)
        assert other.watch.outcome("SOLUSD", card)["ticket"] == mt.ps[0].ticket
        mt.close()
        with pytest.raises(Blocked):
            other.process(state)
        assert not other.watch.open_fills and not other.watch.outcome("SOLUSD", card)
        assert len(mt.sends) == 1
    finally:
        other.db.close()
