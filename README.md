# Trading_jarvis

Windows MT5 scanner, manual planner, position monitor, journal and searchable vault. Fresh installations default to DRY_RUN. This PC uses MODE=DEMO. Choose Controls → Enable DEMO auto on login to set AUTO_DEMO_ON_LOGIN=true. Connecting the configured Elefin demo with Algo Trading enabled starts automatic entries after reconciliation. A real MT5 login is manual only. See [deployment](DEPLOYMENT.md).

## Repair a mixed installation on Windows

Extract the ZIP outside the installed folder. When it is safe to stop automatic position management, run **Repair_Jarvis.bat**. This uses the existing installation at `C:\AA_Trading\Trading_jarvis`, sets STOP, requests a clean shutdown, backs up and replaces application files, and checks that the new server bound its port with all 19 strategy IDs. It leaves STOP active. Controls should display **J19.3 · 19 strategies · 10 Strata**. Verify the account, scope and DEMO switches before enabling any trading.

## Upgrade an installed copy on Windows

1. Wait until Jarvis is no longer needed for position management. Run **Shutdown.bat** in the existing installation. This leaves the STOP flag in place.
2. Extract this release to a separate folder. Run **Update_Jarvis.bat** there. It uses the Python environment in `C:\AA_Trading\Trading_jarvis`, checks both Jarvis locks, backs up the release files it replaces next to the installation and verifies the copies. It preserves .env, data, core/config.json and the virtual environment. Keep a separate backup of any local code edits.
3. Run **Start.bat** in the original installation and reload the browser with Ctrl+F5. Verify **Controls → J19.3 · 19 strategies · 10 Strata**. Review the account and auto-entry permissions while disarmed. The updater leaves execution stopped.
4. Choose **Market Watch only** in Controls. Jarvis follows the visible MT5 list. Hide unwanted instruments in MT5 if an earlier release subscribed to them.

## Windows quick start

1. Install 64-bit Python 3.12 with the py launcher and the MT5 desktop terminal. Sign into the intended terminal yourself. Keep a single terminal open or set MT5_PATH in .env.
2. From this folder run **Install.bat**. This creates the environment, keeps an existing .env, registers the current user's sign-in shortcut and starts the desk. Use **Start.bat** on subsequent launches. Open [the local dashboard](http://127.0.0.1:8790/).
3. Check the status and symbol feed. Select a row to see entries, SL, TP, missing conditions, exposure and profit. Scanner & charts and Planner are integrated panels with the manual planner, illustrated guides, journal, screenshot storage and analytics. Controls includes an emergency stop. **Emergency_Stop.bat** also works if the site is down.
4. Read [DEPLOYMENT.md](DEPLOYMENT.md) before enabling any execution. Leave automatic management off for the Aurora baseline. The installer never arms a session.

## Strategy and sizing

The [audit](AUDIT.md) and [strategy](STRATEGY.md) are the Phase 1 record. [Feature parity](FEATURE_PARITY.md) maps the 124 features. [Verification](VERIFICATION.md) lists evidence and remaining checks. The baseline uses eight scanner models and ten planner presets. The current scanner has 11 strategies after consolidation, including [Sniper entry](SNIPER.md), a Chapter 18 adaptation with DEMO auto off by default. The header theme control applies to Markets, Controls and the embedded scanner and planner. Gold SMC labels group the four course models with the two selected personal models at every stage. Colour does not change execution priority. Early and manual-only offers require direct user action.

DEMO manual strategy tickets, early offers and Place Trade use a 4R target at preview and require at least 4R at validation. Custom prices stay as entered. If a quote moves against the preview, refresh the offer or select Use auto levels. Repeated DEMO rejections for the same setup, path and reason are grouped for 24 hours. Each explicit rejected click retains its own journal record. No AI issues or sizes orders.

Aurora sends broker SL and TP in both strategy and early requests. See original aurora_strategy_execution.py lines 110–118 and aurora_early_execution.py lines 75–83. Every new Jarvis order must pass direction, distance, volume, fill policy, price, SL, applicable TP and broker checks. Reconciliation verifies the actual position. Missing evidence freezes new entries. The sender never resubmits without a known outcome. Check broker protection manually if a fill is flagged.

| Path | Calculation | Example |
|---|---|---|
| Standard shadow | Maximum broker step volume whose SL loss plus $0.05 fits $100 × 0.5% and whose margin fits the smaller of free margin and $100 | $2 per 0.01 lot plus $0.05 exceeds $0.50. Skip. |
| Test shadow | Same volume search with $100 × 10% | With enough margin, 0.04 costs $8.05 and 0.05 costs $10.05. Choose 0.04. |
| DEMO | Broker minimum lot with verified protection and sufficient free margin. | Distinct setups can share a symbol in one direction. Opposite entries require verified closure first. |
| REAL | Manual Place Trade only at the broker minimum lot. No fixed loss, margin or position count cap. | Confirm the account in Controls. Manage the position in MT5. |

