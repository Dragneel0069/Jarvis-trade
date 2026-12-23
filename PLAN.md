# Trading_jarvis | Proposed build and approval gates

> Phase 1 was approved. This document records the source and initial proposal. The later two-mode execution approval, broker minimum lot, two distinct REAL symbols, 2.5% individual and aggregate margin rules and advisory management defaults supersede earlier options. See [README.md](README.md) and [DEPLOYMENT.md](DEPLOYMENT.md).

**Status — Phase 1 only.** This document proposes future work. No Jarvis runtime, database, shortcut, dependency environment or order gateway has been created. The next stage requires explicit approval. No permission is requested to send a broker order.

## 1. Decisions to carry forward

- Keep the specified Aurora directory read-only. Baseline by source digest, with volatile state classified separately. Record changes to stable inputs before continuing. Do not use sibling strategy code to fill gaps.
- Port the frozen strategy with its module boundaries and original arithmetic first. Improve architecture around the calculations. Renaming internals or improving an indicator before equivalence would make a discrepancy harder to isolate.
- Keep all eight scanner models, the five confirmed automatic families, manual exceptions, early routes, planner-only presets, technical probe, shadow profiles and reporting modes distinct. Retain current eligibility, time windows, comparison operators, candidate order and risk baselines. No strategy selection by a language model.
- Keep the original advisory management behavior for compatibility. Provide automatic monitoring, initial broker SL/TP and reconciliation. Automatic partials, amendments or early closes change trade outcomes. Design separate, disabled intervention policies only after the relevant decisions are approved. Do not silently turn a warning into a broker action.
- The newer vault reference was left unspecified. Use the current version 1 journal for compatibility and add the requested vault independently. If a reference path is later designated, first compare schema, tags, import semantics, image handling and offline behavior.
- Resolve D1–D12 in AUDIT.md as a decision record. Preserve the observed OB/inversion branch, optional session score and model-specific REVIEW paths until a separate rule change is approved. Keep their regression fixtures even after any future change.

## 2. Component boundaries

|Proposed location|Responsibility|Evidence to retain|
|---|---|---|
|src/jarvis/bootstrap, config|One Windows command, validated settings, single-instance lock, localhost binding, safe startup|Version, non-secret settings hash, startup mode|
|src/jarvis/feeds|MT5 read adapter, identity, native frame caches, catalog, reconnect, freshness|Source generation, timestamps, input revisions, symbol contract|
|src/jarvis/strategy/aurora|Source-equivalent modules for structure, context, markets, alignment, institutional engines and advisory management|Source digests, candidate keys, stage, checks, owner and target provenance|
|src/jarvis/strategy/runtime|Shared orchestration for live, shadow, historical replay and dry-run|Input sequence, clocks, profile, frozen quote, deterministic ordering|
|src/jarvis/execution|Ticket builders for each route, broker preflight, explicit demo guard, receipts and reconciliation|Intent ID, quote and plan, policy decision, broker result and uncertainty|
|src/jarvis/storage|SQLite migrations, transactions, event ledger, projection tables, local file vault|Immutable events, indexed IDs, checksums, restore points|
|src/jarvis/web|Local API, dashboard, compatibility importer and screenshot viewer|Last safe snapshot, stale indicators, current mode and local user actions|
|src/jarvis/replay and analytics|Historical adapters, differential comparisons, reports and outcome coverage|Dataset manifest, replay limits, mismatches and excluded data|
|tests/oracle, tests/parity, tests/unit, tests/browser|Isolated original, deterministic fixtures, fault injection and user journeys|Per-symbol evidence, trace identifiers and exact commands|

**Data flow.** One feed owner serializes terminal reads. A snapshot carries unchanged native bars, twin revisions, source identity, metadata, clocks and quotes. Both live and replay invoke the same strategy functions. A decision ledger captures observations and the selected route before execution. One serialized broker writer processes explicit authorized intents. Reports, the dashboard and any optional summarizer consume read-only projections. Retain the scanner's ordering and time budgets even when dashboard requests arrive concurrently.

## 3. Mandatory safety envelope

