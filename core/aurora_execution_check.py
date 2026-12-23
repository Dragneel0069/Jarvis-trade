"""Aurora Stage 02: demo-only, read-only execution readiness check.

Does not call login(), order_send(), order_check(), or change terminal settings.
Only reads local scanner state, account flags, quotes, symbol metadata, and
hypothetical profit/margin calculations. No account balance is printed.
"""
import json
import math
import sys
import time
from decimal import Decimal, ROUND_FLOOR, ROUND_CEILING
from pathlib import Path
from urllib.request import build_opener, ProxyHandler, Request

ROOT = Path(__file__).resolve().parent
URL = 'http://127.0.0.1:8765/api/state'
MAX_SYMBOLS = 30

class Blocked(Exception):
    pass


def require(ok, message):
    if not ok:
        raise Blocked(message)


def identity(account):
    return (getattr(account, 'login', None), getattr(account, 'server', None), getattr(account, 'trade_mode', None))


def finite(value, positive=False):
    try:
        return not isinstance(value, bool) and math.isfinite(float(value)) and (not positive or float(value) > 0)
    except (ValueError, TypeError, OverflowError):
        return False


def text(value):
    return str(value if value is not None else 'unknown').replace('\n', ' ').replace('\r', ' ')[:160]


def flag(obj, name, inverse=False):
    v = getattr(obj, name, None)
    if not isinstance(v, (bool, int)) or v not in (True, False):
        return 'UNKNOWN'
    return 'YES' if (not bool(v) if inverse else bool(v)) else 'NO'


def read_scanner():
    # Explicitly bypass proxy settings; never access a non-local server.
    # Reject redirects rather than accidentally following a different URL.
    from urllib.request import HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = build_opener(ProxyHandler({}), NoRedirect())
    with opener.open(Request(URL, headers={'Accept':'application/json'}), timeout=12) as r:
        raw = r.read(32 * 1024 * 1024 + 1)
        require(len(raw) <= 32 * 1024 * 1024, 'Scanner response too large; choose a smaller watchlist and retry.')
        return json.loads(raw)


def scanner_identity(state):
    c = state.get('connection') or {}
    require(c.get('verified') is True and c.get('connected') is True,
            'Aurora has not verified the active MT5 connection. Open Live scanner and Sync Market Watch.')
    require(c.get('account_type') == 'demo', 'Aurora is not reading a verified DEMO account. No probes performed.')
    require(isinstance(c.get('login'), int) and not isinstance(c.get('login'), bool) and c['login'] > 0 and isinstance(c.get('server'), str) and c['server'].strip(),
            'Scanner account/server identity is incomplete.')
    require(finite(state.get('worker_age')) and 0 <= float(state['worker_age']) <= 30,
            'Scanner state is stale or missing. Wait for a fresh update.')
    require(finite(state.get('server_time')) and abs(time.time() - float(state['server_time'])) <= 60,
            'Scanner snapshot is not recent. Refresh the connection.')
    return c['login'], c['server'], 0


def terminal_identity(terminal):
    return (getattr(terminal, 'path', None), getattr(terminal, 'data_path', None))


def same_demo(mt5, expected, terminal_id=None):
    a, t = mt5.account_info(), mt5.terminal_info()
    require(a is not None and t is not None and getattr(t, 'connected', False) is True,
            'MT5 account or terminal is disconnected.')
    require(identity(a) == expected and expected[2] == 0,
            'MT5 account/server does not match the verified demo scanner. Stop and reconnect the intended terminal.')
    if terminal_id is not None:
        require(terminal_identity(t) == terminal_id, 'MT5 terminal changed during the check.')
    return a, t


def tick_round(price, step, upward):
    p, q = Decimal(str(price)), Decimal(str(step))
    return float((p/q).to_integral_value(rounding=ROUND_CEILING if upward else ROUND_FLOOR)*q)


