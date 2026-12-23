import MetaTrader5 as m,numpy as np
from pathlib import Path
assert m.initialize(timeout=5000) and m.account_info().server=='Elefin-Demo'
for s in 'XAUUSD BTCUSD GBPJPY EURUSD GBPUSD USDJPY'.split():
 a=m.copy_rates_from_pos(s,5,1,99000)
 if a is None: print(m.last_error());continue
 print(s,len(a),a['time'][[0,-1]].astype('datetime64[s]'),np.percentile(a['spread'],[0,50,90,99]),a['spread'][-1])
 np.save(Path(__file__).parent/(s+'.npy'),a)
m.shutdown()
