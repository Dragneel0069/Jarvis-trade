"""Offline lifecycle tests. FakeMT5 only, no live connection/order calls."""
import contextlib
import io
import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from types import SimpleNamespace as NS

import aurora_auto_demo as auto
import aurora_strategy_execution as strategy
import aurora_shadow as shadow
from test_demo_execution import FakeMT5, state, EXPECTED, SYMBOL


class AutoTests(unittest.TestCase):
    def setUp(self):
        self.mt=FakeMT5(); self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        c=dict(demo_login=EXPECTED[0],demo_server=EXPECTED[1],virtual_capital_usd=100,risk_percent=.5,poll_seconds=3,max_positions=1,daily_loss_limit=3,cost_reserve_usd=.05)
        (self.root/'shadow_config.json').write_text(json.dumps(c)); (self.root/'config.json').write_text('{}')
        self.key='signal1';self.stage='READY';self.reason='';self.model='five';self.nchecks=6
        self.d=1;self.ref=self.mt.tick.ask;self.sl=self.ref-100;self.tp=self.ref+200;self.offset=10;self.source='x';self.stale=False
        self.seq=0;self.calls=0;self.callback=None
        self.report_path=self.root/'strategy_execution'/'AUTO_DEMO_REPORT.json'
        # Different order/deal IDs for successive fake positions. This also
        # tests the old receipt not confusing a newly opened position.
        original=self.mt.order_send
        def send(req):
            res=original(req)
            if self.mt.ps:
                self.seq+=1; p=self.mt.ps[-1]; p.ticket=p.identifier=500+self.seq*10
                deal=self.mt.deals[-1];deal.order=deal.position_id=p.identifier;deal.ticket=600+self.seq*10
                res.order=p.identifier;res.deal=deal.ticket
            return res
        self.mt.order_send=send
    def data(self):
        self.calls+=1
        s=state(self.mt);s['connection']['source_id']=self.source
        r=s['symbols'][SYMBOL];r['quote'].update(bid=self.mt.tick.bid,ask=self.mt.tick.ask,spread=self.mt.tick.ask-self.mt.tick.bid,review_required=False,stop_cap_pct=2,asset_class='crypto',spread_atr_limit=.5)
        if self.stale:r['analysis_age']=16
        r['summary']=dict(models=[dict(model=self.model,name='Test pattern',stage=self.stage,reason=self.reason,d=self.d,key=self.key,signal_t=self.mt.tick.time-self.offset,checks=['check']*self.nchecks,entry=self.ref,sl=self.sl,tp=self.tp)],frames={'4H':dict(d=self.d),'1H':dict(d=self.d),'15m':dict(d=self.d),'5m':dict(d=self.d),'1m':dict(d=self.d)},spread_atr=.2,context={})
        if self.callback: return self.callback(s)
        return s
    def run_auto(self,cycles=1,sleep=lambda _:None,read=None,monotonic=None):
        kw=dict(read=read or self.data,sleep=sleep,max_cycles=cycles)
        if monotonic is not None:kw['monotonic']=monotonic
        with contextlib.redirect_stdout(io.StringIO()): rc=auto.run(self.mt,self.root,**kw)
        r=json.loads(self.report_path.read_text()) if self.report_path.exists() else None
        return rc,r
    def test_open_no_confirmation(self):
        rc,r=self.run_auto();self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),1)
        self.assertTrue(r['automatic_trading']);self.assertFalse(r['per_trade_confirmation']);self.assertEqual(r['attempts'][0]['mode'],auto.MODE)
        self.assertEqual((self.mt.sends[0]['sl'],self.mt.sends[0]['tp'],self.mt.sends[0]['volume']),(self.sl,self.tp,.01))
        self.assertEqual(r['attempts'][0]['reconciliation']['status'],'OPEN_PROTECTED')
        self.assertTrue(r['attempts'][0]['reconciliation']['open_protection_evidence'])
        self.assertNotIn(str(EXPECTED[0]),json.dumps(r))
    def test_open_wait_no_second(self):
        def advance(_): self.key='different'
        self.run_auto(4,advance);self.assertEqual(len(self.mt.sends),1)
    def test_close_and_next_signal(self):
        def advance(_):
            if self.mt.ps:self.mt.close();self.key='signal2'
        rc,r=self.run_auto(2,advance);self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),2)
        self.assertEqual(r['attempts'][0]['reconciliation']['status'],'CLOSED_VERIFIED');self.assertEqual(r['daily_losses'],1)
        self.assertTrue(r['attempts'][0]['reconciliation']['open_protection_evidence'])
    def test_duplicate_after_close(self):
        def advance(_):
            if self.mt.ps:self.mt.close()
        self.run_auto(3,advance);self.assertEqual(len(self.mt.sends),1)
    def test_restart_protected_position(self):
        self.run_auto();self.key='new';rc,r=self.run_auto(2)
        self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['open_verified'],1)
    def test_restart_closed_duplicate(self):
        self.run_auto();self.mt.close();rc,r=self.run_auto(2);self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),1)
        self.assertEqual(r['daily_losses'],1)
    def test_loss_limit(self):
        def advance(_):
            if self.mt.ps:self.mt.close();self.key='next'+str(self.seq)
        rc,r=self.run_auto(8,advance);self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),3)
        self.assertEqual(r['status'],'DAILY_LOSS_LIMIT_REACHED');self.assertEqual(r['daily_losses'],3)
        self.run_auto();self.assertEqual(len(self.mt.sends),3)
    def test_legacy_4h_countertrend_can_auto_when_model_aligned(self):
        self.stage='REVIEW';self.reason=shadow.COUNTERTREND_REVIEW
        def conflict(s):
            s['symbols'][SYMBOL]['summary']['frames']['4H']['d']=-self.d;return s
        self.callback=conflict
        self.run_auto();self.assertEqual(len(self.mt.sends),1)
    def test_volume(self):
        self.model='volume';self.nchecks=5;self.run_auto();self.assertEqual(len(self.mt.sends),1)
    def test_sell(self):
        self.d=-1;self.ref=self.mt.tick.bid;self.sl=self.ref+100;self.tp=self.ref-200;self.run_auto();self.assertEqual(self.mt.sends[0]['type'],1)
    def test_forming(self): self.stage='FORMING';self.run_auto();self.assertFalse(self.mt.sends)
    def test_incomplete(self):self.nchecks=5;self.run_auto();self.assertFalse(self.mt.sends)
    def test_expired(self):self.stage='EXPIRED';self.run_auto();self.assertFalse(self.mt.sends)
    def test_other_review(self):self.stage='REVIEW';self.reason='manual review';self.run_auto();self.assertFalse(self.mt.sends)
    def test_stale(self):self.stale=True;self.run_auto();self.assertFalse(self.mt.sends)
    def test_risk(self):self.mt.factor=100;self.run_auto();self.assertFalse(self.mt.sends)
    def test_spread(self):self.mt.tick.bid-=100;self.run_auto();self.assertFalse(self.mt.sends)
    def test_check_rejection(self):self.mt.check_rc=10016;self.run_auto();self.assertFalse(self.mt.sends)
    def test_real_account(self):self.mt.a.trade_mode=2;rc,_=self.run_auto();self.assertEqual(rc,1);self.assertFalse(self.mt.sends)
    def test_wrong_login(self):self.mt.a.login+=1;self.run_auto();self.assertFalse(self.mt.sends)
    def test_wrong_server(self):self.mt.a.server='Other-Demo';self.run_auto();self.assertFalse(self.mt.sends)
    def test_algo_off(self):self.mt.t.trade_allowed=False;self.run_auto();self.assertFalse(self.mt.sends)
    def test_external_python_off(self):self.mt.t.tradeapi_disabled=True;self.run_auto();self.assertFalse(self.mt.sends)
    def test_existing_position(self):self.mt.ps.append(NS());self.run_auto();self.assertFalse(self.mt.sends)
    def test_existing_order(self):self.mt.os.append(NS());self.run_auto();self.assertFalse(self.mt.sends)
    def test_shadow_virtual_position(self):
        folder=self.root/'shadow_research_test';folder.mkdir();(folder/'SHADOW_LEDGER.json').write_text('{"position":{}}')
        self.run_auto();self.assertFalse(self.mt.sends)
    def test_shared_lock(self):
        with auto.broker.exclusive_shadow_lock(self.root): rc,r=self.run_auto();self.assertEqual(rc,1);self.assertIsNone(r)
        self.assertFalse(self.mt.sends)
    def test_real_switch_final_check(self):
        original=self.mt.order_check
        def check(req):
            r=original(req)
            if len(self.mt.checks)==2:self.mt.a.trade_mode=2
            return r
        self.mt.order_check=check;self.run_auto();self.assertFalse(self.mt.sends)
    def test_source_switch_before_send(self):
        def change(s):
            if self.calls>=3:s['connection']['source_id']='new'
            return s
        self.callback=change;rc,r=self.run_auto();self.assertEqual(rc,1);self.assertFalse(self.mt.sends)
    def test_scanner_temporary_outage_recovery(self):
        def read():
            s=self.data()
            if self.calls==2:raise OSError('test outage')
            return s
        self.run_auto(2,read=read);self.assertEqual(len(self.mt.sends),1)
    def test_protection_failure_halts(self):
        self.mt.result_mode='unprotected';rc,r=self.run_auto(4);self.assertEqual(rc,1);self.assertEqual(len(self.mt.sends),1)
        self.assertEqual(r['unresolved_attempts'],1);self.assertEqual(r['last_reconciled_broker_positions'],1)
        self.run_auto();self.assertEqual(len(self.mt.sends),1)
    def test_none_response_halts_and_persists(self):
        self.mt.result_mode='none';rc,r=self.run_auto(4);self.assertEqual(rc,1);self.assertEqual(len(self.mt.sends),1)
        self.mt.result_mode='fill';self.key='another';self.run_auto();self.assertEqual(len(self.mt.sends),1)
    def test_rejected_send_halts(self):
        self.mt.result_mode='reject';rc,r=self.run_auto(4);self.assertEqual(rc,1);self.assertEqual(len(self.mt.sends),1)
    def test_exception_send_halts(self):
        self.mt.result_mode='raise';rc,r=self.run_auto(4);self.assertEqual(rc,1);self.assertEqual(len(self.mt.sends),1)
    def test_later_protection_removed(self):
        def advance(_):
            if self.mt.ps:self.mt.ps[0].sl=0
        rc,r=self.run_auto(3,advance);self.assertEqual(rc,1);self.assertEqual(len(self.mt.sends),1)
    def test_session_time_limit(self):
        clock=[0]
        def advance(_):clock[0]=auto.SESSION_SECONDS+1
        self.stage='FORMING';rc,r=self.run_auto(3,advance,monotonic=lambda:clock[0]);self.assertEqual(rc,0);self.assertEqual(r['status'],'SESSION_ENDED');self.assertFalse(self.mt.sends)
    def test_session_ends_with_protected_position(self):
        clock=[0]
        def advance(_):clock[0]=auto.SESSION_SECONDS+1
        rc,r=self.run_auto(3,advance,monotonic=lambda:clock[0]);self.assertEqual(rc,0);self.assertEqual(r['status'],'SESSION_ENDED_POSITION_OPEN');self.assertEqual(len(self.mt.sends),1)
    def test_stop_keyboard_interrupt(self):
        self.stage='FORMING'
        def stop(_):raise KeyboardInterrupt()
        rc,r=self.run_auto(3,stop);self.assertEqual(rc,0);self.assertEqual(r['status'],'STOPPED');self.assertFalse(self.mt.sends)
    def test_shared_supervised_receipt(self):
        self.run_auto();self.mt.close();self.key='another'
        # 4.2.0 must be able to reconcile the shared ledger.
        with contextlib.redirect_stdout(io.StringIO()):rc=strategy.run(self.mt,self.root,'report',read=self.data)
        self.assertEqual(rc,0);p=self.root/'strategy_execution'/'STRATEGY_EXECUTION_REPORT.json'
        self.assertEqual(json.loads(p.read_text())['attempts'][0]['reconciliation']['status'],'CLOSED_VERIFIED')
    def test_manual_position_at_start_pauses_then_resumes(self):
        manual=NS(symbol='ETHUSD',ticket=900,identifier=900,magic=0)
        self.mt.ps.append(manual); observed=[]
        def advance(_):
            if not observed:
                r=json.loads(self.report_path.read_text()); observed.append(r['status'])
                self.assertEqual(self.mt.ps,[manual]); self.assertFalse(self.mt.sends)
                self.assertEqual(r['external_exposure'],dict(broker_positions=1,broker_pending_orders=0))
                self.mt.ps.clear()
        rc,r=self.run_auto(2,advance)
        self.assertEqual(rc,0); self.assertEqual(observed,['PAUSED_EXTERNAL_EXPOSURE']); self.assertEqual(len(self.mt.sends),1)
        self.assertEqual([e['event'] for e in r['external_exposure_events']],['PAUSED','FLAT_OBSERVED'])
        self.assertIsNone(r['external_exposure']); self.assertEqual(r['open_verified'],1)
    def test_manual_trade_while_idle(self):
        self.stage='FORMING'; manual=NS(symbol='ETHUSD',ticket=900,magic=0); phases=[]
        def advance(_):
            phases.append(json.loads(self.report_path.read_text())['status'])
            if len(phases)==1:self.mt.ps.append(manual);self.stage='READY'
            elif len(phases)==2:
                self.assertFalse(self.mt.sends); self.assertEqual(self.mt.ps,[manual]);self.mt.ps.clear()
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,0);self.assertEqual(phases[1],'PAUSED_EXTERNAL_EXPOSURE');self.assertEqual(len(self.mt.sends),1)
    def test_pending_order_keeps_pause_after_manual_position_closes(self):
        self.mt.ps.append(NS());self.mt.os.append(NS()); phases=[]
        def advance(_):
            phases.append(json.loads(self.report_path.read_text())['status'])
            if len(phases)==1:self.mt.ps.clear()
            elif len(phases)==2:
                self.assertFalse(self.mt.sends);self.mt.os.clear()
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,0);self.assertEqual(phases[:2],['PAUSED_EXTERNAL_EXPOSURE']*2);self.assertEqual(len(self.mt.sends),1)
        self.assertEqual([e['event'] for e in r['external_exposure_events']],['PAUSED','EXPOSURE_CHANGED','FLAT_OBSERVED'])
    def test_manual_pause_does_not_allow_real_account_switch(self):
        self.mt.ps.append(NS())
        def advance(_):self.mt.ps.clear();self.mt.a.trade_mode=2
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,1);self.assertEqual(r['status'],'HALTED');self.assertFalse(self.mt.sends)
    def test_manual_pause_does_not_allow_source_switch(self):
        self.mt.ps.append(NS())
        def advance(_):self.source='changed'
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,1);self.assertEqual(r['status'],'HALTED');self.assertFalse(self.mt.sends)
    def test_manual_pause_does_not_allow_expired_signal(self):
        self.mt.ps.append(NS())
        def advance(_):self.mt.ps.clear();self.stage='EXPIRED'
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,0);self.assertFalse(self.mt.sends)
        self.assertEqual([e['event'] for e in r['external_exposure_events']],['PAUSED','FLAT_OBSERVED'])
    def test_resume_waits_for_fresh_scanner(self):
        self.mt.ps.append(NS()); phases=[]
        def read():
            s=self.data()
            if self.calls==3:raise OSError('temporary outage')
            return s
        def advance(_):
            phases.append(json.loads(self.report_path.read_text())['status'])
            if len(phases)==1:self.mt.ps.clear()
            elif len(phases)==2:self.assertFalse(self.mt.sends)
        rc,r=self.run_auto(3,advance,read=read)
        self.assertEqual(rc,0);self.assertEqual(phases[:2],['PAUSED_EXTERNAL_EXPOSURE','WAIT_SCANNER']);self.assertEqual(len(self.mt.sends),1)
    def test_manual_exposure_before_final_prepare_is_not_sent(self):
        check=self.mt.order_check; phases=[]
        def appear(req):
            r=check(req)
            if len(self.mt.checks)==1:self.mt.ps.append(NS())
            return r
        self.mt.order_check=appear
        def advance(_):
            phases.append(json.loads(self.report_path.read_text())['status'])
            if len(phases)==2:
                self.assertFalse(self.mt.sends);self.mt.ps.clear()
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,0);self.assertEqual(phases[1],'PAUSED_EXTERNAL_EXPOSURE');self.assertEqual(len(self.mt.sends),1)
    def test_manual_exposure_at_latched_final_guard_still_halts(self):
        check=self.mt.order_check
        def appear(req):
            r=check(req)
            if len(self.mt.checks)==2:self.mt.ps.append(NS())
            return r
        self.mt.order_check=appear
        rc,r=self.run_auto(3)
        self.assertEqual(rc,1);self.assertFalse(self.mt.sends);self.assertEqual(r['attempts'][0]['send_state'],'NOT_SENT_FINAL_GUARD_FAILED')
    def test_extra_position_during_owned_trade_still_halts(self):
        def advance(_):self.mt.ps.append(NS(symbol='ETHUSD',identifier=900,ticket=900,magic=0))
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,1);self.assertEqual(r['status'],'HALTED');self.assertEqual(len(self.mt.sends),1)
        self.assertEqual(len(self.mt.ps),2)
    def test_manual_trade_after_verified_own_closure_pauses(self):
        phases=[]
        def advance(_):
            phases.append(json.loads(self.report_path.read_text())['status'])
            if len(phases)==1:
                self.mt.close();self.key='next';self.mt.ps.append(NS(symbol='ETHUSD',identifier=900,ticket=900,magic=0))
            elif len(phases)==2:
                self.assertEqual(len(self.mt.sends),1);self.mt.ps.clear()
        rc,r=self.run_auto(3,advance)
        self.assertEqual(rc,0);self.assertEqual(phases[1],'PAUSED_EXTERNAL_EXPOSURE');self.assertEqual(len(self.mt.sends),2)
        self.assertEqual(r['daily_losses'],1);self.assertEqual(r['closed_verified'],1)
    def test_manual_pause_does_not_extend_session(self):
        self.mt.ps.append(NS());clock=[0]
        def advance(_):clock[0]=auto.SESSION_SECONDS+1
        rc,r=self.run_auto(3,advance,monotonic=lambda:clock[0])
        self.assertEqual(rc,0);self.assertEqual(r['status'],'SESSION_ENDED');self.assertFalse(self.mt.sends)
    def test_no_config_mutation(self):
        p=self.root/'shadow_config.json';before=p.read_bytes();self.run_auto();self.assertEqual(p.read_bytes(),before)

if __name__=='__main__':unittest.main()
