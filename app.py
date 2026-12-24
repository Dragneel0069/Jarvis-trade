import copy
import logging
import traceback
from dotenv import set_key
import argparse, base64, threading, webbrowser, time, json, sys, html, secrets
from http.server import ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from safety import (
    instance,
    Settings,
    ROOT,
    exclusive,
    scope,
    Blocked,
    aurora_running,
    identity,
    IST,
    broker,
)
from runtime import Session, early_desk
from ledger import Alerts
from playbook import desk as strategies
from strategy_names import DISPLAY
from signals import LABELS, AVAILABLE, percent, SNIPER_RULES, demo_preview
import subprocess
import aurora
import demo_signals
import strategy_lab
import chart_feeds
import ranked
import gold_feed
import gold_lab
import mimetypes
from institutional_engine import RULES
from replay import backtest
from datetime import datetime
import psutil


def current_day():
    return datetime.now(IST).date().isoformat()


PLAN_RULES = {
    **RULES,
    "sniper": SNIPER_RULES,
    "liquidity4h": demo_signals.liquidity4h.RULES,
    "mtf_liquidity_sd": demo_signals.mtf_zone_retest.RULES,
    "course4h": ["4H direction and origin zone", "Return to the 4H zone",
                 "Aligned 15m shift", "15m sweep after shift", "Return to the shift-origin zone"],
    "flip": ["15m direction and origin POI", "First 5m sweep at the POI",
             "Reaction between sweeps", "Second sweep beyond the first extreme",
             "Aligned 5m market shift", "Retest of the shift-origin zone"],
    **{k: [ranked.CHECKS[0], "All three votes agree" if k=="strata721" else "Two or more votes agree",
           "First qualifying close in the six-hour window",
           "Stop beyond the last five bars and target at 4R"] for k in ranked.LABELS},
}


class ScopedScanner(aurora.Scanner):
    demo_account = None
    real_account = None

    def _active(self):
        if self.settings["watchlist_mode"] == "market_watch":
            return list(self.visible)
        return super()._active()

    def _result(self, name, now, connected=True):
        row = super()._result(name, now, connected)
        if row.get("summary"):
            item = self.runtime[name]
            cache = item["caches"]["5m"]
            try:
                cards = (ranked.scan(item, cache.bars, row["quote"], cache.revision)
                         if row["live"] and not cache.error else ranked.wait("Waiting for live M5 data"))
            except Exception:
                logging.exception("Ranked scan unavailable for %s", name)
                cards = ranked.wait("M5 analysis unavailable")
            # Keep cached Aurora models untouched between polls.
            for field in ("summary", "analysis"):
                row[field] = dict(row[field], models=row[field]["models"] + cards)
        return row

    def _quote(self, item, now):
        super()._quote(item, now)
        if item.get("quote") and not item.get("quote_error"):
            item["quote"]["demo_stop_advisory"] = (
                self.demo_account
                == (self.connection.get("login"), self.connection.get("server"), 0)
                and self.connection.get("account_type") == "demo"
            ) or (
                self.real_account == (self.connection.get("login"), self.connection.get("server"), 2)
                and self.connection.get("account_type") == "real"
            )

    def _accept_connection(self, ident, observed, force_sync):
        account = (
            observed["login"],
            observed["server"],
            {"real": 2, "demo": 0}.get(observed["account_type"], -1),
        )
        root = self.storage / scope(account) / "scanner"
        if self.institutional.root != root:
            self.institutional = aurora.InstitutionalAdapter(root)
            force_sync = True
        return super()._accept_connection(ident, observed, force_sync)


