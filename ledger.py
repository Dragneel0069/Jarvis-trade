import json, sqlite3, logging, logging.handlers, threading, time, queue, urllib.request
from datetime import date, datetime
from safety import IST, scope
from strategy_names import strategy_name, entry_condition
from local_files import replace_file
from dotenv import dotenv_values


def telegram(token, method, data):
    request = urllib.request.Request(
        "https://api.telegram.org/bot" + token + "/" + method,
        json.dumps(data).encode(),
        {"Content-Type": "application/json"},
    )
    with urllib.request.urlopen(request, timeout=8) as res:
        reply = json.load(res)
    if not reply.get("ok"):
        raise ValueError("Telegram failed")
    return reply["result"]


class Alerts:
    def __init__(self, cfg, send=telegram):
        values = dotenv_values(cfg.root / ".env", interpolate=False)
        self.token = values.get("TELEGRAM_BOT_TOKEN")
        self.chat = values.get("TELEGRAM_CHAT_ID")
        self.q = queue.Queue(100)
        self.state = "Not paired"
        self.send = send
        if self.chat and self.token:
            self.state = "Paired"
            threading.Thread(target=self.work, daemon=True).start()

    def push(self, text):
        if self.chat and self.token:
            try:
                self.q.put_nowait(text[:1000])
            except queue.Full:
                self.state = "Alert queue full"

    def work(self):
        while True:
            text = self.q.get()
            for n in range(3):
                try:
                    self.send(
                        self.token, "sendMessage", {"chat_id": self.chat, "text": text}
                    )
                    self.state = "Delivered"
                    break
                except Exception:
                    self.state = "Delivery failed"
                    time.sleep(2**n)


def prune_snapshots(home):
    """Only rotate daily Jarvis snapshots in this account after successful publication."""
    today = datetime.now(IST).date()
    dated = []
    for path in home.glob("backup-????-??-??.db"):
        try:
            day = date.fromisoformat(path.stem[7:])
        except ValueError:
            continue
        if (day <= today and path.name == f"backup-{day.isoformat()}.db"
                and not path.is_symlink() and path.is_file()):
            dated.append(path)
    dated.sort()
    if len(dated) <= 2:
        return []
    # Do not prune on a missing, unreadable or unrelated recent snapshot.
    for recent in dated[-2:]:
        check = sqlite3.connect(recent.resolve().as_uri()+"?mode=ro&immutable=1", uri=True)
        try:
            for table in ("events", "intents", "notes"):
                check.execute(f"SELECT 1 FROM {table} LIMIT 1").fetchone()
        finally:
            check.close()
    removed = []
    for old in dated[:-2]:
        try:
            old.unlink()
            removed.append(old.name)
        except OSError as exc:
            logging.warning("Daily backup cleanup deferred for %s (%s)", old.name, type(exc).__name__)
    return removed


