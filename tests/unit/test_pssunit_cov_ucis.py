"""Code and register coverage as a covsight UCIS database (P2.8b-d): the
statements, branch arms and registers round-trip through a ``.cdb`` file,
with a history node per test and its test-coveritem associations."""

from __future__ import annotations

from pathlib import Path

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")
pytest.importorskip("covsight.core")

from covsight.core.api import (CoverTypeT, HistoryNodeKind, ScopeTypeT,
                               TestStatusT as UcisStatus)
from covsight.core.api.enums.cover_flags import BranchCoverFlagsT
from covsight.core.ncdb.dfs_util import iter_flat_bins
from covsight.core.ncdb.ncdb_reader import NcdbReader

from pssc.testing import bc_session
from pssc.testing.cov_ucis import comp_of, write_cdb
from pssc.testing.coverage import Coverage

from .test_pssunit_coverage import (ACTIONS, _call, _lower, _regs_session,  # noqa: F401
                                    funcs, project)


def _read(report, tmp_path):
    out = tmp_path / "cov.cdb"
    write_cdb(report, str(out))
    return NcdbReader().read(str(out))


def _items(scope, kind):
    return {i.getName(): i for i in scope.coverItems(kind)}


def _by_name(parent, kind):
    return {s.getScopeName(): s for s in parent.scopes(kind)}


def test_comp_of():
    assert comp_of("sub_c::f") == "sub_c"
    assert comp_of("lib_pkg::sub_c::a_t") == "lib_pkg::sub_c"
    assert comp_of("pss_top") == "pss_top"


def test_statements_and_branches_round_trip(funcs, tmp_path):
    _, cov = _call(funcs, "sum", 5)
    rep = cov.report()
    db = _read(rep, tmp_path)

    insts = _by_name(db, ScopeTypeT.INSTANCE)
    assert list(insts) == ["cov_c"]
    du = insts["cov_c"].getInstanceDu()
    assert du.getScopeName() == "cov_c" and du.getAttribute("language") == "PSS"

    blocks = _by_name(insts["cov_c"], ScopeTypeT.BLOCK)
    assert set(blocks) == {"cov_c::sum", "cov_c::never"}
    st = _items(blocks["cov_c::sum"], CoverTypeT.STMTBIN)
    assert {n: i.getCoverData().data for n, i in st.items()} == {
        "0": 1, "1": 1, "2": 1, "2/0": 5, "2/0/then/0": 3, "3": 1}
    assert st["1"].getSourceInfo().line == 4
    assert st["1"].getSourceInfo().file.getFileName().endswith("cov.pss")
    assert _items(blocks["cov_c::never"], CoverTypeT.STMTBIN)["0"].getCoverData().data == 0

    brs = _by_name(blocks["cov_c::sum"], ScopeTypeT.BRANCH)
    assert list(brs) == ["2/0"]
    assert brs["2/0"].getSourceInfo().line == rep["statements"]["cov_c::sum/2/0"]["line"]
    arms = _items(brs["2/0"], CoverTypeT.BRANCHBIN)
    assert {n: i.getCoverData().data for n, i in arms.items()} == {"then": 3, "else": 2}
    assert arms["else"].getCoverFlags() & int(BranchCoverFlagsT.IS_BR_ELSE)
    assert not arms["then"].getCoverFlags() & int(BranchCoverFlagsT.IS_BR_ELSE)

    n = sum(1 for b in blocks.values() for _ in b.coverItems(CoverTypeT.STMTBIN))
    assert n == rep["summary"]["statements"]["total"]


def test_action_and_init_scopes(tmp_path_factory, tmp_path):
    m = _lower(tmp_path_factory, ACTIONS, "pss_top")
    cov = Coverage(m)
    s = bc_session.Session(m, events=cov, watch=Coverage.WATCH)
    s.construct()
    s.run_entry(m.entries["t_t"].coro, name="t_t", seed=1)
    db = _read(cov.report(), tmp_path)
    insts = _by_name(db, ScopeTypeT.INSTANCE)
    # pss_top's own action has no ``::`` scope: it is its own unit
    assert {"pss_top", "a_t"} <= set(insts)
    init = _items(_by_name(insts["pss_top"], ScopeTypeT.BLOCK)["pss_top"],
                  CoverTypeT.STMTBIN)
    assert init["init_down/0"].getCoverData().data >= 1
    body = _by_name(insts["a_t"], ScopeTypeT.BLOCK)["a_t"]
    arms = _items(_by_name(body, ScopeTypeT.BRANCH)["body/0"], CoverTypeT.BRANCHBIN)
    assert {n: i.getCoverData().data for n, i in arms.items()} == {"then": 2, "else": 0}


def test_comp_mapper(funcs, tmp_path):
    _, cov = _call(funcs, "sum", 1)
    out = tmp_path / "m.cdb"
    write_cdb(cov.report(), str(out), comp=lambda s: "top_c")
    db = NcdbReader().read(str(out))
    assert list(_by_name(db, ScopeTypeT.INSTANCE)) == ["top_c"]


def _bins(scope):
    return {p.getScopeName(): {b.getName(): b.getCoverData().data
                               for b in p.coverItems(CoverTypeT.CVGBIN)}
            for p in scope.scopes(ScopeTypeT.COVERPOINT)}


