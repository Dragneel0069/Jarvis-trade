from types import SimpleNamespace
import pytest
from test_session import make, snapshot, Blocked


def pending(tmp_path, reason=4):
    s, m = make(tmp_path)
    m.a.margin_mode = m.ACCOUNT_MARGIN_MODE_RETAIL_HEDGING = 2
    m.ORDER_REASON_SL, m.ORDER_REASON_TP = 4, 5
    st = snapshot(m, "AUDUSD")
    s.process(st)
    s.process(st)
    pos = m.ps[0]
    m.os = [SimpleNamespace(ticket=502, magic=pos.magic, symbol=pos.symbol,
                            position_id=pos.identifier, type=1-pos.type,
                            volume_initial=pos.volume, reason=reason)]
    return s, m, st


@pytest.mark.parametrize("reason", [4, 5])
def test_protective_exit_settles(tmp_path, monkeypatch, reason):
    s, m, st = pending(tmp_path, reason)
    armed = s.g.armed_until
    def settle(delay):
        assert not s.g.ready and len(m.sends) == 1
        m.os.clear()
        m.close()
        m.deals[-1].reason = reason
    monkeypatch.setattr("runtime.time.sleep", settle)
    s.process(st)
    assert next(iter(s.rec.values()))["closed"]
    assert not s.g.ready and not s.uncertain
    s.process(st)
    assert s.g.ready and s.g.armed_until == armed and armed
    assert len(m.sends) == 1


@pytest.mark.parametrize("case", ["wrong_id", "unrelated", "stuck", "wrong_fill", "partial"])
def test_unverified_exit_stays_blocked(tmp_path, monkeypatch, case):
    s, m, st = pending(tmp_path)
    if case == "wrong_id":
        m.os[0].position_id += 1
    if case == "unrelated":
        m.os[0].reason = 3
    def settle(delay):
        assert case not in ("wrong_id", "unrelated")
        if m.os and case != "stuck":
            m.os.clear()
            m.close()
            m.deals[-1].reason = 4
            if case == "wrong_fill":
                m.deals[-1].order += 1
            else:
                m.deals[-1].volume /= 2
    monkeypatch.setattr("runtime.time.sleep", settle)
    with pytest.raises(Blocked):
        s.process(st)
    assert not s.g.ready and s.uncertain and len(m.sends) == 1
