"""Offline comparison against two independent strategy imports. Never imports MT5."""

import argparse, json, sys, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent


def run_side(base, path, window):
    sys.path[:0] = [str(base), str(ROOT)]
    import engine
    import replay
    import aurora_shadow as shadow
    import aurora_strategy_execution as strategy
    from aurora_shadow_feed import Blocked
    from test_demo_execution import FakeMT5, EXPECTED, state, SYMBOL
    from types import SimpleNamespace

    assert Path(engine.__file__).parent == base
    data = json.loads(path.read_text(encoding="utf-8-sig")) if path else replay.sample()
    if not data:
        raise ValueError("Empty history")
    out = {}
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
    for name, item in sorted(data.items()):
        owner = {}
        rows = []
        for bar in item["bars"]["1m"][-window:]:
            t = bar["end"]
            view = {}
            cards = replay.detect(data, name, t, owner, snapshot=view)
            if not cards:
                continue
            ticket = []
            row = dict(t=t, cards=cards, tickets=ticket)
            rows.append(row)
            if "contract" not in item:
                continue
            spec = item["contract"]
            mt = FakeMT5()
            mt.meta = SimpleNamespace(**spec["meta"])
            mt.factor = spec["usd_per_price_unit_per_lot"]
            mt.order_calc_margin = lambda side, sym, v, price: (
                v * spec["margin_per_lot"]
            )
            mt.a.margin_free = spec["free_margin"]
            q = view["quote"]
            mt.tick = SimpleNamespace(bid=q["bid"], ask=q["ask"], time=q["raw_time"])
            st = state(mt)
            st["version"] = "3.2.0"
            live = st["symbols"].pop(SYMBOL)
            live.update(view)
            st["symbols"][name] = live
            for _, key, r, m in strategy.candidates(st, c, set()):
                entry = {"id": key}
                ticket.append(entry)
                try:
                    entry["shadow"] = shadow.ticket(mt, c, name, r, m)["volume"]
                    plan, request = strategy.prepare(
                        mt,
                        st,
                        c,
                        EXPECTED,
                        ("MT5", "MT5data"),
                        "x",
                        name,
                        key,
                        "test",
                        123,
                    )
                    entry["demo"] = {
                        k: plan[k] for k in ("entry", "sl", "tp", "volume")
                    }
                except Blocked as e:
                    entry["reason"] = str(e)
            assert not mt.sends
        if not rows:
            raise ValueError(
                "No usable history for "
                + name
                + ". Check 6 native timeframes and warmup."
            )
        out[name] = rows
    print(json.dumps(out, sort_keys=True, allow_nan=False))


def main():
    p = argparse.ArgumentParser()
    p.add_argument("--file", type=Path)
    p.add_argument("--window", type=int, default=4)
    p.add_argument("--require-lots", action="store_true")
    if sys.argv[1:2] == ["--side"]:
        return run_side(
            Path(sys.argv[2]),
            Path(sys.argv[3]) if sys.argv[3] else None,
            int(sys.argv[4]),
        )
    args = p.parse_args()
    if args.window <= 0:
        p.error("Window must be positive")

    def read(base):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(Path(__file__).resolve()),
                    "--side",
                    str(base),
                    str(args.file.resolve()) if args.file else "",
                    str(args.window),
                ],
                cwd=ROOT,
            )
        )

    old = read(ROOT.parent / "Aurora_3.1_MultiMarket")
    new = read(ROOT / "core")
    if old.keys() != new.keys():
        raise SystemExit("Symbol mismatch")
    missing = []
    for k, v in old.items():
        if new[k] != v:
            raise SystemExit("Mismatch for " + k)
        n = sum("demo" in x for row in v for x in row["tickets"])
        if not n:
            missing.append(k)
        print(k, len(v), "snapshots matched,", n, "comparable demo tickets")
    if missing:
        print("Lot coverage missing for", ", ".join(missing))
        if args.require_lots:
            raise SystemExit(2)


if __name__ == "__main__":
    main()