def test_registers_as_covergroups(tmp_path):
    s, fake, cov, root = _regs_session(tmp_path)
    fake.poke_reg("regs.st", 0b111)
    s.call(root, "wr_st", 0b011)
    s.call(root, "rd_st")
    s.call(root, "rd_st")
    rep = cov.report()
    st = rep["registers"]["regs.st"]
    db = _read(rep, tmp_path)
    inst = _by_name(db, ScopeTypeT.INSTANCE)[st["comp_type"]]
    cgs = _by_name(inst, ScopeTypeT.COVERGROUP)
    assert st["type"] in cgs
    cis = _by_name(cgs[st["type"]], ScopeTypeT.COVERINSTANCE)
    assert "regs.st" in cis
    pts = _bins(cis["regs.st"])
    assert pts["access"] == {"read": 2, "write": 1}
    assert pts["done"] == {"bit0=0": 1, "bit0=1": 2, "zero": 1, "max": 2, "cleared": 1}
    assert pts["err"] == st["fields"]["err"]["bins"]
    # the type's own points sum its instances
    tot = _bins(cgs[st["type"]])
    assert tot["access"] == {
        b: sum(_bins(c)["access"][b] for c in cis.values()) for b in ("read", "write")}


def test_registers_without_types(tmp_path):
    rep = {"registers": {"r0": {"comp": "", "reads": 1, "writes": 0, "fields": {
        "f": {"kind": "RW", "width": 1, "bins": {"bit0=0": 1, "bit0=1": 0}}}}}}
    db = _read(rep, tmp_path)
    cg = _by_name(_by_name(db, ScopeTypeT.INSTANCE)["registers"], ScopeTypeT.COVERGROUP)["r0"]
    assert _bins(_by_name(cg, ScopeTypeT.COVERINSTANCE)["r0"])["f"] == {"bit0=0": 1, "bit0=1": 0}


# -- tests and associations (P2.8d) --------------------------------------------

def _stmt(scope, path, hits):
    return {"scope": scope, "path": path, "hits": hits, "file": "/x/a.pss", "line": 3}


def _arm(scope, branch, arm, hits):
    return {"scope": scope, "branch": branch, "arm": arm, "hits": hits}


def _reg(reads, writes, b0, b1):
    return {"type": "st_r", "comp_type": "dut_c", "reads": reads, "writes": writes,
            "fields": {"f": {"kind": "RW", "width": 1,
                             "bins": {"bit0=0": b0, "bit0=1": b1}}}}


def _report(s0, s1, then, els, r0, r1):
    return {"statements": {"c::f/0": _stmt("c::f", "0", s0),
                           "c::f/1": _stmt("c::f", "1", s1)},
            "arms": {"c::f/1#then": _arm("c::f", "c::f/1", "then", then),
                     "c::f/1#else": _arm("c::f", "c::f/1", "else", els)},
            "registers": {"r0": r0, "r1": r1}}


def _flat(db):
    """flat bin index -> (path of scope names, bin name)."""
    paths = {}

    def walk(scope, pre):
        paths[id(scope)] = pre + scope.getScopeName()
        for c in scope.scopes(ScopeTypeT.ALL):
            walk(c, paths[id(scope)] + "/")
    for top in db.scopes(ScopeTypeT.ALL):
        walk(top, "")
    return {i: (paths[id(scope)], name) for i, scope, _, name in iter_flat_bins(db)}


def test_history_nodes_and_associations(tmp_path):
    t1 = _report(1, 1, 1, 0, _reg(1, 0, 1, 0), _reg(0, 0, 0, 0))
    t2 = _report(2, 0, 0, 0, _reg(0, 0, 0, 0), _reg(0, 1, 0, 1))
    merged = _report(3, 1, 1, 0, _reg(1, 0, 1, 0), _reg(0, 1, 0, 1))
    out = tmp_path / "t.cdb"
    write_cdb(merged, str(out), tests=[
        {"name": "top::t1", "status": "pass", "seed": 7, "coverage": t1, "engine": "pyvm"},
        {"name": "top::t2", "status": "fail", "seed": 9, "coverage": t2}])
    db = NcdbReader().read(str(out))
    hs = list(db.historyNodes(HistoryNodeKind.TEST))
    assert [h.getLogicalName() for h in hs] == ["top::t1", "top::t2"]
    assert [h.getTestStatus() for h in hs] == [UcisStatus.OK, UcisStatus.ERROR]
    assert [h.getSeed() for h in hs] == ["7", "9"]
    assert hs[0].getAttribute("pssunit.status") == "pass"
    assert hs[0].getAttribute("pssunit.engine") == "pyvm"
    every = list(db.historyNodes(HistoryNodeKind.ALL))
    i1, i2 = every.index(hs[0]), every.index(hs[1])
    tc = db.get_test_coverage_api()
    assert tc.has_test_associations()
    flat = _flat(db)

    def got(i):
        return {flat[b]: next(n for h, _, n in tc.get_tests_for_coveritem(b).tests if h == i)
                for b in tc.get_coveritems_for_test(i)}
    g1, g2 = got(i1), got(i2)
    leaf = {(p.rsplit("/", 1)[-1], b): n for (p, b), n in g1.items()}
    assert leaf[("c::f", "0")] == 1 and leaf[("c::f", "1")] == 1
    assert leaf[("1", "then")] == 1 and ("1", "else") not in leaf
    # a register bin counts on its instance and on its type
    assert {p: n for (p, b), n in g1.items() if b == "read"} == {
        "dut_c/st_r/access": 1, "dut_c/st_r/r0/access": 1}
    assert not any("r1" in p for p, _ in g1)
    assert {p: n for (p, b), n in g2.items() if b == "bit0=1"} == {
        "dut_c/st_r/f": 1, "dut_c/st_r/r1/f": 1}
    assert [n for (p, b), n in g2.items() if b == "0"] == [2]


def test_cov_cdb_from_the_cli(project, capsys):
    from pssc.cli import main
    assert main(["test", ".", "--no-ctrf", "--cov", "cov.cdb"]) == 0
    db = NcdbReader().read(str(project / "cov.cdb"))
    hs = list(db.historyNodes(HistoryNodeKind.TEST))
    assert len(hs) == 2 and all(h.getTestStatus() == UcisStatus.OK for h in hs)
    tc = db.get_test_coverage_api()
    every = list(db.historyNodes(HistoryNodeKind.ALL))
    flat = _flat(db)
    for h in hs:
        names = {flat[b][1] for b in tc.get_coveritems_for_test(every.index(h))}
        assert "else" in names and "then" not in names
    assert not (project / "cov.json").exists()