class Runtime:
    def __init__(self, cfg):
        self.chart_snapshot = {}
        self.paper = {}
        self.cfg = copy.copy(cfg)
        self.real_opt_in = cfg.mode == "REAL" and not cfg.reason()
        self.real_session = False
        self.fallback = "DEMO" if cfg.mode == "DEMO" else "DRY_RUN"
        self.pending_mode = None
        self.set_mode(self.fallback)
        self.alerts = Alerts(cfg)
        self.pairing = None
        self.algo = False
        self.lock = threading.RLock()
        self.session = None
        self.info = "Waiting for MT5"
        self.st = {}
        self.legacy = False
        self.connected = False
        self.command = None
        self.token = secrets.token_urlsafe(32)
        self.broker_down_since = None
        self.last_reconnect = None
        self.offline = False
        self.message = ""
        self.pending_key = None
        self.pulse = time.monotonic()

    def set_mode(self, mode):
        self.cfg.mode = mode
        self.cfg.expected = self.cfg.real if mode == "REAL" else self.cfg.demo
        self.pending_mode = None

    def mode_issue(self, mode, permit=False):
        cfg = copy.copy(self.cfg)
        if mode == "REAL":
            if not permit or cfg.host != "127.0.0.1":
                return "REAL manual only"
            cfg.real_on = True
        cfg.mode = mode
        cfg.expected = cfg.real if mode == "REAL" else cfg.demo
        if cfg.reason():
            return cfg.reason()
        if not self.connected or not self.session or self.session.who != cfg.expected:
            return "Sign into the configured " + mode + " account in MT5."
        if cfg.stop.exists():
            return "Kill switch active"
        if self.legacy:
            return "Aurora interlock active"
        if time.monotonic() - self.pulse > 30:
            return "Waiting for fresh MT5 data"
        if mode == "REAL":
            if self.pending_mode or self.command or time.monotonic() - self.pulse > 15:
                return "Waiting for a fresh account check"
            if not self.algo:
                return "Enable Algo Trading and Python access in MT5"
            if self.session.pending or self.session.uncertain or not self.session.cycle:
                return self.session.reconcile_issue or "Reconciliation pending"
        elif not self.session.g.ready or self.session.uncertain:
            return "Reconciliation pending"
        return ""

    def manual_issue(self):
        s = self.session
        if not s or not self.connected or self.cfg.host != "127.0.0.1":
            return "Requires a local connected session"
        if s.who[2] == 2 and self.cfg.mode != "REAL":
            return "REAL manual orders are off. Use Controls > Real trading on this computer."
        if self.cfg.reason() or s.who != self.cfg.expected:
            return self.cfg.reason() or "Account mismatch"
        if self.cfg.stop.exists():
            return "Emergency stop active"
        if self.legacy:
            return "Aurora interlock active"
        if not self.algo:
            return "MT5 Algo Trading off"
        if (
            self.pending_mode
            or self.command
            or s.g.revoked
            or time.monotonic() - self.pulse > 15
        ):
            return "Waiting for fresh session"
        if s.pending or not s.g.ready or s.uncertain:
            return s.reconcile_issue or "Waiting for reconciliation"
        if self.cfg.mode == "DEMO" and s.g.armed_until <= time.monotonic():
            return "Arm DEMO in Controls"
        return ""

    def select_mode(self, s, obj, local=False):
        target = obj.get("target")
        if target not in ("DEMO", "REAL", "DRY_RUN"):
            raise ValueError("Invalid trading mode")
        if target == "REAL":
            if (not local or s is not self.session or s.who[2] != 2
                    or obj.get("confirm") != f"MANUAL REAL {s.who[0]} {s.who[1]}"):
                raise ValueError("REAL manual only - confirm the connected account locally")
            issue = self.mode_issue("REAL", permit=True)
            if issue:
                raise ValueError(issue)
            if self.cfg.mode == "REAL":
                raise ValueError("Manual REAL mode already selected")
            self.real_session = True
        else:
            self.real_opt_in = False
            self.real_session = False
            self.cfg.real_on = False
            self.fallback = target
            if target == "DRY_RUN":
                self.cfg.paused.touch()
        # Revoke the old gateway immediately. Only the worker can apply a new mode.
        s.g.armed_until = 0
        s.g.ready = False
        s.g.revoked = True
        self.command = None
        self.pending_mode = target
        self.info = "Switch requested • disarmed"
        self.token = secrets.token_urlsafe(32)

    def lost(self, reason):
        with self.lock:
            if (
                reason == aurora.BROKER_DISCONNECTED
                and self.session
                and self.broker_down_since is None
            ):
                self.broker_down_since = (self.session.who, time.monotonic())
            if self.info != reason and self.session is None:
                self.alerts.push("Trading_jarvis • " + reason)
            if self.real_session:
                self.cfg.real_on = False
                self.real_session = False
            self.set_mode(self.fallback)
            self.info = reason
            self.st = {}
            self.connected = False
            self.chart_snapshot = {}
            self.paper = {}
            self.algo = False
            self.command = None
            if self.session:
                self.session.disarm(reason)
                self.session.db.event("disconnect", reason, notify=True, dedup=True)
                self.session.watch.cancel()
                self.session.db.close()
                self.session = None
                self.token = secrets.token_urlsafe(32)
            self.pulse = time.monotonic()

    def step(self, mt, state, retry_snapshot=None):
        c = state.get("connection") or {}
        self.pulse = time.monotonic()
        if not c.get("verified") or not c.get("connected"):
            return self.lost(c.get("status") or "MT5 disconnected • retrying")
        who = (
            c["login"],
            c["server"],
            {"demo": 0, "real": 2}.get(c["account_type"], -1),
        )
        if who[2] < 0:
            return self.lost("Unsupported account type")
        if identity(mt.account_info()) != who:
            return self.lost("MT5 identity changed")
        terminal = mt.terminal_info()
        if terminal is None:
            return self.lost("Local MT5 API unavailable; reconnecting")
        if not getattr(terminal, "connected", False):
            return self.lost(aurora.BROKER_DISCONNECTED)
        if self.session and (
            self.session.who != who
            or self.session.g.tid != (terminal.path, terminal.data_path)
        ):
            self.lost("Account switched")
        if not self.session:
            with self.lock:
                if self.real_opt_in and who == self.cfg.real:
                    self.set_mode("REAL")
                self.session = Session(mt, self.cfg, who, self.alerts, aurora_running)
                if (
                    self.cfg.auto_demo
                    and self.cfg.mode == "DEMO"
                    and who == self.cfg.demo
                    and not self.cfg.stop.exists()
                    and not self.cfg.paused.exists()
                ):
                    self.session.login_pending = True
                message = "MT5 source verified"
                self.last_reconnect = None
                if self.broker_down_since and self.broker_down_since[0] == who:
                    elapsed = round(time.monotonic() - self.broker_down_since[1])
                    stamp = datetime.now(IST).strftime("%H:%M:%S")
                    self.last_reconnect = f"MT5 broker link restored at {stamp} IST after {elapsed}s. Jarvis stayed running."
                    message = self.last_reconnect
                self.broker_down_since = None
                self.session.db.event("connected", message, notify=True)
                self.token = secrets.token_urlsafe(32)
        s = self.session
        t = terminal
        self.algo = bool(
            getattr(t, "trade_allowed", False)
            and not getattr(t, "tradeapi_disabled", True)
        )
        if self.pairing and self.pairing.poll() is not None:
            self.pairing = None
            self.alerts = Alerts(self.cfg)
            s.db.alerts = self.alerts
        state["worker_age"] = 0
        self.legacy = aurora_running()
        with self.lock:
            if self.pending_mode:
                target = self.pending_mode
                s.disarm("Trading mode changed")
                self.command = None
                if target == "REAL":
                    allowed = (self.real_session and s.who == self.cfg.real and s.who[2] == 2
                               and self.algo and not self.legacy and not self.cfg.stop.exists())
                    self.cfg.real_on = bool(allowed)
                    if not allowed:
                        self.real_session = False
                        target = self.fallback
                self.set_mode(target)
                s.g.revoked = False
                self.token = secrets.token_urlsafe(32)
                s.db.event("mode", target + " selected • disarmed", notify=True)
            cmd = self.command
            self.command = None
        if (
            cmd
            or self.cfg.paused.exists()
            or self.cfg.stop.exists()
            or self.cfg.mode != "DEMO"
        ):
            s.login_pending = False
        if s.login_pending and self.algo and not self.legacy:
            s.login_pending = False
            s.arm = True
        if isinstance(cmd, dict):
            s.request = cmd
        if cmd == "arm":
            s.arm = True
        if cmd == "disarm":
            s.disarm("Disarmed")
            if not self.pending_mode:
                s.g.revoked = False
        try:
            s.retry_snapshot = retry_snapshot
            s.auto_issue = ''
            s.process(state)
        except Blocked as ex:
            s.arm = False
            s.request = None
            if self.legacy or s.uncertain or self.cfg.stop.exists():
                s.disarm(str(ex))
            s.auto_issue = str(ex)
            s.status = str(ex)
            if s.status in (
                "Session not armed or expired",
                "DRY_RUN • broker writes disabled",
            ):
                s.status = (
                    "Monitoring only"
                    if self.cfg.mode == "DRY_RUN" or s.who != self.cfg.expected
                    else "Ready • trading off"
                )
            if s.desk:
                s.desk.publish(s.status)
            s.db.event(
                "interlock", s.status, dedup=True, notify=self.cfg.mode != "DRY_RUN"
            )
        s.check_source()
        s.manual_history.poll(s, state)
        s.check_source()
        try:
            s.reports()
        except PermissionError as error:
            s.db.event(
                "storage",
                f"Report update deferred (WinError {getattr(error, 'winerror', None)})",
                dedup=True,
            )

        try:
            strategies.collect(mt, state, s.series)
            s.check_source()
            with self.lock:
                s.watch.tick(s, state)
                demo_signals.issue_attention(s, state)
        except Exception as exc:
            s.db.event(
                "playbook", "Waiting for M5 history • " + type(exc).__name__, dedup=True
            )
        s.check_source()
        with self.lock:
            self.st = state
            self.info = s.status
            self.connected = True
            self.pulse = time.monotonic()

    def present(self, s, name, row):
        cards = [dict(c, **s.watch.timing(name, c, row.get("quote") or {}),
                      autoEnabled=s.watch.automatic(c.get("baseModel") or c["model"]))
                 for c in s.watch.presentation(name, row)]
        if not any(c.get("stage") in ("READY", "REVIEW") or c.get("execution") for c in cards):
            return cards
        if s.who[2] == 2:
            issue = "REAL is manual only"
        elif self.cfg.mode == "DRY_RUN":
            issue = "DRY_RUN disables broker orders"
        else:
            issue = getattr(s, "auto_issue", "") or self.manual_issue()
        ttl = broker.signal_seconds(s.g)
        titles = {
            "AutoOff": "READY - Auto OFF",
            "Manual": "READY - REAL manual only",
            "Executable": "READY - Executable",
            "Accepted": "Submitted - Verifying position",
            "Unconfirmed": "Submission unconfirmed",
            "OPEN": "Executed - Position open",
            "Checking": "READY - Checking execution",
        }
        result = []
        for card in cards:
            outcome = card.get("execution")
            ready = card.get("stage") == "READY"
            review = card.get("stage") == "REVIEW" and percent(card) == 100
            if (ready or review) and s.who == self.cfg.demo and not card["autoEnabled"] and (
                not outcome or outcome["status"] in ("Blocked", "Checking", "Executable")
            ):
                outcome = dict(status="AutoOff", reason="Manual entry only. Auto entry is off in Controls.")
            if s.who[2] == 2 and (ready or review) and not outcome:
                ticket = s.manual_cards.get(name, {}).get(card["model"])
                problem = self.manual_issue()
                if not problem and not ticket:
                    problem = "No fresh unused manual ticket. Check the setup age and journal."
                outcome = dict(status="Manual", reason=problem or "Check SL and TP before clicking Place Trade.")
            if (ready or review) and (not outcome or outcome["status"] == "Blocked"):
                model = card.get("baseModel") or card["model"]
                reason = issue
                if not reason and not s.watch.automatic(model):
                    reason = "Automatic entry disabled for this strategy"
                if not reason and not broker.fresh_row(row):
                    reason = "Market snapshot is stale or unavailable"
                if not reason and card.get("playbook") and card.get("time") and time.time() - card["time"] > ttl:
                    reason = f"Signal is older than {ttl} seconds"
                if not reason and not card.get("playbook") and isinstance(card.get("signal_t"), (int, float)):
                    stamp = (row.get("quote") or {}).get("raw_time")
                    if isinstance(stamp, (int, float)) and stamp - card["signal_t"] > ttl:
                        reason = f"Signal is older than {ttl} seconds"
                if not reason and review and model in demo_signals.COURSE and not demo_signals.complete(card):
                    reason = card.get("reason") or "Manual review required"
                if not reason and review and model not in demo_signals.COURSE and not demo_signals.shadow.evaluation_stage(row, card):
                    reason = card.get("reason") or "Manual review required"
                if not reason and not outcome:
                    identity = s.watch.setup_identity(name, card)
                    marker = demo_signals.strategy.setup_key(s.who, name, model, identity[3], identity[2])
                    if marker in s.consumed or demo_signals.strategy.institutional_markers(s.who, name, model, card) & s.consumed:
                        reason = "Setup already processed. Duplicate entry blocked. See the execution journal."
                    elif model in demo_signals.COURSE and not demo_signals.complete(card):
                        reason = "Incomplete strategy confirmation or missing signal identity"
                    elif card.get("playbook") and name in s.watch.jobs:
                        reason = "Refreshing closed candles for this setup"
                if reason:
                    outcome = dict(status="Blocked", reason=reason)
                elif not outcome:
                    outcome = dict(status="Checking", reason="Waiting for the scanner to verify eligibility and the executable quote.")
            if outcome:
                title = titles.get(outcome["status"], ("READY - " if ready else "REVIEW - " if review else "") + "Execution blocked")
                if review:
                    title = title.replace("READY - ", "REVIEW - ")
                if (ready or review) and self.cfg.mode == "DEMO" and s.who == self.cfg.demo and s.watch.automatic(card.get("baseModel") or card["model"]) and outcome["status"] in ("Checking", "Blocked"):
                    card = dict(card, autoEstimate=demo_preview(card, row.get("quote") or {}))
                    if outcome["status"] == "Blocked" and outcome["reason"].startswith(("Spread exceeds", "Spread limit exceeded")):
                        title = "Waiting for narrower spread"
                if outcome.get("ticket"):
                    title += f" #{outcome['ticket']}"
                card = dict(card, execution=dict(outcome, label=title))
            result.append(card)
        return result

    def summary(self):
        s = self.session
        cfg = self.cfg
        c = self.st.get("connection") or {}
        rows = []
        for name, row in self.st.get("symbols", {}).items():
            a = row.get("summary") or {}
            q = row.get("quote") or {}
            models = []
            for m in self.present(s, name, row) if s else []:
                keys = [
                    "name",
                    "model",
                    "direction",
                    "stage",
                    "reason",
                    "checks",
                    "entry",
                    "sl",
                    "tp",
                    "tp1",
                    "alignment",
                    "signal_t",
                    "setupAt",
                    "timeLabel",
                    "execution",
                    "autoEstimate",
                    "autoEnabled",
                ]
                m2 = {k: m.get(k) for k in keys}
                rules = (
                    SNIPER_RULES
                    if m["model"] == "sniper"
                    else demo_signals.liquidity4h.RULES if m["model"] == "liquidity4h" else RULES.get(m["model"], ())
                )
                m2["missing"] = [x for x in rules if x not in (m["checks"] or [])] or (
                    [m["reason"]] if m["stage"] != "READY" else []
                )
                if "missing" in m:
                    m2["missing"] = m["missing"]
                m2.update(
                    percent=percent(m), playbook=m.get("playbook"), tf=m.get("tf")
                )
                models.append(m2)
            rows.append(
                dict(
                    name=name,
                    feed=row["feed_state"],
                    price=q.get("bid"),
                    spread=q.get("spread"),
                    session=row.get("session", {}).get("label"),
                    models=models,
                    bias={
                        k: v.get("bias", "Waiting")
                        for k, v in a.get("frames", {}).items()
                    },
                    age=row.get("quote_age_observed"),
                )
            )
        return dict(
            mode=cfg.mode,
            switching=self.pending_mode,
            manualIssue=self.manual_issue(),
            brokerOffline=self.broker_down_since is not None,
            lastReconnect=self.last_reconnect if self.connected else None,
            realIssue=self.mode_issue("REAL", self.cfg.host == "127.0.0.1"),
            realManual=bool(s and s.who == cfg.real and cfg.mode == "REAL" and cfg.real_on),
            fallback=self.fallback,
            algo=self.algo,
            playbook=list(s.series) if s else [],
            watch=s.watch.settings if s else None,
            build="J19.3",
            strategies=LABELS,
            planRules=PLAN_RULES,
            scope=self.st.get("scanner",{}),
            approved=sorted(AVAILABLE) if s and s.who == cfg.demo else [],
            autoDemo=cfg.auto_demo and not cfg.paused.exists(),
            storageRetry=True,
            awaitingAlgo=bool(s and s.login_pending and not self.algo),
            monitored=len(s.watch.cache) if s else 0,
            recent=s.watch.recent[:8] if s else [],
            demoIssue=self.mode_issue("DEMO"),
            matched=bool(s and s.who == cfg.expected and cfg.mode == "DEMO"),
            account=c.get("login"),
            server=c.get("server"),
            kind=c.get("account_type"),
            key=s.db.key if s and self.connected else None,
            real="Real account: "
            + ("configured" if cfg.configured else "not configured"),
            alerts=self.alerts.state,
            status=self.info,
            issue="" if cfg.mode == "DRY_RUN" else cfg.reason(),
            token=self.token,
            stop=cfg.stop.exists(),
            legacy=self.legacy,
            armed=bool(
                cfg.mode == "DEMO"
                and s
                and s.g.armed_until > time.monotonic()
                and not cfg.stop.exists()
            ),
            rows=rows,
            positions=s.live if s else [],
            journalSync=s.manual_history.status if s else "Waiting for MT5",
            pending=s.pending if s else 0,
            preview=s.ticket
            if s and s.ticket and time.time() < s.ticket["expires"]
            else None,
            margin=s.g.margins.get(current_day(), 0) if s else 0,
            advice=s.advice if s else [],
            trail=cfg.trail,
            hard=cfg.hard,
            age=round(time.monotonic() - self.pulse),
            shadow=bool(s and s.shadow),
        )

    def update_paper(self, scan):
        state=scan.last_state
        account=state["connection"]
        if self.session.who != (account["login"], account["server"],
                                {"demo":0,"real":2}.get(account["account_type"])):
            self.paper={}
            return
        now=time.time()
        shift=gold_feed.clock_shift(state)
        stopped=self.cfg.stop.exists()
        desks={}
        for name in state["symbols"]:
            desk=self.paper.get(name) or gold_lab.Desk(self.cfg.root / "data")
            desks[name]=desk
            try:
                if shift is None:
                    raise ValueError("Waiting for broker clock")
                snap=gold_feed.snapshot(scan,now,name,shift)
                desk.update(self.session.db.key+"/"+name,snap,stopped)
            except ValueError as exc:
                desk.error=str(exc)
            except Exception:
                desk.error="Paper lab unavailable"
                logging.exception("Paper lab update failed for %s",name)
        self.paper=desks

    def worker(self, server, mt=None):
        if mt is None:
            import MetaTrader5 as mt
        scan = None
        rev = sync = -1
        while not aurora.STOP.is_set():
            start = time.monotonic()
            try:
                settings, r, y = server.read_controls()
                if not scan:
                    if (
                        not any(
                            (p.info["name"] or "").lower()
                            in ("terminal64.exe", "terminal.exe")
                            for p in psutil.process_iter(["name"])
                        )
                        and not self.cfg.path
                        and getattr(mt, "__name__", "") == "MetaTrader5"
                    ):
                        self.lost("Open your signed-in MT5 terminal • waiting")
                        aurora.STOP.wait(5)
                        continue
                    scan = ScopedScanner(mt, settings)
                    scan.storage = self.cfg.root / "data"
                if rev != r:
                    scan.apply_settings({k: settings[k] for k in aurora.CONTROL_FIELDS})
                    rev = r
                scan.demo_account = self.cfg.demo if self.cfg.mode == "DEMO" else None
                scan.real_account = self.cfg.real if self.cfg.mode == "REAL" and not self.cfg.reason() else None
                state = scan.poll(sync != y)
                sync = y
                if scan.new_alerts and settings["sound"]:
                    import winsound

                    winsound.MessageBeep()

                def retry_snapshot():
                    candidate = scan.poll(False)
                    candidate["worker_age"] = 0
                    return candidate

                self.step(mt, state, retry_snapshot)
                if self.session and self.connected:
                    try:
                        self.chart_snapshot = chart_feeds.capture(scan, self.session.who)
                    except Exception:
                        self.chart_snapshot = {}
                        logging.exception("MT5 charts unavailable")
                    self.update_paper(scan)
            except Exception as e:
                frames = traceback.extract_tb(e.__traceback__)[-5:]
                location = " -> ".join(
                    f"{Path(frame.filename).name}:{frame.lineno} {frame.name}"
                    for frame in frames
                )
                logging.error(
                    "Scanner cycle failed at %s (%s, WinError %s)",
                    location,
                    type(e).__name__,
                    getattr(e, "winerror", None),
                )
                self.lost("Scanner paused • " + type(e).__name__ + " • reconnecting")
                if scan:
                    scan.close()
                scan = None
                rev = sync = -1
            aurora.STOP.wait(
                max(0.1, server.settings["poll_seconds"] - (time.monotonic() - start))
            )
        if scan:
            scan.close()

    def snapshot(self):
        with self.lock:
            if not self.connected or time.monotonic() - self.pulse > 30:
                reason = (
                    self.info
                    if not self.connected
                    else "Scanner data is stale; waiting for a fresh cycle"
                )
                return dict(
                    version=aurora.VERSION,
                    mode="MT5",
                    status=reason,
                    symbols={},
                    scanner={},
                    catalog=[],
                    alerts=[],
                    connection=aurora.empty_connection(status=reason),
                    worker_age=None,
                )
            return dict(self.st, worker_age=time.monotonic() - self.pulse)


