import copy
import time
import unittest
from types import SimpleNamespace as NS
from aurora_execution_check import collect, tick_round

class MockMT5:
    ORDER_TYPE_BUY=0
    ORDER_TYPE_SELL=1
    def __init__(self):
        self.account=NS(login=1234,server='Test-Demo',trade_mode=0,currency='USD',trade_allowed=True,trade_expert=True)
        self.terminal=NS(connected=True,path='terminal',data_path='data',trade_allowed=False,tradeapi_disabled=True)
        self.calls=[]
        self.meta=NS(point=.01,trade_tick_size=.01,volume_min=.01,volume_max=10.,volume_step=.01,trade_stops_level=20,trade_freeze_level=0,trade_mode=4)
    def initialize(self,*args,**kwargs): self.calls.append('initialize');return True
    def shutdown(self): self.calls.append('shutdown')
    def account_info(self):return self.account
    def terminal_info(self):return self.terminal
    def positions_total(self):return 0
    def orders_total(self):return 0
    def symbol_info(self,s):return self.meta
    def symbol_info_tick(self,s):return NS(bid=2500.,ask=2500.15)
    def order_calc_profit(self,typ,s,v,e,sl):self.calls.append('profit');return (sl-e)*(1 if typ==0 else -1)*v*100
    def order_calc_margin(self,typ,s,v,e):self.calls.append('margin');return v*e*100/100
    def order_send(self,*args): raise AssertionError('Never permitted')
    def order_check(self,*args): raise AssertionError('Never permitted')
    def login(self,*args): raise AssertionError('Never permitted')

def state():
    return dict(connection=dict(verified=True,connected=True,account_type='demo',login=1234,server='Test-Demo',source_id='test'),worker_age=1,server_time=time.time(),symbols={'XAUUSD':dict(live=True,feed_state='LIVE',profile=dict(asset_class='gold'))})

class Tests(unittest.TestCase):
    def test_probe_disabled_trading(self):
        m=MockMT5(); lines,code=collect(m,state(),{},state)
        self.assertEqual(code,0);self.assertIn('External Python trading allowed: NO',lines)
        self.assertEqual(m.calls,['initialize','profit','margin','profit','margin','shutdown'])
    def test_real_scanner(self):
        m=MockMT5();s=state();s['connection']['account_type']='real'
        self.assertEqual(collect(m,s,{})[1],1);self.assertEqual(m.calls,[])
    def test_wrong_account(self):
        m=MockMT5();m.account.login=4321
        self.assertEqual(collect(m,state(),{})[1],1);self.assertEqual(m.calls,['initialize','shutdown'])
    def test_same_id_wrong_mode(self):
        m=MockMT5();m.account.trade_mode=2
        self.assertEqual(collect(m,state(),{})[1],1);self.assertNotIn('profit',m.calls)
    def test_stale_worker(self):
        m=MockMT5();s=state();s['worker_age']=90
        self.assertEqual(collect(m,s,{})[1],1);self.assertEqual(m.calls,[])
    def test_stale_symbol(self):
        m=MockMT5();s=state();s['symbols']['XAUUSD']['live']=False
        self.assertEqual(collect(m,s,{})[1],2);self.assertNotIn('profit',m.calls)
    def test_invalid_contract(self):
        m=MockMT5();m.meta.volume_step=0
        self.assertEqual(collect(m,state(),{})[1],2);self.assertNotIn('profit',m.calls)
    def test_source_change(self):
        m=MockMT5();s=state();q=copy.deepcopy(s);q['connection']['source_id']='different'
        lines,code=collect(m,s,{},lambda:q)
        self.assertEqual(code,1);self.assertFalse(any('min-lot price loss=' in l for l in lines))
    def test_tick_round(self):
        self.assertEqual(tick_round(1.003,.005,False),1.0);self.assertEqual(tick_round(1.003,.005,True),1.005)
    def test_restricted_direction(self):
        m=MockMT5();m.meta.trade_mode=1
        lines,code=collect(m,state(),{});self.assertEqual(code,0);self.assertEqual(m.calls.count('profit'),1)

if __name__=='__main__': unittest.main()
