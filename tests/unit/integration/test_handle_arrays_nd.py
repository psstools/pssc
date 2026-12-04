"""Multi-dimensional handle arrays on bc (4b1: ACT-HARR.4, PSS 3.1).

`A a[3][2]` declares six action nodes, `a[0][0]` .. `a[2][1]` in row-major
order. `a[i][j]` traverses one element, `a[i]` each element of a row, `a`
all six. Before 4b1 a traversal with two subscripts was refused at
translation, and `a[1]` ran nothing (the element type was not found).
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import _lower, trace

_SRC = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[4] v; exec body { message(NONE, "A%%d", v); } }
    action T {
        A a[3][2];
        %s
        activity { %s }
    }
}
"""


def _run(body, decl=""):
    return trace(_SRC % (decl, body))


@pytest.mark.parametrize("body,want", [
    ("a[1][0] with {v == 5;};", ["A5"]),
    ("a[2][1] with {v == 9;}; a[0][0] with {v == 1;};", ["A9", "A1"]),
    ("parallel { a[0][0] with {v == 1;}; a[2][1] with {v == 2;}; }", ["A1", "A2"]),
    ("repeat (i : 3) { a[i][1] with {v == i + 1;}; }", ["A1", "A2", "A3"]),
    ("foreach (a[i]) { a[i][0] with {v == i + 4;}; }", ["A4", "A5", "A6"]),
])
def test_element_traversal_runs_its_node(body, want):
    assert _run(body) == want


def test_element_is_its_own_node_for_action_constraints():
    # `a[1][0].v` in T's constraint is the node `a[1][0]` traverses.
    decl = "constraint { a[1][0].v == 4; a[1][1].v == 6; a[2][0].v == 3; }"
    assert _run("a[1][0]; a[1][1]; a[2][0];", decl) == ["A4", "A6", "A3"]


def test_sub_array_traverses_its_row():
    decl = "constraint { a[1][0].v == 4; a[1][1].v == 6; }"
    assert _run("a[1];", decl) == ["A4", "A6"]


def test_whole_array_traverses_every_element_row_major():
    decl = "constraint { a[2][1].v == 11; a[0][1].v == 2; }"
    out = _run("a;", decl)
    assert len(out) == 6 and out[1] == "A2" and out[5] == "A11"


def test_computed_index_picks_the_element():
    decl = "rand bit[2] k; constraint { k == 2; a[2][0].v == 3; }"
    assert _run("a[k][0];", decl) == ["A3"]


@pytest.mark.parametrize("body,msg", [
    ("a[3][0];", "subscript 3 of 'a' is out of range (size 3)"),
    ("a[1][0][0];", "'a' has 2 dimension(s); 3 subscripts were given"),
])
def test_bad_subscripts_are_located_errors(body, msg):
    with pytest.raises(AssertionError, match=r"\.pss:7:\d+: " + msg.replace("(", r"\(")
                       .replace(")", r"\)").replace("[", r"\[")):
        _run(body)


def test_sub_array_with_computed_index_is_refused():
    with pytest.raises(AssertionError, match="sub-array of 'a' with a computed index"):
        _run("a[k];", "rand bit[2] k;")


def test_loop_past_the_end_is_refused():
    with pytest.raises(UnsupportedConstructError, match="past the end of the handle array 'a'"):
        _lower(_SRC % ("", "repeat (i : 4) { a[i][1]; }"))