## REAL switch

With the default REAL permission off, sign in to the configured REAL account in MT5 and open Controls on localhost. Confirm Real trading for this connection. The switch alone sends no order. Check the login, direction, spread, price, estimated loss and required margin before clicking Place Trade. A manual click can send a real-money order immediately. Switch off before leaving. A disconnect or account change clears the session permission. See DEPLOYMENT.md for the separate startup configuration.

## Place Trade

Open Scanner & charts, then 60%+ / Needs Attention. SL and TP are prefilled for the displayed direction. Jarvis first checks strategy and provisional levels. REAL suggests a 4R gross target from the quoted entry and broker-rounded SL. A structural stop too close to the market needs review. DEMO manual previews use the strategy target or a 2R suggestion. When no pair is usable, the preview places the stop beyond the closing quote by the largest of two spreads, ten ticks or the broker stop/freeze distance plus two points. Fallback targets use 2R for DEMO manual and 4R for REAL, rounded outward. This fallback is a manual preview only. Prices refresh with the card until you edit them. Use **Use auto levels** to resume updates. The server validates the displayed levels again before submission and rejects stale or unsafe requests. Check the account, symbol and quote. **Place Trade** requests a market order immediately with no further confirmation. A queued request still needs broker checks. Check MT5 and the journal before retrying any unclear outcome. Manual orders keep your protective prices and are managed by you in MT5.

## Operation and testing

- Runtime modules are app.py, runtime.py, safety.py and ledger.py. Strategy modules are in core. Use the Jarvis launcher only. The old direct execution entry points are disabled. Never run a second robot on the same account.
- The event journal captures changes in signal state, rejections, attempts, responses, fills, management and closes with available context. Identical repeated observations are suppressed. Performance groups verified closes by symbol, session and model. Vault supports Strategy, Review and Daily entries. No newer reference vault or browser data was imported.
- For demo shadow research select SHADOW_PROFILE=standard or test in DRY_RUN. Use off to disable. Profiles have separate ledgers. A virtual position must be resolved before changing profiles or enabling demo execution.
- Run **.venv\Scripts\python.exe diagnostics.py** with the desk and intended terminal open for a read-only feed report and demo calculation checks. Find diagnostics.txt under the account folder. Use the event journal for order status.
- Use **Replay 30 bars** or **.venv\Scripts\python.exe replay.py --symbol XAUUSD --window 30**. The CLI defaults to fixtures. Use --file with UTF-8 JSON keyed by exact broker symbol, each with bars keyed by 1m, 5m, 15m, 1H, 4H and Daily, quote and optional timestamp-keyed quotes. See replay.sample for field names. Replay uses closed bars, a close-price proxy and SL first on ambiguous bars. It measures signal outcomes in R and does not model full execution.
- For tests install Node.js and Chrome, run **.venv\Scripts\python.exe -m pip install -r requirements-dev.txt** and **.venv\Scripts\python.exe verify.py**. Original read-only source must be adjacent for oracle comparisons. Do not publish local configuration, data, exports or screenshots.


For strict offline history comparisons, see [VERIFICATION.md](VERIFICATION.md) and use compare_history.py with --require-lots. DEMO compatibility reports appear in the account-specific demo_execution and strategy_execution folders.

## Nineteen scanner strategies

All nine active Jarvis models and ten ranked Strata rules apply to the same MT5 symbol list. History loads in batches. Unavailable quotes, incomplete history, missing comparison symbols or closed markets can prevent a signal. Broker-specific tick, spread, margin and permission checks still apply.

The ten rules use the first qualifying five-minute close per six-hour window starting at 03:15, 09:15, 15:15 and 21:15 IST. The stop is one tick outside the latest five bars or the available shorter window. Initial target distance is four times the risk. New rules start with scanning on, alerts and DEMO auto entry off. Rule-based DEMO tickets are separate from the experimental paper filter. REAL entries remain manual. Historical ranking on one market provides no evidence of performance elsewhere.

Choose a chart market and select See pattern & levels, or use the guide library. Illustrated example has a step sequence, both directions and a failure path. This market uses a fixed capture. Use Refresh snapshot to request a new view of the selected instrument. See [strategy comparisons and assumptions](VIDEO_RULES.md).

Market Maker, Sweep + iFVG / Breaker and Wyckoff + SMT each use the institutional implementation. The separate J1, J2, J3 and EMA + ADX entries are retired. Historical analysis and the supplemental planner cover London ORB. The stress test uses replay bars. Confirm the history end time before interpreting it. DEMO automatic orders start with a 4R TP and stepped protection.

## Background signals and Telegram

