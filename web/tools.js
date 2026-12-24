let panelKey = "",
  activeTool = "live",
  researchId = "",
  serial = 0,
  config = null;
const titles = {3:"London ORB"};
const frames = {3:"15m",6:"15m / 1H"};
function resetTools() {
  $("models").open = false;
  resetPlan();
  panelKey = "";
  serial++;
  researchId = "";
  config = null;
  $("panel").removeAttribute("srcdoc");
  $("panel").src = "about:blank";
  for (const id of [
    "strategies",
    "coverage",
    "stressResults",
    "researchSymbol",
  ])
    text(id, "");
}
async function navigate(name) {
  const embedded = [
    "live",
    "gate",
    "market",
    "plan",
    "lessons",
    "journal",
    "manualAnalytics",
  ].includes(name);
  const parent = {manualAnalytics:"analytics",journal:"events",market:"live",plan:"live",lessons:"live"}[name] || name;
  view = embedded ? "embedded" : name;
  document
    .querySelectorAll("nav button")
    .forEach((b) => b.classList.toggle("selected", b.dataset.id === parent));
  document
    .querySelectorAll("main>section")
    .forEach((b) => (b.hidden = b.id !== view));
  if (embedded) {
    activeTool = name === "manualAnalytics" ? "analytics" : name;
    $("chartTools").hidden = parent !== "live";
    $("models").hidden = name !== "live";
    if (name !== "live") $("models").open = false;
    await mountPanel();
    return;
  }
  $("models").open = false;
  await page();
}
async function mountPanel() {
  if (!data) return;
  const k = (data.key || "offline") + data.mode;
  const frame = $("panel");
  function open() {
    if (panelKey !== k || !frame.contentWindow.tab) return;
    frame.contentWindow.applyJarvisTheme?.($("deskTheme").value);
    frame.contentWindow.tab(activeTool);
    $("additionalPlan").hidden = activeTool !== "gate";
    if (activeTool === "gate" && !$("planPair").options.length) {
      data.rows.forEach((r) => $("planPair").add(new Option(r.name, r.name)));
      if (sym) $("planPair").value = sym;
    }
    frame.contentWindow.scrollTo(0, 0);
    frame.contentWindow.dispatchEvent(new Event("resize"));
    document
      .querySelectorAll("[data-tool]")
      .forEach((x) =>
        x.classList.toggle("selected", x.dataset.tool === activeTool),
      );
  }
  if (panelKey === k) {
    open();
    return;
  }
  panelKey = k;
  const res = await fetch("/api/panel");
  if (!res.ok) {
    panelKey = "";
    throw Error("Unable to open Jarvis tools");
  }
  const html = await res.text();
  if (panelKey !== k) return;
  frame.onload = open;
  frame.srcdoc = html;
}
function readOptions() {
  const symbol = $("researchSymbol").value;
  return {
    symbol,
    enabled: config,
    orbRetest: $("retest").checked,
    inverse: $("inverse").checked,
    preset: $("cost").value,
  };
}
function renderStrategies(result) {
  const table = $("strategies");
  table.innerHTML = Object.keys(titles)
    .map(key => {
      const i = Number(key), name = titles[i];
      const item = result?.models.find((m) => m.k === i + 1);
      const checked = config.includes(i + 1);
      const p = item?.latest;
      const cards = item?.active.length ? item.active : p ? [p] : [];
      const price = (v) => (v == null ? "—" : Number(v.toPrecision(7)));
      return (
        '<article><strong data-n="' + (i+1) + '">' + name + (checked ? "" : " (Off)") + "</strong><p>" +
        frames[i] +
        " · " +
        (!checked
          ? "Off"
          : !item
            ? "Loading…"
            : item.count + " historical setups") +
        "</p>" +
        (cards.length
          ? cards
              .map(
                (x) =>
                  '<strong class="' +
                  (x.exit ? "" : "good") +
                  '">' +
                  (x.exit ? "Last closed" : "Simulated open") +
                  " · " +
                  (x.d === 1 ? "LONG" : "SHORT") +
                  "</strong><p>" +
                  stamp(x.time) +
                  "</p><p>" +
                  esc(x.reason) +
                  "</p>Entry " +
                  price(x.entry) +
                  " · SL " +
                  price(x.sl) +
                  " · TP " +
                  price(x.tp) +
                  "<p>Trail " +
                  price(x.trail) +
                  " · " +
                  esc(x.exit || "Monitoring") +
                  "</p>",
              )
              .join("")
          : checked && item
            ? "No setup in this sample."
            : "") +
        '<p><button data-plan="' +
        i +
        '">Open checklist</button></p></article>'
      );
    })
    .join("");
  table.querySelectorAll("[data-plan]").forEach(
    (button) =>
      (button.onclick = safe(async () => {
        const name = $("researchSymbol").value;
        const selected = button.dataset.plan;
        if (
          $("planNotes").value &&
          !window.confirm("Replace your current planning draft?")
        )
          return;
        await navigate("gate");
        $("additionalPlan").hidden = false;
        $("additionalPlan").open = true;
        $("planName").value = selected;
        if (!$("planPair").options.length)
          data.rows.forEach((r) =>
            $("planPair").add(new Option(r.name, r.name)),
          );
        $("planPair").value = name;
        $("planNotes").value = "";
        showPlan();
        $("additionalPlan").scrollIntoView({ block: "center" });
      })),
  );
}
async function research(force = false, stress = false) {
  if (!data?.key) {
    text("coverage", "Connect MT5 to analyse broker candles.");
    return;
  }
  config = Object.keys(data.watch.models)
      .filter((k) => k.startsWith("jarvis") && data.watch.models[k].scan)
      .map((k) => Number(k.slice(6)));
  const names = data.rows.map((r) => r.name);
  const select = $("researchSymbol");
  if (
    Array.from(select.options, (x) => x.value).join("|") !== names.join("|")
  ) {
    const current = select.value || sym;
    select.replaceChildren(...names.map((n) => new Option(n, n)));
    if (names.includes(current)) select.value = current;
  }
  const opts = readOptions();
  const id =
    data.key +
    JSON.stringify(opts) +
    Math.floor(Date.now() / 300000) +
    data.playbook.includes(opts.symbol);
  if (!force && researchId === id) return;
  const turn = ++serial;
  researchId = id;
  renderStrategies(null);
  text("stressResults", "");
  if (!data.playbook.includes(opts.symbol)) {
    text("coverage", "Waiting for closed M5 history for " + opts.symbol + "…");
    return;
  }
  text(
    "coverage",
    stress ? "Running four checks…" : "Evaluating broker history…",
  );
  try {
    const result = await action("playbook", { ...opts, stress });
    if (serial !== turn) return;
    text(
      "coverage",
      result.symbol +
        " · " +
        result.bars +
        " closed M5 bars · through " +
        stamp(result.end),
    );
    renderStrategies(result);
    if (result.audit) {
      const a = result.audit;
      const names = [
        "Remove 10 best wins",
        "Parameter sensitivity",
        "Hours and regimes",
        "Net after costs",
      ];
      $("stressResults").innerHTML =
        "<article><h2>" +
        a.total.n +
        " closed · " +
        a.total.net.toFixed(2) +
        " R after costs</h2>" +
        names
          .map(
            (n, i) =>
              '<p class="' +
              (a.flags[i] ? "good" : "") +
              '">' +
              n +
              " · " +
              (a.flags[i] ? "Passed" : "Failed or insufficient sample") +
              "</p>",
          )
          .join("") +
        "</article>";
    }
  } catch (e) {
    if (serial === turn) {
      researchId = "";
      text("coverage", e.message);
    }
  }
}
window.addEventListener("DOMContentLoaded", () => {
  [
    "researchSymbol",
    "retest",
    "inverse",
    "cost",
  ].forEach(
    (k) =>
      ($(k).onchange = safe(async () => {
        if (k !== "researchSymbol" && k !== "cost") {
          const v = structuredClone(data.watch);
          v.options[optionKeys[k]] = $(k).checked;
          await saveSignals(v);
        }
        await research(true);
      })),
  );
  $("stress").onclick = safe(() => research(true, true));
});