def probe_symbol(mt5, symbol, row):
    """Hypothetical calculations at minimum lot. Never an executable order."""
    meta, tick = mt5.symbol_info(symbol), mt5.symbol_info_tick(symbol)
    prefix = text(symbol)
    if meta is None or tick is None:
        return prefix + ': metadata or quote unavailable', False
    bid, ask = getattr(tick, 'bid', None), getattr(tick, 'ask', None)
    point = getattr(meta, 'point', None)
    tick_size = getattr(meta, 'trade_tick_size', None)
    vmin, vmax, step = (getattr(meta, n, None) for n in ('volume_min','volume_max','volume_step'))
    stops = getattr(meta, 'trade_stops_level', None)
    freeze = getattr(meta, 'trade_freeze_level', None)
    mode = getattr(meta, 'trade_mode', None)
    if not all(finite(v, True) for v in (bid, ask, point, tick_size, vmin, vmax, step)) or ask < bid or vmax < vmin or not finite(stops) or stops < 0:
        return prefix + ': invalid/incomplete quote or contract specifications', False
    line = (f'{prefix} | min/max/step lots={vmin:g}/{vmax:g}/{step:g}'
            f' | tick={tick_size:g} | point={point:g}'
            f' | stops={stops:g} points | freeze={text(freeze)} points'
            f' | trade mode={text(mode)} | feed={text(row.get("feed_state"))}')
    # Read-only calculations are possible even if the trade switch is disabled.
    # Do not interpret an unchanged quote as live, and do not calculate a risk
    # estimate unless the scanner independently marked the market live.
    if row.get('live') is not True or row.get('feed_state') != 'LIVE':
        return line + ' | waiting for a live quote; calculation skipped', False
    if mode not in (1,2,4):
        return line + ' | disabled/close-only/unknown trade mode; calculation skipped', False
    # The broker's stop reference for long protective stops is bid; for shorts
    # it is ask. Add an illustrative buffer purely for this contract probe.
    buffer = max((stops+2)*point, 10*tick_size, 2*(ask-bid))
    examples = []
    for d in (1,-1):
        if (mode == 1 and d == -1) or (mode == 2 and d == 1):
            continue
        entry = ask if d == 1 else bid
        sl = tick_round(bid-buffer if d == 1 else ask+buffer, tick_size, d == -1)
        if not finite(sl, True) or d*(entry-sl) <= 0:
            return line + ' | hypothetical stop could not be calculated', False
        typ = mt5.ORDER_TYPE_BUY if d == 1 else mt5.ORDER_TYPE_SELL
        profit = mt5.order_calc_profit(typ, symbol, vmin, entry, sl)
        margin = mt5.order_calc_margin(typ, symbol, vmin, entry)
        if not finite(profit) or profit >= 0 or not finite(margin) or margin < 0:
            return line + ' | broker profit/margin calculation unavailable', False
        examples.append(f'{"BUY" if d == 1 else "SELL"}: sample move={abs(entry-sl):g}, min-lot price loss={-profit:.4f}, margin={margin:.4f}')
    return line + ' | ' + ' ; '.join(examples), bool(examples)


