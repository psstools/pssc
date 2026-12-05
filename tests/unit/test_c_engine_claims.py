"""Address claims on the C engine (c-engine-catchup-plan A9b): an action
object whose action claims a transparent and a contiguous address gets the
same addresses as on the Python engine, call after call and with two calls
live at once (be-bc interp/activation.py ``_addr_claim``, ``_apart``,
``_addr_place``)."""
import pytest

from .test_c_engine_catalog import _build, _engines
from .test_c_engine_handles import _C, _Py

pytest.importorskip("zuspec.rt.eng.host")

CLAIMS = """\
import addr_reg_pkg::*;
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x1000; r.addr = 0x1000;
    (void)mem.add_region(r);
  }
  action xfer {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.alignment == 16;
    rand addr_claim_s<> d;
    constraint d.size == 32; constraint d.alignment == 16;
    bit[64] dh;
    exec body { dh = addr_value(make_handle_from_claim(d)); }
  }
}
"""


@pytest.fixture(scope="module")
def claims(tmp_path_factory):
    d = tmp_path_factory.mktemp("claims")
    (d / "m.pss").write_text(CLAIMS)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::xfer"], d / "m.zbc")


def _claims_script(x):
    """Calls on action objects that claim: the transparent claim's address
    (solved, apart from live claims) and the contiguous one's (placed
    first-fit after the solve, read through make_handle_from_claim)."""
    out = []
    o = out.append
    r = x.new("pss_top")
    a = x.new("pss_top::xfer", r)
    for _ in range(2):
        k = x.start(a)
        o(x.run(k))
        o([x.field(a, f) for f in ("c.addr", "c.size", "d.size", "dh")])
        x.end(k)
    b = x.new("pss_top::xfer", r)
    k1, k2 = x.start(a), x.start(b)
    o([x.run(k1), x.run(k2)])
    o([x.field(h, f) for h in (a, b) for f in ("c.addr", "dh")])
    x.end(k1)
    x.end(k2)
    return out


def test_claims_match_pyvm(claims):
    py, c = _engines(claims)
    want = _claims_script(_Py(py))
    assert want[0] == 0 and want[1][1:3] == [64, 32]
    assert want[1][0] % 16 == 0 and 0x1000 <= want[1][0] < 0x2000 - 64
    assert want[1][3] % 16 == 0 and 0x1000 <= want[1][3] < 0x2000 - 32
    assert _claims_script(_C(c, py.session.seed)) == want


TRANSPARENT = """\
import addr_reg_pkg::*;
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x80; r.addr = 0x1000;
    (void)mem.add_region(r);
  }
  action xfer {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.alignment == 16;
  }
  action two {
    xfer a, b, s;
    activity { parallel { a; b; } s; }
  }
  action pxfer {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.alignment == 16;
    constraint default c.permanent == true;
  }
  action perm2 { activity { repeat (2) do pxfer; } }
  action perm3 { activity { repeat (3) do pxfer; } }
}
"""


@pytest.fixture(scope="module")
def transparent(tmp_path_factory):
    d = tmp_path_factory.mktemp("transparent")
    (d / "m.pss").write_text(TRANSPARENT)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::two",
                      "--export-action", "pss_top::perm2",
                      "--export-action", "pss_top::perm3"], d / "m.zbc")


def _transparent_script(x):
    """Transparent claims only (A9b1): two live at once in a parallel kept
    apart, then one after them; call after call (each call its own ledger),
    on several objects (each its own seed). The region holds just two
    claims: a and b can only be 0x1000 and 0x1040. The build keeps a and b
    apart already (distinct nodes); the ledger's part is checked below."""
    out = []
    r = x.new("pss_top")
    for h in [x.new("pss_top::two", r) for _ in range(6)]:
        for _ in range(2):
            k = x.start(h)
            out.append(x.run(k))
            out.append([x.field(h, f + ".c.addr") for f in "abs"])
            x.end(k)
    return out


def test_transparent_claims_match_pyvm(transparent):
    py, c = _engines(transparent)
    want = _transparent_script(_Py(py))
    assert want[0::2] == [0] * 12
    assert all(sorted((a, b)) == [0x1000, 0x1040] for a, b, _ in want[1::2]), want
    assert len({tuple(v) for v in want[1::2]}) > 1, want
    assert _transparent_script(_C(c, py.session.seed)) == want


