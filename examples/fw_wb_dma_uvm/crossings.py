#!/usr/bin/env python3
"""Count the SV -> Python crossings of the pyvm bench (pssvm-plan 8d).

    ./crossings.py [--view tlm|wb|rtl] [case ...]

Runs each case's simulation image (`dfm run uvm.tests-vm` builds them; this
script builds nothing) with `ZSP_RT_BC_CROSSINGS` set, so be-bc's shim
counts every call SV makes into the engine (one pyhdl-if crossing each) and
the seconds spent in it on the Python side. Prints, per case: the wall time,
crossings, requests served, crossings per request, and the share of the
crossings that decode a request (`req_*`), run the call (`run_all`; `run`,
`set_time`, `progress` when asked alone) and hand out and complete requests
(`complete_at`; `take`, `complete` alone).
Logs and counts go to rundir/crossings/.

Cases (name: test, plusargs) are the `uvm.tests-vm` cells':
"""
import argparse
import json
import os
import re
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
CASES = {
    "sw_copy":  ("wb_dma_sw_copy_test", []),
    "arb":      ("wb_dma_arb_test", ["+wb_dma.cmp_by_channel=1", "+wb_dma.cmp_order=0"]),
    "par_xfer": ("wb_dma_par_xfer_test", ["+wb_dma.cmp_by_channel=1", "+wb_dma.cmp_order=0"]),
    "par_xfer_claim": ("wb_dma_par_xfer_test",
                       ["+wb_dma.cmp_by_channel=1", "+wb_dma.cmp_order=0", "+wb_dma.par_xfer=claimed"]),
}
__doc__ += "".join(f"    {n}: {t} {' '.join(p)}\n" for n, (t, p) in CASES.items())

GROUPS = (("decode", lambda m: m.startswith("req_")),
          ("run", lambda m: m in ("run", "run_all", "set_time", "progress")),
          ("take+complete", lambda m: m in ("take", "complete", "complete_at")))


def run(view: str, name: str, outdir: str) -> dict:
    root = os.environ.get("PSSC_ROOT") or os.path.dirname(os.path.dirname(HERE))
    py = os.environ.get("PSSC_PYTHON") or os.path.join(root, "packages/python/bin/python")
    rundir = os.path.join(HERE, "rundir")
    simv = os.path.join(rundir, f"fw-wb-dma.uvm.sim-img.{view}.opt",
                        "dv.uvm.tb-img.sim-img", "obj_dir", "simv")
    img = os.path.join(rundir, "fw-wb-dma.pss.op-model-vm-img", "wb_dma_c.zbc")
    for f in (simv, img):
        if not os.path.isfile(f):
            sys.exit(f"crossings: {f} not built (dfm run uvm.tests-vm -D images={view})")
    test, plus = CASES[name]
    counts = os.path.join(outdir, f"{view}-{name}.json")
    if os.path.exists(counts):
        os.remove(counts)
    env = dict(os.environ, PYHDL_IF_PYTHON=py, PSSC_NO_DAEMON="1",
               ZSP_RT_BC_CROSSINGS=counts,
               PYTHONPATH=os.pathsep.join([os.path.join(root, "src"),
                                           os.path.join(root, "src/pssc/share/py")]))
    log = os.path.join(outdir, f"{view}-{name}.log")
    with open(log, "w") as f:
        subprocess.run([simv, f"+UVM_TESTNAME={test}", *plus, "+pssvm.impl=vm",
                        f"+pssvm.img={img}"], cwd=outdir, env=env, stdout=f,
                       stderr=subprocess.STDOUT)
    text = open(log, errors="replace").read()
    wall = re.search(r"walltime ([0-9.]+) s", text)
    rows = json.load(open(counts)) if os.path.isfile(counts) else []
    return {"passed": "TEST PASSED" in text, "wall": float(wall.group(1)) if wall else 0.0,
            "rows": rows, "log": log}


def main():
    ap = argparse.ArgumentParser(description=__doc__,
                                 formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--view", default="tlm", choices=("tlm", "wb", "rtl"))
    ap.add_argument("cases", nargs="*", default=list(CASES))
    a = ap.parse_args()
    outdir = os.path.join(HERE, "rundir", "crossings")
    os.makedirs(outdir, exist_ok=True)
    hdr = f"{'case':16} {'pass':4} {'wall s':>6} {'cross':>6} {'reqs':>5} {'/req':>5}"
    hdr += "".join(f" {g:>13}" for g, _ in GROUPS) + f" {'py s':>6}"
    print(hdr)
    bad = 0
    for name in a.cases:
        r = run(a.view, name, outdir)
        bad += not r["passed"]
        for e in r["rows"] or [{"calls": {}, "secs": {}, "total": 0, "requests": 0}]:
            c, tot, n = e["calls"], e["total"], e["requests"]
            line = (f"{name:16} {'yes' if r['passed'] else 'NO':4} {r['wall']:6.2f} "
                    f"{tot:6d} {n:5d} {tot / n if n else 0:5.1f}")
            for _, sel in GROUPS:
                k = sum(v for m, v in c.items() if sel(m))
                line += f" {k:6d} {100 * k / tot if tot else 0:5.1f}%"
            line += f" {sum(e.get('secs', {}).values()):6.3f}"
            print(line)
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
