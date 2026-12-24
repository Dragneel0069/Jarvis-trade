"""Synthetic checks for the 4H/1H context and M5 entry. No replay or terminal."""
import json
import pytest
from safety import broker
import mtf_liquidity_sd as mtf
from demo_signals import complete
from signals import defaults, load_preferences


def bars(length, period, end):
    return [dict(t=t,end=t+period,o=100,h=101,l=99.5,c=100,v=10)
            for t in range(end-period*length,end,period)]


def market(direction=1):
    candles=bars(52,300,52*14400)
    candles[-7].update(h=102)
    candles[-2].update(o=100,h=100.8,l=97,c=100.2)
    candles[-1].update(o=100.1,h=103,l=99.9,c=102.8)
    if direction==-1:
        for b in candles:
            o,h,l,c=(b[k] for k in ("o","h","l","c"))
            b.update(o=200-o,h=200-l,l=200-h,c=200-c)
    return {"5m":candles, "1H":bars(60,3600,52*14400), "4H":bars(52,14400,52*14400)}


@pytest.mark.parametrize("direction",[1,-1])
@pytest.mark.parametrize("tf",["1H","4H"])
def test_later_m5_confirmation_uses_prior_context_and_starts_at_four_r(monkeypatch,direction,tf):
    data=market(direction)
    sweep, confirm = data["5m"][-2:]
    bias_price=98 if direction==1 else 102
    lo,hi=(97.5,99) if direction==1 else (101,102.5)
    zone=mtf.Poi("4H",direction,lo,hi,70,data["5m"][0]["t"]-300)
    pool=mtf.Pool(tf,direction,bias_price,data["5m"][0]["t"]-600,
                  data["5m"][0]["t"]-300,"SWING")
    asof=[]
    def context(h1,h4):
        asof.append((h1[-1]["end"],h4[-1]["end"]))
        if h1[-1]["end"] > sweep["t"]:
            return direction,[zone],[]
        return direction,[zone],[pool]
    monkeypatch.setattr(mtf,"map_context",context)
    card=mtf.scan(data)
    assert any(max(t)<=sweep["t"] for t in asof)
    assert card["stage"] == "READY",card
    assert card["tf"]==5 and card["d"]==direction and card["signal_t"]==confirm["end"]
    assert abs(card["tp"]-card["entry"])==pytest.approx(4*abs(card["entry"]-card["sl"]))
    assert direction*((sweep["l"] if direction==1 else sweep["h"])-card["sl"])>0
    assert not complete(mtf.scan(dict(data, **{"5m": data["5m"][:-1]})))
    assert mtf.live({},data,{"raw_time":confirm["end"]+301})["stage"]=="EXPIRED"
    confirm["l" if direction==1 else "h"]=96 if direction==1 else 104
    assert mtf.scan(data)["stage"] != "READY"


def test_opposing_liquidity_with_less_than_one_and_a_half_r_blocks(monkeypatch):
    data=market()
    origin=data["5m"][0]["t"]-600
    zone=mtf.Poi("4H",1,97.5,99,70,origin)
    pools=[mtf.Pool("1H",1,98,origin,origin,"EQL"),mtf.Pool("4H",-1,105,origin,origin,"EQH")]
    monkeypatch.setattr(mtf,"map_context",lambda h1,h4:(1,[zone],pools))
    assert mtf.scan(data)["stage"] != "READY"
    assert "less than 1.5R" in mtf.scan(data)["reason"]


def test_existing_controls_migrate_and_keep_existing_choices(tmp_path):
    config=defaults()
    config["models"].pop(mtf.MODEL)
    config["models"]["jarvis4"]["auto"]=False
    file=tmp_path/"signal-settings.json"
    file.write_text(json.dumps(config))
    enabled=load_preferences(file)["models"]
    assert enabled[mtf.MODEL]["auto"]
    assert not enabled["jarvis4"]["auto"]

def test_shared_timeframe_and_confirmed_local_sweep_only_inside_htf_poi():
    from mtf_liquidity_sd import entry_minutes, local_sweep, Poi
    zone=Poi("1H",1,97,99,75,0)
    confirmed=dict(kind="L",p=98,t=60,known=180)
    candle=dict(t=240,end=300,o=98.2,c=98.5,h=98.7,l=97.6)
    earlier=dict(t=180,end=240,o=98.2,c=98.2,h=98.7,l=98.01)
    assert entry_minutes("XAUUSD")==5
    assert entry_minutes("EURUSD")==5
    assert local_sweep([confirmed],[earlier,candle],zone,1).price==98
    assert local_sweep([dict(confirmed,known=300)],[earlier,candle],zone,1) is None
    assert local_sweep([dict(confirmed,p=100)],[earlier,candle],zone,1) is None
    assert local_sweep([confirmed],[dict(earlier,l=97.9),candle],zone,1) is None
