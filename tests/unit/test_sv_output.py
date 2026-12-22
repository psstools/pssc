"""PSS print(), message() and fatal() on the bench's import object
(``pss_out_if``) under ``pssc sv-api``, on the C engine: what a bench that
overrides the three functions gets, what the defaults do, and what the
listeners hear of a fatal() that is reported already."""
import shutil

import pytest

from .test_sv_construct_import import _build, _simulate

pytestmark = pytest.mark.skipif(shutil.which("verilator") is None,
                                reason="needs verilator")

PSS = """
import std_pkg::*;
import solve function int mode(string where);
import target function void pss_print(int v);
component pss_top {
    exec init_down {
        print("in init_down");
        if (mode("down") == 1) { fatal(7, "bad set-up"); }
    }
    solve function void initialize(int n) {
        if (n == 1) { print("in the constructor"); fatal(9, "bad argument"); }
    }
    action out_a {
        exec body {
            print("p %d", 1);
            print("");
            message(NONE, "none");
            message(LOW, "low");
            message(MEDIUM, "medium");
            message(FULL, "full");
            pss_print(42);
        }
    }
    action fatal_a { exec body { fatal(3, "cannot %s", "go on"); } }
    action error_a { exec body { error("fatal (status 1): not one"); } }
}
"""

TB = """
module top;
  import zsp_rt_bc_pkg::*; import pssvm_pkg::*; import pssc_reg_pkg::*;
  import pss_top_rt_pkg::*;
  class dflt_imp extends pss_top_imp_base #(pssvm_void);
    int m;
    function new(string nm = ""); super.new(nm); endfunction
    virtual function int mode(input string where); return m; endfunction
    virtual task pss_print_(input int v); $display("OWN %0d", v); endtask
  endclass
  class my_imp extends dflt_imp;
    function new(string nm = ""); super.new(nm); endfunction
    virtual function void pss_print(string text);
      $display("PRINT [%s]", text);
    endfunction
    virtual function void pss_message(int level, string text);
      $display("MESSAGE %0d [%s]", level, text);
    endfunction
    virtual function void pss_fatal(int status, string text);
      $display("FATAL %0d [%s]", status, text);
    endfunction
  endclass
  class lsn_c implements pssvm_listener;
    virtual function void on_error(pssvm_event e);
      $display("EVENT %s reported=%0d %s", e.action, e.reported, e.msg);
    endfunction
    virtual function void on_fatal(pssvm_event e);
      $display("ON_FATAL %s", e.msg);
    endfunction
  endclass
  function automatic pss_top_exp_if make(string nm, dflt_imp imp, string opts = "",
                                         int n = 0);
    lsn_c l = new;
    pssvm_if vm = pssvm::load_as(nm, "m.zbc", opts);
    vm.add_listener(l);
    return pss_top_rt::create(vm, imp, n);
  endfunction
  initial begin
    automatic my_imp a = new("A"), b = new("B");
    automatic dflt_imp d = new("D");
    automatic pss_top_exp_if t;
    $display("== create");
    t = make("a", a);
    $display("== out");      t.out_a();
    $display("== fatal");    t.fatal_a(); $display("status %0d", t.vm().status());
    $display("== error");    t.error_a(); $display("status %0d", t.vm().status());
    $display("== full");
    t = make("f", a, "verbosity=4");
    t.out_a();
    $display("== init");
    b.m = 1;
    t = make("b", b);
    $display("null %0d", t == null);
    $display("== ctor");
    b.m = 0;
    t = make("c", b, "", 1);
    $display("null %0d", t == null);
    $display("== default");
    t = make("d", d);
    t.out_a();
    t.fatal_a();
    #1ns $display("still running");
    $finish;
  end
endmodule
"""


@pytest.fixture(scope="module")
def parts(tmp_path_factory):
    """The simulation's lines, by the ``== name`` heading they follow."""
    out = _simulate(tmp_path_factory.mktemp("output"), PSS, TB)
    res, cur = {}, None
    for ln in out.splitlines():
        if ln.startswith("== "):
            cur = res.setdefault(ln[3:], [])
        elif cur is not None:
            cur.append(ln)
    assert "default" in res, out
    return res


#: an empty text arrives as one space: "" ends the engine's queue
OUT = ["PRINT [p 1]", "PRINT [ ]", "MESSAGE 0 [none]", "MESSAGE 1 [low]",
       "MESSAGE 2 [medium]"]


def _own(lines):
    return [ln for ln in lines if not ln.startswith("PSSVM-ERROR")]


def test_print_and_message_with_their_level(parts):
    """The engine leaves out what is above its verbosity (MEDIUM). A user's
    own import called pss_print stays apart, as pss_print_."""
    assert parts["out"] == OUT + ["OWN 42"]


