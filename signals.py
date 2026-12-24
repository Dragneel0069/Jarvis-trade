"""Per-account live analysis, isolated from the order candidate list."""

import json, time, math, hashlib, threading
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from safety import IST, broker
from sniper import RULES as SNIPER_RULES
from institutional_engine import RULES, offset_seconds
from playbook import desk
from playbook.feed import PAIRS, resolve
from strategy_names import LIVE_IDS, LABELS, HISTORICAL, strategy_name


RETIRED = frozenset(HISTORICAL)
AVAILABLE = frozenset(LABELS)
import ranked
AUTO = AVAILABLE - {"sniper"} - ranked.LABELS.keys()
from liquidity4h import RULES as SWEEP_RULES
import mtf_zone_retest
TOTAL = {
    **dict.fromkeys(ranked.LABELS,len(ranked.CHECKS)),
    mtf_zone_retest.MODEL: len(mtf_zone_retest.RULES),
    "liquidity4h": len(SWEEP_RULES),
    "sniper": len(SNIPER_RULES),
    "five": 6,
    "course15": 5,
    "course4h": 5,
    "flip": 6,
    **{k: len(v) for k, v in RULES.items()},
}
FRAMES = {mtf_zone_retest.MODEL: 5, "sniper": 1, "five": 1, "course15": 15, "course4h": 15}
DEFAULTS = dict(inverse=False, orbRetest=False)
POOL = ThreadPoolExecutor(max_workers=1, thread_name_prefix="jarvis-analysis")


def defaults():
    return dict(
        options=DEFAULTS.copy(),
        models={k: dict(scan=True, telegram=k not in ranked.LABELS, auto=k in AUTO) for k in LABELS},
    )


def validate(v):
    if (
        not isinstance(v, dict)
        or set(v) != {"options", "models"}
        or not isinstance(v["options"], dict)
        or set(v["options"]) != set(DEFAULTS)
        or not isinstance(v["models"], dict)
        or set(v["models"]) != set(LABELS)
    ):
        raise ValueError("Incomplete scanner settings")
    if any(type(x) != bool for x in v["options"].values()):
        raise ValueError("Invalid scanner option")
    for key, m in v["models"].items():
        if (
            not isinstance(m, dict)
            or set(m) != {"scan", "telegram", "auto"}
            or any(type(x) != bool for x in m.values())
        ):
            raise ValueError("Invalid strategy switch")
        if m["auto"] and (key not in AVAILABLE or not m["scan"]):
            raise ValueError("Only approved and scanned models may trade automatically")
    return v


def percent(m):
    return (
        m["percent"]
        if "percent" in m
        else min(
            100, round(100 * len(set(m.get("checks") or [])) / TOTAL.get(m["model"], 5))
        )
    )


def label(m):
    return ("Playbook · " if m.get("playbook") else "") + LABELS[m["model"]]


def compact(cards):
    result = []
    for k in LIVE_IDS:
        group = [c for c in cards if c["playbook"] == k]
        show = [c for c in group if c["stage"] != "WAIT"]
        if not show and group:
            show = [
                dict(
                    group[0],
                    direction="Wait",
                    d=0,
                    tf="/".join(map(str, sorted({c["tf"] for c in group}))),
                )
            ]
        for c in show:
            result.append(
                dict(
                    c,
                    name=f"{LABELS[c['model']]} · {c['tf']}m",
                    model=f"jarvis{k}_{c['tf']}_{c['d']}",
                    baseModel=c["model"],
                )
            )
    return result


def demo_preview(m, quote):
    """Indicative only. Execution always reads the current broker contract and tick."""
    d = m.get("d")
    if d not in (1, -1) or m.get("stage") not in ("READY", "REVIEW") or percent(m) != 100:
        return None
    tick = quote.get("min_tick")
    entry = quote.get("ask" if d == 1 else "bid")
    if not all(broker.num(x, True) for x in (tick, entry, m.get("sl"), m.get("entry"))):
        return None
    sl = broker.round_tick(m["sl"], tick, d == -1)
    try:
        if broker.num(m.get("tp"), True):
            tp = broker.demo_target(entry, sl, d, tick, m["tp"])
        else:
            return None
    except broker.Blocked:
        return None
    limit = 0.5*d*(m["entry"]-m["sl"])
    if m.get("model") == "liquidity4h":
        import liquidity4h
        unit = liquidity4h.price_unit(quote.get("symbol"), quote)
        if unit is None:
            return None
        limit = min(limit, .15*d*(entry-sl)-unit)
    spread = quote.get("spread")
    detail = ""
    if broker.num(spread):
        detail = f" | Current spread {spread:.6g}"
        if spread > limit + 1e-10:
            detail += " (too wide at this quote)"
    return (f"DEMO auto estimate at {entry} | SL {sl} | 4R TP {tp}"
            f" | Spread limit {limit:.6g}{detail}")


