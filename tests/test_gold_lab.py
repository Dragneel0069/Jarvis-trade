import pytest

import gold_lab as lab


def test_bad_grid_and_invalid_ohlc():
    row = {
        "time": lab.start(1800000000),
        "open": 1,
        "high": 2,
        "low": 1,
        "close": 2,
        "bid": 1,
        "ask": 2,
    }
    lab.validate([row])
    for bad in [
        {"close": float("nan")},
        {"low": 1.1},
        {"ask": 0.9},
        {"time": row["time"] + 1},
    ]:
        with pytest.raises(ValueError):
            lab.validate([row | bad])
    with pytest.raises(ValueError):
        lab.validate([row, row])


def test_filter_and_independent_limits():
    assert lab.regime([100, 101, 102, 103]) == "trend"
    assert lab.regime([100, 101, 100, 101, 100]) == "range"
    assert lab.regime([100, 101, 100, 110]) == "shock"
    assert lab.risk(0.2, "trend", [], False) is None
    assert lab.risk(2, "trend", [], False)
    assert lab.risk(0.1, "shock", [], False)
    assert lab.risk(0.1, "trend", [-101], False)
    assert lab.risk(0.1, "trend", [], True)
    assert lab.drift([1] * 10 + [-1] * 10)
    assert not lab.drift([1] * 20)


def test_scoring_and_correlation():
    assert lab.probability([0, 0], [1, 2]) == 0.5
    assert lab.fit([([1], 1), ([1], 1), ([1], 0)])[0] > 0
    signals = [(1953, 1, 0.6), (2034, 1, 0.7), (1443, -1, 0.4)]
    assert lab.select(signals, {"1953:2034": 0.95}) == [2034]
    assert lab.select(signals, {"1953:2034": 0.2}) == [2034, 1953]
    assert not lab.select([(1953, 1, 0.6), (1443, -1, 0.6)], {})


def test_paper_paths(monkeypatch):
    import gold_rules

    monkeypatch.setattr(gold_rules, "votes", lambda rows: [{1953: 1} for r in rows])
    t = lab.start(1800000000)
    bars = [
        {"time": t + i * 300, "open": 100, "high": 101, "low": 99, "close": 100}
        for i in range(72)
    ]
    model = {
        "weights": [2] + [0] * 15,
        "correlations": {},
        "until": "2020-01-01",
        "version": "test",
    }
    snap = {
        "bars": bars[:1],
        "time": t + 300,
        "bid": 100,
        "ask": 100.1,
        "symbol": "XAUUSD",
    }
    book = {}
    lab.tick(book, snap, model)
    assert book["position"]["entry"] == pytest.approx(100.2)
    lab.tick(book, snap, model)
    lab.tick(
        book, snap | {"time": t + 21600, "bars": bars, "bid": 101, "ask": 101.1}, model
    )
    assert not book["position"] and book["trades"][0]["net"] == 0.7
    for override in ({"time": t + 360}, {"ask": 102}):
        empty = {}
        lab.tick(empty, snap | override, model)
        assert not empty.get("position")
    with pytest.raises(ValueError):
        lab.tick({}, snap, model | {"until": "2099-01-01"})


def test_training_cutoff_and_approval():
    import gold_train

    with pytest.raises(ValueError):
        gold_train.train([])
    with pytest.raises(ValueError):
        gold_train.approve({"version": "abc", "eligible": False}, "abc")
    with pytest.raises(ValueError):
        gold_train.approve({"version": "abc", "eligible": True}, "wrong")


def test_live_paper_is_separate_and_persistent(tmp_path, monkeypatch):
    import json

    import gold_rules

    monkeypatch.setattr(gold_rules, "votes", lambda bars: [{1953: 1} for b in bars])
    desk = lab.Desk(tmp_path)
    t = lab.start(1900000000)
    rows = [{"time": t, "open": 100, "high": 101, "low": 99, "close": 100}]
    snap = {"bars": rows, "time": t + 300, "bid": 100, "ask": 100.1, "symbol": "XAUUSD"}
    desk.update("one", snap, False)
    assert not desk.view("one", t + 300)["position"]
    assert desk.view("one", t + 350)["feed"] == "STALE"
    assert desk.view("two", t + 300)["feed"] == "DISCONNECTED"
    model = desk.model | {"eligible": True, "weights": [2] + [0] * 15}
    model["filtered"] = model["filtered"] | {"trades": 25, "stress": 15, "net": 35}
    model["version"] = lab.version(model)
    (tmp_path / "gold_model.json").write_text(json.dumps(model))
    for _ in range(2):
        desk = lab.Desk(tmp_path)
        desk.update("two", snap, False)
        assert desk.view("two", t + 301)["position"]["entry"] == pytest.approx(100.2)


def test_train_replay_and_future_changes():
    from random import Random

    import gold_train

    rng = Random(42)
    days = []
    for d in range(130):
        start = lab.start(1900000000) + 86400 * d
        price = 4000
        rows = []
        for i in range(73):
            prev = price
            price += rng.randint(-5, 5)
            rows.append(
                {
                    "time": start + i * 300,
                    "bid": prev - 0.05,
                    "ask": prev + 0.05,
                    "open": prev,
                    "high": max(prev, price) + 1,
                    "low": min(prev, price) - 1,
                    "close": price,
                }
            )
        days.append(rows)
    split = lab.date(days[100][0]["time"])
    model = gold_train.evaluate(days, split)
    assert model["training_days"] == 100 and model["test_days"] == 30
    assert len(model["diagnostics"]) == 10
    assert all(
        0 <= row["accepted"] <= row["signals"] <= 30
        for row in model["diagnostics"].values()
    )
    days[-1][-1]["ask"] += 50
    changed = gold_train.evaluate(days, split)
    assert model["weights"] == changed["weights"]
    assert model["correlations"] == changed["correlations"]
    assert model["version"] != changed["version"]
    with pytest.raises(ValueError):
        gold_train.evaluate(days[::-1], split)


def test_invalid_paper_model_cannot_bypass_gate(tmp_path):
    import json
    from pathlib import Path

    candidate = json.loads(
        (Path(__file__).resolve().parents[1] / "gold_candidate.json").read_text()
    )
    candidate["eligible"] = True
    (tmp_path / "gold_model.json").write_text(json.dumps(candidate))
    with pytest.raises(ValueError):
        lab.Desk(tmp_path).load("one")
