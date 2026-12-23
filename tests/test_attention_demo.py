"""Regression checks using only the in-process mock broker."""

from test_demo_auto import scenario
from test_session import make, snapshot
from safety import Blocked
import demo_signals
import pytest
import time


def hedging(mt):
    mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
    mt.a.margin_mode = 2
    send = mt.order_send

    def distinct(q):
        res = send(q)
        n = len(mt.sends)
        mt.ps[-1].ticket = mt.ps[-1].identifier = mt.deals[-1].position_id = mt.deals[
            -1
        ].order = 500 + n
        mt.deals[-1].ticket = 600 + n
        res.order = 500 + n
        res.deal = 600 + n
        return res

    mt.order_send = distinct


def test_parallel_positions_and_loss_count(tmp_path, monkeypatch):
    s, mt = make(tmp_path)
    hedging(mt)
    monkeypatch.setattr("runtime.auto.losses_today", lambda records: 4)
    for sym, key in [
        ("BTCUSD", "first"),
        ("BTCUSD", "second"),
        ("ETHUSD", "third"),
        ("ETHUSD", "third"),
    ]:
        s.process(snapshot(mt, sym, key))
    assert len(mt.sends) == 3 and len(s.g.owned) == 3
    assert len({p.magic for p in mt.ps}) == 3
    s.db.close()


@pytest.mark.parametrize(
    "fault",
    [
        "none",
        "below_four",
        "bad_stop",
        "no_target",
        "stale",
        "changed",
        "real",
        "expired",
        "off",
        "low",
    ],
)
def test_watch_trade(tmp_path, monkeypatch, fault):
    s, mt, state, card = scenario(tmp_path, monkeypatch, "jarvis4")
    hedging(mt)
    card.update(
        stage="WATCH",
        checks=list("abc"),
        percent=60,
        time=None,
        entry=None,
        sl=None,
        tp=None,
    )
    s.process(state)
    demo_signals.issue_attention(s, state)
    token, offer = next(iter(s.manual_offers.items()))
    cmd = dict(id=token, offer=offer, sl=mt.tick.ask - 100, tp=mt.tick.ask + 400)
    s.manual_queue.append(cmd)
    if fault == "below_four":
        cmd["tp"] = mt.tick.ask + 399
    if fault == "bad_stop":
        cmd["sl"] = mt.tick.ask + 2
    if fault == "no_target":
        cmd["tp"] = 0
    if fault == "stale":
        state["symbols"]["BTCUSD"]["live"] = False
    if fault == "changed":
        card["d"] = -1
    if fault == "real":
        mt.a.trade_mode = 2
    if fault == "expired":
        offer["expires"] = time.monotonic() - 1
    if fault == "off":
        s.cfg.stop.touch()
    if fault == "low":
        card["checks"].pop()
    try:
        if fault == "none":
            s.process(state)
            assert (
                len(mt.sends) == 1
                and mt.sends[0]["sl"] == cmd["sl"]
                and mt.sends[0]["tp"] == cmd["tp"]
            )
            s.manual_queue.append(cmd)
            with pytest.raises(Blocked, match="receipt"):
                s.process(state)
            assert len(mt.sends) == 1
        else:
            with pytest.raises(Blocked):
                s.process(state)
            assert not mt.sends
    finally:
        s.db.close()


@pytest.mark.parametrize(
    "fault",
    ["none", "disabled", "no_margin", "stop", "changed", "missing_sl", "expired", "duplicate"],
)
def test_manual_real_only(tmp_path, fault):
    s, m = make(tmp_path, True)
    s.arm = False
    st = snapshot(m)
    s.process(st)
    assert not m.sends and not s.g.armed_until
    demo_signals.issue_attention(s, st)
    token, offer = next(iter(s.manual_offers.items()))
    cmd = dict(id=token, offer=offer, sl=m.tick.ask - 100, tp=m.tick.ask + 220)
    s.manual_queue.append(cmd)
    if fault == "disabled":
        s.cfg.real_on = False
    if fault == "no_margin":
        m.margin = m.a.margin_free + 1
    if fault == "stop":
        s.cfg.stop.touch()
    if fault == "changed":
        m.a.login += 1
    if fault == "missing_sl":
        cmd["sl"] = 0
    if fault == "expired":
        offer["expires"] = 0
    if fault == "duplicate":
        s.consumed.add(offer["signal_id"][6:])
    try:
        if fault == "none":
            s.process(st)
            assert len(m.sends) == 1 and m.sends[0]["sl"] == cmd["sl"]
            s.process(snapshot(m, key="next"))
            assert len(m.sends) == 1
        else:
            with pytest.raises(Blocked):
                s.process(st)
            assert not m.sends
        assert not s.g.armed_until and not s.g.manual_real_key
    finally:
        s.db.close()


