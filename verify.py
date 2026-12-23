"""Local regression runner. No MetaTrader session required."""

import os, sys, subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent
core = ROOT / "core"
env = dict(
    os.environ, CODEX_PRIMARY_RUNTIME_PYTHON=sys.executable, PYTHONDONTWRITEBYTECODE="1"
)
failed = []


def check(name, cwd, *args):
    print("Testing", name, flush=True)
    if subprocess.run(args, cwd=cwd, env=env).returncode:
        failed.append(name)


check("Jarvis", ROOT, sys.executable, "-m", "pytest", "-q", "--tb=short")
check("Core", core, sys.executable, "-m", "unittest", "discover")
for path in sorted((core / "checks").glob("test*.cjs")):
    check(path.name, core, "node", str(path))
print("Failed suites", failed)
sys.exit(bool(failed))
