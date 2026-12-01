#!/usr/bin/env python3
"""Profile one run of an nvme_q.pss export on pyvm.

    PYTHONPATH=packages/zuspec-ir-core/src:src packages/python/bin/python \\
        bench/long_scenario/profile_run.py io_queued [NQ] [--seed S] [--top K]
        [--log FILE] [--no-profile]

Prints the run's wall time and actions per second, then the functions with
the most time of their own (tottime) and the most time under them
(cumtime). ``--log`` keeps the run's output for the checker or a byte
comparison; ``--no-profile`` times the run without cProfile's overhead.
"""
import argparse
import cProfile
import os
import pstats
import sys
import tempfile
import time

HERE = os.path.dirname(os.path.abspath(__file__))


def build(export, nq, qd):
    import pssc
    from pssc.ast2ir import AstToIrTranslator
    from zuspec.ir.core.xf import PSSToScenarioPass
    from zuspec.be.bc.lower import lower_module
    tmp = tempfile.mkdtemp()
    cf = os.path.join(tmp, "consts.pss")
    with open(cf, "w") as f:
        f.write("const int NQ = %d;\nconst int QD = %d;\n" % (nq, qd))
    files = [cf, os.path.join(HERE, "nvme_q.pss")]
    parser = pssc.Parser()
    parser.parse(files)
    ctx = AstToIrTranslator().translate(parser.link(), files=parser.file_map)
    assert not ctx.errors, ctx.errors[:3]
    module = PSSToScenarioPass(root="pss_top", exports=[export]).lower(ctx)
    return lower_module(module, entry_action=export, solve_unconstrained=True)


def run(model, seed, out):
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.run import RunOpts, run as bc_run
    from zuspec.be.bc.interp.solve_cache import SolveCache
    from zuspec.be.bc.trace.sink import NullSink
    cache = SolveCache()
    acts = [0]

    def on_solve(frame):
        acts[0] += 1
    bc_run(model, None, None, seed, RunOpts(
        solve_backend=NativeBlobBackend(), out=out, verbosity=2,
        solve_cache=cache, on_solve=on_solve, sink=NullSink())).check()
    return acts[0], cache


def main():
    p = argparse.ArgumentParser()
    p.add_argument("export")
    p.add_argument("nq", nargs="?", type=int, default=1250)
    p.add_argument("--qd", type=int, default=8)
    p.add_argument("--seed", type=int, default=1)
    p.add_argument("--top", type=int, default=25)
    p.add_argument("--log")
    p.add_argument("--no-profile", action="store_true")
    a = p.parse_args()
    model = build(a.export, a.nq, a.qd)
    logf = open(a.log, "w") if a.log else None
    out = (lambda line, w=logf.write: w(line + "\n")) if logf else (lambda line: None)
    prof = None if a.no_profile else cProfile.Profile()
    t = time.perf_counter()
    if prof:
        prof.enable()
    acts, cache = run(model, a.seed, out)
    if prof:
        prof.disable()
    dt = time.perf_counter() - t
    if logf:
        logf.close()
    print("%s NQ=%d: %d actions in %.2f s, %.0f act/s; solves %d reused %d "
          "compiles %d" % (a.export, a.nq, acts, dt, acts / dt, cache.solves,
                           cache.reused, cache.compiles))
    if prof:
        st = pstats.Stats(prof, stream=sys.stdout).strip_dirs()
        st.sort_stats("tottime").print_stats(a.top)
        st.sort_stats("cumtime").print_stats(a.top)


if __name__ == "__main__":
    main()
