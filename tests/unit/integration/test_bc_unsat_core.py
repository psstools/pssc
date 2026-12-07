"""An unsat solve names the constraints that conflict, by source line (F3.8)."""
from __future__ import annotations

import pytest

from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.interp.activation import ScopeUnsatError
from zuspec.be.bc.interp.solve_cache import SolveUnsatError

from .test_activity_bc_runs import _lower
from .test_bc_randomize import _SRC

pytestmark = pytest.mark.filterwarnings("ignore::UserWarning")


def _core_lines(src, root="pss_top::T"):
    model = _lower(src, root)
    with pytest.raises((SolveUnsatError, ScopeUnsatError)) as ei:
        run_model(model, seed=1, solve_backend=NativeBlobBackend(), out=lambda s: None)
    lines = [loc.line for loc in ei.value.core]
    assert "conflicting constraints:" in str(ei.value)
    assert all(":%d" % n in str(ei.value) for n in lines)
    return lines


def test_type_constraints_name_both_lines_and_not_the_unrelated_one():
    assert _core_lines("""\
component pss_top {
    action T {
        rand bit[4] x;
        rand bit[4] y;
        constraint { x > 5; }
        constraint { y < 9; }
        constraint c2 { x < 3; }
    }
}
""") == [5, 7]


def test_one_constraint_out_of_its_field_domain():
    assert _core_lines("""\
component pss_top {
    action T {
        rand bit[4] x;
        constraint { x > 20; }
    }
}
""") == [4]


def test_randomize_with_items_are_named():
    assert _core_lines(_SRC % ("", 'exec body {\n'
                                   '            bit[4] x;\n'
                                   '            randomize x with {\n'
                                   '                x > 5;\n'
                                   '                x < 3; };\n'
                                   '        }')) == [9, 10]


def test_with_item_against_the_struct_type_constraint():
    # _SRC line 3: struct S's `x < y`.
    assert _core_lines(_SRC % ("", 'exec body { S s; randomize s with { s.y == 0; }; }')) == [3, 6]


def test_with_item_against_a_pinned_local():
    assert _core_lines(_SRC % ("", 'exec body { bit[4] lim; bit[4] x; lim = 0;'
                                   ' randomize x with { x < lim; }; }')) == [6]


def test_soft_is_never_in_the_core():
    assert _core_lines("""\
component pss_top {
    action T {
        rand bit[4] x;
        constraint { soft x == 4; }
        constraint { x > 5; }
        constraint { x < 3; }
    }
}
""") == [5, 6]


def test_traversal_with_items_are_named():
    assert _core_lines("""\
component pss_top {
    action T { rand bit[4] x; }
    action E {
        activity {
            do T with {
                x > 5;
                x < 3; };
        }
    }
}
""", "pss_top::E") == [6, 7]


def test_traversal_with_item_against_the_type_constraint():
    assert _core_lines(_WITH_VS_TYPE, "pss_top::E") == [5, 9]


_WITH_VS_TYPE = """\
component pss_top {
    action T {
        rand bit[4] x;
        rand bit[4] y;
        constraint { x > 5; }
    }
    action E {
        activity {
            do T with { y == 1; x < 3; };
        }
    }
}
"""


def test_handle_constraints_across_actions_are_named():
    assert _core_lines(_HANDLES, "pss_top::E") == [7, 9]


_HANDLES = """\
component pss_top {
    action T { rand bit[4] x; }
    action E {
        T a;
        T b;
        activity { a; b; }
        constraint { a.x < b.x; }
        constraint { a.x > 0; }
        constraint { b.x < a.x; }
    }
}
"""


def _c_core_lines(src, root="pss_top::T"):
    """The C engine's unsat (F3.8c): the same lines, from its ``"solve"``
    index and pins, through pssc ``native.explain_unsat``."""
    from .act_sweep import run_c

    _, exc = run_c(_lower(src, root), 1, 0)
    assert exc is not None and any(w in str(exc).upper() for w in ("UNSAT", "SATISFY THE CONSTRAINTS")), exc
    assert "conflicting constraints:" in str(exc)
    return [loc.line for loc in exc.core]


def test_c_engine_names_an_actions_own_constraints():
    assert _c_core_lines("""\
component pss_top {
    action T {
        rand bit[4] x;
        rand bit[4] y;
        constraint { x > 5; }
        constraint { y < 9; }
        constraint c2 { x < 3; }
    }
}
""") == [5, 7]


def test_c_engine_names_randomize_with_items_and_pinned_locals():
    assert _c_core_lines(_SRC % ("", 'exec body {\n'
                                     '            bit[4] lim; bit[4] x; lim = 2;\n'
                                     '            randomize x with {\n'
                                     '                x > 5;\n'
                                     '                x < lim; };\n'
                                     '        }')) == [9, 10]


def test_c_engine_names_traversal_with_items():
    assert _c_core_lines(_WITH_VS_TYPE, "pss_top::E") == [5, 9]


def test_c_engine_names_handle_constraints_across_actions():
    assert _c_core_lines(_HANDLES, "pss_top::E") == [7, 9]
