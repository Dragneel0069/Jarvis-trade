// Lightweight DOM behavioral tests. These are not browser rendering tests.
const fs=require('fs'),vm=require('vm'),assert=require('assert');
const path=require('path');
const root=path.resolve(__dirname,'..');
const source=fs.readFileSync(root+'/SMT_Trading_Journal.html','utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(x=>x[1]);
class E{
 constructor(tag='div'){this.tagName=tag.toUpperCase();this.children=[];this.attributes={};this.listeners={};this.dataset={};this.style={setProperty(){},getPropertyValue(){return ''}};this._value='';this._text='';this.hidden=false;this.disabled=false;this.checked=false;this.className='';this.clientWidth=0;this.clientHeight=0;this.classList={toggle:(c,on)=>{const set=new Set(this.className.split(' ').filter(Boolean));on?set.add(c):set.delete(c);this.className=[...set].join(' ')},add:c=>this.classList.toggle(c,true),remove:c=>this.classList.toggle(c,false)};}
 set textContent(t){this._text=String(t??'');this.children=[];}get textContent(){return this._text+this.children.map(x=>x.textContent??'').join('');}
 set value(v){const value=String(v??'');this._value=this.enforceOptions&&value&&!this.children.some(e=>e.value===value)?'':value;}get value(){return this._value;}
 get options(){return this.children;}get firstChild(){return this.children[0];}
 append(...nodes){this.children.push(...nodes.map(x=>typeof x==='string'?Object.assign(new E('#text'),{textContent:x}):x));}
 replaceChildren(...nodes){this.children=[];this._text='';this.append(...nodes);}
 add(node){this.append(node);}setAttribute(n,v){this.attributes[n]=String(v);}getAttribute(n){return this.attributes[n];}
 addEventListener(n,cb){(this.listeners[n]??=[]).push(cb);}dispatchEvent(e){if(this['on'+e.type])this['on'+e.type](e);for(const cb of this.listeners[e.type]||[])cb(e);}
 scrollIntoView(){}setPointerCapture(){}getContext(){return {};}
}
const elements=Object.fromEntries([...source.matchAll(/\bid="([^"]+)"/g)].map(x=>[x[1],new E()]));
for(const id of ['gPair','jPair','fPair','livePair','scanFocus','scanMode','scanAsset','scanStage','liveTF'])elements[id].tagName='SELECT';
elements.scanFocus.enforceOptions=true;
const nav=new E('button');
const document={addEventListener:nav.addEventListener.bind(nav),getElementById:id=>{assert(elements[id],'Unknown ID '+id);return elements[id]},createElement:t=>new E(t),querySelector:()=>nav};
function Option(label,value){const e=new E('option');e.textContent=label;e.value=value;return e;}
let data=JSON.parse(fs.readFileSync(__dirname+'/ui_fixture.json','utf8')),posts=[];
const context={console,document,Option,Date,Number,Map,Set,Object,Array,String,Math,JSON,Promise,AbortSignal,URL,encodeURIComponent,structuredClone,Error,Event:class {constructor(type,args){this.type=type;Object.assign(this,args)}},location:{protocol:'http:'},setInterval:()=>0,setTimeout,clearTimeout,queueMicrotask,requestAnimationFrame:f=>f(),matchMedia:()=>({matches:true}),getComputedStyle:()=>({getPropertyValue:()=>''}),confirm:()=>true,notice:(m,e)=>{context.lastNotice=m;},plan:{maxRisk:1},pairs:['XAU/USD','EUR/USD'],db:null,resetEntry:()=>{context.entryReset=true;},resetMarket:()=>{context.marketReset=true;},gateUpdate:()=>{},tab:n=>{context.activeTab=n;},activeTab:'live',write:()=>Promise.resolve(),fetch:async(url,opts={})=>{
 if(opts.method==='POST'){const body=JSON.parse(opts.body);if(url==='/api/settings')assert(body.focus_symbol,'Native API rejects empty focus name in any mode');posts.push({url,body,token:opts.headers['X-Aurora-Token']});if(url==='/api/settings')Object.assign(data.scanner,body);return {ok:true,json:async()=>({ok:true,message:'Saved'})};}
 const out=structuredClone(data);const selected=new URL(url,'http://127.0.0.1').searchParams.get('symbol')||out.scanner.focus_symbol||'XAUUSD';
 if(out.scanner.watchlist_mode==='custom')out.symbols=Object.fromEntries(Object.entries(out.symbols).filter(([s])=>out.scanner.custom_symbols.includes(s)));
 if(out.scanner.watchlist_mode==='focus')out.symbols=Object.fromEntries(Object.entries(out.symbols).filter(([s])=>s===out.scanner.focus_symbol));
 out.selected_symbol=out.symbols[selected]?selected:Object.keys(out.symbols)[0]||'';
 for(const [s,p]of Object.entries(out.symbols))if(s!==out.selected_symbol)delete p.analysis;
 return {ok:true,json:async()=>out};
 }};
context.window=context;context.addEventListener=()=>{};context.scrollTo=()=>{};context.globalThis=context;
vm.createContext(context);
// Use actual dynamic-instrument helpers, not replicas.
const instrumentHelpers=scripts[0].slice(scripts[0].indexOf("let persistedInstrumentKey="),scripts[0].indexOf('function checks('));
const fxPip=scripts[0].match(/function fxPip\(pair\)\{[^\n]+/)[0];
context.$=id=>document.getElementById(id);context.options=(el,items,first)=>{el.replaceChildren();if(first!==undefined)el.add(new Option(first,''));items.forEach(v=>el.add(new Option(v,v)));};
vm.runInContext(instrumentHelpers+'\n'+fxPip,context);
elements.liveTF.value='15m';elements.scanMode.value='market_watch';
vm.runInContext(scripts[2],context);
const settle=async()=>{for(let i=0;i<15;i++)await Promise.resolve();};
function byText(node,text){if(node.textContent===text)return node;for(const c of node.children){const f=byText(c,text);if(f)return f;}return null;}
function descendants(node){return node.children.flatMap(x=>[x,...descendants(x)]);}
(async()=>{
 await settle();assert.equal(elements.scanRows.children.length,14);assert.equal(elements.scanLive.textContent,'14');assert.equal(elements.scanReady.textContent,'10');assert.equal(elements.scanReview.textContent,'4 / 0');assert.equal(elements.liveBias.children.length,6);assert.equal(elements.liveModels.children.length,5);
 console.log('PASS: all 14 markets, six TFs, five models, correct overview counts');
 elements.scanSearch.value='NVDA';elements.scanSearch.dispatchEvent(new Event('input'));assert.equal(elements.scanRows.children.length,1);
 descendants(elements.scanRows).find(e=>e.tagName==='BUTTON').onclick();await settle();assert.equal(elements.livePair.value,'NVDA');assert.equal(data.scanner.watchlist_mode,'market_watch');assert(elements.liveAsset.textContent.includes('US'));
 const transfer=descendants(elements.liveModels).find(e=>e.tagName==='BUTTON'&&(e.dataset.transferModel||e.getAttribute('data-transfer-model')));assert.equal(transfer.disabled,false);transfer.onclick();assert.equal(elements.gPair.value,'NVDA');assert.equal(context.entryReset,true);assert.equal(context.marketReset,true);assert(elements.thesis.value.includes('MT5 exact symbol: NVDA'));
 assert.equal(vm.runInContext("fxPip('NVDA')",context),null);assert.equal(vm.runInContext("fxPip('USD/JPY')",context),.01);
 console.log('PASS: chart selection leaves scan mode unchanged; equity prefill resets checks');
 elements.scanSearch.value='';elements.scanAsset.value='forex';elements.scanAsset.dispatchEvent(new Event('input'));assert.equal(elements.scanRows.children.length,9);elements.scanAsset.value='';elements.scanAsset.dispatchEvent(new Event('input'));
 elements.scanMode.value='custom';elements.scanMode.onchange();
 const boxes=descendants(elements.scanCustomList).filter(e=>e.tagName==='INPUT');for(const value of ['XAUUSD','AMD']){const b=boxes.find(e=>e.value===value);b.checked=true;b.onchange();}
 await elements.scanApply.onclick();await settle();assert.equal(elements.scanRows.children.length,2);assert.equal(posts.at(-1).token,'test-token');
 elements.scanMode.value='focus';elements.scanMode.onchange();elements.scanFocus.value='AMD';elements.scanFocus.onchange();await elements.scanApply.onclick();await settle();assert.equal(elements.scanRows.children.length,1);assert.equal(elements.livePair.value,'AMD');
 elements.scanMode.value='market_watch';elements.scanMode.onchange();await elements.scanApply.onclick();await settle();assert.equal(elements.scanRows.children.length,14);
 console.log('PASS: filters, custom apply, focus mode, restoring Auto, token header');
 vm.runInContext("registerInstrumentPairs(['ABC.pro'],true)",context);assert(elements.fPair.options.some(o=>o.value==='ABC.pro'));assert.equal(vm.runInContext("validInstrument('BAD\\nNAME')",context),false);
 console.log('PASS: arbitrary bounded instruments populate planner/journal/filter; controls rejected');
 data.symbols.AMD.live=false;data.symbols.AMD.feed_state='ERROR';await elements.liveRefresh.onclick();await settle();assert.equal(elements.scanLive.textContent,'13');assert.equal(elements.liveState.textContent,'ERROR');assert(descendants(elements.liveModels).filter(e=>e.tagName==='BUTTON'&&(e.dataset.transferModel||e.getAttribute('data-transfer-model'))).every(e=>e.disabled));const educational=descendants(elements.liveModels).filter(e=>e.tagName==='BUTTON'&&(e.dataset.openGuide||e.getAttribute('data-open-guide')));assert(educational.length>0,'Strategy help should remain available');assert(educational.every(e=>!e.disabled),'Stale data must not disable educational guides');
 console.log('PASS: one feed failure lowers live count and disables stale transfers');
 const gold=structuredClone(data.symbols.XAUUSD);gold.symbol='XAUUSD.a';gold.label='XAU/USD';gold.pair='XAU/USD';data.symbols={'XAUUSD.a':gold,AMD:data.symbols.AMD};data.catalog=[{symbol:'XAUUSD.a',label:'XAU/USD',asset_class:'gold',visible:true},{symbol:'AMD',label:'AMD',asset_class:'us_equity',visible:true}];data.scanner={...data.scanner,watchlist_mode:'market_watch',custom_symbols:[],focus_symbol:'XAUUSD',total_visible:2};await elements.liveRefresh.onclick();await settle();assert(['XAUUSD.a','AMD'].includes(elements.scanFocus.value));
 elements.scanMode.value='custom';elements.scanMode.onchange();const suffixBoxes=descendants(elements.scanCustomList).filter(e=>e.tagName==='INPUT');for(const value of ['XAUUSD.a','AMD']){const b=suffixBoxes.find(e=>e.value===value);b.checked=true;b.onchange();}await elements.scanApply.onclick();await settle();assert.equal(elements.scanRows.children.length,2);assert(posts.at(-1).body.focus_symbol);assert.deepEqual(posts.at(-1).body.custom_symbols,['XAUUSD.a','AMD']);
 console.log('PASS: suffixed-only Gold catalog uses valid focus fallback; Custom Apply succeeds');
 console.log('DOM behavior checks completed. Browser layout and IndexedDB were NOT exercised.');
})().catch(e=>{console.error(e);process.exitCode=1});

