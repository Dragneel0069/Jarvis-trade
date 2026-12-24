"""Only broker mutation boundary for Trading_jarvis."""

import os, sys, math, time, hashlib, secrets, json
from pathlib import Path
from datetime import datetime, timedelta, timezone
from contextlib import contextmanager
from dotenv import dotenv_values
from ranked import LABELS as RANKED_MODELS
import psutil

ROOT = Path(__file__).resolve().parent
sys.path.insert(0, str(ROOT / "core"))
import aurora_demo_execution as broker
from aurora_shadow_feed import Blocked, require, identity, terminal_identity

IST = timezone(timedelta(hours=5, minutes=30))
OLD = ROOT.parent / "Aurora_3.1_MultiMarket"


def finite(x):
    return type(x) in (int, float) and math.isfinite(x)


def scope(who):
    return hashlib.sha256(json.dumps(who).encode()).hexdigest()[:32]


def magic():
    return 1500000000 + secrets.randbelow(500000000)


def legacy_magic(m):
    return type(m) is int and 40000000 <= m < 1040000000


def aurora_running():
    # Do not open the monitor lock or disturb the process. Uncertain checks block.
    try:
        for p in psutil.process_iter(["name"]):
            name = (p.info.get("name") or "").lower()
            if "aurora_auto_demo" in name:
                return True
            if name.startswith(("python", "py.exe", "pypy")):
                try:
                    args = p.cmdline()
                except psutil.NoSuchProcess:
                    continue
                if not args or any("aurora_auto_demo" in a.lower() for a in args):
                    return True
        for file in ["AUTO_DEMO_REPORT.json", "EARLY_DESK_STATE.json"]:
            path = OLD / "strategy_execution" / file
            if path.is_file() and time.time() - path.stat().st_mtime < 45:
                return True
        return False
    except (OSError, psutil.Error):
        return True


@contextmanager
def exclusive(path):
    path.parent.mkdir(parents=True, exist_ok=True)
    with open(path, "a+b") as fd:
        if not fd.tell():
            fd.write(b"1")
            fd.flush()
        fd.seek(0)
        try:
            if os.name == "nt":
                import msvcrt

                msvcrt.locking(fd.fileno(), msvcrt.LK_NBLCK, 1)
            else:
                import fcntl

                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError as e:
            raise Blocked(
                "Trading_jarvis is already running or its lock is unavailable."
            ) from e
        yield


_WORKER_MUTEX = r"Global\Trading_jarvis_worker_v1"


@contextmanager
def instance():
    if os.name != "nt":
        yield
        return
    import ctypes

    dll = ctypes.WinDLL("kernel32", use_last_error=True)
    dll.CreateMutexW.restype = ctypes.c_void_p
    dll.CloseHandle.argtypes = [ctypes.c_void_p]
    handle = dll.CreateMutexW(None, False, _WORKER_MUTEX)
    exists = ctypes.get_last_error() == 183
    try:
        if not handle or exists:
            raise Blocked("Jarvis worker already active or global lock unavailable")
        yield
    finally:
        if handle:
            dll.CloseHandle(handle)


