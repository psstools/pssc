"""Floats reach the IR (F6.6a): with ``floats`` on, a float32/float64 local is
a `DataTypeFloat` of its width and a float literal an `ExprConstant` holding a
Python float; off (every target today), each use is refused where it stands."""
import re
import dataclasses

import pytest

import zuspec.ir.core as ir
from pssc.driver import translate

_SRC = """
component pss_top {
  function int g(int x, float32 y) { return x; }
  exec init_down {
    float64 f = 1.5e2;
    float32 h = 0.25;
    int i = g(1, 2.0);
  }
}
"""


def _walk(obj, seen=None):
    """Every dataclass object reachable from *obj*."""
    seen = set() if seen is None else seen
    if id(obj) in seen:
        return
    seen.add(id(obj))
    if dataclasses.is_dataclass(obj) and not isinstance(obj, type):
        yield obj
        for f in dataclasses.fields(obj):
            yield from _walk(getattr(obj, f.name), seen)
    elif isinstance(obj, dict):
        for v in obj.values():
            yield from _walk(v, seen)
    elif isinstance(obj, (list, tuple, set)):
        for v in obj:
            yield from _walk(v, seen)


@pytest.fixture
def src(tmp_path):
    p = tmp_path / "f.pss"
    p.write_text(_SRC)
    return str(p)


def test_floats_reach_the_ir(src):
    ctx = translate(src, floats=True)
    assert ctx.errors == []
    nodes = list(_walk(ctx.ir_context))
    assert {n.bits for n in nodes if isinstance(n, ir.DataTypeFloat)} == {32, 64}
    consts = [n.value for n in nodes if isinstance(n, ir.ExprConstant)
              and isinstance(n.value, float)]
    assert sorted(consts) == [0.25, 2.0, 150.0]


def test_floats_are_refused_where_they_stand(src):
    errors = translate(src).errors
    text = "\n".join(errors)
    assert re.search(r":3:\d+: parameter 'y' of 'g' is floating point", text), text
    assert re.search(r":5:\d+: local 'f' is floating point", text), text
    assert re.search(r":6:\d+: local 'h' is floating point", text), text
    # One refusal per float literal, each located.
    lits = [e for e in errors if "this expression is floating point" in e]
    assert sorted(e.split(":")[1] for e in lits) == ["5", "6", "7"]
