'use strict';
// Tests actual embedded diagrams; this is structural/semantic QA, not a browser-layout test.
const fs = require('fs');
const path = require('path');
const vm = require('vm');
const assert = require('assert');
const {spawnSync} = require('child_process');
const root = path.resolve(__dirname, '..');
const html = fs.readFileSync(path.join(root, 'SMT_Trading_Journal.html'), 'utf8');
const scripts = [...html.matchAll(/<script[^>]*>([\s\S]*?)<\/script>/g)].map(m => m[1]);
const moduleArg = process.argv.indexOf('--module');
const source = moduleArg >= 0 ? fs.readFileSync(process.argv[moduleArg + 1], 'utf8') : scripts.find(s => s.includes('window.AuroraGuideAtlas') && s.includes('definitions') && !s.includes('document.getElementById'));
assert(source, 'The self-contained HTML must embed AuroraGuideAtlas.');
const context = {window: {}, console, Math, Number, String, Object, Array, JSON};
vm.createContext(context);
vm.runInContext(source, context, {timeout: 1000});
const atlas = context.window.AuroraGuideAtlas;
assert(atlas && typeof atlas.render === 'function', 'Illustration renderer must be available.');
const keys = ['five', 'course15', 'course4h', 'flip', 'volume', 'ifvg', 'mm', 'wyckoff'];
assert.deepEqual(Object.keys(atlas.definitions).sort(), [...keys].sort());
const variants = [];
for (const model of keys) {
  const d = atlas.definitions[model];
  assert(d.title && d.subtitle && d.contextTF && d.executionTF, model + ' needs timeframe context.');
  assert(Array.isArray(d.steps) && d.steps.length >= 3, model + ' needs a meaningful walkthrough.');
  assert(d.trigger.long && d.trigger.short && d.invalidation.long && d.invalidation.short, model + ' needs both directional rules.');
  for (const [i, step] of d.steps.entries()) {
    assert(step.title && step.long && step.short, model + ' step ' + i + ' must explain both sides.');
  }
  const complete = {};
  for (const direction of [1, -1]) {
    let previous = null;
    for (let step = 0; step < d.steps.length; step++) {
      for (const outcome of ['setup', 'invalid']) {
        const svg = atlas.render(model, direction, step, outcome);
        assert(typeof svg === 'string' && svg.includes('<svg'), model + ' returns an SVG.');
        assert(!/\b(?:NaN|Infinity|undefined)\b/.test(svg), model + ' must not expose invalid coordinates.');
        assert(!/<(?:script|foreignObject)\b/i.test(svg), 'Diagrams must not include executable markup.');
        assert(!/\bon\w+\s*=/i.test(svg), 'Diagrams must not contain inline event handlers.');
        variants.push({model, direction, step, outcome, svg});
        if (outcome === 'setup') {
          if (previous !== null) assert.notEqual(svg, previous, model + ' steps must change the illustration.');
          previous = svg;
          if (step === d.steps.length - 1) complete[direction] = svg;
        }
      }
    }
    const setup = atlas.render(model, direction, d.steps.length - 1, 'setup');
    const invalid = atlas.render(model, direction, d.steps.length - 1, 'invalid');
    assert.notEqual(setup, invalid, model + ' needs a distinct failed-zone example.');
  }
  assert.notEqual(complete[1], complete[-1], model + ' must distinguish long and short diagrams.');
}
const allText = model => JSON.stringify(atlas.definitions[model]).toLowerCase();
assert(/limit|zone.edge|zone edge/.test(allText('course15')), 'Simplified 15m must identify a limit-entry location.');
assert(/manual|discretion/.test(allText('flip')) && /proxy|review/.test(allText('flip')), 'Flip cannot promise automatic course equivalence or approval.');
assert(/later|subsequent/.test(allText('five')) && /outside/.test(allText('five')), 'Five-star must require a later close outside its OB.');
assert(/tick/.test(allText('volume')), 'Volume guide must distinguish feed tick activity.');
const py = spawnSync(process.env.CODEX_PRIMARY_RUNTIME_PYTHON || (process.platform === 'win32' ? 'python' : 'python3'), ['-c', String.raw`
import json,sys,math
import xml.etree.ElementTree as etree
items=json.load(sys.stdin)
ns={'s':'http://www.w3.org/2000/svg'}
for item in items:
    label=f"{item['model']} {item['direction']} step={item['step']} {item['outcome']}"
    root=etree.fromstring(item['svg'].encode())
    assert root.tag.rsplit('}',1)[-1]=='svg',label
    view=[float(x) for x in root.get('viewBox','').replace(',',' ').split()]
    assert len(view)==4 and view[2]>0 and view[3]>0,label+' viewBox'
    ids=[x.get('id') for x in root.iter() if x.get('id')]
    assert len(ids)==len(set(ids)),label+' duplicate SVG id'
    assert root.get('role')=='img',label+' accessible role'
    for target in root.get('aria-labelledby','').split():
        assert target in ids,label+' missing accessible label '+target
    assert any(x.tag.rsplit('}',1)[-1]=='title' and ''.join(x.itertext()).strip() for x in root),label+' title'
    assert any(x.tag.rsplit('}',1)[-1]=='desc' and ''.join(x.itertext()).strip() for x in root),label+' description'
    text=' '.join(root.itertext()).lower()
    assert any(w in text for w in ['illustrat','schematic','example']),label+' illustrative label'
    for el in root.iter():
        for attr in ('width','height','r','rx','ry'):
            raw=el.get(attr)
            if raw is None or '%' in raw or not raw.replace('.','',1).replace('-','',1).isdigit():continue
            assert float(raw)>=0,label+' negative '+attr
print('PASS: XML, accessibility labels, unique IDs and finite nonnegative geometry for '+str(len(items))+' diagram variants')
`], {input: JSON.stringify(variants), encoding:'utf8', maxBuffer: 16 * 1024 * 1024});
assert.equal(py.status, 0, py.stderr || py.stdout);
process.stdout.write(py.stdout);
console.log('PASS: all eight models, long/short text, progressive steps and separate invalidation examples');
console.log('PASS: Simplified entry-location distinction, Flip manual review, five-star later close and tick-activity terminology');

