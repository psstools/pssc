"""Bit and part selects of a rand integer in a constraint, on bc.

`src[1:0] == 0` and `sz[0] == 0` (LRM 8.6.1) reach the constraint walk as an
`ExprSubscript`, the node an array index uses too. The walk resolved every
subscript as an array element, so a select of a scalar was refused at
lowering: "subscript over slot N, which is not a declared rand array".
zuspec-solver's walk (`translate/walk.py`) now decides by the type of what is
subscripted, as the op-model targets do (`targets/bit_select.py`): a select of
an integer is dv-solve's EXPR_EXTRACT, `hi-lo+1` bits, unsigned.

Each case is run on pyvm over several seeds and the values are checked
against the selects; the C engine, where it is built, runs the same image
and must print the same lines (it solves the same blob, NativeBlobBackend).
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.lower.errors import LoweringError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

SEEDS = range(16)

H = "import std_pkg::*;\ncomponent pss_top {\n"

# The reported model.
SCALAR = H + """
    action T {
        rand bit[32] src;
        rand bit[16] sz;
        constraint { src[1:0] == 0; sz in [1..4096]; src[31:28] == 4'hA; sz[0] == 0; }
        exec body { message(NONE, "%u %u", src, sz); }
    }
}"""

# A bit select as a condition, a signed base, and a run-time bit index.
BITS = H + """
    action T {
        rand bit[16] x;
        rand bit[8] y;
        rand int[8] s;
        rand bit[4] i;
        rand bit[16] w;
        constraint {
            x[5] -> y == 7;
            x[5] == 1; x[6] == 0; x[15:8] == 0x3C;
            s[7] == 1; s[1:0] == 3;
            w[i] == 1; w[15:12] == 0;
            (w & (w - 1)) == 0;
        }
        exec body { message(NONE, "%u %u %d %u %u", x, y, s, i, w); }
    }
}"""

# A select of a fixed-size array's element, in a foreach and by a constant.
ARRAY = H + """
    action T {
        rand bit[8] arr[4];
        constraint {
            foreach (arr[k]) { arr[k][1:0] == 0; }
            arr[2][7] == 1;
            arr[1][7:6] == 2;
        }
        exec body { message(NONE, "%u %u %u %u", arr[0], arr[1], arr[2], arr[3]); }
    }
}"""

# A compound: selects in the child, in the parent over the children, and in
# a `with` -- one cone, solved by SOLVE_NODE.
CONE = H + """
    action C {
        rand bit[32] a;
        constraint { a[1:0] == 0; }
        exec body { message(NONE, "%u", a); }
    }
    action T {
        rand bit[8] k;
        C c1;
        C c2;
        constraint { k[0] == 1; c1.a[31:28] == 0xA; c2.a[7:4] == c1.a[7:4]; }
        activity { c1; c2 with { a[15:12] == 5; }; }
    }
}"""

# A select of a rand list's element: the solver's own foreach.
LIST = H + """
    action T {
        rand list<bit[8]> l;
        exec pre_solve { l.push_back(0); l.push_back(0); l.push_back(0); }
        constraint { foreach (l[k]) { l[k][1:0] == 1; l[k][7] == 0; } }
        exec body { message(NONE, "%u %u %u", l[0], l[1], l[2]); }
    }
}"""


def _run_py(model, seed):
    lines = []
    run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
    return [ln.strip() for ln in lines if ln.strip()]


def _values(src, whole=False):
    model = _lower(src)
    if whole:
        from .act_sweep import whole_cones
        whole_cones(model)   # as the C engine solves (cut-points step 6b)
    return model, {seed: _run_py(model, seed) for seed in SEEDS}


def _ints(line):
    return [int(v) for v in line.split()]


def test_scalar_selects():
    _, runs = _values(SCALAR)
    for seed, lines in runs.items():
        src, sz = _ints(lines[0])
        assert src % 4 == 0, (seed, hex(src))
        assert src >> 28 == 0xA, (seed, hex(src))
        assert sz % 2 == 0 and 1 <= sz <= 4096, (seed, sz)
    # The selects constrain part of each value, not all of it.
    assert len({tuple(v) for v in runs.values()}) > 1


def test_bit_selects():
    _, runs = _values(BITS)
    for seed, lines in runs.items():
        x, y, s, i, w = _ints(lines[0])
        assert (x >> 5) & 1 == 1 and (x >> 6) & 1 == 0 and x >> 8 == 0x3C, (seed, x)
        assert y == 7, (seed, y)
        assert s < 0 and s & 3 == 3, (seed, s)
        assert w == 1 << i and i < 12, (seed, i, w)


def test_array_element_selects():
    _, runs = _values(ARRAY)
    for seed, lines in runs.items():
        arr = _ints(lines[0])
        assert all(a & 3 == 0 for a in arr), (seed, arr)
        assert arr[2] >> 7 == 1 and arr[1] >> 6 == 2, (seed, arr)


def test_list_element_selects():
    _, runs = _values(LIST)
    for seed, lines in runs.items():
        for v in _ints(lines[0]):
            assert v & 3 == 1 and v < 0x80, (seed, v)


def test_cone_selects():
    model, runs = _values(CONE)
    assert any(model.activations.values()), "expected an activation with a cone"
    for seed, lines in runs.items():
        a1, a2 = (int(v) for v in lines)
        assert a1 % 4 == 0 and a2 % 4 == 0, (seed, a1, a2)
        assert a1 >> 28 == 0xA, (seed, hex(a1))
        assert (a1 >> 4) & 0xF == (a2 >> 4) & 0xF, (seed, hex(a1), hex(a2))
        assert (a2 >> 12) & 0xF == 5, (seed, hex(a2))


@pytest.mark.parametrize("src", [SCALAR, BITS, ARRAY, CONE],
                         ids=["scalar", "bits", "array", "cone"])
def test_c_engine_matches_pyvm(src):
    pytest.importorskip("zuspec.rt.eng.host")
    from pssc.testing.native import NativeUnsupported

    from .act_sweep import run_c

    model, runs = _values(src, whole=True)
    for seed in range(4):
        try:
            lines, exc = run_c(model, seed, 0)
        except NativeUnsupported as e:
            pytest.skip(str(e))
        assert exc is None, exc
        assert [ln.strip() for ln in lines if ln.strip()] == runs[seed], seed


@pytest.mark.parametrize("cons,match", [
    ("x[i:0] == 1;", r"part select's bounds must be constant"),
    ("x[16] == 1;", r"bit select \[16\] is outside a 16-bit value"),
    ("x[16:15] == 1;", r"part select \[16:15\] is outside a 16-bit value"),
])
def test_refusals_are_located(cons, match):
    src = H + """
    action T {
        rand bit[16] x;
        rand bit[4] i;
        constraint { %s }
        exec body { }
    }
}""" % cons
    with pytest.raises(LoweringError, match=match) as ei:
        _lower(src)
    assert ei.value.loc is not None and ei.value.loc.line == 7
