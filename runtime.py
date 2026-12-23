"""Per-account state machine. Only the scanner worker may run a cycle."""

import copy, time, secrets, math
from datetime import datetime
from safety import (
    Gateway,
    donchian_levels, STEP_KINDS,
    FinalQuoteBlocked, RefreshDemoQuote,
    Blocked,
    require,
    IST,
    magic,
    terminal_identity,
    identity,
    broker,
    aurora_running,
)
from ledger import Ledger
from external_journal import ManualHistory
from signals import Watch, percent
from strategy_names import strategy_name
import demo_signals
import aurora_shadow as shadow, aurora_auto_demo as auto, aurora_strategy_execution as strategy
import aurora_early_execution as early, early_desk
from institutional_engine import NAMES
from institutional_management import advance
from strategy_alignment import alignment


def profile(who, test=False):
    c = dict(
        demo_login=who[0],
        demo_server=who[1],
        virtual_capital_usd=100,
        risk_percent=0.5,
        max_positions=1,
        daily_loss_limit=3,
        cost_reserve_usd=0.05,
        poll_seconds=3,
    )
    if test:
        c.update(run_profile=shadow.TEST_PROFILE, risk_percent=10.0)
    return c


def context(row):
    s = row.get("summary") or {}
    return dict(
        quote=row.get("quote"),
        session=row.get("session"),
        frames=s.get("frames"),
        context=s.get("context"),
        models=s.get("models"),
        feed=row.get("feed_state"),
    )


def signal_context(row, model):
    """Keep actionable signals intact. Idle states only need their own model."""
    snapshot = context(row)
    if model.get("stage") in ("WAIT", "EXPIRED"):
        snapshot["models"] = [model]
        market = snapshot.get("context") or {}
        snapshot["context"] = {k: market[k] for k in
                               ("version", "asof", "headline", "summary", "warnings")
                               if k in market}
        snapshot["compact"] = True
    return snapshot


def positions(mt):
    ps = mt.positions_get()
    os = mt.orders_get()
    require(ps is not None and os is not None, "Exposure unavailable")
    return [
        {
            k: getattr(x, k, None)
            for k in (
                "ticket",
                "identifier",
                "symbol",
                "volume",
                "price_open",
                "price_current",
                "sl",
                "tp",
                "profit",
                "type",
                "magic",
                "reason",
            )
        }
        for x in ps
    ], len(os)


def manual_protection(g, record, live, snapshot):
    """Recheck external edits on a previously identified Jarvis fill.
    Change only the temporary reconciliation copy. Never modify the entry receipt or MT5.
    """
    plan = record["plan"]
    if not (
        (broker.bound_demo(g) or broker.configured_real(g))
        and not record.get("pending_action")
        and auto.confirmed_response(record)
        and record.get("ticket")
        and record.get("identifier")
        and record.get("entry_tickets")
    ):
        return None
    expected = record.get("manual_levels", snapshot["plan"])
    snapshot["plan"].update(sl=expected["sl"], tp=expected["tp"])
    if "manual_levels" in record:
        snapshot["verified_sl"] = expected["sl"]
    pos = next((x for x in live if x["ticket"] == record["ticket"]), None)
    if (
        not pos
        or pos.get("identifier") != record["identifier"]
        or pos["symbol"] != plan["symbol"]
        or pos["magic"] != record["magic"]
    ):
        return None
    sl, tp = pos["sl"], pos["tp"]
    d = plan["d"]
    tick = plan["tick_size"]
    if not broker.num(sl, True) or not broker.num(tp):
        return None
    if abs(sl - expected["sl"]) <= tick / 2 and abs(tp - expected["tp"]) <= tick / 2:
        return None
    dynamic = tp == 0 and not record.get("target_verified") and broker.dynamic_exit(g, plan)
    mark = pos.get("price_current")
    if not (
        pos["type"] == (0 if d == 1 else 1)
        and pos["volume"] == plan["volume"]
        and all(abs(v / tick - round(v / tick)) < 1e-7 for v in (sl, tp))
        and broker.num(mark, True)
        and d * (mark - sl) > 0
        and (dynamic or (tp > 0 and d * (tp - mark) > 0 and d * (tp - pos["price_open"]) > 0))
    ):
        return None
    snapshot["plan"].update(sl=sl, tp=tp)
    snapshot["verified_sl"] = sl
    return dict(sl=sl, tp=tp)


