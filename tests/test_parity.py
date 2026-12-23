import json, sys, subprocess
from safety import ROOT, OLD


def test_oracle():
    def run(root):
        return json.loads(
            subprocess.check_output(
                [
                    sys.executable,
                    "-I",
                    "-B",
                    str(ROOT / "tests/parity_probe.py"),
                    str(root),
                ],
                cwd=ROOT,
            )
        )

    expected = run(OLD)
    actual = run(ROOT / "core")
    assert expected.keys() == actual.keys()
    for name, result in expected.items():
        assert result == actual[name], name
    assert len([x for x in actual.values() if "signals" in x]) == 14
    assert len(actual) == 26
