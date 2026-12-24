"""Aurora 3.2.0: read-only market scanner with demo request mailbox."""
import argparse
import copy
import json
import logging
import math
import os
import secrets
import sys
import tempfile
import threading
import time
import webbrowser
from pathlib import Path
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import urlsplit, parse_qs
from engine import TF, analyze, prepare_context
from markets import classify_symbol, session_context
from market_context import context_transitions, alert_context_text
import early_desk
import liquidity4h
import mtf_zone_retest
from institutional_adapter import InstitutionalAdapter
from institutional_engine import settings as institutional_settings, RULES as INSTITUTIONAL_RULES

ROOT = Path(__file__).resolve().parent
VERSION = '3.2.0'
HOST, PORT = '127.0.0.1', 8765
LOCK = threading.RLock()
STOP = threading.Event()
BROKER_DISCONNECTED = 'MT5 lost its broker connection; waiting for MT5 to reconnect'
def empty_connection(status='Waiting for MT5 account verification', source_id='', connected=False, terminal_path=''):
    """Public fields only; account balances and names are not published or logged."""
    return {'verified': False, 'connected': bool(connected), 'login': None,
            'server': '', 'company': '', 'account_type': 'unknown',
            'terminal_path': terminal_path, 'source_id': source_id, 'status': status}


STATE = {'status': 'Starting scanner', 'symbols': {}, 'catalog': [], 'alerts': [],
         'updated': 0, 'mode': 'MT5', 'version': VERSION, 'scanner': {},
         'connection': empty_connection()}
CONFIG = {
    'watchlist_mode': 'market_watch', 'custom_symbols': [], 'focus_symbol': 'XAUUSD',
    'symbols': {}, 'poll_seconds': 3, 'stale_seconds': 45,
    'market_watch_refresh_seconds': 30, 'history_bars': 500, 'max_symbols': 100,
    'max_history_calls_per_poll': 24, 'reconcile_seconds': 900,
    'terminal_path': '', 'sound': False, 'asset_overrides': {},
}
MODE_FIELDS = {'watchlist_mode', 'custom_symbols', 'focus_symbol'}
CONTROL_FIELDS = MODE_FIELDS | {'institutional'}
NATIVE_TF = {'1m': 'M1', '5m': 'M5', '15m': 'M15', '1H': 'H1', '4H': 'H4', 'Daily': 'D1'}


def symbol_name(value):
    return isinstance(value, str) and 0 < len(value) <= 128 and value == value.strip() and not any(ord(c) < 32 or ord(c) == 127 for c in value)


def normalize_settings(value):
    if not isinstance(value, dict):
        raise ValueError('Configuration must be a JSON object')
    cfg = copy.deepcopy(CONFIG)
    cfg.update(copy.deepcopy(value))
    aliases = cfg.get('symbols', {})
    if not isinstance(aliases, dict) or len(aliases) > 256 or not all(symbol_name(k) and symbol_name(v) for k, v in aliases.items()):
        raise ValueError('symbols must map display labels to exact broker symbols')
    # An older config remains usable; the shipped 3.1 config explicitly uses auto sync.
    if 'watchlist_mode' not in value and aliases:
        cfg['watchlist_mode'] = 'custom'
        cfg['custom_symbols'] = list(dict.fromkeys(aliases.values()))
    # Earlier Jarvis releases saved the whole broker catalog as 'all'.
    if cfg['watchlist_mode'] == 'all':
        cfg['watchlist_mode'] = 'market_watch'
    if cfg['watchlist_mode'] not in ('market_watch', 'custom', 'focus'):
        raise ValueError('Choose market_watch, custom or focus mode')
    names = cfg['custom_symbols']
    if not isinstance(names, list) or len(names) > 256 or not all(symbol_name(s) for s in names):
        raise ValueError('Custom symbols must be a list of exact broker names')
    cfg['custom_symbols'] = list(dict.fromkeys(names))
    if not symbol_name(cfg['focus_symbol']):
        raise ValueError('Choose a valid focus symbol')
    if cfg['watchlist_mode'] == 'custom' and not cfg['custom_symbols']:
        raise ValueError('Select at least one symbol for Custom mode')
    limits = {'poll_seconds': (1, 30), 'stale_seconds': (15, 300),
              'market_watch_refresh_seconds': (5, 300), 'history_bars': (100, 1000),
              'max_symbols': (1, 256), 'max_history_calls_per_poll': (2, 256),
              'reconcile_seconds': (60, 7200)}
    ints = {'history_bars', 'max_symbols', 'max_history_calls_per_poll'}
    for key, (lo, hi) in limits.items():
        v = cfg[key]
        if isinstance(v, bool):
            raise ValueError('Invalid ' + key)
        n = float(v)
        if not math.isfinite(n) or not lo <= n <= hi or (key in ints and n != int(n)):
            raise ValueError(f'{key} must be between {lo} and {hi}')
        cfg[key] = int(n) if key in ints else n
    if not isinstance(cfg['terminal_path'], str) or not isinstance(cfg['sound'], bool):
        raise ValueError('Invalid terminal path or sound setting')
    if not isinstance(cfg['asset_overrides'], dict) or len(cfg['asset_overrides']) > 256:
        raise ValueError('asset_overrides must be an object')
    for name, override in cfg['asset_overrides'].items():
        if not symbol_name(name):
            raise ValueError('Invalid asset override symbol')
        classify_symbol({'name': name}, override)
    cfg['institutional'] = institutional_settings(cfg.get('institutional'))
    return cfg


def config(path=None):
    path = Path(path) if path is not None else ROOT / 'config.json'
    return normalize_settings(json.loads(path.read_text(encoding='utf-8-sig')) if path.exists() else {})


def validate_patch(patch, settings, known=None):
    if not isinstance(patch, dict) or not patch or set(patch) - CONTROL_FIELDS:
        raise ValueError('Only scan scope and institutional model settings can be changed here')
    candidate = normalize_settings({**settings, **patch})
    if known is not None:
        wanted = candidate['custom_symbols'] if candidate['watchlist_mode'] == 'custom' else [candidate['focus_symbol']] if candidate['watchlist_mode'] == 'focus' else []
        unknown = [name for name in wanted if name not in known]
        if unknown:
            raise ValueError('Symbol is not in the synced broker catalog: ' + ', '.join(unknown[:5]) + '. Add the exact broker instrument to MT5 Market Watch and sync first, or choose Auto · visible Market Watch. Do not guess a symbol suffix.')
    return candidate


