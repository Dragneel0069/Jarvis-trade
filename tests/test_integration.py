from app import Runtime, create, Settings, ScopedScanner
from test_session import make, snapshot
from test_scanner import MultiMT5, FakeClock
from safety import instance, Blocked, IST
from ledger import Alerts
from datetime import datetime
import pytest, threading


def test_trail_reconcile(tmp_path):
    s, m = make(tmp_path, False, AUTO_TRAIL="true")
    s.process(snapshot(m))
    with pytest.raises(Blocked, match="flat"):
        s.process(snapshot(m))
    record = next(iter(s.rec.values()))
    pos = record["reconciliation"]["positions"][0]
    m.tick.ask += 70
    m.tick.bid += 70
    s.modify(record, pos, dict(trailingSL=pos["price_open"] + 10), "trail")
    with pytest.raises(Blocked):
        s.process(snapshot(m))
    assert s.g.owned and not s.uncertain and record["verified_sl"] > pos["price_open"]
    s.db.close()


def test_scanner(tmp_path):
    c = Settings(tmp_path, {})
    rt = Runtime(c)
    server = create(c, rt, 0)
    settings, *_ = server.read_controls()
    clock = FakeClock()
    import time

    clock.epoch = time.time()
    import ranked
    import aurora
    settings=aurora.normalize_settings(dict(settings,watchlist_mode="all",max_symbols=1))
    assert settings["watchlist_mode"]=="market_watch"
    m = MultiMT5(clock, ("XAUUSD.a","EURUSD","BTCUSD"))
    m.account.currency = "USD"
    m.account.server = "Elefin-Demo"
    m.positions_get = m.orders_get = lambda: ()
    m.positions_total = m.orders_total = lambda: 0
    scan = ScopedScanner(
        m, settings, clock=lambda: clock.mono, wall=lambda: clock.epoch
    )
    scan.storage = tmp_path / "data"
    try:
        for _ in range(2):
            st = scan.poll()
            rt.step(m, st)
            clock.advance(3)
        assert set(st["symbols"]) == {"XAUUSD.a","EURUSD","BTCUSD"}
        assert "EURGBP.hidden" not in m.quote_requests
        for row in st["symbols"].values():
            for field in ("summary","analysis"):
                assert set(ranked.LABELS) <= {card["model"] for card in row[field]["models"]}
        rt.update_paper(scan)
        assert set(rt.paper)==set(st["symbols"])
        m.instruments["BTCUSD"].visible=False
        assert set(scan.poll(True)["symbols"])=={"XAUUSD.a","EURUSD"}
        assert rt.connected and rt.summary()["rows"] and rt.summary()["shadow"], rt.info
        assert (
            rt.session.db.home / "shadow_research/SHADOW_DASHBOARD.html"
        ).exists(), rt.info
    finally:
        scan.close()
        server.server_close()
        rt.lost("Test complete")


def test_day_across_restart(tmp_path):
    from runtime import Session

    s, m = make(tmp_path)
    m.factor = 0.5
    m.margin = 35
    s.process(snapshot(m))
    with pytest.raises(Blocked):
        s.process(snapshot(m))
    m.close()
    m.margin = 45
    s.process(snapshot(m, "ETHUSD", "new"))
    assert len(m.sends) == 2
    m.ps[-1].ticket = m.ps[-1].identifier = m.deals[-1].position_id = 503
    m.deals[-1].ticket = 603
    m.deals[-1].order = 503
    s.db.close()
    n = Session(m, s.cfg, s.who, Alerts(s.cfg), lambda: False)
    with pytest.raises(Blocked):
        n.process(snapshot(m))
    assert n.g.margins[datetime.now(IST).date().isoformat()] == 80
    assert len(m.sends) == 2
    n.db.close()


def test_mutex(monkeypatch):
    import uuid

    monkeypatch.setattr(
        "safety._WORKER_MUTEX", r"Local\Jarvis_Test_" + uuid.uuid4().hex
    )
    with instance():
        with pytest.raises(Blocked):
            with instance():
                pass


