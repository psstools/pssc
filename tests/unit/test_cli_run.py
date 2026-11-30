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


COV_SRC = """\
import std_pkg::*;
component pss_top {
    action X {
        rand bit[8] in [1..3] n;
        covergroup {
            cp_n : coverpoint n { bins one = [1]; bins more = [2..3]; }
        } n_cg;
        exec post_solve { message(LOW, "n=%d", n); }
    }
    action R {
        activity { repeat (4) { do X; } }
    }
}
"""


@pytest.fixture
def cov_src(tmp_path, monkeypatch):
    monkeypatch.chdir(tmp_path)
    p = tmp_path / "c.pss"
    p.write_text(COV_SRC)
    return str(p)


def test_cov_writes_covergroups_as_pssc_test_does(cov_src, tmp_path, capsys):
    import json
    out = tmp_path / "run.json"
    rc, _, _ = _run(capsys, cov_src, "--root", "pss_top::R", "--seed", "2",
                    "--cov", str(out))
    assert rc == 0
    rep = json.loads(out.read_text())
    cg = rep["covergroups"]["pss_top::X::n_cg"]
    assert cg["samples"] == 4
    assert sum(cg["coverpoints"]["cp_n"]["bins"].values()) == 4
    assert rep["statements"]
    # the same file `pssc cov` reads: merge it and report it
    merged = tmp_path / "merged.json"
    assert cli.main(["cov", "merge", str(out), str(out),
                     "-o", str(merged)]) == 0
    capsys.readouterr()
    assert json.loads(merged.read_text())["covergroups"][
        "pss_top::X::n_cg"]["samples"] == 8


def test_cov_writes_a_cdb(cov_src, tmp_path, capsys):
    out = tmp_path / "run.cdb"
    rc, _, _ = _run(capsys, cov_src, "--root", "pss_top::R", "--seed", "2",
                    "--cov", str(out))
    assert rc == 0
    assert out.stat().st_size > 0
    assert cli.main(["cov", "gaps", str(out), "--kind", "cgbin"]) in (0, 1)


def test_cov_needs_the_debug_image(cov_src, capsys):
    rc, _, err = _run(capsys, cov_src, "--root", "pss_top::R", "--no-debug",
                      "--cov", "x.json")
    assert rc == 2
    assert "--cov needs the debug image" in err
