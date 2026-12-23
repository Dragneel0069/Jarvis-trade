'use strict';
// Production chart-only zone selection with finite, completed candle fixtures.
const fs=require('fs'),path=require('path'),vm=require('vm'),assert=require('assert');
const file=process.argv[2]||path.join(__dirname,'..','SMT_Trading_Journal.html');
const html=fs.readFileSync(file,'utf8'),start=html.indexOf('window.AuroraChartZones=(()=>{'),end=html.indexOf('\n})();',start)+6;
assert(start>=0&&end>start,'Chart-zone module exists');
const context={window:{}};vm.createContext(context);vm.runInContext(html.slice(start,end),context);
const select=(frame,visible=frame.bars)=>JSON.parse(JSON.stringify(context.window.AuroraChartZones.select(frame,visible)));
const clone=x=>JSON.parse(JSON.stringify(x));
const bars=Array.from({length:12},(_,i)=>({t:1000+i*60,end:1060+i*60,o:100,h:102,l:98,c:100,v:10}));
Object.assign(bars[0],{o:113,h:120,l:110,c:112});
Object.assign(bars[1],{o:108,h:109,l:104,c:105});
Object.assign(bars[5],{o:84,h:85,l:80,c:84});
Object.assign(bars[6],{o:93,h:95,l:90,c:92});
const zone=(i,confirm,d,extra={})=>({d,origin_t:bars[i].t,origin_end:bars[i].end,confirmed_t:bars[confirm].end,lo:bars[i].l,hi:bars[i].h,status:'unbroken',coverage_complete:true,origin_verified:true,bounds_source:'origin_candle',...extra});
const frame={bars:clone(bars),zones:[zone(0,2,-1),zone(1,3,-1,{lo:1,hi:200}),zone(5,7,1),zone(6,8,1)],events:[]};
let result=select(frame);assert.equal(result.length,2);
const supply=result.find(z=>z.d===-1),demand=result.find(z=>z.d===1);
assert.equal(supply.origin_t,bars[1].t);assert.equal(supply.lo,104);assert.equal(supply.hi,109);
assert.equal(demand.origin_t,bars[6].t);assert.equal(demand.lo,90);assert.equal(demand.hi,95);
assert(result.every(z=>z.t===z.origin_t),'Rectangles begin at the origin candle');
console.log('PASS: only the nearest supply and demand are selected, with exact single-candle wick bounds');

const atEarlier=select(frame,frame.bars.slice(0,3));assert.equal(atEarlier.length,1);assert.equal(atEarlier[0].origin_t,bars[0].t);
const beforeAny=select(frame,frame.bars.slice(0,2));assert.equal(beforeAny.length,0);
const later={...frame,zones:[zone(1,3,-1,{confirmed_t:99999})]};assert.equal(select(later).length,0);
console.log('PASS: no zone is visible before its confirmed structure timestamp');

const broken=clone(frame);broken.zones=[zone(1,3,-1),zone(1,9,-1)];broken.bars[7].c=111;broken.bars[7].h=112;
assert.equal(select(broken).length,0,'A later duplicate cannot erase a completed distal close break');
const wick=clone(frame);wick.zones=[zone(1,3,-1)];wick.bars[9].h=115;wick.bars[9].c=109;
assert.equal(select(wick).length,1,'A wick and equality do not invalidate supply');
const demandBreak=clone(frame);demandBreak.zones=[zone(6,8,1)];demandBreak.bars[10].c=89;demandBreak.bars[10].l=88;
assert.equal(select(demandBreak).length,0);
console.log('PASS: strict completed-close lifecycle is retained, including duplicate origins');

const flat=clone(frame);flat.zones=[zone(1,3,-1)];Object.assign(flat.bars[10],{o:110,h:110,l:110,c:110});
assert.equal(select(flat).length,0,'A flat closed candle can invalidate supply');
assert.equal(select(flat,flat.bars.slice(0,10)).length,1,'A later close cannot erase a valid reference at an earlier visible cutoff');
const tombstone=clone(frame);tombstone.zones=[zone(1,3,-1,{status:'invalidated',invalidated_t:bars[7].end}),zone(1,9,-1)];
assert.equal(select(tombstone).length,0,'A later event cannot erase an explicit earlier invalidation');
assert.equal(select(tombstone,tombstone.bars.slice(0,7)).length,1,'A known later invalidation does not leak into an earlier cutoff');
console.log('PASS: flat candles invalidate, explicit invalidations survive duplicates and future closes do not affect earlier windows');

const missing=clone(frame);missing.zones=[zone(1,3,-1,{origin_t:1,origin_end:61,origin_verified:false,bounds_source:'unverified_event'})];
assert.equal(select(missing).length,0,'Unverified off-screen origin is not drawn');
missing.zones[0].origin_verified=true;missing.zones[0].bounds_source='origin_candle';
assert.equal(select(missing).length,1,'Backend-verified origin can be outside the display history');
missing.zones[0].coverage_complete=false;assert.equal(select(missing).length,0,'Unknown survival coverage is not drawn');
console.log('PASS: off-screen references require verified one-candle provenance and known lifecycle coverage');

const native={bars:clone(bars),zones:[],events:[{d:-1,t:bars[3].end,zone:{t:bars[1].t,lo:1,hi:200}}]};native.bos=native.events[0];
result=select(native);assert.equal(result.length,1);assert.equal(result[0].lo,104);assert.equal(result[0].hi,109);
native.bars[10].c=110;native.bars[10].h=111;assert.equal(select(native).length,0);
console.log('PASS: Daily/1m and older-frame event fallback uses actual candles, deduplicates and respects invalidation');

const unchanged=JSON.stringify(frame);select(frame);assert.equal(JSON.stringify(frame),unchanged);
for(const invalid of [null,{}, {bars:[],zones:frame.zones}])assert.equal(select(invalid,[]).length,0);
assert(html.includes('SUPPLY')&&html.includes('DEMAND')&&html.includes('1 candle'));
assert(!/<input id="liveZones"[^>]*checked/.test(html),'Extra model OB is optional, off by default');
assert(!html.includes('id="contextWatchList"')&&!html.includes('id="contextZoneList"'));
console.log('PASS: rendering is read-only, duplicate model overlays default off and supply watch panels are removed');
