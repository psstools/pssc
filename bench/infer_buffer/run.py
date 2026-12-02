"""Buffer inference at depth through shapes (G4b; the only way since G4d).

dv-solve ``bench/arrange_tree.py`` as a PSS model: W transforms ``T<c>``
(``o.v == i.v + c``, c = 1..W) and a source ``S`` (``o.v == 0``) on one
buffer type; the consumer ``R`` needs ``i.v == (d-1) * W``, so at least
d-1 transforms and a source are inferred. Shapes lay out W+1 hidden nodes
and grow the chain at run time. (The planner's hidden tree, capped by
``MAX_DEPTH`` and ``MAX_SLOTS``, was ``--old`` until G4d retired it; its
runs are in ``results.log``.)

    PYTHONPATH=packages/zuspec-ir-core/src:src packages/python/bin/python \\
        bench/infer_buffer/run.py W d [seeds] [--image]

Prints, per seed: lowering and run time, and the chain the run printed.
``--image`` runs from the model's image instead (G7: the image carries the
shapes and their templates); "lower" then includes writing and reading it.
"""
import os
import sys
import tempfile
import time

import pssc
from pssc.ast2ir import AstToIrTranslator
from zuspec.ir.core.xf import PSSToScenarioPass
from zuspec.be.bc.interp import NativeBlobBackend, run_model
from zuspec.be.bc.lower import lower_module


def model(W: int, d: int) -> str:
    acts = "".join(
        "  action T%d { input b_s i; output b_s o; constraint o.v == i.v + %d;\n"
        "    exec body { message(NONE, \"T%d %%d\", o.v); } }\n" % (c, c, c)
        for c in range(1, W + 1))
    return ("import std_pkg::*;\n"
            "component pss_top {\n"
            "  buffer b_s { rand bit[16] v; }\n"
            "  pool b_s bp;\n  bind bp *;\n"
            "  action S { output b_s o; constraint o.v == 0;\n"
            "    exec body { message(NONE, \"S %%d\", o.v); } }\n"
            "%s"
            "  action R { input b_s i; constraint i.v == %d;\n"
            "    exec body { message(NONE, \"R %%d\", i.v); } }\n"
            "  action t { activity { do R; } }\n"
            "}\n" % (acts, (d - 1) * W))


def lower(src: str):
    fd, fname = tempfile.mkstemp(suffix=".pss")
    try:
        os.write(fd, src.encode())
        os.close(fd)
        parser = pssc.Parser()
        parser.parse([fname])
        ctx = AstToIrTranslator(floats=True).translate(parser.link(), files=parser.file_map)
    finally:
        os.unlink(fname)
    module = PSSToScenarioPass(root="pss_top", exports=["t"]).lower(ctx)
    return lower_module(module, entry_action="t", solve_unconstrained=True)


def run(W: int, d: int, seed: int, image: bool = False):
    t0 = time.perf_counter()
    try:
        m = lower(model(W, d))
        if image:
            from zuspec.be.bc.model import ZbcModel
            m = ZbcModel.from_bytes(m.to_bytes())
    except Exception as e:
        return time.perf_counter() - t0, None, "lowering: %s" % str(e)[:900]
    t1 = time.perf_counter()
    lines = []
    try:
        run_model(m, seed=seed, solve_backend=NativeBlobBackend(), out=lines.append)
        err = None
    except Exception as e:
        err = "run: %s" % str(e)[:900]
    return t1 - t0, time.perf_counter() - t1, err or [x.strip() for x in lines if x.strip()]


def main(argv):
    args = [x for x in argv if not x.startswith("--")]
    image = "--image" in argv
    W, d = int(args[0]), int(args[1])
    seeds = int(args[2]) if len(args) > 2 else 3
    for seed in range(1, seeds + 1):
        tl, tr, out = run(W, d, seed, image)
        what = out if isinstance(out, str) else "%d actions: %s" % (
            len(out), " ".join(x.split()[0] for x in out))
        print("W=%d d=%d seed=%d %s lower %.0f ms run %s  %s" % (
            W, d, seed, "image" if image else "shapes", tl * 1e3,
            "-" if tr is None else "%.0f ms" % (tr * 1e3), what))


if __name__ == "__main__":
    main(sys.argv[1:])