1. Start and restart in dry-run. A feed connection, restored UI, command-line default, environment variable or old receipt cannot arm demo. Require a fresh explicit user action displaying the verified masked account, terminal, mode and session expiry. Disarm on account/source change, disconnection, failed reconciliation or emergency stop.
2. Keep credentials and expected account identity in a target-local ignored .env. Commit only blank placeholders in .env.example. Prefer an already authenticated terminal. Redact secrets in exceptions, reports, browser payloads, fixtures and logs. Never copy an account-bound config or raw attempt into version control.
3. Provide one gateway for every placement, modification, cancellation, partial and close. Re-read account_info immediately before each write. Require a valid trade_mode exactly equal to ACCOUNT_TRADE_MODE_DEMO, matching expected account, server, terminal and connected state. Reject missing constants, malformed results, unknown modes, contests, real accounts and permission failures. Log refusal with masked IDs. No override, including manual and recovery routes. Serialize terminal access and re-read identity after calls. If the identity changes during a terminal call, quarantine the result and reconcile. A process check and an external terminal action are not an atomic operation.
4. Reserve magic 1700000401 for Jarvis after checking local collisions. The observed Aurora generators use 40000000 through 1039999999 inclusive (aurora_demo_execution.py:402, aurora_strategy_execution.py:223, aurora_auto_demo.py:305,372,386). Use a separate intent tag. Before arming, require exclusive writer ownership across both applications. An existing independent Aurora sender was observed through changing status files during this audit. Keep Jarvis disarmed wherever exclusive ownership cannot be established. Never stop Aurora implicitly. Never adopt, close or modify another system's position based on symbol or magic alone.
5. Keep the manual kill switch available even if the web server is unavailable. Provide a local stop command and a persistent stop flag checked again at the writer. Stop queued and new operations, keep observation alive and show unresolved exposure. Do not implicitly flatten or remove broker protection. Require explicit acknowledgement to rearm. Any later authorized emergency close still requires a fresh demo check.
6. Existing Aurora caps stay mandatory in their original routes. Any additional daily monetary loss, position count, portfolio or cost limit starts in log-only mode. Store the shadow decision separately from the real decision. Enabling any behavior-changing policy requires visible opt-in, an audit event and separate test evidence. A kill switch, demo guard and dry-run are mandatory exceptions to optional filtering.
7. Do not expose an order endpoint that accepts arbitrary browser prices, size or side. Accept only server-issued short-lived offers tied to exact evidence and user action. Validate host, origin, anti-forgery token, content type, sizes and expiry. Bind only to loopback and never reuse Aurora's state directory.

### Recovery and idempotency

Use a local single-writer lock and unique database constraints keyed by environment, configured account, broker symbol, strategy identity, direction, setup, event and action. Preserve the source's distinct signal and owner checks. A raw quote refresh is not a new setup.

|State|Durable action|Restart behavior|
|---|---|---|
|Observed / rejected|Record snapshot, checks and reason|No send|
|Prepared|Persist reference, evidence and policy versions|Invalidate stale proposals|
|Attempted or unknown|Commit latch before the call, with correlation fields|Never automatically retry an ambiguous write|
|Broker response|Append redacted response and causal event|Verify orders, fills, linked deals and exposure|
|Open protected|Store independently verified levels, lots and risk|Resume observation while remaining disarmed|
|Closed verified|Record net linked cash flows, matched volume, costs and observation day|Rebuild counters once|
|Uncertain or mixed ownership|Freeze new writes and surface discrepancy|Require explicit reconciliation evidence before release|

Test process termination immediately before and after the latch, broker call, response persistence, partial fill and close observation. A timeout can conceal a successful send. Prefer a missed trade over a duplicate. Do not claim exactly-once broker execution when the external system has no atomic transaction with local storage.

## 4. Dashboard, journal and vault

- Show a constant mode and health strip with source, masked identity, last quote, data age, scanner heartbeat, connection state, exposure, daily counters and kill switch. Distinguish stale data, market-session guidance and verified trading permission.
- Provide a sortable symbol table with timeframe biases, active idea, pattern stage, completed and missing checks, alignment, spread, live bid/ask, entry/SL/TP, positions, floating and recorded P/L. Open a detail pane with the chart, sweep origin, HTF location, twin state, target provenance, chronological blockers, offers, broker protection and separately labelled advisory trail. Keep the original chart controls, theme, guide atlas and keyboard behavior.
- Emit append-only events for every signal transition, preview, rejection, authorization, send attempt, response, fill, modification, close and reconciliation. Store UTC, broker timestamp, IST reporting date, source generation, price/volume, decision reasons, bar references, context, contract and effective settings. Separate actual broker, dry-run, simulated and imported manual results.
- Retain before/after original images and zoom. Store immutable image bytes by digest under the target, with size and MIME validation, safe paths and transactional metadata. Add searchable notes, daily summaries, trade reviews, strategy and session tags, links to trades, dates and attachments. Use local full-text search, with a simple indexed fallback. No external AI service required.
- Preserve the legacy browser stores, optional fields, unknown properties, instrument names, screenshots and JSON v1 round trip. A changed port is a different browser origin. Use an explicit export/import workflow, preview duplicates, snapshot before a replacement restore, verify count and attachment hashes and provide rollback. Do not silently merge two origins or overwrite a current journal.
- Show performance by symbol, session, setup and mode with sample size, coverage, realized P/L, drawdown, expectancy and costs. Keep unknown outcomes and unrecorded manual fields visible. Backtest reports must state data gaps and distinguish sampled exits from broker-confirmed results.

## 5. Proof and staged delivery

