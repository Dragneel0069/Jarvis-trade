"use strict";
window.jarvisLab = (() => {
  const el = id => document.getElementById(id);
  let lastJob=null;
  let active="overview", lastReport=null, lastResult=null, lastKey=null, request=0, job=null, flowTimer=null;
  const fmt=v=>v===null||v===undefined?"—":typeof v==="number"?Number(v.toFixed(4)).toLocaleString("en-IN"):String(v);
  const cell=v=>"<td>"+esc(fmt(v))+"</td>";
  function table(headers,rows){
    return "<table><thead><tr>"+headers.map(x=>"<th>"+esc(x)+"</th>").join("")+"</tr></thead><tbody>"+rows.map(r=>"<tr>"+r.map(cell).join("")+"</tr>").join("")+"</tbody></table>";
  }
  function metric(node,vals){
    node.innerHTML=Object.entries(vals).map(([k,v])=>'<div class="lab-metric"><small>'+esc(k)+'</small><b>'+esc(fmt(v))+'</b></div>').join("");
  }
  function line(node,values,label){
    if(!values.length){node.textContent="No observations";return;}
    const lo=Math.min(...values),hi=Math.max(...values),span=hi-lo||1;
    const points=values.map((v,i)=>[10+980*i/Math.max(1,values.length-1),185-160*(v-lo)/span].join(",")).join(" ");
    node.innerHTML='<svg class="lab-plot" viewBox="0 0 1000 200" preserveAspectRatio="none" role="img" aria-label="'+esc(label)+'"><path d="M10 185H990" stroke="#778b9a"/><polyline fill="none" stroke="#5acfb4" stroke-width="2" vector-effect="non-scaling-stroke" points="'+points+'"/></svg><small>'+esc(label)+' · min '+esc(fmt(lo))+' / max '+esc(fmt(hi))+'</small>';
  }
  async function report(){
    if(!data?.key){el("labBasis").textContent="Waiting for verified account";return;}
    const id=++request,key=data.key;
    try{
      const r=await query("lab/report","&model="+encodeURIComponent(el("labModel").value)+"&symbol="+encodeURIComponent(el("labSymbol").value));
      if(id!==request||key!==data.key)return;
      lastReport=r;
      for(const [id,items,label] of [["labModel",r.models,"All strategies"],["labSymbol",r.symbols,"All symbols"]]){
        const select=el(id),old=select.value;
        select.replaceChildren(new Option(label,""),...items.map(x=>new Option(x,x)));
        if(items.includes(old))select.value=old;
      }
      const s=r.summary;
      metric(el("labSummary"),{"Closed trades":s.trades,"Win rate %":s.win_rate,"Net realized USD":s.net,"Realized drawdown USD":s.drawdown,"Profit factor":s.pf});
      line(el("labEquity"),s.curve,"Realized cumulative P/L");
      el("labBasis").textContent=r.basis;
      el("labBreakdown").innerHTML=table(["Strategy","Symbol","Trigger","Trades","Win %","Net USD","DD USD","PF"],r.breakdown.map(x=>[x.model,x.symbol,x.condition,x.trades,x.win_rate,x.net,x.drawdown,x.pf]));
      el("labPortfolio").innerHTML=table(["Strategy","Observed days","Net USD","DD USD"],r.portfolio.map(x=>[x.model,x.trades,x.net,x.drawdown]));
      el("labCorr").innerHTML=table(["Daily realized P/L",...r.correlation.names],r.correlation.values.map((row,i)=>[r.correlation.names[i],...row]));
      metric(el("labMonte"),r.monte_carlo);
      const allocation=el("labAllocation");
      allocation.replaceChildren();
      for(const name of r.correlation.names){
        const label=document.createElement("label"),input=document.createElement("input");
        label.textContent=name;input.type="number";input.min="0";input.max="100";input.step="1";
        input.value=(100/Math.max(1,r.correlation.names.length)).toFixed(2);input.dataset.model=name;label.append(input);allocation.append(label);
        input.oninput=()=>weighted(r);
      }
      weighted(r);
    }catch(e){el("labBasis").textContent=e.message;}
  }
  function weighted(r){
    const weights=[...el("labAllocation").querySelectorAll("input")].map(x=>[x.dataset.model,Math.max(0,Number(x.value)||0)]);
    const sum=weights.reduce((a,x)=>a+x[1],0);
    if(!sum){el("labAllocationResult").textContent="Set a positive allocation";return;}
    const daily=r.days.map((_,i)=>weights.reduce((a,[name,w])=>a+w/sum*r.daily_series[name][i],0));
    let equity=0,peak=0,dd=0;for(const x of daily){equity+=x;peak=Math.max(peak,equity);dd=Math.max(dd,peak-equity);}
    metric(el("labAllocationResult"),{"Weighted realized P/L":equity,"Weighted drawdown":dd,"Observed days":daily.length});
  }
  function download(name,content,type){
    const url=URL.createObjectURL(new Blob([content],{type}));
    const a=document.createElement("a");a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  el("labExport").onclick=()=>{
    if(!lastReport)return;
    const cols=["ticket","symbol","model","entry_condition","opened","closed","pnl","reason"];
    const csv=[cols,...lastReport.trades.map(r=>cols.map(k=>r[k]))].map(row=>row.map(v=>'"'+String(v??"").replaceAll('"','""')+'"').join(",")).join("\r\n");
    download("jarvis-lab-trades.csv",csv,"text/csv");
  };
  el("labDownload").onclick=()=>lastResult&&download("jarvis-research.json",JSON.stringify(lastResult,null,2),"application/json");
  el("labReplayChart").onclick=()=>{
    if(!lastJob||!lastResult||!data?.key)return;
    localStorage.setItem("strataId",data.key);
    window.open("/wickline/#"+new URLSearchParams({s:"STRATA:"+lastResult.symbol+"@"+lastJob,tf:"5m"}),"_blank","noopener");
  };
  function addRanked(){
    for(const [id,name] of Object.entries(data?.strategies||{})){
      if(!id.startsWith("strata")||Array.from(el("labBackModel").options).some(o=>o.value===id))continue;
      for(const field of ["labBackModel","labSecondary"])el(field).add(new Option(name,id));
    }
  }
  for(const option of el("labBackModel").options)el("labSecondary").add(new Option(option.textContent,option.value));
  el("labRun").onclick=async()=>{
    if(job)return;
    const key=data?.key;
    el("labRun").disabled=true;
    el("labDownload").disabled=true;el("labReplayChart").disabled=true;
    el("labRunStatus").textContent="Starting archived-tick research in a separate process…";
    try{
      const r=await query("lab/run","&symbol="+encodeURIComponent(el("labBackSymbol").value)+"&days="+el("labDays").value+"&model="+encodeURIComponent(el("labBackModel").value)+"&secondary="+encodeURIComponent(el("labSecondary").value));
      job=r.job;
      const poll=async()=>{
        try{
          if(key!==data?.key)throw Error("Account changed; reconnect to the originating account.");
          const status=await query("lab/job","&job="+job);
          if(status.status==="running"){el("labRunStatus").textContent="Scanning historical candles and replaying tick exits…";setTimeout(poll,1500);return;}
          if(status.status!=="complete")throw Error(status.result?.error||status.error||"Research failed");
          lastResult=status.result;lastJob=job;renderExperiment(lastResult);el("labDownload").disabled=false;el("labReplayChart").disabled=false;saved();
        }catch(e){el("labRunStatus").textContent=e.message;}
        job=null;el("labRun").disabled=false;
      };
      poll();
    }catch(e){el("labRunStatus").textContent=e.message;job=null;el("labRun").disabled=false;}
  };
  async function saved(){
    if(!data?.key)return;
    try{const result=await query("lab/saved"),select=el("labSaved"),old=select.value;
      select.replaceChildren(new Option("Choose a saved experiment",""),...result.map(r=>new Option(r.model+" · "+r.symbol+" · "+r.last.slice(0,10),r.job)));
      if(result.some(r=>r.job===old))select.value=old;
    }catch(e){el("labRunStatus").textContent=e.message;}
  }
  el("labLoadSaved").onclick=async()=>{
    const id=el("labSaved").value;
    if(!id)return;
    try{const status=await query("lab/job","&job="+id);
      if(status.status!=="complete")throw Error("Saved experiment unavailable");
      lastResult=status.result;lastJob=id;renderExperiment(lastResult);
      el("labDownload").disabled=false;el("labReplayChart").disabled=false;
    }catch(e){el("labRunStatus").textContent=e.message;}
  };
  function renderExperiment(r){
    el("labRunStatus").textContent=r.source+" · "+r.first+" → "+r.last+" · "+r.assumptions;
    el("labResults").innerHTML=table(["Variant","Trades","Win %","Net "+r.unit,"Realized DD","PF","Extra spread stress"],r.results.map(x=>[x.variant,x.trades,x.win_rate,x.net,x.drawdown,x.pf,x.extra_spread_stress_net]));
    el("labWalk").innerHTML=table(["Window","Selected before window","Variant","Trades","Net "+r.unit,"DD"],r.folds.flatMap(f=>Object.entries(f.metrics).map(([k,v])=>[f.window,f.selected_before_window||(f.window===1?"Training only":"Insufficient prior trades"),k,v.trades,v.net,v.drawdown])));
    el("labDecay").innerHTML=table(["Minutes after signal","Observations","Average signed return (bps)"],r.decay.map(x=>[x.minutes,x.samples,x.mean_bps]));
    el("labTrades").innerHTML=table(["Variant","Entry IST","Side","Entry","SL","Exit","Reason","Net "+r.unit],r.trades.slice(-100).map(x=>[x.variant,x.entry_IST,x.side,x.entry,x.initial_SL,x.exit,x.reason,x.net_usd]));
  }
  async function flow(){
    const sym=el("flowSymbol").value;
    try{
      const r=await api("/api/lab/flow?symbol="+sym);
      if(sym!==el("flowSymbol").value)return;
      el("flowStatus").textContent=r.source+" · "+r.trade_count+" recent trades · "+new Date().toLocaleTimeString();
      line(el("flowCvd"),r.cvd.map(v=>v[1]),"Cumulative signed taker volume");
      el("flowFootprint").innerHTML=table(["Price","Buy volume","Sell volume","Delta"],r.footprint.map(x=>[x.price,x.buy,x.sell,x.delta]));
      let book=[...r.book.asks.map(x=>[...x,"ask"]),...r.book.bids.map(x=>[...x,"bid"])];
      let max=Math.max(...book.map(x=>Number(x[1])),1);
      el("flowDepth").innerHTML=book.map(([p,v,t,side])=>'<div class="lab-depth"><i style="width:'+Math.min(100,100*Number(v)/max)+'%;background:'+(side==="ask"?"#ef657b":"#58cda6")+'"></i><span>'+esc(side+" "+p)+'</span><span>'+esc(v)+'</span></div>').join("");
      el("flowProfile").innerHTML=table(["Price","Executed volume","Delta"],r.volume_profile.map(x=>[x.price,x.buy+x.sell,x.delta]));
      const canvas=el("flowHeatmap"),ctx=canvas.getContext("2d");
      ctx.clearRect(0,0,canvas.width,canvas.height);
      const levels=r.heatmap.flatMap(x=>[...x.bids,...x.asks]),prices=levels.map(x=>Number(x[0]));
      const lo=Math.min(...prices),hi=Math.max(...prices),maxVol=Math.max(...levels.map(x=>Number(x[1])),1);
      const width=canvas.width/Math.max(1,r.heatmap.length);
      r.heatmap.forEach((sample,i)=>{for(const [side,entries] of [["bid",sample.bids],["ask",sample.asks]]){
        for(const row of entries){const y=(hi-Number(row[0]))/(hi-lo||1)*(canvas.height-4);
          const alpha=Math.min(1,.15+.85*Number(row[1])/maxVol);
          ctx.fillStyle=side==="bid"?"rgba(70,210,165,"+alpha+")":"rgba(239,101,123,"+alpha+")";
          ctx.fillRect(i*width,y,Math.max(1,width-1),4);
        }
      }});
      el("flowAbsorption").innerHTML=table(["Time","Delta","Price change"],r.absorption.map(x=>[new Date(x.time*1000).toLocaleTimeString(),x.delta,x.price_change]));
    }catch(e){el("flowStatus").textContent=e.message;}
  }
  el("flowRefresh").onclick=flow;el("flowSymbol").onchange=flow;
  el("flowAuto").onchange=()=>{clearInterval(flowTimer);if(el("flowAuto").checked)flowTimer=setInterval(()=>{if(view==="lab"&&active==="flow")flow()},10000)};
  let chartRequest=0;
  const source=el("labSource"), instrument=el("labContract");
  if(localStorage.jarvisChartSource==="KRAKEN")source.value="KRAKEN";
  async function refreshChart(){
    const id=++chartRequest, provider=source.value, previous=instrument.value;
    el("labPriceChart").replaceChildren();
    el("labOpenChart").disabled=true;
    instrument.replaceChildren();
    el("labChartStatus").textContent="Loading markets…";
    try {
      const catalog=await api("/api/live/catalog");
      if(id!==chartRequest)return;
      const markets=catalog.instruments.filter(i=>i.symbol.startsWith(provider+"_"));
      instrument.replaceChildren(...markets.map(i=>new Option(i.label+(i.status&&i.status!=="LIVE"?" · "+i.status:""),i.symbol)));
      if(!markets.length)throw Error("Elefin MT5 disconnected · Verify the account and scanner feed, then refresh markets.");
      if(markets.some(i=>i.symbol===previous))instrument.value=previous;
      const params=new URLSearchParams({symbol:instrument.value,interval:"5m"});
      el("labOpenChart").disabled=false;
      const r=await api("/api/live/candles?"+params,{headers:{"X-Workspace":catalog.workspace||""}});
      if(id!==chartRequest)return;
      el("labChartStatus").textContent=r.source+" · "+(r.is_live?"LIVE":"STALE")+" · "+r.candles.length+" bars · latest "+r.candles.at(-1).t+" UTC";
      line(el("labPriceChart"),r.candles.map(c=>c.c),r.label+" · 5m close");
    }catch(e){if(id===chartRequest)el("labChartStatus").textContent=e.message;}
  }
  setInterval(()=>{
    if(view==="lab" && active==="charts" && source.value==="ELEFIN" && !instrument.value)refreshChart();
  },15000);
  source.onchange=()=>{localStorage.jarvisChartSource=source.value;refreshChart();};
  instrument.onchange=el("labChartCheck").onclick=refreshChart;
  el("labOpenChart").onclick=()=>window.open("/wickline/#"+new URLSearchParams({s:"STRATA:"+instrument.value,tf:"5m"}),"_blank","noopener");
  el("paperSymbol").onchange=gold;
  let goldRequest=0;
  function clearGold(reason) {
    goldRequest++;
    el("goldStatus").textContent=reason;
    for(const id of ["goldMetrics","goldDecision","goldRecipes","goldVersion","goldValidation","goldSignals","goldExits"])el(id).replaceChildren();
    const rules=Object.entries(data?.strategies||{}).filter(([id])=>id.startsWith("strata"));
    if(rules.length)el("goldRecipes").innerHTML=table(["Strategy","Signal"],rules.map(([,name])=>[name,"Unavailable"]));
  }
  async function gold(){
    const key=data?.key, id=++goldRequest;
    if(!key)return clearGold("DISCONNECTED · Waiting for verified MT5 account");
    try {
      const select=el("paperSymbol"), old=select.value;
      select.replaceChildren(...data.rows.map(r=>new Option(r.name,r.name)));
      if(data.rows.some(r=>r.name===old))select.value=old;
      const r=await query("lab/gold","&symbol="+encodeURIComponent(select.value));
      if(id!==goldRequest || key!==data?.key)return;
      const v=r.validation, live=r.feed==="LIVE";
      el("goldStatus").textContent=[r.feed,r.mode,r.reason,r.time?new Date(r.time*1000).toISOString():""].filter(Boolean).join(" · ");
      metric(el("goldMetrics"),{"Market regime":live?r.regime:null,"Spread":live?r.spread:null,"Paper trades":r.count,"Net (quote units)":r.net,"Drift":r.drift?"Paused":r.count>=20?"Stable":"Collecting"});
      el("goldDecision").textContent=live?[r.decision,r.position?"Entry "+fmt(r.position.entry)+" · Mark P/L "+fmt(r.mark):""].filter(Boolean).join(" · "):"New entries paused";
      el("goldRecipes").innerHTML=table(["Rank","ID","Recipe","Side","Model score","Selected"],r.recipes.map(([k,name],i)=>{
        const s=live&&r.scores?.find(x=>x[0]===k);
        return [i+1,String(k),name,s?(s[1]>0?"Long":"Short"):null,s?fmt(s[2]*100)+"%":null,live&&r.selected?.includes(k)?"Yes":"—"];
      }));
      el("goldVersion").textContent=[v.version,v.test_days+" sessions through "+v.test_end,v.eligible?"Passed validation":"Failed validation"].join(" · ");
      el("goldValidation").innerHTML=table(["Filter","Trades","Wins","Net ($)","Stress ($)"],[["On",v.filtered],["Off",v.baseline]].map(([label,x])=>[label,x.trades,x.wins,x.net,x.stress]));
      el("goldSignals").innerHTML=table(["ID","Signals","Accepted","All net ($)","Accepted net ($)"],r.recipes.map(([k])=>{
        const d=v.diagnostics[k];
        return [String(k),d.signals,d.accepted,d.net,d.filtered_net];
      }));
      el("goldExits").innerHTML=r.trades?.length?table(["Opened (IST date)","Recipes","Side","Entry","Exit","Net (quote units)"],r.trades.map(t=>[t.day,t.recipes.join(", "),t.side>0?"Long":"Short",t.entry,t.exit,t.net])):"No closed paper positions";
    } catch(e) {
      if(id===goldRequest)clearGold("Paper lab error · "+e.message);
    }
  }
  setInterval(()=>{if(view==="lab"&&active==="gold")gold()},5000);
  el("labTabs").onclick=e=>{
    const b=e.target.closest("[data-lab]");if(!b)return;
    active=b.dataset.lab;
    for(const x of el("labTabs").querySelectorAll("button"))x.classList.toggle("selected",x===b);
    for(const [name,id] of [["gold","labGold"],["overview","labOverview"],["experiment","labExperiment"],["flow","labFlow"],["charts","labCharts"]])el(id).hidden=active!==name;
    if(active==="gold")gold();if(active==="experiment")saved();if(active==="flow")flow();if(active==="charts")el("labChartCheck").click();
  };
  el("labRefresh").onclick=()=>active==="gold"?gold():active==="overview"?report():active==="flow"?flow():active==="charts"?el("labChartCheck").click():null;
  el("labModel").onchange=el("labSymbol").onchange=report;
  return {open(){addRanked();if(lastKey!==data?.key){clearGold("Waiting for account");lastKey=data?.key;if(active==="gold")gold();lastReport=null;lastResult=null;el("labModel").value="";el("labSymbol").value="";el("labResults").textContent="";el("labWalk").textContent="";el("labDecay").textContent="";el("labTrades").textContent="";el("labDownload").disabled=true;el("labReplayChart").disabled=true;return report();}if(!lastReport&&active==="overview")return report();}};
})();