def test_alert(tmp_path):
    (tmp_path / ".env").write_text(
        "TELEGRAM_BOT_TOKEN=synthetic\nTELEGRAM_CHAT_ID=999\n"
    )
    received = threading.Event()

    def fake(token, method, payload):
        if method == "sendMessage" and payload["text"] == "2 open positions":
            received.set()

    a = Alerts(Settings(tmp_path, {}), fake)
    a.push("2 open positions")
    assert received.wait(2)


@pytest.mark.parametrize("kind", ["BUY", "SELL", "strategy"])
def test_supervised(tmp_path, kind):
    s, m = make(tmp_path)
    s.arm = False
    s.request = dict(cmd="preview", symbol="BTCUSD", kind=kind)
    s.process(snapshot(m))
    assert s.ticket and not m.sends
    s.request = dict(cmd="confirm", confirm=s.ticket["phrase"])
    s.process(snapshot(m))
    assert len(m.sends) == 1 and not s.g.armed_until and not s.ticket
    with pytest.raises(Blocked):
        s.process(snapshot(m))
    s.reports()
    assert (s.folder / "AUTO_DEMO_REPORT.json").exists()
    assert (s.folder / "STRATEGY_EXECUTION_REPORT.json").exists()
    assert (s.db.home / "demo_execution/DEMO_EXECUTION_REPORT.json").exists()
    assert s.g.owned and len(m.sends) == 1
    s.db.close()


def test_diagnostics(tmp_path):
    from diagnostics import collect
    from safety import scope

    m = MultiMT5(FakeClock(), ("XAUUSD.a",))
    m.account.currency = "USD"
    m.positions_total = m.orders_total = lambda: 0
    import time

    state = {
        "worker_age": 0,
        "server_time": time.time(),
        "symbols": {},
        "connection": dict(
            verified=True,
            connected=True,
            login=m.account.login,
            server=m.account.server,
            source_id="a",
            account_type="demo",
        ),
    }
    collect(Settings(tmp_path, {}), m, lambda: state)
    f = (
        tmp_path
        / "data"
        / scope((m.account.login, m.account.server, 0))
        / "diagnostics.txt"
    )
    assert "READ ONLY" in f.read_text(encoding="utf8")


def test_dry_worker(tmp_path, monkeypatch):
    import aurora, time

    stop = threading.Event()
    monkeypatch.setattr(aurora, "STOP", stop)
    c = Settings(tmp_path, {"SHADOW_PROFILE": "off"})
    rt = Runtime(c)
    server = create(c, rt, 0)
    clock = FakeClock()
    clock.epoch = time.time()
    m = MultiMT5(clock, ("XAUUSD.a",))
    m.__name__ = "MockTerminal"
    m.positions_get = m.orders_get = lambda: ()
    worker = threading.Thread(target=rt.worker, args=(server, m), daemon=True)
    worker.start()
    try:
        for _ in range(50):
            if rt.connected:
                break
            time.sleep(0.1)
        assert rt.connected and not rt.summary()["armed"], rt.info
    finally:
        stop.set()
        worker.join(4)
        server.server_close()
        rt.lost("End test")
    assert not worker.is_alive()


def test_real_missing_delta(tmp_path):
    s, m = make(tmp_path, True, REAL_MAX_OPEN_POSITIONS=2)
    fill = m.order_send

    def delayed(req):
        result = fill(req)
        m.a.margin = 0
        return result

    m.order_send = delayed
    with pytest.raises(Blocked, match="manual only"):
        s.process(snapshot(m))
    assert not m.sends and not s.rec
    s.db.close()


def test_unknown_result(tmp_path):
    s, m = make(tmp_path)
    m.result_mode = "none"
    s.process(snapshot(m))
    s.db.close()
    from runtime import Session

    n = Session(m, s.cfg, s.who, Alerts(s.cfg), lambda: False)
    n.arm = True
    with pytest.raises(Blocked):
        n.process(snapshot(m))
    assert n.uncertain and len(m.sends) == 1
    n.db.close()
