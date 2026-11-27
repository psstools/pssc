"""A pssunit library other than the bundled one (pssunit-setup request L1-L6).

The library is given as source (recognized: it declares ``pssunit_pkg``) or
with ``sources.set_library`` (``--pssunit-lib``). Its checks are captured
by shape (``check_rewrite._generic``) and decided by the host, its
``skip`` ends a test as SKIP, its mock's back door works on the register
fake, and an import of it that nothing implements stops the run rather
than reading 0 (which passed).
"""
from __future__ import annotations

import pytest

pytest.importorskip("pssparser")
pytest.importorskip("zuspec.be.bc")

from pssc.testing import sources, vm
from pssc.testing.cmd import collect
from pssc.testing.runner import Status, run

_LIB = """\
import std_pkg::*;
package pssunit_pkg {
    import std_pkg::*;
    abstract action test_a { }
    component fixture_c { }
    function void check(bool e, string what = "");
    import target function check;
    function void fail(string msg);
    import target function fail;
    function void skip(string reason);
    import target function skip;
    function void check_eq_s(int[64] a, int[64] b, string what = "");
    import target function check_eq_s;
    function void check_lt_s(int[64] a, int[64] b, string what = "");
    import target function check_lt_s;
    function void check_lt_u(bit[64] a, bit[64] b, string what = "");
    import target function check_lt_u;
    function void check_gt_u(bit[64] a, bit[64] b, string what = "");
    import target function check_gt_u;
    function void check_bits(bit[64] v, bit[64] mask, bit[64] expect, string what = "");
    import target function check_bits;
    BOGUS
}
"""

_MOCK = """\
import std_pkg::*;
import addr_reg_pkg::*;
package pssunit_mock_pkg {
    import addr_reg_pkg::*;
    function bit[32] peek32(addr_handle_t h);
    import target function peek32;
    function void poke32(addr_handle_t h, bit[32] mask, bit[32] val);
    import target function poke32;
    function void check_written(addr_handle_t h, bit[64] mask, bit[64] v, string what = "");
    import target function check_written;
}
"""

