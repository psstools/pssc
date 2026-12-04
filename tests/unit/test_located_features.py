"""Every failure is located (plan 2a): a model bc cannot take is refused with
``file:line:col:`` on each error line, never with a bare message or a crash.
One small model per feature row; a row a later item implements moves to
``RUNS``, where the model must lower and run."""
import pathlib
import re
import sys

import pytest

_ROOT = pathlib.Path(__file__).resolve().parents[2]

#: the matrix's form of a located error line (tests/progseq/matrix/_matrix.py)
LOCATED = re.compile(r"\S+:\d+:\d+: |line \d+: ")

REFUSED = {
    # TPL.5 / TPL.9, LRM 10.3: a generic action is never specialized, so its
    # parameters would reach the body unbound; refused at its declaration
    "TPL.5-action": ("""
import std_pkg::*;
component pss_top {
  action gen_a<type T> {
    rand T x;
    exec body { message(LOW, "%d", x); }
  }
  action A { activity { do gen_a<bit[4]>; } }
}""", 4),
    # TPL.9: a component specialized by values alone stays the template, so
    # a value parameter read in its body is unresolved
    "TPL.9-component": ("""
import std_pkg::*;
component sub_c<int W = 3> {
  function int w() { return W; }
  action B { exec body { message(LOW, "%d", comp.w()); } }
}
component pss_top {
  sub_c<5> s;
  action A { activity { do sub_c<5>::B; } }
}""", 4),
    "TPL.9-action": ("""
import std_pkg::*;
component pss_top {
  action gen_a<int W = 3> {
    rand bit[W] x;
    exec body { message(LOW, "%d", W); }
  }
  action A { activity { do gen_a<4>; } }
}""", 4),
    # ST-SUPER.1c, LRM 20.1.4.2: bc runs a block holding `super;` as parts
    # split there; a `return;` in it, or a local declared before the
    # `super;`, would have to reach across the split
    "ST-SUPER.1c-return": ("""
import std_pkg::*;
component base_c { exec init_down { message(LOW, "b"); } }
component der_c : base_c {
  exec init_down { super; if (1 > 0) { return; } message(LOW, "d"); }
}
component pss_top {
  der_c d;
  action A { exec body { message(LOW, "a"); } }
}""", 5),
    "ST-SUPER.1c-local": ("""
import std_pkg::*;
component base_c { exec init_up { message(LOW, "b"); } }
component der_c : base_c {
  exec init_up {
    int x = 1;
    super;
    message(LOW, "%d", x);
  }
}
component pss_top {
  der_c d;
  action A { exec body { message(LOW, "a"); } }
}""", 6),
    # EX-CON.3, LRM 8.5.1: `**` with a rand exponent (a constant one runs)
    "EX-CON.3-var": ("""
component pss_top {
  action A {
    rand bit[8] a; rand bit[3] b;
    constraint { a == 2 ** b; }
  }
}""", 5),
    # EX-CON.7, LRM 8.5.9: a slice of a list (slices of arrays run)
    "EX-CON.7-list": ("""
component pss_top {
  action A {
    rand bit[8] v;
    list<bit[8]> l;
    constraint { v in l[0..2]; }
  }
}""", 6),
    # EX-CON.9, LRM 8.5.6: a reduction operator in a constraint
    "EX-CON.9": ("""
component pss_top {
  action A {
    rand bit[8] v;
    constraint { |v == 1; }
  }
}""", 5),
    # COMP.14, LRM 9.1.4.1 g: a nested struct reading its component's field
    "COMP.14": ("""
component pss_top {
  int f;
  struct S { rand int g; constraint g == f; }
  action A { rand S s; }
}""", 4),
    # LIB-FP.2, LRM 21.5.2: a float function in a constraint
    "LIB-FP.2": ("""
import std_pkg::*;
component pss_top {
  action A {
    rand bit[8] a;
    constraint { a < sqrt(4.0); }
  }
}""", 6),
    # EX-TQS.5, LRM 4.7.1: a constant template string (a field initializer)
    "EX-TQS.5": ('''
import std_pkg::*;
component pss_top {
  static const int K = 3;
  static const string S = """c={{K}}""";
  action A { exec body { message(LOW, "%s", S); } }
}''', 5),
    # TPL.6, LRM 10.3.2 Example 76: a template parameter as the base type
    "TPL.6": ("""
struct B { rand bit[4] x; }
struct C<struct T> : T { rand bit[4] y; }
component pss_top {
  action A { rand C<B> c; constraint c.x == 1; }
}""", 3),
    # INH.16, LRM 17.1: a base action of an unrelated component
    "INH.16": ("""
import std_pkg::*;
component other_c { int i; action B { exec body { message(LOW, "%d", comp.i); } } }
component pss_top {
  other_c o;
  action A : other_c::B { }
}""", 3),
    # FN-TT.1p, LRM 20.6: a target-template function at package scope
    "FN-TT.1p": ('''
import std_pkg::*;
package p {
  target C function void f(int x) = """ foo({{x}}); """;
}
component pss_top {
  action A { exec body { p::f(1); } }
}''', 7),
    # FN-DECL.7, LRM 20.2.7: a call on a base instance of a function only a
    # derived type defines
    "FN-DECL.7": ("""
component base_c { function int f(int x); }
component der_c : base_c { function int f(int x) { return x + 5; } }
component pss_top {
  der_c d; base_c b;
  function int g() { return d.f(1) + b.f(1); }
  action A { exec body { comp.g(); } }
}""", 6),
    # ACT-HARR.5, LRM 12.3.2: a `with` on a whole handle array
    "ACT-HARR.5": ("""
component pss_top {
  action B { exec body { } }
  action A {
    B a_arr[3];
    activity {
      a_arr with { comp == comp; }
    }
  }
}""", 7),
    # ACT-CF.7, LRM 11.4.3: "For sets, an index variable shall not be
    # specified"; a foreach over a map is refused by bc (a list or a set
    # runs: test_bc_activity_loops.py, integration/test_bc_foreach_set.py)
    "ACT-CF.7-set-index": ("""
component pss_top {
  action B { rand bit[8] x; }
  action A {
    set<bit[8]> s;
    exec pre_solve { s.insert(5); }
    activity {
      foreach (e : s[i]) { do B with { x == e + i; }; }
    }
  }
}""", 8),
    "ACT-CF.7-map": ("""
component pss_top {
  action B { rand bit[8] x; }
  action A {
    map<bit[8], bit[8]> m;
    exec pre_solve { m[1] = 20; }
    activity {
      foreach (v : m[k]) { do B with { x == v + k; }; }
    }
  }
}""", 8),
    # 7.1: the front end takes `rand string` (DT-STR.15); bc's solver has
    # integers only, so the field is refused where it is declared
    "DT-STR.15": ("""
component pss_top {
  action A {
    rand string s;
  }
}""", 4),
    # ... with a domain too (DT-STR.2): solving one is not wired up yet
    "DT-STR.2": ("""
component pss_top {
  action A {
    rand string s;
    constraint { s in ["a", "bc", "def"]; }
  }
}""", 4),
}

