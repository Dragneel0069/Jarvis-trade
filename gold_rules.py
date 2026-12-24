"""Strata's ten highest training-ranked gold recipes, evaluated per M5 session.

The caller supplies completed bars from the session open, in order, and starts
a new list each session. Votes include all bars, without entry or exit filters.
"""

from math import fsum, log, sqrt

RECIPES = {
    1953: "Donchian breakout + Regression trend + NR7 breakout",
    2034: "Donchian breakout + Keltner breakout + NR7 breakout",
    1443: "Opening range breakout + MACD crossover + NR7 breakout",
    1944: "Donchian breakout + Regression trend + CUSUM momentum",
    721: "EMA crossover + Regression trend + Kaufman efficiency",
    1956: "Donchian breakout + Regression trend + Volatility squeeze",
    1812: "Donchian breakout + MACD crossover + Sweep reversal",
    3363: "CUSUM momentum + Keltner breakout + Sweep reversal",
    1959: "Donchian breakout + Regression trend + ADX pullback",
    1968: "Donchian breakout + Regression trend + Structure retest",
}


def _sign(x):
    return 1 if x > 0 else -1 if x < 0 else 0


def _breakout(price, high, low):
    return 1 if price > high else -1 if price < low else 0


def _majority(a, b, c):
    # Two matching votes suffice even with a third vote in opposition.
    return a if a == b or a == c else b if b == c else 0


def _ema(old, value, period):
    weight = 2 / (period + 1)
    return weight * value + (1 - weight) * (value if old is None else old)


def _wilder(history, old, period):
    if old is not None:
        return old + (history[-1] - old) / period
    if len(history) >= period:
        return fsum(history[-period:]) / period
    return None


def _dispersion(values):
    mean = fsum(values) / len(values)
    return mean, sqrt(fsum((x - mean) ** 2 for x in values) / len(values))


def _regression(window):
    """12-bar log-price slope, conditional on R² >= 0.55."""
    mean = fsum(window) / 12
    cross = fsum((i - 5.5) * (x - mean) for i, x in enumerate(window))
    # Sum of squared deviations of indices 0..11 is 143.
    denominator = 143 * fsum((x - mean) ** 2 for x in window)
    return _sign(cross) if denominator and cross * cross / denominator >= 0.55 else 0


def _momentum(closes):
    fast = slow = macd_fast = signal = None
    logs, returns, moves = [], [], []
    up = down = 0.0
    for i, price in enumerate(closes):
        ema = macd = cusum = efficiency = trend = 0
        fast = _ema(fast, price, 5)
        slow = _ema(slow, price, 13)
        macd_fast = _ema(macd_fast, price, 6)
        if i >= 12:
            ema = _sign(fast / slow - 1)
            line = macd_fast - slow
            signal = _ema(signal, line, 5)
            if i >= 16 and abs(line - signal) > 1e-14 * price:
                macd = _sign(line - signal)

        logs.append(log(price))
        if i:
            moves.append(abs(price - closes[i - 1]))
            returns.append(log(price / closes[i - 1]))
        if i >= 10:
            path = fsum(moves[-10:])
            ratio = (price - closes[i - 10]) / path if path else 0
            if abs(ratio) >= 0.45:
                efficiency = _sign(ratio)
        if i >= 11:
            trend = _regression(logs[-12:])
            _, sigma = _dispersion(returns[-11:-1])
            if sigma <= 1e-12:
                up = down = 0.0
            else:
                z = returns[-1] / sigma
                up = max(0, up + z - 0.25)
                down = min(0, down + z + 0.25)
                extreme = up if up >= -down else down
                if abs(extreme) >= 3:
                    cusum = _sign(extreme)
                    up = down = 0.0
        yield ema, macd, efficiency, trend, cusum


