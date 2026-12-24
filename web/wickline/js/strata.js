// Strata integration. Native Wickline feeds use wall-clock seconds for the
// chart and UTC seconds for replay, comparisons and scripts.
import { aggregateUtc } from './timeframes.js';

const intervalId = (tf) => tf.id === '1D' ? '1d' : tf.id;
const clock = (iso) => Date.parse(iso.length === 10 ? iso + 'T00:00:00Z' : iso + 'Z') / 1000;

async function read(path, options) {
  const response = await fetch(path, options);
  const data = await response.json().catch(() => null);
  if (!response.ok || !data) throw new Error(data?.error || 'Chart data unavailable. Retry the chart.');
  return data;
}

let catalog;
const runIntervals = new Map();
export function strataTimeframe(full, tf) {
  return runIntervals.get(full) || tf.id;
}

export function instruments(refresh=false) {
  if (refresh) catalog=null;
  return catalog ??= read('/api/live/catalog').then(data =>
    data.instruments.map(i=>({...i,workspace:data.workspace}))
  ).catch(error=>{catalog=null;throw error;});
}

export function strataInterval(tf) {
  if (tf.daily) return '1d';
  for (const [seconds, interval] of [[14400,'4h'],[3600,'1h'],[900,'15m'],[300,'5m']]) {
    if (tf.sec % seconds === 0) return interval;
  }
  return '1m';
}

function bar(t, open, high, low, close, volume, offset) {
  const time = clock(t);
  return { time, utcTime: time - offset, open, high, low, close, volume: volume ?? 0 };
}

function marker(fill) {
  const buy = fill.side === 'Buy';
  const leg = fill.right ? ' ' + fill.strike + ' ' + fill.right : '';
  return {
    time: clock(fill.t), position: buy ? 'belowBar' : 'aboveBar',
    shape: buy ? 'arrowUp' : 'arrowDown', color: buy ? '#18aa88' : '#ed6572',
    text: fill.right || (buy ? 'B' : 'S'),
    detail: fill.side + leg + ' @ ' + Number(fill.price.toFixed(6)),
  };
}

export class StrataFeed {
  constructor(ticker, tf) {
    [this.symbol, this.run] = ticker.split('@');
    this.tf = tf;
    this.canLoadMore = false;
    this.controller = new AbortController();
  }

  async loadInitial() {
    if (this.run) return this.loadRun();
    const meta = (await instruments()).find((i) => i.symbol === this.symbol);
    if (!meta) throw new Error('Market unavailable. Check the MT5 connection or choose a Kraken pair.');
    this.workspace=meta.workspace;
    this.interval = strataInterval(this.tf);
    return this.loadMarket();
  }

  async loadRun() {
    const sid = localStorage.strataId;
    if (!/^[a-f0-9]{32}$/.test(this.run) || !sid) throw new Error('Open this run from Jarvis Strategy Lab.');
    const data = await read('/api/run/' + this.run + '/wickline', {
      headers: { 'X-Workspace': sid }, signal: this.controller.signal,
    });
    if (data.symbol !== this.symbol) throw new Error('Symbol mismatch. Reopen the run in Jarvis.');
    if (data.interval !== intervalId(this.tf)) {
      throw new Error('This backtest uses ' + data.interval + ' bars. Restore that interval or select a live market.');
    }
    runIntervals.set('STRATA:' + this.symbol + '@' + this.run, this.tf.id);
    this.strataMarkers = data.fills.map(marker);
    this.fillsAt = new Map();
    for (const {time, detail} of this.strataMarkers) {
      const prior = this.fillsAt.get(time);
      this.fillsAt.set(time, prior ? prior + ' · ' + detail : detail);
    }
    return {
      bars: data.bars.map((r) => bar(...r, data.offset)),
      meta: {
        symbol: data.symbol, name: data.strategy.toUpperCase() + ' · ' + data.source,
        type: data.market === 'Crypto' ? 'crypto' : 'stock',
        exchange: 'Elefin replay', precision: data.market === 'Forex' ? 5 : 2,
        tzOffset: data.offset, currency: ['NIFTY', 'NSE'].includes(data.market) ? 'INR' : 'USD',
      },
    };
  }

  async loadMarket() {
    const query = new URLSearchParams({symbol: this.symbol, interval: this.interval});
    const data = await read('/api/live/candles?' + query, {
      headers:{'X-Workspace':this.workspace||''}, signal:this.controller.signal
    });
    if (data.symbol !== this.symbol || data.interval !== this.interval) throw new Error('Chart feed mismatch.');
    const crypto = data.market === 'Crypto';
    const offset = 0;
    let bars = data.candles.map(c=>bar(c.t,c.o,c.h,c.l,c.c,c.v,offset));
    if (intervalId(this.tf) !== data.interval) bars=aggregateUtc(bars,this.tf);
    this.status = data.is_live ? 'polling' : 'STALE';
    return { bars, meta: {
      symbol: data.label, name: data.label, precision:data.decimals, currency:data.currency,
      exchange: data.source, tzOffset:offset, type: crypto ? 'crypto' : 'stock',
    }};
  }

  async loadOlder() { return []; }

