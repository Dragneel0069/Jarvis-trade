"""Read-only direction/phase warnings and chart-only origin-candle zones.

This layer never approves, changes or invalidates an entry model. Its inputs
are confirmed structure events and completed candles already held by Aurora.
Zone proximity only ranks chart references; it never produces alerts or
strategy warnings. Zone lifecycle uses completed closes only.
"""
from hashlib import sha256
import math
from statistics import mean

CONTEXT_TFS = ('4H', '1H', '15m', '5m')
ACTIVE_STAGES = {'WATCH', 'FORMING', 'READY', 'REVIEW'}
ZONE_LIMIT_PER_SIDE = 4
PROXIMITY_RULE = 'max(0.25 × 20-bar timeframe ATR, 2 × current spread)'


def finite(value):
    return isinstance(value, (int, float)) and not isinstance(value, bool) and math.isfinite(value)


def number(value, default=None):
    return value if finite(value) else default


def price(value, digits=5):
    return f'{value:.{max(0, min(8, digits))}f}' if finite(value) else 'unavailable'


def quote_valid(quote):
    if not isinstance(quote, dict):
        return False
    bid, ask, spread = (quote.get(k) for k in ('bid', 'ask', 'spread'))
    return all(finite(v) for v in (bid, ask, spread)) and 0 < bid <= ask and spread >= 0


def volatility(bars):
    if not bars:
        return 0.0
    samples = []
    for i in range(max(0, len(bars) - 20), len(bars)):
        b = bars[i]
        if not all(finite(b.get(k)) for k in ('h', 'l', 'c')):
            continue
        previous = bars[i - 1]['c'] if i and finite(bars[i - 1].get('c')) else b['c']
        samples.append(max(b['h'] - b['l'], abs(b['h'] - previous), abs(b['l'] - previous)))
    return mean(samples) if samples else 0.0


def build_zone_registry(tf, events, bars):
    """Return lifecycle evidence from the loaded window, never a future event.

    Repeated events using an identical origin/bounds keep the EARLIEST known
    confirmation. A later duplicate cannot erase a touch or invalidation.
    A touch is a new excursion into the zone, not every overlapping candle.
    """
    if not bars or not finite(bars[-1].get('end')):
        return []
    cutoff = bars[-1]['end']
    usable = [b for b in bars if finite(b.get('end')) and b['end'] <= cutoff]
    by_time = {b['t']: b for b in usable if finite(b.get('t'))}
    unique = {}
    for event in events or []:
        z = event.get('zone') or {}
        d, confirmed, origin = event.get('d'), event.get('t'), z.get('t')
        lo, hi = z.get('lo'), z.get('hi')
        origin_bar = by_time.get(origin)
        # Chart zones are exactly one source candle, including its wicks.
        # Do not display a wider legacy/event range when the candle is known.
        if origin_bar is not None:
            lo, hi = origin_bar.get('l'), origin_bar.get('h')
        if d not in (-1, 1) or not all(finite(v) for v in (lo, hi, origin, confirmed)):
            continue
        if lo <= 0 or hi <= lo or origin >= confirmed or confirmed > cutoff:
            continue
        key = (d, origin, lo, hi)
        if key not in unique or confirmed < unique[key]['t']:
            unique[key] = event
    result = []
    for (d, origin, lo, hi), event in unique.items():
        confirmed = event['t']
        origin_bar = by_time.get(origin)
        origin_verified = origin_bar is not None and origin_bar['end'] <= confirmed
        # The confirming close must itself exist in this loaded window. A
        # truncated post-event tail cannot establish that an old zone survived.
        coverage = origin_verified and any(b['end'] == confirmed for b in usable)
        post = [b for b in usable if b['t'] >= confirmed]
        invalidated = None
        last_touch = None
        first_touch = None
        rejection = None
        touches = 0
        overlapping = False
        for b in post:
            if not all(finite(b.get(k)) for k in ('o', 'h', 'l', 'c', 'end')):
                coverage = False
                continue
            if (d == 1 and b['c'] < lo) or (d == -1 and b['c'] > hi):
                invalidated = b['end']
                break
            hit = b['l'] <= hi and b['h'] >= lo
            if hit:
                if not overlapping:
                    touches += 1
                first_touch = b['end'] if first_touch is None else first_touch
                last_touch = b['end']
                if (d == 1 and b['c'] > hi and b['c'] > b['o']) or (d == -1 and b['c'] < lo and b['c'] < b['o']):
                    rejection = {'t': b['end'], 'close': b['c']}
            overlapping = hit
        status = 'invalidated' if invalidated is not None else 'unbroken' if coverage else 'unknown'
        digest = sha256(f'{tf}|{d}|{origin}|{lo:.12g}|{hi:.12g}'.encode()).hexdigest()[:16]
        result.append({'id': f'{tf}:{digest}', 'tf': tf, 'kind': 'demand' if d == 1 else 'supply',
                       'd': d, 'lo': lo, 'hi': hi, 'origin_t': origin,
                       'origin_end': origin_bar['end'] if origin_verified else None,
                       'origin_verified': origin_verified,
                       'bounds_source': 'origin_candle' if origin_verified else 'unverified_event',
                       'confirmed_t': confirmed, 'confirmation_type': event.get('type', 'Structure'),
                       'status': status, 'coverage_complete': coverage,
                       'touches': touches, 'first_touch_t': first_touch, 'last_touch_t': last_touch,
                       'invalidated_t': invalidated, 'last_rejection': rejection})
    return sorted(result, key=lambda z: (z['confirmed_t'], z['id']))


