"""Apply this release from an extracted ZIP to a stopped Jarvis installation."""

import json
import os
import secrets
import subprocess
import time
import webbrowser
import shutil
import sys
import tempfile
from pathlib import Path

from safety import ROOT, exclusive, Blocked

FILES = """
app.py chart_feeds.py core/SMT_Trading_Journal.html core/aurora.py
core/mtf_liquidity_sd.py demo_signals.py gold_candidate.json gold_feed.py
gold_lab.py gold_rules.py gold_train.py ranked.py research-network.json
safety.py signals.py strategy_lab.py strategy_lab_replay.py strategy_names.py
web/index.html web/lab.css web/lab.js web/tools.js web/ui.js
web/wickline/index.html web/wickline/js/app.js web/wickline/js/chart-view.js
web/wickline/js/datafeed.js web/wickline/js/search.js web/wickline/js/strata.js
""".split()


def check_target(target):
    target = target.resolve()
    if target == ROOT or not all(
        (target / f).is_file()
        for f in ("app.py", "Start.bat", "core/aurora.py", "web/wickline/index.html")
    ):
        raise ValueError(
            "Extract the new ZIP separately and target an existing Jarvis installation."
        )
    for name in FILES:
        if not (ROOT / name).is_file() or (target / name).resolve() != target / name:
            raise ValueError(f"Missing source or redirected destination for {name}")
    return target


def install(target):
    target = check_target(target)
    with (
        exclusive(target / "data/supervisor.lock"),
        exclusive(target / "data/jarvis.lock"),
    ):
        backup = Path(tempfile.mkdtemp(prefix="Jarvis-backup-", dir=target.parent))
        changed = []
        for name in FILES:
            dest = target / name
            if dest.exists():
                (backup / name).parent.mkdir(parents=True, exist_ok=True)
                shutil.copy2(dest, backup / name)
        print("Original files saved in", backup)
        try:
            for name in FILES:
                dest = target / name
                changed.append(name)
                shutil.copy2(ROOT / name, dest)
                if dest.read_bytes() != (ROOT / name).read_bytes():
                    raise OSError(f"Verification failed for {name}")
        except Exception:
            for name in reversed(changed):
                if (backup / name).exists():
                    shutil.copy2(backup / name, target / name)
                else:
                    (target / name).unlink(missing_ok=True)
            raise
        return backup


def verify(receipt):
    from strategy_names import LABELS
    from ranked import LABELS as ranked

    ids = set(receipt["strategies"])
    if (
        receipt["build"] != "J19.3"
        or not receipt["stopped"]
        or len(ids) != 19
        or ids != set(LABELS)
        or not set(ranked) <= ids
    ):
        raise RuntimeError("Wrong running build, missing strategies or STOP inactive.")
    return receipt["port"]


def repair(target):
    target = check_target(target)
    if not (target / "supervise.py").is_file():
        raise ValueError("Jarvis supervisor missing in target folder")
    (target / "STOP").touch()
    shutdown = target / "SHUTDOWN"
    shutdown.touch()
    print("Waiting for Jarvis to shut down safely...")
    for attempt in range(61):
        try:
            install(target)
            break
        except Blocked:
            if attempt == 60:
                raise
            time.sleep(1)
    marker = secrets.token_hex(16)
    receipt = target / "data" / ("repair-" + marker + ".json")
    shutdown.unlink()
    subprocess.Popen(
        [str(target / ".venv/Scripts/pythonw.exe"), str(target / "supervise.py")],
        cwd=target,
        env=dict(os.environ, JARVIS_REPAIR_ID=marker),
    )
    print("Checking the new Jarvis server...")
    for _ in range(45):
        time.sleep(1)
        if receipt.is_file():
            port = verify(json.loads(receipt.read_text()))
            receipt.unlink()
            print("Verified J19.3 | 19 strategies | 10 Strata | STOP active")
            webbrowser.open(f"http://127.0.0.1:{port}/?build=J19.3")
            return
    raise RuntimeError(
        "New server did not confirm startup. Check data/service.log and startup-error.log for port or dependency errors."
    )


if __name__ == "__main__":
    if "--repair" in sys.argv:
        repair(Path(sys.argv[1]))
    else:
        install(Path(sys.argv[1]))
        print("Files copied. Start Jarvis and verify J19.3 in Controls.")
