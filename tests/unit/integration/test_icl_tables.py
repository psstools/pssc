"""ICL tables (M8a2, design §4 item 3, LRM Annex E): for each pool, the
actions that output into it and input from it, explicit candidates (traversed
in an activity) before anonymous ones.

ir-core ``xf/pss_lower/icl.py`` builds them over the pool-binding table, so a
reference counts only for the pool it binds to.
"""
import pytest

from zuspec.ir.core.xf.pss_lower.icl import IclTable

from .test_pool_binding import _table

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _icl(src, root_action=None):
    ctx, t = _table(src)
    return t, IclTable(t, root_action)


def _pool(t, icl, name, inst_path=""):
    return next(p for p in icl.pools()
                if p.name == name and t.insts[p.inst][1] == inst_path)


def _rows(t, entries):
    return [(t.insts[e.inst][1], e.action, e.field, e.explicit) for e in entries]


_TWO = """
buffer d_b { rand bit[4] v; }
component sub_c {
    action P { output d_b o; }
    action Q { output d_b o; }
    action C { input d_b i; }
}
component pss_top {
    sub_c s0, s1;
    pool d_b p0;
    pool d_b p1;
    bind p0 {s0.*};
    bind p1 {s1.*};
    action T { activity { do sub_c::C; do sub_c::Q; } }
}
"""


def test_producers_and_consumers_per_pool_explicit_first():
    t, icl = _icl(_TWO)
    p0 = _pool(t, icl, "p0")
    assert _rows(t, icl.producers(p0)) == [
        ("s0", "sub_c::Q", "o", True), ("s0", "sub_c::P", "o", False)]
    assert _rows(t, icl.consumers(p0)) == [("s0", "sub_c::C", "i", True)]


def test_a_reference_counts_only_for_the_pool_it_binds_to():
    t, icl = _icl(_TWO)
    p1 = _pool(t, icl, "p1")
    assert {r[0] for r in _rows(t, icl.producers(p1))} == {"s1"}
    assert {r[0] for r in _rows(t, icl.consumers(p1))} == {"s1"}


def test_an_unbound_reference_is_listed_apart():
    t, icl = _icl("""
buffer d_b { rand bit[4] v; }
component pss_top {
    action P { output d_b o; }
    action T { activity { do P; } }
}
""")
    assert icl.pools() == []
    assert [(e.action, e.field) for e in icl.unbound] == [("pss_top::P", "o")]


def test_inherited_references_and_abstract_types():
    """A derived action's inherited output is a candidate; the abstract base
    is not."""
    t, icl = _icl("""
buffer d_b { rand bit[4] v; }
component pss_top {
    pool d_b p;
    bind p *;
    abstract action B0 { output d_b o; }
    action A : B0 { }
    action C { input d_b i; }
    action T { activity { do A; do C; } }
}
""")
    p = _pool(t, icl, "p")
    assert _rows(t, icl.producers(p)) == [("", "pss_top::A", "o", True)]


def test_handle_traversal_in_nested_activity_is_explicit():
    t, icl = _icl("""
buffer d_b { rand bit[4] v; }
component pss_top {
    pool d_b p;
    bind p *;
    action P { output d_b o; }
    action Q { output d_b o; }
    action C { input d_b i; }
    action T { P pa; C c;
        activity { select { { pa; } { do Q; } } c; } }
}
""")
    p = _pool(t, icl, "p")
    assert [r[1:] for r in _rows(t, icl.producers(p))] == [
        ("pss_top::P", "o", True), ("pss_top::Q", "o", True)]


def test_root_action_limits_explicit_to_what_it_reaches():
    src = """
buffer d_b { rand bit[4] v; }
component pss_top {
    pool d_b p;
    bind p *;
    action P { output d_b o; }
    action Q { output d_b o; }
    action C { input d_b i; }
    action Mid { activity { do P; } }
    action T1 { activity { do Mid; do C; } }
    action T2 { activity { do Q; } }
}
"""
    t, icl = _icl(src, "pss_top::T1")
    p = _pool(t, icl, "p")
    assert _rows(t, icl.producers(p)) == [
        ("", "pss_top::P", "o", True), ("", "pss_top::Q", "o", False)]
    t, icl = _icl(src)
    assert all(e.explicit for e in icl.producers(_pool(t, icl, "p")))


def test_actions_of_a_base_component_and_explicit_binds():
    """Actions a component inherits run in it; an explicit bind moves one
    reference to another pool."""
    t, icl = _icl("""
stream s_s { rand bit[4] v; }
component base_c { action P { output s_s o; } action C { input s_s i; } }
component der_c : base_c { }
component pss_top {
    der_c d;
    pool s_s sp;
    pool s_s other;
    bind sp *;
    bind other {d.C.i};
    action T { activity { do base_c::P; } }
}
""")
    sp = _pool(t, icl, "sp")
    assert _rows(t, icl.producers(sp)) == [("d", "base_c::P", "o", True)]
    assert icl.consumers(sp) == []
    assert _rows(t, icl.consumers(_pool(t, icl, "other"))) == [
        ("d", "base_c::C", "i", False)]
