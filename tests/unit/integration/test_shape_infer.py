"""Buffer inference through shapes on bc (dv-solve scenario-shapes design
§5.2, steps G4b-G4d; be-bc ``interp/shape_infer.py``).

A consumer no completed object fits is fed by an arrangement of the shapes
that may feed it, grown at run time and run producers first. The planner's
hidden tree, which this replaced (G4d), capped depth at ``MAX_DEPTH`` and
refused a stream on an inferred action or on an action traversed twice;
the cases here past those limits failed on it (calibrations retired with
it).
"""
import os
import tempfile

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.ir.core.xf import PSSToScenarioPass
from zuspec.ir.core.xf.pss_lower.infer import MAX_DEPTH
from zuspec.ir.core.xf.pss_lower.lower import UnsupportedConstructError
from zuspec.be.bc.interp import shape_infer
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import ScopeUnsatError
from zuspec.be.bc.lower import lower_module

from .test_infer_planner import _CHAIN_RUN, _LOCK_RUN

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _module(src, root):
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator(floats=True).translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert not ctx.errors, ctx.errors
    comp, _, action = root.rpartition("::")
    module = PSSToScenarioPass(root=comp, exports=[action]).lower(ctx)
    return lower_module(module, entry_action=action, solve_unconstrained=True)


def _trace(src, root="pss_top::t", seed=1):
    lines = []
    run_model(_module(src, root), seed=seed, solve_backend=NativeBlobBackend(),
              out=lines.append)
    return [x.strip() for x in lines if x.strip()]


def _ladder(W, d, target=None):
    """W transforms ``o.v == i.v + c`` (c = 1..W) and a source ``o.v == 0``
    on one buffer type; R needs ``i.v == target`` (default (d-1)*W: d-1
    transforms of W). bench/infer_buffer/run.py is the same model."""
    acts = "".join(
        "  action T%d { input b_s i; output b_s o; constraint o.v == i.v + %d;\n"
        "    exec body { message(NONE, \"T%d %%d %%d\", i.v, o.v); } }\n" % (c, c, c)
        for c in range(1, W + 1))
    return ("import std_pkg::*;\n"
            "component pss_top {\n"
            "  buffer b_s { rand bit[16] v; }\n"
            "  pool b_s bp;\n  bind bp *;\n"
            "  action S { output b_s o; constraint o.v == 0;\n"
            "    exec body { message(NONE, \"S 0 %%d\", o.v); } }\n"
            "%s"
            "  action R { input b_s i; constraint i.v == %d;\n"
            "    exec body { message(NONE, \"R %%d\", i.v); } }\n"
            "  action t { activity { do R; } }\n"
            "}\n" % (acts, (d - 1) * W if target is None else target))


def _check_ladder(got, target):
    """Each line's input is the line before's output; S starts at 0; R
    reads the target."""
    assert got[0].split()[0] == "S" and got[-1] == "R %d" % target, got
    prev = 0
    for ln in got[:-1]:
        name, i, o = ln.split()
        assert int(i) == prev, got
        if name != "S":
            assert int(o) == int(i) + int(name[1:]), got
        prev = int(o)
    assert prev == target


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_chain_past_the_planners_depth_is_grown(seed):
    d = MAX_DEPTH + 4
    got = _trace(_ladder(2, d), seed=seed)
    # at least d-1 transforms (T1s make it longer)
    assert len(got) >= d + 1
    _check_ladder(got, (d - 1) * 2)



def test_the_arrangement_chooses_among_producers_with_the_seed():
    # target 4 from transforms of 1, 2 and 3: several chains reach it
    chains = set()
    for seed in range(1, 25):
        got = _trace(_ladder(3, 0, target=4), seed=seed)
        _check_ladder(got, 4)
        chains.add(tuple(ln.split()[0] for ln in got))
    assert len(chains) > 1, chains


def test_lookahead_reaches_through_the_chain():
    # sink's i.v > 10 constrains src's o.v two producers up
    for seed in range(6):
        s, x, k = _trace(_CHAIN_RUN.replace("@BODY@", "do sink;"), seed=seed)
        v = int(s.split()[1])
        assert 10 <= v < 50
        assert x.split() == ["x", str(v), str(v + 1)] and k.split() == ["sink", str(v + 1)]


def test_a_pool_object_serves_a_grown_demand():
    # src ran in the activity: only xform is grown, and it reads src's object
    got = _trace(_CHAIN_RUN.replace("@BODY@", "do src; do sink;"), seed=2)
    assert [g.split()[0] for g in got] == ["src", "x", "sink"]
    assert got[0].split()[1] == got[1].split()[1]


