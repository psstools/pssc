"""An import's ``output``/``inout`` parameters on bc (LRM 20.4.1 d/e;
FN-IMPORT.4): the host answers with the result, then one value per
``output``/``inout`` argument, and bc writes those back to the arguments.
Before 1n the argument was passed by value and the host's write was lost."""
import pytest

from .test_bc_strings import _SRC, _arity_calls


_OUT = _SRC.replace("component pss_top {", "component pss_top {\n    import api::*;") % (
    "package api { import function int f(output int o, inout int x);\n"
    "    import function void g(output int o); }",
    "int a = 0; int b = 5; int r = f(a, b); int c = 9; g(c);\n"
    'message(NONE, "r=%d a=%d b=%d c=%d", r, a, b, c);')


@pytest.mark.parametrize("engine", ["py", "c"])
def test_import_writes_output_and_inout(engine):
    """``f`` writes its ``output`` and doubles its ``inout``; the void ``g``
    writes its ``output``. The host sees the arguments' values on entry."""
    lines, calls = _arity_calls(engine, _OUT,
                                {0: lambda a: (100, 7, a[1] * 2),
                                 1: lambda a: (42,)})
    assert calls == [[0, 5], [9]]
    assert lines == ["r=100 a=7 b=10 c=42"]
