"""Multi-market bridge regressions; all market data is explicitly synthetic.

No MetaTrader installation, account, network feed or trading permission is used.
The API double enforces native timeframe types at the same boundary that broke
in Aurora 3.0, and models independently failing instruments and candle rollover.
"""
import copy
import json
import math
import tempfile
import threading
import types
import unittest
import urllib.error
import urllib.parse
import urllib.request
from pathlib import Path
from unittest.mock import patch

import aurora


TIMEFRAMES = {
    '1m': (1, 60), '5m': (5, 300), '15m': (15, 900),
    '1H': (16385, 3600), '4H': (16388, 14400), 'Daily': (16408, 86400),
}
NATIVE_NAMES = ('M1', 'M5', 'M15', 'H1', 'H4', 'D1')
VISIBLE_SYMBOLS = (
    'XAUUSD.a', 'EURUSD.pro', 'GBPUSD', 'USDCHF', 'USDJPY', 'AUDUSD',
    'NZDUSD', 'USDCAD', 'USDCNH', 'USDSEK', 'AMD', 'MSFT', 'INTC', 'NVDA',
)


class FakeClock:
    """Separate monotonic and wall/feed clocks, advanced explicitly by a test."""
    def __init__(self):
        self.mono = 1000.0
        self.epoch = 1_797_000_010.0

    def advance(self, seconds):
        self.mono += seconds
        self.epoch += seconds


def symbol_info(name, visible=True, selected=True):
    raw = name.split('.')[0]
    is_gold = raw == 'XAUUSD'
    is_stock = raw in ('AMD', 'MSFT', 'INTC', 'NVDA')
    base = '' if is_stock else raw[:3]
    profit = 'USD' if is_stock else raw[3:6]
    digits = 2 if is_gold or is_stock else 3 if profit == 'JPY' else 5
    return types.SimpleNamespace(
        name=name, description=name + ' synthetic instrument',
        path='Stocks\\US' if is_stock else 'Metals' if is_gold else 'Forex',
        currency_base=base, currency_profit=profit, currency_margin=profit,
        visible=visible, select=selected, digits=digits, point=10.0 ** -digits,
        trade_tick_size=10.0 ** -digits,
        trade_tick_value=1.0, trade_contract_size=1.0 if is_stock else 100.0,
        volume_min=1.0 if is_stock else 0.01, volume_step=1.0 if is_stock else 0.01,
        volume_max=10000.0, trade_mode=4, trade_calc_mode=2 if is_stock else 0,
    )


