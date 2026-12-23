"""End-to-end order path with the fake MT5 only."""

from types import SimpleNamespace
import time
import pytest
from app import Runtime
from test_session import make, snapshot
from test_safety import setup
from safety import Blocked
from signals import AUTO, TOTAL
from test_institutional import evaluate
from demo_signals import FRAMES


def scenario(tmp_path, monkeypatch, model):
    s, m = make(tmp_path)
    st = snapshot(m)
    row = st["symbols"]["BTCUSD"]
    card = row["summary"]["models"][0]
    card.update(model=model, checks=list("abcdef"[: TOTAL.get(model, 5)]))
    if model == "liquidity4h":
        import liquidity4h
        st["symbols"]["EURUSD"] = st["symbols"].pop("BTCUSD")
        row['quote']['min_tick'] = m.meta.trade_tick_size
        card.update(tf=15, checks=list(liquidity4h.RULES))
    if model == "mtf_liquidity_sd":
        import mtf_zone_retest
        card.update(tf=5, checks=list(mtf_zone_retest.RULES))
    if model == "volume":
        row["summary"]["frames"]["15m"] = dict(d=1)
    if model in ("mm", "wyckoff", "ifvg"):
        card, _, q, _ = evaluate(model)
        row["summary"]["models"] = [card]
        row["quote"].update(q)
        m.tick.ask, m.tick.bid, m.tick.time = q["ask"], q["bid"], q["raw_time"]
        m.meta.point = m.meta.trade_tick_size = 0.01
    if model == "flip":
        card.update(
            stage="REVIEW", reason="Flip + Sweep proxy complete; manually verify"
        )
    if model.startswith("jarvis"):
        row["summary"]["models"] = []
        k = int(model[-1])
        end = m.tick.time // 3600 * 3600 - 7200
        m.tick.time = end + 7200 + 12
        row["quote"]["raw_time"] = m.tick.time
        monkeypatch.setattr("demo_signals.time", SimpleNamespace(time=lambda: end + 12, monotonic=time.monotonic))
        card.update(
            time=end,
            signal_t=end,
            key=str(end),
            tf=FRAMES[k][0],
            playbook=k,
            percent=100,
        )
        if k >= 6:
            card.update(tp=None, tp1=m.tick.ask + 200 if k == 6 else None)
        s.watch.source = ("x", 0)
        stamp = m.tick.time // 300
        s.series["BTCUSD"] = (stamp, [SimpleNamespace(t=end - 300)], {})
        s.watch.cache["BTCUSD"] = ((stamp, None), [card])
    return s, m, st, card


@pytest.mark.parametrize("model", sorted(AUTO))
def test_demo_setup(tmp_path, monkeypatch, model):
    s, m, st, card = scenario(tmp_path, monkeypatch, model)
    try:
        s.process(st)
        assert len(m.sends) == 1, s.status
        assert m.sends[0]["volume"] == m.meta.volume_min and m.sends[0]["sl"] > 0
        assert m.sends[0]["tp"] > 0
        if m.sends[0]["tp"]:
            plan = next(iter(s.rec.values()))["plan"]
            assert plan["original_tp"] == card["tp"]
            assert 4 - 1e-9 <= plan["remaining_rr"] < 4 + plan["tick_size"] / abs(plan["entry"] - plan["sl"]) + 1e-9
        if card.get("playbook"):
            outcome = s.watch.presentation("BTCUSD", st["symbols"]["BTCUSD"])[0][
                "execution"
            ]
            assert outcome["status"] == "Accepted"
        with pytest.raises(Blocked, match="flat"):
            s.process(st)
        assert s.g.owned and not s.uncertain
        m.close()
        s.process(st)
        assert len(m.sends) == 1
    finally:
        s.db.close()


