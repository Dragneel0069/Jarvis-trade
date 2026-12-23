"""Offline tests only: fake MT5 object, no network/MT5 imports or broker calls."""
import contextlib
import copy
import io
import json
import tempfile
import time
import unittest
from pathlib import Path
from types import SimpleNamespace as NS
import aurora_demo_execution as e

EXPECTED=(123456789,'Elefin-Demo',0)
SYMBOL='BTCUSD'

class FakeMT5:
    ORDER_TYPE_BUY=0; ORDER_TYPE_SELL=1
    ORDER_FILLING_FOK=0; ORDER_FILLING_IOC=1
    TRADE_ACTION_DEAL=1; ORDER_TIME_GTC=0
    def __init__(self):
        self.a=NS(login=EXPECTED[0],server=EXPECTED[1],trade_mode=0,currency='USD',trade_allowed=True,trade_expert=True,margin_free=1000.)
        self.t=NS(connected=True,path='MT5',data_path='MT5data',trade_allowed=True,tradeapi_disabled=False)
        self.meta=NS(select=True,volume_min=.01,volume_max=10.,volume_step=.01,trade_tick_size=.1,point=.1,trade_mode=4,
                     trade_stops_level=0,trade_freeze_level=0,trade_exemode=2,filling_mode=1,order_mode=49)
        self.tick=NS(bid=47591.5,ask=47604.5,time=1797076247)
        self.ps=[]; self.os=[]; self.deals=[]; self.sends=[]; self.checks=[]
        self.check_rc=0; self.result_mode='fill'; self.factor=1.; self.margin=10.; self.init=True
    def initialize(self,*a,**kw): return self.init
    def shutdown(self): pass
    def account_info(self): return self.a
    def terminal_info(self): return self.t
    def positions_get(self): return tuple(self.ps)
    def orders_get(self): return tuple(self.os)
    def symbol_info(self,s): return self.meta
    def symbol_info_tick(self,s): return self.tick
    def order_calc_profit(self,typ,s,v,entry,exit): return (1 if typ==0 else -1)*(exit-entry)*v*self.factor
    def order_calc_margin(self,*a): return self.margin
    def order_check(self,req): self.checks.append(dict(req)); return NS(retcode=self.check_rc)
    def history_deals_get(self,*a,**kw):
        return tuple(x for x in self.deals if not kw or x.position_id==kw.get('position'))
    def order_send(self,req):
        self.sends.append(dict(req)); price=self.tick.ask if req['type']==0 else self.tick.bid
        if self.result_mode=='raise': raise RuntimeError('timeout')
        if self.result_mode=='none': return None
        if self.result_mode=='reject': return NS(retcode=10006,order=0,deal=0)
        v=req['volume'] if self.result_mode!='partial' else req['volume']/2
        self.ps.append(NS(ticket=501,identifier=501,type=req['type'],volume=v,price_open=price,
                          sl=req['sl'] if self.result_mode!='unprotected' else 0.,tp=req['tp'],price_current=price,
                          magic=req['magic'],symbol=req['symbol']))
        self.deals.append(NS(ticket=601,order=501,position_id=501,time=self.tick.time,time_msc=self.tick.time*1000,
                             entry=0,type=req['type'],volume=v,price=price,profit=0.,commission=-.01,swap=0.,fee=0.,reason=3,
                             magic=req['magic'],symbol=req['symbol']))
        return NS(retcode=10010 if self.result_mode=='partial' else 10009,order=501,deal=601,volume=v,price=price)
    def close(self):
        p=self.ps.pop(); self.deals.append(NS(ticket=602,order=502,position_id=p.identifier,time=self.tick.time+10,
                        time_msc=(self.tick.time+10)*1000,entry=1,type=1-p.type,volume=p.volume,price=p.price_open-1.,
                        profit=-.01,commission=-.01,swap=0.,fee=0.,reason=0,magic=0,symbol=p.symbol))


def state(m):
    return {'version':'3.1.8','worker_age':0,'server_time':time.time(),
            'connection':{'verified':True,'connected':True,'login':EXPECTED[0],'server':EXPECTED[1],
                          'account_type':'demo','source_id':'x','terminal_path':'MT5'},
            'symbols':{SYMBOL:{'live':True,'feed_state':'LIVE','quote_age_observed':1.,'analysis_age':1.,'quote':{'raw_time':m.tick.time}}}}


