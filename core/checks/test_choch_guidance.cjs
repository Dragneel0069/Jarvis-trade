'use strict';
// Focused regression tests for the read-only 5m CHoCH explanation and snapshot export.
// Executes the bundled HTML's actual controller. No browser, broker connection or account is used.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const {environment}=require('./guide_dom.cjs');
const source=fs.readFileSync(path.join(__dirname,'..','SMT_Trading_Journal.html'),'utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const {document,elements}=environment(source);
const downloads=[],blobs=[],timers=[];let requests=0;
const create=document.createElement;
document.createElement=tag=>{const el=create(tag);if(tag==='a')el.click=()=>downloads.push({name:el.download,href:el.href});return el;};
class CapturedBlob{constructor(parts,options){this.text=parts.join('');this.type=options?.type;blobs.push(this);}}
const context={console,document,Date,Number,Map,Set,Object,Array,String,Math,JSON,Error,Blob:CapturedBlob,
 URL:{createObjectURL:()=> 'blob:local-test',revokeObjectURL:()=>{}},setTimeout:fn=>{timers.push(fn);return 0},
 fetch:()=>{requests++;throw Error('Read-only guidance must not make a request')},notice:message=>{throw Error(message)}};
context.window=context;vm.createContext(context);
assert(scripts.length>=5,'Expected embedded atlas and controller.');
vm.runInContext(scripts[3],context);vm.runInContext(scripts[4],context);
const api=context.AuroraGuides;
assert(api&&typeof api.explainShift==='function'&&typeof api.diagnosticPayload==='function');
const clone=v=>JSON.parse(JSON.stringify(v));
const timestamp=1796940000;
const checks=['15m direction and origin POI mapped','First sweep at 15m POI','Intervening reaction pivot (flip proxy)','Second sweep of first extreme'];
function snapshot(direction=1){
 const bullish=direction===1,close=bullish?99:101;
 const bar={t:timestamp-300,end:timestamp,o:bullish?97:103,h:105,l:95,c:close,v:500};
 const f={d:-direction,bias:bullish?'Bearish':'Bullish',protected:{kind:bullish?'H':'L',p:100,t:timestamp-1800},bars:[bar],events:[],last:{type:'CHoCH',d:-direction,level:bullish?96:104,t:timestamp-1200},highs:[{p:98}],lows:[{p:102}]};
 return{symbol:'EURUSD.a',label:'EUR/USD',liveAtCapture:true,capturedAt:timestamp*1000,pollAt:timestamp*1000,feedStatus:'Quote updates observed',
 quote:{bid:bullish?109:91,ask:bullish?110:92,spread:1,digits:2,raw_time:timestamp,clock_delta:0},
 candidate:{model:'flip',name:'Course: Flip + Sweep (5m)',stage:'FORMING',d:direction,direction:bullish?'Long':'Short',checks:[...checks],reason:'Await aligned 5m shift then retest.',zone:{lo:90,hi:95,t:timestamp-2400}},
 frames:{'5m':f,'15m':{d:direction,bias:bullish?'Bullish':'Bearish',bars:[bar]},'4H':{d:direction,bias:bullish?'Bullish':'Bearish',bars:[bar]},'1H':{d:direction,bias:bullish?'Bullish':'Bearish',bars:[bar]}}};
}
function show(s,model='flip'){api.open(model,s);elements.sgMarketTab.click();return api.explainShift(s,model);}
for(const d of [1,-1]){
 const s=snapshot(d),before=JSON.stringify(s),info=show(s);
 assert.equal(info.status,'waiting');assert.equal(info.level,100);assert.equal(info.lastClose,d===1?99:101);assert.equal(info.barEnd,timestamp);
 assert.equal(info.direction,d);assert(info.message.includes('protected swing'));
 assert(elements.sgShiftThreshold.textContent.includes(d===1?'Close > 100.00':'Close < 100.00'));
 assert.equal(elements.sgShiftLastClose.textContent,d===1?'99.00':'101.00');assert.equal(elements.sgContext.children.length,4);
 assert(elements.sgMarketChart.innerHTML.includes(d===1?'5m protected high':'5m protected low'));
 assert.equal(JSON.stringify(s),before,'Diagnostic calculation must not change the candidate or history');
 assert.equal(api.getState().snapshot.candidate.stage,'FORMING','Explanation must not promote a candidate');
 // Wick and quotes have already crossed the level; only completed close is evaluated.
 assert.equal(info.status,'waiting','Wick/quote breach alone must not count');
 const equal=clone(s);equal.frames['5m'].bars[0].c=100;
 const equality=api.explainShift(equal);assert.equal(equality.status,'waiting');assert(equality.message.includes('exactly'));
 const beyond=clone(s);beyond.frames['5m'].bars[0].c=d===1?101:99;
 const flag=show(beyond);assert.equal(flag.status,'unrecorded_break');assert(flag.message.includes('no qualifying')||flag.title.includes('no qualifying'));
 assert.equal(api.getState().snapshot.candidate.stage,'FORMING');assert(!elements.sgShiftTitle.classList.contains('good'));
 const aligned=clone(s);aligned.frames['5m'].d=d;aligned.frames['5m'].bias=d===1?'Bullish':'Bearish';aligned.frames['5m'].protected={kind:d===1?'L':'H',p:d===1?90:110};
 const same=show(aligned);assert.equal(same.status,'aligned');assert.equal(same.level,null);assert(same.message.includes('is not a'));
 assert.equal(elements.sgShiftThreshold.textContent,'No pending threshold');assert(!elements.sgMarketChart.innerHTML.includes('5m protected'));
 assert(!elements.sgLevels.textContent.includes('5m CHoCH needs close'));
}
console.log('PASS: long/short protected thresholds, wick and moving-quote exclusion, equality, unrecorded close and already-aligned branch');

for(const mutate of [s=>{s.frames['5m'].d=0},s=>{delete s.frames['5m']},s=>{s.frames['5m'].protected=null},s=>{s.frames['5m'].protected.p=NaN},s=>{s.frames['5m'].protected.p=0},s=>{s.frames['5m'].protected.kind='L'},s=>{s.candidate.d=0}]){
 const s=snapshot();mutate(s);const out=api.explainShift(s);assert.equal(out.status,'unmapped');assert.equal(out.level,null);
}
const noClose=snapshot();noClose.frames['5m'].bars=[];assert.equal(api.explainShift(noClose).lastClose,null);
assert.equal(api.explainShift(null).status,'unmapped');assert.equal(api.explainShift(snapshot(),'course15'),null);
const preliminary=snapshot();preliminary.candidate.checks=checks.slice(0,3);assert(api.explainShift(preliminary).message.includes('second-sweep condition is not yet recorded'));
const recorded=snapshot();recorded.candidate.checks.push('Aligned 5m market shift after second sweep');assert.equal(api.explainShift(recorded).status,'recorded');
for(const stage of ['EXPIRED','INVALIDATED']){const old=snapshot();old.candidate.stage=stage;const r=show(old);assert.equal(r.status,'inactive');assert.equal(r.level,null);assert(!elements.sgMarketChart.innerHTML.includes('5m protected'));}
console.log('PASS: missing/unconfirmed structure, strict prerequisites, recorded evidence and inactive candidates');

const stale=snapshot();stale.liveAtCapture=false;stale.feedStatus='Cached / unverified';show(stale);
assert(elements.sgSnapshotStatus.textContent.includes('CACHED / UNVERIFIED'));assert.equal(api.getState().snapshot.candidate.stage,'FORMING');
assert.equal(requests,0);assert(!elements.sgShiftPanel.hidden);
show(snapshot(),'course15');assert(elements.sgShiftPanel.hidden,'CHoCH diagnostic is specific to the Flip model');
console.log('PASS: cached context stays visibly cached and never changes the setup stage or fetches data');

const sensitive=snapshot();sensitive.account={login:123456,balance:100};sensitive.password='private';sensitive.csrf_token='secret';sensitive.terminal_path='C:/private/terminal.exe';sensitive.profile={private:'sensitive'};
sensitive.quote.accountNumber=123456;sensitive.quote.password='quote-private';sensitive.frames['5m'].account='frame-private';sensitive.candidate.login=123456;
const payload=api.diagnosticPayload(sensitive);assert.equal(payload.format,'AuroraStrategySnapshot');assert.equal(payload.interfaceVersion,'3.2.0');
assert.equal(payload.symbol,sensitive.symbol);assert.equal(payload.frames['5m'].bars[0].c,99);assert(payload.note.includes('exact first/second-sweep timestamps'));
for(const key of ['account','password','csrf_token','terminal_path','profile'])assert(!Object.hasOwn(payload,key),'Excluded top-level '+key);
assert(!Object.hasOwn(payload.quote,'accountNumber'));assert(!Object.hasOwn(payload.quote,'password'));assert(!Object.hasOwn(payload.frames['5m'],'account'));assert(!Object.hasOwn(payload.candidate,'login'));
payload.frames['5m'].bars[0].c=12345;assert.equal(sensitive.frames['5m'].bars[0].c,99,'Export is a copy');
assert.equal(api.diagnosticPayload(null),null);
show(sensitive);assert.equal(downloads.length,0);assert.equal(blobs.length,0,'Opening a guide must not trigger download');
elements.sgExportSnapshot.click();assert.equal(downloads.length,1);assert.equal(blobs.length,1);assert.equal(blobs[0].type,'application/json');
const exported=JSON.parse(blobs[0].text);assert.equal(exported.symbol,'EURUSD.a');assert.equal(exported.frames['5m'].bars[0].c,99);assert(!Object.hasOwn(exported,'account'));assert(downloads[0].name.endsWith('_flip_Snapshot.json'));
api.open('flip',null);assert(elements.sgExportSnapshot.disabled);assert.equal(requests,0);for(const run of timers)run();
console.log('PASS: explicit local JSON export, whitelisted fields, isolated copy and no account/token fields');
console.log('CHoCH diagnostic checks completed. No live broker data or browser rendering was exercised.');