class Handler(aurora.Handler):
    @property
    def rt(self):
        return self.server.rt

    def _host_ok(self):
        cfg = self.rt.cfg
        return self.headers.get("Host") in (
            f"{cfg.host}:{self.server.server_port}",
            f"127.0.0.1:{self.server.server_port}",
            f"localhost:{self.server.server_port}",
        ) or (cfg.host == "0.0.0.0" and bool(cfg.password))

    def auth(self):
        cfg = self.rt.cfg
        if not self._host_ok() or self.headers.get("Sec-Fetch-Site") == "cross-site":
            self._reply({}, 403)
            return False
        if cfg.password:
            want = (
                "Basic "
                + base64.b64encode(("jarvis:" + cfg.password).encode()).decode()
            )
            if not secrets.compare_digest(want, self.headers.get("Authorization", "")):
                self.send_response(401)
                self.send_header("WWW-Authenticate", 'Basic realm="Trading Jarvis"')
                self.end_headers()
                return False
        return True

    def end_headers(self):
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header(
            "Content-Security-Policy",
            "default-src 'self'; script-src 'self' 'unsafe-inline'; img-src 'self' blob: data:; style-src 'self' 'unsafe-inline'; object-src 'none'; frame-ancestors 'none'; base-uri 'none'",
        )
        super().end_headers()

    def do_GET(self):
        if not self.auth():
            return
        u = urlsplit(self.path)
        path = u.path
        q = {k: v[0] for k, v in parse_qs(u.query).items()}
        routes = {
            "/": ("index.html", "text/html"),
            "/ui.js": ("ui.js", "text/javascript"),
            "/tools.js": ("tools.js", "text/javascript"),
            "/ui.css": ("ui.css", "text/css"),
            "/lab.js": ("lab.js", "text/javascript"),
            "/lab.css": ("lab.css", "text/css"),
        }
        if path in routes:
            name, mime = routes[path]
            return self._reply(
                (ROOT / "web" / name).read_bytes(), mime=mime + "; charset=utf-8"
            )
        if path.startswith("/wickline/"):
            root=(ROOT/"web"/"wickline").resolve()
            asset=(root/(path[len("/wickline/"):] or "index.html")).resolve()
            if not asset.is_relative_to(root) or not asset.is_file():
                return self._reply({"error":"Chart asset unavailable"},404)
            mime=mimetypes.guess_type(asset.name)[0] or "application/octet-stream"
            if asset.suffix in (".js",".mjs"):
                mime="text/javascript"
            return self._reply(asset.read_bytes(),mime=mime)
        try:
            if path in ("/api/live/catalog", "/api/live/candles"):
                with self.rt.lock:
                    session = self.rt.session
                    snapshot = self.rt.chart_snapshot if self.rt.connected and session else {}
                    key = session.db.key if snapshot else None
                if path.endswith("/catalog"):
                    return self._reply(dict(instruments=chart_feeds.instruments(snapshot), workspace=key))
                symbol = q.get("symbol", "")
                if symbol.startswith("ELEFIN_") and (not key or key != self.headers.get("X-Workspace")):
                    raise ValueError("Elefin MT5 disconnected or account changed. Refresh markets.")
                return self._reply(chart_feeds.candles(snapshot, symbol, q.get("interval", "5m")))
            if path.startswith("/api/run/") and path.endswith("/wickline"):
                with self.rt.lock:
                    session=self.rt.session
                    if not session or self.headers.get("X-Workspace")!=session.db.key:
                        raise ValueError("Account changed")
                    account=session.db.key
                return self._reply(strategy_lab.wickline_run(path.split("/")[3],account,q.get("variant","Current rules")))
            if path == "/api/lab/flow":
                return self._reply(strategy_lab.order_flow(q.get("symbol","")))
            if path.startswith("/api/lab/"):
                with self.rt.lock:
                    session=self.rt.session
                    if not session or q.get("key")!=session.db.key:
                        raise ValueError("Account changed")
                    account=session.db.key
                    rows=session.db.trades() if path=="/api/lab/report" else []
                if path == "/api/lab/gold":
                    symbol=q.get("symbol","")
                    desk=self.rt.paper.get(symbol) or gold_lab.Desk(self.rt.cfg.root/"data")
                    return self._reply(desk.view(account+"/"+symbol,time.time()))
                if path=="/api/lab/report":
                    return self._reply(strategy_lab.research_report(rows,q.get("model",""),q.get("symbol","")))
                if path=="/api/lab/run":
                    return self._reply(strategy_lab.launch(q.get("symbol",""),int(q.get("days","7")),account,q.get("model","mtf_liquidity_sd"),q.get("secondary","")))
                if path=="/api/lab/saved":
                    return self._reply(strategy_lab.saved_experiments(account))
                if path=="/api/lab/job":
                    return self._reply(strategy_lab.job_status(q.get("job",""),account))
        except Exception as error:
            return self._reply({"error":str(error)},400)
        if path == "/favicon.ico":
            return self._reply(b"", 204)
        if path == "/health":
            return self._reply(
                dict(
                    app="Trading_jarvis",
                    build="J19.3",
                    strategies=len(LABELS),
                    strata=len(ranked.LABELS),
                    connected=self.rt.connected,
                    heartbeat=round(time.monotonic() - self.rt.pulse),
                )
            )
        with self.rt.lock:
            s = self.rt.session
            if path == "/api/desk":
                return self._reply(self.rt.summary())
            if path == "/api/state":
                st = aurora.build_response(self.rt.snapshot(), q.get("symbol", ""))
                st["csrf_token"] = self.server.csrf_token
                st["early_desk"] = (
                    early_desk.public(s.folder, st)
                    if s and self.rt.connected
                    else dict(
                        available=False, status="Waiting for connection", offers=[]
                    )
                )
                if s and self.rt.connected:
                    if st.get("connection", {}).get("verified"):
                        st["openFills"] = list(s.watch.open_fills.values())
                    if (
                        self.rt.cfg.host == "127.0.0.1"
                        and self.client_address[0] == "127.0.0.1"
                    ):
                        issue = self.rt.manual_issue()
                        st["manualTrading"] = dict(
                            mode="REAL" if s.who[2] == 2 else "DEMO",
                            issue=issue,
                            cards={} if issue else s.manual_cards,
                            key=s.db.key,
                            token=self.rt.token,
                            result=s.manual_result,
                        )
                    for name, row in st.get("symbols", {}).items():
                        cards = self.rt.present(s, name, row)
                        for key in ("summary", "analysis"):
                            if row.get(key):
                                row[key] = dict(row[key], models=cards)
                    st["alerts"] = sorted(
                        [
                            a
                            for a in st.get("alerts", [])
                            if a.get("kind") != "MODEL"
                            or a.get("model")
                            in [LABELS[k] for k in LABELS if s.watch.enabled(k)]
                        ]
                        + [
                            a
                            for a in s.watch.recent
                            if a["model"].startswith("Playbook") or a["model"] in ranked.LABELS.values()
                        ],
                        key=lambda a: a["time"],
                    )[-300:]
                return self._reply(st)
            if path in ("/api/panel", "/workspace", "/SMT_Trading_Journal.html"):
                key = s.db.key if s and self.rt.connected else "offline"
                src = (ROOT / "core/SMT_Trading_Journal.html").read_text(
                    encoding="utf-8-sig"
                )
                src = src.replace(
                    "indexedDB.open('SMTTradingDesk',1)",
                    f"indexedDB.open('Jarvis-{key}',1)",
                )
                src = src.replace(
                    "const t={id:editing||",
                    "const t={...(trades.find(x=>x.id===editing)||{}),id:editing||",
                )
                badge = html.escape(
                    (
                        "REAL manual only"
                        if key != "offline" and s.who[2] == 2
                        else self.rt.cfg.mode
                    )
                    + " / "
                    + str(s.who[0] if key != "offline" else "offline")
                    + " / "
                    + (s.who[1] if key != "offline" else "")
                )
                link = f'<div style="position:sticky;top:0;z-index:99999;padding:10px;text-align:center;background:#123348;color:white"><a style="color:#6ff7d0" href="/">← Trading_jarvis</a> &nbsp; {badge} &nbsp; <span id="jarvisStop"></span></div>'
                src = src.replace(
                    '<body data-workspace="gate">',
                    '<body data-workspace="gate">' + link +
                    '<script>window.jarvisNames=' + json.dumps(DISPLAY) + ';window.rankedRules=' + json.dumps(ranked.CHECKS) + ';</script>',
                )
                hook = """<script>
                if(['journal','analytics','plan','gate','market'].includes(location.hash.slice(1)))tab(location.hash.slice(1));
                setInterval(async()=>{try{const a=await (await fetch('/api/desk')).json();if((a.key||'offline')!=='KEY'||a.mode!=='MODE_VALUE'){document.body.inert=true;location.reload();return}
                const el=document.getElementById('jarvisStop');if(el)el.textContent=a.stop?'STOPPED':a.armed?'ARMED':'DISARMED'}catch{}},2000)
                </script>""".replace("KEY", key).replace("MODE_VALUE", self.rt.cfg.mode)
                src = (
                    src.replace("AURORA 3.2.0", "TRADING JARVIS")
                    .replace("AURORA 3.2", "TRADING JARVIS")
                    .replace("AURORA EDITION", "TRADING JARVIS")
                    .replace("Aurora 3.2.0", "Trading Jarvis")
                    .replace("START_AURORA.bat", "Start.bat")
                    .replace("START_AUTO_DEMO.bat", "Controls")
                    .replace("SMT Desk", "Trading Jarvis")
                    .replace(">Aurora</option>", ">Jarvis</option>")
                    .replace("Aurora ", "Jarvis ")
                    .replace("Aurora_", "Jarvis_")
                )
                if path == "/api/panel":
                    src = src.replace(link, "").replace(
                        "</head>",
                        """<style>
                    .sidebar,.hero{display:none!important}body{display:block!important;margin:0!important;background:var(--bg)!important}
                    main,header,.main,.app,.shell,.content,.topbar{margin-left:0!important;left:0!important;width:100%!important;max-width:100%!important}
                    main{padding:10px!important}header{position:relative!important}body{--accent:#79e7cd}
                    </style></head>""",
                    )
                    hook = ""
                return self._reply(
                    src.replace("</body>", hook + "</body>").encode(),
                    mime="text/html; charset=utf-8",
                )
            if not s or not self.rt.connected:
                return self._reply({"error": "Waiting for MT5"})
            if q.get("key") != s.db.key:
                return self._reply({"error": "Account changed"})
            if path == "/shadow":
                f = (
                    s.db.home
                    / (
                        "shadow_research_test"
                        if s.cfg.profile == "test"
                        else "shadow_research"
                    )
                    / "SHADOW_DASHBOARD.html"
                )
                if not f.exists():
                    return self._reply({"error": "No shadow data"})
                pref = (
                    "<div>"
                    + html.escape(s.cfg.mode + " • " + str(s.who[0]))
                    + ' <a href="/">Jarvis</a></div>'
                )
                return self._reply(
                    (pref + f.read_text(encoding="utf8")).encode(),
                    mime="text/html; charset=utf-8",
                )
            if path in ("/api/events", "/api/notes"):
                return self._reply(
                    s.db.query(
                        path.split("/")[-1],
                        q.get("q", ""),
                        int(q["id"])
                        if q.get("id", "").isdigit() and len(q["id"]) < 16
                        else 0,
                    )
                )
            if path == "/api/trades":
                return self._reply(s.db.trades())
            if path == "/api/analytics":
                return self._reply(s.db.analytics())
        return self._reply({}, 404)

    def do_POST(self):
        if not self.auth():
            return
        if (
            self.headers.get("Origin") != "http://" + self.headers.get("Host", "")
            or self.headers.get_content_type() != "application/json"
        ):
            return self._reply({}, 403)
        if self.path in ("/api/settings", "/api/sync", "/api/early/execute"):
            with self.rt.lock:
                if self.path == "/api/early/execute":
                    if (
                        not self.rt.session
                        or not self.rt.connected
                        or self.rt.cfg.stop.exists()
                    ):
                        return self._reply({"error": "Unavailable"}, 403)
                    self.server.desk_folder = self.rt.session.folder
                return super().do_POST()
        try:
            length = int(self.headers.get("Content-Length", "0"))
            if not 0 < length <= 65536:
                raise ValueError("Invalid payload")
            obj = json.loads(self.rfile.read(length))
            cmd = obj.get("cmd")
            if self.path != "/api/control" or not secrets.compare_digest(
                self.headers.get("X-Jarvis", ""), self.rt.token
            ):
                return self._reply({}, 403)
            if cmd == "stop":
                self.rt.cfg.stop.touch()
                self.rt.cfg.paused.touch()
                if self.rt.session:
                    self.rt.session.g.armed_until = 0
                    self.rt.session.db.event(
                        "stop", "Emergency stop activated", notify=True
                    )
                self.rt.command = "disarm"
                return self._reply({"ok": True})
            with self.rt.lock:
                s = self.rt.session
                if not s or not self.rt.connected or obj.get("key") != s.db.key:
                    raise ValueError("Account unavailable or changed")
                if not secrets.compare_digest(
                    self.headers.get("X-Jarvis", ""), self.rt.token
                ):
                    raise ValueError("Refresh after account or mode change")
                local = (
                    self.client_address[0] == "127.0.0.1"
                    and self.rt.cfg.host == "127.0.0.1"
                )
                if cmd == "journal_archive":
                    s.db.archive_trade(obj.get("ticket"), obj.get("archived"))
                    return self._reply({"ok": True})
                if cmd == "attention":
                    issue = self.rt.manual_issue()
                    if not local or issue or obj.get("mode") != s.cfg.mode:
                        raise ValueError(issue or "Local mode mismatch")
                    if set(obj) != {
                        "cmd",
                        "id",
                        "key",
                        "sl",
                        "tp",
                        "mode",
                    } or not isinstance(obj["id"], str):
                        raise ValueError("Invalid attention request")
                    if not all(
                        broker.num(obj[k], True) and type(obj[k]) in (int, float)
                        for k in ("sl", "tp")
                    ):
                        raise ValueError("Enter valid SL and TP prices")
                    offer = s.manual_offers.get(obj["id"])
                    if not offer or time.monotonic() >= offer["expires"]:
                        raise ValueError("Card expired. Use the current setup.")
                    if any(
                        o["offer"]["identity"] == offer["identity"]
                        for o in s.manual_queue
                    ):
                        raise ValueError("This setup is already queued")
                    s.manual_offers.pop(obj["id"])
                    s.manual_queue.append(
                        dict(offer=offer, id=obj["id"], sl=obj["sl"], tp=obj["tp"])
                    )
                    return self._reply({"ok": True})
                if cmd == "pair":
                    if not local:
                        return self._reply({}, 403)
                    if self.rt.pairing is None:
                        self.rt.pairing = subprocess.Popen(
                            [sys.executable, str(ROOT / "pair_telegram.py")],
                            cwd=ROOT,
                            creationflags=subprocess.CREATE_NEW_CONSOLE,
                            stdin=None,
                            stdout=None,
                            stderr=None,
                        )
                    return self._reply({"ok": True})
                if cmd == "scan_scope":
                    if not local or s.g.armed_until > time.monotonic() or self.rt.command or self.rt.pending_mode:
                        raise ValueError("Disarm locally before changing scan scope")
                    mode = obj.get("mode")
                    if mode != "market_watch":
                        raise ValueError("Unknown scan scope")
                    with self.server.control_lock:
                        settings = aurora.validate_patch({"watchlist_mode":mode}, self.server.settings)
                        aurora.atomic_config(self.server.config_path,settings)
                        self.server.settings=settings
                        self.server.revision+=1
                        self.server.sync_revision+=1
                    s.db.event("settings","Scan scope changed to "+mode)
                    return self._reply({"ok":True})
                if cmd == "strategy_auto":
                    if not local or s.who != s.cfg.demo or s.who[2] != 0 or self.rt.pending_mode:
                        raise ValueError("Use the local dashboard with the configured DEMO account")
                    model, enabled = obj.get("model"), obj.get("enabled")
                    s.watch.set_auto(model, enabled)
                    s.db.event("settings", "DEMO auto entry " + ("ON" if enabled else "OFF"), model=model)
                    return self._reply({"ok": True, "watch": s.watch.settings})
                if cmd == "watch":
                    if not local:
                        raise ValueError("Use the local dashboard")
                    if (
                        s.g.armed_until > time.monotonic()
                        or self.rt.command
                        or self.rt.pending_mode
                    ):
                        raise ValueError("Disarm before changing strategy settings")
                    for model, flags in obj["settings"]["models"].items():
                        if flags["scan"] and flags["auto"] != s.watch.automatic(model):
                            raise ValueError("Strategy settings changed. Refresh and use the auto switch.")
                    s.watch.update(obj["settings"])
                    s.db.event(
                        "settings", "Scanner preferences updated", ctx=s.watch.settings
                    )
                    return self._reply({"ok": True})
                if cmd == "auto_demo":
                    if (
                        not local
                        or s.who != s.cfg.demo
                        or s.cfg.mode != "DEMO"
                        or obj.get("confirm") != "AUTO DEMO " + str(s.who[0])
                        or self.rt.mode_issue("DEMO")
                        or self.rt.pending_mode
                        or self.rt.command
                        or s.g.armed_until > time.monotonic()
                    ):
                        raise ValueError("Verify the configured DEMO and disarm first")
                    saved = Settings(s.cfg.root)
                    if saved.demo != s.who or saved.mode != "DEMO" or saved.reason():
                        raise ValueError("Check the saved DEMO configuration")
                    set_key(
                        str(s.cfg.root / ".env"),
                        "AUTO_DEMO_ON_LOGIN",
                        "true",
                        quote_mode="never",
                    )
                    if not Settings(s.cfg.root).auto_demo:
                        raise ValueError("Could not save DEMO preference")
                    s.cfg.auto_demo = True
                    s.cfg.paused.unlink(missing_ok=True)
                    s.login_pending = True
                    s.db.event("settings", "DEMO auto on login enabled locally")
                    return self._reply({"ok": True})
                if cmd == "mode":
                    self.rt.select_mode(s, obj, local)
                    return self._reply({"ok": True})
                if cmd in ("arm", "preview", "confirm") and (
                    self.rt.pending_mode
                    or s.who != s.cfg.expected
                    or self.rt.mode_issue(s.cfg.mode)
                ):
                    raise ValueError(
                        "Verify the selected account, mode and reconciliation first"
                    )
                if cmd in ("preview", "confirm"):
                    if (
                        self.rt.command
                        or s.cfg.mode != "DEMO"
                        or s.cfg.reason()
                        or s.cfg.stop.exists()
                        or s.g.armed_until > time.monotonic()
                    ):
                        raise ValueError("Requires disarmed, configured DEMO mode")
                    if cmd == "preview" and (
                        obj.get("symbol") not in self.rt.st["symbols"]
                        or obj.get("kind") not in ("strategy", "BUY", "SELL")
                    ):
                        raise ValueError("Invalid preview")
                    self.rt.command = obj
                elif cmd == "arm":
                    if (
                        obj.get("confirm") != s.cfg.mode + " " + str(s.who[0])
                        or s.cfg.reason()
                        or s.cfg.stop.exists()
                        or self.rt.legacy
                    ):
                        raise ValueError(
                            "Cannot arm • verify mode, account, interlocks and limits"
                        )
                    self.rt.cfg.paused.unlink(missing_ok=True)
                    self.rt.command = "arm"
                elif cmd == "disarm":
                    self.rt.cfg.paused.touch()
                    s.g.revoked = True
                    s.g.armed_until = 0
                    self.rt.command = "disarm"
                elif cmd == "note":
                    s.db.note(obj["kind"], obj["title"], obj["body"])
                elif cmd == "playbook":
                    cache = dict(getattr(s, "series", {}))
                elif cmd == "replay":
                    sym = obj["symbol"]
                    u = {
                        n: dict(
                            bars={
                                k: v["bars"] for k, v in x["analysis"]["frames"].items()
                            },
                            profile=x["profile"],
                            quote=x["quote"],
                        )
                        for n, x in self.rt.st["symbols"].items()
                        if x.get("analysis") and x.get("quote")
                    }
                    if sym not in u:
                        raise ValueError("Waiting for native candle history")
                else:
                    raise ValueError("Unknown action")
            if cmd == "playbook":
                result = strategies.run(cache, obj["symbol"], obj)
                if self.rt.session is not s:
                    return self._reply({"error": "Account changed"})
                return self._reply(result)
            if cmd == "replay":
                return self._reply(
                    backtest(u, sym, 30, self.server.settings.get("institutional"))
                )
            return self._reply({"ok": True})
        except (ValueError, TypeError, KeyError, AttributeError) as e:
            return self._reply({"error": str(e)[:180]})


