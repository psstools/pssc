"""A named constraint in a derived struct shadows its base's of the same
name (13.1.3, 17.1); unnamed ones add up (plan step 1c; CS.6, INH.7).

Calibrated: before 1c both blocks were applied to a struct attribute, so
INH.7's struct was unsatisfiable.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    struct b_s { rand bit[4] a; constraint ca { a == 3; } }
    struct d_s : b_s { constraint ca { a == 5; } }
    struct data_buff_s {
        rand int size;
        constraint size in [1..600];
        constraint size_align { size % 4 == 0; }
    }
    struct corrupt_data_buff_s : data_buff_s {
        constraint size_align { size % 4 == 1; }
        constraint corrupt_data_size { size > 256; }
        constraint size != 257;
    }
    action T {
        rand d_s d; rand b_s b; rand corrupt_data_buff_s c;
        exec body { message(NONE, "%d %d %d", d.a, b.a, c.size); }
    }
}
"""


def test_a_named_struct_constraint_shadows_its_bases():
    model = _lower(_SRC, "pss_top::T")
    sizes = set()
    for seed in range(20):
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        d, b, size = (int(v) for v in lines[-1].split())
        assert (d, b) == (5, 3)
        # Ex 141, with the base's unnamed range narrowed to 600 and an
        # unnamed one in the subtype: both still hold.
        assert size % 4 == 1 and 257 < size <= 600
        sizes.add(size)
    assert len(sizes) > 5
