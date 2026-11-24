"""`pssc run`: one root action, once, with a seed, on a platform."""

import pytest

from pssc import cli

SRC = """\
import std_pkg::*;
component pss_top {
    action A {
        rand bit[8] x;
        constraint { x > 10; x < 20; }
        exec post_solve { message(LOW, "x=%d", x); }
    }
    action Bad {
        rand bit[8] x;
        constraint { x > 10; x < 5; }
    }
}
"""


@pytest.fixture
def src(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "a.pss"
    p.write_text(SRC)
    return str(p)


def _run(capsys, *argv):
    rc = cli.main(["run", *argv])
    out = capsys.readouterr()
    return rc, out.out, out.err


def test_run_passes_and_prints(src, capsys):
    rc, out, _ = _run(capsys, src, "--root", "pss_top::A", "--seed", "3")
    assert rc == 0
    lines = out.splitlines()
    assert lines[-1] == "PASS pss_top::A seed=3"
    x = int(lines[0].split("=")[1])
    assert 10 < x < 20


def test_same_seed_same_run(src, capsys):
    a = _run(capsys, src, "--root", "pss_top::A", "--seed", "7")
    b = _run(capsys, src, "--root", "pss_top::A", "--seed", "7")
    assert a == b


def test_default_seed_is_reported(src, capsys):
    rc, out, _ = _run(capsys, src, "--root", "pss_top::A")
    assert rc == 0
    assert out.splitlines()[-1].startswith("PASS pss_top::A seed=")


def test_unsat_fails(src, capsys):
    rc, out, _ = _run(capsys, src, "--root", "pss_top::Bad", "--seed", "1")
    assert rc == 1
    assert out.startswith("FAIL pss_top::Bad seed=1: solving 'Bad'")


def test_fake_platform(src, capsys):
    rc, out, _ = _run(capsys, src, "--root", "pss_top::A", "--seed", "3",
                      "--platform", "fake")
    assert rc == 0
    assert out.splitlines()[-1] == "PASS pss_top::A seed=3"


@pytest.mark.parametrize("root, rc, msg", [
    ("pss_top::Nope", 2, "no action 'Nope' in pss_top (have: A, Bad)"),
    ("A", 2, "expected COMP::ACTION"),
])
def test_bad_root(src, capsys, root, rc, msg):
    got, _, err = _run(capsys, src, "--root", root)
    assert got == rc
    assert msg in err


def test_platform_that_does_not_load(src, capsys):
    rc, _, err = _run(capsys, src, "--root", "pss_top::A",
                      "--platform", "py:no_such_module_here")
    assert rc == 3
    assert "no_such_module_here" in err