_TESTS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
import pssunit_mock_pkg::*;
pure component regs_c : reg_group_c {
    reg_c<bit[32]> csr;
    function bit[64] get_offset_of_instance(string name) {
        match (name) { ["csr"]: return 0; default: return -1; }
    }
}
component pss_top : pssunit_pkg::fixture_c {
    regs_c regs;
    exec init_down { regs.set_handle(make_handle_from_handle(0, 0x1000)); }

    action edges_t : pssunit_pkg::test_a {
        exec body {
            check_eq_s(-1, 0xFFFF_FFFF_FFFF_FFFF);
            check_lt_s(0x8000_0000_0000_0000, 0);
            check_gt_u(0x8000_0000_0000_0000, 0x7FFF_FFFF_FFFF_FFFF);
            check_lt_u(1, 0xFFFF_FFFF_FFFF_FFFF);
        }
    }
    // Calibration: as signed, all-ones is less than 0; as unsigned, not.
    action unsigned_wrong_t : pssunit_pkg::test_a {
        exec body { check_lt_u(0xFFFF_FFFF_FFFF_FFFF, 0); }
    }
    action signed_wrong_t : pssunit_pkg::test_a {
        exec body { check_lt_s(0, 0xFFFF_FFFF_FFFF_FFFF); }
    }
    action bits_t : pssunit_pkg::test_a {
        exec body { bit[64] v = 0xa5; check_bits(v, 0x0f, 0x06); }
    }
    action skip_t : pssunit_pkg::test_a {
        exec body { check(true); skip("not here"); check(false, "never"); }
    }
    action fail_then_skip_t : pssunit_pkg::test_a {
        exec body { check(false, "first"); skip("too late"); }
    }
    action back_door_t : pssunit_pkg::test_a {
        exec body {
            addr_handle_t h = comp.regs.csr.get_handle();
            poke32(h, 0xff, 0x5a);                    // before any access
            check_eq_u(comp.regs.csr.read_val(), 0x5a, "front door sees it");
            poke32(h, 0xf0, 0x30);
            check_eq_u(peek32(h), 0x3a, "masked");
            comp.regs.csr.write_val(0x1234);
            check_written(h, 0xff, 0x34, "logged");
            check_eq_u(peek32(h), 0x1234, "peek");
        }
    }
}
"""


def _suite(tmp_path, bogus: str = ""):
    lib = tmp_path / "lib"
    lib.mkdir(exist_ok=True)
    (lib / "pssunit_pkg.pss").write_text(_LIB.replace("BOGUS", bogus + """
    function void check_eq_u(bit[64] a, bit[64] b, string what = "");
    import target function check_eq_u;"""))
    (lib / "pssunit_mock_pkg.pss").write_text(_MOCK)
    (tmp_path / "tests.pss").write_text(_TESTS)
    return lib


def _run(paths):
    return {r.item.name: r for r in run(collect(paths), seed=1,
                                        platform=vm.load_platform("fake"))}


@pytest.fixture(scope="module")
def results(tmp_path_factory):
    d = tmp_path_factory.mktemp("lib")
    lib = _suite(d)
    # the library given as source, after the tests: recognized and moved first
    return _run([str(d / "tests.pss"), str(lib)])


def test_a_library_given_as_source_is_recognized(tmp_path):
    lib = _suite(tmp_path)
    got = [p.name for p in sources.all_sources([str(tmp_path / "tests.pss"),
                                                str(lib)])]
    assert got == ["pssunit_pkg.pss", "pssunit_mock_pkg.pss",
                   "pssc_capture_pkg.pss", "tests.pss"]
    assert sources.is_library_file(lib / "pssunit_mock_pkg.pss")
    assert not sources.is_library_file(tmp_path / "tests.pss")


def test_two_copies_of_pssunit_pkg_are_refused(tmp_path):
    lib = _suite(tmp_path)
    other = tmp_path / "other"
    other.mkdir()
    (other / "pssunit_pkg.pss").write_text("package pssunit_pkg { }\n")
    sources.set_library([lib / "pssunit_pkg.pss", lib / "pssunit_mock_pkg.pss"])
    try:
        with pytest.raises(sources.SourceSpecError, match="only one may load"):
            sources.all_sources([str(tmp_path / "tests.pss"), str(other)])
        # the library's own files given again as source are not a second copy
        got = sources.all_sources([str(tmp_path / "tests.pss"), str(lib)])
        assert [p.name for p in got][-1] == "tests.pss" and len(got) == 4
    finally:
        sources.set_library(None)


def test_64_bit_edges_pass(results):
    r = results["edges_t"]
    assert r.status is Status.PASS, r.detail
    assert (r.checks_passed, r.checks_failed) == (4, 0)


@pytest.mark.parametrize("name,shown", [
    ("unsigned_wrong_t", "check_lt_u: -1 (0xffffffffffffffff) < 0 (0x0)"),
    ("signed_wrong_t", "check_lt_s: 0 (0x0) < -1 (0xffffffffffffffff)"),
])
def test_signedness_is_the_checks(results, name, shown):
    r = results[name]
    assert r.status is Status.FAIL, r.detail
    assert shown in str(r.detail)


def test_a_three_operand_check_is_captured(results):
    r = results["bits_t"]
    assert r.status is Status.FAIL, r.detail
    detail = str(r.detail)
    assert "check_bits: 0xa5 & 0xf is 0x5, expected 0x6" in detail
    # the failure card shows the call as written and each operand's value
    assert "check_bits(v, 0x0f, 0x06)" in detail
    values = [ln.strip(" │") for ln in detail.splitlines()[-3:]]
    assert values == ["165│(0xa5)", "15 (0xf)", "6"], detail


def test_skip_ends_the_test_as_skip(results):
    r = results["skip_t"]
    assert r.status is Status.SKIP, r.detail
    assert r.detail == "not here"
    assert (r.checks_passed, r.checks_failed) == (1, 0)


def test_a_failure_before_skip_still_fails(results):
    r = results["fail_then_skip_t"]
    assert r.status is Status.FAIL, r.detail


def test_the_back_door_by_handle(results):
    r = results["back_door_t"]
    assert r.status is Status.PASS, r.detail
    assert (r.checks_passed, r.checks_failed) == (4, 0)


def test_an_unimplemented_library_import_is_an_error_not_a_pass(tmp_path):
    lib = _suite(tmp_path, bogus="""
    function void check_bogus(int[64] a, string what = "");
    import target function check_bogus;""")
    (tmp_path / "tests.pss").write_text(_TESTS.replace(
        "check_lt_u(1, 0xFFFF_FFFF_FFFF_FFFF);", "check_bogus(1);"))
    r = _run([str(tmp_path / "tests.pss"), str(lib)])["edges_t"]
    assert r.status is Status.ERROR, r.detail
    assert "pssunit_pkg::check_bogus" in str(r.detail)