const plans = {
  3:["Mark the 08:00 London M15 high and low including wicks","Use closed 1H structure: bullish LONG only, bearish SHORT only, unclear skip","Confirm the directional break and optional retest. DEMO auto starts at 4R with SL and TP trailing"],
};
function resetPlan() {
  $("planPair").replaceChildren();
  $("planNotes").value = "";
  showPlan();
}
window.addEventListener("DOMContentLoaded", () => {
  $("models").ontoggle = safe(async () => {
    if (!$("models").open || activeTool !== "live") return;
    const name = $("panel").contentDocument?.getElementById("livePair")?.value || sym;
    if (data?.rows.some(r => r.name === name))
      $("researchSymbol").replaceChildren(new Option(name,name));
    await research();
  });
});
function showPlan() {
  const n = $("planName").value;
  $("planChecks").innerHTML = (plans[n] || [])
    .map((x) => '<label><input type="checkbox"> ' + esc(x) + "</label>")
    .join("");
}
window.addEventListener("DOMContentLoaded", () => {
  Object.entries(titles).forEach(([i,t]) => $("planName").add(new Option(t,i)));
  $("planName").onchange = $("planPair").onchange = showPlan;
  showPlan();
  $("planSave").onclick = safe(async () => {
    const name = $("planName").selectedOptions[0].text;
    const pair = $("planPair").value;
    if (!pair || !data.key) throw Error("Waiting for a connected account");
    const checks = Array.from(
      $("planChecks").querySelectorAll("label"),
      (l) => (l.firstChild.checked ? "[x] " : "[ ] ") + l.textContent,
    );
    await action("note", {
      kind: "Strategy",
      title: name + " · " + pair,
      body: checks.join("\n") + "\n" + $("planNotes").value,
    });
    show("Plan saved", name + " · " + pair + " is in Vault.");
  });
});

