"""Broker-symbol profiles and schedule references; no account or order API.

Classification is an aid, not a claim that a broker CFD is an exchange share.
Session clocks are reference windows, not evidence that a broker is open.
"""
from datetime import datetime, timedelta, timezone
import calendar
import math
import re

try:
    from zoneinfo import ZoneInfo, ZoneInfoNotFoundError
except ImportError:  # Python used by MT5 normally includes zoneinfo.
    ZoneInfo = None
    ZoneInfoNotFoundError = KeyError


ASSET_CLASSES = frozenset(('gold', 'forex', 'crypto', 'us_equity', 'equity', 'other'))
FIAT = frozenset(('USD', 'EUR', 'GBP', 'JPY', 'CHF', 'AUD', 'NZD', 'CAD', 'CNH',
                  'CNY', 'SEK', 'NOK', 'DKK', 'SGD', 'HKD', 'ZAR', 'MXN', 'TRY',
                  'PLN', 'CZK', 'HUF', 'INR', 'BRL', 'THB', 'ILS', 'RUB', 'KRW'))
CRYPTO = frozenset(('BTC', 'ETH', 'LTC', 'XRP', 'BCH', 'SOL', 'ADA', 'DOT', 'DOGE',
                    'BNB', 'AVAX', 'LINK'))
# Exact underlying names from the requested watchlist. Broker suffixes remain in
# `symbol`; this small allowlist does not substring-match arbitrary instruments.
US_TICKERS = ('AMD', 'MSFT', 'INTC', 'NVDA')
CAPS = {'gold': .30, 'forex': .30, 'crypto': .40,
        'us_equity': 2.0, 'equity': 2.0, 'other': None}
SPREAD_ATR_LIMITS = {'gold': .35, 'forex': .30, 'crypto': .50,
                     'us_equity': .30, 'equity': .30, 'other': None}
UTC = timezone.utc
IST = timezone(timedelta(hours=5, minutes=30), 'IST')


def _field(info, key, default=''):
    return info.get(key, default) if isinstance(info, dict) else getattr(info, key, default)


def _text(value):
    return value.strip() if isinstance(value, str) else ''


def _positive(value, default=0.0):
    try:
        result = float(value)
        return result if math.isfinite(result) and result > 0 else default
    except (TypeError, ValueError, OverflowError):
        return default


def _name_pair(name):
    """Recognize a complete FX/crypto name plus bounded broker decoration."""
    bases = '|'.join(sorted(FIAT | CRYPTO | {'XAU'}, key=lambda v: (-len(v), v)))
    quotes = '|'.join(sorted(FIAT | {'USDT', 'USDC'}, key=lambda v: (-len(v), v)))
    # Delimited suffixes, or short lowercase suffixes such as XAUUSDm, are common.
    # Unknown uppercase suffixes are deliberately not guessed as another asset.
    pattern = rf'^(?:[#@])?(?:[a-z]{{1,3}})?({bases})[/_]?({quotes})(?:[.\-:#_][A-Za-z0-9_.\-]+|[a-z]{{1,6}})?$'
    match = re.fullmatch(pattern, name)
    return (match.group(1), match.group(2)) if match else None


