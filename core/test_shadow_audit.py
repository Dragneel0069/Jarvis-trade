"""Regression tests for observation-only changes; uses the original fake MT5."""
import unittest, time, tempfile, json
from pathlib import Path
from test_shadow import MT, C, fixture
from aurora_shadow import new_ledger, load_ledger, poll, render, Blocked

class AuditTests(unittest.TestCase):
    def setUp(self):
        self.mt=MT(); self.now=time.time(); self.s,self.r,self.m=fixture(self.mt,self.now); self.l=new_ledger(C)
    def step(self):
        self.l,rows=poll(self.mt,C,self.l,self.s,lambda:self.s,self.now)
        return rows
    def current(self): return next(iter(self.l['setup_current'].values()))
    def test_expired_is_visible_not_executed(self):
        self.m.update(stage='EXPIRED',reason='Confirmation is no longer fresh; wait for a new setup.',signal_t=self.mt.raw-201)
        self.assertEqual(self.step(),[]); self.assertIsNone(self.l['position']); self.assertEqual(self.l['consumed'],[])
        x=self.current(); self.assertEqual(x['checks_completed'],6); self.assertEqual(x['scanner_stage'],'EXPIRED'); self.assertEqual(x['signal_age_seconds'],201); self.assertEqual(x['decision'],'NOT EVALUATED'); self.assertFalse(x['ready_observed']); self.assertIn('no longer fresh',x['scanner_reason'])
    def test_forming_then_ready_then_expired(self):
        self.m.update(stage='FORMING',checks=['check']*5,signal_t=None,reason='Waiting for close')
        self.assertEqual(self.step(),[]); self.assertEqual(self.current()['checks_completed'],5)
        self.m.update(stage='READY',checks=['check']*6,signal_t=self.mt.raw-10,reason='Full sequence detected')
        self.assertEqual(self.step()[0]['status'],'SHADOW OPEN'); self.assertTrue(self.current()['ready_observed'])
        self.m.update(stage='EXPIRED',reason='Expired')
        self.assertEqual(self.step(),[]); self.assertTrue(self.current()['ready_observed']); self.assertIsNotNone(self.l['position']); self.assertEqual([x['scanner_stage'] for x in self.l['setup_history']],['FORMING','READY','EXPIRED'])
    def test_duplicate_snapshots_do_not_spam_history(self):
        self.m.update(stage='EXPIRED',reason='Expired'); self.step(); self.step(); self.assertEqual(len(self.l['setup_history']),1)
    def test_review_is_observed_only(self):
        self.m.update(stage='REVIEW',reason='Context conflict'); self.assertEqual(self.step(),[]); self.assertIsNone(self.l['position']); self.assertEqual(self.current()['scanner_stage'],'REVIEW')
    def test_ready_block_reason_matches_execution(self):
        self.mt.mult=200000; rows=self.step(); self.assertEqual(self.current()['decision'],'WAIT'); self.assertEqual(self.current()['decision_reason'],rows[0]['reason'])
    def test_invalidated_is_not_executed(self):
        self.m.update(stage='INVALIDATED',reason='Stop breached'); self.assertEqual(self.step(),[]); self.assertEqual(self.current()['scanner_stage'],'INVALIDATED'); self.assertIsNone(self.l['position'])
    def test_below_attention_threshold(self):
        self.m.update(stage='FORMING',checks=['check']*4); self.step(); self.assertEqual(self.l['setup_current'],{})
    def test_unsupported_model_not_evaluated(self):
        self.m.update(model='flip',stage='REVIEW'); self.assertEqual(self.step(),[]); self.assertEqual(self.l['setup_current'],{})
    def test_stale_observation_flag(self):
        self.m.update(stage='EXPIRED'); self.r['analysis_age']=17; self.step(); self.assertFalse(self.current()['feed_fresh'])
    def test_previous_ledger_migrates(self):
        self.l.pop('setup_history'); self.l.pop('setup_current'); self.l['events']=[{'reason':'existing'}]
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ledger.json'; p.write_text(json.dumps(self.l)); loaded=load_ledger(p,C); self.assertEqual(loaded['events'],self.l['events']); self.assertEqual(loaded['setup_history'],[]); self.assertEqual(loaded['setup_current'],{})
    def test_dashboard_displays_observation_and_history(self):
        self.m.update(stage='EXPIRED',reason='Confirmation is no longer fresh'); rows=self.step()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'dashboard.html'; render(p,C,self.l,rows,'test',self.now); doc=p.read_text(); self.assertIn('Observed setups (80%+)',doc); self.assertIn('6/6',doc); self.assertIn('EXPIRED',doc); self.assertIn('NOT EVALUATED',doc); self.assertIn('Recent eligible decisions',doc)
    def test_existing_ready_decision_is_recognized(self):
        self.mt.mult=200000; self.step(); self.l['setup_history']=[]; self.l['setup_current']={}
        self.m.update(stage='EXPIRED',reason='Expired'); self.step(); self.assertTrue(self.current()['ready_observed'])
    def test_source_change_does_not_commit(self):
        self.m.update(stage='EXPIRED'); other=json.loads(json.dumps(self.s)); other['connection']['source_id']='different'
        with self.assertRaises(Blocked): poll(self.mt,C,self.l,self.s,lambda:other,self.now)
        self.assertEqual(self.l['setup_history'],[])

if __name__=='__main__': unittest.main(verbosity=2)