def atomic_config(path, settings):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temp = None
    try:
        with tempfile.NamedTemporaryFile(mode='w', encoding='utf-8', dir=path.parent, prefix=path.name + '.', suffix='.tmp', delete=False) as f:
            temp = Path(f.name)
            json.dump(settings, f, ensure_ascii=False, indent=2, allow_nan=False)
            f.write('\n'); f.flush(); os.fsync(f.fileno())
        os.replace(temp, path)
    finally:
        if temp and temp.exists():
            temp.unlink()


def pack_rates(rates,seconds):
    if rates is None or len(rates)<101: raise RuntimeError('Insufficient candle history (need 100 completed bars). Open symbol chart in MT5.')
    rows=[]
    for r in rates:
        b={'t':int(r['time']),'o':float(r['open']),'h':float(r['high']),'l':float(r['low']),'c':float(r['close']),'v':int(r['tick_volume'])}
        if not all(math.isfinite(b[k]) and b[k]>0 for k in ('o','h','l','c')) or b['h']<max(b['o'],b['c'],b['l']) or b['l']>min(b['o'],b['c']) or b['v']<0:raise RuntimeError('Malformed candle received')
        if rows and b['t']<=rows[-1]['t']:raise RuntimeError('Non-increasing broker bar times. Reconnect to MT5.')
        rows.append(b)
    # Position zero is current/forming. Its opening timestamp proves the
    # preceding bar has closed, independent of PC clock or fixed UTC offset.
    return [dict(b,end=min(b['t']+seconds,nxt['t'])) for b,nxt in zip(rows,rows[1:])]


def mt5_error(mt5):
    """Keep diagnostic reporting from masking the original native API error."""
    try:return repr(mt5.last_error())
    except Exception as exc:return 'unavailable ('+type(exc).__name__+')'


def fetch_candles(mt5,symbol,timeframes):
    """Read every native timeframe, with symbol/timeframe-specific diagnostics."""
    data={}
    for label,seconds in TF.items():
        # Display labels ("1m", "4H") and durations (60, 14400) are NOT
        # MT5 timeframe enums. The native API requires TIMEFRAME_* constants.
        native=timeframes[label]
        if not isinstance(native,int) or isinstance(native,bool):
            raise RuntimeError(f'{symbol} {label}: internal timeframe mapping must use an MT5 integer constant')
        try:
            rates=mt5.copy_rates_from_pos(symbol,native,0,501)
        except Exception as exc:
            raise RuntimeError(f'{symbol} {label}: candle request failed ({type(exc).__name__}: {exc}); MT5 last_error={mt5_error(mt5)}') from exc
        if rates is None:
            raise RuntimeError(f'{symbol} {label}: MT5 returned no candles; last_error={mt5_error(mt5)}. Open this chart in MT5 and let its history load; Aurora retries automatically.')
        try:
            data[label]=pack_rates(rates,seconds)
        except Exception as exc:
            raise RuntimeError(f'{symbol} {label}: {exc}') from exc
    return data


def send_alerts(pair,new,seen,old,settings,context=None):
    """Baseline existing setups; emit only new observed stage transitions."""
    if old is None:return []
    out=[]
    previous={m['model']:m for m in old}
    for m in new:
        if not m.get('key') or m['stage'] not in ('WATCH','FORMING','READY','REVIEW','INVALIDATED','EXPIRED','CONTEXT'):continue
        p=previous.get(m['model'],{}); stage=m['stage']
        if stage in ('INVALIDATED','EXPIRED') and (p.get('key')!=m['key'] or p.get('stage') not in ('WATCH','FORMING','READY','REVIEW')):continue
        if p.get('key')==m['key'] and p.get('stage')==stage and len(p.get('checks',[]))==len(m['checks']):continue
        totals={mtf_zone_retest.MODEL:len(mtf_zone_retest.RULES),'liquidity4h':len(liquidity4h.RULES),'sniper':8,'five':6,'course15':5,'course4h':5,'flip':6,**{k:len(v) for k,v in INSTITUTIONAL_RULES.items()}}
        total=totals.get(m['model']); n=len(set(m.get('checks',[]))); before=len(set(p.get('checks',[]))) if p.get('key')==m['key'] else 0
        attention=bool(total and stage in ('WATCH','FORMING','READY','REVIEW','CONTEXT') and n*5>=total*3 and before*5<total*3)
        # Dedup stage+progress once per anchor in a backend session.
        key=(pair,m['model'],m['key'],stage,len(m['checks']) if stage in ('FORMING','CONTEXT') or attention else 0)
        if key in seen:continue
        seen.add(key)
        if len(seen)>20000:seen.clear();seen.add(key)
        risk=(context or {}).get('candidates',{}).get(m['model'],{})
        warning_text=alert_context_text(risk)
        message=(f'NEEDS ATTENTION {round(n/total*100)}% - ' if attention else '')+m['reason']+(' '+warning_text if warning_text else '')
        out.append({'id':str(time.time_ns()),'kind':'MODEL','pair':pair,'stage':stage,'model':m['name'],'direction':m['direction'],'message':message,'time':time.time(),'entry':m.get('entry'),'sl':m.get('sl'),'tp':m.get('tp')})
    return out


def send_context_alerts(pair,new,seen,old):
    out=[]
    for watch in context_transitions(pair,new,old,seen):
        if watch.get('kind') != 'candidate_context':continue
        d=watch.get('d')
        direction='Long setup warning' if d==1 else 'Short setup warning' if d==-1 else 'Setup warning'
        out.append({'id':str(time.time_ns()),'kind':'CONTEXT','pair':pair,'stage':'CONTEXT',
                    'model':watch['title'],'direction':direction,
                    'message':watch['message'],'time':time.time(),'watch_kind':watch['kind'],
                    'zone_id':watch.get('zone_id'),'event_t':watch.get('event_t')})
    return out


