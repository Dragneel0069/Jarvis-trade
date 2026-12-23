"""Synthetic source-switch regressions. No real MT5 account or terminal is used."""
import contextlib
import copy
import io
import json
import types
import unittest
from unittest.mock import patch

import aurora
from test_scanner import FakeClock, MultiMT5, symbol_info


class AccountSwitchTest(unittest.TestCase):
    def make_scanner(self, symbols=('XAUUSD.a',), **overrides):
        clock = FakeClock()
        native = MultiMT5(clock, symbols)
        settings = {**copy.deepcopy(aurora.CONFIG), 'max_history_calls_per_poll': 200, **overrides}
        scanner = aurora.Scanner(native, settings, clock=lambda: clock.mono, wall=lambda: clock.epoch)
        self.addCleanup(scanner.close)
        return scanner, native, clock

    def ready(self, scanner, clock, symbol='XAUUSD.a'):
        first = scanner.poll()
        self.assertFalse(first['symbols'][symbol]['live'])
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['symbols'][symbol]['live'])
        return state

    def assert_empty(self, state):
        self.assertFalse(state['connection']['verified'])
        self.assertEqual(state['symbols'], {})
        self.assertEqual(state['catalog'], [])
        self.assertEqual(state['alerts'], [])

    def test_same_symbol_new_login_reloads_every_bar_and_requires_fresh_quotes(self):
        scanner, native, clock = self.make_scanner()
        old = self.ready(scanner, clock)
        old_caches = scanner.runtime['XAUUSD.a']['caches']
        scanner.seen.add('old-alert-key')
        scanner.alerts.append({'id': 'old-alert'})
        native.requests.clear()
        native.account.login += 1
        native.price = lambda symbol: 4000.0
        native.instruments['XAUUSD.a'].select = False
        clock.advance(3)
        state = scanner.poll()
        self.assertNotEqual(old['connection']['source_id'], state['connection']['source_id'])
        self.assertEqual(state['connection']['login'], native.account.login)
        self.assertEqual(len([r for r in native.requests if r[3] == 501]), 6)
        self.assertIn(('XAUUSD.a', True), native.selections)
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])
        self.assertEqual(scanner.seen, set())
        self.assertEqual(state['alerts'], [])
        for tf, cache in scanner.runtime['XAUUSD.a']['caches'].items():
            self.assertIsNot(cache, old_caches[tf])
            self.assertTrue(all(bar['l'] > 3000 for bar in cache.bars), tf)
        self.assertGreaterEqual(state['scanner']['history_calls'], 0)
        clock.advance(3)
        recovered = scanner.poll()
        self.assertTrue(recovered['symbols']['XAUUSD.a']['live'])
        self.assertEqual(recovered['alerts'], [])

    def test_server_and_each_terminal_path_component_change_source(self):
        for field in ('server', 'terminal_path', 'data_path'):
            with self.subTest(field=field):
                scanner, native, clock = self.make_scanner()
                old = self.ready(scanner, clock)
                target = native.account if field == 'server' else native
                setattr(target, field, getattr(target, field) + '-other')
                native.requests.clear()
                clock.advance(3)
                state = scanner.poll()
                self.assertNotEqual(old['connection']['source_id'], state['connection']['source_id'])
                self.assertEqual(len([r for r in native.requests if r[3] == 501]), 6)
                self.assertFalse(state['symbols']['XAUUSD.a']['live'])

    def test_disconnect_clears_outputs_and_reconnect_reloads_same_account(self):
        scanner, native, clock = self.make_scanner()
        old = self.ready(scanner, clock)
        native.connected = False
        clock.advance(3)
        state = scanner.poll()
        self.assert_empty(state)
        self.assertFalse(state['connection']['connected'])
        self.assertIsNone(state['connection']['login'])
        self.assertNotEqual(old['connection']['source_id'], state['connection']['source_id'])
        native.connected = True
        native.requests.clear()
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['connection']['verified'])
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])
        self.assertEqual(len([r for r in native.requests if r[3] == 501]), 6)
        self.assertEqual(native.calls.count('initialize'), 2)
        clock.advance(3)
        self.assertTrue(scanner.poll()['symbols']['XAUUSD.a']['live'])

    def test_midpoll_identity_change_discards_quotes_history_and_analysis(self):
        for method in ('symbol_info_tick', 'copy_rates_from_pos'):
            with self.subTest(method=method):
                scanner, native, clock = self.make_scanner()
                old = self.ready(scanner, clock)
                original = getattr(native, method)
                switched = [False]

                def switch_during_read(*args, **kwargs):
                    result = original(*args, **kwargs)
                    if not switched[0]:
                        switched[0] = True
                        native.account.login += 1
                        native.price = lambda symbol: 4000.0
                    return result

                clock.advance(65)
                with patch.object(native, method, side_effect=switch_during_read), patch.object(aurora, 'analyze') as analyze:
                    state = scanner.poll()
                    analyze.assert_not_called()
                self.assertTrue(switched[0])
                self.assert_empty(state)
                self.assertTrue(state['connection']['connected'])
                self.assertIn('discarding this cycle', state['status'])
                self.assertNotEqual(old['connection']['source_id'], state['connection']['source_id'])
                clock.advance(3)
                state = scanner.poll()
                self.assertFalse(state['symbols']['XAUUSD.a']['live'])
                for cache in scanner.runtime['XAUUSD.a']['caches'].values():
                    self.assertTrue(all(bar['l'] > 3000 for bar in cache.bars))

    def test_missing_or_invalid_identity_prevents_any_market_reads(self):
        invalid = [None]
        invalid += [types.SimpleNamespace(login=value, server='Synthetic-Demo') for value in (0, -1, True, 1.5, '100001')]
        invalid += [types.SimpleNamespace(login=100001, server=value) for value in ('', '   ', 'Bad\nServer', None)]
        for account in invalid:
            with self.subTest(account=account):
                scanner, native, clock = self.make_scanner()
                native.account = account
                state = scanner.poll()
                self.assert_empty(state)
                self.assertTrue(state['connection']['connected'])
                self.assertIsNone(state['connection']['login'])
                self.assertEqual(native.quote_requests, [])
                self.assertEqual(native.requests, [])
                self.assertIn('identity unavailable', state['status'])

    def test_identity_read_exception_does_not_leak_exception_details(self):
        scanner, native, clock = self.make_scanner()
        self.ready(scanner, clock)
        with patch.object(native, 'account_info', side_effect=RuntimeError('PRIVATE-EXCEPTION-MARKER')):
            state = scanner.poll()
        self.assert_empty(state)
        self.assertNotIn('PRIVATE-EXCEPTION-MARKER', json.dumps(state))

    def test_identity_missing_after_market_reads_discards_good_previous_state(self):
        scanner, native, clock = self.make_scanner()
        self.ready(scanner, clock)
        clock.advance(3)
        with patch.object(native, 'account_info', side_effect=[native.account, None]), patch.object(aurora, 'analyze') as analyze:
            state = scanner.poll()
            analyze.assert_not_called()
        self.assert_empty(state)
        self.assertIsNone(state['connection']['login'])

    def test_terminal_disconnect_after_quote_read_discards_cycle(self):
        scanner, native, clock = self.make_scanner()
        self.ready(scanner, clock)
        original = native.symbol_info_tick

        def disconnect_after_quote(symbol):
            tick = original(symbol)
            native.connected = False
            return tick

        clock.advance(3)
        with patch.object(native, 'symbol_info_tick', side_effect=disconnect_after_quote), patch.object(aurora, 'analyze') as analyze:
            state = scanner.poll()
            analyze.assert_not_called()
        self.assert_empty(state)
        self.assertFalse(state['connection']['connected'])

    def test_manual_sync_resets_cache_alerts_and_freshness(self):
        scanner, native, clock = self.make_scanner()
        old = self.ready(scanner, clock)
        old_caches = scanner.runtime['XAUUSD.a']['caches']
        scanner.seen.add('old-key')
        scanner.alerts.append({'id': 'old-alert'})
        native.requests.clear()
        clock.advance(3)
        state = scanner.poll(force_sync=True)
        self.assertNotEqual(old['connection']['source_id'], state['connection']['source_id'])
        self.assertEqual(len([r for r in native.requests if r[3] == 501]), 6)
        self.assertFalse(state['symbols']['XAUUSD.a']['live'])
        self.assertEqual(state['alerts'], [])
        self.assertEqual(scanner.seen, set())
        for tf, cache in scanner.runtime['XAUUSD.a']['caches'].items():
            self.assertIsNot(cache, old_caches[tf])
        clock.advance(3)
        state = scanner.poll()
        self.assertTrue(state['symbols']['XAUUSD.a']['live'])
        self.assertEqual(state['alerts'], [])

    def test_ordinary_timed_catalog_sync_preserves_source_and_cached_history(self):
        scanner, native, clock = self.make_scanner()
        old = self.ready(scanner, clock)
        old_caches = scanner.runtime['XAUUSD.a']['caches']
        syncs = native.calls.count('symbols_get')
        native.requests.clear()
        clock.advance(31)
        state = scanner.poll()
        self.assertEqual(state['connection']['source_id'], old['connection']['source_id'])
        self.assertEqual(native.calls.count('symbols_get'), syncs + 1)
        self.assertFalse(any(r[3] == 501 for r in native.requests))
        for tf, cache in scanner.runtime['XAUUSD.a']['caches'].items():
            self.assertIs(cache, old_caches[tf])

    def test_missing_custom_or_focus_symbols_preserve_saved_settings(self):
        for mode in ('custom', 'focus'):
            with self.subTest(mode=mode):
                scanner, native, clock = self.make_scanner(watchlist_mode=mode,
                    custom_symbols=['XAUUSD.a'], focus_symbol='XAUUSD.a')
                self.ready(scanner, clock)
                saved = copy.deepcopy(scanner.settings)
                native.account.server = 'Other-Broker-Demo'
                native.instruments = {'XAUUSD.new': symbol_info('XAUUSD.new')}
                clock.advance(3)
                state = scanner.poll()
                self.assertEqual(scanner.settings, saved)
                self.assertEqual(set(state['symbols']), {'XAUUSD.a'})
                self.assertEqual(state['symbols']['XAUUSD.a']['feed_state'], 'NO_QUOTE')
                self.assertIn('Auto · visible Market Watch', state['scanner']['warning'])
                self.assertIn('no suffix was guessed', state['scanner']['warning'])
                self.assertEqual(state['alerts'], [])
                scanner.apply_settings({'watchlist_mode': 'market_watch'})
                clock.advance(3)
                state = scanner.poll()
                self.assertEqual(set(state['symbols']), {'XAUUSD.new'})
                self.assertFalse(state['symbols']['XAUUSD.new']['live'])

    def test_source_switch_rebaselines_ready_setup_before_future_alert(self):
        scanner, native, clock = self.make_scanner()
        original = aurora.analyze
        stage = ['WATCH']

        def staged_analysis(data, quote, *args, **kwargs):
            result = original(data, quote, *args, **kwargs)
            result['models'] = [{'model': 'five', 'name': 'Synthetic model', 'key': 'same-anchor',
                'stage': stage[0], 'checks': ['structure'], 'd': 1, 'direction': 'Long', 'reason': 'Synthetic fixture'}]
            return result

        with patch.object(aurora, 'analyze', side_effect=staged_analysis):
            self.ready(scanner, clock)
            stage[0] = 'READY'
            native.account.login += 1
            clock.advance(3)
            self.assertEqual(scanner.poll()['alerts'], [])
            clock.advance(3)
            self.assertEqual(scanner.poll()['alerts'], [])
            stage[0] = 'INVALIDATED'
            clock.advance(3)
            state = scanner.poll()
        self.assertEqual([a['stage'] for a in state['alerts']], ['INVALIDATED'])

    def test_discovery_failure_after_switch_cannot_restore_old_catalog(self):
        scanner, native, clock = self.make_scanner()
        self.ready(scanner, clock)
        native.account.login += 1
        clock.advance(3)
        with patch.object(native, 'symbols_get', return_value=None):
            state = scanner.poll()
        self.assertTrue(state['connection']['verified'])
        self.assertEqual(state['symbols'], {})
        self.assertEqual(state['catalog'], [])
        self.assertEqual(state['alerts'], [])
        self.assertIn('Market Watch sync failed', state['scanner']['warning'])

    def test_connection_serializes_only_allowed_fields_and_logs_no_private_account_data(self):
        scanner, native, clock = self.make_scanner()
        native.account.name = 'PRIVATE-NAME-MARKER'
        native.account.balance = 'PRIVATE-BALANCE-MARKER'
        native.account.equity = 'PRIVATE-EQUITY-MARKER'
        native.data_path = 'PRIVATE-DATA-PATH-MARKER'
        console = io.StringIO()
        with contextlib.redirect_stdout(console):
            state = scanner.poll()
            clock.advance(3)
            scanner.poll()
        connection = state['connection']
        self.assertEqual(set(connection), {'verified', 'connected', 'login', 'server', 'company',
                                          'account_type', 'terminal_path', 'source_id', 'status'})
        self.assertEqual(connection['account_type'], 'demo')
        for private in ('PRIVATE-NAME-MARKER', 'PRIVATE-BALANCE-MARKER', 'PRIVATE-EQUITY-MARKER', 'PRIVATE-DATA-PATH-MARKER'):
            self.assertNotIn(private, json.dumps(state) + console.getvalue())
        self.assertEqual(console.getvalue().count('MT5 source verified'), 1)
        self.assertEqual(native.calls.count('account_info'), 4)

    def test_explicit_terminal_path_is_passed_without_account_credentials(self):
        path = r'C:\Elefin MT5\terminal64.exe'
        scanner, native, clock = self.make_scanner(terminal_path=path)
        scanner.poll()
        self.assertEqual(native.initialize_args, [((path,), {'timeout': 10000})])
        default_scanner, default_native, default_clock = self.make_scanner()
        default_scanner.poll()
        self.assertEqual(default_native.initialize_args, [((), {'timeout': 10000})])
        for name in ('login', 'order_send', 'order_check', 'positions_get', 'orders_get'):
            with self.assertRaises(AssertionError):
                getattr(native, name)

    def test_stale_worker_does_not_publish_last_verified_market_outputs(self):
        scanner, native, clock = self.make_scanner()
        state = self.ready(scanner, clock)
        with patch.object(aurora, 'STATE', {**state, 'updated': 1}), patch.object(aurora.time, 'monotonic', return_value=40):
            stale = aurora.raw_snapshot()
        self.assert_empty(stale)
        self.assertIsNone(stale['connection']['login'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
