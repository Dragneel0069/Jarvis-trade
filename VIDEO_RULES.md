# Scanner changes | 13 December 2026

I compared all six caption tracks with the executable rules. Videos demonstrate discretionary decisions as well as specific rules. The numerical definitions and retained safeguards below are Jarvis choices unless explicitly attributed. Illustrations are synthetic. This market uses completed bars, the candidate's own checks and model levels available at capture. A missing candidate does not imply a failed trade.

## Three reversal families

The dashboard, live alerts and order eligibility use one institutional implementation per family. Separate J1, J2 and J3 variants have been removed from live use. Old research functions remain for offline regression checks and old trade identifiers remain valid in the journal. The surviving switches are mm, ifvg and wyckoff. Removed switch values never enable their replacements.

- [Market Maker](https://www.youtube.com/watch?v=uSFxr4jT230) describes a move away from original consolidation, reversal near a point of interest, change in delivery and returns toward consolidation. Keep the first qualified M5 displacement and return. Jarvis uses two engineered swings, confirmed higher-timeframe location and a closed retest. SMT is optional here. Later continuation opportunities are not separate automated entries.
- [Sweep and inversion](https://www.youtube.com/watch?v=-xLZ2ekyja4) uses an older receiving gap, a sweep and a close through an opposing gap. The guide now checks for the actual wick inside an earlier still-valid 5m, 15m, 1H or 4H gap, with no future gap used. This extra comparison is advisory. Jarvis retains the breaker variant and existing HTF requirement. A breaker is not evidence of a video-style iFVG. Jarvis uses 5m execution and keeps the user's close or retest preference, rather than generalizing the examples to every timeframe.
- [Wyckoff](https://www.youtube.com/watch?v=iMgIMLPjYkk) describes tests of the range, a purge, reclaim, sign of strength or weakness and last support or supply. Jarvis retains the spring/UTAD and confirmation sequence. The synchronized SMT filter is an additional Jarvis rule. A missing twin does not count as confirmation.

See core/institutional_strategies.py, core/institutional_engine.py and signals.py.

## Three revised engines

- [Opening range](https://www.youtube.com/watch?v=seH8Y0RLyjA) uses the first M15 candle including wicks, not the entire Asian range. The video demonstrates US instruments. For the requested London version use 08:00 Europe/London to set the range and stop looking for entries at noon. A long requires a higher high and higher low than the previous candle and a close above the range. Reverse for shorts. Optional first retest needs a directional close outside the range. Jarvis uses a stop past the far edge buffered by the greater of spread or tick and a 2R target. Six or seven inside bars are a discretionary chop warning in the video.
- EMA + ADX Pullback is retired. 

See playbook/models.py, playbook/live.py and demo_signals.py. Times use zoneinfo after the existing MT5 clock normalization. The broker offset is estimated from recent ticks, so historical offsets spanning a broker DST transition may differ. Signal completion is separate from broker acceptance. No profitability claim is made.
