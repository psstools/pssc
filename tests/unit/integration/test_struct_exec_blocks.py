"""Solve-time exec blocks of structs and flow objects on bc (LRM 16.4.12).

A struct attribute's ``pre_solve``/``post_solve`` run with its action's, top
down: the action's block, then each attribute's in field order, a nested
struct's after its container's (16.4.12 a, e). A flow object's run once,
with the action that outputs it (c). A resource object's stay refused.
"""
import pytest

from zuspec.ir.core.xf.validate import UnsupportedConstructError

from .test_activity_bc_runs import trace


_S = """\
import std_pkg::*;
struct s1_t {
    bit[6] init_val;
    rand bit[6] rand_val;
    bit[6] exp_val;
    exec pre_solve { init_val = 20; message(NONE, "pre S1"); }
    constraint rand_val_c { rand_val <= init_val + 10; rand_val > init_val; }
    exec post_solve { exp_val = rand_val + 1; message(NONE, "post S1"); }
}
struct s2_t {
    bit[6] init_val;
    rand bit[6] rand_val;
    rand s1_t s1_1, s1_2;
    exec pre_solve { init_val = 40; message(NONE, "pre S2"); }
    constraint rand_val_c { rand_val > init_val; }
    exec post_solve { message(NONE, "post S2"); }
}
"""


def test_struct_solve_execs_run_top_down():
    """Ex 158: the container's block, then its fields' (both blocks)."""
    src = _S + """\
component pss_top { action T {
    rand s2_t s;
    exec pre_solve { message(NONE, "pre T"); }
    exec post_solve { message(NONE, "post T"); }
    exec body { }
} }
"""
    assert trace(src) == ["pre T", "pre S2", "pre S1", "pre S1",
                          "post T", "post S2", "post S1", "post S1"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_pre_solve_sets_what_the_solver_reads(seed):
    """A value pre_solve sets bounds the solve; post_solve reads the result."""
    src = _S + """\
component pss_top { action T {
    rand s2_t s;
    exec body {
        message(NONE, "%d %d %d", s.rand_val > 40, s.s1_1.rand_val > 20,
                s.s1_2.exp_val == s.s1_2.rand_val + 1);
        message(NONE, "%d %d", s.s1_1.rand_val <= 30, s.s1_1.init_val);
    }
} }
"""
    out = [ln for ln in trace(src, seed=seed) if not ln.startswith(("pre", "post"))]
    assert out == ["1 1 1", "1 20"]


def test_a_non_rand_struct_attribute_runs_its_blocks():
    """Ex 150: a non-rand struct is in scope of the solve too."""
    src = """\
import std_pkg::*;
struct s_t { bit[4] a; exec pre_solve { a = 3; } exec post_solve { a = a + 1; } }
component pss_top { action T { s_t s; exec body { message(NONE, "%d", s.a); } } }
"""
    assert trace(src) == ["4"]


def test_a_derived_struct_runs_its_bases_block():
    src = """\
import std_pkg::*;
struct b_t { bit[4] a; exec pre_solve { a = 5; } }
struct d_t : b_t { bit[4] b; exec post_solve { b = a + 2; } }
component pss_top { action T { d_t s; exec body { message(NONE, "%d %d", s.a, s.b); } } }
"""
    assert trace(src) == ["5 7"]


def test_a_buffers_post_solve_runs_once_with_its_producer():
    """16.4.12 c: after the producer's block, before the consumer's."""
    src = """\
import std_pkg::*;
buffer b_t {
    rand bit[4] x;
    bit[4] y;
    constraint x == 5;
    exec post_solve { y = x + 1; message(NONE, "post buf"); }
}
component pss_top {
    pool b_t bp; bind bp *;
    action P { output b_t o; exec post_solve { message(NONE, "post P"); } }
    action C { input b_t i;
        exec post_solve { message(NONE, "post C"); }
        exec body { message(NONE, "y=%d", i.y); } }
    action T { P p; C c; activity { p; c; bind p.o c.i; } }
}
"""
    out = trace(src)
    assert out.count("post buf") == 1
    assert out.index("post P") < out.index("post buf") < out.index("post C")
    assert out[-1] == "y=6"


def test_a_resources_solve_exec_is_refused():
    src = """\
import std_pkg::*;
resource r_t { bit[4] a; exec pre_solve { a = 1; } }
component pss_top {
    pool[2] r_t rp; bind rp *;
    action T { lock r_t r; exec body { } }
}
"""
    with pytest.raises(UnsupportedConstructError,
                       match="exec pre_solve of resource 'r_t'.*not supported yet"):
        trace(src)


def test_randomize_runs_its_struct_targets_blocks():
    """Ex 150 (16.4.6.1): procedural randomization runs the solve-time
    blocks of the structs it randomizes, the non-rand ``f2`` included."""
    src = """\
import std_pkg::*;
struct S1 { rand bit[8] a, b;
    exec pre_solve { message(NONE, "Pre S1"); }
    exec post_solve { message(NONE, "Post S1"); } }
struct S2 { rand S1 f1; S1 f2; constraint f1.a < f2.a;
    exec pre_solve { message(NONE, "Pre S2"); }
    exec post_solve { message(NONE, "Post S2"); } }
component pss_top { action T { exec post_solve {
    S2 v1; bit[4] v2;
    v1.f2.a = 100;
    randomize v1, v2 with { v1.f1.a < v2; }
    message(NONE, "%d", v1.f1.a < v2);
} } }
"""
    assert trace(src) == ["Pre S2", "Pre S1", "Pre S1",
                          "Post S2", "Post S1", "Post S1", "1"]


@pytest.mark.parametrize("seed", [0, 1, 2])
def test_randomize_reads_what_pre_solve_sets(seed):
    src = """\
import std_pkg::*;
struct s_t { bit[4] lo; rand bit[4] v; constraint v > lo;
    exec pre_solve { lo = 13; } exec post_solve { lo = 0; } }
component pss_top { action T { exec body {
    s_t s; randomize s; message(NONE, "%d %d", s.v > 13, s.lo);
} } }
"""
    assert trace(src, seed=seed) == ["1 0"]