class CandleCache:
    """One native timeframe. Keep raw forming bar, expose only closed bars."""
    def __init__(self):
        self.raw = []
        self.bars = []
        self.next_probe = 0.0
        self.full_at = None
        self.checked_at = None
        self.error = ''
        self.revision = 0

    def due(self, now, raw_time, seconds):
        if now < self.next_probe:
            return False
        if not self.raw or self.error:
            return True
        return raw_time is not None and (raw_time >= self.raw[-1]['time'] + seconds or self.checked_at is None or now - self.checked_at >= 60)

    def update(self, request, symbol, native, seconds, now, raw_time, settings, budget):
        """Returns calls used. A later opening stamp proves prior bar completion."""
        if budget < 1 or not self.due(now, raw_time, seconds):
            return 0
        used = 0
        limit = settings['history_bars'] + 1
        old = self.bars
        try:
            full = not self.raw or self.full_at is None or now - self.full_at >= settings['reconcile_seconds']
            if full:
                used += 1
                rows = request(symbol, native, limit)
            else:
                used += 1
                probe = request(symbol, native, 2)
                if not probe:
                    raise RuntimeError('No candle history returned')
                opening = probe[-1]['time']
                previous = self.raw[-1]['time']
                if opening < previous:
                    self.full_at = None
                    raise RuntimeError('Broker candle clock moved backwards; reload this history')
                if opening == previous:
                    rows = list({r['time']: r for r in self.raw + probe}.values())
                else:
                    if budget < 2:
                        self.next_probe = now
                        return used
                    count = min(limit, max(3, math.ceil((opening - previous) / seconds) + 2))
                    used += 1
                    extra = request(symbol, native, count)
                    rows = extra if count == limit else list({r['time']: r for r in self.raw + extra}.values())
            rows = sorted(rows, key=lambda r: r['time'])[-limit:]
            packed = pack_rates(rows, seconds)
            self.raw, self.bars = rows, packed
            self.checked_at = now
            if full:
                self.full_at = now
            self.error = ''
            if packed != old:
                self.revision += 1
            remaining = self.raw[-1]['time'] + seconds - (raw_time or self.raw[-1]['time'])
            self.next_probe = now + max(settings['poll_seconds'], min(60, remaining))
        except Exception as exc:
            self.error = str(exc)
            self.next_probe = now + max(3, settings['poll_seconds'])
            # A native exception may be raised before request returns.
            used = max(used, 1)
        return used


