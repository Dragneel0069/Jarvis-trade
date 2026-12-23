import copy
from types import SimpleNamespace
import pytest
from test_session import make, snapshot
from playbook.feed import load
from playbook.models import analyze
from playbook import desk
from signals import Watch, AUTO, LABELS, defaults, validate


def message(k, n, stage=None, key="A"):
    return dict(
        name=LABELS[k],
        model=k,
        stage=stage or ("READY" if n == 5 else "FORMING"),
        d=1,
        tf=5,
        key=key,
        checks=list(map(str, range(n))),
        reason="Test",
        entry=1.05,
        sl=1.04,
        tp=1.07,
        playbook=k.startswith("jarvis"),
    )


@pytest.mark.parametrize("k", ["course4h"] + [f"jarvis{x}" for x in (4,)])
def test_alerts(tmp_path, k):
    s, m = make(tmp_path)
    sent = []
    s.db.alerts = SimpleNamespace(push=sent.append)

    def pulse(n, stage=None, live=True):
        s.watch.alerts("EURUSD", message(k, n, stage), live, "DEMO")

    pulse(0)
    for i in (3, 3, 4, 4, 5, 5):
        pulse(i)
    pulse(0, "INVALIDATED")
    pulse(0, "INVALIDATED")
    assert len(sent) == 4
    for p, t in zip(sent, ("60%", "80%", "100%", "INVALIDATED")):
        assert t in p and "EURUSD" in p and "Analysis only" in p
    assert "1:2" in sent[2]
    s.watch = Watch(s.db)
    pulse(0)
    pulse(5)
    assert len(sent) == 4
    assert len(s.db.query("events", "setup alert")) == 4
    assert not m.sends
    s.db.close()


def test_flip_thresholds_and_gap(tmp_path):
    s, m = make(tmp_path)
    sent = []
    s.db.alerts = SimpleNamespace(push=sent.append)

    def pulse(n, live=True, key="B", stage="WATCH"):
        s.watch.alerts("BTCUSD", message("flip", n, stage, key), live, "DEMO")

    pulse(6)
    pulse(0, False)
    pulse(5)
    assert not sent
    pulse(3, key="C")
    pulse(4, key="C")
    pulse(5, key="C")
    pulse(6, key="C", stage="REVIEW")
    assert (
        len(sent) == 3
        and "67% checks" in sent[0]
        and "83% checks" in sent[1]
        and "100% · REVIEW" in sent[2]
    )
    pulse(6, key="D", stage="READY")
    assert len(sent) == 4
    p = defaults()
    p["models"]["flip"]["telegram"] = False
    s.watch.update(p)
    pulse(6, key="E", stage="READY")
    assert len(sent) == 4
    assert Watch(s.db).settings == p
    assert not m.sends
    s.db.close()


def test_all_demo_auto_controls(tmp_path):
    s, m = make(tmp_path)
    assert {k for k in LABELS if s.watch.automatic(k)} == AUTO
    p = defaults()
    p["models"]["course4h"]["auto"] = False
    s.watch.update(p)
    s.process(snapshot(m))
    assert not m.sends
    assert len(AUTO) == 8
    assert "mtf_liquidity_sd" in AUTO
    for k in AUTO:
        invalid = copy.deepcopy(p)
        invalid["models"][k]["scan"] = False
        invalid["models"][k]["auto"] = True
        with pytest.raises(ValueError):
            validate(invalid)
    s.db.close()


def test_background_without_browser(tmp_path):
    s, m = make(tmp_path)
    state = snapshot(m)
    row = state["symbols"]["BTCUSD"]
    state["symbols"]["ETHUSD"] = copy.deepcopy(row)
    bars, twin, meta = load(dict(symbol="BTCUSD", source="Replay", bars=900))
    for name, b in [("BTCUSD", bars), ("ETHUSD", twin)]:
        s.series[name] = (m.tick.time // 300, b, meta)
    s.watch.tick(s, state)
    assert len(s.watch.jobs) == 2
    for stamp, job in s.watch.jobs.values():
        job.result(timeout=10)
    s.watch.tick(s, state)
    for name in state["symbols"]:
        models = s.watch.presentation(name, row)
        assert {x.get("playbook") for x in models} == set((4,)) | {None}
        assert len(s.watch.cache[name][1]) == 2
    assert len(row["summary"]["models"]) == 1
    assert not s.watch.recent and not m.sends
    s.db.close()


def test_observation_does_not_change_trades():
    bars, twin, meta = load(dict(symbol="BTCUSD", source="Replay", bars=2200))
    cfg = dict(early=True, bypass=True)
    original = analyze(bars, twin, meta, cfg)
    observations = {}
    assert original == analyze(bars, twin, meta, dict(cfg, _observe=observations))
    assert len(observations) == 8
    stream = desk.run(
        {"BTCUSD": (0, bars, meta), "ETHUSD": (0, twin, meta)}, "BTCUSD", {}, True
    )
    assert all(
        x["percent"] == 100 if x["stage"] == "READY" else x["percent"] < 100
        for x in stream
    )


def test_setup_times(tmp_path):
    s,_=make(tmp_path)
    try:
        quote={"clock_delta":-7198.4}
        course=dict(message("course4h",5),signal_t=1797253200)
        assert s.watch.timing("USDJPY",course,quote)["setupAt"]==1797246000
        signal=dict(message("jarvis4",5),time=1797246000,signal_t=1797249600)
        assert s.watch.timing("USDJPY",signal,quote)["setupAt"]==1797246000
        developing=dict(message("jarvis4",4),signal_t=1797249600)
        s.watch.remember_stage("USDJPY",developing)
        at=s.watch.timing("USDJPY",developing,quote)
        assert at["timeLabel"]=="Stage first seen"
        after=Watch(s.db)
        after.remember_stage("USDJPY",developing)
        assert after.timing("USDJPY",dict(developing,signal_t=1797253200),quote)==at
    finally:s.db.close()