class Settings:
    def __init__(self, root=ROOT, env=None):
        self.root = Path(root)
        env = (
            dotenv_values(root / ".env", interpolate=False, encoding="utf-8-sig")
            if env is None
            else env
        )
        val = lambda k, d="": str(env.get(k, d) or "").strip()
        self.errors = []

        def flag(k):
            s = val(k, "false").lower()
            if s not in ("true", "false"):
                self.errors.append(k + " must be true or false")
            return s == "true"

        def number(k, integer=False):
            try:
                x = (int if integer else float)(val(k))
            except (ValueError, OverflowError):
                return None
            return x if finite(x) and x > 0 else None

        self.mode = val("MODE", "DRY_RUN").upper()
        if self.mode not in ("DRY_RUN", "DEMO", "REAL"):
            self.mode = "DRY_RUN"
            self.errors.append("Invalid MODE. Using DRY_RUN.")
        self.auto_demo = flag("AUTO_DEMO_ON_LOGIN")
        self.paused = root / "DEMO_PAUSED"
        self.real_on = flag("ENABLE_REAL_TRADING")
        self.trail = flag("AUTO_TRAIL")
        self.hard = flag("AUTO_HARD_EXIT")
        self.real = (number("REAL_LOGIN", True), val("REAL_SERVER"), 2)
        self.demo = (number("DEMO_LOGIN", True), val("DEMO_SERVER"), 0)
        self.configured = bool(self.real[0] and self.real[1])
        self.expected = self.real if self.mode == "REAL" else self.demo
        self.sizing = val("REAL_SIZING").upper()
        self.lot = val("REAL_MAX_LOT") == "BROKER_MIN"
        self.profile = val("SHADOW_PROFILE", "standard")
        if self.profile not in ("standard", "test", "off"):
            self.errors.append("Invalid SHADOW_PROFILE")
        self.path = val("MT5_PATH")
        self.host = val("DASHBOARD_HOST", "127.0.0.1")
        self.password = val("DASHBOARD_PASSWORD")
        self.port = number("DASHBOARD_PORT", True) if val("DASHBOARD_PORT") else 8790
        if not self.port or self.port > 65535:
            raise ValueError("Invalid DASHBOARD_PORT")
        if self.host != "127.0.0.1" and len(self.password) < 16:
            raise ValueError(
                "Exposed dashboard requires a password of at least 16 characters."
            )
        self.stop = root / "STOP"

    def reason(self):
        if self.errors:
            return " • ".join(self.errors)
        if self.mode == "DRY_RUN":
            return "DRY_RUN • broker writes disabled"
        if self.mode == "REAL":
            if not self.configured:
                return "Real account: not configured"
            if not self.real_on:
                return "Real execution disabled"
            if not self.lot:
                return "Real trading requires the broker minimum lot"
            if self.sizing != "MINIMUM":
                return "Real sizing not selected"
        elif not self.demo[0] or self.demo[1] != "Elefin-Demo":
            return "Set the expected Elefin demo login and server"
        return ""


def human_origin(item):
    # MT5 client, mobile or web. A zero magic alone is insufficient.
    return getattr(item, "magic", None) == 0 and getattr(item, "reason", None) in (0, 1, 2)


class FinalQuoteBlocked(Blocked):
    """The final market check failed before calling MT5 order_send."""


class RefreshDemoQuote(FinalQuoteBlocked):
    """A transient quote failure strictly before order_send."""


STEP_KINDS = {"demo-complete", "automatic-confirmed", "attention-manual",
              "user-initiated-confirmed", "user-initiated-early"}


