"""The generic simulation bench (F1.18b).

pssc's `share/sv/tb` (memory, register file, output channel over
pssvm_pkg) is built under Verilator on both engines -- the C engine over
DPI-C and pyvm over pyhdl-if -- and runs a small image end to end: memory
and register accesses, a register reset value, a memory file and an import
logged to the output file. The same build then runs an action root by its
qualified name (``+pssvm.tb.entry=pss_top::T``, F2.1) on its own object, with
a randomized field; with ``+pssvm.seed`` (F2.2) the same seed gives the same
values, the seed is recorded in the trace header, and the values match a
standalone run with that seed. A bench scoreboard failure during an
action fails the test and is blamed on that action (F2.7c); with two
actions in flight, it is blamed on the one its `pss#<id>` token names (F2.8).
A WAIT TIME lasts the image's ticks (``time_exp``) whatever the package's
timescale (F5.7). Corpus cases with lists, maps and sets run on pyvm with
a standalone run's messages and trace (F6.10f2); so do corpus cases with
address claims, inside the image's regions (F7.6c). Under ``+pssvm.tb.fuzz``
the records stay the same and a ``parallel`` keeps each branch's and the
activity's order, while pyvm interleaves the branches by seed (M8d4).
"""
import os
import re
import shutil
import subprocess
import sys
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
try:
    import hdl_if
except ImportError:  # pragma: no cover
    hdl_if = None


def _env():
    env = dict(os.environ)
    if VERILATOR:
        env["PATH"] = str(Path(VERILATOR).parent) + os.pathsep + env.get("PATH", "")
    env["PYTHONPATH"] = cli.sv_pssvm_pythonpath()
    env["PSSC_NO_DAEMON"] = "1"
    return env


def _image(tmp_path, name, text, root):
    (tmp_path / f"{name}.pss").write_text(text)
    out = tmp_path / f"{name}.zbc"
    r = subprocess.run(
        [sys.executable, "-m", "pssc", "build", f"{name}.pss", "--root", root,
         "-o", str(out)],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stdout + r.stderr
    return out

TB_PSS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import pssunit_pkg::*;
import function void host_note(int x);
import function void host_note3(int a, int b, int c);
struct note_s { bit[8] a; bit[16] b; }
import function void host_note_s(int x, note_s s);
import function note_s host_get_s(int x);
import function void host_note_str(string s, int x);
import function chandle host_open(int x);
import function void host_h(chandle h, int x);
struct fnote_s { float64 v; bit[8] k; }
import function void host_note_f(fnote_s s);
struct ctl_s : packed_s<LITTLE_ENDIAN> { bit en; bit[31] rest; }
pure component ctl_c : reg_c<ctl_s, READWRITE, 32> {}
pure component grp_c : reg_group_c {
    ctl_c ctl;
    pure function bit[64] get_offset_of_instance(string name) {
        match (name) { ["ctl"]: return 0x0; default: return -1; }
    }
    pure function bit[64] get_offset_of_instance_array(string name, int index) {
        match (name) { default: return -1; }
    }
}
component c_tb : fixture_c {
    grp_c regs;
    @pssunit_pkg::test
    function void t_mem() {
        write32(make_handle_from_handle(0, 0x100), 0x1234);
        check_eq(read32(make_handle_from_handle(0, 0x100)), 0x1234, "mem");
    }
    @pssunit_pkg::test
    function void t_mem_file() {
        check_eq(read32(make_handle_from_handle(0, 0x200)), 0x44332211, "file");
    }
    @pssunit_pkg::test
    function void t_reg() {
        check_eq(read32(make_handle_from_handle(0, 0x4000)), 0xa5, "reset");
        write32(make_handle_from_handle(0, 0x4000), 0x3c);
        check_eq(read32(make_handle_from_handle(0, 0x4000)), 0x3c, "written");
    }
    @pssunit_pkg::test
    function void t_note() {
        note_s s; s.a = 5; s.b = 0x66;
        note_s g;
        host_note(7); host_note3(1, 0x22, 0x333); host_note_s(9, s);
        g = host_get_s(4);
        host_note_str("hi", 3);
        chandle h = host_open(5);
        host_h(h, 1);
        host_h(make_handle_from_handle(0, 0x123456789), 2);
        check_eq(g.a, 1, "struct result a");
        check_eq(g.b, 2, "struct result b");
    }
    @pssunit_pkg::test
    function void t_float() {
        float64 r = sqrt(16.0) / 8.0;
        fnote_s s; s.v = r; s.k = 3;
        host_note_f(s);
        check_eq((int)pow(2.0, 10.0), 1024, "pow");
        check_eq((int)(r * 10.0), 5, "sqrt");
    }
    @pssunit_pkg::test
    function void t_regc() {
        regs.set_handle(make_handle_from_handle(0, 0x300));
        regs.ctl.write_val(1);
        check_eq(regs.ctl.read_val(), 1, "regc");
    }
    @pssunit_pkg::test
    function void t_backdoor() {
        mem_poke(0x180, 0x5566, 2);
        check_eq(read16(make_handle_from_handle(0, 0x180)), 0x5566, "poke");
        write32(make_handle_from_handle(0, 0x184), 0xcafe);
        check_eq(mem_peek(0x184, 4), 0xcafe, "peek");
        check_eq(mem_peek(0x202, 1), 0x33, "file");
    }
    @pssunit_pkg::test
    function void t_file() {
        file_handle_t h = file_open("pss_out.txt", file_option_e::TRUNCATE);
        file_write(h, "n=%d\\n", 5);
        file_write(h, "done");
        file_close(h);
        check_eq((int)file_exists("pss_out.txt"), 1, "exists");
    }
}
"""

TESTS = ("t_mem", "t_mem_file", "t_reg", "t_note", "t_float", "t_regc", "t_backdoor",
         "t_file")


def _tb_files():
    d = cli.sv_pssvm_dir()
    tb = d / "tb"
    return [str(d / "pssvm_pkg.sv"), str(tb / "pssvm_tb_pkg.sv"), str(tb / "pssvm_tb.sv")]


def _rt_bc(impl):
    """What compiles zsp_rt_bc_pkg's `impl` variant: the include directory
    and the package; the variant chooses the engine, the bench is the same."""
    return [f"+incdir+{cli.sv_rt_bc_dir()}", str(cli.sv_rt_bc_pkg(impl))]


def _verilate(tmp_path, args, top="pssvm_tb", mdir="obj", timescale="1ns/1ns"):
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "--timescale", timescale, "-Wno-fatal",
         "-o", "simv", "--Mdir", mdir, *args, "--top-module", top],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]


def _build_dpi(tmp_path, tb=None, **kw):
    r = subprocess.run([sys.executable, "-m", "pssc", "sv-pssvm-path", "--lib"],
                       capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr
    lib = Path(r.stdout.strip())
    files = _tb_files()
    _verilate(tmp_path, [*_rt_bc("c"), *files[:2], *(tb or files[2:]),
                         "-LDFLAGS", str(lib), "-LDFLAGS", f"-Wl,-rpath,{lib.parent}"],
              **kw)


def _build_hif(tmp_path, tb=None, **kw):
    d = cli.sv_pssvm_dir()
    share = Path(hdl_if.share())
    lib = Path(hdl_if.libs()[0]).parent
    pkg, tb_pkg, tb_top = _tb_files()
    _verilate(tmp_path, [
        f"+incdir+{share / 'dpi'}",
        "-LDFLAGS", f"-L{lib}", "-LDFLAGS", "-lpyhdl_if",
        "-LDFLAGS", f"-Wl,-rpath,{lib}", "-LDFLAGS", "-Wl,--export-dynamic",
        "-MAKEFLAGS", f"LDFLAGS=-Wl,--no-as-needed,-L{lib},-lpyhdl_if",
        str(share / "dpi" / "pyhdl_if.sv"), *_rt_bc("py"), pkg, tb_pkg,
        *(tb or [tb_top])], **kw)


def _run(tmp_path, img, dpi, trace=None):
    """The image's tests; ``trace``: a directory for their trace."""
    (tmp_path / "mem.hex").write_text("// four bytes at 0x200\n@200\n11 22 33 44\n")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")          # no Python in the simulation
    tr = [] if trace is None else \
        ["+pssvm.tb.opts=trace=" + str(trace / "c.trace")] if dpi else [f"+pssvm.trace={trace}"]
    r = subprocess.run(
        [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.reg=ctl@4000=a5",
         "+pssvm.tb.mem=mem.hex", "+pssvm.tb.out=out.txt", "+pssvm.tb.str=host_note_str:0", *tr],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    for t in TESTS:
        assert f"PSSVM-TEST: PASS c_tb::{t}" in out, out
    assert "PSSVM-TEST: FAIL" not in out, out
    m = re.search(r"PSSVM-TB: done failed=(\d+) accesses=(\d+)", out)
    assert m and m.group(1) == "0", out
    assert int(m.group(2)) >= 6, out           # 2 mem + 1 file + 3 reg accesses
    # F7.6b: the back door (mem_poke/mem_peek) is the bench's, not an import
    assert "import mem_p" not in out, out
    lines = (tmp_path / "out.txt").read_text().splitlines()
    # stdout and the output file carry the same line; the file adds the time
    assert "PSSVM-OUT: import host_note 'h7" in out, out
    assert any(re.fullmatch(r"\d+ import host_note 'h7", ln) for ln in lines), lines
    # more than two arguments are staged (ARG) and all reach the bench
    assert "PSSVM-OUT: import host_note3 'h1 'h22 'h333" in out, out
    # F6.4b: a struct argument crosses DPI one field per argument
    assert "PSSVM-OUT: import host_note_s 'h9 'h5 'h66" in out, out
    # F6.4b2: the bench answers a struct result one value per field
    # (pssvm_tb_plat: field i is i + 1; t_note checks them)
    assert "PSSVM-OUT: import host_get_s 'h4" in out, out
    # F6.3a: a string argument is a model-string index the bench looks up
    assert "PSSVM-OUT: import host_note_str \"hi\" 'h3" in out, out
    # F6.7b: a chandle crosses as its 64-bit value, both ways (pssvm_tb_plat
    # answers a scalar result 0, the null handle host_h gets back)
    assert "PSSVM-OUT: import host_h 'h0 'h1" in out, out
    assert "PSSVM-OUT: import host_h 'h123456789 'h2" in out, out
    # F6.6f: a float runs the float library in the simulation and crosses
    # an import as its binary64 bits (0.5), like any other 64-bit field
    assert "PSSVM-OUT: import host_note_f 'h3fe0000000000000 'h3" in out, out
    # F6.11d: PSS file_write lands in a file in the simulation's directory
    assert (tmp_path / "pss_out.txt").read_text() == "n=5\ndone", out
    return out


ACT_PSS = """\
import std_pkg::*;
component pss_top {
    action A {
        rand bit[8] v;
        constraint v > 10 && v < 13;
        exec body { message(NONE, "act A v=%d", v); print("print A %d", v); }
    }
    action T { activity { do A; do A; } }
    action W {
        rand bit[8] w;
        constraint w > 10 && w < 120;
        exec body { message(NONE, "act W w=%d", w); }
    }
    action U { activity { do W; do W; do W; } }
    action X {
        rand bit[8] mode;
        rand bit[8] val;
        constraint { if (mode != 0) { val in [1..10]; } else { val in [100..110]; } }
        exec body { message(NONE, "act X mode=%d val=%d", mode, val); }
    }
    export X(bit[8] mode);
}
"""


def _act_image(tmp_path):
    """A plain .zbc (no pssc metadata) whose entries are actions, as the
    corpus lane writes them."""
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "act.pss").write_text(ACT_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "act.pss")]), "pss_top",
                             debug=True)     # the bench register fake reads it
    out = tmp_path / "act.zbc"
    out.write_bytes(model.to_bytes())
    return out