const optionKeys = {
  retest: "orbRetest",
  inverse: "inverse",
};
let watchStamp = "",
  saving = false;
async function saveSignals(v) {
  if (saving) throw Error("Saving previous change. Please retry.");
  saving = true;
  try {
    const scope = data.key;
    await action("watch", { settings: v });
    if (data.key !== scope) return;
    data.watch = v;
    text("settingStatus", "Saved for this MT5 account.");
  } finally {
    saving = false;
    watchStamp = "";
    updateSignals(data);
  }
}
window.addEventListener("DOMContentLoaded",()=>{
  $("visibleSymbols").onclick=safe(async()=>{
    await action("scan_scope",{mode:"market_watch"});
    text("settingStatus","Scope saved. Waiting for the next MT5 scan.");
  });
});
function updateSignals(r) {
  for (const [id,rules] of Object.entries(r.planRules||{})) {
    if(!r.strategies[id] || Object.hasOwn(plans,id))continue;
    plans[id]=rules;
    $("planName").add(new Option(r.strategies[id],id));
  }
  const scope=r.scope||{};
  $("visibleSymbols").disabled=!r.key||r.armed;
  text("scanCoverage",r.key?[(scope.watchlist_mode==="market_watch"?"MT5 Market Watch":scope.watchlist_mode||"Scanner"),
    r.rows.length+" instruments",r.rows.filter(x=>x.feed==="LIVE").length+" live",scope.warning].filter(Boolean).join(" · "):"Waiting for MT5");
  if (!r.watch) {
    watchStamp = "";
    $("strategySwitches").innerHTML=Object.entries(r.strategies||{}).map(([k,name])=>
      '<tr><td>'+esc(name)+'</td><td colspan="3">Connect MT5 to edit</td></tr>').join("");
    text("autoSummary", "");
    text("settingStatus", "");
    text("signalList", "");
    text("watchStatus", "Waiting for MT5");

    return;
  }
  const models = r.watch.models;
  const count = Object.values(models).filter((x) => x.scan).length;
  const enabled = Object.keys(models)
    .filter((k) => k.startsWith("jarvis") && models[k].scan)
    .map((k) => Number(k.slice(6)));
  text(
    "watchStatus",
    count +
      " strategies enabled · " +
      (enabled.length
        ? "Additional models analysed " + r.monitored + "/" + r.rows.length + " symbols"
        : "Additional models paused") +
      " · Telegram " +
      r.alerts,
  );
  $("signalList").innerHTML =
    r.recent
      .map(
        (x) =>
          "<p>" +
          stamp(x.time) +
          " · " +
          esc(x.message).replaceAll("\n", "<br>") +
          "</p>",
      )
      .join("") || "<p>Waiting for new live setups.</p>";
  const autoCount = Object.values(models).filter(x => x.scan && x.auto).length;
  text("autoSummary", r.kind === "real" ? "REAL | Analysis and manual orders only" :
    r.approved.length ? autoCount + " of " + Object.keys(models).length + " enabled for DEMO auto entry | " +
      (r.armed ? "Armed" : "Paused" + (r.manualIssue ? " - " + r.manualIssue : "")) :
      "Connect the configured DEMO account to edit auto entry.");
  const fingerprint = JSON.stringify([r.key, r.watch, r.armed, r.approved]);
  if (saving || watchStamp === fingerprint) return;
  watchStamp = fingerprint;
  config = enabled;
  researchId = "";
  for (const [id, key] of Object.entries(optionKeys))
    $(id).checked = r.watch.options[key];
  $("strategySwitches").innerHTML = Object.entries(models).sort(([a],[b])=>Number(b.startsWith("strata"))-Number(a.startsWith("strata")))
    .map(
      ([id, v]) =>
        '<tr class="'+(smcFocus.has(id)?"smc-priority":"")+'"><td>' + smcTag(id) +
        
        '<a class="strategyGuide" title="Explore visual guide" href="#guide=' + encodeURIComponent(id) + '">' +
        esc(r.strategies[id]) + '<span aria-hidden="true"> ↗</span></a></td>' +
        ["scan", "telegram", "auto"]
          .map((k) => {
            if (k === "auto") {
              if (!r.approved.includes(id)) return "<td>Manual only</td>";
              return '<td><button type="button" class="modelAuto" role="switch" aria-label="' +
                esc(r.strategies[id] + " DEMO auto entry") + '" data-model="' + id +
                '" aria-checked="' + v.auto + '"' + (v.scan ? "" : " disabled") +
                '><i></i>' + (v.auto ? "ON" : "OFF") + '</button></td>';
            }
            return (
              '<td><input type="checkbox" aria-label="' +
              esc(r.strategies[id] + " " + k) +
              '" data-id="' +
              id +
              '" data-flag="' +
              k +
              '" ' +
              (v[k] ? "checked " : "") +
              (r.armed || (!v.scan && k !== "scan") ? "disabled" : "") +
              "></td>"
            );
          })
          .join("") +
        "</tr>",
    )
    .join("");
  $("strategySwitches").querySelectorAll(".modelAuto").forEach(button => {
    button.onclick = safe(async () => {
      if (saving || data.key !== r.key) return;
      const model = button.dataset.model;
      const enabled = !models[model].auto;
      saving = true;
      $("strategySwitches").querySelectorAll("input,button").forEach(el => el.disabled = true);
      text("settingStatus", "Saving...");
      try {
        const result = await action("strategy_auto", {model, enabled});
        if (data.key !== r.key) return;
        data.watch = result.watch;
        text("settingStatus", r.strategies[model] + (enabled ? " - DEMO auto entry ON." : " - DEMO auto entry OFF. Scanning continues."));
      } catch (e) {
        text("settingStatus", "Save failed. " + e.message);
        throw e;
      } finally {
        saving = false;
        watchStamp = "";
        updateSignals(data);
      }
    });
  });
  $("strategySwitches")
    .querySelectorAll("input")
    .forEach(
      (box) =>
        (box.onchange = safe(async () => {
          const next = structuredClone(data.watch);
          const model = next.models[box.dataset.id];
          model[box.dataset.flag] = box.checked;
          if (!model.scan) model.auto = false;
          await saveSignals(next);
        })),
    );
}
window.addEventListener("DOMContentLoaded", () => {
  $("goSignals").onclick = safe(async () => {
    await navigate("controls");
    $("signalPanel").scrollIntoView({ block: "start" });
  });
});
window.jarvisPositionCount = () => data?.key && !data.brokerOffline && data.age<=30 ? data.positions.length : null;
async function openJournalPositions() {
  resetJournal();
  $("tradeFilter").value="Open";
  $("activity").open=false;
  renderTrades();
  await navigate("events");
  $("trades").closest(".scroll").scrollTop=0;
  window.scrollTo(0,0);
}
window.addEventListener("message", async (ev) => {
  if (
    ev.origin !== location.origin ||
    ev.source !== $("panel").contentWindow ||
    !data?.key
  )
    return;
  if(ev.data?.jarvisOpenTrades===true && view==="embedded" && activeTool==="live"){
    await safe(openJournalPositions)();
    return;
  }
  const k = ev.data?.jarvisPlan;
  const name = ev.data?.symbol;
  if (
    !Number.isInteger(k) ||
    !Object.hasOwn(titles,k-1) ||
    !data.rows.some((r) => r.name === name)
  )
    return;
  if ($("planNotes").value && !confirm("Replace your current planning draft?"))
    return;
  await navigate("gate");
  $("additionalPlan").open = true;
  $("planName").value = String(k - 1);
  $("planPair").value = name;
  $("planNotes").value = "";
  showPlan();
  $("additionalPlan").scrollIntoView({ block: "center" });
});

async function guideDestination() {
  const match = /^#guide=([a-zA-Z0-9_]+)$/.exec(location.hash);
  if (!match) return;
  for(let i=0;i<100 && !data?.strategies;i++) await new Promise(resolve=>setTimeout(resolve,100));
  if(location.hash!==match[0])return;
  history.replaceState(null,"",location.pathname+location.search);
  if(!Object.hasOwn(data?.strategies||{},match[1]))return show("Visual guides","Strategy unavailable.");
  const source=data.key;
  await navigate("live");
  const frame=$("panel");
  for(let i=0;i<100;i++){
    if(view!=="embedded"||activeTool!=="live"||source!==data.key)return;
    const guides=frame.contentWindow?.AuroraGuides;
    if(guides){
      frame.scrollIntoView({block:"nearest"});
      guides.open(match[1]);
      return;
    }
    await new Promise(resolve=>setTimeout(resolve,100));
  }
  show("Visual guides","Scanner is still loading. Please reopen the guide.");
}
window.addEventListener("DOMContentLoaded",()=>{
  window.addEventListener("hashchange",safe(guideDestination));
  safe(guideDestination)();
});
