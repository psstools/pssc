"""zsp_rt_bc_pkg and pssvm_pkg (P3.3b; pssvm-plan step 7): the SV runtime
and `pssc sv-pssvm-path`.

The run loop (zsp_rt_bc_common.svh) is checked under Verilator with a
scripted SV engine (no interpreter): ACCESS writes/reads go to the platform, IMPORT to
`call_import`, WAIT TIME consumes sim time, WAIT EVENT waits for `notify`,
an engine error is a located failure that leaves the simulation running.
"""
import os
import shutil
import subprocess
from pathlib import Path

import pytest

from pssc import cli

ROOT = Path(__file__).resolve().parents[2]


def _verilator():
    v = shutil.which("verilator")
    if v:
        return v
    v = ROOT / "packages" / "verilator" / "bin" / "verilator"
    return str(v) if v.exists() else None


VERILATOR = _verilator()
needs_verilator = pytest.mark.skipif(VERILATOR is None, reason="verilator not found")


def _env():
    env = dict(os.environ)
    env["PATH"] = str(Path(VERILATOR).parent) + os.pathsep + env.get("PATH", "")
    return env


def test_sv_pssvm_path(capsys):
    assert cli.main(["sv-pssvm-path"]) == 0
    d = Path(capsys.readouterr().out.strip())
    assert d.name == "sv" and d.is_dir()
    # pssvm_pkg is pssc's (the PSS face); the generic runtime is be-bc's
    assert d.parent.name == "share" and d.parent.parent.name == "pssc"
    assert (d / "tb" / "pssvm_tb.sv").is_file()
    assert cli.main(["sv-pssvm-path", "--rt-bc-incdir"]) == 0
    inc = Path(capsys.readouterr().out.strip())
    assert (inc / "zsp_rt_bc_common.svh").is_file() and "bc" in inc.parts
    assert cli.main(["sv-pssvm-path", "--file"]) == 0
    f = Path(capsys.readouterr().out.strip())
    assert f == d / "pssvm_pkg.sv" and f.is_file()
    for impl in ("py", "c"):
        assert cli.main(["sv-pssvm-path", "--rt-bc", impl]) == 0
        f = Path(capsys.readouterr().out.strip())
        assert f.name == "zsp_rt_bc_pkg.sv" and f.is_file()
        assert f == cli.sv_rt_bc_pkg(impl)


def _hdl_if_dpi():
    try:
        import hdl_if
    except ImportError:  # pragma: no cover
        return None
    return Path(hdl_if.share()) / "dpi"


