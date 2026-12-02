"""Each top-level traversal of one engine takes its own seed (request
pssvm-traverse-seed): the first the root seed, the n-th after it one forked
from it, so a run repeats from the seed alone and successive traversals
differ. ``traverse_seed=root`` (``+pssvm.traverse_seed=root``) keeps the old
behaviour: every traversal takes the root seed."""
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

from pssc import cli, pssvm, sv_api

sys.path.insert(0, os.path.dirname(__file__))
from test_pssvm_py import _build, _need_c  # noqa: E402
from test_sim_tb import VERILATOR, _env, hdl_if  # noqa: E402

PSS = """\
package seed_pkg {
    function void note(bit[32] v);
    import target function note;
}

component seed_c {
    import seed_pkg::*;
    action a {
        rand bit[32] v;
        exec body { note(v); }
    }
}
export target seed_c::a();
"""


@pytest.fixture(scope="module")
def img(tmp_path_factory):
    return _build(tmp_path_factory.mktemp("seed"), "seed", PSS, "seed_c")


class Plat:
    def __init__(self):
        self.vs = []

    def note(self, v):
        self.vs.append(v)


def _five(img, engine, seed, mode="index"):
    p = Plat()
    root = pssvm.load(img, engine=engine, seed=seed, traverse_seed=mode).create(p)
    for _ in range(5):
        root.a()
    return p.vs


@pytest.mark.parametrize("engine", ["py", "c"])
def test_traversals_differ_and_repeat(img, engine):
    if engine == "c":
        _need_c()
    one = _five(img, engine, 1)
    assert len(set(one)) >= 4, one
    assert _five(img, engine, 1) == one
    two = _five(img, engine, 2)
    assert two != one and len(set(two)) >= 4, two
    # the first traversal keeps the root seed: a single run does not move
    assert _five(img, engine, 1, "root")[0] == one[0]


@pytest.mark.parametrize("engine", ["py", "c"])
def test_traverse_seed_root_repeats(img, engine):
    if engine == "c":
        _need_c()
    vs = _five(img, engine, 1, "root")
    assert len(set(vs)) == 1, vs


def test_engines_agree(img):
    _need_c()
    assert _five(img, "py", 3) == _five(img, "c", 3)


def test_bad_mode(img):
    with pytest.raises(pssvm.PssvmError, match="traverse_seed"):
        pssvm.load(img, traverse_seed="stream")


# -- the SV runtime (pyvm), as psslift drives it ----------------------------

TB = """\
module tb;
  import zsp_rt_bc_pkg::*;
  import pssvm_pkg::*;
  import seed_c_rt_pkg::*;

  class imp extends seed_c_imp_base;
    virtual task note(input bit [31:0] v);
      $display("NOTE %0d", v);
    endtask
  endclass

  initial begin
    string img;
    pssvm_if vm;
    seed_c_exp_if root;
    imp i = new;
    void'($value$plusargs("pssvm.img=%s", img));
    vm = pssvm::load(img);
    root = seed_c_rt::create(vm, i);
    repeat (5) vm.traverse("seed_c::a");
    $finish;
  end
endmodule
"""


@pytest.mark.skipif(VERILATOR is None or hdl_if is None,
                    reason="verilator or pyhdl-if not found")
def test_sv_traverse(img, tmp_path):
    sv_api.write(str(img), str(tmp_path / "seed_rt_pkg.sv"))
    (tmp_path / "tb.sv").write_text(TB)
    d = cli.sv_pssvm_dir()
    share = Path(hdl_if.share())
    lib = Path(hdl_if.libs()[0]).parent
    r = subprocess.run(
        [VERILATOR, "--binary", "--timing", "-Wno-fatal", "-o", "simv", "--Mdir", "obj",
         f"+incdir+{share / 'dpi'}",
         "-LDFLAGS", f"-L{lib}", "-LDFLAGS", "-lpyhdl_if",
         "-LDFLAGS", f"-Wl,-rpath,{lib}", "-LDFLAGS", "-Wl,--export-dynamic",
         "-MAKEFLAGS", f"LDFLAGS=-Wl,--no-as-needed,-L{lib},-lpyhdl_if",
         str(share / "dpi" / "pyhdl_if.sv"), f"+incdir+{cli.sv_rt_bc_dir()}",
         str(cli.sv_rt_bc_pkg("py")), str(d / cli.SV_PSSVM_PKG),
         str(d / "pssc_reg_pkg.sv"), "seed_rt_pkg.sv",
         "tb.sv", "--top-module", "tb"],
        cwd=tmp_path, capture_output=True, text=True, env=_env())
    assert r.returncode == 0, r.stderr[-3000:]

    def run(*plus):
        r = subprocess.run([str(tmp_path / "obj" / "simv"), f"+pssvm.img={img}",
                            *plus], cwd=tmp_path, capture_output=True, text=True,
                           timeout=120, env=_env())
        assert r.returncode == 0, r.stdout + r.stderr
        return re.findall(r"NOTE (\d+)", r.stdout)

    one = run("+pssvm.seed=1")
    assert len(one) == 5 and len(set(one)) >= 4, one
    assert run("+pssvm.seed=1") == one
    assert run("+pssvm.seed=2") != one
    assert len(set(run("+pssvm.seed=1", "+pssvm.traverse_seed=root"))) == 1