def test_completed_eth_wyckoff_logs_stop_cap_and_executes(tmp_path, monkeypatch):
    session, mt, state, card = scenario(tmp_path, monkeypatch, "jarvis4")
    row = state["symbols"]["BTCUSD"]
    mt.tick.ask, mt.tick.bid = 1477.55, 1476.25
    mt.meta.point = mt.meta.trade_tick_size = 0.01
    row["quote"].update(ask=mt.tick.ask, bid=mt.tick.bid, stop_cap_pct=0.4)
    card.update(entry=1476.55, sl=1468.77, tp=1514.51)
    try:
        session.process(state)
        published = session.watch.presentation("BTCUSD", row)[0]
        assert published["percent"] == 100
        assert published["execution"]["status"] == "Accepted"
        assert session.db.query("events", "stop advisory")
        assert len(mt.sends) == 1 and mt.sends[0]["sl"] == 1468.77
    finally:
        session.db.close()


@pytest.mark.parametrize(
    "fault",
    [
        "stale",
        "forming",
        "tracking",
        "incomplete",
        "missing_sl",
        "missing_tp",
        "stale_source",
        "disabled",
        "stop",
        "wrong_account",
        "bad_check",
    ],
)
def test_rejection(tmp_path, monkeypatch, fault):
    s, m, st, card = scenario(tmp_path, monkeypatch, "jarvis4")
    if fault == "stale":
        m.tick.time += 301
    if fault == "forming":
        card["stage"] = "FORMING"
    if fault == "tracking":
        card["stage"] = "TRACKING"
    if fault == "incomplete":
        card["checks"].pop()
    if fault == "missing_sl":
        card["sl"] = None
    if fault == "missing_tp":
        card["tp"] = None
    if fault == "stale_source":
        s.watch.source = ("other", 0)
    if fault == "disabled":
        s.watch.settings["models"]["jarvis4"]["auto"] = False
    if fault == "stop":
        s.cfg.stop.touch()
    if fault == "wrong_account":
        m.a.trade_mode = 2
    if fault == "bad_check":
        m.check_rc = 1
    try:
        s.process(st)
    except Blocked:
        pass
    assert not m.sends
    s.db.close()


def test_switch_during_submission(tmp_path):
    g, r, q = setup(tmp_path)

    def switch(*args):
        g.mt.a.trade_mode = 2

    with pytest.raises(Blocked):
        g.send(q, "entry", r, switch)
    assert not g.mt.sends


@pytest.mark.parametrize(
    "mode,pause,count", [("DEMO", False, 1), ("DRY_RUN", False, 0), ("DEMO", True, 0)]
)
def test_login(tmp_path, monkeypatch, mode, pause, count):
    monkeypatch.setattr("app.aurora_running", lambda: False)
    g, _, _ = setup(
        tmp_path, MODE=mode, AUTO_DEMO_ON_LOGIN="true", SHADOW_PROFILE="off"
    )
    m = g.mt
    m.margin = 60
    if pause:
        g.cfg.paused.touch()
    rt = Runtime(g.cfg)
    for account in (2, 0, 2):
        m.a.trade_mode = account
        rt.step(m, snapshot(m))
        if account == 2:
            assert not rt.summary()["armed"]
        else:
            assert len(m.sends) == count
    assert len(m.sends) == count
    rt.lost("test")


def test_retired_donchian_cache_cannot_submit(tmp_path, monkeypatch):
    s, m, st, card = scenario(tmp_path, monkeypatch, "jarvis4")
    card.update(model="jarvis7", playbook=7)
    try:
        s.process(st)
        assert not m.sends
        assert not any(c.get("baseModel") == "jarvis7"
                       for c in s.watch.presentation("BTCUSD", st["symbols"]["BTCUSD"]))
    finally:
        s.db.close()


def test_deferred_login(tmp_path, monkeypatch):
    monkeypatch.setattr("app.aurora_running", lambda: False)
    g, _, _ = setup(tmp_path, AUTO_DEMO_ON_LOGIN="true")
    m = g.mt
    m.margin = 60
    rt = Runtime(g.cfg)
    m.t.trade_allowed = False
    rt.step(m, snapshot(m))
    assert not m.sends
    m.t.trade_allowed = True
    rt.step(m, snapshot(m))
    assert len(m.sends) == 1
    rt.lost("test")

