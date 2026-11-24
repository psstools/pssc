"""A chandle passes through imports opaquely on bc (F6.7a): an import returns
one, it is kept in a local or a struct field, compared with ``null`` and
handed back to another import, all 64 bits intact (Python VM and C engine)."""
import pytest

from .test_bc_strings import _SRC, _arity_calls

_H = 0xDEADBEEF00001234

_CHANDLE = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "struct box_t { chandle h; bit[8] tag; }\n"
    "package api { import function chandle open(int x);\n"
    "    import function int use(chandle h, int y);\n"
    "    import function box_t wrap(int x); }",
    "chandle h = open(1); chandle n = open(0); box_t b; b.h = h; b.tag = 5;\n"
    "chandle z;\n"
    'message(NONE, "r=%d %d %d %d %d", h == null, n == null, z == null, h != n,\n'
    "        use(b.h, b.tag) + use(n, 2));\n"
    "box_t w = wrap(3);\n"
    'message(NONE, "w=%d %d", w.h == h, use(w.h, w.tag));')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_chandle_round_trips_through_imports(engine):
    fns = {0: lambda a: _H if a[0] else 0,
           1: lambda a: 7 if a[0] == _H else 1,
           2: lambda a: (_H, a[0])}
    lines, calls = _arity_calls(engine, _CHANDLE, fns)
    assert calls == [[1], [0], [_H, 5], [0, 2], [3], [_H, 3]]
    assert lines == ["r=0 1 1 1 8", "w=1 7"]
