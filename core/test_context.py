"""Focused chart-zone and direction/phase regressions; all prices are synthetic.

Exercises lifecycle chronology, candidate immutability and actual Scanner
startup/disconnection baselines without MetaTrader, accounts or orders.
"""
import copy
import json
import random
import unittest
from unittest.mock import patch

import aurora
import engine
import market_context as radar
import test_scanner as scanner_fixture


def bar(t, o=99, h=99.5, l=98, c=99, seconds=60):
    return dict(t=t, end=t+seconds, o=o, h=h, l=l, c=c, v=100)


def supply_event(confirmed=120):
    return {'type': 'BOS', 't': confirmed, 'bar': confirmed-60, 'd': -1,
            'zone': {'lo': 100, 'hi': 102, 't': 0, 'd': -1}}


def lifecycle_bars():
    return [bar(0, 101, 102, 100, 101), bar(60, 101, 102.5, 98, 99),
            bar(120, 100.5, 101, 98, 99), bar(180, 99, 100.5, 98, 99.5),
            bar(240), bar(300, 100.5, 101, 98, 99),
            bar(360, 101, 102.5, 100, 102), bar(420, 102, 103, 101, 102.1)]


def mirror_bars(bars):
    return [dict(b, o=200-b['o'], h=200-b['l'], l=200-b['h'], c=200-b['c']) for b in bars]


def quote(bid=99, spread=.1):
    return {'bid': bid, 'ask': bid+spread, 'spread': spread, 'digits': 2}


def states(d=1, phase='Push / near extreme'):
    return {tf: {'d': d, 'bias': radar.direction_name(d), 'phase': phase}
            for tf in ('4H', '1H', '15m', '5m')}


def candidate(d=1, **kw):
    return dict(model='five', name='Personal five-star', key='anchor', stage='FORMING',
                checks=['original evidence'], d=d, direction='Long' if d==1 else 'Short',
                reason='Original candidate reason', **kw)


def located_reference(lo=100, hi=102, d=-1, key='known', tf='5m', confirmed=120):
    return {'id': key, 'tf': tf, 'kind': 'supply' if d==-1 else 'demand', 'd': d,
            'lo': lo, 'hi': hi, 'origin_t': 0, 'confirmed_t': confirmed,
            'status': 'unbroken', 'coverage_complete': True, 'touches': 0,
            'first_touch_t': None, 'last_touch_t': None, 'last_rejection': None,
            'invalidated_t': None}


