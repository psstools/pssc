"""Address claims (LRM 24.8) on bc (F7.2/F7.3).

A claim solved as a plain struct would get a free ``addr``: no region, no
alignment, no non-overlap. The transparent claims of one action are placed at
solve time: inside an allocatable region of their space, aligned, and disjoint
from each other; contiguous claims (``addr_claim_s``) are placed first-fit by
the run after the solve. Claims bc does not place yet (a claim inside a
struct field) are refused as UNSUPPORTED, located at the claim, not lowered
silently. Claims of actions that may run at once (branches of a ``parallel``
or ``schedule``, or one action inside another) are disjoint too; claims of
actions in sequence may share addresses.
"""
from __future__ import annotations

import pytest

from pssc.testing.cmd import collect
from pssc.testing.runner import Kind, Status, run

SUITE = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct buf_s {
  rand transparent_addr_claim_s<> c;
}
component pss_top {
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x1000; r.addr = 0xa0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand addr_claim_s<> c;
    constraint c.size == 64;
  }
  action t_claim : test_a { activity { do A; } }
}
component nested_c {
  transparent_addr_space_c<> sys_mem;
  action B {
    rand buf_s b;
  }
  action t_nested : test_a { activity { do B; } }
}
component plain_c {
  transparent_addr_space_c<> sys_mem;
  action C {
    rand bit[64] addr;
  }
  action t_plain : test_a { activity { do C; } }
}
"""


@pytest.fixture
def results(tmp_path, monkeypatch):
    (tmp_path / "t.pss").write_text(SUITE)
    monkeypatch.chdir(tmp_path)
    return {r.item.name: r for r in run(collect(["t.pss"]), seed=1,
                                        regressions=None)}


def test_a_contiguous_claim_in_a_transparent_space_runs(results):
    # addr_claim_s needs no transparent space: the run places it first-fit
    # in the space's region (F7.3e2); it was refused before.
    r = results["t_claim"]
    assert r.status is Status.PASS, r.detail


def test_a_claim_inside_a_struct_is_refused(results):
    r = results["t_nested"]
    assert (r.status, r.kind) == (Status.ERROR, Kind.UNSUPPORTED)
    assert "address claim 'b.c'" in r.detail


def test_a_component_without_claims_still_runs(results):
    # The image is per component: a refused claim anywhere in one refuses all
    # its tests, but not another component's.
    assert results["t_plain"].status is Status.PASS


# --- F7.2b: the build's memory map -------------------------------------------

MAP = """\
import addr_reg_pkg::*;
struct my_trait_s : addr_trait_s { bit[8] kind; }
component sub_c {
  contiguous_addr_space_c<> scratch;
  addr_handle_t buf;
  exec init_down {
    addr_region_s<> s;
    s.size = 0x800; s.tag = "scratch";
    buf = scratch.add_region(s);
  }
}
component top_c {
  transparent_addr_space_c<> sys_mem;
  transparent_addr_space_c<my_trait_s> dev;
  addr_handle_t ram;
  sub_c subs[2];
  exec init_down {
    transparent_addr_region_s<> r;
    transparent_addr_region_s<> mmio;
    transparent_addr_region_s<my_trait_s> d;
    r.size = 0x1000; r.addr = 0xa0000000; r.tag = "ram";
    ram = sys_mem.add_region(r);
    mmio.size = 4 * 0x100; mmio.addr = 0x40000000 | 0x100;
    (void)sys_mem.add_nonallocatable_region(mmio);
    d.size = 64; d.addr = 0x10; d.trait.kind = 3;
    (void)dev.add_region(d);
  }
  function int f() { return 0; }
}
"""


def _line(needle, text=MAP):
    return next(i for i, ln in enumerate(text.splitlines(), 1) if needle in ln)


def _memmap(tmp_path, text):
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(text)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session.lower(c, "top_c").memmap


def test_the_build_lists_spaces_and_constant_regions(tmp_path):
    mm = _memmap(tmp_path, MAP)
    assert [(s["path"], s["kind"]) for s in mm["spaces"]] == [
        ("sys_mem", "transparent"), ("dev", "transparent"),
        ("subs[0].scratch", "contiguous"), ("subs[1].scratch", "contiguous")]
    got = [(mm["spaces"][r["space"]]["path"], r["tag"], r["addr"], r["size"],
            r["allocatable"], r["trait"], r["line"]) for r in mm["regions"]]
    assert got == [
        ("sys_mem", "ram", 0xa0000000, 0x1000, True, {}, _line("ram =")),
        ("sys_mem", "", 0x40000100, 0x400, False, {}, _line("nonalloc")),
        ("dev", "", 0x10, 64, True, {"kind": 3}, _line("dev.add_region")),
        ("subs[0].scratch", "scratch", None, 0x800, True, {}, _line("buf =")),
        ("subs[1].scratch", "scratch", None, 0x800, True, {}, _line("buf ="))]


def test_a_contiguous_region_gets_an_opaque_base(tmp_path):
    # add_region of a contiguous space returns an opaque handle, one per
    # region and never overlapping; the map records it (F7.3e)
    mm = _memmap(tmp_path, MAP)
    bases = [(mm["spaces"][r["space"]]["path"], r["base"]) for r in mm["regions"]]
    assert bases[:3] == [("sys_mem", None), ("sys_mem", None), ("dev", None)]
    (p0, b0), (p1, b1) = bases[3:]
    assert (p0, p1) == ("subs[0].scratch", "subs[1].scratch")
    assert b0 and b1 and b0 & ((1 << 40) - 1) == 0 and abs(b1 - b0) >= 0x800


def test_the_image_carries_the_map(tmp_path):
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc.model import ZbcModel
    p = tmp_path / "m.pss"
    p.write_text(MAP)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    model = bc_session.lower(c, "top_c")
    assert model.memmap["spaces"]
    assert ZbcModel.from_bytes(model.to_bytes()).memmap == model.memmap


def test_a_model_without_spaces_has_an_empty_map(tmp_path):
    assert _memmap(tmp_path, "component top_c { function int f() "
                   "{ return 0; } }\n") == {"spaces": [], "regions": []}


def test_a_region_that_is_not_constant_is_refused_at_the_call(tmp_path):
    from zuspec.be.bc.lower.errors import LoweringError
    text = MAP.replace("d.size = 64;", "d.size = ram;")
    with pytest.raises(LoweringError) as e:
        _memmap(tmp_path, text)
    assert str(e.value) == ("add_region() in 'top_c': region field 'd.size' "
                            "is not a constant (regions are fixed at build "
                            "time)")
    assert e.value.loc.line == _line("dev.add_region")


# --- F7.3a: each claim's address space ----------------------------------------

BIND = """\
import addr_reg_pkg::*;
struct my_trait_s : addr_trait_s { bit[8] kind; }
struct buf_s { rand addr_claim_s<> c; }
component sub_c {
  contiguous_addr_space_c<> scratch;
  action S { rand addr_claim_s<> near; rand addr_claim_s<my_trait_s> far; }
}
component top_c {
  transparent_addr_space_c<> sys_mem;
  transparent_addr_space_c<my_trait_s> dev;
  sub_c subs[2];
  action A { rand transparent_addr_claim_s<> c; rand buf_s b; }
}
"""


def _bind(tmp_path, text):
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(text)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    return bc_session._bind_claims(c, "top_c")


def test_each_claim_binds_to_the_nearest_space_of_its_trait(tmp_path):
    got = sorted((b["action"], b["comp"], b["claim"], b["space"])
                 for b in _bind(tmp_path, BIND))
    assert got == [
        ("sub_c::S", "subs[0]", "far", "dev"),
        ("sub_c::S", "subs[0]", "near", "subs[0].scratch"),
        ("sub_c::S", "subs[1]", "far", "dev"),
        ("sub_c::S", "subs[1]", "near", "subs[1].scratch"),
        ("top_c::A", "", "b.c", "sys_mem"),
        ("top_c::A", "", "c", "sys_mem")]


@pytest.mark.parametrize("edit, msg", [
    (("transparent_addr_space_c<my_trait_s> dev;", ""),
     "address claim 'far' in action 'sub_c::S' (in subs[0]): no address "
     "space with trait 'my_trait_s' encloses it"),
    (("transparent_addr_space_c<my_trait_s> dev;",
      "transparent_addr_space_c<my_trait_s> dev; "
      "transparent_addr_space_c<my_trait_s> dev2;"),
     "address claim 'far' in action 'sub_c::S' (in subs[0]): two address "
     "spaces fit it, 'dev' and 'dev2' (one space per trait type at each "
     "level)"),
    (("rand addr_claim_s<> near;", "rand transparent_addr_claim_s<> near;"),
     "address claim 'near' in action 'sub_c::S' (in subs[0]): a transparent "
     "claim needs a transparent address space, and 'subs[0].scratch' is "
     "contiguous"),
])
def test_a_claim_without_one_space_is_refused_at_the_claim(tmp_path, edit, msg):
    from zuspec.be.bc.lower.errors import LoweringError
    text = BIND.replace(*edit)
    with pytest.raises(LoweringError) as e:
        _bind(tmp_path, text)
    assert str(e.value) == msg
    assert e.value.loc.line == _line("action S", text)


# --- F7.3c1: transparent claims of one action are placed ---------------------

PLACE = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    rand transparent_addr_claim_s<> d;
    constraint c.size == 64; constraint d.size == 128;
    constraint c.alignment == 64; constraint d.alignment == 32;
    exec body {
      comp.rt.check_true(c.addr >= 64'ha0000000 && c.addr + 64 <= 64'ha0000100
                         && c.addr % 64 == 0, "c inside, aligned");
      comp.rt.check_true(d.addr >= 64'ha0000000 && d.addr + 128 <= 64'ha0000100
                         && d.addr % 32 == 0, "d inside, aligned");
      comp.rt.check_true(c.addr + 64 <= d.addr || d.addr + 128 <= c.addr,
                         "c and d disjoint");
    }
  }
  action t_place : test_a { activity { repeat (20) do A; } }
}
"""


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_claims_of_one_action_are_inside_aligned_and_disjoint(
        tmp_path, monkeypatch, seed):
    # The region holds 4 slots of 64: only a placement that keeps d (128)
    # off c (64) passes all 60 checks on every seed.
    (tmp_path / "t.pss").write_text(PLACE)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail


def test_claims_of_one_action_in_a_parallel_are_placed(tmp_path, monkeypatch):
    # In a cone (two branches solved together) each claim constraint is
    # added to the cone's base blob, so it must not need selector vars.
    text = PLACE.replace(
        "repeat (20) do A;", "repeat (5) parallel { do A; do A; }").replace(
        "0x100;", "0x200;").replace("ha0000100", "ha0000200")
    (tmp_path / "t.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


PARALLEL = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128;
  }
  action Chk {
    rand bit[64] x1; rand bit[64] x2;
    exec body {
      comp.rt.check_true(x1 + 128 <= x2 || x2 + 128 <= x1, "a1 and a2 disjoint");
    }
  }
  action P {
    A a1; A a2; Chk k;
    activity { parallel { a1; a2; } k; }
    constraint k.x1 == a1.c.addr; constraint k.x2 == a2.c.addr;
  }
  action t_par : test_a { activity { repeat (10) do P; } }
}
"""


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_claims_of_parallel_branches_are_disjoint(tmp_path, monkeypatch, seed):
    # Two claims of 128 fill the region of 256: they are apart only at its
    # two halves, which an unconstrained solve seldom picks.
    (tmp_path / "t.pss").write_text(PARALLEL)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail


ANON = PARALLEL.replace(
    "action t_par : test_a { activity { repeat (10) do P; } }",
    "action t_any : test_a { activity { parallel { do A; do A; } } }\n"
    "  action t_seq : test_a { activity { do A; do A; } }")


def test_only_actions_that_may_run_at_once_are_kept_apart(tmp_path):
    # Anonymous traversals: the branches of the parallel share one cone with
    # a constraint over both claims; the sequence needs no solve together.
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(ANON)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")

    def joint(sym):
        t = m.activations[m.entries[sym].coro]
        return [x for cn in t.cones for x in cn.constraints if len(x.nodes) > 1]
    assert len(joint("t_any")) == 1
    assert joint("t_seq") == []


PERMANENT = PARALLEL.replace(
    "activity { parallel { a1; a2; } k; }",
    "activity { a1; a2; k; }\n    constraint default a1.c.permanent == true;").replace(
    "repeat (10) do P;", "do P;")


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_a_permanent_claim_is_avoided_by_later_claims(tmp_path, monkeypatch, seed):
    # a1 runs before a2, but its claim lasts to the end of the test (LRM
    # 24.8.5), so the run's ledger keeps a2 out of it (F7.3d). The region
    # holds just the two claims: a1's solve leaves a2 room because a1 and a2
    # are solved together while a1's claim may be permanent (F7.3d1b).
    (tmp_path / "t.pss").write_text(PERMANENT)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail


def test_the_ledger_releases_a_claim_when_its_action_completes(tmp_path):
    # Without permanent, a1's claim is released at its end (LRM Table 29):
    # a2 may take the same addresses, so its solve adds nothing.
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc.interp.activation import ActivationTable
    p = tmp_path / "m.pss"
    p.write_text(ANON)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    t = m.activations[m.entries["t_seq"].coro]
    assert [len(x) for x in t.addr_claims if x] == [1, 1]


def test_the_image_carries_each_nodes_address_claims(tmp_path):
    # Simulation runs the image: its nodes keep their claims, so the run's
    # ledger works there too (F7.3d2).
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc.model import ZbcModel
    p = tmp_path / "m.pss"
    p.write_text(PERMANENT)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    back = ZbcModel.from_bytes(m.to_bytes())
    coro = m.entries["P"].coro
    want = [n.addr_claims for n in m.activations[coro].tree.nodes]
    assert [x for x in want if x] and all(len(x[0]) == 4 for x in want if x)
    assert [n.addr_claims for n in back.activations[coro].tree.nodes] == want


REPEATED = """\
import addr_reg_pkg::*;
import std_pkg::*;
component pss_top {
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x180; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128;
    constraint default c.permanent == true;
    exec body { print("addr=%d", c.addr); }
  }
  action T { activity { repeat (2) do A; } }
}
"""


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_a_run_from_the_image_keeps_the_ledger(tmp_path, seed):
    # One node solved twice: only the ledger keeps the second claim out of
    # the first, permanent one; the region leaves room wherever it lands.
    # In memory and from the image alike (F7.3d2).
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc import run
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.model import ZbcModel
    p = tmp_path / "m.pss"
    p.write_text(REPEATED)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    for model in (m, ZbcModel.from_bytes(m.to_bytes())):
        lines = []
        res = run.run(model, "T", None, seed, run.RunOpts(
            solve_backend=NativeBlobBackend(), out=lines.append))
        assert res.ok, res.error
        a1, a2 = (int(x.split("=")[1]) for x in lines)
        assert a1 + 128 <= a2 or a2 + 128 <= a1, lines


def test_the_c_engine_refuses_carried_claims_up_front(tmp_path):
    # The C engine keeps transparent claims in its ledger (c-engine-catchup
    # A9b1) and places contiguous ones (A9b2), but runs no allocation a
    # buffer object carries (pssc bug 29): it refuses such an image before
    # running anything, saying so (plan §3 rule 5).
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc import driver
    from pssc.testing import bc_session, native, sources
    from zuspec.rt.eng.host import Engine, NativeError
    from .test_bc_claim_lifetime import CASES, _model

    def engine(text):
        p = tmp_path / "m.pss"
        p.write_text(text)
        c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
        assert not c.errors, c.errors
        return Engine(native.engine_lib(True), bc_session.lower(c, "pss_top").to_bytes())
    engine(REPEATED).call("T")
    engine(CONTIG).call("T_par")
    with pytest.raises(NativeError, match="address claims"):
        engine(_model(CASES["claim_kept_to_use"][0])).call("T")


# --- F7.3e2: contiguous claims are placed first-fit after the solve ---------

CONTIG = """\
import addr_reg_pkg::*;
component pss_top {
  contiguous_addr_space_c<> mem;
  exec init_down {
    addr_region_s<> r;
    r.size = 0x100;
    (void)mem.add_region(r);
  }
  action A {
    rand addr_claim_s<> c;
    constraint c.size == 128; constraint c.alignment == 64;
  }
  action T_par { activity { parallel { do A; do A; } } }
  action T_seq { activity { do A; do A; } }
  action T_perm {
    A a1; A a2;
    activity { a1; a2; }
    constraint default a1.c.permanent == true;
  }
  action T_full { activity { parallel { do A; do A; do A; } } }
  action B {
    rand addr_claim_s<> c;
    constraint c.size == 32; constraint c.alignment == 64;
  }
  action T_align { activity { parallel { do B; do B; } } }
}
"""


def _contig_run(tmp_path, monkeypatch, sym, seed=1, image=False):
    # The placements, read where the run makes them. *image*: run the
    # model read back from its bytes (F7.3e3).
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc import run
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.interp.activation import Activation
    p = tmp_path / "m.pss"
    p.write_text(CONTIG)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    got = []
    orig = Activation._addr_place

    def spy(self, node, sp, size, align, trait):
        a = orig(self, node, sp, size, align, trait)
        got.append((a, size))
        return a
    monkeypatch.setattr(Activation, "_addr_place", spy)
    res = run.run(m, sym, None, seed, run.RunOpts(
        solve_backend=NativeBlobBackend(), out=lambda s: None))
    base = m.memmap["regions"][0]["base"]
    return res, base, got


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_contiguous_claims_of_parallel_branches_are_disjoint(
        tmp_path, monkeypatch, seed):
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_par", seed)
    assert res.ok, res.error
    assert sorted(got) == [(base, 128), (base + 128, 128)]


def test_contiguous_claims_in_sequence_reuse_the_region(tmp_path, monkeypatch):
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_seq")
    assert res.ok, res.error
    assert got == [(base, 128), (base, 128)]


def test_a_permanent_contiguous_claim_is_avoided(tmp_path, monkeypatch):
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_perm")
    assert res.ok, res.error
    assert got == [(base, 128), (base + 128, 128)]


def test_a_contiguous_claim_that_does_not_fit_is_a_run_error(
        tmp_path, monkeypatch):
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_full")
    assert not res.ok
    assert "contiguous address claim of 128 bytes (alignment 64)" in str(res.error)
    assert "no room in address space 'mem'" in str(res.error)
    assert "[0x%x, 0x%x)" % (base, base + 128) in str(res.error)


def test_calibrate_contiguous_placement(tmp_path, monkeypatch):
    # With the ledger hidden from the allocator, both parallel claims land at
    # the region's base: the disjoint test above would fail.
    from zuspec.be.bc.interp.activation import Activation
    monkeypatch.setattr(Activation, "_addr_busy", lambda self, n, sp: [])
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_par")
    assert res.ok, res.error
    assert got == [(base, 128), (base, 128)]


# --- F7.3e3: runs from an image place contiguous claims the same way -------

@pytest.mark.parametrize("sym,want", [
    ("T_par", lambda b: [(b, 128), (b + 128, 128)]),
    ("T_seq", lambda b: [(b, 128), (b, 128)]),
    ("T_perm", lambda b: [(b, 128), (b + 128, 128)]),
    # the alignment comes from the image too: unaligned, the 2nd lands at b + 32
    ("T_align", lambda b: [(b, 32), (b + 64, 32)]),
])
def test_contiguous_claims_from_the_image(tmp_path, monkeypatch, sym, want):
    res, base, got = _contig_run(tmp_path, monkeypatch, sym, image=True)
    assert res.ok, res.error
    assert sorted(got) == sorted(want(base))


def test_a_contiguous_claim_that_does_not_fit_from_the_image(
        tmp_path, monkeypatch):
    res, base, got = _contig_run(tmp_path, monkeypatch, "T_full", image=True)
    assert not res.ok
    assert "no room in address space 'mem'" in str(res.error)


# --- F7.3f: shared allocation modes are refused ----------------------------

MODES = """\
import addr_reg_pkg::*;
struct my_mode_s : alloc_base_mode_s { }
component top_c {
  transparent_addr_space_c<> sys_mem;
  action A { rand transparent_addr_claim_s<> c; }
  action B { rand transparent_addr_claim_s<> c; }
  action T { activity { do B; } }
}
"""


def _modes(tmp_path, text):
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(text)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    claims = bc_session._bind_claims(c, "top_c")
    assert claims
    bc_session._refuse_alloc_modes(c, claims)


@pytest.mark.parametrize("edit, msg, line", [
    (("action A { rand transparent_addr_claim_s<> c; }",
      "action A { rand transparent_addr_claim_s<> c;\n"
      "  constraint c.alloc_mode.access == SHARED; }"),
     "in 'top_c::A': a constraint on an address claim's alloc_mode",
     "constraint c.alloc_mode"),
    (("do B;", "do B with { c.alloc_mode.sharing == OVERLAP; };"),
     "in the activity of 'top_c::T': a constraint on an address claim's "
     "alloc_mode", "do B with"),
    (("action B { rand transparent_addr_claim_s<> c; }",
      "action B { rand transparent_addr_claim_s<empty_addr_trait_s, "
      "my_mode_s> c; }"),
     "address claim 'c' in action 'top_c::B': allocation mode type", None),
])
def test_a_shared_allocation_mode_is_refused(tmp_path, edit, msg, line):
    from zuspec.be.bc.lower.errors import LoweringError
    text = MODES.replace(*edit)
    assert text != MODES
    with pytest.raises(LoweringError) as e:
        _modes(tmp_path, text)
    assert str(e.value).startswith(msg), str(e.value)
    if line:
        assert e.value.loc.line == _line(line, text)


def test_the_default_allocation_mode_is_accepted(tmp_path):
    _modes(tmp_path, MODES)


# docs/writing-tests.rst "Memory: address spaces and claims" quotes this.
DOC_EXAMPLE = """\
import addr_reg_pkg::*;
component pss_top {
  transparent_addr_space_c<> mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 64'h40000000;
    (void)mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128; constraint c.alignment == 128;
  }
}
"""


def test_the_user_guide_example_builds_with_its_region(tmp_path):
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(DOC_EXAMPLE)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    assert [(r["addr"], r["size"]) for r in m.memmap["regions"]] == [(0x40000000, 0x100)]


# --- F7.4a: handles from claims ----------------------------------------------

HANDLE = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.alignment == 64;
    exec body {
      addr_handle_t h = make_handle_from_claim(c, 8);
      comp.rt.check_true(addr_value(make_handle_from_claim(c)) == c.addr, "no offset");
      comp.rt.check_true(addr_value(h) == c.addr + 8, "offset");
      write32(h, 0x1234);
      comp.rt.check_true(read32(h) == 0x1234, "read back");
    }
  }
  action t_h : test_a { activity { repeat (3) do A; } }
}
"""