@pytest.mark.parametrize("ratio", [0.4, 3, 3.99, 4, 4.01])
def test_auto_quote_target(tmp_path, monkeypatch, ratio):
    s, mt, state, card = scenario(tmp_path, monkeypatch, "jarvis4")
    card.update(tp=mt.tick.ask + 100 * ratio)
    try:
        s.process(state)
        assert len(mt.sends) == 1
        assert mt.sends[0]["tp"] == mt.tick.ask + 400
        assert mt.sends[0]["sl"] == card["sl"]
        view = s.watch.presentation("BTCUSD", state["symbols"]["BTCUSD"])[0]
        result = view["execution"]
        assert s.watch.outcome("BTCUSD", view) == result
        assert not s.watch.outcome("BTCUSD", dict(card, tf=5))
        assert result["status"] == "Accepted"
    finally:
        s.db.close()


def test_eth_spread_explained_on_original_card(tmp_path, monkeypatch):
    s, mt, state, card = scenario(tmp_path, monkeypatch, "jarvis4")
    row = state["symbols"]["BTCUSD"]
    mt.tick.ask, mt.tick.bid = 1480.05, 1478.75
    mt.meta.point = mt.meta.trade_tick_size = 0.01
    row["quote"].update(ask=mt.tick.ask, bid=mt.tick.bid)
    card.update(entry=1480.29, sl=1478.20, tp=1481.13)
    try:
        s.process(state)
        reason = s.watch.presentation("BTCUSD", row)[0]["execution"]["reason"]
        assert "actual 1.3, maximum 1.045" in reason
        assert not mt.sends
    finally:
        s.db.close()

def test_last_quote_rechecked_before_order_send(tmp_path, monkeypatch):
    s, mt, state, card = scenario(tmp_path, monkeypatch, "jarvis4")
    card.update(tp=mt.tick.ask + 400)
    send = s.g.send
    def move_quote(*args):
        assert s.watch.outcome("BTCUSD", card)["status"] == "Executable"
        mt.tick.ask += 1
        return send(*args)
    monkeypatch.setattr(s.g, "send", move_quote)
    try:
        with pytest.raises(Blocked, match="below 4R"):
            s.process(state)
        assert not mt.sends
        assert "below 4R" in s.watch.outcome("BTCUSD", card)["reason"]
        assert s.watch.outcome("BTCUSD", card)["status"] == "Blocked"
        s.process(state)
        assert not s.uncertain and not mt.sends
    finally:
        s.db.close()

@pytest.mark.parametrize("side", [1,-1])
def test_eth_adaptive_review(tmp_path, monkeypatch, side):
    from strategy_alignment import SPREAD_REVIEW
    s, mt, state, card = scenario(tmp_path, monkeypatch, "course4h")
    row = state["symbols"]["BTCUSD"]
    mt.meta.point = mt.meta.trade_tick_size = 0.01
    # Mirror the original long around 1477.91 for the sell test.
    mt.tick.ask, mt.tick.bid = (1477.91,1476.61) if side==1 else (1479.21,1477.91)
    row["quote"].update(ask=mt.tick.ask, bid=mt.tick.bid, spread=1.30)
    row["summary"]["spread_atr"]=0.96
    card.update(entry=1473.47 if side==1 else 1482.35, sl=1463.79 if side==1 else 1492.03,
                tp=1502.51 if side==1 else 1453.31, stage="REVIEW", d=side, reason=SPREAD_REVIEW)
    try:
        s.process(state)
        assert len(mt.sends)==1, s.status
        assert mt.sends[0]["sl"] == card["sl"]
        assert mt.sends[0]["tp"] == (1534.39 if side==1 else 1421.43)
        from signals import demo_preview
        note = demo_preview(card, dict(row["quote"], min_tick=0.01))
        assert f"4R TP {mt.sends[0]['tp']}" in note and "Spread limit 4.84" in note
    finally:
        s.db.close()


def test_spread_recovers_while_fresh(tmp_path, monkeypatch):
    from strategy_alignment import SPREAD_REVIEW
    s, mt, state, card = scenario(tmp_path, monkeypatch, "course4h")
    card.update(stage="REVIEW", reason=SPREAD_REVIEW)
    row=state["symbols"]["BTCUSD"]
    try:
        for spread in (55, 13):
            mt.tick.bid = mt.tick.ask - spread
            row["quote"].update(bid=mt.tick.bid, spread=spread)
            s.process(state)
            assert len(mt.sends)==int(spread==13)
        assert mt.sends[0]["sl"]==card["sl"]
    finally:
        s.db.close()


