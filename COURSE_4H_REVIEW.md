# 4H / 15m three-step framework review

15 December 2026 · Elefin DEMO · No changes to trading rules

## What happened live

The DEMO journal had 1,189 signal events tagged course4h from 13 December 03:47:51 through 15 December 09:56:11 IST. No tagged READY, REVIEW, automatic rejection or fill appeared. The signal events are repeated observations, not unique setups. BTCUSD and USDCHF reached four of five checks in the retained snapshots. They were waiting for a retest. Evidence for an early manual entry had already aged out in those snapshots. The 35 manual blocks all concerned an ineligible early USDCHF candidate on 13 December. They do not document 35 rejected automatic trades. Logging gaps cannot rule out unobserved price action.

In the 12-market snapshot, eight markets awaited a zone return, GBPUSD and XAUUSD lacked a confirmed 4H break, SOLUSD needed the 15m shift, and BTCUSD needed the final retest. Scanning and DEMO auto were enabled. The mock test tests/test_demo_auto.py::test_demo_setup[course4h] passed a synthetic complete card through submission with a protective SL and a 4R TP. This does not test an actual broker fill.

## Transcript versus implementation

The local source is Trading_strategy_Brad_Goh_Transcript.txt, Chapter 17, lines 3116–3342. Open Scanner & Charts → Strategies → 4H / 15m framework for linked examples.

| Lesson | Jarvis implementation and effect |
|---|---|
| [4H narrative](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=24786s) and [possible zones](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=25118s) | core/engine.py lines 43–84 and 213–222 select one origin candle from the current confirmed break of structure. A change of character clears the previous break. The course considers more than one zone. |
| [15m shift](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=25399s) and [liquidity](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=25424s) | Lines 27–32 and 223–230 require a later aligned close through a protected swing. The first subsequent sweep must pierce and reclaim the prior five-bar extreme within a single candle. The transcript discusses swing liquidity and reversal without specifying this five-bar rule. |
| [Entry](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=26347s) | Lines 230–234 require a separate return candle after the sweep. The example allows a limit at the zone edge. Jarvis waits for closed-bar evidence then checks the executable price. The raw model uses 3R with a padded stop beyond the zone and sweep. DEMO uses 4R on eligible orders. |
| [Second opportunity](https://www.youtube.com/watch?v=1F7rFzRSsqY&t=26494s) | The lesson illustrates a continuation after a fresh break. The detector selects the first aligned shift and first qualifying sequence for the same 4H event. It does not independently track the follow-up break and new zone. |

The scanner freshness window in engine.three is 900 seconds. The bound DEMO order path checks 300 seconds in demo_signals.build_ticket and core/demo_policy.py. A late card can look fresh after order eligibility has expired. There is no evidence this blocked these live setups. Trailing applies to open trades and did not cause the missing pattern completions.

## Offline replay

I ran engine.three on the saved MT5 bars in research_dec, using the original 500-bar rolling windows, completed candles, all 12 symbols and 15 November–12 December 2026 IST. Grouping by symbol, 4H break timestamp and direction, the counts are cumulative.

| Highest check reached or passed | Distinct 4H breaks |
|---|---:|
| Mapped break | 58 |
| 4H zone touched | 34 |
| Aligned 15m shift | 21 |
| Sweep | 19 |
| Retest recorded | 11 |
| Fresh READY at confirmation close | 8 |

The saved research_dec/strategies.csv records 3 wins and 5 losses, 37.5% wins, +$1.35 net and $2.82 maximum drawdown. The saved simulation used model targets and fixed 0.01 lots. Its P/L was not rerun with today's trailing or 4R policy. Eight trades are too few to infer a reliable edge.

A second check isolated the 2,385 bar observations that lacked 15m coverage. Of these, 1,783 already exceeded the seven-day rule. Rechecking the remaining 602 with up to 672 closed 15m bars produced 419 waiting for the zone, 172 waiting for a retest and 11 expired. Zero additional fresh entries. This was a coverage test only.

## Suggested experiments

1. Compare one zone against two independently identified fresh 4H zones. Preserve the existing invalidation and duplicate controls.
2. Test the continuation separately after a missed entry, requiring a fresh 15m break, a new zone and its first return. Keep the original strategy as the baseline.
3. Compare the five-bar sweep with confirmed swing liquidity and a multi-candle reclaim. Measure separately to identify which change helps.
4. Show the remaining order window separately from pattern age. Keep broker checks and current expiry unchanged.

Use a longer holdout period and the current spread, 4R and trailing rules before considering any live change.