def _run_action(tmp_path, dpi):
    img = _act_image(tmp_path)
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run(
        [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.entry=pss_top::T",
         "+pssvm.tb.opts=seed=3,verbosity=2"],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-ENTRY: PASS pss_top::T" in out, out
    vs = re.findall(r"act A v=(\d+)", out)
    assert len(vs) == 2 and all(v in ("11", "12") for v in vs), out
    # a print() is an output line like a message(), not an error
    assert re.findall(r"PSSVM-OUT: msg print A (\d+)", out) == vs, out


def _run_seeded(tmp_path, img, dpi, seed, extra=()):
    """``pss_top::U`` with ``+pssvm.seed=<seed>`` (and ``extra`` plusargs): its
    three w values and the seed in its trace header."""
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    d = tmp_path / (f"tr{seed}" + "".join(x.strip("+").replace("=", "_") for x in extra))
    d.mkdir(exist_ok=True)
    tr = ["+pssvm.tb.opts=trace=" + str(d / "c.trace")] if dpi else [f"+pssvm.trace={d}"]
    r = subprocess.run(
        [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.entry=pss_top::U",
         f"+pssvm.seed={seed}", *extra, *tr],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-ENTRY: PASS pss_top::U" in out, out
    from zuspec.be.bc.trace import binary
    files = [f for f in d.iterdir() if f.is_file()]
    assert len(files) == 1, (files, out)
    _, header, _ = binary.load(str(files[0]))
    return re.findall(r"act W w=(\d+)", out), header.get("seed")


def _check_seeds(tmp_path, dpi):
    img = tmp_path / "act.zbc"
    a, sa = _run_seeded(tmp_path, img, dpi, 5)
    b, sb = _run_seeded(tmp_path, img, dpi, 5)
    c, sc = _run_seeded(tmp_path, img, dpi, 6)
    assert len(a) == 3 and a == b, (a, b)
    assert a != c, (a, c)
    assert (sa, sb, sc) == (5, 5, 6)
    # out of simulation: be-bc's run with the same seed picks the same values
    from zuspec.be.bc import run
    lines = []
    run.run(str(img), "pss_top::U", seed=5,
            opts=run.RunOpts(out=lines.append, verbosity=2)).check()
    assert [ln.split("=")[-1] for ln in lines if "act W" in ln] == a, (lines, a)
    if dpi:
        # +pssvm.seed_mode=stream (F3.9d): positional seeds, as standalone's
        st, _ = _run_seeded(tmp_path, img, dpi, 5, ("+pssvm.seed_mode=stream",))
        lines = []
        run.run(str(img), "pss_top::U", seed=5, opts=run.RunOpts(
            out=lines.append, verbosity=2, seed_mode="stream")).check()
        assert [ln.split("=")[-1] for ln in lines if "act W" in ln] == st, (lines, st)
        assert st != a, (st, a)          # keyed is the default
    return a


def _check_cov(tmp_path):
    """Coverage from the simulation's trace (``_check_seeds``' ``tr5``,
    F2.4): ``pssc cov from-trace`` writes a .cdb that ``pssc cov merge``
    sums with a standalone run's of the same entry and seed."""
    from pssc import cli
    from pssc.devenv.cov_cmd import load_cdb
    from zuspec.be.bc import run
    from zuspec.be.bc.cov.coverage import Coverage
    from zuspec.be.bc.cov.ucis import write_cdb
    img = str(tmp_path / "act.zbc")
    sim = str(tmp_path / "sim.cdb")
    assert cli.main(["cov", "from-trace", str(tmp_path / "tr5"), "--image", img,
                     "-o", sim]) == 0
    cov = Coverage(run.load(img))
    run.run(img, "pss_top::U", seed=5,
            opts=run.RunOpts(events=cov, watch=Coverage.WATCH,
                             out=[].append)).check()
    alone = str(tmp_path / "alone.cdb")
    write_cdb(cov.report(), alone)
    both = str(tmp_path / "both.cdb")
    assert cli.main(["cov", "merge", sim, alone, "-o", both]) == 0

    def hits(path, scope):
        return {k: p["hits"] for k, p in load_cdb(path)["statements"].items()
                if p["scope"] == scope}
    w = hits(sim, "W")
    assert w and all(n == 3 for n in w.values()), w       # do W three times
    assert hits(sim, "A") and not any(hits(sim, "A").values())  # never run
    assert hits(both, "W") == {k: 6 for k in w}, hits(both, "W")
    assert hits(alone, "W") == {k: 3 for k in w}


def _check_args(tmp_path, dpi):
    """The exported action ``pss_top::X`` with ``+pssvm.tb.args=<mode>`` (F2.3):
    the argument fixes ``mode``, and ``val`` is solved around it."""
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    for mode, lo, hi in ((0, 100, 110), (5, 1, 10)):
        r = subprocess.run(
            [str(tmp_path / "obj" / "simv"), f"+pssvm.img={tmp_path / 'act.zbc'}",
             "+pssvm.tb.entry=pss_top::X", f"+pssvm.tb.args={mode}", "+pssvm.seed=3"],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
        out = r.stdout
        assert r.returncode == 0, out + r.stderr
        assert "PSSVM-ENTRY: PASS pss_top::X" in out, out
        (m, v), = re.findall(r"act X mode=(-?\d+) val=(\d+)", out)
        assert int(m) == mode and lo <= int(v) <= hi, out


# A bench top calling the exported action through its typed task (`pssc
# sv-api`, F2.3b; pssvm-plan 8c) instead of +pssvm.tb.entry/+pssvm.tb.args.
API_TB = """\
`timescale 1ns/1ns
module api_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssc_reg_pkg::*;
  import act_rt_pkg::*;
  class imp_t extends pss_top_imp_base;
  endclass
  initial begin : run
    pssvm_if       vm;
    pss_top_exp_if top;
    imp_t          imp = new;
    string         img;
    int            mode;
    void'($value$plusargs("pssvm.img=%s", img));
    void'($value$plusargs("mode=%d", mode));
    vm = pssvm::load(img);
    top = pss_top_rt::create(vm, imp);
    top.X(8'(mode));
    $display("API-TB: %s", vm.status() ? "PASS" : "FAIL");
    $finish;
  end
endmodule
"""


def _check_sv_api(tmp_path):
    """The typed task ``X(mode)`` of the package ``pssc sv-api`` writes runs
    the exported action with ``mode`` fixed, as ``+pssvm.tb.args`` does
    (F2.3b). pyvm only: the C engine does not serve the handle calls
    ``pssvm_if`` makes (pssvm-plan step 6)."""
    d = tmp_path / "api"
    d.mkdir()
    (d / "act.pss").write_text(ACT_PSS)
    img, pkg = d / "act.zbc", d / "act_rt_pkg.sv"
    for argv in (["build", "--api", "-o", str(img), "--root", "pss_top",
                  str(d / "act.pss")],
                 ["sv-api", str(img), "--package", "act_rt_pkg", "-o", str(pkg)]):
        r = subprocess.run([sys.executable, "-m", "pssc", *argv],
                           capture_output=True, text=True, env=_env())
        assert r.returncode == 0, r.stdout + r.stderr
    assert "pure virtual task X(input bit [7:0] mode);" in pkg.read_text()
    top = tmp_path / "api_tb.sv"
    top.write_text(API_TB)
    _build_hif(tmp_path, tb=[str(cli.sv_pssvm_dir() / "pssc_reg_pkg.sv"),
                             str(pkg), str(top)],
               top="api_tb", mdir="obj_api")
    for mode, lo, hi in ((0, 100, 110), (5, 1, 10)):
        r = subprocess.run(
            [str(tmp_path / "obj_api" / "simv"), f"+pssvm.img={img}", f"+mode={mode}"],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, env=_env())
        out = r.stdout
        assert r.returncode == 0, out + r.stderr
        assert "API-TB: PASS" in out, out
        (m, v), = re.findall(r"act X mode=(-?\d+) val=(\d+)", out)
        assert int(m) == mode and lo <= int(v) <= hi, out

def _check_hooks(tmp_path, dpi):
    """``+pssvm.tb.entry`` of an action in a tree with ``exec run_start`` /
    ``run_end`` (F2.5): the action runs each once, in its own tree, on
    either engine."""
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "h.pss").write_text(HOOKS_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "h.pss")]), "pss_top",
                             debug=True)
    img = tmp_path / "h.zbc"
    img.write_bytes(model.to_bytes())
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run(
        [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.entry=pss_top::A"],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-ENTRY: PASS pss_top::A" in out, out
    got = re.findall(r"run_start|act A|run_end n=\d+", out)
    assert got == ["run_start", "act A", "run_end n=8"], out


def _check_reg_cov(tmp_path, img, dpi):
    """Register coverage from a traced run of the tests (F2.4b): ``t_regc``'s
    write and read of ``regs.ctl`` count, with its ``en`` bit set."""
    from pssc import cli
    from pssc.devenv.cov_cmd import load_cdb
    d = tmp_path / "trreg"
    d.mkdir()
    _run(tmp_path, img, dpi, trace=d)
    out = str(tmp_path / "reg.cdb")
    assert cli.main(["cov", "from-trace", str(d), "--image", str(img),
                     "-o", out]) == 0
    regs = load_cdb(out)["registers"]
    ctl = [r for p, r in regs.items() if p.endswith("regs.ctl")]
    assert len(ctl) == 1, regs
    assert (ctl[0]["reads"], ctl[0]["writes"]) == (1, 1), ctl
    assert ctl[0]["fields"]["en"]["bins"]["bit0=1"] == 2, ctl


def _check_windows(tmp_path, img, dpi):
    """F7.6a: with ``+pssvm.tb.win`` the bench only accepts memory accesses
    inside the windows (or a register's); one outside fails the test that
    made it, and is not done."""
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run(
        [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.reg=ctl@4000=a5",
         "+pssvm.tb.mem=mem.hex", "+pssvm.tb.win=100:8,1000:10"],
        cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    for t in ("t_mem", "t_reg", "t_note"):          # 0x100 in a window; 0x4000 a register
        assert f"PSSVM-TEST: PASS c_tb::{t}" in out, out
    for t in ("t_mem_file", "t_regc", "t_backdoor"):  # 0x200, 0x300, 0x180: outside
        assert f"PSSVM-TEST: FAIL c_tb::{t}" in out, out
    assert ("PSSVM-ERROR: memory back-door write of 2 bytes at 'h180 outside the "
            "image's regions" in out), out
    assert ("PSSVM-ERROR: memory read of 4 bytes at 'h200 outside the image's regions"
            in out), out
    assert "at 'h300 outside the image's regions" in out, out
    m = re.search(r"PSSVM-TB: done failed=(\d+)", out)
    assert m and m.group(1) == "3", out


FATAL_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
component c_ft : fixture_c {
    @pssunit_pkg::test
    function void t_a_fatal() { fatal(7, "cannot go on"); }
    @pssunit_pkg::test
    function void t_b_after() { message(NONE, "still here"); }
}
"""


def _check_fatal(tmp_path, dpi):
    """A ``fatal()`` fails its own test only: the tests after it still run in
    the same simulation."""
    img = _image(tmp_path, "ft", FATAL_PSS, "c_ft")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert "PSSVM-OUT: fatal cannot go on" in out, out
    fail, after = (out.find(f"PSSVM-TEST: {t}") for t in (
        "FAIL c_ft::t_a_fatal", "PASS c_ft::t_b_after"))
    assert 0 <= fail < out.find("PSSVM-OUT: msg still here") < after, out
    assert "PSSVM-TB: done failed=1 " in out, out


def _check_fuzz(tmp_path, img, dpi):
    """M8d2: ``+pssvm.tb.fuzz=<seed>:<lo>:<hi>`` draws each access's latency and
    a delay before each import returns from a seeded generator: the output
    records are the fixed-latency run's, their times differ by fuzz seed,
    and one fuzz seed gives the same times again."""
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")

    def run(*fuzz):
        r = subprocess.run(
            [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.reg=ctl@4000=a5",
             "+pssvm.tb.mem=mem.hex", "+pssvm.tb.out=out.txt", "+pssvm.tb.str=host_note_str:0", *fuzz],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "PSSVM-TEST: FAIL" not in r.stdout, r.stdout
        lines = [ln.split(" ", 1) for ln in (tmp_path / "out.txt").read_text().splitlines()]
        return [int(t) for t, _ in lines], [rec for _, rec in lines]

    t0, rec0 = run()
    t1, rec1 = run("+pssvm.tb.fuzz=1:1:40")
    t2, rec2 = run("+pssvm.tb.fuzz=2:1:40")
    t1b, _ = run("+pssvm.tb.fuzz=1:1:40")
    assert rec0 and rec1 == rec0 and rec2 == rec0
    assert t1 != t2 and t1 != t0 and t1[-1] != t2[-1]
    assert t1b == t1


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_tb_dpi_native(tmp_path):
    img = _image(tmp_path, "tb", TB_PSS, "c_tb")
    _build_dpi(tmp_path)
    _run(tmp_path, img, dpi=True)
    _check_fuzz(tmp_path, img, dpi=True)
    _check_par_fuzz(tmp_path, dpi=True)
    _check_windows(tmp_path, img, dpi=True)
    _check_reg_cov(tmp_path, img, dpi=True)
    _run_action(tmp_path, dpi=True)
    _check_fatal(tmp_path, dpi=True)
    _check_hooks(tmp_path, dpi=True)
    _check_seeds(tmp_path, dpi=True)
    _check_cov(tmp_path)
    _check_args(tmp_path, dpi=True)


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_tb_pyvm(tmp_path):
    img = _image(tmp_path, "tb", TB_PSS, "c_tb")
    _build_hif(tmp_path)
    _run(tmp_path, img, dpi=False)
    _check_fuzz(tmp_path, img, dpi=False)
    _check_par_fuzz(tmp_path, dpi=False)
    _check_windows(tmp_path, img, dpi=False)
    _check_reg_cov(tmp_path, img, dpi=False)
    _run_action(tmp_path, dpi=False)
    _check_fatal(tmp_path, dpi=False)
    _check_hooks(tmp_path, dpi=False)
    _check_seeds(tmp_path, dpi=False)
    _check_cov(tmp_path)
    _check_args(tmp_path, dpi=False)
    _check_sv_api(tmp_path)


PFZ_PSS = """\
import std_pkg::*;
import function void host_note(int x);
component pss_top {
    action A {
        rand bit[8] id;
        exec body { host_note(id); host_note(id + 100); host_note(id + 200); }
    }
    action P {
        activity {
            do A with { id == 1; };
            parallel { do A with { id == 2; }; do A with { id == 3; }; }
            do A with { id == 4; };
        }
    }
}
"""


def _check_par_fuzz(tmp_path, dpi):
    """M8d4 (UC16): two branches of a ``parallel`` call a timed import
    three times each; under several fuzz seeds the set of records is the
    same, each branch's records keep their order, and the actions the
    activity sequences stay in order around the parallel block.  On pyvm the
    branches overlap in simulation time, so some seed interleaves them
    differently from another; on the C engine (one request outstanding)
    the order never changes."""
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "pfz.pss").write_text(PFZ_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "pfz.pss")]), "pss_top",
                             debug=True)
    img = tmp_path / "pfz.zbc"
    img.write_bytes(model.to_bytes())
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")

    def run(*fuzz):
        r = subprocess.run(
            [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.entry=pss_top::P",
             "+pssvm.tb.opts=seed=1", "+pssvm.tb.out=pfz.txt", *fuzz],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        assert "PSSVM-ENTRY: PASS pss_top::P" in r.stdout, r.stdout
        lines = [ln.split(" ", 1) for ln in (tmp_path / "pfz.txt").read_text().splitlines()]
        return [int(t) for t, _ in lines], [int(rec.rsplit("'h", 1)[1], 16) for _, rec in lines]

    runs = [run()] + [run(f"+pssvm.tb.fuzz={s}:1:40") for s in (1, 2, 3, 4, 5)]
    orders = [recs for _, recs in runs]
    want = sorted(i + k for i in (1, 2, 3, 4) for k in (0, 100, 200))
    for recs in orders:
        assert sorted(recs) == want, recs
        # the activity's sequence: A(1) before the parallel block, A(4) after
        assert recs[:3] == [1, 101, 201] and recs[-3:] == [4, 104, 204], recs
        for i in (2, 3):                       # each branch in its own order
            assert [r for r in recs if r % 100 == i] == [i, 100 + i, 200 + i], recs
    ends = {times[-1] for times, _ in runs}
    assert len(ends) == len(runs), runs        # the fuzz moved every run's end
    if not dpi:
        # the branches overlap: some fuzz seed interleaves them differently
        assert len({tuple(r) for r in orders}) > 1, orders
    return orders


# A count that target code may change: it may not write a component field.
COUNT_C = """\
component count_c {
    channel_c<int> ch;
    function int get() {
        int v = 0;
        if (ch.try_get(v)) { (void)ch.try_put(v); }
        return v;
    }
    function void set(int k) {
        int v = 0;
        (void)ch.try_get(v);
        (void)ch.try_put(k);
    }
    function void add(int k) { set(get() + k); }
}
"""

HOOKS_PSS = """\
import std_pkg::*;
import sync_pkg::*;
""" + COUNT_C + """\
component pss_top {
    count_c n;
    exec run_start { n.add(7); message(NONE, "run_start"); }
    exec run_end { message(NONE, "run_end n=%d", n.get()); }
    action A { exec body { comp.n.add(1); message(NONE, "act A"); } }
}
"""


def test_sim_run_hooks_once_per_action(tmp_path):
    """On the Python engine's SV host each action is a scenario: it runs
    ``exec run_start`` before its body and ``exec run_end`` after it, on its
    own tree. There is no ``$run_end`` entry."""
    from pssc import driver
    from pssc.share.py import pssvm_dpi_shim as shim
    from pssc.testing import bc_session
    from zuspec.be.bc.interp import host as H
    (tmp_path / "h.pss").write_text(HOOKS_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "h.pss")]), "pss_top")
    img = tmp_path / "h.zbc"
    img.write_bytes(model.to_bytes())

    def call(e, entry):
        h = e.call_start(entry)
        assert h and e.run(h) == H.DONE, e.error(h)
        e.call_end(h)

    e = shim.Engine()
    assert e.load(str(img)) == 0, e.error(0)
    def messages():             # the lines kept for SV to print (bug 22)
        out = []
        while (m := e.message_pop()):
            out.append(m[1:])
        return out

    for _ in range(2):          # a second run after the bench's fresh()
        messages()
        call(e, "pss_top::A")
        call(e, "pss_top::A")
        assert not e.call_start("$run_end") and "$run_end" in e.error(0)
        lines = [ln for ln in messages() if "run_" in ln or "act A" in ln]
        assert [ln.split("]")[-1].strip() for ln in lines] == \
            ["run_start", "act A", "run_end n=8"] * 2, lines
        assert e.fresh() == 0, e.error(0)


# F2.7c: a scoreboard in the bench reports a failure while an action runs.
BENCH_PSS = """\
import std_pkg::*;
import function void probe(bit[8] v);
component pss_top {
    action leaf_a {
        rand bit[8] v;
        exec body { probe(v); }
    }
    action top_a {
        leaf_a l1, l2;
        activity { l1; l2; }
    }
}
"""

# The bench's import handler is its scoreboard: the second probe() is a
# mismatch it reports with `pssvm_bench_fail`, naming no action.
BENCH_TB = """\
`timescale 1ns/1ns
module bench_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssvm_tb_pkg::*;
  class sb_plat extends pssvm_tb_plat;
    int n;
    function new(pssvm_tb_out out); super.new(out); endfunction
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      string keys[string];
      ret = 0;
      if (++n == 2) begin
        keys["addr"] = "0x100";
        void'(pssvm_bench_fail("sb", keys, "data mismatch"));
      end
    endtask
  endclass
  initial begin : run
    zsp_rt_bc     eng;
    pssvm_tb_out     out;
    sb_plat          plat;
    zsp_rt_bc_ctxt       ctxt;
    string           img, dir, f, opts;
    longint unsigned none[$];
    longint unsigned ret;
    int              bench;
    bit              ok;
    out  = new;
    plat = new(out);
    void'($value$plusargs("pssvm.img=%s", img));
    void'($value$plusargs("pssvm.trace=%s", dir));
    void'($value$plusargs("pssvm.tb.opts=%s", opts));
    eng = pssvm_pkg::pssvm::load(img, opts).runtime();
    ctxt = new(eng, plat);
    bench = eng.bench_failed();
    f = eng.trace(dir, "top_a");
    ctxt.call("pss_top::top_a", "", none, ret, ok);
    void'(eng.trace(dir, ""));
    if (eng.bench_failed() != bench) ok = 0;
    $display("PSSVM-TEST: %s top_a bench=%0d probes=%0d trace=%s",
             ok ? "PASS" : "FAIL", eng.bench_failed() - bench, plat.n, f);
    out.close();
    $finish;
  end
endmodule
"""


def _bench_fail(tmp_path, pss, tb, mdir, dpi):
    """Run bench ``tb`` over ``pss``, traced (``+pssvm.trace``, a file per
    test), on the C engine (``dpi``: the binary form) or pyvm (NDJSON);
    returns its output and the trace's ``bench`` details."""
    import json
    from pssc import driver
    from pssc.testing import bc_session
    from zuspec.be.bc.trace import binary
    (tmp_path / "b.pss").write_text(pss)
    model = bc_session.lower(driver.translate([str(tmp_path / "b.pss")]), "pss_top",
                             debug=True)
    img = tmp_path / "b.zbc"
    img.write_bytes(model.to_bytes())
    top = tmp_path / "bench_tb.sv"
    top.write_text(tb)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="bench_tb", mdir=mdir)
    d = tmp_path / "tr"
    d.mkdir()
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")          # no Python in the simulation
    r = subprocess.run([str(tmp_path / mdir / "simv"), f"+pssvm.img={img}", f"+pssvm.trace={d}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    m = re.search(r"PSSVM-TEST: FAIL top_a bench=1 probes=2 trace=(\S*)", out)
    assert m, out + r.stderr
    if dpi:
        assert m.group(1).endswith(".pstrace"), out
        _, _, evs = binary.read(Path(m.group(1)).read_bytes())
        # each event with its sim time, as pyvm's
        assert evs and all("t" in e for e in evs), evs[:3]
    else:
        evs = [json.loads(ln) for ln in Path(m.group(1)).read_text().splitlines() if ln]
    return out, [e["detail"] for e in evs if e.get("kind") == "bench"]


def _names_the_action(tmp_path, dpi):
    """A bench failure (``pssvm_bench_fail``) during an action fails the
    test, and the trace's ``bench`` event names the action that was
    running, ``top_a#0.l2#0`` (F2.7c)."""
    _, bench = _bench_fail(tmp_path, BENCH_PSS, BENCH_TB, "obj_bench", dpi)
    assert len(bench) == 1, bench
    b = bench[0]
    assert b["stim"] == "top_a#0.l2#0", b
    assert [f["stim"] for f in b["in_flight"]] == ["top_a#0", "top_a#0.l2#0"], b
    assert b["id"] == "sb" and b["msg"] == "data mismatch", b
    assert b["keys"] == {"addr": "0x100"} and b["verdict"] == "fail", b


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_bench_fail_names_the_action(tmp_path):
    _names_the_action(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_bench_fail_names_the_action_dpi_native(tmp_path):
    _names_the_action(tmp_path, dpi=True)


# F2.8: two actions overlap (parallel); the scoreboard reports on the first
# one's transaction while the second, newer one is also in flight, and names
# it with a `pss#<id>` token taken from the platform's `stim_id`.
PAR_PSS = BENCH_PSS.replace("activity { l1; l2; }", "activity { parallel { l1; l2; } }")

PAR_TB = BENCH_TB.replace("""      if (++n == 2) begin
        keys["addr"] = "0x100";
        void'(pssvm_bench_fail("sb", keys, "data mismatch"));
      end""", """      if (req.stim_id != stim_id) $display("PSSVM-ERROR: stim_id differs");
      if (++n == 1) begin
        keys["addr"] = "0x100";
        void'(pssvm_bench_fail("sb", keys, {"data mismatch pss#", stim_id}));
      end""")


def _names_the_tagged_action(tmp_path, dpi):
    """With two actions in flight, a bench failure whose message carries a
    ``pss#<id>`` token is blamed on that action, not the newest (F2.8)."""
    out, bench = _bench_fail(tmp_path, PAR_PSS, PAR_TB, "obj_par", dpi)
    assert "PSSVM-ERROR" not in out, out
    b = bench[0]
    flight = [f["stim"] for f in b["in_flight"]]
    assert b["msg"] == f"data mismatch pss#{b['stim']}", b
    assert b["stim"] in flight and b["stim"] != flight[-1], b
    assert [s["evidence"] for s in b["suspects"]][0] == ["tag", "temporal"], b
    print(b["stim"], flight)


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_bench_fail_names_the_tagged_action(tmp_path):
    _names_the_tagged_action(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_bench_fail_names_the_tagged_action_dpi_native(tmp_path):
    _names_the_tagged_action(tmp_path, dpi=True)


# F5.4d: two executors' accesses overlap (parallel actions), and the
# platform's `access(req)` routes each to the agent of its executor's path.
ROUTE_PSS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import executor_pkg::*;
component core_c : executor_c<> { }
component dev0_c {
    core_c core;
    addr_handle_t ram;
    exec init_down { set_executor(core); }
    action W {
        exec body {
            repeat (i: 3) { write32(make_handle_from_handle(comp.ram, 4 * i), 0x10 + i); }
        }
    }
}
component dev1_c {
    core_c core;
    addr_handle_t ram;
    exec init_down { set_executor(core); }
    action W {
        exec body {
            repeat (i: 3) { write32(make_handle_from_handle(comp.ram, 4 * i), 0x20 + i); }
        }
    }
}
component pss_top {
    transparent_addr_space_c<> sys_mem;
    dev0_c d0;
    dev1_c d1;
    exec init_down {
        transparent_addr_region_s<> r;
        r.size = 0x1000;
        r.addr = 0x8000;
        d0.ram = sys_mem.add_region(r);
        d1.ram = make_handle_from_handle(d0.ram, 0x100);
    }
    action T { activity { parallel { do dev0_c::W; do dev1_c::W; } } }
}
"""

# One agent per executor path; d0's agent is slower, so d1's accesses
# overtake it unless they are serialized across executors.
ROUTE_TB = """\
`timescale 1ns/1ns
module route_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class agent;
    string name;
    int    lat;
    function new(string name, int lat); this.name = name; this.lat = lat; endfunction
    task write(zsp_rt_bc_req req);
      #(lat);
      $display("PSSVM-AGENT: %s %0t %0h %0h", name, $time, req.addr, req.data);
    endtask
  endclass
  class route_plat extends zsp_rt_bc_platform_if;
    zsp_rt_bc eng;
    agent        agents[string];
    virtual task access(zsp_rt_bc_req req, output longint unsigned rdata);
      string p = eng.exec_path(req.executor);
      rdata = 0;
      if (!agents.exists(p)) $display("PSSVM-ERROR: no agent for '%s'", p);
      else agents[p].write(req);
    endtask
  endclass
  initial begin : run
    zsp_rt_bc     eng;
    route_plat       plat;
    zsp_rt_bc_ctxt       ctxt;
    string           img;
    longint unsigned none[$];
    longint unsigned ret;
    bit              ok;
    void'($value$plusargs("pssvm.img=%s", img));
    eng = pssvm_pkg::pssvm::load(img).runtime();
    plat = new;
    plat.eng = eng;
    plat.agents["d0.core"] = new("d0", 10);
    plat.agents["d1.core"] = new("d1", 3);
    ctxt = new(eng, plat);
    ctxt.call("pss_top::T", "", none, ret, ok);
    $display("PSSVM-TEST: %s T", ok ? "PASS" : "FAIL");
    $finish;
  end
endmodule
"""


def _route(tmp_path, dpi):
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "r.pss").write_text(ROUTE_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "r.pss")]), "pss_top",
                             debug=True)
    assert [e["path"] for e in model.executors] == ["d0.core", "d1.core", ""]   # "": the inferred default
    img = tmp_path / "r.zbc"
    img.write_bytes(model.to_bytes())
    top = tmp_path / "route_tb.sv"
    top.write_text(ROUTE_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="route_tb",
                                        mdir="obj_route")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj_route" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-TEST: PASS T" in out and "PSSVM-ERROR" not in out, out + r.stderr
    seen = [ln.split()[1:] for ln in out.splitlines() if ln.startswith("PSSVM-AGENT:")]
    by = {a: [(int(addr, 16), int(d, 16)) for n, _, addr, d in seen if n == a]
          for a in ("d0", "d1")}
    # each agent sees only its executor's accesses, in that executor's order
    assert by["d0"] == [(0x8000 + 4 * i, 0x10 + i) for i in range(3)], out
    assert by["d1"] == [(0x8100 + 4 * i, 0x20 + i) for i in range(3)], out
    return [n for n, *_ in seen]


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_routes_accesses_by_executor_pyvm(tmp_path):
    """pyvm issues both executors' requests together: they overlap (d1's
    faster agent finishes first) while each executor's stay in order."""
    order = _route(tmp_path, dpi=False)
    assert order[:3] == ["d1"] * 3, order


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_routes_accesses_by_executor_dpi_native(tmp_path):
    """The C engine (one request outstanding) routes the same way."""
    _route(tmp_path, dpi=True)


# An executor multitasks (owner ruling, 2026-11-26): only its memory
# accesses are ordered. One branch waits in a blocking import until the
# other, on the same executor, writes the "go" register. Calibrated: the
# loop used to serve every request of an executor one at a time, imports
# included, and this deadlocked (the write queued behind the wait).
MT_PSS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import executor_pkg::*;
import target function void wait_irq();
component core_c : executor_c<> { }
component pss_top {
    transparent_addr_space_c<> sys_mem;
    core_c core;
    addr_handle_t ram;
    exec init_down {
        transparent_addr_region_s<> r;
        r.size = 0x1000;
        r.addr = 0x8000;
        ram = sys_mem.add_region(r);
        set_executor(core);
    }
    action Wait { exec body { wait_irq(); message(NONE, "irq seen"); } }
    action Go {
        exec body {
            write32(make_handle_from_handle(comp.ram, 0), 1);
            write32(make_handle_from_handle(comp.ram, 4), 2);
        }
    }
    action T { activity { parallel { do Wait; do Go; } } }
}
"""

MT_TB = """\
`timescale 1ns/1ns
module mt_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class mt_plat extends zsp_rt_bc_platform_if;
    zsp_rt_bc eng;
    event     go;
    virtual task access(zsp_rt_bc_req req, output longint unsigned rdata);
      rdata = 0;
      #5;
      $display("MT-ACCESS %s %0h @%0t", eng.exec_path(req.executor), req.addr, $time);
      if (req.addr == 'h8004) ->go;
    endtask
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      ret = 0;
      $display("MT-WAIT %s @%0t", eng.exec_path(req.executor), $time);
      @(go);
      $display("MT-IRQ @%0t", $time);
    endtask
  endclass
  initial begin : run
    zsp_rt_bc        eng;
    mt_plat          plat;
    zsp_rt_bc_ctxt   ctxt;
    string           img;
    longint unsigned none[$];
    longint unsigned ret;
    bit              ok;
    void'($value$plusargs("pssvm.img=%s", img));
    eng  = pssvm_pkg::pssvm::load(img).runtime();
    plat = new;
    plat.eng = eng;
    ctxt = new(eng, plat);
    fork
      ctxt.call("pss_top::T", "", none, ret, ok);
      #100000 $display("MT-TIMEOUT");
    join_any
    $display("PSSVM-TEST: %s T", ok ? "PASS" : "FAIL");
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_executor_multitasks_imports_unordered_pyvm(tmp_path):
    _multitask(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_executor_multitasks_imports_unordered_dpi_native(tmp_path):
    _multitask(tmp_path, dpi=True)


def _multitask(tmp_path, dpi):
    r = _own_tb(tmp_path, "mt", MT_PSS, MT_TB, "mt_tb", dpi, functions=None)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "MT-TIMEOUT" not in out and "PSSVM-TEST: PASS T" in out, out
    # the wait and both writes are on the one executor, and the writes ran
    # while the wait was outstanding
    assert "MT-WAIT core @0" in out, out
    assert re.findall(r"MT-ACCESS core (\w+)", out) == ["8000", "8004"], out
    assert "MT-IRQ @10" in out and "irq seen" in out, out


# F5.5c: a bench puts a value on a host-fed channel; the action waiting in
# get() receives it (standalone: tests/unit/integration/test_bc_host_events.py).
CHAN_PSS = """\
import std_pkg::*;
import sync_pkg::*;
component pss_top {
    channel_c<bit[8], 2> c;
    action T {
        exec body {
            int got = comp.c.get();
            message(NONE, "got=%d", got);
        }
    }
}
"""

CHAN_TB = """\
`timescale 1ns/1ns
module chan_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssvm_tb_pkg::*;
  initial begin : run
    zsp_rt_bc     eng;
    pssvm_tb_out     out;
    pssvm_tb_plat    plat;
    pssvm_tb_obs     obs;
    zsp_rt_bc_ctxt       ctxt;
    string           img;
    longint unsigned none[$];
    longint unsigned ret;
    bit              ok;
    int              chan;
    void'($value$plusargs("pssvm.img=%s", img));
    eng = pssvm_pkg::pssvm::load(img).runtime();
    out  = new;
    plat = new(out);
    ctxt = new(eng, plat);
    obs  = new(ctxt, out);
    chan = ctxt.engine.event_id("c");
    $display("PSSVM-CHAN: %0d %0d", chan, ctxt.engine.event_id("nope"));
    fork
      ctxt.call("pss_top::T", "", none, ret, ok);
      begin
        #50;
        obs.put(chan, 'h142);
      end
    join
    $display("PSSVM-TEST: %s T @%0t", ok ? "PASS" : "FAIL", $time);
    out.close();
    $finish;
  end
endmodule
"""


def _chan(tmp_path, dpi):
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "c.pss").write_text(CHAN_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "c.pss")]), "pss_top",
                             debug=True)
    img = tmp_path / "c.zbc"
    img.write_bytes(model.to_bytes())
    top = tmp_path / "chan_tb.sv"
    top.write_text(CHAN_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="chan_tb",
                                        mdir="obj_chan")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj_chan" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-CHAN: 0 -1" in out, out + r.stderr
    assert "PSSVM-TEST: PASS T @50" in out and "PSSVM-ERROR" not in out, out + r.stderr
    assert "PSSVM-OUT: obs 0 'h142 @50" in out, out
    assert "got=66" in out, out                     # 0x142 masked to bit[8]


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_bench_put_wakes_a_get_pyvm(tmp_path):
    _chan(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_bench_put_wakes_a_get_dpi_native(tmp_path):
    _chan(tmp_path, dpi=True)


# pssvm-plan step 7: a call waiting on EVENT runs again when another call
# makes progress mid-way (zsp_rt_bc_ctxt asks the engine's `progress()`):
# function `feed` puts on the channel, then blocks in an import the bench
# holds for 1000 ns; action T, waiting in get(), ends at once, not when
# feed does. An action started from inside another one's import (the same SV
# process serves it) runs beside it, to its end.
PROG_PSS = """\
import std_pkg::*;
import sync_pkg::*;
import target function void host_hold(int x);
component pss_top {
    channel_c<bit[8], 2> c;
    function void feed(bit[8] v) {
        c.put(v);
        host_hold(1);
    }
    action T {
        exec body {
            int got = comp.c.get();
            message(NONE, "got=%d", got);
        }
    }
    action T2 { exec body { message(NONE, "T2 ran"); } }
    action H { exec body { host_hold(2); } }
}
"""

PROG_TB = """\
`timescale 1ns/1ns
module prog_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class hold_plat extends zsp_rt_bc_platform_if;
    zsp_rt_bc_ctxt ctxt;
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      longint unsigned none[$];
      longint unsigned r;
      bit ok;
      ret = 0;
      if (req.args[0] == 1) #1000;
      else begin
        // from inside H's request: T2 runs while H waits here
        ctxt.call("pss_top::T2", "", none, r, ok);
        $display("PROG-T2 ok=%0d @%0t %s", ok, $time, ctxt.last_error);
      end
    endtask
  endclass
  initial begin : run
    zsp_rt_bc        eng;
    hold_plat        plat;
    zsp_rt_bc_ctxt   ctxt;
    string           img;
    longint unsigned none[$], args[$];
    longint unsigned ret, ret2;
    bit              ok, ok2;
    void'($value$plusargs("pssvm.img=%s", img));
    eng  = pssvm_pkg::pssvm::load(img).runtime();
    plat = new;
    ctxt = new(eng, plat);
    plat.ctxt = ctxt;
    args.push_back(5);
    fork
      begin
        ctxt.call("pss_top::T", "", none, ret, ok);
        $display("PROG-T ok=%0d @%0t", ok, $time);
      end
      begin
        #10;
        ctxt.call("pss_top::feed", "", args, ret2, ok2);
        $display("PROG-FEED ok=%0d @%0t", ok2, $time);
      end
    join
    ctxt.call("pss_top::H", "", none, ret, ok);
    $display("PROG-H ok=%0d @%0t", ok, $time);
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_progress_wakes_a_waiting_call_pyvm(tmp_path):
    _prog(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_progress_wakes_a_waiting_call_dpi_native(tmp_path):
    _prog(tmp_path, dpi=True)


def _prog(tmp_path, dpi):
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "p.pss").write_text(PROG_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "p.pss")]), "pss_top",
                             functions=["*"], debug=True)
    img = tmp_path / "p.zbc"
    img.write_bytes(model.to_bytes())
    top = tmp_path / "prog_tb.sv"
    top.write_text(PROG_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="prog_tb",
                                        mdir="obj_prog")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj_prog" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120,
                       env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "got=5" in out, out
    # T ends when feed puts (t=10), not when feed's import returns (1010)
    assert "PROG-T ok=1 @10" in out, out
    assert "PROG-FEED ok=1 @1010" in out, out
    # T2 ran inside H's request, then H went on
    assert re.search(r"T2 ran.*PROG-T2 ok=1 @1010.*PROG-H ok=1 @1010", out, re.S), out


# Bug 11 (P3.2): an interrupt handler's call_fn runs beside a traversal
# blocked in an import. Each process reads the status of its own last call.
STATUS_PSS = """\
import target function void host_hold(int x);
component pss_top {
    int n;
    function void handler() { n += 1; }
    action T { exec body { host_hold(1); } }
}
"""

STATUS_TB = """\
`timescale 1ns/1ns
module status_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class hold_plat extends zsp_rt_bc_platform_if;
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      ret = 0;
      #1000;
    endtask
  endclass
  initial begin : run
    pssvm_vm         v;
    hold_plat        plat = new;
    string           img;
    longint unsigned none[$], ret;
    void'($value$plusargs("pssvm.img=%s", img));
    void'($cast(v, pssvm_pkg::pssvm::load(img)));
    void'(v.make_root("pss_top", plat));
    fork
      begin
        v.run_action("pss_top::T", none);
        $display("ST-TRAVERSE status=%0d error='%s' @%0t", v.status(), v.error(), $time);
      end
      begin
        #10;
        v.call_fn("", "no_such_fn", none, ret);
        $display("ST-BAD status=%0d @%0t", v.status(), $time);
        #10;
        v.call_fn("", "handler", none, ret);
        $display("ST-GOOD status=%0d @%0t", v.status(), $time);
        v.call_fn("", "no_such_fn", none, ret);
      end
    join
    $display("ST-MAIN status=%0d", v.status());
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_handler_call_keeps_its_own_status_pyvm(tmp_path):
    _status(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_handler_call_keeps_its_own_status_dpi_native(tmp_path):
    _status(tmp_path, dpi=True)


def _own_tb(tmp_path, name, pss, tb, top, dpi, functions=("*",)):
    """Run bench `tb` (module `top`) over `pss`'s image (`functions`
    exported; None: none), on the C engine (`dpi`) or pyvm; returns the run."""
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / f"{name}.pss").write_text(pss)
    kw = {} if functions is None else {"functions": list(functions)}
    model = bc_session.lower(driver.translate([str(tmp_path / f"{name}.pss")]),
                             "pss_top", debug=True, **kw)
    img = tmp_path / f"{name}.zbc"
    img.write_bytes(model.to_bytes())
    (tmp_path / f"{top}.sv").write_text(tb)
    mdir = f"obj_{name}"
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(tmp_path / f"{top}.sv")],
                                        top=top, mdir=mdir)
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")          # no Python in the simulation
    return subprocess.run([str(tmp_path / mdir / "simv"), f"+pssvm.img={img}"],
                          cwd=tmp_path, capture_output=True, text=True, timeout=120,
                          env=env)


def _status(tmp_path, dpi):
    """A failed function call from another process (an interrupt handler)
    does not make the traversal it runs beside look failed, and the other
    way round: status() is of the calling process's last call (bug 11)."""
    r = _own_tb(tmp_path, "s", STATUS_PSS, STATUS_TB, "status_tb", dpi)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "ST-BAD status=0 @10" in out, out
    assert "ST-GOOD status=1 @20" in out, out
    # the handler's last call failed (t=20); the traversal ended later, passed
    assert "ST-TRAVERSE status=1 error='' @1000" in out, out
    assert "ST-MAIN status=1" in out, out


# pssvm-plan step 7: the step-6 host ABI in SV (pyvm's variant): object
# handles, links and link_check, step and pending.
OBJ_PSS = """\
import std_pkg::*;
import addr_reg_pkg::*;
import function void host_note(int x);
component sub_c {
    function int add(int a, int b) { return a + b; }
}
component pss_top {
    sub_c s;
    int n;
    action A {
        rand bit[8] x;
        constraint { x == 7; }
        exec body { write32(make_handle_from_handle(0, 0x100), x); }
    }
    action N { exec body { host_note(3); } }
}
"""

OBJ_TB = """\
`timescale 1ns/1ns
module obj_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class tag_plat extends zsp_rt_bc_platform_if;
    string tag;
    function new(string t); tag = t; endfunction
    virtual task write32(longint unsigned addr, bit [31:0] data);
      #5; $display("OBJ-ACC %s %0h %0h", tag, addr, data);
    endtask
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      $display("OBJ-IMP %s %s %0d", tag, req.name, req.args[0]);
      ret = 0;
    endtask
  endclass
  initial begin : run
    zsp_rt_bc        eng;
    tag_plat         plat, memh;
    zsp_rt_bc_ctxt   ctxt;
    string           img;
    longint unsigned none[$], args[$];
    longint unsigned ret;
    bit              ok;
    int              root, s, a, h, rid;
    void'($value$plusargs("pssvm.img=%s", img));
    eng  = pssvm_pkg::pssvm::load(img).runtime();
    plat = new("plat");
    memh = new("mem");
    ctxt = new(eng, plat);
    $display("OBJ-CHECK0 %0d %s", eng.link_check(), eng.error(0));
    $display("OBJ-LINK %0d %0d", eng.link("mem", "*", memh), eng.link("nope", "*", memh));
    void'(eng.link("*", "*", plat));
    $display("OBJ-CHECK1 %0d", eng.link_check());
    root = eng.new_obj("pss_top", 0);
    s = eng.sub(root, "s");
    args.push_back(2);
    args.push_back(3);
    ctxt.call_obj(s, "add", args, ret, ok);
    $display("OBJ-ADD %0d %0d", ok, ret);
    a = eng.new_obj("pss_top::A", root);
    ctxt.call_obj(a, "", none, ret, ok);
    $display("OBJ-A %0d x=%0d @%0t", ok, eng.field(a, "x"), $time);
    $display("OBJ-REL %0d", eng.release_obj(a));
    void'(eng.field(a, "x"));
    $display("OBJ-DEAD %s", eng.error(0));
    ctxt.call("pss_top::N", "", none, ret, ok);
    // step and pending: a call by handle, driven by step, its request
    // taken and completed by hand
    a = eng.new_obj("pss_top::A", root);
    h = eng.call_obj(a, "", none);
    $display("OBJ-STEP %0d pend=%0d", eng.step(0), eng.pending());
    rid = eng.take(h);
    void'(eng.complete(h, rid, 0));
    $display("OBJ-STEP2 %0d pend=%0d x=%0d", eng.step(0), eng.pending(), eng.field(a, "x"));
    eng.call_end(h);
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_handles_links_and_step_pyvm(tmp_path):
    _objs(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_handles_links_and_step_dpi_native(tmp_path):
    _objs(tmp_path, dpi=True)


def _objs(tmp_path, dpi):
    r = _own_tb(tmp_path, "o", OBJ_PSS, OBJ_TB, "obj_tb", dpi)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    # nothing linked: both APIs named, the memory's with its builtin
    assert re.search(r"OBJ-CHECK0 -1 .*no handler linked for mem: write", out), out
    assert "host_note" in out.split("OBJ-CHECK0", 1)[1].split("\n", 1)[0], out
    # "nope" is no API of the image
    assert "OBJ-LINK 0 -1" in out and "OBJ-CHECK1 0" in out, out
    assert "OBJ-ADD 1 5" in out, out
    # the access went to the handler linked for mem, the import to "*"
    assert "OBJ-ACC mem 100 7" in out and "OBJ-ACC plat" not in out, out
    assert "OBJ-A 1 x=7 @5" in out, out
    assert "OBJ-REL 0" in out and re.search(r"OBJ-DEAD .*was released", out), out
    assert "OBJ-IMP plat host_note 3" in out, out
    assert "OBJ-STEP 1 pend=2" in out and "OBJ-STEP2 1 pend=0 x=7" in out, out


# F5.6: after an action runs, the bench reads its solved fields by name, in a
# zsp_rt_bc_ctxt `done` hook (standalone: tests/unit/integration/test_bc_obj_field.py).
FIELD_PSS = """\
component pss_top {
    action T {
        rand bit[8] a;
        rand int b;
        constraint { a == 7; b == a + 3; }
    }
}
"""

FIELD_TB = """\
`timescale 1ns/1ns
module field_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssvm_tb_pkg::*;
  class field_ctxt extends zsp_rt_bc_ctxt;
    function new(zsp_rt_bc eng, zsp_rt_bc_platform_if platform);
      super.new(eng, platform);
    endfunction
    virtual function void done(int h, string entry);
      $display("PSSVM-FIELD: %s a=%0d b=%0d nope=%0d", entry, engine.obj_field(h, "a"),
               engine.obj_field(h, "b"), engine.obj_field(h, "nope"));
      $display("PSSVM-FIELD-ERR: %s", engine.error(h));
    endfunction
  endclass
  initial begin : run
    zsp_rt_bc     eng;
    pssvm_tb_out     out;
    pssvm_tb_plat    plat;
    field_ctxt       ctxt;
    string           img;
    longint unsigned none[$];
    longint unsigned ret;
    bit              ok;
    void'($value$plusargs("pssvm.img=%s", img));
    eng = pssvm_pkg::pssvm::load(img).runtime();
    out  = new;
    plat = new(out);
    ctxt = new(eng, plat);
    ctxt.call("pss_top::T", "", none, ret, ok);
    $display("PSSVM-TEST: %s T", ok ? "PASS" : "FAIL");
    out.close();
    $finish;
  end
endmodule
"""


def _field(tmp_path, dpi):
    from pssc import driver
    from pssc.testing import bc_session
    (tmp_path / "f.pss").write_text(FIELD_PSS)
    model = bc_session.lower(driver.translate([str(tmp_path / "f.pss")]), "pss_top",
                             debug=True)
    img = tmp_path / "f.zbc"
    img.write_bytes(model.to_bytes())
    top = tmp_path / "field_tb.sv"
    top.write_text(FIELD_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="field_tb",
                                        mdir="obj_field")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj_field" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "PSSVM-TEST: PASS T" in out, out + r.stderr
    assert "PSSVM-FIELD: pss_top::T a=7 b=10 nope=0" in out, out + r.stderr
    assert "no field 'nope'" in out, out


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_bench_reads_solved_fields_pyvm(tmp_path):
    _field(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_bench_reads_solved_fields_dpi_native(tmp_path):
    _field(tmp_path, dpi=True)


# F5.7b: a WAIT TIME of N ticks lasts N * 10**time_exp s whatever the
# timescale the package is compiled under. PSS has no time statement, so the
# entry is hand-built IR (one ScWait) in an image with time_exp = -9 (ns).
WAIT_TB = """\
module wait_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import pssvm_tb_pkg::*;
  initial begin : run
    zsp_rt_bc     eng;
    pssvm_tb_out     out;
    pssvm_tb_plat    plat;
    zsp_rt_bc_ctxt       ctxt;
    string           img;
    longint unsigned none[$];
    longint unsigned ret;
    longint unsigned t0;
    bit              ok;
    void'($value$plusargs("pssvm.img=%s", img));
    eng = pssvm_pkg::pssvm::load(img).runtime();
    out  = new;
    plat = new(out);
    ctxt = new(eng, plat);
    #3;
    t0 = zsp_rt_bc_now_fs();
    ctxt.call("pss_top::T", "", none, ret, ok);
    $display("PSSVM-WAIT: %s exp=%0d fs=%0d", ok ? "PASS" : "FAIL", eng.time_exp(),
             zsp_rt_bc_now_fs() - t0);
    out.close();
    $finish;
  end
endmodule
"""

WAIT_TICKS = 250


def _wait_image(tmp_path):
    from pssc import driver
    from zuspec.be.bc.lower import lower_module
    from zuspec.ir.core import expr as E
    from zuspec.ir.core import scenario as SC
    from zuspec.ir.core.xf.pss_lower import PSSToScenarioPass
    (tmp_path / "w.pss").write_text("component pss_top { action T { exec body { } } }\n")
    module = PSSToScenarioPass(root="pss_top").lower(
        driver.translate([str(tmp_path / "w.pss")]))
    module.coroutines["T"].body.append(SC.ScWait(time=E.ExprConstant(value=WAIT_TICKS)))
    model = lower_module(module, debug=True, profile="debug")
    model.time_exp = -9
    img = tmp_path / "w.zbc"
    img.write_bytes(model.to_bytes())
    return img


def _wait(tmp_path, dpi, timescale):
    img = _wait_image(tmp_path)
    top = tmp_path / "wait_tb.sv"
    top.write_text(WAIT_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="wait_tb",
                                        mdir="obj_wait", timescale=timescale)
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")
    r = subprocess.run([str(tmp_path / "obj_wait" / "simv"), f"+pssvm.img={img}"],
                       cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert f"PSSVM-WAIT: PASS exp=-9 fs={WAIT_TICKS * 10**6}" in out, out + r.stderr


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
@pytest.mark.parametrize("timescale", ["1ns/1ps", "1us/1ns"])
def test_sim_wait_time_is_the_images_unit_pyvm(tmp_path, timescale):
    _wait(tmp_path, False, timescale)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
@pytest.mark.parametrize("timescale", ["1ns/1ps", "1us/1ns"])
def test_sim_wait_time_is_the_images_unit_dpi_native(tmp_path, timescale):
    _wait(tmp_path, True, timescale)


# ---- F6.10f2: heap collections on pyvm in the simulator (lane S2) ----------

_CORPUS = ROOT / "packages" / "pss-corpus" / "compliance"
#: corpus cases whose lists, maps and sets live on the heap. The C engine
#: refuses heap images (tests/compliance/expected/bc-sim.toml), so pyvm
#: shows S2 for them. constraint/list_rand has no image record yet (a
#: random list), so it cannot be loaded by a simulator.
_HEAP_CASES = ["types/list_methods", "types/map_set"]


#: corpus cases with address claims (F7.6c). The C engine refuses claim
#: images until M14 (bc-sim.toml), so they run on pyvm in the bench, with
#: the image's regions as the bench's memory windows (F7.6a).
_CLAIM_CASES = ["mem/claim_region", "mem/claim_disjoint", "mem/handle_from_claim",
                "mem/handle_contig", "mem/handle_escape", "mem/get_tag",
                "mem/sizeof_s", "mem/packed_rw", "mem/addr_abs"]


#: corpus cases whose runs infer actions (M9b1a). The C engine infers
#: nothing until M14 (bc-sim.toml), so they run on pyvm in the bench.
#: state writers through their writer nodes; buffer producers and stream
#: partners through shapes, which the image carries (scenario-shapes G7)
_INFER_CASES = ["flow/state_infer_writer"]
_SHAPE_CASES = ["flow/buffer_infer_data", "flow/buffer_infer_chain",
                "resource/prevents_inference", "flow/atomic_no_infer_inside"]
#: the shape cases the C engine does not run as pyvm does yet
_SHAPE_CASES_OPEN = ["flow/stream_infer"]


def _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, cases, min_trace=2, dpi=False):
    """Each corpus case runs on pyvm in the bench (on the C engine over
    DPI-C with *dpi*) with the standalone run's messages and trace records
    (S2): the same lowering as the bc lane, the same seed, time stamps
    aside. Returns the simulated runs' records, by case."""
    if not (_CORPUS / cases[0]).exists():
        pytest.skip("pss-corpus not checked out")
    import io
    import json
    monkeypatch.syspath_prepend(str(ROOT / "tests" / "compliance"))
    from adapters import pssc_bc
    from zuspec.be.bc import run
    from zuspec.be.bc.bench import plusargs as bench_plusargs
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.trace import binary, steps
    from zuspec.be.bc.trace.writer import TraceWriter
    env = _env()
    if dpi:
        _build_dpi(tmp_path)
        env.pop("PYTHONPATH")
    else:
        _build_hif(tmp_path)
    runs = {}
    for case in cases:
        name = case.replace("/", "_")
        root = json.loads((_CORPUS / case / "test.json").read_text())["run"]["root"]
        outcome, detail, model = pssc_bc.lower([str(_CORPUS / case / "test.pss")], root, [])
        assert outcome == "ok", (case, detail)
        img = tmp_path / f"{name}.zbc"
        img.write_bytes(model.to_bytes())
        d = tmp_path / f"tr_{name}"
        # the C engine traces through its load option, into one binary file
        tr = ([f"+pssvm.tb.opts=trace={d}.trace"] if dpi
              else ["+pssvm.platform=none", f"+pssvm.trace={d}"])
        r = subprocess.run(
            [str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}", "+pssvm.tb.entry=.",
             "+pssvm.seed=1", *tr, *bench_plusargs(model)],
            cwd=tmp_path, capture_output=True, text=True, timeout=120, env=env)
        out = r.stdout
        assert r.returncode == 0 and "PSSVM-ENTRY: PASS" in out, (case, out + r.stderr)
        lines, buf = [], io.StringIO()
        w = TraceWriter(buf, model, clock=lambda: 0, test=root, seed=1)
        res = run.run(model, None, None, 1, run.RunOpts(
            solve_backend=NativeBlobBackend(), out=lines.append, events=w, watch=w.watch))
        assert res.ok, (case, res.error)
        want = [ln for ln in lines if ln.startswith("@@PSS-TRACE")]
        assert len(want) > min_trace, (case, lines)
        # SV prints each line through its platform's message() (bug 22)
        got = [ln[ln.index("@@PSS-TRACE"):] for ln in out.splitlines()
               if "@@PSS-TRACE" in ln]
        assert got == want, (case, out)
        sim = (binary.read((tmp_path / f"tr_{name}.trace").read_bytes()) if dpi
               else binary.load(str(d / "entry.ndjson")))[2]
        alone = binary.read(binary.from_ndjson(buf.getvalue()))[2]
        assert steps.diff(steps.steps(sim), steps.steps(alone)) is None, case
        # the C engine's records are not pyvm's yet: no start record for the
        # root action, no file/line, more solve detail (A10d)
        plain = [_plain_records(rs) for rs in (sim, alone)]
        assert dpi or plain[0] == plain[1], (case, plain)
        runs[case] = sim
    return runs


def _plain_records(recs):
    """*recs* without time stamps, frame ids numbered by first use: the bench
    builds the component tree at load (frame 0) before the entry starts, a
    standalone run after it. A ``solve`` record keeps its values, not their
    names: a loaded image names its solve's fields ``$<id>`` (model.py
    ``SolveProblem`` from an image)."""
    ids = {}
    out = []
    for x in recs:
        y = {k: v for k, v in x.items() if k not in ("t", "time", "wall")}
        if "coro" in y:
            y["coro"] = ids.setdefault(y["coro"], len(ids))
        if y.get("kind") == "solve" and "values" in y.get("detail", {}):
            y["detail"] = dict(y["detail"],
                               values=sorted(map(repr, y["detail"]["values"].values())))
        out.append(y)
    return out


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_heap_collections_match_standalone_pyvm(tmp_path, monkeypatch):
    """A corpus case using lists, maps and sets runs on pyvm in the bench
    with the standalone run's messages and trace records (S2)."""
    _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, _HEAP_CASES)


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_claims_match_standalone_pyvm(tmp_path, monkeypatch):
    """A corpus case with address claims, handles and packed memory access
    runs on pyvm in the bench inside the image's regions, with the
    standalone run's messages and trace records (S1/S2, F7.6c)."""
    _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, _CLAIM_CASES, min_trace=0)


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
@pytest.mark.parametrize("cases", [_INFER_CASES, _SHAPE_CASES + _SHAPE_CASES_OPEN], ids=["state", "shapes"])
def test_sim_inferred_actions_match_standalone_pyvm(tmp_path, monkeypatch, cases):
    """The inference corpus runs on pyvm in the bench with the standalone
    run's messages and trace records (S1/S2), and the simulated trace names
    each inferred action as such: its ``action`` start record says which
    action it was inferred for, one that starts in the same run (M9b1a,
    F9.5)."""
    _check_inferred(_corpus_matches_standalone_pyvm(tmp_path, monkeypatch, cases, min_trace=0))


def _check_inferred(runs):
    for case, recs in runs.items():
        starts = [r["detail"] for r in recs
                  if r.get("kind") == "action" and r["detail"].get("phase") == "start"]
        inf = [d for d in starts if "inferred_for" in d]
        assert inf, (case, starts)
        stims = {d["stim"] for d in starts}
        assert all(d["inferred_for"] in stims for d in inf), (case, starts)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
@pytest.mark.xfail(strict=True, reason="heap ops (list/map/set) are refused by the C engine "
                   "at load until M14")
def test_sim_heap_collections_match_standalone_dpi_native(tmp_path, monkeypatch):
    """The heap corpus runs on the C engine in the bench as it runs alone
    on pyvm (A10d)."""
    _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, _HEAP_CASES, dpi=True)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_claims_match_standalone_dpi_native(tmp_path, monkeypatch):
    """The claim corpus runs on the C engine in the bench as it runs alone
    on pyvm (A10d)."""
    cases = [c for c in _CLAIM_CASES if c != "mem/handle_escape"]
    _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, cases, min_trace=0, dpi=True)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_escaped_handle_matches_standalone_dpi_native(tmp_path, monkeypatch):
    _corpus_matches_standalone_pyvm(tmp_path, monkeypatch, ["mem/handle_escape"],
                                    min_trace=0, dpi=True)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