class Scanner:
    """All MT5 calls run sequentially in one worker. HTTP never calls MT5."""
    def __init__(self, mt5, settings, clock=None, wall=None):
        self.mt5 = mt5
        self.settings = normalize_settings(settings)
        self.clock = clock or time.monotonic
        self.wall = wall or time.time
        self.times = {tf: getattr(mt5, 'TIMEFRAME_' + name) for tf, name in NATIVE_TF.items()}
        self.initialized = False
        self.catalog = {}
        self.visible = []
        self.runtime = {}
        self.last_sync = None
        self.last_sync_wall = None
        self.sync_error = ''
        self.seen = set()
        self.alerts = []
        self.new_alerts = []
        self.cursor = 0
        self.total_history_calls = 0
        self.total_cache_hits = 0
        self.last_state = None
        self.needs_sync = True
        self.scan_cycles = 0
        self.last_cycle_start = None
        self.institutional = InstitutionalAdapter(ROOT)
        self._identity = None
        self._logged_identity = None
        self._source_session = secrets.token_urlsafe(12)
        self._source_generation = 0
        self.connection = empty_connection(source_id=self.source_id,
                                           terminal_path=self.settings['terminal_path'])

    @property
    def source_id(self):
        # Opaque UI invalidation token. It contains no login, server or local path.
        return self._source_session + ':' + str(self._source_generation)

    @staticmethod
    def _identity_text(value):
        if not isinstance(value, str) or any(ord(c) < 32 or ord(c) == 127 for c in value):
            return ''
        return value.strip()

    def _read_connection(self):
        """Read only the identity needed to keep broker data separated.

        The MT5 account object stays local to this method. Never serialize it or
        include an exception's representation, which could contain private data.
        """
        observed = empty_connection(source_id=self.source_id,
                                    terminal_path=self.settings['terminal_path'])
        try:
            terminal = self.mt5.terminal_info()
            if terminal is None:
                observed['status'] = 'Local MT5 API unavailable; reconnecting'
                return None, observed
            observed['connected'] = bool(getattr(terminal, 'connected', False))
            path = self._identity_text(getattr(terminal, 'path', '')) or self.settings['terminal_path']
            data_path = self._identity_text(getattr(terminal, 'data_path', ''))
            observed['terminal_path'] = path
        except Exception:
            observed['status'] = 'MT5 terminal identity unavailable; reconnecting'
            return None, observed
        if not observed['connected']:
            observed['status'] = BROKER_DISCONNECTED
            return None, observed
        try:
            account = self.mt5.account_info()
            login = getattr(account, 'login', None)
            server = self._identity_text(getattr(account, 'server', ''))
            if isinstance(login, bool) or not isinstance(login, int) or login <= 0 or not server:
                raise ValueError('Incomplete account identity')
            company = self._identity_text(getattr(account, 'company', ''))
            account_type = {0: 'demo', 1: 'contest', 2: 'real'}.get(getattr(account, 'trade_mode', None), 'unknown')
        except Exception:
            observed['status'] = 'MT5 account identity unavailable; keep the intended account connected in MT5. Retrying automatically.'
            return None, observed
        observed.update(verified=True, login=login, server=server, company=company,
                        account_type=account_type, status='Verified MT5 account and terminal')
        return (login, server, path, data_path), observed

    def _reset_market_source(self):
        """Discard every item that could belong to a previous account/source."""
        self._source_generation += 1
        self.runtime = {}
        self.catalog = {}
        self.visible = []
        self.last_sync = None
        self.last_sync_wall = None
        self.sync_error = ''
        self.needs_sync = True
        self.seen = set()
        self.alerts = []
        self.new_alerts = []
        self.cursor = 0
        self.last_state = None

    def _accept_connection(self, identity, observed, force_sync):
        changed = identity != self._identity
        if changed or force_sync:
            self._reset_market_source()
        self._identity = identity
        self.connection = {**observed, 'source_id': self.source_id}
        if self._logged_identity != identity:
            print('MT5 source verified')
            self._logged_identity = identity
        return changed

    def _invalidate_connection(self, observed, status):
        if self._identity is not None or self.runtime or self.catalog or self.alerts or self.seen:
            self._reset_market_source()
        self._identity = None
        self.connection = {**observed, 'verified': False, 'source_id': self.source_id,
                           'status': status}

    def apply_settings(self, patch):
        # The HTTP admission check uses its current catalog. By the next worker
        # cycle a symbol may have disappeared; keep that a per-symbol data error.
        candidate = validate_patch(patch, self.settings)
        changed = any(candidate[k] != self.settings[k] for k in MODE_FIELDS)
        self.settings = candidate
        if changed:
            self.needs_sync = True
            for item in self.runtime.values():
                item['baseline'] = None
                item['context_baseline'] = None
        return copy.deepcopy(self.settings)

    def close(self):
        if self.initialized:
            try:
                self.mt5.shutdown()
            except Exception:
                pass
            finally:
                self.initialized = False

    def _sync(self, now):
        rows = self.mt5.symbols_get()
        if rows is None:
            raise RuntimeError('Market Watch sync failed: ' + mt5_error(self.mt5))
        visible = [r.name for r in rows if bool(getattr(r, 'visible', False)) and symbol_name(getattr(r, 'name', None))]
        wanted = set(visible) | set(self.settings['custom_symbols']) | {self.settings['focus_symbol']} | set(self.settings['symbols'].values())
        # Filter metadata before touching quotes/history: do not subscribe to the entire broker catalog.
        infos = {r.name: r for r in rows if getattr(r, 'name', None) in wanted}
        for name in wanted - set(infos):
            info = self.mt5.symbol_info(name)
            if info is not None:
                infos[name] = info
        self.catalog = infos
        self.visible = list(dict.fromkeys(visible))
        self.last_sync, self.last_sync_wall = now, self.wall()
        self.sync_error = ''
        self.needs_sync = False

    def _active(self):
        mode = self.settings['watchlist_mode']
        names = self.visible if mode == 'market_watch' else self.settings['custom_symbols'] if mode == 'custom' else [self.settings['focus_symbol']]
        return list(dict.fromkeys(names))[:self.settings['max_symbols']]

    def _new_runtime(self, symbol):
        return {'symbol': symbol, 'caches': {tf: CandleCache() for tf in TF},
                'key': None, 'changed': None, 'quote': None, 'quote_error': '',
                'baseline': None, 'context_baseline': None, 'context': None, 'revisions': {}, 'analysis': None,
                'analysis_at': None, 'selected': False, 'profile': None,
                'last_live_at': None, 'alert_gap': False}

    def _request(self, symbol, native, count):
        if type(native) is not int:
            raise RuntimeError('Internal timeframe must be an MT5 numeric constant')
        tf = next((label for label, value in self.times.items() if native == value), str(native))
        self.total_history_calls += 1
        try:
            rates = self.mt5.copy_rates_from_pos(symbol, native, 0, int(count))
        except Exception as exc:
            raise RuntimeError(f'{symbol} {tf}: {type(exc).__name__}: {exc}; MT5 last_error={mt5_error(self.mt5)}') from exc
        if rates is None:
            raise RuntimeError(f'{symbol} {tf}: no history; MT5 last_error={mt5_error(self.mt5)}')
        rows = []
        for r in rates:
            row = {'time': int(r['time']), 'open': float(r['open']), 'high': float(r['high']),
                   'low': float(r['low']), 'close': float(r['close']), 'tick_volume': int(r['tick_volume'])}
            if rows and row['time'] <= rows[-1]['time']:
                raise RuntimeError(f'{symbol} {tf}: non-increasing candle timestamps')
            if not all(math.isfinite(row[k]) and row[k] > 0 for k in ('open', 'high', 'low', 'close')):
                raise RuntimeError(f'{symbol} {tf}: invalid OHLC values')
            if row['high'] < max(row['open'], row['close'], row['low']) or row['low'] > min(row['open'], row['close']) or row['tick_volume'] < 0:
                raise RuntimeError(f'{symbol} {tf}: malformed candle')
            rows.append(row)
        return rows

    def _quote(self, item, now):
        name = item['symbol']
        try:
            meta = self.catalog.get(name)
            if meta is None:
                raise RuntimeError('Symbol unavailable on this broker: ' + name + '. In Scan scope, choose Auto · visible Market Watch, Apply scope, then Sync Market Watch. Use the exact symbol shown in MT5; do not guess a suffix.')
            if not item['selected']:
                if not bool(getattr(meta, 'select', False)) and not self.mt5.symbol_select(name, True):
                    raise RuntimeError('Could not select ' + name + ': ' + mt5_error(self.mt5))
                item['selected'] = True
            profile = classify_symbol(meta, self.settings['asset_overrides'].get(name))
            item['profile'] = profile
            tick = self.mt5.symbol_info_tick(name)
            if tick is None:
                raise RuntimeError('No quote received: ' + mt5_error(self.mt5))
            bid, ask, raw_time = float(tick.bid), float(tick.ask), int(tick.time)
            if not math.isfinite(bid) or not math.isfinite(ask) or bid <= 0 or ask < bid or raw_time <= 0:
                raise RuntimeError('No valid bid/ask quote; broker may be inactive or outside its session')
            key = (int(getattr(tick, 'time_msc', raw_time * 1000)), bid, ask)
            if item['key'] is not None and key != item['key']:
                if key[0] < item['key'][0]:
                    item.update(changed=None, baseline=None, context_baseline=None, context=None, analysis=None, revisions={}, last_live_at=None, alert_gap=False)
                    item['caches'] = {tf: CandleCache() for tf in TF}
                else:
                    item['changed'] = now
            item['key'] = key
            spread = ask - bid
            item['quote'] = {'bid': bid, 'ask': ask, 'spread': spread, 'spread_pct': spread / bid * 100,
                'raw_time': raw_time, 'clock_delta': round(self.wall() - raw_time, 1),
                'digits': profile['digits'], 'crypto': profile['asset_class'] == 'crypto',
                'asset_class': profile['asset_class'], 'stop_cap_pct': profile['stop_cap_pct'],
                'spread_atr_limit': profile['spread_atr_limit'],
                'review_required': profile['review_required'], 'min_tick': profile['min_tick'],
                'trade_mode': getattr(meta, 'trade_mode', None)}
            item['quote_error'] = ''
        except Exception as exc:
            item['quote_error'] = str(exc)
            item['changed'] = None
            item['baseline'] = None
            item['context_baseline'] = None
            item['last_live_at'] = None
            item['alert_gap'] = False

    def _result(self, name, now, connected=True):
        item = self.runtime[name]
        q = item['quote']
        profile = item['profile'] or classify_symbol({'name': name}, self.settings['asset_overrides'].get(name))
        caches = item['caches']
        complete = all(len(c.bars) >= 100 for c in caches.values())
        errors = [f'{tf}: {c.error}' for tf, c in caches.items() if c.error]
        overdue = [tf for tf,c in caches.items() if q and c.raw and
                   q['raw_time']-c.raw[-1]['time']>TF[tf]+max(180,min(3600,TF[tf]//4))]
        age = None if item['changed'] is None else max(0, now - item['changed'])
        lag = q['raw_time'] - caches['1m'].bars[-1]['end'] if q and caches['1m'].bars else None
        live = bool(connected and q and not item['quote_error'] and complete and not errors and not overdue and age is not None and age <= self.settings['stale_seconds'] and lag is not None and -120 <= lag <= 180)
        if not connected:
            feed, status = 'ERROR', 'MT5 disconnected; cached analysis only'
        elif item['quote_error']:
            feed, status = 'NO_QUOTE', item['quote_error']
        elif errors:
            feed, status = 'ERROR', errors[0] + ' · retrying automatically'
        elif not complete:
            ready = sum(len(c.bars) >= 100 for c in caches.values())
            feed, status = 'LOADING', f'Loading candle history: {ready}/6 timeframes'
        elif overdue:
            feed, status = 'STALE', 'Native candle history has not advanced: '+', '.join(overdue)+'; waiting for MT5 synchronization'
        elif not live:
            feed, status = 'STALE' if age is not None or lag is not None and (lag < -120 or lag > 180) else 'WAIT', 'Waiting for changed quotes and synchronized completed candles'
        else:
            feed, status = 'LIVE', 'Quote updates observed · completed candles synchronized'
        # A short symbol-level quote/candle freshness gap is not a new feed.
        # Keep the last LIVE observation for at most 90 seconds (or 2x the
        # configured quote timeout, whichever is smaller). Never alert from
        # stale data; compare only the first recovered LIVE snapshot.
        last_live = item.get('last_live_at')
        gap_limit = min(90, 2 * self.settings['stale_seconds'])
        short_gap = (connected and not item['quote_error'] and not errors and complete
                     and last_live is not None and 0 <= now - last_live <= gap_limit)
        if not live:
            if short_gap and item['baseline'] is not None:
                item['alert_gap'] = True
            else:
                item.update(baseline=None, context_baseline=None, last_live_at=None, alert_gap=False)
        elif last_live is not None and now - last_live > gap_limit:
            item.update(baseline=None, context_baseline=None, alert_gap=False)
        # Structure work happens only for changed closed candles. Price-location,
        # expiry and spread checks are re-evaluated on each fresh snapshot.
        if complete and not errors and q and connected and not item['quote_error']:
            revisions = {tf: c.revision for tf, c in caches.items()}
            changed = [tf for tf in TF if revisions[tf] != item['revisions'].get(tf)]
            data = {tf: c.bars for tf, c in caches.items()}
            try:
                if changed or item['context'] is None:
                    item['context'] = prepare_context(data, item['context'], changed)
                    item['revisions'] = revisions
                else:
                    self.total_cache_hits += len(TF)
                item['analysis'] = analyze(data, q, context=item['context'],include_sniper=True, include_legacy=False)
                item['analysis']['models'].append(liquidity4h.live(item,self.institutional.root,name,data,q))
                try:
                    item['analysis']['models'].append(mtf_zone_retest.live(item,data,q,item["context"]["states"]["1H"]["d"]))
                except Exception:
                    logging.exception("MTF Liquidity scan failed for %s", name)
                # Independent additive model output; no changes to core SMC engine.
                try:
                    item['analysis']['models'] += self.institutional.models(self,name,data,q,live,now)
                except Exception as exc:
                    item['institutional_error'] = type(exc).__name__
                item['analysis_at'] = now
                if live:
                    risk_context=item['analysis'].get('context',{})
                    additions = send_alerts(name, item['analysis']['models'], self.seen, item['baseline'], self.settings,risk_context)
                    additions += send_context_alerts(name,risk_context.get('watches',[]),self.seen,item.get('context_baseline'))
                    for alert in additions:
                        if item['alert_gap']:
                            alert['after_feed_gap'] = True
                            alert['message'] += ' (Observed on fresh feed recovery; not a replay of missed signals.)'
                        alert['symbol'] = name
                        alert['pair'] = profile['label']
                        # Include the exact broker instrument in the dedup namespace.
                    self.new_alerts.extend(additions)
                    item['baseline'] = copy.deepcopy(item['analysis']['models'])
                    item['context_baseline'] = copy.deepcopy(risk_context.get('watches',[]))
                    item['last_live_at'] = now
                    item['alert_gap'] = False
            except Exception as exc:
                live, feed, status = False, 'ERROR', 'Analysis unavailable: ' + str(exc)
                item.update(baseline=None, context_baseline=None, last_live_at=None, alert_gap=False)
        result = {
            'symbol': name, 'label': profile['label'], 'pair': profile['label'],
            'profile': profile, 'session': session_context(profile, self.wall()),
            'live': live, 'feed_state': feed, 'status': status, 'quote': q,
            'quote_age_observed': round(age, 1) if age is not None else None,
            'bar_lag_seconds': lag, 'alert_monitor': 'tracking' if live and item['baseline'] is not None else 'short_gap' if item['alert_gap'] else 'waiting', 'analysis_age': round(now - item['analysis_at'], 1) if item['analysis_at'] is not None else None,
            'timeframes': {tf: {'bars': len(c.bars), 'status': 'error' if c.error else 'ready' if c.bars else 'loading',
                                'closed_at': c.bars[-1]['end'] if c.bars else None, 'error': c.error} for tf, c in caches.items()},
            'analysis': item['analysis'], 'summary': None,
        }
        a = item['analysis']
        if a:
            result['summary'] = {'frames': {tf: {k: frame.get(k) for k in ('bias', 'd', 'last', 'protected', 'phase')} for tf, frame in a['frames'].items()},
                                 'models': a['models'], 'rvol': a['rvol'], 'closed_at': a['closed_at'],
                                 'spread_atr': a.get('spread_atr'), 'context': a.get('context')}
        return result

    def poll(self, force_sync=False):
        started = self.clock()
        interval = None if self.last_cycle_start is None else round(started - self.last_cycle_start, 2)
        self.last_cycle_start = started
        self.scan_cycles += 1
        before_calls = self.total_history_calls
        self.new_alerts = []
        connected = False
        status = 'Connected to MT5'
        warning = ''
        observed = empty_connection(source_id=self.source_id,
                                    terminal_path=self.settings['terminal_path'])
        try:
            if not self.initialized:
                path = self.settings['terminal_path']
                self.initialized = self.mt5.initialize(path, timeout=10000) if path else self.mt5.initialize(timeout=10000)
                if not self.initialized:
                    raise RuntimeError('MT5 initialize failed: ' + mt5_error(self.mt5))
            identity, observed = self._read_connection()
            if identity is None:
                raise RuntimeError(observed['status'])
            self._accept_connection(identity, observed, force_sync)
            connected = True
            if force_sync or self.needs_sync or self.last_sync is None or started - self.last_sync >= self.settings['market_watch_refresh_seconds']:
                try:
                    self._sync(started)
                except Exception as exc:
                    self.sync_error = str(exc)
                    self.last_sync = started
                    self.needs_sync = False
            names = self._active()
            self.runtime = {name: self.runtime.get(name) or self._new_runtime(name) for name in names}
            for name in names:
                self._quote(self.runtime[name], self.clock())
            # Round-robin work budget: one slow/unavailable symbol cannot consume
            # unlimited history requests or starve the rest of Market Watch.
            if names:
                start = self.cursor % len(names)
                work = names[start:] + names[:start]
                # Focus mode already has one active symbol. Auto/custom keep a
                # true rotation, including when the focused symbol has no data.
                budget = self.settings['max_history_calls_per_poll']
                # During regular scanning, prioritize due execution-bar
                # rollovers (M1, then M5) ahead of slow-TF reconciliation.
                # Leave cold-cache bootstrap in the existing round-robin path.
                tasks = [(name, tf) for name in work if not self.runtime[name]['quote_error']
                         for tf in TF]
                warm = all(self.runtime[name]['caches'][tf].raw for name, tf in tasks)
                def priority(task):
                    name, tf = task
                    item = self.runtime[name]
                    cache = item['caches'][tf]
                    raw = item['quote']['raw_time'] if item['quote'] else None
                    if (tf in ('1m', '5m') and raw is not None and cache.raw and not cache.error
                            and raw >= cache.raw[-1]['time'] + TF[tf]
                            and cache.due(self.clock(), raw, TF[tf])):
                        return 0 if tf == '1m' else 1
                    return 2
                if warm:
                    # Reserve at least a quarter of the budget for other due
                    # histories; this prevents a busy M1 feed starving them.
                    urgent = [task for task in tasks if priority(task) < 2]
                    urgent.sort(key=priority)
                    attempted = set()
                    reserve = max(2, budget // 4)
                    for name, tf in urgent:
                        if budget <= reserve:
                            break
                        item = self.runtime[name]
                        cache = item['caches'][tf]
                        used = cache.update(self._request, name, self.times[tf], TF[tf], self.clock(), item['quote']['raw_time'], self.settings, budget)
                        budget -= used
                        attempted.add((name, tf))
                    tasks = [task for task in tasks if task not in attempted]
                    # Service other histories before any remaining urgent work
                    # with the reserved calls. Preserve rotation within tiers.
                    tasks.sort(key=lambda task: priority(task) < 2)
                for name, tf in tasks:
                    if budget <= 0:
                        break
                    item = self.runtime[name]
                    cache = item['caches'][tf]
                    used = cache.update(self._request, name, self.times[tf], TF[tf], self.clock(), item['quote']['raw_time'] if item['quote'] else None, self.settings, budget)
                    budget -= used
                    if budget <= 0:
                        self.cursor = (names.index(name) + 1) % len(names)
                        break
                else:
                    self.cursor = (start + 1) % len(names)
            requested = len(self.visible) if self.settings['watchlist_mode'] == 'market_watch' else len(self.settings['custom_symbols']) if self.settings['watchlist_mode'] == 'custom' else 1
            if requested > len(names):
                warning = f'{requested} instruments requested; scanning first {len(names)} under the configured limit. Increase max_symbols in config.json if needed.'
            missing = [name for name in names if name not in self.catalog]
            if missing and self.settings['watchlist_mode'] in ('custom', 'focus'):
                scope_warning = 'Saved symbols unavailable on this broker: ' + ', '.join(missing[:5]) + '. Choose Scan scope → Auto · visible Market Watch → Apply scope → Sync Market Watch, then select exact MT5 symbols. Saved settings were kept; no suffix was guessed.'
                warning = ' · '.join(x for x in (warning, scope_warning) if x)
            # Check again before analysis or alerts. An observed account/terminal
            # switch during native reads invalidates the entire cycle.
            after_identity, observed = self._read_connection()
            if after_identity is None:
                raise RuntimeError(observed['status'])
            if after_identity != identity:
                raise RuntimeError('MT5 account, server or terminal changed during the scan; discarding this cycle and reloading broker data.')
            self.connection = {**observed, 'source_id': self.source_id}
        except Exception as exc:
            status = str(exc)
            connected = False
            # A responsive local terminal reconnects to its own broker.
            # An IPC failure requires a fresh attachment instead.
            if status != BROKER_DISCONNECTED:
                self.close()
            self._invalidate_connection(observed, status)
            warning = ''
        self.institutional.begin_cycle()
        results = {name: self._result(name, self.clock(), connected) for name in self.runtime}
        self.alerts = (self.alerts + self.new_alerts)[-300:]
        active = set(results)
        catalog = []
        for name, info in self.catalog.items():
            try:
                p = classify_symbol(info, self.settings['asset_overrides'].get(name))
                catalog.append({'symbol': name, 'label': p['label'], 'asset_class': p['asset_class'],
                                'visible': name in self.visible, 'selected': name in active, 'profile': p})
            except Exception:
                continue
        state = {'version': VERSION, 'status': status, 'mode': 'MT5', 'server_time': self.wall(),
            'symbols': results, 'catalog': catalog, 'alerts': self.alerts,
            'connection': copy.deepcopy(self.connection),
            'scanner': {k: copy.deepcopy(self.settings[k]) for k in CONTROL_FIELDS}}
        state['scanner'].update(total_visible=len(self.visible), total_scanning=len(results), limit=self.settings['max_symbols'],
            warning=' · '.join(x for x in (warning, self.sync_error) if x), last_sync=self.last_sync_wall,
            loop_ms=round((self.clock() - started) * 1000, 1), history_calls=self.total_history_calls - before_calls,
            cache_hits=self.total_cache_hits, market_watch_refresh_seconds=self.settings['market_watch_refresh_seconds'],
            loading_count=sum(s['feed_state'] == 'LOADING' for s in results.values()),
            poll_seconds=self.settings['poll_seconds'], cycle_number=self.scan_cycles,
            cycle_interval_seconds=interval,
            alert_tracking=sum(s['alert_monitor'] == 'tracking' for s in results.values()),
            alert_short_gap=sum(s['alert_monitor'] == 'short_gap' for s in results.values()),
            new_alert_count=len(self.new_alerts))
        self.last_state = state
        return state


def publish(status, results, alerts, mode='MT5'):
    """Compatibility helper for engine tests; worker publishes richer snapshots."""
    with LOCK:
        STATE.update(status=status, symbols=results, updated=time.monotonic(), mode=mode)
        STATE['alerts'] = (STATE.get('alerts', []) + alerts)[-300:]


def publish_state(value):
    with LOCK:
        STATE.clear()
        STATE.update(value, updated=time.monotonic())
        STATE.setdefault('connection', empty_connection(status=value.get('status', 'Waiting for MT5 account verification')))


def raw_snapshot():
    with LOCK:
        result = dict(STATE)
        age = time.monotonic() - result.get('updated', 0) if result.get('updated') else None
        result['worker_age'] = round(age, 1) if age is not None else None
        if age is None or age > 30:
            result['status'] = 'Waiting for scanner / worker unresponsive'
            previous = result.get('connection', {})
            result['connection'] = empty_connection(status='Scanner worker is stale; account source cannot be verified',
                source_id=previous.get('source_id', ''), terminal_path=previous.get('terminal_path', ''))
            result.update(symbols={}, catalog=[], alerts=[])
        result.setdefault('connection', empty_connection(status=result.get('status', 'Waiting for MT5 account verification')))
        return result


def build_response(value, selected=''):
    """Every board row, full candle arrays only for the selected chart."""
    result = dict(value)
    symbols = value.get('symbols', {})
    if selected not in symbols:
        preferred = value.get('scanner', {}).get('focus_symbol', '')
        selected = preferred if value.get('scanner', {}).get('watchlist_mode')=='focus' and preferred in symbols else next(iter(symbols), '')
    result['selected_symbol'] = selected
    result['symbols'] = {k: dict(v) for k, v in symbols.items()}
    for key, row in result['symbols'].items():
        if key != selected:
            row.pop('analysis', None)
    result.pop('updated', None)
    return result


def snapshot(selected=''):
    return build_response(raw_snapshot(), selected)


class AuroraServer(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, settings, port=PORT, config_path=None):
        super().__init__((HOST, port), Handler)
        self.control_lock = threading.RLock()
        self.settings = normalize_settings(settings)
        self.config_path = Path(config_path) if config_path is not None else ROOT / 'config.json'
        self.csrf_token = secrets.token_urlsafe(32)
        self.revision = 0
        self.sync_revision = 0
        self.state_provider = raw_snapshot

    def read_controls(self):
        with self.control_lock:
            return copy.deepcopy(self.settings), self.revision, self.sync_revision


class Handler(BaseHTTPRequestHandler):
    def log_message(self, *args):
        pass

    def _host_ok(self):
        return self.headers.get('Host') in (f'{HOST}:{self.server.server_port}', f'localhost:{self.server.server_port}')

    def _reply(self, payload, status=200, mime='application/json; charset=utf-8'):
        if not isinstance(payload, bytes):
            payload = json.dumps(payload, allow_nan=False, ensure_ascii=False).encode('utf-8')
        self.send_response(status)
        self.send_header('Content-Type', mime)
        self.send_header('Cache-Control', 'no-store')
        self.send_header('X-Content-Type-Options', 'nosniff')
        self.send_header('X-Frame-Options', 'DENY')
        self.send_header('Content-Length', str(len(payload)))
        self.end_headers()
        try:
            self.wfile.write(payload)
        except (BrokenPipeError, ConnectionResetError, ConnectionAbortedError):
            pass

    def do_GET(self):
        if not self._host_ok():
            self._reply({'error': 'Local host only'}, 403); return
        parsed = urlsplit(self.path)
        if parsed.path in ('/', '/SMT_Trading_Journal.html'):
            self._reply((ROOT / 'SMT_Trading_Journal.html').read_bytes(), mime='text/html; charset=utf-8')
        elif parsed.path == '/api/state':
            selected = parse_qs(parsed.query).get('symbol', [''])[0]
            response = build_response(self.server.state_provider(), selected)
            response['csrf_token'] = self.server.csrf_token
            response['early_desk'] = early_desk.public(ROOT / 'strategy_execution', response)
            self._reply(response)
        elif parsed.path == '/favicon.ico':
            self._reply(b'', status=204, mime='image/x-icon')
        else:
            self._reply({'error': 'Not found'}, 404)

    def do_POST(self):
        if not self._host_ok():
            self._reply({'error': 'Local host only'}, 403); return
        allowed_origins = {f'http://{HOST}:{self.server.server_port}', f'http://localhost:{self.server.server_port}'}
        origin = self.headers.get('Origin')
        token = self.headers.get('X-Aurora-Token', '')
        if (origin is not None and origin not in allowed_origins) or self.headers.get('Sec-Fetch-Site') == 'cross-site' or not secrets.compare_digest(token, self.server.csrf_token):
            self._reply({'error': 'Refresh the local Aurora page before changing scanner settings'}, 403); return
        if self.headers.get('Content-Type', '').split(';')[0].strip().lower() != 'application/json':
            self._reply({'error': 'JSON required'}, 415); return
        try:
            length = int(self.headers.get('Content-Length', '0'))
            if not 0 < length <= 65536:
                raise ValueError('Request body must be between 1 and 65536 bytes')
            payload = json.loads(self.rfile.read(length), parse_constant=lambda _: (_ for _ in ()).throw(ValueError('Non-finite JSON number')))
            path = urlsplit(self.path).path
            if path == '/api/early/execute':
                # A trading click requires a same-origin browser POST, the
                # scanner CSRF token, and a current executor-issued offer.
                if origin not in allowed_origins:
                    self._reply({'error':'Same-origin Aurora page required'},403); return
                result=early_desk.queue(getattr(self.server,'desk_folder',ROOT / 'strategy_execution'), self.server.state_provider(), payload)
                self._reply(result,202); return
            if path == '/api/sync':
                if payload != {}:
                    raise ValueError('Sync requires an empty JSON object')
                with self.server.control_lock:
                    self.server.sync_revision += 1
                self._reply({'ok': True, 'message': 'Market Watch sync queued for the next scan'}); return
            if path != '/api/settings':
                self._reply({'error': 'Not found'}, 404); return
            with self.server.control_lock:
                state = self.server.state_provider()
                known = {c['symbol'] for c in state.get('catalog', [])}
                updated = validate_patch(payload, self.server.settings, known)
                atomic_config(self.server.config_path, updated)
                self.server.settings = updated
                self.server.revision += 1
            self._reply({'ok': True, 'message': 'Scan settings saved; applying on the next scan'})
        except (ValueError, TypeError, UnicodeError) as exc:
            self._reply({'error': str(exc)}, 400)
        except OSError:
            self._reply({'error': 'Could not save config.json. Check that the extracted folder is writable; settings were not changed.'}, 500)


def create_server(settings, port=PORT, config_path=None):
    return AuroraServer(settings, port, config_path)


def worker(settings, server=None):
    try:
        import MetaTrader5 as mt5
    except ImportError:
        publish_state({'version': VERSION, 'mode': 'MT5', 'status': 'MetaTrader5 package missing. Run python -m pip install MetaTrader5', 'symbols': {}, 'catalog': [], 'alerts': [], 'scanner': {}})
        return
    scanner = Scanner(mt5, settings)
    revision, sync_revision = -1, -1
    errors = {}
    try:
        while not STOP.is_set():
            started = time.monotonic()
            force_sync = False
            if server is not None:
                cfg, new_revision, new_sync = server.read_controls()
                if new_revision != revision:
                    # Only the main worker mutates scanner state or calls MT5.
                    scanner.apply_settings({k: cfg[k] for k in CONTROL_FIELDS})
                    revision = new_revision
                force_sync = new_sync != sync_revision
                sync_revision = new_sync
            state = scanner.poll(force_sync)
            publish_state(state)
            for name, item in state['symbols'].items():
                error = item['status'] if item['feed_state'] in ('ERROR', 'NO_QUOTE') else ''
                if error and errors.get(name) != error:
                    print(name + ' | ' + error, flush=True)
                elif not error and errors.get(name):
                    print(name + ' | feed recovered', flush=True)
                errors[name] = error
            for alert in scanner.new_alerts:
                print(f"{alert['symbol']} | {alert['stage']} | {alert['model']} | {alert['message']}", flush=True)
            if scanner.new_alerts and scanner.settings.get('sound') and sys.platform == 'win32':
                try:
                    import winsound
                    winsound.MessageBeep(winsound.MB_ICONASTERISK)
                except Exception:
                    pass
            elapsed = time.monotonic() - started
            STOP.wait(max(.1, scanner.settings['poll_seconds'] - elapsed))
    except Exception as exc:
        publish_state({'version': VERSION, 'mode': 'MT5', 'status': 'Scanner stopped: ' + str(exc), 'symbols': {}, 'catalog': [], 'alerts': [], 'scanner': {}})
    finally:
        scanner.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--no-browser', action='store_true')
    args = parser.parse_args()
    try:
        settings = config()
        server = create_server(settings)
    except (OSError, ValueError, TypeError) as exc:
        print('Could not start Aurora: ' + str(exc) + '\nCheck config.json and close any older Aurora process using port 8765.')
        return 1
    url = f'http://{HOST}:{PORT}/'
    print(f'AURORA {VERSION} | Multi-Market Intelligence\n{url}\nMode: {settings["watchlist_mode"]} | Visible Market Watch discovery\nKeep MT5 and this window open. Ctrl+C stops scanning.\nRead-only market feed. Demo early-entry clicks are queued for the separately armed executor; this bridge never sends orders.', flush=True)
    thread = threading.Thread(target=worker, args=(settings, server), daemon=True)
    thread.start()
    if not args.no_browser:
        threading.Timer(.7, lambda: webbrowser.open(url)).start()
    try:
        server.serve_forever(poll_interval=.5)
    except KeyboardInterrupt:
        pass
    finally:
        STOP.set(); server.server_close(); thread.join(timeout=5)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