def format_alert(symbol, m, event, account, automatic):
    def number(k):
        v = m.get(k)
        return f"{v:.10g}" if type(v) in (int, float) and math.isfinite(v) else "—"

    levels = (
        "Entry " + number("entry") + " | SL " + number("sl") + " | TP " + number("tp")
    )
    if m.get("tp1") is not None:
        levels += " | TP1 " + number("tp1")
    side = {1: "BUY", -1: "SELL"}.get(m.get("d"), "WATCH")
    tf = m.get("tf", FRAMES.get(m["model"], 5))
    line = f"{symbol} · {side} · {event}\n{label(m)} · {tf}m\n{levels}"
    e, sl, tp = [m.get(k) for k in ("entry", "sl", "tp")]
    if all(type(v) in (int, float) and v > 0 for v in (e, sl, tp)) and sl != e:
        line += f"\nReference gross R:R 1:{abs(tp - e) / abs(e - sl):.2f}"
    return (
        line
        + "\n"
        + str(m.get("reason", ""))[:185]
        + "\n"
        + account
        + " · "
        + ("Auto eligible subject to checks" if automatic else "Analysis only")
        + " · "
        + datetime.now(IST).strftime("%H:%M IST")
    )


def load_preferences(path):
    saved = json.loads(path.read_text(encoding="utf8"))
    if isinstance(saved, dict) and isinstance(saved.get("models"), dict):
        if isinstance(saved.get("options"), dict):
            for option in ("early", "manualNews"):
                saved["options"].pop(option, None)
        saved["models"].setdefault("liquidity4h", defaults()["models"]["liquidity4h"])
        saved["models"].setdefault(mtf_zone_retest.MODEL, defaults()["models"][mtf_zone_retest.MODEL])
        initial = defaults()["models"]
        for key in ranked.LABELS:
            saved["models"].setdefault(key, initial[key])
        for obsolete in RETIRED:
            saved["models"].pop(obsolete, None)
    if (
        isinstance(saved, dict)
        and isinstance(saved.get("models"), dict)
        and set(saved["models"]) == AVAILABLE - {"sniper"}
    ):
        saved["models"]["sniper"] = defaults()["models"]["sniper"]
    return validate(saved)


