"""Read-only terminal and demo contract reports for the connected desk."""

import json, base64
from urllib.request import Request, build_opener, ProxyHandler, HTTPRedirectHandler
from safety import Settings, scope, require
import diagnose_mt5, aurora_execution_check


class Local(HTTPRedirectHandler):
    def redirect_request(self, *args):
        return None


def collect(cfg, mt, read):
    st = read()
    c = st.get("connection") or {}
    require(
        c.get("verified") and c.get("connected"), "Verify MT5 on the dashboard first"
    )
    who = c["login"], c["server"], {"demo": 0, "real": 2}[c["account_type"]]
    settings = {"terminal_path": cfg.path}
    report, status = diagnose_mt5.collect_report(mt, settings, who[0])
    if who[2] == 0:
        extra, rc = aurora_execution_check.collect(mt, st, settings, read)
        report += extra
        status = max(status, rc)
    require(
        read()["connection"]["source_id"] == c["source_id"], "Source changed. Retry"
    )
    home = cfg.root / "data" / scope(who)
    home.mkdir(parents=True, exist_ok=True)
    (home / "diagnostics.txt").write_text("\n".join(report), encoding="utf8")
    return status


def main():
    import MetaTrader5 as mt

    cfg = Settings()

    def read():
        req = Request(f"http://127.0.0.1:{cfg.port}/api/state")
        if cfg.password:
            req.add_header(
                "Authorization",
                "Basic "
                + base64.b64encode(("jarvis:" + cfg.password).encode()).decode(),
            )
        with build_opener(ProxyHandler({}), Local()).open(req, timeout=10) as res:
            return json.load(res)

    code = collect(cfg, mt, read)
    print("See diagnostics.txt in the current account data folder. Status", code)
    return code


if __name__ == "__main__":
    try:
        raise SystemExit(main())
    except Exception as exc:
        print(
            "Read-only check failed. Verify localhost and connected MT5.",
            type(exc).__name__,
        )
        raise SystemExit(1)
