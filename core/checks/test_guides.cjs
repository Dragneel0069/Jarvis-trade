'use strict';
// Integrated scanner + guide controller behavior, using synthetic fixture data.
// This does not test browser layout, browser-native focus trapping or IndexedDB.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {environment}=require('./guide_dom.cjs');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(path.join(root,'SMT_Trading_Journal.html'),'utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const {document,elements,Option}=environment(source);
let data=JSON.parse(fs.readFileSync(path.join(__dirname,'ui_fixture.json'),'utf8'));
// Correct the legacy broad UI fixture: Flip's completed proxy always requires REVIEW.
for(const market of Object.values(data.symbols))for(const group of [market.summary,market.analysis])for(const c of group?.models||[])if(c.model==='flip')c.stage='REVIEW';
let requests=0,posts=0,confirmations=0;
const event=(type,extra={})=>({type,bubbles:false,...extra,preventDefault(){this.defaultPrevented=true},stopPropagation(){this.stopped=true}});
const context={console,document,Option,Date,Number,Map,Set,Object,Array,String,Math,JSON,Promise,AbortSignal,URL,encodeURIComponent,structuredClone,Error,Event:class{constructor(type,args){Object.assign(this,event(type,args))}},location:{protocol:'http:'},setInterval:()=>0,setTimeout,clearTimeout,queueMicrotask,requestAnimationFrame:f=>f(),matchMedia:()=>({matches:true}),getComputedStyle:()=>({getPropertyValue:()=>'',display:'block',visibility:'visible'}),confirm:()=>{confirmations++;return true},notice:(m,e)=>{context.lastNotice=m},plan:{maxRisk:1},pairs:['XAU/USD','EUR/USD'],db:null,resetEntry:()=>{context.entryReset=true},resetMarket:()=>{context.marketReset=true},gateUpdate:()=>{},tab:name=>{context.activeTab=name},activeTab:'gate',write:()=>Promise.resolve(),fetch:async(url,opts={})=>{
 requests++;if(opts.method==='POST'){posts++;throw Error('Guides should never write scanner settings')}
 const out=structuredClone(data),selected=new URL(url,'http://127.0.0.1').searchParams.get('symbol')||out.scanner.focus_symbol||'XAUUSD';
 out.selected_symbol=out.symbols[selected]?selected:Object.keys(out.symbols)[0]||'';
 for(const [s,p]of Object.entries(out.symbols))if(s!==out.selected_symbol)delete p.analysis;
 return{ok:true,json:async()=>out};
}};
context.window=context;context.globalThis=context;context.addEventListener=()=>{};context.scrollTo=()=>{};
context.$=id=>document.getElementById(id);context.options=(el,items,first)=>{el.replaceChildren();if(first!==undefined)el.add(new Option(first,''));items.forEach(v=>el.add(new Option(v,v)))};
vm.createContext(context);
const instrumentHelpers=scripts[0].slice(scripts[0].indexOf('let persistedInstrumentKey='),scripts[0].indexOf('function checks('));
const fxPip=scripts[0].match(/function fxPip\(pair\)\{[^\n]+/)[0];vm.runInContext(instrumentHelpers+'\n'+fxPip,context);
assert(scripts.length>=5,'Expected embedded atlas and controller after existing scripts.');
vm.runInContext(scripts[2],context);
vm.runInContext(scripts[3],context);
vm.runInContext(scripts[4],context);
const settle=async()=>{for(let i=0;i<20;i++)await Promise.resolve()};
const click=id=>{assert(elements[id],'Missing '+id);elements[id].click()};
const guideButtons=()=>document.querySelectorAll('[data-open-guide]');
const state=()=>context.AuroraGuides.getState();
function findGuide(model){return guideButtons().find(e=>e.dataset.openGuide===model)}
(async()=>{
 await settle();assert(context.AuroraGuides&&context.AuroraLiveGuides,'Guide APIs and scanner snapshot adapter must be present');
 assert.equal(elements.liveModels.children.length,5);
 const initialRequests=requests;
 for(const model of ['five','course15','course4h','flip','volume']){
  const opener=findGuide(model);assert(opener,'Each model needs a clickable guide');opener.focus();opener.click();
  assert(elements.strategyGuide.open,'Clicking '+model+' opens the dialog');assert.equal(elements.sgModel.value,model);
  assert(elements.sgChart.innerHTML.includes('<svg'),'Example illustration is embedded');
  click('sgReset');const first=elements.sgChart.innerHTML;click('sgNext');assert.notEqual(elements.sgChart.innerHTML,first,'Next changes diagram stage');click('sgPrev');assert.equal(elements.sgChart.innerHTML,first,'Previous restores initial diagram');
  click('sgShort');const short=elements.sgChart.innerHTML;click('sgLong');assert.notEqual(short,elements.sgChart.innerHTML,'Direction control mirrors the example');
  click('sgClose');assert(!elements.strategyGuide.open,'Close button closes guide');assert.equal(document.activeElement,opener,'Focus returns to the initiating model button');
 }
 assert.equal(requests,initialRequests,'Reading educational guides must not poll or write the bridge');assert.equal(posts,0);assert.equal(confirmations,0);
 console.log('PASS: all model cards open offline-capable examples; controls and focus restoration work');
 findGuide('course15').click();click('sgMarketTab');
 assert.equal(state().snapshot.symbol,'XAUUSD');assert(!elements.sgMarketPanel.hidden);assert(elements.sgMarketChart.innerHTML.includes('completed-candle snapshot'));
 assert(!elements.sgMarketChart.innerHTML.includes('Illustrative candles'),'Live candles must be distinct from the constructed example');
 const pinned=state().snapshot,oldChart=elements.sgMarketChart.innerHTML,oldAsk=pinned.quote.ask;
 data.symbols.XAUUSD.quote.ask+=5;data.symbols.XAUUSD.quote.bid+=5;
 await elements.liveRefresh.onclick();await settle();
 assert.equal(state().snapshot.quote.ask,oldAsk,'Background polling must not move the study snapshot');assert.equal(elements.sgMarketChart.innerHTML,oldChart);
 click('sgRefreshSnapshot');assert.equal(state().snapshot.symbol,'XAUUSD');assert.equal(state().snapshot.quote.ask,oldAsk+5,'Explicit refresh uses current captured quotes');
 const externalCopy=state();externalCopy.snapshot.quote.ask=999999;assert.notEqual(state().snapshot.quote.ask,999999,'Public state must be a clone');
 elements.livePair.value='NVDA';elements.livePair.dispatchEvent(event('change'));await settle();
 click('sgRefreshSnapshot');assert.equal(state().snapshot.symbol,'XAUUSD','Refresh must never silently switch to a different selected market');
 click('sgClose');
 console.log('PASS: actual-candle view, fixed snapshot, explicit refresh and pinned symbol identity');

 data.symbols.NVDA.live=false;data.symbols.NVDA.feed_state='ERROR';await elements.liveRefresh.onclick();await settle();
 const transferButtons=elements.liveModels.querySelectorAll('[data-transfer-model]');assert(transferButtons.length===5&&transferButtons.every(b=>b.disabled));
 const staleOpener=findGuide('flip');staleOpener.focus();staleOpener.click();click('sgMarketTab');
 assert(elements.sgSnapshotStatus.textContent.includes('CACHED / UNVERIFIED'));assert(elements.sgSnapshotStatus.textContent.includes('REVIEW'));assert(!elements.sgSnapshotStatus.classList.contains('good'));
 assert(elements.sgLimits.textContent.includes('REVIEW'));assert.equal(state().snapshot.candidate.stage,'REVIEW');
 click('sgExampleTab');elements.sgFailure.checked=true;elements.sgFailure.dispatchEvent(event('change'));assert.equal(state().outcome,'invalid');assert(elements.sgStepTitle.textContent.includes('Cancel'));
 click('sgReset');assert.equal(state().step,0);assert.equal(state().outcome,'setup');assert(!elements.sgFailure.checked);
 // Accessible tab keys switch only the view and preserve model/step.
 elements.sgExampleTab.dispatchEvent(event('keydown',{key:'ArrowRight'}));assert.equal(state().view,'market');assert.equal(document.activeElement,elements.sgMarketTab);
 elements.sgMarketTab.dispatchEvent(event('keydown',{key:'Home'}));assert.equal(state().view,'example');assert.equal(document.activeElement,elements.sgExampleTab);
 document.dispatchEvent(event('keydown',{key:'Escape'}));assert(!elements.strategyGuide.open);assert.equal(document.activeElement,staleOpener);
 console.log('PASS: stale guides remain educational, transfer stays blocked, failure mode and keyboard view navigation');

 // Selected model changes reset the example direction to that model's candidate.
 for(const group of [data.symbols.NVDA.analysis,data.symbols.NVDA.summary])for(const c of group.models)if(c.model==='flip'){c.d=-1;c.direction='Short'}
 await elements.liveRefresh.onclick();await settle();findGuide('course15').click();assert.equal(state().direction,1);
 elements.sgModel.value='flip';elements.sgModel.dispatchEvent(event('change'));assert.equal(state().direction,-1);assert.equal(elements.sgShort.getAttribute('aria-pressed'),'true');
 elements.strategyGuide.dispatchEvent(event('cancel'));assert(!elements.strategyGuide.open);
 // A short source history can have other frames while the preferred frame is still loading.
 const partial=structuredClone(pinned);partial.frames={'15m':{bars:[]},'5m':pinned.frames['5m']};
 context.AuroraGuides.open('course15',partial);click('sgMarketTab');assert.equal(state().marketTF,'5m');assert.equal(elements.sgMarketTF.value,'5m');assert(!elements.sgMarketContent.hidden);
 elements.strategyGuide.dispatchEvent(event('click',{target:elements.strategyGuide,clientX:200,clientY:200}));assert(!elements.strategyGuide.open,'Backdrop closes modal');
 console.log('PASS: model-side synchronization, partial-history fallback, native cancel and backdrop close');

 // Explicitly verify no-feed entry points: the examples need no MT5 connection.
 const adapter=context.AuroraLiveGuides;vm.runInContext('window.AuroraLiveGuides=undefined',context);const beforeOffline=requests;
 elements.sgOpenLibrary.focus();click('sgOpenLibrary');assert(elements.strategyGuide.open);assert.equal(state().snapshot,null);assert(elements.sgChart.innerHTML.includes('<svg'));
 click('sgMarketTab');assert(!elements.sgMarketEmpty.hidden);assert(elements.sgMarketContent.hidden);assert(elements.sgRefreshSnapshot.disabled);
 // Keyboard focus wraps to the first control when focus is outside an open dialog.
 document.body.focus();document.dispatchEvent(event('keydown',{key:'Tab'}));assert(elements.strategyGuide.contains(document.activeElement));
 click('sgClose');assert.equal(document.activeElement,elements.sgOpenLibrary);assert.equal(requests,beforeOffline);context.AuroraLiveGuides=adapter;
 console.log('PASS: offline educational library, explicit missing-data state and modal focus containment');

 // Feed-derived text must remain plain text even when a broker label contains markup.
 const unsafe=structuredClone(pinned);unsafe.symbol='<img src=x onerror="test()">';unsafe.candidate.reason='<script>bad()</script>';
 context.AuroraGuides.open('course15',unsafe);click('sgMarketTab');assert(!elements.sgMarketChart.innerHTML.includes('<img'));assert(elements.sgMarketChart.innerHTML.includes('&lt;img'));
 assert(elements.sgNextWait.textContent.includes('<script>bad()</script>'));assert(!elements.sgNextWait.innerHTML.includes('<script>'));
 context.AuroraGuides.close();assert.equal(posts,0);assert.equal(confirmations,0);
 console.log('PASS: broker-derived labels are escaped; reading guides never writes settings or transfers a trade');
 console.log('Guide behavior checks completed. Browser layout, native focus implementation and IndexedDB were NOT exercised.');
})().catch(e=>{console.error(e);process.exitCode=1});
