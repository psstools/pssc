"""``forall (it: T)`` constraints on bc (plan F3.6b): the body holds for every
handle of type ``T`` (or a subtype) under the scope, sub-action handles
included; ``forall (it: T in h)`` for those under handle ``h``.

Each case fixes a ``bit[3]`` value the solver would otherwise vary, so a
dropped or misplaced ``forall`` shows within a few seeds (calibrated: with
the expansion disabled, every positive case fails).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    struct S { rand bit[3] x; }
    action A { rand bit[3] val; exec body { message(NONE, "A %%u", val); } }
    action A2 : A { }
    action Z { rand bit[3] val; exec body { message(NONE, "Z %%u", val); } }
    action C { A inner; Z z; activity { inner; z; } }
    action B {
        rand S s1; rand S s2; rand bit[3] w;
        %s
        exec body { message(NONE, "B %%u %%u %%u", s1.x, s2.x, w); }
    }
    action T { %s }
}
"""


def _runs(b_con, t, seeds=range(8)):
    """Per seed, the lines printed in one run, each as (name, values)."""
    model = _lower(_SRC % (b_con, t))
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append([(ln.split()[0], [int(v) for v in ln.split()[1:]]) for ln in lines])
    return out


def _vals(runs, name):
    """Per seed, the values of every line printed by *name*."""
    return [[v for n, vs in run if n == name for v in vs] for run in runs]


def test_every_handle_of_the_type():
    runs = _runs("", "A a1; A a2; Z z; activity { a1; a2; z; } "
                     "constraint { forall (it: A) it.val == 2; }")
    assert all(v == [2, 2] for v in _vals(runs, "A"))
    # Z is not an A: left free.
    assert len({tuple(v) for v in _vals(runs, "Z")}) > 1


def test_a_subtype_handle():
    runs = _runs("", "A a1; A2 a2; activity { a1; a2; } "
                     "constraint { forall (it: A) it.val == 3; }")
    assert all(v == [3, 3] for v in _vals(runs, "A"))


def test_a_handle_inside_a_compound_sub_action():
    runs = _runs("", "A a1; C c; activity { a1; c; } "
                     "constraint { forall (it: A) it.val == 4; }")
    assert all(v == [4, 4] for v in _vals(runs, "A"))


def test_in_a_handle():
    runs = _runs("", "A a1; C c; activity { a1; c; } "
                     "constraint { forall (it: A in c) it.val == 7; }")
    # Only c.inner (printed second) is constrained.
    assert all(v[1] == 7 for v in _vals(runs, "A"))
    assert len({v[0] for v in _vals(runs, "A")}) > 1


def test_a_block_body():
    runs = _runs("", "A a1; A a2; activity { a1; a2; } "
                     "constraint { forall (it: A) { it.val > 4; it.val != 6; } }")
    for v in _vals(runs, "A"):
        assert all(x in (5, 7) for x in v), v


def test_struct_fields_of_the_type():
    runs = _runs("constraint { forall (s: S) s.x == 6; }", "activity { do B; }")
    for v in _vals(runs, "B"):
        assert v[:2] == [6, 6], v
    assert len({v[2] for v in _vals(runs, "B")}) > 1


def test_an_anonymous_traversal_is_refused():
    with pytest.raises(AssertionError, match="anonymous traversal"):
        _runs("", "A a1; activity { a1; do A; } "
                  "constraint { forall (it: A) it.val == 5; }")


def test_in_a_with_block_is_refused():
    with pytest.raises(AssertionError, match="inside a 'with' block"):
        _runs("", "activity { do C with { forall (it: A) it.val == 1; }; }")