@pytest.mark.parametrize("real", [False, True])
@pytest.mark.parametrize("custom", [True, False])
def test_place_trade_from_scanner(tmp_path, monkeypatch, real, custom):
    import json, threading
    from app import create, ROOT
    from test_modes import desk
    from playwright.sync_api import sync_playwright, expect

    rt, m = desk(tmp_path, monkeypatch, real)
    m.margin = 60
    st = json.loads(
        (ROOT / "core/checks/ui_fixture.json").read_text(encoding="utf-8-sig")
    )
    sample = snapshot(m)
    st.update(connection=sample["connection"], server_time=time.time(), version="3.2.0")
    row = next(iter(st["symbols"].values()))
    sample_row = sample["symbols"]["BTCUSD"]
    row.update(live=True, quote_age_observed=0, analysis_age=0)
    row["quote"].update(sample_row["quote"])
    card = sample_row["summary"]["models"][0]
    card.update(
        stage="WATCH",
        checks=[
            "4H direction and origin zone mapped",
            "4H zone touched by 15m price",
            "15m market shift after HTF touch",
            "15m sweep after market shift",
        ],
    )
    row["summary"]["models"] = [card]
    if "analysis" in row and row["analysis"]:
        row["analysis"]["models"] = [card]
    st["symbols"] = {"BTCUSD": row}
    if not real:
        rt.command = "arm"
    rt.step(m, st)
    assert not rt.manual_issue() and rt.session.manual_cards and not m.sends
    http = create(rt.cfg, rt, 0)
    threading.Thread(target=http.serve_forever, daemon=True).start()
    try:
        with sync_playwright() as pw:
            b = pw.chromium.launch(channel="chrome", headless=True)
            page = b.new_page()
            page.set_default_timeout(4500)
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.goto("http://127.0.0.1:" + str(http.server_port))
            page.locator("#boot").wait_for(state="hidden", timeout=18000)
            page.click("[data-id=live]")
            card_ui = page.frame_locator("#panel").locator("#attentionCards")
            button = card_ui.get_by_role("button", name="Place Trade", exact=True)
            expect(button).to_be_enabled(timeout=4000)
            sl = card_ui.locator("[data-manual-field=sl]")
            tp = card_ui.locator("[data-manual-field=tp]")
            auto = (float(sl.input_value()), float(tp.input_value()))
            assert auto[0] < m.tick.ask < auto[1]
            if real:
                assert auto[1] == pytest.approx(m.tick.ask + 4*(m.tick.ask-auto[0]))
                expect(card_ui).to_contain_text("Est. loss at SL")
            if custom:
                sl.fill("")
                expect(button).to_be_disabled()
                sl.fill(str(int(m.tick.ask - 100)))
                tp.fill(str(int(m.tick.ask + 220)))
                if not real:
                    expect(button).to_be_disabled()
                    tp.fill(str(int(m.tick.ask + 410)))
            else:
                sl.fill("")
                card_ui.get_by_role("button", name="Use auto levels").click()
                assert (float(sl.input_value()), float(tp.input_value())) == auto
            displayed = (float(sl.input_value()), float(tp.input_value()))
            with page.expect_response("**/api/control") as resp:
                button.click()
            assert resp.value.ok, resp.value.text()
            assert not m.sends
            rt.step(m, st)
            assert len(m.sends) == 1, rt.session.manual_result
            assert all(type(m.sends[0][k]) is float for k in ("sl", "tp"))
            assert (m.sends[0]["sl"], m.sends[0]["tp"]) == displayed
            assert not errors
            b.close()
    finally:
        http.shutdown()
        http.server_close()
        rt.lost("done")


