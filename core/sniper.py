"""Chapter 18 pullback entry. Uses only chronological closed candles."""

RULES = (
    "Daily BOS and pullback direction",
    "4H liquidity sweep at an intact opposing zone",
    "4H structure shift after sweep",
    "1H and 15m aligned with the pullback",
    "Return to 15m origin or extreme",
    "1m liquidity sweep and reclaim",
    "1m change of character",
    "1m retest and rejection toward a 15m swing",
)


def scan(states, bars, quote, now):
    from engine import (
        candidate,
        sweep,
        touch,
        invalid,
        beyond,
        levels,
        atr,
        fresh_market,
    )

    day = states["Daily"]["bos"]
    if not day:
        return candidate("sniper", reason="Waiting for a daily break of structure.")
    d = -day["d"]
    h4 = bars["4H"]
    m1 = bars["1m"]
    anchor = day["t"]

    def result(n, reason, stage=None, **extras):
        return candidate(
            "sniper",
            dict(t=anchor, d=d),
            stage or ("FORMING" if n >= 5 else "WATCH"),
            reason,
            list(RULES[:n]),
            **extras,
        )

    # A pre-existing opposing H4 zone must survive until a closed sweep.
    events = states["4H"]["events"]
    zones = [e for e in events if e["d"] == d and e["t"] <= day["t"]]
    hit = None
    for i in range(len(h4) - 1, 4, -1):
        b = h4[i]
        if b["t"] < day["t"]:
            break
        if not sweep(h4, i, d):
            continue
        hit = next(
            (
                e
                for e in reversed(zones)
                if touch(b, e["zone"])
                and not any(
                    invalid(x, e["zone"], d) for x in h4 if e["t"] <= x["t"] <= b["t"]
                )
            ),
            None,
        )
        if hit:
            anchor = b["end"]
            break
    if not hit:
        return result(1, "Wait for a 4H sweep at prior demand or supply.")
    if any(invalid(x, hit["zone"], d) for x in h4 if x["t"] >= anchor):
        return result(2, "4H reaction zone failed.", "INVALIDATED")
    shift = next(
        (e for e in events if e["type"] == "CHoCH" and e["d"] == d and e["t"] > anchor),
        None,
    )
    if not shift:
        return result(2, "Wait for a closed 4H shift through the protected swing.")
    anchor = shift["t"]
    if states["4H"]["d"] != d or any(e["t"] > anchor and e["d"] != d for e in events):
        return result(3, "4H shift reversed.", "INVALIDATED")
    mid = states["15m"]
    if mid["d"] != d or states["1H"]["d"] != d:
        return result(3, "Wait for 1H and 15m to support the 4H pullback.")
    # An aligned M15 origin is a measurable proxy for a discretionary flip.
    origins = [
        e
        for e in mid["events"]
        if e["d"] == d and e["zone"]["t"] >= b["t"] and e["t"] <= anchor
    ]
    if not origins:
        return result(4, "No covered 15m origin inside the 4H shift leg.")
    extreme = (
        min(origins, key=lambda e: e["zone"]["lo"])
        if d == 1
        else max(origins, key=lambda e: e["zone"]["hi"])
    )
    for origin in (origins[-1], extreme):
        poi = origin["zone"]
        if not any(
            invalid(x, poi, d) for x in bars["15m"] if origin["t"] <= x["t"]
        ) and not any(invalid(x, poi, d) for x in m1 if x["t"] >= anchor):
            break
    else:
        return result(4, "Both 15m zones invalidated.", "INVALIDATED")
    start = max(
        anchor,
        mid["last"]["t"] if mid["last"] and mid["last"]["type"] == "CHoCH" else anchor,
    )
    for tf in ("1H", "15m"):
        start = max(
            [start]
            + [
                e["t"]
                for e in states[tf]["events"]
                if e["type"] == "CHoCH" and e["d"] == d
            ]
        )
    touched = [i for i, x in enumerate(m1) if x["t"] >= start and touch(x, poi)]
    if not touched:
        return result(4, "Wait for a return to the intact 15m zone.", zone=poi)
    anchor = str(shift["t"]) + ":" + str(poi["t"])
    swept = next((s for i in reversed(touched) if (s := sweep(m1, i, d))), None)
    if not swept:
        return result(
            5, "Wait for a 1m sweep and close back through liquidity.", zone=poi
        )
    micro = next(
        (
            e
            for e in states["1m"]["events"]
            if e["t"] > swept["t"] and e["type"] == "CHoCH" and e["d"] == d
        ),
        None,
    )
    if not micro:
        return result(6, "Wait for a 1m close through the protected swing.", zone=poi)
    z = micro["zone"]
    for i, x in enumerate(m1):
        if x["t"] < micro["t"]:
            continue
        if (
            invalid(x, z, d)
            or d * ((x["l"] if d == 1 else x["h"]) - swept["extreme"]) < 0
        ):
            return result(7, "1m origin or sweep extreme failed.", "INVALIDATED")
        if not (touch(x, z) and beyond(x, z, d)):
            continue
        entry = x["c"]
        pivots = mid["highs" if d == 1 else "lows"]
        target = next(
            (
                v["p"]
                for v in reversed(pivots)
                if v["known"] <= x["t"]
                and d * (v["p"] - entry) > 0
                and not any(
                    y["t"] >= v["known"]
                    and y["end"] <= x["end"]
                    and d * ((y["h"] if d == 1 else y["l"]) - v["p"]) >= 0
                    for y in bars["15m"] + m1[: i + 1]
                )
            ),
            None,
        )
        vol = atr(m1[: i + 1])
        plan = levels(
            z,
            d,
            entry,
            quote["spread"],
            vol,
            swept["extreme"],
            min_tick=quote.get("min_tick", 0),
        )
        if not target or not plan:
            return result(
                7,
                "No unbroken 15m swing or valid stop for this retest.",
                "REVIEW",
                zone=z,
            )
        rr = (target - entry) / (entry - plan["sl"])
        plan.update(tp=target, rr=rr)
        card = result(
            8,
            "Closed 1m rejection. Target the prior 15m swing.",
            "READY",
            signal_t=x["end"],
            **plan,
        )
        if any(d * ((y["h"] if d == 1 else y["l"]) - target) >= 0 for y in m1[i + 1 :]):
            card.update(stage="EXPIRED", reason="15m swing target already reached.")
        card = fresh_market(card, m1, quote, vol, now)
        if card["stage"] == "READY" and (rr < 1.8 or states["1m"]["d"] != d):
            card.update(stage="REVIEW", reason="Check 1m alignment and minimum 1.8R.")
        return card
    return result(7, "Wait for a 1m origin retest and directional rejection.", zone=z)