def classify_symbol(info, override=None):
    """Return JSON-safe metadata for a native MT5 SymbolInfo or a plain dict.

    `override` may contain asset_class, stop_cap_pct and spread_atr_limit. Price
    caps measure entry distance, never account risk. Spread limits are research
    ratios against completed 1m 20-bar ATR, not calibrated optimal thresholds.
    Exact broker names are always retained.
    """
    if override is None:
        override = {}
    if not isinstance(override, dict):
        raise ValueError('Asset override must be an object')
    symbol = _text(_field(info, 'name'))
    base = _text(_field(info, 'currency_base')).upper()
    profit = _text(_field(info, 'currency_profit')).upper()
    description = _text(_field(info, 'description'))
    path = _text(_field(info, 'path'))
    exchange = _text(_field(info, 'exchange'))
    country = _text(_field(info, 'country')).upper()
    calc = _field(info, 'trade_calc_mode', None)
    calc = calc if isinstance(calc, (int, str)) and not isinstance(calc, bool) else None
    pair = (base, profit) if base and profit else _name_pair(symbol)
    # Metadata occasionally leaves only one currency empty. A full recognized
    # symbol may fill the missing side without overwriting supplied currencies.
    named_pair = _name_pair(symbol)
    if named_pair:
        base = base or named_pair[0]
        profit = profit or named_pair[1]
        pair = (base, profit)
    asset = 'other'
    label = symbol or 'Unknown symbol'
    source = 'Unclassified broker metadata'
    if pair and pair[0] == 'XAU' and pair[1] in FIAT:
        asset, label, source = 'gold', '/'.join(pair), 'Gold base currency / complete pair name'
    elif pair and pair[0] in FIAT and pair[1] in FIAT and pair[0] != pair[1]:
        asset, label, source = 'forex', '/'.join(pair), 'Recognized base and profit currencies'
    elif pair and pair[0] in CRYPTO and pair[1] in FIAT | {'USDT', 'USDC'}:
        asset, label, source = 'crypto', '/'.join(pair), 'Recognized crypto base / complete pair name'
    else:
        ticker = re.fullmatch(r'[#@]?(AMD|MSFT|INTC|NVDA)(?:[.\-:#_][A-Za-z0-9_.\-]+)?', symbol, re.I)
        if ticker:
            asset, label, source = 'us_equity', ticker.group(1).upper(), 'Recognized US equity underlying; broker contract may be a CFD'
        else:
            context = ' '.join((path, description, exchange)).lower()
            equity_hint = bool(re.search(r'\b(stock|stocks|share|shares|equity|equities|nasdaq|nyse)\b', context))
            if re.search(r'\b(index|indices|futures?|options?|bonds?)\b', context):
                equity_hint = False
            # The documented exchange-stock calculation mode is usable as a
            # weak equity hint; it does not establish an exchange or jurisdiction.
            equity_hint = equity_hint or calc == 32 or (isinstance(calc, str) and 'EXCH_STOCKS' in calc.upper())
            if equity_hint:
                us_hint = bool(re.search(r'\b(nasdaq|nyse|united states|us stocks|us shares)\b', context)) or country in ('US', 'USA', 'UNITED STATES')
                asset = 'us_equity' if us_hint else 'equity'
                source = 'Broker equity metadata; broker contract specification governs'

    if 'asset_class' in override:
        chosen = override['asset_class']
        if not isinstance(chosen, str) or chosen not in ASSET_CLASSES:
            raise ValueError('Unsupported asset_class override')
        asset = chosen
        source = 'User asset-class override'
    cap = CAPS[asset]
    if 'stop_cap_pct' in override:
        supplied = override['stop_cap_pct']
        if isinstance(supplied, bool):
            raise ValueError('stop_cap_pct must be a finite number from 0.01 to 5')
        cap = _positive(supplied, float('nan'))
        if not math.isfinite(cap) or not .01 <= cap <= 5:
            raise ValueError('stop_cap_pct must be a finite number from 0.01 to 5')
    spread_limit = SPREAD_ATR_LIMITS[asset]
    if 'spread_atr_limit' in override:
        supplied = override['spread_atr_limit']
        if isinstance(supplied, bool):
            raise ValueError('spread_atr_limit must be a finite number greater than 0 and at most 5')
        spread_limit = _positive(supplied, float('nan'))
        if not math.isfinite(spread_limit) or not 0 < spread_limit <= 5:
            raise ValueError('spread_atr_limit must be a finite number greater than 0 and at most 5')
    try:
        digits = max(0, min(12, int(_field(info, 'digits', 2))))
    except (TypeError, ValueError, OverflowError):
        digits = 2
    point = _positive(_field(info, 'point', 0))
    native_tick = _positive(_field(info, 'trade_tick_size', 0))
    note = {
        'gold': 'Gold broker quote; use structural stops and verify broker contract size and trading breaks.',
        'forex': 'Forex broker quote; major and exotic pairs can have different spreads and liquidity.',
        'crypto': 'Crypto broker contract; trading hours, financing and availability depend on the broker.',
        'us_equity': 'US equity or equity CFD adaptation. Completed patterns require manual REVIEW; verify contract terms and the actual trading session.',
        'equity': 'Equity or equity CFD adaptation. Completed patterns require manual REVIEW; exchange and broker sessions need verification.',
        'other': 'Asset class unconfirmed. Pattern references require manual REVIEW; no Gold/Forex price-distance cap is assumed.',
    }[asset]
    return {
        'symbol': symbol, 'label': label, 'asset_class': asset,
        'stop_cap_pct': cap, 'volume_label': 'Broker tick activity',
        'spread_atr_limit': spread_limit,
        'spread_note': 'Research guard: current bid/ask spread divided by completed 1m 20-bar ATR. Thresholds are configurable and not calibrated optimal limits.',
        'review_required': asset in ('us_equity', 'equity', 'other'),
        'note': note, 'risk_note': 'Price-distance cap is not account-risk percentage or position sizing.',
        'min_tick': native_tick or point, 'point': point, 'digits': digits,
        'tick_size_source': 'trade_tick_size' if native_tick else 'point' if point else 'unknown',
        'quote_currency': profit, 'base_currency': base,
        'description': description, 'path': path, 'exchange': exchange,
        'trade_calc_mode': calc, 'classification_source': source,
    }


