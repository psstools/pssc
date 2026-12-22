"""A solve import called from init_down/init_up, answered by the testbench's
import object while ``<root>_rt::create`` constructs the root on the C engine.
``pssvm::load`` leaves such a model's tree to ``create``; a blocking import
during construction stays an error."""
import os
import shutil
import subprocess
import sys

import pytest

pytestmark = pytest.mark.skipif(shutil.which("verilator") is None,
                                reason="needs verilator")

PSS = """
import std_pkg::*;
import solve function int get_s(string name);
import solve function void note(int v);
import target function void show(int a, int b);
component sub_c {
    int v;
    exec init_up { v = get_s("sub"); }
}
component pss_top {
    sub_c s;
    int v, w;
    exec init_down { w = get_s("down"); }
    exec init_up { v = get_s("up") + s.v; note(v); }
    action run_a { exec body { show(comp.v, comp.w); } }
}
"""

TB = """
module top;
  import zsp_rt_bc_pkg::*; import pssvm_pkg::*; import pssc_reg_pkg::*;
  import pss_top_rt_pkg::*;
  class my_imp extends pss_top_imp_base #(pssvm_void);
    string nm; int base;
    function new(string nm = "", int base = 0);
      super.new(nm); this.nm = nm; this.base = base;
    endfunction
    virtual function int get_s(input string name);
      $display("%s get_s(%s)", nm, name);
      return base + name.len();
    endfunction
    virtual function void note(input int v);
      $display("%s note(%0d)", nm, v);
    endfunction
    virtual task show(input int a, input int b);
      $display("%s show(%0d,%0d) at %0t", nm, a, b, $time);
    endtask
  endclass
  // Serves nothing: what a package without call_solve_import does.
  class no_plat extends zsp_rt_bc_platform_if;
  endclass
  initial begin
    automatic my_imp a = new("A", 100), b = new("B", 200);
    automatic no_plat np = new;
    automatic pssvm_if va = pssvm::load_as("a", "m.zbc");
    automatic pssvm_if vb = pssvm::load_as("b", "m.zbc");
    automatic pssvm_if vc = pssvm::load_as("c", "m.zbc");
    automatic pssvm_vm vm;
    automatic pss_top_exp_if ta, tb;
    if (va == null || vb == null || vc == null) $display("load failed");
    else begin
      $display("loaded");
      ta = pss_top_rt::create(va, a);
      tb = pss_top_rt::create(vb, b);
      if (ta == null || tb == null) $display("create failed");
      else begin tb.run_a(); ta.run_a(); end
      void'($cast(vm, vc));
      vm.add_listener(quiet::make());
      $display("unserved: %0d %s", vm.make_root("pss_top", np), vm.error());
    end
    $finish;
  end
  class quiet implements pssvm_listener;
    static function quiet make(); quiet q = new; return q; endfunction
    virtual function void on_error(pssvm_event e); endfunction
    virtual function void on_fatal(pssvm_event e); endfunction
  endclass
endmodule
"""


STR_PSS = """
import std_pkg::*;
import solve function string cfg_s(string p, string d);
import target function string cfg(string p, string d);
import target function void show(string what, string s, int same);
struct named_t { string nm; int id; }
component pss_top {
    string cs;
    exec init_down { cs = cfg_s("ctor", "d"); }
    action run_a {
        string s;
        exec post_solve { s = cfg_s("solve", "e"); }
        exec body {
            string t = s;
            show("solve", t, (t == "<solve>") ? 1 : 0);
            show("comp", comp.cs, (comp.cs != "<ctor>") ? 1 : 0);
            t = cfg("body", s);
            show("body", t, (t == cfg("body", "")) ? 1 : 0);
            t = cfg("", "");
            show("empty", t, (t == "") ? 1 : 0);
            message(NONE, "text %s", cfg("msg", ""));
        }
    }
}
"""