def test_a_producer_whose_lock_cannot_be_granted_is_left_out():
    for seed in range(8):
        got = _trace(_LOCK_RUN.replace("@N@", "1"), seed=seed)
        assert got == ["hold 0", "w_free", "read"], got


def test_no_arrangement_says_so():
    src = _ladder(2, 3, target=1).replace("constraint o.v == i.v + %d;" % 1,
                                           "constraint o.v == i.v + 4;")
    # transforms add 4 and 2 to 0: never 1, at any depth
    with pytest.raises(ScopeUnsatError, match="none can, at any depth"):
        _trace(src)


def _image(m):
    from zuspec.be.bc.model import ZbcModel
    return ZbcModel.from_bytes(m.to_bytes())


@pytest.mark.parametrize("seed", range(1, 5))
def test_an_image_infers_as_the_model_does(seed):
    # G7: the image carries the shapes and their templates, and a run from
    # it arranges the same chain from the same seed
    m = _module(_ladder(2, 3), "pss_top::t")
    lines = []
    run_model(_image(m), seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    got = [x.strip() for x in lines if x.strip()]
    _check_ladder(got, 4)
    assert got == _trace(_ladder(2, 3), seed=seed)


def test_an_image_written_back_is_the_same_image():
    # a model read from an image writes back the tables it read
    m = _module(_streams(_XYZ, "activity { do X; }"), "pss_top::t")
    img = m.to_bytes()
    assert _image(m).to_bytes() == img


@pytest.mark.parametrize("seed", range(1, 4))
def test_an_image_infers_a_stream_partner(seed):
    m = _module(_streams(_XYZ, "activity { do X; }"), "pss_top::t")
    lines = []
    run_model(_image(m), seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    got = [x.strip() for x in lines if x.strip()]
    assert got == _trace(_streams(_XYZ, "activity { do X; }"), seed=seed)


@pytest.mark.parametrize("seed", range(1, 7))
def test_an_image_fixes_a_component_attribute_when_arranging(seed):
    # the template leaves comp.id a variable; the run fixes it to its value
    # in the instance arranged for. R wants lane 1, so only lanes[1] can
    # serve it: an instance tried first whose W could only write its own
    # lane must be refused by the arrangement, not by W's solve after it
    from .test_bc_flow_objects import _LANES
    src = _LANES.replace(
        "@BODY@", "    action T { activity { do lane_c::R with { i.lane == 1; }; } }")
    lines = []
    run_model(_image(_module(src, "pss_top::T")), seed=seed,
              solve_backend=NativeBlobBackend(), out=lines.append)
    got = [x.split() for x in lines if x.strip()]
    assert [g[0] for g in got] == ["W", "R"], got
    (_, lane, v), (_, comp, lane2, v2) = got
    assert comp == lane == lane2 == "1" and v == v2
    assert [" ".join(g) for g in got] == _trace(src, "pss_top::T", seed=seed)


@pytest.mark.parametrize("seed", range(1, 7))
def test_a_short_chain_is_the_shortest(seed):
    # target 8 from transforms of 1..4: T4 T4 is the shortest (scenario-
    # shapes 9, question 8: level growth)
    got = _trace(_ladder(4, 3), seed=seed)
    _check_ladder(got, 8)
    assert [g.split()[0] for g in got] == ["S", "T4", "T4", "R"], got


def test_path_growth_gives_longer_chains(monkeypatch):
    # calibration: grown one path a round, some seed's chain is longer
    monkeypatch.setattr(shape_infer, "GROWTH", "path")
    assert any(len(_trace(_ladder(4, 3), seed=s)) > 4 for s in range(1, 7))


# G4c: streams through shapes

_STREAMS = """import std_pkg::*;
component pss_top {
  buffer b_s { rand bit[8] v; }
  stream s_s { rand bit[8] w; }
  pool b_s bp; pool s_s sp; bind bp *; bind sp *;
@ACTIONS@
  action t { @T@ }
}
"""

# R's only producer P has a stream, which Q partners
_PQR = """  action P { output b_s o; output s_s so; constraint o.v == so.w + 1;
    exec body { message(NONE, "P %d %d", o.v, so.w); } }
  action Q { input s_s si; constraint si.w > 5;
    exec body { message(NONE, "Q %d", si.w); } }
  action R { input b_s i; constraint i.v == 10;
    exec body { message(NONE, "R %d", i.v); } }"""

# X's only partner Y reads a buffer, which Z outputs
_XYZ = """  action X { output s_s so; constraint so.w == 7;
    exec body { message(NONE, "X %d", so.w); } }
  action Y { input s_s si; input b_s i; constraint i.v == si.w + 1;
    exec body { message(NONE, "Y %d %d", si.w, i.v); } }
  action Z { output b_s o;
    exec body { message(NONE, "Z %d", o.v); } }"""


def _streams(actions, t):
    return _STREAMS.replace("@ACTIONS@", actions).replace("@T@", t)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_an_inferred_producer_gets_a_stream_partner(seed):
    # P is inferred for R, and its partner Q with it: they start together
    # and exchange one object
    got = _trace(_streams(_PQR, "activity { do R; }"), seed=seed)
    assert got == ["P 10 9", "Q 9", "R 10"], got


def test_a_producer_with_two_streams_is_refused():
    # R's only producer has two streams: a stream group is a pair (Stage A)
    two = _PQR.replace("output s_s so;", "output s_s so; output s_s so2;")
    with pytest.raises(Exception, match="more than one stream reference is not inferred"):
        _trace(_streams(two, "activity { do R; }"))


@pytest.mark.parametrize("seed", [1, 2])
def test_an_unpaired_stream_is_partnered_through_shapes(seed):
    # X's partner Y reads a buffer: its producer Z runs first, then X
    # starts with Y
    got = _trace(_streams(_XYZ, "activity { do X; }"), seed=seed)
    assert got == ["Z 8", "X 7", "Y 7 8"], got


def test_a_stream_of_an_action_traversed_twice():
    # each traversal gets a partner; the second Y reads the object Z
    # left in the pool (the second in a block of its own: 11.3.1.1 c)
    got = _trace(_streams(_XYZ, "X x; activity { x; { x; } }"))
    assert got == ["Z 8", "X 7", "Y 7 8", "X 7", "Y 7 8"], got


# G5: an inferred producer may run anywhere before its consumer (LRM 3.1
# p. 57, Figure 1), so before a parallel too. hold locks the only rs_s
# instance; read's only producer locks it as well, so it cannot run in
# read's branch, concurrent with hold.
_HOIST = """import std_pkg::*;
component pss_top {
  resource rs_s { }
  pool[@N@] rs_s rp;
  buffer buf_s { rand bit[8] v; }
  pool buf_s bp;
  bind rp *;
  bind bp *;
  action hold { lock rs_s r; exec body { message(NONE, "hold %d", r.instance_id); } }
  action w_lock { output buf_s o; lock rs_s r; constraint o.v == 1;
    exec body { message(NONE, "w_lock %d", r.instance_id); } }
  action w_mid { input buf_s i; output buf_s o; constraint o.v == i.v + 2;
    exec body { message(NONE, "w_mid"); } }
  action read { input buf_s i; exec body { message(NONE, "read"); } }
  action t { activity { parallel { @BODY@ } } }
}
"""


def _hoist(n, body, image=False, seed=1):
    src = _HOIST.replace("@N@", str(n)).replace("@BODY@", body)
    if not image:
        return _trace(src, seed=seed)
    lines = []
    run_model(_image(_module(src, "pss_top::t")), seed=seed,
              solve_backend=NativeBlobBackend(), out=lines.append)
    return [x.strip() for x in lines if x.strip()]


def _hoist_calibrated(n, body, want):
    """*want* on every seed, from the model and from its image; with
    ``par-hoist`` on (nothing runs before the parallel) a seed fails."""
    from zuspec.be.bc.interp import faults

    for seed in range(6):
        for image in (False, True):
            assert _hoist(n, body, image, seed) == want, (seed, image)
    with faults.inject("par-hoist"):
        with pytest.raises(ScopeUnsatError, match="no arrangement"):
            _hoist(n, body)


def test_a_producer_its_branch_cannot_lock_for_runs_before_the_parallel():
    _hoist_calibrated(1, "do hold; do read;", ["w_lock 0", "hold 0", "read"])


def test_a_chain_whose_source_locks_runs_before_the_parallel():
    # read needs v == 3: w_lock (v = 1) -> w_mid (v + 2). w_lock cannot
    # lock in read's branch, so the chain runs before the parallel
    _hoist_calibrated(1, "do hold; do read with { i.v == 3; };",
                      ["w_lock 0", "w_mid", "hold 0", "read"])


def test_two_branches_one_instance_one_producer_before_the_parallel():
    # one instance: each branch's read needs a w_lock; the footprint deals
    # the instance to one branch, the other's producer runs before the
    # parallel, and then both reads take its object
    _hoist_calibrated(1, "do read; do read;", ["w_lock 0", "read", "read"])


def test_producers_that_can_lock_in_their_branches_stay_there():
    # two instances, one per branch: each read's producer runs in its own
    # branch, on the instance the branch was dealt (as before G5)
    for seed in range(6):
        got = _hoist(2, "do read; do read;", seed=seed)
        assert sorted(g.split()[0] for g in got) == ["read", "read", "w_lock", "w_lock"]
        assert {g for g in got if g.startswith("w_lock")} == {"w_lock 0", "w_lock 1"}
