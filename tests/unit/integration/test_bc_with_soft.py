"""Soft constraints in ``with`` and activity constraints on bc (plan F3.2b).

At one traversal, a soft in its ``with`` outranks one in an activity
constraint of the enclosing action, which outranks one in the traversed
action's own type; a hard constraint anywhere still wins. Each conflict test
is calibrated: it fails when the ranks are reversed (the lower one wins).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_HDR = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[4] val; %s exec body { message(NONE, "%%u", val); } }
"""


def _vals(a_con, src, seeds=range(8)):
    model = _lower(_HDR % a_con + src + "\n}\n")
    out = set()
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.update(int(v) for ln in lines for v in ln.split())
    return out


def test_a_with_soft_holds_alone():
    assert _vals("", "action T { activity { do A with { soft val == 7; }; } }") == {7}


def test_a_with_soft_beats_the_types_soft():
    assert _vals("constraint soft val == 3;",
                 "action T { activity { do A with { soft val == 7; }; } }") == {7}


def test_a_hard_type_constraint_beats_a_with_soft():
    got = _vals("constraint val < 5;",
                "action T { activity { do A with { soft val == 7; }; } }")
    assert got and all(v < 5 for v in got) and len(got) > 1


def test_an_activity_constraint_soft_beats_the_types_soft():
    assert _vals("constraint soft val == 3;",
                 "action T { A a; activity { a; constraint { soft a.val == 7; } } }") == {7}


def test_a_with_soft_beats_an_activity_constraint_soft():
    assert _vals("", "action T { A a; activity { a with { soft val == 2; }; "
                     "constraint { soft a.val == 7; } } }") == {2}


def test_a_with_soft_beats_the_parents_type_soft():
    assert _vals("", "action T { A a; constraint soft a.val == 9; "
                     "activity { a with { soft val == 2; }; } }") == {2}
