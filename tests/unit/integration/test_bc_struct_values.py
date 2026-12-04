"""Struct values on bc (P1.3, design P1-D1).

A struct is laid out flat: one slot per scalar leaf, base struct's fields
first, by ``pss_lower.layout`` -- the same layout for an action attribute, a
local, a parameter and a return value. Before this, any struct in procedural
code was "DataTypeStruct is not supported", and a rand struct attribute was
solved as ONE 32-bit variable.

Also here: an attribute's declared initial value (``bit[4] g = 3;``) is
applied. Nothing applied it, so it read 0.
"""
import pytest
from pssparser.parser import ParseException

from zuspec.be.bc.lower.errors import LoweringError

from .test_activity_bc_runs import trace

_STRUCTS = """\
import std_pkg::*;
struct base_s { bit[4] b = 1; }
struct csr_s : base_s { bit[12] tot; bit[3] prio = 5; }
struct desc_s { csr_s csr; bit[32] adr = 0xa0; }
function desc_s build(bit[32] a) { desc_s d; d.adr = a; d.csr.tot = 12; return d; }
function void bump(desc_s d) { d.csr.tot = d.csr.tot + 1; }
component pss_top {
    action T {
        %s
        exec body { %s }
    }
}
"""


def _run(body: str, attrs: str = "", seed: int = 0):
    return trace(_STRUCTS % (attrs, body), seed=seed)


def test_a_local_takes_its_fields_initial_values():
    """8.3: base fields first; a field with no initializer is 0."""
    assert _run('desc_s d; message(NONE, "%u %u %u %u", '
                'd.csr.b, d.csr.tot, d.csr.prio, d.adr);') == ["1 0 5 160"]


def test_assignment_copies_deeply():
    assert _run('desc_s a; a.csr.tot = 7; desc_s d; d = a; d.csr.tot = 9; '
                'desc_s e = a; e.adr = 1; '
                'message(NONE, "%u %u %u %u", a.csr.tot, d.csr.tot, a.adr, e.adr);') \
        == ["7 9 160 1"]


def test_a_nested_struct_assigns_as_a_value():
    assert _run('desc_s a; csr_s c; c.tot = 3; a.csr = c; c.tot = 4; '
                'message(NONE, "%u %u", a.csr.tot, c.tot);') == ["3 4"]


@pytest.mark.parametrize("expr,want", [("f == a", "1"), ("f != a", "0")])
def test_equality_compares_every_field(expr, want):
    assert _run(f'desc_s a; desc_s f = a; bool r = {expr}; message(NONE, "%u", r);') \
        == [want]


def test_a_differing_nested_field_makes_them_unequal():
    assert _run('desc_s a; desc_s f = a; f.csr.b = 0; bool r = (f == a); '
                'message(NONE, "%u", r);') == ["0"]


def test_a_struct_parameter_is_the_callers_instance():
    """20.3.2: a struct parameter is a handle; the callee's write is seen."""
    assert _run('desc_s d; bump(d); bump(d); message(NONE, "%u", d.csr.tot);') \
        == ["2"]


def test_a_struct_is_returned_by_value():
    assert _run('desc_s r = build(0x80); desc_s r2 = r; r2.adr = 1; '
                'message(NONE, "%u %u %u %u", r.adr, r.csr.tot, r.csr.prio, r2.adr);') \
        == ["128 12 5 1"]


def test_a_call_result_is_a_struct_argument():
    assert _run('bump(build(1)); desc_s d = build(2); bump(d); '
                'message(NONE, "%u", d.csr.tot);') == ["13"]


def test_a_recursive_call_returns_a_struct():
    """A recursive callee is called, not inlined: it returns its struct the
    same way (3c)."""
    src = _STRUCTS.replace(
        "component pss_top {",
        "function desc_s deep(int n) { if (n == 0) { return build(7); }\n"
        "  desc_s d = deep(n - 1); d.csr.tot = d.csr.tot + 1; return d; }\n"
        "component pss_top {")
    assert trace(src % ("", 'desc_s r = deep(3); '
                        'message(NONE, "%u %u", r.adr, r.csr.tot);')) == ["7 15"]


def test_a_typedef_array_is_returned_by_value():
    src = _STRUCTS.replace(
        "component pss_top {",
        "typedef array<bit[8], 3> trio_t;\n"
        "function trio_t mk3(bit[8] v) { trio_t t; t[0] = v; t[1] = v + 1; "
        "t[2] = v + 2; return t; }\n"
        "component pss_top {")
    assert trace(src % ("", 'trio_t a = mk3(4); trio_t b = a; b[0] = 9; '
                        'message(NONE, "%u %u %u", a[0], a[2], b[0]);')) \
        == ["4 6 9"]


@pytest.mark.parametrize("c, want", [("true", ["7 12"]), ("false", ["9 3"])])
def test_a_conditional_of_structs_copies_the_chosen_arm(c, want):
    """8.4.3 (3d): the chosen arm is copied, so writing the result leaves
    the arm alone."""
    assert _run(f'bool c = {c}; desc_s a = build(7); desc_s b; b.adr = 9; '
                'b.csr.tot = 3; desc_s r = c ? a : b; r.csr.tot = 1; '
                'message(NONE, "%u %u", r.adr, c ? a.csr.tot : b.csr.tot);') \
        == want


