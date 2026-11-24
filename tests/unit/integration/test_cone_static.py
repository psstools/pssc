"""Static constraint cones (M8a5, design §4 item 7, §5.3): per traversal, the
occurrences joined to it by explicit binds, single-candidate ICL, parent
constraints and sibling inline constraints. No cone is cut (D18).

ir-core ``xf/pss_lower/cones.py`` computes them over the ICL tables.
"""
import pytest

from zuspec.ir.core.xf.pss_lower.cones import (
    BIND, CONSTRAINT, ICL, INFERRED, INLINE, ConeTable)
from zuspec.ir.core.xf.pss_lower.icl import IclTable

from .test_pool_binding import _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _ct(src):
    ctx, t = _table(src)
    return ConeTable(IclTable(t))


def _cones(ct, action):
    return sorted(sorted(s.name for s in c) for c in ct.cones()
                  if c[0].action.endswith("::" + action))


def _kinds(ct, action):
    return sorted((e.kind, *sorted((e.a.name, e.b.name))) for e in ct.edges
                  if e.a.action.endswith("::" + action))


_VALS = """
component pss_top {
    action A { rand bit[8] x; }
    action B { rand bit[8] y; }
    action T {
        A a; A b; B c; B d;
        constraint a.x < b.x;
        activity {
            a; b;
            c with { y == a.x; };
            d;
            e: do B;
            constraint e.y > 2;
        }
    }
}
"""


def test_constraints_and_inline_join_handles():
    ct = _ct(_VALS)
    assert _cones(ct, "T") == [["a", "b", "c"], ["d"], ["e"]]
    assert _kinds(ct, "T") == [(CONSTRAINT, "a", "b"), (INLINE, "a", "c")]


def test_sizes_are_cone_occurrences():
    sz = {str(s): n for s, n in _ct(_VALS).sizes().items()
          if s.action.endswith("::T")}
    assert sz == {"T.a": 3, "T.b": 3, "T.c": 3, "T.d": 1, "T.e": 1}


_FLOW = """
component pss_top {
    buffer D { rand bit[8] v; }
    buffer E { rand bit[8] w; }
    pool D dp; pool E ep;
    bind dp *; bind ep *;
    action P { output D o; }
    action C { input D i; rand bit[8] y; }
    action Q { output E o; }
    action R { output E o; }
    action S { input E i; }
    action T {
        P p; C c; C c2; S s;
        activity { p; c; c2; bind p.o c.i; s; }
    }
}
"""


def test_bind_and_single_candidate_icl():
    ct = _ct(_FLOW)
    k = _kinds(ct, "T")
    assert (BIND, "c", "p") in k
    # c.i is bound explicitly; c2.i has one producer type (P): the traversal p
    assert (ICL, "c2", "p") in k
    assert (ICL, "c", "p") not in k
    # s.i has two producer types (Q, R): no static edge
    assert not [e for e in ct.edges if "s" in (e.a.name, e.b.name)]
    assert _cones(ct, "T") == [["c", "c2", "p"], ["s"]]


def test_untraversed_single_candidate_is_an_inferred_occurrence():
    ct = _ct("""
component pss_top {
    buffer D { rand bit[8] v; }
    pool D dp; bind dp *;
    action P { output D o; }
    action C { input D i; }
    action T { activity { c: do C; } }
}
""")
    c = [s for s in ct.sites if s.action.endswith("::T") and s.name == "c"][0]
    assert sorted(s.name for s in ct.cone(c)) == [INFERRED, "c"]
    assert [e.kind for e in ct.edges_of(c)] == [ICL]


def test_no_activity_no_sites():
    ct = _ct("component pss_top { action A { rand bit[4] x; } }")
    assert ct.sites == [] and ct.sizes() == {}
