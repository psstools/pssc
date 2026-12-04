"""A shift by the width or more vacates every bit (LRM 8.5.7; plan step 1k;
EX-SHIFT.4): ``<<`` and a logical ``>>`` give 0, an arithmetic ``>>`` of a
negative value gives all sign bits.

Calibrated: before 1k, both engines took the count mod 64, so a shift by 64
was a shift by 0 (``x << 64 == x``), and by 200 a shift by 8.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
  action T {
    exec body {
      repeat (i : 4) {
        bit[32] n = 63 + i + (i / 3) * 134;
        bit[64] x = 0xF0;
        int s = -8;
        int[64] s64 = -8;
        bit[32] w = 1;
        s64 >>= n;
        message(NONE, "%d: %d %d %d %d %d", n, x << n, x >> n, s >> n, w << n, s64);
      }
    }
  }
}
"""

_WANT = [f"{n}: 0 0 -1 0 -1" for n in (63, 64, 65, 200)]


def _model(image=False):
    m = _lower(_SRC, "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
def test_a_shift_by_the_width_or_more_vacates_every_bit(image):
    lines = []
    run_model(_model(image), seed=1, solve_backend=NativeBlobBackend(),
              out=lines.append)
    assert [x.strip() for x in lines] == _WANT


def test_the_c_engine_vacates_them_too():
    from . import act_sweep
    lines, exc = act_sweep.run_c(_model(), 1, 0)
    assert exc is None
    assert [x.strip() for x in lines] == _WANT
