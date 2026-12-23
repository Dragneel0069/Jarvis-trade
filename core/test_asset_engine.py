"""Risk/profile regressions at the engine's public analysis boundary."""
import copy
from contextlib import ExitStack
from types import SimpleNamespace
import unittest
from unittest.mock import patch

import engine
from markets import classify_symbol


def bar(t, o, h, l, c, seconds=60):
    return dict(t=t, end=t + seconds, o=o, h=h, l=l, c=c, v=100)


def completed_five_fixture(short=False):
    bars = [bar(i * 60, 100.3, 100.35, 100.18, 100.25) for i in range(-100, 6)]
    bars += [bar(360, 100.23, 100.26, 100.04, 100.08),
             bar(420, 100.08, 100.12, 99.99, 100.09),
             bar(480, 100.09, 100.17, 100.07, 100.13)]
    event = {'t': 360, 'd': 1, 'shift': 240,
             'zone': {'lo': 100, 'hi': 100.12, 'd': 1, 't': 180, 'i': 103, 'sweep': None}}
    if short:
        bars = [dict(b, o=200-b['o'], c=200-b['c'], h=200-b['l'], l=200-b['h']) for b in bars]
        event.update(d=-1)
        event['zone'].update(lo=99.88, hi=100, d=-1)
    data = {tf: [bar((i-100)*secs, 100, 101, 99, 100, secs) for i in range(100)]
            for tf, secs in engine.TF.items()}
    data['1m'] = bars
    context = engine.prepare_context(data)
    context['states']['5m'].update(bos=event, last=event)
    # This synthetic fixture supplies the model's two confirmed trend readings.
    for tf in ('5m','1m'):
        context['states'][tf]['d']=event['d']
        context['frames'][tf]['d']=event['d']
    return data, context


def profile_quote(symbol='XAUUSD', **extra):
    profile = classify_symbol(SimpleNamespace(name=symbol, digits=2, point=.01, trade_tick_size=.01))
    q = dict(bid=100.13, ask=100.14, spread=.01, raw_time=540,
             stop_cap_pct=profile['stop_cap_pct'], review_required=profile['review_required'],
             spread_atr_limit=profile['spread_atr_limit'],
             min_tick=profile['min_tick'], trade_mode=4, asset_class=profile['asset_class'])
    q.update(extra)
    return q


def analyze_five(q, short=False):
    data, context = completed_five_fixture(short)
    # The actual five-star sequence executes through public analyze(). Isolate
    # unrelated models so their fixture structure is not assumed to be a setup.
    with ExitStack() as stack:
        for function, model in (('simple', 'course15'), ('three', 'course4h'),
                                ('flip', 'flip'), ('volume', 'volume')):
            stack.enter_context(patch.object(engine, function, return_value=engine.candidate(model)))
        return engine.analyze(data, q, context)['models'][0]


class AssetEngineTest(unittest.TestCase):
    def test_completed_equity_and_unknown_sequences_require_review(self):
        self.assertEqual(analyze_five(profile_quote())['stage'], 'READY')
        for symbol in ('AMD', 'NVDA', 'UNKNOWN_CONTRACT'):
            with self.subTest(symbol=symbol):
                result = analyze_five(profile_quote(symbol))
                self.assertEqual(len(result['checks']), 6)
                self.assertEqual(result['stage'], 'REVIEW')
                self.assertIn('sl', result)

    def test_wide_spread_requires_review_with_valid_structure(self):
        self.assertEqual(analyze_five(profile_quote())['stage'], 'READY')
        q=profile_quote(ask=100.21,spread=.08,stop_cap_pct=5,spread_atr_limit=.35)
        result=analyze_five(q)
        self.assertEqual(result['stage'],'REVIEW')
        self.assertIn('spread',result['reason'])
        self.assertEqual(len(result['checks']),6)

    def test_broker_direction_restrictions_apply_both_ways(self):
        for trade_mode, short, expected in ((1, False, 'READY'), (1, True, 'REVIEW'),
                                             (2, False, 'REVIEW'), (2, True, 'READY')):
            with self.subTest(mode=trade_mode, short=short):
                q = profile_quote(trade_mode=trade_mode)
                if short:
                    q.update(bid=99.87, ask=99.88)
                self.assertEqual(analyze_five(q, short)['stage'], expected)

    def test_disabled_and_close_only_symbols_cannot_be_ready(self):
        for trade_mode in (0, 3):
            with self.subTest(mode=trade_mode):
                self.assertEqual(analyze_five(profile_quote(trade_mode=trade_mode))['stage'], 'REVIEW')

    def test_structural_stops_round_outward_and_preserve_rr(self):
        zone = {'lo': 99.93, 'hi': 100.08}
        for direction, entry, extreme in ((1, 100.15, 99.87), (-1, 99.85, 100.31)):
            with self.subTest(direction=direction):
                plan = engine.levels(zone, direction, entry, .02, .2, extreme, rr=3, min_tick=.05)
                self.assertGreaterEqual(direction*(extreme-plan['sl']) + 1e-10, .05)
                self.assertAlmostEqual(plan['sl']/.05, round(plan['sl']/.05))
                self.assertAlmostEqual(abs(plan['tp']-entry)/abs(entry-plan['sl']), 3)
                self.assertAlmostEqual(plan['stop_pct'], abs(entry-plan['sl'])/entry*100)

    def test_price_cap_marks_review_without_moving_stop(self):
        candidate = dict(stage='READY', d=1, entry=100., sl=99., tp=102.,
                         stop_pct=1., signal_t=100, reason='Completed')
        quote = dict(bid=100., ask=100.01, spread=.01, stop_cap_pct=.3)
        result = engine.fresh_market(copy.deepcopy(candidate), [], quote, 1., 100)
        self.assertEqual(result['stage'], 'REVIEW')
        self.assertEqual(result['sl'], 99.)
        self.assertEqual(result['stop_pct'], 1.)
        quote['stop_cap_pct'] = None
        self.assertEqual(engine.fresh_market(copy.deepcopy(candidate), [], quote, 1., 100)['stage'], 'REVIEW')

    def test_terminal_expired_stage_is_not_promoted_by_risk_cap(self):
        candidate = dict(stage='EXPIRED', d=1, entry=100., sl=99., tp=102.,
                         stop_pct=1., signal_t=100, reason='Too extended from OB')
        quote = dict(bid=100., ask=100.01, spread=.01, stop_cap_pct=.3)
        result = engine.fresh_market(copy.deepcopy(candidate), [], quote, 1., 100)
        self.assertEqual(result['stage'], 'EXPIRED')
        self.assertEqual(result['reason'], 'Too extended from OB')

    def test_stock_usd_base_and_profit_are_not_misclassified_as_forex(self):
        p = classify_symbol(SimpleNamespace(name='NVDA', currency_base='USD', currency_profit='USD',
                                           path='Stocks\\US', trade_calc_mode=2))
        self.assertEqual(p['asset_class'], 'us_equity')
        self.assertEqual(p['label'], 'NVDA')
        self.assertTrue(p['review_required'])


if __name__ == '__main__':
    unittest.main(verbosity=2)