@pytest.mark.parametrize("failure", ["", "api", "broker"])
def test_eth_integer_prices(tmp_path, monkeypatch, failure):
    from types import SimpleNamespace

    s, mt, st, card = scenario(tmp_path, monkeypatch, "jarvis4")
    mt.tick.ask, mt.tick.bid = 1470.25, 1468.95
    mt.meta.point = mt.meta.trade_tick_size = 0.01
    row = st["symbols"].pop("BTCUSD")
    row["quote"].update(ask=1470.25, bid=1468.95, spread=1.3)
    st["symbols"]["ETHUSD"] = row
    s.series["ETHUSD"] = s.series.pop("BTCUSD")
    s.watch.cache["ETHUSD"] = s.watch.cache.pop("BTCUSD")
    card.update(
        stage="WATCH",
        checks=list("abc"),
        percent=60,
        time=None,
        entry=None,
        sl=None,
        tp=None,
    )

    def check(req):
        assert type(req["sl"]) is float and type(req["tp"]) is float
        if failure == "api":
            return None
        return SimpleNamespace(retcode=10016 if failure else 0, comment="Invalid stops")

    mt.order_check = check
    mt.last_error = lambda: (-2, 'Invalid "sl" argument')
    try:
        s.process(st)
        demo_signals.issue_attention(s, st)
        token, offer = next(iter(s.manual_offers.items()))
        s.manual_queue.append(dict(id=token, offer=offer, sl=1457, tp=1524))
        if failure:
            with pytest.raises(
                Blocked,
                match='Invalid "sl" argument'
                if failure == "api"
                else "10016.*Invalid stops",
            ):
                s.process(st)
            assert not mt.sends and not s.manual_result["submitted"]
        else:
            s.process(st)
            assert (
                len(mt.sends) == 1
                and mt.sends[0]["sl"] == 1457
                and mt.sends[0]["tp"] == 1524
            )
    finally:
        s.db.close()


@pytest.mark.parametrize(
    "change", ["tighten", "tp", "widen", "missing", "wrong_side", "risk", "restart"]
)
def test_demo_manual_protection_changes(tmp_path, monkeypatch, change):
    from runtime import Session
    from ledger import Alerts

    s, m, st, card = scenario(tmp_path, monkeypatch, "jarvis4")
    hedging(m)
    card.update(
        stage="WATCH",
        checks=list("abc"),
        percent=60,
        time=None,
        entry=None,
        sl=None,
        tp=None,
    )
    s.process(st)
    demo_signals.issue_attention(s, st)
    token, offer = next(iter(s.manual_offers.items()))
    s.manual_queue.append(
        dict(id=token, offer=offer, sl=m.tick.ask - 100, tp=m.tick.ask + 400)
    )
    s.process(st)
    s.process(st)
    pos = m.ps[0]
    original = pos.sl
    pos.tp = m.tick.ask + 180
    if change != "tp":
        pos.sl = m.tick.ask - 60
    if change == "widen":
        pos.sl = original - 10
    if change == "missing":
        pos.sl = 0
    if change == "wrong_side":
        pos.tp = m.tick.ask - 30
    if change == "risk":
        m.factor = 100
    try:
        if change == "missing":
            s.process(st)
            assert s.g.ready and not s.uncertain and pos.ticket in s.g.isolated
            assert pos.ticket not in s.g.owned and len(m.sends) == 1
            return
        if change == "wrong_side":
            with pytest.raises(Blocked, match="BTCUSD"):
                s.process(st)
            assert s.uncertain and not s.g.ready and len(m.sends) == 1
            return
        s.process(st)
        assert s.g.ready and not s.uncertain
        rec = next(iter(s.rec.values()))
        assert rec["plan"]["sl"] == original and rec["manual_levels"] == dict(
            sl=pos.sl, tp=pos.tp
        )
        if change == "restart":
            s.db.close()
            s = Session(m, s.cfg, s.who, Alerts(s.cfg), lambda: False)
            s.arm = True
        s.process(snapshot(m, "ETHUSD", "second"))
        s.process(snapshot(m, "SOLUSD", "third"))
        assert [x["symbol"] for x in m.sends] == ["BTCUSD", "ETHUSD", "SOLUSD"]
        if change == "tighten":
            pos.sl = original
            s.process(st)
            assert rec["manual_levels"]["sl"] == original and s.g.ready
    finally:
        s.db.close()


