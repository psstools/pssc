"""pssvm_dpi_shim (P3.3c): pyvm behind the host ABI, for pyhdl-if.

`Engine` is checked in Python on the WB DMA image (no simulator); the SV
side (`zsp_rt_bc` of zsp_rt_bc_pkg's pyvm variant, under `zsp_rt_bc_ctxt`)
runs the same tests under Verilator with an assoc-array memory as the bus;
the same testbenches compile against the C engine's variant.
"""
import json
import re
import time
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from pssc import cli
from pssc.devenv import build_cmd

ROOT = Path(__file__).resolve().parents[2]
SHIM_DIR = ROOT / "src" / "pssc" / "share" / "py"
WB_TESTS = ROOT / "examples" / "op_model" / "tests"

sys.path.insert(0, str(SHIM_DIR))
import pssvm_dpi_shim as shim  # noqa: E402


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
needs_sim = pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                               reason="verilator or pyhdl-if not found")


def _env():
    env = dict(os.environ)
    if VERILATOR:
        env["PATH"] = str(Path(VERILATOR).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = cli.sv_pssvm_pythonpath()
    env["PSSC_NO_DAEMON"] = "1"
    return env


@pytest.fixture(scope="module")
def image(tmp_path_factory):
    out = tmp_path_factory.mktemp("img") / "wb.zbc"
    r = subprocess.run(
        [sys.executable, "-m", "pssc", "build", "@model.f", ".", "--root", "wb_dma_fx_c",
         "-o", str(out)],
        cwd=WB_TESTS, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return out


def _call(eng, entry, mem):
    """Drive one call the way zsp_rt_bc_ctxt.call does; memory is a dict."""
    h = eng.call_start(entry, "")
    assert h > 0, eng.error(0)
    seen = []
    while True:
        st = eng.run(h)
        if st == 0:
            ret = eng.result(h)
            eng.call_end(h)
            return ret, seen
        assert st == 1, (st, eng.error(h))
        while (rid := eng.take(h)) >= 0:
            addr = eng.req_u64(h, rid, "addr") & ((1 << 64) - 1)
            if eng.req_int(h, rid, "kind"):
                mem[addr] = eng.req_u64(h, rid, "data")
                seen.append(("w", addr))
                eng.complete(h, rid, 0)
            else:
                seen.append(("r", addr))
                eng.complete(h, rid, mem.get(addr, 0))


def test_engine_runs_test(image):
    eng = shim.Engine()
    assert eng.load(str(image), "platform=fake") == 0
    eng.share_tree(1)           # as a test runner: bind_dma sets the test up
    mem = {}
    _call(eng, "wb_dma_fx_c::bind_dma", mem)
    _, seen = _call(eng, "wb_dma_fx_c::t_csr_prio_bits", mem)
    assert ("r", 0x10000080) in seen and ("w", 0x10000080) in seen, seen
    assert eng.checks_failed() == 0


def test_engine_lists_tests(image):
    eng = shim.Engine()
    assert eng.load(str(image), "platform=fake") == 0
    names = []
    while eng.test_name(len(names)):
        names.append(eng.test_name(len(names)))
    assert "wb_dma_fx_c::t_csr_prio_bits" in names, names
    assert all(n.startswith("wb_dma_fx_c::t_") for n in names), names   # functions only
    assert eng.test_expect(names.index("wb_dma_fx_c::t_forbidden_mask")) == "fail_on_access"
    assert eng.test_expect(names.index("wb_dma_fx_c::t_csr_prio_bits")) == ""
    assert [eng.hook("setup", 0), eng.hook("setup", 1)] == ["wb_dma_fx_c::bind_dma", ""]
    assert eng.hook("teardown", 0) == "" and eng.test_name(-1) == ""


def test_engine_errors(image):
    eng = shim.Engine()
    assert eng.load(str(image)) == 0
    assert eng.call_start("wb_dma_fx_c::nope", "") == 0
    assert "message" in json.loads(eng.error(0))
    # No platform double: base() cannot be served -> located ERROR.
    h = eng.call_start("wb_dma_fx_c::bind_dma", "")
    assert h > 0
    assert eng.run(h) == -1
    assert json.loads(eng.error(h))["message"]
    assert shim.Engine().load(str(image.parent / "missing.zbc")) == -1


def test_engine_bench_report(image):
    """F2.7b: a bench report (``pssvm_report``) goes to the VM, which
    attributes it to the action in flight (none during a function test);
    an error or fatal counts in ``bench_failed``."""
    eng = shim.Engine()
    assert eng.load(str(image), "platform=fake") == 0
    _call(eng, "wb_dma_fx_c::bind_dma", {})
    h = eng.call_start("wb_dma_fx_c::t_csr_prio_bits", "")
    assert h > 0 and eng.run(h) == 1, eng.error(h)
    js = json.dumps({"severity": "error", "id": "SB", "msg": "mismatch",
                     "keys": {"addr": "0x80"}})
    assert eng.report(h, "uvm", 1500, js) == 0
    assert eng.report(0, "uvm", 1600, json.dumps(
        {"severity": "warning", "msg": "slow"})) == 0
    assert eng.bench_failed() == 1
    err, warn = eng.session.vm.bench_reports
    assert (err["kind"], err["id"], err["msg"], err["time"]) == \
        ("uvm", "SB", "mismatch", 1500)
    assert err["keys"] == {"addr": "0x80"} and err["verdict"] == "fail"
    assert err["stim"] is None and err["in_flight"] == [], err
    assert warn["verdict"] == "record" and eng.bench_failed() == 1
    # the bench names the run: that one, not the newest in flight
    assert eng.report(0, "bench", 0, json.dumps(
        {"severity": "fatal", "keys": {"stim": "x#4"}})) == 0
    assert eng.session.vm.bench_reports[-1]["stim"] == "x#4"
    assert eng.bench_failed() == 2
    assert eng.report(h, "uvm", 0, "[1]") == -1
    assert "not a JSON object" in json.loads(eng.error(h))["message"]


def test_engine_keeps_message_lines_for_sv(image, capsys):
    # bug 22: Python's stdout is not the simulator's, so a printed line
    # landed out of order with the bench's; SV prints them (message_next)
    eng = shim.Engine()
    assert eng.load(str(image), "platform=fake") == 0
    eng.session.vm.out("C3 c")
    assert "C3 c" not in capsys.readouterr().out
    assert eng.message_pop() == "0C3 c" and eng.message_pop() == ""


@pytest.mark.parametrize("stop,texts,why", [
    ('fatal(5, "bad config");', [("2bad config", 5)], "fatal (status 5): bad config"),
    ('error("bad %d", 7);', [], "error: bad 7")])
def test_engine_keeps_the_texts_of_a_failed_load(tmp_path, stop, texts, why):
    """The tree cannot be built: SV reads what was said, and the error, from
    the engine that did not load (zsp_rt_bc_load_failed)."""
    img = _image(tmp_path, "bad", f"""
import std_pkg::*;
component bad_top {{
    exec init_down {{ print("before"); message(LOW, "low"); {stop} }}
    action nop_a {{ exec body {{ print("in body"); }} }}
}}
""", "bad_top", "--api", "--export-action", "*")
    eng = shim.Engine()
    assert eng.load(str(img), "platform=fake") == -1
    assert why in eng.error(0)
    got = []
    while line := eng.message_pop():
        got.append((line, eng.message_level()))
    assert got == [("4before", 0), ("0low", 1)] + texts


def test_attribution_line():
    """F2.10c: a failing bench report puts one line naming its action in
    the simulation log."""
    from zuspec.be.bc.share.py.pssvm_dpi_shim import attribution_line
    r = {"kind": "uvm", "severity": "error", "id": "SB", "stim": "t#0.#2#0",
         "suspects": [{"stim": "t#0.#2#0", "evidence": ["tag", "temporal"]}],
         "in_flight": [{"stim": "t#0", "type": "t_a"},
                       {"stim": "t#0.#2#0", "type": "ch_c::xfer_a"}]}
    assert attribution_line(r) == (
        "PSSVM: uvm error SB: action ch_c::xfer_a pss#t#0.#2#0 (tag,temporal);"
        " in flight: pss#t#0 t_a pss#t#0.#2#0 ch_c::xfer_a")
    assert attribution_line(dict(r, stim=None, in_flight=[])) == \
        "PSSVM: uvm error SB: no PSS action in flight"


def test_sv_pssvm_path_py(capsys):
    assert cli.main(["sv-pssvm-path", "--py"]) == 0
    parts = capsys.readouterr().out.strip().split(os.pathsep)
    assert Path(parts[0]) == ROOT / "src"
    assert (Path(parts[1]) / "pssvm_dpi_shim.py").is_file()
    for f in ("zsp_rt_bc_pkg.sv", "zsp_rt_bc_common.svh", "zsp_rt_bc_if.svh",
              "zsp_rt_bc_defaults.svh"):
        assert (cli.sv_rt_bc_dir() / f).is_file()


def test_pssc_shim_has_the_generated_api():
    """pssc's shim builds the pyhdl-if class from be-bc's method list, as
    be-bc's does: the SV package generated from one serves the other."""
    if hdl_if is None:
        pytest.skip("pyhdl-if not found")
    from zuspec.be.bc.share import rt_bc_api
    names = [n for n, *_ in rt_bc_api.transport()]
    assert all(callable(getattr(shim.ZspRtBcPy, n, None)) for n in names)
    assert all(callable(getattr(shim.Engine, n, None)) for n in names)


TB = r"""
`timescale 1ns/1ns
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;

  class mem_plat extends zsp_rt_bc_platform_if;
    bit [31:0] mem[longint unsigned];
    int n;
    virtual task write32(longint unsigned addr, bit [31:0] data);
      #10; mem[addr] = data; n++;
    endtask
    virtual task read32(longint unsigned addr, output bit [31:0] data);
      #10; data = mem.exists(addr) ? mem[addr] : 32'h0; n++;
    endtask
  endclass

  initial begin
    zsp_rt_bc eng;
    mem_plat plat = new;
    zsp_rt_bc_ctxt ctxt;
    longint unsigned ret;
    bit ok;
    longint unsigned none[$];
    string img;
    void'($value$plusargs("pssvm.img=%s", img));
    eng = pssvm_pkg::pssvm::load(img).runtime();
    void'(eng.share_tree(1));   // as a test runner: bind_dma sets the test up
    ctxt = new(eng, plat);
    ctxt.call("wb_dma_fx_c::bind_dma", "", none, ret, ok);
    $display("BIND ok=%0d", ok);
    ctxt.call("wb_dma_fx_c::t_csr_prio_bits", "", none, ret, ok);
    $display("TEST ok=%0d n=%0d t=%0t failed=%0d", ok, plat.n, $time, eng.checks_failed());
    ctxt.call("wb_dma_fx_c::nope", "", none, ret, ok);
    $display("BAD ok=%0d n=%0d", ok, ctxt.n_errors);
    $finish;
  end
endmodule
"""


RUNNER_TB = r"""
`timescale 1ns/1ns
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;

  class mem_plat extends zsp_rt_bc_platform_if;
    bit [31:0] mem[longint unsigned];
    virtual task write32(longint unsigned addr, bit [31:0] data);
      #10; mem[addr] = data;
    endtask
    virtual task read32(longint unsigned addr, output bit [31:0] data);
      #10; data = mem.exists(addr) ? mem[addr] : 32'h0;
    endtask
  endclass

  initial begin
    mem_plat plat = new;
    zsp_rt_bc_ctxt ctxt;
    pssvm_runner runner;
    string img;
    int failed;
    void'($value$plusargs("pssvm.img=%s", img));
    ctxt = new(pssvm_pkg::pssvm::load(img).runtime(), plat);
    runner = new(ctxt);
    runner.run(failed);
    $display("FAILED=%0d", failed);
    $finish;
  end
endmodule
"""


def _build(tmp_path, tb):
    (tmp_path / "tb.sv").write_text(tb)
    d = cli.sv_pssvm_dir()
    share = Path(hdl_if.share())
    lib = Path(hdl_if.libs()[0]).parent
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{share / 'dpi'}",
         "-LDFLAGS", f"-L{lib}", "-LDFLAGS", "-lpyhdl_if",
         "-LDFLAGS", f"-Wl,-rpath,{lib}", "-LDFLAGS", "-Wl,--export-dynamic",
         # pyhdl-if ahead of the model's archive, so its DPI exports link
         "-MAKEFLAGS", f"LDFLAGS=-Wl,--no-as-needed,-L{lib},-lpyhdl_if",
         str(share / "dpi" / "pyhdl_if.sv"), f"+incdir+{cli.sv_rt_bc_dir()}", str(cli.sv_rt_bc_pkg("py")),
         str(d / "pssvm_pkg.sv"),
         "tb.sv", "--top-module", "tb"],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]