#: FIELD_ACCESS_PSS's device with an action that writes a register and
#: samples a covergroup
_CG_ACTION = """\
        action w_t {
            rand bit[2] v;
            constraint v == 2;
            exec body { comp.regs.st.write_val(v); }
            covergroup {
                cp_v: coverpoint v { bins lo = [0..1]; bins hi = [2..3]; }
            } cs;
        }
    }
}
"""


def _cg_run(tmp_path, strip=False):
    from pssc.testing import vm as pv
    from pssc.testing.runner import _count_covergroups
    from .test_pssunit_fake import BASE, FIELD_ACCESS_PSS
    src = tmp_path / "t.pss"
    src.write_text(FIELD_ACCESS_PSS[:FIELD_ACCESS_PSS.rindex("    }\n}")] + _CG_ACTION)
    model = pv.load([src], "t_pkg::dev_c").model
    fake, cov = pv.RegisterFake(), Coverage(model)
    s = pv.Session(model, platform=fake, events=cov, watch=Coverage.WATCH)
    s.call(s.construct(), "initialize", BASE)
    s.run_entry(model.entries["w_t"].coro, name="w_t", seed=1)
    if strip:                               # as if the image sampled nothing
        s.vm.cov_samples.clear()
    _count_covergroups(cov, s)
    return _read(cov.report(), tmp_path)


def _one_run_points(db):
    insts = _by_name(db, ScopeTypeT.INSTANCE)
    stmts = _items(_by_name(insts["w_t"], ScopeTypeT.BLOCK)["w_t"], CoverTypeT.STMTBIN)
    cgs = _by_name(insts["t_pkg::dev_c"], ScopeTypeT.COVERGROUP)
    reg = _bins(_by_name(cgs["t_pkg::st_c"], ScopeTypeT.COVERINSTANCE)["regs.st"])
    return (stmts["body/0"].getCoverData().data, reg["access"]["write"],
            _bins(cgs["w_t::cs"])["cp_v"])


def test_one_run_holds_covergroups_code_and_registers(tmp_path):
    """F4.5c: one run's ``.cdb`` has the action's statement, the register it
    wrote and the covergroup it sampled; a run whose samples are dropped
    does not pass the same check."""
    assert _one_run_points(_cg_run(tmp_path)) == (1, 1, {"lo": 0, "hi": 1})
    assert _one_run_points(_cg_run(tmp_path, strip=True))[2] == {"lo": 0, "hi": 0}


#: the corpus case whose covergroup has two coverpoints and their cross
_CROSS_CASE = (Path(__file__).resolve().parents[2] / "packages" / "pss-corpus"
               / "compliance" / "cov" / "cross" / "test.pss")


def _cross_points(db):
    insts = _by_name(db, ScopeTypeT.INSTANCE)
    cg = _by_name(insts["pss_top"], ScopeTypeT.COVERGROUP)["A::cs"]
    crosses = {c.getScopeName(): {b.getName(): b.getCoverData().data
                                  for b in c.coverItems(CoverTypeT.CVGBIN)}
               for c in cg.scopes(ScopeTypeT.CROSS)}
    return cg.getAttribute("pssunit.samples"), _bins(cg)["cp_a"], crosses["ab"]


def test_sim_and_standalone_runs_merge_in_one_cdb(tmp_path, monkeypatch):
    """F4.6d: a seed sweep that runs some seeds in the simulator (their
    covergroup samples are the ``cov`` records of the ``.pstrace`` the
    bench writes) and some standalone (``RunResult.covergroups``) gives one
    ``.cdb`` with every run's hits summed. The simulator's trace is the C
    engine's, the same records as a standalone C run's (S2), so the C run's
    trace stands in for it here; the Verilator lane is
    test_compliance_bc_sim.py."""
    if not _CROSS_CASE.exists():
        pytest.skip("pss-corpus not checked out")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc, pssc_bc_sim
    from zuspec.be.bc import run as bc_run
    from zuspec.be.bc.cov.covergroup import bin_samples, samples_from_trace
    from zuspec.be.bc.trace import binary
    model = pssc_bc.lower([str(_CROSS_CASE)], "pss_top::B", [])[2]
    assert model is not None and model.covgs
    cov = Coverage(model)
    for seed in (1, 2):                     # "in simulation": a .pstrace each
        trace = tmp_path / f"sim{seed}.pstrace"
        trace.write_bytes(pssc_bc_sim.standalone_trace(model, seed))
        recs = binary.load(str(trace))[2]
        cov.add_covergroups(bin_samples(model.covgs, samples_from_trace(recs)))
    cov.add_covergroups(bc_run.run(model, seed=3).covergroups)   # standalone
    samples, cp_a, ab = _cross_points(_read(cov.report(), tmp_path))
    assert samples == "9"                   # 3 runs x 3 traversals of A
    assert cp_a == {"lo": 6, "hi": 3}
    assert ab["<lo,z>"] == 6 and ab["<hi,o>"] == 3 and ab["<lo,o>"] == 0


#: a test action whose covergroup's illegal bin is hit (F4.8c)
_ILLEGAL = """\
import pssunit_pkg::*;
component tests_c : fixture_c {
    action t_bad : test_a {
        rand bit[2] a;
        constraint a == 3;
        covergroup {
            cp_a: coverpoint a {
                bins ok = [0..2];
                illegal_bins bad = [3];
            }
        } cs;
    }
}
"""


