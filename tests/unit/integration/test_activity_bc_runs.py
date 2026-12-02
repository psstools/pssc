"""Activities run on bc: what a traversal RUNS, observed as a trace.

P0 of docs/design/activity-flow-resource-bc-design.md. Every test here runs
the whole pipeline (PSS -> ast2ir -> PSSToScenarioPass -> lower_module ->
the interpreter) and compares what the exec bodies print, because the
defects this guards against produced a well-formed program that ran the
WRONG action: a traversal whose target the lowering did not know ran
coroutine 0.
"""
import os
import tempfile
from typing import List

import pytest

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.ir.core.xf import PSSToScenarioPass
from zuspec.ir.core.xf.validate import UnsupportedConstructError
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.lower import lower_module
from zuspec.be.bc.lower.errors import LoweringError


def _lower(src: str, root: str = "pss_top::T", lookahead: bool = True):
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
    module = PSSToScenarioPass(root=comp, exports=[action],
                               lookahead=lookahead).lower(ctx)
    return lower_module(module, entry_action=action, solve_unconstrained=True)


def trace(src: str, root: str = "pss_top::T", seed: int = 0) -> List[str]:
    """Run *root* and return the lines its exec bodies print."""
    lines: List[str] = []
    run_model(_lower(src, root), seed=seed, solve_backend=NativeBlobBackend(),
              out=lines.append)
    return [ln.strip() for ln in lines if ln.strip()]


# A is declared first, so it is coroutine 0: a traversal that falls back to
# the default coroutine prints "A".
_ACTIONS = """\
import std_pkg::*;
component pss_top {
    action A { exec body { message(NONE, "A"); } }
    action B { exec body { message(NONE, "B"); } }
    action C { exec body { message(NONE, "C"); } }
    %s
}
"""


def test_handle_traversal_runs_its_type():
    assert trace(_ACTIONS % "action T { B b1; activity { b1; } }") == ["B"]


def test_two_handles_same_type():
    assert trace(_ACTIONS % "action T { B b1, b2; activity { b1; b2; } }") \
        == ["B", "B"]


def test_handles_of_different_types_in_order():
    assert trace(_ACTIONS % "action T { C c1; B b1; activity { c1; b1; c1; } }") \
        == ["C", "B", "C"]


def test_qualified_type_traversal():
    assert trace(_ACTIONS % "action T { activity { do pss_top::B; do C; } }") \
        == ["B", "C"]


def test_bodiless_traversal_runs_nothing():
    """A bodiless action contributes no line, and does not shift the next
    traversal onto another action."""
    src = _ACTIONS % "action Z { } action T { activity { do Z; do B; } }"
    assert trace(src) == ["B"]


def test_unresolved_target_is_an_error():
    """A hand-built INVOKE to a name nothing lowered is refused -- it does not
    run coroutine 0."""
    from zuspec.ir.core import scenario as SC
    src = _ACTIONS % "action T { activity { do B; } }"
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link())
    finally:
        os.unlink(fname)
    module = PSSToScenarioPass(root="pss_top", exports=["T"]).lower(ctx)
    t = module.coroutines["T"]
    invokes = [s for s in _walk(t.body) if isinstance(s, SC.ScInvoke)]
    assert invokes, "expected an INVOKE of B"
    invokes[0].target = "no_such_action"
    with pytest.raises(LoweringError, match="no_such_action"):
        lower_module(module, entry_action="T", solve_unconstrained=True)


def test_handle_of_a_sub_component_action_runs():
    """A sub-component's action runs (P1.5): in the sub-component's one
    instance."""
    src = """\
import std_pkg::*;
component sub_c { action S { exec body { message(NONE, "S"); } } }
component pss_top {
    sub_c sub;
    action A { exec body { message(NONE, "A"); } }
    action T { sub_c::S s; activity { s; } }
}
"""
    assert trace(src) == ["S"]


def test_an_action_of_a_component_not_instantiated_is_rejected():
    """9.1.5.1: only actions of instantiated components can run -- refused,
    with the target named, never run as coroutine 0."""
    src = """\
import std_pkg::*;
component sub_c { action S { exec body { message(NONE, "S"); } } }
component pss_top {
    action A { exec body { message(NONE, "A"); } }
    action T { sub_c::S s; activity { s; } }
}
"""
    with pytest.raises(UnsupportedConstructError, match="sub_c::S.*not instantiated"):
        _lower(src)


