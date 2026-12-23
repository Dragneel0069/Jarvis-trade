import sys, time, subprocess, os, webbrowser
from pathlib import Path
from safety import ROOT, Settings, Blocked, exclusive
from ledger import Alerts


def run():
    cfg = Settings()
    alerts = Alerts(cfg)
    root = cfg.root
    (root / "data").mkdir(exist_ok=True)
    flags = subprocess.CREATE_NO_WINDOW if os.name == "nt" else 0
    with exclusive(root / "data" / "supervisor.lock"):
        visible = "--open" in sys.argv
        (root / "data" / "supervisor.pid").write_text(str(os.getpid()))
        while not (root / "SHUTDOWN").exists():
            cmd = [
                str(Path(sys.executable).with_name("python.exe")),
                str(root / "app.py"),
            ]
            if visible:
                cmd.append("--open")
            visible = False
            log = root / "data" / "service.log"
            if log.exists() and log.stat().st_size > 1000000:
                log.replace(root / "data" / "previous.log")
            with log.open("a", encoding="utf8") as stream:
                child = subprocess.Popen(
                    cmd, cwd=root, stdout=stream, stderr=stream, creationflags=flags
                )
                while child.poll() is None:
                    if (root / "SHUTDOWN").exists():
                        # Worker exits through its own HTTP-server shutdown watcher.
                        try:
                            child.wait(timeout=45)
                        except subprocess.TimeoutExpired:
                            alerts.push("Jarvis shutdown delayed. Inspect worker.")
                    time.sleep(2)
                if (root / "SHUTDOWN").exists() or child.returncode in (12, 2):
                    break
            alerts.push("Trading_jarvis worker stopped. Reconnecting. Configured DEMO auto may resume after reconciliation.")
            time.sleep(8)


if __name__ == "__main__":
    try:
        run()
    except Blocked:
        if "--open" in sys.argv:
            from startup_audio import open_dashboard
            open_dashboard(Settings().port)
    except Exception as exc:
        (ROOT / "startup-error.log").write_text(
            str(exc) if isinstance(exc, ValueError) else type(exc).__name__
        )
