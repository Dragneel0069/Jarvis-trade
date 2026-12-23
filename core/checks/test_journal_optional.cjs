'use strict';
// Regression checks for optional historical journal values. Runs actual page handlers
// against the deterministic DOM and an in-memory transaction adapter. This is not
// a browser layout test or an implementation of IndexedDB.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert/strict');
const { randomUUID } = require('crypto');
const sourcePath = path.resolve(process.argv[2] || path.join(__dirname, '..', 'SMT_Trading_Journal.html'));
const source = fs.readFileSync(sourcePath, 'utf8');
const script = [...source.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)][0][1];
const helperPath = [path.join(__dirname, 'guide_dom.cjs'), path.join(path.dirname(sourcePath), 'checks', 'guide_dom.cjs')].find(fs.existsSync);
assert(helperPath, 'guide_dom.cjs must be beside the check or in the application checks directory');
const { document, elements, E, Option } = require(helperPath).environment(source);

// Let V8 locate the end of the original function/statement, including multiline
// functions and braces in strings. The source under test is never rewritten.
function statement(marker) {
  const start = script.indexOf(marker);
  assert(start >= 0, 'Missing production source: ' + marker);
  for (let end = start; end < script.length; end++) {
    if (!';}'.includes(script[end])) continue;
    const candidate = script.slice(start, end + 1);
    try { new vm.Script(candidate); return candidate; } catch (_) { /* incomplete */ }
  }
  throw Error('Could not extract ' + marker);
}
function declaration(name) {
  const prefix = script.includes('async function ' + name + '(') ? 'async function ' : 'function ';
  return statement(prefix + name + '(');
}

// Extend only the missing native DOM contracts used by the journal controller.
Object.defineProperty(E.prototype, 'required', {
  get() { return this.hasAttribute('required'); },
  set(value) { value ? this.setAttribute('required', '') : this.removeAttribute('required'); }
});
const valueDescriptor = Object.getOwnPropertyDescriptor(E.prototype, 'value');
Object.defineProperty(E.prototype, 'value', {
  get() { return this.tagName === 'OPTION' && this._value === null && !this.hasAttribute('value') ? this.textContent : valueDescriptor.get.call(this); },
  set(value) { valueDescriptor.set.call(this, value); }
});
for (const [method, tag] of [['insertRow', 'tr'], ['insertCell', 'td'], ['createTHead', 'thead'], ['createTBody', 'tbody']]) {
  E.prototype[method] = function () { const node = new E(tag); this.append(node); return node; };
}
E.prototype.insertAdjacentHTML = function (_, text) { if (text) this.append(document.createTextNode(text)); };
const downloads = [];
const nativeClick = E.prototype.click;
E.prototype.click = function () { if (this.tagName === 'A' && this.download) downloads.push({ href: this.href, name: this.download }); return nativeClick.call(this); };
const form = elements.tradeForm;
const controls = () => form.querySelectorAll('input,select,textarea');
form.elements = { namedItem(name) { return controls().find(e => e.getAttribute('name') === name) || null; } };
form.reset = () => {
  for (const control of controls()) {
    if (control.tagName === 'SELECT') control.value = (control.children.find(e => e.selected) || control.children[0])?.value || '';
    else control.value = control.getAttribute('value') ?? (control.tagName === 'TEXTAREA' ? control.textContent : '');
    control.checked = control.hasAttribute('checked');
  }
};
// Constraint checks here verify the parsed form contract. Browser constraint
// validation remains a separate integration check.
form.checkValidity = () => controls().every(control => {
  if (control.required && !control.value) return false;
  if (control.getAttribute('type') !== 'number' || control.value === '') return true;
  const value = Number(control.value);
  return Number.isFinite(value) && (!control.hasAttribute('min') || value >= Number(control.getAttribute('min'))) && (!control.hasAttribute('max') || value <= Number(control.getAttribute('max')));
});
class FormSnapshot {
  constructor(target) { this.rows = target.querySelectorAll('input,select,textarea').filter(e => e.getAttribute('name') && !e.disabled).map(e => [e.getAttribute('name'), e.value]); }
  [Symbol.iterator]() { return this.rows[Symbol.iterator](); }
}
for (const key of ['before', 'after']) {
  for (const [suffix, tag] of [['Preview', 'img'], ['Info', 'small']]) {
    const node = new E(tag); node.setAttribute('id', key + suffix); elements.uploads.append(node);
  }
}

