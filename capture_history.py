"""Read only the already running, configured demo's visible market history."""

import json
import psutil
from safety import Settings, identity, scope
import aurora


def capture(mt):
    c = Settings()
    terminals = [
        p for p in psutil.process_iter(["name"]) if p.info["name"] == "terminal64.exe"
    ]
    if len(terminals) != 1 or not mt.initialize(terminals[0].exe(), timeout=5000):
        raise RuntimeError("Open one signed-in terminal")
    try:

        def verify():
            if (
                not mt.terminal_info().connected
                or identity(mt.account_info()) != c.demo
                or c.demo[2] != mt.ACCOUNT_TRADE_MODE_DEMO
            ):
                raise RuntimeError("Expected demo only")

        verify()
        symbols = [s for s in mt.symbols_get() if s.visible]
        output = {}
        for s in symbols:
            verify()
            try:
                data = {}
                for k, seconds in aurora.TF.items():
                    rates = mt.copy_rates_from_pos(
                        s.name, getattr(mt, "TIMEFRAME_" + aurora.NATIVE_TF[k]), 0, 501
                    )
                    data[k] = aurora.pack_rates(rates, seconds)
                    for b, r in zip(data[k], rates):
                        b["spread_price"] = int(r["spread"]) * s.point
                item = dict(
                    bars=data,
                    profile=aurora.classify_symbol(s),
                    quote={"point": s.point, "digits": s.digits},
                )
                price = data["1m"][-1]["c"]
                margin = mt.order_calc_margin(
                    mt.ORDER_TYPE_BUY, s.name, s.volume_min, price
                )
                if margin and s.trade_tick_size and s.trade_tick_value_loss:
                    meta = {
                        k: getattr(s, k)
                        for k in "select volume_min volume_max volume_step trade_tick_size point trade_mode trade_stops_level trade_freeze_level trade_exemode filling_mode order_mode".split()
                    }
                    item["contract"] = dict(
                        meta=meta,
                        usd_per_price_unit_per_lot=s.trade_tick_value_loss
                        / s.trade_tick_size,
                        margin_per_lot=margin / s.volume_min,
                        free_margin=100,
                    )
                output[s.name] = item
            except Exception as ex:
                print("Skipped", s.name, type(ex).__name__)
        verify()
        if not output:
            raise RuntimeError("No usable history")
        home = c.root / "data" / scope(c.demo)
        home.mkdir(exist_ok=True, parents=True)
        (home / "history.json").write_text(
            json.dumps(output, allow_nan=False), encoding="utf8"
        )
        print(
            len(output),
            "of",
            len(symbols),
            "visible symbols captured.",
            sum("contract" in x for x in output.values()),
            "contract snapshots.",
        )
    finally:
        mt.shutdown()


if __name__ == "__main__":
    import MetaTrader5 as mt

    capture(mt)
