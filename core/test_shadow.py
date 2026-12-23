import time, unittest, tempfile, json
from pathlib import Path
from types import SimpleNamespace as NS
from aurora_shadow import *
C={'demo_login':42424242,'demo_server':'Elefin-Demo','virtual_capital_usd':100,'risk_percent':.5,'max_positions':1,'daily_loss_limit':3,'cost_reserve_usd':.05,'poll_seconds':3}
class MT:
    ORDER_TYPE_BUY=0; ORDER_TYPE_SELL=1
    def __init__(self):
        self.login=C['demo_login']; self.mode=0; self.bid=1.1000; self.ask=1.10002; self.raw=10000; self.positions=0; self.orders=0; self.mult=100000; self.stops=1; self.free=1000
    def account_info(self): return NS(login=self.login,server='Elefin-Demo',trade_mode=self.mode,currency='USD',margin_free=self.free)
    def terminal_info(self): return NS(connected=True,path='mock',data_path='mock-data')
    def positions_total(self): return self.positions
    def orders_total(self): return self.orders
    def symbol_info_tick(self,s): return NS(bid=self.bid,ask=self.ask,time=self.raw)
    def symbol_info(self,s): return NS(trade_mode=4,volume_step=.01,trade_tick_size=.00001,point=.00001,volume_min=.01,volume_max=20,trade_stops_level=self.stops)
    def order_calc_profit(self,d,s,v,e,x): return round((1 if d==0 else -1)*(x-e)*self.mult*v,4)
    def order_calc_margin(self,d,s,v,e): return 1000*v
    def __getattr__(self,k): raise AssertionError('Unexpected MT5 API: '+k)
def fixture(mt,now,d=1,model='five'):
    entry=mt.ask if d==1 else mt.bid
    m=dict(model=model,name=model,stage='READY',d=d,key='9990:'+str(d),signal_t=mt.raw-10,checks=['check']*MODELS[model],entry=entry,sl=round(entry-d*.00030,5),tp=round(entry+d*.00060,5))
    r=dict(live=True,feed_state='LIVE',quote_age_observed=0,analysis_age=0,quote=dict(raw_time=mt.raw,bid=mt.bid,ask=mt.ask,spread=mt.ask-mt.bid,spread_atr_limit=.4,stop_cap_pct=.3,review_required=False),summary=dict(models=[m],frames={tf:dict(d=d,phase='Push / near extreme') for tf in ('4H','1H','15m')},spread_atr=.1,context=dict(candidates={model:dict(severity='info',warnings=[])})))
    s=dict(version='3.1.8',worker_age=0,server_time=now,connection=dict(verified=True,connected=True,account_type='demo',login=mt.login,server='Elefin-Demo',source_id='abc',terminal_path='mock'),symbols={'EURUSD':r})
    return s,r,m
