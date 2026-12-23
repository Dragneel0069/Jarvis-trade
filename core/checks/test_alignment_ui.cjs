// Focused offline test of the actual execution-card renderer, not an independent implementation.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const html=fs.readFileSync(path.join(__dirname,'..','SMT_Trading_Journal.html'),'utf8');
const start=html.indexOf(' function matchingOffer('),end=html.indexOf(' function renderEarlyStatus()',start);
const renderer=html.slice(html.indexOf(' function modelAlignment('),html.indexOf(' function modelCard('));
assert(start>=0&&end>start&&renderer.length>0);
const node=(tag,text,cls)=>({tag,text,cls,children:[],dataset:{},append(...v){this.children.push(...v)}});
let desk=null,calls=[];
const ctx={node,demoDesk:()=>desk,price:v=>String(v),earlyModels:new Set(['five','course4h','flip']),earlyBusy:false,earlyPending:null,sendEarly:(...args)=>calls.push(args),Date,Number};
vm.createContext(ctx);vm.runInContext(html.slice(start,end)+renderer,ctx);
const flatten=e=>e?[e,...e.children.flatMap(flatten)]:[],texts=e=>flatten(e).map(x=>x.text||'').join(' '),btn=e=>flatten(e).find(x=>x.tag==='button');
const p=(h,m,four=-1,fifteen=-1)=>({summary:{frames:{'4H':{d:four},'15m':{d:fifteen},'5m':{d:h},'1m':{d:m}}},quote:{digits:2}});
const c={model:'five',stage:'READY',key:'k',d:1,signal_t:123,checks:Array(6).fill('test')};
const score={total:6,completed:6,percent:100};
const o={id:'a'.repeat(24),symbol:'BTCUSD',model:'five',key:'k',d:1,kind:'manual-confirmed',signal_t:123,entry:100,sl:99,tp:102,volume:0.01,risk:1,rr:2,expires:Date.now()/1000+100};
desk={available:true,alignment_policy:'strategy-specific-context-v1',offers:[o],blocked:[]};
let box=ctx.earlyBlock(c,p(1,1),'BTCUSD',score);
assert(texts(box).includes('AUTO ELIGIBLE'));assert(!btn(box));
box=ctx.earlyBlock(c,p(-1,1),'BTCUSD',score);
assert(texts(box).includes('MANUAL ONLY'));assert(texts(box).includes('5m context: Bearish'));assert(!btn(box).disabled);btn(box).onclick();assert.equal(calls.length,1);assert.equal(calls[0][0],o);
box=ctx.earlyBlock(c,p(1,-1),'BTCUSD',score);assert(texts(box).includes('MANUAL ONLY'));assert(!btn(box).disabled);
box=ctx.earlyBlock({...c,signal_t:124},p(-1,1),'BTCUSD',score);assert(btn(box).disabled);
box=ctx.earlyBlock({...c,stage:'REVIEW',reason:'Unrelated model review'},p(-1,1),'BTCUSD',score);assert(texts(box).includes('MANUAL REVIEW'));assert(!btn(box));
box=ctx.earlyBlock({...c,stage:'EXPIRED'},p(-1,1),'BTCUSD',score);assert.equal(box,null);
box=ctx.earlyBlock({...c,stage:'FORMING'},p(-1,1),'BTCUSD',{total:6,completed:5,percent:83});assert(texts(box).includes('One-click early entry'));assert(btn(box).disabled,'A confirmed offer cannot be used for a forming candidate');
desk=null;box=ctx.earlyBlock(c,p(-1,1),'BTCUSD',score);assert(btn(box).disabled);
box=ctx.earlyBlock(c,p(1,1),'BTCUSD',score);assert(!texts(box).includes('AUTO ELIGIBLE'));assert(texts(box).includes('Real accounts remain analysis-only'));
const allFrames=Object.fromEntries(['Daily','4H','1H','15m','5m','1m'].map(tf=>[tf,{d:-1}]));
for(const [model,ctxTF,exeTF] of [['five','5m','1m'],['volume','15m','5m'],['course15','15m','15m'],['course4h','4H','15m'],['flip','15m','5m']]){
 const frames={...allFrames,[ctxTF]:{d:1},[exeTF]:{d:1}};
 const a=ctx.modelAlignment({model,d:1},{summary:{frames}});
 assert(a.aligned);assert.equal(a.contextTF,ctxTF);assert.equal(a.executionTF,exeTF);
 assert(!ctx.modelAlignment({model,d:1},{summary:{frames:{...frames,[exeTF]:{d:-1}}}}).aligned);
}
desk={available:true,alignment_policy:'4h-context-5m-execution-v1',offers:[o],blocked:[]};
assert(btn(ctx.earlyBlock(c,p(-1,1),'BTCUSD',score)).disabled,'Old executor policy cannot expose a click');
console.log('PASS: alignment labels, manual ticket, exact signal, other reviews, forming separation, expired state and disabled execution.');
