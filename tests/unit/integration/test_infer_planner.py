"""Inference candidates precomputed at compile time (M9a2, LRM 18.2).

ir-core ``xf/pss_lower/infer.py`` lists, for each buffer input, the actions
that may be inferred to feed it (type-fitting producers of its pool, and
theirs in turn), bounded in depth and size; an input no finite chain can
feed is a located ``INFER`` problem at the traversal.
"""
import pytest

from zuspec.ir.core.xf.pss_lower.icl import IclTable
from zuspec.ir.core.xf.pss_lower.infer import INFER, MAX_DEPTH, InferPlanner

from .test_pool_binding import _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _planner(src, root_action="pss_top::T"):
    ctx, t = _table(src)
    return t, InferPlanner(IclTable(t, root_action))


def _tree(c):
    """A candidate as (action, explicit, {input: [candidates]})."""
    return (c.action.rsplit("::", 1)[-1], c.explicit,
            {d.field: [_tree(x) for x in d.cands] for d in c.needs})


_CHAIN = """
buffer a_s { rand bit[8] v; }
buffer b_s { rand bit[8] v; }
component pss_top {
    pool a_s ap;
    pool b_s bp;
    bind ap *;
    bind bp *;
    action X { input b_s i; output a_s o; }
    action Y { output b_s o; }
    action C { input a_s i; }
    action T { activity { do C; } }
}
"""


def test_a_chain_of_inferred_producers_is_listed():
    t, pl = _planner(_CHAIN)
    assert pl.problems == []
    assert [_tree(c) for c in pl.slots(0, "pss_top::C", "i")] == [
        ("X", False, {"i": [("Y", False, {})]})]


def test_explicit_producers_come_first_and_are_not_expanded():
    src = _CHAIN.replace("do C;", "do C; do X;")
    t, pl = _planner(src)
    assert [_tree(c) for c in pl.slots(0, "pss_top::C", "i")] == [("X", True, {})]


def test_producers_that_need_each_other_are_a_located_error():
    src = _CHAIN.replace("action Y { output b_s o; }",
                         "action Y { input a_s i; output b_s o; }")
    t, pl = _planner(src)
    assert pl.slots(0, "pss_top::C", "i") == ()
    [p] = pl.problems
    assert p.kind == INFER and "'i' of 'C'" in p.message
    assert p.loc is not None and p.loc.line == 12


def test_a_chain_deeper_than_the_limit_is_an_error():
    n = MAX_DEPTH + 2
    decls = "".join("buffer b%d_s { rand bit[8] v; }\n" % i for i in range(n))
    pools = "".join("pool b%d_s p%d; bind p%d *;\n" % (i, i, i) for i in range(n))
    acts = "action A0 { output b0_s o; }\n" + "".join(
        "action A%d { input b%d_s i; output b%d_s o; }\n" % (i, i - 1, i)
        for i in range(1, n))
    src = decls + ("component pss_top {\n%s%saction C { input b%d_s i; }\n"
                   "action T { activity { do C; } }\n}\n" % (pools, acts, n - 1))
    t, pl = _planner(src)
    assert [p.kind for p in pl.problems] == [INFER]


def test_a_base_type_pool_offers_no_candidates_to_a_derived_input():
    # pools bind by exact type (pools.py), so der_s references reach no pool
    src = """
buffer base_s { rand bit[8] v; }
buffer der_s : base_s { rand bit[8] w; }
component pss_top {
    pool base_s p;
    bind p *;
    action PB { output base_s o; }
    action PD { output der_s o; }
    action C { input der_s i; }
    action T { activity { do C; } }
}
"""
    t, pl = _planner(src)
    assert pl.slots(0, "pss_top::C", "i") == () and pl.problems == []


_DATA = """
component pss_top {
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind bp *;
  action write1 { output buf_s o; constraint o.v in [1..5]; }
  action write2 { output buf_s o; constraint o.v in [6..10]; }
  action read { input buf_s i; constraint i.v in [8..12]; }
  action t { activity { do write1; do read; } }
}
"""


