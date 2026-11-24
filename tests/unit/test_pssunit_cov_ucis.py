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
    assert cs["options"] == {"per_instance": True}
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


#: rand struct fields, one nested, sample their structs' covergroups (F4.9)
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
    """F4.9: each rand struct field (nested too) samples its struct's
    covergroups when the action is solved, as one instance per field
    (``A::s1.cg``) reported under the struct's covergroup type; a
    non-rand struct field is not sampled."""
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
    assert sorted(cgs) == ["pss_top::A::s1.cg", "pss_top::A::s1.n.ci",
                           "pss_top::A::s2.cg", "pss_top::A::s2.n.ci"]
    assert {n: c.get("type") for n, c in cgs.items()} == {
        "pss_top::A::s1.cg": "cg_t", "pss_top::A::s2.cg": "cg_t",
        "pss_top::A::s1.n.ci": "In::ci", "pss_top::A::s2.n.ci": "In::ci"}
    assert cgs["pss_top::A::s1.cg"]["coverpoints"]["cp_v"]["bins"] == {"lo": 1, "hi": 0}
    assert cgs["pss_top::A::s2.cg"]["coverpoints"]["cp_v"]["bins"] == {"lo": 0, "hi": 1}
    assert cgs["pss_top::A::s1.n.ci"]["coverpoints"]["cp_w"]["bins"] == {"z": 1, "nz": 0}
    assert cgs["pss_top::A::s2.n.ci"]["coverpoints"]["cp_w"]["bins"] == {"z": 0, "nz": 1}