@pytest.mark.parametrize("side", [-1, 1])
def test_auto_price_sources(tmp_path, side):
    s, m = make(tmp_path)
    try:
        q = dict(bid=100.0, ask=100.1)
        m.meta.trade_tick_size = m.meta.point = 0.01
        m.meta.trade_stops_level = m.meta.trade_freeze_level = 5
        price = q["ask"] if side == 1 else q["bid"]
        card = dict(d=side)
        for source in ("Spread", "Provisional", "Strategy"):
            if source == "Provisional":
                card["early"] = dict(sl=price - side * 1)
            if source == "Strategy":
                card.update(sl=price - side * 1.5, tp=price + side * 4)
            suggestion = demo_signals.suggested_levels(m.meta, q, card)
            assert suggestion["basis"].startswith(source)
            risk = side * (price - suggestion["sl"])
            assert risk > 0 and side * (suggestion["tp"] - price) == pytest.approx(4 * risk, abs=0.01)
        assert not m.sends
    finally:
        s.db.close()

def test_real_manual_three_distinct_same_symbol_tickets(tmp_path):
    s,mt=make(tmp_path,True)
    s.arm=False
    hedging(mt)
    mt.margin=250
    mt.factor=20
    mt.a.profit=-100
    try:
        for i in range(3):
            st=snapshot(mt, key=str(i))
            row=st["symbols"]["BTCUSD"]
            row["quote"]["stop_cap_pct"]=.001
            card=row["summary"]["models"][0]
            card.update(tp=mt.tick.ask+30, signal_t=mt.tick.time-250)
            s.process(st)
            assert len(mt.sends)==i and not s.g.armed_until
            demo_signals.issue_attention(s,st)
            shown=s.manual_cards["BTCUSD"]["course4h"]
            assert shown["sl"]==card["sl"] and shown["tp"]==mt.tick.ask+400
            key=shown["id"]
            s.manual_queue.append(dict(id=key,offer=s.manual_offers[key],sl=shown["sl"],tp=shown["tp"]))
            s.process(st)
            assert len(mt.sends)==i+1 and not s.g.armed_until
            assert mt.sends[-1]["volume"]==mt.meta.volume_min
        s.process(st)
        assert len(s.g.owned)==3 and not s.uncertain
        assert len(mt.sends)==3
    finally:
        s.db.close()


@pytest.mark.parametrize("side",[1,-1])
def test_real_preserves_stop_instead_of_shortening_it(tmp_path,side):
    s,mt=make(tmp_path,True)
    try:
        q=dict(bid=99.9,ask=100.0)
        entry=q["ask"] if side==1 else q["bid"]
        card=dict(d=side,sl=entry-2*side,tp=entry+side)
        levels=demo_signals.suggested_levels(mt.meta,q,card,real=True)
        assert levels["sl"]==card["sl"] and levels["tp"]==pytest.approx(entry+8*side)
        with pytest.raises(Blocked,match="Structural SL"):
            demo_signals.suggested_levels(mt.meta,q,dict(card,sl=entry),real=True)
    finally:
        s.db.close()

def test_real_zone_and_stale_review(tmp_path):
    s,mt=make(tmp_path,True)
    try:
        q=dict(bid=100.,ask=100.2)
        levels=demo_signals.suggested_levels(mt.meta,q,dict(d=1,zone=dict(lo=98.,hi=99.)),real=True)
        assert levels["sl"]==pytest.approx(97.8) and levels["tp"]==pytest.approx(109.8)
        st=snapshot(mt)
        c=st["symbols"]["BTCUSD"]["summary"]["models"][0]
        c.update(stage="REVIEW",signal_t=mt.tick.time-301)
        assert not list(demo_signals.attention_cards(s,st))
        assert not mt.sends
    finally:
        s.db.close()


