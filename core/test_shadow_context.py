"""Demo-only regression tests for the direction-advisory policy."""
import json, tempfile, time, unittest
from pathlib import Path
from aurora_shadow import COUNTERTREND_REVIEW, CONTEXT_POLICY, new_ledger, poll, render, load_ledger
from test_shadow import C, MT, fixture

class ContextTests(unittest.TestCase):
    def setUp(self):
        self.mt=MT(); self.now=time.time()
        self.s,self.r,self.m=fixture(self.mt,self.now,d=-1)
        self.l=new_ledger(C)
    def step(self):
        self.l,rows=poll(self.mt,C,self.l,self.s,lambda:self.s,self.now)
        return rows
    def countertrend(self,one=-1):
        self.r['summary']['frames']['4H'].update(d=1,phase='Pullback')
        self.r['summary']['frames']['1H'].update(d=one,phase='Push / near extreme')
        self.m.update(stage='REVIEW',reason=COUNTERTREND_REVIEW)
        self.r['summary']['context']['candidates'][self.m['model']].update(severity='warning',warnings=[{'code':'countertrend_4h','title':'Short is countertrend to 4H'}])
    def assert_block(self,reason):
        rows=self.step(); self.assertEqual(len(rows),1); self.assertEqual(rows[0]['status'],'WAIT'); self.assertIn(reason,rows[0]['reason']); self.assertIsNone(self.l['position'])
    def test_bullish_4h_bearish_1h_short_pullback(self):
        self.countertrend(); rows=self.step(); r=rows[0]
        self.assertEqual(r['status'],'SHADOW OPEN'); self.assertEqual(r['context_type'],'4H pullback trade'); self.assertEqual(r['scanner_stage'],'REVIEW'); self.assertEqual(r['context_policy'],CONTEXT_POLICY); self.assertEqual(r['d'],-1); self.assertEqual(r['context_warnings'],['Short is countertrend to 4H']); self.assertAlmostEqual(r['planned_risk'],.35)
        self.assertEqual(self.l['position']['sl'],self.m['sl']); self.assertEqual(self.l['position']['tp'],self.m['tp'])
        obs=next(iter(self.l['setup_current'].values())); self.assertEqual(obs['decision'],'SHADOW OPEN'); self.assertFalse(obs['ready_observed']); self.assertEqual(obs['context_type'],'4H pullback trade')
        self.step(); self.assertFalse(next(iter(self.l['setup_current'].values()))['ready_observed'])
        self.assertEqual(len(self.l['consumed']),1)
    def test_bullish_4h_bullish_1h_short_scalp(self):
        self.countertrend(one=1); self.assertEqual(self.step()[0]['context_type'],'Counter-trend scalp'); self.assertIsNotNone(self.l['position'])
    def test_volume_countertrend(self):
        self.s,self.r,self.m=fixture(self.mt,self.now,d=-1,model='volume'); self.countertrend(); self.assertEqual(self.step()[0]['status'],'SHADOW OPEN')
    def test_bearish_4h_long_pullback(self):
        self.s,self.r,self.m=fixture(self.mt,self.now,d=1); self.r['summary']['frames']['4H']['d']=-1; self.m.update(stage='REVIEW',reason=COUNTERTREND_REVIEW); self.assertEqual(self.step()[0]['context_type'],'4H pullback trade'); self.assertIsNotNone(self.l['position'])
    def test_other_review_is_not_eligible(self):
        self.countertrend(); self.m['reason']='Pattern complete, but price-distance cap is unverified or exceeded.'; self.assertEqual(self.step(),[]); self.assertIsNone(self.l['position'])
    def test_review_reason_without_opposed_4h(self):
        self.m.update(stage='REVIEW',reason=COUNTERTREND_REVIEW); self.assertEqual(self.step(),[])
    def test_manual_asset_review_guard(self):
        self.countertrend(); self.r['quote']['review_required']=True; self.assert_block('Asset adaptation')
    def test_missing_asset_review_guard(self):
        self.countertrend(); self.r['quote'].pop('review_required'); self.assert_block('Asset adaptation')
    def test_spread_guard_after_direction_review(self):
        self.countertrend(); self.r['summary']['spread_atr']=.6; self.assert_block('Spread limit')
    def test_stop_cap_guard_after_direction_review(self):
        self.countertrend(); self.r['quote']['stop_cap_pct']=.001; self.assert_block('stop distance exceeds model cap')
    def test_direction_restriction_after_direction_review(self):
        self.countertrend(); from types import SimpleNamespace as NS
        self.mt.symbol_info=lambda symbol:NS(trade_mode=1); self.assert_block('Broker direction restricted')
    def test_risk_guard_after_direction_review(self):
        self.countertrend(); self.mt.mult=200000; self.assert_block('exceeds')
    def test_expired_complete_never_eligible(self):
        self.countertrend(); self.m.update(stage='EXPIRED',reason='Confirmation is no longer fresh; wait for a new setup.'); self.assertEqual(self.step(),[]); self.assertIsNone(self.l['position'])
    def test_invalidated_never_eligible(self):
        self.countertrend(); self.m.update(stage='INVALIDATED',reason='Stop breached'); self.assertEqual(self.step(),[])
    def test_late_countertrend_blocked(self):
        self.countertrend(); self.m['signal_t']=self.mt.raw-181; self.assert_block('no longer fresh')
    def test_incomplete_countertrend_blocked(self):
        self.countertrend(); self.m['checks'].pop(); self.assert_block('Incomplete')
    def test_position_limit_retained(self):
        self.countertrend(); self.s['symbols']['GBPUSD']=self.r; rows=self.step(); self.assertEqual(rows[0]['status'],'SHADOW OPEN'); self.assertIn('One-position limit',rows[1]['reason'])
    def test_daily_limit_retained(self):
        from aurora_shadow import day
        self.countertrend(); self.l['closed']=[dict(day=day(self.now),net_pnl=-.2)]*3; self.assert_block('Daily virtual loss')
    def test_unknown_context_advisory(self):
        self.r['summary']['frames']={}; self.r['summary']['context']={}; r=self.step()[0]; self.assertEqual(r['context_type'],'Unconfirmed / mixed context'); self.assertEqual(r['status'],'SHADOW OPEN')
    def test_closed_ledger_compatible(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ledger.json'; self.l['events']=[{'id':'old','status':'WAIT','reason':'1H direction/phase is not aligned'}]; p.write_text(json.dumps(self.l)); loaded=load_ledger(p,C); self.assertEqual(loaded['events'],self.l['events']); self.assertIsNone(loaded['position'])
    def test_render_context_fields(self):
        self.countertrend(); rows=self.step()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'page.html'; render(p,C,self.l,rows,'test',self.now); doc=p.read_text(); self.assertIn('4.0.5',doc); self.assertIn('4H pullback trade',doc); self.assertIn('Short is countertrend to 4H',doc); self.assertIn('Current eligible signal decisions',doc)
if __name__=='__main__': unittest.main(verbosity=2)
