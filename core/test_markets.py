"""Asset/session tests require no MT5 installation or third-party modules."""
from datetime import datetime, timezone
import json
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import markets


def info(name, **extra):
    return SimpleNamespace(name=name, digits=2, point=.01, trade_tick_size=.05, **extra)


class MarketProfilesTest(unittest.TestCase):
    def test_all_fourteen_requested_markets(self):
        names = ['XAUUSD', 'EURUSD', 'GBPUSD', 'USDCHF', 'USDJPY', 'AUDUSD',
                 'NZDUSD', 'USDCAD', 'USDCNH', 'USDSEK', 'AMD', 'MSFT', 'INTC', 'NVDA']
        expected = ['gold'] + ['forex'] * 9 + ['us_equity'] * 4
        for name, asset in zip(names, expected):
            with self.subTest(name=name):
                p = markets.classify_symbol(info(name))
                self.assertEqual(p['asset_class'], asset)
                self.assertEqual(p['symbol'], name)
                self.assertEqual(p['min_tick'], .05)
                json.dumps(p, allow_nan=False)

    def test_metadata_and_suffixes_preserve_broker_identity(self):
        for name in ('XAUUSD.a', 'XAUUSDm', 'mXAUUSD', 'XAU/USD'):
            with self.subTest(name=name):
                p = markets.classify_symbol(info(name))
                self.assertEqual((p['label'], p['symbol']), ('XAU/USD', name))
        p = markets.classify_symbol(info('odd-gold-contract', currency_base='XAU', currency_profit='USD'))
        self.assertEqual(p['asset_class'], 'gold')
        p = markets.classify_symbol(info('EURUSD.pro'))
        self.assertEqual(p['label'], 'EUR/USD')
        p = markets.classify_symbol(info('#NVDA.OQ'))
        self.assertEqual(p['asset_class'], 'us_equity')

    def test_unknown_names_are_not_substring_classified(self):
        for name in ('NOTNVDA', 'AMDX', 'US30', 'XAUUSDX', 'SILVER', 'CUSTOM_BASKET'):
            with self.subTest(name=name):
                p = markets.classify_symbol(info(name))
                self.assertEqual(p['asset_class'], 'other')
                self.assertTrue(p['review_required'])
                self.assertIsNone(p['stop_cap_pct'])
        generic = markets.classify_symbol(info('ABC', path='Stocks\\Europe', currency_profit='EUR'))
        self.assertEqual(generic['asset_class'], 'equity')
        self.assertEqual(markets.session_context(generic)['state'], 'unknown')
        index = markets.classify_symbol(info('US100', description='NASDAQ 100 Index'))
        self.assertEqual(index['asset_class'], 'other')

    def test_crypto_and_equity_review_policy(self):
        p = markets.classify_symbol(info('BTCUSD.a'))
        self.assertEqual(p['asset_class'], 'crypto')
        self.assertEqual(p['stop_cap_pct'], .4)
        equity = markets.classify_symbol(info('NVDA', trade_calc_mode=2, description='NVIDIA CFD'))
        self.assertTrue(equity['review_required'])
        self.assertEqual(equity['stop_cap_pct'], 2.)
        self.assertIn('CFD', equity['note'])
        self.assertIn('account-risk', equity['risk_note'])

    def test_overrides_validate_and_preserve_identity(self):
        p = markets.classify_symbol(info('ABC.b'), {'asset_class': 'us_equity', 'stop_cap_pct': 1.5, 'spread_atr_limit': .45})
        self.assertEqual(p['symbol'], 'ABC.b')
        self.assertEqual(p['stop_cap_pct'], 1.5)
        self.assertTrue(p['review_required'])
        self.assertEqual(p['spread_atr_limit'], .45)
        self.assertEqual(markets.classify_symbol(info('XAUUSD'))['spread_atr_limit'], .35)
        self.assertEqual(markets.classify_symbol(info('EURUSD'))['spread_atr_limit'], .30)
        self.assertEqual(markets.classify_symbol(info('BTCUSD'))['spread_atr_limit'], .50)
        self.assertIsNone(markets.classify_symbol(info('UNKNOWN'))['spread_atr_limit'])
        for cap in (float('nan'), float('inf'), -1, 0, 6, True, None):
            with self.subTest(cap=cap):
                with self.assertRaises(ValueError):
                    markets.classify_symbol(info('ABC'), {'stop_cap_pct': cap})
        with self.assertRaises(ValueError):
            markets.classify_symbol(info('ABC'), {'asset_class': []})
        for limit in (0, -1, float('nan'), float('inf'), 5.1, True, None):
            with self.subTest(spread_atr_limit=limit):
                with self.assertRaises(ValueError):
                    markets.classify_symbol(info('ABC'), {'spread_atr_limit': limit})

    def test_us_core_window_and_india_times_across_dst(self):
        profile = markets.classify_symbol(info('AMD'))
        winter = markets.session_context(profile, datetime(2026, 12, 9, 15, tzinfo=timezone.utc))
        summer = markets.session_context(profile, datetime(2026, 7, 8, 14, tzinfo=timezone.utc))
        self.assertEqual(winter['state'], 'in_reference_window')
        self.assertEqual(summer['state'], 'in_reference_window')
        self.assertEqual(winter['window_ist'], '20:00–02:30 (+1d) IST')
        self.assertEqual(summer['window_ist'], '19:00–01:30 (+1d) IST')
        self.assertIn('not checked', winter['note'])
        self.assertTrue(winter['reference_only'])

    def test_weekend_and_outside_core_are_only_schedule_references(self):
        profile = markets.classify_symbol(info('MSFT'))
        weekend = markets.session_context(profile, datetime(2026, 12, 12, 16, tzinfo=timezone.utc))
        evening = markets.session_context(profile, datetime(2026, 12, 9, 22, tzinfo=timezone.utc))
        for item in (weekend, evening):
            self.assertEqual(item['state'], 'outside_reference_window')
            self.assertNotIn('closed', item['label'].lower())
            self.assertNotIn('broker_open', item)

    def test_dependency_free_dst_fallback_matches_iana(self):
        moments = [datetime(2026, 3, 8, 6, 59, tzinfo=timezone.utc),
                   datetime(2026, 3, 8, 7, 0, tzinfo=timezone.utc),
                   datetime(2026, 11, 1, 5, 59, tzinfo=timezone.utc),
                   datetime(2026, 11, 1, 6, 0, tzinfo=timezone.utc),
                   datetime(2026, 3, 29, 1, tzinfo=timezone.utc),
                   datetime(2026, 10, 25, 1, tzinfo=timezone.utc)]
        for zone in ('America/New_York', 'Europe/London'):
            for when in moments:
                expected, _ = markets._local(when, zone)
                with patch.object(markets, 'ZoneInfo', None):
                    fallback, source = markets._local(when, zone)
                self.assertEqual(expected.utcoffset(), fallback.utcoffset())
                self.assertEqual(expected.replace(tzinfo=None), fallback.replace(tzinfo=None))
                self.assertIn('fallback', source)
        with patch.object(markets, 'ZoneInfo', None):
            p = markets.classify_symbol(info('NVDA'))
            s = markets.session_context(p, datetime(2026, 12, 9, 15, tzinfo=timezone.utc))
            self.assertEqual(s['window_ist'], '20:00–02:30 (+1d) IST')
            s = markets.session_context(p, datetime(2026, 3, 8, 6, tzinfo=timezone.utc))
            self.assertEqual(s['window_ist'], '19:00–01:30 (+1d) IST')

    def test_gold_desk_reference_has_local_and_ist_windows(self):
        p = markets.classify_symbol(info('XAUUSD'))
        s = markets.session_context(p, datetime(2026, 12, 9, 14, tzinfo=timezone.utc))
        self.assertEqual(len(s['windows']), 3)
        self.assertIn('London', s['label'])
        self.assertIn('New York', s['label'])
        self.assertTrue(all('window_ist' in w for w in s['windows']))
        self.assertIn('not predicted', s['note'])
        json.dumps(s, allow_nan=False)


if __name__ == '__main__':
    unittest.main(verbosity=2)