def donchian_levels(record, entry, mark, stop, target):
    """Use the original broker stop, even after manual edits or restart."""
    from decimal import Decimal
    plan = record["plan"]
    require(plan.get("entry_kind") in STEP_KINDS, "Unknown entry type")
    d, tick = plan["d"], plan["tick_size"]
    require(all(broker.num(v, True) for v in (entry, mark, stop, tick, plan["sl"])),
            "Missing position price or protection")
    require(d in (-1,1) and d*(entry-plan["sl"])>0, "Invalid initial risk")
    fixed = target
    if (plan.get("model") == "jarvis7" and plan["entry_kind"] == "demo-complete"
            and not record.get("target_verified") and (not target or target == plan["tp"])):
        fixed = broker.four_r_target(entry, plan["sl"], d, tick)
    require(broker.num(fixed, True), "Missing broker target")
    # Remove binary quote noise only at the broker tick grid.
    step = Decimal(str(tick))
    def price(value):
        raw = Decimal(str(value))
        aligned = (raw / step).to_integral_value() * step
        return aligned if abs(raw-aligned) < step / 1000000 else raw

    base = price(entry)
    risk = d * (base - price(plan["sl"]))
    require(risk > 0, "Invalid tick risk")
    gain = max(Decimal(0), d * (price(mark) - base))
    quarters = int(4 * gain // risk)
    stage = quarters // 4
    locked = Decimal(stage - 1)
    if quarters >= 9:
        stage = quarters / 4
        locked = Decimal(quarters - 2) / 4
    if quarters >= 14:
        # At 3.5R extend to 4.5R. From 4.25R, step ahead before TP fills.
        extra = max(0, int((4 * gain - 15 * risk) // (2 * risk)))
        target_r = Decimal(9 + extra) / 2
        extended = broker.round_tick(base + d * target_r * risk, tick, d == 1)
        require(broker.num(extended, True), "Invalid trailing target")
        fixed = (max if d == 1 else min)(extended, target or fixed)
    if stage:
        proposed = broker.round_tick(base + d * locked * risk, tick, d == 1)
        if d * (proposed - stop) > tick / 2:
            stop = proposed
    return stop, fixed, stage


class Gateway:
    """One instance is bound to one immutable account and terminal identity."""

    jarvis_bound = True

    def __init__(self, mt, cfg, who, tid, legacy=aurora_running):
        self.mt = mt
        self.cfg = cfg
        self.who = who
        self.tid = tid
        self.legacy = legacy
        self.revoked = False
        self.manual_real_key = None
        self.armed_until = 0
        self.ready = False
        self.owned = {}
        self.isolated = {}
        self.margins = {}
        self.step_ticket = None
        self.peaks = {}

    def step_mark(self, record, mark):
        d = record["plan"]["d"]
        peak = self.peaks.get(record["ticket"], (0,mark))[1]
        return max(peak,mark) if d == 1 else min(peak,mark)

    def observe_steps(self, record, mark, start, end):
        """Read executable ticks since the last scan, excluding the fill second."""
        ticket, plan = record["ticket"], record["plan"]
        since, peak = self.peaks.get(ticket, (int(start)+1, mark))
        choose = max if plan["d"] == 1 else min
        peak = choose(peak,mark)
        if since <= end and hasattr(self.mt,"copy_ticks_range"):
            import numpy as np
            # Limit each IPC call after a long offline period.
            until = min(int(end), since+21600)
            ticks = self.mt.copy_ticks_range(plan["symbol"],int(since),until,self.mt.COPY_TICKS_ALL)
            if ticks is not None:
                if len(ticks):
                    bid,ask = ticks["bid"],ticks["ask"]
                    valid = (bid>0) & (ask>=bid) & np.isfinite(ask) & (ticks["time"]>=since) & (ticks["time"]<=end)
                    if valid.any():
                        peak = choose(peak,float(bid[valid].max() if plan["d"]==1 else ask[valid].min()))
                since = until
        self.peaks[ticket] = (since,peak)
        return peak

    def __getattr__(self, name):
        if name in ("order_send", "login", "shutdown", "initialize"):
            raise AttributeError(name)
        return getattr(self.mt, name)

    def demo_only(self):
        a = self.mt.account_info()
        require(
            self.cfg.mode == "DEMO"
            and self.who == self.cfg.demo
            and self.who[2] == 0
            and a is not None
            and type(a.trade_mode) is int
            and a.trade_mode == getattr(self.mt, "ACCOUNT_TRADE_MODE_DEMO", None) == 0
            and identity(a) == self.who,
            "Only the configured DEMO can trade. REAL is manual only.",
        )

    def check_order(self, req):
        """Capture the MT5 diagnostic before any other terminal call overwrites it."""
        check = self.mt.order_check(req)
        if check is None:
            code, detail = getattr(
                self.mt, "last_error", lambda: ("?", "No response")
            )()
        elif check.retcode:
            code, detail = check.retcode, getattr(check, "comment", "Rejected")
        else:
            return
        reason = " ".join(str(detail).split())[:120]
        raise Blocked(f"MT5 order check failed ({code}) - {reason}. No order sent.")

    def execution_identity(self):
        if self.cfg.mode != "REAL":
            self.demo_only()
            return
        require(
            (self.manual_real_key or self.step_ticket)
            and self.who == self.cfg.real
            and self.who[2] == 2
            and self.cfg.real_on
            and not self.cfg.reason(),
            "REAL manual only",
        )
        self.final_identity()

    def authorize_send(self, kind, plan):
        self.execution_identity()
        if self.cfg.mode == "REAL":
            require(
                ((kind == "entry" and self.manual_real_key and not self.step_ticket
                  and plan.get("signal_id") == self.manual_real_key)
                 or (kind == "steps" and self.step_ticket and not self.manual_real_key))
                and plan.get("entry_kind") == "attention-manual"
                and 60 <= plan.get("completion", 0) <= 100,
                "REAL manual only",
            )

    def protected_manual(self, p, req=None):
        """Recognize a separate human position without taking ownership."""
        mt = self.mt
        if (self.cfg.mode not in ("DEMO", "REAL") or self.who != self.cfg.expected
                or p.ticket in self.owned or not human_origin(p)
                or getattr(p, "type", None) not in (0, 1)
                or not all(finite(getattr(p, k, None)) and getattr(p, k) > 0
                           for k in ("identifier", "ticket", "volume", "price_current"))
                or not all(finite(getattr(p,k,None)) and getattr(p,k)>=0 for k in ("sl","tp"))):
            return False
        # A separately verified human trade is never ours to manage. Keep new
        # exposure away from its symbol when the owner removed protection.
        if (not p.sl or not p.tp) and (not finite(getattr(p,"price_open",None))
                or p.price_open <= 0 or (req and req["symbol"] == p.symbol)):
            return False
        d = 1 if p.type == 0 else -1
        if (p.sl and d * (p.price_current - p.sl) <= 0) or (p.tp and d * (p.tp - p.price_current) <= 0):
            return False
        deals = mt.history_deals_get(position=p.identifier)
        if not deals:
            return False
        volume = 0.0
        for x in deals:
            if (getattr(x, "position_id", None) != p.identifier
                    or getattr(x, "symbol", None) != p.symbol
                    or not human_origin(x)
                    or not finite(getattr(x, "volume", None)) or x.volume <= 0):
                return False
            if getattr(x, "entry", None) == 0 and getattr(x, "type", None) == p.type:
                volume += x.volume
            elif getattr(x, "entry", None) == 1 and getattr(x, "type", None) == 1 - p.type:
                volume -= x.volume
            else:
                return False
        return abs(volume - p.volume) < 1e-9

    def verify(self, entry=True, req=None):
        cfg = self.cfg
        mt = self.mt
        require(not cfg.reason(), cfg.reason())
        self.execution_identity()
        require(self.ready and not self.revoked, "Reconciliation pending")
        require(time.monotonic() < self.armed_until, "Session not armed or expired")
        require(not cfg.stop.exists(), "Kill switch active")
        require(not self.legacy(), "Aurora executor running or status uncertain")
        pos, orders = mt.positions_get(), mt.orders_get()
        require(pos is not None and orders is not None, "Exposure unavailable")
        require(
            not any(legacy_magic(getattr(p, "magic", None)) for p in (*pos, *orders)),
            "Aurora exposure detected",
        )
        a, t = mt.account_info(), mt.terminal_info()
        require(a is not None and t is not None and t.connected, "MT5 disconnected")
        require(terminal_identity(t) == self.tid, "Terminal changed")
        require(
            getattr(a, "currency", None) == "USD", "Only USD account terms verified"
        )
        require(
            t.trade_allowed
            and not t.tradeapi_disabled
            and a.trade_allowed
            and a.trade_expert,
            "Broker trading permission unavailable",
        )
        self.final_identity()
        if entry:
            require(not orders, "Pending orders require reconciliation")
            if pos:
                hedging = getattr(mt, "ACCOUNT_MARGIN_MODE_RETAIL_HEDGING", None)
                require(hedging is not None and getattr(a, "margin_mode", None) == hedging,
                        "Account must be flat before entry without verified hedging")
                require(all((p.ticket in self.owned and self.owned[p.ticket] == p.magic)
                            or (p.ticket in self.isolated
                                and self.isolated[p.ticket] == (p.identifier, p.magic, p.symbol, p.type, p.volume)
                                and (not req or req["symbol"] != p.symbol))
                            or self.protected_manual(p, req) for p in pos),
                        "Unreconciled position")
            self.check_direction(req, pos)
            if cfg.mode == "REAL" and req:
                sym = req["symbol"]
                require(req["volume"] == mt.symbol_info(sym).volume_min, "Minimum lot only")
                tick = mt.symbol_info_tick(sym)
                require(tick and tick.ask >= tick.bid > 0, "Broker prices unavailable")
                price = tick.ask if req["type"] == 0 else tick.bid
                margin = mt.order_calc_margin(req["type"], sym, req["volume"], price)
                loss = mt.order_calc_profit(req["type"], sym, req["volume"], price, req["sl"])
                require(finite(margin) and margin >= 0 and finite(loss) and loss < 0,
                        "Margin or SL risk unavailable")
                require(finite(a.margin_free) and 0 < a.margin_free and margin <= a.margin_free,
                        "Insufficient broker free margin")
        else:
            require(pos and not orders, "Management ownership uncertain")
        self.final_identity()
        return pos

    def check_direction(self, req, positions):
        if req and any(p.symbol == req["symbol"] and p.type != req["type"] for p in positions):
            raise FinalQuoteBlocked("Opposite position still open. Hedging disabled.")

    def reversal_profit(self, pos, record):
        self.demo_only()
        require(self.owned.get(pos.ticket) == record["magic"] == pos.magic
                and pos.identifier == record["identifier"] and pos.ticket == record["ticket"]
                and record["plan"].get("entry_kind") in ("automatic-confirmed", "demo-complete")
                and pos.volume == record["plan"]["volume"], "Opposite position is not an owned automatic fill")
        deals = record["reconciliation"]["deals"]
        require(deals and all(d["entry"] == 0 and d["position_id"] == pos.identifier for d in deals),
                "Opposite position was partially closed or changed")
        values = [pos.profit, pos.swap] + [d[k] for d in deals for k in ("commission", "fee", "swap")]
        require(all(finite(x) for x in values) and sum(values) > 0,
                f"Hedging disabled. Opposite ticket #{pos.ticket} is not in profit after recorded costs.")
        return sum(values)

    def final_identity(self):
        mt = self.mt
        cfg = self.cfg
        expected = getattr(mt, "ACCOUNT_TRADE_MODE_" + cfg.mode, None)
        a = mt.account_info()
        require(
            a is not None
            and type(expected) is int
            and type(a.trade_mode) is int
            and a.trade_mode == expected
            and identity(a) == self.who == cfg.expected,
            "Login, server or account mode mismatch",
        )

    def send(self, req, kind, record, trace):
        """Only called after a durable, exclusive intent. Never retry on an unknown response."""
        mt = self.mt
        cfg = self.cfg
        self.authorize_send(kind, record["plan"])
        entry = kind == "entry"
        sym = req["symbol"]
        plan = record["plan"]
        if not entry and "manual_levels" in record:
            plan = dict(plan, **record["manual_levels"])
        require(
            tuple(record["account"]) == self.who
            and tuple(record["terminal_id"]) == self.tid
            and sym == plan["symbol"],
            "Wrong position owner",
        )
        require(
            req["magic"] == record["magic"] and 1500000000 <= req["magic"] < 2000000000,
            "Wrong execution magic",
        )
        require(kind in ("entry", "trail", "exit", "reverse", "steps"), "Action not supported")
        d = plan["d"]
        tick = mt.symbol_info_tick(sym)
        meta = mt.symbol_info(sym)
        require(tick and meta and tick.ask >= tick.bid > 0, "Broker prices unavailable")
        close = tick.bid if d == 1 else tick.ask
        gap = max(meta.trade_stops_level, meta.trade_freeze_level) * meta.point
        dynamic = broker.dynamic_exit(self, plan)
        if entry or kind in ("trail", "steps"):
            sl, tp = req.get("sl"), req.get("tp")
            require(
                finite(sl)
                and finite(tp)
                and sl > 0
                and d * (close - sl) > 0
                and d * (close - sl) + 1e-10 >= gap
                and (
                    (dynamic and tp == 0)
                    or (
                        tp > 0
                        and d * (tp - close) > 0
                        and d * (tp - close) + 1e-10 >= gap
                    )
                ),
                "Missing or invalid protective SL/TP",
            )
            require(tp > 0, "A positive broker TP is required")
            if kind != "steps":
                require(tp == plan["tp"], "Target changed")
        if entry:
            require(str(plan.get("model", "")).split("_", 1)[0] not in ("jarvis7", "volume"), "Retired strategy")
            require(
                req["action"] == mt.TRADE_ACTION_DEAL
                and req["type"] == (0 if d == 1 else 1)
                and "position" not in req
                and sl == plan["sl"]
                and req["volume"] == plan["volume"],
                "Ticket changed",
            )
            require(
                plan.get("model") in ("five", "mm", "ifvg", "wyckoff")
                or (
                    plan.get("entry_kind") == "demo-complete"
                    and cfg.mode == "DEMO" and self.who[2] == 0
                    and plan.get("model")
                    in (
                        "liquidity4h",
                        "mtf_liquidity_sd",
                        "sniper",
                        "course15",
                        "course4h",
                        "flip",
                        "jarvis4",
                        *RANKED_MODELS,
                    )
                    and plan.get("completion") == 100
                )
                or plan.get("entry_kind") == "user-initiated-early"
                or (
                    plan.get("entry_kind") == "attention-manual"
                    and cfg.mode in ("DEMO", "REAL")
                    and 60 <= plan.get("completion", 0) <= 100
                    and tp > 0
                    and req["volume"] == meta.volume_min
                )
                or plan.get("entry_kind") == "supervised-probe"
                and cfg.mode == "DEMO",
                "Unsupported automatic model",
            )
            require(
                meta.volume_min <= req["volume"] <= meta.volume_max
                and abs(
                    req["volume"] / meta.volume_step
                    - round(req["volume"] / meta.volume_step)
                )
                < 1e-7,
                "Lot step mismatch",
            )
        else:
            if kind == "steps":
                require(cfg.mode == "DEMO" or self.step_ticket == record["ticket"], "Wrong trailing ticket")
                require(record.get("pending_action", {}).get("kind") == "steps"
                        and self.owned.get(record["ticket"]) == record["magic"], "Unverified trailing ticket")
            elif kind == "reverse":
                self.demo_only()
                require(record.get("pending_action", {}).get("kind") == "reverse",
                        "Reversal intent missing")
            else:
                require(cfg.trail if kind == "trail" else cfg.hard, "Management switch off")
        require(not cfg.reason(), cfg.reason())
        self.final_identity()
        self.check_order(req)
        pos = self.verify(
            entry, dict(req, _envelope=plan.get("estimated_envelope_risk", 0))
        )
        if not entry:
            p = next((x for x in pos if x.ticket == record["ticket"]), None)
            require(p is not None, "Position no longer open")
            require(
                p.symbol == sym
                and p.ticket == req["position"] == record["ticket"]
                and p.identifier == record["identifier"]
                and p.magic == record["magic"]
                and p.type == (0 if d == 1 else 1)
                and 0 < p.volume <= plan["volume"]
                and (p.tp == plan["tp"] or (kind == "steps" and
                     abs(p.tp - plan["tp"]) < plan["tick_size"] * 1e-6))
                and p.sl > 0,
                "Position or protection changed",
            )
            if kind == "reverse":
                self.reversal_profit(p, record)
            prior = (p.identifier, p.magic, p.volume, p.sl, p.tp, p.symbol, p.type)
            if kind == "steps":
                wanted_sl, wanted_tp, _ = donchian_levels(record, p.price_open, self.step_mark(record, close), p.sl, p.tp)
                require(req["action"] == mt.TRADE_ACTION_SLTP and p.volume == plan["volume"]
                        and d * (sl - p.sl) >= 0 and sl == wanted_sl and tp == wanted_tp,
                        "Step levels changed during validation")
            elif kind == "trail":
                require(
                    req["action"] == mt.TRADE_ACTION_SLTP
                    and d * (sl - p.sl) > 0
                    and tp == p.tp
                    and d * (sl - plan["sl"]) > 0,
                    "SL must tighten and TP must stay fixed",
                )
            else:
                require(
                    req["action"] == mt.TRADE_ACTION_DEAL
                    and req["type"] == 1 - p.type
                    and req["volume"] == p.volume,
                    "Close must match owned position",
                )
        trace("submitting", kind, req)
        require(
            not self.legacy()
            and not cfg.stop.exists()
            and self.ready
            and time.monotonic() < self.armed_until,
            "Final stop or Aurora interlock",
        )
        if entry:
            self.verify(
                True, dict(req, _envelope=plan.get("estimated_envelope_risk", 0))
            )
        else:
            fresh = self.verify(False)
            current = next((x for x in fresh if x.ticket == p.ticket), None)
            require(
                current
                and (
                    current.identifier,
                    current.magic,
                    current.volume,
                    current.sl,
                    current.tp,
                    current.symbol,
                    current.type,
                )
                == prior,
                "Position changed before send",
            )
            self.final_identity()
        require(not cfg.stop.exists(), "Kill switch active")
        if entry and cfg.mode == "REAL":
            before = mt.account_info()
            require(
                before
                and identity(before) == self.who
                and finite(before.margin)
                and before.margin >= 0,
                "Account margin unavailable",
            )
            record["margin_before"] = before.margin
            self.final_identity()
        if entry and "original_stop_distance" in plan:
            fresh_tick = mt.symbol_info_tick(sym)
            current_meta, fill = broker.contract(self, sym, d)
            require(
                fresh_tick
                and fill == req["type_filling"]
                and current_meta.volume_min == req["volume"]
                and current_meta.trade_tick_size == plan["tick_size"],
                "Contract changed",
            )
            try:
                if broker.bound_demo(self) and plan.get("entry_kind") in ("demo-complete", "automatic-confirmed"):
                    require(0 <= fresh_tick.time - plan["signal_t"] <= broker.signal_seconds(self),
                            "Signal expired before submission")
                    require(fresh_tick.ask >= fresh_tick.bid > 0, "Invalid final quote")
                    if plan["model"] == "liquidity4h":
                        import liquidity4h
                        entry_price = fresh_tick.ask if d == 1 else fresh_tick.bid
                        unit = plan.get("sweep_cost_unit")
                        require(broker.num(unit, True), "H4 cost unit unavailable")
                        if not liquidity4h.cost_ok(fresh_tick.ask-fresh_tick.bid, unit, d*(entry_price-sl)):
                            raise broker.QuoteCostBlocked("H4 spread plus cost buffer exceeds 15% of stop")
                broker.measure(
                    self,
                    mt.account_info(),
                    current_meta,
                    sym,
                    d,
                    fresh_tick.bid,
                    fresh_tick.ask,
                    sl,
                    tp,
                    req["volume"],
                    plan["reference"],
                    plan["original_stop_distance"],
                    dynamic=dynamic,
                    minimum_rr=(broker.DEMO_AUTO_MIN_RR if self.who[2] == 0
                                and plan.get("entry_kind") in (
                                    "demo-complete", "automatic-confirmed", "attention-manual",
                                    "user-initiated-confirmed", "user-initiated-early", "supervised-strategy")
                                else broker.MIN_RR),
                )
            except Blocked as error:
                if (broker.bound_demo(self)
                        and plan.get("entry_kind") in ("demo-complete", "automatic-confirmed")
                        and isinstance(error, broker.QuoteCostBlocked)):
                    raise RefreshDemoQuote(str(error)) from error
                raise FinalQuoteBlocked(str(error)) from error
        self.final_identity()
        require(
            not self.revoked
            and not cfg.stop.exists()
            and time.monotonic() < self.armed_until,
            "Stopped or expired",
        )
        if kind == "steps":
            final_tick = mt.symbol_info_tick(sym)
            require(final_tick and final_tick.ask >= final_tick.bid > 0, "Quote unavailable")
            mark = final_tick.bid if d == 1 else final_tick.ask
            require((sl,tp) == donchian_levels(record,p.price_open,self.step_mark(record,mark),p.sl,p.tp)[:2]
                    and d*(mark-sl)>0 and d*(tp-mark)>0, "Step quote changed")
            self.execution_identity()
        if entry or kind == "reverse":
            latest = mt.positions_get()
            require(latest is not None, "Positions unavailable before submission")
            if entry:
                self.check_direction(req, latest)
            else:
                live = next((x for x in latest if x.ticket == record["ticket"]), None)
                require(live and (live.identifier, live.magic, live.volume, live.sl, live.tp,
                                  live.symbol, live.type) == prior, "Reversal position changed")
                self.reversal_profit(live, record)
        self.authorize_send(kind, plan)
        self.manual_real_key = None
        result = mt.order_send(req)
        self.final_identity()
        if entry and cfg.mode == "REAL":
            after = mt.account_info()
            if (
                after
                and identity(after) == self.who
                and finite(after.margin)
                and after.margin > record["margin_before"]
            ):
                record["margin_delta"] = after.margin - record["margin_before"]
        trace("broker response", kind, broker.public_result(result))
        return result