class Watch:
    def __init__(self, db):
        self.db = db
        self.path = db.home / "signal-settings.json"
        self.settings = (
            load_preferences(self.path) if self.path.exists() else defaults()
        )
        self.source = None
        self.jobs = {}
        self.cache = {}
        self.prev = {}
        self.recent = []
        self.execution_results = {}
        self.open_fills = {}
        self.card_seen = {}
        self.revision = 0
        self.entry_lock = threading.RLock()
        with db.lock, db.db:
            db.db.execute(
                "CREATE TABLE IF NOT EXISTS signal_alerts(id TEXT PRIMARY KEY, at REAL)"
            )
            db.db.execute("CREATE TABLE IF NOT EXISTS setup_seen(id TEXT PRIMARY KEY, at REAL)")

    @staticmethod
    def stage_key(symbol, m):
        return (symbol, m.get("baseModel") or m["model"], m.get("tf"), m.get("d"),
                str(m.get("key") or ""), m["stage"])

    def remember_stage(self, symbol, m):
        if m["stage"] == "WAIT" or not m.get("key"):
            return
        key = self.stage_key(symbol, m)
        if key in self.card_seen:
            return
        digest = hashlib.sha256(json.dumps(key).encode()).hexdigest()
        with self.db.lock, self.db.db:
            self.db.db.execute("INSERT OR IGNORE INTO setup_seen VALUES(?,?)", (digest,time.time()))
            seen = self.db.db.execute("SELECT at FROM setup_seen WHERE id=?", (digest,)).fetchone()[0]
        if len(self.card_seen) >= 4096:
            self.card_seen.clear()
        self.card_seen[key] = seen

    def timing(self, symbol, m, quote):
        # Playbook time is UTC epoch. Its signal_t advances even while still forming.
        # Other scanners timestamp bar closes on the broker clock.
        at = m.get("time") if m.get("playbook") else m.get("signal_t")
        if m["stage"] != "WAIT" and broker.num(at,True):
            offset = 0 if m.get("playbook") else offset_seconds(quote,{"broker_utc_offset_minutes":None})
            if offset is not None:
                return dict(setupAt=at-offset, timeLabel="Signal")
        seen = self.card_seen.get(self.stage_key(symbol,m))
        return dict(setupAt=seen, timeLabel="Stage first seen") if seen else {}

    def cancel(self):
        for _, job in self.jobs.values():
            job.cancel()
        self.jobs.clear()

    def update(self, v):
        validate(v)
        with self.entry_lock:
            broker.atomic(self.path, v)
            self.settings = v
            self.revision += 1

    def set_auto(self, model, enabled):
        if not isinstance(model, str) or model not in AVAILABLE or type(enabled) is not bool:
            raise ValueError("Invalid strategy or switch")
        with self.entry_lock:
            if enabled and not self.enabled(model):
                raise ValueError("Enable live scanning first")
            models = self.settings["models"].copy()
            models[model] = dict(models[model], auto=enabled)
            updated = validate(dict(self.settings, models=models))
            # Only scanning changes invalidate cached candles and live alerts.
            broker.atomic(self.path, updated)
            self.settings = updated

    def enabled(self, k):
        return self.settings["models"].get(k, {}).get("scan", False)

    def automatic(self, k):
        return k in AVAILABLE and self.enabled(k) and self.settings["models"][k]["auto"]

    def options(self):
        return dict(
            self.settings["options"],
            enabled=[k for k in LIVE_IDS if self.enabled("jarvis" + str(k))],
        )

    def alerts(self, symbol, m, live, account, quote=None):
        k = m["model"]
        if k not in LABELS:
            return
        slot = (symbol, k, m.get("tf"), m.get("d") if m.get("playbook") else None)
        if not live or not self.enabled(k):
            self.prev.pop(slot, None)
            return
        self.remember_stage(symbol,m)
        old = self.prev.get(slot)
        stage = m["stage"]
        pct = percent(m)
        tier = 100 if pct == 100 else 80 if pct >= 80 else 60 if pct >= 60 else 0
        if (
            stage not in ("READY", "REVIEW", "FORMING", "CONTEXT", "WATCH")
            or not m.get("key")
            or m.get("d") not in (-1, 1)
        ):
            tier = 0
        anchor = str(m.get("key"))
        if (
            old
            and old[0]
            and tier
            and m.get("playbook")
            and tier == 100
        ):
            anchor = old[1]
        self.prev[slot] = (tier, anchor, m)
        if old is None:
            return
        before, previous, last = old
        if stage == "TRACKING" or stage == "CLOSED":
            return
        if (
            stage in ("INVALIDATED", "EXPIRED")
            and old[2]["stage"] != stage
            and (before or old[2]["stage"] == "TRACKING")
        ):
            event = stage
            anchor = previous
            m = dict(last, reason=m["reason"])
        elif m.get("playbook") and before in (60, 80) and not tier:
            event = "INVALIDATED"
            anchor = previous
            m = dict(last, reason="Setup conditions no longer hold at candle close.")
        elif tier and (
            anchor != previous
            or tier > before
            or (stage == "READY" and last["stage"] != "READY")
        ):
            event = f"{tier}% · " + (
                "READY"
                if stage == "READY"
                else "REVIEW"
                if tier == 100
                else "NEAR SETUP"
                if tier == 80
                else "DEVELOPING"
            )
            if pct != tier:
                event += f" ({pct}% checks)"
        else:
            return
        digest = hashlib.sha256(
            json.dumps([slot, anchor, event.split(" (")[0], m.get("d")]).encode()
        ).hexdigest()
        with self.db.lock, self.db.db:
            if not self.db.db.execute(
                "INSERT OR IGNORE INTO signal_alerts VALUES(?,?)", (digest, time.time())
            ).rowcount:
                return
        message = format_alert(
            symbol,
            m,
            event,
            account,
            account == "DEMO MT5 · Armed" and self.automatic(k),
        )
        if quote and account.endswith("Armed") and self.automatic(k) and event.startswith("100%"):
            note = demo_preview(m, quote)
            if note:
                message += "\n" + note
        outcome = self.outcome(symbol, m)
        if outcome:
            message += f"\nMT5 {outcome['status']} / {outcome['reason']}"
        self.db.event("setup alert", message, symbol, k, dict(candidate=m, event=event))
        self.recent = [
            dict(
                id=digest,
                kind="MODEL",
                pair=symbol,
                stage=stage if event != "INVALIDATED" else event,
                model=label(m),
                direction=m.get("direction"),
                message=message,
                time=time.time(),
                entry=m.get("entry"),
                sl=m.get("sl"),
                tp=m.get("tp"),
            )
        ] + self.recent[:39]
        if self.settings["models"][k]["telegram"]:
            self.db.alerts.push(message)

    def tick(self, s, state):
        token = (state["connection"]["source_id"], self.revision)
        if self.source != token:
            self.cancel()
            self.cache.clear()
            self.prev.clear()
            self.source = token
        rows = state["symbols"]
        account = "REAL MT5 · Manual only" if s.who[2] == 2 else "DEMO MT5"
        if s.who[2] != 2:
            account += " · " + (
                "Armed"
                if s.g.armed_until > time.monotonic() and not s.cfg.stop.exists()
                else "Trading off"
            )
        opts = self.options()
        for name in set(s.series) - set(rows):
            pending = self.jobs.pop(name, None)
            if pending:
                pending[1].cancel()
            s.series.pop(name, None)
            self.cache.pop(name, None)
            for slot in list(self.prev):
                if slot[0] == name:
                    self.prev.pop(slot)
        for name, row in rows.items():
            fresh = broker.fresh_row(row)
            for m in (row.get("summary") or {}).get("models", []):
                self.alerts(name, m, fresh, account, row.get("quote"))
            if name not in s.series or not opts["enabled"]:
                continue
            stamp, bars, _ = s.series[name]
            key = next((k for k in PAIRS if resolve([name], k)), None)
            pair = (
                "DXY"
                if opts["inverse"] and key in ("XAUUSD", "EURUSD")
                else PAIRS.get(key)
            )
            twin = resolve(s.series, pair) if pair else None
            if (
                twin
                and s.series[twin][0] < stamp
                and (rows[twin].get("quote") or {}).get("raw_time", 0) // 300 >= stamp
            ):
                continue
            signature = (stamp, s.series[twin][0] if twin else None)
            if name in self.jobs:
                sig, job = self.jobs[name]
                if job.done():
                    self.jobs.pop(name)
                    if sig == signature:
                        try:
                            result = job.result()
                        except Exception as e:
                            self.db.event(
                                "scanner error", type(e).__name__, name, dedup=True
                            )
                            continue
                        self.cache[name] = (sig, result)
            cached = self.cache.get(name)
            if not cached or cached[0] != signature:
                if name not in self.jobs:
                    data = {name: s.series[name]}
                    if twin:
                        data[twin] = s.series[twin]
                    self.jobs[name] = (
                        signature,
                        POOL.submit(desk.run, data, name, opts, True),
                    )
                continue
            current = (row.get("quote") or {}).get(
                "raw_time", 0
            ) // 300 == stamp and -5 <= time.time() - bars[-1].t - 300 < 360
            for m in cached[1]:
                self.alerts(name, m, fresh and current, account, row.get("quote"))

    @staticmethod
    def setup_identity(symbol, model):
        k = model.get("baseModel") or model["model"]
        anchor = model.get("signal_key", model.get("key"))
        if model.get("playbook") and anchor is not None:
            prefix = f"{model['tf']}:"
            if not str(anchor).startswith(prefix):
                anchor = prefix + str(anchor)
        return symbol, k, model.get("d"), anchor

    def set_open_fills(self, records):
        # Rebuild from verified broker positions on every cycle, including restart.
        current = {}
        for record, pos, _ in records:
            plan = record["plan"]
            if not plan.get("signal_key"):
                continue
            key = self.setup_identity(plan["symbol"], plan)
            side = "BUY" if plan["d"] == 1 else "SELL"
            details = (
                f"{side} {pos['volume']:g} @ {pos['price_open']} | "
                f"SL {pos['sl']} | TP {pos['tp'] or 'dynamic'} | Ticket {pos['ticket']}"
            )
            if plan.get("entry_condition"):
                details += " | " + plan["entry_condition"]
            current[key] = dict(
                status="OPEN",
                symbol=plan["symbol"],
                name=strategy_name(plan["model"], plan.get("name")),
                reason=details,
                ticket=pos["ticket"],
            )
            self.execution_results.pop(key, None)
        self.open_fills = current

    def outcome(self, symbol, model):
        key = self.setup_identity(symbol, model)
        return self.open_fills.get(key) or self.execution_results.get(key)

    def record_execution(self, symbol, model, status, reason):
        key = self.setup_identity(symbol, model)
        self.execution_results[key] = dict(status=status, reason=reason)
        while len(self.execution_results) > 300:
            self.execution_results.pop(next(iter(self.execution_results)))

    def presentation(self, name, row):
        cached = self.cache.get(name)
        result = []
        for model in (row.get("summary") or {}).get("models", []):
            if self.enabled(model["model"]):
                outcome = self.outcome(name, model)
                result.append(dict(model, execution=outcome) if outcome else model)
        if cached:
            latest = (row.get("quote") or {}).get("raw_time", 0) // 300
            if cached[0][0] == latest:
                cards = []
                for card in cached[1]:
                    if not self.enabled(card["model"]):
                        continue
                    outcome = self.outcome(name, card)
                    cards.append(dict(card, execution=outcome) if outcome else card)
                result += compact(cards)
        return result
