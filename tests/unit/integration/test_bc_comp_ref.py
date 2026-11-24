"""``ref C`` to a component on bc (F6.8b, LRM 7.10): a reference is held in a
local or a function parameter or result, compared with ``==``/``!=``/``null``,
and its fields and functions are reached through it, the same on the Python VM
and the C engine. A reference holds the instance's number; a member access is
dispatched over the instances it may refer to."""
import pytest

from zuspec.be.bc.interp.ops_proc import VMError
from zuspec.be.bc.lower.errors import PssSemanticError

from .test_activity_bc_runs import trace
from .test_bc_strings import _arity_calls

_SRC = """\
import std_pkg::*;
component sub_c {
    int v;
    function int get() { return v + 100; }
}
component d_c : sub_c { }
component other_c { }
component pss_top {
    sub_c s1, s2;
    d_c d1;
    other_c o;
    exec init_down { s1.v = 1; s2.v = 2; d1.v = 7; }
    function int pick(ref sub_c c) { return c.v; }
    function ref sub_c other(ref sub_c c) {
        if (c == null) return null;
        if (c == s1) return s2;
        return s1;
    }
    action T {
        exec body {
            %s
        }
    }
}
"""

_BODY = """\
ref sub_c x = comp.s1;
ref sub_c y;
message(NONE, "a=%d %d %d", x == null, y == null, x != y);
y = comp.s2;
message(NONE, "b=%d %d %d", x.v, y.v, x == y);
message(NONE, "c=%d %d", comp.pick(x), y.get());
x = comp.other(x);
y.v = 20;
message(NONE, "d=%d %d", x.v, comp.s2.v);
x = comp.d1;
message(NONE, "e=%d %d", x.v, comp.other(null) == null);
"""

_WANT = ["a=0 1 1", "b=1 2 0", "c=1 102", "d=20 20", "e=7 1"]


@pytest.mark.parametrize("engine", ["py", "c"])
def test_component_refs_run(engine):
    lines, _ = _arity_calls(engine, _SRC % _BODY, {})
    assert lines == _WANT


def test_a_member_access_through_null_is_a_run_time_error():
    with pytest.raises(VMError, match="component reference 'y' is null"):
        trace(_SRC % "ref sub_c y; message(NONE, \"%d\", y.v);")


@pytest.mark.parametrize("body,match", [
    ("ref sub_c x = comp.o;", "a reference to 'other_c' is not a reference to 'sub_c'$"),
    ("ref sub_c x = comp.s1; ref d_c y = x;", "downcast needs a cast"),
    ("ref sub_c x = 1;", "takes a component, a reference or null"),
    ("ref sub_c x = comp.s1; ref other_c y = (ref other_c)x;",
     "'sub_c' cannot be cast to a reference to 'other_c'"),
])
def test_refused(body, match):
    with pytest.raises(PssSemanticError, match=match):
        trace(_SRC % body)


# F6.8b2: `ref` fields of components, set at construction (numbered from the
# root) and read in an action of a sub-component (numbered from its own
# instance); a field never set is null.
_FIELDS = """\
import std_pkg::*;
component leaf_c { int v; }
component d_leaf_c : leaf_c { }
component mid_c {
  leaf_c a, b;
  d_leaf_c c;
  ref leaf_c r;
  ref leaf_c n;
  exec init_down { a.v = 1; b.v = 2; c.v = 3; r = b; }
  action T {
    exec body {
      message(NONE, "m=%d %d %d %d", comp.r.v, comp.r == comp.b, comp.r != comp.a,
              comp.n == null);
      ref leaf_c x = comp.r;
      message(NONE, "x=%d", x.v);
    }
  }
}
component pss_top {
  leaf_c x;
  mid_c m;
  action Top { activity { do mid_c::T; } }
}
"""


@pytest.mark.parametrize("engine", ["py", "c"])
def test_component_ref_fields_run(engine):
    lines, _ = _arity_calls(engine, _FIELDS, {})
    assert lines == ["m=2 1 1 1", "x=2"]


# F6.8b3: a downcast `(ref d_c)x` is x when x refers to a d_c, else null
# (LRM 7.12.1); an upcast or a cast of null keeps the value.
_CAST = """\
ref sub_c x = comp.d1;
ref d_c y = (ref d_c)x;
message(NONE, "f=%d %d", y == null, y.v);
x = comp.s1;
y = (ref d_c)x;
message(NONE, "g=%d %d", y == null, (ref d_c)null == null);
ref sub_c z = (ref sub_c)comp.d1;
message(NONE, "h=%d", z.v);
"""


@pytest.mark.parametrize("engine", ["py", "c"])
def test_component_ref_downcast(engine):
    lines, _ = _arity_calls(engine, _SRC % _CAST, {})
    assert lines == ["f=0 7", "g=1 1", "h=7"]


# F6.8b3b: a reference reaching outside the action's component (a sibling,
# the parent): where the frame's instance is static, references are numbered
# from the root and a slot before the frame's instance wraps at 2^32.
_OUTSIDE = """\
import std_pkg::*;
component leaf_c { int v; }
component mid_c {
  leaf_c a;
  ref leaf_c r;
  ref pss_top up;
  exec init_down { a.v = 1; }
  action T {
    exec body {
      message(NONE, "m=%d %d", comp.r == null, comp.r == comp.a);
      message(NONE, "v=%d", comp.r.v);
      comp.r.v = 6;
      message(NONE, "w=%d %d", comp.up.x.v, comp.up.m.a.v);
    }
  }
}
component pss_top {
  leaf_c x;
  mid_c m;
  exec init_down { x.v = 5; m.r = x; m.up = this; }
  action Top { activity { do mid_c::T; } }
}
"""


@pytest.mark.parametrize("engine", ["py", "c"])
def test_component_ref_outside_the_frame(engine):
    lines, _ = _arity_calls(engine, _OUTSIDE, {})
    assert lines == ["m=0 0", "v=5", "w=6 1"]