|Stage after approval|Work|Required gate before moving on|
|---|---|---|
|A. Freeze|Recheck stable hashes. Create an isolated oracle copy inside target, excluding operational credentials, attempts and latches. Recreate synthetic, isolated state. Pin interpreter, packages, local clocks and fixtures.|Run the copied Python and JS suites, record exact baseline failures separately and prove no source writes. No live order access in oracle.|
|B. Strategy parity|Port the unchanged calculations, scanner lifecycle, settings and alerts. Inject recorded reads, time and native contract responses at boundaries.|Differential equality for every symbol, decision and profile. No tuning to match aggregate results.|
|C. Storage and dry-run|Event store, paper tickets, crash recovery, guard, kill switch and simulated broker.|Unit and fault-injection suites prove refusal paths, no duplication, authorization isolation and log redaction.|
|D. Interface|Restore UI functions, browser compatibility, journal, vault and attribution.|Real browser tests in isolated profiles for controls, chart, filters, imports, vault, recovery and console/runtime errors.|
|E. Demo integration|Connect verified demo read-only first. Support supervised and unattended paths behind explicit arming.|No order as part of installation or routine tests. Record broker behavior as untested until an explicitly authorized demo exercise.|
|F. Packaging|Windows README, requirements.txt, .env.example, ignored secrets, one-command startup, diagnostics and FEATURE_PARITY.md.|Clean target setup, repeat launch, port conflict, offline startup, reconnect and complete regression report. Every F ID mapped to file, test and Done/Partial/Missing status.|

### Differential test contract

- Use an isolated original and Jarvis with independent mutable state. Capture ordered Market Watch and custom/focus symbols, including exact aliases, unavailable instruments and twins. Record all six native histories, changing bid/ask and time, metadata, current account and exposure responses with synthetic identities, historical profit/margin responses, configuration revisions and owner maps. Feed the same monotonically ordered events and clocks to both implementations.
- Compare every frame and symbol, including no-signal results, ordered checks, stages, keys, direction, timing, raw reference entry, live entry, stop, partial and final levels, flags, rejected reasons, route, rounded ticket, lot size, expiry and management transitions. Include decisions suppressed by the one-position rule. Compare exact values for strategy outputs. Never hide a mismatch behind a numerical tolerance, reordered list, common rounding or missing field. Source-defined tolerances remain inside each implementation. Isolate required magic/identity differences outside strategy comparisons.
- Require both positive and negative cases. Exercise sweep equality, pivot ties, simultaneous touches, session endpoints and offsets, gaps, symbol suffix ambiguity, stale and changed feeds, delayed twin confirmation, competing claims, exact threshold boundaries, stop rounding, step constraints, minimum-lot cap failures, margin shortage, live quote drift, manual priority and IST rollover. Freeze prefixes and mutate later candles to detect any source behavior requiring review.
- Compare trigger and outcome separately. Historical OHLC alone cannot establish the intrabar tick path, first observed quote, previous scheduler decisions, spread, margin or exact lot. If input coverage is incomplete, mark the affected comparison **Missing** and list the unavailable data. Synthetic fixtures supplement historical coverage. Neither a zero-trade dataset nor a matching total profit proves parity.
- Simulate missing/disconnected/contest/real/switched accounts at every write boundary, including after preflight and after latch. Exercise manual, emergency, background and restart paths. Verify zero broker writes on refusal, a redacted durable reason and no auto-rearm. Inject duplicate clicks, pending orders, partial closes, corrupt state, lock contention, database failure, unresolved history and unrelated Aurora exposure.
- Run relevant tests after each small change and the full suites before phase completion. Keep command, revision, environment, evidence, first mismatch and skipped checks. Fail the parity gate on any difference or absent required symbol. Never rewrite the oracle to turn a failure into a pass.

## 6. Advanced work ranked by value

|Rank|Feature|Value and initial behavior|
|---|---|---|
|1|Reconciliation, identity checks and independent stop control|Prevents unsafe resubmission. Mandatory safety foundation.|
|2|Shared replay and first-difference report|Shows exactly where the port diverges before execution is enabled. Read-only.|
|3|Event journal with reproducible market snapshots|Explains each signal, missing condition and rejection, including outcomes without fills.|
|4|Health alerts and reconnection|Detects silent staleness. Restore feeds with bounded backoff and new identity checks. Keep writing disarmed.|
|5|Searchable vault and daily review|Links screenshots, notes and decisions without changing strategy behavior.|
|6|Analytics and execution-cost attribution|Separates setup quality from spread, rejection and slippage effects.|
|7|Additional exposure limits and alternative management simulations|Report hypothetical differences first. Any enforcement or amended exits require separate, explicit activation.|

**Approval boundary.** The three audit documents are the only Phase 1 deliverables. All implementation steps above remain proposed. The original runtime, its account connection, its browser storage and its files must remain untouched.