class DemoTests(unittest.TestCase):
    def setUp(self):
        self.m=FakeMT5(); self.temp=tempfile.TemporaryDirectory(); self.addCleanup(self.temp.cleanup)
        self.root=Path(self.temp.name)
        (self.root/'shadow_config.json').write_text(json.dumps({'demo_login':EXPECTED[0],'demo_server':EXPECTED[1]}))
        (self.root/'config.json').write_text('{}')
    def plan(self,s=None,d=1,prior=None): return e.prepare(self.m,s or state(self.m),EXPECTED,SYMBOL,d,'tag',123,prior=prior)
    def run_tool(self, answers=(SYMBOL,'BUY','SEND DEMO BTCUSD BUY'),mode='send',read=None):
        it=iter(answers)
        with contextlib.redirect_stdout(io.StringIO()):
            rc=e.run(self.m,self.root,mode,read=read or (lambda:state(self.m)),ask=lambda _:next(it))
        return rc,json.loads((self.root/'demo_execution'/'DEMO_EXECUTION_REPORT.json').read_text())
    def assert_block(self,s=None):
        with self.assertRaises(e.Blocked): self.plan(s)
        self.assertFalse(self.m.sends)
    def test_min_lot_and_protection(self):
        p,r,*_=self.plan(); self.assertEqual(p['volume'],.01); self.assertGreater(p['reference'],p['sl']); self.assertGreater(p['tp'],p['reference']); self.assertLessEqual(p['estimated_envelope_risk'],10)
        self.assertNotIn('price',r); self.assertEqual(r['type_filling'],0); self.assertEqual(r['sl'],p['sl']); self.assertEqual(r['tp'],p['tp'])
    def test_sell_levels(self):
        p,r,*_=self.plan(d=-1); self.assertGreater(p['sl'],p['entry']); self.assertLess(p['tp'],p['entry']); self.assertEqual(r['type'],1)
    def test_instant_price(self):
        self.m.meta.trade_exemode=1; p,r,*_=self.plan(); self.assertEqual(r['price'],p['entry'])
    def test_ioc(self):
        self.m.meta.filling_mode=2; self.assertEqual(self.plan()[1]['type_filling'],1)
    def test_no_supported_fill(self): self.m.meta.filling_mode=0; self.assert_block()
    def test_sl_tp_unsupported(self): self.m.meta.order_mode=1; self.assert_block()
    def test_wrong_account(self): self.m.a.login+=1; self.assert_block()
    def test_real_account(self): self.m.a.trade_mode=2; self.assert_block()
    def test_wrong_server(self): self.m.a.server='Other-Demo'; self.assert_block()
    def test_terminal_mismatch(self): self.m.t.path='other'; self.assert_block()
    def test_algo_off(self): self.m.t.trade_allowed=False; self.assert_block()
    def test_external_python_off(self): self.m.t.tradeapi_disabled=True; self.assert_block()
    def test_account_trade_off(self): self.m.a.trade_expert=False; self.assert_block()
    def test_existing_position(self): self.m.ps.append(NS()); self.assert_block()
    def test_existing_order(self): self.m.os.append(NS()); self.assert_block()
    def test_stale(self): s=state(self.m); s['symbols'][SYMBOL]['quote_age_observed']=16; self.assert_block(s)
    def test_quote_mismatch(self): s=state(self.m); s['symbols'][SYMBOL]['quote']['raw_time']-=16; self.assert_block(s)
    def test_order_check_reject(self): self.m.check_rc=10016; self.assert_block()
    def test_risk_over_cap(self): self.m.factor=100; self.assert_block()
    def test_margin_over_cap(self): self.m.margin=101; self.assert_block()
    def test_minlot_step(self): self.m.meta.volume_step=.03; self.assert_block()
    def test_quote_drift(self):
        p,*_=self.plan(); self.m.tick.ask+=10; self.m.tick.bid+=10
        with self.assertRaises(e.Blocked): self.plan(prior=p)
    def test_quote_recheck_preserves_levels(self):
        p,*_=self.plan(); self.m.tick.ask+=.1; self.m.tick.bid+=.1
        latest,r,*_=self.plan(prior=p); self.assertEqual(latest['sl'],p['sl']); self.assertEqual(latest['tp'],p['tp']); self.assertAlmostEqual(latest['entry'],p['entry']+.1)
    def test_cancel_no_order(self):
        rc,r=self.run_tool((SYMBOL,'BUY','NO')); self.assertEqual(rc,0); self.assertFalse(self.m.sends); self.assertFalse((self.root/'demo_execution'/'DEMO_ATTEMPT.json').exists())
    def test_actual_lifecycle_fake(self):
        rc,r=self.run_tool(); self.assertEqual(rc,0); self.assertEqual(len(self.m.sends),1); self.assertEqual(len(self.m.checks),2)
        self.assertEqual(r['reconciliation']['status'],'OPEN_PROTECTED'); self.assertTrue(r['reconciliation']['positions'][0]['sl_tp_verified'])
        self.assertNotIn(str(EXPECTED[0]),json.dumps(r)); self.m.close(); self.m.t.trade_allowed=False
        rc,r=self.run_tool(mode='report'); self.assertEqual(rc,0); self.assertEqual(r['reconciliation']['status'],'CLOSED_VERIFIED'); self.assertAlmostEqual(r['reconciliation']['recorded_net_pnl_usd'],-.03); self.assertEqual(len(self.m.sends),1)
        rc,r=self.run_tool(); self.assertEqual(rc,1); self.assertEqual(len(self.m.sends),1)
    def test_timeout_no_retry(self):
        self.m.result_mode='none'; rc,r=self.run_tool(); self.assertEqual(r['send_state'],'UNKNOWN_NO_RESPONSE'); self.assertEqual(r['reconciliation']['status'],'UNCONFIRMED_NO_MATCHING_FILL'); self.run_tool(); self.assertEqual(len(self.m.sends),1)
    def test_exception_no_retry(self):
        self.m.result_mode='raise'; rc,r=self.run_tool(); self.assertEqual(r['send_state'],'UNKNOWN_SEND_EXCEPTION'); self.assertEqual(len(self.m.sends),1)
    def test_rejection_no_retry(self):
        self.m.result_mode='reject'; rc,r=self.run_tool(); self.assertEqual(r['reconciliation']['status'],'BROKER_REPORTED_NON_SUCCESS_NO_MATCHING_FILL'); self.run_tool(); self.assertEqual(len(self.m.sends),1)
    def test_unprotected_flag(self): self.m.result_mode='unprotected'; self.assertEqual(self.run_tool()[1]['reconciliation']['status'],'OPEN_PROTECTION_OR_RISK_UNVERIFIED')
    def test_partial_fill(self):
        self.m.result_mode='partial'; r=self.run_tool()[1]; self.assertEqual(r['broker_result']['retcode'],10010); self.assertEqual(r['reconciliation']['status'],'OPEN_PROTECTED'); self.assertLess(r['reconciliation']['positions'][0]['volume'],r['ticket']['volume']); self.assertEqual(len(self.m.sends),1)
    def test_shadow_position_block(self):
        folder=self.root/'shadow_research_test'; folder.mkdir(); (folder/'SHADOW_LEDGER.json').write_text('{"position":{"symbol":"BTCUSD"}}'); rc,r=self.run_tool(); self.assertEqual(rc,1); self.assertFalse(self.m.sends)
    def test_source_changed_at_confirm(self):
        n=0
        def read():
            nonlocal n
            n+=1; s=state(self.m)
            if n>=3: s['connection']['source_id']='new'
            return s
        rc,r=self.run_tool(read=read); self.assertEqual(rc,1); self.assertFalse(self.m.sends); self.assertFalse((self.root/'demo_execution'/'DEMO_ATTEMPT.json').exists())
    def test_switch_after_check(self):
        check=self.m.order_check
        def changed(req):
            r=check(req)
            if len(self.m.checks)==2: self.m.a.trade_mode=2
            return r
        self.m.order_check=changed; rc,r=self.run_tool(); self.assertFalse(self.m.sends); self.assertEqual(r['send_state'],'NOT_SENT_FINAL_GUARD_FAILED')
    def test_preexisting_receipt_latch(self):
        f=self.root/'receipt'; e.latch(f,{'a':1})
        with self.assertRaises(FileExistsError): e.latch(f,{'a':2})
        self.assertEqual(json.loads(f.read_text()),{'a':1})

if __name__=='__main__': unittest.main()
