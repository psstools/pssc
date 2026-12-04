"""A ``string`` attribute with no initializer reads ``""`` (LRM 7.6; plan
step 1j; DT-STR.1).

Calibrated: before 1j, ``string hs;`` beside ``string w = "zz";`` printed
``[zz][zz]``: string id 0 was the model's first literal, not ``""``.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
  action T {
    string hs;
    string w = "zz";
    exec body { message(NONE, "[%s][%s]", hs, w); }
  }
}
"""


def _model(image=False):
    m = _lower(_SRC, "pss_top::T")
    if image:
        from zuspec.be.bc.model import ZbcModel
        m = ZbcModel.from_bytes(m.to_bytes())
    return m


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
def test_an_uninitialized_string_is_empty(image):
    lines = []
    run_model(_model(image), seed=1, solve_backend=NativeBlobBackend(),
              out=lines.append)
    assert [x.strip() for x in lines] == ["[][zz]"]


def test_the_c_engine_reads_it_empty():
    from . import act_sweep
    lines, exc = act_sweep.run_c(_model(), 1, 0)
    assert exc is None
    assert [x.strip() for x in lines] == ["[][zz]"]
