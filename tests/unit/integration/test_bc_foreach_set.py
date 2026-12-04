"""An activity ``foreach`` over a set on bc (plan 4o2; ACT-CF.7, PSS 3.1
11.4.3): the loop traverses each element once, in insertion order, and a
``with`` reads the iterator. Runs on the in-memory model; the image and the C engine
refuse it with the same message as a list (their limits, not the set's).
Calibrated: before 4o2 the set was refused ("foreach over a set ... not
supported by bc")."""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action A { rand bit[8] x; exec body { message(NONE, "%%u", x); } }
    action T {
        set<bit[8]> s;
        exec pre_solve { %s }
        activity { foreach (e : s) { do A with { x == e + 1; }; } }
    }
}
"""

_CASES = [("s.insert(5); s.insert(3); s.insert(9);", [6, 4, 10]),
          ("s.insert(7); s.insert(7);", [8]),
          ("", [])]


def _model(fill, image=False):
    m = _lower(_SRC % fill, "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


def _xs(lines):
    return [int(x) for x in lines if x.strip().isdigit()]


@pytest.mark.parametrize("fill,want", _CASES, ids=["three", "dup", "empty"])
def test_foreach_over_a_set_traverses_each_element(fill, want):
    for seed in (1, 2):
        lines = []
        run_model(_model(fill), seed=seed,
                  solve_backend=NativeBlobBackend(), out=lines.append)
        assert _xs(lines) == want, lines


def test_the_image_refuses_it_as_for_a_list():
    from zuspec.be.bc.interp.ops_proc import VMError
    with pytest.raises(VMError, match="reads or solves a list"):
        run_model(_model(_CASES[0][0], image=True), seed=1,
                  solve_backend=NativeBlobBackend(), out=lambda line: None)


def test_the_c_engine_refuses_it_as_for_a_list():
    from . import act_sweep
    _, exc = act_sweep.run_c(_model(_CASES[0][0]), 1, 0)
    assert "heap ops" in str(exc), exc
