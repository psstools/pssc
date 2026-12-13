"""``replicate`` directly in a ``select`` is one branch per copy (LRM 12.5.1
d, 11.4.4; plan step 1f; ACT-REP.7, ACT-X.14).

Calibrated: before 1f, ``select { replicate (i : 3) do A with { x == i; };
do B; }`` was two branches, one of which ran all three copies (``A 0 A 1
A 2``) -- a wrong scenario and no diagnostic.
"""
import collections

import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.ir.core.xf.pss_lower.lower import UnsupportedConstructError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
  action A { rand bit[4] x; exec body { message(NONE, "A %d", x); } }
  action B { exec body { message(NONE, "B"); } }
  action T {
    rand bit[4] n;
    rand int m;
    activity {
      select {
        BRANCH
        do B;
      }
    }
  }
}
"""


def _outcomes(branch, seeds=60):
    m = _lower(_SRC.replace("BRANCH", branch), "pss_top::T")
    got = collections.Counter()
    for seed in range(seeds):
        lines = []
        run_model(m, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        got[" ".join(x.strip() for x in lines if x.strip())] += 1
    return got


def test_each_copy_is_a_branch_chosen_alone():
    got = _outcomes("replicate (i : 3) do A with { x == i; };")
    assert set(got) == {"A 0", "A 1", "A 2", "B"}, got


def test_each_copy_has_the_replicates_weight():
    # [9] on each of 2 copies against B's 1: B is about 1 in 19
    got = _outcomes("[9]: replicate (i : 2) do A with { x == i + 5; };", seeds=120)
    assert set(got) <= {"A 5", "A 6", "B"} and got["A 5"] and got["A 6"], got
    assert got["B"] < 30, got


def test_a_nested_replicate_expands_too():
    got = _outcomes("replicate (2) replicate (i : 2) do A with { x == i; };")
    assert set(got) == {"A 0", "A 1", "B"}, got


def test_a_label_array_copy_is_a_branch_named_by_its_label():
    """4a (ACT-REP.4): copy i is the sub-activity `R[i]`."""
    got = _outcomes("replicate (i : 2) R[]: { a: do A with { x == i + 7; }; }")
    assert set(got) == {"A 7", "A 8", "B"}, got


@pytest.mark.parametrize("branch, msg", [
    # n is `bit[4]` (capacity 15, P5.4 expands it); `m` has no bound
    ("replicate (i : m) do A;", "needs a bounded count"),
])
def test_a_replicate_that_cannot_expand_is_refused_with_its_location(branch, msg):
    with pytest.raises(UnsupportedConstructError) as e:
        _lower(_SRC.replace("BRANCH", branch), "pss_top::T")
    assert msg in str(e.value)
    assert e.value.loc is not None
