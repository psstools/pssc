"""Replicate design §3.3 rule 2 (risk K1): a constraint in a loop body over a
node traversed *after* the loop couples every copy to that node.

An unlabeled constant-count ``replicate`` is then unrolled, one node per copy;
a ``repeat`` (D7) and a non-constant ``replicate`` are refused, located. A node
committed *before* the loop does not couple it.
"""
import pytest

from .test_activity_bc_runs import _lower
from .test_replicate_gaps import _src, _traces

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def test_index_variable_and_statement_label_survive_the_unroll():
    t = ("P c; activity { L: replicate (i : 3) { do P with { v < c.v; v >= i; }; } c; }")
    for r in _traces(t, seeds=range(15)):
        assert len(r) == 4 and r[3] > max(r[:3]) and r[2] >= 2, r


def test_activity_constraint_in_the_body_couples():
    t = ("P c; activity { replicate (2) { P p; p; constraint p.v + 1 < c.v; } c; }")
    for r in _traces(t, seeds=range(15)):
        assert len(r) == 3 and r[2] > max(r[:2]) + 1, r


def test_nested_loop_inside_the_body_is_coupled_too():
    t = ("P c; activity { replicate (2) { replicate (2) { do P with { v < c.v; }; } } c; }")
    for r in _traces(t, seeds=range(15)):
        assert len(r) == 5 and r[4] > max(r[:4]), r


def test_a_node_committed_before_the_loop_does_not_couple():
    # Stays a loop: repeat is accepted, and every copy reads the committed c.
    t = "P c; activity { c; repeat (3) { do P with { v > c.v; }; } }"
    for r in _traces(t, seeds=range(10)):
        assert len(r) <= 4 and all(x > r[0] for x in r[1:]), r


def test_unbounded_coupled_replicate_is_refused_located():
    # A bounded rand count is accepted (BOUNDED, P4.4); one with no upper
    # bound is not.
    t = ("rand int n; P c; "
         "activity { replicate (n) { do P with { v < c.v; }; } c; }")
    with pytest.raises(Exception, match=r"replicate at line 8 needs a bounded count because a constraint in its body reads c.*'n' has no upper bound below 64") as e:
        _lower(_src(t))
    assert getattr(getattr(e.value, "loc", None), "line", None) == 8
