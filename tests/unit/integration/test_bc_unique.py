"""``unique`` constraints on bc (plan F3.6): fields of the type, struct
fields by path, in a ``with`` block and across actions in an activity
constraint.

Each case uses three ``bit[2]`` operands, so a dropped ``unique`` repeats a
value within a few seeds (calibrated: it does, for every case).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    struct S { rand bit[2] x; rand bit[2] y; rand bit[2] z; }
    action A { rand bit[2] val; exec body { message(NONE, "%%u", val); } }
    action B {
        rand bit[2] a; rand bit[2] b; rand bit[2] c; rand S s;
        %s
        exec body { message(NONE, "%%u %%u %%u %%u %%u %%u", a, b, c, s.x, s.y, s.z); }
    }
    action T { %s }
}
"""


def _runs(b_con, t, seeds=range(12)):
    """Per seed, the values printed in one run, in order."""
    model = _lower(_SRC % (b_con, t))
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append([int(v) for ln in lines for v in ln.split()])
    return out


def _distinct(runs, pick):
    for vals in runs:
        got = [vals[i] for i in pick]
        assert len(set(got)) == len(got), (pick, vals)


def test_fields_of_the_type():
    _distinct(_runs("constraint { unique {a, b, c}; }", "activity { do B; }"), (0, 1, 2))


def test_struct_fields_by_path():
    _distinct(_runs("constraint { unique {s.x, s.y, s.z}; }", "activity { do B; }"),
              (3, 4, 5))


def test_a_field_and_a_struct_field():
    _distinct(_runs("constraint { unique {a, s.x, s.y}; }", "activity { do B; }"),
              (0, 3, 4))


def test_in_a_with_block():
    _distinct(_runs("", "activity { do B with { unique {a, s.y, c}; }; }"), (0, 4, 2))


def test_across_actions_in_an_activity_constraint():
    t = ("A a1; A a2; A a3; activity { a1; a2; a3; } "
         "constraint { unique {a1.val, a2.val, a3.val}; }")
    _distinct(_runs("", t), (0, 1, 2))