def warning(code, title, message, evidence=()):
    return {'code': code, 'title': title, 'message': message,
            'severity': 'warning', 'evidence': list(evidence)}


def direction_name(d):
    return 'Bullish' if d == 1 else 'Bearish' if d == -1 else 'Unconfirmed'


def frame_evidence(tf, frame):
    return f'{tf}: {direction_name(frame.get("d"))}; phase estimate: {frame.get("phase", "Unconfirmed")}'


def structural_warnings(states):
    h, hour, m = (states.get(tf) or {} for tf in ('4H', '1H', '15m'))
    hd, od, md = h.get('d'), hour.get('d'), m.get('d')
    out = []
    if hd in (-1, 1) and h.get('phase') == 'Pullback':
        out.append(warning('4h_pullback', '4H pullback estimate',
                           f'4H structure remains {direction_name(hd)}, but its last completed close is in the pullback half of the BOS range. This midpoint-location estimate does not confirm a reversal or continuation.',
                           [frame_evidence('4H', h)]))
    if hd in (-1, 1) and od == -hd:
        out.append(warning('1h_opposes_4h', 'Potential correction within the 4H trend',
                           f'1H {direction_name(od)} structure opposes the {direction_name(hd)} 4H trend. A 5m recovery alone does not establish resumed higher-timeframe continuation.',
                           [frame_evidence('4H', h), frame_evidence('1H', hour)]))
    if od in (-1, 1) and od == hd and hour.get('phase') == 'Pullback':
        out.append(warning('1h_pullback', '1H pullback estimate inside the 4H trend',
                           'The latest completed 1H close is in its BOS range’s pullback half. This is an estimated correction within the structural trend, not a confirmed higher-timeframe reversal.',
                           [frame_evidence('4H', h), frame_evidence('1H', hour)]))
    if hd in (-1, 1) and md == -hd:
        out.append(warning('15m_opposes_4h', '15m direction opposes 4H',
                           f'15m is {direction_name(md)} while 4H is {direction_name(hd)}. This identifies local opposition; it does not prove that the 4H trend has reversed.',
                           [frame_evidence('4H', h), frame_evidence('15m', m)]))
    return out