@pytest.mark.parametrize("cov", [[], ["--cov", "cov.json"]])
def test_illegal_bin_hit_fails_the_test(tmp_path, monkeypatch, capsys, cov):
    """F4.8c: a sample in an illegal bin fails the test, with or without
    coverage on, at the bin's declaration (LRM 19.3.4)."""
    from pssc.cli import main
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.pss").write_text(_ILLEGAL)
    monkeypatch.chdir(tmp_path)
    assert main(["test", ".", "--no-ctrf", *cov]) != 0
    out = capsys.readouterr().out
    assert "illegal bin 'bad'" in out and "t.pss:9" in out, out


#: a test action whose cross's illegal bin is hit (5g1, COV-X.6)
_ILLEGAL_CROSS = """\
import pssunit_pkg::*;
component tests_c : fixture_c {
    action t_bad : test_a {
        rand bit[2] a;
        rand bit[2] b;
        constraint a == 3 && b == 0;
        covergroup {
            cp_a: coverpoint a { bins lo = [0..1]; bins hi = [2..3]; }
            cp_b: coverpoint b { bins z = [0]; bins nz = [1..3]; }
            x: cross cp_a, cp_b {
                illegal_bins bad_x = x with (cp_a == 3 && cp_b == 0);
            }
        } cs;
    }
}
"""


@pytest.mark.parametrize("cov", [[], ["--cov", "cov.json"]])
def test_illegal_cross_bin_hit_fails_the_test(tmp_path, monkeypatch, capsys, cov):
    """5g1 (LRM 19.3.4, COV-X.6): a sample in a cross's illegal bin fails the
    test, with or without coverage on, naming the bin at its declaration."""
    from pssc.cli import main
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.pss").write_text(_ILLEGAL_CROSS)
    monkeypatch.chdir(tmp_path)
    assert main(["test", ".", "--no-ctrf", *cov]) != 0
    out = capsys.readouterr().out
    assert "t.pss:11: illegal bin 'bad_x' of cross" in out, out


_UNLABELED_EXPR_CP = """\
component pss_top {
    action A {
        rand bit[4] a;
        covergroup {
            coverpoint a;
            coverpoint a + 1;
        } cs;
    }
}
"""


def test_unlabeled_expression_coverpoint_is_a_located_error(tmp_path, capsys):
    """5g2 (LRM 15.3.1 a, COV-CP.5): only a coverpoint on a single variable may
    omit its label; one on an expression is an error at the expression."""
    from pssc.cli import main
    (tmp_path / "t.pss").write_text(_UNLABELED_EXPR_CP)
    assert main(["parse", str(tmp_path / "t.pss")]) != 0
    err = capsys.readouterr().err
    assert "t.pss:6:24: error: coverpoint on expression 'a+1' requires a label" in err, err
    assert ":5:" not in err, err


_COVERED = """\
import pssunit_pkg::*;
component tests_c : fixture_c {
    action A {
        rand bit[2] a;
        covergroup {
            cp_a: coverpoint a { bins lo = [0..1]; bins hi = [2..3]; }
        } cs;
    }
    action lo_ok {
        exec body { check_covered("A::cs.cp_a.lo"); }
    }
    action hi_missed {
        exec body { check_covered("cs.cp_a.hi"); check_covered("cs.cp_a.mid"); }
    }
    action t_ok : test_a {
        activity { do A with { a == 0; }; do lo_ok; }
    }
    action t_bad : test_a {
        activity { do A with { a == 1; }; do hi_missed; }
    }
}
"""


def test_check_covered_requires_a_bin(tmp_path, monkeypatch, capsys):
    """F4.11b: ``check_covered`` passes when the bin (full name or a
    ``::``-suffix) has its ``at_least`` hits so far, and fails naming the
    hits, or an unknown bin."""
    from pssc.cli import main
    (tmp_path / "tests").mkdir()
    (tmp_path / "tests" / "t.pss").write_text(_COVERED)
    monkeypatch.chdir(tmp_path)
    assert main(["test", ".", "--no-ctrf"]) != 0
    out = capsys.readouterr().out
    assert "1 passed, 1 failed" in out, out
    assert "check_covered: tests_c::A::cs.cp_a.hi hit 0 of 1" in out, out
    assert "check_covered: cs.cp_a.mid (no such covergroup bin)" in out, out


#: the corpus case that sets options in a type, an instance's ``with``, a
#: coverpoint and an inline covergroup
_OPTIONS_CASE = _CROSS_CASE.parents[1] / "options" / "test.pss"


def test_options_grade_the_report(tmp_path, monkeypatch):
    """F4.8c: options reach the report and change its grade, not its hits.
    A traverses with a = 0, 1, 3, so bin ``lo`` has 2 hits and ``hi`` 1;
    with ``at_least = 2`` (set on cg_t, inherited by cp_v; set on cp_a)
    only ``lo`` is covered. ``ct`` has goal 50 (its ``with``), so it meets
    it; ``cs`` does not. The ``.cdb`` carries at_least on each bin."""
    if not _OPTIONS_CASE.exists():
        pytest.skip("pss-corpus not checked out")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run as bc_run
    from zuspec.be.bc.cov.covergroup import grade
    from pssc.devenv.cov_cmd import totals
    model = pssc_bc.lower([str(_OPTIONS_CASE)], "pss_top::B", [])[2]
    cov = Coverage(model)
    cov.add_covergroups(bc_run.run(model, seed=1).covergroups)
    report = cov.report()
    cgs = report["covergroups"]
    ct, cs = cgs["pss_top::A::ct"], cgs["pss_top::A::cs"]
    assert ct["options"] == {"at_least": 2, "weight": 3, "goal": 50}
    assert ct["coverpoints"]["cp_v"]["options"] == {"at_least": 2, "weight": 2}
    assert ct["coverpoints"]["cp_v"]["bins"] == {"lo": 2, "hi": 1}
    assert cs["options"] == {"comment": "inline"}
    g = grade(cgs)
    assert (g["pss_top::A::ct"]["pct"], g["pss_top::A::ct"]["met"]) == (50.0, True)
    assert (g["pss_top::A::cs"]["pct"], g["pss_top::A::cs"]["met"]) == (50.0, False)
    t = totals(report)
    assert t["summary"]["covergroups"] == {"hit": 2, "total": 4}
    assert [(c["name"], c["goal"], c["met"]) for c in t["covergroups"]] == [
        ("pss_top::A::cs", 100, False), ("pss_top::A::ct", 50, True)]
    db = _read(report, tmp_path)
    cg = _by_name(_by_name(db, ScopeTypeT.INSTANCE)["pss_top"],
                  ScopeTypeT.COVERGROUP)["A::ct"]
    assert cg.getAttribute("pssunit.goal") == "50"
    cp = {c.getScopeName(): c for c in cg.scopes(ScopeTypeT.COVERPOINT)}["cp_v"]
    assert {b.getName(): b.getCoverData().at_least
            for b in cp.coverItems(CoverTypeT.CVGBIN)} == {"lo": 2, "hi": 2}