def _walk(stmts):
    for s in stmts or []:
        yield s
        for attr in ("body", "branches", "then_body", "else_body"):
            v = getattr(s, attr, None)
            if isinstance(v, list):
                for x in v:
                    if isinstance(x, list):
                        yield from _walk(x)
                    else:
                        yield from _walk([x])


def test_p0_trace_probe():
    """The design doc's probe: a handle, a qualified type and an atomic body.
    Before P0 this ran `A A` -- coroutine 0 twice, and the atomic body
    dropped."""
    src = _ACTIONS % ("action T { B b1; "
                      "activity { b1; do pss_top::B; atomic { do B; } } }")
    assert trace(src) == ["B", "B", "B"]


def test_single_statement_loop_bodies_run():
    src = _ACTIONS % ("action T { activity { repeat (2) do B; "
                      "if (1 > 0) do C; else do A; } }")
    assert trace(src) == ["B", "B", "C"]


# Join specs reach bc as JoinKind (F7): before, ast2ir spelled them as
# strings, which bc's dispatch on JoinKind did not recognise.
def test_parallel_join_first_runs():
    src = _ACTIONS % "action T { activity { parallel join_first(1) { do B; do C; } } }"
    assert sorted(trace(src)) == ["B", "C"]


def test_parallel_join_none_runs():
    src = _ACTIONS % ("action T { activity { parallel join_none { do B; do C; } "
                      "do A; } }")
    assert sorted(trace(src)) == ["A", "B", "C"]


def test_parallel_join_branch_runs_and_continues_after_named_branch():
    src = _ACTIONS % ("action T { activity { L0: parallel join_branch(L2) "
                      "{ L1: do B; L2: do C; } do A; } }")
    assert sorted(trace(src)) == ["A", "B", "C"]


def test_parallel_join_select_runs():
    src = _ACTIONS % ("action T { activity { parallel join_select(1) "
                      "{ do B; do C; } do A; } }")
    assert sorted(trace(src)) == ["A", "B", "C"]


def test_join_branch_unknown_label_is_located_error():
    src = _ACTIONS % ("action T { activity { parallel join_branch(LX) "
                      "{ L1: do B; do C; } } }")
    with pytest.raises(Exception, match="unknown identifier 'LX'"):
        trace(src)


# --- P0.23: `repeat ... while` and `replicate` ---------------------------------

def test_repeat_while_runs_body_first():
    """`repeat {...} while (c)` is do-while: the body runs before the first
    test, so a false condition still runs it once."""
    src = _ACTIONS % ("action T { rand bit[2] n; constraint n == 3; "
                      "activity { repeat do B; while (n < 2); } }")
    assert trace(src) == ["B"]


def test_replicate_runs_count_times():
    src = _ACTIONS % "action T { activity { replicate (3) do B; } }"
    assert trace(src) == ["B", "B", "B"]


def test_labeled_replicate_runs_each_iteration():
    """`R[]` names each iteration's instances: P1.4 unrolls it, each
    iteration on its own node of the action tree."""
    src = _ACTIONS % "action T { activity { replicate (2) R[]: do B; } }"
    assert trace(src) == ["B", "B"]


# --- P0.24: a compound action's own pre_solve / post_solve ---------------------

def test_compound_pre_post_solve_run():
    src = _ACTIONS % ("""action T {
        exec pre_solve { message(NONE, "T.pre"); }
        exec post_solve { message(NONE, "T.post"); }
        activity { do B; }
    }""")
    assert trace(src) == ["T.pre", "T.post", "B"]


@pytest.mark.parametrize("kind", ["pre_solve", "post_solve"])
@pytest.mark.parametrize("ref", ["a.x", "this.a.x", "bs[1].x"])
def test_compound_solve_exec_may_not_read_a_sub_action(kind, ref):
    """A compound's pre_solve/post_solve runs before its activity, when
    every action handle is uninitialized, so reading a sub-action's
    attribute there is illegal (13.4.8, 13.4.12 a). It used to read the
    slot's initial 0 silently (bug 8, probe D2b)."""
    src = _ACTIONS % ("""action X { rand bit[4] x; exec body { message(NONE, "X"); } }
    action T {
        X a; X bs[2];
        bit[8] s;
        exec %s { s = %s; }
        activity { a; bs[1]; }
    }""" % (kind, ref))
    with pytest.raises(LoweringError, match=r"reads sub-action '(a|bs\[1\])'.*13\.4\.8") as ex:
        _lower(src)
    assert ex.value.loc is not None and ex.value.loc.line, "a refusal says where"


