"""Offline Chapter 18 and opt-in regression tests."""

import json
import pytest
from test_demo_auto import scenario
from signals import defaults, load_preferences
from sniper import scan, RULES


def example(d):
    def price(v):
        return 100 + d * (v - 100)

    def bar(t, lo, hi, o, c, span=60):
        return dict(
            t=t,
            end=t + span,
            l=price(lo if d == 1 else hi),
            h=price(hi if d == 1 else lo),
            o=price(o),
            c=price(c),
        )

    def event(t, lo, hi, origin, kind="BOS"):
        return dict(
            t=t,
            d=d,
            type=kind,
            zone=dict(
                t=origin,
                d=d,
                lo=price(lo if d == 1 else hi),
                hi=price(hi if d == 1 else lo),
            ),
        )

    h4 = [bar(i * 14400, 99, 109, 101, 103, 14400) for i in range(5)]
    h4.extend(
        [bar(72000, 97, 104, 103, 100, 14400), bar(86400, 100, 109, 101, 108, 14400)]
    )
    m1 = [bar(100800 + i * 60, 100, 102, 101, 101) for i in range(5)]
    m1.extend(
        [
            bar(101100, 99, 102, 101, 101),
            bar(101160, 101, 104, 101, 103),
            bar(101220, 100, 103, 100, 102),
        ]
    )
    bars = {"4H": h4, "15m": [bar(99900, 101, 107, 103, 105, 900)], "1m": m1}
    states = {
        "Daily": dict(bos=dict(t=72000, d=-d)),
        "4H": dict(
            d=d,
            events=[event(14400, 96, 100, 0), event(100800, 97, 102, 72000, "CHoCH")],
        ),
        "1H": dict(d=d, events=[]),
        "15m": dict(
            d=d, events=[event(90000, 98, 100, 81000)], last=None, highs=[], lows=[]
        ),
        "1m": dict(d=d, events=[event(101220, 99, 101, 101100, "CHoCH")]),
    }
    states["15m"]["highs" if d == 1 else "lows"] = [dict(known=100800, p=price(110))]
    quote = dict(
        bid=price(102) - 0.01,
        ask=price(102) + 0.01,
        spread=0.02,
        min_tick=0.01,
        demo_stop_advisory=True,
    )
    return states, bars, quote, 101280


@pytest.mark.parametrize("d", [1, -1])
def test_sniper_closed_sequence(d):
    states, bars, q, t = example(d)
    card = scan(states, bars, q, t)
    assert card["stage"] == "READY" and card["checks"] == list(RULES)
    assert card["tp"] == 100 + d * 10 and d * (100 - d - card["sl"]) > 0
    assert scan(states, bars, q, t + 300)["stage"] == "READY"
    assert scan(states, bars, q, t + 301)["stage"] == "EXPIRED"
    assert scan(states, bars, dict(q, demo_stop_advisory=False), t + 181)["stage"] == "EXPIRED"
    bars["1m"].pop()
    prior = scan(states, bars, q, t - 60)
    assert (
        len(prior["checks"]) == 7
        and prior["key"] == card["key"]
        and "entry" not in prior
    )
    states["1m"]["events"] = []
    assert len(scan(states, bars, q, t)["checks"]) == 6
    states["1H"]["d"] = -d
    assert len(scan(states, bars, q, t)["checks"]) == 3
    states["Daily"]["bos"] = None
    assert scan(states, bars, q, t)["stage"] == "WAIT"


def test_no_future_target_or_broken_zone():
    states, bars, q, t = example(1)
    states["15m"]["highs"][0]["known"] = t
    assert scan(states, bars, q, t)["stage"] == "REVIEW"
    bars["15m"][0]["c"] = 97
    assert scan(states, bars, q, t)["stage"] == "INVALIDATED"


def test_saved_settings(tmp_path):
    old = defaults()
    old["models"].pop("sniper")
    old["models"]["course4h"]["auto"] = False
    path = tmp_path / "prefs.json"
    path.write_text(json.dumps(old))
    updated = load_preferences(path)
    assert updated["models"].pop("sniper") == dict(scan=True, telegram=True, auto=False)
    assert updated == old


def test_new_model_opt_in(tmp_path, monkeypatch):
    s, m, st, card = scenario(tmp_path, monkeypatch, "sniper")
    card["checks"] = list(RULES)
    card["alignment"] = dict(aligned=True)
    try:
        s.process(st)
        assert not m.sends
        s.watch.settings["models"]["sniper"]["auto"] = True
        s.process(st)
        assert len(m.sends) == 1
    finally:
        s.db.close()
