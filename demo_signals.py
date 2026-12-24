"""Native, closed-candle DEMO tickets for course models and supplemental live models."""

import time
import secrets
from safety import Blocked, broker, require, finite
from signals import TOTAL, LABELS, percent, RETIRED
from sniper import RULES as SNIPER_RULES
from strategy_alignment import SPREAD_REVIEW
import aurora_shadow as shadow
import aurora_strategy_execution as strategy

import liquidity4h
import mtf_zone_retest
import ranked
COURSE = {*ranked.LABELS, mtf_zone_retest.MODEL, "liquidity4h", "sniper", "course15", "course4h", "flip"}
FRAMES = {4: (15,)}


def current_cards(s, sym, row):
    watch = s.watch
    stored = watch.cache.get(sym)
    data = s.series.get(sym)
    if (
        not stored
        or not data
        or watch.source != (s.st["connection"]["source_id"], watch.revision)
    ):
        return
    stamp, bars, _ = data
    raw = (row.get("quote") or {}).get("raw_time")
    if (
        not bars
        or not finite(raw)
        or raw // 300 != stamp
        or stored[0][0] != stamp
        or sym in watch.jobs
    ):
        return
    end = bars[-1].t + 300
    offset = stamp * 300 - end
    if offset % 900 or abs(offset) > 50400 or not -5 <= time.time() - end < 300:
        return
    for m in stored[1]:
        k = m.get("playbook")
        if m.get("model") == f"jarvis{k}" and m.get("tf") in FRAMES.get(k, ()):
            yield m, offset


def complete(m):
    k = m["model"]
    if k in ranked.LABELS and (m.get("stage")!="READY" or m.get("tf")!=5 or m.get("checks")!=ranked.CHECKS):
        return False
    if k in RETIRED:
        return False
    if k == "liquidity4h" and (m.get("stage") != "READY" or tuple(m.get("checks", ())) != liquidity4h.RULES):
        return False
    if k == mtf_zone_retest.MODEL and (m.get("stage") != "READY" or m.get("tf") != 5
            or tuple(m.get("checks", ())) != mtf_zone_retest.RULES):
        return False
    if k == "sniper" and (
        tuple(m.get("checks") or ()) != SNIPER_RULES
        or not (m.get("alignment") or {}).get("aligned")
    ):
        return False
    n = TOTAL.get(k, 5)
    return (
        m.get("stage") == "READY"
        or (k in COURSE and m.get("stage") == "REVIEW" and m.get("reason") == SPREAD_REVIEW)
        # Sniper alignment and all eight rules were independently verified above.
        or (k == "sniper" and m.get("stage") == "REVIEW"
            and m.get("reason") == "Check 1m alignment and minimum 1.8R."
            and finite(m.get("rr")) and 0 < m["rr"] < 1.8)
        or (
            k == "flip"
            and m.get("stage") == "REVIEW"
            and m.get("reason", "").startswith("Flip + Sweep proxy complete;")
        )
    ) and (
        len(m.get("checks") or []) == n
        and len(set(m["checks"])) == n
        and percent(m) == 100
        and m.get("key")
        and finite(m.get("signal_t"))
        and type(m.get("d")) is int
        and m["d"] in (-1, 1)
    )


def candidates(s, profile, *, consumed=None):
    consumed = s.consumed if consumed is None else consumed
    for sym, row in sorted(s.st["symbols"].items()):
        if not broker.fresh_row(row):
            continue
        models = [
            m
            for m in (row.get("summary") or {}).get("models", [])
            if m["model"] in COURSE
        ]
        for m, offset in current_cards(s, sym, row):
            if (
                complete(m)
                and m.get("time") == m["signal_t"]
                and 0 <= time.time() - m["time"] <= broker.signal_seconds(s.g)
            ):
                models.append(
                    dict(m, key=f"{m['tf']}:{m['time']}", signal_t=m["time"] + offset)
                )
        for m in models:
            if not complete(m) or not s.watch.automatic(m["model"]):
                continue
            key = strategy.candidate_key(profile, sym, m)
            marker = strategy.setup_key(s.who, sym, m["model"], m["key"], m["d"])
            if not {marker, key, "early:" + marker} & consumed:
                yield sym, key, row, m


