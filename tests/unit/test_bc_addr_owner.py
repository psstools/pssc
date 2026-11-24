"""F7.7a: a bench report that names an address is attributed to the action
whose address claim owns it (evidence ``ownership``, attribution A3), live
claims before released ones, after a tag and before the actions in flight."""
from __future__ import annotations

import pytest

from pssc import driver
from pssc.testing import bc_session, sources

MODEL = """\
import addr_reg_pkg::*;
component pss_top {
  transparent_addr_space_c<> mem;
  function void probe(bit[64] a) { }
  exec init_down {
    transparent_addr_region_s<> r;
    r.addr = 0x4000; r.size = 0x1000;
    (void)mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 0x100;
    exec body { comp.probe(c.addr); }
  }
  action B { exec body { comp.probe(0); } }
  action T { A a1; A a2; B b; activity { a1; a2; b; } }
}
"""


@pytest.fixture(scope="module")
def model(tmp_path_factory):
    p = tmp_path_factory.mktemp("own") / "m.pss"
    p.write_text(MODEL)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "pss_top", debug=True)


def _run(model, monkeypatch, report):
    """Run T; each probe(a) call runs ``report(vm, n, a)``."""
    from zuspec.be.bc.interp.vm import VM
    vms, calls = [], []
    init = VM.__init__

    def capture(self, *a, **k):
        init(self, *a, **k)
        vms.append(self)
    monkeypatch.setattr(VM, "__init__", capture)

    def probe(a):
        calls.append(a)
        report(vms[-1], len(calls), a)
    entry = next(i for i, c in enumerate(model.coros) if c.name == "T")
    result, _ = bc_session.run(model, entry, 1, out=lambda line: None,
                               bindings={"pss_top::probe": probe})
    assert len(calls) == 3
    return result, calls, vms[-1].bench_reports


def test_a_bench_error_at_a_claimed_address_names_its_owner(model, monkeypatch):
    def report(vm, n, a):
        if n == 1:
            vm.bench_report("bench", "error", "corrupt", id="mem.check",
                            keys={"addr": "'h%x" % (a + 4)})
    result, calls, reps = _run(model, monkeypatch, report)
    assert result.verdict == "bench_fail"
    [r] = reps
    assert r["stim"] == "T#0.a1#0"
    assert r["suspects"][0] == {"stim": "T#0.a1#0",
                                "evidence": ["ownership", "temporal"]}
    [o] = r["owners"]
    assert (o["addr"], o["size"], o["live"], o["space"]) == (calls[0], 0x100, True, "mem")
    assert o["type"].endswith("A")


def test_a_late_write_names_the_released_owner_before_the_action_in_flight(
        model, monkeypatch):
    # b claims nothing: an access to a1's region while b runs is a1's,
    # released, unless a2 took the same addresses (then a2 first, live
    # claims before released ones)
    def report(vm, n, a):
        if n == 3:
            vm.bench_report("bench", "error", "corrupt", keys={"addr": seen[0]})
    seen = []

    def rep(vm, n, a):
        seen.append(a)
        report(vm, n, a)
    _, calls, reps = _run(model, monkeypatch, rep)
    [r] = reps
    owners = [(o["stim"], o["live"]) for o in r["owners"]]
    assert ("T#0.a1#0", False) in owners
    assert all(not live for _, live in owners)          # a1, a2 have ended
    assert r["suspects"][0]["evidence"] == ["ownership"]
    assert r["suspects"][-1] == {"stim": "T#0.b#0", "evidence": ["temporal"]} or \
        r["suspects"][-1]["stim"] == "T#0"


def test_a_tag_outranks_ownership(model, monkeypatch):
    def report(vm, n, a):
        if n == 2:
            vm.bench_report("bench", "error", "x", keys={"stim": "T#0", "addr": a})
    _, _, [r] = _run(model, monkeypatch, report)
    assert [s["stim"] for s in r["suspects"]][:2] == ["T#0", "T#0.a2#0"]
    assert r["suspects"][0]["evidence"] == ["tag", "temporal"]


def test_an_address_no_claim_holds_has_no_owner(model, monkeypatch):
    def report(vm, n, a):
        if n == 1:
            vm.bench_report("bench", "error", "x", keys={"addr": "0x10"})
    _, _, [r] = _run(model, monkeypatch, report)
    assert "owners" not in r
    assert r["suspects"][0]["evidence"] == ["temporal"]


def test_the_log_line_names_the_owner_and_its_region():
    from zuspec.be.bc.share.py.pssvm_dpi_shim import attribution_line
    r = {"kind": "bench", "severity": "error", "id": "mem.check",
         "stim": "T#0.a1#0", "in_flight": [{"stim": "T#0", "type": "T"}],
         "suspects": [{"stim": "T#0.a1#0", "evidence": ["ownership"]}],
         "owners": [{"stim": "T#0.a1#0", "type": "pss_top::A", "space": "pss_top.mem",
                     "addr": 0x4000, "size": 0x100, "live": False}]}
    assert attribution_line(r) == (
        "PSSVM: bench error mem.check: action A pss#T#0.a1#0 (ownership of "
        "pss_top.mem [0x4000, 0x4100), released); in flight: pss#T#0 T")


@pytest.mark.parametrize("v, n", [(5, 5), ("'h1F", 31), ("0x10", 16), ("12", 12),
                                  ("'h1_0", 16), (None, None), ("x", None), (True, None)])
def test_key_int(v, n):
    from zuspec.be.bc.interp.vm import _key_int
    assert _key_int(v) == n
