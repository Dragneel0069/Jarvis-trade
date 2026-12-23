"""Offline tests of the explicit, separate demo-only test profile.
No MetaTrader5 import, network access or actual broker order calls.
"""
import copy, json, tempfile, time, unittest
from pathlib import Path
from unittest.mock import patch
from test_shadow import C, MT, fixture
from aurora_shadow import (Blocked, cfg_load, select_profile, profile_info, new_ledger,
                           load_ledger, assert_other_profile_idle, poll, render, budget,
                           SPREAD_REVIEW, COUNTERTREND_REVIEW, TEST_PROFILE, TEST_EXECUTION_POLICY)

class DemoTestProfile(unittest.TestCase):
    def setUp(self):
        self.c=select_profile(C, True)
        self.mt=MT(); self.now=time.time()
        self.s,self.r,self.m=fixture(self.mt,self.now)
        self.r['quote']['asset_class']='crypto'
        self.l=new_ledger(self.c)
    def step(self):
        with patch('time.time', return_value=self.now):
            self.l,rows=poll(self.mt,self.c,self.l,self.s,lambda:self.s,self.now)
        return rows
    def move(self,bid,ask):
        self.mt.bid,self.mt.ask=bid,ask; self.mt.raw+=3; self.now+=3
        self.s['server_time']=self.now
        self.r['quote'].update(bid=bid,ask=ask,raw_time=self.mt.raw,spread=ask-bid)
    def test_explicit_profile_does_not_mutate_config(self):
        self.assertEqual(C['risk_percent'],.5); self.assertEqual(budget(self.c),10)
        self.assertEqual(profile_info(self.c)['spread_cap_r'],.5)
        self.assertEqual(budget(select_profile(C,False)),.5)
        with self.assertRaises(Blocked): select_profile(self.c,False)
    def test_base_config_cannot_enable_test_by_editing_json(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'shadow_config.json'; p.write_text(json.dumps({**C,'run_profile':TEST_PROFILE}))
            self.assertNotIn('run_profile',cfg_load(p))
            p.write_text(json.dumps({**C,'risk_percent':10,'run_profile':TEST_PROFILE}))
            with self.assertRaises(Blocked): cfg_load(p)
    def test_other_server_rejected(self):
        with self.assertRaises(Blocked): select_profile({**C,'demo_server':'Other-Demo'},True)
    def test_wide_spread_and_min_lot_now_pass(self):
        self.mt.bid=self.mt.ask-.00012; self.r['summary']['spread_atr']=.5
        self.mt.mult=1000000
        self.m.update(stage='REVIEW',reason=SPREAD_REVIEW)
        r=self.step()[0]; self.assertEqual(r['status'],'SHADOW OPEN')
        a=r['diagnostics']; self.assertGreater(a['min_lot_total_risk'],.5)
        self.assertLessEqual(r['planned_risk'],10); self.assertAlmostEqual(a['spread_limit'],.00015)
        self.assertEqual(r['execution_policy'],TEST_EXECUTION_POLICY)
        self.assertEqual(r['run_profile'],TEST_PROFILE)
    def test_spread_above_hard_cap_blocks(self):
        self.mt.bid=self.mt.ask-.00016
        r=self.step()[0]; self.assertIn('Spread limit',r['reason']); self.assertIsNone(self.l['position'])
    def test_missing_atr_uses_verified_spread_test_only(self):
        self.r['summary']['spread_atr']=None
        r=self.step()[0]; self.assertEqual(r['status'],'SHADOW OPEN'); self.assertIsNone(r['diagnostics']['legacy_spread_limit'])
    def test_cash_risk_hard_cap(self):
        self.mt.mult=4000000
        r=self.step()[0]; self.assertIn('exceeds $10.00 budget',r['reason']); self.assertIsNone(self.l['position'])
    def test_margin_unchanged(self):
        self.mt.free=9; r=self.step()[0]; self.assertIn('margin exceeds',r['reason']); self.assertIsNone(self.l['position'])
    def test_stale_and_expired_remain_blocked(self):
        self.r['analysis_age']=16; self.assertIn('stale',self.step()[0]['reason']); self.assertIsNone(self.l['position'])
        self.r['analysis_age']=0; self.m['stage']='EXPIRED'; self.assertEqual(self.step(),[])
    def test_account_and_real_guard(self):
        self.mt.mode=2
        with self.assertRaises(Blocked): self.step()
        self.mt.mode=0; self.mt.login+=1
        with self.assertRaises(Blocked): self.step()
    def test_rr_unchanged(self):
        self.move(self.mt.bid+.00004,self.mt.ask+.00004)
        self.assertIn('reward/risk below',self.step()[0]['reason']); self.assertIsNone(self.l['position'])
    def test_separate_ledgers_and_switch_guard(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'SHADOW_LEDGER.json'; p.write_text(json.dumps(new_ledger(C)))
            assert_other_profile_idle(p)
            with self.assertRaises(Blocked): load_ledger(p,self.c)
            self.step(); p.write_text(json.dumps(self.l))
            with self.assertRaises(Blocked): assert_other_profile_idle(p)
            with self.assertRaises(Blocked): load_ledger(p,C)
    def test_lifecycle_open_tp_duplicate(self):
        self.r['summary']['frames']['4H']['d']=-1
        self.m.update(stage='REVIEW',reason=COUNTERTREND_REVIEW)
        r=self.step()[0]; self.assertEqual(r['status'],'SHADOW OPEN')
        self.move(self.m['tp']+.00001,self.m['tp']+.00003); self.step()
        self.assertEqual(self.l['closed'][0]['outcome'],'TP'); self.assertGreater(self.l['closed'][0]['net_pnl'],0)
        self.move(self.m['entry']-.00002,self.m['entry']); self.assertIn('already recorded',self.step()[0]['reason']); self.assertIsNone(self.l['position'])
    def test_lifecycle_sl_and_daily_limit(self):
        self.step(); self.move(self.m['sl']-.00001,self.m['sl']+.00001); self.step()
        self.assertEqual(self.l['closed'][0]['outcome'],'SL'); self.assertLess(self.l['closed'][0]['net_pnl'],0)
        self.l['closed']*=3
        self.m['key']='new-test-signal'; self.move(self.m['entry']-.00002,self.m['entry'])
        self.assertIn('Daily virtual loss',self.step()[0]['reason']); self.assertIsNone(self.l['position'])
    def test_profile_dashboard_and_risk_label(self):
        rows=self.step()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'test.html'; render(p,self.c,self.l,rows,'test',self.now)
            text=p.read_text(); self.assertIn('DEMO PIPELINE TEST MODE ONLY',text); self.assertIn('$10.000',text); self.assertIn('4.0.5',text)
            render(p,C,new_ledger(C),[],'test',self.now); text=p.read_text(); self.assertNotIn('DEMO PIPELINE TEST MODE ONLY',text); self.assertIn('$0.500',text)

if __name__=='__main__': unittest.main(verbosity=2)