def prepare(s, profile, sym, key, tag, num, prior=None, *, consumed=None):
    g = s.g
    g.demo_only()
    state = s.st
    a, _, _ = broker.guard(
        g,
        state,
        s.who,
        g.tid,
        state["connection"]["source_id"],
        trading=True,
        flat=True,
    )
    matches = [
        (row, m)
        for name, id_, row, m in candidates(s, profile, consumed=consumed)
        if name == sym and id_ == key
    ]
    require(len(matches) == 1, "Completed setup changed or expired")
    row, m = matches[0]
    return build_ticket(s, a, sym, key, m, tag, num, prior)


def build_ticket(s, a, sym, key, m, tag, num, prior=None, manual=False):
    from strategy_names import entry_condition
    g, state = s.g, s.st
    require(m["model"] not in RETIRED, "Retired strategy")
    row = state["symbols"][sym]
    d = m["d"]
    q = row["quote"]
    require(q.get("review_required") is False, "Asset adaptation requires review")
    bid, ask, raw = broker.live_quote(g, state, sym)
    require(0 <= raw - m["signal_t"] <= broker.signal_seconds(g), "Signal is no longer fresh")
    meta, fill = broker.contract(g, sym, d)
    tick = meta.trade_tick_size
    volume = meta.volume_min
    price = ask if d == 1 else bid
    require(
        all(broker.num(m.get(k), True) for k in ("sl", "entry")),
        "Missing structural SL or entry",
    )
    dist = d * (m["entry"] - m["sl"])
    require(dist > 0, "Invalid stop direction")
    sl = broker.round_tick(m["sl"], tick, d == -1)
    if manual:
        for level in (m["sl"], m["tp"]):
            require(
                abs(level / tick - round(level / tick)) < 1e-7,
                f"Use price increments of {tick:g}",
            )
        sl = m["sl"]
    if not manual and m["model"] == "liquidity4h":
        require(m.get("tf")==15, "Invalid H4 signal period")
        unit = liquidity4h.price_unit(sym, q, tick)
        require(unit is not None and unit == liquidity4h.price_unit(sym, q), "H4 contract precision unavailable or changed")
        require(liquidity4h.cost_ok(ask-bid, unit, d*(price-sl)), "H4 spread plus cost buffer exceeds 15% of stop")
    if manual and m["model"] == mtf_zone_retest.MODEL:
        tp = broker.four_r_target(price, sl, d, tick)
    else:
        require(
            broker.num(m.get("tp"), True) and d * (m["tp"] - m["entry"]) > 0,
            "Missing or invalid final target",
        )
        tp = m["tp"] if manual else broker.demo_target(price, sl, d, tick, m["tp"])
    cap = q.get("stop_cap_pct")
    require(broker.num(cap, True), "Asset stop-distance cap unavailable")
    stop_pct = d * (price - sl) / price * 100
    require(stop_pct > 0, "Structural SL is on the wrong side of the executable price")
    ref = prior["reference"] if prior else (m["entry"] if manual else price)
    measures = broker.measure(
        g, a, meta, sym, d, bid, ask, sl, tp, volume, ref, dist, dynamic=False,
        minimum_rr=(broker.MIN_RR if manual and s.cfg.mode != "DEMO"
                    and m["model"] != mtf_zone_retest.MODEL else broker.DEMO_AUTO_MIN_RR),
    )
    plan = dict(
        symbol=sym,
        model=m["model"],
        name=m["name"],
        d=d,
        signal_id=key,
        signal_key=m["key"],
        signal_t=m["signal_t"],
        entry_kind="attention-manual" if manual else "demo-complete",
        completion=percent(m),
        tf=m.get("tf"),
        signal_utc=m.get("time"),
        tp1=m.get("tp1"),
        original_entry=m["entry"],
        original_sl=m["sl"],
        original_tp=m.get("tp"),
        original_stop_distance=dist,
        reference=ref,
        sl=sl,
        tp=tp,
        tick_size=tick,
        volume=volume,
        fill_policy=fill,
        execution_mode=meta.trade_exemode,
        raw_quote_time=raw,
        checks=m["checks"],
        **measures,
        **shadow.context_details(row, m),
    )
    if not manual and m["model"] == "liquidity4h":
        plan["sweep_cost_unit"] = unit
    condition = entry_condition(m)
    if condition:
        plan["entry_condition"] = condition
    if prior:
        if manual:
            require(prior["tp"] == tp, "Manual TP changed")
        for field in (
            "signal_id",
            "original_entry",
            "sl",
            "original_tp",
            "original_sl",
            "d",
            "tp1",
            "tick_size",
            "fill_policy",
            "execution_mode",
            "checks",
        ):
            require(plan[field] == prior[field], "Signal or contract changed")
    req = dict(
        action=g.TRADE_ACTION_DEAL,
        symbol=sym,
        volume=volume,
        type=g.ORDER_TYPE_BUY if d == 1 else g.ORDER_TYPE_SELL,
        sl=sl,
        tp=tp,
        deviation=int(0.05 * dist / meta.point),
        magic=num,
        comment=tag,
        type_time=g.ORDER_TIME_GTC,
        type_filling=fill,
    )
    if meta.trade_exemode != 2:
        req["price"] = price
    g.final_identity()
    g.check_order(req)
    g.final_identity()
    return plan, req


