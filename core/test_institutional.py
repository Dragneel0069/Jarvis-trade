"""Offline causal fixtures and broker doubles; no MT5 terminal or actual orders."""
import copy
import json
import tempfile
import unittest
from pathlib import Path
from institutional_engine import (RULES,NAMES,settings,orient,atrs,pivots,known,zones,gate,claim,resolve_twin,smt,session_at,session_pools,offset_seconds,executable)
from institutional_strategies import scan,live_card
from institutional_adapter import InstitutionalAdapter
from institutional_management import advance
from strategy_alignment import model_alignment,evaluation_stage
import aurora
import test_auto_demo as old_auto
from test_demo_execution import SYMBOL

T=1800000000//300*300

def bars(values,t=T):
    out=[]
    for i,x in enumerate(values):
        if isinstance(x,(int,float)):x=(x,x+.35,x-.35,x+.05)
        o,h,l,c=x;out.append(dict(t=t+i*300,end=t+(i+1)*300,o=o,h=h,l=l,c=c,v=100))
    return out

def mirror(bs,k=220):
    return [{**b,'o':k-b['o'],'c':k-b['c'],'l':k-b['h'],'h':k-b['l']} for b in bs]

def quote(b):
    return dict(bid=b['c']-.01,ask=b['c']+.01,spread=.02,min_tick=.01,clock_delta=0,review_required=False,stop_cap_pct=10,crypto=True,trade_mode=4,raw_time=b['end']+1)

PREFIX=[109.5,110.2,109.6,110.1,109.7,110.3]*18
OC=[109.9,110,110.05,109.97,109.99,110.01]
MM_MOVE=[(109.8,109.9,106.5,106.6),(106.6,106.9,105.0,105.5),(105.5,106,104.9,105.2),(105.2,106.2,105.1,106),(106,107.6,105.9,107.2),(107.2,107.3,105.8,106),(106,106.2,103.6,103.8),(103.8,103.9,101.1,101.3),(101.3,102.1,101.2,102),(102,103.3,101.9,103.1),(103.1,104.3,103,104),(104,104.1,102.9,103),(103,103.2,101.9,102.1),(102.1,102.2,100.1,100.4),(100.4,100.5,99,100.1),(100.1,101.1,100.0,101.0),(101.8,104.8,101.7,104.6),(100.9,102.0,100.8,101.75)]
IF_MOVE=[(109.9,110,108,108.2),(108.2,108.4,105.4,105.5),(104.3,104.5,103,103.2),(102.0,102.2,100.6,100.8),(100.5,101.0,99,100.7),(101,106.1,100.9,106),(102.3,103,102.2,102.6)]
WY_PREFIX=[102,102.5,102.1,102.3,102.0,102.4]*18
WY_RANGE=[(102,103.8,101.1,102.7),(102.7,104,102,103.4),(103.4,103.5,101.1,101.6),(101.6,102,100,100.5),(100.5,102.3,100.4,102.1),(102.1,103.4,101.5,103),(103,103.9,102.5,103.5),(103.5,103.6,101.1,101.8),(101.8,102.1,100.2,100.6),(100.6,102.3,100.5,101.8),(101.8,103.8,101.3,103.2),(103.2,103.3,101.3,102)]


def fixture(model,d=1):
    if model=='mm': b=bars(PREFIX+OC+MM_MOVE); twin=None
    elif model=='ifvg':b=bars(PREFIX+IF_MOVE);twin=None
    else:b=bars(WY_PREFIX+WY_RANGE+[(99.5,101.5,99,101.4)]);twin=bars(WY_PREFIX+WY_RANGE+[(101,102,100.4,101.8)])
    daily=[dict(t=b[0]['t']-86400,end=b[0]['t'],o=110,c=110,h=120,l=99.5,v=100)]
    if d==-1:b=mirror(b);daily=mirror(daily);twin=mirror(twin) if twin else None
    return {'5m':b,'Daily':daily,'1H':[],'4H':[]},twin,settings(dict(enabled=[model],bypass_killzone=True,wyckoff_mode='reclaim',smt_window=0))


def evaluate(model,d=1,changes=None,owners=None):
    data,twin,cfg=fixture(model,d);q=quote(data['5m'][-1]);owners={} if owners is None else owners
    if changes:data,twin,cfg=changes(data,twin,cfg)
    c=scan(data,q,cfg,owners,twin)[0];c['smtTwinOnline']=twin is not None
    return c,data,q,owners