@pytest.mark.parametrize("c, want", [("true", ["1 2 5"]), ("false", ["4 8 5"])])
def test_struct_literals_are_the_arms_of_a_conditional(c, want):
    """Each arm takes the type the conditional is assigned to (8.4.2), here
    also as a member of an enclosing literal."""
    assert _run(f'bool c = {c}; csr_s s; '
                's = c ? {.b = 1, .tot = 2} : {.b = 4, .tot = 5}; '
                'desc_s d = {.csr = c ? s : {.tot = 8}}; '
                'message(NONE, "%u %u %u", s.b, d.csr.tot, d.csr.prio);') \
        == want


# -- attributes ---------------------------------------------------------------

def test_an_attributes_initial_value_is_applied():
    """It read 0: no lowering applied a declared initial value."""
    assert _run('message(NONE, "%u", g);', attrs="bit[4] g = 3;") == ["3"]


def test_a_struct_attribute_takes_its_fields_initial_values():
    assert _run('message(NONE, "%u %u", d.csr.prio, d.adr);', attrs="desc_s d;") \
        == ["5 160"]


def test_a_struct_attribute_is_a_value():
    assert _run('desc_s l = d; l.adr = 2; d.csr = l.csr; '
                'message(NONE, "%u %u", d.adr, l.adr);', attrs="desc_s d;") \
        == ["160 2"]


def test_a_struct_field_initializer_reads_its_own_struct():
    """`b = a + 1` in the struct means the attribute's `a`, not the action's."""
    src = """\
import std_pkg::*;
struct s_t { bit[4] a = 2; bit[4] b = a + 1; }
component pss_top {
    action T { bit[4] a = 7; s_t s;
        exec body { message(NONE, "%u %u", s.b, a); } }
}
"""
    assert trace(src) == ["3 7"]


_RAND = """\
import std_pkg::*;
struct base_s { rand bit[4] b; constraint b < 5; }
struct s_t : base_s { rand bit[4] f; bit[4] g = 3; constraint f > b; }
component pss_top {
    action T { rand s_t s; rand bit[4] x; constraint s.f < x;
        exec body { message(NONE, "%u %u %u %u", s.b, s.f, s.g, x); } }
}
"""


def test_a_rand_struct_attribute_solves_each_leaf_under_its_types_constraints():
    """Its own and its base's constraints are in force, with `self` meaning
    the attribute; the action's constraint reaches into it."""
    seen = set()
    for seed in range(30):
        b, f, g, x = map(int, trace(_RAND, seed=seed)[0].split())
        assert b < 5 and f > b and f < x and g == 3
        seen.add((b, f, x))
    assert len(seen) > 5


# -- refusals -----------------------------------------------------------------

@pytest.mark.parametrize("body,exc,match", [
    # pssparser reports these two (PSS131, Table 10) before bc's own check.
    ('desc_s a; desc_s b; bool r = (a < b);', ParseException,
     "operator '<' takes numeric operands, not struct desc_s"),
    ('desc_s a; message(NONE, "%u", a);', LoweringError, "used where a scalar is needed"),
    ('desc_s a; int x = a + 1;', ParseException,
     r"operator '\+' takes numeric operands, not struct desc_s"),
])
def test_a_struct_where_a_scalar_is_needed_is_an_error(body, exc, match):
    with pytest.raises(exc, match=match):
        _run(body)


def test_a_non_constant_initializer_on_a_local_struct_is_refused():
    src = """\
import std_pkg::*;
struct s_t { bit[4] a = 2; bit[4] b = a + 1; }
component pss_top { action T { exec body { s_t s; message(NONE, "%u", s.b); } } }
"""
    with pytest.raises(LoweringError, match="not a constant"):
        trace(src)


def test_a_struct_exec_block_runs():
    """A struct attribute's post_solve runs with its action's (16.4.12);
    the order is pinned in test_struct_exec_blocks.py."""
    src = """\
import std_pkg::*;
struct s_t { rand bit[4] a; bit[4] b; constraint a == 2; exec post_solve { b = a + 1; } }
component pss_top { action T { rand s_t s; exec body { message(NONE, "%d", s.b); } } }
"""
    assert trace(src) == ["3"]


def test_a_derived_struct_is_its_base():
    """8.3, 20.3.2: a derived struct assigned to, or passed for, its base
    moves the base's fields only; the base's fields are its first leaves."""
    assert _run('csr_s c; c.b = 3; c.tot = 9; base_s b = c; base_s e; e = c; '
                'message(NONE, "%u %u", b.b, e.b);') == ["3 3"]


def test_a_derived_struct_attribute_is_its_base():
    assert _run('base_s b = ca; message(NONE, "%u", b.b);',
                attrs="csr_s ca;") == ["1"]


def test_a_struct_with_the_same_first_fields_is_not_its_base():
    """Leaves alone would match: bc asks the type's bases."""
    with pytest.raises(LoweringError, match="not assignment-compatible"):
        trace("struct a_s { bit[8] a; }\nstruct c_s { bit[8] a; bit[8] e; }\n"
              "component pss_top { action T { exec body { "
              "c_s c; a_s x; x = c; } } }\n")