def attention_identity(symbol, card):
    return (
        symbol,
        card["model"],
        card.get("key"),
        card.get("tf"),
        card["d"],
        card["stage"],
        tuple(card.get("checks") or []),
        card.get("signal_t"),
    )


def attention_cards(session, state):
    """Only native scanner output can supply a symbol, direction or setup."""
    for symbol, row in state["symbols"].items():
        if not broker.fresh_row(row):
            continue
        for card in session.watch.presentation(symbol, row):
            model = card.get("baseModel", card["model"])
            if (
                model not in LABELS
                or not card.get("key")
                or card.get("d") not in (-1, 1)
                or card.get("stage")
                not in {"READY", "REVIEW", "FORMING", "CONTEXT", "WATCH"}
                or len(set(card.get("checks") or [])) * 5 < TOTAL.get(model, 5) * 3
            ):
                continue
            if card.get("playbook"):
                if not any(
                    m["model"] == model
                    and m["tf"] == card["tf"]
                    and m["d"] == card["d"]
                    and m["key"] == card["key"]
                    for m, _ in current_cards(session, symbol, row)
                ):
                    continue
            if card["stage"] == "READY" or (
                session.cfg.mode == "REAL" and card["stage"] == "REVIEW"
                and percent(card) == 100
            ):
                now = time.time() if card.get("playbook") else row["quote"]["raw_time"]
                if (
                    not finite(card.get("signal_t"))
                    or not 0 <= now - card["signal_t"] <= broker.signal_seconds(session.g)
                ):
                    continue
            yield symbol, card


def suggested_levels(meta, quote, card, *, real=False):
    """Preview only. Never change strategy signals or substitute levels at submission."""
    d = card["d"]
    bid, ask = quote["bid"], quote["ask"]
    price, close = (ask, bid) if d == 1 else (bid, ask)
    tick = meta.trade_tick_size
    gap = max(meta.trade_stops_level, meta.trade_freeze_level) * meta.point

    def positive(value):
        return finite(value) and value > 0

    for source, levels in (
        ("Strategy", card),
        ("Provisional", card.get("early") or {}),
    ):
        if not isinstance(levels, dict) or not positive(levels.get("sl")):
            continue
        sl = broker.round_tick(levels["sl"], tick, d == -1)
        risk = d * (price - sl)
        if d * (close - sl) < max(gap, tick) - 1e-10 or risk < 2 * (ask - bid) - 1e-10:
            if real:
                raise Blocked("Structural SL too close for this spread or broker distance. Wait or enter your own levels.")
            continue
        return dict(sl=sl, tp=broker.four_r_target(price, sl, d, tick), basis=source + " SL / 4R target")
    if real:
        zone = card.get("zone") or {}
        edge = zone.get("lo" if d == 1 else "hi") if isinstance(zone, dict) else None
        if positive(edge) and d * (close - edge) >= 0:
            buffer = max(ask - bid, tick)
            sl = broker.round_tick(edge - d * buffer, tick, d == -1)
            if d * (close - sl) >= max(gap, tick) and d * (price - sl) >= 2 * (ask - bid) - 1e-10:
                return dict(sl=sl, tp=broker.four_r_target(price, sl, d, tick),
                            basis="Model zone plus spread buffer / 4R target")
    _, sl, tp, _ = broker.levels(meta, bid, ask, d)
    require(positive(sl) and positive(tp), "No positive automatic levels available")
    if real:
        return dict(sl=sl, tp=broker.four_r_target(price, sl, d, tick),
                    basis="No structural level yet. Spread and broker distance / 4R target")
    return dict(sl=sl, tp=broker.four_r_target(price, sl, d, tick), basis="Spread and broker distance / 4R target")