_NAMED_PSS = """\
covergroup cg_t(bit[2] v) { cp_v: coverpoint v; }
component pss_top {
  action A {
    rand bit[2] a;
    cg_t ct(a) with { option.name = "a_values"; };
    covergroup { option.name = "inline_a"; cp_a: coverpoint a; } cs;
  }
}
"""


def test_option_name_labels_the_instance(tmp_path, monkeypatch):
    """5e1 (LRM 19.6, COV-OPT.6): ``option.name`` names a covergroup
    instance in the report. The entry stays keyed by its path (unique even
    when two instances share a name); ``options.name`` carries the name,
    ``pssc cov`` totals give it as ``label`` and print it, and a ``.cdb``
    keeps it."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run as bc_run
    import io
    from pssc.devenv.cov_cmd import _report_text, load_cdb, totals
    src = tmp_path / "named.pss"
    src.write_text(_NAMED_PSS)
    model = pssc_bc.lower([str(src)], "pss_top::A", [])[2]
    cov = Coverage(model)
    cov.add_covergroups(bc_run.run(model, seed=1).covergroups)
    report = cov.report()
    cgs = report["covergroups"]
    assert cgs["pss_top::A::ct"]["options"] == {"name": "a_values"}
    assert cgs["pss_top::A::cs"]["options"] == {"name": "inline_a"}
    t = totals(report)
    assert [(c["name"], c.get("label")) for c in t["covergroups"]] == [
        ("pss_top::A::cs", "inline_a"), ("pss_top::A::ct", "a_values")]
    buf = io.StringIO()
    _report_text(t, buf)
    out = buf.getvalue()
    assert "a_values (pss_top::A::ct)" in out
    cdb = tmp_path / "named.cdb"
    write_cdb(report, str(cdb))
    back = load_cdb(str(cdb))["covergroups"]
    assert back["pss_top::A::ct"]["options"]["name"] == "a_values"


_WEIGHTED_PSS = """\
component pss_top {
  action A {
    rand bit[8] a;
    rand bit[2] b;
    constraint { a == 0; b == 0; }
    covergroup {
      option.auto_bin_max = 4;
      option.comment = "cg note";
      cp_a: coverpoint a { option.weight = 3; option.comment = "a note"; }
      cp_b: coverpoint b { option.auto_bin_max = 2; }
      cp_c: coverpoint b { option.weight = 0; bins z = [0]; bins o = [1]; }
      x: cross cp_a, cp_b { option.comment = "x note"; }
    } cs;
  }
}
"""


def test_weight_auto_bin_max_and_comment(tmp_path, monkeypatch):
    """5e3 (LRM 19.6, COV-OPT.3/4/7): a = b = 0, so each point hits one bin.
    ``auto_bin_max`` makes 4 bins on cp_a (from the covergroup) and 2 on
    cp_b (its own); cp_a (1/4, weight 3) and cp_b (1/2) and x (1/8, weight
    1) score 3*25 + 50 + 12.5 over 5; cp_c's weight 0 drops its 50% out.
    ``comment`` is kept on the covergroup, a coverpoint and a cross."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run as bc_run
    from zuspec.be.bc.cov.covergroup import grade
    src = tmp_path / "w.pss"
    src.write_text(_WEIGHTED_PSS)
    model = pssc_bc.lower([str(src)], "pss_top::A", [])[2]
    cov = Coverage(model)
    cov.add_covergroups(bc_run.run(model, seed=1).covergroups)
    cs = cov.report()["covergroups"]["pss_top::A::cs"]
    assert len(cs["coverpoints"]["cp_a"]["bins"]) == 4
    assert len(cs["coverpoints"]["cp_b"]["bins"]) == 2
    assert cs["options"]["comment"] == "cg note"
    assert cs["coverpoints"]["cp_a"]["options"]["comment"] == "a note"
    assert cs["crosses"]["x"]["options"]["comment"] == "x note"
    g = grade({"cs": cs})["cs"]
    assert {n: p["weight"] for n, p in g["points"].items()} == {
        "cp_a": 3, "cp_b": 1, "cp_c": 0, "x": 1}
    assert g["pct"] == pytest.approx((3 * 25 + 50 + 12.5) / 5)


