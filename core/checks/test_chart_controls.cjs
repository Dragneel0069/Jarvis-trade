'use strict';
// Chart-controller regression checks. Real application code runs with a parsed
// DOM, deterministic layout measurements and a recording Canvas adapter.
// This does not exercise native layout, a GPU, live MT5 or browser permissions.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const sourcePath=process.argv[2]?path.resolve(process.argv[2]):path.resolve(__dirname,'..','SMT_Trading_Journal.html');
const root=path.dirname(sourcePath),checksDir=path.join(root,'checks');
const {environment}=require(path.join(checksDir,'guide_dom.cjs'));
const source=fs.readFileSync(sourcePath,'utf8');
const scripts=[...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m=>m[1]);
const {document,elements,E,Option}=environment(source);
const clone=v=>JSON.parse(JSON.stringify(v));

// Browser DOM moves an appended existing node rather than cloning it.
const originalAppend=E.prototype.append;
E.prototype.append=function(...items){for(const item of items)if(item&&typeof item!=='string'&&item.parentNode)item.parentNode.children=item.parentNode.children.filter(c=>c!==item);return originalAppend.apply(this,items)};
E.prototype.insertBefore=function(child,reference){if(child.parentNode)child.parentNode.children=child.parentNode.children.filter(c=>c!==child);child.parentNode=this;const at=this.children.indexOf(reference);if(at<0)this.children.push(child);else this.children.splice(at,0,child);return child};
E.prototype.replaceChild=function(child,old){this.insertBefore(child,old);old.remove();return old};
E.prototype.hasPointerCapture=function(id){return this.capturedPointer===id};
E.prototype.setPointerCapture=function(id){this.capturedPointer=id};
E.prototype.releasePointerCapture=function(id){if(this.capturedPointer===id)this.capturedPointer=null};
Object.defineProperty(E.prototype,'nextSibling',{get(){const siblings=this.parentNode?.children||[];return siblings[siblings.indexOf(this)+1]||null}});
Object.defineProperty(E.prototype,'previousSibling',{get(){const siblings=this.parentNode?.children||[];return siblings[siblings.indexOf(this)-1]||null}});
for(const el of [document.body,document.documentElement]){
 el.style.removeProperty=function(k){const v=this[k];delete this[k];return v||''};
}
const canvas=elements.liveChart;
assert(canvas,'Production main chart is present');
canvas.clientWidth=1000;canvas.clientHeight=420;
canvas.getBoundingClientRect=()=>({left:40,top:100,right:40+canvas.clientWidth,bottom:100+canvas.clientHeight,width:canvas.clientWidth,height:canvas.clientHeight});
const commands=[];
const methods=['scale','setTransform','resetTransform','clearRect','fillRect','strokeRect','save','restore','beginPath','closePath','moveTo','lineTo','stroke','fill','arc','fillText','strokeText','rect','clip','setLineDash','translate'];
const recording={canvas,measureText:text=>({width:String(text).length*7}),createLinearGradient:()=>({addColorStop(){}})};
for(const method of methods)recording[method]=(...args)=>{
 for(const arg of args)if(typeof arg==='number')assert(Number.isFinite(arg),'Canvas '+method+' received a non-finite coordinate');
 commands.push({method,args});
};
canvas.getContext=kind=>{assert.equal(kind,'2d');return recording};