def _utc_now(now):
    if now is None:
        return datetime.now(UTC)
    if isinstance(now, datetime):
        return now.replace(tzinfo=UTC) if now.tzinfo is None else now.astimezone(UTC)
    return datetime.fromtimestamp(float(now), UTC)


def _nth_sunday(year, month, nth):
    first = datetime(year, month, 1, tzinfo=UTC)
    return 1 + (6 - first.weekday()) % 7 + (nth - 1) * 7


def _last_sunday(year, month):
    last = calendar.monthrange(year, month)[1]
    return last - (datetime(year, month, last).weekday() - 6) % 7


def _local(utc, name):
    if ZoneInfo is not None:
        try:
            return utc.astimezone(ZoneInfo(name)), 'IANA time zone data'
        except (ZoneInfoNotFoundError, ValueError):
            pass
    # Windows often has no IANA database. These current-rule fallbacks cover
    # the clocks used here without installing a network dependency.
    if name == 'Asia/Kolkata':
        return utc.astimezone(IST), 'Fixed IST offset'
    if name == 'Asia/Tokyo':
        return utc.astimezone(timezone(timedelta(hours=9), 'JST')), 'Fixed JST offset'
    if name == 'America/New_York' and utc.year >= 2007:
        begin = datetime(utc.year, 3, _nth_sunday(utc.year, 3, 2), 7, tzinfo=UTC)
        end = datetime(utc.year, 11, _nth_sunday(utc.year, 11, 1), 6, tzinfo=UTC)
        dst = begin <= utc < end
        zone = timezone(timedelta(hours=-4 if dst else -5), 'EDT' if dst else 'EST')
        return utc.astimezone(zone), 'Current US DST-rule fallback (2007 onward)'
    if name == 'Europe/London' and utc.year >= 1996:
        begin = datetime(utc.year, 3, _last_sunday(utc.year, 3), 1, tzinfo=UTC)
        end = datetime(utc.year, 10, _last_sunday(utc.year, 10), 1, tzinfo=UTC)
        dst = begin <= utc < end
        return utc.astimezone(timezone(timedelta(hours=int(dst)), 'BST' if dst else 'GMT')), 'Current UK DST-rule fallback'
    if name == 'UTC':
        return utc, 'UTC'
    raise ValueError('Time zone data unavailable for ' + name)


