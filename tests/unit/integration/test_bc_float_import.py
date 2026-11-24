"""A float crosses an import as its binary64 bits on bc (F6.6f): a struct
field of type float64 returned by one import, changed in the model and handed
to another, on the Python VM and the C engine; and a float parameter and
result of an import itself (F6.6f2: allowed, though LRM 20.4.1 c lists no float)."""
import struct

import pytest

from .test_bc_strings import _SRC, _arity_calls


def _bits(x):
    return struct.unpack("<Q", struct.pack("<d", x))[0]


def _float(u):
    return struct.unpack("<d", struct.pack("<Q", u))[0]


_FLOAT = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "struct fb_t { float64 v; bit[8] tag; }\n"
    "package api { import function fb_t mk(int k);\n"
    "    import function int use(fb_t b); }",
    "fb_t r = mk(3); r.v = r.v * 2.0;\n"
    'message(NONE, "r=%g %d %d", r.v, r.tag, use(r));')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_float_field_round_trips_through_imports(engine):
    fns = {0: lambda a: (_bits(a[0] / 4), a[0]),
           1: lambda a: int(_float(a[0]) * 10) + a[1]}
    lines, calls = _arity_calls(engine, _FLOAT, fns)
    assert calls == [[3], [_bits(1.5), 3]]
    assert lines == ["r=1.5 3 18"]


_HALF = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "package api { import function float64 half(float64 x, float32 y); }",
    'float64 h = half(3.0, 0.25) + 1.0;\n'
    'message(NONE, "h=%g", h);')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_float_parameter_and_result_cross_an_import(engine):
    """A float parameter or result is its binary64 bits in the register (F6.6f2;
    owner: allowed, though LRM 20.4.1 c lists no float); a float32 too."""
    fns = {0: lambda a: _bits((_float(a[0]) + _float(a[1])) / 2)}
    lines, calls = _arity_calls(engine, _HALF, fns)
    assert calls == [[_bits(3.0), _bits(0.25)]]
    assert lines == ["h=2.625"]