def test_an_inferred_candidate_is_a_hidden_node_solved_with_its_consumer():
    # M9a3a (corpus flow.buffer.infer.data): read's input may be fed by an
    # inferred write2 (write1 cannot satisfy it), a node no activity
    # traverses, in read's cone; its constraints are off (INFER) until bc
    # runs it. The image keeps all of it.
    from zuspec.be.bc.model import ZbcModel
    from zuspec.ir.core import scenario as SC

    from . import act_roundtrip
    from .test_activity_bc_runs import _lower

    model = _lower(_DATA, root="pss_top::t")
    (tree,) = [t.tree for t in model.activations.values() if len(t.tree.nodes) > 1]
    n = tree.nodes[3]
    assert (n.path, n.type_qname, n.inferred_for) == ("#1.i$infer0", "pss_top::write2", (2, "i", 1))
    assert [nd.inferred_for for nd in tree.nodes[:3]] == [None] * 3
    assert [(p.ref, p.infer_nodes) for p in tree.nodes[2].picks] == [("i", [(0, [3])])]
    assert any((s.owner, s.target) == (2, 3) for s in tree.sites)
    (cone,) = [c for c in tree.cones if 3 in c.nodes]
    # write1 too: its output is tied to read's input (a flow tie,
    # cut-points step 6), a tie bc drops when it leaves no solution
    assert cone.nodes == [1, 2, 3]
    assert any(k.kind == SC.ScopeConstraintKind.FLOW and k.owner == 2 for k in cone.constraints)
    assert any(k.kind == SC.ScopeConstraintKind.INFER and k.owner == 3 for k in cone.constraints)
    back = ZbcModel.from_bytes(model.to_bytes())
    act_roundtrip.check(model.activations, back.image_activations)


_RUN = """import std_pkg::*;
component pss_top {
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind bp *;
  action w1 { output buf_s o; rand bit[8] k; constraint k < 3; constraint o.v == k + 20;
    exec post_solve { print("w1 %d", o.v); } }
  action w2 { output buf_s o; constraint o.v in [6..10]; exec post_solve { print("w2 %d", o.v); } }
  action read { input buf_s i; constraint i.v in [8..12]; exec post_solve { print("r %d", i.v); } }
  action t { activity { @BODY@ } }
}
"""


def test_bc_runs_an_inferred_producer_when_no_object_fits():
    # M9a3b: read has no producer in t; bc runs an inferred one first,
    # solved with read (w2's o.v in 8..10). w1 is a candidate whose object
    # can never fit (20..22): the probe solve skips it on every seed.
    from .test_activity_bc_runs import trace

    seen = set()
    for seed in range(8):
        w, r = trace(_RUN.replace("@BODY@", "do read;"), root="pss_top::t", seed=seed)
        assert w.split()[0] == "w2" and w.split()[1] == r.split()[1]
        assert 8 <= int(r.split()[1]) <= 10
        seen.add(r)
    assert len(seen) > 1


def test_a_later_read_picks_the_inferred_object_instead_of_inferring_again():
    # a buffer object may have many consumers: only the first read infers
    from .test_activity_bc_runs import trace

    got = trace(_RUN.replace("@BODY@", "repeat (3) { do read; }"), root="pss_top::t", seed=1)
    assert [x.split()[0] for x in got] == ["w2", "r", "r", "r"]
    assert len({x.split()[1] for x in got}) == 1


