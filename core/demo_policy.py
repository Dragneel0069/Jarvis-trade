"""Bound Jarvis sessions use the extended entry window."""
DEFAULT_SECONDS = 180
DEMO_SECONDS = 300


def bound_demo(gateway):
    return (getattr(gateway, "jarvis_bound", False)
            and gateway.cfg.mode == "DEMO"
            and gateway.who == gateway.cfg.demo
            and gateway.who[2] == 0)


def configured_real(gateway):
    """Account match for read-only reconciliation, never execution permission."""
    return (getattr(gateway, "jarvis_bound", False) and gateway.who[2] == 2
            and gateway.who == gateway.cfg.real)


def bound_real(gateway):
    return (getattr(gateway, "jarvis_bound", False)
            and gateway.cfg.mode == "REAL" and gateway.cfg.real_on
            and gateway.who == gateway.cfg.real and gateway.who[2] == 2
            and not gateway.cfg.reason())


def signal_seconds(gateway):
    return DEMO_SECONDS if bound_demo(gateway) or bound_real(gateway) else DEFAULT_SECONDS


def scan_seconds(quote):
    # ScopedScanner sets the advisory flag only for a matched account.
    return DEMO_SECONDS if quote.get("demo_stop_advisory") is True else DEFAULT_SECONDS
