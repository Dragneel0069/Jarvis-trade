import csv, io, math, random, threading, re
from datetime import datetime, timezone
from typing import NamedTuple


class Bar(NamedTuple):
    t: int
    o: float
    h: float
    l: float
    c: float
    v: float
    spread: float = 0.0


PAIRS = dict(
    EURUSD="GBPUSD",
    GBPUSD="EURUSD",
    XAUUSD="XAGUSD",
    XAGUSD="XAUUSD",
    BTCUSD="ETHUSD",
    ETHUSD="BTCUSD",
    DXY="EURUSD",
)
BASE = dict(
    EURUSD=1.08, GBPUSD=1.28, XAUUSD=3280, XAGUSD=39, BTCUSD=90000, ETHUSD=3400, DXY=102
)
lock = threading.Lock()


def resolve(names, key):
    keys = [key, "USDX"] if key == "DXY" else [key]
    matches = [
        n for n in names if any(k in re.sub("[^A-Z]", "", n.upper()) for k in keys)
    ]
    return min(matches, key=lambda n: (n.upper() not in keys, len(n), n), default=None)


def csvbars(data):
    stream = io.StringIO(data.strip().lstrip("\ufeff"))
    reader = csv.DictReader(
        stream, delimiter="\t" if "\t" in data.splitlines()[0] else ","
    )
    out = []
    for row in reader:
        x = {k.strip("<> ").lower(): v for k, v in row.items()}
        stamp = (x.get("date", "") + " " + x["time"]).strip()
        if stamp.isdigit():
            t = int(stamp)
        else:
            dt = datetime.fromisoformat(
                stamp.replace(".", "-", 2) if stamp[4] == "." else stamp
            )
            t = int((dt if dt.tzinfo else dt.replace(tzinfo=timezone.utc)).timestamp())
        b = Bar(
            t,
            *[float(x[k]) for k in ("open", "high", "low", "close")],
            float(x.get("tickvol") or x.get("tick_volume") or x.get("volume") or 0),
            float(x.get("spread_price") or 0),
        )
        if not (
            0 < t < 4102444800
            and t % 300 == 0
            and (not out or t > out[-1].t)
            and all(math.isfinite(a) and abs(a) < 1e14 for a in b[1:])
            and 0 < b.l <= min(b.o, b.c) <= max(b.o, b.c) <= b.h
            and min(b.v, b.spread) >= 0
        ):
            raise ValueError("Invalid M5 row")
        out.append(b)
    if not 100 <= len(out) <= 30000:
        raise ValueError("100–30000 closed M5 bars required")
    return out


def replay(symbol, n=7200, seed=39):
    rng = random.Random(seed)
    p = base = BASE[symbol]
    out = []
    for i in range(n):
        vol = base * 0.0008 * (0.5 if i % 288 < 84 else 1)
        q = p + vol * (rng.gauss(0, 1) + 0.28 * math.sin(i / 70))
        out.append(
            Bar(
                1767225600 + i * 300,
                p,
                max(q, p) + rng.random() * vol,
                min(q, p) - rng.random() * vol,
                q,
                rng.randrange(50, 300),
                base * rng.uniform(0.00003, 0.00014),
            )
        )
        p = q
    return out


def load(cfg):
    symbol = cfg["symbol"]
    pip = 0.0001 if symbol in ("EURUSD", "GBPUSD") else 0.01
    inverse = symbol == "DXY" or (cfg.get("inverse") and symbol in ("EURUSD", "XAUUSD"))
    twin = "DXY" if inverse and symbol != "DXY" else PAIRS[symbol]
    info = dict(
        symbol=symbol,
        pip=pip,
        tick=pip / 10,
        point=pip / 10,
        spread=0,
        lotMin=0.01,
        lotStep=0.01,
        twin=twin,
        inverse=bool(inverse),
        online=False,
        source="Replay",
        offset=0,
    )
    if cfg.get("source") == "CSV":
        info.update(source="CSV")
        return csvbars(cfg["csv"]), [], info
    n = min(30000, max(600, int(cfg.get("bars", 7200))))
    return replay(symbol, n), replay(twin, n, 40), info
