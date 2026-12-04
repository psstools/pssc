"""`action` data fields traversed in an activity on bc (4c2: ACT-DECL.6).

LRM 12.3.1: an activity may traverse "a data type declared in the context
action with the action modifier. In the latter case, it is randomized, but
has no observed execution or duration" (Ex 59). The field is a rand field
of its action, solved with it; its one traversal runs nothing. A second
traversal, or one in a loop, would randomize it again: refused, located.
"""
import pytest

from .test_activity_bc_runs import _ACTIONS, trace

_D = 'action D { rand bit[4] f1; exec body { message(NONE, "f%d", f1); } } '


def _vals(src, seeds=range(8)):
    return [[int(x[1:]) for x in trace(_ACTIONS % (_D + src), seed=s)]
            for s in seeds]


def test_a_traversed_data_field_is_randomized_under_its_constraint():
    got = _vals("action T { action bit[4] n; constraint n < 5; D d; "
                "activity { n; d with { f1 == n; }; } }")
    assert all(len(v) == 1 and v[0] < 5 for v in got)
    assert len({v[0] for v in got}) > 1


def test_lrm_example_59():
    """`max; b1 with { a1.f1 <= max; };` -- b2 shows max."""
    got = _vals("action T { action bit[4] mx; D b1, b2; "
                "activity { mx; b1 with { f1 <= mx; }; b2 with { f1 == mx; }; } }")
    assert all(v[0] <= v[1] for v in got)
    assert len({v[1] for v in got}) > 1


def test_the_traversal_runs_nothing():
    src = _ACTIONS % "action T { action bit[4] n; A a; activity { a; n; } }"
    assert trace(src) == ["A"]


def test_a_traversal_in_a_later_activity():
    got = _vals("action T { action bit[4] n; constraint n == 9; D d; "
                "activity { n; } activity { d with { f1 == n; }; } }")
    assert all(v == [9] for v in got)


@pytest.mark.parametrize("body, msg", [
    ("n; d with { f1 == n; }; n;", "second traversal of the action data field 'n'"),
    ("repeat (2) { n; } d;", "action data field 'n' in a loop"),
    ("replicate (2) { n; } d;", "action data field 'n' in a loop"),
    ("parallel { n; d; } n;", "second traversal of the action data field 'n'"),
])
def test_a_second_or_looped_traversal_is_refused(body, msg):
    src = _ACTIONS % (_D + "action T { action bit[4] n; D d; activity { %s } }"
                      % body)
    with pytest.raises(AssertionError, match=msg):
        trace(src)
