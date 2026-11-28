#!/usr/bin/env python3
"""Check the two-channel copy scenario (`wb_dma_c::par_xfer_a`) makes the same
register accesses on the register fake, the PSS mock, the Python model of the
DMA (tests/pss/wb_dma_model.py) and the UVM bench.

    . ./env.sh; dfm run uvm.tests-vm --tests par_xfer   # builds the images
    ./trace_cmp.py [--seed N] [tlm|wb|rtl ...]           # default: rtl
    ./trace_cmp.py FILE...         # compare given traces (.ndjson or sim.log)

The columns differ in seed handling (a standalone test and the bench's entry
call draw different values from one seed) and in how often they poll the
status register, so each trace is reduced per channel to the shape of its
accesses: the register order of writes and of the reads between them, with
the trailing status polls collapsed to one read. Each column must also keep
what the scenario fixes whatever the seed: the masks and interrupt routing,
addresses inside the channel's windows, and the enable write setting CH_EN
on the value just read. Logs go to rundir/trace_cmp/.
"""
import json
import os
import subprocess
import sys

HERE = os.path.dirname(os.path.abspath(__file__))
OUT = os.path.join(HERE, "rundir", "trace_cmp")

# Register offsets in the core (low byte of the address); channel N at 0x20*(N+1).
CH_REGS = {0x0: "csr", 0x4: "sz", 0x8: "adr0", 0xc: "am0", 0x10: "adr1", 0x14: "am1"}
GLOBAL_REGS = {0x4: "int_msk_a"}
FIXED = {"am0": 0xfffffffc, "am1": 0xfffffffc, "int_msk_a": 0x7fffffff}


def load(path):
    """Return [(rw, addr, data)] from a pssc `--trace` ndjson or a bench sim.log."""
    acc = []
    with open(path) as f:
        for line in f:
            if path.endswith(".ndjson"):
                e = json.loads(line)
                if e.get("kind") == "access":
                    d = e["detail"]
                    acc.append((d["rw"], d["addr"], d["data"]))
            elif line.startswith("PSSBUS "):
                _, _, rw, a, d = line.split()
                acc.append((rw.lower(), int(a, 16), int(d, 16)))
    return acc


def reduce(acc):
    """Split accesses per channel/global; return ({key: shape}, [errors])."""
    per, errs, last_rd = {}, [], {}
    for rw, addr, data in acc:
        off = addr & 0xff
        if off >= 0x20:
            ch, reg = off // 0x20 - 1, CH_REGS.get(off % 0x20, hex(off % 0x20))
            key = "ch%d" % ch
        else:
            ch, reg, key = None, GLOBAL_REGS.get(off, hex(off)), "global"
        s = per.setdefault(key, [])
        op = (reg, rw)
        if rw == "r" and s and s[-1] == op:
            pass                                    # repeated read: a poll
        else:
            s.append(op)
        if rw == "r":
            last_rd[(key, reg)] = data
            continue
        if reg in FIXED and data != FIXED[reg]:
            errs.append("%s %s = %#x, expected %#x" % (key, reg, data, FIXED[reg]))
        if ch is not None:
            win = ch * 0x1000
            if reg == "adr0" and not (win <= data <= win + 0xf00 and data % 4 == 0):
                errs.append("%s adr0 %#x outside source window" % (key, data))
            if reg == "adr1" and not (0x4000 + win <= data <= 0x4f00 + win and data % 4 == 0):
                errs.append("%s adr1 %#x outside destination window" % (key, data))
            if reg == "sz" and not 1 <= data & 0xfff <= 64:
                errs.append("%s tot_sz %d not in 1..64" % (key, data & 0xfff))
            if reg == "csr" and data & 1:
                rd = last_rd.get((key, "csr"))
                if rd is None or data != rd | 1:
                    errs.append("%s enable write %#x is not the read value %s | CH_EN"
                                % (key, data, "none" if rd is None else hex(rd)))
    return per, errs


