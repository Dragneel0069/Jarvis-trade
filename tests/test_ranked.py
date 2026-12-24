import json
from types import SimpleNamespace

import demo_signals
import ranked
import signals
from gold_rules import RECIPES


def test_legacy_and_new_controls(tmp_path):
    old = signals.defaults()
    for key in ranked.LABELS:
        del old["models"][key]
    old["models"]["mm"]["auto"] = False
    file = tmp_path / "settings.json"
    file.write_text(json.dumps(old))
    updated = signals.load_preferences(file)
    assert len(updated["models"]) == 19
    assert not updated["models"]["mm"]["auto"]
    assert all(
        updated["models"][key] == {"scan": True, "telegram": False, "auto": False}
        for key in ranked.LABELS
    )


def test_candidates_and_freshness(monkeypatch):
    t = ranked.window(1800000000) + 300
    monkeypatch.setattr(
        ranked, "votes", lambda rows: [dict.fromkeys(RECIPES, 1) for _ in rows]
    )
    q = {
        "raw_time": t + 2,
        "bid": 100,
        "ask": 100.1,
        "clock_delta": 0,
        "min_tick": 0.01,
    }
    bar = {"t": t - 300, "end": t, "o": 99, "h": 101, "l": 98, "c": 100}
    item = {}
    cards = ranked.scan(item, [bar], q, False)
    assert len(cards) == 10
    assert all(demo_signals.complete(m) for m in cards)
    row = {
        "live": True,
        "feed_state": "LIVE",
        "quote": q,
        "summary": {"models": cards},
        "quote_age_observed": 1,
        "analysis_age": 1,
    }
    s = SimpleNamespace(
        st={"symbols": {"EURUSD": row}},
        who=(123, "Elefin-Demo", 0),
        consumed=set(),
        series={},
        watch=SimpleNamespace(cache={}, automatic=lambda k: k == "strata1953"),
    )
    p = {"demo_login": 123, "demo_server": "Elefin-Demo"}
    chosen = list(demo_signals.candidates(s, p))
    assert len(chosen) == 1 and chosen[0][-1]["model"] == "strata1953"
    s.consumed.add(chosen[0][1])
    assert not list(demo_signals.candidates(s, p))
    assert not any(
        demo_signals.complete(m)
        for m in ranked.scan(item, [bar], q | {"raw_time": t + 301}, False)
    )


def test_every_rule_triggers_once_across_price_scales():
    start = ranked.window(1800000000)
    expected = None
    for scale in (0.01, 1, 20, 1000):
        bars, item, entries = [], {}, {}
        for i in range(40):
            t = start + i * 300
            bars.append(
                {
                    "t": t,
                    "end": t + 300,
                    "o": (100 + i) * scale,
                    "c": (100.8 + i) * scale,
                    "l": (99 + i) * scale,
                    "h": (101 + i) * scale,
                }
            )
            quote = {"raw_time": t + 301, "clock_delta": 0, "min_tick": scale / 100}
            for card in ranked.scan(item, bars, quote, i):
                if card["stage"] == "READY":
                    assert demo_signals.complete(card)
                    assert card["model"] not in entries
                    entries[card["model"]] = card["signal_t"]
        assert set(entries) == set(ranked.LABELS)
        if expected is None:
            expected = entries
        assert entries == expected
