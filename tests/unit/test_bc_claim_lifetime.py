"""Lifetime of an allocation a buffer object carries (pssc bug 29).

LRM 24.8.5 and Table 29: a claim in a flow object lives as long as the
object, from its producer's start to the end of the last action that inputs
it (to the producer's end when none does); a handle made from a claim and
stored in a buffer output extends the claim the same way. An inferred
producer of such a buffer works like an explicit one.

Each case pins a later claim to the earlier one's address
(``a2.c.addr == <earlier>``): it solves only once the earlier allocation is
released, so a case that must keep the allocation live FAILs (unsat), and
one that must have released it PASSes. An explicit ``bind`` hands over
the producer's object, including a handle its body sets. Calibration: under the fault
``short-claim`` (released when its claimer ends), the "kept" cases pass.
"""
from __future__ import annotations

import pytest

from pssc.testing.cmd import collect
from pssc.testing.runner import Status, run

HEAD = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
  rt_c rt;
  transparent_addr_space_c<> sys_mem;
  exec init_down {
    transparent_addr_region_s<> r;
    r.size = 0x180; r.addr = 64'ha0000000;
    (void)sys_mem.add_region(r);
  }
  // a claim in the buffer (the LRM form)
  // (each claim is aligned to its size, so three always fit the region)
  buffer mem_b {
    rand transparent_addr_claim_s<> mem;
    constraint { mem.size == 128; mem.alignment == 128; }
  }
  // a handle from the producer's own claim
  buffer hb_s { addr_handle_t h; }
  buffer hb2_s { addr_handle_t h; }
  pool mem_b mp; pool hb_s hp; pool hb2_s hp2;
  bind mp *; bind hp *; bind hp2 *;
  action Fill { output mem_b o; }
  action UseM { input mem_b i; }
  action Prod {
    output hb_s o;
    rand transparent_addr_claim_s<> c;
    constraint { c.size == 128; c.alignment == 128; }
    exec body { o.h = make_handle_from_claim(c); }
  }
  action UseH { input hb_s i; }
  action Relay {
    input hb_s i;
    output hb2_s o;
    exec body { addr_handle_t t = i.h; o.h = t; }
  }
  action UseH2 { input hb2_s i; }
  action A {
    rand transparent_addr_claim_s<> c;
    constraint { c.size == 128; c.alignment == 128; }
  }