def issue_attention(session, state):
    now = time.monotonic()
    session.manual_offers = {
        k: v for k, v in session.manual_offers.items() if v["expires"] > now
    }
    session.manual_cards = {}
    if (
        session.cfg.mode not in ("DEMO", "REAL")
        or session.cfg.reason()
        or session.who != session.cfg.expected
        or (session.cfg.mode == "DEMO" and session.g.armed_until <= now)
        or session.cfg.stop.exists()
        or not session.g.ready
        or session.g.revoked
        or session.pending
    ):
        return
    for sym, card in attention_cards(session, state):
        anchor = f"{card['tf']}:{card['key']}" if card.get("playbook") else card["key"]
        marker = strategy.setup_key(
            session.who, sym, card.get("baseModel", card["model"]), anchor, card["d"]
        )
        if marker in session.consumed or "early:" + marker in session.consumed:
            continue
        token = secrets.token_hex(16)
        quote = state["symbols"][sym]["quote"]
        price = quote["ask" if card["d"] == 1 else "bid"]
        try:
            meta, _ = broker.contract(session.g, sym, card["d"])
            levels = suggested_levels(meta, quote, card, real=session.cfg.mode == "REAL")
            if session.cfg.mode == "REAL":
                action = session.g.ORDER_TYPE_BUY if card["d"] == 1 else session.g.ORDER_TYPE_SELL
                margin = session.mt.order_calc_margin(action, sym, meta.volume_min, price)
                loss = session.mt.order_calc_profit(action, sym, meta.volume_min, price, levels["sl"])
                if finite(margin) and margin > 0 and finite(loss) and loss < 0:
                    levels["estimate"] = (f"{meta.volume_min:g} lot | Est. loss at SL ${-loss:.2f} | "
                                          f"Margin ${margin:.2f} | Spread {quote['ask']-quote['bid']:.6g}")
        except (Blocked, ArithmeticError, ValueError) as exc:
            levels = dict(basis="Auto levels unavailable - " + str(exc))
        session.manual_offers[token] = dict(
            identity=attention_identity(sym, card),
            signal_id="early:" + marker,
            mode=session.cfg.mode,
            price=price,
            expires=now + 12,
            source=state["connection"]["source_id"],
        )
        session.manual_cards.setdefault(sym, {})[card["model"]] = dict(
            id=token, price=price, setup=card["key"], side=card["d"], **levels
        )


def manual_ticket(session, cmd, tag, num):
    offer = cmd["offer"]
    state = session.st
    require(offer["mode"] == session.cfg.mode, "Mode changed")
    session.g.verify()
    broker.shadow_idle(session.db.home)
    require(
        time.monotonic() < offer["expires"]
        and offer["source"] == state["connection"]["source_id"],
        "Manual ticket expired or source changed",
    )
    matches = [
        (sym, m)
        for sym, m in attention_cards(session, state)
        if attention_identity(sym, m) == offer["identity"]
    ]
    require(len(matches) == 1, "Setup changed. Check the latest card.")
    sym, card = matches[0]
    model = card.get("baseModel", card["model"])
    anchor = f"{card['tf']}:{card['key']}" if card.get("playbook") else card["key"]
    marker = strategy.setup_key(session.who, sym, model, anchor, card["d"])
    require(
        marker not in session.consumed, "This setup already has an execution receipt"
    )
    require(
        all(finite(cmd.get(k)) and cmd[k] > 0 for k in ("sl", "tp")),
        "Enter valid SL and TP prices",
    )
    account, _, _ = broker.guard(
        session.g,
        state,
        session.who,
        session.g.tid,
        offer["source"],
        trading=True,
        flat=True,
    )
    m = dict(
        card,
        model=model,
        key=anchor,
        entry=offer["price"],
        # JSON.stringify drops .00. MT5 requires double prices even for whole levels.
        sl=float(cmd["sl"]),
        tp=float(cmd["tp"]),
        tp1=None,
        signal_t=state["symbols"][sym]["quote"]["raw_time"],
    )
    key = "early:" + marker
    require(offer["signal_id"] == key, "Setup changed")
    p, q = build_ticket(session, account, sym, key, m, tag, num, manual=True)
    require(time.monotonic() < offer["expires"], "Manual ticket expired")
    return p, q
