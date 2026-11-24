"""M8b6a: a run records its realised plan (be-bc ``PlanLog``): every
traversal, its values and each select's branch, as the run decides them."""

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import PlanLog

from .test_activity_bc_runs import _lower

_SRC = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[8] x; constraint x < 10; exec body { message(NONE, "A"); } }
    action B { rand bit[8] y; exec body { message(NONE, "B"); } }
    action T {
        A a; B b;
        activity {
            a;
            select { b with { y == 3; }; do A with { x == 7; }; }
        }
    }
}
"""


def _run(seed):
    log, lines = PlanLog(), []
    run_model(_lower(_SRC), seed=seed, solve_backend=NativeBlobBackend(),
              out=lines.append, plan=log)
    return log, [ln.strip() for ln in lines if ln.strip()]


def test_occurrences_values_and_select_branch():
    seen = set()
    for seed in range(12):
        log, lines = _run(seed)
        occ = log.occurrences
        assert [o["id"] for o in occ] == list(range(len(occ)))
        root, a = occ[0], occ[1]
        assert (root["path"], root["type"], root["site"]) == ("", "pss_top::T", None)
        assert (a["path"], a["type"], a["stim"]) == ("a", "pss_top::A", "T#0.a#0")
        assert a["fields"]["x"] < 10
        # each starts after its parent and ends before it
        for o in occ[1:]:
            assert root["start"] < o["start"] < o["end"] < root["end"]
            assert o["completed"] and o["comp"] == 0
        assert a["end"] < occ[2]["start"]
        (c,) = log.control
        assert c["kind"] == "select" and c["occ"] == 0
        picked = occ[2]
        if c["value"] == 0:
            assert (picked["type"], picked["fields"]) == ("pss_top::B", {"y": 3})
            assert lines == ["A", "B"]
        else:
            assert (picked["type"], picked["fields"]) == ("pss_top::A", {"x": 7})
            assert lines == ["A", "A"]
        seen.add(c["value"])
    assert seen == {0, 1}


def test_same_seed_same_plan():
    assert _run(5)[0] == _run(5)[0]


# M8b6b: flow objects, resource instances, if/repeat outcomes and order
_FLOW = """\
import std_pkg::*;
component pss_top {
    buffer buf_s { rand bit[8] v; }
    state st_s { rand bit[8] n; constraint initial -> n == 0; }
    stream str_s { rand bit[8] w; }
    resource ch_r { }
    pool buf_s buf_p; pool st_s st_p; pool str_s str_p; pool [2] ch_r ch_p;
    bind buf_p *; bind st_p *; bind str_p *; bind ch_p *;
    action P { output buf_s o; lock ch_r c; constraint o.v < 50; }
    action C { input buf_s i; }
    action W { input st_s r; output st_s s; constraint s.n == r.n + 1; }
    action SO { output str_s so; }
    action SI { input str_s si; }
    action T {
        rand bit[8] k; constraint k in [1..3];
        P p; C c; W w1; SO so; SI si;
        activity {
            p; c; w1;%s
            if (k > 1) { do W; } else { do P; }
            repeat (k) { do W; }
            parallel { so; si; }
        }
    }
}
"""


def _flow_run(seed, bind=""):
    log = PlanLog()
    run_model(_lower(_FLOW % bind), seed=seed, solve_backend=NativeBlobBackend(),
              out=lambda s: None, plan=log)
    return log


def test_flow_resources_control_and_order():
    seen = set()
    for seed in range(6):
        log = _flow_run(seed)
        occ = log.occurrences
        by_path = {o["path"]: o["id"] for o in occ}
        k = occ[0]["fields"]["k"]
        # if/repeat outcomes, from the scopes the run entered
        (cif, crep) = log.control
        assert cif["kind"] == "if" and cif["value"] == (k > 1)
        assert crep["kind"] == "repeat" and crep["value"] == k
        seen.add(cif["value"])
        # the picked buffer: produced by p, consumed by c, with p's value
        buf = [f for f in log.flow if f["kind"] == "buffer"]
        assert buf[0]["pool"] == "buf_p@0"
        assert (buf[0]["producer"], buf[0]["consumers"]) == (by_path["p"], [by_path["c"]])
        assert buf[0]["fields"]["v"] == occ[by_path["c"]]["fields"]["i.v"]
        # state: the initial object, then a chain each W reads and writes
        st = [f for f in log.flow if f["kind"] == "state"]
        assert st[0]["producer"] is None and st[0]["fields"]["n"] == 0
        ws = [o["id"] for o in occ if o["type"] == "pss_top::W"]
        assert [f["producer"] for f in st[1:]] == ws
        assert [f["consumers"] for f in st[:-1]] == [[w] for w in ws]
        assert [f["fields"]["n"] for f in st] == list(range(len(ws) + 1))
        # the stream pair: one object, shared
        (s,) = [f for f in log.flow if f["kind"] == "stream"]
        assert (s["producer"], s["consumers"]) == (by_path["so"], [by_path["si"]])
        assert s["fields"]["w"] == occ[by_path["si"]]["fields"]["si.w"]
        # resources: each P's lock, on the instance its solve chose
        ps = [o for o in occ if o["type"] == "pss_top::P"]
        claims = sorted((c["occ"], r["instance"]) for r in log.resources
                        for c in r["claims"] if c["lock"])
        assert claims == sorted((o["id"], o["fields"]["c.instance_id"]) for o in ps)
        # order: sequential steps are chained; the parallel pair both
        # follow the last W and neither follows the other
        order = log.order()
        assert [by_path["p"], by_path["c"]] in order
        assert [ws[-1], by_path["so"]] in order and [ws[-1], by_path["si"]] in order
        assert [by_path["so"], by_path["si"]] not in order
        assert [by_path["p"], by_path["w1"]] not in order       # implied
    assert seen == {True, False}


def test_bound_buffer_is_one_flow_object():
    log = _flow_run(1, " bind p.o c.i;")
    occ = {o["path"]: o["id"] for o in log.occurrences}
    (b,) = [f for f in log.flow if f["kind"] == "buffer"]
    assert (b["producer"], b["consumers"]) == (occ["p"], [occ["c"]])
