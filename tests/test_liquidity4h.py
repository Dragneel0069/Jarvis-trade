import pytest
from liquidity4h import scan, RULES, replay
from demo_signals import complete


def fixture(d, later=False, invalidate=False):
    def bar(t,lo,hi,c,duration=900):
        def price(v):return round(200+d*v*.01,3)
        return dict(t=t,end=t+duration,o=price(c),h=max(price(hi),price(lo)),l=min(price(hi),price(lo)),c=price(c))
    h4=[bar(i*14400,35,85,50,14400) for i in range(18)]
    h4[5]=bar(5*14400,30,90,50,14400)
    m=[bar(i*900,45,60,50) for i in range(160)]
    for low,high,c in [(25,45,36),(36,50,45),(42,65,56),(40,58,46),(38,48,41),(40,55,50),(49,69,66)]:
        for _ in range(2):m.append(bar(len(m)*900,low,high,c))
    m.append(bar(len(m)*900,23 if invalidate else 34,66,36 if later else 48))
    if later:m.append(bar(len(m)*900,33,53,49))
    return h4,m


@pytest.mark.parametrize('d',[1,-1])
@pytest.mark.parametrize('later',[False,True])
def test_sequence(d,later):
    h4,m=fixture(d,later)
    q=dict(raw_time=m[-1]['end']+1,spread=.003,ask=m[-1]['c']+.003,bid=m[-1]['c'],min_tick=.001)
    v=scan('GBPJPY',h4,m,q)
    assert complete(v) and v['d']==d and v['tf']==15
    assert v['guideLevels']['Internal HL' if d==1 else 'Internal LH']==200+d*.38
    assert v['tp']==pytest.approx(v['entry']+4*(v['entry']-v['sl']))
    assert d*(v['guideLevels']['Second wick']-v['sl'])>0
    assert scan('GBPJPY',h4,m,dict(q,raw_time=q['raw_time']+400))['stage']=='EXPIRED'
    assert not complete(scan('GBPJPY',h4,m,dict(q,spread=.12)))
    assert not complete(scan('GBPJPY',h4,m[:-1],q))
    if later:assert scan('GBPJPY',h4,m[:-1],q)['checks']==list(RULES[:4])


@pytest.mark.parametrize('d',[1,-1])
def test_invalidation(d):
    h4,m=fixture(d,False,True)
    assert list(replay('GBPJPY',h4,m))[-1][1] is None
    m.append(dict(t=m[-1]['end'],end=m[-1]['end']+900,h=201 if d==1 else 199.6,l=200.4 if d==1 else 199,c=200))
    u=list(replay('GBPJPY',h4,m))[-1][1]
    assert u['n']==1 and u['d']==-d

@pytest.mark.parametrize('d',[1,-1])
def test_expanding_wick_and_lock(d):
    h,m=fixture(d)
    key='l' if d==1 else 'h'
    m[161][key]=200+d*.21
    u=list(replay('GBPJPY',h,m))[-1][1]
    assert u['outer']==200+d*.21 and u['n']==5 and u['broken']<u['sweep']+900
    m[-1][key]=200+d*.20
    assert list(replay('GBPJPY',h,m))[-1][1] is None


def test_old_pivot_persists_and_spent_is_not_reused(tmp_path):
    from liquidity4h import History
    h,m=fixture(1)
    h[5]['l']=200.28
    h[8]['l']=200.33
    hist=History(tmp_path/'a.json')
    hist.update(h[:10])
    hist=History(hist.path)
    hist.update(h[7:])
    assert hist.bars==h
    u=list(replay('GBPJPY',hist.bars,m))[-1][1]
    assert u['level']==200.28
    h[9]['l']=200.26
    assert list(replay('GBPJPY',h,m[160:]))[-1][1] is None


def test_december_replay():
    from pathlib import Path
    import numpy as np
    root=Path(__file__).resolve().parents[1]/'backtests'
    if not (root/'ds2GBPJPY15.npy').exists():pytest.skip('local Elefin history unavailable')
    def read(tf,secs):
        return [dict(t=int(x[0]),end=int(x[0])+secs,h=float(x[2]),l=float(x[3]),c=float(x[4])) for x in np.load(root/f'ds2GBPJPY{tf}.npy') if int(x[0])+secs<=int(np.datetime64('2026-12-09T23:00:00','s').astype(int))][-500:]
    h,m=read(16388,14400),read(15,900)
    u=list(replay('GBPJPY',h,m))[-1][1]
    assert u['n']==5 and u['d']==-1
    assert (u['level'],u['outer'],u['internal'],u['tip'])==(210.405,210.572,210.325,210.331)
    q=dict(raw_time=m[-1]['end']+1,ask=210.354,bid=210.319,spread=.035,min_tick=.001)
    assert scan('GBPJPY',h,m,q)['stage']=='REVIEW'

@pytest.mark.parametrize("symbol,asset,digits,tick,unit", [
    ("GBPUSD.a","forex",5,.00001,.0001), ("USDJPY","forex",3,.001,.01),
    ("XAUUSD","gold",2,.01,.01), ("BTCUSD","crypto",2,.01,.01),
    ("NEWUSD","crypto",4,.0005,.0005),
])
def test_live_scope(tmp_path,symbol,asset,digits,tick,unit):
    from liquidity4h import live, price_unit
    h,m=fixture(1)
    q=dict(raw_time=m[-1]["end"], spread=.003, ask=m[-1]["c"]+.003,
           bid=m[-1]["c"], asset_class=asset, digits=digits, min_tick=tick)
    assert price_unit(symbol,q)==unit
    item={}
    bars={"4H":h,"15m":m}
    assert complete(live(item,tmp_path,symbol,bars,q))
    assert live(item,tmp_path,symbol,bars,dict(q,spread=.12))["stage"]=="REVIEW"
    assert live(item,tmp_path,symbol,bars,dict(q,min_tick=0))["stage"]=="WAIT"
