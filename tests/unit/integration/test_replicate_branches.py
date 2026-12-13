"""`replicate` directly in `parallel`/`schedule` on bc (LRM 11.5.1 c): it
expands into one branch per copy, not a loop (4a: ACT-REP.6, ACT-X.13).

It was refused at lowering ("replicate directly inside parallel expands into
branches; that is P1"). The observation is overlap: each copy yields after it
starts, so all copies start before any ends only if they are branches.
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import _lower, trace

_SRC = """\
import std_pkg::*;
component pss_top {
    action P { rand bit[4] v;
        exec body { message(NONE, "s%%d", v); yield; message(NONE, "e%%d", v); } }
    action Q { exec body { message(NONE, "q"); } }
    action T { %s activity { %s } }
}
"""


@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_replicate_copies_run_as_overlapping_branches(kind):
    """LRM 11.6: `parallel { replicate (3) A; }` is three concurrent A."""
    out = trace(_SRC % ("", "%s { replicate (3) do P with { v == 1; }; }" % kind))
    assert out == ["s1", "s1", "s1", "e1", "e1", "e1"]


def test_index_variable_is_fixed_per_copy():
    out = trace(_SRC % ("", "parallel { replicate (i: 3) do P with { v == i; }; }"))
    assert out == ["s0", "s1", "s2", "e0", "e1", "e2"]


def test_a_block_body_is_one_sequential_branch_per_copy():
    """Each copy of `{ P; Q; }` runs P then Q; the copies overlap (both P
    start before either ends, and each Q follows its own P)."""
    out = trace(_SRC % ("", "parallel { replicate (i: 2) { do P with { v == i; }; do Q; } }"))
    assert out == ["s0", "s1", "e0", "e1", "q", "q"]


def test_replicate_beside_other_branches():
    out = trace(_SRC % ("", "parallel { do Q; replicate (2) do P with { v == 5; }; }"))
    assert out == ["q", "s5", "s5", "e5", "e5"]


@pytest.mark.parametrize("kind", ["parallel", "schedule"])
def test_an_unbounded_count_is_refused_with_a_location(kind):
    # a bounded count is BOUNDED (P5.1, test_replicate_gaps.py::test_l3_*)
    src = _SRC % ("rand int n;", "%s { replicate (n) do Q; }" % kind)
    with pytest.raises(UnsupportedConstructError,
                       match="bounded count because its copies are the "
                       "branches of the enclosing %s" % kind) as ei:
        _lower(src)
    assert ei.value.loc is not None and ei.value.loc.line == 6
