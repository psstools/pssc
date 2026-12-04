"""Labels on `replicate` on bc (4a: ACT-REP.5, ACT-REP.4).

`L: replicate ...` names a sub-activity holding the copies (LRM 12.5.1,
12.8); it was refused at translation. `R[i].h` reaches a handle of copy i
from outside the replicate (12.5.1 e, Example 89): handles declared in the
body could not be traversed (the path to their declaration stepped through
the replicate's body), and an `R[]` replicate in parallel/schedule was refused.
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import _lower, trace

_SRC = """\
import std_pkg::*;
component pss_top {
    action P { rand bit[4] v; exec body { message(NONE, "v%%d", v); } }
    action C { activity { %s } }
    action T { activity { %s } }
}
"""


def _vals(c, t, seeds=range(20)):
    return [trace(_SRC % (c, t), seed=s) for s in seeds]


def test_a_statement_label_on_a_replicate_names_its_copies():
    for out in _vals("", "L: replicate (2) R[]: { p: do P; } "
                         "constraint L.R[1].p.v == 7;"):
        assert len(out) == 2 and out[1] == "v7", out


def test_a_statement_label_without_an_iteration_label_runs():
    assert trace(_SRC % ("", "L: replicate (2) { do P with { v == 3; }; }")) \
        == ["v3", "v3"]


@pytest.mark.parametrize("body", ["{ P p; p; }", "{ p: do P; }"])
@pytest.mark.parametrize("kind", ["", "parallel", "schedule"])
def test_with_on_a_label_array_element_from_the_parent(kind, body):
    """Example 89, with a constant count: `do C with { R[0].p.v == 3; }`."""
    rep = "replicate (2) R[]: %s" % body
    c = "%s { %s }" % (kind, rep) if kind else rep
    for out in _vals(c, "do C with { R[0].p.v == 3; };"):
        assert len(out) == 2 and "v3" in out, out
    if not kind:
        assert all(o[0] == "v3" for o in _vals(c, "do C with { R[0].p.v == 3; };"))


def test_labeled_copies_in_parallel_still_overlap_and_take_their_label():
    for out in _vals("schedule { L: replicate (2) R[]: { p: do P; } }",
                     "do C with { L.R[1].p.v == 2; R[0].p.v == 5; };"
                     .replace(" R[0]", " L.R[0]")):
        assert sorted(out) == ["v2", "v5"], out


def test_a_handle_declared_in_a_repeat_body_is_traversed():
    assert len(trace(_SRC % ("", "repeat (2) { P p; p; }"))) == 2


def test_a_statement_label_alone_in_parallel_is_refused_located():
    with pytest.raises(UnsupportedConstructError,
                       match=r"label on a replicate \(L:\) directly inside parallel"):
        _lower(_SRC % ("", "parallel { L: replicate (2) do P; }"))
