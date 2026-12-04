"""Scheduling constraints (LRM 16.2) beyond members of one schedule: a
target never traversed holds vacuously (SC.7, 16.2 d), and a target in a
branch of a member orders that member."""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import _ACTIONS, _lower, trace


@pytest.mark.parametrize("cons", ["sequence {b, a, c}", "sequence {c, b, a}",
                                  "sequence {b, c, a}"])
def test_untraversed_handle_holds_vacuously(cons):
    """`C c;` is declared but never traversed: the rest still orders."""
    src = _ACTIONS % ("action T { A a; B b; C c; activity { schedule { a; b; } "
                      "constraint %s; } }" % cons)
    for seed in range(6):
        assert trace(src, seed=seed) == ["B", "A"]


def test_untraversed_handle_in_parallel_constraint_holds_vacuously():
    src = _ACTIONS % ("action T { A a; B b; C c; activity { schedule { a; b; "
                      "constraint parallel {a, b, c}; } } }")
    assert sorted(trace(src)) == ["A", "B"]


@pytest.mark.parametrize("decl", ["A a; C c;", "A a; B b; C c;"])
def test_constraint_with_one_traversed_target_holds_vacuously(decl):
    """Only `a` is ever traversed: nothing to order, in no schedule."""
    src = _ACTIONS % ("action T { %s activity { a; constraint sequence {c, a}; } }"
                      % decl)
    assert trace(src) == ["A"]


@pytest.mark.parametrize("taken", [True, False])
def test_handle_in_branch_orders_its_member(taken):
    """`c` sits in an `if` member: taken, it runs after `a`; not taken, the
    constraint holds vacuously."""
    src = _ACTIONS % ("action T { A a; B b; C c; rand bool x; constraint x == %s; "
                      "activity { schedule { if (x) { c; } b; a; } "
                      "constraint sequence {b, a, c}; } }"
                      % ("true" if taken else "false"))
    want = ["B", "A", "C"] if taken else ["B", "A"]
    for seed in range(6):
        assert trace(src, seed=seed) == want


def test_handle_in_select_branch_orders_its_member():
    src = _ACTIONS % ("action T { A a; B b; C c; activity { schedule { "
                      "select { c; b; } a; } constraint sequence {a, c}; } }")
    for seed in range(8):
        t = trace(src, seed=seed)
        assert t in (["A", "C"], ["A", "B"], ["B", "A"]), t


def test_parallel_constraint_on_branch_target_rejected():
    src = _ACTIONS % ("action T { A a; C c; activity { schedule { "
                      "if (true) { c; } a; } constraint parallel {a, c}; } }")
    with pytest.raises(UnsupportedConstructError, match="whole members"):
        _lower(src)


def test_two_targets_in_one_member_rejected():
    src = _ACTIONS % ("action T { A a; B b; C c; activity { schedule { "
                      "{ c; b; } a; } constraint sequence {b, c}; } }")
    with pytest.raises(UnsupportedConstructError, match="same schedule member"):
        _lower(src)


def test_parallel_constraint_members_start_together():
    """SC.4: `b` and `c` are spawned in one fork, before either body runs."""
    from zuspec.be.bc.interp import NativeBlobBackend, run_model
    from zuspec.be.bc.trace.sink import MemorySink
    src = _ACTIONS % ("action T { A a; B b; C c; activity { schedule { a; b; c; "
                      "constraint parallel {b, c}; } } }")
    for seed in range(4):
        sink = MemorySink()
        run_model(_lower(src), seed=seed, solve_backend=NativeBlobBackend(),
                  out=lambda _: None, sink=sink)
        kinds = [(e.kind, e.detail.get("stim")) for e in sink.events]
        starts = [i for i, (k, s) in enumerate(kinds)
                  if k == "INVOKE" and s in ("T#0.b#0", "T#0.c#0")]
        first_body = min(i for i, (k, _) in enumerate(kinds) if k == "IMPORT")
        assert len(starts) == 2 and max(starts) < first_body, kinds


@pytest.mark.parametrize("cons,want", [("sequence {c, b}", ["P", "C", "B"]),
                                       ("sequence {b, c}", ["B", "P", "C"])])
def test_inferred_producer_under_sequence_constraint(cons, want):
    """X.24: `c`'s producer is inferred; it still runs before `c`, and the
    constraint orders `c` against `b`."""
    from .test_activity_bc_runs import _PLAN
    src = _PLAN % ("action T { C c; B b; activity { schedule { c; b; "
                   "constraint %s; } } }" % cons)
    for seed in range(4):
        assert trace(src, seed=seed) == want


def test_lrm_sub_flow_example_refused():
    """SC.6, LRM 16.2.2: relating sub-actions of two compound members."""
    src = _ACTIONS % """
    action D { exec body { message(NONE, "D"); } }
    action my_sub_flow { A a; B b; C c; D d;
        activity { sequence { a; schedule { b; c; d; }; }; }; }
    action T { my_sub_flow sf1, sf2;
        activity { schedule { sf1; sf2; }; };
        constraint sequence {sf1.a, sf2.b};
        constraint parallel {sf1.b, sf2.b, sf2.d}; }"""
    with pytest.raises(UnsupportedConstructError,
                       match="'sf1.a' is not a member .* synchronize") as e:
        _lower(src)
    assert e.value.loc is not None