@pytest.mark.parametrize("why", ["asset review", "stale", "target passed", "bad SL"])
def test_review_does_not_bypass_guards(tmp_path, monkeypatch, why):
    from strategy_alignment import SPREAD_REVIEW
    s, mt, state, card = scenario(tmp_path, monkeypatch, "course4h")
    card.update(stage="REVIEW", reason=SPREAD_REVIEW)
    if why=="asset review": card["reason"]="Asset adaptation requires manual review"
    if why=="stale": card["signal_t"]-=301
    if why=="target passed": card.update(entry=mt.tick.ask-10,tp=mt.tick.ask-1)
    if why=="bad SL": card.update(sl=None)
    try:
        s.process(state)
        assert not mt.sends
    finally:
        s.db.close()

@pytest.mark.parametrize("symbol", "AUDUSD EURUSD GBPUSD NZDUSD USDCAD USDCHF USDJPY XAGUSD XAUUSD BTCUSD ETHUSD SOLUSD".split())
def test_spread_review_symbol_routing(tmp_path, symbol):
    from strategy_alignment import SPREAD_REVIEW
    s, mt = make(tmp_path)
    state = snapshot(mt, symbol)
    card = state["symbols"][symbol]["summary"]["models"][0]
    card.update(model="course4h", checks=list("abcde"), stage="REVIEW",
                reason=SPREAD_REVIEW, tp=mt.tick.ask + 300)
    try:
        s.process(state)
        assert len(mt.sends)==1, s.status
        assert mt.sends[0]["symbol"]==symbol
        assert mt.sends[0]["sl"]==card["sl"]
        assert mt.sends[0]["tp"]==mt.tick.ask + 400
    finally:
        s.db.close()


def test_sniper_review_requires_alignment(tmp_path, monkeypatch):
    from sniper import RULES
    s, mt, state, card = scenario(tmp_path, monkeypatch, "sniper")
    s.watch.settings["models"]["sniper"]["auto"] = True
    card.update(checks=list(RULES), alignment=dict(aligned=False), stage="REVIEW",
                reason="Check 1m alignment and minimum 1.8R.", rr=1.5, tp=mt.tick.ask + 150)
    try:
        s.process(state)
        assert not mt.sends
        card["alignment"]["aligned"]=True
        s.process(state)
        assert len(mt.sends)==1 and mt.sends[0]["tp"]==mt.tick.ask + 400
    finally:
        s.db.close()

def test_sweep_new_symbol_mock_order(tmp_path,monkeypatch):
    s,m,st,card=scenario(tmp_path,monkeypatch,"liquidity4h")
    try:
        st["symbols"]["BTCUSD"]=st["symbols"].pop("EURUSD")
        s.process(st)
        assert len(m.sends)==1 and m.sends[0]["symbol"]=="BTCUSD"
        assert m.sends[0]["sl"]>0 and m.sends[0]["tp"]>0
    finally:
        s.db.close()

@pytest.mark.parametrize("retired", ["five", "course15"])
def test_retired_strategies_no_new_entries(tmp_path, retired):
    from signals import defaults, load_preferences
    from strategy_names import DISPLAY
    import json
    s, m = make(tmp_path)
    try:
        old = defaults()
        old["models"][retired] = dict(scan=True, auto=True, telegram=True)
        path = tmp_path / "old.json"
        path.write_text(json.dumps(old))
        assert load_preferences(path) == defaults()
        assert "Retired" in DISPLAY[retired]
        st = snapshot(m)
        row = st["symbols"]["BTCUSD"]
        row["summary"]["models"][0].update(model=retired, checks=list("abcdef" if retired=="five" else "abcde"))
        s.process(st)
        assert not s.watch.enabled(retired) and not m.sends
        assert not s.watch.presentation("BTCUSD",row)
    finally:
        s.db.close()

