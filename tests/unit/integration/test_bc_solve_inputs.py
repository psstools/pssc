"""An action's constraints may read its own non-rand fields (plan F3.7b2):
each one read is an input of the action's solve, pinned to the value it has
then (set in ``pre_solve``, say) and never written back. Both engines.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.solve_cache import SolveUnsatError
from zuspec.be.bc.model import ZbcModel

from .act_sweep import run_c
from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action T {
        %s
    }
}
"""


def _runs(t, seeds=range(20)):
    """Per seed, the lines one Python VM run prints."""
    model = _lower(_SRC % t)
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append([ln.strip() for ln in lines])
    return model, out


def test_pre_solve_sets_limit():
    _, runs = _runs('bit[4] lim; rand bit[4] v; constraint { v < lim; }'
                    ' exec pre_solve { lim = 3; } exec body { message(NONE, "%u %u", v, lim); }')
    vals = {r[0] for r in runs}
    assert {v.split()[1] for v in vals} == {"3"}        # lim kept, not solved
    assert {v.split()[0] for v in vals} == {"0", "1", "2"}


def test_input_between_rand_fields():
    _, runs = _runs('rand bit[4] a; bit[4] gap; rand bit[4] b;'
                    ' constraint { a == gap; b > gap; }'
                    ' exec pre_solve { gap = 13; } exec body { message(NONE, "%u %u %u", a, gap, b); }')
    for r in runs:
        a, gap, b = map(int, r[0].split())
        assert a == gap == 13 and b in (14, 15)


def test_input_outside_constraint_unsat():
    with pytest.raises(SolveUnsatError):
        _runs('bit[4] lim; rand bit[4] v; constraint { v < lim; }'
              ' exec body { message(NONE, "%u", v); }', seeds=[0])   # lim == 0


def test_inputs_survive_image_and_c_engine():
    model, runs = _runs('bit[4] lim; rand bit[4] v; constraint { v < lim; }'
                        ' exec pre_solve { lim = 3; } exec body { message(NONE, "%u", v); }',
                        seeds=range(8))
    back = ZbcModel.from_bytes(model.to_bytes())
    p = next(p for p in back.problems if p.input_slots)
    assert list(p.input_slots) == [0]
    for seed in range(8):
        lines, exc = run_c(model, seed, 0)
        assert exc is None
        assert [ln.strip() for ln in lines] == runs[seed]


@pytest.mark.parametrize("tie", ["", "rand bit[4] w; constraint { t1.v == w; }"],
                         ids=["per-type", "cone"])
def test_traversed_from_activity(tie):
    model = _lower("""\
import std_pkg::*;
component pss_top {
    action T { bit[4] lim; rand bit[4] v; constraint { v < lim; }
               exec pre_solve { lim = 3; } exec body { message(NONE, "%%u", v); } }
    action E { T t1, t2; %s activity { t1; t2; } }
}
""" % tie)
    seen = set()
    for seed in range(15):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        seen |= {ln.strip() for ln in lines}
    assert seen == {"0", "1", "2"}
