"""The shape table (ir-core ``xf/pss_lower/shapes.py``; dv-solve
scenario-shapes design §5.1, step G4a).

A shape is an inferable action type in a component instance, projected
onto its flow-object references and whatever its constraints connect to
them; the rest is its residual. The static filter (a least fixpoint over
shapes) must agree with the planner it is to replace on whether each
buffer input can be fed at all, except where the planner's depth cap
binds: shapes have none.
"""
import json
import os

import pytest

from zuspec.ir.core.xf import PSSToScenarioPass
from zuspec.ir.core.xf.pss_lower.icl import IclTable
from zuspec.ir.core.xf.pss_lower.infer import InferPlanner, MAX_DEPTH
from zuspec.ir.core.xf.pss_lower.layout import action_fields, object_layout
from zuspec.ir.core.xf.pss_lower.shapes import BUFFER, STREAM, ShapeTable

from .test_infer_planner import _CHAIN, _STREAM
from .test_pool_binding import _ctx, _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

CORPUS = os.path.join(os.path.dirname(__file__), "..", "..", "..", "packages",
                      "pss-corpus", "compliance")


def _shapes(src, root="pss_top::T"):
    """The shape table of export *root*, through the pass (with the types'
    solve problems)."""
    ctx = _ctx(src)
    comp, _, action = root.rpartition("::")
    module = PSSToScenarioPass(root=comp, exports=[action]).lower(ctx)
    return module.trees[action].shapes


def _short(a):
    return a.rsplit("::", 1)[-1]


_PROJ = """
buffer data_s { rand bit[8] v; rand bit[8] w; }
component pss_top {
    pool data_s dp;
    bind dp *;
    action P {
        output data_s o;
        rand bit[8] k;
        rand bit[8] z;
        bit[8] lim;
        constraint o.v == k + 1;
        constraint k < lim;
        constraint z < 5;
    }
    action C { input data_s i; }
    action T { activity { do C; } }
}
"""


def test_a_shape_is_its_ports_and_what_their_constraints_reach():
    st = _shapes(_PROJ)
    sh = st.of(0, "pss_top::P")
    assert sh is not None and sh.viable
    names = _names(st, "pss_top::P")
    assert sorted(names[s] for s in sh.slots) == ["k", "lim", "o.v", "o.w"]
    assert sorted(names[s] for s in sh.residual) == ["z"]
    assert len(sh.constraints) == 2            # o.v == k + 1 and k < lim, not z < 5
    # lim is not rand: pre_solve may set it, and it decides bind legality
    assert [names[s] for s in sh.inputs] == ["lim"]
    [o] = sh.ports
    assert (o.field, o.kind, o.output) == ("o", BUFFER, True)
    assert [names[s] for s in o.slots] == ["o.v", "o.w"]
    assert [sh.slots[i] for i in o.index] == list(o.slots)


def _names(st, action):
    """Object slot -> dotted leaf name of *action*."""
    leaves = object_layout(action_fields(st.types[action], st.types), st.types)
    return {i: lf.name for i, lf in enumerate(leaves)}


def test_candidates_come_from_the_pools_and_explicit_ones_are_marked():
    st = _shapes(_CHAIN.replace("do C;", "do C; do Y;"))
    c = st.of(0, "pss_top::C")
    [i] = c.ports
    assert [(_short(x.action), x.field, x.explicit) for x in i.cands] == [("X", "o", False)]
    x = st.of(0, "pss_top::X")
    assert [(_short(y.action), y.explicit) for y in x.port("i").cands] == [("Y", True)]
    assert x.viable and st.feedable(0, "pss_top::C", "i")


def test_shapes_that_need_each_other_are_not_viable():
    src = _CHAIN.replace("action Y { output b_s o; }",
                         "action Y { input a_s i; output b_s o; }")
    ctx, t = _table(src)
    st = ShapeTable(IclTable(t, "pss_top::T"), {})
    assert not st.of(0, "pss_top::X").viable and not st.of(0, "pss_top::Y").viable
    assert not st.feedable(0, "pss_top::C", "i")


def test_shapes_have_no_depth_cap():
    n = MAX_DEPTH + 2
    decls = "".join("buffer b%d_s { rand bit[8] v; }\n" % i for i in range(n))
    pools = "".join("pool b%d_s p%d; bind p%d *;\n" % (i, i, i) for i in range(n))
    acts = "action A0 { output b0_s o; }\n" + "".join(
        "action A%d { input b%d_s i; output b%d_s o; }\n" % (i, i - 1, i)
        for i in range(1, n))
    src = decls + ("component pss_top {\n%s%saction C { input b%d_s i; }\n"
                   "action T { activity { do C; } }\n}\n" % (pools, acts, n - 1))
    ctx, t = _table(src)
    icl = IclTable(t, "pss_top::T")
    assert InferPlanner(icl).slots(0, "pss_top::C", "i") == ()     # the planner's cap
    st = ShapeTable(icl, {})
    assert st.feedable(0, "pss_top::C", "i")
    assert all(s.viable for s in st.shapes.values())


def test_a_stream_port_lists_the_planners_partners_on_both_sides():
    src = _STREAM.replace("@BODY@", "do send;")
    st = _shapes(src, "pss_top::t")
    ctx, t = _table(src)
    pl = InferPlanner(IclTable(t, "pss_top::t"))
    for action, field in (("send", "o"), ("receive", "i"), ("recv2", "i")):
        p = st.of(0, "pss_top::" + action).port(field)
        assert p.kind == STREAM
        want = [(c.action, c.field, c.explicit)
                for c in pl.stream_slots(0, "pss_top::" + action, field)]
        assert [(c.action, c.field, c.explicit) for c in p.cands] == want
        assert want


# -- the static filter against the planner ------------------------------------

_MODELS = {
    "chain": (_CHAIN, "pss_top::T"),
    "chain_explicit": (_CHAIN.replace("do C;", "do C; do X;"), "pss_top::T"),
    "chain_cycle": (_CHAIN.replace("action Y { output b_s o; }",
                                   "action Y { input a_s i; output b_s o; }"), "pss_top::T"),
    "proj": (_PROJ, "pss_top::T"),
}


def _corpus():
    out = {}
    for area in ("flow", "neg", "resource"):
        d = os.path.join(CORPUS, area)
        if not os.path.isdir(d):
            continue
        for case in sorted(os.listdir(d)):
            if "infer" not in case:
                continue
            with open(os.path.join(d, case, "test.json")) as fp:
                meta = json.load(fp)
            with open(os.path.join(d, case, "test.pss")) as fp:
                out[area + "/" + case] = (fp.read(), meta["run"]["root"])
    return out


_MODELS.update(_corpus())


@pytest.mark.parametrize("name", sorted(_MODELS))
def test_the_filter_agrees_with_the_planner(name):
    src, root = _MODELS[name]
    comp = root.rpartition("::")[0]
    ctx, t = _table(src, root=comp)
    icl = IclTable(t, root)
    pl, st = InferPlanner(icl), ShapeTable(icl, {})
    checked = 0
    for inst in sorted(t.insts):
        for a in icl.actions_of(inst):
            for f in pl._buffer_inputs(a):
                if t.pool_of(inst, a, f) is None:
                    continue
                assert st.feedable(inst, a, f.name) == bool(pl.slots(inst, a, f.name)), \
                    (inst, a, f.name)
                checked += 1
    assert checked or name.startswith(("flow/state", "flow/stream")), name
