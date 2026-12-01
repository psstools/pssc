#!/usr/bin/env python3
"""scripts/bench_bc.py with the inference limits lifted, for measurement only.

    PSSC_INFER_DEPTH=40 PSSC_INFER_SLOTS=4096 python bench/infer_power/bench_lifted.py ...

Patches ``MAX_DEPTH``/``MAX_SLOTS`` in ir-core's infer.py and action_tree.py
before running bench_bc's code as this file, so its worker subprocesses
(which re-run ``__file__``) are patched too. Nothing in the tree is edited.
"""
import os, sys
from pathlib import Path

import zuspec.ir.core.xf.pss_lower.infer as infer
import zuspec.ir.core.xf.pss_lower.action_tree as action_tree

d = int(os.environ.get("PSSC_INFER_DEPTH", infer.MAX_DEPTH))
s = int(os.environ.get("PSSC_INFER_SLOTS", infer.MAX_SLOTS))
for m in (infer, action_tree):
    m.MAX_DEPTH, m.MAX_SLOTS = d, s

# PSSC_PROBE_LOG=FILE: one line per solve attempt (inferred nodes on,
# outcome, seconds). PSSC_MAX_RESTARTS=N: dv-solve's per-solve budget.
if os.environ.get("PSSC_PROBE_LOG"):
    import time
    from zuspec.be.bc.interp import activation as _act
    _log = open(os.environ["PSSC_PROBE_LOG"], "a")
    _orig = _act.Activation._attempt
    def _attempt(self, node, cone, blob, pins, seed, write=True, enabled=None):
        t0 = time.perf_counter(); r = "budget"
        try:
            out = _orig(self, node, cone, blob, pins, seed, write, enabled)
            r = "sat" if out not in (None, False) else "unsat"
            return out
        finally:
            print("PROBE node=%d on=%d %s %.3fs" % (node, len(self.infer_on), r,
                  time.perf_counter() - t0), file=_log, flush=True)
    _act.Activation._attempt = _attempt
# PSSC_LCG_RESTARTS=N: the clause-learning pre-solve's budget (bc: 5).
if os.environ.get("PSSC_MAX_RESTARTS") or os.environ.get("PSSC_LCG_RESTARTS"):
    from zuspec.be.bc.interp import solve_cache as _sc
    _init = _sc.SolveCache.__init__
    def __init__(self, *a, **k):
        if os.environ.get("PSSC_MAX_RESTARTS"):
            k.setdefault("max_restarts", int(os.environ["PSSC_MAX_RESTARTS"]))
        if os.environ.get("PSSC_LCG_RESTARTS"):
            k.setdefault("lcg_restarts", int(os.environ["PSSC_LCG_RESTARTS"]))
        _init(self, *a, **k)
    _sc.SolveCache.__init__ = __init__

# PSSC_LCG_LOG=FILE: the clause-learning pre-solve's answer per solve.
# PSSC_TRUST_LCG_UNSAT=1: take that pre-solve's "no solution" as final
# (bc settles it with the plain search, which may not refute it).
if os.environ.get("PSSC_LCG_LOG") or os.environ.get("PSSC_TRUST_LCG_UNSAT"):
    import time
    from zuspec.be.bc.interp import solve_cache as _sc
    from dv_solve.ctx import SOLVE_OK, SOLVE_UNSAT
    _lcg_log = open(os.environ["PSSC_LCG_LOG"], "a") if os.environ.get("PSSC_LCG_LOG") else None
    _trust = bool(os.environ.get("PSSC_TRUST_LCG_UNSAT"))
    def _solve(self, ctx, seed):
        self.solves += 1
        t0 = time.perf_counter()
        cp = ctx.checkpoint()
        rc = ctx.solve(seed=seed, max_restarts=self.lcg_restarts, use_lcg=True,
                       fair_pick=self.fair_pick)
        t1 = time.perf_counter()
        if rc == SOLVE_OK or (_trust and rc == SOLVE_UNSAT):
            rc2 = None
        else:
            ctx.restore(cp)
            self.lcg_retries += 1
            rc2 = ctx.solve(seed=seed, max_restarts=self.max_restarts, fair_pick=self.fair_pick)
        if _lcg_log:
            print("SOLVE lcg=%d %.3fs plain=%s %.3fs" % (rc, t1 - t0, rc2,
                  time.perf_counter() - t1), file=_lcg_log, flush=True)
        return rc if rc2 is None else rc2
    _sc.SolveCache.solve = _solve

src = Path(__file__).resolve().parents[2] / "scripts" / "bench_bc.py"
code = compile(src.read_text(), str(src), "exec")
g = {"__name__": "__main__", "__file__": __file__}
exec(code, g)