class DetectorTests(unittest.TestCase):
    def test_each_model_ready_in_both_directions(self):
        for m in NAMES:
            for d in (1,-1):
                with self.subTest(model=m,d=d):
                    c,data,q,owners=evaluate(m,d)
                    self.assertEqual(c['stage'],'READY',c);self.assertEqual(c['d'],d);self.assertEqual(c['checks'],list(RULES[m]));self.assertTrue(executable(c),c)
                    self.assertGreater(d*(c['entry']-c['sl']),0);self.assertGreaterEqual(d*(c['tp']-c['entry'])/(d*(c['entry']-c['sl'])),2)
                    self.assertEqual(c['signal_t'],data['5m'][-1]['end']);self.assertTrue(owners)
                    self.assertEqual(live_card(c,data,q,settings())['stage'],'READY')
    def test_mirrored_prices_and_stops(self):
        for m in NAMES:
            a,_,_,_=evaluate(m,1);b,_,_,_=evaluate(m,-1)
            for k in ('entry','sl','tp','tp1','sweepLevel'):
                self.assertAlmostEqual(a[k]+b[k],220,places=6,msg=m+' '+k)
    def test_no_future_retest(self):
        for m in ('mm','ifvg'):
            def cut(data,twin,cfg):data['5m']=data['5m'][:-1];return data,twin,cfg
            c,_,_,_=evaluate(m,changes=cut);self.assertNotEqual(c['stage'],'READY');self.assertFalse(executable(c))
    def test_ifvg_wick_only_never_inverts(self):
        def wick(data,twin,cfg):data['5m'][-2]['c']=105.0;return data,twin,cfg
        c,_,_,_=evaluate('ifvg',changes=wick);self.assertNotEqual(c['stage'],'READY');self.assertFalse(executable(c))
    def test_ifvg_distal_retest_close_invalidates(self):
        def distal(data,twin,cfg):data['5m'][-1].update(o=102.5,l=101.8,c=102.0);return data,twin,cfg
        c,_,_,_=evaluate('ifvg',changes=distal);self.assertFalse(executable(c))
    def test_aggressive_nearest_pool_rr_not_bypassed(self):
        def aggressive(data,twin,cfg):data['5m']=data['5m'][:-1];cfg['inversion_mode']='close';return data,twin,cfg
        c,_,_,_=evaluate('ifvg',changes=aggressive);self.assertFalse(executable(c));self.assertIn(c['stage'],('REVIEW','FORMING','EXPIRED','INVALIDATED'))
    def test_mm_premium_retest_never_ready(self):
        def premium(data,twin,cfg):data['5m'][-1].update(h=103,c=102.4);return data,twin,cfg
        c,_,_,_=evaluate('mm',changes=premium);self.assertFalse(executable(c))
    def test_wyckoff_offline_never_auto(self):
        for mode in ('strict','fallback'):
            def offline(data,twin,cfg):cfg['smt_mode']=mode;return data,None,cfg
            c,_,_,_=evaluate('wyckoff',changes=offline);self.assertFalse(executable(c));self.assertEqual(c.get('smtStatus'),'offline')
            if mode=='fallback':self.assertEqual(c['stage'],'REVIEW');self.assertTrue(c.get('entry'))
    def test_wyckoff_deep_breakdown(self):
        def deep(data,twin,cfg):data['5m'][-1]['l']=90;return data,twin,cfg
        c,_,_,_=evaluate('wyckoff',changes=deep);self.assertFalse(executable(c))
    def test_wyckoff_reclaim_window(self):
        def late(data,twin,cfg):
            b=data['5m'][-1];b['c']=99.2
            data['5m']+=bars([(99.2,99.8,99.1,99.5),(99.5,99.9,99.1,99.6),(99.6,102,99.5,101.8)],b['end']);return data,twin,cfg
        c,_,_,_=evaluate('wyckoff',changes=late);self.assertFalse(executable(c))
    def test_old_ready_expires_and_discount_quote_rechecked(self):
        c,data,q,_=evaluate('mm');self.assertEqual(live_card(c,data,{**q,'raw_time':c['signal_t']+181},settings())['stage'],'EXPIRED')
        q['ask']=c['discount_limit']+.01;self.assertEqual(live_card(c,data,q,settings())['stage'],'EXPIRED')
    def test_gatekeeper_optional_filter(self):
        self.assertTrue(gate(True,False,True,True)['approved']);self.assertTrue(gate(False,True,True,True)['approved'])
        for f in ((True,True,False,True),(True,True,True,False),(False,False,True,True)):self.assertFalse(gate(*f)['approved'])
    def test_no_automatic_with_incomplete_or_tampered_evidence(self):
        for m in NAMES:
            c,_,_,_=evaluate(m)
            for patch in ({'checks':c['checks'][:-1]},{'stage':'FORMING'},{'gatekeeper':{**c['gatekeeper'],'body_close':False}},{'launch_id':''},{'poi_ids':[]}):
                v={**c,**patch};self.assertFalse(executable(v));self.assertFalse(evaluation_stage({},v));self.assertFalse(model_alignment({},v)['aligned'])
    def test_spent_zone_owner_survives_replay(self):
        c,_,_,owners=evaluate('mm');again,_,_,_=evaluate('mm',owners=owners);self.assertEqual(again['key'],c['key']);self.assertEqual(again['stage'],'READY')
        blocked={x:'other-sweep' for x in owners};rejected,_,_,_=evaluate('mm',owners=blocked);self.assertFalse(executable(rejected))
        self.assertFalse(claim(owners,list(owners),'different'));self.assertTrue(claim(owners,list(owners),c['launch_id']))
    def test_ledger_persists_restart_and_account_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            a=InstitutionalAdapter(temp);ident=(1,'Demo','a','b');path,owners=a.ledger(ident,'BTCUSD');path.parent.mkdir();path.write_text(json.dumps(dict(version=1,owners={'x':'owner'})))
            _,saved=InstitutionalAdapter(temp).ledger(ident,'BTCUSD');self.assertEqual(saved,{'x':'owner'})
            _,different=InstitutionalAdapter(temp).ledger((2,'Demo','a','b'),'BTCUSD');self.assertEqual(different,{})
    def test_confirmed_pivot_no_future(self):
        bs=bars([4,5,6,9,7,6,5]);self.assertFalse([p for p in pivots(bs[:-1]) if p['i']==3]);p=pivots(bs)[0];self.assertEqual(p['known'],6);self.assertEqual(p['known_t'],bs[6]['end']);self.assertFalse(known([p],5))
    def test_gap_minimum_and_closed_body_invalidation(self):
        bs=bars([(10,10.2,9.8,10.1),(10.1,12,10,11.8),(12,12.4,11.8,12.1),(12,12.2,9.7,10.4),(10.4,10.5,9.8,10.0)])
        z=next(z for z in zones(bs,'5m',settings()) if z['kind']=='FVG' and z['d']==1 and z['t']==bs[0]['t']);self.assertEqual((z['lo'],z['hi']),(10.2,11.8));self.assertEqual(z['invalid_t'],bs[-1]['end']);self.assertEqual(z['touch_t'],bs[-2]['end'])
        mir=mirror(bs);zz=next(z for z in zones(mir,'5m',settings()) if z['kind']=='FVG' and z['d']==-1 and z['t']==bs[0]['t']);self.assertAlmostEqual(z['lo']+zz['hi'],220);self.assertEqual(zz['invalid_t'],z['invalid_t'])
    def test_utc_fixed_killzones(self):
        midnight=1800000000//86400*86400
        for offset in (0,7200,-18000):
            self.assertEqual(session_at(midnight+offset+7*3600,offset),'London');self.assertEqual(session_at(midnight+offset+12*3600+1800,offset),'New York');self.assertIsNone(session_at(midnight+offset+9*3600,offset))
        self.assertEqual(offset_seconds({'clock_delta':-7199.9},settings()),7200);self.assertIsNone(offset_seconds({'clock_delta':-7600},settings()))
    def test_session_pool_only_after_full_window(self):
        midnight=T//86400*86400;bs=bars([100]*74,midnight)
        self.assertFalse(session_pools(bs,71,0));self.assertEqual(session_pools(bs,72,0)[0]['kind'],'Asia low')
        self.assertFalse(session_pools(bs[:3]+bs[4:],72,0))
    def test_smt_positive_inverse_and_right_window(self):
        data,twin,cfg=fixture('wyckoff');bs=data['5m'];i=len(bs)-1;pp=pivots(bs)
        self.assertEqual(smt(bs,pp,i,bs[i]['l'],twin,False,1,cfg,bs[i]['end']),'confirmed')
        self.assertEqual(smt(bs,pp,i,bs[i]['l'],mirror(twin),True,1,cfg,bs[i]['end']),'confirmed')
        wrong=copy.deepcopy(twin);wrong[-1]['l']=98;self.assertEqual(smt(bs,pp,i,bs[i]['l'],wrong,False,1,cfg,bs[i]['end']),'not-confirmed')
        cfg['smt_window']=3;self.assertEqual(smt(bs,pp,i,bs[i]['l'],twin,False,1,cfg,bs[i]['end']),'pending')
    def test_suffix_and_inverse_mapping(self):
        c=settings();self.assertEqual(resolve_twin('BTCUSD.a',['BTCUSD.a','ETHUSD.pro'],c),('ETHUSD.pro',False));self.assertEqual(resolve_twin('EURUSD',['EURUSD','DXY.a'],c),('DXY.a',True));self.assertEqual(resolve_twin('XAUUSD',['XAGUSD.a','XAGUSD.b'],c),(None,False))
        c=settings({'twin_overrides':{'XAUUSD':{'symbol':'DXY.a','inverse':True}}});self.assertEqual(resolve_twin('XAUUSD',['XAGUSD','DXY.a'],c),('DXY.a',True))
    def test_config_additive(self):
        old=aurora.normalize_settings({'watchlist_mode':'focus','focus_symbol':'BTCUSD','sound':False});new=aurora.validate_patch({'institutional':{'enabled':['mm']}},old)
        self.assertEqual(new['institutional']['enabled'],['mm']);self.assertEqual({k:v for k,v in new.items() if k!='institutional'},{k:v for k,v in old.items() if k!='institutional'})
        with self.assertRaises(ValueError):aurora.validate_patch({'institutional':{'smt_mode':'always-pass'}},old)
    def test_management_tp1_bos_and_hard_exit(self):
        for d in (1,-1):
            p=dict(model='mm',symbol='BTCUSD',d=d,raw_quote_time=T,sl=98 if d==1 else 122,tp1=104 if d==1 else 116,stop_buffer=.1,sweepLevel=99 if d==1 else 121,zone={'lo':99,'hi':101} if d==1 else {'lo':119,'hi':121})
            pos=dict(price_open=100 if d==1 else 120,sl=p['sl'],tp=115 if d==1 else 105,price_current=105 if d==1 else 115)
            bs=bars([101,102,103,105,104,103,102,103,104,105,106]);bs=bs if d==1 else mirror(bs)
            s=advance(p,pos,bs,pivot_bars=1);self.assertGreaterEqual(s['trailStage'],2,s);self.assertGreater(d*(s['trailingSL']-pos['price_open']),0);self.assertEqual(s['broker_sl'],p['sl'])
            more=bars([(103,104,98,99)],bs[-1]['end']);more=more if d==1 else mirror(more)
            state=advance(p,pos,bs+more,s,pivot_bars=1);self.assertIn('CHoCH',state['hard_exit']);self.assertEqual(state['broker_sl'],p['sl'])
    def test_management_pre_tp1_distal_only_closed(self):
        p=dict(model='ifvg',symbol='BTCUSD',d=1,raw_quote_time=T,sl=97,tp1=110,stop_buffer=.1,sweepLevel=98,zone={'lo':99,'hi':101});pos=dict(price_open=102,sl=97,tp=120,price_current=102)
        bs=bars([(102,103,98,101),(101,102,98.2,98.9)]);a=advance(p,pos,bs[:1]);self.assertIsNone(a['hard_exit']);b=advance(p,pos,bs,a);self.assertIn('DISTAL',b['hard_exit'])


