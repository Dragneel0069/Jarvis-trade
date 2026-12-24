"use strict";
const $ = (id) => document.getElementById(id),
  text = (id, x) => ($(id).textContent = x);
const esc = (x) =>
  String(x ?? "—").replace(/[&<>"']/g, (c) => "&#" + c.charCodeAt(0) + ";");
let data,
  sym,
  view = "desk",
  busy = false;
const smcFocus = new Set(["five","course15","course4h","flip","sniper"]);
const smcTag = id => smcFocus.has(id) ? '<b class="smc-tag">SMC</b>' : '';
const themeKey="jarvis.dashboard.theme.v2";
function applyTheme(value) {
  if(!["orbit","aurora","light","ocean","ember"].includes(value))return;
  document.documentElement.dataset.theme=value;
  $("deskTheme").value=value;
  try{localStorage.setItem(themeKey,value)}catch{}
  $("panel").contentWindow?.applyJarvisTheme?.(value);
}
try{applyTheme(localStorage.getItem(themeKey)||"orbit")}catch{}
$("deskTheme").onchange=()=>applyTheme($("deskTheme").value);
window.addEventListener("storage",e=>{if(e.key===themeKey)applyTheme(e.newValue)});
const stamp = (t) =>
  new Date(t * 1000).toLocaleString("en-IN", { timeZone: "Asia/Kolkata" }) +
  " IST";
const rank = (m) =>
  (({ READY: 100, REVIEW: 80, FORMING: 60, CONTEXT: 50, WATCH: 40, WAIT: 20 })[
    m.stage
  ] || 0) + m.checks.length;
const money = (x) => Number(x).toFixed(2);
async function api(path, opts) {
  let r = await fetch(path, opts);
  let result = await r.json();
  if (!r.ok || result.error) throw Error(result.error ||
    (r.status===404 && path.startsWith("/api/lab/gold") ?
      "Paper lab unavailable (HTTP 404). Run Repair_Jarvis.bat to update the server." :
      "Jarvis request failed (HTTP "+r.status+")"));
  return result;
}
function query(name, q = "") {
  return api("/api/" + name + "?key=" + data.key + q);
}
function action(cmd, params = {}) {
  return api("/api/control", {
    method: "POST",
    headers: { "X-Jarvis": data.token, "Content-Type": "application/json" },
    body: JSON.stringify({ cmd, key: data.key, ...params }),
  });
}
function show(title, value) {
  text("heading", title);
  text(
    "details",
    typeof value === "string" ? value : JSON.stringify(value, null, 2),
  );
  if (!$("dialog").open) $("dialog").showModal();
}
$("close").onclick = () => $("dialog").close();
function safe(fn) {
  return async () => {
    try {
      await fn();
    } catch (e) {
      show("Action unavailable", e.message);
    }
  };
}
// An empty set is intentional too. Keep disclosure choices local to each market.
const marketPanels = new Map();
function markets() {
  let list = data.rows.filter((r) =>
    r.name.toLowerCase().includes($("filter").value.toLowerCase()),
  );
  if (!list.some((r) => r.name === sym)) sym = list[0]?.name;
  $("empty").hidden = !!list.length;
  $("rows").innerHTML = list
    .map((r, i) => {
      let p = data.positions.find((p) => p.symbol === r.name);
      let idea = r.models.sort((a, b) => rank(b) - rank(a))[0];
      return (
        '<tr tabindex="0" class="' +
        (sym === r.name ? "focus" : "") +
        '"><td><b>' +
        esc(r.name) +
        '</b><span class="' +
        (r.feed === "LIVE" ? "good" : "") +
        '">' +
        esc(r.feed) +
        "</span></td><td>" +
        esc(r.price) +
        "</td><td>" +
        esc(r.bias["4H"]) +
        " / " +
        esc(r.bias["1H"]) +
        "</td><td>" +
        smcTag(idea?.model) + esc(idea?.name) +
        "<br><span>" +
        esc(idea?.execution?.label || idea?.stage) +
        "</span></td><td>" +
        esc(p?.volume) +
        "</td><td>" +
        esc(p?.profit) +
        "</td></tr>"
      );
    })
    .join("");
  Array.from($("rows").children).forEach((row, i) => {
    row.onclick = () => {
      sym = list[i].name;
      markets();
    };
    row.onkeydown = (e) => {
      if (e.key === "Enter") row.click();
    };
  });
  const r = list.find((r) => r.name === sym);
  text("symbol", sym || "Signal detail");
  $("run").disabled = !r?.models.length;
  text(
    "sub",
    r
      ? r.session +
          " • Spread " +
          Number(r.spread).toPrecision(4) +
          " • " +
          r.feed
      : "Waiting for a market snapshot",
  );
  const ideas = $("ideas");
  const previous = ideas.dataset.symbol;
  if (previous && ideas.childElementCount) {
    marketPanels.set(previous, new Set(Array.from(
      ideas.querySelectorAll("details[open]"), el => el.dataset.k
    )));
  }
  ideas.dataset.symbol = sym || "";
  const expanded = marketPanels.get(sym);
  $("ideas").innerHTML = (r?.models || [])
    .map(
      (m, i) =>
        '<details class="'+(smcFocus.has(m.model)?"smc-priority":"")+'" data-k="' +
        esc(m.model) +
        '" ' +
        ((expanded ? expanded.has(m.model) : i === 0) ? "open" : "") +
        '><summary><span class="' +
        (m.execution ? (["OPEN", "Executable"].includes(m.execution.status) ? "good" : "warn") : "") +
        '">' +
        esc(m.execution?.label || m.stage) +
        " · " +
        esc(m.percent) +
        "%" +
        "</span>" +
        smcTag(m.model) + esc(m.name) +
        "</summary>" +
        (m.setupAt ? "<p class='setup-clock'>"+esc(m.timeLabel)+" · "+esc(stamp(m.setupAt))+"</p>" : "") +
        "<p>" + esc(m.direction) +
        " · Entry " +
        esc(m.entry) +
        " · SL " +
        esc(m.sl) +
        " · TP " +
        esc(m.tp) +
        '</p><div class="good">' +
        m.checks.map((x) => "✓ " + esc(x)).join("<br>") +
        "</div><p>" +
        esc(m.reason) +
        "</p>" +
        (m.autoEstimate ? "<p><b>" + esc(m.autoEstimate) + "</b></p>" : "") +
        (m.execution
          ? "<p><b>" + esc(m.execution.label || m.execution.status) + "</b> · " + esc(m.execution.reason) + "</p>"
          : "") +
        "<small>Remaining</small><p>" +
        esc(
          m.missing.join(" • ") ||
            (data.kind === "real" || m.autoEnabled === false ? "Manual only" : "DEMO entry subject to broker and risk checks"),
        ) +
        "</p><p>" +
        esc(m.alignment?.reason) +
        "</p></details>",
    )
    .join("");
  $("owned").innerHTML = data.positions
    .filter((x) => x.symbol === sym)
    .map(
      (x) =>
        "<p>MT5 OPEN / " + (x.magic === 0 && [0,1,2].includes(x.reason) ? "User-managed / " : "") + (x.type === 0 ? "BUY " : "SELL ") + esc(x.volume) + " @ " + esc(x.price_open) + " / Ticket " +
        esc(x.ticket) +
        " • SL " +
        esc(x.sl) +
        " • TP " +
        esc(x.tp) +
        "</p>",
    )
    .join("");
}
$("filter").oninput = () => {
  if (data) markets();
};
let tradeRows = [], visibleTrades = [], removed = false, journalVersion = 0, archiving = false;
const journalFields = ["tradeSearch","tradePeriod","tradeFilter","tradeSource","tradeResult","tradeSort"];
const settled = x => x.status === "Closed" && Number.isFinite(x.pnl);
const tone = v => v > 0 ? "good" : v < 0 ? "bad" : "";
const signed = n => {
  const rounded=Math.sign(n)*Math.round(Math.abs(n)*100+1e-8)/100;
  return (rounded>0 ? "+" : "") + rounded.toFixed(2);
};
function journalStats(rows, currency) {
  const trades = rows.filter(x => settled(x) && (x.currency || "USD") === currency);
  const cents = x => Math.sign(x.pnl)*Math.round(Math.abs(x.pnl)*100 + 1e-8);
  const wins = trades.filter(x => cents(x)>0), losses = trades.filter(x => cents(x)<0);
  const sum = list => list.reduce((n,x)=>n+cents(x),0)/100;
  return {count:trades.length,w:wins.length,l:losses.length,profit:sum(wins),loss:sum(losses),net:sum(trades)};
}
function renderTrades() {
  const q = $("tradeSearch").value.trim().toLowerCase();
  const state = $("tradeFilter").value, source = $("tradeSource").value, outcome = $("tradeResult").value;
  const days = Number($("tradePeriod").value), day = 86400, offset = 19800;
  const start = (Math.floor((Date.now()/1000+offset)/day)-days+1)*day-offset;
  const subset = tradeRows.filter(x => !!x.archived === removed);
  const rows = subset.filter(x => (!state || x.status === state) && (!source || x.source === source) &&
    (!days || (x.closed || x.opened) >= start) &&
    (!outcome || (settled(x) && outcome === (Math.abs(x.pnl)<0.005 ? "Break-even" : x.pnl>0 ? "Profit" : "Loss"))) &&
    [x.symbol,x.model,x.entry_condition,x.ticket,x.side,x.source,x.reason,x.deal].join(" ").toLowerCase().includes(q));
  const sort = $("tradeSort").value;
  if(sort) rows.sort((a,b)=> a.pnl==null ? Number(b.pnl!=null) : b.pnl==null ? -1 : (sort==="best"?-1:1)*(a.pnl-b.pnl));
  visibleTrades = rows;
  const currencies = [...new Set(tradeRows.map(x=>x.currency || "USD"))];
  if(!currencies.length) currencies.push("USD");
  const card = (label,value,note,cls="") => '<article><small>'+esc(label)+'</small><strong class="'+cls+'">'+esc(value)+'</strong><span>'+esc(note)+'</span></article>';
  text("allNet","Account closed net incl. removed · "+currencies.map(c=>signed(journalStats(tradeRows,c).net)+" "+c).join(" / "));
  $("tradeSummary").innerHTML=currencies.map(c=>{
    const {count,w,l,profit,loss,net} = journalStats(rows,c);
    return '<div class="strip">'+card("Closed net · "+c,signed(net),count+" closed · Avg "+(count?signed(net/count):"—"),tone(net))+
      card("Total profit",signed(profit),w+" winners",tone(profit))+
      card("Total loss",signed(loss),l+" losers",tone(loss))+
      card("Win rate",count?(100*w/count).toFixed(1)+"%":"—",(count-w-l)+" break-even · "+rows.filter(x=>x.status==="Open" && (x.currency||"USD")===c).length+" open")+'</div>';
  }).join("");
  $("journalMain").setAttribute("aria-pressed",String(!removed));
  $("journalBin").setAttribute("aria-pressed",String(removed));
  text("journalBin","Removed ("+tradeRows.filter(x=>x.archived).length+")");
  text("tradeCount", rows.length + " of " + subset.length + (removed?" removed trades":" trades"));
  $("tradeExport").disabled=!rows.length;
  const cell = (main,sub) => "<td>" + esc(main) + "<small>" + esc(sub || "") + "</small></td>";
  const markup = rows.map(x => {
    const net = Number.isFinite(x.pnl) ? signed(x.pnl)+" "+(x.currency||"USD") : "—";
    const button=x.status==="Closed" && Number.isSafeInteger(x.ticket) ?
      '<button data-ticket="'+x.ticket+'">'+(removed?"Restore":"Remove")+'</button>' : "—";
    return "<tr>" + cell(x.symbol+" "+x.side, "#"+x.ticket+" / "+x.volume+" lot") +
      cell(x.status,x.partialAt ? "Partial exit / " + x.remaining + " lot left" : x.reason || x.source) +
      '<td class="'+tone(x.pnl)+'">'+esc(net)+"</td>" +
      cell(x.entry,x.opened && stamp(x.opened)) + cell(x.exit,(x.closed || x.partialAt) && stamp(x.closed || x.partialAt)) +
      cell("SL "+(x.sl??"—"),"TP "+(x.tp??"—")) + cell(x.model,(x.entry_condition ? x.entry_condition+" / " : "") + x.source + (x.deal ? " / Exit #"+x.deal : "")) + "<td>"+button+"</td></tr>";
  }).join("") || '<tr><td colspan="8">' + (removed&&!subset.length ? "No removed trades." : tradeRows.length ? "No matching trades." : "No verified fills on this account.") + "</td></tr>";
  if ($("trades").innerHTML!==markup) $("trades").innerHTML=markup;
}
function resetJournal(bin=false) {
  removed=bin;
  journalFields.forEach(id=>$(id).value="");
  text("tradeFeedback","");
  renderTrades();
}
$("journalMain").onclick=()=>resetJournal();
$("journalBin").onclick=()=>resetJournal(true);
$("tradeReset").onclick=()=>resetJournal(removed);
journalFields.forEach(id=>$(id).oninput=renderTrades);
$("trades").onclick=async e=>{
  const button=e.target.closest("[data-ticket]");
  if(!button || archiving)return;
  const ticket=Number(button.dataset.ticket), archived=!removed, key=data.key;
  if(archived && !confirm("Remove #"+ticket+" from this journal view? You can restore it from Removed. MT5 and account totals stay unchanged."))return;
  archiving=true;
  try {
    await action("journal_archive",{ticket,archived});
    if(key!==data.key)return;
    ++journalVersion;
    for(const row of tradeRows)if(row.ticket===ticket)row.archived=archived;
    renderTrades();
    text("tradeFeedback","#"+ticket+(archived?" removed. Restore it from Removed.":" restored to Trades."));
  }catch(error){show("Journal",error.message)}
  finally{archiving=false}
};
$("tradeExport").onclick=()=>{
  const quote=value=>{
    let v=String(value??"");
    if(typeof value==="string" && /^\s*[=+\-@]/.test(v))v="'"+v;
    return '"'+v.replaceAll('"','""')+'"';
  };
  const csv=[["Ticket","Symbol","Side","Lots","Strategy","Entry condition","Source","Status","Entry","Opened IST","Exit","Closed IST","SL","TP","Net P/L","Currency","Reason","Removed"],
    ...visibleTrades.map(x=>[x.ticket,x.symbol,x.side,x.volume,x.model,x.entry_condition||"",x.source,x.status,x.entry,x.opened&&stamp(x.opened),x.exit,x.closed&&stamp(x.closed),x.sl,x.tp,x.pnl,x.currency||"USD",x.reason,!!x.archived])];
  const link=document.createElement("a");
  link.href=URL.createObjectURL(new Blob(["\uFEFF"+csv.map(row=>row.map(quote).join(",")).join("\r\n")],{type:"text/csv;charset=utf-8"}));
  link.download=removed?"jarvis-removed.csv":"jarvis-trades.csv";
  link.click();
  setTimeout(()=>URL.revokeObjectURL(link.href),5000);
};
$("activity").ontoggle = safe(() => $("activity").open && page());
async function page() {
  if (!data) return;
  if (view === "desk") return markets();
  if (view === "controls") return;
  if (view === "lab") return window.jarvisLab?.open();
  if (view === "embedded") {
    if (activeTool === "live" && $("models").open) await research();
    return;
  }
  let target =
    view === "events" ? "history" : view === "notes" ? "library" : "stats";
  if (!data.key) {
    text(target, "Waiting for a verified account.");
    return;
  }
  let id = data.key;
  if (view === "analytics") {
    let a = await query("analytics");
    if (id !== data.key) return;
    const groups = {model:"Strategy", symbol:"Symbol", session:"Session"};
    $("stats").innerHTML = Object.entries(a)
      .map(
        ([k, rows]) =>
          "<article><h2>By " +
          esc(groups[k] || k) +
          "</h2><table><tr><th>" + esc(groups[k] || k) +
          "</th><th>Closes</th><th>Win rate</th><th>Net USD</th><th>Avg USD</th></tr>" +
          rows
            .map(
              ([n, c, w, v, m]) =>
                "<tr><td>" +
                esc(n) +
                "</td><td>" +
                c +
                "</td><td>" +
                money((100 * w) / c) +
                "%</td><td>" +
                money(v) +
                "</td><td>" +
                money(m) +
                "</td></tr>",
            )
            .join("") +
          "</table>" +
          (rows.length ? "" : "<p>No verified closes yet.</p>") +
          "</article>",
      )
      .join("");
    return;
  }
  let ev = view === "events";
  if (ev) {
    const version=++journalVersion;
    const rows = await query("trades");
    if(version!==journalVersion)return;
    if (id !== data.key || view !== "events") return;
    text("journalSync", data.journalSync || "");
    tradeRows = rows;
    renderTrades();
    if (!$("activity").open) return;
  }
  let a = await query(
    view,
    "&q=" + encodeURIComponent($(ev ? "eventSearch" : "noteSearch").value),
  );
  if (id !== data.key) return;
  $(target).innerHTML =
    a
      .map(
        (x) =>
          '<div class="event"><small>' +
          stamp(x.at) +
          " · " +
          esc(x.kind) +
          "</small><h2>" +
          esc(ev ? [x.symbol, x.model_name ?? x.model].filter(Boolean).join(" · ") : x.title) +
          "</h2><p>" +
          esc(ev ? x.reason : x.body) +
          "</p></div>",
      )
      .join("") || "<p>No records yet.</p>";
  if (ev)
    Array.from($("history").children).forEach((el, i) => {
      if (a[i])
        el.onclick = safe(async () => {
          let x = (await query("events", "&id=" + a[i].id))[0];
          show(x.kind, JSON.parse(x.context));
        });
    });
}
$("eventSearch").oninput = $("noteSearch").oninput = safe(page);
document
  .querySelectorAll("nav button,[data-tool]")
  .forEach(
    (b) => (b.onclick = safe(() => navigate(b.dataset.id || b.dataset.tool))),
  );
$("pair").onclick = safe(async () => {
  await action("pair");
  show(
    "Telegram setup",
    "Follow the private prompt on this Windows PC. After pairing, check for the confirmation message in your bot chat.",
  );
});
$("write").onsubmit = (e) => {
  e.preventDefault();
  safe(async () => {
    await action("note", {
      kind: $("kind").value,
      title: $("title").value,
      body: $("body").value,
    });
    $("write").reset();
    await page();
  })();
};
$("run").onclick = safe(async () => {
  show("Signal replay", "Replaying synchronized closed bars…");
  show("Signal replay", await action("replay", { symbol: sym }));
});
$("stop").onclick = safe(async () => {
  await action("stop");
  await refresh();
});
async function selectMode(target, confirm) {
  const params = { target, confirm };
  await action("mode", params);
  $("arm").disabled = true;
  await refresh();
}
$("realToggle").onclick = safe(async () => {
  if (!data || data.kind !== "real" || data.switching) return;
  if (data.realManual) return selectMode(data.fallback);
  if (data.realIssue) throw Error(data.realIssue);
  const account = data.account + " " + data.server;
  if (!window.confirm("Enable manual REAL orders for " + account + " on this connection? Place Trade sends real money at the broker minimum lot. No per-trade loss, daily loss or position count cap. No automatic entries.")) return;
  await selectMode("REAL", "MANUAL REAL " + account);
});
$("demoMode").onclick = safe(() => selectMode("DEMO"));
$("dryMode").onclick = safe(() => selectMode("DRY_RUN"));
$("autoDemo").onclick = safe(async () => {
  if (!window.confirm("Allow automatic orders on DEMO " + data.account + " now and after reconnection or restart? When MT5 permits trading, fresh eligible setups can enter immediately. Disarm pauses auto. REAL stays manual.")) return;
  await action("auto_demo", { confirm: "AUTO DEMO " + data.account });
  await refresh();
});
$("arm").onclick = safe(async () => {
  if (
    window.confirm(
      "Start " +
        data.mode +
        " trading for " +
        data.account +
        " on " +
        data.server +
        "? Eligible signals can place orders immediately.",
    )
  ) {
    await action("arm", { confirm: data.mode + " " + data.account });
    show(
      "Arming requested",
      "The worker must recheck all limits and account ownership. Verify the execution status.",
    );
  }
});
$("disarm").onclick = safe(async () => {
  await action("disarm");
  await refresh();
});
const expiredEarlySetup =
  "Early setup is no longer an eligible FORMING candidate. Refresh the card.";
let dismissedEarlySetup = null;
async function refresh() {
  if (busy) return;
  busy = true;
  try {
    let r = await api("/api/desk");
    if (data && (data.key !== r.key || data.mode !== r.mode)) {
      marketPanels.clear();
      delete $("ideas").dataset.symbol;
      resetTools();
      $("write").reset();
      $("dialog").close();
      tradeRows = [];
      ++journalVersion;
      resetJournal();
      ["tradeSummary","allNet","journalSync"].forEach(id=>text(id,""));
      $("tradeFilter").value = $("tradeSearch").value = $("eventSearch").value = "";
      ["trades","tradeCount","history", "library", "stats", "ideas", "owned", "rows"].forEach((x) =>
        text(x, ""),
      );
    }
    data = r;
    const ids=Object.keys(r.strategies||{});
    const strataCount=ids.filter(id=>/^strata\d+$/.test(id)).length;
    const mismatch=r.build!=="J19.3" || strataCount!==10 || ids.length!==19 ||
      (r.watch && ids.some(id=>!r.watch.models[id]));
    const version=(r.build||"Older server")+" · "+ids.length+" strategies · "+strataCount+" Strata";
    const repair=mismatch?"Update incomplete. Run Repair_Jarvis.bat from the new ZIP.":"";
    text("jarvisBuild", [version,repair].join(" "));
    updateSignals(r);
    text("mode", r.kind ? r.kind.toUpperCase() + " MT5" : r.mode);
    text(
      "pairState",
      r.alerts === "Not paired"
        ? "Not paired • a phone number alone cannot receive bot alerts."
        : r.alerts,
    );
    text("arm", r.matched ? "Start " + r.mode + " trading" : "Start trading");
    const real = r.kind === "real";
    const on = real && r.realManual;
    $("realToggle").disabled = !real || !r.key || !!r.switching || (!on && !!r.realIssue);
    $("realToggle").setAttribute("aria-checked", String(!!on));
    $("realToggle").querySelector("b").textContent = r.switching ? "..." : on ? "ON" : "OFF";
    $("demoMode").disabled = !!(!r.key || r.switching || r.mode === "DEMO");
    $("dryMode").disabled = !!(!r.key || r.switching || r.mode === "DRY_RUN");
    text("modeHelp", real
      ? "REAL connected. " + (r.switching ? "Switching modes..." : on
        ? (r.manualIssue || "Manual orders enabled. Place Trade sends a real-money order.")
        : r.realIssue || "Turn ON to allow manual Place Trade orders for this connection.")
      : r.autoDemo ? "Auto starts on verified DEMO login. Disarm pauses it until you start again." : "Select DEMO and start trading to resume.");
    if (view === "embedded" && !panelKey) await mountPanel();
    text(
      "identity",
      r.account
        ? r.account + " / " + r.server + " / " + r.kind
        : "No verified account",
    );
    text(
      "armed",
      r.stop
        ? "STOPPED"
        : r.brokerOffline ? "MT5 reconnecting" : real ? (on ? "Manual only" : "REAL off") : r.awaitingAlgo ? "Algo Trading off" : r.armed
          ? r.mode + " active"
          : r.mode === "DRY_RUN"
            ? "Dry run"
            : r.matched
              ? "Disarmed"
              : "Monitoring",
    );
    $("armed").dataset.state=r.stop?"stop":r.armed?"armed":"idle";
    $("armed").className = r.armed || r.stop ? "bad" : "good";
    $("supervised").hidden =
      r.mode !== "DEMO" ||
      !r.matched ||
      !r.algo ||
      r.armed ||
      !!r.issue ||
      r.stop;
    $("sendOne").hidden = !r.preview;
    text("preview", "Preview " + (sym || "selected symbol"));
    text("real", r.real);
    text(
      "live",
      r.rows.filter((s) => s.feed === "LIVE").length + " / " + r.rows.length,
    );
    text("feedWaitReason", r.kind
      ? "MT5 account verified. Waiting for quotes and chart data."
      : r.status || "Open your signed-in MT5 terminal.");
    text("age", "Worker age " + r.age + "s");
    text("open", r.account ? r.positions.length : "\u2014");
    text("pending", r.account ? r.pending + " pending" : "Awaiting MT5 verification");
    text(
      "pnl",
      r.account
        ? money(r.positions.reduce((v, p) => v + (p.profit || 0), 0))
        : "—",
    );
    text("margin", "Daily margin " + money(r.margin));
    text(
      "advice",
      r.advice
        .map(
          (a) =>
            a.symbol +
            " · " +
            (a.hard_exit ||
              "Stage " + a.trailStage + " • proposed SL " + a.trailingSL),
        )
        .join(" / ") || "No managed reversal positions.",
    );
    const expiredEarly = r.status === expiredEarlySetup;
    if (!expiredEarly) dismissedEarlySetup = null;
    const hideExpiredEarly = expiredEarly && dismissedEarlySetup === r.key;
    text(
      "warning",
      [
        repair,
        r.age > 30 ? "STALE FEED" : "",
        typeof r.autoDemo !== "boolean" ? "Update pending. Restart Jarvis before enabling DEMO auto." : "",
        typeof r.autoDemo === "boolean" && r.storageRetry !== true
          ? "Restart Jarvis to load the file-lock fix."
          : "",
        r.awaitingAlgo ? "DEMO auto is ready. Enable Algo Trading and Python API access in MT5 to allow automatic orders." : "",
        r.stop ? "Kill switch active" : "",
        r.legacy
          ? "Aurora executor detected or unverified • writes blocked"
          : "",
        hideExpiredEarly || ["Ready • trading off", "Monitoring only", "REAL manual only"].includes(r.status)
          ? ""
          : r.status,
        r.issue !== r.status ? r.issue : "",
      ]
        .filter(Boolean)
        .join("  /  "),
    );
    if (expiredEarly && !hideExpiredEarly) {
      const dismiss = document.createElement("button");
      dismiss.type = "button";
      dismiss.textContent = "Dismiss";
      dismiss.onclick = () => {
        dismissedEarlySetup = r.key;
        refresh();
      };
      $("warning").append(" ", dismiss);
    }
    $("warning").hidden = !$("warning").textContent;
    text(
      "health",
      (hideExpiredEarly ? "Early entry unavailable" : r.status) +
        " • MT5 Algo Trading " +
        (r.algo ? "on" : "off") +
        " • Telegram " +
        r.alerts + (r.lastReconnect ? " / " + r.lastReconnect : ""),
    );
    if (r.kind && !r.algo)
      $("modeHelp").textContent +=
        " MT5 Algo Trading is off. Monitoring is available.";
    if (real) text("real", r.manualIssue || "Manual orders only • Place Trade on scanner cards");

    text(
      "switches",
      "All strategies · SL + TP trail " + (!r.stop && (r.realManual || r.armed) ? "ON" : "paused") + " • Optional strategy trail " +
        (r.trail ? "ON" : "OFF") +
        " • Hard exits " +
        (r.hard ? "ON" : "OFF"),
    );
    $("autoDemo").hidden = !r.matched || r.mode !== "DEMO" || r.armed || !!r.autoDemo;
    $("autoDemo").disabled = !!(typeof r.autoDemo !== "boolean" || r.switching || r.demoIssue || r.stop || r.legacy || r.age > 30);
    $("arm").disabled = !!(
      typeof r.autoDemo !== "boolean" ||
      r.switching ||
      r.mode !== "DEMO" ||
      !r.matched ||
      !r.algo ||
      r.stop ||
      r.armed ||
      r.issue ||
      !r.account ||
      r.legacy ||
      r.age > 30
    );
    $("shadow").hidden = !r.shadow;
    $("shadow").href = "/shadow?key=" + r.key;
    await page();
  } catch (e) {
    text("warning", "Dashboard unavailable • " + e.message);
    $("arm").disabled = true;
  } finally {
    busy = false;
  }
}
$("preview").onclick = async () => {
  try {
    await action("preview", { symbol: sym, kind: $("ticketKind").value });
    text("health", "Preparing preview…");
  } catch (e) {
    show("Preview", e.message);
  }
};
$("sendOne").onclick = async () => {
  const t = data.preview;
  if (!t) return;
  const p = t.plan;
  const entry = prompt(
    [
      "DEMO " +
        data.account +
        " • " +
        p.symbol +
        " " +
        (p.d === 1 ? "BUY" : "SELL") +
        " / " +
        (data.strategies[p.model] || p.name || p.model),
      "Volume " +
        p.volume +
        " • Entry " +
        p.entry +
        " • SL " +
        p.sl +
        " • TP " +
        p.tp,
      "Envelope risk $" + p.estimated_envelope_risk,
      "Type to send one DEMO order within 45 seconds",
      t.phrase,
    ].join("\n"),
  );
  if (entry === t.phrase)
    try {
      await action("confirm", { confirm: entry });
    } catch (e) {
      show("Confirmation", e.message);
    }
};
refresh();
setInterval(refresh, 3500);

// Orbit artwork is decorative, independent of quotes and execution.
(function orbit(){
  const desktopIntro=location.hash==="#desktop-intro";
  if(desktopIntro)history.replaceState(null,"",location.pathname+location.search);
  const host=$("horizon"), nucleus=$("nucleus"), overlay=$("boot");
  const icons=[
    "M3 18V9m4 5V4m5 17V6m5 11V3m4 12V8",
    "M2 19h20M3 15l6-7 4 4 7-9m-6 0h6v6",
    "M5 4h14v17H5zM9 2v4m6-4v4M8 10h8m-8 4h5",
    "M12 6Q7 3 2 5v14q5-2 10 1 5-3 10-1V5q-5-2-10 1v14",
    "M3 3h18v18H3zM16 12a4 4 0 1 1-8 0 4 4 0 1 1 8 0M12 8v8m-4-4h8",
    "M3 21V3m0 18h18M8 16v-4m5 4V5m5 11V9",
    "M9 3h6m-5 0v7L4 20h16l-6-10V3M7 15h10",
    "M4 7h7m4 0h5M4 17h2m4 0h10M15 7a2 2 0 1 1-4 0 2 2 0 1 1 4 0M10 17a2 2 0 1 1-4 0 2 2 0 1 1 4 0"
  ];
  document.querySelectorAll("nav>button").forEach((b,i)=>b.insertAdjacentHTML("afterbegin",
    '<svg aria-hidden="true" width="17" height="17" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.7" stroke-linecap="round" stroke-linejoin="round"><path d="'+icons[i]+'"/></svg>'));
  // Concentric etched scales and an interference pattern inside the sphere.
  const circle=(r,w,c,dash,offset=0)=>'<circle r="'+r+'" stroke="'+c+'" stroke-width="'+w+'" stroke-dasharray="'+dash+'" stroke-dashoffset="'+offset+'"/>';
  const mesh=Array.from({length:26},(_,i)=>'<ellipse rx="39" ry="'+(11+i*.67)+'" transform="rotate('+i*7+')" stroke="#87faff" opacity=".61" stroke-width=".6"/>').join("");
  const ticks=Array.from({length:60},(_,i)=>'<path transform="rotate('+i*6+')" d="M0 -87v'+(i%5?4:9)+'" stroke="'+(i%5?"#81dcff":"#fff6d0")+'" stroke-width="'+(i%5?1:2)+'"/>').join("");
  nucleus.innerHTML='<svg viewBox="-105 -105 210 210" fill="none" aria-hidden="true">'+
    '<g class="orbA">'+circle(96,1,"#60cfff88","90 15 35 10.8")+circle(92,3,"#61ddff","25 15 64 40.5")+ticks+'</g>'+
    '<g class="orbB">'+circle(76,1,"#a4fbff","67 12.59")+circle(70,7,"#0089bd","56 54")+circle(70,5,"#70f6ff","40 70")+circle(65,2,"#ffca75","12 90.1")+circle(57,6,"#75edff","1.3 2.28")+'</g>'+
    circle(51,1,"#78dfff","none")+circle(45,2,"#beffff","93 48.37")+
    '<g class="orbA">'+mesh+'</g>'+circle(17,1,"#fff","none")+'<circle fill="white" r="9"/></svg>';
  function paint(){
    if(document.documentElement.dataset.theme!=="orbit")return;
    const canvas=host.querySelector("canvas"), w=host.clientWidth,h=host.clientHeight;
    if(!w||!h)return;
    const scale=Math.min(2,devicePixelRatio), c=canvas.getContext("2d");
    canvas.width=w*scale;canvas.height=h*scale;c.scale(scale,scale);
    let seed=193;
    const rand=()=> (seed=seed*16807%2147483647)/2147483647;
    const x=w*.5,y=h*.5;
    function light(a,b,rx,ry,color){
      c.save();c.translate(a,b);c.scale(rx,ry);
      const g=c.createRadialGradient(0,0,0,0,0,1);g.addColorStop(0,color);g.addColorStop(1,"transparent");
      c.fillStyle=g;c.fillRect(-1,-1,2,2);c.restore();
    }
    c.fillStyle="#051025";c.fillRect(0,0,w,h);
    c.globalCompositeOperation="lighter";
    light(x,y,w*.65,h*1.2,"#063e68");
    for(let i=0;i<480;i++){
      const a=rand()*w;
      light(a, y+Math.sin(a*.009)*22+(rand()-.5)*65,rand()*95+8,rand()*32+3,rand()<.55?"#047edf0e":"#643fff0b");
    }
    for(let i=0;i<w*.68;i++){
      const a=rand()*w,b=rand()*h;
      c.fillStyle="rgba(188,233,255,"+rand()*.9+")";c.fillRect(a,b,rand()*1.6,1);
      if(i%43===0){light(a,b,8,1.1,"#45bcff");light(a,b,1,6,"#69cfff");}
    }
    const R=Math.max(w*1.9,1100),cy=y+R-5;
    const planet=c.createRadialGradient(x,cy,R-115,x,cy,R+55);
    [[0,"#030d1d"],[.53,"#0a2442"],[.652,"#126596"],[.673,"#74ddff"],[.679,"#b4fcff"],[.69,"#249ceaab"],[1,"#0279eb00"]].forEach(([p,v])=>planet.addColorStop(p,v));
    c.globalCompositeOperation="source-over";c.fillStyle=planet;c.fillRect(0,0,w,h);
    c.globalCompositeOperation="lighter";
    for(let i=0;i<165;i++){
      const a=rand()*w, b=cy-Math.sqrt(R*R-(a-x)**2)+rand()*80;
      for(let j=0;j<17;j++)c.fillStyle=rand()<.6?"#f8a54f60":"#82cfff52",c.fillRect(a+(rand()-.5)*42,b+(rand()-.5)*9,rand()*1.7,.9);
    }
    light(x,y,w*.27,2,"#41dfff");light(x,y,220,42,"#0399ef");
    for(const d of [-1,1])light(x+d*102,y,44,6,"#ffac53");
  }
  new ResizeObserver(paint).observe(host);
  // Pause decorative motion in background tabs.
  document.addEventListener("visibilitychange",()=>{
    nucleus.querySelectorAll("g").forEach(g=>g.style.animationPlayState=document.hidden?"paused":"running");
  });
  if(document.documentElement.dataset.theme!=="orbit"||!overlay)return;
  if(matchMedia("(prefers-reduced-motion:reduce)").matches){overlay.remove();return}
  overlay.classList.add("arrival");
  overlay.innerHTML='<canvas></canvas><div class="launchRing">'+nucleus.innerHTML+'</div><div class="arrivalTitle">JARVIS<small>TRADING TERMINAL</small></div><div class="skipHint">CLICK OR PRESS ESC TO SKIP</div>';
  const sound=$("introSound");
  let ctxAudio;
  if(!desktopIntro && sound && !location.hash && window.AudioContext){
    try {
      ctxAudio=new AudioContext();
      const bytes=Uint8Array.from(atob(sound.dataset.src.split(",")[1]),c=>c.charCodeAt(0));
      const decoded=ctxAudio.decodeAudioData(bytes.buffer);
      const play=async()=>{
        try{
          const buffer=await decoded;
          if(ctxAudio.state==="closed")return;
          const source=ctxAudio.createBufferSource();
          source.buffer=buffer;
          source.connect(ctxAudio.destination);
          source.onended=()=>{if(ctxAudio.state!=="closed")ctxAudio.close()};
          source.start();
        }catch{if(ctxAudio.state!=="closed")ctxAudio.close()}
      };
      decoded.then(buffer=>{sound.dataset.seconds=buffer.duration},()=>{});
      if(ctxAudio.state==="running")play();
      else{
        overlay.querySelector(".skipHint").textContent="CLICK TO HEAR JARVIS   /   ESC TO SKIP";
        overlay.addEventListener("click",()=>ctxAudio.resume().then(play).catch(()=>{}),{once:true});
      }
    }catch{ /* Audio is optional on devices without a playback endpoint. */ }
  }
  const sky=overlay.querySelector("canvas"),ctx=sky.getContext("2d");
  const w=sky.width=innerWidth,h=sky.height=innerHeight,start=performance.now();
  const stars=Array.from({length:540},()=>[Math.random()*6.283,Math.random(),Math.random()]);
  function finish(){
    if(ctxAudio?.state==="suspended")ctxAudio.close();
    overlay.remove();document.removeEventListener("keydown",key,true);
  }
  function key(e){if(e.key==="Escape"){e.preventDefault();if(ctxAudio?.state==="running")ctxAudio.close();finish()}}
  overlay.addEventListener("click",finish);document.addEventListener("keydown",key,true);
  setTimeout(finish,3950);
  function fly(now){
    const t=(now-start)*.001;
    if(!overlay.isConnected)return;
    if(t>3.8){finish();return}
    ctx.clearRect(0,0,w,h);
    const speed=Math.max(0,1-t/2.1),dist=1-speed**3;
    ctx.save();ctx.translate(w/2,h*.43);
    for(const [a,z,l] of stars){
      const r=10+((z+dist*1.4)%1)**2*Math.hypot(w,h)*.62;
      const u=Math.cos(a),v=Math.sin(a),end=r+1+r*.3*speed;
      ctx.strokeStyle=l>.9?"#ffce88":"#6fdcff";ctx.globalAlpha=(.2+l*.7)*Math.min(1,r/210);
      ctx.beginPath();ctx.moveTo(r*u,r*v);ctx.lineTo(end*u,end*v);ctx.stroke();
    }
    // A decorative tape resolves out of the star trails, then dissolves.
    const sweep=Math.min(1,Math.max(0,(t-.48)/1.24));
    const envelope=Math.min(1,Math.max(0,(3.4-t)*2))*sweep;
    if(w>650 && envelope>0){
      const radius=Math.min(.22*h,.32*w,215);
      for(const side of [-1,1]){
        let prev=0;
        for(let i=0;i<w/22;i++){
          const x=side*(radius+25+i*11),u=(Math.abs(x)-radius)/(w/2-radius);
          const v=Math.sin(i*.31+side)*24+Math.cos(i*.81)*10+Math.sin(i*2.2)*9+Math.sin(i*.13)*40;
          const alpha=envelope*Math.min(1,Math.max(0,(sweep-u)*6))*Math.sin(Math.PI*u);
          if(u>=1)break;
          ctx.globalAlpha=alpha*.62;
          ctx.fillStyle=(v-prev)*side<0?"#57f6ff":"#ffbf76";
          ctx.fillRect(x-3,prev,6,v-prev||1);
          ctx.fillRect(x,Math.min(v,prev)-6,1,Math.abs(v-prev)+16);
          ctx.globalAlpha=alpha*.09;ctx.fillRect(x,-h*.21,1,h*.42);
          prev=v;
        }
      }
    }
    ctx.restore();requestAnimationFrame(fly);
  }
  requestAnimationFrame(fly);
})();

(function boot(){
  if(document.documentElement.dataset.theme==="orbit")return;
  const overlay=$("boot");
  if(!overlay || matchMedia("(prefers-reduced-motion: reduce)").matches){overlay?.remove();return;}
  const canvas=overlay.querySelector("canvas"),ctx=canvas.getContext("2d");
  const w=canvas.width=innerWidth,h=canvas.height=innerHeight,start=performance.now();
  const dismiss=()=>overlay.remove();
  document.addEventListener("pointerdown",dismiss,{once:true});
  document.addEventListener("keydown",dismiss,{once:true});
  function draw(now){
    const t=(now-start)/1000;
    if(t>2.3||!overlay.isConnected){dismiss();return;}
    ctx.clearRect(0,0,w,h);
    ctx.fillStyle="#122333";
    for(let x=0;x<w;x+=48)for(let y=0;y<h;y+=48)ctx.fillRect(x,y,2,2);
    ctx.strokeStyle="#17364a";
    for(let r=160;r<480;r+=68){
      ctx.beginPath();ctx.arc(w/2,h/2,r+t*14,0,2*Math.PI);ctx.stroke();
      ctx.strokeStyle="#478e91";ctx.beginPath();ctx.arc(w/2,h/2,r+t*14,r+t*1.5,r+t*1.5+.42);ctx.stroke();
      ctx.strokeStyle="#17364a";
    }
    let last=h*.69;
    for(let x=0;x<w*Math.min(1,t*1.25);x+=14){
      const y=h*(.68-.34*x/w+.06*Math.sin(x*.021)+.025*Math.cos(x*.13)+.019*Math.sin(x*.39));
      ctx.fillStyle=y<last?"#3edbbb":"#859bff";
      ctx.globalAlpha=.7*Math.min(1,Math.abs(x/w-.5)*3);
      ctx.fillRect(x,last,7,y-last||1);
      ctx.fillRect(x+3,Math.min(last,y)-10,1,Math.abs(y-last)+20);
      last=y;
    }
    ctx.globalAlpha=1;
    const glow=ctx.createRadialGradient(w/2,h/2,20,w/2,h/2,Math.max(225,w*.3));
    glow.addColorStop(0,"#050c15");glow.addColorStop(.49,"#050c15ed");glow.addColorStop(1,"#050c1500");
    ctx.fillStyle=glow;ctx.fillRect(0,0,w,h);
    requestAnimationFrame(draw);
  }
  requestAnimationFrame(draw);
})();
async function voiceDestination(){
  const match=/^#(chart|review)=([A-Z0-9]{0,12})$/.exec(location.hash);
  if(!match && location.hash!=="#open-trades")return;
  const [,kind,symbol]=match||[];
  for(let i=0;i<48 && !data?.key;i++)await new Promise(r=>setTimeout(r,250));
  if(!data?.key || data.brokerOffline || data.age>30)return show("Trading Jarvis","Waiting for a verified MT5 connection.");
  history.replaceState(null,"",location.pathname);
  if(!match)return openJournalPositions();
  if(kind==="review"){
    const lines=data.positions.filter(p=>!symbol||p.symbol===symbol).map(p=>
      "#"+p.ticket+"   "+p.symbol+"   "+(p.type===0?"BUY":"SELL")+"   "+p.volume+" lots   P/L "+money(p.profit));
    return show("Position review | "+data.kind.toUpperCase()+" "+data.account,
      (lines.join("\n")||"No matching position")+"\n\nSnapshot at "+new Date().toLocaleTimeString()+". Check the ticket and close manually in MT5.");
  }
  if(!symbol||!data.rows.some(r=>r.name===symbol))return show("Chart unavailable",symbol);
  await navigate("live");
  for(let i=0;i<80 && view==="embedded";i++){
    const doc=$("panel").contentDocument, select=doc?.getElementById("livePair");
    if(select && [...select.options].some(o=>o.value===symbol) && select.onchange){
      select.value=symbol;
      select.dispatchEvent(new Event("change",{bubbles:true}));
      doc.getElementById("liveChartPanel")?.scrollIntoView({block:"start"});
      return;
    }
    await new Promise(r=>setTimeout(r,250));
  }
}
window.addEventListener("hashchange",voiceDestination);
voiceDestination();
