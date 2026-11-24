"""Fixed-size data arrays on bc (F6.1a).

A fixed-size array of plain data is laid out like a struct whose fields are
its indices (ir-core ``layout.value_leaves``): one slot per element leaf. An
element at a constant index is a scalar (or struct) place like a struct
field. This file is in ``act_sweep.GUARD``, so each run is also made on the C
engine and must print the same lines.
"""
import pytest

from zuspec.be.bc.interp.vm import VMError
from zuspec.be.bc.lower.errors import LoweringError, PssSemanticError

from .test_activity_bc_runs import trace

_SRC = """\
import std_pkg::*;
struct pt_s { bit[8] x; bit[8] y; }
component pss_top {
    action T {
        bit[8] a[4];
        pt_s ps[2];
        bit[4] m[2][3];
        exec body { %s }
    }
}
"""


def _run(body: str):
    return trace(_SRC % body)


def test_attribute_elements_are_separate_slots():
    assert _run('a[0] = 1; a[3] = 7; a[1] = a[0] + a[3]; '
                'message(NONE, "%d %d %d %d", a[0], a[1], a[2], a[3]);') == ["1 8 0 7"]


def test_a_local_array():
    assert _run('int b[3]; b[2] = -4; b[0] = b[2] * 2; '
                'message(NONE, "%d %d %d", b[0], b[1], b[2]);') == ["-8 0 -4"]


def test_struct_elements_and_their_fields():
    assert _run('ps[1].y = 9; ps[0].x = ps[1].y + 1; pt_s p = ps[1]; '
                'message(NONE, "%d %d %d", ps[0].x, ps[0].y, p.y);') == ["10 0 9"]


def test_two_dimensions():
    assert _run('m[1][2] = 5; m[0][2] = m[1][2] + 1; '
                'message(NONE, "%d %d %d", m[0][2], m[1][2], m[1][1]);') == ["6 5 0"]


def test_an_array_assignment_copies_every_element():
    assert _run('bit[8] b[4]; a[2] = 3; b = a; a[2] = 4; '
                'message(NONE, "%d %d", b[2], a[2]);') == ["3 4"]


def test_a_loop_unrolled_index_is_constant():
    assert _run('repeat (2) { a[1] = a[1] + 2; } message(NONE, "%d", a[1]);') == ["4"]


# A run-time index (F6.1b) is a dispatch, as on a component array: the
# access or store is lowered once per element and the matching copy runs.

def test_a_run_time_index_reads_and_writes():
    assert _run('int i = 2; a[i] = 5; a[i - 1] = a[i] + 1; '
                'message(NONE, "%d %d %d", a[1], a[2], a[i]);') == ["6 5 5"]


def test_a_run_time_index_in_two_dimensions_and_struct_fields():
    assert _run('int i = 1; int j = 2; m[i][j] = 3; ps[i].y = 4; m[0][j] = m[i][2] + ps[i].y; '
                'message(NONE, "%d %d %d", m[1][2], m[0][2], ps[1].y);') == ["3 7 4"]


def test_a_loop_fills_a_local_array():
    assert _run('int b[3]; int i = 0; repeat (3) { b[i] = i * 10; i += 1; } '
                'message(NONE, "%d %d %d", b[0], b[1], b[2]);') == ["0 10 20"]


def test_a_run_time_index_out_of_bounds_is_a_run_time_error():
    with pytest.raises(VMError, match=r"index out of bounds of array 'a' \[4\]"):
        _run('int i = 4; message(NONE, "%d", a[i]);')


def test_a_run_time_index_must_be_an_integer():
    with pytest.raises(PssSemanticError, match="an array index must be an integer"):
        _run('bool f = true; a[f] = 1;')


def test_array_literals_assign_every_element():
    # The literal is evaluated before any element is stored.
    assert _run('a = {1, 2, 3, 4}; a = {a[3], a[2], a[1], a[0]}; '
                'int b[2] = {a[0] + 1, 9}; m = {{1, 2, 3}, {4, 5, 6}}; '
                'ps = {ps[1], ps[0]}; '
                'message(NONE, "%d %d %d %d %d %d", a[0], a[3], b[0], b[1], '
                'm[1][0], m[0][2]);') == ["4 1 5 9 4 3"]


# foreach over a data array (F6.1b2) is unrolled: the index is a constant
# and the value iterator (read-only, 20.7.8 g) names the element.

def test_foreach_index_and_value_iterators():
    assert _run('a = {1, 2, 3, 4}; int t = 0; '
                'foreach (v : a[i]) { t += v * (i + 1); } '
                'foreach (a[k]) { a[k] = a[k] + 10; } foreach (e : a) { t += e; } '
                'message(NONE, "%d %d %d", t, a[0], a[3]);') == ["80 11 14"]


def test_foreach_over_rows_and_struct_elements():
    assert _run('m = {{1, 2, 3}, {4, 5, 6}}; ps[1].y = 7; int t = 0; '
                'foreach (r : m[i]) { foreach (x : r[j]) { t += x * (i + 1); } } '
                'foreach (p : ps) { t += p.y; } '
                'message(NONE, "%d", t);') == ["43"]


def test_foreach_break_and_continue():
    assert _run('a = {1, 2, 3, 4}; int t = 0; '
                'foreach (v : a) { if (v == 2) { continue; } if (v == 4) { break; } t += v; } '
                'message(NONE, "%d", t);') == ["4"]