class MultiMT5(types.ModuleType):
    """Strict read-only native boundary with mutable Market Watch and history."""
    __version__ = 'synthetic-test-double'

    def __init__(self, clock, visible=VISIBLE_SYMBOLS):
        super().__init__('MetaTrader5')
        self.clock = clock
        self.instruments = {name: symbol_info(name) for name in visible}
        # Conversion symbols can be selected by MT5 without appearing in Market Watch.
        self.instruments['EURGBP.hidden'] = symbol_info('EURGBP.hidden', visible=False, selected=True)
        self.requests = []
        self.quote_requests = []
        self.selections = []
        self.calls = []
        self.failures = {}
        self.available_bars = {}
        self.frozen_quotes = {}
        self.missing_quotes = set()
        self.connected = True
        self.account = types.SimpleNamespace(login=100001, server='Synthetic-Demo',
                                             company='Synthetic Broker', trade_mode=0)
        self.terminal_path = r'C:\Synthetic MT5'
        self.data_path = r'C:\Synthetic MT5\Data'
        self.error = (1, 'Success')
        self.initialized = False
        self.initialize_args = []
        self.timestamp_shift = 7200  # A broker/PC offset must not break relative chronology.
        for name, (enum, _) in zip(NATIVE_NAMES, TIMEFRAMES.values()):
            setattr(self, 'TIMEFRAME_' + name, enum)

    def initialize(self, *args, **kwargs):
        self.calls.append('initialize')
        self.initialize_args.append((args, kwargs))
        self.initialized = True
        return True

    def shutdown(self):
        self.calls.append('shutdown')
        self.initialized = False

    def terminal_info(self):
        self.calls.append('terminal_info')
        return types.SimpleNamespace(connected=self.connected, path=self.terminal_path,
                                     data_path=self.data_path)

    def account_info(self):
        self.calls.append('account_info')
        return self.account

    def last_error(self):
        return self.error

    def symbols_get(self, *args, **kwargs):
        self.calls.append('symbols_get')
        return tuple(self.instruments.values())

    def symbol_info(self, symbol):
        self.calls.append('symbol_info')
        return self.instruments.get(symbol)

    def symbol_select(self, symbol, selected):
        self.calls.append('symbol_select')
        self.selections.append((symbol, selected))
        if symbol not in self.instruments:
            return False
        self.instruments[symbol].select = bool(selected)
        return True

    def price(self, symbol):
        raw = symbol.split('.')[0]
        if raw == 'XAUUSD':
            return 2000.0
        if raw in ('AMD', 'MSFT', 'INTC', 'NVDA'):
            return 100.0 + ('AMD', 'MSFT', 'INTC', 'NVDA').index(raw) * 20
        if raw.endswith('JPY'):
            return 150.0
        return 1.1 + list(self.instruments).index(symbol) * 0.01

    def symbol_info_tick(self, symbol):
        self.calls.append('symbol_info_tick')
        self.quote_requests.append(symbol)
        if symbol in self.missing_quotes or symbol not in self.instruments:
            return None
        if symbol in self.frozen_quotes:
            return self.frozen_quotes[symbol]
        info = self.instruments[symbol]
        t = self.clock.epoch + self.timestamp_shift
        bid = self.price(symbol) + int(t) % 10 * info.point
        return types.SimpleNamespace(
            time=int(t), time_msc=int(t * 1000), bid=bid,
            ask=bid + info.point * 3, last=bid,
        )

    def history(self, symbol, enum, count):
        seconds = dict(TIMEFRAMES.values())[enum]
        opening = int((self.clock.epoch + self.timestamp_shift) // seconds) * seconds
        total = min(count, self.available_bars.get((symbol, enum), 501))
        price = self.price(symbol)
        width = price * .0002
        rows = []
        for i in range(total):
            t = opening - (total - i - 1) * seconds
            # Depend on absolute bar time so overlapping refreshes match.
            center = price + math.sin(t / seconds * .3) * width
            rows.append(dict(time=t, open=center, high=center + width,
                             low=center - width, close=center + width * .25,
                             tick_volume=100 + int(t / seconds) % 20,
                             spread=3, real_volume=0))
        if rows:
            # Distinctively unclosed price: this value must never be analyzed.
            rows[-1].update(open=price * 7, high=price * 8,
                            low=price * 6, close=price * 7)
        return rows

    def copy_rates_from_pos(self, symbol, timeframe, start_pos, count):
        self.calls.append('copy_rates_from_pos')
        self.requests.append((symbol, timeframe, start_pos, count))
        if type(timeframe) is not int or timeframe not in dict(TIMEFRAMES.values()):
            raise SystemError('copy_rates_from_pos requires native MT5 enum')
        if type(start_pos) is not int or start_pos != 0:
            raise TypeError('Only native start_pos=0 supported in test feed')
        if type(count) is not int or not 1 <= count <= 501:
            raise TypeError('Count must be a bounded native integer')
        key = (symbol, timeframe, count) if (symbol, timeframe, count) in self.failures else (symbol, timeframe)
        if key in self.failures:
            failure = self.failures[key]
            self.error = (-4, 'Synthetic history failure')
            if isinstance(failure, Exception):
                raise failure
            return failure
        if symbol not in self.instruments:
            self.error = (-2, 'Unknown synthetic symbol')
            return None
        return self.history(symbol, timeframe, count)

    def __getattr__(self, name):
        if name in {'login', 'order_send', 'order_check',
                    'positions_get', 'history_deals_get', 'orders_get'}:
            raise AssertionError('Private/trading API must never be called: ' + name)
        raise AttributeError(name)


class ScannerTest(unittest.TestCase):
    def make_scanner(self, symbols=VISIBLE_SYMBOLS, **overrides):
        clock = FakeClock()
        native = MultiMT5(clock, symbols)
        settings = copy.deepcopy(aurora.CONFIG)
        settings.update(watchlist_mode='market_watch', max_history_calls_per_poll=200,
                        max_symbols=100, sound=False)
        settings.update(overrides)
        scanner = aurora.Scanner(native, settings,
                                 clock=lambda: clock.mono, wall=lambda: clock.epoch)
        return scanner, native, clock

    def test_all_14_visible_markets_use_native_enums_and_completed_bars(self):
        scanner, native, clock = self.make_scanner()
        state = scanner.poll()
        self.assertEqual(set(state['symbols']), set(VISIBLE_SYMBOLS))
        self.assertNotIn('EURGBP.hidden', state['symbols'])
        self.assertEqual(set(native.quote_requests), set(VISIBLE_SYMBOLS))
        self.assertEqual(
            set((symbol, enum) for symbol, enum, _, _ in native.requests),
            {(symbol, enum) for symbol in VISIBLE_SYMBOLS for enum, _ in TIMEFRAMES.values()},
        )
        self.assertTrue(all(type(enum) is int for _, enum, _, _ in native.requests))
        self.assertEqual(len([r for r in native.requests if r[3] == 501]), 14 * 6)
        for symbol, result in state['symbols'].items():
            with self.subTest(symbol=symbol):
                self.assertEqual(result['symbol'], symbol)
                self.assertIsNotNone(result['analysis'])
                self.assertEqual(set(result['analysis']['frames']), set(TIMEFRAMES))
                self.assertEqual(len(result['analysis']['models']), 8)
                self.assertEqual({m['model'] for m in result['analysis']['models']}, {'five','volume','course15','course4h','flip','mm','ifvg','wyckoff'})
                for frame in result['analysis']['frames'].values():
                    self.assertTrue(frame['bars'])
                    self.assertNotIn(native.price(symbol) * 7, [b['c'] for b in frame['bars']])
                self.assertFalse(result['live'], 'A first quote alone cannot establish freshness')
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(all(result['live'] for result in state['symbols'].values()))
        json.dumps(state, allow_nan=False)
        self.assertEqual(state['alerts'], [])

    def test_quote_poll_does_not_redownload_history_and_rollover_is_incremental(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'EURUSD.pro'))
        first = scanner.poll()
        closed = first['symbols']['XAUUSD.a']['analysis']['frames']['1m']['bars'][-1]['end']
        native.requests.clear()
        clock.advance(3)
        scanner.poll()
        self.assertFalse(any(request[3] == 501 for request in native.requests))
        native.requests.clear()
        clock.advance(65)
        state = scanner.poll()
        self.assertTrue(native.requests, 'New completed candles must be loaded')
        self.assertFalse(any(request[3] == 501 for request in native.requests),
                         'A normal rollover should use incremental requests')
        self.assertTrue(all(request[3] <= 8 for request in native.requests))
        latest = state['symbols']['XAUUSD.a']['analysis']['frames']['1m']['bars'][-1]['end']
        self.assertGreater(latest, closed)

    def test_auto_sync_add_remove_and_exact_custom_focus_selection(self):
        scanner, native, clock = self.make_scanner()
        scanner.poll()
        native.instruments['EURUSD.pro'].visible = False
        native.instruments['BTCUSD.pro'] = symbol_info('BTCUSD.pro')
        native.requests.clear()
        clock.advance(3)
        state = scanner.poll(force_sync=True)
        self.assertNotIn('EURUSD.pro', state['symbols'])
        self.assertIn('BTCUSD.pro', state['symbols'])
        self.assertFalse(any(r[0] == 'EURUSD.pro' for r in native.requests))
        scanner.apply_settings({'watchlist_mode': 'custom',
                                'custom_symbols': ['XAUUSD.a', 'AMD'],
                                'focus_symbol': 'AMD'})
        clock.advance(3)
        state = scanner.poll()
        self.assertEqual(set(state['symbols']), {'XAUUSD.a', 'AMD'})
        scanner.apply_settings({'watchlist_mode': 'focus', 'focus_symbol': 'AMD'})
        clock.advance(3)
        state = scanner.poll()
        self.assertEqual(set(state['symbols']), {'AMD'})

    def test_one_history_error_isolated_and_recovery_is_automatic(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'EURUSD.pro'))
        native.failures[('XAUUSD.a', 15)] = None
        scanner.poll()
        clock.advance(3)
        state = scanner.poll()
        failed = state['symbols']['XAUUSD.a']
        self.assertFalse(failed['live'])
        self.assertIn('15m', failed['status'])
        self.assertTrue(state['symbols']['EURUSD.pro']['live'])
        del native.failures[('XAUUSD.a', 15)]
        clock.advance(31)
        state = scanner.poll()
        self.assertIsNotNone(state['symbols']['XAUUSD.a']['analysis'])
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['symbols']['XAUUSD.a']['live'])
        self.assertEqual(state['alerts'], [])

    def test_frozen_quote_becomes_stale_without_affecting_other_market(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'EURUSD.pro'))
        scanner.poll()
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['symbols']['XAUUSD.a']['live'])
        native.frozen_quotes['XAUUSD.a'] = native.symbol_info_tick('XAUUSD.a')
        clock.advance(46)
        state = scanner.poll()
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])
        self.assertTrue(state['symbols']['EURUSD.pro']['live'])

    def test_call_budget_loads_every_market_without_starvation(self):
        scanner, native, clock = self.make_scanner(max_history_calls_per_poll=12)
        for _ in range(12):
            before = len(native.requests)
            state = scanner.poll()
            self.assertLessEqual(len(native.requests) - before, 12)
            clock.advance(3)
        self.assertEqual(set(state['symbols']), set(VISIBLE_SYMBOLS))
        self.assertTrue(all(result.get('analysis') for result in state['symbols'].values()),
                        'A limited history budget must eventually service every visible symbol')

    def test_incremental_native_failure_still_consumes_request_budget(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'EURUSD.pro'),
                                                  max_history_calls_per_poll=12)
        scanner.poll()
        native.requests.clear()
        # At a rollover the two-bar probe succeeds; only the follow-up fails.
        native.failures[('XAUUSD.a', 1, 3)] = SystemError('Synthetic incremental failure')
        clock.advance(61)
        state = scanner.poll()
        self.assertLessEqual(len(native.requests), 12)
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])

    def test_failed_preferred_symbol_cannot_starve_other_markets(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'EURUSD.pro'),
                                                  max_history_calls_per_poll=2,
                                                  focus_symbol='XAUUSD.a')
        native.failures[('XAUUSD.a', 1)] = None
        native.failures[('XAUUSD.a', 5)] = None
        for _ in range(15):
            state = scanner.poll()
            clock.advance(3)
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])
        self.assertIsNotNone(state['symbols']['EURUSD.pro']['analysis'])
        self.assertTrue(state['symbols']['EURUSD.pro']['live'])

    def test_changing_quotes_do_not_mask_stalled_higher_timeframe_history(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a',))
        scanner.poll()
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['symbols']['XAUUSD.a']['live'])
        frozen_h1 = native.history('XAUUSD.a', 16385, 501)
        history = native.history

        def stalled(symbol, enum, count):
            return frozen_h1[-count:] if enum == 16385 else history(symbol, enum, count)

        with patch.object(native, 'history', side_effect=stalled):
            clock.advance(7201)
            state = scanner.poll()
        result = state['symbols']['XAUUSD.a']
        self.assertFalse(result['live'])
        self.assertEqual(result['feed_state'], 'STALE')
        self.assertIn('1H', result['status'])

    def test_invalid_settings_are_rejected_without_losing_previous_selection(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a',))
        scanner.poll()
        bad_patches = [
            {'watchlist_mode': 'scan_entire_broker'},
            {'terminal_path': 'another_terminal.exe'},
            {'custom_symbols': 'XAUUSD.a'},
            {'custom_symbols': ['XAUUSD.a', 'bad\nname']},
            {'focus_symbol': 'bad\nname'},
        ]
        for bad in bad_patches:
            with self.subTest(patch=bad):
                with self.assertRaises((ValueError, TypeError)):
                    scanner.apply_settings(bad)
        state = scanner.poll()
        self.assertEqual(set(state['symbols']), {'XAUUSD.a'})

    def test_catalog_change_after_valid_control_save_becomes_per_symbol_error(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a', 'AMD'))
        scanner.poll()
        control = {'watchlist_mode': 'custom',
                   'custom_symbols': ['XAUUSD.a', 'AMD'], 'focus_symbol': 'AMD'}
        # HTTP admission succeeds while AMD exists. The worker can sync a newer
        # catalog before it applies those already-saved controls.
        aurora.validate_patch(control, scanner.settings, {'XAUUSD.a', 'AMD'})
        del native.instruments['AMD']
        clock.advance(3)
        scanner.poll(force_sync=True)
        scanner.apply_settings(control)
        clock.advance(3)
        state = scanner.poll()
        self.assertEqual(set(state['symbols']), {'XAUUSD.a', 'AMD'})
        self.assertFalse(state['symbols']['AMD']['live'])
        self.assertEqual(state['symbols']['AMD']['feed_state'], 'NO_QUOTE')
        self.assertTrue(state['symbols']['XAUUSD.a']['live'])


    def test_reconnect_baselines_existing_ready_setup_without_alert(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a',))
        original_analyze = aurora.analyze
        current_stage = ['WATCH']

        def analysis(data, quote, *args, **kwargs):
            result = original_analyze(data, quote, *args, **kwargs)
            result['models'] = [{
                'model': 'five', 'name': 'Synthetic five-star', 'key': 'same-anchor',
                'stage': current_stage[0], 'checks': ['structure'], 'd': 1,
                'direction': 'Long', 'reason': 'Synthetic regression fixture',
            }]
            return result

        with patch.object(aurora, 'analyze', side_effect=analysis):
            scanner.poll()
            clock.advance(3)
            state = scanner.poll()
            self.assertTrue(state['symbols']['XAUUSD.a']['live'])
            native.connected = False
            clock.advance(3)
            state = scanner.poll()
            self.assertFalse(any(s['live'] for s in state['symbols'].values()))
            self.assertEqual(state['connection']['status'], aurora.BROKER_DISCONNECTED)
            self.assertNotIn('shutdown', native.calls)
            current_stage[0] = 'READY'
            native.connected = True
            clock.advance(3)
            scanner.poll()
            clock.advance(3)
            state = scanner.poll()
            self.assertTrue(state['symbols']['XAUUSD.a']['live'])
            self.assertEqual(state['symbols']['XAUUSD.a']['analysis']['models'][0]['stage'], 'READY')
            self.assertEqual(state['alerts'], [], 'Reconnect must not emit historical READY')
            self.assertEqual(native.calls.count('initialize'), 1)

    def test_missing_local_api_reattaches(self):
        scanner, native, clock = self.make_scanner(('XAUUSD.a',))
        scanner.poll()
        with patch.object(native, 'terminal_info', return_value=None):
            clock.advance(3)
            state = scanner.poll()
            self.assertIn('Local MT5 API unavailable', state['connection']['status'])
            self.assertFalse(state['connection']['verified'])
            self.assertIn('shutdown', native.calls)
        clock.advance(3)
        self.assertTrue(scanner.poll()['connection']['verified'])
        self.assertEqual(native.calls.count('initialize'), 2)


class LocalAPITest(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.config_path = Path(self.temp.name) / 'config.json'
        self.clock = FakeClock()
        self.native = MultiMT5(self.clock, ('XAUUSD.a', 'AMD'))
        self.settings = copy.deepcopy(aurora.CONFIG)
        self.settings.update(watchlist_mode='market_watch', max_history_calls_per_poll=200)
        self.config_path.write_text(json.dumps(self.settings), encoding='utf-8')
        self.scanner = aurora.Scanner(self.native, self.settings,
                                     clock=lambda: self.clock.mono, wall=lambda: self.clock.epoch)
        self.state = self.scanner.poll()
        self.server = aurora.create_server(self.settings, port=0, config_path=self.config_path)
        self.server.state_provider = lambda: self.state
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base = 'http://127.0.0.1:' + str(self.server.server_port)

    def tearDown(self):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=5)
        self.scanner.close()
        self.temp.cleanup()

    def request(self, path, payload=None, headers=None):
        body = None if payload is None else json.dumps(payload).encode('utf-8')
        hdr = {'Content-Type': 'application/json'}
        if headers:
            hdr.update(headers)
        req = urllib.request.Request(self.base + path, data=body, headers=hdr)
        try:
            with urllib.request.urlopen(req, timeout=5) as response:
                return response.status, response.read()
        except urllib.error.HTTPError as error:
            return error.code, error.read()

    def authorized(self):
        return {'Origin': self.base, 'X-Aurora-Token': self.server.csrf_token}

    def test_selected_symbol_is_the_only_full_detail_payload(self):
        status, body = self.request('/api/state?symbol=' + urllib.parse.quote('AMD'))
        self.assertEqual(status, 200)
        state = json.loads(body)
        self.assertEqual(state['selected_symbol'], 'AMD')
        self.assertEqual(set(state['symbols']), {'XAUUSD.a', 'AMD'})
        self.assertTrue(state['symbols']['AMD']['analysis']['frames'])
        self.assertFalse(state['symbols']['XAUUSD.a'].get('analysis'))
        self.assertTrue(state['symbols']['XAUUSD.a']['summary']['frames'])
        self.assertEqual(state['csrf_token'], self.server.csrf_token)

    def test_settings_require_origin_and_token_and_save_atomically(self):
        patch_data = {'watchlist_mode': 'focus', 'focus_symbol': 'AMD'}
        before = self.config_path.read_bytes()
        revision = self.server.revision
        status, _ = self.request('/api/settings', patch_data)
        self.assertEqual(status, 403)
        headers = self.authorized()
        headers['Origin'] = 'https://unrelated.example'
        status, _ = self.request('/api/settings', patch_data, headers)
        self.assertEqual(status, 403)
        self.assertEqual(self.config_path.read_bytes(), before)
        self.assertEqual(self.server.revision, revision)
        status, body = self.request('/api/settings', patch_data, self.authorized())
        self.assertEqual(status, 200, body)
        saved = json.loads(self.config_path.read_text(encoding='utf-8'))
        self.assertEqual(saved['watchlist_mode'], 'focus')
        self.assertEqual(saved['focus_symbol'], 'AMD')
        self.assertGreater(self.server.revision, revision)

    def test_failed_persistence_does_not_apply_unsaved_settings(self):
        before = self.config_path.read_bytes()
        settings_before = copy.deepcopy(self.server.settings)
        revision = self.server.revision
        with patch.object(aurora.os, 'replace', side_effect=OSError('Synthetic disk failure')):
            status, _ = self.request('/api/settings',
                                     {'watchlist_mode': 'focus', 'focus_symbol': 'AMD'},
                                     self.authorized())
        self.assertGreaterEqual(status, 400)
        self.assertEqual(self.config_path.read_bytes(), before)
        self.assertEqual(self.server.settings, settings_before)
        self.assertEqual(self.server.revision, revision)

    def test_unknown_setting_and_trade_endpoint_are_rejected(self):
        status, _ = self.request('/api/settings', {'terminal_path': 'secret.exe'}, self.authorized())
        self.assertEqual(status, 400)
        status, _ = self.request('/api/order', {'side': 'buy'}, self.authorized())
        self.assertIn(status, (404, 405))
        self.assertNotIn('order_send', self.native.calls)


if __name__ == '__main__':
    unittest.main(verbosity=2)
