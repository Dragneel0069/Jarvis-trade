"""Institutional reversal audit: causal HTF liquidity, source provenance,
actual detector replays and fake broker checks. Never connects to MT5."""
import copy
import random
import unittest
from institutional_engine import (settings,orient,pivots,atrs,external_swing_pools,
    PoolHistory,available_pools,pools,sweep_at,sweep_sequence,sweep_evidence,
    major_liquidity,watch_locations,make_zone,zones,valid_sweep_evidence,executable)
from institutional_strategies import scan,external_targets,wyckoff_target
from test_institutional import fixture,quote,mirror,bars,evaluate,T
from test_institutional_htf import higher_bars
import test_institutional as old

# Confirmed source low 99.5 at bar 3, known only after bar 6 closes.
# Separate source FVG [100,100.4] created at bar 5; the M5 sweep touches it.
SOURCE=[(104,105,103,104),(103,104,102,103),(101.8,102.1,101,101.4),
        (99.7,100,99.5,99.9),(100.4,101.2,100.2,101.0),
        (101.3,101.6,100.4,101.5),(101.6,102.3,101.5,102.1),(102.1,103,102,102.8)]


def source_fixture(model,d=1,tf='1H'):
    data,twin,cfg=fixture(model,d)
    # Remove previous-day entry location: no accidental daily fallback.
    data['Daily'][0]['l' if d==1 else 'h']=90 if d==1 else 130
    sec={'1H':3600,'4H':14400}[tf]
    src=higher_bars(SOURCE,data['5m'][0]['t']-len(SOURCE)*sec,sec)
    data[tf]=src if d==1 else mirror(src)
    return data,twin,cfg


def actual_card(data,twin,cfg):
    c=scan(data,quote(data['5m'][-1]),cfg,{},twin)[0];c['smtTwinOnline']=twin is not None
    return c


