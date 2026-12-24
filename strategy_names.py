"""Display names only. Trading and historical aggregation use stable model IDs."""
from engine import MODELS
import liquidity4h
import mtf_liquidity_sd
from institutional_engine import NAMES
from playbook.models import NAMES as EXTRA

import ranked

LIVE_IDS = (4,)
LABELS = {mtf_liquidity_sd.MODEL: mtf_liquidity_sd.NAME, "liquidity4h": liquidity4h.NAME, **MODELS, **NAMES, **{f"jarvis{i}": EXTRA[i - 1] for i in LIVE_IDS}}
HISTORICAL = {
    "volume": LABELS.pop("volume") + " (Retired)",
    "five": LABELS.pop("five") + " (Retired)",
    "course15": LABELS.pop("course15") + " (Retired)",
    "jarvis1": LABELS["mm"] + " (Legacy)",
    "jarvis2": LABELS["ifvg"] + " (Legacy)",
    "jarvis3": LABELS["wyckoff"] + " (Legacy)",
    "jarvis5": "Session VWAP fade (Retired)",
    "jarvis6": "EMA + ADX Pullback (Retired)",
    "jarvis7": "Donchian Breakout (Retired)",
}
LABELS.update(ranked.LABELS)
DISPLAY = {**LABELS, **HISTORICAL, "Direct MT5": "Direct MT5 / Elefin",
           "technical": "Execution check"}


def strategy_name(model, fallback=None):
    key = model or ""
    base, _, suffix = key.partition("_")
    if base.startswith("jarvis") and base in DISPLAY and suffix:
        return DISPLAY[base]
    return DISPLAY.get(key, fallback or key)


def entry_condition(card):
    if card.get("model") != "mtf_liquidity_sd":
        return ""
    label = {
        "Sweep reclaim": "Sweep + Reclaim",
        "Second mitigation": "Second Mitigation",
        "BOS after mitigation": "Structure Break (BOS)",
        "CHoCH after mitigation": "Structure Break (CHoCH)",
    }.get(card.get("entryPath"))
    tf = (card.get("zone") or {}).get("tf")
    if not label:
        return ""
    return f"{label} · {tf} POI · 5m entry" if tf in ("15m", "1H") else label