@pytest.mark.parametrize("cases", [
    _INFER_CASES, _SHAPE_CASES,
    pytest.param(_SHAPE_CASES_OPEN, marks=pytest.mark.xfail(
        strict=True, reason="the C engine refuses stream inference at load"))], ids=["state", "shapes", "shapes-open"])
def test_sim_inferred_actions_match_standalone_dpi_native(tmp_path, monkeypatch, cases):
    """The inference corpus runs on the C engine in the bench as it runs
    alone on pyvm, inferred actions named as such (A10d)."""
    _check_inferred(_corpus_matches_standalone_pyvm(tmp_path, monkeypatch, cases,
                                                    min_trace=0, dpi=True))


# Scenarios (host-abi.md "Scenario lifecycle"): actions started together
# overlap, each on its own copy of the tree creation left. A test runner needs
# the opposite: a check that fails in a test counts against that test
# (`share_tree`, which `pssvm_runner` turns on for its tests only).
OVERLAP_PSS = """\
import std_pkg::*;
import pssunit_pkg::*;
import target function void host_hold(int x);
component c_o : fixture_c {
    rt_c rt;
    int n;
    @pssunit_pkg::setup
    function void arm() { n = 7; }
    @pssunit_pkg::test
    function void t_ok() { rt.check_eq_int(n, 7, "set-up reaches the test"); }
    @pssunit_pkg::test
    function void t_bad() { rt.check_eq_int(n, 8, "wrong on purpose"); }
    @pssunit_pkg::teardown
    function void disarm() { n = 40; }
    action A {
        exec body {
            comp.n = comp.n + 1;
            host_hold(comp.n);
            comp.n = comp.n + 1;
            host_hold(comp.n);
        }
    }
}
"""

