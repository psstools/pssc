"""An image says what one WAIT TIME tick is (pssc full-PSS plan F5.7).

IDENT carries ``time_exp``: one tick is ``10**time_exp`` s. An image without
one (codegen profile, or the default unit) means -12 (ps). Python shim and
C engine alike read it (``Engine.time_exp()``, ``pssvm_time_exp``); the SV
host converts ticks with it (pssvm_pkg ``pssvm_platform.wait_time``).
"""
import pytest

from .test_activity_bc_runs import _lower
from .test_bc_obj_field import _shim

_SRC = """\
component pss_top {
    action T { rand bit[8] a; }
}
"""


def _model(time_exp=None):
    model = _lower(_SRC)
    model.profile = "debug"
    if time_exp is not None:
        model.time_exp = time_exp
    return model


@pytest.mark.parametrize("exp", [None, -9, -15])
def test_time_exp_round_trips_through_the_image(exp):
    from zuspec.be.bc.model import ZbcModel
    back = ZbcModel.from_container(_model(exp).to_container())
    assert back.time_exp == (-12 if exp is None else exp)


@pytest.mark.parametrize("exp", [None, -9])
def test_the_python_shim_gives_the_images_time_exp(exp):
    from zuspec.be.bc.model import ZbcModel
    eng = _shim().Engine()
    eng.load_model(ZbcModel.from_container(_model(exp).to_container()))
    assert eng.time_exp() == (-12 if exp is None else exp)


@pytest.mark.parametrize("exp", [None, -9])
def test_the_c_engine_gives_the_images_time_exp(exp):
    from zuspec.rt.eng.host import Engine

    from pssc.testing import native
    model = _model(exp)
    with Engine(native.engine_lib(native.needs_solver(model)), model.to_bytes(),
                opts="verbosity=0") as eng:
        assert eng.time_exp() == (-12 if exp is None else exp)