def test_verbosity_full_passes_every_message(parts):
    assert parts["full"][-7:] == OUT + ["MESSAGE 4 [full]", "OWN 42"]


def test_construction_prints_too(parts):
    assert parts["create"] == ["PRINT [in init_down]"]


def test_construction_at_load_does_not_print_twice(tmp_path):
    """With no solve import, loading builds the tree too, and create() again."""
    out = _simulate(tmp_path, """
import std_pkg::*;
component pss_top {
    exec init_down { print("in init_down"); }
    action nop_a { exec body { print("in body"); } }
}
""", """
module top;
  import pssvm_pkg::*; import pss_top_rt_pkg::*;
  class my_imp extends pss_top_imp_base #(pssvm_void);
    function new(string nm = ""); super.new(nm); endfunction
  endclass
  initial begin
    automatic my_imp imp = new("imp");
    automatic pss_top_exp_if t = pss_top_rt::create(pssvm::load_as("a", "m.zbc"), imp);
    $display("created");
    t.nop_a();
    $finish;
  end
endmodule
""")
    lines = [ln for ln in out.splitlines() if ln.startswith(("in ", "created"))]
    assert lines == ["in init_down", "created", "in body"], out


@pytest.fixture(scope="module")
def load_parts(tmp_path_factory):
    """Lines of two loads that fail while they build the tree (no solve
    import, so loading builds it): by fatal(), and by error()."""
    pss = """
import std_pkg::*;
component pss_top {
    exec init_down { print("in init_down"); message(LOW, "low"); %s }
    action nop_a { exec body { print("in body"); } }
}
"""
    d = tmp_path_factory.mktemp("load")
    (d / "err").mkdir()
    r = _build(d / "err", pss % 'error("bad %d", 7);')
    assert r.returncode == 0, r.stdout + r.stderr
    out = _simulate(d, pss % 'fatal(5, "bad config");', """
module top;
  import pssvm_pkg::*;
  initial begin
    automatic pssvm_if vm;
    $display("== fatal");
    vm = pssvm::load_as("f", "m.zbc");     $display("null %0d", vm == null);
    $display("== error");
    vm = pssvm::load_as("e", "err/m.zbc"); $display("null %0d", vm == null);
    $display("== end");
    $finish;
  end
endmodule
""")
    assert "== end" in out, out
    fatal, error = out.split("== fatal\n")[1].split("== end")[0].split("== error\n")
    return {"fatal": fatal.splitlines(), "error": error.splitlines()}


@pytest.mark.parametrize("kind,text", [
    ("fatal", "PSS fatal (status 5): bad config"), ("error", "PSS error: bad 7")])
def test_a_load_that_fails_says_why(load_parts, kind, text):
    """No import object exists yet to take the texts: the load prints them,
    in order, then its own error; it returns null and the run goes on."""
    got = load_parts[kind]
    assert got[:3] == ["in init_down", "low", text], got
    assert got[3].startswith("PSSVM-ERROR: load ") and "m.zbc: " in got[3], got
    assert got[-1] == "null 1", got
    assert sum(text in ln for ln in got) == 1, got


def test_fatal_is_reported_once(parts):
    """The bench gets text and status; the listeners hear that it is
    reported; the action has failed and the simulation goes on."""
    fatal = _own(parts["fatal"])
    assert fatal[0] == "FATAL 3 [cannot go on]" and len(fatal) == 3, fatal
    assert "EVENT" in fatal[1] and "reported=1" in fatal[1], fatal
    assert fatal[2] == "status 0"


def test_error_is_the_listeners_alone(parts):
    """error() is no fatal(), whatever its text says."""
    err = _own(parts["error"])
    assert sum("EVENT" in ln for ln in err) == 1, err
    assert any("reported=0" in ln and "not one" in ln for ln in err), err
    assert not any(ln.startswith("FATAL") for ln in err), err
    assert err[-1] == "status 0"


def test_fatal_while_the_tree_is_built(parts):
    init = _own(parts["init"])
    assert init[:2] == ["PRINT [in init_down]", "FATAL 7 [bad set-up]"], init
    assert "reported=1" in init[2] and init[3:] == ["null 1"], init


def test_fatal_in_the_constructor(parts):
    """The constructor runs after the tree is built, inside create()."""
    c = _own(parts["ctor"])
    assert c[:3] == ["PRINT [in init_down]", "PRINT [in the constructor]",
                     "FATAL 9 [bad argument]"], c
    assert "reported=1" in c[3] and c[4:] == ["null 1"], c


def test_defaults_print_and_finish(parts):
    d = parts["default"]
    assert d[:6] == ["in init_down", "p 1", " ", "none", "low", "medium"], d
    assert "PSS fatal (status 3): cannot go on" in d, d
    assert "still running" not in d, d