def locate_zone(zone, quote, atr_value):
    z = dict(zone)
    z.update(location='unknown', distance=None, proximity_limit=None,
             proximity_rule=PROXIMITY_RULE, quote_side='unknown', quote_beyond_distal=False)
    if not quote_valid(quote) or z['status'] != 'unbroken' or not z['coverage_complete']:
        return z
    bid, ask = quote['bid'], quote['ask']
    distance = max(z['lo'] - ask, bid - z['hi'], 0)
    side = 'below' if ask < z['lo'] else 'above' if bid > z['hi'] else 'overlap'
    threshold = max(max(0.0, atr_value) * .25, quote['spread'] * 2)
    z.update(distance=distance, proximity_limit=threshold, quote_side=side,
             location='inside' if side == 'overlap' else 'near' if distance <= threshold else side,
             quote_beyond_distal=(z['d'] == -1 and bid > z['hi']) or (z['d'] == 1 and ask < z['lo']))
    return z


def candidate_warnings(candidate, states, zones, quote):
    """Directional and phase cautions only; zones stay on the chart."""
    d = candidate.get('d')
    if d not in (-1, 1) or candidate.get('stage') not in ACTIVE_STAGES:
        return {'severity': 'info', 'headline': 'No active directional candidate', 'warnings': [], 'opposing_zone_ids': []}
    h, hour, m, fast = (states.get(tf) or {} for tf in ('4H', '1H', '15m', '5m'))
    side = 'Long' if d == 1 else 'Short'
    out = []
    if h.get('d') == -d:
        out.append(warning('countertrend_4h', f'{side} is countertrend to 4H',
                           f'The {side.lower()} candidate opposes {direction_name(h.get("d"))} 4H structure. Lower-timeframe confirmation does not establish a new 4H trend.',
                           [frame_evidence('4H', h)]))
    elif h.get('d') == d and h.get('phase') == 'Pullback':
        out.append(warning('entry_4h_pullback', f'{side} during a 4H pullback estimate',
                           f'The {side.lower()} follows 4H structure, but the latest completed 4H close is in its range’s pullback half. The correction may continue through a local stop; a 5m BOS alone does not confirm 4H resumption.',
                           [frame_evidence('4H', h), frame_evidence('5m', fast)]))
    if hour.get('d') == -d:
        out.append(warning('entry_1h_opposed', f'{side} opposes current 1H structure',
                           f'1H is {direction_name(hour.get("d"))}. This {side.lower()} can be a local reaction inside a larger correction; higher-timeframe recovery is not established by the 5m setup alone.',
                           [frame_evidence('1H', hour)]))
    elif hour.get('d') == d and hour.get('phase') == 'Pullback':
        out.append(warning('entry_1h_pullback', f'{side} during a 1H pullback estimate',
                           f'The 1H midpoint-location estimate remains in pullback. A {side.lower()} setup can form before that correction ends.',
                           [frame_evidence('1H', hour)]))
    for tf, frame in (('15m', m), ('5m', fast)):
        if frame.get('d') == -d:
            out.append(warning('entry_' + tf.lower() + '_opposed', f'{tf} structure opposes this {side.lower()}',
                               f'Current confirmed {tf} direction is {direction_name(frame.get("d"))}, opposite the candidate. The model’s original checks have not been changed by this context warning.',
                               [frame_evidence(tf, frame)]))
        elif frame.get('d') == d and frame.get('phase') == 'Pullback':
            out.append(warning('entry_' + tf.lower() + '_pullback', f'{tf} local pullback estimate',
                               f'{tf} remains {direction_name(d)}, but its latest completed close is in the pullback half of its BOS range. This is a local range-based estimate; it does not by itself establish a 4H correction or reversal.',
                               [frame_evidence(tf, frame)]))
    headline = out[0]['title'] if out else 'No current context conflict recorded'
    return {'severity': 'warning' if out else 'info', 'headline': headline,
            'warnings': out, 'opposing_zone_ids': []}


