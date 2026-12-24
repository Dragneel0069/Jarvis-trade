# Strategy Lab

The Strategy Lab is available in Jarvis navigation. All research runs are isolated from order execution and use a lower-priority process. Historical research reads the existing archived Elefin bid/ask data in the adjacent Nautilus Research Lab data directory. It does not modify that archive. The catalog currently contains EURUSD, GBPUSD, GBPJPY, USDJPY, XAUUSD and BTCUSD. Live all-symbol journal analytics use the verified account. Model variants and the same-close two-model consensus are simulation-only.

Research uses current scanner modules, shared 4R and the existing trailing-level function, with modeled broker price gates. The chronological folds force a mark at the boundary and selection uses prior folds only. The report's drawdown is based on realized trade changes and fold-end marks. GBPJPY is reported in R because contemporaneous conversion quotes are not included. Costs include observed bid/ask spread, with an extra-spread stress diagnostic. Commission, swap, broker latency, and portfolio margin are not modeled. A zero-trade result is valid. There is no independent holdout across repeated experiments.

Open **Strategy Lab → Wickline charts** and choose **Elefin · MT5** or **Kraken · Spot**. Select an instrument, then open the chart. The source selector also appears above the full Wickline chart. The preview is a snapshot. Refresh markets requests a new snapshot. Wickline polls every 15 seconds and displays UTC. Changing the chart leaves order routing, paper models and the broker scanner unchanged.

Elefin uses the active verified Elefin MT5 scanner and its completed candles, with broker tick volume. The scanner must have fresh quotes for a symbol to appear. Kraken uses the public spot OHLC endpoint for BTC/USD, ETH/USD and SOL/USD. Kraken includes a forming candle and exchange volume. The two feeds do not substitute for each other. Archived Elefin replay stays separate and labels simulated fills.

Wickline is bundled with its notices under web/wickline. The order flow panel uses Kraken spot public classified prints and sampled depth for BTC, ETH, SOL. Pressure observations are heuristics. The depth history is in-memory and is sampled only during refresh. No exchange order actions are connected to Jarvis here.

Completed experiment JSON files are stored under data/strategy_lab in an account-specific directory. No trading settings are saved or activated by research.
