"""Paths into named sub-activities from an action's own constraints, through
an inherited activity, and as `super.L` (11.8.3, 17.1; ACT-INH.5); and
initializers to nested struct paths at run time (ACT-INIT.3).

Calibrated: before 4o3 `constraint L.a.x == 13;` in the action that holds
`L` (and in one that inherits it) failed with an unlocated "unsupported
constraint expression ExprAttribute": the action's own solve took it, as it
leaves out only paths through handle fields. `super.L.a.x` failed the same
way, in a constraint and in a `with`. The nested initializers ran already;
their test pins them at run time (they were checked only in the IR).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_HEAD = """\
import std_pkg::*;
component pss_top {
  action A { rand bit[8] x; exec body { message(NONE, "%d", x); } }
  action Base { activity { L: sequence { A a; a; }; } }
"""

_CASES = {
    "E": "action E { constraint L.a.x == 13; activity { L: sequence { A a; a; }; } }",
    "D1": "action D1 : Base { constraint L.a.x == 11; }",
    "D2": "action D2 : Base { constraint super.L.a.x == 12; }",
    "D3": "action D3 : Base { constraint super.L.a.x == 14; activity { super; do A; } }",
    "D4": "action D4 : Base { activity { super; do A with { x == super.L.a.x + 1; }; } }",
}


def _runs(root, body, seeds=8):
    model = _lower(_HEAD + body + "\n}\n", "pss_top::" + root)
    for seed in range(seeds):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        yield [int(v) for v in lines]


@pytest.mark.parametrize("root,want", [("E", 13), ("D1", 11), ("D2", 12)])
def test_an_actions_constraint_reaches_its_label_path(root, want):
    assert all(xs == [want] for xs in _runs(root, _CASES[root]))


def test_super_label_path_with_super_and_its_own_traversal():
    free = set()
    for xs in _runs("D3", _CASES["D3"]):
        assert xs[0] == 14
        free.add(xs[1])
    assert len(free) > 3


def test_super_label_path_in_a_with():
    for xs in _runs("D4", _CASES["D4"]):
        assert xs[1] == (xs[0] + 1) % 256


def test_super_label_path_in_a_shadowing_activity_is_an_error():
    src = _HEAD + ("action F : Base { constraint super.L.a.x == 12;"
                   " activity { do A; } }\n}\n")
    with pytest.raises(AssertionError, match=r"line 5: `super.L` in 'F'.*add `super;`"):
        _lower(src, "pss_top::F")


_NESTED = """\
import std_pkg::*;
component pss_top {
  struct I { bit[8] h; }
  struct S { bit[8] g; I i; }
  action A {
    rand bit[8] x; S s; bit[8] seen;
    constraint x == s.g + s.i.h;
    exec pre_solve { seen = s.i.h; }
    exec body { message(NONE, "%d %d %d %d", x, s.g, s.i.h, seen); }
  }
  action G { A a {.s.g = 1}; activity { do A {.s.g = 3, .s.i.h = 4}; a {.s.i.h = 7}; } }
}
"""


def test_nested_path_initializers_reach_pre_solve_constraints_and_body():
    model = _lower(_NESTED, "pss_top::G")
    for seed in range(4):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        assert lines == ["7 3 4 4", "8 1 7 7"]