class Session:
    def __init__(self, mt, cfg, who, alerts, legacy=aurora_running):
        self.who = who
        self.cfg = cfg
        self.mt = mt
        self.g = Gateway(mt, cfg, who, terminal_identity(mt.terminal_info()), legacy)
        self.db = Ledger(cfg, who, alerts)
        self.watch = Watch(self.db)
        self.manual_history = ManualHistory()
        self.series = {}
        self.rec = self.db.records()
        self.consumed = set()
        self.seen = {}
        self.status = "Reconciling"
        self.folder = self.db.home / "strategy_execution"
        self.folder.mkdir(exist_ok=True)
        self.desk = None
        self.arm = False
        self.login_pending = False
        self.st = None
        self.live = []
        self.pending = 0
        self.cycle = 0
        self.shadow = None
        self.preview = []
        self.advice = []
        self.reconcile_issue = ""
        self.uncertain = False
        self.retry_snapshot = None
        self.stats = {}
        self.request = None
        self.ticket = None
        self.manual_offers = {}
        self.manual_cards = {}
        self.manual_queue = []
        self.manual_result = None
        for k, v in self.rec.items():
            if tuple(v["account"]) != who or k != v["plan"]["signal_id"]:
                raise Blocked("Receipt identity mismatch")
            self.consumed.add(k)
            strategy.remember_setup(self.consumed, who, v["plan"])
            if v.get("send_state") == "FINAL_QUOTE_NOT_SENT":
                self.watch.record_execution(v["plan"]["symbol"], v["plan"], "Blocked", v["reason"])

    def disarm(self, why):
        self.manual_offers.clear()
        self.manual_cards.clear()
        self.manual_queue.clear()
        self.arm = False
        self.request = None
        self.ticket = None
        self.g.armed_until = 0
        self.g.ready = False
        if self.desk:
            self.desk.cancel_queued(why)
            self.desk.publish(why)
        self.status = why

    def check_source(self):
        if self.st:
            c = self.st["connection"]
            require(
                c.get("verified")
                and c.get("connected")
                and (
                    c["login"],
                    c["server"],
                    {"demo": 0, "real": 2}.get(c["account_type"]),
                )
                == self.who,
                "Scanner identity mismatch",
            )
        a = self.mt.account_info()
        t = self.mt.terminal_info()
        require(
            a
            and t
            and t.connected
            and identity(a) == self.who
            and terminal_identity(t) == self.g.tid,
            "Account changed or disconnected",
        )

    def trace(self, kind, reason, rec, more=None, notify=False, pnl=None):
        plan = rec["plan"]
        sym = plan["symbol"]
        row = self.st["symbols"].get(sym, {})
        ctx = context(row)
        ctx.update(plan=plan, details=more)
        if kind in ("fill", "closed") and plan.get("entry_condition"):
            reason += " / " + plan["entry_condition"]
        if kind == "closed":
            ctx["session"] = rec.get("session", "")
        self.db.event(kind, reason, sym, plan["model"], ctx, pnl, notify)

    def capture(self):
        for sym, row in self.st["symbols"].items():
            for m in (row.get("summary") or {}).get("models", []):
                # A deferred calculation is not a signal transition. Do not reset
                # the previous model fingerprint and re-log it on the next poll.
                if (m.get("stage") == "WAIT" and
                        m.get("reason") == "Institutional closed-bar refresh queued; no stale order"):
                    continue
                mark = (
                    m.get("key"),
                    m["stage"],
                    m.get("signal_t"),
                    tuple(m.get("checks", [])),
                    m.get("reason"),
                    row.get("live"),
                    m.get("d"),
                )
                k = sym, m["model"]
                if self.seen.get(k) == mark:
                    continue
                self.db.event(
                    "signal", m["stage"] + " • " + m["reason"], sym, k[1], signal_context(row, m)
                )
                self.seen[k] = mark

    def manual_only_position(self, r, res):
        """Isolate a known user-edited ticket without lending it management authority."""
        if (not (broker.bound_demo(self.g) or broker.configured_real(self.g))
                or not r.get("entry_tickets") or not auto.confirmed_response(r)
                or r.get("pending_action") or len(res["positions"]) != 1
                or res["status"] not in ("OPEN_PROTECTED", "OPEN_PROTECTION_OR_RISK_UNVERIFIED")):
            return False
        pos, plan = res["positions"][0], r["plan"]
        side = 0 if plan["d"] == 1 else 1
        deals = res["deals"]
        entries = [x for x in deals if x["entry"] == 0]
        exits = [x for x in deals if x["entry"] != 0]
        if (pos["ticket"] != r.get("ticket") or pos["identifier"] != r.get("identifier")
                or pos["type"] != side or not 0 < pos["volume"] <= plan["volume"]
                or sorted(x["ticket"] for x in entries) != sorted(r["entry_tickets"])
                or any(x["position_id"] != pos["identifier"] or not broker.num(x["volume"], True)
                       for x in deals)
                or any(x["type"] != side for x in entries)
                or any(x["entry"] != 1 or x["type"] != 1-side or x["reason"] not in (0,1,2)
                       for x in exits)
                or abs(sum(x["volume"] for x in entries) - plan["volume"]) > 1e-9
                or abs(plan["volume"] - sum(x["volume"] for x in exits) - pos["volume"]) > 1e-9):
            return False
        sl, tp, mark = pos["sl"], pos["tp"], pos["price_current"]
        if not (broker.num(mark, True) and broker.num(sl) and broker.num(tp) and sl >= 0 and tp >= 0):
            return False
        return bool(exits or not sl or (not tp and not pos["sl_tp_verified"])
                    or (tp and plan["d"]*(tp-mark)>0 and plan["d"]*(tp-pos["price_open"])<=0))

    def verify_settling_exit(self, snapshot, initial):
        # Wait read-only with the write gate closed. Never re-arm a stopped session.
        ticket = initial.get("settling_exit")
        for delay in (0.2, 0.4, 0.8, 1.2):
            time.sleep(delay)
            if self.cfg.stop.exists():
                break
            self.check_source()
            fresh = broker.reconcile(self.g, snapshot, self.who, self.g.tid)
            if fresh["broker_orders_total"]:
                if not ticket or fresh.get("settling_exit") != ticket:
                    break
                continue
            if fresh["positions"] or fresh["status"] != "CLOSED_VERIFIED":
                continue
            entries = [x["ticket"] for x in fresh["deals"] if x["entry"] == 0]
            exits = [x for x in fresh["deals"] if x["entry"] != 0]
            if (fresh["position_ids"] == [snapshot["identifier"]]
                    and sorted(entries) == sorted(snapshot["entry_tickets"])
                    and abs(fresh["filled_volume"] - snapshot["plan"]["volume"]) < 1e-9
                    and exits and all(x["entry"] == 1 and x["order"]
                                      and x["position_id"] == snapshot["identifier"]
                                      for x in exits)
                    and (not ticket or exits[-1]["order"] == ticket)
                    and all(x["reason"] in (0, 1, 2) for x in exits if x["order"] != (ticket or exits[-1]["order"]))
                    and (ticket or exits[-1]["reason"] in (0, 1, 2, 4, 5))):
                fresh["settled_exit_order"] = exits[-1]["order"]
                return fresh
            break
        return initial

    def reconcile(self):
        g = self.g
        g.ready = False
        self.watch.open_fills = {}
        g.owned = {}
        g.isolated = {}
        g.margins = {}
        self.advice = []
        self.reconcile_issue = ""
        self.uncertain = False
        settled_exit = False
        open_records = []
        for key, r in self.rec.items():
            p = r["plan"]
            if r.get("send_state") == "FINAL_QUOTE_NOT_SENT":
                continue
            if r.get("closed"):
                self.add_margin(r)
                continue
            require(
                tuple(r["terminal_id"]) == g.tid, "Receipt belongs to another terminal"
            )
            if r.get("pending_action"):
                act = r["pending_action"]
                observed = next(
                    (
                        x
                        for x in self.live
                        if x["ticket"] == r.get("ticket") and x["magic"] == r["magic"]
                    ),
                    None,
                )
                if act.get("verified_after_send") and act["kind"] in ("trail", "steps"):
                    # MT5 already showed the requested levels before a later manual edit.
                    # Record the proven update first, then verify the current levels below.
                    observed = act["verified_after_send"]
                if (
                    act["kind"] in ("trail", "steps")
                    and observed and observed["identifier"] == r.get("identifier")
                    and observed["symbol"] == p["symbol"]
                    and (abs(observed["sl"] - act["req"]["sl"]) < p["tick_size"]/2
                         or (act["kind"] == "steps" and observed["volume"] == p["volume"]
                             and observed["type"] == (0 if p["d"] == 1 else 1)
                             and broker.num(observed["sl"], True)
                             and p["d"]*(observed["sl"]-act["req"]["sl"]) > 0
                             and p["d"]*(observed["price_current"]-observed["sl"]) > 0))
                    and abs(observed["tp"] - act["req"]["tp"]) < p["tick_size"]/2
                ):
                    if act["kind"] == "steps":
                        r["manual_levels"] = dict(sl=observed["sl"], tp=observed["tp"])
                        r["target_verified"] = True
                        self.trace("protection verified", f"Step trail #{r['ticket']} SL {observed['sl']} TP {observed['tp']}", r, act, True)
                    r["verified_sl"] = observed["sl"]
                    if "manual_levels" in r:
                        r["manual_levels"]["sl"] = observed["sl"]
                    r.pop("pending_action")
                    r.pop("attempting_management", None)
                elif observed:
                    self.uncertain = True
            snapshot = copy.deepcopy(r)
            snapshot["plan"]["sl"] = r.get("verified_sl", p["sl"])
            if r.get("manual_levels") and not r.get("pending_action"):
                snapshot["plan"].update(r["manual_levels"])
                snapshot["verified_sl"] = r["manual_levels"]["sl"]
            changed = None

            def check_position(current):
                nonlocal changed
                if not r.get("ticket"):
                    return
                previous = next((item for item in self.live if item["ticket"] == r["ticket"]), None)
                if (not previous or current.ticket != r["ticket"]
                        or current.identifier != r.get("identifier") or current.magic != r["magic"]
                        or current.symbol != p["symbol"] or current.type != (0 if p["d"] == 1 else 1)
                        or any(previous[k] != getattr(current, k) for k in
                               ("identifier", "magic", "symbol", "type", "price_open"))):
                    self.uncertain = True
                    raise Blocked(f"{p['symbol']} / Position ownership or size changed")
                # Never compare one poll's SL/TP with a newer broker snapshot.
                if previous["volume"] != current.volume:
                    if not 0 < current.volume < previous["volume"] <= p["volume"]:
                        self.uncertain = True
                        raise Blocked(f"{p['symbol']} / Position size changed")
                    previous["volume"] = current.volume
                previous.update(sl=current.sl, tp=current.tp, price_current=current.price_current)
                changed = manual_protection(g, r, [previous], snapshot)

            res = broker.reconcile(g, snapshot, self.who, g.tid, on_position=check_position)
            # A manual close can remove the position before history catches up.
            delayed_history = (
                (broker.bound_demo(g) or broker.configured_real(g))
                and r.get("ticket") and r.get("identifier") and r.get("entry_tickets")
                and not r.get("pending_action") and not res["positions"]
                and not res["broker_orders_total"] and res["status"] in (
                    "CLOSED_OR_CHANGED_HISTORY_UNVERIFIED", "UNCONFIRMED_NO_MATCHING_FILL")
            )
            if res.get("settling_exit") or delayed_history:
                res = self.verify_settling_exit(snapshot, res)
                settled_exit |= res["status"] == "CLOSED_VERIFIED"
            if self.manual_only_position(r, res):
                pos = res["positions"][0]
                res["status"] = "OPEN_MANUAL_ONLY"
                g.isolated[r["ticket"]] = (r["identifier"], r["magic"], p["symbol"], pos["type"], pos["volume"])
                if not r.get("manual_isolated"):
                    self.trace("manual management", f"#{r['ticket']} manual only. Check SL/TP and remaining size in MT5.", r, pos, True)
                r["manual_isolated"] = True
            elif (res["status"] == "OPEN_PROTECTED" and r.get("ticket")
                  and res["positions"][0]["volume"] != p["volume"]):
                res["status"] = "UNVERIFIED_VOLUME_CHANGE"
            elif changed and res["status"] == "OPEN_PROTECTED":
                observed = res["positions"][0]
                entries_now = [x for x in res["deals"] if x["entry"] == 0]
                if (
                    observed["ticket"] == r["ticket"]
                    and observed["identifier"] == r["identifier"]
                    and observed["volume"] == p["volume"]
                    and all(observed[k] == v for k, v in changed.items())
                    and sorted(x["ticket"] for x in entries_now)
                    == sorted(r["entry_tickets"])
                    and all(x["position_id"] == r["identifier"] for x in entries_now)
                ):
                    previous = r.get("manual_levels", dict(sl=r.get("verified_sl", p["sl"]), tp=p["tp"]))
                    r["manual_levels"] = changed
                    if changed["tp"] > 0:
                        r["target_verified"] = True
                    r["verified_sl"] = changed["sl"]
                    self.trace(
                        "protection verified",
                        "Manual SL/TP change verified in MT5",
                        r,
                        dict(changed, previous=previous, ticket=r["ticket"],
                             estimated_risk=observed["estimated_fill_risk_usd"]),
                        True,
                    )
                else:
                    res["status"] = "MANUAL_POSITION_CHANGED_DURING_CHECK"
            res["entry_order_protection"] = strategy.protection_history(g, r)
            r["reconciliation"] = res
            entries = [x for x in res["deals"] if x["entry"] == 0]
            if entries and "margin_used" not in r:
                amount = self.mt.order_calc_margin(
                    0 if p["d"] == 1 else 1,
                    p["symbol"],
                    sum(x["volume"] for x in entries),
                    sum(x["volume"] * x["price"] for x in entries)
                    / sum(x["volume"] for x in entries),
                )
                require(
                    amount and math.isfinite(amount) and amount > 0,
                    "Entry margin unavailable",
                )
                r["calculated_margin"] = amount
                if self.who[2] == 2:
                    delta = r.get("margin_delta")
                    if not delta:
                        r["margin_unconfirmed"] = True
                        self.trace(
                            "risk alert",
                            "Broker margin change unavailable. Showing calculated margin.",
                            r,
                            notify=True,
                        )
                    else:
                        amount = delta
                r.update(
                    margin_used=amount,
                    margin_day=r["attempt_day"],
                    entry_tickets=[x["ticket"] for x in entries],
                )
                self.trace(
                    "fill",
                    (
                        f"MT5 FILLED / {'BUY' if p['d'] == 1 else 'SELL'} "
                        f"{sum(x['volume'] for x in entries):g} @ "
                        f"{sum(x['volume'] * x['price'] for x in entries) / sum(x['volume'] for x in entries):.10g}"
                        f" / Position {entries[0]['position_id']} / {strategy_name(p['model'], p.get('name'))}"
                    ),
                    r,
                    dict(margin=amount, deals=entries),
                    True,
                )
            self.add_margin(r)
            if res["status"] == "OPEN_MANUAL_ONLY":
                pass
            elif res["status"] == "CLOSED_VERIFIED":
                r["closed"] = True
                r["close_observed_day_ist"] = shadow.day(time.time())
                self.trace(
                    "closed",
                    "Broker close verified",
                    r,
                    res,
                    True,
                    res["recorded_net_pnl_usd"],
                )
            elif (
                res["status"] == "OPEN_PROTECTED"
                and len(res["positions"]) == 1
                and entries
            ):
                pos = res["positions"][0]
                if not auto.confirmed_response(r):
                    self.uncertain = True
                require(
                    pos["ticket"] == r.get("ticket", pos["ticket"])
                    and pos["identifier"] == r.get("identifier", pos["identifier"]),
                    "Position identifier changed",
                )
                require(
                    any(
                        x["ticket"] == pos["ticket"] and x["magic"] == r["magic"]
                        for x in self.live
                    ),
                    "Ownership unverified",
                )
                r.update(ticket=pos["ticket"], identifier=pos["identifier"])
                r.pop("manual_isolated", None)
                g.owned[pos["ticket"]] = r["magic"]
                open_records.append((r, pos, max(x["time"] for x in entries)))
            else:
                self.uncertain = True
                self.reconcile_issue = (
                    p["symbol"]
                    + " / "
                    + (
                        "Verify SL, TP and position risk in MT5"
                        if res["status"] == "OPEN_PROTECTION_OR_RISK_UNVERIFIED"
                        else res["status"]
                    )
                )
                self.db.event(
                    "uncertain",
                    res["status"],
                    p["symbol"],
                    p["model"],
                    res,
                    notify=True,
                    dedup=True,
                )
            self.db.save(key, r)
        self.check_source()
        self.watch.set_open_fills(open_records)
        if settled_exit and not self.uncertain:
            # The exposure snapshot predates the close. Resume only after a full fresh poll.
            self.live, self.pending = positions(self.mt)
            return None
        g.ready = not self.uncertain
        for r, pos, start in open_records:
            self.manage(r, pos, start)
        return open_records

    def add_margin(self, r):
        if "margin_used" in r:
            day = r["margin_day"]
            self.g.margins[day] = self.g.margins.get(day, 0) + r["margin_used"]

    def manage(self, r, pos, start):
        p = r["plan"]
        if self.who[2] != 0 or p.get("entry_kind") == "attention-manual":
            return
        if p["model"] == "jarvis4":
            row = self.st["symbols"].get(p["symbol"], {})
            if not broker.fresh_row(row) or self.uncertain or r.get("pending_action"):
                return
            for card, _ in demo_signals.current_cards(self, p["symbol"], row):
                last = card.get("last_trade") or {}
                if (card["model"], card["tf"], card["d"], last.get("time")) != (
                    p["model"],
                    p["tf"],
                    p["d"],
                    p["signal_utc"],
                ):
                    continue
                why = last.get("exit")
                trail = last.get("trail")
                if why:
                    action = "exit"
                    enabled = self.cfg.hard
                elif last.get("stage") and trail and p["d"] * (trail - pos["sl"]) > 0:
                    action = "trail"
                    enabled = self.cfg.trail
                else:
                    return
                adv = dict(
                    trailingSL=trail,
                    hard_exit=why,
                    trailStage=last.get("stage"),
                    name=card.get("name") or p.get("name") or p["model"],
                    ticket=pos["ticket"], broker_sl=pos["sl"], broker_tp=pos["tp"],
                    simulated=True, modelExitAt=last.get("exitTime"),
                    status="Model advice only" if not enabled else "Management enabled · verify outcome in journal",
                    symbol=p["symbol"],
                )
                self.advice.append(adv)
                self.db.event(
                    "advisory",
                    why or f"Tighter SL {trail}",
                    p["symbol"],
                    p["model"],
                    adv,
                    notify=True,
                    dedup=True,
                )
                if enabled:
                    self.modify(r, pos, adv, action)
                return
            return
        if p["model"] not in NAMES:
            return
        row = self.st["symbols"].get(p["symbol"], {})
        frames = (row.get("analysis") or {}).get("frames", {})
        if not broker.fresh_row(row) or not frames.get("5m", {}).get("bars"):
            self.db.event(
                "management",
                "Waiting for synchronized M5 bars, protection unchanged",
                p["symbol"],
                p["model"],
                notify=True,
                dedup=True,
            )
            return
        cfg = self.st["scanner"].get("institutional") or {}
        prior = r.get("management")
        adv = advance(
            dict(p, raw_quote_time=max(p["raw_quote_time"], start)),
            pos,
            frames["5m"]["bars"],
            prior,
            frames["1m"]["bars"] if cfg.get("distal_m1") else None,
            cfg.get("pivot_bars", 3),
        )
        self.advice.append(adv)
        r["management"] = adv
        self.db.save(p["signal_id"], r)
        if adv.get("events") != (prior or {}).get("events") and adv.get("events"):
            self.trace("advisory", adv["events"][-1]["message"], r, adv, True)
        if self.uncertain or r.get("pending_action"):
            return
        if adv["hard_exit"]:
            if not self.cfg.hard:
                return
            action = "exit"
        elif (
            self.cfg.trail
            and adv["trailStage"] > 0
            and p["d"] * (adv["trailingSL"] - pos["sl"]) > 0
        ):
            action = "trail"
        else:
            return
        try:
            self.modify(r, pos, adv, action)
        except Blocked as e:
            self.db.event(
                "management blocked",
                str(e),
                p["symbol"],
                p["model"],
                adv,
                notify=True,
                dedup=True,
            )

    def protect_steps(self, records):
        g = self.g
        real = self.cfg.mode == "REAL" and self.who == self.cfg.real and self.who[2] == 2
        demo = self.cfg.mode == "DEMO" and self.who == self.cfg.demo and time.monotonic() < g.armed_until
        if (not (real or demo) or self.cfg.reason() or not g.ready or g.revoked
                or self.uncertain or self.pending or self.cfg.stop.exists()):
            return False
        for r, pos, start in records:
            p = r["plan"]
            if (p.get("entry_kind") not in STEP_KINDS or not r.get("entry_tickets")
                    or (real and p["entry_kind"] != "attention-manual")
                    or g.owned.get(r["ticket"]) != r["magic"]
                    or r.get("pending_action") or r.get("steps_rejected")):
                continue
            try:
                bid, ask, end = broker.live_quote(g, self.st, p["symbol"])
                mark = bid if p["d"] == 1 else ask
                peak = g.observe_steps(r,mark,start,end)
                sl, tp, stage = donchian_levels(r, pos["price_open"], peak, pos["sl"], pos["tp"])
                if max(abs(sl-pos["sl"]), abs(tp-pos["tp"])) < p["tick_size"]/2:
                    continue
                saved = g.armed_until
                try:
                    if real:
                        g.step_ticket = r["ticket"]
                        g.armed_until = time.monotonic()+5
                    self.modify(r, pos, dict(sl=sl, tp=tp, stage=stage), "steps")
                finally:
                    g.step_ticket = None
                    g.armed_until = saved
                self.status = "Checking updated step protection in MT5"
                return True
            except Blocked as e:
                self.db.event("management blocked", str(e), p["symbol"], p["model"],
                              dict(ticket=r["ticket"]), notify=True, dedup=True)
                if r.get("pending_action"):
                    raise
        return False

    def modify(self, r, pos, adv, kind):
        g = self.g
        g.verify(False)
        p = r["plan"]
        sym = p["symbol"]
        d = p["d"]
        q = dict(
            symbol=sym,
            position=pos["ticket"],
            magic=r["magic"],
            comment="Jarvis " + kind,
        )
        if kind == "steps":
            q.update(action=g.TRADE_ACTION_SLTP, sl=adv["sl"], tp=adv["tp"])
        elif kind == "trail":
            target = broker.round_tick(adv["trailingSL"], p["tick_size"], d == -1)
            require(d * (target - pos["sl"]) > 0, "No tighter tick available")
            q.update(action=g.TRADE_ACTION_SLTP, sl=target, tp=pos["tp"])
        else:
            meta, fill = broker.contract(g, sym, -d)
            bid, ask, _ = broker.live_quote(g, self.st, sym)
            q.update(
                action=g.TRADE_ACTION_DEAL,
                type=1 - pos["type"],
                volume=pos["volume"],
                type_filling=fill,
                type_time=g.ORDER_TIME_GTC,
            )
            if meta.trade_exemode != 2:
                q["price"] = bid if d == 1 else ask
        r["pending_action"] = dict(kind=kind, req=q)
        self.db.save(p["signal_id"], r)

        def trace(k, why, details):
            if k == "submitting":
                r["attempting_management"] = True
            self.trace(k, why, r, details, True)

        try:
            result = g.send(q, kind, r, trace)
            if kind in ("steps", "trail") and getattr(result, "retcode", None) == 10009:
                # A success code alone is not sufficient. Retain evidence only if
                # both levels and the full position identity match immediately.
                live = self.mt.positions_get()
                g.final_identity()
                exact = next((x for x in (live or ()) if
                              (x.ticket, x.identifier, x.symbol, x.magic, x.type, x.volume)
                              == (r["ticket"], r["identifier"], sym, r["magic"], pos["type"], pos["volume"])
                              and abs(x.sl-q["sl"]) < p["tick_size"]/2
                              and abs(x.tp-q["tp"]) < p["tick_size"]/2), None)
                if exact is not None:
                    r["pending_action"]["verified_after_send"] = {
                        k: getattr(exact, k) for k in ("ticket", "identifier", "symbol", "magic",
                                                    "type", "volume", "sl", "tp", "price_current")
                    }
                    self.db.save(p["signal_id"], r)
            if kind == "steps" and result is not None and result.retcode in (10014,10016,10017,10018,10029):
                r.pop("pending_action", None)
                r.pop("attempting_management", None)
                self.db.save(p["signal_id"], r)
                raise Blocked(f"Step modification rejected by MT5 ({result.retcode})")
        except Blocked:
            if not r.get("attempting_management"):
                r.pop("pending_action", None)
                self.db.save(p["signal_id"], r)
            raise
        self.uncertain = True
        self.g.ready = False

    def reports(self):
        if self.cfg.mode != "DEMO" or self.who != self.cfg.expected or not self.desk:
            return
        records = []
        technical = None
        for r in sorted(self.rec.values(), key=lambda v: v["attempt_epoch"]):
            item = dict(
                r,
                attempt_ist=r.get("attempt_ist", shadow.stamp(r["attempt_epoch"])),
                institutional_management=r.get("management"),
            )
            if r["plan"]["model"] == "technical":
                technical = item
            else:
                records.append(item)
        demo = self.db.home / "demo_execution"
        demo.mkdir(exist_ok=True)
        broker.output_report(
            demo,
            self.who,
            technical,
            (technical or {}).get("reconciliation"),
            quiet=True,
        )
        strategy.report(self.folder, self.who, records, quiet=True)
        auto.report(
            self.folder,
            self.who,
            records,
            self.desk.session,
            self.status,
            state=self.st,
            early_enabled=True,
            armed=self.g.armed_until > time.monotonic() and not self.cfg.stop.exists(),
            hours=None if self.cfg.auto_demo else 12,
            jarvis_demo=True,
            quiet=True,
        )

    def shadow_report(self, path, c, ledger, rows, status, s):
        broker.atomic(
            path / "SHADOW_STATUS.json",
            {
                "asof_ist": shadow.stamp(time.time()),
                "status": status,
                "halt": ledger["halt"],
                "position": ledger["position"],
                "closed": ledger["closed"][-30:],
                "daily_losses": shadow.daily_losses(ledger, time.time()),
                "decisions": rows,
                "recent_decision_history": ledger["events"][-100:],
                "shadow_version": "4.0.5",
                "context_policy": shadow.CONTEXT_POLICY,
                "execution_policy": shadow.policy(c),
                "run_profile": shadow.profile_info(c),
                "market_feed_diagnostics": shadow.market_diagnostics(s)
                if isinstance(s, dict)
                else [],
                "rejected_research_summary": shadow.research_summary(ledger),
                "rejected_research": list(ledger["research"].values()),
                "observed_setups": list(ledger.get("setup_current", {}).values()),
                "recent_setup_history": ledger.get("setup_history", [])[-100:],
            },
        )
        shadow.render(
            path / "SHADOW_DASHBOARD.html",
            c,
            ledger,
            rows,
            status,
            time.time(),
            shadow.market_diagnostics(s) if s else [],
        )

    def shadow_cycle(self):
        if self.cfg.profile == "off" or self.cfg.mode != "DRY_RUN" or self.who[2] != 0:
            return
        test = self.cfg.profile == "test"
        c = shadow.select_profile(profile(self.who), test)
        path = self.db.home / ("shadow_research_test" if test else "shadow_research")
        path.mkdir(exist_ok=True)
        ledger = path / "SHADOW_LEDGER.json"
        if self.shadow is None:
            shadow.assert_other_profile_idle(
                self.db.home
                / ("shadow_research" if test else "shadow_research_test")
                / "SHADOW_LEDGER.json"
            )
            self.shadow = shadow.load_ledger(ledger, c)
        try:
            updated, rows = shadow.poll(
                self.mt,
                c,
                self.shadow,
                self.st,
                lambda: self.st,
                time.time(),
                retry_snapshot=self.retry_snapshot,
            )
        except Exception:
            if self.shadow["position"] is not None:
                self.shadow["halt"] = (
                    "Feed interrupted with a virtual position open. Review the ledger."
                )
            self.shadow["setup_current"] = {}
            for observation in self.shadow["research"].values():
                if observation["outcome"] == "OPEN":
                    shadow.research_finish(
                        observation,
                        "UNCERTAIN",
                        time.time(),
                        "Verified feed interrupted.",
                    )
            broker.atomic(ledger, self.shadow)
            self.shadow_report(path, c, self.shadow, [], "WAIT - verify source", None)
            raise
        self.shadow = updated
        broker.atomic(ledger, updated)
        self.shadow_report(
            path, c, updated, rows, updated.get("halt") or "Monitoring", self.st
        )
        for item in rows:
            self.db.event(
                "shadow",
                item["status"] + " • " + item["reason"],
                item["symbol"],
                item.get("model", ""),
                item,
                dedup=True,
            )

    def prepare(self, sym, key, tag, number, prior=None, offer=None, *, consumed=None):
        g = self.g
        c = profile(self.who, True)
        sid = self.st["connection"]["source_id"]
        args = (g, self.st, c, self.who, g.tid, sid, sym)
        if offer and offer["kind"] == "early":
            return early.prepare(
                *args,
                offer["model"],
                offer["key"],
                offer["d"],
                tag,
                number,
                self.consumed,
                prior=prior,
            )
        return auto.prepare_confirmed(
            *args, key, tag, number, self.consumed if consumed is None else consumed, prior=prior, offer=offer
        )

    def execute(self, sym, key, offer=None, preview=None, tag=None, number=None):
        if not number:
            number = magic()
            tag = "JAR-" + secrets.token_hex(6)
        require(all(r["magic"] != number for r in self.rec.values()), "Magic collision")
        if not preview:
            preview, _ = self.prepare(sym, key, tag, number, offer=offer)
        if offer:
            require(time.time() <= offer["expires"], "Manual offer expired")
        self.g.verify()
        p, q = self.prepare(sym, key, tag, number, preview, offer)
        require(self.watch.enabled(p["model"]), "Strategy scanning disabled")
        if offer is None:
            require(
                self.watch.automatic(p["model"]),
                "Automatic entry disabled for strategy",
            )
        self.submit(p, q, tag, number, offer)

    def submit(self, p, q, tag, number, offer=None):
        if p.get("entry_kind") in ("automatic-confirmed", "demo-complete"):
            # Serialize the last permission check and submission with switch changes.
            with self.watch.entry_lock:
                require(self.watch.automatic(p["model"]), "Automatic entry disabled for strategy")
                return self._submit(p, q, tag, number, offer)
        return self._submit(p, q, tag, number, offer)

    def reverse_first(self, plan, request):
        # One confirmed close at a time. No deferred entry or reuse of a stale quote.
        positions = self.g.verify()
        opposing = [x for x in positions if x.symbol == plan["symbol"] and x.type != request["type"]]
        if not opposing:
            return False
        self.g.demo_only()
        require(request["type"] == (0 if plan["d"] == 1 else 1) and request["symbol"] == plan["symbol"],
                "Reversal direction mismatch")
        require(not any(x.symbol == plan["symbol"] and x.type == request["type"] for x in positions),
                "Existing hedge needs manual review. No new hedge permitted.")
        owned = {r.get("ticket"):r for r in self.rec.values() if not r.get("closed")}
        for pos in opposing:
            record = owned.get(pos.ticket)
            require(record and not record.get("pending_action") and record.get("reconciliation",{}).get("status")=="OPEN_PROTECTED"
                    and record["plan"].get("entry_kind") in ("demo-complete","automatic-confirmed"),
                    "Hedging disabled. Close the opposite manual or unverified position yourself.")
            self.g.reversal_profit(pos, record)
            require(plan["signal_t"] > max(d["time"] for d in record["reconciliation"]["deals"]),
                    "Opposite signal predates the open trade")
        self.g.check_order(request)
        tick = self.g.symbol_info_tick(plan["symbol"])
        require(tick and 0 <= tick.time - plan["signal_t"] <= broker.signal_seconds(self.g),
                "Reversal signal expired")
        pos = opposing[0]
        record = owned[pos.ticket]
        self.db.event("reversal", f"New {strategy_name(plan['model'])} setup. Closing profitable opposite #{pos.ticket}",
                      plan["symbol"], plan["model"], dict(signal=plan["signal_id"], ticket=pos.ticket))
        self.modify(record, dict(ticket=pos.ticket, type=pos.type, volume=pos.volume), {}, "reverse")
        self.status = "Verifying opposite close before a fresh entry check"
        return True

    def _submit(self, p, q, tag, number, offer):
        sym = p["symbol"]
        key = p["signal_id"]
        require(key not in self.rec, "Duplicate signal")
        require(all(r["magic"] != number for r in self.rec.values()), "Magic collision")
        if p.get("entry_kind") in ("automatic-confirmed","demo-complete") and self.reverse_first(p, q):
            return
        cap = self.st["symbols"][sym]["quote"].get("stop_cap_pct")
        distance = p["d"] * (p["entry"] - p["sl"]) / p["entry"] * 100
        if broker.num(cap, True) and distance > cap:
            self.db.event(
                "stop advisory",
                f"SL distance {distance:.3f}% above {cap:.3f}% reference",
                sym,
                p["model"],
                dict(plan=p, cap=cap),
            )
        now = time.time()
        r = dict(
            account=self.who,
            terminal_id=self.g.tid,
            plan=p,
            magic=number,
            tag=tag,
            attempt_epoch=now,
            attempt_ist=broker.stamp(),
            execution_mode=p.get("entry_kind", "supervised"),
            attempt_day=datetime.now(IST).date().isoformat(),
            session=(self.st["symbols"][sym].get("session") or {}).get("label", ""),
            send_state="SEND_ATTEMPTED_OR_UNKNOWN",
        )
        self.g.verify(True, dict(q, _envelope=p["estimated_envelope_risk"]))
        if offer:
            require(time.time() <= offer["expires"], "Manual offer expired")
        # Preserve the exact duplicate filters from before this one durable reservation.
        previous = frozenset(self.consumed)
        self.db.save(key, r, new=True)
        self.rec[key] = r
        self.consumed.add(key)
        strategy.remember_setup(self.consumed, self.who, p)

        def trace(k, reason, details):
            self.trace(k, reason, r, details, True)

        if p.get("entry_kind") in ("automatic-confirmed", "demo-complete"):
            self.watch.record_execution(sym, p, "Executable", "Preflight passed. Final quote and broker checks pending.")
        try:
            try:
                res = self.g.send(q, "entry", r, trace)
            except RefreshDemoQuote as moved:
                # Only pre-send failures qualify. Never repeat an MT5 order_send.
                if offer is not None or not broker.bound_demo(self.g) or p.get("entry_kind") not in ("demo-complete", "automatic-confirmed"):
                    raise
                try:
                    require(self.watch.automatic(p["model"]), "Automatic entry disabled for strategy")
                    if p["entry_kind"] == "demo-complete":
                        updated, request = demo_signals.prepare(
                            self, profile(self.who, True), sym, key, tag, number, p, consumed=previous)
                    else:
                        updated, request = self.prepare(sym, key, tag, number, p, consumed=previous)
                    require(all(updated.get(k) == p.get(k) for k in (
                        "symbol", "model", "signal_id", "signal_t", "signal_key", "entry_kind",
                        "reference", "original_stop_distance", "volume", "d", "sl")),
                        "Setup changed during quote refresh")
                    self.g.verify(True, dict(request, _envelope=updated["estimated_envelope_risk"]))
                except Blocked as invalid:
                    raise FinalQuoteBlocked(str(invalid)) from invalid
                r["quote_refresh"] = dict(reason=str(moved), entry=p["entry"], tp=p["tp"])
                p, q = updated, request
                r["plan"] = p
                self.db.save(key, r)
                self.trace("quote refresh", str(moved), r, r["quote_refresh"])
                res = self.g.send(q, "entry", r, trace)
        except FinalQuoteBlocked as error:
            # Keep the durable duplicate marker. No MT5 request was made.
            r.update(send_state="FINAL_QUOTE_NOT_SENT", reason=str(error))
            self.db.save(key, r)
            self.watch.record_execution(sym, p, "Blocked", str(error))
            raise
        except Exception as error:
            if p.get("signal_key"):
                self.watch.record_execution(sym, p, "Unconfirmed", str(error) if isinstance(error, Blocked) else "Verify broker outcome in MT5.")
            raise
        r.update(send_result=broker.public_result(res), send_state="BROKER_RESPONSE")
        if p.get("signal_key"):
            if auto.confirmed_response(r):
                self.watch.record_execution(
                    sym,
                    p,
                    "Accepted",
                    f"Order {res.order} accepted. Awaiting position verification.",
                )
            elif res is None:
                self.watch.record_execution(
                    sym,
                    p,
                    "Unconfirmed",
                    "Broker response unavailable. Check MT5 before retrying.",
                )
            else:
                self.watch.record_execution(
                    sym,
                    p,
                    "Rejected",
                    f"Broker rejected the request (MT5 code {res.retcode}).",
                )
        self.db.save(key, r)
        self.g.ready = False
        self.status = "Submitted • awaiting reconciliation"

    def supervised(self):
        cmd = self.request
        self.request = None
        prior = self.ticket
        self.ticket = None
        require(
            self.cfg.mode == "DEMO"
            and not self.cfg.reason()
            and self.who == self.cfg.expected,
            "Supervised tickets require DEMO",
        )
        require(
            not self.cfg.stop.exists()
            and not self.g.legacy()
            and not self.live
            and not self.pending
            and self.g.ready
            and not self.arm
            and self.g.armed_until <= time.monotonic(),
            "Disarm and verify a flat, reconciled demo account",
        )
        broker.shadow_idle(self.db.home)
        sid = self.st["connection"]["source_id"]
        confirm = cmd["cmd"] == "confirm"
        if confirm:
            require(
                prior
                and prior["expires"] > time.time()
                and prior["sid"] == sid
                and cmd.get("confirm") == prior["phrase"],
                "Ticket expired or confirmation mismatch",
            )
            sym, kind, tag, num, old = [
                prior[k] for k in ("symbol", "kind", "tag", "number", "plan")
            ]
        else:
            sym, kind = cmd["symbol"], cmd["kind"]
            tag = "JAR-" + secrets.token_hex(6)
            num = magic()
            old = None
        require(
            sym in self.st["symbols"] and kind in ("strategy", "BUY", "SELL"),
            "Select a live symbol and ticket type",
        )
        require(all(x["magic"] != num for x in self.rec.values()), "Magic collision")
        if kind == "strategy":
            c = profile(self.who, True)
            keys = [
                k
                for name, k, _, _ in strategy.candidates(self.st, c, self.consumed)
                if name == sym
            ]
            require(
                keys and (not old or old["signal_id"] in keys),
                "No eligible fresh strategy signal",
            )
            plan, q = strategy.prepare(
                self.g,
                self.st,
                c,
                self.who,
                self.g.tid,
                sid,
                sym,
                old["signal_id"] if old else keys[0],
                tag,
                num,
                prior=old, minimum_rr=broker.DEMO_AUTO_MIN_RR, auto_target=True,
            )
            plan["entry_kind"] = "supervised-strategy"
        else:
            plan, q, *_ = broker.prepare(
                self.g,
                self.st,
                self.who,
                sym,
                1 if kind == "BUY" else -1,
                tag,
                num,
                self.g.tid,
                sid,
                prior=old,
            )
            plan.update(model="technical", signal_id=tag, entry_kind="supervised-probe")
        if confirm:
            self.g.armed_until = min(
                time.monotonic() + 10, time.monotonic() + prior["expires"] - time.time()
            )
            try:
                self.submit(plan, q, tag, num)
            finally:
                self.g.armed_until = 0
        else:
            self.ticket = dict(
                symbol=sym,
                kind=kind,
                tag=tag,
                number=num,
                plan=plan,
                sid=sid,
                expires=time.time() + 45,
                phrase="SEND DEMO " + sym + " " + tag,
            )
            self.db.event(
                "preview", "Supervised demo preview only", sym, plan["model"], plan
            )
            self.status = "Demo ticket prepared for 45 seconds"

    def execute_manual(self):
        cmd = self.manual_queue.pop(0)
        tag, num = "JAR-" + secrets.token_hex(6), magic()
        try:
            if self.cfg.mode == "REAL":
                self.g.manual_real_key = cmd["offer"]["signal_id"]
                self.g.armed_until = cmd["offer"]["expires"]
            p, q = demo_signals.manual_ticket(self, cmd, tag, num)
            self.submit(p, q, tag, num)
            record = self.rec[p["signal_id"]]
            result = (
                "Broker accepted. Verify fill in MT5."
                if auto.confirmed_response(record)
                else "Check MT5 and the journal for the broker response."
            )
            self.manual_result = dict(id=cmd["id"], message=result, submitted=True)
        except Blocked as error:
            self.manual_result = dict(id=cmd["id"], message=str(error), submitted=False)
            self.db.event(
                "manual blocked",
                str(error),
                cmd["offer"]["identity"][0],
                cmd["offer"]["identity"][1],
                dict(sl=cmd["sl"], tp=cmd["tp"], quote=cmd["offer"]["price"]),
                notify=True,
                rejection_key=("click", cmd["offer"]["signal_id"]),
            )
            raise
        finally:
            if self.g.manual_real_key or self.who[2] == 2:
                self.g.manual_real_key = None
                self.g.armed_until = 0

    def entries(self):
        if self.manual_queue:
            return self.execute_manual()
        self.g.verify()
        broker.shadow_idle(self.db.home)
        click = self.desk.take()
        if click:
            offer, p, tag, num = click
            self.execute(offer["symbol"], p["signal_id"], offer, p, tag, num)
            return
        candidates = strategy.candidates(
            self.st, profile(self.who, True), self.consumed
        )
        manual = []
        blocks = []
        for sym, key, row, m in demo_signals.candidates(self, profile(self.who, True)):
            tag, num = "JAR-" + secrets.token_hex(6), magic()
            try:
                require(
                    all(r["magic"] != num for r in self.rec.values()), "Magic collision"
                )
                preview, _ = demo_signals.prepare(
                    self, profile(self.who, True), sym, key, tag, num
                )
                self.g.verify()
                p, q = demo_signals.prepare(
                    self, profile(self.who, True), sym, key, tag, num, preview
                )
                self.submit(p, q, tag, num)
                return
            except Blocked as ex:
                if key not in self.rec:
                    self.watch.record_execution(sym, m, "Blocked", str(ex))
                self.db.event(
                    "rejected",
                    str(ex),
                    sym,
                    m["model"],
                    dict(candidate=m, market=context(row)),
                    notify=True,
                    dedup=True,
                    rejection_key=key,
                    dedup_value=(key, str(ex).split(" (", 1)[0]),
                )
                if key in self.rec:
                    raise
                blocks.append(dict(symbol=sym, model=m["model"], reason=str(ex)))
        for sym, key, row, m in candidates:
            if not self.watch.enabled(m["model"]):
                continue
            if not alignment(row, m)["aligned"]:
                self.watch.record_execution(sym, m, "Blocked", alignment(row, m)["reason"])
                if early_desk.manual_candidate(row, m):
                    manual.append((sym, key, m, "manual-confirmed"))
                continue
            if percent(m) != 100 or not self.watch.automatic(m["model"]):
                continue
            try:
                self.execute(sym, key)
                return
            except Blocked as e:
                if key not in self.rec:
                    self.watch.record_execution(sym, m, "Blocked", str(e))
                self.db.event(
                    "rejected",
                    str(e),
                    sym,
                    m["model"],
                    context(row),
                    notify=True,
                    dedup=True,
                    rejection_key=key,
                    dedup_value=(key, str(e).split(" (", 1)[0]),
                )
                if key in self.rec:
                    raise
                blocks.append(dict(symbol=sym, model=m["model"], reason=str(e)))
        offers = []
        for sym, key, m, kind in [
            (sym, m["key"], m, "early") for sym, row, m in early.rows(self.st)
        ] + manual:
            if not self.watch.enabled(m["model"]):
                continue
            if len(offers) >= 20:
                break
            num = magic()
            tag = "JAR-" + secrets.token_hex(6)
            offer = dict(
                symbol=sym,
                model=m["model"],
                key=m["key"],
                d=m["d"],
                kind=kind,
                signal_t=m.get("signal_t"),
            )
            if kind == "early" and early_desk.match_candidate(self.st, offer) is None:
                continue
            try:
                p, _ = self.prepare(sym, key, tag, num, offer=offer)
                offers.append((p, tag, num))
            except Blocked as e:
                blocks.append(dict(offer, reason=str(e)))
                self.db.event(
                    "preview blocked",
                    str(e),
                    sym,
                    m["model"],
                    context(self.st["symbols"][sym]),
                    dedup=True,
                    rejection_key=("preview", kind, m["key"], m["d"]),
                )
        self.status = (
            blocks[0]["reason"] if blocks else "Armed • waiting for eligible signals"
        )
        self.desk.publish(self.status, offers, blocks, True)

    def process(self, state):
        self.st = state
        self.cycle += 1
        self.check_source()
        if self.who[2] == 2 and self.cfg.mode == "REAL":
            state["jarvis_real_bound"] = True
        source = state["connection"]["source_id"]
        if not self.desk or self.desk.source != source:
            if self.desk:
                self.disarm("Source changed")
            self.desk = early_desk.Desk(
                self.folder, secrets.token_hex(12), self.who, source
            )
        self.live, self.pending = positions(self.mt)
        count = len(self.live)
        self.db.event(
            "exposure",
            f"{count} open positions / {self.pending} pending",
            ctx={"positions": self.live},
            notify=True,
            dedup=True,
        )
        self.capture()
        try:
            self.db.backup()
        except PermissionError as error:
            self.db.event(
                "storage",
                f"Backup deferred (WinError {getattr(error, 'winerror', None)})",
                dedup=True,
            )
        records = self.reconcile()
        if self.cfg.stop.exists():
            self.disarm("Kill switch active")
        if records is None:
            return
        if self.who[2] != 0:
            if (
                self.cfg.mode == "REAL"
                and self.who == self.cfg.real
                and not self.cfg.reason()
                and not self.arm
                and not self.request
                and not self.cfg.stop.exists()
            ):
                self.status = "REAL manual only"
                if self.manual_queue:
                    self.execute_manual()
                else:
                    self.protect_steps(records)
                return
            self.disarm("REAL manual only")
            raise Blocked("REAL manual only")
        if self.request:
            self.supervised()
            return
        if self.arm:
            self.ticket = None
            self.arm = False
            require(self.g.ready, "Unresolved receipt")
            self.g.armed_until = (
                float("inf")
                if self.cfg.auto_demo and self.who == self.cfg.demo
                else time.monotonic() + 43200
            )
            try:
                self.g.verify(False if self.live else True)
            except Exception:
                self.disarm("Arming refused")
                raise
            self.db.event(
                "armed",
                "DEMO auto active"
                if self.cfg.auto_demo
                else "12-hour execution session",
                notify=True,
            )
        if self.cfg.mode == "DRY_RUN":
            self.shadow_cycle()
        self.desk.management = self.advice[0] if self.advice else None
        if self.uncertain:
            raise Blocked(self.reconcile_issue or "Waiting for verified broker outcome")
        if self.protect_steps(records):
            return
        self.entries()
