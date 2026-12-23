import sys,time,json
from pathlib import Path
import numpy as np, MetaTrader5 as mt
here=Path(__file__).resolve().parent
sys.path.insert(0,str(here.parent/'core'))
from markets import classify_symbol
cfg=json.loads((here.parent/'data/scanner.json').read_text())
assert mt.initialize()
try:
 a=mt.account_info()
 assert a.trade_mode==mt.ACCOUNT_TRADE_MODE_DEMO and a.currency=='USD'
 offset=round((mt.symbol_info_tick('BTCUSD').time-time.time())/900)*900
 print('offset',offset)
 assets={}
 for s in mt.symbols_get():
    if not s.visible: continue
    assert mt.account_info().login==a.login
    profile=classify_symbol(s,cfg.get('asset_overrides',{}).get(s.name))
    assets[s.name]=dict(profile=profile,size=s.trade_contract_size,lot=s.volume_min,point=s.point,profit=s.currency_profit,mode=s.trade_mode)
    out={}
    for tf,N,n in [('1m',60000,'M1'),('5m',20000,'M5'),('15m',5000,'M15'),('1H',1800,'H1'),('4H',900,'H4'),('Daily',600,'D1')]:
        rates=mt.copy_rates_from_pos(s.name,getattr(mt,'TIMEFRAME_'+n),0,N)
        assert rates is not None and len(rates)>100 and np.all(np.diff(rates['time'])>0)
        out[tf]=rates
    np.savez(here/(s.name+'.npz'),**out)
    print(s.name, [len(x) for x in out.values()],profile['review_required'],np.median(out['1m']['spread']),flush=True)
 (here/'meta.json').write_text(json.dumps(dict(offset=offset,assets=assets,settings=cfg['institutional'])))
finally:mt.shutdown()