@pytest.mark.parametrize('model',['jarvis4','mtf_liquidity_sd','course4h','liquidity4h'])
def test_one_quote_move_reprices_without_widening_stop(tmp_path,monkeypatch,model):
    s,mt,state,card=scenario(tmp_path,monkeypatch,model)
    send=s.g.send
    mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING=mt.a.margin_mode=2
    checks=[]
    def move_once(request,*args):
        checks.append(dict(request))
        if len(checks)==1:
            mt.tick.ask+=1
            mt.tick.bid+=1
        return send(request,*args)
    monkeypatch.setattr(s.g,'send',move_once)
    try:
        s.process(state)
        assert len(checks)==2 and len(mt.sends)==1
        assert mt.sends[0]['sl']==card['sl']==checks[0]['sl']
        assert mt.sends[0]['tp']==mt.tick.ask+4*(mt.tick.ask-card['sl'])
        assert checks[0]['magic']==checks[1]['magic']
        rec=next(iter(s.rec.values()))
        assert rec['plan']['tp']==mt.sends[0]['tp']
        assert rec['quote_refresh']['tp']==checks[0]['tp']
        s.process(state)
        assert len(mt.sends)==len(s.rec)==1
    finally:
        s.db.close()


def test_spread_narrows_during_fresh_window(tmp_path,monkeypatch):
    s,mt,state,card=scenario(tmp_path,monkeypatch,'jarvis4')
    try:
        mt.tick.bid=mt.tick.ask-55
        s.process(state)
        assert not mt.sends and not s.rec
        mt.tick.bid=mt.tick.ask-13
        s.process(state)
        assert len(mt.sends)==1 and mt.sends[0]['sl']==card['sl']
    finally:
        s.db.close()

@pytest.mark.parametrize("model,spread", [("jarvis4",55), ("liquidity4h",17)])
def test_final_spread_spike_never_bypasses_limits(tmp_path,monkeypatch,model,spread):
    s,mt,state,card=scenario(tmp_path,monkeypatch,model)
    send=s.g.send
    def spike(*args):
        mt.tick.bid=mt.tick.ask-spread
        return send(*args)
    monkeypatch.setattr(s.g,"send",spike)
    try:
        with pytest.raises(Blocked,match="(?i)spread"):
            s.process(state)
        assert not mt.sends
        assert next(iter(s.rec.values()))["send_state"]=="FINAL_QUOTE_NOT_SENT"
    finally:
        s.db.close()


def test_short_quote_reprice_keeps_original_stop(tmp_path,monkeypatch):
    s,mt,state,card=scenario(tmp_path,monkeypatch,"course4h")
    card.update(d=-1,entry=mt.tick.bid,sl=mt.tick.bid+100,tp=mt.tick.bid-400)
    send=s.g.send
    def shift(*args):
        if mt.tick.bid==card["entry"]:
            mt.tick.bid-=1
            mt.tick.ask-=1
        return send(*args)
    monkeypatch.setattr(s.g,"send",shift)
    try:
        s.process(state)
        assert len(mt.sends)==1
        assert mt.sends[0]["sl"]==card["sl"]
        assert mt.sends[0]["tp"]==mt.tick.bid-404
    finally:
        s.db.close()


@pytest.mark.parametrize("path,label", [
    ("Second mitigation","Second Mitigation"),
    ("Sweep reclaim","Sweep + Reclaim"),
    ("CHoCH after mitigation","Structure Break (CHoCH)"),
    ("BOS after mitigation","Structure Break (BOS)"),
])
def test_mtf_trigger_receipt(tmp_path,monkeypatch,path,label):
    s,m,st,card=scenario(tmp_path,monkeypatch,"mtf_liquidity_sd")
    card.update(entryPath=path,zone={"tf":"15m"})
    messages=[]
    monkeypatch.setattr(s.db.alerts,"push",messages.append)
    try:
        s.process(st)
        with pytest.raises(Blocked, match="flat"):
            s.process(st)
        expected=label+" · 15m POI · 5m entry"
        assert s.db.trades()[0]["entry_condition"]==expected
        assert any("MT5 FILLED" in msg and expected in msg for msg in messages)
        m.close()
        s.process(st)
        assert s.db.trades()[0]["entry_condition"]==expected
    finally:
        s.db.close()
