from pathlib import Path
import json,csv,zipfile,math
from playwright.sync_api import sync_playwright,expect
home=Path(__file__).resolve().parent
s=(home/'summary.json').read_text()
d=json.loads(s)
out=home/'Jarvis_Backtest.html'
out.write_text((home/'template.html').read_text('utf-8-sig').replace('__REPORT__',s.replace('<',r'\u003c')),encoding='utf8')
rows=list(csv.DictReader((home/'trades.csv').open(encoding='utf-8-sig')))
assert len(rows)==d['total']['trades'] and len(d['pairs'])==144
assert len({(x['symbol'],x['strategy']) for x in d['pairs']})==144
for group in d['pairs']+d['symbols']+d['strategies']:
    r=[p for p in rows if all(group[k]==p[k] for k in ('strategy','symbol') if k in group)]
    assert abs(sum(float(x['USD']) for x in r)-group['net_USD'])<.00501
    assert len(r)==group['trades']
    assert sum(float(x['USD'])>0 for x in r)==group['wins']
    assert group['max_DD_USD']>=0 and group['max_DD_USD']>=-group['net_USD']-.01
for name,series in d['curves']:
    g=next((x for x in d['strategies']+d['symbols'] if name in (x.get('symbol'),x.get('strategy'))),d['total'])
    assert abs(series[-1]-g['net_USD'])<.011 and len(series)==29
    assert max(max(series[:i+1])-v for i,v in enumerate(series))<=g['max_DD_USD']+.012
with sync_playwright() as pw:
    browser=pw.chromium.launch(channel='chrome',headless=True)
    p=browser.new_page(viewport={'width':1460,'height':1050})
    errors=[]
    p.on("pageerror",lambda e:errors.append(str(e)))
    p.goto(out.as_uri())
    expect(p.locator('tbody tr')).to_have_count(12)
    p.screenshot(path=str(home/'overview.png'),full_page=True)
    p.locator('tbody tr').first.click()
    assert p.locator('#series').input_value()!='0'
    for i,n in [(1,12),(2,144),(3,12),(4,12)]:
        p.locator('#tabs button').nth(i).click()
        expect(p.locator('tbody tr')).to_have_count(n)
        if i==2:
            p.select_option('#filter','BTCUSD')
            expect(p.locator('tbody tr')).to_have_count(12)
        if i==3:
            p.select_option('#filter','max_DD_USD')
            expect(p.locator('[data-row]')).to_have_count(144)
            p.locator('[data-row]').first.click()
            assert 'max DD' in p.locator('#detail').inner_text()
    assert not errors,errors
    browser.close()
with zipfile.ZipFile(home/'Jarvis_Report.zip','w',zipfile.ZIP_DEFLATED) as z:
 for p in [out,home/'overview.png',*home.glob('*.csv'),home/'METHOD.md']:
    z.write(p,p.name)
print('Verified all groups, chart endpoints, drawdown bounds and browser interactions.')