def _sim(tmp_path, *plusargs):
    r = subprocess.run([str(tmp_path / "obj" / "simv"), *plusargs], cwd=tmp_path,
                       capture_output=True, text=True, timeout=120, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


@needs_sim
def test_verilator_runner(tmp_path, image):
    _build(tmp_path, RUNNER_TB)
    out = _sim(tmp_path, f"+pssvm.img={image}", "+pssunit.tests=*prio*")
    assert "PSSVM-TEST: PASS wb_dma_fx_c::t_csr_prio_bits" in out, out
    assert out.count("PSSVM-TEST:") == 1, out
    assert "PSSVM-SUMMARY: 1 passed, 0 failed" in out and "FAILED=0" in out, out
    out = _sim(tmp_path, f"+pssvm.img={image}", "+pssunit.tests=t_csr_*,nope")
    assert out.count("PSSVM-TEST: PASS") == 2, out
    out = _sim(tmp_path, f"+pssvm.img={image}")
    eng = shim.Engine()
    assert eng.load(str(image)) == 0
    n = 0
    while eng.test_name(n):
        n += 1
    assert out.count("PSSVM-TEST:") == n, out
    assert "PSSVM-SUMMARY:" in out, out


@needs_sim
def test_verilator(tmp_path, image):
    _build(tmp_path, TB)
    r = subprocess.run([str(tmp_path / "obj" / "simv"), f"+pssvm.img={image}"], cwd=tmp_path,
                       capture_output=True, text=True, timeout=120, env=_env())
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "BIND ok=1" in out, out
    # one read and one write of the CSR, 10 ns each; the check passes.
    assert "TEST ok=1 n=2 t=20 failed=0" in out, out
    assert "BAD ok=0 n=1" in out, out


# ---- P4.9a: the C engine over DPI-C (no Python in the simulator) -----------

# TB on the C engine's variant (the same SV); imports are logged by name (the
# image's IMPORT table)
DPI_TB = TB.replace(
    "  endclass\n", """    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      $display("IMPORT %s fn=%0d nargs=%0d", req.name, req.fn_id, req.args.size());
      ret = 0;
    endtask
  endclass
""", 1).replace("    $finish;", """    $display("FRESH rc=%0d", eng.fresh());
    $finish;""")


def _build_dpi(tmp_path, tb):
    """Build ``tb`` on the C engine's DPI library (no pyhdl-if)."""
    (tmp_path / "tb.sv").write_text(tb)
    r = subprocess.run([sys.executable, "-m", "pssc", "sv-pssvm-path", "--lib"],
                       capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr
    lib = Path(r.stdout.strip())
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{cli.sv_rt_bc_dir()}", str(cli.sv_rt_bc_pkg("c")),
         str(cli.sv_pssvm_dir() / "pssvm_pkg.sv"), "tb.sv",
         "--top-module", "tb", "-LDFLAGS", str(lib),
         "-LDFLAGS", f"-Wl,-rpath,{lib.parent}"],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]


def _sim_dpi(tmp_path, *plusargs):
    env = _env()
    env.pop("PYTHONPATH")      # no Python in the simulation
    r = subprocess.run([str(tmp_path / "obj" / "simv"), *plusargs], cwd=tmp_path,
                       capture_output=True, text=True, timeout=120, env=env)
    assert r.returncode == 0, r.stdout + r.stderr
    return r.stdout


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_dpi_native(tmp_path, image):
    _build_dpi(tmp_path, DPI_TB)
    out = _sim_dpi(tmp_path, f"+pssvm.img={image}")
    # as the pyvm engine (test_verilator): one CSR read and write, 10 ns each
    assert "BIND ok=1" in out, out
    assert "TEST ok=1 n=2 t=20 failed=0" in out, out
    assert "BAD ok=0 n=1" in out and "no entry named 'wb_dma_fx_c::nope'" in out, out
    # the imports bind_dma and the test make, with their arguments (the fn
    # id is the import's index, which moves when pssunit_pkg gains imports)
    assert re.search(r"IMPORT double_handle fn=\d+ nargs=1", out), out
    assert re.search(r"IMPORT check_capture fn=\d+ nargs=5", out), out
    assert "FRESH rc=0" in out, out


# A1 (c-engine-catchup-plan): two C engines in one simulation, each with its
# own platform, calls interleaved in time; one engine's error is its own
TWO_DPI_TB = DPI_TB[:DPI_TB.index("  initial begin")] + """  initial begin
    zsp_rt_bc e1, e2;
    mem_plat p1 = new, p2 = new;
    zsp_rt_bc_ctxt c1, c2;
    longint unsigned r1, r2;
    bit ok1, ok2;
    longint unsigned no[$];
    string im;
    void'($value$plusargs("pssvm.img=%s", im));
    e1 = zsp_rt_bc::load(im, "seed=1");
    e2 = zsp_rt_bc::load(im, "seed=2");
    $display("LOADED %0d %0d", e1 != null, e2 != null);
    void'(e1.share_tree(1));    // as test runners: bind_dma sets the test up
    void'(e2.share_tree(1));
    c1 = new(e1, p1);
    c2 = new(e2, p2);
    fork
      c1.call("wb_dma_fx_c::bind_dma", "", no, r1, ok1);
      begin #5; c2.call("wb_dma_fx_c::bind_dma", "", no, r2, ok2); end
    join
    fork
      c1.call("wb_dma_fx_c::t_csr_prio_bits", "", no, r1, ok1);
      begin #5; c2.call("wb_dma_fx_c::t_csr_prio_bits", "", no, r2, ok2); end
    join
    $display("TWO ok=%0d,%0d n=%0d,%0d t=%0t", ok1, ok2, p1.n, p2.n, $time);
    c2.call("wb_dma_fx_c::nope", "", no, r2, ok2);
    c1.call("wb_dma_fx_c::bind_dma", "", no, r1, ok1);
    $display("ERR ok=%0d,%0d errors=%0d,%0d", ok1, ok2, c1.n_errors, c2.n_errors);
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_two_dpi_engines(tmp_path, image):
    _build_dpi(tmp_path, TWO_DPI_TB)
    out = _sim_dpi(tmp_path, f"+pssvm.img={image}")
    assert "LOADED 1 1" in out, out
    # each engine does its test's two accesses on its own platform, the
    # second started 5 ns after the first: they overlap in time
    assert "TWO ok=1,1 n=2,2 t=30" in out, out
    assert len(re.findall(r"IMPORT check_capture", out)) == 2, out
    assert "ERR ok=1,0 errors=0,1" in out, out


# A2c: the catalog and API fingerprints through the C variant's DPI, the
# same strings as pyvm's (test_c_engine_catalog checks them over ctypes)
CAT_DPI_TB = DPI_TB[:DPI_TB.index("  initial begin")] + """  initial begin
    zsp_rt_bc e;
    string im, a0;
    void'($value$plusargs("pssvm.img=%s", im));
    e = zsp_rt_bc::load(im, "");
    for (int i = 0; i < 64 && e.root_candidate(i) != ""; i++)
      $display("Q root_candidate %0d %s", i, e.root_candidate(i));
    for (int i = 0; i < 64 && e.action_name(i) != ""; i++)
      $display("Q action_name %0d %s", i, e.action_name(i));
    a0 = e.action_name(0);
    for (int i = 0; i < 64 && e.action_field(a0, i) != ""; i++)
      $display("Q action_field %0d %s", i, e.action_field(a0, i));
    $display("Q action_field_unknown '%s'", e.action_field("nope", 0));
    for (int i = 0; i < 64 && e.instance_type(i) != ""; i++)
      $display("Q instance %0d '%s' %s", i, e.instance_path(i), e.instance_type(i));
    $display("Q api_hash %s", e.api_hash());
    $display("Q import_hash %s", e.import_hash());
    $display("Q import_sigs %s", e.import_sigs());
    $display("Q entry_hash %s", e.entry_hash("wb_dma_fx_c::bind_dma"));
    $display("Q entry_hash_nope '%s'", e.entry_hash("nope"));
    $display("Q api_id %0d %0d", e.api_id("*"), e.api_id("nope"));
    $display("Q api_check '%s'", e.api_check("nope::f(a)"));
    $finish;
  end
endmodule
"""


def _cat_lines(py):
    """CAT_DPI_TB's lines, from pyvm."""
    out = []

    def upto(f):
        r = []
        for i in range(64):
            v = f(i)
            if not v:
                break
            r.append(v)
        return r
    out += [f"Q root_candidate {i} {v}" for i, v in enumerate(upto(py.root_candidate))]
    names = upto(py.action_name)
    out += [f"Q action_name {i} {v}" for i, v in enumerate(names)]
    a0 = names[0] if names else ""
    out += [f"Q action_field {i} {v}"
            for i, v in enumerate(upto(lambda i: py.action_field(a0, i)))]
    out.append(f"Q action_field_unknown '{py.action_field('nope', 0)}'")
    out += [f"Q instance {i} '{py.instance_path(i)}' {t}"
            for i, t in enumerate(upto(py.instance_type))]
    out += [f"Q api_hash {py.api_hash()}", f"Q import_hash {py.import_hash()}",
            f"Q import_sigs {py.import_sigs()}",
            f"Q entry_hash {py.entry_hash('wb_dma_fx_c::bind_dma')}",
            f"Q entry_hash_nope '{py.entry_hash('nope')}'",
            f"Q api_id {py.api_id('*')} {py.api_id('nope')}",
            f"Q api_check '{py.api_check('nope::f(a)')}'"]
    return out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_catalog_dpi_native(tmp_path, image):
    _build_dpi(tmp_path, CAT_DPI_TB)
    out = _sim_dpi(tmp_path, f"+pssvm.img={image}")
    got = [ln for ln in out.splitlines() if ln.startswith("Q ")]
    py = shim.Engine()
    assert py.load(str(image), "platform=fake") == 0
    want = _cat_lines(py)
    # the WB fixture exports no actions; the small image's are in
    # test_c_engine_catalog
    assert "Q root_candidate 0 wb_dma_fx_c" in want
    assert sum(ln.startswith("Q instance ") for ln in want) > 3, want
    assert want[-7].startswith("Q api_hash ") and len(want[-7]) > 20, want
    assert got == want


# RUNNER_TB on the C engine: the image's test list and check ledger are read
# from its plain-text META document (build_cmd.NATIVE)
RUNNER_DPI_TB = RUNNER_TB

FAIL_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
component c_x : fixture_c {
    rt_c rt;
    @pssunit_pkg::test
    function void t_ok() { rt.check_eq_int(1, 1, "one"); }
    @pssunit_pkg::test
    function void t_bad() { rt.check_eq_int(1, 2, "two"); }
}
"""


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_runner_dpi_native(tmp_path, image):
    _build_dpi(tmp_path, RUNNER_DPI_TB)
    out = _sim_dpi(tmp_path, f"+pssvm.img={image}", "+pssunit.tests=*prio*")
    assert "PSSVM-TEST: PASS wb_dma_fx_c::t_csr_prio_bits" in out, out
    assert out.count("PSSVM-TEST:") == 1, out
    assert "PSSVM-SUMMARY: 1 passed, 0 failed" in out and "FAILED=0" in out, out
    # every test of the image, as build_cmd lists them for the C engine
    out = _sim_dpi(tmp_path, f"+pssvm.img={image}")
    model, _ = build_cmd.read(str(image))
    n = model.meta[build_cmd.NATIVE].count("test\t")
    assert n > 1 and out.count("PSSVM-TEST:") == n, out
    # a failing check is counted against its test
    bad = _image(tmp_path, "bad", FAIL_PSS, "c_x")
    out = _sim_dpi(tmp_path, f"+pssvm.img={bad}")
    assert "PSSVM-TEST: PASS c_x::t_ok" in out, out
    assert "PSSVM-TEST: FAIL c_x::t_bad" in out, out
    assert "PSSVM-SUMMARY: 1 passed, 1 failed" in out and "FAILED=1" in out, out


# ---- P3.8b: a fresh tree and a reset between tests (T3.8) ------------------

FRESH_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
component c_f : fixture_c {
    rt_c rt;
    int cnt;
    @pssunit_pkg::test
    function void t_a() { cnt = cnt + 1; rt.check_eq_int(cnt, 1, "clean"); }
    @pssunit_pkg::test
    function void t_b() { cnt = cnt + 1; rt.check_eq_int(cnt, 1, "clean"); }
    @pssunit_pkg::test
    function void t_c() { cnt = cnt + 1; rt.check_eq_int(cnt, 1, "clean"); }
}
"""

SESSION_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
component s_f : fixture_c {
    rt_c rt;
    int booted;
    int cnt;
    @pssunit_pkg::session
    function void boot() { booted = booted + 1; }
    @pssunit_pkg::test
    function void t_a() { cnt = cnt + 1; rt.check_eq_int(booted, 1, "booted"); }
    @pssunit_pkg::test
    function void t_b() { cnt = cnt + 1; rt.check_eq_int(cnt, 2, "shared"); }
}
"""

# RUNNER_TB with a platform that counts its resets (`+no_reset`: can_reset 0)
RESET_TB = RUNNER_TB.replace("""  endclass
""", """    int n_reset;
    bit no_reset = $test$plusargs("no_reset");
    virtual task reset();
      #5; n_reset++;
    endtask
    virtual function bit can_reset();
      return !no_reset;
    endfunction
  endclass
""", 1).replace("""    $display("FAILED=%0d", failed);""",
                """    $display("FAILED=%0d RESETS=%0d", failed, plat.n_reset);""")


def _image(tmp_path, name, text, root, *args):
    (tmp_path / f"{name}.pss").write_text(text)
    out = tmp_path / f"{name}.zbc"
    r = subprocess.run(
        [sys.executable, "-m", "pssc", "build", f"{name}.pss", "--root", root,
         "-o", str(out), *args],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return out


@needs_sim
def test_verilator_fresh_tree_and_reset_between_tests(tmp_path):
    fresh = _image(tmp_path, "fresh", FRESH_PSS, "c_f")
    sess = _image(tmp_path, "sess", SESSION_PSS, "s_f")
    _build(tmp_path, RESET_TB)
    # every test on a clean model, the platform reset before each but the first
    out = _sim(tmp_path, f"+pssvm.img={fresh}")
    assert out.count("PSSVM-TEST: PASS") == 3, out
    assert "FAILED=0 RESETS=2" in out, out
    assert "PSSVM-SUMMARY: 3 passed, 0 failed\n" in out, out
    # a platform that cannot reset: one test per simulation
    out = _sim(tmp_path, f"+pssvm.img={fresh}", "+no_reset", "+pssunit.tests=t_b,t_c")
    assert "PSSVM-TEST: PASS c_f::t_b" in out, out
    assert ("PSSVM-TEST: SKIP c_f::t_c (platform cannot reset: one test per sim)"
            in out), out
    assert "PSSVM-SUMMARY: 1 passed, 0 failed, 1 skipped" in out, out
    assert "FAILED=0 RESETS=0" in out, out
    # session functions: run once, then the tests share model and design
    out = _sim(tmp_path, f"+pssvm.img={sess}")
    assert out.count("PSSVM-TEST: PASS") == 2, out
    assert "FAILED=0 RESETS=0" in out, out
    # ... even on a platform that cannot reset
    out = _sim(tmp_path, f"+pssvm.img={sess}", "+no_reset")
    assert out.count("PSSVM-TEST: PASS") == 2 and "SKIP" not in out, out


def test_engine_fresh_rebuilds_the_tree(tmp_path):
    eng = shim.Engine()
    assert eng.load(str(_image(tmp_path, "fresh", FRESH_PSS, "c_f"))) == 0
    eng.share_tree(1)           # as a test runner; `fresh` keeps it
    assert eng.hook("session", 0) == ""
    for i in range(2):
        h = eng.call_start("c_f::t_a", "")
        assert eng.run(h) == 0, eng.error(h) or eng.error(0)
        eng.call_end(h)
        assert eng.checks_failed() == i      # the second run sees cnt == 2
    assert eng.fresh() == 0
    assert eng.checks_failed() == 0
    h = eng.call_start("c_f::t_a", "")
    assert eng.run(h) == 0
    eng.call_end(h)
    assert eng.checks_failed() == 0


@pytest.mark.parametrize("decl, use", [
    ("%s", ""),
    ("package my_pkg { %s }", "import my_pkg::*;"),
], ids=["global", "package"])
def test_a_users_import_named_as_a_library_one_goes_to_the_host(
        tmp_path, decl, use):
    """A user's own ``check`` is the bench's, not pssunit_pkg's."""
    (tmp_path / "m.pss").write_text(
        decl % "import target function void check(bit[32] a, bit[32] b);" + """
component pss_top {
    %s
    action a { exec body { check(7, 8); } }
}
""" % use)
    r = subprocess.run([sys.executable, "-m", "pssc", "build", "m.pss", "--api",
                        "--root", "pss_top", "--export-action", "pss_top::a",
                        "-o", "m.zbc"], cwd=tmp_path, capture_output=True,
                       text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    eng = shim.Engine()
    assert eng.load(str(tmp_path / "m.zbc"), "") == 0, eng.error(0)
    k = eng.call_obj(eng.new_obj("pss_top::a", eng.new_obj("pss_top", 0)), "")
    assert eng.run(k) == 1, eng.error(k)
    rid = eng.take(k)
    assert eng.req_str(k, rid, "name") == "check"
    assert [eng.req_arg(k, rid, i) for i in range(2)] == [7, 8]
    assert eng.complete(k, rid, 0) == 0
    assert eng.run(k) == 0, eng.error(k)
    # the library's own are still answered here
    names = eng.session.vm.import_provider.qnames
    fn = next(i for i, q in names.items() if q == "pssunit_pkg::require")
    assert eng._local(fn)


@needs_sim
def test_engine_maps_executor_ids_to_paths(tmp_path):
    """F5.4a2: a request's ``executor`` is an index into the image's
    executors; ``exec_path``/``exec_id`` (SV ``zsp_rt_bc``) map it."""
    from .integration.test_bc_exec_ids import _SRC
    init = "set_executor(core);"
    eng = shim.Engine()
    assert eng.exec_id("d0.core") == -1 and eng.exec_path(0) == ""   # no image
    src = (_SRC % (init, init)).replace(
        "component pss_top {", "import pssunit_pkg::*;\n"
        "component pss_top : fixture_c {\n"
        "    @pssunit_pkg::test\n    function void t() { }")
    img = _image(tmp_path, "execs", src, "pss_top")
    assert eng.load(str(img)) == 0, eng.error(0)
    assert [eng.exec_path(i) for i in range(3)] == ["d0.core", "d1.core", ""]
    assert [eng.exec_id(p) for p in ("d0.core", "d1.core", "no.such")] == [0, 1, -1]
    assert eng.exec_path(-1) == ""


# ---- P4.9d2: server mode on the C engine (no Python in the simulator) -------

def _channel():
    """test_devenv_sim_channel's daemon fixture and helpers."""
    sys.path.insert(0, str(Path(__file__).resolve().parent))
    import test_devenv_sim_channel as ch
    return ch


@pytest.fixture
def pssd():
    """A daemon serving in a thread on a short /tmp socket."""
    import tempfile
    import threading
    from pssc.devenv import daemon
    d = tempfile.mkdtemp(prefix="pssd", dir="/tmp")    # AF_UNIX path limit
    dm = daemon.Daemon(d, os.path.join(d, "w.sock"), idle=60)
    t = threading.Thread(target=dm.serve, daemon=True)
    t.start()
    _channel()._wait(lambda: os.path.exists(dm.sim_path))
    yield dm
    dm._stop = True
    t.join(5)
    shutil.rmtree(d, ignore_errors=True)


def _serve_dpi(tmp_path, pssd, img, name):
    """RUNNER_DPI_TB serving as ``name`` on the daemon ``pssd``: (Popen, the
    registry's session)."""
    from pssc.devenv.sim.registry import REGISTRY
    ch = _channel()
    _build_dpi(tmp_path, RUNNER_DPI_TB)
    env = _env()
    env.pop("PYTHONPATH")      # no Python in the simulation
    env["PSSC_SIM_SOCKET"] = pssd.sim_path
    p = subprocess.Popen([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}",
                          f"+pssvm.serve={name}"], cwd=tmp_path, env=env,
                         stdout=subprocess.PIPE, stderr=subprocess.STDOUT, text=True)
    ch._wait(lambda: len(REGISTRY) == 1 or p.poll() is not None, 60)
    assert p.poll() is None, p.stdout.read()
    return p, REGISTRY.get(name)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_serve_dpi_native(pssd, tmp_path, image, capsys):
    """As test_devenv_sim_channel's test_verilator_serve, on the C engine:
    register, ping/info, an unsupported command, runs with test events
    carrying sim time, end."""
    from pssc.devenv.sim.registry import REGISTRY
    ch = _channel()
    p, s = _serve_dpi(tmp_path, pssd, image, "tbN")
    try:
        (row,) = REGISTRY.list()
        assert row["name"] == "tbN" and row["pid"] == p.pid, row
        assert row["image"] == str(image), row
        assert s.request("ping")["body"] == {"pid": p.pid}
        info = s.request("info")["body"]
        assert info["name"] == "tbN" and info["protocol"] == 1, info
        assert info["cwd"] == str(tmp_path), info
        assert s.request("load")["error"]["code"] == "unsupported"
        assert s.request("resume")["error"]["message"].startswith("not held")
        r = ch._sim(capsys, pssd, "run", "*prio*", "--timeout", "60")
        assert r["passed"] == 1 and r["failed"] == 0, r
        (t1,) = r["tests"]
        assert (t1["name"], t1["status"]) == ("wb_dma_fx_c::t_csr_prio_bits", "pass"), r
        assert t1["t"] > 0, r
        r = ch._sim(capsys, pssd, "run", "t_csr_*", "nope", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (2, 0), r
        ev = ch._sim(capsys, pssd, "log")["events"]
        assert [(e["event"], e["body"]["status"]) for e in ev] == [("test", "pass")] * 3, ev
        assert ch._sim(capsys, pssd, "end")["ok"]
        out, _ = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    assert f"PSSVM-SERVE: {row['id']}" in out and "PSSVM-SERVE: end" in out, out
    assert out.count("PSSVM-TEST: PASS") == 3 and "FAILED=0" in out, out
    ch._wait(lambda: len(REGISTRY) == 0)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_debug_dpi_native(pssd, tmp_path, capsys):
    """As test_devenv_sim_channel's test_shim_debug_stops_inside_a_call, on
    the C engine: ``debug`` puts the C stub on, attached with ``entry:
    false``; a breakpoint holds the testbench's call (and sim time) until
    ``continue``; ``debug`` off: the next run goes straight through."""
    ch = _channel()
    img = ch._rl_image(tmp_path, 4)
    image, _, _ = build_cmd.load(str(img))
    coro = image.model.entries["tests_c::t_v"].coro
    p, s = _serve_dpi(tmp_path, pssd, img, "tbG")
    try:
        assert s.request("debug", {"on": True})["body"]["image"] == str(img)
        r = s.request("attach", {"version": 1, "entry": False})
        assert r["ok"] and r["body"]["engine"] == "c", r
        r = s.request("set_pc_breaks", {"breaks": [{"id": 1, "coro": coro, "pc": 0}]})
        assert r["body"]["breaks"][0]["verified"], r
        t, res = ch._in_thread(lambda: ch._sim(capsys, pssd, "run", "t_v",
                                               "--timeout", "60"))
        ev = ch._next_stub_event(s, "stopped", 60)
        assert ev["body"]["reason"] == "breakpoint", ev
        assert "t" in ev["body"], ev
        time.sleep(0.3)
        assert t.is_alive() and p.poll() is None      # the call is held
        th = s.request("threads")
        assert th["ok"] and th["body"]["threads"], th
        assert s.request("continue")["ok"]
        t.join(60)
        assert (res["r"]["passed"], res["r"]["failed"]) == (0, 1), res
        assert s.request("debug", {"on": False})["ok"]
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (0, 1), r
        assert ch._sim(capsys, pssd, "end")["ok"]
        out, _ = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    m = re.search(r"PSSVM-TEST: FAIL tests_c::t_v @(\d+)\.\.(\d+)", out)
    assert m and m.group(1) == m.group(2), out      # no sim time across the stop


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_reload_dpi_native(pssd, tmp_path, capsys):
    """As test_devenv_sim_channel's test_verilator_reload, on the C engine
    (P4.9e3): a failing test, a fix, ``pssc sim reload``, the same test
    passing in the same process; a tree change under ``--strict`` is refused
    and changes nothing, and without it is taken (P4.9e2)."""
    from pssc.devenv import sim_cmd
    ch = _channel()
    img = ch._rl_image(tmp_path, 4)
    p, s = _serve_dpi(tmp_path, pssd, img, "tbR")
    try:
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (0, 1), r
        ch._rl_image(tmp_path, 5)
        assert sim_cmd.main(["reload", "--timeout", "60"], path=pssd.path) == 0
        out = capsys.readouterr().out
        assert "generation 1 -> 2" in out, out
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (1, 0), r
        ch._rl_image(tmp_path, 5, more=True)
        r = ch._sim(capsys, pssd, "reload", str(img), "--strict", "--timeout", "60")
        assert not r["ok"] and r["refused"]["reason"] == "structure", r
        assert r["error"].startswith("reload refused (structure)"), r
        assert s.request("info")["body"]["image"] == str(img)
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (1, 0), r     # still generation 2
        # without --strict the new tree is taken, state moving by path (P4.9e2)
        assert sim_cmd.main(["reload", "--timeout", "60"], path=pssd.path) == 0
        out = capsys.readouterr().out
        assert "generation 2 -> 3" in out, out
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "60")
        assert (r["passed"], r["failed"]) == (1, 0), r
        assert ch._sim(capsys, pssd, "list")["sessions"][0]["pid"] == p.pid
        assert ch._sim(capsys, pssd, "end")["ok"]
        out, _ = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    assert "PSSVM-TEST: FAIL tests_c::t_v" in out, out
    assert out.count("PSSVM-TEST: PASS tests_c::t_v") == 3, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_dbg_on_fail_dpi_native(pssd, tmp_path, capsys):
    """As test_devenv_sim_channel's test_verilator_dbg_on_fail, on the C
    engine: a failing test holds the simulation (it registers, a `held`
    event, ``run`` refused); the debugger is put on while held and a
    breakpoint stops the rerun (``pssc sim resume --rerun``); a plain
    ``resume`` then lets the run go on, and the test counts once."""
    from pssc.devenv.sim.registry import REGISTRY
    ch = _channel()
    img = ch._rl_image(tmp_path, 4)
    image, _, _ = build_cmd.load(str(img))
    coro = image.model.entries["tests_c::t_v"].coro
    _build_dpi(tmp_path, RUNNER_DPI_TB)
    env = _env()
    env.pop("PYTHONPATH")      # no Python in the simulation
    env["PSSC_SIM_SOCKET"] = pssd.sim_path
    p = subprocess.Popen([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}",
                          "+pssunit.tests=t_v", "+pssvm.dbg_on_fail=1"], cwd=tmp_path,
                         env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    try:
        ch._wait(lambda: len(REGISTRY) == 1 or p.poll() is not None, 60)
        assert p.poll() is None, p.stdout.read()
        ch._wait(lambda: any(e["event"] == "held" for e in
                             ch._sim(capsys, pssd, "log")["events"]), 30)
        r = ch._sim(capsys, pssd, "run", "t_v", "--timeout", "10")
        assert not r["ok"] and "held" in r["error"], r
        (row,) = REGISTRY.list()
        s = REGISTRY.get(row["name"])
        assert s.request("debug", {"on": True})["ok"]
        r = s.request("attach", {"version": 1, "entry": False})
        assert r["ok"] and r["body"]["engine"] == "c", r
        r = s.request("set_pc_breaks", {"breaks": [{"id": 1, "coro": coro, "pc": 0}]})
        assert r["body"]["breaks"][0]["verified"], r
        r = ch._sim(capsys, pssd, "resume", "--rerun")
        assert r["ok"] and r["rerun"] and r["why"] == "tests_c::t_v", r
        ev = ch._next_stub_event(s, "stopped", 60)
        assert ev["body"]["reason"] == "breakpoint", ev
        assert s.request("continue")["ok"]
        ch._wait(lambda: sum(e["event"] == "held" for e in
                             ch._sim(capsys, pssd, "log")["events"]) == 2, 30)
        assert s.request("debug", {"on": False})["ok"]
        r = ch._sim(capsys, pssd, "resume")
        assert r["ok"] and not r["rerun"], r
        out, _ = p.communicate(timeout=60)
    finally:
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    assert out.count("PSSVM-DBG: held tests_c::t_v") == 2, out
    assert "PSSVM-SUMMARY: 0 passed, 1 failed" in out, out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_attach_dpi_native(pssd, tmp_path, capsys):
    """As test_devenv_sim_channel's test_verilator_attach, on the C engine
    and through the CLI: ``pssc sim attach``, then ``pssc dbg break add
    FILE:LINE`` and ``continue`` stop the testbench's call at the line and
    hold sim time; ``pssc dbg end`` detaches."""
    from pssc.devenv.debug.sessions import REGISTRY as DBG
    ch = _channel()
    img = ch._rl_image(tmp_path, 4)
    p, _ = _serve_dpi(tmp_path, pssd, img, "tbA")
    try:
        sid = ch._sim(capsys, pssd, "attach")["dbg"]
        assert ch._dbg(capsys, "break", "add", f"{tmp_path / 'dut.pss'}:2",
                       "--session", sid)["breakpoint"]["verified"]
        t, res = ch._in_thread(lambda: ch._sim(capsys, pssd, "run", "t_v",
                                               "--timeout", "60"))
        stop = ch._dbg(capsys, "continue", "--session", sid, "--timeout", "30")
        assert (stop["event"], stop["reason"]) == ("stopped", "breakpoint"), stop
        time.sleep(0.5)                          # held: the sim waits
        assert t.is_alive() and p.poll() is None
        bt = ch._dbg(capsys, "bt", "--session", sid)
        assert bt["frames"], bt
        r = ch._dbg(capsys, "continue", "--session", sid, "--timeout", "1")
        assert r["event"] == "running", r
        t.join(60)
        assert (res["r"]["passed"], res["r"]["failed"]) == (0, 1), res
        assert ch._dbg(capsys, "end", "--session", sid)["ended"]
        assert ch._sim(capsys, pssd, "end")["ok"]
        out, _ = p.communicate(timeout=60)
    finally:
        DBG.end_all()
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    m = re.search(r"PSSVM-TEST: FAIL tests_c::t_v @(\d+)\.\.(\d+)", out)
    assert m and m.group(1) == m.group(2), out


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_verilator_dbg_start_dpi_native(pssd, tmp_path, capsys):
    """``+pssvm.dbg_start=1`` on the C engine, in a testbench that does not
    serve: the engine holds after loading (it registers, a `held` event);
    ``pssc sim attach``, a breakpoint and ``pssc sim resume``; the test's
    call then stops at the breakpoint with nobody polling the server, and
    ``pssc dbg continue`` lets it finish."""
    from pssc.devenv.debug.sessions import REGISTRY as DBG
    from pssc.devenv.sim.registry import REGISTRY
    ch = _channel()
    img = ch._rl_image(tmp_path, 4)
    _build_dpi(tmp_path, RUNNER_DPI_TB)
    env = _env()
    env.pop("PYTHONPATH")      # no Python in the simulation
    env["PSSC_SIM_SOCKET"] = pssd.sim_path
    p = subprocess.Popen([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}",
                          "+pssunit.tests=t_v", "+pssvm.dbg_start=1"], cwd=tmp_path,
                         env=env, stdout=subprocess.PIPE,
                         stderr=subprocess.STDOUT, text=True)
    try:
        ch._wait(lambda: len(REGISTRY) == 1 or p.poll() is not None, 60)
        assert p.poll() is None, p.stdout.read()
        ch._wait(lambda: any(e["event"] == "held" for e in
                             ch._sim(capsys, pssd, "log")["events"]), 30)
        sid = ch._sim(capsys, pssd, "attach")["dbg"]
        assert ch._dbg(capsys, "break", "add", f"{tmp_path / 'dut.pss'}:2",
                       "--session", sid)["breakpoint"]["verified"]
        r = ch._sim(capsys, pssd, "resume")
        assert r["ok"] and r["why"] == "start", r
        stop = ch._dbg(capsys, "continue", "--session", sid, "--timeout", "30")
        assert (stop["event"], stop["reason"]) == ("stopped", "breakpoint"), stop
        assert p.poll() is None
        assert ch._dbg(capsys, "bt", "--session", sid)["frames"]
        ch._dbg(capsys, "continue", "--session", sid, "--timeout", "1")
        out, _ = p.communicate(timeout=60)
    finally:
        DBG.end_all()
        if p.poll() is None:
            p.kill()
    assert p.returncode == 0, out
    assert "PSSVM-DBG: held start @0" in out, out
    assert "PSSVM-SUMMARY: 0 passed, 1 failed" in out, out


# ---- F6.3b2b2: an SV platform returns strings from imports (pyvm) ----------

STR_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
struct named_t { string name; bit[8] id; }
import function string host_name(int x);
import function named_t host_named(int x);
component c_tb : fixture_c {
    @pssunit_pkg::test
    function void t_str() {
        string s = host_name(3);
        bool ok = s == "dev3";          // TODO: check(s == "dev3") fails to lower
        check(ok, "scalar");
        check_eq(s.size(), 4, "size");
        named_t n = host_named(2);
        ok = n.name == "n2";
        check(ok, "field");
        check_eq(n.id, 7, "id");
    }
}
"""

# call_import answers a string in `req.ret_s[leaf]`; a struct's other
# fields go in `req.rets` as usual (named_t: leaf 0 name, leaf 1 id).
STR_TB = RUNNER_TB.replace("  endclass\n", """    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      ret = 0;
      if (req.name == "host_name") req.ret_s[0] = $sformatf("dev%0d", req.args[0]);
      else if (req.name == "host_named") begin
        req.ret_s[0] = $sformatf("n%0d", req.args[0]);
        req.rets.push_back(0);
        req.rets.push_back(7);
      end
    endtask
  endclass
""", 1)


def _str_image(tmp_path):
    (tmp_path / "s.pss").write_text(STR_PSS)
    img = tmp_path / "s.zbc"
    r = subprocess.run([sys.executable, "-m", "pssc", "build", "s.pss", "--root", "c_tb",
                        "-o", str(img)], cwd=tmp_path, capture_output=True,
                       text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return img


def test_engine_string_ret_needs_a_call(tmp_path):
    eng = shim.Engine()
    assert eng.load(str(_str_image(tmp_path))) == 0
    assert eng.string_ret(99, 0, 0, "x") != 0       # no such call


@needs_sim
def test_verilator_import_returns_string(tmp_path):
    img = _str_image(tmp_path)
    _build(tmp_path, STR_TB)
    out = _sim(tmp_path, f"+pssvm.img={img}")
    assert "PSSVM-TEST: PASS c_tb::t_str" in out, out
    assert "PSSVM-SUMMARY: 1 passed, 0 failed" in out, out


TWO_ACTIONS_PSS = """\
import addr_reg_pkg::*;
import pssunit_pkg::*;
component pss_top : fixture_c {
    @pssunit_pkg::test
    function void t() { }
    action a1 { exec body { write32(make_handle_from_handle(0, 0x100), 1); } }
    action a2 { exec body { write32(make_handle_from_handle(0, 0x104), 2); } }
}
"""


def _req_all(eng, h, rid):
    """``req_all`` (one crossing for SV's ``request``) is the per-field
    accessors' answers in ``REQ_FIELDS`` order, then the arguments."""
    from zuspec.be.bc.share.rt_bc_api import REQ_FIELDS
    get = {"int": eng.req_int, "u64": eng.req_u64, "str": eng.req_str}
    t = eng.req_all(h, rid)
    assert t == (tuple(get[k](h, rid, f) for f, k, _ in REQ_FIELDS)
                 + tuple(eng.req_arg(h, rid, i)
                         for i in range(eng.req_nargs(h, rid))))
    return t


def test_engine_queues_a_second_traversal(tmp_path):
    """pssvm-plan step 5: one traversal at a time on pyvm; a second one's
    run says WAIT TURN (on 3) until the first ends, then it runs."""
    eng = shim.Engine()
    img = _image(tmp_path, "two", TWO_ACTIONS_PSS, "pss_top")
    assert eng.load(str(img)) == 0, eng.error(0)
    h1 = eng.call_start("pss_top::a1", "")
    h2 = eng.call_start("pss_top::a2", "")
    assert h1 > 0 and h2 > 0, eng.error(0)
    assert eng.run(h1) == 1, eng.error(h1)
    r1 = eng.take(h1)
    assert _req_all(eng, h1, r1)[4:7] == (0x100, 4, 1)   # addr, size, data
    assert eng.run(h2) == 3 and eng.req_int(h2, -1, "on") == 3
    assert _req_all(eng, h2, -1)[13] == 3                 # on: TURN
    eng.complete(h1, r1, 0)
    assert eng.run(h1) == 0, eng.error(h1)
    eng.call_end(h1)
    assert eng.run(h2) == 1, eng.error(h2)
    r2 = eng.take(h2)
    assert eng.req_u64(h2, r2, "addr") == 0x104
    eng.complete(h2, r2, 0)
    assert eng.run(h2) == 0, eng.error(h2)
    eng.call_end(h2)


def test_run_all_is_one_step_of_the_run_loop(tmp_path):
    """pssvm-plan 8d: SV's run loop crosses once per step (``run_all``:
    the status, progress, the result at DONE and every new request, taken)
    and once per completion (``complete_at``), the time carried by both;
    a call's arguments cross with it (``call_start_at``)."""
    eng = shim.Engine()
    img = _image(tmp_path, "two", TWO_ACTIONS_PSS, "pss_top")
    assert eng.load(str(img)) == 0, eng.error(0)
    h1 = eng.call_start_at("pss_top::a1", "", (), 5)
    h2 = eng.call_start_at("pss_top::a2", "", (), -1)
    assert h1 > 0 and h2 > 0, eng.error(0)
    assert eng.now_fs == 5
    st, prog, res, reqs = eng.run_all(h1, 7)
    assert st == 1 and eng.now_fs == 7 and res == 0
    assert len(reqs) == 1 and eng.take(h1) == -1      # taken already
    rid = reqs[0][0]
    assert reqs[0][1:] == _req_all(eng, h1, rid)
    assert reqs[0][5:8] == (0x100, 4, 1)               # addr, size, data
    assert prog == eng.progress()
    st, _, _, reqs = eng.run_all(h2, -1)
    assert st == 3 and reqs == ((-1,) + _req_all(eng, h2, -1),)
    assert reqs[0][14] == 3                            # on: TURN
    assert eng.complete_at(h1, rid, 0, 9) == 0 and eng.now_fs == 9
    st, _, res, reqs = eng.run_all(h1, -1)
    assert st == 0 and reqs == () and res == eng.result(h1)
    eng.call_end(h1)
    assert eng.run_all(h2, -1)[0] == 1


# A3b: object handles through the C variant's DPI. One op list, run as SV on
# the C engine and on pyvm (the shim): the same handles, values, statuses and
# refusal messages; the action objects' seeds follow the shim's _obj_seed.
HANDLE_PSS = """\
import function bit[32] rd(bit[32] a);
component sub_c {
    action go { rand bit[8] v; constraint v < 100; }
    function bit[8] twice(bit[8] x) { return x + x; }
}
component pss_top {
    sub_c s1, s2;
    action xfer {
        rand bit[16] sz;
        rand bit[4] ch;
        constraint sz > 10;
    }
    action hold {
        rand bit[8] v;
        exec body { v = rd(1); }
    }
}
"""

# (op, result var, operands...); "field!" expects a refusal; "pin" (A4b): obj, path, value
HANDLE_OPS = [
    ("new", "x", "nope", None), ("new", "r", "pss_top", None),
    ("new", "x", "pss_top", None),
    ("sub", "s1", "r", "s1"), ("sub", "s2", "r", "s2"), ("sub", "x", "r", "s9"),
    ("new", "x", "pss_top::nope", "r"),        # refused: still takes a seed
    ("new", "a", "pss_top::xfer", "r"),
    ("pin", "a", "nope", "1"), ("pin", "a", "ch", "zz"), ("pin", "a", "sz", "64"),
    ("field!", "a", "sz"), ("call", "c", "a", "", ()),
    ("release", "a"), ("call", "x", "a", "", ()), ("release", "r"),
    ("run", "c"), ("field", "a", "sz"), ("field", "a", "ch"),
    ("field!", "a", "nope"), ("end", "c"), ("field", "a", "sz"),
    ("release", "a"), ("field!", "a", "sz"), ("pin", "a", "sz", "5"), ("field!", "s2", "sz"),
    ("new", "g", "sub_c::go", "s2"), ("call", "c", "g", "", ()), ("run", "c"),
    ("field", "g", "v"), ("end", "c"),
    ("new", "g2", "sub_c::go", "s1"), ("call", "c", "g2", "", ()), ("run", "c"),
    ("field", "g2", "v"), ("end", "c"),
    ("call", "x", "s2", "twice", (1, 2)), ("call", "c", "s2", "twice", (21,)),
    ("run", "c"), ("result", "c"), ("end", "c"),
    ("release", "s2"), ("sub", "x", "s2", "x"), ("release", "r"),
    ("field!", "g", "v"), ("new", "r", "pss_top", None),
    # A5c: a second traversal waits its TURN; one started inside the active
    # one's request ends in ERROR (self-wait); progress moves (prog: moved
    # since the last prog/prog0)
    ("new", "h", "pss_top::hold", "r"), ("new", "h2", "pss_top::hold", "r"),
    ("new", "h3", "pss_top::hold", "r"), ("prog0", "p"),
    ("call", "c", "h", "", ()), ("run", "c"), ("prog", "p"), ("take", "q", "c"),
    ("call", "d", "h2", "", ()), ("run", "d"), ("on", "d"), ("prog", "p"),
    ("call", "f", "h3", "", ()), ("inside", "f", "c", "q"), ("run", "f"),
    ("err", "f"), ("end", "f"), ("complete", "c", "q", 7), ("run", "c"),
    ("prog", "p"), ("run", "d"), ("end", "d"), ("end", "c"),
    # link check: SV's links ("api:ctx;...") against the reachable imports;
    # error(0) names the APIs and imports left without a handler
    ("links", "lk", ""), ("links", "lk", "-1:-2"), ("links", "lk", "-1:-2;-1:0"),
    ("links", "lk", "-1:-1"),
    # A8b: step runs every call that can (budget 0: no limit), pending's
    # flags and the earliest timer follow; the requests wait for take
    ("new", "h4", "pss_top::hold", "r"), ("new", "h5", "pss_top::hold", "r"),
    ("pend", "pf"), ("nt", "t"),
    ("call", "c", "h4", "", ()), ("call", "d", "h5", "", ()),
    ("pend", "pf"), ("nt", "t"), ("step", "n", 1), ("pend", "pf"),
    ("step", "n", 0), ("pend", "pf"), ("step", "n", 0), ("take", "q", "c"),
    ("complete", "c", "q", 7), ("pend", "pf"), ("step", "n", 0), ("pend", "pf"),
    ("result", "c"), ("end", "c"), ("step", "n", 0), ("pend", "pf"), ("nt", "t"),
    ("end", "d"), ("pend", "pf"),
    ("sub", "s3", "r", "s1"), ("call", "e1", "s3", "twice", (3,)),
    ("call", "e2", "s3", "twice", (4,)), ("pend", "pf"), ("step", "n", 1),
    ("pend", "pf"), ("step", "n", 0), ("pend", "pf"), ("result", "e1"),
    ("result", "e2"), ("end", "e1"), ("end", "e2"),
]


def _handle_tb():
    vs = sorted({o[1] for o in HANDLE_OPS} | {"c"})
    body = []
    for i, o in enumerate(HANDLE_OPS):
        k, v = o[0], o[1]
        ok = f'$display("Q %0d {k} %0d", {i}, {{}});'
        bad = f'$display("M %0d %s", {i}, e.error(0));'
        if k == "new":
            p = o[3] or "0"
            body.append(f'{v} = e.new_obj("{o[2]}", {p}); {ok.format(v)} '
                        f'if ({v} == 0) {bad}')
        elif k == "sub":
            body.append(f'{v} = e.sub({o[2]}, "{o[3]}"); {ok.format(v)} if ({v} == 0) {bad}')
        elif k == "release":
            body.append(f'rc = e.release_obj({v}); {ok.format("rc")} if (rc != 0) {bad}')
        elif k == "pin":
            body.append(f'rc = e.pin({v}, "{o[2]}", "{o[3]}"); {ok.format("rc")} if (rc != 0) {bad}')
        elif k.startswith("field"):
            body.append(f'fv = e.field({v}, "{o[2]}"); '
                        + (bad if k == "field!" else ok.format("fv")))
        elif k == "call":
            a = ", ".join(str(x) for x in o[4])
            body.append(f"args = '{{{a}}}; " if a else "args = {}; ")
            body[-1] += (f'{v} = e.call_obj({o[2]}, "{o[3]}", args); '
                         f'{ok.format(f"{v} != 0")} if ({v} == 0) {bad}')
        elif k == "run":
            body.append(ok.format(f"int'(e.run({v}))"))
        elif k == "result":
            body.append(ok.format(f"e.result({v})"))
        elif k == "end":
            body.append(f"e.call_end({v});")
        elif k == "prog0":
            body.append(f'pp = e.progress(); {ok.format("pp >= 0")}')
        elif k == "prog":
            body.append(f'pv = e.progress(); {ok.format("pv != pp")} pp = pv;')
        elif k == "take":
            body.append(f'{v} = e.take({o[2]}); {ok.format(f"{v} >= 0")}')
        elif k == "on":
            body.append(f'e.request({v}, -1, rq); {ok.format("int'(rq.on)")}')
        elif k == "inside":
            body.append(f'rc = e.call_inside({v}, {o[2]}, {o[3]}); {ok.format("rc")}')
        elif k == "err":
            body.append(f'$display("M %0d %s", {i}, e.error({v}));')
        elif k == "complete":
            body.append(f'rc = e.complete({v}, {o[2]}, {o[3]}); {ok.format("rc")}')
        elif k == "links":
            body.append(f'{v} = e.missing_links("{o[2]}"); {ok.format(v)} if ({v} != 0) {bad}')
        elif k == "step":
            body.append(f'{v} = e.step({o[2]}); {ok.format(v)} if ({v} < 0) {bad}')
        elif k == "pend":
            body.append(f'{v} = e.pending(); {ok.format(v)}')
        elif k == "nt":
            body.append(f'tv = e.next_time(); {ok.format("tv")}')
    return DPI_TB[:DPI_TB.index("  initial begin")] + f"""  initial begin
    zsp_rt_bc e;
    string im, opts;
    int {", ".join(vs)}, rc;
    longint unsigned fv;
    longint pp, pv, tv;
    zsp_rt_bc_req rq = new;
    longint unsigned args[$];
    void'($value$plusargs("pssvm.img=%s", im));
    void'($value$plusargs("opts=%s", opts));
    e = zsp_rt_bc::load(im, opts);
""" + "".join(f"    {b}\n" for b in body) + """    $finish;
  end
endmodule
"""


def _handle_lines(py):
    """_handle_tb's lines, from pyvm."""
    def msg():
        m = py.error(0)
        py.errors.pop(0, None)
        return m
    env, out = {"x": 0}, []
    for i, o in enumerate(HANDLE_OPS):
        k, v = o[0], o[1]
        ok = lambda r: out.append(f"Q {i} {k} {r}")  # noqa: E731
        if k == "new":
            env[v] = py.new_obj(o[2], env[o[3]] if o[3] else 0)
            ok(env[v])
            if not env[v]:
                out.append(f"M {i} {msg()}")
        elif k == "sub":
            env[v] = py.sub(env[o[2]], o[3])
            ok(env[v])
            if not env[v]:
                out.append(f"M {i} {msg()}")
        elif k == "release":
            rc = py.release_obj(env[v])
            ok(rc)
            if rc:
                out.append(f"M {i} {msg()}")
        elif k == "pin":
            rc = py.pin(env[v], o[2], o[3])
            ok(rc)
            if rc:
                out.append(f"M {i} {msg()}")
        elif k.startswith("field"):
            fv = py.field(env[v], o[2])
            if k == "field!":
                out.append(f"M {i} {msg()}")
            else:
                ok(fv & (2**64 - 1))
        elif k == "call":
            for a in o[4]:
                py.push_arg(a)
            env[v] = py.call_obj(env[o[2]], o[3])
            ok(int(env[v] != 0))
            if not env[v]:
                out.append(f"M {i} {msg()}")
        elif k == "run":
            ok(int(py.run(env[v])))
        elif k == "result":
            ok(py.result(env[v]) & (2**64 - 1))
        elif k == "end":
            py.call_end(env[v])
        elif k == "prog0":
            env["pp"] = py.progress()
            ok(int(env["pp"] >= 0))
        elif k == "prog":
            pv = py.progress()
            ok(int(pv != env["pp"]))
            env["pp"] = pv
        elif k == "take":
            env[v] = py.take(env[o[2]])
            ok(int(env[v] >= 0))
        elif k == "on":
            ok(py.req_int(env[v], -1, "on"))
        elif k == "inside":
            ok(py.call_inside(env[v], env[o[2]], env[o[3]]))
        elif k == "err":
            out.append(f"M {i} {py.error(env[v])}")
        elif k == "complete":
            ok(py.complete(env[v], env[o[2]], o[3]))
        elif k == "links":
            env[v] = py.missing_links(o[2])
            ok(env[v])
            if env[v]:
                out.append(f"M {i} {msg()}")
        elif k == "step":
            env[v] = py.step(o[2])
            ok(env[v])
            if env[v] < 0:
                out.append(f"M {i} {msg()}")
        elif k == "pend":
            ok(py.pending())
        elif k == "nt":
            ok(py.next_time())
    return out


def _norm(lines):
    """A refusal's message alone (both faces give the JSON error)."""
    r = []
    for ln in lines:
        if ln.startswith("M "):
            i, _, m = ln[2:].partition(" ")
            try:
                m = json.loads(m).get("message", m)
            except ValueError:
                pass
            # pyvm numbers requests from 0, C from 1
            ln = f"M {i} {re.sub(r'request [0-9]+ ', 'request RID ', m)}"
        r.append(ln)
    return r


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
@pytest.mark.parametrize("opts", ["seed=5", "seed=5,traverse_seed=root"])
def test_verilator_handles_dpi_native(tmp_path, opts):
    (tmp_path / "h.pss").write_text(HANDLE_PSS)
    img = tmp_path / "h.zbc"
    r = subprocess.run(
        [sys.executable, "-m", "pssc", "build", "h.pss", "--api", "--root", "pss_top",
         "--root", "sub_c", "--export-action", "pss_top::xfer",
         "--export-action", "sub_c::go", "--export-action", "pss_top::hold",
         "-o", str(img)],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    _build_dpi(tmp_path, _handle_tb())
    got = _norm(ln for ln in _sim_dpi(tmp_path, f"+pssvm.img={img}",
                                       f"+opts={opts}").splitlines()
                if ln[:2] in ("Q ", "M "))
    py = shim.Engine()
    assert py.load(str(img), opts) == 0
    want = _norm(_handle_lines(py))
    assert any("was released" in w for w in want), want
    assert any(w.endswith(" result 42") for w in want), want
    assert sum(w.endswith(" pin -1") for w in want) == 3, want
    assert any(" on 3" in w for w in want) and any("self-wait" in w for w in want), want
    assert sum(w.endswith(": rd") for w in want) == 2, want
    assert got == want

