"""Per-instance coverage collection (LRM 18.7, plan 5d): with
``option.per_instance = true`` a covergroup reached by a contiguous path of
named handles from the root action collects into its own instance
(``entry.a1.cg``); one reached through an anonymous traversal (``do A``)
collects into the type's."""
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _run(tmp_path, pss: str, action: str):
    """Run ``action`` once on bc: its covergroup reports, by name."""
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.run import RunOpts, run

    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    _outcome, _detail, model = pssc_bc.lower([str(src)], action, diags)
    assert model is not None, diags
    model = ZbcModel.from_bytes(model.to_bytes())
    r = run(model, None, None, 1,
            RunOpts(solve_backend=NativeBlobBackend(), out=lambda _l: None))
    assert r.ok, r.error
    return r.covergroups


#: LRM Example 185
_EX185 = """
enum mode_e { M0, M1, M2 }
component pss_top {
  action A {
    rand mode_e mode;
    covergroup {
      option.per_instance = true;
      coverpoint mode;
    } cg;
  }
  action entry {
    A a1;
    activity {
      repeat (4) { a1; }
      repeat (10) { do A; }
    }
  }
}
"""


def test_named_handle_collects_per_instance(tmp_path):
    """Ex 185: four samples in ``entry.a1.cg``, ten in the type's ``A::cg``."""
    cgs = _run(tmp_path, _EX185, "pss_top::entry")
    inst = [k for k in cgs if k.endswith("a1.cg")]
    assert len(inst) == 1, sorted(cgs)
    assert cgs[inst[0]]["samples"] == 4, cgs[inst[0]]
    assert cgs["pss_top::A::cg"]["samples"] == 10, sorted(cgs)
    assert cgs[inst[0]].get("type") == "pss_top::A::cg", cgs[inst[0]]


def test_nested_named_path_and_cross(tmp_path):
    """A named handle inside a named compound has its own instance
    (``entry.m.a.cg``); a cross is binned per instance too; the anonymous
    ``do A`` inside ``mid`` stays per type."""
    pss = """
component pss_top {
  action A {
    rand bit[1] x; rand bit[1] y;
    covergroup {
      option.per_instance = true;
      cp_x: coverpoint x; cp_y: coverpoint y;
      xy: cross cp_x, cp_y;
    } cg;
  }
  action mid { A a; A b; activity { a; b; do A; } }
  action entry { mid m; activity { m; } }
}
"""
    cgs = _run(tmp_path, pss, "pss_top::entry")
    assert {k: v["samples"] for k, v in cgs.items()} == {
        "pss_top::A::cg": 1, "entry.m.a.cg": 1, "entry.m.b.cg": 1}, cgs
    xy = cgs["entry.m.a.cg"]["crosses"]["xy"]["bins"]
    assert sum(xy.values()) == 1, xy


def test_ucis_files_instances_under_their_type(tmp_path):
    """In the ``.cdb`` an instance is a covergroup of its type's component,
    named by its path, with ``pssunit.type``."""
    import pytest
    pytest.importorskip("covsight.core")
    from covsight.core.api import ScopeTypeT
    from covsight.core.ncdb.ncdb_reader import NcdbReader
    from pssc.testing.cov_ucis import write_cdb

    cgs = _run(tmp_path, _EX185, "pss_top::entry")
    out = tmp_path / "cov.cdb"
    write_cdb({"covergroups": cgs}, str(out))
    db = NcdbReader().read(str(out))
    insts = {s.getScopeName(): s for s in db.scopes(ScopeTypeT.INSTANCE)}
    got = {s.getScopeName(): s for s in insts["pss_top"].scopes(ScopeTypeT.COVERGROUP)}
    assert set(got) == {"A::cg", "entry.a1.cg"}, (sorted(insts), sorted(got))
    assert got["entry.a1.cg"].getAttribute("pssunit.type") == "pss_top::A::cg"
    assert got["entry.a1.cg"].getAttribute("pssunit.samples") == "4"


def test_report_sums_instances_into_the_type(tmp_path):
    """COV-COL.1: ``pssc cov report`` gives ``A::cg`` a type total of all 14
    traversals of Ex 185 (``entry.a1.cg``'s 4 and the 10 ``do A``), from the
    run's report and from its ``.cdb``; the collections stay apart."""
    from pssc.devenv.cov_cmd import load_cdb, totals
    cgs = _run(tmp_path, _EX185, "pss_top::entry")
    t = totals({"covergroups": cgs})
    assert [(g["name"], g["samples"], g["instances"]) for g in t["types"]] == [
        ("pss_top::A::cg", 14, ["entry.a1.cg"])], t["types"]
    assert {g["name"] for g in t["covergroups"]} == {"pss_top::A::cg", "entry.a1.cg"}
    import pytest
    pytest.importorskip("covsight.core")
    from pssc.testing.cov_ucis import write_cdb
    out = tmp_path / "cov.cdb"
    write_cdb({"covergroups": cgs}, str(out))
    t = totals(load_cdb(str(out)))
    assert [(g["name"], g["samples"]) for g in t["types"]] == [
        ("pss_top::A::cg", 14)], t["types"]


def test_covergroup_type_instances_roll_up(tmp_path):
    """Two instances of a covergroup type keep their own collections
    (``A::cx``, ``A::cy``) and add up in the type's total (``cg_t``)."""
    from pssc.devenv.cov_cmd import totals
    pss = """
component pss_top {
  covergroup cg_t(bit[2] v) { coverpoint v; }
  action A {
    rand bit[2] x; rand bit[2] y;
    cg_t cx(x);
    cg_t cy(y);
  }
  action entry { activity { repeat (3) { do A; } } }
}
"""
    cgs = _run(tmp_path, pss, "pss_top::entry")
    t = totals({"covergroups": cgs})
    assert len(t["types"]) == 1, t["types"]
    g = t["types"][0]
    assert g["name"] == cgs["pss_top::A::cx"]["type"], (g, sorted(cgs))
    assert (g["samples"], g["instances"]) == (6, ["pss_top::A::cx", "pss_top::A::cy"])
    assert cgs["pss_top::A::cx"]["samples"] == 3
