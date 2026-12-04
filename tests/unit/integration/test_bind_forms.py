"""Bind forms on bc (LRM 12.3, 4k of the P4-P5 plan): which pool an action
in an element of a component array uses, end to end.

``mem[1..].*`` (LRM 3.0 Ex 114) runs to the array's top element; elements a
bind does not reach keep their own pool, and so their own producer. An
inferred producer then runs for the element its consumer runs in (the
pool table was once asked for the consumer's every instance plus the
producer's offset from one of them, a KeyError).
"""
import pytest

from .test_activity_bc_runs import trace

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_MEM = """
import std_pkg::*;
buffer d_b { rand bit[4] v; }
component mem_c {
    int id;
    pool d_b lp;
    bind lp *;
    action Q { output d_b o; exec body { print("Q %%d", comp.id); } }
    action A { input d_b i; exec body { print("A %%d", comp.id); } }
}
component pss_top {
    mem_c mem[4];
    pool d_b p;
    bind p {P.o, mem[%s].A.i};
    exec init_down { foreach (mem[k]) { mem[k].id = k; } }
    action P { output d_b o; exec body { print("P"); } }
    action T { activity { do mem_c::A; } }
}"""


def _runs(sel):
    return sorted({tuple(trace(_MEM % sel, seed=s)) for s in range(12)})


def test_an_open_range_binds_up_to_the_top_element():
    assert _runs("1..") == [("P", "A 1"), ("P", "A 2"), ("P", "A 3"),
                            ("Q 0", "A 0")]


def test_a_list_of_elements_binds_those_elements():
    assert _runs("0,3") == [("P", "A 0"), ("P", "A 3"),
                            ("Q 1", "A 1"), ("Q 2", "A 2")]


@pytest.mark.parametrize("dims", ["[3]", "[3][2]"])
def test_a_producer_is_inferred_in_a_component_array_element(dims):
    """`bind bp *` at the top; the consumer may run in any element, its
    producer in the same one."""
    src = """
import std_pkg::*;
buffer buf_b { rand bit[8] v; }
component codec_c {
    bit[8] id;
    action P { output buf_b o; constraint o.v == 7;
               exec body { message(NONE, "P%%d", comp.id); } }
    action C { input buf_b i;
               exec body { message(NONE, "C%%d v%%d", comp.id, i.v); } }
}
component pss_top {
    codec_c codecs%s;
    pool buf_b bp;
    bind bp *;
    action T { activity { do codec_c::C; } }
}""" % dims
    assert trace(src) == ["P0", "C0 v7"]


_EX116 = """
import std_pkg::*;
state power_state_s { rand bit[4] v; }
component graphics_c {
    pool power_state_s power_state_var;
    bind power_state_var *;
}
component pss_top {
    graphics_c gfx[2];
    action observe_same_power_state_a {
        input power_state_s gfx_state[2];
        exec body { print("O %%d %%d", gfx_state[0].v, gfx_state[1].v); }
    }
    bind gfx[0].power_state_var observe_same_power_state_a.gfx_state[0];
    bind gfx[1].power_state_var observe_same_power_state_a.gfx_state[1];
%s
}"""


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_each_element_of_a_state_array_reads_its_own_pool(seed):
    """LRM Ex 116 (POOL.9, FLOW.12, 4k2c): element k reads the current
    object of gfx[k]'s pool, written there by W0 or W1."""
    out = trace(_EX116 % """
    action W0 { output power_state_s o; constraint o.v == 3; }
    action W1 { output power_state_s o; constraint o.v == 9; }
    bind gfx[0].power_state_var W0.o;
    bind gfx[1].power_state_var W1.o;
    action T { activity { do W1; do W0; do observe_same_power_state_a; } }""",
                seed=seed)
    assert out == ["O 3 9"]


def test_each_element_of_a_state_output_array_writes_its_own_pool():
    out = trace(_EX116 % """
    action W { output power_state_s o[2]; constraint o[0].v == 4; constraint o[1].v == 11; }
    bind gfx[0].power_state_var W.o[0];
    bind gfx[1].power_state_var W.o[1];
    action T { activity { do W; do observe_same_power_state_a; } }""")
    assert out == ["O 4 11"]


