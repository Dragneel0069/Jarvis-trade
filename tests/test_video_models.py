import json
from datetime import datetime, timezone

import pytest
from playbook.feed import Bar, load
from playbook.models import analyze, session_clock, manage, locked, aggregate
from signals import defaults, load_preferences, RETIRED, LABELS
from institutional_strategies import prior_fvg


def test_legacy_migration(tmp_path):
    v = defaults()
    v["models"]["mm"]["auto"] = False
    old = json.loads(json.dumps(v))
    for key in RETIRED:
        old["models"][key] = dict(auto=True, scan=True, telegram=True)
    old["options"].update(early=True, manualNews=False)
    p = tmp_path / "prefs.json"
    p.write_text(json.dumps(old))
    assert load_preferences(p) == v
    assert len(LABELS) == 19
    assert {"five","course15"} <= RETIRED and "liquidity4h" in LABELS
    assert not RETIRED.intersection(LABELS)


def test_fvg_causality():
    sweep = dict(extreme_t=100, extreme=32)
    gap = dict(kind="FVG", tf="15m", created=90, d=1, lo=30, hi=33, invalid_t=None)
    assert prior_fvg([gap], sweep, 1)["tf"] == "15m"
    for change in [
        dict(created=101),
        dict(invalid_t=95),
        dict(d=-1),
        dict(hi=31),
        dict(kind="OB"),
    ]:
        assert prior_fvg([dict(gap, **change)], sweep, 1) is None


@pytest.mark.parametrize("month,h,ny", [(1, 8, 14), (7, 7, 13)])
def test_session_times(month, h, ny):
    def at(hour, minute):
        return datetime(2026, month, 5, hour, minute, tzinfo=timezone.utc).timestamp()

    assert session_clock(at(h, 0))[0] == 0
    assert session_clock(at(ny, 30))[1] == 0


@pytest.mark.parametrize("bias", [1, 0, -1])
def test_orb_first_candle_wick_and_retest(monkeypatch, bias):
    monkeypatch.setattr("playbook.models.orb_trend_at", lambda _: lambda t: bias)
    start = int(datetime(2026, 1, 5, 8, tzinfo=timezone.utc).timestamp())
    bars = [Bar(start - i * 300, 100, 120, 65, 100, 2) for i in range(60, 0, -1)]

    def add(o, h, l, c):
        t = bars[-1].t + 300
        for j in range(3):
            bars.append(Bar(t + j * 300, o, h, l, c, 2))

    def run(retest=False):
        return [
            p
            for p in analyze(
                bars, [], dict(tick=0.1), dict(enabled=[4], orbRetest=retest)
            )
            if p["d"] == 1
        ]

    add(100, 104, 98, 101)
    add(101, 105, 99, 103)
    assert not run()
    add(103, 107, 102, 106)
    if bias != 1:
        assert not run()
        assert not run(True)
        return
    assert run()[0]["sl"] == pytest.approx(97.9)
    assert not run(True)
    add(105, 108, 104, 107)
    assert run(True)[0]["entry"] == 107


def test_retired_donchian_cannot_generate_signals():
    assert "jarvis7" in RETIRED and "jarvis7" not in LABELS
    bars, twin, info = load(dict(symbol="BTCUSD", source="Replay", bars=2100))
    assert not analyze(bars, twin, info, dict(enabled=[7]))


def test_retired_vwap_cannot_generate_signals():
    assert "jarvis5" in RETIRED and "jarvis5" not in LABELS
    b, t, info = load(dict(symbol="BTCUSD", source="Replay", bars=7200))
    assert not analyze(b, t, info, dict(enabled=[5]))
