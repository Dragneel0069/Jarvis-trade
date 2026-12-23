import json
import pytest
from playbook.feed import Bar, load, replay, resolve, csvbars
from playbook.models import (
    analyze,
    partial,
    manage,
    gate,
    pivot,
    locked,
    smt,
    signed,
    gap,
    aggregate,
)
from playbook.checks import audit, costs, metrics

cfg = dict(symbol="BTCUSD", source="Replay", bypass=True)
bars, twin, info = load(cfg)


def mirror(bs):
    return [
        Bar(b.t, 200000 - b.o, 200000 - b.l, 200000 - b.h, 200000 - b.c, b.v, b.spread)
        for b in bs
    ]


@pytest.fixture(scope="module")
def simulations():
    results = []
    for b in [bars, replay("BTCUSD", 7200, 51)]:
        x = analyze(b, twin, info, cfg)
        y = analyze(mirror(b), mirror(twin), info, cfg)
        results.append((b, x, y))
    return results


@pytest.mark.parametrize("k", (1, 2, 3, 4))
def test_mirror(k, simulations):
    found = False
    for b, x, y in simulations:
        longs = [p for p in x if p["k"] == k and p["d"] == 1]
        shorts = [p for p in y if p["k"] == k and p["d"] == -1]
        assert len(longs) == len(shorts)
        for p, q in zip(longs, shorts):
            found = True
            assert (p["time"], p["tf"], p["exit"]) == (q["time"], q["tf"], q["exit"])
            for field in ("sl", "tp1", "tp", "entry", "trail", "distal"):
                if p[field] is None:
                    assert q[field] is None
                else:
                    assert q[field] == pytest.approx(200000 - p[field], abs=1e-7)
    assert found


@pytest.mark.parametrize("k", (1, 2, 3, 4))
def test_no_repaint(k, simulations):
    b, p = next(
        (b, p) for b, x, y in simulations for p in x if p["k"] == k and p["d"] == 1
    )
    i = (p["time"] - b[0].t) // 300
    for forming in (b[i], b[i]._replace(h=1e8, l=1, c=500)):
        result = analyze(b[:i] + [forming], twin[:i], info, cfg, forming=True)
        actual = next(
            x for x in result if x["k"] == k and x["d"] == 1 and x["time"] == p["time"]
        )
        for key in ("sl", "entry", "tp", "tp1", "reason", "score", "smt"):
            assert actual[key] == p[key]


def test_spent(simulations):
    for b, x, y in simulations:
        ids = [(p["d"], p["distal"], p["sl"]) for p in x if p["k"] in (1, 2, 3)]
        assert len(ids) == len(set(ids))
        for field in ("poi", "zone"):
            keys = [(p["d"], *p[field]) for p in x if p.get(field)]
            assert keys and len(keys) == len(set(keys))
        assert all(p["time"] >= b[0].t + 300 for p in x)


def test_smt():
    tb = {i * 300: Bar(i * 300, 4, 6, 1 if i == 4 else 2, 5, 1) for i in range(18)}
    assert smt(tb, (1200, 5), 3600, 4) == "Confirmed"
    inv = {b.t: b for b in signed(mirror(list(tb.values())), -1)}
    assert smt(inv, (1200, 5), 3600, 4, True) == "Confirmed"
    assert smt({}, None, 3600, 4) == "Offline"
    assert smt(tb, (1200, 4), 3600, 5) == "No"


def test_pairs():
    for symbol, inv, expected in [
        ("EURUSD", False, "GBPUSD"),
        ("XAUUSD", True, "DXY"),
        ("BTCUSD", False, "ETHUSD"),
    ]:
        _, _, m = load(dict(symbol=symbol, source="Replay", inverse=inv, bars=600))
        assert m["twin"] == expected
    assert resolve(["a.EURUSDx"], "EURUSD") == "a.EURUSDx"
    assert resolve(["USDX.pro"], "DXY") == "USDX.pro"


def plan():
    return dict(entry=100, trail=95, stage=0, distal=98, tp1=105, tp=125, part=0)


def test_management():
    assert partial(0.01) == 0 and partial(0.02) == 0.01 and partial(0.03) == 0.01
    p = plan()
    manage(p, Bar(0, 101, 106, 99, 105, 1))
    assert p["trail"] == 100 and "No split" in p["alert"]
    manage(p, Bar(1, 105, 110, 104, 109, 1))
    assert p["trail"] == 100
    manage(p, Bar(2, 109, 112, 105, 111, 1), 104)
    assert p["trail"] == 104
    manage(p, Bar(3, 111, 112, 106, 107, 1), 102, True)
    assert p["trail"] == 104 and "CHoCH" in p["exit"]
    p = plan()
    manage(p, Bar(0, 100, 101, 97, 99, 1))
    assert not p.get("exit")
    manage(p, Bar(1, 99, 100, 96, 97, 1))
    assert "DISTAL" in p["exit"]


