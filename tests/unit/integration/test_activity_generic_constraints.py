"""A generic constraint named as an activity statement on bc (4h: GC.13,
GC.14, RZ.16, X.13).

LRM 13.1.1, 16.4.11: ``d1;`` in an activity applies the zero-parameter
generic (or deprecated ``dynamic``) constraint *d1* on the branch where it
is referenced and to the rest of the activity. In ``select { d1; d2; }``
(Ex 157) only the taken branch's constraint holds, and the values chosen
before the select must leave a legal branch: the select prunes a branch
whose constraints cannot hold, and the action tree adds "one branch's
constraints hold" as lookahead before it.
"""
import pytest

from zuspec.be.bc.interp import faults

from .test_activity_bc_runs import _ACTIONS, trace

_D = 'action D { rand bit[4] x; exec body { message(NONE, "x%d", x); } } '

SEEDS = range(16)


def _runs(act, seeds=SEEDS):
    """Per seed, the x of each D in the order they ran."""
    return [[int(w[1:]) for w in trace(_ACTIONS % (_D + act), seed=s)]
            for s in seeds]


def test_a_dynamic_constraint_statement_applies_its_body():
    got = _runs("action T { D a, b; dynamic constraint d1 { b.x < a.x; "
                "b.x <= 5; } activity { a; d1; b; } }")
    assert all(b < a and b <= 5 for a, b in got), got
    assert len({b for _, b in got}) > 1


def test_a_zero_parameter_generic_constraint_statement_applies_its_body():
    got = _runs("action T { D a, b; constraint d1() { b.x == a.x + 1; } "
                "activity { a; d1; b; } }")
    assert all(b == (a + 1) % 16 for a, b in got), got


def test_an_unreferenced_dynamic_constraint_still_constrains_nothing():
    got = _runs("action T { D a, b; dynamic constraint d1 { b.x == 0; } "
                "activity { a; b; } }")
    assert any(b != 0 for _, b in got)


_EX157 = ("action T { D a, b; "
          "dynamic constraint d1 { b.x < a.x; b.x <= 5; } "
          "dynamic constraint d2 { b.x > a.x; b.x <= 7; } "
          "activity { a; select { d1; d2; } b; } }")


def test_ex157_the_taken_branchs_constraint_holds():
    """Each run satisfies one branch; both branches are taken over the
    seeds. Calibrated: a select that does not prune the branch whose
    constraint cannot hold any more fails on some seed."""
    got = _runs(_EX157)
    assert all((b < a and b <= 5) or (b > a and b <= 7) for a, b in got), got
    assert any(b < a for a, b in got) and any(b > a for a, b in got)
    with faults.inject("select-no-prune"), pytest.raises(Exception,
                                                         match="no values"):
        _runs(_EX157)


_TIGHT = ("action T { D a, b; "
          "dynamic constraint d1 { b.x < a.x; b.x > 12; } "
          "dynamic constraint d2 { b.x > a.x; b.x < 3; } "
          "activity { a; select { d1; d2; } b; } }")


def test_values_before_a_select_leave_one_branch_legal():
    """RZ.16: only a.x in {0, 1, 14, 15} leaves a branch legal, so `a`
    looks ahead into the select. Calibrated with lookahead off."""
    got = _runs(_TIGHT)
    assert all(a in (0, 1, 14, 15) for a, _ in got), got
    assert all((b < a and b > 12) or (b > a and b < 3) for a, b in got), got
    with faults.inject("no-lookahead"), pytest.raises(Exception,
                                                      match="no values"):
        _runs(_TIGHT)


def test_lookahead_through_sequence_branches_with_activity_constraints():
    got = _runs("action T { D a, b; activity { a; select { "
                "sequence { constraint { b.x < a.x; b.x > 12; } } "
                "constraint { b.x > a.x; b.x < 3; } } b; } }")
    assert all(a in (0, 1, 14, 15) for a, _ in got), got


def test_a_with_on_a_generic_constraint_statement_is_refused():
    with pytest.raises(Exception, match="takes no 'with'"):
        _runs("action T { D a; dynamic constraint d1 { a.x == 1; } "
              "activity { a; d1 with { 1 == 1; }; } }", seeds=[0])
