"""Generate an offline report from score_4h output."""
from pathlib import Path
import csv,html
out=Path(__file__).parent/"comparison_4h"
def read(k):
    with (out/(k+'.csv')).open(encoding='utf-8-sig') as f:return list(csv.DictReader(f))
def table(headers,rows):
    def cell(x,tag="td"):
        return "<"+tag+">"+html.escape(str(x))+"</"+tag+">"
    return '<div class="scroll"><table><thead><tr>'+''.join(cell(x,"th") for x in headers)+'</tr></thead><tbody>'+''.join('<tr>'+''.join(cell(x) for x in r)+'</tr>' for r in rows)+'</tbody></table></div>'
def usd(n):return f"{float(n):+.2f}" if float(n) else "0.00"
def stats(rows):
    return table(['Model','Scenario','Trades','W / L / Flat','Wins %','Net $','Max DD $','Total R','PF'],
        ([r["variant"],r["sequence"],r["trades"]," / ".join(r[k] for k in ("wins","losses","flat")),r["win_pct"],usd(r["net_USD"]),r["max_DD_USD"],r["total_R"],r["PF"]] for r in rows))
def both(rows):return [r for r in rows if r["variant"] in ("Old","New")]
def main(rows):return [r for r in rows if r["sequence"]=="adverse"]
results=read('results')
symbols=main(both(read('symbols')))
trades=sorted(main(both(read('trades'))),key=lambda x:x['entry_IST'])
doc="""<!doctype html><html lang="en"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>Jarvis · 4H / 15m comparison</title><style>
*{box-sizing:border-box}body{background:#101b26;color:#eef5f7;font:15px/1.6 system-ui;margin:0 auto;max-width:1190px;padding:4vw 20px}
h1{font-size:clamp(30px,4vw,48px);letter-spacing:-.035em;margin:10px 0}h2{margin:30px 0 8px;font-size:20px}
p,li{max-width:90ch;color:#bfd0dc}b,strong{color:#79e4c1}section{border:1px solid #344556;padding:16px;border-radius:12px;background:#192938;margin:16px 0}
.scroll{overflow:auto}table{width:100%;border-collapse:collapse;white-space:nowrap;font-variant-numeric:tabular-nums;font-size:14px}
th,td{text-align:right;padding:9px 11px;border-bottom:1px solid #344556}th{color:#93bdde;font-size:12px;text-transform:uppercase}
th:first-child,td:first-child{text-align:left}tbody tr:hover{background:#23394c}summary{cursor:pointer;font-weight:600;color:#9fd6ff}details{margin-top:20px}a{color:#90d5fb}
@media print{body,section,th,td,b,p,summary,li{background:white;color:black}table{font-size:10px}.scroll{overflow:visible}th,td{padding:4px}}
</style><body><b>TRADING JARVIS &nbsp; / &nbsp; OFFLINE RESEARCH</b><h1>4H / 15m · Entry comparison</h1>
<p>15 Nov – 12 Dec 2026 IST · 12 Elefin markets · 0.01 lot · 4R initial target · step trailing</p>
<section><b>One BTCUSD continuation contributed $12.15 of the new model’s $14.90.</b>
<p>More trades came with a larger minute-close drawdown and lower total R. Without BTCUSD the new version earned $2.75 versus $3.66 on the existing version. This small sample does not justify a live replacement.</p></section>
<h2>Primary comparison</h2>"""
doc+=stats(main(both(results)))
doc+="""<p>Adverse means the less favorable extreme of each minute occurs first. Break-even exits count in total trades. Drawdown uses the combined marked equity at minute closes.</p>
<h2>Markets · primary scenario</h2>"""
doc+=table(["Symbol","Old trades","Old wins %","Old net $","Old DD $","New trades","New wins %","New net $","New DD $"],
    ([s]+[v for r in symbols if r['symbol']==s for v in (r['trades'],r['win_pct'] or '—',usd(r['net_USD']),r['max_DD_USD'])] for s in dict.fromkeys(r["symbol"] for r in symbols)))
doc+="<h2>How the changes accumulated</h2>"+stats(main(results))
doc+="""<p>Zones+shift tracks up to two distinct aligned 4H BOS origins in the current trend and the latest aligned 15m shift after a touch. Swing adds the most recent known, unswept pivot and permits reclaim on the breach candle or next two closes. New adds the first fresh aligned BOS and a separate first return to its new origin when the original entry has not triggered. All use one receipt per 4H setup and one fill per directional confirmation per symbol.</p>
<h2>Timing sensitivity</h2>"""+stats(both(results))
doc+="""<p>Favorable reverses the order of intraminute extremes. Delayed observes the peak but only updates stops and targets at a minute close when valid. These are alternative paths, not confidence bounds.</p>
<details><summary>Results excluding BTCUSD</summary>"""+stats(both(read("without_BTC")))+"</details>"
doc+="<h2>Trade ledger · primary scenario</h2>"+table(["Model","Market","Path","Entry IST","Side","Initial SL","Initial TP","SL updates","TP raises","Exit","R","USD"],([r[k] for k in ('variant','symbol','setup','entry_IST','side','original_SL','initial_TP','SL_updates','TP_extensions','reason')]+[round(float(r['R']),3),usd(r['USD'])] for r in trades))
doc+="""<h2>Method and limits</h2><ul>
<li>Same closed 500-bar windows on each timeframe. The original detector reproduced all eight archived signals and levels. Two SOLUSD signals failed the spread test. The new signal list includes overlapping zones. Duplicate confirmations and used setup keys are excluded.</li>
<li>Bid OHLC and bar spread proxy for ask. Entry uses the first eligible M1 open from confirmation through 300 seconds. Spread cannot exceed half the original stop distance. The structural stop and original target must still be valid. The target resets to 4R from the simulated fill.</li>
<li>Jarvis safety.donchian_levels moves SL to entry at 1R and +1R at 2R. From 2.25R it steps by 0.25R with a 0.5R gap. TP extends from 3.5R. Existing protection is checked before each price observation updates the trail. Stop gaps use the opening price.</li>
<li>Single-strategy simulation. No tick history, commission, swaps, network delay, broker freeze rules, margin validation or other strategies. No live orders. Historical results include modeled spread only.</li></ul>
<p>Rebuild in research_dec using the project Python environment. Run compare_4h.py, score_4h.py and report_4h.py in order.</p></body></html>"""
(out/"Comparison.html").write_text(doc,encoding="utf8")