class Ledger:
    def __init__(self, cfg, who, alerts):
        self.key = scope(who)
        self.home = cfg.root / "data" / self.key
        self.home.mkdir(exist_ok=True, parents=True)
        self.alerts = alerts
        self.cfg = cfg
        self.lock = threading.RLock()
        self.db = sqlite3.connect(self.home / "journal.db", check_same_thread=False)
        self.db.create_function("strategy_name", 1, strategy_name)
        self.db.executescript("""
        PRAGMA journal_mode=WAL;
        PRAGMA synchronous=FULL;
        CREATE TABLE IF NOT EXISTS events(id INTEGER PRIMARY KEY,at REAL,kind TEXT,symbol TEXT,model TEXT,session TEXT,reason TEXT,context TEXT,pnl REAL);
        CREATE TABLE IF NOT EXISTS notes(id INTEGER PRIMARY KEY,at REAL,kind TEXT,title TEXT,body TEXT);
        CREATE TABLE IF NOT EXISTS intents(id TEXT PRIMARY KEY, payload TEXT);
        CREATE TABLE IF NOT EXISTS external_fills(deal INTEGER PRIMARY KEY, position INTEGER NOT NULL, payload TEXT NOT NULL);
        CREATE INDEX IF NOT EXISTS external_position ON external_fills(position);
        CREATE TABLE IF NOT EXISTS journal_archive(ticket INTEGER PRIMARY KEY);
        CREATE TABLE IF NOT EXISTS external_trades(position INTEGER PRIMARY KEY, payload TEXT NOT NULL);
        CREATE TABLE IF NOT EXISTS rejection_seen(fingerprint TEXT PRIMARY KEY, at REAL);
        CREATE TABLE IF NOT EXISTS capital(day TEXT PRIMARY KEY, value REAL);
        """)
        self.log = logging.handlers.RotatingFileHandler(
            self.home / "events.log", maxBytes=2000000, backupCount=5, encoding="utf8"
        )
        self.last = {}
        self.backup()

    def backup(self, force=False):
        day = datetime.now(IST).date().isoformat()
        target = self.home / ("backup-" + day + ".db")
        if force or not target.exists() or time.time() - target.stat().st_mtime >= 3600:
            with self.lock:
                tmp = target.with_suffix(".tmp")
                conn = sqlite3.connect(tmp)
                try:
                    self.db.backup(conn)
                finally:
                    conn.close()
                replace_file(tmp, target)
                try:
                    prune_snapshots(self.home)
                except (OSError, sqlite3.Error) as exc:
                    logging.warning("Backup rotation deferred (%s)", type(exc).__name__)

    def close(self):
        with self.lock:
            try:
                self.backup(True)
            except PermissionError as error:
                logging.warning(
                    "Final backup deferred (WinError %s)",
                    getattr(error, "winerror", None),
                )
            finally:
                self.db.close()
                self.log.close()

    def event(
        self,
        kind,
        reason,
        symbol="",
        model="",
        ctx=None,
        pnl=None,
        notify=False,
        dedup=False,
        dedup_value=None,
        rejection_key=None,
    ):
        ctx = ctx or {}
        session = ctx.get("session") or {}
        if isinstance(session, dict):
            session = session.get("label", "")
        key = (kind, symbol, model)
        fingerprint = reason if dedup_value is None else dedup_value
        scoped = rejection_key is not None and self.cfg.mode == "DEMO"
        if not scoped and dedup and self.last.get(key) == fingerprint:
            return
        now = time.time()
        with self.lock, self.db:
            if scoped:
                # Prices change on each poll. Keep distinct causes, setups and account DBs separate.
                cause = reason.split(" (available ", 1)[0].split(" (actual ", 1)[0]
                cause = cause.split(" (bid ", 1)[0].split(" (entry ", 1)[0]
                token = json.dumps([key, rejection_key, cause])
                self.db.execute("DELETE FROM rejection_seen WHERE at < ?", (now-86400,))
                first = self.db.execute("INSERT OR IGNORE INTO rejection_seen VALUES (?,?)",
                                        (token, now)).rowcount
                if not first:
                    if dedup:
                        return
                    # Explicit clicks still get an audit row and an immediate on-screen result.
                    notify = False
            self.db.execute(
                "insert into events(at,kind,symbol,model,session,reason,context,pnl) values(?,?,?,?,?,?,?,?)",
                (
                    now,
                    kind,
                    symbol,
                    model,
                    session,
                    reason,
                    json.dumps(ctx, allow_nan=False, default=str),
                    pnl,
                ),
            )
        self.last[key] = fingerprint
        row = dict(
            at=now, kind=kind, symbol=symbol, model=model, reason=reason, pnl=pnl
        )
        self.log.emit(logging.LogRecord("jarvis", 20, "", 0, json.dumps(row), (), None))
        if notify:
            self.alerts.push(
                "Trading_jarvis • "
                + self.cfg.mode
                + " • "
                + self.key[:6]
                + "\n"
                + kind
                + " "
                + symbol
                + " "
                + strategy_name(model)
                + "\n"
                + reason
            )

    def note(self, kind, title, body):
        if kind not in ("Strategy", "Review", "Daily") or not (
            0 < len(title.strip()) <= 150 and 0 < len(body.strip()) <= 16000
        ):
            raise ValueError("Enter a title and a note")
        with self.lock, self.db:
            self.db.execute(
                "insert into notes(at,kind,title,body) values(?,?,?,?)",
                (time.time(), kind, title, body),
            )

    def query(self, table="events", q="", detail=0):
        assert table in ("events", "notes")
        fields = (
            "id,at,kind,symbol,model,strategy_name(model) as model_name,session,reason,pnl" if table == "events" else "*"
        )
        query = (
            "kind||' '||symbol||' '||model||' '||strategy_name(model)||' '||reason"
            if table == "events"
            else "kind||' '||title||' '||body"
        )
        with self.lock:
            c = self.db.cursor()
            c.row_factory = sqlite3.Row
            if detail:
                return [
                    dict(x)
                    for x in c.execute(
                        "select * from events where id=?", (int(detail),)
                    )
                ]
            return [
                dict(x)
                for x in c.execute(
                    f"select {fields} from {table} where {query} like ? order by id desc limit 150",
                    ("%" + q[:200] + "%",),
                )
            ]

    def trades(self):
        """Pair reconciled broker fills with Jarvis verification times, per account."""
        reasons = {
            0: "Desktop",
            1: "Mobile",
            2: "Web",
            3: "Expert",
            4: "Stop loss",
            5: "Take profit",
            6: "Stop out",
        }
        times = {}
        with self.lock:
            records = self.records()
            for key, kind, at in self.db.execute(
                """select json_extract(context,'$.plan.signal_id'),kind,min(at)
                   from events where kind in ('fill','closed') and json_valid(context)
                   group by 1,2"""
            ):
                times[key, kind] = at
        rows = []
        for key, r in records.items():
            res = r.get("reconciliation") or {}
            deals = res.get("deals") or []
            entries = [d for d in deals if d.get("entry") == 0]
            if not entries:
                continue
            exits = [d for d in deals if d.get("entry") in (1, 3)]
            last = max(
                exits,
                key=lambda d: d.get("time_msc") or d.get("time", 0) * 1000,
                default={},
            )
            closed = bool(
                r.get("closed") and res.get("status") == "CLOSED_VERIFIED" and exits
            )
            live = (res.get("positions") or [{}])[0]
            levels = live or r.get("manual_levels") or {}
            plan = r.get("plan") or {}
            mode = r.get("execution_mode") or plan.get("entry_kind") or ""
            rows.append(
                {
                    "ticket": r.get("ticket") or entries[0].get("position_id"),
                    "symbol": plan.get("symbol"),
                    "model": strategy_name(plan.get("model"), plan.get("name")),
                    "entry_condition": plan.get("entry_condition", ""),
                    "source": "Manual"
                    if mode == "attention-manual" or mode.startswith("user-initiated")
                    else "Auto"
                    if mode in ("automatic-confirmed", "demo-complete")
                    else mode,
                    "side": "BUY" if entries[0].get("type") == 0 else "SELL",
                    "status": "Closed"
                    if closed
                    else "Open"
                    if live and res.get("status") in ("OPEN_PROTECTED", "OPEN_MANUAL_ONLY")
                    else "Verify",
                    "volume": res.get("filled_volume") or live.get("volume"),
                    "entry": res.get("entry_vwap") or live.get("price_open"),
                    "sl": levels.get("sl", r.get("verified_sl", plan.get("sl"))),
                    "tp": levels.get("tp", r.get("verified_tp", plan.get("tp"))),
                    "exit": res.get("exit_vwap") if closed else None,
                    "reason": reasons.get(last.get("reason"), "Other")
                    if closed
                    else None,
                    "deal": last.get("ticket") if closed else None,
                    "pnl": res.get("recorded_net_pnl_usd") if closed else None,
                    "opened": times.get((key, "fill")),
                    "closed": times.get((key, "closed")) if closed else None,
                }
            )
        owned = {x["ticket"] for x in rows}
        with self.lock:
            rows.extend(json.loads(raw) for pid,raw in self.db.execute(
                "select position,payload from external_trades") if pid not in owned)
            archived = {ticket for ticket, in self.db.execute("select ticket from journal_archive")}
        for row in rows:
            row["archived"] = row["status"] == "Closed" and row["ticket"] in archived
        return sorted(rows, key=lambda x: x["closed"] or x["opened"] or 0, reverse=True)

    def archive_trade(self, ticket, archived):
        """Change journal visibility only. Keep reconciliation and history intact."""
        if type(ticket) is not int or not 0 < ticket < 2**63 or type(archived) is not bool:
            raise ValueError("Invalid journal request")
        with self.lock:
            if not any(r["ticket"] == ticket and r["status"] == "Closed" for r in self.trades()):
                raise ValueError("Only verified closed trades can be archived or restored")
            with self.db:
                self.db.execute("insert or ignore into journal_archive values(?)" if archived else
                                "delete from journal_archive where ticket=?", (ticket,))

    def analytics(self):
        with self.lock:
            return {
                k: list(
                    self.db.execute(
                        f"select {'strategy_name(model)' if k == 'model' else k},count(*),sum(pnl>0),round(sum(pnl),2),round(avg(pnl),2) from events where pnl is not null and kind='closed' group by {k}"
                    )
                )
                for k in ("symbol", "model", "session")
            }

    def records(self):
        with self.lock:
            records = {k: json.loads(v) for k, v in self.db.execute("select id,payload from intents")}
            # Recover legacy labels from the exact account-local fill, never today's scanner.
            pending = {k for k, r in records.items()
                       if (p := r.get("plan") or {}).get("model") == "mtf_liquidity_sd"
                       and not p.get("entry_condition") and str(p.get("signal_key")).startswith("retest:")}
            if pending and not hasattr(self, "_prior_conditions"):
                self._prior_conditions = {}
                for (raw,) in self.db.execute(
                    "select context from events where kind='fill' and model='mtf_liquidity_sd' and json_valid(context)"
                ):
                    ctx = json.loads(raw) or {}
                    plan = ctx.get("plan") or {}
                    for card in ctx.get("models") or []:
                        if (card.get("key") == plan.get("signal_key")
                                and card.get("signal_t") == plan.get("signal_t")
                                and entry_condition(card)):
                            self._prior_conditions[plan.get("signal_id")] = entry_condition(card)
            for k in pending:
                if k in self._prior_conditions:
                    records[k]["plan"]["entry_condition"] = self._prior_conditions[k]
            return records

    def save(self, key, rec, new=False):
        raw = json.dumps(rec, allow_nan=False)
        with self.lock, self.db:
            if new:
                self.db.execute(
                    "insert into intents(id,payload) values(?,?)", (key, raw)
                )
            elif (
                self.db.execute(
                    "update intents set payload=? where id=?", (raw, key)
                ).rowcount
                != 1
            ):
                raise RuntimeError("Missing intent")
