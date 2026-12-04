"""The scope of a branch a fine-grained ``parallel`` does not join ends at
the containing sequential block, labeled or not (LRM 11.3.6; plan step 1i;
ACT-JOIN.7).

Calibrated: before 1i, ``sequence { parallel join_none {...} } do C;`` ran
C before the branches (``C A B``), labeled or not, and so did a ``repeat``
body -- nothing waited for un-joined branches at a block's end.
"""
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
    activity {
      BODY
    }
  }
}
"""

_CASES = {
    "unlabeled": ("sequence { parallel join_none { do A; do B; } } do C;", "A B C"),
    "labeled": ("L: sequence { parallel join_none { do A; do B; } } do C;", "A B C"),
    "braces": ("{ parallel join_none { do A; do B; } } do C;", "A B C"),
    "repeat": ("repeat (2) { parallel join_none { do A; do B; } } do C;",
               "A B A B C"),
    "join_branch": ("sequence { parallel join_branch(L1) { L1: do A; do B; } } "
                    "do C;", "A B C"),
    "in_if": ("sequence { if (1 == 1) parallel join_none { do A; do B; } } "
              "do C;", "A B C"),
}


def _model(body, image=False):
    m = _lower(_SRC.replace("BODY", body), "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


def _run(m, seed=1):
    lines = []
    run_model(m, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    return " ".join(x.strip() for x in lines if x.strip())


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
@pytest.mark.parametrize("case", list(_CASES))
def test_unjoined_branches_end_with_their_block(case, image):
    body, want = _CASES[case]
    assert _run(_model(body, image=image)) == want


@pytest.mark.parametrize("case", ["unlabeled", "repeat", "in_if"])
def test_the_c_engine_orders_the_same(case):
    from . import act_sweep
    m = _model(_CASES[case][0])
    lines, exc = act_sweep.run_c(m, 1, 0)
    assert exc is None
    assert " ".join(x.strip() for x in lines if x.strip()) == _CASES[case][1]