def create(cfg, rt, port=None):
    settings = aurora.config(ROOT / "core/config.json")
    settings["terminal_path"] = cfg.path
    path = cfg.root / "data" / "scanner.json"
    if path.exists():
        settings = aurora.config(path)
        settings["terminal_path"] = cfg.path
    path.parent.mkdir(exist_ok=True, parents=True)

    class Server(ThreadingHTTPServer):
        allow_reuse_address = False
        daemon_threads = True
        request_queue_size = 128
        read_controls = aurora.AuroraServer.read_controls

    server = Server((cfg.host, cfg.port if port is None else port), Handler)
    server.rt = rt
    server.settings = settings
    server.config_path = path
    server.revision = server.sync_revision = 0
    server.state_provider = rt.snapshot
    server.control_lock = threading.RLock()
    server.csrf_token = secrets.token_urlsafe(32)
    return server


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--open", action="store_true")
    args = ap.parse_args()
    cfg = Settings()
    with instance(), exclusive(ROOT / "data" / "jarvis.lock"):
        rt = Runtime(cfg)
        http = create(cfg, rt)
        import os
        marker = os.environ.get("JARVIS_REPAIR_ID","")
        if len(marker)==32 and all(c in "0123456789abcdef" for c in marker):
            receipt = ROOT / "data" / ("repair-" + marker + ".json")
            tmp = receipt.with_suffix(".tmp")
            tmp.write_text(json.dumps({"build":"J19.3", "strategies":list(LABELS),
                                       "port":http.server_port, "stopped":cfg.stop.exists()}))
            tmp.replace(receipt)
        worker = threading.Thread(target=rt.worker, args=(http,), daemon=True)
        worker.start()

        def supervise():
            while not aurora.STOP.wait(1):
                shutdown_requested = (ROOT / "SHUTDOWN").exists()
                worker_stopped = not worker.is_alive()
                heartbeat_age = time.monotonic() - rt.pulse
                if shutdown_requested or worker_stopped or heartbeat_age > 180:
                    if not shutdown_requested:
                        logging.error(
                            "Watchdog stopping service: %s (heartbeat age %.1fs)",
                            "scanner thread exited"
                            if worker_stopped
                            else "scanner heartbeat timed out",
                            heartbeat_age,
                        )
                    aurora.STOP.set()
                    http.shutdown()
                    return

        threading.Thread(target=supervise, daemon=True).start()
        if args.open:
            from startup_audio import open_dashboard
            open_dashboard(cfg.port)
        try:
            http.serve_forever()
        finally:
            aurora.STOP.set()
            http.server_close()
            worker.join(timeout=30)


if __name__ == "__main__":
    try:
        main()
    except Blocked as e:
        print(str(e))
        sys.exit(12)
    except (OSError, ValueError) as e:
        print("Startup blocked:", str(e))
        sys.exit(2)