const defaults = { maxRisk: 1, maxLoss: 2, minRR: 2, core: 'Core rules', gold: 'Session notes', riskRules: 'Risk rules', smc: 'Entry rules' };
class MemoryDB {
  constructor() { this.stores = { trades: new Map(), settings: new Map([['plan', structuredClone(defaults)]]) }; this.transactions = 0; }
  transaction(names, mode) {
    this.transactions++;
    names = Array.isArray(names) ? names : [names];
    const writable = mode === 'readwrite';
    const copies = Object.fromEntries(names.map(name => [name, new Map([...this.stores[name]].map(([k, v]) => [k, structuredClone(v)]))]));
    const tx = { objectStore: name => {
      const store = copies[name]; assert(store, 'Unexpected object store: ' + name);
      return {
        getAll: () => ({ result: [...store.values()].map(value => structuredClone(value)) }),
        get: key => ({ result: structuredClone(store.get(key)) }),
        put: (value, key) => { assert(writable); store.set(key ?? value.id, structuredClone(value)); },
        delete: key => { assert(writable); store.delete(key); },
        clear: () => { assert(writable); store.clear(); }
      };
    } };
    queueMicrotask(() => { if (writable) for (const name of names) this.stores[name] = copies[name]; tx.oncomplete?.(); });
    return tx;
  }
}
const objectURLs = new Map();
let nextURL = 0;
class TestFileReader {
  readAsDataURL(blob) { blob.arrayBuffer().then(data => { this.result = `data:${blob.type};base64,${Buffer.from(data).toString('base64')}`; this.onload?.(); }).catch(error => { this.error = error; this.onerror?.(); }); }
}
const errors = [], notices = [], db = new MemoryDB();
const context = {
  console, document, Option, Blob, FileReader: TestFileReader, FormData: FormSnapshot,
  Date, Number, Object, Array, String, Math, JSON, Promise, Set, Map, Error, Uint8Array,
  Intl, structuredClone, atob: value => Buffer.from(value, 'base64').toString('binary'),
  URL: { createObjectURL(blob) { const url = 'blob:test-' + (++nextURL); objectURLs.set(url, blob); return url; }, revokeObjectURL(url) { objectURLs.delete(url); } },
  crypto: { randomUUID }, queueMicrotask, setTimeout: () => 0, clearTimeout() {},
  getComputedStyle: () => ({ getPropertyValue: key => ({ '--accent2': '#43e5bc', '--red': '#ff7b94', '--muted': '#b5bdd5', '--line': '#283046' }[key] || '') }),
  $: id => document.getElementById(id), all: (selector, root = document) => root.querySelectorAll(selector),
  form, F: name => form.elements.namedItem(name), db, trades: [], plan: structuredClone(defaults), defaults,
  sessions: ['Asia', 'London', 'New York', 'London/NY overlap', 'Other'],
  outcomes: ['Open', 'Win', 'Loss', 'Breakeven'], grades: ['A+', 'A', 'B', 'C'], pairs: ['XAU/USD', 'EUR/USD'],
  imageTypes: ['image/png', 'image/jpeg', 'image/webp', 'image/gif', 'image/bmp', 'image/avif'],
  editing: null, photos: { before: null, after: null }, snapshot: null, formDirty: false,
  previewUrls: {}, thumbUrls: [], persistedInstrumentKey: '', busy: false, page: 0, activeTab: 'journal', chartHover: null,
  localDate: () => '2026-12-11T12:00', today: () => '2026-12-11',
  num: value => value === '' || value == null ? NaN : Number(value),
  fmt: value => Number.isFinite(value) ? value.toFixed(2) : '—',
  money: value => new Intl.NumberFormat('en-US', { style: 'currency', currency: 'USD' }).format(value),
  report: error => errors.push(error), notice: message => notices.push(message), confirm: () => true,
  gateUpdate() {}, renderAll() {}, showPlan() {}, visualIcon: () => '', tab: name => { context.activeTab = name; },
  scrollTo() {}, devicePixelRatio: 1
};
context.window = context; context.globalThis = context;
vm.createContext(context);
for (const name of ['validInstrument', 'options', 'registerInstrumentPairs', 'rr', 'journalNumber', 'validateTrade', 'validPlan', 'discardOK', 'calcForm', 'resetForm', 'editTrade', 'setPhoto', 'renderPhoto', 'renderPhotos', 'stats', 'blobToData', 'dataToBlob', 'txDone', 'write', 'readDB', 'reload', 'action', 'addCell', 'btn', 'pillCell', 'renderJournal', 'renderMetrics', 'breakdown', 'renderOutcomes', 'drawChart']) {
  vm.runInContext(declaration(name), context, { filename: path.basename(sourcePath) + ':' + name });
}
vm.runInContext(statement('const closedTrades='), context);
for (const marker of ['form.onsubmit=', "$('exportBtn').onclick=", "$('importFile').onchange="]) vm.runInContext(statement(marker), context);
const realAction = context.action;
context.action = fn => (context.lastAction = realAction(fn));
for (const [id, values, first] of [['jPair', context.pairs], ['jSession', context.sessions], ['fPair', context.pairs, 'All'], ['fSession', context.sessions, 'All'], ['fOutcome', context.outcomes, 'All'], ['fGrade', context.grades, 'All']]) context.options(elements[id], values, first);