@pytest.mark.parametrize("cg,inst,col", [
    ("option.weight = 2; option.weight = 3; cp_v: coverpoint v;", "", 48),
    ("cp_v: coverpoint v { option.goal = 1; option.goal = 2; }", "", 67),
    ("cp_v: coverpoint v;", " with { option.goal = 50; option.goal = 60; }", 41),
])
def test_option_set_twice_is_a_located_error(tmp_path, monkeypatch, cg, inst, col):
    """5e2 (LRM 19.6, COV-OPT.10): one option set twice in a covergroup, a
    coverpoint or an instance's ``with`` is an error at the second setting;
    a ``with`` setting an option the type sets is not (it overrides)."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    src = tmp_path / "dup.pss"
    src.write_text(f"covergroup cg_t(bit[2] v) {{ {cg} }}\n"
                   "component pss_top {\n  action A {\n    rand bit[2] a;\n"
                   f"    cg_t ct(a){inst};\n  }}\n}}\n")
    status, msg = pssc_bc.lower([str(src)], "pss_top::A", [])[:2]
    assert status == "compile_error"
    assert "' is set more than once" in msg
    assert f"dup.pss:{5 if inst else 1}:{col}:" in msg


@pytest.mark.parametrize("where", ["cp", "cg"])
def test_detect_overlap_warns_at_the_later_bin(tmp_path, monkeypatch, where):
    """5f1 (LRM 19.6, COV-OPT.8): with ``option.detect_overlap`` set on the
    coverpoint or inherited from the covergroup, two ``bins`` sharing a value
    give a located warning naming both; the compile still succeeds. Bins that
    do not overlap, an ``ignore_bins`` over a ``bins``, and a coverpoint
    without the option give none."""
    import warnings
    from zuspec.be.bc.lower.coverage import CoverageWarning
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    cg_opt, cp_opt = (("", " option.detect_overlap = true;") if where == "cp"
                      else ("option.detect_overlap = true; ", ""))
    src = tmp_path / "ovl.pss"
    src.write_text(
        "component pss_top {\n  action A {\n    rand bit[4] a;\n"
        f"    covergroup {{ {cg_opt}\n"
        f"      cp_a : coverpoint a {{{cp_opt}\n"
        "        bins lo = [0..5];\n"
        "        bins mid = [3..8];\n"
        "        bins hi = [12..];\n"
        "        ignore_bins skip = [0..15];\n"
        "      }\n"
        "      cp_b : coverpoint a { bins x = [1..4]; bins y = [4..6]; }\n"
        "    } cg;\n  }\n}\n")
    if where == "cg":
        # the option applies to every coverpoint of the covergroup
        src.write_text(src.read_text().replace(
            "bins y = [4..6]", "bins y = [5..6]"))
    with warnings.catch_warnings(record=True) as got:
        warnings.simplefilter("always")
        status, msg = pssc_bc.lower([str(src)], "pss_top::A", [])[:2]
    assert status == "ok", msg
    msgs = [str(w.message) for w in got if issubclass(w.category, CoverageWarning)]
    assert msgs == ["%s:7: coverpoint 'cp_a': bins 'mid' overlaps bins 'lo' "
                    "(value 3..5) (option.detect_overlap)" % src]



def test_bin_values_outside_the_type_are_cut_with_a_warning(tmp_path, monkeypatch):
    """5f2 (LRM 18.3.7, Ex 180; COV-BIN.17/18): a bin value the coverpoint's
    type cannot hold gives one located warning per element; a singleton is
    left out, a range is cut to the type's values. A bin left with no values
    matches nothing (not the whole domain, as a bin without values would)."""
    import warnings
    from zuspec.be.bc.lower.coverage import CoverageWarning
    from zuspec.be.bc.cov.covergroup import _Point
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    src = tmp_path / "res.pss"
    src.write_text(
        "component pss_top {\n  action A {\n    rand bit[3] p1;\n    rand int[3] p2;\n"
        "    covergroup {\n"
        "      coverpoint p1 {\n"
        "        bins b1 = [1, 2..5, 6..10];\n"
        "        bins b2 = [-1, 1..10, 15];\n"
        "        bins b5 = [8, 9..12];\n"
        "      }\n"
        "      coverpoint p2 {\n"
        "        bins b3 = [1, 2..5, 6..10];\n"
        "        bins b4 = [-1, 1..10, 15];\n"
        "        bins b6 = [..10];\n"
        "      }\n"
        "    } c1;\n  }\n}\n")
    with warnings.catch_warnings(record=True) as got:
        warnings.simplefilter("always")
        status, msg, model = pssc_bc.lower([str(src)], "pss_top::A", [])[:3]
    assert status == "ok", msg
    msgs = [str(w.message) for w in got if issubclass(w.category, CoverageWarning)]
    p1, p2 = "(bit[3], 0..7)", "(int[3], -4..3)"
    assert msgs == [
        f"{src}:7: coverpoint 'p1': bins 'b1' value 6..10 is outside the "
        f"coverpoint's type {p1}; cut to 6..7",
        f"{src}:8: coverpoint 'p1': bins 'b2' value -1 is outside the "
        f"coverpoint's type {p1}; left out",
        f"{src}:8: coverpoint 'p1': bins 'b2' value 1..10 is outside the "
        f"coverpoint's type {p1}; cut to 1..7",
        f"{src}:8: coverpoint 'p1': bins 'b2' value 15 is outside the "
        f"coverpoint's type {p1}; left out",
        f"{src}:9: coverpoint 'p1': bins 'b5' value 8 is outside the "
        f"coverpoint's type {p1}; left out",
        f"{src}:9: coverpoint 'p1': bins 'b5' value 9..12 is outside the "
        f"coverpoint's type {p1}; left out",
        f"{src}:12: coverpoint 'p2': bins 'b3' value 2..5 is outside the "
        f"coverpoint's type {p2}; cut to 2..3",
        f"{src}:12: coverpoint 'p2': bins 'b3' value 6..10 is outside the "
        f"coverpoint's type {p2}; left out",
        f"{src}:13: coverpoint 'p2': bins 'b4' value 1..10 is outside the "
        f"coverpoint's type {p2}; cut to 1..3",
        f"{src}:13: coverpoint 'p2': bins 'b4' value 15 is outside the "
        f"coverpoint's type {p2}; left out",
        f"{src}:14: coverpoint 'p2': bins 'b6' value ..10 is outside the "
        f"coverpoint's type {p2}; cut to -4..3",
    ]
    cps = model.covgs[0]["coverpoints"]
    vals = {b["name"]: b["values"] for cp in cps for b in cp["bins"]}
    assert vals == {"b1": [1, [2, 5], [6, 7]], "b2": [[1, 7]], "b5": [],
                    "b3": [1, [2, 3]], "b4": [-1, [1, 3]], "b6": [[None, 3]]}
    assert [b.get("empty", False) for b in cps[0]["bins"]] == [False, False, True]
    pt = _Point(cps[0])
    tests = {n: t for n, _, t in pt.bins}
    assert "b5" not in tests                  # empty: left out (5f3)
    assert [v for v in range(0, 8) if tests["b2"](v)] == list(range(1, 8))


def test_pssc_test_prints_coverage_warnings_each_run(tmp_path, monkeypatch, capsys):
    """5f4: ``pssc test`` prints a coverage warning (here
    ``option.detect_overlap``) once per run as ``file:line: warning: ...``,
    also when the image is reused from the daemon's cache, which lowers once."""
    from pssc.cli import main
    from pssc.devenv import cache as _cache
    (tmp_path / "src").mkdir()
    (tmp_path / "tests").mkdir()
    (tmp_path / "src" / "dut.pss").write_text(
        "component dut_c {\n  action A {\n    rand bit[4] a;\n"
        "    covergroup {\n"
        "      cp_a : coverpoint a { option.detect_overlap = true;\n"
        "        bins lo = [0..5];\n        bins mid = [3..8];\n"
        "      }\n    } cg;\n  }\n}\n")
    (tmp_path / "tests" / "t.pss").write_text(
        "import pssunit_pkg::*;\ncomponent tests_c {\n  dut_c dut;\n  rt_c rt;\n"
        "  @pssunit_pkg::test\n  function void t_a() { rt.check_eq_int(1, 1, \"one\"); }\n}\n")
    monkeypatch.chdir(tmp_path)
    want = ("src/dut.pss:7: warning: coverpoint 'cp_a': bins 'mid' overlaps "
            "bins 'lo' (value 3..5) (option.detect_overlap)")
    _cache.enable(True)     # as in the daemon
    try:
        for _ in range(2):
            assert main(["test", ".", "--no-ctrf"]) == 0
            err = capsys.readouterr().err
            assert err.count("warning:") == 1 and want in err, err
        assert _cache.stats["lowered"] == 1     # the second run reused the image
    finally:
        _cache.enable(False)


