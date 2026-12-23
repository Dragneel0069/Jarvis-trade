'use strict';
// Small deterministic DOM used only for controller behavior. It does not perform layout.
const {spawnSync}=require('child_process');
const assert=require('assert');
function environment(source){
  const parsed=spawnSync(process.env.CODEX_PRIMARY_RUNTIME_PYTHON||(process.platform==='win32'?'python':'python3'),['-c',String.raw`
import sys,json
from html.parser import HTMLParser
class P(HTMLParser):
 def __init__(self):
  super().__init__(); self.root={'tag':'document','attrs':{},'children':[]}; self.stack=[self.root]
 def handle_starttag(self,t,a):
  n={'tag':t,'attrs':dict(a),'children':[]}; self.stack[-1]['children'].append(n)
  if t not in {'area','base','br','col','embed','hr','img','input','link','meta','param','source','track','wbr'}:self.stack.append(n)
 def handle_endtag(self,t):
  for i in range(len(self.stack)-1,0,-1):
   if self.stack[i]['tag']==t:self.stack=self.stack[:i];break
 def handle_data(self,d):
  if self.stack[-1]['tag'] not in {'script','style'} and d.strip():self.stack[-1]['children'].append(d)
p=P();p.feed(sys.stdin.read());json.dump(p.root,sys.stdout)
`],{input:source,encoding:'utf8',maxBuffer:10*1024*1024});
  assert.equal(parsed.status,0,parsed.stderr);
  let document;
  const camel=s=>s.replace(/-([a-z])/g,(_,c)=>c.toUpperCase());
  class E{
    constructor(tag='div'){
      this.tagName=tag.toUpperCase();this.children=[];this.attributes={};this.listeners={};this.dataset={};this.style={setProperty(k,v){this[k]=String(v)},getPropertyValue(k){return this[k]||''}};this.className='';this._text='';this._html='';this._value=null;this.hidden=false;this.disabled=false;this.checked=false;this.open=false;this.clientWidth=0;this.clientHeight=0;this.isConnected=true;
      this.classList={contains:c=>this.className.split(/\s+/).includes(c),add:(...a)=>a.forEach(c=>this.classList.toggle(c,true)),remove:(...a)=>a.forEach(c=>this.classList.toggle(c,false)),toggle:(c,on)=>{const s=new Set(this.className.split(/\s+/).filter(Boolean));if(on===undefined)on=!s.has(c);on?s.add(c):s.delete(c);this.className=[...s].join(' ');return on}};
    }
    set textContent(v){this._text=String(v??'');this._html='';this.children=[];} get textContent(){return this._text+this.children.map(x=>x.textContent).join('');}
    set innerHTML(v){this._html=String(v??'');this._text=this._html.replace(/<[^>]*>/g,' ');this.children=[];}get innerHTML(){return this._html;}
    set value(v){this._value=String(v??'')}get value(){if(this._value!==null)return this._value;if(this.tagName==='SELECT'){const o=this.children.find(c=>c.selected)||this.children[0];return o?o.value:''}return this.attributes.value||'';}
    set tabIndex(v){this.attributes.tabindex=String(v)}get tabIndex(){return Number(this.attributes.tabindex??0)}
    get options(){return this.children}get firstChild(){return this.children[0]||null}get lastChild(){return this.children.at(-1)||null}get parentElement(){return this.parentNode}get childNodes(){return this.children}
    append(...items){for(let item of items){if(typeof item==='string'){const e=new E('#text');e.textContent=item;item=e}item.parentNode=this;this.children.push(item)}}
    appendChild(item){this.append(item);return item}replaceChildren(...a){this.children=[];this._text='';this._html='';this.append(...a)}add(item){this.append(item)}remove(){if(this.parentNode)this.parentNode.children=this.parentNode.children.filter(c=>c!==this);this.isConnected=false}
    setAttribute(k,v){this.attributes[k]=String(v);if(k==='id')this.id=String(v);if(k==='class')this.className=String(v);if(k.startsWith('data-'))this.dataset[camel(k.slice(5))]=String(v);if(k==='disabled')this.disabled=true;if(k==='hidden')this.hidden=true;if(k==='value')this._value=String(v);if(k==='open')this.open=true;if(k==='tabindex')this.tabIndex=Number(v)}
    getAttribute(k){if(k==='class')return this.className;if(k.startsWith('data-')&&camel(k.slice(5)) in this.dataset)return this.dataset[camel(k.slice(5))];return Object.hasOwn(this.attributes,k)?this.attributes[k]:null}
    hasAttribute(k){if(k==='disabled')return this.disabled;if(k==='hidden')return this.hidden;return this.getAttribute(k)!==null}removeAttribute(k){delete this.attributes[k];if(k==='disabled')this.disabled=false;if(k==='hidden')this.hidden=false;if(k==='open')this.open=false}
    addEventListener(type,cb){(this.listeners[type]??=[]).push(cb)}removeEventListener(type,cb){this.listeners[type]=(this.listeners[type]||[]).filter(x=>x!==cb)}
    dispatchEvent(e){if(!e.target)e.target=this;e.currentTarget=this;e.preventDefault??=()=>e.defaultPrevented=true;e.stopPropagation??=()=>e.stopped=true;this['on'+e.type]?.(e);for(const fn of this.listeners[e.type]||[])fn(e);if(e.bubbles&&!e.stopped&&this.parentNode)this.parentNode.dispatchEvent(e);return !e.defaultPrevented}
    click(){if(!this.disabled)this.dispatchEvent({type:'click',bubbles:true})}focus(){document.activeElement=this}showModal(){this.open=true}close(){this.open=false;this.dispatchEvent({type:'close'})}scrollIntoView(){}setPointerCapture(){}getContext(){return {}}getBoundingClientRect(){return {top:0,left:0,right:100,bottom:100,width:100,height:100}}
    matches(selector){return selector.split(',').some(raw=>{
      let s=raw.trim();if(!s)return false;
      const not=[...s.matchAll(/:not\(([^)]+)\)/g)].map(m=>m[1]);s=s.replace(/:not\([^)]+\)/g,'');if(not.some(x=>this.matches(x)))return false;
      if(s.includes(':disabled')&&!this.disabled)return false;if(s.includes(':enabled')&&this.disabled)return false;s=s.replace(/:(disabled|enabled)/g,'');
      const attrs=[...s.matchAll(/\[([^\]=\s]+)(?:\s*=\s*["']?([^\]"']*)["']?)?\]/g)];
      for(const m of attrs){if(m[2]===undefined){if(!this.hasAttribute(m[1]))return false}else if(this.getAttribute(m[1])!==m[2])return false}
      s=s.replace(/\[[^\]]*\]/g,'');const id=s.match(/#([\w-]+)/);if(id&&this.id!==id[1])return false;
      for(const m of s.matchAll(/\.([\w-]+)/g))if(!this.classList.contains(m[1]))return false;
      const tag=s.match(/^[A-Za-z][\w-]*/);return !tag||this.tagName===tag[0].toUpperCase();
    })}
    querySelectorAll(s){const result=[];for(const c of this.children){if(c.matches(s))result.push(c);result.push(...c.querySelectorAll(s))}return result}querySelector(s){return this.querySelectorAll(s)[0]||null}closest(s){return this.matches(s)?this:this.parentNode?.closest(s)||null}contains(n){return n===this||this.children.some(c=>c.contains(n))}
  }
  function make(n){if(typeof n==='string'){const e=new E('#text');e.textContent=n;return e}const e=new E(n.tag);for(const[k,v]of Object.entries(n.attrs))e.setAttribute(k,v??'');if('checked'in n.attrs)e.checked=true;if('selected'in n.attrs)e.selected=true;for(const child of n.children)e.append(make(child));return e}
  document=make(JSON.parse(parsed.stdout));document.documentElement=document.querySelector('html');document.body=document.querySelector('body');document.activeElement=document.body;document.getElementById=id=>document.querySelector('#'+id);document.createElement=tag=>new E(tag);document.createTextNode=text=>{const e=new E('#text');e.textContent=text;return e};document.createElementNS=(_,tag)=>new E(tag);document.createDocumentFragment=()=>new E('fragment');
  const elements={};for(const e of document.querySelectorAll('[id]'))elements[e.id]=e;
  function Option(label,value){const e=new E('option');e.textContent=label;e.value=value;return e}
  return {document,elements,E,Option};
}
module.exports={environment};