def test_compound_solve_exec_may_use_its_own_fields_and_flow_refs():
    """The check is for sub-action handles only: a compound's own rand
    fields are solved before its post_solve."""
    src = _ACTIONS % ("""action T {
        rand bit[4] k; bit[8] s;
        constraint k == 3;
        exec post_solve { s = k + 1; }
        activity { if (s == 4) do B; else do C; }
    }""")
    assert trace(src) == ["B"]


def test_pre_solve_value_reaches_the_activity():
    src = _ACTIONS % ("""action T {
        int k;
        exec pre_solve { k = 1; }
        activity { if (k == 1) do B; else do C; }
    }""")
    assert trace(src) == ["B"]


# --- P0.25: `schedule` (D4) ----------------------------------------------------

def test_schedule_noninteracting_runs_all():
    src = _ACTIONS % "action T { activity { schedule { do B; do C; } } }"
    assert sorted(trace(src)) == ["B", "C"]


_FLOW = """\
import std_pkg::*;
component pss_top {
    buffer d_b { rand bit[4] v; }
    resource r_r { }
    pool d_b dp; bind dp *;
    pool [1] r_r rp; bind rp *;
    action P { output d_b o; exec body { message(NONE, "P"); } }
    action L { lock r_r r; exec body { message(NONE, "L"); } }
    action L2 { lock r_r r; exec body { message(NONE, "L2"); } }
    action S1 { share r_r r; exec body { message(NONE, "S1"); } }
    action S2 { share r_r r; exec body { message(NONE, "S2"); } }
    action W { activity { do L; } }
    action B { exec body { message(NONE, "B"); } }
    %s
}
"""


@pytest.mark.parametrize("member", ["do L;", "do W;"])
def test_schedule_with_resource_member_runs(member):
    """A member with a resource claim -- directly, or through a compound
    action -- runs beside one that claims nothing."""
    src = _FLOW % ("action T { activity { schedule { %s do B; } } }" % member)
    assert sorted(trace(src)) == ["B", "L"]


@pytest.mark.parametrize("first", ["do L;", "do W;", "do S1;"])
def test_schedule_lockers_of_one_resource_take_turns(first):
    """M8b2b: members that lock the one resource of a pool of 1 (directly,
    through a compound action, or lock against share) run one after the
    other, in both orders across seeds."""
    src = _FLOW % ("action T { activity { schedule { %s do L2; } } }" % first)
    name = first[3:-1].replace("W", "L")
    runs = {tuple(trace(src, seed=k)) for k in range(12)}
    assert runs == {(name, "L2"), ("L2", name)}


def test_schedule_sharers_of_one_resource_both_run():
    src = _FLOW % "action T { activity { schedule { do S1; do S2; } } }"
    assert sorted(trace(src)) == ["S1", "S2"]


def test_schedule_with_unconsumed_output_runs():
    src = _FLOW % "action T { activity { schedule { do P; do B; } } }"
    assert sorted(trace(src)) == ["B", "P"]


# --- M8b2: planner v0 orders members that exchange flow objects ----------------

_PLAN = """\
import std_pkg::*;
component pss_top {
    buffer d_b { rand bit[4] v; }
    buffer e_b { rand bit[4] v; }
    state s_s { rand bit[4] v; }
    pool d_b dp; bind dp *;
    pool e_b ep; bind ep *;
    pool s_s sp; bind sp *;
    action P { output d_b o; exec body { message(NONE, "P"); } }
    action C { input d_b i; exec body { message(NONE, "C"); } }
    action W1 { output s_s o; exec body { message(NONE, "W1"); } }
    action W2 { output s_s o; exec body { message(NONE, "W2"); } }
    action X1 { input d_b i; output e_b o; exec body { message(NONE, "X1"); } }
    action X2 { input e_b i; output d_b o; exec body { message(NONE, "X2"); } }
    action PP { activity { do P; } }
    action B { exec body { message(NONE, "B"); } }
    %s
}
"""


@pytest.mark.parametrize("body", ["do P; do C;", "do C; do P;", "do C; do PP;"])
def test_schedule_runs_producer_before_consumer(body):
    """Written in either order, or through a compound action, the buffer's
    producer completes before its consumer starts (LRM 13.3.5, 14.4)."""
    src = _PLAN % ("action T { activity { schedule { %s } } }" % body)
    for seed in range(4):
        assert trace(src, seed=seed) == ["P", "C"]


