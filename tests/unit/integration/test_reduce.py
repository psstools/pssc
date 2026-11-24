"""M8d5b: ``pssc test --reduce`` shrinks a failing test to the actions that
make it fail (the others dropped: still planned, no effects; same seed), and
``--drop`` replays the result."""

import json

from pssc import cli

# w writes a bad value to memory that r, after the parallel, checks; n1 and
# n2 write elsewhere. Neither w nor r alone fails: an interaction.
_SRC = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
component p_f {
    pssunit_pkg::rt_c rt;
    transparent_addr_space_c<> sys_mem;
    addr_handle_t ram;
    exec init_down {
        transparent_addr_region_s<> r;
        r.size = 0x1000;
        r.addr = 0x8000;
        ram = sys_mem.add_region(r);
    }
    action W { exec body { write32(comp.ram, 0x5a); } }
    action N { rand bit[8] k; constraint k in [1..3];
        exec body { write32(make_handle_from_handle(comp.ram, 4 * k), k); } }
    action R { exec body { bit[32] v = read32(comp.ram); comp.rt.check_eq_int(v, 0, "ram"); } }
    action t_bad : pssunit_pkg::test_a {
        W w; N n1; N n2; R r;
        activity { parallel { n1; w; n2; } r; }
    }
}
"""


def _test(tmp_path, monkeypatch, *argv):
    monkeypatch.chdir(tmp_path)
    (tmp_path / "p.pss").write_text(_SRC)
    return cli.main(["test", "p.pss", "--no-ctrf", "--seed", "1", *argv])


def test_reduce_keeps_the_interacting_pair(tmp_path, monkeypatch, capsys):
    assert _test(tmp_path, monkeypatch, "--reduce") == 1
    out = capsys.readouterr().out
    assert "reduced: kept 2 of 4 actions: t_bad#0.w#0, t_bad#0.r#0" in out
    assert "interaction: t_bad#0.w#0, t_bad#0.r#0" in out
    doc = json.loads((tmp_path / ".pssunit/reduce/p_f.t_bad.json").read_text())
    assert doc["kept"] == ["t_bad#0.w#0", "t_bad#0.r#0"]
    assert doc["dropped"] == ["t_bad#0.n1#0", "t_bad#0.n2#0"]
    assert doc["seed"] == 1 and 0 < doc["runs"] <= 128


def test_drop_replays_and_drops_memory_writes(tmp_path, monkeypatch, capsys):
    assert _test(tmp_path, monkeypatch, "--reduce") == 1
    f = ".pssunit/reduce/p_f.t_bad.json"
    assert _test(tmp_path, monkeypatch, "--drop", f) == 1    # still fails
    # w's memory write dropped: r reads 0 and passes
    assert _test(tmp_path, monkeypatch, "--drop", "t_bad#0.w#0") == 0
    # r dropped: its failed check is not counted
    assert _test(tmp_path, monkeypatch, "--drop", "t_bad#0.r#0") == 0


def test_reduce_refuses_the_c_engine(tmp_path, monkeypatch, capsys):
    rc = _test(tmp_path, monkeypatch, "--reduce", "--engine", "c")
    assert rc not in (0, 1)
    err = capsys.readouterr()
    assert "Python engine only" in err.out + err.err
