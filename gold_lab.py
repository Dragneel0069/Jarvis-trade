"""Multi-asset paper lab. Inputs use UTC seconds and bar opening times."""

import itertools
import json
import math
import threading
from datetime import datetime, timedelta, timezone
from pathlib import Path
from statistics import mean

IST = timezone(timedelta(hours=5, minutes=30))
STEP = 300
SLIP = 0.10
THRESHOLD = 0.52


def start(t):
    return int(
        datetime.fromtimestamp(t, IST)
        .replace(hour=9, minute=15, second=0, microsecond=0)
        .timestamp()
    )


def date(t):
    return datetime.fromtimestamp(t, IST).date().isoformat()


def validate(rows, opening=None):
    if not 1 <= len(rows) <= 73:
        raise ValueError("Expected a single M5 session")
    if opening is None:
        opening = start(rows[0]["time"])
    for i, r in enumerate(rows):
        if r["time"] != opening + i * STEP:
            raise ValueError("Missing, duplicate or misaligned M5 candle")
        values = [r[k] for k in ("open", "high", "low", "close")]
        if (
            not all(math.isfinite(v) and v > 0 for v in values)
            or max(values) != r["high"]
            or min(values) != r["low"]
        ):
            raise ValueError("Invalid OHLC")
        if "bid" in r and not 0 < r["bid"] <= r["ask"] < math.inf:
            raise ValueError("Invalid quote")


def regime(closes):
    moves = [abs(b - a) for a, b in itertools.pairwise(closes)]
    if len(moves) >= 3 and moves[-1] > 3 * mean(moves[:-1]):
        return "shock"
    if moves and abs(closes[-1] - closes[0]) > 0.55 * sum(moves):
        return "trend"
    return "range"


def probability(weights, x):
    z = sum(w * v for w, v in zip(weights, x, strict=True))
    return 1 / (1 + math.exp(-max(-30, min(30, z))))


def fit(samples):
    """Batch logistic regression with an L2 penalty, deterministic initialization."""
    w = [0.0] * len(samples[0][0])
    for _ in range(100):
        gradient = [0.0] * len(w)
        for x, y in samples:
            error = y - probability(w, x)
            for j, v in enumerate(x):
                gradient[j] += error * v
        for j in range(len(w)):
            w[j] += 0.5 * (gradient[j] / len(samples) - 0.01 * w[j])
    return w


def select(signals, correlations):
    ranked = sorted((s for s in signals if s[2] >= THRESHOLD), key=lambda s: -s[2])
    if len({side for _, side, _ in ranked}) > 1:
        return []
    keep = []
    for key, _, _ in ranked:
        if all(
            abs(correlations.get(f"{min(key, k)}:{max(key, k)}", 1)) < 0.8 for k in keep
        ):
            keep.append(key)
    return keep


def drift(pnl):
    return (
        len(pnl) >= 20 and sum(pnl[-10:]) < 0 and mean(pnl[-10:]) < mean(pnl[-20:-10])
    )


def risk(spread, market, pnl, stopped):
    if stopped:
        return "Emergency stop"
    if not 0 <= spread <= 0.5:
        return "Spread limit"
    if market == "shock":
        return "Volatility shock"
    if sum(pnl) <= -100 or sum(pnl[-5:]) <= -60:
        return "Loss limit"
    if drift(pnl):
        return "Drift pause"
    return None


def opportunities(bars):
    """First qualifying close for each recipe. Index is next opening quote."""
    from gold_rules import votes

    first = {}
    for i, row in enumerate(votes(bars[:71]), 1):
        for key, side in row.items():
            if side:
                first.setdefault(key, (i, side))
    return first


def features(bars, key, side, spread):
    from gold_rules import RECIPES

    closes = [b["close"] for b in bars[-12:]]
    market = regime(closes)
    momentum = side * (closes[-1] / closes[0] - 1) * 100
    return [
        1,
        side,
        min(spread, 1),
        len(bars) / 72,
        max(-2, min(2, momentum)),
        int(market == "trend"),
        *[int(k == key) for k in RECIPES],
    ]