def test_empty_bins_are_left_out_of_coverage(tmp_path, monkeypatch):
    """5f3 (LRM 18.3.5, 18.3.6; COV-BIN.15): a bin with no values left, once
    values outside the type, ignore_bins and illegal_bins values are taken
    out, is excluded from coverage: not in the report, not in a cross. A
    coverpoint whose declared bins are all empty gets no automatic bins."""
    from zuspec.be.bc.cov.covergroup import Binner, grade
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    src = tmp_path / "empty.pss"
    src.write_text(
        "component pss_top {\n  action A {\n    rand bit[3] p1;\n    rand bit[3] p2;\n"
        "    covergroup {\n"
        "      c1: coverpoint p1 {\n"
        "        bins lo = [0..1];\n"
        "        bins mid = [2..3];\n"
        "        bins hi[] = [6..7];\n"
        "        bins out = [9..12];\n"
        "        ignore_bins ig = [2];\n"
        "        illegal_bins bad = [3, 6];\n"
        "      }\n"
        "      c2: coverpoint p2 {\n"
        "        bins none = [8..9];\n"
        "      }\n"
        "      x: cross c1, c2;\n"
        "    } cg;\n  }\n}\n")
    import warnings
    with warnings.catch_warnings():
        warnings.simplefilter("ignore")
        status, msg, model = pssc_bc.lower([str(src)], "pss_top::A", [])[:3]
    assert status == "ok", msg
    b = Binner(model.covgs[0])
    rep = b.report
    assert list(rep["coverpoints"]["c1"]["bins"]) == ["lo", "hi[7]", "ig", "bad"]
    assert list(rep["coverpoints"]["c2"]["bins"]) == []
    assert list(rep["crosses"]["x"]["bins"]) == []
    pts = grade({"cg": rep})["cg"]["points"]
    assert (pts["c1"]["total"], pts["c2"]["total"]) == (2, 0)
    pt = b.points[0]
    assert [pt.hit(v) for v in (0, 2, 3, 6, 7)] == [
        ["lo"], ["ig"], ["bad"], ["bad"], ["hi[7]"]]


def test_open_range_bins_run_to_the_type_bounds(tmp_path, monkeypatch):
    """5g3 (LRM 18.3.7; COV-BIN.4): `[12..]` is the range 12 to the top of the
    coverpoint's type, so 13 hits it; `[..2]` runs from the bottom; `[5]`
    stays the single value 5."""
    from zuspec.be.bc.cov.covergroup import Binner
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    src = tmp_path / "open.pss"
    src.write_text(
        "component pss_top {\n  action A {\n    rand bit[4] p;\n"
        "    covergroup {\n"
        "      c: coverpoint p {\n"
        "        bins lo = [..2];\n"
        "        bins five = [5];\n"
        "        bins hi = [12..];\n"
        "      }\n"
        "    } cg;\n  }\n}\n")
    status, msg, model = pssc_bc.lower([str(src)], "pss_top::A", [])[:3]
    assert status == "ok", msg
    pt = Binner(model.covgs[0]).points[0]
    assert [pt.hit(v) for v in (0, 2, 3, 5, 6, 11, 12, 13, 15)] == [
        ["lo"], ["lo"], [], ["five"], [], [], ["hi"], ["hi"], ["hi"]]


