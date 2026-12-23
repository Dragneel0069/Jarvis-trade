"""Shared model-specific direction policy; no trading or broker dependencies.
The context pair gates confirmed automatic entry, not pattern recognition.
Volume's 15m context is an execution filter, not a new BOS pattern check.
"""
from institutional_engine import NAMES as INSTITUTIONAL_NAMES, RULES as INSTITUTIONAL_RULES, executable as institutional_executable

ALIGNMENT_POLICY = 'strategy-specific-context-v1'
MODEL_TIMEFRAMES = {
    'five': ('5m', '1m'), 'sniper': ('15m','1m'),
    'volume': ('15m', '5m'),
    'course15': ('15m', '15m'),
    'course4h': ('4H', '15m'),
    'flip': ('15m', '5m'),
}
CONFIRMED_MODELS = {'five': 6, 'volume': 5, **{m:len(r) for m,r in INSTITUTIONAL_RULES.items()}}
ALIGNMENT_REVIEW = 'Strategy context and execution directions are not aligned. Manual execution only.'
COUNTERTREND_REVIEW = 'Pattern detected against 4H direction. Countertrend review only.'
SPREAD_REVIEW = 'Current spread is large relative to recent 1m volatility, or volatility is unavailable. Verify costs and broker conditions before considering this pattern.'


def direction(value):
    return value if type(value) is int and value in (-1, 1) else 0


def frame_direction(frames, tf):
    frame = frames.get(tf)
    return direction(frame.get('d')) if isinstance(frame, dict) else 0


def model_alignment(frames, candidate):
    model = candidate.get('model')
    if model in INSTITUTIONAL_NAMES:
        d=direction(candidate.get('d'));ready=institutional_executable(candidate)
        return dict(policy=ALIGNMENT_POLICY,aligned=ready,context_tf=(candidate.get('context_zone') or {}).get('tf','HTF POI / liquidity'),execution_tf='5m',context_d=d if ready else 0,execution_d=d if ready else 0,signal_d=d,reason='ALIGNED - Reversal context and closed 5m confirmation' if ready else 'WAIT - Reversal requirements incomplete; no automatic entry')
    context_tf, execution_tf = MODEL_TIMEFRAMES.get(model, (None, None))
    context = frame_direction(frames, context_tf)
    execution = frame_direction(frames, execution_tf)
    side = direction(candidate.get('d'))
    aligned = bool(context_tf and execution_tf and side and context == execution == side)
    names = {-1: 'Bearish', 0: 'Unconfirmed', 1: 'Bullish'}
    reason = (f'{context_tf or "Unknown"} context: {names[context]} | '
              f'{execution_tf or "Unknown"} execution: {names[execution]} | Setup: '
              + ('Long' if side == 1 else 'Short' if side == -1 else 'Unconfirmed'))
    return dict(policy=ALIGNMENT_POLICY, aligned=aligned, context_tf=context_tf,
                execution_tf=execution_tf, context_d=context, execution_d=execution,
                signal_d=side, reason=('ALIGNED - ' if aligned else 'MANUAL ONLY - ')+reason)


def alignment(row, candidate):
    frames = (row.get('summary') or {}).get('frames') or {}
    return model_alignment(frames, candidate)


def evaluation_stage(row, candidate):
    """Recognize only the existing eligible stages and exact direction reviews.
    Legacy 4H-only REVIEW is accepted solely if its original condition holds;
    the new auto gate still checks the actual model pair independently.
    Other discretionary/asset/broker reviews never become executable here.
    """
    if candidate.get('model') in INSTITUTIONAL_NAMES:
        return institutional_executable(candidate)
    if candidate.get('model') not in CONFIRMED_MODELS:
        return False
    d = direction(candidate.get('d'))
    if not d:
        return False
    if candidate.get('stage') == 'READY':
        return True
    if candidate.get('stage') != 'REVIEW':
        return False
    reason = candidate.get('reason')
    if reason == ALIGNMENT_REVIEW:
        return not alignment(row, candidate)['aligned']
    if reason == COUNTERTREND_REVIEW:
        frames = (row.get('summary') or {}).get('frames') or {}
        return frame_direction(frames, '4H') == -d
    return reason == SPREAD_REVIEW
