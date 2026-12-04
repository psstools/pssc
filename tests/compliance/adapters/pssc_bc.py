"""The ``pssc-bc`` adapter: run a compliance test on pssc's bytecode backend.

PSS -> ``pssc.Parser`` -> ``AstToIrTranslator`` -> ``PSSToScenarioPass`` ->
``zuspec.be.bc.lower_module`` -> the Python ZBC interpreter, solving with
dv-solve. ``message()`` lines are the log; nothing is reformatted (§5: an
adapter must not rewrite the log -- L0 exists to see the tool's formatting).

Outcome mapping (§5):

=====================================  ===============
parse/link error, ``ctx.errors``,      compile_error
a PSS rule bc enforces
(PssSemanticError, PssRuleError)
frontend/lowering crash                compile_error (``detail`` says "crash")
bc cannot lower a construct            unsupported
dv-solve reports unsat                 solve_fail
interpreter error                      runtime_error
=====================================  ===============

Covergroups sampled in the run are exported as ``coverage.json``
(``pss-corpus/coverage/1.0``, :func:`coverage_export`).

Usable in-process (:func:`run`) or per the command-line contract::

    python -m adapters.pssc_bc run --root pss_top::A --seed 1 --out DIR a.pss...
"""

import argparse
import json
import os
import sys
import traceback
from typing import Any, Dict, List, Sequence

try:
    from . import diagnostics
except ImportError:                                   # run as a script
    import diagnostics

TOOL = "pssc"
TARGET = "bc"

#: message() verbosity the run uses (21.1.3); the suite's records are NONE.
VERBOSITY = 2


def run(sources: Sequence[str], root: str, seed: int, out_dir: str) -> str:
    """Run *root* from *sources* once with *seed*; write log.txt + outcome.json.

    Returns the outcome string.
    """
    os.makedirs(out_dir, exist_ok=True)
    lines: List[str] = []
    diags: List[dict] = []
    cov: Dict[str, Any] = {}
    outcome, detail = _run(sources, root, seed, lines, diags, cov)
    with open(os.path.join(out_dir, "log.txt"), "w") as fp:
        fp.write("".join(line + "\n" for line in lines))
    if cov:
        with open(os.path.join(out_dir, "coverage.json"), "w") as fp:
            json.dump(coverage_export(cov), fp, indent=1)
    diagnostics.write(out_dir, outcome, detail, diags, seed_honored=True, tool=TOOL,
                      tool_version=_version(), target=TARGET)
    return outcome


def _version() -> str:
    try:
        from importlib.metadata import version
        return version("pssc")
    except Exception:
        return "?"


def coverage_export(cgs: Dict[str, Any]) -> Dict[str, Any]:
    """be-bc's binned covergroups (``RunResult.covergroups``) as a corpus
    ``coverage.json``: a coverpoint is ``{bin: hits}``; an automatic cross
    bin ``<lo,z>`` is ``{"bins": ["lo", "z"]}``, a named one ``[name]``. An
    instance of a covergroup type is named by its type; the checker sums
    the instances."""
    out = []
    for name, cg in cgs.items():
        crosses = {}
        for xn, x in cg["crosses"].items():
            crosses[xn] = [
                {"bins": b[1:-1].split(",") if b.startswith("<") else [b], "hits": n}
                for b, n in x["bins"].items()]
        out.append({"name": cg.get("type", name), "samples": cg["samples"],
                    "coverpoints": {pn: dict(p["bins"])
                                    for pn, p in cg["coverpoints"].items()},
                    "crosses": crosses})
    return {"schema": "pss-corpus/coverage/1.0", "covergroups": out}


def _run(sources, root, seed, lines, diags, cov):
    outcome, detail, model = lower(sources, root, diags)
    if model is None:
        return outcome, detail
    from zuspec.be.bc.interp import NativeBlobBackend
    from zuspec.be.bc.run import (RunOpts, ScopeUnsatError, SolveUnsatError,
                                  run as bc_run)

    # --- run --------------------------------------------------------------
    try:
        res = bc_run(model, None, None, seed, RunOpts(
            solve_backend=NativeBlobBackend(), out=lines.append,
            verbosity=VERBOSITY))
        cov.update(res.covergroups or {})
    except RuntimeError as e:
        if "unsat" in str(e):
            return "solve_fail", str(e)
        return "runtime_error", str(e)
    except Exception:
        return "runtime_error", "crash in the interpreter:\n" + traceback.format_exc(limit=6)
    if not res.ok:
        diags.extend(diagnostics.from_vm_error(res.error))
        if isinstance(res.error, (SolveUnsatError, ScopeUnsatError)):
            return "solve_fail", str(res.error)
        return "runtime_error", str(res.error)
    return "ok", ""


