# Jarvis | Elefin MT5 signal backtest

15 November through 12 December 2026 IST, inclusive. The period is the last 28 complete local days before the run. The report is offline and can be opened directly. Use the individual strategy and symbol tabs, select a row to chart its daily net P/L, or open All 144 pairs to filter the full matrix.

## Data and scope

- 375,743 M1 candles within the interval. Six native MT5 timeframes from 1m through Daily, with pre-period warm-up. Current/forming bars excluded. The terminal feed showed UTC+2. The test holds that broker offset constant. London and New York anchors follow zoneinfo. Coverage lists first and last IST stamps, active bars, median spread in broker points and twin availability.
- All 12 configured model families tested independently on all 12 Market Watch symbols, including Sniper for study. Distinct setups may overlap. This produces unconstrained signal P/L, not a replication of the DEMO account. No broker margin, discretionary entry, manual stop adjustments, daily portfolio limits or execution-layer rejection rules. The original fixed-lot size of 0.01 varies substantially in dollar risk by contract.
- SMC uses the live pattern functions at the first confirmation close with rolling history up to 500 closed bars per timeframe. Five-Star, BOS Volume and Sniper require alignment. Flip + Sweep uses the completed review proxy. Delayed confirmations from later quotes are not simulated. Instrument and spread vetoes from the outer SMC dashboard are excluded. Structural expiry, distance and setup requirements remain in the detectors.
- Institutional models use the same reversal functions, chronological event tracking, rolling higher timeframe context, spent-zone claims, live-card and executable checks. Pivots and gap state are available only after confirmation. Sweeps are evaluated from their original bar and tracked through their entry windows. This is an accelerated replay and does not reconstruct every scanner refresh. Aligned twins are required for Wyckoff. A missing twin gives no eligible Wyckoff trades.
- All 133 emitted SMC and institutional signals were individually rechecked against native engine snapshots for the same signal timestamp, direction, SL and TP. This verifies emitted levels, not completeness or brokerage execution.
- London ORB, Session VWAP and Donchian use playbook.models.analyze on chronological M5 bars including warm-up. The VWAP early window was enabled, ORB retest and manual news lock disabled. History includes no manually supplied news calendar. Both Donchian timeframes are included. The scanner simulation controls repeat eligibility. Executable outcomes are repriced independently at M1 resolution.

## Accounting

Each entry uses the next M1 open, long at ask and short at bid. The bar spread constructs ask from bid. Entries missing the next M1 open or already outside protection/target levels are excluded and listed in excluded.csv. Short exits use ask, long exits bid. Initial stops and fixed targets follow model prices. A bar touching both is scored stop first. Gaps beyond stops use the worse opening quote. Donchian moves to actual entry after reaching the model's first objective, then uses the completed timeframe midpoint rule. No partial fill is possible at minimum lot. Exit times identify the end of the detection minute, not a tick timestamp.

Profit in quote currency equals signed price movement times 0.01 times broker contract size. Non-USD profits on USD-base pairs are divided by the contemporaneous exit or mark price. Spread included. Commissions, financing, slippage beyond stop gaps, tick sequence, rejected orders and network latency are not modelled. A further $0.01 per simulated trade would turn the combined result negative.

Counts include 5 positions valued at their last available closing mark, labelled End mark. The other 1,436 positions realized +$13.18 with 427 wins. Positive marks count as wins, negative marks as losses and flat exits remain in the denominator. Figures use unrounded values before display. Weekly P/L includes floating changes. The four consecutive week ends are 21 Nov, 28 Nov, 5 Dec and 12 Dec IST.

Maximum drawdown is the largest peak-to-subsequent-trough loss in each group's summed equity, sampled at minute closes, starting at zero and carrying forward last marks during gaps. Intraminute extremes may be larger. The chart shows daily snapshots. No capital base was assumed, so drawdown is reported in USD. A zero-trade row cannot establish a win rate. Neither a short sample nor the best of 144 comparisons establishes future performance.

## Files

- strategies.csv and symbols.csv contain the two main breakdowns.
- matrix.csv contains all 144 intersections. The week_net column lists four USD changes.
- trades.csv contains every included outcome. R uses the entry-to-initial-stop exposure.
- excluded.csv and coverage.csv show exclusions and data availability.
- The local research_dec folder also holds the MT5 snapshots and Python scripts. The replays and report generation work offline after capture. Do not rerun capture.py to reproduce the archived sample, since it reads a rolling window.