def test_schedule_consumer_waits_for_every_producer():
    src = _PLAN % "action T { activity { schedule { do C; do P; do P; do B; } } }"
    for seed in range(4):
        out = [x for x in trace(src, seed=seed) if x != "B"]
        assert out == ["P", "P", "C"]


def test_schedule_state_writers_take_turns_in_seeded_order():
    """Two writers of one state pool never overlap; which goes first is the
    seed's choice."""
    src = _PLAN % "action T { activity { schedule { do W1; do W2; } } }"
    seen = {tuple(trace(src, seed=seed)) for seed in range(16)}
    assert seen == {("W1", "W2"), ("W2", "W1")}


def test_schedule_buffer_cycle_rejected():
    src = _PLAN % "action T { activity { schedule { do X1; do X2; } } }"
    with pytest.raises(UnsupportedConstructError, match="cycle"):
        _lower(src)


def test_schedule_join_first_over_interacting_members_rejected():
    src = _PLAN % ("action T { activity { schedule join_first(1) "
                   "{ do P; do C; } } }")
    with pytest.raises(UnsupportedConstructError, match="join"):
        _lower(src)


# --- M8b3: scheduling constraints (LRM 16.2) shape the schedule ---------------

@pytest.mark.parametrize("where", ["inside", "beside"])
def test_sequence_constraint_orders_state_writers(where):
    """`constraint sequence` picks one of the orders the seed could pick,
    written in the schedule or beside it in the activity."""
    c = "constraint sequence {w2, w1};"
    body = ("schedule { w1; w2; %s }" % c if where == "inside"
            else "schedule { w1; w2; } %s" % c)
    src = _PLAN % ("action T { W1 w1; W2 w2; activity { %s } }" % body)
    for seed in range(6):
        assert trace(src, seed=seed) == ["W2", "W1"]


@pytest.mark.parametrize("first", [True, False])
def test_sequence_constraint_in_action_body_orders_schedule(first):
    """LRM 13.3.7: written in the action body, before or after the
    activity, it orders the schedule as if written in the activity."""
    c = "constraint sequence {b, a};"
    act = "activity { schedule { a; b; } }"
    body = f"{c} {act}" if first else f"{act} {c}"
    src = _ACTIONS % ("action T { A a; B b; %s }" % body)
    for seed in range(6):
        assert trace(src, seed=seed) == ["B", "A"]


def test_sequence_constraint_in_action_body_without_activity_rejected():
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, (_ACTIONS % "action T { A a1, a2; "
                      "constraint sequence {a1, a2}; }").encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    assert any("needs an activity" in e for e in map(str, ctx.errors)), ctx.errors


def test_sequence_constraint_orders_independent_labelled_members():
    src = _ACTIONS % ("action T { activity { schedule { L1: do B; L2: do C; "
                      "constraint sequence {L2, L1}; } } }")
    for seed in range(6):
        assert trace(src, seed=seed) == ["C", "B"]


def test_parallel_constraint_over_independent_members_runs_both():
    src = _ACTIONS % ("action T { B b; C c; activity { schedule { b; c; "
                      "constraint parallel {b, c}; } } }")
    assert sorted(trace(src)) == ["B", "C"]


def test_sequence_constraint_against_flow_rejected():
    src = _PLAN % ("action T { P p; C c; activity { schedule { p; c; "
                   "constraint sequence {c, p}; } } }")
    with pytest.raises(UnsupportedConstructError, match="legal order"):
        _lower(src)


def test_parallel_constraint_over_tied_members_rejected():
    """Writers of one state cannot overlap (LRM 16.2 e)."""
    src = _PLAN % ("action T { W1 w1; W2 w2; activity { schedule { w1; w2; "
                   "constraint parallel {w1, w2}; } } }")
    with pytest.raises(UnsupportedConstructError, match="cannot run in parallel"):
        _lower(src)


def test_parallel_constraint_with_waiting_member_rejected():
    src = _PLAN % ("action T { C c; B b; activity { schedule { do P; c; b; "
                   "constraint parallel {c, b}; } } }")
    with pytest.raises(UnsupportedConstructError, match="start together"):
        _lower(src)