def test_a_handle_from_a_transparent_claim_is_its_address(tmp_path, monkeypatch):
    (tmp_path / "t.pss").write_text(HANDLE)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


def test_sub_true_subtracts_the_offset(tmp_path, monkeypatch):
    # 21.13.4.1-2: `sub = true` moves the handle down, as a literal and
    # as a run-time value
    text = HANDLE.replace('      write32(h, 0x1234);', '''\
      bool down = (c.addr != 0);
      addr_handle_t d = make_handle_from_claim(c, 8, true);
      comp.rt.check_true(addr_value(d) == c.addr - 8, "claim sub");
      comp.rt.check_true(addr_value(make_handle_from_claim(c, 8, down)) == c.addr - 8, "claim run-time sub");
      comp.rt.check_true(addr_value(make_handle_from_claim(c, 8, !down)) == c.addr + 8, "claim run-time add");
      comp.rt.check_true(addr_value(make_handle_from_handle(h, 4, true)) == c.addr + 4, "handle sub");
      comp.rt.check_true(addr_value(make_handle_from_handle(h, 4, false)) == c.addr + 12, "handle add");
      comp.rt.check_true(addr_value(make_handle_from_handle(h, 4, down)) == c.addr + 4, "handle run-time sub");
      write32(h, 0x1234);''')
    (tmp_path / "t.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


def test_a_handle_from_a_contiguous_claim_runs_as_a_test(tmp_path, monkeypatch):
    text = (HANDLE.replace("transparent_addr_space_c<>", "contiguous_addr_space_c<>")
            .replace("transparent_addr_region_s<> r;", "addr_region_s<> r;")
            .replace(" r.addr = 64'ha0000000;", "")
            .replace("transparent_addr_claim_s<>", "addr_claim_s<>")
            .replace("addr_value(make_handle_from_claim(c)) == c.addr",
                     "addr_value(make_handle_from_claim(c)) % 64 == 0")
            .replace("addr_value(h) == c.addr + 8",
                     "addr_value(h) == addr_value(make_handle_from_claim(c)) + 8"))
    (tmp_path / "t.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


HANDLE_CONTIG = "import std_pkg::*;\n" + CONTIG.replace("""\
    constraint c.size == 128; constraint c.alignment == 64;
  }""", """\
    constraint c.size == 128; constraint c.alignment == 64;
    exec body {
      addr_handle_t h = make_handle_from_claim(c, 8);
      print("h=%d", addr_value(make_handle_from_claim(c)));
      print("o=%d", addr_value(h));
    }
  }""", 1)


@pytest.mark.parametrize("image", [False, True])
def test_a_handle_from_a_contiguous_claim_is_its_placed_address(tmp_path, image):
    # each A's handle is where the run placed its claim (F7.4b): the
    # parallel branches' claims at base and base + 128
    from pssc import driver
    from pssc.testing import bc_session, sources
    from zuspec.be.bc import run as bc_run
    from zuspec.be.bc.interp import NativeBlobBackend
    p = tmp_path / "m.pss"
    p.write_text(HANDLE_CONTIG)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    base = m.memmap["regions"][0]["base"]
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    out = []
    res = bc_run.run(m, "T_par", None, 1, bc_run.RunOpts(
        solve_backend=NativeBlobBackend(), out=out.append))
    assert res.ok, res.error
    hs = sorted(int(x[2:]) for x in out if x.startswith("h="))
    assert hs == [base, base + 128]
    assert sorted(int(x[2:]) for x in out if x.startswith("o=")) == [h + 8 for h in hs]


# --- F7.4c: pre_body asks whether a handle's address is absolute -------------

SOLVE_PRE = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x100; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 64; constraint c.alignment == 64;
    exec pre_body {
      addr_handle_t h = make_handle_from_claim(c, 8);
      comp.rt.check_true(addr_value_abs(h), "abs");
      comp.rt.check_true(addr_value_solve(h) == c.addr + 8, "solve");
      comp.rt.check_true(addr_value_solve(h) == addr_value_solve(make_handle_from_claim(c)) + 8, "offset");
    }
  }
  action t_h : test_a { activity { repeat (3) do A; } }
}
"""


@pytest.mark.parametrize("kind", ["transparent", "contiguous"])
def test_addr_value_solve_in_pre_body(tmp_path, monkeypatch, kind):
    # a transparent handle is absolute; a contiguous one is opaque: not
    # absolute, and addr_value_solve gives the handle (24.10.6-7)
    text = SOLVE_PRE
    if kind == "contiguous":
        text = (text.replace("transparent_addr_space_c<>", "contiguous_addr_space_c<>")
                .replace("transparent_addr_region_s<> r;", "addr_region_s<> r;")
                .replace(" r.addr = 64'ha0000000;", "")
                .replace("transparent_addr_claim_s<>", "addr_claim_s<>")
                .replace("addr_value_abs(h)", "!addr_value_abs(h)")
                .replace("== c.addr + 8", "> 64'h1000000000008"))
    (tmp_path / "t.pss").write_text(text)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


# --- F7.4c2: get_tag ----------------------------------------------------------

TAGS = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct c_trait_s : addr_trait_s { bit[8] kind; }
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  contiguous_addr_space_c<c_trait_s> scratch;
  exec init_down {
    addr_region_s<c_trait_s> a; addr_region_s<c_trait_s> b;
    a.size = 0x100; a.tag = "sa";
    b.size = 0x100; b.tag = "sb";
    (void)scratch.add_region(a);
    (void)scratch.add_region(b);
    transparent_addr_region_s<> r0; transparent_addr_region_s<> r1;
    r0.size = 0x100; r0.addr = 64'ha0000000; r0.tag = "ram0";
    r1.size = 0x100; r1.addr = 64'hb0000000; r1.tag = "ram1";
    (void)sys_mem.add_region(r0);
    (void)sys_mem.add_region(r1);
  }
  action A {
    rand transparent_addr_claim_s<> c;
    rand addr_claim_s<c_trait_s> s;
    constraint c.size == 64; constraint c.alignment == 64;
    constraint s.size == 16; constraint s.alignment == 4;
    exec pre_body {
      string t = get_tag(make_handle_from_claim(c));
      comp.rt.check_true(t == "ram0" || t == "ram1", "transparent tag");
      comp.rt.check_true((t == "ram0") == (c.addr < 64'hb0000000), "which region");
      t = get_tag(make_handle_from_claim(s, 4));
      comp.rt.check_true(t == "sa" || t == "sb", "contiguous tag");
      comp.rt.check_true(get_tag(make_handle_from_claim(c, 0x200)) == "", "outside");
    }
  }
  action t_h : test_a { activity { repeat (4) do A; } }
}
"""