let checks = 0;
function pass(label) { checks++; console.log('PASS: ' + label); }
const numericFields = ['entry', 'sl', 'tp', 'risk', 'pnl', 'actual'];
function base(overrides = {}) {
  return { id: randomUUID(), date: '2026-12-11T12:00', pair: 'XAU/USD', direction: 'Long', session: 'London', htf: '', ltf: '', entry: null, sl: null, tp: null, risk: null, planned: null, actual: null, outcome: 'Open', pnl: null, grade: 'A', pre: '', post: '', before: null, after: null, setup: null, ...overrides };
}
function validate(overrides) { return context.validateTrade(base(overrides)); }
async function submit(values = {}, pictures = {}) {
  context.resetForm();
  for (const [key, value] of Object.entries(values)) context.F(key).value = value;
  context.photos = { before: null, after: null, ...pictures };
  context.calcForm();
  assert(form.checkValidity(), 'Optional form should pass parsed native constraints');
  const errorCount = errors.length, before = new Set(db.stores.trades.keys());
  form.onsubmit({ preventDefault() {} }); await context.lastAction;
  assert.equal(errors.length, errorCount, errors.at(-1)?.message);
  const record = [...db.stores.trades.values()].find(t => !before.has(t.id));
  assert(record, 'Actual submit handler must persist a new trade');
  return record;
}
async function importJSON(data, shouldFail = false) {
  const count = errors.length;
  elements.importFile.files = [{ text: async () => JSON.stringify(data) }];
  elements.importFile.onchange(); await context.lastAction;
  assert.equal(errors.length - count, shouldFail ? 1 : 0, errors.at(-1)?.message);
}
async function screenshotBytes(blob) { return blob == null ? null : Buffer.from(await blob.arrayBuffer()).toString('hex'); }