def run_columns(seed, tops):
    """Run the standalone tests and the bench, return [(label, trace path)]."""
    root = os.environ.get("PSSC_ROOT")
    py = os.environ.get("PSSC_PYTHON")
    if not root or not py:
        sys.exit("source env.sh first")
    os.makedirs(OUT, exist_ok=True)
    env = dict(os.environ, PYTHONPATH=os.path.join(root, "src"), PSSC_NO_DAEMON="1")
    tdir = os.path.join(OUT, "standalone")
    pss = os.path.join(HERE, "tests", "pss")
    rc = 0
    with open(os.path.join(OUT, "standalone.log"), "w") as log:
        # fake and mock on the register fake; the Python model (tests/pss/wb_dma_model.py)
        for plat, tag in (("fake", "fake"), ("py:wb_dma_model:WbDmaModel", "model")):
            rc = rc or subprocess.call(
                [py, "-m", "pssc", "test", "@model.f", ".", "--platform", plat, "-m", tag,
                 "--engine", "py", "--targets", "none", "--no-ctrf",
                 "--seed", str(seed), "--trace", "all", "--trace-dir", tdir],
                cwd=pss, env=env, stdout=log, stderr=subprocess.STDOUT)
    subprocess.call(["rm", "-rf", os.path.join(pss, ".pssunit")])
    if rc:
        sys.exit("standalone tests failed: %s/standalone.log" % OUT)
    cols = [("fake", os.path.join(tdir, "wb_dma_s3_fx_c.par_xfer_fake_a.ndjson")),
            ("mock", os.path.join(tdir, "wb_dma_s3_mock_fx_c.par_xfer_mock_a.ndjson")),
            ("model", os.path.join(tdir, "wb_dma_s3_fx_c.par_xfer_model_a.ndjson"))]
    pp = subprocess.check_output([py, "-m", "pssc", "sv-pssvm-path", "--py"], env=env,
                                 text=True).strip()
    img = os.path.join(HERE, "rundir", "fw-wb-dma.pss.op-model-vm-img", "wb_dma_c.zbc")
    for top in tops:
        simv = os.path.join(HERE, "rundir", "fw-wb-dma.uvm.sim-img.%s.opt" % top,
                            "dv.uvm.tb-img.sim-img", "obj_dir", "simv")
        d = os.path.join(OUT, top)
        os.makedirs(d, exist_ok=True)
        log = os.path.join(d, "sim.log")
        with open(log, "w") as f:
            subprocess.call(["timeout", "300", simv, "+UVM_TESTNAME=wb_dma_par_xfer_test",
                             "+wb_dma.cmp_by_channel=1", "+wb_dma.cmp_order=0", "+pssvm.impl=vm",
                             "+pssvm.img=" + img, "+wb_dma.bus_log=1", "+pssvm.seed=%d" % seed],
                            cwd=d, stdout=f, stderr=subprocess.STDOUT,
                            env=dict(env, PYHDL_IF_PYTHON=py, PYTHONPATH=pp))
        if "TEST PASSED" not in open(log).read():
            sys.exit("bench %s failed: %s" % (top, log))
        cols.append((top, log))
    return cols


def main(argv):
    seed, args = 1, []
    it = iter(argv)
    for a in it:
        if a == "--seed":
            seed = int(next(it))
        else:
            args.append(a)
    if args and all(os.path.isfile(a) for a in args):
        cols = [(os.path.basename(os.path.dirname(a)) + "/" + os.path.basename(a), a) for a in args]
    else:
        cols = run_columns(seed, args or ["rtl"])
    fail = 0
    ref_label, ref = None, None
    for label, path in cols:
        acc = load(path)
        shape, errs = reduce(acc)
        if not acc:
            errs.append("no register accesses (bench needs +wb_dma.bus_log=1)")
        for e in errs:
            print("%s: %s" % (label, e))
        if errs:
            fail = 1
        if ref is None:
            ref_label, ref = label, shape
            for k in sorted(shape):
                print("%s %s: %s" % (label, k, " ".join("%s:%s" % (r, o.upper()) for r, o in shape[k])))
        else:
            for k in sorted(set(ref) | set(shape)):
                if ref.get(k) != shape.get(k):
                    fail = 1
                    print("%s %s differs from %s:\n  %s\n  %s" % (
                        label, k, ref_label,
                        " ".join("%s:%s" % (r, o.upper()) for r, o in ref.get(k, [])),
                        " ".join("%s:%s" % (r, o.upper()) for r, o in shape.get(k, []))))
        print("%s: %s (%d accesses)" % (label, "FAIL" if fail else "same", len(acc)))
    return fail


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
