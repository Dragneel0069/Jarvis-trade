"""Native candle-boundary regressions retained from the 3.0.1 MT5 fix.

The multi-market scheduler, live gating, reconnection, API and real-analysis
integration are tested in test_scanner.py. These smaller checks isolate native
argument types and data validation from scheduling behavior.
"""
import unittest
from unittest.mock import patch

import aurora
from test_scanner import FakeClock, MultiMT5, TIMEFRAMES


class BridgeTest(unittest.TestCase):
    def setUp(self):
        self.clock = FakeClock()
        self.native = MultiMT5(self.clock, ('XAUUSD.a',))
        self.codes = {label: enum for label, (enum, _) in TIMEFRAMES.items()}

    def test_fetch_uses_all_native_enums_and_excludes_forming_bar(self):
        data = aurora.fetch_candles(self.native, 'XAUUSD.a', self.codes)
        self.assertEqual(self.native.requests,
                         [('XAUUSD.a', enum, 0, 501) for enum, _ in TIMEFRAMES.values()])
        self.assertEqual(set(data), set(TIMEFRAMES))
        for label, (enum, seconds) in TIMEFRAMES.items():
            with self.subTest(timeframe=label):
                raw = self.native.history('XAUUSD.a', enum, 501)
                bars = data[label]
                self.assertEqual(len(bars), 500)
                self.assertEqual(bars[0]['t'], raw[0]['time'])
                self.assertEqual(bars[-1]['t'], raw[-2]['time'])
                self.assertEqual(bars[-1]['end'], raw[-1]['time'])
                self.assertNotIn(raw[-1]['close'], [bar['c'] for bar in bars])

    def test_none_response_reports_symbol_timeframe_and_native_error(self):
        self.native.failures[('XAUUSD.a', 15)] = None
        with self.assertRaises(RuntimeError) as caught:
            aurora.fetch_candles(self.native, 'XAUUSD.a', self.codes)
        for required in ('XAUUSD.a', '15m', 'Synthetic history failure'):
            self.assertIn(required, str(caught.exception))

    def test_native_exception_reports_failing_timeframe(self):
        self.native.failures[('XAUUSD.a', 16388)] = SystemError('Native binding rejected request')
        with self.assertRaises(RuntimeError) as caught:
            aurora.fetch_candles(self.native, 'XAUUSD.a', self.codes)
        for required in ('XAUUSD.a', '4H', 'Native binding rejected request'):
            self.assertIn(required, str(caught.exception))

    def test_diagnostic_failure_does_not_mask_original_error(self):
        self.native.failures[('XAUUSD.a', 1)] = SystemError('Original candle failure')
        with patch.object(self.native, 'last_error', side_effect=OSError('Diagnostic unavailable')):
            with self.assertRaises(RuntimeError) as caught:
                aurora.fetch_candles(self.native, 'XAUUSD.a', self.codes)
        self.assertIn('Original candle failure', str(caught.exception))
        self.assertIn('XAUUSD.a', str(caught.exception))

    def test_non_increasing_history_is_rejected(self):
        raw = self.native.history('XAUUSD.a', 1, 501)
        raw[1]['time'] = raw[0]['time']
        with self.assertRaises(RuntimeError):
            aurora.pack_rates(raw, 60)

    def test_insufficient_history_is_not_promoted_to_analysis(self):
        self.native.available_bars[('XAUUSD.a', 16385)] = 100
        with self.assertRaises(RuntimeError) as caught:
            aurora.fetch_candles(self.native, 'XAUUSD.a', self.codes)
        self.assertIn('XAUUSD.a', str(caught.exception))
        self.assertIn('1H', str(caught.exception))
        self.assertIn('100', str(caught.exception))


if __name__ == '__main__':
    unittest.main(verbosity=2)
