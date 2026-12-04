"""``**`` and slice membership in constraints on bc (plan 2g; LRM 8.5.1,
8.5.9). Calibrated: before 2g both were refused ("unsupported binary op
Exp", "unsupported membership container ExprIfExp")."""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action A {
        rand bit[8] v; rand bit[8] a; rand bit[3] b;
        rand bit[4] arr[4];
        constraint { %s }
        exec body { message(NONE, "%%u %%u %%u %%u %%u %%u %%u", v, a, b,
                            arr[0], arr[1], arr[2], arr[3]); }
    }
}
"""


def _runs(con, seeds=range(16)):
    model = _lower(_SRC % con)
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append([int(x) for ln in lines for x in ln.split()])
    return out


@pytest.mark.parametrize("k", [0, 1, 2, 3])
def test_power_with_a_constant_exponent(k):
    runs = _runs("a == b ** %d;" % k)
    assert all(a == b ** k for _, a, b, *_ in runs), runs
    if k:
        assert len({b for _, _, b, *_ in runs}) > 1, runs


def test_membership_in_a_constant_slice():
    runs = _runs("v in arr[1..2];")
    assert all(v in (e1, e2) for v, _, _, _, e1, e2, _ in runs), runs
    # v is not pinned to one end of the slice
    assert any(v != e1 for v, _, _, _, e1, e2, _ in runs), runs
    assert any(v != e2 for v, _, _, _, e1, e2, _ in runs), runs


def test_membership_in_an_open_slice():
    runs = _runs("v in arr[2..]; arr[2] != arr[3];")
    assert all(v in (e2, e3) for v, _, _, _, _, e2, e3 in runs), runs