@pytest.mark.parametrize("model", ["jarvis4", "course4h"])
def test_external_edit_auto_fill(tmp_path, monkeypatch, model):
    s, m, st, card = scenario(tmp_path, monkeypatch, model)
    hedging(m)
    try:
        s.process(st)
        s.process(st)
        pos = m.ps[0]
        rec = next(iter(s.rec.values()))
        original = pos.sl, pos.tp
        pos.sl += rec["plan"]["tick_size"]
        s.process(st)
        assert s.g.ready and rec["manual_levels"] == dict(sl=pos.sl, tp=pos.tp)
        pos.tp = pos.price_open + 200
        pos.sl = original[0] - 10
        s.process(st)
        assert s.g.ready and rec["manual_levels"] == dict(sl=pos.sl, tp=pos.tp)
        assert (rec["plan"]["sl"], rec["plan"]["tp"]) == original
        pos.sl = 0
        s.process(st)
        assert s.g.ready and not s.uncertain and len(m.sends) == 1
        assert pos.ticket in s.g.isolated and pos.ticket not in s.g.owned
    finally:
        s.db.close()


def test_retired_volume_has_no_manual_or_auto_offer(tmp_path):
    s, mt = make(tmp_path)
    state = snapshot(mt)
    row = state["symbols"]["BTCUSD"]["summary"]
    row["frames"]["5m"]["d"] = -1
    row["models"][0].update(model="volume",tp=mt.tick.ask+145)
    try:
        s.process(state)
        demo_signals.issue_attention(s,state)
        assert not mt.sends
        assert not s.desk.registry and not s.manual_offers
    finally:
        s.db.close()


def test_demo_rejection_grouping_and_click_history(tmp_path):
    s, _ = make(tmp_path)
    pushed = []
    s.db.alerts.push = pushed.append
    try:
        for key, reason in (("a", "RR (available 1.5R)"), ("a", "Spread"),
                            ("a", "RR (available 1.6R)"), ("b", "RR (available 1.6R)")):
            s.db.event("rejected", reason, "NZDUSD", "five", notify=True,
                       dedup=True, rejection_key=key)
        assert len(pushed) == 3
        for rr in ("1.1", "1.2"):
            for mode in ("preview", "click"):
                s.db.event("manual blocked", f"RR (available {rr}R)", "AUDUSD", "five",
                           notify=mode=="click", dedup=mode=="preview", rejection_key=(mode,"a"))
        assert len(pushed) == 4
        assert s.db.db.execute("select count(*) from events where kind='manual blocked'").fetchone()[0] == 3
    finally:
        s.db.close()


def test_demo_early_offer_uses_4r(tmp_path):
    from early_desk import PREFIXES
    from aurora_early_execution import MISSING
    s, mt = make(tmp_path)
    st = snapshot(mt)
    card = next(iter(st["symbols"].values()))["summary"]["models"][0]
    price = mt.tick.ask
    stamp = mt.tick.time - 10
    card.update(model="course4h",stage="FORMING", checks=list(PREFIXES["course4h"]),
                zone=dict(lo=price-80,hi=price-20,t=stamp),
                early=dict(entry=price,sl=price-100,tp=price+150,anchor_t=stamp,
                           zone_t=stamp,extreme=price-90,stop_base=price-90,
                           missing=MISSING["course4h"],ttl=900))
    try:
        s.process(st)
        assert not mt.sends
        _, offer, plan, tag, magic = next(iter(s.desk.registry.values()))
        assert offer["kind"] == "early"
        assert offer["tp"] == price+400 and offer["sl"] == price-100
        _, req = s.prepare(plan["symbol"], plan["signal_id"], tag, magic, plan, offer)
        assert req["tp"] == offer["tp"] and not mt.sends
    finally:
        s.db.close()
