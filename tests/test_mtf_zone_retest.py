import pytest
from mtf_zone_retest import Poi, entry_sequence, map_zones


def candles(rows, side):
    for i,(o,h,l,c) in enumerate(rows):
        if side==1:
            o,h,l,c=200-o,200-l,200-h,200-c
        yield dict(t=i*300,end=(i+1)*300,o=o,h=h,l=l,c=c,v=100)


@pytest.mark.parametrize("side",[-1,1])
@pytest.mark.parametrize("path,rows,event",[
    ("Sweep reclaim",[(97,103,96,102),(102,104,100,103),(103,103,96,97),(97,98,93,94)],"BOS"),
    ("Sweep reclaim",[(97,103,96,97),(97,98,93,94)],"CHoCH"),
    ("Second mitigation",[(97,100,96,97),(97,98,94,95),(95,100,92,93)],None),
    ("BOS after mitigation",[(97,100,96,97),(97,98,94,95)],"BOS"),
    ("CHoCH after mitigation",[(97,100,96,97),(97,98,94,95)],"CHoCH"),
])
def test_three_mirrored_entries(side,path,rows,event):
    zone=Poi("15m",99,101,side,0,0,True)
    bars=list(candles(rows,side))
    detected={bars[-1]["end"]:dict(type=event,d=side,level=96 if side==-1 else 104)} if event else {}
    actual,bar,extreme,first,_=entry_sequence(zone,bars,detected,aligned=True)
    assert actual==path and bar==bars[-1] and first==300
    assert side*(extreme-(101 if side==-1 else 99))<=0


@pytest.mark.parametrize("side",[-1,1])
def test_no_same_candle_structure_confirmation(side):
    zone=Poi("1H",99,101,side,0,0)
    bars=list(candles([(97,100,96,97)],side))
    assert entry_sequence(zone,bars,{300:dict(type="BOS",d=side,level=97)})[1] is None


@pytest.mark.parametrize("side",[-1,1])
def test_mitigation_requires_a_full_departure(side):
    zone=Poi("15m",99,101,side,0,0)
    bars=list(candles([(97,100,96,97),(97,100,95,96)],side))
    assert entry_sequence(zone,bars,{})[1] is None


@pytest.mark.parametrize("side",[-1,1])
def test_refreshed_visit_can_confirm_after_old_sequence(side):
    zone=Poi("15m",99,101,side,0,0)
    bars=list(candles([(97,103,96,97),(97,98,95,96),(96,103,94,95),(95,98,92,93)],side))
    path,bar,_,first,_=entry_sequence(zone,bars,{t:dict(type="BOS",d=side,level=96) for t in (600,1200)})
    assert path=="Sweep reclaim" and bar["end"]==1200 and first==900


@pytest.mark.parametrize("side",[-1,1])
@pytest.mark.parametrize("dual",[True,False])
def test_independent_source_zones_single_signal(monkeypatch,side,dual):
    import mtf_zone_retest as mtf
    bars=list(candles([(97,98,94,95)]*32+[(97,103,96,97),(97,98,93,94)],side))
    monkeypatch.setattr(mtf,"structure",lambda b:dict(events=[dict(t=bars[-1]["end"],type="BOS",d=side,level=96)]))
    def mapped(_,tf):
        offset=0 if tf=="15m" else -side*(1 if dual else 10)
        return [Poi(tf,99+offset,101+offset,side,0,0)]
    monkeypatch.setattr(mtf,"map_zones",mapped)
    card=mtf.scan({tf:bars for tf in ["1H","15m","5m"]},.01,hourly_bias=side)
    assert card["stage"]=="READY" and card["zone"]["tf"]=="15m"
    sources=card["poiSources"]
    assert sources["1H"]["lo"]!=sources["15m"]["lo"]
    assert sources["15m"]["path"]=="Sweep reclaim"
    assert (sources["1H"]["phase"]=="confirmed")==dual
    assert card["rr"]==4

@pytest.mark.parametrize("side",[-1,1])
def test_refined_filters(side):
    zone=Poi("15m",99,101,side,0,0)
    def run(rows,events=None,aligned=False):
        return entry_sequence(zone,list(candles(rows,side)),events or {},aligned=aligned)[1]
    ev=dict(d=side,type="BOS",level=96)
    sweep=[(97,103,96,97)]
    assert run(sweep,{300:ev},True) is None
    assert run(sweep+[(97,98,92,93)],{600:dict(ev,d=-side)}) is None
    assert run(sweep+[(97,98,92,93)]*25,{7800:ev}) is None
    rejection=[(97,100,96,97),(97,98,94,95)]
    assert run(rejection,{600:ev}) is None
    assert run(rejection,{600:ev},True)
    assert run(rejection+[(95,100,93,94)]) is None
    assert run(rejection+[(93,100,92,93.5)]) is None
    assert run(rejection+[(95,100,92,93)])


@pytest.mark.parametrize("side",[-1,1])
@pytest.mark.parametrize("agreement",[-1,0,1])
def test_structure_path_needs_both_closed_trends(monkeypatch,side,agreement):
    import mtf_zone_retest as mtf
    bars=list(candles([(97,98,94,95)]*32+[(97,100,96,97),(97,98,93,94)],side))
    t=bars[-1]["end"]
    def detect(series):
        if series is bars:
            return dict(events=[dict(t=t,type="CHoCH",d=side,level=96)])
        assert series[-1]["end"]==t
        return dict(d=side*agreement)
    monkeypatch.setattr(mtf,"structure",detect)
    monkeypatch.setattr(mtf,"map_zones",lambda b,tf:[Poi(tf,99,101,side,0,0)])
    data={tf:bars for tf in ["5m","15m","1H"]}
    data["4H"]=[dict(end=t),dict(end=t+14400)]
    card=mtf.scan(data,.01,hourly_bias=side)
    assert (card["stage"]=="READY")== (agreement==1)
    assert card["structureAligned"] == (agreement==1)