def test_two_elements_bound_to_one_state_pool_are_refused_located():
    """9.3.4: binding both elements to one pool is an error."""
    from zuspec.ir.core.xf.validate import UnsupportedConstructError
    src = _EX116.replace("gfx[1].power_state_var observe", "gfx[0].power_state_var observe")
    with pytest.raises(UnsupportedConstructError, match="two elements are bound") as ei:
        trace(src % """
    action T { activity { do observe_same_power_state_a; } }""")
    assert getattr(ei.value, "loc", None) is not None


def test_each_element_of_a_state_array_reads_its_pools_initial_object():
    """Ex 116 as written: no writer, so each element reads an initial object."""
    out = trace(_EX116 % """
    action T { activity { do observe_same_power_state_a; } }""")
    assert len(out) == 1 and out[0].startswith("O ")


def _one_pool(kind, body):
    return """
import std_pkg::*;
%s s_t { rand bit[4] v; }
component pss_top {
    pool s_t sp;
    bind sp *;
%s
}""" % (kind, body)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_one_element_state_input_array_reads_the_current_object(seed):
    """4k2b (FLOW.12): each element of a state array is a reference of its
    own (more than one element needs a pool each: 4k2c)."""
    out = trace(_one_pool("state", """
    action P { output s_t o; exec body { print("P %d", o.v); } }
    action A { input s_t x[1]; exec body { print("A %d", x[0].v); } }
    action T { activity { do P; do A; } }"""), seed=seed)
    assert out == [out[0], "A " + out[0].split()[1]]


def test_a_one_element_state_array_reads_and_writes_the_pool():
    out = trace(_one_pool("state", """
    action W { output s_t x[1]; constraint x[0].v == 5; }
    action A { input s_t x[1]; exec body { print("A %d %d", x[0].v, x[0].initial); } }
    action T { activity { do A; do W; do A; } }"""))
    assert out[1] == "A 5 0" and out[0].endswith(" 1")


@pytest.mark.parametrize("seed", [1, 2])
def test_each_element_of_a_buffer_output_array_may_be_picked(seed):
    """4k2b: `output s_t o[2]` writes two objects; later inputs pick them."""
    out = trace(_one_pool("buffer", """
    action P { output s_t o[2]; exec body { print("P %d %d", o[0].v, o[1].v); } }
    action A { input s_t a; exec body { print("A %d", a.v); } }
    action T { activity { do P; do A; do A; } }"""), seed=seed)
    written = out[0].split()[1:]
    assert sorted(o.split()[1] for o in out[1:]) == sorted(written)


def test_a_one_element_buffer_input_array_picks_its_object():
    out = trace(_one_pool("buffer", """
    action P { output s_t o; exec body { print("P %d", o.v); } }
    action A { input s_t x[1]; exec body { print("A %d", x[0].v); } }
    action T { activity { do P; do A; } }"""))
    assert out[1] == "A " + out[0].split()[1]


_TWO_PRODUCERS = """
    action P1 { output s_t o; constraint o.v == 1; }
    action P2 { output s_t o; constraint o.v == 2; }
    %s
    action T { activity { do P1; do P2; do A; } }"""


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("decl,refs", [
    ("input s_t x[2];", ("x[0]", "x[1]")),
    ("input s_t a; input s_t b;", ("a", "b")),
], ids=["array", "two-inputs"])
def test_an_action_picks_several_buffer_objects(decl, refs, seed):
    """4k2b2a (FLOW.10, FLOW.12): each buffer input picks an object of its
    own when there are enough."""
    out = trace(_one_pool("buffer", _TWO_PRODUCERS % (
        'action A { %s exec body { print("A %%d %%d", %s.v, %s.v); } }' % (
            (decl,) + refs))), seed=seed)
    assert out[-1] in ("A 1 2", "A 2 1")


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_constraint_across_picked_inputs_chooses_their_objects(seed):
    out = trace(_one_pool("buffer", _TWO_PRODUCERS % """action A {
        input s_t x[2]; constraint x[0].v > x[1].v;
        exec body { print("A %d %d", x[0].v, x[1].v); } }"""), seed=seed)
    assert out[-1] == "A 2 1"