(async () => {
  for (const value of ['', '  ', '\t', null, undefined]) assert.equal(context.journalNumber(value), null);
  assert.equal(context.journalNumber('0'), 0); assert.equal(context.journalNumber('-1.5'), -1.5);
  assert(Number.isNaN(context.journalNumber('not a number')));
  for (const outcome of context.outcomes) {
    const record = validate({ outcome });
    for (const key of [...numericFields, 'planned']) assert.equal(record[key], null);
  }
  const missing = base(); for (const key of numericFields) delete missing[key];
  context.validateTrade(missing); for (const key of numericFields) assert.equal(missing[key], null);
  pass('blank numeric values normalize to null for Open, Win, Loss and Breakeven; missing import keys normalize too');

  const partial = validate({ entry: 2650, outcome: 'Win', pnl: 12.5 });
  assert.equal(partial.entry, 2650); assert.equal(partial.sl, null); assert.equal(partial.actual, null); assert.equal(partial.planned, null);
  assert.equal(validate({ outcome: 'Loss', actual: -1.2 }).pnl, null);
  assert.equal(validate({ outcome: 'Breakeven', actual: 0, pnl: 0 }).actual, 0);
  assert.equal(validate({ entry: 100, sl: 105, tp: 90 }).planned, null, 'Off-plan long geometry should be recorded without fabricated R:R');
  assert.equal(validate({ entry: 100, sl: 95, tp: 110, risk: 0.25 }).planned, 2);
  assert.equal(validate({ direction: 'Short', entry: 100, sl: 105, tp: 90 }).planned, 2);
  assert.equal(validate({ outcome: 'Open', actual: 2, pnl: 100 }).pnl, null);
  for (const [field, value] of [['entry', 0], ['sl', -1], ['tp', Infinity], ['risk', 0], ['risk', 101], ['actual', NaN], ['pnl', '100'], ['entry', true]]) {
    assert.throws(() => validate({ [field]: value }), undefined, field + ' must reject a supplied invalid value');
  }
  for (const [outcome, value] of [['Win', -1], ['Win', 0], ['Loss', 0], ['Loss', 1], ['Breakeven', 1]]) {
    assert.throws(() => validate({ outcome, pnl: value })); assert.throws(() => validate({ outcome, actual: value }));
  }
  const prior = { entry: 100, sl: 95, tp: 110, risk: 0.25 };
  assert.equal(validate({ ...prior, setup: { original: { ...prior } } }).setup.modified, false);
  assert.equal(validate({ ...prior, entry: null, setup: { original: { ...prior } } }).setup.modified, true);
  pass('partial levels, independent PnL/R and off-plan geometry save; supplied invalid numbers/signs still reject');

  const picture = new Blob([new Uint8Array([137, 80, 78, 71, 0, 255, 17, 9])], { type: 'image/png' });
  const pictureAfter = new Blob([new Uint8Array([255, 216, 255, 0, 17, 37])], { type: 'image/jpeg' });
  const outcomeOnly = await submit({ outcome: 'Loss', post: 'Remember the outcome, not the prices.' }, { before: picture, after: pictureAfter });
  for (const key of [...numericFields, 'planned']) assert.equal(outcomeOnly[key], null);
  assert.equal(await screenshotBytes(outcomeOnly.before), await screenshotBytes(picture));
  assert.equal(context.F('risk').value, '', 'New journal risk must not invent a percentage');
  assert.equal(context.F('outcome').value, 'Open');
  for (const key of numericFields) assert.equal(context.F(key).required, false, key + ' must be optional');
  assert.equal(context.F('date').required, true, 'Existing basic form validation remains');
  for (const outcome of ['Win', 'Loss', 'Breakeven']) {
    context.F('outcome').value = outcome; context.calcForm();
    for (const key of numericFields) assert.equal(context.F(key).required, false);
  }
  context.editTrade(outcomeOnly);
  for (const key of numericFields) assert.equal(context.F(key).value, '');
  assert.equal(context.editing, outcomeOnly.id); assert.equal(context.photos.before.size, picture.size);
  context.F('post').value = 'Edited sparse record';
  const previousCount = db.stores.trades.size, previousErrors = errors.length;
  form.onsubmit({ preventDefault() {} }); await context.lastAction;
  assert.equal(errors.length, previousErrors); assert.equal(db.stores.trades.size, previousCount);
  assert.equal(db.stores.trades.get(outcomeOnly.id).post, 'Edited sparse record');
  assert.equal(await screenshotBytes(db.stores.trades.get(outcomeOnly.id).after), await screenshotBytes(pictureAfter));
  const moneyOnly = await submit({ outcome: 'Win', pnl: '40', pre: 'PnL known, exact prices unknown' });
  const rOnly = await submit({ outcome: 'Loss', actual: '-1', entry: '100' });
  const be = await submit({ outcome: 'Breakeven', pnl: '0', actual: '0' });
  assert.equal(moneyOnly.actual, null); assert.equal(rOnly.pnl, null); assert.equal(rOnly.planned, null);
  context.editTrade(be); assert.equal(context.F('pnl').value, '0'); assert.equal(context.F('actual').value, '0');
  context.resetForm(); context.F('entry').value = '100'; context.F('sl').value = '105'; context.F('tp').value = '90'; context.calcForm();
  assert.equal(context.F('planned').value, ''); assert.match(elements.journalLevelHint.textContent, /can still save/i);
  await submit({ entry: '100', sl: '105', tp: '90', outcome: 'Win' });
  pass('actual submit/edit/reset handlers save sparse closed trades with screenshots, preserve zero, and keep all numeric controls optional');

  const sample = [base({ outcome: 'Win', pnl: 100, actual: 2 }), base({ outcome: 'Loss', pnl: -40 }), base({ outcome: 'Win', actual: 4 }), base({ outcome: 'Loss' }), base({ outcome: 'Breakeven', pnl: 0, actual: 0 })];
  const stats = context.stats(sample);
  assert.equal(stats.n, 5); assert.equal(stats.w, 2); assert.equal(stats.rate, 40);
  assert.equal(stats.moneyN, 3); assert.equal(stats.rN, 3); assert.equal(stats.p, 60); assert.equal(stats.avg, 2); assert.equal(stats.pf, '2.50');
  const unknownStats = context.stats([base({ outcome: 'Win' })]);
  assert.equal(unknownStats.moneyN, 0); assert.equal(unknownStats.rN, 0); assert.equal(unknownStats.p, null); assert.equal(unknownStats.avg, null); assert.equal(unknownStats.pf, '—');
  const zeroStats = context.stats([be]); assert.equal(zeroStats.moneyN, 1); assert.equal(zeroStats.rN, 1); assert.equal(zeroStats.p, 0); assert.equal(zeroStats.avg, 0);
  assert.equal(context.stats([base({ pnl: undefined, actual: NaN })]).moneyN, 0);
  context.trades = [base({ outcome: 'Win' })]; context.renderMetrics(); context.renderJournal(); context.breakdown('sessionsTable', 'session', context.sessions);
  assert.equal(elements.metrics.children[2].children[1].textContent, '—');
  assert.equal(elements.metrics.children[3].children[1].textContent, '—');
  assert.equal(elements.metrics.children[5].children[1].textContent, '1W');
  assert.match(elements.equityCoverage.textContent, /0 \/ 1/);
  assert(!elements.tradeRows.textContent.includes('null')); assert(!elements.tradeRows.textContent.includes('undefined'));
  const london = elements.sessionsTable.querySelectorAll('tr').find(row => row.children[0]?.textContent === 'London');
  assert.equal(london.children[3].textContent, '—'); assert.equal(london.children[4].textContent, '—');
  pass('analytics use separate finite PnL/R denominators, count known zero and all outcomes, and render missing values as dashes');

  const canvasLog = [];
  const canvasContext = new Proxy({ createLinearGradient: () => ({ addColorStop() {} }), fillText: (...args) => canvasLog.push(['text', ...args]), lineTo: (...args) => canvasLog.push(['line', ...args]), moveTo: (...args) => canvasLog.push(['move', ...args]) }, { get: (target, key) => key in target ? target[key] : () => {} });
  elements.equity.clientWidth = 700; elements.equity.clientHeight = 300; elements.equity.getContext = () => canvasContext;
  context.activeTab = 'analytics'; context.chartHover = 688;
  context.trades = [base({ date: '2026-12-10T10:00', outcome: 'Win', pnl: 10 }), base({ date: '2026-12-11T11:00', outcome: 'Loss' })];
  context.drawChart(); assert.match(elements.chartTip.textContent, /2026-12-10 10:00.*\$10\.00/);
  assert(canvasLog.filter(x => x[0] === 'line' || x[0] === 'move').every(x => x.slice(1).every(Number.isFinite)));
  context.trades = [base({ outcome: 'Loss' })]; canvasLog.length = 0; context.drawChart();
  assert(canvasLog.some(x => x[0] === 'text' && /Add PnL/.test(x[1]))); assert.equal(elements.chartTip.hidden, true);
  pass('equity uses recorded PnL only, excludes later unknown results and handles no numeric data');

  const legacy = base({ id: 'legacy-full-trade', direction: 'Short', entry: 100, sl: 105, tp: 90, risk: 0.5, actual: 1.7, pnl: 17, outcome: 'Win', before: picture, after: pictureAfter });
  context.validateTrade(legacy); await context.write('trades', 'put', legacy); await context.reload();
  const exportErrors = errors.length; await elements.exportBtn.onclick(); assert.equal(errors.length, exportErrors);
  const download = downloads.at(-1); assert(download && download.name.endsWith('.json'));
  const backup = JSON.parse(await objectURLs.get(download.href).text());
  assert.equal(backup.format, 'SMTTradingDesk'); assert.equal(backup.version, 1);
  const exportedSparse = backup.trades.find(t => t.id === outcomeOnly.id);
  assert.equal(exportedSparse.entry, null); assert.equal(exportedSparse.planned, null); assert.match(exportedSparse.before, /^data:image\/png;base64,/);
  const exportIDs = backup.trades.map(t => t.id).sort();
  await context.write('trades', 'put', base({ id: 'remove-on-restore' }));
  await importJSON(backup);
  assert.deepEqual([...db.stores.trades.keys()].sort(), exportIDs);
  const restored = db.stores.trades.get(outcomeOnly.id);
  assert.equal(restored.entry, null); assert.equal(restored.actual, null);
  assert.equal(await screenshotBytes(restored.before), await screenshotBytes(picture));
  assert.equal(await screenshotBytes(restored.after), await screenshotBytes(pictureAfter));
  const legacyBackup = { ...backup, trades: backup.trades.filter(t => t.id === legacy.id) };
  await importJSON(legacyBackup); const oldRestored = db.stores.trades.get(legacy.id);
  assert.equal(oldRestored.planned, 2); assert.equal(oldRestored.entry, 100); assert.equal(oldRestored.pnl, 17);
  assert.equal(await screenshotBytes(oldRestored.before), await screenshotBytes(picture));
  await importJSON(backup);
  for (const corrupt of [{ entry: '100' }, { before: 'data:text/plain;base64,SGVsbG8=' }, { outcome: 'Win', pnl: -2 }]) {
    const broken = structuredClone(backup); Object.assign(broken.trades[0], corrupt);
    const ids = [...db.stores.trades.keys()].sort(), transactionCount = db.transactions;
    await importJSON(broken, true);
    assert.deepEqual([...db.stores.trades.keys()].sort(), ids);
    assert.equal(db.transactions, transactionCount, 'Invalid import must be rejected before any replacement transaction');
  }
  pass('actual JSON export/import preserves nulls, old complete backups and screenshot bytes; invalid imports leave records untouched');

  assert.equal(context.rr('Long', 100, 95, 110), 2); assert.equal(context.rr('Short', 100, 105, 90), 2);
  for (const levels of [[null, 95, 110], [100, null, 110], [100, 100, 110], [100, 105, 90]]) assert(Number.isNaN(context.rr('Long', ...levels)));
  assert(Number.isNaN(context.num('')), 'Shared planner number parser must still reject an empty number');
  assert.match(declaration('gateUpdate'), /outcome==='Loss'/, 'Daily loss cap continues to use declared outcomes');
  pass('planner R:R still rejects missing/invalid levels; journal nullability does not relax planning calculations');
  console.log(`Completed ${checks} journal regression groups against ${path.basename(path.dirname(sourcePath))}.`);
  console.log('Scope: production controller functions and handlers, parsed HTML, transactional adapter and Canvas command checks. Native browser layout and native IndexedDB are not exercised.');
})().catch(error => { console.error(error); process.exitCode = 1; });
