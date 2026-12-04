"""Rules that were accepted and ran a wrong scenario (plan 1t): each is now
refused at its line."""
import pathlib
import sys

_ROOT = pathlib.Path(__file__).resolve().parents[3]


def _lower(tmp_path, pss: str, action: str = "pss_top::A"):
    """(model, diagnostics text) of lowering ``action`` on bc."""
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    _outcome, detail, model = pssc_bc.lower([str(src)], action, diags)
    return model, (detail or "") + "".join(str(d) for d in diags)


def test_select_with_one_branch_is_refused(tmp_path):
    """ACT-CF.12, LRM 11.4.4.1: ``select`` takes two or more branches."""
    model, msg = _lower(tmp_path, """
component pss_top {
  action B { }
  action A {
    activity {
      select {
        do B;
      }
    }
  }
}
""")
    assert model is None, "expected a refusal"
    assert "select needs at least two branches" in msg, msg
    assert "t.pss:6:" in msg, msg


def test_select_with_two_branches_lowers(tmp_path):
    model, msg = _lower(tmp_path, """
component pss_top {
  action B { }
  action A {
    activity {
      select {
        do B;
        do B;
      }
    }
  }
}
""")
    assert model is not None, msg


def test_list_size_constraint_outside_foreach_is_refused(tmp_path):
    """DT-LIST.13a, LRM 7.9.3.4 Example 20: a ``rand list``'s ``size()`` may
    be constrained only inside a ``foreach`` over that list."""
    model, msg = _lower(tmp_path, """
component pss_top {
  action A {
    rand list<bit[8]> lst;
    exec pre_solve { repeat (8) { lst.push_back(0); } }
    constraint {
      lst.size() in [4..100];
    }
  }
}
""")
    assert model is None, "expected a refusal"
    assert "constraint on 'lst.size()' outside a foreach" in msg, msg
    assert "t.pss:7:" in msg, msg


def test_list_size_inside_foreach_lowers(tmp_path):
    """The same example's ``foreach`` form is legal: size() is invariant."""
    model, msg = _lower(tmp_path, """
component pss_top {
  list<bit[8]> sizes;
  action A {
    rand list<bit[8]> lst;
    rand bit[8] n;
    exec pre_solve { repeat (8) { lst.push_back(0); } }
    constraint {
      foreach (lst[i]) {
        lst[i] == i + lst.size();
      }
      n < comp.sizes.size() + 4;
    }
  }
}
""")
    assert model is not None, msg


def _run(model):
    """(ok, error) of one run of *model* on pyvm's solver."""
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.run import RunOpts, run
    r = run(model, None, None, 1, RunOpts(solve_backend=NativeBlobBackend(),
                                          out=lambda *a: None))
    return r.ok, str(r.error or "")


_LIST_ELEM = """
import std_pkg::*;
struct S { rand list<bit[8]> lst; }
component pss_top {
  action A {
    rand S a;
    rand bit[8] yy;
%s
    constraint { a.lst[0] == yy; }
  }
}
"""


def test_list_element_past_the_end_fails_the_solve(tmp_path):
    """RZ.4, LRM 13.4.2: a constraint on a list element that does not exist
    is an error at the solve, naming the list and the constraint's line."""
    model, msg = _lower(tmp_path, _LIST_ELEM % "")
    assert model is not None, msg
    ok, err = _run(model)
    assert not ok, "expected the solve to fail"
    assert "a.lst[0] is out of bounds: a.lst has 0 elements" in err, err
    assert "t.pss:9" in err, err


def test_list_element_that_exists_solves(tmp_path):
    model, msg = _lower(tmp_path, _LIST_ELEM
                        % "    exec pre_solve { a.lst.push_back(3); }")
    assert model is not None, msg
    ok, err = _run(model)
    assert ok, err


_BODY_ASSIGN = """
component pss_top {
  action A {
    bit[8] x;
    bit[8] y;
    rand bit[8] r;
    constraint y == x;
    constraint r < 10;
    exec body { %s }
  }
}
"""


def test_body_that_breaks_a_constraint_fails(tmp_path):
    """RZ.23, LRM 13.4.13: fields an exec body assigns are checked against
    the constraints after the body; a conflict is an error at its line."""
    model, msg = _lower(tmp_path, _BODY_ASSIGN % "y = x + 1;")
    assert model is not None, msg
    ok, err = _run(model)
    assert not ok, "expected the check after the body to fail"
    assert "after the body of" in err and "no longer hold" in err, err
    assert "t.pss:7" in err, err


def test_body_that_breaks_a_rand_constraint_fails(tmp_path):
    model, msg = _lower(tmp_path, _BODY_ASSIGN % "r = 20;")
    assert model is not None, msg
    ok, err = _run(model)
    assert not ok, "expected the check after the body to fail"
    assert "t.pss:8" in err, err


def test_body_that_keeps_the_constraints_runs(tmp_path):
    model, msg = _lower(tmp_path, _BODY_ASSIGN % "y = x; r = 3;")
    assert model is not None, msg
    assert _run(model) == (True, "")
