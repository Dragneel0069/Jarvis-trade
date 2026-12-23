# Feature parity

Each ID corresponds to the source location and function index in [AUDIT.md](AUDIT.md). Done indicates implemented with offline regression coverage. Partial identifies an incomplete path or a test gap. Live acceptance is separate. A test mapping identifies the closest regression suite, not a claim of exhaustive coverage.

| ID | Feature | Target implementation | Test | Status |
|---|---|---|---|---|
|F001|Scanner initialization, command line, loopback HTTP, browser launch|core/aurora.py + app.py|core/test_scanner.py|Partial|
|F002|Configuration validation, mode fields, atomic updates|core/aurora.py + app.py|core/test_scanner.py|Done|
|F003|History packing, native timeframe selection and retryable read errors|core/aurora.py + app.py|core/test_scanner.py|Done|
|F004|Per-frame update scheduling, bar revision and reconciliation|core/aurora.py + app.py|core/test_scanner.py|Done|
|F005|Account and terminal verification, source changes, reset, shutdown|core/aurora.py + app.py|core/test_account_switch.py|Done|
|F006|Catalog refresh, focus, custom and Market Watch universes, runtime allocation|core/aurora.py + app.py|core/test_scanner.py|Done|
|F007|Quotes, observed age, spread and delayed-feed status|core/aurora.py + app.py|core/test_scanner.py|Done|
|F008|Polling, task priorities, request budget, cache reuse, status counters|core/aurora.py + app.py|core/test_scanner.py|Done|
|F009|Snapshot publishing, stale worker masking, selected-symbol details|core/aurora.py + app.py|core/test_scanner.py|Done|
|F010|Local page, state, settings, sync, early execute, host/origin/token checks|core/aurora.py + app.py|core/test_scanner.py|Done|
|F011|Model transitions, recovery suppression, attention and optional sound|core/aurora.py + app.py|core/test_alert_reliability.py|Done|
|F012|Symbol metadata, prefixes/suffixes, FX/crypto/equity heuristics, manual overrides|core/markets.py|core/test_markets.py|Done|
|F013|Reference sessions, local clocks, DST and IST fallback|core/markets.py|core/test_markets.py|Done|
|F014|Range, signed body, ATR, strict close and sweep|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F015|Pivots, protected levels, structural events, impulse origins and dealing range|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F016|Remaining gaps, edge and overlap helpers|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F017|Signal stage, reference levels, price and age checks, provisional evidence|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F018|Personal five-star|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F019|Simplified 15m|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F020|4H / 15m three-step|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F021|Flip + Sweep review proxy|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F022|Volume continuation|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F023|Frame reuse, tick activity, spread and trade-mode downgrades|core/engine.py|core/test_engine.py + tests/test_parity.py|Done|
|F024|Context volatility, zone registry, origin and lifecycle|core/market_context.py|core/test_context.py + tests/test_parity.py|Done|
|F025|Structure and candidate warnings, location, priority, transition messages|core/market_context.py|core/test_context.py + tests/test_parity.py|Done|
|F026|Model-specific direction gates and legacy REVIEW interpretation|core/strategy_alignment.py|core/test_alignment.py + tests/test_parity.py|Done|
|F027|Reversal settings, strict pivots, oriented candles, gaps and displacement OBs|core/institutional_engine.py|core/test_institutional.py + tests/test_parity.py|Done|
|F028|Broker offset, fixed sessions and completed prior broker day|core/institutional_engine.py|core/test_institutional_liquidity.py + tests/test_parity.py|Done|
|F029|External and internal liquidity, prior wick consumption, pool ordering|core/institutional_engine.py|core/test_institutional_liquidity.py + tests/test_parity.py|Done|
|F030|Single and multi-bar reclaim, evidence and provenance validation|core/institutional_engine.py|core/test_institutional_liquidity.py + tests/test_parity.py|Done|
|F031|HTF touches, invalidation, context and watch levels|core/institutional_engine.py|core/test_institutional_liquidity.py + tests/test_parity.py|Done|
|F032|Gate score, atomic ownership and exact execution evidence|core/institutional_engine.py|core/test_institutional_htf.py + tests/test_parity.py|Done|
|F033|SMT mapping, inverse handling, synchronized confirmation|core/institutional_engine.py|core/test_institutional_htf.py + tests/test_parity.py|Done|
|F034|Reversal plan, expiry and cancellation|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F035|Market Maker Buy/Sell and consolidation|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F036|Internal and external targets and projections|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F037|Sweep + inversion / breaker|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F038|Wyckoff Spring / UTAD, reclaim or LPS and SMT|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F039|Historical reconstruction, claim ordering, best card, live repricing|core/institutional_strategies.py|core/test_institutional.py + tests/test_parity.py|Done|
|F040|Persistent symbol ledger, cached twin data, time budget and plan stability|core/institutional_adapter.py|core/test_institutional.py|Done|
|F041|Verified-fill advisory TP1, breakeven, trailing and hard exits|core/institutional_management.py|core/test_institutional.py + tests/test_integration.py|Done|
|F042|Terminal diagnosis and report|core/diagnose_mt5.py + diagnostics.py|core/test_diagnose_mt5.py + tests/test_integration.py|Done|
|F043|Readiness probe, scanner identity and symbol contract checks|core/aurora_execution_check.py + diagnostics.py|core/test_execution_check.py + tests/test_integration.py|Partial|
|F044|Independent shadow transport, redirect and account guards|core/aurora_shadow_feed.py + runtime.py|core/test_shadow.py + tests/test_integration.py|Partial|
|F045|Standard and pipeline test profiles, budgets and mutual exclusion|core/aurora_shadow.py + runtime.py|core/test_shadow.py + tests/test_integration.py|Done|
|F046|Snapshot, candidate order, synchronized executable quote and evidence|core/aurora_shadow.py + runtime.py|core/test_shadow.py + tests/test_integration.py|Done|
|F047|Adaptive cost gate, contract rounding, cash and margin sizing|core/aurora_shadow.py + runtime.py|core/test_shadow_adaptive.py + tests/test_integration.py|Done|
|F048|Counterfactual research observations and summaries|core/aurora_shadow.py + runtime.py|core/test_shadow_audit.py + tests/test_integration.py|Done|
|F049|Ledger compatibility, daily losses, setup history, virtual fills and halts|core/aurora_shadow.py + runtime.py|core/test_shadow_compatibility.py + tests/test_integration.py|Done|
|F050|Shadow diagnostics, HTML and status reports|core/aurora_shadow.py + runtime.py|core/test_shadow.py + tests/test_integration.py|Done|
|F051|Technical demo configuration, exclusive lock, latch, feed and terminal guard|core/aurora_demo_execution.py + runtime.py + safety.py|core/test_demo_execution.py + tests/test_integration.py + tests/test_safety.py|Done|
|F052|Technical test only, synthetic prices and order check|core/aurora_demo_execution.py + runtime.py + safety.py|core/test_demo_execution.py + tests/test_integration.py + tests/test_safety.py|Done|
|F053|Single-send boundary, matching, reconciliation, report and supervised confirmation|core/aurora_demo_execution.py + runtime.py + safety.py|core/test_demo_execution.py + tests/test_integration.py + tests/test_safety.py|Partial|
|F054|Strategy profile, signal and setup IDs, institutional markers|core/aurora_strategy_execution.py + runtime.py|core/test_strategy_execution.py + tests/test_integration.py|Done|
|F055|Strategy ticket and contract revalidation|core/aurora_strategy_execution.py + runtime.py + safety.py|core/test_strategy_execution.py + tests/test_integration.py + tests/test_safety.py|Done|
|F056|Previous receipts, protection history and supervised strategy session|core/aurora_strategy_execution.py + runtime.py|core/test_strategy_execution.py + tests/test_integration.py|Partial|
|F057|One-click candidate matching, public offers, queue, consumption and cancellation|core/early_desk.py + runtime.py|core/test_early_desk.py + tests/test_integration.py|Done|
|F058|Early provisional evidence, current prices, stop and click rechecks|core/aurora_early_execution.py + runtime.py|core/test_early_desk.py + tests/test_integration.py|Done|
|F059|Unattended permissions, exposure, daily losses and reporting|core/aurora_auto_demo.py + runtime.py + safety.py|core/test_auto_demo.py + tests/test_integration.py + tests/test_safety.py|Partial|
|F060|Automatic alignment, manual exception, session loop, attempt latch and monitoring|core/aurora_auto_demo.py + runtime.py + safety.py|core/test_auto_demo.py + tests/test_integration.py + tests/test_safety.py|Partial|
|F061|Six workspaces, navigation, theme, clocks and storage status|core/SMT_Trading_Journal.html + app.py|core/checks/test_ui.cjs + tests/test_dashboard.py|Done|
|F062|Ten planner presets including manual retest and range, editable plan|core/SMT_Trading_Journal.html + app.py|core/checks/test_ui.cjs + tests/test_dashboard.py|Done|
|F063|Bias matrix, holding, acknowledgements, grade, RR, risk, news and session checks|core/SMT_Trading_Journal.html + app.py|core/checks/test_ui.cjs + tests/test_dashboard.py|Done|
|F064|Planner transfer, optional trade fields, strategy tags, edit and deletion|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Done|
|F065|IndexedDB stores, instrument persistence and transactions|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Done|
|F066|Before/after files, drop, paste, previews, full resolution and zoom|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Partial|
|F067|Journal filtering, search, ordering, pages and thumbnails|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Done|
|F068|Coverage, results, strategy/session/grade analytics and recorded equity|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Done|
|F069|JSON export, embedded screenshots, validation and confirmed replacement restore|core/SMT_Trading_Journal.html + app.py|core/checks/test_journal_optional.cjs + tests/test_dashboard.py|Partial|
|F070|Market radar, session guidance and local-time display|core/SMT_Trading_Journal.html + app.py|core/checks/test_ui.cjs + tests/test_dashboard.py|Done|
|F071|Attention, account status, scan controls, sorting and live transfer|core/SMT_Trading_Journal.html + app.py|core/checks/test_account_connection.cjs + tests/test_dashboard.py|Done|
|F072|Chart navigation, scaling, structural overlays, direction guidance and management|core/SMT_Trading_Journal.html + app.py|core/checks/test_chart_controls.cjs + tests/test_dashboard.py|Done|
|F073|Illustrated long/short setup and invalidation guides, step controls|core/SMT_Trading_Journal.html + app.py|core/checks/test_guide_atlas.cjs + tests/test_dashboard.py|Done|
|F074|Windows entry · CHECK_AUTO_DEMO.bat|verify.py|core/test_auto_demo.py|Done|
|F075|Windows entry · CHECK_DEMO_EXECUTION.bat|verify.py|core/test_demo_execution.py|Done|
|F076|Windows entry · CHECK_DEMO_ORDER.bat|app.py + runtime.py|tests/test_integration.py|Done|
|F077|Windows entry · CHECK_EXECUTION.bat|diagnostics.py|core/test_execution_check.py|Partial|
|F078|Windows entry · CHECK_MT5_FEED.bat|diagnostics.py|tests/test_integration.py|Done|
|F079|Windows entry · CHECK_SHADOW_TEST.bat|verify.py|core/test_shadow.py|Done|
|F080|Windows entry · CHECK_STRATEGY_EXECUTION.bat|verify.py|core/test_strategy_execution.py|Done|
|F081|Windows entry · CHECK_STRATEGY_ORDER.bat|app.py + runtime.py|tests/test_integration.py|Done|
|F082|Windows entry · START_AURORA.bat|install.ps1|tests/test_integration.py|Partial|
|F083|Windows entry · START_AURORA.bat|Start.bat|tests/test_dashboard.py|Partial|
|F084|Windows entry · START_AUTO_DEMO.bat|runtime.py|tests/test_session.py|Partial|
|F085|Windows entry · START_DEMO_ORDER.bat|runtime.py|tests/test_integration.py|Partial|
|F086|Windows entry · START_SHADOW.bat|runtime.py|tests/test_integration.py|Partial|
|F087|Windows entry · START_SHADOW_TEST.bat|runtime.py|tests/test_integration.py|Partial|
|F088|Windows entry · START_STRATEGY_DEMO.bat|runtime.py|tests/test_integration.py|Partial|
|F089|Offline regression suite · test_account_switch.py|core/test_account_switch.py|core/test_account_switch.py|Done|
|F090|Offline regression suite · test_alert_reliability.py|core/test_alert_reliability.py|core/test_alert_reliability.py|Done|
|F091|Offline regression suite · test_alignment.py|core/test_alignment.py|core/test_alignment.py|Done|
|F092|Offline regression suite · test_asset_engine.py|core/test_asset_engine.py|core/test_asset_engine.py|Done|
|F093|Offline regression suite · test_auto_demo.py|core/test_auto_demo.py|core/test_auto_demo.py|Done|
|F094|Offline regression suite · test_bridge.py|core/test_bridge.py|core/test_bridge.py|Done|
|F095|Offline regression suite · test_context.py|core/test_context.py|core/test_context.py|Done|
|F096|Offline regression suite · test_demo_execution.py|core/test_demo_execution.py|core/test_demo_execution.py|Done|
|F097|Offline regression suite · test_diagnose_mt5.py|core/test_diagnose_mt5.py|core/test_diagnose_mt5.py|Done|
|F098|Offline regression suite · test_early_desk.py|core/test_early_desk.py|core/test_early_desk.py|Done|
|F099|Offline regression suite · test_engine.py|core/test_engine.py|core/test_engine.py|Done|
|F100|Offline regression suite · test_execution_check.py|core/test_execution_check.py|core/test_execution_check.py|Done|
|F101|Offline regression suite · test_institutional.py|core/test_institutional.py|core/test_institutional.py|Done|
|F102|Offline regression suite · test_institutional_htf.py|core/test_institutional_htf.py|core/test_institutional_htf.py|Done|
|F103|Offline regression suite · test_institutional_liquidity.py|core/test_institutional_liquidity.py|core/test_institutional_liquidity.py|Done|
|F104|Offline regression suite · test_markets.py|core/test_markets.py|core/test_markets.py|Done|
|F105|Offline regression suite · test_scanner.py|core/test_scanner.py|core/test_scanner.py|Done|
|F106|Offline regression suite · test_shadow.py|core/test_shadow.py|core/test_shadow.py|Done|
|F107|Offline regression suite · test_shadow_adaptive.py|core/test_shadow_adaptive.py|core/test_shadow_adaptive.py|Done|
|F108|Offline regression suite · test_shadow_audit.py|core/test_shadow_audit.py|core/test_shadow_audit.py|Done|
|F109|Offline regression suite · test_shadow_compatibility.py|core/test_shadow_compatibility.py|core/test_shadow_compatibility.py|Done|
|F110|Offline regression suite · test_shadow_context.py|core/test_shadow_context.py|core/test_shadow_context.py|Done|
|F111|Offline regression suite · test_shadow_test_profile.py|core/test_shadow_test_profile.py|core/test_shadow_test_profile.py|Done|
|F112|Offline regression suite · test_strategy_execution.py|core/test_strategy_execution.py|core/test_strategy_execution.py|Done|
|F113|Browser harness · guide_dom|core/checks/guide_dom.cjs|core/checks/test_guides.cjs|Done|
|F114|Controller regression · test_account_connection|core/checks/test_account_connection.cjs|core/checks/test_account_connection.cjs|Done|
|F115|Controller regression · test_alignment_ui|core/checks/test_alignment_ui.cjs|core/checks/test_alignment_ui.cjs|Done|
|F116|Controller regression · test_chart_controls|core/checks/test_chart_controls.cjs|core/checks/test_chart_controls.cjs|Done|
|F117|Controller regression · test_chart_zones|core/checks/test_chart_zones.cjs|core/checks/test_chart_zones.cjs|Done|
|F118|Controller regression · test_choch_guidance|core/checks/test_choch_guidance.cjs|core/checks/test_choch_guidance.cjs|Done|
|F119|Controller regression · test_context_ui|core/checks/test_context_ui.cjs|core/checks/test_context_ui.cjs|Done|
|F120|Controller regression · test_guide_atlas|core/checks/test_guide_atlas.cjs|core/checks/test_guide_atlas.cjs|Done|
|F121|Controller regression · test_guides|core/checks/test_guides.cjs|core/checks/test_guides.cjs|Done|
|F122|Controller regression · test_journal_optional|core/checks/test_journal_optional.cjs|core/checks/test_journal_optional.cjs|Done|
|F123|Controller regression · test_signal_emphasis|core/checks/test_signal_emphasis.cjs|core/checks/test_signal_emphasis.cjs|Done|
|F124|Controller regression · test_ui|core/checks/test_ui.cjs|core/checks/test_ui.cjs|Done|

## Scope of partial items

- F001 and F082–F088 use the new Windows installer, mode settings and dashboard instead of independent execution scripts. Windows sign-in, actual reboot, broker lifecycle and supervised clicks on the terminal remain untested.
- F043 and F077 use diagnostics.py. Feed reporting was exercised against a synthetic terminal. Demo calculation probes still require a live terminal for acceptance.
- F044 replaces the independent HTTP shadow transport with a verified in-process feed. A transient price or freshness mismatch can request one new snapshot in-cycle. HTML and status JSON are kept in the account directory.
- F053, F056, F059 and F060 use SQLite intents, broker reconciliation and dashboard events. Demo order, strategy and automatic reports are regenerated under the account directory. Verify the new command workflow, broker fills and manual click timing before acceptance.
- F066 and F069 retain original browser screenshot and replacement-restore code. Full resolution file handling and cross-profile restore have not been exercised end to end.

## Additions

The new dashboard in web/ and app.py has Chrome coverage in tests/test_dashboard.py. Session, storage, backup creation and restart checks are in tests/test_session.py and tests/test_integration.py. The gateway and management switches are covered by tests/test_safety.py. Pairing, Windows supervision and live broker behavior still require acceptance. See [VERIFICATION.md](VERIFICATION.md).
