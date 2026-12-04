"""Which function a call through ``comp`` reaches on bc (LRM 17.1, 20.2;
INH.9, FN-VIRT.5, INH.10). A base component's action calling ``comp.foo()``
on a derived instance runs the derived override; an inherited body calling
a static function calls the static its own type sees, not one a derived
type shadows. Before 1p bc ran the base's ``foo`` and the shadowing static,
silently."""
import pytest

from zuspec.be.bc.lower.errors import LoweringError

from .test_activity_bc_runs import trace


_VIRT = """
import std_pkg::*;
component base_c {
  function void foo() { message(LOW, "base_c::foo"); }
  action call_foo { exec body { comp.foo(); } }
}
component der_c : base_c {
  function void foo() { message(LOW, "der_c::foo"); }
}
component pss_top {
  der_c d;%s
  action T { base_c::call_foo c; activity { c; } }
}
"""


def test_comp_call_reaches_the_derived_override():
    assert trace(_VIRT % "") == ["der_c::foo"]


_TWO = """
import std_pkg::*;
component base_c {
  int n = 1;
  function int foo() { message(LOW, "base_c::foo %%d", n); return n; }
  action call_foo { exec body { message(LOW, "got %%d", comp.foo()); } }
}
component der_c : base_c {
  int m = 7;
  function int foo() { message(LOW, "der_c::foo %%d", m); return m + n; }
}
component der2_c : der_c { }
component pss_top {
  base_c b; der_c d;%s
  action T {
    activity { %s }
  }
}
"""


def test_comp_call_dispatches_on_the_instance_type():
    """Lowered once for instances of both types, the action calls the
    ``foo`` of the instance it runs in (INH.9), its result too."""
    acts = ("do base_c::call_foo with { comp == this.comp.d; }; "
            "do base_c::call_foo with { comp == this.comp.b; }; "
            "do base_c::call_foo with { comp == this.comp.d; };")
    assert trace(_TWO % ("", acts)) == [
        "der_c::foo 7", "got 8", "base_c::foo 1", "got 1", "der_c::foo 7", "got 8"]


def test_comp_call_dispatch_reaches_an_inherited_override():
    """A ``der2_c`` does not override ``foo``: it runs ``der_c``'s, with its
    own attributes."""
    acts = ("do base_c::call_foo with { comp == this.comp.e; }; "
            "do base_c::call_foo with { comp == this.comp.b; };")
    assert trace(_TWO % (" der2_c e;", acts)) == [
        "der_c::foo 7", "got 8", "base_c::foo 1", "got 1"]


def test_comp_call_dispatch_in_a_loop():
    """One traversal per instance, by a ``repeat``: each runs its own."""
    acts = ("repeat (2) { do base_c::call_foo with { comp == this.comp.b; }; "
            "do base_c::call_foo with { comp == this.comp.d; }; }")
    assert trace(_TWO % ("", acts)) == [
        "base_c::foo 1", "got 1", "der_c::foo 7", "got 8"] * 2


def test_inherited_body_calls_its_own_static():
    """``g`` runs in a ``der_c``, whose ``f`` shadows the base's."""
    src = """
import std_pkg::*;
component base_c {
  static function int f(int x) { return x + 1; }
  function int g() { return f(1); }
}
component der_c : base_c { static function int f(int x) { return x + 100; } }
component pss_top {
  der_c d;
  action T { exec body { message(LOW, "%d", comp.d.g()); } }
}
"""
    assert trace(src) == ["2"]
