import contextlib, io, json, tempfile, time, unittest
from pathlib import Path
from types import SimpleNamespace as NS
from test_demo_execution import FakeMT5, state, EXPECTED, SYMBOL
import aurora_strategy_execution as e
import aurora_shadow as sh

class StrategyTests(unittest.TestCase):
    def setUp(self):
        self.mt=FakeMT5(); self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup); self.root=Path(self.temp.name)
        c=dict(demo_login=EXPECTED[0],demo_server=EXPECTED[1],virtual_capital_usd=100,risk_percent=.5,poll_seconds=3,max_positions=1,daily_loss_limit=3,cost_reserve_usd=.05)
        (self.root/'shadow_config.json').write_text(json.dumps(c)); (self.root/'config.json').write_text('{}')
        self.c=e.profile(self.root)[2]; self.key='strategy1'; self.d=1; self.stage='READY'; self.reason=''; self.checks=6; self.model='five'; self.offset=10; self.source='x'; self.adaptation=False; self.sl=47504.5; self.tp=47804.5; self.stale=False; self.ref=47604.5
    def data(self):
        s=state(self.mt); s['connection']['source_id']=self.source; r=s['symbols'][SYMBOL]; r['quote'].update(bid=self.mt.tick.bid,ask=self.mt.tick.ask,spread=self.mt.tick.ask-self.mt.tick.bid,review_required=self.adaptation,stop_cap_pct=2,asset_class='crypto',spread_atr_limit=.5)
        if self.stale:r['analysis_age']=16
        m=dict(model=self.model,name='Personal five-star',stage=self.stage,reason=self.reason,d=self.d,key=self.key,signal_t=self.mt.tick.time-self.offset,checks=['check']*self.checks,entry=self.ref,sl=self.sl,tp=self.tp)
        r['summary']=dict(models=[m],frames={'4H':dict(d=-self.d,phase='Push / near extreme'),'1H':dict(d=self.d),'15m':dict(d=self.d)},spread_atr=.2,context={})
        return s
    def plan(self,prior=None):
        s=self.data(); m=s['symbols'][SYMBOL]['summary']['models'][0]; k=e.candidate_key(self.c,SYMBOL,m)
        return e.prepare(self.mt,s,self.c,EXPECTED,('MT5','MT5data'),'x',SYMBOL,k,'tag',123,prior=prior)
    def execute(self,answer=True,mode='send',reader=None,mutate=None):
        def ask(prompt):
            if 'Choose' in prompt:return '1'
            if mutate:mutate()
            return prompt.split('Type exactly ',1)[1].split(' within ',1)[0] if answer else 'NO'
        def sleep(seconds):
            if seconds==3:raise KeyboardInterrupt()
        with contextlib.redirect_stdout(io.StringIO()): rc=e.run(self.mt,self.root,mode,read=reader or self.data,ask=ask,sleep=sleep)
        return rc,json.loads((self.root/'strategy_execution'/'STRATEGY_EXECUTION_REPORT.json').read_text())
    def block(self):
        with self.assertRaises(e.Blocked):self.plan()
        self.assertFalse(self.mt.sends)
    def test_strategy_prices_not_synthetic(self):
        p,r=self.plan(); self.assertEqual((p['sl'],p['tp']),(self.sl,self.tp)); self.assertEqual(r['volume'],.01);self.assertLessEqual(p['estimated_envelope_risk'],10);self.assertEqual(r['sl'],self.sl)
    def test_countertrend_allowed(self):self.stage='REVIEW';self.reason=sh.COUNTERTREND_REVIEW;self.assertEqual(self.plan()[0]['context_type'],'4H pullback trade')
    def test_spread_only_review_allowed(self):self.stage='REVIEW';self.reason=sh.SPREAD_REVIEW;self.plan()
    def test_other_review_blocked(self):self.stage='REVIEW';self.reason='manual';self.block()
    def test_expired(self):self.stage='EXPIRED';self.block()
    def test_incomplete(self):self.checks=5;self.block()
    def test_flip_blocked(self):self.model='flip';self.block()
    def test_old_signal(self):self.offset=181;self.block()
    def test_stale(self):self.stale=True;self.block()
    def test_adaptation(self):self.adaptation=True;self.block()
    def test_real_account(self):self.mt.a.trade_mode=2;self.block()
    def test_wrong_login(self):self.mt.a.login+=1;self.block()
    def test_algo_off(self):self.mt.t.trade_allowed=False;self.block()
    def test_existing_position(self):self.mt.ps.append(NS());self.block()
    def test_excessive_risk(self):self.mt.factor=100;self.block()
    def test_excessive_spread(self):self.mt.tick.bid-=50;self.block()
    def test_order_check(self):self.mt.check_rc=10016;self.block()
    def test_changed_sl_rejected(self):
        p,_=self.plan();self.sl-=1
        with self.assertRaises(e.Blocked):self.plan(p)
    def test_short(self):self.d=-1;self.ref=self.mt.tick.bid;self.sl=self.ref+100;self.tp=self.ref-200;p,r=self.plan();self.assertEqual(r['type'],1);self.assertEqual(p['sl'],self.sl)
    def test_volume(self):self.model='volume';self.checks=5;self.assertEqual(self.plan()[0]['model'],'volume')
    def test_cancel(self):self.assertEqual(self.execute(False)[0],0);self.assertFalse(self.mt.sends)
    def test_full_lifecycle(self):
        rc,r=self.execute();self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['attempts'][0]['reconciliation']['status'],'OPEN_PROTECTED');self.assertTrue(r['attempts'][0]['reconciliation']['open_protection_evidence']);self.mt.close();self.mt.t.trade_allowed=False
        rc,r=self.execute(mode='report');self.assertEqual(rc,0);self.assertEqual(r['attempts'][0]['reconciliation']['status'],'CLOSED_VERIFIED');self.assertTrue(r['attempts'][0]['reconciliation']['open_protection_evidence']);self.assertAlmostEqual(r['attempts'][0]['reconciliation']['recorded_net_pnl_usd'],-.03)
    def test_duplicate_after_close(self):self.execute();self.mt.close();self.execute();self.assertEqual(len(self.mt.sends),1)
    def test_new_signal_after_close(self):self.execute();self.mt.close();self.key='next';self.execute();self.assertEqual(len(self.mt.sends),2)
    def test_unresolved_no_new_send(self):self.mt.result_mode='none';self.execute();self.key='next';self.execute();self.assertEqual(len(self.mt.sends),1)
    def test_account_switch_on_confirm(self):self.execute(mutate=lambda:setattr(self.mt.a,'trade_mode',2));self.assertFalse(self.mt.sends)
    def test_source_switch_on_confirm(self):self.execute(mutate=lambda:setattr(self,'source','new'));self.assertFalse(self.mt.sends)
    def test_expire_on_confirm(self):self.execute(mutate=lambda:setattr(self,'stage','EXPIRED'));self.assertFalse(self.mt.sends)
    def test_unprotected_visible(self):self.mt.result_mode='unprotected';rc,r=self.execute();self.assertEqual(r['attempts'][0]['reconciliation']['status'],'OPEN_PROTECTION_OR_RISK_UNVERIFIED')
    def test_wait_no_order(self):self.stage='FORMING';self.execute();self.assertFalse(self.mt.sends)
    def test_history_order_protection(self):
        self.mt.history_orders_get=lambda **kw:(NS(ticket=kw['ticket'],symbol=SYMBOL,sl=self.sl,tp=self.tp),)
        rc,r=self.execute();self.assertTrue(r['attempts'][0]['reconciliation']['entry_order_protection']['matches_requested'])
    def test_real_account_report_blocked(self):self.mt.a.trade_mode=2;self.assertEqual(self.execute(mode='report')[0],1);self.assertFalse(self.mt.sends)
    def test_shadow_open_blocks(self):
        d=self.root/'shadow_research_test';d.mkdir();(d/'SHADOW_LEDGER.json').write_text('{"position":{"symbol":"BTCUSD"}}');self.execute();self.assertFalse(self.mt.sends)
    def test_daily_losses(self):
        for i in range(3):
            self.key=str(i);self.mt.order_send=self.unique_send(i);self.execute();self.mt.close()
        self.key='fourth';self.execute();self.assertEqual(len(self.mt.sends),3)
    def unique_send(self,i):
        def send(req):
            res=FakeMT5.order_send(self.mt,req);self.mt.ps[-1].ticket=self.mt.ps[-1].identifier=501+i*10;self.mt.deals[-1].order=self.mt.deals[-1].position_id=501+i*10;self.mt.deals[-1].ticket=601+i*10;res.order=501+i*10;res.deal=601+i*10;return res
        return send
if __name__=='__main__':unittest.main()