OVERLAP_TB = """\
`timescale 1ns/1ns
module overlap_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  class hold_plat extends zsp_rt_bc_platform_if;
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      ret = 0;
      if (req.args.size() != 1) return;
      $display("HOLD n=%0d @%0t", req.args[0], $time);
      #100;
    endtask
  endclass
  initial begin : run
    hold_plat        plat = new;
    zsp_rt_bc_ctxt   ctxt;
    pssvm_runner     runner;
    string           img;
    longint unsigned none[$], r1, r2;
    bit              ok1, ok2;
    int              failed;
    void'($value$plusargs("pssvm.img=%s", img));
    ctxt = new(pssvm_pkg::pssvm::load(img).runtime(), plat);
    if ($test$plusargs("tests")) begin
      runner = new(ctxt);
      runner.run(failed);
      $display("FAILED=%0d", failed);
    end
    fork
      begin
        ctxt.call("c_o::A", "", none, r1, ok1);
        $display("OV-1 ok=%0d @%0t", ok1, $time);
      end
      begin
        #10;
        ctxt.call("c_o::A", "", none, r2, ok2);
        $display("OV-2 ok=%0d @%0t", ok2, $time);
      end
    join
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_actions_overlap_and_failed_checks_count_pyvm(tmp_path):
    _overlap(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_actions_overlap_and_failed_checks_count_dpi_native(tmp_path):
    _overlap(tmp_path, dpi=True)


def _overlap(tmp_path, dpi):
    img = _image(tmp_path, "o", OVERLAP_PSS, "c_o")
    top = tmp_path / "overlap_tb.sv"
    top.write_text(OVERLAP_TB)
    (_build_dpi if dpi else _build_hif)(tmp_path, tb=[str(top)], top="overlap_tb",
                                        mdir="obj_overlap")
    env = _env()
    if dpi:
        env.pop("PYTHONPATH")          # no Python in the simulation

    def sim(*args):
        r = subprocess.run([str(tmp_path / "obj_overlap" / "simv"),
                            f"+pssvm.img={img}", *args], cwd=tmp_path,
                           capture_output=True, text=True, timeout=120, env=env)
        assert r.returncode == 0, r.stdout + r.stderr
        return r.stdout

    def scenarios(out, n0):
        """Both actions count from `n0`, the second 10 ns behind the first."""
        holds = [(int(n), int(t)) for n, t in re.findall(r"HOLD n=(\d+) @(\d+)", out)]
        assert holds == [(n0 + 1, 0), (n0 + 1, 10), (n0 + 2, 100), (n0 + 2, 110)], out
        assert "OV-1 ok=1 @200" in out and "OV-2 ok=1 @210" in out, out

    scenarios(sim(), 0)
    out = sim("+tests")
    assert "PSSVM-TEST: PASS c_o::t_ok" in out, out
    assert "PSSVM-TEST: FAIL c_o::t_bad" in out, out
    assert "PSSVM-SUMMARY: 1 passed, 1 failed" in out and "FAILED=1" in out, out
    # the tests ran on the initial tree; the scenarios after them get copies
    # of it again, as the last test left it
    scenarios(out, 40)


# Contexts (host-abi.md "Contexts"): a call made while serving a scenario's
# import reaches that scenario. A counts from 100, B from 200, side by side;
# their handler calls `bump` with no context, before and after time passes.
# Each also hands the bench its own context, which a later call gives back.
CTX_PSS = """\
import executor_pkg::*;
import sync_pkg::*;
import target function void host_hold(int id, int n, chandle c);
import target function void host_tell(int n);
""" + COUNT_C + """\
component pss_top {
    count_c n;
    function void bump(int k) { n.add(k); }
    function void tell() { host_tell(n.get()); }
    function void on_irq(int line) { n.add(line); }
    action A { exec body {
        comp.n.set(100);
        host_hold(1, comp.n.get(), executor().get_context());
        host_hold(3, comp.n.get(), executor().get_context());
    } }
    action B { exec body {
        comp.n.set(200);
        host_hold(2, comp.n.get(), executor().get_context());
        host_hold(4, comp.n.get(), executor().get_context());
    } }
}
"""

CTX_TB = """\
`timescale 1ns/1ns
module ctx_tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  pssvm_vm         v;
  longint unsigned kept[int];      // hold id -> the context it came with
  longint unsigned given[int];     // hold id -> the context PSS passed
  chandle          asked[int];     // hold id -> pssvm::get_context() there
  // What the calling process is told: its context is hold `id`'s, and its run.
  function automatic void ask(string tag, int id);
    chandle c = pssvm_pkg::pssvm::get_context();
    $display("ASK %s %0d ctx=%0d null=%0d live=%0d stim=<%s> @%0t", tag, id,
             zsp_rt_bc_from_handle(c) == kept[id], c == null,
             pssvm_pkg::pssvm::is_live(c), pssvm_pkg::pssvm::stim_id(), $time);
  endfunction
  task fn(string tag, string name, longint unsigned args[$], longint unsigned ctx = 0);
    longint unsigned ret;
    v.call_fn("", name, args, ret, ctx);
    if (tag != "") $display("%s status=%0d @%0t: %s", tag, v.status(), $time, v.error());
  endtask
  class ctx_plat extends zsp_rt_bc_platform_if;
    virtual task call_import(zsp_rt_bc_req req, output longint unsigned ret);
      longint unsigned none[$], r;
      int id = int'(req.args[0]);
      ret = 0;
      if (req.args.size() == 1) begin
        $display("TELL n=%0d @%0t", req.args[0], $time);
        return;
      end
      $display("HOLD %0d n=%0d ctx=%0d @%0t", id, req.args[1],
               v.run_ctxt().get_context() == req.ctx && req.ctx != 0, $time);
      kept[id] = req.ctx;
      given[id] = req.args[2];
      $display("GIVEN %0d same=%0d", id, given[id] == req.ctx);
      asked[id] = pssvm_pkg::pssvm::get_context();
      ask("start", id);
      if (id > 2) begin
        #(id == 3 ? 100 : 300);
        ask("end", id);
        return;
      end
      fn("", "bump", '{1});
      #50;
      fn("", "bump", '{2});
      v.call_irq("on_irq", 10, r);
      fn("", "tell", none);        // an import from a call into the scenario
      fork
        ask("fork", id);
      join
      #50;
      ask("end", id);
    endtask
  endclass
  initial begin : run
    ctx_plat         plat = new;
    string           img;
    longint unsigned none[$], r;
    void'($value$plusargs("pssvm.img=%s", img));
    void'($cast(v, pssvm_pkg::pssvm::load(img)));
    void'(v.make_root("pss_top", plat));
    $display("OUTSIDE ctx=%0d", v.run_ctxt().get_context());
    ask("outside", 0);
    fork
      v.run_action("pss_top::A", none);
      begin #10; v.run_action("pss_top::B", none); end
      begin
        #20;
        fn("BOTH-NULL", "bump", '{1000});
        fn("BOTH-KEPT", "bump", '{1000}, kept[1]);
        fn("BOTH-GIVEN", "bump", '{10000}, given[1]);
        v.call_irq("on_irq", 5000, r, kept[2]);
        $display("LIVE %0d %0d", v.runtime().is_live(kept[1]), v.runtime().is_live(kept[2]));
        #280;                      // A ended at 200, B ends at 410
        $display("LIVE %0d %0d", v.runtime().is_live(kept[1]), v.runtime().is_live(kept[2]));
        $display("STILL %0d %0d", pssvm_pkg::pssvm::is_live(asked[1]),
                 pssvm_pkg::pssvm::is_live(asked[2]));
        fn("ENDED", "bump", '{1}, kept[1]);
        fn("ONE-NULL", "tell", none);
      end
    join
    fn("NONE-NULL", "tell", none);
    $finish;
  end
endmodule
"""


def _contexts(tmp_path, dpi):
    r = _own_tb(tmp_path, "ctx", CTX_PSS, CTX_TB, "ctx_tb", dpi)
    out = r.stdout
    assert r.returncode == 0, out + r.stderr
    assert "OUTSIDE ctx=0" in out, out
    # each handler's null calls reached the scenario it serves
    holds = re.findall(r"HOLD (\d) n=(\d+) ctx=(\d) @(\d+)", out)
    assert holds == [("1", "100", "1", "0"), ("2", "200", "1", "10"),
                     ("3", "11113", "1", "100"), ("4", "5213", "1", "110")], out
    tells = re.findall(r"TELL n=(\d+) @(\d+)", out)
    assert tells == [("11113", "50"), ("5213", "60"), ("5213", "300"), ("0", "410")], out
    # from outside: refused with two live, unless the context is given
    assert re.search(r"BOTH-NULL status=0 @20: .*several scenarios are live", out), out
    assert "BOTH-KEPT status=1 @20" in out, out
    # the context PSS passed is the one its call carries, and reaches A (the
    # 10000 in the values above) though B started last
    assert re.findall(r"GIVEN (\d) same=(\d)", out) == [
        ("1", "1"), ("2", "1"), ("3", "1"), ("4", "1")], out
    assert "BOTH-GIVEN status=1 @20" in out, out
    assert re.findall(r"LIVE (\d) (\d)", out) == [("1", "1"), ("0", "1")], out
    # pssvm's own view: each handler process has its context and action run
    # from start to end, side by side; a forked process and the bench have none
    asks = {(t, int(i)): rest for t, i, *rest in re.findall(
        r"ASK (\w+) (\d) ctx=(\d) null=(\d) live=(\d) stim=<(.*?)> @", out)}
    assert len(asks) == 11, out
    for i in (1, 2, 3, 4):
        run = asks["start", i]
        assert run[:3] == ["1", "0", "1"] and run[3], out
        assert asks["end", i] == run, out
    assert asks["start", 1][3] != asks["start", 2][3], out
    assert asks["start", 1][3] == asks["start", 3][3], out
    for who in (("fork", 1), ("fork", 2)):
        assert asks[who] == ["0", "1", "0", ""], out
    assert asks["outside", 0][1:] == ["1", "0", ""], out
    assert "STILL 0 1" in out, out
    # an ended scenario is an error, though another one runs
    assert re.search(r"ENDED status=0 @300: .*has ended", out), out
    assert "ONE-NULL status=1" in out and "NONE-NULL status=1" in out, out


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sim_calls_reach_their_scenario_pyvm(tmp_path):
    _contexts(tmp_path, dpi=False)


@pytest.mark.skipif(VERILATOR is None, reason="verilator not found")
def test_sim_calls_reach_their_scenario_dpi_native(tmp_path):
    _contexts(tmp_path, dpi=True)
