'use strict';
// Exercises the production presentation module with real text-node semantics.
// This adapter is deliberately small; it is not a native browser/layout test.
const assert=require('assert');
const fs=require('fs');
const path=require('path');
const vm=require('vm');
const htmlPath=process.argv[2]||path.join(__dirname,'..','SMT_Trading_Journal.html');
const html=fs.readFileSync(htmlPath,'utf8');
const start=html.indexOf('/* AURORA_SIGNAL_EMPHASIS_START */');
const stop=html.indexOf('/* AURORA_SIGNAL_EMPHASIS_END */');
assert(start>=0&&stop>start,'The integrated signal-emphasis module is required');
const script=html.slice(start,stop);

function environment(){
  const observers=[];
  let document;
  function notify(target){
    for(const observer of observers)if(observer.watches.some(w=>w.root===target||(w.options.subtree&&w.root.contains(target))))observer.records.push({target,type:'childList'});
  }
  class Node{
    constructor(type,tag=''){this.nodeType=type;this.tagName=tag.toUpperCase();this.childNodes=[];this.parentNode=null;this.attrs={};this.namespaceURI=type===1?'http://www.w3.org/1999/xhtml':null;this.value='';this.isContentEditable=false;this.listeners={};this.className='';this.nodeValue=type===3?'':null;this.classList={contains:c=>this.className.split(/\s+/).includes(c)};}
    get id(){return this.attrs.id||'';}set id(v){this.attrs.id=String(v);}
    get textContent(){return this.nodeType===3?this.nodeValue:this.childNodes.map(c=>c.textContent).join('');}
    set textContent(value){if(this.nodeType===3){this.nodeValue=String(value??'');notify(this);return;}for(const child of this.childNodes)child.parentNode=null;this.childNodes=[];const text=new Node(3);text.nodeValue=String(value??'');text.parentNode=this;this.childNodes.push(text);notify(this);}
    appendChild(child){if(child.nodeType===11){for(const item of [...child.childNodes])this.appendChild(item);return child;}if(child.parentNode)child.parentNode.childNodes=child.parentNode.childNodes.filter(n=>n!==child);child.parentNode=this;this.childNodes.push(child);notify(this);return child;}
    replaceChild(next,old){const i=this.childNodes.indexOf(old);assert(i>=0);const insert=next.nodeType===11?[...next.childNodes]:[next];for(const n of insert)n.parentNode=this;this.childNodes.splice(i,1,...insert);old.parentNode=null;if(next.nodeType===11)next.childNodes=[];notify(this);return old;}
    setAttribute(name,value){this.attrs[name]=String(value);if(name==='class')this.className=String(value);}
    getAttribute(name){return name==='class'?this.className:this.attrs[name]??null;}
    hasAttribute(name){return name==='class'?Boolean(this.className):Object.hasOwn(this.attrs,name);}
    removeAttribute(name){delete this.attrs[name];}
    contains(node){return this===node||this.childNodes.some(c=>c.contains(node));}
    matches(selector){return selector.split(',').some(raw=>{const s=raw.trim();if(s[0]==='#')return this.id===s.slice(1);if(s[0]==='.')return this.classList.contains(s.slice(1));const attr=s.match(/^([\w-]+)\[([\w-]+)="([^"]+)"\]$/);if(attr)return this.tagName===attr[1].toUpperCase()&&this.getAttribute(attr[2])===attr[3];const cls=s.match(/^([\w-]+)\.([\w-]+)$/);if(cls)return this.tagName===cls[1].toUpperCase()&&this.classList.contains(cls[2]);return this.tagName===s.toUpperCase();});}
    querySelectorAll(selector){const result=[];for(const child of this.childNodes){if(child.nodeType===1&&child.matches(selector))result.push(child);result.push(...child.querySelectorAll(selector));}return result;}
    addEventListener(type,fn){(this.listeners[type]??=[]).push(fn);}
    dispatch(type){for(const fn of this.listeners[type]||[])fn({type,target:this});}
  }
  class MutationObserver{
    constructor(callback){this.callback=callback;this.watches=[];this.records=[];observers.push(this);}
    observe(root,options){if(!this.watches.some(w=>w.root===root))this.watches.push({root,options});}
    disconnect(){this.watches=[];this.records=[];}
  }
  document=new Node(9);document.body=new Node(1,'body');document.appendChild(document.body);
  document.createElement=tag=>new Node(1,tag);
  document.createTextNode=value=>{const n=new Node(3);n.nodeValue=String(value);return n;};
  document.createDocumentFragment=()=>new Node(11);
  document.getElementById=id=>document.querySelectorAll('#'+id)[0]||null;
  function el(tag,id,text,parent=document.body){const n=document.createElement(tag);if(id)n.id=id;if(text!==undefined)n.textContent=text;parent.appendChild(n);return n;}
  function flush(){let deliveries=0;for(let turn=0;turn<30;turn++){const pending=observers.filter(o=>o.records.length);if(!pending.length)return deliveries;for(const observer of pending){const records=observer.records.splice(0);observer.callback(records);deliveries++;}}throw Error('Mutation observer did not settle');}
  return{document,MutationObserver,el,flush,Node};
}
const e=environment(),{el,document}=e;
const scanner=el('div','liveModels','WAIT for a Long setup. Short remains countertrend.');
const attention=el('div','attentionCards','Long forming; wait for confirmation.');
const context=el('div','contextWarnings','4H Bullish; 1H bearish. Waiting for alignment.');
const planner=el('div','directionCard','Prefer longs; avoid shorts until the setup confirms.');
const guide=el('p','sgNextWait','Wait for a retest before a buy or sell.');
const rules=el('div','rules','A short-duration plan is different from a Short position. Long-term context; a long setup.');
const journal=el('tbody','tradeRows');
const direction=el('td','','Long / London',journal);direction.className='signal-direction-cell';
const noteCell=el('td','','Wait before Short — user note',journal);
const pairCell=el('td','','LONG',journal);
const pre=el('textarea','','Long, Short and wait are my own notes.');pre.setAttribute('name','pre');pre.value='Long, Short and wait are my own notes.';
const playbook=el('textarea','smc','Short plan; wait.');playbook.value='Short plan; wait.';
const ignored=el('p','','Do not style this Long',scanner);ignored.setAttribute('data-signal-ignore','');
const editable=el('div','','Short and wait',scanner);editable.isContentEditable=true;
const code=el('code','','Long + Short',scanner);
const svg=el('svg','','Long Short',scanner);svg.namespaceURI='http://www.w3.org/2000/svg';
const symbol=el('span','','LONG',scanner);symbol.className='scan-symbol';
const gdir=el('select','gDir');gdir.value='Long';
const optLong=el('option','','Long',gdir);optLong.value='Long';
const optShort=el('option','','Short',gdir);optShort.value='Short';
const jdir=el('select');jdir.setAttribute('name','direction');jdir.value='Short';
const holding=el('select','holding');holding.value='wait';
const bias=el('select','h4');bias.className='bias';bias.value='Bullish';
const originals=new Map([scanner,attention,context,planner,guide,rules,direction,noteCell,pairCell,pre,playbook].map(n=>[n,n.textContent]));
const window={};vm.runInNewContext(script,{document,window,MutationObserver:e.MutationObserver,Set,Object,String,RegExp});
const signals=(root,kind)=>root.querySelectorAll('.signal-'+kind);
assert.equal(signals(scanner,'wait')[0].textContent,'WAIT');
assert.equal(signals(scanner,'long')[0].textContent,'Long');
assert.equal(signals(scanner,'short')[0].textContent,'Short');
assert.equal(signals(planner,'long')[0].textContent,'longs');assert.equal(signals(planner,'short')[0].textContent,'shorts');
assert.equal(signals(context,'long')[0].textContent,'Bullish');assert.equal(signals(context,'short')[0].textContent,'bearish');
assert.equal(signals(guide,'wait')[0].textContent,'Wait');assert.equal(signals(guide,'long')[0].textContent,'buy');assert.equal(signals(guide,'short')[0].textContent,'sell');
for(const [n,original]of originals)assert.equal(n.textContent,original);
console.log('PASS: scanner, attention, planner, context and guides emphasize direction/WAIT without changing their text or meaning');

assert.equal(signals(direction,'long').length,1);
for(const n of[noteCell,pairCell,pre,playbook,ignored,editable,code,svg,symbol])assert.equal(n.querySelectorAll('.signal-word').length,0);
assert.equal(optLong.textContent,'Long');assert.equal(optLong.childNodes[0].nodeType,3);
assert.equal(gdir.value,'Long');assert.equal(pre.value,originals.get(pre));
assert.equal(signals(rules,'short').length,1);assert.equal(signals(rules,'long').length,1);
console.log('PASS: user notes, pair labels, form values, duration wording, SVG and editable areas are not decorated');

assert.equal(gdir.getAttribute('data-signal-direction'),'long');
assert.equal(jdir.getAttribute('data-signal-direction'),'short');
assert.equal(holding.getAttribute('data-signal-direction'),'wait');
assert.equal(bias.getAttribute('data-signal-direction'),'long');
gdir.value='Short';document.dispatch('change');assert.equal(gdir.getAttribute('data-signal-direction'),'short');
gdir.value='';document.dispatch('input');assert.equal(gdir.getAttribute('data-signal-direction'),null);
console.log('PASS: direction/holding selectors track their actual values and clear stale color without modifying option labels');

scanner.textContent='WAIT — Short setup forming. Long is not approved.';
assert(e.flush()>0);assert.equal(signals(scanner,'short').length,1);assert.equal(signals(scanner,'long').length,1);assert.equal(signals(scanner,'wait').length,1);
assert.equal(scanner.textContent,'WAIT — Short setup forming. Long is not approved.');
const n=scanner.querySelectorAll('.signal-word').length;
window.AuroraSignals.refresh();assert.equal(scanner.querySelectorAll('.signal-word').length,n);assert.equal(e.flush(),0);
scanner.childNodes.find(n=>n.nodeType===3&&n.nodeValue.includes('setup')).textContent=' setup forming; Wait. ';
e.flush();assert.equal(signals(scanner,'wait').length,2);assert.equal(e.flush(),0);
jdir.value='Long';el('div','',undefined,journal);e.flush();assert.equal(jdir.getAttribute('data-signal-direction'),'long');
console.log('PASS: live text replacement and character-data updates are redecorated, manual refresh is idempotent, observer settles without a loop');

const hostile='<img src=x onerror="throw Error(1)"> Long & Short; WAIT';
attention.textContent=hostile;e.flush();assert.equal(attention.textContent,hostile);assert.equal(attention.querySelectorAll('img').length,0);
assert.equal(signals(attention,'long').length,1);assert.equal(signals(attention,'short').length,1);assert.equal(signals(attention,'wait').length,1);
assert(/\.signal-wait\{[^}]*font-weight:900[^}]*text-transform:uppercase[^}]*text-decoration:underline/.test(html));
assert(/\.signal-long\{color:var\(--green/.test(html));assert(/\.signal-short\{color:var\(--red/.test(html));
assert.equal((html.match(/<script>/g)||[]).length,5);
console.log('PASS: markup-like text stays literal; WAIT has weight, type and underline in addition to color; five embedded scripts retained');
console.log('Signal emphasis checks completed. Native browser layout and screen-reader output were not exercised.');
