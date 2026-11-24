"""``super.v`` in a derived action on bc (LRM 17.1, after Example 284): a
derived action re-declaring ``v`` shadows the base's ``v``, which keeps its
own slot (``layout.shadowed``); the base's constraints and exec blocks still
mean the base's ``v``, and ``super.v`` in the derived type reaches it.

Each case fixes values the solver would otherwise vary, so a slot merged by
name (the base constraint applied to the derived ``v``) shows within a few
seeds.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action A {
        rand bit[4] v;
        constraint v < 4;
        exec body { message(NONE, "A %%u", v); }
    }
    %s
    action T { activity { do %s; } }
}
"""


def _lines(decls, root, seeds=range(8)):
    model = _lower(_SRC % (decls, root))
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(),
                  out=lines.append)
        out.append([ln.split() for ln in lines if ln.strip()])
    return out


def test_super_field_in_constraint_and_exec():
    runs = _lines("""
    action B : A {
        rand bit[4] v;
        constraint v == super.v + 8;
        exec body { message(NONE, "B %u %u", v, super.v); }
    }""", "B")
    for (line,) in runs:
        assert line[0] == "B"
        v, base = int(line[1]), int(line[2])
        assert base < 4 and v == base + 8
    assert len({tuple(r[0]) for r in runs}) > 1


def test_inherited_body_reads_the_base_slot():
    # B has no exec body: A's runs on a B, and its `v` is A's, not B's.
    runs = _lines("""
    action B : A {
        rand bit[4] v;
        constraint v == 15;
    }""", "B")
    for (line,) in runs:
        assert line[0] == "A" and int(line[1]) < 4


def test_super_field_not_shadowed_is_the_field():
    runs = _lines("""
    action B : A {
        constraint super.v == 2;
        exec body { message(NONE, "B %u %u", v, super.v); }
    }""", "B")
    for (line,) in runs:
        assert line == ["B", "2", "2"]


def test_super_field_reaches_the_nearest_base():
    runs = _lines("""
    action B : A {
        rand bit[4] v;
        constraint v == super.v + 4;
    }
    action C : B {
        rand bit[4] v;
        constraint v == super.v + 4;
        exec body { message(NONE, "C %u %u", v, super.v); }
    }""", "C")
    for (line,) in runs:
        v, mid = int(line[1]), int(line[2])
        assert 4 <= mid < 8 and v == mid + 4
