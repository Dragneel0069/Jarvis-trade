from datetime import datetime
from zoneinfo import ZoneInfo
from bisect import bisect_right

from collections import defaultdict
from dataclasses import dataclass
from playbook.feed import Bar

LONDON = ZoneInfo("Europe/London")
NEW_YORK = ZoneInfo("America/New_York")


def session_clock(t):
    london = datetime.fromtimestamp(t, LONDON)
    ny = datetime.fromtimestamp(t, NEW_YORK)
    return (london.hour * 60 + london.minute - 480, ny.hour * 60 + ny.minute - 570)


NAMES = [
    "MMBM / MMSM",
    "Sweep + iFVG / Breaker",
    "Wyckoff + SMT",
    "London ORB",
    None,  # retired ID 5
    None,  # retired ID 6
    None,  # retired ID 7
]


def signed(bs, d):
    return (
        bs if d == 1 else [Bar(b.t, -b.o, -b.l, -b.h, -b.c, b.v, b.spread) for b in bs]
    )


def aggregate(bs, seconds):
    groups = defaultdict(list)
    for b in bs:
        groups[b.t // seconds * seconds].append(b)
    return [
        Bar(
            t,
            g[0].o,
            max(b.h for b in g),
            min(b.l for b in g),
            g[-1].c,
            sum(b.v for b in g),
            g[-1].spread,
        )
        for t, g in groups.items()
        if t + seconds <= bs[-1].t + 300
        and (len(g) == seconds // 300 or seconds == 86400 and len(g) >= 220)
    ]


def indicators(bs):
    result = []
    tr = plus = minus = gain = loss = adx = 0
    fast = slow = bs[0].c if bs else 0
    for i, b in enumerate(bs):
        p = bs[max(0, i - 1)]
        up, down = b.h - p.h, p.l - b.l
        delta = b.c - p.c
        k = 1 / min(14, i + 1)
        tr += k * (max(b.h, p.c) - min(b.l, p.c) - tr)
        plus += k * ((up if up > max(0, down) else 0) - plus)
        minus += k * ((down if down > max(0, up) else 0) - minus)
        gain += k * (max(delta, 0) - gain)
        loss += k * (max(-delta, 0) - loss)
        dx = 100 * abs(plus - minus) / (plus + minus or 1)
        adx += k * (dx - adx)
        fast += (b.c - fast) * 2 / 21
        slow += (b.c - slow) * 2 / 51
        result.append(
            (tr, fast, slow, adx, 100 * gain / (gain + loss) if gain + loss else 50)
        )
    return result


def pivot(bs, i, L, R):
    j = i - R
    if j < L:
        return False, False
    near = bs[j - L : j] + bs[j + 1 : i + 1]
    return bs[j].h > max(x.h for x in near), bs[j].l < min(x.l for x in near)


@dataclass
class Zone:
    kind: str
    lo: float
    hi: float
    born: int
    spent: bool = False
    used: bool = False
    tapped: int = -100
    tf: int = 300

    def touch(self, b):
        return b.l <= self.hi and b.h >= self.lo


def gap(bs, i, a, f=1):
    if i >= 2 and bs[i].l > bs[i - 2].h and bs[i].l - bs[i - 2].h >= 0.15 * a * f:
        return Zone("FVG", bs[i - 2].h, bs[i].l, i)


class Frame:
    def __init__(self, bs, sec, L, R, f):
        self.bs = bs
        self.ends = [b.t + sec for b in bs]
        self.rows = []
        self.zones = defaultdict(list)
        highs = []
        lows = []
        for i, (b, (a, fast, slow, adx, rsi)) in enumerate(zip(bs, indicators(bs))):
            h, l = pivot(bs, i, L, R)
            if h:
                highs.append(bs[i - R].h)
            if l:
                lows.append(bs[i - R].l)
            trend = (
                len(highs) > 1
                and len(lows) > 1
                and highs[-1] > highs[-2]
                and lows[-1] > lows[-2]
            )
            self.rows.append((a, fast > slow, trend))
            z = gap(bs, i, a, f)
            if z:
                self.zones[self.ends[i]].append(z)
            if highs and bs[i - 1].c <= highs[-1] < b.c and b.c - b.o >= 0.7 * a * f:
                ob = next(
                    (v for v in reversed(bs[max(0, i - 10) : i]) if v.c < v.o), None
                )
                if ob:
                    self.zones[self.ends[i]].append(Zone("OB", ob.l, ob.h, i))

    def at(self, t):
        i = bisect_right(self.ends, t) - 1
        return self.rows[i] if i >= 0 else (0, False, False)


def smt(twin, prior, t, extreme, inv=False):
    if not twin:
        return "Offline"
    if not prior or extreme >= prior[1]:
        return "No"

    def edge(stamp):
        rows = [twin.get(stamp + 300 * k) for k in range(-3, 4)]
        return min(v.l for v in rows) if all(rows) else None

    base, now = edge(prior[0]), edge(t)
    if base is None or now is None:
        return "Offline"
    return "Confirmed" if now > base or inv and now == base else "No"


def locked(cfg, t, k):
    if k == 4 and cfg.get("allowTrend", True):
        return False
    return (
        bool(cfg.get("manualNews"))
        or any(start <= t <= stop for start, stop in cfg.get("locks", []))
        or any(abs(t - x) <= 1800 for x in cfg.get("news", []))
    )


def gate(t, location, sweep, shift, cfg):
    m = t % 86400 // 60
    score = sum(
        [
            bool(location),
            bool(cfg.get("bypass")) or 420 <= m < 540 or 750 <= m < 900,
            sweep,
            shift,
        ]
    )
    return score if sweep and shift and score >= 3 else 0


def partial(lots, minimum=0.01, step=0.01):
    q = round(int((lots * 0.5 + 1e-10) / step) * step, 8)
    return q if q >= minimum and q >= 0.3 * lots and lots - q >= minimum - 1e-10 else 0


def manage(p, b, bos=None, opposing=False):
    # All prices and bars here are signed. Stops take precedence on ambiguous bars.
    if p.get("exit"):
        return
    sl = p["trail"]

    def close(price, why):
        p.update(exit=why, fill=price)

    if b.l <= sl:
        return close(min(sl, b.o), "Trailing SL" if p["stage"] else "Initial SL")
    if not p["stage"] and p["distal"] is not None and b.c < p["distal"]:
        return close(b.c, "HARD EXIT — DISTAL ZONE INVALIDATED")
    if p["tp1"] is not None and not p["stage"] and b.h >= p["tp1"]:
        p.update(
            stage=1,
            trail=p["entry"],
            alert="TAKE 30-50% PARTIALS & MOVE SL TO BREAKEVEN"
            if p["part"]
            else "MOVE SL TO BREAKEVEN • No split",
        )
    if p["tp"] is not None and b.h >= p["tp"]:
        return close(p["tp"], "Final TP")
    if p.get("k") == 4:
        return
    if opposing:
        return close(b.c, "HARD EXIT — OPPOSING CHoCH")
    if p["stage"] and bos is not None and p["trail"] < bos < b.c:
        p.update(stage=p["stage"] + 1, trail=bos)


def outcome(p, price):
    q = p["part"] if p["stage"] else 0
    return (
        (price - p["entry"]) * (1 - q) + ((p["tp1"] or p["entry"]) - p["entry"]) * q
    ) / p["risk"]


def orb_trend_at(hourly):
    from engine import structure

    bars = [dict(t=b.t, end=b.t+3600, o=b.o, h=b.h, l=b.l, c=b.c)
            for b in hourly]
    closes = [b["end"] for b in bars]
    directions = {}

    def direction_at(t):
        n = bisect_right(closes, t)
        if n not in directions:
            directions[n] = structure(bars[max(0, n-500):n])["d"]
        return directions[n]

    return direction_at


def analyze(bars, twin, info, cfg, f=1, forming=False, *, orb_trend_filter=True):
    bs = bars[:-1] if forming else bars
    L, R = [min(10, max(1, int(cfg.get(k, 3)))) for k in ("left", "right")]
    enabled = set(cfg.get("enabled", (1, 2, 3, 4)))
    frames = {s: aggregate(bs, s) for s in (900, 3600, 14400, 86400)}
    frames[300] = bs
    orb_direction = orb_trend_at(frames[3600]) if 4 in enabled and orb_trend_filter else None
    result = []
    for d in (1, -1):
        ctx = {s: Frame(signed(frames[s], d), s, L, R, f) for s in (3600, 14400, 86400)}
        tb = {b.t: b for b in signed(twin, -d if info.get("inverse") else d)}
        for sec, keys in [(300, {1, 2, 3}), (900, {4})]:
            use = enabled & keys
            if use:
                result.extend(
                    scan(
                        signed(frames[sec], d), sec, d, use, ctx, tb, info, cfg, L, R, f,
                        orb_direction=orb_direction if 4 in use else None,
                    )
                )
    return sorted(result, key=lambda p: (p["time"], p["k"], p["tf"], p["d"]))


def scan(bs, sec, d, use, ctx, twin, info, cfg, L, R, f, *, orb_direction=None):
    h1, h4, day = [ctx[s] for s in (3600, 14400, 86400)]
    history = []
    active = {}
    highs = []
    lows = []
    pools = []
    htf = []
    opposite = []
    fresh = []
    claimed = set()
    pending = []
    boxes = []
    sessions = {}
    opening = None
    levels = {}
    progress = {}
    lastloc = -100
    location = None
    orb = None
    prevday = -1

    lots = max(info.get("lotMin", 0.01), float(cfg.get("lots", 0.02)))
    split = partial(lots, info.get("lotMin", 0.01), info.get("lotStep", 0.01))

    def emit(
        k, sl, why, tp1=None, tp=None, distal=None, loc=False, status="—", **extra
    ):
        if k not in use or k in active or locked(cfg, end, k) or i < 14:
            return
        if k <= 3 and loc and i - loc.tapped >= 12:
            if k in (1, 3):
                return
            loc = None
        score = gate(b.t, loc, True, True, cfg) if k <= 3 else 0
        if k <= 3 and not score:
            return
        risk = b.c - sl
        if (
            risk <= 0
            or (tp is not None and tp <= b.c)
            or (tp1 is not None and tp1 <= b.c)
        ):
            return
        p = dict(
            k=k,
            d=d,
            tf=sec // 60,
            time=end,
            entry=b.c,
            sl=sl,
            trail=sl,
            distal=distal,
            tp1=tp1,
            tp=tp,
            risk=risk,
            stage=0,
            part=split / lots,
            partialLots=split,
            reason=why,
            score=score,
            smt=status,
            regime="Trending" if adx >= 22 else "Ranging",
            spread=b.spread,
            exit="",
            alert="",
            **extra,
        )
        if k <= 3:
            p["poi"] = [loc.tf, loc.kind, loc.born] if loc else None
            p["zone"] = w.get("zone")
            if k == 3:
                p["zone"] = ("Range", w["s"])
        active[k] = p
        history.append(p)

    for i, (b, (a, fast, slow, adx, rsi)) in enumerate(zip(bs, indicators(bs))):
        end = b.t + sec
        m = b.t % 86400 // 60
        prev = bs[max(i - 1, 0)]
        london, ny = session_clock(b.t)
        pad = max(info["tick"], b.spread)
        hi, lo = pivot(bs, i, L, R)
        if hi:
            highs.append((i - R, bs[i - R].h))
        if lo:
            low = bs[i - R].l
            equal = next(
                (
                    p
                    for j, p in reversed(lows[-24:])
                    if abs(low - p) <= max(0.25 * a, abs(low) * 0.0005)
                ),
                None,
            )
            if equal is not None:
                pools.append((min(low, equal), "EQL"))
            lows.append((i - R, low))
            pools.append((low, "Swing"))
        bos = bool(highs and prev.c <= highs[-1][1] < b.c)
        choch = bool(lows and prev.c >= lows[-1][1] > b.c)
        launch = lows[-1][1] if bos and lows and lows[-1][0] > highs[-1][0] else None
        for k, p in list(active.items()):
            previous = p["stage"]
            manage(
                p,
                b,
                launch,
                choch,
            )
            if p["stage"] and not previous:
                p["partialTime"] = end
            if p["exit"]:
                p.update(exitTime=end, gross=outcome(p, p["fill"]))
                del active[k]
        tday = b.t // 86400
        if tday != prevday:
            prevday = tday
            progress.clear()
            levels.clear()
            opening = orb = None
            orbDone = False
            di = bisect_right(day.ends, b.t)
            daily = day.bs[di - 1] if di else None
            if daily:
                pools.append((daily.l, "PDL"))
                htf = [z for z in htf if z.kind != "PDL"]
                htf.append(Zone("PDL", daily.l, daily.l, i, tf=86400))
        # All comparisons use signed prices. Present absolute prices in guide levels.
        if 4 in use:
            if london == 0:
                opening = b
            if opening and 0 <= london < 240:
                top = opening.h
                levels[4] = {
                    "Opening high": max(d * top, d * opening.l),
                    "Opening low": min(d * top, d * opening.l),
                }
                if london >= 15 and not orbDone:
                    breakout = b.c > top and b.h > prev.h and b.l > prev.l
                    progress.pop(4, None)
                    if orb or b.h > top or b.c > (opening.h + opening.l) / 2:
                        progress[4] = (4 if orb or b.h > top else 3, opening.t)
                    if orb and b.l <= top:
                        if b.c > top and b.c > b.o:
                            emit(
                                4,
                                opening.l - pad,
                                "Opening range retest",
                                tp=b.c + 2 * (b.c - opening.l + pad),
                            )
                        orbDone = True
                    elif not orb and breakout:
                        if cfg.get("orbRetest"):
                            orb = i
                        else:
                            emit(
                                4,
                                opening.l - pad,
                                "Opening range break",
                                tp=b.c + 2 * (b.c - opening.l + pad),
                            )
                            orbDone = True
                if orbDone:
                    progress.pop(4, None)
            else:
                progress.pop(4, None)
                levels.pop(4, None)
        if not use.intersection({1, 2, 3}):
            continue
        for tf, frame in ((3600, h1), (14400, h4)):
            for z in frame.zones.get(b.t, ()):
                z.tf = tf
                htf.append(z)
        for z in htf:
            if z.touch(b) or b.c < z.lo:
                z.spent = True
                if z.touch(b) and (b.c >= z.lo or z.kind == "PDL"):
                    z.tapped = i
                    lastloc = i
                    location = z
        htf = [z for z in htf if not z.spent]
        if location and location.kind != "PDL" and b.c < location.lo:
            location = None
        for start, stop in ((0, 420), (420, 540), (750, 900)):
            if start <= m < stop:
                sessions.setdefault((tday, start), []).append(b)
            if m == stop:
                rows = sessions.pop((tday, start), [])
                if len(rows) == (stop - start) // 5:
                    pools.append((min(x.l for x in rows), "Session"))
                    if start == 0:
                        boxes.append(
                            (i - 1, min(x.l for x in rows), max(x.h for x in rows))
                        )
        hits = [(p, label) for p, label in pools if b.l < p < b.c]
        pools = [v for v in pools[-80:] if v[0] <= b.l]
        if i >= 6:
            window = bs[i - 6 : i]
            floor = min(x.l for x in window)
            ceil = max(x.h for x in window)
            if ceil - floor <= 1.8 * a * f:
                boxes.append((i - 1, floor, ceil))
        if i >= 14:
            loc = (
                location
                if i - lastloc < 12 and location and not location.used
                else None
            )
            if hits:
                if 1 in use and loc:
                    for j, floor, ceil in reversed(boxes[-64:]):
                        hs = [(u, p) for u, p in highs[-24:] if u > j]
                        if (
                            len(hs) >= 2
                            and hs[-1][1] < hs[-2][1] < ceil
                            and min(x.c for x in bs[j + 1 : hs[-2][0] + 1]) < floor
                        ):
                            pending.append(
                                dict(
                                    k=1,
                                    s=i,
                                    ext=b.l,
                                    loc=loc,
                                    level=hs[-1][1],
                                    targets=[p for u, p in hs],
                                    oc=(floor, ceil),
                                )
                            )
                            break
                if 2 in use:
                    candidates = [z for z in opposite if 1 <= i - z.born <= 10]
                    if highs:
                        j, p = highs[-1]
                        v = bs[j]
                        if (
                            i - j <= 10
                            and v.c > v.o
                            and all(x.h < v.l for x in bs[j + R + 1 : i])
                        ):
                            candidates.append(Zone("Breaker", v.l, v.h, j))
                    candidates = [
                        z for z in candidates if (z.kind, z.born) not in claimed
                    ]
                    if candidates:
                        z = max(candidates, key=lambda x: x.born)
                        z.spent = True
                        claimed.add((z.kind, z.born))
                        pending.append(
                            dict(k=2, s=i, ext=b.l, loc=loc, z=z, zone=(z.kind, z.born))
                        )
            if 3 in use and loc and b.l < min(x.l for x in bs[i - 8 : i]):
                for n in range(min(24, i), 7, -1):
                    rng = bs[i - n : i]
                    floor = min(v.l for v in rng)
                    if b.l >= floor:
                        break
                    ceil = max(v.h for v in rng)
                    height = ceil - floor
                    tol = 0.15 * height
                    if (
                        height
                        and abs(rng[-1].c - rng[0].c) <= 0.6 * height
                        and sum(v.l <= floor + tol for v in rng) >= 2
                        and sum(v.h >= ceil - tol for v in rng) >= 2
                    ):
                        pending.append(
                            dict(
                                k=3,
                                s=i,
                                ext=b.l,
                                loc=loc,
                                floor=floor,
                                ceil=ceil,
                                height=height,
                                ex=i,
                                prior=(bs[lows[-1][0]].t, lows[-1][1])
                                if lows
                                else None,
                            )
                        )
                        break
        for z in opposite:
            if z.touch(b) or b.c > z.hi:
                z.spent = True
        opposite = [z for z in opposite if not z.spent and i - z.born < 10]
        if i >= 2 and bs[i - 2].l - b.h >= 0.15 * a * f and b.h < bs[i - 2].l:
            opposite.append(Zone("FVG", b.h, bs[i - 2].l, i))
        fresh = [
            z for z in fresh if i - z.born <= 12 and not z.touch(b) and b.c >= z.lo
        ]
        g = gap(bs, i, a, f)
        if g:
            fresh.append(g)
        for w in pending[:]:
            k, s, ext, loc = w["k"], w["s"], w["ext"], w["loc"]
            age = i - s
            if (
                age > 24
                or (loc and loc.used)
                or (loc and loc.kind != "PDL" and b.c < loc.lo)
            ):
                pending.remove(w)
                continue
            if b.l < ext and (k != 3 or "rec" in w):
                pending.remove(w)
                continue
            if k == 1:
                if "shift" not in w:
                    if age > 12:
                        pending.remove(w)
                        continue
                    if not (prev.c <= w["level"] < b.c and b.c - b.o >= a * 0.7 * f):
                        continue
                    peak = max(x.h for x in bs[s : i + 1])
                    mid = (peak + ext) / 2
                    ob = next(
                        (
                            j
                            for j in range(i - 1, max(-1, s - 3), -1)
                            if bs[j].c < bs[j].o
                        ),
                        None,
                    )
                    zs = [z for z in fresh if z.born >= s]
                    if ob is not None:
                        zs.append(Zone("OB", bs[ob].l, bs[ob].h, i))
                    zs = [
                        z
                        for z in zs
                        if z.lo <= mid
                        and z.hi > ext
                        and not z.spent
                        and (z.kind, z.born) not in claimed
                    ]
                    if not zs:
                        pending.remove(w)
                        continue
                    z = min(
                        zs,
                        key=lambda z: abs(
                            (z.hi + z.lo) / 2 - (peak - 0.7 * (peak - ext))
                        ),
                    )
                    z.spent = True
                    claimed.add((z.kind, z.born))
                    w.update(shift=i, z=z, mid=mid, zone=(z.kind, z.born))
                    continue
                z = w["z"]
                if b.c < z.lo or i - w["shift"] > 12:
                    pending.remove(w)
                    continue
                if not z.touch(b):
                    continue
                pending.remove(w)
                if not z.lo <= b.c <= min(w["mid"], z.hi):
                    continue
                target = w["oc"][1]
                tp1 = min(
                    (p for p in w["targets"] if b.c < p <= target),
                    default=min(target, b.c + 2 * (b.c - ext + pad)),
                )
                emit(
                    1,
                    ext - pad,
                    "CHoCH • " + z.kind,
                    tp1,
                    target,
                    z.lo,
                    loc,
                    ocHigh=w["oc"][1],
                    ocLow=w["oc"][0],
                    engineeredTargets=w["targets"],
                )
            elif k == 2:
                z = w["z"]
                aggressive = cfg.get("inversion") == "close"
                if "shift" not in w:
                    if age > 10:
                        pending.remove(w)
                        continue
                    if not (
                        b.c > z.hi
                        and b.c > b.o
                        and (
                            z.kind != "Breaker"
                            or (b.c - b.o >= 0.7 * a * f and b.o <= z.hi)
                        )
                    ):
                        continue
                    w["shift"] = i
                    if not aggressive:
                        continue
                elif i - w["shift"] > 6 or b.c < z.lo:
                    pending.remove(w)
                    continue
                elif not z.touch(b):
                    continue
                pending.remove(w)
                targets = [
                    p
                    for j, p in highs[-30:]
                    if p > b.c and all(v.h <= p for v in bs[j + 1 : i + 1])
                ]
                if daily and daily.h > b.c:
                    targets.append(daily.h)
                if not targets:
                    continue
                r = b.c - ext + pad
                if aggressive and min(targets) - b.c < 2 * r:
                    continue
                emit(
                    2,
                    ext - pad,
                    "iFVG" if z.kind == "FVG" else "Breaker",
                    min(min(targets), b.c + 2 * r),
                    max(targets),
                    z.lo,
                    loc,
                )
            else:
                floor, ceil, height = w["floor"], w["ceil"], w["height"]
                if "rec" not in w:
                    if b.l < ext:
                        w["ex"] = i
                    w["ext"] = ext = min(ext, b.l)
                    if ext < floor - 1.5 * height or age >= 3:
                        pending.remove(w)
                        continue
                    if b.c <= floor:
                        continue
                    w["rec"] = i
                if b.c < floor:
                    pending.remove(w)
                    continue
                if twin and i - w["ex"] < 3:
                    continue
                status = smt(twin, w["prior"], bs[w["ex"]].t, ext, info.get("inverse"))
                if status == "Offline" and cfg.get("manualSMT"):
                    status = "Manual"
                if status not in ("Confirmed", "Manual", "Offline"):
                    pending.remove(w)
                    continue
                if cfg.get("wyckoff", "reclaim") == "lps":
                    if "sos" not in w:
                        if b.c > ceil and b.c - b.o >= 0.7 * a * f:
                            w.update(sos=i, mid=(ext + b.h) / 2)
                        continue
                    if b.l > w["mid"]:
                        continue
                    if b.c > w["mid"]:
                        pending.remove(w)
                        continue
                if b.c <= b.o or b.c <= floor:
                    continue
                pending.remove(w)
                goal = ceil + 1.75 * height
                emit(
                    3,
                    ext - pad,
                    "Spring / UTAD",
                    ceil if ceil > b.c else min(goal, b.c + 2 * (b.c - ext + pad)),
                    goal,
                    floor,
                    loc,
                    status,
                )
            if loc:
                loc.used = True
    # Read-only evidence on the last completed candle. Never influences emit().
    if bs and cfg.get("_observe") is not None:
        from playbook.live import observe

        observe(cfg["_observe"], locals())
    for p in history:
        if not p["exit"]:
            p["openR"] = outcome(p, bs[-1].c)
        for key in (
            "entry",
            "sl",
            "trail",
            "tp1",
            "tp",
            "distal",
            "fill",
            "ocHigh",
            "ocLow",
        ):
            if p.get(key) is not None:
                p[key] *= d
        if "engineeredTargets" in p:
            p["engineeredTargets"] = [x * d for x in p["engineeredTargets"]]
            if d < 0:
                p["ocHigh"], p["ocLow"] = p["ocLow"], p["ocHigh"]
    # Filter the original ORB candidate stream, as in the paired backtest.
    # Keep the underlying range and retest lifecycle identical for both variants.
    return [p for p in history
            if p["k"] != 4 or orb_direction is None or orb_direction(p["time"]) == d]
