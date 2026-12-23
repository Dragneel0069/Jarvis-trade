"""Offline regression with real historical bars and an in-memory mock terminal only."""
import json
from pathlib import Path

import numpy as np
import pytest
from test_session import make, snapshot
import demo_signals
import engine

ARCHIVE = Path(__file__).resolve().parents[1] / "research_dec"


def cases():
    for file in sorted(ARCHIVE.glob("*.smc")):
        for model, t, side, sl, tp, *_ in json.loads(file.read_text()):
            if model == "course4h":
                yield file.stem, t, side, sl, tp


def replay(symbol, t, asset):
    def window(tf):
        data = history[tf]
        step = engine.TF[tf]
        return [dict(t=ts, end=ts+step, o=o, h=h, l=l, c=c, v=v, sp=sp*asset["point"])
                for ts,o,h,l,c,v,sp,_ in data[data["time"]+step<=t][-500:].tolist()]

    with np.load(ARCHIVE / (symbol+".npz")) as history:
        h4, m15 = window("4H"), window("15m")
        m1 = history["1m"]
        bar = m1[m1["time"]==t][0]
    last = m15[-1]
    quote = dict(asset["profile"], raw_time=t, bid=last["c"], ask=last["c"]+last["sp"],
                 spread=last["sp"], demo_stop_advisory=True, trade_mode=asset["mode"])
    card = engine.three(engine.structure(h4),engine.structure(m15),m15,quote,t)
    bid = float(bar["open"])
    ask = bid + int(bar["spread"])*asset["point"]
    return card, dict(quote, bid=bid, ask=ask, spread=ask-bid)


@pytest.mark.parametrize("symbol,t,side,sl,tp", list(cases()))
def test_archived_entry(tmp_path,symbol,t,side,sl,tp):
    asset = json.loads((ARCHIVE/"meta.json").read_text())["assets"][symbol]
    card, quote = replay(symbol,t,asset)
    assert (card["stage"],card["d"],card["sl"],card["tp"]) == ("READY",side,sl,tp)
    assert demo_signals.complete(card)
    wide = quote["spread"] > .5 * abs(card["entry"]-sl) + 1e-10
    assert wide == (symbol=="SOLUSD")
    demo_request = None
    for real in (False,True):
        folder = tmp_path / ("real_mock" if real else "demo_mock")
        folder.mkdir()
        s,m = make(folder,real)
        try:
            m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = m.a.margin_mode = 2
            s.arm = not real
            m.tick.bid,m.tick.ask,m.tick.time = quote["bid"],quote["ask"],t
            m.meta.trade_tick_size = asset["profile"]["min_tick"]
            m.meta.point = asset["point"]
            st = snapshot(m,symbol)
            row = st["symbols"][symbol]
            row["quote"].update(quote)
            row["summary"]["models"] = [card.copy()]
            s.process(st)
            if not real:
                if wide:
                    assert not m.sends and "spread" in s.status.lower(),s.status
                    continue
                assert len(m.sends)==1,s.status
                demo_request=m.sends[0]
                assert demo_request["volume"]==m.meta.volume_min
                # The gateway rounds outward again on the broker grid.
                from safety import broker
                rounded=broker.round_tick(sl,m.meta.trade_tick_size,side==-1)
                assert demo_request["sl"]==rounded
                assert abs(rounded-sl)<=m.meta.trade_tick_size+1e-10
                price = m.tick.ask if side==1 else m.tick.bid
                assert demo_request["tp"]==pytest.approx(price+4*(price-rounded),abs=m.meta.trade_tick_size)
                s.process(st)
                assert len(m.sends)==1
            else:
                assert not m.sends
                if wide:
                    continue
                demo_signals.issue_attention(s,st)
                offer=s.manual_cards[symbol]["course4h"]
                assert (offer["sl"],offer["tp"])==(demo_request["sl"],demo_request["tp"])
                s.manual_queue.append(dict(id=offer["id"],offer=s.manual_offers[offer["id"]],
                                           sl=offer["sl"],tp=offer["tp"]))
                s.process(st)
                assert len(m.sends)==1
                for field in ("sl","tp","volume","type","symbol"):
                    assert m.sends[0][field] == demo_request[field]
        finally:
            s.db.close()
