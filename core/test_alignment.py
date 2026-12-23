"""Offline tests for the strategy-specific gate and explicit manual-confirmed path."""
import contextlib
import io
import json
import unittest
import aurora_auto_demo as auto
import aurora_shadow as shadow
import early_desk as desk
import test_auto_demo as fixtures
from strategy_alignment import ALIGNMENT_REVIEW, MODEL_TIMEFRAMES, model_alignment, evaluation_stage
from test_demo_execution import SYMBOL
from unittest.mock import patch
from contextlib import ExitStack
import engine
from test_asset_engine import completed_five_fixture, profile_quote


class AlignmentTests(unittest.TestCase):
    def setUp(self):
        fixtures.AutoTests.setUp(self)
        self.context_d=1
        self.execution_d=1
        self.h4_d=-1
        self.one_d=-1
        self.fifteen_d=-1
        self.folder=self.root/'strategy_execution'

    def data(self):
        s=fixtures.AutoTests.data(self)
        s['version']='3.1.9'
        f=s['symbols'][SYMBOL]['summary']['frames']
        context_tf,execution_tf=MODEL_TIMEFRAMES[self.model]
        for tf,d in [('4H',self.h4_d),('1H',self.one_d),('15m',self.fifteen_d),(context_tf,self.context_d),(execution_tf,self.execution_d)]:
            if d is None: f.pop(tf,None)
            else: f[tf]=dict(d=d)
        return s

    def run_auto(self,n=1,step=lambda _:None,read=None):
        with contextlib.redirect_stdout(io.StringIO()):
            rc=auto.run(self.mt,self.root,read=read or self.data,sleep=step,max_cycles=n,early_enabled=True)
        return rc,json.loads(self.report_path.read_text())

    def offer(self):
        x=desk.public(self.folder,self.data())
        self.assertTrue(x['available'],x)
        self.assertEqual(len(x['offers']),1,x)
        o=x['offers'][0]
        self.assertEqual(o['kind'],'manual-confirmed')
        return o

    def click(self):
        o=self.offer()
        return desk.queue(self.folder,self.data(),{'offer_id':o['id']})

    def counter(self):
        self.context_d=-1
        self.stage='REVIEW'; self.reason=ALIGNMENT_REVIEW

    def test_aligned_long_other_frames_conflict(self):
        rc,r=self.run_auto(); self.assertEqual(rc,0,r); self.assertEqual(len(self.mt.sends),1)
        p=r['attempts'][0]['ticket'];self.assertTrue(p['alignment']['aligned']);self.assertEqual(p['entry_kind'],'automatic-confirmed')

    def test_aligned_short(self):
        self.context_d=self.execution_d=self.d=-1
        self.ref=self.mt.tick.bid; self.sl=self.ref+100;self.tp=self.ref-200
        rc,r=self.run_auto();self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1);self.assertEqual(self.mt.sends[0]['type'],1)

    def test_volume_aligned(self):
        self.model='volume';self.nchecks=5
        self.run_auto(); self.assertEqual(len(self.mt.sends),1)

    def test_countertrend_never_auto(self):
        self.counter(); seen=[]
        def step(_): seen.append(self.offer());self.assertFalse(self.mt.sends)
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertEqual(len(seen),2);self.assertFalse(self.mt.sends)

    def test_execution_direction_conflict(self):
        self.execution_d=-1
        rc,r=self.run_auto(1,lambda _: self.offer());self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends)

    def test_both_trends_oppose_candidate(self):
        self.context_d=self.execution_d=-1
        self.run_auto();self.assertFalse(self.mt.sends)

    def test_missing_or_neutral_context_never_auto(self):
        for d in (None,0,True):
            self.context_d=d;self.run_auto();self.assertFalse(self.mt.sends)

    def test_missing_execution_never_auto(self):
        self.execution_d=None;self.run_auto();self.assertFalse(self.mt.sends)

    def test_manual_confirmed_click_and_duplicate_after_restart(self):
        self.counter(); phases=[0]
        def step(_):
            if phases[0]==0:self.click()
            elif phases[0]==1:
                self.assertEqual(len(self.mt.sends),1);self.mt.close()
                self.context_d=1;self.stage='READY';self.reason='';self.offset=5
            phases[0]+=1
        rc,r=self.run_auto(4,step);self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1)
        self.assertEqual(r['attempts'][0]['entry_kind'],'user-initiated-confirmed')
        self.assertFalse(r['attempts'][0]['ticket']['alignment']['aligned']);self.assertEqual(r['closed_verified'],1)
        self.run_auto(2);self.assertEqual(len(self.mt.sends),1)

    def test_manual_volume_click(self):
        self.model='volume';self.nchecks=5;self.counter();phases=[0]
        def step(_):
            if phases[0]==0:self.click()
            phases[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1)
        self.assertEqual(r['attempts'][0]['entry_kind'],'user-initiated-confirmed')

    def test_alignment_changes_before_final_send(self):
        def read():
            if self.calls>=2:self.execution_d=-1
            return self.data()
        rc,r=self.run_auto(1,read=read);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends)
        self.assertFalse(list(self.folder.glob('attempt_*.json')))

    def test_manual_ticket_not_substituted_if_context_becomes_aligned(self):
        self.counter();phases=[0]
        def step(_):
            if phases[0]==0:
                self.click();self.context_d=1;self.stage='READY';self.reason=''
            phases[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends)
        self.assertEqual(r['early_desk_feedback']['status'],'REJECTED')

    def test_manual_ticket_rejects_expired_setup(self):
        self.counter();phases=[0]
        def step(_):
            if phases[0]==0:self.click();self.stage='EXPIRED'
            phases[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends)
        self.assertEqual(r['early_desk_feedback']['status'],'REJECTED')

    def test_manual_does_not_bypass_risk(self):
        self.counter();self.mt.factor=100
        def step(_):self.assertFalse(desk.public(self.folder,self.data())['offers'])
        rc,r=self.run_auto(1,step);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends)

    def test_manual_no_other_review_override(self):
        self.counter();self.reason='Asset adaptation requires review'
        def step(_):self.assertFalse(desk.public(self.folder,self.data())['offers'])
        self.run_auto(1,step);self.assertFalse(self.mt.sends)

    def test_manual_click_then_real_switch(self):
        self.counter();phases=[0]
        def step(_):
            if phases[0]==0:self.click();self.mt.a.trade_mode=2
            phases[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,1,r);self.assertFalse(self.mt.sends)



