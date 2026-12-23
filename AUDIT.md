# Trading_jarvis | Phase 1 source audit

> Phase 1 was approved. This document records the source and initial proposal. The later two-mode execution approval, broker minimum lot, two distinct REAL symbols, 2.5% individual and aggregate margin rules and advisory management defaults supersede earlier options. See [README.md](README.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

**Decision point.** The requested stop before Phase 2 applies. The baseline is the contents of `C:\AA_Trading\Aurora_3.1_MultiMarket` at read time. The folder name predates scanner 3.2.0 and unified executor 4.4.0. See `aurora.py:24`, `early_desk.py:15` and the later reversal manifest. No source imports, launcher calls, terminal calls, orders, test runs or data migration were necessary for this review.

## Architecture and data flow

1. The Windows launchers start independent programs. The Python scanner owns terminal discovery, cached history and the HTTP snapshot. The browser is a client. The shadow process, technical check, supervised order paths and unattended executor each have their own lifecycle.
2. Market Watch, custom names or one focus symbol → account-bound runtime → quotes + six native bar caches → structure and context → five baseline candidates + three optional reversal cards → live eligibility and transition alerts → snapshot. A source change resets market state. Per-symbol stale data is a different condition from an account change.
3. The single HTML application reads the local snapshot and can change scanner settings or submit a short-lived manual request. A chart, high completion percentage, READY card, approved planner checklist and accepted broker ticket are different events. Browser data lives under the browser origin and profile. The filesystem contains no export of the user's actual IndexedDB stores identified as such.
4. Read-only checks and shadow consumers read the scanner and compare the terminal identity independently. Shadow records simulated positions, costs, decisions and uncertain outcomes. The execution processes also read the snapshot, reprice, validate the contract and recheck permissions. Only the shared submit function calls the broker sender. Broker history, orders, deals and positions determine reconciliation.
5. The unattended loop gives a valid click priority over automatic candidates, persists an attempt before sending and monitors existing exposure first. The institutional management module only writes proposals and warnings to receipts. The dashboard journal is a separate, manually maintained record. A complete automatic event journal is new scope.

## Numbered feature inventory

The F identifiers below are the migration units. The following indexes expand them to individual Python functions, browser controls, launch commands and test cases. A range applies to the file named in the same row. References are one-based. The inventory describes observed implementation, without claiming runtime verification.

|ID|Capability and boundary|Source and entry point|
|---|---|---|
|F001|Scanner initialization, command line, loopback HTTP, browser launch|aurora.py:901–end · create_server, worker, main|
|F002|Configuration validation, mode fields, atomic updates|aurora.py:38–132 · normalize_settings, config, validate_patch, atomic_config|
|F003|History packing, native timeframe selection and retryable read errors|aurora.py:133–173 · pack_rates, fetch_candles, mt5_error|
|F004|Per-frame update scheduling, bar revision and reconciliation|aurora.py:214–282 · CandleCache.due, update|
|F005|Account and terminal verification, source changes, reset, shutdown|aurora.py:283–415 · Scanner._read_connection, _reset_market_source, _accept_connection, _invalidate_connection, close|
|F006|Catalog refresh, focus, custom and Market Watch universes, runtime allocation|aurora.py:416–469 · Scanner._sync, _active, _new_runtime, _request|
|F007|Quotes, observed age, spread and delayed-feed status|aurora.py:470–609 · Scanner._quote, _result|
|F008|Polling, task priorities, request budget, cache reuse, status counters|aurora.py:610–749 · Scanner.poll, priority|
|F009|Snapshot publishing, stale worker masking, selected-symbol details|aurora.py:750–800 · publish_state, raw_snapshot, build_response, snapshot|
|F010|Local page, state, settings, sync, early execute, host/origin/token checks|aurora.py:802–900 · AuroraServer.read_controls, Handler.do_GET, do_POST|
|F011|Model transitions, recovery suppression, attention and optional sound|aurora.py:174–213,513–609,905–950 · send_alerts, send_context_alerts, Scanner._result, worker|
|F012|Symbol metadata, prefixes/suffixes, FX/crypto/equity heuristics, manual overrides|markets.py:18–165 · _name_pair, classify_symbol|
|F013|Reference sessions, local clocks, DST and IST fallback|markets.py:168–end · _local, _window, session_context|
|F014|Range, signed body, ATR, strict close and sweep|engine.py:16–31 · atr, crosses, sweep|
|F015|Pivots, protected levels, structural events, impulse origins and dealing range|engine.py:33–84 · pivot_at, zone_origin, structure|
|F016|Remaining gaps, edge and overlap helpers|engine.py:86–102 · fvgs, touch, invalid, edge, outer, beyond|
|F017|Signal stage, reference levels, price and age checks, provisional evidence|engine.py:104–159 · candidate, levels, fresh_market, early_evidence|
|F018|Personal five-star|engine.py:160–184 · five|
|F019|Simplified 15m|engine.py:185–209 · simple|
|F020|4H / 15m three-step|engine.py:210–232 · three|
|F021|Flip + Sweep review proxy|engine.py:233–266 · flip|
|F022|Volume continuation|engine.py:267–282 · volume|
|F023|Frame reuse, tick activity, spread and trade-mode downgrades|engine.py:283–334 · prepare_context, analyze|
|F024|Context volatility, zone registry, origin and lifecycle|market_context.py:18–123 · quote_valid, volatility, build_zone_registry|
|F025|Structure and candidate warnings, location, priority, transition messages|market_context.py:124–end · structural_warnings, locate_zone, candidate_warnings, build_market_context, context_transitions|
|F026|Model-specific direction gates and legacy REVIEW interpretation|strategy_alignment.py:8–77 · model_alignment, alignment, evaluation_stage|
|F027|Reversal settings, strict pivots, oriented candles, gaps and displacement OBs|institutional_engine.py:13–107 · settings, orient, atrs, pivots, zones|
|F028|Broker offset, fixed sessions and completed prior broker day|institutional_engine.py:108–149 · offset_seconds, session_at, session_pools, previous_day|
|F029|External and internal liquidity, prior wick consumption, pool ordering|institutional_engine.py:150–204 · external_swing_pools, PoolHistory.taken, available_pools, pools, pool_priority|
|F030|Single and multi-bar reclaim, evidence and provenance validation|institutional_engine.py:205–255 · sweep_sequence, sweep_at, sweep_evidence, valid_sweep_evidence|
|F031|HTF touches, invalidation, context and watch levels|institutional_engine.py:256–336 · touched_location, context_zone, valid_context_zone, major_liquidity, watch_locations|
|F032|Gate score, atomic ownership and exact execution evidence|institutional_engine.py:337–348,387–419 · gate, claim, executable|
|F033|SMT mapping, inverse handling, synchronized confirmation|institutional_engine.py:349–386 · resolve_twin, smt|
|F034|Reversal plan, expiry and cancellation|institutional_strategies.py:15–80 · base, public_zone, plan, expire, cancel|
|F035|Market Maker Buy/Sell and consolidation|institutional_strategies.py:81–151 · oc_before, mm|
|F036|Internal and external targets and projections|institutional_strategies.py:152–193 · external_targets, target_public, wyckoff_target|
|F037|Sweep + inversion / breaker|institutional_strategies.py:194–248 · breaker_candidates, inversion|
|F038|Wyckoff Spring / UTAD, reclaim or LPS and SMT|institutional_strategies.py:249–350 · range_before, wyckoff|
|F039|Historical reconstruction, claim ordering, best card, live repricing|institutional_strategies.py:351–427 · scan, rank, live_card|
|F040|Persistent symbol ledger, cached twin data, time budget and plan stability|institutional_adapter.py:15–end · InstitutionalAdapter.begin_cycle, ledger, models|
|F041|Verified-fill advisory TP1, breakeven, trailing and hard exits|institutional_management.py:7–47 · advance, event, hard|
|F042|Terminal diagnosis and report|diagnose_mt5.py:14–end · collect_report, main|
|F043|Readiness probe, scanner identity and symbol contract checks|aurora_execution_check.py:23–end · read_scanner, same_demo, probe_symbol, collect|
|F044|Independent shadow transport, redirect and account guards|aurora_shadow_feed.py:23–92 · read_scanner, scanner_identity, terminal_identity, same_demo|
|F045|Standard and pipeline test profiles, budgets and mutual exclusion|aurora_shadow.py:14–113 · cfg_load, select_profile, policy, profile_info, assert_other_profile_idle, budget|
|F046|Snapshot, candidate order, synchronized executable quote and evidence|aurora_shadow.py:114–190 · fresh_state, fresh_row, signal_id, context_details, candidate_rows, quote_now|
|F047|Adaptive cost gate, contract rounding, cash and margin sizing|aurora_shadow.py:191–277 · ticket, calc|
|F048|Counterfactual research observations and summaries|aurora_shadow.py:280–343 · research_finish, research_update, research_record, research_summary|
|F049|Ledger compatibility, daily losses, setup history, virtual fills and halts|aurora_shadow.py:344–506 · new_ledger, load_ledger, daily_losses, observe_setups, poll|
|F050|Shadow diagnostics, HTML and status reports|aurora_shadow.py:507–end · market_diagnostics, render, main|
|F051|Technical demo configuration, exclusive lock, latch, feed and terminal guard|aurora_demo_execution.py:29–142 · config, atomic, latch, exclusive_shadow_lock, shadow_idle, source, guard|
|F052|Technical test only, synthetic prices and order check|aurora_demo_execution.py:143–242 · live_quote, contract, levels, measure, prepare|
|F053|Single-send boundary, matching, reconciliation, report and supervised confirmation|aurora_demo_execution.py:243–end · submit_once, matched, deal_data, reconcile, output_report, run|
|F054|Strategy profile, signal and setup IDs, institutional markers|aurora_strategy_execution.py:24–68 · profile, candidate_key, setup_key, institutional_markers, remember_setup, candidates|
|F055|Strategy ticket and contract revalidation|aurora_strategy_execution.py:69–118 · prepare|
|F056|Previous receipts, protection history and supervised strategy session|aurora_strategy_execution.py:121–end · protection_history, reconcile, receipts, settle_previous, report, run|
|F057|One-click candidate matching, public offers, queue, consumption and cancellation|early_desk.py:14–end · manual_candidate, match_candidate, desk_state, public, queue, Desk.publish, take, cancel_queued|
|F058|Early provisional evidence, current prices, stop and click rechecks|aurora_early_execution.py:12–end · rows, prepare|
|F059|Unattended permissions, exposure, daily losses and reporting|aurora_auto_demo.py:35–140 · permissions, counts, verify_exposure, losses_today, report, safe_snapshot, update_receipt|
|F060|Automatic alignment, manual exception, session loop, attempt latch and monitoring|aurora_auto_demo.py:141–end · prepare_confirmed, prior_technical_test, run, prepare_current, verify, main|
|F061|Six workspaces, navigation, theme, clocks and storage status|SMT_Trading_Journal.html:175–275,276–517 · tab, loadTheme, clockTick|
|F062|Ten planner presets including manual retest and range, editable plan|SMT_Trading_Journal.html:280–291,366–417 · modelDefs, plannerGuide, modelRequirements, validPlan|
|F063|Bias matrix, holding, acknowledgements, grade, RR, risk, news and session checks|SMT_Trading_Journal.html:316–416 · biasGuide, gradeFor, rrRule, marketSafety, gateUpdate|
|F064|Planner transfer, optional trade fields, strategy tags, edit and deletion|SMT_Trading_Journal.html:408–462 · send.onclick, validateTrade, form.onsubmit, editTrade, removeTrade|
|F065|IndexedDB stores, instrument persistence and transactions|SMT_Trading_Journal.html:292–316 · openDB, readDB, write, reload|
|F066|Before/after files, drop, paste, previews, full resolution and zoom|SMT_Trading_Journal.html:430–469 · setPhoto, renderPhoto, openImage, fitImage|
|F067|Journal filtering, search, ordering, pages and thumbnails|SMT_Trading_Journal.html:462 · renderJournal|
|F068|Coverage, results, strategy/session/grade analytics and recorded equity|SMT_Trading_Journal.html:470–500 · stats, renderMetrics, drawChart, renderStrategyAnalytics|
|F069|JSON export, embedded screenshots, validation and confirmed replacement restore|SMT_Trading_Journal.html:501–502 · exportBtn.onclick, importFile.onchange|
|F070|Market radar, session guidance and local-time display|SMT_Trading_Journal.html:518–619 · tick|
|F071|Attention, account status, scan controls, sorting and live transfer|SMT_Trading_Journal.html:620–1050 · AuroraAttention, chooseMarket, transfer, poll|
|F072|Chart navigation, scaling, structural overlays, direction guidance and management|SMT_Trading_Journal.html:620–1292 · draw, resizeChart and live controller|
|F073|Illustrated long/short setup and invalidation guides, step controls|SMT_Trading_Journal.html:1293–end · AuroraGuideAtlas.render and walkthrough controller|
|F074|Windows entry · CHECK_AUTO_DEMO.bat|CHECK_AUTO_DEMO.bat:4 · python -m unittest -v test_auto_demo test_early_desk test_alignment test_institutional test_institutional_htf test_institutional_liquidity · unittest discovery|
|F075|Windows entry · CHECK_DEMO_EXECUTION.bat|CHECK_DEMO_EXECUTION.bat:4 · python -m unittest -v test_demo_execution · unittest discovery|
|F076|Windows entry · CHECK_DEMO_ORDER.bat|CHECK_DEMO_ORDER.bat:4 · python aurora_demo_execution.py --report · main|
|F077|Windows entry · CHECK_EXECUTION.bat|CHECK_EXECUTION.bat:9 · python aurora_execution_check.py · main|
|F078|Windows entry · CHECK_MT5_FEED.bat|CHECK_MT5_FEED.bat:9 · python diagnose_mt5.py · main|
|F079|Windows entry · CHECK_SHADOW_TEST.bat|CHECK_SHADOW_TEST.bat:3 · python -m unittest test_shadow test_shadow_audit test_shadow_context test_shadow_compatibility test_shadow_adaptive test_shadow_test_profile -v · unittest discovery|
|F080|Windows entry · CHECK_STRATEGY_EXECUTION.bat|CHECK_STRATEGY_EXECUTION.bat:4 · python -m unittest -v test_strategy_execution · unittest discovery|
|F081|Windows entry · CHECK_STRATEGY_ORDER.bat|CHECK_STRATEGY_ORDER.bat:4 · python aurora_strategy_execution.py --report · main|
|F082|Windows entry · START_AURORA.bat|START_AURORA.bat:9 · python -c "import MetaTrader5" · unittest discovery|
|F083|Windows entry · START_AURORA.bat|START_AURORA.bat:16 · python aurora.py · main|
|F084|Windows entry · START_AUTO_DEMO.bat|START_AUTO_DEMO.bat:5 · python aurora_auto_demo.py --auto --early-desk · main|
|F085|Windows entry · START_DEMO_ORDER.bat|START_DEMO_ORDER.bat:4 · python aurora_demo_execution.py --send · main|
|F086|Windows entry · START_SHADOW.bat|START_SHADOW.bat:3 · python aurora_shadow.py · main|
|F087|Windows entry · START_SHADOW_TEST.bat|START_SHADOW_TEST.bat:3 · python aurora_shadow.py --demo-test · main|
|F088|Windows entry · START_STRATEGY_DEMO.bat|START_STRATEGY_DEMO.bat:4 · python aurora_strategy_execution.py --send · main|
|F089|Offline regression suite · test_account_switch.py|test_account_switch.py:1–319 · 16 test methods (see case index)|
|F090|Offline regression suite · test_alert_reliability.py|test_alert_reliability.py:1–75 · 4 test methods (see case index)|
|F091|Offline regression suite · test_alignment.py|test_alignment.py:1–204 · 21 test methods (see case index)|
|F092|Offline regression suite · test_asset_engine.py|test_asset_engine.py:1–130 · 8 test methods (see case index)|
|F093|Offline regression suite · test_auto_demo.py|test_auto_demo.py:1–272 · 52 test methods (see case index)|
|F094|Offline regression suite · test_bridge.py|test_bridge.py:1–73 · 6 test methods (see case index)|
|F095|Offline regression suite · test_context.py|test_context.py:1–338 · 19 test methods (see case index)|
|F096|Offline regression suite · test_demo_execution.py|test_demo_execution.py:1–153 · 34 test methods (see case index)|
|F097|Offline regression suite · test_diagnose_mt5.py|test_diagnose_mt5.py:1–75 · 5 test methods (see case index)|
|F098|Offline regression suite · test_early_desk.py|test_early_desk.py:1–208 · 33 test methods (see case index)|
|F099|Offline regression suite · test_engine.py|test_engine.py:1–70 · 15 test methods (see case index)|
|F100|Offline regression suite · test_execution_check.py|test_execution_check.py:1–65 · 10 test methods (see case index)|
|F101|Offline regression suite · test_institutional.py|test_institutional.py:1–207 · 34 test methods (see case index)|
|F102|Offline regression suite · test_institutional_htf.py|test_institutional_htf.py:1–63 · 8 test methods (see case index)|
|F103|Offline regression suite · test_institutional_liquidity.py|test_institutional_liquidity.py:1–147 · 17 test methods (see case index)|
|F104|Offline regression suite · test_markets.py|test_markets.py:1–138 · 9 test methods (see case index)|
|F105|Offline regression suite · test_scanner.py|test_scanner.py:1–537 · 16 test methods (see case index)|
|F106|Offline regression suite · test_shadow.py|test_shadow.py:1–85 · 32 test methods (see case index)|
|F107|Offline regression suite · test_shadow_adaptive.py|test_shadow_adaptive.py:1–89 · 24 test methods (see case index)|
|F108|Offline regression suite · test_shadow_audit.py|test_shadow_audit.py:1–55 · 13 test methods (see case index)|
|F109|Offline regression suite · test_shadow_compatibility.py|test_shadow_compatibility.py:1–51 · 9 test methods (see case index)|
|F110|Offline regression suite · test_shadow_context.py|test_shadow_context.py:1–74 · 21 test methods (see case index)|
|F111|Offline regression suite · test_shadow_test_profile.py|test_shadow_test_profile.py:1–99 · 15 test methods (see case index)|
|F112|Offline regression suite · test_strategy_execution.py|test_strategy_execution.py:1–84 · 34 test methods (see case index)|
|F113|Browser harness · guide_dom|checks/guide_dom.cjs:1–61 · module body|
|F114|Controller regression · test_account_connection|checks/test_account_connection.cjs:1–147 · module body|
|F115|Controller regression · test_alignment_ui|checks/test_alignment_ui.cjs:1–37 · module body|
|F116|Controller regression · test_chart_controls|checks/test_chart_controls.cjs:1–264 · module body|
|F117|Controller regression · test_chart_zones|checks/test_chart_zones.cjs:1–62 · module body|
|F118|Controller regression · test_choch_guidance|checks/test_choch_guidance.cjs:1–86 · module body|
|F119|Controller regression · test_context_ui|checks/test_context_ui.cjs:1–186 · module body|
|F120|Controller regression · test_guide_atlas|checks/test_guide_atlas.cjs:1–89 · module body|
|F121|Controller regression · test_guides|checks/test_guides.cjs:1–104 · module body|
|F122|Controller regression · test_journal_optional|checks/test_journal_optional.cjs:1–297 · module body|
|F123|Controller regression · test_signal_emphasis|checks/test_signal_emphasis.cjs:1–120 · module body|
|F124|Controller regression · test_ui|checks/test_ui.cjs:1–69 · module body|

## Differences and unresolved decisions

|ID|Evidence|Effect on the port|
|---|---|---|
|D1|README.txt:1, README_AUTO_DEMO.txt:1,47–49 and README_ONE_CLICK.txt:1 describe earlier versions. aurora.py:24, early_desk.py:15, strategy_alignment.py:8–15 and aurora_shadow.py:14,153–158 describe the present release.|Eight scanner models, five eligible automatic families, ten manual planner presets. Treat older two-model restrictions as historical.|
|D2|institutional_management.py:1–47, aurora_auto_demo.py:236–262 and README_REVERSAL_LIQUIDITY_AUDIT.txt:172–176 agree that broker protection stays fixed.|The request for automated management could mean monitoring or actual partials, trailing and forced exits. Actual management changes outcomes. Preserve monitoring and fixed broker levels as baseline. No new intervention until separately enabled and specified.|
|D3|aurora_shadow.py:64–74,191–277 versus aurora_strategy_execution.py:24–30,77–96 and aurora_demo_execution.py:188–212.|Shadow maximizes affordable step volume. Strategy demo uses broker minimum after shadow validation. A single shared lot answer would fail parity.|
|D4|institutional_engine.py:75–104, institutional_strategies.py:207–228. The inversion candidate list includes both OB and FVG without a kind filter, then also adds breakers. Line 227 reclassifies the non-FVG branch. Compare README_REVERSAL_LIQUIDITY_AUDIT.txt:130–139.|Potential classification ambiguity. Preserve actual candidates, displacement condition and output label. Require an explicit decision before narrowing them.|
|D5|institutional_engine.py:337–346,387–400 and institutional_strategies.py:33–65.|A missing session can still pass 3/4 with a valid location, sweep and confirmation. A missing location cannot authorize automation. Do not introduce a mandatory session filter.|
|D6|strategy_alignment.py:54–77, aurora_shadow.py:153–158, aurora_strategy_execution.py:57–80 and aurora_auto_demo.py:141–164,289–303.|Some exact REVIEW reasons are reconsidered. The unattended path has its own alignment gate. Preserve the supervised and manual paths independently.|
|D7|aurora_demo_execution.py:249–265, aurora_shadow_feed.py:84–92, aurora_auto_demo.py:305,372,386 and START_AUTO_DEMO.bat.|Source checks a numeric demo identity and uses a random magic range. Jarvis requires a named demo constant at every mutation, a distinct magic, default dry-run and an always-available kill switch. These are mandatory safety differences.|
|D8|SMT_Trading_Journal.html:308,458,501–502.|Original restore replaces records following confirmation. Editing reconstructs a record. Preserve version 1 imports and original fields. A separate snapshot and rollback design is necessary before migration.|
|D9|The reference field is a placeholder. Aurora_Ultimate is present outside the source, but no reference path was designated.|Use only source journal behavior as confirmed evidence. Keep notes, reviews and daily summaries as requested additions. Do not infer permission to migrate any browser profile.|
|D10|aurora_auto_demo.py:68–72,194–209,260–267.|Three losses are counted by observed IST closing date. The session can end while a protected position remains open. Preserve the semantics and test overnight restart explicitly.|
|D11|SMT_Trading_Journal.html:381–402 versus aurora_auto_demo.py:289–342.|Manual news/session confirmations gate planner transfer. They are not an automatic economic-calendar veto. New limits are log-only by default.|
|D12|institutional_engine.py:117–142 and institutional_strategies.py:95–106.|The Asian range is six hours and 72 M5 bars. Other Aurora variants and their session definitions must stay outside this baseline.|

No corrections were made. Code behavior is the proposed default for ambiguous rules. Record a separate approved change for any departure.

## Reading limits and evidence

This is a static audit of the files on disk. Loaded process memory, real terminal state, browser records, the meaning of discretionary instructor judgments, and unrecorded historical broker specifications cannot be verified from these files. A running monitor can update files between reads. Hashes identify individual reads, not an atomic backup. Compiled Python files were read as bytes and their headers checked, without execution or decompilation. Test names and historical reports identify available evidence only. They do not certify a fresh run. No external account identifiers, report values, or browser tokens are needed in this document.

Files enumerated **135**, readable **134**, exceptions **1**. Read inventory generated 2026-12-13T03:01:54+05:30.

- Missing content · shadow_research/monitor.lock (PermissionError). File metadata only. A monitor lock is not a trading log. No lock was removed.

- BUILD_INFO.json · Current bytes differ for CHECK_AUTO_DEMO.bat, SMT_Trading_Journal.html, aurora_strategy_execution.py, institutional_adapter.py, institutional_engine.py, institutional_strategies.py, strategy_alignment.py, test_institutional.py.

- BUILD_INFO_REVERSAL_LIQUIDITY.json · All listed file digests checked against available bytes match.

The later reversal patch is a separate manifest. An older digest mismatch alone does not prove corruption.

### Second read and live-state caution

On a repeat read, only strategy_execution/AUTO_DEMO_REPORT.json and strategy_execution/EARLY_DESK_STATE.json changed from the readable-file register. The old unattended demo report showed WAIT - no executable fresh signal and the desk indicated it was accepting requests. This was a snapshot, not a terminal check. The report's automatic_trading flag is set in aurora_auto_demo.py:88–94 and cannot by itself establish current broker permission. No existing service was started, stopped or controlled. Treat a concurrent Aurora sender as a deployment hazard. A distinct magic number alone cannot prevent simultaneous trades between independent writers.

The cached test_shadow_compatibility bytecode header did not match the current source timestamp/size. This concerns a test cache. Regenerate caches in an isolated target only. No source cache was touched.

## Python entry points and test case index

Every definition below has an inclusive source span. Nested functions are listed separately. Test entries describe test intent, not results.

### aurora.py

- 28–32 · `empty_connection`
- 50–51 · `symbol_name`
- 54–98 · `normalize_settings`
- 101–103 · `config`
- 106–115 · `validate_patch`
- 118–130 · `atomic_config`
- 133–143 · `pack_rates`
- 146–149 · `mt5_error`
- 152–171 · `fetch_candles`
- 174–196 · `send_alerts`
- 199–209 · `send_context_alerts`
- 212–278 · `CandleCache`
- 214–221 · `CandleCache.__init__`
- 223–228 · `CandleCache.due`
- 230–278 · `CandleCache.update`
- 281–747 · `Scanner`
- 283–312 · `Scanner.__init__`
- 315–317 · `Scanner.source_id`
- 320–323 · `Scanner._identity_text`
- 325–358 · `Scanner._read_connection`
- 360–374 · `Scanner._reset_market_source`
- 376–385 · `Scanner._accept_connection`
- 387–392 · `Scanner._invalidate_connection`
- 394–405 · `Scanner.apply_settings`
- 407–414 · `Scanner.close`
- 416–432 · `Scanner._sync`
- 434–437 · `Scanner._active`
- 439–444 · `Scanner._new_runtime`
- 446–468 · `Scanner._request`
- 470–511 · `Scanner._quote`
- 513–608 · `Scanner._result`
- 610–747 · `Scanner.poll`
- 658–667 · `Scanner.poll.priority`
- 750–754 · `publish`
- 757–761 · `publish_state`
- 764–776 · `raw_snapshot`
- 779–792 · `build_response`
- 795–796 · `snapshot`
- 799–814 · `AuroraServer`
- 802–810 · `AuroraServer.__init__`
- 812–814 · `AuroraServer.read_controls`
- 817–898 · `Handler`
- 818–819 · `Handler.log_message`
- 821–822 · `Handler._host_ok`
- 824–837 · `Handler._reply`
- 839–854 · `Handler.do_GET`
- 856–898 · `Handler.do_POST`
- 901–902 · `create_server`
- 905–948 · `worker`
- 951–973 · `main`

### aurora_auto_demo.py

- 31–32 · `Halt`
- 35–41 · `permissions`
- 44–49 · `counts`
- 52–61 · `verify_exposure`
- 64–65 · `confirmed_response`
- 68–72 · `losses_today`
- 75–113 · `report`
- 116–132 · `safe_snapshot`
- 135–138 · `update_receipt`
- 141–164 · `prepare_confirmed`
- 167–172 · `prior_technical_test`
- 175–418 · `run`
- 183–189 · `run.publish`
- 190–193 · `run.note_exposure`
- 306–312 · `run.prepare_current`
- 328–340 · `run.verify`
- 421–428 · `main`

### aurora_demo_execution.py

- 29–30 · `num`
- 33–34 · `stamp`
- 37–38 · `load`
- 41–47 · `config`
- 50–59 · `atomic`
- 62–65 · `latch`
- 69–95 · `exclusive_shadow_lock`
- 98–104 · `shadow_idle`
- 107–115 · `source`
- 118–120 · `fresh_row`
- 123–140 · `guard`
- 143–144 · `round_tick`
- 147–155 · `live_quote`
- 158–174 · `contract`
- 177–185 · `levels`
- 188–212 · `measure`
- 215–240 · `prepare`
- 243–246 · `public_result`
- 249–272 · `submit_once`
- 275–281 · `matched`
- 284–286 · `deal_data`
- 289–346 · `reconcile`
- 349–352 · `report_base`
- 355–364 · `output_report`
- 367–455 · `run`
- 420–426 · `run.verify`
- 458–466 · `main`

### aurora_early_execution.py

- 17–22 · `rows`
- 25–83 · `prepare`

### aurora_execution_check.py

- 19–20 · `Blocked`
- 23–25 · `require`
- 28–29 · `identity`
- 32–36 · `finite`
- 39–40 · `text`
- 43–47 · `flag`
- 50–61 · `read_scanner`
- 54–56 · `read_scanner.NoRedirect`
- 55–56 · `read_scanner.NoRedirect.redirect_request`
- 64–75 · `scanner_identity`
- 78–79 · `terminal_identity`
- 82–90 · `same_demo`
- 93–95 · `tick_round`
- 98–141 · `probe_symbol`
- 144–210 · `collect`
- 213–230 · `main`

### aurora_shadow.py

- 32–33 · `number`
- 36–37 · `price_round`
- 40–41 · `day`
- 44–45 · `stamp`
- 48–57 · `cfg_load`
- 60–61 · `is_test`
- 64–74 · `select_profile`
- 77–78 · `policy`
- 81–87 · `profile_info`
- 90–96 · `assert_other_profile_idle`
- 99–100 · `budget`
- 103–111 · `atomic`
- 114–122 · `fresh_state`
- 125–126 · `fresh_row`
- 129–130 · `signal_id`
- 133–150 · `context_details`
- 137–137 · `context_details.bias`
- 153–158 · `candidate_rows`
- 161–175 · `feed_details`
- 178–188 · `quote_now`
- 191–277 · `ticket`
- 241–245 · `ticket.calc`
- 280–283 · `research_finish`
- 286–307 · `research_update`
- 310–332 · `research_record`
- 335–342 · `research_summary`
- 344–347 · `new_ledger`
- 350–365 · `load_ledger`
- 368–369 · `daily_losses`
- 372–412 · `observe_setups`
- 415–504 · `poll`
- 507–508 · `market_diagnostics`
- 511–540 · `render`
- 514–518 · `render.table`
- 515–517 · `render.table.cell`
- 531–531 · `render.val`
- 532–532 · `render.field`
- 543–589 · `main`

### aurora_shadow_feed.py

- 19–20 · `Blocked`
- 23–25 · `require`
- 28–29 · `identity`
- 32–36 · `finite`
- 39–40 · `text`
- 43–47 · `flag`
- 50–63 · `read_scanner`
- 54–56 · `read_scanner.NoRedirect`
- 55–56 · `read_scanner.NoRedirect.redirect_request`
- 66–77 · `scanner_identity`
- 80–81 · `terminal_identity`
- 84–92 · `same_demo`

### aurora_strategy_execution.py

- 24–30 · `profile`
- 33–35 · `candidate_key`
- 38–41 · `setup_key`
- 44–46 · `institutional_markers`
- 49–54 · `remember_setup`
- 57–66 · `candidates`
- 69–118 · `prepare`
- 121–135 · `protection_history`
- 138–151 · `reconcile`
- 154–155 · `receipts`
- 158–172 · `settle_previous`
- 175–189 · `report`
- 192–282 · `run`
- 251–258 · `run.verify`
- 285–292 · `main`

### diagnose_mt5.py

- 14–18 · `error_text`
- 21–27 · `identity`
- 30–118 · `collect_report`
- 121–145 · `main`

### early_desk.py

- 20–25 · `manual_candidate`
- 36–45 · `atomic`
- 48–55 · `read_json`
- 58–73 · `match_candidate`
- 76–90 · `desk_state`
- 93–98 · `public`
- 101–116 · `queue`
- 119–172 · `Desk`
- 120–122 · `Desk.__init__`
- 124–125 · `Desk.note`
- 127–147 · `Desk.publish`
- 149–164 · `Desk.take`
- 166–172 · `Desk.cancel_queued`

### engine.py

- 16–16 · `side`
- 17–17 · `direction`
- 18–18 · `rng`
- 19–19 · `body`
- 20–22 · `atr`
- 23–23 · `crosses`
- 25–31 · `sweep`
- 33–39 · `pivot_at`
- 41–45 · `zone_origin`
- 47–84 · `structure`
- 86–96 · `fvgs`
- 98–98 · `touch`
- 99–99 · `invalid`
- 100–100 · `edge`
- 101–101 · `outer`
- 102–102 · `beyond`
- 104–106 · `candidate`
- 108–119 · `levels`
- 121–136 · `fresh_market`
- 141–158 · `early_evidence`
- 144–144 · `early_evidence.blocked`
- 160–183 · `five`
- 185–208 · `simple`
- 210–231 · `three`
- 233–265 · `flip`
- 267–281 · `volume`
- 283–300 · `prepare_context`
- 303–334 · `analyze`

### institutional_adapter.py

- 14–89 · `InstitutionalAdapter`
- 15–16 · `InstitutionalAdapter.__init__`
- 18–19 · `InstitutionalAdapter.begin_cycle`
- 21–35 · `InstitutionalAdapter.ledger`
- 37–89 · `InstitutionalAdapter.models`

### institutional_engine.py

- 26–43 · `settings`
- 46–49 · `orient`
- 52–54 · `atrs`
- 57–63 · `pivots`
- 66–66 · `known`
- 67–67 · `disp`
- 69–69 · `overlap`
- 71–72 · `make_zone`
- 75–101 · `zones`
- 104–105 · `signed_zone`
- 108–114 · `offset_seconds`
- 119–122 · `session_at`
- 125–139 · `session_pools`
- 142–144 · `previous_day`
- 150–159 · `external_swing_pools`
- 162–175 · `PoolHistory`
- 166–170 · `PoolHistory.__init__`
- 171–175 · `PoolHistory.taken`
- 178–183 · `available_pools`
- 186–196 · `pools`
- 199–202 · `pool_priority`
- 205–217 · `sweep_sequence`
- 220–220 · `sweep_at`
- 223–229 · `sweep_evidence`
- 225–227 · `sweep_evidence.one`
- 232–253 · `valid_sweep_evidence`
- 238–238 · `valid_sweep_evidence.pos`
- 256–275 · `touched_location`
- 278–285 · `context_zone`
- 288–295 · `valid_context_zone`
- 298–315 · `major_liquidity`
- 318–334 · `watch_locations`
- 337–339 · `gate`
- 342–346 · `claim`
- 349–364 · `resolve_twin`
- 353–355 · `resolve_twin.canonical`
- 367–384 · `smt`
- 387–419 · `executable`

### institutional_management.py

- 7–47 · `advance`
- 15–17 · `advance.event`
- 18–18 · `advance.hard`

### institutional_strategies.py

- 15–18 · `base`
- 21–23 · `public_zone`
- 26–26 · `owner_id`
- 29–65 · `plan`
- 68–70 · `add`
- 73–74 · `expire`
- 77–78 · `cancel`
- 81–107 · `oc_before`
- 110–149 · `mm`
- 152–180 · `external_targets`
- 159–160 · `external_targets.add_target`
- 183–183 · `target_public`
- 186–191 · `wyckoff_target`
- 194–204 · `breaker_candidates`
- 207–246 · `inversion`
- 249–258 · `range_before`
- 261–348 · `wyckoff`
- 351–403 · `scan`
- 389–393 · `scan.rank`
- 406–427 · `live_card`

### market_context.py

- 18–19 · `finite`
- 22–23 · `number`
- 26–27 · `price`
- 30–34 · `quote_valid`
- 37–47 · `volatility`
- 50–121 · `build_zone_registry`
- 124–126 · `warning`
- 129–130 · `direction_name`
- 133–134 · `frame_evidence`
- 137–157 · `structural_warnings`
- 160–173 · `locate_zone`
- 176–211 · `candidate_warnings`
- 214–258 · `build_market_context`
- 230–233 · `build_market_context.priority`
- 261–266 · `alert_context_text`
- 269–287 · `context_transitions`

### markets.py

- 35–36 · `_field`
- 39–40 · `_text`
- 43–48 · `_positive`
- 51–59 · `_name_pair`
- 62–165 · `classify_symbol`
- 168–173 · `_utc_now`
- 176–178 · `_nth_sunday`
- 181–183 · `_last_sunday`
- 186–211 · `_local`
- 214–238 · `_window`
- 216–224 · `_window.at_minute`
- 241–283 · `session_context`

### strategy_alignment.py

- 21–22 · `direction`
- 25–27 · `frame_direction`
- 30–46 · `model_alignment`
- 49–51 · `alignment`
- 54–77 · `evaluation_stage`

### test_account_switch.py

- 14–315 · `AccountSwitchTest`
- 15–21 · `AccountSwitchTest.make_scanner`
- 23–29 · `AccountSwitchTest.ready`
- 31–35 · `AccountSwitchTest.assert_empty`
- 37–63 · `AccountSwitchTest.test_same_symbol_new_login_reloads_every_bar_and_requires_fresh_quotes`
- 65–77 · `AccountSwitchTest.test_server_and_each_terminal_path_component_change_source`
- 79–98 · `AccountSwitchTest.test_disconnect_clears_outputs_and_reconnect_reloads_same_account`
- 100–129 · `AccountSwitchTest.test_midpoll_identity_change_discards_quotes_history_and_analysis`
- 108–114 · `AccountSwitchTest.test_midpoll_identity_change_discards_quotes_history_and_analysis.switch_during_read`
- 131–145 · `AccountSwitchTest.test_missing_or_invalid_identity_prevents_any_market_reads`
- 147–153 · `AccountSwitchTest.test_identity_read_exception_does_not_leak_exception_details`
- 155–163 · `AccountSwitchTest.test_identity_missing_after_market_reads_discards_good_previous_state`
- 165–180 · `AccountSwitchTest.test_terminal_disconnect_after_quote_read_discards_cycle`
- 170–173 · `AccountSwitchTest.test_terminal_disconnect_after_quote_read_discards_cycle.disconnect_after_quote`
- 182–201 · `AccountSwitchTest.test_manual_sync_resets_cache_alerts_and_freshness`
- 203–215 · `AccountSwitchTest.test_ordinary_timed_catalog_sync_preserves_source_and_cached_history`
- 217–238 · `AccountSwitchTest.test_missing_custom_or_focus_symbols_preserve_saved_settings`
- 240–262 · `AccountSwitchTest.test_source_switch_rebaselines_ready_setup_before_future_alert`
- 245–249 · `AccountSwitchTest.test_source_switch_rebaselines_ready_setup_before_future_alert.staged_analysis`
- 264–275 · `AccountSwitchTest.test_discovery_failure_after_switch_cannot_restore_old_catalog`
- 277–295 · `AccountSwitchTest.test_connection_serializes_only_allowed_fields_and_logs_no_private_account_data`
- 297–307 · `AccountSwitchTest.test_explicit_terminal_path_is_passed_without_account_credentials`
- 309–315 · `AccountSwitchTest.test_stale_worker_does_not_publish_last_verified_market_outputs`

### test_alert_reliability.py

- 8–73 · `AlertReliability`
- 9–14 · `AlertReliability.make`
- 16–23 · `AlertReliability.fixture`
- 18–22 · `AlertReliability.fixture.fake`
- 25–38 · `AlertReliability.test_short_quote_gap_keeps_baseline_and_reports_fresh_transition`
- 40–47 · `AlertReliability.test_recovery_never_replays_expired_as_ready`
- 49–56 · `AlertReliability.test_long_gap_rebaselines_without_replay`
- 58–73 · `AlertReliability.test_heartbeat_and_all_market_m1_priority`

### test_alignment.py

- 18–152 · `AlignmentTests`
- 19–26 · `AlignmentTests.setUp`
- 28–36 · `AlignmentTests.data`
- 38–41 · `AlignmentTests.run_auto`
- 43–49 · `AlignmentTests.offer`
- 51–53 · `AlignmentTests.click`
- 55–57 · `AlignmentTests.counter`
- 59–61 · `AlignmentTests.test_aligned_long_other_frames_conflict`
- 63–66 · `AlignmentTests.test_aligned_short`
- 68–70 · `AlignmentTests.test_volume_aligned`
- 72–75 · `AlignmentTests.test_countertrend_never_auto`
- 74–74 · `AlignmentTests.test_countertrend_never_auto.step`
- 77–79 · `AlignmentTests.test_execution_direction_conflict`
- 81–83 · `AlignmentTests.test_both_trends_oppose_candidate`
- 85–87 · `AlignmentTests.test_missing_or_neutral_context_never_auto`
- 89–90 · `AlignmentTests.test_missing_execution_never_auto`
- 92–103 · `AlignmentTests.test_manual_confirmed_click_and_duplicate_after_restart`
- 94–99 · `AlignmentTests.test_manual_confirmed_click_and_duplicate_after_restart.step`
- 105–111 · `AlignmentTests.test_manual_volume_click`
- 107–109 · `AlignmentTests.test_manual_volume_click.step`
- 113–118 · `AlignmentTests.test_alignment_changes_before_final_send`
- 114–116 · `AlignmentTests.test_alignment_changes_before_final_send.read`
- 120–127 · `AlignmentTests.test_manual_ticket_not_substituted_if_context_becomes_aligned`
- 122–125 · `AlignmentTests.test_manual_ticket_not_substituted_if_context_becomes_aligned.step`
- 129–135 · `AlignmentTests.test_manual_ticket_rejects_expired_setup`
- 131–133 · `AlignmentTests.test_manual_ticket_rejects_expired_setup.step`
- 137–140 · `AlignmentTests.test_manual_does_not_bypass_risk`
- 139–139 · `AlignmentTests.test_manual_does_not_bypass_risk.step`
- 142–145 · `AlignmentTests.test_manual_no_other_review_override`
- 144–144 · `AlignmentTests.test_manual_no_other_review_override.step`
- 147–152 · `AlignmentTests.test_manual_click_then_real_switch`
- 149–151 · `AlignmentTests.test_manual_click_then_real_switch.step`
- 156–201 · `ScannerPolicyTests`
- 157–168 · `ScannerPolicyTests.test_all_five_timeframe_pairs`
- 170–177 · `ScannerPolicyTests.five_analysis`
- 179–182 · `ScannerPolicyTests.test_scanner_ready_against_4h_if_five_pair_matches`
- 184–191 · `ScannerPolicyTests.test_scanner_review_when_m1_conflicts_or_neutral`
- 193–197 · `ScannerPolicyTests.test_asset_review_not_overridden_by_alignment`
- 199–201 · `ScannerPolicyTests.test_course_models_remain_outside_auto_gate`

### test_asset_engine.py

- 12–13 · `bar`
- 16–36 · `completed_five_fixture`
- 39–46 · `profile_quote`
- 49–57 · `analyze_five`
- 60–126 · `AssetEngineTest`
- 61–68 · `AssetEngineTest.test_completed_equity_and_unknown_sequences_require_review`
- 70–76 · `AssetEngineTest.test_wide_spread_requires_review_with_valid_structure`
- 78–85 · `AssetEngineTest.test_broker_direction_restrictions_apply_both_ways`
- 87–90 · `AssetEngineTest.test_disabled_and_close_only_symbols_cannot_be_ready`
- 92–100 · `AssetEngineTest.test_structural_stops_round_outward_and_preserve_rr`
- 102–111 · `AssetEngineTest.test_price_cap_marks_review_without_moving_stop`
- 113–119 · `AssetEngineTest.test_terminal_expired_stage_is_not_promoted_by_risk_cap`
- 121–126 · `AssetEngineTest.test_stock_usd_base_and_profit_are_not_misclassified_as_forex`

### test_auto_demo.py

- 17–270 · `AutoTests`
- 18–37 · `AutoTests.setUp`
- 30–36 · `AutoTests.setUp.send`
- 38–45 · `AutoTests.data`
- 46–51 · `AutoTests.run_auto`
- 52–58 · `AutoTests.test_open_no_confirmation`
- 59–61 · `AutoTests.test_open_wait_no_second`
- 60–60 · `AutoTests.test_open_wait_no_second.advance`
- 62–67 · `AutoTests.test_close_and_next_signal`
- 63–64 · `AutoTests.test_close_and_next_signal.advance`
- 68–71 · `AutoTests.test_duplicate_after_close`
- 69–70 · `AutoTests.test_duplicate_after_close.advance`
- 72–74 · `AutoTests.test_restart_protected_position`
- 75–77 · `AutoTests.test_restart_closed_duplicate`
- 78–83 · `AutoTests.test_loss_limit`
- 79–80 · `AutoTests.test_loss_limit.advance`
- 84–89 · `AutoTests.test_legacy_4h_countertrend_can_auto_when_model_aligned`
- 86–87 · `AutoTests.test_legacy_4h_countertrend_can_auto_when_model_aligned.conflict`
- 90–91 · `AutoTests.test_volume`
- 92–93 · `AutoTests.test_sell`
- 94–94 · `AutoTests.test_forming`
- 95–95 · `AutoTests.test_incomplete`
- 96–96 · `AutoTests.test_expired`
- 97–97 · `AutoTests.test_other_review`
- 98–98 · `AutoTests.test_stale`
- 99–99 · `AutoTests.test_risk`
- 100–100 · `AutoTests.test_spread`
- 101–101 · `AutoTests.test_check_rejection`
- 102–102 · `AutoTests.test_real_account`
- 103–103 · `AutoTests.test_wrong_login`
- 104–104 · `AutoTests.test_wrong_server`
- 105–105 · `AutoTests.test_algo_off`
- 106–106 · `AutoTests.test_external_python_off`
- 107–107 · `AutoTests.test_existing_position`
- 108–108 · `AutoTests.test_existing_order`
- 109–111 · `AutoTests.test_shadow_virtual_position`
- 112–114 · `AutoTests.test_shared_lock`
- 115–121 · `AutoTests.test_real_switch_final_check`
- 117–120 · `AutoTests.test_real_switch_final_check.check`
- 122–126 · `AutoTests.test_source_switch_before_send`
- 123–125 · `AutoTests.test_source_switch_before_send.change`
- 127–132 · `AutoTests.test_scanner_temporary_outage_recovery`
- 128–131 · `AutoTests.test_scanner_temporary_outage_recovery.read`
- 133–136 · `AutoTests.test_protection_failure_halts`
- 137–139 · `AutoTests.test_none_response_halts_and_persists`
- 140–141 · `AutoTests.test_rejected_send_halts`
- 142–143 · `AutoTests.test_exception_send_halts`
- 144–147 · `AutoTests.test_later_protection_removed`
- 145–146 · `AutoTests.test_later_protection_removed.advance`
- 148–151 · `AutoTests.test_session_time_limit`
- 150–150 · `AutoTests.test_session_time_limit.advance`
- 152–155 · `AutoTests.test_session_ends_with_protected_position`
- 154–154 · `AutoTests.test_session_ends_with_protected_position.advance`
- 156–159 · `AutoTests.test_stop_keyboard_interrupt`
- 158–158 · `AutoTests.test_stop_keyboard_interrupt.stop`
- 160–165 · `AutoTests.test_shared_supervised_receipt`
- 166–178 · `AutoTests.test_manual_position_at_start_pauses_then_resumes`
- 169–174 · `AutoTests.test_manual_position_at_start_pauses_then_resumes.advance`
- 179–187 · `AutoTests.test_manual_trade_while_idle`
- 181–185 · `AutoTests.test_manual_trade_while_idle.advance`
- 188–197 · `AutoTests.test_pending_order_keeps_pause_after_manual_position_closes`
- 190–194 · `AutoTests.test_pending_order_keeps_pause_after_manual_position_closes.advance`
- 198–202 · `AutoTests.test_manual_pause_does_not_allow_real_account_switch`
- 200–200 · `AutoTests.test_manual_pause_does_not_allow_real_account_switch.advance`
- 203–207 · `AutoTests.test_manual_pause_does_not_allow_source_switch`
- 205–205 · `AutoTests.test_manual_pause_does_not_allow_source_switch.advance`
- 208–213 · `AutoTests.test_manual_pause_does_not_allow_expired_signal`
- 210–210 · `AutoTests.test_manual_pause_does_not_allow_expired_signal.advance`
- 214–225 · `AutoTests.test_resume_waits_for_fresh_scanner`
- 216–219 · `AutoTests.test_resume_waits_for_fresh_scanner.read`
- 220–223 · `AutoTests.test_resume_waits_for_fresh_scanner.advance`
- 226–238 · `AutoTests.test_manual_exposure_before_final_prepare_is_not_sent`
- 228–231 · `AutoTests.test_manual_exposure_before_final_prepare_is_not_sent.appear`
- 233–236 · `AutoTests.test_manual_exposure_before_final_prepare_is_not_sent.advance`
- 239–247 · `AutoTests.test_manual_exposure_at_latched_final_guard_still_halts`
- 241–244 · `AutoTests.test_manual_exposure_at_latched_final_guard_still_halts.appear`
- 248–252 · `AutoTests.test_extra_position_during_owned_trade_still_halts`
- 249–249 · `AutoTests.test_extra_position_during_owned_trade_still_halts.advance`
- 253–263 · `AutoTests.test_manual_trade_after_verified_own_closure_pauses`
- 255–260 · `AutoTests.test_manual_trade_after_verified_own_closure_pauses.advance`
- 264–268 · `AutoTests.test_manual_pause_does_not_extend_session`
- 266–266 · `AutoTests.test_manual_pause_does_not_extend_session.advance`
- 269–270 · `AutoTests.test_no_config_mutation`

### test_bridge.py

- 14–69 · `BridgeTest`
- 15–18 · `BridgeTest.setUp`
- 20–33 · `BridgeTest.test_fetch_uses_all_native_enums_and_excludes_forming_bar`
- 35–40 · `BridgeTest.test_none_response_reports_symbol_timeframe_and_native_error`
- 42–47 · `BridgeTest.test_native_exception_reports_failing_timeframe`
- 49–55 · `BridgeTest.test_diagnostic_failure_does_not_mask_original_error`
- 57–61 · `BridgeTest.test_non_increasing_history_is_rejected`
- 63–69 · `BridgeTest.test_insufficient_history_is_not_promoted_to_analysis`

### test_context.py

- 18–19 · `bar`
- 22–24 · `supply_event`
- 27–31 · `lifecycle_bars`
- 34–35 · `mirror_bars`
- 38–39 · `quote`
- 42–44 · `states`
- 47–50 · `candidate`
- 53–58 · `located_reference`
- 61–177 · `ZoneLifecycleTest`
- 62–77 · `ZoneLifecycleTest.test_chart_bounds_are_one_actual_origin_candle_not_a_legacy_range`
- 79–85 · `ZoneLifecycleTest.test_engine_origin_already_uses_the_single_extreme_candle`
- 87–93 · `ZoneLifecycleTest.test_missing_origin_is_unknown_even_when_confirmation_is_loaded`
- 95–106 · `ZoneLifecycleTest.test_confirmation_not_origin_starts_lifecycle_and_future_event_is_hidden`
- 108–121 · `ZoneLifecycleTest.test_visits_strict_distal_close_and_mirrored_direction`
- 123–131 · `ZoneLifecycleTest.test_duplicate_origin_preserves_earliest_confirmation_and_invalidation`
- 133–140 · `ZoneLifecycleTest.test_truncated_history_is_unknown_and_never_watchable`
- 142–152 · `ZoneLifecycleTest.test_near_threshold_is_explicit_and_quote_cannot_invalidate`
- 154–160 · `ZoneLifecycleTest.test_old_near_zone_survives_newer_remote_zones`
- 162–177 · `ZoneLifecycleTest.test_zone_near_inside_and_rejection_never_produce_watches`
- 180–237 · `WarningTest`
- 181–193 · `WarningTest.test_pullback_and_opposition_are_mirrored_without_model_changes`
- 195–201 · `WarningTest.test_local_phase_is_not_elevated_to_4h_correction`
- 203–218 · `WarningTest.test_opposing_chart_reference_never_adds_candidate_warnings`
- 220–237 · `WarningTest.test_context_layer_does_not_mutate_models_or_cached_structure`
- 240–334 · `ContextAlertTest`
- 241–244 · `ContextAlertTest.watch`
- 246–264 · `ContextAlertTest.test_legacy_zone_alert_paths_are_suppressed`
- 266–276 · `ContextAlertTest.test_phase_watches_remain_when_chart_zones_are_present`
- 278–289 · `ContextAlertTest.test_startup_baseline_key_dedup_and_candidate_direction`
- 291–299 · `ContextAlertTest.test_model_alert_includes_warning_without_rewriting_model`
- 301–334 · `ContextAlertTest.test_actual_scanner_does_not_replay_context_on_startup_or_reconnect`
- 305–308 · `ContextAlertTest.test_actual_scanner_does_not_replay_context_on_startup_or_reconnect.analysis`

### test_demo_execution.py

- 16–57 · `FakeMT5`
- 20–27 · `FakeMT5.__init__`
- 28–28 · `FakeMT5.initialize`
- 29–29 · `FakeMT5.shutdown`
- 30–30 · `FakeMT5.account_info`
- 31–31 · `FakeMT5.terminal_info`
- 32–32 · `FakeMT5.positions_get`
- 33–33 · `FakeMT5.orders_get`
- 34–34 · `FakeMT5.symbol_info`
- 35–35 · `FakeMT5.symbol_info_tick`
- 36–36 · `FakeMT5.order_calc_profit`
- 37–37 · `FakeMT5.order_calc_margin`
- 38–38 · `FakeMT5.order_check`
- 39–40 · `FakeMT5.history_deals_get`
- 41–53 · `FakeMT5.order_send`
- 54–57 · `FakeMT5.close`
- 60–64 · `state`
- 67–151 · `DemoTests`
- 68–72 · `DemoTests.setUp`
- 73–73 · `DemoTests.plan`
- 74–78 · `DemoTests.run_tool`
- 79–81 · `DemoTests.assert_block`
- 82–84 · `DemoTests.test_min_lot_and_protection`
- 85–86 · `DemoTests.test_sell_levels`
- 87–88 · `DemoTests.test_instant_price`
- 89–90 · `DemoTests.test_ioc`
- 91–91 · `DemoTests.test_no_supported_fill`
- 92–92 · `DemoTests.test_sl_tp_unsupported`
- 93–93 · `DemoTests.test_wrong_account`
- 94–94 · `DemoTests.test_real_account`
- 95–95 · `DemoTests.test_wrong_server`
- 96–96 · `DemoTests.test_terminal_mismatch`
- 97–97 · `DemoTests.test_algo_off`
- 98–98 · `DemoTests.test_external_python_off`
- 99–99 · `DemoTests.test_account_trade_off`
- 100–100 · `DemoTests.test_existing_position`
- 101–101 · `DemoTests.test_existing_order`
- 102–102 · `DemoTests.test_stale`
- 103–103 · `DemoTests.test_quote_mismatch`
- 104–104 · `DemoTests.test_order_check_reject`
- 105–105 · `DemoTests.test_risk_over_cap`
- 106–106 · `DemoTests.test_margin_over_cap`
- 107–107 · `DemoTests.test_minlot_step`
- 108–110 · `DemoTests.test_quote_drift`
- 111–113 · `DemoTests.test_quote_recheck_preserves_levels`
- 114–115 · `DemoTests.test_cancel_no_order`
- 116–121 · `DemoTests.test_actual_lifecycle_fake`
- 122–123 · `DemoTests.test_timeout_no_retry`
- 124–125 · `DemoTests.test_exception_no_retry`
- 126–127 · `DemoTests.test_rejection_no_retry`
- 128–128 · `DemoTests.test_unprotected_flag`
- 129–130 · `DemoTests.test_partial_fill`
- 131–132 · `DemoTests.test_shadow_position_block`
- 133–140 · `DemoTests.test_source_changed_at_confirm`
- 135–139 · `DemoTests.test_source_changed_at_confirm.read`
- 141–147 · `DemoTests.test_switch_after_check`
- 143–146 · `DemoTests.test_switch_after_check.changed`
- 148–151 · `DemoTests.test_preexisting_receipt_latch`

### test_diagnose_mt5.py

- 8–71 · `DiagnosticTest`
- 9–21 · `DiagnosticTest.native`
- 23–34 · `DiagnosticTest.test_account_and_history_check_only_whitelisted_fields`
- 36–43 · `DiagnosticTest.test_expected_login_is_a_check_not_a_login_request`
- 45–53 · `DiagnosticTest.test_mid_check_switch_discards_history_results`
- 55–63 · `DiagnosticTest.test_history_shortfall_and_old_watchlist_are_actionable`
- 65–71 · `DiagnosticTest.test_no_account_means_no_market_requests`

### test_early_desk.py

- 27–196 · `EarlyTests`
- 28–37 · `EarlyTests.setUp`
- 38–44 · `EarlyTests.candidate`
- 45–50 · `EarlyTests.data`
- 51–52 · `EarlyTests.plan`
- 53–55 · `EarlyTests.publish`
- 56–57 · `EarlyTests.test_provisional_buy`
- 58–60 · `EarlyTests.test_provisional_sell`
- 61–63 · `EarlyTests.test_other_supported_partial_models`
- 64–66 · `EarlyTests.test_missing_exact_checks`
- 67–69 · `EarlyTests.test_expired_setup`
- 70–72 · `EarlyTests.test_completed_setup_not_early`
- 73–75 · `EarlyTests.test_stale_sweep`
- 76–78 · `EarlyTests.test_invalid_structural_stop`
- 79–81 · `EarlyTests.test_no_valid_provisional_plan`
- 82–84 · `EarlyTests.test_stale_feed`
- 85–87 · `EarlyTests.test_real_account`
- 88–90 · `EarlyTests.test_margin_cap`
- 91–93 · `EarlyTests.test_risk_cap`
- 94–96 · `EarlyTests.test_order_check_reject`
- 97–99 · `EarlyTests.test_new_zone_identity_reject`
- 100–102 · `EarlyTests.test_price_envelope`
- 103–105 · `EarlyTests.test_preserve_displayed_target_and_stop`
- 106–109 · `EarlyTests.test_consumed_marker`
- 110–115 · `EarlyTests.test_queue_opaque_id_only_and_single_consumption`
- 116–119 · `EarlyTests.test_stale_or_unavailable_desk`
- 120–125 · `EarlyTests.test_wrong_source_and_real_hidden`
- 126–129 · `EarlyTests.test_stage_changed_queue_rejects`
- 130–147 · `EarlyTests.test_server_origin_and_csrf`
- 133–137 · `EarlyTests.test_server_origin_and_csrf.request`
- 148–150 · `EarlyTests.run_auto`
- 151–153 · `EarlyTests.click`
- 154–155 · `EarlyTests.test_forming_never_sent_without_click`
- 156–164 · `EarlyTests.test_actual_unified_loop_click_receipt_closure_duplicate`
- 158–162 · `EarlyTests.test_actual_unified_loop_click_receipt_closure_duplicate.step`
- 165–172 · `EarlyTests.test_click_then_stage_ready_rejected`
- 169–171 · `EarlyTests.test_click_then_stage_ready_rejected.step`
- 173–178 · `EarlyTests.test_click_then_external_trade_pauses`
- 175–177 · `EarlyTests.test_click_then_external_trade_pauses.step`
- 179–184 · `EarlyTests.test_click_then_real_switch_no_send`
- 181–183 · `EarlyTests.test_click_then_real_switch_no_send.step`
- 185–190 · `EarlyTests.test_uncertain_send_halts_and_persists`
- 187–189 · `EarlyTests.test_uncertain_send_halts_and_persists.step`
- 191–196 · `EarlyTests.test_missing_protection_halts`
- 193–195 · `EarlyTests.test_missing_protection_halts.step`
- 198–206 · `EarlyEvidenceTests`
- 199–202 · `EarlyEvidenceTests.test_five_adds_only_provisional_values`
- 203–204 · `EarlyEvidenceTests.test_stale_provisional_does_not_change_forming`
- 205–206 · `EarlyEvidenceTests.test_unconfirmed_no_early_plan`

### test_engine.py

- 6–6 · `candle`
- 7–7 · `mirror`
- 8–8 · `quote`
- 10–15 · `five_fixture`
- 17–68 · `EngineTest`
- 18–23 · `EngineTest.test_five_sequence`
- 24–26 · `EngineTest.test_mirror`
- 27–28 · `EngineTest.test_no_choch`
- 29–30 · `EngineTest.test_no_retest_on_bos_bar`
- 31–32 · `EngineTest.test_invalidation`
- 33–34 · `EngineTest.test_no_chase`
- 35–36 · `EngineTest.test_old_signal`
- 37–38 · `EngineTest.test_stop_after_confirmation`
- 39–40 · `EngineTest.test_no_future_pivot`
- 41–50 · `EngineTest.test_structure_prefix_stability`
- 51–54 · `EngineTest.test_volume_baseline`
- 55–56 · `EngineTest.test_rates_exclude_current`
- 57–58 · `EngineTest.test_alert_baseline_and_dedup`
- 59–66 · `EngineTest.test_full_output`
- 67–68 · `EngineTest.test_gap_fvg`

### test_execution_check.py

- 7–27 · `MockMT5`
- 10–14 · `MockMT5.__init__`
- 15–15 · `MockMT5.initialize`
- 16–16 · `MockMT5.shutdown`
- 17–17 · `MockMT5.account_info`
- 18–18 · `MockMT5.terminal_info`
- 19–19 · `MockMT5.positions_total`
- 20–20 · `MockMT5.orders_total`
- 21–21 · `MockMT5.symbol_info`
- 22–22 · `MockMT5.symbol_info_tick`
- 23–23 · `MockMT5.order_calc_profit`
- 24–24 · `MockMT5.order_calc_margin`
- 25–25 · `MockMT5.order_send`
- 26–26 · `MockMT5.order_check`
- 27–27 · `MockMT5.login`
- 29–30 · `state`
- 32–63 · `Tests`
- 33–36 · `Tests.test_probe_disabled_trading`
- 37–39 · `Tests.test_real_scanner`
- 40–42 · `Tests.test_wrong_account`
- 43–45 · `Tests.test_same_id_wrong_mode`
- 46–48 · `Tests.test_stale_worker`
- 49–51 · `Tests.test_stale_symbol`
- 52–54 · `Tests.test_invalid_contract`
- 55–58 · `Tests.test_source_change`
- 59–60 · `Tests.test_tick_round`
- 61–63 · `Tests.test_restricted_direction`

### test_institutional.py

- 18–23 · `bars`
- 25–26 · `mirror`
- 28–29 · `quote`
- 39–45 · `fixture`
- 48–52 · `evaluate`
- 55–157 · `DetectorTests`
- 56–64 · `DetectorTests.test_each_model_ready_in_both_directions`
- 65–69 · `DetectorTests.test_mirrored_prices_and_stops`
- 70–73 · `DetectorTests.test_no_future_retest`
- 72–72 · `DetectorTests.test_no_future_retest.cut`
- 74–76 · `DetectorTests.test_ifvg_wick_only_never_inverts`
- 75–75 · `DetectorTests.test_ifvg_wick_only_never_inverts.wick`
- 77–79 · `DetectorTests.test_ifvg_distal_retest_close_invalidates`
- 78–78 · `DetectorTests.test_ifvg_distal_retest_close_invalidates.distal`
- 80–82 · `DetectorTests.test_aggressive_nearest_pool_rr_not_bypassed`
- 81–81 · `DetectorTests.test_aggressive_nearest_pool_rr_not_bypassed.aggressive`
- 83–85 · `DetectorTests.test_mm_premium_retest_never_ready`
- 84–84 · `DetectorTests.test_mm_premium_retest_never_ready.premium`
- 86–90 · `DetectorTests.test_wyckoff_offline_never_auto`
- 88–88 · `DetectorTests.test_wyckoff_offline_never_auto.offline`
- 91–93 · `DetectorTests.test_wyckoff_deep_breakdown`
- 92–92 · `DetectorTests.test_wyckoff_deep_breakdown.deep`
- 94–98 · `DetectorTests.test_wyckoff_reclaim_window`
- 95–97 · `DetectorTests.test_wyckoff_reclaim_window.late`
- 99–101 · `DetectorTests.test_old_ready_expires_and_discount_quote_rechecked`
- 102–104 · `DetectorTests.test_gatekeeper_optional_filter`
- 105–109 · `DetectorTests.test_no_automatic_with_incomplete_or_tampered_evidence`
- 110–113 · `DetectorTests.test_spent_zone_owner_survives_replay`
- 114–118 · `DetectorTests.test_ledger_persists_restart_and_account_isolation`
- 119–120 · `DetectorTests.test_confirmed_pivot_no_future`
- 121–124 · `DetectorTests.test_gap_minimum_and_closed_body_invalidation`
- 125–129 · `DetectorTests.test_utc_fixed_killzones`
- 130–133 · `DetectorTests.test_session_pool_only_after_full_window`
- 134–139 · `DetectorTests.test_smt_positive_inverse_and_right_window`
- 140–142 · `DetectorTests.test_suffix_and_inverse_mapping`
- 143–146 · `DetectorTests.test_config_additive`
- 147–154 · `DetectorTests.test_management_tp1_bos_and_hard_exit`
- 155–157 · `DetectorTests.test_management_pre_tp1_distal_only_closed`
- 160–205 · `ExecutionTests`
- 163–183 · `ExecutionTests.data`
- 184–185 · `ExecutionTests.select`
- 186–191 · `ExecutionTests.test_all_three_auto_entry_through_existing_sender`
- 192–192 · `ExecutionTests.test_short_new_model_auto`
- 193–193 · `ExecutionTests.test_60_percent_does_not_authorize`
- 194–195 · `ExecutionTests.test_offline_smt_blocks_auto`
- 196–196 · `ExecutionTests.change`
- 197–198 · `ExecutionTests.test_mandatory_filter_fails_before_send`
- 199–200 · `ExecutionTests.test_cross_model_spent_launch_and_restart`
- 201–202 · `ExecutionTests.test_old_scanner_cannot_authorize_new_model`
- 203–203 · `ExecutionTests.test_real_account_protection`
- 204–204 · `ExecutionTests.test_risk_and_quote_guard_retained`
- 205–205 · `ExecutionTests.test_actual_quote_discount_guard`

### test_institutional_htf.py

- 10–13 · `higher_bars`
- 16–20 · `with_htf`
- 22–50 · `HTFTests`
- 23–29 · `HTFTests.test_all_models_record_actual_h1_h4_fvg_mirrors`
- 30–33 · `HTFTests.test_daily_level_remains_line_not_fake_band`
- 34–38 · `HTFTests.test_no_location_blocks_local_only_ifvg_even_if_gate_passes`
- 39–43 · `HTFTests.test_tampered_or_old_context_cannot_authorize`
- 44–50 · `HTFTests.test_confirmed_high_low_source_and_future_exclusion`
- 52–63 · `HTFExecutionTests`
- 58–59 · `HTFExecutionTests.test_old_local_signal_never_sends`
- 60–61 · `HTFExecutionTests.test_context_missing_immediately_before_send`
- 62–63 · `HTFExecutionTests.test_actual_receipt_has_context_provenance`

### test_institutional_liquidity.py

- 21–28 · `source_fixture`
- 31–33 · `actual_card`
- 36–131 · `LiquidityAudit`
- 37–55 · `LiquidityAudit.test_all_three_use_real_1h_and_4h_sweeps_long_short`
- 56–61 · `LiquidityAudit.test_right_fractal_bars_not_yet_closed`
- 62–66 · `LiquidityAudit.test_source_future_taken_candle_does_not_repaint`
- 67–70 · `LiquidityAudit.test_already_taken_pool_removed_using_lower_frame_history`
- 71–79 · `LiquidityAudit.test_external_priority_only_when_actually_reclaimed`
- 80–86 · `LiquidityAudit.test_three_bar_spring_keeps_boundary_and_external_distinct`
- 87–92 · `LiquidityAudit.test_rmq_matches_brute_force_at_every_cutoff`
- 93–98 · `LiquidityAudit.test_watched_untouched_location_is_not_a_confirmation`
- 99–106 · `LiquidityAudit.test_opposing_htf_targets_are_real_and_causal`
- 107–108 · `LiquidityAudit.test_wyckoff_projection_not_fabricated_target`
- 109–114 · `LiquidityAudit.test_evidence_inequalities_and_missing_provenance_fail_closed`
- 115–116 · `LiquidityAudit.test_wyckoff_requires_its_own_range_boundary_even_with_external`
- 117–124 · `LiquidityAudit.test_strict_body_close_and_context_time_at_execution_boundary`
- 126–131 · `LiquidityAudit.test_mmbm_requires_location_at_actual_sweep`
- 134–145 · `ExecutionProvenanceTests`
- 140–141 · `ExecutionProvenanceTests.test_old_payload_without_sweep_source_cannot_send`
- 142–143 · `ExecutionProvenanceTests.test_new_evidence_disappears_at_presend`
- 144–145 · `ExecutionProvenanceTests.test_receipt_records_pool_and_wick_and_target`

### test_markets.py

- 11–12 · `info`
- 15–134 · `MarketProfilesTest`
- 16–26 · `MarketProfilesTest.test_all_fourteen_requested_markets`
- 28–38 · `MarketProfilesTest.test_metadata_and_suffixes_preserve_broker_identity`
- 40–51 · `MarketProfilesTest.test_unknown_names_are_not_substring_classified`
- 53–61 · `MarketProfilesTest.test_crypto_and_equity_review_policy`
- 63–82 · `MarketProfilesTest.test_overrides_validate_and_preserve_identity`
- 84–93 · `MarketProfilesTest.test_us_core_window_and_india_times_across_dst`
- 95–102 · `MarketProfilesTest.test_weekend_and_outside_core_are_only_schedule_references`
- 104–124 · `MarketProfilesTest.test_dependency_free_dst_fallback_matches_iana`
- 126–134 · `MarketProfilesTest.test_gold_desk_reference_has_local_and_ist_windows`

### test_scanner.py

- 34–42 · `FakeClock`
- 36–38 · `FakeClock.__init__`
- 40–42 · `FakeClock.advance`
- 45–61 · `symbol_info`
- 64–203 · `MultiMT5`
- 68–92 · `MultiMT5.__init__`
- 94–98 · `MultiMT5.initialize`
- 100–102 · `MultiMT5.shutdown`
- 104–107 · `MultiMT5.terminal_info`
- 109–111 · `MultiMT5.account_info`
- 113–114 · `MultiMT5.last_error`
- 116–118 · `MultiMT5.symbols_get`
- 120–122 · `MultiMT5.symbol_info`
- 124–130 · `MultiMT5.symbol_select`
- 132–140 · `MultiMT5.price`
- 142–155 · `MultiMT5.symbol_info_tick`
- 157–176 · `MultiMT5.history`
- 178–197 · `MultiMT5.copy_rates_from_pos`
- 199–203 · `MultiMT5.__getattr__`
- 206–442 · `ScannerTest`
- 207–216 · `ScannerTest.make_scanner`
- 218–245 · `ScannerTest.test_all_14_visible_markets_use_native_enums_and_completed_bars`
- 247–263 · `ScannerTest.test_quote_poll_does_not_redownload_history_and_rollover_is_incremental`
- 265–285 · `ScannerTest.test_auto_sync_add_remove_and_exact_custom_focus_selection`
- 287–304 · `ScannerTest.test_one_history_error_isolated_and_recovery_is_automatic`
- 306–316 · `ScannerTest.test_frozen_quote_becomes_stale_without_affecting_other_market`
- 318–327 · `ScannerTest.test_call_budget_loads_every_market_without_starvation`
- 329–339 · `ScannerTest.test_incremental_native_failure_still_consumes_request_budget`
- 341–352 · `ScannerTest.test_failed_preferred_symbol_cannot_starve_other_markets`
- 354–372 · `ScannerTest.test_changing_quotes_do_not_mask_stalled_higher_timeframe_history`
- 363–364 · `ScannerTest.test_changing_quotes_do_not_mask_stalled_higher_timeframe_history.stalled`
- 374–389 · `ScannerTest.test_invalid_settings_are_rejected_without_losing_previous_selection`
- 391–408 · `ScannerTest.test_catalog_change_after_valid_control_save_becomes_per_symbol_error`
- 411–442 · `ScannerTest.test_reconnect_baselines_existing_ready_setup_without_alert`
- 416–423 · `ScannerTest.test_reconnect_baselines_existing_ready_setup_without_alert.analysis`
- 445–533 · `LocalAPITest`
- 446–461 · `LocalAPITest.setUp`
- 463–468 · `LocalAPITest.tearDown`
- 470–480 · `LocalAPITest.request`
- 482–483 · `LocalAPITest.authorized`
- 485–494 · `LocalAPITest.test_selected_symbol_is_the_only_full_detail_payload`
- 496–513 · `LocalAPITest.test_settings_require_origin_and_token_and_save_atomically`
- 515–526 · `LocalAPITest.test_failed_persistence_does_not_apply_unsaved_settings`
- 528–533 · `LocalAPITest.test_unknown_setting_and_trade_endpoint_are_rejected`

### test_shadow.py

- 6–18 · `MT`
- 8–9 · `MT.__init__`
- 10–10 · `MT.account_info`
- 11–11 · `MT.terminal_info`
- 12–12 · `MT.positions_total`
- 13–13 · `MT.orders_total`
- 14–14 · `MT.symbol_info_tick`
- 15–15 · `MT.symbol_info`
- 16–16 · `MT.order_calc_profit`
- 17–17 · `MT.order_calc_margin`
- 18–18 · `MT.__getattr__`
- 19–24 · `fixture`
- 25–84 · `Tests`
- 26–27 · `Tests.setUp`
- 28–29 · `Tests.step`
- 30–30 · `Tests.blocked`
- 31–32 · `Tests.change`
- 33–34 · `Tests.test_long`
- 35–36 · `Tests.test_short`
- 37–38 · `Tests.test_volume`
- 39–39 · `Tests.test_minimum_lot`
- 40–40 · `Tests.test_cost_reserve`
- 41–41 · `Tests.test_margin`
- 42–43 · `Tests.test_lot_steps`
- 44–44 · `Tests.test_stop_distance`
- 45–45 · `Tests.test_conflict`
- 46–46 · `Tests.test_pullback`
- 47–47 · `Tests.test_context`
- 48–48 · `Tests.test_spread`
- 49–49 · `Tests.test_drift`
- 50–50 · `Tests.test_age`
- 51–51 · `Tests.test_feed`
- 52–52 · `Tests.test_quote`
- 53–54 · `Tests.test_account`
- 55–55 · `Tests.test_real`
- 56–56 · `Tests.test_review`
- 57–57 · `Tests.test_daily_limit`
- 58–58 · `Tests.test_real_positions`
- 59–59 · `Tests.test_real_orders`
- 60–61 · `Tests.test_one_position`
- 62–63 · `Tests.test_stop_and_duplicate`
- 64–65 · `Tests.test_target`
- 66–67 · `Tests.test_gap`
- 68–71 · `Tests.test_restart`
- 72–73 · `Tests.test_source_change`
- 74–76 · `Tests.test_source_midpoll`
- 77–78 · `Tests.test_history`
- 79–80 · `Tests.test_ist_day`
- 81–84 · `Tests.test_render`

### test_shadow_adaptive.py

- 8–87 · `AdaptiveTests`
- 9–10 · `AdaptiveTests.setUp`
- 11–14 · `AdaptiveTests.step`
- 15–17 · `AdaptiveTests.move`
- 18–22 · `AdaptiveTests.test_spread_only_review_can_pass`
- 23–27 · `AdaptiveTests.test_class_caps_are_different`
- 28–31 · `AdaptiveTests.test_ceiling_even_when_atr_high`
- 32–34 · `AdaptiveTests.test_unknown_atr_still_blocks`
- 35–37 · `AdaptiveTests.test_favorable_entry_beyond_10_percent`
- 38–40 · `AdaptiveTests.test_adverse_entry_still_blocks_rr`
- 41–44 · `AdaptiveTests.test_multi_blocker_diagnostics`
- 45–46 · `AdaptiveTests.test_stale_diagnosis_no_research`
- 47–49 · `AdaptiveTests.test_sync_retry_accepts_same_newer_signal`
- 50–52 · `AdaptiveTests.test_sync_retry_never_revives_expired`
- 53–56 · `AdaptiveTests.test_sync_retry_different_source_discarded`
- 57–59 · `AdaptiveTests.test_risk_rejected_research_tp`
- 60–61 · `AdaptiveTests.test_research_sl_uses_executable_exit`
- 62–63 · `AdaptiveTests.test_research_short_uses_ask`
- 64–65 · `AdaptiveTests.test_research_gap_is_uncertain`
- 66–67 · `AdaptiveTests.test_research_cached_tick_not_refreshing_seen`
- 68–69 · `AdaptiveTests.test_later_accepted_is_separate`
- 70–71 · `AdaptiveTests.test_research_duplicate_prevented`
- 72–73 · `AdaptiveTests.test_one_position_skip_research`
- 74–77 · `AdaptiveTests.test_old_ledger_migration_and_restart_uncertain`
- 78–81 · `AdaptiveTests.test_market_health_and_dashboard`
- 82–83 · `AdaptiveTests.test_spread_review_still_requires_full_checks`
- 84–85 · `AdaptiveTests.test_accepted_signal_not_reclassified_as_rejected_research`
- 86–87 · `AdaptiveTests.test_research_not_created_on_expired_or_invalid_levels`

### test_shadow_audit.py

- 7–53 · `AuditTests`
- 8–9 · `AuditTests.setUp`
- 10–12 · `AuditTests.step`
- 13–13 · `AuditTests.current`
- 14–17 · `AuditTests.test_expired_is_visible_not_executed`
- 18–24 · `AuditTests.test_forming_then_ready_then_expired`
- 25–26 · `AuditTests.test_duplicate_snapshots_do_not_spam_history`
- 27–28 · `AuditTests.test_review_is_observed_only`
- 29–30 · `AuditTests.test_ready_block_reason_matches_execution`
- 31–32 · `AuditTests.test_invalidated_is_not_executed`
- 33–34 · `AuditTests.test_below_attention_threshold`
- 35–36 · `AuditTests.test_unsupported_model_not_evaluated`
- 37–38 · `AuditTests.test_stale_observation_flag`
- 39–42 · `AuditTests.test_previous_ledger_migrates`
- 43–46 · `AuditTests.test_dashboard_displays_observation_and_history`
- 47–49 · `AuditTests.test_existing_ready_decision_is_recognized`
- 50–53 · `AuditTests.test_source_change_does_not_commit`

### test_shadow_compatibility.py

- 6–49 · `CompatibilityTests`
- 7–9 · `CompatibilityTests.setUp`
- 10–11 · `CompatibilityTests.run_poll`
- 12–16 · `CompatibilityTests.test_previous_scanner_supported`
- 17–20 · `CompatibilityTests.test_current_scanner_supported`
- 21–24 · `CompatibilityTests.test_one_click_scanner_supported`
- 25–30 · `CompatibilityTests.test_unverified_versions_rejected`
- 31–34 · `CompatibilityTests.test_unsupported_version_on_reread_rejected`
- 35–38 · `CompatibilityTests.test_wrong_account_still_rejected`
- 39–41 · `CompatibilityTests.test_non_demo_still_rejected`
- 42–45 · `CompatibilityTests.test_stale_state_still_rejected`
- 46–49 · `CompatibilityTests.test_expired_complete_still_not_eligible`

### test_shadow_context.py

- 7–73 · `ContextTests`
- 8–11 · `ContextTests.setUp`
- 12–14 · `ContextTests.step`
- 15–19 · `ContextTests.countertrend`
- 20–21 · `ContextTests.assert_block`
- 22–28 · `ContextTests.test_bullish_4h_bearish_1h_short_pullback`
- 29–30 · `ContextTests.test_bullish_4h_bullish_1h_short_scalp`
- 31–32 · `ContextTests.test_volume_countertrend`
- 33–34 · `ContextTests.test_bearish_4h_long_pullback`
- 35–36 · `ContextTests.test_other_review_is_not_eligible`
- 37–38 · `ContextTests.test_review_reason_without_opposed_4h`
- 39–40 · `ContextTests.test_manual_asset_review_guard`
- 41–42 · `ContextTests.test_missing_asset_review_guard`
- 43–44 · `ContextTests.test_spread_guard_after_direction_review`
- 45–46 · `ContextTests.test_stop_cap_guard_after_direction_review`
- 47–49 · `ContextTests.test_direction_restriction_after_direction_review`
- 50–51 · `ContextTests.test_risk_guard_after_direction_review`
- 52–53 · `ContextTests.test_expired_complete_never_eligible`
- 54–55 · `ContextTests.test_invalidated_never_eligible`
- 56–57 · `ContextTests.test_late_countertrend_blocked`
- 58–59 · `ContextTests.test_incomplete_countertrend_blocked`
- 60–61 · `ContextTests.test_position_limit_retained`
- 62–64 · `ContextTests.test_daily_limit_retained`
- 65–66 · `ContextTests.test_unknown_context_advisory`
- 67–69 · `ContextTests.test_closed_ledger_compatible`
- 70–73 · `ContextTests.test_render_context_fields`

### test_shadow_test_profile.py

- 12–97 · `DemoTestProfile`
- 13–18 · `DemoTestProfile.setUp`
- 19–22 · `DemoTestProfile.step`
- 23–26 · `DemoTestProfile.move`
- 27–31 · `DemoTestProfile.test_explicit_profile_does_not_mutate_config`
- 32–37 · `DemoTestProfile.test_base_config_cannot_enable_test_by_editing_json`
- 38–39 · `DemoTestProfile.test_other_server_rejected`
- 40–48 · `DemoTestProfile.test_wide_spread_and_min_lot_now_pass`
- 49–51 · `DemoTestProfile.test_spread_above_hard_cap_blocks`
- 52–54 · `DemoTestProfile.test_missing_atr_uses_verified_spread_test_only`
- 55–57 · `DemoTestProfile.test_cash_risk_hard_cap`
- 58–59 · `DemoTestProfile.test_margin_unchanged`
- 60–62 · `DemoTestProfile.test_stale_and_expired_remain_blocked`
- 63–67 · `DemoTestProfile.test_account_and_real_guard`
- 68–70 · `DemoTestProfile.test_rr_unchanged`
- 71–78 · `DemoTestProfile.test_separate_ledgers_and_switch_guard`
- 79–85 · `DemoTestProfile.test_lifecycle_open_tp_duplicate`
- 86–91 · `DemoTestProfile.test_lifecycle_sl_and_daily_limit`
- 92–97 · `DemoTestProfile.test_profile_dashboard_and_risk_label`

### test_strategy_execution.py

- 8–83 · `StrategyTests`
- 9–13 · `StrategyTests.setUp`
- 14–19 · `StrategyTests.data`
- 20–22 · `StrategyTests.plan`
- 23–31 · `StrategyTests.execute`
- 24–27 · `StrategyTests.execute.ask`
- 28–29 · `StrategyTests.execute.sleep`
- 32–34 · `StrategyTests.block`
- 35–36 · `StrategyTests.test_strategy_prices_not_synthetic`
- 37–37 · `StrategyTests.test_countertrend_allowed`
- 38–38 · `StrategyTests.test_spread_only_review_allowed`
- 39–39 · `StrategyTests.test_other_review_blocked`
- 40–40 · `StrategyTests.test_expired`
- 41–41 · `StrategyTests.test_incomplete`
- 42–42 · `StrategyTests.test_flip_blocked`
- 43–43 · `StrategyTests.test_old_signal`
- 44–44 · `StrategyTests.test_stale`
- 45–45 · `StrategyTests.test_adaptation`
- 46–46 · `StrategyTests.test_real_account`
- 47–47 · `StrategyTests.test_wrong_login`
- 48–48 · `StrategyTests.test_algo_off`
- 49–49 · `StrategyTests.test_existing_position`
- 50–50 · `StrategyTests.test_excessive_risk`
- 51–51 · `StrategyTests.test_excessive_spread`
- 52–52 · `StrategyTests.test_order_check`
- 53–55 · `StrategyTests.test_changed_sl_rejected`
- 56–56 · `StrategyTests.test_short`
- 57–57 · `StrategyTests.test_volume`
- 58–58 · `StrategyTests.test_cancel`
- 59–61 · `StrategyTests.test_full_lifecycle`
- 62–62 · `StrategyTests.test_duplicate_after_close`
- 63–63 · `StrategyTests.test_new_signal_after_close`
- 64–64 · `StrategyTests.test_unresolved_no_new_send`
- 65–65 · `StrategyTests.test_account_switch_on_confirm`
- 66–66 · `StrategyTests.test_source_switch_on_confirm`
- 67–67 · `StrategyTests.test_expire_on_confirm`
- 68–68 · `StrategyTests.test_unprotected_visible`
- 69–69 · `StrategyTests.test_wait_no_order`
- 70–72 · `StrategyTests.test_history_order_protection`
- 73–73 · `StrategyTests.test_real_account_report_blocked`
- 74–75 · `StrategyTests.test_shadow_open_blocks`
- 76–79 · `StrategyTests.test_daily_losses`
- 80–83 · `StrategyTests.unique_send`
- 81–82 · `StrategyTests.unique_send.send`

## Browser function and control index

All line numbers in this section refer to SMT_Trading_Journal.html. Each script has its own scope. Inline controls may share a line.

- L175 · dbDot, storageStatus, crumb, mobileStorage, clock, theme, exportBtn, importBtn, importFile

- L177 · heroKicker, heroTitle, heroDesc, heroContext

- L179 · performanceStrip, metrics

- L181 · live

- L183 · scanBridge, liveSound, liveNotify

- L184 · scanAccount, scanServer, scanAccountType, scanIdentityStatus

- L185 · scanCount, scanVisible, scanLive, scanForming, scanReady, scanReview

- L186 · scanScope, scanModeLabel

- L187 · scanMode, scanFocusLabel, scanFocus, scanApply, scanSync

- L188 · scanModeHelp

- L189 · scanCustomArea, scanSymbolSearch, scanSelectAll, scanSelectNone, scanCustomCount, scanCustomList

- L190 · scanSaveStatus

- L192 · institutionalControls, instModeLabel

- L193 · instMM, instIFVG, instWY, instBypass, instCrypto, instInversion, instWyckoff, instSMT, instM1

- L194 · instApply, instSettingsStatus

- L195 · scanHealth, scanWarning

- L197 · scanAttention

- L198 · attentionTitle, attentionCount

- L199 · earlyDeskStatus

- L200 · instManagement, attentionCards, attentionEmpty

- L203 · liveRefresh

- L204 · scanSearch, scanAsset, scanStage, scanOnlyLive

- L205 · scanRows

- L206 · scanResults

- L208 · scanDetail, liveDetailTag, liveDetailTitle, liveDetailMode

- L210 · livePair, liveState, liveAge, liveQuote, liveSpread, liveRV

- L211 · liveAsset, liveSession, liveProfileNote, liveSessionTimes

- L212 · liveClockNote, liveHistory

- L214 · liveBias

- L215 · liveContext, contextHeadline, contextSummary, contextEvidence, contextWarnings

- L218 · sgOpenLibrary, livePromoted, liveModels

- L219 · liveAlertsPanel, liveAlertHealth, liveAlerts

- L221 · chartPlaceholder

- L222 · liveChartPanel, liveChartTitle, liveTF, liveZones, liveInstitutional, livePriorZones, liveFVG, liveBreaks, liveZoomOut, liveZoomIn, liveReset, liveAutoScale, liveExpand, liveChartSurface, liveChart, livePriceScale, liveScaleState, liveChartHelp, liveHover

- L225 · gate

- L226 · plannerContextWarning

- L227 · useBias, gPair, gSession

- L228 · daily, h4, h1, m15, m5, m1

- L229 · directionCard, primaryBias, primaryNote, holdCard, holdingTitle, holdingNote

- L230 · matrix

- L231 · gDir, holding, model, courseContext, phase, execRow, execTF, phaseAdvice, rangeTool, rangeHigh, rangeLow, rangeResult, selectedContext

- L232 · counterRow, counterAck

- L234 · entryTitle, sgPlannerGuide, modelDescription, rules, thesis, modelSource, openCourse

- L235 · gEntry, gSL, gTP, gRisk, gRR, target3, exitAdvice, costRow, costChecked, safetySummary, openMarket, readiness, readinessRing, score, gateBadge, meterFill, checkCount, gateReason, send, resetGate

- L236 · market, marketRadar

- L238 · marketRadarTitle

- L239 · radarIst, radarDate

- L242 · radarVolCard, radarVol, radarBars, radarVolNote

- L243 · radarActive, radarWatch, radarUse

- L244 · radarNext, radarCountdown, radarNextAt

- L246 · radarClocks

- L247 · radarDetails

- L252 · radarTimeline

- L254 · radarOverlap

- L255 · radarGc, radarGcNote

- L259 · radarEvents

- L266 · marketContext, sessionChecked, newsChecked, marketNotes, marketCheckStatus, marketToPlanner

- L267 · plan, courseCard, savePlan, maxRisk, maxLoss, minRR, core, gold, riskRules, smc

- L268 · journal, formTitle, newTrade, tradeForm

- L269 · jPair, jSession, jStrategy, journalLevelHint, uploads, saveTrade, editState

- L270 · resultCount, search, fPair, fOutcome, fSession, fGrade, fStrategy, tradeRows, prevPage, pageInfo, nextPage

- L271 · analytics, equityCoverage, equity, chartTip, outcomeRing, outcomeTotal, outcomeLegend, sessionsTable, gradesTable, strategyAnalyticsFilter, strategyTable

- L274 · chartDialog

- L275 · lightbox, imageTitle, zoomOut, zoomFit, zoomIn, closeLightbox, imageScroll, largeImage, toast

- L279 · $

- L290 · institutionalModel

- L295 · notice

- L296 · report

- L297 · options

- L299 · validInstrument

- L300 · registerInstrumentPairs

- L306 · checks

- L308 · openDB

- L309 · txDone

- L310 · readDB

- L311 · write

- L312 · reload

- L313 · action

- L314 · tab

- L316 · rr

- L318 · biasGuide

- L319 · side

- L320 · other

- L321 · n

- L347 · isCourse

- L348 · courseGuide

- L366 · plannerGuide

- L367 · gradeFor

- L368 · modelRequirements

- L373 · rrRule

- L374 · modelRiskCap

- L375 · modelLossCap

- L376 · fxPip

- L377 · rangeCheck

- L378 · updateModelUI

- L380 · renderRules

- L382 · resetEntry

- L383 · resetMarket

- L384 · marketSafety

- L392 · gateUpdate

- L409 · resetGate

- L410 · useBias

- L412 · target3

- L413 · openMarket, marketToPlanner, openCourse

- L415 · send

- L416 · showPlan

- L417 · validPlan

- L418 · savePlan

- L419 · discardOK

- L420 · calcForm

- L428 · resetForm

- L429 · newTrade

- L430 · setPhoto

- L432 · renderPhoto

- L433 · renderPhotos

- L435 · journalNumber

- L436 · validateTrade

- L459 · editTrade

- L460 · removeTrade

- L461 · addCell, btn

- L462 · renderJournal

- L463 · prevPage, nextPage

- L464 · openImage, largeImage

- L465 · fitImage

- L466 · applyZoom, zoomFit, zoomIn, zoomOut, closeLightbox, lightbox

- L467 · closedTrades

- L468 · stats

- L476 · renderMetrics

- L479 · breakdown

- L494 · drawChart

- L496 · renderStrategyAnalytics, tag

- L497 · strategyAnalyticsFilter

- L498 · renderAll

- L499 · blobToData

- L500 · dataToBlob

- L501 · exportBtn

- L502 · importBtn, importFile

- L504 · visualIcon

- L506 · updateHero

- L507 · paintGate

- L508 · pillCell

- L509 · renderOutcomes

- L511 · theme

- L512 · loadTheme

- L514 · clockTick

- L520 · smtSessionEngine

- L540 · formatter

- L541 · parts

- L542 · dayStart

- L543 · dateParts

- L544 · weekday

- L545 · epoch

- L546 · hm

- L547 · tz

- L548 · dateLabel

- L549 · range

- L551 · schedule

- L561 · inside

- L562 · gcStatus

- L567 · compute

- L570 · has

- L590 · make

- L591 · countdown

- L592 · dayTime

- L593 · buildTimeline

- L596 · drawClocks

- L599 · drawEvents

- L604 · tick

- L625 · validBar

- L626 · select

- L658 · distance

- L676 · progress

- L684 · eligible

- L685 · collect

- L692 · fallback

- L722 · keepWarning

- L723 · context

- L731 · warnings

- L736 · $L

- L739 · stageColor

- L740 · node

- L744 · price

- L745 · connectedNow

- L746 · sourceId

- L747 · verifiedSource

- L748 · identityReady

- L749 · current

- L750 · marketFresh

- L751 · fresh

- L752 · rawTime

- L753 · summary

- L754 · modelsOf

- L755 · assetOf

- L756 · leading

- L757 · scopeSignature

- L758 · catalog

- L764 · optionLabel

- L765 · drawScopeList

- L775 · updateScopeVisibility

- L776 · syncScope

- L787 · post

- L792 · applyScope

- L799 · contextText

- L800 · warningBlock

- L812 · demoDesk

- L813 · matchingOffer

- L814 · validOffer

- L815 · renderEarlyStatus

- L831 · sendEarly

- L838 · modelAlignment

- L845 · earlyBlock

- L858 · trend

- L867 · modelCard

- L872 · openGuide

- L894 · renderAttention

- L902 · renderContext

- L913 · renderConnection

- L923 · resetSourceViews

- L936 · renderBoard

- L940 · stageCount

- L949 · add

- L961 · renderInstitutionalSettings

- L963 · instApply

- L964 · render

- L992 · transfer

- L1006 · beep

- L1007 · visibleAlerts

- L1016 · newAlerts

- L1017 · chooseMarket

- L1018 · poll

- L1034 · scanMode, scanFocus

- L1035 · scanSymbolSearch, scanSelectAll, scanSelectNone, scanApply

- L1036 · scanSync

- L1038 · liveSound

- L1039 · liveNotify

- L1040 · liveRefresh, livePair, liveTF

- L1044 · clamp

- L1045 · scaleLimits

- L1054 · finishChartGesture

- L1059 · resetPriceScale

- L1060 · scaledRange

- L1065 · updateChartScale

- L1077 · chartPoint

- L1083 · chartRegion

- L1088 · startChartGesture

- L1096 · moveChartGesture

- L1123 · endChartGesture

- L1124 · stepPriceScale

- L1129 · restoreChartPanel

- L1138 · closeExpandedChart

- L1143 · openExpandedChart

- L1156 · liveExpand

- L1157 · liveAutoScale

- L1171 · zoom

- L1172 · liveZoomIn, liveZoomOut

- L1173 · liveReset

- L1185 · resizeChart

- L1189 · draw

- L1212 · textWidth

- L1215 · at

- L1220 · zone

- L1238 · contextLine

- L1250 · volume

- L1266 · strategyGuide

- L1268 · sgTitle, sgSubtitle, sgClose

- L1269 · sgModel, sgExampleTab, sgMarketTab

- L1272 · sgExamplePanel

- L1274 · sgExampleLabel, sgLong, sgShort, sgChart

- L1275 · sgStepCount, sgStepTitle, sgStepText

- L1276 · sgProgress, sgReset, sgPrev, sgNext

- L1277 · sgFailure

- L1278 · sgSteps

- L1280 · sgTrigger, sgInvalidation

- L1281 · sgLimits

- L1283 · sgMarketPanel

- L1284 · sgMarketTitle, sgCaptured, sgSnapshotStatus, sgRefreshSnapshot, sgExportSnapshot

- L1285 · sgMarketEmpty

- L1286 · sgMarketContent, sgContext, sgMarketWarnings

- L1287 · sgShiftPanel, sgShiftTitle, sgShiftThreshold, sgShiftLastClose, sgShiftReason, sgShiftTime, sgChartMarketLabel, sgMarketTF, sgMarketZoomIn, sgMarketZoomOut, sgMarketChart, sgMarketChartNote, sgLocationTitle, sgNextWait, sgAlignmentNote, sgLevels, sgEvidence, sgSnapshotExplanation

- L1438 · esc

- L1439 · bar

- L1440 · p

- L1526 · render

- L1533 · mirror

- L1538 · x

- L1539 · candleWidth

- L1541 · text

- L1542 · line

- L1543 · round

- L1544 · label

- L1567 · zone

- L1585 · candles

- L1595 · levels

- L1613 · valueToY

- L1622 · marks

- L1669 · copy

- L1670 · esc

- L1671 · finite

- L1672 · make

- L1681 · isInstitutionalGuide

- L1685 · side

- L1686 · definition

- L1687 · zoneName

- L1688 · price

- L1689 · clock

- L1690 · rawTime

- L1691 · explainShift

- L1709 · diagnosticPayload

- L1711 · pick

- L1716 · capture

- L1717 · setSnapshot

- L1718 · open

- L1727 · close

- L1734 · invalidateSource

- L1735 · tabs

- L1740 · render

- L1755 · renderMarket

- L1782 · add

- L1813 · marketSVG

- L1829 · addRef

- L1834 · y

- L1835 · at

- L1836 · line

- L1837 · text

- L1838 · sg-live-svg-title, sg-live-svg-desc, sg-live-clip

- L1862 · changeStep

- L1906 · tokens

- L1919 · decorateText

- L1937 · decorate

- L1946 · updateSelections

- L1956 · observe

- L1961 · refresh

## Documentation, test fixtures and stored state

- EXECUTION_READINESS.txt:1–33 · AURORA EXECUTION READINESS / STAGE 02
- README.txt:1–1019 · AURORA 3.1.8 - ALERT RELIABILITY
- README_AUTO_DEMO.txt:1–115 · AURORA 4.3.1 - UNATTENDED STRATEGY DEMO EXECUTION
- README_DEMO_EXECUTION.txt:1–90 · AURORA 4.1.0 &#124; STAGE 04 - ONE SUPERVISED ELEFIN DEMO ORDER
- README_HTF_CONTEXT_UPDATE.txt:1–75 · AURORA 3.2.0 / EXECUTOR 4.4.0 - HTF CONTEXT PATCH
- README_INSTITUTIONAL_UPDATE.txt:1–173 · AURORA 3.2.0 / UNIFIED DEMO EXECUTOR 4.4.0
- README_ONE_CLICK.txt:1–68 · AURORA 3.1.9 / 4.3.2 - ONE-CLICK DEMO TRADING DESK
- README_REVERSAL_LIQUIDITY_AUDIT.txt:1–214 · AURORA 3.2.0 / UNIFIED DEMO EXECUTOR 4.4.0
- README_SHADOW.txt:1–57 · AURORA 4.0 - STAGE 03 SHADOW EXECUTION
- README_SHADOW_UPDATE.txt:1–67 · AURORA SHADOW 4.0.5 - DEMO PIPELINE TEST PROFILE
- README_STRATEGY_ALIGNMENT_UPDATE.txt:1–43 · AURORA 3.1.9 / AUTO EXECUTION 4.3.4 - STRATEGY-SPECIFIC ALIGNMENT
- README_STRATEGY_EXECUTION.txt:1–96 · AURORA 4.2.0 &#124; SUPERVISED STRATEGY EXECUTION &#124; ELEFIN DEMO ONLY
- requirements.txt:1–1 · MetaTrader5
- SHADOW_SELF_TEST.txt:1–118 · test_account (test_shadow.Tests.test_account) ... ok

- config.json and shadow_config.json supply scan and shadow defaults. BUILD_INFO files are release evidence. requirements.txt lists MetaTrader5 without a version pin.
- checks/ui_fixture.json holds a scanner-shaped UI test snapshot. The CJS suite uses mock DOM/controller and diagram checks. It cannot establish real IndexedDB or broker behavior.
- demo_execution contains a technical attempt and a report. strategy_execution contains the strategy attempt, supervised and automatic reports and the early desk heartbeat. These are sensitive historical snapshots, never valid startup authorization.
- institutional_state contains separate owner maps. The two shadow directories each contain a ledger, status and HTML view for a different profile. SHADOW_SELF_TEST.txt is captured test output. No separate broker tick archive was identified.
- Runtime state must be copied only under an approved migration plan with account and source matching. Never absorb old execution receipts as new Jarvis orders.

## File register

Relative to the specified source. The SHA-256 column allows a fresh comparison before any later port. Runtime names with opaque hashes are retained for exact traceability.

|Path|Bytes|Evidence|SHA-256|
|---|---:|---|---|
|__pycache__/aurora.cpython-314.pyc|83926|Bytecode header and bytes only · matching source timestamp/size|aec656519af5773ddd53c74d3e0393884622a290ede871167f9770b0588708ab|
|__pycache__/aurora_auto_demo.cpython-314.pyc|43776|Bytecode header and bytes only · matching source timestamp/size|1bbb4b85f6561fc14e0f6e95464151a78850f6848b1937c075aafe2c0499e632|
|__pycache__/aurora_demo_execution.cpython-314.pyc|51267|Bytecode header and bytes only · matching source timestamp/size|b59f1755dce838aaa316a0b66a36675adc8186f4e99a950160471fa3d78bc888|
|__pycache__/aurora_early_execution.cpython-314.pyc|11784|Bytecode header and bytes only · matching source timestamp/size|ee29165dbcfc50308d386957706f5ea6b68ee9abf30697957fe63365e2245704|
|__pycache__/aurora_shadow.cpython-314.pyc|97046|Bytecode header and bytes only · matching source timestamp/size|b8127a8b3360a00e7d658576ebcf8ec2bfd8a1432fa4f9e760c332afac6007bd|
|__pycache__/aurora_shadow_feed.cpython-314.pyc|7437|Bytecode header and bytes only · matching source timestamp/size|f9275f33736ace511c02e0081e7824465f2197e274ffe203d712826a2421ff98|
|__pycache__/aurora_strategy_execution.cpython-314.pyc|32521|Bytecode header and bytes only · matching source timestamp/size|36ca834775f14ffc6210ffef37d602b6c0bec77ecc17b7af6d8b94327c016f4a|
|__pycache__/early_desk.cpython-314.pyc|19501|Bytecode header and bytes only · matching source timestamp/size|4d37def0d9d5a3dbe8fc00fd814c5e4bd3aad3d10eb55471c57f59378407f10e|
|__pycache__/engine.cpython-314.pyc|47495|Bytecode header and bytes only · matching source timestamp/size|b24acd0d391ac647232f7326bf37776213ae4553f87744f4c7d8b8b810f3fee4|
|__pycache__/institutional_adapter.cpython-314.pyc|10626|Bytecode header and bytes only · matching source timestamp/size|59ae8213c8254ff17e566a890a1c8310c97d9623133c258fdf2c84580dcd78d7|
|__pycache__/institutional_engine.cpython-314.pyc|59168|Bytecode header and bytes only · matching source timestamp/size|5f413af3ed6246515036683305f7120458adca68fe424c10ac39e354c5bcf5f7|
|__pycache__/institutional_management.cpython-314.pyc|6346|Bytecode header and bytes only · matching source timestamp/size|3fe12942c827f1a8381d3ed62b0ee2051f0e6841a36fce3ba315e7030bbee7ae|
|__pycache__/institutional_strategies.cpython-314.pyc|61607|Bytecode header and bytes only · matching source timestamp/size|35d1be4a6653b8ff8b0747d1d3d4593379025fd677a5ba8adc1c6148410b26b4|
|__pycache__/market_context.cpython-314.pyc|26134|Bytecode header and bytes only · matching source timestamp/size|e2006e3eb7ebea0bbfeb32721deb8f4f1f6cde4338de733dc5dfc625844c97d2|
|__pycache__/markets.cpython-314.pyc|19610|Bytecode header and bytes only · matching source timestamp/size|d35a574f57cd44d0972131f5d5244356587bab6bd5faef7aa77d494393bc2fb6|
|__pycache__/strategy_alignment.cpython-314.pyc|5515|Bytecode header and bytes only · matching source timestamp/size|63cb6848b8d62f9127c5e4d53142dcfde514988afd73b5855e94185cb26b0eca|
|__pycache__/test_alignment.cpython-314.pyc|23446|Bytecode header and bytes only · matching source timestamp/size|ee5ebbafa11c9fbc688d3f6694c996c3b82c2a4401d5ead50cc4e1681abac34a|
|__pycache__/test_asset_engine.cpython-314.pyc|11608|Bytecode header and bytes only · matching source timestamp/size|14df889ae16d680eb85840a1f5cd0048b1d93ccc1c78c0fe71030e0e06423271|
|__pycache__/test_auto_demo.cpython-314.pyc|49504|Bytecode header and bytes only · matching source timestamp/size|3c49b51b88ba9817c8b8d6c84878f7d53ff5c6f829ecce91b40ce1406914c88c|
|__pycache__/test_demo_execution.cpython-314.pyc|30325|Bytecode header and bytes only · matching source timestamp/size|d9f9de1a71c2e49a11323f160fa1111cf32db281debeebb62474e7fac1e29a07|
|__pycache__/test_early_desk.cpython-314.pyc|40348|Bytecode header and bytes only · matching source timestamp/size|835d8589f590d9781659c2ff73fb9ab679a1d81d8f11813fb963095c450aa2f2|
|__pycache__/test_engine.cpython-314.pyc|14964|Bytecode header and bytes only · matching source timestamp/size|d7fb22b349c891dc15250d172a56240bb7298214df330b410078621e9df34942|
|__pycache__/test_institutional.cpython-314.pyc|43548|Bytecode header and bytes only · matching source timestamp/size|0bbbe8308368c8aa1615ccbee39822f42b558e73f0e18c77eb3308dfb6cfd7f0|
|__pycache__/test_institutional_htf.cpython-314.pyc|12893|Bytecode header and bytes only · matching source timestamp/size|7e89d35d2aeb31e29db56c5e8bf60d52a8223901a5abe469b92313193fd88563|
|__pycache__/test_institutional_liquidity.cpython-314.pyc|26310|Bytecode header and bytes only · matching source timestamp/size|59bda87ceafb44ee42962919bd0008f21f3e3426a06ef4aee701bafafae80040|
|__pycache__/test_shadow.cpython-314.pyc|22144|Bytecode header and bytes only · matching source timestamp/size|ecb7c0ab8866e41c19da85776c680751e2473315f90602502abd7a32f9777139|
|__pycache__/test_shadow_adaptive.cpython-314.pyc|27797|Bytecode header and bytes only · matching source timestamp/size|064ade7130b2e76206584ed9f8934f931515a22e6d95577a2550a743c3c4f4f3|
|__pycache__/test_shadow_audit.cpython-314.pyc|13770|Bytecode header and bytes only · matching source timestamp/size|7c23de66008af052edd9a4d8b2914ef0527600d3c2a1d2277dbba9189426ad65|
|__pycache__/test_shadow_compatibility.cpython-314.pyc|6067|Bytecode header and bytes only · different source timestamp/size|0b7d23015a996af98f384b9aa33473b647c8153d035cd51cb8ec63bd00a211be|
|__pycache__/test_shadow_context.cpython-314.pyc|17509|Bytecode header and bytes only · matching source timestamp/size|1a5cbc3df05d012990277f531b5551753912cfa7aed72a86461f85c31558a469|
|__pycache__/test_shadow_test_profile.cpython-314.pyc|16931|Bytecode header and bytes only · matching source timestamp/size|503591667488926b33fee4e518523f1d9d4816148216e0790060ace2fda07be4|
|__pycache__/test_strategy_execution.cpython-314.pyc|24541|Bytecode header and bytes only · matching source timestamp/size|451fdecd5d00a2c8caf53d8295540e875f7cdf582cc355ec7bae9b3063768400|
|aurora.py|52892|977 lines · parsed Python|4390e00382de0719467a5a799b7755db00f1af8489117256bd3a817d9135c584|
|aurora_auto_demo.py|28653|430 lines · parsed Python|ce9aa1f9c3a95f79419d161f900010d118aa18ebc53f6ad7b678c6af5eb6dadf|
|aurora_demo_execution.py|27265|470 lines · parsed Python|8454b331aba6d4965c59ba3d68572f13c5f7c3df9ab5cde0d7eceb82f49d580b|
|aurora_early_execution.py|6134|83 lines · parsed Python|cec2c9f074f73d93b2672a5f7e742a661e4a8e98a10795696d8f216b329c2ff9|
|aurora_execution_check.py|12345|233 lines · parsed Python|c8b450e17caae236acff90033b7663267f4ca13fcc00cf000135304852c8e54a|
|aurora_shadow.py|48078|594 lines · parsed Python|1889c00479f5155740a12ca4dae8c679b685753be89b38e13427d0788a65daee|
|aurora_shadow_feed.py|3869|94 lines · parsed Python|df455bd3affa327245e69899b4acb2fda1c50ffc75fa06c93f02a6a77256c7c6|
|aurora_strategy_execution.py|18912|294 lines · parsed Python|e3ad96b20ee3ef233b8a3d0c32caa34372bdb7b845f25510be036a13e684a836|
|BUILD_INFO.json|2938|46 lines · 7 top-level entries|874956e80ff1d8c5d76c2ecb6290b9af40e3307448394db682b13a83c1434638|
|BUILD_INFO_REVERSAL_LIQUIDITY.json|2625|43 lines · 7 top-level entries|f78dd9e4c176e070f208d9ef181e18756cb5d6f92ceb9b23112c39b6602136ac|
|CHECK_AUTO_DEMO.bat|400|11 lines|e76c57d6bf93f112d8073db954e2b6dae210ec4593ab894434d44d17650d10fc|
|CHECK_DEMO_EXECUTION.bat|303|11 lines|612dbabaab63c2278c2571738465c922ad32b37b8a024d0aa962d714e010cc32|
|CHECK_DEMO_ORDER.bat|132|5 lines|755975f2d4554a6fdeed8bf7ddddd56bcf10f1dbe53280d8dfbdd4ddc8ac0044|
|CHECK_EXECUTION.bat|200|10 lines|3af1990c731126b713938bf8cf8df20141ae885edfb2a9749cb2511bed9f36e5|
|CHECK_MT5_FEED.bat|199|10 lines|bc836bfdc2a3a0d0c6544dca5f7c908b3844ab81fb0dc3d8c3259d73b13a8685|
|CHECK_SHADOW_TEST.bat|454|12 lines|27a7d4f8d6af014517b5a953727328b909c94f685fea4a17d089ae2315d085c6|
|CHECK_STRATEGY_EXECUTION.bat|310|11 lines|57c53733537b149d0a8bcffc92394c299246c813f3868148a83977df5336e045|
|CHECK_STRATEGY_ORDER.bat|138|5 lines|c3347c7a1760c58dd21c87ddf7a3fd7e1d613df72e1e02d903dc20d310f526d3|
|checks/guide_dom.cjs|7467|61 lines|907b44e589ae00960859ea2c1851a95cb2be29008fdeb86e29c5758fd877adba|
|checks/test_account_connection.cjs|16410|147 lines|c2dff9e90373d1002ea2d067d737adfba00ab9cd473229d01da43a7b42f58752|
|checks/test_alignment_ui.cjs|3797|37 lines|22d32bc3c0a8bab314523a423accebe14693684945c3edfc139c1c90a8fe3996|
|checks/test_chart_controls.cjs|29386|264 lines|aaf1f7580827f19c88aa44195aecf67e17e6878f148011817aee009e453af469|
|checks/test_chart_zones.cjs|5439|62 lines|bbe548f2de315ac3288b2aa38d00ab07e135e2898d1f9802f5ab080797caa9b3|
|checks/test_choch_guidance.cjs|9064|86 lines|a63b99e0332ca0314ee99657e177fe9babf2b1abf00ee4dbf2c4f581b32a86ba|
|checks/test_context_ui.cjs|19950|186 lines|dedd3dbec4d20df6824a42e5959ebf97d7498b995c0b4b3d47969e75d27371b4|
|checks/test_guide_atlas.cjs|5895|89 lines|5dfc4b375004f7164a76dc6587642f3432fbaf965d8e710270eafeeb40d4ac52|
|checks/test_guides.cjs|11342|104 lines|f650792e966488ae55481acbb3dfca12b55d5f436cf34a0649541a7a5ee54777|
|checks/test_journal_optional.cjs|22829|297 lines|7c4fe6724f42ef860fd36914eada50bfa336a4eec6483c2a03b40c0d394ef247|
|checks/test_signal_emphasis.cjs|10993|120 lines|bb7df9ef5044e81ce388f29707d7c8bfc2b17c7df7acf6d5a9416ad4b6e7b0e5|
|checks/test_ui.cjs|10255|69 lines|07d57d9d9cd55d3decdcb2daa3c430f09cafc30e809cc492841da36d98e3d554|
|checks/ui_fixture.json|1375339|1 lines · 12 top-level entries · version, status, mode, worker_age, server_time, csrf_token, scanner, catalog, symbols, selected_symbol, alerts, con|f1c912a1f5e73f6778c270a658936eb88075aff66ad6384377f30cb89a984f03|
|config.json|389|16 lines · 14 top-level entries|fa61928281287049a9659dbeda05207ef719c7b2539e6224c27462fd29b6b95f|
|demo_execution/DEMO_ATTEMPT.json|1216|49 lines · 10 top-level entries · version, tag, magic, account, terminal_id, attempt_epoch, attempt_ist, plan, send_state, send_result|4de18ac4d3162eac92fb4a741688a044e88edaf5ab8e130af14397cfe2b76987|
|demo_execution/DEMO_EXECUTION_REPORT.json|2680|102 lines · 18 top-level entries · version, stage, asof_ist, demo_account_ending, server, automatic_trading, actual_demo_order_possible, planned_risk_|2bc396bc5fbf7bd085f19fde4ed6d9e6eea5ba0eccc76310d05f13b35df5ff89|
|diagnose_mt5.py|8470|149 lines · parsed Python|76ebf5303d5fe4ae5941b1e6b2e63301cfc8e931eddc84c55955ad8989a53f57|
|early_desk.py|9751|172 lines · parsed Python|52e216d6c36b2287a74b092cb9e1ca0443a289f32e90dcef1f8786d3317733c3|
|engine.py|24086|334 lines · parsed Python|e82d93e0851730622ac4fd958670ca240f88ac107f2bb18062ac6776da3bb480|
|EXECUTION_READINESS.txt|3153|33 lines|b1b6b2e5da6c6e8ff98e213a6004d36154409f94718e99861acf14ac09de01b0|
|institutional_adapter.py|5778|89 lines · parsed Python|fc3419e81bd047a8c83d6725048f0b6780533a74b27732f3a511124730ad9d3f|
|institutional_engine.py|25517|419 lines · parsed Python|4cc3c036bbcaff55c732217ee9e0b7bb04cf9ecdc490de76dfe72ee9bd654c27|
|institutional_management.py|3500|47 lines · parsed Python|46fae1cd1cbc07b863449220aa49894a49363a5f669c0fe4603f9bc58f74fd5d|
|institutional_state/spent_1dc4c4c34e56295ebb0a2dc5b80dff205828752edd3a0dc8a298aa16341d41be.json|68|1 lines · 2 top-level entries · version, owners|0b1253baa4ca126237dff60d8f8e69c0b2beb9834ff9c97831d7abb6849c8a56|
|institutional_state/spent_ebaa687541813f169dcee59006550b25a11a212a9281c265784a2182f879927a.json|198|1 lines · 2 top-level entries · version, owners|d478a5dc6c041f2064bff2a0ddbbf577a7136545d4793d7d06da8865b077ac2b|
|institutional_strategies.py|30389|427 lines · parsed Python|83e8f71eb149d0b1591d4c4f9d0e00ba0870bebd5f22e4d7eb9e3e35fc9bd1c1|
|market_context.py|16311|287 lines · parsed Python|5d39005f74158b4eea5046b1c2cf52d7679e2a07afa06bad65f8ea05c9d5ed85|
|markets.py|15034|283 lines · parsed Python|c8b6eaadb5984a810e083a4677afbc6c6d36ee8d86b884a432e8b9239c021dc9|
|README.txt|58463|1019 lines|5e3489fa19862081b4368839561e1ad7efe61994dac6fc358375905d64638120|
|README_AUTO_DEMO.txt|7788|115 lines|07d908ecafe455c9cee95f8edc6d50ad9f95258d3b610aa9be6b446ca3ff9ee7|
|README_DEMO_EXECUTION.txt|6087|90 lines|e123ab6f04e1d5f19d371be785b807570abec6d16f3bd41df775144ad70c042b|
|README_HTF_CONTEXT_UPDATE.txt|4667|75 lines|a492a38246a5073ee6be98f25145e4ae8c42a19e196aa041d776f58a882b50aa|
|README_INSTITUTIONAL_UPDATE.txt|12018|173 lines|6460cc339882bede46ff1c13b4390c9fdd59f478e2a5411eb821b3c658c52b7f|
|README_ONE_CLICK.txt|4335|68 lines|b15f60f370f5e269a8978ac0b0fa480908c5521d9cfdb020dc91a4bdb43dcbfc|
|README_REVERSAL_LIQUIDITY_AUDIT.txt|14806|214 lines|d5012a2174a19f599384b4db8932b847ca2f8a1f9236f91077e7b3bd17f48d22|
|README_SHADOW.txt|3381|57 lines|fb29dc7192d18cf04df5e750451854ec2201b06d53a967432e4a4c938b2ecaba|
|README_SHADOW_UPDATE.txt|4089|67 lines|c4cbed4f2c007bd6b527f9b53f06275591fc7152247bdcbd871d136edce69a99|
|README_STRATEGY_ALIGNMENT_UPDATE.txt|2431|43 lines|fec39014e0583ce6ede7a0c1c3d025a062ae4e93185d3706af399242c04be645|
|README_STRATEGY_EXECUTION.txt|6472|96 lines|cc4d9d9c50c741bb161d9bcad6df30319e3a61636268a3a4eac96c38bbde9a0d|
|requirements.txt|12|1 lines|171665f06b748f0158d196380fe672bfd639e800959ce50e50365b1994726960|
|shadow_config.json|211|10 lines · 8 top-level entries|b5020a8de16cf70d4fbf90897e0e36b86aca403de7971883e2895c483739b9c3|
|shadow_research/monitor.lock|9|Read/parse exception|—|
|shadow_research/SHADOW_DASHBOARD.html|32889|1 lines|95a28ff292876739fc2d653bf7fdc8cb6808dff51bbedc397688210d23ab0b0f|
|shadow_research/SHADOW_LEDGER.json|249958|6425 lines · 13 top-level entries · version, account, profile, position, closed, consumed, halt, last_poll, source, events, last_decisions, setup_histo|dddeeb5b56daf8937eab77a8c32214aee677e995194a2fb90d4a8e76a7fe77ea|
|shadow_research/SHADOW_STATUS.json|125704|3071 lines · 12 top-level entries · asof_ist, status, halt, position, closed, daily_losses, decisions, recent_decision_history, shadow_version, context|8c7c90bdfcc932c93392f81ef7b57147a21c18aef10218d088df8823259e74be|
|shadow_research_test/SHADOW_DASHBOARD.html|13829|1 lines|9771f45e9c74d28518e73b49923373119e159b5b2b37e5294c4c3bf2a50c15c8|
|shadow_research_test/SHADOW_LEDGER.json|7507|192 lines · 15 top-level entries · version, account, profile, position, closed, consumed, halt, last_poll, source, events, last_decisions, setup_histo|db5ae4df8b32b7648e5b049a2b29652b4a8c1f5d3559216b3f3bdf395ccc9e71|
|shadow_research_test/SHADOW_STATUS.json|15823|426 lines · 17 top-level entries · asof_ist, status, halt, position, closed, daily_losses, decisions, recent_decision_history, shadow_version, context|58005a656f8900ab9f56d31061ed42624b02056ab2710ce6e70fde0310724efc|
|SHADOW_SELF_TEST.txt|11382|118 lines|c6d1a33992c990a44b553c61bfe9022ebfd0efd840e22c84b0fc024d46dad15c|
|SMT_Trading_Journal.html|376926|1996 lines|770b625ee2b6ca347b77e7989b3d28b2e8899a30bf1359c0ad1ec300c5cd7ef9|
|START_AURORA.bat|432|17 lines|3cb936b9af85ea42010543839c8f40eef0d550478273adafa23a147e0d36fa9f|
|START_AUTO_DEMO.bat|368|7 lines|6071848f9e054627b3d79745471f583d2872f45a735a3b478847c844decca657|
|START_DEMO_ORDER.bat|130|5 lines|893b47d098c52ef60c2445dff118ff87243e202f466e0e59cf78c6736fe6bdc4|
|START_SHADOW.bat|58|4 lines|2135a7b366e4169f12901bedc4fbf2cf86e2f860b6436fe0a88c1fbe9568a1ef|
|START_SHADOW_TEST.bat|70|4 lines|ef977b8fe1879f3e2113b32c2da518cf42ed7e657e6797362d1d2d3b3c642800|
|START_STRATEGY_DEMO.bat|145|5 lines|a83751804645ade5f894773174a5dceac89335cea2888b07e91474e05b819d11|
|strategy_alignment.py|3889|77 lines · parsed Python|1a796e7f7d2ee9fcb32cc2aab8c0023d2596828d201d7bcb66e6a52c137e068f|
|strategy_execution/attempt_fa6a54af6c6e2e8b2afbacbc00d687d1ac184e6cca6c2781b83495562db7f1c8.json|5005|176 lines · 17 top-level entries · version, policy, execution_mode, session_id, entry_kind, tag, magic, account, terminal_id, attempt_epoch, attempt_i|86d9c83e3c33e29f40d7cc4cf1b00240b4aac4158c97cd06f05f5882f44faaab|
|strategy_execution/AUTO_DEMO_REPORT.json|6611|195 lines · 40 top-level entries · version, stage, policy, asof_ist, session_id, status, error, demo_account_ending, server, demo_only, automatic_trad|a63e09281d849f14ce0b9cbb0d4f0eb4bff056ec4f129760fb57f3c104f602d7|
|strategy_execution/EARLY_DESK_STATE.json|414|1 lines · 12 top-level entries · version, session, account, source_id, heartbeat, status, accepting, offers, valid, blocked, feedback, management|a8953d1db9073066245d84b54d12962fa4c5aa6738fdef0f2885578fd7874914|
|strategy_execution/STRATEGY_EXECUTION_REPORT.json|494|17 lines · 15 top-level entries · version, stage, policy, asof_ist, demo_account_ending, server, automatic_trading, demo_only, minimum_lot, risk_cap_|425d02163ded50d0f2e67eaf91322e2e47c9a31a823b63bd85d878faed7dcae8|
|test_account_switch.py|15790|319 lines · parsed Python|7af1ff92eeb091bfb5a8d3ffb7f2a01b4a9e20b66e239e67ac513c770c9b3af3|
|test_alert_reliability.py|4128|75 lines · parsed Python|1da14c88a8245d41003229ee609b9b0341ef05165b172d1b442b556957ccffa4|
|test_alignment.py|9530|204 lines · parsed Python|52e30bba6d1981f78560738fc2c1660e87f7b942055d99924027436fa4ab9656|
|test_asset_engine.py|6538|130 lines · parsed Python|6cdbb25b2261efe750db2035ee0dde5f6883a9a4fc36c3a66105f0eec05f1dcf|
|test_auto_demo.py|17692|272 lines · parsed Python|6bc3909cf22cfb12a556ec9e0a4ce462f40580db41c76b9fbec13af994671f13|
|test_bridge.py|3558|73 lines · parsed Python|434dada450167e9b7a764e92dff3a7c8c20680f738f2b415120c30629db69de5|
|test_context.py|17503|338 lines · parsed Python|757947370683cf73b42642aebe08ea94539d6d1d6832dce23f8aa6eaf817609b|
|test_demo_execution.py|11036|153 lines · parsed Python|d91e33cae773c7023ca7651529c50308a35eef717e10eeeeef49898412d6cd61|
|test_diagnose_mt5.py|3837|75 lines · parsed Python|69b83b3c9482b98af2444fb45ea9528163dc8afd55835ec479ff8e003f63e0db|
|test_early_desk.py|14323|208 lines · parsed Python|a96b7c944752f61780d8628e47ca1d5d192a83ca6cc1931312e30720a33bab0b|
|test_engine.py|5491|70 lines · parsed Python|a3873c3760434dc1190ce0052d8a7c911214112369de0835a8406cb05571a5ae|
|test_execution_check.py|3733|65 lines · parsed Python|0153430d8c30c6262472f7dd52201dc912598f23e8ab44e61dda96c2e5b48b9e|
|test_institutional.py|17960|207 lines · parsed Python|29cfa6553dc1122bc9aab061ea4b5b9b5e8b249dd210187192f44e6783a5044a|
|test_institutional_htf.py|4768|63 lines · parsed Python|c9e0fede92932ea7d54f3e5317d51c8e610b879f03a05720ef2288487f5720fc|
|test_institutional_liquidity.py|11119|147 lines · parsed Python|6edd97e5cec9dd0669c2ce52bce10a6d9efbcbf200dc1f3afea9264b3bb40684|
|test_markets.py|7611|138 lines · parsed Python|7a62653d265052cd7f1febfb8f09ab76198f6c71a07bac3687d760acbd06907a|
|test_scanner.py|24872|537 lines · parsed Python|4cfae7f4a530d1a45aabfae3f6a7b8134a9e0597368b7a1626e54445589ee4d0|
|test_shadow.py|7247|85 lines · parsed Python|c61a3fe4aa48e8752ffa0fbd7be717ff1b5a4abbd9e75fab44db15ac1e2b963f|
|test_shadow_adaptive.py|9114|89 lines · parsed Python|58a1af3f33ae08bec6f131d8685d000142d49ec6867b84b40cd6b3268171ef5b|
|test_shadow_audit.py|5001|55 lines · parsed Python|9dbdf3e4bd957fd8acfd168fc74be4b544119d8fbdced06bd73a190302ddd29a|
|test_shadow_compatibility.py|2481|51 lines · parsed Python|2b71941f01dde80932081523b2819f848464468a823fb044c5d002080e242204|
|test_shadow_context.py|6510|74 lines · parsed Python|5657ed115c228672db4df2b9a3b5a3d623456901420422ba9c36d936653c111f|
|test_shadow_test_profile.py|6288|99 lines · parsed Python|bf58e179fe1bf6965345771b8763d882bf7579c2e9231d2ff4334b405ad068d7|
|test_strategy_execution.py|7679|84 lines · parsed Python|ab69995e5556af9bda36943121639cd0a39ff1ea06fb3f7493a966012510b0f4|