@pytest.mark.parametrize(
    "m,score",
    [(419, 3), (420, 4), (539, 4), (540, 3), (749, 3), (750, 4), (899, 4), (900, 3)],
)
def test_gate(m, score):
    assert gate(m * 60, True, True, True, {}) == score
    assert not gate(m * 60, True, False, True, {})
    assert not gate(m * 60, True, True, False, {})
    assert gate(m * 60, False, True, True, cfg) == 3


def test_news():
    c = dict(news=[5000])
    assert locked(c, 3200, 1) and locked(c, 6800, 3) and not locked(c, 6801, 3)
    assert not locked(c, 5000, 4) and locked(dict(c, allowTrend=False), 5000, 4)
    assert locked(dict(manualNews=True), 100, 2)
    assert locked(dict(locks=[[100, 500]]), 300, 1) and not locked(
        dict(locks=[[100, 500]]), 99, 1
    )


def test_confirmation():
    b = [Bar(i * 300, 5, 10 if i == 3 else 6, 4, 5, 1) for i in range(7)]
    assert pivot(b, 6, 3, 3) == (True, False)
    assert not any(pivot(b, 5, 3, 3))
    assert len(aggregate(b[:5], 900)) == 1
    z = gap(b[:2] + [Bar(600, 8, 10, 7, 8, 1)], 2, 5)
    assert (z.hi, z.lo) == (7, 6)
    assert not gap(b[:2] + [Bar(600, 8, 10, 6.1, 8, 1)], 2, 5)


@pytest.mark.parametrize("preset", ["Standard", "PRO"])
def test_auditor(preset, simulations):
    c = dict(cfg, preset=preset)
    a = audit(bars, twin, info, c, simulations[0][1])
    assert (
        len(a["flags"]) == 4
        and a["removed"] == 10
        and len(a["variations"]) == 2
        and len(a["worst"]) == 2
    )
    assert a["total"]["n"] == a["trimmed"]["n"] + 10
    assert a["friction"] > 0 and len(a["regimes"]) == 2
    json.dumps(a, allow_nan=False)
    json.dumps(metrics([]), allow_nan=False)
    x = costs([dict(exit="SL", spread=0, risk=0.01, gross=-1)], info, c)
    assert x[0]["cost"] == pytest.approx(1.2 if preset == "Standard" else 0.5)


def test_csv():
    rows = "time,open,high,low,close,volume\n" + "\n".join(
        ",".join(map(str, b[:6])) for b in bars[:101]
    )
    assert len(csvbars(rows)) == 101
    with pytest.raises(ValueError):
        csvbars(rows + "\n1,1,2,5,3,4")


def mm_fixture():
    start = 1767225600
    series = [(109, 110, 108, 109)] * 288
    series[0] = (109, 110, 99, 109)
    series += [(110, 111, 109, 110)] * 12
    series += [
        (110, 110, 105, 106),
        (106, 106.5, 104, 105),
        (105, 106, 103, 104),
        (104, 105, 102, 104),
        (104, 108, 103, 107),
        (107, 107, 102, 103),
        (103, 104, 101, 102),
        (102, 103, 100, 101),
        (101, 102, 100.5, 101),
        (101, 104.1, 100.6, 103),
        (103, 103, 101, 102),
        (102, 102, 100.5, 101),
        (101, 101.5, 100.3, 100.5),
        (100.5, 101, 98.8, 100.2),
        (100.2, 105.5, 100.1, 105),
        (105, 105.1, 100, 100.4),
        (100.4, 101, 100, 100.8),
    ]
    return [Bar(start + 300 * j, *v, 100, 0.01) for j, v in enumerate(series)]


def test_engineered_targets_and_first_touch():
    b = mm_fixture()
    (p,) = analyze(b, b, info, cfg)
    assert p["k"] == 1 and p["engineeredTargets"] == [108, 104.1] and p["tp"] == 111
    assert p["tp1"] == 104.1 and p["sl"] == pytest.approx(98.79)
    assert p["time"] == b[315].t + 300
    assert not analyze(b[:315], b[:315], info, cfg)
    assert not analyze(b, b, info, dict(cfg, news=[p["time"]]))
    assert not analyze(b, b, info, dict(cfg, enabled=[]))


def test_offline_and_inverse_mapping(monkeypatch):
    import MetaTrader5 as mt

    monkeypatch.setattr(mt, "initialize", lambda **kw: False)
    b, t, m = load(dict(symbol="EURUSD", bars=600))
    assert not m["online"] and len(b) == len(t) == 600 and m["source"] == "Replay"


def test_full_stream_prefix():
    prefix = analyze(bars[:4600], twin[:4600], info, cfg)
    after = analyze(bars, twin, info, cfg)
    immutable = lambda p: (
        p["k"],
        p["d"],
        p["time"],
        p["entry"],
        p["sl"],
        p["tp1"],
        p["tp"],
    )
    assert list(map(immutable, prefix)) == [
        immutable(p) for p in after if p["time"] <= bars[4599].t + 300
    ]