class ExecutionTests(unittest.TestCase):
    setUp=old_auto.AutoTests.setUp
    run_auto=old_auto.AutoTests.run_auto
    def data(self):
        cb=self.callback;self.callback=None
        try:s=old_auto.AutoTests.data(self)
        finally:self.callback=cb
        s['version']='3.2.0';r=s['symbols'][SYMBOL];m=r['summary']['models'][0];launch='sweep:1797076200:'+str(self.d)
        if self.model in RULES:
            m.update(key=self.model+':'+launch,checks=list(RULES[self.model])[:self.nchecks],institutional=True,launch_id=launch,poi_ids=['shared-zone'],gatekeeper=gate(True,True,True,True),context_zone={'id':'shared-zone','tf':'1H','kind':'OB','lo':self.ref-110 if self.d==1 else self.ref+80,'hi':self.ref-80 if self.d==1 else self.ref+110,'t':1797072000,'created':1797075600,'d':self.d},tp1=self.ref+self.d*100,sweepLevel=self.sl+self.d*1,stop_buffer=1,entryMode='retest',smtConfirmed=True,smtStatus='confirmed',smtTwinOnline=True,zone={'lo':self.sl+1 if self.d==1 else self.ref-1,'hi':self.ref+1 if self.d==1 else self.sl-1})
            m['context_zone'].update(t=m['signal_t']-7200,created=m['signal_t']-3600)
            # Updated fake scanner fixture includes the same source provenance
            # now required for all real institutional tickets. Old fixtures
            # without it are deliberately rejected by the new policy.
            t=m['signal_t'];pool=dict(id='1H:swing:fixture',tf='1H',scope='external',kind='Swing low' if self.d==1 else 'Swing high',level=self.sl+self.d*5,origin_t=t-7200,confirmed_t=t-3600,breach_t=t-600,breach_end=t-300)
            m['liquidity_sweep']={**pool,'direction':self.d,'extreme':m['sweepLevel'],'extreme_t':t-600,'reclaim_t':t-300,'reclaim_close':self.ref,'pools':[pool]}
            if self.model=='wyckoff':
                local={**pool,'id':'5m:range:fixture','tf':'5m','scope':'internal','kind':'Range floor' if self.d==1 else 'Range ceiling','level':self.sl+self.d*10}
                m['liquidity_sweep']['pools'].append(local);m['range_sweep_level']=local['level']
            m['target_reference']=dict(tf='5m' if self.model=='mm' else '1H',kind='Original consolidation' if self.model=='mm' else 'Swing high' if self.d==1 else 'Swing low',scope='structural' if self.model=='mm' else 'external',p=self.tp,origin_t=t-7200,confirmed_t=t-3600)
            if self.model=='mm':m['ocTarget']=self.tp
            m['stop_anchor']=m['sweepLevel'];m.update(confirmation_t=t-300,confirmation_level=self.ref-self.d,confirmation_close=self.ref)

        return cb(s) if cb else s
    def select(self,m,d=1):
        self.model=m;self.d=d;self.nchecks=len(RULES[m]);self.ref=self.mt.tick.ask if d==1 else self.mt.tick.bid;self.sl=self.ref-d*100;self.tp=self.ref+d*200
    def test_all_three_auto_entry_through_existing_sender(self):
        for m in NAMES:
            with self.subTest(model=m):
                # Distinct fake account runtime/receipts for each model.
                if m!='mm':self.setUp()
                self.select(m);rc,r=self.run_auto();self.assertEqual(rc,0,r);self.assertEqual(len(self.mt.sends),1,r);self.assertEqual(self.mt.sends[0]['volume'],.01);self.assertEqual(r['attempts'][0]['ticket']['model'],m);self.assertEqual(r['attempts'][0]['reconciliation']['status'],'OPEN_PROTECTED')
    def test_short_new_model_auto(self):self.select('ifvg',-1);rc,r=self.run_auto();self.assertEqual(rc,0,r);self.assertEqual(self.mt.sends[0]['type'],1)
    def test_60_percent_does_not_authorize(self):self.select('ifvg');self.nchecks=4;self.run_auto();self.assertFalse(self.mt.sends)
    def test_offline_smt_blocks_auto(self):
        self.select('wyckoff');self.callback=lambda s:self.change(s,smtTwinOnline=False);self.run_auto();self.assertFalse(self.mt.sends)
    def change(self,s,**kwargs):s['symbols'][SYMBOL]['summary']['models'][0].update(kwargs);return s
    def test_mandatory_filter_fails_before_send(self):
        self.select('mm');self.callback=lambda s:self.change(s,gatekeeper=gate(True,True,True,False)) if self.calls>=3 else s;self.run_auto();self.assertFalse(self.mt.sends)
    def test_cross_model_spent_launch_and_restart(self):
        self.select('mm');self.run_auto();self.mt.close();self.select('ifvg');self.run_auto(2);self.assertEqual(len(self.mt.sends),1)
    def test_old_scanner_cannot_authorize_new_model(self):
        self.select('ifvg');self.callback=lambda s:{**s,'version':'3.1.9'};self.run_auto();self.assertFalse(self.mt.sends)
    def test_real_account_protection(self):self.select('wyckoff');self.mt.a.trade_mode=2;self.run_auto();self.assertFalse(self.mt.sends)
    def test_risk_and_quote_guard_retained(self):self.select('mm');self.mt.factor=100;self.run_auto();self.assertFalse(self.mt.sends)
    def test_actual_quote_discount_guard(self):self.select('mm');self.callback=lambda s:self.change(s,discount_limit=self.ref-.01);self.run_auto();self.assertFalse(self.mt.sends)

if __name__=='__main__':unittest.main()
