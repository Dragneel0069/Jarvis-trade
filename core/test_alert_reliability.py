"""Read-only synthetic regression tests; no live broker or real trades."""
import copy
import unittest
from unittest.mock import patch
import aurora
from test_scanner import FakeClock, MultiMT5, VISIBLE_SYMBOLS

class AlertReliability(unittest.TestCase):
    def make(self, names=('XAUUSD.a',), budget=24):
        clock=FakeClock(); mt=MultiMT5(clock,names)
        cfg={**copy.deepcopy(aurora.CONFIG),'max_history_calls_per_poll':budget}
        scan=aurora.Scanner(mt,cfg,clock=lambda:clock.mono,wall=lambda:clock.epoch)
        self.addCleanup(scan.close)
        return scan,mt,clock

    def fixture(self):
        stage=['FORMING']; analyze=aurora.analyze
        def fake(data,q,**kwargs):
            a=analyze(data,q,**kwargs)
            a['models']=[dict(model='five',name='Five-star synthetic',key='fixture',stage=stage[0],checks=['a']*(6 if stage[0] in ('READY','EXPIRED') else 5),direction='Long',d=1,reason='Fixture')]
            a['context']={}
            return a
        return stage, fake

    def test_short_quote_gap_keeps_baseline_and_reports_fresh_transition(self):
        sc,mt,clock=self.make();stage,fake=self.fixture();n='XAUUSD.a'
        with patch.object(aurora,'analyze',side_effect=fake):
            self.assertFalse(sc.poll()['symbols'][n]['live'])
            clock.advance(3);self.assertTrue(sc.poll()['symbols'][n]['live'])
            mt.frozen_quotes[n]=mt.symbol_info_tick(n)
            clock.advance(46);stage[0]='READY';s=sc.poll()
            self.assertFalse(s['symbols'][n]['live']);self.assertEqual(s['alerts'],[])
            self.assertEqual(s['scanner']['alert_short_gap'],1)
            del mt.frozen_quotes[n];clock.advance(3);s=sc.poll()
            self.assertTrue(s['symbols'][n]['live']);self.assertEqual(s['scanner']['alert_tracking'],1)
            self.assertEqual([a['stage'] for a in s['alerts']],['READY'])
            self.assertTrue(s['alerts'][0]['after_feed_gap'])
            clock.advance(3);self.assertEqual(len(sc.poll()['alerts']),1)

    def test_recovery_never_replays_expired_as_ready(self):
        sc,mt,clock=self.make();stage,fake=self.fixture();n='XAUUSD.a'
        with patch.object(aurora,'analyze',side_effect=fake):
            sc.poll();clock.advance(3);sc.poll()
            mt.frozen_quotes[n]=mt.symbol_info_tick(n)
            clock.advance(46);stage[0]='READY';self.assertEqual(sc.poll()['alerts'],[])
            stage[0]='EXPIRED';del mt.frozen_quotes[n];clock.advance(3)
            s=sc.poll();self.assertEqual([a['stage'] for a in s['alerts']],['EXPIRED'])

    def test_long_gap_rebaselines_without_replay(self):
        sc,mt,clock=self.make();stage,fake=self.fixture();n='XAUUSD.a'
        with patch.object(aurora,'analyze',side_effect=fake):
            sc.poll();clock.advance(3);sc.poll()
            mt.frozen_quotes[n]=mt.symbol_info_tick(n)
            clock.advance(100);stage[0]='READY';s=sc.poll()
            self.assertFalse(s['symbols'][n]['live']);self.assertEqual(s['scanner']['alert_short_gap'],0)
            del mt.frozen_quotes[n];clock.advance(3);s=sc.poll();self.assertTrue(s['symbols'][n]['live']);self.assertEqual(s['alerts'],[])

    def test_heartbeat_and_all_market_m1_priority(self):
        names=VISIBLE_SYMBOLS[:11];sc,mt,clock=self.make(names)
        for _ in range(8):
            s=sc.poll();clock.advance(3)
        self.assertEqual(s['scanner']['poll_seconds'],3)
        self.assertEqual(s['scanner']['cycle_number'],8)
        self.assertEqual(s['scanner']['cycle_interval_seconds'],3)
        self.assertEqual(s['scanner']['alert_tracking'],len(names))
        clock.advance(70);mt.requests.clear();s=sc.poll()
        calls=mt.requests;self.assertLessEqual(len(calls),24)
        self.assertGreaterEqual(len(set(r[0] for r in calls[:18] if r[1]==1)),8)
        # Rollover eventually services every market; slower TF checks continue.
        for _ in range(4):
            clock.advance(3);s=sc.poll()
        self.assertTrue(all(r['bar_lag_seconds']<60 for r in s['symbols'].values()))
        self.assertTrue(any(r[1]!=1 for r in mt.requests))

if __name__=='__main__': unittest.main()