class ZoneLifecycleTest(unittest.TestCase):
    def test_chart_bounds_are_one_actual_origin_candle_not_a_legacy_range(self):
        for d in (-1, 1):
            bars=lifecycle_bars()[:3]
            event=supply_event()
            if d==1:
                bars=mirror_bars(bars)
                event.update(d=1,zone={'lo':90,'hi':110,'t':0,'d':1})
            else:
                event['zone'].update(lo=90,hi=110)
            saved=copy.deepcopy(event)
            result=radar.build_zone_registry('5m',[event],bars)[0]
            self.assertEqual((result['lo'],result['hi']),(bars[0]['l'],bars[0]['h']))
            self.assertTrue(result['origin_verified'])
            self.assertEqual(result['bounds_source'],'origin_candle')
            self.assertEqual(result['origin_end'],bars[0]['end'])
            self.assertEqual(event,saved,'Chart canonicalization must not rewrite the strategy origin')

    def test_engine_origin_already_uses_the_single_extreme_candle(self):
        bars=[bar(0,99,100,98,99),bar(60,102,104,101,102),
              bar(120,101,102,90,91),bar(180,92,93,89,90)]
        for d,rows in [(-1,bars),(1,mirror_bars(bars))]:
            z=engine.zone_origin(rows,0,3,d)
            self.assertEqual(z['t'],60)
            self.assertEqual((z['lo'],z['hi']),(rows[1]['l'],rows[1]['h']))

    def test_missing_origin_is_unknown_even_when_confirmation_is_loaded(self):
        bars=lifecycle_bars()[1:3]
        result=radar.build_zone_registry('5m',[supply_event()],bars)[0]
        self.assertEqual(result['status'],'unknown')
        self.assertFalse(result['origin_verified'])
        self.assertFalse(result['coverage_complete'])
        self.assertIsNone(result['origin_end'])

    def test_confirmation_not_origin_starts_lifecycle_and_future_event_is_hidden(self):
        bars=lifecycle_bars()
        e=supply_event()
        self.assertEqual(radar.build_zone_registry('5m', [e], bars[:1]), [])
        early=radar.build_zone_registry('5m', [e], bars[:2])[0]
        self.assertTrue(early['coverage_complete'])
        self.assertEqual(early['status'], 'unbroken')
        self.assertEqual(early['touches'], 0, 'Origin/confirmation candles are not later return visits')
        touched=radar.build_zone_registry('5m', [e], bars[:3])[0]
        self.assertEqual(touched['touches'], 1)
        self.assertEqual(touched['last_rejection'], {'t': 180, 'close': 99})
        self.assertEqual(early['id'], touched['id'])

    def test_visits_strict_distal_close_and_mirrored_direction(self):
        for d in (-1, 1):
            with self.subTest(d=d):
                bars=lifecycle_bars()
                e=supply_event()
                if d==1:
                    bars=mirror_bars(bars)
                    e.update(d=1, zone={'lo':98,'hi':100,'t':0,'d':1})
                r=radar.build_zone_registry('5m', [e], bars[:7])[0]
                self.assertEqual(r['status'], 'unbroken', 'Wicks/equality are not strict distal-close breaks')
                self.assertEqual(r['touches'], 2, 'Adjacent overlapping candles are one visit')
                r=radar.build_zone_registry('5m', [e], bars)[0]
                self.assertEqual(r['status'], 'invalidated')
                self.assertEqual(r['invalidated_t'], 480)

    def test_duplicate_origin_preserves_earliest_confirmation_and_invalidation(self):
        bars=lifecycle_bars()
        bars[2]=bar(120, 101, 103, 100, 102.5)
        early=supply_event(120)
        late=supply_event(360)
        r=radar.build_zone_registry('5m', [late, early], bars)
        self.assertEqual(len(r), 1)
        self.assertEqual(r[0]['confirmed_t'],120)
        self.assertEqual(r[0]['invalidated_t'],180)

    def test_truncated_history_is_unknown_and_never_watchable(self):
        bars=lifecycle_bars()[2:6]
        r=radar.build_zone_registry('5m',[supply_event()],bars)[0]
        self.assertFalse(r['coverage_complete'])
        self.assertEqual(r['status'],'unknown')
        ctx=radar.build_market_context(states(),{'5m':[r]},{'5m':bars,'1m':bars},quote(100.5),[])
        self.assertEqual(ctx['zones'][0]['location'],'unknown')
        self.assertEqual(ctx['watches'],[])

    def test_near_threshold_is_explicit_and_quote_cannot_invalidate(self):
        ref=located_reference()
        at=radar.locate_zone(ref,quote(98.9),4)
        self.assertAlmostEqual(at['proximity_limit'],1)
        self.assertEqual(at['location'],'near')
        outside=radar.locate_zone(ref,quote(98.8),4)
        self.assertEqual(outside['location'],'below')
        above=radar.locate_zone(ref,quote(102.1),4)
        self.assertTrue(above['quote_beyond_distal'])
        self.assertEqual(above['status'],'unbroken')
        self.assertEqual(ref,located_reference(),'Location must not mutate lifecycle evidence')

    def test_old_near_zone_survives_newer_remote_zones(self):
        refs=[located_reference(key='old-near')]
        refs.extend(located_reference(200+i,202+i,key='remote-'+str(i),confirmed=1000+i) for i in range(12))
        ctx=radar.build_market_context(states(),{'5m':refs},{'5m':lifecycle_bars()[:3]},quote(100.5),[])
        self.assertIn('old-near',[z['id'] for z in ctx['zones']])
        self.assertLessEqual(len(ctx['zones']),radar.ZONE_LIMIT_PER_SIDE)
        self.assertEqual(ctx['watches'],[],'Nearby zones are retained only as chart references')

    def test_zone_near_inside_and_rejection_never_produce_watches(self):
        bars=lifecycle_bars()[:3]
        refs=radar.build_zone_registry('5m',[supply_event()],bars)
        for bid in (95,99.9,100.5):
            ctx=radar.build_market_context(states(),{'5m':refs},{'5m':bars},quote(bid),[])
            self.assertEqual(ctx['watches'],[])
            self.assertFalse(ctx['zone_alerts'])
            self.assertEqual(ctx['zone_mode'],'single_candle_chart_only')
            self.assertEqual(ctx['zones'][0]['last_rejection'],{'t':180,'close':99})
        ctx=radar.build_market_context(states(),{'5m':refs},{'5m':bars+[bar(180)]},quote(95),[])
        self.assertEqual(ctx['watches'],[])
        for q in (None,{},quote(-1),{'bid':100,'ask':99,'spread':.1},dict(quote(),ask=float('nan')),dict(quote(),spread=float('inf'))):
            ctx=radar.build_market_context(states(),{'5m':refs},{'5m':bars},q,[])
            self.assertEqual(ctx['watches'],[])
            self.assertTrue(all(z['location']=='unknown' for z in ctx['zones']))
            json.dumps(ctx,allow_nan=False)


