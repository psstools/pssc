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
    action D { activity { do A; } }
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


def test_an_anonymous_traversal_is_covered():
    # LRM 13.1.9 d: `do A` is an instance of A in the scope like `a1`.
    runs = _runs("", "A a1; activity { a1; do A; do A2; } "
                     "constraint { forall (it: A) it.val == 5; }")
    assert all(v == [5, 5, 5] for v in _vals(runs, "A"))


def test_an_anonymous_traversal_in_a_loop_and_with_its_own_with():
    runs = _runs("", "rand bit[3] lo; activity { repeat (3) { do A with { val != 7; val != 5; }; } "
                     "do Z; } constraint { lo == 5; forall (it: A) it.val >= lo; }")
    for v in _vals(runs, "A"):
        assert len(v) == 3 and all(x == 6 for x in v), v
    assert len({tuple(v) for v in _vals(runs, "Z")}) > 1


def test_an_anonymous_traversal_in_a_sub_action_is_refused():
    with pytest.raises(AssertionError, match="anonymous traversal"):
        _runs("", "D d; activity { d; } "
                  "constraint { forall (it: A) it.val == 5; }")


def test_in_a_with_block_covers_the_traversed_action():
    # LRM 13.1.9 in a `with` (13.1.4): the handles under the traversed C.
    runs = _runs("", "activity { do C with { forall (it: A) it.val == 1; }; }")
    assert all(v == [1] for v in _vals(runs, "A"))
    assert len({tuple(v) for v in _vals(runs, "Z")}) > 1


def test_in_a_handle_traversal_with_block():
    runs = _runs("", "C c; activity { c with { forall (it: A in inner) "
                     "it.val == 3; }; }")
    assert all(v == [3] for v in _vals(runs, "A"))


def test_struct_fields_in_a_with_block():
    runs = _runs("", "activity { do B with { forall (s: S) s.x == 4; }; }")
    for v in _vals(runs, "B"):
        assert v[:2] == [4, 4], v
    assert len({v[2] for v in _vals(runs, "B")}) > 1


_FLOW = """\
import std_pkg::*;
component pss_top {
    buffer buf_t { rand bit[3] v; }
    state st_t { rand bit[3] v; }
    resource r_t { rand bit[3] v; }
    pool buf_t bp; bind bp *;
    pool st_t sp; bind sp *;
    pool [2] r_t rp; bind rp *;
    action P { output buf_t o; lock r_t r;
        exec body { message(NONE, "P %%u %%u", o.v, r.v); } }
    action Q { input buf_t i; exec body { message(NONE, "Q %%u", i.v); } }
    action W { output st_t s; exec body { message(NONE, "W %%u", s.v); } }
    action T { P p; Q q; W w; activity { p; q; w; } %s }
}
"""


def _flow_runs(con, seeds=range(8)):
    model = _lower(_FLOW % con)
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append([(ln.split()[0], [int(v) for v in ln.split()[1:]]) for ln in lines])
    return out


def test_a_buffer_type():
    # CS.22: every buf_t under T (p.o and q.i, the same object) is fixed.
    runs = _flow_runs("constraint { forall (b: buf_t) b.v == 3; }")
    assert all(v[0] == 3 for v in _vals(runs, "P")) and all(v == [3] for v in _vals(runs, "Q"))
    assert len({tuple(v) for v in _vals(runs, "W")}) > 1


def test_a_state_type():
    runs = _flow_runs("constraint { forall (s: st_t) s.v == 6; }")
    assert all(v == [6] for v in _vals(runs, "W"))
    assert len({v[0] for v in _vals(runs, "P")}) > 1


def test_a_resource_type():
    runs = _flow_runs("constraint { forall (r: r_t) r.v == 2; }")
    assert all(v[1] == 2 for v in _vals(runs, "P"))
