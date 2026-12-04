"""Several activities in one action on bc (4c1: ACT-DECL.2, ACT-INH.1).

LRM 12: "If more than one activity is specified in an action, the execution
semantics are the same as if the activity statements were combined in a
schedule statement." An ``extend`` of the action may add one. Before 4c1 a
second activity was refused in ast2ir ``_body_activity``.
"""
import pytest

from .test_activity_bc_runs import _ACTIONS, _PLAN, trace


def test_two_activities_both_run():
    src = _ACTIONS % "action T { A a; B b; activity { a; } activity { b; c; } C c; }"
    assert sorted(trace(src)) == ["A", "B", "C"]


def test_each_activity_keeps_its_own_order():
    src = _ACTIONS % ("action T { A a; B b; C c; "
                      "activity { a; b; } activity { c; } }")
    for seed in range(6):
        got = trace(src, seed=seed)
        assert got.index("A") < got.index("B")


def test_activities_are_scheduled_not_sequenced():
    """Two writers of one state pool, one per activity: as in a written
    `schedule`, the seed picks which goes first."""
    src = _PLAN % "action T { W1 w1; W2 w2; activity { w1; } activity { w2; } }"
    seen = {tuple(trace(src, seed=seed)) for seed in range(16)}
    assert seen == {("W1", "W2"), ("W2", "W1")}


@pytest.mark.parametrize("where", ["before", "between", "after"])
def test_sequence_constraint_orders_the_activities(where):
    c = "constraint sequence {b, a};"
    acts = ["activity { a; }", "activity { b; }"]
    body = {"before": [c] + acts, "between": [acts[0], c, acts[1]],
            "after": acts + [c]}[where]
    src = _ACTIONS % ("action T { A a; B b; %s }" % " ".join(body))
    for seed in range(4):
        assert trace(src, seed=seed) == ["B", "A"]


def test_three_activities():
    src = _ACTIONS % ("action T { activity { do A; } activity { do B; } "
                      "activity { do C; } }")
    assert sorted(trace(src)) == ["A", "B", "C"]


def test_activity_constraint_in_one_activity_holds():
    src = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[4] v; exec body { message(NONE, "A%d", v); } }
    action T { A a1, a2;
        activity { a1; constraint a1.v == 3; }
        activity { a2 with { v == 7; }; } }
}
"""
    assert sorted(trace(src)) == ["A3", "A7"]


_EXT = """\
import std_pkg::*;
component pss_top {
    action A { exec body { message(NONE, "A"); } }
    action B { exec body { message(NONE, "B"); } }
    action T { A a; activity { a; } }
}
%s
"""


def test_extend_adds_an_activity():
    src = _EXT % "extend action pss_top::T { B b; activity { b; } }"
    assert sorted(trace(src)) == ["A", "B"]


def test_two_extends_add_two_activities():
    src = _EXT % ("extend action pss_top::T { B b; activity { b; } }\n"
                  "extend action pss_top::T { activity { do A; } }")
    assert sorted(trace(src)) == ["A", "A", "B"]