def _permanent_script(x, t):
    """A permanent claim lasts to the end of the test (LRM 24.8.5; on pyvm,
    the engine's life), and one node solved again (a repeat) is kept out of
    it only by the run's ledger (ir-core action_tree.py ``_claim_disjoint``
    covers distinct nodes): two fit in the region, a third does not."""
    h = x.new("pss_top::" + t, x.new("pss_top"))
    k = x.start(h)
    return x.run(k)


@pytest.mark.parametrize("t,want", [("perm2", 0), ("perm3", -1)])
def test_permanent_claims_kept_apart_match_pyvm(transparent, t, want):
    py, c = _engines(transparent)
    assert _permanent_script(_Py(py), t) == want
    assert _permanent_script(_C(c, py.session.seed), t) == want


PLACE = """\
import addr_reg_pkg::*;
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 0x1000;
    (void)mem.add_region(r);
  }
  action around {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.addr == 0x1000;
    rand addr_claim_s<> d;
    constraint d.size == 32; constraint d.alignment == 64;
    bit[64] dh;
    exec body { dh = addr_value(make_handle_from_claim(d)); }
  }
  action full {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 0xe0; constraint c.addr == 0x1000;
    rand addr_claim_s<> d;
    constraint d.size == 32; constraint d.alignment == 64;
  }
}
"""


@pytest.fixture(scope="module")
def place(tmp_path_factory):
    d = tmp_path_factory.mktemp("place")
    (d / "m.pss").write_text(PLACE)
    return _build(d, ["m.pss", "--api", "--root", "pss_top",
                      "--export-action", "pss_top::around",
                      "--export-action", "pss_top::full"], d / "m.zbc")


def _place_script(x):
    """A contiguous claim is placed first-fit around the live transparent
    claim of its own action, aligned (0x1040), or is a run error when no
    aligned place is left in the region (pyvm ``_addr_place``)."""
    r = x.new("pss_top")
    a, f = x.new("pss_top::around", r), x.new("pss_top::full", r)
    k = x.start(a)
    out = [x.run(k), x.field(a, "dh")]
    x.end(k)
    out.append(x.run(x.start(f)))
    return out


def test_contiguous_claims_placed_around_live_match_pyvm(place):
    py, c = _engines(place)
    want = _place_script(_Py(py))
    assert want == [0, 0x1040, -1], want
    assert _place_script(_C(c, py.session.seed)) == want


def _owner_script(x, report):
    """A11b2: bench reports naming an address in the contiguous claim after
    its action released it (evidence ownership; pyvm ``VM.owners`` and the
    shim's ``attribution_line``), and one no claim covers."""
    r = x.new("pss_top")
    a = x.new("pss_top::xfer", r)
    k = x.start(a)
    x.run(k)
    dh = x.field(a, "dh")
    out = [report({"severity": "error", "id": "mem", "msg": "inside",
                   "keys": {"addr": "'h%x" % (dh + 8), "size": 4}})]
    x.end(k)
    out.append(report({"severity": "error", "id": "mem.corrupt", "msg": "late",
                       "keys": {"addr": "0x%x" % dh, "size": "4"}}))
    out.append(report({"severity": "error", "id": "far", "msg": "elsewhere",
                       "keys": {"addr": 16}}))
    return out


def test_report_blames_the_claim_owner_as_pyvm(claims):
    import json
    import sys
    py, c = _engines(claims)
    line = sys.modules[type(py).__module__].attribution_line

    def py_report(d):
        return line(py.session.vm.bench_report("bench", d["severity"], d["msg"],
                                               d["id"], time=5, keys=d["keys"]))

    want = _owner_script(_Py(py), py_report)
    assert "(ownership" in want[0] and ", released)" in want[1], want
    assert want[2].endswith("no PSS action in flight"), want
    got = _owner_script(_C(c, py.session.seed),
                        lambda d: c.report("bench", 5, json.dumps(d))[1])
    assert got == want
