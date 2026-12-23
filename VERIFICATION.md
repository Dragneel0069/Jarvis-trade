# Verification and acceptance record

## Offline evidence

All broker mutation tests use fake terminals. No demo or real order, SL change or close was sent. Tests import original modules with isolated Python and bytecode writing disabled. Tests write temporary state outside the source. The locked C:\AA_Trading\Aurora_3.1_MultiMarket\shadow_research\monitor.lock was never forced open. The exclusive byte lock in aurora_demo_execution.py lines 69–97 and aurora_shadow.py lines 549–553 indicates process coordination. Its contents are unknown. No evidence suggests code, account configuration or open-trade state in this file. The legacy executor was left alone.

| Run | Observed result | Boundary |
|---|---|---|
| python -B -m pytest -q | 104 passed | Mock account switching, startup, safety, supervised and automatic execution, management, restart, missing margin, daily halt, diagnostics, simulated alert delivery, API, parity and headless Chrome |
| python -B -m unittest discover in core | 455 passed | Ported Aurora offline regressions |
| Node controllers via verify.py | 11 suites passed | DOM/controller harness. Guide atlas expectation follows eight models. UI harness supplies a missing DOM event stub. |
| Chrome Playwright | Passed as part of pytest | Desktop and narrow layouts, fourteen rows, empty real configuration, vault save, event list, stop control and manual journal IndexedDB readiness |
| replay.py --window 4 | Completed | Fixture, no closed trade. No performance inference. |
| compare_history.py --window 2 | 28 matching synchronized snapshots | Fourteen fixture symbols. No comparable executed tickets in this sample. |
| Ruff F checks | Passed | New Python modules and tests |
| Windows install.ps1 -NoStart | Dependencies installed, dry-run configuration checked, startup shortcut exists | Sign-in launch, reboot and recovery on a VPS remain unverified. |

The original-vs-target oracle in tests/test_parity.py compares all card fields for 14 symbols with six native timeframes at four history prefixes, plus ownership. It checks 56 constructed long/short tickets for five-star and volume using the same fake broker terms on each symbol, including shadow sizing, strategy entry, lot, SL, TP and request. Twelve additional directional 1H/4H institutional cases check executable strategy cards. No mismatch was observed in these cases. This cannot establish historical broker parity, performance or the likelihood of a fill.

For saved broker history use .venv\Scripts\python.exe compare_history.py --file history.json --window 500 --require-lots. Use the replay format from README.md. Provide each symbol's contract object containing meta (the broker properties used in core/aurora_demo_execution.contract), usd_per_price_unit_per_lot, margin_per_lot and free_margin. The offline contract approximation is linear in price and volume. Historical exchange-rate changes, variable leverage and execution latency require a richer broker model. Without contract data only strategy snapshots are compared. A mismatch fails the run. With --require-lots the run also fails for any symbol with no comparable demo ticket. Do not treat zero matching opportunities as lot coverage.

## Decision record

The detailed evidence and line references for D1–D12 are in AUDIT.md. Preserve these interpretations when updating the engine.

| Issue | Recommendation applied |
|---|---|
| D1 older model counts | Keep eight scanner strategies, ten planner presets and five automatic families. |
| D2 advisory exits vs automatic management | Keep fixed broker levels by default. Require separate opt-ins for tighter stops and hard exits. No automated TP1 partial. |
| D3 shadow and execution sizing conflict | Keep the maximum affordable step for shadow. DEMO and REAL use minimum lot. See the worked example in README.md. |
| D4 inversion candidate labels | Preserve the actual OB, FVG and breaker classification branches. Narrowing them requires a separate decision. |
| D5 reversal gate | Preserve the 3-of-4 score and mandatory qualifying location. Do not add a session veto. |
| D6 REVIEW, supervised and automatic eligibility | Preserve exact eligible reasons, alignment, manual-only confirmation and early offer validation. |
| D7 account policy | Verify configured login, server, mode and terminal on broker writes. Keep separate magic numbers and mandatory REAL limits. |
| D8 journal replacement | Keep existing fields on edits and export before a confirmed replacement restore. |
| D9 missing vault reference | Keep the supplied planner and journal. Implement independent local notes, reviews and summaries. |
| D10 overnight loss counting | Keep first observed verified close date for the three-loss halt. Apply the separate REAL percentage limit to same-day entry margins. |
| D11 planner checks vs automation | Keep manual news and session confirmations in the planner. No new automatic calendar filter. |
| D12 session discrepancy | Keep the six-hour, 72-bar M5 Asian range. |

## Outstanding acceptance

- Start.bat subsequently launched the supervisor successfully. The local dashboard and health endpoint confirmed the connected Elefin-Demo terminal. Sign-in startup is registered. Reboot remains untested.
- Historical lot coverage, netting or hedging differences, market closures, broker-specific lot steps, margin deltas, commission recording, protective order acknowledgements and overnight behavior need verification. No real order or live alert delivery was tested in this run.
- Telegram requires local bot pairing. Failed delivery is indicated in Controls. The notification queue is in memory. Test the recipient, network outages and restart behavior before relying on it.
- Validate reboot, logon timing, crash recovery, failover and backup restore with an isolated demo terminal before real deployment. Test browser screenshot import/export with disposable data. A dedicated account and single host are required for reliable attribution. Never assume an accepted request means a fill.
- DEMO is configured on this PC. Elefin-Trade was subsequently connected for monitoring and its identity verified. REAL execution remains disabled.

## Connected demo checks on 13 December 2026

The terminal reported Algo Trading and external Python trading allowed. MT5 order_check returned zero for twelve synthetic minimum-lot BUY requests with SL and TP. No order was submitted. Open and pending counts remained zero. Separate freshness checks passed for BTCUSD, ETHUSD and SOLUSD. Nine markets were waiting for changed quotes.

capture_history.py saved six native timeframes for all twelve visible symbols. The strict comparison with --window 20 --require-lots matched 240 broker-history snapshots. Lot coverage failed because no eligible tickets occurred. The offline contract model uses current contract terms, candle spread and hypothetical free margin of $100.

tests/test_modes.py exercises the REAL switch in Chrome on a mock account, OFF revocation, disconnect recovery and refusal when account details, permission or limits are missing. No live-money execution was tested.


## Jarvis integration

The latest suite includes 34 additional strategy tests and a browser test for integrated charts, planning, saving to Vault, journal access, seven strategy cards and the stress check. Mock account tests cover switching from disabled permission, disarming on switch-off and disconnect. The mutex regression uses a unique Windows test name to avoid competing with the installed worker. The production lock stays global.

The real MT5 connection was read only. Jarvis displayed monitoring mode, a usable OFF toggle, and a disabled order start button while MT5 Algo Trading was off. Chrome loaded AUDUSD history with 7,200 closed M5 bars and rendered the four checks. Telegram pairing requires user interaction with BotFather and private chat confirmation.


## Background signal verification

The 104-test run includes all seven analysis models, original threshold transitions, disabled automatic permissions, independent scan and notification switches, duplicate suppression across worker restarts, stale-feed recovery, model parity with observation enabled, two-symbol browser-free background analysis and a Chrome preference test. All eleven Node controller suites also passed. The paired Telegram API returned a successful private-chat message ID for a labelled delivery test. A natural 100% setup was not required or forced. No broker orders were submitted for this verification.