class Tests(unittest.TestCase):
    def setUp(self):
        self.mt=MT();self.now=time.time(); self.s,self.r,self.m=fixture(self.mt,self.now);self.l=new_ledger(C)
    def step(self):
        self.l,rows=poll(self.mt,C,self.l,self.s,lambda:self.s,self.now); return rows
    def blocked(self,text): self.assertIn(text,self.step()[0]['reason']); self.assertIsNone(self.l['position'])
    def change(self,bid,ask):
        self.mt.bid=bid;self.mt.ask=ask;self.mt.raw+=3;self.now+=3;self.s['server_time']=self.now;self.r['quote']['raw_time']=self.mt.raw
    def test_long(self):
        row=self.step()[0];self.assertEqual(row['status'],'SHADOW OPEN');self.assertEqual(row['volume'],.01);self.assertAlmostEqual(row['planned_risk'],.35)
    def test_short(self):
        self.s,self.r,self.m=fixture(self.mt,self.now,-1);self.assertEqual(self.step()[0]['status'],'SHADOW OPEN');self.assertEqual(self.l['position']['d'],-1)
    def test_volume(self):
        self.s,self.r,self.m=fixture(self.mt,self.now,model='volume');self.assertEqual(self.step()[0]['status'],'SHADOW OPEN')
    def test_minimum_lot(self): self.mt.mult=200000;self.blocked('exceeds')
    def test_cost_reserve(self): self.mt.mult=160000;self.blocked('including reserve')
    def test_margin(self): self.mt.free=9;self.blocked('margin exceeds')
    def test_lot_steps(self):
        self.mt.mult=25000;self.assertEqual(self.step()[0]['volume'],.06)
    def test_stop_distance(self): self.mt.stops=50;self.blocked('SL/TP not valid')
    def test_conflict(self): self.r['summary']['frames']['1H']['d']=-1;self.assertEqual(self.step()[0]['status'],'SHADOW OPEN')
    def test_pullback(self): self.r['summary']['frames']['4H']['phase']='Pullback';self.assertEqual(self.step()[0]['context_type'],'Trend-aligned / pullback caution')
    def test_context(self): self.r['summary']['context']['candidates']['five']['warnings']=['test'];self.assertEqual(self.step()[0]['context_warnings'],['test']);self.assertIsNotNone(self.l['position'])
    def test_spread(self): self.r['summary']['spread_atr']=.6;self.blocked('Spread limit')
    def test_drift(self): self.mt.bid+=.0001;self.mt.ask+=.0001;self.blocked('reward/risk below')
    def test_age(self): self.m['signal_t']-=180;self.blocked('no longer fresh')
    def test_feed(self): self.r['analysis_age']=16;self.blocked('stale')
    def test_quote(self): self.mt.raw+=16;self.blocked('not synchronized')
    def test_account(self):
        self.mt.login=123;self.assertRaises(Blocked,self.step)
    def test_real(self): self.mt.mode=2;self.assertRaises(Blocked,self.step)
    def test_review(self): self.m['stage']='REVIEW';self.assertEqual(self.step(),[])
    def test_daily_limit(self): self.l['closed']=[dict(day=day(self.now),net_pnl=-.2)]*3;self.blocked('Daily virtual loss')
    def test_real_positions(self): self.mt.positions=1;self.blocked('Existing broker')
    def test_real_orders(self): self.mt.orders=1;self.blocked('Existing broker')
    def test_one_position(self):
        self.s['symbols']['GBPUSD']=self.r;rs=self.step();self.assertEqual(rs[0]['status'],'SHADOW OPEN');self.assertIn('One-position limit',rs[1]['reason'])
    def test_stop_and_duplicate(self):
        self.step();self.change(self.m['sl']-.00001,self.m['sl']+.00001);self.step();self.assertEqual(self.l['closed'][0]['outcome'],'SL');self.assertEqual(daily_losses(self.l,self.now),1);self.change(1.1,1.10002);self.blocked('already recorded')
    def test_target(self):
        self.step();self.change(self.m['tp']+.00001,self.m['tp']+.00003);self.step();self.assertEqual(self.l['closed'][0]['outcome'],'TP');self.assertGreater(self.l['closed'][0]['net_pnl'],0)
    def test_gap(self):
        self.step();self.l['last_poll']=self.now-31;self.step();self.assertIn('gap',self.l['halt'])
    def test_restart(self):
        self.step()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'ledger';p.write_text(json.dumps(self.l));self.assertIn('Restart',load_ledger(p,C)['halt'])
    def test_source_change(self):
        self.step();self.s['connection']['source_id']='def';self.step();self.assertIn('Data source changed',self.l['halt'])
    def test_source_midpoll(self):
        latest=json.loads(json.dumps(self.s));latest['connection']['source_id']='other'
        self.assertRaises(Blocked,poll,self.mt,C,self.l,self.s,lambda:latest,self.now);self.assertIsNone(self.l['position'])
    def test_history(self):
        self.mt.mult=200000;self.step();self.step();self.assertEqual(len(self.l['events']),1);self.mt.mult=100000;self.step();self.assertEqual(len(self.l['events']),2)
    def test_ist_day(self):
        a=datetime(2026,12,11,18,29,tzinfo=timezone.utc).timestamp(); self.assertNotEqual(day(a),day(a+60))
    def test_render(self):
        rows=self.step()
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/'page.html';render(p,C,self.l,rows,'test',self.now);self.assertIn('SIMULATION ONLY',p.read_text())
if __name__=='__main__': unittest.main(verbosity=2)
