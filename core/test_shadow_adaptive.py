import copy,json,tempfile,time,unittest
from pathlib import Path
from unittest.mock import patch
from test_shadow import MT,C,fixture
from aurora_shadow import (new_ledger,poll,load_ledger,render,market_diagnostics,research_summary,
                           SPREAD_REVIEW,COUNTERTREND_REVIEW,EXECUTION_POLICY,Blocked)

class AdaptiveTests(unittest.TestCase):
    def setUp(self):
        self.mt=MT(); self.now=time.time(); self.s,self.r,self.m=fixture(self.mt,self.now); self.l=new_ledger(C)
    def step(self,reader=None):
        with patch("time.time",return_value=self.now):
            self.l,rows=poll(self.mt,C,self.l,self.s,reader or (lambda:self.s),self.now)
        return rows
    def move(self,bid,ask,seconds=3):
        self.mt.bid=bid;self.mt.ask=ask;self.mt.raw+=seconds;self.now+=seconds
        self.s['server_time']=self.now;self.r['quote'].update(raw_time=self.mt.raw,bid=bid,ask=ask,spread=ask-bid)
    def test_spread_only_review_can_pass(self):
        self.m.update(stage='REVIEW',reason=SPREAD_REVIEW)
        self.r['quote']['asset_class']='crypto';self.r['summary']['spread_atr']=.6
        row=self.step()[0];self.assertEqual(row['status'],'SHADOW OPEN');a=row['diagnostics']
        self.assertGreater(a['spread'],a['legacy_spread_limit']);self.assertLessEqual(a['spread'],a['spread_limit']);self.assertEqual(a['policy'],EXECUTION_POLICY)
    def test_class_caps_are_different(self):
        for asset,expected in [('forex',.00003),('gold',.000045),('crypto',.00006)]:
            with self.subTest(asset=asset):
                self.l=new_ledger(C);self.r['quote']['asset_class']=asset;self.r['summary']['spread_atr']=2
                self.assertAlmostEqual(self.step()[0]['diagnostics']['spread_limit'],expected)
    def test_ceiling_even_when_atr_high(self):
        self.r['quote']['asset_class']='crypto';self.r['summary']['spread_atr']=.001
        self.mt.bid=self.mt.ask-.00008
        row=self.step()[0];self.assertEqual(row['status'],'WAIT');self.assertIn('Spread limit',row['reason']);self.assertAlmostEqual(row['diagnostics']['spread_limit'],.000075)
    def test_unknown_atr_still_blocks(self):
        self.r['quote']['asset_class']='crypto';self.r['summary']['spread_atr']=None
        row=self.step()[0];self.assertEqual(row['status'],'WAIT');self.assertIsNone(row['diagnostics']['spread_limit'])
    def test_favorable_entry_beyond_10_percent(self):
        self.mt.bid-=.00006;self.mt.ask-=.00006
        row=self.step()[0];self.assertEqual(row['status'],'SHADOW OPEN');a=row['diagnostics'];self.assertLess(a['entry_drift_r'],-.1);self.assertGreater(a['remaining_rr'],2);self.assertEqual(row['sl'],self.m['sl']);self.assertEqual(row['tp'],self.m['tp'])
    def test_adverse_entry_still_blocks_rr(self):
        self.mt.bid+=.00003;self.mt.ask+=.00003
        row=self.step()[0];self.assertIn('reward/risk below',row['reason']);self.assertLess(row['diagnostics']['remaining_rr'],1.8)
    def test_multi_blocker_diagnostics(self):
        self.mt.mult=200000;self.r['summary']['spread_atr']=.6
        row=self.step()[0];a=row['diagnostics'];self.assertEqual(row['status'],'WAIT');self.assertEqual(len(a['blockers']),2);self.assertGreater(a['min_lot_total_risk'],.5);self.assertEqual(a['broker_bid'],self.mt.bid)
        self.assertIn('diagnostics',self.l['events'][0]);self.assertEqual(next(iter(self.l['setup_current'].values()))['diagnostics'],a)
    def test_stale_diagnosis_no_research(self):
        self.r['analysis_age']=16;row=self.step()[0];self.assertEqual(row['status'],'WAIT');self.assertIn('analysis_age=16s',row['diagnostics']['freshness_issues'][0]);self.assertFalse(self.l['research'])
    def test_sync_retry_accepts_same_newer_signal(self):
        self.mt.raw+=16;newer=copy.deepcopy(self.s);newer['server_time']+=.01;newer['symbols']['EURUSD']['quote']['raw_time']=self.mt.raw
        row=self.step(lambda:newer)[0];self.assertEqual(row['status'],'SHADOW OPEN');self.assertIn('Rechecked',row['diagnostics']['sync_retry'])
    def test_sync_retry_never_revives_expired(self):
        self.mt.raw+=16;newer=copy.deepcopy(self.s);newer['server_time']+=.01;newer['symbols']['EURUSD']['quote']['raw_time']=self.mt.raw;newer['symbols']['EURUSD']['summary']['models'][0]['stage']='EXPIRED'
        row=self.step(lambda:newer)[0];self.assertEqual(row['status'],'WAIT');self.assertFalse(self.l['research'])
    def test_sync_retry_different_source_discarded(self):
        self.mt.raw+=16;newer=copy.deepcopy(self.s);newer['server_time']+=.01;newer['connection']['source_id']='different'
        with self.assertRaises(Blocked):self.step(lambda:newer)
        self.assertIsNone(self.l['position'])
    def test_risk_rejected_research_tp(self):
        self.mt.mult=200000;row=self.step()[0];key=row['id'];self.assertIsNone(self.l['position']);self.assertEqual(self.l['research'][key]['outcome'],'OPEN')
        self.m['stage']='EXPIRED';self.move(self.m['tp']+.00001,self.m['tp']+.00003);self.step();r=self.l['research'][key];self.assertEqual(r['outcome'],'TP');self.assertAlmostEqual(r['result_r'],2);self.assertEqual(self.l['closed'],[]);self.assertEqual(research_summary(self.l)['TP'],1)
    def test_research_sl_uses_executable_exit(self):
        self.mt.mult=200000;key=self.step()[0]['id'];self.m['stage']='EXPIRED';self.move(self.m['sl']-.00001,self.m['sl']+.00001);self.step();r=self.l['research'][key];self.assertEqual(r['outcome'],'SL');self.assertLess(r['result_r'],-1);self.assertEqual(self.l['closed'],[])
    def test_research_short_uses_ask(self):
        self.s,self.r,self.m=fixture(self.mt,self.now,d=-1);self.mt.mult=200000;key=self.step()[0]['id'];self.m['stage']='EXPIRED';self.move(self.m['tp']-.00001,self.m['tp']+.00001);self.step();self.assertEqual(self.l['research'][key]['outcome'],'OPEN');self.move(self.m['tp']-.00003,self.m['tp']-.00001);self.step();self.assertEqual(self.l['research'][key]['outcome'],'TP')
    def test_research_gap_is_uncertain(self):
        self.mt.mult=200000;key=self.step()[0]['id'];self.m['stage']='EXPIRED';self.move(self.m['tp']+.00001,self.m['tp']+.00003,31);self.step();self.assertEqual(self.l['research'][key]['outcome'],'UNCERTAIN');self.assertNotIn('result_r',self.l['research'][key])
    def test_research_cached_tick_not_refreshing_seen(self):
        self.mt.mult=200000;key=self.step()[0]['id'];self.m['stage']='EXPIRED';self.now+=20;self.s['server_time']=self.now;self.step();self.now+=11;self.s['server_time']=self.now;self.step();self.assertEqual(self.l['research'][key]['outcome'],'UNCERTAIN')
    def test_later_accepted_is_separate(self):
        self.mt.mult=200000;key=self.step()[0]['id'];self.mt.mult=100000;self.step();self.assertEqual(self.l['research'][key]['outcome'],'LATER_ACCEPTED');self.assertIsNotNone(self.l['position']);self.assertEqual(research_summary(self.l)['LATER_ACCEPTED'],1)
    def test_research_duplicate_prevented(self):
        self.mt.mult=200000;key=self.step()[0]['id'];self.step();self.assertEqual(len(self.l['research']),1);self.assertEqual(self.l['research_seen'],[key])
    def test_one_position_skip_research(self):
        self.s['symbols']['GBPUSD']=self.r;rows=self.step();self.assertEqual(rows[1]['status'],'WAIT');self.assertIn('One-position limit',rows[1]['reason']);self.assertIn(rows[1]['id'],self.l['research'])
    def test_old_ledger_migration_and_restart_uncertain(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ledger.json';old=copy.deepcopy(self.l);old.pop('research');old.pop('research_seen');p.write_text(json.dumps(old));self.assertEqual(load_ledger(p,C)['research'],{})
            self.mt.mult=200000;key=self.step()[0]['id'];p.write_text(json.dumps(self.l));self.assertEqual(load_ledger(p,C)['research'][key]['outcome'],'UNCERTAIN')
    def test_market_health_and_dashboard(self):
        self.r['quote_age_observed']=19;rows=self.step();feed=market_diagnostics(self.s);self.assertFalse(feed[0]['shadow_fresh']);self.assertIn('quote_age_observed',feed[0]['freshness_issues'][0]);
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'page.html';render(p,C,self.l,rows,'test',self.now,feed);text=p.read_text();self.assertIn('Execution measurements',text);self.assertIn('Feed health by market',text);self.assertIn('Rejected setup research',text);self.assertIn('quote_age_observed=19s',text)
    def test_spread_review_still_requires_full_checks(self):
        self.m.update(stage='REVIEW',reason=SPREAD_REVIEW);self.m['checks'].pop();row=self.step()[0];self.assertIn('Incomplete',row['reason']);self.assertIsNone(self.l['position'])
    def test_accepted_signal_not_reclassified_as_rejected_research(self):
        self.step(); self.r['summary']['spread_atr']=.6; self.step(); self.assertFalse(self.l['research'])
    def test_research_not_created_on_expired_or_invalid_levels(self):
        self.m['stage']='EXPIRED';self.assertEqual(self.step(),[]);self.assertFalse(self.l['research']);self.m['stage']='READY';self.mt.bid=self.m['sl']-.00001;self.mt.ask=self.m['sl']+.00001;self.step();self.assertFalse(self.l['research'])

if __name__=='__main__':unittest.main(verbosity=2)
