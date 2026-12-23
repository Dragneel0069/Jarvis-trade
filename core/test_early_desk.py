"""Offline one-click tests: real mailbox and local HTTP, fake broker only."""
import copy
import contextlib
import io
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
from unittest.mock import patch
from urllib.request import Request, urlopen
from urllib.error import HTTPError

import aurora
import aurora_auto_demo as auto
import aurora_early_execution as early
import aurora_strategy_execution as strategy
import early_desk as desk
import engine
from aurora_shadow_feed import Blocked, terminal_identity
from test_demo_execution import FakeMT5, EXPECTED, SYMBOL, state
from test_engine import five_fixture, quote, mirror


class EarlyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name); self.folder=self.root/'strategy_execution'; self.folder.mkdir()
        self.mt=FakeMT5(); self.stage='FORMING'; self.d=1; self.model='five'; self.key='stable-bos:1'
        self.anchor=self.mt.tick.time-20; self.extreme=47510.;self.lo=47520.;self.hi=47600.
        self.sl=47500.;self.entry=self.mt.tick.ask;self.tp=self.entry+2*(self.entry-self.sl)
        self.config=dict(demo_login=EXPECTED[0],demo_server=EXPECTED[1],virtual_capital_usd=100,risk_percent=.5,poll_seconds=3,max_positions=1,daily_loss_limit=3,cost_reserve_usd=.05)
        (self.root/'config.json').write_text('{}');(self.root/'shadow_config.json').write_text(json.dumps(self.config))
        self.c=strategy.profile(self.root)[2];self.tid=terminal_identity(self.mt.t);self.mutate=None
        self.session=desk.Desk(self.folder,'1'*24,EXPECTED,'x')
    def candidate(self):
        base=min(self.lo,self.extreme) if self.d==1 else max(self.hi,self.extreme)
        checks=list(desk.PREFIXES[self.model])
        if self.stage!='FORMING': checks.append(early.MISSING[self.model].split(';')[0])
        return dict(model=self.model,name=self.model,key=self.key,d=self.d,direction='Long' if self.d==1 else 'Short',stage=self.stage,checks=checks,reason='',zone=dict(lo=self.lo,hi=self.hi,t=self.anchor-300),signal_t=self.anchor if self.stage!='FORMING' else None,
            entry=self.entry if self.stage!='FORMING' else None,sl=self.sl if self.stage!='FORMING' else None,tp=self.tp if self.stage!='FORMING' else None,
            early=dict(anchor_t=self.anchor,zone_t=self.anchor-300,extreme=self.extreme,stop_base=base,ttl=early.TTL_BY_MODEL[self.model],missing=early.MISSING[self.model],entry=self.entry,sl=self.sl,tp=self.tp,adverse=None,reason=''))
    def data(self):
        s=state(self.mt);s['version']='3.1.9';s['alerts']=[];s['catalog']=[];s['scanner']={}
        row=s['symbols'][SYMBOL];row['quote'].update(bid=self.mt.tick.bid,ask=self.mt.tick.ask,spread=self.mt.tick.ask-self.mt.tick.bid,review_required=False,stop_cap_pct=2,asset_class='crypto',spread_atr_limit=.5)
        row['summary']=dict(models=[self.candidate()],frames={'4H':dict(d=-self.d),'1H':dict(d=self.d),'15m':dict(d=self.d),'5m':dict(d=self.d),'1m':dict(d=self.d)},spread_atr=.2,context={})
        if self.mutate:self.mutate(s)
        return s
    def plan(self,s=None,prior=None,consumed=None):
        return early.prepare(self.mt,s or self.data(),self.c,EXPECTED,self.tid,'x',SYMBOL,self.model,self.key,self.d,'EARLYTEST',123,consumed or set(),prior=prior)
    def publish(self):
        p,_=self.plan(); self.session.publish('WAIT',[(p,'EARLYTEST',123)],accepting=True)
        return desk.public(self.folder,self.data())['offers'][0]
    def test_provisional_buy(self):
        p,r=self.plan(); self.assertEqual(p['entry_kind'],'user-initiated-early');self.assertEqual(p['sl'],self.sl);self.assertLessEqual(p['tp'],self.tp);self.assertEqual(r['type'],0);self.assertEqual(r['volume'],.01);self.assertEqual(r['sl'],p['sl']);self.assertLessEqual(p['estimated_envelope_risk'],10);self.assertFalse(self.mt.sends)
    def test_provisional_sell(self):
        self.d=-1;self.entry=self.mt.tick.bid;self.extreme=47680.;self.sl=47700.;self.tp=self.entry-2*(self.sl-self.entry)
        p,r=self.plan();self.assertEqual(r['type'],1);self.assertGreater(p['sl'],p['entry']);self.assertLess(p['tp'],p['entry'])
    def test_other_supported_partial_models(self):
        for model in ('course4h','flip'):
            self.model=model;self.tp=self.entry+3*(self.entry-self.sl);p,_=self.plan();self.assertEqual(p['model'],model);self.assertGreaterEqual(p['remaining_rr'],2.9)
    def test_missing_exact_checks(self):
        s=self.data();s['symbols'][SYMBOL]['summary']['models'][0]['checks']=['bad']*5
        with self.assertRaises(Blocked):self.plan(s)
    def test_expired_setup(self):
        self.stage='EXPIRED'
        with self.assertRaises(Blocked):self.plan()
    def test_completed_setup_not_early(self):
        self.stage='READY'
        with self.assertRaises(Blocked):self.plan()
    def test_stale_sweep(self):
        self.anchor-=181
        with self.assertRaises(Blocked):self.plan()
    def test_invalid_structural_stop(self):
        self.sl=self.extreme+1
        with self.assertRaises(Blocked):self.plan()
    def test_no_valid_provisional_plan(self):
        s=self.data();s['symbols'][SYMBOL]['summary']['models'][0]['early']['reason']='No valid plan'
        with self.assertRaises(Blocked):self.plan(s)
    def test_stale_feed(self):
        s=self.data();s['symbols'][SYMBOL]['analysis_age']=16
        with self.assertRaises(Blocked):self.plan(s)
    def test_real_account(self):
        self.mt.a.trade_mode=2
        with self.assertRaises(Blocked):self.plan()
    def test_margin_cap(self):
        self.mt.margin=101
        with self.assertRaises(Blocked):self.plan()
    def test_risk_cap(self):
        self.mt.factor=1000
        with self.assertRaises(Blocked):self.plan()
    def test_order_check_reject(self):
        self.mt.check_rc=10016
        with self.assertRaises(Blocked):self.plan()
    def test_new_zone_identity_reject(self):
        p,_=self.plan();self.lo+=.1
        with self.assertRaises(Blocked):self.plan(prior=p)
    def test_price_envelope(self):
        p,_=self.plan();self.mt.tick.ask+=7;self.mt.tick.bid+=7;self.entry=self.mt.tick.ask;self.tp=self.entry+2*(self.entry-self.sl)
        with self.assertRaises(Blocked):self.plan(prior=p)
    def test_preserve_displayed_target_and_stop(self):
        p,_=self.plan();self.mt.tick.ask+=1;self.mt.tick.bid+=1;self.entry=self.mt.tick.ask;self.tp=self.entry+2*(self.entry-self.sl)
        new,r=self.plan(prior=p);self.assertEqual((new['sl'],new['tp']),(p['sl'],p['tp']));self.assertEqual(r['tp'],p['tp'])
    def test_consumed_marker(self):
        p,_=self.plan();consumed=set();strategy.remember_setup(consumed,EXPECTED,p)
        with self.assertRaises(Blocked):self.plan(consumed=consumed)
        self.stage='READY';self.assertFalse(strategy.candidates(self.data(),self.c,consumed));self.assertTrue(strategy.candidates(self.data(),self.c,set()))
    def test_queue_opaque_id_only_and_single_consumption(self):
        o=self.publish();self.assertNotIn('account',o)
        with self.assertRaises(ValueError):desk.queue(self.folder,self.data(),{'offer_id':o['id'],'volume':20})
        r=desk.queue(self.folder,self.data(),{'offer_id':o['id']});self.assertTrue(r['ok']);self.assertFalse(self.mt.sends)
        with self.assertRaises(ValueError):desk.queue(self.folder,self.data(),{'offer_id':o['id']})
        taken=self.session.take();self.assertEqual(taken[0]['id'],o['id']);self.assertEqual(taken[1]['sl'],o['sl']);self.assertIsNone(self.session.take())
    def test_stale_or_unavailable_desk(self):
        o=self.publish();s=desk.read_json(self.folder/desk.STATE_FILE);s['heartbeat']-=20;desk.atomic(self.folder/desk.STATE_FILE,s)
        self.assertFalse(desk.public(self.folder,self.data())['available'])
        with self.assertRaises(ValueError):desk.queue(self.folder,self.data(),{'offer_id':o['id']})
    def test_wrong_source_and_real_hidden(self):
        o=self.publish()
        for field,val in [('source_id','changed'),('account_type','real'),('login',123)]:
            s=self.data();s['connection'][field]=val
            self.assertFalse(desk.public(self.folder,s)['available'])
            with self.assertRaises(ValueError):desk.queue(self.folder,s,{'offer_id':o['id']})
    def test_stage_changed_queue_rejects(self):
        o=self.publish();self.stage='READY'
        self.assertFalse(desk.public(self.folder,self.data())['offers'])
        with self.assertRaises(ValueError):desk.queue(self.folder,self.data(),{'offer_id':o['id']})
    def test_server_origin_and_csrf(self):
        o=self.publish();server=aurora.create_server(aurora.CONFIG,port=0,config_path=self.root/'config.json');server.state_provider=self.data
        thread=threading.Thread(target=server.serve_forever,daemon=True);thread.start();base='http://127.0.0.1:'+str(server.server_port)
        def request(path,payload=None,headers=None):
            r=Request(base+path,data=json.dumps(payload).encode() if payload is not None else None,headers=headers or {})
            try:
                with urlopen(r,timeout=5) as f:return f.status,json.load(f)
            except HTTPError as e:return e.code,json.load(e)
        try:
            with patch.object(aurora,'ROOT',self.root):
                status,s=request('/api/state');self.assertEqual(status,200);self.assertEqual(s['early_desk']['offers'][0]['id'],o['id'])
                hdr={'Origin':base,'X-Aurora-Token':server.csrf_token,'Content-Type':'application/json'}
                self.assertEqual(request('/api/early/execute',{'offer_id':o['id']},{**hdr,'Origin':'https://wrong.invalid'})[0],403)
                self.assertEqual(request('/api/early/execute',{'offer_id':o['id']},{**hdr,'X-Aurora-Token':'wrong'})[0],403)
                self.assertEqual(request('/api/early/execute',{'offer_id':o['id']},{k:v for k,v in hdr.items() if k!='Origin'})[0],403)
                self.assertEqual(request('/api/early/execute',{'offer_id':o['id'],'sl':1},hdr)[0],400)
                self.assertEqual(request('/api/early/execute',{'offer_id':o['id']},hdr)[0],202);self.assertIsNotNone(self.session.take());self.assertFalse(self.mt.sends)
        finally:server.shutdown();server.server_close();thread.join(2)
    def run_auto(self,cycles,callback=lambda _:None):
        with contextlib.redirect_stdout(io.StringIO()):rc=auto.run(self.mt,self.root,read=self.data,sleep=callback,max_cycles=cycles,early_enabled=True)
        r=json.loads((self.folder/'AUTO_DEMO_REPORT.json').read_text());return rc,r
    def click(self):
        x=desk.public(self.folder,self.data());self.assertTrue(x['available'],x);self.assertEqual(len(x['offers']),1,x)
        return desk.queue(self.folder,self.data(),{'offer_id':x['offers'][0]['id']})
    def test_forming_never_sent_without_click(self):
        rc,r=self.run_auto(3);self.assertEqual(rc,0);self.assertFalse(self.mt.sends);self.assertTrue(r['early_desk_enabled'])
    def test_actual_unified_loop_click_receipt_closure_duplicate(self):
        phase=[0]
        def step(_):
            if phase[0]==0:self.click()
            elif phase[0]==1:
                self.assertEqual(len(self.mt.sends),1);self.mt.close();self.stage='READY'
            phase[0]+=1
        rc,r=self.run_auto(4,step);self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['closed_verified'],1);self.assertEqual(r['attempts'][0]['entry_kind'],'user-initiated-early');self.assertEqual(r['daily_losses'],1)
        self.run_auto(2);self.assertEqual(len(self.mt.sends),1)
    def test_click_then_stage_ready_rejected(self):
        # Explicit clicked provisional plan is not silently substituted. The
        # normal auto rule remains free to evaluate the later confirmation.
        phase=[0]
        def step(_):
            if phase[0]==0:self.click();self.stage='READY'
            phase[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends);self.assertEqual(r['early_desk_feedback']['status'],'REJECTED')
    def test_click_then_external_trade_pauses(self):
        phase=[0]
        def step(_):
            if phase[0]==0:self.click();self.mt.ps.append(NS())
            phase[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,0,r);self.assertFalse(self.mt.sends);self.assertEqual(r['early_desk_feedback']['status'],'REJECTED')
    def test_click_then_real_switch_no_send(self):
        phase=[0]
        def step(_):
            if phase[0]==0:self.click();self.mt.a.trade_mode=2
            phase[0]+=1
        rc,r=self.run_auto(2,step);self.assertEqual(rc,1,r);self.assertFalse(self.mt.sends)
    def test_uncertain_send_halts_and_persists(self):
        self.mt.result_mode='none';phase=[0]
        def step(_):
            if phase[0]==0:self.click()
            phase[0]+=1
        rc,r=self.run_auto(3,step);self.assertEqual(rc,1,r);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['unresolved_attempts'],1);self.run_auto(3);self.assertEqual(len(self.mt.sends),1)
    def test_missing_protection_halts(self):
        self.mt.result_mode='unprotected';phase=[0]
        def step(_):
            if phase[0]==0:self.click()
            phase[0]+=1
        rc,r=self.run_auto(3,step);self.assertEqual(rc,1,r);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['unresolved_attempts'],1)

class EarlyEvidenceTests(unittest.TestCase):
    def test_five_adds_only_provisional_values(self):
        b,st=five_fixture();c=engine.five(st,b[:8],quote(100.09),480)
        self.assertEqual(c['stage'],'FORMING');self.assertEqual(len(c['checks']),5);self.assertNotIn('entry',c);self.assertFalse(c['early']['reason']);self.assertLess(c['early']['sl'],99.99)
        confirmed=engine.five(st,b,quote(100.13),540);self.assertEqual(confirmed['stage'],'READY');self.assertNotIn('early',confirmed)
    def test_stale_provisional_does_not_change_forming(self):
        b,st=five_fixture();c=engine.five(st,b[:8],quote(100.09),700);self.assertEqual(c['stage'],'FORMING');self.assertIn('fresh',c['early']['reason'])
    def test_unconfirmed_no_early_plan(self):
        b,st=five_fixture();c=engine.five(st,b[:7],quote(100.09),420);self.assertNotIn('early',c)

if __name__=='__main__':unittest.main(verbosity=2)
