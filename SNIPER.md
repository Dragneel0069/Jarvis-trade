# Sniper entry on 1m

Source is Trading_strategy_Brad_Goh_Transcript.txt, Chapter 18, lines 3343-3533. The course walks through a chart without supplying exact candle coordinates. Jarvis models the main pullback example and mirrors it for shorts. It does not infer win rates from that example.

## Closed-candle scanner

1. Use the latest daily break of structure. The entry is in the opposite direction to capture a pullback (3344-3391).
2. Require a 4H sweep and reclaim at an intact, pre-existing opposing supply or demand zone. A sweep uses the preceding five completed bars (3392-3401).
3. Require a later 4H close through a protected swing. A later reversal invalidates the setup (3402-3410).
4. Require the 1H and 15m directions to agree with this new 4H leg. Requiring both is a conservative interpretation of the example's alignment discussion.
5. Wait for a return to a 15m origin from the shift leg. The latest aligned origin approximates the discretionary flip zone. If a close breaks it, use the extreme origin if still intact (3411-3435).
6. On a 1m candle touching that zone, require a sweep and close back through liquidity.
7. Wait for a separate 1m change of character through the protected swing (3436-3444).
8. Use the stricter retest variant. A later candle must touch the 1m origin and close directionally beyond it. Use the close as reference. Apply existing spread, tick and volatility padding beyond the origin and sweep. Target the most recent unbroken opposing 15m pivot already confirmed before that candle (3445-3477). Apply the existing 180-second freshness, drift and review checks. A missing swing cannot produce READY. No fixed 13R or 72R target, automatic re-entry, scaling or discretionary partial exit is inferred.

The mechanical choices include Aurora's two-sided pivot definition, five-bar sweeps, origin proxies and closed retest. The later follow-up examples are not separate automatic signals. The scanner and replay use core/sniper.py. Replay is observational and includes the new model independently of live switches. Historical examples do not establish profitability.

## Operation

Scanning and Telegram alerts default on. Existing account settings are preserved. Five of eight checks qualifies for the attention queue. Place Trade uses the existing manual preview and risk checks. An unfinished pattern may show a spread-based preview instead of the provisional swing target. The optional DEMO auto switch is off until explicitly selected in Controls while disarmed. REAL remains manual only. A gold label is a visual preference, not trade permission.
