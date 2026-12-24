# Multi-asset paper lab

Open **Strategy Lab → Multi-asset paper lab** and choose any symbol in the verified MT5 scanner. The screen refreshes every five seconds. A live badge describes the quote source only. The bundled candidate failed validation and runs in observation mode. Paper positions require an eligible local model. This module cannot submit broker orders. Jarvis's existing REAL manual and DEMO controls remain separate.

## How a decision is made

1. Read the scanner's M5 cache and bid/ask after account verification. Correct broker wall time using the scanner clock estimate. Reject crossed quotes, stale ticks, invalid OHLC, gaps and forming bars. A disconnected or stale feed suspends decisions. There is no fallback instrument or synthetic fill.
2. Classify up to 12 closes as trend when net displacement exceeds 55% of total travel. A last move over three times the prior mean absolute move takes precedence as a shock. Other observations are range.
3. Evaluate each recipe on closed M5 bars in four daily windows starting at 03:15, 09:15, 15:15 and 21:15 IST. The historical training replay retains the 09:15 window. The live entry window is 45 seconds. Missed signals expire. All recipes require two agreeing votes except 721, which requires three.
4. A local logistic model scores positive net return to the scheduled exit using side, spread, session progress, signed momentum, trend and recipe identity. The 52% threshold is experimental. Scores are uncalibrated. The model cannot set size or override risk.
5. Reject opposing qualifying signals. Keep the highest score first, excluding additional recipes with absolute training P&L correlation of 0.8 or more or unknown correlation. Multiple retained votes share one simulated price unit. Correlations are historical estimates from the original training archive. They do not measure correlations across live instruments.
6. Permit one position per session. Veto new entries on shock, spread over 0.50 quote units, emergency stop, cumulative P&L at or below −100 quote units, or trailing five trades at or below −60 quote units. Pause on a losing last ten trades that underperform the previous ten. These halts persist with the ledger. A model change does not reset losses.
7. Charge bid/ask and 0.10 quote units of adverse slippage per side. Exit on the first observed quote at or below −25 quote units net, emergency stop or window close. Missed exits wait for the next validated observation, even the following session. A stop can fill beyond its threshold. Replay observes five-minute quotes. MT5 observes polls, may use bid candles instead of the archive's midpoint and can differ materially. No margin, financing or commission model.
8. Save paper transitions under data/gold_paper by account and instrument. Fixed price-unit assumptions have no cross-market calibration. The original account-only files are left untouched. Track closed net, drift, model version and recent exits. The offline trainer never changes the live scanner strategies.

## Evidence

Training rank uses the original Strata gold study through 18 September 2026. The ten recipes were fixed by training profit. These are the individual first-signal results on the 65 later sessions through 18 December. Each exits at the scheduled time without a portfolio stop. The filtered column only applies the model score. These overlapping results cannot be summed as a portfolio.

| Rank | ID | Recipe | Net USD | Filtered USD |
|---:|---:|---|---:|---:|
| 1 | 1953 | Donchian breakout + Regression trend + NR7 breakout | 14.023 | 30.494 |
| 2 | 2034 | Donchian breakout + Keltner breakout + NR7 breakout | 62.312 | 50.217 |
| 3 | 1443 | Opening range breakout + MACD crossover + NR7 breakout | -75.109 | -75.109 |
| 4 | 1944 | Donchian breakout + Regression trend + CUSUM momentum | 30.618 | -63.956 |
| 5 | 721 | EMA crossover + Regression trend + Kaufman efficiency | 28.596 | -146.703 |
| 6 | 1956 | Donchian breakout + Regression trend + Volatility squeeze | 28.240 | -154.609 |
| 7 | 1812 | Donchian breakout + MACD crossover + Sweep reversal | 166.247 | -11.095 |
| 8 | 3363 | CUSUM momentum + Keltner breakout + Sweep reversal | 74.854 | -43.402 |
| 9 | 1959 | Donchian breakout + Regression trend + ADX pullback | 36.696 | 8.806 |
| 10 | 1968 | Donchian breakout + Regression trend + Structure retest | 23.031 | -147.568 |

The model fitted 1,899 observations over 193 sessions. Filtered and unfiltered portfolio replay both stopped after six trades with two wins, −$74.259 net and −$79.059 under $0.50 slippage per side on the same fills. The last five trades triggered the loss limit. The archive had already been reviewed, so further tuning requires fresh forward data.

## Reproduce and retrain

Python 3.12 can process CSV using the standard library. Strata ZIP support additionally requires pandas and pyarrow. In a research environment with those packages, run from the Jarvis root.

```shell
python gold_train.py ../strata-trading/web/intraday/xau-study.zip
python gold_train.py fresh.csv --split 2027-01-01
```

CSV columns are timestamp,open,high,low,close,bid,ask. Use chronological, timezone-aware ISO timestamps at five-minute openings from 09:15 through 15:15 IST inclusive. Bid and ask are quotes at the opening boundary. Include 73 rows per session and supply a clean continuous archive of trading sessions. Missing whole days are not detected. The split is the first date eligible for testing. Use at least 100 earlier sessions and 30 later sessions. Avoid reusing test periods.

The command prints a candidate without installing it. Review the validation results. Eligibility requires at least 20 trades, positive stressed net, higher net than the unfiltered portfolio and no drift flag. To approve an eligible candidate for paper use, rerun the same command with `--approve VERSION` using its printed version. An existing model requires a newer test end date. Restart Jarvis to load data/gold_model.json. The version is a reproducibility checksum, so keep model files under trusted local control. No broker privileges are granted.

## Network and verification

[research-network.json](research-network.json) restricts the server-side Strategy Lab public JSON client and redirect destinations to HTTPS on the seven named hosts. The host cloud firewall is managed separately. Retain the existing five market domains and add yogeshmalhotra.com and www.yogeshmalhotra.com under restricted access in Cloud Environment settings. Save, publish and apply the environment to the running computer. The research domains are optional and the gold engine reads only MT5. No external AI receives account data.

The Strata reference matched all 188,340 votes and 2,580 first-entry outcomes. The Windows MT5 feed still needs a connected terminal check. On a DRY_RUN account confirm the observed XAU/USD quote, broker time offset and closed candles. Disconnect to check that decisions suspend. Never enable REAL for verification.
