"""Slices with random bounds, and empty slices, in constraints on bc (plan 4o1;
CS.26, EX-CON.7; PSS 3.1 8.5.9, 13.1.10). ``unique arr[lo..hi]`` keeps each
pair of elements in the slice distinct; ``v in arr[lo..hi]`` makes v equal
one of them. An empty constant slice: ``unique`` holds, ``in`` is false.
Calibrated: before 4o1 random bounds were refused ("non-constant bounds")
and an empty slice was refused ("the slice is empty or out of bounds")."""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    action T {
        rand array<bit[2],4> arr; rand bit[2] lo; rand bit[2] hi; rand bit[2] v;
        constraint { %s }
        exec body { message(NONE, "%%u %%u %%u %%u %%u %%u %%u", lo, hi, v,
                            arr[0], arr[1], arr[2], arr[3]); }
    }
}
"""


def _model(con, image=False):
    m = _lower(_SRC % con, "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


def _rows(model, seeds=range(24)):
    rows = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        rows.append([int(x) for x in lines[-1].split()])
    return rows


def _unique_holds(rows, with_v=False):
    for lo, hi, v, *arr in rows:
        vals = arr[lo:hi + 1] + ([v] if with_v else [])
        assert len(set(vals)) == len(vals), rows
    # the bounds vary, and an element outside the slice repeats one inside
    assert len({(lo, hi) for lo, hi, *_ in rows}) > 2, rows
    assert any(len(set(arr)) < 4 for _, _, _, *arr in rows), rows


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
def test_unique_over_a_slice_with_random_bounds(image):
    _unique_holds(_rows(_model("unique arr[lo..hi];", image)))


def test_unique_over_a_random_slice_and_a_scalar():
    _unique_holds(_rows(_model("unique {arr[lo..hi], v};")), with_v=True)


def test_unique_over_a_slice_with_one_random_bound():
    rows = _rows(_model("unique arr[1..hi];"))
    for _, hi, _, *arr in rows:
        assert len(set(arr[1:hi + 1])) == len(arr[1:hi + 1]), rows


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
@pytest.mark.parametrize("con", ["v in arr[lo..hi];", "lo <= 2; v in arr[lo..];"])
def test_membership_in_a_slice_with_random_bounds(con, image):
    rows = _rows(_model(con, image))
    for lo, hi, v, *arr in rows:
        top = hi if "hi]" in con else 3
        assert v in arr[lo:top + 1], rows
    assert len({lo for lo, *_ in rows}) > 1, rows


def test_unique_over_an_empty_slice_holds():
    rows = _rows(_model("unique arr[2..1];"))
    # nothing is constrained: elements repeat
    assert any(len(set(arr)) < 4 for _, _, _, *arr in rows), rows


def test_membership_in_an_empty_slice_is_false():
    rows = _rows(_model("if (lo == 3) { v in arr[2..1]; } lo > 1;"))
    assert {lo for lo, *_ in rows} == {2}, rows
    rows = _rows(_model("!(v in arr[2..1]); lo == 3;"))
    assert all(lo == 3 for lo, *_ in rows), rows


@pytest.mark.parametrize("con", ["unique arr[lo..hi];", "v in arr[lo..hi];"])
def test_the_c_engine_solves_the_same(con):
    from . import act_sweep
    for seed in range(8):
        lines, exc = act_sweep.run_c(_model(con), seed, 0)
        assert exc is None
        lo, hi, v, *arr = [int(x) for x in lines[-1].split()]
        if con.startswith("unique"):
            assert len(set(arr[lo:hi + 1])) == len(arr[lo:hi + 1]), lines
        else:
            assert v in arr[lo:hi + 1], lines
