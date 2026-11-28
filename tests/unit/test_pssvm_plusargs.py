"""Runtime options under a simulator (docs/runtime-options.rst,
docs/design/plusargs-plan.md): engine names, scoped over global, two
engines, the image from a plusarg, run lists. One Verilator build of a
bench over the WB-free DMA model (test_sv_api.py's), run with different
plusargs; pyvm under pyhdl-if."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pssc import cli, sv_api

sys.path.insert(0, os.path.dirname(__file__))
from test_sv_api import DMA_B, VERILATOR, _build, _env, hdl_if  # noqa: E402

pytestmark = pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                                reason="verilator or pyhdl-if not found")

# `+t.mode=` (this bench's own) picks what the run does.
TB = r"""
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssc_reg_pkg::*;
  import dma_c_rt_pkg::*;

  class mem_imp extends dma_c_imp_base;
    longint unsigned first = 0;
    bit seen;
    virtual task write32(addr_handle_t addr, bit [31:0] data);
      if (!seen && addr != 64'h10) begin first = data; seen = 1; end
    endtask
    virtual task wait_done(input bit [7:0] ch);
      #1;
    endtask
  endclass

  // The first value xfer_a writes (its random `src`) on `vm`.
  task automatic src_of(pssvm_if vm, string tag);
    mem_imp imp;
    dma_c_exp_if dma;
    imp = new;
    dma = dma_c_rt::create(vm, imp, 0);
    dma.xfer_a(16'd64);
    $display("SRC %s %0h", tag, imp.first);
  endtask

  // Declarations carry no initializer with an effect: a static variable's
  // initializer runs at time 0 whichever branch runs.
  initial begin
    string mode, v;
    pssvm_if vm, a, b;
    pssvm_run_t runs[$];
    mem_imp imp;
    dma_c_exp_if dma;
    mode = "one";
    void'($value$plusargs("t.mode=%s", mode));
    if (mode == "one") begin               // one engine, +pssvm.img
      vm = pssvm::load();
      $display("LOADED %0d", vm != null);
      $display("NAME %s", vm.name());
      $display("SEED %0d %s", vm.option("seed", v), v);
      vm.runs(runs);
      $display("RUNS %0d", runs.size());
      foreach (runs[i]) $display("RUN %s %0d", runs[i].action, runs[i].ov.size());
      imp = new;
      dma = dma_c_rt::create(vm, imp, 0);
      foreach (runs[i]) vm.traverse(runs[i].action, runs[i].ov);
      $display("RAN %0d", vm.status());
    end else if (mode == "alone") begin    // what one engine draws
      src_of(pssvm::load(), "one");
    end else begin                         // two engines
      a = pssvm::load_as("a");
      b = pssvm::load_as("b");
      $display("TWO %0d %0d", a != null, b != null);
      if (a != null && b != null) begin
        src_of(a, "a");
        src_of(b, "b");
      end
    end
    $finish;
  end
endmodule
"""


@pytest.fixture(scope="module")
def simv(tmp_path_factory):
    d = tmp_path_factory.mktemp("plusargs")
    img = _build(d, "dma", DMA_B, "--root", "dma_c")
    sv_api.write(str(img), str(d / "dma_rt_pkg.sv"))
    (d / "tb.sv").write_text(TB)
    pk = cli.sv_pssvm_dir()
    share = Path(hdl_if.share())
    lib = Path(hdl_if.libs()[0]).parent
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{share / 'dpi'}",
         "-LDFLAGS", f"-L{lib}", "-LDFLAGS", "-lpyhdl_if",
         "-LDFLAGS", f"-Wl,-rpath,{lib}", "-LDFLAGS", "-Wl,--export-dynamic",
         "-MAKEFLAGS", f"LDFLAGS=-Wl,--no-as-needed,-L{lib},-lpyhdl_if",
         str(share / "dpi" / "pyhdl_if.sv"), f"+incdir+{cli.sv_rt_bc_dir()}",
         str(cli.sv_rt_bc_pkg("py")), str(pk / cli.SV_PSSVM_PKG),
         str(pk / "pssc_reg_pkg.sv"), "dma_rt_pkg.sv", "tb.sv", "--top-module", "tb"],
        cwd=d, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]
    return d, img


def _run(simv, *args):
    d, _ = simv
    r = subprocess.run([str(d / "obj" / "simv"), *args], cwd=d,
                       capture_output=True, text=True, timeout=180, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


def _src(out, tag):
    m = re.search(rf"^SRC {tag} (\w+)$", out, re.M)
    assert m, out
    return m.group(1)


def test_the_image_and_name_come_from_plusargs(simv):
    _, img = simv
    out = _run(simv, f"+pssvm.img={img}", "+pssvm.seed=3")
    assert "LOADED 1" in out, out
    assert "NAME dma_c" in out, out         # the root type, read before the load
    assert "SEED 1 3" in out, out


def test_scoped_beats_global(simv):
    _, img = simv
    out = _run(simv, f"+pssvm.img={img}", "+pssvm.seed=3", "+pssvm.dma_c.seed=9")
    assert "SEED 1 9" in out, out


def test_no_image_is_a_load_error(simv):
    out = _run(simv, "+t.mode=two")
    assert "PSSVM-ERROR: pssvm::load a: no image: pass one, or +pssvm.a.img=FILE" in out, out
    assert "TWO 0 0" in out, out


def test_a_run_list(simv):
    _, img = simv
    out = _run(simv, f"+pssvm.img={img}",
               "+pssvm.dma_c.run=xfer_a:sz=8,mode=MEM2PERIPH;;par_xfer_a:total=100")
    assert "RUNS 2" in out, out
    assert "RUN xfer_a 2" in out and "RUN par_xfer_a 1" in out, out
    assert "RAN 1" in out, out


def test_two_engines_two_seeds(simv):
    """Each engine takes its own seed: what each draws is what one engine
    alone draws with that seed."""
    _, img = simv
    two = _run(simv, "+t.mode=two", f"+pssvm.a.img={img}", f"+pssvm.b.img={img}",
               "+pssvm.a.seed=1", "+pssvm.b.seed=2")
    assert "TWO 1 1" in two, two
    a, b = _src(two, "a"), _src(two, "b")
    alone = {s: _src(_run(simv, "+t.mode=alone", f"+pssvm.img={img}",
                          f"+pssvm.seed={s}"), "one") for s in (1, 2)}
    assert (a, b) == (alone[1], alone[2]), (a, b, alone)
    assert a != b


def test_a_global_engine_option_with_two_engines_is_an_error(simv):
    _, img = simv
    out = _run(simv, "+t.mode=two", f"+pssvm.a.img={img}", f"+pssvm.b.img={img}",
               "+pssvm.seed=4")
    assert ("PSSVM-ERROR: pssvm::load b: +pssvm.seed applies to one engine, "
            "and a, b makes two: give it per engine, +pssvm.<name>.<key>") in out, out
    assert "TWO 1 0" in out, out
