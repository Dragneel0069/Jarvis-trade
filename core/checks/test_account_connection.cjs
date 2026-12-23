'use strict';
// Account-bound scanner UI checks using the same parsed fake DOM as the guide
// and chart suites. This runs production controllers, not a replica of them.
// Native browser layout, real MT5 and IndexedDB are outside this harness.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const sourcePath=process.argv[2]?path.resolve(process.argv[2]):path.resolve(__dirname,'..','SMT_Trading_Journal.html');
const root=path.dirname(sourcePath),checksDir=path.join(root,'checks');
const {environment}=require(path.join(checksDir,'guide_dom.cjs'));
const source=fs.readFileSync(sourcePath,'utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const {document,elements,E,Option}=environment(source),clone=v=>JSON.parse(JSON.stringify(v));
const originalAppend=E.prototype.append;
E.prototype.append=function(...items){for(const item of items)if(item&&typeof item!=='string'&&item.parentNode)item.parentNode.children=item.parentNode.children.filter(c=>c!==item);return originalAppend.apply(this,items)};
E.prototype.hasPointerCapture=function(id){return this.capturedPointer===id};
E.prototype.setPointerCapture=function(id){this.capturedPointer=id};
E.prototype.releasePointerCapture=function(id){if(this.capturedPointer===id)this.capturedPointer=null};
const canvas=elements.liveChart;canvas.clientWidth=1000;canvas.clientHeight=420;
canvas.getBoundingClientRect=()=>({left:0,top:0,width:1000,height:420,right:1000,bottom:420});
const drawing={measureText:text=>({width:String(text).length*7})};
for(const name of ['scale','fillRect','strokeRect','save','restore','beginPath','moveTo','lineTo','stroke','fillText','rect','clip','setLineDash'])drawing[name]=()=>{};
canvas.getContext=()=>drawing;
const base=JSON.parse(fs.readFileSync(path.join(checksDir,'ui_fixture.json'),'utf8'));
const connection=(sourceId,overrides={})=>({verified:true,connected:true,login:110001,server:'Broker-A-Demo',company:'Broker A',account_type:'demo',terminal_path:'C:\\BrokerA\\terminal64.exe',source_id:sourceId,status:'MT5 account verified',...overrides});
const event=(id,message=id)=>({id,symbol:'XAUUSD',pair:'XAU/USD',stage:'READY',model:'Simplified 15m',direction:'Long',message,time:Math.floor(Date.now()/1000)});
function feed(identity,shift=0){
 const out=clone(base);out.version='3.1.8';out.connection=clone(identity);out.alerts=[event('history-'+identity.source_id)];
 out.symbols={XAUUSD:clone(base.symbols.XAUUSD),EURUSD:clone(base.symbols.EURUSD)};
 const gold=out.symbols.XAUUSD;gold.quote.bid+=shift;gold.quote.ask+=shift;
 for(const frame of Object.values(gold.analysis.frames))for(const bar of frame.bars||[])for(const key of ['o','h','l','c'])bar[key]+=shift;
 out.catalog=base.catalog.filter(c=>Object.hasOwn(out.symbols,c.symbol));
 out.scanner={...out.scanner,cycle_number:42,poll_seconds:3,cycle_interval_seconds:3.1,alert_tracking:2,alert_short_gap:0,watchlist_mode:'market_watch',custom_symbols:['XAUUSD'],focus_symbol:'XAUUSD',total_visible:2};out.selected_symbol='XAUUSD';return out;
}
let data=feed(connection('initial-verification',{verified:false,status:'Verifying the active MT5 account'}));
let offline=false,writes=0;
const requests=[],notifications=[],notices=[],timers=[];
const context={console,document,Option,Date,Number,Map,Set,Object,Array,String,Math,JSON,Promise,AbortSignal,URL,Error,encodeURIComponent,structuredClone,
 Event:class{constructor(type,args={}){this.type=type;Object.assign(this,args)}},location:{protocol:'http:'},
 setInterval:()=>0,setTimeout:(fn,ms)=>{timers.push({fn,ms});return timers.length},clearTimeout:()=>{},queueMicrotask,requestAnimationFrame:fn=>fn(),matchMedia:()=>({matches:true}),
 getComputedStyle:()=>({getPropertyValue:()=>''}),confirm:()=>true,notice:(message,error)=>notices.push({message,error}),plan:{maxRisk:1},pairs:['XAU/USD','EUR/USD'],db:null,
 resetEntry:()=>{},resetMarket:()=>{},gateUpdate:()=>{},tab:name=>{context.activeTab=name},activeTab:'live',write:()=>{writes++;return Promise.resolve()},
 fetch:async(url,opts={})=>{
  requests.push({url,opts});if(offline)throw Error('Synthetic bridge interruption');
  if(opts.method==='POST'){
   assert.equal(url,'/api/sync','Account recovery must not write scan settings');
   assert.equal(opts.headers['X-Aurora-Token'],data.csrf_token);assert.deepEqual(JSON.parse(opts.body),{});
   data.connection.source_id+='-sync';data.alerts=[];
   return{ok:true,json:async()=>({ok:true,message:'MT5 recheck and data rebuild requested.'})};
  }
  const out=clone(data),requested=new URL(url,'http://127.0.0.1').searchParams.get('symbol');
  out.selected_symbol=out.symbols[requested]?requested:out.scanner.focus_symbol;
  for(const [symbol,p]of Object.entries(out.symbols))if(symbol!==out.selected_symbol)delete p.analysis;
  return{ok:true,json:async()=>out};
 }};
context.window=context;context.globalThis=context;context.addEventListener=()=>{};context.scrollTo=()=>{};
context.Notification=class{static permission='granted';static requestPermission=async()=>'granted';constructor(title,options){this.title=title;this.options=options;this.closed=false;notifications.push(this)}close(){this.closed=true;this.onclose?.()}};
context.$=id=>document.getElementById(id);context.options=(el,items,first)=>{el.replaceChildren();if(first!==undefined)el.add(new Option(first,''));for(const item of items)el.add(new Option(item,item))};
vm.createContext(context);
const instrumentHelpers=scripts[0].slice(scripts[0].indexOf('let persistedInstrumentKey='),scripts[0].indexOf('function checks('));
vm.runInContext(instrumentHelpers,context);
elements.liveTF.value='5m';elements.scanMode.value='market_watch';
for(const marker of ['window.AuroraLiveGuides=','window.AuroraGuideAtlas=','window.AuroraGuides=']){
 const script=scripts.find(s=>s.includes(marker));assert(script,'Production module '+marker+' exists');vm.runInContext(script,context);
}
const settle=async()=>{for(let i=0;i<40;i++)await Promise.resolve()};
const refresh=async()=>{await elements.liveRefresh.onclick();await settle()};
const chart=()=>context.AuroraChart.getState(),guide=()=>context.AuroraGuides.getState();
const checkedSymbols=()=>elements.scanCustomList.querySelectorAll('input').filter(e=>e.checked).map(e=>e.value);
const posts=()=>requests.filter(r=>r.opts.method==='POST');
function assertHiddenFeed(label){
 assert.equal(elements.scanCount.textContent,'0',label+' has no current markets');assert.equal(elements.scanLive.textContent,'0');
 assert.equal(elements.liveQuote.textContent,'--');assert.equal(elements.livePair.value,'');assert.equal(chart().range,null);
 assert.equal(context.AuroraLiveGuides.getSnapshot('course15','XAUUSD'),null);
 assert.equal(elements.attentionCards.children.length,0);assert(elements.scanApply.disabled);assert(!elements.scanSync.disabled,'Reachable bridge keeps recovery sync available');
}

(async()=>{
 await settle();await elements.liveNotify.onclick();await settle();
 assert.equal(elements.scanBridge.textContent,'Verifying MT5');assertHiddenFeed('Initial verification');
 assert.equal(elements.scanAccount.textContent,'—');assert.equal(elements.scanAccountType.textContent,'Unverified');
 data=feed(connection('source-a'));await refresh();
 assert.equal(elements.scanAccount.textContent,'110001');assert.equal(elements.scanServer.textContent,'Broker-A-Demo');assert.equal(elements.scanAccountType.textContent,'Demo');
 assert.equal(elements.scanBridge.textContent,'MT5 connected');assert(elements.scanBridge.classList.contains('online'));assert.equal(elements.scanLive.textContent,'2');
 assert(elements.liveAlertHealth.textContent.includes('Scan #42'));assert(elements.liveAlertHealth.textContent.includes('Target 3s / actual 3.1s'));assert(elements.liveAlertHealth.textContent.includes('Alerts tracking 2/2'));assert.equal(notifications.length,0,'The first verified source is baselined');assert.equal(notices.length,0,'Initial successful verification does not show a source-change toast');
 assert.equal(writes,0);assert.equal(posts().length,0);
 console.log('PASS: explicit verification state, compact account/server/type identity and quiet first verified feed');

 data.alerts.push(event('reused-transition-id','Source A live transition'));await refresh();assert.equal(notifications.length,1);
 await refresh();assert.equal(notifications.length,1,'Ordinary refresh does not repeat an alert');
 const transferred=document.querySelector('[data-transfer-model="course15"]');assert(transferred&&!transferred.disabled);transferred.click();context.tab('live');
 const plannerBefore={pair:elements.gPair.value,direction:elements.gDir.value,entry:elements.gEntry.value,thesis:elements.thesis.value};
 elements.gRisk.value='0.17';elements.scanMode.value='custom';elements.scanMode.onchange();
 const extra=elements.scanCustomList.querySelectorAll('input').find(e=>e.value==='EURUSD');extra.checked=true;extra.onchange();
 assert.deepEqual(checkedSymbols(),['XAUUSD','EURUSD'],'There is an unsaved account-specific scope draft');
 elements.liveZoomIn.onclick();elements.livePriceScale.dispatchEvent({type:'keydown',key:'ArrowUp'});
 const oldRange=chart().range;assert.equal(chart().scaleMode,'manual');assert.equal(chart().count,60);
 const before=chart(),x=before.plot.left+80,y=(before.plot.top+before.plot.bottom)/2;
 canvas.dispatchEvent({type:'pointerdown',pointerId:7,button:0,clientX:x,clientY:y});
 canvas.dispatchEvent({type:'pointermove',pointerId:7,button:0,clientX:x+80,clientY:y+20});
 canvas.dispatchEvent({type:'pointerup',pointerId:7,button:0,clientX:x+80,clientY:y+20});
 assert(chart().offset>0);elements.liveHover.textContent='OLD BROKER HOVER 2000';
 elements.liveExpand.onclick();context.AuroraGuides.open('course15');elements.sgMarketTab.click();
 assert(chart().expanded);assert(guide().isOpen&&guide().snapshot);assert.equal(guide().snapshot.quote.bid,2000);
 const savedScope=clone(data.scanner);
 data=feed(connection('source-b',{login:220002,server:'Broker-B-Live',company:'Broker B',account_type:'real'}),500);
 data.alerts=[event('reused-transition-id','Source B startup history'),event('new-source-history','More B startup history')];
 await refresh();
 assert.equal(elements.livePair.value,'XAUUSD','An identical broker symbol now resolves only to new-source data');
 assert.equal(elements.liveQuote.textContent,'2500.00 / 2500.10');assert.equal(elements.scanAccount.textContent,'220002');assert.equal(elements.scanServer.textContent,'Broker-B-Live');assert.equal(elements.scanAccountType.textContent,'Real');
 assert.equal(chart().scaleMode,'auto');assert.equal(chart().offset,0);assert.equal(chart().count,75);assert.equal(chart().dragging,null);assert(!chart().expanded);
 assert(chart().range.lo>oldRange.hi,'A new source gets its own price range even when the symbol is unchanged');assert(!elements.liveHover.textContent.includes('OLD BROKER'));
 assert(!guide().isOpen);assert.equal(guide().snapshot,null,'A fixed study snapshot is discarded, not left labelled live');assert(elements.sgMarketContent.hidden);
 assert.equal(notifications.length,1,'New-source alert history is baselined regardless of new or reused IDs');assert(notifications[0].closed,'An outstanding old-source desktop alert is closed');
 assert(!elements.liveAlerts.textContent.includes('Source A live transition'));assert(elements.liveAlerts.textContent.includes('Source B startup history'));
 assert.equal(elements.scanMode.value,'market_watch');assert.deepEqual(checkedSymbols(),['XAUUSD']);assert.deepEqual(data.scanner,savedScope,'Saved scanner settings are retained');assert.equal(posts().length,0,'The source switch does not write settings');
 assert.deepEqual({pair:elements.gPair.value,direction:elements.gDir.value,entry:elements.gEntry.value,thesis:elements.thesis.value},plannerBefore);assert.equal(elements.gRisk.value,'0.17');
 assert(!elements.plannerContextWarning.hidden);assert(/previous feed|recheck this planner/i.test(elements.plannerContextWarning.textContent));
 data.alerts.push(event('source-b-live','Source B later live transition'));await refresh();assert.equal(notifications.length,2);await refresh();assert.equal(notifications.length,2);
 console.log('PASS: same-symbol account switch clears chart state, snapshots and old notifications, rebases alerts, resets drafts and preserves saved scope/planner values');

 context.AuroraGuides.open('course15');assert(guide().snapshot);
 data.connection.verified=false;data.connection.status='Re-verifying active account';data.alerts.push(event('unverified-alert'));
 await refresh();assert.equal(elements.scanBridge.textContent,'Verifying MT5');assertHiddenFeed('Unverified response with retained legacy rows');
 assert(!guide().isOpen&&guide().snapshot===null);assert.equal(notifications.length,2);assert.equal(elements.scanAccount.textContent,'—');
 data.connection.verified=true;data.connection.status='Account re-verified';await refresh();assert.equal(notifications.length,2,'Reverification with the same source ID is baselined');
 data.connection.connected=false;data.connection.status='MT5 is disconnected';data.alerts.push(event('disconnected-alert'));await refresh();
 assert.equal(elements.scanBridge.textContent,'MT5 disconnected');assertHiddenFeed('Disconnected account');assert.equal(notifications.length,2);
 data.connection.connected=true;await refresh();assert.equal(notifications.length,2,'Reconnect does not notify startup history');
 console.log('PASS: verified and connected flag changes independently block retained data and baseline reconnection history');

 delete data.connection;data.alerts.push(event('legacy-without-identity'));await refresh();
 assert.equal(elements.scanBridge.textContent,'Identity unavailable');assert(/Unverified.*restart.*3\.2\.0/i.test(elements.scanIdentityStatus.textContent));assertHiddenFeed('Older bridge without identity');
 data.alerts.push(event('legacy-incremental'));await refresh();assert.equal(notifications.length,2,'Legacy bridge alerts remain silent');
 data.connection=connection('source-c',{login:330003,server:'<img src=x onerror="bad()">',company:'Broker C',account_type:'contest',balance:123456,password:'DO-NOT-DISPLAY',orders:['DO-NOT-DISPLAY']});await refresh();
 assert.equal(elements.scanServer.textContent,'<img src=x onerror="bad()">');assert.equal(elements.scanServer.children.length,0,'Server identity is rendered as plain text');assert.equal(elements.scanAccountType.textContent,'Contest');
 assert(!document.querySelector('.scan-identity').textContent.includes('DO-NOT-DISPLAY'));assert(!document.querySelector('.scan-identity').textContent.includes('123456'));
 offline=true;await refresh();assert.equal(elements.scanBridge.textContent,'Bridge offline');assert.equal(elements.liveQuote.textContent,'--');assert.equal(elements.scanAccount.textContent,'—');assert(elements.scanSync.disabled);
 offline=false;await refresh();assert.equal(notifications.length,2,'Transport recovery is baselined');
 console.log('PASS: missing metadata requires the updated bridge, identity text stays inert/private and HTTP failure cannot masquerade as MT5 connectivity');

 const settingsBeforeSync=clone(data.scanner),requestCount=requests.length;await refresh();assert.equal(posts().length,0);assert(requests.slice(requestCount).every(r=>!r.opts.method),'Refresh now only fetches browser state');
 elements.livePriceScale.dispatchEvent({type:'keydown',key:'ArrowUp'});assert.equal(chart().scaleMode,'manual');
 await elements.scanSync.onclick();await settle();assert.equal(posts().length,1);assert.equal(posts()[0].url,'/api/sync');assert.equal(chart().scaleMode,'auto');assert.deepEqual(data.scanner,settingsBeforeSync);assert.equal(writes,0,'Account connection UI does not write journal storage');
 for(const id of ['liveZoomIn','liveZoomOut','liveReset','liveAutoScale','liveExpand','liveZones','livePriorZones','liveFVG','liveBreaks'])assert(elements[id],'Existing chart control remains present: '+id);
 assert(source.includes('AURORA 3.2.0 / MARKET INTELLIGENCE'));assert(source.includes("interfaceVersion:'3.2.0'"));
 console.log('PASS: browser refresh remains GET-only, Sync requests authenticated backend recovery and all chart controls/journal isolation are retained');
 console.log('Account connection UI checks completed. Native browser layout, real MT5 and IndexedDB were not exercised.');
})().catch(error=>{console.error(error);process.exitCode=1});
