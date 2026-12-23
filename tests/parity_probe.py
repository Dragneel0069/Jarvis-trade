"""Run from an isolated interpreter against either the original or the target."""

import json, sys
from pathlib import Path

root = Path(sys.argv[1])
sys.path.insert(0, str(root))
import engine, markets, institutional_engine as ie, institutional_strategies as ins
import test_institutional_liquidity as cases
from test_demo_execution import FakeMT5, EXPECTED, state, SYMBOL
import aurora_strategy_execution as strategy, aurora_shadow as shadow


def probe():
    universe = json.loads(
        (root / "checks/ui_fixture.json").read_text(encoding="utf-8-sig")
    )["symbols"]
    result = {}
    for name, row in universe.items():
        data = {k: v["bars"] for k, v in row["analysis"]["frames"].items()}
        quote = {**markets.classify_symbol({"name": name}), **row["quote"]}
        all_cards = []
        owners = {}
        for cut in (105, 128, 159, 160):
            prefix = {k: v[:cut] for k, v in data.items()}
            quote["raw_time"] = prefix["1m"][-1]["end"]
            cards = engine.analyze(prefix, quote)["models"] + ins.scan(
                prefix, quote, ie.settings(), owners
            )
            all_cards.append(cards)
        result[name] = dict(signals=all_cards, owners=owners)
        # Independent contract exercise. Force a ready synthetic ticket on every alias.
        mt = FakeMT5()
        s = state(mt)
        r = s["symbols"].pop(SYMBOL)
        s["symbols"][name] = r
        r["quote"].update(
            bid=mt.tick.bid,
            ask=mt.tick.ask,
            spread=13,
            review_required=False,
            stop_cap_pct=2,
            asset_class="crypto",
            spread_atr_limit=0.5,
        )
        for k, n in [("five", 6), ("volume", 5)]:
            for d in (1, -1):
                e = mt.tick.ask if d == 1 else mt.tick.bid
                m = dict(
                    model=k,
                    name=k,
                    stage="READY",
                    reason="test",
                    d=d,
                    key="fixture",
                    signal_t=mt.tick.time - 2,
                    checks=["x"] * n,
                    entry=e,
                    sl=e - d * 100,
                    tp=e + d * 200,
                )
                r["summary"] = dict(
                    models=[m],
                    frames={t: dict(d=d) for t in engine.TF},
                    spread_atr=0.2,
                    context={},
                )
                c = dict(
                    demo_login=EXPECTED[0],
                    demo_server=EXPECTED[1],
                    max_positions=1,
                    daily_loss_limit=3,
                    poll_seconds=3,
                    virtual_capital_usd=100,
                    risk_percent=10.0,
                    cost_reserve_usd=0.05,
                    run_profile=shadow.TEST_PROFILE,
                )
                sh = shadow.ticket(mt, c, name, r, m)
                p, q = strategy.prepare(
                    mt,
                    s,
                    c,
                    EXPECTED,
                    ("MT5", "MT5data"),
                    "x",
                    name,
                    sh["id"],
                    "test",
                    123,
                )
                result[name][k + str(d)] = {"plan": p, "request": q, "shadow": sh}
        assert not mt.sends
    for k in ie.NAMES:
        for d in (1, -1):
            for tf in ("1H", "4H"):
                card = cases.actual_card(*cases.source_fixture(k, d, tf))
                assert ie.executable(card)
                result[f"{k}/{d}/{tf}"] = card
    return result


print(json.dumps(probe(), sort_keys=True, allow_nan=False))