class WarningTest(unittest.TestCase):
    def test_pullback_and_opposition_are_mirrored_without_model_changes(self):
        for d in (-1,1):
            s=states(d);s['4H']['phase']='Pullback';s['1H']['d']=-d;s['15m']['d']=-d
            c=candidate(d)
            before=copy.deepcopy(c)
            r=radar.candidate_warnings(c,s,[],quote())
            codes={w['code'] for w in r['warnings']}
            self.assertIn('entry_4h_pullback',codes)
            self.assertIn('entry_1h_opposed',codes)
            self.assertIn('entry_15m_opposed',codes)
            self.assertEqual(c,before)
            self.assertIn('estimate',r['warnings'][0]['title'])
            self.assertIn('midpoint',radar.structural_warnings(s)[0]['message'])

    def test_local_phase_is_not_elevated_to_4h_correction(self):
        s=states();s['5m']['phase']='Pullback'
        r=radar.candidate_warnings(candidate(),s,[],quote())
        self.assertEqual([w['code'] for w in r['warnings']],['entry_5m_pullback'])
        self.assertIn('local',r['warnings'][0]['message'])
        self.assertIn('does not by itself establish a 4H',r['warnings'][0]['message'])
        self.assertEqual(radar.structural_warnings(s),[])

    def test_opposing_chart_reference_never_adds_candidate_warnings(self):
        for d in (-1,1):
            z=located_reference(d=-d,lo=100,hi=102)
            z=radar.locate_zone(z,quote(95 if d==1 else 108),.1)
            c=candidate(d,entry=98 if d==1 else 104,tp=104 if d==1 else 98)
            r=radar.candidate_warnings(c,states(d),[z],quote(95 if d==1 else 108))
            self.assertEqual(r['opposing_zone_ids'],[])
            self.assertEqual(r['warnings'],[])
            self.assertEqual(r['severity'],'info')
            # Directional/phase cautions survive even when price is at supply.
            s=states(d);s['4H']['phase']='Pullback';s['1H']['d']=-d
            with_context=radar.candidate_warnings(c,s,[z],quote(100.5))
            self.assertEqual({w['code'] for w in with_context['warnings']},
                             {'entry_4h_pullback','entry_1h_opposed'})
            c['stage']='INVALIDATED'
            self.assertEqual(radar.candidate_warnings(c,states(d),[z],quote())['warnings'],[])

    def test_context_layer_does_not_mutate_models_or_cached_structure(self):
        rng=random.Random(33);data={}
        for tf,seconds in engine.TF.items():
            p=100;rows=[]
            for i in range(150):
                o=p;p+=rng.uniform(-.4,.4)
                rows.append(bar(i*seconds,o,max(o,p)+.1,min(o,p)-.1,p,seconds))
            data[tf]=rows
        cached=engine.prepare_context(data)
        saved=copy.deepcopy(cached)
        q=quote(data['1m'][-1]['c'])
        with patch.object(engine,'build_market_context',return_value={'zones':[]}):
            expected=engine.analyze(data,q,cached)['models']
        actual=engine.analyze(data,q,cached)
        self.assertEqual(actual['models'],expected)
        self.assertEqual(cached,saved)
        self.assertTrue(all('zones' in f for f in actual['frames'].values()))
        json.dumps(actual,allow_nan=False)