class LiquidityAudit(unittest.TestCase):
    def test_all_three_use_real_1h_and_4h_sweeps_long_short(self):
        for model in ('mm','ifvg','wyckoff'):
            for d in (1,-1):
                for tf in ('1H','4H'):
                    with self.subTest(model=model,d=d,tf=tf):
                        data,twin,cfg=source_fixture(model,d,tf);c=actual_card(data,twin,cfg)
                        self.assertTrue(executable(c),c)
                        e=c['liquidity_sweep'];z=c['context_zone'];src=data[tf]
                        self.assertEqual(e['tf'],tf);self.assertEqual(e['scope'],'external')
                        self.assertEqual(e['level'],99.5 if d==1 else 120.5)
                        self.assertEqual(e['extreme'],99 if d==1 else 121)
                        self.assertEqual(e['origin_t'],src[3]['t']);self.assertEqual(e['confirmed_t'],src[6]['end'])
                        self.assertEqual(z['tf'],tf);self.assertNotEqual(z['lo'],c['zone']['lo'])
                        self.assertEqual(e['extreme'],c['sweepLevel']);self.assertNotEqual(e['level'],c['sweepLevel'])
                        self.assertNotEqual(e['level'],c['sl']);self.assertEqual(c['target_reference']['p'],c['tp'])
                        self.assertGreater(d*(c['entry']-c['sl']),0)
                        self.assertLess(e['confirmed_t'],e['breach_t']);self.assertLessEqual(e['reclaim_t'],c['signal_t'])
                        if model=='wyckoff':self.assertTrue(any(p['tf']=='5m' and p['kind']==('Range floor' if d==1 else 'Range ceiling') for p in e['pools']))
                        if model=='mm':self.assertEqual(c['ocTarget'],c['tp'])
    def test_right_fractal_bars_not_yet_closed(self):
        for d in (1,-1):
            data,_,cfg=source_fixture('mm',d);src=data['1H'];ps=external_swing_pools(data,cfg,d)
            pool=next(p for p in ps if p['t']==src[3]['t']);before=src[5]['end']
            self.assertFalse(available_pools([pool],[],before))
            self.assertEqual(available_pools([pool],[],src[6]['end']),[pool])
    def test_source_future_taken_candle_does_not_repaint(self):
        data,_,cfg=source_fixture('mm');src=data['1H'];future=higher_bars([(100,102,98,101)],src[-1]['end'],3600)
        data['1H']=src+future;ps=external_swing_pools(data,cfg,1);p=next(x for x in ps if x['p']==99.5)
        self.assertEqual(p['taken_t'],future[0]['end'])
        self.assertEqual(available_pools([p],[],future[0]['t']),[p]);self.assertFalse(available_pools([p],[],future[0]['end']))
    def test_already_taken_pool_removed_using_lower_frame_history(self):
        data,_,cfg=source_fixture('mm');p=next(x for x in external_swing_pools(data,cfg,1) if x['p']==99.5)
        bs=bars([(100,101,99,100.5),(100.5,101,100,100.7)],data['5m'][0]['t']);h=PoolHistory(bs)
        self.assertEqual(available_pools([p],h,bs[0]['t']),[p]);self.assertFalse(available_pools([p],h,bs[0]['end']))
    def test_external_priority_only_when_actually_reclaimed(self):
        data,_,cfg=source_fixture('mm');p=next(x for x in external_swing_pools(data,cfg,1) if x['p']==99.5)
        local={**p,'tf':'5m','scope':'internal','id':'local','p':100.2}
        bs=bars([(101,102,99,101)],data['5m'][0]['t']);sw=sweep_at(bs,0,[local,p]);self.assertEqual(sw['id'],p['id']);self.assertEqual(len(sw['matches']),2)
        # A wick only through external level with a close below is not reclaimed.
        deep={**p,'p':99.2,'id':'deeper'};b=bars([(100,101,99,99.4)],bs[0]['t'])
        self.assertEqual(sweep_at(b,0,[p,deep])['id'],'deeper')
        self.assertIsNone(sweep_at(b,0,[p]))
        b[0]['c']=p['p'];self.assertIsNone(sweep_at(b,0,[p]))
    def test_three_bar_spring_keeps_boundary_and_external_distinct(self):
        data,_,cfg=source_fixture('wyckoff');p=next(x for x in external_swing_pools(data,cfg,1) if x['p']==99.5)
        boundary={**p,'tf':'5m','scope':'internal','kind':'Range floor','id':'range','p':100}
        bs=bars([(100.1,100.3,99.8,99.9),(99.9,100.1,99.0,99.3),(99.3,101.4,99.2,101.2)],data['5m'][0]['t'])
        self.assertIsNone(sweep_sequence(bs,0,1,[p,boundary]));e=sweep_evidence(sweep_sequence(bs,0,2,[p,boundary]),1)
        self.assertEqual(e['level'],99.5);self.assertEqual(e['extreme'],99);self.assertEqual(e['extreme_t'],bs[1]['t']);self.assertEqual(e['reclaim_t'],bs[2]['end'])
        self.assertEqual(e['pools'][1]['level'],100)
    def test_rmq_matches_brute_force_at_every_cutoff(self):
        rng=random.Random(7);bs=bars([rng.randrange(90,110) for _ in range(65)]);h=PoolHistory(bs)
        for i in range(len(bs)):
            for j in range(0,len(bs),5):
                p={'available_t':bs[j]['t'],'p':100}
                self.assertEqual(h.taken(p,bs[i]['end']),any(b['t']>=p['available_t'] and b['end']<=bs[i]['end'] and b['l']<p['p'] for b in bs))
    def test_watched_untouched_location_is_not_a_confirmation(self):
        data,_,cfg=source_fixture('mm');src=data['1H'];z=next(z for z in zones(src,'1H',cfg) if z['d']==1 and z['kind']=='FVG' and abs(z['lo']-100)<1e-7)
        first={'5m':bars([110,110.2],src[-1]['end'])};a=watch_locations(first,[z],first['5m'][-1]['end'],110,{})
        self.assertEqual(a[0]['lo'],z['lo']);self.assertEqual(a[0]['status'],'watch only — not touched')
        self.assertFalse(watch_locations(first,[z],first['5m'][-1]['end'],110,{z['id']:'spent'}))
        first['5m']+=bars([(101,102,100.2,101)],first['5m'][-1]['end']);self.assertFalse(watch_locations(first,[z],first['5m'][-1]['end'],101,{}))
    def test_opposing_htf_targets_are_real_and_causal(self):
        cfg=settings({'pivot_bars':1});bs=bars([100,101,102]);src=higher_bars([108,112,109],bs[0]['t']-3*3600,3600)
        ps=external_swing_pools({'1H':src},cfg,-1);_,ext=external_targets(bs,pivots(bs,1),[],[],None,2,102,1,cfg,ps)
        self.assertEqual(ext[0]['tf'],'1H');self.assertEqual(ext[0]['p'],src[1]['h'])
        self.assertEqual(ext[0]['confirmed_t'],src[2]['end'])
        # A future confirmation is not a target, and Wyckoff cannot invent one.
        ps=[{**p,'available_t':bs[-1]['end']+1} for p in ps];_,none=external_targets(bs,pivots(bs,1),[],[],None,2,102,1,cfg,ps)
        self.assertEqual(none,[]);self.assertIsNone(wyckoff_target({'hi':104,'height':4},none,1)[0])
    def test_wyckoff_projection_not_fabricated_target(self):
        c,*_=evaluate('wyckoff');self.assertEqual(c['tp'],c['target_reference']['p']);self.assertEqual(c['target_reference']['scope'],'external');self.assertEqual(len(c['projection_band']),2)
    def test_evidence_inequalities_and_missing_provenance_fail_closed(self):
        c,*_=evaluate('ifvg');e=c['liquidity_sweep'];self.assertTrue(valid_sweep_evidence(c))
        for v in (None,{**e,'extreme':e['level']},{**e,'reclaim_close':e['level']},{**e,'reclaim_t':c['signal_t']+1},{**e,'pools':[]},{**e,'tf':'5m'}):
            self.assertFalse(executable({**c,'liquidity_sweep':v}))
        for v in (None,{**c['target_reference'],'confirmed_t':c['signal_t']+1},{**c['target_reference'],'p':c['tp']+1}):self.assertFalse(executable({**c,'target_reference':v}))
        self.assertFalse(executable({**c,'stop_anchor':c['stop_anchor']+1}))
    def test_wyckoff_requires_its_own_range_boundary_even_with_external(self):
        c,*_=evaluate('wyckoff');e=copy.deepcopy(c['liquidity_sweep']);e['pools']=[p for p in e['pools'] if p['scope']=='external'];self.assertFalse(executable({**c,'liquidity_sweep':e}))
    def test_strict_body_close_and_context_time_at_execution_boundary(self):
        for m in ('mm','ifvg','wyckoff'):
            for d in (1,-1):
                c,*_=evaluate(m,d);self.assertTrue(executable(c))
                self.assertFalse(executable({**c,'confirmation_close':c['confirmation_level']}))
                self.assertFalse(executable({**c,'confirmation_close':c['confirmation_level']-d*.01}))
                self.assertFalse(executable({**c,'confirmation_t':c['liquidity_sweep']['reclaim_t']-1}))
                self.assertFalse(executable({**c,'context_zone':{**c['context_zone'],'created':c['liquidity_sweep']['breach_t']+1}}))

    def test_mmbm_requires_location_at_actual_sweep(self):
        from institutional_engine import touched_location
        cfg=settings();bs=bars([(100,102,99,101),(103,104,102,103.5),(104,105,103,104.5)])
        z={**make_zone('FVG','1H',1,99,101,T-7200,T-3600),'touch_t':None,'invalid_t':None}
        self.assertIsNotNone(touched_location(bs,2,1,[z],[],cfg,{},'x'))
        self.assertIsNone(touched_location(bs,2,1,[z],[],cfg,{},'x',at_sweep=True))


class ExecutionProvenanceTests(unittest.TestCase):
    setUp=old.ExecutionTests.setUp
    run_auto=old.ExecutionTests.run_auto
    data=old.ExecutionTests.data
    select=old.ExecutionTests.select
    change=old.ExecutionTests.change
    def test_old_payload_without_sweep_source_cannot_send(self):
        self.select('mm');self.callback=lambda s:self.change(s,liquidity_sweep=None);self.run_auto();self.assertFalse(self.mt.sends)
    def test_new_evidence_disappears_at_presend(self):
        self.select('ifvg');self.callback=lambda s:self.change(s,liquidity_sweep=None) if self.calls>=3 else s;self.run_auto();self.assertFalse(self.mt.sends)
    def test_receipt_records_pool_and_wick_and_target(self):
        self.select('wyckoff');rc,r=self.run_auto();self.assertEqual(rc,0);self.assertEqual(len(self.mt.sends),1);t=r['attempts'][0]['ticket'];self.assertEqual(t['liquidity_sweep']['tf'],'1H');self.assertNotEqual(t['liquidity_sweep']['level'],t['sweepLevel']);self.assertEqual(t['target_reference']['p'],t['original_tp'])

if __name__=='__main__':unittest.main()