@needs_verilator
@pytest.mark.parametrize("impl", ["py", "c"])
def test_lint(impl):
    """Each zsp_rt_bc_pkg variant, then pssvm_pkg over it, lints clean (the
    warnings pyhdl-if's own files raise aside)."""
    d = cli.sv_pssvm_dir()
    pre = []
    if impl == "py":
        dpi = _hdl_if_dpi()
        if dpi is None:
            pytest.skip("pyhdl-if not found")
        pre = [f"+incdir+{dpi}", str(dpi / "pyhdl_if.sv")]
    r = subprocess.run(
        [VERILATOR, "--lint-only", "--timing", "-Wno-fatal", f"+incdir+{cli.sv_rt_bc_dir()}", *pre,
         str(cli.sv_rt_bc_pkg(impl)), str(d / cli.SV_PSSVM_PKG)],
        capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr
    ours = [ln for ln in r.stderr.splitlines()
            if ("%Warning" in ln or "%Error" in ln) and "hdl_if" not in ln]
    assert not ours, r.stderr


# zsp_rt_bc_pkg with only the shared part: the run loop over a scripted
# engine, no interpreter.
# The common part with the engine class every variant defines, loading
# nothing (pssvm_pkg's PSS face names it).
COMMON_PKG = """package zsp_rt_bc_pkg;
`include "zsp_rt_bc_common.svh"
  // both engine variants' converters; no context reaches this engine
  function automatic chandle zsp_rt_bc_to_handle(longint unsigned v);
    return null;
  endfunction
  function automatic longint unsigned zsp_rt_bc_from_handle(chandle h);
    return 0;
  endfunction
  class zsp_rt_bc extends zsp_rt_bc_base;
    static function zsp_rt_bc load(string img, string opts = "");
      return null;
    endfunction
    static function string image_root(string img);
      return "";
    endfunction
  endclass
endpackage
"""


# A scripted engine: each call replays a list of (status, req fields) and
# records what `complete` got. A REQS step issues one request (api 0: a
# memory access, else an import); the call then waits for its completion.
TB = r"""
`timescale 1ns/1ns
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;

  class step_t;
    zsp_rt_bc_status_e st;
    bit w; longint unsigned addr; int size; longint unsigned data;
    string name; zsp_rt_bc_wait_on_e on; longint unsigned delay; int api;
  endclass

  class script_engine extends zsp_rt_bc_base;
    step_t steps[$];
    int pos;
    int taken;
    longint unsigned got[$];
    longint unsigned notified_v;
    function void add(zsp_rt_bc_status_e st, bit w = 0, longint unsigned addr = 0,
                      int size = 4, longint unsigned data = 0, string name = "",
                      zsp_rt_bc_wait_on_e on = ZSP_RT_BC_WAIT_TIME, longint unsigned delay = 0,
                      int api = 0);
      step_t s = new;
      s.st = st; s.w = w; s.addr = addr; s.size = size; s.data = data;
      s.name = name; s.on = on; s.delay = delay; s.api = api;
      steps.push_back(s);
      if (st == ZSP_RT_BC_REQS) add(ZSP_RT_BC_WAIT, .on(ZSP_RT_BC_WAIT_REQS));
    endfunction
    virtual function int call_start(string entry, string comp_path, longint unsigned args[$],
                                    longint unsigned ctx = 0);
      if (entry == "bad") return 0;
      pos = -1;
      return 1;
    endfunction
    virtual function zsp_rt_bc_status_e run(int h);
      pos++;
      taken = 0;
      return steps[pos].st;
    endfunction
    virtual function int take(int h);
      if (steps[pos].st != ZSP_RT_BC_REQS || taken) return -1;
      taken = 1;
      return pos;
    endfunction
    virtual function void request(int h, int rid, zsp_rt_bc_req req);
      step_t s = steps[rid < 0 ? pos : rid];
      req.req_id = rid; req.api = s.api; req.executor = -1;
      req.write = s.w; req.addr = s.addr; req.size = s.size;
      req.data = s.data; req.name = s.name; req.on = s.on; req.delay = s.delay;
      req.args.delete(); req.args.push_back(7);
      req.blocking = 1;
    endfunction
    virtual function int complete(int h, int rid, longint unsigned data);
      got.push_back(data);
      return 0;
    endfunction
    virtual function longint unsigned result(int h); return 64'h42; endfunction
    virtual function void call_end(int h); endfunction
    virtual function int notify(int kind, int id, longint unsigned value);
      notified_v = value;
      return 0;
    endfunction
    virtual function string error(int h);
      return h == 0 ? "{\"message\": \"no entry\"}" : "{\"message\": \"boom\", \"line\": 3}";
    endfunction
  endclass

  class mem_plat extends zsp_rt_bc_platform_if;
    bit [31:0] mem[longint unsigned];
    virtual task write32(longint unsigned addr, bit [31:0] data);
      #10; mem[addr] = data;
    endtask
    virtual task read32(longint unsigned addr, output bit [31:0] data);
      #10; data = mem.exists(addr) ? mem[addr] : 32'h0;
    endtask
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      ret = req.args[0] + 1;
    endtask
  endclass

  initial begin
    script_engine eng = new;
    mem_plat plat = new;
    zsp_rt_bc_ctxt ctxt = new(eng, plat);
    longint unsigned ret;
    bit ok;
    longint unsigned none[$];
    eng.add(ZSP_RT_BC_REQS, 1, 'h100, 4, 'hcafe);
    eng.add(ZSP_RT_BC_REQS, 0, 'h100, 4);
    eng.add(ZSP_RT_BC_REQS, .name("tb_fn"), .api(1));
    eng.add(ZSP_RT_BC_WAIT, .on(ZSP_RT_BC_WAIT_TIME), .delay(100));
    eng.add(ZSP_RT_BC_WAIT, .on(ZSP_RT_BC_WAIT_EVENT));
    eng.add(ZSP_RT_BC_DONE);
    fork
      ctxt.call("dev_c::op", "top.dev", none, ret, ok);
      begin #500; ctxt.notify(1, 2, 3); end
    join
    $display("RUN ok=%0d ret=%0h t=%0t got=%p", ok, ret, $time, eng.got);
    eng.steps.delete();
    eng.add(ZSP_RT_BC_ERROR);
    ctxt.call("dev_c::op", "top.dev", none, ret, ok);
    $display("ERR ok=%0d n=%0d last=%s", ok, ctxt.n_errors, ctxt.last_error);
    ctxt.call("bad", "", none, ret, ok);
    $display("BAD ok=%0d n=%0d last=%s", ok, ctxt.n_errors, ctxt.last_error);
    $display("ALIVE");
    $finish;
  end
endmodule
"""


@needs_verilator
def test_run_loop(tmp_path):
    (tmp_path / "tb.sv").write_text(TB)
    (tmp_path / "rt.sv").write_text(COMMON_PKG)
    d = cli.sv_pssvm_dir()
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{cli.sv_rt_bc_dir()}", "rt.sv", str(d / cli.SV_PSSVM_PKG), "tb.sv",
         "--top-module", "tb"],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]
    r = subprocess.run([str(tmp_path / "obj" / "simv")], cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    # write 'hcafe (completed with 0), read it back, import 7 -> 8, then the
    # 100 ns wait, and the event wait released by notify at t=500.
    assert "RUN ok=1 ret=42 t=500 got='{'h0, 'hcafe, 'h8}" in out, out
    assert "ERR ok=0 n=1 last={\"message\": \"boom\", \"line\": 3}" in out, out
    assert "BAD ok=0 n=2 last={\"message\": \"no entry\"}" in out, out
    assert "PSSVM-ERROR: dev_c::op:" in out
    assert "ALIVE" in out


# Listeners and the fatal (pssvm-plan step 7): a call's error goes to
# on_error; when the engine stopped on a fatal (`fatal()`), the listeners
# hear it once, however many calls it ends; with no listener, it ends the
# simulation through $fatal.
FATAL_TB = r"""
`timescale 1ns/1ns
module tb;
  import zsp_rt_bc_pkg::*;
  class fatal_engine extends zsp_rt_bc_base;
    string f;
    int    next = 1;
    virtual function int call_start(string entry, string comp_path,
                                    longint unsigned args[$],
                                    longint unsigned ctx = 0);
      return next++;
    endfunction
    virtual function zsp_rt_bc_status_e run(int h);
      return ZSP_RT_BC_ERROR;
    endfunction
    virtual function string error(int h);
      return (f != "") ? f : "call failed";
    endfunction
    virtual function string fatal();
      return f;
    endfunction
    virtual function void call_end(int h);
    endfunction
  endclass
  class rec_listener implements zsp_rt_bc_listener;
    int    n_err, n_fatal;
    string last;
    virtual function void on_error(zsp_rt_bc_event e);
      n_err++;
      last = $sformatf("error %s %0d %s", e.entry, e.call_id, e.msg);
    endfunction
    virtual function void on_fatal(zsp_rt_bc_event e);
      n_fatal++;
      last = $sformatf("fatal %0d %s", e.sev, e.msg);
    endfunction
  endclass
  class nop_plat extends zsp_rt_bc_platform_if;
  endclass
  initial begin
    fatal_engine     eng  = new;
    nop_plat         plat = new;
    zsp_rt_bc_ctxt   ctxt = new(eng, plat);
    rec_listener     l    = new;
    longint unsigned none[$];
    longint unsigned ret;
    bit              ok1, ok2;
    if (!$test$plusargs("nolisten")) eng.add_listener(l);
    ctxt.call("a", "", none, ret, ok1);
    $display("REC1 err=%0d fatal=%0d %s", l.n_err, l.n_fatal, l.last);
    eng.f = "engine lost";
    fork
      ctxt.call("b", "", none, ret, ok1);
      ctxt.call("c", "", none, ret, ok2);
    join
    $display("REC2 err=%0d fatal=%0d %s", l.n_err, l.n_fatal, l.last);
    $finish;
  end
endmodule
"""


@needs_verilator
def test_listeners_and_the_default_fatal(tmp_path):
    (tmp_path / "tb.sv").write_text(FATAL_TB)
    (tmp_path / "rt.sv").write_text(COMMON_PKG)
    d = cli.sv_pssvm_dir()
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{cli.sv_rt_bc_dir()}", "rt.sv", "tb.sv", "--top-module", "tb"],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]
    r = subprocess.run([str(tmp_path / "obj" / "simv")], cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "REC1 err=1 fatal=0 error a 1 call failed" in out, out
    # two calls end on the fatal: it is heard once, and no error of theirs
    assert "REC2 err=1 fatal=1 fatal 2 engine lost" in out, out
    r = subprocess.run([str(tmp_path / "obj" / "simv"), "+nolisten"], cwd=tmp_path,
                       capture_output=True, text=True, timeout=60)
    out = r.stdout + r.stderr
    assert r.returncode != 0, out
    assert "PSSVM FATAL: engine lost" in out and "REC2" not in out, out
