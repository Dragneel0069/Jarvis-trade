import pytest
import update_jarvis as updater
from safety import exclusive, Blocked


def test_upgrade(tmp_path, monkeypatch):
    root = tmp_path / "Jarvis"
    keep = [".env", "core/config.json", "data/scanner.json", "STOP", "Start.bat"]
    for name in [*keep, "app.py", "core/aurora.py", "web/wickline/index.html"]:
        path = root / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text("old")
    (root / "web/wickline/js").mkdir()
    with exclusive(root / "data/jarvis.lock"), pytest.raises(Blocked):
        updater.install(root)
    original = updater.shutil.copy2

    def copy(source, dest):
        if source == updater.ROOT / "web/lab.js":
            raise OSError("interrupted")
        return original(source, dest)

    with monkeypatch.context() as m:
        m.setattr(updater.shutil, "copy2", copy)
        with pytest.raises(OSError, match="interrupted"):
            updater.install(root)
        assert not (root / "ranked.py").exists()
        assert (root / "app.py").read_text() == "old"
    backup = updater.install(root)
    assert (backup / "app.py").read_text() == "old"
    assert all((root / f).read_text() == "old" for f in keep)
    assert all(
        (root / f).read_bytes() == (updater.ROOT / f).read_bytes()
        for f in updater.FILES
    )


def test_check_running_build():
    from strategy_names import LABELS

    receipt = dict(build="J19.3", strategies=list(LABELS), port=8790, stopped=True)
    assert updater.verify(receipt) == 8790
    for change in (
        dict(strategies=list(LABELS)[:9]),
        dict(build="old"),
        dict(stopped=False),
    ):
        with pytest.raises(RuntimeError):
            updater.verify(receipt | change)
