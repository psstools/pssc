"""A member of a call's result, and ``this.x`` past a local (pssunit retest 2).

``comp.regs.csr.read().done`` stopped bc ("reference through ExprCall");
the call is now made into its result temporary and the member read there.

``this.x`` in an exec block read a local ``x`` that shadows the attribute:
the front end writes a local as ``ExprRefLocal`` and ``this.x`` as
``self.x``, but bc looked ``self.x`` up in scope first, as it must for a
function's parameter (written ``self.p`` too). In a function, ``this.x``
past a PARAMETER ``x`` cannot be told from ``x`` in the IR, so ast2ir
refuses it.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc import driver
from pssc.testing.cmd import collect
from pssc.testing.runner import Status, run

_SRC = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct csr_s : packed_s<> { bit[1] en; bit[1] done; bit[30] rsvd; }
struct in_s { bit[8] a; bit[8] b; }
struct out_s { in_s i; bit[8] c; }
struct p_s { int a; }
pure component regs_c : reg_group_c {
    reg_c<csr_s> csr;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["csr"]: return 0; default: return -1; }
    }
}
component pss_top {
    regs_c regs;
    int x = 3;
    exec init_down { regs.set_handle(make_handle_from_handle(0, 0x1000)); }
    function out_s mk(bit[8] v) { out_s o; o.i.a = v; o.i.b = v + 1; o.c = v + 2; return o; }
    function int h() { int x = 4; return this.x; }
    function int k() { int x = 4; return x; }
    function int g(int x) { return x; }

    action reg_field_t : pssunit_pkg::test_a {
        exec body {
            comp.regs.csr.write_val(2);
            check(comp.regs.csr.read().done == 1, "done");
            check(comp.regs.csr.read().en == 0, "en");
        }
    }
    action nested_t : pssunit_pkg::test_a {
        exec body {
            check(comp.mk(5).i.b == 6, "i.b");
            check(comp.mk(5).c == 7, "c");
            int s = comp.mk(1).i.a + comp.mk(2).i.a;
            check(s == 3, "sum");
        }
    }
    action call_wrong_t : pssunit_pkg::test_a {
        exec body { check(comp.mk(5).c == 8, "calibration"); }
    }

    action this_read_t : pssunit_pkg::test_a {
        int x = 3;
        exec body { int x = 4; int y = this.x; check(y == 3, "this.x"); check(x == 4, "x"); }
    }
    action this_write_t : pssunit_pkg::test_a {
        int x = 3;
        exec body { int x = 4; this.x = 7; check(x == 4, "local"); check(this.x == 7, "field"); }
    }
    action this_struct_t : pssunit_pkg::test_a {
        p_s p;
        exec body { p.a = 1; p_s p; p.a = 2; check(this.p.a == 1, "field"); check(p.a == 2, "local"); }
    }
    action no_shadow_t : pssunit_pkg::test_a {
        int x = 3;
        exec body { check(this.x == 3, "a"); check(x == 3, "b"); x = 9; check(this.x == 9, "c"); }
    }
    action fn_t : pssunit_pkg::test_a {
        exec body {
            check(comp.h() == 3, "this.x over a function local");
            check(comp.k() == 4, "the local");
            check(comp.g(10) == 10, "the parameter");
        }
    }
}
"""


def _run(tmp_path):
    src = tmp_path / "suite.pss"
    src.write_text(_SRC)
    return {r.item.name: r for r in run(collect([str(src)]), seed=1)}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    return _run(tmp_path_factory.mktemp("cm"))


@pytest.mark.parametrize("name,checks", [
    ("reg_field_t", 2), ("nested_t", 3),
    ("this_read_t", 2), ("this_write_t", 2), ("this_struct_t", 2),
    ("no_shadow_t", 3), ("fn_t", 3)])
def test_passes(results, name, checks):
    r = results[name]
    assert r.status is Status.PASS, r.detail
    assert (r.checks_passed, r.checks_failed) == (checks, 0)


def test_a_member_of_the_wrong_value_fails(results):
    r = results["call_wrong_t"]
    assert r.status is Status.FAIL
    assert (r.checks_passed, r.checks_failed) == (0, 1)


def test_scope_first_lookup_reads_the_local(tmp_path, monkeypatch):
    # Calibration: with ``self.x`` looked up in scope first, as before the
    # fix, this.x reads the shadowing local.
    from zuspec.be.bc.lower import procedural
    monkeypatch.setattr(procedural, "_this_lookup", procedural._lookup)
    got = _run(tmp_path)
    assert got["this_read_t"].status is Status.FAIL
    assert got["fn_t"].status is Status.FAIL


def test_this_past_a_parameter_is_refused(tmp_path):
    src = tmp_path / "p.pss"
    src.write_text("""\
component pss_top {
  int x = 3;
  function int f(int x) { return this.x; }
}
""")
    with pytest.raises(driver.CompileError) as ei:
        collect([str(src)])
    assert any("line 3: 'this.x' where parameter 'x' shadows the attribute"
               in str(e) for e in ei.value.errors), ei.value.errors