  subscribe(cb) {
    cb.status(this.run ? 'Backtest' : this.status);
    if (this.run) return;
    const signal = this.controller.signal;
    const poll = async () => {
      try {
        const {bars} = await this.loadMarket();
        if (!signal.aborted) { cb.bars(bars); cb.status(this.status); }
      } catch {
        if (!signal.aborted) cb.status('reconnecting');
      }
      if (!signal.aborted) this.timer = setTimeout(poll, 15000);
    };
    this.timer = setTimeout(poll, 15000);
  }

  close() {
    this.controller.abort();
    clearTimeout(this.timer);
  }
}

// Only public market symbols participate in alerts and watchlist polling.
// Run IDs never go to an exchange or a quote provider.
export function watchStrata(stream, tickers, generation) {
  for (const ticker of tickers.filter((t) => !t.includes('@'))) {
    const feed = new StrataFeed(ticker, {id:'1D', daily:true});
    stream.unsubs.push(() => feed.close());
    const update = (bars) => {
      if (stream.gen !== generation || !bars.length) return;
      stream.emit('STRATA:' + ticker, bars.at(-1).close, bars.at(-2)?.close);
    };
    feed.loadInitial().then(({bars}) => {
      if (stream.gen !== generation) return;
      update(bars);
      feed.subscribe({bars:update, status:() => {}});
    }).catch(() => {});
  }
}

export async function strataSearch(query) {
  const q = query.toUpperCase().replace(/^STRATA:/, '');
  return (await instruments()).filter((i) => (i.symbol + ' ' + i.label).toUpperCase().includes(q))
    .map((i) => ({
      full:'STRATA:' + i.symbol, ticker:i.label, name:i.group+' · '+i.label, exchange:i.group, type:i.market, precision:i.decimals, sector:i.group,
      category: i.market === 'Crypto' ? 'crypto' : i.market === 'Forex' ? 'forex'
        : i.symbol.endsWith('NIFTY') ? 'indices' : 'stocks',
    }));
}

let markets=[];
const picker=()=>document.getElementById('strata-market');
const provider=()=>document.getElementById('chart-source');
function options(source) {
  const items=markets.filter(i=>i.symbol.startsWith(source+'_'));
  picker().replaceChildren(...items.map(i=>new Option(i.label,'STRATA:'+i.symbol)));
  return items;
}

export async function setupStrata(getView) {
  picker().onchange=()=>getView()?.setSymbol(picker().value);
  let request=0;
  const refresh=document.getElementById('refreshMarkets');
  async function load(switching=false) {
    const source=provider().value, id=++request;
    const active=getView();
    const oldMarket=active?.state.symbol.split(':')[1];
    if(oldMarket && !oldMarket.includes('@'))localStorage['jarvisMarket_'+oldMarket.split('_')[0]]=oldMarket;
    const original=active?.state.symbol;
    refresh.disabled=picker().disabled=true;
    localStorage.jarvisChartSource=source;
    try {
      const rows=await instruments(true);
      if(id!==request || active!==getView() || original!==active?.state.symbol)return;
      markets=rows;
      const items=options(source);
      if(!switching && original && !original.endsWith('_UNAVAILABLE')){
        syncStrata(active);
        if(!original.includes('@') && items.some(i=>'STRATA:'+i.symbol===original))active.load();
        return;
      }
      const remembered=localStorage['jarvisMarket_'+source];
      const target=items.find(i=>i.symbol===remembered)?.symbol || items[0]?.symbol || source+'_UNAVAILABLE';
      const view=getView();
      if(view.state.symbol==='STRATA:'+target)view.load();
      else view.setSymbol('STRATA:'+target);
    } catch {
      if(id!==request || !getView())return;
      syncStrata(getView());
      document.getElementById('strata-context').textContent='Markets unavailable';
    }finally{if(id===request)refresh.disabled=picker().disabled=false;}
  }
  provider().onchange=()=>load(true);
  refresh.onclick=()=>load();
  setInterval(()=>{
    const view=getView();
    if(view && !view.state.symbol.includes('@') && !refresh.disabled &&
       (!picker().value || !view.feed))load();
  },15000);
  if(getView()?.state.symbol.endsWith('_UNAVAILABLE'))return load();
  try {
    const rows=await instruments();
    if(request)return;
    markets=rows;
    if(getView())syncStrata(getView());
  }catch{picker().replaceChildren(new Option('Markets unavailable',''));}
}

export function syncStrata(view) {
  const full=view.state.symbol;
  const run=full.includes('@');
  const source=full.startsWith('STRATA:KRAKEN_')?'KRAKEN':'ELEFIN';
  provider().value=source;
  const items=options(source);
  if(run)picker().add(new Option(view.ticker.split('@')[0]+' · Replay',full));
  else if(!items.length)picker().add(new Option('Disconnected',''));
  else if(!items.some(i=>'STRATA:'+i.symbol===full))picker().add(new Option('Choose instrument',''));
  picker().value=run||items.some(i=>'STRATA:'+i.symbol===full)?full:'';
  document.getElementById('strata-context').textContent=run?'Elefin replay · simulated fills':
    !view.feed?'':(view.meta.exchange+' · UTC · 15s refresh');
}