def test_get_tag(tmp_path, monkeypatch):
    # get_tag gives the tag of the region a handle lies in, "" outside every
    # region (24.10.8), for transparent and contiguous regions
    (tmp_path / "t.pss").write_text(TAGS)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


# --- F7.4d: a handle stored in a flow object keeps its claim -----------------

ESCAPE = PARALLEL.replace("""  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128;
  }""", """  buffer buf_s { addr_handle_t h; }
  pool buf_s bp; bind bp *;
  action A {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128;
  }
  action Prod {
    output buf_s ob;
    rand transparent_addr_claim_s<> c;
    constraint c.size == 128;
    exec body {
      addr_handle_t t = make_handle_from_claim(c);
      ob.h = make_handle_from_handle(t, 4);
    }
  }""").replace("A a1; A a2;", "Prod a1; A a2;").replace(
    "parallel { a1; a2; }", "a1; a2;").replace(
    "repeat (10) do P;", "do P;")


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_a_claim_whose_handle_is_stored_in_a_buffer_nobody_inputs_ends_with_it(
        tmp_path, monkeypatch, seed):
    # a1 stores a handle from its claim in its output buffer, but no action
    # inputs buf_s: the object's lifetime, and so the claim's, ends with a1
    # (LRM 24.8.5, Table 29; pssc bug 29). It is not kept as permanent (no
    # ClaimEscapeWarning), and a2 may take the same addresses: here it must.
    # Kept to its consumers' end: tests/unit/test_bc_claim_lifetime.py.
    import warnings
    from pssc.testing.bc_session import ClaimEscapeWarning
    (tmp_path / "t.pss").write_text(ESCAPE.replace(
        "constraint k.x2 == a2.c.addr;",
        "constraint k.x2 == a2.c.addr; constraint a2.c.addr == a1.c.addr;").replace(
        'comp.rt.check_true(x1 + 128 <= x2 || x2 + 128 <= x1, "a1 and a2 disjoint");',
        'comp.rt.check_true(x1 == x2, "a2 reuses a1");'))
    monkeypatch.chdir(tmp_path)
    with warnings.catch_warnings():
        warnings.simplefilter("error", ClaimEscapeWarning)
        [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail


def test_only_stores_into_flow_or_resource_objects_escape(tmp_path):
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(ESCAPE.replace("ob.h = make_handle_from_handle(t, 4);",
                                "h2 = t;\n      ob.h = 0;").replace(
        "output buf_s ob;", "output buf_s ob; addr_handle_t h2;"))
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    adt = c.type_map["pss_top::Prod"]
    assert bc_session._escaped_claims(adt, {"c"}) == {}
    p.write_text(ESCAPE)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    esc = bc_session._escaped_claims(c.type_map["pss_top::Prod"], {"c"})
    assert list(esc) == ["c"] and esc["c"].line == _line("ob.h =", ESCAPE)


TWO_RAMS = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
struct port_s : addr_trait_s { rand bit port; }
struct cfg_s { rand bit[12] n; rand bit s_if; rand bit d_if; constraint n > 0; }
component ch_c {
  rt_c rt;
  action A {
    rand cfg_s cfg;
    rand transparent_addr_claim_s<port_s> s;
    rand transparent_addr_claim_s<port_s> d;
    constraint {
      cfg.n <= 64; s.size == cfg.n * 4; d.size == cfg.n * 4;
      s.trait.port == cfg.s_if; d.trait.port == cfg.d_if;
    }
    exec body {
      comp.rt.check_true((s.addr >= 0x8000) == (cfg.s_if == 1), "s in its RAM");
      comp.rt.check_true((d.addr >= 0x8000) == (cfg.d_if == 1), "d in its RAM");
      comp.rt.check_true(s.addr % 0x8000 + s.size <= 0x8000, "s in one RAM");
      comp.rt.check_true(d.addr % 0x8000 + d.size <= 0x8000, "d in one RAM");
    }
  }
}
component pss_top : fixture_c {
  ch_c ch[2];
  transparent_addr_space_c<port_s> mem;
  exec init_down {
    transparent_addr_region_s<port_s> m0; transparent_addr_region_s<port_s> m1;
    m0.addr = 0; m0.size = 0x8000; m0.trait.port = 0;
    m1.addr = 0x8000; m1.size = 0x8000; m1.trait.port = 1;
    (void)mem.add_region(m0); (void)mem.add_region(m1);
  }
  action t_x : test_a {
    activity { repeat (4) { parallel {
      do ch_c::A with { comp == this.comp.ch[0]; cfg.s_if == 0; cfg.d_if == 1; };
      do ch_c::A with { comp == this.comp.ch[1]; cfg.s_if == 1; cfg.d_if == 0; };
    } } }
  }
}
"""


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_claims_sized_by_a_cfg_in_two_regions_of_a_parallel(tmp_path, monkeypatch, seed):
    # Two regions and a size solved with another field: "in one region" was
    # an || of && (selector variables), which a cone's added constraint
    # cannot declare (dv-solve -4); and a trait picking the region per branch.
    (tmp_path / "t.pss").write_text(TWO_RAMS)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail
