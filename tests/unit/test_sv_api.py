"""``pssc sv-api``: an image's typed SV package, and ``pssvm_pkg``'s PSS face
(pssvm-plan steps 8b/8c; pssvm-in-practice.md 3.0.1-3.0.4).

The generator is read from the image alone; the simulation drives the
generated ``dma_c_rt::create``, the typed export methods and ``pssvm_if``'s
by-name ``traverse`` with overrides on pyvm, over pyhdl-if, under Verilator.
"""
from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pssc import cli, sv_api

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
from test_build_exports import DMA, MULTI  # noqa: E402


def _verilator():
    v = shutil.which("verilator")
    if v:
        return v
    v = ROOT / "packages" / "verilator" / "bin" / "verilator"
    return str(v) if v.exists() else None


VERILATOR = _verilator()
try:
    import hdl_if
except ImportError:  # pragma: no cover
    hdl_if = None


def _build(tmp_path, name, src, *argv):
    (tmp_path / f"{name}.pss").write_text(src)
    out = tmp_path / f"{name}.zbc"
    assert cli.main(["build", "--api", "-o", str(out),
                     str(tmp_path / f"{name}.pss"), *argv]) == 0
    return out


# The constructor's parameter is renamed: on bc, `this.base = base` assigns
# the parameter, not the field (wpk d497acc4513a).
# Exported global functions join it (LRM 20.4.2); `ack_irq`, a component
# function, is exported in its body, which pssc accepts (PSS120) but which
# is not on the export API: a component function cannot be exported yet
# (owner ruling, 2026-11-26). The interrupt handler `irq` is a global
# function reaching it through `pss_top`, the root (the same ruling).
DMA_B = DMA.replace("initialize(addr_handle_t base) {\n        this.base = base;",
                    "initialize(addr_handle_t b) {\n        this.base = b;")
DMA_B = DMA_B.replace("    import target function wait_done;\n",
                      "    import target function wait_done;\n"
                      "    function bit[8] chan_mask(bit[8] ch) { return 1 << ch; }\n"
                      "    export target function chan_mask;\n"
                      "    function void irq(bit[8] ch) { pss_top.ack_irq(ch); }\n"
                      "    export target function irq;\n")
assert DMA_B.count("chan_mask") == 2 and "this.base = b;" in DMA_B


@pytest.fixture(scope="module")
def dma(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("dma"), "dma", DMA_B, "--root", "dma_c")


def test_the_package_from_the_image(dma, tmp_path, capsys):
    out = tmp_path / "dma_rt_pkg.sv"
    assert cli.main(["sv-api", str(dma), "-o", str(out)]) == 0
    text = out.read_text()
    assert "package dma_c_rt_pkg;" in text
    # the image's import API: every user import it declares, reached or not
    # (num_channels is not), typed and named; never pssunit_pkg's
    assert "interface class dma_c_imp_if extends pss_mem_if, pss_out_if;" in text
    assert "pure virtual task wait_done(input bit [7:0] ch);" in text
    assert "pure virtual function bit [7:0] num_channels();" in text
    assert "check_eq" not in text
    assert ("virtual class dma_c_imp_base #(type BaseT = pssvm_void) "
            "extends BaseT") in text
    # a uvm_object base gets its name; each request publishes its action run
    assert '    function new(string name = "");\n      super.new(name);' in text
    assert ("pssvm::set_stim_id(stim_id); pss_imp.write32(addr, data);"
            in text)
    # exported global functions and actions, typed; not the component's
    # function, and the constructor is create's
    exp = text[text.index("interface class dma_c_exp_if"):]
    exp = exp[:exp.index("endclass")]
    assert re.findall(r"pure virtual (task \w+\([^)]*\))", exp) == [
        "task chan_mask(input chandle ctxt, output bit [7:0] status, input bit [7:0] ch)",
        "task irq(input chandle ctxt, input bit [7:0] ch)",
        "task par_xfer_a(input bit [15:0] total)",
        "task xfer_a(input bit [15:0] sz)"]
    assert "ack_irq" not in text and "initialize" not in exp
    assert ('pss_vm.call_fn("", "dma_pkg::chan_mask", pss_args, pss_ret, '
            'zsp_rt_bc_from_handle(ctxt));') in text
    assert ("static function dma_c_exp_if create(pssvm_if vm, dma_c_imp_if "
            "imp, input addr_handle_t b);") in text
    from zuspec.be.bc.model import (ZbcModel, entry_hash_of, import_hash_of,
                                    import_sigs_of)
    m = ZbcModel.from_bytes(dma.read_bytes())
    h = import_hash_of(m.imports, m.apis, ("pssunit_pkg",))
    assert f'make_root("dma_c", pss_plat, "{h:016x}",' in text
    # and the import API one import at a time, for a refusal to name them
    sigs = import_sigs_of(m.imports, m.apis, ("pssunit_pkg",))
    assert set(sigs) == {"dma_pkg::num_channels", "dma_pkg::wait_done"}, sigs
    assert ('"' + ";".join(f"{q} {v}" for q, v in sigs.items()) + '"))') in text
    # each typed entry is checked by its own signature
    sym = next(s for s, e in m.entries.items() if e.qname == "dma_c::xfer_a")
    assert (f'pss_ents.push_back("{sym} {entry_hash_of(sym, m.entries[sym]):016x}");'
            in text)
    assert "if (!pss_v.check_entries(pss_ents)) return null;" in text
    # stdout without -o
    assert cli.main(["sv-api", str(dma)]) == 0
    assert capsys.readouterr().out == text


def test_one_factory_per_root_candidate(tmp_path):
    img = _build(tmp_path, "multi", MULTI, "--root", "dma_pkg::dma_c",
                 "--root", "dma_pkg::uart_c", "--export-action", "*::xfer_a")
    text = sv_api.write(str(img))
    assert "class dma_c_rt;" in text and "class uart_c_rt;" in text
    assert 'make_root("dma_pkg::uart_c"' in text
    # a wildcard export: a task with no parameters
    assert "pure virtual task xfer_a();" in text


def test_enum_parameters_are_typedefs(tmp_path):
    src = """\
package p {
    enum mode_e { A, B = 4 };
    function void go(mode_e m);
    import target function go;
    component c {
        action a {
            rand mode_e m;
            exec body { go(m); }
        }
    }
}
export p::c::a(p::mode_e m);
"""
    text = sv_api.write(str(_build(tmp_path, "e", src, "--root", "p::c")))
    assert "typedef enum {MODE_A = 0, MODE_B = 4} mode_e;" in text
    assert "pure virtual task go(input mode_e m);" in text
    assert "pure virtual task a(input mode_e m);" in text
    assert '"go": pss_imp.go(mode_e\'(req.args[0]));' in text


def test_memory_back_door_reaches_the_testbench(tmp_path):
    # pssunit_pkg's mem_poke/mem_peek are host imports the bench implements
    # (a claimed transfer fills its source through them); pssunit_pkg's
    # other imports stay with the host
    src = """\
import pssunit_pkg::*;
component pss_top {
    action a {
        exec body {
            mem_poke(64'h1000, mem_peek(64'h2000, 4), 4);
        }
    }
}
"""
    text = sv_api.write(str(_build(tmp_path, "bd", src, "--root", "pss_top")))
    assert ("pure virtual task mem_poke(input bit [63:0] addr, "
            "input bit [63:0] data, input int size);") in text
    assert '"mem_poke": pss_imp.mem_poke(' in text
    # a target import with a result is a task too: it may take time
    assert ("pure virtual task mem_peek(output bit [63:0] status, "
            "input bit [63:0] addr, input int size);") in text
    assert '"mem_peek": ' in text and "pss_imp.mem_peek(r, " in text


#: target imports with a result, called in each place a call may stand
BLOCKING_RET = """\
import function bit[32] cfg(bit[32] a);
import target function bit[32] rd(bit[32] a);
import target function void check(bit[32] a, bit[32] d);
component pss_top {
    action rd_a {
        rand bit[32] a;
        exec body { bit[32] d = rd(a); check(a + 0x100, d); }
    }
    action par_a {
        activity {
            parallel { do rd_a with { a == 0x20; }; do rd_a with { a == 0x10; }; }
        }
    }
    action expr_a {
        exec body {
            check(0x203, rd(1) + rd(2));
            check(cfg(7), 7);
            (void)rd(4);                    // the result dropped
            if (rd(3) == 0x103) { check(0x103, rd(3)); }
            repeat (2) { check(0x105, rd(5)); }
        }
    }
}
"""

BLOCKING_RET_TB = """\
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssc_reg_pkg::*;
  import pss_top_rt_pkg::*;

  class my_imp extends pss_top_imp_base;
    int n, bad;
    virtual function bit [31:0] cfg(input bit [31:0] a);
      return a;
    endfunction
    bit [31:0] done[$];
    virtual task rd(output bit [31:0] status, input bit [31:0] a);
      #(a) status = a + 'h100;
      done.push_back(a);
    endtask
    virtual task check(input bit [31:0] a, input bit [31:0] d);
      n++;
      if (a != d) bad++;
    endtask
  endclass

  initial begin
    string img;
    my_imp imp = new;
    pssvm_if vm;
    pss_top_exp_if t;
    void'($value$plusargs("pssvm.img=%s", img));
    vm = pssvm::load(img);
    t = pss_top_rt::create(vm, imp);
    t.par_a();
    $display("PAR %0d n=%0d bad=%0d first=%0h t=%0t", vm.status(), imp.n,
             imp.bad, imp.done[0], $time);
    t.expr_a();
    $display("EXPR %0d n=%0d bad=%0d reads=%0d t=%0t", vm.status(),
             imp.n, imp.bad, imp.done.size(), $time);
    $finish;
  end
endmodule
"""


@pytest.fixture(scope="module")
def blocking_ret(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("bret"), "b", BLOCKING_RET,
                  "--root", "pss_top", "--export-action", "*")


def test_a_target_import_with_a_result_is_a_task(blocking_ret):
    text = sv_api.write(str(blocking_ret))
    assert ("pure virtual task rd(output bit [31:0] status, "
            "input bit [31:0] a);") in text
    assert "function bit [31:0] rd(" not in text
    # an import that is not `target` stays a function: it takes no time
    assert "function bit [31:0] cfg(" in text


SIM_TB = """\
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssc_reg_pkg::*;
  import dma_c_rt_pkg::*;

  class mem_imp extends dma_c_imp_base;
    bit [31:0] mem[longint unsigned];
    int n_wait;
    string stim;
    virtual task write32(addr_handle_t addr, bit [31:0] data);
      stim = pssvm::stim_id();
      #1 mem[addr] = data;
    endtask
    virtual task wait_done(input bit [7:0] ch);
      #10 n_wait++;
    endtask
  endclass

  class rec implements pssvm_listener;
    int n_err, n_fatal;
    string last;
    virtual function void on_error(pssvm_event e);
      n_err++;
      last = {e.action, " | ", e.located()};
    endfunction
    virtual function void on_fatal(pssvm_event e);
      n_fatal++;
    endfunction
  endclass

  initial begin
    string img, name, s[$];
    pssvm_if vm;
    dma_c_exp_if dma;
    mem_imp imp = new;
    rec r = new;
    pssvm_overrides_t ov;
    pssvm_action acts[$];
    void'($value$plusargs("pssvm.img=%s", img));
    vm = pssvm::load(img);
    vm.add_listener(r);
    vm.roots(s);
    $display("ROOTS %s", s[0]);
    $display("ROOT0 '%s'", vm.root_type());
    dma = dma_c_rt::create(vm, imp, 64'h4000_0000);
    $display("CREATED %0d ROOT %s", dma != null, vm.root_type());
    $display("AGAIN %0d", dma_c_rt::create(vm, imp, 0) == null);
    vm.actions(acts);
    foreach (acts[i]) begin
      acts[i].fields(s);
      $display("ACTION %s %s %s", acts[i].name, s[0], acts[i].field_type(s[0]));
    end
    // typed export methods
    dma.xfer_a(16'd64);
    $display("XFER %0d writes=%0d waits=%0d", vm.status(), imp.mem.size(), imp.n_wait);
    $display("STIM '%s'", imp.stim);
    begin
      bit [7:0] m;
      dma.chan_mask(null, m, 8'd3);
      $display("MASK %0d %0h", vm.status(), m);
    end
    // the interrupt path: a global function, through pss_top
    dma.irq(null, 8'd2);
    $display("IRQ %0d %0h", vm.status(), imp.mem[64'h4000_0010]);
    dma.par_xfer_a(16'd256);
    $display("PAR %0d waits=%0d", vm.status(), imp.n_wait);
    // by name, with overrides
    pssvm::parse_run("xfer_a:sz=8,mode=MEM2PERIPH", name, ov);
    vm.traverse(name, ov);
    $display("BYNAME %0d %s %0d", vm.status(), ov[1].value, ov.size());
    pssvm::parse_run("dma_c::xfer_a:sz=9000", name, ov);
    vm.traverse(name, ov);
    $display("UNSAT %0d errs=%0d", vm.status(), r.n_err);
    $display("LAST %s", r.last);
    vm.traverse("xfer_a", '{'{"sz", "70000"}});
    $display("RANGE %0d errs=%0d %s", vm.status(), r.n_err, vm.error());
    vm.traverse("nope");
    $display("NOPE %0d %s", vm.status(), vm.error());
    $display("FATALS %0d", r.n_fatal);
    $finish;
  end
endmodule
"""


def _env():
    env = dict(os.environ)
    if VERILATOR:
        env["PATH"] = str(Path(VERILATOR).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = cli.sv_pssvm_pythonpath()
    env["PSSC_NO_DAEMON"] = "1"
    return env


def _run_generated_api(dma, tmp_path, impl):
    """Build SIM_TB over the generated API on engine variant `impl` ("py":
    pyvm under pyhdl-if; "c": the C engine over DPI-C) and run it; the run's
    stdout."""
    sv_api.write(str(dma), str(tmp_path / "dma_rt_pkg.sv"))
    (tmp_path / "tb.sv").write_text(SIM_TB)
    out = _simulate(dma, tmp_path, impl)
    assert "ROOTS dma_c" in out and "ROOT0 ''" in out, out
    assert "CREATED 1 ROOT dma_c" in out and "AGAIN 1" in out, out
    assert "ACTION dma_c::par_xfer_a total bit[16]" in out, out
    assert "ACTION dma_c::xfer_a ch.instance_id bit[32]" in out, out
    assert "XFER 1 writes=1 waits=1" in out, out
    # the import object sees the action run behind its request
    assert re.search(r"STIM 'xfer_a#\d+", out), out
    assert "MASK 1 8" in out, out
    assert "IRQ 1 4" in out, out
    assert "PAR 1 waits=3" in out, out
    assert "BYNAME 1 MEM2PERIPH 2" in out, out
    assert "UNSAT 0 errs=2" in out, out      # the second create, then this
    assert re.search(r"LAST dma_c::xfer_a \| \S*dma\.pss:\d+: ", out), out
    assert "RANGE 0 errs=3" in out and "out of range for bit[16]" in out, out
    assert ("NOPE 0 no exported action 'nope'; exported: dma_c::par_xfer_a, "
            "dma_c::xfer_a") in out, out
    assert "FATALS 0" in out, out
    return out


def _simulate(img, tmp_path, impl):
    """Compile tb.sv and dma_rt_pkg.sv in `tmp_path` on engine variant `impl`
    and run them on image `img`; the run's stdout."""
    d = cli.sv_pssvm_dir()
    env = _env()
    if impl == "py":
        share = Path(hdl_if.share())
        lib = Path(hdl_if.libs()[0]).parent
        link = [f"+incdir+{share / 'dpi'}",
                "-LDFLAGS", f"-L{lib}", "-LDFLAGS", "-lpyhdl_if",
                "-LDFLAGS", f"-Wl,-rpath,{lib}", "-LDFLAGS", "-Wl,--export-dynamic",
                "-MAKEFLAGS", f"LDFLAGS=-Wl,--no-as-needed,-L{lib},-lpyhdl_if",
                str(share / "dpi" / "pyhdl_if.sv")]
    else:
        r = subprocess.run([sys.executable, "-m", "pssc", "sv-pssvm-path", "--lib"],
                           capture_output=True, text=True, env=env)
        assert r.returncode == 0, r.stderr
        lib = Path(r.stdout.strip())
        link = ["-LDFLAGS", str(lib), "-LDFLAGS", f"-Wl,-rpath,{lib.parent}"]
        env.pop("PYTHONPATH")
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         *link, f"+incdir+{cli.sv_rt_bc_dir()}",
         str(cli.sv_rt_bc_pkg(impl)), str(d / cli.SV_PSSVM_PKG),
         str(d / "pssc_reg_pkg.sv"), "dma_rt_pkg.sv",
         "tb.sv", "--top-module", "tb"],
        cwd=tmp_path, capture_output=True, text=True, env=env)
    assert r.returncode == 0, r.stderr[-3000:]
    r = subprocess.run([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True,
                       timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    return out


#: an unsatisfiable call names the values its caller fixed
_UNSAT_WHY = (r"LAST dma_c::xfer_a \| \S*dma\.pss:\d+: no values .*"
              r"fixed by the caller: sz=9000")


def _traced_cov(dma, tmp_path, ext):
    """+pssvm.trace=DIR: each traverse (and each typed call) writes a trace,
    named for its action and its count (``ext``: ``ndjson`` on pyvm,
    ``pstrace`` on C), which `pssc cov from-trace` reads; its report."""
    tr = tmp_path / "traces"
    r = subprocess.run([str(tmp_path / "obj" / "simv"), f"+pssvm.img={dma}",
                        f"+pssvm.trace={tr}"],
                       cwd=tmp_path, capture_output=True, text=True,
                       timeout=120, env=_env())
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "BYNAME 1 MEM2PERIPH 2" in out, out
    files = sorted(p.name for p in tr.iterdir())
    assert f"dma_c.xfer_a.1.{ext}" in files, (files, out)
    assert f"PSSVM-TRACE: {tr / f'dma_c.xfer_a.1.{ext}'}" in out, out
    assert cli.main(["cov", "from-trace", str(tr), "--image", str(dma),
                     "-o", str(tmp_path / "sim.json")]) == 0
    rep = json.loads((tmp_path / "sim.json").read_text())
    assert rep, rep
    return rep


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_runs_the_generated_api_native(dma, tmp_path):
    """The generated API runs on the C engine over DPI-C as on pyvm (A10d),
    and +pssvm.trace writes the same per-run traces (G9)."""
    _run_generated_api(dma, tmp_path, "c")
    _traced_cov(dma, tmp_path, "pstrace")


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
@pytest.mark.xfail(strict=True, reason="the C engine reports an unsatisfiable solve "
                   "without pyvm's explanation (A10d)")
def test_verilator_generated_api_explains_unsat_native(dma, tmp_path):
    assert re.search(_UNSAT_WHY, _run_generated_api(dma, tmp_path, "c"))


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_verilator_runs_the_generated_api(dma, tmp_path):
    out = _run_generated_api(dma, tmp_path, "py")
    assert re.search(_UNSAT_WHY, out), out
    _traced_cov(dma, tmp_path, "ndjson")


def _run_blocking_ret(img, tmp_path, impl):
    sv_api.write(str(img), str(tmp_path / "dma_rt_pkg.sv"))
    (tmp_path / "tb.sv").write_text(BLOCKING_RET_TB)
    out = _simulate(img, tmp_path, impl)
    # both reads in flight at once: the shorter, started second, ends first
    assert "PAR 1 n=2 bad=0 first=10 t=32" in out, out
    # 1 + 2, 4, 3, 3, 5, 5: in turn
    assert "EXPR 1 n=7 bad=0 reads=9 t=55" in out, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_a_target_import_with_a_result_blocks_native(
        blocking_ret, tmp_path):
    """It takes time in the simulator and hands back its value, on its own
    thread, wherever the call stands."""
    _run_blocking_ret(blocking_ret, tmp_path, "c")


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_verilator_a_target_import_with_a_result_blocks(blocking_ret, tmp_path):
    _run_blocking_ret(blocking_ret, tmp_path, "py")


def _hashes(path):
    from pssc.image_api import RootApi, root_rows
    from zuspec.be.bc.model import ZbcModel
    m = ZbcModel.from_bytes(path.read_bytes())
    row = root_rows(m)[0]
    r = RootApi(row, m.root_model(row["type"]), lambda n: n)
    return (r.api_hash, r.import_hash, {e.symbol: e.hash for e in r.exports()},
            r.import_sigs)


def test_import_hash_is_the_imports_alone(dma, tmp_path_factory):
    """A newer image that adds an action keeps the import hash (a package
    generated before still binds), and every typed entry's own hash; one
    that adds an import does not."""
    api0, imp0, ents0, sigs0 = _hashes(dma)
    more_action = DMA_B.replace(
        "component dma_c {",
        "component dma_c {\n    action extra_a { exec body { wait_done(1); } }", 1)
    assert more_action != DMA_B
    d1 = tmp_path_factory.mktemp("dma_action")
    api1, imp1, ents1, _ = _hashes(_build(d1, "dma", more_action, "--root", "dma_c"))
    assert imp1 == imp0 and api1 != api0
    assert all(ents1.get(s) == h for s, h in ents0.items())
    more_import = DMA_B.replace(
        "    import target function wait_done;",
        "    import target function wait_done;\n"
        "    function void spare(bit[8] x);\n    import target function spare;", 1)
    assert more_import != DMA_B
    d2 = tmp_path_factory.mktemp("dma_import")
    _, imp2, _, sigs2 = _hashes(_build(d2, "dma", more_import, "--root", "dma_c"))
    assert imp2 != imp0
    # one import at a time: the old ones keep their hashes, the new one is
    # what a package generated before does not serve
    from zuspec.be.bc.model import import_mismatch
    assert {q: sigs2[q] for q in sigs0} == sigs0
    assert import_mismatch(sigs2, sigs0) == ["dma_pkg::spare (not served)"]
    # a package that serves more than the image declares serves it
    assert import_mismatch(sigs0, sigs2) == []
    retyped = DMA_B.replace(
        "    import target function wait_done;",
        "    import target function wait_done;\n"
        "    function void spare(bit[16] x);\n    import target function spare;", 1)
    d3 = tmp_path_factory.mktemp("dma_retyped")
    _, _, _, sigs3 = _hashes(_build(d3, "dma", retyped, "--root", "dma_c"))
    assert import_mismatch(sigs3, sigs2) == ["dma_pkg::spare (signature differs)"]


#: A context's trip through the bench, before and after an engine is loaded.
HANDLE_TB = """
module tb;
  import zsp_rt_bc_pkg::*;
  function automatic void check(string at);
    longint unsigned vs[3] = '{64'd1, 64'h1234_5678_9abc_def0, 64'hffff_ffff_ffff_fffe};
    chandle h = zsp_rt_bc_to_handle(0);
    $display("%s NULL %0d %0d", at, h == null, zsp_rt_bc_from_handle(null));
    foreach (vs[i]) begin
      h = zsp_rt_bc_to_handle(vs[i]);
      $display("%s V%0d %0d", at, i, h != null && zsp_rt_bc_from_handle(h) == vs[i]);
    end
  endfunction
  initial begin
    string img;
    zsp_rt_bc e;
    check("BEFORE");
    void'($value$plusargs("pssvm.img=%s", img));
    e = zsp_rt_bc::load(img);
    $display("LOADED %0d", e != null);
    check("AFTER");
    $finish;
  end
endmodule
"""


def _run_handles(dma, tmp_path, impl):
    sv_api.write(str(dma), str(tmp_path / "dma_rt_pkg.sv"))
    (tmp_path / "tb.sv").write_text(HANDLE_TB)
    out = _simulate(dma, tmp_path, impl)
    assert "LOADED 1" in out, out
    for at in ("BEFORE", "AFTER"):
        assert f"{at} NULL 1 0" in out, out
        for i in range(3):
            assert f"{at} V{i} 1" in out, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_a_context_converts_to_a_chandle_and_back_native(dma, tmp_path):
    _run_handles(dma, tmp_path, "c")


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_verilator_a_context_converts_to_a_chandle_and_back(dma, tmp_path):
    _run_handles(dma, tmp_path, "py")


HANDLES_PSS = """
import addr_reg_pkg::*;
typedef addr_handle_t my_addr_t;
typedef chandle my_h_t;
import target function void h(chandle c, my_h_t m);
import target function void a(addr_handle_t p, my_addr_t q);
struct s_s { addr_handle_t p; chandle c; }
component pss_top {
  action a_a { exec body { } }
}
function chandle f(chandle c, addr_handle_t p, const s_s s) { return c; }
export target function f;
function addr_handle_t g(addr_handle_t p) { return p; }
export target function g;
"""


def test_the_image_tells_an_address_from_a_handle(tmp_path):
    """LRM table D.7: a chandle is an SV chandle; an addr_handle_t is an
    address, though PSS declares it as a typedef of chandle."""
    from zuspec.be.bc.model import ZbcModel
    m = ZbcModel.from_bytes(_build(tmp_path, "h", HANDLES_PSS, "--root", "pss_top").read_bytes())
    imps = m.imports
    addr = lambda ps: {n: d.get("addr", False) for n, d in ps}
    assert addr(imps["h"]["params"]) == {"c": False, "m": False}
    assert addr(imps["a"]["params"]) == {"p": True, "q": True}
    f, g = m.entries["f"], m.entries["g"]
    assert addr(f.params) == {"c": False, "p": True, "s.p": True, "s.c": False}
    assert "addr" not in f.returns and g.returns["addr"] is True


def test_a_handle_is_an_sv_chandle_in_the_api(tmp_path):
    """Handles convert on both sides; addresses stay addr_handle_t."""
    src = HANDLES_PSS + """
import target function chandle ht(int n);
import function chandle hs(int n);
function int twice(int ctxt) { return ctxt * 2; }
export target function twice;
"""
    text = sv_api.write(str(_build(tmp_path, "h", src, "--root", "pss_top")))
    assert "pure virtual task h(input chandle c, input chandle m);" in text
    assert "pure virtual task a(input addr_handle_t p, input addr_handle_t q);" in text
    assert "pss_imp.h(zsp_rt_bc_to_handle(req.args[0]), zsp_rt_bc_to_handle(req.args[1]));" in text
    # a backstop's result is null
    assert "pure virtual task ht(output chandle status, input int n);" in text
    assert "      status = null;" in text
    assert "pure virtual function chandle hs(input int n);" in text
    assert "      return null;\n    endfunction" in text
    assert "ret = zsp_rt_bc_from_handle(pss_imp.hs(int'(req.args[0])));" in text
    # exported functions: the context, the result, the parameters
    assert ("pure virtual task f(input chandle ctxt, output chandle status, "
            "input chandle c, input addr_handle_t p, ") in text
    assert "pss_args.push_back(zsp_rt_bc_from_handle(c));" in text
    assert "status = zsp_rt_bc_to_handle(pss_ret);" in text
    assert ("pure virtual task g(input chandle ctxt, output addr_handle_t status, "
            "input addr_handle_t p);") in text
    # a PSS parameter may be called ctxt
    assert ("pure virtual task twice(input chandle pss_ctxt, output int status, "
            "input int ctxt);") in text
    assert "pss_ret, zsp_rt_bc_from_handle(pss_ctxt));" in text


#: The interrupt-driven DMA of LRM 20.4.2 (Examples 300 and 301): run_start
#: gives the bench its context, and the bench's interrupt handler calls the
#: exported dma_isr in it. `probe` and `other_a` are this test's.
ISR_PSS = """\
import executor_pkg::*;
import sync_pkg::*;
import target function void irq_register(chandle ctxt);
import target function void dma_program(bit[8] chan, bit[64] src, bit[64] dst, bit[32] len);
import target function void dma_start(bit[8] chan);
import target function bit[32] dma_ack_irq(bit[8] chan);
import target function void done(bit[8] chan, bit[32] status);
import target function void hold(bit[32] ns);
component dma_c {
    static const int NCHAN = 4;
    channel_c<bit[32]> completion[NCHAN];
    channel_c<int> n_isr;            // one item: the count
    action xfer_a {
        rand bit[8] chan;
        rand bit[32] len;
        constraint chan < NCHAN;
        exec body {
            dma_program(chan, 0x1000, 0x2000, len);
            dma_start(chan);
            bit[32] status = comp.completion[chan].get();
            done(chan, status);
        }
    }
}
component pss_top {
    dma_c dma;
    exec run_start { irq_register(executor().get_context()); }
    action pair_a {
        activity { parallel {
            do dma_c::xfer_a with { chan == 1; len == 40; };
            do dma_c::xfer_a with { chan == 3; len == 20; };
        } }
    }
    action other_a { exec body { hold(500); } }
}
function void dma_isr(bit[8] chan) {
    int n = 0;
    (void)pss_top.dma.n_isr.try_get(n);
    (void)pss_top.dma.n_isr.try_put(n + 1);
    (void)pss_top.dma.completion[chan].try_put(dma_ack_irq(chan));
}
export target function dma_isr;
function int probe() {
    int n = 0;
    if (pss_top.dma.n_isr.try_get(n)) { (void)pss_top.dma.n_isr.try_put(n); }
    return n;
}
export target function probe;
"""

ISR_TB = """\
`timescale 1ns/1ns
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pss_top_rt_pkg::*;

  pss_top_exp_if e;
  pssvm_if       vm;

  class bench extends pss_top_imp_base;
    chandle    irq_ctxt[$];          // one per scenario, in starting order
    bit [31:0] len[4];
    virtual task irq_register(input chandle ctxt);
      irq_ctxt.push_back(ctxt);
      $display("REGISTER %0d @%0t", ctxt != null, $time);
    endtask
    virtual task dma_program(input bit [7:0] chan, input bit [63:0] src,
                             input bit [63:0] dst, input bit [31:0] len);
      this.len[chan[1:0]] = len;
    endtask
    virtual task dma_start(input bit [7:0] chan);
      fork
        automatic bit [7:0] c = chan;
        automatic chandle   h = irq_ctxt[0];
        begin                        // the device, then its interrupt
          #(len[c[1:0]]);
          e.dma_isr(h, c);
          $display("ISR %0d status=%0d @%0t", c, vm.status(), $time);
        end
      join_none
    endtask
    virtual task dma_ack_irq(output bit [31:0] status, input bit [7:0] chan);
      status = 32'h100 + chan;
    endtask
    virtual task done(input bit [7:0] chan, input bit [31:0] status);
      $display("DONE %0d %0h @%0t", chan, status, $time);
    endtask
    virtual task hold(input bit [31:0] ns);
      #(ns);
    endtask
  endclass

  task probe(string tag, chandle h);
    int n;
    e.probe(h, n);
    $display("%s n=%0d status=%0d @%0t: %s", tag, n, vm.status(), $time, vm.error());
  endtask

  initial begin
    string img;
    bench  b = new;
    void'($value$plusargs("pssvm.img=%s", img));
    vm = pssvm::load(img);
    e = pss_top_rt::create(vm, b);
    fork
      begin e.pair_a(); $display("PAIR %0d @%0t", vm.status(), $time); end
      begin #10; e.other_a(); end
      begin
        #30;                         // two scenarios are live
        probe("FIRST", b.irq_ctxt[0]);
        probe("SECOND", b.irq_ctxt[1]);
        probe("TWO-NULL", null);
        #70;                         // only other_a is
        probe("ONE-NULL", null);
        probe("ENDED", b.irq_ctxt[0]);
      end
    join
    $finish;
  end
endmodule
"""


def _run_isr(tmp_path, impl):
    img = _build(tmp_path, "isr", ISR_PSS, "--root", "pss_top",
                 "--export-action", "pss_top::*")
    sv_api.write(str(img), str(tmp_path / "dma_rt_pkg.sv"))
    (tmp_path / "tb.sv").write_text(ISR_TB)
    out = _simulate(img, tmp_path, impl)
    # each scenario handed over its own context
    assert re.findall(r"REGISTER (\d) @(\d+)", out) == [("1", "0"), ("1", "10")], out
    # each interrupt woke its own transfer, though other_a started last
    assert re.findall(r"DONE (\d) (\w+) @(\d+)", out) == [
        ("3", "103", "20"), ("1", "101", "40")], out
    assert re.findall(r"ISR (\d) status=(\d) @(\d+)", out) == [
        ("3", "1", "20"), ("1", "1", "40")], out
    assert "PAIR 1 @40" in out, out
    # a context reaches its scenario's model
    assert "FIRST n=1 status=1 @30" in out, out
    assert "SECOND n=0 status=1 @30" in out, out
    # null: refused with two live, the only one otherwise
    assert re.search(r"TWO-NULL n=0 status=0 @30: .*several scenarios are live", out), out
    assert "ONE-NULL n=0 status=1 @100" in out, out
    assert "ENDED n=0 status=0 @100" in out, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_an_interrupt_reaches_its_scenario_native(tmp_path):
    _run_isr(tmp_path, "c")


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_verilator_an_interrupt_reaches_its_scenario(tmp_path):
    _run_isr(tmp_path, "py")