STR_TB = """
module top;
  import zsp_rt_bc_pkg::*; import pssvm_pkg::*; import pss_top_rt_pkg::*;
  class my_imp extends pss_top_imp_base #(pssvm_void);
    function new(string nm = ""); super.new(nm); endfunction
    virtual function string cfg_s(input string p, input string d);
      return {"<", p, ">"};
    endfunction
    virtual task cfg(output string status, input string p, input string d);
      #1ns;
      if (p == "") status = ""; else status = {"<", p, ">"};
      if (d != "") $display("default %s", d);
    endtask
    virtual task show(input string what, input string s, input int same);
      $display("show %s [%s] %0d", what, s, same);
    endtask
  endclass
  initial begin
    automatic my_imp a = new("A");
    automatic pss_top_exp_if t = pss_top_rt::create(pssvm::load("m.zbc"), a);
    if (t == null) $display("create failed"); else t.run_a();
    $finish;
  end
endmodule
"""


def _pssc(d, *args, ok=True):
    r = subprocess.run([sys.executable, "-m", "pssc", *args], cwd=d, text=True,
                       capture_output=True, stdin=subprocess.DEVNULL,
                       env={**os.environ, "PSSC_NO_DAEMON": "1"})
    assert not ok or r.returncode == 0, r.stdout + r.stderr
    return r


def _build(d, pss):
    (d / "m.pss").write_text(pss)
    return _pssc(d, "build", "-o", "m.zbc", "--root", "pss_top", "--api",
                 "--export-action", "*", "--native", "m.pss", ok=False)


def _simulate(d, pss, tb):
    r = _build(d, pss)
    assert r.returncode == 0, r.stdout + r.stderr
    _pssc(d, "sv-api", "-o", "m_pkg.sv", "m.zbc")
    (d / "tb.sv").write_text(tb)
    path = lambda *a: _pssc(d, "sv-pssvm-path", *a).stdout.strip()
    v, lib = path(), path("--lib")
    r = subprocess.run(
        ["verilator", "--binary", "--timing", "-Wno-fatal", "--timescale",
         "1ns/1ns", "-j", "2", "--top", "top", "+incdir+" + path("--rt-bc-incdir"),
         path("--rt-bc", "c"), f"{v}/pssvm_pkg.sv", f"{v}/pssc_reg_pkg.sv",
         "m_pkg.sv", "tb.sv", "-LDFLAGS",
         f"{lib} -Wl,-rpath,{os.path.dirname(lib)}"],
        cwd=d, text=True, capture_output=True)
    assert r.returncode == 0, (r.stdout + r.stderr)[-4000:]
    r = subprocess.run(["./obj_dir/Vtop"], cwd=d, text=True,
                       capture_output=True, timeout=60)
    return r.stdout + r.stderr


@pytest.fixture(scope="module")
def out(tmp_path_factory):
    return _simulate(tmp_path_factory.mktemp("ctor"), PSS, TB)


def test_imports_return_strings(tmp_path):
    """While the tree is built, while solving and in a body (where it takes
    time); a text compares by content and goes back out as an argument."""
    out = _simulate(tmp_path, STR_PSS, STR_TB)
    lines = [l for l in out.splitlines() if l.startswith(("show", "default"))]
    assert lines == ["show solve [<solve>] 1", "show comp [<ctor>] 0",
                     "default <solve>", "show body [<body>] 1",
                     "show empty [] 1"], out
    assert "text <msg>" in out


def test_create_serves_the_imports_in_order(out):
    a = [l for l in out.splitlines() if l.startswith("A ")]
    assert a == ["A get_s(down)", "A get_s(sub)", "A get_s(up)", "A note(205)",
                 "A show(205,104) at 0"], out


def test_two_engines_ask_their_own_object(out):
    b = [l for l in out.splitlines() if l.startswith("B ")]
    assert b == ["B get_s(down)", "B get_s(sub)", "B get_s(up)", "B note(405)",
                 "B show(405,204) at 0"], out


def test_an_unserved_import_fails_the_root_by_name(out):
    line = next(l for l in out.splitlines() if l.startswith("unserved:"))
    assert line.startswith("unserved: 0 ") and "import get_s" in line, out


def test_a_blocking_import_is_still_refused(tmp_path):
    r = _build(tmp_path, PSS.replace("note(v); }", "show(v, 0); }"))
    if r.returncode:        # the compile-time rule
        assert "show" in r.stdout + r.stderr
        return
    from zuspec.rt.eng.host import Engine, NativeError
    with pytest.raises((NativeError, Exception), match="blocking import show"):
        Engine((tmp_path / "m.zbc").read_bytes()).construct()