def lower(sources, root, diags):
    """Parse, link and lower *root*: ``(outcome, detail, model)``; *model* is
    None unless the outcome is "ok" (the outcome mapping above)."""
    try:
        import pssc
        from pssc.ast2ir import AstToIrTranslator
        from zuspec.ir.core.xf import PSSToScenarioPass
        from zuspec.ir.core.xf.validate import PssRuleError, UnsupportedConstructError
        from zuspec.be.bc.lower import lower_module
        from zuspec.be.bc.lower.errors import LoweringError, PssSemanticError
    except Exception as e:                            # environment, not the tool
        return "infra_error", f"import failed: {e}", None
    from zuspec.ir.core import scenario
    if not hasattr(scenario, "ScField"):
        # A capability probe, not a version check: bc resolves exec-body names
        # through ScCoroutine.fields. Without it every attribute reference is
        # "unresolved" -- a stale environment, not a tool verdict.
        return "infra_error", (f"zuspec-ir-core at {scenario.__file__} predates "
                               f"ScCoroutine.fields (a PyPI copy instead of the "
                               f"checkout?)"), None

    # --- frontend ---------------------------------------------------------
    try:
        parser = pssc.Parser()
        parser.parse(list(sources))
        linked = parser.link()
    except Exception as e:
        diags.extend(diagnostics.from_exception(e))
        return "compile_error", f"parse/link: {e}", None
    try:
        ctx = AstToIrTranslator(floats=True, pre_body=True).translate(linked, files=parser.file_map)
    except Exception:
        return "compile_error", "crash in ast2ir:\n" + traceback.format_exc(limit=4), None
    if ctx.errors:
        return "compile_error", "\n".join(ctx.errors), None

    # --- lowering ---------------------------------------------------------
    comp, _, action = root.rpartition("::")
    try:
        # address claims are bound and placed as `pssc test` does (F7.3)
        from pssc.testing import bc_session
        claims = bc_session._bind_claims(ctx, comp) if comp else []
        bc_session._refuse_alloc_modes(ctx, claims)
        if claims:
            bc_session._place_claims(ctx, comp, claims)
        module = PSSToScenarioPass(root=comp or None, exports=[action]).lower(ctx)
        model = lower_module(module, entry_action=action, solve_unconstrained=True,
                             regions=bc_session._region_table(ctx, comp) if comp else None)
        if claims:
            model.memmap = bc_session._memmap(ctx, model)
            model.memmap["claims"] = claims
            for t in (getattr(model, "activations", None) or {}).values():
                t.set_regions(model.memmap)
    except (PssSemanticError, PssRuleError) as e:
        diags.extend(diagnostics.from_loc(e))
        return "compile_error", str(e), None
    except (LoweringError, UnsupportedConstructError) as e:
        diags.extend(diagnostics.from_loc(e))
        return "unsupported", str(e), None
    except Exception:
        return "compile_error", "crash in lowering:\n" + traceback.format_exc(limit=6), None

    return "ok", "", model


def main(argv=None) -> int:
    p = argparse.ArgumentParser(prog="pssc-bc", description=__doc__.split("\n")[0])
    sub = p.add_subparsers(dest="cmd", required=True)
    r = sub.add_parser("run")
    r.add_argument("--root", required=True)
    r.add_argument("--seed", type=int, required=True)
    r.add_argument("--iterations", type=int, default=1)
    r.add_argument("--platform", default=None)
    r.add_argument("--out", required=True)
    r.add_argument("sources", nargs="+")
    a = p.parse_args(argv)
    if a.platform is not None or a.iterations != 1:
        os.makedirs(a.out, exist_ok=True)
        diagnostics.write(a.out, "unsupported",
                          "--platform/--iterations are not wired in pssc-bc", [],
                          seed_honored=True, tool=TOOL, target=TARGET)
        open(os.path.join(a.out, "log.txt"), "w").close()
        return 0
    run(a.sources, a.root, a.seed, a.out)
    return 0


if __name__ == "__main__":
    sys.exit(main())