def collect(mt5, state, cfg, reread=None):
    lines = ['AURORA EXECUTION READINESS / STAGE 02',
             'READ ONLY - no order submission, order checks, login calls, or settings changes.',
             'No balance, free margin, account-holder name or password is included.',
             'Hypothetical calculations below are not strategy entries or recommended stops.']
    initialized = False
    try:
        expected = scanner_identity(state)
        path = cfg.get('terminal_path', '')
        require(isinstance(path, str), 'Invalid terminal_path in config.json.')
        initialized = bool(mt5.initialize(path, timeout=10000) if path else mt5.initialize(timeout=10000))
        require(initialized, 'Could not attach to MT5. Keep the same terminal open.')
        a, t = same_demo(mt5, expected)
        tid = terminal_identity(t)
        lines += [f'Demo account ending: {str(expected[0])[-4:]}',
                  f'Server: {text(expected[1])}',
                  f'Account currency: {text(getattr(a,"currency",None))}',
                  'Account and server match Aurora: YES']
        flags = [('Terminal Algo Trading allowed', flag(t,'trade_allowed')),
                 ('External Python trading allowed',flag(t,'tradeapi_disabled',True)),
                 ('Account trading allowed',flag(a,'trade_allowed')),
                 ('Account Expert Advisor trading allowed',flag(a,'trade_expert'))]
        lines += [f'{k}: {v}' for k,v in flags]
        positions, orders = mt5.positions_total(), mt5.orders_total()
        require(isinstance(positions,int) and positions >= 0 and isinstance(orders,int) and orders >= 0,
                'Unable to verify existing position/order counts.')
        lines += [f'Open positions: {positions}',f'Pending orders: {orders}',
                  '', 'ACTIVE SCANNER SYMBOLS (hypothetical minimum-lot calculations in account currency):']
        symbols = state.get('symbols') or {}
        require(isinstance(symbols,dict) and bool(symbols), 'No active scanner symbols. Choose a watchlist and Sync Market Watch.')
        # Prefer Gold, then live FX, then other markets; cap work for large watchlists.
        ordered = sorted(symbols, key=lambda k: (not bool(symbols[k].get('live')), (symbols[k].get('profile') or {}).get('asset_class') != 'gold', (symbols[k].get('profile') or {}).get('asset_class') != 'forex', k))
        results = []
        count = 0
        for symbol in ordered[:MAX_SYMBOLS]:
            same_demo(mt5, expected, tid)
            try:
                line, ok = probe_symbol(mt5, symbol, symbols[symbol])
            except Exception as e:
                line, ok = f'{text(symbol)}: calculation failed ({type(e).__name__})', False
            same_demo(mt5, expected, tid)
            results.append(line)
            count += int(ok)
        if reread:
            latest = reread()
            require(scanner_identity(latest) == expected and latest['connection'].get('source_id') == state['connection'].get('source_id'),
                    'Aurora source changed during this check. Retry after the feed has settled.')
        same_demo(mt5, expected, tid)
        lines.extend(results)
        if len(ordered)>MAX_SYMBOLS:
            lines.append(f'Showing first {MAX_SYMBOLS} of {len(ordered)} active symbols.')
        lines += ['',f'Calculation probes passed: {count}/{min(len(ordered), MAX_SYMBOLS)}',
                  'Trading permissions: ' + ('all reported allowed' if all(v=='YES' for _,v in flags) else 'not all confirmed; keep trading disabled for this stage'),
                  'Existing positions/orders: ' + ('none' if positions==orders==0 else 'present; later execution must reconcile these'),
                  'RESULT: ' + ('demo identity and sample calculations verified' if count else 'demo verified; no usable live calculation probe. Retry in an active market.'),
                  'Important: these are broker calculations, not a fill test. Commission, slippage and gaps are not included. No order was submitted.']
        return lines, 0 if count else 2
    except Blocked as e:
        return lines + ['BLOCKED: ' + str(e), 'No trade was sent. Correct the issue and rerun.'], 1
    except Exception as e:
        return lines + [f'ERROR: {type(e).__name__}. Check that Aurora and MT5 are running. No trade was sent.'], 1
    finally:
        if initialized:
            try:
                mt5.shutdown()
            except Exception:
                pass


def main():
    try:
        import MetaTrader5 as mt5
        cfg=json.loads((ROOT/'config.json').read_text(encoding='utf-8-sig'))
        require(isinstance(cfg,dict), 'config.json must be a JSON object.')
        lines, code = collect(mt5, read_scanner(), cfg, read_scanner)
    except ImportError:
        lines, code = ['MetaTrader5 is not installed in this Python environment. Use the Python that runs Aurora. No trade sent.'],1
    except Exception as e:
        lines, code = [f'Could not start check ({type(e).__name__}). Copy the files into the Aurora folder containing config.json, keep Aurora and MT5 running, and retry. No trade sent.'],1
    report='\n'.join(lines)+'\n'
    print(report)
    try:
        (ROOT/'EXECUTION_READINESS.txt').write_text(report,encoding='utf-8')
        print('Saved EXECUTION_READINESS.txt next to this script.')
    except OSError:
        print('Could not save the report; copy the console output instead.')
    return code

if __name__ == '__main__':
    sys.exit(main())