RUNS = {
    "ACT-CF.7-set": """
component pss_top {
  action B { rand bit[8] x; }
  action A {
    set<bit[8]> s;
    exec pre_solve { s.insert(5); }
    activity {
      foreach (e : s) { do B with { x == e; }; }
    }
  }
}""",
    "EX-CON.3": """
component pss_top {
  action A {
    rand bit[8] a; rand bit[3] b;
    constraint { a == b ** 2; }
  }
}""",
    "EX-CON.7": """
component pss_top {
  action A {
    rand bit[8] v;
    rand bit[8] arr[4];
    constraint { v in arr[1..2]; }
  }
}""",
    # ST-SUPER.1c, LRM 20.1.4.2: `super;` in a component init block (order:
    # test_m_components.py "super; in init blocks")
    "ST-SUPER.1c": """
import std_pkg::*;
component base_c { exec init_down { message(LOW, "b"); } }
component der_c : base_c { exec init_down { super; message(LOW, "d"); } }
component pss_top {
  der_c d;
  action A { exec body { message(LOW, "a"); } }
}""",
    # COV-X.3, LRM 15.4: a cross naming a variable (an implicit coverpoint;
    # binning: test_bc_cov_defects.py)
    "COV-X.3": """
component pss_top {
  action A {
    rand bit[2] a; rand bit[2] b;
    covergroup {
      aXb : cross a, b;
    } cg;
  }
}""",
    # ACT-HARR.3, LRM 12.3.2 Table 21: a whole handle array traversed in a
    # sequence, parallel, schedule and select
    "ACT-HARR.3": """
component pss_top {
  action B { exec body { } }
  action A {
    B a_arr[3];
    activity {
      a_arr;
      parallel { a_arr; }
      schedule { a_arr; }
      select { a_arr; a_arr[0]; }
    }
  }
}""",
    # CS.47, LRM 13.1.12 Example 162: an aggregate soft constraint
    "CS.47": """
struct S { rand bit[4] a; rand bit[4] b; }
component pss_top {
  action A {
    rand S f1;
    constraint { soft f1 == {.a=0, .b=0}; }
  }
}""",
}


def _adapter():
    for d in (_ROOT / "tests" / "compliance", _ROOT / "tests" / "compliance" / "adapters"):
        if str(d) not in sys.path:
            sys.path.insert(0, str(d))
    import pssc_bc
    return pssc_bc


def _run(tmp_path, pss: str):
    """(outcome, error lines) of lowering and running ``pss_top::A`` on bc."""
    src = tmp_path / "t.pss"
    src.write_text(pss)
    diags = []
    outcome, detail = _adapter()._run([str(src)], "pss_top::A", 1, [], diags, {})
    if diags:
        errs = ["%s:%s:%s: %s" % (d["file"], d["line"], d.get("column"), d["message"])
                for d in diags]
    else:
        errs = [e for e in (detail or "").splitlines() if e.strip()]
    return outcome, errs


@pytest.mark.parametrize("row", sorted(REFUSED))
def test_refusal_is_located(tmp_path, row):
    pss, line = REFUSED[row]
    outcome, errs = _run(tmp_path, pss)
    assert outcome != "ok", "expected a refusal"
    assert errs, outcome
    assert all(LOCATED.match(e) for e in errs), errs
    assert any("t.pss:%d:" % line in e for e in errs), errs


@pytest.mark.parametrize("row", sorted(RUNS))
def test_model_runs(tmp_path, row):
    outcome, errs = _run(tmp_path, RUNS[row])
    assert outcome == "ok", errs