def tick(book, snap, model, stopped=False, first=None):
    rows = snap["bars"]
    opening = rows[0]["time"] if rows else None
    validate(rows, opening)
    t = snap["time"]
    window = opening - (opening - 13500) % 21600
    day = date(t)
    n = len(rows)
    bid, ask = snap["bid"], snap["ask"]
    if (
        not 0 < bid <= ask < math.inf
        or opening % STEP
        or n != (t - opening) // STEP
        or t >= window + 21600 + STEP
    ):
        raise ValueError("Invalid quote or stale bars")
    if day <= model["until"]:
        raise ValueError("Session overlaps training data")
    if t < book.get("time", 0):
        raise ValueError("Out of order tick")
    market = regime([r["close"] for r in rows[-12:]])
    book.update(time=t, regime=market, spread=ask - bid)
    trades = book.setdefault("trades", [])
    pnl = [r["net"] for r in trades]
    position = book.get("position")
    if position:
        if snap["symbol"] != position["symbol"]:
            raise ValueError("Paper contract changed")
        side = position["side"]
        price = (bid if side > 0 else ask) - side * SLIP
        net = round(side * (price - position["entry"]), 4)
        book["mark"] = net
        if (
            t >= window + 21600
            or position.get("window") != window
            or stopped
            or net <= -25
        ):
            trades.append(dict(**position, exit=price, closed=t, net=net))
            book.update(position=None, mark=None, decision="Paper exit", done=window)
        return
    if book.get("done") == window:
        return
    if book.get("bar") == rows[-1]["time"]:
        return
    book.update(bar=rows[-1]["time"], scores=[], selected=[])
    if t >= window + 21600 or t - opening - n * STEP > 45:
        book["decision"] = "Outside entry window"
        return
    if first is None:
        first = opportunities(rows)
    signals = []
    for key, (index, side) in first.items():
        if index == n:
            p = probability(model["weights"], features(rows, key, side, ask - bid))
            signals.append((key, side, p))
    keep = select(signals, model["correlations"])
    book.update(scores=signals, selected=keep)
    block = risk(ask - bid, market, pnl, stopped)
    if block or not keep:
        book["decision"] = block or (
            "Filtered or conflicting" if signals else "No new signal"
        )
        return
    side = next(s for k, s, p in signals if k == keep[0])
    book.update(
        decision="Paper position open",
        position={
            "day": day,
            "window": window,
            "opened": t,
            "symbol": snap["symbol"],
            "side": side,
            "entry": (ask if side > 0 else bid) + side * SLIP,
            "recipes": keep,
            "model": model["version"],
        },
    )


def eligible(model):
    result = model["filtered"]
    return (
        model["training_days"] >= 100
        and model["test_days"] >= 30
        and result["trades"] >= 20
        and result["stress"] > 0
        and result["net"] > model["baseline"]["net"]
        and not result["drift"]
    )


def version(model):
    import hashlib

    payload = json.dumps(
        model | {"version": "evaluation"}, sort_keys=True, allow_nan=False
    )
    return hashlib.sha256(payload.encode()).hexdigest()[:16]


class Desk:
    """Single scanner writer. Readers only see completed report snapshots."""

    def __init__(self, root):
        self.lock = threading.RLock()
        self.root = Path(root)
        self.key = None
        self.report = {}
        self.model = None
        self.error = "Waiting for verified MT5 data"

    def load(self, key):
        import hashlib

        from gold_rules import RECIPES

        self.key = None
        self.report = {}
        self.error = "Waiting for verified MT5 data"
        path = self.root / "gold_model.json"
        self.approved = path.exists()
        if not self.approved:
            path = Path(__file__).with_name("gold_candidate.json")
        self.model = json.loads(path.read_text())
        if (
            self.model["recipes"] != list(RECIPES)
            or len(self.model["weights"]) != 16
            or not all(map(math.isfinite, self.model["weights"]))
            or self.model["version"] != version(self.model)
            or self.model["eligible"] != eligible(self.model)
            or (self.approved and not self.model["eligible"])
        ):
            raise ValueError("Invalid paper model")
        self.path = (
            self.root
            / "gold_paper"
            / (hashlib.sha256(key.encode()).hexdigest() + ".json")
        )
        self.book = json.loads(self.path.read_text()) if self.path.exists() else {}
        self.key = key

    def update(self, key, snap, stopped):
        with self.lock:
            self._update(key, snap, stopped)

    def _update(self, key, snap, stopped):
        if key != self.key:
            self.load(key)
        model = self.model
        if date(snap["time"]) <= model["test_end"]:
            raise ValueError("Live session overlaps model validation")
        book = self.book.copy()
        book["trades"] = list(book.get("trades", []))
        tick(book, snap, model, stopped or not self.approved)
        if not self.approved:
            book["decision"] = "Observation only · validation failed"
        # Persist position transitions before publishing. Restart cannot duplicate an open.
        if self.book.get("position") != book.get("position"):
            self.path.parent.mkdir(parents=True, exist_ok=True)
            tmp = self.path.with_suffix(".tmp")
            tmp.write_text(json.dumps(book, allow_nan=False))
            tmp.replace(self.path)
        self.book = book
        pnl = [r["net"] for r in book["trades"]]
        self.report = dict(
            book,
            net=sum(pnl),
            drift=drift(pnl),
            trades=book["trades"][-10:],
            count=len(pnl),
            position=book.get("position"),
            symbol=snap["symbol"],
        )
        self.error = ""

    def view(self, key, now):
        with self.lock:
            return self._view(key, now)

    def _view(self, key, now):
        from gold_rules import RECIPES

        current = key == self.key
        report = self.report if current else {}
        feed = "DISCONNECTED"
        if current and not self.error:
            feed = "LIVE" if 0 <= now - report["time"] <= 45 else "STALE"
        model = self.model or json.loads(
            Path(__file__).with_name("gold_candidate.json").read_text()
        )
        return dict(
            report,
            feed=feed,
            reason=self.error if current or self.key is None else "Account changed",
            mode="PAPER" if current and self.approved else "OBSERVE",
            recipes=list(RECIPES.items()),
            validation={
                k: model[k]
                for k in (
                    "diagnostics",
                    "filtered",
                    "baseline",
                    "version",
                    "test_days",
                    "test_end",
                    "eligible",
                )
            },
        )