def _window(utc, name, zone, start_minute, end_minute):
    local, clock_source = _local(utc, zone)
    def at_minute(minute):
        wall = local.replace(hour=minute // 60, minute=minute % 60, second=0, microsecond=0, tzinfo=None)
        value = wall.replace(tzinfo=local.tzinfo)
        # A fixed-offset fallback at 01:00 on a DST-change Sunday may differ
        # from the reference window at 09:30. Resolve the offset at that window.
        for _ in range(2):
            target, _ = _local(value.astimezone(UTC), zone)
            value = wall.replace(tzinfo=target.tzinfo)
        return value
    start, end = at_minute(start_minute), at_minute(end_minute)
    a, b = start.astimezone(IST), end.astimezone(IST)
    day_delta = (b.date() - a.date()).days
    ist_range = a.strftime('%H:%M') + '–' + b.strftime('%H:%M')
    if day_delta:
        ist_range += f' (+{day_delta}d)'
    in_window = local.weekday() < 5 and start <= local < end
    return {
        'name': name, 'timezone': zone, 'local_clock': local.strftime('%H:%M %Z'),
        'date_local': local.date().isoformat(),
        'window_local': start.strftime('%H:%M') + '–' + end.strftime('%H:%M %Z'),
        'window_ist': ist_range + ' IST',
        'in_reference_window': in_window, 'clock_source': clock_source,
    }


def session_context(profile, now=None):
    """Return a weekday/session REFERENCE, never a broker-open/closed signal.

    Holidays, early closes, overnight/extended sessions and broker contract
    sessions are not queried by this helper. The live feed gate must use observed
    quote and candle freshness independently of this display.
    """
    utc = _utc_now(now)
    ist = utc.astimezone(IST)
    asset = profile.get('asset_class', 'other')
    result = {
        'label': 'Broker schedule unknown', 'state': 'unknown', 'timezone': 'UTC',
        'note': 'Verify actual broker trading hours; schedule references do not determine feed freshness.',
        'ist_clock': ist.strftime('%H:%M IST'), 'ist_date': ist.date().isoformat(),
        'reference_only': True, 'windows': [],
    }
    if asset == 'us_equity':
        window = _window(utc, 'US regular core', 'America/New_York', 570, 960)
        result.update(
            label='US core window · reference' if window['in_reference_window'] else 'Outside US core window · reference',
            state='in_reference_window' if window['in_reference_window'] else 'outside_reference_window',
            timezone='America/New_York', local_clock=window['local_clock'],
            window_local=window['window_local'], window_ist=window['window_ist'], windows=[window],
            note='Regular weekday 09:30–16:00 ET reference only. Holidays, early closes, extended sessions and broker CFD hours are not checked.',
        )
    elif asset in ('gold', 'forex'):
        windows = [_window(utc, label, zone, start, end) for label, zone, start, end in (
            ('Tokyo desk', 'Asia/Tokyo', 540, 1080),
            ('London desk', 'Europe/London', 480, 1020),
            ('New York desk', 'America/New_York', 480, 1020),
        )]
        active = [w['name'].replace(' desk', '') for w in windows if w['in_reference_window']]
        result.update(
            label=(' + '.join(active) + ' desks · reference') if active else 'Between desk windows · reference',
            state='in_reference_window' if active else 'outside_reference_window',
            timezone='Multiple local desk clocks', windows=windows,
            note='Illustrative weekday desk windows, not an exchange schedule. Broker breaks, holidays and news are not checked; volatility is not predicted.',
        )
    elif asset == 'crypto':
        result.update(label='Crypto · broker schedule', note='The underlying may trade around the clock; this MT5 contract follows its broker schedule. Use observed feed freshness.')
    elif asset == 'equity':
        result.update(label='Equity session unverified', note='Exchange location is not confirmed. Verify the broker contract and its actual session; no US schedule is assumed.')
    return result
