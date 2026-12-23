'use strict';
// Focused behavior checks for Aurora's evidence queue and contextual warnings.
// Uses the application's real scanner controller with a parsed DOM and fake feed.
// It does not perform native browser layout, MT5 calls, or IndexedDB operations.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const sourcePath=process.argv[2]?path.resolve(process.argv[2]):path.resolve(__dirname,'..','SMT_Trading_Journal.html');
const root=path.dirname(sourcePath),checksDir=path.join(root,'checks');
const {environment}=require(path.join(checksDir,'guide_dom.cjs'));
const source=fs.readFileSync(sourcePath,'utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const {document,elements,Option}=environment(source);
const CHECKS={
 five:['5m CHoCH confirmed','Separate 5m BOS confirmed','BOS impulse-extreme candle mapped','Origin OB retested','1m sweep with reclaim confirmed','Later directional 1m close outside OB'],
 course15:['15m directional BOS / range mapped','Zone edge in correct half of dealing range','Origin candle swept and reclaimed local liquidity','Post-BOS approach liquidity taken','Price reached zone edge'],
 course4h:['4H direction and origin zone mapped','4H zone touched by 15m price','15m market shift after HTF touch','15m sweep after market shift','Return to shift-origin zone'],
 flip:['15m direction and origin POI mapped','First sweep at 15m POI','Intervening reaction pivot (flip proxy)','Second sweep of first extreme','Aligned 5m market shift after second sweep','Return to shift-origin proxy zone'],
 volume:['5m directional BOS','BOS relative tick volume 1.80x','Directional displacement','No OB retracement required','Limited extension from BOS']
};
const clone=v=>JSON.parse(JSON.stringify(v));
const base=JSON.parse(fs.readFileSync(path.join(checksDir,'ui_fixture.json'),'utf8'));
const names={five:'Five-star',course15:'Simplified 15m',course4h:'4H / 15m',flip:'Flip + Sweep',volume:'Volume continuation'};
const now=Math.floor(Date.now()/1000);
function candidate(model,n,stage='FORMING',extra={}){
 return {model,name:names[model]||model,stage,reason:'Synthetic sequence for UI behavior',checks:(CHECKS[model]||[]).slice(0,n),d:1,direction:'Long',key:'test-anchor:'+model,entry:2000,sl:1998,tp:2004,rr:2,stop_pct:.1,signal_t:now,zone:{lo:1998,hi:2000,t:now-600},...extra};
}
function warningContext(){
 const warning={code:'htf_pullback_long',title:'4H bullish, but pullback still active',message:'The 1H remains bearish. This 5m long is a local recovery inside a possible 4H correction.',severity:'warning',evidence:['4H Bullish','1H Bearish','15m Bullish']};
 return {version:1,asof:now,headline:'Potential pullback inside a 4H uptrend',summary:'A local bullish break does not by itself end the higher-timeframe pullback.',warnings:[warning],candidates:{five:{severity:'warning',headline:warning.title,warnings:[warning],opposing_zone_ids:['supply-test']},course4h:{severity:'warning',headline:warning.title,warnings:[warning],opposing_zone_ids:['supply-test']}},zones:[{id:'supply-test',tf:'1H',d:-1,lo:2002,hi:2005,origin_t:now-7200,confirmed_t:now-3600,kind:'supply',status:'unbroken',coverage_complete:true,touches:0,location:'near',distance:1.9,proximity_limit:2}],watches:[{key:'watch-supply-test',zone_id:'supply-test',kind:'zone_near',title:'Nearby supply',message:'Price is approaching the tracked 1H supply zone.',d:-1,event_t:null}],notes:['Context is a caution, not an entry trigger.']};
}
function market(symbol,models,live=true){
 const p=clone(base.symbols[symbol]||base.symbols.XAUUSD);
 p.symbol=symbol;p.live=live;p.feed_state=live?'LIVE':'STALE';p.status=live?'Quote updates observed':'Quote updates not recent';
 p.analysis.models=models;p.analysis.context=warningContext();
 p.analysis.frames['4H'].phase='Pullback';p.analysis.frames['1H'].d=-1;p.analysis.frames['1H'].bias='Bearish';
 for(const tf of ['4H','1H'])Object.assign(p.summary.frames[tf],{d:p.analysis.frames[tf].d,bias:p.analysis.frames[tf].bias,phase:p.analysis.frames[tf].phase});
 p.summary={...p.summary,models:clone(models),context:clone(p.analysis.context)};
 return p;
}
let data={...clone(base),symbols:{
 XAUUSD:market('XAUUSD',[candidate('five',5),candidate('course15',3,'WATCH'),candidate('course4h',4),candidate('flip',4),candidate('volume',2,'WAIT')]),
 EURUSD:market('EURUSD',[candidate('five',6,'READY'),candidate('course15',0,'WAIT'),candidate('course4h',4),candidate('flip',0,'WAIT'),candidate('volume',0,'WAIT')]),
 GBPUSD:market('GBPUSD',Object.keys(CHECKS).map(m=>candidate(m,CHECKS[m].length,'READY')),false)
},selected_symbol:'XAUUSD',alerts:[{id:'startup-history',symbol:'EURUSD',pair:'EUR/USD',stage:'READY',model:'Five-star',direction:'Long',message:'Previously recorded setup, not a new notification',time:now-120}]};
data.catalog=base.catalog.filter(x=>Object.hasOwn(data.symbols,x.symbol));
data.scanner={...data.scanner,watchlist_mode:'market_watch',focus_symbol:'XAUUSD',custom_symbols:[],total_visible:3};
const requests=[],notices=[],notifications=[],timeouts=[];
const context={console,document,Option,Date,Number,Map,Set,Object,Array,String,Math,JSON,Promise,AbortSignal,URL,Error,encodeURIComponent,structuredClone,
 Event:class{constructor(type,args={}){this.type=type;Object.assign(this,args)}},location:{protocol:'http:'},
 setInterval:()=>0,setTimeout:(fn,ms)=>{timeouts.push({fn,ms});return timeouts.length},clearTimeout:()=>{},queueMicrotask,requestAnimationFrame:fn=>fn(),matchMedia:()=>({matches:true}),
 getComputedStyle:()=>({getPropertyValue:()=>''}),confirm:()=>true,notice:(message,error)=>notices.push({message,error}),plan:{maxRisk:1},pairs:['XAU/USD','EUR/USD','GBP/USD'],db:null,
 resetEntry:()=>{context.entryReset=true},resetMarket:()=>{context.marketReset=true},gateUpdate:()=>{},tab:name=>{context.activeTab=name},activeTab:'live',write:()=>Promise.resolve(),
 fetch:async(url,opts={})=>{
  requests.push({url,opts});assert(!opts.method||opts.method==='GET','Rendering context must not mutate scanner settings');
  const response=clone(data),requested=new URL(url,'http://127.0.0.1').searchParams.get('symbol');
  response.selected_symbol=response.symbols[requested]?requested:'XAUUSD';
  for(const [symbol,p]of Object.entries(response.symbols))if(symbol!==response.selected_symbol)delete p.analysis;
  return {ok:true,json:async()=>response};
 }};
context.window=context;context.globalThis=context;context.addEventListener=()=>{};context.scrollTo=()=>{};
context.Notification=class{static permission='granted';static requestPermission=async()=>'granted';constructor(title,options){notifications.push({title,options})}};
vm.createContext(context);
// Use the exact production instrument helpers invoked by the scanner controller.
const instrumentHelpers=scripts[0].slice(scripts[0].indexOf('let persistedInstrumentKey='),scripts[0].indexOf('function checks('));
context.$=id=>document.getElementById(id);context.options=(el,items,first)=>{el.replaceChildren();if(first!==undefined)el.add(new Option(first,''));for(const item of items)el.add(new Option(item,item));};
vm.runInContext(instrumentHelpers,context);
elements.liveTF.value='15m';elements.scanMode.value='market_watch';
const scannerScript=scripts.find(s=>s.includes('window.AuroraLiveGuides='));
assert(scannerScript,'Production scanner controller is present');
vm.runInContext(scannerScript,context);
const settle=async()=>{for(let i=0;i<30;i++)await Promise.resolve();};
const descendants=element=>element.children.flatMap(child=>[child,...descendants(child)]);
const cardList=container=>container.children.filter(el=>el.dataset.model);
const card=(container,symbol,model)=>cardList(container).find(el=>el.dataset.symbol===symbol&&el.dataset.model===model);
const buttons=el=>descendants(el).filter(x=>x.tagName==='BUTTON');
const plain=v=>JSON.parse(JSON.stringify(v));
async function refresh(){await elements.liveRefresh.onclick();await settle();}

(async()=>{
 await elements.liveNotify.onclick();
 await settle();
 const api=context.AuroraAttention;assert(api&&typeof api.progress==='function'&&typeof api.eligible==='function','Expected public read-only evidence helpers');
 for(const [model,list]of Object.entries(CHECKS)){
  const n=Math.ceil(list.length*.6),c=candidate(model,n),p=api.progress(c);
  assert.equal(p.total,list.length);assert.equal(p.completed,n);assert(p.percent>=60&&p.percent<=100);assert.equal(p.remaining.length,list.length-n);assert(api.eligible(c,true),model+' qualifies at its 60% threshold');
  const below=candidate(model,n-1);assert(!api.eligible(below,true),model+' stays below threshold');
  const duplicate={...below,checks:[...below.checks,...below.checks,'Unknown evidence']};
  assert.equal(api.progress(duplicate).completed,n-1,'Unknown and duplicate evidence must not inflate '+model);assert(!api.eligible(duplicate,true));
 }
 assert.equal(api.progress(candidate('course4h',4)).percent,80);assert.equal(api.progress(candidate('five',4)).completed,4);assert(api.eligible(candidate('five',4),true));
 assert(!api.eligible(candidate('unknown',0,'READY',{checks:['anything']}),true),'Unknown model cannot assume a 100% denominator');
 assert.equal(api.progress(candidate('volume',5,'READY',{checks:[...CHECKS.volume,'BOS relative tick volume 2.30x']})).completed,5,'Dynamic volume labels still represent one check');
 console.log('PASS: canonical totals, exact 3/5 and 4/6 thresholds, duplicate/unknown evidence and dynamic volume checks');

 const eligible=candidate('five',5);
 for(const stage of ['WAIT','EXPIRED','INVALIDATED','ERROR','UNKNOWN'])assert(!api.eligible({...eligible,stage},true),stage+' excluded despite evidence');
 for(const stage of ['WATCH','FORMING','READY','REVIEW','CONTEXT'])assert(api.eligible({...eligible,stage},true),stage+' is eligible for attention without promotion');
 for(const replacement of [{key:''},{key:null},{d:0},{d:2},{d:null}])assert(!api.eligible({...eligible,...replacement},true));
 assert(!api.eligible(eligible,false));
 const immutable=JSON.stringify(eligible);api.progress(eligible);api.eligible(eligible,true);assert.equal(JSON.stringify(eligible),immutable);
 assert.equal(typeof api.collect,'function');
 const collected=api.collect(data.symbols,p=>p.live);
 assert.equal(collected.length,6);assert(collected.some(x=>x.symbol==='EURUSD'&&x.candidate.model==='course4h'),'Collector includes secondary models');
 assert(collected.every((x,i)=>!i||collected[i-1].progress.percent>=x.progress.percent),'Collector orders by normalized completion');
 console.log('PASS: stale, wait, expired, invalidated, directionless and unanchored candidates cannot enter attention');

 assert(elements.scanAttention&&elements.attentionCards&&elements.attentionEmpty&&elements.attentionCount);
 const urgent=cardList(elements.attentionCards);assert.equal(urgent.length,6,'All live models across all markets, including the secondary model, should enter attention');
 for(const [symbol,model]of [['XAUUSD','five'],['XAUUSD','course4h'],['EURUSD','five'],['EURUSD','course4h']])assert(card(elements.attentionCards,symbol,model),symbol+' '+model+' attention card');
 assert(!urgent.some(c=>c.dataset.symbol==='GBPUSD'),'Stale market must not receive an urgent card');
 assert.equal(cardList(elements.liveModels).length,1,'Selected market has one remaining early candidate');
 for(const c of cardList(elements.liveModels))assert(!card(elements.attentionCards,c.dataset.symbol,c.dataset.model),'Selected strategy is partitioned, never duplicated');
 assert.equal(elements.livePair.value,'XAUUSD');
 assert(elements.attentionCount.textContent.includes('6'));assert.equal(elements.attentionEmpty.hidden,true);
 const first=card(elements.attentionCards,'XAUUSD','five');
 assert(first.querySelector('.candidate-context'),'Near-complete long card keeps its context warning');
 assert(first.querySelector('.candidate-context').textContent.includes('pullback'));
 assert(elements.contextHeadline.textContent.includes('pullback'));assert(elements.contextSummary.textContent.includes('higher-timeframe'));
 assert(elements.contextEvidence.textContent.includes('1H'));
 assert(!elements.contextWatchList&&!elements.contextZoneList&&!elements.contextNotes,'Supply/demand watch and zone lists are chart-only now');
 const legacy=warningContext(),zoneWarning={code:'opposing_zone:supply-test',title:'Opposing 1H supply reference',message:'1H supply reference 2002–2005 lies between entry and target.'};
 legacy.candidates.five.warnings.push(zoneWarning);
 const cleaned=api.context({analysis:{context:legacy}});
 assert.equal(cleaned.candidates.five.warnings.length,1,'Old-bridge opposing-zone warnings do not return to cards/planner/guides');
 assert.equal(cleaned.candidates.five.opposing_zone_ids.length,0);assert.equal(cleaned.watches.length,0);
 assert.equal(legacy.candidates.five.warnings.length,2,'Filtering does not mutate the received feed');
 console.log('PASS: all-market attention includes secondary models, excludes stale feeds and partitions selected cards with context warnings');

 const transfer=buttons(first).find(b=>b.dataset.transferModel==='five');assert(transfer&&!transfer.disabled);
 transfer.click();assert.equal(elements.gPair.value,'XAU/USD');assert.equal(context.entryReset,true);assert.equal(context.marketReset,true);
 assert(/pullback/i.test(elements.thesis.value),'Planner notes retain the caution');assert(/1H/.test(elements.thesis.value));
 const eurCard=card(elements.attentionCards,'EURUSD','course4h');
 const inspect=buttons(eurCard).find(b=>/Inspect setup/i.test(b.textContent));assert(inspect,'Other-market cards should inspect the correct market before any transfer');
 assert(!buttons(eurCard).some(b=>b.dataset.transferModel&&!b.disabled),'Other-market card must not transfer the current market under another label');
 inspect.click();await settle();assert.equal(elements.livePair.value,'EURUSD');assert.equal(data.scanner.watchlist_mode,'market_watch','Inspecting leaves scanning scope intact');
 const eurSelected=card(elements.attentionCards,'EURUSD','course4h');assert(eurSelected);
 const eurTransfer=buttons(eurSelected).find(b=>b.dataset.transferModel==='course4h');assert(eurTransfer&&!eurTransfer.disabled);eurTransfer.click();assert.equal(elements.gPair.value,'EUR/USD');assert(elements.thesis.value.includes('MT5 exact symbol: EURUSD'));
 console.log('PASS: warning-aware transfers keep manual checks, and another-market attention card selects the correct instrument first');

 data.symbols.EURUSD.live=false;data.symbols.EURUSD.feed_state='STALE';await refresh();
 assert.equal(cardList(elements.attentionCards).length,4,'A newly stale market is removed from attention');
 assert(!cardList(elements.attentionCards).some(c=>c.dataset.symbol==='EURUSD'));assert.equal(cardList(elements.liveModels).length,5,'Stale selected candidates remain inspectable outside urgency');
 assert(buttons(elements.liveModels).filter(b=>b.dataset.transferModel).every(b=>b.disabled));
 data.symbols.XAUUSD.live=false;data.symbols.XAUUSD.feed_state='STALE';await refresh();assert.equal(cardList(elements.attentionCards).length,0);assert.equal(elements.attentionEmpty.hidden,false);
 console.log('PASS: freshness changes remove attention promptly while stale evidence remains inspectable with transfers disabled');

 // An older bridge can still supply bias/phase, but it cannot invent retained zones.
 data.symbols.EURUSD.live=true;data.symbols.EURUSD.feed_state='LIVE';
 delete data.symbols.EURUSD.analysis.context;delete data.symbols.EURUSD.summary.context;
 await refresh();
 const legacyContext=api.context(data.symbols.EURUSD);
 assert.equal(legacyContext.version,0);assert(/pullback/i.test(legacyContext.headline));
 assert(api.warnings(data.symbols.EURUSD,candidate('five',5)).some(w=>/pullback/i.test(w.title+' '+w.message)));
 assert.equal(legacyContext.zones.length,0);assert.equal(legacyContext.watches.length,0);
 assert(/pullback/i.test(elements.contextHeadline.textContent));assert(!elements.contextWatchList);
 assert(card(elements.attentionCards,'EURUSD','five').querySelector('.candidate-context'));
 console.log('PASS: older bridge snapshots keep directional cautions without restoring removed zone-watch panels');

 assert(elements.liveChartPanel,'Chart wrapper has a stable navigation target');
 const livePanels=elements.live.children.filter(el=>el.classList.contains('panel'));
 assert.equal(livePanels.at(-1),elements.liveChartPanel,'Main chart is the final visual panel in Live scanner');
 const allNodes=descendants(elements.live);
 assert(allNodes.indexOf(elements.liveChartPanel)>allNodes.indexOf(elements.liveModels),'Chart follows strategies');
 assert(allNodes.indexOf(elements.liveChartPanel)>allNodes.indexOf(elements.liveAlerts),'Chart follows alert history');
 const normal={type:'wheel',deltaY:50,ctrlKey:false,altKey:false,metaKey:false};elements.liveChart.dispatchEvent(normal);assert(!normal.defaultPrevented,'Ordinary wheel scrolling must not be trapped over chart');
 const browserZoom={type:'wheel',deltaY:50,ctrlKey:true,altKey:false,metaKey:false};elements.liveChart.dispatchEvent(browserZoom);assert(!browserZoom.defaultPrevented,'Ctrl-wheel remains available for browser zoom');
 const modified={type:'wheel',deltaY:50,ctrlKey:false,altKey:true,metaKey:false};elements.liveChart.dispatchEvent(modified);assert(modified.defaultPrevented,'Alt-wheel explicitly requests chart zoom');
 const journal=elements.tradeForm;
 for(const name of ['entry','sl','tp','risk','actual','pnl'])assert(!journal.querySelector('[name="'+name+'"]').hasAttribute('required'),'Journal '+name+' remains optional');
 assert.equal(notifications.length,0,'Startup or refresh alone must not create an alert storm');
 assert(requests.every(r=>!r.opts.method||r.opts.method==='GET'),'Rendering/inspection does not write broker or scanner settings');
 console.log('PASS: chart is last, normal page scrolling is preserved, numeric journal fields remain optional and initial feed is quiet');
 data.alerts.push(
  {id:'legacy-zone',symbol:'EURUSD',stage:'CONTEXT',watch_kind:'zone_near',zone_id:'z',model:'Nearby supply',direction:'Supply reference',message:'Bid/ask is near the supply.',time:now},
  {id:'legacy-zone-only',symbol:'EURUSD',stage:'CONTEXT',watch_kind:'candidate_context',model:'Five-star · Opposing 1H supply reference',direction:'Long setup warning',message:'Context warning: 1H supply reference 2002–2005 lies between entry and target.',time:now},
  {id:'legacy-model',symbol:'EURUSD',stage:'FORMING',kind:'MODEL',model:'Five-star',direction:'Long',message:'Wait for the retest. Context warning: 1H is Bearish. 1H supply reference 2002–2005 lies between entry and target.',time:now},
  {id:'phase-alert',symbol:'EURUSD',stage:'CONTEXT',watch_kind:'candidate_context',model:'4H pullback caution',direction:'Long setup warning',message:'The 1H remains bearish during the higher-timeframe correction.',time:now}
 );
 await refresh();
 assert(!/supply reference|Nearby supply/i.test(elements.liveAlerts.textContent),'Legacy zone alerts and appended zone warnings are absent from the log');
 assert(elements.liveAlerts.textContent.includes('Wait for the retest.')&&elements.liveAlerts.textContent.includes('1H is Bearish.'),'Model transition and its direction caution remain');
 assert.equal(notifications.length,2,'Only the model transition and phase caution notify');
 assert(notifications.every(n=>!/supply/i.test(n.title+' '+n.options.body)),'Zone messages cannot leak into desktop notifications');
 await refresh();assert.equal(notifications.length,2,'Refresh does not repeat alerts');
 console.log('PASS: legacy zone notifications stay suppressed while setup transitions and phase cautions remain deduplicated');
 console.log('Context UI regression checks completed. Native browser rendering, IndexedDB and live MT5 are outside this harness.');
})().catch(e=>{console.error(e);process.exitCode=1});
