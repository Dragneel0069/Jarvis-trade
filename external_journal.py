"""Read-only MT5 history import. Never add an execution intent or claim ownership."""
from collections import defaultdict
from datetime import datetime, timezone
import json
import logging
import time

from safety import finite, human_origin


def clock_shift(state):
    # Elefin reports server wall time as epoch seconds. Use fresh ticks only.
    deltas = [(row.get("quote") or {}).get("clock_delta")
              for row in state.get("symbols", {}).values() if row.get("live")]
    offsets = [round(d / 900) * 900 for d in deltas if finite(d)
               and abs(d) <= 50460 and abs(d - round(d / 900) * 900) <= 60]
    return max(set(offsets), key=offsets.count) if offsets else None


def summarize(fills, live, currency):
    entries = [x for x in fills if x["entry"] == 0]
    exits = [x for x in fills if x["entry"] in (1, 3)]
    first, last = entries[0], exits[-1] if exits else None
    def average(parts):
        return round(sum(x["price"] * x["volume"] for x in parts)
                     / sum(x["volume"] for x in parts), 10) if parts else None
    volume = round(sum(x["volume"] for x in entries), 10)
    remaining = round(volume - sum(x["volume"] for x in exits), 10)
    consistent = all(x["entry"] in (0, 1, 3) and x["symbol"] == first["symbol"]
                     and x["type"] == (first["type"] if x["entry"] == 0 else 1-first["type"])
                     for x in fills)
    closed = consistent and remaining == 0 and last is not None and live is None
    opened = consistent and live is not None and abs(live["volume"] - remaining) < 1e-9
    reason = {0:"Desktop", 1:"Mobile", 2:"Web", 3:"Expert", 4:"Stop loss",
              5:"Take profit", 6:"Stop out"}.get(last["reason"], "Other") if last else None
    return dict(ticket=first["position_id"], symbol=first["symbol"], model="Direct MT5 / Elefin",
                source="Manual", side="BUY" if first["type"] == 0 else "SELL",
                status="Closed" if closed else "Open" if opened else "Verify",
                volume=volume, remaining=remaining, entry=average(entries), exit=average(exits),
                opened=first["at"], closed=last["at"] if closed else None,
                partialAt=last["at"] if opened and last else None, currency=currency,
                reason=reason, deal=last["ticket"] if last else None,
                sl=(live or {}).get("sl"), tp=(live or {}).get("tp"),
                pnl=round(sum(x["net"] for x in fills), 8) if exits and consistent else None)


class ManualHistory:
    def __init__(self):
        self.last = self.next_poll = self.full = 0
        self.shift = None
        self.status = "Waiting for MT5 history"

    def poll(self, session, state):
        now = time.monotonic()
        if now < self.next_poll:
            return
        self.next_poll = now + 5
        try:
            self.sync(session, state)
        except Exception as exc:
            self.status = "MT5 history unavailable. Retrying automatically."
            logging.warning("Manual journal sync deferred (%s)", type(exc).__name__)

    def sync(self, session, state):
        session.check_source()
        now = time.time()
        full = not self.last or now - self.full >= 3600 or self.shift is None
        shift = clock_shift(state)
        if shift is not None:
            self.shift = shift
        start = 0 if full else self.last + (self.shift - 600 if self.shift is not None else -90000)
        mt, db = session.mt, session.db
        history = mt.history_deals_get(datetime.fromtimestamp(start, timezone.utc),
                                       datetime.fromtimestamp(now+86400, timezone.utc))
        if history is None:
            raise ValueError("History unavailable")
        currency = mt.account_info().currency
        current = {p["identifier"]:p for p in session.live}
        groups = defaultdict(list)
        for x in history:
            if x.type in (0,1) and getattr(x, "position_id", 0) > 0:
                groups[x.position_id].append(x)
        owned = {r.get("identifier") or r.get("ticket") for r in session.rec.values()}
        with db.lock:
            tracked = dict(db.db.execute("select position,payload from external_trades"))
        work = {}
        for pid, raw in tracked.items():
            if json.loads(raw)["status"] != "Closed":
                groups.setdefault(pid, [])
        for pid, group in groups.items():
            if pid in owned:
                continue
            if not full and pid not in tracked and not any(human_origin(x) for x in group):
                continue
            if not full and pid in tracked and json.loads(tracked[pid])["status"] == "Closed":
                continue
            if not full or not group:
                group = mt.history_deals_get(position=pid)
                if not group:
                    raise ValueError("Incomplete position history")
                group = [x for x in group if x.type in (0,1) and x.position_id == pid]
            group = sorted(group, key=lambda x:(x.time_msc,x.ticket))
            if not group or group[0].entry != 0 or not human_origin(group[0]):
                continue
            if not all(human_origin(x) for x in group if x.entry == 0):
                continue
            work[pid] = group
        session.check_source()
        with db.lock, db.db as con:
            if self.shift is not None:
                for deal, raw in con.execute("select deal,payload from external_fills where json_extract(payload,'$.offset') is null").fetchall():
                    f = json.loads(raw)
                    f.update(offset=self.shift, at=f["time_msc"]/1000+self.shift)
                    corrected = json.dumps(f,allow_nan=False)
                    con.execute("update external_fills set payload=? where deal=?", (corrected,deal))
                    con.execute("update events set at=?,context=? where kind in ('manual entry','manual exit') and context=?", (f["at"],corrected,raw))
            for pid, group in work.items():
                for x in group:
                    if not all(finite(v) for v in (x.price, x.volume, x.profit, x.commission, x.swap, x.fee)) or x.volume <= 0:
                        raise ValueError("Incomplete execution data")
                    f = {k:getattr(x,k) for k in ("ticket","position_id","symbol","volume","price",
                         "type","entry","reason","time_msc","profit","commission","swap","fee")}
                    f.update(at=x.time_msc/1000+(self.shift or 0), offset=self.shift,
                             net=round(x.profit+x.commission+x.swap+x.fee,8))
                    raw = json.dumps(f, allow_nan=False)
                    if con.execute("insert or ignore into external_fills values(?,?,?)",
                                   (x.ticket,pid,raw)).rowcount:
                        kind = "manual entry" if x.entry == 0 else "manual exit"
                        reason = f"Position #{pid} / deal #{x.ticket} / {x.volume:g} lot @ {x.price}"
                        con.execute("insert into events(at,kind,symbol,model,session,reason,context,pnl) values(?,?,?,?,?,?,?,?)",
                                    (f["at"],kind,x.symbol,"Direct MT5","",reason,raw,f["net"]))
                fills = [json.loads(v) for (v,) in con.execute(
                    "select payload from external_fills where position=? order by json_extract(payload,'$.time_msc'),deal", (pid,))]
                row = summarize(fills, current.get(pid), currency)
                old = json.loads(tracked.get(pid,"{}"))
                if pid not in current:
                    for k in ("sl","tp"):
                        row[k] = old.get(k)
                raw = json.dumps(row, allow_nan=False)
                if raw != tracked.get(pid):
                    con.execute("insert or replace into external_trades values(?,?)", (pid,raw))
            session.check_source()
        self.last = now
        if full:
            self.full = now
        self.status = "Direct MT5 history synced" if self.shift is not None else "Direct history synced. Broker clock offset unverified."
