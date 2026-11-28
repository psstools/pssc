#!/usr/bin/env python3
"""Merge the WB DMA channel-configuration coverage (covergroup `cfg_cg` of
`wb_dma_ch_c::transfer_single_a`) from all four platforms into one database.

    . ./env.sh; dfm run uvm.tests-vm --tests par_xfer   # builds the images
    ./cov_merge.py [--seeds N] [tlm|wb|rtl ...]         # default: 3 seeds, rtl

Standalone, `pssc test --cov` runs the tests in tests/pss on the register
fake and the PSS mock (fake.cdb) and on the Python model (model.cdb). In the
bench, `wb_dma_par_xfer_test` runs the scenario with the model in pyvm and
`+pssvm.trace=DIR`, once per seed and image; `pssc cov from-trace` bins the
traces' `cov` samples (sim.cdb). `pssc cov merge` sums the three into
wb_dma.cdb. Prints cfg_cg's samples per database and the merged bins; exits
1 when a database has no cfg_cg samples. Output in rundir/cov_merge/.
"""
import os
import shutil
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "rundir", "cov_merge")

# Run with PSSC_PYTHON (covsight): the cfg_cg coverpoints of a .cdb, as
# "<cp> <bin>=<hits> ..." lines.
READ_CG = r"""
import sys
from covsight.core.api import CoverTypeT, ScopeTypeT
from covsight.core.ncdb.ncdb_reader import NcdbReader
def walk(s):
    for c in s.scopes(-1):
        if c.getScopeName().endswith("cfg_cg"):
            for k in (ScopeTypeT.COVERPOINT, ScopeTypeT.CROSS):
                for p in c.scopes(k):
                    print(p.getScopeName(), " ".join(
                        "%s=%d" % (b.getName(), b.getCoverData().data)
                        for b in p.coverItems(CoverTypeT.CVGBIN)))
        walk(c)
walk(NcdbReader().read(sys.argv[1]))
"""


def cfg_cg(py, env, cdb):
    """{coverpoint: [(bin, hits)]} of cfg_cg in `cdb`."""
    out = subprocess.check_output([py, "-c", READ_CG, cdb], env=env, text=True)
    cps = {}
    for line in out.splitlines():
        name, *bins = line.split(" ")
        cps[name] = [(b.rsplit("=", 1)[0], int(b.rsplit("=", 1)[1])) for b in bins]
    return cps


def run(cmd, log, **kw):
    with open(log, "w") as f:
        return subprocess.call(cmd, stdout=f, stderr=subprocess.STDOUT, **kw)


def main(argv):
    seeds, tops = 3, []
    it = iter(argv)
    for a in it:
        if a == "--seeds":
            seeds = int(next(it))
        else:
            tops.append(a)
    tops = tops or ["rtl"]
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        sys.exit("source env.sh first")
    shutil.rmtree(OUT, ignore_errors=True)
    os.makedirs(OUT)
    env = dict(os.environ, PYTHONPATH=os.path.join(root, "src"), PSSC_NO_DAEMON="1")
    pss = os.path.join(HERE, "tests", "pss")
    img = os.path.join(HERE, "rundir", "fw-wb-dma.pss.op-model-vm-img", "wb_dma_c.zbc")

    # Standalone: fake and mock (one run), the Python model.
    for plat, tag in (("fake", "fake"), ("py:wb_dma_model:WbDmaModel", "model")):
        log = os.path.join(OUT, tag + ".log")
        if run([py, "-m", "pssc", "test", "@model.f", ".", "--platform", plat, "-m", tag,
                "--engine", "py", "--targets", "none", "--no-ctrf", "--seeds", str(seeds),
                "--cov", os.path.join(OUT, tag + ".cdb")], log, cwd=pss, env=env):
            sys.exit("standalone %s failed: %s" % (tag, log))
    shutil.rmtree(os.path.join(pss, ".pssunit"), ignore_errors=True)

    # Bench: one traced run per image and seed.
    pp = subprocess.check_output([py, "-m", "pssc", "sv-pssvm-path", "--py"], env=env,
                                 text=True).strip()
    traces = []
    for top in tops:
        simv = os.path.join(HERE, "rundir", "fw-wb-dma.uvm.sim-img.%s.opt" % top,
                            "dv.uvm.tb-img.sim-img", "obj_dir", "simv")
        for seed in range(1, seeds + 1):
            d = os.path.join(OUT, "%s-%d" % (top, seed))
            os.makedirs(d)
            log = os.path.join(d, "sim.log")
            run(["timeout", "300", simv, "+UVM_TESTNAME=wb_dma_par_xfer_test",
                 "+wb_dma.cmp_by_channel=1", "+wb_dma.cmp_order=0", "+pssvm.impl=vm", "+pssvm.img=" + img,
                 "+pssvm.seed=%d" % seed, "+pssvm.trace=trace"], log, cwd=d,
                env=dict(env, PYHDL_IF_PYTHON=py, PYTHONPATH=pp))
            if "TEST PASSED" not in open(log).read():
                sys.exit("bench %s seed %d failed: %s" % (top, seed, log))
            traces.append(os.path.join(d, "trace"))
    sim = os.path.join(OUT, "sim.cdb")
    log = os.path.join(OUT, "from-trace.log")
    if run([py, "-m", "pssc", "cov", "from-trace", "--image", img, "-o", sim] + traces,
           log, env=env):
        sys.exit("pssc cov from-trace failed: %s" % log)

    cdbs = [os.path.join(OUT, n) for n in ("fake.cdb", "model.cdb", "sim.cdb")]
    merged = os.path.join(OUT, "+wb_dma.cdb")
    log = os.path.join(OUT, "merge.log")
    if run([py, "-m", "pssc", "cov", "merge", "-o", merged] + cdbs, log, env=env):
        sys.exit("pssc cov merge failed: %s" % log)

    # Every sample lands in one cp_mode bin: their sum is the sample count.
    fail = 0
    for cdb in cdbs + [merged]:
        cps = cfg_cg(py, env, cdb)
        n = sum(h for _, h in cps.get("cp_mode", []))
        print("%-10s cfg_cg samples: %d" % (os.path.basename(cdb), n))
        fail |= n == 0
    for cp, bins in cfg_cg(py, env, merged).items():
        print("  %-10s %s" % (cp, " ".join("%s=%d" % b for b in bins)))
    print("FAIL" if fail else "PASS", merged)
    return fail


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