def build_market_context(states, registries, data, quote, models):
    """Build bounded, quote-aware context without modifying model objects."""
    quote = quote if isinstance(quote, dict) else {}
    usable_quote = quote_valid(quote)
    all_zones = []
    for tf in CONTEXT_TFS:
        a = volatility(data.get(tf, []))
        all_zones.extend(locate_zone(z, quote, a) for z in registries.get(tf, []) if z['status'] != 'invalidated')
    warnings = structural_warnings(states)
    candidates = {c['model']: candidate_warnings(c, states, all_zones, quote) for c in models}
    # Proximity, not recency, selects references; an older nearby zone must not
    # vanish merely because several newer remote zones were confirmed.
    zones = []
    for tf in CONTEXT_TFS:
        for d in (-1, 1):
            group = [z for z in all_zones if z['tf'] == tf and z['d'] == d]
            def priority(z):
                return (z['status'] != 'unbroken', z['location'] not in ('inside', 'near'),
                        z['distance'] if finite(z['distance']) else math.inf,
                        -z['confirmed_t'], z['id'])
            zones.extend(sorted(group, key=priority)[:ZONE_LIMIT_PER_SIDE])
    watches = []
    if usable_quote:
        for c in models:
            risk = candidates[c['model']]
            if c.get('stage') not in ACTIVE_STAGES or not c.get('key') or not risk['warnings']:
                continue
            codes = '|'.join(sorted(w['code'] for w in risk['warnings']))
            key = 'candidate:' + c['model'] + ':' + c['key'] + ':' + sha256(codes.encode()).hexdigest()[:12]
            watches.append({'key': key, 'zone_id': None, 'kind': 'candidate_context',
                            'title': c['name'] + ' · ' + risk['headline'],
                            'message': alert_context_text(risk), 'warning_codes': [w['code'] for w in risk['warnings']],
                            'd': c.get('d', 0), 'event_t': None})
    h = states.get('4H') or {}
    headline = warnings[0]['title'] if warnings else '4H ' + direction_name(h.get('d')) + ' structure'
    summary = warnings[0]['message'] if warnings else 'Direction and phase are separate context references. A completed lower-timeframe setup does not establish the next market move.'
    asof = (data.get('1m') or [{}])[-1].get('end')
    return {'version': 1, 'zone_mode': 'single_candle_chart_only', 'zone_alerts': False,
            'asof': asof, 'headline': headline, 'summary': summary,
            'warnings': warnings, 'candidates': candidates, 'zones': zones, 'watches': watches,
            'notes': ['Phase is a completed-candle midpoint-location estimate; an early correction can begin before it changes.',
                      'Chart zones use the full high-to-low range of one confirmed origin candle. A tested zone is not labeled unmitigated.',
                      'Up to four chart references per side/timeframe are retained for display selection. Coverage and lifecycle apply only to loaded broker history.',
                      'Supply/demand references are chart-only and never add setup warnings or notifications.',
                      'No valid quote: live context notifications are unavailable.' if not usable_quote else 'Live quotes rank chart references; only completed timeframe closes invalidate zones.']}


def alert_context_text(context):
    # Defend against older cached contexts as well as current production data.
    warnings = [w for w in context.get('warnings') or []
                if isinstance(w, dict) and not str(w.get('code', '')).startswith(('opposing_zone:', 'zone_'))]
    chosen = warnings[:1]
    return 'Context warning: ' + ' '.join(w['message'] for w in chosen) if chosen else ''


def context_transitions(pair, current, previous, seen):
    """Newly observed watches only, once per stable key in a bridge session."""
    if previous is None:
        return []
    prior = {w.get('key') for w in previous or []}
    out = []
    for watch in current or []:
        if watch.get('kind') != 'candidate_context':
            continue  # Supply/demand references have no notification channel.
        codes = watch.get('warning_codes')
        if codes and all(str(code).startswith(('opposing_zone:', 'zone_')) for code in codes):
            continue
        key = watch.get('key')
        identity = ('context', pair, key)
        if not key or key in prior or identity in seen:
            continue
        seen.add(identity)
        out.append(dict(watch))
    return out
