"""Procedural ``randomize x with {...}`` on bc (plan F3.7a/b): locals, struct
locals, action fields and locals inside functions are solved in place by the
Python VM, with the struct's type constraints and the ``with`` block. Values the
``with`` block reads (locals, fields, component fields) are pinned inputs.
"""
import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.solve_cache import SolveUnsatError

from .test_activity_bc_runs import _lower

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")

_SRC = """\
import std_pkg::*;
component pss_top {
    struct S { rand bit[4] x; rand bit[4] y; constraint { x < y; } }
    %s
    action T {
        %s
    }
}
"""


def _runs(t, top="", seeds=range(20)):
    """Per seed, the values printed in one run, in order."""
    model = _lower(_SRC % (top, t))
    out = []
    for seed in seeds:
        lines = []
        run_model(model, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        out.append(tuple(int(v) for ln in lines for v in ln.split()))
    return out


def test_local_with_range():
    runs = _runs('exec body { bit[4] x; randomize x with { x > 3; x < 6; };'
                 ' message(NONE, "%u", x); }')
    assert {r[0] for r in runs} == {4, 5}


def test_local_without_with_varies():
    runs = _runs('exec body { bit[4] x; randomize x; message(NONE, "%u", x); }')
    assert len({r[0] for r in runs}) > 3


def test_struct_local_keeps_type_constraint():
    runs = _runs('exec body { S s; randomize s with { s.x > 10; };'
                 ' message(NONE, "%u %u", s.x, s.y); }')
    for x, y in runs:
        assert 10 < x < y
    assert len(set(runs)) > 1


def test_action_field():
    runs = _runs('bit[4] f; exec body { randomize f with { f == 7; };'
                 ' message(NONE, "%u", f); }')
    assert set(runs) == {(7,)}


def test_in_function():
    runs = _runs('exec body { message(NONE, "%u", pick()); }',
                 top='function bit[4] pick() { bit[4] x;'
                     ' randomize x with { x > 3; x < 6; }; return x; }')
    assert {r[0] for r in runs} == {4, 5}


def test_multi_target():
    runs = _runs('exec body { bit[4] a; bit[4] b;'
                 ' randomize a, b with { a + b == 10; a > b; };'
                 ' message(NONE, "%u %u", a, b); }')
    for a, b in runs:
        assert a + b == 10 and a > b
    assert len(set(runs)) > 1


def test_soft_in_with():
    assert set(_runs('exec body { bit[4] x; randomize x with { soft x == 9; };'
                     ' message(NONE, "%u", x); }')) == {(9,)}
    # A hard constraint overrides the soft one.
    runs = _runs('exec body { bit[4] x; randomize x with { soft x == 9; x < 5; };'
                 ' message(NONE, "%u", x); }')
    assert all(r[0] < 5 for r in runs)


def test_unsat_names_the_randomize_line():
    model = _lower(_SRC % ("", 'exec body {\n'
                                '            bit[4] x;\n'
                                '            randomize x with { x > 5; x < 3; };\n'
                                '        }'))
    with pytest.raises(SolveUnsatError) as ei:
        run_model(model, seed=1, solve_backend=NativeBlobBackend(), out=lambda s: None)
    assert "randomize" in str(ei.value)
    # _SRC line 6 holds "exec body {"; the randomize is two lines further.
    assert ei.value.prov.line == 8


def test_with_reads_a_local():
    # A value the constraints read is pinned into the solve (F3.7b).
    runs = _runs('exec body { bit[4] lim; bit[4] x; lim = 3;'
                 ' randomize x with { x < lim; }; message(NONE, "%u", x); }')
    assert {r[0] for r in runs} == {0, 1, 2}


def test_with_reads_the_loop_index():
    runs = _runs('exec body { bit[4] v; repeat (i:3) {'
                 ' randomize v with { v > i; v < i + 3; }; message(NONE, "%u", v); } }')
    for r in runs:
        assert all(k < r[k] < k + 3 for k in range(3))
    assert len(set(runs)) > 1


def test_with_reads_a_function_parameter():
    runs = _runs('exec body { message(NONE, "%u", above(13)); }',
                 top='function bit[4] above(bit[4] lo) { bit[4] x;'
                     ' randomize x with { x > lo; }; return x; }')
    assert {r[0] for r in runs} == {14, 15}


def test_with_reads_an_action_field():
    runs = _runs('rand bit[4] lo; constraint { lo == 12; }'
                 ' exec body { bit[4] x; randomize x with { x > lo; };'
                 ' message(NONE, "%u", x); }')
    assert {r[0] for r in runs} == {13, 14, 15}


def test_with_reads_a_component_field():
    runs = _runs('exec body { bit[4] x; randomize x with { x == comp.lim + 1; };'
                 ' message(NONE, "%u", x); }',
                 top='bit[4] lim; exec init_down { lim = 5; }')
    assert set(runs) == {(6,)}


def test_with_reads_a_struct_local_that_is_not_a_target():
    runs = _runs('exec body { S t; bit[4] x; t.x = 2; t.y = 4;'
                 ' randomize x with { x > t.x; x < t.y; }; message(NONE, "%u", x); }')
    assert set(runs) == {(3,)}


def test_pinned_value_out_of_reach_is_unsat():
    with pytest.raises(SolveUnsatError):
        _runs('exec body { bit[4] lim; bit[4] x; lim = 0;'
              ' randomize x with { x < lim; }; }', seeds=[0])


def test_struct_non_rand_field_is_kept_and_read():
    # 21.3.1: randomize changes only rand fields; a type constraint reads the rest.
    runs = _runs('exec body { L s; s.lim = 3; randomize s;'
                 ' message(NONE, "%u %u", s.lim, s.v); }',
                 top='struct L { bit[4] lim; rand bit[4] v; constraint { v < lim; } }')
    assert {r[0] for r in runs} == {3}
    assert {r[1] for r in runs} == {0, 1, 2}


# (action body, component extras): each runs on the C engine (F3.7c) with the
# Python VM's values, through the image bytes.
_C_CASES = {
    "local": ('exec body { bit[4] x; randomize x with { x > 3; x < 6; };'
              ' message(NONE, "%u", x); }', ""),
    "no_with": ('exec body { bit[4] x; randomize x; message(NONE, "%u", x); }', ""),
    "struct": ('exec body { S s; randomize s with { s.x > 10; };'
               ' message(NONE, "%u %u", s.x, s.y); }', ""),
    "field": ('bit[4] f; exec body { randomize f with { f == 7; };'
              ' message(NONE, "%u", f); }', ""),
    "function": ('exec body { message(NONE, "%u", above(13)); }',
                 'function bit[4] above(bit[4] lo) { bit[4] x;'
                 ' randomize x with { x > lo; }; return x; }'),
    "multi": ('exec body { bit[4] a; bit[4] b;'
              ' randomize a, b with { a + b == 10; a > b; };'
              ' message(NONE, "%u %u", a, b); }', ""),
    "soft": ('exec body { bit[4] x; randomize x with { soft x == 9; x < 5; };'
             ' message(NONE, "%u", x); }', ""),
    "loop": ('exec body { bit[4] v; repeat (i:3) {'
             ' randomize v with { v > i; v < i + 3; }; message(NONE, "%u", v); } }', ""),
    "comp": ('exec body { bit[4] x; randomize x with { x == comp.lim + 1; };'
             ' message(NONE, "%u", x); }', 'bit[4] lim; exec init_down { lim = 5; }'),
    "non_rand": ('exec body { L s; s.lim = 3; randomize s;'
                 ' message(NONE, "%u %u", s.lim, s.v); }',
                 'struct L { bit[4] lim; rand bit[4] v; constraint { v < lim; } }'),
}


@pytest.mark.parametrize("case", sorted(_C_CASES))
def test_c_engine_matches(case):
    from zuspec.be.bc.model import ZbcModel

    from .act_sweep import run_c

    t, top = _C_CASES[case]
    seeds = range(6)
    runs = _runs(t, top, seeds=seeds)
    back = ZbcModel.from_bytes(_lower(_SRC % (top, t)).to_bytes())
    assert any(p.procedural for p in back.problems)
    for seed in seeds:
        lines, exc = run_c(back, seed, 0)
        assert exc is None
        assert tuple(int(v) for ln in lines for v in ln.split()) == runs[seed]
        py = []
        run_model(back, seed=seed, solve_backend=NativeBlobBackend(), out=py.append)
        assert tuple(int(v) for ln in py for v in ln.split()) == runs[seed]


def test_c_engine_unsat():
    from .act_sweep import run_c

    model = _lower(_SRC % ("", 'exec body { bit[4] lim; bit[4] x; lim = 0;'
                                ' randomize x with { x < lim; }; }'))
    _, exc = run_c(model, 0, 0)
    assert exc is not None and "UNSAT" in str(exc).upper()
