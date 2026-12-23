import unittest, json, math, random
from engine import *
from aurora import pack_rates, send_alerts, snapshot, publish


def candle(t,o,h,l,c,v=100,seconds=60):return dict(t=t,end=t+seconds,o=o,h=h,l=l,c=c,v=v)
def mirror(b,mid=100):return dict(b,o=2*mid-b['o'],c=2*mid-b['c'],h=2*mid-b['l'],l=2*mid-b['h'])
def quote(p=100,spread=.01):return dict(bid=p,ask=p+spread,spread=spread,crypto=False)

def five_fixture():
    # Stable low reference; BOS known at t=360, touch, sweep, then separate green close.
    b=[candle(i*60,100.3,100.35,100.18,100.25) for i in range(6)]
    b += [candle(360,100.23,100.26,100.04,100.08),candle(420,100.08,100.12,99.99,100.09),candle(480,100.09,100.17,100.07,100.13)]
    e={'t':360,'d':1,'shift':240,'zone':{'lo':100,'hi':100.12,'d':1,'t':180,'i':3,'sweep':None}}
    return b,{'bos':e,'last':e}

class EngineTest(unittest.TestCase):
    def test_five_sequence(self):
        b,st=five_fixture();q=quote(100.13)
        self.assertEqual(five(st,b[:6],q,360)['stage'],'WATCH')
        self.assertEqual(five(st,b[:7],q,420)['stage'],'FORMING')
        self.assertEqual(five(st,b[:8],q,480)['stage'],'FORMING')
        c=five(st,b,q,540);self.assertEqual(c['stage'],'READY',c);self.assertEqual(len(c['checks']),6);self.assertLess(c['sl'],99.99);self.assertAlmostEqual((c['tp']-c['entry'])/(c['entry']-c['sl']),2)
    def test_mirror(self):
        b,st=five_fixture();e=st['bos']; e['d']=-1;e['zone']={'lo':99.88,'hi':100,'d':-1,'t':180,'i':3,'sweep':None};b=[mirror(x) for x in b]
        c=five(st,b,quote(99.87),540);self.assertEqual(c['stage'],'READY',c);self.assertGreater(c['sl'],100.01);self.assertLess(c['tp'],c['entry'])
    def test_no_choch(self):
        b,st=five_fixture();st['bos']['shift']=None;self.assertEqual(five(st,b,quote(),540)['stage'],'WAIT')
    def test_no_retest_on_bos_bar(self):
        b,st=five_fixture();self.assertEqual(five(st,b[:6],quote(),360)['checks'],['5m CHoCH confirmed','Separate 5m BOS confirmed','BOS impulse-extreme candle mapped'])
    def test_invalidation(self):
        b,st=five_fixture();b[-1]=candle(480,100.09,100.12,99.8,99.9);self.assertEqual(five(st,b,quote(),540)['stage'],'INVALIDATED')
    def test_no_chase(self):
        b,st=five_fixture();self.assertEqual(five(st,b,quote(100.8),540)['stage'],'EXPIRED')
    def test_old_signal(self):
        b,st=five_fixture();self.assertEqual(five(st,b,quote(100.13),900)['stage'],'EXPIRED')
    def test_stop_after_confirmation(self):
        b,st=five_fixture();b.append(candle(540,100.13,100.18,99.85,100.05));self.assertEqual(five(st,b,quote(100.13),600)['stage'],'INVALIDATED')
    def test_no_future_pivot(self):
        b=[candle(i*60,100,100+(5 if i==3 else 1),99,100) for i in range(8)];self.assertFalse(pivot_at(b,4));self.assertEqual(pivot_at(b,5)[0]['i'],3)
    def test_structure_prefix_stability(self):
        random.seed(9);b=[];p=100
        for i in range(450):
            o=p;p+=random.uniform(-.9,.9)+.02;b.append(candle(i*60,o,max(o,p)+.13,min(o,p)-.17,p))
        full=structure(b)['events']; self.assertGreater(len(full),4)
        for n in range(100,len(b),25):
            prefix=structure(b[:n])['events']; self.assertEqual(prefix,[x for x in full if x['i']<n]);
        for e in full:
            self.assertLess(e['zone']['i'],e['i']);self.assertLess(e['level_t'],e['t']);
            if e['type']=='BOS' and e['shift'] is not None:self.assertLess(e['shift'],e['t'])
    def test_volume_baseline(self):
        b=[candle(i*300,100,100.06,99.94,100,100,300) for i in range(25)]
        b.append(candle(7500,100,100.1,99.99,100.09,180,300));e={'t':7800,'d':1,'i':25,'level':100.05,'zone':{'lo':99.9,'hi':100.02,'t':7200},'shift':None};st={'bos':e,'last':e}
        c=volume(st,b,quote(100.09),7800);self.assertEqual(c['stage'],'READY',c);self.assertIn('1.80x',c['checks'][1]);b[-1]['v']=100;self.assertEqual(volume(st,b,quote(100.09),7800)['stage'],'WAIT')
    def test_rates_exclude_current(self):
        raw=[dict(time=7200+i*60,open=100,high=101,low=99,close=100,tick_volume=12) for i in range(101)];r=pack_rates(raw,60);self.assertEqual(len(r),100);self.assertEqual(r[-1]['end'],raw[-1]['time']);self.assertEqual(r[0]['t'],7200)
    def test_alert_baseline_and_dedup(self):
        seen=set(); a=dict(model='five',name='5-star',key='a',stage='WATCH',checks=[],direction='Long',reason='watch'); b=dict(a,stage='FORMING',checks=['x']);c=dict(a,stage='READY',checks=['x','y']);self.assertFalse(send_alerts('XAU/USD',[a],seen,None,{}));self.assertEqual(len(send_alerts('XAU/USD',[b],seen,[a],{})),1);self.assertFalse(send_alerts('XAU/USD',[b],seen,[b],{}));self.assertEqual(len(send_alerts('XAU/USD',[c],seen,[b],{})),1);self.assertFalse(send_alerts('XAU/USD',[c],seen,[b],{}))
    def test_full_output(self):
        random.seed(99);d={}
        for tf,secs in TF.items():
            p=3780; rows=[];start=100000000-300*secs
            for i in range(300):
                o=p;p+=random.uniform(-1,1);rows.append(candle(start+i*secs,o,max(o,p)+.12,min(o,p)-.15,p,100+i%60,secs))
            d[tf]=rows
        a=analyze(d,quote(d['1m'][-1]['c']));self.assertEqual(len(a['models']),5);self.assertEqual(len(a['frames']),6);json.dumps(a,allow_nan=False)
    def test_gap_fvg(self):
        b=[candle(0,100,101,99,100),candle(60,101,103,100,102),candle(120,103,104,102,103)];self.assertEqual(fvgs(b)[0]['lo'],101);b.append(candle(180,103,104,100.5,101));self.assertFalse(fvgs(b))

if __name__=='__main__':unittest.main(verbosity=2)