class ContextAlertTest(unittest.TestCase):
    def watch(self,key='context',kind='candidate_context'):
        return {'key':key,'zone_id':None if kind=='candidate_context' else 'z',
                'kind':kind,'title':'Synthetic context',
                'message':'Synthetic phase warning; no entry.','d':1,'event_t':None}

    def test_legacy_zone_alert_paths_are_suppressed(self):
        watches=[self.watch(kind,kind) for kind in ('zone_near','zone_inside','zone_rejection')]
        legacy=self.watch('legacy-zone-only')
        legacy['warning_codes']=['opposing_zone:z']
        watches.append(legacy)
        seen=set()
        self.assertEqual(radar.context_transitions('EURUSD',watches,[],seen),[])
        self.assertEqual(aurora.send_context_alerts('EURUSD',watches,seen,[]),[])
        self.assertEqual(seen,set())
        zone=radar.warning('opposing_zone:z','Supply reference','Legacy supply warning.')
        phase=radar.warning('entry_4h_pullback','4H pullback','Long during 4H pullback.')
        self.assertEqual(radar.alert_context_text({'warnings':[zone]}),'')
        self.assertEqual(radar.alert_context_text({'warnings':[zone,phase]}),
                         'Context warning: Long during 4H pullback.')
        c=candidate();c.update(stage='READY')
        ctx={'candidates':{'five':{'warnings':[zone,phase]}}}
        alert=aurora.send_alerts('EURUSD',[c],set(),[dict(c,stage='FORMING')],{},ctx)[0]
        self.assertIn('4H pullback',alert['message'])
        self.assertNotIn('Legacy supply',alert['message'])

    def test_phase_watches_remain_when_chart_zones_are_present(self):
        bars=lifecycle_bars()[:3]
        refs=radar.build_zone_registry('5m',[supply_event()],bars)
        c=candidate();before=copy.deepcopy(c)
        ctx=radar.build_market_context(states(1,'Pullback'),{'5m':refs},
                                      {'5m':bars,'1m':bars},quote(100.5),[c])
        self.assertEqual(len(ctx['zones']),1)
        self.assertEqual([w['kind'] for w in ctx['watches']],['candidate_context'])
        self.assertIn('entry_4h_pullback',ctx['watches'][0]['warning_codes'])
        self.assertFalse(any(code.startswith('opposing_zone:') for code in ctx['watches'][0]['warning_codes']))
        self.assertEqual(c,before)

    def test_startup_baseline_key_dedup_and_candidate_direction(self):
        seen=set();watch=self.watch()
        self.assertEqual(aurora.send_context_alerts('EURUSD',[watch],seen,None),[])
        self.assertEqual(aurora.send_context_alerts('EURUSD',[watch],seen,[watch]),[])
        self.assertEqual(len(aurora.send_context_alerts('EURUSD',[watch],seen,[])),1)
        self.assertEqual(aurora.send_context_alerts('EURUSD',[watch],seen,[]),[])
        self.assertEqual(len(aurora.send_context_alerts('GBPUSD',[watch],seen,[])),1)
        candidate_watch=self.watch('candidate','candidate_context')
        alert=aurora.send_context_alerts('EURUSD',[candidate_watch],seen,[])[0]
        self.assertEqual(alert['kind'],'CONTEXT')
        self.assertEqual(alert['stage'],'CONTEXT')
        self.assertEqual(alert['direction'],'Long setup warning')

    def test_model_alert_includes_warning_without_rewriting_model(self):
        c=candidate();c.update(stage='READY')
        old=dict(c,stage='FORMING');before=copy.deepcopy(c)
        ctx={'candidates':{'five':radar.candidate_warnings(c,states(1,'Pullback'),[],quote())}}
        alert=aurora.send_alerts('EURUSD',[c],set(),[old],{},ctx)[0]
        self.assertEqual(c,before)
        self.assertEqual(alert['stage'],'READY')
        self.assertIn('Context warning:',alert['message'])
        self.assertIn('pullback',alert['message'])

    def test_actual_scanner_does_not_replay_context_on_startup_or_reconnect(self):
        scanner,native,clock=scanner_fixture.ScannerTest().make_scanner(('XAUUSD.a',))
        current=[self.watch('startup')]
        original=aurora.analyze
        def analysis(*args,**kwargs):
            result=original(*args,**kwargs)
            result['context']['watches']=copy.deepcopy(current)
            return result
        with patch.object(aurora,'analyze',side_effect=analysis):
            scanner.poll();clock.advance(3);state=scanner.poll()
            self.assertTrue(state['symbols']['XAUUSD.a']['live'])
            self.assertEqual(state['alerts'],[])
            current[:]=[self.watch('new-phase')]
            clock.advance(3);state=scanner.poll()
            self.assertEqual(len(state['alerts']),1)
            self.assertEqual(state['alerts'][0]['kind'],'CONTEXT')
            native.connected=False;clock.advance(3);state=scanner.poll()
            self.assertEqual(scanner.runtime,{})
            self.assertEqual(state['symbols'],{})
            self.assertEqual(state['alerts'],[])
            self.assertFalse(state['connection']['verified'])
            current[:]=[self.watch('offline-phase')]
            native.connected=True;clock.advance(3);scanner.poll();clock.advance(3);state=scanner.poll()
            self.assertTrue(state['symbols']['XAUUSD.a']['live'])
            self.assertEqual(state['alerts'],[],'A watch that arose offline must be baselined after clearing the old source')
            self.assertIn('context',state['symbols']['XAUUSD.a']['summary'])
            current[:]=[self.watch('post-recovery')]
            clock.advance(3);state=scanner.poll()
            self.assertEqual(len(state['alerts']),1)
            clock.advance(3);state=scanner.poll()
            self.assertEqual(len(state['alerts']),1,'Repeated polls must not duplicate a watch')
            current[:]=[self.watch('legacy-near','zone_near'),self.watch('legacy-reject','zone_rejection')]
            clock.advance(3);state=scanner.poll()
            self.assertEqual(len(state['alerts']),1,'Legacy zone records never enter scanner alerts')


if __name__=='__main__':
    unittest.main(verbosity=2)