def test_an_inferred_producer_runs_from_a_saved_image():
    # M9a3c: the candidates, sites and INFER constraints survive the image
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.interp import NativeBlobBackend, run_model

    from .test_activity_bc_runs import _lower

    back = ZbcModel.from_bytes(_lower(_RUN.replace("@BODY@", "do read;"), root="pss_top::t").to_bytes())
    for seed in range(4):
        lines = []
        run_model(back, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        w, r = [ln.strip() for ln in lines if ln.strip()]
        assert w.split()[0] == "w2" and w.split()[1] == r.split()[1]


_CHAIN_RUN = """import std_pkg::*;
component pss_top {
  buffer raw_s { rand bit[8] v; }
  buffer mid_s { rand bit[8] v; }
  pool raw_s rp;
  pool mid_s mp;
  bind rp *;
  bind mp *;
  action src { output raw_s o; constraint o.v < 50; exec post_solve { print("src %d", o.v); } }
  action xform { input raw_s i; output mid_s o; constraint o.v == i.v + 1;
    exec post_solve { print("x %d %d", i.v, o.v); } }
  action sink { input mid_s i; constraint i.v > 10; exec post_solve { print("sink %d", i.v); } }
  action t { activity { @BODY@ } }
}
"""


def test_bc_infers_a_chain_of_producers():
    # M9a4: sink needs xform, which needs src; both inferred, solved together
    # (sink's i.v > 10 reaches src's o.v through xform)
    from .test_activity_bc_runs import trace

    for seed in range(4):
        s, x, k = trace(_CHAIN_RUN.replace("@BODY@", "do sink;"), root="pss_top::t", seed=seed)
        v = int(s.split()[1])
        assert 10 <= v < 50
        assert x.split() == ["x", str(v), str(v + 1)] and k.split() == ["sink", str(v + 1)]


def test_a_chain_stops_at_an_object_the_activity_produced():
    # src runs in the activity: only xform is inferred, and reads src's object
    from .test_activity_bc_runs import trace

    got = trace(_CHAIN_RUN.replace("@BODY@", "do src; do sink;"), root="pss_top::t", seed=2)
    assert [g.split()[0] for g in got] == ["src", "x", "sink"]
    assert got[0].split()[1] == got[1].split()[1]


_STATE = """import std_pkg::*;
component pss_top {
  state st_s { rand bit[4] s; constraint initial -> s == 0; }
  pool st_s stp;
  bind stp *;
  action W { output st_s o; exec post_solve { print("W %d", o.s); } }
  action R { input st_s i; constraint i.s == 5; exec post_solve { print("R %d", i.s); } }
  action t { activity { @BODY@ } }
}
"""


def test_a_state_writer_is_a_hidden_node_solved_with_its_reader():
    # M9a5a (corpus flow.state.infer_writer): R's state input may be fed by
    # an inferred W, a node no activity traverses, in R's cone; its
    # constraints are off (INFER) until bc runs it.
    from zuspec.ir.core import scenario as SC

    from .test_activity_bc_runs import _lower

    model = _lower(_STATE.replace("@BODY@", "do R;"), root="pss_top::t")
    (tree,) = [t.tree for t in model.activations.values() if len(t.tree.nodes) > 1]
    (r,) = [n for n in tree.nodes if n.type_qname == "pss_top::R"]
    (w,) = [n for n in tree.nodes if n.inferred_for is not None]
    assert (w.path, w.type_qname, w.inferred_for) == ("#0.i$infer0", "pss_top::W", (r.id, "i", 0))
    assert r.state_infer == [("i", [(0, [w.id])])] and r.picks == []
    assert any((s.owner, s.target) == (r.id, w.id) for s in tree.sites)
    (cone,) = [c for c in tree.cones if w.id in c.nodes]
    assert r.id in cone.nodes
    assert any(k.kind == SC.ScopeConstraintKind.INFER and k.owner == w.id for k in cone.constraints)


def test_bc_infers_a_state_writer_when_the_current_object_does_not_fit():
    # M9a5b: the initial object has s == 0; R needs 5, so bc runs an
    # inferred W first, solved with R; a second R reads W's object and
    # infers nothing.
    from .test_activity_bc_runs import trace

    for seed in range(4):
        assert trace(_STATE.replace("@BODY@", "do R;"), root="pss_top::t",
                     seed=seed) == ["W 5", "R 5"]
    assert trace(_STATE.replace("@BODY@", "repeat (2) { do R; }"), root="pss_top::t",
                 seed=1) == ["W 5", "R 5", "R 5"]


def test_an_inferred_state_writer_runs_from_a_saved_image():
    # M9a5c: the reader's state_infer list survives the image
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.interp import NativeBlobBackend, run_model

    from .test_activity_bc_runs import _lower

    model = _lower(_STATE.replace("@BODY@", "do R;"), root="pss_top::t")
    back = ZbcModel.from_bytes(model.to_bytes())
    (tree,) = [t.tree for t in back.activations.values() if len(t.tree.nodes) > 1]
    (r,) = [n for n in tree.nodes if n.type_qname == "pss_top::R"]
    assert r.state_infer and r.state_infer[0][0] == "i"
    for seed in range(4):
        lines = []
        run_model(back, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        assert [ln.strip() for ln in lines if ln.strip()] == ["W 5", "R 5"]


_COUNTER = """import std_pkg::*;
component pss_top {
  state cnt_s { rand bit[4] v; constraint initial -> v == 0; constraint v == prev.v + 1; }
  pool cnt_s cp;
  bind cp *;
  action Inc { output cnt_s o; exec post_solve { print("Inc %d", o.v); } }
  action R { input cnt_s i; constraint i.v == @N@; exec post_solve { print("R %d", i.v); } }
  action t { activity { do R; } }
}
"""


def test_an_inferred_state_writer_gets_writers_of_its_own():
    # M9a5c: a counter read at 3 from 0 needs a chain of three Inc, the
    # same action repeated, each solved from the one before it
    from .test_activity_bc_runs import trace

    for seed in range(3):
        assert trace(_COUNTER.replace("@N@", "3"), root="pss_top::t",
                     seed=seed) == ["Inc 1", "Inc 2", "Inc 3", "R 3"]


def test_a_state_chain_past_the_laid_out_levels_is_planned():
    # be-bc's chain planner (interp/state_chain.py) runs each step through
    # the reader's own inferred writer, so it is not held to the MAX_DEPTH
    # levels of inferred nodes laid out here
    from .test_activity_bc_runs import trace

    assert trace(_COUNTER.replace("@N@", "12"), root="pss_top::t", seed=1) == \
        ["Inc %d" % k for k in range(1, 13)] + ["R 12"]


def test_without_the_planner_a_chain_longer_than_the_limit_is_an_error(monkeypatch):
    import pytest

    from zuspec.be.bc.interp import state_chain
    from zuspec.be.bc.interp.activation import ScopeUnsatError
    from .test_activity_bc_runs import trace

    monkeypatch.setattr(state_chain, "ENABLED", False)
    with pytest.raises(ScopeUnsatError):
        trace(_COUNTER.replace("@N@", "12"), root="pss_top::t", seed=1)


def test_no_writer_is_inferred_when_the_current_object_fits():
    from .test_activity_bc_runs import trace

    src = _STATE.replace("i.s == 5", "i.s == 0").replace("@BODY@", "do R;")
    assert trace(src, root="pss_top::t", seed=1) == ["R 0"]


_STREAM = """import std_pkg::*;
component pss_top {
  stream str_s { rand bit[8] v; }
  pool str_s sp;
  bind sp *;
  action send { output str_s o; }
  action receive { input str_s i; }
  action recv2 { input str_s i; constraint i.v < 10; }
  action t { activity { @BODY@ } }
}
"""


def test_stream_partners_are_listed_for_each_side():
    # M9a6a: an output's possible partners are the pool's consumers, an
    # input's its producers; each is a new node, so none is explicit
    t, pl = _planner(_STREAM.replace("@BODY@", "do send;"), "pss_top::t")
    assert [_tree(c) for c in pl.stream_slots(0, "pss_top::send", "o")] == [
        ("receive", False, {}), ("recv2", False, {})]
    assert [_tree(c) for c in pl.stream_slots(0, "pss_top::receive", "i")] == [
        ("send", False, {})]


def test_a_stream_partner_is_a_hidden_node_next_to_its_producer():
    # M9a6a (corpus flow.stream.infer): send alone in a sequence has no
    # partner, so each possible receiver is a hidden node at send's site
    # whose input INFER constraints make one object with send's output
    from zuspec.ir.core import scenario as SC

    from .test_activity_bc_runs import _lower

    model = _lower(_STREAM.replace("@BODY@", "do send;"), root="pss_top::t")
    (tree,) = [t.tree for t in model.activations.values() if len(t.tree.nodes) > 1]
    (s,) = [n for n in tree.nodes if n.type_qname == "pss_top::send"]
    hid = [n for n in tree.nodes if n.inferred_for is not None]
    assert [(n.path, n.type_qname, n.inferred_for) for n in hid] == [
        ("#0.o$infer0", "pss_top::receive", (s.id, "o", 0)),
        ("#0.o$infer1", "pss_top::recv2", (s.id, "o", 1))]
    assert s.stream_infer == [("o", [(0, [n.id for n in hid])])]
    assert all(any((st.owner, st.target) == (s.id, n.id) for st in tree.sites) for n in hid)
    (cone,) = [c for c in tree.cones if hid[0].id in c.nodes]
    assert s.id in cone.nodes
    assert any(k.kind == SC.ScopeConstraintKind.INFER and k.owner == hid[0].id
               for k in cone.constraints)


def test_paired_streams_infer_no_partner():
    from .test_activity_bc_runs import _lower

    model = _lower(_STREAM.replace("@BODY@", "parallel { do send; do receive; }"),
                   root="pss_top::t")
    for t in model.activations.values():
        assert all(n.inferred_for is None and not n.stream_infer for n in t.tree.nodes)


def test_a_bound_stream_pair_in_a_sequence_is_a_located_error():
    # LRM 13.2 d: an explicit partner that cannot start together is an
    # error, not a reason to infer another
    from zuspec.ir.core.xf.validate import UnsupportedConstructError

    from .test_activity_bc_runs import _lower

    body = "s: do send; r: do receive; bind s.o r.i;"
    with pytest.raises(UnsupportedConstructError, match="start together with the partner it is bound to"):
        _lower(_STREAM.replace("@BODY@", body), root="pss_top::t")


def test_a_stream_with_no_possible_partner_is_a_located_error():
    from zuspec.ir.core.xf.validate import UnsupportedConstructError

    from .test_activity_bc_runs import _lower

    src = _STREAM.replace("action receive { input str_s i; }", "").replace(
        "action recv2 { input str_s i; constraint i.v < 10; }", "")
    with pytest.raises(UnsupportedConstructError, match="no partner can be inferred"):
        _lower(src.replace("@BODY@", "do send;"), root="pss_top::t")


_STREAM_RUN = """import std_pkg::*;
component pss_top {
  stream str_s { rand bit[8] v; }
  pool str_s sp;
  bind sp *;
  action send { output str_s o; constraint o.v < 40;
    exec post_solve { print("send %d", o.v); } exec body { print("send body"); } }
  action receive { input str_s i; constraint i.v > 20;
    exec post_solve { print("recv %d", i.v); } exec body { print("recv body"); } }
  action recv2 { input str_s i; constraint i.v > 100; exec post_solve { print("recv2 %d", i.v); } }
  action t { activity { @BODY@ } }
}
"""


def test_bc_starts_an_inferred_stream_partner_with_its_producer():
    # M9a6b (UC5): send has no receiver; bc turns one inferred partner on
    # at send's solve (recv2 can never take send's object: the probe skips
    # it), starts it with send and ends t only once both are done
    from .test_activity_bc_runs import trace

    seen = set()
    for seed in range(8):
        got = trace(_STREAM_RUN.replace("@BODY@", "do send; "), root="pss_top::t", seed=seed)
        vals = {x.split()[0]: x.split()[1] for x in got if x.split()[1] != "body"}
        assert sorted(vals) == ["recv", "send"] and vals["send"] == vals["recv"], got
        assert 20 < int(vals["send"]) < 40
        assert "recv body" in got and "send body" in got, got
        seen.add(vals["send"])
    assert len(seen) > 1


def test_an_inferred_stream_partner_runs_in_a_loop_and_from_a_saved_image():
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.interp import NativeBlobBackend, run_model

    from .test_activity_bc_runs import _lower

    model = _lower(_STREAM_RUN.replace("@BODY@", "repeat (2) { do send; }"), root="pss_top::t")
    back = ZbcModel.from_bytes(model.to_bytes())
    (tree,) = [t.tree for t in back.activations.values() if len(t.tree.nodes) > 1]
    (s,) = [n for n in tree.nodes if n.type_qname == "pss_top::send"]
    assert s.stream_infer and s.stream_infer[0][0] == "o"
    for seed in range(4):
        lines = []
        run_model(back, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        got = [ln.strip() for ln in lines if ln.strip() and "body" not in ln]
        assert [x.split()[0] for x in got].count("recv") == 2, got
        sends = [x.split()[1] for x in got if x.startswith("send")]
        recvs = [x.split()[1] for x in got if x.startswith("recv")]
        assert sends == recvs, got


_ATOMIC_RUN = """import std_pkg::*;
component pss_top {
  buffer cfg_s { rand bit[8] v; }
  pool cfg_s cp;
  bind cp *;
  action config { output cfg_s o; exec post_solve { print("config %d", o.v); } }
  action bad { output cfg_s o; constraint o.v == 1; exec post_solve { print("bad %d", o.v); } }
  action A { exec post_solve { print("A"); } }
  action B { input cfg_s i; constraint i.v == 7; exec post_solve { print("B %d", i.v); } }
  action t { activity { @BODY@ } }
}
"""


def test_an_action_an_atomic_block_needs_is_inferred_before_it():
    # M9a7a (11.3.7): B's producer runs before the block, not between A and B
    from .test_activity_bc_runs import trace

    for seed in range(1, 5):
        got = trace(_ATOMIC_RUN.replace("@BODY@", "atomic { do A; do B; }"),
                    root="pss_top::t", seed=seed)
        assert got == ["config 7", "A", "B 7"], got


def test_atomic_inference_runs_from_a_saved_image():
    from zuspec.be.bc.model import ZbcModel
    from zuspec.be.bc.interp import NativeBlobBackend, run_model

    from .test_activity_bc_runs import _lower

    model = _lower(_ATOMIC_RUN.replace("@BODY@", "atomic { do A; do B; }"), root="pss_top::t")
    back = ZbcModel.from_bytes(model.to_bytes())
    for seed in range(1, 5):
        lines = []
        run_model(back, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        got = [ln.strip() for ln in lines if ln.strip()]
        assert got == ["config 7", "A", "B 7"], got


def test_no_action_is_inferred_inside_an_atomic_block():
    # bad, earlier in the block, writes B's pool, so nothing runs before the
    # block; its object cannot fit B, and inferring config inside is refused
    from zuspec.be.bc.interp.activation import ScopeUnsatError

    from .test_activity_bc_runs import trace

    with pytest.raises(ScopeUnsatError, match=r"inside an atomic block \(11\.3\.7\)"):
        trace(_ATOMIC_RUN.replace("@BODY@", "atomic { do bad; do B; }"), root="pss_top::t", seed=1)


_LOCK_RUN = """import std_pkg::*;
component pss_top {
  resource rs_s { }
  pool[@N@] rs_s rp;
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind rp *;
  bind bp *;
  action hold { lock rs_s r; exec post_solve { print("hold %d", r.instance_id); } }
  action w_lock { output buf_s o; lock rs_s r; exec post_solve { print("w_lock %d", r.instance_id); } }
  action w_free { output buf_s o; exec post_solve { print("w_free"); } }
  action read { input buf_s i; exec post_solve { print("read"); } }
  action t { activity { parallel { do hold; do read; } } }
}
"""


def test_a_producer_whose_lock_cannot_be_granted_is_not_inferred():
    # M9a7b: read's producer runs in hold's parallel branch; with one rs_s
    # instance, held by hold, w_lock cannot lock and w_free is inferred
    from .test_activity_bc_runs import trace

    for seed in range(8):
        got = trace(_LOCK_RUN.replace("@N@", "1"), root="pss_top::t", seed=seed)
        assert got == ["hold 0", "w_free", "read"], got


def test_a_producer_that_locks_another_instance_may_be_inferred():
    from .test_activity_bc_runs import trace

    seen = set()
    for seed in range(8):
        got = trace(_LOCK_RUN.replace("@N@", "2"), root="pss_top::t", seed=seed)
        w = got[1].split()
        if w[0] == "w_lock":
            assert w[1] != got[0].split()[1], got
        seen.add(w[0])
    assert seen == {"w_lock", "w_free"}


_SELECT_RUN = """import std_pkg::*;
component pss_top {
  buffer s_s { rand bit[8] v; }
  pool s_s sp;
  bind sp *;
  action mk { output s_s o; constraint o.v == 1; exec post_solve { print("mk"); } }
  action use { input s_s i; constraint i.v == 1; exec post_solve { print("use"); } }
  action use7 { input s_s i; constraint i.v == 7; exec post_solve { print("use7"); } }
  action A { exec post_solve { print("A"); } }
  action t { activity { @BODY@ } }
}
"""


def test_a_select_branch_that_cannot_get_its_input_is_skipped():
    # M9a7c (M8b5b): mk is a producer of s_s, so use7's branch is not dead
    # before the run, but no object fits it and mk cannot be inferred for it
    from .test_activity_bc_runs import trace

    for seed in range(8):
        got = trace(_SELECT_RUN.replace("@BODY@", "select { do use7; do A; }"),
                    root="pss_top::t", seed=seed)
        assert got == ["A"], got


def test_a_select_branch_whose_input_can_be_inferred_is_kept():
    from .test_activity_bc_runs import trace

    seen = set()
    for seed in range(8):
        got = trace(_SELECT_RUN.replace("@BODY@", "select { do use; do A; }"),
                    root="pss_top::t", seed=seed)
        assert got in (["mk", "use"], ["A"]), got
        seen.add(got[-1])
    assert seen == {"use", "A"}


def test_a_select_none_of_whose_branches_can_run_names_them():
    from zuspec.be.bc.interp.ops_proc import VMError

    from .test_activity_bc_runs import trace

    with pytest.raises(VMError, match=r"branch 0: traversal .*use7.*none can be inferred"):
        trace(_SELECT_RUN.replace("@BODY@", "select { do use7; do use7; }"),
              root="pss_top::t", seed=1)


_SELECT_LOCK_RUN = """import std_pkg::*;
component pss_top {
  resource rs_s { }
  pool[2] rs_s rp;
  bind rp *;
  action lk { lock rs_s r; exec post_solve { print("lk %d", r.instance_id); } }
  action sh { share rs_s r; exec post_solve { print("sh %d", r.instance_id); } }
  action t {
    activity {
      parallel {
        select { do lk; do sh; }
        select { do lk; do sh; }
        select { do lk; do sh; }
      }
    }
  }
}
"""


def test_a_select_and_lock_in_parallel_leaves_room_for_every_branch():
    # M9a8c: two lockers would leave nothing for the third branch, so each
    # select's choice narrows the footprint and at most one lk is chosen
    from .test_activity_bc_runs import trace

    seen = set()
    for seed in range(20):
        got = trace(_SELECT_LOCK_RUN, root="pss_top::t", seed=seed)
        assert len(got) == 3, got
        locks = [g.split()[1] for g in got if g.startswith("lk")]
        shares = {g.split()[1] for g in got if g.startswith("sh")}
        assert len(locks) <= 1, got
        assert not (set(locks) & shares), got
        seen.add(len(locks))
    assert seen == {0, 1}


def _check_select_lock(got):
    assert len(got) == 3, got
    locks = [g.split()[1] for g in got if g.startswith("lk")]
    shares = {g.split()[1] for g in got if g.startswith("sh")}
    assert len(locks) <= 1, got
    assert not (set(locks) & shares), got
    return len(locks)


@pytest.mark.parametrize("seed", [7, 39])
def test_bug26_a_select_in_parallel_leaves_a_branch_for_its_sibling_selects(seed):
    # Bug 26: seeds on which two selects each took lk (each had an instance
    # in its footprint), leaving the third neither an instance to lock nor
    # one to share ("select: no branch can run"). A select in a parallel
    # chooses only a branch that leaves every select still to choose in the
    # other branches one it can take (LRM 11.4.4.1 f, 11.3.4).
    from .test_activity_bc_runs import trace

    got = trace(_SELECT_LOCK_RUN, root="pss_top::t", seed=seed)
    _check_select_lock(got)
    assert trace(_SELECT_LOCK_RUN, root="pss_top::t", seed=seed) == got


def test_bug26_select_and_lock_in_parallel_over_many_seeds():
    from .test_activity_bc_runs import trace

    seen = {_check_select_lock(trace(_SELECT_LOCK_RUN, root="pss_top::t", seed=s))
            for s in range(200)}
    assert seen == {0, 1}
