"""Configured DEMO only. All broker calls use the test doubles."""
import pytest
from test_demo_auto import scenario
from test_session import make, snapshot
from safety import broker, Blocked
from signals import AVAILABLE, SNIPER_RULES
from demo_signals import attention_cards


@pytest.mark.parametrize("model", sorted(AVAILABLE))
def test_high_risk_and_margin_keep_minimum_and_protection(tmp_path, monkeypatch, model):
    s, mt, state, card = scenario(tmp_path, monkeypatch, model)
    if model.startswith("strata"):
        import ranked
        assert not s.watch.automatic(model)
        s.watch.set_auto(model, True)
        card.update(tf=5, checks=ranked.CHECKS.copy())
    if model == "sniper":
        s.watch.settings["models"][model]["auto"] = True
        card.update(checks=list(SNIPER_RULES), alignment=dict(aligned=True))
    mt.a.margin_mode = mt.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
    mt.margin = 250
    mt.factor = 10000
    try:
        s.process(state)
        assert len(mt.sends) == 1, s.status
        order = mt.sends[0]
        plan = next(iter(s.rec.values()))["plan"]
        assert order["volume"] == mt.meta.volume_min and order["sl"] == plan["sl"] > 0
        assert plan["estimated_margin"] == 250 and plan["estimated_stop_loss"] > 10
        assert order["tp"] > 0
        assert plan["remaining_rr"] >= 4 - 1e-9
        s.process(state)
        assert len(mt.sends) == 1 and not s.uncertain and s.g.ready
        assert s.watch.outcome("EURUSD" if model=="liquidity4h" else "BTCUSD", card)["status"] == "OPEN"
    finally:
        s.db.close()


@pytest.mark.parametrize("model", ["mtf_liquidity_sd","course4h","jarvis4"])
@pytest.mark.parametrize("age", [181,299,300,301])
def test_five_minute_window(tmp_path, monkeypatch, model, age):
    s, mt, st, card = scenario(tmp_path,monkeypatch,model)
    if model == "jarvis4":
        # The strategy is anchored to UTC, broker quotes to the server clock.
        card["time"] = card["signal_t"] = card["time"] + 12 - age
        card["key"] = str(card["time"])
    else:
        card["signal_t"] = mt.tick.time - age
    try:
        s.process(st)
        assert len(mt.sends) == int(age <= 300), s.status
    finally:
        s.db.close()


@pytest.mark.parametrize("model", ["mtf_liquidity_sd", "course4h", "jarvis4"])
def test_broker_free_margin_remains_required(tmp_path,monkeypatch,model):
    s,mt,st,card=scenario(tmp_path,monkeypatch,model)
    mt.margin = mt.a.margin_free + 1
    try:
        s.process(st)
        assert not mt.sends and "free margin" in s.status
    finally:
        s.db.close()


@pytest.mark.parametrize("real", [False, True])
def test_manual_caps_and_signal_age(tmp_path,real):
    s,mt=make(tmp_path,real)
    st=snapshot(mt)
    card=st["symbols"]["BTCUSD"]["summary"]["models"][0]
    card["signal_t"]=mt.tick.time-220
    try:
        assert list(attention_cards(s,st))
        for factor,margin,reason in [(100,60,"risk"),(1,250,"margin")]:
            mt.factor, mt.margin = factor, margin
            def measure():
                return broker.measure(s.g,mt.a,mt.meta,"BTCUSD",1,mt.tick.bid,mt.tick.ask,
                                      card["sl"],card["tp"],0.01,mt.tick.ask,100)
            assert measure()["estimated_margin"]==margin
    finally:
        s.db.close()