def test_cov_gaps_lists_uncovered_covergroup_bins(tmp_path, monkeypatch, capsys):
    """F4.11: ``pssc cov gaps`` lists each counted covergroup bin below its
    ``at_least``, from the JSON report and from a ``.cdb`` alike (options
    case: ``hi`` has 1 hit of 2 in ct's cp_v and cs's cp_a)."""
    if not _OPTIONS_CASE.exists():
        pytest.skip("pss-corpus not checked out")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    import json
    from adapters import pssc_bc
    from zuspec.be.bc import run as bc_run
    from pssc.cli import main
    from pssc.devenv.cov_cmd import gaps, load_cdb
    model = pssc_bc.lower([str(_OPTIONS_CASE)], "pss_top::B", [])[2]
    cov = Coverage(model)
    cov.add_covergroups(bc_run.run(model, seed=1).covergroups)
    report = cov.report()
    got = {(x["covergroup"], x["point"], x["bin"], x["hits"], x["at_least"])
           for x in gaps(report) if x["kind"] == "cgbin"}
    assert got == {("pss_top::A::ct", "cp_v", "hi", 1, 2),
                   ("pss_top::A::cs", "cp_a", "hi", 1, 2)}
    cdb = tmp_path / "cov.cdb"
    write_cdb(report, str(cdb))
    back = load_cdb(str(cdb))
    assert back["covergroups"]["pss_top::A::ct"]["coverpoints"]["cp_v"]["bins"] \
        == {"lo": 2, "hi": 1}
    assert [x for x in gaps(back) if x["kind"] == "cgbin"] == \
        [x for x in gaps(report) if x["kind"] == "cgbin"]
    capsys.readouterr()                     # the run's trace lines
    assert main(["cov", "gaps", str(cdb), "--kind", "cgbin", "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["summary"]["cgbin"] == 2
    assert "pss_top::A::ct.cp_v.hi" in {g["id"] for g in doc["gaps"]}
    assert main(["cov", "gaps", str(cdb), "--kind", "cgbin"]) == 0
    assert "covergroup pss_top::A::ct.cp_v: bins not covered: hi(1/2)" \
        in capsys.readouterr().out


def test_unknown_option_is_an_error(tmp_path, monkeypatch):
    """F4.8c: a misspelt or misplaced option is reported at its line."""
    src = tmp_path / "t.pss"
    src.write_text("component pss_top {\n  action A {\n    rand bit[2] a;\n"
                   "    covergroup {\n      option.at_lest = 2;\n"
                   "      cp_a: coverpoint a { option.per_instance = true; }\n"
                   "    } cs;\n  }\n}\n")
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    out = pssc_bc.lower([str(src)], "pss_top::A", [])
    msg = repr(out)
    assert "option.at_lest" in msg and "option.per_instance" in msg, msg


#: struct fields, one nested, sample their structs' covergroups (F4.9, 5c)
_STRUCT_CG = """\
covergroup cg_t(bit[4] v) {
  cp_v: coverpoint v { bins lo = [0..7]; bins hi = [8..15]; }
}
struct In {
  rand bit[4] w;
  covergroup { cp_w: coverpoint w { bins z = [0]; bins nz = [1..15]; } } ci;
}
struct S {
  rand bit[4] v;
  rand In n;
  cg_t cg(v);
}
component pss_top {
  action A {
    rand S s1;
    rand S s2;
    S fixed;
    constraint { s1.v == 3; s2.v == 12; s1.n.w == 0; s2.n.w == 5; }
  }
}
"""


def test_struct_fields_sample_their_covergroups(tmp_path, monkeypatch):
    """F4.9: each struct field (nested too) samples its struct's
    covergroups with the action, as one instance per field
    (``A::s1.cg``) reported under the struct's covergroup type; since 5c
    a non-rand struct field (``fixed``, all zero) is sampled too."""
    monkeypatch.syspath_prepend(str(Path(__file__).resolve().parents[1] / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run as bc_run
    src = tmp_path / "t.pss"
    src.write_text(_STRUCT_CG)
    model = pssc_bc.lower([str(src)], "pss_top::A", [])[2]
    assert model is not None
    cov = Coverage(model)
    cov.add_covergroups(bc_run.run(model, seed=1).covergroups)
    cgs = cov.report()["covergroups"]
    assert sorted(cgs) == ["pss_top::A::fixed.cg", "pss_top::A::fixed.n.ci",
                           "pss_top::A::s1.cg", "pss_top::A::s1.n.ci",
                           "pss_top::A::s2.cg", "pss_top::A::s2.n.ci"]
    assert {n: c.get("type") for n, c in cgs.items()} == {
        "pss_top::A::s1.cg": "cg_t", "pss_top::A::s2.cg": "cg_t",
        "pss_top::A::fixed.cg": "cg_t", "pss_top::A::fixed.n.ci": "In::ci",
        "pss_top::A::s1.n.ci": "In::ci", "pss_top::A::s2.n.ci": "In::ci"}
    assert cgs["pss_top::A::fixed.cg"]["coverpoints"]["cp_v"]["bins"] == {"lo": 1, "hi": 0}
    assert cgs["pss_top::A::fixed.n.ci"]["coverpoints"]["cp_w"]["bins"] == {"z": 1, "nz": 0}
    assert cgs["pss_top::A::s1.cg"]["coverpoints"]["cp_v"]["bins"] == {"lo": 1, "hi": 0}
    assert cgs["pss_top::A::s2.cg"]["coverpoints"]["cp_v"]["bins"] == {"lo": 0, "hi": 1}
    assert cgs["pss_top::A::s1.n.ci"]["coverpoints"]["cp_w"]["bins"] == {"z": 1, "nz": 0}
    assert cgs["pss_top::A::s2.n.ci"]["coverpoints"]["cp_w"]["bins"] == {"z": 0, "nz": 1}
