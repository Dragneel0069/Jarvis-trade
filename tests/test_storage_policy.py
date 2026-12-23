import json
import sqlite3
from types import SimpleNamespace
from unittest.mock import Mock
import pytest
from ledger import prune_snapshots
from runtime import Session, context
from test_session import make


def test_rotate_after_backup(tmp_path):
    s, _ = make(tmp_path)
    db = s.db
    try:
        home = db.home
        sample = next(home.glob("backup-*.db")).read_bytes()
        for day in (1, 2, 3, 4):
            (home / f"backup-2020-01-{day:02d}.db").write_bytes(sample)
        other = home.parent / "backup-2019-01-01.db"
        other.write_bytes(sample)
        preserved = ["backup-custom.db","backup-2020-02-31.db","pre-manual.db","backup-2019-01-01.tmp"]
        for name in preserved:
            (home / name).write_bytes(b"manual")
        db.event("closed","verified","BTCUSD","volume",pnl=2.5)
        db.save("running",{"test":"untouched"},new=True)
        db.backup(True)
        assert sorted(p.name for p in home.glob("backup-2020-01-*.db"))==["backup-2020-01-04.db"]
        assert other.read_bytes()==sample
        assert all((home/name).read_bytes()==b"manual" for name in preserved)
        for con in (db.db,sqlite3.connect(sorted(home.glob("backup-2???-??-??.db"))[-1])):
            try:
                assert con.execute("SELECT pnl FROM events WHERE kind='closed'").fetchone()==(2.5,)
                assert json.loads(con.execute("SELECT payload FROM intents WHERE id='running'").fetchone()[0])=={"test":"untouched"}
            finally:
                if con is not db.db:con.close()
    finally:
        db.close()


def test_damaged_snapshot_keeps_older_files(tmp_path):
    for d in (1,2,3):
        (tmp_path/f"backup-2021-01-{d:02d}.db").write_bytes(b"invalid")
    with pytest.raises(sqlite3.DatabaseError):
        prune_snapshots(tmp_path)
    assert len(list(tmp_path.iterdir()))==3


def test_scanner_idle_logging_only():
    s=SimpleNamespace(seen={},db=Mock())
    card=dict(model="mm",stage="WAIT",reason="Waiting",d=1,key="s")
    row=dict(live=True,quote=dict(bid=1),summary=dict(context=dict(headline="context",zones=[1,2]),
             models=[card,dict(card,model="ifvg")]))
    s.st=dict(symbols={"EURUSD":row})
    Session.capture(s)
    assert s.db.event.call_count==2
    compact=s.db.event.call_args_list[0].args[-1]
    assert compact["models"]==[card] and "zones" not in compact["context"]
    assert len(context(row)["models"])==2
    card["reason"]="Institutional closed-bar refresh queued; no stale order"
    Session.capture(s)
    card["reason"]="Waiting"
    Session.capture(s)
    assert s.db.event.call_count==2
    for n,stage in enumerate(["FORMING","READY","REVIEW","EXPIRED"],3):
        card["stage"]=stage
        Session.capture(s)
        Session.capture(s)
        assert s.db.event.call_count==n
        if stage!="EXPIRED":
            assert s.db.event.call_args.args[-1]==context(row)
    card["d"]=-1
    Session.capture(s)
    assert s.db.event.call_count==7
