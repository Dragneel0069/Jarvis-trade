import threading, pytest
from app import Runtime, create
from test_safety import setup
from test_session import snapshot
from playwright.sync_api import sync_playwright, expect
from safety import Blocked
import aurora


def test_broker_disconnect_exposes_reason_and_disarms(tmp_path, monkeypatch):
    rt, mt = desk(tmp_path, monkeypatch, False)
    session = rt.session
    session.g.armed_until = float("inf")
    state = snapshot(mt)
    state["connection"].update(
        verified=False, connected=False, status=aurora.BROKER_DISCONNECTED
    )
    rt.step(mt, state)
    assert not rt.connected and not rt.algo and not rt.summary()["armed"]
    assert rt.summary()["brokerOffline"]
    assert session.g.armed_until == 0 and not mt.sends
    assert rt.snapshot()["connection"]["status"] == aurora.BROKER_DISCONNECTED
    rt.step(mt, snapshot(mt))
    assert rt.connected and rt.session is not session and not mt.sends
    assert not rt.summary()["brokerOffline"]
    assert "Jarvis stayed running" in rt.summary()["lastReconnect"]
    rt.lost("done")


def desk(tmp_path, monkeypatch, real=True, **opts):
    monkeypatch.setattr("app.aurora_running", lambda: False)
    g, _, _ = setup(tmp_path, real, **opts)
    r = Runtime(g.cfg)
    r.step(g.mt, snapshot(g.mt))
    return r, g.mt


@pytest.mark.parametrize(
    "opts",
    [
        {"REAL_LOGIN": ""},
        {"REAL_SERVER": "wrong"},
        {"ENABLE_REAL_TRADING": "false"},
        {"REAL_MAX_LOT": ""},
        {"REAL_SIZING": ""},
    ],
)
def test_fail_closed(tmp_path, monkeypatch, opts):
    r, m = desk(tmp_path, monkeypatch, **opts)
    with pytest.raises(ValueError):
        r.select_mode(r.session, dict(target="REAL", confirm="REAL " + str(m.a.login)))
    assert not m.sends and r.cfg.mode == "DRY_RUN"
    r.lost("end")


def test_revoke(tmp_path):
    g, r, q = setup(tmp_path, True)

    def changed(*args):
        g.revoked = True

    with pytest.raises(Blocked):
        g.send(q, "entry", r, changed)
    assert not g.mt.sends


def test_demo_cannot_select_real(tmp_path, monkeypatch):
    r, m = desk(tmp_path, monkeypatch, False)
    with pytest.raises(ValueError):
        r.select_mode(r.session, dict(target="REAL", confirm="REAL " + str(m.a.login)))
    assert not m.sends and r.cfg.mode == "DEMO"
    r.lost("end")


def test_toggle(tmp_path, monkeypatch):
    rt, m = desk(tmp_path, monkeypatch, ENABLE_REAL_TRADING="false")
    (tmp_path / ".env").write_text(
        f"REAL_LOGIN={m.a.login}\nREAL_SERVER={m.a.server}\nENABLE_REAL_TRADING=false\n"
    )
    assert rt.cfg.mode == "DRY_RUN"
    http = create(rt.cfg, rt, 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    url = "http://127.0.0.1:" + str(http.server_port)
    try:
        with sync_playwright() as pw:
            browser = pw.chromium.launch(channel="chrome", headless=True)
            page = browser.new_page()
            page.set_default_timeout(9000)
            page.goto(url)
            page.click("[data-id=controls]")
            toggle = page.get_by_role("switch", name="Real trading")
            expect(toggle).to_be_enabled()
            expect(page.locator("#modeHelp")).to_contain_text("REAL connected")
            expect(page.locator("#arm")).to_be_disabled()
            page.on("dialog", lambda d: d.accept())
            with page.expect_response("**/api/control") as response:
                toggle.click()
            assert response.value.ok and not m.sends
            rt.step(m, snapshot(m))
            assert rt.cfg.mode == "REAL" and not rt.manual_issue() and not m.sends
            page.reload()
            page.click("[data-id=controls]")
            expect(toggle).to_have_attribute("aria-checked", "true")
            with page.expect_response("**/api/control") as response:
                toggle.click()
            assert response.value.ok and not rt.cfg.real_on
            rt.step(m, snapshot(m))
            assert rt.cfg.mode == "DRY_RUN" and not m.sends
            browser.close()
        assert not rt.cfg.real_on
        with pytest.raises(ValueError, match="manual only"):
            rt.select_mode(
                rt.session,
                dict(target="REAL", enableReal=True, confirm="REAL " + str(m.a.login)),
                local=True,
            )
        assert not rt.cfg.real_on and not rt.pending_mode
    finally:
        http.shutdown()
        http.server_close()
        rt.lost("test ended")
        assert not m.sends


def test_demo_opt_in(tmp_path, monkeypatch):
    rt, m = desk(tmp_path, monkeypatch, False)
    (tmp_path / ".env").write_text(
        f"MODE=DEMO\nDEMO_LOGIN={m.a.login}\nDEMO_SERVER={m.a.server}\n"
    )
    m.t.trade_allowed = False
    rt.step(m, snapshot(m))
    http = create(rt.cfg, rt, 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(channel="chrome", headless=True)
            p = b.new_page()
            p.goto("http://127.0.0.1:" + str(http.server_port))
            p.click("[data-id=controls]")
            p.on("dialog", lambda d: d.accept())
            with p.expect_response("**/api/control") as resp:
                p.click("#autoDemo", timeout=5000)
            assert resp.value.ok and rt.cfg.auto_demo
            rt.step(m, snapshot(m))
            expect(p.locator("#armed")).to_have_text("Algo Trading off")
            with p.expect_response("**/api/control"):
                p.click("#disarm")
            rt.step(m, snapshot(m))
            assert rt.cfg.paused.exists() and not rt.session.login_pending
            b.close()
    finally:
        http.shutdown()
        http.server_close()
        rt.lost("done")
        assert not m.sends

def test_local_real_opt_in_is_ephemeral(tmp_path, monkeypatch):
    rt, m = desk(tmp_path, monkeypatch, MODE="DEMO", ENABLE_REAL_TRADING="false")
    cmd=dict(target="REAL", confirm=f"MANUAL REAL {m.a.login} {m.a.server}")
    try:
        with pytest.raises(ValueError):
            rt.select_mode(rt.session,cmd,local=False)
        rt.select_mode(rt.session,cmd,local=True)
        rt.step(m,snapshot(m))
        assert not rt.manual_issue() and rt.summary()["realManual"]
        assert not rt.session.g.armed_until and not m.sends
        rt.lost("disconnect")
        rt.step(m,snapshot(m))
        assert rt.manual_issue() and not rt.cfg.real_on and not rt.summary()["realManual"]
        assert not m.sends
    finally:
        rt.lost("done")