def test_scheduling_constraint_outside_one_schedule_rejected():
    src = _ACTIONS % ("action T { B b1, b2; activity { b1; schedule { b2; do C; } "
                      "constraint sequence {b1, b2}; } }")
    with pytest.raises(UnsupportedConstructError, match="not a member"):
        _lower(src)


# --- M8b4: stream partners start together and share one object ---------------

_STREAM = """\
import std_pkg::*;
component pss_top {
    stream s_s { rand bit[8] v; }
    pool s_s sp; bind sp *;
    action SP { output s_s o; constraint o.v < 20;
                exec body { message(NONE, "P %%d", o.v); } }
    action SC { input s_s i; constraint i.v > 10;
                exec body { message(NONE, "C %%d", i.v); } }
    action B { exec body { message(NONE, "B"); } }
    action X { activity { parallel { do SP; do SC; } } }
    %s
}
"""


@pytest.mark.parametrize("body", [
    "action T { activity { parallel { do SP; do SC; } } }",
    "action T { activity { schedule { do SC; do SP; } } }",
    "action T { SP p; SC c; activity { parallel { p; c; } bind p.o c.i; } }",
    "action T { activity { do B; do X; } }",
])
def test_stream_partners_share_one_object(body):
    """The producer's and the consumer's constraints both hold on the one
    object (LRM 13.2 c), paired implicitly or by `bind`."""
    for seed in range(4):
        lines = [ln for ln in trace(_STREAM % body, seed=seed) if ln != "B"]
        vals = {ln.split()[0]: int(ln.split()[1]) for ln in lines}
        assert sorted(vals) == ["C", "P"] and vals["P"] == vals["C"]
        assert 10 < vals["P"] < 20


@pytest.mark.parametrize("body", [
    "action T { activity { do SP; } }",
    "action T { activity { parallel { do SP; sequence { do B; do SC; } } } }",
    "action T { activity { parallel { do SP; do SC; do SC; } } }",
])
def test_stream_without_parallel_partner_gets_inferred_partners(body):
    """M9a6a: a stream reference with no partner that starts with it gets
    partners inferred through shapes (G4d; test_shape_infer.py)."""
    model = _lower(_STREAM % body)
    assert any(getattr(t.tree, "stream_shapes", None) for t in model.activations.values())


def test_stream_bind_in_sequence_rejected():
    with pytest.raises(UnsupportedConstructError, match="start together"):
        _lower(_STREAM % "action T { SP p; SC c; activity { p; c; bind p.o c.i; } }")


_STREAM_INST = """\
import std_pkg::*;
component d_c {
    int tag;
    stream s_s { rand bit[8] v; }
    pool s_s sp; bind sp *;
    action SP { output s_s o; exec body { message(NONE, "P %d", comp.tag); } }
    action SC { input s_s i; exec body { message(NONE, "C %d", comp.tag); } }
}
component pss_top {
    d_c d0, d1;
    exec init_down { d0.tag = 0; d1.tag = 1; }
    action U { activity { parallel { do d_c::SP; do d_c::SC; } } }
}
"""


def test_stream_partners_share_a_component_instance():
    """Each instance of d_c has its own stream pool, so partners run in the
    same instance (M8b4b; corpus flow_basic.pss)."""
    seen = set()
    for seed in range(8):
        lines = trace(_STREAM_INST, root="pss_top::U", seed=seed)
        assert sorted(ln[0] for ln in lines) == ["C", "P"]
        assert lines[0][2:] == lines[1][2:], lines
        seen.add(lines[0][2:])
    assert seen == {"0", "1"}


@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_replicate_directly_in_parallel_rejected(kind):
    """There `replicate` expands into branches (LRM 11.5.1); a loop would be
    one branch, which changes what a join waits for."""
    src = _ACTIONS % ("action T { activity { %s { replicate (2) do B; do C; } } }"
                      % kind)
    with pytest.raises(UnsupportedConstructError, match="replicate"):
        _lower(src)


# --- M8b5a: select skips branches that can never run ---------------------------

_SELECT_FEAS = """\
import std_pkg::*;
component pss_top {
    buffer buf_s { rand bit[8] v; } pool buf_s bp; bind bp *;
    resource rs_s { } pool[%d] rs_s rp; bind rp *;
    action C { input buf_s i; exec body { message(NONE, "C"); } }
    action L { lock rs_s r; exec body { message(NONE, "L"); } }
    action H { lock rs_s r; exec body { message(NONE, "H"); } }
    action B { exec body { message(NONE, "B"); } }
    %s
    action T { activity { %s } }
}
"""


