"""Closed higher-timeframe provenance; actual detector and fake-order tests."""
import copy
import unittest
from institutional_engine import (major_liquidity, executable, gate, settings)
from institutional_strategies import scan
from test_institutional import fixture, evaluate, quote, mirror, bars, T
import test_institutional as old


def higher_bars(values, start, seconds):
    out=bars(values,start)
    for i,b in enumerate(out): b.update(t=start+i*seconds,end=start+(i+1)*seconds)
    return out


def with_htf(data, direction, tf):
    duration={'1H':3600,'4H':14400}[tf];end=data['5m'][0]['t']
    source=higher_bars([(98.8,99.5,98.4,99.2),(99.3,100.4,99.0,100.3),(100.3,101.5,100.1,101.2)],end-3*duration,duration)
    data[tf]=source if direction==1 else mirror(source)
    return data

class HTFTests(unittest.TestCase):
    def test_all_models_record_actual_h1_h4_fvg_mirrors(self):
        for m in ('mm','ifvg','wyckoff'):
            for d in (1,-1):
                for tf in ('1H','4H'):
                    with self.subTest(m=m,d=d,tf=tf):
                        data,twin,cfg=fixture(m,d);with_htf(data,d,tf);c=scan(data,quote(data['5m'][-1]),cfg,{},twin)[0];c['smtTwinOnline']=twin is not None
                        self.assertTrue(executable(c),c);z=c['context_zone'];self.assertEqual(z['tf'],tf);self.assertEqual(z['kind'],'FVG');self.assertEqual(z['created'],data[tf][-1]['end']);expected=(99.5,100.1) if d==1 else (119.9,120.5);self.assertAlmostEqual(z['lo'],expected[0]);self.assertAlmostEqual(z['hi'],expected[1]);self.assertIn(z['id'],c['poi_ids']);self.assertNotEqual(c['zone']['lo'],z['lo'])
    def test_daily_level_remains_line_not_fake_band(self):
        for m in ('mm','ifvg','wyckoff'):
            for d in (1,-1):
                c,*_=evaluate(m,d);z=c['context_zone'];self.assertEqual(z['tf'],'Daily');self.assertEqual(z['lo'],z['hi']);self.assertEqual(z['kind'],'PDL' if d==1 else 'PDH');self.assertTrue(executable(c))
    def test_no_location_blocks_local_only_ifvg_even_if_gate_passes(self):
        # Use a real 5m swing liquidity pool at ~99.5 instead of daily PDL,
        # preserve a far opposing previous-day high as the target.
        data,twin,cfg=fixture('ifvg');bs=data['5m'];bs[90].update(o=109.5,h=110,l=99.5,c=109.6);data['Daily'][0]['l']=90
        c=scan(data,quote(bs[-1]),cfg,{},twin)[0];self.assertEqual(c['stage'],'REVIEW',c);self.assertTrue(c['gatekeeper']['approved']);self.assertFalse(c['gatekeeper']['location']);self.assertIsNone(c['context_zone']);self.assertFalse(executable(c))
    def test_tampered_or_old_context_cannot_authorize(self):
        c,*_=evaluate('ifvg');z=c['context_zone']
        for bad in (None,{**z,'tf':'5m'},{**z,'d':-1},{**z,'id':'not-claimed'},{**z,'created':c['signal_t']+1},{**z,'hi':z['hi']+1},{k:v for k,v in z.items() if k!='kind'}):
            self.assertFalse(executable({**c,'context_zone':bad}))
        self.assertFalse(executable({**c,'gatekeeper':gate(False,True,True,True)}))
    def test_confirmed_high_low_source_and_future_exclusion(self):
        duration=3600;bs=higher_bars([100,105,110,120,109,106,104,100,96,91,80,92,96,99,100],T,duration)
        data={'1H':bs,'4H':[],'5m':[]};cfg=settings()
        early=major_liquidity(data,bs[5]['end'],100,cfg);self.assertEqual(early,[])
        mid=major_liquidity(data,bs[6]['end'],100,cfg);self.assertEqual(len(mid),1);self.assertEqual(mid[0]['p'],bs[3]['h']);self.assertEqual(mid[0]['confirmed_t'],bs[6]['end'])
        late=major_liquidity(data,bs[-1]['end'],100,cfg);self.assertEqual({p['kind']:p['p'] for p in late},{'Swing high':bs[3]['h'],'Swing low':bs[10]['l']});self.assertTrue(all(p['tf']=='1H' for p in late))
        data['5m']=bars([(100,125,95,100)],bs[-1]['end']);taken=major_liquidity(data,data['5m'][-1]['end'],100,cfg);self.assertFalse(any(p['kind']=='Swing high' for p in taken))

class HTFExecutionTests(unittest.TestCase):
    setUp=old.ExecutionTests.setUp
    run_auto=old.ExecutionTests.run_auto
    data=old.ExecutionTests.data
    select=old.ExecutionTests.select
    change=old.ExecutionTests.change
    def test_old_local_signal_never_sends(self):
        self.select('ifvg');self.callback=lambda s:self.change(s,gatekeeper=gate(False,True,True,True),context_zone=None);self.run_auto();self.assertFalse(self.mt.sends)
    def test_context_missing_immediately_before_send(self):
        self.select('ifvg');self.callback=lambda s:self.change(s,context_zone=None) if self.calls>=3 else s;self.run_auto();self.assertFalse(self.mt.sends)
    def test_actual_receipt_has_context_provenance(self):
        self.select('ifvg');rc,r=self.run_auto();self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1);self.assertEqual(r['attempts'][0]['ticket']['context_zone']['tf'],'1H')
