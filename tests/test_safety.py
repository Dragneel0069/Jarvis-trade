import time, pytest
from safety import Settings, Gateway, Blocked, exclusive, scope
from test_demo_execution import FakeMT5, EXPECTED, SYMBOL


class Mock(FakeMT5):
    ACCOUNT_TRADE_MODE_DEMO = 0
    ACCOUNT_TRADE_MODE_REAL = 2
    TRADE_ACTION_SLTP = 6

    def __init__(self):
        super().__init__()
        self.a.profit = 0
        self.a.margin = 0

    def order_send(self, r):
        if "position" not in r:
            result = super().order_send(r)
            self.a.margin += self.margin
            return result
        self.sends.append(r)
        if r["action"] == 6:
            self.ps[0].sl = r["sl"]
        else:
            self.close()
        from types import SimpleNamespace

        return SimpleNamespace(retcode=10009)


def setup(tmp_path, real=False, **changes):
    m = Mock()
    m.margin = 110
    if real:
        m.a.trade_mode = 2
    who = (*EXPECTED[:2], m.a.trade_mode)
    ev = dict(
        MODE="REAL" if real else "DEMO",
        DEMO_LOGIN=EXPECTED[0],
        DEMO_SERVER=EXPECTED[1],
        ENABLE_REAL_TRADING="true",
        REAL_LOGIN=EXPECTED[0],
        REAL_SERVER=EXPECTED[1],
        REAL_MAX_LOT="BROKER_MIN",
        REAL_MAX_OPEN_POSITIONS=1,
        REAL_MAX_DAILY_LOSS_MARGIN_PCT=2.5,
        REAL_TRADE_RISK_MARGIN_PCT=2.5,
        REAL_SIZING="MINIMUM",
    )
    ev.update(changes)
    g = Gateway(m, Settings(tmp_path, ev), who, ("MT5", "MT5data"), lambda: False)
    g.ready = True
    g.armed_until = time.monotonic() + 30
    req = dict(
        action=1,
        symbol=SYMBOL,
        type=0,
        sl=m.tick.ask - 100,
        tp=m.tick.ask + 200,
        volume=0.01,
        magic=1700000401,
    )
    r = dict(
        plan=dict(req, d=1, model="five"),
        account=who,
        terminal_id=g.tid,
        magic=req["magic"],
        ticket=501,
        identifier=501,
    )
    return g, r, req


def send(g, r, q, kind="entry"):
    return g.send(q, kind, r, lambda *args: None)


@pytest.mark.parametrize(
    "field",
    [
        "MODE",
        "REAL_LOGIN",
        "REAL_SERVER",
        "REAL_SIZING",
        "REAL_MAX_LOT",
        "ENABLE_REAL_TRADING",
    ],
)
def test_blank(tmp_path, field):
    g, r, q = setup(tmp_path, True, **{field: ""})
    with pytest.raises(Blocked):
        send(g, r, q)
    assert not g.mt.sends


@pytest.mark.parametrize(
    "error",
    [
        "login",
        "server",
        "mode",
        "kill",
        "recovery",
        "legacy",
        "disconnect",
        "daily",
        "lot",
        "zero",
        "missing",
        "wrong",
        "last",
        "pending",
        "dry",
    ],
)
def test_reject(tmp_path, error):
    g, r, q = setup(tmp_path, error in ("daily", "lot"))
    m = g.mt
    if error == "login":
        m.a.login += 1
    if error == "server":
        m.a.server = "other"
    if error == "mode":
        m.a.trade_mode = 2
    if error == "kill":
        g.cfg.stop.touch()
    if error == "recovery":
        g.ready = False
    if error == "legacy":
        g.legacy = lambda: True
    if error == "disconnect":
        m.t.connected = False
    if error == "daily":
        m.a.profit = -5
    if error == "lot":
        q["volume"] = r["plan"]["volume"] = 0.02
    if error == "zero":
        q["sl"] = 0
    if error == "missing":
        del q["sl"]
    if error == "wrong":
        q["sl"] = 99999
    if error == "pending":
        from types import SimpleNamespace

        m.os = [SimpleNamespace(magic=40000000)]
    if error == "dry":
        g.cfg = Settings(tmp_path, {})
    if error == "last":

        def change():
            m.a.login += 1
            return m.a

        m.account_info = change
    with pytest.raises(Blocked):
        send(g, r, q)
    assert not m.sends


