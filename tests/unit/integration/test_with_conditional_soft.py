"""A ``soft`` under ``if`` or ``foreach`` in a ``with`` block or an activity
constraint on bc (plan 4e, LRM 13.1.12): it is ``soft (!guard || e)``, ranked
by its place among the block's softs, and an untaken branch constrains nothing.
"""
import pytest

from .test_bc_with_soft import _vals

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_Y = "rand bit[4] y; constraint { y == %d; }"
_IF_ELSE = ("action T { activity { do A with { "
            "if (y > 7) { soft val == 1; } else { soft val == 2; } }; } }")


def test_the_taken_branchs_soft_holds_in_a_with():
    assert _vals(_Y % 9, _IF_ELSE) == {1}
    assert _vals(_Y % 3, _IF_ELSE) == {2}


def test_a_hard_constraint_under_the_same_if_still_holds():
    got = _vals(_Y % 3, "action T { activity { do A with { "
                        "if (y > 1) { soft val == 1; val > 4; } }; } }")
    assert got and all(v > 4 for v in got)


def test_an_implication_block_with_a_soft_in_a_with():
    assert _vals(_Y % 9, "action T { activity { do A with { "
                         "y > 7 -> { soft val == 6; } }; } }") == {6}


def test_a_conditional_soft_ranks_by_its_place_in_a_with():
    # calibrated: each order gives the later soft
    assert _vals(_Y % 9, "action T { activity { do A with { "
                         "soft val == 5; if (y > 7) { soft val == 6; } }; } }") == {6}
    assert _vals(_Y % 9, "action T { activity { do A with { "
                         "if (y > 7) { soft val == 6; } soft val == 5; }; } }") == {5}


def test_a_soft_in_a_foreach_in_a_with_ranks_the_later_element_higher():
    assert _vals("rand bit[4] a[3]; constraint { foreach (a[i]) { a[i] == i + 4; } }",
                 "action T { activity { do A with { "
                 "foreach (a[i]) { soft val == a[i]; } }; } }") == {6}


def test_a_conditional_soft_in_an_activity_constraint():
    assert _vals(_Y % 9, "action T { A a; activity { a; } "
                         "constraint { if (a.y > 7) { soft a.val == 11; } } }") == {11}