def test_two_inputs_may_read_one_buffer_object():
    """A buffer object may have many consumers: with one object output,
    both inputs read it."""
    out = trace(_one_pool("buffer", """
    action P { output s_t o; constraint o.v == 7; }
    action A { input s_t x[2]; exec body { print("A %d %d", x[0].v, x[1].v); } }
    action T { activity { do P; do A; } }"""))
    assert out[-1] == "A 7 7"


_P = 'action P { output s_t o; exec body { print("P %d", o.v); } }'


@pytest.mark.parametrize("n", [1, 2])
def test_a_producer_is_inferred_for_a_buffer_input_array(n):
    """4k2b2b (FLOW.10): nothing output an object: a producer is inferred,
    and every element may read it."""
    out = trace(_one_pool("buffer", _P + """
    action A { input s_t x[%d]; exec body { print("A %%d", x[%d].v); } }
    action T { activity { do A; } }""" % (n, n - 1)))
    assert out == ["P " + out[-1].split()[1], out[-1]]


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("decl,refs", [
    ("input s_t x[2];", ("x[0]", "x[1]")),
    ("input s_t a; input s_t b;", ("a", "b")),
], ids=["array", "two-inputs"])
def test_inputs_whose_values_differ_infer_a_producer_each(decl, refs, seed):
    out = trace(_one_pool("buffer", _P + """
    action A { %s constraint %s.v != %s.v;
        exec body { print("A %%d %%d", %s.v, %s.v); } }
    action T { activity { do A; } }""" % ((decl,) + refs + refs)), seed=seed)
    assert len(out) == 3
    a = out[-1].split()[1:]
    assert a[0] != a[1] and sorted(a) == sorted(o.split()[1] for o in out[:2])


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_pinned_element_gets_a_producer_of_its_own(seed):
    out = trace(_one_pool("buffer", _P + """
    action A { input s_t x[2]; constraint x[1].v == 5;
        exec body { print("A %d %d", x[0].v, x[1].v); } }
    action T { activity { do A; } }"""), seed=seed)
    assert out[-1].endswith(" 5") and "P 5" in out[:-1]


def test_an_element_no_output_fits_infers_a_producer():
    """x[0] picks Q's object; x[1] needs another value: P is inferred."""
    out = trace(_one_pool("buffer", _P + """
    action A { input s_t x[2]; constraint x[0].v == 3; constraint x[1].v == 9;
        exec body { print("A %d %d", x[0].v, x[1].v); } }
    action Q { output s_t o; constraint o.v == 3; }
    action T { activity { do Q; do A; } }"""))
    assert out == ["P 9", "A 3 9"]


def test_a_state_array_on_one_pool_is_refused_located():
    """9.3.4: each element of a state array needs a pool of its own."""
    from zuspec.ir.core.xf.validate import UnsupportedConstructError
    for kind in ("input", "output"):
        with pytest.raises(UnsupportedConstructError, match="state reference array 'x'") as ei:
            trace(_one_pool("state", """
    action A { %s s_t x[2]; }
    action T { activity { do A; } }""" % kind))
        assert getattr(ei.value, "loc", None) is not None


_TWO_P = """
    action P { output s_t o; exec body { print("P %d", o.v); } }
    action A { input s_t x[2]; exec body { print("A %d %d", x[0].v, x[1].v); } }
    action T { P p1; P p2; A a; activity { p1; p2; a; bind a.x[1] p1.o; } }"""


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_bind_names_one_element_of_an_input_array(seed):
    """4k3 (FLOW.11, LRM 3.0 Ex 108): `bind a.x[1] p1.o` makes that
    element p1's object; the other element still picks one."""
    out = trace(_one_pool("buffer", _TWO_P), seed=seed)
    p1, p2 = (o.split()[1] for o in out[:2])
    x0, x1 = out[2].split()[1:]
    assert x1 == p1 and x0 in (p1, p2)