"""

CASES = {
    # name: (body of action T, kept: the reuse must fail)
    "claim_kept_to_use": ("""
    Fill f; A a2; UseM u;
    activity { f; a2; u; }
    constraint a2.c.addr == f.o.mem.addr;""", True),
    "claim_released_after_use": ("""
    Fill f; UseM u; A a2;
    activity { f; u; a2; }
    constraint a2.c.addr == f.o.mem.addr;""", False),
    "handle_kept_to_use": ("""
    Prod p; A a2; UseH u;
    activity { p; a2; u; }
    constraint a2.c.addr == p.c.addr;""", True),
    "handle_released_after_use": ("""
    Prod p; UseH u; A a2;
    activity { p; u; a2; }
    constraint a2.c.addr == p.c.addr;""", False),
    "handle_kept_through_a_relay": ("""
    Prod p; Relay r; A a2; UseH2 u;
    activity { p; r; a2; u; }
    constraint a2.c.addr == p.c.addr;""", True),
    "handle_released_after_the_relayed_use": ("""
    Prod p; Relay r; UseH2 u; A a2;
    activity { p; r; u; a2; }
    constraint a2.c.addr == p.c.addr;""", False),
    "bound_claim_kept_to_use": ("""
    Fill f; A a2; UseM u;
    activity { f; a2; u; bind f.o u.i; }
    constraint a2.c.addr == f.o.mem.addr;""", True),
    "bound_claim_released_after_use": ("""
    Fill f; UseM u; A a2;
    activity { f; u; a2; bind f.o u.i; }
    constraint a2.c.addr == f.o.mem.addr;""", False),
    # an explicit bind hands over the producer's object, with the handle
    # its body set (P1.6a)
    "bound_handle_kept_to_use": ("""
    Prod p; A a2; UseH u;
    activity { p; a2; u; bind p.o u.i; }
    constraint a2.c.addr == p.c.addr;""", True),
    "bound_handle_released_after_use": ("""
    Prod p; UseH u; A a2;
    activity { p; u; a2; bind p.o u.i; }
    constraint a2.c.addr == p.c.addr;""", False),
}


def _model(body: str) -> str:
    return HEAD + "  action T : test_a {%s\n  }\n}\n" % body


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("case", sorted(CASES))
def test_a_carried_allocation_lives_to_its_last_consumer(tmp_path, monkeypatch, case, seed):
    body, kept = CASES[case]
    (tmp_path / "t.pss").write_text(_model(body))
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    if kept:
        # (an activity that cannot go on is a ScopeUnsatError, an ERROR)
        assert r.status is not Status.PASS and "no values for traversal 'a2'" in r.detail, (
            r.status, r.detail)
    else:
        assert r.status is Status.PASS, r.detail


@pytest.mark.parametrize("case", sorted(c for c, (_, kept) in CASES.items() if kept))
def test_calibrate_short_claim(tmp_path, monkeypatch, case):
    # Released when its claimer ends, the allocation can be reused while its
    # object still waits for a consumer: the "kept" cases then pass.
    from zuspec.be.bc.interp import faults
    (tmp_path / "t.pss").write_text(_model(CASES[case][0]))
    monkeypatch.chdir(tmp_path)
    with faults.inject("short-claim"):
        [r] = run(collect(["t.pss"]), seed=1, regressions=None)
    assert r.status is Status.PASS, r.detail


INFERRED = HEAD + """\
  action Big {
    rand transparent_addr_claim_s<> c;
    constraint c.size == 0x180;
  }
  // the root names only the consumers: each producer is inferred
  action T : test_a {
    activity { parallel { do UseM; do UseH2; do UseM; } do Big; }
  }
}
"""


@pytest.mark.parametrize("seed", [1, 2, 3, 4, 5])
def test_inferred_producers_of_carrying_buffers(tmp_path, monkeypatch, seed):
    # Bug 29: an inferred producer of a buffer that carries a claim (in it,
    # or a handle through a relay) used to be unsatisfiable. Three objects
    # of 128 fill the region together; Big then needs all of it: every
    # carried allocation was released when its consumer ended.
    (tmp_path / "t.pss").write_text(INFERRED)
    monkeypatch.chdir(tmp_path)
    [r] = run(collect(["t.pss"]), seed=seed, regressions=None)
    assert r.status is Status.PASS, r.detail


PERMANENT = HEAD + """\
  action FillP {
    output mem_b o;
    constraint default o.mem.permanent == true;
  }
  action UseP { input mem_b i; }
  action T : test_a {
    UseP u; A a2;
    activity { u; a2; }
  }
  action T2 : test_a {
    FillP f; UseP u; A a2;
    activity { f; u; a2; }
    constraint a2.c.addr == f.o.mem.addr;
  }
}
"""


def test_a_permanent_claim_in_an_inferred_buffer(tmp_path, monkeypatch):
    # The producer's `default ... permanent == true` beats the claim type's
    # default; the consumer does not apply the type's default to the object
    # again (bug 29). A permanent claim outlives its consumer.
    (tmp_path / "t.pss").write_text(PERMANENT)
    monkeypatch.chdir(tmp_path)
    res = {r.item.name: r for r in run(collect(["t.pss"]), seed=1, regressions=None)}
    assert res["T"].status is Status.PASS, res["T"].detail
    # (unsat already at f: a2 is solved with it, while its claim may be
    # permanent, F7.3d1b)
    assert res["T2"].status is not Status.PASS \
        and "no values for traversal" in res["T2"].detail, res["T2"].detail


def test_a_claim_in_a_buffer_input_is_not_the_consumers(tmp_path):
    # The consumer's copy of its input's claim is neither placed nor kept
    # apart from its producer's (which it equals); the producer's claim is
    # carried by its output, and a relay carries its input on.
    from pssc import driver
    from pssc.testing import bc_session, sources
    p = tmp_path / "m.pss"
    p.write_text(INFERRED)
    c = driver.translate([str(x) for x in sources.all_sources([str(p)])])
    assert not c.errors, c.errors
    m = bc_session.lower(c, "pss_top")
    t = m.activations[m.entries["T"].coro]
    by_type = {}
    for n, ac, carry, fwd in zip(t.tree.nodes, t.addr_claims, t.addr_carry, t.flow_carry):
        by_type.setdefault(n.type_qname, (len(ac), carry, fwd))
    assert by_type["pss_top::UseM"] == (0, [], [])
    assert by_type["pss_top::Fill"] == (1, [(0, "o")], [])
    assert by_type["pss_top::Prod"] == (1, [(0, "o")], [])
    assert by_type["pss_top::Relay"] == (0, [], [("i", "o")])
