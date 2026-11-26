"""``ref C`` as an ACTION's field on bc (pssunit request, P8).

A mock-control action names the register it acts on by a reference, set by
the traversal's inline initializer and called through in its body:

    action stimulate32_a { ref reg_sized_c<32> reg; ...
        exec body { stimulate32(reg.get_handle(), mask, val); } }
    do stimulate32_a {.reg = comp.regs.csr, .mask = 2, .val = 2};

The field is set in the parent's frame and read in the child's, so both must
number instances from the root (a static frame). It starts null. A
``ref reg_sized_c<SZ>`` refers to a register of that width, whatever its
value type (21.14.1); its methods reach the register through the group the
component tree places it in. The fixture is often generic
(``component W<component T> : T``), so the test runs that shape too.
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc.testing.cmd import collect
from pssc.testing.runner import Status, run

from .test_activity_bc_runs import trace

_COMPS = """\
import std_pkg::*;
component sub_c { int v; function int get() { return v + 100; } }
component pss_top {
  sub_c s1, s2;
  exec init_down { s1.v = 1; s2.v = 2; }
  action A {
    ref sub_c r;
    int k;
    exec body {
      if (r == null) { message(NONE, "null k=%d", k); }
      else { message(NONE, "r=%d %d s2=%d k=%d", r.v, r.get(), r == comp.s2, k); }
    }
  }
  action T { activity { ACT } }
}
"""


@pytest.mark.parametrize("act,want", [
    ("do A {.r = comp.s2, .k = 5};", ["r=2 102 s2=1 k=5"]),
    ("do A;", ["null k=0"]),                      # a ref field starts null
    ("A a; a {.r = comp.s1};", ["r=1 101 s2=0 k=0"]),
    ("do A {.r = comp.s1}; do A; do A {.r = comp.s2};",
     ["r=1 101 s2=0 k=0", "null k=0", "r=2 102 s2=1 k=0"]),
])
def test_an_action_ref_field_is_set_by_its_traversal(act, want):
    assert trace(_COMPS.replace("ACT", act)) == want


_REGS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct csr_s : packed_s<> { bit[1] en; bit[1] done; bit[30] rsvd; }
pure component regs_c : reg_group_c {
    reg_c<csr_s> a;
    reg_c<csr_s> b;
    reg_c<bit[16], READWRITE, 16> h;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["a"]: return 0; ["b"]: return 4; ["h"]: return 8;
                       default: return -1; }
    }
}
component dev_c { regs_c regs; }

package wrap_pkg {
    import std_pkg::*;
    import addr_reg_pkg::*;
    // The pssunit fixture shape: a generic wrapping the component under test.
    component fx_c<component BaseT> : BaseT {
        action put_a {
            ref reg_sized_c<32> reg;
            bit[32] val;
            exec body { reg.write_val(val); }
        }
        action poke_a {
            ref reg_sized_c<32> reg;
            bit[32] val;
            exec body { write32(reg.get_handle(), val); }
        }
    }
}

component dev_fx_c : wrap_pkg::fx_c<dev_c> {
    action chk_a {
        bit[32] a; bit[32] b;
        exec body {
            check(comp.regs.a.read_val() == a, "a");
            check(comp.regs.b.read_val() == b, "b");
        }
    }
    action rd_a {
        ref reg_sized_c<32> reg;
        bit[32] want;
        exec body { check(reg.read_val() == want, "read through the reference"); }
    }
    action put_b_t : pssunit_pkg::test_a {
        activity { do put_a {.reg = comp.regs.b, .val = 0x5a}; do chk_a {.a = 0, .b = 0x5a}; }
    }
    action poke_a_t : pssunit_pkg::test_a {
        activity { do poke_a {.reg = comp.regs.a, .val = 3}; do chk_a {.a = 3, .b = 0}; }
    }
    action read_back_t : pssunit_pkg::test_a {
        activity { do put_a {.reg = comp.regs.a, .val = 7}; do rd_a {.reg = comp.regs.a, .want = 7}; }
    }
    // Calibration: the write went to b, so a check of a fails.
    action wrong_reg_t : pssunit_pkg::test_a {
        activity { do put_a {.reg = comp.regs.b, .val = 9}; do chk_a {.a = 9, .b = 9}; }
    }
    action null_t : pssunit_pkg::test_a {
        activity { do put_a {.val = 1}; }
    }
}
"""


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    src = tmp_path_factory.mktemp("aref") / "suite.pss"
    src.write_text(_REGS)
    return {r.item.name: r for r in run(collect([str(src)]), seed=3)}


@pytest.mark.parametrize("name,checks", [
    ("put_b_t", 2), ("poke_a_t", 2), ("read_back_t", 1)])
def test_a_register_reference_reaches_its_register(results, name, checks):
    r = results[name]
    assert r.status is Status.PASS, r.detail
    assert (r.checks_passed, r.checks_failed) == (checks, 0)


def test_a_register_reference_reaches_only_its_register(results):
    r = results["wrong_reg_t"]
    assert r.status is Status.FAIL, r.detail
    assert (r.checks_passed, r.checks_failed) == (1, 1)


def test_a_null_register_reference_is_a_located_error(results):
    r = results["null_t"]
    assert r.status is Status.ERROR
    assert "component reference 'reg' is null" in str(r.detail)


def test_a_register_of_another_width_is_refused(tmp_path):
    src = tmp_path / "w.pss"
    src.write_text(_REGS.replace(
        "action null_t", "action narrow_t : pssunit_pkg::test_a {\n"
        "        activity { do put_a {.reg = comp.regs.h, .val = 1}; }\n    }\n"
        "    action null_t"))
    r = {x.item.name: x for x in run(collect([str(src)]), seed=3)}["narrow_t"]
    assert r.status is Status.ERROR
    assert "16-bit register is not a reference to reg_sized_c<32>" in str(r.detail)