@pytest.mark.parametrize("seed", [1, 2, 3])
def test_a_bind_names_one_element_of_an_output_array(seed):
    out = trace(_one_pool("buffer", """
    action P { output s_t o[3]; exec body { print("P %d %d %d", o[0].v, o[1].v, o[2].v); } }
    action A { input s_t i; exec body { print("A %d", i.v); } }
    action T { P p; A a; activity { p; a; bind a.i p.o[2]; } }"""), seed=seed)
    assert out[1] == "A " + out[0].split()[3]


@pytest.mark.parametrize("seed", [1, 2])
def test_binds_may_cross_the_elements_of_two_arrays(seed):
    out = trace(_one_pool("buffer", """
    action P { output s_t o[2]; exec body { print("P %d %d", o[0].v, o[1].v); } }
    action A { input s_t x[2]; exec body { print("A %d %d", x[0].v, x[1].v); } }
    action T { P p; A a; activity { p; a; bind a.x[0] p.o[1]; bind a.x[1] p.o[0]; } }"""),
        seed=seed)
    o = out[0].split()[1:]
    assert out[1] == "A %s %s" % (o[1], o[0])


def test_a_bound_element_that_cannot_hold_is_a_conflict():
    """Ex 108's `// conflict`: the bound output element is 3, the input
    element must be below 3."""
    from zuspec.be.bc.interp.activation import ScopeUnsatError
    with pytest.raises(ScopeUnsatError, match=r"a\.x\.1\.v == p\.o\.0\.v"):
        trace(_one_pool("buffer", """
    action P { output s_t o[3]; constraint o[0].v == 3; }
    action A { input s_t x[2]; }
    action T { P p; A a; activity { p; a with { x[1].v < 3; }; bind a.x[1] p.o[0]; } }"""))


def test_a_bind_of_a_whole_array_is_refused_located():
    from zuspec.ir.core.xf.validate import UnsupportedConstructError
    with pytest.raises(UnsupportedConstructError, match="bind operands") as ei:
        trace(_one_pool("buffer", """
    action P { output s_t o[2]; }
    action A { input s_t x[2]; }
    action T { P p; A a; activity { p; a; bind a.x p.o; } }"""))
    assert getattr(ei.value, "loc", None) is not None


# -- 4k4 (ACT-BIND.4): a compound's input passed on to its child's ----------------

_CC = """
    action P { output s_t o; exec body { print("P %d", o.v); } }
    action C { input s_t i; constraint i.v > 9; exec body { print("C %d", i.v); } }
    action CC { input s_t i; C c; activity { c; bind i c.i; } }
"""


@pytest.mark.parametrize("seed", [1, 2, 3])
@pytest.mark.parametrize("activity", [
    "do P; do CC;",
    "do CC;",
    "P p; CC cc; activity { p; cc; bind p.o cc.i; }",
], ids=["picked", "inferred", "bound"])
def test_a_compounds_input_passes_on_to_its_childs(activity, seed):
    """`bind i c.i` does not bind the compound's own input: its context
    still picks, infers or binds it, and the child's constraint is
    lookahead for the producer (it once read a free object)."""
    t = ("action T { %s }" % activity) if "activity" in activity \
        else ("action T { activity { %s } }" % activity)
    out = trace(_one_pool("buffer", _CC + t), seed=seed)
    assert len(out) == 2 and out[0].startswith("P ")
    assert out[1] == "C " + out[0].split()[1] and int(out[0].split()[1]) > 9


@pytest.mark.parametrize("seed", [1, 2])
def test_a_compounds_input_reaches_two_children(seed):
    out = trace(_one_pool("buffer", _CC + """
    action CC2 { input s_t i; constraint i.v < 13; C a; C b;
                 activity { a; b; bind i a.i; bind i b.i; } }
    action T { activity { do P; do CC2; } }"""), seed=seed)
    v = out[0].split()[1]
    assert out[1:] == ["C " + v, "C " + v] and 9 < int(v) < 13


def test_a_compounds_state_input_passes_on_to_its_childs():
    out = trace(_one_pool("state", """
    action W { output s_t o; constraint o.v == 6; }
    action R { input s_t i; exec body { print("R %d", i.v); } }
    action RR { input s_t i; R r; activity { r; bind i r.i; } }
    action T { activity { do W; do RR; } }"""))
    assert out == ["R 6"]