def _select_seen(pool: int, extra: str, body: str) -> set:
    return {ln for seed in range(16)
            for ln in trace(_SELECT_FEAS % (pool, extra, body), seed=seed)}


def test_select_skips_branch_whose_buffer_no_action_produces():
    """No action type outputs buf_s, so `do C` can never get its input."""
    assert _select_seen(1, "", "select { do C; do B; }") == {"B"}


def test_select_keeps_branch_whose_buffer_is_produced():
    extra = "action P { output buf_s o; exec body { message(NONE, \"P\"); } }"
    assert _select_seen(1, extra, "do P; select { do C; do B; }") == {"P", "C", "B"}


@pytest.mark.parametrize("pool, seen", [(1, {"H", "B"}), (2, {"H", "L", "B"})])
def test_select_skips_branch_locking_what_a_parallel_sibling_holds(pool, seen):
    """H holds the pool's one instance while the select starts beside it."""
    assert _select_seen(pool, "", "parallel { do H; select { do L; do B; } }") == seen


def test_select_with_no_branch_that_can_run_rejected():
    with pytest.raises(UnsupportedConstructError, match="no branch of this select"):
        _lower(_SELECT_FEAS % (1, "", "parallel { do H; select { do C; do L; } }"))


# --- select picks only branches the constraints in force allow (bug 19) -------
# 11.4.4.1 f: a branch is valid "according to the active constraint and
# scheduling requirements"; one no solution can run is never chosen.

_SELECT_CON = """\
import std_pkg::*;
component pss_top {
    action X {
        rand bit[8] in [1..3] ch;
        rand bit[8] tag;
        exec body { message(NONE, "%%u", tag); }
    }
    action T {
        %s
        activity { repeat (40) { %s } }
    }
}
"""


def _tags(decl: str, body: str, seeds=range(4)) -> set:
    return {ln for seed in seeds
            for ln in trace(_SELECT_CON % (decl, body), seed=seed)}


def test_select_skips_branch_whose_with_contradicts_the_action():
    """Probe E3: branch 2's `ch == 5` contradicts X's own `ch in [1..3]`."""
    assert _tags("", "select { do X with { tag == 1; }; "
                     "do X with { tag == 2; ch == 5; }; "
                     "do X with { tag == 3; }; }") == {"1", "3"}


def test_select_skips_branch_a_parent_constraint_rules_out():
    """The contradiction is in the compound's constraint over the handle the
    branch traverses (lookahead from the select into the branch)."""
    assert _tags("X x; constraint x.tag > 4;",
                 "select { x with { tag == 2; }; do X with { tag == 7; }; }") == {"7"}


def test_select_skips_branch_a_committed_value_rules_out():
    """The branch is feasible on its own; the value `p` chose before the
    select makes it impossible on the iterations where `p.tag` is 0."""
    src = _SELECT_CON % ("X p, q; constraint p.tag < 2; constraint q.tag == p.tag;",
                         "p; select { q with { tag == 1; }; do X with { tag == 9; }; }")
    pairs = set()
    for seed in range(4):
        got = trace(src, seed=seed)
        pairs |= set(zip(got[0::2], got[1::2]))
    assert pairs <= {("0", "9"), ("1", "1"), ("1", "9")}
    assert ("0", "9") in pairs and ("1", "1") in pairs


def test_weighted_select_is_random_not_a_rotation():
    """Bug 20 (probe E3b): weights 1:3 gave exactly 75:225 on every seed, as
    the pattern `3331` (next_below read the LCG's low bits). The draws now
    vary with the seed and do not repeat every four."""
    src = _SELECT_CON % ("", "select { [1]: do X with { tag == 1; }; "
                             "[3]: do X with { tag == 3; }; }")
    src = src.replace("repeat (40)", "repeat (200)")
    model = _lower(src)
    counts = set()
    for seed in range(4):
        lines: List[str] = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                  out=lines.append)
        got = [ln.strip() for ln in lines if ln.strip()]
        assert len(got) == 200 and got[:4] * 50 != got
        assert 20 <= got.count("1") <= 80
        counts.add(got.count("1"))
    assert len(counts) > 1


def test_select_with_no_feasible_branch_is_an_error():
    with pytest.raises(Exception, match="no branch can run"):
        trace(_SELECT_CON % ("", "select { do X with { ch == 5; }; "
                                 "do X with { ch == 0; }; }"))