const base=JSON.parse(fs.readFileSync(path.join(checksDir,'ui_fixture.json'),'utf8'));
let data=clone(base);
data.symbols={XAUUSD:data.symbols.XAUUSD,EURUSD:data.symbols.EURUSD};
data.catalog=data.catalog.filter(c=>Object.hasOwn(data.symbols,c.symbol));
data.scanner={...data.scanner,watchlist_mode:'market_watch',custom_symbols:[],focus_symbol:'XAUUSD',total_visible:2};
data.selected_symbol='XAUUSD';data.alerts=[];
const requests=[],notices=[],windowListeners={},timers=[],resizeObservers=[];
const colors={'--bg':'#0b101a','--muted':'#9aaac2','--line':'#293448','--accent':'#a58aff','--accent2':'#42d6b4','--green':'#42d6b4','--red':'#ff7589'};
const context={console,document,Option,Date,Number,Map,Set,Object,Array,String,Math,JSON,Promise,AbortSignal,URL,Error,encodeURIComponent,structuredClone,HTMLElement:E,
 Event:class{constructor(type,args={}){this.type=type;Object.assign(this,args)}},location:{protocol:'http:'},
 setInterval:()=>0,setTimeout:(fn,ms)=>{timers.push({fn,ms});return timers.length},clearTimeout:()=>{},queueMicrotask,requestAnimationFrame:fn=>{fn();return 1},cancelAnimationFrame:()=>{},matchMedia:()=>({matches:true}),
 getComputedStyle:el=>({getPropertyValue:key=>colors[key]||'',overflow:el.style.overflow||'',display:el.hidden?'none':'block'}),confirm:()=>true,notice:(message,error)=>notices.push({message,error}),plan:{maxRisk:1},pairs:['XAU/USD','EUR/USD'],db:null,
 resetEntry:()=>{},resetMarket:()=>{},gateUpdate:()=>{},tab:name=>{context.activeTab=name},activeTab:'live',write:()=>Promise.resolve(),
 innerWidth:1440,innerHeight:900,devicePixelRatio:2,scrollX:0,scrollY:850,
 fetch:async(url,opts={})=>{
  requests.push({url,opts});assert(!opts.method||opts.method==='GET','Chart interactions must not mutate scanner settings');
  const response=clone(data),requested=new URL(url,'http://127.0.0.1').searchParams.get('symbol');
  response.selected_symbol=response.symbols[requested]?requested:'XAUUSD';
  for(const [symbol,p]of Object.entries(response.symbols))if(symbol!==response.selected_symbol)delete p.analysis;
  return {ok:true,json:async()=>response};
 }
};
context.window=context;context.globalThis=context;
context.addEventListener=(type,callback)=>(windowListeners[type]??=[]).push(callback);
context.removeEventListener=(type,callback)=>{windowListeners[type]=(windowListeners[type]||[]).filter(f=>f!==callback)};
context.scrollTo=(x,y)=>{if(typeof x==='object'){context.scrollX=x.left??context.scrollX;context.scrollY=x.top??context.scrollY}else{context.scrollX=x;context.scrollY=y}};
context.ResizeObserver=class{constructor(fn){this.fn=fn;resizeObservers.push(this)}observe(target){this.target=target}unobserve(){}disconnect(){this.target=null}};
document.fullscreenElement=null;document.fullscreenEnabled=true;
E.prototype.requestFullscreen=async function(){document.fullscreenElement=this;document.dispatchEvent({type:'fullscreenchange'})};
document.exitFullscreen=async()=>{document.fullscreenElement=null;document.dispatchEvent({type:'fullscreenchange'})};
vm.createContext(context);
const instrumentHelpers=scripts[0].slice(scripts[0].indexOf('let persistedInstrumentKey='),scripts[0].indexOf('function checks('));
context.$=id=>document.getElementById(id);context.options=(el,items,first)=>{el.replaceChildren();if(first!==undefined)el.add(new Option(first,''));for(const item of items)el.add(new Option(item,item));};
vm.runInContext(instrumentHelpers,context);
elements.liveTF.value='5m';elements.scanMode.value='market_watch';
const scanner=scripts.find(s=>s.includes('window.AuroraLiveGuides='));assert(scanner,'Production scanner controller is present');
vm.runInContext(scanner,context);
const settle=async()=>{for(let i=0;i<40;i++)await Promise.resolve()};
const emit=(target,type,props={})=>{const event={type,bubbles:true,...props};target.dispatchEvent(event);return event};
const pointer=(type,x,y,props={})=>emit(canvas,type,{pointerId:7,pointerType:'mouse',button:0,buttons:type==='pointerup'?0:1,clientX:40+x,clientY:100+y,offsetX:x,offsetY:y,...props});
const refresh=async()=>{await elements.liveRefresh.onclick();await settle()};
const resize=()=>{for(const callback of windowListeners.resize||[])callback({type:'resize'});for(const observer of resizeObservers)if(observer.target)observer.fn([{target:observer.target}])};
const descendants=el=>el.children.flatMap(c=>[c,...descendants(c)]);
const closeEnough=(a,b,message,tolerance=1e-8)=>assert(Math.abs(a-b)<=Math.max(1,Math.abs(a),Math.abs(b))*tolerance,message+': '+a+' vs '+b);

