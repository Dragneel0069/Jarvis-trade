"""Aurora Stage 03: demo-only, read-only execution readiness check.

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


def read_scanner(symbol=None):
    # Explicitly bypass proxy settings; never access a non-local server.
    # Reject redirects rather than accidentally following a different URL.
    from urllib.request import HTTPRedirectHandler
    class NoRedirect(HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            return None
    opener = build_opener(ProxyHandler({}), NoRedirect())
    from urllib.parse import urlencode
    url=URL+('?' + urlencode({'symbol':symbol}) if symbol else '')
    with opener.open(Request(url, headers={'Accept':'application/json'}), timeout=12) as r:
        raw = r.read(32 * 1024 * 1024 + 1)
        require(len(raw) <= 32 * 1024 * 1024, 'Scanner response too large; choose a smaller watchlist and retry.')
        return json.loads(raw)


def scanner_identity(state):
    c = state.get('connection') or {}
    require(c.get('verified') is True and c.get('connected') is True,
            'Aurora has not verified the active MT5 connection. Open Live scanner and Sync Market Watch.')
    real = c.get('account_type')=='real' and state.get('jarvis_real_bound') is True
    require(real or c.get('account_type') == 'demo', 'Aurora is not reading a verified DEMO account. No probes performed.')
    require(isinstance(c.get('login'), int) and not isinstance(c.get('login'), bool) and c['login'] > 0 and isinstance(c.get('server'), str) and c['server'].strip(),
            'Scanner account/server identity is incomplete.')
    require(finite(state.get('worker_age')) and 0 <= float(state['worker_age']) <= 30,
            'Scanner state is stale or missing. Wait for a fresh update.')
    require(finite(state.get('server_time')) and abs(time.time() - float(state['server_time'])) <= 60,
            'Scanner snapshot is not recent. Refresh the connection.')
    return c['login'], c['server'], (2 if real else 0)


def terminal_identity(terminal):
    return (getattr(terminal, 'path', None), getattr(terminal, 'data_path', None))


def same_demo(mt5, expected, terminal_id=None):
    a, t = mt5.account_info(), mt5.terminal_info()
    require(a is not None and t is not None and getattr(t, 'connected', False) is True,
            'MT5 account or terminal is disconnected.')
    require(identity(a) == expected and (expected[2] == 0 or expected[2]==2 and getattr(mt5,'jarvis_bound',False)),
            'MT5 account/server does not match the verified demo scanner. Stop and reconnect the intended terminal.')
    if terminal_id is not None:
        require(terminal_identity(t) == terminal_id, 'MT5 terminal changed during the check.')
    return a, t