class ScannerPolicyTests(unittest.TestCase):
    def test_all_five_timeframe_pairs(self):
        expected={'five':('5m','1m'),'volume':('15m','5m'),'course15':('15m','15m'),'course4h':('4H','15m'),'flip':('15m','5m')}
        self.assertEqual(MODEL_TIMEFRAMES,expected)
        for model,(ctx,exe) in expected.items():
            for d in (1,-1):
                with self.subTest(model=model,d=d):
                    frames={tf:{'d':-d} for tf in engine.TF}
                    frames[ctx]=frames[exe]={'d':d}
                    a=model_alignment(frames,{'model':model,'d':d})
                    self.assertTrue(a['aligned']);self.assertEqual((a['context_tf'],a['execution_tf']),(ctx,exe))
                    frames[exe]={'d':-d}
                    self.assertFalse(model_alignment(frames,{'model':model,'d':d})['aligned'])

    def five_analysis(self, m1, h4, **qextra):
        data,ctx=completed_five_fixture()
        for tf,d in [('1m',m1),('4H',h4),('15m',-1),('1H',-1)]:
            ctx['states'][tf]['d']=d;ctx['frames'][tf]['d']=d
        with ExitStack() as stack:
            for fn,model in [('simple','course15'),('three','course4h'),('flip','flip'),('volume','volume')]:
                stack.enter_context(patch.object(engine,fn,return_value=engine.candidate(model)))
            return engine.analyze(data,profile_quote(**qextra),ctx)

    def test_scanner_ready_against_4h_if_five_pair_matches(self):
        a=self.five_analysis(1,-1);c=a['models'][0]
        self.assertEqual(c['stage'],'READY');self.assertEqual(len(c['checks']),6)
        self.assertTrue(c['alignment']['aligned'])

    def test_scanner_review_when_m1_conflicts_or_neutral(self):
        baseline=self.five_analysis(1,1)['models'][0]
        for d in (-1,0):
            a=self.five_analysis(d,1);c=a['models'][0]
            self.assertEqual(c['stage'],'REVIEW');self.assertEqual(c['reason'],ALIGNMENT_REVIEW)
            self.assertFalse(c['alignment']['aligned']);self.assertTrue(evaluation_stage({'summary':a},c))
            for k in ('checks','entry','sl','tp','signal_t','key'):
                self.assertEqual(c[k],baseline[k])

    def test_asset_review_not_overridden_by_alignment(self):
        a=self.five_analysis(-1,1,review_required=True);c=a['models'][0]
        self.assertEqual(c['stage'],'REVIEW');self.assertNotEqual(c['reason'],ALIGNMENT_REVIEW)
        self.assertFalse(evaluation_stage({'summary':a},c))
        self.assertFalse(desk.manual_candidate({'summary':a},c))

    def test_course_models_remain_outside_auto_gate(self):
        for model in ('course15','course4h','flip'):
            self.assertFalse(evaluation_stage({'summary':{'frames':{tf:{'d':1} for tf in engine.TF}}}, {'model':model,'d':1,'stage':'READY'}))


if __name__=='__main__':unittest.main(verbosity=2)
