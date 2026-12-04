"""Structured constraints in `with` blocks and activity constraints on bc
(4d: ACT-TRAV.5, CS.9, CS.10, CS.21).

LRM 13.1.7: an `if` constraint's body holds when its test does, its `else`
when it does not; the untaken branch constrains nothing. In a `with` block
(13.1.4) or an activity `constraint` the names resolve in the traversed
action. ast2ir carries each kept constraint as `guard -> e`.
"""
import pytest

from .test_activity_bc_runs import _ACTIONS, trace

_D = ('action D { rand bit[4] x; rand bit[4] y; '
      'exec body { message(NONE, "x%d y%d", x, y); } } ')

SEEDS = range(20)


def _vals(src, seeds=SEEDS):
    """Per seed, the (x, y) of each D in the order they ran."""
    out = []
    for s in seeds:
        lines = trace(_ACTIONS % (_D + src), seed=s)
        out.append([tuple(int(w[1:]) for w in ln.split()) for ln in lines])
    return out


def _with(body):
    return [v[0] for v in _vals("action T { D d; activity { d with { %s }; } }"
                                % body)]


def test_if_in_a_with_holds_and_the_untaken_branch_is_free():
    got = _with("if (x > 7) { y == 3; }")
    assert all(y == 3 for x, y in got if x > 7)
    assert any(x > 7 for x, _ in got)
    assert len({y for x, y in got if x <= 7}) > 1


def test_if_else_in_a_with():
    got = _with("if (x < 4) { y == 1; } else { y == 2; }")
    assert all(y == (1 if x < 4 else 2) for x, y in got)
    assert {x < 4 for x, _ in got} == {True, False}


def test_else_if_chain_in_a_with():
    got = _with("if (x < 4) { y == 1; } else if (x < 8) { y == 2; } "
                "else { y == 3; }")
    assert all(y == (1 if x < 4 else 2 if x < 8 else 3) for x, y in got)


def test_nested_if_and_implication_in_a_with():
    got = _with("if (x > 3) { if (x < 8) { y == 5; } x == 6 -> y > 4; }")
    assert all(y == 5 for x, y in got if 3 < x < 8)


def test_if_in_an_activity_constraint():
    got = _vals("action T { D d, e; activity { d; e; constraint { "
                "if (d.x > 7) { e.y == d.x; } else { e.y == 0; } } } }")
    assert all(ey == (dx if dx > 7 else 0) for (dx, _), (_, ey) in got)
    assert {dx > 7 for (dx, _), _ in got} == {True, False}


def test_dist_under_if_is_refused():
    # a `soft` under `if` solves since 4e (test_with_conditional_soft.py)
    with pytest.raises(AssertionError,
                       match="'dist' under 'if' inside an inline 'with'"):
        _with("if (x > 1) { dist y in [0..3]; }")


_E = ('action E { rand bit[4] a[3]; exec body { '
      'message(NONE, "a%d a%d a%d", a[0], a[1], a[2]); } } ')


def _arr(act):
    out = []
    for s in SEEDS:
        lines = trace(_ACTIONS % (_E + act), seed=s)
        out.append([[int(w[1:]) for w in ln.split()] for ln in lines])
    return out


def test_foreach_in_a_with():
    got = _arr("action T { E e; activity { e with { foreach (a[i]) { a[i] == i + 2; } }; } }")
    assert all(r == [[2, 3, 4]] for r in got)


def test_foreach_with_an_element_name_and_an_if():
    got = _arr("action T { E e; activity { e with { "
               "foreach (v : a[i]) { if (i > 0) { v > a[i - 1]; } } }; } }")
    assert all(a[0] < a[1] < a[2] for [a] in got)
    assert len({tuple(a) for [a] in got}) > 1


def test_foreach_under_if_in_a_with():
    got = _arr("action T { E e; activity { e with { "
               "if (a[0] < 8) { foreach (a[i]) { a[i] < 8; } } }; } }")
    assert all(max(a) < 8 for [a] in got if a[0] < 8)
    assert any(a[0] >= 8 for [a] in got)


def test_foreach_in_an_activity_constraint():
    got = _arr("action T { E e, f; activity { e; f; constraint { "
               "foreach (e.a[i]) { f.a[i] == e.a[i]; } } } }")
    assert all(a == b for a, b in got)
