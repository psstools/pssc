"""``dist`` constraints on bc (plan F3.3): in a type's constraint block, a
``with`` block and an activity constraint.

The value histogram over many seeds follows the weights as written: ``:=``
puts the weight on each value of a range, ``:/`` divides it across the range,
an item with no weight is ``:= 1``. Each bound is loose but calibrated: it
fails with uniform weights, and with ``:=`` and ``:/`` swapped.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[4] val; %s exec body { message(NONE, "%%u", val); } }
    %s
}
"""


def _vals(a_con, seeds=range(80), t="action T { activity { do A; } }"):
    model = _lower(_SRC % (a_con, t))
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.extend(int(v) for ln in lines for v in ln.split())
    return out


def test_values_stay_in_the_dist_items():
    got = _vals("constraint { dist val in [1, 3..4 := 2, 9]; }", seeds=range(30))
    assert got and set(got) <= {1, 3, 4, 9} and len(set(got)) > 1


def test_a_heavy_value_dominates():
    # 7 := 20 against 0..3 := 1 (4 in all): 7 is ~83%; uniform over the
    # five values gives 20%.
    got = _vals("constraint { dist val in [0..3 := 1, 7 := 20]; }")
    assert sum(1 for v in got if v == 7) >= 0.6 * len(got)


def test_divided_weight_is_shared_across_the_range():
    # 0..9 :/ 10 shares 10; 15 := 10: 15 is ~50%. Read as := the range
    # weighs 100 and 15 is ~9%; uniform over 11 values, ~9%.
    got = _vals("constraint { dist val in [0..9 :/ 10, 15 := 10]; }")
    assert set(got) <= set(range(10)) | {15}
    assert 0.3 * len(got) <= sum(1 for v in got if v == 15) <= 0.7 * len(got)


def test_each_value_weight_repeats_across_the_range():
    # 0..9 := 1 weighs 10; 15 := 1: 15 is ~9%. Read as :/ the range weighs
    # 1 and 15 is ~50%.
    got = _vals("constraint { dist val in [0..9 := 1, 15 := 1]; }")
    assert sum(1 for v in got if v == 15) <= 0.25 * len(got)


def test_a_hard_constraint_still_holds():
    got = _vals("constraint { dist val in [0..3 := 1, 7 := 20]; val < 5; }",
                seeds=range(30))
    assert got and set(got) <= {0, 1, 2, 3}


def test_a_dist_in_a_with_block_weights_the_values():
    got = _vals("", t="action T { activity { do A with { dist val in [0..3 := 1, 7 := 20]; }; } }")
    assert set(got) <= {0, 1, 2, 3, 7}
    assert sum(1 for v in got if v == 7) >= 0.6 * len(got)


def test_a_dist_in_a_with_block_keeps_the_divided_weight():
    got = _vals("", t="action T { activity { do A with { dist val in [0..9 :/ 10, 15 := 10]; }; } }")
    assert set(got) <= set(range(10)) | {15}
    assert 0.3 * len(got) <= sum(1 for v in got if v == 15) <= 0.7 * len(got)


def test_a_dist_in_an_activity_constraint_weights_the_values():
    got = _vals("", t="action T { A a; activity { a; "
                      "constraint { dist a.val in [0..9 := 1, 15 := 1]; } } }")
    assert set(got) <= set(range(10)) | {15}
    assert sum(1 for v in got if v == 15) <= 0.25 * len(got)


def test_a_type_constraint_bounds_a_with_dist():
    got = _vals("constraint val < 5;",
                t="action T { activity { do A with { dist val in [0..3 := 1, 7 := 20]; }; } }",
                seeds=range(30))
    assert got and set(got) <= {0, 1, 2, 3} and len(set(got)) > 1
