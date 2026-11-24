"""Sample points (M8a4, design §4 item 5): attributes an exec block writes
while the test runs that a later decision reads, classified value-only or
structural; a global plan with any of them is diagnosed.

ir-core ``xf/pss_lower/sample_points.py`` finds them over the ICL tables.
"""
import pytest

from zuspec.ir.core.xf.pss_lower.icl import IclTable
from zuspec.ir.core.xf.pss_lower.sample_points import (
    STRUCTURAL, VALUE_ONLY, SamplePoints)

from .test_pool_binding import _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _sp(src):
    ctx, t = _table(src)
    return SamplePoints(IclTable(t))


def _rows(sp):
    return sorted((p.action.rsplit("::", 1)[-1], p.reader, p.attr, p.kind)
                  for p in sp.points)


_ACT = """
component pss_top {
    action A { bit[8] x; rand bit[4] r; exec body { x = 5; } }
    action B { rand bit[8] y; }
    action T {
        activity {
            a: do A;
            if (a.x > 3) { do B; }
            b: do B with { y == a.x; };
            do B with { y == a.r; };
            select { (a.x > 2): do A; do B; }
            repeat (a.x) { do A; }
            match (a.x) { [0]: do A; default: do B; }
        }
    }
}
"""


def test_activity_reads_are_classified():
    assert _rows(_sp(_ACT)) == [
        ("T", "constraint", "a.x", VALUE_ONLY),
        ("T", "if", "a.x", STRUCTURAL),
        ("T", "match", "a.x", STRUCTURAL),
        ("T", "repeat", "a.x", STRUCTURAL),
        ("T", "select", "a.x", STRUCTURAL),
    ]


def test_a_solved_attribute_is_not_a_sample_point():
    # a.r is rand and no exec writes it: the plan knows it
    assert not [p for p in _sp(_ACT).points if p.attr == "a.r"]


def test_a_read_before_the_traversal_is_not_a_sample_point():
    sp = _sp("""
component pss_top {
    action A { bit[8] x; exec body { x = 5; } }
    action B { rand bit[8] y; }
    action T {
        A a;
        activity { b: do B with { y == a.x; }; a; }
    }
}
""")
    assert sp.points == []


def test_parallel_branches_do_not_sample_each_other():
    sp = _sp("""
component pss_top {
    action A { bit[8] x; exec body { x = 5; } }
    action B { rand bit[8] y; }
    action T {
        activity {
            parallel { a: do A; do B with { y == a.x; }; }
            do B with { y == a.x; };
        }
    }
}
""")
    assert _rows(sp) == [("T", "constraint", "a.x", VALUE_ONLY)]


def test_a_do_while_condition_on_the_body_is_structural():
    sp = _sp("""
component pss_top {
    action A { bit[8] x; exec post_solve { x = 1; } }
    action T { A a; activity { repeat { a; } while (a.x == 0); } }
}
""")
    assert _rows(sp) == [("T", "while", "a.x", STRUCTURAL)]
    assert sp.points[0].exec_kind == "post_solve"


def test_a_constraint_on_a_reference_decides_a_binding():
    sp = _sp("""
buffer d_b { rand bit[8] v; }
component pss_top {
    pool d_b p; bind p {*};
    action P { output d_b o; }
    action A { bit[8] x; exec body { x = 5; } }
    action C { input d_b i; }
    action T { activity { a: do A; do C with { i.v == a.x; }; } }
}
""")
    assert _rows(sp) == [("T", "constraint", "a.x", STRUCTURAL)]


_FLOW = """
buffer d_b { rand bit[8] v; bit[8] s; }
component pss_top {
    pool d_b p; bind p {*};
    action P { output d_b o; exec body { o.s = 3; } }
    %s
    action C { input d_b i; rand bit[8] y; constraint y > i.s; constraint y != i.v; }
}
"""


def test_a_flow_object_attribute_with_one_producer_is_value_only():
    sp = _sp(_FLOW % "")
    assert _rows(sp) == [("C", "input", "i.s", VALUE_ONLY)]
    assert sp.points[0].writer.endswith("::P")


def test_a_flow_object_attribute_with_two_producers_is_structural():
    sp = _sp(_FLOW % "action Q { output d_b o; }")
    assert _rows(sp) == [("C", "input", "i.s", STRUCTURAL)]


def test_a_global_plan_is_diagnosed_with_a_location():
    sp = _sp(_FLOW % "")
    msgs = sp.global_plan_problems()
    assert len(msgs) == 1
    assert ".pss:" in msgs[0] and "global plan" in msgs[0] and "'i.s'" in msgs[0]
    assert [p.attr for p in sp.structural()] == []
    assert [p.attr for p in sp.value_only()] == ["i.s"]


def test_no_sample_points_no_global_plan_problems():
    sp = _sp("""
component pss_top {
    action A { rand bit[8] x; }
    action B { rand bit[8] y; }
    action T { activity { a: do A; if (a.x > 3) { do B with { y == a.x; }; } } }
}
""")
    assert sp.points == [] and sp.global_plan_problems() == []
