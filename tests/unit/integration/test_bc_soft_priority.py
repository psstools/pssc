"""Soft constraints on bc: which one holds when they conflict (plan F3.2).

A ``soft`` holds unless a hard constraint, or a soft of higher priority,
conflicts with it; then it is dropped as a whole. Priority follows the rule
pssc already applies to ``default`` constraints (LRM 13.1.11 d): the
containing context over a struct attribute's type, a derived type over its
base, a later statement over an earlier one (an extension is later than the
type it extends).

Each conflict test is calibrated: it fails when every soft gets the same rank
(the struct-attribute case) or when the earlier soft wins (the others).
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from ._bc_harness import solve_many, translate

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

SEEDS = range(8)


def _xs(src, field="x", **kw):
    return {r[field] for r in solve_many(src, seeds=SEEDS, **kw)}


def test_a_soft_holds_when_nothing_conflicts():
    assert _xs("component pss_top { action A { rand bit[4] x; "
               "constraint { soft x == 9; } } }") == {9}


def test_a_hard_constraint_drops_a_conflicting_soft():
    got = solve_many("component pss_top { action A { rand bit[4] x; rand bit[4] y; "
                     "constraint { x < 5; soft x == 9; soft y == 2; } } }", seeds=SEEDS)
    assert all(r["x"] < 5 for r in got)
    assert {r["y"] for r in got} == {2}


def test_the_later_soft_in_a_block_wins():
    assert _xs("component pss_top { action A { rand bit[4] x; "
               "constraint { soft x == 3; soft x == 7; } } }") == {7}


def test_the_later_block_wins():
    assert _xs("component pss_top { action A { rand bit[4] x; "
               "constraint c1 { soft x == 3; } constraint c2 { soft x == 7; } } }") == {7}


def test_the_action_wins_over_its_struct_attributes_type():
    # The struct's soft comes later in the problem, so with flat ranks it
    # would win.
    assert _xs("component pss_top { struct S { rand bit[4] v; constraint soft v == 3; } "
               "action A { rand S s; constraint soft s.v == 7; } }",
               field="s.v") == {7}


def test_a_lower_soft_still_holds_where_it_does_not_conflict():
    got = solve_many("component pss_top { action A { rand bit[4] x; rand bit[4] y; "
                     "constraint { soft x == 3 && y == 4; soft x == 7; soft y > 1; } } }",
                     seeds=SEEDS)
    assert {r["x"] for r in got} == {7}
    assert all(r["y"] > 1 for r in got)


def test_a_derived_type_wins_over_its_base():
    assert _xs("component pss_top { action B { rand bit[4] x; "
               "constraint soft x == 3; } "
               "action A : B { constraint soft x == 7; } }") == {7}


def test_an_extension_wins_over_the_type_it_extends():
    assert _xs("component pss_top { action A { rand bit[4] x; "
               "constraint soft x == 3; } } "
               "extend action pss_top::A { constraint soft x == 7; }") == {7}


_C = "component pss_top { action A { rand bit[4] x; rand bit[4] y; constraint { %s } } }"


def test_a_soft_under_a_taken_if_holds_and_the_else_soft_is_free():
    # 4e: `if (c) { soft e; }` is `soft (c -> e)` (LRM 13.1.12)
    body = "y == %d; if (y > 7) { soft x == 1; } else { soft x == 2; }"
    assert _xs(_C % (body % 9)) == {1}
    assert _xs(_C % (body % 3)) == {2}


def test_a_soft_under_an_untaken_if_constrains_nothing():
    assert len(_xs(_C % "y == 3; if (y > 7) { soft x == 1; }")) > 1


def test_a_soft_under_an_implication_and_a_nested_if():
    assert _xs(_C % "y == 9; y > 7 -> { soft x == 4; }") == {4}
    assert _xs(_C % "y == 9; if (y > 1) { if (y > 5) { soft x == 8; } }") == {8}


def test_a_hard_constraint_beside_a_conditional_soft_still_holds():
    assert all(x > 4 for x in _xs(_C % "y == 3; if (y > 1) { soft x == 1; x > 4; }"))


def test_a_conditional_soft_ranks_by_its_place_in_the_block():
    # calibrated: each order gives the later soft
    assert _xs(_C % "y == 2; soft x == 5; if (y < 9) { soft x == 6; }") == {6}
    assert _xs(_C % "y == 2; if (y < 9) { soft x == 6; } soft x == 5;") == {5}


def test_a_soft_in_a_foreach_ranks_the_later_element_higher():
    # LRM 13.1.12: one soft per element, the later one wins
    assert _xs("component pss_top { action A { rand bit[4] x; rand bit[4] a[3]; "
               "constraint { foreach (a[i]) { a[i] == i + 4; soft x == a[i]; } } } }") == {6}


def test_a_dist_under_a_condition_is_refused_by_line():
    with pytest.raises(UnsupportedConstructError,
                       match=r"line \d+: 'dist' constraint in 'c1' is not supported yet"):
        solve_many("component pss_top { action A { rand bit[4] x; rand bit[4] y; "
                   "constraint c1 { if (y > 1) { dist x in [1, 2]; } } } }", seeds=[0])


def test_a_dist_ranks_below_a_soft():
    # CS.53: a soft that conflicts with a dist holds; the dist only biases
    assert _xs(_C % "dist x in [1 := 10, 2 := 10]; soft x == 5;") == {5}


def test_a_default_discards_a_conflicting_soft():
    # X.3: `default` is hard unless disabled, so the soft is dropped
    assert _xs(_C % "default x == 3; soft x == 9;") == {3}