const axisPointer=(type,x,y,props={})=>emit(elements.livePriceScale,type,{pointerId:7,pointerType:'mouse',button:0,buttons:type==='pointerup'?0:1,isPrimary:true,clientX:40+x,clientY:100+y,offsetX:x,offsetY:y,...props});
function state(){return context.AuroraChart.getState()}
function validRange(s=state()){
 assert(s.range&&Number.isFinite(s.range.lo)&&Number.isFinite(s.range.hi)&&s.range.hi>s.range.lo,'Displayed range is finite and increasing');
 return s.range.hi-s.range.lo;
}
function manualDrag(delta){
 const s=state(),x=s.plot.right+Math.min(15,(canvas.clientWidth-s.plot.right)/2),y=(s.plot.top+s.plot.bottom)/2;
 axisPointer('pointerdown',x,y);axisPointer('pointermove',x,y+delta);axisPointer('pointerup',x,y+delta);
 return state();
}
function finishNativeCancel(){
 const cancel=emit(elements.chartDialog,'cancel',{bubbles:false});
 // Native dialog's default Escape action closes after an uncancelled `cancel`.
 if(!cancel.defaultPrevented&&elements.chartDialog.open)elements.chartDialog.close();
}

(async()=>{
 await settle();
 assert(context.AuroraChart&&typeof context.AuroraChart.getState==='function','Chart exposes read-only interaction state for diagnostics');
 for(const id of ['liveExpand','liveAutoScale','livePriceScale','liveChartSurface','chartDialog','chartPlaceholder'])assert(elements[id],'Expected chart control '+id);
 let initial=state();
 assert.equal(initial.expanded,false);assert.equal(initial.scaleMode,'auto');assert.equal(initial.symbol,'XAUUSD');assert.equal(initial.timeframe,'5m');assert.equal(initial.count,75);assert.equal(initial.offset,0);assert.equal(initial.dragging,null);
 const firstSpan=validRange(initial);assert(firstSpan>0);assert(initial.plot.right>initial.plot.left&&initial.plot.bottom>initial.plot.top);
 assert.equal(canvas.width,canvas.clientWidth*context.devicePixelRatio);assert.equal(canvas.height,canvas.clientHeight*context.devicePixelRatio);
 const exposed=state();exposed.range.lo=-1e99;assert.notEqual(state().range.lo,-1e99,'State inspection cannot mutate the active view');
 assert.equal(document.querySelectorAll('#liveChart').length,1);
 console.log('PASS: real chart draws finite candles at device-pixel ratio and exposes isolated read-only state');

 const ax=initial.plot.right+15,ay=(initial.plot.top+initial.plot.bottom)/2;
 axisPointer('pointerdown',ax,ay,{button:2,buttons:2});assert.equal(state().dragging,null,'Right click must not start price scaling');
 axisPointer('pointerdown',ax,ay,{isPrimary:false});assert.equal(state().dragging,null,'A secondary pointer must not steal the gesture');
 axisPointer('pointerdown',ax,ay);assert.equal(state().dragging,'scale');
 axisPointer('pointermove',ax,ay-70);let up=state();assert.equal(up.scaleMode,'manual');assert(validRange(up)<firstSpan,'Dragging upward stretches candles by reducing the shown price span');assert.equal(up.offset,initial.offset);assert.equal(up.count,initial.count);
 const spanBeforeOtherPointer=validRange(up);axisPointer('pointermove',ax,ay+160,{pointerId:99});closeEnough(validRange(),spanBeforeOtherPointer,'Other pointer IDs cannot change the active scale');
 axisPointer('pointermove',ax,ay+70);assert(validRange()>firstSpan,'Dragging downward compresses candles by increasing the shown price span');
 axisPointer('pointerup',ax,ay+70);assert.equal(state().dragging,null);assert.notEqual(elements.livePriceScale.capturedPointer,7);assert.notEqual(canvas.capturedPointer,7);
 const manual=state();assert(manual.manualScale&&Number.isFinite(manual.manualScale.center)&&manual.manualScale.span>0);
 const oldLow=manual.range.lo,oldHigh=manual.range.hi;
 const bars=data.symbols.XAUUSD.analysis.frames['5m'].bars,last=bars.at(-1);bars.push({...last,t:last.t+300,end:last.end+300,o:last.c,c:last.c+50,h:last.c+51,l:last.c-.1});bars.shift();
 await refresh();assert.equal(state().scaleMode,'manual');closeEnough(state().range.lo,oldLow,'Polling preserves the manually fixed lower price');closeEnough(state().range.hi,oldHigh,'Polling preserves the manually fixed upper price');
 console.log('PASS: price-axis drag scales independently, rejects unrelated pointers and survives quote/candle polling');

 const beforePan=state(),px=(beforePan.plot.left+beforePan.plot.right)/2,py=(beforePan.plot.top+beforePan.plot.bottom)/2;
 pointer('pointerdown',px,py,{isPrimary:true});assert.equal(state().dragging,'pan');pointer('pointermove',px+120,py,{isPrimary:true});pointer('pointerup',px+120,py,{isPrimary:true});
 assert(state().offset>beforePan.offset,'Dragging candle area still pans time');assert.equal(state().count,beforePan.count);assert.equal(state().scaleMode,'manual');closeEnough(state().range.lo,oldLow,'Time panning keeps manual scale');
 let s=state();const beforeNormalCount=s.count;
 const normal=emit(canvas,'wheel',{deltaY:-50,altKey:false,ctrlKey:false,metaKey:false});assert(!normal.defaultPrevented);assert.equal(state().count,beforeNormalCount);
 const browserZoom=emit(canvas,'wheel',{deltaY:-50,altKey:false,ctrlKey:true,metaKey:false});assert(!browserZoom.defaultPrevented);assert.equal(state().count,beforeNormalCount);
 const modified=emit(canvas,'wheel',{deltaY:-50,altKey:true,ctrlKey:false,metaKey:false});assert(modified.defaultPrevented);assert(state().count<beforeNormalCount);assert.equal(state().scaleMode,'manual');
 const savedHorizontal={count:state().count,offset:state().offset};elements.liveAutoScale.click();assert.equal(state().scaleMode,'auto');assert.equal(state().manualScale,null);assert.equal(state().count,savedHorizontal.count);assert.equal(state().offset,savedHorizontal.offset);validRange();
 manualDrag(-35);assert.equal(state().scaleMode,'manual');s=state();emit(elements.livePriceScale,'dblclick',{clientX:40+s.plot.right+10,clientY:100+(s.plot.top+s.plot.bottom)/2});assert.equal(state().scaleMode,'auto');assert.equal(state().count,savedHorizontal.count);assert.equal(state().offset,savedHorizontal.offset);
 if(elements.livePriceScale.listeners.keydown?.length){
  elements.livePriceScale.focus();const autoSpan=validRange();const keyboard=emit(elements.livePriceScale,'keydown',{key:'ArrowUp'});assert(keyboard.defaultPrevented);assert.equal(state().scaleMode,'manual');assert(validRange()<autoSpan);
  emit(elements.livePriceScale,'keydown',{key:'Home'});assert.equal(state().scaleMode,'auto');
 }
 console.log('PASS: plot panning and Alt-wheel time zoom remain separate; Auto and axis double-click reset only the vertical scale');

 // Plot dragging translates prices at a fixed span. It must follow the hand,
 // work diagonally, and keep ordinary horizontal mouse jitter in auto mode.
 elements.liveAutoScale.click();
 let panStart=state(),panX=(panStart.plot.left+panStart.plot.right)/2,panY=(panStart.plot.top+panStart.plot.bottom)/2;
 pointer('pointerdown',panX,panY,{isPrimary:true});pointer('pointermove',panX+50,panY+2,{isPrimary:true});pointer('pointerup',panX+50,panY+2,{isPrimary:true});
 assert.equal(state().scaleMode,'auto','Two pixels of vertical jitter during time panning must leave auto-fit enabled');
 assert(state().offset>panStart.offset,'A horizontal drag still pans while auto-fit remains enabled');
 panStart=state();panX=(panStart.plot.left+panStart.plot.right)/2;panY=(panStart.plot.top+panStart.plot.bottom)/2;
 const beforeVerticalSpan=validRange(panStart),fixedPrice=(panStart.range.lo+panStart.range.hi)/2;
 const screenY=(price,s)=>s.plot.bottom-(price-s.range.lo)/(s.range.hi-s.range.lo)*(s.plot.bottom-s.plot.top);
 pointer('pointerdown',panX,panY,{isPrimary:true,pointerType:'touch'});pointer('pointermove',panX,panY-60,{isPrimary:true,pointerType:'touch'});
 let vertical=state();assert.equal(vertical.scaleMode,'manual');closeEnough(validRange(vertical),beforeVerticalSpan,'Plot panning never changes candle height');
 assert(vertical.manualScale.center<fixedPrice,'Upward plot drag decreases the price centre');
 closeEnough(screenY(fixedPrice,vertical),screenY(fixedPrice,panStart)-60,'An upward plot drag moves the same price upward with the pointer');
 assert.equal(vertical.offset,panStart.offset,'Pure vertical panning does not change the time window');assert.equal(vertical.count,panStart.count);
 pointer('pointermove',panX,panY+90,{isPrimary:true,pointerId:999});closeEnough(state().range.lo,vertical.range.lo,'A second pointer cannot move the price view');
 pointer('pointermove',panX,NaN,{isPrimary:true});closeEnough(state().range.lo,vertical.range.lo,'Invalid coordinates cannot corrupt a translated range');
 pointer('pointerup',panX,panY-60,{isPrimary:true,pointerType:'touch'});assert.equal(state().dragging,null);
 await refresh();closeEnough(state().range.lo,vertical.range.lo,'Polling keeps the vertically panned lower price');closeEnough(state().range.hi,vertical.range.hi,'Polling keeps the vertically panned upper price');
 const diagonalStart=state();panX=(diagonalStart.plot.left+diagonalStart.plot.right)/2;panY=(diagonalStart.plot.top+diagonalStart.plot.bottom)/2;
 pointer('pointerdown',panX,panY,{isPrimary:true});pointer('pointermove',panX+70,panY+45,{isPrimary:true});
 const diagonal=state();assert(diagonal.offset>diagonalStart.offset,'Diagonal plot drag pans through time');
 closeEnough(validRange(diagonal),validRange(diagonalStart),'Diagonal motion preserves vertical zoom');
 closeEnough(screenY(fixedPrice,diagonal),screenY(fixedPrice,diagonalStart)+45,'Downward diagonal motion moves the same price downward');
 pointer('pointercancel',panX+70,panY+45,{isPrimary:true});assert.equal(state().dragging,null,'Pointer cancellation ends plot panning');assert.notEqual(canvas.capturedPointer,7);
 const translatedHorizontal={offset:state().offset,count:state().count};elements.liveAutoScale.click();assert.equal(state().scaleMode,'auto');assert.equal(state().offset,translatedHorizontal.offset);assert.equal(state().count,translatedHorizontal.count);
 assert(source.includes('#liveChartPanel .live-chart-surface #liveChart{width:100%;height:100%;display:block;touch-action:none'),'The canvas reserves touch dragging for chart panning');
 console.log('PASS: vertical and diagonal plot dragging follows the pointer at fixed zoom, survives polling, handles cancellation and ignores horizontal jitter');

 manualDrag(-40);elements.liveTF.value='15m';emit(elements.liveTF,'change');assert.equal(state().timeframe,'15m');assert.equal(state().scaleMode,'auto');assert.equal(state().offset,0);validRange();
 manualDrag(-30);elements.livePair.value='EURUSD';await elements.livePair.onchange();await settle();assert.equal(state().symbol,'EURUSD');assert.equal(state().scaleMode,'auto');validRange();
 manualDrag(-40);delete data.symbols.EURUSD;data.catalog=data.catalog.filter(c=>c.symbol!=='EURUSD');await refresh();assert.equal(state().symbol,'XAUUSD');assert.equal(state().scaleMode,'auto','Automatic replacement of a disappeared market must discard its old manual range');
 assert.equal(data.scanner.watchlist_mode,'market_watch','Chart selection did not change scan scope');
 console.log('PASS: explicit market/timeframe changes and automatic market fallback reset symbol-specific price scaling');

 elements.liveTF.value='5m';emit(elements.liveTF,'change');manualDrag(-40);
 const beforeExpand=state(),parent=elements.liveChartPanel.parentNode,priorOverflow=document.body.style.overflow||'';
 elements.liveExpand.focus();elements.liveExpand.click();await settle();assert.equal(state().expanded,true);assert(elements.chartDialog.contains(elements.liveChartPanel));assert.equal(document.querySelectorAll('#liveChart').length,1,'Expanded view moves, rather than duplicates, the live chart');
 assert(elements.chartDialog.open||elements.chartDialog.classList.contains('chart-dialog-fallback'),'Expanded workspace is displayed');
 assert.equal(state().scaleMode,'manual');closeEnough(state().range.lo,beforeExpand.range.lo,'Expansion retains lower manual price');closeEnough(state().range.hi,beforeExpand.range.hi,'Expansion retains upper manual price');assert.equal(state().count,beforeExpand.count);assert.equal(state().offset,beforeExpand.offset);
 canvas.clientWidth=1400;canvas.clientHeight=720;resize();assert(state().plot.right>beforeExpand.plot.right);assert(state().plot.bottom>beforeExpand.plot.bottom);assert.equal(canvas.width,2800);assert.equal(canvas.height,1440);closeEnough(state().range.lo,beforeExpand.range.lo,'Resizing an expanded chart preserves manual scale');
 elements.liveExpand.click();await settle();assert.equal(state().expanded,false);assert.equal(elements.liveChartPanel.parentNode,parent);assert.equal(document.querySelectorAll('#liveChart').length,1);assert.equal(document.activeElement,elements.liveExpand,'Restoring returns focus to the expansion control');assert.equal(document.body.style.overflow||'',priorOverflow);
 const visualPanels=elements.live.children.filter(el=>el.classList.contains('panel'));assert.equal(visualPanels.at(-1),elements.liveChartPanel,'Restored chart remains the final scanner panel');
 elements.liveExpand.click();await settle();finishNativeCancel();await settle();assert.equal(state().expanded,false,'Dialog Escape/cancel cleanup restores chart state');assert.equal(elements.liveChartPanel.parentNode,parent);
 const showModal=elements.chartDialog.showModal;elements.chartDialog.showModal=undefined;
 elements.liveExpand.click();await settle();assert.equal(state().expanded,true,'Expansion remains usable without native dialog.showModal');
 emit(document,'keydown',{key:'Escape'});await settle();assert.equal(state().expanded,false,'Fallback overlay handles Escape');assert.equal(elements.liveChartPanel.parentNode,parent);assert.equal(document.body.style.overflow||'',priorOverflow);assert.equal(document.activeElement,elements.liveExpand);
 elements.chartDialog.showModal=showModal;canvas.clientWidth=1000;canvas.clientHeight=420;resize();
 closeEnough(state().range.lo,beforeExpand.range.lo,'Expansion and restores do not discard manual scale');
 console.log('PASS: expand/restore, resize, native cancel and fallback Escape preserve one chart, focus, scroll state and manual range');

 // A historical origin candle exists before its later BOS confirmation. The
 // optional model overlay must not expose that future-confirmed zone while the
 // user pans to a window ending between the origin and confirmation.
 const savedZoneFrame=clone(data.symbols.XAUUSD.analysis.frames['5m']);
 const savedToggles=Object.fromEntries(['liveZones','livePriorZones','liveFVG','liveBreaks'].map(id=>[id,elements[id].checked]));
 const zoneFrame=data.symbols.XAUUSD.analysis.frames['5m'];
 zoneFrame.bars=zoneFrame.bars.map((bar,i)=>({...bar,o:2000+(i%8)*.1,h:2001.1,l:1999.8,c:2000.15+(i%8)*.1}));
 const originIndex=90,confirmIndex=120;
 Object.assign(zoneFrame.bars[originIndex],{o:2000.9,h:2001.3,l:2000.75,c:2000.8});
 zoneFrame.bos={d:-1,t:zoneFrame.bars[confirmIndex].end,bar:zoneFrame.bars[confirmIndex].t,zone:{t:zoneFrame.bars[originIndex].t,lo:zoneFrame.bars[originIndex].l,hi:zoneFrame.bars[originIndex].h}};
 elements.liveZones.checked=true;elements.livePriorZones.checked=false;elements.liveFVG.checked=false;elements.liveBreaks.checked=false;
 elements.liveReset.click();commands.length=0;await refresh();
 const modelLabels=()=>commands.filter(c=>c.method==='fillText'&&String(c.args[0]).startsWith('Model OB'));
 const broadPlotRects=()=>commands.filter(c=>c.method==='fillRect'&&c.args[0]>=state().plot.left&&c.args[0]<state().plot.right&&c.args[2]>state().plot.dx);
 assert(modelLabels().length>0,'Model OB is available in the latest window after its confirmation');
 let history=state(),hx=(history.plot.left+history.plot.right)/2,hy=(history.plot.top+history.plot.bottom)/2;
 const beforeConfirmationOffset=zoneFrame.bars.length-confirmIndex;
 pointer('pointerdown',hx,hy,{isPrimary:true});commands.length=0;
 pointer('pointermove',hx+beforeConfirmationOffset*history.plot.dx,hy,{isPrimary:true});pointer('pointerup',hx+beforeConfirmationOffset*history.plot.dx,hy,{isPrimary:true});
 assert.equal(state().offset,beforeConfirmationOffset);
 const historicalEnd=zoneFrame.bars[zoneFrame.bars.length-state().offset-1];
 assert(historicalEnd.end<zoneFrame.bos.t&&historicalEnd.t>zoneFrame.bos.zone.t,'Visible end falls after the origin and before BOS confirmation');
 assert.equal(modelLabels().length,0,'A future BOS must not draw the Model OB label in an earlier chart window');
 assert.equal(broadPlotRects().length,0,'A future BOS must not shade its model-zone rectangle in an earlier chart window');
 assert.equal(commands.filter(c=>c.method==='strokeRect').length,0,'A future BOS must not outline its origin candle yet');
 history=state();hx=(history.plot.left+history.plot.right)/2;hy=(history.plot.top+history.plot.bottom)/2;
 pointer('pointerdown',hx,hy,{isPrimary:true});commands.length=0;
 pointer('pointermove',hx-history.plot.dx,hy,{isPrimary:true});pointer('pointerup',hx-history.plot.dx,hy,{isPrimary:true});
 assert.equal(state().offset,beforeConfirmationOffset-1);
 assert.equal(zoneFrame.bars[zoneFrame.bars.length-state().offset-1].end,zoneFrame.bos.t,'Visible window now ends on the confirming completed candle');
 assert.equal(modelLabels().length,1,'The model label appears when its confirming candle becomes visible');
 assert.equal(broadPlotRects().length,1,'The model zone receives its single rectangle only at confirmation');
 assert.equal(commands.filter(c=>c.method==='strokeRect').length,1,'The known origin candle is outlined at confirmation');
 data.symbols.XAUUSD.analysis.frames['5m']=savedZoneFrame;
 for(const [id,checked]of Object.entries(savedToggles))elements[id].checked=checked;
 await refresh();elements.liveReset.click();
 console.log('PASS: optional Model OB label, zone shading and origin outline stay hidden before BOS confirmation and appear on its confirming candle');

 // A large manual range can legitimately outlive a previously volatile window.
 // A new quiet window must not force that range into its much smaller auto-fit
 // bounds when the user resumes dragging or uses the keyboard.
 const wide=manualDrag(1e9),wideSpan=validRange(wide);
 assert(wideSpan>100,'Fixture creates a visibly wide manual range before the window quietens');
 const quietPrice=data.symbols.XAUUSD.quote.bid;
 for(const bar of data.symbols.XAUUSD.analysis.frames['5m'].bars)Object.assign(bar,{o:quietPrice,h:quietPrice+.0002,l:quietPrice-.0002,c:quietPrice});
 await refresh();assert.equal(state().scaleMode,'manual');closeEnough(validRange(),wideSpan,'A quiet replacement window preserves the existing manual range');
 const gentle=manualDrag(-.5),gentleSpan=validRange(gentle);
 assert(gentleSpan<wideSpan&&gentleSpan>wideSpan*.98,'A tiny upward drag shrinks smoothly instead of snapping to quiet-window auto limits');
 const beforeKey=gentleSpan;emit(elements.livePriceScale,'keydown',{key:'ArrowUp'});const afterKey=validRange();
 assert(afterKey<beforeKey&&afterKey>beforeKey*.7,'A keyboard zoom step remains gradual after the auto range has narrowed');
 assert.equal(state().symbol,wide.symbol);assert.equal(state().timeframe,wide.timeframe);assert.equal(state().count,wide.count);assert.equal(state().offset,wide.offset);
 console.log('PASS: resumed drag and keyboard zoom remain smooth after a wide manual view receives a much quieter window');

 manualDrag(1e9);validRange();assert.equal(state().dragging,null);assert(state().manualScale.span>0&&Number.isFinite(state().manualScale.span),'Extreme compression is clamped');
 manualDrag(-1e9);validRange();assert(state().manualScale.span>0&&Number.isFinite(state().manualScale.span),'Extreme expansion is clamped');
 let p=state();axisPointer('pointerdown',p.plot.right+10,(p.plot.top+p.plot.bottom)/2);assert.equal(state().dragging,'scale');axisPointer('pointercancel',p.plot.right+10,(p.plot.top+p.plot.bottom)/2);assert.equal(state().dragging,null,'Pointer cancellation ends a scale gesture');
 elements.liveReset.click();assert.equal(state().scaleMode,'auto');assert.equal(state().count,75);assert.equal(state().offset,0);
 // A flat instrument still has a nonzero auto range. Large precise prices need
 // a measured gutter rather than the previous fixed 77-pixel allocation.
 const frame=data.symbols.XAUUSD.analysis.frames['5m'];
 for(const b of frame.bars)Object.assign(b,{o:100000000.12345678,h:100000000.12345678,l:100000000.12345678,c:100000000.12345678});
 data.symbols.XAUUSD.quote.digits=8;commands.length=0;await refresh();validRange();
 const ticks=commands.filter(c=>c.method==='fillText'&&/^[-+]?\d+\.\d+$/.test(String(c.args[0])));assert(ticks.length>0,'Price-axis labels are drawn');
 const widest=Math.max(...ticks.map(c=>recording.measureText(c.args[0]).width));assert(canvas.clientWidth-state().plot.right>=widest,'Axis gutter accommodates high-precision price labels');
 data.symbols.XAUUSD.live=false;data.symbols.XAUUSD.feed_state='STALE';await refresh();assert(elements.liveChartTitle.textContent.includes('cached/offline'));assert.equal(state().expanded,false);
 frame.bars=[];await refresh();assert.equal(state().range,null,'An empty chart does not expose an old plotted range');assert.equal(state().plot,null);
 axisPointer('pointerdown',990,200);assert.equal(state().dragging,null,'A missing price plot cannot start a stale gesture');
 assert.equal(document.querySelectorAll('#liveChart').length,1);assert(requests.every(r=>!r.opts.method||r.opts.method==='GET'));
 console.log('PASS: scale limits, pointer cancellation, flat/high-precision prices, stale captions and empty-data guards');
 console.log('Chart interaction checks completed. Native browser rendering, real pointer hardware and live MT5 were not exercised.');
})().catch(error=>{console.error(error);process.exitCode=1});
