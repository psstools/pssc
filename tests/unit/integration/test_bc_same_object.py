"""An equality between two buffer inputs makes them one object (14.1,
Ex 191; plan step 1e; INF.10).

Calibrated: before 1e, ``gd1.src_data == gd2.src_data`` with ``gd1`` and
``gd2`` in a ``parallel`` inferred two ``load_data`` on every seed: each
consumer was arranged its own producer before either ran, and the
equality was solved as equal values only.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
  buffer data_buff_s { rand bit[4] val; };
  pool data_buff_s dbuf_p;
  bind dbuf_p *;
  action load_data {
    output data_buff_s out_data;
    exec body { message(NONE, "load %d", out_data.val); }
  }
  action get_data {
    input data_buff_s src_data;
    exec body { message(NONE, "get %d", src_data.val); }
  }
  action constr_test {
    get_data gd1, gd2;
    CONSTRAINT
    activity { ACTIVITY }
  }
}
"""


def _runs(constraint, activity, seeds=20, image=False):
    src = _SRC.replace("CONSTRAINT", constraint).replace("ACTIVITY", activity)
    model = _lower(src, "pss_top::constr_test")
    if image:
        from zuspec.be.bc.model import ZbcModel
        model = ZbcModel.from_bytes(model.to_bytes())
    for seed in range(seeds):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        yield lines


@pytest.mark.parametrize("image", [False, True], ids=["model", "image"])
@pytest.mark.parametrize("activity", ["parallel { gd1; gd2; }", "gd1; gd2;"])
def test_equal_inputs_have_one_producer(activity, image):
    # an image carries the tie (zbc_act flags bit 1)
    for lines in _runs("constraint c2 { gd1.src_data == gd2.src_data; }", activity,
                       image=image):
        loads = [x for x in lines if x.startswith("load")]
        assert len(loads) == 1, lines
        v = loads[0].split()[1]
        assert sorted(lines) == ["get " + v, "get " + v, "load " + v], lines


def test_equal_values_are_not_one_object():
    # c1 alone: two distinct buffers with the same contents are legal
    loads = {sum(x.startswith("load") for x in lines)
             for lines in _runs("constraint c1 { gd1.src_data.val == gd2.src_data.val; }",
                                "parallel { gd1; gd2; }")}
    assert 2 in loads
