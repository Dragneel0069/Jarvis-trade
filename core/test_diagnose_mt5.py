"""Read-only diagnostics with synthetic accounts and quotes; no MT5 connection."""
import types
import unittest
from unittest.mock import Mock
from diagnose_mt5 import collect_report, TIMEFRAMES


class DiagnosticTest(unittest.TestCase):
    def native(self):
        account = types.SimpleNamespace(login=100001, server='Synthetic-Demo', company='Fixture Broker', trade_mode=0,
                                        name='DO_NOT_REPORT_NAME', balance=987654321)
        terminal = types.SimpleNamespace(connected=True, path='C:/Synthetic/MT5', data_path='C:/Synthetic/Data')
        symbol = types.SimpleNamespace(name='XAUUSD.synthetic', visible=True, currency_base='XAU')
        native = types.SimpleNamespace(__version__='fixture', initialize=Mock(return_value=True), shutdown=Mock(),
                                       account_info=Mock(return_value=account), terminal_info=Mock(return_value=terminal),
                                       symbols_get=Mock(return_value=[symbol]), last_error=Mock(return_value=(1, 'Success')),
                                       symbol_info_tick=Mock(return_value=types.SimpleNamespace(bid=100, ask=100.1)),
                                       copy_rates_from_pos=Mock(return_value=[{}] * 101))
        for i, (_, name) in enumerate(TIMEFRAMES):
            setattr(native, 'TIMEFRAME_' + name, i + 1)
        return native

    def test_account_and_history_check_only_whitelisted_fields(self):
        native = self.native()
        lines, code = collect_report(native, {'terminal_path': 'C:/Synthetic/terminal64.exe'})
        self.assertEqual(code, 0)
        output = '\n'.join(lines)
        self.assertIn('100001 / DEMO', output)
        self.assertIn('Synthetic-Demo', output)
        self.assertNotIn('DO_NOT_REPORT_NAME', output)
        self.assertNotIn('987654321', output)
        self.assertEqual(native.copy_rates_from_pos.call_count, 6)
        native.initialize.assert_called_once_with('C:/Synthetic/terminal64.exe', timeout=10000)
        native.shutdown.assert_called_once_with()

    def test_expected_login_is_a_check_not_a_login_request(self):
        native = self.native()
        lines, code = collect_report(native, {}, expected_login=999999)
        self.assertEqual(code, 2)
        self.assertIn('ACCOUNT MISMATCH', '\n'.join(lines))
        native.symbols_get.assert_not_called()
        native.copy_rates_from_pos.assert_not_called()
        native.shutdown.assert_called_once_with()

    def test_mid_check_switch_discards_history_results(self):
        native = self.native()
        first = native.account_info.return_value
        native.account_info.side_effect = [first, types.SimpleNamespace(login=100002, server='Other-Demo')]
        lines, code = collect_report(native, {})
        self.assertEqual(code, 1)
        output = '\n'.join(lines)
        self.assertIn('CHANGED DURING CHECK', output)
        self.assertNotIn('100 completed bars', output)

    def test_history_shortfall_and_old_watchlist_are_actionable(self):
        native = self.native()
        native.copy_rates_from_pos.return_value = [{}] * 20
        lines, code = collect_report(native, {'watchlist_mode': 'custom', 'custom_symbols': ['XAUUSD.old']})
        self.assertEqual(code, 1)
        output = '\n'.join(lines)
        self.assertIn('Unavailable configured symbols: XAUUSD.old', output)
        self.assertIn('19 completed bars', output)
        self.assertIn('Apply scope', output)

    def test_no_account_means_no_market_requests(self):
        native = self.native()
        native.account_info.return_value = None
        lines, code = collect_report(native, {})
        self.assertEqual(code, 1)
        self.assertIn('could not be verified', '\n'.join(lines))
        native.symbols_get.assert_not_called()


if __name__ == '__main__':
    unittest.main()
