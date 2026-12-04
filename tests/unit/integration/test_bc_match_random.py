"""Activity ``match`` with several matching choices runs one of them at
random (LRM 11.4.6 d; plan step 1g; ACT-CF.16).

Calibrated: before 1g, ``s == 5`` against ``[0..5]`` and ``[5..9]`` took the
first choice on every seed -- a wrong scenario and no diagnostic.
"""
import collections

import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
  action A { exec body { message(NONE, "A"); } }
  action B { exec body { message(NONE, "B"); } }
  action C { exec body { message(NONE, "C"); } }
  action T {
    rand bit[4] s;
    constraint s == S;
    activity {
      match (s) {
        [0..5]: do A;
        [5..9]: do B;
        [12]: do C;
        DEFAULT
      }
    }
  }
}
"""


def _model(s, default="", image=False):
    m = _lower(_SRC.replace("S;", f"{s};").replace("DEFAULT", default), "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


def _run(m, seed):
    lines = []
    run_model(m, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    return " ".join(x.strip() for x in lines if x.strip())


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
def test_both_matching_choices_are_taken_across_seeds(image):
    m = _model(5, image=image)
    got = collections.Counter(_run(m, seed) for seed in range(40))
    assert set(got) == {"A", "B"}, got


def test_one_seed_reproduces_its_choice():
    m = _model(5)
    assert [_run(m, 7) for _ in range(3)] == [_run(_model(5), 7)] * 3


@pytest.mark.parametrize("s, want", [(3, "A"), (8, "B"), (12, "C"), (14, "D")])
def test_a_single_match_or_the_default_is_unchanged(s, want):
    m = _model(s, default='default: do A; ')
    got = {_run(m, seed) for seed in range(10)}
    assert got == {"A" if want == "D" else want}, got


def test_no_match_and_no_default_still_stops_the_run():
    with pytest.raises(Exception, match="no choice matches"):
        _run(_model(14), 0)


def test_the_c_engine_draws_the_same_choice():
    from . import act_sweep
    m = _model(5)
    for seed in range(12):
        lines, exc = act_sweep.run_c(m, seed, 0)
        assert exc is None
        assert " ".join(x.strip() for x in lines) == _run(m, seed), seed