def _volatility(highs, lows, closes):
    ranges, positive, negative, dx = [], [], [], []
    atr14 = atr15 = atr20 = plus = minus = adx = None
    ema10 = ema20 = closes[0]
    center = None
    inside_count = 0
    for i, price in enumerate(closes):
        prev = max(0, i - 1)
        high, low = highs[i], lows[i]
        ranges.append(
            max(high - low, abs(high - closes[prev]), abs(low - closes[prev]))
        )
        atr14 = _wilder(ranges, atr14, 14)
        atr15 = _wilder(ranges, atr15, 15)
        atr20 = _wilder(ranges, atr20, 20)

        center = _ema(center, price, 15)
        distance = (price - center) / atr15 if atr15 else 0
        keltner = _sign(distance) if abs(distance) > 1.5 else 0

        # Pattern EMAs use a delta update in Strata.
        prior10 = ema10
        ema10 += (price - ema10) * 2 / 11
        ema20 += (price - ema20) * 2 / 21
        rise, fall = high - highs[prev], lows[prev] - low
        positive.append(rise if rise > max(0, fall) else 0)
        negative.append(fall if fall > max(0, rise) else 0)
        plus = _wilder(positive, plus, 14)
        minus = _wilder(negative, minus, 14)
        pullback = squeeze = 0
        if atr14:
            dx.append(100 * abs(plus - minus) / (plus + minus) if plus + minus else 0)
            adx = _wilder(dx, adx, 14)
            if adx and adx > 25:
                if plus > minus and closes[prev] <= prior10 and price > ema10:
                    pullback = 1
                if minus > plus and closes[prev] >= prior10 and price < ema10:
                    pullback = -1
        if atr20:
            mean, sigma = _dispersion(closes[i - 19 : i + 1])
            inside = abs(mean - ema20) + 2 * sigma < 1.5 * atr20
            if not inside and inside_count >= 3:
                squeeze = _sign(price - closes[i - 5])
            inside_count = inside_count + 1 if inside else 0
        yield keltner, pullback, squeeze


def _patterns(highs, lows, closes):
    widths = []
    active = zone = None
    swings = {1: [], -1: []}
    broken = set()
    for i, price in enumerate(closes):
        high, low = highs[i], lows[i]
        prev = max(0, i - 1)
        nr7 = sweep = retest = 0
        if i >= 7 and widths[-1] < min(widths[-7:-1]):
            nr7 = _breakout(price, highs[prev], lows[prev])
        widths.append(high - low)

        # Only one sweep at a time, with three bars to confirm a reversal.
        if active:
            start, direction = active
            side = _breakout(price, highs[start], lows[start])
            if side == direction:
                sweep = side
            if side or i - start == 3:
                active = None
        if not active:
            above = low < lows[prev] < price
            below = high > highs[prev] > price
            if above != below:
                active = (i, 1 if above else -1)

        # Retest before detecting new breaks, so a zone cannot fire at creation.
        if zone:
            start, direction, level = zone
            distance = direction * (price - level)
            if i - start > 6 or distance < 0:
                zone = None
            elif low <= level <= high and distance > 0:
                retest = direction
                zone = None
        if i >= 4:
            pivot = i - 2
            for side, series in ((1, highs), (-1, lows)):
                neighbors = series[i - 4 : pivot] + series[pivot + 1 : i + 1]
                if all(side * (series[pivot] - value) > 0 for value in neighbors):
                    swings[side].append((pivot, series[pivot]))
        for side, levels in swings.items():
            if not levels:
                continue
            pivot, level = levels[-1]
            if (side, pivot) in broken or side * (price - level) <= 0:
                continue
            broken.add((side, pivot))
            if all(
                len(s) >= 2 and side * (s[-1][1] - s[-2][1]) > 0
                for s in swings.values()
            ):
                zone = (i, side, level)
        yield nr7, sweep, retest


def votes(bars: list[dict]) -> list[dict[int, int]]:
    """Return signed votes for each completed bar of a single session."""
    if not bars:
        return []
    highs = [float(b["high"]) for b in bars]
    lows = [float(b["low"]) for b in bars]
    closes = [float(b["close"]) for b in bars]
    momentum = _momentum(closes)
    volatility = _volatility(highs, lows, closes)
    patterns = _patterns(highs, lows, closes)
    results = []
    for i, price in enumerate(closes):
        ema, macd, efficiency, trend, cusum = next(momentum)
        keltner, pullback, squeeze = next(volatility)
        nr7, sweep, retest = next(patterns)
        opening = _breakout(price, max(highs[:3]), min(lows[:3])) if i >= 3 else 0
        channel = (
            _breakout(price, max(highs[i - 10 : i]), min(lows[i - 10 : i]))
            if i >= 10
            else 0
        )
        results.append(
            {
                1953: _majority(channel, trend, nr7),
                2034: _majority(channel, keltner, nr7),
                1443: _majority(opening, macd, nr7),
                1944: _majority(channel, trend, cusum),
                721: ema if ema == trend == efficiency else 0,
                1956: _majority(channel, trend, squeeze),
                1812: _majority(channel, macd, sweep),
                3363: _majority(cusum, keltner, sweep),
                1959: _majority(channel, trend, pullback),
                1968: _majority(channel, trend, retest),
            }
        )
    return results
