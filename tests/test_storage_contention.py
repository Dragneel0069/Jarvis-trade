import json
import sys

import pytest

import early_desk
import local_files


@pytest.mark.skipif(sys.platform != "win32", reason="Windows sharing semantics")
def test_snapshot_retries_when_reader_has_file_open(tmp_path, monkeypatch):
    path = tmp_path / early_desk.STATE_FILE
    early_desk.atomic(path, {"state": "old"})
    reader = path.open(encoding="utf-8")
    retries = []

    def release_reader(delay):
        retries.append(delay)
        reader.close()

    try:
        monkeypatch.setattr(local_files.time, "sleep", release_reader)
        early_desk.atomic(path, {"state": "new"})
        assert retries and json.loads(path.read_text()) == {"state": "new"}
    finally:
        reader.close()


def test_failed_publication_revokes_old_tickets(tmp_path, monkeypatch):
    desk = early_desk.Desk(tmp_path, "session", (1, "Elefin-Demo", 0), "source")
    desk.registry["old"] = (float("inf"), {"id": "old"}, {}, "tag", 1)

    def locked(*args):
        raise PermissionError()

    monkeypatch.setattr(early_desk, "atomic", locked)
    desk.publish("Waiting", accepting=True)
    assert not desk.registry