@pytest.mark.parametrize("real", [True, False])
def test_mock_management(tmp_path, real):
    g, r, q = setup(tmp_path, real)
    if real:
        g.cfg.hard = g.cfg.trail = True
        for kind in ("entry", "trail", "exit"):
            with pytest.raises(Blocked, match="manual only"):
                send(g, r, q, kind)
        assert not g.mt.sends
        return
    send(g, r, q)
    m = g.mt
    t = dict(q, action=6, position=501, sl=q["sl"] + 10)
    with pytest.raises(Blocked):
        send(g, r, t, "trail")
    g.cfg.trail = True
    for x in [0, q["sl"], q["sl"] - 1]:
        with pytest.raises(Blocked):
            send(g, r, dict(t, sl=x), "trail")
    send(g, r, t, "trail")
    close = dict(q, type=1, position=501)
    with pytest.raises(Blocked):
        send(g, r, close, "exit")
    g.cfg.hard = True
    g.cfg.stop.touch()
    with pytest.raises(Blocked):
        send(g, r, close, "exit")
    assert (m.ps[0].sl, m.ps[0].tp) == (t["sl"], q["tp"])
    g.cfg.stop.unlink()
    send(g, r, close, "exit")
    assert not m.ps and len(m.sends) == 3


def test_defaults(tmp_path):
    c = Settings(tmp_path, {})
    assert (
        not c.configured
        and c.mode == "DRY_RUN"
        and not c.trail
        and not c.hard
        and not c.errors
    )
    assert scope((7, "a", 2)) != scope((7, "a", 0))
    with pytest.raises(ValueError):
        Settings(tmp_path, dict(DASHBOARD_HOST="0.0.0.0"))
    with exclusive(tmp_path / "lock"):
        with pytest.raises(Blocked):
            with exclusive(tmp_path / "lock"):
                pass


@pytest.mark.parametrize("case", ["manual", "no sl", "no tp", "unknown", "expert",
                                "partial", "legacy", "netting", "real", "changed"])
def test_separate_protected_manual_position(tmp_path, case):
    from types import SimpleNamespace as NS
    g, record, req = setup(tmp_path, real=case=="real", REAL_MAX_OPEN_POSITIONS=2)
    mt = g.mt
    mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
    mt.a.margin_mode = 0 if case=="netting" else 2
    p=NS(symbol="ETHUSD", magic=0, reason=0, volume=30., price_current=1473.,
         type=0, sl=1463., tp=1482., ticket=987, identifier=987)
    mt.ps.append(p)
    mt.deals.append(NS(symbol=p.symbol,position_id=p.identifier,type=0,entry=0,
                       magic=0,reason=0,volume=p.volume))
    if case=="no sl": p.sl=0
    if case=="no tp": p.tp=0
    if case=="unknown": mt.deals.clear()
    if case=="expert": mt.deals[0].reason=3
    if case=="partial": p.volume=10
    if case=="legacy": p.magic=50000000
    if case=="changed": g.owned[p.ticket]=1550000000
    if case=="real": g.manual_real_key="explicit"
    if case in ("manual","real"):
        assert g.verify()==(p,)
        assert not g.owned
    else:
        with pytest.raises(Blocked):
            g.verify()
    assert not mt.sends

def test_real_partial_external_hedge(tmp_path):
    from types import SimpleNamespace as NS
    from datetime import datetime
    from safety import IST
    g, _, req=setup(tmp_path,real=True,REAL_MAX_OPEN_POSITIONS=2,REAL_MAX_DAILY_LOSS_MARGIN_PCT=2.5)
    mt=g.mt
    mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=mt.a.margin_mode=2
    mt.ps.append(NS(symbol=SYMBOL, magic=0, reason=0, volume=25., price_current=1473.,
                    type=0, sl=1463., tp=1482., ticket=987, identifier=987))
    for i, vol in enumerate((30.,5.)):
        mt.deals.append(NS(symbol=SYMBOL,position_id=987,type=i,entry=i,magic=0,reason=0,volume=vol,
                            ticket=99+i,profit=0.,commission=0.,fee=0.,swap=0.))
    g.margins[datetime.now(IST).date().isoformat()]=80
    with pytest.raises(Blocked,match="manual only"):
        g.verify()
    g.manual_real_key="explicit"
    g.verify(True,req)
    assert not g.owned and not mt.sends
    mt.deals[0].reason=3
    with pytest.raises(Blocked,match="Unreconciled"):
        g.verify(True,req)
    mt.deals[0].reason=0
    mt.deals[1].profit=-2
    g.verify(True,req)
    mt.a.margin_mode=0
    with pytest.raises(Blocked,match="hedging"):
        g.verify(True,req)