# size() is a constant and sum() an `int` of every element (F6.1b3); `in`
# takes a value list, an array or a slice whose bounds may be known only at
# run time (a slice outside the array or with lo > hi holds nothing).

def test_size_and_sum():
    assert _run('a = {200, 100, 0, 1}; int b[2]; b = {-5, 2}; '
                'foreach (r : m) { message(NONE, "%d", r.size()); } '
                'message(NONE, "%d %d %d", a.size(), a.sum(), b.sum());') == \
        ["3", "3", "4 301 -3"]


def test_in_value_lists_arrays_and_slices():
    assert _run('a = {7, 8, 9, 10}; bit[2] x = 3; bit[2] y = 2; int t = 0; '
                'if ((x + y) in {4, 5}) { t += 1; } '
                'if (x in {1, 9}) { t += 10; } '
                'if (9 in a) { t += 100; } '
                'if (7 in a[1..3]) { t += 1000; } '
                'repeat (i : 5) { int l = i; int r = 3 - i; '
                '  if (9 in a[l..r]) { t += 10000; } if (10 in a[l..]) { t += 100000; } } '
                'message(NONE, "%d", t);') == ["420101"]


def test_component_array_initializers_and_literal_compare():
    src = """\
import std_pkg::*;
component pss_top {
    static const array<bit[8], 3> TBL = {5, 6, 7};
    array<array<bit[8], 2>, 2> g = {{1, 2}, {3, 4}};
    action T {
        exec body {
            int t = TBL[0] + TBL[2] * 10 + comp.g[1][0] * 100;
            if (comp.g[0] == {1, 2}) { t += 1000; }
            if ({5, 6, 8} != TBL) { t += 10000; }
            message(NONE, "%d", t);
        }
    }
}
"""
    assert trace(src) == ["11375"]


@pytest.mark.parametrize("body,match", [
    ('a = {1, 2};', "an array of 4 elements is assigned 2 values"),
    ('a[4] = 1;', "index 4 is out of bounds of an array of 4 elements"),
    ('int i = 1; pt_s p = ps[i];', "run-time index"),
])
def test_refused(body, match):
    with pytest.raises(LoweringError, match=match):
        _run(body)


def test_rand_array_elements_are_solved():
    src = """\
import std_pkg::*;
component pss_top {
    action T {
        rand bit[4] r[3];
        rand bit[4] q[2][2];
        constraint { r[0] == 2; r[1] == r[0] + 3; r[2] < 2; q[1][0] == r[1] + 1; }
        exec body { message(NONE, "%d %d %d %d", r[0], r[1], r[2] < 2, q[1][0]); }
    }
}
"""
    assert trace(src) == ["2 5 1 6"]


def _rand_trace(decls: str, fmt: str, args: str):
    return trace("""\
import std_pkg::*;
struct pr_s { rand bit[4] f; rand bit[4] g; }
component pss_top {
    action T {
        %s
        exec body { message(NONE, "%s", %s); }
    }
}
""" % (decls, fmt, args))


def test_constraint_foreach_is_unrolled_per_element():
    # Index form, a bound index in an expression and a guarded `r[i - 1]`:
    # the `if` is decided per copy, so the first copy never names r[-1].
    assert _rand_trace(
        "rand bit[4] r[4]; constraint { foreach (r[i]) {"
        " if (i > 0) { r[i] == r[i - 1] + 2; } else { r[i] == 1; } } }",
        "%d %d %d %d", "r[0], r[1], r[2], r[3]") == ["1 3 5 7"]


def test_unique_array_makes_its_elements_distinct():
    # Only `unique` forces r[3] to 0 and r[2] to 1; a scalar operand mixes in.
    assert _rand_trace(
        "rand bit[2] r[4]; rand bit[3] x; constraint { unique {r};"
        " r[0] == 3; r[1] == 2; r[2] != 0; unique {r, x}; x < 5; }",
        "%u %u %u %u %u", "r[0], r[1], r[2], r[3], x") == ["3 2 1 0 4"]


def test_unique_array_with_foreach_orders_a_permutation():
    assert _rand_trace(
        "rand bit[2] r[4]; constraint { unique {r};"
        " foreach (r[i]) { if (i < 3) { r[i] < r[i + 1]; } } }",
        "%u %u %u %u", "r[0], r[1], r[2], r[3]") == ["0 1 2 3"]


def test_constraint_foreach_value_iterator_struct_elements_and_rows():
    assert _rand_trace(
        "rand pr_s p[2]; rand bit[4] m[2][2]; constraint {"
        " foreach (e : p[k]) { e.g == 3; e.f == e.g + k; }"
        " foreach (row : m[i]) { foreach (v : row[j]) { v == i * 2 + j; } } }",
        "%d %d %d %d %d %d", "p[0].f, p[1].f, m[0][0], m[0][1], m[1][0], m[1][1]",
    ) == ["3 4 0 1 2 3"]


def test_constraint_foreach_over_a_non_random_array():
    assert _rand_trace(
        "bit[4] w[3]; rand bit[4] x;"
        " exec pre_solve { w[0] = 1; w[1] = 2; w[2] = 3; }"
        " constraint { foreach (w[i]) { x != w[i]; } x < 4; }",
        "%d", "x") == ["0"]