The running worker scans the configured symbol universe with the browser closed. The scanner uses the active strategy list in Controls. Multiple timeframes and sides may produce several cards for the same strategy. London ORB uses the guarded minimum-lot DEMO gateway. A simulated open position from history is labelled TRACKING and is not a new entry. A waiting or stale symbol is for review only.

Open Markets → Signal settings or Controls → Signal settings. Preferences are account-specific in data/<account>/signal-settings.json. Live scan controls whether a model is monitored and presented. The shared original feature calculations still run so that other strategies keep their baseline inputs. Telegram controls strategy alerts independently of operational safety alerts. Auto trade is available for all 19 on the configured DEMO. Switching off live scanning for an approved model also clears that model's automatic entry permission. Re-enabling scanning does not restore automatic entry. Change preferences while disarmed. The scan switches and ORB retest apply to server monitoring as well as the research tab.

The server starts with a silent baseline per feed, refreshes closed M5 history in rotation and evaluates London ORB after history or twin updates. Progress is rule completion, never a probability. London ORB uses five milestones per pattern. WATCH indicates 3/5, FORMING 4/5, READY 5/5 from an actual strategy confirmation. Not every pattern has an intermediate stage. Original checklists use their own totals. Crossing 60%, 80% or 100% emits the highest new milestone seen in that poll, including actual checklist progress for a fractional jump. The native Flip + Sweep proxy completion is eligible on DEMO. Other discretionary review flags and incomplete confirmations can still block execution. Expiry, invalidation and loss of tracked developing conditions have their own messages. A disarmed account can receive alerts. No alert is evidence of a broker fill.

The first observation after startup, account change, settings refresh or a feed interruption suppresses historical notifications. Duplicate events are recorded per account in SQLite. Recent alerts and the event journal are available without Telegram. Delivery is best effort. Lost connectivity, stale quotes, a stopped worker, missing twin data or a full notification queue can delay or prevent alerts. The scanner is candle-based and cannot report every intrabar move.


## Trade journal

Trade journal pairs verified Jarvis manual and automatic fills by account and order record. Search by ticket, symbol, model or exit reason. Entry and exit times show when Jarvis verified the broker result in IST. The net USD column shows realized net results on verified closes. Open trades have no final net result. Verify means the broker state is unresolved.

Recent activity & order diagnostics contains individual events, including rejected requests. Manual notes & screenshots opens the browser notebook and its backup tools. Direct trades outside Jarvis are not imported by this view. Performance shows account results, with the notebook's analytics available separately.


### DEMO automatic targets

DEMO accepts fresh completed signals for up to five minutes. Earlier invalidation and quote freshness checks still apply. There is no fixed DEMO dollar cap on stop risk or required margin. Jarvis keeps minimum volume, checks broker free margin and records the estimated risk. Shadow simulation budgets are separate.

Across all monitored symbols, completed fixed-target DEMO setups use the executable ask or bid to calculate a 4R gross TP from the structural SL. Scanner reference levels and manual tickets are separate. For a spread-only review the worker compares live spread with half the original stop distance on every eligible scan until submission or expiry. It does not widen the SL to force an entry. A confirmed setup may still fail account, alignment, freshness, price, cash risk, broker, margin or duplicate checks. REAL entries remain manual.

## Step trailing across strategies

Armed DEMO and enabled REAL automatically tighten SL on reconciled Jarvis positions, including existing positions and manual Place Trade clicks. REAL entries remain manual. External MT5 positions stay under user control. The optional strategy trail switch is separate. Disable execution or use emergency stop to pause step updates.

R is the distance from the actual fill to the original submitted stop. At 1R the SL advances to entry and at 2R to +1R. The worker checks live Bid for buys or Ask for sells and available tick history after the fill second, replaying up to six hours per position per scan after restart. Missing ticks can miss a crossing. A retracement may prevent a step until the price clears broker distances again. Starting at 2.25R, SL trails 0.5R behind the last completed quarter-R step. TP advances to at least 4.5R at 3.5R, 5R at 4.25R, 5.5R at 4.75R and another half R at each half-R interval. Tighter stops and farther targets are preserved. Closer targets can be extended once 3.5R is reached. There are no partial sales. The broker may fill the previous target before the next update. Verified open positions from the retired model retain their legacy 4R target correction. Each change requires broker verification before the next. Entry price excludes fees and slippage.

## Multi-asset paper lab

Open **Strategy Lab → Multi-asset paper lab** for ten ranked Strata rules on each scanned instrument, historical validation and account-specific paper monitoring. The included model failed validation and stays in observation mode. See [Multi-asset paper lab](GOLD_LAB.md) for results, assumptions and offline retraining.

## Chart sources

Use **Strategy Lab → Wickline charts → Chart source** to choose Elefin MT5 or Kraken spot. The full chart has the same switch. See [Strategy Lab](STRATEGY_LAB.md) for instruments, refresh timing and volume conventions. The scanner and trade tickets always use the connected MT5 account.
