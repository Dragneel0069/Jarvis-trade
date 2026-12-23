"""Read-only Aurora/MT5 feed diagnostic. Never logs in or submits orders."""
import argparse
import json
import platform
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent
TIMEFRAMES = (('1m', 'M1'), ('5m', 'M5'), ('15m', 'M15'),
              ('1H', 'H1'), ('4H', 'H4'), ('Daily', 'D1'))


def error_text(mt5):
    try:
        return repr(mt5.last_error())
    except Exception as exc:
        return type(exc).__name__


def identity(account):
    if account is None:
        return None
    login, server = getattr(account, 'login', None), getattr(account, 'server', '')
    if isinstance(login, bool) or not isinstance(login, int) or login <= 0 or not isinstance(server, str) or not server.strip():
        return None
    return (login, server)


def collect_report(mt5, settings, expected_login=None):
    """Return report lines and status; inspect the locally signed-in account only."""
    lines = ['AURORA 3.1.7 / MT5 FEED CHECK',
             'Read-only: no login or orders. Passwords, balances and account-holder names are excluded from this report.',
             'Python: ' + platform.python_version() + ' / ' + str(struct.calcsize('P') * 8) + '-bit',
             'MetaTrader5 package: ' + str(getattr(mt5, '__version__', 'unknown'))]
    path = settings.get('terminal_path', '')
    if not isinstance(path, str):
        return lines + ['ERROR: terminal_path in config.json must be a string.'], 1
    lines.append('Terminal selection: ' + (path or 'Automatic; verify the account and terminal shown below.'))
    initialized = False
    try:
        initialized = bool(mt5.initialize(path, timeout=10000) if path else mt5.initialize(timeout=10000))
        if not initialized:
            return lines + ['ERROR: MT5 connection failed: ' + error_text(mt5),
                            'Keep the intended MT5 terminal open and signed in, then retry.'], 1
        terminal = mt5.terminal_info()
        account = mt5.account_info()
        first = identity(account)
        if terminal is None or not getattr(terminal, 'connected', False) or first is None:
            return lines + ['ERROR: A connected MT5 account could not be verified.',
                            'Check the connection status in MT5 and sign into the intended broker there.'], 1
        login, server = first
        mode = {0: 'DEMO', 1: 'CONTEST', 2: 'REAL'}.get(getattr(account, 'trade_mode', None), 'UNKNOWN')
        lines.extend(['Account: ' + str(login) + ' / ' + mode,
                      'Server: ' + server,
                      'Broker: ' + str(getattr(account, 'company', '') or 'Not supplied'),
                      'Terminal folder: ' + str(getattr(terminal, 'path', '') or 'Not supplied')])
        if expected_login is not None and login != expected_login:
            return lines + ['ACCOUNT MISMATCH: expected ' + str(expected_login) + '.',
                            'Select the intended account inside MT5. If more than one MT5 is installed,',
                            'set terminal_path in Aurora config.json to the intended terminal64.exe.'], 2
        rows = mt5.symbols_get()
        if rows is None:
            return lines + ['ERROR: Could not read broker symbols: ' + error_text(mt5)], 1
        by_name = {getattr(r, 'name', ''): r for r in rows if getattr(r, 'name', '')}
        visible = [r.name for r in rows if getattr(r, 'visible', False) and getattr(r, 'name', '')]
        lines.append('Visible Market Watch symbols: ' + str(len(visible)))
        lines.append('Exact names (first 30): ' + (', '.join(visible[:30]) or '(none)'))
        mode = settings.get('watchlist_mode', 'market_watch')
        wanted = settings.get('custom_symbols', []) if mode == 'custom' else [settings.get('focus_symbol', '')] if mode == 'focus' else visible
        if not isinstance(wanted, list):
            return lines + ['ERROR: Invalid watchlist configuration.'], 1
        missing = [s for s in wanted if isinstance(s, str) and s not in by_name]
        lines.append('Aurora scan mode: ' + str(mode))
        if missing:
            lines.extend(['Unavailable configured symbols: ' + ', '.join(missing[:30]),
                          'Use Scan scope > Auto - visible Market Watch > Apply scope > Sync Market Watch,',
                          'then select this broker\'s exact symbols for a new custom list.'])
        if not visible:
            return lines + ['Add the desired instruments to MT5 Market Watch and open one chart.'], 1
        focus = settings.get('focus_symbol', '')
        probe = focus if focus in visible else next((s for s in visible if str(getattr(by_name[s], 'currency_base', '')).upper() == 'XAU' or s.upper().startswith('XAUUSD')), visible[0])
        lines.append('History probe: ' + probe)
        tick = mt5.symbol_info_tick(probe)
        quote_ok = bool(tick is not None and getattr(tick, 'bid', 0) > 0 and getattr(tick, 'ask', 0) >= getattr(tick, 'bid', 0))
        lines.append('Bid/ask available: ' + ('yes' if quote_ok else 'no - ' + error_text(mt5)))
        lines.append('A single quote does not prove a live feed; Aurora waits for changes.')
        ready = 0
        history_lines = []
        for label, native_name in TIMEFRAMES:
            try:
                rates = mt5.copy_rates_from_pos(probe, getattr(mt5, 'TIMEFRAME_' + native_name), 0, 101)
                completed = max(0, len(rates) - 1) if rates is not None else 0
                if completed >= 100:
                    ready += 1
                history_lines.append(label + ': ' + str(completed) + ' completed bars' +
                                     (' / ready for scanner minimum' if completed >= 100 else ' / loading or unavailable; ' + error_text(mt5)))
            except Exception as exc:
                history_lines.append(label + ': ' + type(exc).__name__ + ': ' + str(exc))
        after = mt5.account_info()
        terminal_after = mt5.terminal_info()
        if identity(after) != first or terminal_after is None or not getattr(terminal_after, 'connected', False) or getattr(terminal_after, 'path', '') != getattr(terminal, 'path', ''):
            return lines + ['ACCOUNT/CONNECTION CHANGED DURING CHECK: history results discarded. Retry when MT5 is stable.'], 1
        lines.extend(history_lines)
        if ready < len(TIMEFRAMES):
            lines.extend(['Open this broker\'s chart in MT5 and allow its history to load.',
                          'Switch through M1, M5, M15, H1, H4 and D1 if those histories remain unavailable.',
                          'Then use Sync Market Watch in Aurora. This check does not place trades.'])
        lines.append('Result: ' + ('account and sample history available' if ready == len(TIMEFRAMES) and quote_ok and not missing else 'review the specific feed/watchlist issues above'))
        return lines, 0 if ready == len(TIMEFRAMES) and quote_ok and not missing else 1
    except Exception as exc:
        return lines + ['ERROR: ' + type(exc).__name__ + ': ' + str(exc)], 1
    finally:
        if initialized:
            try:
                mt5.shutdown()
            except Exception:
                pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--expect-login', type=int, help='Optional account number to verify, never used to log in')
    args = parser.parse_args()
    try:
        settings = json.loads((ROOT / 'config.json').read_text(encoding='utf-8-sig'))
        if not isinstance(settings, dict):
            raise ValueError('Configuration must be a JSON object')
        import MetaTrader5 as mt5
        lines, result = collect_report(mt5, settings, args.expect_login)
    except ImportError:
        lines, result = ['The MetaTrader5 package is missing from this Python installation.',
                         'Use the Python environment that runs Aurora.'], 1
    except (OSError, ValueError) as exc:
        lines, result = ['Could not read config.json: ' + str(exc),
                         'Run this check from the extracted Aurora folder.'], 1
    report = '\n'.join(lines) + '\n'
    print(report)
    destination = ROOT / 'MT5_FEED_DIAGNOSTIC.txt'
    try:
        destination.write_text(report, encoding='utf-8')
        print('Saved MT5_FEED_DIAGNOSTIC.txt beside this script.')
    except OSError as exc:
        print('Could not save report; copy the text above. ' + str(exc))
    return result


if __name__ == '__main__':
    sys.exit(main())
